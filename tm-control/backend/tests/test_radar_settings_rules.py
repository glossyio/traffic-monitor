"""core/radar_settings.py: the rules for a radar's own settings (unit, slowest speed, signal threshold, extra commands).
Plain tables, one row a case."""

import pytest

from tm_control.core import radar_settings as rs

METRES_PER_SECOND = {"mph": 0.44704, "kmph": 1 / 3.6, "mps": 1.0, "fps": 0.3048, "cmps": 0.01}


def test_units_are_the_five_in_order():
    assert {word: tuple(unit) for word, unit in rs.UNITS.items()} == {
        "mph": ("US", "mph", 5),
        "kmph": ("UK", "km/h", 8),
        "mps": ("UM", "m/s", 2.2),
        "fps": ("UF", "ft/s", 7.3),
        "cmps": ("UC", "cm/s", 224),
    }
    assert list(rs.UNITS) == ["mph", "kmph", "mps", "fps", "cmps"]
    assert rs.DEFAULT_UNIT == "mph"


@pytest.mark.parametrize("word", list(METRES_PER_SECOND))
def test_each_default_speed_is_about_5_mph(word):
    speed = rs.UNITS[word].speed_min_default * METRES_PER_SECOND[word]
    assert speed == pytest.approx(5 * 0.44704, rel=0.02)


def test_limits():
    assert (rs.SPEED_MIN_MAX, rs.MAGNITUDE_MIN_DEFAULT, rs.MAGNITUDE_MIN_MAX) == (10000, 20, 65535)
    assert (rs.COMMAND_MAX, rs.COMMANDS_MAX) == (80, 20)
    assert rs.REASONS == ("empty", "characters", "too_long", "cosine", "speed_min", "magnitude_min", "speed_unit")
    assert rs.SAVE_REASONS == ("not_a_unit", "speed_min_range", "magnitude_min_range", "too_many", *rs.REASONS)


@pytest.mark.parametrize("value, word", [("mph", "mph"), ("cmps", "cmps"), ("MPH", None), ("kph", None),
                                         ("km-per-hr", None), ("m-per-sec", None), ("ft-per-sec", None),
                                         ("cm-per-sec", None), ("", None), (None, None), (5, None), (["mph"], None)])
def test_read_unit(value, word):
    assert rs.read_unit(value) == word


@pytest.mark.parametrize("value, number", [
    (5, 5.0), (2.24, 2.2), (0, 0.0), (10000, 10000.0), (0.05, 0.1), (2.25, 2.3), (-0.04, 0.0),
    (None, None), ("", None), ("5", None), (True, None), (-0.1, None), (10000.06, None), (float("nan"), None),
    (float("inf"), None), (10 ** 400, None), ([5], None),
])
def test_read_speed_min(value, number):
    assert rs.read_speed_min(value) == number


@pytest.mark.parametrize("value, number", [
    (20, 20), (20.0, 20), (0, 0), (65535, 65535),
    (20.5, None), (-1, None), (65536, None), ("20", None), (True, None), (None, None), (float("nan"), None),
])
def test_read_magnitude_min(value, number):
    assert rs.read_magnitude_min(value) == number


@pytest.mark.parametrize("value, text", [(5.0, "5"), (2.2, "2.2"), (224.0, "224"), (10000.0, "10000"), (0.0, "0"), (7, "7")])
def test_number_text(value, text):
    assert rs.number_text(value) == text


@pytest.mark.parametrize("entry, parts", [
    ("R<60\n", ("R<60", "\n")), ("R<60\r\n", ("R<60", "\r\n")), ("R<60\r", ("R<60", "\r")), ("R<60", ("R<60", "")),
    ("R<60\n\n", ("R<60\n", "\n")), ("", ("", "")), ("\n", ("", "\n")),
])
def test_split_ending(entry, parts):
    assert rs.split_ending(entry) == parts


@pytest.mark.parametrize("text, kind", [
    ("^/+20", "cosine"), (" ^/-3", "cosine"), ("R>3", "speed_min"), ("  R>", "speed_min"), ("M>30", "magnitude_min"),
    ("UC", "speed_unit"), ("UF ", "speed_unit"), ("UK", "speed_unit"), ("UM", "speed_unit"), ("US", "speed_unit"),
    ("r>3", None), ("m>30", None), ("uC", None), ("UCC", None), ("R<60", None), ("OL", None), ("", None),
])
def test_owner(text, kind):
    assert rs.owner(text) == kind


