"""What became of each update, kept in the control app's own database: one row a run that ended (or was cut off), and
one for a start the job turned away. Ids, versions, commit ids, codes, times, and the restore point's folder name; the
restore point is already a name when it gets here (run.py), and nothing here reads a log.

The database can be the thing that is full when an update fails. A write that can't be made is logged by its class name
and left for the next request that comes with the same run; a read that can't be made gives an empty list.
"""

import logging
import re
import sqlite3
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel

from tm_control.core.state import State
from tm_control.modules.update import logs
from tm_control.modules.update.run import Run, last_stage_time

KEPT = 50  # rows kept
SENT = 20  # rows GET /update sends

log = logging.getLogger(__name__)

_CODE = re.compile(r"[a-z0-9_]{1,50}")
_COLUMNS = (
    "run_id", "channel", "from_version", "from_commit", "to_version", "to_commit", "to_tag", "status", "reason",
    "stage", "started_at", "ended_at", "restore_point",
)


class PastRun(BaseModel):
    run_id: str
    channel: str | None
    from_version: str | None
    from_commit: str | None
    to_version: str | None
    to_commit: str | None
    to_tag: str | None
    status: Literal["ok", "failed", "interrupted", "cut_off", "refused"]
    reason: str | None  # a code
    stage: str | None
    started_at: str | None
    ended_at: str | None
    restore_point: str | None  # the folder's name, never its path


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def _code(value: str | None) -> str | None:
    """The value when it is a code (lower-case letters, digits, underscore), else None: a reason or stage is never
    free text here."""
    return value if value is not None and _CODE.fullmatch(value) else None


def _row(run: Run) -> dict:
    started = run.stages[0].started_at if run.stages else None
    ended = run.finished_at or last_stage_time(run)
    return {
        "run_id": run.run_id, "channel": _code(run.channel), "from_version": run.from_version,
        "from_commit": run.from_commit, "to_version": run.to_version, "to_commit": run.to_commit,
        "to_tag": run.to_tag, "status": run.status, "reason": _code(run.reason), "stage": _code(run.stage),
        "started_at": started, "ended_at": ended, "restore_point": run.restore_point,
    }


def _save(state: State, row: dict) -> None:
    """Insert the row; when one with its id is there and its status differs, every column but recorded_at follows. A row
    that is there with the same status is left alone, with no write at all, so a poll takes no lock and a read-only
    disk raises nothing. The trim keeps the row just written, whatever the clock said when the others were recorded."""
    con = state.connect()
    try:
        found = con.execute("SELECT status FROM update_runs WHERE run_id = ?", (row["run_id"],)).fetchone()
        if found is not None and found["status"] == row["status"]:
            return
        with con:
            if found is None:
                con.execute(
                    f"INSERT INTO update_runs ({', '.join(_COLUMNS)}, recorded_at) "
                    f"VALUES ({', '.join('?' for _ in _COLUMNS)}, ?)",
                    [row[name] for name in _COLUMNS] + [_stamp(_now())],
                )
            else:
                assignments = ", ".join(f"{name} = ?" for name in _COLUMNS[1:])
                con.execute(
                    f"UPDATE update_runs SET {assignments} WHERE run_id = ?",
                    [row[name] for name in _COLUMNS[1:]] + [row["run_id"]],
                )
            con.execute(
                "DELETE FROM update_runs WHERE run_id != ? AND run_id NOT IN "
                "(SELECT run_id FROM update_runs WHERE run_id != ? ORDER BY recorded_at DESC, run_id DESC LIMIT ?)",
                (row["run_id"], row["run_id"], KEPT - 1),
            )
    finally:
        con.close()


def record(state: State, run: Run | None) -> None:
    """Write the run's row: nothing for no run, a run that is still running, or an id that isn't a plain name."""
    if run is None or run.status == "running" or not logs.plain_id(run.run_id):
        return
    try:
        _save(state, _row(run))
    except sqlite3.Error as error:
        log.warning("the update history could not be written: %s", type(error).__name__)


def record_refused(state: State, run_id: str, channel: str, commit: str, reason: str) -> None:
    """Write the row for a start the job turned away (reason "busy" or "error"): its target and why, and the moment."""
    if not logs.plain_id(run_id):
        return
    moment = _stamp(_now())
    row = dict.fromkeys(_COLUMNS)
    row.update(
        run_id=run_id, channel=_code(channel), to_commit=commit, status="refused", reason=_code(reason),
        started_at=moment, ended_at=moment,
    )
    try:
        _save(state, row)
    except sqlite3.Error as error:
        log.warning("the update history could not be written: %s", type(error).__name__)


def newest(state: State, count: int = SENT) -> list[PastRun]:
    """The newest rows first: by when each was recorded, then by id."""
    try:
        con = state.connect()
        try:
            found = con.execute(
                f"SELECT {', '.join(_COLUMNS)} FROM update_runs ORDER BY recorded_at DESC, run_id DESC LIMIT ?",
                (count,),
            ).fetchall()
        finally:
            con.close()
    except sqlite3.Error as error:
        log.warning("the update history could not be read: %s", type(error).__name__)
        return []
    return [PastRun(**{name: row[name] for name in _COLUMNS}) for row in found]
