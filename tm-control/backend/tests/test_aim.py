"""The road geometry behind a radar's speed correction: each lane's stretch in the beam and its angle, each direction's
angle, and the percentages the form is told. The numbers were worked from the plan's item 12 as written; the two
lane_stretch cases were also worked by hand."""

import itertools
import math

import pytest

from tm_control.modules.location import aim
from tm_control.modules.location.coordinates import round_half_away

LANE = 0.05 + 1e-9  # a lane's angle is asserted within 0.05°


def street(inbound=1, outbound=1, turn=False, side="near", distance=2.7, width=3.4) -> aim.Street:
    return aim.Street(lane_distance_m=distance, lane_width_m=width, lanes_inbound=inbound, lanes_outbound=outbound,
                      turn_lane=turn, inbound_side=side)


def lane_at(result: aim.Aim, centre: float) -> aim.Lane:
    return next(lane for lane in result.lanes if lane.centre_m == centre)


# --- one lane's stretch, worked by hand ---------------------------------------------------------------------------


def test_a_lane_straight_under_the_beam():
    # 2.4 / tan 27° is 4.71 and 2.4 / tan 3° is 45.79: the first and last spots on the 0.05 m steps inside them.
    assert aim.lane_stretch(3.0, 15.0, 0.0, 0.0, 100.0) == (4.75, 45.75)


def test_a_flat_lane():
    # 5 / tan 30° is 8.66 and 5 / tan 10° is 28.36; the angle at the middle of the stretch is 15.1°.
    assert aim.lane_stretch(0.6, 0.0, 20.0, 5.0, 100.0) == (8.70, 28.35)
    result = aim.work_out(0.6, 0.0, 20.0, street(inbound=1, outbound=0, distance=3.3, width=3.4), 100.0)
    assert lane_at(result, 5.0).angle_deg == pytest.approx(15.1, abs=LANE)


# --- the cases ---------------------------------------------------------------------------------------------------

CASES = {
    "A": dict(angle=20.0, street=street(), range_m=100.0, inbound=(18.6, 18.7), outbound=(18.6, 18.7),
              lanes={4.4: (7.65, 22.05, 18.65), 7.8: (13.70, 34.65, 18.65)}),
    "B": dict(angle=20.0, street=street(inbound=2, outbound=2, turn=True), range_m=100.0, inbound=(18.6, 18.7),
              outbound=(19.1,), lanes={14.6: (27.85, 57.80, 19.06), 18.0: (35.40, 68.90, 19.20)}),
    "C": dict(angle=45.0, height=2.13, tilt=15.0, street=street(), range_m=100.0, inbound=(45.2,), outbound=(45.1,),
              lanes={4.4: (3.05, 6.20, None), 7.8: (5.75, 10.10, None)}),
    "D": dict(angle=20.0, street=street(inbound=3, outbound=3, turn=True), range_m=60.0, inbound=(18.7,), outbound=(23.4,),
              lanes={24.8: (50.95, 54.55, 25.28)}),
    "E": dict(angle=58.0, street=street(), range_m=100.0, inbound=(59.1,), outbound=(57.9,),
              lanes={4.4: (None, None, 59.10), 7.8: (3.20, 7.05, None)}),
    "F": dict(angle=20.0, street=street(side="far"), range_m=100.0, inbound=(18.6, 18.7), outbound=(18.6, 18.7),
              lanes={}),
    "H": dict(angle=30.0, street=street(inbound=2, outbound=0), range_m=100.0, inbound=(29.3,), outbound=(30.0,),
              lanes={4.4: (5.55, 12.15, None), 7.8: (9.25, 20.15, None)}),
}


def worked(name: str) -> aim.Aim:
    case = CASES[name]
    return aim.work_out(case.get("height", 3.0), case.get("tilt", 12.0), case["angle"], case["street"],
                        case["range_m"])


@pytest.mark.parametrize("name", CASES)
def test_work_out(name):
    case, result = CASES[name], worked(name)
    assert result.inbound.angle_deg in case["inbound"]
    assert result.outbound.angle_deg in case["outbound"]
    for centre, (start, end, angle) in case["lanes"].items():
        lane = lane_at(result, centre)
        assert (lane.from_m, lane.to_m) == (start, end)
        if angle is not None:
            assert lane.angle_deg == pytest.approx(angle, abs=LANE)


