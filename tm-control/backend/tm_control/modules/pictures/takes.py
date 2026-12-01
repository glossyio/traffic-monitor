"""The takes that wait: one row per place and camera in state.sqlite's `picture_takes`, the next look at a camera for a
reference picture the device takes on its own.

Every time here is seconds on the boot clock, so a row belongs to one power-on (`boot_id`); a row from another is
dropped at start (`drop_other_boots`). This module has no clock: callers pass the times in. It decides nothing about
when to take or give up; it only keeps what the taker wrote. Nothing here logs.
"""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from tm_control.core.auth import _reading, _writing
from tm_control.core.state import State

Reason = Literal["deployed", "opted_in", "mounting", "setup", "daylight"]

_COLUMNS = "survey_id, camera, reason, boot_id, due, person_since, failing_since, replaces, window_day, gave_up"
_ORDER = "ORDER BY due, survey_id, camera"


@dataclass(frozen=True)
class Take:
    """A waiting take's row."""

    survey_id: str
    camera: str  # the sensors.cameras key
    reason: Reason
    boot_id: str
    due: float  # the next look
    person_since: float | None  # the first try that saw a person
    failing_since: float | None  # the first try in a row that gave no pictures
    replaces: str | None  # a daylight round's picture
    window_day: str | None  # a daylight round's window, as the local date, once it has begun
    gave_up: bool


_TakeList = list[Take]


def _take(row: sqlite3.Row) -> Take:
    values = dict(row)
    return Take(**values | {"gave_up": bool(values["gave_up"])})


class Takes:
    def __init__(self, state: State):
        self.state = state

    def start(self, survey_id: str, camera: str, reason: Reason, boot_id: str, due: float) -> None:
        """Start a take at `due`. No row makes a new one. A row that is merely waiting moves to the new `due` and keeps
        its first reason, and forgets what it saw of the old view (a new change is a new view). A daylight round or a
        row that gave up is replaced whole by this start. The row belongs to `boot_id` in every case."""
        with _writing(self.state) as con:
            row = con.execute(
                "SELECT reason, gave_up FROM picture_takes WHERE survey_id = ? AND camera = ?", (survey_id, camera)
            ).fetchone()
            if row is not None and row["reason"] != "daylight" and not row["gave_up"]:
                con.execute(
                    "UPDATE picture_takes SET due = ?, boot_id = ?, person_since = NULL, failing_since = NULL "
                    "WHERE survey_id = ? AND camera = ?",
                    (due, boot_id, survey_id, camera),
                )
                return
            con.execute(
                f"INSERT OR REPLACE INTO picture_takes ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL, NULL, 0)",
                (survey_id, camera, reason, boot_id, due),
            )

    def due(self, now: float) -> _TakeList:
        """The takes not given up whose `due` has come, oldest first."""
        with _reading(self.state) as con:
            rows = con.execute(
                f"SELECT {_COLUMNS} FROM picture_takes WHERE gave_up = 0 AND due <= ? {_ORDER}", (now,)
            ).fetchall()
        return [_take(row) for row in rows]

    def waiting(self) -> _TakeList:
        """Every row, given up or not, in the order `due` lists them."""
        with _reading(self.state) as con:
            rows = con.execute(f"SELECT {_COLUMNS} FROM picture_takes {_ORDER}").fetchall()
        return [_take(row) for row in rows]

    def save(self, take: Take) -> None:
        """Write a take's mutable fields back, by its place and camera."""
        with _writing(self.state) as con:
            con.execute(
                "UPDATE picture_takes SET due = ?, person_since = ?, failing_since = ?, replaces = ?, window_day = ?, "
                "gave_up = ?, reason = ? WHERE survey_id = ? AND camera = ?",
                (take.due, take.person_since, take.failing_since, take.replaces, take.window_day,
                 1 if take.gave_up else 0, take.reason, take.survey_id, take.camera),
            )

    def drop(self, survey_id: str, camera: str) -> None:
        with _writing(self.state) as con:
            con.execute("DELETE FROM picture_takes WHERE survey_id = ? AND camera = ?", (survey_id, camera))

    def drop_gave_up(self, survey_id: str, camera: str) -> None:
        """Drop the camera's take at the place only if it gave up; a waiting take or a daylight round stays."""
        with _writing(self.state) as con:
            con.execute(
                "DELETE FROM picture_takes WHERE survey_id = ? AND camera = ? AND gave_up = 1", (survey_id, camera)
            )

    def drop_place(self, survey_id: str) -> None:
        with _writing(self.state) as con:
            con.execute("DELETE FROM picture_takes WHERE survey_id = ?", (survey_id,))

    def keep_only(self, survey_id: str | None) -> None:
        """Drop every take of another place; with None, every take."""
        with _writing(self.state) as con:
            if survey_id is None:
                con.execute("DELETE FROM picture_takes")
            else:
                con.execute("DELETE FROM picture_takes WHERE survey_id != ?", (survey_id,))

    def drop_other_boots(self, boot_id: str) -> int:
        """Drop every take that belongs to another power-on; the number dropped."""
        with _writing(self.state) as con:
            return con.execute("DELETE FROM picture_takes WHERE boot_id != ?", (boot_id,)).rowcount
