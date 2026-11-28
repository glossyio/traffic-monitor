"""The takes that wait: one row per place and camera, times on the boot clock, a row for one power-on."""

import pytest

from tm_control.core.state import State
from tm_control.modules.pictures.takes import Take, Takes

NOW = "2026-11-27T12:00:00+00:00"
PLACE = "3f9a1c2e-si"
OTHER = "7b2d4e6f-si"
BOOT = "6c1f0a3e-8b2d-4f5a-9e7c-1d2b3a4c5e6f"
OTHER_BOOT = "0a1b2c3d-0000-4000-8000-000000000000"


@pytest.fixture(autouse=True)
def nothing_logged(caplog):
    caplog.set_level("DEBUG")
    yield
    assert caplog.records == []


@pytest.fixture
def state(tmp_path):
    state = State(tmp_path / "state.sqlite")
    state.migrate()
    con = state.connect()
    with con:
        for survey_id in (PLACE, OTHER):
            con.execute(
                "INSERT INTO surveys (id, status, source, created_at, updated_at) VALUES (?, 'used', 'ui', ?, ?)",
                (survey_id, NOW, NOW),
            )
    con.close()
    return state


@pytest.fixture
def takes(state):
    return Takes(state)


def only(takes, survey_id=PLACE, camera="cam_a") -> Take:
    found = [take for take in takes.waiting() if (take.survey_id, take.camera) == (survey_id, camera)]
    assert len(found) == 1
    return found[0]


def test_a_start_makes_a_take_due_then(takes):
    takes.start(PLACE, "cam_a", "deployed", BOOT, 600.0)
    assert only(takes) == Take(
        survey_id=PLACE, camera="cam_a", reason="deployed", boot_id=BOOT, due=600.0, person_since=None,
        failing_since=None, replaces=None, window_day=None, gave_up=False,
    )
    assert takes.due(599.9) == []
    assert [take.camera for take in takes.due(600.0)] == ["cam_a"]


def test_a_second_start_moves_it_and_keeps_the_first_reason(takes):
    takes.start(PLACE, "cam_a", "deployed", BOOT, 600.0)
    takes.start(PLACE, "cam_a", "mounting", OTHER_BOOT, 900.0)
    take = only(takes)
    assert (take.reason, take.due, take.boot_id) == ("deployed", 900.0, OTHER_BOOT)
    assert len(takes.waiting()) == 1


def test_a_second_start_clears_what_the_old_view_saw(takes):
    takes.start(PLACE, "cam_a", "deployed", BOOT, 600.0)
    takes.save(Take(**{**only(takes).__dict__, "person_since": 10.0, "failing_since": 20.0}))
    assert (only(takes).person_since, only(takes).failing_since) == (10.0, 20.0)
    takes.start(PLACE, "cam_a", "setup", BOOT, 900.0)
    take = only(takes)
    assert (take.reason, take.due, take.person_since, take.failing_since) == ("deployed", 900.0, None, None)


def test_a_start_replaces_a_daylight_round_and_a_give_up(takes, state):
    con = state.connect()
    with con:
        con.execute(
            "INSERT INTO pictures (id, survey_id, camera, reason, mark, boot_id, clean_at, zones_at, clean_bytes, "
            "zones_bytes, facts) VALUES ('0123456789abcdef', ?, 'cam_a', 'deployed', 'person', 'boot', 1.0, 2.0, 3, "
            "4, '{}')", (PLACE,))
    con.close()
    takes.start(PLACE, "cam_a", "deployed", BOOT, 600.0)
    takes.save(Take(**{**only(takes).__dict__, "reason": "daylight", "replaces": "0123456789abcdef",
                       "window_day": "2026-11-28", "person_since": 5.0, "failing_since": 6.0}))
    takes.start(PLACE, "cam_a", "mounting", OTHER_BOOT, 900.0)
    assert only(takes) == Take(
        survey_id=PLACE, camera="cam_a", reason="mounting", boot_id=OTHER_BOOT, due=900.0, person_since=None,
        failing_since=None, replaces=None, window_day=None, gave_up=False,
    )

    takes.save(Take(**{**only(takes).__dict__, "gave_up": True, "person_since": 5.0}))
    assert only(takes).gave_up is True
    takes.start(PLACE, "cam_a", "setup", BOOT, 1200.0)
    assert only(takes) == Take(
        survey_id=PLACE, camera="cam_a", reason="setup", boot_id=BOOT, due=1200.0, person_since=None,
        failing_since=None, replaces=None, window_day=None, gave_up=False,
    )


