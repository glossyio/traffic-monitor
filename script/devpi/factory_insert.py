"""The printed card for a unit's box: one HTML page made from a template, written only to memory-backed storage,
opened for the person to print, and deleted whatever they answer.

Nothing here prints, logs, or keeps a value of a card. An error about a card quotes none of it.
"""

import html
import json
import os
import re
import shlex
import shutil
import string
import subprocess
from pathlib import Path

from devlog import DevPiError

FIELDS = ("hostname", "local_url", "hotspot_name", "hotspot_password", "hotspot_url", "setup_code",
          "system_user", "system_password", "device_id", "tm_version", "rehearsal")
REQUIRED = ("hotspot_name", "hotspot_password", "setup_code", "system_user", "system_password")
CARD_KEYS = {"hostname", "local_url", "hotspot", "claimed", "setup_code", "system_user", "system_password",
             "device_id", "tm_version", "token_set"}  # the seal's card line
DEFAULT_TEMPLATE = Path(__file__).with_name("insert-template.html")
USER_TEMPLATE = "~/.config/traffic-monitor/insert-template.html"
REHEARSAL = "Rehearsal unit: not for shipping"
FOLDER = "tm-factory"
MEMORY = ("tmpfs", "ramfs")
NO_MEMORY = ("there is no memory-backed folder for the page ($XDG_RUNTIME_DIR isn't set, or isn't tmpfs). The page "
             "is never written to a disk.")
NOT_THE_CARD = "the unit's card isn't what this command expects"
COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)  # an unclosed one hides the rest of the page
PAGE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
SNAP_BIN = Path("/snap/bin")
SNAP_DESKTOP = Path("/var/lib/snapd/desktop/applications")  # where snapd puts a snap's desktop files
SNAP_NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?")
DESKTOP_FILE = re.compile(r"[A-Za-z0-9._-]+\.desktop")
OPEN_WAIT = 10  # seconds an opener may take to hand the page over; one still running then has it open


def template_path():
    """$TM_FACTORY_INSERT, else the person's own copy when there is one, else the default."""
    if os.environ.get("TM_FACTORY_INSERT"):
        return Path(os.environ["TM_FACTORY_INSERT"]).expanduser()
    user = Path(USER_TEMPLATE).expanduser()
    return user if user.is_file() else DEFAULT_TEMPLATE


def load_template(path):
    """The template, refused when it names a value the page doesn't have, or doesn't show one a card needs."""
    path = Path(path)
    try:
        template = string.Template(path.read_text())
    except (OSError, UnicodeDecodeError) as exc:
        why = getattr(exc, "strerror", None) or type(exc).__name__
        raise DevPiError(f"the insert template ({path}) couldn't be read ({why}).") from None
    if not template.is_valid():
        raise DevPiError(f"the insert template ({path}) has a $ that isn't a placeholder; write $$ for a dollar sign.")
    named = template.get_identifiers()
    for word in named:
        if word not in FIELDS:
            raise DevPiError(f"the insert template ({path}) names ${word}, which isn't one of the page's values: "
                             f"{', '.join(FIELDS)}")
    shown = string.Template(COMMENT.sub("", template.template)).get_identifiers()  # a comment shows nothing
    for word in REQUIRED:
        if word not in shown:
            raise DevPiError(f"the insert template ({path}) doesn't show ${word}. A page without it is a lost card.")
    return template


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def read_card(line):
    """The seal's one JSON line, checked. Anything else is refused, quoting nothing of it."""
    try:
        card = json.loads(line)
    except ValueError:
        raise DevPiError(NOT_THE_CARD) from None
    if not isinstance(card, dict) or not CARD_KEYS <= set(card):
        raise DevPiError(NOT_THE_CARD)
    hotspot = card["hotspot"]
    if (card["claimed"] is not False or not isinstance(hotspot, dict)
            or not all(_text(hotspot.get(key)) for key in ("name", "password", "url"))
            or not all(_text(card[key]) for key in ("hostname", "setup_code", "system_user", "system_password"))):
        raise DevPiError(NOT_THE_CARD)
    return card


def fields(card, rehearsal):
    """The page's values, each a string."""
    hotspot = card.get("hotspot") or {}

    def text(value):
        return "" if value is None else str(value)

    return {"hostname": text(card.get("hostname")), "local_url": text(card.get("local_url")),
            "hotspot_name": text(hotspot.get("name")), "hotspot_password": text(hotspot.get("password")),
            "hotspot_url": text(hotspot.get("url")), "setup_code": text(card.get("setup_code")),
            "system_user": text(card.get("system_user")), "system_password": text(card.get("system_password")),
            "device_id": text(card.get("device_id")), "tm_version": text(card.get("tm_version")),
            "rehearsal": REHEARSAL if rehearsal else ""}


def render(template, values):
    return template.substitute({name: html.escape(value) for name, value in values.items()})


def filesystem_type(path):
    """The file system type of the mount that holds path, from /proc/self/mountinfo."""
    path = Path(path).resolve()
    best, kind = None, None
    with open("/proc/self/mountinfo") as mounts:
        for line in mounts:
            before, _, after = line.partition(" - ")
            point = Path(before.split()[4].encode().decode("unicode_escape"))
            if (path == point or point in path.parents) and (best is None or len(point.parts) > len(best.parts)):
                best, kind = point, after.split()[0]
    return kind


