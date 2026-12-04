"""The places store: the unit's surveys, the way each of their sensors faced and how it was mounted, and the
corrections made to them.

This is the exact history (design section 5): coordinates, descriptions and reasons are kept here at full precision
and nowhere else but config.yml. Nothing in this module logs, audits or puts any of them in an error message.
"""

from typing import Annotated, NamedTuple

from pydantic import BaseModel, Field

from tm_control.core.auth import _reading, _timestamp, _writing
from tm_control.core.state import State
from tm_control.modules.location.mounting import AIM_FIELDS, COSINE_FIELDS, TICKS, Mounting
from tm_control.modules.location.square import SIZES

STATUSES = ("planned", "in_use", "used")
SOURCES = ("ui", "csv", "default", "imported_config", "imported_backup")
MAP_DISPLAYS = ("off", "area", "exact")

_SURVEY_COLUMNS = (
    "id, description, lat, lon, status, source, created_at, updated_at, timezone, keep_pictures, map_display, map_size"
)
_MOUNTING_COLUMNS = ("pitch_deg", "height_m", "view_distance_m", "measured", "mount")  # beside heading_deg
# The two cosine angles the place's last save wrote for a radar, typed or worked out (NULL for 0 and 0): a reset of
# config.yml gets them back as they are. cosine_typed says whether a person typed them.
# The eleven a radar's aim adds: the eight (AIM_FIELDS, in its order), whether the two angles are typed, and the pair.
_AIM_COLUMNS = (*AIM_FIELDS, "cosine_typed", *COSINE_FIELDS)
_HOLDS_THE_FOUR = "(pitch_deg IS NOT NULL OR height_m IS NOT NULL OR view_distance_m IS NOT NULL OR mount IS NOT NULL)"
# A row that holds any of the eight, or a pair a save wrote, waits to be confirmed after a move too.
_HOLDS_THE_AIM = (
    "(" + " OR ".join(f"{column} IS NOT NULL" for column in (*AIM_FIELDS, *COSINE_FIELDS)) + " OR cosine_typed = 1)"
)
_MOUNTING_SELECT = (
    "SELECT sensor_type, sensor_name, heading_deg, pitch_deg, height_m, view_distance_m, measured, mount, "
    + ", ".join(_AIM_COLUMNS) + " FROM survey_sensors WHERE survey_id = ?"
)
# In use first, then planned (newest first), then used (most recently changed first).
_LIST_ORDER = """
    ORDER BY CASE status WHEN 'in_use' THEN 0 WHEN 'planned' THEN 1 ELSE 2 END,
             CASE WHEN status = 'planned' THEN created_at END DESC,
             CASE WHEN status = 'used' THEN updated_at END DESC,
             id
"""


class SensorHeading(BaseModel):
    sensor_type: str
    sensor_name: str
    # Clockwise from true north, in whole degrees from 0 to 359; None for none. Strict: the API takes a whole number
    # only, never a numeric string, a float, or a bool, which lax validation would turn into one.
    heading_deg: Annotated[int, Field(strict=True)] | None


class MapDisplay(NamedTuple):
    """What a place shows on the public map: `display` is off, area, or exact, and `size` one of square.SIZES."""
    display: str
    size: int


class Survey(BaseModel):
    id: str
    description: str | None
    lat: float | None
    lon: float | None
    status: str
    source: str
    created_at: str
    updated_at: str
    headings: list[SensorHeading]
    timezone: str | None  # an IANA name as picked, or None; never taken from the device's clock
    keep_pictures: bool  # an administrator allows the device to take and keep reference pictures here on its own
    # What the place shows on the public map: off, area, or exact, and the area's size; both None for none chosen. They
    # are the stored record, not the API's answer (a later task answers `map`), so a dump leaves them out.
    map_display: str | None = Field(default=None, exclude=True)
    map_size: int | None = Field(default=None, exclude=True)

    @property
    def shown_as(self) -> MapDisplay | None:
        """The place's display on the public map, or None when none is chosen."""
        if self.map_display is None or self.map_size is None:
            return None
        return MapDisplay(self.map_display, self.map_size)


