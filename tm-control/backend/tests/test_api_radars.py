"""GET /api/v1/radars/settings: each radar's settings in config.yml, what the radar reports, and whether they differ;
and PUT /api/v1/radars/{name}/settings, which saves one radar's and waits for it to confirm them.

claimed_client runs in fake mode (see test_api_surveys.py): one camera and one radar, TM_RADAR_SERIAL_PORT_00, on, with
no radar settings in the file but an empty commands list. The fake radar answers speed_unit mph, speed_min 5,
magnitude_min 20, and RADAR_ANSWERS_AFTER seconds after the file changes, what the file then asks for. The save's wait
is the Mounting save's: no_waiting cuts it to one look, and a test that needs it moves the location router's settings.
"""

import json
import logging
import sqlite3
import time

import pytest

from tm_control.adapters.nodered import NodeRedError
from tm_control.core import radar_settings as rs
from tm_control.core.auth import Users
from tm_control.modules.location import config as location_config
from tm_control.modules.radars import router as radars_router
from tm_control.modules.radars.reported import RadarInForce

from test_api_mounting import iso, radar_time  # noqa: F401  (radar_time is a fixture)
from test_api_surveys import (  # noqa: F401  (admin and no_waiting are fixtures)
    ORIGIN,
    RADAR,
    VIEWER,
    admin,
    backups,
    file_data,
    first_place,
    no_waiting,
    surveys_router,
)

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
    info = {"part_number": "OPS243-A", "answered_at": "2026-12-01T00:00:00+00:00", **given}
    client.app.state.nodered.set_radar_answer(NAME, info)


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


# PUT /api/v1/radars/{name}/settings

AS_LOADED = {"speed_unit": "mph", "speed_min": None, "magnitude_min": None, "extra_commands": []}  # the seeded file's
SECRET = "placeholder-password"  # in a made-up command that looks like one


def put(client, name=NAME, **given):
    return client.put(f"/api/v1/radars/{name}/settings", json={**AS_LOADED, **given}, headers=ORIGIN)


def saved(client, **given) -> dict:
    r = put(client, **given)
    assert r.status_code == 200, r.text
    return r.json()


def audit_rows(client, like="radar.%"):
    with sqlite3.connect(client.app.state.state.path) as con:
        return con.execute("SELECT action, detail FROM audit WHERE action LIKE ? ORDER BY id", (like,)).fetchall()


def untouched(client):
    """Everything a save could change: the file's bytes, its backups, and the audit log."""
    return client.app.state.config_path.read_bytes(), backups(client), audit_rows(client, "%")


def in_file(client) -> dict:
    return file_data(client)["sensors"]["radars"][NAME]


def never(seconds):
    raise AssertionError("the save waited")


@pytest.fixture
def no_sleep(monkeypatch):
    """A wait that would sleep fails the test, however long the wait is allowed to be."""
    monkeypatch.setattr(surveys_router, "RADAR_TIMEOUT", 60.0)
    monkeypatch.setattr(surveys_router, "sleep", never)


def test_a_save_needs_an_admin(claimed_client, login):
    before = untouched(claimed_client)
    assert put(claimed_client, speed_unit="kmph").status_code == 401
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    assert put(claimed_client, speed_unit="kmph").status_code == 403
    assert untouched(claimed_client)[:2] == before[:2]


