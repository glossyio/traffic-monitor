"""The Sharing page's download card: what it shows an admin, the copy of the database it makes a link to, and what that
copy would hold.

The size is Node-RED's (its status's database_bytes, read for the server's state already); the control app never opens
tmdb. The copy is made by Node-RED when the link is fetched: this module works out the copy's request (the location it
carries and, for each place the device has been at that has one, the point or the area that holds it: the square rule
is square.py's, and Node-RED does no geometry), posts it under a ticket, and makes the one-time link as
POST /auth/download-link makes one, for the name `tmdb-copy-<ticket>` that "Validate filenames, setup tar" claims the
request by. `preview` is the same request shown as the rows the copy would hold for a few places, the `deployment`
rows being the ones the database holds (`stored_rows` reads them from Node-RED).

While the public map is live and the device is sharing, a copy with a location also carries the public map's choices
(`map_part`): the kind of server they are for (never its host), the notice Share data was granted under, whether the
map is on, and the places the map lists, each held to the coarser of the server's level and the copy's own. Node-RED
writes them into the copy's `sharing_consent` and `survey_public_map` tables, and a Node-RED that doesn't say it took
them starts no download. Nothing here logs a coordinate, a ticket, a host, or a link.
"""

import math
import secrets
import time
from collections.abc import Sequence
from typing import Annotated

from pydantic import BaseModel, Field, StrictBool, StringConstraints, model_validator

from tm_control.adapters.nodered import NodeRedError
from tm_control.core.auth import DOWNLOAD_PATH, DOWNLOAD_TOKEN, User
from tm_control.core.errors import ApiError
from tm_control.modules.location.areas import DEFAULT_SIZE, AreaSize, BodySize, Location, QuerySize, Size
from tm_control.modules.location.places import Places, Survey
from tm_control.modules.location.router import NODERED_MESSAGES
from tm_control.modules.location.square import SIZES, across_m, area
from tm_control.modules.pictures.errors import storage_error
from tm_control.modules.pictures.handover import SameName
from tm_control.modules.sharing import public_map
from tm_control.modules.sharing.consents import DATABASE_LEVEL, NOTICED, Level, exactness
from tm_control.modules.sharing.in_force import InForce

# The tables a copy adds (Node-RED's "write locations into the copy" creates them; a test ties the names together)
APPROXIMATE_TABLE = "survey_approximate_location"
EXACT_TABLE = "survey_exact_location"
MAP_TABLE = "survey_public_map"  # the public map's places, when the copy carries the map's choices
CONSENT_TABLE = "sharing_consent"  # the one row saying what those choices were made for
PREVIEW_PLACES = 3  # how many places the preview shows rows for

PictureId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")]  # a stored picture's id


class DownloadFacts(BaseModel):
    database_bytes: int | None  # None when Node-RED didn't answer or gave anything but a whole number from 0
    exact_places: int  # the places in use or used that have both coordinates
    pictures: int  # the reference pictures kept on the device, which the card's box counts
    areas: list[AreaSize]  # the sizes' widths; empty when no place has a location
    map_choices: bool  # a copy with a location carries the public map's choices (the map is live and sharing is on)


class DownloadIn(BaseModel):
    location: Location
    size: BodySize = DEFAULT_SIZE  # matters only for an approximate location
    # Neither key shows a default in the API description, so the UI's typed client keeps them optional (a client that
    # never heard of pictures is still a valid one); the defaults are the model's.
    pictures: list[PictureId] = Field(default_factory=list)  # the reference pictures the archive carries, each once
    looked: StrictBool = Field(False, json_schema_extra=lambda schema: schema.pop("default", None))  # saw both views

    @model_validator(mode="after")
    def _each_picture_once_and_looked_at(self):
        if len(set(self.pictures)) != len(self.pictures):
            raise ValueError("each picture can be included once")
        if self.pictures and not self.looked:
            raise ValueError("pictures are included only after looking at them")
        return self


class PreviewTable(BaseModel):
    name: str
    columns: list[str]
    rows: list[list[str | float | int | None]]


class CopyPreview(BaseModel):
    tables: list[PreviewTable]
    more_places: int  # the located places past the ones shown