def test_due_leaves_out_later_and_given_up_takes(takes):
    takes.start(PLACE, "cam_a", "deployed", BOOT, 300.0)
    takes.start(PLACE, "cam_b", "deployed", BOOT, 100.0)
    takes.start(PLACE, "cam_c", "deployed", BOOT, 200.0)
    takes.start(PLACE, "cam_d", "deployed", BOOT, 400.0)
    takes.save(Take(**{**only(takes, camera="cam_c").__dict__, "gave_up": True}))
    assert [take.camera for take in takes.due(300.0)] == ["cam_b", "cam_a"]  # oldest first
    assert [take.camera for take in takes.waiting()] == ["cam_b", "cam_c", "cam_a", "cam_d"]


def test_drop_and_drop_place(takes):
    takes.start(PLACE, "cam_a", "deployed", BOOT, 1.0)
    takes.start(PLACE, "cam_b", "deployed", BOOT, 1.0)
    takes.start(OTHER, "cam_a", "deployed", BOOT, 1.0)
    takes.drop(PLACE, "cam_a")
    assert {(t.survey_id, t.camera) for t in takes.waiting()} == {(PLACE, "cam_b"), (OTHER, "cam_a")}
    takes.drop_place(PLACE)
    assert {(t.survey_id, t.camera) for t in takes.waiting()} == {(OTHER, "cam_a")}


def test_keep_only_drops_other_places(takes):
    takes.start(PLACE, "cam_a", "deployed", BOOT, 1.0)
    takes.start(OTHER, "cam_a", "deployed", BOOT, 1.0)
    takes.keep_only(PLACE)
    assert [t.survey_id for t in takes.waiting()] == [PLACE]
    takes.keep_only(None)  # no place in use: no take waits
    assert takes.waiting() == []


def test_drop_other_boots(takes):
    takes.start(PLACE, "cam_a", "deployed", BOOT, 1.0)
    takes.start(PLACE, "cam_b", "deployed", OTHER_BOOT, 1.0)
    takes.start(OTHER, "cam_a", "deployed", OTHER_BOOT, 1.0)
    assert takes.drop_other_boots(BOOT) == 2
    assert [(t.survey_id, t.camera) for t in takes.waiting()] == [(PLACE, "cam_a")]
    assert takes.drop_other_boots(BOOT) == 0


def test_drop_gave_up_drops_only_a_row_that_gave_up(takes):
    takes.start(PLACE, "cam_a", "deployed", BOOT, 1.0)
    takes.start(PLACE, "cam_b", "deployed", BOOT, 1.0)
    takes.start(OTHER, "cam_a", "deployed", BOOT, 1.0)
    for survey_id in (PLACE, OTHER):
        takes.save(Take(**{**only(takes, survey_id).__dict__, "failing_since": 1.0, "gave_up": True}))
    takes.drop_gave_up(PLACE, "cam_a")
    assert {(t.survey_id, t.camera) for t in takes.waiting()} == {(PLACE, "cam_b"), (OTHER, "cam_a")}
    takes.drop_gave_up(PLACE, "cam_b")  # waiting, not given up: it stays
    takes.drop_gave_up(PLACE, "cam_c")  # no row: nothing
    assert {(t.survey_id, t.camera) for t in takes.waiting()} == {(PLACE, "cam_b"), (OTHER, "cam_a")}
