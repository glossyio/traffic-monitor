"""/api/v1/surveys: the Location page's places, for admins only.

GET lists the places (after reconcile.ensure has brought the store and config.yml into step). An admin can plan a
place (POST), edit or delete one, deploy one (write it and its sensors' headings into Node-RED's config.yml, then wait
for Node-RED to start the deployments), correct a used place's location or one deployment's heading, set or clear a
place's time zone, read and save how each sensor is mounted at the place in use (asking "Did the unit move or turn?"
when it matters, and for a radar its aim, the two cosine angles it is sent (inbound: traffic coming toward the unit,
the radar's `^/+`; outbound: going away from it, `^/-`), and waiting for it to confirm them), export
the places with their exact coordinates and zones, set what one place shows on the public map (`PUT /{id}/map`: the
sharing: block's list first, then the place, then an audit row), and import planned places from CSV. (The database
copy that holds them is the Sharing page's.) Each place carries the widths of the five area sizes at its latitude
(`areas`, empty with no location), its public map display, and where a deploy's choice for it would start; the state
says what the upload sends of the location (`sharing`: the kind, the server's, and the size in force) and what the
public map allows (`public_map`: `public_map.py`'s rules, never restated here). A deploy and a location correction of
the place in use make the sharing: block equal to the record and the new place (sharing.follow.apply) in the same save
as their own change, so Node-RED never loads a new place beside the old place's area.

Every write to config.yml or the places store holds app.state.reconcile_lock, so a GET's reconcile never sees half of
one. config.yml is written before the store, so a refused or failed save leaves both as they were. No coordinate,
description, or reason is logged, audited, or put in an error message: audit rows carry the survey id (and the
deployment id) only; a mounting correction's row adds the values it changed among the five and the angle into the
road, a radar's changed pair its name and the old and new angles, and a zone change's the old and new zone, which
identify no place. A zone appears in no log line or error message. A zone is stored trimmed and only when the device
lists it (the Date and time page's list). The mounting rules are mounting.py's and the road geometry aim.py's; this
module only calls them.
"""

import csv
import io
import logging
import math
import re
import time
from collections.abc import Sequence
from datetime import datetime, timezone
from functools import cache
from time import sleep
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field

from tm_control.adapters import network, timedate
from tm_control.adapters.nodered import NodeRedError
from tm_control.core.auth import Audit, User
from tm_control.core.errors import ApiError
from tm_control.core.manifest import MapInfo
from tm_control.modules.auth.deps import require_admin
from tm_control.modules.location import reconcile
from tm_control.modules.location.access import config_error, load_config, save_config
from tm_control.modules.location.aim import (
    Aim, change_percent, range_assumed, range_for, street_missing, street_of, work_out,
)
from tm_control.modules.location.areas import DEFAULT_SIZE, AreaSize, BodySize, Location, QuerySize, Size
from tm_control.modules.location.config import SENSOR_TYPES, ConfigError, NodeRedConfig
from tm_control.modules.location.coordinates import (
    DEPLOYMENT_ID,
    SURVEY_ID,
    exact,
    new_survey_id,
    point_centre,
    stored,
    valid_heading,
)
from tm_control.modules.location.mounting import (
    AIM_FIELDS,
    COSINE_FIELDS,
    FIELDS,
    MOUNTS,
    RADAR_FIELDS,
    STREET_FIELDS,
    STREETS,
    TICKS,
    Change,
    Mount,
    Mounting,
    MountingError,
    SensorKey,
    Street,
    Write,
    answered_differs,
    changed_fields,
    checked,
    kept_pair,
    pairs_apart,
    reads_typed,
    review,
    with_cameras_ticks,
    written_pair,
)
from tm_control.modules.location.mounting import read as read_mounting
from tm_control.modules.location.places import MapDisplay, Places, SensorHeading, Survey
from tm_control.modules.location.region import LatLon, region
from tm_control.modules.location.square import SIZES, across_m
from tm_control.modules.location.zones import ZONE_MAX, read_zone
from tm_control.modules.pictures.errors import storage_error
from tm_control.modules.pictures.takes import Takes
from tm_control.modules.sharing import default as sharing_default
from tm_control.modules.sharing import follow, in_force
from tm_control.modules.sharing import public_map
from tm_control.modules.sharing.consents import (
    DATABASE_LEVEL, FILE, MAINTAINER, Consents, Level, normalize_host, target_key,
)
from tm_control.modules.time.router import _clock, _timezones

log = logging.getLogger(__name__)

router = APIRouter(prefix="/surveys", tags=["location"])

POLL_INTERVAL = 1.0  # seconds between asks for a deploy's new rows
DEPLOY_TIMEOUT = 20.0  # how long a deploy waits for them (decision 6; nginx's read timeout is 60 s)
RADAR_TIMEOUT = 20.0  # how long a save waits for the radar's new answer
TEXT_MAX = 200
SENSOR_NAME_MAX = 64
HEADING_TEXT = "a whole number from 0 to 359"
ZONE_COLUMN = "timezone"  # the places CSV's column for a place's zone, after lon
CSV_HEADING_TEXT = f"{HEADING_TEXT}, a compass point (n, ne, e, se, s, sw, w, nw), or blank"
_DIGITS = re.compile(r"[0-9]{1,3}", re.ASCII)  # at most three, so int() never meets a string too long for it

NODERED_MESSAGES = {
    "unreachable": "Node-RED didn't answer.",
    "refused": "Node-RED refused tm-control: the internal token doesn't match; re-run tmsetup.sh -t node-red-tm.",
}


# Models


MapKind = Literal["off", "area", "exact"]


class PlaceMap(BaseModel):
    """What a place shows on the public map: `display` and `size` are null for none chosen, and `listed` says whether
    the sharing: block lists the place now."""

    display: MapKind | None
    size: Size | None
    listed: bool


class MapStart(BaseModel):
    """Where a deploy's choice for the place would start, and from what: its own display, the display of the place in
    use, or the device's default. Null on a place while the map is off."""

    display: MapKind
    size: Size
    source: Literal["own", "last_place", "default"]


class MapLimit(BaseModel):
    """The most exact display the server may receive: `off` with no size under no location."""

    display: MapKind
    size: Size | None


class MapState(BaseModel):
    """The public map as the places see it: whether it is live and on, for whose server, what it allows, how many
    places are chosen to show, and how many of those the list doesn't hold."""

    live: bool
    on: bool
    target: Literal["maintainer", "own", "file"] | None
    limit: MapLimit
    shown: int
    left_out: int


class MapChoice(BaseModel):
    display: MapKind
    size: BodySize


class SurveyOut(Survey):
    stored_lat: float | None  # lat and lon as tmdb stores them (two places)
    stored_lon: float | None
    first_used: int | None  # ms: the first deployment's start
    last_used: int | None  # ms: the latest end of a closed deployment
    open_count: int
    deployment_count: int
    imported: bool  # created from the pre-migration tmdb backup
    pictures: int  # the reference pictures kept for the place
    areas: list[AreaSize]  # the five sizes' widths at this place's latitude; empty with no location
    map: PlaceMap  # the place's display on the public map
    map_start: MapStart | None  # where a deploy's choice for it starts; null while the map is off


class Unassigned(BaseModel):
    """The deployment rows recorded before any place was: counted, not listed."""

    deployment_count: int
    first_start: int | None
    last_end: int | None


class MapSources(BaseModel):
    """Where the browser gets the map; null is off (the install's setting is empty or not https)."""

    style_url: str | None
    region: LatLon | None = None  # where the map opens with no place to start from: the time zone's city


class SharingSummary(BaseModel):
    """What the upload sends of the location, read as the gate reads config.yml (NodeRedConfig.sharing)."""

    kind: Literal["none", "no_location", "approximate", "exact", "file"]
    target: Literal["maintainer", "own", "file"] | None  # whose server, or "file"; None without a host
    size: Size | None  # the approximate area's size in force (8 with none chosen); None for any other kind


class PlacesState(BaseModel):
    in_use: str | None
    sensors: list[SensorHeading]  # the enabled sensors in config.yml, each with its heading there
    sharing: SharingSummary
    surveys: list[SurveyOut]
    unassigned: Unassigned | None
    reconcile: Literal["done", "waiting_nodered", "config_unreadable"]
    nodered: bool  # whether Node-RED answered the usage counts
    map: MapSources
    public_map: MapState
    clock_timezone: str | None  # the device clock's zone, which a place's needn't match; None when it can't be read


class SurveyIn(BaseModel):
    description: str | None = Field(default=None, max_length=TEXT_MAX)
    lat: float | None = None
    lon: float | None = None
    headings: list[SensorHeading] = Field(default_factory=list, max_length=32)
    # One the device lists; null or blank is none. POST without the key is none; PATCH without it keeps the stored zone.
    timezone: str | None = Field(default=None, max_length=ZONE_MAX)


class TimezoneIn(BaseModel):
    timezone: str | None = Field(max_length=ZONE_MAX)  # required: a name the device lists, or null (or blank) to clear


class DeployIn(BaseModel):
    headings: list[SensorHeading] = Field(default_factory=list, max_length=32)
    # The place's choice to let the device take and keep reference pictures: true, false, or absent for "as it is".
    keep_pictures: bool | None = None
    # What the place shows on the public map, as the deploy's review showed it; absent leaves the place's display as
    # it is. Refused while the map isn't on (409 map_off) and as a place's own choice is (422 field `map`, 409
    # no_location).
    map: MapChoice | None = None


class PicturesIn(BaseModel):
    keep: bool
    delete_stored: bool = False  # with keep false: also delete the place's stored pictures


class DeploymentOut(BaseModel):
    id: str
    started: int | None
    ended: int | None
    lat: float | None
    lon: float | None
    heading_deg: int | None
    pitch_deg: float | None
    height_m: float | None
    view_distance_m: float | None
    mount: str | None
    road_angle_deg: float | None  # the radar's angle into the road, as the row has it
    lane_distance_m: float | None  # the street's facts and the tick, as the row has them
    lane_width_m: float | None
    lanes_inbound: int | None
    lanes_outbound: int | None
    turn_lane: bool | None
    inbound_side: Literal["near", "far"] | None
    intersection: bool | None
    sensor_type: str
    sensor_name: str
    location_precision: int | None


class DeploymentsOut(BaseModel):
    deployments: list[DeploymentOut]


class DeployOut(BaseModel):
    deployed_at: int  # ms, taken before config.yml was written
    reloaded: bool  # whether Node-RED was seen to start the deployments
    deployments: list[DeploymentOut]  # the place's open deployments
    previous: list[SensorKey]  # after a move: the sensors whose values from the place's last use wait to be confirmed


class EventsOut(BaseModel):
    event_count: int
    first_event: int | None  # Unix seconds
    last_event: int | None


class LocationCorrection(BaseModel):
    lat: float
    lon: float
    reason: str | None = Field(default=None, max_length=TEXT_MAX)


class HeadingCorrection(BaseModel):
    heading_deg: Annotated[int, Field(strict=True)] | None  # whole degrees from 0 to 359; null for none
    reason: str | None = Field(default=None, max_length=TEXT_MAX)


class PreviousMounting(BaseModel):
    """What was last saved for a sensor at the place, beside its heading. A move there records none of it; it is
    offered until a save writes that sensor."""

    pitch_deg: float | None
    height_m: float | None
    view_distance_m: float | None
    measured: Literal["pitch", "distance"] | None
    mount: str | None
    road_angle_deg: float | None
    lane_distance_m: float | None
    lane_width_m: float | None
    lanes_inbound: int | None
    lanes_outbound: int | None
    turn_lane: bool | None
    inbound_side: Literal["near", "far"] | None
    intersection: bool | None
    cosine_typed: bool
    cosine_inbound_deg: float | None
    cosine_outbound_deg: float | None


class RadarInForce(BaseModel):
    """What the radar last answered, from Node-RED's status: each None where it didn't say."""

    part_number: str | None
    firmware_version: str | None
    cosine_inbound_deg: float | None
    cosine_outbound_deg: float | None
    speed_unit: str | None
    sampling_rate: int | None
    speed_min: float | None
    magnitude_min: float | None
    answered_at: str | None


