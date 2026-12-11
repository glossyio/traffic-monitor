"""Fake mode (TM_CONTROL_FAKE=1), for running and reviewing the control app on a laptop without a Pi.

`tm-control fake-reset` starts the fake device over, unclaimed, and prints its new setup code. `tm-control
dump-openapi` prints the API's OpenAPI document, from which the UI's client is typed (tm-control/ui/src/api/).
Neither needs a device's secrets, manifest, or state.
"""

import copy
import json
import math
import re
import secrets
import shutil
import tempfile
import threading
import time
import uuid as uuid_module
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from tm_control.adapters import frigate
from tm_control.adapters.command import CommandResult
from tm_control.adapters.nodered import CopyTaken, NodeRed, NodeRedError, config_file_path
from tm_control.adapters.yamlfile import ConfigRead
from tm_control.adapters.timedate import Ntp, TimeState
from tm_control.core.auth import Device, SetupCode
from tm_control.core.checks import Check, CheckGroup, Fix, Group
from tm_control.core.claim_cli import CommandError
from tm_control.core.radar_settings import expected
from tm_control.core.settings import EULA_PATH, FAKE_FIXTURES, FAKE_MANIFEST, FAKE_STATUS, Settings
from tm_control.core.state import State

FAKE_RUNNING_MODEL = "running-model"  # the file holding the name of the model the fake Frigate runs
FAKE_DETECT = "frigate-detect.json"  # the fake Frigate's detection switches, {camera: bool}
FAKE_PLUS_ID = "0123456789abcdef0123456789abcdef"  # the fixture sidecar's model id
FAKE_FETCHABLE_ID = "fedcba9876543210fedcba9876543210"  # the one Frigate+ model ID the fake Frigate can download
FAKE_FETCH_SECONDS = 5  # how long the fake Frigate takes to download it, or to refuse another ID
FAKE_FETCH_REFUSED = "Frigate refused the model: Exception: Model not found"
FAKE_FRIGATE_VERSION = "0.18.2-fake"
STATE_FILES = ("state.sqlite", "state.sqlite-wal", "state.sqlite-shm")

# Fake mode's unit states, as systemd.show_units returns them; the others run, so the Services list shows a running,
# a failed, and a starting unit, as the fake status report does.
FAKE_UNIT_STATES = {
    "frigate.service": {"ActiveState": "failed", "SubState": "failed", "NRestarts": "3"},
    "go2rtc_server.service": {"ActiveState": "activating", "SubState": "auto-restart", "NRestarts": "4"},
}


def reset(settings: Settings) -> int:
    """Delete the fake device's state database, create a fresh one, and print a new setup code for it."""
    if not settings.fake:
        raise CommandError("fake-reset only works in fake mode: set TM_CONTROL_FAKE=1.", exit_code=2)
    for name in STATE_FILES:
        (settings.state_dir / name).unlink(missing_ok=True)
    settings.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    state = State(settings.state_dir / "state.sqlite")
    state.migrate()
    seed_model_cache(settings)
    detect_file(settings).unlink(missing_ok=True)
    config = config_file_path(settings, None)
    for path in [config, *config.parent.glob(f"{config.name}.*.bak")]:
        path.unlink(missing_ok=True)
    seed_config(settings)
    code = SetupCode.generate()
    Device(state).set_setup_code_hash(SetupCode.hash_code(code))
    print(f"Fake device reset in {settings.state_dir}. Setup code: {code}")
    print("Restart `tm-control serve` if it's running, then open the UI's /setup page.")
    return 0


def model_cache(settings: Settings) -> Path:
    """The fake device's model_cache, beside its state directory."""
    return settings.state_dir.parent / "model_cache"


def running_model_file(settings: Settings) -> Path:
    """The file naming the model the fake Frigate runs: empty or missing for Frigate's own default. It's beside
    model_cache, not in it, so it isn't listed as a model."""
    return settings.state_dir.parent / FAKE_RUNNING_MODEL


def seed_model_cache(settings: Settings) -> None:
    """Start the fake device's model_cache over with what a Coral unit shows: the installer's default (zeros, no
    sidecar), the fixture sidecar's Frigate+ pair, and a local model with the same sidecar, which the fake Frigate
    runs the Frigate+ one of."""
    from tm_control.core.manifest import load_manifest
    from tm_control.modules.apps.contracts import installer_model_file

    cache = model_cache(settings)
    cache.mkdir(parents=True, exist_ok=True)
    for entry in cache.iterdir():
        if entry.is_file() or entry.is_symlink():
            entry.unlink()
    installer = installer_model_file(load_manifest(settings.manifest_path))
    if installer is not None:
        (cache / installer).write_bytes(bytes(1024))
    sidecar = (FAKE_FIXTURES / "model_sidecar.json").read_text()
    (cache / FAKE_PLUS_ID).write_bytes(bytes(4096))
    (cache / f"{FAKE_PLUS_ID}.json").write_text(sidecar)
    local = {key: value for key, value in json.loads(sidecar).items() if key != "id"} | {"name": "My model"}
    (cache / "mine.tflite").write_bytes(bytes(2048))
    (cache / "mine.tflite.json").write_text(json.dumps(local, indent=2) + "\n")
    running_model_file(settings).write_text(FAKE_PLUS_ID)


def detect_file(settings: Settings) -> Path:
    return settings.state_dir.parent / FAKE_DETECT


def _detect_switches(settings: Settings) -> dict:
    try:
        switches = json.loads(detect_file(settings).read_text())
    except (OSError, ValueError):
        return {}
    return switches if isinstance(switches, dict) else {}


def set_frigate_detect(settings: Settings, camera: str, on: bool) -> bool:
    """Fake mode's stand-in for frigate.set_detect: the switch is kept beside the fake state and frigate_answer applies
    it. Like Frigate, it takes a camera it has."""
    if camera not in frigate_answer(settings)[0]["cameras"]:
        return False
    switches = _detect_switches(settings) | {camera: on}
    detect_file(settings).write_text(json.dumps(switches))
    return True


def seed_config(settings: Settings) -> Path:
    """Give the fake device Node-RED's config.yml, the fixture's (a camera and a radar, at 45.0, -122.0, with no survey
    id), when it has none; a file already there is kept, with whatever the fake device wrote to it."""
    path = config_file_path(settings, None)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FAKE_FIXTURES / "node_red_config_ok.yml", path)
        path.chmod(0o640)
    return path


def backup_dir(settings: Settings) -> Path:
    """Where the fake device's tmdb backups would be: beside its state directory, and empty, so fake mode never reads
    a real device's directory."""
    return settings.state_dir.parent / "node-red-tm" / "db" / "backup"


