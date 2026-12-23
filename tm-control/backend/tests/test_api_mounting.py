"""The Mounting form's API: GET and PUT /api/v1/surveys/{survey_id}/mounting.

claimed_client runs in fake mode (see test_api_surveys.py): a camera and its radar, facing 0 from the top-level block,
and fake.FakeNodeRed, whose open rows count as having recorded traffic once they are RECORDS_AFTER seconds old. The
`recorded` and `not_recorded` fixtures set that to 0 and to never.
"""

import logging
import math
import time
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from ruamel.yaml import YAML

from tm_control.adapters.nodered import NodeRedError
from tm_control.core.auth import Users
from tm_control.fake import FakeNodeRed
from tm_control.modules.location import aim
from tm_control.modules.location import config as location_config
from tm_control.modules.location import reconcile
from tm_control.modules.location import setup_marks
from tm_control.modules.location.aim import UNKNOWN_RANGE_M
from tm_control.modules.location.mounting import AIM_FIELDS, Mounting, cosines
from tm_control.modules.location.places import Places
from tm_control.modules.location.setup_marks import ZoneNotes
from tm_control.modules.pictures.takes import Takes

from test_api_surveys import (  # noqa: F401  (no_waiting and admin are fixtures)
    CAMERA,
    NO_AIM,
    ORIGIN,
    RADAR,
    VIEWER,
    admin,
    audit_rows,
    backups,
    create,
    deploy,
    file_data,
    first_place,
    note_due,
    no_waiting,
    rows,
    surveys_router,
)

FIVE = ("heading_deg", "pitch_deg", "height_m", "view_distance_m", "mount")
POLE = {"heading_deg": 0, "pitch_deg": 15.0, "height_m": 3.66, "measured": "pitch", "mount": "pole"}
POLE_DISTANCE = 13.66  # 3.66 m / tan(15 degrees)
AIR = ("airquality_monitors", "sensorname01")  # in the fixture, but not enabled
STREET = {"lane_distance_m": 2.7, "lane_width_m": 3.4, "lanes_inbound": 1, "lanes_outbound": 1, "inbound_side": "near"}
# test_aim's case A: 3 m up, tilted 12 degrees, 20 degrees into a street with a lane each way
CASE_A = {"heading_deg": 0, "height_m": 3.0, "pitch_deg": 12.0, "measured": "pitch", "road_angle_deg": 20.0, **STREET}
OLD_PAGE = ("sensor_type", "sensor_name", *FIVE, "measured", "same_as_camera")  # what the page sends before PR 4


@pytest.fixture
def recorded(monkeypatch):
    monkeypatch.setattr(FakeNodeRed, "RECORDS_AFTER", 0)


@pytest.fixture
def not_recorded(monkeypatch):
    monkeypatch.setattr(FakeNodeRed, "RECORDS_AFTER", math.inf)


def url(survey_id):
    return f"/api/v1/surveys/{survey_id}/mounting"


def item(sensor, **values):
    return {"sensor_type": sensor[0], "sensor_name": sensor[1], **values}


def mounting(client, survey_id) -> dict:
    r = client.get(url(survey_id))
    assert r.status_code == 200, r.text
    return r.json()


def put(client, survey_id, sensors, moved=None, dry_run=False):
    return client.put(
        url(survey_id), json={"sensors": sensors, "moved": moved, "dry_run": dry_run}, headers=ORIGIN
    )


def saved(client, survey_id, sensors, moved=None) -> dict:
    r = put(client, survey_id, sensors, moved)
    assert r.status_code == 200, r.text
    assert r.json()["saved"] is True
    return r.json()


def of(sensors: list[dict], sensor) -> dict:
    return next(s for s in sensors if (s["sensor_type"], s["sensor_name"]) == sensor)


def open_row(client, survey_id, sensor) -> dict:
    found = [
        row for row in rows(client, survey_id)
        if (row["sensor_type"], row["sensor_name"]) == sensor and row["ended"] is None
    ]
    assert len(found) == 1
    return found[0]


def block(client, sensor) -> dict:
    return file_data(client)["sensors"][sensor[0]][sensor[1]].get("deployment") or {}


def store(client, survey_id) -> dict:
    return {(m.sensor_type, m.sensor_name): m for m in Places(client.app.state.state).mountings(survey_id)}


def corrections(client):
    con = client.app.state.state.connect()
    try:
        found = con.execute(
            "SELECT survey_id, deployment_id, field, old_value, new_value, reason FROM survey_corrections"
        ).fetchall()
    finally:
        con.close()
    return [tuple(row) for row in found]


def snapshot(client, survey_id):
    """Everything a save could change: the file's bytes and backups, the store, Node-RED's rows, the audit log."""
    return (
        client.app.state.config_path.read_bytes(),
        backups(client),
        store(client, survey_id),
        rows(client, survey_id),
        audit_rows(client),
        corrections(client),
    )


def five(row: dict) -> list:
    return [row[key] for key in FIVE]


def keys(client) -> tuple:
    """The radar's two cosine keys in config.yml, None where there is none."""
    radar = file_data(client)["sensors"]["radars"][RADAR[1]]
    return (radar.get("cosine_inbound_deg"), radar.get("cosine_outbound_deg"))


def set_keys(client, inbound, outbound) -> None:
    """A hand edit of the radar's two keys."""
    path = client.app.state.config_path
    yaml = YAML()
    data = yaml.load(path.read_text())
    data["sensors"]["radars"][RADAR[1]].update(cosine_inbound_deg=inbound, cosine_outbound_deg=outbound)
    with path.open("w") as out:
        yaml.dump(data, out)


def correction(sensors: list[dict]) -> dict:
    return of(sensors, RADAR)["correction"]


def pair(found: dict) -> tuple:
    return (found["cosine_inbound_deg"], found["cosine_outbound_deg"])


def iso(when: float) -> str:
    return datetime.fromtimestamp(when, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@pytest.fixture
def radar_time(admin, monkeypatch):
    """The save waits for the radar's answer for up to a minute, and each of its sleeps moves the fake radar's clock a
    second on, so the fake answers after three (RADAR_ANSWERS_AFTER). Returns the sleeps."""
    ahead = []
    monkeypatch.setattr(admin.app.state.nodered, "_clock", lambda: time.time() + len(ahead))
    monkeypatch.setattr(surveys_router, "RADAR_TIMEOUT", 60.0)

    def sleep(seconds):
        assert len(ahead) < 30, "the save kept waiting"
        ahead.append(seconds)

    monkeypatch.setattr(surveys_router, "sleep", sleep)
    return ahead


def reports(client, monkeypatch, change):
    """Node-RED's status as `change(radar's info, report number)` leaves the radar's info."""
    nodered = client.app.state.nodered
    real = nodered.report
    count = []

    def changed():
        found = real()
        count.append(1)
        entry = found["radars"][RADAR[1]]
        entry["info"] = change(entry["info"], len(count))
        return found

    monkeypatch.setattr(nodered, "report", changed)
    return count


def without_angles(info, _):
    return None if info is None else {k: v for k, v in info.items() if not k.startswith("cosine_")}


def fill_camera(client, survey_id) -> dict:
    """A first fill of the camera's mounting (no change counts, so nothing is asked)."""
    return saved(client, survey_id, [item(CAMERA, **POLE)])


# Reading


def test_mounting_needs_an_admin(claimed_client, login):
    in_use = Places(claimed_client.app.state.state).in_use()
    survey_id = in_use.id if in_use else "00000000-si"
    assert claimed_client.get(url(survey_id)).status_code == 401
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    assert claimed_client.get(url(survey_id)).status_code == 403
    assert put(claimed_client, survey_id, [item(CAMERA, **POLE)]).status_code == 403


def test_mounting_of_a_place_not_in_use_is_refused(admin):
    first_place(admin)
    planned = create(admin)
    for r in (admin.get(url(planned["id"])), put(admin, planned["id"], [item(CAMERA, **POLE)], dry_run=True)):
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_in_use"
    for r in (admin.get(url("00000000-si")), put(admin, "00000000-si", [])):
        assert r.status_code == 404
    assert admin.get(url("not-an-id")).status_code == 404


def test_a_new_units_mounting_is_empty(admin):
    in_use = first_place(admin)
    state = mounting(admin, in_use)
    assert state["nodered"] is True
    assert [(m["key"], m["height_m"], m["pitch_deg"]) for m in state["mounts"]] == [
        ("tripod", 2.13, 15.0), ("pole", 3.66, 15.0), ("window", 4.88, 15.0),
    ]
    camera, radar = state["sensors"]  # the enabled ones: the camera, then its radar
    for found, sensor in ((camera, CAMERA), (radar, RADAR)):
        assert (found["sensor_type"], found["sensor_name"]) == sensor
        assert five(found) == [0, None, None, None, None]  # the top-level heading, copied down
        assert found["measured"] is None
        assert found["deployment_id"] == open_row(admin, in_use, sensor)["id"]
        assert found["recorded"] is False  # opened just now
    assert camera["camera"] is None and camera["same_as_camera"] is False
    assert radar["camera"] == "picam_h265" and radar["same_as_camera"] is True


def test_mounting_lists_cameras_with_their_radars_then_the_rest(admin):
    in_use = first_place(admin)
    path = admin.app.state.config_path
    text = path.read_text()
    text = text.replace(
        "    radars:\n",
        "        second:\n            enabled: true\n            camera_radar: TM_RADAR_SERIAL_PORT_01\n\n"
        "    radars:\n        TM_RADAR_SERIAL_PORT_02:\n            enabled: true\n"
        "        TM_RADAR_SERIAL_PORT_01:\n            enabled: true\n",
    ).replace("sensorname01:\n            enabled: false", "sensorname01:\n            enabled: true")
    path.write_text(text)
    names = [(s["sensor_name"], s["camera"]) for s in mounting(admin, in_use)["sensors"]]
    assert names == [
        ("picam_h265", None), ("TM_RADAR_SERIAL_PORT_00", "picam_h265"),
        ("second", None), ("TM_RADAR_SERIAL_PORT_01", "second"),
        ("TM_RADAR_SERIAL_PORT_02", None), ("sensorname01", None),
    ]


def test_a_camera_names_the_radar_that_serves_it(admin):
    in_use = first_place(admin)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace(
        "    radars:\n",
        "        second:\n            enabled: true\n            camera_radar: TM_RADAR_SERIAL_PORT_00\n\n"
        "        third:\n            enabled: true\n            camera_radar: TM_RADAR_SERIAL_PORT_01\n\n"
        "    radars:\n        TM_RADAR_SERIAL_PORT_01:\n            enabled: false\n",
    ))
    sensors = mounting(admin, in_use)["sensors"]
    assert [(s["sensor_name"], s["radar"]) for s in sensors] == [
        ("picam_h265", "TM_RADAR_SERIAL_PORT_00"), ("TM_RADAR_SERIAL_PORT_00", None),
        ("second", "TM_RADAR_SERIAL_PORT_00"),  # a second camera on the same radar has it too
        ("third", None),  # its radar is off, so nothing gives it a tick
    ]


def test_a_camera_with_no_radar_has_none(admin):
    in_use = first_place(admin)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace("            camera_radar: TM_RADAR_SERIAL_PORT_00\n", ""))
    assert of(mounting(admin, in_use)["sensors"], CAMERA)["radar"] is None


def test_mounting_reads_a_hand_edit(admin):
    in_use = first_place(admin)
    path = admin.app.state.config_path
    camera = "            camera_radar: TM_RADAR_SERIAL_PORT_00\n"
    radar = "            enabled: true\n            opt_api_commands_array"
    path.write_text(
        path.read_text()
        .replace(camera, camera + "            deployment:\n                heading_deg: 90\n"
                 "                pitch_deg: 15\n                height_m: 3.66\n"
                 "                view_distance_m: 13.66\n                mount: pole\n")
        .replace(radar, "            enabled: true\n            deployment:\n                height_m: 4\n"
                 "                view_distance_m: 20\n            opt_api_commands_array")
    )
    camera_found, radar_found = mounting(admin, in_use)["sensors"]
    assert five(camera_found) == [90, 15.0, 3.66, 13.66, "pole"]
    assert camera_found["measured"] == "pitch"  # the store has no say: the file has a tilt
    assert five(radar_found) == [0, None, 4.0, 20.0, None]
    assert radar_found["measured"] == "distance"  # no tilt, a distance
    assert radar_found["same_as_camera"] is False
    # the hand edit started new deployments, which the answer names
    assert camera_found["deployment_id"] == open_row(admin, in_use, CAMERA)["id"]


def test_a_hand_typed_mount_can_be_sent_back(admin, recorded):
    """A mount key typed into config.yml that isn't one of the usual three passes as it is; any other is refused."""
    in_use = first_place(admin)
    path = admin.app.state.config_path
    camera = "            camera_radar: TM_RADAR_SERIAL_PORT_00\n"
    path.write_text(path.read_text().replace(
        camera, camera + "            deployment:\n                heading_deg: 0\n                mount: roof_rack\n"))
    found = of(mounting(admin, in_use)["sensors"], CAMERA)
    assert found["mount"] == "roof_rack"
    keys = ("sensor_type", "sensor_name", *FIVE, "measured", "same_as_camera")
    sent = [{key: s[key] for key in keys} for s in mounting(admin, in_use)["sensors"]]
    before = snapshot(admin, in_use)
    r = put(admin, in_use, sent, dry_run=True)
    assert r.status_code == 200, r.text
    assert r.json()["changes"] == [] and of(r.json()["sensors"], CAMERA)["mount"] == "roof_rack"
    assert snapshot(admin, in_use) == before
    r = put(admin, in_use, [item(CAMERA, heading_deg=0, mount="van_roof")], dry_run=True)
    assert r.status_code == 422 and r.json()["error"]["detail"]["field"] == "mount"
    saved(admin, in_use, [item(CAMERA, heading_deg=0, mount=None)])
    assert "mount" not in block(admin, CAMERA)
    r = put(admin, in_use, [item(CAMERA, heading_deg=0, mount="roof_rack")], dry_run=True)
    assert r.status_code == 422  # the file no longer holds it