class Correction(BaseModel):
    """A radar's two cosine angles: what its values give, what config.yml holds, and what the radar answered."""

    cosine_inbound_deg: float  # what these values give, and what a save writes
    cosine_outbound_deg: float
    file_inbound_deg: float  # config.yml's now
    file_outbound_deg: float
    inbound_change_percent: float  # what a save does to speeds, against config.yml's now
    outbound_change_percent: float
    would_change: bool  # a save would write another pair than config.yml holds (by more than ANGLE_APART_DEG)
    in_force: RadarInForce | None  # None when Node-RED or the radar hasn't said
    differs: bool | None  # the radar's angles aren't config.yml's, by more than ANGLE_APART_DEG; None when unknown
    range_assumed: bool  # the aim's range is the shorter one for a model the radar didn't say or the table lacks


class SensorMounting(Mounting):
    """A sensor as the API answers it. `cosine_typed` is always true or false, and a radar's two typed angles are the
    pair config.yml holds (after a save, or as a save would leave it); a sensor that isn't a radar has none."""

    camera: str | None  # for a radar: the first enabled camera whose camera_radar names it
    radar: str | None  # for a camera: the radar that gives it its tick; None on a camera with a tick of its own
    same_as_camera: bool  # camera is set and the radar's five equal that camera's
    deployment_id: str | None  # its open deployment row; None when Node-RED has none or didn't answer
    recorded: bool | None  # whether that row has recorded traffic; None when Node-RED can't say
    previous: PreviousMounting | None  # the place's last values waiting to be confirmed; None when none wait
    aim: Aim | None  # a radar with an angle into the road: the road geometry for its values
    correction: Correction | None  # every radar: its two cosine angles


class MountingState(BaseModel):
    sensors: list[SensorMounting]  # cameras, each followed by its radar; then other radars; then the rest
    mounts: list[Mount]
    streets: list[Street]  # the example streets a radar's street fields can start from
    nodered: bool  # whether Node-RED answered
    writes: list[Write]  # what a save of the form as loaded (every sensor sent back as answered) would write
    would_write: bool  # writes isn't empty


class SensorMountingIn(Mounting):
    """A sensor as a save sends it. Each of the five and `measured` is as sent (left out is none); each of the eight,
    `cosine_typed`, and the typed angles that the item leaves out keeps config.yml's value, and null clears it."""

    same_as_camera: bool = False  # take the five and measured from this radar's camera


class MountingIn(BaseModel):
    sensors: list[SensorMountingIn] = Field(max_length=32)  # a sensor left out keeps its values
    moved: bool | None = None  # the answer to "Did the unit move or turn?"
    dry_run: bool = True


class MountingOut(BaseModel):
    saved: bool
    sensors: list[SensorMounting]  # as stored after a save, or as they would be
    changes: list[Change]
    ask: bool
    suggested: Literal["moved", "measured"] | None
    new_deployments: list[SensorKey]
    reloaded: bool | None  # after a save that starts deployments: whether Node-RED was seen to
    radar_answered: bool | None  # after a save that changed a radar's angles: whether each radar confirmed them
    writes: list[Write]  # each sensor the save would write (after a save: wrote) and the fields it changes; see _writes
    would_write: bool  # writes isn't empty


class ImportIn(BaseModel):
    csv: str = Field(max_length=65536)
    dry_run: bool = True


class ImportRow(BaseModel):
    line: int
    description: str | None
    lat: float | None
    lon: float | None
    headings: list[SensorHeading]
    timezone: str | None


class ImportProblem(BaseModel):
    line: int
    message: str


class ImportOut(BaseModel):
    rows: list[ImportRow]
    errors: list[ImportProblem]
    created: list[str]


# Errors


def _nodered_error(error: NodeRedError, message: str | None = None) -> ApiError:
    text = NODERED_MESSAGES.get(error.code, "Node-RED answered an error.")
    return ApiError(502, "nodered_error", f"{message} {text}" if message else text)


def _invalid(message: str, field: str | None = None) -> ApiError:
    return ApiError(422, "validation", message, detail={"field": field} if field else None)


# Reading


def _finite(value) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _int(value) -> int | None:
    return int(value) if _finite(value) else None


def _place(app_state, survey_id: str) -> Survey:
    """The place by id; 404 for an id that isn't one or no place has."""
    survey_id = survey_id.lower()
    found = Places(app_state.state).get(survey_id) if SURVEY_ID.fullmatch(survey_id) else None
    if found is None:
        raise ApiError(404, "not_found", "There is no such place.")
    return found


def _usage(app_state) -> tuple[dict, dict | None, bool]:
    """Node-RED's usage by survey id, the group with no survey id, and whether Node-RED answered."""
    try:
        groups = app_state.nodered.usage()
    except NodeRedError:
        return {}, None, False
    by_id, unassigned = {}, None
    for group in groups:
        survey_id = group.get("survey_id")
        if survey_id is None:
            unassigned = group
        elif isinstance(survey_id, str):
            by_id[survey_id.lower()] = group
    return by_id, unassigned, True


def _areas(survey: Survey) -> list[AreaSize]:
    """The widths of the five sizes at the place's latitude; none for a place with no location."""
    if survey.lat is None or survey.lon is None:
        return []
    try:
        return [AreaSize(size=size, across_m=across_m(survey.lat, size)) for size in SIZES]
    except ValueError:  # a point the square can't take reads as no location
        return []


class _MapView:
    """What the public map asks of each place, worked out once for an answer: whether it is live and on, for which
    server, at what level, the list as the record stands, and the place in use's display (where another place's choice
    starts). `config` is None for a file that can't be read: the map is then off with nothing to show."""

    def __init__(self, app_state, config: NodeRedConfig | None, surveys: Sequence[Survey]):
        self.live = app_state.manifest.sharing.public_map_live
        self.target, self.level, self.on = _map_context(app_state, config)
        self.listing = public_map.entries(surveys, self.level, self.target) if self.on else public_map.NOTHING
        self.default = sharing_default.read(app_state.state)
        in_use = next((place for place in surveys if place.status == "in_use"), None)
        self.last = None if in_use is None else in_use.shown_as

    def place(self, survey: Survey) -> PlaceMap:
        chosen = survey.shown_as
        return PlaceMap(
            display=None if chosen is None else chosen.display,
            size=None if chosen is None else chosen.size,
            listed=survey.id in self.listing.places,
        )

    def start(self, survey: Survey) -> MapStart | None:
        if not self.on:
            return None
        last = None if survey.status == "in_use" else self.last
        found, source = public_map.start(survey.shown_as, last, self.default, self.level, self.target)
        return MapStart(display=found.display, size=found.size, source=source)

    def state(self) -> MapState:
        most = public_map.limit(self.level, self.target)
        return MapState(
            live=self.live,
            on=self.on,
            target=_target_kind(self.target),
            limit=(
                MapLimit(display="off", size=None) if most is None else MapLimit(display=most.display, size=most.size)
            ),
            shown=self.listing.shown,
            left_out=self.listing.left_out,
        )


def _target_kind(target: str | None) -> Literal["maintainer", "own", "file"] | None:
    """A consent row's target key as the API says it: never an operator's host."""
    if target is None:
        return None
    if target == MAINTAINER:
        return "maintainer"
    return "file" if target == FILE else "own"


def _map_context(app_state, config: NodeRedConfig | None) -> tuple[str | None, Level | None, bool]:
    """The server the upload goes to (the consent rows' target key), the location level in force for it (None reads as
    the database's size), and whether the public map is on: the upload is on and Share data and the public map are
    both granted. The follow step reads the file the same way. No readable file or no host: no target, and off."""
    if config is None:
        return None, None, False
    found = in_force.read(Consents(app_state.state), config.upload(), app_state.manifest.sharing.maintainer_host)
    return found.target, found.level, found.map_on


def _readable_config(app_state) -> NodeRedConfig | None:
    try:
        return NodeRedConfig(app_state.config_path)
    except ConfigError:
        return None


def _require_map_on(target: str | None, on: bool) -> str:
    """The server the public map is on for, or 409 `map_off`."""
    if not on or target is None:
        raise ApiError(409, "map_off", "Turn on the public map on the Sharing page first.")
    return target


def require_map_choice(
    place: Survey, chosen: MapDisplay, level: Level | None, target: str, field: str | None = None
) -> None:
    """A place's own choice and a deploy's are refused the same way: 409 `no_location` for an area or a block at a place
    with no point, then 422 for a choice finer than the server receives (see `require_map_allowed`)."""
    if chosen.display != "off" and (place.lat is None or place.lon is None):
        raise ApiError(409, "no_location", "This place has no location, so there is nothing to show.")
    require_map_allowed(chosen, level, target, field)


def require_map_allowed(chosen: MapDisplay, level: Level | None, target: str, field: str | None = None) -> None:
    """422 for a choice finer than the server receives: in `field` when given, else `size` when the kind is allowed
    but finer and `display` when the kind isn't."""
    if not public_map.allowed(chosen, level, target):
        most = public_map.limit(level, target)
        kind_allowed = chosen.display == "off" or (
            most is not None and (chosen.display == "area" or most.display == "exact")
        )
        raise _invalid(
            "A place can't show more exactly than the server receives.",
            field or ("size" if kind_allowed else "display"),
        )


def _with_display(surveys: Sequence[Survey], survey_id: str, chosen: MapDisplay) -> list[Survey]:
    """The places with one's display set, as the save that stores it will leave them."""
    return [
        each.model_copy(update={"map_display": chosen.display, "map_size": chosen.size})
        if each.id == survey_id else each
        for each in surveys
    ]


def _with_point(surveys: Sequence[Survey], survey_id: str, lat: float, lon: float) -> list[Survey]:
    """The places with one's point corrected, as the save that stores it will leave them."""
    return [each.model_copy(update={"lat": lat, "lon": lon}) if each.id == survey_id else each for each in surveys]


def _list_follows(app_state, config: NodeRedConfig | None, surveys: Sequence[Survey]) -> None:
    """While the public map is on, make `config`'s list of places equal to what `surveys` (the places as the caller's
    save will leave them) ask for, and save the file when it changed. The map off, or no readable file: nothing is
    written, and the follow step catches up. The caller holds the reconcile lock."""
    if config is None or not _map_context(app_state, config)[2]:
        return
    if follow.apply(app_state, config, surveys):
        save_config(app_state, config)


def _survey_out(survey: Survey, usage: dict, pictures: dict[str, int], view: _MapView) -> SurveyOut:
    group = usage.get(survey.id, {})
    stored_lat, stored_lon = stored(survey.lat, survey.lon)
    return SurveyOut(
        **survey.model_dump(),
        stored_lat=stored_lat,
        stored_lon=stored_lon,
        first_used=_int(group.get("first_start")),
        last_used=_int(group.get("last_end")),
        open_count=_int(group.get("open_count")) or 0,
        deployment_count=_int(group.get("deployment_count")) or 0,
        imported=survey.source == "imported_backup",
        pictures=pictures.get(survey.id, 0),
        areas=_areas(survey),
        map=view.place(survey),
        map_start=view.start(survey),
    )


def _one(app_state, survey: Survey, ask_nodered: bool = True) -> SurveyOut:
    """One place as the API answers it, with Node-RED's counts when asked and it answers."""
    usage = _usage(app_state)[0] if ask_nodered else {}
    view = _MapView(app_state, _readable_config(app_state), Places(app_state.state).list())
    return _survey_out(survey, usage, app_state.pictures.counts(), view)


