"""FakeNodeRed, fake mode's and the API tests' Node-RED: its deployment engine reads how each sensor is mounted from
config.yml and compares it as the flows' "deployment engine" does, and its endpoints for a mounting answer, and refuse,
as the real ones do."""

import copy
import time

import pytest

from tm_control.adapters.nodered import NodeRedError
from tm_control.core.radar_settings import expected
from tm_control.fake import FakeNodeRed
from tm_control.modules.location.config import NodeRedConfig
from tm_control.modules.location.mounting import Mounting

SURVEY = "0000000a-si"
CONFIG = f"""deployment:
    lat: 45.0
    lon: -122.0
    heading_deg: 0
    survey_id: {SURVEY}

sensors:
    cameras:
        cam:
            enabled: true
    radars:
        rad:
            enabled: true
    airquality_monitors:
        air:
            enabled: true
"""


@pytest.fixture
def path(tmp_path):
    target = tmp_path / "config.yml"
    target.write_text(CONFIG)
    return target


@pytest.fixture
def fake(path):
    return FakeNodeRed(path)


def mounting(name="cam", sensor_type="cameras", **values):
    return Mounting(sensor_type=sensor_type, sensor_name=name, **values)


def write(path, fake, *mountings):
    config = NodeRedConfig(path)
    for each in mountings:
        config.set_sensor_mounting(each.sensor_type, each.sensor_name, each)
    assert config.save()
    fake.after_config_write()


def open_rows(fake, name="cam"):
    return [row for row in fake.rows if row["sensorName"] == name and row["entryEndDateTime"] is None]


def closed_rows(fake, name="cam"):
    return [row for row in fake.rows if row["sensorName"] == name and row["entryEndDateTime"] is not None]


FIVE = ("heading_deg", "pitch_deg", "height_m", "view_distance_m", "mount")


def test_rows_carry_the_five(fake):
    row = open_rows(fake)[0]
    assert [row[key] for key in FIVE] == [0, None, None, None, None]


def test_fake_engine_starts_a_deployment_on_a_mounting_change(path, fake):
    first = open_rows(fake)[0]
    radar = open_rows(fake, "rad")[0]
    write(path, fake, mounting(heading_deg=0, pitch_deg=15.0, height_m=3.66, mount="pole"))
    now = open_rows(fake)
    assert len(now) == 1 and now[0]["id"] != first["id"]
    assert [now[0][key] for key in FIVE] == [0, 15.0, 3.66, None, "pole"]
    assert len(closed_rows(fake)) == 1 and closed_rows(fake)[0]["id"] == first["id"]
    assert open_rows(fake, "rad") == [radar]  # a sensor that didn't change keeps its row
    for key, value in (("pitch_deg", 20.0), ("height_m", 4.0), ("view_distance_m", 9.5), ("mount", "tripod")):
        before = open_rows(fake)[0]["id"]
        write(path, fake, mounting(**{**{"heading_deg": 0, "pitch_deg": 15.0, "height_m": 3.66, "mount": "pole"},
                                      key: value}))
        assert open_rows(fake)[0]["id"] != before, key
        write(path, fake, mounting(heading_deg=0, pitch_deg=15.0, height_m=3.66, mount="pole"))


NO_SURVEY = CONFIG.replace(f"    survey_id: {SURVEY}\n", "")


def test_fake_engine_adopts_a_row_from_before_any_survey_when_mounted_the_same(tmp_path):
    bare = tmp_path / "bare.yml"
    bare.write_text(NO_SURVEY)
    fake = FakeNodeRed(bare)
    row = open_rows(fake)[0]
    assert row["survey_id"] is None
    bare.write_text(CONFIG)
    fake.after_config_write()
    assert open_rows(fake)[0] is row and row["survey_id"] == SURVEY  # the same mounting: adopted in place


def test_fake_engine_starts_a_new_deployment_rather_than_adopt_a_row_mounted_another_way(tmp_path):
    bare = tmp_path / "bare.yml"
    bare.write_text(NO_SURVEY)
    fake = FakeNodeRed(bare)
    row = open_rows(fake)[0]
    bare.write_text(CONFIG.replace(
        "cam:\n            enabled: true",
        "cam:\n            enabled: true\n            deployment:\n                heading_deg: 0\n"
        "                height_m: 2.5",
    ))
    fake.after_config_write()
    assert row["entryEndDateTime"] is not None and row["survey_id"] is None
    assert open_rows(fake)[0]["survey_id"] == SURVEY and open_rows(fake)[0]["height_m"] == 2.5


def test_fake_correct_mounting_then_the_file_starts_none(path, fake):
    row = open_rows(fake)[0]
    fake.correct_mounting(row["id"], {
        "heading_deg": 40, "pitch_deg": 15.0, "height_m": 3.66, "view_distance_m": 13.66, "mount": "pole",
        "road_angle_deg": None,
    })
    assert [row[key] for key in FIVE] == [40, 15.0, 3.66, 13.66, "pole"]
    count = len(fake.rows)
    write(path, fake, mounting(heading_deg=40, pitch_deg=15.0, height_m=3.66, view_distance_m=13.66, mount="pole"))
    assert len(fake.rows) == count and open_rows(fake)[0] is row  # the file now says what the row says


