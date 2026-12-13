import dataclasses

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel

from tm_control.app import create_app
from tm_control.cli import main
from tm_control.core.errors import ApiError
from tm_control.core.secrets import MissingSecret
from tm_control.core.state import MIGRATIONS, State
from tm_control.modules import Module


def test_health_reports_the_manifest_version(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json() == {"status": "ok", "version": "0.7.1-test"}


def test_errors_use_one_shape(client):
    r = client.get("/api/v1/nope")
    assert r.status_code == 404 and set(r.json()["error"]) == {"code", "message", "detail"}
    assert r.json()["error"]["code"] == "not_found"


def test_method_not_allowed_uses_the_shape(client):
    r = client.post("/api/v1/health", json={}, headers={"Origin": "http://tm-test.local"})  # passes the CSRF check
    assert r.status_code == 405 and r.json()["error"]["code"] == "method_not_allowed"


def test_app_creates_and_migrates_the_state(settings):
    create_app(settings)
    assert State(settings.state_dir / "state.sqlite").version() == len(MIGRATIONS)


def test_app_without_fake_mode_needs_the_secrets(settings):
    with pytest.raises(MissingSecret):
        create_app(dataclasses.replace(settings, fake=False))


def test_module_routers_mount_and_render_errors(settings, monkeypatch):
    class Body(BaseModel):
        password: str

    router, root_router = APIRouter(), APIRouter()

    @router.get("/thing")
    def thing():
        raise ApiError(409, "conflict", "already there", detail={"id": 1})

    @router.post("/thing")
    def make_thing(body: Body):
        return {}

    @root_router.get("/logout")
    def logout():
        return {"bye": True}

    monkeypatch.setattr("tm_control.modules.MODULES", [Module("thing", router, root_router)])
    client = TestClient(create_app(settings), base_url="http://tm-test.local")

    assert client.get("/api/v1/thing").json() == {
        "error": {"code": "conflict", "message": "already there", "detail": {"id": 1}}
    }
    assert client.get("/api/v1/thing").status_code == 409
    assert client.get("/logout").json() == {"bye": True}

    r = client.post(
        "/api/v1/thing",
        json={"password": 12345, "other": "placeholder-password"},
        headers={"Origin": "http://tm-test.local"},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation"
    assert "placeholder-password" not in r.text and "12345" not in r.text


def test_unhandled_errors_use_the_shape(settings, monkeypatch):
    router = APIRouter()

    @router.get("/boom")
    def boom():
        raise RuntimeError("placeholder-internal-detail")

    monkeypatch.setattr("tm_control.modules.MODULES", [Module("boom", router)])
    client = TestClient(create_app(settings), base_url="http://tm-test.local", raise_server_exceptions=False)
    r = client.get("/api/v1/boom")
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal"
    assert "placeholder-internal-detail" not in r.text


def test_serve_is_a_cli_command():
    with pytest.raises(SystemExit) as e:
        main(["serve", "--help"])
    assert e.value.code == 0


def test_create_app_builds_the_setup_poster_and_starts_no_thread(settings):
    import threading

    from tm_control.modules.setup_history.poster import Poster

    app = create_app(settings)
    assert isinstance(app.state.setup_poster, Poster)
    assert [t for t in threading.enumerate() if t.name == "setup-poster"] == []
    assert app.state.setup_poster._thread is None


def test_create_app_builds_the_feed_recovery_and_starts_no_thread(settings):
    import threading

    from tm_control.modules.apps.recovery import FeedRecovery

    app = create_app(settings)
    assert isinstance(app.state.feed_recovery, FeedRecovery)
    assert app.state.feed_recovery.started is False
    assert [t for t in threading.enumerate() if t.name == "feed-recovery"] == []


def test_create_app_builds_the_config_watch_and_starts_no_thread(settings):
    import threading

    from tm_control.core.auth import Device
    from tm_control.modules.location.places import Places
    from tm_control.modules.location.watch import ConfigWatch

    app = create_app(settings)
    watch = app.state.config_watch
    assert isinstance(watch, ConfigWatch) and watch.started is False
    assert [t for t in threading.enumerate() if t.name == "config-watch"] == []
    assert watch._path == app.state.config_path
    assert watch.run_once() is False  # unclaimed: no run
    assert Places(app.state.state).reconciled_at() is None
    Device(app.state.state).claim("admin", "correct horse 1", app.state.eula.version)
    assert watch.run_once() is False  # the file is as the first look saw it
    app.state.config_path.write_text(app.state.config_path.read_text() + "\n")
    assert watch.run_once() is True  # the app's own run: the status report's
    assert Places(app.state.state).reconciled_at() is not None


def test_create_app_builds_the_picture_taker_and_starts_no_thread(settings, monkeypatch):
    import threading

    from tm_control.modules.pictures import taker

    monkeypatch.delenv("TM_CONTROL_FAKE_PICTURES", raising=False)
    app = create_app(settings)
    assert isinstance(app.state.picture_taker, taker.Taker)
    assert [t for t in threading.enumerate() if t.name == "picture-taker"] == []
    assert app.state.picture_taker._thread is None
    assert (app.state.picture_taker._wait_for, app.state.picture_taker._retry) == (taker.WAIT, taker.RETRY)
    assert app.state.picture_taker._tick == taker.TICK
    assert isinstance(app.state.picture_taker._zone(), str)  # the device clock's zone, as the Time page reads it


def test_fake_pictures_divide_every_wait_by_sixty(settings, monkeypatch):
    from tm_control.modules.pictures import taker

    monkeypatch.setenv("TM_CONTROL_FAKE_PICTURES", "1")
    made = create_app(settings).state.picture_taker
    assert (made._wait_for, made._retry, made._person_for, made._failing_for) == (
        taker.WAIT / 60, taker.RETRY / 60, taker.PERSON_FOR / 60, taker.FAILING_FOR / 60,
    )
    assert made._tick == taker.TICK / 60  # so the divided waits are looked at on time


def test_the_fake_nodered_keeps_the_setup_it_is_posted(settings):
    app = create_app(settings)
    nodered = app.state.nodered
    assert nodered.report()["setup"] is None
    nodered.post_setup({"complete": True})
    report = nodered.report()["setup"]
    assert report["complete"] is True and report["changed_at"] is None and report["received_at"].endswith("Z")
    nodered.post_setup({"complete": False})
    assert nodered.report()["setup"]["complete"] is False
    assert nodered.setup == {"complete": False}


@pytest.fixture
def map_switch_on(monkeypatch):
    monkeypatch.setenv("TM_CONTROL_FAKE_MAP_LIVE", "1")


def _sharing_says_map_live(client, login) -> bool:
    login(client, "admin", "correct horse 1")
    r = client.get("/api/v1/sharing")
    assert r.status_code == 200, r.text
    return r.json()["public_map_live"]


def test_fake_mode_starts_with_the_map_not_live(claimed_client, login, monkeypatch):
    # Only exactly "1" turns it on.
    for value in (None, "", "0", "true", "yes"):
        if value is None:
            monkeypatch.delenv("TM_CONTROL_FAKE_MAP_LIVE", raising=False)
        else:
            monkeypatch.setenv("TM_CONTROL_FAKE_MAP_LIVE", value)
        app = create_app(claimed_client.app.state.settings)
        assert app.state.manifest.sharing.public_map_live is False, value
    monkeypatch.delenv("TM_CONTROL_FAKE_MAP_LIVE", raising=False)
    assert _sharing_says_map_live(claimed_client, login) is False


def test_fake_mode_can_start_with_the_map_live(map_switch_on, claimed_client, login):
    assert claimed_client.app.state.manifest.sharing.public_map_live is True
    assert _sharing_says_map_live(claimed_client, login) is True


def test_the_map_switch_does_nothing_outside_fake_mode(map_switch_on, device_client):
    assert device_client.app.state.settings.fake is False
    assert device_client.app.state.manifest.sharing.public_map_live is False
