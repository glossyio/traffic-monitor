"""The note of each camera's zones: what `settle` answers and writes for each reading, and `zones_hash`."""

import hashlib

import pytest

from tm_control.core.auth import _reading, _writing
from tm_control.core.state import State
from tm_control.modules.cameras.zones import zones_hash
from tm_control.modules.location import setup_marks
from tm_control.modules.location.setup_marks import ZoneNotes

PLACE, OTHER = "3f9a1c2e-si", "7b00d4aa-si"


@pytest.fixture
def state(tmp_path):
    state = State(tmp_path / "state.sqlite")
    state.migrate()
    return state


@pytest.fixture
def notes(state):
    return ZoneNotes(state)


def mark_due(notes):
    with _writing(notes.state) as con:
        setup_marks.restart(con)


def test_hide_is_for_one_place(state):
    setup_marks.hide(state, "3f9a1c2e-si")
    assert setup_marks.hidden_for(state) == "3f9a1c2e-si"
    setup_marks.show(state)
    assert setup_marks.hidden_for(state) is None


def test_hiding_again_for_another_place_replaces_the_first(state):
    setup_marks.hide(state, "3f9a1c2e-si")
    setup_marks.hide(state, "7b00d4aa-si")
    assert setup_marks.hidden_for(state) == "7b00d4aa-si"


def test_show_with_nothing_hidden_is_a_no_op(state):
    setup_marks.show(state)
    assert setup_marks.hidden_for(state) is None


def test_restart_clears_hide(state):
    setup_marks.hide(state, "3f9a1c2e-si")
    with _writing(state) as con:
        setup_marks.restart(con)
    assert setup_marks.hidden_for(state) is None


def test_a_place_is_done_once_all_its_steps_were_ok_and_stays_done(state):
    assert setup_marks.done_for(state) is None
    assert setup_marks.settle_done(state, PLACE, all_ok=False) is False
    assert setup_marks.done_for(state) is None
    assert setup_marks.settle_done(state, PLACE, all_ok=True) is True
    assert setup_marks.done_for(state) == PLACE
    assert setup_marks.settle_done(state, PLACE, all_ok=False) is True


def test_done_is_for_one_place(state):
    setup_marks.settle_done(state, PLACE, all_ok=True)
    assert setup_marks.settle_done(state, OTHER, all_ok=False) is False
    assert setup_marks.done_for(state) == PLACE  # asking about another place changes nothing
    assert setup_marks.settle_done(state, OTHER, all_ok=True) is True
    assert setup_marks.done_for(state) == OTHER


def test_no_place_is_never_done_and_nothing_is_written(state):
    assert setup_marks.settle_done(state, None, all_ok=True) is False
    assert setup_marks.done_for(state) is None


def test_a_place_already_done_is_read_and_not_written_again(state, monkeypatch):
    setup_marks.settle_done(state, PLACE, all_ok=True)

    def refuse(_state):
        raise AssertionError("no write for a place that is already done")

    monkeypatch.setattr(setup_marks, "_writing", refuse)
    assert setup_marks.settle_done(state, PLACE, all_ok=True) is True
    assert setup_marks.settle_done(state, PLACE, all_ok=False) is True


def test_restart_clears_done_with_hide(state):
    setup_marks.hide(state, PLACE)
    setup_marks.settle_done(state, PLACE, all_ok=True)
    with _writing(state) as con:
        setup_marks.restart(con)
    assert setup_marks.hidden_for(state) is None
    assert setup_marks.done_for(state) is None


def row(notes, camera="cam"):
    with _reading(notes.state) as con:
        found = con.execute("SELECT zones_hash, due, fits FROM zone_notes WHERE camera = ?", (camera,)).fetchone()
    return None if found is None else tuple(found)


def test_no_note_and_no_reading_waits_and_writes_nothing(notes):
    assert notes.settle({"cam": "h"}, None) == {"cam": "pending"}
    assert row(notes) is None


def test_no_note_and_a_camera_that_counted_starts_as_fitting(notes):
    assert notes.settle({"cam": "h"}, {"cam": True}) == {"cam": "fits"}
    assert row(notes) == ("h", 0, 1)


@pytest.mark.parametrize("counted", [{"cam": False}, {"other": True}, {}])
def test_no_note_and_a_camera_that_has_not_counted_starts_as_untouched(notes, counted):
    assert notes.settle({"cam": "h"}, counted) == {"cam": "untouched"}
    assert row(notes) == ("h", 0, 0)


@pytest.mark.parametrize("reading", [None, {"cam": True}, {"cam": False}])
def test_a_due_note_is_taken_again_whatever_the_reading(notes, reading):
    notes.fit("cam", "old")
    mark_due(notes)
    assert notes.settle({"cam": "new"}, reading) == {"cam": "untouched"}
    assert row(notes) == ("new", 0, 0)


def test_a_due_note_is_never_taken_as_fitting(notes):
    notes.fit("cam", "old")
    mark_due(notes)
    assert notes.settle({"cam": "new"}, {"cam": True}) == {"cam": "untouched"}
    assert notes.settle({"cam": "new"}, {"cam": True}) == {"cam": "untouched"}  # and it stays so