def use_model(settings: Settings, name: str) -> None:
    """Fake mode's stand-in for using a model, which a device does by saving Frigate's config and restarting it: the
    fake Frigate runs `name` from now on (an empty name: Frigate's own default)."""
    running_model_file(settings).write_text(name)


def fetch_model(settings: Settings, model_id: str) -> str | None:
    """Fake mode's stand-in for Frigate downloading a Frigate+ model by its ID: FAKE_FETCHABLE_ID's pair (the fixture
    sidecar under that id and another name) lands in the fake model_cache, and None is returned; any other ID is
    refused with the message a device would show. Nothing is sent anywhere."""
    if model_id != FAKE_FETCHABLE_ID:
        return FAKE_FETCH_REFUSED
    record = json.loads((FAKE_FIXTURES / "model_sidecar.json").read_text()) | {
        "id": model_id, "name": "Downloaded yolov9"}
    cache = model_cache(settings)
    cache.mkdir(parents=True, exist_ok=True)
    (cache / model_id).write_bytes(bytes(4096))
    (cache / f"{model_id}.json").write_text(json.dumps(record, indent=2) + "\n")
    return None


def frigate_answer(settings: Settings) -> tuple[dict, ConfigRead]:
    """The fake Frigate's /api/config, which is the fixture's with the running model's path in the first detector, a
    second camera (oak_ave_tele, a copy of the first), four more zones on the first camera (zone_lane_bus,
    zone_a9bacc03 with Frigate's name "Bus lane (north)", zone_maple, zone_1420_oak_st, for the name check), the
    detection switches set_frigate_detect keeps, and a config.yml that is missing. Nothing outside the fake directory
    is read."""
    config = json.loads((FAKE_FIXTURES / "frigate_api_config.json").read_text())
    try:
        name = running_model_file(settings).read_text().strip()
    except OSError:
        name = ""
    detector = next(iter(config["detectors"].values()))
    model = detector.setdefault("model", {})
    if name:
        model["path"] = f"/config/model_cache/{name}"
    else:
        model.pop("path", None)
    first = next(iter(config["cameras"].values()))  # a camera that no config.yml entry points at, for the Cameras page
    config["cameras"]["oak_ave_tele"] = copy.deepcopy(first) | {"name": "oak_ave_tele"}
    # zones beyond the four, for the Cameras page's line, note, and warning: a known name, a key Frigate made up from a
    # name it couldn't use, an unknown word, an address
    first.setdefault("zones", {}).update({
        "zone_lane_bus": {},
        "zone_a9bacc03": {"friendly_name": "Bus lane (north)"},
        "zone_maple": {},
        "zone_1420_oak_st": {},
    })
    for camera, on in _detect_switches(settings).items():
        if camera in config["cameras"] and isinstance(on, bool):
            config["cameras"][camera].setdefault("detect", {})["enabled"] = on
    return copy.deepcopy(config), ConfigRead(None, "missing")


def frigate_stats(settings: Settings) -> dict:
    """The fake Frigate's /api/stats: the fixture's, with the first camera's numbers for every camera it has."""
    stats = json.loads((FAKE_FIXTURES / "frigate_api_stats.json").read_text())
    first = next(iter(stats["cameras"].values()))
    stats["cameras"] = {name: dict(first) for name in frigate_answer(settings)[0]["cameras"]}
    return stats


def frigate_frame(settings: Settings, camera: str, zones: bool) -> frigate.Frame | None:
    """Fake mode's stand-in for frigate.latest_frame: a drawing of a road, never a photograph (reference_clean.jpg,
    or reference_zones.jpg with the fixture's four zones outlined), never an older frame; None for a camera the fake
    Frigate doesn't have."""
    if camera not in frigate_answer(settings)[0]["cameras"]:
        return None
    name = "reference_zones.jpg" if zones else "reference_clean.jpg"
    return frigate.Frame((FAKE_FIXTURES / name).read_bytes(), False)


def show_units(names: list[str], properties: list[str]) -> dict[str, dict[str, str]]:
    """Fake mode's stand-in for systemd.show_units: FAKE_UNIT_STATES, and every other unit running for two hours."""
    running = {
        "LoadState": "loaded",
        "ActiveState": "active",
        "SubState": "running",
        "NRestarts": "0",
        "ActiveEnterTimestamp": f"@{int(time.time()) - 2 * 3600}",
        "InvocationID": "00000000000000000000000000000000",
    }
    states = {name: running | FAKE_UNIT_STATES.get(name, {}) for name in names}
    return {name: {key: values.get(key, "") for key in properties} for name, values in states.items()}


def system_info(disk_paths: list[str]) -> dict:
    """Fake mode's host readings, as the sysinfo adapter returns them: a Pi 5 up for two days, its storage 87% used
    (as the fake status report says), each disk path on the same card."""
    total, free = 58 * 2**30, int(7.5 * 2**30)
    return {
        "model": "Raspberry Pi 5 Model B Rev 1.0",
        "os": "Debian GNU/Linux 13 (trixie)",
        "kernel": "6.12.47+rpt-rpi-2712",
        "uptime_seconds": 2 * 86400 + 3 * 3600,
        "memory": {"total": 8 * 2**30, "available": int(5.5 * 2**30)},
        "disks": [{"path": path, "total": total, "used": total - free, "free": free} for path in disk_paths],
        "soc_temperature_c": 52.7,
        "throttled": {"raw": "0x0", "now": [], "since_boot": []},
    }


def time_state() -> list[str]:
    """Fake mode's stand-in for timedatectl show, in FakeClock's starting time zone."""
    zone = FakeClock().timezone
    now = datetime.now(ZoneInfo(zone)).strftime("%a %Y-%m-%d %H:%M:%S %Z")
    return [
        f"Timezone={zone}",
        "LocalRTC=no",
        "CanNTP=yes",
        "NTP=yes",
        "NTPSynchronized=yes",
        f"TimeUSec={now}",
        f"RTCTimeUSec={now}",
    ]