def test_the_lanes_run_across_the_road_from_the_unit():
    lanes = worked("B").lanes
    assert [(lane.kind, lane.centre_m) for lane in lanes] == [
        ("inbound", 4.4), ("inbound", 7.8), ("turn", 11.2), ("outbound", 14.6), ("outbound", 18.0)]
    turn = lanes[2]
    assert (turn.from_m, turn.to_m, turn.angle_deg, turn.left_over_percent, turn.outside) == (
        None, None, None, None, False)
    assert lane_at(worked("F"), 4.4).kind == "outbound"
    assert lane_at(worked("F"), 7.8).kind == "inbound"


def test_inbound_lanes_give_the_inbound_angle():
    # one lane each way, a road angle where the near and far lanes read differently (59.1° and 57.9°)
    near = aim.work_out(3.0, 12.0, 58.0, street(side="near"), 100.0)
    assert [lane.kind for lane in near.lanes] == ["inbound", "outbound"]
    assert near.inbound.angle_deg == near.lanes[0].angle_deg == 59.1
    assert near.outbound.angle_deg == near.lanes[1].angle_deg == 57.9
    far = aim.work_out(3.0, 12.0, 58.0, street(side="far"), 100.0)
    assert [lane.kind for lane in far.lanes] == ["outbound", "inbound"]
    assert far.inbound.angle_deg == far.lanes[1].angle_deg == 57.9
    assert far.outbound.angle_deg == far.lanes[0].angle_deg == 59.1
    assert (near.inbound.angle_deg, near.outbound.angle_deg) == (far.outbound.angle_deg, far.inbound.angle_deg)


def test_the_shortest_stretch_and_its_seconds():
    assert (worked("A").inbound.stretch_m, worked("A").inbound.seconds_at_30_mph) == (14.40, 1.1)
    assert (worked("C").inbound.stretch_m, worked("C").inbound.seconds_at_30_mph) == (3.15, 0.2)


def test_a_lane_outside_the_beam():
    result = worked("E")
    lane = lane_at(result, 4.4)
    assert lane.outside and (lane.from_m, lane.to_m) == (None, None)
    assert result.outside
    assert (result.advice_angle_deg, result.advice_distance_m) == (55, 2.95)
    assert (result.inbound.stretch_m, result.inbound.seconds_at_30_mph) == (None, None)
    for name in "ABCD":
        each = worked(name)
        assert not each.outside
        assert (each.advice_angle_deg, each.advice_distance_m) == (None, None)
        assert not any(lane.outside for lane in each.lanes)


def test_what_is_left_over_in_each_lane():
    near, far = lane_at(worked("B"), 14.6).left_over_percent, lane_at(worked("B"), 18.0).left_over_percent
    # Unrounded they are +0.02 and -0.06, either side of the direction's 19.1°; to one decimal, 0.0 and -0.1.
    assert abs(near) <= 0.1 and abs(far) <= 0.1
    assert near >= 0.0 > far


@pytest.mark.parametrize("height, tilt, given", [(3.0, 12.0, None), (None, 12.0, street()), (3.0, None, street())])
def test_without_a_street_both_directions_get_the_angle(height, tilt, given):
    result = aim.work_out(height, tilt, 20.0, given, 100.0)
    assert (result.inbound.angle_deg, result.outbound.angle_deg) == (20.0, 20.0)
    assert (result.inbound.stretch_m, result.inbound.seconds_at_30_mph) == (None, None)
    assert not result.outside and (result.advice_angle_deg, result.advice_distance_m) == (None, None)
    if given is None:
        assert result.lanes == []
    else:
        assert [(lane.kind, lane.centre_m) for lane in result.lanes] == [("inbound", 4.4), ("outbound", 7.8)]
        for lane in result.lanes:
            assert (lane.from_m, lane.to_m, lane.angle_deg, lane.left_over_percent, lane.outside) == (
                None, None, None, None, False)