def _insert_headings(con, survey_id: str, headings: list[SensorHeading]) -> None:
    con.executemany(
        "INSERT INTO survey_sensors (survey_id, sensor_type, sensor_name, heading_deg) VALUES (?, ?, ?, ?)",
        [(survey_id, h.sensor_type, h.sensor_name, h.heading_deg) for h in headings],
    )


def _mounting_of(row) -> Mounting:
    """A stored row as a Mounting: a tick is True or None, and whether the angles are typed is a real bool."""
    found = dict(row)
    for key in TICKS:
        found[key] = True if found[key] else None
    found["cosine_typed"] = bool(found["cosine_typed"])
    return Mounting(**found)


def _stored(mounting: Mounting, key: str):
    """What a column holds for one of the eight: a tick is 1 or NULL (never 0), anything else as it is."""
    value = getattr(mounting, key)
    return (1 if value else None) if key in TICKS else value


def _surveys(con, where: str = "", args: tuple = ()) -> list[Survey]:
    """The surveys matching `where`, in list order, each with its sensors' headings (in the order they were
    inserted)."""
    headings: dict[str, list[SensorHeading]] = {}
    for row in con.execute(
        "SELECT survey_id, sensor_type, sensor_name, heading_deg FROM survey_sensors ORDER BY rowid"
    ):
        headings.setdefault(row["survey_id"], []).append(SensorHeading(
            sensor_type=row["sensor_type"], sensor_name=row["sensor_name"], heading_deg=row["heading_deg"]
        ))
    rows = con.execute(f"SELECT {_SURVEY_COLUMNS} FROM surveys {where} {_LIST_ORDER}", args).fetchall()
    return [Survey(**dict(row), headings=headings.get(row["id"], [])) for row in rows]


def check_maps(displays: dict[str, MapDisplay | None]) -> None:
    """ValueError when a display or size is outside the lists; nothing is written."""
    for shown in displays.values():
        if shown is not None and (
            shown.display not in MAP_DISPLAYS or type(shown.size) is not int or shown.size not in SIZES
        ):
            raise ValueError("unknown map display")


def write_maps(con, displays: dict[str, MapDisplay | None]) -> None:
    """Set the displays on an open write transaction; `check_maps` first."""
    for survey_id, shown in displays.items():
        con.execute(
            "UPDATE surveys SET map_display = ?, map_size = ? WHERE id = ?",
            (None, None, survey_id) if shown is None else (shown.display, shown.size, survey_id),
        )


def clear_maps_in(con) -> int:
    """Clear every display on an open write transaction; the number of places that had one."""
    return con.execute(
        "UPDATE surveys SET map_display = NULL, map_size = NULL WHERE map_display IS NOT NULL"
    ).rowcount


# `list` is a method of Places, so inside the class body the name no longer means the builtin; before Python 3.14
# evaluates annotations lazily, `list[SensorHeading]` or `list[Mounting]` in a signature below it would fail.
_HeadingList = list[SensorHeading]
_SurveyList = list[Survey]
_MountingList = list[Mounting]