def test_a_save_writes_the_file_audits_it_and_waits_for_the_radar(admin, radar_time):
    path = admin.app.state.config_path
    before = path.read_text()
    answer = saved(admin, speed_unit="kmph", extra_commands=["R<60"])
    assert answer["saved"] is True and answer["confirmed"] is True
    assert len(radar_time) == 3  # the fake radar answers RADAR_ANSWERS_AFTER seconds on
    assert path.read_text() == before.replace(BLOCK, (
        "        TM_RADAR_SERIAL_PORT_00:\n            enabled: true\n            speed_unit: kmph\n"
        '            opt_api_commands_array:\n                - "R<60"\n'))
    assert len(backups(admin)) == 1
    assert audit_rows(admin) == [("radar.settings", f"{NAME}: speed_unit, extra_commands; commands=1")]
    one = answer["radar"]
    assert one["speed_unit"] == "kmph" and one["speed_min"] is None and one["extra_commands"] == ["R<60"]
    assert one["expected"] == {"speed_unit": "kmph", "speed_min": 8, "magnitude_min": 20}
    assert one["reported"]["speed_unit"] == "kmph" and one["reported"]["speed_min"] == 8 and one["differs"] is False
    assert one == radar(admin)  # the radar as GET gives it


def test_a_new_unit_keeps_the_typed_slowest_speed_and_waits_for_it_in_that_unit(admin, radar_time, monkeypatch):
    write(admin, "            speed_min: 7\n            opt_api_commands_array: '[]'\n")
    nodered = admin.app.state.nodered
    real = nodered.report

    def the_units_default_for_two_polls():
        """The round that was running when the save landed answers the new unit with its own default speed."""
        found = real()
        info = found["radars"][NAME]["info"]
        if info is not None and info["speed_unit"] == "kmph" and len(radar_time) < 5:
            found["radars"][NAME]["info"] = {**info, "speed_min": 8.0}
        return found

    monkeypatch.setattr(nodered, "report", the_units_default_for_two_polls)
    answer = saved(admin, speed_unit="kmph", speed_min=7)
    assert answer["saved"] is True and answer["confirmed"] is True
    assert len(radar_time) == 5  # 8 isn't the 7 asked for, so it waited on
    assert (in_file(admin)["speed_unit"], in_file(admin)["speed_min"]) == ("kmph", 7)
    assert answer["radar"]["expected"] == {"speed_unit": "kmph", "speed_min": 7, "magnitude_min": 20}
    assert answer["radar"]["reported"]["speed_min"] == 7 and answer["radar"]["differs"] is False
    assert audit_rows(admin) == [("radar.settings", f"{NAME}: speed_unit; commands=0")]


def wait_of_a_third_of_a_second(client, monkeypatch) -> list:
    """A wait of 0.3 s, polled as fast as it can be: the first poll moves the fake radar's clock four seconds on, so it
    answers what the file holds from the second look. Returns the polls' sleeps."""
    sleeps = []
    monkeypatch.setattr(client.app.state.nodered, "_clock", lambda: time.time() + (4 if sleeps else 0))
    monkeypatch.setattr(surveys_router, "RADAR_TIMEOUT", 0.3)
    monkeypatch.setattr(surveys_router, "sleep", lambda seconds: (sleeps.append(seconds), time.sleep(0.01)))
    return sleeps


def answers(client, monkeypatch, change) -> None:
    """Node-RED's status with the radar's info as change(info) leaves it."""
    nodered = client.app.state.nodered
    real = nodered.report

    def changed():
        found = real()
        found["radars"][NAME]["info"] = change(found["radars"][NAME]["info"])
        return found

    monkeypatch.setattr(nodered, "report", changed)


def test_an_answer_after_the_save_with_the_unit_from_before_never_confirms(admin, monkeypatch):
    sleeps = wait_of_a_third_of_a_second(admin, monkeypatch)
    answers(admin, monkeypatch, lambda info: {**info, "speed_unit": "mph", "answered_at": iso(time.time() + 1)})
    answer = saved(admin, speed_unit="kmph")
    assert answer["saved"] is True and answer["confirmed"] is False and len(sleeps) > 3
    assert answer["radar"]["reported"]["speed_unit"] == "mph" and answer["radar"]["differs"] is True
    assert in_file(admin)["speed_unit"] == "kmph"  # the save stands


