"""The one comparison of Frigate's cameras with config.yml's sensors.cameras entries, for the Cameras page and for the
Status checks, so the two can't disagree.

Frigate's cameras are read from its running config, which carries the switches in Frigate's live view as they are now:
"off" is `enabled: false` there, and `detect` is whether Frigate detects objects on the camera. A Frigate camera that is
off and that no entry points at is left out: it gives no events, so there is nothing to pair. A Frigate that doesn't
answer, or runs in safe mode with no cameras, gives no cameras (None), and then nothing can be said about an entry:
every one is "unknown", never "absent".
"""

import re
from typing import Literal

from pydantic import BaseModel

from tm_control import fake
from tm_control.adapters import frigate
from tm_control.adapters.nodered import NodeRedError
from tm_control.modules.apps import probes, setup
from tm_control.modules.apps.contracts import ZONES
from tm_control.modules.apps.name_check import check_name
from tm_control.modules.cameras.names import is_neutral
from tm_control.modules.cameras.zones import zones_hash
from tm_control.modules.location.config import CameraEntry
from tm_control.modules.location.places import Places
from tm_control.modules.location.setup_marks import ZoneNotes


class CameraIssue(BaseModel):
    """Something the Status page's camera checks report about this row, as the check rates it. The page words it."""

    level: Literal["error", "warn"]
    code: Literal[
        "not_paired",  # a Frigate camera that is on, detecting, and that no entry points at: its events are dropped
        "duplicate",  # an entry pointing at the same Frigate camera as an earlier one: it is unused
        "gone",  # an enabled entry whose Frigate camera Frigate doesn't have
        "camera_off",  # an enabled entry whose Frigate camera is turned off there
        "capture_off",  # Frigate detects objects on the camera, and the entry's Database capture is off
        "detect_off",  # the entry captures, and Frigate's detection is off for the camera
        "zones",  # a captured camera lacks one of ZONES in Frigate, or has it turned off (zones_missing, zones_off)
        "radar",  # a captured camera's camera_radar isn't an enabled radar under sensors.radars
        "zone_names",  # a captured camera has a zone that is on whose name looks like an address or a person's name
    ]


class ZoneName(BaseModel):
    """One of a camera's zones other than the four the flows read, saved by its key with every event that enters it."""

    name: str  # the zone's key in Frigate (its ID), which is what an event saves
    check: Literal["unknown_word", "pattern"] | None  # check_name's answer; None too for a key Frigate made up
    friendly_name: str | None  # Frigate's name for a zone whose key Frigate made up from it; None for every other


class CameraRow(BaseModel):
    name: str | None  # the sensors.cameras key; None for a Frigate camera no entry points at
    frigate_camera: str
    in_frigate: Literal["on", "off", "absent", "unknown"]  # "unknown" while Frigate is down or in safe mode
    detect: bool | None  # Frigate detects objects on it now: on, with detect.enabled; None when that can't be read
    neutral: bool | None  # is_neutral(name); None when name is None
    duplicate_of: str | None  # the earlier key that names the same Frigate camera
    enabled: bool | None  # the entry's enabled; None for a Frigate camera no entry points at
    camera_radar: str | None
    plate_recognizer: bool | None
    intersection: bool | None  # config.yml records the camera's view as an intersection; None as name
    zones_missing: list[str] | None  # of ZONES; None when the camera isn't in Frigate
    zones_off: list[str] | None  # of ZONES, there but turned off (Frigate 0.18's zone enabled); None as zones_missing
    zone_names: list[ZoneName] | None  # the other zones that are on, in Frigate's order; None as zones_missing
    issues: list[CameraIssue] = []  # what the camera checks report about this row; none while it is in step
    # A recorded camera's zones: as they were when the place was set up and nobody has said they fit, changed since,
    # or said to fit. None for a camera that isn't recorded, while it isn't known yet (the Zones check's rule), and
    # while one of the four zones is missing or turned off (the row's zones issue says so, and outranks this).
    zones_note: Literal["untouched", "changed", "fits"] | None = None