class Places:
    def __init__(self, state: State):
        self.state = state

    def list(self) -> list[Survey]:
        with _reading(self.state) as con:
            return _surveys(con)

    def located(self) -> _SurveyList:
        """The places the device has been at (in use or used) that have both coordinates, in list order."""
        with _reading(self.state) as con:
            return _surveys(con, "WHERE status IN ('in_use', 'used') AND lat IS NOT NULL AND lon IS NOT NULL")

    def get(self, survey_id: str) -> Survey | None:
        with _reading(self.state) as con:
            found = _surveys(con, "WHERE id = ?", (survey_id,))
        return found[0] if found else None

    def in_use(self) -> Survey | None:
        with _reading(self.state) as con:
            found = _surveys(con, "WHERE status = 'in_use'")
        return found[0] if found else None

    def create(
        self,
        survey_id: str,
        description: str | None,
        lat: float | None,
        lon: float | None,
        headings: _HeadingList,
        source: str,
        status: str,
        user_id: int | None,
        now: float | None = None,
        updated_now: float | None = None,
        timezone: str | None = None,
    ) -> Survey:
        """updated_now, when given, sets updated_at apart from created_at (an imported place's last use)."""
        at = _timestamp(now)
        updated_at = at if updated_now is None else _timestamp(updated_now)
        with _writing(self.state) as con:
            if status == "in_use" and con.execute("SELECT 1 FROM surveys WHERE status = 'in_use'").fetchone():
                raise ValueError("a place is already in use")
            con.execute(
                "INSERT INTO surveys "
                "(id, description, lat, lon, status, source, created_at, updated_at, created_by, timezone) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (survey_id, description, lat, lon, status, source, at, updated_at, user_id, timezone),
            )
            _insert_headings(con, survey_id, headings)
            return _surveys(con, "WHERE id = ?", (survey_id,))[0]

    def update_planned(
        self,
        survey_id: str,
        description: str | None,
        lat: float | None,
        lon: float | None,
        headings: _HeadingList,
        timezone: str | None,
    ) -> Survey:
        with _writing(self.state) as con:
            row = con.execute("SELECT status FROM surveys WHERE id = ?", (survey_id,)).fetchone()
            if row is None or row["status"] != "planned":
                raise ValueError("only a planned place can be edited this way")
            con.execute(
                "UPDATE surveys SET description = ?, lat = ?, lon = ?, timezone = ?, updated_at = ? WHERE id = ?",
                (description, lat, lon, timezone, _timestamp(), survey_id),
            )
            kept_columns = (*_MOUNTING_COLUMNS, *_AIM_COLUMNS, "unconfirmed")
            kept = {
                (row["sensor_type"], row["sensor_name"]): tuple(row[column] for column in kept_columns)
                for row in con.execute(
                    f"SELECT sensor_type, sensor_name, {', '.join(kept_columns)} FROM survey_sensors "
                    "WHERE survey_id = ?", (survey_id,)
                )
            }
            con.execute("DELETE FROM survey_sensors WHERE survey_id = ?", (survey_id,))
            _insert_headings(con, survey_id, headings)
            for (sensor_type, sensor_name), values in kept.items():  # a sensor that stays keeps its other values
                con.execute(
                    f"UPDATE survey_sensors SET {', '.join(f'{column} = ?' for column in kept_columns)} "
                    "WHERE survey_id = ? AND sensor_type = ? AND sensor_name = ?",
                    (*values, survey_id, sensor_type, sensor_name),
                )
            return _surveys(con, "WHERE id = ?", (survey_id,))[0]

    def set_in_use(self, survey_id: str, now: float | None = None) -> None:
        """Make this place the one in use; the previous one becomes used. A place that wasn't in use has each row that
        holds any of the other four, any of the radar's eight, or a written pair marked unconfirmed: a move records
        none of them until a save confirms them."""
        at = _timestamp(now)
        with _writing(self.state) as con:
            row = con.execute("SELECT status FROM surveys WHERE id = ?", (survey_id,)).fetchone()
            if row is None:
                raise ValueError("no such place")
            if row["status"] == "in_use":
                return
            con.execute("UPDATE surveys SET status = 'used', updated_at = ? WHERE status = 'in_use' AND id != ?",
                        (at, survey_id))
            con.execute("UPDATE surveys SET status = 'in_use', updated_at = ? WHERE id = ?", (at, survey_id))
            con.execute(
                "UPDATE survey_sensors SET unconfirmed = 1 "
                f"WHERE survey_id = ? AND ({_HOLDS_THE_FOUR} OR {_HOLDS_THE_AIM})", (survey_id,)
            )

    def set_point(self, survey_id: str, lat: float | None, lon: float | None, now: float | None = None) -> None:
        with _writing(self.state) as con:
            con.execute(
                "UPDATE surveys SET lat = ?, lon = ?, updated_at = ? WHERE id = ?",
                (lat, lon, _timestamp(now), survey_id),
            )

    def set_timezone(self, survey_id: str, timezone: str | None, now: float | None = None) -> None:
        """Set or clear (None) the place's time zone, whatever its status."""
        with _writing(self.state) as con:
            con.execute(
                "UPDATE surveys SET timezone = ?, updated_at = ? WHERE id = ?", (timezone, _timestamp(now), survey_id)
            )

    def set_keep_pictures(self, survey_id: str, keep: bool) -> None:
        """Turn the device's own reference pictures on or off for the place. It leaves updated_at alone: it is not a
        change to where the unit stood."""
        with _writing(self.state) as con:
            con.execute("UPDATE surveys SET keep_pictures = ? WHERE id = ?", (1 if keep else 0, survey_id))

    def set_maps(self, displays: dict[str, MapDisplay | None]) -> None:
        """Set each named place's display on the public map in one transaction (None clears it). It leaves updated_at
        alone: a display is a choice about the map, not a change to where the unit stood. A display or size outside
        the lists is a ValueError, raised before anything is written."""
        check_maps(displays)
        with _writing(self.state) as con:
            write_maps(con, displays)

    def clear_maps(self) -> int:
        """Clear every place's display on the public map; the number of places that had one."""
        with _writing(self.state) as con:
            return clear_maps_in(con)

    def affirm(self, survey_id: str, boot_id: str) -> None:
        """Record the power-on of the last deploy, opt-in, or mounting save here (never part of a place's answer)."""
        with _writing(self.state) as con:
            con.execute("UPDATE surveys SET pictures_boot_id = ? WHERE id = ?", (boot_id, survey_id))

    def affirmed(self, survey_id: str) -> str | None:
        """The power-on `affirm` last recorded for the place; None for a place never affirmed or not found."""
        with _reading(self.state) as con:
            row = con.execute("SELECT pictures_boot_id FROM surveys WHERE id = ?", (survey_id,)).fetchone()
        return None if row is None else row["pictures_boot_id"]

    def set_heading(self, survey_id: str, sensor_type: str, sensor_name: str, heading_deg: int | None) -> None:
        """Replace one sensor's heading in place (so its order among the place's sensors is kept); None for none. The
        other four, and whether they are confirmed, stay as they are."""
        with _writing(self.state) as con:
            cursor = con.execute(
                "UPDATE survey_sensors SET heading_deg = ? WHERE survey_id = ? AND sensor_type = ? AND sensor_name = ?",
                (heading_deg, survey_id, sensor_type, sensor_name),
            )
            if cursor.rowcount == 0:
                new = SensorHeading(sensor_type=sensor_type, sensor_name=sensor_name, heading_deg=heading_deg)
                _insert_headings(con, survey_id, [new])

    def mountings(self, survey_id: str) -> _MountingList:
        """The place's sensors with how each is mounted, as stored, confirmed or not, in the order they were
        inserted."""
        with _reading(self.state) as con:
            return [_mounting_of(row) for row in con.execute(f"{_MOUNTING_SELECT} ORDER BY rowid", (survey_id,))]

    def unconfirmed(self, survey_id: str) -> _MountingList:
        """The place's sensors whose other four, eight, or written pair wait to be confirmed (see set_in_use), as
        stored, in the order they were inserted."""
        with _reading(self.state) as con:
            return [
                _mounting_of(row)
                for row in con.execute(f"{_MOUNTING_SELECT} AND unconfirmed = 1 ORDER BY rowid", (survey_id,))
            ]

    def set_mounting(self, survey_id: str, mounting: Mounting) -> None:
        """Replace one sensor's heading, the other four, the eight, and the written pair in place (so its order among
        the place's sensors is kept), inserting the row when the sensor has none. What it stores is confirmed. A tick
        is stored as 1 or empty, and `cosine_typed` not said is stored as 0."""
        values = (
            mounting.heading_deg, mounting.pitch_deg, mounting.height_m, mounting.view_distance_m, mounting.measured,
            mounting.mount,
            *(_stored(mounting, key) for key in AIM_FIELDS),
            1 if mounting.cosine_typed else 0, *(getattr(mounting, key) for key in COSINE_FIELDS),
        )
        columns = ("heading_deg", *_MOUNTING_COLUMNS, *_AIM_COLUMNS)
        with _writing(self.state) as con:
            cursor = con.execute(
                f"UPDATE survey_sensors SET {', '.join(f'{column} = ?' for column in columns)}, unconfirmed = 0 "
                "WHERE survey_id = ? AND sensor_type = ? AND sensor_name = ?",
                (*values, survey_id, mounting.sensor_type, mounting.sensor_name),
            )
            if cursor.rowcount == 0:
                con.execute(
                    f"INSERT INTO survey_sensors (survey_id, sensor_type, sensor_name, {', '.join(columns)}) "
                    f"VALUES (?, ?, ?, {', '.join('?' * len(columns))})",
                    (survey_id, mounting.sensor_type, mounting.sensor_name, *values),
                )

    def set_tick(self, survey_id: str, sensor_type: str, sensor_name: str, intersection: bool | None) -> None:
        """Replace one sensor's intersection tick alone, stored as 1 or empty. Every other column, and whether the row
        waits to be confirmed, stay as they are, and a sensor with no row gets none."""
        with _writing(self.state) as con:
            con.execute(
                "UPDATE survey_sensors SET intersection = ? "
                "WHERE survey_id = ? AND sensor_type = ? AND sensor_name = ?",
                (1 if intersection else None, survey_id, sensor_type, sensor_name),
            )

    def rename_sensor(self, sensor_type: str, old: str, new: str) -> None:
        """Move every place's heading for a sensor to its new name, keeping each row's place in the order. A place
        that already has a heading under the new name keeps that one, and its row under the old name goes."""
        if old == new:
            return
        with _writing(self.state) as con:
            con.execute(
                "UPDATE OR IGNORE survey_sensors SET sensor_name = ? WHERE sensor_type = ? AND sensor_name = ?",
                (new, sensor_type, old),
            )
            con.execute("DELETE FROM survey_sensors WHERE sensor_type = ? AND sensor_name = ?", (sensor_type, old))

    def record_correction(
        self,
        survey_id: str,
        deployment_id: str | None,
        field: str,
        old_value: str | None,
        new_value: str | None,
        reason: str | None,
        source: str,  # 'ui' or 'config'
        user_id: int | None,
        now: float | None = None,
    ) -> None:
        with _writing(self.state) as con:
            con.execute(
                "INSERT INTO survey_corrections "
                "(survey_id, deployment_id, field, old_value, new_value, reason, source, at, user_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (survey_id, deployment_id, field, old_value, new_value, reason, source, _timestamp(now), user_id),
            )

    def delete(self, survey_id: str) -> None:
        """Remove a place with its sensors' headings and corrections. The place in use cannot be removed."""
        with _writing(self.state) as con:
            row = con.execute("SELECT status FROM surveys WHERE id = ?", (survey_id,)).fetchone()
            if row is not None and row["status"] == "in_use":
                raise ValueError("the place in use cannot be deleted")
            con.execute("DELETE FROM surveys WHERE id = ?", (survey_id,))

    def reconciled_at(self) -> str | None:
        with _reading(self.state) as con:
            row = con.execute("SELECT value FROM device WHERE key = 'surveys_reconciled_at'").fetchone()
        return None if row is None else row["value"]

    def mark_reconciled(self, now: float | None = None) -> None:
        with _writing(self.state) as con:
            con.execute(
                "INSERT OR REPLACE INTO device (key, value) VALUES ('surveys_reconciled_at', ?)", (_timestamp(now),)
            )
