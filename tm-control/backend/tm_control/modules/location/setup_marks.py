"""A note of each camera's four zones, by the camera's config.yml key: a hash of the zones as they were when its place
was set up, when that was noted, whether the note waits to be taken again (due), and whether an administrator said the
zones fit (state migration 16, `zone_notes`).

The note holds no zone's name and no coordinate, only the hash (`cameras.zones.zones_hash` works it out; this module
never reads Frigate and imports nothing from `modules/cameras`). A note becomes due when a place is put in use or the
unit moves (`restart`); the next reading takes it again, and a due note is never taken as fitting, because the
reading that follows a move can still hold the old deployment's count.

Beside the notes, two rows of the `device` table say what holds for one place until the unit moves: that its setup
steps are hidden on the home page (`HIDDEN`), and that its six steps have all been done (`DONE`).
"""

import sqlite3
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Literal

from tm_control.core.auth import _reading, _writing
from tm_control.core.state import State

NoteState = Literal["untouched", "changed", "fits", "pending"]

HIDDEN = "steps_hidden"  # the device table's key; its value is the id of the place the setup steps were hidden for
DONE = "steps_done"  # the device table's key; its value is the id of the place whose setup steps were all done


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def restart(con: sqlite3.Connection) -> None:
    """Every note becomes due, the setup steps show again, and no place's steps count as done, in the caller's write
    transaction."""
    con.execute("UPDATE zone_notes SET due = 1")
    con.execute("DELETE FROM device WHERE key IN (?, ?)", (HIDDEN, DONE))


def hide(state: State, survey_id: str) -> None:
    """The home page's setup steps are hidden for this place, until the unit moves (`restart`) or `show`."""
    with _writing(state) as con:
        con.execute("INSERT OR REPLACE INTO device (key, value) VALUES (?, ?)", (HIDDEN, survey_id))


def show(state: State) -> None:
    with _writing(state) as con:
        con.execute("DELETE FROM device WHERE key = ?", (HIDDEN,))


def hidden_for(state: State) -> str | None:
    """The place the setup steps were hidden for, or None."""
    with _reading(state) as con:
        row = con.execute("SELECT value FROM device WHERE key = ?", (HIDDEN,)).fetchone()
    return None if row is None else row["value"]


def done_for(state: State) -> str | None:
    """The place whose setup steps were all done, or None."""
    with _reading(state) as con:
        row = con.execute("SELECT value FROM device WHERE key = ?", (DONE,)).fetchone()
    return None if row is None else row["value"]


def settle_done(state: State, survey_id: str | None, all_ok: bool) -> bool:
    """Whether this place has had its setup steps all done; `all_ok`, that they all are now, marks it until the unit
    moves (`restart`). No place (None) is never done, and a place already marked is read, not written."""
    if survey_id is None:
        return False
    if done_for(state) == survey_id:
        return True
    if all_ok:
        with _writing(state) as con:
            con.execute("INSERT OR REPLACE INTO device (key, value) VALUES (?, ?)", (DONE, survey_id))
    return all_ok


class ZoneNotes:
    def __init__(self, state: State):
        self.state = state

    def mark_all_due(self) -> None:
        """Every note becomes due, in a write transaction of its own. A caller whose move can't be undone calls this
        before it writes the file that moves the unit, so a failure after that leaves the notes due, never current."""
        with _writing(self.state) as con:
            restart(con)

    def settle(self, hashes: Mapping[str, str], counted: Mapping[str, bool] | None) -> dict[str, NoteState]:
        """Read each camera's note against its zones' hash, and write what the reading settles, in one transaction.

        `counted` says which cameras have counted something at the place in use; None when that couldn't be read, which
        leaves a camera with no note waiting (`pending`). A camera with no note starts as fitting when it has counted
        (a unit that ran an earlier version) and as untouched when it hasn't. A due note is taken again whatever the
        reading says, as untouched and not fitting.
        """
        answer: dict[str, NoteState] = {}
        at = _now()
        with _writing(self.state) as con:
            for camera, zones_hash in hashes.items():
                note = con.execute(
                    "SELECT zones_hash, due, fits FROM zone_notes WHERE camera = ?", (camera,)
                ).fetchone()
                if note is None:
                    if counted is None:
                        answer[camera] = "pending"
                        continue
                    fits = 1 if counted.get(camera) else 0
                    con.execute(
                        "INSERT INTO zone_notes (camera, zones_hash, noted_at, due, fits) VALUES (?, ?, ?, 0, ?)",
                        (camera, zones_hash, at, fits),
                    )
                    answer[camera] = "fits" if fits else "untouched"
                elif note["due"]:
                    con.execute(
                        "UPDATE zone_notes SET zones_hash = ?, noted_at = ?, due = 0, fits = 0 WHERE camera = ?",
                        (zones_hash, at, camera),
                    )
                    answer[camera] = "untouched"
                elif note["zones_hash"] != zones_hash:
                    answer[camera] = "changed"
                else:
                    answer[camera] = "fits" if note["fits"] else "untouched"
        return answer

    def fit(self, camera: str, zones_hash: str) -> None:
        """An administrator said the zones fit: the note is this hash, not due, and fits."""
        with _writing(self.state) as con:
            con.execute(
                "INSERT INTO zone_notes (camera, zones_hash, noted_at, due, fits) VALUES (?, ?, ?, 0, 1) "
                "ON CONFLICT(camera) DO UPDATE SET zones_hash = excluded.zones_hash, noted_at = excluded.noted_at, "
                "due = 0, fits = 1",
                (camera, zones_hash, _now()),
            )

    def rename(self, old: str, new: str) -> None:
        """The note goes with the camera to its new key, unchanged."""
        with _writing(self.state) as con:
            con.execute("DELETE FROM zone_notes WHERE camera = ?", (new,))
            con.execute("UPDATE zone_notes SET camera = ? WHERE camera = ?", (new, old))

    def remove(self, camera: str) -> None:
        with _writing(self.state) as con:
            con.execute("DELETE FROM zone_notes WHERE camera = ?", (camera,))
