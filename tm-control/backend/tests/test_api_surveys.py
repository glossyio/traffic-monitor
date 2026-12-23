"""The Location page's API: /api/v1/surveys (places, deploy, corrections, CSV import).

claimed_client runs in fake mode: its config.yml is the seeded copy of fixtures/node_red_config_ok.yml (45.0, -122.0,
a camera and a radar facing 0, no survey_id), and its Node-RED is fake.FakeNodeRed, which runs the deployment
engine's rules in memory. Nothing here logs or audits a coordinate or a description
(test_no_coordinate_in_any_log_line).
"""

import dataclasses
import errno
import importlib
import logging
import sqlite3

import pytest
from ruamel.yaml import YAML

from tm_control.adapters.nodered import NodeRedError
from tm_control.core.auth import Users
from tm_control.core.manifest import MapInfo
from tm_control.core.secrets import THINGSBOARD_ACCESS_TOKEN
from tm_control.modules.location import region as region_module
from tm_control.modules.location import setup_marks
from tm_control.modules.location import square
from tm_control.modules.location.mounting import AIM_FIELDS, COSINE_KEYS
from tm_control.modules.location.config import NodeRedConfig
from tm_control.modules.location.places import MapDisplay, Places
from tm_control.modules.location.setup_marks import ZoneNotes
from tm_control.modules.pictures.store import Pictures
from tm_control.modules.pictures.takes import Takes
from tm_control.modules.sharing import follow
from tm_control.modules.sharing.consents import MAINTAINER

