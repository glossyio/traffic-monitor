"""The config watch: the thread that makes the unattended reconcile when the app starts and after each change to
config.yml. claimed and run are plain functions here and the clock is a number, so nothing sleeps but the thread test."""

import logging
import threading

import pytest

from tm_control.modules.location import watch
from tm_control.modules.location.watch import INTERVAL, RUNS_MAX, WINDOW, ConfigWatch, signature

OK = (None, None)
FAILED = "The reconcile after a change to config.yml failed: %s"
AGAIN = "The reconcile after a change to config.yml works again (it had failed: %s)"
LIMIT = "20 reconciles of config.yml in 60 seconds: the next one waits"


class Unit:
    """A file, a claim, and a run that counts its calls and answers `result`, or raises it."""

    def __init__(self, tmp_path, claimed=True, result=OK):
        self.path = tmp_path / "config.yml"
        self.path.write_text("a: 1\n")
        self.claimed, self.result, self.runs, self.now = claimed, result, 0, 0.0
        self.watch = ConfigWatch(self.path, self._claimed, self._run, clock=lambda: self.now)

    def _claimed(self):
        if isinstance(self.claimed, Exception):
            raise self.claimed
        return self.claimed

    def _run(self):
        self.runs += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def change(self):
        self.path.write_text(self.path.read_text() + "#\n")  # another size, whatever the clock's tick


def messages(caplog):
    return [record.getMessage() for record in caplog.records if record.name == watch.__name__]


def test_the_numbers():
    assert (INTERVAL, RUNS_MAX, WINDOW) == (0.5, 20, 60.0)


def test_the_signature_is_the_inode_the_size_and_the_time(tmp_path):
    path = tmp_path / "config.yml"
    assert signature(path) is None
    path.write_text("a: 1\n")
    found = path.stat()
    assert signature(path) == (found.st_ino, found.st_size, found.st_mtime_ns)


def test_the_first_look_runs_and_an_unchanged_file_does_not(tmp_path):
    unit = Unit(tmp_path)
    assert [unit.watch.run_once() for _ in range(3)] == [True, False, False]
    assert unit.runs == 1


def test_a_change_runs_once_and_so_does_a_file_swapped_in_with_the_same_text(tmp_path):
    unit = Unit(tmp_path)
    unit.watch.run_once()
    unit.change()
    assert [unit.watch.run_once(), unit.watch.run_once()] == [True, False]
    swapped = unit.path.with_name("new")
    swapped.write_text(unit.path.read_text())
    swapped.replace(unit.path)  # as the installer and the control app write it: a new inode
    assert [unit.watch.run_once(), unit.watch.run_once()] == [True, False]
    assert unit.runs == 3


def test_a_missing_file_gets_one_run_and_another_when_it_is_back(tmp_path):
    unit = Unit(tmp_path)
    unit.path.unlink()
    assert [unit.watch.run_once(), unit.watch.run_once()] == [True, False]  # the run answers for the file itself
    unit.path.write_text("a: 1\n")
    assert unit.watch.run_once() is True


def test_an_unclaimed_unit_is_left_alone(tmp_path):
    unit = Unit(tmp_path, claimed=False)
    assert unit.watch.run_once() is False
    unit.change()
    assert unit.watch.run_once() is False
    unit.claimed = True  # the claim reconciles by itself: no run for a file already looked at
    assert unit.watch.run_once() is False and unit.runs == 0
    unit.change()
    assert unit.watch.run_once() is True and unit.runs == 1


def test_a_write_in_progress_is_tried_again_and_logs_nothing(tmp_path, caplog):
    unit = Unit(tmp_path, result=None)
    with caplog.at_level(logging.INFO, logger=watch.__name__):
        assert [unit.watch.run_once() for _ in range(RUNS_MAX + 5)] == [False] * (RUNS_MAX + 5)
        assert unit.runs == RUNS_MAX + 5  # not counted toward the limit
        unit.result = OK
        assert [unit.watch.run_once(), unit.watch.run_once()] == [True, False]
    assert messages(caplog) == []


