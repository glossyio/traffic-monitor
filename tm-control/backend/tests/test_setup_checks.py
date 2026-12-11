"""The reading the setup steps share (which cameras have counted at the place in use) and the First count check."""

import copy

import pytest

from tm_control.adapters.nodered import NodeRedError
from tm_control.core.checks import run_group
from tm_control.core.secrets import MissingSecret
from tm_control.modules.apps import contracts, setup

FRIGATE_CONFIG = "http://127.0.0.1:5000/api/config"
FRIGATE_VERSION = "http://127.0.0.1:5000/api/version"
SURVEY_ID = "0123abcd-si"
WAITING = "Waiting for detection."
CAMERA = "picam_h265"


@pytest.mark.parametrize("reading, key, expected", [
    (None, "a", True), ({"a": True}, "a", True), ({"a": False}, "a", False), ({}, "a", False)])
def test_in_service(reading, key, expected):
    assert setup.in_service(reading, key) is expected


@pytest.mark.parametrize("reading, expected", [
    (None, True), ({}, False), ({"a": False}, False), ({"a": False, "b": True}, True)])
def test_unit_in_service(reading, expected):
    assert setup.unit_in_service(reading) is expected


@pytest.fixture
def state(tmp_path):
    from tm_control.core.state import State

    state = State(tmp_path / "state.sqlite")
    state.migrate()
    return state


def with_place(state, survey_id=SURVEY_ID):
    from tm_control.modules.location.places import Places

    places = Places(state)
    places.create(survey_id, "", None, None, [], "ui", "in_use", None, now=1000)
    places.mark_reconciled(now=1000)
    return places


class FakeNodeRed:
    """Stands in for NodeRed in setup.py: records the tokens and survey ids it was asked with."""

    answer: object = {}
    asked: list = []

    def __init__(self, token):
        self.token = token

    def counted(self, survey_id):
        FakeNodeRed.asked.append((self.token, survey_id))
        if isinstance(FakeNodeRed.answer, Exception):
            raise FakeNodeRed.answer
        return FakeNodeRed.answer


@pytest.fixture
def node_red(monkeypatch):
    FakeNodeRed.answer, FakeNodeRed.asked = {}, []
    monkeypatch.setattr(setup, "NodeRed", FakeNodeRed)
    return FakeNodeRed


def test_counted_asks_node_red_for_the_place_in_use(apps, state, node_red):
    with_place(state)
    node_red.answer = {"a": True}
    context = apps.context(state)
    assert setup.counted(context) == {"a": True}
    assert setup.counted(context) == {"a": True}
    assert node_red.asked == [(apps.secrets.node_red_internal_token, SURVEY_ID)]


def test_counted_is_none_without_a_place_a_state_or_an_answer(apps, state, node_red):
    node_red.answer = {"a": True}
    assert setup.counted(apps.context(None)) is None
    assert setup.counted(apps.context(state)) is None  # no place in use
    assert node_red.asked == []
    with_place(state)
    node_red.answer = NodeRedError("unexpected")
    assert setup.counted(apps.context(state)) is None


def test_counted_is_none_without_a_token(apps, state, node_red, monkeypatch):
    def missing(self):
        raise MissingSecret("node_red_internal_token")

    with_place(state)
    monkeypatch.setattr(type(apps.secrets), "node_red_internal_token", property(missing))
    assert setup.counted(apps.context(state)) is None
    assert node_red.asked == []


def first_count(apps, reading):
    context = apps.context()
    context.probes[setup.COUNTED] = reading
    checks = run_group(contracts.GROUP.__class__("x", "X", [setup.first_count]), context).checks
    assert len(checks) == 1 and checks[0].id == "apps.first_count" and checks[0].title == "First count"
    return checks[0]


def detection(apps, **cameras):
    """Frigate's detection on (True) or off (False) for each named camera."""
    for name, on in cameras.items():
        apps.edit_json(FRIGATE_CONFIG, lambda config, name=name, on=on: config["cameras"][name]["detect"].update(
            enabled=on))


def two_cameras(apps):
    """Entries a and b, on Frigate's cameras of the same names."""

    def entries(data):
        data["sensors"]["cameras"] = {"a": {"enabled": True}, "b": {"enabled": True}}

    def second(config):
        config["cameras"] = {"a": config["cameras"][CAMERA], "b": copy.deepcopy(config["cameras"][CAMERA])}

    apps.edit_config_yml(entries)
    apps.edit_json(FRIGATE_CONFIG, second)


