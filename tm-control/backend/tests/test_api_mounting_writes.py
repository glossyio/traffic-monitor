"""What a save of the mounting would write: `writes` and `would_write` on GET and PUT
/api/v1/surveys/{survey_id}/mounting.

The fixtures and helpers are test_api_mounting.py's: fake mode, with a camera and its radar facing 0 from the
top-level block.
"""

import pytest

from tm_control.adapters.nodered import NodeRedError
from tm_control.modules.location.mounting import WRITE_FIELDS, Mounting, changed_fields

from test_api_mounting import (  # noqa: F401  (admin, no_waiting, recorded, and not_recorded are fixtures)
    AIR,
    CAMERA,
    CASE_A,
    POLE,
    POLE_DISTANCE,
    RADAR,
    STREET,
    admin,
    create,
    deploy,
    fill_camera,
    first_place,
    forget,
    hand_edit,
    hand_tick,
    item,
    mounting,
    no_waiting,
    not_recorded,
    of,
    put,
    recorded,
    saved,
    surveys_router,
)


def sensors_of(writes: list[dict]) -> list[tuple[str, str]]:
    return [(write["sensor_type"], write["sensor_name"]) for write in writes]


def form_as_loaded(state: dict) -> list[dict]:
    """Every sensor of a GET answer cut to the keys a save's item takes: the form as loaded, sent back."""
    keys = set(surveys_router.SensorMountingIn.model_fields)
    return [{key: value for key, value in sensor.items() if key in keys} for sensor in state["sensors"]]


def test_a_dry_run_names_every_field_a_save_would_change(admin, recorded):
    in_use = first_place(admin)
    answer = put(admin, in_use, [item(CAMERA, **POLE)], dry_run=True).json()
    assert answer["would_write"] is True
    assert answer["writes"] == [{
        "sensor_type": "cameras", "sensor_name": CAMERA[1],
        "fields": ["pitch_deg", "height_m", "view_distance_m", "mount", "measured"],
    }]
    # what counts for the question is as before
    assert {(c["field"], c["counts"]) for c in answer["changes"]} == {
        ("pitch_deg", False), ("height_m", False), ("mount", False),
    }


def test_a_radars_street_and_angles_are_named(admin, recorded):
    in_use = first_place(admin)
    answer = put(admin, in_use, [item(RADAR, **CASE_A)], dry_run=True).json()
    fields = of(answer["writes"], RADAR)["fields"]
    assert [f for f in fields if f.startswith("lane")] == [
        "lane_distance_m", "lane_width_m", "lanes_inbound", "lanes_outbound"]
    assert "inbound_side" in fields and "road_angle_deg" in fields
    assert fields[-2:] == ["cosine_inbound_deg", "cosine_outbound_deg"]


def test_saved_values_sent_again_would_write_nothing(admin, recorded):
    in_use = first_place(admin)
    put(admin, in_use, [item(CAMERA, **POLE)], moved=False)
    answer = put(admin, in_use, [item(CAMERA, **POLE)], dry_run=True).json()
    assert answer["would_write"] is False and answer["writes"] == []


def test_what_was_measured_alone_is_named(admin, recorded):
    in_use = first_place(admin)
    put(admin, in_use, [item(CAMERA, **POLE)], moved=False)
    other = {**POLE, "measured": "distance", "view_distance_m": POLE_DISTANCE}
    del other["pitch_deg"]
    answer = put(admin, in_use, [item(CAMERA, **other)], dry_run=True).json()
    assert of(answer["writes"], CAMERA)["fields"] == ["measured"] and answer["changes"] == []


def test_a_camera_written_for_its_radars_tick_is_named(admin, not_recorded):
    in_use = first_place(admin)
    answer = put(admin, in_use, [item(RADAR, heading_deg=0, intersection=True)], dry_run=True).json()
    assert "intersection" in of(answer["writes"], RADAR)["fields"]
    assert of(answer["writes"], CAMERA)["fields"] == ["intersection"]
    assert sensors_of(answer["writes"]) == [CAMERA, RADAR]  # the answer's order of sensors


def test_typing_the_angles_names_the_choice_and_the_keys(admin, not_recorded):
    in_use = first_place(admin)
    typed = {"heading_deg": 0, "cosine_typed": True, "cosine_inbound_deg": 19.0, "cosine_outbound_deg": 18.5}
    answer = put(admin, in_use, [item(RADAR, **typed)], dry_run=True).json()
    assert of(answer["writes"], RADAR)["fields"][-3:] == ["cosine_typed", "cosine_inbound_deg", "cosine_outbound_deg"]
    saved(admin, in_use, [item(RADAR, **typed)])
    answer = put(admin, in_use, [item(RADAR, **{**typed, "cosine_inbound_deg": 20.0})], dry_run=True).json()
    assert of(answer["writes"], RADAR)["fields"] == ["cosine_inbound_deg"]


def as_deployed(client, survey_id) -> None:
    pass


def after_a_save(client, survey_id) -> None:
    saved(client, survey_id, [item(CAMERA, **POLE), item(RADAR, **CASE_A)])


def with_the_copy_forgotten(client, survey_id) -> None:
    """After the save, the control app's copy holds no row for either sensor, so it isn't the file."""
    after_a_save(client, survey_id)
    forget(client, survey_id, CAMERA)
    forget(client, survey_id, RADAR)