def test_fake_correct_mounting_clears_and_rounds_like_the_flows(fake):
    row = open_rows(fake)[0]
    fake.correct_mounting(row["id"], {
        "heading_deg": 40.0, "pitch_deg": 15.04, "height_m": 3.666, "view_distance_m": 90.04, "mount": None,
        "road_angle_deg": 20.04,
    })
    assert [row[key] for key in FIVE] == [40, 15.0, 3.67, 90.04, None] and row["road_angle_deg"] == 20.0
    fake.correct_mounting(row["id"], dict.fromkeys((*FIVE, "road_angle_deg")))
    assert [row[key] for key in FIVE] == [None] * 5 and row["road_angle_deg"] is None


EIGHT = ("road_angle_deg", "lane_distance_m", "lane_width_m", "lanes_inbound", "lanes_outbound", "turn_lane",
         "inbound_side", "intersection")
STREET = {"lane_distance_m": 4.5, "lane_width_m": 3.5, "lanes_inbound": 2, "lanes_outbound": 1, "turn_lane": True,
          "inbound_side": "near"}


def test_rows_carry_the_eight(fake):
    row = open_rows(fake, "rad")[0]
    assert [row[key] for key in EIGHT] == [None] * 8


def radar(**values):
    return mounting("rad", "radars", heading_deg=0, height_m=2.13, pitch_deg=15.0, measured="pitch", **values)


def test_fake_engine_starts_a_deployment_on_a_new_road_angle(path, fake):
    write(path, fake, radar(road_angle_deg=20.0))
    first = open_rows(fake, "rad")[0]
    assert first["road_angle_deg"] == 20.0 and len(closed_rows(fake, "rad")) == 1
    fake.after_config_write()
    assert open_rows(fake, "rad") == [first]  # the same angle: nothing starts
    write(path, fake, radar(road_angle_deg=30.0))
    assert open_rows(fake, "rad")[0]["id"] != first["id"] and open_rows(fake, "rad")[0]["road_angle_deg"] == 30.0
    assert len(closed_rows(fake, "rad")) == 2
    write(path, fake, radar())  # an angle taken out is a change of a value that was set too
    assert open_rows(fake, "rad")[0]["road_angle_deg"] is None and len(closed_rows(fake, "rad")) == 3


def test_fake_engine_heals_the_street_in_place(path, fake):
    write(path, fake, radar(road_angle_deg=20.0))
    row = open_rows(fake, "rad")[0]
    count = len(fake.rows)
    write(path, fake, radar(road_angle_deg=20.0, intersection=True, **STREET))
    assert len(fake.rows) == count and open_rows(fake, "rad") == [row]  # the same row, healed
    assert [row[key] for key in EIGHT[1:]] == [4.5, 3.5, 2, 1, True, "near", True]
    write(path, fake, radar(road_angle_deg=20.0))
    assert open_rows(fake, "rad") == [row] and [row[key] for key in EIGHT[1:]] == [None] * 7


def test_fake_engine_leaves_a_rows_street_alone_while_no_survey_is_named(tmp_path):
    bare = tmp_path / "bare.yml"
    bare.write_text(NO_SURVEY.replace(
        "rad:\n            enabled: true",
        "rad:\n            enabled: true\n            deployment:\n                heading_deg: 0\n"
        "                lanes_inbound: 1\n"))
    fake = FakeNodeRed(bare)
    row = open_rows(fake, "rad")[0]
    bare.write_text(bare.read_text().replace("lanes_inbound: 1", "lanes_inbound: 2"))
    fake.after_config_write()
    assert open_rows(fake, "rad") == [row] and row["lanes_inbound"] == 1  # a row keeps its own, as it keeps its zone


def test_a_row_adopts_the_street_with_the_survey(tmp_path):
    bare = tmp_path / "bare.yml"
    bare.write_text(NO_SURVEY.replace(
        "rad:\n            enabled: true",
        "rad:\n            enabled: true\n            deployment:\n                heading_deg: 0\n"
        "                road_angle_deg: 20\n                lanes_inbound: 1\n                lane_width_m: 3.5\n"))
    fake = FakeNodeRed(bare)
    row = open_rows(fake, "rad")[0]
    assert (row["road_angle_deg"], row["lanes_inbound"], row["lane_width_m"]) == (20.0, 1, 3.5)
    named = f"    heading_deg: 0\n    survey_id: {SURVEY}\n"
    bare.write_text(bare.read_text().replace("    heading_deg: 0\n", named, 1))
    fake.after_config_write()
    assert open_rows(fake, "rad") == [row] and row["survey_id"] == SURVEY


