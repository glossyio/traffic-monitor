"""What the server would be sent for a choice of location not yet saved: the location parts of the deployments
attribute, for the place the file names, as the upload gate sends them.

The payload is the gate's. The block comes from `follow.wanted_block` for a granted share to the maintainer's server,
so its `rounded_rows` and its area are the ones a save would write; the rows are the open ones the database holds for
the place (read from Node-RED, never worked out from the place), emptied or re-rounded as the gate does. The Node-RED
flows' "upload gate" does this too, in JavaScript, and `test_what_is_sent_is_what_the_gate_sends` in
script/tests/test_node_red_flows.py passes the same inputs through both and holds the two together.

The answer holds coordinates: the route is for admins, `no-store`, and nothing here logs, audits, or records one.
"""

import math

from pydantic import BaseModel

from tm_control.modules.location.config import Deployment, SharingBlock
from tm_control.modules.location.coordinates import round_half_away
from tm_control.modules.sharing.consents import Consent, Level
from tm_control.modules.sharing.follow import wanted_block

MOST_PLACES = 2  # the most places a deployment row leaves the unit at: what the database stores
EXACT_PLACES = 5  # the exact location's places
PREVIEW_HOST = "tb.example.invalid"  # a stand-in: the block's choices count for the server it is made for
GRANTED = Consent(consent="share_data", granted=True, notice_version="preview", at="", user_id=None, note=None)


class SentPreview(BaseModel):
    has_location: bool  # the place in use has a point
    payload: dict[str, object]  # the deployments attribute's location parts: see the module's docstring


def _is_number(value) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def open_rows(nodered, survey_id: str | None) -> list[dict]:
    """The place's rows that have no end, the newest for each sensor; an empty list for no survey id. A NodeRedError is
    raised on."""
    if not survey_id:
        return []
    newest: dict[str, dict] = {}
    for found in nodered.deployments(survey_id):
        name = found.get("sensorName")
        if found.get("entryEndDateTime") is not None or not isinstance(name, str):
            continue
        kept = newest.get(name)
        if kept is None or (found.get("entryStartDateTime") or 0) >= (kept.get("entryStartDateTime") or 0):
            newest[name] = found
    return list(newest.values())


def _shown(found: dict, block: SharingBlock) -> dict:
    """A row's lat and lon: null when the block empties rows or the row has no precision, else rounded to the smaller
    of the row's own precision and MOST_PLACES (the gate's rule)."""
    precision = found.get("location_precision")
    if (
        not block.rounded_rows
        or isinstance(precision, bool) or not isinstance(precision, int) or precision < 0
        or not _is_number(found.get("lat")) or not _is_number(found.get("lon"))
    ):
        return {"lat": None, "lon": None}
    places = min(precision, MOST_PLACES)
    return {"lat": round_half_away(found["lat"], places), "lon": round_half_away(found["lon"], places)}


def has_point(place: Deployment) -> bool:
    return place.lat is not None and place.lon is not None and not place.coordinates_invalid


def preview(place: Deployment, level: Level, rows: list[dict]) -> SentPreview:
    """The payload for `level` (as the choice would be saved), for the file's `place` and the open `rows` of it
    (open_rows' answer)."""
    block = wanted_block("maintainer", PREVIEW_HOST, GRANTED, level, place, False)
    survey_id = place.survey_id or ""
    deployments = {found["sensorName"]: _shown(found, block) for found in rows}
    payload: dict[str, object] = {"deployments": {**deployments, "deploymentTopLevel": {"survey_id": survey_id}}}
    if block.approximate_location is not None:
        payload["approximate_location"] = block.approximate_location.model_dump()
    if level.location == "exact" and survey_id and has_point(place):
        payload["exact_location"] = {
            "survey_id": survey_id,
            "lat": round_half_away(place.lat, EXACT_PLACES),
            "lon": round_half_away(place.lon, EXACT_PLACES),
        }
    return SentPreview(has_location=has_point(place), payload=payload)
