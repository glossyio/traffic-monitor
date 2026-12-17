"""The Sharing page's download card, API side: GET /sharing's `download` (the database's size from Node-RED's status,
how many places have an exact location, and the widths of the area sizes), POST /sharing/download (a one-time link to
a copy of the database that carries no location, an approximate one, or the exact one) and GET /sharing/download/preview
(the rows such a copy would hold).

claimed_client runs in fake mode: its Node-RED is fake.FakeNodeRed, whose status reports FakeNodeRed.DATABASE_BYTES and
which keeps the copy's request under its ticket. No link, token, ticket, or coordinate reaches a log line or an audit row.
"""

import errno
import itertools
import json
import logging
import os
import re
import sqlite3
from pathlib import Path
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from tm_control.adapters.nodered import NodeRedError
from tests.test_api_pictures import kept
from tests.test_api_sharing import map_live, put, set_token
from tm_control.core.auth import Users
from tm_control.fake import FakeNodeRed
from tm_control.modules.cameras import reference
from tm_control.modules.location import reconcile
from tm_control.modules.location.config import ConfigError, NodeRedConfig
from tm_control.modules.location.places import MapDisplay, Places, Survey
from tm_control.modules.location.router import NODERED_MESSAGES
from tm_control.modules.location.square import SIZES, across_m, area
from tm_control.modules.pictures.handover import FOLDER
from tm_control.modules.sharing import in_force, public_map
from tm_control.modules.sharing.consents import OWN_SERVER, Consents, Level
from tm_control.modules.sharing.download import (
    APPROXIMATE_TABLE,
    CONSENT_TABLE,
    EXACT_TABLE,
    MAP_TABLE,
    PREVIEW_PLACES,
    Size,
    copy_request,
    database_bytes,
    map_part,
    preview,
    shown,
    stored_rows,
)
from tm_control.modules.sharing.in_force import InForce

BASE = "http://tm-test.local"
ORIGIN = {"Origin": BASE}
JSON_HEADERS = {**ORIGIN, "Content-Type": "application/json"}  # the cross-site check wants JSON on every non-GET
ADMIN = ("admin", "correct horse 1")
VIEWER = ("viewer", "viewer pass 1")
URL = "/api/v1/sharing/download"
PREVIEW = f"{URL}/preview"
LINK = re.compile(r"^/storefiles\?files=tmdb-copy-([0-9a-f]{32})&tm_token=([A-Za-z0-9_-]+)$")
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def admin(claimed_client, login):
    login(claimed_client, *ADMIN)
    return claimed_client


@pytest.fixture
def viewer(claimed_client, login):
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    return claimed_client


def audit_rows(client) -> list[tuple]:
    """Every audit row, unfiltered, so a row written twice or under another action shows."""
    with sqlite3.connect(client.app.state.state.path) as con:
        return con.execute("SELECT action, detail FROM audit ORDER BY id").fetchall()


def sharing(client) -> dict:
    r = client.get("/api/v1/sharing")
    assert r.status_code == 200, r.text
    return r.json()


