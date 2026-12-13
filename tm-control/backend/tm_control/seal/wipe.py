"""Removing and resetting what the list says, with the apps stopped. Each part passes over what is already gone, so a
second run, after a stop at the answer or a power cut halfway, goes the whole way and still makes a new code.

Nothing is followed: a link inside a folder goes and what it points at stays, and a link where a folder should be (or
above one) stops the seal before anything is removed. Every outside command goes through the `run` handed in."""

import contextlib
import errno
import os
import pwd
import re
import shutil
import stat
import tempfile
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from tm_control.adapters import network
from tm_control.adapters.yamlfile import RoundTripFile, read_text
from tm_control.core.auth import SetupCode
from tm_control.core.claim_cli import _write_code_file
from tm_control.core.manifest import Manifest
from tm_control.seal import SealError
from tm_control.seal.facts import TM_CONTROL
from tm_control.seal.stores import FRIGATE_COPY, NM_STATE, NODE_RED_COPY, REMOVE, Layout, matches, stores

# What `tm-control set-setup-code` makes in the emptied state folder: the new database, in WAL mode.
NEW_STATE = ("state.sqlite", "state.sqlite-wal", "state.sqlite-shm")
WIPE_RESETS = frozenset({"setup_code", "node_red_settings", "frigate_settings", "wifi_networks", "logs", "first_boot"})
USER_DATA = "#cloud-config\nhostname: {hostname}\nmanage_etc_hosts: true\nusers: []\nssh_pwauth: false\n"
RUNUSER = "/usr/sbin/runuser"
SETTINGS_MODE = 0o640
MIGRATE_SECONDS, CODE_SECONDS, NMCLI_SECONDS, JOURNAL_SECONDS = 120, 60, 30, 120
HOSTNAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
_USER_DATA_SHAPE = re.compile(re.escape(USER_DATA).replace(re.escape("{hostname}"), HOSTNAME.pattern))


def account_ids(name: str) -> tuple[int, int]:
    """An account's uid and gid. Tests replace it."""
    try:
        entry = pwd.getpwnam(name)
    except KeyError:
        raise SealError(f"The account {name} doesn't exist on this unit.") from None
    return entry.pw_uid, entry.pw_gid


# Removing


def remove(path: Path) -> bool:
    """Remove a file, a link (never what it points at), or a real folder and everything in it. False when nothing was
    there."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISDIR(info.st_mode):
        shutil.rmtree(path)  # refuses a link swapped in meanwhile, and never follows one inside
    else:
        os.unlink(path)
    return True


def empty(folder: Path, keep: tuple[str, ...] = (), only: tuple[str, ...] = ()) -> int:
    """Remove what is directly inside folder, but the names in keep; with only, just the names that match one of its
    patterns. The folder stays. How many went; 0 when there is no folder. A link or a file in place of the folder is
    refused."""
    try:
        info = os.lstat(folder)
    except FileNotFoundError:
        return 0
    if not stat.S_ISDIR(info.st_mode):
        raise SealError(f"{folder} is a link or a file where the seal expects a folder.")
    with os.scandir(folder) as entries:
        names = [entry.name for entry in entries]
    gone = 0
    for name in names:
        if name in keep or (only and not matches(name, only)):
            continue
        gone += remove(folder / name)
    return gone


def links_in_place(layout: Layout) -> list[Path]:
    """Every link where the seal expects a folder: a folder it empties, or a folder above anything it removes (the
    SSH keys of the last step among them), from just below the layout's root down."""
    found = []
    for entry in stores(layout):
        if entry.mark != REMOVE and entry.reset != "keys":  # the keys go in the last step, from a folder checked now
            continue
        lowest = entry.path if entry.contents else entry.path.parent
        parts = lowest.relative_to(layout.root).parts
        for depth in range(1, len(parts) + 1):
            path = layout.root.joinpath(*parts[:depth])
            if path.is_symlink() and path not in found:
                found.append(path)
    return found


