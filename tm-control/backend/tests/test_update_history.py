"""The history of updates: one row a run that ended, kept in the control app's own database. The runs are built by
hand; ids, versions, and commits are placeholders."""

import logging
import sqlite3
from datetime import datetime, timezone

import pytest

from tm_control.core.state import State
from tm_control.modules.update import history
from tm_control.modules.update.history import KEPT, SENT, newest, record, record_refused
from tm_control.modules.update.run import Run, StageRow

FROM = "1" * 40
TO = "2" * 40


@pytest.fixture
def state(tmp_path):
    state = State(tmp_path / "state.sqlite")
    state.migrate()
    return state


class Clock:
    """Each call is one second after the last, so rows recorded one after another sort in the order they were made."""

    def __init__(self):
        self.moment = datetime(2026, 11, 28, 10, 0, 0, tzinfo=timezone.utc).timestamp()

    def __call__(self):
        self.moment += 1
        return datetime.fromtimestamp(self.moment, timezone.utc)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(history, "_now", clock)
    return clock


def stage(id, started, finished):
    return StageRow(id=id, started_at=started, finished_at=finished)


def a_run(status="ok", run_id="20261126T101500Z", **changes):
    stages = [
        stage("prepare", "2026-11-26T10:15:02Z", "2026-11-26T10:20:40Z"),
        stage("images", "2026-11-26T10:20:41Z", "2026-11-26T10:41:09Z"),
    ]
    fields = dict(
        status=status, readable=True, run_id=run_id, channel="stable", from_version="0.8.0", from_commit=FROM,
        to_version="0.8.1", to_commit=TO, to_tag="v0.8.1", stage="images", stages=stages,
        finished_at="2026-11-26T10:41:09Z" if status in ("ok", "failed") else None,
        reason="build_failed" if status == "failed" else None,
    )
    fields.update(changes)
    return Run(**fields)


def rows(state):
    con = state.connect()
    try:
        return [dict(row) for row in con.execute("SELECT * FROM update_runs ORDER BY recorded_at, run_id")]
    finally:
        con.close()


def test_a_run_that_ended_is_recorded_once(state):
    record(state, a_run())
    record(state, a_run())
    found = rows(state)
    assert len(found) == 1
    row = found[0]
    assert (row["run_id"], row["status"], row["channel"]) == ("20261126T101500Z", "ok", "stable")
    assert (row["from_version"], row["from_commit"], row["to_version"], row["to_commit"], row["to_tag"]) == (
        "0.8.0", FROM, "0.8.1", TO, "v0.8.1")


@pytest.mark.parametrize("run_id", [None, "", "a/b", "has space", "x" * 65, "..", "line\nbreak"])
def test_a_running_run_and_a_run_with_no_plain_id_are_not_recorded(state, run_id):
    record(state, a_run("running"))
    record(state, None)
    record(state, a_run("ok", run_id=run_id))
    record(state, a_run("failed", run_id=run_id))
    assert rows(state) == []


def test_a_cut_off_run_that_later_ends_ok_becomes_one_ok_row(state):
    record(state, a_run("cut_off"))
    (first,) = rows(state)
    assert first["status"] == "cut_off"
    record(state, a_run("ok"))
    (second,) = rows(state)
    assert second["status"] == "ok"
    assert second["recorded_at"] == first["recorded_at"]
    assert second["ended_at"] == "2026-11-26T10:41:09Z"


def test_a_refused_start_is_a_row_with_its_target_and_reason(state):
    record_refused(state, "20261128T100000Z", "stable", TO, "busy")
    record_refused(state, "20261128T100000Z", "stable", TO, "busy")
    (row,) = rows(state)
    assert (row["status"], row["reason"], row["channel"], row["to_commit"]) == ("refused", "busy", "stable", TO)
    assert row["run_id"] == "20261128T100000Z"
    assert row["from_commit"] is None and row["restore_point"] is None
    (past,) = newest(state)
    assert past.status == "refused" and past.to_commit == TO


def test_only_the_fifty_newest_are_kept_and_twenty_sent(state):
    assert (KEPT, SENT) == (50, 20)
    for number in range(60):
        record(state, a_run(run_id=f"20261101T{number:06d}Z"))
    ids = sorted(row["run_id"] for row in rows(state))
    assert ids == [f"20261101T{number:06d}Z" for number in range(10, 60)]
    sent = newest(state)
    assert [run.run_id for run in sent] == [f"20261101T{number:06d}Z" for number in range(59, 39, -1)]
    assert len(newest(state, 5)) == 5