def test_an_answer_without_the_three_confirms_by_answering(admin, monkeypatch):
    """A radar whose firmware doesn't report them, as the Mounting save's wait takes a radar that reports no angles."""
    sleeps = wait_of_a_third_of_a_second(admin, monkeypatch)
    three = ("speed_unit", "speed_min", "magnitude_min")
    answers(admin, monkeypatch, lambda info: {key: value for key, value in info.items() if key not in three})
    answer = saved(admin, speed_unit="kmph")
    assert answer["confirmed"] is True and len(sleeps) == 1  # the first look had the answer from before the save
    assert answer["radar"]["differs"] is None and answer["radar"]["reported"]["part_number"] == "OPS243-A"


def test_an_answer_from_before_the_save_never_confirms(admin, monkeypatch):
    sleeps = wait_of_a_third_of_a_second(admin, monkeypatch)
    answers(admin, monkeypatch, lambda info: {**info, "answered_at": "2026-12-01T00:00:00.000Z"})
    answer = saved(admin, speed_unit="kmph")
    assert answer["confirmed"] is False and len(sleeps) > 3
    assert answer["radar"]["differs"] is False  # it reports the settings, but not since the save


@pytest.mark.parametrize("extra", [
    "            opt_api_commands_array: '[]'\n",
    "            speed_unit: kmph\n            speed_min: 7.5\n            magnitude_min: 30\n"
    "            opt_api_commands_array:\n                - OL\n                - 'R<60'\n",
], ids=["seeded", "filled"])
def test_a_form_as_loaded_saves_nothing_and_waits_for_nothing(admin, no_sleep, extra):
    write(admin, extra)
    one = radar(admin)
    before = untouched(admin)
    answer = saved(admin, speed_unit=one["speed_unit"], speed_min=one["speed_min"],
                   magnitude_min=one["magnitude_min"], extra_commands=one["extra_commands"])
    assert answer["saved"] is False and answer["confirmed"] is None
    assert untouched(admin) == before  # no write, no backup, no audit row
    assert answer["radar"] == one


def test_a_radar_that_is_off_is_saved_without_a_wait(admin, no_sleep):
    write(admin, "            opt_api_commands_array: '[]'\n", enabled="false")
    answer = saved(admin, speed_unit="kmph", magnitude_min=30)
    assert answer["saved"] is True and answer["confirmed"] is None
    assert (in_file(admin)["speed_unit"], in_file(admin)["magnitude_min"]) == ("kmph", 30)
    assert answer["radar"]["enabled"] is False and answer["radar"]["reported"] is None
    assert audit_rows(admin) == [("radar.settings", f"{NAME}: speed_unit, magnitude_min; commands=0")]


@pytest.fixture(params=["", "late", "silent"], ids=["as-a-unit", "late", "silent"])
def fake_radar(request, monkeypatch):
    """Fake mode's radar as a unit answers, or in its late or silent mode (TM_CONTROL_FAKE_RADAR), with the Mounting
    save's wait cut to 0.3 s polled every 0.05 s, through the location router, whose settings this wait reads. Put it
    before `admin` in a test's arguments: the app reads the setting when it is made. Returns the mode and the sleeps."""
    monkeypatch.setenv("TM_CONTROL_FAKE_RADAR", request.param)
    monkeypatch.setattr(surveys_router, "RADAR_TIMEOUT", 0.3)
    monkeypatch.setattr(surveys_router, "POLL_INTERVAL", 0.05)
    sleeps = []
    monkeypatch.setattr(surveys_router, "sleep", lambda seconds: (sleeps.append(seconds), time.sleep(seconds)))
    return request.param, sleeps