def write_keys(path, fake, name, inbound, outbound, enabled=None):
    config = NodeRedConfig(path)
    config.set_radar_cosine(name, inbound, outbound)
    assert config.save()
    fake.after_config_write()


def test_the_fake_radar_answers_the_files_keys_after_a_pause(path, fake):
    clock = [1000.0]
    fake._clock = lambda: clock[0]
    assert FakeNodeRed.RADAR_ANSWERS_AFTER == 3.0
    write_keys(path, fake, "rad", 20.0, 10.5)
    clock[0] += 2.9
    info = fake.report()["radars"]["rad"]["info"]
    assert (info["cosine_inbound_deg"], info["cosine_outbound_deg"]) == (0, 0)  # what it answered last
    clock[0] += 0.2
    info = fake.report()["radars"]["rad"]["info"]
    assert (info["cosine_inbound_deg"], info["cosine_outbound_deg"]) == (20.0, 10.5)
    assert list(info) == ["part_number", "firmware_version", "cosine_inbound_deg", "cosine_outbound_deg", "speed_unit",
                          "sampling_rate", "speed_min", "magnitude_min", "answered_at"]
    assert (info["part_number"], info["speed_unit"]) == ("OPS243-A", "mph") and "serial" not in str(info).lower()
    assert info["answered_at"].endswith("Z")
    write_keys(path, fake, "rad", None, None)  # taken out: the radar is sent 0 and 0
    assert fake.report()["radars"]["rad"]["info"]["cosine_inbound_deg"] == 20.0
    clock[0] += 3.0
    assert fake.report()["radars"]["rad"]["info"]["cosine_inbound_deg"] == 0


def test_the_fake_radar_answers_at_the_start(path):
    path.write_text(CONFIG.replace("rad:\n            enabled: true", "rad:\n            enabled: true\n"
                                   "            cosine_inbound_deg: 5\n"))
    info = FakeNodeRed(path).report()["radars"]["rad"]["info"]
    assert (info["cosine_inbound_deg"], info["cosine_outbound_deg"]) == (5, 0)


@pytest.mark.parametrize("unset", [None, ""])
def test_the_fake_radar_unset_answers_as_before(path, unset):
    fake = FakeNodeRed(path) if unset is None else FakeNodeRed(path, radar=unset)
    clock = [1000.0]
    fake._clock = lambda: clock[0]
    write_keys(path, fake, "rad", 20.0, 10.5)
    clock[0] += 2.9
    assert fake.report()["radars"]["rad"]["info"]["cosine_inbound_deg"] == 0
    clock[0] += 0.2
    info = fake.report()["radars"]["rad"]["info"]
    assert (info["cosine_inbound_deg"], info["cosine_outbound_deg"]) == (20.0, 10.5)


def test_a_late_fake_radar_keeps_its_first_answer_and_never_answers_a_change(path):
    fake = FakeNodeRed(path, radar="late")
    clock = [1000.0]
    fake._clock = lambda: clock[0]
    first = fake.report()["radars"]["rad"]["info"]
    assert first["part_number"] == "OPS243-A"  # the unit was already running
    write_keys(path, fake, "rad", 20.0, 10.5)
    for seconds in (3.0, 60.0, 3600.0):
        clock[0] += seconds
        assert fake.report()["radars"]["rad"]["info"] == first
    assert (first["cosine_inbound_deg"], first["cosine_outbound_deg"]) == (0, 0)


def test_a_silent_fake_radar_gives_no_answer_at_all(path):
    fake = FakeNodeRed(path, radar="silent")
    clock = [1000.0]
    fake._clock = lambda: clock[0]
    report = fake.report()["radars"]["rad"]
    assert report["info"] is None and report["enabled"] is True and report["port_open"] is True
    write_keys(path, fake, "rad", 20.0, 10.5)
    clock[0] += 60.0
    assert fake.report()["radars"]["rad"]["info"] is None


def test_a_fake_radar_without_angles_answers_without_the_two_angles(path):
    fake = FakeNodeRed(path, radar="no_angles")
    clock = [1000.0]
    fake._clock = lambda: clock[0]
    write_keys(path, fake, "rad", 20.0, 10.5)
    clock[0] += 2.9
    assert "cosine_inbound_deg" not in fake.report()["radars"]["rad"]["info"]
    clock[0] += 0.2
    info = fake.report()["radars"]["rad"]["info"]
    assert list(info) == ["part_number", "firmware_version", "speed_unit", "sampling_rate", "speed_min",
                          "magnitude_min", "answered_at"]
    assert info["part_number"] == "OPS243-A" and "serial" not in str(info).lower()


def write_settings(path, fake, name, unit, speed_min, magnitude_min, commands=()):
    config = NodeRedConfig(path)
    config.set_radar_settings(name, unit, speed_min, magnitude_min, list(commands))
    assert config.save()
    fake.after_config_write()


def settings_of(info):
    return (info["speed_unit"], info["speed_min"], info["magnitude_min"])


