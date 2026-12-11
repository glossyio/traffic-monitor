"""The mounting rules: tilt and distance from each other, the usual mounts, which changes count, the question, and the
answer chosen in advance. Only the fixtures' coordinates-free values appear here."""

import math

import pytest
from pydantic import ValidationError
from ruamel.yaml.scalarfloat import ScalarFloat
from ruamel.yaml.scalarint import ScalarInt

from tm_control.modules.location import aim
from tm_control.modules.location import mounting as m

CAMERA = ("cameras", "picam_h265")
RADAR = ("radars", "TM_RADAR_SERIAL_PORT_00")


def mounting(key=CAMERA, **values) -> m.Mounting:
    return m.Mounting(sensor_type=key[0], sensor_name=key[1], **values)


def raw_mounting(key=CAMERA, **values) -> m.Mounting:
    """A Mounting built without validation, as a caller that skipped pydantic's checks would hand over."""
    return m.Mounting.model_construct(sensor_type=key[0], sensor_name=key[1], **values)


# --- tilt and distance from each other -------------------------------------------------------------------------


@pytest.mark.parametrize("height, tilt, distance", [(2.13, 15, 7.95), (3.66, 15, 13.66), (4.88, 15, 18.21)])
def test_distance_from_tilt(height, tilt, distance):
    given = m.checked(mounting(height_m=height, pitch_deg=tilt, measured="pitch"))
    assert (given.pitch_deg, given.view_distance_m) == (float(tilt), distance)


def test_tilt_from_distance():
    given = m.checked(mounting(height_m=3.66, view_distance_m=13.72, measured="distance"))
    assert (given.pitch_deg, given.view_distance_m) == (14.9, 13.72)


def test_the_edges_of_the_two_conversions():
    assert m.checked(mounting(height_m=2.13, pitch_deg=90, measured="pitch")).view_distance_m == 0.0
    assert m.checked(mounting(height_m=2.13, pitch_deg=0, measured="pitch")).view_distance_m is None
    assert m.checked(mounting(height_m=2.13, view_distance_m=0, measured="distance")).pitch_deg == 90.0
    # a result over 1,000 m is none
    assert m.checked(mounting(height_m=2.13, pitch_deg=0.1, measured="pitch")).view_distance_m is None


def test_without_a_height_only_the_measured_one_is_kept():
    tilt = m.checked(mounting(pitch_deg=15, view_distance_m=7.95, measured="pitch"))
    assert (tilt.pitch_deg, tilt.view_distance_m, tilt.height_m) == (15.0, None, None)
    distance = m.checked(mounting(pitch_deg=15, view_distance_m=7.95, measured="distance"))
    assert (distance.pitch_deg, distance.view_distance_m) == (None, 7.95)


def test_an_empty_measured_value_empties_both():
    for measured in ("pitch", "distance"):
        given = m.checked(mounting(height_m=2.13, pitch_deg=15 if measured == "distance" else None,
                                   view_distance_m=7.95 if measured == "pitch" else None, measured=measured))
        assert (given.measured, given.pitch_deg, given.view_distance_m) == (None, None, None)
        assert given.height_m == 2.13


def test_checked_rounds():
    given = m.checked(mounting(height_m=2.134, pitch_deg=14.96, measured="pitch"))
    assert (given.height_m, given.pitch_deg) == (2.13, 15.0)
    level = m.checked(mounting(height_m=2.13, pitch_deg=-0.04, measured="pitch")).pitch_deg
    assert level == 0.0 and math.copysign(1.0, level) == 1.0  # 0, never -0.0 in config.yml


def test_the_limit_is_checked_on_the_rounded_value():
    """90.04 is kept as 90.0; 0.004 rounds to 0 and a height of 0 is refused (ruling R7)."""
    assert m.checked(mounting(pitch_deg=90.04, measured="pitch")).pitch_deg == 90.0
    assert m.checked(mounting(pitch_deg=-0.04, measured="pitch")).pitch_deg == 0.0
    assert m.checked(mounting(height_m=100.004)).height_m == 100.0
    with pytest.raises(m.MountingError) as raised:
        m.checked(mounting(height_m=0.004))
    assert raised.value.field == "height_m"


def test_the_mount_is_checked_against_the_mounts_given():
    assert m.checked(mounting(mount="pole")).mount == "pole"
    other = (m.Mount(key="roof", title="Roof", height_m=9.0, pitch_deg=30.0),)
    assert m.checked(mounting(mount="roof"), other).mount == "roof"
    with pytest.raises(m.MountingError):
        m.checked(mounting(mount="pole"), other)


def test_the_mount_the_file_holds_passes_as_it_is():
    """A key typed into config.yml by hand that isn't one of the usual mounts can be sent back, and only that one."""
    assert m.checked(mounting(mount="roof_rack"), keep="roof_rack").mount == "roof_rack"
    assert m.checked(mounting(mount="pole"), keep="roof_rack").mount == "pole"
    assert m.checked(mounting(), keep="roof_rack").mount is None
    for keep in (None, "roof_rack"):
        with pytest.raises(m.MountingError) as raised:
            m.checked(mounting(mount="van_roof"), keep=keep)
        assert raised.value.field == "mount"


def test_the_usual_mounts():
    assert [(x.key, x.title, x.height_m, x.pitch_deg, x.road_angle_deg, x.intersection) for x in m.MOUNTS] == [
        ("tripod", "Tripod beside the road", 2.13, 15.0, 45.0, False),
        ("pole", "Pole or sign post", 3.66, 15.0, 30.0, False),
        ("window", "Upstairs window over an intersection", 4.88, 15.0, None, True),
    ]


# --- the strict reader for the API -----------------------------------------------------------------------------

AIR = ("airquality_monitors", "aq_1")
REFUSED = [
    ("heading_deg", 360), ("heading_deg", -1), ("heading_deg", 40.5), ("heading_deg", True),
    ("pitch_deg", 90.06), ("pitch_deg", -0.06), ("pitch_deg", True), ("pitch_deg", "15"),
    ("pitch_deg", float("nan")), ("pitch_deg", math.inf),
    ("height_m", 0), ("height_m", 0.004), ("height_m", 100.006), ("height_m", False), ("height_m", "2.13"),
    ("height_m", -2.0),
    ("view_distance_m", -0.006), ("view_distance_m", 1000.006), ("view_distance_m", True),
    ("view_distance_m", "7.95"), ("view_distance_m", 1e30),
    ("mount", "bench"), ("mount", ""), ("mount", "Pole"), ("mount", 5),
    ("measured", "height"), ("measured", ""),
]
# the eight of the radar's aim, one step past each limit and what isn't the right kind; each is on a radar
AIM_REFUSED = [
    ("road_angle_deg", 89.06), ("road_angle_deg", -0.06), ("road_angle_deg", 90), ("road_angle_deg", True),
    ("road_angle_deg", "20"), ("road_angle_deg", float("nan")),
    ("lane_distance_m", 100.006), ("lane_distance_m", -0.006), ("lane_distance_m", True), ("lane_distance_m", "2.7"),
    ("lane_width_m", 0), ("lane_width_m", 0.004), ("lane_width_m", 10.006), ("lane_width_m", -1), ("lane_width_m", False),
    ("lanes_inbound", 4), ("lanes_inbound", -1), ("lanes_inbound", 1.5), ("lanes_inbound", "2"),
    ("lanes_inbound", True),
    ("lanes_outbound", 4), ("lanes_outbound", -1), ("lanes_outbound", 1.5), ("lanes_outbound", "2"),
    ("lanes_outbound", False),
    ("turn_lane", "yes"), ("turn_lane", 1), ("intersection", "yes please"), ("intersection", 1),
    ("inbound_side", "left"), ("inbound_side", ""), ("inbound_side", "Near"), ("inbound_side", 5),
    ("cosine_inbound_deg", 90), ("cosine_inbound_deg", -0.06), ("cosine_inbound_deg", 89.96),
    ("cosine_outbound_deg", 90), ("cosine_outbound_deg", "20"), ("cosine_outbound_deg", True),
]