def _runtime():
    base = os.environ.get("XDG_RUNTIME_DIR")
    return Path(base) if base else None


def _own_folder(folder):
    """Make folder, mode 0700, when missing; refused unless it is a folder of the user's, not a link."""
    try:
        folder.mkdir(mode=0o700, exist_ok=True)
        if folder.is_symlink() or not folder.is_dir() or folder.stat().st_uid != os.getuid():
            raise DevPiError(f"{folder} isn't a folder of yours. Remove it and try again.")
        folder.chmod(0o700)
    except OSError as exc:
        raise DevPiError(f"the page's folder ({folder}) couldn't be made ({exc.strerror}).") from None


def _is_snap(name):
    return bool(SNAP_NAME.fullmatch(name))


def opener_snap():
    """The snap the opener runs, or None. A browser installed as a snap reads only its own part of XDG_RUNTIME_DIR:
    a program in /snap/bin, a short script that runs one (Ubuntu's /usr/bin/firefox), or, for xdg-open, the default
    browser when its desktop file is a snap's."""
    try:
        argv = opener()
    except DevPiError:
        return None
    found = Path(shutil.which(argv[0]))
    if found.parent == SNAP_BIN:
        name = found.name.split(".")[0]
        return name if _is_snap(name) else None
    if found.name == "xdg-open":
        try:
            answer = subprocess.run(["xdg-mime", "query", "default", "text/html"], capture_output=True, text=True,
                                    timeout=10, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None
        desktop = answer.stdout.strip() if answer.returncode == 0 else ""
        if not DESKTOP_FILE.fullmatch(desktop) or not (SNAP_DESKTOP / desktop).is_file():
            return None
        name = desktop.split("_")[0]
        return name if _is_snap(name) else None
    try:
        with open(found, "rb") as program:
            start = program.read(4096)
    except OSError:
        return None
    name = found.name.split(".")[0]
    if start.startswith(b"#!") and f"{SNAP_BIN}/{name}".encode() in start and _is_snap(name):
        return name
    return None


def page_dir():
    """$XDG_RUNTIME_DIR/tm-factory, or for an opener that is a snap $XDG_RUNTIME_DIR/snap.<name>/tm-factory; mode
    0700, made when missing; refused unless it is on tmpfs or ramfs."""
    runtime = _runtime()
    if runtime is None or not runtime.is_dir() or filesystem_type(runtime) not in MEMORY:
        raise DevPiError(NO_MEMORY)
    snap = opener_snap()
    base = runtime / f"snap.{snap}" if snap else runtime
    if snap:
        _own_folder(base)
    folder = base / FOLDER
    _own_folder(folder)
    if filesystem_type(folder) not in MEMORY:
        raise DevPiError(NO_MEMORY)
    return folder


def write_page(text, name):
    """insert-<name>.html in page_dir(), mode 0600, never over a file or a link that is there."""
    if not PAGE_NAME.fullmatch(name):
        raise DevPiError(f"{name!r} isn't a unit's name")
    path = page_dir() / f"insert-{name}.html"
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        raise DevPiError(f"a page for {name} is already in {path.parent}.") from None
    except OSError as exc:
        raise DevPiError(f"the page couldn't be written ({exc.strerror}).") from None
    try:
        with os.fdopen(descriptor, "w") as page:
            page.write(text)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def remove_pages():
    """Delete every file in the page's folder, and in the folder inside any snap's runtime folder, whichever opener is
    set now; a snap's page folder goes too. How many files went. No folder is none."""
    runtime = _runtime()
    if runtime is None or not runtime.is_dir():
        return 0
    removed = 0
    for folder in [runtime / FOLDER, *sorted(runtime.glob(f"snap.*/{FOLDER}"))]:
        if not folder.is_dir() or folder.is_symlink() or folder.parent.is_symlink():
            continue
        for entry in folder.iterdir():
            try:
                entry.unlink()
                removed += 1
            except IsADirectoryError:
                shutil.rmtree(entry, ignore_errors=True)
                removed += 1
            except FileNotFoundError:
                pass
        if folder.parent != runtime:
            try:
                folder.rmdir()
            except OSError:
                pass
    return removed


def opener():
    """The command that opens the page: $TM_FACTORY_OPEN split as a shell would, else xdg-open."""
    argv = shlex.split(os.environ.get("TM_FACTORY_OPEN") or "") or ["xdg-open"]
    if shutil.which(argv[0]) is None:
        raise DevPiError(f"the program that opens the page ({argv[0]}) isn't installed. Install it, or set "
                         "TM_FACTORY_OPEN to one that is.")
    return argv


def open_page(path, popen=subprocess.Popen):
    """Open the page with no shell, the path the last argument. An opener that exits with a status other than 0 is an
    error; one still running after OPEN_WAIT seconds has the page open."""
    process = popen([*opener(), str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        status = process.wait(timeout=OPEN_WAIT)
    except subprocess.TimeoutExpired:
        return
    if status:
        raise DevPiError(f"the page couldn't be opened (exit {status})")
