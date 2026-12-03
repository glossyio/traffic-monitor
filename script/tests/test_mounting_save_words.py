"""The Mounting page lists, above Save, what a save writes, in plain words. `saveFields.json` holds those words, one row
for each field the API can name in a save's `writes`. This test holds the table to the backend's lists of fields and to
the upload's lists, so a sentence on the page can't claim more than the code does."""

import json
import sys

from tmsetup_render import REPO

sys.path.insert(0, str(REPO / "tm-control" / "backend"))

from tm_control.modules.location import mounting  # noqa: E402

WORDS = json.loads((REPO / "tm-control/ui/src/modules/location/saveFields.json").read_text())
LISTS = json.loads((REPO / "container/node-red-tm/data/upload-lists.json").read_text())


def test_every_field_the_api_can_name_has_a_row_and_no_other():
    assert list(WORDS) == list(mounting.WRITE_FIELDS)


def test_the_fields_that_reach_a_deployments_record():
    assert [f for f, row in WORDS.items() if row["record"]] == [*mounting.FIELDS, *mounting.AIM_FIELDS]


def test_the_fields_that_are_keys_of_the_settings_file():
    assert {f for f, row in WORDS.items() if row["file"]} == {
        *mounting.FIELDS,
        *mounting.AIM_FIELDS,
        *mounting.COSINE_FIELDS,
    }


def test_a_field_has_words_exactly_when_it_reaches_the_record():
    assert all((row["words"] is not None) == row["record"] for row in WORDS.values())


def test_values_are_shown_for_exactly_the_fields_the_question_lists():
    assert [f for f, row in WORDS.items() if row["values"]] == [*mounting.FIELDS, *mounting.RADAR_FIELDS]


def test_the_street_and_the_box_are_only_named():
    assert {WORDS[f]["words"] for f in mounting.STREET_FIELDS} == {"the street's facts"}
    assert WORDS["intersection"]["words"] == "the intersection box"


def test_the_upload_sentences_are_true():
    # "the deployment's record goes to the server with these values"
    assert {f for f, row in WORDS.items() if row["record"]} <= set(LISTS["deployment"])
    # "what the radar then reports, its two angles among it, goes to the server"
    assert set(mounting.COSINE_FIELDS) <= set(LISTS["setup_radar"])