@pytest.mark.parametrize("text, reason", [
    ("", "empty"), ("   ", "empty"), ("OL\n", "characters"), ("R<60é", "characters"), ("A\tB", "characters"),
    ("x" * 81, "too_long"), ("x" * 80, None),
    (" ^/+20", "cosine"), ("R>3", "speed_min"), ("M>30", "magnitude_min"),
    ("UC", "speed_unit"), ("UF", "speed_unit"), ("UK", "speed_unit"), ("UM", "speed_unit"), ("US", "speed_unit"),
    ("r>3", None), ("m>30", None), ("uC", None), ("R<60", None), ("OL", None), ("$C=my network", None),
    # the checks run in REASONS order: characters and length come before what a command sets
    ("R>é", "characters"), ("^/" + "x" * 80, "too_long"),
])
def test_refusal(text, reason):
    assert rs.refusal(text) == reason


@pytest.mark.parametrize("entry, line", [
    ("OL", "OL"), ("R<60", "R<60\n"), ("R<60\n", "R<60\n"), ("OL\n", "OL\n"), ("K=2\r", "K=2\r"), ("O", "O"),
    ("R>3\n", None), ("", None), ("  ", None), ("^/+5", None), (" OL", " OL\n"), ("R<60\r\n", "R<60\r\n"),
])
def test_sent(entry, line):
    assert rs.sent(entry) == line


@pytest.mark.parametrize("text, value", [
    ("R>3\n", ("speed_min", 3.0)), ("R> 2.24", ("speed_min", 2.2)), ("R>abc", ("speed_min", None)),
    ("R>-1", ("speed_min", None)), ("R>", ("speed_min", None)), ("R>20000", ("speed_min", None)),
    ("M>30", ("magnitude_min", 30)), ("M>20.5", ("magnitude_min", None)), ("M>70000", ("magnitude_min", None)),
    (" UK ", ("speed_unit", "kmph")), ("US\n", ("speed_unit", "mph")), ("UC", ("speed_unit", "cmps")),
    ("OL", None), ("^/+20", None), ("r>3", None),
])
def test_owned_value(text, value):
    assert rs.owned_value(text) == value


@pytest.mark.parametrize("given, want", [
    (("kmph", None, None), ("kmph", 8, 20)),
    ((None, None, None), ("mph", 5, 20)),
    (("cmps", None, 7), ("cmps", 224, 7)),
    (("mph", 7.0, 30), ("mph", 7.0, 30)),
    (("mps", 0.0, 0), ("mps", 0.0, 0)),
])
def test_expected(given, want):
    assert rs.expected(*given) == want


@pytest.mark.parametrize("value, expected", [
    (["OL", "R>5\n"], ["OL", "R>5\n"]),
    ([], []),
    ('["OL", "R>5\\n"]', ["OL", "R>5\n"]),
    ("[]", []),
    ('  ["OL"]  ', ["OL"]),
    (["OL", 5], None),
    (["OL", None], None),
    ('["OL", 5]', None),
    ('{"a": "OL"}', None),
    ('"OL"', None),
    ("OL", None),
    ("   ", None),
    ("", None),
    (None, None),
    (5, None),
    ({"a": "OL"}, None),
])
def test_read_list_is_a_list_of_text_in_either_form(value, expected):
    """The flows' reader: a YAML list whose every item is text, or a string holding a JSON list of text."""
    assert rs.read_list(value) == expected


@pytest.mark.parametrize("a, b, apart", [
    (2.2, 2.25, True),  # 0.04999999999999982 as doubles: still 0.05 apart
    (2.25, 2.2, True),
    (2.2, 2.2000001, False),
    (5, 5, False),
    (5, 5.04, False),
    (5, 5.05, True),
    (7.3, 7.35, True),
    (7.3, 7.0, True),
    (224, 224.04, False),
])
def test_two_slowest_speeds_are_apart_at_0_05_or_more(a, b, apart):
    assert rs.SPEED_MIN_APART == 0.05
    assert rs.speed_min_apart(a, b) is apart