def test_a_radar_can_send_back_the_hand_typed_mount_of_its_camera(admin, recorded):
    """same_as_camera gives the radar the camera's hand-typed key; unticking the box sends those values as the radar's
    own, which must pass as they did, though the file holds no key for the radar yet."""
    in_use = first_place(admin)
    path = admin.app.state.config_path
    camera = "            camera_radar: TM_RADAR_SERIAL_PORT_00\n"
    path.write_text(path.read_text().replace(
        camera, camera + "            deployment:\n                heading_deg: 0\n                mount: roof_rack\n"))
    r = put(admin, in_use, [item(RADAR, same_as_camera=True)], dry_run=True)
    assert r.status_code == 200, r.text
    assert of(r.json()["sensors"], RADAR)["mount"] == "roof_rack"
    r = put(admin, in_use, [item(RADAR, heading_deg=0, mount="roof_rack")], dry_run=True)
    assert r.status_code == 200, r.text
    assert of(r.json()["sensors"], RADAR)["mount"] == "roof_rack"
    r = put(admin, in_use, [item(RADAR, heading_deg=0, mount="van_roof")], dry_run=True)
    assert r.status_code == 422 and r.json()["error"]["detail"]["field"] == "mount"


def test_mounting_without_nodered_still_lists(admin, monkeypatch):
    in_use = first_place(admin)

    def unreachable(*args):
        raise NodeRedError("unreachable")

    monkeypatch.setattr(admin.app.state.nodered, "deployments", unreachable)
    monkeypatch.setattr(admin.app.state.nodered, "recorded", unreachable)
    state = mounting(admin, in_use)
    assert state["nodered"] is False
    assert [(s["sensor_name"], s["deployment_id"], s["recorded"]) for s in state["sensors"]] == [
        ("picam_h265", None, None), ("TM_RADAR_SERIAL_PORT_00", None, None),
    ]


# Dry run


def test_a_dry_run_writes_nothing(admin, recorded):
    in_use = first_place(admin)
    before = snapshot(admin, in_use)
    r = put(admin, in_use, [item(CAMERA, **POLE)], dry_run=True)
    assert r.status_code == 200, r.text
    answer = r.json()
    assert answer["saved"] is False and answer["reloaded"] is None
    assert five(of(answer["sensors"], CAMERA)) == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]
    assert {(c["field"], c["counts"]) for c in answer["changes"]} == {
        ("pitch_deg", False), ("height_m", False), ("mount", False),
    }
    assert answer["ask"] is False and answer["new_deployments"] == []
    assert snapshot(admin, in_use) == before
    # a change that counts is answered too, and still nothing is written
    fill_camera(admin, in_use)
    before = snapshot(admin, in_use)
    r = put(admin, in_use, [item(CAMERA, **{**POLE, "heading_deg": 90})], dry_run=True)
    assert r.status_code == 200, r.text
    assert r.json()["ask"] is True and r.json()["suggested"] == "moved"
    assert snapshot(admin, in_use) == before
    # and one with the radar's aim
    r = put(admin, in_use, [item(RADAR, **CASE_A)], dry_run=True)
    assert r.status_code == 200, r.text
    assert r.json()["radar_answered"] is None and of(r.json()["sensors"], RADAR)["aim"] is not None
    assert snapshot(admin, in_use) == before


def test_a_dry_run_works_out_the_distance(admin):
    in_use = first_place(admin)
    sent = {**POLE, "view_distance_m": 999.0}  # the greyed one: whatever was sent for it is worked out
    r = put(admin, in_use, [item(CAMERA, **sent)], dry_run=True)
    assert r.status_code == 200, r.text
    assert of(r.json()["sensors"], CAMERA)["view_distance_m"] == POLE_DISTANCE
    by_distance = {"height_m": 3.66, "view_distance_m": 13.72, "measured": "distance"}
    r = put(admin, in_use, [item(CAMERA, **by_distance)], dry_run=True)
    assert r.status_code == 200, r.text
    found = of(r.json()["sensors"], CAMERA)
    assert (found["pitch_deg"], found["view_distance_m"], found["measured"]) == (14.9, 13.72, "distance")


@pytest.mark.parametrize("sensor, values, field", [
    (CAMERA, {"pitch_deg": 91.0, "measured": "pitch"}, "pitch_deg"),
    (CAMERA, {"pitch_deg": "40", "measured": "pitch"}, "pitch_deg"),
    (CAMERA, {"heading_deg": True}, "heading_deg"),
    (CAMERA, {"heading_deg": 360}, "heading_deg"),
    (CAMERA, {"height_m": 100.5}, "height_m"),
    (CAMERA, {"view_distance_m": 1200.0, "measured": "distance"}, "view_distance_m"),
    (CAMERA, {"mount": "ladder"}, "mount"),
    (CAMERA, {"pitch_deg": 15.0}, "pitch_deg"),  # a tilt with no measured one
    (CAMERA, {"measured": "tilt"}, "measured"),
    (CAMERA, {"same_as_camera": "yes"}, "same_as_camera"),
    # the radar's: the angle, a length, a count, the side, a tick, a typed angle; and a radar's fact on a camera
    (RADAR, {"road_angle_deg": 90.0}, "road_angle_deg"),
    (RADAR, {"lane_width_m": 12.0}, "lane_width_m"),
    (RADAR, {"lanes_inbound": 4}, "lanes_inbound"),
    (RADAR, {"inbound_side": "middle"}, "inbound_side"),
    (RADAR, {"turn_lane": "yes"}, "turn_lane"),
    (RADAR, {"cosine_typed": True, "cosine_inbound_deg": 95.0}, "cosine_inbound_deg"),
    (RADAR, {"same_as_camera": True, "road_angle_deg": 90.0}, "road_angle_deg"),
    (CAMERA, {"road_angle_deg": 20.0}, "road_angle_deg"),
    (CAMERA, {"turn_lane": True}, "turn_lane"),
    (CAMERA, {"cosine_typed": True}, "cosine_typed"),
])
def test_a_dry_run_names_the_field_it_refuses(admin, sensor, values, field):
    in_use = first_place(admin)
    before = snapshot(admin, in_use)
    for dry_run in (True, False):
        r = put(admin, in_use, [item(sensor, **values)], dry_run=dry_run)
        assert r.status_code == 422, r.text
        error = r.json()["error"]
        assert error["code"] == "validation"
        assert error["detail"] == {"field": field, "index": 0}
        assert str(values[field]) not in error["message"]  # no value in the answer
    assert snapshot(admin, in_use) == before


def test_a_refused_body_names_its_field(admin):
    in_use = first_place(admin)
    for body, field in (({"sensors": "x"}, "sensors"), ({"sensors": [], "moved": "maybe"}, "moved"), ({}, "sensors")):
        r = admin.put(url(in_use), json=body, headers=ORIGIN)
        assert r.status_code == 422, r.text
        assert r.json()["error"]["code"] == "validation"
        assert r.json()["error"]["detail"] == {"field": field}
    r = admin.put(url(in_use), json={"sensors": [item(CAMERA)] * 33}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["error"]["detail"] == {"field": "sensors"}


# First fill


def test_a_first_fill_corrects_the_open_row(admin, recorded):
    in_use = first_place(admin)
    before = {row["id"] for row in rows(admin, in_use)}
    answer = fill_camera(admin, in_use)
    assert answer["ask"] is False and answer["suggested"] is None and answer["new_deployments"] == []
    assert answer["reloaded"] is None
    assert {row["id"] for row in rows(admin, in_use)} == before  # corrected in place, no new deployment
    row = open_row(admin, in_use, CAMERA)
    assert five(row) == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]
    assert of(answer["sensors"], CAMERA)["deployment_id"] == row["id"]
    found = block(admin, CAMERA)
    assert [found.get(key) for key in FIVE] == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]
    kept = store(admin, in_use)[CAMERA]
    assert [getattr(kept, key) for key in FIVE] == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]
    assert kept.measured == "pitch"
    assert ("survey.mounting", in_use) in audit_rows(admin)
    assert corrections(admin) == []  # the heading didn't change
    detail = next(detail for action, detail in audit_rows(admin) if action == "survey.correct_mounting")
    assert detail.startswith(f"{in_use} {row['id']} ")
    assert "pitch_deg none>15.0" in detail and "height_m none>3.66" in detail and "mount none>pole" in detail
    # GET reads it back, measured included
    camera = of(mounting(admin, in_use)["sensors"], CAMERA)
    assert five(camera) == [0, 15.0, 3.66, POLE_DISTANCE, "pole"] and camera["measured"] == "pitch"


# The question