@pytest.mark.parametrize("field, value", REFUSED)
def test_checked_refuses(field, value):
    values = {"height_m": 3.66, "pitch_deg": 15.0, "measured": "pitch", **{field: value}}
    if field == "view_distance_m":
        values["measured"] = "distance"
    with pytest.raises(m.MountingError) as raised:
        m.checked(raw_mounting(**values))
    assert raised.value.field == field
    if str(value) not in ("", "0"):  # the sentences hold a 0 and the empty text, whatever the value
        assert repr(value) not in str(raised.value) and str(value) not in str(raised.value)


@pytest.mark.parametrize("field, value", AIM_REFUSED)
def test_checked_refuses_what_is_outside_the_aim_limits(field, value):
    with pytest.raises(m.MountingError) as raised:
        m.checked(raw_mounting(RADAR, cosine_typed=True, **{field: value}))
    assert raised.value.field == field
    if str(value) not in ("", "0"):  # the sentences hold a 0 and the empty text, whatever the value
        assert repr(value) not in str(raised.value) and str(value) not in str(raised.value)


@pytest.mark.parametrize("field, value", [
    ("road_angle_deg", 20.0), ("lane_distance_m", 2.7), ("lane_width_m", 3.4), ("lanes_inbound", 1),
    ("lanes_outbound", 1), ("turn_lane", True), ("inbound_side", "near"), ("cosine_typed", True), ("cosine_inbound_deg", 18.9),
    ("cosine_outbound_deg", 18.6),
])
@pytest.mark.parametrize("key", [CAMERA, AIR])
def test_the_radars_fields_are_refused_on_another_kind_of_sensor(key, field, value):
    with pytest.raises(m.MountingError) as raised:
        m.checked(mounting(key, **{field: value}))
    assert raised.value.field == field


def test_an_air_quality_monitor_has_no_intersection_and_a_camera_has_its_own():
    with pytest.raises(m.MountingError) as raised:
        m.checked(mounting(AIR, heading_deg=40, intersection=True))
    assert raised.value.field == "intersection"
    assert m.checked(mounting(CAMERA, intersection=True)).intersection is True
    assert m.checked(mounting(RADAR, intersection=True)).intersection is True


@pytest.mark.parametrize("field, value", [
    ("road_angle_deg", 0), ("road_angle_deg", 89), ("lane_distance_m", 0),
    ("lane_distance_m", 100), ("lane_width_m", 0.01), ("lane_width_m", 10), ("lanes_inbound", 0), ("lanes_inbound", 3),
    ("lanes_outbound", 0), ("lanes_outbound", 3), ("inbound_side", "far"), ("cosine_inbound_deg", 0),
    ("cosine_outbound_deg", 89),
])
def test_the_aim_limits_are_inclusive(field, value):
    assert getattr(m.checked(mounting(RADAR, cosine_typed=True, **{field: value})), field) == value


def test_the_aim_is_rounded_and_the_limit_is_checked_on_the_rounded_value():
    given = m.checked(mounting(RADAR, cosine_typed=True, road_angle_deg=20.04, lane_distance_m=2.704,
                               lane_width_m=3.396, cosine_inbound_deg=18.94, cosine_outbound_deg=18.56))
    assert (given.road_angle_deg, given.lane_distance_m, given.lane_width_m) == (20.0, 2.7, 3.4)
    assert (given.cosine_inbound_deg, given.cosine_outbound_deg) == (18.9, 18.6)
    assert m.checked(mounting(RADAR, road_angle_deg=89.04)).road_angle_deg == 89.0
    level = m.checked(mounting(RADAR, road_angle_deg=-0.04)).road_angle_deg
    assert level == 0.0 and math.copysign(1.0, level) == 1.0
    with pytest.raises(m.MountingError):
        m.checked(mounting(RADAR, lane_width_m=0.004))  # rounds to 0, which a width refuses


def test_a_radar_keeps_its_street_and_the_camera_nothing_of_it():
    street = dict(lane_distance_m=2.7, lane_width_m=3.4, lanes_inbound=1, lanes_outbound=2, turn_lane=True,
                  inbound_side="near", road_angle_deg=20.0, intersection=True)
    given = m.checked(mounting(RADAR, **street))
    assert {key: getattr(given, key) for key in street} == street
    assert (given.cosine_typed, given.cosine_inbound_deg, given.cosine_outbound_deg) == (False, None, None)
    camera = m.checked(mounting(CAMERA, intersection=True))
    assert camera.intersection is True
    assert all(getattr(camera, key) is None for key in street if key != "intersection")


def test_a_false_tick_is_stored_as_nothing():
    for key in (RADAR, CAMERA):
        given = m.checked(mounting(key, intersection=False))
        assert given.intersection is None
    given = m.checked(mounting(RADAR, turn_lane=False, intersection=False))
    assert (given.turn_lane, given.intersection) == (None, None)
    assert m.checked(mounting(RADAR, turn_lane=True, intersection=True)).turn_lane is True
    assert m.checked(mounting(RADAR)).turn_lane is None and m.checked(mounting(RADAR)).intersection is None


def test_typed_angles_are_dropped_unless_typed():
    kept = m.checked(mounting(RADAR, cosine_typed=True, cosine_inbound_deg=18.9, cosine_outbound_deg=18.6))
    assert (kept.cosine_typed, kept.cosine_inbound_deg, kept.cosine_outbound_deg) == (True, 18.9, 18.6)
    half = m.checked(mounting(RADAR, cosine_typed=True, cosine_inbound_deg=18.9))
    assert (half.cosine_inbound_deg, half.cosine_outbound_deg) == (18.9, None)
    dropped = m.checked(mounting(RADAR, cosine_inbound_deg=18.9, cosine_outbound_deg=18.6))
    assert (dropped.cosine_typed, dropped.cosine_inbound_deg, dropped.cosine_outbound_deg) == (False, None, None)


@pytest.mark.parametrize("field, value", [("pitch_deg", 12.5), ("view_distance_m", 9.0)])
def test_a_tilt_or_distance_needs_measured(field, value):
    with pytest.raises(m.MountingError) as raised:
        m.checked(mounting(height_m=3.66, **{field: value}))
    assert raised.value.field == field
    assert str(value) not in str(raised.value)


