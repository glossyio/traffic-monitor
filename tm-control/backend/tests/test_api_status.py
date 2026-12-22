import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from tm_control.adapters.command import CommandResult
from tm_control.core.auth import Users, _writing
from tm_control.core.checks import Check, CheckGroup, Group
from tm_control.modules import MODULES
from tm_control.modules.location import reconcile
from tm_control.modules.location import setup_marks
from tm_control.modules.location.places import Places
from tm_control.modules.status.steps import STEPS, page_for

FIXTURES = Path(__file__).resolve().parent / "fixtures"
ORIGIN = {"Origin": "http://tm-test.local"}
ADMIN = ("admin", "correct horse 1")
VIEWER = ("viewer", "viewer pass 1")


def fake_groups():
    """The fake fixture's groups as the API serializes them (unset fields as null)."""
    groups = json.loads((FIXTURES / "status_fake.json").read_text())["groups"]
    result = [Group.model_validate(group).model_dump() for group in groups]
    for group in result:
        for check in group["checks"]:
            page = page_for(check["id"])
            check["page"] = page.model_dump() if page else None
    return result


def audit_actions(settings):
    con = sqlite3.connect(settings.state_dir / "state.sqlite")
    try:
        return [row[0] for row in con.execute("SELECT action FROM audit ORDER BY id")]
    finally:
        con.close()


def test_status_module_comes_right_after_jobs_secrets_detection_location_radars_sharing_cameras_and_pictures():
    ids = [m.id for m in MODULES]
    assert ids[ids.index("jobs") + 1:ids.index("jobs") + 9] == [
        "secrets", "detection", "location", "radars", "sharing", "cameras", "pictures", "status",
    ]


def test_status_needs_a_session(claimed_client):
    r = claimed_client.get("/api/v1/status")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"


def test_status_report_for_a_viewer_and_an_admin(claimed_client, login):
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    for account in (VIEWER, ADMIN):
        login(claimed_client, *account)
        r = claimed_client.get("/api/v1/status")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["groups"] == fake_groups()
        assert [g["id"] for g in body["groups"]] == ["services", "apps", "config", "hardware", "network", "device", "time", "update"]
        assert datetime.fromisoformat(body["generated_at"]).utcoffset() is not None
        assert list(body["summary"]) == ["ok", "todo", "warn", "error", "unknown"]
        assert sum(body["summary"].values()) == sum(len(g["checks"]) for g in body["groups"])


def test_the_report_lists_the_steps_and_gives_every_check_a_page_key(claimed_client, login):
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    for account in (VIEWER, ADMIN):
        login(claimed_client, *account)
        body = claimed_client.get("/api/v1/status").json()
        assert body["steps"] == [step.model_dump() for step in STEPS]
        checks = [c for g in body["groups"] for c in g["checks"]]
        assert checks and all("page" in c for c in checks)
        by_id = {c["id"]: c for c in checks}
        assert by_id["config.cameras"]["page"] == {"text": "Cameras", "href": "/cameras", "external": False}
        assert by_id["services.frigate.service"]["page"] is None


def test_the_fake_report_shows_every_status_and_fix_kind(claimed_client, login):
    login(claimed_client, *ADMIN)
    checks = [c for g in claimed_client.get("/api/v1/status").json()["groups"] for c in g["checks"]]
    assert {c["status"] for c in checks} == {"ok", "todo", "warn", "error", "unknown"}
    fixes = [c["fix"] for c in checks if c["fix"]]
    assert {f["kind"] for f in fixes} == {"restart", "rescan", "link", "hint"}
    assert all(f["unit"] for f in fixes if f["kind"] == "restart")
    assert {f["href"] for f in fixes if f["kind"] == "link"} == {"/device", "/time", "/cameras", "/location"}


