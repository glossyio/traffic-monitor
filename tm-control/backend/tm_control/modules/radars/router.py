"""/api/v1/radars (admins): each radar's own settings in config.yml.

GET /settings lists each radar's settings, what the radar last reported, and whether the two differ. Every
sensors.radars entry that is a mapping is listed, on or off, in the file's order.

PUT /{name}/settings checks one radar's settings (every problem listed by its field, the command's place, and a reason
code), writes them to config.yml under app.state.reconcile_lock, and, when the file changed and the radar is on, waits
for the radar to answer them, as the Mounting save waits for a radar's angles: the same interval and time limit, read
from the Location router when the wait runs. A command's text, and any value sent, is in no log line, audit row, or
error: the audit row names the settings that changed and counts the commands.

The rules (units, limits, defaults, the 0.05, what a command may be) are core/radar_settings.py's; this module only
reads, compares, and writes through NodeRedConfig."""

import importlib
import time

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict

from tm_control.adapters.nodered import NodeRedError
from tm_control.core import radar_settings as rules
from tm_control.core.auth import Audit, User
from tm_control.core.errors import ApiError
from tm_control.modules import Module
from tm_control.modules.auth.deps import require_admin
from tm_control.modules.location.access import config_error, load_config, save_config
from tm_control.modules.location.config import ConfigError, RadarKeys
from tm_control.modules.radars.reported import RadarInForce, answered_ms, reported_or_none
from tm_control.modules.radars.reported import reported as read_reported

# The Location router's module, whose POLL_INTERVAL, RADAR_TIMEOUT, and sleep the wait reads when it runs, so the two
# waits are one setting. (The location package binds the name `router` to its APIRouter, so it is imported by name.)
_location = importlib.import_module("tm_control.modules.location.router")

router = APIRouter(prefix="/radars", tags=["radars"])


class RadarUnitChoice(BaseModel):
    value: str  # the word the key holds
    label: str
    speed_min_default: float  # the same speed as 5 mph, in this unit


class RadarLimits(BaseModel):
    speed_min_max: int
    magnitude_min_max: int
    magnitude_min_default: int
    command_max: int
    commands_max: int


class RadarExpected(BaseModel):
    """What the radar should answer for the file's keys: blanks filled in."""

    speed_unit: str
    speed_min: float
    magnitude_min: int


class RadarSettings(BaseModel):
    name: str
    version: str  # opaque: changes whenever the file's speed_unit, speed_min, magnitude_min, or command list does
    enabled: bool
    speed_unit: str  # as the flows read the key
    speed_min: float | None  # None for blank
    magnitude_min: int | None
    extra_commands: list[str]  # each without its own line ending; [] when the list can't be read
    commands_readable: bool
    expected: RadarExpected
    reported: RadarInForce | None  # None when the radar has no answer
    differs: bool | None  # None without an answer that carries any of the three


class RadarSettingsState(BaseModel):
    units: list[RadarUnitChoice]
    limits: RadarLimits
    reported: bool  # False when Node-RED didn't answer
    radars: list[RadarSettings]


class RadarSettingsIn(BaseModel):
    """One radar's settings as the page sends them: every key, the two numbers null for blank. Strict, so '5' and true
    are never taken for numbers (the framework's 422), while any number, 20.5 included, reaches the rules."""

    model_config = ConfigDict(strict=True)

    speed_unit: str
    speed_min: float | None
    magnitude_min: float | None  # a float, so 20.5 is the rules' refusal; 30.0 is 30
    extra_commands: list[str]  # each trimmed before it is checked and stored
    version: str | None = None  # the radar's version as the form loaded it; when given, a file that moved on is 409


class RadarSettingsSaved(BaseModel):
    radar: RadarSettings  # as GET gives it, from the file as saved
    saved: bool  # whether the file changed
    confirmed: bool | None  # whether the radar answered the settings in time; None when there was no wait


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


def _radar(name: str, version: str, keys: RadarKeys, info: RadarInForce | None) -> RadarSettings:
    expected = rules.expected(keys.speed_unit, keys.speed_min, keys.magnitude_min)
    return RadarSettings(
        name=name,
        version=version,
        enabled=keys.enabled,
        speed_unit=keys.speed_unit,
        speed_min=keys.speed_min,
        magnitude_min=keys.magnitude_min,
        extra_commands=keys.extra_commands,
        commands_readable=keys.commands_readable,
        expected=RadarExpected(speed_unit=expected[0], speed_min=expected[1], magnitude_min=expected[2]),
        reported=info,
        differs=_differs(expected, info),
    )


@router.get("/settings", response_model=RadarSettingsState)
def radar_settings(request: Request, admin: User = Depends(require_admin)):
    """Each radar's settings as config.yml has them, with what it last reported. Node-RED not answering isn't an
    error: `reported` is false and no radar has an answer."""
    app_state = request.app.state
    config = load_config(app_state)
    keys, versions = config.radar_settings(), config.radar_versions()
    try:
        answers, answered = read_reported(app_state.nodered), True
    except NodeRedError:
        answers, answered = {}, False
    return RadarSettingsState(
        units=[
            RadarUnitChoice(value=word, label=unit.label, speed_min_default=unit.speed_min_default)
            for word, unit in rules.UNITS.items()
        ],
        limits=RadarLimits(
            speed_min_max=rules.SPEED_MIN_MAX,
            magnitude_min_max=rules.MAGNITUDE_MIN_MAX,
            magnitude_min_default=rules.MAGNITUDE_MIN_DEFAULT,
            command_max=rules.COMMAND_MAX,
            commands_max=rules.COMMANDS_MAX,
        ),
        reported=answered,
        radars=[_radar(name, versions[name], each, answers.get(name)) for name, each in keys.items()],
    )