def test_a_change_with_traffic_needs_the_answer(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    before = snapshot(admin, in_use)
    r = put(admin, in_use, [item(CAMERA, **{**POLE, "height_m": 4.0})])
    assert r.status_code == 409 and r.json()["error"]["code"] == "answer_needed"
    assert snapshot(admin, in_use) == before
    r = put(admin, in_use, [item(CAMERA, **{**POLE, "height_m": 4.0})], dry_run=True)
    assert r.json()["ask"] is True and r.json()["suggested"] == "moved"  # 0.34 m


def test_an_unknown_recorded_asks(admin, not_recorded, monkeypatch):
    in_use = first_place(admin)
    fill_camera(admin, in_use)

    def unreachable(*args):
        raise NodeRedError("unreachable")

    monkeypatch.setattr(admin.app.state.nodered, "recorded", unreachable)
    sent = [item(CAMERA, **{**POLE, "height_m": 3.7})]
    r = put(admin, in_use, sent, dry_run=True)
    assert r.status_code == 200, r.text
    assert r.json()["ask"] is True and r.json()["suggested"] == "measured"
    assert of(r.json()["sensors"], CAMERA)["recorded"] is None
    r = put(admin, in_use, sent)
    assert r.status_code == 409 and r.json()["error"]["code"] == "answer_needed"


def test_a_change_without_traffic_is_corrected_in_place(admin, not_recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    before = {row["id"] for row in rows(admin, in_use)}
    answer = saved(admin, in_use, [item(CAMERA, **{**POLE, "heading_deg": 180, "height_m": 5.0})])
    assert answer["ask"] is False and answer["new_deployments"] == []
    assert {row["id"] for row in rows(admin, in_use)} == before
    assert five(open_row(admin, in_use, CAMERA))[:3] == [180, 15.0, 5.0]
    assert block(admin, CAMERA)["heading_deg"] == 180
    assert corrections(admin) == [(in_use, open_row(admin, in_use, CAMERA)["id"], "heading_deg", "0", "180", None)]


def test_a_correction_leaves_the_rows_road_angle(admin, not_recorded, monkeypatch):
    """A save that doesn't name the angle into the road keeps the file's: a radar's row and file hold 20 by a hand
    edit, and a "measured it better" save of its height keeps 20 in both."""
    in_use = first_place(admin)
    radar = open_row(admin, in_use, RADAR)
    next(row for row in admin.app.state.nodered.rows if row["id"] == radar["id"])["road_angle_deg"] = 20.0
    path = admin.app.state.config_path
    yaml = YAML()
    data = yaml.load(path.read_text())
    data["sensors"]["radars"][RADAR[1]].setdefault("deployment", {})["road_angle_deg"] = 20
    with path.open("w") as out:
        yaml.dump(data, out)
    assert block(admin, RADAR)["road_angle_deg"] == 20
    assert open_row(admin, in_use, RADAR)["road_angle_deg"] == 20.0  # the row's own, as GET lists it
    nodered = admin.app.state.nodered
    real = nodered.correct_mounting
    sent = []

    def watching(deployment_id, values):
        sent.append((deployment_id, values["road_angle_deg"]))
        real(deployment_id, values)

    monkeypatch.setattr(nodered, "correct_mounting", watching)
    saved(admin, in_use, [item(RADAR, heading_deg=0, height_m=2.13, pitch_deg=15.0, measured="pitch")])
    assert sent == [(radar["id"], 20.0)]  # the file's angle, which is the row's
    after = open_row(admin, in_use, RADAR)
    assert after["id"] == radar["id"] and after["height_m"] == 2.13 and after["road_angle_deg"] == 20.0
    found = block(admin, RADAR)
    assert found["height_m"] == 2.13 and found["road_angle_deg"] == 20


def test_a_row_put_back_keeps_its_road_angle(admin, not_recorded, monkeypatch):
    """A save that fails after a row was corrected sends the row back with the five it had and the angle it holds. The
    row holds 20 and the file none, so the correction sends the file's none, and the put-back the row's 20."""
    in_use = first_place(admin)
    radar = open_row(admin, in_use, RADAR)
    next(row for row in admin.app.state.nodered.rows if row["id"] == radar["id"])["road_angle_deg"] = 20.0
    nodered = admin.app.state.nodered
    real = nodered.correct_mounting
    sent = []

    def second_fails(deployment_id, values):
        sent.append((deployment_id, values["road_angle_deg"]))
        if len(sent) == 2:
            raise NodeRedError("database_error", 500)
        real(deployment_id, values)

    monkeypatch.setattr(nodered, "correct_mounting", second_fails)
    radar_values = {"heading_deg": 0, "height_m": 2.13, "pitch_deg": 15.0, "measured": "pitch"}
    r = put(admin, in_use, [item(CAMERA, **POLE), item(RADAR, **radar_values)])
    monkeypatch.undo()
    assert r.status_code == 502
    assert [angle for deployment_id, angle in sent if deployment_id == radar["id"]] == [None, 20.0]
    assert open_row(admin, in_use, RADAR)["road_angle_deg"] == 20.0


def test_moved_starts_a_new_deployment(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    old_camera, old_radar = open_row(admin, in_use, CAMERA), open_row(admin, in_use, RADAR)
    changed = {**POLE, "heading_deg": 90, "height_m": 4.88}
    answer = saved(admin, in_use, [item(CAMERA, **changed)], moved=True)
    assert answer["new_deployments"] == [{"sensor_type": "cameras", "sensor_name": "picam_h265"}]
    assert answer["reloaded"] is True
    closed = next(row for row in rows(admin, in_use) if row["id"] == old_camera["id"])
    assert closed["ended"] is not None and five(closed) == five(old_camera)  # closed with its old values
    new = open_row(admin, in_use, CAMERA)
    assert new["id"] != old_camera["id"] and new["started"] >= closed["started"]
    assert five(new) == [90, 15.0, 4.88, 18.21, "pole"]
    assert of(answer["sensors"], CAMERA)["deployment_id"] == new["id"]
    assert of(answer["sensors"], CAMERA)["recorded"] is False  # started by this save, so nothing yet
    assert open_row(admin, in_use, RADAR)["id"] == old_radar["id"]  # the radar had no change
    assert corrections(admin) == []  # nothing was corrected in place
    assert [action for action, _ in audit_rows(admin)].count("survey.correct_mounting") == 1  # the fill's


def test_measured_corrects_in_place_and_records_it(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    row = open_row(admin, in_use, CAMERA)
    changed = {**POLE, "heading_deg": 10, "height_m": 3.7}
    r = put(admin, in_use, [item(CAMERA, **changed)], dry_run=True)
    assert r.json()["ask"] is True and r.json()["suggested"] == "measured"
    answer = saved(admin, in_use, [item(CAMERA, **changed)], moved=False)
    assert answer["new_deployments"] == []
    after = open_row(admin, in_use, CAMERA)
    assert after["id"] == row["id"]
    assert five(after) == [10, 15.0, 3.7, 13.81, "pole"]
    assert (in_use, row["id"], "heading_deg", "0", "10", None) in corrections(admin)
    details = [detail for action, detail in audit_rows(admin) if action == "survey.correct_mounting"]
    assert details[-1] == f"{in_use} {row['id']} height_m 3.66>3.7 view_distance_m 13.66>13.81"
    assert audit_rows(admin).count(("survey.mounting", in_use)) == 2


def test_moved_corrects_the_sensors_whose_change_does_not_count(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    camera, radar = open_row(admin, in_use, CAMERA), open_row(admin, in_use, RADAR)
    sent = [
        item(CAMERA, **{**POLE, "heading_deg": 90}),
        item(RADAR, heading_deg=0, height_m=2.13, pitch_deg=15.0, measured="pitch", mount="tripod"),
    ]
    answer = saved(admin, in_use, sent, moved=True)
    assert answer["new_deployments"] == [{"sensor_type": "cameras", "sensor_name": "picam_h265"}]
    assert open_row(admin, in_use, CAMERA)["id"] != camera["id"]
    radar_after = open_row(admin, in_use, RADAR)
    assert radar_after["id"] == radar["id"]  # a first fill: corrected in place
    assert five(radar_after) == [0, 15.0, 2.13, 7.95, "tripod"]


# Which sensors


def test_same_as_camera_copies_the_cameras_values(admin, not_recorded):
    in_use = first_place(admin)
    answer = saved(admin, in_use, [item(CAMERA, **POLE), item(RADAR, same_as_camera=True, height_m=1.0)])
    radar = of(answer["sensors"], RADAR)
    assert five(radar) == [0, 15.0, 3.66, POLE_DISTANCE, "pole"] and radar["measured"] == "pitch"
    assert radar["same_as_camera"] is True
    assert of(mounting(admin, in_use)["sensors"], RADAR)["same_as_camera"] is True
    # the radar alone takes the camera's values as they are now
    saved(admin, in_use, [item(RADAR, height_m=1.0)])
    assert of(mounting(admin, in_use)["sensors"], RADAR)["same_as_camera"] is False
    saved(admin, in_use, [item(RADAR, same_as_camera=True)])
    radar = of(mounting(admin, in_use)["sensors"], RADAR)
    assert five(radar) == [0, 15.0, 3.66, POLE_DISTANCE, "pole"] and radar["measured"] == "pitch"
    assert [block(admin, RADAR).get(key) for key in FIVE] == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]


def test_same_as_camera_needs_a_camera(admin):
    in_use = first_place(admin)
    r = put(admin, in_use, [item(CAMERA, same_as_camera=True)], dry_run=True)
    assert r.status_code == 422 and r.json()["error"]["detail"] == {"field": "same_as_camera", "index": 0}
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace("            camera_radar: TM_RADAR_SERIAL_PORT_00\n", ""))
    assert of(mounting(admin, in_use)["sensors"], RADAR)["camera"] is None
    r = put(admin, in_use, [item(CAMERA, **POLE), item(RADAR, same_as_camera=True)], dry_run=True)
    assert r.status_code == 422 and r.json()["error"]["detail"] == {"field": "same_as_camera", "index": 1}


def test_a_sensor_left_out_keeps_its_values(admin, not_recorded):
    in_use = first_place(admin)
    radar_values = {"heading_deg": 0, "height_m": 2.13, "pitch_deg": 15.0, "measured": "pitch", "mount": "tripod"}
    saved(admin, in_use, [item(CAMERA, **POLE), item(RADAR, **radar_values)])
    answer = saved(admin, in_use, [item(CAMERA, **{**POLE, "height_m": 4.0})])
    assert five(of(answer["sensors"], RADAR)) == [0, 15.0, 2.13, 7.95, "tripod"]
    assert [block(admin, RADAR).get(key) for key in FIVE] == [0, 15.0, 2.13, 7.95, "tripod"]
    assert store(admin, in_use)[RADAR].measured == "pitch"


def forget(client, survey_id, sensor) -> None:
    """Remove a sensor's store row, as a place the upgrade import put in use has it."""
    con = client.app.state.state.connect()
    try:
        con.execute(
            "DELETE FROM survey_sensors WHERE survey_id = ? AND sensor_type = ? AND sensor_name = ?",
            (survey_id, *sensor),
        )
        con.commit()
    finally:
        con.close()


def test_a_sensor_left_out_is_not_written(admin, not_recorded):
    in_use = first_place(admin)
    forget(admin, in_use, RADAR)
    assert RADAR not in store(admin, in_use) and block(admin, RADAR) == {}
    radar_row = open_row(admin, in_use, RADAR)
    answer = saved(admin, in_use, [item(CAMERA, **POLE)])
    assert five(of(answer["sensors"], RADAR)) == [0, None, None, None, None]  # still read from the top level
    assert block(admin, RADAR) == {}
    assert RADAR not in store(admin, in_use)
    assert open_row(admin, in_use, RADAR) == radar_row
    assert five(open_row(admin, in_use, CAMERA)) == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]


def test_a_save_that_changes_no_sensor_it_names_writes_nothing(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    forget(admin, in_use, RADAR)
    before = snapshot(admin, in_use)
    answer = saved(admin, in_use, [item(CAMERA, **POLE)])
    assert answer["changes"] == []
    assert snapshot(admin, in_use) == before


def test_a_sensor_left_out_keeps_the_store_row_it_has(admin, not_recorded):
    in_use = first_place(admin)
    path = admin.app.state.config_path
    marker = "            opt_api_commands_array"
    assert marker in path.read_text()
    path.write_text(
        path.read_text().replace(marker, "            deployment:\n                heading_deg: 90\n" + marker, 1)
    )
    assert of(mounting(admin, in_use)["sensors"], RADAR)["heading_deg"] == 90  # a hand edit, which the store never saw
    assert store(admin, in_use)[RADAR].heading_deg == 0
    saved(admin, in_use, [item(CAMERA, **POLE)])
    assert store(admin, in_use)[RADAR].heading_deg == 0
    assert block(admin, RADAR) == {"heading_deg": 90}


def test_a_named_sensor_with_no_store_row_gets_one(admin, not_recorded):
    """What the form's Save does for a radar it sends unticked and unchanged."""
    in_use = first_place(admin)
    forget(admin, in_use, RADAR)
    radar_row = open_row(admin, in_use, RADAR)
    saved(admin, in_use, [item(CAMERA, **POLE), item(RADAR, heading_deg=0)])
    assert block(admin, RADAR).get("heading_deg") == 0
    assert store(admin, in_use)[RADAR].heading_deg == 0
    assert open_row(admin, in_use, RADAR)["id"] == radar_row["id"]


POLE_PREVIOUS = {"pitch_deg": 15.0, "height_m": 3.66, "view_distance_m": POLE_DISTANCE, "measured": "pitch",
                 "mount": "pole", **NO_AIM}


def returned(client) -> str:
    """The first place with the camera's pole values saved, a deploy to a second place, and one back: the camera's
    values wait to be confirmed."""
    first = first_place(client)
    fill_camera(client, first)
    deploy(client, create(client)["id"])
    deploy(client, first)
    assert of(mounting(client, first)["sensors"], CAMERA)["previous"] == POLE_PREVIOUS
    return first


def as_given(found: dict) -> dict:
    """A sensor as GET gave it, sent back: the five and measured."""
    return {key: found[key] for key in ("sensor_type", "sensor_name", *FIVE, "measured")}


def test_saving_the_previous_values_records_them_and_asks_nothing(admin, recorded):
    in_use = returned(admin)
    row = open_row(admin, in_use, CAMERA)
    previous = of(mounting(admin, in_use)["sensors"], CAMERA)["previous"]
    sent = item(CAMERA, heading_deg=0, **{k: v for k, v in previous.items() if k != "view_distance_m"})
    check = put(admin, in_use, [sent], dry_run=True).json()
    assert check["ask"] is False and of(check["sensors"], CAMERA)["previous"] == POLE_PREVIOUS  # nothing written yet
    answer = saved(admin, in_use, [sent])
    assert answer["ask"] is False
    assert of(answer["sensors"], CAMERA)["previous"] is None
    after = open_row(admin, in_use, CAMERA)
    assert after["id"] == row["id"] and five(after) == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]
    assert [block(admin, CAMERA).get(key) for key in FIVE] == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]
    found = of(mounting(admin, in_use)["sensors"], CAMERA)
    assert five(found) == [0, 15.0, 3.66, POLE_DISTANCE, "pole"] and found["measured"] == "pitch"
    assert found["previous"] is None


def test_a_sensor_sent_empty_keeps_its_previous_values(admin, recorded):
    in_use = returned(admin)
    before = snapshot(admin, in_use)
    answer = saved(admin, in_use, [as_given(found) for found in mounting(admin, in_use)["sensors"]])
    assert answer["changes"] == []
    assert snapshot(admin, in_use) == before
    assert of(answer["sensors"], CAMERA)["previous"] == POLE_PREVIOUS
    assert of(mounting(admin, in_use)["sensors"], CAMERA)["previous"] == POLE_PREVIOUS


def test_saving_other_values_drops_the_previous_ones(admin, recorded):
    in_use = returned(admin)
    tripod = {"heading_deg": 0, "pitch_deg": 15.0, "height_m": 2.13, "measured": "pitch", "mount": "tripod"}
    answer = saved(admin, in_use, [item(CAMERA, **tripod)])
    assert answer["ask"] is False  # empty values filled in
    found = of(mounting(admin, in_use)["sensors"], CAMERA)
    assert five(found) == [0, 15.0, 2.13, 7.95, "tripod"] and found["previous"] is None
    assert store(admin, in_use)[CAMERA].height_m == 2.13


def test_correct_heading_keeps_the_previous_values(admin, recorded):
    in_use = returned(admin)
    row = open_row(admin, in_use, CAMERA)
    r = admin.post(
        f"/api/v1/surveys/{in_use}/deployments/{row['id']}/heading", json={"heading_deg": 90}, headers=ORIGIN
    )
    assert r.status_code == 200, r.text
    found = of(mounting(admin, in_use)["sensors"], CAMERA)
    assert five(found) == [90, None, None, None, None] and found["previous"] == POLE_PREVIOUS
    assert store(admin, in_use)[CAMERA].height_m == 3.66
    assert [block(admin, CAMERA).get(key) for key in FIVE] == [90, None, None, None, None]


def test_a_previous_worked_out_pair_is_not_typed(admin, recorded):
    """A radar whose last save at the place wrote a pair worked out from an angle into the road, nothing typed, comes
    back with that pair in `previous` and `cosine_typed` false, so the page doesn't offer it as typed."""
    in_use = first_place(admin)
    saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    written = keys(admin)
    assert written == (20.0, 20.0) and store(admin, in_use)[RADAR].cosine_typed is False
    deploy(admin, create(admin)["id"])
    deploy(admin, in_use)
    previous = of(mounting(admin, in_use)["sensors"], RADAR)["previous"]
    assert previous is not None
    assert previous["cosine_typed"] is False and previous["road_angle_deg"] == 20.0
    assert pair(previous) == written


def test_a_sensor_that_is_not_enabled_is_refused(admin):
    in_use = first_place(admin)
    for sent, index in (
        ([item(AIR, heading_deg=90)], 0),
        ([item(("cameras", "nowhere"), heading_deg=90)], 0),
        ([item(("gauges", "picam_h265"), heading_deg=90)], 0),
        ([item(CAMERA, heading_deg=90), item(CAMERA, heading_deg=10)], 1),  # named twice
    ):
        r = put(admin, in_use, sent, dry_run=True)
        assert r.status_code == 422, r.text
        assert r.json()["error"]["code"] == "validation"
        assert r.json()["error"]["detail"] == {"field": "sensor_name", "index": index}


def test_an_air_quality_monitor_has_a_heading_only(admin):
    in_use = first_place(admin)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace("sensorname01:\n            enabled: false",
                                             "sensorname01:\n            enabled: true"))
    r = put(admin, in_use, [item(AIR, heading_deg=90, height_m=2.0)], dry_run=True)
    assert r.status_code == 422 and r.json()["error"]["detail"] == {"field": "height_m", "index": 0}
    answer = saved(admin, in_use, [item(AIR, heading_deg=90)], moved=False)  # Node-RED can't say if it recorded
    assert five(of(answer["sensors"], AIR)) == [90, None, None, None, None]
    assert block(admin, AIR)["heading_deg"] == 90


# Failure


def test_a_save_without_nodered_changes_nothing(admin, monkeypatch):
    in_use = first_place(admin)
    before = snapshot(admin, in_use)

    def unreachable(*args):
        raise NodeRedError("unreachable")

    monkeypatch.setattr(admin.app.state.nodered, "deployments", unreachable)
    r = put(admin, in_use, [item(CAMERA, **POLE)])
    assert r.status_code == 502 and r.json()["error"]["code"] == "nodered_error"
    monkeypatch.undo()
    assert snapshot(admin, in_use) == before


