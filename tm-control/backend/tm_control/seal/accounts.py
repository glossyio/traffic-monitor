"""The system password, the bench login, the SSH keys, and SSH: the steps of the last step, after the answer
(LATER_RESETS), and what the check and the last step read about accounts. The password goes to chpasswd on standard input: it is in no argument, file,
log line, or error."""

import contextlib
import os
import re
import secrets
import stat
import tempfile
import time
from collections.abc import Iterable
from pathlib import Path

from tm_control.core.auth import SetupCode
from tm_control.seal import SealError
from tm_control.seal.stores import Layout

LATER_RESETS = frozenset({"system_password", "bench_login", "keys", "ssh"})
CHPASSWD = "/usr/sbin/chpasswd"
ACCOUNT_NAME = re.compile(r"[a-z_][a-z0-9_.-]{0,31}")
KEY_NAMES = ("authorized_keys", "authorized_keys2")  # the files sshd reads by default
SSH_SERVICE, SSH_SOCKET = "ssh.service", "ssh.socket"
OFF_WHEN_ACTIVE = frozenset({"inactive", "failed"})
OFF_WHEN_ENABLED = frozenset({"disabled", "masked", "masked-runtime"})
USERDEL_NO_SUCH_USER, USERDEL_LOGGED_IN, USERDEL_TRIES = 6, 8, 3
COMMAND_SECONDS, SYSTEMCTL_SECONDS = 30, 90

pause = time.sleep  # tests replace it


def _ok(result) -> bool:
    return result.returncode == 0 and not result.timed_out


# The system password


def new_password() -> str:
    """Three groups of four from the setup code's alphabet, joined by "-"."""
    return "-".join("".join(secrets.choice(SetupCode.ALPHABET) for _ in range(4)) for _ in range(3))


def set_password(user: str, password: str, run) -> None:
    """Set an account's password with chpasswd, the pair on standard input. A failure says so without the password."""
    if not ACCOUNT_NAME.fullmatch(user) or user == "root":
        raise SealError("The system account's name isn't one the seal sets a password for.")
    if any(char in password for char in ":\r\n"):
        raise SealError("The new password has a character chpasswd can't take.")
    if not _ok(run([CHPASSWD], input=f"{user}:{password}\n".encode("utf-8"), timeout=COMMAND_SECONDS)):
        raise SealError("The system account's password couldn't be set.")


def _hashes(shadow_text: str) -> Iterable[tuple[str, str]]:
    for line in shadow_text.splitlines():
        fields = line.split(":")
        if len(fields) >= 2 and fields[0]:
            yield fields[0], fields[1]


def read_shadow(layout: Layout) -> str | None:
    """/etc/shadow's text, not through a link; None when it can't be read."""
    try:
        fd = os.open(layout.root / "etc" / "shadow", os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError):
        return None


def working_passwords(shadow_text: str) -> list[str]:
    """The accounts whose password field holds a hash: not empty, and starting with neither "!" (locked) nor "*"."""
    return [name for name, hashed in _hashes(shadow_text) if hashed and not hashed.startswith(("!", "*"))]


def empty_passwords(shadow_text: str) -> list[str]:
    """The accounts whose password field is empty, which lets some logins in with no password at all."""
    return [name for name, hashed in _hashes(shadow_text) if not hashed]


def homes(layout: Layout, entries) -> list[Path]:
    """The home folder of each account given, under the layout's root; a home that isn't an absolute path is left
    out."""
    return [layout.root / Path(entry.pw_dir).relative_to("/") for entry in entries if Path(entry.pw_dir).is_absolute()]


def key_files(layout: Layout, homes: Iterable[Path]) -> list[Path]:
    """The authorized_keys files that exist (a link counts), in root's home and each home given."""
    found = []
    for home in (layout.root / "root", *homes):
        for name in KEY_NAMES:
            path = Path(home) / ".ssh" / name
            if os.path.lexists(path) and path not in found:
                found.append(path)
    return found


def remove_keys(layout: Layout, homes: Iterable[Path]) -> int:
    """Remove every file key_files finds; how many went. A key file that is a link is unlinked, never followed, and a
    .ssh folder that is a link is refused before anything goes."""
    found = key_files(layout, homes)
    linked = linked_key_folders(layout, homes)
    if linked:
        raise SealError(f"{linked[0]} is a link where the seal expects a folder.")
    for path in found:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)
    return len(found)