def test_the_fake_radar_answers_the_files_three_settings_after_a_pause(path, fake):
    clock = [1000.0]
    fake._clock = lambda: clock[0]
    assert settings_of(fake.report()["radars"]["rad"]["info"]) == ("mph", 5, 20)
    write_settings(path, fake, "rad", "kmph", None, None)
    clock[0] += 2.9
    assert settings_of(fake.report()["radars"]["rad"]["info"]) == ("mph", 5, 20)  # what it answered last
    clock[0] += 0.2
    assert settings_of(fake.report()["radars"]["rad"]["info"]) == expected("kmph", None, None) == ("kmph", 8.0, 20)
    write_settings(path, fake, "rad", "mph", 7.0, 30)
    clock[0] += 3.0
    assert settings_of(fake.report()["radars"]["rad"]["info"]) == ("mph", 7.0, 30)


def test_a_change_of_only_the_list_is_a_change_the_radar_answers_after_a_pause(path, fake):
    clock = [1000.0]
    fake._clock = lambda: clock[0]
    before = fake.report()["radars"]["rad"]["info"]
    write_settings(path, fake, "rad", "mph", None, None, ["oD"])
    assert fake.report()["radars"]["rad"]["info"] == before  # not yet
    clock[0] += 3.0
    after = fake.report()["radars"]["rad"]["info"]
    assert after["answered_at"] != before["answered_at"] and settings_of(after) == ("mph", 5, 20)


def test_the_fake_radar_answers_the_settings_at_the_start(path):
    path.write_text(CONFIG.replace("rad:\n            enabled: true", "rad:\n            enabled: true\n"
                                   "            speed_unit: cmps\n            magnitude_min: 40\n"))
    info = FakeNodeRed(path).report()["radars"]["rad"]["info"]
    assert settings_of(info) == ("cmps", 224.0, 40)


def test_a_bad_unit_in_the_file_is_answered_as_mph(path):
    path.write_text(CONFIG.replace("rad:\n            enabled: true", "rad:\n            enabled: true\n"
                                   "            speed_unit: knots\n            speed_min: -3\n"))
    assert settings_of(FakeNodeRed(path).report()["radars"]["rad"]["info"]) == ("mph", 5.0, 20)


def test_a_late_fake_radar_keeps_its_first_settings(path):
    fake = FakeNodeRed(path, radar="late")
    clock = [1000.0]
    fake._clock = lambda: clock[0]
    write_settings(path, fake, "rad", "kmph", 7.0, 30)
    clock[0] += 3600.0
    assert settings_of(fake.report()["radars"]["rad"]["info"]) == ("mph", 5, 20)


def test_a_silent_fake_radar_answers_no_settings(path):
    fake = FakeNodeRed(path, radar="silent")
    clock = [1000.0]
    fake._clock = lambda: clock[0]
    write_settings(path, fake, "rad", "kmph", 7.0, 30)
    clock[0] += 60.0
    assert fake.report()["radars"]["rad"]["info"] is None


def test_a_fake_radar_without_angles_still_answers_the_settings(path):
    fake = FakeNodeRed(path, radar="no_angles")
    clock = [1000.0]
    fake._clock = lambda: clock[0]
    write_settings(path, fake, "rad", "kmph", 7.0, 30)
    clock[0] += 3.0
    info = fake.report()["radars"]["rad"]["info"]
    assert "cosine_inbound_deg" not in info and settings_of(info) == ("kmph", 7.0, 30)


@pytest.mark.parametrize("value", ["slow", "Late", "none", "1"])
def test_an_unknown_fake_radar_value_is_refused_naming_the_three(path, value):
    with pytest.raises(ValueError) as refused:
        FakeNodeRed(path, radar=value)
    assert str(refused.value) == "TM_CONTROL_FAKE_RADAR must be late, silent, or no_angles."


def test_the_app_reads_the_fake_radar_switch_and_refuses_an_unknown_value(settings, monkeypatch):
    from tm_control.app import create_app

    monkeypatch.setenv("TM_CONTROL_FAKE_RADAR", "silent")
    assert create_app(settings).state.nodered.radar == "silent"
    monkeypatch.setenv("TM_CONTROL_FAKE_RADAR", "")
    assert create_app(settings).state.nodered.radar == ""
    monkeypatch.delenv("TM_CONTROL_FAKE_RADAR")
    assert create_app(settings).state.nodered.radar == ""
    monkeypatch.setenv("TM_CONTROL_FAKE_RADAR", "slow")
    with pytest.raises(ValueError, match="late, silent, or no_angles"):
        create_app(settings)


def test_the_report_lists_every_radar_the_file_lists(path):
    path.write_text(CONFIG.replace("    airquality_monitors:", "        rad2:\n            enabled: false\n"
                                   "    airquality_monitors:"))
    report = FakeNodeRed(path).report()
    assert list(report["radars"]) == ["rad", "rad2"]
    on, off = report["radars"]["rad"], report["radars"]["rad2"]
    assert (on["enabled"], on["port_open"]) == (True, True) and on["last_reading_at"].endswith("Z")
    assert off == {"enabled": False, "port_open": False, "last_reading_at": None, "info": None}