def test_a_failed_correction_puts_the_corrected_rows_back(admin, not_recorded, monkeypatch):
    in_use = first_place(admin)
    before = snapshot(admin, in_use)
    nodered = admin.app.state.nodered
    real = nodered.correct_mounting
    sent = []

    def second_fails(deployment_id, values):
        sent.append(deployment_id)
        if len(sent) == 2:
            raise NodeRedError("database_error", 500)
        real(deployment_id, values)

    monkeypatch.setattr(nodered, "correct_mounting", second_fails)
    radar_values = {"heading_deg": 0, "height_m": 2.13, "pitch_deg": 15.0, "measured": "pitch"}
    r = put(admin, in_use, [item(CAMERA, **POLE), item(RADAR, **radar_values)])
    monkeypatch.undo()
    assert r.status_code == 502
    assert sent[2:] == sent[:2]  # both put back: the camera's, and the radar's, whose call failed
    assert snapshot(admin, in_use) == before


def test_a_correction_that_fails_after_node_red_applied_it_is_put_back(admin, not_recorded, monkeypatch, caplog):
    """A timeout can come after Node-RED changed the row, so the row whose call failed is put back too."""
    in_use = first_place(admin)
    before = snapshot(admin, in_use)
    radar = open_row(admin, in_use, RADAR)
    nodered = admin.app.state.nodered
    real = nodered.correct_mounting
    sent = []

    def applied_then_timed_out(deployment_id, values):
        sent.append(deployment_id)
        real(deployment_id, values)
        if deployment_id == radar["id"] and len(sent) == 2:
            raise NodeRedError("unreachable")

    monkeypatch.setattr(nodered, "correct_mounting", applied_then_timed_out)
    radar_values = {"heading_deg": 0, "height_m": 2.13, "pitch_deg": 15.0, "measured": "pitch"}
    with caplog.at_level(logging.WARNING):
        r = put(admin, in_use, [item(CAMERA, **POLE), item(RADAR, **radar_values)])
    monkeypatch.undo()
    assert r.status_code == 502
    assert radar["id"] in sent[2:]  # its own put-back
    assert five(open_row(admin, in_use, RADAR)) == five(radar)
    assert snapshot(admin, in_use) == before  # the rows, the file, the store, and the audit log as they were


def test_a_refused_file_puts_the_rows_back(admin, not_recorded, monkeypatch, caplog):
    in_use = first_place(admin)
    row = open_row(admin, in_use, CAMERA)
    radar = open_row(admin, in_use, RADAR)
    real_save = location_config.NodeRedConfig.save

    def edited_first(self):
        path = admin.app.state.config_path
        path.write_text(path.read_text() + "\n# edited by hand\n")
        return real_save(self)

    monkeypatch.setattr(location_config.NodeRedConfig, "save", edited_first)
    r = put(admin, in_use, [item(CAMERA, **POLE), item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    monkeypatch.undo()
    radar_after = open_row(admin, in_use, RADAR)
    assert radar_after["road_angle_deg"] is None and five(radar_after) == five(radar)
    assert keys(admin) == (None, None) and "road_angle_deg" not in block(admin, RADAR)
    assert store(admin, in_use)[RADAR].road_angle_deg is None
    assert r.status_code == 409 and r.json()["error"]["code"] == "config_changed"
    # The hand edit makes Node-RED read the file again while the row is corrected, so it may start a deployment, as
    # the fake's does here; either way the row holds its old values again, and the new one the file's.
    after = next(found for found in rows(admin, in_use) if found["id"] == row["id"])
    assert five(after) == five(row)
    assert five(open_row(admin, in_use, CAMERA)) == five(row)
    assert "deployment" not in file_data(admin)["sensors"]["cameras"]["picam_h265"]
    assert store(admin, in_use)[CAMERA].height_m is None
    assert ("survey.mounting", in_use) not in audit_rows(admin)


def test_a_failed_put_back_is_logged_by_class(admin, not_recorded, monkeypatch, caplog):
    in_use = first_place(admin)
    row = open_row(admin, in_use, CAMERA)
    nodered = admin.app.state.nodered
    real = nodered.correct_mounting
    real_save = location_config.NodeRedConfig.save
    sent = []

    def first_works(deployment_id, values):
        sent.append(deployment_id)
        if len(sent) > 1:
            raise NodeRedError("unreachable")
        real(deployment_id, values)

    def edited_first(self):
        path = admin.app.state.config_path
        path.write_text(path.read_text() + "\n# edited by hand\n")
        return real_save(self)

    monkeypatch.setattr(nodered, "correct_mounting", first_works)
    monkeypatch.setattr(location_config.NodeRedConfig, "save", edited_first)
    with caplog.at_level(logging.WARNING):
        r = put(admin, in_use, [item(CAMERA, **POLE)])
    monkeypatch.undo()
    assert r.status_code == 409
    assert sent == [row["id"], row["id"]]
    assert "NodeRedError" in caplog.text and row["id"] not in caplog.text and "3.66" not in caplog.text


def reset_as_tmsetup_leaves_it(client, deployed: str, survey_id: str) -> None:
    """The file as tmsetup.sh -f leaves it: no survey id, a blank top-level heading, no sensor's deployment block.
    `deployed` is the file as it was after the first Deploy here, before any mounting."""
    assert f"survey_id: {survey_id}\n" in deployed and "heading_deg: 0\n" in deployed
    client.app.state.config_path.write_text(
        deployed.replace(f"survey_id: {survey_id}\n", "survey_id:\n").replace("heading_deg: 0\n", "heading_deg:\n")
    )


def test_a_save_into_a_reset_file_brings_the_place_back_first(admin, recorded):
    """A save sent before anything else ran the reconcile after tmsetup.sh -f must not read the reset file as what
    is mounted: the reconcile puts the id and the five back first, and then nothing differs."""
    in_use = first_place(admin)
    deployed = admin.app.state.config_path.read_text()
    fill_camera(admin, in_use)
    rows_before, store_before, audit_before = rows(admin, in_use), store(admin, in_use), audit_rows(admin)
    reset_as_tmsetup_leaves_it(admin, deployed, in_use)
    answer = saved(admin, in_use, [])
    assert answer["changes"] == []
    assert rows(admin, in_use) == rows_before
    assert store(admin, in_use) == store_before
    assert audit_rows(admin) == audit_before
    assert file_data(admin)["deployment"]["survey_id"] == in_use
    found = block(admin, CAMERA)
    assert [found.get(key) for key in FIVE] == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]


def test_a_reset_gets_back_the_pair_the_save_wrote(admin, not_recorded):
    """The reset restores the pair the save worked out for the radar's own range (an OPS243-A's 100 m), never a pair
    worked out again: with three lanes each way, 60 m would give the far lanes another angle."""
    in_use = first_place(admin)
    deployed = admin.app.state.config_path.read_text()
    street = {**CASE_A, "lanes_inbound": 3, "lanes_outbound": 3, "turn_lane": True}
    answer = saved(admin, in_use, [item(RADAR, **street)])
    written = keys(admin)
    assert written == pair(correction(answer["sensors"])) and of(answer["sensors"], RADAR)["aim"]["range_m"] == 100.0
    assert cosines(Mounting(sensor_type=RADAR[0], sensor_name=RADAR[1], **street), UNKNOWN_RANGE_M) != written
    reset_as_tmsetup_leaves_it(admin, deployed, in_use)
    assert keys(admin) == (None, None)
    found = correction(mounting(admin, in_use)["sensors"])  # its reconcile puts the place back
    assert keys(admin) == written
    assert found["would_change"] is False and pair(found) == written


def test_a_reset_file_reads_as_the_place_left_it(admin, recorded):
    in_use = first_place(admin)
    deployed = admin.app.state.config_path.read_text()
    fill_camera(admin, in_use)
    reset_as_tmsetup_leaves_it(admin, deployed, in_use)
    camera = of(mounting(admin, in_use)["sensors"], CAMERA)
    assert five(camera) == [0, 15.0, 3.66, POLE_DISTANCE, "pole"] and camera["measured"] == "pitch"


def test_a_save_refuses_a_file_that_no_longer_names_the_place(admin, recorded, monkeypatch):
    """A reset between the reconcile and the save's lock: the file no longer names the place, so nothing is saved."""
    in_use = first_place(admin)
    deployed = admin.app.state.config_path.read_text()
    fill_camera(admin, in_use)
    reset_as_tmsetup_leaves_it(admin, deployed, in_use)
    monkeypatch.setattr(reconcile, "ensure", lambda *args, **kwargs: None)
    before = snapshot(admin, in_use)
    r = put(admin, in_use, [])
    assert r.status_code == 409 and r.json()["error"]["code"] == "config_changed"
    assert snapshot(admin, in_use) == before


def test_a_save_says_where_to_look_when_the_files_survey_id_is_not_an_id(admin, recorded):
    """The reconcile leaves a survey_id that isn't an id alone, so reloading can't help: the answer says so."""
    in_use = first_place(admin)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace(f"survey_id: {in_use}\n", "survey_id: main street\n"))
    before = snapshot(admin, in_use)
    r = put(admin, in_use, [])
    assert r.status_code == 409 and r.json()["error"]["code"] == "config_changed"
    message = r.json()["error"]["message"]
    assert "survey_id isn't a survey id" in message and "Status page" in message and "Reload" not in message
    assert "main street" not in message
    assert snapshot(admin, in_use) == before