def _deployment(row: dict) -> DeploymentOut | None:
    """A Node-RED deployment row in the API's shape; None for one without an id."""
    if not isinstance(row.get("id"), str):
        return None

    def number(key):
        value = row.get(key)
        return float(value) if _finite(value) else None

    precision = row.get("location_precision")
    sensor_type, sensor_name = str(row.get("sensorType") or ""), str(row.get("sensorName") or "")
    # tmdb keeps a tick as 1 or empty; the file's reading wants true
    ticks = {key: True if row.get(key) is True or _int(row.get(key)) == 1 else None for key in TICKS}
    # the four and the seven as the file's are read: within limits, else None
    mounted = read_mounting(sensor_type, sensor_name, {**row, **ticks})
    return DeploymentOut(
        id=row["id"],
        started=_int(row.get("entryStartDateTime")),
        ended=_int(row.get("entryEndDateTime")),
        lat=number("lat"),
        lon=number("lon"),
        heading_deg=row["heading_deg"] if valid_heading(row.get("heading_deg")) else None,
        pitch_deg=mounted.pitch_deg,
        height_m=mounted.height_m,
        view_distance_m=mounted.view_distance_m,
        mount=mounted.mount,
        road_angle_deg=number("road_angle_deg"),
        **{key: getattr(mounted, key) for key in AIM_FIELDS if key not in RADAR_FIELDS},
        sensor_type=sensor_type,
        sensor_name=sensor_name,
        location_precision=_int(precision) if precision is not None else None,
    )


def _deployments(rows: list[dict]) -> list[DeploymentOut]:
    return [found for found in map(_deployment, rows) if found is not None]


def _map_sources(info: MapInfo) -> MapSources:
    """The map's address, off unless it is https."""
    style = info.style_url if info.style_url.startswith("https://") else None
    return MapSources(style_url=style)


def _clock_zone(app_state) -> str | None:
    """The device clock's time zone (fake mode's own, as the Time page does); None when it can't be read."""
    state = app_state.fake_clock.show() if app_state.settings.fake else timedate.show()
    return state.timezone if state else None


def _region(app_state, zone: str | None) -> LatLon | None:
    """The device's region, from the clock's time zone and the Wi-Fi country (fake mode's own)."""
    country = app_state.fake_network.country if app_state.settings.fake else network.wifi_country()
    return region(zone, country)


def _sharing_summary(app_state, config: NodeRedConfig) -> SharingSummary:
    """What the upload sends of the location, and for whose server; the size comes from the record (the block holds
    the area, not its size). By file, while it is in force, the upload is off and nothing is sent: the kind is "file"."""
    found = in_force.read(Consents(app_state.state), config.upload(), app_state.manifest.sharing.maintainer_host)
    if found.target == FILE:
        return SharingSummary(kind="file", target="file", size=None)
    kind = config.sharing()
    target = target_key(normalize_host(config.upload().host), app_state.manifest.sharing.maintainer_host)
    size = None
    if kind == "approximate":
        level = Consents(app_state.state).level(target) if target is not None else None
        size = level.size if level is not None and level.location == "approximate" else DATABASE_LEVEL.size
    return SharingSummary(kind=kind, target=_target_kind(target), size=size)


def _state(request: Request, admin: User) -> PlacesState:
    app_state = request.app.state
    try:
        outcome = reconcile.ensure(app_state, admin.id)
    except ConfigError as error:
        raise config_error(error) from None
    sensors, sharing = [], SharingSummary(kind="none", target=None, size=None)
    config = _readable_config(app_state)  # unreadable: reconcile says so; the places are listed all the same
    if config is not None:
        sensors, sharing = config.sensors(), _sharing_summary(app_state, config)
    usage, unassigned, answered = _usage(app_state)
    places = Places(app_state.state)
    current = places.in_use()
    counts = app_state.pictures.counts()
    found = places.list()
    view = _MapView(app_state, config, found)
    clock_zone = _clock_zone(app_state)
    sources = _map_sources(app_state.manifest.map)
    if sources.style_url:  # a region is of no use without a map
        sources.region = _region(app_state, clock_zone)
    return PlacesState(
        in_use=current.id if current else None,
        sensors=sensors,
        sharing=sharing,
        surveys=[_survey_out(survey, usage, counts, view) for survey in found],
        unassigned=None if unassigned is None else Unassigned(
            deployment_count=_int(unassigned.get("deployment_count")) or 0,
            first_start=_int(unassigned.get("first_start")),
            last_end=_int(unassigned.get("last_end")),
        ),
        reconcile=outcome.state,
        nodered=answered,
        map=sources,
        public_map=view.state(),
        clock_timezone=clock_zone,
    )


# Checking input


def _pair(lat, lon) -> tuple[float | None, float | None]:
    """The pair quantised to five places; 422 naming the field for one that isn't a coordinate or a half-blank pair."""
    try:
        lat, lon = exact(lat, "lat"), exact(lon, "lon")
    except ValueError as error:
        raise _invalid(f"{error}.", str(error).split()[0]) from None
    if (lat is None) != (lon is None):
        raise _invalid("Enter both lat and lon, or neither.", "lon" if lon is None else "lat")
    return lat, lon


def _heading(value) -> int | None:
    if value is not None and not valid_heading(value):
        raise _invalid(f"A heading is {HEADING_TEXT}, or blank.", "headings")
    return value


def _headings(given: list[SensorHeading]) -> list[SensorHeading]:
    """The headings checked, each sensor once, each sensor type one the file can have."""
    found, seen = [], set()
    for item in given:
        key = (item.sensor_type, item.sensor_name)
        if item.sensor_type not in SENSOR_TYPES or not 0 < len(item.sensor_name) <= SENSOR_NAME_MAX:
            raise _invalid("A heading names a sensor type and a sensor.", "headings")
        if key in seen:
            raise _invalid("A sensor has more than one heading.", "headings")
        seen.add(key)
        _heading(item.heading_deg)
        found.append(item)
    return found


def _description(value: str | None) -> str | None:
    text = (value or "").strip()
    return text or None


def _known_zone(text: str, listed) -> bool:
    """Whether trimmed, non-blank text is a zone the device lists (`listed()` reads the list, the Date and time page's;
    a list that can't be read is that page's 500) and has a zone's shape, which config.yml needs to take it back."""
    return text in listed() and read_zone(text) == text


def _zone(app_state, value: str | None) -> str | None:
    """A zone from a request, as the store keeps it: trimmed, a blank one none, and 422 naming the field (never the
    value) for one the device doesn't list."""
    text = (value or "").strip()
    if not text:
        return None
    if not _known_zone(text, lambda: _timezones(_clock(app_state))):
        raise _invalid("The device doesn't know that time zone.", "timezone")
    return text


# Routes. The fixed paths (export, import) come before any /{survey_id} path that could take them.


@router.get("", response_model=PlacesState)
def list_places(request: Request, admin: User = Depends(require_admin)):
    """The places, after the store and config.yml are brought into step. Node-RED not answering isn't an error here:
    the places are listed with no counts and `nodered` false."""
    return _state(request, admin)


@router.post("", status_code=201, response_model=SurveyOut)
def create_place(body: SurveyIn, request: Request, admin: User = Depends(require_admin)):
    """Plan a place."""
    app_state = request.app.state
    lat, lon = _pair(body.lat, body.lon)
    headings = _headings(body.headings)
    zone = _zone(app_state, body.timezone)
    survey_id = new_survey_id()
    with app_state.reconcile_lock:
        survey = Places(app_state.state).create(
            survey_id, _description(body.description), lat, lon, headings, "ui", "planned", admin.id, timezone=zone
        )
    Audit(app_state.state).record(admin.id, "survey.create", survey_id)
    return _one(app_state, survey, ask_nodered=False)


@router.get("/export", response_class=Response)
def export_places(request: Request, admin: User = Depends(require_admin)):
    """The places as a CSV with their exact coordinates (five decimals, empty for a place with none) and no
    description, for an admin to keep or hand to the server's operator. The audit row holds the row count only."""
    app_state = request.app.state
    try:
        reconcile.ensure(app_state, admin.id)
    except ConfigError as error:
        raise config_error(error) from None
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\r\n")
    writer.writerow(["survey_id", "lat", "lon", "timezone", "status", "created_at", "updated_at"])
    count = 0
    for place in Places(app_state.state).list():
        writer.writerow([
            place.id,
            "" if place.lat is None else f"{place.lat:.5f}",
            "" if place.lon is None else f"{place.lon:.5f}",
            place.timezone or "",
            place.status,
            place.created_at,
            place.updated_at,
        ])
        count += 1
    Audit(app_state.state).record(admin.id, "survey.export", str(count))
    return Response(
        text.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="traffic-monitor-places.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/import", response_model=ImportOut)
def import_places(body: ImportIn, request: Request, admin: User = Depends(require_admin)):
    """Check a CSV of planned places (description,lat,lon, then a column per sensor holding its heading, and a
    `timezone` column anywhere after lon) and, unless dry_run, create them all, or none when any line is refused (422
    with the problems in detail)."""
    app_state = request.app.state
    sensors = load_config(app_state).sensors()
    rows, errors = _parse_csv(body.csv, sensors, cache(lambda: _timezones(_clock(app_state))))
    if body.dry_run:
        return ImportOut(rows=rows, errors=errors, created=[])
    if errors:
        raise ApiError(
            422, "validation", "Some lines can't be imported; nothing was created.",
            detail=[problem.model_dump() for problem in errors],
        )
    created = []
    with app_state.reconcile_lock:
        places = Places(app_state.state)
        for row in rows:
            survey_id = new_survey_id()
            places.create(
                survey_id, row.description, row.lat, row.lon, row.headings, "csv", "planned", admin.id,
                timezone=row.timezone,
            )
            created.append(survey_id)
    audit = Audit(app_state.state)
    for survey_id in created:
        audit.record(admin.id, "survey.import", survey_id)
    return ImportOut(rows=rows, errors=[], created=created)


@router.patch("/{survey_id}", response_model=SurveyOut)
def edit_place(survey_id: str, body: SurveyIn, request: Request, admin: User = Depends(require_admin)):
    """Edit a planned place (409 not_planned for one in use or used: correct those instead). The body replaces the
    place's description, point, and headings; a body without `timezone` keeps its zone (null or blank clears it)."""
    app_state = request.app.state
    lat, lon = _pair(body.lat, body.lon)
    headings = _headings(body.headings)
    zone_sent = "timezone" in body.model_fields_set  # absent, not null: a form that doesn't show the zone keeps it
    zone = _zone(app_state, body.timezone) if zone_sent else None
    with app_state.reconcile_lock:
        place = _place(app_state, survey_id)
        if place.status != "planned":
            raise ApiError(409, "not_planned", "Only a planned place can be edited. Correct a used place instead.")
        survey = Places(app_state.state).update_planned(
            place.id, _description(body.description), lat, lon, headings, zone if zone_sent else place.timezone
        )
    Audit(app_state.state).record(admin.id, "survey.update", place.id)
    return _one(app_state, survey, ask_nodered=False)


def _clear_handover(app_state) -> None:
    """Remove every hand-over folder that waits for a download, after pictures were deleted, so no download carries
    them. A failure is logged by its class (the text holds a path) and doesn't fail the delete."""
    try:
        app_state.handover.clear()
    except Exception as error:  # a folder left waits its hour at most, or the next start
        log.error("pictures handover clear failed: %s", type(error).__name__)


@router.delete("/{survey_id}", status_code=204, response_class=Response)
def delete_place(survey_id: str, request: Request, admin: User = Depends(require_admin)):
    """Delete a place, its pictures, and its corrections (409 in_use for the place in use), then every hand-over folder
    that waits for a download. Node-RED's rows keep its id. While the public map is on, the sharing: block's list is
    made from the places less this one and saved first (when it changed), so a place that is gone is never listed; with
    the map off no file is written."""
    app_state = request.app.state
    with app_state.reconcile_lock:
        place = _place(app_state, survey_id)
        if place.status == "in_use":
            raise ApiError(409, "in_use", "The place in use can't be deleted. Deploy another place first.")
        others = [each for each in Places(app_state.state).list() if each.id != place.id]
        _list_follows(app_state, _readable_config(app_state), others)
        try:
            app_state.pictures.delete_place(place.id)  # its files first, then the place (and with it the rows)
        except OSError as error:  # the place stays; deleting it again finishes the job
            _clear_handover(app_state)  # some pictures' files may be gone already, so no download may keep them
            raise storage_error(error) from None
        Places(app_state.state).delete(place.id)
    _clear_handover(app_state)
    Audit(app_state.state).record(admin.id, "survey.delete", place.id)
    return Response(status_code=204)


