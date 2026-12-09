# The one place a radar's own settings are ruled: its speed unit, slowest speed, signal threshold, and what an extra
# command may be. Node-RED's "init config defaults" repeats these tables and prefixes (it can't import this), and
# tests hold the two together; the migration and the API import from here.
import json
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple


class Unit(NamedTuple):
    command: str  # what the radar is sent to use the unit
    label: str  # how the page writes it
    speed_min_default: float  # the same speed as 5 mph, in this unit


UNITS: dict[str, Unit] = {
    "mph": Unit("US", "mph", 5.0),
    "kmph": Unit("UK", "km/h", 8.0),
    "mps": Unit("UM", "m/s", 2.2),
    "fps": Unit("UF", "ft/s", 7.3),
    "cmps": Unit("UC", "cm/s", 224.0),
}
DEFAULT_UNIT = "mph"
SPEED_MIN_MAX = 10000
SPEED_MIN_APART = 0.05  # two slowest speeds this far apart or more are two different speeds
MAGNITUDE_MIN_DEFAULT = 20
MAGNITUDE_MIN_MAX = 65535
COMMAND_MAX = 80
COMMANDS_MAX = 20
# Why an extra command is never sent, in the order the checks run.
REASONS = ("empty", "characters", "too_long", "cosine", "speed_min", "magnitude_min", "speed_unit")
# Every reason a save can answer: the settings' own, then the commands'.
SAVE_REASONS = ("not_a_unit", "speed_min_range", "magnitude_min_range", "too_many", *REASONS)

_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]*)?|\.[0-9]+")  # ASCII digits only: \d takes any script's
_ENDINGS = ("\r\n", "\n", "\r")
_UNIT_OF_COMMAND = {unit.command: word for word, unit in UNITS.items()}


def read_unit(value) -> str | None:
    return value if isinstance(value, str) and value in UNITS else None


def read_speed_min(value) -> float | None:
    """A real number (not a bool) rounded to one decimal, half away from zero on the double's exact value as the flows'
    toFixed does, when that is 0 to SPEED_MIN_MAX."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
        rounded = float(Decimal(number).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) + 0.0
    except (ArithmeticError, ValueError, OverflowError):
        return None
    return rounded if 0 <= rounded <= SPEED_MIN_MAX else None


def read_magnitude_min(value) -> int | None:
    """A whole number (5.0 counts, a bool doesn't) from 0 to MAGNITUDE_MIN_MAX."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not value.is_integer():
        return None
    return int(value) if 0 <= value <= MAGNITUDE_MIN_MAX else None


def number_text(value: float) -> str:
    """A number as a command writes it: no trailing .0."""
    return str(int(value)) if float(value).is_integer() else repr(float(value))


def read_list(value) -> list[str] | None:
    """An opt_api_commands_array as the flows read it: a YAML list whose every item is text, or a string that holds a
    JSON list of text, as older files have. None when it is neither (a string of only spaces included). A blank value
    (None, "", a missing key) is the caller's to check before it asks."""
    if isinstance(value, list):
        return list(value) if all(isinstance(item, str) for item in value) else None
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        commands = json.loads(value)
    except ValueError:
        return None
    return commands if isinstance(commands, list) and all(isinstance(item, str) for item in commands) else None


def split_ending(entry: str) -> tuple[str, str]:
    """(text, ending): one line ending at the end of an entry, if it has one, set aside."""
    for ending in _ENDINGS:
        if entry.endswith(ending):
            return entry[: -len(ending)], ending
    return entry, ""


def owner(text: str) -> str | None:
    """Which setting's key owns this command, when its trimmed text starts that way. Letter case counts: a range
    radar's `r>` is another command."""
    trimmed = text.strip()
    if trimmed.startswith("^/"):
        return "cosine"
    if trimmed.startswith("R>"):
        return "speed_min"
    if trimmed.startswith("M>"):
        return "magnitude_min"
    return "speed_unit" if trimmed in _UNIT_OF_COMMAND else None


def refusal(text: str) -> str | None:
    """Why an extra command (its text, line ending already set aside) is never sent: one of REASONS, or None."""
    if not text.strip(" "):
        return "empty"
    if any(not " " <= char <= "~" for char in text):
        return "characters"
    if len(text) > COMMAND_MAX:
        return "too_long"
    return owner(text)


def sent(entry: str) -> str | None:
    """What the radar gets for an entry of the list, or None when it is refused. The entry's own ending is kept; with
    none, a line feed follows a command of three characters or more."""
    text, ending = split_ending(entry)
    if refusal(text):
        return None
    return text + (ending or ("\n" if len(text) > 2 else ""))


def owned_value(text: str) -> tuple[str, object] | None:
    """For a command a key owns (not a cosine one): (key, the value it sets), or (key, None) when it doesn't read under
    that key's rule. None for any other command."""
    command, _ = split_ending(text)
    key = owner(command)
    if key not in ("speed_min", "magnitude_min", "speed_unit"):
        return None
    trimmed = command.strip()
    if key == "speed_unit":
        return key, _UNIT_OF_COMMAND[trimmed]
    rest = trimmed[2:].strip()
    number = float(rest) if _NUMBER.fullmatch(rest) else None
    if key == "speed_min":
        return key, read_speed_min(number)
    return key, read_magnitude_min(number)


def expected(unit, speed_min, magnitude_min) -> tuple[str, float, int]:
    """What the radar should answer for a unit and two numbers already read (None for blank): blanks filled in."""
    word = unit or DEFAULT_UNIT
    return (
        word,
        UNITS[word].speed_min_default if speed_min is None else speed_min,
        MAGNITUDE_MIN_DEFAULT if magnitude_min is None else magnitude_min,
    )


def speed_min_apart(a: float, b: float) -> bool:
    """Whether two slowest speeds are SPEED_MIN_APART or more from each other. Rounded to nine places first, so 2.2 and
    2.25, which as doubles are a hair under 0.05 apart, count as apart."""
    return round(abs(a - b), 9) >= SPEED_MIN_APART