def linked_key_folders(layout: Layout, homes: Iterable[Path]) -> list[Path]:
    """Each .ssh folder that is a link and holds a key file remove_keys would find: it refuses those."""
    found = []
    for path in key_files(layout, homes):
        if path.parent.is_symlink() and path.parent not in found:
            found.append(path.parent)
    return found


# The bench login


def _is_rule(line: str) -> bool:
    text = line.strip()
    return bool(text) and (not text.startswith("#") or text.startswith(("#include ", "#includedir ")))


def _replace(path: Path, text: str, info: os.stat_result) -> None:
    # The temporary name has a dot in it, so sudo passes over it while it exists.
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fchmod(handle.fileno(), stat.S_IMODE(info.st_mode))
            os.fchown(handle.fileno(), info.st_uid, info.st_gid)
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)
        raise


def _drop_rules(name: str, folder: Path) -> None:
    """Drop the lines that start with the account's name from each file in folder. A file left with no rule goes; a
    link, or a file with no such line, is left alone."""
    starts = re.compile(rf"\s*{re.escape(name)}\s")
    try:
        with os.scandir(folder) as found:
            paths = [Path(entry.path) for entry in found if entry.is_file(follow_symlinks=False)]
    except FileNotFoundError:
        return
    for path in paths:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, encoding="utf-8") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode):
                continue
            lines = handle.read().splitlines(keepends=True)
        kept = [line for line in lines if not starts.match(line)]
        if len(kept) == len(lines):
            continue
        if any(_is_rule(line) for line in kept):
            _replace(path, "".join(kept), info)
        else:
            os.unlink(path)


def remove_login(name: str, layout: Layout, run) -> None:
    """Remove the bench login: its sudo rule (checked with visudo), its sessions, and the account with its home. An
    account that is already gone is a pass."""
    if not ACCOUNT_NAME.fullmatch(name) or name == "root":
        raise SealError("--bench-login names no account the seal can remove.")
    _drop_rules(name, layout.root / "etc" / "sudoers.d")
    if not _ok(run(["visudo", "-c"], timeout=COMMAND_SECONDS)):
        raise SealError("visudo found a problem in sudo's rules after the bench login's rule was removed.")
    for argv in (["loginctl", "terminate-user", name], ["pkill", "-KILL", "-u", name]):
        with contextlib.suppress(OSError):  # no session, or no process, is what this step wants
            run(argv, timeout=COMMAND_SECONDS)
    for attempt in range(USERDEL_TRIES):
        result = run(["userdel", "-r", name], timeout=COMMAND_SECONDS)
        if not result.timed_out and result.returncode in (0, USERDEL_NO_SUCH_USER):
            return
        if result.timed_out or result.returncode != USERDEL_LOGGED_IN or attempt == USERDEL_TRIES - 1:
            raise SealError("The bench login couldn't be removed.")
        pause(1)
        with contextlib.suppress(OSError):
            run(["pkill", "-KILL", "-u", name], timeout=COMMAND_SECONDS)


# SSH


def ssh_off(run) -> None:
    """Stop and disable SSH, and its socket when it is loaded; then systemd must say that neither is on."""
    if not _ok(run(["systemctl", "disable", "--now", SSH_SERVICE], timeout=SYSTEMCTL_SECONDS)):
        raise SealError("SSH couldn't be turned off.")
    units = [SSH_SERVICE]
    shown = run(["systemctl", "show", "--property=LoadState", "--value", SSH_SOCKET], timeout=SYSTEMCTL_SECONDS)
    if _ok(shown) and shown.stdout.strip() == "loaded":
        if not _ok(run(["systemctl", "disable", "--now", SSH_SOCKET], timeout=SYSTEMCTL_SECONDS)):
            raise SealError("SSH's socket couldn't be turned off.")
        units.append(SSH_SOCKET)
    active = run(["systemctl", "is-active", *units], timeout=SYSTEMCTL_SECONDS).stdout.split()
    enabled = run(["systemctl", "is-enabled", *units], timeout=SYSTEMCTL_SECONDS).stdout.split()
    if len(active) != len(units) or len(enabled) != len(units) or not set(active) <= OFF_WHEN_ACTIVE \
            or not set(enabled) <= OFF_WHEN_ENABLED:
        raise SealError("SSH is still on after the seal turned it off.")
