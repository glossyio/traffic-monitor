"""The Sharing page's API: /api/v1/sharing (what the unit uploads, where, and what the owner agreed to).

claimed_client runs in fake mode: its config.yml is the seeded copy of fixtures/node_red_config_ok.yml, whose upload
is off and goes to tb.example.invalid, which the fixture manifest names as the maintainer's server. Its Node-RED is
fake.FakeNodeRed, whose status reports an accepted upload a minute ago while the upload is on. The token is the fake
secrets' `entered` value. Nothing here logs or audits a host, a token, or a notice version
(test_the_audit_row_names_fields_only, test_no_host_or_token_in_any_log_line).
"""

import dataclasses
import importlib
import logging
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from ruamel.yaml import YAML

from tm_control.adapters.nodered import NodeRedError
from tm_control.core.auth import Users
from tm_control.core.secrets import THINGSBOARD_ACCESS_TOKEN
from tm_control.modules.location import square
from tm_control.modules.location.config import NodeRedConfig
from tm_control.modules.location.places import MapDisplay, Places
from tm_control.modules.sharing import follow, public_map
from tm_control.modules.sharing.consents import FILE, MAINTAINER, OWN_SERVER, Consents, Level, target_key

sharing_router = importlib.import_module("tm_control.modules.sharing.router")

BASE = "http://tm-test.local"
ORIGIN = {"Origin": BASE}
JSON_HEADERS = {**ORIGIN, "Content-Type": "application/json"}  # the cross-site check wants JSON on every non-GET
ADMIN = ("admin", "correct horse 1")
VIEWER = ("viewer", "viewer pass 1")
MAINTAINER_HOST = "tb.example.invalid"  # the fixture manifest's maintainer_host
OTHER = "other.example.invalid"
TOKEN = "tb-placeholder-0001"
CHANGED_NOTE = "the server changed"
OFF_NOTE = "the upload was off in config.yml"  # follow's, for a hand edit


@pytest.fixture
def admin(claimed_client, login):
    login(claimed_client, *ADMIN)
    return claimed_client


@pytest.fixture
def viewer_login(claimed_client, login):
    """Log the client in as a viewer (created on first use); log in as the admin again with login(client, *ADMIN)."""
    users = Users(claimed_client.app.state.state)

    def as_viewer():
        if users.by_username(VIEWER[0]) is None:
            users.create(*VIEWER, "viewer")
        login(claimed_client, *VIEWER)

    return as_viewer


def notice(client) -> str:
    return client.app.state.notice.version


def admin_id(client) -> int:
    return Users(client.app.state.state).by_username(ADMIN[0]).id


def set_token(client, value=TOKEN):
    client.app.state.secrets.entered[THINGSBOARD_ACCESS_TOKEN] = value


def body(client, **changes) -> dict:
    """A valid save for the maintainer's server with the upload on, changed by `changes`."""
    base = {
        "target": "maintainer", "host": None, "protocol": "https", "port": None, "enabled": True,
        "location": "approximate", "size": 8, "public_map": False, "notice_version": notice(client),
    }
    return {**base, **changes}


def put(client, **changes):
    return client.put("/api/v1/sharing", json=body(client, **changes), headers=ORIGIN)


def get(client) -> dict:
    r = client.get("/api/v1/sharing")
    assert r.status_code == 200, r.text
    return r.json()


def rows(client) -> list[tuple]:
    con = client.app.state.state.connect()
    try:
        return [tuple(row) for row in con.execute(
            "SELECT target, consent, granted, notice_version, user_id, note FROM sharing_consents ORDER BY id"
        )]
    finally:
        con.close()


def levels(client) -> list[tuple]:
    """The `location` rows, as (level, size, granted), oldest first."""
    con = client.app.state.state.connect()
    try:
        return [tuple(row) for row in con.execute(
            "SELECT level, size, granted FROM sharing_consents WHERE consent = 'location' ORDER BY id"
        )]
    finally:
        con.close()


def old_exact_rows(client) -> list[tuple]:
    con = client.app.state.state.connect()
    try:
        return [tuple(row) for row in con.execute(
            "SELECT target, granted FROM sharing_consents WHERE consent = 'exact_location' ORDER BY id"
        )]
    finally:
        con.close()


def audit_rows(client) -> list[tuple]:
    con = client.app.state.state.connect()
    try:
        return [tuple(row) for row in con.execute(
            "SELECT action, detail FROM audit WHERE action LIKE 'sharing.%' ORDER BY id"
        )]
    finally:
        con.close()


def all_audit_rows(client) -> list[tuple]:
    """The `sharing.*` and `survey.map` rows, as (action, detail), oldest first."""
    con = client.app.state.state.connect()
    try:
        return [tuple(row) for row in con.execute(
            "SELECT action, detail FROM audit WHERE action LIKE 'sharing.%' OR action = 'survey.map' ORDER BY id"
        )]
    finally:
        con.close()


def map_audit_rows(client) -> list[str]:
    """The `survey.map` rows' details, oldest first."""
    con = client.app.state.state.connect()
    try:
        return [row["detail"] for row in con.execute("SELECT detail FROM audit WHERE action = 'survey.map' ORDER BY id")]
    finally:
        con.close()


def file_data(client) -> dict:
    return YAML(typ="safe", pure=True).load(client.app.state.config_path.read_text())


def backups(client) -> list:
    path = client.app.state.config_path
    return sorted(path.parent.glob(f"{path.name}.*.bak"))


def error(r, status: int, code: str) -> dict:
    assert r.status_code == status, r.text
    found = r.json()["error"]
    assert found["code"] == code, found
    return found


def map_live(client, live: bool = True) -> None:
    manifest = client.app.state.manifest
    sharing = dataclasses.replace(manifest.sharing, public_map_live=live)
    client.app.state.manifest = manifest.model_copy(update={"sharing": sharing})


def place(client, display=None, size=None, status="in_use", lat=45.0, lon=-122.0) -> str:
    """A place in the store (the fixtures' point unless told otherwise), with `display` at `size` stored for the server
    the file's upload goes to when given. Its id."""
    places = Places(client.app.state.state)
    survey_id = f"{len(places.list()):08x}-si"
    places.create(survey_id, None, lat, lon, [], "ui", status, None)
    if display is not None:
        target = target_key(file_data(client)["thingsboard"]["host"], MAINTAINER_HOST)
        public_map.store(client.app.state.state, target, {survey_id: MapDisplay(display, size)})
    return survey_id


def displays(client) -> dict:
    """Every place's display, as (display, size), or None for none chosen."""
    return {each.id: each.shown_as and tuple(each.shown_as) for each in Places(client.app.state.state).list()}


def listed(client) -> set:
    """The ids the file's sharing: block lists on the public map."""
    return set((file_data(client).get("sharing") or {}).get("public_places") or {})


def map_on(client, **changes) -> None:
    """Share data and the public map on for the maintainer's server (live), at `changes`' level."""
    set_token(client)
    map_live(client)
    r = put(client, public_map=True, **changes)
    assert r.status_code == 200, r.text


# Who may do what


def test_sharing_needs_a_login_and_put_needs_an_admin(claimed_client, viewer_login, login):
    client = claimed_client
    assert client.get("/api/v1/sharing").status_code == 401
    assert client.get("/api/v1/sharing/notice").status_code == 401
    assert client.put("/api/v1/sharing", json=body(client), headers=ORIGIN).status_code == 401
    assert client.post("/api/v1/sharing/reviewed", headers=JSON_HEADERS).status_code == 401

    viewer_login()
    state = get(client)
    assert state["writable"] is False
    assert state["token"] is None
    assert client.get("/api/v1/sharing/notice").status_code == 200
    error(client.put("/api/v1/sharing", json=body(client), headers=ORIGIN), 403, "forbidden")
    error(client.post("/api/v1/sharing/reviewed", headers=JSON_HEADERS), 403, "forbidden")

    login(client, *ADMIN)
    state = get(client)
    assert state["writable"] is True
    assert state["token"]["name"] == THINGSBOARD_ACCESS_TOKEN
    assert state["token"]["set"] is False


def test_a_viewer_never_sees_an_own_servers_host(admin, viewer_login, login):
    set_token(admin)
    viewer_login()
    state = get(admin)
    assert state["target"] == "maintainer"
    assert state["host"] == MAINTAINER_HOST  # the maintainer's server isn't the operator's

    login(admin, *ADMIN)
    assert put(admin, target="own", host=OTHER).status_code == 200
    viewer_login()
    r = admin.get("/api/v1/sharing")
    assert r.status_code == 200
    state = r.json()
    assert state["target"] == "own"
    assert state["host"] is None
    assert state["token"] is None
    assert state["maintainer_host"] == MAINTAINER_HOST
    assert OTHER not in r.text
    assert TOKEN not in r.text


def test_a_viewer_sees_the_level_and_no_token(admin, viewer_login, login):
    set_token(admin)
    assert put(admin, location="approximate", size=2).status_code == 200
    viewer_login()
    state = get(admin)
    assert state["location"]["location"] == "approximate"
    assert state["location"]["size"] == 2
    assert state["location"]["recorded"] is True
    assert state["token"] is None
    assert state["download"] is None
    login(admin, *ADMIN)


def test_the_notice_is_served(admin):
    r = admin.get("/api/v1/sharing/notice")
    assert r.status_code == 200
    assert r.json() == {"version": notice(admin), "markdown": admin.app.state.notice.markdown}


# What a save does


def test_a_new_unit_shares_nothing(admin):
    state = get(admin)
    assert state["enabled"] is False
    assert state["target"] == "maintainer"  # the fixture's host is the manifest's maintainer_host
    for name in ("share_data", "public_map"):
        assert state[name] == {"granted": False, "at": None, "notice_version": None}
    assert state["location"] == {
        "location": "approximate", "size": 8, "recorded": False, "at": None, "notice_version": None,
    }
    assert "exact_location" not in state
    assert state["notice_version"] == notice(admin)
    assert state["notice_current"] is False
    assert state["review_needed"] is False
    assert state["public_map_live"] is False
    assert state["has_location"] is True
    assert "precision" not in state
    assert state["server"] == {"state": "off", "at": None}
    assert rows(admin) == []