class CameraRadar(BaseModel):
    name: str
    in_config: bool  # has an entry under sensors.radars
    enabled: bool
    port_open: bool | None  # Node-RED's reading; None when it didn't say


class CamerasState(BaseModel):
    frigate: Literal["ok", "down", "safe_mode"]
    plates: bool  # the Plate Recognizer add-on is installed
    rows: list[CameraRow]
    radars: list[CameraRadar]  # the unit's radars, in the order of node-red-tm.env


def _zones_missing(camera: dict) -> list[str]:
    zones = probes.mapping(camera.get("zones"))
    return [zone for zone in ZONES if zone not in zones]


def _zones_off(camera: dict) -> list[str]:
    """The zones Frigate has but has turned off, in its config or from the live view: an event never enters one."""
    zones = probes.mapping(camera.get("zones"))
    return [zone for zone in ZONES if zone in zones and probes.mapping(zones[zone]).get("enabled") is False]


# The key Frigate's zone editor makes up when the typed name, lower-cased with "_" for spaces, has a character it
# can't use in a key: "zone_" and 8 hex characters of a hash of the name, the first turned into "a" when it is a
# digit, so always a letter. It says nothing about the place.
_MADE_UP = re.compile(r"zone_[a-f][0-9a-f]{7}")


def _zone_name(key: str, value: object) -> ZoneName:
    friendly_name = probes.mapping(value).get("friendly_name")
    if _MADE_UP.fullmatch(key) and isinstance(friendly_name, str) and friendly_name and friendly_name != key:
        return ZoneName(name=key, check=None, friendly_name=friendly_name)
    return ZoneName(name=key, check=check_name(key), friendly_name=None)


def _zone_names(camera: dict) -> list[ZoneName]:
    """The camera's other zones that are on, with what the name check found. A zone that is off is left out: Frigate
    ignores it, so its name reaches no event. A key Frigate made up isn't checked, and carries Frigate's name so the
    page can show which zone it is."""
    zones = probes.mapping(camera.get("zones"))
    return [
        _zone_name(str(zone), value)
        for zone, value in zones.items()
        if zone not in ZONES and probes.mapping(value).get("enabled") is not False
    ]


def _in_frigate(camera: dict | None) -> Literal["on", "off", "absent"]:
    if camera is None:
        return "absent"
    return "off" if camera.get("enabled") is False else "on"


def _detect(camera: dict | None) -> bool | None:
    if camera is None:
        return None
    if camera.get("enabled") is False:
        return False
    enabled = probes.mapping(camera.get("detect")).get("enabled")
    return enabled if isinstance(enabled, bool) else None


def _issues(row: CameraRow, radars: dict[str, bool] | None) -> list[CameraIssue]:
    """The row's problems, by the rules of the config.cameras, config.zones, config.zone_names, and config.radars
    checks, which read them from here so that the page and the Status page can't disagree."""

    def issue(level, code):
        return CameraIssue(level=level, code=code)

    if row.name is None:
        # with Frigate's detection off, nothing is detected, so nothing is dropped
        return [issue("error", "not_paired")] if row.in_frigate == "on" and row.detect is not False else []
    found = []
    if row.duplicate_of is not None:
        found.append(issue("error", "duplicate"))
    elif row.in_frigate == "on" and not row.enabled:
        if row.detect is not False:  # with detection off too, nothing is detected, so nothing is dropped
            found.append(issue("warn", "capture_off"))
    elif row.in_frigate == "on" and row.detect is False:
        found.append(issue("warn", "detect_off"))
    elif row.enabled and row.in_frigate in ("absent", "off"):
        found.append(issue("warn", "gone" if row.in_frigate == "absent" else "camera_off"))
    if row.enabled and row.in_frigate == "on" and row.duplicate_of is None and (row.zones_missing or row.zones_off):
        found.append(issue("warn", "zones"))
    if row.enabled and row.in_frigate == "on" and row.duplicate_of is None and row.zone_names and any(
        zone.check == "pattern" for zone in row.zone_names
    ):
        found.append(issue("warn", "zone_names"))
    if row.enabled and row.camera_radar and radars is not None and radars.get(row.camera_radar) is not True:
        found.append(issue("warn", "radar"))
    return found