def test_saving_the_same_values_writes_nothing(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    before = snapshot(admin, in_use)
    keys = ("sensor_type", "sensor_name", *FIVE, "measured", "same_as_camera")
    sent = [{key: s[key] for key in keys} for s in mounting(admin, in_use)["sensors"]]
    answer = saved(admin, in_use, sent)
    assert answer["changes"] == [] and answer["ask"] is False and answer["reloaded"] is None
    assert snapshot(admin, in_use) == before


# Reference pictures the device takes on its own (data-pack PR 3b)


def keep_pictures(client, survey_id) -> None:
    r = client.put(f"/api/v1/surveys/{survey_id}/pictures", json={"keep": True}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    Takes(client.app.state.state).keep_only(None)  # what the opt-in started is not what is tested
    Places(client.app.state.state).affirm(survey_id, "an-older-boot")


def waiting_takes(client) -> list[tuple[str, str]]:
    return sorted((t.camera, t.reason) for t in Takes(client.app.state.state).waiting())


def affirmed(client, survey_id) -> str | None:
    return Places(client.app.state.state).affirmed(survey_id)


@pytest.mark.parametrize("asked", [True, False])
def test_a_save_starts_a_take_for_a_camera_whose_values_changed(admin, monkeypatch, asked):
    # With traffic recorded the question is asked, and the answer is "moved"; with none it isn't asked.
    monkeypatch.setattr(FakeNodeRed, "RECORDS_AFTER", 0 if asked else math.inf)
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    keep_pictures(admin, in_use)
    sent = [item(CAMERA, **{**POLE, "heading_deg": 90, "height_m": 4.88}), item(RADAR, heading_deg=90)]
    answer = saved(admin, in_use, sent, moved=True if asked else None)
    assert answer["ask"] is asked
    assert waiting_takes(admin) == [("picam_h265", "mounting")]  # the radar's change starts none
    assert affirmed(admin, in_use) == admin.app.state.clock.boot_id()


def test_a_save_answered_measured_better_starts_none_and_still_affirms(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    keep_pictures(admin, in_use)
    answer = saved(admin, in_use, [item(CAMERA, **{**POLE, "heading_deg": 10, "height_m": 3.7})], moved=False)
    assert answer["new_deployments"] == []
    assert waiting_takes(admin) == []
    assert affirmed(admin, in_use) == admin.app.state.clock.boot_id()


def test_a_save_that_changes_only_measured_or_a_radar_starts_none(admin, not_recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    keep_pictures(admin, in_use)
    other = {**POLE, "measured": "distance", "view_distance_m": POLE_DISTANCE}
    only_measured = saved(admin, in_use, [item(CAMERA, **other)])
    assert five(of(only_measured["sensors"], CAMERA)) == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]
    assert [c["field"] for c in only_measured["changes"] if c["sensor_type"] == "cameras"] in ([], ["measured"])
    saved(admin, in_use, [item(RADAR, heading_deg=0, height_m=2.13, pitch_deg=15.0, measured="pitch", mount="tripod")])
    assert waiting_takes(admin) == []
    assert affirmed(admin, in_use) == admin.app.state.clock.boot_id()  # each save wrote something


def test_a_dry_run_starts_none(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    keep_pictures(admin, in_use)
    r = put(admin, in_use, [item(CAMERA, **{**POLE, "heading_deg": 90})], moved=True, dry_run=True)
    assert r.status_code == 200 and r.json()["saved"] is False
    assert waiting_takes(admin) == []
    assert affirmed(admin, in_use) == "an-older-boot"


def test_a_save_at_a_place_that_keeps_none_starts_none(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    saved(admin, in_use, [item(CAMERA, **{**POLE, "heading_deg": 90})], moved=True)
    assert waiting_takes(admin) == []


# The radar's aim: reading


def test_a_radar_lists_its_correction_and_no_aim_without_an_angle(admin):
    in_use = first_place(admin)
    sensors = mounting(admin, in_use)["sensors"]
    camera, radar = of(sensors, CAMERA), of(sensors, RADAR)
    assert camera["aim"] is None and camera["correction"] is None
    assert camera["cosine_typed"] is False and pair(camera) == (None, None)
    assert radar["aim"] is None and radar["cosine_typed"] is False
    assert pair(radar) == (0.0, 0.0)  # the file's keys, none written: 0
    found = radar["correction"]
    assert {key: value for key, value in found.items() if key != "in_force"} == {
        "cosine_inbound_deg": 0.0, "cosine_outbound_deg": 0.0, "file_inbound_deg": 0.0, "file_outbound_deg": 0.0,
        "inbound_change_percent": 0.0, "outbound_change_percent": 0.0, "would_change": False, "differs": False,
        "range_assumed": False,
    }
    in_force = found["in_force"]
    assert {key: in_force[key] for key in in_force if key != "answered_at"} == {
        "part_number": "OPS243-A", "firmware_version": "1.2.1", "cosine_inbound_deg": 0.0, "cosine_outbound_deg": 0.0,
        "speed_unit": "mph", "sampling_rate": 20000, "speed_min": 5.0, "magnitude_min": 20.0,
    }
    assert isinstance(in_force["answered_at"], str)
    assert "serial" not in str(found).lower()


def test_a_hand_set_pair_reads_as_typed(admin):
    """A radar whose stored row holds its heading alone (no pair saved through the control app) and whose keys aren't
    both 0 got them from the upgrade or a hand edit: typed."""
    in_use = first_place(admin)
    stored = store(admin, in_use)[RADAR]
    assert (stored.cosine_typed, stored.cosine_inbound_deg, stored.cosine_outbound_deg) == (False, None, None)
    set_keys(admin, 25, 24.5)
    radar = of(mounting(admin, in_use)["sensors"], RADAR)
    assert radar["cosine_typed"] is True and pair(radar) == (25.0, 24.5)
    found = radar["correction"]
    assert pair(found) == (25.0, 24.5) and (found["file_inbound_deg"], found["file_outbound_deg"]) == (25.0, 24.5)
    assert found["would_change"] is False


def test_a_radar_that_reports_no_angles(admin, monkeypatch):
    in_use = first_place(admin)
    reports(admin, monkeypatch, without_angles)
    found = correction(mounting(admin, in_use)["sensors"])
    assert found["differs"] is None
    in_force = found["in_force"]
    assert (in_force["cosine_inbound_deg"], in_force["cosine_outbound_deg"]) == (None, None)
    assert (in_force["part_number"], in_force["firmware_version"], in_force["speed_unit"]) == (
        "OPS243-A", "1.2.1", "mph",
    )
    assert (in_force["sampling_rate"], in_force["speed_min"], in_force["magnitude_min"]) == (20000, 5.0, 20.0)
    assert isinstance(in_force["answered_at"], str)
    assert found["would_change"] is False


def part_number(text):
    return lambda info, _: None if info is None else {**info, "part_number": text}


def test_the_answer_says_when_the_range_is_assumed(admin, not_recorded):
    in_use = first_place(admin)
    saved(admin, in_use, [item(RADAR, **CASE_A)])
    radar = of(mounting(admin, in_use)["sensors"], RADAR)
    assert radar["correction"]["in_force"]["part_number"] == "OPS243-A"
    assert radar["correction"]["range_assumed"] is False and radar["aim"]["range_m"] == 100.0
    assert of(mounting(admin, in_use)["sensors"], CAMERA)["aim"] is None  # a camera has none to say


@pytest.mark.parametrize("change, assumed, range_m", [
    (part_number("OPS243-C"), False, 60.0),  # a real 60 m is not the assumed 60 m
    (part_number(" ops243-a "), False, 100.0),
    (lambda info, _: None, True, UNKNOWN_RANGE_M),
    (part_number(None), True, UNKNOWN_RANGE_M),
    (part_number(" "), True, UNKNOWN_RANGE_M),
    (part_number("OPS999"), True, UNKNOWN_RANGE_M),
])
def test_the_range_assumed_follows_the_model_reported_now(admin, not_recorded, monkeypatch, change, assumed, range_m):
    in_use = first_place(admin)
    saved(admin, in_use, [item(RADAR, **CASE_A)])
    reports(admin, monkeypatch, change)
    radar = of(mounting(admin, in_use)["sensors"], RADAR)
    assert radar["correction"]["range_assumed"] is assumed and radar["aim"]["range_m"] == range_m


def test_mounting_without_nodered_still_works_the_aim_out(admin, not_recorded, monkeypatch):
    in_use = first_place(admin)
    saved(admin, in_use, [item(RADAR, **CASE_A)])

    def unreachable(*args):
        raise NodeRedError("unreachable")

    for name in ("deployments", "recorded", "report"):
        monkeypatch.setattr(admin.app.state.nodered, name, unreachable)
    state = mounting(admin, in_use)
    assert state["nodered"] is False
    radar = of(state["sensors"], RADAR)
    assert radar["aim"]["range_m"] == UNKNOWN_RANGE_M  # no model reported: the shorter range
    assert radar["correction"]["in_force"] is None and radar["correction"]["differs"] is None


# A street whose stretches end past 60 m: an OPS243-A's 100 m and the shorter range give other pairs
WIDE_STREET = {**CASE_A, "lanes_inbound": 3, "lanes_outbound": 3, "turn_lane": True}
WIDE_AT_100 = (18.7, 19.3)
WIDE_AT_60 = (18.7, 23.4)


def no_answer(info, _):
    return None


def no_part_number(info, _):
    return None if info is None else {**info, "part_number": None}


@pytest.mark.parametrize("unsaid", [no_answer, no_part_number])
def test_a_radar_that_has_not_said_its_model_keeps_the_stored_pair(admin, not_recorded, monkeypatch, unsaid):
    """Node-RED has no answer for some seconds after it starts, and none while the radar is unplugged: the same values
    keep the pair the save wrote for the radar's own range, so nothing reads as a change and a save writes nothing."""
    in_use = first_place(admin)
    saved(admin, in_use, [item(RADAR, **WIDE_STREET)])  # the fake answers as an OPS243-A
    assert keys(admin) == WIDE_AT_100
    reports(admin, monkeypatch, unsaid)
    state = mounting(admin, in_use)
    radar = of(state["sensors"], RADAR)
    assert pair(radar["correction"]) == WIDE_AT_100 and radar["correction"]["would_change"] is False
    assert radar["aim"]["range_m"] == UNKNOWN_RANGE_M  # the drawing still takes the range reported now
    before = snapshot(admin, in_use)
    answer = saved(admin, in_use, [item(RADAR, **WIDE_STREET)])
    assert correction(answer["sensors"])["would_change"] is False and answer["radar_answered"] is None
    assert snapshot(admin, in_use) == before  # the keys, the store, the rows, and no audit row
    assert keys(admin) == WIDE_AT_100


def test_a_changed_value_without_the_model_takes_the_shorter_range(admin, not_recorded, monkeypatch):
    in_use = first_place(admin)
    saved(admin, in_use, [item(RADAR, **WIDE_STREET)])
    reports(admin, monkeypatch, no_answer)
    changed = {**WIDE_STREET, "pitch_deg": 12.5}
    expected = cosines(Mounting(sensor_type=RADAR[0], sensor_name=RADAR[1], **changed), UNKNOWN_RANGE_M)
    assert expected != cosines(Mounting(sensor_type=RADAR[0], sensor_name=RADAR[1], **changed), 100.0)
    r = put(admin, in_use, [item(RADAR, **changed)], dry_run=True)
    assert r.status_code == 200, r.text
    assert pair(correction(r.json()["sensors"])) == expected
    saved(admin, in_use, [item(RADAR, **changed)])
    assert keys(admin) == expected


def test_nothing_stored_without_the_model_takes_the_shorter_range(admin, not_recorded, monkeypatch):
    in_use = first_place(admin)
    reports(admin, monkeypatch, no_answer)
    saved(admin, in_use, [item(RADAR, **WIDE_STREET)])
    assert keys(admin) == WIDE_AT_60


def test_the_answer_after_a_save_shows_the_pair_it_wrote(admin, not_recorded, radar_time, monkeypatch):
    """The save works the pair out for the model reported then; the answer after it, read when the radar's answer
    no longer says the model, shows that pair as the one the save writes, not one for the shorter range."""
    in_use = first_place(admin)
    reports(admin, monkeypatch, lambda info, count: info if count == 1 else no_part_number(info, count))
    answer = saved(admin, in_use, [item(RADAR, **WIDE_STREET)])
    assert answer["radar_answered"] is True and keys(admin) == WIDE_AT_100
    found = correction(answer["sensors"])
    assert found["in_force"]["part_number"] is None
    assert pair(found) == WIDE_AT_100 and found["would_change"] is False


# The radar's aim: dry run


def test_a_dry_run_works_the_angles_out(admin):
    in_use = first_place(admin)
    before = snapshot(admin, in_use)
    r = put(admin, in_use, [item(RADAR, **CASE_A)], dry_run=True)
    assert r.status_code == 200, r.text
    radar = of(r.json()["sensors"], RADAR)
    found = radar["aim"]
    assert found["range_m"] == 100.0  # the fake reports an OPS243-A
    assert found["inbound"]["angle_deg"] in (18.6, 18.7) and found["outbound"]["angle_deg"] in (18.6, 18.7)
    assert [(lane["kind"], lane["centre_m"], lane["from_m"], lane["to_m"]) for lane in found["lanes"]] == [
        ("inbound", 4.4, 7.65, 22.05), ("outbound", 7.8, 13.70, 34.65),
    ]
    assert (found["inbound"]["stretch_m"], found["inbound"]["seconds_at_30_mph"]) == (14.40, 1.1)
    assert (found["error_percent"], found["cross_percent"], found["steep"]) == (3, 36, False)
    assert pair(radar["correction"]) == (found["inbound"]["angle_deg"], found["outbound"]["angle_deg"])
    assert pair(radar) == pair(radar["correction"])  # the keys as the save would leave them
    assert radar["cosine_typed"] is False
    assert snapshot(admin, in_use) == before


def test_the_answer_names_inbound_and_outbound(admin):
    in_use = first_place(admin)
    r = put(admin, in_use, [item(RADAR, **CASE_A)], dry_run=True)
    assert r.status_code == 200, r.text
    radar = of(r.json()["sensors"], RADAR)
    assert {"inbound", "outbound"} <= set(radar["aim"])
    assert not {"toward", "away"} & set(radar["aim"])
    assert {lane["kind"] for lane in radar["aim"]["lanes"]} <= {"inbound", "outbound", "turn"}
    assert radar["aim"]["lanes"]
    found = radar["correction"]
    assert {"inbound_change_percent", "outbound_change_percent"} <= set(found)
    assert not {"toward_change_percent", "away_change_percent"} & set(found)


def test_a_dry_run_works_a_radars_geometry_out_once(admin, monkeypatch):
    in_use = first_place(admin)
    aim._worked.cache_clear()
    scans = []
    real = aim._scan

    def counting(*args):
        scans.append(args)
        return real(*args)

    monkeypatch.setattr(aim, "_scan", counting)
    r = put(admin, in_use, [item(RADAR, **CASE_A)], dry_run=True)
    assert r.status_code == 200, r.text
    assert of(r.json()["sensors"], RADAR)["aim"] is not None
    # the pair and the drawing share one run: one set of values, two lanes
    assert aim._worked.cache_info().misses == 1 and len(scans) == 2
    again = put(admin, in_use, [item(RADAR, **CASE_A)], dry_run=True)
    assert again.status_code == 200, again.text
    assert aim._worked.cache_info().misses == 1 and len(scans) == 2
    assert of(again.json()["sensors"], RADAR)["aim"] == of(r.json()["sensors"], RADAR)["aim"]
    aim._worked.cache_clear()


def test_a_dry_run_says_what_a_save_does_to_speeds(admin):
    in_use = first_place(admin)
    r = put(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)], dry_run=True)
    assert r.status_code == 200, r.text
    found = correction(r.json()["sensors"])
    assert pair(found) == (20.0, 20.0)  # no height or tilt: both directions get the angle
    assert (found["file_inbound_deg"], found["file_outbound_deg"]) == (0.0, 0.0)
    assert (found["inbound_change_percent"], found["outbound_change_percent"]) == (6.4, 6.4)  # 1 / cos 20° - 1
    assert found["would_change"] is True
    assert found["differs"] is False  # the radar is in step with the file, which hasn't changed
    assert r.json()["ask"] is False  # a first angle doesn't count


def test_a_read_of_a_file_not_yet_converted_changes_nothing(admin, not_recorded):
    """The new control app beside a config.yml that still spells the street's names as before (tm-control migrate
    renames them when Node-RED starts): a read answers no street, and neither it nor a reconcile writes the file or the
    store."""
    in_use = first_place(admin)
    saved(admin, in_use, [item(RADAR, **CASE_A)])
    path = admin.app.state.config_path
    text = path.read_text()
    for old, new in (("lanes_toward", "lanes_inbound"), ("lanes_away", "lanes_outbound"),
                     ("toward_side", "inbound_side")):
        assert text.count(f" {new}: ") == 1
        text = text.replace(f" {new}: ", f" {old}: ")
    path.write_text(text)
    before, stored = path.read_bytes(), store(admin, in_use)[RADAR]
    assert (stored.lanes_inbound, stored.lanes_outbound, stored.inbound_side) == (1, 1, "near")
    radar = of(mounting(admin, in_use)["sensors"], RADAR)
    assert (radar["lanes_inbound"], radar["lanes_outbound"], radar["inbound_side"]) == (None, None, None)
    reconcile.ensure(admin.app.state)
    assert path.read_bytes() == before
    assert store(admin, in_use)[RADAR] == stored


def test_a_half_entered_street_gives_the_road_angle_both_ways(admin):
    in_use = first_place(admin)
    sent = {**CASE_A, "lane_width_m": None}
    r = put(admin, in_use, [item(RADAR, **sent)], dry_run=True)
    assert r.status_code == 200, r.text
    radar = of(r.json()["sensors"], RADAR)
    assert (radar["aim"]["inbound"]["angle_deg"], radar["aim"]["outbound"]["angle_deg"]) == (20.0, 20.0)
    assert radar["aim"]["lanes"] == []
    assert pair(radar["correction"]) == (20.0, 20.0)
    assert (radar["lane_distance_m"], radar["lane_width_m"], radar["lanes_inbound"]) == (2.7, None, 1)


# The radar's aim: what a body leaves out


def test_an_item_without_the_radar_fields_keeps_them(admin, not_recorded):
    in_use = first_place(admin)
    typed = {"cosine_typed": True, "cosine_inbound_deg": 19.0, "cosine_outbound_deg": 18.5}
    saved(admin, in_use, [item(RADAR, **CASE_A, turn_lane=True, intersection=True, **typed)])
    kept = {key: block(admin, RADAR).get(key) for key in AIM_FIELDS}
    assert kept["road_angle_deg"] == 20.0 and kept["turn_lane"] is True and kept["intersection"] is True
    assert keys(admin) == (19.0, 18.5)
    loaded = of(mounting(admin, in_use)["sensors"], RADAR)
    sent = {key: loaded[key] for key in OLD_PAGE}
    sent["height_m"] = 3.2
    answer = saved(admin, in_use, [sent])
    assert of(answer["sensors"], RADAR)["height_m"] == 3.2
    assert {key: block(admin, RADAR).get(key) for key in AIM_FIELDS} == kept
    assert keys(admin) == (19.0, 18.5)
    stored = store(admin, in_use)[RADAR]
    assert {key: getattr(stored, key) for key in AIM_FIELDS} == kept and stored.height_m == 3.2
    assert (stored.cosine_typed, stored.cosine_inbound_deg, stored.cosine_outbound_deg) == (True, 19.0, 18.5)
    assert block(admin, CAMERA).get("intersection") is True


def test_a_null_clears_a_radar_field(admin, not_recorded):
    in_use = first_place(admin)
    saved(admin, in_use, [item(RADAR, **CASE_A, turn_lane=True)])
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=None, lane_width_m=None, turn_lane=None)])
    found = block(admin, RADAR)
    assert not any(key in found for key in ("road_angle_deg", "lane_width_m", "turn_lane"))
    assert found["lane_distance_m"] == 2.7 and found["lanes_inbound"] == 1  # what the body didn't name stays
    assert keys(admin) == (0.0, 0.0)  # no angle: the pair is 0
    stored = store(admin, in_use)[RADAR]
    assert (stored.road_angle_deg, stored.lane_width_m, stored.turn_lane, stored.lane_distance_m) == (
        None, None, None, 2.7,
    )
    assert of(answer["sensors"], RADAR)["aim"] is None


