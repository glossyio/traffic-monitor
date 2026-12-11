"""Units prepared for other people: the codes that name them, and the factory inventory that lists them.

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
HEADER = ("# Factory units, written by tmdev.py factory card. It names real units: never commit it."
          " Edits are kept; comments are not.\n")
# The standard unit: one wide camera and one radar.
RADAR = {"port": "/dev/ttyACM0", "env_name": "TM_RADAR_SERIAL_PORT_00", "model": "OPS243-A"}
CAMERA = {"name": "picam_h265", "source": "csi", "csi_port": 0, "sensor": "imx708_wide"}
AIR_QUALITY = {"name": "sensorname01", "model": "enviroplus-pms5003"}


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


def remove_unit(inventory, name):
    """Take the unit off the list. Its code stays issued."""
    inventory["all"]["children"][GROUP]["hosts"].pop(name, None)
