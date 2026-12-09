"""What a place may show on the public map, where a deploy's choice starts, and which places `config.yml` lists.

A display is `off`, `area` (an area of one of the square's sizes), or `exact` (the street block, with the area of its
size as the shape when no block can be). "The level" is the location level in force for the server the upload goes
to, and the database's own size (`DATABASE_LEVEL`) when none is in force, everywhere here. `target` is the consent
rows' target key (`maintainer` or `own:<host>`); with no target nothing may be shown.

Item 2, what a display may be (`held`, `limit`): no location for the server, `off` only; approximate at size L, `off`
or `area` at L or larger; exact, `off` or `area` at any size, and `exact` only for Traffic Monitor's server. A choice
past the limit is made coarser: its size becomes L when it was smaller, `exact` becomes `off`, and anything becomes
`off` under no location.

Item 3, where a deploy's choice starts (`start`): the place's own display if it has one (`off` included); else a copy
of the display of the place in use, if that has one; else the device default (no location is `off` at the database's
size, an approximate default is `area` at its size). Each is held to the level. It stores nothing.

Item 6, the list (`entries`): `sharing.public_places` holds a place that is in use or used, has a location the square
can take, and whose display, held to the level, is `area` or `exact`, at most `MOST`, in the order given (the place in
use, then used places, most recently changed first). An `area` display is a `mode: area` entry and an `exact` one a
`mode: block` entry, both with the area of the display's size. `entries` holds every place to the level whatever the
store holds. The preview and the list are the same rule as the upload gate's `publicMap()`, and
`test_the_public_map_preview_is_what_the_gate_sends` (script/tests/test_node_red_flows.py) holds the preview to the
gate.

Nothing in this module logs; it handles coordinates, so it puts none in an error message either.
"""

from collections.abc import Collection, Sequence
from typing import NamedTuple

from pydantic import BaseModel

from tm_control.core.auth import _reading, _writing
from tm_control.core.state import State
from tm_control.modules.location import square
from tm_control.modules.location.config import PublicPlace
from tm_control.modules.location.places import MapDisplay, Survey, check_maps, clear_maps_in, write_maps
from tm_control.modules.sharing.consents import DATABASE_LEVEL, NOTICED, Consents, Level

MOST = 200  # the most places the list holds
KEY = "public_map_target"  # the `device` row naming the server the stored displays were chosen for

_LISTED = ("in_use", "used")
_SHOWN = ("area", "exact")


def limit(level: Level | None, target: str | None) -> MapDisplay | None:
    """The most exact display the server may receive: None for no location and when there is no target; area at the
    approximate size; exact on a target the maintainer's notice applies to (Traffic Monitor's server, or by file), and
    area at size 1 on an operator's own."""
    if target is None:
        return None
    level = DATABASE_LEVEL if level is None else level
    if level.location == "none":
        return None
    if level.location == "exact":
        return MapDisplay("exact", 1) if target in NOTICED else MapDisplay("area", 1)
    return MapDisplay("area", level.size)


def held(chosen: MapDisplay, level: Level | None, target: str | None) -> MapDisplay:
    """`chosen`, made no finer than the level allows: off under no limit, the size no smaller than the limit's, and
    exact only where the limit is exact."""
    most = limit(level, target)
    if most is None:
        return MapDisplay("off", chosen.size)
    size = max(chosen.size, most.size)
    if chosen.display == "exact" and most.display != "exact":
        return MapDisplay("off", size)
    return MapDisplay(chosen.display, size)


def allowed(chosen: MapDisplay, level: Level | None, target: str | None) -> bool:
    return held(chosen, level, target) == chosen


def start(
    own: MapDisplay | None, last: MapDisplay | None, default: Level, level: Level | None, target: str | None
) -> tuple[MapDisplay, str]:
    """Where a deploy's choice starts, held to the level, with its source: `own`, `last_place`, or `default`."""
    if own is not None:
        return held(own, level, target), "own"
    if last is not None:
        return held(last, level, target), "last_place"
    if default.location == "approximate" and default.size is not None:
        chosen = MapDisplay("area", default.size)
    else:
        chosen = MapDisplay("off", DATABASE_LEVEL.size)
    return held(chosen, level, target), "default"


class Listing(NamedTuple):
    """The places `config.yml` lists, how many places are chosen to show, and how many of those the list left out."""

    places: dict[str, PublicPlace]
    shown: int
    left_out: int


NOTHING = Listing({}, 0, 0)


def entries(surveys: Sequence[Survey], level: Level | None, target: str | None) -> Listing:
    places: dict[str, PublicPlace] = {}
    shown = left_out = 0
    for place in surveys:
        chosen = place.shown_as
        if place.status not in _LISTED or chosen is None:
            continue
        chosen = held(chosen, level, target)
        if chosen.display not in _SHOWN:
            continue
        shown += 1
        try:
            if place.lat is None or place.lon is None:
                raise ValueError("no point")
            area = square.area(place.lat, place.lon, chosen.size)
        except ValueError:
            left_out += 1
            continue
        if len(places) >= MOST:
            left_out += 1
            continue
        places[place.id] = PublicPlace(
            mode="area" if chosen.display == "area" else "block", lat=area.lat, lon=area.lon, radius_m=area.radius_m
        )
    return Listing(places, shown, left_out)