BASE = "http://tm-test.local"
ORIGIN = {"Origin": BASE}
JSON_HEADERS = {**ORIGIN, "Content-Type": "application/json"}  # the cross-site check wants JSON on every non-GET
ADMIN = ("admin", "correct horse 1")
VIEWER = ("viewer", "viewer pass 1")
CAMERA = ("cameras", "picam_h265")
RADAR = ("radars", "TM_RADAR_SERIAL_PORT_00")
MAIN_ST = "Main St by the school"
# The module, not the APIRouter the package's __init__ binds to the same name.
surveys_router = importlib.import_module("tm_control.modules.location.router")


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Deploy polls Node-RED for up to 20 s, and a mounting save that changed a radar's angles polls for the radar's
    answer as long; the fake applies a write at once, so a test never needs to wait (a test of the radar's answer turns
    its own wait on)."""
    monkeypatch.setattr(surveys_router, "POLL_INTERVAL", 0.0)
    monkeypatch.setattr(surveys_router, "DEPLOY_TIMEOUT", 0.0)
    monkeypatch.setattr(surveys_router, "RADAR_TIMEOUT", 0.0)


@pytest.fixture(autouse=True)
def zone_table(monkeypatch, tmp_path):
    """The time-zone tables the region is read from: small ones of our own, not the machine's tzdata."""
    path = tmp_path / "zone1970.tab"
    path.write_text(
        "US\t+340308-1181434\tAmerica/Los_Angeles\tPacific\nGB,GG,IM,JE\t+513030-0000731\tEurope/London\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(region_module, "ZONE_TAB", path)
    all_zones = tmp_path / "zone.tab"
    all_zones.write_text("NL\t+5222+00454\tEurope/Amsterdam\n", encoding="utf-8")
    monkeypatch.setattr(region_module, "ZONE_TAB_ALL", all_zones)


@pytest.fixture
def admin(claimed_client, login):
    login(claimed_client, *ADMIN)
    return claimed_client


def places(client) -> dict:
    r = client.get("/api/v1/surveys")
    assert r.status_code == 200, r.text
    return r.json()


def survey(state: dict, survey_id: str) -> dict:
    return next(s for s in state["surveys"] if s["id"] == survey_id)


def file_data(client) -> dict:
    return YAML(typ="safe", pure=True).load(client.app.state.config_path.read_text())


def backups(client) -> list:
    path = client.app.state.config_path
    return sorted(p.name for p in path.parent.glob(f"{path.name}.*.bak"))


def heading(sensor, value):
    return {"sensor_type": sensor[0], "sensor_name": sensor[1], "heading_deg": value}


def create(client, description=MAIN_ST, lat=45.52252, lon=-122.6912, headings=(), **zone):
    r = client.post(
        "/api/v1/surveys",
        json={"description": description, "lat": lat, "lon": lon, "headings": list(headings), **zone},
        headers=ORIGIN,
    )
    assert r.status_code == 201, r.text
    return r.json()


def deploy(client, survey_id, headings=()):
    r = client.post(f"/api/v1/surveys/{survey_id}/deploy", json={"headings": list(headings)}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    return r.json()


def rows(client, survey_id):
    r = client.get(f"/api/v1/surveys/{survey_id}/deployments")
    assert r.status_code == 200, r.text
    return r.json()["deployments"]


def first_place(client) -> str:
    state = places(client)
    assert state["in_use"] is not None
    return state["in_use"]


def audit_rows(client):
    with sqlite3.connect(client.app.state.state.path) as con:
        return con.execute("SELECT action, detail FROM audit WHERE action LIKE 'survey.%' ORDER BY id").fetchall()


def test_surveys_needs_an_admin(claimed_client, login):
    assert claimed_client.get("/api/v1/surveys").status_code == 401
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    assert claimed_client.get("/api/v1/surveys").status_code == 403
    r = claimed_client.post("/api/v1/surveys", json={"headings": []}, headers=ORIGIN)
    assert r.status_code == 403
    assert claimed_client.get("/api/v1/surveys/00000000-si/deployments").status_code == 403


def all_audit_rows(client):
    with sqlite3.connect(client.app.state.state.path) as con:
        return con.execute("SELECT action, detail FROM audit ORDER BY id").fetchall()


def test_places_state_has_no_precision(admin):
    state = places(admin)
    assert "precision" not in state
    assert all("precision" not in key.replace("location_precision", "") for key in state)


def test_the_precision_route_is_gone(admin):
    """Nothing is registered at /surveys/precision: the path falls to /surveys/{survey_id}, which takes no PUT, so the
    answer is 405 (not a 404 from no route, and not a 200 from a handler)."""
    first_place(admin)
    before = all_audit_rows(admin)
    config = admin.app.state.config_path.read_text()
    r = admin.put("/api/v1/surveys/precision", json={"precision": "none"}, headers=ORIGIN)
    assert r.status_code == 405
    assert all_audit_rows(admin) == before
    assert admin.app.state.config_path.read_text() == config
    assert "precision" not in places(admin)


def test_a_places_stored_location_is_two_places(admin):
    first_place(admin)
    place = create(admin, lat=45.52252, lon=-122.6912)
    assert (place["stored_lat"], place["stored_lon"]) == (45.52, -122.69)
    listed = survey(places(admin), place["id"])
    assert (listed["lat"], listed["lon"]) == (45.52252, -122.6912)  # the exact point stays in the places store
    assert (listed["stored_lat"], listed["stored_lon"]) == (45.52, -122.69)
    nowhere = create(admin, description="Nowhere", lat=None, lon=None)
    assert (nowhere["stored_lat"], nowhere["stored_lon"]) == (None, None)


def test_claim_created_the_first_place_from_the_fixture(admin):
    state = places(admin)
    assert state["reconcile"] == "done"
    assert state["nodered"] is True
    assert state["sharing"] == {"kind": "none", "target": "maintainer", "size": None}
    assert state["sensors"] == [heading(CAMERA, 0), heading(RADAR, 0)]
    assert len(state["surveys"]) == 1
    place = state["surveys"][0]
    assert place["id"] == state["in_use"]
    assert place["status"] == "in_use"
    assert place["source"] == "imported_config"
    assert (place["lat"], place["lon"]) == (45.0, -122.0)
    assert (place["stored_lat"], place["stored_lon"]) == (45.0, -122.0)
    assert place["imported"] is False
    # The fake engine adopted the two open rows it started with, so the place has them and nothing is unassigned.
    assert place["open_count"] == 2 and place["deployment_count"] == 2
    assert isinstance(place["first_used"], int)
    assert state["unassigned"] is None
    assert file_data(admin)["deployment"]["survey_id"] == place["id"]


STYLE = "https://tiles.openfreemap.org/styles/liberty"
LOS_ANGELES = {"lat": 34.05, "lon": -118.24}  # fake mode's time zone and Wi-Fi country (US), as the table has them
SOURCES = {"style_url": STYLE, "region": LOS_ANGELES}


def map_style(client, style):
    """Swap the manifest's map section, as a device installed with other settings would have it."""
    manifest = client.app.state.manifest
    client.app.state.manifest = manifest.model_copy(update={"map": MapInfo(style)})


def test_places_name_the_map_sources(admin):
    assert places(admin)["map"] == SOURCES


@pytest.mark.parametrize("style", ["", "http://tiles.example.invalid/style", "ftp://x"])
def test_a_map_source_that_is_not_https_is_off(admin, style):
    map_style(admin, style)
    assert places(admin)["map"] == {"style_url": None, "region": None}


def test_no_map_means_no_region(admin):
    map_style(admin, "")
    assert places(admin)["map"]["region"] is None


@pytest.mark.parametrize("country", ["", None, "GB"])
def test_a_country_that_is_not_the_zones_gives_no_region(admin, country):
    admin.app.state.fake_network.country = country
    assert places(admin)["map"]["region"] is None


def test_a_zone_the_table_lacks_gives_no_region(admin):
    admin.app.state.fake_clock.timezone = "Etc/UTC"
    assert places(admin)["map"]["region"] is None


def test_a_zone_only_the_second_table_lists_gives_its_region(admin):
    admin.app.state.fake_clock.timezone = "Europe/Amsterdam"
    admin.app.state.fake_network.country = "NL"
    assert places(admin)["map"]["region"] == {"lat": 52.37, "lon": 4.9}


def share(client, **changes):
    """Save the Sharing page for the maintainer's server (the fixture's) with the upload on."""
    from tm_control.core.secrets import THINGSBOARD_ACCESS_TOKEN

    client.app.state.secrets.entered[THINGSBOARD_ACCESS_TOKEN] = "tb-placeholder-0001"
    choice = {
        "target": "maintainer", "enabled": True, "location": "approximate", "size": 8, "public_map": False,
        "notice_version": client.app.state.notice.version, **changes,
    }
    r = client.put("/api/v1/sharing", json=choice, headers=ORIGIN)
    assert r.status_code == 200, r.text


@pytest.mark.parametrize(("changes", "expected"), [
    ({"enabled": False}, {"kind": "none", "target": "maintainer", "size": None}),
    ({"location": "none"}, {"kind": "no_location", "target": "maintainer", "size": None}),
    ({"location": "approximate", "size": 8}, {"kind": "approximate", "target": "maintainer", "size": 8}),
    ({"location": "approximate", "size": 2}, {"kind": "approximate", "target": "maintainer", "size": 2}),
    ({"location": "approximate", "size": 32}, {"kind": "approximate", "target": "maintainer", "size": 32}),
    ({"location": "exact"}, {"kind": "exact", "target": "maintainer", "size": None}),
])
def test_places_say_what_the_upload_sends(admin, changes, expected):
    assert places(admin)["sharing"]["kind"] == "none"
    share(admin, **changes)
    assert places(admin)["sharing"] == expected


def test_places_say_which_server_an_own_one_is(admin):
    share(admin, target="own", host="other.example.invalid", location="approximate", size=4)
    assert places(admin)["sharing"] == {"kind": "approximate", "target": "own", "size": 4}


def test_a_place_carries_the_widths_for_its_latitude(admin):
    first_place(admin)
    place = create(admin, lat=45.52252, lon=-122.6912)
    listed = survey(places(admin), place["id"])
    assert listed["areas"] == [
        {"size": 1, "across_m": 170}, {"size": 2, "across_m": 340}, {"size": 4, "across_m": 680},
        {"size": 8, "across_m": 1360}, {"size": 32, "across_m": 5438},
    ]
    nowhere = create(admin, description="Nowhere", lat=None, lon=None)
    assert survey(places(admin), nowhere["id"])["areas"] == []


def test_a_deploy_writes_the_new_places_area_in_the_same_save(admin):
    """Review focus 2: the area that leaves with the new place's rows is the new place's, never the old one's beside
    the new place's survey id. The file is read straight after the deploy, before any other request follows it."""
    share(admin, location="approximate", size=4)
    first_place(admin)
    found = square.area(45.0, -122.0, 4)
    place = create(admin, "Elsewhere", lat=45.0, lon=-122.0)
    deploy(admin, place["id"])
    sharing = file_data(admin)["sharing"]
    assert sharing["location"] == "approximate"
    assert sharing["approximate_location"] == {
        "survey_id": place["id"], "lat": found.lat, "lon": found.lon, "radius_m": found.radius_m,
    }
    # A move to a place with a different point has its own area at once
    other = create(admin, "Across town", lat=45.52252, lon=-122.6912)
    moved = square.area(45.52252, -122.6912, 4)
    deploy(admin, other["id"])
    sharing = file_data(admin)["sharing"]
    assert sharing["approximate_location"] == {
        "survey_id": other["id"], "lat": moved.lat, "lon": moved.lon, "radius_m": moved.radius_m,
    }
    # A place with no point leaves no area at all
    nowhere = create(admin, "Nowhere", lat=None, lon=None)
    deploy(admin, nowhere["id"])
    assert file_data(admin)["sharing"]["approximate_location"] is None


def test_a_location_correction_moves_the_area_in_the_same_save(admin):
    share(admin, location="approximate", size=4)
    place = first_place(admin)
    r = admin.post(
        f"/api/v1/surveys/{place}/location", json={"lat": 45.52252, "lon": -122.6912, "reason": "Typo"},
        headers=ORIGIN,
    )
    assert r.status_code == 200, r.text
    moved = square.area(45.52252, -122.6912, 4)
    assert file_data(admin)["sharing"]["approximate_location"] == {
        "survey_id": place, "lat": moved.lat, "lon": moved.lon, "radius_m": moved.radius_m,
    }


def test_a_deploy_on_a_unit_that_does_not_share_writes_no_block(admin):
    first_place(admin)
    assert "sharing" not in file_data(admin)
    place = create(admin, "Elsewhere", lat=45.0, lon=-122.0)
    deploy(admin, place["id"])
    assert "sharing" not in file_data(admin)


def test_a_deploy_with_the_upload_off_writes_no_area(admin):
    share(admin, location="approximate", size=4)
    share(admin, enabled=False)
    first_place(admin)
    place = create(admin, "Elsewhere", lat=45.0, lon=-122.0)
    deploy(admin, place["id"])
    sharing = file_data(admin)["sharing"]
    assert sharing["approximate_location"] is None
    assert sharing["location"] == "approximate" and sharing["rounded_rows"] is True


def test_create_a_planned_place_and_list_order(admin):
    in_use = first_place(admin)
    first = create(admin, "First planned", headings=[heading(CAMERA, 90)])
    second = create(admin, None, None, None)
    assert first["status"] == "planned" and first["source"] == "ui"
    assert first["headings"] == [heading(CAMERA, 90)]
    assert (first["stored_lat"], first["stored_lon"]) == (45.52, -122.69)
    assert first["deployment_count"] == 0 and first["first_used"] is None
    assert second["lat"] is None and second["stored_lat"] is None and second["description"] is None
    listed = [s["id"] for s in places(admin)["surveys"]]
    # In use first, then the planned ones (newest first, but both were made within the same second)
    assert listed[0] == in_use and set(listed[1:]) == {first["id"], second["id"]}
    assert ("survey.create", first["id"]) in audit_rows(admin)


def test_create_refuses_a_bad_pair(admin):
    r = admin.post("/api/v1/surveys", json={"lat": 91, "lon": -122.0, "headings": []}, headers=ORIGIN)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation"
    assert "lat" in r.json()["error"]["message"]
    r = admin.post("/api/v1/surveys", json={"lat": 45.0, "headings": []}, headers=ORIGIN)
    assert r.status_code == 422
    r = admin.post("/api/v1/surveys", json={"headings": [heading(CAMERA, 360)]}, headers=ORIGIN)
    assert r.status_code == 422
    assert r.json()["error"]["message"] == "A heading is a whole number from 0 to 359, or blank."
    assert r.json()["error"]["detail"] == {"field": "headings"}
    r = admin.post("/api/v1/surveys", json={"description": "x" * 201, "headings": []}, headers=ORIGIN)
    assert r.status_code == 422
    assert len(places(admin)["surveys"]) == 1


def test_create_quantises_to_five_places(admin):
    place = create(admin, lat="45.522525", lon=-122.6912)
    assert place["lat"] == 45.52253


def test_patch_edits_only_a_planned_place(admin):
    in_use = first_place(admin)
    planned = create(admin)
    r = admin.patch(
        f"/api/v1/surveys/{planned['id']}",
        json={"description": "Renamed", "lat": None, "lon": None, "headings": [heading(RADAR, 180)]},
        headers=ORIGIN,
    )
    assert r.status_code == 200, r.text
    assert r.json()["description"] == "Renamed" and r.json()["lat"] is None
    assert r.json()["headings"] == [heading(RADAR, 180)]
    r = admin.patch(f"/api/v1/surveys/{in_use}", json={"headings": []}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_planned"
    assert admin.patch("/api/v1/surveys/0000000g-si", json={"headings": []}, headers=ORIGIN).status_code == 404
    assert admin.patch("/api/v1/surveys/00000000-si", json={"headings": []}, headers=ORIGIN).status_code == 404


def test_deploy_writes_the_file_and_starts_deployments(admin):
    old = first_place(admin)
    place = create(admin, headings=[heading(CAMERA, 90)])
    result = deploy(admin, place["id"])
    assert result["reloaded"] is True
    started = result["deployments"]
    assert len(started) == 2
    assert all(row["started"] >= result["deployed_at"] and row["ended"] is None for row in started)
    by_sensor = {(row["sensor_type"], row["sensor_name"]): row for row in started}
    assert by_sensor[CAMERA]["heading_deg"] == 90 and by_sensor[RADAR]["heading_deg"] == 0
    assert all(row["lat"] == 45.52 and row["lon"] == -122.69 and row["location_precision"] == 2 for row in started)
    assert {row["id"] for row in rows(admin, place["id"])} == set(by_sensor[s]["id"] for s in (CAMERA, RADAR))

    data = file_data(admin)
    assert data["deployment"]["survey_id"] == place["id"]
    assert (data["deployment"]["lat"], data["deployment"]["lon"]) == (45.52252, -122.6912)
    assert data["sensors"]["cameras"]["picam_h265"]["deployment"]["heading_deg"] == 90
    assert data["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["deployment"]["heading_deg"] == 0
    assert data["deployment"]["heading_deg"] == 0  # the top-level default stays

    state = places(admin)
    assert state["in_use"] == place["id"]
    assert survey(state, old)["status"] == "used"
    assert survey(state, old)["open_count"] == 0 and survey(state, old)["last_used"] is not None
    assert survey(state, place["id"])["headings"] == [heading(CAMERA, 90), heading(RADAR, 0)]
    assert ("survey.deploy", place["id"]) in audit_rows(admin)


def test_deploy_body_headings_win_and_are_checked(admin):
    first_place(admin)
    place = create(admin, headings=[heading(CAMERA, 90)])
    r = admin.post(
        f"/api/v1/surveys/{place['id']}/deploy",
        json={"headings": [heading(("cameras", "not_in_the_file"), 0)]},
        headers=ORIGIN,
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation"
    r = admin.post(f"/api/v1/surveys/{place['id']}/deploy", json={"headings": [heading(CAMERA, -1)]}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["error"]["detail"] == {"field": "headings"}
    assert file_data(admin)["deployment"]["survey_id"] != place["id"]

    result = deploy(admin, place["id"], [heading(CAMERA, 225), heading(RADAR, None)])
    by_sensor = {(row["sensor_type"], row["sensor_name"]): row["heading_deg"] for row in result["deployments"]}
    assert by_sensor == {CAMERA: 225, RADAR: None}
    assert file_data(admin)["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["deployment"]["heading_deg"] is None


def test_deploy_with_blank_headings_adds_no_block_to_the_sensors(admin):
    first_place(admin)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace("heading_deg: 0", "heading_deg:", 1))
    places(admin)
    place = create(admin, headings=[])
    deploy(admin, place["id"])
    sensors = file_data(admin)["sensors"]
    assert "deployment" not in sensors["cameras"]["picam_h265"]
    assert "deployment" not in sensors["radars"]["TM_RADAR_SERIAL_PORT_00"]
    assert file_data(admin)["deployment"]["survey_id"] == place["id"]


def test_deploy_the_same_place_again_changes_nothing(admin):
    place = create(admin, headings=[heading(CAMERA, 90)])
    first = deploy(admin, place["id"])
    before = backups(admin)
    again = deploy(admin, place["id"])
    assert again["reloaded"] is True
    assert {row["id"] for row in again["deployments"]} == {row["id"] for row in first["deployments"]}
    assert backups(admin) == before


def test_deploy_without_nodered_says_not_reloaded(admin, monkeypatch):
    place = create(admin)
    nodered = admin.app.state.nodered

    def unreachable(survey_id):
        raise NodeRedError("unreachable")

    monkeypatch.setattr(nodered, "deployments", unreachable)
    r = admin.post(f"/api/v1/surveys/{place['id']}/deploy", json={"headings": []}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert r.json()["reloaded"] is False
    assert r.json()["deployments"] == []
    assert file_data(admin)["deployment"]["survey_id"] == place["id"]


def test_deploy_waits_for_the_rows(admin, monkeypatch):
    """Rows that appear on the third poll are waited for; the poll sleeps between asks."""
    monkeypatch.setattr(surveys_router, "DEPLOY_TIMEOUT", 60.0)
    first_place(admin)
    place = create(admin)
    nodered = admin.app.state.nodered
    real = nodered.deployments
    asked, slept = [], []

    def late(survey_id):
        asked.append(survey_id)
        return real(survey_id) if len(asked) >= 3 else []

    monkeypatch.setattr(nodered, "deployments", late)
    monkeypatch.setattr(surveys_router, "sleep", slept.append)
    result = deploy(admin, place["id"])
    assert result["reloaded"] is True and len(result["deployments"]) == 2
    assert len(asked) == 3 and len(slept) == 2


def test_deploy_before_any_survey_counts_the_adopted_rows(admin):
    """Before reconcile has written a survey id (Node-RED was down then), the open rows have none; deploying makes
    Node-RED adopt them (same heading), so they keep their start and still count as reloaded."""
    started = {row["id"] for row in admin.app.state.nodered.rows}
    place = Places(admin.app.state.state).create(
        "0123abcd-si", None, 45.52252, -122.6912, [], "ui", "planned", None
    )
    result = deploy(admin, place.id)
    assert result["reloaded"] is True
    assert {row["id"] for row in result["deployments"]} == started


def test_deploy_unknown_place_is_404(admin):
    assert admin.post("/api/v1/surveys/00000000-si/deploy", json={"headings": []}, headers=ORIGIN).status_code == 404


def test_correct_location_rounds_the_rows_and_records_it(admin):
    in_use = first_place(admin)
    r = admin.post(
        f"/api/v1/surveys/{in_use}/location",
        json={"lat": 45.52252, "lon": -122.6912, "reason": "Measured on site"},
        headers=ORIGIN,
    )
    assert r.status_code == 200, r.text
    assert (r.json()["lat"], r.json()["lon"]) == (45.52252, -122.6912)
    assert all((row["lat"], row["lon"]) == (45.52, -122.69) for row in rows(admin, in_use))
    data = file_data(admin)["deployment"]
    assert (data["lat"], data["lon"]) == (45.52252, -122.6912)
    places_store = Places(admin.app.state.state)
    with sqlite3.connect(places_store.state.path) as con:
        found = con.execute("SELECT field, old_value, new_value, reason, source FROM survey_corrections").fetchall()
    assert found == [("location", "45.0,-122.0", "45.52252,-122.6912", "Measured on site", "ui")]
    # The follow step sees the file and the store agree: no correction of its own.
    places(admin)
    with sqlite3.connect(places_store.state.path) as con:
        assert con.execute("SELECT COUNT(*) FROM survey_corrections").fetchone()[0] == 1
    assert ("survey.correct_location", in_use) in audit_rows(admin)

    planned = create(admin)
    r = admin.post(f"/api/v1/surveys/{planned['id']}/location", json={"lat": 45.0, "lon": -122.0}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_used"


def test_correct_location_of_a_used_place_leaves_the_file(admin):
    old = first_place(admin)
    place = create(admin)
    deploy(admin, place["id"])
    r = admin.post(f"/api/v1/surveys/{old}/location", json={"lat": 45.52252, "lon": -122.6912}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert all((row["lat"], row["lon"]) == (45.52, -122.69) for row in rows(admin, old))
    assert file_data(admin)["deployment"]["survey_id"] == place["id"]


def test_correct_location_nodered_failure_is_502_and_keeps_the_change(admin, monkeypatch):
    in_use = first_place(admin)

    def unreachable(survey_id, lat, lon):
        raise NodeRedError("unreachable")

    monkeypatch.setattr(admin.app.state.nodered, "correct_location", unreachable)
    r = admin.post(f"/api/v1/surveys/{in_use}/location", json={"lat": 45.52252, "lon": -122.6912}, headers=ORIGIN)
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "nodered_error"
    assert survey(places(admin), in_use)["lat"] == 45.52252
    assert file_data(admin)["deployment"]["lat"] == 45.52252


def test_correct_location_refuses_a_bad_pair(admin):
    in_use = first_place(admin)
    r = admin.post(f"/api/v1/surveys/{in_use}/location", json={"lat": 45.0, "lon": 181}, headers=ORIGIN)
    assert r.status_code == 422 and "lon" in r.json()["error"]["message"]


def test_correct_heading_on_an_open_row_updates_the_file(admin):
    in_use = first_place(admin)
    camera_row = next(row for row in rows(admin, in_use) if row["sensor_type"] == "cameras")
    url = f"/api/v1/surveys/{in_use}/deployments/{camera_row['id']}/heading"
    r = admin.post(url, json={"heading_deg": 225, "reason": "Compass check"}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert r.json()["heading_deg"] == 225 and r.json()["id"] == camera_row["id"]
    after = next(row for row in rows(admin, in_use) if row["id"] == camera_row["id"])
    assert after["heading_deg"] == 225 and after["ended"] is None  # the same deployment, not a new one
    assert len(rows(admin, in_use)) == 2
    assert file_data(admin)["sensors"]["cameras"]["picam_h265"]["deployment"]["heading_deg"] == 225
    place = survey(places(admin), in_use)
    assert heading(CAMERA, 225) in place["headings"]
    assert ("survey.correct_heading", f"{in_use} {camera_row['id']}") in audit_rows(admin)
    con = admin.app.state.state.connect()
    try:
        found = con.execute("SELECT field, old_value, new_value FROM survey_corrections").fetchall()
    finally:
        con.close()
    assert [tuple(row) for row in found] == [("heading_deg", "0", "225")]


FIVE = ("heading_deg", "pitch_deg", "height_m", "view_distance_m", "mount")
FOUR = FIVE[1:]
POLE = {"heading_deg": 0, "pitch_deg": 15.0, "height_m": 3.66, "measured": "pitch", "mount": "pole"}
POLE_FIVE = [0, 15.0, 3.66, 13.66, "pole"]  # 13.66 m: 3.66 m / tan(15 degrees)
TRIPOD = {"heading_deg": 0, "pitch_deg": 15.0, "height_m": 2.13, "measured": "pitch", "mount": "tripod"}


def mounted(sensor, **values):
    return {"sensor_type": sensor[0], "sensor_name": sensor[1], **values}


def save_mounting(client, survey_id, *sensors):
    r = client.put(
        f"/api/v1/surveys/{survey_id}/mounting", json={"sensors": list(sensors), "dry_run": False}, headers=ORIGIN
    )
    assert r.status_code == 200, r.text
    return r.json()


def own_block(client, sensor) -> dict:
    return file_data(client)["sensors"][sensor[0]][sensor[1]].get("deployment") or {}


def stored_mounting(client, survey_id, sensor):
    return next(
        found for found in Places(client.app.state.state).mountings(survey_id)
        if (found.sensor_type, found.sensor_name) == sensor
    )


def open_rows_by_sensor(found: list[dict]) -> dict:
    return {(row["sensor_type"], row["sensor_name"]): row for row in found if row["ended"] is None}


# What `previous` holds of a sensor with none of the radar's aim saved: no fact, and the angles not typed.
NO_AIM = {**dict.fromkeys(AIM_FIELDS), "cosine_typed": False, "cosine_inbound_deg": None, "cosine_outbound_deg": None}
POLE_PREVIOUS = {
    "pitch_deg": 15.0, "height_m": 3.66, "view_distance_m": 13.66, "measured": "pitch", "mount": "pole", **NO_AIM,
}


def mounting_of(client, survey_id, sensor) -> dict:
    r = client.get(f"/api/v1/surveys/{survey_id}/mounting")
    assert r.status_code == 200, r.text
    return next(s for s in r.json()["sensors"] if (s["sensor_type"], s["sensor_name"]) == sensor)


def key_of(sensor) -> dict:
    return {"sensor_type": sensor[0], "sensor_name": sensor[1]}


def test_a_new_place_starts_with_no_mounting(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(CAMERA, **POLE))
    assert [own_block(admin, CAMERA).get(key) for key in FIVE] == POLE_FIVE
    second = create(admin)["id"]
    result = deploy(admin, second)
    assert not any(key in own_block(admin, sensor) for sensor in (CAMERA, RADAR) for key in FOUR)
    assert len(result["deployments"]) == 2
    assert all(row[key] is None for row in result["deployments"] for key in FOUR)
    assert result["previous"] == []
    assert all(mounting_of(admin, second, sensor)["previous"] is None for sensor in (CAMERA, RADAR))
    kept = stored_mounting(admin, first, CAMERA)
    assert [getattr(kept, key) for key in FIVE] == POLE_FIVE and kept.measured == "pitch"


def test_a_return_offers_the_places_mounting_and_records_none(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(CAMERA, **POLE))
    earlier = {row["id"] for row in rows(admin, first)}
    second = create(admin)["id"]
    deploy(admin, second)
    save_mounting(admin, second, mounted(CAMERA, **TRIPOD))  # what the second place has must not come along
    result = deploy(admin, first)
    camera = open_rows_by_sensor(result["deployments"])[CAMERA]
    assert camera["id"] not in earlier
    assert [camera[key] for key in FIVE] == [0, None, None, None, None]
    assert not any(key in own_block(admin, CAMERA) for key in FOUR)
    assert result["previous"] == [key_of(CAMERA)]  # the radar had a heading only
    found = mounting_of(admin, first, CAMERA)
    assert [found[key] for key in FIVE] == [0, None, None, None, None] and found["measured"] is None
    assert found["previous"] == POLE_PREVIOUS
    assert found["deployment_id"] == camera["id"]
    kept = stored_mounting(admin, first, CAMERA)
    assert [getattr(kept, key) for key in FIVE] == POLE_FIVE and kept.measured == "pitch"


def test_a_return_takes_the_heading_chosen_at_the_deploy_and_offers_the_rest(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(CAMERA, **{**POLE, "heading_deg": 40}))
    second = create(admin)["id"]
    deploy(admin, second)
    save_mounting(admin, second, mounted(CAMERA, **TRIPOD))
    result = deploy(admin, first, headings=[heading(CAMERA, 200)])
    camera = open_rows_by_sensor(result["deployments"])[CAMERA]
    assert [camera[key] for key in FIVE] == [200, None, None, None, None]
    assert [own_block(admin, CAMERA).get(key) for key in FIVE] == [200, None, None, None, None]
    kept = stored_mounting(admin, first, CAMERA)
    assert [getattr(kept, key) for key in FIVE] == [200, *POLE_FIVE[1:]] and kept.measured == "pitch"
    assert mounting_of(admin, first, CAMERA)["previous"] == POLE_PREVIOUS
    assert result["previous"] == [key_of(CAMERA)]


def test_a_return_gives_a_sensor_the_place_never_had_no_mounting(admin):
    first = first_place(admin)  # the radar has a heading there and none of the other four
    second = create(admin)["id"]  # no headings: the store has no row for either sensor
    deploy(admin, second)
    save_mounting(admin, second, mounted(RADAR, **TRIPOD))
    assert own_block(admin, RADAR)["height_m"] == 2.13
    result = deploy(admin, first)
    assert not any(key in own_block(admin, RADAR) for key in FOUR)
    assert all(open_rows_by_sensor(result["deployments"])[RADAR][key] is None for key in FOUR)
    assert stored_mounting(admin, second, RADAR).height_m == 2.13  # the store keeps its rows
    assert mounting_of(admin, first, RADAR)["previous"] is None
    assert result["previous"] == []


def test_a_deploy_to_the_place_in_use_offers_nothing(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(CAMERA, **POLE))
    result = deploy(admin, first, headings=[heading(CAMERA, 90)])
    assert result["previous"] == []
    assert [own_block(admin, CAMERA).get(key) for key in FIVE] == [90, *POLE_FIVE[1:]]
    assert mounting_of(admin, first, CAMERA)["previous"] is None


def test_a_deploy_to_the_place_in_use_keeps_the_four_when_the_file_names_no_place(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(CAMERA, **POLE))
    row = open_rows_by_sensor(rows(admin, first))[CAMERA]
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace(f"survey_id: {first}\n", "survey_id: main street\n"))
    result = deploy(admin, first)
    assert [own_block(admin, CAMERA).get(key) for key in FIVE] == POLE_FIVE
    assert open_rows_by_sensor(result["deployments"])[CAMERA]["id"] == row["id"]
    assert result["previous"] == []
    assert mounting_of(admin, first, CAMERA)["previous"] is None


def test_a_deploy_where_values_wait_offers_nothing_new(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(CAMERA, **POLE))
    second = create(admin)["id"]
    deploy(admin, second)
    assert deploy(admin, first)["previous"] == [key_of(CAMERA)]
    result = deploy(admin, first, headings=[heading(CAMERA, 90)])
    assert result["previous"] == []
    assert mounting_of(admin, first, CAMERA)["previous"] == POLE_PREVIOUS


def test_correct_heading_leaves_the_other_four_alone(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(CAMERA, **POLE))
    row = open_rows_by_sensor(rows(admin, first))[CAMERA]
    r = admin.post(f"/api/v1/surveys/{first}/deployments/{row['id']}/heading", json={"heading_deg": 90}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert [r.json()[key] for key in FIVE] == [90, *POLE_FIVE[1:]]
    after = open_rows_by_sensor(rows(admin, first))[CAMERA]
    assert after["id"] == row["id"] and [after[key] for key in FIVE] == [90, *POLE_FIVE[1:]]
    assert [own_block(admin, CAMERA).get(key) for key in FIVE] == [90, *POLE_FIVE[1:]]
    kept = stored_mounting(admin, first, CAMERA)
    assert [getattr(kept, key) for key in FIVE] == [90, *POLE_FIVE[1:]] and kept.measured == "pitch"


def test_deployments_list_their_mounting(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(CAMERA, **POLE))
    found = open_rows_by_sensor(rows(admin, first))
    assert [found[CAMERA][key] for key in FIVE] == POLE_FIVE
    assert [found[RADAR][key] for key in FIVE] == [0, None, None, None, None]


# The radar's aim: the angle into the road, the street, the tick, and the typed angles
RADAR_AIM = {
    "heading_deg": 0, "height_m": 3.0, "pitch_deg": 12.0, "measured": "pitch", "road_angle_deg": 20.0,
    "lane_distance_m": 2.7, "lane_width_m": 3.4, "lanes_inbound": 1, "lanes_outbound": 1, "turn_lane": True,
    "inbound_side": "near", "intersection": True, "cosine_typed": True, "cosine_inbound_deg": 19.0,
    "cosine_outbound_deg": 18.5,
}
STREET_AND_TICKS = {key: RADAR_AIM[key] for key in AIM_FIELDS}  # the eight as RADAR_AIM gives them


def radar_entry(client) -> dict:
    return file_data(client)["sensors"]["radars"][RADAR[1]]


def test_a_move_sends_the_radar_zero(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(RADAR, **RADAR_AIM))
    assert {key: own_block(admin, RADAR).get(key) for key in AIM_FIELDS} == STREET_AND_TICKS
    assert (radar_entry(admin)["cosine_inbound_deg"], radar_entry(admin)["cosine_outbound_deg"]) == (19.0, 18.5)
    assert own_block(admin, CAMERA)["intersection"] is True  # the radar's tick reaches its camera
    second = create(admin)["id"]
    result = deploy(admin, second)
    assert not any(key in own_block(admin, sensor) for sensor in (CAMERA, RADAR) for key in AIM_FIELDS)
    assert not any(key in radar_entry(admin) for key in COSINE_KEYS.values())  # so the radar is sent 0
    radar_row = open_rows_by_sensor(result["deployments"])[RADAR]
    assert all(radar_row[key] is None for key in AIM_FIELDS)
    kept = stored_mounting(admin, first, RADAR)
    assert {key: getattr(kept, key) for key in AIM_FIELDS} == STREET_AND_TICKS
    assert (kept.cosine_typed, kept.cosine_inbound_deg, kept.cosine_outbound_deg) == (True, 19.0, 18.5)


def test_a_return_offers_the_aim_and_records_none_of_it(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(RADAR, **RADAR_AIM))
    second = create(admin)["id"]
    deploy(admin, second)
    result = deploy(admin, first)
    assert key_of(RADAR) in result["previous"]
    assert key_of(CAMERA) in result["previous"]  # its tick waits too
    found = mounting_of(admin, first, RADAR)
    previous = found["previous"]
    assert {key: previous[key] for key in AIM_FIELDS} == STREET_AND_TICKS
    assert (previous["cosine_typed"], previous["cosine_inbound_deg"], previous["cosine_outbound_deg"]) == (
        True, 19.0, 18.5,
    )
    assert all(found[key] is None for key in AIM_FIELDS) and found["cosine_typed"] is False
    assert mounting_of(admin, first, CAMERA)["previous"]["intersection"] is True
    assert not any(key in own_block(admin, sensor) for sensor in (CAMERA, RADAR) for key in AIM_FIELDS)
    assert not any(key in radar_entry(admin) for key in COSINE_KEYS.values())
    for sensor in (CAMERA, RADAR):
        row = open_rows_by_sensor(result["deployments"])[sensor]
        assert all(row[key] is None for key in AIM_FIELDS)


@pytest.mark.parametrize("with_camera", [False, True])
def test_a_radars_tick_leaves_its_cameras_waiting_values(admin, with_camera):
    """The camera is written for the tick alone, so what waits for it to be confirmed still waits."""
    first = first_place(admin)
    save_mounting(admin, first, mounted(CAMERA, **POLE))
    deploy(admin, create(admin)["id"])
    deploy(admin, first)
    before = mounting_of(admin, first, CAMERA)
    assert before["previous"] == POLE_PREVIOUS
    sent = [mounted(RADAR, heading_deg=0, intersection=True)]
    if with_camera:  # as the page sends it: the camera's section beside the radar's, with its values now
        sent.append(mounted(CAMERA, heading_deg=before["heading_deg"]))
    answer = save_mounting(admin, first, *sent)
    assert own_block(admin, CAMERA)["intersection"] is True  # the camera's block takes the tick
    assert stored_mounting(admin, first, CAMERA).intersection is True
    for found in (
        next(s for s in answer["sensors"] if (s["sensor_type"], s["sensor_name"]) == CAMERA),
        mounting_of(admin, first, CAMERA),
    ):
        assert {k: v for k, v in found["previous"].items() if k != "intersection"} == {
            k: v for k, v in POLE_PREVIOUS.items() if k != "intersection"
        }
        assert found["intersection"] is True
    assert CAMERA[1] in [row.sensor_name for row in Places(admin.app.state.state).unconfirmed(first)]


def test_a_camera_saved_for_more_than_its_radars_tick_is_confirmed(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(CAMERA, **POLE))
    deploy(admin, create(admin)["id"])
    deploy(admin, first)
    save_mounting(admin, first, mounted(RADAR, heading_deg=0, intersection=True), mounted(CAMERA, **TRIPOD))
    assert mounting_of(admin, first, CAMERA)["previous"] is None
    kept = stored_mounting(admin, first, CAMERA)
    assert (kept.mount, kept.height_m, kept.intersection) == ("tripod", 2.13, True)


def test_confirming_last_times_values_writes_them(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(RADAR, **RADAR_AIM))
    second = create(admin)["id"]
    deploy(admin, second)
    deploy(admin, first)
    previous = mounting_of(admin, first, RADAR)["previous"]
    sent = {key: value for key, value in previous.items() if key != "view_distance_m"}
    answer = save_mounting(admin, first, mounted(RADAR, heading_deg=0, **sent))
    assert answer["ask"] is False  # the angle is filled in for this use, so nothing counts
    assert {key: own_block(admin, RADAR).get(key) for key in AIM_FIELDS} == STREET_AND_TICKS
    assert (radar_entry(admin)["cosine_inbound_deg"], radar_entry(admin)["cosine_outbound_deg"]) == (19.0, 18.5)
    assert own_block(admin, CAMERA)["intersection"] is True
    found = mounting_of(admin, first, RADAR)
    assert found["previous"] is None and found["road_angle_deg"] == 20.0 and found["cosine_typed"] is True
    row = open_rows_by_sensor(rows(admin, first))[RADAR]
    assert {key: row[key] for key in AIM_FIELDS} == STREET_AND_TICKS


def test_deployments_list_the_eight(admin):
    first = first_place(admin)
    save_mounting(admin, first, mounted(RADAR, **RADAR_AIM))
    found = open_rows_by_sensor(rows(admin, first))
    assert {key: found[RADAR][key] for key in AIM_FIELDS} == STREET_AND_TICKS
    assert {key: found[CAMERA][key] for key in AIM_FIELDS} == {**dict.fromkeys(AIM_FIELDS), "intersection": True}


def test_correct_heading_on_a_closed_row_leaves_the_file(admin):
    old = first_place(admin)
    place = create(admin)
    deploy(admin, place["id"])
    closed = next(row for row in rows(admin, old) if row["sensor_type"] == "cameras")
    assert closed["ended"] is not None
    before = admin.app.state.config_path.read_text()
    url = f"/api/v1/surveys/{old}/deployments/{closed['id']}/heading"
    r = admin.post(url, json={"heading_deg": 180}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert next(row for row in rows(admin, old) if row["id"] == closed["id"])["heading_deg"] == 180
    assert admin.app.state.config_path.read_text() == before
    assert all(h["heading_deg"] == 0 for h in survey(places(admin), old)["headings"])


def camera_row_of(admin, survey_id):
    return next(row for row in rows(admin, survey_id) if row["sensor_type"] == "cameras")


def correction_rows(client):
    con = client.app.state.state.connect()
    try:
        return con.execute("SELECT field FROM survey_corrections").fetchall()
    finally:
        con.close()


def test_a_hand_edit_while_node_red_rewrites_the_row_is_kept(admin, monkeypatch):
    """config.yml is read after Node-RED's row changed, so an edit made during that call isn't a conflict."""
    in_use = first_place(admin)
    row = camera_row_of(admin, in_use)
    nodered = admin.app.state.nodered
    real = nodered.correct_heading

    def edited_during(deployment_id, new_heading):
        real(deployment_id, new_heading)
        path = admin.app.state.config_path
        path.write_text(path.read_text() + "\n# edited by hand\n")

    monkeypatch.setattr(nodered, "correct_heading", edited_during)
    url = f"/api/v1/surveys/{in_use}/deployments/{row['id']}/heading"
    r = admin.post(url, json={"heading_deg": 225}, headers=ORIGIN)
    monkeypatch.undo()
    assert r.status_code == 200, r.text
    text = admin.app.state.config_path.read_text()
    assert "# edited by hand" in text
    assert file_data(admin)["sensors"]["cameras"]["picam_h265"]["deployment"]["heading_deg"] == 225
    assert len(correction_rows(admin)) == 1


def test_a_file_changed_while_saving_a_heading_puts_the_row_back(admin, monkeypatch):
    """A 409 must leave nothing half done: the row keeps its heading, and a retry records the real old value."""
    from tm_control.modules.location import config as location_config

    in_use = first_place(admin)
    row = camera_row_of(admin, in_use)
    real_save = location_config.NodeRedConfig.save

    def edited_first(self):
        path = admin.app.state.config_path
        path.write_text(path.read_text() + "\n# edited by hand\n")
        return real_save(self)

    monkeypatch.setattr(location_config.NodeRedConfig, "save", edited_first)
    url = f"/api/v1/surveys/{in_use}/deployments/{row['id']}/heading"
    r = admin.post(url, json={"heading_deg": 225}, headers=ORIGIN)
    monkeypatch.undo()
    assert r.status_code == 409 and r.json()["error"]["code"] == "config_changed"
    assert camera_row_of(admin, in_use)["heading_deg"] == row["heading_deg"]
    assert "deployment" not in file_data(admin)["sensors"]["cameras"]["picam_h265"]  # the refused save wrote nothing
    assert correction_rows(admin) == []
    assert ("survey.correct_heading", f"{in_use} {row['id']}") not in audit_rows(admin)
    assert heading(CAMERA, row["heading_deg"]) in survey(places(admin), in_use)["headings"]


def test_an_unreadable_file_after_the_row_changed_puts_the_row_back(admin, monkeypatch):
    in_use = first_place(admin)
    row = camera_row_of(admin, in_use)
    nodered = admin.app.state.nodered
    path = admin.app.state.config_path
    text = path.read_text()
    real = nodered.correct_heading

    def broke_the_file(deployment_id, new_heading):
        real(deployment_id, new_heading)
        monkeypatch.setattr(nodered, "correct_heading", real)  # the revert goes through
        path.write_text("{ not yaml")

    monkeypatch.setattr(nodered, "correct_heading", broke_the_file)
    url = f"/api/v1/surveys/{in_use}/deployments/{row['id']}/heading"
    r = admin.post(url, json={"heading_deg": 225}, headers=ORIGIN)
    path.write_text(text)
    assert r.status_code == 500 and r.json()["error"]["code"] == "config_error"
    assert camera_row_of(admin, in_use)["heading_deg"] == row["heading_deg"]
    assert correction_rows(admin) == []


def test_a_failed_revert_is_logged_by_class_and_still_answers_409(admin, monkeypatch, caplog):
    from tm_control.modules.location import config as location_config

    in_use = first_place(admin)
    row = camera_row_of(admin, in_use)
    nodered = admin.app.state.nodered
    real_save = location_config.NodeRedConfig.save
    real = nodered.correct_heading
    sent = []

    def first_works(deployment_id, new_heading):
        sent.append(new_heading)
        if len(sent) > 1:
            raise NodeRedError("unreachable")
        real(deployment_id, new_heading)

    def edited_first(self):
        path = admin.app.state.config_path
        path.write_text(path.read_text() + "\n# edited by hand\n")
        return real_save(self)

    monkeypatch.setattr(nodered, "correct_heading", first_works)
    monkeypatch.setattr(location_config.NodeRedConfig, "save", edited_first)
    with caplog.at_level(logging.WARNING):
        r = admin.post(
            f"/api/v1/surveys/{in_use}/deployments/{row['id']}/heading", json={"heading_deg": 225}, headers=ORIGIN
        )
    monkeypatch.undo()
    assert r.status_code == 409
    assert sent == [225, row["heading_deg"]]
    assert "NodeRedError" in caplog.text and row["id"] not in caplog.text


def test_correct_heading_refusals(admin, monkeypatch):
    in_use = first_place(admin)
    row = rows(admin, in_use)[0]
    base = f"/api/v1/surveys/{in_use}/deployments"
    assert admin.post(f"{base}/not-an-id/heading", json={"heading_deg": 180}, headers=ORIGIN).status_code == 404
    assert admin.post(f"{base}/1-00000000-d/heading", json={"heading_deg": 180}, headers=ORIGIN).status_code == 404
    r = admin.post(f"{base}/{row['id']}/heading", json={"heading_deg": 360}, headers=ORIGIN)
    assert r.status_code == 422
    assert r.json()["error"]["message"] == "A heading is a whole number from 0 to 359, or blank."
    assert admin.post(f"{base}/{row['id']}/heading", json={"heading_deg": "s"}, headers=ORIGIN).status_code == 422
    assert admin.post(f"{base}/{row['id']}/heading", json={"reason": "no heading"}, headers=ORIGIN).status_code == 422

    def unreachable(survey_id):
        raise NodeRedError("unreachable")

    monkeypatch.setattr(admin.app.state.nodered, "deployments", unreachable)
    r = admin.post(f"{base}/{row['id']}/heading", json={"heading_deg": 180}, headers=ORIGIN)
    assert r.status_code == 502
    assert r.json()["error"]["message"] == "Node-RED didn't answer."


def test_delete_refuses_the_place_in_use_and_removes_a_used_one(admin):
    old = first_place(admin)
    place = create(admin)
    r = admin.delete(f"/api/v1/surveys/{old}", headers=JSON_HEADERS)
    assert r.status_code == 409 and r.json()["error"]["code"] == "in_use"
    deploy(admin, place["id"])
    r = admin.delete(f"/api/v1/surveys/{old}", headers=JSON_HEADERS)
    assert r.status_code == 204
    assert [s["id"] for s in places(admin)["surveys"]] == [place["id"]]
    assert admin.delete(f"/api/v1/surveys/{old}", headers=JSON_HEADERS).status_code == 404
    assert ("survey.delete", old) in audit_rows(admin)


def test_deleting_a_place_removes_its_pictures_files_first(admin, monkeypatch):
    old = first_place(admin)
    found = admin.post("/api/v1/cameras/picam_h265/reference", headers=JSON_HEADERS).json()
    picture = admin.post(f"/api/v1/cameras/picam_h265/reference/{found['ticket']}/keep", headers=JSON_HEADERS).json()
    directory = admin.app.state.pictures.root / picture["id"]
    assert directory.is_dir()
    deploy(admin, create(admin)["id"])
    seen, real = [], Places.delete

    def delete(self, survey_id):
        seen.append(directory.exists())
        return real(self, survey_id)

    monkeypatch.setattr(Places, "delete", delete)
    assert admin.delete(f"/api/v1/surveys/{old}", headers=JSON_HEADERS).status_code == 204
    assert seen == [False]  # the files went before the place did
    assert not directory.exists() and admin.app.state.pictures.total() == (0, 0)


def test_a_place_says_how_many_pictures_it_has(admin):
    old = first_place(admin)
    for _ in range(2):
        found = admin.post("/api/v1/cameras/picam_h265/reference", headers=JSON_HEADERS).json()
        r = admin.post(f"/api/v1/cameras/picam_h265/reference/{found['ticket']}/keep", headers=JSON_HEADERS)
        assert r.status_code == 201
    other = create(admin)
    assert other["pictures"] == 0
    state = places(admin)
    assert survey(state, old)["pictures"] == 2 and survey(state, other["id"])["pictures"] == 0
    r = admin.post(f"/api/v1/surveys/{old}/location", json={"lat": 45.0, "lon": -122.0}, headers=ORIGIN)
    assert r.json()["pictures"] == 2


def test_deployments_and_events(admin):
    in_use = first_place(admin)
    assert len(rows(admin, in_use)) == 2
    r = admin.get(f"/api/v1/surveys/{in_use}/events")
    assert r.status_code == 200
    assert r.json() == {"event_count": 0, "first_event": None, "last_event": None}
    assert admin.get("/api/v1/surveys/00000000-si/events").status_code == 404
    assert admin.get("/api/v1/surveys/bad/deployments").status_code == 404


def test_places_without_nodered_still_list(admin, monkeypatch):
    in_use = first_place(admin)

    def unreachable():
        raise NodeRedError("unreachable")

    monkeypatch.setattr(admin.app.state.nodered, "usage", unreachable)
    state = places(admin)
    assert state["nodered"] is False
    assert survey(state, in_use)["deployment_count"] == 0


def test_rows_with_no_survey_are_counted(admin):
    in_use = first_place(admin)
    nodered = admin.app.state.nodered
    nodered.rows.append({
        "id": "1-00000000-d", "entryStartDateTime": 1, "entryEndDateTime": 2, "lat": None, "lon": None,
        "heading_deg": None, "sensorType": "radars", "sensorName": "TM_RADAR_SERIAL_PORT_00", "survey_id": None,
        "location_precision": None,
    })
    state = places(admin)
    assert state["unassigned"] == {"deployment_count": 1, "first_start": 1, "last_end": 2}
    assert survey(state, in_use)["deployment_count"] == 2


def test_a_file_changed_by_hand_while_a_write_runs_is_409(admin, monkeypatch):
    from tm_control.modules.location import config as location_config

    first_place(admin)
    place = create(admin)
    real_save = location_config.NodeRedConfig.save

    def edited_first(self):
        path = admin.app.state.config_path
        path.write_text(path.read_text() + "\n# edited by hand\n")
        return real_save(self)

    monkeypatch.setattr(location_config.NodeRedConfig, "save", edited_first)
    before = backups(admin)
    r = admin.post(f"/api/v1/surveys/{place['id']}/deploy", json={"headings": []}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["error"]["code"] == "config_changed"
    assert backups(admin) == before
    monkeypatch.undo()
    assert survey(places(admin), place["id"])["status"] == "planned"


def reset_as_tmsetup_leaves_it(client, deployed: str, survey_id: str) -> None:
    """The file as tmsetup.sh -f leaves it: no survey id, a blank top-level heading, and no sensor's mounting. `deployed` is the file as it was after the first Deploy here, before any mounting."""
    assert f"survey_id: {survey_id}\n" in deployed and "heading_deg: 0\n" in deployed
    text = deployed.replace(f"survey_id: {survey_id}\n", "survey_id:\n").replace("heading_deg: 0\n", "heading_deg:\n")
    client.app.state.config_path.write_text(text)


def deployment_ids(client, survey_id) -> dict:
    """Each deployment's id, with when it ended and its five: what Correct location must leave alone."""
    return {row["id"]: (row["ended"], [row[key] for key in FIVE]) for row in rows(client, survey_id)}


def test_correct_location_in_a_reset_file_brings_the_place_back_first(admin):
    """Correct location sent before anything ran the reconcile after tmsetup.sh -f: the place's id, headings, and
    mounting come back first, so writing the id doesn't start deployments with nothing in them."""
    in_use = first_place(admin)
    deployed = admin.app.state.config_path.read_text()
    save_mounting(admin, in_use, mounted(CAMERA, **POLE))
    before = deployment_ids(admin, in_use)
    kept = Places(admin.app.state.state).mountings(in_use)
    reset_as_tmsetup_leaves_it(admin, deployed, in_use)
    r = admin.post(f"/api/v1/surveys/{in_use}/location", json={"lat": 45.52252, "lon": -122.6912}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert deployment_ids(admin, in_use) == before
    assert file_data(admin)["deployment"]["survey_id"] == in_use
    assert [own_block(admin, CAMERA).get(key) for key in FIVE] == POLE_FIVE
    assert Places(admin.app.state.state).mountings(in_use) == kept


def test_correct_location_refuses_a_file_that_no_longer_names_the_place(admin, monkeypatch):
    """A reset between the reconcile and the lock: the file names no place, so nothing is corrected."""
    from tm_control.modules.location import reconcile

    in_use = first_place(admin)
    deployed = admin.app.state.config_path.read_text()
    save_mounting(admin, in_use, mounted(CAMERA, **POLE))
    before_rows = rows(admin, in_use)
    reset_as_tmsetup_leaves_it(admin, deployed, in_use)
    reset_text = admin.app.state.config_path.read_text()
    store = Places(admin.app.state.state)
    point, kept = (store.get(in_use).lat, store.get(in_use).lon), store.mountings(in_use)
    monkeypatch.setattr(reconcile, "ensure", lambda *args, **kwargs: None)
    r = admin.post(f"/api/v1/surveys/{in_use}/location", json={"lat": 45.52252, "lon": -122.6912}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["error"]["code"] == "config_changed"
    assert admin.app.state.config_path.read_text() == reset_text
    assert (store.get(in_use).lat, store.get(in_use).lon) == point and store.mountings(in_use) == kept
    assert rows(admin, in_use) == before_rows
    assert ("survey.correct_location", in_use) not in audit_rows(admin)


def test_correct_location_says_where_to_look_when_the_files_survey_id_is_not_an_id(admin):
    in_use = first_place(admin)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace(f"survey_id: {in_use}\n", "survey_id: main street\n"))
    r = admin.post(f"/api/v1/surveys/{in_use}/location", json={"lat": 45.52252, "lon": -122.6912}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["error"]["code"] == "config_changed"
    assert "Status page" in r.json()["error"]["message"] and "main street" not in r.json()["error"]["message"]
    assert "survey_id: main street\n" in path.read_text()


IMPORT_CSV = "description,lat,lon,picam_h265\nMain St,45.52252,-122.69120,n\nNo location,,,\n"


def test_import_previews_then_creates(admin):
    first_place(admin)
    r = admin.post("/api/v1/surveys/import", json={"csv": IMPORT_CSV}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    preview = r.json()
    assert preview["errors"] == [] and preview["created"] == []
    assert preview["rows"] == [
        {"line": 2, "description": "Main St", "lat": 45.52252, "lon": -122.6912, "headings": [heading(CAMERA, 0)],
         "timezone": None},
        {"line": 3, "description": "No location", "lat": None, "lon": None, "headings": [], "timezone": None},
    ]
    assert len(places(admin)["surveys"]) == 1

    r = admin.post("/api/v1/surveys/import", json={"csv": IMPORT_CSV, "dry_run": False}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    created = r.json()["created"]
    assert len(created) == 2
    state = places(admin)
    assert [survey(state, i)["source"] for i in created] == ["csv", "csv"]
    assert [survey(state, i)["status"] for i in created] == ["planned", "planned"]
    assert survey(state, created[0])["headings"] == [heading(CAMERA, 0)]


@pytest.mark.parametrize("line, message", [
    ("Bad,45,52252,-122.69120,n", "lon"),
    ("Bad,45.52252,-122.69120,north", "The heading for picam_h265 must be"),
    ("Bad,45.52252,,n", "both"),
])
def test_import_refuses_a_bad_line_and_creates_nothing(admin, line, message):
    first_place(admin)
    text = IMPORT_CSV + line + "\n"
    r = admin.post("/api/v1/surveys/import", json={"csv": text}, headers=ORIGIN)
    assert r.status_code == 200
    errors = r.json()["errors"]
    assert [e["line"] for e in errors] == [4]
    assert message in errors[0]["message"]
    assert "45" not in errors[0]["message"] and "Bad" not in errors[0]["message"]
    r = admin.post("/api/v1/surveys/import", json={"csv": text, "dry_run": False}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation"
    assert r.json()["error"]["detail"] == errors
    assert len(places(admin)["surveys"]) == 1


def test_import_needs_the_header_and_known_sensors(admin):
    r = admin.post("/api/v1/surveys/import", json={"csv": "name,lat,lon\nA,,\n"}, headers=ORIGIN)
    assert r.status_code == 200
    assert r.json()["errors"][0]["line"] == 1
    r = admin.post("/api/v1/surveys/import", json={"csv": "description,lat,lon,nope\nA,,,n\n"}, headers=ORIGIN)
    assert r.json()["errors"][0]["line"] == 1 and "Column 4 " in r.json()["errors"][0]["message"]
    r = admin.post("/api/v1/surveys/import", json={"csv": "description,lat,lon,picam_h265,cameras.picam_h265\n"},
                   headers=ORIGIN)
    assert "Column 5 " in r.json()["errors"][0]["message"]
    text = "description,lat,lon,radars.TM_RADAR_SERIAL_PORT_00\nA,,,se\n"
    r = admin.post("/api/v1/surveys/import", json={"csv": text}, headers=ORIGIN)
    assert r.json()["errors"] == [] and r.json()["rows"][0]["headings"] == [heading(RADAR, 135)]


def test_the_api_refuses_a_compass_point(admin):
    """The API takes whole numbers only; a compass point is a way to pick one on the page, not a value it sends."""
    first_place(admin)
    place = create(admin)
    url = f"/api/v1/surveys/{place['id']}/deploy"
    for value in ("ne", "45", 45.5, True):
        r = admin.post(url, json={"headings": [heading(CAMERA, value)]}, headers=ORIGIN)
        assert r.status_code == 422 and r.json()["error"]["code"] == "validation", value
        r = admin.post("/api/v1/surveys", json={"headings": [heading(CAMERA, value)]}, headers=ORIGIN)
        assert r.status_code == 422, value
    assert file_data(admin)["deployment"]["survey_id"] != place["id"]


def test_the_csv_takes_a_compass_point_or_degrees(admin):
    first_place(admin)
    text = "description,lat,lon,picam_h265,TM_RADAR_SERIAL_PORT_00\nA,,, NE ,45\nB,,,0,\nC,,,,359\n"
    r = admin.post("/api/v1/surveys/import", json={"csv": text}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["errors"] == []
    assert [row["headings"] for row in r.json()["rows"]] == [
        [heading(CAMERA, 45), heading(RADAR, 45)], [heading(CAMERA, 0)], [heading(RADAR, 359)],
    ]
    text = ("description,lat,lon,picam_h265,TM_RADAR_SERIAL_PORT_00\nA,,,400,\nB,,,,north\nC,,,45.0,\nD,,,-1,\n"
            f"E,,,{'4' * 5000},\n")  # more digits than Python's int() takes from text
    errors = admin.post("/api/v1/surveys/import", json={"csv": text}, headers=ORIGIN).json()["errors"]
    points = "a whole number from 0 to 359, a compass point (n, ne, e, se, s, sw, w, nw), or blank."
    assert errors == [
        {"line": 2, "message": f"The heading for picam_h265 must be {points}"},
        {"line": 3, "message": f"The heading for TM_RADAR_SERIAL_PORT_00 must be {points}"},
        {"line": 4, "message": f"The heading for picam_h265 must be {points}"},
        {"line": 5, "message": f"The heading for picam_h265 must be {points}"},
        {"line": 6, "message": f"The heading for picam_h265 must be {points}"},
    ]


def test_places_state_lists_each_sensors_heading(admin):
    """Each enabled sensor with its heading as Node-RED reads config.yml: its own block's, else the top level's, and an
    old bearing key's centre in a file not yet converted."""
    first_place(admin)
    path = admin.app.state.config_path
    radar = "        TM_RADAR_SERIAL_PORT_00:\n            enabled: true\n"
    path.write_text(path.read_text().replace(radar, radar + "            deployment:\n                heading_deg: 300\n"))
    assert places(admin)["sensors"] == [heading(CAMERA, 0), heading(RADAR, 300)]
    path.write_text(path.read_text().replace("    heading_deg: 0\n", "    bearing: 'sw'\n", 1))
    assert places(admin)["sensors"] == [heading(CAMERA, 225), heading(RADAR, 300)]


def test_no_coordinate_in_any_log_line(admin, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    in_use = first_place(admin)
    place = create(admin, MAIN_ST, headings=[heading(CAMERA, 90)])
    deploy(admin, place["id"])
    admin.post(f"/api/v1/surveys/{place['id']}/location", json={"lat": 45.52252, "lon": -122.6912,
               "reason": "Secret reason"}, headers=ORIGIN)
    row = rows(admin, place["id"])[0]
    admin.post(f"/api/v1/surveys/{place['id']}/deployments/{row['id']}/heading", json={"heading_deg": 270,
               "reason": "Secret reason"}, headers=ORIGIN)
    admin.get(f"/api/v1/surveys/{place['id']}/mounting")
    for body in (
        {"sensors": [mounted(CAMERA, **{**POLE, "heading_deg": 90})], "dry_run": True},
        {"sensors": [mounted(CAMERA, **{**POLE, "heading_deg": 90})], "dry_run": False, "moved": False},
        {"sensors": [mounted(RADAR, **{**POLE, "heading_deg": 0})], "dry_run": False, "moved": True},
        {"sensors": [mounted(CAMERA, pitch_deg="40", measured="pitch")], "dry_run": False},
        {"sensors": [mounted(CAMERA, pitch_deg=95.0, measured="pitch")], "dry_run": False},
    ):
        admin.put(f"/api/v1/surveys/{place['id']}/mounting", json=body, headers=ORIGIN)
    admin.get(f"/api/v1/surveys/{in_use}/mounting")  # not in use: refused
    admin.post("/api/v1/surveys/import", json={"csv": IMPORT_CSV, "dry_run": False}, headers=ORIGIN)
    admin.post("/api/v1/surveys/import", json={"csv": IMPORT_CSV + "Bad,45,52252,,\n", "dry_run": False},
               headers=ORIGIN)
    admin.post("/api/v1/surveys", json={"lat": 91, "lon": -122.0, "headings": []}, headers=ORIGIN)
    admin.delete(f"/api/v1/surveys/{in_use}", headers=JSON_HEADERS)

    def unreachable(*args):
        raise NodeRedError("unreachable")

    monkeypatch.setattr(admin.app.state.nodered, "correct_location", unreachable)
    admin.post(f"/api/v1/surveys/{place['id']}/location", json={"lat": 45.0, "lon": -122.0}, headers=ORIGIN)
    places(admin)
    assert caplog.records
    for record in caplog.records:
        message = record.getMessage()
        for needle in ("45.5", "-122.6", "45.0", "-122.0", MAIN_ST, "Secret reason", "Main St"):
            assert needle not in message
    for action, detail in audit_rows(admin):
        for needle in ("45.", "122.", MAIN_ST, "Main St", "Secret"):  # ids hold no dot
            assert needle not in (detail or "")


def test_fake_mode_seeds_config_yml_once_and_reset_seeds_it_again(settings, capsys):
    from tm_control import fake
    from tm_control.adapters.nodered import config_file_path

    path = fake.seed_config(settings)
    assert path == config_file_path(settings, None)
    fixture = (fake.FAKE_FIXTURES / "node_red_config_ok.yml").read_text()
    assert path.read_text() == fixture
    path.write_text(fixture + "# kept\n")
    (path.parent / f"{path.name}.20261107T000000Z.bak").write_text("old")
    fake.seed_config(settings)
    assert path.read_text().endswith("# kept\n")
    assert fake.reset(settings) == 0
    assert path.read_text() == fixture
    assert [p.name for p in path.parent.iterdir()] == ["config.yml"]
    capsys.readouterr()  # the setup code reset prints


def test_fake_nodered_follows_a_hand_edit_of_the_file(admin):
    """Like the watch node: a change to config.yml is applied on the fake's next call, with no after_config_write."""
    in_use = first_place(admin)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace("heading_deg: 0", "heading_deg: 270", 1))
    found = rows(admin, in_use)
    assert len(found) == 4 and sorted(row["heading_deg"] for row in found if row["ended"] is None) == [270, 270]


@pytest.mark.parametrize("value", [-1, 360, 45.5, "45", "ne", True, False, []])
def test_the_fake_refuses_a_heading_node_red_refuses(admin, value):
    """As the flows' validator: a whole number from 0 to 359 (40.0 is 40 in JavaScript), or null."""
    row = rows(admin, first_place(admin))[0]
    nodered = admin.app.state.nodered
    with pytest.raises(NodeRedError) as refused:
        nodered.correct_heading(row["id"], value)
    assert refused.value.code == "bad_request"
    for taken, stored in ((None, None), (359, 359), (40.0, 40), (0, 0)):
        nodered.correct_heading(row["id"], taken)
        found = next(found for found in nodered.rows if found["id"] == row["id"])["heading_deg"]
        assert found == stored and type(found) is type(stored)
    with pytest.raises(NodeRedError):
        nodered.correct_heading("not-an-id", 0)


def test_the_fake_engine_closes_a_removed_sensors_row(admin):
    """As the flows' engine: a sensor config.yml no longer lists ends its deployment; one listed but off keeps it."""
    in_use = first_place(admin)
    before = {(row["sensor_type"], row["sensor_name"]): row for row in rows(admin, in_use)}
    path = admin.app.state.config_path
    camera = "        picam_h265:\n            enabled: true\n            camera_radar: TM_RADAR_SERIAL_PORT_00\n"
    assert camera in path.read_text()
    path.write_text(path.read_text().replace(camera, ""))  # leaves `cameras:` with nothing under it
    admin.app.state.nodered.after_config_write()
    after = {row["id"]: row for row in rows(admin, in_use)}
    assert set(after) == {row["id"] for row in before.values()}  # no new row starts
    assert after[before[CAMERA]["id"]]["ended"] is not None
    assert after[before[RADAR]["id"]]["ended"] is None

    off = "        TM_RADAR_SERIAL_PORT_00:\n            enabled: true\n"
    assert off in path.read_text()
    path.write_text(path.read_text().replace(off, "        TM_RADAR_SERIAL_PORT_00:\n            enabled: false\n"))
    admin.app.state.nodered.after_config_write()
    assert rows(admin, in_use) == list(after.values())


# The exact-locations file


def export(client):
    return client.get("/api/v1/surveys/export")


def test_export_is_admin_only_and_has_no_description(claimed_client, login):
    login(claimed_client, *ADMIN)
    place = create(claimed_client, MAIN_ST, lat=45.52252, lon=-122.69120)
    r = export(claimed_client)
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"] == 'attachment; filename="traffic-monitor-places.csv"'
    lines = r.text.splitlines()
    assert lines[0] == "survey_id,lat,lon,timezone,status,created_at,updated_at"
    assert len(lines) == 1 + len(places(claimed_client)["surveys"])
    mine = next(line for line in lines if line.startswith(place["id"] + ","))
    assert mine.startswith(f"{place['id']},45.52252,-122.69120,,planned,")
    assert len(mine.split(",")) == 7
    assert "Main St" not in r.text and MAIN_ST not in r.text
    assert ("survey.export", str(len(lines) - 1)) in audit_rows(claimed_client)
    assert "45.52252" not in str([detail for _, detail in audit_rows(claimed_client)])

    claimed_client.cookies.clear()
    assert export(claimed_client).status_code == 401
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    assert export(claimed_client).status_code == 403


def test_export_lists_the_places_in_the_lists_order(admin):
    create(admin, "First", lat=45.1, lon=-122.2)
    create(admin, "Second", lat=45.3, lon=-122.4)
    listed = [place["id"] for place in places(admin)["surveys"]]
    body = export(admin).text.splitlines()[1:]
    assert [line.split(",")[0] for line in body] == listed


def test_export_writes_an_empty_pair_for_no_location(admin):
    place = create(admin, "Somewhere", lat=None, lon=None)
    line = next(line for line in export(admin).text.splitlines() if line.startswith(place["id"] + ","))
    assert line.startswith(f"{place['id']},,,,planned,")


# The database copy

def test_the_database_copy_route_is_gone(admin):
    """The copy is asked of POST /sharing/download now, with the location it carries."""
    r = admin.post("/api/v1/surveys/database-copy", headers=JSON_HEADERS)
    assert r.status_code in (404, 405)
    assert admin.app.state.nodered.copies == {}


# A place's time zone

NEW_YORK, TOKYO, BERLIN = "America/New_York", "Asia/Tokyo", "Europe/Berlin"  # fake mode's clock lists all three
UNKNOWN = "Mars/Olympus"  # no device lists it
UNKNOWN_ZONE = "The device doesn't know that time zone."
ZONE_502 = "The place's time zone changed, but its stored rows weren't updated. Save it again."
NO_KEY = object()


def put_zone(client, survey_id, zone):
    return client.put(f"/api/v1/surveys/{survey_id}/timezone", json={"timezone": zone}, headers=ORIGIN)


def stored_zone(client, survey_id):
    return Places(client.app.state.state).get(survey_id).timezone


def file_zone(client):
    """deployment.timezone in config.yml; NO_KEY when the block has no such key."""
    return file_data(client)["deployment"].get("timezone", NO_KEY)


def fake_rows(client, survey_id) -> list[dict]:
    """The fake Node-RED's rows of the place, ended ones too, as it keeps them (with their zone)."""
    client.app.state.nodered._watch()
    return [dict(row) for row in client.app.state.nodered.rows if row["survey_id"] == survey_id]


def row_zones(client, survey_id) -> set:
    return {row["timezone"] for row in fake_rows(client, survey_id)}


def zone_audit(client) -> list:
    return [detail for action, detail in audit_rows(client) if action == "survey.timezone"]


def nodered_down(monkeypatch, client) -> list:
    """Every Node-RED call this module makes fails as an unreachable Node-RED's would; the list records set_timezone's
    calls."""
    called = []
    nodered = client.app.state.nodered

    def unreachable(*args, **kwargs):
        raise NodeRedError("unreachable")

    def set_timezone(*args):
        called.append(args)
        raise NodeRedError("unreachable")

    for name in ("deployments", "usage", "correct_location"):
        monkeypatch.setattr(nodered, name, unreachable)
    monkeypatch.setattr(nodered, "set_timezone", set_timezone)
    return called


def test_a_place_is_planned_and_edited_with_a_zone(admin):
    first_place(admin)
    zoned = create(admin, timezone=f"  {NEW_YORK} ")
    assert zoned["timezone"] == NEW_YORK and stored_zone(admin, zoned["id"]) == NEW_YORK
    assert create(admin, timezone="   ")["timezone"] is None
    keyless = create(admin)
    assert keyless["timezone"] is None and stored_zone(admin, keyless["id"]) is None

    url = f"/api/v1/surveys/{zoned['id']}"
    r = admin.patch(url, json={"headings": [], "timezone": TOKYO}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert r.json()["timezone"] == TOKYO and stored_zone(admin, zoned["id"]) == TOKYO
    r = admin.patch(url, json={"headings": [], "timezone": ""}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["timezone"] is None
    assert admin.patch(url, json={"headings": [], "timezone": BERLIN}, headers=ORIGIN).json()["timezone"] == BERLIN
    # No key keeps the zone: a page that neither shows nor sends it never loses it. null clears it.
    r = admin.patch(url, json={"headings": []}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["timezone"] == BERLIN
    assert stored_zone(admin, zoned["id"]) == BERLIN
    r = admin.patch(url, json={"headings": [], "timezone": None}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["timezone"] is None
    assert stored_zone(admin, zoned["id"]) is None

    # A body shaped like today's Edit form (no timezone key) keeps a zone set by PUT.
    assert put_zone(admin, keyless["id"], TOKYO).status_code == 200
    form = {"description": "Renamed", "lat": None, "lon": None, "headings": [heading(CAMERA, 90)]}
    r = admin.patch(f"/api/v1/surveys/{keyless['id']}", json=form, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert r.json()["description"] == "Renamed" and r.json()["timezone"] == TOKYO
    assert survey(places(admin), keyless["id"])["timezone"] == TOKYO


def test_an_unknown_zone_is_refused_and_changes_nothing(admin):
    in_use = first_place(admin)
    assert put_zone(admin, in_use, BERLIN).status_code == 200
    planned = create(admin, timezone=TOKYO)
    text = admin.app.state.config_path.read_text()
    store = Places(admin.app.state.state).list()
    before_rows = fake_rows(admin, in_use)
    for r in (
        admin.post("/api/v1/surveys", json={"headings": [], "timezone": UNKNOWN}, headers=ORIGIN),
        admin.patch(f"/api/v1/surveys/{planned['id']}", json={"headings": [], "timezone": UNKNOWN}, headers=ORIGIN),
        put_zone(admin, in_use, UNKNOWN),
        put_zone(admin, planned["id"], f" {UNKNOWN} "),
    ):
        assert r.status_code == 422, r.text
        assert r.json()["error"] == {"code": "validation", "message": UNKNOWN_ZONE, "detail": {"field": "timezone"}}
    assert admin.app.state.config_path.read_text() == text
    assert Places(admin.app.state.state).list() == store
    assert fake_rows(admin, in_use) == before_rows
    assert zone_audit(admin) == [f"{in_use} none>{BERLIN}"]


def test_a_listed_name_without_a_zones_shape_is_refused(admin, monkeypatch):
    """The device's list is trusted for which names exist, not for their shape: a name the file couldn't hold back is
    refused as one the device doesn't know."""
    in_use = first_place(admin)
    monkeypatch.setattr(admin.app.state.fake_clock, "list_timezones", lambda: [NEW_YORK, "Not a zone!"])
    r = put_zone(admin, in_use, "Not a zone!")
    assert r.status_code == 422 and r.json()["error"]["detail"] == {"field": "timezone"}
    assert stored_zone(admin, in_use) is None and file_zone(admin) is NO_KEY


def test_an_unreadable_zone_list_is_the_date_and_time_pages_500(admin, monkeypatch):
    in_use = first_place(admin)

    def unreadable():
        raise RuntimeError("timedatectl list-timezones failed with exit status 1")

    monkeypatch.setattr(admin.app.state.fake_clock, "list_timezones", unreadable)
    r = put_zone(admin, in_use, NEW_YORK)
    assert r.status_code == 500
    assert r.json()["error"]["message"] == "The device's list of time zones couldn't be read."
    assert stored_zone(admin, in_use) is None
    assert put_zone(admin, in_use, None).status_code == 200  # clearing needs no list


def test_put_sets_the_zone_of_the_place_in_use(admin):
    in_use = first_place(admin)
    r = put_zone(admin, in_use, NEW_YORK)
    assert r.status_code == 200, r.text
    assert r.json()["id"] == in_use and r.json()["timezone"] == NEW_YORK
    assert stored_zone(admin, in_use) == NEW_YORK
    assert file_zone(admin) == NEW_YORK
    assert len(fake_rows(admin, in_use)) == 2 and row_zones(admin, in_use) == {NEW_YORK}
    assert zone_audit(admin) == [f"{in_use} none>{NEW_YORK}"]
    assert survey(places(admin), in_use)["timezone"] == NEW_YORK


def test_a_change_keeps_every_deployment_id(admin):
    in_use = first_place(admin)
    before = deployment_ids(admin, in_use)
    for zone in (NEW_YORK, TOKYO, None):
        assert put_zone(admin, in_use, zone).status_code == 200
        places(admin)  # and the reconcile after it
        assert deployment_ids(admin, in_use) == before, zone
        assert row_zones(admin, in_use) == {zone}


def test_put_clears_the_zone(admin):
    in_use = first_place(admin)
    assert put_zone(admin, in_use, NEW_YORK).status_code == 200
    r = put_zone(admin, in_use, None)
    assert r.status_code == 200, r.text
    assert r.json()["timezone"] is None and stored_zone(admin, in_use) is None
    assert file_zone(admin) is None  # the key stays, blank
    assert row_zones(admin, in_use) == {None}
    assert zone_audit(admin) == [f"{in_use} none>{NEW_YORK}", f"{in_use} {NEW_YORK}>none"]


def test_put_on_a_used_place_rewrites_its_rows_and_not_the_file(admin):
    old = first_place(admin)
    place = create(admin)
    deploy(admin, place["id"])
    text = admin.app.state.config_path.read_text()
    r = put_zone(admin, old, TOKYO)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "used" and r.json()["timezone"] == TOKYO
    assert all(row["entryEndDateTime"] is not None for row in fake_rows(admin, old))
    assert row_zones(admin, old) == {TOKYO}
    assert row_zones(admin, place["id"]) == {None}
    assert admin.app.state.config_path.read_text() == text


def test_a_planned_place_needs_no_nodered(admin, monkeypatch):
    first_place(admin)
    planned = create(admin)
    called = nodered_down(monkeypatch, admin)
    r = put_zone(admin, planned["id"], TOKYO)
    assert r.status_code == 200, r.text
    assert r.json()["timezone"] == TOKYO and stored_zone(admin, planned["id"]) == TOKYO
    assert called == []
    assert zone_audit(admin) == [f"{planned['id']} none>{TOKYO}"]


def test_a_change_without_nodered_answers_502_and_keeps_the_change(admin, monkeypatch):
    in_use = first_place(admin)
    called = nodered_down(monkeypatch, admin)
    r = put_zone(admin, in_use, NEW_YORK)
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "nodered_error"
    assert r.json()["error"]["message"].startswith(ZONE_502)
    assert called == [(in_use, NEW_YORK)]
    assert stored_zone(admin, in_use) == NEW_YORK
    assert file_zone(admin) == NEW_YORK
    assert zone_audit(admin) == [f"{in_use} none>{NEW_YORK}"]


def test_saving_the_same_zone_again_rewrites_the_rows(admin, monkeypatch):
    """On a used place, whose rows have all ended, so nothing but the endpoint rewrites them."""
    old = first_place(admin)
    deploy(admin, create(admin)["id"])
    nodered_down(monkeypatch, admin)
    assert put_zone(admin, old, BERLIN).status_code == 502
    monkeypatch.undo()
    assert row_zones(admin, old) == {None}
    r = put_zone(admin, old, BERLIN)
    assert r.status_code == 200, r.text
    assert row_zones(admin, old) == {BERLIN}
    assert zone_audit(admin) == [f"{old} none>{BERLIN}"]


def test_put_refuses_a_file_that_names_another_place(admin, monkeypatch):
    from tm_control.modules.location import reconcile

    in_use = first_place(admin)
    other = create(admin)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace(f"survey_id: {in_use}\n", f"survey_id: {other['id']}\n"))
    monkeypatch.setattr(reconcile, "ensure", lambda *args, **kwargs: None)  # a hand edit after the reconcile
    text = path.read_text()
    before_rows = fake_rows(admin, in_use) + fake_rows(admin, other["id"])  # after the fake followed the edit
    r = put_zone(admin, in_use, NEW_YORK)
    assert r.status_code == 409 and r.json()["error"]["code"] == "config_changed"
    assert path.read_text() == text
    assert stored_zone(admin, in_use) is None
    assert fake_rows(admin, in_use) + fake_rows(admin, other["id"]) == before_rows
    assert zone_audit(admin) == []


def test_put_needs_an_admin_and_a_known_place(claimed_client, login):
    login(claimed_client, *ADMIN)
    in_use = first_place(claimed_client)
    assert put_zone(claimed_client, "00000000-si", NEW_YORK).status_code == 404
    assert put_zone(claimed_client, "not-an-id", NEW_YORK).status_code == 404
    r = claimed_client.put(f"/api/v1/surveys/{in_use}/timezone", json={}, headers=ORIGIN)
    assert r.status_code == 422  # the key is required; null clears
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    assert put_zone(claimed_client, in_use, NEW_YORK).status_code == 403
    claimed_client.cookies.clear()
    assert put_zone(claimed_client, in_use, NEW_YORK).status_code == 401
    assert stored_zone(claimed_client, in_use) is None


def test_deploying_writes_the_places_zone(admin):
    first_place(admin)
    zoned = create(admin, timezone=TOKYO)
    result = deploy(admin, zoned["id"])
    assert file_zone(admin) == TOKYO
    started = {row["id"] for row in result["deployments"]}
    assert len(started) == 2
    assert {row["id"]: row["timezone"] for row in fake_rows(admin, zoned["id"])} == dict.fromkeys(started, TOKYO)

    plain = create(admin)
    deploy(admin, plain["id"])
    assert file_zone(admin) is None  # blanked, not left as the last place's
    assert row_zones(admin, plain["id"]) == {None}
    assert row_zones(admin, zoned["id"]) == {TOKYO}


def test_get_surveys_answers_the_clocks_zone(admin, monkeypatch):
    assert places(admin)["clock_timezone"] == "America/Los_Angeles"  # fake mode's clock
    admin.app.state.fake_clock.timezone = TOKYO
    assert places(admin)["clock_timezone"] == TOKYO
    monkeypatch.setattr(admin.app.state.fake_clock, "show", lambda: None)  # a clock that can't be read
    state = places(admin)
    assert state["clock_timezone"] is None and state["map"]["region"] is None


def test_the_export_has_a_zone_column(admin):
    zoned = create(admin, "Zoned", timezone=NEW_YORK)
    plain = create(admin, "Plain", lat=None, lon=None)
    lines = export(admin).text.splitlines()
    assert lines[0] == "survey_id,lat,lon,timezone,status,created_at,updated_at"
    line = next(line for line in lines if line.startswith(zoned["id"] + ","))
    assert line.startswith(f"{zoned['id']},45.52252,-122.69120,{NEW_YORK},planned,")
    line = next(line for line in lines if line.startswith(plain["id"] + ","))
    assert line.startswith(f"{plain['id']},,,,planned,")


def test_the_import_takes_a_zone_column(admin):
    first_place(admin)
    text = f"description,lat,lon,timezone\nA,,,{NEW_YORK}\nB,,, \n"
    r = admin.post("/api/v1/surveys/import", json={"csv": text}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["errors"] == []
    assert [(row["description"], row["timezone"]) for row in r.json()["rows"]] == [("A", NEW_YORK), ("B", None)]

    text = f"description,lat,lon,picam_h265,timezone\nC,,,90, {TOKYO} \nD,,,,\n"
    r = admin.post("/api/v1/surveys/import", json={"csv": text}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["errors"] == []
    found = r.json()["rows"]
    assert [(row["headings"], row["timezone"]) for row in found] == [([heading(CAMERA, 90)], TOKYO), ([], None)]
    r = admin.post("/api/v1/surveys/import", json={"csv": text, "dry_run": False}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    created = r.json()["created"]
    assert [stored_zone(admin, survey_id) for survey_id in created] == [TOKYO, None]
    assert survey(places(admin), created[0])["headings"] == [heading(CAMERA, 90)]


def test_the_import_refuses_an_unknown_zone_by_column(admin):
    first_place(admin)
    text = f"description,lat,lon,timezone,picam_h265\nA,,,{UNKNOWN},n\nB,,,not a zone!,\nC,,,{BERLIN},\n"
    r = admin.post("/api/v1/surveys/import", json={"csv": text}, headers=ORIGIN)
    assert r.status_code == 200
    assert r.json()["errors"] == [
        {"line": 2, "message": "The time zone isn't one the device knows."},
        {"line": 3, "message": "The time zone isn't one the device knows."},
    ]
    assert [row["timezone"] for row in r.json()["rows"]] == [BERLIN]
    for part in ("Mars", "Olympus", "not a zone"):
        assert part not in r.text.replace(text, "")
    r = admin.post("/api/v1/surveys/import", json={"csv": text, "dry_run": False}, headers=ORIGIN)
    assert r.status_code == 422
    assert len(places(admin)["surveys"]) == 1
    text = "description,lat,lon,timezone,timezone\nA,,,,\n"
    errors = admin.post("/api/v1/surveys/import", json={"csv": text}, headers=ORIGIN).json()["errors"]
    assert errors == [{"line": 1, "message": "Column 5 is a second timezone column."}]


def test_a_zone_never_reaches_a_log_line(admin, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    in_use = first_place(admin)
    answers = [
        put_zone(admin, in_use, NEW_YORK),
        put_zone(admin, in_use, UNKNOWN),
        admin.post("/api/v1/surveys", json={"headings": [], "timezone": UNKNOWN}, headers=ORIGIN),
        admin.post("/api/v1/surveys/import", json={"csv": f"description,lat,lon,timezone\nA,,,{UNKNOWN}\n",
                                                   "dry_run": False}, headers=ORIGIN),
    ]
    nodered_down(monkeypatch, admin)
    answers.append(put_zone(admin, in_use, TOKYO))
    places(admin)
    assert [r.status_code for r in answers] == [200, 422, 422, 422, 502]
    for r in answers[1:]:
        for zone in (NEW_YORK, TOKYO, "Mars", "Olympus"):
            assert zone not in r.text
    assert caplog.records
    for record in caplog.records:
        message = record.getMessage()
        for zone in (NEW_YORK, TOKYO, "Mars", "Olympus", "New_York", "Tokyo"):
            assert zone not in message


# Reference pictures the device takes on its own (data-pack PR 3b)


def second_camera(client) -> str:
    """Add the fake Frigate's other camera as an enabled entry; its neutral name."""
    r = client.post(
        "/api/v1/cameras",
        json={"frigate_camera": "oak_ave_tele", "enabled": True, "camera_radar": None, "plate_recognizer": None},
        headers=JSON_HEADERS,
    )
    assert r.status_code == 200, r.text
    return next(row["name"] for row in r.json()["rows"] if row["frigate_camera"] == "oak_ave_tele")


def waiting_takes(client) -> list[tuple[str, str, str]]:
    """Every waiting take as (place, camera, reason), sorted."""
    return sorted((t.survey_id, t.camera, t.reason) for t in Takes(client.app.state.state).waiting())


def deploy_keeping(client, survey_id, keep=None, headings=()):
    body = {"headings": list(headings)} | ({} if keep is None else {"keep_pictures": keep})
    r = client.post(f"/api/v1/surveys/{survey_id}/deploy", json=body, headers=ORIGIN)
    assert r.status_code == 200, r.text
    return r.json()


def switch(client, survey_id, keep, **extra):
    return client.put(f"/api/v1/surveys/{survey_id}/pictures", json={"keep": keep, **extra}, headers=ORIGIN)


def kept_picture(client) -> dict:
    found = client.post("/api/v1/cameras/picam_h265/reference", headers=JSON_HEADERS).json()
    r = client.post(f"/api/v1/cameras/picam_h265/reference/{found['ticket']}/keep", headers=JSON_HEADERS)
    assert r.status_code == 201, r.text
    return r.json()


def test_a_place_keeps_no_pictures_until_asked(admin):
    in_use = first_place(admin)
    other = create(admin)
    assert [s["keep_pictures"] for s in places(admin)["surveys"]] == [False, False]
    deploy(admin, other["id"])  # a deploy that doesn't say
    deploy(admin, in_use)
    assert [s["keep_pictures"] for s in places(admin)["surveys"]] == [False, False]
    assert waiting_takes(admin) == []


def test_deploy_with_the_box_ticked_starts_a_take_for_each_camera(admin):
    old = first_place(admin)
    other_camera = second_camera(admin)
    place = create(admin)
    deploy_keeping(admin, place["id"], True)
    assert waiting_takes(admin) == sorted([
        (place["id"], "picam_h265", "deployed"), (place["id"], other_camera, "deployed"),
    ])  # the radar has none
    assert survey(places(admin), place["id"])["keep_pictures"] is True
    assert survey(places(admin), old)["keep_pictures"] is False
    boot = admin.app.state.clock.boot_id()
    assert Places(admin.app.state.state).affirmed(place["id"]) == boot
    assert audit_rows(admin)[-2:] == [("survey.deploy", place["id"]), ("survey.pictures_on", place["id"])]


def test_deploy_without_the_key_keeps_the_places_choice(admin):
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    other = create(admin)["id"]
    deploy(admin, other)  # flag off here
    assert waiting_takes(admin) == []
    deploy(admin, first)  # back, and nothing said: the place's own choice stands
    assert survey(places(admin), first)["keep_pictures"] is True
    assert waiting_takes(admin) == [(first, "picam_h265", "deployed")]


def test_deploy_with_it_off_drops_the_places_takes(admin):
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    assert waiting_takes(admin) == [(first, "picam_h265", "opted_in")]
    deploy_keeping(admin, first, False)
    assert survey(places(admin), first)["keep_pictures"] is False
    assert waiting_takes(admin) == []


def test_a_redeploy_that_changes_one_heading_starts_that_cameras_take_only(admin):
    first = first_place(admin)
    other_camera = second_camera(admin)
    assert switch(admin, first, True).status_code == 200
    Takes(admin.app.state.state).keep_only(None)
    deploy(admin, first, [heading(("cameras", other_camera), 90)])
    assert waiting_takes(admin) == [(first, other_camera, "deployed")]
    deploy(admin, first)  # nothing changed: nothing starts, and nothing is moved
    assert waiting_takes(admin) == [(first, other_camera, "deployed")]


def test_a_redeploy_that_turns_the_box_on_is_an_opt_in(admin):
    first = first_place(admin)
    other_camera = second_camera(admin)
    deploy_keeping(admin, first, True)
    assert waiting_takes(admin) == sorted([(first, "picam_h265", "opted_in"), (first, other_camera, "opted_in")])
    assert survey(places(admin), first)["keep_pictures"] is True
    # a redeploy with the box still ticked is no opt-in: no heading changed, so no take starts
    Takes(admin.app.state.state).keep_only(None)
    deploy_keeping(admin, first, True)
    assert waiting_takes(admin) == []


def test_a_radar_gets_no_take(admin):
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    Takes(admin.app.state.state).keep_only(None)
    deploy(admin, first, [heading(RADAR, 90)])
    assert waiting_takes(admin) == []
    place = create(admin)["id"]
    deploy_keeping(admin, place, True)
    assert {camera for _, camera, _ in waiting_takes(admin)} == {"picam_h265"}


def test_deploying_another_place_drops_the_old_places_takes(admin):
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    assert len(waiting_takes(admin)) == 1
    other = create(admin)["id"]
    deploy(admin, other)  # the new place keeps none
    assert waiting_takes(admin) == []
    assert switch(admin, other, True).status_code == 200
    deploy_keeping(admin, first)  # and back: the old place's flag is still on
    assert waiting_takes(admin) == [(first, "picam_h265", "deployed")]


@pytest.mark.parametrize("case", ["on", "on_twice", "off", "off_deleting", "off_deleting_none", "other_place",
                                  "viewer"])
def test_the_switch(admin, case, login):
    first = first_place(admin)
    if case == "viewer":
        Users(admin.app.state.state).create(*VIEWER, "viewer")
        login(admin, *VIEWER)
        assert switch(admin, first, True).status_code == 403
        assert Places(admin.app.state.state).get(first).keep_pictures is False
        assert waiting_takes(admin) == []
        return
    if case == "other_place":
        other = create(admin)["id"]
        r = switch(admin, other, True)
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_in_use"
        assert survey(places(admin), other)["keep_pictures"] is False and waiting_takes(admin) == []
        return
    r = switch(admin, first, True)
    assert r.status_code == 200 and r.json()["keep_pictures"] is True and r.json()["id"] == first
    assert waiting_takes(admin) == [(first, "picam_h265", "opted_in")]
    boot = admin.app.state.clock.boot_id()
    assert Places(admin.app.state.state).affirmed(first) == boot
    if case == "on":
        return
    if case == "on_twice":
        Takes(admin.app.state.state).keep_only(None)
        Places(admin.app.state.state).affirm(first, "an-older-boot")
        assert switch(admin, first, True).status_code == 200
        assert waiting_takes(admin) == []  # none started, and nothing re-affirmed
        assert Places(admin.app.state.state).affirmed(first) == "an-older-boot"
        return
    picture = kept_picture(admin) if case == "off_deleting" else None
    directory = admin.app.state.pictures.root / picture["id"] if picture else None
    r = switch(admin, first, False, delete_stored=case.startswith("off_deleting"))
    assert r.status_code == 200 and r.json()["keep_pictures"] is False
    assert waiting_takes(admin) == []  # the takes went in every case
    if case == "off":
        kept_picture(admin)
        assert admin.app.state.pictures.total()[0] == 1  # off alone deletes none
    elif case == "off_deleting":
        assert admin.app.state.pictures.total() == (0, 0) and not directory.exists()
        assert r.json()["pictures"] == 0


def test_off_alone_keeps_the_pictures(admin):
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    picture = kept_picture(admin)
    assert switch(admin, first, False).status_code == 200
    assert admin.app.state.pictures.get(picture["id"]) is not None
    assert (admin.app.state.pictures.root / picture["id"]).is_dir()
    assert survey(places(admin), first)["pictures"] == 1


def handed_over(client, picture_id) -> str:
    """A hand-over folder of the picture, as a download would make it; its drop is never started."""
    app_state = client.app.state
    app_state.handover.later = lambda delay, call: None
    stored = app_state.pictures.get(picture_id)
    return app_state.handover.make([(stored, app_state.pictures.shot(stored, None))], with_location=False)


def test_deleting_a_place_removes_the_waiting_folders(admin):
    old = first_place(admin)
    handed_over(admin, kept_picture(admin)["id"])
    handover = admin.app.state.handover
    deploy(admin, create(admin)["id"])
    assert len(handover.waiting()) == 1
    assert admin.delete(f"/api/v1/surveys/{old}", headers=JSON_HEADERS).status_code == 204
    assert handover.waiting() == [] and handover.root.is_dir()


@pytest.mark.parametrize("delete_stored", [True, False])
def test_turning_pictures_off_with_the_stored_ones_deleted_removes_the_waiting_folders(admin, delete_stored):
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    handed_over(admin, kept_picture(admin)["id"])
    handover = admin.app.state.handover
    assert switch(admin, first, False, delete_stored=delete_stored).status_code == 200
    assert len(handover.waiting()) == (0 if delete_stored else 1)  # off alone keeps the pictures and the folder


def test_a_clear_that_fails_logs_only_its_class_and_the_deletes_stand(admin, monkeypatch, caplog):
    from tm_control.modules.pictures.handover import Handover

    def clear(self):
        raise PermissionError(13, "placeholder-disk-text", f"/var/lib/tm-control/handover/{'0' * 32}")

    monkeypatch.setattr(Handover, "clear", clear)
    caplog.set_level(logging.DEBUG)
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    kept_picture(admin)
    r = switch(admin, first, False, delete_stored=True)
    assert r.status_code == 200 and admin.app.state.pictures.total() == (0, 0)
    deploy(admin, create(admin)["id"])
    assert admin.delete(f"/api/v1/surveys/{first}", headers=JSON_HEADERS).status_code == 204
    messages = [record.getMessage() for record in caplog.records if "handover" in record.getMessage()]
    assert messages == ["pictures handover clear failed: PermissionError"] * 2
    assert all(record.exc_info is None for record in caplog.records)
    assert "placeholder-disk-text" not in caplog.text and "0" * 32 not in caplog.text


def broken_after_one_directory(client, picture_id):
    """A Pictures.delete_place that removes one picture's directory, then fails, as a disk error part-way would."""
    from tm_control.modules.pictures import store as store_module

    def broken(self, survey_id):
        store_module._remove(self._dir(picture_id))
        raise OSError(errno.EIO, "placeholder-disk-text", "/var/lib/tm-control/pictures/placeholder-id")

    return broken


def test_a_delete_that_fails_part_way_still_clears_the_waiting_folders_of_a_place(admin, monkeypatch):
    old = first_place(admin)
    picture = kept_picture(admin)
    handed_over(admin, picture["id"])
    handover = admin.app.state.handover
    deploy(admin, create(admin)["id"])
    assert len(handover.waiting()) == 1
    monkeypatch.setattr(Pictures, "delete_place", broken_after_one_directory(admin, picture["id"]))
    r = admin.delete(f"/api/v1/surveys/{old}", headers=JSON_HEADERS)
    assert r.status_code == 500 and r.json()["error"]["code"] == "storage"
    assert handover.waiting() == [] and handover.root.is_dir()


def test_a_delete_that_fails_part_way_still_clears_the_waiting_folders_of_the_switch(admin, monkeypatch):
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    picture = kept_picture(admin)
    handed_over(admin, picture["id"])
    handover = admin.app.state.handover
    assert len(handover.waiting()) == 1
    monkeypatch.setattr(Pictures, "delete_place", broken_after_one_directory(admin, picture["id"]))
    r = switch(admin, first, False, delete_stored=True)
    assert r.status_code == 500 and r.json()["error"]["code"] == "storage"
    assert handover.waiting() == [] and handover.root.is_dir()


def test_the_switchs_audit_rows(admin):
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    assert switch(admin, first, True).status_code == 200  # on again: no second row
    kept_picture(admin)
    kept_picture(admin)
    assert switch(admin, first, False).status_code == 200
    assert switch(admin, first, True).status_code == 200
    assert switch(admin, first, False, delete_stored=True).status_code == 200
    assert switch(admin, first, True).status_code == 200
    assert switch(admin, first, False, delete_stored=True).status_code == 200  # none left to delete
    pictures_rows = [row for row in audit_rows(admin) if row[0].startswith("survey.pictures_")]
    assert pictures_rows == [
        ("survey.pictures_on", first),
        ("survey.pictures_off", first),
        ("survey.pictures_on", first),
        ("survey.pictures_off", f"{first} deleted 2"),
        ("survey.pictures_on", first),
        ("survey.pictures_off", first),
    ]


def test_a_deploy_that_turns_the_box_on_or_off_is_audited(admin):
    first = first_place(admin)
    other = create(admin)["id"]
    deploy_keeping(admin, first, True)  # the place in use, on
    assert audit_rows(admin)[-2:] == [("survey.deploy", first), ("survey.pictures_on", first)]
    deploy_keeping(admin, first, False)  # and off again
    assert audit_rows(admin)[-2:] == [("survey.deploy", first), ("survey.pictures_off", first)]
    deploy_keeping(admin, other, True)  # a move to another place, on
    assert audit_rows(admin)[-2:] == [("survey.deploy", other), ("survey.pictures_on", other)]
    deploy_keeping(admin, first)  # a move back, the key not sent: first's flag is off and stays
    assert audit_rows(admin)[-1] == ("survey.deploy", first)
    assert switch(admin, first, True).status_code == 200
    deploy_keeping(admin, other, False)  # a move, the box unticked
    assert audit_rows(admin)[-2:] == [("survey.deploy", other), ("survey.pictures_off", other)]
    pictures = [row for row in audit_rows(admin) if row[0].startswith("survey.pictures_")]
    assert all(" " not in detail for _, detail in pictures)  # a deploy deletes nothing, so no count


def test_a_deploy_that_leaves_the_choice_writes_no_pictures_row(admin):
    first = first_place(admin)
    other = create(admin)["id"]
    deploy(admin, other)  # the key absent, flag off
    deploy_keeping(admin, first, False)  # sent, with the value the place already has
    deploy_keeping(admin, first)  # absent again
    assert not [row for row in audit_rows(admin) if row[0].startswith("survey.pictures_")]
    assert switch(admin, first, True).status_code == 200
    before = len(audit_rows(admin))
    deploy_keeping(admin, first)  # absent, flag on
    deploy_keeping(admin, first, True)  # sent as it is
    deploy_keeping(admin, other)
    deploy_keeping(admin, first)  # back to the place that keeps them, key absent
    assert [row[0] for row in audit_rows(admin)[before:]].count("survey.pictures_on") == 0
    assert [row[0] for row in audit_rows(admin)[before:]].count("survey.pictures_off") == 0


def test_a_failed_delete_still_writes_the_off_row(admin, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    kept_picture(admin)
    path = "/var/lib/tm-control/pictures/placeholder-id/clean.jpg"

    def broken(*args, **kwargs):
        raise OSError(errno.EIO, "placeholder-disk-text", path)

    monkeypatch.setattr(Pictures, "delete_place", broken)
    r = switch(admin, first, False, delete_stored=True)
    assert r.status_code == 500 and r.json()["error"]["code"] == "storage"
    assert Places(admin.app.state.state).get(first).keep_pictures is False
    assert waiting_takes(admin) == []
    assert audit_rows(admin)[-1] == ("survey.pictures_off", first)
    assert path not in r.text and "placeholder" not in r.text
    assert all(path not in record.getMessage() for record in caplog.records)
    monkeypatch.undo()
    assert switch(admin, first, False, delete_stored=True).status_code == 200  # asking again finishes it
    assert audit_rows(admin)[-1] == ("survey.pictures_off", f"{first} deleted 1")


def test_a_heading_correction_starts_nothing(admin):
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    Takes(admin.app.state.state).keep_only(None)
    camera_row = next(row for row in rows(admin, first) if row["sensor_type"] == "cameras")
    r = admin.post(
        f"/api/v1/surveys/{first}/deployments/{camera_row['id']}/heading", json={"heading_deg": 225}, headers=ORIGIN
    )
    assert r.status_code == 200, r.text
    assert waiting_takes(admin) == []


def test_a_location_or_time_zone_correction_starts_nothing(admin):
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    Takes(admin.app.state.state).keep_only(None)
    r = admin.post(f"/api/v1/surveys/{first}/location", json={"lat": 45.0, "lon": -122.0}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    r = admin.put(f"/api/v1/surveys/{first}/timezone", json={"timezone": "America/Los_Angeles"}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert waiting_takes(admin) == []


def test_the_switch_names_no_camera_or_place_in_a_log_line(admin, caplog):
    caplog.set_level(logging.DEBUG)
    first = first_place(admin)
    assert switch(admin, first, True).status_code == 200
    assert switch(admin, first, False, delete_stored=True).status_code == 200
    assert switch(admin, "bbbbbbbb-si", True).status_code == 404
    ours = [record for record in caplog.records if record.name.startswith("tm_control")]  # httpx logs the URL
    for record in ours:
        assert first not in record.getMessage() and "picam_h265" not in record.getMessage()


# The public map: one place's display (PUT /surveys/{id}/map) and what GET /surveys answers about it


def map_live(client, live: bool = True) -> None:
    manifest = client.app.state.manifest
    sharing = dataclasses.replace(manifest.sharing, public_map_live=live)
    client.app.state.manifest = manifest.model_copy(update={"sharing": sharing})


def map_on(client, **changes) -> None:
    """Make the map live, set a placeholder token, and save Share data, the public map, and the level for Traffic
    Monitor's server (approximate 4 unless `changes` say another level)."""
    map_live(client)
    client.app.state.secrets.entered[THINGSBOARD_ACCESS_TOKEN] = "tb-placeholder-0001"
    choice = {
        "target": "maintainer", "enabled": True, "location": "approximate", "size": 4, "public_map": True,
        "notice_version": client.app.state.notice.version, **changes,
    }
    if choice["size"] is None:  # the size is kept for an approximate location only; the body wants one
        choice["size"] = 8
    r = client.put("/api/v1/sharing", json=choice, headers=ORIGIN)
    assert r.status_code == 200, r.text


def put_map(client, survey_id, display, size):
    return client.put(f"/api/v1/surveys/{survey_id}/map", json={"display": display, "size": size}, headers=ORIGIN)


def refused(r, status: int, code: str, field: str | None = None) -> dict:
    assert r.status_code == status, r.text
    found = r.json()["error"]
    assert found["code"] == code, found
    if field is not None:
        assert found["detail"] == {"field": field}, found
    return found


def used_at_the_docs_point(client) -> str:
    place = create(client)
    deploy(client, place["id"])
    return place["id"]


def listed(client) -> dict:
    return file_data(client).get("sharing", {}).get("public_places") or {}


def map_audit(client) -> list:
    return [row for row in audit_rows(client) if row[0] == "survey.map"]


def test_setting_a_places_map_display_lists_it_in_the_same_save(admin):
    map_on(admin)
    here = used_at_the_docs_point(admin)
    r = put_map(admin, here, "area", 4)
    assert r.status_code == 200, r.text
    assert r.json()["map"] == {"display": "area", "size": 4, "listed": True}
    entry = listed(admin)[here]  # before any other request: the file holds it as this save left it
    assert (entry["mode"], entry["lat"], entry["lon"], entry["radius_m"]) == ("area", 45.5225, -122.6925, 340)
    assert map_audit(admin) == [("survey.map", f"{here} display=area size=4")]


def test_an_unchanged_choice_writes_nothing(admin):
    map_on(admin)
    here = used_at_the_docs_point(admin)
    assert put_map(admin, here, "area", 4).status_code == 200
    files, rows_before = backups(admin), all_audit_rows(admin)
    r = put_map(admin, here, "area", 4)
    assert r.status_code == 200, r.text
    assert r.json()["map"] == {"display": "area", "size": 4, "listed": True}
    assert backups(admin) == files
    assert all_audit_rows(admin) == rows_before


@pytest.mark.parametrize(("display", "size", "field"), [("area", 2, "size"), ("exact", 4, "display"), ("off", 2, "size")])
def test_a_place_is_never_set_finer_than_the_server_receives(admin, display, size, field):
    map_on(admin)  # approximate 4
    here = used_at_the_docs_point(admin)
    files, rows_before = backups(admin), all_audit_rows(admin)
    found = refused(put_map(admin, here, display, size), 422, "validation", field)
    assert found["message"] == "A place can't show more exactly than the server receives."
    assert Places(admin.app.state.state).get(here).shown_as is None
    assert listed(admin) == {}
    assert backups(admin) == files
    assert all_audit_rows(admin) == rows_before


def test_no_location_allows_nothing_but_off(admin):
    map_on(admin, location="none", size=None)
    here = used_at_the_docs_point(admin)
    refused(put_map(admin, here, "area", 8), 422, "validation", "display")
    assert put_map(admin, here, "off", 8).status_code == 200


def kept(client) -> tuple:
    """Everything a refused map request must leave alone: the file's backups (one is made by every write), the audit
    rows, and each place's stored display."""
    return (backups(client), all_audit_rows(client), [
        (each.id, each.shown_as) for each in Places(client.app.state.state).list()
    ])


def test_the_refusals_of_a_places_map(admin):
    first = first_place(admin)
    assert admin.put("/api/v1/surveys/00000000-si/map", json={"display": "off", "size": 8}, headers=ORIGIN
                     ).status_code == 404
    before = kept(admin)
    found = refused(put_map(admin, first, "area", 8), 409, "map_off")  # the map is off
    assert found["message"] == "Turn on the public map on the Sharing page first."
    assert kept(admin) == before
    map_on(admin, location="exact", size=None)
    planned = create(admin)["id"]
    before = kept(admin)
    found = refused(put_map(admin, planned, "area", 8), 409, "not_used")
    assert found["message"] == "A planned place is chosen for when you deploy it."
    assert kept(admin) == before
    nowhere = create(admin, description="Nowhere", lat=None, lon=None)["id"]
    deploy(admin, nowhere)
    before = kept(admin)
    found = refused(put_map(admin, nowhere, "area", 8), 409, "no_location")
    assert found["message"] == "This place has no location, so there is nothing to show."
    assert kept(admin) == before
    assert put_map(admin, nowhere, "off", 8).status_code == 200  # nothing to show is a choice a place with none may make
    deploy(admin, planned)  # the first place is a used one now
    before = kept(admin)
    found = refused(put_map(admin, first, "exact", 8), 409, "not_here")
    assert found["message"] == "The street block is chosen while the device is at the place."
    assert kept(admin) == before
    assert put_map(admin, first, "area", 8).status_code == 200
    assert Places(admin.app.state.state).get(planned).shown_as is None


def test_a_viewer_may_not_set_a_places_map(admin, claimed_client, login):
    first = first_place(admin)
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    assert put_map(claimed_client, first, "off", 8).status_code == 403


def test_a_used_place_can_be_shown_as_an_area_and_turned_off(admin):
    map_on(admin)
    old = used_at_the_docs_point(admin)
    here = deploy_another(admin)
    assert old not in listed(admin)
    assert put_map(admin, old, "area", 8).status_code == 200
    assert listed(admin)[old]["mode"] == "area"
    assert put_map(admin, old, "off", 8).status_code == 200
    assert old not in listed(admin)
    assert Places(admin.app.state.state).get(old).shown_as == MapDisplay("off", 8)
    assert here != old


def deploy_another(client) -> str:
    place = create(client, description="Another", lat=45.0, lon=-122.0)
    deploy(client, place["id"])
    return place["id"]


def test_a_place_shown_as_its_block_keeps_it_after_the_unit_moves(admin):
    map_on(admin, location="exact", size=None)
    here = used_at_the_docs_point(admin)
    assert put_map(admin, here, "exact", 2).status_code == 200
    assert listed(admin)[here]["mode"] == "block"
    deploy_another(admin)
    state = places(admin)
    assert survey(state, here)["status"] == "used"
    assert survey(state, here)["map"] == {"display": "exact", "size": 2, "listed": True}
    assert listed(admin)[here]["mode"] == "block"
    assert put_map(admin, here, "exact", 1).status_code == 200  # already its block: the size may change


def test_places_answer_their_map_display_and_where_a_deploy_would_start(admin):
    map_on(admin)
    here = used_at_the_docs_point(admin)
    assert put_map(admin, here, "area", 4).status_code == 200
    planned = create(admin, description="Planned")["id"]
    state = places(admin)
    assert survey(state, planned)["map"] == {"display": None, "size": None, "listed": False}
    assert survey(state, planned)["map_start"] == {"display": "area", "size": 4, "source": "last_place"}
    assert survey(state, here)["map_start"] == {"display": "area", "size": 4, "source": "own"}
    other = deploy_another(admin)  # the place in use has no display of its own: the default (area 8, held to 4)
    state = places(admin)
    assert survey(state, other)["map_start"] == {"display": "area", "size": 8, "source": "default"}
    assert survey(state, planned)["map_start"] == {"display": "area", "size": 8, "source": "default"}
    assert survey(state, here)["map_start"] == {"display": "area", "size": 4, "source": "own"}
    assert put_map(admin, other, "off", 8).status_code == 200
    state = places(admin)
    assert survey(state, other)["map_start"] == {"display": "off", "size": 8, "source": "own"}
    assert survey(state, planned)["map_start"] == {"display": "off", "size": 8, "source": "last_place"}


def test_a_new_place_starts_at_the_default_held_to_the_level(admin):
    map_on(admin, size=8)
    assert admin.put("/api/v1/sharing/default", json={"location": "approximate", "size": 2}, headers=ORIGIN
                     ).status_code == 200
    planned = create(admin, description="Planned")["id"]
    assert survey(places(admin), planned)["map_start"] == {"display": "area", "size": 8, "source": "default"}


def test_map_start_is_null_while_the_map_is_off(admin):
    first = first_place(admin)
    state = places(admin)
    assert all(each["map_start"] is None for each in state["surveys"])
    assert survey(state, first)["map"] == {"display": None, "size": None, "listed": False}
    map_on(admin)
    assert survey(places(admin), first)["map_start"] is not None
    assert admin.put("/api/v1/sharing", json={
        "target": "maintainer", "enabled": True, "location": "approximate", "size": 4, "public_map": False,
        "notice_version": admin.app.state.notice.version,
    }, headers=ORIGIN).status_code == 200
    assert survey(places(admin), first)["map_start"] is None


def test_the_state_says_what_the_map_allows(admin):
    state = places(admin)["public_map"]
    assert state == {
        "live": False, "on": False, "target": "maintainer", "limit": {"display": "area", "size": 8}, "shown": 0,
        "left_out": 0,
    }
    map_on(admin)
    assert places(admin)["public_map"] == {
        "live": True, "on": True, "target": "maintainer", "limit": {"display": "area", "size": 4}, "shown": 0,
        "left_out": 0,
    }
    map_on(admin, location="exact", size=None)
    assert places(admin)["public_map"]["limit"] == {"display": "exact", "size": 1}
    map_on(admin, location="none", size=None)
    assert places(admin)["public_map"]["limit"] == {"display": "off", "size": None}
    map_live(admin, False)
    assert places(admin)["public_map"]["live"] is False


def test_the_state_counts_the_places_left_out(admin):
    map_on(admin)
    here = used_at_the_docs_point(admin)
    assert put_map(admin, here, "area", 4).status_code == 200
    deploy_another(admin)  # the place in use is mirrored from the file, so spoil a used one
    assert places(admin)["public_map"]["shown"] == 1
    con = sqlite3.connect(admin.app.state.state.path)
    with con:
        con.execute("UPDATE surveys SET lat = 95 WHERE id = ?", (here,))
    con.close()
    state = places(admin)
    assert (state["public_map"]["shown"], state["public_map"]["left_out"]) == (1, 1)
    assert survey(state, here)["map"] == {"display": "area", "size": 4, "listed": False}


def test_no_place_or_point_is_logged_or_audited_by_the_map(admin, caplog):
    caplog.set_level(logging.DEBUG)
    map_on(admin)
    here = used_at_the_docs_point(admin)
    assert put_map(admin, here, "area", 4).status_code == 200
    refused(put_map(admin, here, "area", 2), 422, "validation", "size")
    for record in caplog.records:
        if record.name.startswith("tm_control"):
            assert "45.52" not in record.getMessage() and here not in record.getMessage()
    for _action, detail in all_audit_rows(admin):
        assert "45.52" not in (detail or "")


# A deploy, a correction, and a deletion keep the sharing: block's list right in the same save


def deploy_with(client, survey_id, **body):
    return client.post(f"/api/v1/surveys/{survey_id}/deploy", json={"headings": [], **body}, headers=ORIGIN)


def corrected(client, survey_id, lat, lon):
    r = client.post(
        f"/api/v1/surveys/{survey_id}/location", json={"lat": lat, "lon": lon, "reason": "Typo"}, headers=ORIGIN
    )
    assert r.status_code == 200, r.text
    return r.json()


def entry(found):
    return (found["lat"], found["lon"], found["radius_m"])


def test_a_deploy_lists_the_new_place_in_the_same_save(admin):
    map_on(admin)
    old = used_at_the_docs_point(admin)
    assert put_map(admin, old, "area", 4).status_code == 200
    new = create(admin, "Elsewhere", lat=45.0, lon=-122.0)["id"]
    r = deploy_with(admin, new, map={"display": "area", "size": 4})
    assert r.status_code == 200, r.text
    found = listed(admin)  # before any other request: the file holds it as the deploy saved it
    assert list(found) == [new, old]  # the place in use first
    assert (found[new]["mode"], entry(found[new])) == ("area", (45.0025, -122.0025, 341))
    assert (found[old]["mode"], entry(found[old])) == ("area", (45.5225, -122.6925, 340))
    assert Places(admin.app.state.state).get(new).shown_as == MapDisplay("area", 4)
    assert map_audit(admin) == [
        ("survey.map", f"{old} display=area size=4"), ("survey.map", f"{new} display=area size=4"),
    ]
    assert [row[0] for row in audit_rows(admin)].count("survey.deploy") == 2


def test_a_deploy_without_a_map_shows_no_place_nobody_chose(admin):
    map_on(admin)
    old = used_at_the_docs_point(admin)
    assert put_map(admin, old, "area", 4).status_code == 200
    new = create(admin, "Elsewhere", lat=45.0, lon=-122.0)["id"]
    assert deploy_with(admin, new).status_code == 200
    assert list(listed(admin)) == [old]
    assert Places(admin.app.state.state).get(new).shown_as is None
    assert len(map_audit(admin)) == 1  # the one for the first place's own choice


def test_a_place_deployed_again_keeps_its_display(admin):
    map_on(admin)
    wide = used_at_the_docs_point(admin)
    assert put_map(admin, wide, "area", 8).status_code == 200
    quiet = deploy_another(admin)
    assert put_map(admin, quiet, "off", 8).status_code == 200
    deploy_another(admin)  # both are used places now
    before = len(map_audit(admin))
    assert deploy_with(admin, quiet).status_code == 200
    assert Places(admin.app.state.state).get(quiet).shown_as == MapDisplay("off", 8)
    assert list(listed(admin)) == [wide]
    assert deploy_with(admin, wide).status_code == 200
    assert Places(admin.app.state.state).get(wide).shown_as == MapDisplay("area", 8)
    assert list(listed(admin)) == [wide]  # listed again, as it was, and first now
    assert len(map_audit(admin)) == before  # neither deploy chose anything


def deploy_refusal_cases():
    return [
        ("map_off", 409, "map_off", None),
        ("too_fine", 422, "validation", "map"),
        ("exact_not_allowed", 422, "validation", "map"),
        ("no_location", 409, "no_location", None),
    ]


@pytest.mark.parametrize(("case", "status", "code", "field"), deploy_refusal_cases())
def test_a_deploys_map_is_refused_as_a_places_is(admin, case, status, code, field):
    here = first_place(admin)
    if case != "map_off":
        map_on(admin)  # approximate 4
    target = create(admin, "Nowhere", lat=None, lon=None)["id"] if case == "no_location" else create(admin)["id"]
    choice = {
        "map_off": {"display": "area", "size": 8}, "too_fine": {"display": "area", "size": 2},
        "exact_not_allowed": {"display": "exact", "size": 4}, "no_location": {"display": "area", "size": 8},
    }[case]
    before, text = kept(admin), admin.app.state.config_path.read_text()
    found = refused(deploy_with(admin, target, map=choice), status, code, field)
    if case == "map_off":
        assert found["message"] == "Turn on the public map on the Sharing page first."
    elif case == "no_location":
        assert found["message"] == "This place has no location, so there is nothing to show."
    else:
        assert found["message"] == "A place can't show more exactly than the server receives."
    assert places(admin)["in_use"] == here  # the unit hasn't moved
    assert admin.app.state.config_path.read_text() == text
    assert kept(admin) == before


def test_a_deploy_can_choose_the_street_block(admin):
    map_on(admin, location="exact", size=None)
    first_place(admin)
    planned = create(admin, "Elsewhere", lat=45.0, lon=-122.0)["id"]
    assert deploy_with(admin, planned, map={"display": "exact", "size": 4}).status_code == 200
    assert Places(admin.app.state.state).get(planned).shown_as == MapDisplay("exact", 4)
    assert listed(admin)[planned]["mode"] == "block"
    assert survey(places(admin), planned)["map"] == {"display": "exact", "size": 4, "listed": True}


def test_correcting_a_used_place_moves_its_entry_in_the_same_save(admin):
    map_on(admin, location="exact", size=None)
    used = used_at_the_docs_point(admin)
    assert put_map(admin, used, "area", 1).status_code == 200
    deploy_another(admin)
    here = square.area(45.52252, -122.6912, 1)
    assert entry(listed(admin)[used]) == (here.lat, here.lon, here.radius_m)
    corrected(admin, used, 45.0, -122.0)
    moved = square.area(45.0, -122.0, 1)
    assert moved.lat != here.lat
    assert entry(listed(admin)[used]) == (moved.lat, moved.lon, moved.radius_m)  # read before any other request


def test_correcting_a_used_place_with_the_map_off_writes_no_file(admin):
    used = used_at_the_docs_point(admin)
    deploy_another(admin)
    files, text = backups(admin), admin.app.state.config_path.read_text()
    corrected(admin, used, 45.0, -122.0)
    assert backups(admin) == files
    assert admin.app.state.config_path.read_text() == text


def test_correcting_the_place_in_use_moves_its_entry_and_its_area(admin):
    map_on(admin)
    here = used_at_the_docs_point(admin)
    assert put_map(admin, here, "area", 4).status_code == 200
    corrected(admin, here, 45.0, -122.0)
    moved = square.area(45.0, -122.0, 4)
    data = file_data(admin)
    assert entry(data["sharing"]["public_places"][here]) == (moved.lat, moved.lon, moved.radius_m)
    assert (data["sharing"]["approximate_location"]["lat"], data["sharing"]["approximate_location"]["lon"]) == (
        moved.lat, moved.lon
    )


def test_deleting_a_shown_place_takes_it_off_the_list(admin):
    map_on(admin)
    old = used_at_the_docs_point(admin)
    assert put_map(admin, old, "area", 8).status_code == 200
    deploy_another(admin)
    assert old in listed(admin)
    assert admin.delete(f"/api/v1/surveys/{old}", headers=JSON_HEADERS).status_code == 204
    assert old not in listed(admin)  # in the file as the delete saved it
    assert all(each["id"] != old for each in places(admin)["surveys"])


def test_deleting_a_place_with_the_map_off_writes_no_file(admin):
    old = used_at_the_docs_point(admin)
    deploy_another(admin)
    files, text = backups(admin), admin.app.state.config_path.read_text()
    assert admin.delete(f"/api/v1/surveys/{old}", headers=JSON_HEADERS).status_code == 204
    assert backups(admin) == files
    assert admin.app.state.config_path.read_text() == text


# What the public map would be given for one place and one choice (GET /surveys/{id}/map/preview)

DOCS_CENTRES = {
    1: (45.523125, -122.690625, 85), 2: (45.52375, -122.69125, 170), 4: (45.5225, -122.6925, 340),
    8: (45.52, -122.69, 680), 32: (45.535, -122.695, 2719),
}


def map_preview(client, survey_id, display, size, **query):
    return client.get(f"/api/v1/surveys/{survey_id}/map/preview", params={"display": display, "size": size, **query})


def preview_places(r) -> dict:
    assert r.status_code == 200, r.text
    return r.json()["payload"]["public_map"]["places"]


@pytest.mark.parametrize(("display", "size", "expected"), [
    ("off", 4, None),
    *[("area", size, ("area", *DOCS_CENTRES[size])) for size in (1, 2, 4, 8, 32)],
    ("exact", 4, ("block", *DOCS_CENTRES[4])),
])
def test_the_map_preview_shows_each_choice(admin, display, size, expected):
    share(admin, location="exact")
    here = used_at_the_docs_point(admin)
    r = map_preview(admin, here, display, size)
    assert r.status_code == 200, r.text
    found = r.json()
    if expected is None:
        assert found == {"listed": False, "payload": {"public_map": {"places": {}}}}
        return
    mode, lat, lon, radius = expected
    assert found["listed"] is True
    assert found["payload"] == {"public_map": {"places": {here: {"mode": mode, "lat": lat, "lon": lon, "radius_m": radius}}}}


def test_the_map_preview_works_for_a_planned_place_and_while_the_map_is_off(admin):
    share(admin, location="exact")
    assert places(admin)["public_map"]["on"] is False
    planned = create(admin)["id"]
    assert survey(places(admin), planned)["status"] == "planned"
    assert preview_places(map_preview(admin, planned, "area", 8)) == {
        planned: {"mode": "area", "lat": 45.52, "lon": -122.69, "radius_m": 680}
    }
    assert Places(admin.app.state.state).get(planned).shown_as is None


def test_the_map_preview_judges_by_the_level_it_is_given(admin):
    share(admin, location="exact")
    here = used_at_the_docs_point(admin)
    found = refused(
        map_preview(admin, here, "area", 2, location="approximate", location_size=4), 422, "validation", "size"
    )
    assert found["message"] == "A place can't show more exactly than the server receives."
    assert preview_places(map_preview(admin, here, "area", 2, location="approximate", location_size=2))[here][
        "radius_m"
    ] == 170
    # whatever is in force: the level given beats the exact one saved above
    refused(map_preview(admin, here, "exact", 4, location="approximate", location_size=2), 422, "validation", "display")
    assert preview_places(map_preview(admin, here, "exact", 4))[here]["mode"] == "block"
    # no location: nothing may be shown but off
    refused(map_preview(admin, here, "area", 32, location="none"), 422, "validation", "display")
    assert preview_places(map_preview(admin, here, "off", 8, location="none")) == {}
    # a location or size outside the lists
    assert map_preview(admin, here, "area", 8, location="everywhere").status_code == 422
    assert map_preview(admin, here, "area", 8, location="approximate", location_size=3).status_code == 422
    assert map_preview(admin, here, "area", 3).status_code == 422
    assert map_preview(admin, here, "wide", 8).status_code == 422


def test_the_map_preview_judges_by_the_maintainers_server_when_no_server_is_set(admin):
    here = used_at_the_docs_point(admin)  # no upload is set up: no server, no level in force
    assert preview_places(map_preview(admin, here, "area", 8))[here]["radius_m"] == 680
    # the installed file's upload is over http, where the gate sends no block
    assert preview_places(map_preview(admin, here, "exact", 4, location="exact")) == {}


def test_the_map_preview_of_a_place_with_no_location_lists_nothing(admin):
    share(admin, location="exact")
    nowhere = create(admin, description="Nowhere", lat=None, lon=None)["id"]
    deploy(admin, nowhere)
    assert map_preview(admin, nowhere, "area", 8).json() == {
        "listed": False, "payload": {"public_map": {"places": {}}}
    }


def test_the_map_preview_of_an_unknown_place_is_404(admin):
    assert map_preview(admin, "00000000-si", "off", 8).status_code == 404


def test_the_map_preview_is_for_admins_and_is_not_kept(admin, claimed_client, login, caplog):
    share(admin, location="exact")
    here = used_at_the_docs_point(admin)
    rows_before, files, text = all_audit_rows(admin), backups(admin), admin.app.state.config_path.read_text()
    with caplog.at_level(logging.DEBUG):
        r = map_preview(admin, here, "area", 4)
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"
    ours = "\n".join(record.getMessage() for record in caplog.records if record.name.startswith("tm_control"))
    assert "45.52" not in ours and "122.69" not in ours and here not in ours
    assert all_audit_rows(admin) == rows_before
    assert (backups(admin), admin.app.state.config_path.read_text()) == (files, text)
    assert Places(admin.app.state.state).get(here).shown_as is None
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    admin.cookies.clear()
    assert map_preview(admin, here, "area", 4).status_code == 401
    login(claimed_client, *VIEWER)
    assert map_preview(claimed_client, here, "area", 4).status_code == 403


# Sharing by file: nothing is uploaded, and the places still choose what the public map shows

def by_file(client, **changes):
    """Save the Sharing page by file (the map live first): Share data and, unless `changes` say otherwise, the map."""
    map_live(client)
    choice = {
        "target": "file", "enabled": True, "location": "approximate", "size": 8, "public_map": True,
        "notice_version": client.app.state.notice.version, **changes,
    }
    r = client.put("/api/v1/sharing", json=choice, headers=ORIGIN)
    assert r.status_code == 200, r.text


def test_the_places_say_by_file(admin):
    by_file(admin)
    state = places(admin)
    assert state["sharing"] == {"kind": "file", "target": "file", "size": None}
    assert state["public_map"]["target"] == "file"
    assert state["public_map"]["on"] is True
    assert state["public_map"]["limit"] == {"display": "exact", "size": 1}
    by_file(admin, public_map=False)
    state = places(admin)
    assert state["sharing"] == {"kind": "file", "target": "file", "size": None}
    assert (state["public_map"]["target"], state["public_map"]["on"]) == ("file", False)


def test_the_places_say_the_server_again_once_by_file_is_withdrawn(admin):
    by_file(admin)
    by_file(admin, enabled=False, public_map=False)  # Share data off: not sharing, and the page shows Traffic Monitor's server
    state = places(admin)
    assert state["sharing"] == {"kind": "none", "target": "maintainer", "size": None}
    assert state["public_map"]["target"] == "maintainer"


def test_a_deploy_by_file_stores_the_street_block(admin):
    by_file(admin)
    old = used_at_the_docs_point(admin)
    new = create(admin, "Elsewhere", lat=45.0, lon=-122.0)["id"]
    assert deploy_with(admin, new, map={"display": "exact", "size": 4}).status_code == 200
    assert Places(admin.app.state.state).get(new).shown_as == MapDisplay("exact", 4)
    assert Places(admin.app.state.state).get(old).shown_as is None


def test_a_deploy_by_file_writes_no_place_into_the_block(admin):
    """By file the file's block is the one of a device that shares nothing: no place, no area, no map, no notice."""
    by_file(admin)
    old = used_at_the_docs_point(admin)
    new = create(admin, "Elsewhere", lat=45.0, lon=-122.0)["id"]

    def nothing_is_shared():
        config = NodeRedConfig(admin.app.state.config_path)
        assert config.sharing_block() == follow.wanted_block(
            MAINTAINER, admin.app.state.manifest.sharing.maintainer_host, None, None, config.deployment(), False
        )
        data = file_data(admin)
        assert data["thingsboard"]["enabled"] is False
        assert data["sharing"]["public_places"] == {}
        assert data["sharing"]["approximate_location"] is None
        assert data["sharing"]["public_map"] is False
        assert data["sharing"]["notice_version"] is None

    nothing_is_shared()
    assert deploy_with(admin, new, map={"display": "exact", "size": 4}).status_code == 200
    assert Places(admin.app.state.state).get(new).shown_as == MapDisplay("exact", 4)
    nothing_is_shared()
    assert put_map(admin, old, "area", 8).status_code == 200  # a used place now
    assert Places(admin.app.state.state).get(old).shown_as == MapDisplay("area", 8)
    nothing_is_shared()


def test_the_place_preview_by_file_answers_as_over_https(admin):
    by_file(admin)
    here = used_at_the_docs_point(admin)
    path = admin.app.state.config_path
    yaml = YAML()
    data = yaml.load(path.read_text())
    data["thingsboard"]["protocol"] = "http"
    with path.open("w") as handle:
        yaml.dump(data, handle)
    assert file_data(admin)["thingsboard"]["protocol"] == "http"
    found = map_preview(admin, here, "exact", 4).json()
    assert found["listed"] is True
    assert found["payload"]["public_map"]["places"][here]["mode"] == "block"


def test_the_map_is_off_by_file_without_its_grant(admin):
    by_file(admin, public_map=False)
    here = used_at_the_docs_point(admin)
    refused(put_map(admin, here, "area", 8), 409, "map_off")
    assert Places(admin.app.state.state).get(here).shown_as is None


def test_a_server_save_after_by_file_is_not_read_as_by_file(admin):
    by_file(admin)
    share(admin, location="approximate", size=4)
    state = places(admin)
    assert state["sharing"]["target"] == "maintainer" and state["public_map"]["target"] == "maintainer"


def note_due(client):
    with sqlite3.connect(client.app.state.state.path) as con:
        return con.execute("SELECT due FROM zone_notes WHERE camera = 'cam'").fetchone()[0]


def test_a_deploy_to_another_place_shows_the_setup_steps_again(admin):
    first_place(admin)
    assert admin.put("/api/v1/status/steps", json={"hidden": True}, headers=ORIGIN).status_code == 200
    assert admin.get("/api/v1/status").json()["steps_hidden"] is True
    deploy(admin, create(admin)["id"])
    assert admin.get("/api/v1/status").json()["steps_hidden"] is False


def test_a_deploy_to_another_place_forgets_that_the_steps_were_done(admin):
    first = first_place(admin)
    state = admin.app.state.state
    assert setup_marks.settle_done(state, first, all_ok=True) is True
    deploy(admin, create(admin)["id"])
    assert setup_marks.done_for(state) is None


def test_a_deploy_to_another_place_makes_the_zones_note_due(admin):
    first_place(admin)
    ZoneNotes(admin.app.state.state).fit("cam", "h")
    assert note_due(admin) == 0
    deploy(admin, create(admin)["id"])
    assert note_due(admin) == 1


def test_a_deploy_at_the_place_in_use_with_a_changed_heading_makes_the_zones_note_due(admin):
    place = first_place(admin)
    ZoneNotes(admin.app.state.state).fit("cam", "h")
    deploy(admin, place)  # nothing changes: the headings are the file's own
    assert note_due(admin) == 0
    deploy(admin, place, headings=[heading(CAMERA, 90)])
    assert note_due(admin) == 1


def test_the_zones_note_is_due_before_a_deploy_writes_the_file(admin, monkeypatch):
    first_place(admin)  # the reconcile has run, so it can't be what marks the note
    place = create(admin)["id"]
    ZoneNotes(admin.app.state.state).fit("cam", "h")

    def refused(app_state, config):
        raise surveys_router.ApiError(409, "config_changed", "refused")

    monkeypatch.setattr(surveys_router, "save_config", refused)
    r = admin.post(f"/api/v1/surveys/{place}/deploy", json={"headings": []}, headers=ORIGIN)
    assert r.status_code == 409
    assert note_due(admin) == 1