# The settings


def air_quality_on(data: dict | None) -> dict[str, dict]:
    """The sensors.airquality_monitors entries whose enabled is true, each without its deployment block (place
    data)."""
    sensors = data.get("sensors") if isinstance(data, dict) else None
    monitors = sensors.get("airquality_monitors") if isinstance(sensors, dict) else None
    if not isinstance(monitors, dict):
        return {}
    return {str(name): {key: value for key, value in entry.items() if key != "deployment"}
            for name, entry in monitors.items() if isinstance(entry, dict) and entry.get("enabled") is True}


def _settings_now(path: Path) -> dict | None:
    """The settings file as it is, read only when it is a regular file (a link is never read through)."""
    try:
        data = YAML(typ="safe", pure=True).load(read_text(path))
    except Exception:  # noqa: BLE001 - missing, a link, or not YAML: there is nothing to keep from it
        return None
    return data if isinstance(data, dict) else None


def _round_trip(value):
    if isinstance(value, dict):
        return CommentedMap((key, _round_trip(item)) for key, item in value.items())
    if isinstance(value, list):
        return CommentedSeq(_round_trip(item) for item in value)
    return value


def _with_monitors(copy: Path, monitors: dict[str, dict]) -> bytes:
    """Node-RED's copy with the air quality entries that were on put back, written as the control app writes that
    file."""
    document = RoundTripFile(copy, mapping_indent=4)
    if not isinstance(document.data, dict):
        raise SealError(f"{copy} isn't a YAML mapping.")
    sensors = document.data.get("sensors")
    if not isinstance(sensors, dict):
        sensors = document.data["sensors"] = CommentedMap()
    found = sensors.get("airquality_monitors")
    if not isinstance(found, dict):
        found = sensors["airquality_monitors"] = CommentedMap()
    for name, entry in monitors.items():
        found[name] = _round_trip(entry)
    return document.render().encode("utf-8")


def _read_regular(path: Path) -> bytes:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise SealError(f"{path} can't be read.") from None
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise SealError(f"{path} isn't a regular file.")
        return handle.read()