def test_a_late_or_silent_radar_leaves_the_save_unconfirmed(fake_radar, admin, monkeypatch):
    mode, sleeps = fake_radar
    # the first poll moves the fake radar's clock four seconds on, past RADAR_ANSWERS_AFTER
    monkeypatch.setattr(admin.app.state.nodered, "_clock", lambda: time.time() + (4 if sleeps else 0))
    started = time.monotonic()
    answer = saved(admin, speed_unit="kmph")
    assert answer["saved"] is True and in_file(admin)["speed_unit"] == "kmph"  # the save stands
    reported = answer["radar"]["reported"]
    if mode == "":  # the same wait confirms a radar that answers
        assert answer["confirmed"] is True and sleeps == [0.05]
        assert reported["speed_unit"] == "kmph" and answer["radar"]["differs"] is False
        return
    assert answer["confirmed"] is False
    # the location router's 0.3 s and 0.05 s, not a copy of its 20 s and 1 s
    assert time.monotonic() - started >= 0.3 and 1 < len(sleeps) < 20 and set(sleeps) == {0.05}
    if mode == "late":  # still what it answered at the start
        assert reported["speed_unit"] == "mph" and answer["radar"]["differs"] is True
    else:
        assert reported is None and answer["radar"]["differs"] is None


def test_an_unreachable_nodered_ends_the_wait_at_once_and_the_save_stands(admin, no_sleep, monkeypatch):
    calls = []

    def unreachable():
        calls.append(1)
        raise NodeRedError("unreachable")

    monkeypatch.setattr(admin.app.state.nodered, "report", unreachable)
    r = put(admin, speed_unit="kmph")
    assert r.status_code == 200, r.text
    answer = r.json()
    assert answer["saved"] is True and answer["confirmed"] is False
    assert len(calls) == 1  # the wait's one look; the answer uses it
    assert answer["radar"]["reported"] is None and answer["radar"]["differs"] is None
    assert answer["radar"]["speed_unit"] == "kmph" and in_file(admin)["speed_unit"] == "kmph"
    assert audit_rows(admin) == [("radar.settings", f"{NAME}: speed_unit; commands=0")]


def test_nodered_down_without_a_wait_leaves_reported_null(admin, monkeypatch):
    def unreachable():
        raise NodeRedError("unreachable")

    monkeypatch.setattr(admin.app.state.nodered, "report", unreachable)
    answer = saved(admin)  # as loaded
    assert answer["saved"] is False and answer["radar"]["reported"] is None and answer["radar"]["differs"] is None


@pytest.mark.parametrize("name", ["TM_RADAR_SERIAL_PORT_03", "picam_h265", "TM_RADAR_SERIAL_PORT_01"])
def test_a_radar_the_file_doesnt_have_is_404_before_a_value_is_checked(admin, name):
    """Nor one that isn't a mapping (PORT_01)."""
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace(BLOCK, BLOCK + "        TM_RADAR_SERIAL_PORT_01: off\n"))
    before = untouched(admin)
    for given in ({}, {"speed_unit": "furlongs", "extra_commands": ["^/+20"]}):
        r = put(admin, name=name, **given)
        assert r.status_code == 404, r.text
        error = r.json()["error"]
        assert error["code"] == "unknown_radar" and name not in error["message"]
    assert untouched(admin) == before


def test_a_radar_whose_key_isnt_text_is_404_not_an_error(admin):
    """GET lists it by its text, but the writer finds a radar by its text key only."""
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace(BLOCK, BLOCK + "        5:\n            enabled: false\n"))
    assert "5" in [each["name"] for each in settings(admin)["radars"]]
    before = untouched(admin)
    r = put(admin, name="5", speed_unit="kmph")
    assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_radar"
    assert untouched(admin) == before


REFUSED = {  # one command for each reason, in REASONS order
    "empty": "   ",
    "characters": "Qé",
    "too_long": "Q" * (rs.COMMAND_MAX + 1),
    "cosine": "^/+20",
    "speed_min": "R>5",
    "magnitude_min": "M>30",
    "speed_unit": "UK",
}