def locate_in_use(client) -> str:
    """The place in use, at the example coordinates."""
    in_use = client.get("/api/v1/surveys").json()["in_use"]
    assert in_use
    r = client.post(f"/api/v1/surveys/{in_use}/location", json={"lat": 45.52252, "lon": -122.6912}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    return in_use


def sharing_on(client, **changes) -> None:
    """The upload on for the maintainer's server, with Share data granted, on a device where the public map is live:
    the Sharing page saved with `changes` (location, size, public_map)."""
    set_token(client)
    map_live(client)
    r = put(client, **changes)
    assert r.status_code == 200, r.text


def unreachable(*args):
    raise NodeRedError("unreachable")


def widths(latitude: float) -> list[dict]:
    return [{"size": size, "across_m": across_m(latitude, size)} for size in SIZES]


def used_place(client, survey_id, lat=None, lon=None, status="used"):
    return Places(client.app.state.state).create(survey_id, None, lat, lon, [], "ui", status, None)


def unlocate(client, survey_id):
    with sqlite3.connect(client.app.state.state.path) as con:
        con.execute("UPDATE surveys SET lat = NULL, lon = NULL WHERE id = ?", (survey_id,))


# What GET and PUT /sharing say


def test_a_viewer_gets_no_download_facts(viewer):
    assert sharing(viewer)["download"] is None


def test_an_admin_gets_the_size_and_the_count(admin):
    locate_in_use(admin)
    Places(admin.app.state.state).create("aaaaaaaa-si", None, None, None, [], "ui", "used", None)  # no location
    assert sharing(admin)["download"] == {
        "database_bytes": FakeNodeRed.DATABASE_BYTES, "exact_places": 1, "pictures": 0, "areas": widths(45.52252),
        "map_choices": False}


def leave_no_located_place(client) -> None:
    """The place in use has no location, the first place is used and has none either, and a located one is only
    planned: the unit has been at no place that has a location (a new unit, or one whose places were never given one)."""
    in_use = client.get("/api/v1/surveys").json()["in_use"]
    created = client.post("/api/v1/surveys", json={"description": None, "lat": None, "lon": None, "headings": []},
                          headers=ORIGIN)
    assert created.status_code == 201, created.text
    r = client.post(f"/api/v1/surveys/{created.json()['id']}/deploy", json={"headings": []}, headers=ORIGIN)
    assert r.status_code == 200, r.text  # in use with no location; the first place is used now
    unlocate(client, in_use)
    client.post("/api/v1/surveys", json={"description": None, "lat": 45.0, "lon": -122.0, "headings": []},
                headers=ORIGIN)  # located, but planned


def test_an_admin_on_a_unit_with_no_located_place_gets_a_count_of_zero(admin):
    leave_no_located_place(admin)
    assert sharing(admin)["download"]["exact_places"] == 0


def test_an_admin_gets_the_sizes_widths(admin):
    in_use = admin.get("/api/v1/surveys").json()["in_use"]
    area = sharing(admin)["download"]["areas"]  # the place in use is at the fixtures' 45.0, -122.0
    assert [(one["size"], one["across_m"]) for one in area] == [(1, 172), (2, 342), (4, 682), (8, 1364), (32, 5454)]
    # the place in use has no location: the first place the device has been at that has one gives the latitude
    unlocate(admin, in_use)
    used_place(admin, "aaaaaaaa-si", 60.0, 10.0)
    area = sharing(admin)["download"]["areas"]
    assert area == widths(60.0) and area != widths(45.0)
    # the place in use, when it has a location, wins over a used one
    used_place(admin, "cccccccc-si", 10.0, 10.0, "planned")
    Places(admin.app.state.state).set_point(in_use, 45.0, -122.0)
    assert sharing(admin)["download"]["areas"] == widths(45.0)


def test_a_unit_with_no_located_place_has_no_sizes(admin):
    leave_no_located_place(admin)
    assert sharing(admin)["download"]["areas"] == []


def test_a_viewer_gets_no_sizes(viewer):
    assert sharing(viewer)["download"] is None


def test_the_facts_hold_the_pictures_on_the_device(admin):
    admin.get("/api/v1/surveys")  # the first read settles which place is in use
    for _ in range(2):
        found = admin.post("/api/v1/cameras/picam_h265/reference", headers=JSON_HEADERS).json()
        r = admin.post(f"/api/v1/cameras/picam_h265/reference/{found['ticket']}/keep", headers=JSON_HEADERS)
        assert r.status_code == 201, r.text
    assert sharing(admin)["download"]["pictures"] == 2


def test_the_put_answers_with_the_facts_too(admin):
    locate_in_use(admin)
    body = {
        "target": "maintainer", "host": None, "protocol": "https", "port": None, "enabled": False,
        "location": "approximate", "size": 8, "public_map": False, "notice_version": None,
    }
    r = admin.put("/api/v1/sharing", json=body, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert r.json()["download"] == {
        "database_bytes": FakeNodeRed.DATABASE_BYTES, "exact_places": 1, "pictures": 0, "areas": widths(45.52252),
        "map_choices": False}


def test_the_size_is_none_when_node_red_does_not_answer(admin, monkeypatch):
    locate_in_use(admin)
    monkeypatch.setattr(admin.app.state.nodered, "report", unreachable)
    body = sharing(admin)
    assert body["download"] == {"database_bytes": None, "exact_places": 1, "pictures": 0, "areas": widths(45.52252),
                                "map_choices": False}
    assert body["server"]["state"] == "unknown"


FIXTURE_BYTES = json.loads((FIXTURES / "nodered_status.json").read_text())["database_bytes"]


@pytest.mark.parametrize(
    "report, expected",
    [
        ({"database_bytes": 5}, 5),
        ({"database_bytes": 0}, 0),
        ({"database_bytes": -1}, None),
        ({"database_bytes": True}, None),
        ({"database_bytes": 1.5}, None),
        ({"database_bytes": "5"}, None),
        ({"database_bytes": None}, None),
        ({"status": "ok"}, None),
        (None, None),
        ([{"database_bytes": 5}], None),
        (json.loads((FIXTURES / "nodered_status.json").read_text()), FIXTURE_BYTES),
    ],
)
def test_database_bytes_reads_only_a_whole_number(report, expected):
    assert database_bytes(report) == expected


# POST /sharing/download


APPROXIMATE_8 = {"location": "approximate", "size": 8}
CHOICES = [
    pytest.param({"location": "none"}, "none", id="none"),
    pytest.param({"location": "approximate"}, "approximate size=8 places=1", id="approximate-default-size"),
    pytest.param({"location": "approximate", "size": 1}, "approximate size=1 places=1", id="approximate-1"),
    pytest.param({"location": "approximate", "size": 4}, "approximate size=4 places=1", id="approximate-4"),
    pytest.param({"location": "approximate", "size": 32}, "approximate size=32 places=1", id="approximate-32"),
    pytest.param({"location": "exact"}, "exact places=1", id="exact"),
]


def request_kept(client, ticket: str) -> dict:
    return client.app.state.nodered.copies[ticket]


def located(client):
    return Places(client.app.state.state).located()


def test_the_sizes_the_routes_take_are_the_squares_sizes():
    assert get_args(Size) == SIZES


def test_copy_request_for_each_choice(admin):
    in_use = locate_in_use(admin)  # the docs' example point, 45.52252, -122.6912
    used_place(admin, "aaaaaaaa-si")  # used, no location
    used_place(admin, "bbbbbbbb-si", 45.0, -122.0, "planned")  # located, never been at
    places = located(admin)
    assert copy_request(places, "none", 8) == {"location": "none", "rounded_rows": False, "places": []}
    assert copy_request(places, "approximate", 4) == {
        "location": "approximate", "rounded_rows": True,
        "places": [{"survey_id": in_use, "lat": 45.5225, "lon": -122.6925, "radius_m": 340}],
    }
    assert copy_request(places, "approximate", 8)["places"] == [
        {"survey_id": in_use, "lat": 45.52, "lon": -122.69, "radius_m": 680}]
    wide = copy_request(places, "approximate", 32)
    assert wide["rounded_rows"] is False
    assert wide["places"] == [{"survey_id": in_use, "lat": 45.535, "lon": -122.695, "radius_m": 2719}]
    assert copy_request(places, "exact", 8) == {
        "location": "exact", "rounded_rows": True,
        "places": [{"survey_id": in_use, "lat": 45.52252, "lon": -122.6912}],
    }
    for size in SIZES:  # a planned place is in none of them
        for choice in ("none", "approximate", "exact"):
            assert "bbbbbbbb-si" not in str(copy_request(places, choice, size))


@pytest.mark.parametrize("body, detail", CHOICES)
def test_download_posts_the_request_and_answers_a_link(admin, body, detail):
    locate_in_use(admin)
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    r = admin.post(URL, json=body, headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    found = LINK.match(r.json()["url"])
    assert found, r.json()
    ticket = found.group(1)
    assert list(admin.app.state.nodered.copies) == [ticket]
    assert request_kept(admin, ticket) == {
        **copy_request(located(admin), body["location"], body.get("size", 8)), "pictures": None, "map": None}
    assert len(admin.app.state.download_grants) == grants + 1
    assert audit_rows(admin) == [*rows, ("sharing.download", detail)]


def test_each_download_has_its_own_ticket(admin):
    locate_in_use(admin)
    first = admin.post(URL, json=APPROXIMATE_8, headers=JSON_HEADERS).json()["url"]
    second = admin.post(URL, json=APPROXIMATE_8, headers=JSON_HEADERS).json()["url"]
    assert LINK.match(first).group(1) != LINK.match(second).group(1)
    assert len(admin.app.state.nodered.copies) == 2


def test_the_audit_detail_counts_every_located_place(admin):
    locate_in_use(admin)
    used_place(admin, "aaaaaaaa-si", 45.0, -122.0)
    used_place(admin, "bbbbbbbb-si")  # no location
    used_place(admin, "cccccccc-si", 46.0, -122.0, "planned")
    admin.post(URL, json={"location": "exact"}, headers=JSON_HEADERS)
    admin.post(URL, json={"location": "approximate", "size": 2}, headers=JSON_HEADERS)
    details = [detail for action, detail in audit_rows(admin) if action == "sharing.download"]
    assert details == ["exact places=2", "approximate size=2 places=2"]


def test_an_approximate_copy_with_no_located_place_is_the_database_as_it_is(admin):
    leave_no_located_place(admin)
    r = admin.post(URL, json=APPROXIMATE_8, headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    ticket = LINK.match(r.json()["url"]).group(1)
    assert request_kept(admin, ticket) == {
        "location": "approximate", "rounded_rows": True, "places": [], "pictures": None, "map": None}
    assert ("sharing.download", "approximate size=8 places=0") in audit_rows(admin)


def test_an_exact_copy_needs_a_located_place(admin):
    leave_no_located_place(admin)
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    r = admin.post(URL, json={"location": "exact"}, headers=JSON_HEADERS)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_exact_locations"
    assert r.json()["error"]["message"] == (
        "No place this device has been at has a location, so a copy can't hold an exact one.")
    assert admin.app.state.nodered.copies == {}
    assert len(admin.app.state.download_grants) == grants
    assert audit_rows(admin) == rows


@pytest.mark.parametrize(
    "body",
    [None, {}, {"location": "rounded"}, {"location": "approximate", "size": 3}, {"location": "exact", "size": "big"},
     {"size": 8}, {"location": "approximate", "size": True}, {"location": "approximate", "size": 8.0},
     {"location": "approximate", "size": 1.5}],
)
def test_download_refuses_a_body_it_does_not_know(admin, body):
    locate_in_use(admin)
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    r = admin.post(URL, json=body, headers=JSON_HEADERS) if body is not None else admin.post(URL, headers=JSON_HEADERS)
    assert r.status_code == 422
    assert admin.app.state.nodered.copies == {}
    assert len(admin.app.state.download_grants) == grants
    assert audit_rows(admin) == rows


@pytest.mark.parametrize("error", [NodeRedError("unreachable"), NodeRedError("refused", 401),
                                   NodeRedError("unexpected", 404)])
def test_download_makes_no_link_when_node_red_refuses_the_request(admin, monkeypatch, error):
    """A 404 is older flows, which don't know the route yet (an update in progress)."""
    locate_in_use(admin)

    def failing(*args):
        raise error

    monkeypatch.setattr(admin.app.state.nodered, "keep_copy", failing)
    rows = audit_rows(admin)
    r = admin.post(URL, json=APPROXIMATE_8, headers=JSON_HEADERS)
    assert r.status_code == 502 and r.json()["error"]["code"] == "nodered_error"
    assert r.json()["error"]["message"] == (
        f"The download wasn't started. {NODERED_MESSAGES.get(error.code, 'Node-RED answered an error.')}")
    assert len(admin.app.state.download_grants) == 0
    assert audit_rows(admin) == rows


def test_download_and_preview_are_admin_only(claimed_client, login):
    for method, url, kwargs in (("post", URL, {"json": APPROXIMATE_8}),
                                ("get", PREVIEW, {"params": {"location": "none"}})):
        assert getattr(claimed_client, method)(url, headers=JSON_HEADERS, **kwargs).status_code == 401
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    before = audit_rows(claimed_client)
    for method, url, kwargs in (("post", URL, {"json": APPROXIMATE_8}),
                                ("get", PREVIEW, {"params": {"location": "none"}})):
        assert getattr(claimed_client, method)(url, headers=JSON_HEADERS, **kwargs).status_code == 403
    assert claimed_client.app.state.nodered.copies == {}
    assert len(claimed_client.app.state.download_grants) == 0
    assert audit_rows(claimed_client) == before


def test_the_link_passes_verify_once_without_a_session(admin):
    locate_in_use(admin)
    url = admin.post(URL, json=APPROXIMATE_8, headers=JSON_HEADERS).json()["url"]
    helper = TestClient(admin.app, base_url=BASE)

    def verify():
        return helper.get("/api/v1/auth/verify", headers={"X-Original-URI": url, "X-TM-Required-Role": "admin"})

    assert verify().status_code == 200
    assert verify().status_code == 401


def edit_the_point_by_hand(client):
    """config.yml's point is changed by hand, after the store has read the file (the fixtures' 45.0, -122.0)."""
    client.get("/api/v1/surveys")  # the store takes the file's point as the first place's
    path = client.app.state.config_path
    text = path.read_text()
    assert "lat: 45.0\n" in text
    path.write_text(text.replace("lat: 45.0\n", "lat: 45.52252\n", 1).replace("lon: -122.0\n", "lon: -122.6912\n", 1))


def test_download_reads_the_places_after_the_reconcile(admin):
    edit_the_point_by_hand(admin)
    r = admin.post(URL, json={"location": "exact"}, headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    [place] = request_kept(admin, LINK.match(r.json()["url"]).group(1))["places"]
    assert (place["lat"], place["lon"]) == (45.52252, -122.6912)  # the reconcile followed the edit first


def test_the_preview_reads_the_places_after_the_reconcile(admin):
    edit_the_point_by_hand(admin)
    tables, _ = preview_of(admin, "exact")
    assert [row[1:] for row in tables[EXACT_TABLE]["rows"]] == [[45.52252, -122.6912]]


@pytest.mark.parametrize("code, status, error", [
    ("changed", 409, "config_changed"), ("write_failed", 500, "config_error"),
])
def test_download_answers_a_config_that_cannot_be_saved_as_the_location_page_does(
    admin, monkeypatch, code, status, error
):
    def refused(*args, **kwargs):
        raise ConfigError(code)

    monkeypatch.setattr(reconcile, "ensure", refused)
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    page = admin.get("/api/v1/surveys")
    assert (page.status_code, page.json()["error"]["code"]) == (status, error)
    for answer in (admin.post(URL, json=APPROXIMATE_8, headers=JSON_HEADERS),
                   admin.get(PREVIEW, params={"location": "approximate"})):
        assert answer.status_code == status and answer.json() == page.json()
    assert admin.app.state.nodered.copies == {}
    assert len(admin.app.state.download_grants) == grants
    assert audit_rows(admin) == rows


# GET /sharing/download/preview


def preview_of(client, location, size=None):
    params = {"location": location, **({} if size is None else {"size": size})}
    r = client.get(PREVIEW, params=params)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return {table["name"]: table for table in r.json()["tables"]}, r.json()


def hold_rows(client, survey_id, *values):
    """The deployment rows the fake database holds for a place, oldest first, each given as (lat, lon,
    location_precision): what the database holds, whatever the place's location is now."""
    nodered = client.app.state.nodered
    nodered.rows[:] = [row for row in nodered.rows if row["survey_id"] != survey_id]
    for start, (lat, lon, precision) in enumerate(values, 1):
        nodered.rows.append({
            "id": f"{start}-{survey_id}-d", "entryStartDateTime": start,
            "entryEndDateTime": None if start == len(values) else start + 1,
            "lat": lat, "lon": lon, "location_precision": precision, "survey_id": survey_id,
            "sensorType": "cameras", "sensorName": "picam_h265",
        })


STORED_NOW = (45.52, -122.69, 2)  # the docs' point as the database stores it
STORED_BEFORE = (45.5, -122.7, 1)  # as a development build stored it, at one place
NO_LOCATION = (None, None, None)  # stored before the place had a location


def test_preview_shows_the_rows_for_each_choice(admin):
    in_use = locate_in_use(admin)
    hold_rows(admin, in_use, STORED_NOW)
    tables, body = preview_of(admin, "approximate", 4)
    assert list(tables) == ["deployment", APPROXIMATE_TABLE]
    assert tables["deployment"]["columns"] == ["survey_id", "lat", "lon", "location_precision"]
    assert tables["deployment"]["rows"] == [[in_use, 45.52, -122.69, 2]]
    assert tables[APPROXIMATE_TABLE]["columns"] == ["survey_id", "lat", "lon", "radius_m"]
    assert tables[APPROXIMATE_TABLE]["rows"] == [[in_use, 45.5225, -122.6925, 340]]
    assert body["more_places"] == 0
    # size 8 is the rows as stored, with the area of the same square
    tables, _ = preview_of(admin, "approximate")
    assert tables["deployment"]["rows"] == [[in_use, 45.52, -122.69, 2]]
    assert tables[APPROXIMATE_TABLE]["rows"] == [[in_use, 45.52, -122.69, 680]]
    # size 32 and no location: the rows are emptied
    tables, _ = preview_of(admin, "approximate", 32)
    assert tables["deployment"]["rows"] == [[in_use, None, None, None]]
    assert tables[APPROXIMATE_TABLE]["rows"] == [[in_use, 45.535, -122.695, 2719]]
    tables, _ = preview_of(admin, "none")
    assert list(tables) == ["deployment"]
    assert tables["deployment"]["rows"] == [[in_use, None, None, None]]
    tables, _ = preview_of(admin, "exact")
    assert list(tables) == ["deployment", EXACT_TABLE]
    assert tables["deployment"]["rows"] == [[in_use, 45.52, -122.69, 2]]
    assert tables[EXACT_TABLE]["columns"] == ["survey_id", "lat", "lon"]
    assert tables[EXACT_TABLE]["rows"] == [[in_use, 45.52252, -122.6912]]


def stored_values(client, location, size=None):
    """What the preview says the copy's deployment table and the added table hold for the place in use."""
    tables, _ = preview_of(client, location, size)
    return tables["deployment"]["rows"], next((t["rows"] for name, t in tables.items() if name != "deployment"), None)


@pytest.mark.parametrize(
    "held, deployment, added",
    [
        pytest.param([NO_LOCATION], [[None, None, None]], [[45.52, -122.69, 680]], id="stored-before-a-location"),
        pytest.param([STORED_BEFORE], [[45.5, -122.7, 1]], [[45.52, -122.69, 680]], id="stored-at-one-place"),
        pytest.param([STORED_BEFORE, STORED_NOW], [[45.52, -122.69, 2], [45.5, -122.7, 1]],
                     [[45.52, -122.69, 680]], id="two-values-the-newest-first"),
        pytest.param([STORED_NOW, NO_LOCATION, STORED_NOW, STORED_NOW], [[45.52, -122.69, 2], [None, None, None]],
                     [[45.52, -122.69, 680]], id="repeats-dropped"),
        pytest.param([], [], [], id="no-row-names-the-place"),
    ],
)
def test_preview_shows_the_rows_the_database_holds(admin, held, deployment, added):
    in_use = locate_in_use(admin)  # at the docs' point, whatever the rows hold
    hold_rows(admin, in_use, *held)
    shown_deployment, shown_added = stored_values(admin, "approximate", 8)
    assert shown_deployment == [[in_use, *row] for row in deployment]
    assert shown_added == [[in_use, *row] for row in added]


@pytest.mark.parametrize("location, size", [("none", None), ("approximate", 32)])
def test_an_emptied_preview_shows_one_empty_row_for_a_place_the_database_names(admin, location, size):
    in_use = locate_in_use(admin)
    hold_rows(admin, in_use, STORED_BEFORE, STORED_NOW)
    deployment, added = stored_values(admin, location, size)
    assert deployment == [[in_use, None, None, None]]
    if location == "approximate":
        assert added == [[in_use, 45.535, -122.695, 2719]]
    hold_rows(admin, in_use)  # no row names the place: no row in either table
    deployment, added = stored_values(admin, location, size)
    assert deployment == []
    assert added in (None, [])


def test_preview_leaves_out_a_place_no_row_names_for_the_exact_choice(admin):
    in_use = locate_in_use(admin)
    used_place(admin, "aaaaaaaa-si", 45.0, -122.0)
    hold_rows(admin, in_use, STORED_NOW)
    hold_rows(admin, "aaaaaaaa-si")
    deployment, added = stored_values(admin, "exact")
    assert deployment == [[in_use, *STORED_NOW]]
    assert added == [[in_use, 45.52252, -122.6912]]


@pytest.mark.parametrize("error", [NodeRedError("unreachable"), NodeRedError("refused", 401)])
def test_preview_says_so_when_node_red_does_not_answer(admin, monkeypatch, error):
    locate_in_use(admin)

    def failing(*args):
        raise error

    monkeypatch.setattr(admin.app.state.nodered, "deployments", failing)
    r = admin.get(PREVIEW, params={"location": "approximate"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "nodered_error"
    assert r.json()["error"]["message"] == NODERED_MESSAGES[error.code]
    assert "45." not in r.text and "122." not in r.text


def test_stored_rows_cuts_each_row_to_its_location_and_drops_repeats():
    class Database:
        def deployments(self, survey_id):  # the query's order: the oldest first
            return {"a": [
                {"lat": 45.5, "lon": -122.7, "location_precision": 1, "heading_deg": 0},
                {"lat": True, "lon": float("inf"), "location_precision": True},
                {"lat": "45.5", "lon": None, "location_precision": 2.0},
                {"lat": 45.52, "lon": -122.69, "location_precision": 2},
            ]}.get(survey_id, [])

    places = [type("Place", (), {"id": key})() for key in ("a", "b")]
    assert stored_rows(Database(), places) == {
        "a": [(45.52, -122.69, 2), (None, None, None), (45.5, -122.7, 1)],
        "b": [],
    }


def test_preview_shows_three_places_the_one_in_use_first(admin):
    in_use = locate_in_use(admin)
    for number in range(4):
        used_place(admin, f"{number:08x}-si", 45.0 + number, -122.0)
    for place in located(admin):
        hold_rows(admin, place.id, (round(place.lat, 2), round(place.lon, 2), 2))
    tables, body = preview_of(admin, "exact")
    assert len(located(admin)) == 5 and PREVIEW_PLACES == 3
    assert len(tables["deployment"]["rows"]) == 3 == len(tables[EXACT_TABLE]["rows"])
    assert tables["deployment"]["rows"][0][0] == in_use and tables[EXACT_TABLE]["rows"][0][0] == in_use
    assert body["more_places"] == 2


def test_preview_puts_the_place_in_use_first_whatever_the_lists_order(admin):
    in_use = locate_in_use(admin)
    for number in range(4):
        used_place(admin, f"{number:08x}-si", 45.0 + number, -122.0)
    places = list(reversed(located(admin)))
    assert places[-1].id == in_use
    rows = {place.id: [STORED_NOW] for place in places}
    place_in_use = Places(admin.app.state.state).in_use()
    held = preview(places, place_in_use, "exact", 8, rows)
    assert [row[0] for row in held.tables[0].rows][0] == in_use
    assert [row[0] for row in held.tables[1].rows][0] == in_use
    assert held.more_places == 2
    assert [place.id for place in shown(places, place_in_use)][0] == in_use


def put_in_use_a_place_with_no_location(client) -> tuple[str, str]:
    """A new place with no location is put in use; the first place, at the fixtures' 45.0, -122.0, is used now. Each
    holds one deployment row as the database stores it. Answers the two ids, the one in use first."""
    first = client.get("/api/v1/surveys").json()["in_use"]
    created = client.post("/api/v1/surveys", json={"description": None, "lat": None, "lon": None, "headings": []},
                          headers=ORIGIN)
    assert created.status_code == 201, created.text
    in_use = created.json()["id"]
    r = client.post(f"/api/v1/surveys/{in_use}/deploy", json={"headings": []}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    hold_rows(client, in_use, NO_LOCATION)
    hold_rows(client, first, (45.0, -122.0, 2))
    return in_use, first


def test_preview_shows_the_place_in_use_first_when_it_has_no_location(admin):
    """The place the operator is at is in the section even with no location: its deployment rows, as the copy holds
    them, and no row in the table the copy adds, which holds only places with a location."""
    in_use, first = put_in_use_a_place_with_no_location(admin)
    tables, body = preview_of(admin, "approximate")
    assert tables["deployment"]["rows"] == [[in_use, None, None, None], [first, 45.0, -122.0, 2]]
    found = area(45.0, -122.0, 8)
    assert tables[APPROXIMATE_TABLE]["rows"] == [[first, found.lat, found.lon, found.radius_m]]
    assert body["more_places"] == 0
    tables, _ = preview_of(admin, "exact")
    assert tables["deployment"]["rows"] == [[in_use, None, None, None], [first, 45.0, -122.0, 2]]
    assert tables[EXACT_TABLE]["rows"] == [[first, 45.0, -122.0]]
    tables, _ = preview_of(admin, "none")
    assert tables["deployment"]["rows"] == [[in_use, None, None, None], [first, None, None, None]]


def test_more_places_counts_the_located_places_left_out(admin):
    """With the place in use shown though it has no location, two of four located places fit beside it, and the other
    two are `more_places`: the place in use is never counted there."""
    in_use, first = put_in_use_a_place_with_no_location(admin)
    for number in range(3):
        used_place(admin, f"{number:08x}-si", 46.0 + number, -122.0)
    places = located(admin)
    assert len(places) == 4 and in_use not in [place.id for place in places]
    rows = {place.id: [STORED_NOW] for place in places} | {in_use: [NO_LOCATION]}
    held = preview(places, Places(admin.app.state.state).in_use(), "exact", 8, rows)
    assert [row[0] for row in held.tables[0].rows] == [in_use, places[0].id, places[1].id]
    assert [row[0] for row in held.tables[1].rows] == [places[0].id, places[1].id]
    assert held.more_places == 2


def test_preview_with_no_located_place_shows_the_place_in_use_and_no_area(admin):
    leave_no_located_place(admin)
    in_use = admin.get("/api/v1/surveys").json()["in_use"]
    hold_rows(admin, in_use, NO_LOCATION)
    tables, body = preview_of(admin, "approximate")
    assert tables["deployment"]["rows"] == [[in_use, None, None, None]] and tables[APPROXIMATE_TABLE]["rows"] == []
    assert body["more_places"] == 0


@pytest.mark.parametrize(
    "params",
    [{}, {"location": "rounded"}, {"location": "approximate", "size": 3}, {"location": "approximate", "size": "08"},
     {"location": "approximate", "size": "8.0"}, {"location": "approximate", "size": "true"}],
)
def test_preview_refuses_what_it_does_not_know(admin, params):
    assert admin.get(PREVIEW, params=params).status_code == 422


def test_preview_writes_no_audit_row_and_keeps_nothing(admin):
    locate_in_use(admin)
    rows = audit_rows(admin)
    for location in ("none", "approximate", "exact"):
        preview_of(admin, location)
    assert audit_rows(admin) == rows
    assert admin.app.state.nodered.copies == {}
    assert len(admin.app.state.download_grants) == 0


def test_no_coordinate_ticket_or_token_reaches_a_log_line_or_an_audit_row(admin, caplog):
    caplog.set_level(logging.DEBUG)
    locate_in_use(admin)
    helper = TestClient(admin.app, base_url=BASE)
    found = []
    for body, _ in (choice.values for choice in CHOICES):
        r = admin.post(URL, json=body, headers=JSON_HEADERS)
        assert r.status_code == 200
        url = r.json()["url"]
        found.append((LINK.match(url).group(1), LINK.match(url).group(2)))
        for expected in (200, 401):  # the one call that carries the token in a request: verify's X-Original-URI
            verify = helper.get("/api/v1/auth/verify", headers={"X-Original-URI": url, "X-TM-Required-Role": "admin"})
            assert verify.status_code == expected
    for location in ("none", "approximate", "exact"):
        preview_of(admin, location)
    sharing_on(admin, location="exact", public_map=True)  # a download that carries the map part
    public_map.store(admin.app.state.state, "maintainer", {in_use_of(admin): MapDisplay("exact", 1)})
    r = admin.post(URL, json={"location": "exact"}, headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    ticket = LINK.match(r.json()["url"]).group(1)
    assert request_kept(admin, ticket)["map"]["places"]  # the part was carried
    found.append((ticket, LINK.match(r.json()["url"]).group(2)))
    assert any("download link used by" in record.getMessage() for record in caplog.records)  # capture works
    needles = ["45.", "122.", "example.invalid", admin.app.state.notice.version,
               *(value for pair in found for value in pair)]
    for action, detail in audit_rows(admin):
        for needle in needles:
            assert needle not in action and needle not in (detail or "")
    for record in caplog.records:
        message = record.getMessage()
        assert "/storefiles?" not in message
        for needle in needles:
            assert needle not in message


# POST /sharing/download with reference pictures

MADE_UP = "0123456789abcdef"
GONE = ("A picture you included is no longer on the device. Reload the page and choose again.")
NO_SPACE = "There isn't enough free space on the device to prepare the pictures for this download."
SAME_NAME = "Two of the pictures you included would have the same file name. Leave one of them out."
NODERED_OLD = ("The download wasn't started. Node-RED on this device is older than the control app and can't add "
               "pictures. Finish the software update, or download without pictures.")


def kept_ids(client, n: int) -> list[str]:
    """Keep n takes for the place in use and answer their ids. A stem names a take by the second it was taken in, so
    each picture is dated a minute after the one before, as takes made apart would be."""
    assert client.get("/api/v1/surveys").status_code == 200  # settles the place in use
    ids = [kept(client)["id"] for _ in range(n)]
    with sqlite3.connect(client.app.state.state.path) as con:
        for number, picture_id in enumerate(ids):
            con.execute("UPDATE pictures SET clean_at = ?, zones_at = ? WHERE id = ?",
                        (1_780_000_000.0 + 60 * number, 1_780_000_005.0 + 60 * number, picture_id))
    return ids


def folders(client) -> list[str]:
    return sorted(os.listdir(client.app.state.handover.root)) if client.app.state.handover.root.exists() else []


def with_pictures(ids, location="none", **extra):
    return {"location": location, "pictures": ids, "looked": True, **extra}


def stems_of(client, ids) -> list[str]:
    pictures = client.app.state.pictures
    return [reference.stem(pictures.shot(pictures.get(picture_id), None)) for picture_id in ids]


def nothing_started(client, rows, grants):
    assert folders(client) == []
    assert client.app.state.nodered.copies == {}
    assert len(client.app.state.download_grants) == grants
    assert audit_rows(client) == rows


def test_download_with_pictures_makes_the_folder_and_hands_over_its_name(admin):
    [picture] = kept_ids(admin, 1)
    r = admin.post(URL, json=with_pictures([picture]), headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    ticket = LINK.match(r.json()["url"]).group(1)
    [name] = folders(admin)
    assert re.fullmatch(r"[0-9a-f]{32}", name) and name != ticket
    assert request_kept(admin, ticket)["pictures"] == name
    assert os.listdir(admin.app.state.handover.root / name) == [FOLDER]


def test_the_folder_holds_only_the_pictures_the_body_names(admin):
    ids = kept_ids(admin, 3)
    r = admin.post(URL, json=with_pictures([ids[0], ids[2]]), headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    [name] = folders(admin)
    held = os.listdir(admin.app.state.handover.root / name / FOLDER)
    assert len(held) == 8
    chosen = stems_of(admin, [ids[0], ids[2]])
    assert sorted(held) == sorted(f"{stem}{ending}" for stem in chosen
                                  for ending in ("_clean.jpg", "_zones.jpg", ".json", "_zones.svg"))
    assert stems_of(admin, [ids[1]])[0] not in " ".join(held)


@pytest.mark.parametrize("location, expected", [
    ("exact", {"lat": 45.0, "lon": -122.0}), ("approximate", None), ("none", None)])
def test_a_data_file_holds_the_point_only_in_an_exact_copy(admin, location, expected):
    [picture] = kept_ids(admin, 1)
    r = admin.post(URL, json=with_pictures([picture], location), headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    [name] = folders(admin)
    [stem] = stems_of(admin, [picture])
    held = json.loads((admin.app.state.handover.root / name / FOLDER / f"{stem}.json").read_text())
    assert held["location"] == expected


def test_an_exact_copy_of_a_place_with_no_location_holds_none(admin):
    [picture] = kept_ids(admin, 1)
    used_place(admin, "aaaaaaaa-si")  # the picture's place has no point; the place in use has one, so an exact copy goes
    with sqlite3.connect(admin.app.state.state.path) as con:
        con.execute("UPDATE pictures SET survey_id = 'aaaaaaaa-si' WHERE id = ?", (picture,))
    r = admin.post(URL, json=with_pictures([picture], "exact"), headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    [name] = folders(admin)
    [stem] = stems_of(admin, [picture])
    held = json.loads((admin.app.state.handover.root / name / FOLDER / f"{stem}.json").read_text())
    assert held["location"] is None


def test_the_audit_detail_counts_the_pictures(admin):
    ids = kept_ids(admin, 2)
    for location in ("none", "exact", "approximate"):
        assert admin.post(URL, json=with_pictures(ids, location), headers=JSON_HEADERS).status_code == 200
    details = [detail for action, detail in audit_rows(admin) if action == "sharing.download"]
    assert details == ["none pictures=2", "exact places=1 pictures=2", "approximate size=8 places=1 pictures=2"]
    for action, detail in audit_rows(admin):
        for needle in (*ids, *folders(admin), *stems_of(admin, ids)):
            assert needle not in action and needle not in (detail or "")


@pytest.mark.parametrize("looked", [True, False, None])
def test_download_without_pictures_is_as_before(admin, monkeypatch, looked):
    sent = []
    keep = admin.app.state.nodered.keep_copy

    def watching(ticket, request):
        sent.append(request)
        return keep(ticket, request)

    monkeypatch.setattr(admin.app.state.nodered, "keep_copy", watching)
    body = {"location": "none", "pictures": []} | ({} if looked is None else {"looked": looked})
    r = admin.post(URL, json=body, headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    assert folders(admin) == []
    [request] = sent
    assert "pictures" not in request
    assert audit_rows(admin)[-1] == ("sharing.download", "none")


@pytest.mark.parametrize("body", [
    {"pictures": ["a" * 15], "looked": True},
    {"pictures": ["a" * 17], "looked": True},
    {"pictures": ["A" * 16], "looked": True},
    {"pictures": [".."], "looked": True},
    {"pictures": ["../" + "a" * 13], "looked": True},
    {"pictures": [MADE_UP, MADE_UP], "looked": True},
    {"pictures": MADE_UP, "looked": True},
    {"pictures": {MADE_UP: 1}, "looked": True},
    {"pictures": None, "looked": True},
    {"pictures": [None], "looked": True},
    {"pictures": [MADE_UP], "looked": False},
    {"pictures": [MADE_UP]},
    {"pictures": [MADE_UP], "looked": None},
    {"pictures": [MADE_UP], "looked": "yes"},
])
def test_download_refuses_ids_that_are_not_ids(admin, body):
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    r = admin.post(URL, json={"location": "none", **body}, headers=JSON_HEADERS)
    assert r.status_code == 422, r.text
    nothing_started(admin, rows, grants)


def remove_zones(client, picture_id):
    (client.app.state.pictures.root / picture_id / "zones.jpg").unlink()


@pytest.mark.parametrize("case", ["no row", "no zones view", "one of two"])
def test_a_picture_that_is_gone_starts_nothing(admin, case):
    [picture] = kept_ids(admin, 1)
    ids = {"no row": [MADE_UP], "no zones view": [picture], "one of two": [picture, MADE_UP]}[case]
    if case == "no zones view":
        remove_zones(admin, picture)
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    r = admin.post(URL, json=with_pictures(ids), headers=JSON_HEADERS)
    assert r.status_code == 409 and r.json()["error"]["code"] == "picture_gone", r.text
    assert r.json()["error"]["message"] == GONE
    nothing_started(admin, rows, grants)


def test_a_picture_that_vanishes_while_the_folder_is_made_starts_nothing(admin, monkeypatch):
    """The files are there when the picture is read and gone when the folder links them."""
    ids = kept_ids(admin, 2)
    pictures = admin.app.state.pictures
    shot = pictures.shot

    def reading(stored, point):
        found = shot(stored, point)
        if stored.id == ids[1]:
            remove_zones(admin, ids[1])
        return found

    monkeypatch.setattr(pictures, "shot", reading)
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    r = admin.post(URL, json=with_pictures(ids), headers=JSON_HEADERS)
    assert r.status_code == 409 and r.json()["error"]["code"] == "picture_gone", r.text
    assert r.json()["error"]["message"] == GONE
    nothing_started(admin, rows, grants)


def test_no_room_starts_nothing(admin, monkeypatch):
    ids = kept_ids(admin, 1)
    monkeypatch.setattr(admin.app.state.pictures, "has_room", lambda: False)
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    r = admin.post(URL, json=with_pictures(ids), headers=JSON_HEADERS)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_space", r.text
    assert r.json()["error"]["message"] == NO_SPACE
    nothing_started(admin, rows, grants)


def test_two_pictures_with_one_file_name_start_nothing(admin):
    ids = kept_ids(admin, 2)
    with sqlite3.connect(admin.app.state.state.path) as con:
        con.execute("UPDATE pictures SET clean_at = (SELECT clean_at FROM pictures WHERE id = ?) WHERE id = ?",
                    (ids[0], ids[1]))
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    r = admin.post(URL, json=with_pictures(ids), headers=JSON_HEADERS)
    assert r.status_code == 409 and r.json()["error"]["code"] == "same_name", r.text
    assert r.json()["error"]["message"] == SAME_NAME
    nothing_started(admin, rows, grants)


def test_older_flows_start_no_download_and_leave_no_folder(admin):
    ids = kept_ids(admin, 1)
    admin.app.state.nodered.old_flows = True
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    r = admin.post(URL, json=with_pictures(ids), headers=JSON_HEADERS)
    assert r.status_code == 502 and r.json()["error"]["code"] == "nodered_old", r.text
    assert r.json()["error"]["message"] == NODERED_OLD
    assert folders(admin) == []
    assert len(admin.app.state.download_grants) == grants
    assert audit_rows(admin) == rows


@pytest.mark.parametrize("error", [NodeRedError("unreachable"), NodeRedError("refused", 401),
                                   NodeRedError("unexpected", 404)])
def test_node_red_refusing_leaves_no_folder(admin, monkeypatch, error):
    ids = kept_ids(admin, 1)

    def failing(*args):
        raise error

    monkeypatch.setattr(admin.app.state.nodered, "keep_copy", failing)
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    r = admin.post(URL, json=with_pictures(ids), headers=JSON_HEADERS)
    assert r.status_code == 502 and r.json()["error"]["code"] == "nodered_error"
    assert r.json()["error"]["message"] == (
        f"The download wasn't started. {NODERED_MESSAGES.get(error.code, 'Node-RED answered an error.')}")
    assert folders(admin) == []
    assert len(admin.app.state.download_grants) == grants
    assert audit_rows(admin) == rows


@pytest.mark.parametrize("failing", ["keep_copy", "grant"])
def test_any_other_failure_after_the_folder_removes_it_too(admin, monkeypatch, failing):
    ids = kept_ids(admin, 1)

    def broken(*args, **kwargs):
        raise RuntimeError("broken")

    if failing == "keep_copy":
        monkeypatch.setattr(admin.app.state.nodered, "keep_copy", broken)
    else:
        monkeypatch.setattr(admin.app.state.download_grants, "issue", broken)
    with pytest.raises(RuntimeError):
        admin.post(URL, json=with_pictures(ids), headers=JSON_HEADERS)
    assert folders(admin) == []


def test_a_disk_error_names_nothing(admin, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    [picture] = kept_ids(admin, 1)
    secret = f"/var/lib/tm-control/pictures/{picture}/clean.jpg"

    def failing(*args, **kwargs):
        raise OSError(errno.EIO, "Input/output error", secret)

    monkeypatch.setattr(os, "link", failing)
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    r = admin.post(URL, json=with_pictures([picture]), headers=JSON_HEADERS)
    assert r.status_code == 500 and r.json()["error"]["code"] == "storage", r.text
    nothing_started(admin, rows, grants)
    [stem] = stems_of(admin, [picture])
    for text in (r.text, *(record.getMessage() for record in caplog.records),
                 *(str(record.exc_info) for record in caplog.records)):
        for needle in ("/var/lib", picture, stem):
            assert needle not in text


def test_no_picture_fact_reaches_a_log_line(admin, caplog):
    caplog.set_level(logging.DEBUG)
    ids = kept_ids(admin, 2)
    r = admin.post(URL, json=with_pictures(ids, "exact"), headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    [name] = folders(admin)
    assert caplog.records
    needles = [*ids, *stems_of(admin, ids), name, "45.0", "122.0", "reference-pictures"]
    for record in caplog.records:
        message = record.getMessage()
        for needle in needles:
            assert needle not in message, needle


# The public map's choices in a copy: map_part, the request, the audit row, and the facts

POINT = (45.52252, -122.6912)  # the docs' example point
NODERED_OLD_MAP = ("The download wasn't started. Node-RED on this device is older than the control app and can't add "
                   "the public map's choices. Finish the software update, or download with no location.")
SHARING = InForce("maintainer", True, Level("exact", None), True, "2026-12")


def survey(survey_id="3f9a1c2e-si", display=None, size=None, status="in_use", lat=POINT[0], lon=POINT[1]) -> Survey:
    return Survey(id=survey_id, description=None, lat=lat, lon=lon, status=status, source="ui", created_at="",
                  updated_at="", headings=[], timezone=None, keep_pictures=False, map_display=display, map_size=size)


def in_use_of(client) -> str:
    in_use = Places(client.app.state.state).in_use()
    assert in_use is not None
    return in_use.id


def found_for(client) -> InForce:
    config = NodeRedConfig(client.app.state.config_path)
    return in_force.read(Consents(client.app.state.state), config.upload(),
                         client.app.state.manifest.sharing.maintainer_host)


def handed(client, monkeypatch) -> list[dict]:
    """The requests the fake Node-RED is handed, as handed (before it keeps them its way)."""
    requests = []
    keep = client.app.state.nodered.keep_copy

    def recording(ticket, request):
        requests.append(json.loads(json.dumps(request)))
        return keep(ticket, request)

    monkeypatch.setattr(client.app.state.nodered, "keep_copy", recording)
    return requests


@pytest.mark.parametrize("live, location, found", [
    pytest.param(False, "exact", SHARING, id="not-live"),
    pytest.param(True, "none", SHARING, id="copy-with-no-location"),
    pytest.param(True, "exact", SHARING._replace(sharing=False, map_on=False, notice_version=None), id="upload-off"),
    pytest.param(True, "exact", InForce(None, False, None, False, None), id="no-host"),
    pytest.param(True, "exact", SHARING._replace(target=None), id="no-target-while-sharing"),
])
def test_map_part_is_none_unless_live_sharing_and_a_location(live, location, found):
    assert map_part([survey(display="exact", size=1)], location, 8, found, live) is None


def test_map_part_says_the_map_is_off_with_no_place():
    part = map_part([survey(display="area", size=8)], "exact", 8, SHARING._replace(map_on=False), True)
    assert part == {
        "consent": {"target": "maintainer", "location": "exact", "public_map": False, "notice_version": "2026-12"},
        "places": [],
    }


EXACT = Level("exact", None)
NO_LEVEL = Level("none", None)
# (the server's level, its target, the place's display, the copy's location and size, the place expected: its mode
# and the size of its area, or None)
HOLD_CASES = [
    pytest.param(EXACT, "maintainer", ("exact", 1), ("exact", 8), ("block", 1), id="exact-server-block-exact-copy"),
    pytest.param(EXACT, "maintainer", ("exact", 1), ("approximate", 4), None, id="block-dropped-by-approximate-copy"),
    pytest.param(EXACT, "maintainer", ("area", 1), ("approximate", 4), ("area", 4), id="area-held-to-the-copy"),
    pytest.param(Level("approximate", 8), "maintainer", ("area", 2), ("exact", 8), ("area", 8),
                 id="area-held-to-the-server"),
    pytest.param(Level("approximate", 8), "maintainer", ("area", 2), ("approximate", 32), ("area", 32),
                 id="area-held-to-the-wider-copy"),
    pytest.param(NO_LEVEL, "maintainer", ("area", 8), ("exact", 8), None, id="server-with-no-location"),
    # A unit upgraded with the upload on has no level recorded: the database's size, 8, is the server's
    pytest.param(None, "maintainer", ("area", 1), ("approximate", 4), ("area", 8), id="no-level-in-force"),
    pytest.param(EXACT, "own:other.example.invalid", ("exact", 1), ("exact", 8), None, id="own-server-no-block"),
]


@pytest.mark.parametrize("server, target, display, copy, expected", HOLD_CASES)
def test_map_part_holds_places_to_the_coarser_of_the_copy_and_the_server(server, target, display, copy, expected):
    place = survey(display=display[0], size=display[1])
    found = InForce(target, True, server, True, "2026-12")
    part = map_part([place], copy[0], copy[1], found, True)
    assert part["consent"]["public_map"] is True
    assert part["consent"]["location"] == copy[0]
    if expected is None:
        assert part["places"] == []
        return
    mode, size = expected
    held = area(*POINT, size)
    assert part["places"] == [
        {"survey_id": place.id, "mode": mode, "lat": held.lat, "lon": held.lon, "radius_m": held.radius_m}]


@pytest.mark.parametrize("server, target, display, copy, expected",
                         [case for case in HOLD_CASES if case.values[4] is not None and case.values[4][0] == "area"])
def test_no_value_of_an_approximate_map_part_is_the_places_point(server, target, display, copy, expected):
    part = map_part([survey(display=display[0], size=display[1])], copy[0], copy[1],
                    InForce(target, True, server, True, "2026-12"), True)
    [place] = part["places"]
    assert place["lat"] != POINT[0] and place["lon"] != POINT[1]


def test_no_combination_lists_a_place_more_exactly_than_the_copy_or_the_server():
    """Review Focus 1 over every combination: the server's level (none in force, no location, exact, each size), its
    target, the place's display (off, the street block, each size), and the copy (exact, each size)."""
    servers = [None, NO_LEVEL, EXACT, *(Level("approximate", size) for size in SIZES)]
    targets = ["maintainer", "own:other.example.invalid"]
    displays = [("off", 8), ("exact", 1), *(("area", size) for size in SIZES)]
    copies = [("exact", 8), *(("approximate", size) for size in SIZES)]
    checked = 0
    for server, target, (display, display_size), (location, size) in itertools.product(
            servers, targets, displays, copies):
        place = survey(display=display, size=display_size)
        found = InForce(target, True, server, True, "2026-12")
        sent = public_map.entries([place], server, target).places
        listed = map_part([place], location, size, found, True)["places"]
        assert {entry["survey_id"] for entry in listed} <= set(sent)
        if location == "exact":
            assert listed == [{"survey_id": key, **value.model_dump()} for key, value in sent.items()]
        for entry in listed:
            server_entry = sent[entry["survey_id"]]
            assert entry["radius_m"] >= server_entry.radius_m
            assert entry["mode"] == "area" or server_entry.mode == "block"
            if location == "approximate":
                assert entry["mode"] == "area"
                assert entry["radius_m"] >= area(*POINT, size).radius_m
            if target != "maintainer":
                assert entry["mode"] == "area"
        checked += 1
    assert checked == 672


def test_map_part_for_an_own_server_names_no_host():
    found = InForce("own:other.example.invalid", True, EXACT, True, OWN_SERVER)
    part = map_part([survey(display="area", size=2)], "exact", 8, found, True)
    assert part["consent"]["target"] == "own"
    assert len(part["places"]) == 1
    text = json.dumps(part)
    for host in ("tb.example.invalid", "other.example.invalid", "example.invalid"):
        assert host not in text


def test_map_part_carries_the_notice_the_share_was_granted_under(admin):
    locate_in_use(admin)
    sharing_on(admin, location="exact", public_map=True)
    found = found_for(admin)
    part = map_part(Places(admin.app.state.state).list(), "exact", 8, found, True)
    assert part["consent"]["notice_version"] == admin.app.state.notice.version
    r = put(admin, target="own", host="other.example.invalid", location="exact", public_map=True,
            notice_version=None)
    assert r.status_code == 200, r.text
    found = found_for(admin)
    part = map_part(Places(admin.app.state.state).list(), "exact", 8, found, True)
    assert part["consent"] == {"target": "own", "location": "exact", "public_map": True, "notice_version": OWN_SERVER}


def test_map_part_lists_at_most_200_places():
    places = [survey(f"{n:08x}-si", "area", 8, "used") for n in range(201)]
    part = map_part(places, "exact", 8, SHARING, True)
    assert len(part["places"]) == public_map.MOST == 200
    assert [place["survey_id"] for place in part["places"]] == [place.id for place in places[:200]]


def test_an_approximate_map_part_lists_no_place_the_servers_list_leaves_out():
    # 215 places to show, the first 10 as their street blocks: the server's list is the first 200. An approximate copy
    # drops the 10 blocks, and must not fill their slots with places past the server's 200.
    places = [survey(f"{n:08x}-si", "exact" if n < 10 else "area", 1 if n < 10 else 8, "used") for n in range(215)]
    server = public_map.entries(places, SHARING.level, SHARING.target).places
    part = map_part(places, "approximate", 4, SHARING, True)
    listed = [place["survey_id"] for place in part["places"]]
    assert len(server) == 200
    assert set(listed) <= set(server)
    assert listed == [place.id for place in places[10:200]]


def by_file(client, **changes) -> None:
    """Sharing by file in force on a device where the public map is live: the notice read, no token."""
    map_live(client)
    r = put(client, target="file", **changes)
    assert r.status_code == 200, r.text


def test_a_by_file_copy_says_traffic_monitors_server(admin):
    locate_in_use(admin)
    by_file(admin, public_map=True)
    found = found_for(admin)
    assert found.target == "file"
    part = map_part(Places(admin.app.state.state).list(), "exact", 8, found, True)
    assert part["consent"] == {
        "target": "maintainer", "location": "exact", "public_map": True,
        "notice_version": admin.app.state.notice.version}
    assert "file" not in json.dumps(part["consent"])
    assert all("file" not in json.dumps(place) for place in part["places"])


# (the place's display, the copy's location and size, the place expected: its mode and the size of its area, or None)
BY_FILE_CASES = [
    pytest.param(("exact", 1), ("exact", 8), ("block", 1), id="block-in-an-exact-copy"),
    pytest.param(("exact", 1), ("approximate", 4), None, id="block-dropped-by-an-approximate-copy"),
    pytest.param(("area", 1), ("approximate", 4), ("area", 4), id="area-held-to-the-copy"),
    pytest.param(("area", 1), ("exact", 8), ("area", 1), id="area-kept-in-an-exact-copy"),
]


@pytest.mark.parametrize("display, copy, expected", BY_FILE_CASES)
def test_a_by_file_copy_is_held_to_its_own_choice(display, copy, expected):
    place = survey(display=display[0], size=display[1])
    found = InForce("file", True, Level("exact", None), True, "2026-12")
    part = map_part([place], copy[0], copy[1], found, True)
    assert part["consent"]["target"] == "maintainer"
    if expected is None:
        assert part["places"] == []
        return
    mode, size = expected
    held = area(*POINT, size)
    assert part["places"] == [
        {"survey_id": place.id, "mode": mode, "lat": held.lat, "lon": held.lon, "radius_m": held.radius_m}]


def test_the_facts_say_a_by_file_copy_carries_the_map_choices(admin):
    locate_in_use(admin)
    by_file(admin, public_map=True)
    assert sharing(admin)["download"]["map_choices"] is True
    map_live(admin, False)
    assert sharing(admin)["download"]["map_choices"] is False


def test_a_by_file_download_is_audited_as_any_other(admin):
    in_use = locate_in_use(admin)
    by_file(admin, public_map=True)
    public_map.store(admin.app.state.state, "file", {in_use: MapDisplay("exact", 1)})
    r = admin.post(URL, json={"location": "exact"}, headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    ticket = LINK.match(r.json()["url"]).group(1)
    part = request_kept(admin, ticket)["map"]
    assert part["consent"]["target"] == "maintainer"
    assert [(place["survey_id"], place["mode"]) for place in part["places"]] == [(in_use, "block")]
    assert audit_rows(admin)[-1] == ("sharing.download", "exact places=1 map_places=1")


def test_a_by_file_copy_carries_no_map_while_the_map_is_not_live(admin):
    in_use = locate_in_use(admin)
    by_file(admin, public_map=True)
    public_map.store(admin.app.state.state, "file", {in_use: MapDisplay("exact", 1)})
    map_live(admin, False)  # by file stays in force
    assert sharing(admin)["target"] == "file"
    r = admin.post(URL, json={"location": "exact"}, headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    ticket = LINK.match(r.json()["url"]).group(1)
    assert request_kept(admin, ticket)["map"] is None
    action, detail = audit_rows(admin)[-1]
    assert action == "sharing.download"
    assert "map_places" not in detail


def test_a_copy_without_the_map_part_is_posted_as_before(admin, monkeypatch):
    locate_in_use(admin)
    sharing_on(admin, location="exact", public_map=True)
    public_map.store(admin.app.state.state, "maintainer", {in_use_of(admin): MapDisplay("exact", 1)})
    map_live(admin, False)
    requests = handed(admin, monkeypatch)
    r = admin.post(URL, json={"location": "exact"}, headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    ticket = LINK.match(r.json()["url"]).group(1)
    assert request_kept(admin, ticket)["map"] is None
    [request] = requests
    assert "map" not in request
    assert audit_rows(admin)[-1] == ("sharing.download", "exact places=1")


@pytest.mark.parametrize("map_on, places", [(True, 1), (False, 0)])
def test_download_posts_the_map_part(admin, monkeypatch, map_on, places):
    in_use = locate_in_use(admin)
    sharing_on(admin, location="exact", public_map=map_on)
    if map_on:
        public_map.store(admin.app.state.state, "maintainer", {in_use: MapDisplay("exact", 1)})
    expected = map_part(Places(admin.app.state.state).list(), "exact", 8, found_for(admin), True)
    assert len(expected["places"]) == places
    requests = handed(admin, monkeypatch)
    r = admin.post(URL, json={"location": "exact"}, headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    ticket = LINK.match(r.json()["url"]).group(1)
    assert request_kept(admin, ticket)["map"] == expected
    assert requests[0]["map"] == expected
    assert audit_rows(admin)[-1] == ("sharing.download", f"exact places=1 map_places={places}")


def test_download_with_pictures_names_the_map_places_first(admin):
    ids = kept_ids(admin, 1)
    in_use = locate_in_use(admin)
    sharing_on(admin, location="exact", public_map=True)
    public_map.store(admin.app.state.state, "maintainer", {in_use: MapDisplay("exact", 1)})
    r = admin.post(URL, json=with_pictures(ids, "exact"), headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    assert audit_rows(admin)[-1] == ("sharing.download", "exact places=1 map_places=1 pictures=1")


@pytest.mark.parametrize("pictures", [False, True])
def test_flows_from_before_the_map_part_start_no_download(admin, pictures):
    ids = kept_ids(admin, 1) if pictures else []
    in_use = locate_in_use(admin)
    sharing_on(admin, location="exact", public_map=True)
    public_map.store(admin.app.state.state, "maintainer", {in_use: MapDisplay("exact", 1)})
    admin.app.state.nodered.flows_before_map = True
    rows, grants = audit_rows(admin), len(admin.app.state.download_grants)
    r = admin.post(URL, json=with_pictures(ids, "exact") if pictures else {"location": "exact"}, headers=JSON_HEADERS)
    assert r.status_code == 502 and r.json()["error"]["code"] == "nodered_old", r.text
    assert r.json()["error"]["message"] == NODERED_OLD_MAP
    assert folders(admin) == []
    assert len(admin.app.state.download_grants) == grants
    assert audit_rows(admin) == rows
    # with no location the copy carries no map part, so the same flows start it
    r = admin.post(URL, json=with_pictures(ids) if pictures else {"location": "none"}, headers=JSON_HEADERS)
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("live, enabled, map_on, expected", [
    pytest.param(False, True, True, False, id="not-live"),
    pytest.param(True, False, False, False, id="live-upload-off"),
    pytest.param(True, True, True, True, id="live-sharing-map-on"),
    pytest.param(True, True, False, True, id="live-sharing-map-off"),
])
def test_the_facts_say_whether_a_copy_carries_the_map_choices(admin, live, enabled, map_on, expected):
    locate_in_use(admin)
    sharing_on(admin, enabled=enabled, public_map=map_on)
    map_live(admin, live)
    assert sharing(admin)["download"]["map_choices"] is expected


def test_a_config_that_cannot_be_read_carries_no_map_part(admin, monkeypatch):
    in_use = locate_in_use(admin)
    sharing_on(admin, location="exact", public_map=True)
    public_map.store(admin.app.state.state, "maintainer", {in_use: MapDisplay("exact", 1)})
    assert sharing(admin)["download"]["map_choices"] is True
    admin.app.state.config_path.write_text("thingsboard: [not, a, mapping\n")
    page = admin.get("/api/v1/sharing")  # the page says the file can't be read, so no fact says the copy carries them
    assert page.status_code != 200 and "download" not in page.json()
    requests = handed(admin, monkeypatch)
    r = admin.post(URL, json={"location": "exact"}, headers=JSON_HEADERS)
    assert r.status_code == 200, r.text
    ticket = LINK.match(r.json()["url"]).group(1)
    assert request_kept(admin, ticket)["map"] is None
    assert "map" not in requests[0]
    assert audit_rows(admin)[-1] == ("sharing.download", "exact places=1")


# The preview shows the public map's two tables

MAP_COLUMNS = ["survey_id", "mode", "lat", "lon", "radius_m"]
CONSENT_COLUMNS = ["target", "location", "public_map", "notice_version"]


def test_preview_shows_the_map_tables(admin):
    in_use = locate_in_use(admin)
    hold_rows(admin, in_use, STORED_NOW)
    sharing_on(admin, location="exact", public_map=True)
    public_map.store(admin.app.state.state, "maintainer", {in_use: MapDisplay("area", 8)})
    tables, _ = preview_of(admin, "exact")
    assert list(tables) == ["deployment", EXACT_TABLE, CONSENT_TABLE, MAP_TABLE]
    assert tables[CONSENT_TABLE]["columns"] == CONSENT_COLUMNS
    assert tables[CONSENT_TABLE]["rows"] == [["maintainer", "exact", 1, admin.app.state.notice.version]]
    held = area(*POINT, 8)
    assert tables[MAP_TABLE]["columns"] == MAP_COLUMNS
    assert tables[MAP_TABLE]["rows"] == [[in_use, "area", held.lat, held.lon, held.radius_m]]


def test_preview_shows_the_record_alone_while_the_map_is_off(admin):
    in_use = locate_in_use(admin)
    hold_rows(admin, in_use, STORED_NOW)
    sharing_on(admin, location="exact", public_map=False)
    tables, _ = preview_of(admin, "exact")
    assert list(tables)[-2:] == [CONSENT_TABLE, MAP_TABLE]
    assert tables[CONSENT_TABLE]["rows"] == [["maintainer", "exact", 0, admin.app.state.notice.version]]
    assert tables[MAP_TABLE]["columns"] == MAP_COLUMNS
    assert tables[MAP_TABLE]["rows"] == []


def test_preview_leaves_a_shown_place_out_of_the_map_table_when_no_row_names_it(admin):
    in_use = locate_in_use(admin)
    used_place(admin, "aaaaaaaa-si", 45.0, -122.0)
    hold_rows(admin, in_use, STORED_NOW)
    hold_rows(admin, "aaaaaaaa-si")
    sharing_on(admin, location="exact", public_map=True)
    public_map.store(admin.app.state.state, "maintainer",
                     {in_use: MapDisplay("area", 8), "aaaaaaaa-si": MapDisplay("area", 8)})
    # the request would list both places; the preview holds back the one the database has no row for
    assert [place["survey_id"] for place in map_part(Places(admin.app.state.state).list(), "exact", 8,
                                                     found_for(admin), True)["places"]] == [in_use, "aaaaaaaa-si"]
    tables, _ = preview_of(admin, "exact")
    assert [row[0] for row in tables[MAP_TABLE]["rows"]] == [in_use]


def test_preview_leaves_a_place_it_does_not_show_out_of_the_map_table(admin):
    in_use = locate_in_use(admin)
    hold_rows(admin, in_use, STORED_NOW)
    others = [f"{n + 11:08x}-si" for n in range(3)]
    for other in others:
        used_place(admin, other, 45.0, -122.0)
        hold_rows(admin, other, STORED_NOW)
    sharing_on(admin, location="exact", public_map=True)
    public_map.store(admin.app.state.state, "maintainer", {place: MapDisplay("area", 8) for place in [in_use, *others]})
    tables, body = preview_of(admin, "exact")
    assert body["more_places"] == 1
    assert len(tables[MAP_TABLE]["rows"]) == 3
    assert tables[MAP_TABLE]["rows"][0][0] == in_use


def test_preview_has_no_map_table_for_a_copy_with_no_location(admin):
    in_use = locate_in_use(admin)
    hold_rows(admin, in_use, STORED_NOW)
    sharing_on(admin, location="exact", public_map=True)
    public_map.store(admin.app.state.state, "maintainer", {in_use: MapDisplay("area", 8)})
    tables, _ = preview_of(admin, "none")
    assert list(tables) == ["deployment"]


@pytest.mark.parametrize("location, size", [("none", None), ("approximate", 8), ("exact", None)])
def test_preview_is_unchanged_while_the_map_is_not_live(admin, location, size):
    in_use = locate_in_use(admin)
    hold_rows(admin, in_use, STORED_NOW)
    sharing_on(admin, location="exact", public_map=True)
    public_map.store(admin.app.state.state, "maintainer", {in_use: MapDisplay("area", 8)})
    map_live(admin, False)
    tables, _ = preview_of(admin, location, size)
    assert CONSENT_TABLE not in tables and MAP_TABLE not in tables
    assert list(tables) == ["deployment", *([] if location == "none" else
                                            [APPROXIMATE_TABLE if location == "approximate" else EXACT_TABLE])]
