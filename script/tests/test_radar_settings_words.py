"""The Device page's Radar settings section shows one sentence for each reason a save can be refused.
`radarSettingsWords.json` holds those sentences, keyed by the reason codes the API answers with. This test holds the
table to the backend's list of codes and to the limits the sentences quote, so a sentence on the page can't name a
number the code doesn't use."""

import json
import sys

from tmsetup_render import REPO

sys.path.insert(0, str(REPO / "tm-control" / "backend"))

from tm_control.core import radar_settings  # noqa: E402

WORDS = json.loads((REPO / "tm-control/ui/src/modules/device/radarSettingsWords.json").read_text())


def test_every_reason_a_save_can_give_has_a_sentence_and_no_other_does_in_the_same_order():
    assert list(WORDS) == list(radar_settings.SAVE_REASONS)


def test_every_sentence_is_text_that_ends_with_a_full_stop():
    assert all(isinstance(s, str) and s.strip() and s.endswith(".") for s in WORDS.values())


def test_the_slowest_speed_sentence_names_the_range_the_api_allows():
    assert f"0 to {radar_settings.SPEED_MIN_MAX}." in WORDS["speed_min_range"]


def test_the_signal_threshold_sentence_names_the_range_the_api_allows():
    assert f"0 to {radar_settings.MAGNITUDE_MIN_MAX}." in WORDS["magnitude_min_range"]


def test_the_too_many_commands_sentence_names_the_most_the_api_allows():
    assert str(radar_settings.COMMANDS_MAX) in WORDS["too_many"]


def test_the_too_long_sentence_names_the_most_characters_the_api_allows():
    assert str(radar_settings.COMMAND_MAX) in WORDS["too_long"]


def test_no_other_sentence_carries_a_number():
    with_numbers = {"speed_min_range", "magnitude_min_range", "too_many", "too_long"}
    assert {c for c, s in WORDS.items() if any(ch.isdigit() for ch in s)} == with_numbers