def test_a_radar_that_is_off_has_no_info(path, fake):
    clock = [1000.0]
    fake._clock = lambda: clock[0]
    text = path.read_text()
    path.write_text(text.replace("rad:\n            enabled: true", "rad:\n            enabled: false"))
    fake.after_config_write()
    clock[0] += 5
    off = fake.report()["radars"]["rad"]
    assert off["info"] is None and off["port_open"] is False and off["last_reading_at"] is None
    path.write_text(text)  # on again: it has answered nothing yet, and answers 3 s later
    fake.after_config_write()
    assert fake.report()["radars"]["rad"]["info"] is None
    clock[0] += 3
    assert fake.report()["radars"]["rad"]["info"]["part_number"] == "OPS243-A"


def test_fake_recorded_follows_the_rows_age(fake):
    now = int(time.time() * 1000)
    camera, radar, air = open_rows(fake)[0], open_rows(fake, "rad")[0], open_rows(fake, "air")[0]
    assert FakeNodeRed.RECORDS_AFTER == 30.0
    assert fake.recorded(SURVEY) == {camera["id"]: False, radar["id"]: False, air["id"]: None}
    camera["entryStartDateTime"] = now - 31_000
    radar["entryStartDateTime"] = now - 29_000
    air["entryStartDateTime"] = now - 3_600_000  # an air-quality monitor is never known to have recorded
    assert fake.recorded(SURVEY) == {camera["id"]: True, radar["id"]: False, air["id"]: None}
    camera["entryEndDateTime"] = now  # only open rows are listed
    assert camera["id"] not in fake.recorded(SURVEY)
    assert fake.recorded("ffffffff-si") == {}
    with pytest.raises(NodeRedError) as raised:
        fake.recorded("nope")
    assert raised.value.code == "bad_request"


def test_fake_counted_follows_the_cameras_rows_age(fake):
    now = int(time.time() * 1000)
    camera = open_rows(fake)[0]
    assert fake.counted(SURVEY) == {"cam": False}  # a radar's or a monitor's row isn't listed
    camera["entryStartDateTime"] = now - 29_000
    assert fake.counted(SURVEY) == {"cam": False}
    camera["entryStartDateTime"] = now - 31_000
    assert fake.counted(SURVEY) == {"cam": True}
    camera["entryEndDateTime"] = now  # only open rows are listed
    assert fake.counted(SURVEY) == {}
    assert fake.counted("ffffffff-si") == {}
    with pytest.raises(NodeRedError) as raised:
        fake.counted("nope")
    assert raised.value.code == "bad_request"


GOOD = {"heading_deg": 40, "pitch_deg": 15.0, "height_m": 3.66, "view_distance_m": 13.66, "mount": "pole",
        "road_angle_deg": 20.0}


@pytest.mark.parametrize("key, value", [
    ("heading_deg", 360), ("heading_deg", -1), ("heading_deg", 40.5), ("heading_deg", "40"), ("heading_deg", True),
    ("pitch_deg", -0.1), ("pitch_deg", 90.06), ("pitch_deg", "15"), ("pitch_deg", True),
    ("height_m", 0), ("height_m", 0.004), ("height_m", 100.01), ("height_m", "3"), ("height_m", False),
    ("view_distance_m", -1), ("view_distance_m", 1000.01), ("view_distance_m", "12"),
    ("mount", "Pole"), ("mount", " pole"), ("mount", ""), ("mount", "a" * 33), ("mount", 5), ("mount", ["pole"]),
    ("road_angle_deg", 90), ("road_angle_deg", 89.06), ("road_angle_deg", -0.06), ("road_angle_deg", "20"),
    ("road_angle_deg", True), ("road_angle_deg", [20]),
])
def test_fake_correct_mounting_refuses_what_the_flows_refuse(fake, key, value):
    row = open_rows(fake)[0]
    with pytest.raises(NodeRedError) as raised:
        fake.correct_mounting(row["id"], {**GOOD, key: value})
    assert (raised.value.code, raised.value.status) == ("bad_request", 400)
    assert [row[key] for key in FIVE] == [0, None, None, None, None]  # nothing was changed
    assert row["road_angle_deg"] is None


def test_fake_correct_mounting_refuses_a_missing_key_a_bad_id_and_a_body_that_is_not_a_mapping(fake):
    row = open_rows(fake)[0]
    for body in ({key: value for key, value in GOOD.items() if key != "mount"},
                 {key: value for key, value in GOOD.items() if key != "road_angle_deg"}, None, [], "x"):
        with pytest.raises(NodeRedError):
            fake.correct_mounting(row["id"], body)
    for deployment_id in ("", "nope", None, 7):
        with pytest.raises(NodeRedError):
            fake.correct_mounting(deployment_id, GOOD)