def test_the_fake_report_has_the_real_groups_and_fixes():
    from tm_control.modules.apps.checks import DIAGNOSTICS
    from tm_control.modules.apps.contracts import CAMERAS_LINK, LOCATION_LINK
    from tm_control.modules.hardware.checks import RESCAN
    from tm_control.modules.time.checks import SET_IT

    groups = fake_groups()
    assert [(g["id"], g["title"]) for g in groups] == [(g.id, g.title) for m in MODULES for g in m.check_groups]
    fixes = [c["fix"] for g in groups for c in g["checks"] if c["fix"] and c["fix"]["kind"] in ("rescan", "link")]
    real = (CAMERAS_LINK, DIAGNOSTICS, LOCATION_LINK, RESCAN, SET_IT)
    assert {tuple(f.items()) for f in fixes} == {tuple(f.model_dump().items()) for f in real}
    for group in groups:
        assert all(c["id"].startswith(f"{group['id']}.") for c in group["checks"])


STEP_CHECKS = [step.check for step in STEPS if not step.optional]

# "The words" for the six required steps, as a unit nobody has set up reads them and as a finished one does.
NEW_WORDS = {
    "time.plausible": "No time source is reachable, so the clock runs on its own. Set the date and time, or join Wi-Fi.",
    "config.deployment": "This place has no latitude and longitude, and no time zone. Add the place where the unit is, "
                         "with its time zone, and deploy there.",
    "config.mounting": "No angle into the road is set for TM_RADAR_SERIAL_PORT_00, so speeds aren't corrected for it.",
    "config.detection": "Detection is off for picam_h265, so nothing is counted yet.",
    "config.zones": "The zones of picam_h265 are as they were when this place was set up. Adjust them in Frigate to fit "
                    "the street, or say on the Cameras page that they fit.",
    "apps.first_count": "Waiting for detection.",
}
DONE_WORDS = {
    "time.plausible": "Synchronized. Time zone America/Los_Angeles.",
    "config.deployment": "Place 1a2b3c4d-si is in use.",
    "config.mounting": "Each sensor has its heading, and each radar its angle into the road.",
    "config.detection": "Detection is on for picam_h265.",
    "config.zones": "Each enabled camera has zone_capture, zone_near, zone_far, and zone_radar, turned on. They were "
                    "adjusted or confirmed for this place.",
    "apps.first_count": "picam_h265 has counted at this place.",
}


def step_rows(client):
    checks = {c["id"]: c for g in client.get("/api/v1/status").json()["groups"] for c in g["checks"]}
    return {id: checks[id] for id in STEP_CHECKS}


def test_the_new_unit_has_six_steps_to_do_in_the_words_of_the_checks(settings, monkeypatch, login):
    from tm_control.app import create_app
    from fastapi.testclient import TestClient
    from tm_control.modules.apps.contracts import CAMERAS_LINK, LOCATION_LINK, MOUNTING_LINK
    from tm_control.modules.time.checks import SET_IT
    from tm_control.modules.setup.eula import load_eula
    from tm_control.core.auth import Device

    monkeypatch.setenv("TM_CONTROL_FAKE_STEPS", "new")
    client = TestClient(create_app(settings), base_url="http://tm-test.local")
    Device(client.app.state.state).claim(*ADMIN, load_eula(settings.eula_path).version)
    login(client, *ADMIN)
    body = client.get("/api/v1/status").json()
    assert body["summary"]["todo"] == 6
    rows = step_rows(client)
    assert {id: (row["status"], row["detail"]) for id, row in rows.items()} == {
        id: ("todo", words) for id, words in NEW_WORDS.items()
    }
    links = {"time.plausible": SET_IT, "config.deployment": LOCATION_LINK, "config.mounting": MOUNTING_LINK,
             "config.detection": CAMERAS_LINK, "config.zones": CAMERAS_LINK, "apps.first_count": None}
    for id, link in links.items():
        assert rows[id]["fix"] == (link.model_dump() if link else None), id


def test_the_finished_unit_has_its_six_steps_ok_in_the_words_of_the_checks(settings, monkeypatch, login):
    from tm_control.app import create_app
    from fastapi.testclient import TestClient
    from tm_control.modules.setup.eula import load_eula
    from tm_control.core.auth import Device

    monkeypatch.setenv("TM_CONTROL_FAKE_STEPS", "done")
    client = TestClient(create_app(settings), base_url="http://tm-test.local")
    Device(client.app.state.state).claim(*ADMIN, load_eula(settings.eula_path).version)
    login(client, *ADMIN)
    rows = step_rows(client)
    assert {id: (row["status"], row["detail"]) for id, row in rows.items()} == {
        id: ("ok", words) for id, words in DONE_WORDS.items()
    }
    assert all(row["fix"] is None for row in rows.values())
    # the rest of the report is the fixture's, so the report still shows faults
    assert client.get("/api/v1/status").json()["summary"]["error"] > 0