@pytest.mark.parametrize("field, value", [("pitch_deg", 15.0), ("height_m", 3.0), ("view_distance_m", 8.0),
                                          ("mount", "pole"), ("measured", "pitch")])
def test_an_air_quality_monitor_has_a_heading_only(field, value):
    with pytest.raises(m.MountingError) as raised:
        m.checked(mounting(AIR, heading_deg=40, **{field: value}))
    assert raised.value.field == field
    assert m.checked(mounting(AIR, heading_deg=40)).heading_deg == 40


@pytest.mark.parametrize("sent", [5000, -1, True, "x", float("nan"), [1]])
def test_the_unmeasured_one_is_ignored_whatever_was_sent(sent):
    """Ruling R10: no type check, no limit check, nothing raised for the one that is worked out."""
    tilt = m.checked(raw_mounting(height_m=2.13, pitch_deg=15.0, view_distance_m=sent, measured="pitch"))
    assert (tilt.pitch_deg, tilt.view_distance_m) == (15.0, 7.95)
    distance = m.checked(raw_mounting(height_m=3.66, pitch_deg=sent, view_distance_m=13.72, measured="distance"))
    assert (distance.pitch_deg, distance.view_distance_m) == (14.9, 13.72)
    # with no height there is nothing to work out, and the junk is still ignored
    assert m.checked(raw_mounting(pitch_deg=15.0, view_distance_m=sent, measured="pitch")).view_distance_m is None


def test_the_measured_one_keeps_every_check():
    with pytest.raises(m.MountingError) as raised:
        m.checked(raw_mounting(height_m=2.13, pitch_deg=91.0, view_distance_m=5.0, measured="pitch"))
    assert raised.value.field == "pitch_deg"
    with pytest.raises(m.MountingError) as raised:
        m.checked(raw_mounting(height_m=2.13, pitch_deg=15.0, view_distance_m=1000.06, measured="distance"))
    assert raised.value.field == "view_distance_m"


def test_a_heading_alone_is_kept():
    given = m.checked(mounting(heading_deg=359))
    assert (given.heading_deg, given.pitch_deg, given.height_m, given.view_distance_m, given.mount) == (
        359, None, None, None, None)


def test_the_model_refuses_what_pydantic_would_coerce():
    for field, value in (("heading_deg", "40"), ("pitch_deg", "15"), ("height_m", True), ("pitch_deg", True)):
        with pytest.raises(ValidationError):
            mounting(**{field: value})


# --- read, the lenient reader of config.yml's block --------------------------------------------------------------

GIVEN_MOUNTING = {"pitch_deg": 14.94, "height_m": 2.134, "view_distance_m": 7.951, "mount": "tripod"}
KEPT_MOUNTING = {"pitch_deg": 14.9, "height_m": 2.13, "view_distance_m": 7.95, "mount": "tripod"}
BAD_MOUNTING = [("pitch_deg", 91), ("pitch_deg", -1), ("pitch_deg", "15"), ("pitch_deg", True), ("height_m", 0),
                ("height_m", 101), ("height_m", "2"), ("view_distance_m", -1), ("view_distance_m", 1001),
                ("mount", "Tripod!"), ("mount", "m" * 33), ("mount", 5)]
NONE = dict.fromkeys(("pitch_deg", "height_m", "view_distance_m", "mount"))


def read_values(raw) -> dict:
    read = m.read(*CAMERA, raw)
    assert (read.sensor_type, read.sensor_name, read.measured) == (*CAMERA, None)
    return {key: getattr(read, key) for key in ("pitch_deg", "height_m", "view_distance_m", "mount")}


@pytest.mark.parametrize("given, expected", [
    ({}, NONE),
    (dict.fromkeys(NONE), NONE),
    (dict.fromkeys(NONE, ""), NONE),
    (GIVEN_MOUNTING, KEPT_MOUNTING),
    *[({**GIVEN_MOUNTING, key: bad}, {**KEPT_MOUNTING, key: None}) for key, bad in BAD_MOUNTING],
])
def test_read_drops_what_the_flows_drop(given, expected):
    assert read_values({"heading_deg": 40, **given}) == expected


@pytest.mark.parametrize("key, value", [("pitch_deg", 0), ("pitch_deg", 90), ("height_m", 0.01), ("height_m", 100),
                                        ("view_distance_m", 0), ("view_distance_m", 1000)])
def test_read_limits_are_inclusive(key, value):
    assert read_values({key: value})[key] == value


def test_read_takes_the_heading_as_the_flows_do():
    assert m.read(*CAMERA, {"heading_deg": 40}).heading_deg == 40
    assert m.read(*CAMERA, {"heading_deg": 40.0}).heading_deg == 40
    assert m.read(*CAMERA, {"heading_deg": ""}).heading_deg is None
    assert m.read(*CAMERA, {"heading_deg": None, "bearing": " NE "}).heading_deg == 45
    assert m.read(*CAMERA, {"heading_deg": 360}).heading_deg is None
    assert m.read(*CAMERA, {"heading_deg": True}).heading_deg is None


def test_read_takes_the_round_trip_loaders_numbers():
    given = {"heading_deg": ScalarInt(40), "pitch_deg": ScalarFloat(14.94), "height_m": ScalarInt(3)}
    read = m.read(*CAMERA, given)
    assert (read.heading_deg, read.pitch_deg, read.height_m) == (40, 14.9, 3.0)


AIM_FIELDS_GIVEN = {"road_angle_deg": 20.04, "lane_distance_m": 2.7, "lane_width_m": 3.4, "lanes_inbound": 1,
                    "lanes_outbound": 2, "turn_lane": True, "inbound_side": "near", "intersection": True}
AIM_FIELDS_KEPT = {**AIM_FIELDS_GIVEN, "road_angle_deg": 20.0}
AIM_BAD = [("road_angle_deg", 90), ("road_angle_deg", -1), ("road_angle_deg", "20"), ("lane_distance_m", -1),
           ("lane_distance_m", 101), ("lane_width_m", 0), ("lane_width_m", 10.01), ("lanes_inbound", 4),
           ("lanes_inbound", 1.5), ("lanes_inbound", "2"), ("lanes_outbound", True), ("turn_lane", "yes"),
           ("inbound_side", "left"), ("intersection", "yes please"), ("intersection", 1)]


def aim_values(sensor_type, raw) -> dict:
    read = m.read(sensor_type, "x", raw)
    return {key: getattr(read, key) for key in m.AIM_FIELDS}


@pytest.mark.parametrize("given, expected", [
    ({}, dict.fromkeys(m.AIM_FIELDS)),
    (dict.fromkeys(m.AIM_FIELDS), dict.fromkeys(m.AIM_FIELDS)),
    (dict.fromkeys(m.AIM_FIELDS, ""), dict.fromkeys(m.AIM_FIELDS)),
    (AIM_FIELDS_GIVEN, AIM_FIELDS_KEPT),
    *[({**AIM_FIELDS_GIVEN, key: bad}, {**AIM_FIELDS_KEPT, key: None}) for key, bad in AIM_BAD],
])
def test_read_drops_what_the_flows_drop_in_the_aim(given, expected):
    assert aim_values("radars", given) == expected