@router.post("/{survey_id}/deploy", response_model=DeployOut)
def deploy_place(survey_id: str, body: DeployIn, request: Request, admin: User = Depends(require_admin)):
    """Put the place in use: its id, point, zone (blank for none), and each enabled sensor's heading into config.yml (a
    sensor the body leaves out takes the place's stored heading, else the file's), then wait for Node-RED to start the
    deployments. Moving to another place also removes each sensor's other four and the radar's eight from the file,
    and each radar's two cosine keys, so the radar is sent 0, at a place used before as at a new one: the store keeps
    the values last saved there, and `previous` names the sensors whose values wait to be confirmed by a mounting
    save.

    The public map: the sharing: block's list is made in the same save from the places as the deploy leaves them (the
    new place first, the one that was in use next), so the new place is listed at once when its display says so. A
    `map` in the body is the place's display, stored after the file is saved: refused before anything is written (409
    `map_off`, 409 `no_location`, 422 with the field `map`); left out, the place's display stays as it is, and a place
    nobody chose for is not shown. A `map` that changes the display also records a `survey.map` audit row.

    Node-RED not answering isn't an error: the file is written, and `reloaded` is false. The reconcile runs first (see
    _reconciled), so a file tmsetup.sh -f reset gets its id back before the deploy writes the new one beside it."""
    app_state = request.app.state
    _reconciled(app_state, admin)
    with app_state.reconcile_lock:
        place = _place(app_state, survey_id)
        config = load_config(app_state)
        shown = None  # the display this deploy stores, when it changes the place's
        if body.map is not None:
            target, level, on = _map_context(app_state, config)
            target = _require_map_on(target, on)
            wanted = MapDisplay(body.map.display, body.map.size)
            require_map_choice(place, wanted, level, target, "map")
            shown = None if wanted == place.shown_as else wanted
        enabled = {(s.sensor_type, s.sensor_name): s.heading_deg for s in config.sensors()}
        named = {}
        for item in _headings(body.headings):
            key = (item.sensor_type, item.sensor_name)
            if key not in enabled:
                raise _invalid("A heading names a sensor that isn't enabled in config.yml.", "headings")
            named[key] = item.heading_deg
        kept = {(h.sensor_type, h.sensor_name): h.heading_deg for h in place.headings}
        chosen = {key: named.get(key, kept.get(key, current)) for key, current in enabled.items()}
        switching = config.deployment().survey_id != place.id  # which rows to wait for
        moving = place.status != "in_use"  # the unit goes to another place
        waiting = {key: heading for key, heading in chosen.items() if switching or heading != enabled[key]}

        deployed_at = int(time.time() * 1000)
        config.set_place(place.id, place.lat, place.lon)
        config.set_timezone(place.timezone)  # in the same save, so the new rows carry it from their start
        for (sensor_type, sensor_name), heading in chosen.items():
            config.set_sensor_heading(sensor_type, sensor_name, heading)
            if moving:
                config.set_sensor_mounting(sensor_type, sensor_name, None)  # a move records none of the four or eight
        if moving:
            for name in config.radars():
                try:
                    config.set_radar_cosine(name, None, None)
                except KeyError:
                    pass  # an entry that isn't a mapping has no keys
        places = Places(app_state.state)
        surveys = places.list()
        if body.map is not None:
            surveys = _with_display(surveys, place.id, wanted)
        # the new place's area and its entry in the list, in this same save: the places as set_in_use leaves them
        follow.apply(app_state, config, public_map.moved(surveys, place.id))
        save_config(app_state, config)  # the file first: a refused save leaves the store as it was
        places.set_in_use(place.id)
        if shown is not None:
            public_map.store(app_state.state, target, {place.id: shown})
        for (sensor_type, sensor_name), heading in chosen.items():
            places.set_heading(place.id, sensor_type, sensor_name, heading)
        flag_changed = _start_pictures(app_state, places, place, body.keep_pictures, switching, waiting, config)
        previous = [
            SensorKey(sensor_type=each.sensor_type, sensor_name=each.sensor_name)
            for each in places.unconfirmed(place.id) if _key(each) in chosen
        ] if moving else []
    audit = Audit(app_state.state)
    audit.record(admin.id, "survey.deploy", place.id)
    if shown is not None:
        audit.record(admin.id, "survey.map", f"{place.id} display={shown.display} size={shown.size}")
    if flag_changed:  # a deploy deletes no picture, so the row has no count
        audit.record(admin.id, "survey.pictures_on" if body.keep_pictures else "survey.pictures_off", place.id)
    reloaded, rows = _wait_for_rows(app_state.nodered, place.id, waiting, deployed_at)
    return DeployOut(deployed_at=deployed_at, reloaded=reloaded, deployments=rows, previous=previous)


def _start_takes(app_state, cameras, reason: str) -> None:
    """The taker's start_takes. Imported here: the taker imports the cameras package, which imports this package."""
    from tm_control.modules.pictures.taker import start_takes

    start_takes(app_state, cameras, reason)


def _start_pictures(
    app_state, places: Places, place: Survey, keep: bool | None, switching: bool, waiting: dict, config: NodeRedConfig
) -> bool:
    """The deploy's part in the reference pictures the device takes on its own, after the store is written (so the place
    is in use, with its flag as the deploy leaves it): set the flag when it was sent, affirm this power-on, drop every
    other place's takes, and start one for each camera whose deployment the deploy starts (the cameras of `waiting`)
    with the flag on, or drop this place's with it off. A deploy that turns the flag on for the place already in use
    is an opt-in: every enabled camera. Returns whether the deploy changed the flag."""
    was_on = place.keep_pictures
    if keep is not None:
        places.set_keep_pictures(place.id, keep)
    now_on = was_on if keep is None else keep
    places.affirm(place.id, app_state.clock.boot_id())
    takes = Takes(app_state.state)
    takes.keep_only(place.id)
    if not now_on:
        takes.drop_place(place.id)
    elif not switching and not was_on:
        _start_takes(app_state, [entry.name for entry in config.cameras()], "opted_in")
    else:
        _start_takes(app_state, [name for kind, name in waiting if kind == "cameras"], "deployed")
    return now_on != was_on


def _wait_for_rows(nodered, survey_id: str, waiting: dict, deployed_at: int) -> tuple[bool, list[DeploymentOut]]:
    """Ask Node-RED for the place's rows until every sensor in `waiting` (sensor -> the heading deployed) has its row
    (see _poll_rows).

    A sensor's row is an open one of this place with that heading that started at or after deployed_at, or one Node-RED
    adopted: a row open from before any survey takes the survey's id and keeps its start (the engine's rule 4)."""

    def arrived(rows: list[DeploymentOut]) -> bool:
        started = _started(rows, deployed_at)
        facing = {_key(row): row.heading_deg for row in rows}
        return all(key in started or (key in facing and facing[key] == heading) for key, heading in waiting.items())

    return _poll_rows(nodered, survey_id, arrived)


def _started(rows: list[DeploymentOut], since: int) -> set[tuple[str, str]]:
    """The sensors with a row that started at or after `since` (ms)."""
    return {_key(row) for row in rows if row.started is not None and row.started >= since}


def _poll_rows(nodered, survey_id: str, arrived) -> tuple[bool, list[DeploymentOut]]:
    """Ask Node-RED for the place's open rows until `arrived(rows)`, for up to DEPLOY_TIMEOUT; stop at once when
    Node-RED doesn't answer. Returns whether they arrived (and Node-RED answered), and the open rows as last seen."""
    deadline = time.monotonic() + DEPLOY_TIMEOUT
    rows: list[DeploymentOut] = []
    while True:
        try:
            rows = [row for row in _deployments(nodered.deployments(survey_id)) if row.ended is None]
        except NodeRedError as error:
            if error.code == "unreachable" or time.monotonic() >= deadline:
                return False, []
        else:
            if arrived(rows):
                return True, rows
            if time.monotonic() >= deadline:
                return False, rows
        sleep(POLL_INTERVAL)


@router.put("/{survey_id}/pictures", response_model=SurveyOut)
def set_place_pictures(survey_id: str, body: PicturesIn, request: Request, admin: User = Depends(require_admin)):
    """Let the device take and keep reference pictures at the place in use, or stop it (409 not_in_use for another).

    On starts a take for every enabled camera (reason `opted_in`) and affirms this power-on for the place; on for a
    place that already keeps them does nothing. Off drops the place's waiting takes and keeps its pictures, unless
    `delete_stored` is true: they and their files go, files first, then every hand-over folder that waits for a
    download. The audit rows are `survey.pictures_on` and `survey.pictures_off` (with ` deleted <n>` when pictures
    went)."""
    app_state = request.app.state
    _reconciled(app_state, admin)
    deleted = 0
    failure = None
    with app_state.reconcile_lock:
        place = _place(app_state, survey_id)
        if place.status != "in_use":
            raise ApiError(
                409, "not_in_use", "Only the place in use can be set to keep reference pictures. Deploy it first."
            )
        places = Places(app_state.state)
        if body.keep == place.keep_pictures and not (body.delete_stored and not body.keep):
            return _one(app_state, place, ask_nodered=False)
        if body.keep:
            places.set_keep_pictures(place.id, True)
            places.affirm(place.id, app_state.clock.boot_id())
            _start_takes(app_state, [entry.name for entry in load_config(app_state).cameras()], "opted_in")
        else:
            places.set_keep_pictures(place.id, False)
            Takes(app_state.state).drop_place(place.id)
            if body.delete_stored:
                try:
                    deleted = app_state.pictures.delete_place(place.id)
                except OSError as error:  # the switch is off; asking again finishes the job
                    failure = storage_error(error)  # raised after the off row is written, outside the lock
        place = _place(app_state, place.id)
    if body.delete_stored and not body.keep:  # whether or not the delete worked: some files may be gone
        _clear_handover(app_state)
    if body.keep:
        detail = place.id
    else:
        detail = f"{place.id} deleted {deleted}" if deleted else place.id
    Audit(app_state.state).record(admin.id, "survey.pictures_on" if body.keep else "survey.pictures_off", detail)
    if failure is not None:
        raise failure from None
    return _one(app_state, place, ask_nodered=False)


@router.put("/{survey_id}/map", response_model=SurveyOut)
def set_place_map(survey_id: str, body: MapChoice, request: Request, admin: User = Depends(require_admin)):
    """Choose what the place shows on the public map: off, an area of the size (and no finer than the server
    receives), or its street block (`exact`, at the place in use or a place already shown that way). The refusals, in
    order: 404, 409 `map_off` (the map isn't on), 409 `not_used` (a planned place is chosen at its deploy), 409
    `no_location` (an area or block for a place with no point), 422 (finer than the server receives: field `size` for a
    size, `display` for a kind that isn't allowed), and 409 `not_here` (a block for a used place that isn't one
    already). The sharing: block's list is written first, then the place and the server it was chosen for in one
    transaction, then an audit row (`survey.map`: the place's id, the kind, and the size). A choice the place already
    has writes nothing."""
    app_state = request.app.state
    _reconciled(app_state, admin)
    with app_state.reconcile_lock:
        place = _place(app_state, survey_id)
        config = load_config(app_state)
        target, level, on = _map_context(app_state, config)
        target = _require_map_on(target, on)
        if place.status == "planned":
            raise ApiError(409, "not_used", "A planned place is chosen for when you deploy it.")
        chosen = MapDisplay(body.display, body.size)
        require_map_choice(place, chosen, level, target)
        before = place.shown_as
        if body.display == "exact" and place.status == "used" and (before is None or before.display != "exact"):
            raise ApiError(409, "not_here", "The street block is chosen while the device is at the place.")
        if before == chosen:
            return _one(app_state, place, ask_nodered=False)
        places = Places(app_state.state)
        surveys = _with_display(places.list(), place.id, chosen)
        if follow.apply(app_state, config, surveys):
            save_config(app_state, config)  # the file first: a refused save leaves the store as it was
        public_map.store(app_state.state, target, {place.id: chosen})
        found = places.get(place.id)
    Audit(app_state.state).record(admin.id, "survey.map", f"{place.id} display={chosen.display} size={chosen.size}")
    return _one(app_state, found, ask_nodered=False)


