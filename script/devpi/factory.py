"""Units prepared for other people: the codes that name them, the factory inventory that lists them, and the edit
of a freshly written card's user-data that gives a unit its name, the bench login, and key-only SSH.

A unit made for someone else is named tm- and a four-character code, and its hotspot takes the same four
(tm-hotspot-setup's CODE_HOSTNAME), so one code names it on a network and on its hotspot. The factory inventory is an
Ansible inventory kept outside every repo: it lists each unit `tmdev.py factory card` named, and every code ever
issued, so that no code is given twice. The rest of the flow (install, test, seal) builds on it.
"""

import contextlib
import fcntl
import os
import re
import secrets
import stat
import tempfile
from pathlib import Path

import devlog
from devlog import DevPiError

ALPHABET = "abcdefghjklmnpqrstuvwxyz23456789"  # tm-hotspot-setup's, in lower case; a test holds them together
CODE = re.compile(f"[{ALPHABET}]{{4}}")
UNIT_NAME = re.compile(f"tm-([{ALPHABET}]{{4}})")
DEFAULT_INVENTORY = "~/.config/traffic-monitor/factory-units.yml"
GROUP = "tm_factory"
CODES = "tm_factory_codes"
AI = ("none", "edgetpu_usb", "edgetpu_pci", "hailo8l", "hailo8")  # devpi_checks.AI_COPROCESSORS; a test holds them
TRIES = 1000
BENCH_USER = "bench"  # the control app account factory claim makes; its password is the unit's tm_control_login
HEADER = ("# Factory units, written by tmdev.py factory card. It names real units: never commit it."
          " Edits are kept; comments are not.\n")
# The standard unit: one wide camera and one radar.
RADAR = {"port": "/dev/ttyACM0", "env_name": "TM_RADAR_SERIAL_PORT_00", "model": "OPS243-A"}
CAMERA = {"name": "picam_h265", "source": "csi", "csi_port": 0, "sensor": "imx708_wide"}
AIR_QUALITY = {"name": "sensorname01", "model": "enviroplus-pms5003"}
SSH_ON = ["systemctl", "enable", "--now", "ssh"]  # the runcmd line Imager writes when SSH is chosen
BOOT_FILES = ("user-data", "cmdline.txt", "config.txt")
NOT_CLOUD_CONFIG = ("This card's user-data isn't a cloud-config file. Write the card with Raspberry Pi Imager and its"
                    " settings (a user name at least) first.")
NO_ACCOUNT = ("This card's user-data has no account, or more than one. factory card needs the one account Imager"
              " made.")


def _yaml():
    """PyYAML, imported only where it is used, so tmdev.py's other commands start on a Python without it."""
    try:
        import yaml
    except ImportError:
        raise DevPiError("PyYAML isn't installed for this Python; run tmdev.py with the dev venv (.venv/bin/python)")
    return yaml


def inventory_path():
    """$TM_FACTORY_INVENTORY or the default, refused inside a git work tree."""
    return devlog.outside_git(os.environ.get("TM_FACTORY_INVENTORY") or DEFAULT_INVENTORY, "factory inventory")


@contextlib.contextmanager
def locked(path):
    """Hold the inventory's lock (<path>.lock) for the block, waiting for another run to finish."""
    path = Path(path)
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor = os.open(f"{path}.lock", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    except OSError as exc:
        raise DevPiError(f"the factory inventory's lock ({path}.lock) couldn't be opened ({exc.strerror})."
                         " Nothing was changed.") from None
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)  # closing it releases the lock


def _empty():
    return {"all": {"vars": {CODES: []}, "children": {GROUP: {"hosts": {}}}}}


def load(path):
    """The inventory, in the layout save writes; the empty one when the file is missing.

    Anything that isn't that layout is refused before anything changes, and the refusal never quotes the file.
    """
    yaml = _yaml()
    path = Path(path)
    refused = DevPiError(f"the factory inventory ({path}) isn't in the shape factory card writes. Nothing was changed;"
                         " fix the file or move it away.")
    try:
        text = path.read_text()
    except FileNotFoundError:
        return _empty()
    except UnicodeDecodeError:
        raise refused from None
    except OSError as exc:
        raise DevPiError(f"the factory inventory ({path}) couldn't be read ({exc.strerror}). Nothing was changed.") \
            from None
    try:
        data = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError):  # ValueError: a value PyYAML can't build, such as the date 2026-99-99
        raise refused from None
    if data is None:
        return _empty()
    if not isinstance(data, dict) or set(data) != {"all"} or not isinstance(data["all"], dict):
        raise refused
    top = data["all"]
    if not set(top) <= {"vars", "children"}:
        raise refused
    variables = top.get("vars")
    if variables is None:
        variables = top["vars"] = {}
    if not isinstance(variables, dict):
        raise refused
    codes = variables.get(CODES)
    if codes is None:
        codes = variables[CODES] = []
    if not isinstance(codes, list) or not all(isinstance(code, str) and CODE.fullmatch(code) for code in codes):
        raise refused
    children = top.get("children")
    if children is None:
        children = top["children"] = {}
    if not isinstance(children, dict):
        raise refused
    group = children.get(GROUP)
    if group is None:
        group = children[GROUP] = {}
    if not isinstance(group, dict):
        raise refused
    hosts = group.get("hosts")
    if hosts is None:
        hosts = group["hosts"] = {}
    if not isinstance(hosts, dict) or not all(isinstance(name, str) and isinstance(entry, dict)
                                              for name, entry in hosts.items()):
        raise refused
    return data