def test_fake_correct_mounting_accepts_the_limits_themselves(fake):
    row = open_rows(fake)[0]
    for values in (
        {"heading_deg": 0, "pitch_deg": 0, "height_m": 0.01, "view_distance_m": 0, "mount": "a",
         "road_angle_deg": 0},
        {"heading_deg": 359, "pitch_deg": 90, "height_m": 100, "view_distance_m": 1000, "mount": "a" * 32,
         "road_angle_deg": 89},
    ):
        fake.correct_mounting(row["id"], values)
        assert [row[key] for key in FIVE] == list(values.values())[:5]
        assert row["road_angle_deg"] == values["road_angle_deg"]


def test_fake_correct_mounting_takes_the_six(fake):
    """The angle into the road is the sixth key: a body without it is refused, and a row from the engine has one."""
    row = open_rows(fake)[0]
    assert row["road_angle_deg"] is None  # the fake's rows carry the key, as the real rows do
    fake.correct_mounting(row["id"], {**GOOD, "road_angle_deg": 20.04})
    assert row["road_angle_deg"] == 20.0  # one decimal
    with pytest.raises(NodeRedError) as raised:
        fake.correct_mounting(row["id"], {key: value for key, value in GOOD.items() if key != "road_angle_deg"})
    assert (raised.value.code, raised.value.status) == ("bad_request", 400)
    assert row["road_angle_deg"] == 20.0
    assert next(each for each in fake.deployments(SURVEY) if each["id"] == row["id"])["road_angle_deg"] == 20.0


def test_the_fake_answers_the_people_check(fake):
    assert fake.tracked("cam") == [{"label": "car", "stationary": True}]
    fake.tracked("cam").append({"label": "person", "stationary": False})  # an answer is a copy
    assert fake.tracked("cam") == [{"label": "car", "stationary": True}]
    fake.tracked_objects = [{"label": "person", "stationary": True}]
    assert fake.tracked("cam") == [{"label": "person", "stationary": True}]
    fake.tracked_objects = None
    assert fake.tracked("cam") is None


def test_the_report_has_the_database_size(fake):
    report = fake.report()
    assert report["database_bytes"] == FakeNodeRed.DATABASE_BYTES == 734_003_200
    assert list(report)[:3] == ["status", "schema_version", "database_bytes"]


def test_the_report_names_the_survey_and_no_precision(fake):
    assert fake.report()["deployment"] == {"survey_id": SURVEY}
    assert not hasattr(fake, "set_precision")


def test_new_rows_are_stored_at_two_places(tmp_path):
    target = tmp_path / "config.yml"
    target.write_text(CONFIG.replace("lat: 45.0\n    lon: -122.0", "lat: 45.52252\n    lon: -122.6912"))
    row = open_rows(FakeNodeRed(target))[0]
    assert (row["lat"], row["lon"], row["location_precision"]) == (45.52, -122.69, 2)


def test_a_place_with_no_location_starts_rows_with_none(tmp_path):
    target = tmp_path / "config.yml"
    target.write_text(CONFIG.replace("lat: 45.0\n    lon: -122.0", "lat:\n    lon:"))
    row = open_rows(FakeNodeRed(target))[0]
    assert (row["lat"], row["lon"], row["location_precision"]) == (None, None, None)


def test_a_database_precision_key_changes_no_row(tmp_path):
    target = tmp_path / "config.yml"
    target.write_text(CONFIG.replace("    survey_id:", "    database_precision: 'none'\n    survey_id:"))
    row = open_rows(FakeNodeRed(target))[0]
    assert (row["lat"], row["lon"], row["location_precision"]) == (45.0, -122.0, 2)


# The place's time zone

NEW_YORK, TOKYO, BERLIN = "America/New_York", "Asia/Tokyo", "Europe/Berlin"


def set_file_zone(path, fake, zone):
    config = NodeRedConfig(path)
    config.set_timezone(zone)
    config.save()
    fake.after_config_write()


def ids(fake):
    return sorted(row["id"] for row in fake.rows)


def test_rows_carry_the_zone(path):
    set_file_zone(path, FakeNodeRed(path), NEW_YORK)
    fake = FakeNodeRed(path)
    assert fake.rows and all(row["timezone"] == NEW_YORK for row in fake.rows)


def test_a_row_with_no_zone_in_the_file_has_none(fake):
    assert fake.rows and all(row["timezone"] is None for row in fake.rows)


def test_fake_engine_heals_the_zone_and_starts_nothing(path, fake):
    before = ids(fake)
    set_file_zone(path, fake, NEW_YORK)
    assert ids(fake) == before and all(row["timezone"] == NEW_YORK for row in fake.rows)
    assert not [row for row in fake.rows if row["entryEndDateTime"] is not None]
    set_file_zone(path, fake, BERLIN)
    assert ids(fake) == before and all(row["timezone"] == BERLIN for row in fake.rows)
    set_file_zone(path, fake, None)
    assert ids(fake) == before and all(row["timezone"] is None for row in fake.rows)
    assert not [row for row in fake.rows if row["entryEndDateTime"] is not None]