def test_times_come_from_the_stage_rows(state):
    record(state, a_run("ok"))
    cut = a_run(
        "interrupted", run_id="20261127T090000Z", finished_at=None,
        stages=[stage("prepare", "2026-11-27T09:00:02Z", "2026-11-27T09:05:00Z"),
                stage("images", "2026-11-27T09:05:01Z", None)],
    )
    record(state, cut)
    by_id = {row["run_id"]: row for row in rows(state)}
    assert by_id["20261126T101500Z"]["started_at"] == "2026-11-26T10:15:02Z"
    assert by_id["20261126T101500Z"]["ended_at"] == "2026-11-26T10:41:09Z"
    assert by_id["20261127T090000Z"]["started_at"] == "2026-11-27T09:00:02Z"
    assert by_id["20261127T090000Z"]["ended_at"] == "2026-11-27T09:05:01Z"  # the last time any stage row holds


def test_a_run_with_no_stage_rows_has_no_times(state):
    record(state, a_run("failed", stages=[], finished_at=None))
    (row,) = rows(state)
    assert row["started_at"] is None and row["ended_at"] is None


def test_a_database_that_cannot_be_written_never_raises(state, caplog, monkeypatch):
    def refuse():
        raise sqlite3.OperationalError("unable to open database file at /secret/place")

    monkeypatch.setattr(state, "connect", refuse)
    with caplog.at_level(logging.INFO):
        record(state, a_run())
        record_refused(state, "20261128T100000Z", "stable", TO, "error")
        assert newest(state) == []
    messages = [r.getMessage() for r in caplog.records]
    assert any("OperationalError" in m for m in messages)
    assert not any("/secret/place" in m for m in messages)


def test_a_database_that_is_read_only_still_answers(state, tmp_path):
    record(state, a_run())
    reading = State(state.path)

    def read_only():
        con = sqlite3.connect(f"file:{state.path}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        return con

    reading.connect = read_only
    record(reading, a_run("ok", run_id="20261127T090000Z"))  # cannot write: no error
    assert [run.run_id for run in newest(reading)] == ["20261126T101500Z"]


def test_the_restore_point_is_kept_by_name_only(state):
    record(state, a_run(restore_point="20261126T104130Z-1111111"))
    (row,) = rows(state)
    assert row["restore_point"] == "20261126T104130Z-1111111"
    assert "/" not in row["restore_point"]
    assert newest(state)[0].restore_point == "20261126T104130Z-1111111"


def test_newest_first_by_when_recorded_then_by_id(state):
    record(state, a_run(run_id="20261126T000001Z"))
    record(state, a_run(run_id="20261126T000003Z"))
    record(state, a_run(run_id="20261126T000002Z"))
    assert [run.run_id for run in newest(state)] == ["20261126T000002Z", "20261126T000003Z", "20261126T000001Z"]


def test_a_row_holds_nothing_but_ids_versions_codes_and_times(state):
    columns = {row["name"] for row in state.connect().execute("PRAGMA table_info(update_runs)")}
    assert columns == {
        "run_id", "channel", "from_version", "from_commit", "to_version", "to_commit", "to_tag", "status", "reason",
        "stage", "started_at", "ended_at", "restore_point", "recorded_at",
    }


def test_a_run_recorded_with_an_earlier_clock_is_not_trimmed_away(state, clock):
    for number in range(KEPT):
        record(state, a_run(run_id=f"20261101T{number:06d}Z"))
    clock.moment -= 10_000  # the device's clock went back
    record(state, a_run(run_id="20261102T000000Z"))
    kept = [run.run_id for run in newest(state, KEPT)]
    assert len(kept) == KEPT and "20261102T000000Z" in kept
    assert "20261101T000000Z" not in kept  # the oldest of the others went instead
    record(state, a_run(run_id="20261102T000000Z"))  # again: no churn, same rows
    assert [run.run_id for run in newest(state, KEPT)] == kept


def _refuse_writes(state):
    con = state.connect()
    with con:
        for event in ("INSERT", "UPDATE", "DELETE"):
            con.execute(
                f"CREATE TRIGGER no_{event.lower()} BEFORE {event} ON update_runs "
                "BEGIN SELECT RAISE(ABORT, 'no writes'); END"
            )
    con.close()


def test_a_run_already_there_with_the_same_status_causes_no_write(state, caplog):
    record(state, a_run())
    _refuse_writes(state)
    with caplog.at_level(logging.INFO):
        record(state, a_run())
        record_refused(state, "20261128T100000Z", "stable", TO, "busy")  # a new row does try, and is logged
    assert len([r for r in caplog.records if "could not be written" in r.getMessage()]) == 1
    caplog.clear()
    with caplog.at_level(logging.INFO):
        for _ in range(3):
            record(state, a_run())
    assert caplog.records == []


def test_a_read_only_database_is_not_written_for_a_run_it_already_holds(state, caplog):
    record(state, a_run())
    reading = State(state.path)

    def read_only():
        con = sqlite3.connect(f"file:{state.path}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        return con

    reading.connect = read_only
    with caplog.at_level(logging.INFO):
        record(reading, a_run())
    assert caplog.records == []
