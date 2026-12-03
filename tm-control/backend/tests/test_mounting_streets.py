"""The three example streets that `GET /api/v1/surveys/{survey_id}/mounting` lists beside the usual mounts."""

from tm_control.modules.location import mounting as m
from tm_control.modules.location.mounting import STREETS

from test_api_mounting import RADAR, admin, first_place, mounting, no_waiting  # noqa: F401  (fixtures)


def test_the_three_example_streets():
    assert [(s.key, s.title, s.lane_distance_m, s.lane_width_m, s.lanes_inbound, s.lanes_outbound, s.turn_lane,
             s.shared_lane) for s in STREETS] == [
        ("neighbourhood", "Neighbourhood street", 6.10, 3.05, 1, 1, False, True),
        ("business", "Business street", 6.10, 3.35, 1, 1, False, False),
        ("arterial", "Arterial", 3.66, 3.66, 2, 2, True, False),
    ]
    assert [s.note for s in STREETS] == [
        "No centre line: one shared lane, parking on both sides",
        "One lane each way, parking on both sides",
        "Two lanes each way and a turning lane, no parking",
    ]


def test_each_example_is_a_street_the_rules_accept():
    for street in STREETS:
        given = m.Mounting(
            sensor_type=RADAR[0], sensor_name=RADAR[1], road_angle_deg=30.0,
            lane_distance_m=street.lane_distance_m, lane_width_m=street.lane_width_m,
            lanes_inbound=street.lanes_inbound, lanes_outbound=street.lanes_outbound,
            turn_lane=street.turn_lane or None, inbound_side=None if street.shared_lane else "near",
        )
        kept = m.checked(given)
        assert (kept.lane_distance_m, kept.lane_width_m) == (street.lane_distance_m, street.lane_width_m)
        assert (kept.lanes_inbound, kept.lanes_outbound) == (street.lanes_inbound, street.lanes_outbound)


def test_in_feet_they_read_as_round_numbers():
    assert [(round(s.lane_distance_m / 0.3048, 1), round(s.lane_width_m / 0.3048, 1)) for s in STREETS] == [
        (20.0, 10.0), (20.0, 11.0), (12.0, 12.0)]


def test_the_state_lists_them(admin):
    assert [s["key"] for s in mounting(admin, first_place(admin))["streets"]] == [
        "neighbourhood", "business", "arterial"]


def test_no_text_calls_them_typical():
    for street in STREETS:
        assert "typical" not in f"{street.title} {street.note}".lower()