def test_a_hand_edit_of_the_keys_shows_as_a_change_to_save(admin, not_recorded):
    in_use = first_place(admin)
    saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    assert keys(admin) == (20.0, 20.0)
    stored = store(admin, in_use)[RADAR]
    assert (stored.cosine_typed, stored.cosine_inbound_deg, stored.cosine_outbound_deg) == (False, 20.0, 20.0)
    set_keys(admin, 5, 5)
    loaded = of(mounting(admin, in_use)["sensors"], RADAR)
    assert loaded["cosine_typed"] is False  # the store says worked out
    found = loaded["correction"]
    assert pair(found) == (20.0, 20.0) and (found["file_inbound_deg"], found["file_outbound_deg"]) == (5.0, 5.0)
    assert found["would_change"] is True
    sent = {key: loaded[key] for key in (*OLD_PAGE, *NO_AIM)}  # everything as loaded, the typed pair 5 and 5 too
    answer = saved(admin, in_use, [sent])
    assert keys(admin) == (20.0, 20.0)
    assert correction(answer["sensors"])["would_change"] is False


# The radar's aim: saving


def test_a_first_angle_corrects_the_open_row_and_writes_the_keys(admin, recorded):
    in_use = first_place(admin)
    row = open_row(admin, in_use, RADAR)
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    assert answer["ask"] is False and answer["new_deployments"] == []
    after = open_row(admin, in_use, RADAR)
    assert after["id"] == row["id"] and after["road_angle_deg"] == 20.0
    assert block(admin, RADAR)["road_angle_deg"] == 20.0
    assert keys(admin) == (20.0, 20.0)
    assert store(admin, in_use)[RADAR].road_angle_deg == 20.0
    assert of(answer["sensors"], RADAR)["deployment_id"] == row["id"]
    detail = next(detail for action, detail in audit_rows(admin) if action == "survey.correct_mounting")
    assert detail == f"{in_use} {row['id']} road_angle_deg none>20.0"


def test_a_changed_angle_with_traffic_needs_the_answer(admin, recorded):
    in_use = first_place(admin)
    saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    before = snapshot(admin, in_use)
    for angle, suggested in ((25.0, "measured"), (30.0, "moved")):
        r = put(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=angle)], dry_run=True)
        assert r.status_code == 200, r.text
        assert (r.json()["ask"], r.json()["suggested"]) == (True, suggested)
        assert [(c["field"], c["counts"]) for c in r.json()["changes"]] == [("road_angle_deg", True)]
        r = put(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=angle)])
        assert r.status_code == 409 and r.json()["error"]["code"] == "answer_needed"
    assert snapshot(admin, in_use) == before


def test_moved_starts_a_new_deployment_for_the_radar_only(admin, recorded):
    in_use = first_place(admin)
    saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    camera, radar = open_row(admin, in_use, CAMERA), open_row(admin, in_use, RADAR)
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=35.0)], moved=True)
    assert answer["new_deployments"] == [{"sensor_type": "radars", "sensor_name": RADAR[1]}]
    assert answer["reloaded"] is True
    closed = next(row for row in rows(admin, in_use) if row["id"] == radar["id"])
    assert closed["ended"] is not None and closed["road_angle_deg"] == 20.0
    new = open_row(admin, in_use, RADAR)
    assert new["id"] != radar["id"] and new["road_angle_deg"] == 35.0
    assert open_row(admin, in_use, CAMERA)["id"] == camera["id"]
    assert keys(admin) == (35.0, 35.0)


def test_measured_corrects_the_row_and_still_changes_the_keys(admin, recorded):
    in_use = first_place(admin)
    saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    radar = open_row(admin, in_use, RADAR)
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=25.0)], moved=False)
    assert answer["new_deployments"] == []
    after = open_row(admin, in_use, RADAR)
    assert after["id"] == radar["id"] and after["road_angle_deg"] == 25.0
    assert keys(admin) == (25.0, 25.0)
    details = [detail for action, detail in audit_rows(admin) if action == "survey.correct_mounting"]
    assert details[-1] == f"{in_use} {radar['id']} road_angle_deg 20.0>25.0"


def test_a_save_of_the_street_alone_starts_nothing(admin, recorded):
    in_use = first_place(admin)
    first = {key: CASE_A[key] for key in ("heading_deg", "height_m", "pitch_deg", "measured", "road_angle_deg")}
    saved(admin, in_use, [item(RADAR, **first)])
    radar = open_row(admin, in_use, RADAR)
    assert keys(admin) == (20.0, 20.0)  # no street: the angle both ways
    answer = saved(admin, in_use, [item(RADAR, **CASE_A, turn_lane=True)])
    assert answer["ask"] is False and answer["changes"] == [] and answer["new_deployments"] == []
    after = open_row(admin, in_use, RADAR)
    assert after["id"] == radar["id"]
    assert {key: after[key] for key in (*STREET, "turn_lane")} == {**STREET, "turn_lane": True}
    assert keys(admin) == pair(correction(answer["sensors"])) and keys(admin) != (20.0, 20.0)


def test_typed_angles_are_written_as_typed_and_stored(admin, not_recorded):
    in_use = first_place(admin)
    typed = {"cosine_typed": True, "cosine_inbound_deg": 25.04, "cosine_outbound_deg": 24.5}
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0, **typed)])
    assert keys(admin) == (25.0, 24.5)
    stored = store(admin, in_use)[RADAR]
    assert (stored.cosine_typed, stored.cosine_inbound_deg, stored.cosine_outbound_deg) == (True, 25.0, 24.5)
    radar = of(answer["sensors"], RADAR)
    assert radar["cosine_typed"] is True and pair(radar) == (25.0, 24.5) and pair(radar["correction"]) == (25.0, 24.5)
    loaded = of(mounting(admin, in_use)["sensors"], RADAR)
    assert loaded["cosine_typed"] is True and pair(loaded) == (25.0, 24.5)
    assert loaded["aim"]["inbound"]["angle_deg"] == 20.0  # the aim is still worked out beside them


def test_going_back_to_worked_out_writes_the_worked_out_pair(admin, not_recorded):
    in_use = first_place(admin)
    typed = {"cosine_typed": True, "cosine_inbound_deg": 25.0, "cosine_outbound_deg": 24.5}
    saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0, **typed)])
    saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0, cosine_typed=False)])
    assert keys(admin) == (20.0, 20.0)
    stored = store(admin, in_use)[RADAR]  # the pair the save wrote, worked out
    assert (stored.cosine_typed, stored.cosine_inbound_deg, stored.cosine_outbound_deg) == (False, 20.0, 20.0)
    assert of(mounting(admin, in_use)["sensors"], RADAR)["cosine_typed"] is False


def test_a_cameras_height_change_moves_its_radars_pair(admin, not_recorded):
    in_use = first_place(admin)
    camera = {key: CASE_A[key] for key in ("heading_deg", "height_m", "pitch_deg", "measured")}
    aim = {key: CASE_A[key] for key in ("road_angle_deg", *STREET)}
    saved(admin, in_use, [item(CAMERA, **camera), item(RADAR, same_as_camera=True, **aim)])
    radar = of(mounting(admin, in_use)["sensors"], RADAR)
    assert radar["same_as_camera"] is True and radar["height_m"] == 3.0 and radar["road_angle_deg"] == 20.0
    before = keys(admin)
    assert before == pair(radar["correction"])
    answer = saved(admin, in_use, [item(CAMERA, **{**camera, "height_m": 6.0}), item(RADAR, same_as_camera=True)])
    radar = of(answer["sensors"], RADAR)
    assert radar["height_m"] == 6.0 and radar["road_angle_deg"] == 20.0  # the five copied, its own aim kept
    assert keys(admin) == pair(radar["correction"]) and keys(admin) != before
    assert block(admin, RADAR)["road_angle_deg"] == 20.0


# The radar's aim: the intersection tick


def test_a_radars_tick_reaches_its_cameras(admin, not_recorded):
    in_use = first_place(admin)
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, intersection=True)])
    assert of(answer["sensors"], CAMERA)["intersection"] is True
    assert block(admin, CAMERA)["intersection"] is True and block(admin, RADAR)["intersection"] is True
    assert store(admin, in_use)[CAMERA].intersection is True
    saved(admin, in_use, [item(RADAR, heading_deg=0, intersection=False)])  # a tick box's "no" is none
    assert "intersection" not in block(admin, CAMERA) and "intersection" not in block(admin, RADAR)
    assert store(admin, in_use)[CAMERA].intersection is None


def test_a_camera_with_a_radar_cannot_tick_for_itself(admin, not_recorded):
    in_use = first_place(admin)
    answer = saved(admin, in_use, [item(CAMERA, **POLE, intersection=True)])
    assert of(answer["sensors"], CAMERA)["intersection"] is None
    assert "intersection" not in block(admin, CAMERA)
    saved(admin, in_use, [item(CAMERA, **POLE, intersection=False), item(RADAR, heading_deg=0, intersection=True)])
    assert block(admin, CAMERA)["intersection"] is True  # the radar's wins


def test_a_camera_with_no_radar_keeps_its_own_tick(admin, not_recorded):
    in_use = first_place(admin)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace("            camera_radar: TM_RADAR_SERIAL_PORT_00\n", ""))
    saved(admin, in_use, [item(CAMERA, **POLE, intersection=True), item(RADAR, heading_deg=0, intersection=None)])
    assert block(admin, CAMERA)["intersection"] is True
    assert "intersection" not in block(admin, RADAR)


def test_a_camera_left_out_is_written_only_for_its_radars_tick(admin, not_recorded):
    """A save that names the radar alone writes its camera for the tick, and nothing of the camera otherwise."""
    in_use = first_place(admin)
    path = admin.app.state.config_path
    camera = "            camera_radar: TM_RADAR_SERIAL_PORT_00\n"
    edited = camera + "            deployment:\n                heading_deg: 90\n"
    path.write_text(path.read_text().replace(camera, edited))
    saved(admin, in_use, [item(RADAR, heading_deg=0, height_m=2.0)])
    assert store(admin, in_use)[CAMERA].heading_deg == 0  # the hand edit, which the store never saw, isn't confirmed
    assert block(admin, CAMERA) == {"heading_deg": 90}
    saved(admin, in_use, [item(RADAR, heading_deg=0, height_m=2.0, intersection=True)])
    assert block(admin, CAMERA) == {"heading_deg": 90, "intersection": True}
    assert store(admin, in_use)[CAMERA].intersection is True


def hand_tick(client, sensor) -> None:
    """Writes `intersection: true` into the sensor's deployment: block by hand, as the setup guide says to."""
    path = client.app.state.config_path
    after = {
        CAMERA: "            camera_radar: TM_RADAR_SERIAL_PORT_00\n",
        RADAR: "            opt_api_commands_array: '[]'\n",
    }[sensor]
    ticked = "            deployment:\n                intersection: true\n"
    path.write_text(path.read_text().replace(after, after + ticked))
    assert block(client, sensor) == {"intersection": True}


def test_get_reads_a_radar_ticked_by_its_camera(admin, not_recorded):
    in_use = first_place(admin)
    hand_tick(admin, CAMERA)
    sensors = mounting(admin, in_use)["sensors"]
    assert of(sensors, RADAR)["intersection"] is True and of(sensors, CAMERA)["intersection"] is True


def test_a_tick_on_the_camera_survives_a_save_of_the_camera(admin, not_recorded):
    in_use = first_place(admin)
    hand_tick(admin, CAMERA)
    sent = item(CAMERA, **POLE)  # as the page sends it today: no intersection key at all
    assert "intersection" not in sent
    answer = saved(admin, in_use, [sent])
    assert of(answer["sensors"], CAMERA)["height_m"] == 3.66
    assert block(admin, CAMERA)["intersection"] is True and block(admin, CAMERA)["height_m"] == 3.66
    assert store(admin, in_use)[CAMERA].intersection is True
    assert of(mounting(admin, in_use)["sensors"], RADAR)["intersection"] is True


def test_a_tick_on_the_camera_survives_a_save_of_the_radar_alone(admin, not_recorded):
    in_use = first_place(admin)
    hand_tick(admin, CAMERA)
    saved(admin, in_use, [item(RADAR, heading_deg=0, height_m=2.0)])
    assert block(admin, CAMERA) == {"intersection": True}
    assert block(admin, RADAR)["intersection"] is True and block(admin, RADAR)["height_m"] == 2.0


def test_a_save_of_the_radar_alone_stores_its_cameras_tick(admin, not_recorded):
    """The tick by hand on the camera only, and a save that names the radar alone: the camera's block already has the
    tick, so the camera isn't written, but its store row takes the tick, so a reset puts it back on both blocks."""
    in_use = first_place(admin)
    deployed = admin.app.state.config_path.read_text()
    hand_tick(admin, CAMERA)
    assert store(admin, in_use)[CAMERA].intersection is None
    saved(admin, in_use, [item(RADAR, heading_deg=0, height_m=2.0)])
    assert block(admin, CAMERA) == {"intersection": True}  # not written
    assert store(admin, in_use)[CAMERA].intersection is True
    assert store(admin, in_use)[RADAR].intersection is True
    reset_as_tmsetup_leaves_it(admin, deployed, in_use)
    assert "intersection" not in block(admin, CAMERA) and "intersection" not in block(admin, RADAR)
    sensors = mounting(admin, in_use)["sensors"]  # its reconcile puts the place back
    assert block(admin, CAMERA)["intersection"] is True and block(admin, RADAR)["intersection"] is True
    assert of(sensors, CAMERA)["intersection"] is True and of(sensors, RADAR)["intersection"] is True