@router.get("/{survey_id}/map/preview", response_model=public_map.MapPreview)
def preview_place_map(
    survey_id: str,
    request: Request,
    response: Response,
    display: MapKind,
    size: QuerySize,
    location: Location | None = None,
    location_size: QuerySize = DEFAULT_SIZE,
    admin: User = Depends(require_admin),
):
    """What the public map would be given for this place and this choice, as the upload gate sends it for the place
    alone (`public_map.preview`), for the deploy review and the Sharing form, which ask before the choice is saved or
    the map is on: a planned place and a map that is off are answered. The level is the query's `location` (and
    `location_size`, for an approximate one) when given, else the one in force; the server is the one the upload goes
    to, else Traffic Monitor's, so a first deploy still gets an answer. 404 for an unknown place; 422 for a choice finer
    than that level receives (field `size` or `display`); a place with no location is no refusal: it lists nothing.
    The answer holds coordinates: `no-store`, and nothing is kept, audited, or logged."""
    app_state = request.app.state
    place = _place(app_state, survey_id)
    config = _readable_config(app_state)
    target, level, _ = _map_context(app_state, config)
    if target is None:
        target = MAINTAINER
        level = Consents(app_state.state).level(MAINTAINER)
    if location is not None:
        level = Level(location, location_size if location == "approximate" else None)
    chosen = MapDisplay(display, size)
    require_map_allowed(chosen, level, target)
    https = config is None or config.upload().protocol == "https" or target == FILE  # nothing is sent by file
    response.headers["Cache-Control"] = "no-store"
    return public_map.preview(place, chosen, level, target, https)


@router.get("/{survey_id}/deployments", response_model=DeploymentsOut)
def place_deployments(survey_id: str, request: Request, admin: User = Depends(require_admin)):
    """The place's deployments, oldest first."""
    app_state = request.app.state
    place = _place(app_state, survey_id)
    try:
        rows = app_state.nodered.deployments(place.id)
    except NodeRedError as error:
        raise _nodered_error(error) from None
    return DeploymentsOut(deployments=_deployments(rows))


@router.get("/{survey_id}/events", response_model=EventsOut)
def place_events(survey_id: str, request: Request, admin: User = Depends(require_admin)):
    """How many events the place's deployments recorded, and when the first and last began."""
    app_state = request.app.state
    place = _place(app_state, survey_id)
    try:
        found = app_state.nodered.events(place.id)
    except NodeRedError as error:
        raise _nodered_error(error) from None
    return EventsOut(
        event_count=_int(found.get("event_count")) or 0,
        first_event=_int(found.get("first_event")),
        last_event=_int(found.get("last_event")),
    )


@router.post("/{survey_id}/location", response_model=SurveyOut)
def correct_location(survey_id: str, body: LocationCorrection, request: Request, admin: User = Depends(require_admin)):
    """Correct where a used or in-use place was: the store (with a correction row), config.yml for the place in use,
    and Node-RED's rows, re-rounded to the precision each was stored at. A 502 means the store and the file changed
    and the rows didn't; correcting again with the same pair re-rounds them. The reconcile runs first (see
    _reconciled), and for the place in use a file that no longer names it by the time the lock is held is refused (409
    config_changed). While the public map is on, the sharing: block's list is made from the places with the corrected
    point and saved in the same save as the place in use's own point (or, for a used place, alone, when it changed),
    before the store; with the map off a used place's correction writes no file."""
    app_state = request.app.state
    lat, lon = _pair(body.lat, body.lon)
    _reconciled(app_state, admin)
    with app_state.reconcile_lock:
        place = _place(app_state, survey_id)
        if place.status == "planned":
            raise ApiError(409, "not_used", "A planned place hasn't been used yet. Edit it instead.")
        if place.lat is None or place.lon is None:
            raise ApiError(
                409, "no_location", "This place has no location to correct. Plan a new place with one and deploy it."
            )
        if place.status == "in_use":
            config = load_config(app_state)
            if config.deployment().survey_id != place.id:
                # writing the id into that file would start deployments without the place's values
                raise _not_the_place(config)
            config.set_place(place.id, lat, lon)
            # the moved place's area and entry, in this same save
            follow.apply(app_state, config, _with_point(Places(app_state.state).list(), place.id, lat, lon))
            save_config(app_state, config)  # first, so the follow step never sees the store ahead of the file
        else:
            _list_follows(
                app_state, _readable_config(app_state), _with_point(Places(app_state.state).list(), place.id, lat, lon)
            )
        places = Places(app_state.state)
        if (place.lat, place.lon) != (lat, lon):
            places.set_point(place.id, lat, lon)
            places.record_correction(
                place.id, None, "location", reconcile.point_text(place.lat, place.lon),
                reconcile.point_text(lat, lon), _description(body.reason), "ui", admin.id,
            )
        Audit(app_state.state).record(admin.id, "survey.correct_location", place.id)
        try:
            app_state.nodered.correct_location(place.id, lat, lon)
        except NodeRedError as error:
            raise _nodered_error(
                error, "The place's location changed, but its stored rows weren't re-rounded. Correct it again."
            ) from None
        survey = places.get(place.id)
    return _one(app_state, survey)


@router.put("/{survey_id}/timezone", response_model=SurveyOut)
def set_place_timezone(survey_id: str, body: TimezoneIn, request: Request, admin: User = Depends(require_admin)):
    """Set or clear (null) a place's time zone, whatever its status: config.yml for the place in use, the store (with
    an audit row naming the old and new zone, when it changed), and every one of Node-RED's rows of a place that has
    been used, ended ones too. A change starts no deployment. A 502 means the store and the file changed and the rows
    didn't; saving the same zone again rewrites them. The reconcile runs first (see _reconciled), and for the place in
    use a file that no longer names it by the time the lock is held is refused (409 config_changed)."""
    app_state = request.app.state
    _reconciled(app_state, admin)
    with app_state.reconcile_lock:
        place = _place(app_state, survey_id)
        zone = _zone(app_state, body.timezone)
        if place.status == "in_use":
            config = load_config(app_state)
            if config.deployment().survey_id != place.id:
                raise _not_the_place(config)
            config.set_timezone(zone)
            save_config(app_state, config)  # first, so the follow step never sees the store ahead of the file
        places = Places(app_state.state)
        if zone != place.timezone:
            places.set_timezone(place.id, zone)
            Audit(app_state.state).record(
                admin.id, "survey.timezone", f"{place.id} {_value_text(place.timezone)}>{_value_text(zone)}"
            )
        if place.status != "planned":
            try:
                app_state.nodered.set_timezone(place.id, zone)  # also when unchanged: saving again heals the rows
            except NodeRedError as error:
                raise _nodered_error(
                    error, "The place's time zone changed, but its stored rows weren't updated. Save it again."
                ) from None
        survey = places.get(place.id)
    return _one(app_state, survey)


@router.post("/{survey_id}/deployments/{deployment_id}/heading", response_model=DeploymentOut)
def correct_heading(
    survey_id: str, deployment_id: str, body: HeadingCorrection, request: Request,
    admin: User = Depends(require_admin),
):
    """Correct which way one deployment's sensor faced. For an open deployment of the place in use, the place's heading
    and config.yml's change too, after Node-RED's row, so Node-RED doesn't start a new deployment. Refused (502) while
    Node-RED doesn't answer (decision 12)."""
    app_state = request.app.state
    heading = _heading(body.heading_deg)
    if not DEPLOYMENT_ID.fullmatch(deployment_id):
        raise ApiError(404, "not_found", "There is no such deployment.")
    with app_state.reconcile_lock:
        place = _place(app_state, survey_id)
        try:
            rows = _deployments(app_state.nodered.deployments(place.id))
        except NodeRedError as error:
            raise _nodered_error(error) from None
        row = next((found for found in rows if found.id == deployment_id), None)
        if row is None:
            raise ApiError(404, "not_found", "There is no such deployment.")
        open_here = row.ended is None and place.status == "in_use"
        try:
            app_state.nodered.correct_heading(row.id, heading)
        except NodeRedError as error:
            raise _nodered_error(error) from None
        places = Places(app_state.state)
        if open_here:
            try:
                _write_heading(app_state, row, heading)
            except ApiError:
                _put_row_back(app_state.nodered, row)
                raise
            places.set_heading(place.id, row.sensor_type, row.sensor_name, heading)
        places.record_correction(
            place.id, row.id, "heading_deg", _heading_text(row.heading_deg), _heading_text(heading),
            _description(body.reason), "ui", admin.id,
        )
    Audit(app_state.state).record(admin.id, "survey.correct_heading", f"{place.id} {row.id}")
    return row.model_copy(update={"heading_deg": heading})


def _heading_text(heading_deg: int | None) -> str | None:
    """A heading as a correction row keeps it: the degrees as text, or NULL for none."""
    return None if heading_deg is None else str(heading_deg)


def _write_heading(app_state, row: DeploymentOut, heading_deg: int | None) -> None:
    """The sensor's heading into config.yml, read now so an edit made while Node-RED answered isn't a conflict. A sensor
    no longer in the file has nothing to change: only the row and the place do."""
    config = load_config(app_state)
    try:
        config.set_sensor_heading(row.sensor_type, row.sensor_name, heading_deg)
    except KeyError:
        return
    except ConfigError as error:
        raise config_error(error) from None
    save_config(app_state, config)


def _put_row_back(nodered, row: DeploymentOut) -> None:
    """The file refused the heading, so the row keeps its old one, and a retry records the real old value. Best effort:
    the refusal is what the caller answers."""
    try:
        nodered.correct_heading(row.id, row.heading_deg)
    except NodeRedError as error:
        log.warning("putting a deployment's heading back in Node-RED failed: %s", type(error).__name__)


# Mounting


_CHOICE = ("cosine_typed", *COSINE_FIELDS)  # a radar's choice of typing its angles
_KEPT_UNLESS_SENT = (*AIM_FIELDS, *_CHOICE)  # what a save's item that leaves it out keeps (see _merged)
_COPIED = (*FIELDS, "measured")  # what same_as_camera copies from the camera


def _key(item) -> tuple[str, str]:
    return (item.sensor_type, item.sensor_name)


def _refused(message: str, field: str, index: int | None = None) -> ApiError:
    """422 `validation` naming the field refused and, for a sensor of the body, its index in `sensors`."""
    detail = {"field": field} if index is None else {"field": field, "index": index}
    return ApiError(422, "validation", message, detail=detail)


def _refused_body(error: RequestValidationError) -> ApiError:
    """A body pydantic refused, answered as the route's own refusals are: the first error's field, never its value."""
    errors = error.errors()
    where = list(errors[0]["loc"])[1:] if errors else []  # after "body"
    names = [part for part in where if isinstance(part, str)]
    if not names:
        return ApiError(422, "validation", "The request is not valid.")
    index = where[1] if where[0] == "sensors" and len(where) > 1 and isinstance(where[1], int) else None
    return _refused(f"{names[-1]} isn't valid.", names[-1], index)


class _NamedRefusals(APIRoute):
    """A route whose refused body answers like its own refusals (see _refused_body), not with pydantic's list."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def named(request):
            try:
                return await handler(request)
            except RequestValidationError as error:
                raise _refused_body(error) from None

        return named


def _in_use(app_state, survey_id: str) -> Survey:
    place = _place(app_state, survey_id)
    if place.status != "in_use":
        raise ApiError(409, "not_in_use", "Only the place in use has a mounting to read or save. Deploy it first.")
    return place


def _reconciled(app_state, admin: User) -> None:
    """Bring the store and config.yml into step first, as GET /surveys does: a file tmsetup.sh -f reset gets the
    place's id, headings, and mounting back before a mounting route reads it. Takes the lock itself."""
    try:
        reconcile.ensure(app_state, admin.id)
    except ConfigError as error:
        raise config_error(error) from None


def _not_the_place(config: NodeRedConfig) -> ApiError:
    """409 config_changed for a file that no longer names the place in use: reset again since the reconcile, or, when
    its survey_id isn't an id (which the reconcile leaves alone, so reloading can't help), where to look."""
    if config.deployment().survey_id_invalid:
        return ApiError(
            409, "config_changed",
            "config.yml's deployment.survey_id isn't a survey id. The Status page's Location check says what to fix.",
        )
    return config_error(ConfigError("changed"))


