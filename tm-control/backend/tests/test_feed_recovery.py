"""The feed recovery: a thread that restarts Frigate when a camera's feed has been stuck for 2 minutes, at most once
until it has seen the feed work again, and at most 3 times in 24 hours (issue 288)."""

import inspect
import logging
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest

from tm_control.adapters import systemd
from tm_control.adapters.command import CommandResult
from tm_control.core.state import State
from tm_control.modules.apps import recovery
from tm_control.modules.apps.feed import STUCK, WORKING
from tm_control.modules.apps.recovery import (
    INTERVAL,
    NOTE_FOR,
    RESTARTS_MAX,
    SETTLE,
    SPENT,
    STUCK_FOR,
    WAITING,
    WATCHING,
    WINDOW,
    FeedRecovery,
    Summary,
    record_restart,
    restart_frigate,
)

ONE = "picam_h265"
STATS = "http://127.0.0.1:5000/api/stats"
CONFIG = "http://127.0.0.1:5000/api/config"
GO2RTC_STREAMS = "http://127.0.0.1:1984/api/streams"


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def world():
    world = SimpleNamespace(clock=Clock(), feed=[], restarts=[], records=[])
    world.recovery = FeedRecovery(
        read=lambda: world.feed.pop(0),
        restart=lambda: world.restarts.append(world.clock.now) or True,
        record=lambda: world.records.append(world.clock.now),
        clock=world.clock,
    )
    return world


def run(world, readings, step=30):
    """Take the readings one per step, the first at the clock's current time."""
    for reading in readings:
        world.feed.append(reading)
        world.recovery.run_once()
        world.clock.now += step


def test_restarts_after_two_minutes_of_stuck_readings(world):
    run(world, [{ONE: STUCK}] * 4)                      # 0, 30, 60, 90 s
    assert world.restarts == [] and world.recovery.summary() == Summary(WATCHING, None)
    run(world, [{ONE: STUCK}])                          # 120 s
    assert len(world.restarts) == 1 and len(world.records) == 1
    assert world.recovery.summary().state == WAITING


def test_a_working_reading_starts_the_wait_over(world):
    run(world, [{ONE: STUCK}] * 4 + [{ONE: WORKING}] + [{ONE: STUCK}] * 4)   # stuck again from 150 s
    assert world.restarts == []
    run(world, [{ONE: STUCK}])                          # 270 s: 120 s after 150
    assert len(world.restarts) == 1


def test_no_second_restart_until_the_feed_has_been_seen_working(world):
    run(world, [{ONE: STUCK}] * 25)                     # 12 minutes stuck
    assert len(world.restarts) == 1 and world.recovery.summary().state == WAITING


def test_seeing_it_work_arms_it_again(world):
    run(world, [{ONE: STUCK}] * 5 + [{ONE: WORKING}])
    assert world.recovery.summary().state == WATCHING
    run(world, [{ONE: STUCK}] * 5)
    assert len(world.restarts) == 2


def test_at_most_three_restarts_in_24_hours(world):
    for _ in range(4):
        run(world, [{ONE: STUCK}] * 5 + [{ONE: WORKING}])
    assert len(world.restarts) == 3 and world.recovery.summary().state == SPENT
    world.clock.now += WINDOW
    run(world, [{ONE: STUCK}] * 5)
    assert len(world.restarts) == 4


def test_an_unjudged_reading_starts_the_wait_over(world):
    run(world, [{ONE: STUCK}] * 4 + [{}] + [{ONE: STUCK}] * 4)
    assert world.restarts == []
    run(world, [{ONE: STUCK}])
    assert len(world.restarts) == 1


def test_a_camera_turned_off_during_the_wait_starts_it_over(world):
    """A camera turned off in Frigate isn't judged, so it leaves the reading."""
    run(world, [{ONE: STUCK}] * 3 + [{}] * 2 + [{ONE: STUCK}] * 4)
    assert world.restarts == []


def test_another_camera_does_not_inherit_the_wait(world):
    run(world, [{"a": STUCK}] * 4)                                  # 0 to 90 s
    run(world, [{"a": WORKING, "b": STUCK}] * 4)                    # b stuck from 120 s
    assert world.restarts == []
    run(world, [{"a": WORKING, "b": STUCK}])                        # 240 s: b's own 120
    assert len(world.restarts) == 1


def test_a_reading_with_nothing_judged_does_not_arm_it(world):
    run(world, [{ONE: STUCK}] * 5 + [{}] * 3 + [{ONE: STUCK}] * 5)
    assert len(world.restarts) == 1 and world.recovery.summary().state == WAITING


def test_one_working_camera_does_not_arm_it_while_another_is_stuck(world):
    run(world, [{"a": STUCK, "b": STUCK}] * 5 + [{"a": WORKING, "b": STUCK}] * 2)
    assert len(world.restarts) == 1 and world.recovery.summary().state == WAITING


def test_a_read_that_raises_is_an_unjudged_reading_logged_once(world, caplog):
    def read():
        reading = world.feed.pop(0)
        if isinstance(reading, Exception):
            raise reading
        return reading

    world.recovery = FeedRecovery(read=read, restart=lambda: world.restarts.append(world.clock.now),
                                  record=lambda: None, clock=world.clock)
    caplog.set_level(logging.INFO, logger=recovery.__name__)
    run(world, [{ONE: STUCK}] * 3 + [RuntimeError("picam_h265 at rtsp://x")] * 2 + [{ONE: STUCK}] * 4)
    assert world.restarts == []  # the failed reads started the wait over
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    infos = [r for r in caplog.records if r.levelno == logging.INFO]
    assert len(warnings) == 1 and "RuntimeError" in warnings[0].getMessage()
    assert len(infos) == 1
    for record in caplog.records:
        assert "picam_h265" not in record.getMessage() and "rtsp" not in record.getMessage()


