"""What starts a reference picture the device takes on its own, and what the list says waits: the setup answer's
cameras, the waiting takes in GET /api/v1/pictures (`limit`, `waiting`), and their due time on the boot clock; and the
keep route, which drops the kept camera's take there if it gave up.

claimed_client runs in fake mode: the seeded config.yml has the camera picam_h265 and a radar, both enabled, and the
claim made the first place from it. The taker's thread doesn't run; a test reads what it asked for from `picture_takes`.
No camera, place, or id reaches a log line.
"""

import logging
import sqlite3
from dataclasses import replace

import pytest

from tests.test_api_cameras import ADMIN, ORIGIN, token  # noqa: F401  (token is a fixture)
from tests.test_api_surveys import admin, first_place, no_waiting  # noqa: F401  (fixtures)
from tm_control.modules.pictures import store
from tm_control.modules.pictures.clock import ManualClock
from tm_control.modules.pictures.takes import Takes

JSON = {**ORIGIN, "Content-Type": "application/json"}
PREFIX = "/api/v1/pictures"
CAMERA = "picam_h265"


@pytest.fixture
def clock(admin):
    """A clock the test sets, in the app and in its taker."""
    manual = ManualClock(boot_id="boot-a", boot=1000.0, wall=1_780_000_000.0)
    admin.app.state.clock = manual
    admin.app.state.picture_taker._clock = manual
    return manual


def takes_of(client) -> list:
    return Takes(client.app.state.state).waiting()


def opt_in(client, survey_id) -> None:
    r = client.put(f"/api/v1/surveys/{survey_id}/pictures", json={"keep": True}, headers=ORIGIN)
    assert r.status_code == 200, r.text


def kept_picture_id(client) -> str:
    """A picture an admin kept, which a daylight round can name as the one it replaces."""
    found = client.post(f"/api/v1/cameras/{CAMERA}/reference", headers=JSON).json()
    r = client.post(f"/api/v1/cameras/{CAMERA}/reference/{found['ticket']}/keep", headers=JSON)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def waiting(client, survey_id=None) -> list:
    r = client.get(PREFIX, params={} if survey_id is None else {"survey_id": survey_id})
    assert r.status_code == 200, r.text
    return r.json()["waiting"]


def test_the_setup_answers_cameras_start_takes(admin, clock, monkeypatch):
    in_use = first_place(admin)
    opt_in(admin, in_use)
    Takes(admin.app.state.state).keep_only(None)
    monkeypatch.setattr(admin.app.state.nodered, "post_setup", lambda body: [CAMERA])
    admin.app.state.setup_poster.run_once()
    [take] = takes_of(admin)
    assert (take.survey_id, take.camera, take.reason, take.boot_id) == (in_use, CAMERA, "setup", "boot-a")
    assert take.due == 1000.0 + 600.0


def test_a_key_that_is_no_enabled_camera_starts_none(admin, clock, monkeypatch):
    in_use = first_place(admin)
    opt_in(admin, in_use)
    Takes(admin.app.state.state).keep_only(None)
    answer = ["TM_RADAR_SERIAL_PORT_00", "no_such_camera"]  # a radar, and a key the file doesn't have
    monkeypatch.setattr(admin.app.state.nodered, "post_setup", lambda body: answer)
    admin.app.state.setup_poster.run_once()
    assert takes_of(admin) == []


def test_the_setup_answer_at_a_place_that_keeps_none_starts_none(admin, clock, monkeypatch):
    monkeypatch.setattr(admin.app.state.nodered, "post_setup", lambda body: [CAMERA])
    admin.app.state.setup_poster.run_once()
    assert takes_of(admin) == []


@pytest.mark.parametrize("state, edit", [
    ("waiting", {}),
    ("person", {"person_since": 900.0}),
    ("no_picture", {"failing_since": 900.0}),
    ("daylight", {"reason": "daylight"}),
    ("gave_up", {"failing_since": 100.0, "gave_up": True}),
])
def test_the_list_says_what_waits(admin, clock, state, edit):
    in_use = first_place(admin)
    opt_in(admin, in_use)
    takes = Takes(admin.app.state.state)
    [take] = takes.waiting()
    if edit.get("reason") == "daylight":
        edit = edit | {"replaces": kept_picture_id(admin)}
    takes.save(replace(take, **edit))
    [line] = waiting(admin)
    assert line["survey_id"] == in_use and line["camera"] == CAMERA
    assert line["state"] == state
    assert line["reason"] == edit.get("reason", "opted_in")
    assert set(line) == {"survey_id", "camera", "reason", "state", "due_in"}
    assert (line["due_in"] is None) == (state == "gave_up")


def test_the_state_is_the_first_that_fits(admin, clock):
    """A take that gave up is gave_up whatever else is set; a daylight round is daylight before it is anything else."""
    in_use = first_place(admin)
    opt_in(admin, in_use)
    takes = Takes(admin.app.state.state)
    [take] = takes.waiting()
    both = replace(take, failing_since=1.0, person_since=1.0)
    takes.save(both)
    assert waiting(admin)[0]["state"] == "no_picture"  # failing before a person
    round_of = replace(both, reason="daylight", replaces=kept_picture_id(admin))
    takes.save(round_of)
    assert waiting(admin)[0]["state"] == "daylight"
    takes.save(replace(round_of, gave_up=True))
    assert waiting(admin)[0]["state"] == "gave_up"