def _radar_cameras(config: NodeRedConfig) -> dict[tuple[str, str], str]:
    """Each radar an enabled camera names in camera_radar -> the first such camera."""
    found: dict[tuple[str, str], str] = {}
    for camera in config.cameras():
        if camera.enabled and camera.camera_radar is not None:
            found.setdefault(("radars", camera.camera_radar), camera.name)
    return found


def _stored(app_state, survey_id: str) -> tuple[dict, dict]:
    """The place's store rows by sensor as saved for this use, where a row whose other four wait to be confirmed (after
    a move) counts as its heading alone; and those rows as stored, which `previous` offers."""
    places = Places(app_state.state)
    waiting = {_key(each): each for each in places.unconfirmed(survey_id)}
    kept = {
        _key(each): Mounting(sensor_type=each.sensor_type, sensor_name=each.sensor_name, heading_deg=each.heading_deg)
        if _key(each) in waiting else each
        for each in places.mountings(survey_id)
    }
    return kept, waiting


def _with_measured(found: Mounting, kept: Mounting | None) -> Mounting:
    """The file's values with `measured`: the store's when the file holds that one, else the tilt when the file has
    one, else the distance when it has one."""
    holds = {"pitch": found.pitch_deg is not None, "distance": found.view_distance_m is not None}
    if kept is not None and kept.measured is not None and holds[kept.measured]:
        measured = kept.measured
    else:
        measured = next((name for name, held in holds.items() if held), None)
    return found.model_copy(update={"measured": measured})


def _with_choice(found: Mounting, kept: Mounting | None, files: dict) -> Mounting:
    """The file's values with whether the radar's angles are typed, which only the store says (mounting.reads_typed).
    The typed angles are the file's keys. A sensor that isn't a radar has neither."""
    if found.sensor_type != "radars":
        return found.model_copy(update=dict(zip(_CHOICE, (False, None, None), strict=True)))
    pair = files.get(found.sensor_name, (0.0, 0.0))
    return found.model_copy(update=dict(zip(_CHOICE, (reads_typed(kept, pair), *pair), strict=True)))


def _current(config: NodeRedConfig, kept: dict, cameras: dict) -> list[Mounting]:
    """Every enabled sensor as config.yml has it (with `measured` and the choice of typing a radar's angles, and a
    radar that enabled cameras name ticked at an intersection when its block or any of theirs is): cameras, each
    followed by its radar; then the other radars; then the rest, each in the file's order."""
    files = config.radar_cosines()
    found = [
        _with_choice(_with_measured(each, kept.get(_key(each))), kept.get(_key(each)), files)
        for each in config.mountings()
    ]
    found = with_cameras_ticks(found, config.camera_radars())
    radar_of = {camera: radar for radar, camera in cameras.items()}
    by_key = {_key(each): each for each in found}
    ordered = []
    for each in found:
        if each.sensor_type == "cameras":
            ordered.append(each)
            radar = by_key.get(radar_of.get(each.sensor_name))
            if radar is not None:
                ordered.append(radar)
    placed = {_key(each) for each in ordered}
    ordered += [each for each in found if each.sensor_type == "radars" and _key(each) not in placed]
    ordered += [each for each in found if each.sensor_type not in ("cameras", "radars")]
    return ordered


def _open_rows(rows: list[DeploymentOut]) -> dict[tuple[str, str], DeploymentOut]:
    """Each sensor's open row (the latest started, should Node-RED have more than one)."""
    open_rows = sorted((row for row in rows if row.ended is None), key=lambda row: row.started or 0)
    return {_key(row): row for row in open_rows}


# The radars' angles


def _in_force(raw) -> RadarInForce | None:
    """A radar's `info` from Node-RED's status, each value kept only when it has its type; None for no answer."""
    if not isinstance(raw, dict):
        return None

    def text(key):
        value = raw.get(key)
        return value if isinstance(value, str) else None

    def number(key):
        value = raw.get(key)
        return float(value) if _finite(value) else None

    rate = number("sampling_rate")
    return RadarInForce(
        part_number=text("part_number"),
        firmware_version=text("firmware_version"),
        cosine_inbound_deg=number("cosine_inbound_deg"),
        cosine_outbound_deg=number("cosine_outbound_deg"),
        speed_unit=text("speed_unit"),
        sampling_rate=int(rate) if rate is not None and rate.is_integer() else None,
        speed_min=number("speed_min"),
        magnitude_min=number("magnitude_min"),
        answered_at=text("answered_at"),
    )


def _reported(nodered) -> dict[str, RadarInForce | None]:
    """What each radar last answered, by its name, from Node-RED's status. Raises NodeRedError."""
    radars = nodered.report().get("radars")
    if not isinstance(radars, dict):
        return {}
    return {str(name): _in_force(entry.get("info")) for name, entry in radars.items() if isinstance(entry, dict)}


def _reported_or_none(nodered) -> dict[str, RadarInForce | None]:
    """_reported, or nothing said when Node-RED doesn't answer."""
    try:
        return _reported(nodered)
    except NodeRedError:
        return {}


def _differs(info: RadarInForce | None, file: tuple[float, float]) -> bool | None:
    """Whether the angles the radar answered aren't the file's (mounting.answered_differs); None when it hasn't
    answered."""
    return None if info is None else answered_differs(tuple(getattr(info, key) for key in COSINE_FIELDS), file)


def _answered_ms(info: RadarInForce | None) -> int | None:
    """When the radar answered, in Unix milliseconds; None when it hasn't or the time can't be read."""
    if info is None or info.answered_at is None:
        return None
    try:
        at = datetime.fromisoformat(info.answered_at)
    except ValueError:
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return round(at.timestamp() * 1000)


class _Radars:
    """What an answer needs of the radars: config.yml's two keys for each (`files`), what Node-RED says each answered
    (`reported`; empty when it didn't say), the place's store rows by sensor as _stored gives them (`stored`), the
    pair the answer shows as a radar's typed angles (`shown`: the file's, or as a save leaves it), and the pair each
    radar's values give, worked out once per request."""

    def __init__(self, files: dict, reported: dict, stored: dict, shown: dict | None = None):
        self.files, self.reported, self.stored = files, reported, stored
        self.shown = files if shown is None else shown
        self._pairs: dict = {}

    def file(self, name: str) -> tuple[float, float]:
        return self.files.get(name, (0.0, 0.0))

    def part_number(self, name: str) -> str | None:
        """The model the radar reports; None when it hasn't said (no answer, or one without it)."""
        info = self.reported.get(name)
        return info.part_number if info is not None else None

    def range_m(self, name: str) -> float:
        """The radar's range from the model it reports; the shorter one when it hasn't said (decision 15). The aim
        (the drawing) takes it; the pair takes it too unless the values are the store's (see pair)."""
        return range_for(self.part_number(name))

    def pair(self, mounting: Mounting) -> tuple[float, float]:
        """The pair a save writes for these values (mounting.written_pair): worked out for the reported model's range,
        except that while the radar hasn't said its model, the values the store holds keep the pair it holds."""
        key = (mounting.sensor_name, *(getattr(mounting, name) for name in (*FIELDS, *AIM_FIELDS, *_CHOICE)))
        if key not in self._pairs:
            self._pairs[key] = written_pair(
                mounting, self.stored.get(_key(mounting)), self.part_number(mounting.sensor_name)
            )
        return self._pairs[key]

    def aim(self, mounting: Mounting) -> Aim | None:
        """The road geometry for a radar's values; None without an angle into the road."""
        if mounting.road_angle_deg is None:
            return None
        facts = tuple(getattr(mounting, name) for name in STREET_FIELDS)
        return work_out(mounting.height_m, mounting.pitch_deg, mounting.road_angle_deg, street_of(*facts),
                        self.range_m(mounting.sensor_name), street_missing=tuple(street_missing(*facts)))

    def correction(self, mounting: Mounting) -> Correction:
        pair, file = self.pair(mounting), self.file(mounting.sensor_name)
        info = self.reported.get(mounting.sensor_name)
        return Correction(
            cosine_inbound_deg=pair[0],
            cosine_outbound_deg=pair[1],
            file_inbound_deg=file[0],
            file_outbound_deg=file[1],
            inbound_change_percent=change_percent(file[0], pair[0]),
            outbound_change_percent=change_percent(file[1], pair[1]),
            would_change=pairs_apart(pair, file),
            in_force=info,
            differs=_differs(info, file),
            range_assumed=range_assumed(self.part_number(mounting.sensor_name)),
        )


def _wait_for_radars(nodered, changed: dict[str, tuple[float, float]], saved_at: int):
    """Ask Node-RED every POLL_INTERVAL, for up to RADAR_TIMEOUT, until each radar in `changed` (name -> the pair the
    save wrote) has answered after `saved_at` (ms) with angles that don't differ from that pair (or with none: a radar
    whose firmware doesn't report them confirms by answering). An answer after the save with other angles is the round
    that was running when the save landed, so the wait goes on. Stops at once when Node-RED doesn't answer. Returns
    whether they all confirmed, and the radars' answers as last seen (None when Node-RED never answered)."""

    def confirmed(reported) -> bool:
        for name, pair in changed.items():
            info = reported.get(name)
            answered = _answered_ms(info)
            if answered is None or answered <= saved_at or _differs(info, pair) is True:
                return False
        return True

    deadline = time.monotonic() + RADAR_TIMEOUT
    reported = None
    while True:
        try:
            reported = _reported(nodered)
        except NodeRedError as error:
            if error.code == "unreachable" or time.monotonic() >= deadline:
                return False, reported
        else:
            if confirmed(reported):
                return True, reported
            if time.monotonic() >= deadline:
                return False, reported
        sleep(POLL_INTERVAL)


# The answer


def _described(
    found: list[Mounting], cameras: dict, served: dict, open_rows: dict, recorded: dict, waiting: dict,
    radars: _Radars,
) -> list[SensorMounting]:
    """The sensors as the API answers them: each radar's camera and whether it is mounted as that camera is, each
    camera's radar (`served`, from NodeRedConfig.camera_radars), each sensor's open row and whether it has recorded
    traffic, the values that wait to be confirmed (see _stored), and for a radar its aim and its correction, with its
    typed angles the pair config.yml holds (radars.shown)."""
    by_key = {_key(each): each for each in found}
    described = []
    for each in found:
        camera = cameras.get(_key(each))
        source = by_key.get(("cameras", camera)) if camera is not None else None
        row = open_rows.get(_key(each))
        radar = each.sensor_type == "radars"
        shown = radars.shown.get(each.sensor_name, radars.file(each.sensor_name)) if radar else (None, None)
        described.append(SensorMounting(
            **{**each.model_dump(), **dict(zip(_CHOICE, (bool(each.cosine_typed), *shown), strict=True))},
            camera=camera,
            radar=served[_key(each)][1] if _key(each) in served else None,
            same_as_camera=source is not None and all(getattr(each, f) == getattr(source, f) for f in FIELDS),
            deployment_id=row.id if row is not None else None,
            recorded=recorded.get(row.id) if row is not None else None,
            previous=_previous(waiting.get(_key(each))),
            aim=radars.aim(each) if radar else None,
            correction=radars.correction(each) if radar else None,
        ))
    return described


def _previous(stored: Mounting | None) -> PreviousMounting | None:
    if stored is None:
        return None
    return PreviousMounting(**stored.model_dump(include=set(PreviousMounting.model_fields)))


# Checking a save


def _merged(item: SensorMountingIn, now: Mounting) -> Mounting:
    """The item with each of the eight, `cosine_typed`, and the typed angles that it leaves out as the sensor has it
    now (pydantic's model_fields_set tells a field left out from a null, which clears it). A tick or the choice that
    is false is read as none by mounting.checked (decision 18)."""
    kept = {key: getattr(now, key) for key in _KEPT_UNLESS_SENT if key not in item.model_fields_set}
    return item.model_copy(update=kept)


