"""How a sensor is mounted: the five facts, the limits on them, tilt and distance worked out from each other, the usual
mounts, which changes count, whether to ask "Did the unit move or turn?", and the answer chosen in advance. A radar has
three more kinds of fact: the angle into the road, which counts like the height; the street's facts and the tick, which
never do; and the two cosine angles it is sent, typed or worked out by aim.py: inbound (traffic coming toward the unit,
the radar's `^/+`) then outbound (going away from it, `^/-`).

This module holds every one of those rules and does no I/O. The flows check the same limits on what they read from
config.yml ("init config defaults" and the validator of a mounting correction), pinned against this table by a test in
script/tests. The compass and the heading's own rules are coordinates.py's. Every rounding is half away from zero on the
double's exact value (the flows' `Number(value.toFixed(places))`), and a limit is checked on the rounded value, so what
is stored always satisfies it. No value is put in an error message; MountingError.field names the one refused.
"""

import math
import re
from collections.abc import Iterable, Mapping
from decimal import InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict

from tm_control.core.migrate import (  # noqa: F401  (the one definition of each; see migrate)
    COSINE_KEYS,
    COSINE_MAX_DEG,
    cosine_command,
)
from tm_control.modules.location import aim
from tm_control.modules.location.coordinates import read_heading, round_half_away, valid_heading

FIELDS = ("heading_deg", "pitch_deg", "height_m", "view_distance_m", "mount")
RADAR_FIELDS = ("road_angle_deg",)  # compared by the engine and corrected with FIELDS
STREET_FIELDS = ("lane_distance_m", "lane_width_m", "lanes_inbound", "lanes_outbound", "turn_lane", "inbound_side")
AIM_FIELDS = RADAR_FIELDS + STREET_FIELDS + ("intersection",)
PITCH_MAX = 90.0
HEIGHT_MAX_M = 100.0
VIEW_DISTANCE_MAX_M = 1000.0
ROAD_ANGLE_MAX_DEG = aim.ANGLE_MAX_DEG
LANE_DISTANCE_MAX_M = 100.0
LANE_WIDTH_MAX_M = 10.0
LANES_MAX = 3
MOUNT_KEY = re.compile(r"^[a-z0-9_]{1,32}$")
MOVED_HEADING_DEG = 20
MOVED_HEIGHT_M = 0.3
MOVED_PITCH_DEG = 5.0
MOVED_ROAD_ANGLE_DEG = 10.0
AIR_QUALITY = "airquality_monitors"
RADARS = "radars"
CAMERAS = "cameras"
_NUMBERS = ("pitch_deg", "height_m", "view_distance_m")
_AIM_NUMBERS = ("road_angle_deg", "lane_distance_m", "lane_width_m")
_COUNTS = ("lanes_inbound", "lanes_outbound")
TICKS = ("turn_lane", "intersection")  # the two ticks; tmdb and the store keep them as 1 or empty
COSINE_FIELDS = (COSINE_KEYS["inbound"], COSINE_KEYS["outbound"])  # the radar's two angles, inbound then outbound
ANGLE_APART_DEG = 0.05  # two cosine angles further apart than this differ
# Every field a Write can name, in the order it names them
WRITE_FIELDS = (*FIELDS, "measured", *AIM_FIELDS, "cosine_typed", *COSINE_FIELDS)
_SIDES = ("near", "far")