def test_it_leaves_a_waiting_cameras_other_values(admin, not_recorded):
    """After a return, the camera ticked by hand and a save of the radar alone: the camera's store row takes the tick,
    and its other values still wait, offered as `previous`."""
    in_use = returned(admin)
    hand_edit(admin, CAMERA, intersection=True)
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, height_m=2.0)])
    for found in (of(answer["sensors"], CAMERA), of(mounting(admin, in_use)["sensors"], CAMERA)):
        assert without_tick(found["previous"]) == without_tick(POLE_PREVIOUS)
        assert found["previous"]["intersection"] is True and found["intersection"] is True
    kept = store(admin, in_use)[CAMERA]
    assert [getattr(kept, key) for key in FIVE] == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]
    assert kept.measured == "pitch" and kept.intersection is True
    assert CAMERA[1] in [row.sensor_name for row in Places(admin.app.state.state).unconfirmed(in_use)]


@pytest.mark.parametrize("named", [RADAR, CAMERA])
def test_a_tick_on_the_radar_alone_reaches_the_camera(admin, not_recorded, named):
    in_use = first_place(admin)
    hand_tick(admin, RADAR)
    sent = item(RADAR, heading_deg=0, height_m=2.0) if named == RADAR else item(CAMERA, **POLE)
    saved(admin, in_use, [sent])
    assert block(admin, RADAR)["intersection"] is True and block(admin, CAMERA)["intersection"] is True
    assert store(admin, in_use)[CAMERA].intersection is True


def test_a_radars_no_clears_a_tick_held_only_by_its_camera(admin, not_recorded):
    in_use = first_place(admin)
    hand_tick(admin, CAMERA)
    assert of(mounting(admin, in_use)["sensors"], RADAR)["intersection"] is True  # the radar reads its camera's tick
    saved(admin, in_use, [item(RADAR, heading_deg=0, intersection=False)])
    assert "intersection" not in block(admin, CAMERA) and "intersection" not in block(admin, RADAR)
    assert store(admin, in_use)[CAMERA].intersection is None
    assert of(mounting(admin, in_use)["sensors"], RADAR)["intersection"] is None


def test_a_radar_sent_no_tick_clears_every_camera_naming_it(admin, not_recorded):
    """Two enabled cameras name the radar and one of them is ticked by hand: a save of the radar with a null tick
    leaves none of the cameras and not the radar with it."""
    in_use = first_place(admin)
    hand_tick(admin, CAMERA)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace(
        "    radars:\n",
        "        second:\n            enabled: true\n            camera_radar: TM_RADAR_SERIAL_PORT_00\n\n"
        "    radars:\n"))
    second = ("cameras", "second")
    assert [block(admin, sensor) for sensor in (CAMERA, second, RADAR)] == [{"intersection": True}, {}, {}]
    assert of(mounting(admin, in_use)["sensors"], RADAR)["intersection"] is True
    saved(admin, in_use, [item(RADAR, heading_deg=0, intersection=None)])
    assert ["intersection" in block(admin, sensor) for sensor in (CAMERA, second, RADAR)] == [False] * 3
    assert of(mounting(admin, in_use)["sensors"], RADAR)["intersection"] is None


def test_a_false_tick_or_choice_on_a_sensor_without_one_is_none(admin, not_recorded):
    """A tick box can't tell no from nobody said, so false is none, also where the fact doesn't apply."""
    in_use = first_place(admin)
    r = put(admin, in_use, [item(CAMERA, **POLE, turn_lane=False, cosine_typed=False)], dry_run=True)
    assert r.status_code == 200, r.text
    assert of(r.json()["sensors"], CAMERA)["turn_lane"] is None


def hand_edit(client, sensor, **values) -> None:
    """Writes `values` into the sensor's deployment: block by hand, beside what the block holds."""
    path = client.app.state.config_path
    yaml = YAML()
    data = yaml.load(path.read_text())
    data["sensors"][sensor[0]][sensor[1]].setdefault("deployment", {}).update(values)
    with path.open("w") as out:
        yaml.dump(data, out)


def without_tick(found: dict) -> dict:
    return {key: value for key, value in found.items() if key != "intersection"}


def test_a_waiting_camera_named_with_values_of_its_own_is_confirmed(admin, not_recorded):
    """After a return, the camera's block is filled by hand with the values that wait, and a save names the camera with
    them while it ticks the radar: the camera is saved for values of its own, not the tick alone, so it is confirmed."""
    in_use = returned(admin)
    hand_edit(admin, CAMERA, pitch_deg=15.0, height_m=3.66, view_distance_m=POLE_DISTANCE, mount="pole")
    sent = as_given(of(mounting(admin, in_use)["sensors"], CAMERA))
    assert five(sent) == [0, 15.0, 3.66, POLE_DISTANCE, "pole"] and sent["measured"] == "pitch"
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, intersection=True), sent])
    assert of(answer["sensors"], CAMERA)["previous"] is None
    assert of(mounting(admin, in_use)["sensors"], CAMERA)["previous"] is None
    kept = store(admin, in_use)[CAMERA]
    assert [getattr(kept, key) for key in FIVE] == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]
    assert kept.measured == "pitch" and kept.intersection is True
    assert CAMERA[1] not in [row.sensor_name for row in Places(admin.app.state.state).unconfirmed(in_use)]


def test_a_waiting_camera_sent_empty_beside_its_radar_still_waits(admin, not_recorded):
    """The camera named with its empty section, as the page sends it, beside its radar's tick: the store takes the
    tick alone and the values still wait."""
    in_use = returned(admin)
    sent = as_given(of(mounting(admin, in_use)["sensors"], CAMERA))
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, intersection=True), sent])
    for found in (of(answer["sensors"], CAMERA), of(mounting(admin, in_use)["sensors"], CAMERA)):
        assert found["previous"] == {**POLE_PREVIOUS, "intersection": True}
        assert found["intersection"] is True
    assert block(admin, CAMERA)["intersection"] is True
    kept = store(admin, in_use)[CAMERA]
    assert kept.height_m == 3.66 and kept.intersection is True
    assert CAMERA[1] in [row.sensor_name for row in Places(admin.app.state.state).unconfirmed(in_use)]


def test_a_waiting_camera_ticked_by_hand_still_waits_when_its_radar_is_unticked(admin, not_recorded):
    """The camera's block ticked by hand after a return, and a save that names the camera with its empty section and
    unticks the radar: with the tick set aside, the camera is as it was, so its values still wait."""
    in_use = returned(admin)
    hand_edit(admin, CAMERA, intersection=True)
    assert of(mounting(admin, in_use)["sensors"], RADAR)["intersection"] is True  # read from the camera
    sent = as_given(of(mounting(admin, in_use)["sensors"], CAMERA))
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, intersection=False), sent])
    assert "intersection" not in block(admin, CAMERA) and "intersection" not in block(admin, RADAR)
    for found in (of(answer["sensors"], CAMERA), of(mounting(admin, in_use)["sensors"], CAMERA)):
        assert found["previous"] == POLE_PREVIOUS and found["intersection"] is None
    kept = store(admin, in_use)[CAMERA]
    assert kept.height_m == 3.66 and kept.intersection is None
    assert CAMERA[1] in [row.sensor_name for row in Places(admin.app.state.state).unconfirmed(in_use)]


def still_waits_ticked(client, survey_id, answer: dict) -> None:
    """The camera's pole values still wait with the radar's tick: offered as `previous` (in the save's answer and
    in GET's), kept in the store row, and the row unconfirmed."""
    for found in (of(answer["sensors"], CAMERA), of(mounting(client, survey_id)["sensors"], CAMERA)):
        assert found["previous"] == {**POLE_PREVIOUS, "intersection": True}
        assert found["intersection"] is True
    kept = store(client, survey_id)[CAMERA]
    assert [getattr(kept, key) for key in FIVE] == [0, 15.0, 3.66, POLE_DISTANCE, "pole"]
    assert kept.measured == "pitch" and kept.intersection is True
    assert CAMERA[1] in [row.sensor_name for row in Places(client.app.state.state).unconfirmed(survey_id)]


def test_a_waiting_camera_sent_empty_again_beside_its_ticked_radar_still_waits(admin, not_recorded):
    """The camera sent empty beside its radar's tick, as the page sends it, and then the very same save again: the
    tick is in the camera's block by then, and its values still wait."""
    in_use = returned(admin)
    sent = as_given(of(mounting(admin, in_use)["sensors"], CAMERA))
    body = [item(RADAR, heading_deg=0, intersection=True), sent]
    still_waits_ticked(admin, in_use, saved(admin, in_use, body))
    still_waits_ticked(admin, in_use, saved(admin, in_use, body))


def test_a_waiting_camera_still_waits_when_a_later_save_changes_only_its_radar(admin, not_recorded):
    """As above, and the second save changes only the radar's height."""
    in_use = returned(admin)
    sent = as_given(of(mounting(admin, in_use)["sensors"], CAMERA))
    still_waits_ticked(admin, in_use, saved(admin, in_use, [item(RADAR, heading_deg=0, intersection=True), sent]))
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, height_m=2.0, intersection=True), sent])
    still_waits_ticked(admin, in_use, answer)
    assert block(admin, RADAR)["height_m"] == 2.0


def test_a_waiting_camera_ticked_by_hand_still_waits_beside_its_radar_sent_ticked(admin, not_recorded):
    """The camera's block ticked by hand after a return, and a save that names the camera with its empty section and
    the radar ticked, as read: no tick changes, and the camera's values still wait."""
    in_use = returned(admin)
    hand_edit(admin, CAMERA, intersection=True)
    sent = as_given(of(mounting(admin, in_use)["sensors"], CAMERA))
    still_waits_ticked(admin, in_use, saved(admin, in_use, [item(RADAR, heading_deg=0, intersection=True), sent]))


def test_a_waiting_camera_ticked_by_hand_still_waits_when_todays_page_saves(admin, not_recorded):
    """The camera's block ticked by hand after a return, and today's page's save: every sensor as GET gave it, with
    the five, measured, and same_as_camera, and no aim field."""
    in_use = returned(admin)
    hand_edit(admin, CAMERA, intersection=True)
    body = [{key: found[key] for key in OLD_PAGE} for found in mounting(admin, in_use)["sensors"]]
    still_waits_ticked(admin, in_use, saved(admin, in_use, body))


def test_a_save_of_the_radar_makes_no_row_for_a_camera_that_has_none(admin, not_recorded):
    """A camera ticked by hand that has no store row (added or switched on since the place came into use), and a save
    of its radar: the camera's block already has the tick, so it isn't written, and its store gets no row."""
    in_use = first_place(admin)
    forget(admin, in_use, CAMERA)
    hand_tick(admin, CAMERA)
    saved(admin, in_use, [item(RADAR, heading_deg=0, height_m=2.0)])
    assert block(admin, CAMERA) == {"intersection": True}
    assert CAMERA not in store(admin, in_use)
    assert store(admin, in_use)[RADAR].intersection is True


def test_a_radar_saved_unticked_clears_its_cameras_stored_tick(admin, not_recorded):
    """The camera's stored tick is set and its block's isn't, and the radar, ticked by hand, is saved alone and
    unticked: the camera isn't written (its tick doesn't change), and its stored tick is cleared, so a reset can't
    bring back a tick the radar no longer has."""
    in_use = first_place(admin)
    Places(admin.app.state.state).set_tick(in_use, *CAMERA, True)
    hand_tick(admin, RADAR)
    saved(admin, in_use, [item(RADAR, heading_deg=0, intersection=False)])
    assert "intersection" not in block(admin, CAMERA) and "intersection" not in block(admin, RADAR)
    assert store(admin, in_use)[CAMERA].intersection is None
    sensors = mounting(admin, in_use)["sensors"]
    assert of(sensors, CAMERA)["intersection"] is None and of(sensors, RADAR)["intersection"] is None


def test_a_reset_brings_the_radars_tick_back_on_a_waiting_camera(admin, not_recorded):
    """After a return, the page's ordinary save (the radar ticked, the camera sent empty) leaves the camera waiting
    with the tick stored. A reset and a read put the radar's tick back on the camera's block too, which Node-RED
    reads, and the values that wait stay out of the file."""
    in_use = returned(admin)
    deployed = admin.app.state.config_path.read_text()
    sent = as_given(of(mounting(admin, in_use)["sensors"], CAMERA))
    still_waits_ticked(admin, in_use, saved(admin, in_use, [item(RADAR, heading_deg=0, intersection=True), sent]))
    reset_as_tmsetup_leaves_it(admin, deployed, in_use)
    assert "intersection" not in block(admin, CAMERA) and "intersection" not in block(admin, RADAR)
    sensors = mounting(admin, in_use)["sensors"]  # its reconcile puts the place back
    assert block(admin, CAMERA) == {"heading_deg": 0, "intersection": True}
    assert block(admin, RADAR) == {"heading_deg": 0, "intersection": True}
    assert of(sensors, CAMERA)["intersection"] is True and of(sensors, RADAR)["intersection"] is True
    assert of(sensors, CAMERA)["previous"] == {**POLE_PREVIOUS, "intersection": True}  # still waits


def test_a_reset_brings_the_radars_tick_back_on_a_camera_with_no_store_row(admin, not_recorded):
    """A camera with no store row, ticked by hand, and a save of the radar alone: after a reset and a read, both
    blocks have the tick. The camera's heading is as the reset file has it (blank), as before."""
    in_use = first_place(admin)
    deployed = admin.app.state.config_path.read_text()
    forget(admin, in_use, CAMERA)
    hand_tick(admin, CAMERA)
    saved(admin, in_use, [item(RADAR, heading_deg=0, height_m=2.0)])
    reset_as_tmsetup_leaves_it(admin, deployed, in_use)
    assert block(admin, CAMERA) == {} and "intersection" not in block(admin, RADAR)
    sensors = mounting(admin, in_use)["sensors"]
    assert block(admin, CAMERA) == {"heading_deg": None, "intersection": True}
    assert block(admin, RADAR) == {"heading_deg": 0, "height_m": 2.0, "intersection": True}
    assert of(sensors, CAMERA)["intersection"] is True and of(sensors, RADAR)["intersection"] is True
    assert of(sensors, CAMERA)["heading_deg"] is None
    assert CAMERA not in store(admin, in_use)