def _write_settings(path: Path, data: bytes, owner: str) -> tuple[int, int, int]:
    """Replace path with data through a temporary file beside it. The new file takes the old one's owner, group, and
    mode, or the owner's and SETTINGS_MODE when there was no regular file. Returns the three."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        info = None
    if info is not None and stat.S_ISREG(info.st_mode):
        uid, gid, mode = info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)
    else:
        (uid, gid), mode = account_ids(owner), SETTINGS_MODE
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fchmod(handle.fileno(), mode)
            os.fchown(handle.fileno(), uid, gid)
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)
        raise
    return uid, gid, mode


def _set_owner(path: Path, uid: int, gid: int, mode: int) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise SealError(f"{path} isn't a regular file.")
        os.fchown(fd, uid, gid)
        os.fchmod(fd, mode)
    finally:
        os.close(fd)


def _ran(result, failed: str) -> None:
    if result.returncode != 0 or result.timed_out:
        raise SealError(failed)


def restore_settings(layout: Layout, manifest: Manifest, run) -> None:
    """Put the two settings files back as the installer wrote them, from its copies, with an air quality entry that was
    on kept; then run tm-control migrate on them as the installer does, which is safe to repeat."""
    nodered = layout.codedir / "node-red-tm" / "config" / "config.yml"
    frigate = layout.codedir / "frigate" / "config" / "config.yml"
    monitors = air_quality_on(_settings_now(nodered))
    node_red_copy, frigate_copy = layout.as_installed_dir / NODE_RED_COPY, layout.as_installed_dir / FRIGATE_COPY
    texts = {nodered: _with_monitors(node_red_copy, monitors) if monitors else _read_regular(node_red_copy),
             frigate: _read_regular(frigate_copy)}
    owners = {path: _write_settings(path, text, manifest.codeowner) for path, text in texts.items()}
    _ran(run([TM_CONTROL, "migrate", "--secrets-dir", str(layout.secrets_dir), "--node-red-config", str(nodered)],
             timeout=MIGRATE_SECONDS), "tm-control migrate didn't finish on Node-RED's settings.")
    _ran(run([RUNUSER, "-u", manifest.codeowner, "--", TM_CONTROL, "migrate", "--frigate-config", str(frigate)],
             timeout=MIGRATE_SECONDS), "tm-control migrate didn't finish on Frigate's settings.")
    for path, (uid, gid, mode) in owners.items():
        _set_owner(path, uid, gid, mode)


# Wi-Fi, the first-boot files, the setup code, the logs


def forget_wifi(run) -> int:
    """Delete every saved Wi-Fi client profile. The hotspot's runs in access-point mode and is never in the list. How
    many went."""
    saved = network.saved_wifi()
    if saved is None:
        raise SealError("The seal couldn't read this unit's saved Wi-Fi networks.")
    for profile in saved:
        _ran(run(["nmcli", "connection", "delete", "uuid", profile.uuid], timeout=NMCLI_SECONDS),
             "A saved Wi-Fi network couldn't be forgotten.")
    return len(saved)


def scrub_first_boot(layout: Layout, hostname: str) -> None:
    """Write the five lines over user-data, which held the bench login and a password hash (nothing when there is no
    user-data, as on a unit installed without cloud-init), and turn cloud-init off for good. cloud-init's copy of
    user-data, its logs, and network-config are REMOVE entries of the list."""
    if not HOSTNAME.fullmatch(hostname):
        raise SealError("This unit's hostname isn't one the seal can write into user-data.")
    user_data = layout.boot_dir / "user-data"
    if os.path.lexists(user_data):
        fd, temporary = tempfile.mkstemp(dir=layout.boot_dir, prefix=".user-data.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(USER_DATA.format(hostname=hostname).encode("ascii"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, user_data)
        except BaseException:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(temporary)
            raise
        with contextlib.suppress(OSError):  # the boot partition is FAT, which may not sync a folder
            folder = os.open(layout.boot_dir, os.O_RDONLY)
            try:
                os.fsync(folder)
            finally:
                os.close(folder)
    cloud = layout.root / "etc" / "cloud"
    if cloud.is_dir() and not cloud.is_symlink():
        os.close(os.open(cloud / "cloud-init.disabled", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o644))


def _state_owner(state_dir: Path) -> str:
    uid = os.lstat(state_dir).st_uid
    if uid == 0:
        raise SealError(f"{state_dir} is owned by root, so the control app didn't make it.")
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        raise SealError(f"{state_dir} is owned by an account that doesn't exist.") from None


def new_setup_code(layout: Layout, run) -> None:
    """A new setup code: written to its root-only file, then given on standard input to `tm-control set-setup-code`
    as the state's owner, which makes the new state database. The code is in no argument and no return value."""
    owner = _state_owner(layout.state_dir)
    code = SetupCode.generate()
    _write_code_file(layout.setup_code_file, code)
    result = run([RUNUSER, "-u", owner, "--", TM_CONTROL, "set-setup-code"], input=f"{code}\n".encode("ascii"),
                 timeout=CODE_SECONDS)
    if result.returncode != 0 or result.timed_out or result.stdout.strip() != "stored":
        raise SealError("The control app didn't store the new setup code.")


def _cut(path: Path) -> None:
    try:
        fd = os.open(path, os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY)
    except FileNotFoundError:
        return
    except OSError as error:
        if error.errno == errno.ELOOP:  # a link: never followed
            return
        raise
    try:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            os.ftruncate(fd, 0)
    finally:
        os.close(fd)