def test_fake_engine_adopts_a_row_at_the_files_zone(tmp_path):
    target = tmp_path / "config.yml"
    target.write_text(CONFIG.replace(f"    survey_id: {SURVEY}\n", "    survey_id:\n    timezone: Asia/Tokyo\n"))
    fake = FakeNodeRed(target)
    assert all(row["survey_id"] is None and row["timezone"] == TOKYO for row in fake.rows)
    before = ids(fake)
    config = NodeRedConfig(target)
    config.set_survey_id(SURVEY)
    config.set_timezone(NEW_YORK)
    config.save()
    fake.after_config_write()
    assert ids(fake) == before  # adopted, not started
    assert all(row["survey_id"] == SURVEY and row["timezone"] == NEW_YORK for row in fake.rows)


def test_fake_engine_without_a_survey_leaves_the_zone(tmp_path):
    target = tmp_path / "config.yml"
    target.write_text(CONFIG.replace(f"    survey_id: {SURVEY}\n", "    survey_id:\n    timezone: Asia/Tokyo\n"))
    fake = FakeNodeRed(target)
    # the rows came from before any survey; the file's zone is not applied to a row kept under no survey
    for row in fake.rows:
        row["timezone"] = BERLIN
    before = ids(fake)
    set_file_zone(target, fake, NEW_YORK)
    assert ids(fake) == before and all(row["timezone"] == BERLIN for row in fake.rows)


def test_fake_set_timezone_rewrites_every_row_of_the_place(path, fake):
    other = {**fake.rows[0], "id": "1700000000000-0badf00d-d", "survey_id": "0000000b-si", "timezone": BERLIN}
    ended = {**fake.rows[0], "id": "1700000000001-0badf00d-d", "entryEndDateTime": 1, "timezone": None}
    fake.rows.extend([other, ended])
    before = ids(fake)
    assert fake.set_timezone(SURVEY, TOKYO) is None
    by_survey = [row for row in fake.rows if row["survey_id"] == SURVEY]
    assert any(row["entryEndDateTime"] is not None for row in by_survey)
    assert any(row["entryEndDateTime"] is None for row in by_survey)
    assert all(row["timezone"] == TOKYO for row in by_survey)
    assert other["timezone"] == BERLIN
    fake.set_timezone(SURVEY, None)
    assert all(row["timezone"] is None for row in fake.rows if row["survey_id"] == SURVEY)
    assert ids(fake) == before


def test_fake_set_timezone_trims_like_the_flows(fake):
    fake.set_timezone(SURVEY, f"  {TOKYO} ")
    assert all(row["timezone"] == TOKYO for row in fake.rows if row["survey_id"] == SURVEY)


@pytest.mark.parametrize("survey_id, zone", [
    ("nope", TOKYO), (5, TOKYO), (SURVEY, 5), (SURVEY, ""), (SURVEY, "   "), (SURVEY, "not a zone!"),
    (SURVEY, "a/b/c/d"), (SURVEY, "x" * 65), (SURVEY, "../../etc/passwd"), (SURVEY, ["Asia/Tokyo"]),
])
def test_fake_set_timezone_refuses_what_the_flows_refuse(fake, survey_id, zone):
    before = [row["timezone"] for row in fake.rows]
    with pytest.raises(NodeRedError) as raised:
        fake.set_timezone(survey_id, zone)
    assert (raised.value.code, raised.value.status) == ("bad_request", 400)
    assert [row["timezone"] for row in fake.rows] == before


# The request for a database copy

TICKET = "0123456789abcdef0123456789abcdef"
PLACE = {"survey_id": SURVEY, "lat": 45.5225, "lon": -122.6925, "radius_m": 340}
REQUEST = {"location": "approximate", "rounded_rows": True, "places": [PLACE]}


def test_the_fake_keeps_a_copys_request_under_its_ticket(fake):
    assert fake.copies == {}
    request = copy.deepcopy(REQUEST)
    assert fake.keep_copy(TICKET, request).pictures is False  # no pictures were asked for, none taken
    assert fake.copies == {TICKET: {**REQUEST, "pictures": None, "map": None}}
    request["places"][0]["lat"] = 1.0  # what the caller holds is not what the fake keeps
    assert fake.copies[TICKET] == {**REQUEST, "pictures": None, "map": None}


