"""The road geometry behind a radar's speed correction: where each lane crosses the beam, the angle the radar sees it
at, each direction's angle, and the percentages the form is told beside them.

The unit is at the origin, x runs along the road the way the radar is aimed, y across the road to the lanes, and z
up. A lane's centre line is tested at the height a car reflects from, in steps along the road; a spot is in the beam
when it is ahead of the radar, within its range, and inside the ellipse of the beam's half-power widths. This module
does no I/O. Every rounding is half away from zero (coordinates.round_half_away), and nothing here divides by zero or
takes acos of more than 1: with no height or tilt, or no street, both directions get the angle into the road.

A lane is inbound (traffic coming toward the unit, the radar's `^/+`) or outbound (going away from it, `^/-`).
"""

import math
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict

from tm_control.modules.location.coordinates import round_half_away

BEAM_ACROSS_DEG = 20.0  # half power, across the road in today's housing
BEAM_UP_DEG = 24.0
SPOT_HEIGHT_M = 0.6
STEP_M = 0.05
RANGES_M = {"OPS243-A": 100.0, "OPS243-C": 60.0}
UNKNOWN_RANGE_M = 60.0
STEEP_DEG = 35.0
REFERENCE_SPEED_MPS = 13.4112  # 30 mph
ADVICE_STEP_M = 0.25
ADVICE_MAX_M = 30.0
ANGLE_MAX_DEG = 89.0

# What a street's facts can lack (street_missing), in the order they are listed.
StreetFact = Literal["lane_distance_m", "lane_width_m", "lanes", "inbound_side"]


class Street(BaseModel):
    model_config = ConfigDict(frozen=True)  # so a street can be part of the memo's key

    lane_distance_m: float
    lane_width_m: float
    lanes_inbound: int
    lanes_outbound: int
    turn_lane: bool
    inbound_side: Literal["near", "far"]


class Lane(BaseModel):
    kind: Literal["inbound", "outbound", "turn"]
    centre_m: float
    from_m: float | None  # its stretch in the beam; None for a turning lane, a lane outside, or no height or tilt
    to_m: float | None
    stretch_m: float | None  # to_m - from_m; None where from_m is
    angle_deg: float | None  # None for a turning lane, or with no height or tilt
    outside: bool
    left_over_percent: float | None  # what its direction's correction leaves; None where angle_deg is


class Direction(BaseModel):
    angle_deg: float
    reads_low_percent: float
    raises_percent: float
    stretch_m: float | None  # the shortest stretch among its lanes in the beam
    seconds_at_30_mph: float | None


class Aim(BaseModel):
    inbound: Direction
    outbound: Direction
    lanes: list[Lane]  # across the road from the unit; empty without a street
    range_m: float
    beam_across_deg: float
    outside: bool  # a traffic lane has no spot in the beam
    advice_angle_deg: int | None
    advice_distance_m: float | None
    steep: bool
    spread_percent: int
    error_percent: int
    cross_percent: int
    street_missing: list[StreetFact]  # what the street's facts lack to make one (see street_missing); empty otherwise


def range_for(part_number: str | None) -> float:
    """The radar's range from its part number, trimmed and upper-cased; the shorter one for anything else."""
    return RANGES_M.get((part_number or "").strip().upper(), UNKNOWN_RANGE_M)


def range_assumed(part_number: str | None) -> bool:
    """Whether range_for fell back to the shorter range: no part number, a blank, or a model the table doesn't know."""
    return (part_number or "").strip().upper() not in RANGES_M


def street_of(lane_distance_m, lane_width_m, lanes_inbound, lanes_outbound, turn_lane, inbound_side) -> Street | None:
    """The street, when its facts make one: a distance, a width, and at least one lane. A count that is None is 0.
    With lanes both ways the side must be given; with lanes one way only it is near."""
    inbound, outbound = lanes_inbound or 0, lanes_outbound or 0
    if lane_distance_m is None or lane_width_m is None or inbound + outbound == 0:
        return None
    if inbound and outbound and inbound_side is None:
        return None
    return Street(lane_distance_m=lane_distance_m, lane_width_m=lane_width_m, lanes_inbound=inbound,
                  lanes_outbound=outbound, turn_lane=bool(turn_lane),
                  inbound_side=inbound_side if inbound and outbound else "near")


def street_missing(
    lane_distance_m, lane_width_m, lanes_inbound, lanes_outbound, turn_lane, inbound_side
) -> list[StreetFact]:
    """With at least one of the street's six facts entered and no street made of them (street_of), the names of what
    is missing: lane_distance_m, lane_width_m, lanes (no lane either way), then inbound_side (lanes both ways and no
    side). Empty otherwise. A count of 0 and an unticked turning lane aren't entered."""
    inbound, outbound = lanes_inbound or 0, lanes_outbound or 0
    entered = (lane_distance_m is not None, lane_width_m is not None, inbound > 0, outbound > 0, bool(turn_lane),
               inbound_side is not None)
    if not any(entered):
        return []
    missing: list[StreetFact] = []
    if lane_distance_m is None:
        missing.append("lane_distance_m")
    if lane_width_m is None:
        missing.append("lane_width_m")
    if inbound + outbound == 0:
        missing.append("lanes")
    elif inbound and outbound and inbound_side is None:
        missing.append("inbound_side")
    return missing