@pytest.mark.parametrize("given, expected", [
    ((None, 3.4, 1, 1, False, "near"), None),
    ((2.7, None, 1, 1, False, "near"), None),
    ((2.7, 3.4, 0, 0, True, "near"), None),
    ((2.7, 3.4, None, None, None, "near"), None),
    ((2.7, 3.4, 1, 1, False, None), None),
    ((2.7, 3.4, 1, None, None, None), street(inbound=1, outbound=0)),
    ((2.7, 3.4, None, 2, True, "far"), street(inbound=0, outbound=2, turn=True)),
    ((2.7, 3.4, 2, 1, True, "far"), street(inbound=2, outbound=1, turn=True, side="far")),
])
def test_street_of(given, expected):
    assert aim.street_of(*given) == expected


def test_the_percentages():
    rows = [aim.work_out(None, None, angle, None, 100.0) for angle in (18.6, 45.0)]
    assert [(row.inbound.raises_percent, row.inbound.reads_low_percent) for row in rows] == [(5.5, 5.2), (41.4, 29.3)]
    rows = [aim.work_out(None, None, angle, None, 100.0) for angle in (20.0, 30.0, 45.0)]
    assert [row.error_percent for row in rows] == [3, 5, 9]
    assert [row.spread_percent for row in rows] == [14, 23, 43]
    assert [row.cross_percent for row in rows] == [36, 58, 100]
    assert [aim.work_out(None, None, angle, None, 100.0).steep for angle in (35.0, 35.1)] == [False, True]
    assert (aim.change_percent(0, 18.6), aim.change_percent(18.6, 20.0), aim.change_percent(20.0, 0)) == (
        5.5, 0.9, -6.0)
    assert rows[0].beam_across_deg == aim.BEAM_ACROSS_DEG and rows[0].range_m == 100.0


@pytest.mark.parametrize("angle", [0.0, 89.0])
@pytest.mark.parametrize("given", [None, street(), street(inbound=3, outbound=3, turn=True)])
def test_the_edges_of_the_angle(angle, given):
    result = aim.work_out(3.0, 12.0, angle, given, 100.0)
    for direction in (result.inbound, result.outbound):
        assert 0.0 <= direction.angle_deg <= 89.0
    for now, new in ((angle, 89.0), (89.0, angle)):
        found = aim.change_percent(now, new)
        # (cos now / cos new - 1) × 100 to one decimal, with the angles held to 0 through 89
        formula = round_half_away((math.cos(math.radians(now)) / math.cos(math.radians(new)) - 1) * 100, 1)
        assert math.isfinite(found) and found == formula
        assert (found > 0) == (now < new) and (found == 0) == (now == new)


@pytest.mark.parametrize("distance, range_m, advice", [(40.0, 100.0, 30.0), (99.0, 60.0, 20.75)])
def test_a_street_too_far_is_told_the_working_distance_nearest_the_one_given(distance, range_m, advice):
    # At a 12° tilt every distance from 0 up to 30 m works at 100 m of range and up to 20.75 m at 60 m (checked
    # one step at a time), so the one nearest a street beyond 30 m is the largest that works.
    result = aim.work_out(3.0, 12.0, 20.0, street(distance=distance), range_m)
    assert result.outside and all(lane.outside for lane in result.lanes)
    assert (result.advice_angle_deg, result.advice_distance_m) == (None, advice)
    assert 0.0 <= result.inbound.angle_deg <= 89.0


@pytest.mark.parametrize("distance, advice", [(12.0, 7.0), (0.0, 1.0)])
def test_the_advice_is_the_nearest_working_distance_not_the_smallest(distance, advice):
    # At a 20° tilt and 45° the distances that bring both lanes in are 1.0 through 7.0 m, one step at a time. A street
    # at 12 m is nearest 7.0 m (not the smallest, 1.0); one at 0 m is nearest 1.0.
    result = aim.work_out(3.0, 20.0, 45.0, street(distance=distance), 100.0)
    assert result.outside and result.advice_distance_m == advice


def test_a_lane_beyond_the_range_and_a_tilt_straight_down():
    # Looking straight down, no angle and no distance from 0 to 30 m brings both lanes in.
    result = aim.work_out(3.0, 90.0, 20.0, street(distance=99.0), 60.0)
    assert result.outside and (result.advice_angle_deg, result.advice_distance_m) == (None, None)
    assert 0.0 <= result.inbound.angle_deg <= 89.0
    assert aim.lane_stretch(3.0, 90.0, 20.0, 0.0, 100.0) is not None
    assert aim.lane_stretch(0.6, 0.0, 0.0, 0.0, 100.0) == (0.05, 100.0)  # the spot at the unit itself is skipped