# Each number's decimal places, what it must be, and the sentence that says so (the flows' texts).
_LIMITS = {
    "pitch_deg": (1, lambda value: 0 <= value <= PITCH_MAX, "isn't a number from 0 to 90"),
    "height_m": (2, lambda value: 0 < value <= HEIGHT_MAX_M, "isn't a number above 0 and at most 100"),
    "view_distance_m": (2, lambda value: 0 <= value <= VIEW_DISTANCE_MAX_M, "isn't a number from 0 to 1000"),
    "road_angle_deg": (1, lambda value: 0 <= value <= ROAD_ANGLE_MAX_DEG, "isn't a number from 0 to 89"),
    "lane_distance_m": (2, lambda value: 0 <= value <= LANE_DISTANCE_MAX_M, "isn't a number from 0 to 100"),
    "lane_width_m": (2, lambda value: 0 < value <= LANE_WIDTH_MAX_M, "isn't a number above 0 and at most 10"),
    "cosine_inbound_deg": (1, lambda value: 0 <= value <= COSINE_MAX_DEG, "isn't a number from 0 to 89"),
    "cosine_outbound_deg": (1, lambda value: 0 <= value <= COSINE_MAX_DEG, "isn't a number from 0 to 89"),
}
_COUNT_TEXT = "isn't a whole number from 0 to 3"
_SIDE_TEXT = "isn't near or far"
_TICK_TEXT = "isn't true or false"


class Mount(BaseModel):
    key: str
    title: str
    height_m: float
    pitch_deg: float
    road_angle_deg: float | None = None
    intersection: bool = False


MOUNTS = (
    Mount(key="tripod", title="Tripod beside the road", height_m=2.13, pitch_deg=15.0, road_angle_deg=45.0),
    Mount(key="pole", title="Pole or sign post", height_m=3.66, pitch_deg=15.0, road_angle_deg=30.0),
    Mount(key="window", title="Upstairs window over an intersection", height_m=4.88, pitch_deg=15.0,
          intersection=True),
)


class Street(BaseModel):
    key: str
    title: str
    note: str
    lane_distance_m: float
    lane_width_m: float
    lanes_inbound: int
    lanes_outbound: int
    turn_lane: bool
    shared_lane: bool = False  # one lane for both directions: the page leaves the near side unsaid


# Example streets to start from, not measurements of any street: the page fills a radar's street fields from one and
# the person changes what differs. Held in metres, as the feet they are usually told in converted (20 ft, 10 ft, 11 ft,
# 12 ft).
STREETS = (
    Street(key="neighbourhood", title="Neighbourhood street",
           note="No centre line: one shared lane, parking on both sides",
           lane_distance_m=6.10, lane_width_m=3.05, lanes_inbound=1, lanes_outbound=1, turn_lane=False,
           shared_lane=True),
    Street(key="business", title="Business street", note="One lane each way, parking on both sides",
           lane_distance_m=6.10, lane_width_m=3.35, lanes_inbound=1, lanes_outbound=1, turn_lane=False),
    Street(key="arterial", title="Arterial", note="Two lanes each way and a turning lane, no parking",
           lane_distance_m=3.66, lane_width_m=3.66, lanes_inbound=2, lanes_outbound=2, turn_lane=True),
)


class Mounting(BaseModel):
    """One sensor's five facts, and a radar's eight more (a camera's one, `intersection`) and its two typed cosine
    angles, which are the form's own and used only with `cosine_typed`. Strict, so '40' and True are never taken for
    numbers."""

    model_config = ConfigDict(strict=True)

    sensor_type: str
    sensor_name: str
    heading_deg: int | None = None
    pitch_deg: float | None = None
    height_m: float | None = None
    view_distance_m: float | None = None
    measured: Literal["pitch", "distance"] | None = None
    mount: str | None = None
    road_angle_deg: float | None = None
    lane_distance_m: float | None = None
    lane_width_m: float | None = None
    lanes_inbound: int | None = None
    lanes_outbound: int | None = None
    turn_lane: bool | None = None
    inbound_side: Literal["near", "far"] | None = None
    intersection: bool | None = None
    cosine_typed: bool | None = None  # None: not said (a body that leaves it out keeps the file's); not typed
    cosine_inbound_deg: float | None = None
    cosine_outbound_deg: float | None = None


class MountingError(ValueError):
    """A value refused. `field` is its name; the message is a sentence with no value in it."""

    def __init__(self, field: str, message: str):
        super().__init__(f"{field} {message}")
        self.field = field


class Change(BaseModel):
    sensor_type: str
    sensor_name: str
    field: str
    counts: bool


class SensorKey(BaseModel):
    sensor_type: str
    sensor_name: str


