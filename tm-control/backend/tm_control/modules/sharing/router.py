"""/api/v1/sharing: what the unit uploads, where, and what the owner agreed to.

GET (any signed-in user) follows config.yml first (follow.run), then says where the upload goes, which choices are
recorded for that server, and how the server last answered (from Node-RED's status; tm-control never contacts the
server). A viewer gets no host of an operator's own server and no token state. PUT (admins) saves the server and the
choices: under app.state.reconcile_lock, the store first follows config.yml (so a hand edit since the page was read
is what the save is judged against), then config.yml is written (the thingsboard: and sharing: blocks) and the
consent rows second, so a refused save records nothing; should the rows fail, the follow step writes the file back to
what the store holds. The location the server receives is one choice, `location` and its `size` (none, an approximate
area of one of five sizes, or the exact location), recorded as one `location` row with its level; nothing grants an
`exact_location` row any more (an old grant is only ever withdrawn), and a unit from before that has a granted one and
no `location` row reads as exact until its next save. The file's block is built from the choice with
follow.wanted_block, and the audit row names `location` among the changed fields, never a level or a size. The save
also sets the public map's places (_plan_places, judged before the file is written): `place_map` is the place in
use's display, named by its id (409 `place_changed` when another place is in use by the save), every stored display
is held to the level a save that leaves the map on asks for, 409 `places_change` asks first when that changes what
the map lists, and the displays are stored after the rows; the `sharing.update` audit row names `places`, never a
place, a kind, or a size, and a `survey.map` row after it names each display stored (the place's id, the kind, and the
size). GET also carries the map's counts, and for an admin the place in use's
choice. GET's target and level are in_force.read's.
Sharing by file (`target: "file"`, granted only while the public map is live; kept with the map unticked, and turned
off, whether or not) needs no token and records `file`'s share_data and public_map rows under the notice and no level;
the file gets the upload off with the maintainer's host and a block that says nothing is shared, and the places may
take any display, the street block included (FILE_LEVEL), stored for `file`. A save for a server withdraws by file's
choices, and a by-file save every server's. Turning by file off leaves Traffic Monitor's server in force, so the same
save clears every place's display.
POST /reviewed clears the review an upload found on asks for. For an admin, GET and PUT also carry `download` (the
download card's facts). POST /download (admins) takes the location a copy of the database carries (none, an approximate
area of one of five sizes, or the exact one), hands Node-RED the copy's request under a ticket, and answers a one-time
link to it; GET /download/preview answers the rows such a copy would hold for a few places. Both read the places after
the reconcile that GET /surveys runs (download.py).
GET /preview (admins) answers what the server would be sent for a location not yet saved, as the upload gate sends it
(sent.py); like the download preview it is never kept, audited, or logged.

No host, token, or notice version is logged, audited, or put in an error message: audit rows name the fields that
changed, never a value.
"""

import contextlib
import re
import time
from typing import Literal, NamedTuple

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from tm_control.adapters.nodered import NodeRedError
from tm_control.core.auth import Audit, User
from tm_control.core.errors import ApiError
from tm_control.core.secrets import THINGSBOARD_ACCESS_TOKEN
from tm_control.modules import Module
from tm_control.modules.auth.deps import client_ip, current_user, require_admin
from tm_control.modules.location import reconcile
from tm_control.modules.location.access import config_error, load_config, save_config
from tm_control.modules.location.areas import BodySize
from tm_control.modules.location.config import ConfigError, NodeRedConfig, PublicPlace, Upload
from tm_control.modules.location.places import MapDisplay, Places, Survey
from tm_control.modules.location.router import NODERED_MESSAGES, MapKind, require_map_choice
from tm_control.modules.secrets.router import SecretState, secret_state
from tm_control.modules.sharing import default, download, follow, in_force, public_map, sent
from tm_control.modules.sharing.consents import (
    DATABASE_LEVEL,
    FILE,
    FILE_LEVEL,
    LEGACY_EXACT,
    MAINTAINER,
    NOTICED,
    OWN_SERVER,
    Consent,
    Consents,
    Level,
    TargetKind,
    api_kind,
    exactness,
    normalize_host,
    target_key,
)
from tm_control.modules.sharing.download import (
    DEFAULT_SIZE,
    CopyPreview,
    DownloadFacts,
    DownloadIn,
    Location,
    QuerySize,
    Size,
)
from tm_control.modules.sharing.in_force import InForce
from tm_control.modules.sharing.sent import SentPreview
from tm_control.modules.sharing.server import ServerStatus, server_status