def test_due_in_counts_down_on_the_boot_clock(admin, clock):
    in_use = first_place(admin)
    opt_in(admin, in_use)
    assert waiting(admin)[0]["due_in"] == 600
    clock.advance(250.4)
    assert waiting(admin)[0]["due_in"] == 350
    clock.set(wall=5.0)  # the wall clock jumps: nothing moves
    assert waiting(admin)[0]["due_in"] == 350
    clock.advance(10_000)
    assert waiting(admin)[0]["due_in"] == 0  # overdue, not negative
    assert isinstance(waiting(admin)[0]["due_in"], int)


def test_the_list_of_one_place_has_that_places_takes_only(admin, clock):
    in_use = first_place(admin)
    opt_in(admin, in_use)
    takes = Takes(admin.app.state.state)
    con = admin.app.state.state.connect()
    try:
        with con:
            con.execute(
                "INSERT INTO surveys (id, status, source, created_at, updated_at) "
                "VALUES ('aaaaaaaa-si', 'planned', 'ui', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
            )
    finally:
        con.close()
    takes.start("aaaaaaaa-si", "other_cam", "deployed", "boot-a", 1600.0)
    assert {(line["survey_id"], line["camera"]) for line in waiting(admin)} == {
        (in_use, CAMERA), ("aaaaaaaa-si", "other_cam"),
    }
    assert [line["camera"] for line in waiting(admin, in_use)] == [CAMERA]
    assert [line["camera"] for line in waiting(admin, "aaaaaaaa-si")] == ["other_cam"]
    assert waiting(admin, "bbbbbbbb-si") == []


def test_the_limit_is_the_ceiling(admin):
    r = admin.get(PREFIX)
    assert r.status_code == 200
    assert r.json()["limit"] == store.PICTURES_MAX
    assert r.json()["waiting"] == []


def test_the_list_needs_an_admin_still(claimed_client):
    assert claimed_client.get(PREFIX).status_code == 401


# A keep by hand clears that camera's give-up


def gave_up(client, survey_id, camera) -> None:
    takes = Takes(client.app.state.state)
    if not [take for take in takes.waiting() if (take.survey_id, take.camera) == (survey_id, camera)]:
        takes.start(survey_id, camera, "deployed", "boot-a", 1600.0)
    [take] = [take for take in takes.waiting() if (take.survey_id, take.camera) == (survey_id, camera)]
    takes.save(replace(take, failing_since=1000.0, gave_up=True))


def status_check(client):
    from tm_control.core.checks import Context
    from tm_control.modules.pictures.checks import reference_pictures

    app = client.app.state
    [check] = reference_pictures(Context(app.settings, app.manifest, app.secrets, app.state))
    return check


def test_a_keep_drops_that_cameras_give_up_and_no_other(admin, clock):
    in_use = first_place(admin)
    opt_in(admin, in_use)
    gave_up(admin, in_use, CAMERA)
    gave_up(admin, in_use, "other_cam")
    kept_picture_id(admin)
    [take] = takes_of(admin)
    assert (take.survey_id, take.camera, take.gave_up) == (in_use, "other_cam", True)


@pytest.mark.parametrize("kind", ["waiting", "daylight"])
def test_a_keep_leaves_a_waiting_take_and_a_daylight_round_as_they_are(admin, clock, kind):
    in_use = first_place(admin)
    opt_in(admin, in_use)
    takes = Takes(admin.app.state.state)
    [take] = takes.waiting()
    if kind == "daylight":
        take = replace(take, reason="daylight", replaces=kept_picture_id(admin), window_day="2026-06-11")
        takes.save(take)
    kept_picture_id(admin)
    assert takes_of(admin) == [take]


def test_the_status_check_is_ok_after_a_keep_clears_the_give_up(admin, clock):
    in_use = first_place(admin)
    opt_in(admin, in_use)
    gave_up(admin, in_use, CAMERA)
    assert status_check(admin).status == "warn"
    kept_picture_id(admin)
    check = status_check(admin)
    assert check.status == "ok" and check.detail.startswith("Reference pictures are kept at the place in use.")


def test_a_give_up_that_cant_be_cleared_fails_no_keep(admin, clock, monkeypatch, caplog):
    in_use = first_place(admin)
    opt_in(admin, in_use)
    gave_up(admin, in_use, CAMERA)

    def broken(self, survey_id, camera):
        raise sqlite3.OperationalError(f"locked {survey_id} {camera}")

    monkeypatch.setattr(Takes, "drop_gave_up", broken)
    caplog.set_level("DEBUG")
    picture_id = kept_picture_id(admin)  # 201
    assert [picture["id"] for picture in admin.get(PREFIX).json()["pictures"]] == [picture_id]
    [record] = [record for record in caplog.records if record.name == "tm_control.modules.cameras.router"]
    assert record.levelno == logging.WARNING and record.args == ("OperationalError",)
    for record in caplog.records:
        if not record.name.startswith("tm_control"):
            continue  # the test client logs its own requests, whose paths hold the camera
        text = record.getMessage()
        assert CAMERA not in text and in_use not in text and picture_id not in text, text
