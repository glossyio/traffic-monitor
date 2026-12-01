"""The Sharing page's "What is sent": GET /sharing/preview answers the location parts of the upload for a choice not
yet saved, for the place the file names, from the rows the database holds (read from Node-RED).

claimed_client runs in fake mode: its Node-RED is fake.FakeNodeRed, whose rows the tests set by hand, for a place at
the docs' point with one camera (the fixture's `picam_h265`, enabled) and its radar. The upload goes over https unless a
test says otherwise (the fixture's file says http). The answer holds coordinates: admins only, never kept, audited, or logged.
script/tests/test_node_red_flows.py holds the answer to what the upload gate sends.
"""

import json
import logging
import re
import sqlite3

import pytest

from tm_control.adapters.nodered import NodeRedError
from tm_control.core.auth import Users
from tm_control.modules.location import reconcile
from tm_control.modules.location.config import ConfigError
from tm_control.modules.location.router import NODERED_MESSAGES

BASE = "http://tm-test.local"
ORIGIN = {"Origin": BASE}
ADMIN = ("admin", "correct horse 1")
VIEWER = ("viewer", "viewer pass 1")
URL = "/api/v1/sharing/preview"
CAMERA = "picam_h265"  # the fixture file's enabled camera
RADAR = "TM_RADAR_SERIAL_PORT_00"  # and its enabled radar


@pytest.fixture
def admin(claimed_client, login):
    login(claimed_client, *ADMIN)
    set_protocol(claimed_client, "https")
    return claimed_client


def set_protocol(client, protocol: str) -> None:
    """The file's upload protocol, as an operator would edit it; the store follows on the next request."""
    path = client.app.state.config_path
    path.write_text(re.sub(r"protocol: https?\n", f"protocol: {protocol}\n", path.read_text(), count=1))
    client.get("/api/v1/surveys")


def audit_rows(client) -> list[tuple]:
    with sqlite3.connect(client.app.state.state.path) as con:
        return con.execute("SELECT action, detail FROM audit ORDER BY id").fetchall()


def consent_rows(client) -> int:
    with sqlite3.connect(client.app.state.state.path) as con:
        return con.execute("SELECT count(*) FROM sharing_consents").fetchone()[0]


def locate_in_use(client) -> str:
    """The place in use, at the docs' example point."""
    in_use = client.get("/api/v1/surveys").json()["in_use"]
    r = client.post(f"/api/v1/surveys/{in_use}/location", json={"lat": 45.52252, "lon": -122.6912}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    return in_use


def hold(client, survey_id, *rows):
    """The deployment rows the fake database holds for the place, each (sensorName, lat, lon, location_precision,
    ended); the fake's own rows are replaced. A radar's name gives it the type `radars`."""
    nodered = client.app.state.nodered
    nodered.rows[:] = []
    for number, (name, lat, lon, precision, ended) in enumerate(rows, 1):
        nodered.rows.append({
            "id": f"{number}-{survey_id}-d", "entryStartDateTime": number, "entryEndDateTime": 100 if ended else None,
            "lat": lat, "lon": lon, "location_precision": precision, "survey_id": survey_id,
            "sensorType": "radars" if name == RADAR else "cameras", "sensorName": name,
        })


def one_camera(client, lat=45.52, lon=-122.69, precision=2):
    in_use = locate_in_use(client)
    hold(client, in_use, (CAMERA, lat, lon, precision, False))
    return in_use


def preview_of(client, location, size=None):
    params = {"location": location, **({} if size is None else {"size": size})}
    r = client.get(URL, params=params)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()


def row(lat, lon):
    return {"lat": lat, "lon": lon}


def top(survey_id):
    return {"survey_id": survey_id}


@pytest.mark.parametrize("location, size, rows, beside", [
    ("none", None, row(None, None), {}),
    ("approximate", 4, row(45.52, -122.69),
     {"approximate_location": {"lat": 45.5225, "lon": -122.6925, "radius_m": 340}}),
    ("approximate", 8, row(45.52, -122.69),
     {"approximate_location": {"lat": 45.52, "lon": -122.69, "radius_m": 680}}),
    ("approximate", 32, row(None, None),
     {"approximate_location": {"lat": 45.535, "lon": -122.695, "radius_m": 2719}}),
    ("exact", None, row(45.52, -122.69), {"exact_location": {"lat": 45.52252, "lon": -122.6912}}),
])
def test_the_preview_shows_each_choice(admin, location, size, rows, beside):
    in_use = one_camera(admin)
    expected = {"deployments": {CAMERA: rows, "deploymentTopLevel": top(in_use)}}
    for key, value in beside.items():
        expected[key] = {"survey_id": in_use, **value}
    assert preview_of(admin, location, size) == {"has_location": True, "payload": expected}


@pytest.mark.parametrize("stored, expected", [
    pytest.param((45.5, -122.7, 1), row(45.5, -122.7), id="stored-at-one-place"),
    pytest.param((None, None, None), row(None, None), id="stored-with-no-location"),
    pytest.param((45.52, -122.69, None), row(None, None), id="no-precision"),
    pytest.param((45.52252, -122.6912, 3), row(45.52, -122.69), id="never-past-two-places"),
])
def test_the_preview_shows_a_row_as_it_was_stored(admin, stored, expected):
    in_use = one_camera(admin, *stored)  # the place has a location whatever the row holds
    shown = preview_of(admin, "approximate", 8)["payload"]
    assert shown["deployments"] == {CAMERA: expected, "deploymentTopLevel": top(in_use)}
    assert shown["approximate_location"]["radius_m"] == 680


def test_the_preview_shows_the_newest_open_row_of_each_sensor(admin):
    in_use = locate_in_use(admin)
    hold(admin, in_use,
         (CAMERA, 45.5, -122.7, 1, True), (CAMERA, 45.52, -122.69, 2, False), (RADAR, 45.52, -122.69, 2, False),
         ("side", 45.5, -122.7, 1, True))
    shown = preview_of(admin, "exact")["payload"]["deployments"]
    assert shown == {CAMERA: row(45.52, -122.69), RADAR: row(45.52, -122.69), "deploymentTopLevel": top(in_use)}


def test_the_preview_leaves_out_the_open_row_of_a_sensor_that_is_off(admin):
    """The attribute carries the deployment engine's currentDeployment: a row for each enabled sensor only, so a sensor
    that is off, or has left the file, keeps an open row in the database and sends nothing."""
    in_use = locate_in_use(admin)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace("    radars:\n", "        side_st:\n            enabled: false\n\n    radars:\n", 1))
    admin.get("/api/v1/surveys")
    hold(admin, in_use, (CAMERA, 45.52, -122.69, 2, False), ("side_st", 45.52, -122.69, 2, False))
    shown = preview_of(admin, "approximate", 8)["payload"]["deployments"]
    assert shown == {CAMERA: row(45.52, -122.69), "deploymentTopLevel": top(in_use)}