class Review(BaseModel):
    changes: list[Change]
    ask: bool
    suggested: Literal["moved", "measured"] | None
    new_deployments: list[SensorKey]


class Write(BaseModel):
    """A sensor a save writes, and the fields whose values it changes from the ones the page was given."""

    sensor_type: str
    sensor_name: str
    # of WRITE_FIELDS, in its order. Empty when only the control app's own copy changes, when a typed angle moves
    # 0.05 degrees or less, and when a hand-written tick is copied to another block (config.yml is still rewritten)
    fields: list[str]


def _rounded(value, places: int) -> float | None:
    """`value` rounded to `places`, or None when it isn't a finite int or float (a bool, text, NaN, and so on)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        if not math.isfinite(value):
            return None
        return round_half_away(value, places)
    except (OverflowError, InvalidOperation):
        return None  # too large to round: it is outside every limit anyway


def _settled(key: str, value) -> float | None:
    """The value rounded when it is within the key's limits (the three of item 1, the three of item 9, and the two
    typed angles), else None."""
    places, within, _ = _LIMITS[key]
    rounded = _rounded(value, places)
    return rounded if rounded is not None and within(rounded) else None


def _whole_count(value) -> int | None:
    """A lane count as the flows read it: a whole number from 0 to 3 (JavaScript's 2.0 is 2), else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not (math.isfinite(value) and value.is_integer()):
        return None
    return int(value) if 0 <= value <= LANES_MAX else None


def _kinds_with(sensor_type: str) -> tuple[bool, bool]:
    """(the radar's seven, the intersection tick) a sensor of this type has."""
    return sensor_type == RADARS, sensor_type in (RADARS, CAMERAS)


def distance_from_tilt(height_m: float | None, pitch_deg: float | None) -> float | None:
    """Along the ground to the centre of the view, `height / tan(tilt)` to two places. None with no height, with a
    tilt of 0 (the centre is at the horizon), or when the result is over 1,000."""
    if height_m is None or pitch_deg is None or pitch_deg == 0:
        return None
    distance = round_half_away(height_m / math.tan(math.radians(pitch_deg)), 2)
    return distance if distance <= VIEW_DISTANCE_MAX_M else None


def tilt_from_distance(height_m: float | None, view_distance_m: float | None) -> float | None:
    """The tilt below level, `atan2(height, distance)` in degrees to one place; 90 when the distance is 0. None with
    no height."""
    if height_m is None or view_distance_m is None:
        return None
    return round_half_away(math.degrees(math.atan2(height_m, view_distance_m)), 1)


def missing(mountings: Iterable[Mounting]) -> list[tuple[str, str, str]]:
    """(sensor_type, sensor_name, field) for each camera or radar whose heading is None, in the order given, then for
    each radar whose angle into the road is None. An air-quality monitor has neither, so it is never listed."""
    found = [m for m in mountings if m.sensor_type in ("cameras", "radars")]
    return [(m.sensor_type, m.sensor_name, "heading_deg") for m in found if m.heading_deg is None] + [
        (m.sensor_type, m.sensor_name, "road_angle_deg")
        for m in found
        if m.sensor_type == "radars" and m.road_angle_deg is None
    ]


def read(sensor_type: str, sensor_name: str, raw: Mapping) -> Mounting:
    """A sensor's `deployment` mapping as "init config defaults" settles it, as the control app sees it. Each of the
    three numbers is rounded and kept when within its limits, the mount when it is a key, and anything else, or blank,
    is None. The heading is read as coordinates.read_heading does. `measured` is None: the file doesn't say. Never
    raises."""
    block = raw if isinstance(raw, Mapping) else {}
    numbers = {key: _settled(key, block.get(key)) for key in _NUMBERS}
    mount = block.get("mount")
    return Mounting(
        sensor_type=sensor_type,
        sensor_name=sensor_name,
        heading_deg=read_heading(block),
        mount=mount if isinstance(mount, str) and MOUNT_KEY.fullmatch(mount) else None,
        **numbers,
        **_read_aim(sensor_type, block),
    )


def _read_aim(sensor_type: str, block: Mapping) -> dict:
    """The eight as "init config defaults" settles them: the radar's seven only on a radar, `intersection` on a radar
    or a camera, each a value within its limits, a tick `True` (false and blank are none), and anything else none."""
    radar, camera = _kinds_with(sensor_type)
    found: dict = dict.fromkeys(AIM_FIELDS)
    if radar:
        for key in _AIM_NUMBERS:
            found[key] = _settled(key, block.get(key))
        for key in _COUNTS:
            found[key] = _whole_count(block.get(key))
        side = block.get("inbound_side")
        found["inbound_side"] = side if isinstance(side, str) and side in _SIDES else None
        found["turn_lane"] = True if block.get("turn_lane") is True else None
    if camera:
        found["intersection"] = True if block.get("intersection") is True else None
    return found


def _checked_aim(given: Mounting, radar: bool, camera: bool) -> dict:
    """The eight and the typed angles as `checked` returns them. The radar's seven, the typed angles, and the choice
    of typing them are refused on a sensor that isn't a radar, and `intersection` on one that is neither a radar nor
    a camera; a tick or the choice that is false is read as none first (a tick box can't tell "no" from "nobody said",
    decision 18), so it is never refused where there is no such fact; each value is checked on its rounded value, a
    tick is True or None, and the typed angles are None unless they are typed. Raises MountingError, naming the
    field, never the value."""
    given = given.model_copy(update={key: None for key in (*TICKS, "cosine_typed") if getattr(given, key) is False})
    for key in AIM_FIELDS + COSINE_FIELDS:
        allowed = camera if key == "intersection" else radar
        if not allowed and getattr(given, key) is not None:
            raise MountingError(key, "isn't recorded for this kind of sensor")
    if not radar and given.cosine_typed:
        raise MountingError("cosine_typed", "isn't recorded for this kind of sensor")
    kept: dict = dict.fromkeys(AIM_FIELDS)
    typed: dict = dict.fromkeys(COSINE_FIELDS)
    for key in _AIM_NUMBERS + tuple(typed):
        value = getattr(given, key)
        if value is None:
            continue
        settled = _settled(key, value)
        if settled is None:
            raise MountingError(key, _LIMITS[key][2])
        (typed if key in typed else kept)[key] = settled
    for key in _COUNTS:
        value = getattr(given, key)
        if value is not None:
            count = _whole_count(value)
            if count is None:
                raise MountingError(key, _COUNT_TEXT)
            kept[key] = count
    side = given.inbound_side
    if side is not None:
        if not isinstance(side, str) or side not in _SIDES:
            raise MountingError("inbound_side", _SIDE_TEXT)
        kept["inbound_side"] = side
    for key in TICKS:
        value = getattr(given, key)
        if value is not None and not isinstance(value, bool):
            raise MountingError(key, _TICK_TEXT)
        kept[key] = True if value is True else None
    if given.cosine_typed is not True:
        typed = dict.fromkeys(typed)
    return {**kept, **typed, "cosine_typed": given.cosine_typed is True}


def checked(given: Mounting, mounts: tuple[Mount, ...] = MOUNTS, keep: str | None = None) -> Mounting:
    """What the API may save: each value within item 1's limits (checked on the rounded value, which is returned), the
    mount one of `mounts` or `keep` (the key config.yml already holds for this sensor, which may be any the file
    allows), a tilt or distance only with `measured`, and the unmeasured one of the two worked out from the measured
    one and the height, whatever was sent for it. A measured value that is empty empties both and `measured`. An
    air-quality monitor has a heading and nothing else. A radar's eight and its typed angles are checked against item
    9's limits too; a camera has `intersection` of them, and a tick that is false is stored as none. Raises
    MountingError."""
    heading = given.heading_deg
    if heading is not None and not valid_heading(heading):
        raise MountingError("heading_deg", "isn't a whole number from 0 to 359")
    if given.sensor_type == AIR_QUALITY:
        for field in FIELDS[1:] + ("measured",):
            if getattr(given, field) is not None:
                raise MountingError(field, "isn't recorded for an air-quality monitor")
        _checked_aim(given, False, False)
        return Mounting(sensor_type=given.sensor_type, sensor_name=given.sensor_name, heading_deg=heading)

    if given.measured not in ("pitch", "distance", None):
        raise MountingError("measured", "must be pitch or distance")
    if given.mount is not None and given.mount != keep and given.mount not in {mount.key for mount in mounts}:
        raise MountingError("mount", "isn't one of the usual mounts")
    measured = given.measured
    if measured is None:
        for key in ("pitch_deg", "view_distance_m"):
            if getattr(given, key) is not None:
                raise MountingError(key, "needs the tilt or the distance named as the measured one")
    # the height and the measured one of tilt and distance are checked; the other is worked out and never looked at
    numbers = {}
    for key in _NUMBERS:
        if key == {"pitch": "view_distance_m", "distance": "pitch_deg"}.get(measured):
            continue
        value = getattr(given, key)
        numbers[key] = None if value is None else _settled(key, value)
        if value is not None and numbers[key] is None:
            raise MountingError(key, _LIMITS[key][2])
    pitch, height, distance = numbers.get("pitch_deg"), numbers.get("height_m"), numbers.get("view_distance_m")
    if measured == "pitch":
        distance = distance_from_tilt(height, pitch)
        measured = None if pitch is None else measured
    elif measured == "distance":
        pitch = tilt_from_distance(height, distance)
        measured = None if distance is None else measured
    if measured is None:
        pitch, distance = None, None
    radar, camera = _kinds_with(given.sensor_type)
    return Mounting(
        sensor_type=given.sensor_type,
        sensor_name=given.sensor_name,
        heading_deg=heading,
        pitch_deg=pitch,
        height_m=height,
        view_distance_m=distance,
        measured=measured,
        mount=given.mount,
        **_checked_aim(given, radar, camera),
    )


def with_cameras_ticks(
    found: list[Mounting], radar_of: Mapping[tuple[str, str], tuple[str, str]]
) -> list[Mounting]:
    """The sensors as read, with each radar that cameras name (radar_of: camera -> its radar) ticked at an intersection
    when its own block or any of those cameras' has the tick: the tick is one fact for a radar and its cameras, and the
    setup guide has it written on the camera. Cameras, and radars no camera names, are as read."""
    ticked = {
        radar for camera, radar in radar_of.items()
        for each in found
        if (each.sensor_type, each.sensor_name) == camera and each.intersection is True
    }
    return [
        each.model_copy(update={"intersection": True}) if (each.sensor_type, each.sensor_name) in ticked else each
        for each in found
    ]


def turn(old: Mounting, new: Mounting) -> int | None:
    """The size of a turn: the smaller angle between two headings, 350 to 10 being 20. None when a side has none."""
    if old.heading_deg is None or new.heading_deg is None:
        return None
    angle = abs(old.heading_deg - new.heading_deg) % 360
    return min(angle, 360 - angle)


def _listed_tilt_or_distance(old: Mounting, new: Mounting) -> str:
    """Of the tilt and the distance, the one a review lists: the new measured one, else the old one's, else the tilt."""
    measured = new.measured or old.measured
    return "view_distance_m" if measured == "distance" else "pitch_deg"


def _difference(before: float | None, after: float | None) -> float:
    return 0.0 if before is None or after is None else round(abs(after - before), 6)


def _is_large(field: str, old: Mounting, new: Mounting) -> bool:
    """Whether a counting change of the heading, the height, or the angle into the road is big enough for the answer
    to start as "moved or turned". Clearing a value has no size."""
    if field == "heading_deg":
        angle = turn(old, new)
        return angle is not None and angle >= MOVED_HEADING_DEG
    if field == "road_angle_deg":
        return _difference(old.road_angle_deg, new.road_angle_deg) >= MOVED_ROAD_ANGLE_DEG
    return _difference(old.height_m, new.height_m) >= MOVED_HEIGHT_M


def review(
    old: list[Mounting],
    new: list[Mounting],
    recorded: Mapping[tuple[str, str], bool | None],
    moved: bool | None,
) -> Review:
    """Which values changed, whether the question is asked, the answer chosen in advance, and where a new deployment
    starts if the answer is "moved or turned".

    A change counts when a value that was set is changed or cleared: the heading, the height, the angle into the road,
    or the measured one of the tilt and the distance. Filling in an empty value doesn't count, and the mount never
    does. The street's facts, the tick, and the typed angles are never listed or counted. The one worked out
    is never listed, but a tilt that moved 5 degrees or more, however it came about, makes "moved" the answer. The
    question is asked when a sensor has a change that counts and `recorded` doesn't say False for it (False is nothing
    recorded; True, None, or no key all count as something).
    """
    before = {(mounting.sensor_type, mounting.sensor_name): mounting for mounting in old}
    changes: list[Change] = []
    counting: list[tuple[str, str]] = []
    large = False
    for after in new:
        key = (after.sensor_type, after.sensor_name)
        was = before.get(key)
        if was is None:
            continue
        listed_tilt_or_distance = _listed_tilt_or_distance(was, after)
        for field in FIELDS + RADAR_FIELDS:
            if field in ("pitch_deg", "view_distance_m") and field != listed_tilt_or_distance:
                continue
            if getattr(was, field) == getattr(after, field):
                continue
            counts = field != "mount" and getattr(was, field) is not None
            changes.append(Change(sensor_type=key[0], sensor_name=key[1], field=field, counts=counts))
            if counts:
                if key not in counting:
                    counting.append(key)
                if field in ("heading_deg", "height_m", "road_angle_deg"):
                    large = large or _is_large(field, was, after)
        # the tilt, measured or worked out from a measured distance, whatever changed it: the camera's aim moved
        if key in counting and _difference(was.pitch_deg, after.pitch_deg) >= MOVED_PITCH_DEG:
            large = True
    ask = any(recorded.get(key) is not False for key in counting)
    suggested = None if not ask else ("moved" if large else "measured")
    started = [SensorKey(sensor_type=key[0], sensor_name=key[1]) for key in counting] if moved is True else []
    return Review(changes=changes, ask=ask, suggested=suggested, new_deployments=started)


def read_cosine(radar: Mapping) -> tuple[float, float]:
    """A radar's two cosine keys as "init config defaults" settles them: (inbound, outbound), each a number that
    rounds to 0 through 89 at one decimal, else 0 (a blank, a bool, text, a list, NaN, and so on). Never raises."""
    block = radar if isinstance(radar, Mapping) else {}
    inbound, outbound = (_settled(COSINE_KEYS[way], block.get(COSINE_KEYS[way])) for way in ("inbound", "outbound"))
    return (0.0 if inbound is None else inbound, 0.0 if outbound is None else outbound)


def cosines(mounting: Mounting, range_m: float) -> tuple[float, float]:
    """The pair (inbound, outbound) a save writes for a radar: the typed pair when `cosine_typed` (a None is 0), else
    the pair aim.work_out gives for the angle into the road, the street, the height, and the tilt, else 0 and 0 with
    no angle into the road."""
    if mounting.cosine_typed:
        return (mounting.cosine_inbound_deg or 0.0, mounting.cosine_outbound_deg or 0.0)
    if mounting.road_angle_deg is None:
        return (0.0, 0.0)
    street = aim.street_of(*(getattr(mounting, key) for key in STREET_FIELDS))
    worked = aim.work_out(mounting.height_m, mounting.pitch_deg, mounting.road_angle_deg, street, range_m)
    return (worked.inbound.angle_deg, worked.outbound.angle_deg)


def _worked_from(mounting: Mounting) -> tuple:
    """What `cosines` works a pair out from, as it reads it: the height, the tilt, the angle into the road, and the
    street's facts (a count that is None is 0, a tick is true or not), and whether the angles are typed."""
    street = {key: getattr(mounting, key) for key in STREET_FIELDS}
    street.update({key: street[key] or 0 for key in _COUNTS}, turn_lane=bool(street["turn_lane"]))
    return (
        mounting.height_m, mounting.pitch_deg, mounting.road_angle_deg, *street.values(), bool(mounting.cosine_typed)
    )


def written_pair(mounting: Mounting, stored: Mounting | None, part_number: str | None) -> tuple[float, float]:
    """The pair a save writes for a radar's values: `cosines` for the range of the model the radar reports
    (aim.range_for), except while it hasn't said its model (`part_number` None, blank, or all spaces, as aim.range_for
    reads them: no answer yet, as for some seconds after Node-RED starts, or none while it is unplugged) and the values
    `cosines` reads are the stored row's (`stored`: the store's row for the place, None for none; a row whose values
    wait after a move holds none of them). The pair is then the stored one (none stored is 0 and 0), worked out for the
    range the radar had when it was saved, so the same values never read as a change only because the radar hasn't
    answered. A typed pair is the same either way."""
    if (
        not mounting.cosine_typed and not (part_number or "").strip() and stored is not None
        and _worked_from(mounting) == _worked_from(stored)
    ):
        return (stored.cosine_inbound_deg or 0.0, stored.cosine_outbound_deg or 0.0)
    return cosines(mounting, aim.range_for(part_number))


def pairs_apart(one: tuple[float, float], other: tuple[float, float]) -> bool:
    """Whether two (inbound, outbound) pairs differ: either angle is further apart than ANGLE_APART_DEG."""
    return any(abs(a - b) > ANGLE_APART_DEG for a, b in zip(one, other, strict=True))


def changed_fields(
    before: Mounting, after: Mounting,
    file_pair: tuple[float, float] | None, pair: tuple[float, float] | None,
) -> list[str]:
    """Each of FIELDS, measured, AIM_FIELDS, and cosine_typed (as a bool) whose value on `after` isn't `before`'s, and,
    with both pairs given (a radar), each cosine key whose angle in `pair` is more than ANGLE_APART_DEG from
    `file_pair`'s."""
    fields = [key for key in (*FIELDS, "measured", *AIM_FIELDS) if getattr(after, key) != getattr(before, key)]
    if bool(after.cosine_typed) != bool(before.cosine_typed):
        fields.append("cosine_typed")
    if file_pair is not None and pair is not None:
        fields += [
            key for key, written, held in zip(COSINE_FIELDS, pair, file_pair, strict=True)
            if abs(written - held) > ANGLE_APART_DEG
        ]
    return fields


def answered_differs(
    answered: tuple[float | None, float | None], file: tuple[float, float]
) -> bool | None:
    """Whether the angles a radar answered (inbound, outbound; None for one it didn't give) aren't the file's pair:
    True when one it gave is further off than ANGLE_APART_DEG, False when it gave both and they agree, None when it
    gave fewer than both and what it gave agrees (including neither: it hasn't answered, or its firmware doesn't
    report them)."""
    given = [(got, want) for got, want in zip(answered, file, strict=True) if got is not None]
    if any(abs(got - want) > ANGLE_APART_DEG for got, want in given):
        return True
    return False if len(given) == 2 else None


def reads_typed(stored: Mounting | None, file: tuple[float, float]) -> bool:
    """Whether a radar's two angles read as typed, which only the store says: typed when the store says so; else typed
    when the store holds no pair a save wrote (`stored` is a row with a heading alone, one that waits, or none) and the
    file's two keys (`file`) aren't both 0, a pair that came from the upgrade or a hand edit; else worked out."""
    stored_pair = (None, None) if stored is None else (stored.cosine_inbound_deg, stored.cosine_outbound_deg)
    return (stored is not None and stored.cosine_typed is True) or (
        stored_pair == (None, None) and file != (0.0, 0.0)
    )


def kept_pair(pair: tuple[float, float]) -> tuple[float | None, float | None]:
    """A written pair as the store keeps it: as written, or none for 0 and 0."""
    return (None, None) if pair == (0.0, 0.0) else pair