def test_a_place_with_no_point_has_no_location(admin):
    path = admin.app.state.config_path
    text = path.read_text()
    assert "    lat: 45.0\n    lon: -122.0\n" in text
    path.write_text(text.replace("    lat: 45.0\n    lon: -122.0\n", "    lat:\n    lon:\n", 1))
    assert get(admin)["has_location"] is False


def test_turning_on_needs_a_token(admin):
    found = error(put(admin), 409, "no_token")
    assert found["message"] == "Set the access token first."
    assert rows(admin) == []
    assert file_data(admin)["thingsboard"]["enabled"] is False


def test_turning_on_records_share_data_under_the_notice_version(admin):
    set_token(admin)
    r = put(admin)
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["enabled"] is True
    assert state["share_data"]["granted"] is True
    assert state["share_data"]["notice_version"] == notice(admin)
    assert state["notice_current"] is True
    assert state["token"]["set"] is True
    assert rows(admin) == [
        (MAINTAINER, "share_data", 1, notice(admin), admin_id(admin), None),
        (MAINTAINER, "location", 1, notice(admin), admin_id(admin), None),  # the form's own start, now chosen
    ]
    assert levels(admin) == [("approximate", 8, 1)]
    assert state["location"]["recorded"] is True
    data = file_data(admin)
    assert data["thingsboard"]["enabled"] is True
    assert data["thingsboard"]["host"] == MAINTAINER_HOST
    assert data["thingsboard"]["protocol"] == "https"
    assert "port" not in data["thingsboard"]
    assert data["sharing"] == {
        "target": "maintainer", "host": MAINTAINER_HOST, "location": "approximate", "rounded_rows": True,
        "approximate_location": None, "public_map": False, "public_places": {}, "notice_version": notice(admin),
    }


def test_turning_off_withdraws_share_data_and_needs_no_notice(admin):
    set_token(admin)
    assert put(admin, location="exact").status_code == 200
    r = put(admin, enabled=False, location="approximate", notice_version=None)
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["enabled"] is False
    assert state["share_data"]["granted"] is False
    assert state["location"]["recorded"] is False
    assert rows(admin)[-2:] == [
        (MAINTAINER, "share_data", 0, notice(admin), admin_id(admin), None),
        (MAINTAINER, "location", 0, notice(admin), admin_id(admin), None),
    ]
    data = file_data(admin)
    assert data["thingsboard"]["enabled"] is False
    assert data["sharing"]["location"] == "approximate"
    assert data["sharing"]["notice_version"] is None


def test_the_exact_location_needs_share_data_and_https(admin):
    set_token(admin)
    found = error(put(admin, target="own", host=OTHER, protocol="http", location="exact"), 422, "validation")
    assert found["message"] == "The exact location is only sent over https."
    assert found["detail"] == {"field": "location"}
    found = error(put(admin, enabled=False, location="exact"), 422, "validation")
    assert found["message"] == "Turn on Share data first."
    assert found["detail"] == {"field": "location"}
    found = error(put(admin, enabled=False, public_map=True), 422, "validation")
    assert found["detail"] == {"field": "public_map"}
    assert rows(admin) == []


SEVEN = [
    ({"location": "none"}, ("none", None), ("none", False)),
    ({"location": "approximate", "size": 32}, ("approximate", 32), ("approximate", False)),
    ({"location": "approximate", "size": 8}, ("approximate", 8), ("approximate", True)),
    ({"location": "approximate", "size": 4}, ("approximate", 4), ("approximate", True)),
    ({"location": "approximate", "size": 2}, ("approximate", 2), ("approximate", True)),
    ({"location": "approximate", "size": 1}, ("approximate", 1), ("approximate", True)),
    ({"location": "exact"}, ("exact", None), ("exact", True)),
]


@pytest.mark.parametrize(("choice", "stored", "block"), SEVEN)
def test_saving_a_level_records_it_and_writes_the_block(admin, choice, stored, block):
    set_token(admin)
    assert admin.get("/api/v1/surveys").status_code == 200  # the reconcile gives the file's place its survey id
    r = put(admin, **choice)
    assert r.status_code == 200, r.text
    assert levels(admin) == [(*stored, 1)]
    assert [row for row in rows(admin) if row[1] == "location"] == [
        (MAINTAINER, "location", 1, notice(admin), admin_id(admin), None)
    ]
    state = r.json()["location"]
    assert (state["location"], state["size"] if stored[1] else 8) == (stored[0], stored[1] or 8)
    assert state["recorded"] is True and state["at"] is not None and state["notice_version"] == notice(admin)
    sharing = file_data(admin)["sharing"]
    assert (sharing["location"], sharing["rounded_rows"]) == block
    area = sharing["approximate_location"]
    if stored[0] == "approximate":
        found = square.area(45.0, -122.0, stored[1])
        assert area == {
            "survey_id": file_data(admin)["deployment"]["survey_id"],
            "lat": found.lat, "lon": found.lon, "radius_m": found.radius_m,
        }
    else:
        assert area is None
    assert old_exact_rows(admin) == []
    # Saving the same again records nothing
    count = len(rows(admin))
    assert put(admin, notice_version=None, **choice).status_code == 200
    assert rows(admin)[count:] == []


def test_an_unchanged_level_records_nothing(admin):
    set_token(admin)
    assert put(admin, location="approximate", size=4).status_code == 200
    count = len(rows(admin))
    assert put(admin, location="approximate", size=4, notice_version=None).status_code == 200
    assert put(admin, location="approximate", size=4).status_code == 200
    assert rows(admin)[count:] == []
    assert put(admin, location="approximate", size=2).status_code == 200
    assert levels(admin) == [("approximate", 4, 1), ("approximate", 2, 1)]


def test_a_size_is_kept_only_for_an_approximate_location(admin):
    set_token(admin)
    assert put(admin, location="exact", size=4).status_code == 200
    assert levels(admin) == [("exact", None, 1)]
    assert get(admin)["location"]["size"] == 8
    assert put(admin, location="none", size=2).status_code == 200
    assert levels(admin)[-1] == ("none", None, 1)
    state = get(admin)["location"]
    assert (state["location"], state["size"], state["recorded"]) == ("none", 8, True)


@pytest.mark.parametrize("size", [3, 0, 16, "8", 8.0, True, None])
def test_a_size_that_is_not_one_of_the_five_is_refused(admin, size):
    set_token(admin)
    assert put(admin, location="approximate", size=size).status_code == 422
    assert rows(admin) == []


def test_a_body_with_the_old_keys_is_refused(admin):
    set_token(admin)
    old = body(admin)
    del old["location"], old["size"]
    old["exact_location"] = True
    assert admin.put("/api/v1/sharing", json=old, headers=ORIGIN).status_code == 422
    assert admin.put("/api/v1/sharing", json={**body(admin), "public_map": "rounded_point"}, headers=ORIGIN
                     ).status_code == 422
    assert rows(admin) == []


def test_the_map_can_be_turned_on_for_an_own_server_once_live(admin):
    set_token(admin)
    for changes in ({}, {"target": "own", "host": OTHER}):
        found = error(put(admin, public_map=True, **changes), 409, "map_not_live")
        assert found["message"] == "The public map isn't live yet."
    assert rows(admin) == []
    map_live(admin)
    r = put(admin, public_map=True)
    assert r.status_code == 200, r.text
    assert r.json()["public_map"]["granted"] is True
    assert r.json()["public_map_live"] is True
    assert (MAINTAINER, "public_map", 1, notice(admin), admin_id(admin), None) in rows(admin)
    assert file_data(admin)["sharing"]["public_map"] is True
    r = put(admin, target="own", host=OTHER, public_map=True, notice_version=None)
    assert r.status_code == 200, r.text
    assert r.json()["public_map"]["granted"] is True
    assert ("own:" + OTHER, "public_map", 1, OWN_SERVER, admin_id(admin), None) in rows(admin)
    assert file_data(admin)["sharing"]["public_map"] is True


# The places on the public map


def test_turning_the_map_on_with_a_choice_shows_the_place_in_use(admin):
    set_token(admin)
    map_live(admin)
    here = place(admin)
    r = put(admin, public_map=True, place_map={"survey_id": here, "display": "area", "size": 8})
    assert r.status_code == 200, r.text
    assert displays(admin) == {here: ("area", 8)}
    assert listed(admin) == {here}
    assert r.json()["map_places"] == {"shown": 1, "left_out": 0, "stored": 1}
    assert public_map.chosen_for(admin.app.state.state) == MAINTAINER


def test_turning_the_map_on_with_no_choice_shows_no_place(admin):
    set_token(admin)
    map_live(admin)
    here = place(admin)
    r = put(admin, public_map=True)
    assert r.status_code == 200, r.text
    assert displays(admin) == {here: None}
    assert listed(admin) == set()
    assert r.json()["map_places"] == {"shown": 0, "left_out": 0, "stored": 0}


def test_turning_the_map_on_again_asks_before_places_show(admin):
    set_token(admin)
    map_live(admin)
    assert put(admin).status_code == 200  # Share data on, the map off
    first = place(admin, "area", 8)
    second = place(admin, "area", 32, status="used")
    count = len(rows(admin))
    before = admin.app.state.config_path.read_text()
    found = error(put(admin, public_map=True), 409, "places_change")
    assert found["message"] == "Saving this changes what the public map shows."
    assert found["detail"] == {"shown": 2, "resized": 0, "turned_off": 0}
    assert rows(admin)[count:] == []
    assert admin.app.state.config_path.read_text() == before

    r = put(admin, public_map=True, confirm_places=True)
    assert r.status_code == 200, r.text
    assert listed(admin) == {first, second}
    assert displays(admin) == {first: ("area", 8), second: ("area", 32)}