def test_the_presets_cover_the_six_required_steps_and_nothing_else():
    presets = json.loads((FIXTURES / "status_fake.json").read_text())["presets"]
    assert set(presets) == {"new", "done"}
    assert set(presets["new"]) == set(presets["done"]) == set(STEP_CHECKS)
    assert all(row["status"] == "todo" for row in presets["new"].values())
    assert all(row["status"] == "ok" and "fix" not in row for row in presets["done"].values())


def test_the_fake_steps_switch_refuses_any_other_value(settings, monkeypatch):
    from tm_control.app import create_app

    monkeypatch.setenv("TM_CONTROL_FAKE_STEPS", "")
    create_app(settings)
    monkeypatch.delenv("TM_CONTROL_FAKE_STEPS")
    create_app(settings)
    for value in ("old", "New", "1"):
        monkeypatch.setenv("TM_CONTROL_FAKE_STEPS", value)
        with pytest.raises(ValueError, match="must be new or done"):
            create_app(settings)


def hide(client, hidden=True):
    return client.put("/api/v1/status/steps", json={"hidden": hidden}, headers=ORIGIN)


def audit_rows(settings):
    con = sqlite3.connect(settings.state_dir / "state.sqlite")
    try:
        return [tuple(row) for row in con.execute("SELECT action, detail FROM audit ORDER BY id")]
    finally:
        con.close()


def place_in_use(client) -> str:
    client.get("/api/v1/status")  # the report reconciles the places first
    return Places(client.app.state.state).in_use().id


def test_a_new_units_report_does_not_hide_the_steps(claimed_client, login):
    login(claimed_client, *ADMIN)
    assert claimed_client.get("/api/v1/status").json()["steps_hidden"] is False


def steps_client(settings, monkeypatch, login, preset):
    """A claimed, signed-in client whose six required steps are all to do ("new") or all OK ("done")."""
    from tm_control.app import create_app
    from fastapi.testclient import TestClient
    from tm_control.modules.setup.eula import load_eula
    from tm_control.core.auth import Device

    monkeypatch.setenv("TM_CONTROL_FAKE_STEPS", preset)
    client = TestClient(create_app(settings), base_url="http://tm-test.local")
    Device(client.app.state.state).claim(*ADMIN, load_eula(settings.eula_path).version)
    login(client, *ADMIN)
    return client


def test_a_new_units_report_says_the_list_has_work(settings, monkeypatch, login):
    client = steps_client(settings, monkeypatch, login, "new")
    assert client.get("/api/v1/status").json()["steps_open"] is True
    assert setup_marks.done_for(client.app.state.state) is None


def test_a_finished_place_is_marked_by_its_first_report(settings, monkeypatch, login):
    client = steps_client(settings, monkeypatch, login, "done")
    state = client.app.state.state
    assert setup_marks.done_for(state) is None
    assert client.get("/api/v1/status").json()["steps_open"] is False
    assert setup_marks.done_for(state) == Places(state).in_use().id


def test_a_finished_place_with_a_step_to_do_again_has_work(settings, monkeypatch, login):
    client = steps_client(settings, monkeypatch, login, "new")
    state = client.app.state.state
    place = place_in_use(client)
    setup_marks.settle_done(state, place, all_ok=True)
    client.app.state.status.expire()
    assert client.get("/api/v1/status").json()["steps_open"] is True
    assert setup_marks.done_for(state) == place  # a step to do doesn't forget that the place was finished


def test_steps_that_cannot_be_checked_are_work_only_at_a_place_never_finished(settings, monkeypatch, login):
    client = steps_client(settings, monkeypatch, login, "done")
    state = client.app.state.state
    client.get("/api/v1/status")  # every step OK: the place is marked

    def unreadable(ctx):  # as while Frigate is stopped
        return [Check(id=step.check, title=step.title, status="unknown", detail="It couldn't be checked.") for step in STEPS]

    client.app.state.status.groups = [CheckGroup("demo", "Demo", [unreadable])]
    client.app.state.status.expire()
    assert client.get("/api/v1/status").json()["steps_open"] is False
    with _writing(state) as con:
        setup_marks.restart(con)  # the unit moved: the same report is setup to do
    client.app.state.status.expire()
    assert client.get("/api/v1/status").json()["steps_open"] is True