def clear_logs(layout: Layout, run) -> None:
    """Rotate the journal and remove every file it closed, then cut the login records that exist to nothing."""
    for argv in (["journalctl", "--rotate"], ["journalctl", "--vacuum-time=1s"]):
        _ran(run(argv, timeout=JOURNAL_SECONDS), "The system's logs couldn't be cleared.")
    for entry in stores(layout):
        if entry.key.startswith("logs.logins."):
            _cut(entry.path)


NMCLI_NOT_ACTIVE = 10  # nmcli: the connection isn't active


def hotspot_down(profile: str, run) -> bool:
    """Take the hotspot down, so its dnsmasq exits with the leases it holds in memory and can't write them back. A
    hotspot that isn't up is already down. False when it didn't go down: the caller says so and goes on."""
    try:
        result = run(["nmcli", "connection", "down", "id", profile], timeout=NMCLI_SECONDS)
    except OSError:
        return False
    return not result.timed_out and result.returncode in (0, NMCLI_NOT_ACTIVE)


def clear_leases(layout: Layout) -> None:
    """Empty NetworkManager's leases and networks seen once more: it runs through the seal and writes them again."""
    for entry in stores(layout):
        if entry.key == "network.state":
            empty(entry.path, only=NM_STATE)


# The whole list


def carry_out(layout: Layout, manifest: Manifest, hostname: str, run) -> None:
    """Every part of the removing and resetting, in order. A link where a folder should be stops it before anything
    changes."""
    linked = links_in_place(layout)
    if linked:
        raise SealError(f"{linked[0]} is a link where the seal expects a folder.")
    if not HOSTNAME.fullmatch(hostname):
        raise SealError("This unit's hostname isn't one the seal can write into user-data.")
    restore_settings(layout, manifest, run)
    for entry in stores(layout):
        if entry.mark == REMOVE:
            if entry.contents:
                empty(entry.path, entry.keep, entry.only)
            else:
                remove(entry.path)
    forget_wifi(run)
    scrub_first_boot(layout, hostname)
    # Storing the code makes the new state database, so whether the old one went is judged before that.
    if _left_inside(layout.state_dir, (), ()):
        raise SealError("Some places still hold data: control.state.")
    new_setup_code(layout, run)
    clear_logs(layout, run)


def _left_inside(path: Path, keep: tuple[str, ...], only: tuple[str, ...]) -> bool:
    try:
        if not stat.S_ISDIR(os.lstat(path).st_mode):
            return True
    except FileNotFoundError:
        return False
    with os.scandir(path) as entries:
        return any(entry.name not in keep and (not only or matches(entry.name, only)) for entry in entries)


def leftovers(layout: Layout) -> list[str]:
    """The keys of entries that are not as the list says after carry_out: anything a REMOVE entry still holds, a
    setup code's file that isn't there (0600), user-data that isn't the five lines, and cloud-init not turned off.
    [] is a pass. A key, never a file's content."""
    found = []
    for entry in stores(layout):
        path = entry.path
        if entry.key == "network.state":
            left = False  # NetworkManager writes them again while it runs; the last step clears them once more
        elif entry.key == "control.state":
            left = _left_inside(path, NEW_STATE, ())  # emptied before the code was stored, which made these
        elif entry.mark == REMOVE:
            left = _left_inside(path, entry.keep, entry.only) if entry.contents else os.path.lexists(path)
        elif entry.reset == "setup_code":
            info = path.lstat() if os.path.lexists(path) else None
            left = info is None or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600
        elif entry.reset == "first_boot" and path.name == "user-data":
            left = os.path.lexists(path) and not user_data_scrubbed(path)
        elif entry.reset == "first_boot":
            left = (path.parent.is_dir() and not path.parent.is_symlink()) and not path.is_file()
        else:
            left = False
        if left:
            found.append(entry.key)
    return found


def user_data_scrubbed(path: Path) -> bool:
    try:
        return _USER_DATA_SHAPE.fullmatch(_read_regular(path).decode("ascii")) is not None
    except (SealError, UnicodeDecodeError):
        return False
