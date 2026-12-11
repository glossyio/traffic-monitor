"""What the setup steps share: whether each camera of the place in use has counted anything (Node-RED's answer, asked
once per report), and the First count check.

This module imports nothing from `contracts` at its top: `contracts` imports it. `first_count` imports `contracts` and
`checks` when it runs, as `contracts._compared` imports the cameras package.
"""

from collections.abc import Iterable

from tm_control.adapters.nodered import NodeRed, NodeRedError
from tm_control.core.checks import Check, Context, Fix
from tm_control.core.secrets import MissingSecret
from tm_control.modules.location.places import Places

COUNTED = "setup.counted"  # the probe's key
DASHBOARD_LINK = Fix(kind="link", text="Open the Dashboard", href="/dashboard/", external=True)


def counted(context: Context) -> dict[str, bool] | None:
    """By camera key, whether the camera's open deployment at the place in use has counted. None when that can't be
    said: no state, no place in use, no token, or no usable answer from Node-RED. One ask per report."""

    def read() -> dict[str, bool] | None:
        if context.state is None:
            return None
        try:
            token = context.secrets.node_red_internal_token
        except MissingSecret:
            return None
        place = Places(context.state).in_use()
        if place is None:
            return None
        try:
            return NodeRed(token).counted(place.id)
        except NodeRedError:
            return None

    return context.probe(COUNTED, read)


def recorded(rows: Iterable) -> list:
    """The rows whose events are recorded: an entry, Database capture on, its Frigate camera on, not a duplicate."""
    return [row for row in rows
            if row.name is not None and row.enabled is True and row.in_frigate == "on" and row.duplicate_of is None]


def in_service(reading: dict[str, bool] | None, key: str) -> bool:
    """Whether the camera has counted at the place. A reading that can't say reads as in service."""
    return True if reading is None else reading.get(key, False)


def unit_in_service(reading: dict[str, bool] | None) -> bool:
    """Whether the unit is in service: any camera has counted. A reading that can't say reads as in service."""
    return True if reading is None else any(reading.values())


def first_count(context: Context) -> list[Check]:
    """Something has been counted at this place: each recorded camera's open deployment has an event that entered
    zone_capture. "To do" while a camera hasn't, and only until it has."""
    # Imported here: these modules import this one.
    from tm_control.modules.apps import contracts
    from tm_control.modules.apps.checks import listed

    def check(status, detail, fix=None):
        return [Check(id="apps.first_count", title="First count", status=status, detail=detail, fix=fix)]

    rows, why = contracts.camera_rows(context)
    if rows is None:
        return check("unknown", f"{why}, so the first count can't be checked.")
    reading = counted(context)
    if reading is None:
        return check("unknown", "Node-RED didn't answer, so it isn't known whether anything has been counted at this "
                                "place.")
    waiting, missing, done = [], [], []
    for row in recorded(rows):
        label = contracts._label(row.name, row.frigate_camera)
        if reading.get(row.name, False):
            done.append(label)
        elif row.detect is False:
            waiting.append(label)
        else:
            missing.append(label)
    if missing:
        many = len(missing) > 1
        sentences = [f"{listed(missing)} {'haven' if many else 'hasn'}'t counted anything at this place yet. Move "
                     "something through the view and open the Dashboard. If nothing arrives, check in Frigate that "
                     "zone_capture covers the area to count."]
        if waiting:
            sentences.append(f"{listed(waiting)} {'are' if len(waiting) > 1 else 'is'} waiting for detection.")
        return check("todo", " ".join(sentences), DASHBOARD_LINK)
    if waiting:
        return check("todo", "Waiting for detection.")
    if not done:
        return check("todo", "Waiting for detection.")
    return check("ok", f"{listed(done)} {'have' if len(done) > 1 else 'has'} counted at this place.")