class FakeClock:
    """Fake mode's stand-in for the timedate adapter, kept in memory so the Date and time page sees its own changes.
    NTP starts on and synchronized; the time is the laptop's, shown in the fake time zone; nothing is set."""

    TIMEZONES = [
        "America/Los_Angeles",
        "America/New_York",
        "Asia/Tokyo",
        "Australia/Sydney",
        "Etc/UTC",
        "Europe/Berlin",
        "Europe/London",
        "Pacific/Auckland",
    ]

    def __init__(self):
        self.timezone = "America/Los_Angeles"  # with FakeNetwork.country, gives the Location page's map a region
        self.ntp = True

    def show(self) -> TimeState:
        try:
            now = datetime.now(ZoneInfo(self.timezone))
        except ZoneInfoNotFoundError:  # a laptop without the tz database
            now = datetime.now().astimezone()
        return TimeState(
            device_time=now.isoformat(timespec="seconds"),
            timezone=self.timezone,
            ntp=Ntp(enabled=self.ntp, synchronized=self.ntp, available=True),
            rtc_time=None,
        )

    def now(self) -> datetime:
        return datetime.now().astimezone()

    def list_timezones(self) -> list[str]:
        return list(self.TIMEZONES)

    def set_timezone(self, name: str) -> CommandResult:
        self.timezone = name
        return CommandResult(0, "", "", False)

    def set_ntp(self, enabled: bool) -> CommandResult:
        self.ntp = enabled
        return CommandResult(0, "", "", False)

    def set_time(self, when: datetime) -> CommandResult:
        return CommandResult(0, "", "", False)


class FakeNetwork:
    """Fake mode's hotspot, kept in memory so the Network page sees its own changes. `hotspot` is what GET /network
    shows (it starts on and secured); the password is kept apart and never part of that answer."""

    def __init__(self):
        self.hotspot = {
            "enabled": True,
            "active": True,
            "name": "TM-AB12",
            "hidden": False,
            "security": "wpa2",
            "address": "10.42.0.1",
        }
        self.password: str | None = "ABCD-EFGH-JKLM"
        self.country = "US"  # the Wi-Fi country
        self.saved: list[dict] = [
            {
                "uuid": "11111111-1111-4111-8111-111111111111", "name": "Home", "in_use": False, "automatic": True,
                "hidden": False, "in_range": True, "could_not_join": False,
            },
            {
                "uuid": "22222222-2222-4222-8222-222222222222", "name": "Depot", "in_use": False, "automatic": True,
                "hidden": False, "in_range": False, "could_not_join": False,
            },
        ]
        self.nearby: list[dict] = [
            {"name": "Home", "signal": 82, "security": "password"},
            {"name": "Cafe", "signal": 64, "security": "password"},
            {"name": "Guest", "signal": 41, "security": "open"},
            {"name": "Office", "signal": 30, "security": "password"},
            {"name": "Neighbour", "signal": 18, "security": "wpa3"},
        ]
        self.scanned: float | None = None  # time.monotonic() of the last scan
        self.join: dict | None = None  # the join job's state file, as tm-job-network-join writes it

    def apply(self, change: dict) -> None:
        """Set what a job request names: for the hotspot, enabled, name, hidden, and password; for the saved Wi-Fi
        networks, an `action` of scan, forget, or order; for a join, switch-now or cancel."""
        action = change.get("action")
        if action == "switch-now":
            self.switch()
        elif action == "cancel":
            self.cancel()
        elif action == "scan":
            self.scanned = time.monotonic()
        elif action == "forget":
            self.saved = [n for n in self.saved if n["uuid"] != change["uuid"]]
        elif action == "order":
            rank = {uuid: i for i, uuid in enumerate(change["uuids"])}
            automatic = sorted((n for n in self.saved if n["uuid"] in rank), key=lambda n: rank[n["uuid"]])
            self.saved = automatic + [n for n in self.saved if n["uuid"] not in rank]
        if "enabled" in change:
            self.hotspot["enabled"] = self.hotspot["active"] = change["enabled"]
        if "name" in change:
            self.hotspot["name"] = change["name"]
        if "hidden" in change:
            self.hotspot["hidden"] = change["hidden"]
        if "password" in change:
            self.password = change["password"]
            self.hotspot["security"] = "wpa2"

    COUNTDOWN = 300  # seconds

    def start_join(self, name: str, password: str | None, saved: bool) -> None:
        """A join to `name`: the password `wrong-password` ends as failed (not_joined) and `no-address-pass` as failed
        (no_address); anything else passes the test and counts down. No password is kept."""
        before = "tm-hotspot" if self.hotspot["active"] else next((n["name"] for n in self.saved if n["in_use"]), None)
        uuid = next((n["uuid"] for n in self.saved if n["name"] == name), None) if saved else None
        self.join = {
            "stage": "countdown", "ssid": name, "uuid": uuid, "saved": saved, "before": before, "joined": True,
            "reason": None, "address": "192.168.1.80", "internet": "reachable",
            "switch_monotonic": time.monotonic() + self.COUNTDOWN, "finished_at": None,
        }
        reason = {"wrong-password": "not_joined", "no-address-pass": "no_address"}.get(password)
        if reason is not None:
            self.join.update(
                stage="failed", joined=False, reason=reason, address=None, internet=None, switch_monotonic=None,
                finished_at=self._now(),
            )

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def read_join(self) -> dict | None:
        """The join's state; a countdown that has run out has switched."""
        join = self.join
        if join is not None and join["stage"] == "countdown" and time.monotonic() >= join["switch_monotonic"]:
            self.switch()
        return self.join

    def switch(self) -> None:
        """Switch now: the network is saved, first in the order and in use, and the hotspot is down."""
        join = self.join
        if join is None or join["stage"] != "countdown":
            return
        name = join["ssid"]
        known = next((n for n in self.saved if n["name"] == name), None)
        if known is None:
            known = {
                "uuid": str(uuid_module.uuid4()), "name": name, "in_use": False, "automatic": True,
                "hidden": False, "in_range": True, "could_not_join": False,
            }
        for n in self.saved:
            n["in_use"] = False
        known.update(in_use=True, in_range=True, could_not_join=False)
        self.saved = [known] + [n for n in self.saved if n is not known]
        self.hotspot["active"] = False
        join.update(stage="joined", saved=True, uuid=known["uuid"], switch_monotonic=None, finished_at=self._now())

    def cancel(self) -> None:
        """Cancel a countdown (the result stays to be dismissed), or dismiss a finished join."""
        if self.join is not None and self.join["stage"] == "countdown":
            self.join.update(stage="cancelled", switch_monotonic=None, finished_at=self._now())
        else:
            self.join = None