def after_a_hand_edit(client, survey_id) -> None:
    after_a_save(client, survey_id)
    hand_edit(client, CAMERA, height_m=4.0)


def ticked_by_hand_on_the_camera(client, survey_id) -> None:
    hand_tick(client, CAMERA)


def after_a_return(client, survey_id) -> None:
    """The camera's values saved, a deploy elsewhere, and one back: they wait to be confirmed, offered as previous."""
    fill_camera(client, survey_id)
    deploy(client, create(client)["id"])
    deploy(client, survey_id)
    assert of(mounting(client, survey_id)["sensors"], CAMERA)["previous"] is not None


@pytest.mark.parametrize("before, would_write", [
    (as_deployed, False),
    (after_a_save, False),
    (with_the_copy_forgotten, True),
    (after_a_hand_edit, True),
    (ticked_by_hand_on_the_camera, True),
    (after_a_return, False),
], ids=lambda value: getattr(value, "__name__", str(value)))
def test_the_state_agrees_with_a_dry_run_of_the_form_as_loaded(admin, not_recorded, before, would_write):
    in_use = first_place(admin)
    before(admin, in_use)
    state = mounting(admin, in_use)
    r = put(admin, in_use, form_as_loaded(state), dry_run=True)
    assert r.status_code == 200, r.text
    assert (state["writes"], state["would_write"]) == (r.json()["writes"], r.json()["would_write"])
    assert state["would_write"] is would_write


def test_a_place_just_deployed_would_write_nothing(admin):
    in_use = first_place(admin)
    state = mounting(admin, in_use)
    assert state["would_write"] is False and state["writes"] == []


def test_a_form_a_save_would_refuse_still_loads_and_would_write_nothing(admin, not_recorded):
    """An air-quality monitor has a heading only, so a height typed into its block by hand makes a save of the form as
    loaded a 422: GET still answers, and says that save writes nothing."""
    in_use = first_place(admin)
    path = admin.app.state.config_path
    path.write_text(path.read_text().replace("sensorname01:\n            enabled: false",
                                             "sensorname01:\n            enabled: true"))
    hand_edit(admin, AIR, height_m=2.0)
    state = mounting(admin, in_use)
    assert of(state["sensors"], AIR)["height_m"] == 2.0
    assert state["writes"] == [] and state["would_write"] is False
    r = put(admin, in_use, form_as_loaded(state), dry_run=True)
    assert r.status_code == 422 and r.json()["error"]["detail"]["field"] == "height_m"


def test_a_save_answers_what_it_wrote(admin, not_recorded):
    in_use = first_place(admin)
    sent = [item(CAMERA, **POLE), item(RADAR, **CASE_A)]
    check = put(admin, in_use, sent, dry_run=True).json()
    assert sensors_of(check["writes"]) == [CAMERA, RADAR]
    answer = saved(admin, in_use, sent)
    assert answer["writes"] == check["writes"] and answer["would_write"] is True
    again = saved(admin, in_use, sent)
    assert again["writes"] == [] and again["would_write"] is False
    state = mounting(admin, in_use)  # and the form as the save left it would write nothing
    assert state["writes"] == [] and state["would_write"] is False


def test_a_dry_run_while_node_red_is_silent_still_lists_its_writes(admin, recorded, monkeypatch):
    in_use = first_place(admin)
    fill_camera(admin, in_use)

    def unreachable(*args):
        raise NodeRedError("unreachable")

    for name in ("deployments", "recorded", "report"):
        monkeypatch.setattr(admin.app.state.nodered, name, unreachable)
    sent = [item(CAMERA, **{**POLE, "height_m": 4.88}), item(RADAR, **CASE_A)]
    r = put(admin, in_use, sent, dry_run=True)
    assert r.status_code == 200, r.text
    answer = r.json()
    assert answer["would_write"] is True and sensors_of(answer["writes"]) == [CAMERA, RADAR]
    assert of(answer["writes"], CAMERA)["fields"] == ["height_m", "view_distance_m"]
    assert of(answer["writes"], RADAR)["fields"][-2:] == ["cosine_inbound_deg", "cosine_outbound_deg"]
    state = mounting(admin, in_use)
    assert state["nodered"] is False and state["writes"] == [] and state["would_write"] is False


def test_every_field_a_write_can_name_is_named_in_order():
    before = Mounting(sensor_type="radars", sensor_name=RADAR[1])
    after = Mounting(
        sensor_type="radars", sensor_name=RADAR[1], heading_deg=90, pitch_deg=12.0, height_m=3.0, view_distance_m=14.11,
        measured="pitch", mount="pole", road_angle_deg=20.0, **STREET, turn_lane=True, intersection=True,
        cosine_typed=True,
    )
    assert changed_fields(before, after, (0.0, 0.0), (19.0, 18.5)) == list(WRITE_FIELDS)
    assert changed_fields(before, before.model_copy(update={"cosine_typed": False}), None, None) == []  # not said
    # each angle is named only when it is more than 0.05 degrees from the file's, and only for a radar's pairs
    assert changed_fields(before, before, (19.0, 18.5), (19.04, 18.4)) == ["cosine_outbound_deg"]
    assert changed_fields(before, after, None, None) == list(WRITE_FIELDS[:-2])
