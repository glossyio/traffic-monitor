"""GET /api/v1/radars/settings: each radar's settings in config.yml, what the radar reports, and whether they differ.

claimed_client runs in fake mode (see test_api_surveys.py): one camera and one radar, TM_RADAR_SERIAL_PORT_00, on, with
no radar settings in the file but an empty commands list. The fake radar answers speed_unit mph, speed_min 5, magnitude_min 20.
"""

import pytest

from tm_control.adapters.nodered import NodeRedError
from tm_control.core import radar_settings as rs
from tm_control.core.auth import Users
from tm_control.modules.radars import router as radars_router
from tm_control.modules.radars.reported import RadarInForce

from test_api_surveys import RADAR, VIEWER, admin, first_place  # noqa: F401  (admin is a fixture)

URL = "/api/v1/radars/settings"
NAME = RADAR[1]
BLOCK = "        TM_RADAR_SERIAL_PORT_00:\n            enabled: true\n            opt_api_commands_array: '[]'\n"


def settings(client) -> dict:
    r = client.get(URL)
    assert r.status_code == 200, r.text
    return r.json()


def radar(client, name=NAME) -> dict:
    return next(each for each in settings(client)["radars"] if each["name"] == name)


def write(client, extra: str, enabled: str = "true") -> None:
    path = client.app.state.config_path
    block = f"        {NAME}:\n            enabled: {enabled}\n"
    assert BLOCK in path.read_text()
    path.write_text(path.read_text().replace(BLOCK, block + extra))
    client.app.state.nodered.after_config_write()


def answer(client, **given) -> None:
    """What the fake radar answers from now on: the three facts as given (a key left out is absent)."""
    nodered = client.app.state.nodered
    info = {"part_number": "OPS243-A", "answered_at": "2026-12-01T00:00:00+00:00", **given}
    nodered._radar_info = {NAME: info}
    nodered._radars_answered = True


def test_it_needs_an_admin(claimed_client, login):
    assert claimed_client.get(URL).status_code == 401
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    assert claimed_client.get(URL).status_code == 403


def test_the_units_and_limits_are_the_rules(admin):
    body = settings(admin)
    assert body["units"] == [
        {"value": word, "label": unit.label, "speed_min_default": unit.speed_min_default}
        for word, unit in rs.UNITS.items()
    ]
    assert [unit["value"] for unit in body["units"]] == ["mph", "kmph", "mps", "fps", "cmps"]
    assert body["limits"] == {
        "speed_min_max": rs.SPEED_MIN_MAX,
        "magnitude_min_max": rs.MAGNITUDE_MIN_MAX,
        "magnitude_min_default": rs.MAGNITUDE_MIN_DEFAULT,
        "command_max": rs.COMMAND_MAX,
        "commands_max": rs.COMMANDS_MAX,
    }


def test_a_new_devices_radar_has_nothing_set_and_matches_what_it_reports(admin):
    body = settings(admin)
    assert body["reported"] is True
    [one] = body["radars"]
    assert one["name"] == NAME and one["enabled"] is True
    assert one["speed_unit"] == "mph"
    assert one["speed_min"] is None and one["magnitude_min"] is None
    assert one["extra_commands"] == [] and one["commands_readable"] is True
    assert one["expected"] == {"speed_unit": "mph", "speed_min": 5, "magnitude_min": 20}
    assert one["reported"]["speed_unit"] == "mph" and one["reported"]["speed_min"] == 5
    assert one["reported"]["magnitude_min"] == 20
    assert one["differs"] is False


def test_the_files_values_are_listed_and_expected(admin):
    write(admin, "            speed_unit: kmph\n            speed_min: 7\n            magnitude_min: 30\n"
                 "            opt_api_commands_array:\n                - 'OL'\n                - 'AB'\n")
    one = radar(admin)
    assert (one["speed_unit"], one["speed_min"], one["magnitude_min"]) == ("kmph", 7, 30)
    assert one["extra_commands"] == ["OL", "AB"] and one["commands_readable"] is True
    assert one["expected"] == {"speed_unit": "kmph", "speed_min": 7, "magnitude_min": 30}


def test_a_blank_number_is_expected_as_the_units_default(admin):
    write(admin, "            speed_unit: mps\n")
    one = radar(admin)
    assert one["speed_min"] is None
    assert one["expected"] == {"speed_unit": "mps", "speed_min": 2.2, "magnitude_min": 20}