def expect(check, status, detail, fix=None):
    assert (check.status, check.detail) == (status, detail)
    assert check.fix == fix


def test_first_count_waits_while_detection_is_off(apps):
    detection(apps, **{CAMERA: False})
    expect(first_count(apps, {CAMERA: False}), "todo", WAITING)


def test_first_count_waits_when_no_entry_records(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"][CAMERA].update(enabled=False))
    expect(first_count(apps, {}), "todo", WAITING)


def test_first_count_says_what_to_do_when_detection_is_on_and_nothing_counted(apps):
    expect(first_count(apps, {CAMERA: False}), "todo",
           "picam_h265 hasn't counted anything at this place yet. Move something through the view and open the "
           "Dashboard. If nothing arrives, check in Frigate that zone_capture covers the area to count.",
           setup.DASHBOARD_LINK)


def test_first_count_names_the_camera_that_detects_and_the_one_that_waits(apps):
    two_cameras(apps)
    detection(apps, a=True, b=False)
    expect(first_count(apps, {"a": False, "b": False}), "todo",
           "a hasn't counted anything at this place yet. Move something through the view and open the Dashboard. If "
           "nothing arrives, check in Frigate that zone_capture covers the area to count. b is waiting for "
           "detection.", setup.DASHBOARD_LINK)


def test_first_count_says_haven_t_for_two_cameras_and_leaves_a_counted_one_out(apps):
    two_cameras(apps)
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"].update(c={"enabled": True}))
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"].update(c=copy.deepcopy(config["cameras"]["a"])))
    check = first_count(apps, {"a": True, "b": False, "c": False})
    assert check.detail.startswith("b and c haven't counted anything at this place yet.")


def test_first_count_does_not_name_a_camera_that_counted_while_a_new_one_waits(apps):
    two_cameras(apps)
    detection(apps, b=False)
    expect(first_count(apps, {"a": True}), "todo", WAITING)


def test_first_count_is_ok_when_the_camera_has_counted(apps):
    expect(first_count(apps, {CAMERA: True}), "ok", "picam_h265 has counted at this place.")


def test_first_count_is_ok_for_two_cameras_that_have_counted(apps):
    two_cameras(apps)
    expect(first_count(apps, {"a": True, "b": True}), "ok", "a and b have counted at this place.")


def test_first_count_names_frigate_s_camera_when_it_differs(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"].update(
        a=data["sensors"]["cameras"].pop(CAMERA) | {"frigate_camera": CAMERA}))
    expect(first_count(apps, {"a": True}), "ok", "a (picam_h265) has counted at this place.")


def test_first_count_is_unknown_when_node_red_cannot_say(apps):
    expect(first_count(apps, None), "unknown",
           "Node-RED didn't answer, so it isn't known whether anything has been counted at this place.")


def test_first_count_is_unknown_when_frigate_does_not_answer(apps):
    apps.answers[FRIGATE_VERSION] = (None, None)
    expect(first_count(apps, {CAMERA: True}), "unknown",
           "Frigate isn't answering, so the first count can't be checked.")


def test_first_count_is_unknown_in_safe_mode(apps):
    apps.edit_json(FRIGATE_CONFIG, lambda config: config.update(safe_mode=True))
    expect(first_count(apps, {CAMERA: True}), "unknown",
           "Frigate is in safe mode, with no cameras, so the first count can't be checked.")


def test_first_count_is_unknown_without_config_yml(apps):
    apps.config_yml.unlink()
    expect(first_count(apps, {CAMERA: True}), "unknown",
           "config.yml is missing, so the first count can't be checked.")


def test_a_recorded_camera_the_answer_does_not_list_has_not_counted(apps):
    check = first_count(apps, {})
    assert check.status == "todo" and "hasn't counted" in check.detail


def test_camera_rows_say_why_not(apps):
    assert contracts.camera_rows(apps.context())[0] is not None
    apps.answers[FRIGATE_VERSION] = (None, None)
    assert contracts.camera_rows(apps.context()) == (None, "Frigate isn't answering")


def test_first_count_is_the_last_check_of_the_apps_group():
    from tm_control.modules.apps import checks

    assert checks.GROUP.fns[-1] is setup.first_count