@pytest.mark.parametrize("part, expected", [
    ("OPS243-A", 100.0), (" ops243-c ", 60.0), ("OPS242", 60.0), ("", 60.0), (None, 60.0)])
def test_range_for(part, expected):
    assert aim.range_for(part) == expected


def test_the_range_cuts_a_far_lane_short():
    given = street(inbound=3, outbound=3, turn=True)
    assert lane_at(aim.work_out(3.0, 12.0, 20.0, given, 60.0), 24.8).to_m == 54.55
    assert lane_at(aim.work_out(3.0, 12.0, 20.0, given, 100.0), 24.8).to_m == 90.70


# --- the fields the page is told instead of working them out -----------------------------------------------------


def test_a_lanes_stretch_is_its_length():
    result = worked("A")
    assert [lane.stretch_m for lane in result.lanes] == [14.40, 20.95]  # 22.05 - 7.65 and 34.65 - 13.70
    for name in CASES:
        each = worked(name)
        for lane in each.lanes:
            if lane.from_m is None:
                assert lane.stretch_m is None
            else:
                assert lane.stretch_m == round_half_away(lane.to_m - lane.from_m, 2)
        for kind in ("inbound", "outbound"):
            stretches = [lane.stretch_m for lane in each.lanes if lane.kind == kind and lane.stretch_m is not None]
            assert getattr(each, kind).stretch_m == (min(stretches) if stretches else None)
    assert lane_at(worked("E"), 4.4).stretch_m is None  # outside the beam
    assert lane_at(worked("B"), 14.6).stretch_m == 29.95 and lane_at(worked("B"), 18.0).stretch_m == 33.50
    assert worked("B").outbound.stretch_m == 29.95  # the shortest of its lanes'
    turn = worked("B").lanes[2]
    assert turn.kind == "turn" and turn.stretch_m is None
    without = aim.work_out(3.0, None, 20.0, street(), 100.0)
    assert [lane.stretch_m for lane in without.lanes] == [None, None]


# the six facts in street_of's order: distance, width, lanes inbound, lanes outbound, turning lane, inbound side
NOTHING = (None, None, None, None, None, None)


@pytest.mark.parametrize("given, expected", [
    (NOTHING, []),
    ((None, None, 0, 0, False, None), []),  # a count of 0 and an unticked turning lane aren't entered
    ((None, 3.4, None, None, None, None), ["lane_distance_m", "lanes"]),  # a width alone
    ((2.7, None, None, None, None, None), ["lane_width_m", "lanes"]),
    ((None, None, 1, 1, None, None), ["lane_distance_m", "lane_width_m", "inbound_side"]),
    ((None, None, 1, None, None, None), ["lane_distance_m", "lane_width_m"]),
    ((None, None, None, None, True, None), ["lane_distance_m", "lane_width_m", "lanes"]),
    ((None, None, None, None, None, "near"), ["lane_distance_m", "lane_width_m", "lanes"]),
    ((2.7, 3.4, 0, 0, False, None), ["lanes"]),  # lanes and no distance is the other way about
    ((None, 3.4, 2, 0, False, "near"), ["lane_distance_m"]),
    ((2.7, 3.4, 1, 1, False, None), ["inbound_side"]),  # lanes both ways and no side
    ((2.7, 3.4, 2, 1, True, None), ["inbound_side"]),
    ((2.7, 3.4, 1, 0, False, None), []),  # a lane one way needs no side
    ((2.7, 3.4, 1, 1, False, "far"), []),  # a whole street
])
def test_what_a_street_is_missing(given, expected):
    assert aim.street_missing(*given) == expected