def test_a_speed_the_radar_doesnt_report_as_the_file_says_differs(admin):
    write(admin, "            speed_min: 7\n")
    answer(admin, speed_unit="mph", speed_min=5, magnitude_min=20)
    assert radar(admin)["differs"] is True


@pytest.mark.parametrize("given, differs", [
    ({"speed_unit": "mph", "speed_min": 5, "magnitude_min": 20}, False),
    ({"speed_unit": "mph", "speed_min": 5.04, "magnitude_min": 20}, False),
    ({"speed_unit": "mph", "speed_min": 5.05, "magnitude_min": 20}, True),
    ({"speed_unit": "kmph", "speed_min": 5, "magnitude_min": 20}, True),
    ({"speed_unit": "mph", "speed_min": 5, "magnitude_min": 21}, True),
    ({"speed_unit": "mph"}, False),  # no number to compare
    ({"speed_unit": "kmph"}, True),
    ({"speed_min": 5}, False),
    ({"magnitude_min": 25}, True),
    ({}, None),  # nothing of the three
])
def test_what_the_answer_carries_is_compared_and_nothing_else(admin, given, differs):
    answer(admin, **given)
    assert radar(admin)["differs"] is differs


def test_an_answer_without_the_three_has_differs_null_but_is_still_reported(admin):
    answer(admin, firmware_version="1.2.1")
    one = radar(admin)
    assert one["differs"] is None and one["reported"]["firmware_version"] == "1.2.1"


def test_nodered_not_answering_leaves_reported_false_and_nulls(admin, monkeypatch):
    def unreachable(*args):
        raise NodeRedError("unreachable")

    monkeypatch.setattr(admin.app.state.nodered, "report", unreachable)
    r = admin.get(URL)
    assert r.status_code == 200
    body = r.json()
    assert body["reported"] is False
    [one] = body["radars"]
    assert one["reported"] is None and one["differs"] is None
    assert one["speed_unit"] == "mph" and one["expected"]["speed_min"] == 5


def test_a_radar_nodered_doesnt_list_has_no_answer(admin, monkeypatch):
    monkeypatch.setattr(admin.app.state.nodered, "report", lambda: {"radars": {}})
    body = settings(admin)
    assert body["reported"] is True
    assert body["radars"][0]["reported"] is None and body["radars"][0]["differs"] is None


def test_a_radar_with_no_info_has_no_answer(admin, monkeypatch):
    monkeypatch.setattr(admin.app.state.nodered, "report", lambda: {"radars": {NAME: {"enabled": True, "info": None}}})
    one = radar(admin)
    assert one["reported"] is None and one["differs"] is None


@pytest.mark.parametrize("text", ["            opt_api_commands_array: 5\n",
                                  "            opt_api_commands_array:\n                - 1\n"])
def test_an_unreadable_list_is_not_readable_and_empty(admin, text):
    write(admin, text)
    one = radar(admin)
    assert one["commands_readable"] is False and one["extra_commands"] == []


def test_a_radar_that_is_off_is_listed(admin):
    write(admin, "", enabled="false")
    one = radar(admin)
    assert one["enabled"] is False and one["reported"] is None and one["differs"] is None


def test_every_radar_that_is_a_mapping_is_listed_in_file_order(admin):
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace(
        BLOCK, "        TM_RADAR_SERIAL_PORT_02:\n            enabled: false\n" + BLOCK
        + "        TM_RADAR_SERIAL_PORT_01:\n            enabled: false\n"))
    assert [each["name"] for each in settings(admin)["radars"]] == [
        "TM_RADAR_SERIAL_PORT_02", NAME, "TM_RADAR_SERIAL_PORT_01"]


def test_an_unreadable_file_is_the_same_500_the_mounting_routes_answer(admin):
    in_use = first_place(admin)
    admin.app.state.config_path.write_text("sensors: [unclosed\n")
    r = admin.get(URL)
    assert r.status_code == 500 and r.json()["error"]["code"] == "config_error"
    assert admin.get(f"/api/v1/surveys/{in_use}/mounting").json() == r.json()


def test_differs_is_one_function_with_the_0_05_rule():
    info = RadarInForce(
        part_number=None, firmware_version=None, cosine_inbound_deg=None, cosine_outbound_deg=None,
        speed_unit="mps", sampling_rate=None, speed_min=2.25, magnitude_min=20, answered_at=None,
    )
    assert radars_router._differs(("mps", 2.2, 20), info) is True  # 2.2 and 2.25 are 0.05 apart
    assert radars_router._differs(("mps", 2.25, 20), info) is False
    assert radars_router._differs(("mps", 2.25, 20), None) is None