def test_every_problem_is_listed_and_nothing_sent_is_in_the_answer(admin):
    assert tuple(REFUSED) == rs.REASONS
    fine = [f"K{i:02d}" for i in range(rs.COMMANDS_MAX + 1 - len(REFUSED))]
    commands = []
    for bad in REFUSED.values():  # each refused one after a fine one
        commands += [fine.pop(), bad]
    commands += fine
    assert len(commands) == rs.COMMANDS_MAX + 1
    before = untouched(admin)
    r = put(admin, speed_unit="furlongs", speed_min=10000.1, magnitude_min=20.5, extra_commands=commands)
    assert r.status_code == 422, r.text
    error = r.json()["error"]
    assert error["code"] == "validation" and error["message"] == "Some values can't be saved."
    assert error["detail"] == {"errors": [
        {"field": "speed_unit", "index": None, "reason": "not_a_unit"},
        {"field": "speed_min", "index": None, "reason": "speed_min_range"},
        {"field": "magnitude_min", "index": None, "reason": "magnitude_min_range"},
        {"field": "extra_commands", "index": None, "reason": "too_many"},
        *({"field": "extra_commands", "index": 2 * i + 1, "reason": reason} for i, reason in enumerate(REFUSED)),
    ]}
    assert {each["reason"] for each in error["detail"]["errors"]} <= set(rs.SAVE_REASONS)
    for sent in ["furlongs", "10000.1", "20.5", "Q\\u00e9", *(each.strip() for each in commands if each.strip())]:
        assert sent not in r.text
    assert untouched(admin) == before


@pytest.mark.parametrize("given, reason", [
    ({"speed_min": -0.1}, "speed_min_range"),
    ({"speed_min": 10000.06}, "speed_min_range"),  # 10000.1 once rounded
    ({"magnitude_min": rs.MAGNITUDE_MIN_MAX + 1}, "magnitude_min_range"),
    ({"magnitude_min": -1}, "magnitude_min_range"),
    ({"speed_unit": "km-per-hr"}, "not_a_unit"),
    ({"speed_unit": "MPH"}, "not_a_unit"),
])
def test_one_value_out_of_its_rule(admin, given, reason):
    before = untouched(admin)
    r = put(admin, **given)
    assert r.status_code == 422 and [each["reason"] for each in r.json()["error"]["detail"]["errors"]] == [reason]
    assert untouched(admin) == before


@pytest.mark.parametrize("given", [
    {"speed_min": 10000, "magnitude_min": rs.MAGNITUDE_MIN_MAX},
    {"speed_min": 0, "magnitude_min": 0},
    {"speed_min": 7.25, "magnitude_min": 30.0},
    {"extra_commands": [f"K{i:02d}" for i in range(rs.COMMANDS_MAX)]},
])
def test_a_value_at_its_limit_is_saved(admin, given):
    assert saved(admin, **given)["saved"] is True


def test_the_numbers_are_saved_as_the_rules_read_them(admin):
    answer = saved(admin, speed_min=7.25, magnitude_min=30.0)
    assert (in_file(admin)["speed_min"], in_file(admin)["magnitude_min"]) == (7.3, 30)
    assert (answer["radar"]["speed_min"], answer["radar"]["magnitude_min"]) == (7.3, 30)


@pytest.mark.parametrize("given", [
    {"speed_min": True},
    {"magnitude_min": False},
    {"speed_min": "5"},
    {"speed_unit": 5},
    {"speed_unit": None},
    {"extra_commands": "OL"},
    {"extra_commands": ["OL", 5]},
    {"extra_commands": None},
])
def test_a_value_of_the_wrong_json_type_is_the_frameworks_422(admin, given):
    before = untouched(admin)
    r = put(admin, **given)
    assert r.status_code == 422, r.text
    error = r.json()["error"]
    assert error["code"] == "validation" and error["message"] == "The request is not valid."
    assert error["detail"] and all(set(each) == {"loc", "msg", "type"} for each in error["detail"])
    assert untouched(admin) == before