def test_street_missing_agrees_with_street_of():
    distances, counts = (None, 0.0, 2.7), (None, 0, 1, 2)
    for given in itertools.product(distances, distances, counts, counts, (None, False, True), (None, "near", "far")):
        entered = any([given[0] is not None, given[1] is not None, bool(given[2]), bool(given[3]), bool(given[4]),
                       given[5] is not None])
        missing = aim.street_missing(*given)
        if aim.street_of(*given) is not None or not entered:
            assert missing == [], given
        else:
            assert missing, given
            assert all(name in ("lane_distance_m", "lane_width_m", "lanes", "inbound_side") for name in missing)


def test_the_street_missing_goes_to_the_aim_as_given():
    assert aim.work_out(3.0, 12.0, 20.0, None, 100.0).street_missing == []
    given = aim.work_out(3.0, 12.0, 20.0, None, 100.0, street_missing=("lanes",))
    assert given.street_missing == ["lanes"]


@pytest.mark.parametrize("part, expected", [
    (None, True), ("", True), ("   ", True), ("OPS242", True), ("OPS243", True),
    ("OPS243-A", False), ("OPS243-C", False), ("ops243-a", False), (" ops243-c ", False),
])
def test_range_assumed(part, expected):
    assert aim.range_assumed(part) is expected



# --- the memo: the same values are worked out once ----------------------------------------------------------------


@pytest.fixture
def scans(monkeypatch):
    """The memo emptied, and a list that gets one entry for each scan along a lane's centre line."""
    aim._worked.cache_clear()
    seen = []
    real = aim._scan

    def counting(*args):
        seen.append(args)
        return real(*args)

    monkeypatch.setattr(aim, "_scan", counting)
    yield seen
    aim._worked.cache_clear()


def test_the_same_values_are_worked_out_once(scans):
    first = aim.work_out(3.0, 12.0, 20.0, street(), 100.0)
    worked = len(scans)
    assert worked > 0
    # an equal street and a whole number for a float make the same key
    again = aim.work_out(3.0, 12.0, 20, street(), 100)
    assert len(scans) == worked
    assert again == first
    # the street's missing facts are part of the key, and are put into the answer
    given = aim.work_out(3.0, 12.0, 20.0, street(), 100.0, street_missing=("lanes",))
    assert given.street_missing == ["lanes"]
    assert aim.work_out(3.0, 12.0, 20.0, street(), 100.0).street_missing == []
    # a street that is outside the beam runs the advice search once, not again for the next caller
    outside = aim.work_out(3.0, 12.0, 20.0, street(distance=99.0), 60.0)
    worked = len(scans)
    assert aim.work_out(3.0, 12.0, 20.0, street(distance=99.0), 60.0) == outside
    assert len(scans) == worked


def test_another_range_is_worked_out_again(scans):
    aim.work_out(3.0, 12.0, 20.0, street(), 100.0)
    worked = len(scans)
    short = aim.work_out(3.0, 12.0, 20.0, street(), 60.0)
    assert len(scans) > worked
    assert short.range_m == 60.0
    worked = len(scans)
    for changed in ((3.1, 12.0, 20.0, street()), (3.0, 12.5, 20.0, street()), (3.0, 12.0, 21.0, street()),
                    (3.0, 12.0, 20.0, street(distance=3.0)), (3.0, 12.0, 20.0, street(side="far"))):
        aim.work_out(*changed, 100.0)
        assert len(scans) > worked, changed
        worked = len(scans)


def test_a_kept_result_cannot_be_changed(scans):
    first = aim.work_out(3.0, 12.0, 20.0, street(), 100.0)
    expected = first.model_dump()
    first.inbound.angle_deg = 55.0
    first.lanes[0].angle_deg = 55.0
    first.lanes.append(first.lanes[0])
    first.street_missing.append("lanes")
    first.range_m = 1.0
    again = aim.work_out(3.0, 12.0, 20.0, street(), 100.0)
    assert again.model_dump() == expected
    assert again is not first and again.lanes is not first.lanes


def test_only_the_last_32_sets_of_values_are_kept(scans):
    for angle in range(33):
        aim.work_out(3.0, 12.0, float(angle), street(), 100.0)
    worked = len(scans)
    aim.work_out(3.0, 12.0, 32.0, street(), 100.0)  # the newest is still kept
    assert len(scans) == worked
    aim.work_out(3.0, 12.0, 0.0, street(), 100.0)  # the oldest was let go
    assert len(scans) > worked