class FakeUpdate:
    """Fake mode's Software update: a check that offers 0.8.1 on stable and a commit 12 ahead on development, and a run
    that moves one stage every STEP seconds by the wall clock. A stable run ends ok; a development run fails in the
    images stage with build_failed. Nothing is read from GitHub, the units, or the update folder."""

    STEP = 2.0
    STAGES = {
        "stable": ("fetch", "verify", "prepare", "images", "switch", "health", "cleanup"),
        "development": ("fetch", "verify", "prepare", "images"),
    }
    OFFERED = {"stable": "5" * 40, "development": "6" * 40}
    # The notes carry what a real release's can: the three headings, a list, a link, and raw HTML, which the page must
    # show as text.
    RELEASE_NOTES = (
        "## What's new\n\n- A page for **updates**\n- Notes are shown here\n\n"
        "## Before you update\n\nRead [the guide](https://github.com/example/traffic-monitor) first. "
        "<b>not bold</b>\n\n## Known issues\n\n- None yet\n"
    )

    def __init__(self, manifest):
        self.manifest = manifest
        self._clock = time.time  # tests replace it
        self.begun: dict | None = None  # run_id, channel, commit, tag, version, at

    def check(self, channel: str, now: datetime):
        from tm_control.modules.update.notes import Notes, PullRequest
        from tm_control.modules.update.offer import Offer

        stable = channel == "stable"
        site = "https://github.com/example/traffic-monitor"
        if stable:
            notes = Notes(kind="release", text=self.RELEASE_NOTES, changes=[], more=False,
                          url=f"{site}/releases/tag/v0.8.1")
        else:
            titles = ("Show what an update brings", "Fix the sign-in redirect", "Add a page of commits")
            compare = f"{site}/compare/{self.manifest.git.commit}...{self.OFFERED[channel]}"
            changes = [PullRequest(number=300 - n, title=t, url=f"{site}/pull/{300 - n}") for n, t in enumerate(titles)]
            notes = Notes(kind="changes", text="", changes=changes, more=True, url=compare)
        return Offer(
            channel=channel, relation="ahead", version="0.8.1" if stable else None, commit=self.OFFERED[channel],
            tag="v0.8.1" if stable else None, released_at="2026-11-20T10:00:00Z" if stable else None,
            ahead_by=None if stable else 12, notes=notes,
            checked_at=now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        )

    def checks(self):
        """The five rows a device probes, as an idle, healthy unit gives them."""
        rows = (
            ("update.internet", "Internet", "Connected."),
            ("update.space", "Free storage", "42.0 GB free. The update needs 8.0 GB."),
            ("update.power", "Power", "No under-voltage or throttling since the last boot."),
            ("update.clock", "Clock", f"Synchronized. Time zone {FakeClock().timezone}."),
            ("update.restart", "Restart waiting", "No restart is waiting."),
        )
        return [Check(id=id, title=title, status="ok", detail=detail) for id, title, detail in rows]

    def start(self, run_id: str, channel: str, commit: str, tag: str | None, offer) -> None:
        version = offer.version if offer is not None and offer.commit == commit else tag and tag[1:]
        self.begun = {"run_id": run_id, "channel": channel, "commit": commit, "tag": tag, "version": version,
                      "at": self._clock()}

    def _outcome(self) -> tuple[int, str]:
        """How many stages are done (the last may be running) and the run's status."""
        stages = self.STAGES[self.begun["channel"]]
        done = int((self._clock() - self.begun["at"]) // self.STEP)
        if self.begun["channel"] == "stable":
            return (len(stages), "ok") if done >= len(stages) else (done, "running")
        return (len(stages), "failed") if done >= len(stages) else (done, "running")

    def run(self):
        from tm_control.modules.update.run import Run, StageRow

        if self.begun is None:
            return None
        begun = self.begun
        stages = self.STAGES[begun["channel"]]
        done, status = self._outcome()
        shown = []
        for index, name in enumerate(stages[: min(done + 1, len(stages))]):
            started = _clock_iso(begun["at"] + index * self.STEP)
            finished = _clock_iso(begun["at"] + (index + 1) * self.STEP) if index < done else None
            shown.append(StageRow(id=name, started_at=started, finished_at=finished))
        ended = status != "running"
        return Run(
            status=status, readable=True, run_id=begun["run_id"], channel=begun["channel"],
            from_version=self.manifest.tm_version, from_commit=self.manifest.git.commit, to_version=begun["version"],
            to_commit=begun["commit"], to_tag=begun["tag"], stage=shown[-1].id,
            stages=shown, reason="build_failed" if status == "failed" else None,
            detail="frigate" if status == "failed" else None,  # a real detail is a short name, such as the image's
            finished_at=shown[-1].finished_at if ended else None,
        )

    def log_lines(self) -> list[str] | None:
        run = self.run()
        if run is None:
            return None
        lines = [f"fake: {row.id} {'done' if row.finished_at else 'started'}" for row in run.stages]
        if run.status == "failed":
            lines.append("fake: the images could not be built")
        return lines

    def state_text(self) -> str | None:
        run = self.run()
        return None if run is None else run.model_dump_json(indent=2)

    def log(self):
        from tm_control.modules.update.router import UpdateLog

        run = self.run()
        return UpdateLog(
            run_id=run.run_id if run else None,
            job=journal_tail("tm-job-update.service", 50) + journal_tail("tm-update-resume.service", 50),
            log=self.log_lines() or [],
        )


def _clock_iso(when: float) -> str:
    return datetime.fromtimestamp(when, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def journal_tail(unit: str, lines: int) -> list[str]:
    """Fake mode's stand-in for systemd.journal_tail: a few ordinary lines."""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() - 2 * 3600))
    return [
        f"{stamp} tm-fake systemd[1]: Starting {unit}...",
        f"{stamp} tm-fake systemd[1]: Started {unit}.",
    ][-lines:]


STEP_PRESETS = ("new", "done")  # TM_CONTROL_FAKE_STEPS's values; unset or empty: the fixture's mixed report


def status_preset(value: str | None) -> str | None:
    """TM_CONTROL_FAKE_STEPS as a preset name: unset or empty is None, "new" and "done" are themselves, anything else is
    refused."""
    if value and value not in STEP_PRESETS:
        raise ValueError("TM_CONTROL_FAKE_STEPS must be new or done.")
    return value or None


def status_groups(preset: str | None = None, path: Path = FAKE_STATUS) -> list[CheckGroup]:
    """Fake mode's check groups: the fixture's groups, which between them show every status and kind of fix. A preset
    ("new": a unit nobody has set up, "done": one with the six required steps done) lays its rows over the fixture's
    for those steps."""
    document = json.loads(path.read_text())
    over = {}
    if preset is not None:
        if preset not in STEP_PRESETS:
            raise ValueError("TM_CONTROL_FAKE_STEPS must be new or done.")
        over = document["presets"][preset]
    groups = [Group.model_validate(group) for group in document["groups"]]
    for group in groups:
        for check in group.checks:
            if check.id in over:
                row = over[check.id]
                fix = Fix.model_validate(row["fix"]) if row.get("fix") else None
                check.status, check.detail, check.fix = row["status"], row["detail"], fix
    return [CheckGroup(group.id, group.title, [_fixed_checks(group)]) for group in groups]