def _clamped(angle_deg: float) -> float:
    return min(max(angle_deg, 0.0), ANGLE_MAX_DEG)


def _scan(height_m, pitch_deg, road_angle_deg, centre_m, range_m):
    """The steps along a lane's centre line: the first and last in the beam (None when none is), and the step of
    least nearness."""
    pitch, angle = math.radians(pitch_deg), math.radians(road_angle_deg)
    b = (math.cos(pitch) * math.cos(angle), math.cos(pitch) * math.sin(angle), -math.sin(pitch))
    c = (-math.sin(angle), math.cos(angle), 0.0)
    u = (math.sin(pitch) * math.cos(angle), math.sin(pitch) * math.sin(angle), math.cos(pitch))  # b × c
    across, up = BEAM_ACROSS_DEG / 2, BEAM_UP_DEG / 2
    y, z = centre_m, SPOT_HEIGHT_M - height_m
    first = last = nearest = None
    least = math.inf
    for step in range(math.floor(range_m / STEP_M + 1e-9) + 1):
        s = step * STEP_M
        along = s * b[0] + y * b[1] + z * b[2]
        nearness = ((math.degrees(math.atan2(s * c[0] + y * c[1], along)) / across) ** 2
                    + (math.degrees(math.atan2(s * u[0] + y * u[1] + z * u[2], along)) / up) ** 2)
        if nearness < least:
            least, nearest = nearness, s
        if along > 0 and math.sqrt(s * s + y * y + z * z) <= range_m and nearness <= 1:
            first = s if first is None else first
            last = s
    return first, last, nearest


def _angle_at(s: float, centre_m: float, height_m: float) -> float:
    """The angle between the road and the line from the radar to the spot, acos(s / |p|); 0 at the radar itself."""
    length = math.sqrt(s * s + centre_m * centre_m + (SPOT_HEIGHT_M - height_m) ** 2)
    return math.degrees(math.acos(min(s / length, 1.0))) if length > 0 else 0.0


def lane_stretch(height_m: float, pitch_deg: float, road_angle_deg: float, centre_m: float,
                 range_m: float) -> tuple[float, float] | None:
    """From the first step of a lane's centre line in the beam to the last, in metres along the road; None when no
    step is in the beam."""
    first, last, _ = _scan(height_m, pitch_deg, road_angle_deg, centre_m, range_m)
    return None if first is None else (round_half_away(first, 2), round_half_away(last, 2))


def _centres(street: Street) -> list[tuple[str, float]]:
    """The lanes across the road from the unit: the near side's, the turning lane, the far side's."""
    near, far = ("inbound", "outbound") if street.inbound_side == "near" else ("outbound", "inbound")
    counts = {"inbound": street.lanes_inbound, "outbound": street.lanes_outbound}
    kinds = [near] * counts[near] + ["turn"] * street.turn_lane + [far] * counts[far]
    first = street.lane_distance_m + street.lane_width_m / 2
    return [(kind, first + index * street.lane_width_m) for index, kind in enumerate(kinds)]


def _all_in(height_m, pitch_deg, road_angle_deg, centres, range_m) -> bool:
    return all(kind == "turn" or lane_stretch(height_m, pitch_deg, road_angle_deg, centre, range_m) is not None
               for kind, centre in centres)


def _direction(angle_deg: float, stretches: list[float]) -> Direction:
    """Each direction's numbers; `stretches` are its lanes' (Lane.stretch_m), and the shortest is the direction's."""
    angle = round_half_away(_clamped(angle_deg), 1)
    cosine = math.cos(math.radians(angle))
    stretch = min(stretches) if stretches else None
    return Direction(angle_deg=angle, reads_low_percent=round_half_away((1 - cosine) * 100, 1),
                     raises_percent=round_half_away((1 / cosine - 1) * 100, 1), stretch_m=stretch,
                     seconds_at_30_mph=None if stretch is None else round_half_away(stretch / REFERENCE_SPEED_MPS, 1))