def test_the_restart_is_logged_and_recorded_without_a_name(world, caplog):
    caplog.set_level(logging.INFO, logger=recovery.__name__)
    run(world, [{ONE: STUCK}] * 5)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1 and "picam_h265" not in warnings[0].getMessage()
    assert len(world.records) == 1  # record() takes no arguments: nothing about the camera reaches it


@pytest.mark.parametrize("raising", ["restart", "record"])
def test_a_restart_or_record_that_raises_still_counts(world, raising):
    def boom():
        raise OSError("picam_h265")

    world.recovery = FeedRecovery(
        read=lambda: world.feed.pop(0),
        restart=boom if raising == "restart" else lambda: True,
        record=boom if raising == "record" else lambda: None,
        clock=world.clock,
    )
    run(world, [{ONE: STUCK}] * 5)
    assert world.recovery.summary().state == WAITING


@pytest.mark.parametrize("failure", ["refused", "raised"])
def test_a_restart_systemd_did_not_take_is_not_recorded_but_counts(world, caplog, failure):
    """restart_or_log swallows a failed systemctl; the thread mustn't log or audit a restart that didn't happen, and
    mustn't try again at once either."""
    def restart():
        world.restarts.append(world.clock.now)
        if failure == "raised":
            raise OSError("picam_h265")
        return False

    world.recovery = FeedRecovery(
        read=lambda: world.feed.pop(0),
        restart=restart,
        record=lambda: world.records.append(world.clock.now),
        clock=world.clock,
    )
    caplog.set_level(logging.INFO, logger=recovery.__name__)
    run(world, [{ONE: STUCK}] * 25)
    assert len(world.restarts) == 1 and world.records == []
    assert world.recovery.summary().state == WAITING
    assert not [r for r in caplog.records if "Restarted Frigate" in r.getMessage()]
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 and "picam_h265" not in errors[0].getMessage()
    for _ in range(3):
        run(world, [{ONE: WORKING}] + [{ONE: STUCK}] * 5)
    assert len(world.restarts) == 3 and world.recovery.summary().state == SPENT


def test_the_note_lasts_24_hours(world):
    run(world, [{ONE: STUCK}] * 5)                      # restarted at 120 s; the clock is now at 150 s
    assert world.recovery.summary() == Summary(WAITING, 30.0)
    world.clock.now += NOTE_FOR * 2
    assert world.recovery.summary().restarted_ago == 30.0 + NOTE_FOR * 2  # still waiting: a number however old
    run(world, [{ONE: WORKING}])
    assert world.recovery.summary().restarted_ago is None  # seen working, and older than NOTE_FOR


def test_the_note_stays_after_the_feed_works_until_it_is_24_hours_old(world):
    run(world, [{ONE: STUCK}] * 5 + [{ONE: WORKING}])  # restarted at 120 s; the clock is now at 180 s
    assert world.recovery.summary() == Summary(WATCHING, 60.0)
    world.clock.now = 1000.0 + 120 + NOTE_FOR
    assert world.recovery.summary().restarted_ago == NOTE_FOR
    world.clock.now += 1
    assert world.recovery.summary() == Summary(WATCHING, None)


def test_record_restart_writes_an_audit_row_with_no_user_and_no_detail(tmp_path):
    state = State(tmp_path / "state.sqlite")
    state.migrate()
    record_restart(state)
    con = sqlite3.connect(tmp_path / "state.sqlite")
    try:
        rows = con.execute("SELECT user_id, action, detail FROM audit").fetchall()
    finally:
        con.close()
    assert rows == [(None, "frigate.auto_restart", None)]


def test_restart_frigate_restarts_the_one_unit(monkeypatch):
    asked = []
    monkeypatch.setattr(systemd, "restart_unit",
                        lambda name: asked.append(name) or CommandResult(0, "", "", False))
    assert restart_frigate() is True
    assert asked == ["frigate.service"]


@pytest.mark.parametrize("result", [CommandResult(1, "", "", False), CommandResult(0, "", "", True), OSError()])
def test_restart_frigate_says_when_systemd_did_not_take_it(monkeypatch, result):
    def restart_unit(name):
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(systemd, "restart_unit", restart_unit)
    assert restart_frigate() is False


def test_the_numbers():
    assert (INTERVAL, STUCK_FOR, RESTARTS_MAX, WINDOW, NOTE_FOR, SETTLE) == (30, 120, 3, 86400, 86400, 60)
    assert inspect.signature(FeedRecovery).parameters["clock"].default is time.monotonic


def test_start_runs_one_thread_and_stop_ends_it():
    read = threading.Event()

    def reading():
        read.set()
        return {}

    feed = FeedRecovery(read=reading, restart=lambda: None, record=lambda: None, interval=0.01)
    assert feed.started is False
    feed.start()
    feed.start()
    assert feed.started is True
    assert read.wait(5)
    assert sum(1 for thread in threading.enumerate() if thread.name == "feed-recovery") == 1
    feed.stop()
    for thread in threading.enumerate():
        if thread.name == "feed-recovery":
            thread.join(5)
    assert not any(thread.name == "feed-recovery" for thread in threading.enumerate())


def test_reading_asks_frigate_for_stats_first(apps):
    apps.answers[STATS] = (None, None)
    assert recovery.reading() == {}
    assert apps.asked(CONFIG) == 0 and apps.asked(GO2RTC_STREAMS) == 0


def test_reading_judges_the_fixture_camera_working(apps):
    assert recovery.reading() == {ONE: WORKING}