@pytest.mark.parametrize("key, value", [("road_angle_deg", 0), ("road_angle_deg", 89), ("lane_distance_m", 0),
                                        ("lane_distance_m", 100), ("lane_width_m", 0.01), ("lane_width_m", 10),
                                        ("lanes_inbound", 0), ("lanes_inbound", 3), ("lanes_outbound", 3),
                                        ("inbound_side", "far")])
def test_read_aim_limits_are_inclusive(key, value):
    assert aim_values("radars", {key: value})[key] == value


def test_read_takes_a_whole_number_of_lanes_as_the_flows_do():
    """JavaScript's 2.0 is 2; a count the round-trip loader gives is taken too; a bool is no count."""
    assert aim_values("radars", {"lanes_inbound": 2.0})["lanes_inbound"] == 2
    assert aim_values("radars", {"lanes_outbound": ScalarInt(3)})["lanes_outbound"] == 3
    assert aim_values("radars", {"lanes_outbound": ScalarFloat(1.0)})["lanes_outbound"] == 1
    for bad in (True, 2.5, float("nan"), math.inf, 1e30, "1", [1]):
        assert aim_values("radars", {"lanes_inbound": bad})["lanes_inbound"] is None


def test_read_takes_false_and_blank_ticks_as_empty():
    for value in (False, None, "", 0):
        read = aim_values("radars", {"turn_lane": value, "intersection": value})
        assert (read["turn_lane"], read["intersection"]) == (None, None)


def test_a_radar_reads_ticked_when_it_or_a_camera_naming_it_is():
    other_camera, other_radar = ("cameras", "side"), ("radars", "TM_RADAR_SERIAL_PORT_01")
    pairs = {CAMERA: RADAR, other_camera: RADAR}
    for ticks, expected in (
        ((None, None, None), None),  # nobody ticked
        ((True, None, None), True),  # the radar's own
        ((None, True, None), True),  # a camera's, as the setup guide has it
        ((None, None, True), True),  # the other camera's
    ):
        found = [
            mounting(RADAR, intersection=ticks[0]),
            mounting(CAMERA, intersection=ticks[1]),
            mounting(other_camera, intersection=ticks[2]),
            mounting(other_radar),
        ]
        read = m.with_cameras_ticks(found, pairs)
        assert read[0].intersection is expected
        assert [each.intersection for each in read[1:3]] == list(ticks[1:])  # cameras read their own blocks
        assert read[3].intersection is None  # a radar no camera names reads its own
    # a camera's tick reaches only the radar it names
    alone = m.with_cameras_ticks([mounting(CAMERA, intersection=True), mounting(other_radar)], {CAMERA: RADAR})
    assert alone[1].intersection is None


def test_read_keeps_a_radars_keys_on_a_radar_only():
    camera = aim_values("cameras", AIM_FIELDS_GIVEN)
    assert camera == {**dict.fromkeys(m.AIM_FIELDS), "intersection": True}
    air = aim_values("airquality_monitors", AIM_FIELDS_GIVEN)
    assert air == dict.fromkeys(m.AIM_FIELDS)


@pytest.mark.parametrize("raw", [None, [], "text", 5])
def test_read_takes_a_block_that_isnt_a_mapping_as_no_block(raw):
    for sensor_type in ("radars", "cameras", "airquality_monitors"):
        assert aim_values(sensor_type, raw) == dict.fromkeys(m.AIM_FIELDS)


def test_read_leaves_the_typed_angles_to_read_cosine():
    read = m.read("radars", "x", {**AIM_FIELDS_GIVEN, "cosine_inbound_deg": 18.9})
    assert (read.cosine_typed, read.cosine_inbound_deg, read.cosine_outbound_deg) == (None, None, None)


def test_read_never_raises():
    for raw in (None, [], "x", 5, {"pitch_deg": float("nan"), "height_m": math.inf, "view_distance_m": 1e300},
                {"height_m": float("-inf"), "mount": ["pole"]}, {"mount": "pole\n"}):
        read = m.read(*CAMERA, raw)
        assert (read.pitch_deg, read.height_m, read.view_distance_m, read.mount) == (None,) * 4


def test_read_does_not_trim_or_lower_case_the_mount():
    """Ruling R8: the key is taken as written, and a trailing newline is no key."""
    for mount in ("Tripod", " tripod", "tripod\n"):
        assert m.read(*CAMERA, {"mount": mount}).mount is None
    assert m.read(*CAMERA, {"mount": "roof_2"}).mount == "roof_2"


def test_read_rounds_on_the_exact_value():
    """90.05, 100.005 and 1000.005 are held a hair below the half, so they round back inside their limits; 0.005 is a
    hair above, so a height of it is 0.01; 90.06 and 100.006 round outside."""
    assert read_values({"pitch_deg": 90.05})["pitch_deg"] == 90.0
    assert read_values({"pitch_deg": 90.06})["pitch_deg"] is None
    assert read_values({"height_m": 100.005})["height_m"] == 100.0
    assert read_values({"height_m": 100.006})["height_m"] is None
    assert read_values({"view_distance_m": 1000.005})["view_distance_m"] == 1000.0
    assert read_values({"view_distance_m": 1000.006})["view_distance_m"] is None
    assert read_values({"height_m": 0.005})["height_m"] == 0.01
    assert read_values({"height_m": 0.004})["height_m"] is None
    assert read_values({"pitch_deg": -0.04})["pitch_deg"] == 0.0


# --- a turn ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("old, new, expected", [(350, 10, 20), (10, 350, 20), (45, 90, 45), (45, 40, 5), (0, 180, 180),
                                                (0, 0, 0), (90, 270, 180), (None, 40, None), (40, None, None),
                                                (None, None, None)])
def test_a_turn_is_the_smaller_angle(old, new, expected):
    assert m.turn(mounting(heading_deg=old), mounting(heading_deg=new)) == expected


# --- which changes count, the question, and the answer chosen in advance ---------------------------------------


def review(old, new, recorded=None, moved=None):
    return m.review([old] if isinstance(old, m.Mounting) else old, [new] if isinstance(new, m.Mounting) else new,
                    recorded or {}, moved)


def changes(result):
    return [(c.sensor_name, c.field, c.counts) for c in result.changes]


def test_filling_an_empty_value_does_not_count():
    result = review(mounting(), mounting(heading_deg=40, height_m=2.13, pitch_deg=15.0, measured="pitch",
                                         view_distance_m=7.95, mount="tripod"))
    assert [(c.field, c.counts) for c in result.changes] == [
        ("heading_deg", False), ("pitch_deg", False), ("height_m", False), ("mount", False)]
    assert result.ask is False and result.suggested is None


def test_the_mount_never_counts():
    result = review(mounting(mount="pole"), mounting(mount="tripod"))
    assert changes(result) == [(CAMERA[1], "mount", False)]
    assert result.ask is False
    assert changes(review(mounting(mount="pole"), mounting())) == [(CAMERA[1], "mount", False)]