router = APIRouter(prefix="/sharing", tags=["sharing"])

# An own server's host as typed: a name or an address, with no scheme, port, or path (those are separate fields).
HOST = re.compile(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?")
# A change made on this page; deliberately not follow.CHANGED_NOTE ("... in config.yml"), which marks a hand edit.
CHANGED_NOTE = "the server changed"
# The settings an audit row may name, in the form's order.
FIELDS = ("target", "host", "protocol", "port", "enabled", "location", "public_map")


class ConsentOut(BaseModel):
    """The latest row recorded for a choice and the server the upload goes to; granted false with no row."""

    granted: bool
    at: str | None
    notice_version: str | None


class LocationOut(BaseModel):
    """The location the server receives, as the form shows it. With none in force it is an approximate location at
    the database's own size, not recorded."""

    location: Location
    size: Size  # 8 when the level has none
    recorded: bool  # a choice is in force for this server
    at: str | None
    notice_version: str | None


class DefaultLocation(BaseModel):
    """The device's default location, where the page's controls start. Never exact; `size` is 8 for none."""

    location: Literal["none", "approximate"]
    size: Size


class DefaultIn(BaseModel):
    location: Literal["none", "approximate"]
    size: BodySize = DEFAULT_SIZE  # kept only for an approximate location


class MapPlaces(BaseModel):
    """How many places are chosen to show on the public map, and how many of those the list doesn't hold, both 0
    while the map is off; and how many places hold a choice stored for the target in force (`off` included), listed
    or not and whether or not the map is on or live, which a change of target clears."""

    shown: int
    left_out: int
    stored: int


class MapPlace(BaseModel):
    """The place in use and where its choice for the public map starts: its own display, the device default (there is
    no other place in use to copy), held to the level in force."""

    survey_id: str
    display: Literal["off", "area", "exact"]
    size: Size
    source: Literal["own", "last_place", "default"]
    has_location: bool  # the place has a point


class SharingState(BaseModel):
    enabled: bool  # the upload is on (Share data)
    target: TargetKind | None  # the target in force (in_force.read); None without a host
    host: str | None  # the upload's, normalised; for a viewer, only the maintainer's
    protocol: Literal["http", "https"]
    port: int | None
    maintainer_host: str
    token: SecretState | None  # the ThingsBoard access token; None for a viewer
    share_data: ConsentOut
    location: LocationOut
    public_map: ConsentOut
    public_map_live: bool
    notice_version: str  # the current notice's
    notice_current: bool  # an own server, or Share data granted under the current notice
    review_needed: bool
    has_location: bool  # the place in use has a point in config.yml, which the exact location would send
    writable: bool  # the user may save (an admin)
    server: ServerStatus
    download: DownloadFacts | None  # the Download your data card's facts; None for a viewer
    default: DefaultLocation  # where the page's controls start; for every user
    map_places: MapPlaces  # for every user
    map_place: MapPlace | None  # the place in use's choice for the map; None for a viewer and with no place in use


class DownloadOut(BaseModel):
    url: str  # a one-time /storefiles link to the database


class NoticeOut(BaseModel):
    version: str
    markdown: str


class PlaceMapIn(BaseModel):
    """The place in use's display, named by the place it was chosen for (`GET /sharing`'s `map_place.survey_id`)."""

    survey_id: str
    display: MapKind
    size: BodySize


class SharingIn(BaseModel):
    target: TargetKind  # by file, host, protocol, port, location, and size are ignored
    host: str | None = Field(None, max_length=253)
    protocol: Literal["http", "https"] = "https"
    port: int | None = Field(None, ge=1, le=65535)
    enabled: bool
    location: Location
    size: BodySize = DEFAULT_SIZE  # kept only for an approximate location
    public_map: bool
    notice_version: str | None = Field(None, max_length=64)
    place_map: PlaceMapIn | None = None  # the place in use's display, set in the same save; only with public_map
    confirm_places: bool = False  # save though the public map's list changes (409 places_change otherwise)


def _invalid(message: str, field: str) -> ApiError:
    return ApiError(422, "validation", message, detail={"field": field})


# Reading


def _granted(found: Consent | None) -> bool:
    return found is not None and found.granted


def _consent_out(found: Consent | None) -> ConsentOut:
    if found is None:
        return ConsentOut(granted=False, at=None, notice_version=None)
    return ConsentOut(granted=found.granted, at=found.at, notice_version=found.notice_version)


def _level_row(latest: dict[str, Consent]) -> Consent | None:
    """The row the level in force comes from: the newest `location` row, or, with none, the old `exact_location`
    row (Consents.level reads it as exact)."""
    return latest.get("location") if "location" in latest else latest.get(LEGACY_EXACT)


def _location_out(latest: dict[str, Consent], level: Level | None) -> LocationOut:
    if level is None:
        return LocationOut(
            location=DATABASE_LEVEL.location, size=DATABASE_LEVEL.size, recorded=False, at=None, notice_version=None
        )
    row = _level_row(latest)
    return LocationOut(
        location=level.location,
        size=level.size if level.location == "approximate" else DEFAULT_SIZE,
        recorded=True,
        at=row.at,
        notice_version=row.notice_version,
    )


def _effective(level: Level | None) -> Level:
    """What the server receives for a level in force or, with none, the database's own size."""
    return DATABASE_LEVEL if level is None else level


def _notice_current(target: str | None, latest: dict[str, Consent], version: str) -> bool:
    if target is None:
        return False
    if target not in NOTICED:
        return True  # the notice doesn't apply to an operator's own server
    share = latest.get("share_data")
    return _granted(share) and share.notice_version == version


def _report(app_state) -> dict | None:
    """Node-RED's status, None when it doesn't answer."""
    try:
        return app_state.nodered.report()
    except NodeRedError:
        return None


def _default(app_state) -> DefaultLocation:
    level = default.read(app_state.state)
    return DefaultLocation(
        location=level.location, size=level.size if level.location == "approximate" else DEFAULT_SIZE
    )


def _map_facts(
    app_state, target: str | None, level: Level | None, on: bool, admin: bool
) -> tuple[MapPlaces, MapPlace | None]:
    """The map's counts, from the places the record chooses to show while the map is on and from the choices stored
    for `target`, and for an admin the place in use's choice (public_map.start, with no other place in use to copy)."""
    places = Places(app_state.state)
    surveys = places.list()
    listing = public_map.entries(surveys, level, target) if on else public_map.NOTHING
    mine = target is not None and public_map.chosen_for(app_state.state) == target
    stored = sum(1 for each in surveys if each.shown_as is not None) if mine else 0
    counts = MapPlaces(shown=listing.shown, left_out=listing.left_out, stored=stored)
    in_use = next((each for each in surveys if each.status == "in_use"), None)
    if not admin or in_use is None:
        return counts, None
    found, source = public_map.start(in_use.shown_as, None, default.read(app_state.state), level, target)
    return counts, MapPlace(
        survey_id=in_use.id,
        display=found.display,
        size=found.size,
        source=source,
        has_location=in_use.lat is not None and in_use.lon is not None,
    )


def _state(app_state, user: User, report: dict | None) -> SharingState:
    """The page's state. The target and the level are in_force.read's: by file while it is in force, else the
    upload's server. `enabled` is the upload's own (false by file), and `host` the upload's, which a viewer sees only
    when it is the maintainer's."""
    config = load_config(app_state)
    maintainer_host = app_state.manifest.sharing.maintainer_host
    upload = config.upload()
    host = normalize_host(upload.host)
    consents = Consents(app_state.state)
    found = in_force.read(consents, upload, maintainer_host)
    target = found.target
    latest = consents.latest(target) if target is not None else {}
    admin = user.role == "admin"
    place = config.deployment()  # the place in use, as Node-RED reads it
    notice_version = app_state.notice.version
    live = app_state.manifest.sharing.public_map_live
    map_places, map_place = _map_facts(app_state, target, found.level, found.map_on, admin)
    return SharingState(
        enabled=upload.enabled,
        target=api_kind(target),
        host=host if admin or target_key(host, maintainer_host) == MAINTAINER else None,
        protocol=upload.protocol,
        port=upload.port,
        maintainer_host=maintainer_host,
        token=secret_state(app_state, THINGSBOARD_ACCESS_TOKEN) if admin else None,
        share_data=_consent_out(latest.get("share_data")),
        # by file records no level: each copy carries its own, so none is shown as recorded
        location=_location_out(latest, None if target == FILE else found.level),
        public_map=_consent_out(latest.get("public_map")),
        public_map_live=live,
        notice_version=notice_version,
        notice_current=_notice_current(target, latest, notice_version),
        review_needed=consents.review_needed(),
        has_location=place.lat is not None and place.lon is not None,
        writable=admin,
        server=server_status(report, time.time()),
        download=download.facts(app_state, report, map_choices=live and found.sharing) if admin else None,
        default=_default(app_state),
        map_places=map_places,
        map_place=map_place,
    )


def _settings(app_state, upload: Upload, found: InForce) -> dict:
    """The file's and the store's settings, by the names in FIELDS, to tell what a save changed, for `found`, what is
    in force with `upload`. By file counts as sharing (`enabled`), and its location is None, each copy's own; else the
    location is the level the server receives (the database's size with no choice in force), compared and never
    named."""
    latest = Consents(app_state.state).latest(found.target) if found.target is not None else {}
    by_file = found.target == FILE
    return {
        "target": api_kind(found.target),
        "host": normalize_host(upload.host),
        "protocol": upload.protocol,
        "port": upload.port,
        "enabled": upload.enabled or by_file,
        "location": None if by_file else _effective(found.level),
        "public_map": _granted(latest.get("public_map")),
    }


# Checking a save


def _server_for(body: SharingIn, maintainer_host: str) -> tuple[str, str, Literal["http", "https"], int | None]:
    """(target key, host, protocol, port) the save is for. The maintainer's server, chosen or typed as an own one, is
    its host, https, and no port, whatever was sent; by file is the target `file` with the maintainer's host, https,
    and no port, the upload the file gets (off)."""
    if body.target == "file":
        return FILE, maintainer_host, "https", None
    if body.target == "own":
        host = (body.host or "").strip().lower()
        if HOST.fullmatch(host) is None:
            raise _invalid(
                "Enter the server's name or address only: no https://, no port, and no path. "
                "The port has its own field.",
                "host",
            )
        target = target_key(host, maintainer_host)
        if target != MAINTAINER:
            return target, host, body.protocol, body.port
    return MAINTAINER, maintainer_host, "https", None


def _check(app_state, body: SharingIn, target: str, protocol: str) -> None:
    """The checks that need no store. By file nothing is uploaded, so no token is asked for and the body's location
    isn't judged (it is ignored); whether the map must be live by file needs the record (_check_live_by_file)."""
    by_file = target == FILE
    live = app_state.manifest.sharing.public_map_live
    if body.enabled and not by_file and not app_state.secrets.is_set(THINGSBOARD_ACCESS_TOKEN):
        raise ApiError(409, "no_token", "Set the access token first.")
    if not body.enabled and not by_file and body.location == "exact":
        raise _invalid("Turn on Share data first.", "location")
    if not body.enabled and body.public_map:
        raise _invalid("Turn on Share data first.", "public_map")
    if not by_file and body.location == "exact" and protocol == "http":
        raise _invalid("The exact location is only sent over https.", "location")
    if body.public_map and not live and not by_file:
        raise ApiError(409, "map_not_live", "The public map isn't live yet.")
    if body.place_map is not None and not body.public_map:
        raise _invalid("Turn on the public map first.", "place_map")


def _check_live_by_file(app_state, body: SharingIn, latest: dict[str, Consent]) -> None:
    """By file with Share data on while the map isn't live, judged once the file has been followed (`latest` is `file`'s
    rows): a save that would grant by file is 409 `map_not_live`, and one that keeps it is taken, though not with the
    public map ticked, which is 409 `map_not_live` as for a server. Turning by file off is taken whether or not. Both
    come before the notice's 422."""
    if not body.enabled or app_state.manifest.sharing.public_map_live:
        return
    if not _granted(latest.get("share_data")):
        raise ApiError(409, "map_not_live", "Sharing by file isn't offered until the public map is live.")
    if body.public_map:
        raise ApiError(409, "map_not_live", "The public map isn't live yet.")


def _wanted_level(body: SharingIn, target: str) -> Level | None:
    """The level the save asks for: None with Share data off, and by file, which records none. A size is kept for an
    approximate location only."""
    if not body.enabled or target == FILE:
        return None
    return Level(body.location, body.size if body.location == "approximate" else None)


def _check_notice(
    body: SharingIn,
    target: str,
    latest: dict[str, Consent],
    wanted: dict[str, bool],
    level: Level | None,
    level_now: Level | None,
    version: str,
) -> None:
    """The maintainer's server or by file (NOTICED), Share data on: the current notice version is needed only when the
    save turns Share data on or the map on, or chooses a more exact level than the one in force (the database's size
    when none is; by file has no level, so never). A save that leaves the version out and only keeps or coarsens the
    choices or withdraws them passes, whatever notice they were given under (a new notice asks again without pausing
    sharing; only added data waits). A save that leaves the version out also passes while Share data is granted under
    the current notice."""
    if target not in NOTICED or not body.enabled:
        return
    if body.notice_version == version:
        return
    if body.notice_version is None:
        if _notice_current(target, latest, version):
            return
        more = level is not None and exactness(level) > exactness(_effective(level_now))
        if not (more or any(wanted[name] and not _granted(latest.get(name)) for name in ("share_data", "public_map"))):
            return
    raise _invalid("That isn't the current notice. Reload the page to read it.", "notice_version")


def _record(
    consents: Consents,
    target: str,
    latest: dict[str, Consent],
    wanted: dict[str, bool],
    level: Level | None,
    level_now: Level | None,
    version: str,
    kept_version: str | None,
    user_id: int,
    regrant: bool = True,
) -> bool:
    """Withdraw every choice for any other server, record each choice for this one that changed, and clear the
    review. A grant records `version`, and with `regrant` a grant under an older notice is recorded again under it;
    without, a grant that is already on keeps its row. A level that changes without `regrant` is recorded under the
    notice the choices before it were read under (`kept_version`). A withdrawal keeps the version of the grant it
    withdraws, as withdraw_all. The level is one `location` row, with its level and size; nothing grants an old
    `exact_location` row, and one still granted is only ever withdrawn. By file turned off withdraws all its rows in
    one transaction (withdraw_all), so a failed write never leaves its public map granted alone. True when a
    `location` row was recorded (granted or withdrawn), for the audit row."""
    for other in consents.targets():
        if other != target:
            consents.withdraw_all(other, user_id, CHANGED_NOTE)
    if target == FILE and not wanted["share_data"]:
        consents.withdraw_all(FILE, user_id, None)  # by file has no level: nothing below is left to record
        consents.set_review_needed(False)
        return False
    found = latest.get("share_data")
    if wanted["share_data"]:
        if not _granted(found) or (regrant and found.notice_version != version):
            consents.record(target, "share_data", True, version, user_id)
    elif _granted(found):
        consents.record(target, "share_data", False, found.notice_version, user_id)

    row = _level_row(latest)
    wrote_location = False
    if level is not None:
        # An old exact_location row is no `location` row: a save that keeps it writes the first one.
        kept = level_now == level and "location" in latest
        if not kept or (regrant and row.notice_version != version):
            recorded = version if regrant else (row.notice_version if _granted(row) else kept_version)
            consents.record(target, "location", True, recorded, user_id, level=level)
            wrote_location = True
    elif level_now is not None:
        consents.record(
            target, "location", False, row.notice_version, user_id,
            level=Level(row.level or level_now.location, row.size),
        )
        wrote_location = True

    found = latest.get("public_map")
    if wanted["public_map"]:
        if not _granted(found) or (regrant and found.notice_version != version):
            consents.record(target, "public_map", True, version, user_id)
    elif _granted(found):
        consents.record(target, "public_map", False, found.notice_version, user_id)
    consents.set_review_needed(False)
    return wrote_location


class _PlacesPlan(NamedTuple):
    """What a save does to the public map's places: the block's list (None when the save leaves the map off) and the
    displays to store, each one the store doesn't hold already."""

    listing: dict[str, PublicPlace] | None
    store: dict[str, MapDisplay]


def _unchosen(surveys: list[Survey]) -> list[Survey]:
    return [each.model_copy(update={"map_display": None, "map_size": None}) for each in surveys]


def _plan_places(app_state, body: SharingIn, target: str, level: Level | None, old: InForce) -> _PlacesPlan:
    """Judge a save's effect on the public map's places before anything is written. The places are judged as stored,
    or with every display dropped when they were chosen for another server than this save's (the save clears them).
    `place_map` sets the place in use's display under the level and server this save asks for: 409 `no_place`, 409
    `place_changed` when it names another place than the one in use (an id the store doesn't know included: the save
    isn't addressed to a place, so there is no 404), 409 `no_location`, 422 with the field `place_map`. A save that
    leaves the map off changes no display. One that leaves it on holds every display to the level (public_map.changes)
    and, unless `confirm_places`, answers 409 `places_change` when that lists a place not listed now (other than its
    own), takes a larger area, or turns a place off. `level` is the level the places are held to (FILE_LEVEL by
    file). "Listed now" is what the record lists before the save for `old`, what was in force after the follow step
    (in_force.read): by file the file holds no list, so it is what a copy would list."""
    state = app_state.state
    surveys = Places(state).list()
    chosen_for = public_map.chosen_for(state)
    judged = _unchosen(surveys) if chosen_for is not None and chosen_for != target else surveys
    own: dict[str, MapDisplay] = {}
    if body.place_map is not None:
        in_use = next((each for each in judged if each.status == "in_use"), None)
        if in_use is None:
            raise ApiError(409, "no_place", "No place is in use.")
        if body.place_map.survey_id != in_use.id:
            raise ApiError(409, "place_changed", "The place in use changed. Reload the page and try again.")
        chosen = MapDisplay(body.place_map.display, body.place_map.size)
        require_map_choice(in_use, chosen, level, target, "place_map")
        own[in_use.id] = chosen
    if not body.public_map:
        return _PlacesPlan(None, {})
    listed_now = public_map.entries(surveys, old.level, old.target).places if old.map_on else {}
    found = public_map.changes(judged, listed_now, level, target, own)
    if not body.confirm_places and (found.shown or found.resized or found.turned_off):
        raise ApiError(
            409, "places_change", "Saving this changes what the public map shows.",
            detail={"shown": found.shown, "resized": found.resized, "turned_off": found.turned_off},
        )
    stored = {each.id: each.shown_as for each in judged}
    return _PlacesPlan(
        found.listing.places,
        {survey_id: shown for survey_id, shown in found.displays.items() if stored.get(survey_id) != shown},
    )


# Routes


@router.get("", response_model=SharingState)
def get_sharing(request: Request, user: User = Depends(current_user)):
    """Where the upload goes and what is shared, after config.yml is followed. Node-RED not answering isn't an error:
    the server's state is unknown."""
    app_state = request.app.state
    report = _report(app_state)
    with app_state.reconcile_lock:
        try:
            follow.run(app_state)
        except ConfigError as error:
            raise config_error(error) from None
        return _state(app_state, user, report)


@router.get("/notice", response_model=NoticeOut)
def get_notice(request: Request, user: User = Depends(current_user)):
    notice = request.app.state.notice
    return NoticeOut(version=notice.version, markdown=notice.markdown)


@router.put("", response_model=SharingState)
def save_sharing(body: SharingIn, request: Request, admin: User = Depends(require_admin)):
    """Save the server and the choices, and the public map's places: config.yml first, the consent rows second, the
    places' displays third. Changing the server (by file included) withdraws every choice recorded for any other one
    and clears every place's display, and so does turning by file off: the displays are kept only when chosen both for
    the save's server and for the one in force once the rows are written (in_force.read). Everything is judged before
    the file is written (_plan_places), so a refused save, the 409 `places_change` included, saves nothing; should the
    rows or the displays fail, the follow step writes the file back to what the store holds.

    By file (`target: "file"`) the file gets the upload off with the maintainer's host, https, and no port, and a
    block that says nothing is shared; the rows are `file`'s, with no level, and the places are held to FILE_LEVEL
    and stored for `file`, with no list in the block (each copy carries its own)."""
    app_state = request.app.state
    maintainer_host = app_state.manifest.sharing.maintainer_host
    target, host, protocol, port = _server_for(body, maintainer_host)
    by_file = target == FILE
    _check(app_state, body, target, protocol)
    notice_version = app_state.notice.version
    version = notice_version if target in NOTICED else OWN_SERVER  # what the rows for this target record
    wanted = {"share_data": body.enabled, "public_map": body.public_map}
    level = _wanted_level(body, target)
    consents = Consents(app_state.state)
    with app_state.reconcile_lock:
        # The store first follows the file, so a hand edit since the page was read (the upload turned off, another
        # server) is recorded before the save is judged against it.
        try:
            follow.run(app_state)
        except ConfigError as error:
            raise config_error(error) from None
        latest = consents.latest(target)
        level_now = consents.level(target)
        if by_file:
            _check_live_by_file(app_state, body, latest)
        _check_notice(body, target, latest, wanted, level, level_now, notice_version)
        # Without the version a save keeps the grants as they are, under the notice they were given under
        regrant = target not in NOTICED or body.notice_version is not None
        config = load_config(app_state)
        upload = config.upload()
        old = in_force.read(consents, upload, maintainer_host)  # what is in force before anything is written
        old_share = consents.latest(old.target).get("share_data") if old.target is not None else None
        before = _settings(app_state, upload, old)
        plan = _plan_places(app_state, body, target, FILE_LEVEL if by_file else level, old)

        # The file, from the state the rows below will record.
        share = None
        if body.enabled:
            kept = latest.get("share_data")
            share_version = kept.notice_version if _granted(kept) and not regrant else version
            share = Consent(
                consent="share_data", granted=True, notice_version=share_version, at="", user_id=admin.id, note=None
            )
        if by_file:  # nothing is uploaded: the block of a device that shares nothing
            block = follow.wanted_block(MAINTAINER, host, None, None, config.deployment(), False)
        else:
            block = follow.wanted_block(
                target, host, share, level, config.deployment(), wanted["public_map"], plan.listing
            )
        try:
            config.set_upload(body.enabled and not by_file, host, protocol, port)
            config.set_sharing(block)
        except ConfigError as error:
            raise config_error(error) from None
        save_config(app_state, config)

        # The rows, then the displays: kept only when chosen both for the save's server and for the one in force once
        # the rows are written (they differ when the save is by file with Share data off, which leaves Traffic
        # Monitor's server in force), then this save's stored. Should either fail, the follow step writes the file
        # back to what the store holds, so a choice in the file without its row or its display is undone at once, not
        # at the next GET.
        try:
            wrote_location = _record(
                consents, target, latest, wanted, level, level_now, version,
                share.notice_version if share is not None else None, admin.id, regrant,
            )
            now = in_force.read(consents, config.upload(), maintainer_host)
            cleared = public_map.forget_other(app_state.state, target)
            if now.target != target:
                cleared += public_map.forget_other(app_state.state, now.target)
            if plan.store:
                public_map.store(app_state.state, target, plan.store)
        except Exception:
            with contextlib.suppress(Exception):  # the first error is the one to raise
                follow.run(app_state)
            raise

        # Read as `before` was, from what is in force now: by file turned off reads as the maintainer's, not sharing
        after = _settings(app_state, config.upload(), now)
        # `location` is named when the level the server receives changes (to or from by file too) and when a
        # `location` row is recorded or withdrawn (the first save of the default, a legacy exact row written as the
        # first `location` row)
        changed = [
            name for name in FIELDS if before[name] != after[name] or (name == "location" and wrote_location)
        ]
        if cleared or plan.store:
            changed.append("places")  # never a place, a kind, or a size
        if regrant and old.target == target and before["enabled"] and body.enabled and _granted(old_share) and (
            old_share.notice_version != version
        ):
            changed.append("notice_version")
        audit = Audit(app_state.state)
        audit.record(admin.id, "sharing.update", ",".join(changed) or None)
        # Then one `survey.map` row for each display stored, as a deploy and PUT /surveys/{id}/map write it. Displays
        # cleared because the server changed get none: `sharing.update` names `target` or `host` beside `places`.
        for survey_id, shown in plan.store.items():
            audit.record(admin.id, "survey.map", f"{survey_id} display={shown.display} size={shown.size}")
    report = _report(app_state)
    with app_state.reconcile_lock:
        return _state(app_state, admin, report)


@router.put("/default", response_model=SharingState)
def save_default(body: DefaultIn, request: Request, admin: User = Depends(require_admin)):
    """Keep the default location: none, or an approximate one of one of the five sizes (422 for the exact location or
    any other size). It is only where the page's controls start: nothing is written to config.yml, no consent row is
    recorded, and what any server receives doesn't change. The audit row's detail is `none` or `approximate size=<n>`."""
    app_state = request.app.state
    level = Level("none", None) if body.location == "none" else Level("approximate", body.size)
    default.write(app_state.state, level)
    Audit(app_state.state).record(
        admin.id, "sharing.default", "none" if level.location == "none" else f"approximate size={level.size}"
    )
    report = _report(app_state)
    with app_state.reconcile_lock:
        return _state(app_state, admin, report)


def _chosen_map(app_state, location: str, size: int) -> dict | None:
    """The public map's choices a copy of this kind carries (download.map_part), from config.yml's upload, the record,
    the manifest's public_map_live, and the places; None when the file can't be read."""
    try:
        config = NodeRedConfig(app_state.config_path)
    except ConfigError:
        return None
    found = in_force.read(Consents(app_state.state), config.upload(), app_state.manifest.sharing.maintainer_host)
    return download.map_part(
        Places(app_state.state).list(), location, size, found, app_state.manifest.sharing.public_map_live
    )


@router.post("/download", response_model=DownloadOut)
def start_download(body: DownloadIn, request: Request, response: Response, admin: User = Depends(require_admin)):
    """A one-time link to a copy of the database that carries no location, an approximate one (an area of `size` for
    each place the device has been at that has a location), or the exact one, for the Sharing page's Download your
    data card. The places are read after the reconcile; Node-RED is handed the copy's request first and makes the
    copy when the link is fetched. The body's `pictures` (stored picture ids, each once, none by default) puts those
    pictures in the archive, and `looked` must then be true: 422 otherwise. A picture that is gone is 409
    `picture_gone`, too little free space 409 `no_space`, two pictures that would have one file name 409
    `same_name`, and a Node-RED that doesn't take the pictures 502 `nodered_old`. While the public map is live and the
    device is sharing, a copy with a location carries the map's choices (download.map_part), and a Node-RED that
    doesn't take them is 502 `nodered_old` too. The audit row's detail is the choice and the count of places, then
    ` map_places=<n>` when it carries the map's choices and ` pictures=<n>` when it carries pictures, never a picture,
    a place, or a host; the link is in no log."""
    app_state = request.app.state
    try:
        reconcile.ensure(app_state, admin.id)
    except ConfigError as error:
        raise config_error(error) from None
    chosen_map = _chosen_map(app_state, body.location, body.size)
    url, detail = download.link(app_state, admin, client_ip(request), body, chosen_map)
    Audit(app_state.state).record(admin.id, "sharing.download", detail)
    response.headers["Cache-Control"] = "no-store"
    return {"url": url}


@router.get("/download/preview", response_model=CopyPreview)
def preview_download(
    request: Request,
    response: Response,
    location: Location,
    size: QuerySize = DEFAULT_SIZE,
    admin: User = Depends(require_admin),
):
    """The rows the copy would hold for up to three places, the one in use first (with or without a location), from
    the request POST /download would post, the deployment rows being the ones the database holds (read from Node-RED).
    Nothing is kept or audited."""
    app_state = request.app.state
    try:
        reconcile.ensure(app_state, admin.id)
    except ConfigError as error:
        raise config_error(error) from None
    places = Places(app_state.state)
    in_use = places.in_use()
    located = places.located()
    try:
        rows = download.stored_rows(app_state.nodered, download.shown(located, in_use))
    except NodeRedError as error:
        raise ApiError(502, "nodered_error", NODERED_MESSAGES.get(error.code, "Node-RED answered an error.")) from None
    response.headers["Cache-Control"] = "no-store"
    return download.preview(located, in_use, location, size, rows, _chosen_map(app_state, location, size))


@router.get("/preview", response_model=SentPreview)
def preview_sent(
    request: Request,
    response: Response,
    location: Location,
    size: QuerySize = DEFAULT_SIZE,
    admin: User = Depends(require_admin),
):
    """What the server would be sent for this location, not yet saved: the location parts of the deployments
    attribute for the place the file names, from the rows the database holds (read from Node-RED) and the block a save
    would write (sent.py). Nothing is kept, audited, or logged: the answer holds coordinates."""
    app_state = request.app.state
    try:
        reconcile.ensure(app_state, admin.id)
    except ConfigError as error:
        raise config_error(error) from None
    config = load_config(app_state)
    place = config.deployment()
    enabled = {(sensor.sensor_type, sensor.sensor_name) for sensor in config.sensors()}
    try:
        rows = sent.open_rows(app_state.nodered, place.survey_id, enabled)
    except NodeRedError as error:
        raise ApiError(502, "nodered_error", NODERED_MESSAGES.get(error.code, "Node-RED answered an error.")) from None
    response.headers["Cache-Control"] = "no-store"
    return sent.preview(place, Level(location, size if location == "approximate" else None), rows)


@router.post("/reviewed", status_code=204, response_class=Response)
def mark_reviewed(request: Request, admin: User = Depends(require_admin)):
    """The admin reviewed an upload found on (the Status page's "Review sharing")."""
    app_state = request.app.state
    Consents(app_state.state).set_review_needed(False)
    Audit(app_state.state).record(admin.id, "sharing.reviewed")
    return Response(status_code=204)


module = Module("sharing", router)  # in MODULES after location's (see this package's __init__.py)