def compare(
    entries: list[CameraEntry], frigate_cameras: dict[str, dict] | None, radars: dict[str, bool] | None = None
) -> list[CameraRow]:
    """A row for each entry in file order, then one for each Frigate camera that is on and that no entry points at, in
    Frigate's order. frigate_cameras is Frigate's config `cameras` by name, or None when Frigate gave none to
    compare. radars is sensors.radars' enabled by name; None leaves out the radar issue."""
    known = frigate_cameras is not None
    cameras = {str(name): probes.mapping(camera) for name, camera in (frigate_cameras or {}).items()}
    rows, first_for = [], {}
    for entry in entries:
        camera = cameras.get(entry.frigate_camera)
        rows.append(CameraRow(
            name=entry.name,
            frigate_camera=entry.frigate_camera,
            in_frigate=_in_frigate(camera) if known else "unknown",
            detect=_detect(camera),
            neutral=is_neutral(entry.name),
            duplicate_of=first_for.get(entry.frigate_camera),
            enabled=entry.enabled,
            camera_radar=entry.camera_radar,
            plate_recognizer=entry.plate_recognizer,
            intersection=entry.intersection,
            zones_missing=_zones_missing(camera) if camera is not None else None,
            zones_off=_zones_off(camera) if camera is not None else None,
            zone_names=_zone_names(camera) if camera is not None else None,
        ))
        first_for.setdefault(entry.frigate_camera, entry.name)
        rows[-1].issues = _issues(rows[-1], radars)
    for name, camera in cameras.items():
        if name not in first_for and _in_frigate(camera) == "on":
            rows.append(CameraRow(
                name=None,
                frigate_camera=name,
                in_frigate="on",
                detect=_detect(camera),
                neutral=None,
                duplicate_of=None,
                enabled=None,
                camera_radar=None,
                plate_recognizer=None,
                intersection=None,
                zones_missing=_zones_missing(camera),
                zones_off=_zones_off(camera),
                zone_names=_zone_names(camera),
            ))
            rows[-1].issues = _issues(rows[-1], radars)
    return rows


def frigate_now(app_state) -> tuple[Literal["ok", "down", "safe_mode"], dict | None]:
    """("ok", Frigate's cameras) when Frigate answers with a usable config, else ("down" or "safe_mode", None)."""
    settings = app_state.settings
    config = fake.frigate_answer(settings)[0] if settings.fake else frigate.config()
    if config is None:
        return "down", None
    if probes.frigate_safe_mode(config):
        return "safe_mode", None
    return "ok", probes.mapping(config.get("cameras"))


def _counted(app_state) -> dict[str, bool] | None:
    """Node-RED's answer to which cameras have counted at the place in use; None with no place in use or no answer."""
    place = Places(app_state.state).in_use()
    if place is None:
        return None
    try:
        return app_state.nodered.counted(place.id)
    except NodeRedError:
        return None


def fill_zones_notes(app_state, rows: list[CameraRow], cameras: dict[str, dict] | None) -> None:
    """Settle each recorded camera's zones note against Frigate's running config, as the Zones check does, and put it
    on the camera's row. Nothing is read or written while Frigate gives no cameras or no camera is recorded. A row
    with a zone missing or turned off has its note taken like any other, and carries none: its zones issue says what
    is wrong, and putting the zone right then reads as zones that changed."""
    recorded = setup.recorded(rows)
    if cameras is None or not recorded:
        return
    hashes = {row.name: zones_hash(probes.mapping(cameras.get(row.frigate_camera))) for row in recorded}
    notes = ZoneNotes(app_state.state).settle(hashes, _counted(app_state))
    for row in recorded:
        note = notes[row.name]
        faulty = any(issue.code == "zones" for issue in row.issues)
        row.zones_note = None if note == "pending" or faulty else note