def _problem(field: str, reason: str, index: int | None = None) -> dict:
    return {"field": field, "index": index, "reason": reason}


def _checked(body: RadarSettingsIn) -> tuple[str, float | None, int | None, list[str]]:
    """The settings as they are written: the unit, the two numbers as the rules read them (None for blank), and each
    command trimmed. Raises 422 `validation` listing every problem by its field, a command's place in the list, and a
    reason code (rules.SAVE_REASONS); nothing sent is in it."""
    problems = []
    unit = rules.read_unit(body.speed_unit)
    if unit is None:
        problems.append(_problem("speed_unit", "not_a_unit"))
    speed_min = None if body.speed_min is None else rules.read_speed_min(body.speed_min)
    if body.speed_min is not None and speed_min is None:
        problems.append(_problem("speed_min", "speed_min_range"))
    magnitude_min = None if body.magnitude_min is None else rules.read_magnitude_min(body.magnitude_min)
    if body.magnitude_min is not None and magnitude_min is None:
        problems.append(_problem("magnitude_min", "magnitude_min_range"))
    commands = [each.strip() for each in body.extra_commands]
    if len(commands) > rules.COMMANDS_MAX:
        problems.append(_problem("extra_commands", "too_many"))
    for index, command in enumerate(commands):
        reason = rules.refusal(command)
        if reason is not None:
            problems.append(_problem("extra_commands", reason, index))
    if problems:
        raise ApiError(422, "validation", "Some values can't be saved.", detail={"errors": problems})
    return unit, speed_min, magnitude_min, commands


def _wait_for_radar(nodered, name: str, expected: tuple[str, float, int], saved_at: int):
    """Ask Node-RED every POLL_INTERVAL, for up to RADAR_TIMEOUT (the Mounting save's, read from the Location router as
    it runs), until the radar `name` has answered after `saved_at` (ms) with settings that don't differ from `expected`
    (or with none of the three: a radar whose firmware doesn't report them confirms by answering). An answer after the
    save that differs is the round that was running when the save landed, so the wait goes on. Stops at once when
    Node-RED is unreachable. Returns whether the radar confirmed, and the radars' answers as last seen (None when
    Node-RED never answered)."""

    def confirmed(seen) -> bool:
        info = seen.get(name)
        answered = answered_ms(info)
        return answered is not None and answered > saved_at and _differs(expected, info) is not True

    deadline = time.monotonic() + _location.RADAR_TIMEOUT
    seen = None
    while True:
        try:
            seen = read_reported(nodered)
        except NodeRedError as error:
            if error.code == "unreachable" or time.monotonic() >= deadline:
                return False, seen
        else:
            if confirmed(seen):
                return True, seen
            if time.monotonic() >= deadline:
                return False, seen
        _location.sleep(_location.POLL_INTERVAL)


@router.put("/{name}/settings", response_model=RadarSettingsSaved)
def save_radar_settings(name: str, body: RadarSettingsIn, request: Request, admin: User = Depends(require_admin)):
    """Save one radar's settings: 404 `unknown_radar` when config.yml has no such radar (before any value is checked),
    409 `config_changed` when a `version` is sent and the radar's four keys no longer have it (before the values are
    checked: a stale form's values are moot; without one, the save goes over a hand edit), 422 `validation` with every
    problem (see _checked), 409 `config_changed` when the file changed while it was being saved. A blank number
    removes its key, mph removes speed_unit, and a key that already reads as the value is left alone, so a form as
    loaded writes nothing: no backup, no audit row, no wait. When the file changed, one audit row names the settings
    that changed and counts the commands; and when the radar is on, the answer waits for it to confirm them
    (`confirmed`, None when there was no wait). `radar` is the radar as GET gives it, with the file's new version, from
    the file as saved and what Node-RED said last (asked once more when there was no wait; no answer when it doesn't
    answer)."""
    app_state = request.app.state
    unknown = ApiError(404, "unknown_radar", "There is no such radar in config.yml.")
    with app_state.reconcile_lock:
        config = load_config(app_state)
        if name not in config.radar_settings():
            raise unknown
        if body.version is not None and body.version != config.radar_versions()[name]:
            raise config_error(ConfigError("changed"))  # the form's values are moot: nothing written, no wait
        unit, speed_min, magnitude_min, commands = _checked(body)
        try:
            changed = config.set_radar_settings(name, unit, speed_min, magnitude_min, commands)
        except KeyError:  # an entry whose key isn't text, which GET lists by its text
            raise unknown from None
        saved_at = int(time.time() * 1000)
        saved = save_config(app_state, config) if changed else False
        keys, version = config.radar_settings()[name], config.radar_versions()[name]
    if saved:
        detail = f"{name}: {', '.join(changed)}; commands={len(commands)}"
        Audit(app_state.state).record(admin.id, "radar.settings", detail)
    if saved and keys.enabled:  # after the lock, as the Mounting save waits
        expected = rules.expected(keys.speed_unit, keys.speed_min, keys.magnitude_min)
        confirmed, seen = _wait_for_radar(app_state.nodered, name, expected, saved_at)
        answers = seen if seen is not None else {}
    else:
        confirmed, answers = None, reported_or_none(app_state.nodered)
    return RadarSettingsSaved(radar=_radar(name, version, keys, answers.get(name)), saved=saved, confirmed=confirmed)


module = Module("radars", router)