def save(path, inventory):
    """Write the inventory whole: a temporary file beside it (mode 0600), synced, then renamed into place.

    A file that can't be written is a DevPiError, and the inventory on disk is as it was."""
    yaml = _yaml()
    path = Path(path)
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    except OSError as exc:
        raise DevPiError(f"the factory inventory ({path}) couldn't be written ({exc.strerror}).") from None
    try:
        with os.fdopen(descriptor, "w") as file:
            file.write(HEADER)
            file.write(yaml.safe_dump(inventory, sort_keys=False))
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException as exc:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)
        if isinstance(exc, OSError):
            raise DevPiError(f"the factory inventory ({path}) couldn't be written ({exc.strerror}).") from None
        raise


def units(inventory):
    """{name: vars} of the factory group."""
    return dict(inventory["all"]["children"][GROUP]["hosts"])


def issued(inventory):
    """Every code issued: the list of codes, and the code of every unit listed, should the list have lost one."""
    listed = {match.group(1) for name in units(inventory) if (match := UNIT_NAME.fullmatch(name))}
    return set(inventory["all"]["vars"][CODES]) | listed


def new_code(issued, choice=secrets.choice):
    """Four characters of ALPHABET, at least one of them a digit (so the code spells no word), not yet issued."""
    for _ in range(TRIES):
        code = "".join(choice(ALPHABET) for _ in range(4))
        if any(character.isdigit() for character in code) and code not in issued:
            return code
    raise DevPiError("no unused code was found")


def unit_entry(*, address, login, key_file, system_user, country, ai, air_quality, carded):
    """A unit's host entry: how the bench reaches it, what factory card recorded, and the standard unit's hardware
    in the device tests' terms (tm_expect)."""
    return {
        "ansible_host": address,
        "ansible_user": login,
        "ansible_ssh_private_key_file": key_file,
        "tm_factory": {"system_user": system_user, "wifi_country": country, "carded": carded},
        "tm_expect": {
            "pii_free": True,
            "live_traffic": False,
            "ai_coprocessor": ai,
            "radars": [dict(RADAR)],
            "cameras": [dict(CAMERA)],
            "environmental": [dict(AIR_QUALITY)] if air_quality else [],
        },
    }


def add_unit(inventory, name, entry):
    """List the unit (replacing an entry of the same name) and its code, once."""
    inventory["all"]["children"][GROUP]["hosts"][name] = entry
    codes = inventory["all"]["vars"][CODES]
    if (match := UNIT_NAME.fullmatch(name)) and match.group(1) not in codes:
        codes.append(match.group(1))


def unit(inventory, name):
    """The unit's entry, or a DevPiError that names the units the inventory has."""
    listed = units(inventory)
    if name not in listed:
        raise DevPiError(f"{name} isn't in the factory inventory; the factory inventory has: "
                         f"{', '.join(listed) or 'none'}")
    return listed[name]


def set_login(inventory, name, username, password):
    """Keep the unit's bench account on its entry, where the device tests read a login (tm_control_login)."""
    unit(inventory, name)["tm_control_login"] = {"username": username, "password": password}


def clear_login(inventory, name):
    unit(inventory, name).pop("tm_control_login", None)


def remove_unit(inventory, name):
    """Take the unit off the list. Its code stays issued."""
    inventory["all"]["children"][GROUP]["hosts"].pop(name, None)


# --- The card ----------------------------------------------------------------------------------
# user-data holds the password hash of the account Imager made: nothing here prints it, puts it in an error, or
# writes it anywhere but its own place on the card.

def bench_login(login, public_key):
    """The users: entry tmdev.py pi-login prints: the key-only bench login with passwordless sudo."""
    return {"name": login, "shell": "/bin/bash", "lock_passwd": True, "ssh_authorized_keys": [public_key],
            "sudo": "ALL=(ALL) NOPASSWD:ALL"}