def test_an_admin_hides_and_shows_the_setup_steps(claimed_client, login, settings):
    login(claimed_client, *ADMIN)
    place = place_in_use(claimed_client)
    assert claimed_client.get("/api/v1/status").json()["steps_hidden"] is False
    r = hide(claimed_client)
    assert r.status_code == 200 and r.json() == {"hidden": True}
    assert claimed_client.get("/api/v1/status").json()["steps_hidden"] is True  # the cache was expired
    assert ("status.steps_hidden", place) in audit_rows(settings)
    r = hide(claimed_client, False)
    assert r.status_code == 200 and r.json() == {"hidden": False}
    assert claimed_client.get("/api/v1/status").json()["steps_hidden"] is False
    assert ("status.steps_shown", place) in audit_rows(settings)


def test_hiding_with_no_place_in_use_is_refused(claimed_client, login, settings):
    login(claimed_client, *ADMIN)
    assert Places(claimed_client.app.state.state).in_use() is None
    r = hide(claimed_client)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_place"
    assert r.json()["error"]["message"] == "This device has no place in use yet."
    assert not [a for a, _ in audit_rows(settings) if a.startswith("status.steps_")]
    r = hide(claimed_client, False)  # showing needs no place
    assert r.status_code == 200 and r.json() == {"hidden": False}
    assert ("status.steps_shown", None) in audit_rows(settings)


def test_a_viewer_cannot_hide_the_setup_steps(claimed_client, login, settings):
    login(claimed_client, *ADMIN)
    place_in_use(claimed_client)
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    r = hide(claimed_client)
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    assert setup_marks.hidden_for(claimed_client.app.state.state) is None
    assert not [a for a, _ in audit_rows(settings) if a.startswith("status.steps_")]


def test_the_steps_route_needs_a_session_and_a_boolean(claimed_client, login):
    assert hide(claimed_client).status_code == 401
    login(claimed_client, *ADMIN)
    r = claimed_client.put("/api/v1/status/steps", json={"hidden": "maybe"}, headers=ORIGIN)
    assert r.status_code == 422


def test_the_report_is_the_same_for_a_viewer_when_hidden(claimed_client, login):
    login(claimed_client, *ADMIN)
    place_in_use(claimed_client)
    assert hide(claimed_client).status_code == 200
    admin_body = claimed_client.get("/api/v1/status").json()
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    viewer_body = claimed_client.get("/api/v1/status").json()
    assert admin_body["steps_hidden"] is True and viewer_body["steps_hidden"] is True
    assert viewer_body["groups"] == fake_groups()  # every check is still there
    assert viewer_body["steps"] == [step.model_dump() for step in STEPS]


def test_the_hide_belongs_to_the_place_it_was_made_for(claimed_client, login):
    login(claimed_client, *ADMIN)
    place = place_in_use(claimed_client)
    setup_marks.hide(claimed_client.app.state.state, "00000000-si")  # a place that isn't the one in use
    claimed_client.app.state.status.expire()
    assert place != "00000000-si"
    assert claimed_client.get("/api/v1/status").json()["steps_hidden"] is False