@pytest.mark.parametrize("protocol", ["http", "https"])
def test_the_preview_shows_the_exact_location_only_over_https(admin, protocol):
    """A unit whose exact choice is in force while its upload is http can still leave it, and the gate withholds the
    exact location over http: the rows go as stored and no `exact_location` is shown."""
    in_use = one_camera(admin)
    set_protocol(admin, protocol)
    hold(admin, in_use, (CAMERA, 45.52, -122.69, 2, False))
    shown = preview_of(admin, "exact")
    assert shown["payload"]["deployments"] == {CAMERA: row(45.52, -122.69), "deploymentTopLevel": top(in_use)}
    assert ("exact_location" in shown["payload"]) == (protocol == "https")
    assert shown["has_location"] is True


@pytest.mark.parametrize("saved, asked", [("http", "https"), ("https", "http")])
def test_the_protocol_asked_for_decides_the_exact_location_over_the_files(admin, saved, asked):
    """The form asks for its own server's protocol, which may not be saved yet."""
    in_use = one_camera(admin)
    set_protocol(admin, saved)
    hold(admin, in_use, (CAMERA, 45.52, -122.69, 2, False))
    r = admin.get(URL, params={"location": "exact", "protocol": asked})
    assert r.status_code == 200
    assert ("exact_location" in r.json()["payload"]) == (asked == "https")
    # Without it, the file's protocol decides, as before
    assert ("exact_location" in preview_of(admin, "exact")["payload"]) == (saved == "https")


@pytest.mark.parametrize("protocol", ["ftp", "HTTPS", ""])
def test_the_preview_refuses_a_protocol_it_does_not_know(admin, protocol):
    assert admin.get(URL, params={"location": "exact", "protocol": protocol}).status_code == 422