@pytest.mark.parametrize("ticket, request_", [
    ("ABCDEF0123456789abcdef0123456789", REQUEST),
    (TICKET[:-1], REQUEST),
    (TICKET, {**REQUEST, "location": "rounded"}),
    (TICKET, {**REQUEST, "rounded_rows": "true"}),
    (TICKET, {"location": "exact", "rounded_rows": False, "places": [PLACE]}),
    (TICKET, {**REQUEST, "places": [{**PLACE, "radius_m": 5001}]}),
    (TICKET, {**REQUEST, "places": [{**PLACE, "radius_m": 340.5}]}),
    (TICKET, {**REQUEST, "places": [{**PLACE, "radius_m": True}]}),
    (TICKET, {"location": "none", "rounded_rows": False, "places": [PLACE]}),
])
def test_the_fake_refuses_a_request_the_flows_refuse(fake, ticket, request_):
    with pytest.raises(NodeRedError) as raised:
        fake.keep_copy(ticket, request_)
    assert (raised.value.code, raised.value.status) == ("bad_request", 400)
    assert fake.copies == {}
    assert "45.5225" not in str(raised.value) and TICKET not in str(raised.value)


NAME = "0123456789abcdef0123456789abcdef"


def test_the_fake_takes_the_pictures_and_says_so(fake):
    assert fake.keep_copy(TICKET, {**REQUEST, "pictures": NAME}).pictures is True
    assert fake.copies[TICKET]["pictures"] == NAME
    assert fake.keep_copy("f" * 32, REQUEST).pictures is False
    assert fake.copies["f" * 32]["pictures"] is None


@pytest.mark.parametrize("pictures", ["", NAME[:-1], NAME + "a", NAME.upper(), "../" + NAME[3:], 7, True, None])
def test_the_fake_refuses_pictures_that_are_not_a_name(fake, pictures):
    with pytest.raises(NodeRedError) as raised:
        fake.keep_copy(TICKET, {**REQUEST, "pictures": pictures})
    assert (raised.value.code, raised.value.status) == ("bad_request", 400)
    assert fake.copies == {}
    assert str(raised.value) == "bad_request"


def test_older_flows_in_the_fake_ignore_the_pictures_and_take_none(fake):
    fake.old_flows = True
    assert fake.keep_copy(TICKET, {**REQUEST, "pictures": NAME}).pictures is False
    assert fake.copies[TICKET]["pictures"] is None


MAP_PART = {
    "consent": {"target": "maintainer", "location": "approximate", "public_map": True, "notice_version": "2026-12"},
    "places": [{**PLACE, "mode": "area"}],
}


def test_the_fake_keeps_the_map_part_and_says_so(fake):
    taken = fake.keep_copy(TICKET, {**REQUEST, "map": MAP_PART})
    assert (taken.pictures, taken.map) == (False, True)
    assert fake.copies[TICKET]["map"] == MAP_PART
    both = fake.keep_copy("f" * 32, {**REQUEST, "pictures": NAME, "map": MAP_PART})
    assert (both.pictures, both.map) == (True, True)
    assert fake.keep_copy("e" * 32, REQUEST).map is False
    assert fake.copies["e" * 32]["map"] is None


def test_the_fake_refuses_a_map_part_the_flows_refuse(fake):
    other_location = {**MAP_PART, "consent": {**MAP_PART["consent"], "location": "exact"}}
    with pytest.raises(NodeRedError) as raised:
        fake.keep_copy(TICKET, {**REQUEST, "map": other_location})
    assert (raised.value.code, raised.value.status) == ("bad_request", 400)
    assert fake.copies == {}
    assert str(raised.value) == "bad_request"


def test_flows_before_the_map_part_ignore_it(fake):
    fake.flows_before_map = True
    taken = fake.keep_copy(TICKET, {**REQUEST, "pictures": NAME, "map": MAP_PART})
    assert (taken.pictures, taken.map) == (True, False)
    assert fake.copies[TICKET]["map"] is None
    fake.flows_before_map = False
    fake.old_flows = True
    taken = fake.keep_copy(TICKET, {**REQUEST, "pictures": NAME, "map": MAP_PART})
    assert (taken.pictures, taken.map) == (False, False)
    assert fake.copies[TICKET]["pictures"] is None and fake.copies[TICKET]["map"] is None


def test_the_fake_accepts_a_whole_number_sent_as_a_float(fake):
    """JavaScript can't tell 340.0 from 340, so the flows take it."""
    fake.keep_copy(TICKET, {**REQUEST, "places": [{**PLACE, "radius_m": 340.0}]})
    assert TICKET in fake.copies


def _body(**cameras):
    return {"complete": True, "device": {}, "cameras": cameras}


def test_the_fake_answers_the_cameras_that_changed(fake):
    assert fake.post_setup(_body(cam_a={"detect_width": 640}, cam_b={"detect_width": 640})) == []  # the first post
    assert fake.post_setup(_body(cam_a={"detect_width": 640}, cam_b={"detect_width": 640})) == []
    assert fake.post_setup(_body(cam_a={"detect_width": 1280}, cam_b={"detect_width": 640})) == ["cam_a"]
    assert fake.post_setup(_body(cam_a={"detect_width": 1280}, cam_b={"detect_width": 320}, cam_c={})) == [
        "cam_b", "cam_c",
    ]
    assert fake.setup["cameras"]["cam_c"] == {}
    assert fake.post_setup({"complete": False}) == []  # an incomplete snapshot opens nothing