def test_every_key_must_be_sent(admin):
    for key in AS_LOADED:
        body = {k: v for k, v in AS_LOADED.items() if k != key}
        r = admin.put(f"/api/v1/radars/{NAME}/settings", json=body, headers=ORIGIN)
        assert r.status_code == 422 and r.json()["error"]["message"] == "The request is not valid."


def test_a_command_sent_with_spaces_around_it_is_stored_trimmed(admin):
    answer = saved(admin, extra_commands=["  OL  ", "\tR<60\r\n"])
    assert in_file(admin)["opt_api_commands_array"] == ["OL", "R<60"]
    assert answer["radar"]["extra_commands"] == ["OL", "R<60"]
    assert '"OL"' in admin.app.state.config_path.read_text()


def test_a_file_edited_during_the_save_is_409_and_nothing_is_written(admin, no_sleep, monkeypatch):
    path = admin.app.state.config_path
    real_save = location_config.NodeRedConfig.save

    def edited_first(self):
        path.write_text(path.read_text() + "\n# edited by hand\n")
        return real_save(self)

    monkeypatch.setattr(location_config.NodeRedConfig, "save", edited_first)
    r = put(admin, speed_unit="kmph")
    assert r.status_code == 409 and r.json()["error"]["code"] == "config_changed"
    text = path.read_text()
    assert "speed_unit" not in text and text.endswith("# edited by hand\n")
    assert backups(admin) == [] and audit_rows(admin) == []


def test_a_command_that_looks_like_a_secret_is_only_in_the_saved_list(admin, radar_time, caplog):
    caplog.set_level(logging.DEBUG)
    commands = ["OL", f"$P={SECRET}"]
    answer = saved(admin, extra_commands=commands)
    assert answer["saved"] is True and answer["confirmed"] is True  # every step ran, the wait too
    assert answer["radar"]["extra_commands"] == commands
    assert SECRET not in json.dumps({**answer, "radar": {**answer["radar"], "extra_commands": []}})
    assert caplog.records
    for record in caplog.records:
        assert SECRET not in record.getMessage()
    assert SECRET not in caplog.text
    assert all(SECRET not in (detail or "") for _, detail in audit_rows(admin, "%"))
    assert audit_rows(admin) == [("radar.settings", f"{NAME}: extra_commands; commands=2")]
    assert SECRET in in_file(admin)["opt_api_commands_array"][1]  # where it is kept


@pytest.mark.parametrize("commands", [
    [f"$P={SECRET}\u0001"],  # characters
    [f"^/+{SECRET}"],  # cosine
    [f"$P={SECRET}" + "x" * rs.COMMAND_MAX],  # too long
    [f"$P={SECRET}"] * (rs.COMMANDS_MAX + 1),  # too many
    [f"$P={SECRET}", 5],  # the framework's 422
], ids=["characters", "cosine", "too_long", "too_many", "wrong_type"])
def test_a_refused_command_that_looks_like_a_secret_is_nowhere(admin, caplog, commands):
    caplog.set_level(logging.DEBUG)
    before = untouched(admin)
    r = put(admin, extra_commands=commands)
    assert r.status_code == 422 and SECRET not in r.text
    for record in caplog.records:
        assert SECRET not in record.getMessage()
    assert SECRET not in caplog.text
    assert untouched(admin) == before


# The version: a short hash of a radar's four keys as the file holds them, which a save may send back


def version(client, name=NAME) -> str:
    return radar(client, name)["version"]


def test_the_version_is_fixed_length_hex_and_holds_no_command(admin):
    write(admin, f"            opt_api_commands_array:\n                - '$P={SECRET}'\n")
    one = radar(admin)
    assert len(one["version"]) == 16 and all(ch in "0123456789abcdef" for ch in one["version"])
    assert SECRET not in one["version"]


