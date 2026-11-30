"""The Sharing page's download card: what it shows an admin, the copy of the database it makes a link to, and what that
copy would hold.

The size is Node-RED's (its status's database_bytes, read for the server's state already); the control app never opens
tmdb. The copy is made by Node-RED when the link is fetched: this module works out the copy's request (the location it
carries and, for each place the device has been at that has one, the point or the area that holds it: the square rule
is square.py's, and Node-RED does no geometry), posts it under a ticket, and makes the one-time link as
POST /auth/download-link makes one, for the name `tmdb-copy-<ticket>` that "Validate filenames, setup tar" claims the
request by. `preview` is the same request shown as the rows the copy would hold for a few places, the `deployment`
rows being the ones the database holds (`stored_rows` reads them from Node-RED). Nothing here logs a coordinate, a
ticket, or a link.
"""

import math
import secrets
import time
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator

from tm_control.adapters.nodered import NodeRedError
from tm_control.core.auth import DOWNLOAD_PATH, DOWNLOAD_TOKEN, User
from tm_control.core.errors import ApiError
from tm_control.modules.location.places import Places, Survey
from tm_control.modules.location.router import NODERED_MESSAGES
from tm_control.modules.location.square import SIZES, across_m, area

# The tables a copy adds (Node-RED's "write locations into the copy" creates them; a test ties the names together)
APPROXIMATE_TABLE = "survey_approximate_location"
EXACT_TABLE = "survey_exact_location"
PREVIEW_PLACES = 3  # how many places the preview shows rows for

Location = Literal["none", "approximate", "exact"]
Size = Literal[1, 2, 4, 8, 32]


def _one_of_the_sizes(value):
    """A query string's size arrives as text, and only the five sizes written as they are (so not `08`, nor `8.0`)
    are a size; anything else is left as it is, for Size to refuse."""
    for size in SIZES:
        if value == str(size):
            return size
    return value


def _not_a_boolean_or_a_fraction(value):
    """A body's size is a number already. JSON `true` would read as 1 and `8.0` as 8, so neither is a size as
    written: the wrong value is refused, not taken for the nearest one."""
    if isinstance(value, (bool, float)):
        raise ValueError("size is one of the sizes, as a whole number")
    return value


QuerySize = Annotated[Size, BeforeValidator(_one_of_the_sizes)]  # Size, from a query string
BodySize = Annotated[Size, BeforeValidator(_not_a_boolean_or_a_fraction)]  # Size, from a body
DEFAULT_SIZE = 8  # the size the database's own rounding names, which the card starts at


class AreaSize(BaseModel):
    size: Size
    # The diameter of the circle that holds the square of that size (twice its radius_m), in whole metres, at the
    # card's latitude
    across_m: int


class DownloadFacts(BaseModel):
    database_bytes: int | None  # None when Node-RED didn't answer or gave anything but a whole number from 0
    exact_places: int  # the places in use or used that have both coordinates
    pictures: int  # the reference pictures kept on the device; not part of any download here
    areas: list[AreaSize]  # the sizes' widths; empty when no place has a location


class DownloadIn(BaseModel):
    location: Location
    size: BodySize = DEFAULT_SIZE  # matters only for an approximate location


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


def facts(app_state, report: dict | None) -> DownloadFacts:
    # The store as it is, without the reconcile GET /surveys runs: POST /sharing/download runs it before it reads them.
    located = Places(app_state.state).located()  # in use first, so the first is the place in use when it has a point
    return DownloadFacts(
        database_bytes=database_bytes(report),
        exact_places=len(located),
        pictures=app_state.pictures.total()[0],
        areas=[AreaSize(size=size, across_m=across_m(located[0].lat, size)) for size in SIZES] if located else [],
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
) -> CopyPreview:
    """The rows a copy of this kind would hold for the first few places, the one in use first: the deployment table's
    place, location, and precision columns, and the table the copy adds, from the same request the download posts.
    `located` is Places.located(), and `rows` is stored_rows' answer for `shown(located, in_use)`. The deployment rows
    are the database's own: each different value a place's rows hold, or one empty row when the copy empties them. A
    place in use with no location is shown by its deployment rows only, since the request, like the download's, holds
    only located places; `more_places` counts the located places not shown. A place no row names has none there and
    none in the added table, as the writer leaves it out."""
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
    return CopyPreview(tables=tables, more_places=len(located) - sum(place.id in ids for place in held))


def link(app_state, admin: User, address: str, body: DownloadIn) -> tuple[str, str]:
    """A one-time /storefiles link to a copy of the database of the kind asked for, and the audit row's detail.

    Node-RED is handed the copy's request first, under the ticket the link names, so a stopped or older Node-RED is a
    message on the card, not nginx's error page after the browser has left. Nothing is made until it has taken it."""
    places = Places(app_state.state).located()
    if body.location == "exact" and not places:
        raise ApiError(
            409,
            "no_exact_locations",
            "No place this device has been at has a location, so a copy can't hold an exact one.",
        )
    ticket = secrets.token_hex(16)
    try:
        app_state.nodered.keep_copy(ticket, copy_request(places, body.location, body.size))
    except NodeRedError as error:
        text = NODERED_MESSAGES.get(error.code, "Node-RED answered an error.")
        raise ApiError(502, "nodered_error", f"The download wasn't started. {text}") from None
    files = f"tmdb-copy-{ticket}"
    # Always with a token: a browser with a session never spends it, and Android's downloader, which has none, needs it.
    token = app_state.download_grants.issue(admin, address, files, time.monotonic())
    detail = {
        "none": "none",
        "approximate": f"approximate size={body.size} places={len(places)}",
        "exact": f"exact places={len(places)}",
    }[body.location]
    return f"{DOWNLOAD_PATH}?files={files}&{DOWNLOAD_TOKEN}={token}", detail