def _requested(
    given: list[SensorMountingIn], now: list[Mounting], cameras: dict, radar_of: dict
) -> tuple[list[Mounting], set[tuple[str, str]]]:
    """Every enabled sensor as the body would leave it, in `now`'s order, and the cameras the body doesn't name that
    take a named radar's tick. A sensor the body names is as mounting.checked settles it (with the eight and the three
    a body leaves out kept, see _merged), or with its camera's five and `measured` (the camera's item in the body, else
    its values now) beside its own eight when same_as_camera; any other is as it is now. A camera that names a radar
    (radar_of) takes the radar's intersection tick whenever either is named, and its own is ignored. 422 for a sensor
    that isn't enabled or is named twice, for same_as_camera on a sensor with no camera, and for a value
    mounting.checked refuses; the mount the file holds for the sensor, or for a radar its camera's (which
    same_as_camera copies), passes whatever its key."""
    by_key = {_key(each): each for each in now}
    sent: dict[tuple[str, str], tuple[int, SensorMountingIn]] = {}
    for index, item in enumerate(given):
        key = _key(item)
        if key not in by_key:
            raise _refused("A sensor isn't enabled in config.yml.", "sensor_name", index)
        if key in sent:
            raise _refused("A sensor is named more than once.", "sensor_name", index)
        if item.same_as_camera and key not in cameras:
            raise _refused("Only a radar an enabled camera names can be mounted as it is.", "same_as_camera", index)
        sent[key] = (index, item)
    settled: dict[tuple[str, str], Mounting] = {}
    own: dict[tuple[str, str], Mounting] = {}  # a same_as_camera radar's own facts, checked without the five
    for key, (index, item) in sent.items():
        merged = _merged(item, by_key[key])
        try:
            if item.same_as_camera:
                own[key] = checked(merged.model_copy(update=dict.fromkeys(_COPIED)))
            else:
                camera_mount = by_key[("cameras", cameras[key])].mount if key in cameras else None
                keep = camera_mount if item.mount == camera_mount else by_key[key].mount
                settled[key] = checked(merged, keep=keep)  # a key typed into the file passes as it is
        except MountingError as error:
            raise _refused(f"{error}.", error.field, index) from None
    for key, facts in own.items():
        camera = ("cameras", cameras[key])
        source = settled.get(camera, by_key[camera])
        settled[key] = facts.model_copy(update={field: getattr(source, field) for field in _COPIED})
    found = {key: settled.get(key, each) for key, each in by_key.items()}
    ticked = set()
    for camera, radar in radar_of.items():
        if camera in sent or radar in sent:
            found[camera] = found[camera].model_copy(update={"intersection": found[radar].intersection})
            if camera not in sent:
                ticked.add(camera)
    return [found[_key(each)] for each in now], ticked


def _five(item) -> tuple:
    return tuple(getattr(item, field) for field in FIELDS)


def _six(item) -> tuple:
    """The five and the angle into the road: what a deployment row is corrected with."""
    return tuple(getattr(item, field) for field in (*FIELDS, *RADAR_FIELDS))


def _facts(item: Mounting) -> tuple:
    """What a save compares: the five, measured, the eight, and whether the angles are typed."""
    return (*_five(item), item.measured, *(getattr(item, key) for key in AIM_FIELDS), bool(item.cosine_typed))


def _to_write(new: Mounting, now: Mounting, kept: Mounting | None, radars: _Radars) -> bool:
    """Whether a save writes this sensor: any of the five, measured, the eight, or the choice of typing the angles
    differs from the file's (`now`) or the store's (`kept`; a sensor with no stored row has none of them), or, for a
    radar, the pair a save writes (radars.pair) differs from the file's two keys or from the pair the store holds."""
    stored = kept if kept is not None else Mounting(sensor_type=new.sensor_type, sensor_name=new.sensor_name)
    if _facts(new) != _facts(now) or _facts(new) != _facts(stored):
        return True
    if new.sensor_type != "radars":
        return False
    pair = radars.pair(new)
    stored_pair = tuple(getattr(stored, key) for key in COSINE_FIELDS)
    return kept_pair(pair) != stored_pair or pairs_apart(pair, radars.file(new.sensor_name))


def _untick(item: Mounting) -> Mounting:
    """The sensor with its intersection tick set aside, so that _to_write compares the rest."""
    return item.model_copy(update={"intersection": None})


def _written(
    new: list[Mounting], before: dict, kept: dict, waiting: dict, named: set, ticked: set, radar_of: dict,
    radars: _Radars,
) -> tuple[list[Mounting], set[tuple[str, str]]]:
    """The sensors a save of `new` (as _requested leaves the body, with the cameras it `ticked`) writes, in its order,
    and the cameras among them written for their radar's tick alone, whose stored values still wait (see
    save_mounting). `before` is each sensor as config.yml has it, `kept` and `waiting` are _stored's, `named` is the
    sensors the body names, and `radar_of` is NodeRedConfig.camera_radars."""
    written: list[Mounting] = []
    tick_only: set[tuple[str, str]] = set()  # cameras written for their radar's tick alone, whose rows still wait
    for each in new:
        key = _key(each)
        tick_changes = each.intersection != before[key].intersection
        if key in waiting and key in radar_of:
            # its tick is its radar's, so it is written for values of its own only when the save would write it
            # with the tick set aside, whether or not the tick changes in this save (a waiting row has a store row)
            sent, in_file, in_store = _untick(each), _untick(before[key]), _untick(kept[key])
            if key in named and _to_write(sent, in_file, in_store, radars):
                written.append(each)
            elif tick_changes:  # the store takes the tick alone, and the rest still waits
                written.append(each)
                tick_only.add(key)
        elif key in named and _to_write(each, before[key], kept.get(key), radars):
            written.append(each)
        elif key in ticked and tick_changes:  # a camera the body leaves out is written only for its radar's tick
            written.append(each)
    return written, tick_only


def _writes(written: list[Mounting], before: dict, radars: _Radars) -> list[Write]:
    """What the answer says of each sensor in `written`: the fields whose values it changes from config.yml's
    (`before`, the values the page was given), and for a radar each of its two angles that the pair it writes moves by
    more than ANGLE_APART_DEG from the file's (mounting.changed_fields). A sensor's `fields` can be empty and its block
    still rewritten: a typed angle that moves 0.05 degrees or less, a tick copied from one block to another."""
    found = []
    for each in written:
        pairs = (radars.file(each.sensor_name), radars.pair(each)) if each.sensor_type == "radars" else (None, None)
        fields = changed_fields(before[_key(each)], each, *pairs)
        found.append(Write(sensor_type=each.sensor_type, sensor_name=each.sensor_name, fields=fields))
    return found


def _form_writes(
    sensors: list[SensorMounting], found: list[Mounting], kept: dict, waiting: dict, cameras: dict, radar_of: dict,
    radars: _Radars,
) -> list[Write]:
    """What a save of the form as loaded would write: every sensor of the answer (`sensors`, as _described gives
    `found`) sent back with the values the answer shows, which is what a dry run of that body answers. Nothing when
    such a save would be refused (422), as for an air-quality monitor whose block in config.yml has a height typed by
    hand: a refused save writes nothing."""
    form = [SensorMountingIn(**each.model_dump(include=set(SensorMountingIn.model_fields))) for each in sensors]
    try:
        new, ticked = _requested(form, found, cameras, radar_of)
    except ApiError:
        return []
    before = {_key(each): each for each in found}
    written, _ = _written(new, before, kept, waiting, {_key(each) for each in form}, ticked, radar_of, radars)
    return _writes(written, before, radars)


def _value_text(value) -> str:
    return "none" if value is None else str(value)


def _correction_detail(survey_id: str, row: DeploymentOut, new: Mounting) -> str:
    """The audit detail of a row corrected in place: the place, the row, and each of the other four and the angle into
    the road it changed, as `name old>new`. The heading has its correction row."""
    changed = [
        f"{field} {_value_text(getattr(row, field))}>{_value_text(getattr(new, field))}"
        for field in (*FIELDS[1:], *RADAR_FIELDS)
        if getattr(row, field) != getattr(new, field)
    ]
    return " ".join([survey_id, row.id, *changed])


def _cosine_detail(survey_id: str, name: str, old: tuple[float, float], new: tuple[float, float]) -> str:
    """The audit detail of a radar's changed pair: the place, the radar, and each angle as `old>new`."""
    return f"{survey_id} {name} inbound {old[0]}>{new[0]} outbound {old[1]}>{new[1]}"


def _put_rows_back(nodered, corrected: list[tuple[DeploymentOut, Mounting]]) -> None:
    """The save failed after these rows were corrected, so each gets its old values back. Best effort: the failure is
    what the caller answers."""
    for row, _ in corrected:
        try:
            nodered.correct_mounting(row.id, {field: getattr(row, field) for field in (*FIELDS, *RADAR_FIELDS)})
        except NodeRedError as error:
            log.warning("putting a deployment's mounting back in Node-RED failed: %s", type(error).__name__)


@router.get("/{survey_id}/mounting", response_model=MountingState)
def place_mounting(survey_id: str, request: Request, admin: User = Depends(require_admin)):
    """How each enabled sensor is mounted at the place in use, as config.yml has it (with which of tilt and distance
    was measured, and whether a radar's angles are typed, from the store; a radar that enabled cameras name reads its
    intersection tick from its own block or any of theirs), each sensor's `previous`, each radar's aim and correction
    (with what the radar last answered), and the usual mounts. A radar's aim is worked out for the range of the model
    it reports, the shorter one while it hasn't said; so is its correction's pair, except that while it hasn't said,
    the values the store holds keep the pair stored with them. Node-RED not answering isn't an error: `nodered` is
    false, no sensor has a deployment or a recorded, and no radar has an answer."""
    app_state = request.app.state
    _reconciled(app_state, admin)
    place = _in_use(app_state, survey_id)
    config = load_config(app_state)
    cameras = _radar_cameras(config)
    kept, waiting = _stored(app_state, place.id)
    found = _current(config, kept, cameras)
    served = config.camera_radars()
    radars = _Radars(config.radar_cosines(), _reported_or_none(app_state.nodered), kept)
    try:
        open_rows = _open_rows(_deployments(app_state.nodered.deployments(place.id)))
        recorded = app_state.nodered.recorded(place.id)
        nodered = True
    except NodeRedError:
        open_rows, recorded, nodered = {}, {}, False
    sensors = _described(found, cameras, served, open_rows, recorded, waiting, radars)
    writes = _form_writes(sensors, found, kept, waiting, cameras, served, radars)
    return MountingState(
        sensors=sensors, mounts=list(MOUNTS), streets=list(STREETS), nodered=nodered, writes=writes,
        would_write=bool(writes),
    )