def test_clearing_a_value_counts():
    old = mounting(heading_deg=40, height_m=2.13, pitch_deg=15.0, measured="pitch", view_distance_m=7.95)
    result = review(old, mounting())
    assert [(c.field, c.counts) for c in result.changes] == [
        ("heading_deg", True), ("pitch_deg", True), ("height_m", True)]
    assert result.ask is True


def test_nothing_recorded_does_not_ask():
    old, new = mounting(heading_deg=40), mounting(heading_deg=90)
    result = review(old, new, {CAMERA: False})
    assert changes(result) == [(CAMERA[1], "heading_deg", True)]
    assert result.ask is False and result.suggested is None


@pytest.mark.parametrize("recorded", [True, None])
def test_an_unknown_recorded_asks(recorded):
    old, new = mounting(heading_deg=40), mounting(heading_deg=90)
    assert review(old, new, {CAMERA: recorded}).ask is True
    assert review(old, new, {}).ask is True


def test_the_question_is_asked_per_sensor():
    """A counting change where nothing was recorded asks nothing, even beside a sensor whose row has traffic."""
    old = [mounting(heading_deg=40), mounting(RADAR, heading_deg=40)]
    new = [mounting(heading_deg=90), mounting(RADAR, heading_deg=40)]
    result = review(old, new, {CAMERA: False, RADAR: True})
    assert changes(result) == [(CAMERA[1], "heading_deg", True)]
    assert result.ask is False and result.suggested is None


def test_a_save_that_changes_nothing_that_counts_does_not_ask():
    result = review(mounting(heading_deg=40), mounting(heading_deg=40, height_m=2.13))
    assert result.ask is False


@pytest.mark.parametrize("old, new, suggested", [
    (dict(heading_deg=40), dict(heading_deg=59), "measured"),
    (dict(heading_deg=40), dict(heading_deg=60), "moved"),
    (dict(heading_deg=350), dict(heading_deg=9), "measured"),
    (dict(heading_deg=350), dict(heading_deg=10), "moved"),
    (dict(height_m=2.13), dict(height_m=2.42), "measured"),
    (dict(height_m=2.13), dict(height_m=2.43), "moved"),
    (dict(height_m=2.2), dict(height_m=2.5), "moved"),
    (dict(height_m=2.5), dict(height_m=2.2), "moved"),
    (dict(pitch_deg=15.0, measured="pitch"), dict(pitch_deg=19.9, measured="pitch"), "measured"),
    (dict(pitch_deg=15.0, measured="pitch"), dict(pitch_deg=20.0, measured="pitch"), "moved"),
    (dict(pitch_deg=20.0, measured="pitch"), dict(pitch_deg=15.0, measured="pitch"), "moved"),
    # a measured distance: the tilt worked out from it is what is sized
    (dict(height_m=2.13, view_distance_m=7.95, measured="distance"),
     dict(height_m=2.13, view_distance_m=7.0, measured="distance"), "measured"),
    (dict(height_m=2.13, view_distance_m=7.95, measured="distance"),
     dict(height_m=2.13, view_distance_m=5.0, measured="distance"), "moved"),
    # the angle into the road, sized like the height
    (dict(road_angle_deg=20.0), dict(road_angle_deg=29.9), "measured"),
    (dict(road_angle_deg=20.0), dict(road_angle_deg=30.0), "moved"),
    (dict(road_angle_deg=30.0), dict(road_angle_deg=20.0), "moved"),
    # a distance changed with no tilt on either side
    (dict(view_distance_m=7.95, measured="distance"), dict(view_distance_m=30.0, measured="distance"), "measured"),
], ids=lambda value: str(value)[:30])
def test_the_answer_chosen(old, new, suggested):
    key = RADAR if "road_angle_deg" in old else CAMERA

    def worked(values):
        return m.checked(mounting(key, **values)) if "measured" in values else mounting(key, **values)
    result = review(worked(old), worked(new))
    assert result.ask is True
    assert result.suggested == suggested


def distance_measured(height, distance):
    return m.checked(mounting(height_m=height, view_distance_m=distance, measured="distance"))


def test_a_worked_out_tilt_is_sized_whatever_changed_it():
    """Ruling R12: with a measured distance a height change under 0.3 m that moves the tilt 5 degrees or more is
    "moved"; one that moves it less is "measured"."""
    small = review(distance_measured(2.0, 2.0), distance_measured(2.25, 2.0))
    assert distance_measured(2.0, 2.0).pitch_deg == 45.0 and distance_measured(2.25, 2.0).pitch_deg == 48.4
    assert small.ask is True and small.suggested == "measured"
    large = review(distance_measured(1.0, 1.0), distance_measured(1.25, 1.0))
    assert distance_measured(1.25, 1.0).pitch_deg == 51.3
    assert [(c.field, c.counts) for c in large.changes] == [("height_m", True)]
    assert large.suggested == "moved"


def test_switching_the_measured_one_and_changing_its_number_counts():
    old = m.checked(mounting(height_m=2.13, pitch_deg=62.0, measured="pitch"))  # distance 1.13
    new = m.checked(mounting(height_m=2.13, view_distance_m=2.0, measured="distance"))  # tilt 46.8
    result = review(old, new)
    assert [(c.field, c.counts) for c in result.changes] == [("view_distance_m", True)]
    assert result.ask is True and result.suggested == "moved"
    near = m.checked(mounting(height_m=2.13, view_distance_m=1.2, measured="distance"))  # tilt 60.6
    assert review(old, near).suggested == "measured"


def test_a_small_and_a_large_change_together_suggest_moved():
    result = review(mounting(heading_deg=40, height_m=2.13), mounting(heading_deg=41, height_m=3.0))
    assert result.suggested == "moved"


def test_moved_starts_deployments_only_where_a_change_counts():
    old = [mounting(heading_deg=40), mounting(RADAR, heading_deg=0)]
    new = [mounting(heading_deg=80), mounting(RADAR, heading_deg=0, height_m=3.0)]
    result = review(old, new, moved=True)
    assert result.new_deployments == [m.SensorKey(sensor_type="cameras", sensor_name="picam_h265")]
    assert changes(result) == [("picam_h265", "heading_deg", True), ("TM_RADAR_SERIAL_PORT_00", "height_m", False)]


@pytest.mark.parametrize("moved", [False, None])
def test_measured_starts_none(moved):
    result = review(mounting(heading_deg=40), mounting(heading_deg=80), moved=moved)
    assert result.new_deployments == []


def test_no_change_is_an_empty_review():
    same = mounting(heading_deg=40, height_m=2.13, pitch_deg=15.0, measured="pitch", view_distance_m=7.95, mount="pole")
    result = review(same, same.model_copy(), moved=True)
    assert (result.changes, result.ask, result.suggested, result.new_deployments) == ([], False, None, [])


def test_a_sensor_in_only_one_side_is_skipped():
    result = review([mounting(heading_deg=40)], [mounting(RADAR, heading_deg=90)], moved=True)
    assert (result.changes, result.ask, result.new_deployments) == ([], False, [])


