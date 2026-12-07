"""The device's default location: where the Sharing page's controls start, and where a place's choice for the public
map starts when neither the place nor the place in use has one (`public_map.start`).

One row of the `device` table, `location_default`, holding `none` or `approximate:<size>` with the size one of the
five, written as digits. A missing row, or one that holds anything else (`exact`, written by hand, included), reads as
the database's own size. The exact location is never a default, and nothing that is sent or recorded reads this row:
only the page's state does.
"""

from tm_control.core.auth import _reading, _writing
from tm_control.core.state import State
from tm_control.modules.location.square import SIZES
from tm_control.modules.sharing.consents import DATABASE_LEVEL, Level

KEY = "location_default"

_PREFIX = "approximate:"


def _parse(value: str | None) -> Level:
    if value == "none":
        return Level("none", None)
    if value is not None and value.startswith(_PREFIX):
        for size in SIZES:
            if value == f"{_PREFIX}{size}":
                return Level("approximate", size)
    return DATABASE_LEVEL


def read(state: State) -> Level:
    with _reading(state) as con:
        row = con.execute("SELECT value FROM device WHERE key = ?", (KEY,)).fetchone()
    return _parse(None if row is None else row["value"])


def write(state: State, level: Level) -> None:
    """Keep `level` as the default. ValueError for the exact location and for an approximate one without one of the
    five sizes."""
    if level.location == "none":
        value = "none"
    elif level.location == "approximate" and level.size in SIZES:
        value = f"{_PREFIX}{level.size}"
    else:
        raise ValueError("the default is none, or an approximate location of one of the five sizes")
    with _writing(state) as con:
        con.execute("INSERT OR REPLACE INTO device (key, value) VALUES (?, ?)", (KEY, value))