def database_bytes(report: dict | None) -> int | None:
    """The report's database_bytes when it is a whole number from 0 up; anything else is no size, not an error (an
    older Node-RED leaves the key out)."""
    if not isinstance(report, dict):
        return None
    size = report.get("database_bytes")
    if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
        return size
    return None


def facts(app_state, report: dict | None, map_choices: bool = False) -> DownloadFacts:
    """The card's facts. `map_choices` is the caller's: whether the public map is live and the device is sharing, so
    that a copy with a location carries the map's choices (map_part)."""
    # The store as it is, without the reconcile GET /surveys runs: POST /sharing/download runs it before it reads them.
    located = Places(app_state.state).located()  # in use first, so the first is the place in use when it has a point
    return DownloadFacts(
        database_bytes=database_bytes(report),
        exact_places=len(located),
        pictures=app_state.pictures.total()[0],
        areas=[AreaSize(size=size, across_m=across_m(located[0].lat, size)) for size in SIZES] if located else [],
        map_choices=map_choices,
    )


def copy_request(places: list[Survey], location: str, size: int) -> dict:
    """What Node-RED is asked to write into a copy: the location, whether the copy's deployment rows keep the rounded
    location they were stored with, and the places (the ones the device has been at that have a point: see
    Places.located). None carries no place. An approximate location carries the area of `size` that holds each point,
    and at size 32, which is wider than the rounding, the rows are emptied. The exact one carries the points."""
    if location == "none":
        return {"location": "none", "rounded_rows": False, "places": []}
    if location == "exact":
        return {
            "location": "exact",
            "rounded_rows": True,
            "places": [{"survey_id": place.id, "lat": place.lat, "lon": place.lon} for place in places],
        }
    held = []
    for place in places:
        found = area(place.lat, place.lon, size)
        held.append({"survey_id": place.id, "lat": found.lat, "lon": found.lon, "radius_m": found.radius_m})
    return {"location": "approximate", "rounded_rows": size != 32, "places": held}


def map_part(surveys: Sequence[Survey], location: str, size: int, found: InForce, live: bool) -> dict | None:
    """The public map's choices a copy carries, as Node-RED's "tm-internal: validate database copy" takes them, or None
    for a copy that carries none: the map isn't `live` on this device, the copy has no location, the device isn't
    sharing, or the upload has no server. `found` is in_force.read's answer and `surveys` the places in the list's
    order (Places.list). The consent names the kind of server only (`maintainer` for Traffic Monitor's server and for
    sharing by file, whose copy never says `file`, and `own`; never a host), the copy's location, whether the map is
    on, and the notice Share data was granted under. While the map is on, the places are the server's list
    (public_map.entries at the server's level, the database's size when none is in force, at most public_map.MOST),
    each held to the coarser of the copy's level and the server's: an approximate copy lists no area smaller than its
    own and no block, never a place the server's list leaves out, and a server that receives no location lists none.
    By file the server's level is exact, so the copy's own choice is the one that holds. While the map is off there is
    no place. Nothing is read or written."""
    if not live or location == "none" or not found.sharing or found.target is None:
        return None
    places = []
    if found.map_on:
        copy_level = Level("exact", None) if location == "exact" else Level("approximate", size)
        server_level = DATABASE_LEVEL if found.level is None else found.level
        level = min(copy_level, server_level, key=exactness)  # the coarser
        # The server's list first, capped at MOST, then only those places held to the coarser level: holding first
        # would drop a block and give its slot to a place past the server's MOST.
        server = public_map.entries(surveys, server_level, found.target).places
        listed = [place for place in surveys if place.id in server]
        for survey_id, place in public_map.entries(listed, level, found.target).places.items():
            places.append({"survey_id": survey_id, "mode": place.mode, "lat": place.lat, "lon": place.lon,
                           "radius_m": place.radius_m})
    return {
        "consent": {
            "target": "maintainer" if found.target in NOTICED else "own",
            "location": location,
            "public_map": found.map_on,
            "notice_version": found.notice_version,
        },
        "places": places,
    }