@pytest.mark.parametrize("result", [("ConfigError", None), (None, "ConfigError"), ("ConfigError", "RuntimeError")])
def test_a_failed_run_is_logged_by_class_once_and_waits_for_the_next_change(tmp_path, caplog, result):
    unit = Unit(tmp_path, result=result)
    with caplog.at_level(logging.INFO, logger=watch.__name__):
        assert [unit.watch.run_once(), unit.watch.run_once()] == [True, False]
        unit.change()
        assert unit.watch.run_once() is True  # the same class again: no second line
        unit.result = OK
        unit.change()
        assert unit.watch.run_once() is True
    assert messages(caplog) == [FAILED % "ConfigError", AGAIN % "ConfigError"]
    assert unit.runs == 3


def test_a_new_class_is_logged_again(tmp_path, caplog):
    unit = Unit(tmp_path, result=("ConfigError", None))
    with caplog.at_level(logging.INFO, logger=watch.__name__):
        unit.watch.run_once()
        unit.result = (None, "OperationalError")
        unit.change()
        unit.watch.run_once()
    assert messages(caplog) == [FAILED % "ConfigError", FAILED % "OperationalError"]


@pytest.mark.parametrize("where", ["claimed", "result"])
def test_a_look_never_raises_and_tries_again(tmp_path, caplog, where):
    unit = Unit(tmp_path)
    setattr(unit, where, RuntimeError("synthetic 45.52252"))
    with caplog.at_level(logging.INFO, logger=watch.__name__):
        assert [unit.watch.run_once(), unit.watch.run_once()] == [False, False]
        setattr(unit, where, True if where == "claimed" else OK)
        assert [unit.watch.run_once(), unit.watch.run_once()] == [True, False]
    assert messages(caplog) == [FAILED % "RuntimeError", AGAIN % "RuntimeError"]
    assert "45" not in caplog.text


def test_at_most_twenty_runs_in_a_minute(tmp_path, caplog):
    unit = Unit(tmp_path)
    with caplog.at_level(logging.INFO, logger=watch.__name__):
        for _ in range(RUNS_MAX):
            unit.change()
            assert unit.watch.run_once() is True
        unit.change()
        unit.now = WINDOW - 0.5
        assert [unit.watch.run_once(), unit.watch.run_once()] == [False, False]
        assert unit.runs == RUNS_MAX and messages(caplog) == [LIMIT]
        unit.now = WINDOW
        assert unit.watch.run_once() is True and unit.runs == RUNS_MAX + 1
    assert messages(caplog) == [LIMIT]


def test_looks_that_raise_count_toward_the_limit(tmp_path):
    unit = Unit(tmp_path, result=RuntimeError("synthetic"))
    for _ in range(RUNS_MAX + 5):
        unit.watch.run_once()
    assert unit.runs == RUNS_MAX


def test_a_claim_that_cant_be_read_is_asked_again_and_spends_nothing(tmp_path, caplog):
    unit = Unit(tmp_path, claimed=RuntimeError("synthetic"))
    with caplog.at_level(logging.INFO, logger=watch.__name__):
        assert [unit.watch.run_once() for _ in range(RUNS_MAX * 3)] == [False] * (RUNS_MAX * 3)
        assert len(unit.watch._runs) == 0
        unit.claimed = True
        assert unit.watch.run_once() is True  # at once: nothing was spent
    assert messages(caplog) == [FAILED % "RuntimeError", AGAIN % "RuntimeError"]


def test_the_runs_own_save_gets_one_more_look(tmp_path):
    unit = Unit(tmp_path)
    saves = iter([True])

    def run():
        unit.runs += 1
        if next(saves, False):
            unit.change()  # the run put something back
        return OK

    unit.watch = ConfigWatch(unit.path, lambda: True, run)
    assert [unit.watch.run_once() for _ in range(3)] == [True, True, False]


def test_the_loop_looks_every_half_second(tmp_path):
    unit = Unit(tmp_path)
    waits = []

    def wait(seconds):
        if not waits:
            assert unit.runs == 1  # the first look comes before the first wait
        waits.append(seconds)
        if len(waits) == 3:
            unit.watch.stop()

    unit.watch._loop(wait)
    assert waits == [0.5, 0.5, 0.5] and unit.runs == 1


def test_start_twice_runs_one_daemon_thread_named_config_watch(tmp_path):
    def threads():
        return [t for t in threading.enumerate() if t.name == "config-watch"]

    before = len(threads())
    unit = Unit(tmp_path)
    assert unit.watch.started is False
    unit.watch.start()
    unit.watch.start()
    try:
        assert unit.watch.started is True
        (thread,) = threads()[before:]
        assert thread.daemon
    finally:
        unit.watch.stop()
        thread.join(2)
    assert not thread.is_alive()