@pytest.mark.parametrize("extra", [
    "            speed_unit: kmph\n            opt_api_commands_array: '[]'\n",
    "            speed_min: 7\n            opt_api_commands_array: '[]'\n",
    "            magnitude_min: 30\n            opt_api_commands_array: '[]'\n",
    "            opt_api_commands_array:\n                - OL\n",
    "            opt_api_commands_array: []\n",  # a list, not the text '[]'
    "            speed_unit:\n            opt_api_commands_array: '[]'\n",  # blank isn't missing
    "            speed_unit: mph\n            opt_api_commands_array: '[]'\n",  # reads as missing, but isn't
], ids=["unit", "speed", "magnitude", "commands", "list", "blank_unit", "mph"])
def test_the_version_changes_when_one_of_the_four_keys_does(admin, extra):
    before = version(admin)
    write(admin, extra)
    assert version(admin) != before


@pytest.mark.parametrize("extra", [
    "            opt_api_commands_array: '[]'\n            cosine_inbound_deg: 12\n",
    "            opt_api_commands_array: '[]'\n            road_angle_deg: 30\n",
], ids=["cosine", "aim"])
def test_the_version_stays_when_another_key_changes(admin, extra):
    before = version(admin)
    write(admin, extra)
    assert version(admin) == before
    write_enabled = admin.app.state.config_path.read_text().replace(
        f"        {NAME}:\n            enabled: true\n", f"        {NAME}:\n            enabled: false\n")
    admin.app.state.config_path.write_text(write_enabled)
    assert version(admin) == before


def test_a_save_with_the_version_from_get_saves(admin, radar_time):
    answer = saved(admin, speed_unit="kmph", version=version(admin))
    assert answer["saved"] is True and in_file(admin)["speed_unit"] == "kmph"


def test_the_answers_version_is_a_fresh_gets(admin, radar_time):
    before = version(admin)
    answer = saved(admin, speed_unit="kmph", speed_min=7.25, magnitude_min=30,
                   extra_commands=["OL", "R<60"], version=before)
    assert answer["radar"]["version"] != before
    assert answer["radar"]["version"] == version(admin)


def test_a_save_with_a_stale_version_is_409_and_changes_nothing(admin, no_sleep):
    stale = version(admin)
    write(admin, "            speed_unit: mps\n            opt_api_commands_array: '[]'\n")
    before = untouched(admin)
    r = put(admin, speed_unit="kmph", version=stale)
    assert r.status_code == 409 and r.json()["error"]["code"] == "config_changed"
    assert untouched(admin) == before  # the file byte for byte, no backup, no audit row
    assert audit_rows(admin, "%") == before[2]


def test_a_stale_version_is_409_before_the_values_are_checked(admin, no_sleep):
    stale = version(admin)
    write(admin, "            speed_unit: mps\n            opt_api_commands_array: '[]'\n")
    before = untouched(admin)
    r = put(admin, speed_unit="furlongs", version=stale)
    assert r.status_code == 409 and r.json()["error"]["code"] == "config_changed"
    assert untouched(admin) == before


def test_an_unknown_radar_is_404_before_the_version_is_checked(admin):
    r = put(admin, name="TM_RADAR_SERIAL_PORT_03", version="0" * 16)
    assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_radar"


def test_a_save_without_a_version_saves_over_a_hand_edit(admin, radar_time):
    write(admin, "            speed_unit: mps\n            opt_api_commands_array: '[]'\n")
    answer = saved(admin, speed_unit="kmph")
    assert answer["saved"] is True and in_file(admin)["speed_unit"] == "kmph"


@pytest.mark.parametrize("extra", [
    "            speed_unit: {1: a, b: c}\n            opt_api_commands_array: '[]'\n",  # keys JSON can't sort
    "            opt_api_commands_array: &own\n                - *own\n",  # a list that holds itself
], ids=["mixed_keys", "itself"])
def test_a_strange_hand_entry_still_has_a_version(admin, extra):
    before = version(admin)
    write(admin, extra)
    after = version(admin)
    assert after != before and len(after) == 16 and after == version(admin)