def save_mounting(survey_id: str, body: MountingIn, request: Request, admin: User = Depends(require_admin)):
    """Check (dry_run) or save how the sensors are mounted at the place in use; a sensor the body leaves out keeps its
    values, and nothing is written for it: not its row, its block in config.yml, or its stored mounting, except that a
    camera whose radar the body names is written when the radar's tick changes its own, and its stored tick follows a
    radar the save writes (below). A radar's tick is read from its own block or any of its cameras' (see _current), so
    a tick written on the camera by hand is kept by a save of either, and a save that writes the radar writes it to the
    radar and its cameras. The answer lists what changed, whether "Did the unit move or turn?" must be answered (409
    answer_needed for a save without `moved`), the answer chosen in advance, which sensors would start a new
    deployment, and each radar's aim and correction for the values sent. A radar's pair is worked out for the range of
    the model it reports, except that while it hasn't said its model, the values the store holds keep the pair stored
    with them (so saving them again writes nothing); the answer after a save takes the pairs it wrote as stored.

    A save corrects the open row of each sensor whose change is corrected in place (the five and the angle into the
    road), then writes config.yml (each sensor's block and each written radar's two cosine keys, in one save), then the
    store, so Node-RED starts a deployment only for a sensor that moved. A refused correction or file save puts the
    rows already corrected back. A sensor the save writes has its stored values confirmed, so its `previous` is null
    from then on. A camera whose stored values wait and whose radar serves it keeps them on any save that would not
    write it with the tick set aside, whether or not the tick changes in that save (the body leaves it out, or names it
    with values that are the file's and the store's for this use, a waiting row counting as its heading alone): where
    the tick changes, the camera is written for the tick alone and the store takes the tick alone, and `previous` is
    still offered. Named with values of its own, it is confirmed like any sensor. A camera that names a radar the save
    writes, and that the save doesn't write, has the radar's tick in its block already; its stored tick takes it where
    it differs, and nothing else in its store row changes (values that wait still wait), so the store holds the file's
    tick. A reset of config.yml that puts a radar's stored values back puts its tick back on each enabled camera that
    names it too, the block Node-RED reads, whether the camera's values wait or it has no store row (see
    reconcile._restore_mountings). After a save that changed a radar's pair, the answer waits for the radar to confirm
    it (`radar_answered`). A save is refused (502) while Node-RED doesn't answer; a dry run then answers with every
    sensor's recorded unknown. The reconcile runs first (see _reconciled), and a save whose file no longer names the
    place by the time it holds the lock is refused (409 config_changed)."""
    app_state = request.app.state
    _reconciled(app_state, admin)
    with app_state.reconcile_lock:
        place = _in_use(app_state, survey_id)
        config = load_config(app_state)
        if not body.dry_run and config.deployment().survey_id != place.id:
            # the file's values aren't the place's, so saving them would empty it
            raise _not_the_place(config)
        cameras = _radar_cameras(config)
        kept, waiting = _stored(app_state, place.id)
        old = _current(config, kept, cameras)
        radar_of = config.camera_radars()
        new, ticked = _requested(body.sensors, old, cameras, radar_of)
        try:
            open_rows = _open_rows(_deployments(app_state.nodered.deployments(place.id)))
        except NodeRedError as error:
            if not body.dry_run:
                raise _nodered_error(error) from None
            open_rows = {}
        try:
            recorded = app_state.nodered.recorded(place.id)
        except NodeRedError:
            recorded = {}  # every sensor unknown
        files = config.radar_cosines()
        radars = _Radars(files, _reported_or_none(app_state.nodered), kept)
        found = review(old, new, {key: recorded.get(row.id) for key, row in open_rows.items()}, body.moved)
        answer = {
            "changes": found.changes, "ask": found.ask, "suggested": found.suggested,
            "new_deployments": found.new_deployments, "reloaded": None, "radar_answered": None,
        }
        before = {_key(each): each for each in old}
        named = {_key(item) for item in body.sensors}
        written, tick_only = _written(new, before, kept, waiting, named, ticked, radar_of, radars)
        write_list = _writes(written, before, radars)  # what the save writes, as the dry run says it
        answer.update(writes=write_list, would_write=bool(write_list))
        pairs = {each.sensor_name: radars.pair(each) for each in written if each.sensor_type == "radars"}
        radars.shown = {**files, **pairs}  # the keys as the save leaves them
        if body.dry_run:
            return MountingOut(
                saved=False, sensors=_described(new, cameras, radar_of, open_rows, recorded, waiting, radars), **answer
            )
        if found.ask and body.moved is None:
            raise ApiError(
                409, "answer_needed", "Say whether the unit moved or turned, or was measured better, and save again."
            )
        if not written:
            return MountingOut(
                saved=True, sensors=_described(new, cameras, radar_of, open_rows, recorded, waiting, radars), **answer
            )

        starting = {_key(each) for each in found.new_deployments}
        saved_at = int(time.time() * 1000)
        corrected: list[tuple[DeploymentOut, Mounting]] = []
        for each in written:
            row = open_rows.get(_key(each))
            if _key(each) in starting or row is None or _six(row) == _six(each):
                continue
            try:
                app_state.nodered.correct_mounting(row.id, each.model_dump())
            except NodeRedError as error:
                # this row too: the call may have failed after Node-RED changed it (a timeout)
                _put_rows_back(app_state.nodered, [*corrected, (row, each)])
                raise _nodered_error(error) from None
            corrected.append((row, each))
        try:
            for each in written:
                config.set_sensor_mounting(each.sensor_type, each.sensor_name, each)
            for name, (inbound, outbound) in pairs.items():
                config.set_radar_cosine(name, inbound, outbound)
            save_config(app_state, config)  # before the store: a refused save leaves the store as it was
        except (ConfigError, ApiError) as error:
            _put_rows_back(app_state.nodered, corrected)
            if isinstance(error, ConfigError):
                raise config_error(error) from None
            raise
        places = Places(app_state.state)
        stored = dict(kept)  # the store as this save leaves it
        for each in written:
            if _key(each) in tick_only:
                places.set_tick(place.id, each.sensor_type, each.sensor_name, each.intersection)
                waiting[_key(each)] = waiting[_key(each)].model_copy(update={"intersection": each.intersection})
                continue  # still waits, so its `previous` is offered and `stored` is as _stored reads it
            # confirms what was waiting; a radar's row keeps the pair this save wrote, which a reset puts back as it is
            stored_pair = kept_pair(pairs[each.sensor_name]) if each.sensor_type == "radars" else (None, None)
            stored[_key(each)] = each.model_copy(update=dict(zip(COSINE_FIELDS, stored_pair, strict=True)))
            places.set_mounting(place.id, stored[_key(each)])
            waiting.pop(_key(each), None)
        # a camera this save doesn't write already has its radar's tick in its block; its store row takes it too, so a
        # reset that puts the camera's own values back brings back the file's tick, not an old one
        writes = {_key(each): each for each in written}
        for camera, radar in radar_of.items():
            if camera in writes or radar not in writes:
                continue
            held = waiting if camera in waiting else stored  # a waiting row as stored, not its heading alone
            tick = writes[radar].intersection
            if camera not in held or held[camera].intersection == tick:
                continue  # set_tick makes no row for a camera that has none
            places.set_tick(place.id, camera[0], camera[1], tick)
            held[camera] = held[camera].model_copy(update={"intersection": tick})
        for row, each in corrected:
            if row.heading_deg != each.heading_deg:
                places.record_correction(
                    place.id, row.id, "heading_deg", _heading_text(row.heading_deg), _heading_text(each.heading_deg),
                    None, "ui", admin.id,
                )
        places.affirm(place.id, app_state.clock.boot_id())
        if body.moved is not False:  # "measured better" says the view is the same
            _start_takes(
                app_state,
                [each.sensor_name for each in written
                 if each.sensor_type == "cameras" and _five(each) != _five(before[_key(each)])],
                "mounting",
            )
        changed = {name: pair for name, pair in pairs.items() if pairs_apart(pair, radars.file(name))}
    audit = Audit(app_state.state)
    audit.record(admin.id, "survey.mounting", place.id)
    for row, each in corrected:
        audit.record(admin.id, "survey.correct_mounting", _correction_detail(place.id, row, each))
    for name, pair in changed.items():
        audit.record(admin.id, "survey.radar_cosine", _cosine_detail(place.id, name, radars.file(name), pair))
    if starting:
        answer["reloaded"], latest = _poll_rows(
            app_state.nodered, place.id, lambda rows: starting <= _started(rows, saved_at)
        )
        if latest:
            open_rows = _open_rows(latest)
            # a row this save started has recorded nothing yet; `recorded` was read before it, by the old ids
            recorded = {**recorded, **{
                row.id: False for key, row in open_rows.items()
                if key in starting and row.started is not None and row.started >= saved_at
            }}
    reported = radars.reported
    if changed:  # after the lock and the wait for new rows, as a deploy waits
        answer["radar_answered"], latest = _wait_for_radars(app_state.nodered, changed, saved_at)
        if latest is not None:
            reported = latest
    after = _Radars(config.radar_cosines(), reported, stored)  # the pairs this save wrote stay the ones it writes
    return MountingOut(
        saved=True, sensors=_described(new, cameras, radar_of, open_rows, recorded, waiting, after), **answer
    )


router.add_api_route(
    "/{survey_id}/mounting", save_mounting, methods=["PUT"], response_model=MountingOut,
    route_class_override=_NamedRefusals,
)


# CSV import


def _sensor_columns(fields: list[str], sensors: list[SensorHeading]) -> tuple[dict, list[str]]:
    """Each sensor column's (sensor_type, sensor_name), from `<type>.<name>` or a `<name>` only one sensor has; and the
    columns that name no enabled sensor."""
    enabled = [(s.sensor_type, s.sensor_name) for s in sensors]
    columns, unknown = {}, []
    for field in fields:
        dotted = tuple(field.split(".", 1))
        if dotted in enabled and dotted not in columns.values():
            columns[field] = dotted
            continue
        matches = [key for key in enabled if key[1] == field]
        if len(matches) == 1 and matches[0] not in columns.values():
            columns[field] = matches[0]
        else:
            unknown.append(field)  # no such sensor, two with that name, or a sensor named twice
    return columns, unknown


def _parse_csv(text: str, sensors: list[SensorHeading], zones) -> tuple[list[ImportRow], list[ImportProblem]]:
    """The places a CSV describes and, by line, what is wrong with the rest; one problem per line, naming the column,
    never the value. A column headed exactly `timezone` after lon is the place's zone, never a sensor's; `zones()` is
    the device's list, read only when a line has a zone."""
    reader = csv.DictReader(io.StringIO(text))
    try:
        header = [field.strip() for field in (reader.fieldnames or [])]
    except csv.Error:
        return [], [ImportProblem(line=1, message="The first line isn't a CSV header.")]
    if header[:3] != ["description", "lat", "lon"]:
        return [], [ImportProblem(line=1, message="The first line must start with description,lat,lon.")]
    zone_columns = [index for index, field in enumerate(header) if index >= 3 and field == ZONE_COLUMN]
    if len(zone_columns) > 1:
        return [], [ImportProblem(line=1, message=f"Column {zone_columns[1] + 1} is a second timezone column.")]
    columns, unknown = _sensor_columns([field for field in header[3:] if field != ZONE_COLUMN], sensors)
    if unknown:
        # By position, not by name: a header cell can hold anything, and an error message repeats nothing sent.
        numbers = ", ".join(str(header.index(field) + 1) for field in unknown)
        return [], [ImportProblem(
            line=1, message=f"Column {numbers} doesn't name an enabled sensor (or names one twice).",
        )]
    reader.fieldnames = header
    rows, errors = [], []
    try:
        for record in reader:
            line = reader.line_num
            try:
                rows.append(_import_row(line, record, columns, zones))
            except ValueError as error:
                errors.append(ImportProblem(line=line, message=str(error)))
    except csv.Error:
        errors.append(ImportProblem(line=reader.line_num, message="This line isn't valid CSV."))
    return rows, errors


def _import_row(line: int, record: dict, columns: dict, zones) -> ImportRow:
    """One CSV record as a place; ValueError, with a message that names no value, for one that can't be."""
    try:
        lat, lon = exact(record.get("lat"), "lat"), exact(record.get("lon"), "lon")
    except ValueError as error:
        raise ValueError(f"{error}.") from None
    if (lat is None) != (lon is None):
        raise ValueError("Enter both lat and lon, or neither.")
    description = _description(record.get("description"))
    if description is not None and len(description) > TEXT_MAX:
        raise ValueError(f"The description is longer than {TEXT_MAX} characters.")
    headings = []
    for column, (sensor_type, sensor_name) in columns.items():
        text = (record.get(column) or "").strip()
        if not text:
            continue
        heading = point_centre(text)
        if heading is None and _DIGITS.fullmatch(text) and valid_heading(int(text)):
            heading = int(text)
        if heading is None:
            raise ValueError(f"The heading for {column} must be {CSV_HEADING_TEXT}.")
        headings.append(SensorHeading(sensor_type=sensor_type, sensor_name=sensor_name, heading_deg=heading))
    zone = (record.get(ZONE_COLUMN) or "").strip() or None
    if zone is not None and not _known_zone(zone, zones):
        raise ValueError("The time zone isn't one the device knows.")
    if record.get(None):
        raise ValueError("This line has more values than the header has columns.")
    return ImportRow(line=line, description=description, lat=lat, lon=lon, headings=headings, timezone=zone)