@pytest.mark.parametrize("own_tick", [None, True])
def test_a_reset_gives_a_camera_no_radar_serves_its_own_stored_tick_only(admin, not_recorded, own_tick):
    """A camera that names no radar keeps a tick of its own: after a reset, the loop puts back the one stored for it,
    and the radar's tick, put back on the radar, isn't given to it."""
    in_use = first_place(admin)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace("            camera_radar: TM_RADAR_SERIAL_PORT_00\n", ""))
    deployed = path.read_text()
    saved(admin, in_use, [item(CAMERA, **POLE, intersection=own_tick), item(RADAR, heading_deg=0, intersection=True)])
    reset_as_tmsetup_leaves_it(admin, deployed, in_use)
    sensors = mounting(admin, in_use)["sensors"]
    assert block(admin, CAMERA).get("intersection") is own_tick
    assert block(admin, CAMERA)["height_m"] == 3.66
    assert block(admin, RADAR) == {"heading_deg": 0, "intersection": True}
    assert of(sensors, CAMERA)["intersection"] is own_tick and of(sensors, RADAR)["intersection"] is True


# The radar's aim: the radar's answer


def test_a_save_waits_for_the_radars_answer(admin, not_recorded, radar_time):
    in_use = first_place(admin)
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    assert answer["radar_answered"] is True
    assert len(radar_time) == 3  # the fake answers three seconds after the file changed
    found = correction(answer["sensors"])
    assert found["differs"] is False and pair(found["in_force"]) == (20.0, 20.0)
    assert (found["file_inbound_deg"], found["file_outbound_deg"]) == (20.0, 20.0) and found["would_change"] is False


def test_a_radar_that_does_not_answer_in_time(admin, not_recorded, monkeypatch):
    monkeypatch.setattr(FakeNodeRed, "RADAR_ANSWERS_AFTER", math.inf)
    in_use = first_place(admin)
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    assert answer["radar_answered"] is False
    found = correction(answer["sensors"])
    assert pair(found["in_force"]) == (0.0, 0.0) and found["differs"] is True  # what it answered before
    assert keys(admin) == (20.0, 20.0) and store(admin, in_use)[RADAR].road_angle_deg == 20.0  # the save stands


SECOND_RADAR = ("radars", "TM_RADAR_SERIAL_PORT_01")


def add_second_radar(client) -> None:
    """A second enabled radar, tied to no camera, under sensors.radars."""
    path = client.app.state.config_path
    path.write_text(path.read_text().replace(
        "    radars:\n", "    radars:\n        TM_RADAR_SERIAL_PORT_01:\n            enabled: true\n"))


def real_wait(admin, monkeypatch) -> list:
    """A wait of 0.3 s, polled as fast as it can be: the first poll moves the fake radars' clock four seconds on, so
    they answer what the file holds. Returns the polls' sleeps."""
    sleeps = []
    monkeypatch.setattr(admin.app.state.nodered, "_clock", lambda: time.time() + (4 if sleeps else 0))
    monkeypatch.setattr(surveys_router, "RADAR_TIMEOUT", 0.3)
    monkeypatch.setattr(surveys_router, "sleep", lambda seconds: (sleeps.append(seconds), time.sleep(0.01)))
    return sleeps


def test_two_radars_of_which_one_confirms(admin, not_recorded, monkeypatch):
    """A save that changes both radars' pairs has been confirmed only when both have answered with them."""
    in_use = first_place(admin)
    add_second_radar(admin)
    sleeps = real_wait(admin, monkeypatch)
    sent = [item(RADAR, heading_deg=0, road_angle_deg=20.0), item(SECOND_RADAR, heading_deg=0, road_angle_deg=20.0)]
    answer = saved(admin, in_use, sent)
    assert answer["radar_answered"] is True and sleeps  # both answered, after the first poll
    # the second keeps answering with the angles from before, after the save
    nodered = admin.app.state.nodered
    real = nodered.report

    def second_is_stale():
        found = real()
        entry = found["radars"][SECOND_RADAR[1]]
        entry["info"] = {**entry["info"], "cosine_inbound_deg": 0.0, "cosine_outbound_deg": 0.0,
                         "answered_at": iso(time.time() + 1)}
        return found

    monkeypatch.setattr(nodered, "report", second_is_stale)
    sleeps.clear()
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=25.0),
                                   item(SECOND_RADAR, heading_deg=0, road_angle_deg=25.0)], moved=False)
    assert answer["radar_answered"] is False and len(sleeps) > 1  # it polled until the 0.3 s were up
    assert pair(correction(answer["sensors"])["in_force"]) == (25.0, 25.0)  # the first did answer the new pair
    radars = file_data(admin)["sensors"]["radars"]  # and the save stands for both
    assert [(radars[name]["cosine_inbound_deg"], radars[name]["cosine_outbound_deg"])
            for name in (RADAR[1], SECOND_RADAR[1])] == [(25.0, 25.0)] * 2
    assert of(answer["sensors"], SECOND_RADAR)["correction"]["differs"] is True


def test_an_unreachable_nodered_ends_the_wait_at_once(admin, not_recorded, monkeypatch):
    """Once the file is written, the status call fails as unreachable: no sleep, no second call, however long the
    wait is allowed to be."""
    in_use = first_place(admin)
    monkeypatch.setattr(surveys_router, "RADAR_TIMEOUT", 60.0)

    def never(seconds):
        raise AssertionError("the wait slept")

    monkeypatch.setattr(surveys_router, "sleep", never)
    nodered = admin.app.state.nodered
    real = nodered.report
    after_the_write = []

    def report():
        if keys(admin) == (20.0, 20.0):
            after_the_write.append(1)
            raise NodeRedError("unreachable")
        return real()

    monkeypatch.setattr(nodered, "report", report)
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    assert answer["radar_answered"] is False
    assert len(after_the_write) == 1  # the wait's one call
    assert keys(admin) == (20.0, 20.0) and store(admin, in_use)[RADAR].road_angle_deg == 20.0  # the save stands


def test_an_answer_with_the_angles_from_before_is_not_the_confirmation(admin, not_recorded, radar_time, monkeypatch):
    """A round that was running when the save landed answers after it with the angles from before."""
    in_use = first_place(admin)

    def from_before_for_four_polls(info, _):
        if len(radar_time) >= 4:
            return info
        return {**info, "cosine_inbound_deg": 0.0, "cosine_outbound_deg": 0.0, "answered_at": iso(time.time() + 1)}

    reports(admin, monkeypatch, from_before_for_four_polls)
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    assert answer["radar_answered"] is True and len(radar_time) == 4
    assert correction(answer["sensors"])["differs"] is False
    # with only the answer from before, the radar hasn't confirmed
    monkeypatch.setattr(surveys_router, "RADAR_TIMEOUT", 0.0)
    reports(admin, monkeypatch, lambda info, _: {**info, "answered_at": iso(time.time() + 1)})
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=25.0)], moved=False)
    assert answer["radar_answered"] is False and correction(answer["sensors"])["differs"] is True
    assert keys(admin) == (25.0, 25.0)


def test_a_radar_that_reports_no_angles_confirms_by_answering(admin, not_recorded, radar_time, monkeypatch):
    in_use = first_place(admin)
    reports(admin, monkeypatch, without_angles)
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    assert answer["radar_answered"] is True and len(radar_time) == 3
    assert correction(answer["sensors"])["differs"] is None


@pytest.fixture
def late_radar(monkeypatch):
    """Fake mode's radar in its "late" mode (TM_CONTROL_FAKE_RADAR), with a wait of 0.3 s polled every 0.05 s. Put it
    before `admin` in a test's arguments: the app reads the setting when it is made."""
    monkeypatch.setenv("TM_CONTROL_FAKE_RADAR", "late")
    monkeypatch.setattr(surveys_router, "RADAR_TIMEOUT", 0.3)
    monkeypatch.setattr(surveys_router, "POLL_INTERVAL", 0.05)


def test_a_late_radar_never_answers_a_change_through_the_api(late_radar, admin, not_recorded, monkeypatch):
    in_use = first_place(admin)
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, road_angle_deg=20.0)])
    assert answer["radar_answered"] is False
    found = correction(answer["sensors"])
    assert pair(found["in_force"]) == (0.0, 0.0) and found["differs"] is True  # still what it answered at the start
    assert keys(admin) == (20.0, 20.0)  # the save stands
    monkeypatch.setattr(admin.app.state.nodered, "_clock", lambda: time.time() + 3600)  # an hour on, still unchanged
    found = correction(mounting(admin, in_use)["sensors"])
    assert pair(found["in_force"]) == (0.0, 0.0) and found["differs"] is True


def test_a_save_that_changes_no_pair_does_not_wait(admin, not_recorded, radar_time):
    in_use = first_place(admin)
    answer = fill_camera(admin, in_use)
    assert answer["radar_answered"] is None
    answer = saved(admin, in_use, [item(RADAR, heading_deg=0, height_m=2.0, pitch_deg=10.0, measured="pitch")])
    assert answer["radar_answered"] is None and keys(admin) == (None, None)
    assert radar_time == []


# The radar's aim: records


def test_a_changed_pair_is_audited_once(admin, not_recorded):
    in_use = first_place(admin)
    sent = [item(RADAR, heading_deg=0, road_angle_deg=20.0)]
    saved(admin, in_use, sent)
    saved(admin, in_use, sent)
    found = [detail for action, detail in audit_rows(admin) if action == "survey.radar_cosine"]
    assert found == [f"{in_use} {RADAR[1]} inbound 0.0>20.0 outbound 0.0>20.0"]


def test_a_save_that_starts_a_deployment_makes_the_zones_note_due(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    ZoneNotes(admin.app.state.state).fit("cam", "h")
    saved(admin, in_use, [item(CAMERA, **{**POLE, "heading_deg": 90})], moved=True)
    assert note_due(admin) == 1


def hide_steps(client) -> None:
    assert client.put("/api/v1/status/steps", json={"hidden": True}, headers=ORIGIN).status_code == 200
    assert client.get("/api/v1/status").json()["steps_hidden"] is True


def steps_hidden(client) -> bool:
    return client.get("/api/v1/status").json()["steps_hidden"]


def test_a_save_that_starts_a_deployment_shows_the_setup_steps_again(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    hide_steps(admin)
    saved(admin, in_use, [item(CAMERA, **{**POLE, "heading_deg": 90})], moved=True)
    assert steps_hidden(admin) is False


def test_a_save_expires_the_status_report_after_it_lets_go_of_the_lock(admin, recorded, monkeypatch):
    """expire() waits for a report that is being made, and that report's reconcile waits for the lock a save holds."""
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    app_state = admin.app.state
    held = []
    expire = app_state.status.expire
    monkeypatch.setattr(app_state.status, "expire", lambda: (held.append(app_state.reconcile_lock.locked()), expire()))
    saved(admin, in_use, [item(CAMERA, **{**POLE, "heading_deg": 90})], moved=True)
    assert held == [False]


def test_a_save_that_starts_nothing_leaves_the_setup_steps_hidden(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    hide_steps(admin)
    saved(admin, in_use, [item(CAMERA, **{**POLE, "heading_deg": 90})], moved=False)
    assert steps_hidden(admin) is True


@pytest.mark.parametrize(("moved", "kept"), [(True, False), (False, True)])
def test_only_a_save_that_says_the_unit_moved_forgets_that_the_steps_were_done(admin, recorded, moved, kept):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    state = admin.app.state.state
    setup_marks.settle_done(state, in_use, all_ok=True)
    saved(admin, in_use, [item(CAMERA, **{**POLE, "heading_deg": 90})], moved=moved)
    assert (setup_marks.done_for(state) == in_use) is kept


def test_a_save_that_starts_nothing_and_a_dry_run_leave_the_zones_note(admin, recorded):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    ZoneNotes(admin.app.state.state).fit("cam", "h")
    changed = [item(CAMERA, **{**POLE, "heading_deg": 90})]
    for moved in (True, False):
        assert put(admin, in_use, changed, moved=moved, dry_run=True).status_code == 200
    assert note_due(admin) == 0
    saved(admin, in_use, changed, moved=False)  # measured better: the view is the same, nothing starts
    assert note_due(admin) == 0


def test_the_zones_note_is_due_before_the_file_moves_the_unit(admin, recorded, monkeypatch):
    """The file starts the deployment; a store write that dies after it must not leave a current note."""
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    ZoneNotes(admin.app.state.state).fit("cam", "h")

    def dies(self, *args):
        raise RuntimeError("the store died")

    monkeypatch.setattr(Places, "set_mounting", dies)
    client = TestClient(admin.app, base_url="http://tm-test.local", raise_server_exceptions=False,
                        cookies=dict(admin.cookies))
    changed = [item(CAMERA, **{**POLE, "heading_deg": 90})]
    r = client.put(url(in_use), json={"sensors": changed, "moved": True, "dry_run": False}, headers=ORIGIN)
    assert r.status_code == 500
    assert block(admin, CAMERA)["heading_deg"] == 90  # the file was saved, so the unit moved
    assert note_due(admin) == 1


def test_a_refused_move_leaves_the_zones_note_due(admin, recorded, monkeypatch):
    in_use = first_place(admin)
    fill_camera(admin, in_use)
    ZoneNotes(admin.app.state.state).fit("cam", "h")
    real_save = location_config.NodeRedConfig.save

    def edited_first(self):
        path = admin.app.state.config_path
        path.write_text(path.read_text() + "\n# edited by hand\n")
        return real_save(self)

    monkeypatch.setattr(location_config.NodeRedConfig, "save", edited_first)
    r = put(admin, in_use, [item(CAMERA, **{**POLE, "heading_deg": 90})], moved=True)
    assert r.status_code == 409
    assert note_due(admin) == 1  # costs a re-answer, never a green tick