@pytest.mark.parametrize("reading", [None, {"cam": True}])
def test_another_hash_reads_changed_and_writes_nothing(notes, reading):
    notes.fit("cam", "old")
    assert notes.settle({"cam": "new"}, reading) == {"cam": "changed"}
    assert row(notes) == ("old", 0, 1)


def test_the_same_hash_that_fits_reads_fits(notes):
    notes.fit("cam", "h")
    assert notes.settle({"cam": "h"}, {"cam": False}) == {"cam": "fits"}
    assert row(notes) == ("h", 0, 1)


def test_the_same_hash_that_does_not_fit_reads_untouched(notes):
    notes.settle({"cam": "h"}, {})
    assert notes.settle({"cam": "h"}, {"cam": True}) == {"cam": "untouched"}
    assert row(notes) == ("h", 0, 0)


def test_each_camera_is_settled_on_its_own(notes):
    notes.fit("a", "h")
    assert notes.settle({"a": "h", "b": "h"}, {"b": True}) == {"a": "fits", "b": "fits"}


def test_fit_replaces_a_note_and_clears_due(notes):
    notes.settle({"cam": "h"}, {})
    mark_due(notes)
    notes.fit("cam", "new")
    assert row(notes) == ("new", 0, 1)


def test_rename_moves_the_note_unchanged_and_remove_drops_it(notes):
    notes.fit("old", "h")
    mark_due(notes)
    notes.rename("old", "new")
    assert row(notes, "old") is None and row(notes, "new") == ("h", 1, 1)
    notes.remove("new")
    assert row(notes, "new") is None
    notes.remove("new")  # a camera with no note is no error


def camera(**zones):
    return {"zones": zones}


def zone(coordinates="0.5,0.25,0.75,0.25,0.75,0.5", enabled=True, **more):
    return {"coordinates": coordinates, "enabled": enabled, **more}


FOUR = {name: zone() for name in ("zone_capture", "zone_near", "zone_far", "zone_radar")}


def test_the_hash_ignores_how_the_coordinates_are_written():
    wide = {**FOUR, "zone_capture": zone("0.500,0.2500,0.75,0.25,0.7500,0.5000")}
    assert zones_hash(camera(**wide)) == zones_hash(camera(**FOUR))


def test_the_hash_moves_with_a_corner_a_switch_or_a_missing_zone():
    base = zones_hash(camera(**FOUR))
    moved = {**FOUR, "zone_far": zone("0.5,0.25,0.75,0.25,0.751,0.5")}
    off = {**FOUR, "zone_far": zone(enabled=False)}
    missing = {key: value for key, value in FOUR.items() if key != "zone_far"}
    hashes = {base, zones_hash(camera(**moved)), zones_hash(camera(**off)), zones_hash(camera(**missing))}
    assert len(hashes) == 4


def test_the_hash_ignores_colour_names_and_other_zones():
    base = zones_hash(camera(**FOUR))
    styled = {**FOUR, "zone_near": zone(color=[1, 2, 3], friendly_name="The near lane")}
    assert zones_hash(camera(**styled)) == base
    assert zones_hash(camera(**FOUR, zone_fifth=zone("0.1,0.1,0.2,0.1,0.2,0.2"))) == base


def test_the_hashed_text_is_pinned():
    """The stored notes hold this hash, so a change to the text it is made from turns every note into "changed"."""
    cam = camera(
        zone_capture=zone("0.5,0.25,0.75,0.25,0.75,0.5"),
        zone_near=zone("0.12344,0.12346,1,0,-0.00001,1.5"),
        zone_far=zone(enabled=False),
    )
    text = (
        '[["zone_capture",true,[[0.5,0.25],[0.75,0.25],[0.75,0.5]]],'
        '["zone_near",true,[[0.1234,0.1235],[1.0,0.0],[0.0,1.5]]],'
        '["zone_far",false,[[0.5,0.25],[0.75,0.25],[0.75,0.5]]],'
        '["zone_radar",null,null]]'
    )
    assert zones_hash(cam) == hashlib.sha256(text.encode()).hexdigest()


def test_a_corner_just_below_zero_hashes_as_zero():
    below = {**FOUR, "zone_far": zone("-0.00001,0.25,0.75,0.25,0.75,0.5")}
    at = {**FOUR, "zone_far": zone("0,0.25,0.75,0.25,0.75,0.5")}
    assert zones_hash(camera(**below)) == zones_hash(camera(**at))


def test_rename_replaces_a_note_left_under_the_new_key(notes):
    notes.fit("new", "stale")
    notes.settle({"old": "h"}, {})
    notes.rename("old", "new")
    assert row(notes, "old") is None and row(notes, "new") == ("h", 0, 0)


def test_the_hash_of_a_camera_with_no_zones_is_fixed():
    assert zones_hash({}) == zones_hash({"zones": {}}) == zones_hash({"zones": "odd"})
    assert len(zones_hash({})) == 64
