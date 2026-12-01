"""The hand-over folder: the chosen reference pictures, as hard links to the stored files and the two written files of
the one-picture zip, under `<state directory>/handover/<name>/reference-pictures/` for Node-RED's `tar` to read; its
life, and that removing it never removes a stored picture."""

import dataclasses
import errno
import io
import json
import os
import shutil
import stat
import zipfile

import pytest

from tests.test_pictures_store import BOOT, POINT, pictures, shot, state  # noqa: F401
from tm_control.modules.cameras import reference
from tm_control.modules.pictures import handover as handover_module
from tm_control.modules.pictures.handover import FOLDER, HANDOVER, LIFE, MOST, NAME, Handover, SameName

BAD_NAMES = ["..", "../x", "a" * 31, "a" * 33, "A" * 32, ""]


@pytest.fixture(autouse=True)
def nothing_logged(caplog):
    """The hand-over logs nothing, in any test here."""
    caplog.set_level("DEBUG")
    yield
    assert caplog.records == []


class Later:
    """A `later` that records its calls instead of starting a timer."""

    def __init__(self):
        self.calls = []

    def __call__(self, delay, call):
        self.calls.append((delay, call))


@pytest.fixture
def later():
    return Later()


@pytest.fixture
def handover(pictures, later):  # noqa: F811
    return Handover(pictures, pictures.state_dir, later)


def stored(pictures, point=POINT, **changes):  # noqa: F811
    """Keep a picture made from tests/jpegs.py's frames; the row, and the shot `Pictures.shot` gives for it at
    `point`."""
    kept = pictures.add(shot(**changes), "manual", BOOT)
    return kept, pictures.shot(kept, point)


def folder(handover, name):
    return handover.root / name / FOLDER


def mode(path) -> int:
    return stat.S_IMODE(os.lstat(path).st_mode)


def stored_file(pictures, kept, frame):  # noqa: F811
    return pictures.root / kept.id / frame


def test_make_holds_the_named_pictures_and_no_other(pictures, handover):  # noqa: F811
    first = stored(pictures)
    second = stored(pictures, camera="camera_2")
    stored(pictures, camera="camera_3")  # kept, not chosen
    name = handover.make([first, second], with_location=False)
    assert NAME.fullmatch(name)
    assert handover.root == pictures.state_dir / HANDOVER
    names = []
    for _, taken in (first, second):
        stem = reference.stem(taken)
        names += [f"{stem}_clean.jpg", f"{stem}_zones.jpg", f"{stem}.json", f"{stem}_zones.svg"]
    assert sorted(os.listdir(folder(handover, name))) == sorted(names)
    assert len(names) == 8
    assert os.listdir(handover.root / name) == [FOLDER]
    assert handover.waiting() == [name]


def test_the_views_are_hard_links_to_the_stored_files(pictures, handover):  # noqa: F811
    kept, taken = stored(pictures)
    name = handover.make([(kept, taken)], with_location=False)
    stem = reference.stem(taken)
    for view, frame in ((f"{stem}_clean.jpg", "clean.jpg"), (f"{stem}_zones.jpg", "zones.jpg")):
        linked = os.lstat(folder(handover, name) / view)
        original = os.lstat(stored_file(pictures, kept, frame))
        assert stat.S_ISREG(linked.st_mode)
        assert linked.st_ino == original.st_ino
        assert linked.st_nlink == original.st_nlink == 2


@pytest.mark.parametrize("with_location", [True, False])
def test_the_data_file_and_the_drawing_are_the_zips(pictures, handover, with_location):  # noqa: F811
    kept, taken = stored(pictures)
    name = handover.make([(kept, taken)], with_location=with_location)
    stem = reference.stem(taken)
    with zipfile.ZipFile(io.BytesIO(reference.package(taken, with_location))) as archive:
        for entry in (f"{stem}.json", f"{stem}_zones.svg"):
            assert (folder(handover, name) / entry).read_bytes() == archive.read(entry), entry
        for entry, frame in ((f"{stem}_clean.jpg", "clean.jpg"), (f"{stem}_zones.jpg", "zones.jpg")):
            assert (folder(handover, name) / entry).read_bytes() == archive.read(entry)
            assert stored_file(pictures, kept, frame).read_bytes() == archive.read(entry)


