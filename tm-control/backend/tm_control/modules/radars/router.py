"""GET /api/v1/radars/settings (admins): each radar's own settings in config.yml, what the radar last reported, and
whether the two differ. Every sensors.radars entry that is a mapping is listed, on or off, in the file's order. The
rules (units, limits, defaults, the 0.05) are core/radar_settings.py's; this module only reads and compares."""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from tm_control.adapters.nodered import NodeRedError
from tm_control.core import radar_settings as rules
from tm_control.core.auth import User
from tm_control.modules import Module
from tm_control.modules.auth.deps import require_admin
from tm_control.modules.location.access import load_config
from tm_control.modules.location.config import RadarKeys
from tm_control.modules.radars.reported import RadarInForce
from tm_control.modules.radars.reported import reported as read_reported

router = APIRouter(prefix="/radars", tags=["radars"])


class UnitChoice(BaseModel):
    value: str  # the word the key holds
    label: str
    speed_min_default: float  # the same speed as 5 mph, in this unit


class Limits(BaseModel):
    speed_min_max: int
    magnitude_min_max: int
    magnitude_min_default: int
    command_max: int
    commands_max: int


class Expected(BaseModel):
    """What the radar should answer for the file's keys: blanks filled in."""

    speed_unit: str
    speed_min: float
    magnitude_min: int


class RadarSettings(BaseModel):
    name: str
    enabled: bool
    speed_unit: str  # as the flows read the key
    speed_min: float | None  # None for blank
    magnitude_min: int | None
    extra_commands: list[str]  # each without its own line ending; [] when the list can't be read
    commands_readable: bool
    expected: Expected
    reported: RadarInForce | None  # None when the radar has no answer
    differs: bool | None  # None without an answer that carries any of the three


class RadarSettingsState(BaseModel):
    units: list[UnitChoice]
    limits: Limits
    reported: bool  # False when Node-RED didn't answer
    radars: list[RadarSettings]


def _differs(expected: tuple[str, float, int], info: RadarInForce | None) -> bool | None:
    """Whether what the radar reports isn't what is expected, by the facts the answer carries: the unit's word, the
    slowest speed (apart by SPEED_MIN_APART or more), the threshold. None when there is no answer or it carries none of
    the three."""
    if info is None:
        return None
    unit, speed_min, magnitude_min = expected
    carried = [info.speed_unit, info.speed_min, info.magnitude_min]
    if all(value is None for value in carried):
        return None
    return (
        (info.speed_unit is not None and info.speed_unit != unit)
        or (info.speed_min is not None and rules.speed_min_apart(info.speed_min, speed_min))
        or (info.magnitude_min is not None and info.magnitude_min != magnitude_min)
    )


def _radar(name: str, keys: RadarKeys, info: RadarInForce | None) -> RadarSettings:
    expected = rules.expected(keys.speed_unit, keys.speed_min, keys.magnitude_min)
    return RadarSettings(
        name=name,
        enabled=keys.enabled,
        speed_unit=keys.speed_unit,
        speed_min=keys.speed_min,
        magnitude_min=keys.magnitude_min,
        extra_commands=keys.extra_commands,
        commands_readable=keys.commands_readable,
        expected=Expected(speed_unit=expected[0], speed_min=expected[1], magnitude_min=expected[2]),
        reported=info,
        differs=_differs(expected, info),
    )


@router.get("/settings", response_model=RadarSettingsState)
def radar_settings(request: Request, admin: User = Depends(require_admin)):
    """Each radar's settings as config.yml has them, with what it last reported. Node-RED not answering isn't an
    error: `reported` is false and no radar has an answer."""
    app_state = request.app.state
    keys = load_config(app_state).radar_settings()
    try:
        answers, answered = read_reported(app_state.nodered), True
    except NodeRedError:
        answers, answered = {}, False
    return RadarSettingsState(
        units=[
            UnitChoice(value=word, label=unit.label, speed_min_default=unit.speed_min_default)
            for word, unit in rules.UNITS.items()
        ],
        limits=Limits(
            speed_min_max=rules.SPEED_MIN_MAX,
            magnitude_min_max=rules.MAGNITUDE_MIN_MAX,
            magnitude_min_default=rules.MAGNITUDE_MIN_DEFAULT,
            command_max=rules.COMMAND_MAX,
            commands_max=rules.COMMANDS_MAX,
        ),
        reported=answered,
        radars=[_radar(name, each, answers.get(name)) for name, each in keys.items()],
    )


module = Module("radars", router)
