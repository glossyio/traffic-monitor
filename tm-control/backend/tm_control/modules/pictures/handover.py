"""The hand-over folder: the reference pictures an administrator chose for a database download, where Node-RED's `tar`
reads them, `<state directory>/handover/<name>/reference-pictures/`. For each picture it holds, named by the picture's
stem, the two stored views as hard links (the same files, no copy), and the data file and the drawing as the
one-picture zip has them.

The views are hard links, so removing a folder must remove names and never a stored file: `shutil.rmtree` unlinks what
it finds and follows no link. A path under `handover` is built only from a name that matched NAME, or from an entry
`clear` found there. The control app never removes `handover` itself: Node-RED's container mounts it, and a folder
made again would leave the container looking at the old one.

A folder lives LIFE seconds, at most MOST wait (Node-RED holds at most four copy requests), and every folder goes when
the control app starts and when a picture or a place is deleted. One lock keeps `make`, `drop`, and `clear` apart. The
written files are not synced: the start clears everything here, so nothing has to outlive the process. Nothing here
logs.
"""

import errno
import functools
import os
import re
import secrets
import threading
from collections.abc import Callable
from pathlib import Path

from tm_control.modules.cameras import reference
from tm_control.modules.cameras.reference import Shot
from tm_control.modules.pictures.store import Pictures, Stored, _remove

HANDOVER = "handover"  # the directory under the state directory
FOLDER = "reference-pictures"  # the directory in a folder that `tar` puts in the archive
NAME = re.compile(r"[0-9a-f]{32}")
LIFE = 3600.0  # seconds a folder waits for its download
MOST = 4  # the most folders that wait
_STEM = re.compile(r"[A-Za-z0-9_-]+")  # what reference.stem gives; checked before it names a file


class SameName(Exception):
    """Two pictures in one request with the same stem: their files would have the same names."""


def _later(delay: float, call: Callable[[], None]) -> None:
    """Run `call` after `delay` seconds, on a daemon timer that ends with the process."""
    timer = threading.Timer(delay, call)
    timer.daemon = True
    timer.start()


def _mkdir(path: Path) -> None:
    """A new directory, 0700 whatever the umask."""
    os.mkdir(path, 0o700)
    os.chmod(path, 0o700)


def _put(path: Path, data: bytes, when: float) -> None:
    """A new file, 0600 whatever the umask, with `when` (Unix seconds) as its times."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.fchmod(fd, 0o600)
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]
        os.utime(fd, (when, when))
    finally:
        os.close(fd)


class Handover:
    def __init__(
        self,
        pictures: Pictures,
        state_dir: Path,
        later: Callable[[float, Callable[[], None]], None] = _later,
    ):
        self.pictures = pictures
        self.root = Path(state_dir) / HANDOVER
        self.later = later  # asks for a folder's drop after LIFE
        self._made: list[str] = []  # the folders this process made, oldest first
        self._lock = threading.RLock()  # reentrant: a `later` that ran its call at once would drop under make's hold

    def make(self, shots: list[tuple[Stored, Shot]], with_location: bool) -> str:
        """A folder of these pictures, and its name: each picture's two views linked, and its data file (the shot's
        point in it only `with_location`) and drawing written, dated with its clean view's time. The oldest folders go
        first, so that at most MOST wait with this one, and its drop is asked for after LIFE. SameName when two
        pictures share a stem; on that or any error, nothing of this folder is left and the error is raised."""
        stems = [reference.stem(shot) for _, shot in shots]
        if len(set(stems)) < len(stems):
            raise SameName
        if not all(_STEM.fullmatch(stem) for stem in stems):
            raise ValueError("not a file name")
        with self._lock:
            self._make_root()
            waiting = self._waiting()
            for old in waiting[:max(0, len(waiting) - MOST + 1)]:
                self._drop(old)
            name = secrets.token_hex(16)
            directory = self.root / name
            _mkdir(directory)
            self._made.append(name)
            try:
                folder = directory / FOLDER
                _mkdir(folder)
                for (stored, shot), stem in zip(shots, stems, strict=True):
                    for frame, view in (("clean.jpg", f"{stem}_clean.jpg"), ("zones.jpg", f"{stem}_zones.jpg")):
                        if not self.pictures.link(stored.id, frame, folder / view):
                            raise FileNotFoundError(errno.ENOENT, "a stored picture is gone")
                    data, drawing = reference.written(shot, with_location)
                    _put(folder / f"{stem}.json", data, shot.clean_at)
                    _put(folder / f"{stem}_zones.svg", drawing, shot.clean_at)
                self.later(LIFE, functools.partial(self.drop, name))
            except BaseException:
                try:
                    self._drop(name)
                except OSError:
                    pass  # the next clear, or a fifth make, takes it
                raise
        return name

    def drop(self, name: str) -> None:
        """Remove a folder. A name that doesn't match NAME, or isn't there, does nothing; a failure leaves it to the
        next clear, or to a fifth make."""
        if not isinstance(name, str) or not NAME.fullmatch(name):
            return
        with self._lock:
            try:
                self._drop(name)
            except OSError:
                pass

    def clear(self) -> int:
        """Remove every entry under `handover`, folder or not, and answer how many went. `handover` is made (0700)
        when it is missing and is never removed. An entry that can't be removed doesn't stop the others; the first
        such error is raised after."""
        with self._lock:
            self._make_root()
            with os.scandir(self.root) as found:
                names = [entry.name for entry in found]
            removed, failed = 0, None
            for name in names:
                try:
                    removed += int(_remove(self.root / name))
                except OSError as error:
                    failed = failed or error
            self._made = [name for name in self._made if name not in names]
            if failed is not None:
                raise failed
            return removed

    def waiting(self) -> list[str]:
        """The folders there, oldest first."""
        with self._lock:
            return self._waiting()

    def _make_root(self) -> None:
        try:
            os.mkdir(self.root, 0o700)
        except FileExistsError:
            pass
        os.chmod(self.root, 0o700)

    def _drop(self, name: str) -> None:
        _remove(self.root / name)
        if name in self._made:
            self._made.remove(name)

    def _waiting(self) -> list[str]:
        """The folders there, oldest first: any this process didn't make (a stray), by modified time, then name; then
        its own in the order it made them, which holds when two were made within one tick of the clock."""
        try:
            with os.scandir(self.root) as found:
                there = {
                    entry.name: entry.stat(follow_symlinks=False).st_mtime_ns
                    for entry in found
                    if NAME.fullmatch(entry.name) and entry.is_dir(follow_symlinks=False)
                }
        except FileNotFoundError:
            return []
        self._made = [name for name in self._made if name in there]
        strays = sorted((name for name in there if name not in self._made), key=lambda name: (there[name], name))
        return strays + self._made
