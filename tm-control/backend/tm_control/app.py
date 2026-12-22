"""The tm-control web app: the FastAPI app behind nginx on 127.0.0.1:8090 (`tm-control serve`)."""

import dataclasses
import os
import threading

from fastapi import FastAPI, Request

from tm_control import fake, modules
from tm_control.adapters import systemd
from tm_control.adapters.nodered import NodeRed, config_file_path
from tm_control.core.auth import Backoff, Device, DownloadGrants, NodeRedToken, Sessions
from tm_control.core.checks import Context, StatusCache
from tm_control.core.csrf import CsrfMiddleware
from tm_control.core.drain import DrainMiddleware
from tm_control.core.errors import install_error_handlers
from tm_control.core.jobs import FakeJobRunner, JobRunner
from tm_control.core.manifest import load_manifest
from tm_control.core.secrets import NAMES, FakeSecrets, Secrets
from tm_control.core.settings import Settings
from tm_control.core.state import State
from tm_control.modules.apps import recovery
from tm_control.modules.cameras.reference import References
from tm_control.modules.detection.fetch import Fetches
from tm_control.modules.detection.inventory import MODEL_FILE_MAX
from tm_control.modules.location import reconcile, setup_marks
from tm_control.modules.location.places import Places
from tm_control.modules.location.reconcile import backup_dir
from tm_control.modules.location.watch import ConfigWatch
from tm_control.modules.pictures.clock import Clock
from tm_control.modules.pictures import taker as picture_taker
from tm_control.modules.pictures.handover import Handover
from tm_control.modules.pictures.store import Pictures
from tm_control.modules.setup.eula import load_eula
from tm_control.modules.setup_history import snapshot
from tm_control.modules.setup_history.poster import Poster
from tm_control.modules.sharing.notice import load_notice
from tm_control.modules.status import steps
from tm_control.modules.update.router import Memory as UpdateMemory

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app. A bad state, secret, manifest, EULA, or sharing notice fails it at startup, not on the first
    request."""
    settings = settings or Settings.from_env()
    settings.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    state = State(settings.state_dir / "state.sqlite")
    state.migrate()
    if settings.fake:
        secrets = FakeSecrets()
    else:
        secrets = Secrets(settings.secrets_dir)
        for name in NAMES:
            secrets.read(name)
    manifest = load_manifest(settings.manifest_path)
    if settings.fake and os.environ.get("TM_CONTROL_FAKE_MAP_LIVE") == "1":
        # The test manifest keeps the public map not live; this lets its pages be looked at on a laptop.
        manifest = manifest.model_copy(
            update={"sharing": dataclasses.replace(manifest.sharing, public_map_live=True)}
        )
    eula = load_eula(settings.eula_path)
    notice = load_notice()

    # The interactive docs only in fake mode; `app.openapi()` works either way.
    app = FastAPI(
        title="tm-control",
        version=manifest.tm_version,
        openapi_url=f"{API_PREFIX}/openapi.json" if settings.fake else None,
        docs_url=f"{API_PREFIX}/docs" if settings.fake else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.state = state
    app.state.secrets = secrets
    app.state.manifest = manifest
    app.state.eula = eula
    app.state.notice = notice  # the sharing notice
    app.state.sessions = Sessions(secrets.session_key)
    app.state.nr_token = NodeRedToken(secrets.node_red_token_key)
    app.state.login_backoff = Backoff()
    app.state.claim_backoff = Backoff()  # wrong setup codes, per IP; kept apart so neither holds up the other
    app.state.download_grants = DownloadGrants()  # one-time /storefiles links for a browser that drops the cookie
    app.state.references = References()  # the Cameras page's reference pictures, in memory only
    app.state.pictures = Pictures(state, settings.state_dir)  # the ones an admin kept, on the device
    app.state.handover = Handover(app.state.pictures, settings.state_dir)  # the ones chosen for a download
    app.state.clock = Clock(fake=settings.fake)
    app.state.fetches = Fetches()  # the Frigate+ model Frigate downloads for a use by its ID, and how the last one ended
    app.state.fake_clock = fake.FakeClock() if settings.fake else None
    app.state.fake_network = fake.FakeNetwork() if settings.fake else None
    app.state.fake_update = fake.FakeUpdate(manifest) if settings.fake else None
    app.state.update_memory = UpdateMemory()  # the Software update page's last check and start, in memory only
    app.state.jobs = FakeJobRunner(settings, state) if settings.fake else JobRunner(settings, state, systemd)
    # The Location module's: Node-RED's config.yml, its /tm-internal/ endpoints, and the lock reconcile runs under.
    # The internal token was read above on a device (a missing one fails startup); FakeSecrets always has one.
    # Fake mode seeds the file and runs a fake Node-RED over it, with no tmdb backups to import.
    app.state.config_path = config_file_path(settings, manifest)
    if settings.fake:
        fake.seed_config(settings)
        app.state.nodered = fake.FakeNodeRed(
            app.state.config_path, settings, radar=os.environ.get("TM_CONTROL_FAKE_RADAR")
        )
        if os.environ.get("TM_CONTROL_FAKE_PERSON") == "1":  # the fake Frigate tracks a person too
            app.state.nodered.tracked_objects.append({"label": "person", "stationary": False})
        app.state.backup_dir = fake.backup_dir(settings)
    else:
        app.state.nodered = NodeRed(secrets.node_red_internal_token)
        app.state.backup_dir = backup_dir(manifest)
    app.state.reconcile_lock = threading.Lock()
    # The setup history's thread: built here in both modes, started by serve() on a device only. A post that opens a
    # camera's setup row starts that camera's reference picture take, where its place keeps them.
    app.state.setup_poster = Poster(
        lambda: snapshot.gather(app.state),
        lambda body: app.state.nodered.post_setup(body),
        opened=lambda keys: picture_taker.start_takes(app.state, keys, "setup"),
    )
    # The feed recovery: restarts Frigate when a camera's feed stays stuck. Built in both modes, started by serve() on a
    # device only.
    app.state.feed_recovery = recovery.FeedRecovery(
        read=recovery.reading,
        restart=recovery.restart_frigate,
        record=lambda: recovery.record_restart(app.state.state),
    )
    # The config watch: makes the status report's reconcile when the app starts and whenever Node-RED's config.yml
    # changes, so a file the installer's -f or a hand reset left without the place gets it back with nobody signed in.
    # Built in both modes, started by serve() on a device only.
    app.state.config_watch = ConfigWatch(
        app.state.config_path,
        claimed=lambda: Device(app.state.state).is_claimed(),
        run=lambda: reconcile.unattended(app.state),
    )
    # The takes of reference pictures: built in both modes, started by serve() on a device, and in fake mode only for
    # screenshots (TM_CONTROL_FAKE_PICTURES=1), with every wait divided by 60.
    quick = 60.0 if settings.fake and os.environ.get("TM_CONTROL_FAKE_PICTURES") == "1" else 1.0
    app.state.picture_taker = picture_taker.Taker(
        app.state,
        app.state.clock,
        wait=picture_taker.WAIT / quick,
        retry=picture_taker.RETRY / quick,
        person_for=picture_taker.PERSON_FOR / quick,
        failing_for=picture_taker.FAILING_FOR / quick,
        tick=picture_taker.TICK / quick,
        zone=lambda: _device_zone(app.state),
    )
    if settings.fake:
        check_groups = fake.status_groups(fake.status_preset(os.environ.get("TM_CONTROL_FAKE_STEPS")))
    else:
        check_groups = [g for m in modules.MODULES for g in m.check_groups]
    # Each report reconciles the places first (decision 5), so the Location check reads the result.
    app.state.status = StatusCache(
        check_groups,
        lambda: Context(
            app.state.settings, app.state.manifest, app.state.secrets, app.state.state, app.state.notice.version,
            app.state.setup_poster.summary(),
            feed=app.state.feed_recovery.summary() if app.state.feed_recovery.started else None,
        ),
        prepare=lambda: reconcile.for_status_report(app.state),
        steps=steps.STEPS,
        page_for=steps.page_for,
        hidden=lambda: (place := Places(app.state.state).in_use()) is not None
        and setup_marks.hidden_for(app.state.state) == place.id,
        done=lambda all_ok: setup_marks.settle_done(
            app.state.state, None if (place := Places(app.state.state).in_use()) is None else place.id, all_ok
        ),
    )
    install_error_handlers(app)
    app.add_middleware(CsrfMiddleware)
    # Added last, so it is outside the cross-site check and its 403 on an upload is drained as well.
    app.add_middleware(DrainMiddleware, prefix=f"{API_PREFIX}/models/upload/", bound=MODEL_FILE_MAX + 1024 * 1024)

    @app.get(f"{API_PREFIX}/health")
    def health(request: Request):
        return {"status": "ok", "version": request.app.state.manifest.tm_version}

    for module in modules.MODULES:
        app.include_router(module.router, prefix=API_PREFIX)
        if module.root_router is not None:
            app.include_router(module.root_router)
    return app


def _device_zone(app_state) -> str | None:
    """The device clock's time zone (the Location page's reading), for a take at a place that has none."""
    from tm_control.modules.location.router import _clock_zone  # here: the routers import the taker

    return _clock_zone(app_state)