def test_a_coarser_choice_for_the_server_holds_every_place(admin):
    map_on(admin, location="exact")
    first = place(admin, "area", 2)
    second = place(admin, "exact", 1, status="used")
    third = place(admin, "area", 8, status="used")
    get(admin)  # the file follows the record: all three listed
    assert listed(admin) == {first, second, third}

    found = error(put(admin, public_map=True, location="approximate", size=4), 409, "places_change")
    assert found["detail"] == {"shown": 0, "resized": 1, "turned_off": 1}
    assert displays(admin) == {first: ("area", 2), second: ("exact", 1), third: ("area", 8)}

    r = put(admin, public_map=True, location="approximate", size=4, confirm_places=True)
    assert r.status_code == 200, r.text
    assert displays(admin) == {first: ("area", 4), second: ("off", 4), third: ("area", 8)}
    assert listed(admin) == {first, third}


def test_no_location_for_the_server_turns_every_place_off(admin):
    map_on(admin)
    first = place(admin, "area", 8)
    second = place(admin, "area", 32, status="used")
    get(admin)
    found = error(put(admin, public_map=True, location="none"), 409, "places_change")
    assert found["detail"] == {"shown": 0, "resized": 0, "turned_off": 2}
    assert put(admin, public_map=True, location="none", confirm_places=True).status_code == 200
    assert displays(admin) == {first: ("off", 8), second: ("off", 32)}
    assert listed(admin) == set()


def test_a_place_turned_off_stays_off_when_the_choice_is_made_finer(admin):
    map_on(admin)
    first = place(admin, "area", 8)
    get(admin)
    assert put(admin, public_map=True, location="none", confirm_places=True).status_code == 200
    r = put(admin, public_map=True, location="approximate", size=1)  # nothing to ask: nothing changes
    assert r.status_code == 200, r.text
    assert displays(admin) == {first: ("off", 8)}
    assert listed(admin) == set()


def test_a_save_that_leaves_the_map_off_changes_no_display(admin):
    set_token(admin)
    map_live(admin)
    assert put(admin, location="approximate", size=1).status_code == 200
    first = place(admin, "area", 1)
    second = place(admin, "exact", 1, status="used")
    r = put(admin, location="approximate", size=8)
    assert r.status_code == 200, r.text
    assert displays(admin) == {first: ("area", 1), second: ("exact", 1)}
    assert r.json()["map_places"] == {"shown": 0, "left_out": 0, "stored": 2}