def test_tilt_and_distance_are_listed_once():
    old = m.checked(mounting(height_m=2.13, pitch_deg=15.0, measured="pitch"))
    new = m.checked(mounting(height_m=2.13, pitch_deg=25.0, measured="pitch"))
    assert [c.field for c in review(old, new).changes] == ["pitch_deg"]
    old = m.checked(mounting(height_m=2.13, view_distance_m=7.95, measured="distance"))
    new = m.checked(mounting(height_m=2.13, view_distance_m=9.0, measured="distance"))
    assert [c.field for c in review(old, new).changes] == ["view_distance_m"]


def test_a_cleared_measured_names_the_olds():
    old = m.checked(mounting(height_m=2.13, view_distance_m=7.95, measured="distance"))
    result = review(old, mounting(height_m=2.13))
    assert [(c.field, c.counts) for c in result.changes] == [("view_distance_m", True)]
    # neither names one: the tilt
    result = review(mounting(pitch_deg=15.0), mounting(pitch_deg=20.0, view_distance_m=9.0))
    assert [c.field for c in result.changes] == ["pitch_deg"]


def test_choosing_the_other_as_measured_is_not_a_change():
    old = m.checked(mounting(height_m=2.13, pitch_deg=62.0, measured="pitch"))
    assert old.view_distance_m == 1.13
    new = m.checked(mounting(height_m=2.13, view_distance_m=1.13, measured="distance"))
    assert new.pitch_deg == 62.1
    result = review(old, new, {CAMERA: True})
    assert result.changes == [] and result.ask is False and result.suggested is None


# --- the angle into the road counts like the height; the street's facts, the tick, and the typed angles never ----


def test_the_road_angle_counts_like_the_height():
    changed = review(mounting(RADAR, road_angle_deg=20.0), mounting(RADAR, road_angle_deg=45.0))
    assert [(c.field, c.counts) for c in changed.changes] == [("road_angle_deg", True)]
    assert changed.ask is True and changed.suggested == "moved"
    cleared = review(mounting(RADAR, road_angle_deg=20.0), mounting(RADAR))
    assert [(c.field, c.counts) for c in cleared.changes] == [("road_angle_deg", True)]
    assert cleared.ask is True and cleared.suggested == "measured"  # clearing has no size
    filled = review(mounting(RADAR), mounting(RADAR, road_angle_deg=45.0))
    assert [(c.field, c.counts) for c in filled.changes] == [("road_angle_deg", False)]
    assert filled.ask is False and filled.suggested is None
    unchanged = review(mounting(RADAR, road_angle_deg=20.0), mounting(RADAR, road_angle_deg=20.0))
    assert unchanged.changes == [] and unchanged.ask is False


def test_a_changed_road_angle_starts_a_deployment_when_moved():
    result = review(mounting(RADAR, road_angle_deg=20.0), mounting(RADAR, road_angle_deg=45.0), moved=True)
    assert result.new_deployments == [m.SensorKey(sensor_type=RADAR[0], sensor_name=RADAR[1])]
    assert review(mounting(RADAR, road_angle_deg=20.0), mounting(RADAR, road_angle_deg=45.0), {RADAR: False}).ask is False


def test_the_streets_facts_and_the_tick_are_never_listed():
    old = mounting(RADAR, road_angle_deg=20.0, lane_distance_m=2.7, lane_width_m=3.4, lanes_inbound=1, lanes_outbound=2,
                   turn_lane=True, inbound_side="near", intersection=True, cosine_typed=True, cosine_inbound_deg=18.9,
                   cosine_outbound_deg=18.6)
    new = mounting(RADAR, road_angle_deg=20.0, lane_distance_m=9.0, lane_width_m=3.0, lanes_inbound=3, lanes_outbound=0,
                   turn_lane=None, inbound_side="far", intersection=None, cosine_typed=False)
    result = review(old, new, moved=True)
    assert (result.changes, result.ask, result.suggested, result.new_deployments) == ([], False, None, [])
    # nor a camera's own tick
    result = review(mounting(CAMERA, intersection=True), mounting(CAMERA))
    assert result.changes == [] and result.ask is False


# --- the cosine angles -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("given, expected", [
    ({}, (0, 0)),
    ({"cosine_inbound_deg": None, "cosine_outbound_deg": ""}, (0, 0)),
    ({"cosine_inbound_deg": 18.94, "cosine_outbound_deg": 18.56}, (18.9, 18.6)),
    ({"cosine_inbound_deg": 0, "cosine_outbound_deg": 89}, (0, 89)),
    ({"cosine_inbound_deg": ScalarFloat(18.94), "cosine_outbound_deg": ScalarInt(20)}, (18.9, 20)),
    *[({"cosine_inbound_deg": bad, "cosine_outbound_deg": 18.6}, (0, 18.6))
      for bad in ("20", True, -1, 90, 89.96, [20], float("nan"), math.inf, 1e300)],
    *[({"cosine_inbound_deg": 18.9, "cosine_outbound_deg": bad}, (18.9, 0))
      for bad in ("20", True, -1, 90, 89.96, [20], float("nan"), math.inf, 1e300)],
])
def test_read_cosine(given, expected):
    assert m.read_cosine(given) == expected


@pytest.mark.parametrize("radar", [None, [], "text", 5])
def test_read_cosine_takes_what_isnt_a_mapping_as_zero(radar):
    assert m.read_cosine(radar) == (0, 0)


STREET = dict(lane_distance_m=2.7, lane_width_m=3.4, lanes_inbound=1, lanes_outbound=2, inbound_side="near")
GEOMETRY = dict(height_m=3.66, pitch_deg=15.0, road_angle_deg=20.0)
RANGE_M = 60.0


def worked_out(**values):
    street = aim.street_of(*(values.get(key) for key in m.STREET_FIELDS))
    result = aim.work_out(values.get("height_m"), values.get("pitch_deg"), values["road_angle_deg"], street, RANGE_M)
    return result.inbound.angle_deg, result.outbound.angle_deg


@pytest.mark.parametrize("values, expected", [
    # typed: the pair, and a None is 0
    (dict(cosine_typed=True, cosine_inbound_deg=18.9, cosine_outbound_deg=18.6, **GEOMETRY), (18.9, 18.6)),
    (dict(cosine_typed=True, cosine_inbound_deg=18.9, **GEOMETRY), (18.9, 0)),
    (dict(cosine_typed=True, cosine_outbound_deg=18.6), (0, 18.6)),
    (dict(cosine_typed=True), (0, 0)),
    # no angle into the road, nothing typed
    (dict(), (0, 0)),
    (dict(height_m=3.66, pitch_deg=15.0, **STREET), (0, 0)),
    (dict(cosine_inbound_deg=18.9, cosine_outbound_deg=18.6, **GEOMETRY), None),  # typed angles ignored: not ticked
    # worked out, with and without a street, and without a height or tilt
    (dict(**GEOMETRY), None),
    (dict(**GEOMETRY, **STREET), None),
    (dict(road_angle_deg=20.0), (20.0, 20.0)),
    ({**GEOMETRY, "road_angle_deg": 0.0}, (0.0, 0.0)),
    ({**GEOMETRY, **STREET, "road_angle_deg": 89.0}, None),
])
def test_cosines(values, expected):
    got = m.cosines(mounting(RADAR, **values), RANGE_M)
    if expected is None:
        expected = worked_out(**values)
    assert got == pytest.approx(expected) and len(got) == 2