def test_modes_and_times(pictures, handover):  # noqa: F811
    kept, taken = stored(pictures)
    old_umask = os.umask(0o022)  # the modes are set, whatever the umask
    try:
        name = handover.make([(kept, taken)], with_location=False)
    finally:
        os.umask(old_umask)
    assert [mode(handover.root), mode(handover.root / name), mode(folder(handover, name))] == [0o700] * 3
    stem = reference.stem(taken)
    for written in (f"{stem}.json", f"{stem}_zones.svg"):
        path = folder(handover, name) / written
        assert mode(path) == 0o600
        assert os.lstat(path).st_mtime == taken.clean_at


def test_the_point_is_in_the_data_file_only_with_location(pictures, handover):  # noqa: F811
    kept, taken = stored(pictures, point=POINT)
    stem = reference.stem(taken)
    exact = handover.make([(kept, taken)], with_location=True)
    without = handover.make([(kept, taken)], with_location=False)
    assert json.loads((folder(handover, exact) / f"{stem}.json").read_text())["location"] == {
        "lat": POINT[0], "lon": POINT[1]}
    assert json.loads((folder(handover, without) / f"{stem}.json").read_text())["location"] is None


def test_two_pictures_with_one_stem_are_refused_and_nothing_is_left(pictures, handover, later):  # noqa: F811
    first = stored(pictures)
    second = stored(pictures)  # the same place, camera, and time: the same stem
    assert reference.stem(first[1]) == reference.stem(second[1])
    with pytest.raises(SameName):
        handover.make([first, second], with_location=False)
    assert handover.waiting() == []
    assert not handover.root.exists() or os.listdir(handover.root) == []
    assert later.calls == []
    for kept, _ in (first, second):
        assert os.lstat(stored_file(pictures, kept, "clean.jpg")).st_nlink == 1


@pytest.mark.parametrize("survey_id", ["../x", "a/b", ".."])
def test_a_stem_that_is_not_a_file_name_is_refused(pictures, handover, later, survey_id):  # noqa: F811
    kept, taken = stored(pictures)
    with pytest.raises(ValueError):
        handover.make([(kept, dataclasses.replace(taken, survey_id=survey_id))], with_location=False)
    assert not handover.root.exists() and later.calls == []


def test_a_write_that_fails_leaves_nothing(pictures, handover, later, monkeypatch):  # noqa: F811
    first = stored(pictures)
    second = stored(pictures, camera="camera_2")
    real_link = os.link
    calls = []

    def link(source, target, *args, **kwargs):
        calls.append(source)
        if len(calls) == 3:  # the second picture's first view
            raise OSError(errno.ENOSPC, "No space left on device")
        return real_link(source, target, *args, **kwargs)

    monkeypatch.setattr(os, "link", link)
    with pytest.raises(OSError):
        handover.make([first, second], with_location=False)
    assert len(calls) == 3
    assert handover.waiting() == []
    assert os.listdir(handover.root) == []
    assert later.calls == []
    for kept, _ in (first, second):
        for frame in ("clean.jpg", "zones.jpg"):
            assert os.lstat(stored_file(pictures, kept, frame)).st_nlink == 1


def test_a_fifth_folder_removes_the_oldest(pictures, handover):  # noqa: F811
    chosen = [stored(pictures)]
    made = [handover.make(chosen, with_location=False) for _ in range(MOST)]
    assert handover.waiting() == made
    for name in made:  # made within one clock tick: the order still holds
        os.utime(handover.root / name, ns=(0, 0))
    fifth = handover.make(chosen, with_location=False)
    assert handover.waiting() == made[1:] + [fifth]
    assert not (handover.root / made[0]).exists()
    sixth = handover.make(chosen, with_location=False)
    assert handover.waiting() == made[2:] + [fifth, sixth]


def test_make_asks_for_its_drop_after_an_hour(pictures, handover, later):  # noqa: F811
    name = handover.make([stored(pictures)], with_location=False)
    assert LIFE == 3600.0
    assert [delay for delay, _ in later.calls] == [3600.0]
    later.calls[0][1]()
    assert handover.waiting() == [] and not (handover.root / name).exists()
    later.calls[0][1]()  # again: nothing there, nothing happens
    assert handover.root.is_dir()