def work_out(height_m: float | None, pitch_deg: float | None, road_angle_deg: float, street: Street | None,
             range_m: float, *, street_missing: tuple[StreetFact, ...] = ()) -> Aim:
    """Each lane's stretch and angle, each direction's angle and what it does to speeds, and the advice and
    percentages for the angle into the road (items 12 and 13). `street_missing` is what the street's facts lack (the
    function of that name), put into the answer unchanged.

    The scans are the slow part (a street far from the unit takes most of a second), and the pair, the drawing, and a
    dry run sent again all ask with the same values, so the answer for each set of values is kept (the last 32, for
    every request alike). A caller gets its own copy: changing it changes nothing kept."""
    # The pair (the router's `mounting.cosines` call passes no `street_missing`) and the drawing share one entry only
    # because `street_missing` is empty whenever a street exists. Without a street the two calls differ in that
    # argument and keep an entry each, which only costs a second scan.
    return _worked(height_m, pitch_deg, road_angle_deg, street, range_m, tuple(street_missing)).model_copy(deep=True)


@lru_cache(maxsize=32)
def _worked(height_m: float | None, pitch_deg: float | None, road_angle_deg: float, street: Street | None,
            range_m: float, street_missing: tuple[StreetFact, ...]) -> Aim:
    """work_out's arithmetic; the cache's own result, which no caller sees."""
    road = _clamped(road_angle_deg)
    centres = _centres(street) if street is not None else []
    fits = street is not None and height_m is not None and pitch_deg is not None
    found = {}  # each traffic lane's centre: (its ends in the beam or None, its angle, its stretch or None)
    if fits:
        for kind, centre in centres:
            if kind != "turn":
                first, last, nearest = _scan(height_m, pitch_deg, road, centre, range_m)
                if first is None:
                    found[centre] = (None, _angle_at(nearest, centre, height_m), None)
                else:
                    ends = (round_half_away(first, 2), round_half_away(last, 2))
                    length = round_half_away(ends[1] - ends[0], 2)
                    found[centre] = (ends, _angle_at((first + last) / 2, centre, height_m), length)
    directions = {}
    for which in ("inbound", "outbound"):
        mine = [found[centre] for kind, centre in centres if kind == which and centre in found]
        inside = [each for each in mine if each[0] is not None]
        counted = inside or mine
        angle = sum(each[1] for each in counted) / len(counted) if counted else road
        stretches = [each[2] for each in inside]
        directions[which] = _direction(angle, stretches)
    lanes = []
    for kind, centre in centres:
        ends, angle, stretch = found.get(centre, (None, None, None))
        left_over = None
        if angle is not None:
            ratio = math.cos(math.radians(angle)) / math.cos(math.radians(directions[kind].angle_deg))
            left_over = round_half_away((ratio - 1) * 100, 1)
        start, end = ends if ends is not None else (None, None)
        lanes.append(Lane(kind=kind, centre_m=round_half_away(centre, 2), from_m=start, to_m=end,
                          stretch_m=stretch, angle_deg=None if angle is None else round_half_away(angle, 1),
                          outside=centre in found and ends is None, left_over_percent=left_over))
    outside = any(lane.outside for lane in lanes)
    advice_angle = advice_distance = None
    if outside:
        advice_angle = next((whole for whole in range(math.floor(road), -1, -1)
                             if _all_in(height_m, pitch_deg, whole, centres, range_m)), None)
        # Steps of 0.25 m either way from the distance given, kept to 0 through 30 m (at most 121):
        # the fewest steps first, the smaller distance on a tie.
        given = street.lane_distance_m
        lowest = math.ceil(-given / ADVICE_STEP_M - 1e-9)
        highest = math.floor((ADVICE_MAX_M - given) / ADVICE_STEP_M + 1e-9)
        steps = (step for step in range(lowest, highest + 1) if step != 0)
        for step in sorted(steps, key=lambda step: (abs(step), step)):
            moved = street.model_copy(update={"lane_distance_m": max(given + step * ADVICE_STEP_M, 0.0)})
            if _all_in(height_m, pitch_deg, road, _centres(moved), range_m):
                advice_distance = round_half_away(moved.lane_distance_m, 2)
                break
    tangent = math.tan(math.radians(road))
    half = BEAM_ACROSS_DEG / 2  # the beam's far edge is held at 89°, so cos never reaches 0 from 80° on
    spread = (math.cos(math.radians(road - half)) / math.cos(math.radians(min(road + half, ANGLE_MAX_DEG))) - 1) * 100
    return Aim(inbound=directions["inbound"], outbound=directions["outbound"], lanes=lanes, range_m=range_m,
               beam_across_deg=BEAM_ACROSS_DEG, outside=outside, advice_angle_deg=advice_angle,
               advice_distance_m=advice_distance, steep=road > STEEP_DEG,
               spread_percent=int(round_half_away(spread, 0)),
               error_percent=int(round_half_away(tangent * math.radians(5) * 100, 0)),
               cross_percent=int(round_half_away(tangent * 100, 0)), street_missing=list(street_missing))


def change_percent(now_deg: float, new_deg: float) -> float:
    """What a save does to speeds: (cos now / cos new - 1) × 100, each angle clamped to 0 through 89."""
    now, new = math.radians(_clamped(now_deg)), math.radians(_clamped(new_deg))
    return round_half_away((math.cos(now) / math.cos(new) - 1) * 100, 1)