def check_boot(boot):
    """The path of user-data on a boot partition Imager wrote with its settings; refused without its three files."""
    boot = Path(boot)
    if not all((boot / name).is_file() for name in BOOT_FILES):
        raise DevPiError(f"{boot} isn't a card's boot partition written by Raspberry Pi Imager with its settings: it"
                         " has no user-data, cmdline.txt, or config.txt.")
    return boot / "user-data"


def _cloud_config(text):
    """user-data as a mapping, or the refusal: the first line must be #cloud-config, and the rest a YAML mapping."""
    yaml = _yaml()
    if text.split("\n", 1)[0].rstrip() != "#cloud-config":  # cloud-init takes a CRLF line or trailing spaces too
        raise DevPiError(NOT_CLOUD_CONFIG)
    try:
        data = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError):  # ValueError: a value PyYAML can't build, such as the date 2026-99-99
        raise DevPiError(NOT_CLOUD_CONFIG) from None
    if not isinstance(data, dict):
        raise DevPiError(NOT_CLOUD_CONFIG)
    return data


def card_name(text, login):
    """The name factory card gave this card, else None: its hostname in lower case when that is tm- and a code and the
    card's users: holds the bench login. A card fresh from Imager has no users: list, so a name typed there (Imager
    remembers the last one) is never taken for a card factory card has already named."""
    try:
        data = _cloud_config(text)
    except DevPiError:
        return None
    name, users = data.get("hostname"), data.get("users")
    named = isinstance(users, list) and any(isinstance(entry, dict) and entry.get("name") == login for entry in users)
    return name.lower() if named and isinstance(name, str) and UNIT_NAME.fullmatch(name.lower()) else None


def edit_user_data(text, *, hostname, login, public_key):
    """user-data with the unit's name, the bench login, and key-only SSH; and the name of the account Imager made.

    Every other key loads as it did. Comments and layout are not kept: the file is written again whole as YAML,
    which cloud-init reads with the same library.
    """
    yaml = _yaml()
    data = _cloud_config(text)
    user, users = data.get("user"), data.get("users")
    names = [entry["name"] for entry in users if isinstance(entry, dict) and isinstance(entry.get("name"), str)
             and entry["name"] != login] if isinstance(users, list) else []
    # The account Imager made: the user: entry (Imager 2.0.9 and later), or the one entry of a users: list (earlier).
    if user is not None:
        if not (isinstance(user, dict) and isinstance(user.get("name"), str)) or set(names) - {user["name"]}:
            raise DevPiError(NO_ACCOUNT)  # no account, or a second one in users: beside it
        system = user["name"]
    else:
        if len(names) != 1:
            raise DevPiError(NO_ACCOUNT)
        system = names[0]
    if system == login:
        raise DevPiError(f"The account Imager made is named {login}, which is the bench login's name. Choose another"
                         " user name in Imager, or pass --login.")
    data["hostname"] = hostname
    data.setdefault("manage_etc_hosts", True)
    if users is None:
        users = []
    if not isinstance(users, list):
        raise DevPiError(NOT_CLOUD_CONFIG)
    users = [entry for entry in users if not (isinstance(entry, dict) and entry.get("name") == login)]
    if user is not None:
        # Raspberry Pi OS renames the image's own account (uid and gid 1000) into the first account cloud-init makes,
        # and cloud-init makes a user: entry's account after the users: list. So Imager's account moves, whole, to the
        # head of the list: it is made first and keeps uid and gid 1000, and the bench login gets the next.
        del data["user"]
        users = [user] + [entry for entry in users if not (isinstance(entry, dict) and entry.get("name") == system)]
    data["users"] = users + [bench_login(login, public_key)]
    data["ssh_pwauth"] = False
    runcmd = data.get("runcmd")
    if runcmd is None:
        runcmd = data["runcmd"] = []
    if not isinstance(runcmd, list):
        raise DevPiError(NOT_CLOUD_CONFIG)
    if SSH_ON not in runcmd:
        runcmd.append(SSH_ON)
    edited = "#cloud-config\n" + yaml.safe_dump(data, sort_keys=False, default_flow_style=False, allow_unicode=True,
                                                width=1000)
    if yaml.safe_load(edited) != data:
        raise DevPiError("The card's user-data couldn't be written back unchanged. Nothing was changed.")
    return edited, system


def write_user_data(path, text):
    """Replace user-data whole or not at all: a temporary file beside it, synced, renamed, then the folder synced."""
    path = Path(path)
    for stale in path.parent.glob(".user-data.*.tmp"):  # left by a run that was killed: it holds the password hash
        with contextlib.suppress(FileNotFoundError):
            stale.unlink()
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".user-data.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        with contextlib.suppress(OSError):  # a FAT card has no modes to keep
            os.chmod(temporary, stat.S_IMODE(path.stat().st_mode))
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)
        raise
    with contextlib.suppress(OSError):  # not every file system syncs a folder (sshfs)
        folder = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