def test_an_old_pages_save_turns_the_map_off(admin):
    map_on(admin)
    first = place(admin, "area", 8)
    get(admin)
    assert listed(admin) == {first}
    sent = body(admin)
    assert "place_map" not in sent and "confirm_places" not in sent
    r = admin.put("/api/v1/sharing", json=sent, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert r.json()["public_map"]["granted"] is False
    assert listed(admin) == set()
    assert displays(admin) == {first: ("area", 8)}


def test_changing_the_server_clears_the_places_displays(admin):
    map_on(admin)
    here = place(admin, "area", 8)
    there = place(admin, "area", 32, status="used")
    get(admin)
    r = put(admin, target="own", host=OTHER, public_map=True, notice_version=None,
            place_map={"survey_id": here, "display": "area", "size": 8})
    assert r.status_code == 200, r.text  # no confirmation: the server's choices start again
    assert displays(admin) == {here: ("area", 8), there: None}
    assert listed(admin) == {here}
    assert public_map.chosen_for(admin.app.state.state) == "own:" + OTHER

    r = put(admin)  # back to the maintainer's, the map off
    assert r.status_code == 200, r.text
    assert displays(admin) == {here: None, there: None}
    assert public_map.chosen_for(admin.app.state.state) is None


def test_a_place_map_is_judged_by_the_level_being_saved(admin):
    map_on(admin, location="exact")
    here = place(admin)
    found = error(
        put(admin, public_map=True, location="approximate", size=8,
            place_map={"survey_id": here, "display": "area", "size": 4}),
        422, "validation",
    )
    assert found["message"] == "A place can't show more exactly than the server receives."
    assert found["detail"] == {"field": "place_map"}
    assert displays(admin) == {here: None}

    assert put(admin, public_map=True, location="approximate", size=8).status_code == 200
    r = put(admin, public_map=True, location="exact", place_map={"survey_id": here, "display": "exact", "size": 8})
    assert r.status_code == 200, r.text
    assert displays(admin) == {here: ("exact", 8)}
    assert listed(admin) == {here}
    assert file_data(admin)["sharing"]["public_places"][here]["mode"] == "block"


@pytest.mark.parametrize("case", ["map_off", "no_place", "no_location"])
def test_a_place_map_needs_the_map_and_a_place(admin, case):
    set_token(admin)
    map_live(admin)
    if case == "map_off":
        chosen = {"survey_id": place(admin), "display": "area", "size": 8}
        found = error(put(admin, place_map=chosen), 422, "validation")
        assert found["detail"] == {"field": "place_map"}
        assert found["message"] == "Turn on the public map first."
    elif case == "no_place":
        chosen = {"survey_id": place(admin, status="used"), "display": "area", "size": 8}
        found = error(put(admin, public_map=True, place_map=chosen), 409, "no_place")
        assert found["message"] == "No place is in use."
    else:
        chosen = {"survey_id": place(admin, lat=None, lon=None), "display": "area", "size": 8}
        found = error(put(admin, public_map=True, place_map=chosen), 409, "no_location")
        assert found["message"] == "This place has no location, so there is nothing to show."
    assert rows(admin) == []
    assert all(shown is None for shown in displays(admin).values())


def test_a_place_map_for_another_place_is_refused(admin):
    """The page showed one place; another was deployed (a second tab) before the save: the choice is stored nowhere."""
    map_on(admin)
    shown = admin.get("/api/v1/surveys").json()["in_use"]
    assert get(admin)["map_place"]["survey_id"] == shown
    created = admin.post("/api/v1/surveys", json={"description": None, "lat": 45.0, "lon": -122.0, "headings": []},
                         headers=ORIGIN)
    assert created.status_code == 201, created.text
    other = created.json()["id"]
    r = admin.post(f"/api/v1/surveys/{other}/deploy", json={"headings": []}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    count, before, audited = len(rows(admin)), admin.app.state.config_path.read_text(), len(audit_rows(admin))
    error(put(admin, public_map=True, place_map={"display": "area", "size": 8}), 422, "validation")  # no id
    for survey_id in (shown, "ffffffff-si"):  # the place the page showed, and an id the store doesn't know
        found = error(
            put(admin, public_map=True, place_map={"survey_id": survey_id, "display": "area", "size": 8}),
            409, "place_changed",
        )
        assert found["message"] == "The place in use changed. Reload the page and try again."
    assert rows(admin)[count:] == []
    assert admin.app.state.config_path.read_text() == before
    assert len(audit_rows(admin)) == audited
    assert displays(admin) == {shown: None, other: None}
    assert listed(admin) == set()


def test_place_changed_comes_after_the_map_and_before_the_location(admin):
    set_token(admin)
    map_live(admin)
    place(admin, lat=None, lon=None)  # in use, with no location
    elsewhere = {"survey_id": "ffffffff-si", "display": "area", "size": 8}
    found = error(put(admin, place_map=elsewhere), 422, "validation")
    assert found["detail"] == {"field": "place_map"}
    error(put(admin, public_map=True, place_map=elsewhere), 409, "place_changed")
    assert rows(admin) == []


def test_a_failed_save_of_the_displays_puts_the_file_back(admin, monkeypatch):
    map_on(admin)
    first = place(admin, "area", 8)
    get(admin)

    def fails(*args, **kwargs):
        raise RuntimeError("the database is locked")

    monkeypatch.setattr(public_map, "store", fails)
    client = TestClient(admin.app, base_url=BASE, raise_server_exceptions=False, cookies=dict(admin.cookies))
    r = client.put("/api/v1/sharing", json=body(admin, public_map=True, location="approximate", size=32,
                                               confirm_places=True), headers=ORIGIN)
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal"
    assert displays(admin) == {first: ("area", 8)}
    app_state = admin.app.state
    surveys = Places(app_state.state).list()
    level = Consents(app_state.state).level(MAINTAINER)
    wanted = public_map.entries(surveys, level, MAINTAINER).places
    assert {key: value["radius_m"] for key, value in file_data(admin)["sharing"]["public_places"].items()} == {
        key: value.radius_m for key, value in wanted.items()
    }


def test_the_audit_row_names_places_and_never_a_display(admin):
    """`sharing.update` names `places` only; a `survey.map` row after it names each display the save stored."""
    map_on(admin)
    here = place(admin)
    before = len(all_audit_rows(admin))
    chosen = {"survey_id": here, "display": "area", "size": 32}
    assert put(admin, public_map=True, place_map=chosen).status_code == 200
    assert put(admin, public_map=True, place_map=chosen).status_code == 200  # unchanged
    assert put(admin, public_map=True, location="approximate", size=32).status_code == 200  # nothing held
    found = all_audit_rows(admin)[before:]
    assert found == [
        ("sharing.update", "places"), ("survey.map", f"{here} display=area size=32"),
        ("sharing.update", None),
        ("sharing.update", "location"),
    ]
    for action, detail in found:
        if action == "sharing.update":
            assert not any(word in (detail or "") for word in (here, "area", "exact", "off", "32", "size"))


def test_a_confirmed_hold_writes_a_row_for_each_place_it_changed(admin):
    map_on(admin, location="exact")
    first = place(admin, "area", 2)
    second = place(admin, "exact", 1, status="used")
    place(admin, "area", 8, status="used")  # already coarse enough: no row
    get(admin)
    before = len(map_audit_rows(admin))
    r = put(admin, public_map=True, location="approximate", size=4, confirm_places=True)
    assert r.status_code == 200, r.text
    order = [each.id for each in Places(admin.app.state.state).list() if each.id in (first, second)]
    wanted = {first: f"{first} display=area size=4", second: f"{second} display=off size=4"}
    assert map_audit_rows(admin)[before:] == [wanted[survey_id] for survey_id in order]


def test_a_place_map_beside_a_hold_is_audited_after_the_holds_rows(admin):
    """The rows follow the order the displays are stored: the hold's, then the `place_map`'s new one."""
    map_on(admin, location="exact")
    here = place(admin)
    there = place(admin, "area", 2, status="used")
    get(admin)
    before = len(map_audit_rows(admin))
    r = put(admin, public_map=True, location="approximate", size=4, confirm_places=True,
            place_map={"survey_id": here, "display": "area", "size": 8})
    assert r.status_code == 200, r.text
    assert map_audit_rows(admin)[before:] == [f"{there} display=area size=4", f"{here} display=area size=8"]


def test_displays_a_server_change_clears_get_no_row(admin):
    map_on(admin)
    here = place(admin, "area", 8)
    place(admin, "area", 32, status="used")
    get(admin)
    before = len(map_audit_rows(admin))
    r = put(admin, target="own", host=OTHER, public_map=True, notice_version=None,
            place_map={"survey_id": here, "display": "area", "size": 32})
    assert r.status_code == 200, r.text
    assert map_audit_rows(admin)[before:] == [f"{here} display=area size=32"]
    updated = [detail for action, detail in all_audit_rows(admin) if action == "sharing.update"][-1]
    assert {"target", "host", "places"} <= set(updated.split(","))


def test_the_state_carries_the_map_counts_for_everyone_and_the_place_for_admins(admin, viewer_login, login):
    map_on(admin)
    here = place(admin)
    viewer_login()
    state = get(admin)
    assert state["map_places"] == {"shown": 0, "left_out": 0, "stored": 0}
    assert state["map_place"] is None
    login(admin, *ADMIN)
    state = get(admin)
    assert state["map_place"] == {
        "survey_id": here, "display": "area", "size": 8, "source": "default", "has_location": True,
    }
    assert put(admin, public_map=True, place_map={"survey_id": here, "display": "area", "size": 8}).status_code == 200
    viewer_login()
    assert get(admin)["map_places"] == {"shown": 1, "left_out": 0, "stored": 1}
    login(admin, *ADMIN)


def test_the_state_has_no_map_place_with_no_place_in_use(admin):
    assert get(admin)["map_place"] is None
    assert get(admin)["map_places"] == {"shown": 0, "left_out": 0, "stored": 0}


def test_an_old_notice_version_is_refused(admin):
    set_token(admin)
    for version in ("2000-01", None):
        found = error(put(admin, notice_version=version), 422, "validation")
        assert found["message"] == "That isn't the current notice. Reload the page to read it."
        assert found["detail"] == {"field": "notice_version"}
    assert rows(admin) == []
    assert file_data(admin)["thingsboard"]["enabled"] is False


def test_a_current_grant_needs_no_notice_version_again(admin):
    """With the notice read and the upload on, a later save (the exact location) may leave the version out."""
    set_token(admin)
    assert put(admin).status_code == 200
    r = put(admin, location="exact", notice_version=None)
    assert r.status_code == 200, r.text
    assert rows(admin)[-1] == (MAINTAINER, "location", 1, notice(admin), admin_id(admin), None)
    assert levels(admin)[-1] == ("exact", None, 1)


def test_a_new_notice_is_recorded_again(admin):
    set_token(admin)
    assert put(admin, location="exact").status_code == 200
    old = notice(admin)
    admin.app.state.notice = dataclasses.replace(admin.app.state.notice, version="2099-01")
    state = get(admin)
    assert state["notice_current"] is False
    assert state["notice_version"] == "2099-01"
    r = put(admin, location="exact")
    assert r.status_code == 200, r.text
    assert r.json()["notice_current"] is True
    assert rows(admin)[-2:] == [
        (MAINTAINER, "share_data", 1, "2099-01", admin_id(admin), None),
        (MAINTAINER, "location", 1, "2099-01", admin_id(admin), None),
    ]
    assert levels(admin)[-1] == ("exact", None, 1)
    assert old != "2099-01"
    assert file_data(admin)["sharing"]["notice_version"] == "2099-01"


def stale_notice(admin) -> str:
    """Share data and the exact location granted under the current notice, then a new notice published; returns the
    version they were granted under."""
    set_token(admin)
    assert put(admin, location="exact").status_code == 200
    old = notice(admin)
    admin.app.state.notice = dataclasses.replace(admin.app.state.notice, version="2099-01")
    assert get(admin)["notice_current"] is False
    return old


def test_withdrawing_under_a_stale_notice_needs_no_version_and_keeps_the_other_grants(admin):
    """A new notice asks again without pausing sharing: a save that only withdraws a choice is taken without the
    version, records only the withdrawal, and leaves Share data under the notice it was given under."""
    old = stale_notice(admin)
    count = len(rows(admin))
    r = put(admin, location="approximate", notice_version=None)
    assert r.status_code == 200, r.text
    # A coarser level, taken without the version, is recorded under the notice the grant before it was read under
    assert rows(admin)[count:] == [(MAINTAINER, "location", 1, old, admin_id(admin), None)]
    assert levels(admin)[-1] == ("approximate", 8, 1)
    state = r.json()
    assert state["enabled"] is True
    assert state["location"]["location"] == "approximate"
    assert state["location"]["notice_version"] == old
    assert state["share_data"]["notice_version"] == old
    assert state["notice_current"] is False
    assert file_data(admin)["sharing"]["notice_version"] == old


def test_keeping_the_choices_under_a_stale_notice_records_nothing(admin):
    old = stale_notice(admin)
    count = len(rows(admin))
    r = put(admin, location="exact", notice_version=None)
    assert r.status_code == 200, r.text
    assert rows(admin)[count:] == []
    assert r.json()["share_data"]["notice_version"] == old
    assert r.json()["notice_current"] is False


def test_granting_more_under_a_stale_notice_needs_the_current_version(admin):
    stale_notice(admin)
    assert put(admin, location="approximate", notice_version=None).status_code == 200
    count = len(rows(admin))
    found = error(put(admin, location="exact", notice_version=None), 422, "validation")
    assert found["detail"] == {"field": "notice_version"}
    assert rows(admin)[count:] == []
    # With the current version the grants are recorded again under it, as before
    assert put(admin, location="exact").status_code == 200
    assert rows(admin)[-2:] == [
        (MAINTAINER, "share_data", 1, "2099-01", admin_id(admin), None),
        (MAINTAINER, "location", 1, "2099-01", admin_id(admin), None),
    ]


def test_changing_the_server_withdraws_the_level(admin):
    set_token(admin)
    assert put(admin, location="exact").status_code == 200
    r = put(admin, target="own", host=OTHER, notice_version=None)
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["target"] == "own"
    assert state["host"] == OTHER
    # The new server starts at the form's own start (the database's size), not at the old server's exact location
    assert (state["location"]["location"], state["location"]["size"]) == ("approximate", 8)
    assert state["share_data"] == {"granted": True, "at": state["share_data"]["at"], "notice_version": OWN_SERVER}
    assert state["notice_current"] is True
    found = rows(admin)
    me = admin_id(admin)
    assert (MAINTAINER, "share_data", 0, notice(admin), me, CHANGED_NOTE) in found
    assert (MAINTAINER, "location", 0, notice(admin), me, CHANGED_NOTE) in found
    assert found[-2:] == [
        (f"own:{OTHER}", "share_data", 1, OWN_SERVER, me, None),
        (f"own:{OTHER}", "location", 1, OWN_SERVER, me, None),
    ]
    assert Consents(admin.app.state.state).level(MAINTAINER) is None
    assert Consents(admin.app.state.state).level(f"own:{OTHER}") == ("approximate", 8)
    data = file_data(admin)
    assert data["thingsboard"]["host"] == OTHER
    assert data["sharing"] == {
        "target": "own", "host": OTHER, "location": "approximate", "rounded_rows": True, "approximate_location": None,
        "public_map": False, "public_places": {}, "notice_version": OWN_SERVER,
    }


def test_switching_back_to_a_server_never_revives_its_level(admin):
    set_token(admin)
    assert put(admin, location="approximate", size=1).status_code == 200
    assert put(admin, target="own", host=OTHER, notice_version=None).status_code == 200
    consents = Consents(admin.app.state.state)
    assert consents.level(MAINTAINER) is None
    count = len(levels(admin))
    # Back to the maintainer's, asking for what it had: a fresh choice, recorded, not the old row found in force
    r = put(admin, location="approximate", size=1)
    assert r.status_code == 200, r.text
    assert levels(admin)[count:] == [("approximate", 8, 0), ("approximate", 1, 1)]
    assert r.json()["location"]["size"] == 1
    # Back and forth with no say about the size: the maintainer's size 1 is not what it comes back to
    assert put(admin, target="own", host=OTHER, notice_version=None).status_code == 200
    assert get(admin)["location"]["size"] == 8
    r = put(admin)
    assert r.status_code == 200, r.text
    assert (r.json()["location"]["location"], r.json()["location"]["size"]) == ("approximate", 8)
    assert consents.level(MAINTAINER) == ("approximate", 8)


def test_turning_sharing_off_withdraws_the_level(admin):
    set_token(admin)
    assert put(admin, location="exact").status_code == 200
    assert get(admin)["location"]["location"] == "exact"
    assert put(admin, enabled=False, notice_version=None).status_code == 200
    state = get(admin)
    assert state["location"] == {
        "location": "approximate", "size": 8, "recorded": False, "at": None, "notice_version": None,
    }
    assert levels(admin) == [("exact", None, 1), ("exact", None, 0)]  # a withdrawal keeps the level it withdraws
    assert file_data(admin)["sharing"]["location"] == "approximate"


def test_turning_sharing_off_and_on_starts_at_the_databases_size(admin):
    """Review focus 4: the exact location never comes back by itself. After exact, off, on, the form's start is
    approximate at 8, and saving what the form shows records size 8."""
    set_token(admin)
    assert put(admin, location="exact").status_code == 200
    assert put(admin, enabled=False, notice_version=None).status_code == 200
    state = get(admin)
    assert (state["location"]["location"], state["location"]["size"], state["location"]["recorded"]) == (
        "approximate", 8, False
    )
    assert put(admin, location=state["location"]["location"], size=state["location"]["size"]).status_code == 200
    assert levels(admin)[-1] == ("approximate", 8, 1)
    assert get(admin)["location"]["location"] == "approximate"
    assert file_data(admin)["sharing"]["location"] == "approximate"


def test_a_unit_from_before_reads_its_old_exact_row(admin):
    """A granted `exact_location` row and no `location` row reads as exact; a save that keeps it writes a `location`
    row, and nothing writes an `exact_location` row any more."""
    set_token(admin)
    assert put(admin).status_code == 200
    con = admin.app.state.state.connect()
    try:
        con.execute("DELETE FROM sharing_consents WHERE consent = 'location'")
        con.commit()
    finally:
        con.close()
    Consents(admin.app.state.state).record(MAINTAINER, "exact_location", True, notice(admin), admin_id(admin))
    assert levels(admin) == []
    assert get(admin)["location"]["location"] == "exact"
    assert put(admin, location="exact", notice_version=None).status_code == 200
    assert levels(admin) == [("exact", None, 1)]
    assert len(old_exact_rows(admin)) == 1  # the old row stays as history
    assert get(admin)["location"]["location"] == "exact"
    # Leaving it for no location withdraws through a `location` row too
    assert put(admin, location="none", notice_version=None).status_code == 200
    assert levels(admin)[-1] == ("none", None, 1)


@pytest.mark.parametrize(("start", "end"), [
    ({"location": "approximate", "size": 8}, {"location": "approximate", "size": 2}),
    ({"location": "approximate", "size": 2}, {"location": "exact"}),
    ({"location": "none"}, {"location": "approximate", "size": 32}),
    ({"location": "none"}, {"location": "approximate", "size": 1}),
])
def test_a_more_exact_level_needs_the_notice_only_when_it_has_changed(admin, start, end):
    from tm_control.modules.sharing.consents import Level, exactness

    def level(choice):
        return Level(choice["location"], choice.get("size"))

    set_token(admin)
    assert put(admin, **start).status_code == 200
    more = exactness(level(end)) > exactness(level(start))
    # Under the current notice, no version is needed
    assert put(admin, notice_version=None, **end).status_code == 200
    assert levels(admin)[-1][:2] == (end["location"], end.get("size"))
    # Under an older notice, a finer level needs the version, and a coarser one or the same needs none
    assert put(admin, **start).status_code == 200
    admin.app.state.notice = dataclasses.replace(admin.app.state.notice, version="2099-01")
    r = put(admin, notice_version=None, **end)
    if more:
        assert error(r, 422, "validation")["detail"] == {"field": "notice_version"}
        assert put(admin, **end).status_code == 200
    else:
        assert r.status_code == 200, r.text


@pytest.mark.parametrize(("start", "end"), [
    ({"location": "approximate", "size": 2}, {"location": "approximate", "size": 32}),
    ({"location": "exact"}, {"location": "none"}),
    ({"location": "exact"}, {"location": "approximate", "size": 4}),
])
def test_a_coarser_level_needs_no_version_under_any_notice(admin, start, end):
    set_token(admin)
    assert put(admin, **start).status_code == 200
    admin.app.state.notice = dataclasses.replace(admin.app.state.notice, version="2099-01")
    assert put(admin, notice_version=None, **end).status_code == 200
    assert levels(admin)[-1][:2] == (end["location"], end.get("size"))


@pytest.mark.parametrize(("host", "target"), [
    ("https://x", None),
    ("host:8080", None),
    ("a b", None),
    ("x/y", None),
    ("", None),
    (None, None),
    (OTHER, "own"),
    ("  Other.Example.INVALID ", "own"),
    (MAINTAINER_HOST, "maintainer"),
])
def test_an_own_server_host_is_validated(admin, host, target):
    set_token(admin)
    r = put(admin, target="own", host=host, protocol="http", port=8080, notice_version=notice(admin))
    if target is None:
        found = error(r, 422, "validation")
        assert found["detail"] == {"field": "host"}
        assert rows(admin) == []
        return
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["target"] == target
    data = file_data(admin)["thingsboard"]
    if target == "own":
        assert state["host"] == OTHER
        assert (data["host"], data["protocol"], data["port"]) == (OTHER, "http", 8080)
    else:  # the maintainer's server: its host, https, and no port, whatever was sent
        assert state["host"] == MAINTAINER_HOST
        assert (state["protocol"], state["port"]) == ("https", None)
        assert (data["host"], data["protocol"]) == (MAINTAINER_HOST, "https")
        assert "port" not in data
        assert rows(admin)[-2][:4] == (MAINTAINER, "share_data", 1, notice(admin))


def test_a_host_message_says_the_port_has_its_own_field(admin):
    set_token(admin)
    found = error(put(admin, target="own", host="other.example.invalid:8080"), 422, "validation")
    assert found["message"] == (
        "Enter the server's name or address only: no https://, no port, and no path. The port has its own field."
    )
    assert found["detail"] == {"field": "host"}


@pytest.mark.parametrize("scheme", ["http://", "HTTP://"])
def test_a_host_written_with_http_reads_as_http_and_a_save_keeps_it(admin, scheme):
    """Node-RED keeps the host's own scheme and ignores `protocol`, so the page must show http and a save must not
    move the upload to https."""
    set_token(admin)
    assert put(admin, target="own", host=OTHER, protocol="http", port=8080).status_code == 200
    edit_file(admin, "    host: other.example.invalid\n", f"    host: {scheme}other.example.invalid\n")
    edit_file(admin, "    protocol: http\n", "    protocol: https\n")
    state = get(admin)
    assert (state["target"], state["host"], state["protocol"], state["port"]) == ("own", OTHER, "http", 8080)

    found = error(put(admin, target="own", host=state["host"], protocol=state["protocol"], port=8080,
                      location="exact"), 422, "validation")
    assert found["detail"] == {"field": "location"}

    r = put(admin, target="own", host=state["host"], protocol=state["protocol"], port=state["port"])
    assert r.status_code == 200, r.text
    data = file_data(admin)["thingsboard"]
    assert (data["host"], data["protocol"], data["port"]) == (OTHER, "http", 8080)
    assert get(admin)["protocol"] == "http"
    assert file_data(admin)["sharing"]["location"] == "approximate"


def edit_file(client, old, new):
    path = client.app.state.config_path
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def grants_since(client, count: int) -> list[tuple]:
    return [row for row in rows(client)[count:] if row[2] == 1]


def test_a_hand_edit_before_the_save_needs_the_notice_again(admin):
    """The upload turned off by hand after the page was read: a save that leaves the notice version out is judged
    against the withdrawal the follow step records, not the grant the page saw."""
    set_token(admin)
    assert put(admin).status_code == 200
    assert get(admin)["notice_current"] is True
    edit_file(admin, "thingsboard:\n    enabled: true\n", "thingsboard:\n    enabled: false\n")
    count = len(rows(admin))
    found = error(put(admin, notice_version=None), 422, "validation")
    assert found["detail"] == {"field": "notice_version"}
    assert rows(admin)[count:] == [  # the level, which the first save recorded, goes with it
        (MAINTAINER, "share_data", 0, notice(admin), None, OFF_NOTE),
        (MAINTAINER, "location", 0, notice(admin), None, OFF_NOTE),
    ]
    assert file_data(admin)["thingsboard"]["enabled"] is False


def test_a_hand_switch_to_another_server_needs_the_notice_again(admin):
    """thingsboard.host edited by hand to another server: the maintainer's grant is withdrawn before the save is
    judged, so a save for the maintainer's server that leaves the notice version out doesn't revive it."""
    set_token(admin)
    assert put(admin, location="exact").status_code == 200
    edit_file(admin, f"    host: {MAINTAINER_HOST}\n    protocol: https\n", f"    host: {OTHER}\n    protocol: https\n")
    count = len(rows(admin))
    error(put(admin, notice_version=None), 422, "validation")
    found = rows(admin)[count:]
    assert (MAINTAINER, "share_data", 0, notice(admin), None, "the server changed in config.yml") in found
    assert (MAINTAINER, "location", 0, notice(admin), None, "the server changed in config.yml") in found
    # The follow step records the upload it found on for the other server (no user); nothing is granted for the
    # maintainer's, and nothing in the admin's name.
    assert all(row[0] != MAINTAINER and row[4] is None for row in grants_since(admin, count))
    assert not Consents(admin.app.state.state).granted(MAINTAINER, "share_data")
    assert file_data(admin)["thingsboard"]["host"] == OTHER


def test_a_grant_whose_record_failed_is_written_back(admin, monkeypatch):
    set_token(admin)
    assert put(admin).status_code == 200
    count = len(rows(admin))

    def fails(*args, **kwargs):
        raise RuntimeError("the database is locked")

    monkeypatch.setattr(Consents, "record", fails)
    client = TestClient(admin.app, base_url=BASE, raise_server_exceptions=False, cookies=dict(admin.cookies))
    r = client.put("/api/v1/sharing", json=body(admin, location="exact"), headers=ORIGIN)
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal"
    assert rows(admin)[count:] == []
    assert file_data(admin)["sharing"]["location"] == "approximate"  # written back by the follow step
    assert file_data(admin)["thingsboard"]["enabled"] is True  # Share data is still recorded


def test_a_withdrawal_keeps_the_version_of_its_grant(admin):
    set_token(admin)
    assert put(admin, location="exact").status_code == 200
    old = notice(admin)
    admin.app.state.notice = dataclasses.replace(admin.app.state.notice, version="2099-01")
    assert put(admin, enabled=False, notice_version=None).status_code == 200
    assert rows(admin)[-2:] == [
        (MAINTAINER, "share_data", 0, old, admin_id(admin), None),
        (MAINTAINER, "location", 0, old, admin_id(admin), None),
    ]


def test_a_changed_file_records_no_consent(admin, monkeypatch):
    sharing_router = importlib.import_module("tm_control.modules.sharing.router")
    set_token(admin)
    edit_file(admin, "thingsboard:\n    enabled: false\n", "thingsboard:\n    enabled: true\n")
    assert get(admin)["review_needed"] is True  # an upload found on
    count = len(rows(admin))
    real_load = sharing_router.load_config

    def load_then_edit(app_state):
        config = real_load(app_state)
        path = app_state.config_path
        path.write_text(path.read_text() + "# edited by hand\n")  # another edit lands after the load
        return config

    monkeypatch.setattr(sharing_router, "load_config", load_then_edit)
    error(put(admin, location="exact"), 409, "config_changed")
    assert rows(admin)[count:] == []
    assert Consents(admin.app.state.state).review_needed() is True
    assert audit_rows(admin) == []
    assert file_data(admin)["sharing"]["location"] == "approximate"


def test_a_save_leaves_nothing_for_the_follow_step_to_rewrite(admin):
    set_token(admin)
    app_state = admin.app.state
    for changes in ({}, {"location": "exact"}, {"enabled": False, "notice_version": None}):
        assert put(admin, **changes).status_code == 200
        before_rows, before_backups = rows(admin), backups(admin)
        with app_state.reconcile_lock:
            assert follow.run(app_state) is False
        assert rows(admin) == before_rows
        assert backups(admin) == before_backups


def assert_a_save_without_the_version_leaves_nothing_to_rewrite(admin, **changes):
    assert put(admin, notice_version=None, **changes).status_code == 200
    before_rows, before_backups = rows(admin), backups(admin)
    before_file = admin.app.state.config_path.read_text()
    with admin.app.state.reconcile_lock:
        assert follow.run(admin.app.state) is False
    assert rows(admin) == before_rows
    assert backups(admin) == before_backups
    assert admin.app.state.config_path.read_text() == before_file


def test_a_save_without_the_version_under_an_older_notice_leaves_nothing_to_rewrite(admin):
    set_token(admin)
    assert put(admin, location="exact").status_code == 200
    admin.app.state.notice = dataclasses.replace(admin.app.state.notice, version="2099-01")  # the notice changed
    assert_a_save_without_the_version_leaves_nothing_to_rewrite(admin, location="exact")


def test_a_save_without_the_version_for_an_upload_found_on_leaves_nothing_to_rewrite(admin):
    set_token(admin)
    edit_file(admin, "thingsboard:\n    enabled: false\n", "thingsboard:\n    enabled: true\n")
    assert get(admin)["share_data"]["notice_version"] == "pre-consent"
    assert_a_save_without_the_version_leaves_nothing_to_rewrite(admin)


def test_reviewed_clears_the_flag(admin):
    consents = Consents(admin.app.state.state)
    edit_file(admin, "thingsboard:\n    enabled: false\n", "thingsboard:\n    enabled: true\n")
    assert get(admin)["review_needed"] is True  # an upload found on
    r = admin.post("/api/v1/sharing/reviewed", headers=JSON_HEADERS)
    assert r.status_code == 204
    assert get(admin)["review_needed"] is False
    assert audit_rows(admin) == [("sharing.reviewed", None)]
    consents.set_review_needed(True)
    set_token(admin)
    assert put(admin).status_code == 200  # a save is a review too
    assert consents.review_needed() is False


def test_an_upload_found_on_is_recorded_for_review_when_the_page_opens(admin):
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace("    enabled: false\n    host:", "    enabled: true\n    host:", 1))
    state = get(admin)
    assert state["enabled"] is True
    assert state["review_needed"] is True
    assert state["share_data"]["granted"] is True
    assert state["share_data"]["notice_version"] == "pre-consent"
    assert state["notice_current"] is False


# The server's answer


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


NOW = datetime(2026, 11, 13, 12, 0, tzinfo=timezone.utc)


def upload(enabled=True, ok=None, failed=None, failure=None) -> dict:
    return {"upload": {
        "enabled": enabled,
        "last_ok_at": None if ok is None else iso(NOW - ok),
        "last_failure_at": None if failed is None else iso(NOW - failed),
        "last_failure": failure,
    }}


MINUTE = timedelta(minutes=1)


@pytest.mark.parametrize(("report", "state", "at"), [
    (None, "unknown", None),
    ({"status": "ok"}, "unknown", None),
    (upload(enabled=False), "off", None),
    (upload(), "waiting", None),
    (upload(ok=5 * MINUTE, failed=MINUTE, failure="refused"), "refused", MINUTE),
    (upload(failed=MINUTE, failure="unreachable"), "unreachable", MINUTE),
    (upload(ok=3 * MINUTE, failed=4 * MINUTE, failure="rejected"), "ok", 3 * MINUTE),
    (upload(ok=MINUTE, failed=2 * MINUTE, failure="server_error"), "ok", MINUTE),
    (upload(ok=MINUTE), "ok", MINUTE),
    (upload(ok=19 * MINUTE), "ok", 19 * MINUTE),  # one late mark costs two watch log uploads
    (upload(ok=21 * MINUTE), "stale", 21 * MINUTE),
    (upload(ok=MINUTE, failed=0 * MINUTE, failure="server_error"), "server_error", 0 * MINUTE),
])
def test_server_status(report, state, at):
    from tm_control.modules.sharing.server import STALE_AFTER, server_status

    assert STALE_AFTER == 1200
    found = server_status(report, NOW.timestamp())
    assert found.state == state
    if at is None:
        assert found.at is None
    else:
        assert datetime.fromisoformat(found.at) == NOW - at


def test_server_status_takes_a_time_that_does_not_parse_as_missing():
    from tm_control.modules.sharing.server import server_status

    report = {"upload": {"enabled": True, "last_ok_at": "yesterday", "last_failure_at": None, "last_failure": None}}
    assert server_status(report, NOW.timestamp()).state == "waiting"
    report["upload"]["last_ok_at"] = "2026-11-13T11:59:00Z"
    assert server_status(report, NOW.timestamp()).state == "ok"


def test_get_sharing_reports_the_server_and_survives_node_red_being_down(admin, monkeypatch):
    set_token(admin)
    assert put(admin).status_code == 200
    server = get(admin)["server"]
    assert server["state"] == "ok"  # the fake's accepted upload a minute ago
    assert server["at"] is not None

    def unreachable():
        raise NodeRedError("unreachable")

    monkeypatch.setattr(admin.app.state.nodered, "report", unreachable)
    assert get(admin)["server"] == {"state": "unknown", "at": None}


# What is recorded and logged


def test_the_audit_row_names_fields_only(admin):
    set_token(admin)
    assert put(admin).status_code == 200
    assert put(admin, location="exact").status_code == 200
    assert put(admin, target="own", host=OTHER, notice_version=None).status_code == 200
    found = audit_rows(admin)
    assert found == [
        # the fixture's upload was http; the first save also records the default level as a `location` row
        ("sharing.update", "protocol,enabled,location"),
        ("sharing.update", "location"),
        ("sharing.update", "target,host,location"),
    ]
    for _, detail in found:
        assert OTHER not in detail and MAINTAINER_HOST not in detail and notice(admin) not in detail


def test_the_audit_row_names_location_when_a_row_is_recorded_though_the_level_is_the_same(admin):
    """The first save of the default with no level in force, a kept legacy exact row written as the first `location`
    row, and sharing turned off while the level in force is the default: each records or withdraws a `location` row,
    so each names `location`, though the level the server receives didn't change."""
    set_token(admin)
    assert put(admin).status_code == 200  # no level in force, the default saved
    assert audit_rows(admin)[-1] == ("sharing.update", "protocol,enabled,location")
    assert levels(admin) == [("approximate", 8, 1)]

    assert put(admin, enabled=False, notice_version=None).status_code == 200  # the default level withdrawn
    assert levels(admin)[-1] == ("approximate", 8, 0)
    assert audit_rows(admin)[-1] == ("sharing.update", "enabled,location")

    # A legacy exact row, kept by a save: written as the first `location` row, the level exact before and after
    con = admin.app.state.state.connect()
    try:
        con.execute("DELETE FROM sharing_consents WHERE consent = 'location'")
        con.commit()
    finally:
        con.close()
    assert put(admin).status_code == 200
    con = admin.app.state.state.connect()
    try:
        con.execute("DELETE FROM sharing_consents WHERE consent = 'location'")
        con.commit()
    finally:
        con.close()
    Consents(admin.app.state.state).record(MAINTAINER, "exact_location", True, notice(admin), admin_id(admin))
    assert get(admin)["location"]["location"] == "exact"
    before = len(audit_rows(admin))
    assert put(admin, location="exact", notice_version=None).status_code == 200
    assert audit_rows(admin)[before:] == [("sharing.update", "location")]
    assert levels(admin) == [("exact", None, 1)]
    # Saved again unchanged: no row is recorded, so nothing is named
    assert put(admin, location="exact", notice_version=None).status_code == 200
    assert audit_rows(admin)[-1] == ("sharing.update", None)


def test_the_audit_row_names_location_and_never_a_level(admin):
    set_token(admin)
    assert put(admin).status_code == 200
    for choice in ({"location": "approximate", "size": 1}, {"location": "approximate", "size": 4},
                   {"location": "exact"}, {"location": "none"}):
        assert put(admin, notice_version=None, **choice).status_code == 200
    found = [detail for action, detail in audit_rows(admin) if action == "sharing.update"]
    assert found == ["protocol,enabled,location", "location", "location", "location", "location"]
    for detail in found:
        assert not any(word in detail for word in ("exact", "approximate", "none", "size", "1", "4"))
    # A save of a size alone changes what the server receives, and is named the same
    assert put(admin, location="approximate", size=8).status_code == 200
    assert audit_rows(admin)[-1] == ("sharing.update", "location")


def test_no_host_or_token_in_any_log_line(admin, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    put(admin)  # no token yet
    set_token(admin)
    put(admin, target="own", host="https://" + OTHER)
    put(admin, target="own", host=OTHER, protocol="http", location="exact")
    put(admin, location="exact")
    put(admin, target="own", host=OTHER, notice_version=None)
    get(admin)

    def unreachable():
        raise NodeRedError("unreachable")

    monkeypatch.setattr(admin.app.state.nodered, "report", unreachable)
    get(admin)
    put(admin, enabled=False, notice_version=None)
    assert caplog.records
    for record in caplog.records:
        message = record.getMessage()
        for secret in (OTHER, MAINTAINER_HOST, TOKEN):
            assert secret not in message, message


# Sharing by file


def by_file(client, **changes):
    """A by-file save (the map live first): Share data on, the notice read, the map off, changed by `changes`."""
    map_live(client)
    return put(client, target="file", **changes)


def granted(client, target: str) -> list[str]:
    """The consents granted for `target` now."""
    return [name for name, row in Consents(client.app.state.state).latest(target).items() if row.granted]


def test_by_file_is_refused_while_the_map_is_not_live(admin):
    before = admin.app.state.config_path.read_text()
    found = error(put(admin, target="file"), 409, "map_not_live")  # no token set either: the map is what counts
    assert found["message"] == "Sharing by file isn't offered until the public map is live."
    assert rows(admin) == []
    assert admin.app.state.config_path.read_text() == before


def test_by_file_needs_no_token_and_turns_the_upload_off(admin):
    assert not admin.app.state.secrets.is_set(THINGSBOARD_ACCESS_TOKEN)
    r = by_file(admin)
    assert r.status_code == 200, r.text
    data = file_data(admin)["thingsboard"]
    assert data["enabled"] is False
    assert (data["host"], data["protocol"]) == (MAINTAINER_HOST, "https")  # the fixture's upload was http
    assert "port" not in data


def test_by_file_records_its_own_rows_and_no_location(admin):
    r = by_file(admin, public_map=True)
    assert r.status_code == 200, r.text
    me = admin_id(admin)
    assert rows(admin) == [
        (FILE, "share_data", 1, notice(admin), me, None),
        (FILE, "public_map", 1, notice(admin), me, None),
    ]
    assert levels(admin) == []  # no `location` row for any target
    assert old_exact_rows(admin) == []


def test_by_file_needs_the_notice(admin):
    map_live(admin)
    for version in (None, "2000-01"):
        found = error(put(admin, target="file", notice_version=version), 422, "validation")
        assert found["message"] == "That isn't the current notice. Reload the page to read it."
        assert found["detail"] == {"field": "notice_version"}
    assert rows(admin) == []
    assert by_file(admin).status_code == 200

    admin.app.state.notice = dataclasses.replace(admin.app.state.notice, version="2099-01")
    assert get(admin)["notice_current"] is False
    count = len(rows(admin))
    found = error(by_file(admin, public_map=True, notice_version=None), 422, "validation")  # the map is more
    assert found["detail"] == {"field": "notice_version"}
    assert rows(admin)[count:] == []
    r = by_file(admin, notice_version=None)  # keeps everything as it is
    assert r.status_code == 200, r.text
    assert rows(admin)[count:] == []
    assert r.json()["notice_current"] is False

    r = by_file(admin, public_map=True)
    assert r.status_code == 200, r.text
    me = admin_id(admin)
    assert rows(admin)[count:] == [
        (FILE, "share_data", 1, "2099-01", me, None),
        (FILE, "public_map", 1, "2099-01", me, None),
    ]
    assert r.json()["notice_current"] is True


def test_by_file_leaves_the_file_as_not_sharing(admin):
    map_on(admin, location="exact")
    here = place(admin, "area", 8)
    get(admin)
    assert listed(admin) == {here}
    assert file_data(admin)["sharing"]["location"] == "exact"

    r = by_file(admin, public_map=True)
    assert r.status_code == 200, r.text
    config = NodeRedConfig(admin.app.state.config_path)
    assert config.sharing_block() == follow.wanted_block(
        MAINTAINER, MAINTAINER_HOST, None, None, config.deployment(), False
    )
    data = file_data(admin)
    assert data["thingsboard"]["enabled"] is False
    assert data["sharing"]["public_places"] == {}
    assert data["sharing"]["public_map"] is False
    assert data["sharing"]["approximate_location"] is None
    assert data["sharing"]["notice_version"] is None
    assert listed(admin) == set()

    text, before_rows, before_backups = admin.app.state.config_path.read_text(), rows(admin), backups(admin)
    assert get(admin)["target"] == "file"
    assert admin.app.state.config_path.read_text() == text
    assert rows(admin) == before_rows
    assert backups(admin) == before_backups


def test_by_file_withdraws_the_servers_choices(admin):
    map_on(admin, location="exact")
    assert by_file(admin).status_code == 200
    assert granted(admin, MAINTAINER) == []
    me = admin_id(admin)
    found = rows(admin)
    for name in ("share_data", "location", "public_map"):
        assert (MAINTAINER, name, 0, notice(admin), me, CHANGED_NOTE) in found
    assert granted(admin, FILE) == ["share_data"]

    # An own server's the same
    assert put(admin, target="own", host=OTHER, notice_version=None).status_code == 200
    assert by_file(admin).status_code == 200
    assert granted(admin, "own:" + OTHER) == []
    assert granted(admin, FILE) == ["share_data"]


@pytest.mark.parametrize("server", [
    {},
    {"enabled": False, "notice_version": None},
    {"target": "own", "host": OTHER, "notice_version": None},
])
def test_saving_a_server_withdraws_by_file(admin, server):
    assert by_file(admin, public_map=True).status_code == 200
    set_token(admin)
    r = put(admin, **server)
    assert r.status_code == 200, r.text
    assert granted(admin, FILE) == []
    me = admin_id(admin)
    assert rows(admin)[2:4] == [
        (FILE, "share_data", 0, notice(admin), me, CHANGED_NOTE),
        (FILE, "public_map", 0, notice(admin), me, CHANGED_NOTE),
    ]
    assert r.json()["target"] == ("own" if server.get("target") == "own" else "maintainer")


def test_switching_to_or_from_by_file_clears_the_places_choices(admin):
    map_on(admin)
    here = place(admin, "area", 8)
    get(admin)
    state = admin.app.state.state
    assert public_map.chosen_for(state) == MAINTAINER

    r = by_file(admin)  # the map off by file: the server's choices go, and none is stored
    assert r.status_code == 200, r.text
    assert displays(admin) == {here: None}
    assert public_map.chosen_for(state) is None
    r = by_file(admin, public_map=True, place_map={"survey_id": here, "display": "exact", "size": 8})
    assert r.status_code == 200, r.text
    assert displays(admin) == {here: ("exact", 8)}
    assert public_map.chosen_for(state) == FILE

    # The reverse: the street block chosen by file doesn't follow to the server
    r = put(admin, public_map=True)
    assert r.status_code == 200, r.text  # no confirmation: the server's choices start again
    assert displays(admin) == {here: None}
    assert public_map.chosen_for(state) is None
    assert listed(admin) == set()
    r = put(admin, public_map=True, place_map={"survey_id": here, "display": "area", "size": 8})
    assert r.status_code == 200, r.text
    assert public_map.chosen_for(state) == MAINTAINER


def test_the_state_says_file_while_by_file_is_in_force(admin):
    r = by_file(admin, public_map=True)
    assert r.status_code == 200, r.text
    for state in (r.json(), get(admin)):
        assert state["target"] == "file"
        assert state["enabled"] is False
        assert state["host"] == MAINTAINER_HOST
        assert state["share_data"]["granted"] is True
        assert state["share_data"]["notice_version"] == notice(admin)
        assert state["public_map"]["granted"] is True
        assert state["location"] == {
            "location": "approximate", "size": 8, "recorded": False, "at": None, "notice_version": None,
        }
        assert state["notice_current"] is True
        assert state["server"]["state"] == "off"
        assert state["public_map_live"] is True


def test_by_file_with_share_data_off_is_not_sharing(admin):
    assert by_file(admin, public_map=True).status_code == 200
    found = error(by_file(admin, enabled=False, public_map=True, notice_version=None), 422, "validation")
    assert found["message"] == "Turn on Share data first."
    assert found["detail"] == {"field": "public_map"}

    r = by_file(admin, enabled=False, notice_version=None)
    assert r.status_code == 200, r.text
    assert granted(admin, FILE) == []
    me = admin_id(admin)
    assert rows(admin)[-2:] == [
        (FILE, "share_data", 0, notice(admin), me, None),
        (FILE, "public_map", 0, notice(admin), me, None),
    ]
    state = r.json()
    assert state["target"] == "maintainer"
    assert state["enabled"] is False
    assert state["share_data"]["granted"] is False
    assert state["public_map"]["granted"] is False
    assert file_data(admin)["thingsboard"]["host"] == MAINTAINER_HOST


def test_turning_by_file_off_withdraws_its_rows_together(admin):
    """Should the second row's write fail, the first is undone with it, so no lone map grant is left for the follow
    step to end with the note that the upload was turned on, which it wasn't."""
    assert by_file(admin, public_map=True).status_code == 200

    def run(sql: str) -> None:
        con = admin.app.state.state.connect()
        try:
            con.execute(sql)
            con.commit()
        finally:
            con.close()

    run(  # the map's withdrawal fails, inside whatever transaction writes it
        "CREATE TRIGGER fail_the_map BEFORE INSERT ON sharing_consents "
        "WHEN NEW.target = 'file' AND NEW.consent = 'public_map' AND NEW.granted = 0 "
        "BEGIN SELECT RAISE(ABORT, 'the database is locked'); END"
    )
    client = TestClient(admin.app, base_url=BASE, raise_server_exceptions=False, cookies=dict(admin.cookies))
    r = client.put("/api/v1/sharing", json=body(admin, target="file", enabled=False, notice_version=None),
                   headers=ORIGIN)
    assert r.status_code == 500
    run("DROP TRIGGER fail_the_map")
    assert granted(admin, FILE) == ["share_data", "public_map"]  # neither row was written
    assert get(admin)["target"] == "file"
    assert granted(admin, FILE) == ["share_data", "public_map"]
    assert [row for row in rows(admin) if row[5] == follow.UPLOAD_ON_NOTE] == []


def test_turning_by_file_off_clears_the_places_choices_in_the_save(admin):
    here = place(admin)
    used = place(admin, status="used")
    r = by_file(admin, public_map=True, place_map={"survey_id": here, "display": "exact", "size": 8})
    assert r.status_code == 200, r.text
    state = admin.app.state.state
    public_map.store(state, FILE, {used: MapDisplay("exact", 8)})  # chosen while the device was there
    assert displays(admin) == {here: ("exact", 8), used: ("exact", 8)}
    count = len(audit_rows(admin))

    r = by_file(admin, enabled=False, notice_version=None)
    assert r.status_code == 200, r.text
    # The save's own answer, not only the next read: Traffic Monitor's server is in force, with no choice made
    assert r.json()["map_place"]["source"] == "default"
    assert displays(admin) == {here: None, used: None}
    assert public_map.chosen_for(state) is None
    updated = [detail for action, detail in audit_rows(admin)[count:] if action == "sharing.update"]
    assert len(updated) == 1
    assert "places" in updated[0].split(",")


def test_choosing_by_file_with_share_data_off_from_a_server_clears_the_places_choices(admin):
    """The save leaves Traffic Monitor's server in force, not sharing, and is still a change of server: the choices
    made for it go, as the form's "Change the server?" says."""
    map_on(admin)
    here = place(admin, "area", 8)
    used = place(admin, "area", 32, status="used")
    count = len(audit_rows(admin))

    r = put(admin, target="file", enabled=False, notice_version=None)
    assert r.status_code == 200, r.text
    state = r.json()
    assert (state["target"], state["enabled"]) == ("maintainer", False)
    assert state["map_place"]["source"] == "default"
    assert displays(admin) == {here: None, used: None}
    assert public_map.chosen_for(admin.app.state.state) is None
    updated = [detail for action, detail in audit_rows(admin)[count:] if action == "sharing.update"]
    assert len(updated) == 1
    assert "places" in updated[0].split(",")


def test_turning_share_data_off_for_a_server_keeps_the_places_choices(admin):
    map_on(admin)
    here = place(admin, "area", 8)
    used = place(admin, "area", 32, status="used")
    count = len(audit_rows(admin))

    r = put(admin, enabled=False, notice_version=None)
    assert r.status_code == 200, r.text
    assert r.json()["map_place"]["source"] == "own"
    assert displays(admin) == {here: ("area", 8), used: ("area", 32)}
    assert public_map.chosen_for(admin.app.state.state) == MAINTAINER
    updated = [detail for action, detail in audit_rows(admin)[count:] if action == "sharing.update"]
    assert len(updated) == 1
    assert "places" not in updated[0].split(",")


def test_by_file_can_be_turned_off_while_the_map_is_not_live(admin):
    assert by_file(admin, public_map=True).status_code == 200
    map_live(admin, False)
    state = get(admin)
    assert state["target"] == "file"
    assert state["share_data"]["granted"] is True
    assert state["public_map_live"] is False
    count = len(rows(admin))

    # Keeping by file with the map ticked: the map isn't live, as for a server
    found = error(put(admin, target="file", public_map=True, notice_version=None), 409, "map_not_live")
    assert found["message"] == "The public map isn't live yet."
    assert rows(admin)[count:] == []

    # Keeping it with the map unticked is taken: the map's grant goes, Share data stays
    r = put(admin, target="file", notice_version=None)
    assert r.status_code == 200, r.text
    assert granted(admin, FILE) == ["share_data"]
    assert rows(admin)[count:] == [(FILE, "public_map", 0, notice(admin), admin_id(admin), None)]
    state = r.json()
    assert state["target"] == "file"
    assert state["share_data"]["granted"] is True
    assert state["public_map"]["granted"] is False

    r = put(admin, target="file", enabled=False, notice_version=None)
    assert r.status_code == 200, r.text
    assert granted(admin, FILE) == []
    assert r.json()["target"] == "maintainer"

    # Granting it again is what is refused
    found = error(put(admin, target="file"), 409, "map_not_live")
    assert found["message"] == "Sharing by file isn't offered until the public map is live."


def test_the_places_stored_choices_are_counted_while_the_map_is_not_live(admin):
    """`map_places.stored` counts the places that hold a choice for the target in force, listed or not, so the form
    can ask before a by-file turn-off clears them on a device that is no longer live, where `shown` is 0."""
    here = place(admin)
    used = place(admin, status="used")
    r = by_file(admin, public_map=True, place_map={"survey_id": here, "display": "exact", "size": 8})
    assert r.status_code == 200, r.text
    public_map.store(admin.app.state.state, FILE, {used: MapDisplay("off", 8)})  # a choice, though not shown
    assert r.json()["map_places"] == {"shown": 1, "left_out": 0, "stored": 1}
    assert get(admin)["map_places"] == {"shown": 1, "left_out": 0, "stored": 2}

    map_live(admin, False)
    r = put(admin, target="file", notice_version=None)  # the map withdrawn, by file kept
    assert r.status_code == 200, r.text
    assert r.json()["public_map"]["granted"] is False
    assert r.json()["map_places"] == {"shown": 0, "left_out": 0, "stored": 2}
    assert get(admin)["map_places"] == {"shown": 0, "left_out": 0, "stored": 2}

    r = put(admin, target="file", enabled=False, notice_version=None)
    assert r.status_code == 200, r.text
    assert r.json()["map_places"] == {"shown": 0, "left_out": 0, "stored": 0}


def test_choices_stored_for_another_server_are_not_counted(admin):
    """`stored` counts the choices only for the target they were made for. _map_facts is called itself, because a
    request's follow step first clears every choice made for another target and would leave nothing to count."""
    map_on(admin)
    place(admin, "area", 8)
    app_state = admin.app.state
    assert public_map.chosen_for(app_state.state) == MAINTAINER
    level = Level("approximate", 8)

    def stored(target):
        return sharing_router._map_facts(app_state, target, level, True, False)[0].stored

    assert stored(MAINTAINER) == 1
    assert stored(target_key(OTHER, MAINTAINER_HOST)) == 0
    assert stored(None) == 0
    assert list(displays(admin).values()) == [("area", 8)]  # still stored: only the count differs


def test_turning_by_file_off_under_an_own_server_leaves_traffic_monitors_server_not_sharing(admin):
    set_token(admin)
    assert put(admin, target="own", host=OTHER, notice_version=None).status_code == 200
    own = "own:" + OTHER
    assert "share_data" in granted(admin, own)

    r = put(admin, target="file", enabled=False, notice_version=None)
    assert r.status_code == 200, r.text
    assert granted(admin, own) == []
    assert granted(admin, FILE) == []
    data = file_data(admin)["thingsboard"]
    assert (data["enabled"], data["host"], data["protocol"], "port" in data) == (False, MAINTAINER_HOST, "https", False)
    state = r.json()
    assert (state["target"], state["enabled"], state["share_data"]["granted"]) == ("maintainer", False, False)
    assert get(admin)["target"] == "maintainer"


def test_the_map_by_file_takes_the_street_block(admin):
    here = place(admin)
    r = by_file(admin, public_map=True, place_map={"survey_id": here, "display": "exact", "size": 1})
    assert r.status_code == 200, r.text
    assert displays(admin) == {here: ("exact", 1)}
    assert public_map.chosen_for(admin.app.state.state) == FILE
    state = r.json()
    assert state["map_place"]["display"] == "exact"
    assert state["map_places"] == {"shown": 1, "left_out": 0, "stored": 1}
    assert listed(admin) == set()  # nothing is sent: a copy carries the list
    assert get(admin)["map_place"]["display"] == "exact"


def test_a_by_file_save_asks_before_other_places_change(admin):
    here = place(admin)
    assert by_file(admin, public_map=True, place_map={"survey_id": here, "display": "exact", "size": 4}
                   ).status_code == 200
    assert by_file(admin).status_code == 200  # the map off by file: the display stays
    assert displays(admin) == {here: ("exact", 4)}
    count, before = len(rows(admin)), admin.app.state.config_path.read_text()
    found = error(by_file(admin, public_map=True), 409, "places_change")
    assert found["detail"] == {"shown": 1, "resized": 0, "turned_off": 0}
    assert rows(admin)[count:] == []
    assert admin.app.state.config_path.read_text() == before

    r = by_file(admin, public_map=True, confirm_places=True)
    assert r.status_code == 200, r.text
    assert r.json()["public_map"]["granted"] is True
    assert r.json()["map_places"] == {"shown": 1, "left_out": 0, "stored": 1}
    assert displays(admin) == {here: ("exact", 4)}
    assert listed(admin) == set()


def test_a_viewer_sees_by_file_and_no_host_of_an_own_server(admin, viewer_login, login):
    assert by_file(admin).status_code == 200
    viewer_login()
    state = get(admin)
    assert (state["target"], state["host"]) == ("file", MAINTAINER_HOST)  # the maintainer's host is no secret

    login(admin, *ADMIN)
    edit_file(admin, f"    host: {MAINTAINER_HOST}\n", f"    host: {OTHER}\n")  # the upload stays off
    viewer_login()
    r = admin.get("/api/v1/sharing")
    assert r.status_code == 200, r.text
    assert (r.json()["target"], r.json()["host"]) == ("file", None)
    assert OTHER not in r.text
    login(admin, *ADMIN)
    state = get(admin)
    assert (state["target"], state["host"]) == ("file", OTHER)


def test_the_audit_row_names_the_change_to_by_file(admin):
    set_token(admin)
    assert put(admin).status_code == 200
    assert by_file(admin).status_code == 200  # the upload was on: sharing goes on, by file
    assert by_file(admin, public_map=True).status_code == 200
    assert put(admin, target="own", host=OTHER, notice_version=None).status_code == 200
    assert by_file(admin).status_code == 200
    assert by_file(admin, enabled=False, notice_version=None).status_code == 200
    found = [detail for action, detail in audit_rows(admin) if action == "sharing.update"]
    assert found == [
        "protocol,enabled,location",
        "target,location",  # each copy chooses its own location now
        "public_map",
        "target,host,location,public_map",
        "target,host,location",
        "target,enabled,location",  # by file off: Traffic Monitor's server, not sharing
    ]
    for detail in found:
        for secret in (OTHER, MAINTAINER_HOST, notice(admin), "own:"):
            assert secret not in detail


def test_by_file_ignores_a_host_and_a_location_in_the_body(admin):
    r = by_file(admin, host="host:8080", protocol="http", port=8080, location="exact", size=1)
    assert r.status_code == 200, r.text
    data = file_data(admin)["thingsboard"]
    assert (data["host"], data["protocol"], "port" in data) == (MAINTAINER_HOST, "https", False)
    assert levels(admin) == []
    assert file_data(admin)["sharing"]["location"] == "approximate"
    # Turning it off is the same: the exact location without Share data, and over http, isn't judged
    r = by_file(admin, enabled=False, host=OTHER, protocol="http", location="exact", notice_version=None)
    assert r.status_code == 200, r.text
    assert levels(admin) == []
    assert file_data(admin)["thingsboard"]["host"] == MAINTAINER_HOST