def test_cosines_are_inbound_then_outbound():
    """Inbound is the radar's ^/+ and outbound its ^/-: the street's lanes give them differently."""
    values = dict(**GEOMETRY, **STREET)
    inbound, outbound = m.cosines(mounting(RADAR, **values), RANGE_M)
    worked_inbound, worked_outbound = worked_out(**values)
    assert (inbound, outbound) == (worked_inbound, worked_outbound)
    assert inbound != outbound
    assert all(0 <= angle <= m.COSINE_MAX_DEG for angle in (inbound, outbound))


def test_the_pair_is_inbound_then_outbound():
    values = dict(**GEOMETRY, **STREET)
    street = aim.street_of(*(values.get(key) for key in m.STREET_FIELDS))
    result = aim.work_out(values["height_m"], values["pitch_deg"], values["road_angle_deg"], street, RANGE_M)
    assert m.cosines(mounting(RADAR, **values), RANGE_M) == (result.inbound.angle_deg, result.outbound.angle_deg)
    assert result.inbound.angle_deg != result.outbound.angle_deg


# A street whose stretches end past 60 m: the pair differs between an OPS243-A's 100 m and the shorter range
WIDE = dict(height_m=3.0, pitch_deg=12.0, road_angle_deg=20.0, lane_distance_m=2.7, lane_width_m=3.4, lanes_inbound=3,
            lanes_outbound=3, turn_lane=True, inbound_side="near")
WIDE_AT_100 = (18.7, 19.3)
WIDE_AT_60 = (18.7, 23.4)


def stored_row(pair=(None, None), **values) -> m.Mounting:
    return mounting(RADAR, **values, cosine_typed=False, cosine_inbound_deg=pair[0], cosine_outbound_deg=pair[1])


def test_the_wide_street_has_two_pairs():
    assert m.cosines(mounting(RADAR, **WIDE), 100.0) == WIDE_AT_100
    assert m.cosines(mounting(RADAR, **WIDE), aim.UNKNOWN_RANGE_M) == WIDE_AT_60


def test_written_pair_keeps_the_stored_pair_while_the_model_is_unknown():
    """The radar hasn't said its model and the values are the store's: the pair the save wrote, not the shorter
    range's."""
    assert m.written_pair(mounting(RADAR, **WIDE), stored_row(WIDE_AT_100, **WIDE), None) == WIDE_AT_100


@pytest.mark.parametrize("part_number", [None, "", "  "])
def test_written_pair_reads_a_blank_part_number_as_no_model_said(part_number):
    """aim.range_for reads a blank part number as unknown too, so the stored pair is kept for it as for None."""
    assert m.written_pair(mounting(RADAR, **WIDE), stored_row(WIDE_AT_100, **WIDE), part_number) == WIDE_AT_100


def test_written_pair_with_none_stored_is_zero():
    assert m.written_pair(mounting(RADAR, **WIDE), stored_row(**WIDE), None) == (0.0, 0.0)


def test_written_pair_ignores_what_cosines_does_not_read():
    """The heading, the distance, the mount, the tick at an intersection, `measured`, and typed angles that aren't
    ticked don't give the pair, so they don't count as a change."""
    given = mounting(RADAR, **WIDE, heading_deg=90, view_distance_m=14.1, mount="pole", intersection=True,
                     measured="pitch", cosine_inbound_deg=5.0, cosine_outbound_deg=6.0)
    assert m.written_pair(given, stored_row(WIDE_AT_100, **WIDE, heading_deg=0), None) == WIDE_AT_100


def test_written_pair_reads_a_none_tick_and_count_as_cosines_does():
    stored = stored_row(WIDE_AT_100, **{**WIDE, "lanes_inbound": 0, "turn_lane": None})
    given = mounting(RADAR, **{**WIDE, "lanes_inbound": None, "turn_lane": False})
    assert m.written_pair(given, stored, None) == WIDE_AT_100


@pytest.mark.parametrize("change", [
    {"height_m": 3.1}, {"pitch_deg": 13.0}, {"road_angle_deg": 21.0}, {"lane_distance_m": 3.0},
    {"lane_width_m": 3.5}, {"lanes_inbound": 2}, {"lanes_outbound": 2}, {"turn_lane": None}, {"inbound_side": "far"},
])
def test_written_pair_uses_the_shorter_range_when_a_value_differs(change):
    given = mounting(RADAR, **{**WIDE, **change})
    assert m.written_pair(given, stored_row(WIDE_AT_100, **WIDE), None) == m.cosines(given, aim.UNKNOWN_RANGE_M)


def test_written_pair_uses_the_shorter_range_with_nothing_stored():
    given = mounting(RADAR, **WIDE)
    assert m.written_pair(given, None, None) == WIDE_AT_60
    # a row whose values wait after a move counts as its heading alone, so it holds none of them
    assert m.written_pair(given, stored_row(heading_deg=0), None) == WIDE_AT_60


def test_written_pair_uses_the_shorter_range_when_the_typing_changed():
    """The store's pair was typed and the values are worked out now: not the store's values."""
    stored = mounting(RADAR, **WIDE, cosine_typed=True, cosine_inbound_deg=10.0, cosine_outbound_deg=11.0)
    assert m.written_pair(mounting(RADAR, **WIDE, cosine_typed=False), stored, None) == WIDE_AT_60


@pytest.mark.parametrize("stored_pair", [WIDE_AT_100, (10.0, 11.0), (None, None)])
@pytest.mark.parametrize("part_number, expected", [("OPS243-A", WIDE_AT_100), ("OPS243-C", WIDE_AT_60)])
def test_written_pair_uses_the_models_range_once_it_is_known(stored_pair, part_number, expected):
    assert m.written_pair(mounting(RADAR, **WIDE), stored_row(stored_pair, **WIDE), part_number) == expected
    changed = mounting(RADAR, **{**WIDE, "pitch_deg": 13.0})
    assert m.written_pair(changed, stored_row(stored_pair, **WIDE), part_number) == m.cosines(
        changed, aim.range_for(part_number)
    )


@pytest.mark.parametrize("part_number", [None, "OPS243-A"])
@pytest.mark.parametrize("stored", [None, "same", "other"])
def test_written_pair_of_a_typed_pair_is_the_typed_pair(part_number, stored):
    given = mounting(RADAR, **WIDE, cosine_typed=True, cosine_inbound_deg=18.9, cosine_outbound_deg=18.6)
    row = {None: None, "same": given, "other": stored_row(WIDE_AT_100, **WIDE)}[stored]
    assert m.written_pair(given, row, part_number) == (18.9, 18.6)