class MapPreview(BaseModel):
    """What the public map would be given for one place and one choice: whether the place is on the list, and the
    attribute the upload gate would send (`{"public_map": {"places": {…}}}`, the place alone or no place)."""

    listed: bool
    payload: dict[str, object]


def preview(survey: Survey, chosen: MapDisplay, level: Level | None, target: str | None, https: bool) -> MapPreview:
    """The public map's attribute for this place alone, read as in use and with `chosen` as its display, held to the
    level as the list holds it. A block is left out when the upload isn't over https, as the gate leaves it. The answer
    holds a coordinate: the caller keeps it, logs it, and audits it nowhere."""
    alone = survey.model_copy(update={"status": "in_use", "map_display": chosen.display, "map_size": chosen.size})
    places = {
        place_id: place for place_id, place in entries([alone], level, target).places.items()
        if https or place.mode != "block"
    }
    return MapPreview(
        listed=bool(places),
        payload={"public_map": {"places": {place_id: place.model_dump() for place_id, place in places.items()}}},
    )


def moved(surveys: Sequence[Survey], survey_id: str) -> list[Survey]:
    """The places as `Places.set_in_use(survey_id)` leaves them: that place first and in use, the one that was in use
    next and used, the rest in their order. ValueError for an unknown place, as `set_in_use` raises."""
    chosen = next((place for place in surveys if place.id == survey_id), None)
    if chosen is None:
        raise ValueError("no such place")
    if chosen.status == "in_use":
        return list(surveys)
    before = next((place for place in surveys if place.status == "in_use"), None)
    found = [chosen.model_copy(update={"status": "in_use"})]
    if before is not None:
        found.append(before.model_copy(update={"status": "used"}))
    found.extend(place for place in surveys if place.id != survey_id and (before is None or place.id != before.id))
    return found


def on(consents: Consents, target: str | None) -> bool:
    """Whether Share data and the public map are both granted for the server."""
    if target is None:
        return False
    return consents.granted(target, "share_data") and consents.granted(target, "public_map")


def chosen_for(state: State) -> str | None:
    """The server the stored displays were chosen for, or None when no row says."""
    with _reading(state) as con:
        row = con.execute("SELECT value FROM device WHERE key = ?", (KEY,)).fetchone()
    return None if row is None else row["value"]


def forget_other(state: State, target: str | None) -> int:
    """When the stored displays were chosen for another server than `target`, or no row says whose they are, clear
    them all and the row. The number of displays cleared; 0 for the same server and for no target."""
    if target is None:
        return 0
    with _writing(state) as con:
        return _forget_other(con, target)


def _forget_other(con, target: str) -> int:
    row = con.execute("SELECT value FROM device WHERE key = ?", (KEY,)).fetchone()
    if row is not None and row["value"] == target:
        return 0
    cleared = clear_maps_in(con)  # a display no row claims was chosen for no server this one can know
    if row is not None:
        con.execute("DELETE FROM device WHERE key = ?", (KEY,))
    return cleared


def store(state: State, target: str, displays: dict[str, MapDisplay | None]) -> None:
    """Store `displays` as chosen for `target`: another server's choices are cleared first. Every display is checked
    before anything is written, and the clearing, the displays, and the row go in one transaction, so a failure leaves
    the store as it was."""
    check_maps(displays)
    with _writing(state) as con:
        _forget_other(con, target)
        write_maps(con, displays)
        con.execute("INSERT OR REPLACE INTO device (key, value) VALUES (?, ?)", (KEY, target))


class Changes(NamedTuple):
    """What holding every stored display to a level does: the displays to store, the list that follows, the places
    that join the list (`shown`), the areas that take a larger size, and the places turned off."""

    displays: dict[str, MapDisplay]
    listing: Listing
    shown: int
    resized: int
    turned_off: int


def changes(
    surveys: Sequence[Survey],
    listed_now: Collection[str],
    level: Level | None,
    target: str | None,
    own: dict[str, MapDisplay] | None = None,
) -> Changes:
    """A Sharing save's hold. `displays` is every stored display `held` changes, plus `own` (the save's own choices,
    which win and are not counted); `listing` is the list over the places with those applied; `shown` counts listed
    places in neither `listed_now` nor `own`; `resized` and `turned_off` count the places in use or used whose stored
    display `held` made a larger area or off."""
    own = {} if own is None else own
    displays: dict[str, MapDisplay] = {}
    resized = turned_off = 0
    for place in surveys:
        stored = place.shown_as
        if stored is None:
            continue
        after = held(stored, level, target)
        if after == stored:
            continue
        displays[place.id] = after
        if place.status in _LISTED and place.id not in own:
            if stored.display == "area" and after.display == "area" and after.size > stored.size:
                resized += 1
            elif stored.display in _SHOWN and after.display == "off":
                turned_off += 1
    displays.update(own)
    applied = [
        place.model_copy(update={"map_display": displays[place.id].display, "map_size": displays[place.id].size})
        if place.id in displays else place
        for place in surveys
    ]
    listing = entries(applied, level, target)
    new = sum(1 for place_id in listing.places if place_id not in listed_now and place_id not in own)
    return Changes(displays, listing, new, resized, turned_off)