def test_rescan_is_admin_only_and_audited(claimed_client, login, settings):
    Users(claimed_client.app.state.state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    r = claimed_client.post("/api/v1/status/rescan", json={}, headers=ORIGIN)
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    assert "status.rescan" not in audit_actions(settings)

    login(claimed_client, *ADMIN)
    r = claimed_client.post("/api/v1/status/rescan", json={}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert r.json()["groups"] == fake_groups()
    assert audit_actions(settings).count("status.rescan") == 1


def test_rescan_bypasses_the_cache(claimed_client, login):
    login(claimed_client, *ADMIN)
    cache = claimed_client.app.state.status
    first = cache.report()
    claimed_client.post("/api/v1/status/rescan", json={}, headers=ORIGIN)
    assert cache.report() is not first


def created_by(state):
    con = state.connect()
    try:
        return [row[0] for row in con.execute("SELECT created_by FROM surveys")]
    finally:
        con.close()


def test_a_viewers_status_report_reconciles_the_places(claimed_client, login):
    """claimed_client's device was claimed without the claim API, so nothing has set its places up yet. Fake mode's
    config.yml has a location and Node-RED answers, so the place in use comes from the file."""
    state = claimed_client.app.state.state
    places = Places(state)
    assert places.reconciled_at() is None
    Users(state).create(*VIEWER, "viewer")
    login(claimed_client, *VIEWER)
    assert claimed_client.get("/api/v1/status").status_code == 200
    assert places.reconciled_at() is not None
    assert places.in_use().source == "imported_config"
    assert created_by(state) == [None]


def test_a_status_report_skips_reconcile_while_the_lock_is_held(claimed_client, login, monkeypatch):
    monkeypatch.setattr(reconcile, "STATUS_LOCK_WAIT", 0.05)
    login(claimed_client, *ADMIN)
    lock = claimed_client.app.state.reconcile_lock
    lock.acquire()
    try:
        r = claimed_client.get("/api/v1/status")
    finally:
        lock.release()
    assert r.status_code == 200, r.text
    assert Places(claimed_client.app.state.state).reconciled_at() is None
    # the next report, with the lock free, catches up
    assert claimed_client.post("/api/v1/status/rescan", json={}, headers=ORIGIN).status_code == 200
    assert Places(claimed_client.app.state.state).reconciled_at() is not None


def test_a_failing_reconcile_leaves_the_status_report_whole(claimed_client, login, monkeypatch, caplog):
    def broken(path):
        raise RuntimeError("synthetic 45.52252")

    monkeypatch.setattr(reconcile, "NodeRedConfig", broken)
    login(claimed_client, *ADMIN)
    with caplog.at_level(logging.INFO, logger=reconcile.__name__):
        r = claimed_client.get("/api/v1/status")
    assert r.status_code == 200, r.text
    assert r.json()["groups"] == fake_groups()
    messages = [record.getMessage() for record in caplog.records if record.name == reconcile.__name__]
    assert messages == ["reconcile for the status report failed: RuntimeError"]
    assert not any("45" in record.getMessage() for record in caplog.records)


def test_openapi_declares_the_report_model(client):
    document = client.app.openapi()
    for path, method in (("/api/v1/status", "get"), ("/api/v1/status/rescan", "post")):
        schema = document["paths"][path][method]["responses"]["200"]["content"]["application/json"]["schema"]
        assert schema == {"$ref": "#/components/schemas/Report"}
    report = document["components"]["schemas"]["Report"]
    assert set(report["properties"]) == {
        "generated_at", "summary", "groups", "steps", "steps_hidden", "steps_open",
    }
    steps_put = document["paths"]["/api/v1/status/steps"]["put"]
    assert steps_put["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/StepsHiddenOut"
    }


def test_device_client_serves_the_modules_groups(device_client, login, monkeypatch):
    def systemctl(argv, **kwargs):
        assert argv[:2] == ["systemctl", "show"], argv
        return CommandResult(0, "LoadState=loaded\nActiveState=active\nSubState=running\nNRestarts=0\n", "", False)

    monkeypatch.setattr("tm_control.adapters.systemd.run", systemctl)
    assert device_client.app.state.settings.fake is False
    login(device_client, *VIEWER)
    r = device_client.get("/api/v1/status")
    assert r.status_code == 200, r.text
    body = r.json()
    groups = [group.id for module in MODULES for group in module.check_groups]
    assert [g["id"] for g in body["groups"]] == groups
    assert "services" in groups
    assert datetime.fromisoformat(body["generated_at"]).utcoffset() is not None
    assert set(body["summary"]) == {"ok", "todo", "warn", "error", "unknown"}
    assert sum(body["summary"].values()) == sum(len(g["checks"]) for g in body["groups"])
    login(device_client, *ADMIN)
    assert device_client.post("/api/v1/status/rescan", json={}, headers=ORIGIN).status_code == 200