def _fixed_checks(group: Group):
    def checks(context):
        return [check.model_copy(deep=True) for check in group.checks]

    checks.__name__ = group.id
    return checks


def openapi_document() -> dict:
    """The app's OpenAPI document, from an app built in fake mode with throwaway state."""
    from tm_control.app import create_app  # here, like cli.py's imports, so `migrate` doesn't need FastAPI

    with tempfile.TemporaryDirectory(prefix="tm-control-openapi-") as tmp:
        root = Path(tmp)
        settings = Settings(
            state_dir=root / "state",
            runtime_dir=root / "run",
            secrets_dir=root / "secrets",
            manifest_path=FAKE_MANIFEST,
            host="127.0.0.1",
            port=0,
            fake=True,
            eula_path=EULA_PATH,
            setup_code_file=root / "setup-code",
        )
        return create_app(settings).openapi()


def _iso(when: float) -> str:
    """A Unix time as Node-RED writes one: UTC, milliseconds, a trailing Z."""
    moment = datetime.fromtimestamp(when, timezone.utc)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _heading_of(value) -> int | None:
    """A heading as the flows read one off a row or a correction's body: a whole number from 0 to 359 (40.0 is 40, as
    JavaScript can't tell them apart), anything else None."""
    from tm_control.modules.location.coordinates import valid_heading

    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return value if valid_heading(value) else None


