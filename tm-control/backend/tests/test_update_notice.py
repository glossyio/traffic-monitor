"""The notice that an update is running, or has just ended, and the Status page's one row about it."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from tm_control.adapters import github
from tm_control.core.checks import Context
from tm_control.modules.update import notice as notices
from tm_control.modules.update import run as runs
from tm_control.modules.update.notice import DAY, GROUP, Notice, notice, software_update
from tm_control.modules.update.run import Run, StageRow

NOW = datetime(2026, 11, 28, 12, 0, 0, tzinfo=timezone.utc)
COMMIT = "abcdef0123456789abcdef0123456789abcdef01"


def iso(when):
    return when.isoformat(timespec="seconds").replace("+00:00", "Z")


def a_run(status, age=None, **changes):
    """A run whose end (or, for one with no end, last stage row) was `age` seconds before NOW."""
    ended = iso(NOW - timedelta(seconds=age)) if isinstance(age, int) else age
    stages = [StageRow(id="prepare", started_at="2026-11-01T00:00:00Z", finished_at=ended)]
    fields = dict(
        status=status, readable=True, run_id="20261128T100000Z", channel="stable", to_version="0.8.1", to_commit=COMMIT,
        stages=stages, finished_at=ended if status in ("ok", "failed") else None,
    )
    fields.update(changes)
    return Run(**fields)


@pytest.mark.parametrize(("status", "age", "shown"), [
    ("running", None, True), ("cut_off", None, True), ("ok", 60, True), ("ok", 86_400, True), ("ok", 86_401, False),
    ("ok", -60, False), ("failed", 3_600, True), ("failed", 90_000, False), ("interrupted", 3_600, True),
    ("interrupted", 90_000, False), ("interrupted", -60, False)])
def test_the_notice_lasts_a_day_after_a_run(status, age, shown):
    assert DAY == 86_400
    found = notice(a_run(status, age), NOW)
    assert (found is not None) is shown
    if shown:
        assert found.status == status


def test_nothing_is_nothing():
    assert notice(None, NOW) is None


@pytest.mark.parametrize("ended", ["soon", None, "", "2026-11-28", "2026-11-28T11:00:00"])
def test_a_time_that_cannot_be_read_gives_no_notice(ended):
    assert notice(a_run("ok", ended), NOW) is None
    assert notice(a_run("failed", ended), NOW) is None
    assert notice(a_run("interrupted", ended), NOW) is None
    assert notice(a_run("running", ended), NOW) is not None  # no time is needed
    assert notice(a_run("cut_off", ended), NOW) is not None


def test_an_interrupted_run_ends_at_the_last_time_any_stage_row_holds():
    stages = [StageRow(id="prepare", started_at="2026-11-01T00:00:00Z", finished_at="2026-11-01T00:05:00Z"),
              StageRow(id="images", started_at=iso(NOW - timedelta(seconds=600)), finished_at=None)]
    assert notice(a_run("interrupted", stages=stages), NOW) is not None
    old = [StageRow(id="images", started_at="2026-11-01T00:00:00Z", finished_at=None)]
    assert notice(a_run("interrupted", stages=old), NOW) is None


def test_the_notice_names_the_target_and_nothing_else():
    assert list(Notice.model_fields) == ["status", "version", "commit", "at"]
    ended = iso(NOW - timedelta(seconds=60))
    found = notice(a_run("ok", 60), NOW)
    assert found.model_dump() == {"status": "ok", "version": "0.8.1", "commit": COMMIT[:7], "at": ended}
    assert notice(a_run("failed", 60), NOW).at == ended
    assert notice(a_run("running", reason="x", detail="y"), NOW).model_dump() == {
        "status": "running", "version": "0.8.1", "commit": COMMIT[:7], "at": None}
    assert notice(a_run("cut_off"), NOW).at is None
    assert notice(a_run("interrupted", 60), NOW).at is None


def test_a_run_with_no_target_gives_a_notice_with_none():
    found = notice(Run(status="running", readable=True), NOW)
    assert found.model_dump() == {"status": "running", "version": None, "commit": None, "at": None}


def context(tmp_path):
    return Context(SimpleNamespace(update_dir=tmp_path), None, None)


@pytest.mark.parametrize(("status", "check"), [("running", "ok"), ("cut_off", "error"), ("ok", "ok"), (None, "ok")])
def test_the_status_row_follows_the_run(monkeypatch, tmp_path, status, check):
    run = None if status is None else a_run(status, 60)
    monkeypatch.setattr(runs, "read_folder", lambda folder: run)
    (row,) = software_update(context(tmp_path))
    assert (row.id, row.title, row.status) == ("update.run", "Software update", check)
    if status == "running":
        assert row.detail == (
            "An update to 0.8.1 is running. Apps can be slow until it ends, and the device stops answering for a few "
            "minutes while it switches.")
        assert (row.fix.kind, row.fix.href, row.fix.text) == ("link", "/update", "Software update")
    elif status == "cut_off":
        assert row.detail == (
            "An update was cut off while it was switching. Finish it on the Software update page.")
        assert (row.fix.kind, row.fix.href, row.fix.text) == ("link", "/update", "Software update")
    else:
        assert row.detail == "No update is running." and row.fix is None


def test_a_running_update_with_no_version_names_the_commit(monkeypatch, tmp_path):
    monkeypatch.setattr(runs, "read_folder", lambda folder: a_run("running", to_version=None))
    (row,) = software_update(context(tmp_path))
    assert row.detail.startswith(f"An update to commit {COMMIT[:7]} is running. ")


def test_the_group_is_the_update_group():
    assert (GROUP.id, GROUP.title) == ("update", "Software update")
    assert GROUP.fns == [notices.software_update]


def test_the_status_row_reads_only_the_update_folder(monkeypatch, tmp_path):
    def refuse(*args, **kwargs):
        raise AssertionError("the control app went online")

    for name in ("latest_release", "commit_id", "compare", "commits"):
        monkeypatch.setattr(github, name, refuse)
    monkeypatch.setattr(runs, "systemd", SimpleNamespace(show_unit=lambda name, props: {"ActiveState": "inactive"}))
    (row,) = software_update(context(tmp_path))  # an empty folder: no run
    assert row.status == "ok" and row.detail == "No update is running."
