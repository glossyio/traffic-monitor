"""What each radar last answered, read from Node-RED's status.

Shared by the Location module (a radar's cosine angles) and the radars' own settings routes; it imports neither's
router.
"""

import math
from datetime import datetime, timezone

from pydantic import BaseModel

from tm_control.adapters.nodered import NodeRedError


def _finite(value) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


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


def in_force(raw) -> RadarInForce | None:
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


def reported(nodered) -> dict[str, RadarInForce | None]:
    """What each radar last answered, by its name, from Node-RED's status. Raises NodeRedError."""
    radars = nodered.report().get("radars")
    if not isinstance(radars, dict):
        return {}
    return {str(name): in_force(entry.get("info")) for name, entry in radars.items() if isinstance(entry, dict)}


def reported_or_none(nodered) -> dict[str, RadarInForce | None]:
    """reported, or nothing said when Node-RED doesn't answer."""
    try:
        return reported(nodered)
    except NodeRedError:
        return {}


def answered_ms(info: RadarInForce | None) -> int | None:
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