class FakeNodeRed(NodeRed):
    """Fake mode's Node-RED: the /tm-internal/ endpoints over deployment rows kept in memory, and the deployment
    engine's rules (the flows' "deployment engine" function) run on them whenever config.yml changes.

    Like the watch node, it notices a change to the file by itself (on its next call), so reconcile's writes and hand
    edits are applied too; after_config_write applies one at once. It starts as Node-RED does, by running the engine
    once, so the seeded file's sensors have open rows with no survey id, which the engine adopts once the file names a
    survey. Events are never recorded: a survey's event count is always 0. Nothing is uploaded either: with the file's
    upload on, the status says the server accepted an upload a minute ago.
    """

    SCHEMA_VERSION = 2
    DATABASE_BYTES = 734_003_200  # 700 MiB: what the status says of the database file
    RECORDS_AFTER = 30.0  # seconds after which a camera's or a radar's open row counts as having recorded traffic
    RADAR_ANSWERS_AFTER = 3.0  # seconds after config.yml changes before the radars' answers show what it holds
    RADAR_MODES = ("late", "silent", "no_angles")  # TM_CONTROL_FAKE_RADAR's values; unset or empty: as a unit answers

    def __init__(self, config_path: Path, settings: Settings | None = None, radar: str | None = None):
        """`radar` is how the made-up radars answer: "late" keeps the answer they gave at the start and never answers
        a later change of the file, "silent" gives no answer at all, "no_angles" answers without the two angles.
        Anything else but unset or empty is refused."""
        if radar and radar not in self.RADAR_MODES:
            raise ValueError("TM_CONTROL_FAKE_RADAR must be late, silent, or no_angles.")
        super().__init__("fake")
        self.radar = radar or ""
        self.config_path = Path(config_path)
        self.settings = settings  # for the fake Frigate's detection switches; None: every camera's detection is on
        self.tracked_objects: list[dict] | None = [{"label": "car", "stationary": True}]  # what the fake Frigate tracks
        self.rows: list[dict] = []
        self.copies: dict[str, dict] = {}  # ticket -> the request a database copy was asked for
        self.old_flows = False  # True: flows from before the pictures, which ignore that key and answer 204
        self.flows_before_map = False  # True: flows from before the map part, which ignore that key and never say map
        self.setup: dict | None = None  # the last setup snapshot posted
        self._setup_received_at: str | None = None
        self._lock = threading.RLock()
        self._seen = None  # the file's (inode, size, mtime) when the engine last ran
        self._deployment = None  # config.yml's deployment keys as last read (the engine's global.config.deployment)
        self._upload = False  # config.yml's thingsboard.enabled as last read
        self._clock = time.time  # tests replace it; the radars' answers are timed by it
        self._radars: dict[str, tuple[bool, float, float]] = {}  # each radar's enabled and two keys, as last read
        self._radar_keys: dict = {}  # each radar's RadarKeys (the unit, two numbers, and commands), as last read
        self._radars_changed_at: float | None = None  # when the file last changed (None before the first read)
        self._radars_answered = True  # whether the radars have answered what the file held at that time
        self._radar_info: dict[str, dict | None] = {}  # what each radar answered last
        self._watch()

    # the watch node and the engine

    def _signature(self):
        try:
            found = self.config_path.stat()
        except OSError:
            return None
        return (found.st_ino, found.st_size, found.st_mtime_ns)

    def _watch(self, force: bool = False) -> None:
        with self._lock:
            signature = self._signature()
            if signature is not None and (force or signature != self._seen):
                self._seen = signature
                self._reload()

    def after_config_write(self) -> None:
        self._watch(force=True)

    def _reload(self) -> None:
        from tm_control.modules.location.config import ConfigError, NodeRedConfig

        try:
            config = NodeRedConfig(self.config_path)
        except ConfigError:
            return  # as init-config: a file that doesn't load leaves the previous config in place
        self._deployment = config.deployment()
        self._upload = config.upload().enabled
        self._engine(self._deployment, config.mountings(), config.listed_sensors())
        enabled, cosines = config.radars(), config.radar_cosines()
        self._radars = {name: (enabled[name], *cosines[name]) for name in enabled}
        self._radar_keys = config.radar_settings()
        first = self._radars_changed_at is None
        self._radars_changed_at = self._clock()
        self._radars_answered = False
        if first:  # a unit that is already running has been answered
            self._answer_radars(self._radars_changed_at)

    def _answer_radars(self, at: float) -> None:
        """The radars answer what the file holds: an enabled one with a made-up OPS243-A's answers, whose two angles
        are the file's keys; one that is off, or that the file no longer lists, with none. Never a serial number.
        The unit, slowest speed, and threshold are what the file's keys ask for (core.radar_settings.expected).
        In the "silent" mode none answers, and in "no_angles" the answer leaves the two angles out."""
        angles = self.radar != "no_angles"
        self._radar_info = {
            name: {
                "part_number": "OPS243-A", "firmware_version": "1.2.1",
                **({"cosine_inbound_deg": inbound, "cosine_outbound_deg": outbound} if angles else {}),
                "speed_unit": (asked := self._expected(name))[0], "sampling_rate": 20000,
                "speed_min": asked[1], "magnitude_min": asked[2],
                "answered_at": _iso(at),
            } if enabled and self.radar != "silent" else None
            for name, (enabled, inbound, outbound) in self._radars.items()
        }
        self._radars_answered = True

    def _expected(self, name: str) -> tuple:
        keys = self._radar_keys.get(name)
        return expected(*((keys.speed_unit, keys.speed_min, keys.magnitude_min) if keys else (None, None, None)))

    def set_radar_answer(self, name: str, info: dict | None) -> None:
        """A test hook: from now on the radar `name` answers `info` as given (None: no answer), whatever the file holds."""
        with self._lock:
            self._radar_info[name] = info
            self._radars_answered = True

    def _radar_report(self) -> dict:
        """Node-RED's `radars` of the status: every radar the file lists. After RADAR_ANSWERS_AFTER seconds the file
        stands unchanged, they answer what it holds; until then each answers what it answered last."""
        now = self._clock()
        if self._radars_changed_at is None:  # the file has never loaded
            return {}
        if (not self._radars_answered and self.radar != "late"
                and now - self._radars_changed_at >= self.RADAR_ANSWERS_AFTER):
            self._answer_radars(self._radars_changed_at + self.RADAR_ANSWERS_AFTER)
        return {
            name: {
                "enabled": enabled,
                "port_open": enabled,
                "last_reading_at": _iso(now - 2) if enabled else None,
                # an answer from before is kept while the file's change waits to be answered; one that is off has none
                "info": self._radar_info.get(name) if enabled else None,
            }
            for name, (enabled, _, _) in self._radars.items()
        }

    def _engine(self, place, sensors, listed) -> None:
        from tm_control.modules.location.coordinates import STORED_PLACES, stored as stored_point
        from tm_control.modules.location.mounting import AIM_FIELDS, FIELDS, RADAR_FIELDS

        now = int(time.time() * 1000)
        lat, lon = stored_point(place.lat, place.lon)
        # Every new row is at two places, or has no location at all.
        stored = {"lat": lat, "lon": lon, "location_precision": None if lat is None else STORED_PLACES}

        def insert(sensor, survey_id):
            row = {
                "id": f"{now}-{secrets.token_hex(4)}-d", "entryStartDateTime": now, "entryEndDateTime": None,
                **stored, "sensorType": sensor.sensor_type, "sensorName": sensor.sensor_name, "survey_id": survey_id,
                **{key: getattr(sensor, key) for key in FIELDS}, **{key: getattr(sensor, key) for key in AIM_FIELDS},
                "timezone": place.timezone,
            }
            self.rows.append(row)

        for sensor in sensors:
            open_rows = sorted(
                (row for row in self.rows if row["entryEndDateTime"] is None
                 and (row["sensorType"], row["sensorName"]) == (sensor.sensor_type, sensor.sensor_name)),
                key=lambda row: row["entryStartDateTime"], reverse=True,
            )
            want_survey = place.survey_id
            for older in open_rows[1:]:  # 1. one open row per sensor
                older["entryEndDateTime"] = now
            row = open_rows[0] if open_rows else None
            if row is None:  # 2. no open row
                insert(sensor, want_survey)
                continue
            # the heading as the engine reads a row's, the other four and the angle into the road as the row has them
            # (none for a row from before); the street and the tick are healed in place, never compared
            same_mounting = _heading_of(row.get("heading_deg")) == sensor.heading_deg and all(
                row.get(key) == getattr(sensor, key) for key in (*FIELDS[1:], *RADAR_FIELDS)
            )
            healed = {key: getattr(sensor, key) for key in AIM_FIELDS if key not in RADAR_FIELDS}
            if want_survey is not None and row["survey_id"] is None and same_mounting:  # 4. adopt, at the file's zone
                row.update(stored, survey_id=want_survey, timezone=place.timezone, **healed)
            elif want_survey is not None and (row["survey_id"] != want_survey or not same_mounting):  # 5. new
                row["entryEndDateTime"] = now
                insert(sensor, want_survey)
            else:  # 3 and 6: kept, and the zone is the file's (under no survey, the row's own), written in place: a
                # zone never starts or ends a deployment, and nor does a change of the street or the tick
                if want_survey is not None:
                    row.update(healed)  # under no survey a row keeps its own street, as it keeps its zone
                    row["timezone"] = place.timezone

        if listed is not None:  # 7. a sensor the file no longer lists, on or off, ends its deployment
            for row in self.rows:
                if row["entryEndDateTime"] is None and (row["sensorType"], row["sensorName"]) not in listed:
                    row["entryEndDateTime"] = now

    # the endpoints

    @staticmethod
    def _check_survey(survey_id) -> None:
        from tm_control.modules.location.coordinates import SURVEY_ID

        if not isinstance(survey_id, str) or not SURVEY_ID.fullmatch(survey_id):
            raise NodeRedError("bad_request", 400)

    def tracked(self, camera: str) -> list[dict] | None:
        """What the fake Frigate is tracking: tracked_objects (a copy), or None, as Node-RED answers a camera whose
        detection is off, when the fake detection switch of the entry's Frigate camera is off."""
        if self.settings is not None:
            from tm_control.modules.location.config import ConfigError, NodeRedConfig

            try:
                entries = NodeRedConfig(self.config_path).cameras()
            except ConfigError:
                entries = []
            entry = next((one for one in entries if one.name == camera), None)
            if entry is not None and _detect_switches(self.settings).get(entry.frigate_camera) is False:
                return None
        return None if self.tracked_objects is None else copy.deepcopy(self.tracked_objects)

    def post_setup(self, body: dict) -> list[str]:
        """Keep the body and answer the keys of the cameras whose posted facts differ from the last post's, sorted;
        [] for the first post, and for a body with no cameras (an incomplete snapshot)."""
        with self._lock:
            before = self.setup
            self.setup = body
            self._setup_received_at = _iso(time.time())
        cameras = body.get("cameras")
        if before is None or not isinstance(cameras, dict):
            return []
        earlier = before.get("cameras")
        earlier = earlier if isinstance(earlier, dict) else {}
        return sorted(key for key, facts in cameras.items() if key not in earlier or earlier[key] != facts)

    def report(self) -> dict:
        self._watch()
        place = self._deployment
        with self._lock:
            setup = None
            if self.setup is not None:
                complete = self.setup.get("complete") is True
                setup = {"received_at": self._setup_received_at, "complete": complete, "changed_at": None}
        return {
            "status": "ok",
            "schema_version": self.SCHEMA_VERSION,
            "database_bytes": self.DATABASE_BYTES,
            "config": {"loaded_at": None, "errors": []},
            "deployment": {"survey_id": place.survey_id if place else None},
            # With the upload on, the server accepted an upload a minute ago; nothing is ever sent.
            "upload": {
                "enabled": self._upload,
                "last_ok_at": _iso(time.time() - 60) if self._upload else None,
                "last_failure_at": None,
                "last_failure": None,
            },
            "setup": setup,
            "radars": self._radar_report(),
        }

    def deployments(self, survey_id: str) -> list[dict]:
        self._check_survey(survey_id)
        self._watch()
        with self._lock:
            found = [dict(row) for row in self.rows if row["survey_id"] == survey_id]
        return sorted(found, key=lambda row: row["entryStartDateTime"])

    def usage(self) -> list[dict]:
        self._watch()
        groups: dict = {}
        with self._lock:
            for row in self.rows:
                groups.setdefault(row["survey_id"], []).append(row)
        answer = []
        for survey_id in sorted(groups, key=lambda key: (key is not None, key or "")):  # NULL first, as SQLite
            rows = groups[survey_id]
            ends = [row["entryEndDateTime"] for row in rows if row["entryEndDateTime"] is not None]
            answer.append({
                "survey_id": survey_id,
                "first_start": min(row["entryStartDateTime"] for row in rows),
                "last_end": max(ends) if ends else None,
                "open_count": sum(row["entryEndDateTime"] is None for row in rows),
                "deployment_count": len(rows),
            })
        return answer

    def events(self, survey_id: str) -> dict:
        self._check_survey(survey_id)
        return {"survey_id": survey_id, "event_count": 0, "first_event": None, "last_event": None}

    def correct_location(self, survey_id: str, lat: float, lon: float) -> None:
        from tm_control.modules.location.coordinates import round_half_away

        self._check_survey(survey_id)
        for value, limit in ((lat, 90), (lon, 180)):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                    or abs(value) > limit:
                raise NodeRedError("bad_request", 400)
        self._watch()
        with self._lock:
            for row in self.rows:
                if row["survey_id"] == survey_id and row["location_precision"] is not None:
                    digits = row["location_precision"]
                    row.update(lat=round_half_away(lat, digits), lon=round_half_away(lon, digits))

    def set_timezone(self, survey_id: str, name) -> None:
        """What the flows' validator refuses is refused (a bad id, a zone that isn't trimmed text of a zone's shape, a
        missing key can't happen here); the zone is stored trimmed. Every row of the survey takes it, ended ones too."""
        from tm_control.modules.location.zones import read_zone

        self._check_survey(survey_id)
        zone = None
        if name is not None:
            zone = read_zone(name)
            if zone is None:
                raise NodeRedError("bad_request", 400)
        self._watch()
        with self._lock:
            for row in self.rows:
                if row["survey_id"] == survey_id:
                    row["timezone"] = zone

    def keep_copy(self, ticket: str, request: dict) -> CopyTaken:
        """What the flows' "tm-internal: validate database copy" refuses is refused, naming nothing: a ticket that
        isn't 32 lowercase hex characters, `pictures` that is present and isn't 32 lowercase hex characters (a null
        too), a location that isn't none, approximate, or exact, rounded_rows that isn't
        what the location takes, or places that aren't a list of the right length of a survey id and finite
        coordinates in range (and for approximate a whole radius from 1 to 5000), each survey id once, and a `map`
        that is present and isn't the public map's choices as the flows take them (see _map_part). A request is kept
        as the flows keep it: each place with its own keys only, `pictures` and `map` (None when absent). The answer
        says which of the two the request had, as the flows answer. With `flows_before_map` set the map key is
        ignored and the answer never says map; with `old_flows` set both keys are, as flows from before the pictures
        give."""
        from tm_control.modules.location.coordinates import SURVEY_ID

        def whole(value) -> bool:  # JavaScript can't tell 340.0 from 340
            return not isinstance(value, bool) and (isinstance(value, int) or (isinstance(value, float)
                                                                                 and value.is_integer()))

        def number(value, limit) -> bool:
            return (not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)
                    and -limit <= value <= limit)

        kinds = {"none": (0, 0, (False,)), "approximate": (0, 10000, (True, False)), "exact": (1, 10000, (True,))}
        body = request if isinstance(request, Mapping) else {}
        location, rounded_rows, places = body.get("location"), body.get("rounded_rows"), body.get("places")
        if not isinstance(ticket, str) or not re.fullmatch(r"[0-9a-f]{32}", ticket):
            raise NodeRedError("bad_request", 400)
        if not isinstance(location, str) or location not in kinds:
            raise NodeRedError("bad_request", 400)
        fewest, most, allowed = kinds[location]
        if not any(rounded_rows is value for value in allowed):
            raise NodeRedError("bad_request", 400)
        if not isinstance(places, list) or not fewest <= len(places) <= most:
            raise NodeRedError("bad_request", 400)
        pictures = None if self.old_flows else body.get("pictures")  # older flows never look at the key
        if not self.old_flows and "pictures" in body and (
                not isinstance(pictures, str) or not re.fullmatch(r"[0-9a-f]{32}", pictures)):
            raise NodeRedError("bad_request", 400)
        map_part = None
        if not self.old_flows and not self.flows_before_map and "map" in body:  # older flows never look at the key
            map_part = self._map_part(body["map"], location)
        kept, seen = [], set()
        for place in places:
            if (not isinstance(place, Mapping) or not isinstance(place.get("survey_id"), str)
                    or not SURVEY_ID.fullmatch(place["survey_id"]) or place["survey_id"] in seen
                    or not number(place.get("lat"), 90) or not number(place.get("lon"), 180)):
                raise NodeRedError("bad_request", 400)
            one = {"survey_id": place["survey_id"], "lat": place["lat"], "lon": place["lon"]}
            if location == "approximate":
                radius = place.get("radius_m")
                if not whole(radius) or not 1 <= radius <= 5000:
                    raise NodeRedError("bad_request", 400)
                one["radius_m"] = int(radius)
            seen.add(place["survey_id"])
            kept.append(one)
        self.copies[ticket] = {"location": location, "rounded_rows": rounded_rows, "places": kept,
                               "pictures": pictures, "map": map_part}
        return CopyTaken(pictures=pictures is not None, map=map_part is not None)

    @staticmethod
    def _map_part(part, location: str) -> dict:
        """The public map's choices as the flows' validator takes them, or a 400: only for a copy with a location; a
        consent whose target is maintainer or own, whose location is the copy's, whose public_map is a boolean, and
        whose notice_version is None or a short version name; at most 200 places, none while public_map is false,
        each a survey id (once), a mode of area or block (no block in an approximate copy), a finite lat and lon in
        range, and a whole radius from 1 to 5000. Only the listed keys are kept."""
        from tm_control.modules.location.coordinates import SURVEY_ID

        def number(value, limit) -> bool:
            return (not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)
                    and -limit <= value <= limit)

        def whole(value) -> bool:  # JavaScript can't tell 340.0 from 340
            return not isinstance(value, bool) and (isinstance(value, int) or (isinstance(value, float)
                                                                                 and value.is_integer()))

        if location == "none" or not isinstance(part, Mapping):
            raise NodeRedError("bad_request", 400)
        consent, places = part.get("consent"), part.get("places")
        if not isinstance(consent, Mapping) or not isinstance(places, list):
            raise NodeRedError("bad_request", 400)
        target, notice = consent.get("target"), consent.get("notice_version")
        if ("notice_version" not in consent  # the flows refuse a consent without the key: undefined isn't null
                or not isinstance(target, str) or target not in ("maintainer", "own")
                or not isinstance(consent.get("location"), str) or consent["location"] != location
                or not isinstance(consent.get("public_map"), bool)
                or (notice is not None and (not isinstance(notice, str)
                                            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}", notice)))):
            raise NodeRedError("bad_request", 400)
        if len(places) > 200 or (places and consent["public_map"] is not True):
            raise NodeRedError("bad_request", 400)
        kept, seen = [], set()
        for place in places:
            if (not isinstance(place, Mapping) or not isinstance(place.get("survey_id"), str)
                    or not SURVEY_ID.fullmatch(place["survey_id"]) or place["survey_id"] in seen
                    or not isinstance(place.get("mode"), str) or place["mode"] not in ("area", "block")
                    or (place["mode"] == "block" and location == "approximate")
                    or not number(place.get("lat"), 90) or not number(place.get("lon"), 180)
                    or not whole(place.get("radius_m")) or not 1 <= place["radius_m"] <= 5000):
                raise NodeRedError("bad_request", 400)
            seen.add(place["survey_id"])
            kept.append({"survey_id": place["survey_id"], "mode": place["mode"], "lat": place["lat"],
                         "lon": place["lon"], "radius_m": int(place["radius_m"])})
        return {"consent": {"target": target, "location": location, "public_map": consent["public_map"],
                            "notice_version": notice},
                "places": kept}

    def correct_heading(self, deployment_id: str, heading_deg) -> None:
        from tm_control.modules.location.coordinates import DEPLOYMENT_ID

        heading = _heading_of(heading_deg)
        if not isinstance(deployment_id, str) or not DEPLOYMENT_ID.fullmatch(deployment_id) \
                or (heading_deg is not None and heading is None):
            raise NodeRedError("bad_request", 400)
        self._watch()
        with self._lock:
            for row in self.rows:
                if row["id"] == deployment_id:
                    row["heading_deg"] = heading

    def correct_mounting(self, deployment_id: str, values: Mapping) -> None:
        """What the flows' validator refuses is refused: a body without all six keys (the five and road_angle_deg), a
        heading that isn't a whole number from 0 to 359, a number outside its limits once rounded (the limits are
        mounting.py's; the angle's are one decimal, 0 to 89, a number and not a string), a mount that isn't a key. A
        number is stored rounded."""
        from tm_control.modules.location.coordinates import DEPLOYMENT_ID, round_half_away
        from tm_control.modules.location.mounting import FIELDS, read

        if not isinstance(deployment_id, str) or not DEPLOYMENT_ID.fullmatch(deployment_id) \
                or not isinstance(values, Mapping) or any(key not in values for key in (*FIELDS, "road_angle_deg")):
            raise NodeRedError("bad_request", 400)
        settled = read("", "", values)
        found = {"heading_deg": _heading_of(values["heading_deg"])}
        found.update({key: getattr(settled, key) for key in FIELDS[1:]})
        if any(values[key] is not None and found[key] is None for key in FIELDS):
            raise NodeRedError("bad_request", 400)
        angle = values["road_angle_deg"]  # one decimal, then 0 to 89; a number only, never a string
        if angle is not None:
            if isinstance(angle, bool) or not isinstance(angle, (int, float)) or not math.isfinite(angle):
                raise NodeRedError("bad_request", 400)
            angle = round_half_away(angle, 1) + 0.0  # + 0.0 turns a -0.0 into 0.0
            if not 0 <= angle <= 89:
                raise NodeRedError("bad_request", 400)
        found["road_angle_deg"] = angle
        self._watch()
        with self._lock:
            for row in self.rows:
                if row["id"] == deployment_id:
                    row.update(found)

    def recorded(self, survey_id: str) -> dict[str, bool | None]:
        """Each open deployment of the survey: True once it has been open RECORDS_AFTER seconds, for a camera or a radar
        (no event or reading is ever kept here, so age stands in for traffic); None for any other sensor."""
        self._check_survey(survey_id)
        self._watch()
        now = time.time()
        with self._lock:
            return {
                row["id"]: now - row["entryStartDateTime"] / 1000 >= self.RECORDS_AFTER
                if row["sensorType"] in ("cameras", "radars") else None
                for row in self.rows
                if row["survey_id"] == survey_id and row["entryEndDateTime"] is None
            }

    def counted(self, survey_id: str) -> dict[str, bool]:
        """Each camera with an open deployment at the survey: True once a row of it has been open RECORDS_AFTER
        seconds, as recorded() does it (no event is ever kept here, so age stands in for a first count)."""
        self._check_survey(survey_id)
        self._watch()
        now = time.time()
        found: dict[str, bool] = {}
        with self._lock:
            for row in self.rows:
                if row["survey_id"] == survey_id and row["entryEndDateTime"] is None and row["sensorType"] == "cameras":
                    old = now - row["entryStartDateTime"] / 1000 >= self.RECORDS_AFTER
                    found[row["sensorName"]] = found.get(row["sensorName"], False) or old
        return found