def shown(located: list[Survey], in_use: Survey | None) -> list[Survey]:
    """The places a preview shows rows for: the place in use first, whether or not it has a location, then the
    located places in their list's order, the first few."""
    first = [] if in_use is None else [in_use]
    return [*first, *(place for place in located if in_use is None or place.id != in_use.id)][:PREVIEW_PLACES]


def _number(value) -> float | None:
    return value if not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value) else None


def _precision(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def stored_rows(nodered, places: list[Survey]) -> dict[str, list[tuple[float | None, float | None, int | None]]]:
    """For each place, the location its deployment rows hold in the database: `(lat, lon, location_precision)` for
    each different value, the newest row's first. A row keeps the location it was stored with, so a place can hold
    more than one, or none (an empty list: no row names it). Node-RED answers a place's rows oldest first, by start
    time. A NodeRedError is raised on."""
    found = {}
    for place in places:
        values = []
        for row in reversed(nodered.deployments(place.id)):
            value = (_number(row.get("lat")), _number(row.get("lon")), _precision(row.get("location_precision")))
            if value not in values:
                values.append(value)
        found[place.id] = values
    return found


def preview(
    located: list[Survey],
    in_use: Survey | None,
    location: str,
    size: int,
    rows: dict[str, list[tuple[float | None, float | None, int | None]]],
    chosen_map: dict | None = None,
) -> CopyPreview:
    """The rows a copy of this kind would hold for the first few places, the one in use first: the deployment table's
    place, location, and precision columns, and the table the copy adds, from the same request the download posts.
    `located` is Places.located(), and `rows` is stored_rows' answer for `shown(located, in_use)`. The deployment rows
    are the database's own: each different value a place's rows hold, or one empty row when the copy empties them. A
    place in use with no location is shown by its deployment rows only, since the request, like the download's, holds
    only located places; `more_places` counts the located places not shown. A place no row names has none there and
    none in the added table, as the writer leaves it out. With `chosen_map` (map_part's answer: the copy carries the
    public map's choices) the two tables the copy adds for it come last, the record's one row (`public_map` as 1 or 0)
    and the places of the map part that are shown and that a row names, in the map part's order."""
    held = shown(located, in_use)
    ids = {place.id for place in located}
    request = copy_request([place for place in held if place.id in ids], location, size)
    deployment = []
    for place in held:
        if not rows.get(place.id):
            continue
        if request["rounded_rows"]:
            deployment.extend([place.id, *value] for value in rows[place.id])
        else:
            deployment.append([place.id, None, None, None])
    tables = [PreviewTable(name="deployment", columns=["survey_id", "lat", "lon", "location_precision"],
                           rows=deployment)]
    if location != "none":
        columns = ["survey_id", "lat", "lon", *(["radius_m"] if location == "approximate" else [])]
        tables.append(PreviewTable(
            name=APPROXIMATE_TABLE if location == "approximate" else EXACT_TABLE,
            columns=columns,
            rows=[[place[column] for column in columns] for place in request["places"] if rows.get(place["survey_id"])],
        ))
    if chosen_map is not None:
        consent, listed = chosen_map["consent"], chosen_map["places"]
        columns = ["target", "location", "public_map", "notice_version"]
        tables.append(PreviewTable(
            name=CONSENT_TABLE, columns=columns,
            rows=[[int(consent[column]) if column == "public_map" else consent[column] for column in columns]],
        ))
        named = {place.id for place in held if rows.get(place.id)}
        columns = ["survey_id", "mode", "lat", "lon", "radius_m"]
        tables.append(PreviewTable(
            name=MAP_TABLE, columns=columns,
            rows=[[place[column] for column in columns] for place in listed if place["survey_id"] in named],
        ))
    return CopyPreview(tables=tables, more_places=len(located) - sum(place.id in ids for place in held))


def _gone() -> ApiError:
    return ApiError(409, "picture_gone",
                    "A picture you included is no longer on the device. Reload the page and choose again.")


def _chosen(app_state, body: DownloadIn):
    """Each picture the body names as the store holds it now, with its files read: (row, take) pairs, in the body's
    order. The take holds the place's point only in an exact copy, and only when the place has one. A picture with no
    row, or with either file gone, is 409 picture_gone; a disk error is storage_error, which names nothing."""
    places = Places(app_state.state)
    chosen = []
    for picture_id in body.pictures:
        stored = app_state.pictures.get(picture_id)
        if stored is None:
            raise _gone()
        place = places.get(stored.survey_id) if body.location == "exact" else None
        point = (place.lat, place.lon) if place is not None and place.lat is not None and place.lon is not None \
            else None
        try:
            shot = app_state.pictures.shot(stored, point)
        except FileNotFoundError:
            raise _gone() from None
        except OSError as error:
            raise storage_error(error) from None
        if shot is None:
            raise _gone()
        chosen.append((stored, shot))
    return chosen


def _folder(app_state, body: DownloadIn, chosen) -> str:
    """The hand-over folder of the chosen pictures, and its name. Nothing is left of it when it can't be made."""
    if not app_state.pictures.has_room():
        raise ApiError(409, "no_space",
                       "There isn't enough free space on the device to prepare the pictures for this download.")
    try:
        return app_state.handover.make(chosen, body.location == "exact")
    except SameName:
        raise ApiError(409, "same_name",
                       "Two of the pictures you included would have the same file name. Leave one of them out."
                       ) from None
    except FileNotFoundError:  # a stored file went between the look above and the link
        raise _gone() from None
    except OSError as error:
        raise storage_error(error) from None


def link(
    app_state, admin: User, address: str, body: DownloadIn, chosen_map: dict | None = None
) -> tuple[str, str]:
    """A one-time /storefiles link to a copy of the database of the kind asked for, and the audit row's detail.

    Node-RED is handed the copy's request first, under the ticket the link names, so a stopped or older Node-RED is a
    message on the card, not nginx's error page after the browser has left. Nothing is made until it has taken it.

    With pictures, each must be a stored picture with both files, there must be room, and a hand-over folder of them
    is made and its name goes on the request. Node-RED says it took the pictures, or no download starts: flows from
    before the pictures ignore them and would give an archive without. The folder goes at any failure after it is made.

    `chosen_map` is map_part's answer for this copy. When it is not None it goes on the request as `map`, Node-RED
    must say it took it, or no download starts (flows from before the map part ignore the key), and the audit detail
    counts its places. Nothing here names a picture, a folder, a path, a place, or a host."""
    places = Places(app_state.state).located()
    if body.location == "exact" and not places:
        raise ApiError(
            409,
            "no_exact_locations",
            "No place this device has been at has a location, so a copy can't hold an exact one.",
        )
    chosen = _chosen(app_state, body)
    name = _folder(app_state, body, chosen) if chosen else None
    try:
        ticket = secrets.token_hex(16)
        request = copy_request(places, body.location, body.size)
        if name is not None:
            request["pictures"] = name
        if chosen_map is not None:
            request["map"] = chosen_map
        try:
            took = app_state.nodered.keep_copy(ticket, request)
        except NodeRedError as error:
            text = NODERED_MESSAGES.get(error.code, "Node-RED answered an error.")
            raise ApiError(502, "nodered_error", f"The download wasn't started. {text}") from None
        if name is not None and not took.pictures:
            raise ApiError(
                502,
                "nodered_old",
                "The download wasn't started. Node-RED on this device is older than the control app and can't add "
                "pictures. Finish the software update, or download without pictures.",
            )
        if chosen_map is not None and not took.map:
            raise ApiError(
                502,
                "nodered_old",
                "The download wasn't started. Node-RED on this device is older than the control app and can't add "
                "the public map's choices. Finish the software update, or download with no location.",
            )
        files = f"tmdb-copy-{ticket}"
        # Always with a token: a browser with a session never spends it, and Android's downloader, which has none,
        # needs it.
        token = app_state.download_grants.issue(admin, address, files, time.monotonic())
    except BaseException:
        if name is not None:
            app_state.handover.drop(name)
        raise
    detail = {
        "none": "none",
        "approximate": f"approximate size={body.size} places={len(places)}",
        "exact": f"exact places={len(places)}",
    }[body.location]
    if chosen_map is not None:
        detail += f" map_places={len(chosen_map['places'])}"
    if chosen:
        detail += f" pictures={len(chosen)}"
    return f"{DOWNLOAD_PATH}?files={files}&{DOWNLOAD_TOKEN}={token}", detail