def test_the_road_angle_limit_has_one_source():
    assert m.ROAD_ANGLE_MAX_DEG == aim.ANGLE_MAX_DEG == m.COSINE_MAX_DEG == 89.0
    assert (m.LANE_DISTANCE_MAX_M, m.LANE_WIDTH_MAX_M, m.LANES_MAX, m.MOVED_ROAD_ANGLE_DEG) == (100.0, 10.0, 3, 10.0)
    assert m.RADARS == "radars" and m.RADAR_FIELDS == ("road_angle_deg",)
    assert m.STREET_FIELDS == ("lane_distance_m", "lane_width_m", "lanes_inbound", "lanes_outbound", "turn_lane",
                               "inbound_side")
    assert m.AIM_FIELDS == m.RADAR_FIELDS + m.STREET_FIELDS + ("intersection",)


def test_the_new_fields_are_optional_in_a_request_schema():
    """The UI's client is typed from the schema, where a field with a default comes out required. A body that leaves
    these out must type-check, and a save reads which of them were left out (model_fields_set)."""
    schema = m.Mounting.model_json_schema()
    new = (*m.AIM_FIELDS, "cosine_typed", "cosine_inbound_deg", "cosine_outbound_deg")
    assert all(key in schema["properties"] for key in new)
    # a default of null is optional in the typed client; any other default makes the field required there
    assert not [key for key in new if key in schema.get("required", []) or schema["properties"][key].get("default")
                is not None]
    assert m.Mounting(sensor_type="radars", sensor_name="x").model_fields_set == {"sensor_type", "sensor_name"}


# --- the rules the router used to hold: what differs, what reads as typed, the pair as stored -----------------


def test_the_ticks_and_the_cosine_names_have_one_definition():
    assert m.TICKS == ("turn_lane", "intersection")
    assert m.COSINE_FIELDS == ("cosine_inbound_deg", "cosine_outbound_deg")
    assert m.ANGLE_APART_DEG == 0.05
    assert set(m.COSINE_FIELDS) <= set(m.Mounting.model_fields) and set(m.TICKS) <= set(m.AIM_FIELDS)


def test_pairs_are_apart_past_a_twentieth_of_a_degree():
    assert m.pairs_apart((18.0, 19.0), (18.0, 19.0)) is False
    assert m.pairs_apart((18.0, 19.0), (18.04, 19.0)) is False  # within 0.05
    assert m.pairs_apart((18.0, 19.0), (18.0, 18.96)) is False
    assert m.pairs_apart((18.0, 19.0), (18.06, 19.0)) is True
    assert m.pairs_apart((18.0, 19.0), (18.0, 19.06)) is True
    assert m.pairs_apart((0.0, 0.0), (0.0, 0.0)) is False


@pytest.mark.parametrize("answered, file, expected", [
    ((18.0, 19.0), (18.0, 19.0), False),  # both given and equal
    ((18.0, 19.0), (18.04, 18.96), False),  # both given, within 0.05
    ((18.0, 19.0), (18.1, 19.0), True),  # one off by more than 0.05
    ((18.0, 19.0), (18.0, 19.1), True),
    ((None, None), (18.0, 19.0), None),  # it gave neither
    ((18.0, None), (18.0, 19.0), None),  # it gave one, which agrees: not both
    ((18.1, None), (18.0, 19.0), True),  # it gave one, which doesn't
    ((None, 19.1), (18.0, 19.0), True),
])
def test_the_answered_angles_differ_from_the_files(answered, file, expected):
    assert m.answered_differs(answered, file) is expected


@pytest.mark.parametrize("stored, file, expected", [
    (mounting(RADAR, cosine_typed=True), (0.0, 0.0), True),  # the store says typed
    (mounting(RADAR, cosine_typed=True, cosine_inbound_deg=18.0, cosine_outbound_deg=19.0), (18.0, 19.0), True),
    (stored_row((18.0, 19.0)), (18.0, 19.0), False),  # a save wrote a pair: worked out
    (stored_row((18.0, 19.0)), (30.0, 31.0), False),  # even when the file has others
    (stored_row((18.0, None)), (30.0, 31.0), False),  # one angle of a pair is still a pair a save wrote
    (stored_row(), (30.0, 0.0), True),  # no pair a save wrote, and the file's keys aren't both 0
    (stored_row(), (0.0, 31.0), True),
    (stored_row(), (0.0, 0.0), False),
    (stored_row(heading_deg=90), (30.0, 31.0), True),  # a row that holds a heading alone, or waits, is no pair
    (None, (30.0, 31.0), True),  # no row
    (None, (0.0, 0.0), False),
])
def test_a_radars_angles_read_as_typed(stored, file, expected):
    assert m.reads_typed(stored, file) is expected


@pytest.mark.parametrize("pair, expected", [
    ((0.0, 0.0), (None, None)),
    ((18.0, 0.0), (18.0, 0.0)),
    ((0.0, 19.0), (0.0, 19.0)),
    ((18.0, 19.0), (18.0, 19.0)),
])
def test_zero_and_zero_is_stored_as_none(pair, expected):
    assert m.kept_pair(pair) == expected


def test_a_false_tick_or_choice_is_read_as_none_not_refused():
    for key in (RADAR, CAMERA):
        assert m.checked(mounting(key, intersection=False)).intersection is None
    assert m.checked(mounting(CAMERA, turn_lane=False, intersection=False)).intersection is None
    assert m.checked(mounting(RADAR, turn_lane=False, intersection=False)).turn_lane is None
    assert m.checked(mounting(CAMERA, cosine_typed=False)).cosine_typed is False
    assert m.checked(mounting(AIR, heading_deg=40, intersection=False, turn_lane=False, cosine_typed=False)
                     ).heading_deg == 40


@pytest.mark.parametrize("key, field", [(CAMERA, "turn_lane"), (AIR, "turn_lane"), (AIR, "intersection")])
def test_a_true_tick_where_there_is_none_is_still_refused(key, field):
    with pytest.raises(m.MountingError) as raised:
        m.checked(mounting(key, heading_deg=40, **{field: True}))
    assert raised.value.field == field


def test_a_true_choice_on_a_camera_is_still_refused():
    with pytest.raises(m.MountingError) as raised:
        m.checked(mounting(CAMERA, cosine_typed=True))
    assert raised.value.field == "cosine_typed"


# --- what is not set yet ---------------------------------------------------------------------------------------


def test_missing_lists_headings_then_radar_angles():
    found = m.missing([
        mounting(("cameras", "cam"), heading_deg=None),
        mounting(("radars", "r0"), heading_deg=90, road_angle_deg=None),
        mounting(("radars", "r1"), heading_deg=None, road_angle_deg=12.5),
        mounting(("airquality_monitors", "aq"), heading_deg=None),
    ])
    assert found == [
        ("cameras", "cam", "heading_deg"), ("radars", "r1", "heading_deg"), ("radars", "r0", "road_angle_deg"),
    ]


def test_missing_lists_nothing_for_sensors_with_everything_set():
    assert m.missing([mounting(CAMERA, heading_deg=0), mounting(RADAR, heading_deg=0, road_angle_deg=0.0)]) == []
    assert m.missing([]) == []