@pytest.mark.parametrize("location, size", [("none", None), ("approximate", 4), ("approximate", 32), ("exact", None)])
def test_the_preview_says_when_the_place_has_no_location(admin, location, size):
    in_use = admin.get("/api/v1/surveys").json()["in_use"]
    path = admin.app.state.config_path  # the point is taken out of the file and of the store, as by hand
    path.write_text(path.read_text().replace("lat: 45.0\n", "lat:\n", 1).replace("lon: -122.0\n", "lon:\n", 1))
    with sqlite3.connect(admin.app.state.state.path) as con:
        con.execute("UPDATE surveys SET lat = NULL, lon = NULL WHERE id = ?", (in_use,))
    admin.get("/api/v1/surveys")
    assert "lat: 45" not in path.read_text()
    hold(admin, in_use, (CAMERA, None, None, None, False))
    assert preview_of(admin, location, size) == {
        "has_location": False,
        "payload": {"deployments": {CAMERA: row(None, None), "deploymentTopLevel": top(in_use)}},
    }


@pytest.mark.parametrize("location, size", [("none", None), ("approximate", 8), ("exact", None)])
def test_the_preview_with_no_open_row_names_the_survey_alone(admin, location, size):
    in_use = locate_in_use(admin)
    hold(admin, in_use, (CAMERA, 45.5, -122.7, 1, True))  # only a row with an end
    shown = preview_of(admin, location, size)
    assert shown["payload"]["deployments"] == {"deploymentTopLevel": top(in_use)}
    assert shown["has_location"] is True


@pytest.mark.parametrize("location, size", [("none", None), ("approximate", 4), ("exact", None)])
def test_the_preview_with_no_place_in_the_file(admin, monkeypatch, location, size):
    path = admin.app.state.config_path  # the reconcile would name a place again: it is left out here
    monkeypatch.setattr(reconcile, "ensure", lambda *args, **kwargs: None)
    path.write_text("\n".join(line for line in path.read_text().split("\n") if "survey_id" not in line))
    assert preview_of(admin, location, size)["payload"] == {"deployments": {"deploymentTopLevel": top("")}}


def test_the_preview_is_for_admins_and_is_not_kept(claimed_client, login):
    params = {"location": "exact"}
    assert claimed_client.get(URL, params=params).status_code == 401
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    assert claimed_client.get(URL, params=params).status_code == 403
    login(claimed_client, *ADMIN)
    audit, consents = audit_rows(claimed_client), consent_rows(claimed_client)
    r = claimed_client.get(URL, params=params)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert audit_rows(claimed_client) == audit and consent_rows(claimed_client) == consents


@pytest.mark.parametrize("params", [
    {"location": "street"}, {"location": "approximate", "size": 3}, {"location": "approximate", "size": "08"},
    {"location": "approximate", "size": "8.0"}, {},
])
def test_the_preview_refuses_a_choice_it_does_not_know(admin, params):
    assert admin.get(URL, params=params).status_code == 422


@pytest.mark.parametrize("error", [NodeRedError("unreachable"), NodeRedError("refused", 401)])
def test_the_preview_says_so_when_node_red_does_not_answer(admin, monkeypatch, error):
    locate_in_use(admin)

    def failing(*args):
        raise error

    monkeypatch.setattr(admin.app.state.nodered, "deployments", failing)
    r = admin.get(URL, params={"location": "approximate"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "nodered_error"
    assert r.json()["error"]["message"] == NODERED_MESSAGES[error.code]
    assert "45." not in r.text and "122." not in r.text


@pytest.mark.parametrize("code, status, error", [("changed", 409, "config_changed"), ("write_failed", 500, "config_error")])
def test_the_preview_answers_a_config_that_cannot_be_saved_as_the_other_routes_do(admin, monkeypatch, code, status, error):
    def refused(*args, **kwargs):
        raise ConfigError(code)

    monkeypatch.setattr(reconcile, "ensure", refused)
    page = admin.get("/api/v1/surveys")
    answer = admin.get(URL, params={"location": "none"})
    assert (answer.status_code, answer.json()) == (status, page.json())
    assert page.json()["error"]["code"] == error


def test_no_coordinate_reaches_a_log_line(admin, caplog):
    one_camera(admin)
    with caplog.at_level(logging.DEBUG):
        preview_of(admin, "exact")
    assert "45.5" not in caplog.text and "122.69" not in caplog.text


def test_the_preview_reads_the_place_after_the_reconcile(admin):
    in_use = admin.get("/api/v1/surveys").json()["in_use"]
    hold(admin, in_use, (CAMERA, 45.52, -122.69, 2, False))
    path = admin.app.state.config_path  # the file's point is edited by hand, after the store read it
    path.write_text(path.read_text().replace("lat: 45.0\n", "lat: 45.52252\n", 1)
                    .replace("lon: -122.0\n", "lon: -122.6912\n", 1))
    shown = preview_of(admin, "exact")["payload"]
    assert shown["exact_location"] == {"survey_id": in_use, "lat": 45.52252, "lon": -122.6912}
    assert json.dumps(shown)  # plain JSON