def test_removing_a_folder_leaves_the_stored_files(pictures, handover):  # noqa: F811
    chosen = [stored(pictures), stored(pictures, camera="camera_2")]
    before = {
        (kept.id, frame): stored_file(pictures, kept, frame).read_bytes()
        for kept, _ in chosen for frame in ("clean.jpg", "zones.jpg")
    }

    def still_there():
        for (picture_id, frame), data in before.items():
            path = pictures.root / picture_id / frame
            assert os.lstat(path).st_nlink == 1
            assert path.read_bytes() == data

    handover.drop(handover.make(chosen, with_location=True))
    assert handover.waiting() == []
    still_there()
    handover.make(chosen, with_location=True)
    handover.make(chosen, with_location=False)
    assert handover.clear() == 2
    assert handover.waiting() == []
    still_there()
    assert pictures.sweep() == (0, 0)  # the store is whole


def test_clear_never_removes_the_handover_folder_itself(pictures, handover):  # noqa: F811
    assert handover.clear() == 0  # none yet: it is made, 0700
    assert mode(handover.root) == 0o700
    handover.make([stored(pictures)], with_location=False)
    inode = os.lstat(handover.root).st_ino
    (handover.root / "stray").write_bytes(b"x")
    os.symlink(pictures.root, handover.root / "a-link")  # removed as a link; what it points at stays
    assert handover.clear() == 3
    assert os.lstat(handover.root).st_ino == inode
    assert os.listdir(handover.root) == [] and handover.waiting() == []
    assert pictures.root.is_dir() and pictures.all() != []
    assert handover.clear() == 0
    assert os.lstat(handover.root).st_ino == inode


def test_clear_goes_on_past_an_entry_it_cannot_remove_and_then_raises(pictures, handover, monkeypatch):  # noqa: F811
    chosen = [stored(pictures)]
    first = handover.make(chosen, with_location=False)
    second = handover.make(chosen, with_location=False)
    real = shutil.rmtree

    def rmtree(path, *args, **kwargs):
        if os.path.basename(path) == first:
            raise PermissionError(errno.EACCES, "Permission denied")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", rmtree)
    with pytest.raises(PermissionError):
        handover.clear()
    assert not (handover.root / second).exists()
    assert handover.waiting() == [first]


@pytest.mark.parametrize("bad", BAD_NAMES)
def test_only_a_name_makes_a_path(pictures, handover, monkeypatch, bad):  # noqa: F811
    good = handover.make([stored(pictures)], with_location=False)

    def refuse(*args, **kwargs):
        raise AssertionError("nothing is touched for a bad name")

    monkeypatch.setattr(shutil, "rmtree", refuse)
    monkeypatch.setattr(os, "unlink", refuse)
    monkeypatch.setattr(os, "lstat", refuse)
    monkeypatch.setattr(os, "scandir", refuse)
    handover.drop(bad)
    monkeypatch.undo()
    assert handover.waiting() == [good]


def test_a_name_that_is_not_there_is_nothing(pictures, handover):  # noqa: F811
    handover.drop("0" * 32)  # with no handover folder at all
    good = handover.make([stored(pictures)], with_location=False)
    handover.drop("0" * 32)
    assert handover.waiting() == [good]


def test_the_handover_logs_nothing(pictures, handover, later, monkeypatch, caplog):  # noqa: F811
    """Every method, including the failing paths; the autouse fixture checks the records too."""
    first = stored(pictures)
    name = handover.make([first], with_location=True)
    handover.waiting()
    later.calls[0][1]()
    handover.drop(name), handover.drop("../x"), handover.drop("0" * 32)
    with pytest.raises(SameName):
        handover.make([first, first], with_location=False)
    monkeypatch.setattr(os, "link", lambda *args, **kwargs: (_ for _ in ()).throw(OSError(errno.EIO, "I/O error")))
    with pytest.raises(OSError):
        handover.make([first], with_location=False)
    monkeypatch.undo()
    for _ in range(MOST + 1):
        handover.make([first], with_location=False)
    handover.clear()
    assert caplog.records == []


def test_the_timer_is_a_daemon_that_calls_back(monkeypatch):
    started = []

    class Timer:
        def __init__(self, delay, call):
            self.delay, self.call, self.daemon = delay, call, False

        def start(self):
            started.append(self)

    monkeypatch.setattr(handover_module.threading, "Timer", Timer)
    calls = []
    handover_module._later(LIFE, lambda: calls.append("dropped"))
    [timer] = started
    assert (timer.delay, timer.daemon) == (LIFE, True)
    timer.call()
    assert calls == ["dropped"]


def test_the_app_holds_the_handover(settings):
    from tm_control.app import create_app

    app = create_app(settings)
    assert isinstance(app.state.handover, Handover)
    assert app.state.handover.pictures is app.state.pictures
    assert app.state.handover.root == settings.state_dir / HANDOVER
