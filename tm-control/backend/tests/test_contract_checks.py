"""The configuration checks: the names that config.yml and Frigate's config must agree on (CLAUDE.md, "Cross-component
name contracts"), and the deployment values."""

import json

import pytest

from frigate_log import (
    CRASH_LOOP_TAIL,
    DETECTOR_MESSAGE,
    MODEL_ID,
    NO_KEY_LINE,
    ORDERLY_EXIT_LINE,
    REFUSED_KEY_LINE,
    SAFE_MODE_LINES,
    SHUTDOWN_LAST_LINE,
    TRACEBACK_TAIL,
    crash_loop_tail,
    shutdown_lines,
    shutdown_tail,
    validation_block,
)
from placeholders import PLACEHOLDER_KEY
from tm_control.adapters import systemd
from tm_control.adapters.systemd import AutomaticRestart
from tm_control.core.checks import Fix, run_group
from tm_control.core.manifest import FrigateInfo
from tm_control.core.secrets import FRIGATE_PLUS_API_KEY, THINGSBOARD_ACCESS_TOKEN
from tm_control.modules.apps import checks as apps_checks
from tm_control.modules.apps import contracts, probes
from tm_control.modules.services import units

FRIGATE_CONFIG = "http://127.0.0.1:5000/api/config"  # what the `apps` fixture answers (conftest.FakeApps)
FRIGATE_VERSION = "http://127.0.0.1:5000/api/version"


def config_group(apps):
    group = run_group(contracts.GROUP, apps.context())
    assert group.title == "Configuration"
    return {check.id: check for check in group.checks}


def config_group_with(apps, preset: dict):
    """The configuration group, with some probes' results set beforehand (the fixture's Context has no settings, so
    a check that reaches systemd or the journal would fail)."""
    context = apps.context()
    context.probes.update(preset)
    group = run_group(contracts.GROUP, context)
    return {check.id: check for check in group.checks}


def test_cameras_match(apps):
    apps.edit_config_yml(lambda data: data["deployment"].update(road_angle_deg=12.5))  # the radar's angle is set
    checks = config_group(apps)
    assert list(checks) == [
        "config.cameras", "config.detection", "config.zones", "config.zone_names", "config.setup_names",
        "config.radars", "config.deployment", "config.mounting", "config.thingsboard", "config.sharing",
        "config.frigate_plus",
    ]
    assert [c.title for c in checks.values()] == [
        "Cameras in config.yml", "Detection", "Zones", "Zone names", "Model and profile names", "Radar names",
        "Location", "Mounting", "ThingsBoard upload", "Sharing", "Frigate+",
    ]
    assert {c.id: c.status for c in checks.values()} == dict.fromkeys(checks, "ok")


NEUTRAL = "camera_1_3fa9c2"


def point_at(apps, key, frigate_camera, **fields):
    """Make config.yml's only camera entry `key`, pointing at `frigate_camera` (the key itself when None)."""

    def rename(data):
        entry = data["sensors"]["cameras"].pop("picam_h265")
        if frigate_camera:
            entry["frigate_camera"] = frigate_camera
        data["sensors"]["cameras"][key] = entry | fields

    apps.edit_config_yml(rename)


def test_cameras_match_through_frigate_camera(apps):
    point_at(apps, NEUTRAL, "picam_h265")
    check = config_group(apps)["config.cameras"]
    assert (check.status, check.fix) == ("ok", None)
    assert check.detail == f"{NEUTRAL} (picam_h265) is in Frigate and enabled in config.yml."
    assert config_group(apps)["config.zones"].status == "ok"


def test_record_off_is_a_warning_not_an_error(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"]["picam_h265"].update(enabled=False))
    check = config_group(apps)["config.cameras"]
    assert check.status == "warn"
    assert check.fix == contracts.CAMERAS_LINK
    assert check.detail == (
        "Events from picam_h265 are not recorded: Database capture is off for it in config.yml. Turn it on if you "
        "want them."
    )


def test_detection_off_leaves_cameras_in_config_ok_and_says_nothing_about_detection(apps):
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"]["picam_h265"]["detect"].update(enabled=False))
    check = config_group(apps)["config.cameras"]
    assert (check.status, check.fix) == ("ok", None)
    assert check.detail == "picam_h265 is in Frigate and enabled in config.yml."


def test_detection_off_doesnt_matter_while_database_capture_is_off(apps):
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"]["picam_h265"]["detect"].update(enabled=False))
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"]["picam_h265"].update(enabled=False))
    check = config_group(apps)["config.cameras"]
    assert check.status == "ok"  # nothing is detected, so nothing is dropped
    assert check.detail == (
        "No camera is recorded, and no events are dropped: none has both Frigate detection and Database capture on."
    )


def test_a_frigate_with_no_camera_on_has_nothing_to_compare(apps):
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"]["picam_h265"].update(enabled=False))
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"]["picam_h265"].update(enabled=False))
    check = config_group(apps)["config.cameras"]
    assert (check.status, check.detail) == ("ok", "Frigate has no enabled camera to compare.")


def test_a_renamed_camera_is_an_error_with_the_link(apps):
    """#249: the camera was renamed in Frigate but not in config.yml."""

    def rename(config):
        config["cameras"]["front_street"] = config["cameras"].pop("picam_h265")

    apps.edit_json(FRIGATE_CONFIG, rename)
    check = config_group(apps)["config.cameras"]
    assert check.status == "error"
    assert check.fix == contracts.CAMERAS_LINK
    assert "front_street" in check.detail and "not recorded" in check.detail


def test_a_frigate_camera_that_is_off_is_not_an_error(apps):
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"].update(
        oak_ave_tele=dict(config["cameras"]["picam_h265"], enabled=False)
    ))
    assert config_group(apps)["config.cameras"].status == "ok"


def test_a_frigate_camera_no_entry_points_at_is_fine_while_its_detection_is_off(apps):
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"].update(
        oak_ave_tele=dict(config["cameras"]["picam_h265"], detect={"enabled": False})
    ))
    check = config_group(apps)["config.cameras"]
    assert (check.status, check.fix) == ("ok", None)
    assert "oak_ave_tele" not in check.detail


def test_a_duplicate_frigate_camera_is_an_error(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"].update(
        {NEUTRAL: {"frigate_camera": "picam_h265", "enabled": True}}
    ))
    check = config_group(apps)["config.cameras"]
    assert check.status == "error"
    assert check.fix == contracts.CAMERAS_LINK
    # The dump in edit_config_yml sorts keys, so the neutral name comes first in the file
    assert f"{NEUTRAL} and picam_h265 both point at Frigate's camera picam_h265" in check.detail
    assert "only camera_1_3fa9c2, the first, is used" in check.detail
    assert config_group(apps)["config.zones"].status == "ok"  # the duplicate's zones aren't reported twice


def test_an_entry_whose_camera_is_gone_is_a_warning_with_the_link(apps):
    point_at(apps, NEUTRAL, "main_st")
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"].update(picam_h265={"enabled": True}))
    check = config_group(apps)["config.cameras"]
    assert check.status == "warn"
    assert check.fix == contracts.CAMERAS_LINK
    assert f"{NEUTRAL} (main_st)" in check.detail
    assert "doesn't have as an enabled camera" in check.detail


def test_an_error_beats_a_warning(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"].update(side_street={"enabled": True}))
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"].update(
        oak_ave_tele=dict(config["cameras"]["picam_h265"])
    ))
    check = config_group(apps)["config.cameras"]
    assert check.status == "error" and check.fix == contracts.CAMERAS_LINK
    assert "oak_ave_tele" in check.detail


def test_a_config_camera_frigate_doesnt_have_is_a_warning(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"].update(side_street={"enabled": True}))
    check = config_group(apps)["config.cameras"]
    assert check.status == "warn"
    assert check.fix == contracts.CAMERAS_LINK
    assert "side_street" in check.detail


def test_cameras_and_zones_are_unknown_when_frigate_is_down(apps):
    apps.answers[FRIGATE_VERSION] = (None, None)
    checks = config_group(apps)
    assert checks["config.cameras"].status == "unknown"
    assert checks["config.zones"].status == "unknown"
    assert (checks["config.zone_names"].status, checks["config.zone_names"].detail) == (
        "unknown", "Frigate isn't answering, so the zone names can't be checked."
    )
    assert checks["config.radars"].status == "ok"
    assert checks["config.deployment"].status == "ok"
    assert checks["config.thingsboard"].status == "ok"


def test_cameras_and_zones_are_unknown_in_safe_mode(apps):
    """Bench A5: an empty camera list isn't a renamed camera (the fixture's config.yml still enables picam_h265)."""
    safe_mode(apps)
    apps.edit_json(FRIGATE_CONFIG, lambda config: config.update(cameras={}))
    checks = config_group_with(apps, {probes.FRIGATE_JOURNAL: SAFE_MODE_LINES})
    assert (checks["config.cameras"].status, checks["config.cameras"].detail) == (
        "unknown",
        "Frigate is in safe mode, with no cameras, so its cameras can't be compared with config.yml; see the Frigate "
        "check under Apps.",
    )
    assert (checks["config.zones"].status, checks["config.zones"].detail) == (
        "unknown",
        "Frigate is in safe mode, with no cameras, so the cameras' zones can't be checked; see the Frigate check under "
        "Apps.",
    )
    assert (checks["config.zone_names"].status, checks["config.zone_names"].detail) == (
        "unknown",
        "Frigate is in safe mode, with no cameras, so the zone names can't be checked; see the Frigate check under "
        "Apps.",
    )
    assert checks["config.frigate_plus"].detail == "Frigate+ isn't in use."


def test_every_check_is_unknown_when_config_yml_has_a_yaml_error(apps):
    apps.config_yml.write_text("sensors:\n  cameras: [unclosed\n")
    safe_mode(apps)  # config.yml's problem is still the one named (review focus 5)
    checks = config_group(apps)
    # The Frigate+ check reads Frigate's config.yml only, which has no plus:// model, and no key is set.
    frigate_plus = checks.pop("config.frigate_plus")
    assert (frigate_plus.status, frigate_plus.detail) == ("ok", "Frigate+ isn't in use.")
    # The names check reads the poster's summary, not config.yml.
    assert checks.pop("config.setup_names").status == "ok"
    assert {c.status for c in checks.values()} == {"unknown"}
    assert checks["config.cameras"].detail == (
        "config.yml has a YAML error, so its cameras can't be compared with Frigate's."
    )
    assert checks["config.zones"].detail == "config.yml has a YAML error, so the cameras' zones can't be checked."
    assert checks["config.zone_names"].detail == (
        f"{contracts.CONFIG_YML_PROBLEM['invalid']}, so the zone names can't be checked."
    )
    assert all("unclosed" not in c.detail for c in checks.values())


def test_missing_zones_name_the_direction_problem(apps):
    def drop(config):
        zones = config["cameras"]["picam_h265"]["zones"]
        del zones["zone_near"], zones["zone_far"]

    apps.edit_json(FRIGATE_CONFIG, drop)
    check = config_group(apps)["config.zones"]
    assert check.status == "warn"
    assert check.fix == contracts.frigate_zones_link("picam_h265")
    assert "zone_near" in check.detail and "zone_far" in check.detail and "picam_h265" in check.detail
    assert "without zone_near and zone_far, events get a direction only from the radar." in check.detail
    assert "#243" not in check.detail


def test_a_zone_turned_off_in_frigate_is_a_warning(apps):
    """Frigate 0.18 can turn a zone off, in its config or from the live view; an event then never enters it."""
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"]["picam_h265"]["zones"]["zone_capture"].update(
        enabled=False
    ))
    check = config_group(apps)["config.zones"]
    assert check.status == "warn"
    assert check.fix == contracts.frigate_zones_link("picam_h265")
    assert check.detail == "Camera picam_h265 has zone_capture turned off in Frigate. Turn it back on in Frigate."


def test_zones_of_one_camera_link_to_its_zones_in_frigate(apps):
    """Zones are drawn in Frigate: the link opens Frigate's masks and zones settings at that camera."""
    point_at(apps, NEUTRAL, "picam_h265")
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"]["picam_h265"]["zones"].pop("zone_radar"))
    check = config_group(apps)["config.zones"]
    assert check.fix == Fix(
        kind="link", href="/frigate/settings?page=masksAndZones&camera=picam_h265", text="Edit its zones in Frigate",
        external=True,
    )
    assert check.fix.external is True  # another app's page, not one of tm-control's


def test_zones_of_several_cameras_link_to_the_cameras_page(apps):
    def edit(config):
        config["cameras"]["oak_ave_tele"] = dict(config["cameras"]["picam_h265"], zones={})
        config["cameras"]["picam_h265"]["zones"].pop("zone_radar")

    apps.edit_json(FRIGATE_CONFIG, edit)
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"].update(
        {NEUTRAL: {"frigate_camera": "oak_ave_tele", "enabled": True}}
    ))
    check = config_group(apps)["config.zones"]
    assert check.status == "warn" and check.fix == contracts.CAMERAS_LINK


def test_missing_and_turned_off_zones_are_named_together(apps):
    def edit(config):
        zones = config["cameras"]["picam_h265"]["zones"]
        del zones["zone_radar"]
        zones["zone_near"]["enabled"] = False

    apps.edit_json(FRIGATE_CONFIG, edit)
    check = config_group(apps)["config.zones"]
    assert check.status == "warn"
    assert check.detail == (
        "Camera picam_h265 has no zone_radar in Frigate, and has zone_near turned off there; without zone_near and "
        "zone_far, events get a direction only from the radar. Draw the missing zones in Frigate, named "
        "exactly as listed, and turn the others back on."
    )


def test_zones_are_checked_through_frigate_camera(apps):
    point_at(apps, NEUTRAL, "picam_h265")
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"]["picam_h265"]["zones"].pop("zone_radar"))
    check = config_group(apps)["config.zones"]
    assert check.status == "warn"
    assert check.fix == contracts.frigate_zones_link("picam_h265")
    assert f"Camera {NEUTRAL} (picam_h265) has no zone_radar in Frigate" in check.detail


def test_a_missing_capture_zone_is_a_warning_without_the_direction_note(apps):
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"]["picam_h265"]["zones"].pop("zone_capture"))
    check = config_group(apps)["config.zones"]
    assert check.status == "warn"
    assert "zone_capture" in check.detail and "direction" not in check.detail


def test_zones_of_a_camera_disabled_in_config_yml_arent_checked(apps):
    def disable(data):
        data["sensors"]["cameras"]["picam_h265"]["enabled"] = False

    apps.edit_config_yml(disable)
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"]["picam_h265"]["zones"].clear())
    assert config_group(apps)["config.zones"].status == "ok"


def add_zones(apps, *names, camera="picam_h265"):
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"][camera]["zones"].update(dict.fromkeys(names, {})))


def test_zone_names_of_known_and_unknown_words_are_fine(apps):
    add_zones(apps, "zone_lane_bus", "zone_maple")
    check = config_group(apps)["config.zone_names"]
    assert (check.title, check.status, check.fix) == ("Zone names", "ok", None)
    assert check.detail == "No zone name looks like an address or a person's name."


def test_a_zone_name_like_an_address_is_a_warning_that_doesnt_quote_it(apps):
    add_zones(apps, "zone_1420_oak_st")
    check = config_group(apps)["config.zone_names"]
    assert check.status == "warn" and check.fix == contracts.CAMERAS_LINK
    assert check.detail == (
        "1 zone name on camera picam_h265 looks like an address or a person's name. A zone's name is saved with "
        "every event that enters it and shared with the data. The Cameras page shows which; rename it in Frigate."
    )


def test_twenty_zone_names_are_one_count(apps):
    add_zones(apps, "zone_main_st", "zone_first_ave", *[f"zone_{number}00_elm_st" for number in range(1, 19)])
    detail = config_group(apps)["config.zone_names"].detail
    assert detail.startswith("20 zone names on camera picam_h265 look like an address or a person's name.")
    assert detail.endswith("The Cameras page shows which; rename them in Frigate.")
    assert "elm" not in detail and "main_st" not in detail and "first_ave" not in detail


def test_zone_names_of_several_cameras_are_one_count_naming_each_camera(apps):
    def edit(config):
        picam = config["cameras"]["picam_h265"]
        picam["zones"]["zone_main_st"] = {}
        config["cameras"]["oak_ave_tele"] = dict(picam, zones=dict(picam["zones"]))

    apps.edit_json(FRIGATE_CONFIG, edit)
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"].update(
        {NEUTRAL: {"frigate_camera": "oak_ave_tele", "enabled": True}}
    ))
    check = config_group(apps)["config.zone_names"]
    assert check.status == "warn" and check.fix == contracts.CAMERAS_LINK
    # The dump in edit_config_yml sorts keys, so the neutral name comes first in the file
    cameras = apps_checks.listed([f"{NEUTRAL} (oak_ave_tele)", "picam_h265"])
    assert check.detail.startswith(f"2 zone names on cameras {cameras} look like an address or a person's name.")
    assert "main_st" not in check.detail


def test_zone_names_of_a_camera_disabled_in_config_yml_arent_checked(apps):
    add_zones(apps, "zone_1420_oak_st")
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"]["picam_h265"].update(enabled=False))
    assert config_group(apps)["config.zone_names"].status == "ok"


def test_radar_name_must_be_an_env_name(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["radars"].update(front_radar={"enabled": True}))
    check = config_group(apps)["config.radars"]
    assert check.status == "error"
    assert "front_radar" in check.detail
    assert "TM_RADAR_SERIAL_PORT_00" in check.detail  # names what it should be


@pytest.mark.parametrize("name", ["TM_RADAR_SERIAL_PORT_04", "tm_radar_serial_port_00", "TM_RADAR_SERIAL_PORT_0"])
def test_radar_names_outside_the_env_names_are_errors(apps, name):
    apps.edit_config_yml(lambda data: data["sensors"]["radars"].update({name: {"enabled": False}}))
    assert config_group(apps)["config.radars"].status == "error"


def test_a_missing_or_disabled_radar_is_a_warning_with_the_link(apps):
    point_at(apps, NEUTRAL, "picam_h265")
    apps.edit_config_yml(lambda data: data["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"].update(enabled=False))
    check = config_group(apps)["config.radars"]
    assert (check.status, check.fix) == ("warn", contracts.CAMERAS_LINK)
    assert (
        f"Camera {NEUTRAL} (picam_h265) is paired with radar TM_RADAR_SERIAL_PORT_00, which isn't enabled; it gets no "
        "speed or direction from a radar."
    ) in check.detail
    assert "dropped" not in check.detail and "#255" not in check.detail


def test_camera_radar_naming_a_radar_not_in_config_yml_is_a_warning(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"]["picam_h265"].update(
        camera_radar="TM_RADAR_SERIAL_PORT_02"
    ))
    check = config_group(apps)["config.radars"]
    assert check.status == "warn" and "TM_RADAR_SERIAL_PORT_02" in check.detail
    assert check.fix == contracts.CAMERAS_LINK


def test_a_radar_name_error_beats_the_pairing_warning(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["radars"].update(front_radar={"enabled": True}))
    apps.edit_config_yml(lambda data: data["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"].update(enabled=False))
    check = config_group(apps)["config.radars"]
    assert check.status == "error" and "front_radar" in check.detail


def test_a_camera_without_a_radar_is_fine(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"]["picam_h265"].pop("camera_radar"))
    assert config_group(apps)["config.radars"].status == "ok"


@pytest.mark.parametrize(
    "deployment, status, key",
    [
        ({"lat": 91, "lon": 10, "heading_deg": 0}, "error", "deployment.lat"),
        ({"lat": -90, "lon": 180.5, "heading_deg": 0}, "error", "deployment.lon"),
        ({"lat": "abc", "lon": 10, "heading_deg": 0}, "error", "deployment.lat"),
        ({"lat": 45, "lon": "1e2", "heading_deg": 0}, "error", "deployment.lon"),
        ({"lat": 45, "lon": None, "heading_deg": 0}, "error", "deployment.lat"),  # one of the pair alone
        ({"lat": True, "lon": 10, "heading_deg": 0}, "error", "deployment.lat"),
        ({"lat": 45, "lon": 10, "heading_deg": 360}, "error", "deployment.heading_deg"),
        ({"lat": 45, "lon": 10, "heading_deg": -1}, "error", "deployment.heading_deg"),
        ({"lat": 45, "lon": 10, "heading_deg": 40.5}, "error", "deployment.heading_deg"),
        ({"lat": 45, "lon": 10, "heading_deg": "40"}, "error", "deployment.heading_deg"),
        ({"lat": 45, "lon": 10, "heading_deg": "north"}, "error", "deployment.heading_deg"),
        ({"lat": 45, "lon": 10, "heading_deg": True}, "error", "deployment.heading_deg"),
        ({"lat": 45, "lon": 10, "heading_deg": "  "}, "error", "deployment.heading_deg"),
        ({"lat": 45, "lon": 10, "heading_deg": ""}, "ok", None),
        ({"lat": 45, "lon": 10, "heading_deg": None}, "ok", None),
        ({"lat": 45, "lon": 10, "heading_deg": 0}, "ok", None),
        ({"lat": 45, "lon": 10, "heading_deg": 359}, "ok", None),
        ({"lat": 45, "lon": 10, "heading_deg": 40.0}, "ok", None),  # Node-RED can't tell 40.0 from 40
        ({"lat": None, "lon": None, "heading_deg": None}, "ok", None),  # as installed, before a location is set
        ({"lat": -90, "lon": -180, "heading_deg": 135}, "ok", None),
    ],
)
def test_deployment_values(apps, deployment, status, key):
    apps.edit_config_yml(lambda data: data.update(deployment=deployment))
    check = config_group(apps)["config.deployment"]
    assert check.status == status, check.detail
    if key:
        assert key in check.detail
        value = deployment[key.removeprefix("deployment.")]
        if isinstance(value, str) and len(value.strip()) > 2:  # shorter ones are inside the message
            assert value not in check.detail  # names the key, not its value
        assert "91" not in check.detail and "180.5" not in check.detail and "40.5" not in check.detail


LOCATION_LINK = ("link", "/location", "Open the Location page")
RESTART_NODE_RED = ("restart", None, "Restart Node-RED")
SURVEY_ID = "0123abcd-si"


def location_check(apps, state=None, **deployment):
    apps.edit_config_yml(lambda data: data["deployment"].update(deployment))
    group = run_group(contracts.GROUP, apps.context(state))
    return next(check for check in group.checks if check.id == "config.deployment")


def fix_of(check):
    return None if check.fix is None else (check.fix.kind, check.fix.href, check.fix.text)


def test_location_title_and_id_are_unchanged(apps):
    check = location_check(apps)
    assert (check.id, check.title) == ("config.deployment", "Location")


def test_location_accepts_quoted_coordinates(apps):
    check = location_check(apps, lat="45.52252", lon=" -122.6912 ")
    assert check.status == "ok", check.detail


def test_location_rejects_a_bad_survey_id(apps):
    check = location_check(apps, survey_id="nonsense")
    assert check.status == "error"
    assert "deployment.survey_id isn't a survey id (8 hex characters and -si)" in check.detail
    assert "nonsense" not in check.detail  # names the key, not its value


def test_location_says_nothing_about_a_precision_after_a_problem(apps):
    check = location_check(apps, survey_id="nonsense")
    assert check.detail == (
        "In config.yml, deployment.survey_id isn't a survey id (8 hex characters and -si). Correct it, or leave it "
        "empty."
    )
    assert "precision" not in check.detail and "default" not in check.detail


@pytest.mark.parametrize("value", ["bad", "NONE", "3", 2, True, "none"])
def test_location_ignores_a_database_precision_key(apps, value):
    """Node-RED no longer reads the key, so no value of it is a problem, and none is shown."""
    check = location_check(apps, database_precision=value)
    assert (check.status, check.detail) == ("ok", "The location's values are valid.")


@pytest.mark.parametrize("deployment", [{"survey_id": SURVEY_ID.upper()}])
def test_location_accepts_the_values_the_engine_accepts(apps, deployment):
    assert location_check(apps, **deployment).status == "ok"


HEADING_PROBLEM = "isn't a whole number from 0 to 359, or empty"


def test_location_checks_each_enabled_sensors_own_heading(apps):
    apps.edit_config_yml(
        lambda data: data["sensors"]["cameras"]["picam_h265"].update(deployment={"heading_deg": 360})
    )
    check = location_check(apps)
    assert check.status == "error"
    assert f"sensors.cameras.picam_h265.deployment.heading_deg {HEADING_PROBLEM}" in check.detail
    assert "360" not in check.detail


@pytest.mark.parametrize("heading", ["", None, 0, 359, 40.0])
def test_location_accepts_a_sensors_own_heading(apps, heading):
    apps.edit_config_yml(
        lambda data: data["sensors"]["cameras"]["picam_h265"].update(deployment={"heading_deg": heading})
    )
    assert location_check(apps).status == "ok"


def test_location_ignores_a_disabled_sensors_heading(apps):
    apps.edit_config_yml(
        lambda data: data["sensors"]["airquality_monitors"]["sensorname01"].update(deployment={"heading_deg": 360})
    )
    assert location_check(apps).status == "ok"


OLD_BEARING = (
    "{path}.bearing is the old name for which way a sensor faces. Node-RED converts it to heading_deg when it next "
    "starts: restart Node-RED, or write heading_deg (whole degrees from north) in its place. If it's still here after "
    "a restart, the conversion failed. See why with sudo journalctl -u node-red-tm | grep \"tm-control migrate\", "
    "or in the diagnostics."
)


def test_location_warns_about_an_old_bearing_key(apps):
    apps.edit_config_yml(
        lambda data: data["sensors"]["cameras"]["picam_h265"].update(deployment={"heading_deg": 90, "bearing": "up"})
    )
    check = location_check(apps, bearing="sideways")
    assert check.status == "warn"
    assert OLD_BEARING.format(path="deployment") in check.detail
    assert OLD_BEARING.format(path="sensors.cameras.picam_h265.deployment") in check.detail
    assert "sideways" not in check.detail and "'up'" not in check.detail
    assert fix_of(check) == LOCATION_LINK


UNREADABLE_BEARING = (
    "{path}.bearing, the old name for which way a sensor faces, isn't one of the eight compass points, so it's read "
    "as no heading and Node-RED's start leaves it. Write heading_deg (whole degrees from north) and delete the "
    "bearing."
)


@pytest.mark.parametrize("heading", [{}, {"heading_deg": None}, {"heading_deg": ""}], ids=["no key", "null", "blank"])
def test_location_says_when_node_reds_start_cannot_convert_an_old_bearing(apps, heading):
    apps.edit_config_yml(
        lambda data: data["sensors"]["cameras"]["picam_h265"].update(deployment={**heading, "bearing": "upward"})
    )
    apps.edit_config_yml(lambda data: data["deployment"].pop("heading_deg"))
    check = location_check(apps, bearing="45", **heading)
    assert check.status == "warn"
    assert UNREADABLE_BEARING.format(path="deployment") in check.detail
    assert UNREADABLE_BEARING.format(path="sensors.cameras.picam_h265.deployment") in check.detail
    assert "restart Node-RED" not in check.detail
    assert "upward" not in check.detail and "45" not in check.detail
    assert fix_of(check) == LOCATION_LINK


def test_location_still_says_to_restart_node_red_for_a_point(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"]["picam_h265"].update(deployment={"bearing": " NE "}))
    check = location_check(apps)
    assert check.status == "warn"
    assert OLD_BEARING.format(path="sensors.cameras.picam_h265.deployment") in check.detail
    assert "compass points" not in check.detail


@pytest.mark.parametrize("bearing", ["", None])
def test_location_says_nothing_about_a_blank_bearing_key(apps, bearing):
    apps.edit_config_yml(
        lambda data: data["sensors"]["cameras"]["picam_h265"].update(deployment={"bearing": bearing})
    )
    assert location_check(apps, bearing=bearing).status == "ok"


def test_location_ignores_a_disabled_sensors_old_bearing(apps):
    apps.edit_config_yml(
        lambda data: data["sensors"]["airquality_monitors"]["sensorname01"].update(deployment={"bearing": "n"})
    )
    assert location_check(apps).status == "ok"


def test_location_error_wins_over_an_old_bearing_warning(apps):
    check = location_check(apps, bearing="n", heading_deg=400)
    assert check.status == "error" and "bearing" not in check.detail


def test_location_warns_about_per_sensor_coordinates(apps):
    apps.edit_config_yml(
        lambda data: data["sensors"]["cameras"]["picam_h265"].update(deployment={"lat": 45.0, "lon": -122.0})
    )
    check = location_check(apps)
    assert check.status == "warn"
    assert "sensors.cameras.picam_h265.deployment.lat" in check.detail
    assert "sensors.cameras.picam_h265.deployment.lon" in check.detail
    assert ("are ignored: a location belongs to the whole unit and is set on the Location page, not per sensor. "
            "Restart Node-RED to remove them now; Node-RED also removes them whenever it starts.") in check.detail
    assert "45.0" not in check.detail and "122" not in check.detail
    assert fix_of(check) == RESTART_NODE_RED


def test_location_links_to_the_page_when_a_place_also_needs_it(apps, state):
    apps.edit_config_yml(
        lambda data: data["sensors"]["cameras"]["picam_h265"].update(deployment={"lat": 45.0, "lon": -122.0})
    )
    check = location_check(apps, state)  # a fresh state: the places haven't been set up
    assert check.status == "warn"
    assert "Restart Node-RED to remove them now" in check.detail
    assert "haven't been set up yet" in check.detail
    assert fix_of(check) == LOCATION_LINK


def test_location_links_to_the_page_beside_an_old_bearing(apps):
    apps.edit_config_yml(
        lambda data: data["sensors"]["cameras"]["picam_h265"].update(deployment={"bearing": "NE", "lat": 45.0})
    )
    check = location_check(apps)
    assert check.status == "warn"
    assert "Restart Node-RED to remove it now" in check.detail
    assert fix_of(check) == LOCATION_LINK


def test_location_warns_about_one_per_sensor_coordinate(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"]["picam_h265"].update(deployment={"lat": 45.0}))
    check = location_check(apps)
    assert check.status == "warn"
    assert ("In config.yml, sensors.cameras.picam_h265.deployment.lat is ignored: a location belongs to the whole "
            "unit and is set on the Location page, not per sensor. Restart Node-RED to remove it now; Node-RED also "
            "removes it whenever it starts.") in check.detail
    assert "45.0" not in check.detail
    assert fix_of(check) == RESTART_NODE_RED


def test_location_error_wins_over_a_warning(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"]["picam_h265"].update(deployment={"lat": 45.0}))
    assert location_check(apps, survey_id="nonsense").status == "error"


@pytest.fixture
def state(tmp_path):
    from tm_control.core.state import State

    state = State(tmp_path / "state.sqlite")
    state.migrate()
    return state


def with_place(state, survey_id=SURVEY_ID, status="in_use", source="ui", lat=None, lon=None, timezone="Etc/UTC",
               description=""):
    from tm_control.modules.location.places import Places

    places = Places(state)
    places.create(survey_id, description, lat, lon, [], source, status, None, now=1000, timezone=timezone)
    places.mark_reconciled(now=1000)
    return places


def test_location_links_to_the_page_when_the_file_names_an_unknown_place(apps, state):
    with_place(state, "ffffffff-si")
    check = location_check(apps, state, survey_id=SURVEY_ID)
    assert check.status == "warn"
    assert "deployment.survey_id names a place this device doesn't have" in check.detail
    assert SURVEY_ID not in check.detail
    assert fix_of(check) == LOCATION_LINK


def test_location_links_to_the_page_until_the_places_are_imported(apps, state):
    check = location_check(apps, state)  # a fresh state: reconcile has not run
    assert check.status == "warn"
    assert "haven't been set up yet" in check.detail
    assert fix_of(check) == LOCATION_LINK


def test_location_says_which_place_is_in_use(apps, state):
    with_place(state)
    check = location_check(apps, state, survey_id=SURVEY_ID)
    assert (check.status, check.detail) == ("ok", f"Place {SURVEY_ID} is in use.")
    assert "precision" not in check.detail
    assert check.fix is None


def test_location_with_no_place_says_no_location_is_set(apps, state):
    with_place(state)
    check = location_check(apps, state, lat=None, lon=None)
    assert (check.status, check.detail) == ("ok", "No location is set.")


NO_POINT = "This place has no latitude and longitude. Add the place where the unit is and deploy there."
NO_ZONE = "This place has no time zone. Pick it on the Location page."
NEITHER = (
    "This place has no latitude and longitude, and no time zone. Add the place where the unit is, with its time zone, "
    "and deploy there."
)


@pytest.mark.parametrize(
    "place, status, detail",
    [
        pytest.param({"source": "default", "timezone": None}, "todo", NEITHER, id="default, no point, no zone"),
        pytest.param({"source": "default"}, "todo", NO_POINT, id="default, no point, zone"),
        pytest.param({"source": "ui", "timezone": None}, "todo", NO_ZONE, id="ui, no point, no zone"),
        pytest.param({"source": "ui"}, "ok", f"Place {SURVEY_ID} is in use.", id="ui, no point, zone"),
        pytest.param({"source": "imported_config", "lat": 45.5, "lon": -122.6, "timezone": None}, "todo", NO_ZONE,
                     id="imported, point, no zone"),
        pytest.param({"source": "default", "lat": 45.5, "lon": -122.6}, "ok", f"Place {SURVEY_ID} is in use.",
                     id="default, point, zone"),
    ],
)
def test_location_says_what_the_place_in_use_still_needs(apps, state, place, status, detail):
    with_place(state, **place)
    check = location_check(apps, state, survey_id=SURVEY_ID)
    assert (check.status, check.detail) == (status, detail)
    assert fix_of(check) == (LOCATION_LINK if status == "todo" else None)


@pytest.mark.parametrize(
    "place",
    [
        {"source": "default", "timezone": "America/Denver"},
        {"source": "imported_config", "lat": 45.5, "lon": -122.6, "timezone": None},
    ],
    ids=["no point, a zone", "a point, no zone"],
)
def test_location_to_do_names_no_description_coordinate_or_zone(apps, state, place):
    with_place(state, description="Elm Street at 4th", **place)
    check = location_check(apps, state, survey_id=SURVEY_ID)
    assert check.status == "todo"
    for word in ("Elm", "4th", "45.5", "122.6", "Denver"):
        assert word not in check.detail


def test_location_errors_and_warnings_come_before_to_do(apps, state):
    with_place(state, source="default", timezone=None)
    assert location_check(apps, state, lat="north").status == "error"
    assert location_check(apps, state, lat=45.0, survey_id="ffffffff-si").status == "warn"


def test_location_without_a_state_skips_the_places_check(apps):
    check = location_check(apps, survey_id=SURVEY_ID)  # no State in the Context: nothing to compare with
    assert check.status == "ok"
    assert check.detail == f"Place {SURVEY_ID} is in use."


def test_a_status_body_from_older_flows_reads_the_same(apps):
    """A control app that meets the old flows (an update in progress) still gets deployment.database_precision in
    Node-RED's status: the checks that read the status answer as they do without it."""
    url = "http://127.0.0.1:1880/tm-internal/status"
    without_key_body = json.loads(apps.answers[url][1])
    old = {**without_key_body, "deployment": {**without_key_body["deployment"], "database_precision": "1"}}
    apps.json(url, old)
    with_key = {c.id: c for c in run_group(apps_checks.GROUP, apps.context()).checks}
    apps.json(url, without_key_body)
    without_key = {c.id: c for c in run_group(apps_checks.GROUP, apps.context()).checks}
    assert with_key and with_key == without_key
    assert config_group(apps)["config.deployment"].status == "ok"


def test_deployment_missing_is_ok(apps):
    apps.edit_config_yml(lambda data: data.pop("deployment"))
    assert config_group(apps)["config.deployment"].status == "ok"


# Mounting. The fixture's top-level deployment block has heading_deg 0 and no road_angle_deg, and has one enabled camera
# and one enabled radar.

MOUNTING_LINK = ("link", "/location/mounting", "Open the Mounting page")
RADAR = "TM_RADAR_SERIAL_PORT_00"
NO_ANGLE = f"No angle into the road is set for {RADAR}, so speeds aren't corrected for it."


def mounting_check(apps, edit=None):
    if edit is not None:
        apps.edit_config_yml(edit)
    return config_group(apps)["config.mounting"]


def test_mounting_says_a_radar_has_no_angle(apps):
    check = mounting_check(apps)
    assert (check.status, check.detail, fix_of(check)) == ("todo", NO_ANGLE, MOUNTING_LINK)


def test_mounting_says_which_sensors_have_no_heading(apps):
    check = mounting_check(apps, lambda data: data["deployment"].update(heading_deg=None, road_angle_deg=20))
    assert (check.status, check.detail, fix_of(check)) == (
        "todo", f"No heading is set for picam_h265 and {RADAR}.", MOUNTING_LINK)


def test_mounting_says_both_with_the_heading_first(apps):
    check = mounting_check(apps, lambda data: data["deployment"].pop("heading_deg"))
    assert (check.status, check.detail, fix_of(check)) == (
        "todo", f"No heading is set for picam_h265 and {RADAR}. {NO_ANGLE}", MOUNTING_LINK)


def test_mounting_names_a_camera_as_the_cameras_check_does(apps):
    point_at(apps, NEUTRAL, "picam_h265")
    check = mounting_check(apps, lambda data: data["deployment"].update(heading_deg=None, road_angle_deg=20))
    assert check.detail == f"No heading is set for {NEUTRAL} (picam_h265) and {RADAR}."


def test_mounting_reads_a_sensors_own_block_before_the_top_level_one(apps):
    def edit(data):
        data["deployment"].update(heading_deg=None)
        data["sensors"]["cameras"]["picam_h265"]["deployment"] = {"heading_deg": 40}
        data["sensors"]["radars"][RADAR]["deployment"] = {"heading_deg": 220, "road_angle_deg": 5}

    check = mounting_check(apps, edit)
    assert (check.status, check.detail) == (
        "ok", "Each sensor has its heading, and each radar its angle into the road.")


def test_mounting_is_ok_with_everything_set(apps):
    check = mounting_check(apps, lambda data: data["deployment"].update(road_angle_deg=0))
    assert (check.status, check.detail, check.fix) == (
        "ok", "Each sensor has its heading, and each radar its angle into the road.", None)


def test_mounting_does_not_name_a_disabled_radar(apps):
    def edit(data):
        data["sensors"]["radars"][RADAR]["enabled"] = False
        data["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_01"] = {"enabled": False}

    check = mounting_check(apps, edit)
    assert (check.status, check.detail, check.fix) == ("ok", "Each sensor has its heading.", None)


def test_mounting_does_not_name_an_air_quality_monitor(apps):
    def edit(data):
        data["deployment"].update(road_angle_deg=10)
        data["sensors"]["airquality_monitors"]["sensorname01"]["enabled"] = True

    check = mounting_check(apps, edit)
    assert check.status == "ok" and "sensorname01" not in check.detail


def test_mounting_with_no_camera_or_radar_enabled(apps):
    def edit(data):
        data["sensors"]["cameras"]["picam_h265"]["enabled"] = False
        data["sensors"]["radars"][RADAR]["enabled"] = False

    check = mounting_check(apps, edit)
    assert (check.status, check.detail, check.fix) == ("ok", "No camera or radar is enabled.", None)


@pytest.mark.parametrize(
    "problem, opening",
    [("missing", "config.yml is missing"), ("invalid", "config.yml has a YAML error")],
)
def test_mounting_cannot_be_checked_without_config_yml(apps, problem, opening):
    if problem == "missing":
        apps.config_yml.unlink()
    else:
        apps.config_yml.write_text("sensors:\n  cameras: [unclosed\n")
    check = config_group(apps)["config.mounting"]
    assert (check.status, check.fix) == ("unknown", None)
    assert check.detail == f"{opening}, so how the sensors are mounted can't be checked."


# ThingsBoard upload. The fixture's thingsboard block is the template's: enabled false, a host, protocol http.

HOST = "tb.example.invalid"  # the fixture's host, which no detail may show
MISSING_TOKEN = "The upload is on in config.yml, but no access token is set, so Node-RED keeps it off."


def thingsboard_check(apps):
    check = config_group(apps)["config.thingsboard"]
    assert HOST not in check.detail and "example.invalid" not in check.detail
    return check


def edit_thingsboard(apps, **values):
    apps.edit_config_yml(lambda data: data["thingsboard"].update(values))


def test_thingsboard_off_is_ok(apps):
    check = thingsboard_check(apps)
    assert check.status == "ok" and check.detail == "The upload is off." and check.fix is None


def test_thingsboard_on_without_a_token_is_a_warning_with_a_link(apps):
    edit_thingsboard(apps, enabled=True)
    check = thingsboard_check(apps)
    assert check.status == "warn" and check.detail == MISSING_TOKEN
    assert check.fix is not None
    assert (check.fix.kind, check.fix.text, check.fix.href) == ("link", "Set the token", "/sharing#token")


def test_thingsboard_on_with_a_token_is_ok(apps):
    edit_thingsboard(apps, enabled=True)
    apps.secrets.entered[THINGSBOARD_ACCESS_TOKEN] = "tb-placeholder-8"
    check = thingsboard_check(apps)
    assert check.status == "ok" and check.detail == "The upload is on, with a token set."
    assert "placeholder" not in check.detail


def _put(data, key, value):
    parent, child = key.rsplit(".", 1)
    section = data
    for part in parent.split("."):
        section = section.setdefault(part, {})
    section[child] = value


@pytest.mark.parametrize(
    "key, page", [("thingsboard.access_token", "Sharing"), ("addons.plate_recognizer.token", "Device")]
)
@pytest.mark.parametrize("value", ["tb-placeholder-9", None, ""])
def test_a_secret_left_in_config_yml_is_a_warning(apps, key, page, value):
    apps.edit_config_yml(lambda data: _put(data, key, value))
    check = thingsboard_check(apps)
    assert check.status == "warn"
    assert check.detail == (
        f"config.yml still holds {key}, which nothing reads. Remove it; the value is set on the {page} page."
    )
    assert "placeholder" not in check.detail and check.fix is None


def _drop_host(data):
    del data["thingsboard"]["host"]


@pytest.mark.parametrize(
    "edit, status, key",
    [
        (lambda data: (data["thingsboard"].update(enabled=True), _drop_host(data)), "error", "thingsboard.host"),
        (lambda data: data["thingsboard"].update(enabled=True, host="  "), "error", "thingsboard.host"),
        (lambda data: data["thingsboard"].update(protocol="ftp"), "error", "thingsboard.protocol"),
        (lambda data: data["thingsboard"].update(protocol="mqtt"), "error", "thingsboard.protocol"),
        (lambda data: data["thingsboard"].update(protocol=None), "error", "thingsboard.protocol"),
        (lambda data: data["thingsboard"].update(enabled="yes"), "error", "thingsboard.enabled"),
        (lambda data: data["thingsboard"].update(host="https://x.example.invalid"), "warn", "thingsboard.host"),
        (lambda data: data["thingsboard"].update(host="HTTP://x.example.invalid"), "warn", "thingsboard.host"),
        (lambda data: data["thingsboard"].update(protocol="https"), "ok", None),
        (lambda data: data["thingsboard"].pop("protocol"), "ok", None),  # Node-RED defaults to https
        (lambda data: data["thingsboard"].pop("host"), "ok", None),  # off, so the host isn't needed
        (lambda data: data.pop("thingsboard"), "ok", None),
        (lambda data: data.update(thingsboard="not a mapping"), "ok", None),
    ],
)
def test_thingsboard_block_values(apps, edit, status, key):
    apps.edit_config_yml(edit)
    check = thingsboard_check(apps)
    assert check.status == status, check.detail
    if key:
        assert key in check.detail
    assert "ftp" not in check.detail and "yes" not in check.detail and "x.example" not in check.detail


def test_two_warnings_are_joined_in_one_detail(apps):
    edit_thingsboard(apps, enabled=True, access_token="tb-placeholder-10")
    check = thingsboard_check(apps)
    assert check.status == "warn"
    assert check.detail == (
        "config.yml still holds thingsboard.access_token, which nothing reads. Remove it; the value is set on the "
        f"Sharing page. {MISSING_TOKEN}"
    )
    assert check.fix is not None and check.fix.href == "/sharing#token"  # kept, since the missing token is among them
    assert "placeholder" not in check.detail


def test_errors_outrank_warnings(apps):
    edit_thingsboard(apps, enabled="yes", protocol="ftp", access_token="tb-placeholder-11")
    check = thingsboard_check(apps)
    assert check.status == "error"
    assert "thingsboard.enabled" in check.detail and "thingsboard.protocol" in check.detail
    assert check.fix is None


# Sharing. The fixture's host is the maintainer's (its manifest), so a host of any other name is an operator's own
# server.

NOTICE = "2026-11"
OWN_HOST = "other.example.invalid"
NOT_SHARING = "Not sharing."
SHARING_APPROXIMATE = "Sharing data, with an approximate location."
SHARING_NO_LOCATION = "Sharing data, with no location."
SHARING_EXACT = "Sharing data and the exact location."
PUBLIC_MAP = " The public map is on."
REVIEW = (
    "This device's upload was turned on without a choice on the Sharing page. It shares data with the location as the "
    "database stores it. Review the choices."
)
NOTICE_CHANGED = "The sharing notice has changed. Read it and save your choices again."
NOTICE_UNREAD = "No one has read the sharing notice yet. Read it and save your choices again."
IGNORED = "config.yml's sharing block has a value the device ignores. Save the Sharing page to rewrite it."
REVIEW_LINK = Fix(kind="link", href="/sharing", text="Review sharing")


def sharing_check(apps, state=None, notice_version=NOTICE):
    group = run_group(contracts.GROUP, apps.context(state, notice_version))
    check = {c.id: c for c in group.checks}["config.sharing"]
    assert check.title == "Sharing"
    assert HOST not in check.detail and OWN_HOST not in check.detail and NOTICE not in check.detail
    assert "example.invalid" not in check.detail and "2026" not in check.detail
    return check


def share_with(apps, server=HOST, **block):
    """The upload on for `server` over https, and a sharing block with `block`'s keys over the page's own."""
    values = {"target": "maintainer" if server == HOST else "own", "host": server, "location": "approximate",
              "rounded_rows": True, "approximate_location": None, "public_map": False, "public_places": {},
              "notice_version": NOTICE}

    def edit(data):
        data["thingsboard"].update(enabled=True, host=server, protocol="https")
        data["sharing"] = values | block

    apps.edit_config_yml(edit)


def grant(state, host=HOST, version=NOTICE):
    from tm_control.modules.sharing.consents import Consents, target_key

    Consents(state).record(target_key(host, HOST), "share_data", True, version, None)


def test_sharing_check_when_the_upload_is_off_is_ok(apps):
    check = sharing_check(apps)
    assert (check.status, check.detail, check.fix) == ("ok", NOT_SHARING, None)


@pytest.mark.parametrize(
    "block, text",
    [
        (None, SHARING_APPROXIMATE),
        ({}, SHARING_APPROXIMATE),
        ({"location": "exact"}, SHARING_EXACT),
        ({"location": "approximate", "rounded_rows": False}, SHARING_APPROXIMATE),  # size 32: rows emptied, an area
        ({"location": "none", "rounded_rows": False}, SHARING_NO_LOCATION),
        ({"public_map": True}, SHARING_APPROXIMATE + PUBLIC_MAP),
        ({"location": "exact", "public_map": True}, SHARING_EXACT + PUBLIC_MAP),
        # the exact location counts only for the server the upload goes to
        ({"location": "exact", "host": "tb.elsewhere.invalid", "target": "own"}, SHARING_APPROXIMATE),
        ({"location": "none", "rounded_rows": False, "host": "tb.elsewhere.invalid", "target": "own"}, SHARING_APPROXIMATE),
        ({"location": "exact", "host": "HTTPS://TB.EXAMPLE.INVALID/"}, SHARING_EXACT),  # normalised, not ignored
        # the map is on wherever the choice was made for the server the upload goes to, whoever runs it
        ({"public_map": True, "target": "own"}, SHARING_APPROXIMATE + PUBLIC_MAP),
        ({"public_map": True, "host": "tb.elsewhere.invalid"}, SHARING_APPROXIMATE),
        ({"location": "exact", "public_map": True, "host": "tb.elsewhere.invalid", "target": "own"}, SHARING_APPROXIMATE),
    ],
)
def test_sharing_check_says_what_is_shared(apps, block, text):
    share_with(apps, **(block or {}))
    if block is None:
        apps.edit_config_yml(lambda data: data.pop("sharing"))
    check = sharing_check(apps)
    assert (check.status, check.detail, check.fix) == ("ok", text, None)


@pytest.mark.parametrize("scheme, protocol", [("", "http"), ("http://", "https"), ("HTTP://", "https")])
def test_sharing_check_does_not_call_the_exact_location_shared_over_http(apps, scheme, protocol):
    share_with(apps, location="exact", public_map=True)

    def edit(data):
        data["thingsboard"].update(host=scheme + HOST, protocol=protocol)

    apps.edit_config_yml(edit)
    check = sharing_check(apps)
    assert (check.status, check.detail) == ("ok", SHARING_APPROXIMATE + PUBLIC_MAP)


def test_sharing_check_asks_for_a_review(apps, state):
    from tm_control.modules.sharing.consents import PRE_CONSENT, Consents

    share_with(apps, notice_version=None)
    grant(state, version=PRE_CONSENT)
    Consents(state).set_review_needed(True)
    check = sharing_check(apps, state)
    assert (check.status, check.detail, check.fix) == ("warn", REVIEW, REVIEW_LINK)
    # An own server needs no notice, so only the flag warns
    share_with(apps, OWN_HOST, notice_version=None)
    grant(state, OWN_HOST, "own-server")
    check = sharing_check(apps, state)
    assert (check.status, check.detail, check.fix) == ("warn", REVIEW, REVIEW_LINK)
    Consents(state).set_review_needed(False)
    check = sharing_check(apps, state)
    assert (check.status, check.detail, check.fix) == ("ok", SHARING_APPROXIMATE, None)


def test_sharing_check_notices_a_new_notice_version(apps, state):
    from tm_control.modules.sharing.consents import PRE_CONSENT, Consents

    share_with(apps)
    grant(state, version="2026-01")
    check = sharing_check(apps, state)
    assert (check.status, check.detail, check.fix) == ("warn", NOTICE_CHANGED, REVIEW_LINK)
    grant(state)  # the notice was read and the choices saved again
    check = sharing_check(apps, state)
    assert (check.status, check.detail, check.fix) == ("ok", SHARING_APPROXIMATE, None)
    # Controller ruling: clearing the review flag doesn't count as reading the notice, so a pre-consent unit keeps
    # warning until the choices are saved, and a unit's own server never does
    grant(state, version=PRE_CONSENT)
    Consents(state).set_review_needed(False)
    check = sharing_check(apps, state)
    assert (check.status, check.detail, check.fix) == ("warn", NOTICE_UNREAD, REVIEW_LINK)
    share_with(apps, OWN_HOST, notice_version=None)
    grant(state, OWN_HOST, "own-server")
    check = sharing_check(apps, state)
    assert (check.status, check.detail, check.fix) == ("ok", SHARING_APPROXIMATE, None)


BY_FILE = "Sharing by file. Nothing is uploaded."


def grant_by_file(state, version=NOTICE, map_on=False):
    from tm_control.modules.sharing.consents import FILE, Consents

    Consents(state).record(FILE, "share_data", True, version, None)
    if map_on:
        Consents(state).record(FILE, "public_map", True, version, None)


def test_the_sharing_check_says_by_file(apps, state):
    grant_by_file(state)  # the installed file's upload is off
    check = sharing_check(apps, state)
    assert (check.status, check.detail, check.fix) == ("ok", BY_FILE, None)


def test_the_sharing_check_says_the_map_is_on_by_file(apps, state):
    grant_by_file(state, map_on=True)
    check = sharing_check(apps, state)
    assert (check.status, check.detail, check.fix) == ("ok", BY_FILE + PUBLIC_MAP, None)


def test_by_file_under_an_older_notice_warns(apps, state):
    grant_by_file(state, version="2026-01")
    check = sharing_check(apps, state)
    assert (check.status, check.detail, check.fix) == ("warn", NOTICE_CHANGED, REVIEW_LINK)
    grant_by_file(state)  # the notice was read and the choices saved again
    assert sharing_check(apps, state).detail == BY_FILE
    # without a notice version to judge by, the check says only what is shared
    grant_by_file(state, version="2025-01")
    assert sharing_check(apps, state, notice_version=None).detail == BY_FILE


def test_by_file_ends_when_the_upload_is_on_in_the_file(apps, state):
    grant_by_file(state, map_on=True)
    share_with(apps, public_map=True)  # a hand edit: the upload is on, for the maintainer's server
    check = sharing_check(apps, state)
    assert BY_FILE not in check.detail  # the server's own checks apply


def test_sharing_check_says_no_one_has_read_the_notice_when_no_share_is_recorded(apps, state):
    share_with(apps)  # the upload is on for the maintainer's server and nothing was ever granted
    check = sharing_check(apps, state)
    assert (check.status, check.detail, check.fix) == ("warn", NOTICE_UNREAD, REVIEW_LINK)


def test_sharing_check_review_flag_comes_before_the_unread_notice(apps, state):
    from tm_control.modules.sharing.consents import PRE_CONSENT, Consents

    share_with(apps)
    grant(state, version=PRE_CONSENT)
    Consents(state).set_review_needed(True)
    check = sharing_check(apps, state)
    assert (check.status, check.detail, check.fix) == ("warn", REVIEW, REVIEW_LINK)


def test_sharing_check_without_a_state_or_a_notice_skips_the_recorded_parts(apps, state):
    from tm_control.modules.sharing.consents import PRE_CONSENT, Consents

    share_with(apps)
    grant(state, version=PRE_CONSENT)
    Consents(state).set_review_needed(True)
    assert sharing_check(apps).status == "ok"  # no state
    check = sharing_check(apps, state, notice_version=None)  # the flag still counts, the version can't be judged
    assert check.detail == REVIEW
    Consents(state).set_review_needed(False)
    assert sharing_check(apps, state, notice_version=None).status == "ok"


def test_sharing_check_with_the_upload_off_ignores_the_notice(apps, state):
    share_with(apps, notice_version=None)
    apps.edit_config_yml(lambda data: data["thingsboard"].update(enabled=False))
    grant(state, version="2026-01")
    assert sharing_check(apps, state).detail == NOT_SHARING


@pytest.mark.parametrize(
    "block",
    [
        {"location": "Exact"},
        {"location": True},
        {"rounded_rows": "true"},
        {"public_map": "block"},
        {"public_map": "rounded_point"},  # the old shape's word
        {"target": "everyone"},
        {"host": 5},
        {"notice_version": 2026},
        {"exact_location": True},  # the old shape's key
        {"location": "exact", "colour": "red"},  # a key the device doesn't know
        {"approximate_location": {"survey_id": "nope", "lat": 45.0, "lon": -122.0, "radius_m": 340}},
        {"public_places": {"3f9a1c2e-si": {"mode": "point", "lat": 45.0, "lon": -122.0, "radius_m": 50}}},
    ],
)
def test_sharing_check_flags_an_ignored_value(apps, block):
    share_with(apps, **block)
    check = sharing_check(apps)
    assert (check.status, check.detail, check.fix) == ("warn", IGNORED, REVIEW_LINK)


def test_sharing_check_does_not_flag_the_new_block(apps):
    area = {"survey_id": "3f9a1c2e-si", "lat": 45.0, "lon": -122.0, "radius_m": 340}
    place = {"mode": "block", "lat": 45.0, "lon": -122.0, "radius_m": 50}
    share_with(apps, approximate_location=area, public_places={"3f9a1c2e-si": place})
    assert sharing_check(apps).status == "ok"


@pytest.mark.parametrize("value", ["a block", ["a", "list"], 7, True])
def test_sharing_check_flags_a_block_that_is_not_a_mapping(apps, value):
    apps.edit_config_yml(lambda data: data.update(sharing=value))
    check = sharing_check(apps)
    assert (check.status, check.detail) == ("warn", IGNORED)


@pytest.mark.parametrize("value", [None, {}])
def test_sharing_check_accepts_an_empty_block(apps, value):
    apps.edit_config_yml(lambda data: data.update(sharing=value))
    assert sharing_check(apps).status == "ok"


def test_sharing_check_adds_an_ignored_value_to_a_review(apps, state):
    from tm_control.modules.sharing.consents import Consents

    share_with(apps, OWN_HOST, location="yes")
    grant(state, OWN_HOST, "own-server")
    Consents(state).set_review_needed(True)
    assert sharing_check(apps, state).detail == f"{REVIEW} {IGNORED}"


@pytest.mark.parametrize("edit", [lambda data: data.pop("thingsboard"), lambda data: data.pop("sharing", None)])
def test_sharing_check_when_nothing_is_set_is_ok(apps, edit):
    apps.edit_config_yml(edit)
    assert sharing_check(apps).detail == NOT_SHARING


def test_sharing_check_when_config_yml_is_missing_is_unknown(apps):
    apps.config_yml.unlink()
    check = sharing_check(apps)
    assert (check.status, check.fix) == ("unknown", None)
    assert check.detail == "config.yml is missing, so its sharing settings can't be checked."


def test_sharing_check_shows_no_host(apps, state):
    share_with(apps, OWN_HOST, location="maybe")
    grant(state, OWN_HOST, "own-server")
    for notice_version in (None, NOTICE):
        check = sharing_check(apps, state, notice_version)  # asserts that no host and no version is in the text
        assert check.status == "warn"


def test_the_token_link_goes_to_the_sharing_page(apps):
    apps.edit_config_yml(lambda data: data["thingsboard"].update(enabled=True, access_token="tb-placeholder-12"))
    check = thingsboard_check(apps)
    assert check.fix == Fix(kind="link", text="Set the token", href="/sharing#token")
    assert "Sharing page" in check.detail and "Device page" not in check.detail


# Frigate+


CORAL_PATH = "/config/model_cache/yolov9-s-relu6-tpumax_512_int8_edgetpu.tflite"  # the installer's, as rendered
SET_THE_KEY = Fix(kind="link", text="Set the key", href="/detection#frigate-plus")
CHOOSE_A_MODEL = Fix(kind="link", text="Choose a model", href="/detection#frigate-plus-model")


def frigate_config_file(apps, text: str):
    """Write Frigate's config.yml as the host has it."""
    path = apps.codedir / "frigate" / "config" / "config.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def with_model(apps, path: str):
    frigate_config_file(apps, f"mqtt:\n  enabled: true\nmodel:\n  path: {path}\ncameras: {{}}\n")


def cache_model(apps, model_id: str):
    """The two files Frigate downloads for a Frigate+ model, as copied to the device."""
    cache = apps.codedir / "frigate" / "config" / "model_cache"
    cache.mkdir(parents=True, exist_ok=True)
    (cache / model_id).write_bytes(b"synthetic model")
    (cache / f"{model_id}.json").write_text("{}")


def set_key(apps):
    apps.secrets.entered[FRIGATE_PLUS_API_KEY] = PLACEHOLDER_KEY


def safe_mode(apps):
    apps.edit_json(FRIGATE_CONFIG, lambda config: config.update(safe_mode=True))


def frigate_plus_check(apps, **preset):
    return config_group_with(apps, preset)["config.frigate_plus"]


def frigate_stopped(apps, journal, state: dict | None = None):
    """Frigate doesn't answer, its journal is `journal`, and its unit's values are `state` over those of a unit
    systemd is restarting."""
    apps.answers[FRIGATE_VERSION] = (None, None)
    values = {"ActiveState": "activating", "SubState": "auto-restart", "NRestarts": "3", "ActiveEnterTimestamp": "",
              "InvocationID": ""}
    return {units.SHOW_UNITS: {"frigate.service": values | (state or {})}, probes.FRIGATE_JOURNAL: journal}


def test_the_installers_model_comes_from_the_manifest(apps):
    set_key(apps)
    with_model(apps, CORAL_PATH)
    assert frigate_plus_check(apps).detail == warning_naming("the installer's model")
    context = apps.context()
    context.manifest = context.manifest.model_copy(update={"frigate": FrigateInfo(coral_model=None)})
    group = run_group(contracts.GROUP, context)
    assert {c.id: c for c in group.checks}["config.frigate_plus"].detail == warning_naming("a local model")


def test_frigate_plus_not_in_use_is_ok(apps):
    check = frigate_plus_check(apps)
    assert (check.status, check.detail, check.fix) == ("ok", "Frigate+ isn't in use.", None)
    with_model(apps, CORAL_PATH)
    assert frigate_plus_check(apps).detail == "Frigate+ isn't in use."


def warning_naming(which):
    return (
        "A Frigate+ key is set, so snapshots can be submitted from Frigate's Explore page, but Frigate runs "
        f"{which} rather than a Frigate+ model. Once a model is trained, use it by its ID on the Detection page, "
        "under Frigate+, pick it under Settings, System, Detectors and model in Frigate, or upload it on the Detection "
        "page and choose Use."
    )


def test_a_key_without_a_plus_model_is_a_warning_naming_the_installers_model(apps):
    set_key(apps)
    with_model(apps, CORAL_PATH)
    check = frigate_plus_check(apps)
    assert (check.status, check.detail, check.fix) == ("warn", warning_naming("the installer's model"), CHOOSE_A_MODEL)
    assert PLACEHOLDER_KEY not in check.detail


@pytest.mark.parametrize("text", ["cameras: {}\n", "model:\n  width: 320\ncameras: {}\n", 'model:\n  path: ""\n'],
                         ids=["no model section", "no path", "an empty path"])
def test_a_key_without_a_model_path_is_a_warning_naming_frigates_default_model(apps, text):
    """Hailo and CPU installs have no model section, so Frigate runs its built-in default."""
    set_key(apps)
    frigate_config_file(apps, text)
    check = frigate_plus_check(apps)
    assert (check.status, check.detail, check.fix) == ("warn", warning_naming("Frigate's default model"), CHOOSE_A_MODEL)


def test_a_key_with_a_local_model_is_a_warning_naming_a_local_model(apps):
    set_key(apps)
    with_model(apps, "/config/model_cache/my_yolo.onnx")
    check = frigate_plus_check(apps)
    assert (check.status, check.detail, check.fix) == ("warn", warning_naming("a local model"), CHOOSE_A_MODEL)


@pytest.mark.parametrize("path", ["plus://../x", "plus://", "plus://a b", f"plus://{'a' * 65}"])
def test_a_plus_model_with_a_bad_id_is_an_error(apps, path):
    set_key(apps)
    with_model(apps, f'"{path}"')
    check = frigate_plus_check(apps)
    assert (check.status, check.detail) == (
        "error",
        "model.path in Frigate's config names a Frigate+ model id with characters a model id can't have. Check the "
        "id in Frigate's configuration editor.",
    )


def test_a_plus_model_without_a_key_or_cached_files_is_an_error_with_a_link(apps):
    with_model(apps, f"plus://{MODEL_ID}")
    check = frigate_plus_check(apps)
    assert check.status == "error"
    assert check.detail == (
        f"Frigate's config names the Frigate+ model {MODEL_ID}, but no key is set and the model's files aren't on the "
        f"device, so Frigate can't download it. Set the key, or upload {MODEL_ID} and {MODEL_ID}.json on the Detection "
        "page."
    )
    assert check.fix == SET_THE_KEY


def test_one_cached_file_is_not_the_model(apps):
    with_model(apps, f"plus://{MODEL_ID}")
    cache_model(apps, MODEL_ID)
    (apps.codedir / "frigate" / "config" / "model_cache" / f"{MODEL_ID}.json").unlink()
    assert frigate_plus_check(apps).status == "error"
    assert not contracts.model_cached(apps.codedir, MODEL_ID)


def test_a_cached_plus_model_without_a_key_is_ok_and_says_so(apps):
    with_model(apps, f"plus://{MODEL_ID}")
    cache_model(apps, MODEL_ID)
    check = frigate_plus_check(apps)
    assert (check.status, check.detail) == (
        "ok",
        f"Frigate runs the Frigate+ model {MODEL_ID}. It was loaded from the files on the device; set a key to submit "
        "snapshots.",
    )


def test_a_plus_model_with_a_key_is_ok(apps):
    set_key(apps)
    with_model(apps, f"plus://{MODEL_ID}")
    check = frigate_plus_check(apps)
    assert (check.status, check.detail) == (
        "ok", f"Frigate runs the Frigate+ model {MODEL_ID}. Snapshots can be submitted.",
    )


def test_a_plus_model_frigate_rejected_for_the_detector_names_the_type(apps):
    set_key(apps)
    with_model(apps, f"plus://{MODEL_ID}")
    safe_mode(apps)
    check = frigate_plus_check(apps, **{probes.FRIGATE_JOURNAL: SAFE_MODE_LINES})
    assert (check.status, check.detail) == (
        "error",
        f"Frigate couldn't use the Frigate+ model {MODEL_ID} and started in safe mode, with no cameras: it isn't built "
        "for the edgetpu detector. Pick a model made for edgetpu in Frigate+, then set it in Frigate.",
    )


def test_a_plus_model_frigate_rejected_for_another_reason_quotes_the_message(apps):
    set_key(apps)
    with_model(apps, f"plus://{MODEL_ID}")
    safe_mode(apps)
    lines = validation_block("Value error, The model's labelmap couldn't be read")
    check = frigate_plus_check(apps, **{probes.FRIGATE_JOURNAL: lines})
    assert (check.status, check.detail) == (
        "error",
        f"Frigate couldn't use the model {MODEL_ID} and started in safe mode, with no cameras. Its log says: Value "
        "error, The model's labelmap couldn't be read.",
    )


def test_safe_mode_for_an_unrelated_reason_is_left_to_the_apps_check(apps):
    set_key(apps)
    with_model(apps, f"plus://{MODEL_ID}")
    safe_mode(apps)
    lines = validation_block("Value error, Camera picam_h265 has no zone named zone_far")
    unknown = (
        "unknown",
        f"Frigate's config names the Frigate+ model {MODEL_ID}, but Frigate is in safe mode for another reason; see "
        "the Frigate check under Apps.",
    )
    check = frigate_plus_check(apps, **{probes.FRIGATE_JOURNAL: lines})
    assert (check.status, check.detail) == unknown
    # Nor does it claim the model runs when the journal holds no message at all
    check = frigate_plus_check(apps, **{probes.FRIGATE_JOURNAL: []})
    assert (check.status, check.detail) == unknown


def test_a_refused_key_is_named_with_the_link_while_frigate_crash_loops(apps):
    """Bench A3: the unit is active between crashes, so the check can't gate on ActiveState."""
    set_key(apps)
    with_model(apps, f"plus://{MODEL_ID}")
    active = {"ActiveState": "active", "SubState": "running", "NRestarts": "3"}
    check = frigate_plus_check(apps, **frigate_stopped(apps, CRASH_LOOP_TAIL, active))
    assert check.status == "error" and check.fix == SET_THE_KEY
    assert check.detail == (
        f"Frigate isn't answering: Frigate+ gave Frigate no token for the key when Frigate fetched the model "
        f"{MODEL_ID}, as happens with a wrong key or when Frigate+ can't be reached. Its log's last error is: "
        f"{REFUSED_KEY_LINE}. To get Frigate running, {contracts.WAYS_OUT}."
    )


def test_a_cached_model_is_not_blamed_for_the_stop(apps):
    """With both files on the device, Frigate loads the model without asking Frigate+, so the fetch advice would
    point at the wrong place, even for a stale refused-key line."""
    set_key(apps)
    with_model(apps, f"plus://{MODEL_ID}")
    cache_model(apps, MODEL_ID)
    check = frigate_plus_check(apps, **frigate_stopped(apps, CRASH_LOOP_TAIL))
    assert check.status == "error" and check.fix is None
    assert check.detail == (
        f"Frigate isn't answering, and the last error in its log is: {REFUSED_KEY_LINE}. The Frigate+ model "
        f"{MODEL_ID} is on the device, so Frigate didn't stop fetching it; see the Frigate check under Apps."
    )


def test_another_exception_is_quoted_without_a_claim(apps):
    set_key(apps)
    with_model(apps, f"plus://{MODEL_ID}")
    check = frigate_plus_check(apps, **frigate_stopped(apps, crash_loop_tail(NO_KEY_LINE)))
    assert check.status == "error" and check.fix is None
    assert check.detail == (
        f"Frigate isn't answering, and the last error in its log is: {NO_KEY_LINE}. If it stopped while fetching "
        f"the Frigate+ model {MODEL_ID}, check that the device is online, then {contracts.WAYS_OUT}."
    )


def test_a_crash_loop_without_an_exception_line_is_unknown(apps):
    set_key(apps)
    with_model(apps, f"plus://{MODEL_ID}")
    check = frigate_plus_check(apps, **frigate_stopped(apps, CRASH_LOOP_TAIL[-3:]))  # systemd's lines only
    assert (check.status, check.detail) == (
        "unknown", f"Frigate isn't answering, so whether it loaded the Frigate+ model {MODEL_ID} is unknown.")


def test_frigate_starting_after_a_hand_restart_quotes_nothing(apps):
    """Active, no failure restarts, not answering yet: the journal probe reads this run, which has no traceback."""
    set_key(apps)
    with_model(apps, f"plus://{MODEL_ID}")
    starting = {"ActiveState": "active", "SubState": "running", "NRestarts": "0"}
    check = frigate_plus_check(apps, **frigate_stopped(apps, ["Starting Frigate (0.18.1-cf67f08)"], starting))
    assert check.status == "unknown"


@pytest.mark.parametrize("problem, text", [
    ("missing", None),
    ("invalid", "model: [unclosed\n"),
    ("invalid", "- a list\n"),
    ("unreadable", b"\xff\xfe\x00bad"),
])
def test_a_missing_or_invalid_frigate_config_is_unknown(apps, problem, text):
    set_key(apps)
    if isinstance(text, bytes):
        frigate_config_file(apps, "")
        (apps.codedir / "frigate" / "config" / "config.yml").write_bytes(text)
    elif text is None:
        (apps.codedir / "frigate" / "config" / "config.yml").unlink()
    else:
        frigate_config_file(apps, text)
    check = frigate_plus_check(apps)
    wording = {
        "missing": "Frigate's config.yml is missing",
        "unreadable": "Frigate's config.yml can't be read",
        "invalid": "Frigate's config.yml has a YAML error",
    }[problem]
    assert (check.status, check.detail) == (
        "unknown", f"{wording}, so its model and the Frigate+ key can't be compared.",
    )
    assert "unclosed" not in check.detail


def test_quoted_log_lines_never_hold_a_key(apps):
    """Review focus 4: a key-shaped string in a quoted log line is replaced before the line reaches the page."""
    set_key(apps)
    with_model(apps, f"plus://{MODEL_ID}")
    safe_mode(apps)
    lines = validation_block(f"Value error, model download refused for {PLACEHOLDER_KEY}")
    message_check = frigate_plus_check(apps, **{probes.FRIGATE_JOURNAL: lines})
    traceback = TRACEBACK_TAIL[:3] + [
        f"2026-11-04T10:00:00+0000 tm-test frigate[812]: Exception: bad key {PLACEHOLDER_KEY.upper()} or "
        f"{PLACEHOLDER_KEY}"
    ]
    apps.edit_json(FRIGATE_CONFIG, lambda config: config.update(safe_mode=False))
    traceback_check = frigate_plus_check(apps, **frigate_stopped(apps, traceback))
    for check in (message_check, traceback_check):
        assert check.status == "error"
        assert PLACEHOLDER_KEY not in check.detail and PLACEHOLDER_KEY.upper() not in check.detail
        assert "<key>" in check.detail
        assert "0123456789abcdef" not in check.detail.lower()


def test_a_long_quoted_line_is_cut_after_the_key_is_replaced(apps):
    line = "Message : " + "x" * 190 + PLACEHOLDER_KEY
    (message,) = apps_checks.validation_messages([line])
    assert message == "x" * 190 + "<key>"
    line = "Message : " + "y" * 150 + PLACEHOLDER_KEY + "z" * 100
    (message,) = apps_checks.validation_messages([line])
    assert len(message) == apps_checks.MESSAGE_MAX and message.endswith("…")
    assert "tmdev" not in message and "<key>" in message


def test_the_journal_probe_reads_the_current_run_when_frigate_runs_and_the_tail_when_it_doesnt(apps, monkeypatch):
    calls = []
    monkeypatch.setattr(systemd, "journal_lines",
                        lambda *args: calls.append(("lines", *args)) or ["Message : from this run"])
    monkeypatch.setattr(systemd, "journal_tail", lambda *args: calls.append(("tail", *args)) or None)
    running = {"ActiveState": "active", "SubState": "running", "ActiveEnterTimestamp": "@1700000000",
               "InvocationID": "abc", "NRestarts": "0"}
    answering = apps.answers[FRIGATE_VERSION]

    # Active, never restarted, and not answering yet (still starting): this run's own block
    apps.answers[FRIGATE_VERSION] = (None, None)
    context = apps.context()
    context.probes[units.SHOW_UNITS] = {"frigate.service": running}
    assert probes.frigate_journal(context) == ["Message : from this run"]
    assert probes.frigate_journal(context) == ["Message : from this run"]  # read once per report
    assert calls == [("lines", "frigate.service", "@1699999940", 400, "abc")]

    calls.clear()
    context = apps.context()
    context.probes[units.SHOW_UNITS] = {"frigate.service": dict(running, ActiveEnterTimestamp="", InvocationID="")}
    probes.frigate_journal(context)
    assert calls == [("lines", "frigate.service", "-1h", 400, None)]

    calls.clear()
    context = apps.context()
    context.probes[units.SHOW_UNITS] = {"frigate.service": dict(running, ActiveState="failed", SubState="failed")}
    assert probes.frigate_journal(context) == []  # the journal couldn't be read
    assert calls == [("tail", "frigate.service", 400)]

    # Active with failure restarts and not answering: a crash loop, whose last failed run is in the tail
    calls.clear()
    apps.answers[FRIGATE_VERSION] = (None, None)
    context = apps.context()
    context.probes[units.SHOW_UNITS] = {"frigate.service": dict(running, NRestarts="3")}
    context.probes[f"{units.AUTOMATIC_RESTARTS}.frigate.service"] = [
        AutomaticRestart("1", t) for t in (100.1, 110.1, 120.1)]
    probes.frigate_journal(context)
    assert calls == [("tail", "frigate.service", 400)]

    # Active, not answering yet, and the one restart systemd counted is Frigate's own after a Save & Restart (exit
    # 143): this run's own block, not the run before the save
    calls.clear()
    context = apps.context()
    context.probes[units.SHOW_UNITS] = {"frigate.service": dict(running, NRestarts="1")}
    context.probes[f"{units.AUTOMATIC_RESTARTS}.frigate.service"] = [AutomaticRestart("143", 100.1)]
    assert probes.frigate_journal(context) == ["Message : from this run"]
    assert calls == [("lines", "frigate.service", "@1699999940", 400, "abc")]

    # A crash loop that began with a Save & Restart: the last restart followed a failure, so the tail
    calls.clear()
    context = apps.context()
    context.probes[units.SHOW_UNITS] = {"frigate.service": dict(running, NRestarts="2")}
    context.probes[f"{units.AUTOMATIC_RESTARTS}.frigate.service"] = [
        AutomaticRestart("143", 100.1), AutomaticRestart("1", 200.1)]
    probes.frigate_journal(context)
    assert calls == [("tail", "frigate.service", 400)]

    # Frigate's own restart within RESTART_LOOP_SPACING of the one before it is a loop, not a save, so the run that
    # stopped is in the tail
    calls.clear()
    context = apps.context()
    context.probes[units.SHOW_UNITS] = {"frigate.service": dict(running, NRestarts="2")}
    context.probes[f"{units.AUTOMATIC_RESTARTS}.frigate.service"] = [
        AutomaticRestart("143", 100.1), AutomaticRestart("143", 140.1)]
    probes.frigate_journal(context)
    assert calls == [("tail", "frigate.service", 400)]

    # Restarted, not answering, and PID 1's journal can't tell what the restart followed: the tail, as before
    calls.clear()
    context = apps.context()
    context.probes[units.SHOW_UNITS] = {"frigate.service": dict(running, NRestarts="1")}
    context.probes[f"{units.AUTOMATIC_RESTARTS}.frigate.service"] = None
    probes.frigate_journal(context)
    assert calls == [("tail", "frigate.service", 400)]

    # Active with failure restarts but answering (safe mode after a Save & Restart): this run's own block
    calls.clear()
    apps.answers[FRIGATE_VERSION] = answering  # the fixture's original answer, saved before the first change
    context = apps.context()
    context.probes[units.SHOW_UNITS] = {"frigate.service": dict(running, NRestarts="1")}
    probes.frigate_journal(context)
    assert calls == [("lines", "frigate.service", "@1699999940", 400, "abc")]


def test_the_log_helpers():
    lines = SAFE_MODE_LINES + ["Message : second", "Message :   spaced   out  "]
    assert apps_checks.validation_messages(lines) == [DETECTOR_MESSAGE, "second", "spaced out"]
    assert apps_checks.validation_messages(["no messages here"]) == []
    assert apps_checks.traceback_last_line(TRACEBACK_TAIL) == 'Exception: {"message":"Unauthorized"}'
    assert apps_checks.traceback_last_line(["ValueError: first", "requests.exceptions.HTTPError: 401"]) == (
        "requests.exceptions.HTTPError: 401"
    )
    assert apps_checks.traceback_last_line(["Traceback (most recent call last):", "ErrorHandler: no"]) is None
    assert apps_checks.traceback_last_line(["Exception: bare"]) == "Exception: bare"
    assert apps_checks.REFUSED_KEY in REFUSED_KEY_LINE


def test_the_s6_timestamp_is_stripped_before_the_line_is_matched():
    """On a Pi, Frigate's supervisor stamps each line after journalctl's own prefix (bench A3)."""
    assert apps_checks.traceback_last_line(CRASH_LOOP_TAIL) == REFUSED_KEY_LINE
    assert apps_checks.traceback_last_line(crash_loop_tail(NO_KEY_LINE)) == NO_KEY_LINE
    # journal_lines gives MESSAGE fields: the s6 stamp alone
    assert apps_checks.traceback_last_line([f"2026-11-04 18:07:36.850573607  {NO_KEY_LINE}"]) == NO_KEY_LINE
    stamped_key = f"2026-11-04T18:07:36+0000 tm-test frigate[2201]: 2026-11-04 18:07:36.850573607  Exception: {PLACEHOLDER_KEY}"
    assert apps_checks.traceback_last_line([stamped_key]) == "Exception: <key>"


def test_a_date_inside_a_message_is_not_a_timestamp():
    line = "Exception: expired on 2026-11-04 18:07:36.850573607  at the server"
    # kept whole; redact only puts the line on one line, which closes up the double space
    assert apps_checks.traceback_last_line([line]) == "Exception: expired on 2026-11-04 18:07:36.850573607 at the server"
    # Nor is an ISO time followed by two words and a colon journalctl's prefix, unless it starts the line
    text = "Exception: token expired at 2026-11-04T10:00:00Z see docs: retry later"
    assert apps_checks.traceback_last_line([f"2026-11-04 18:07:36.850573607  {text}"]) == text


def test_a_podman_or_systemd_error_line_is_not_the_traceback():
    """podman prints a bare "Error: ..." when the unit stops a container that's gone; that isn't Frigate's exception."""
    podman = ('2026-11-04T10:00:02+0000 tm-test podman[901]: Error: no container with name or ID "frigate" found: no '
              "such container")
    assert apps_checks.traceback_last_line(TRACEBACK_TAIL + [podman]) == 'Exception: {"message":"Unauthorized"}'
    assert apps_checks.traceback_last_line([podman]) is None
    assert contracts.plus_model_id(f"plus://{MODEL_ID}") == MODEL_ID
    assert contracts.plus_model_id("plus://../x") is None
    assert contracts.plus_model_id(CORAL_PATH) is None


def test_an_orderly_exit_after_the_last_exception_quotes_nothing():
    """Frigate logs two tracebacks of its own while it stops for a Save & Restart (bench 2026-11-05); s6's exit line
    with code 0 follows them, so neither is why Frigate isn't answering. A crash's exit line has a nonzero code."""
    assert apps_checks.traceback_last_line(shutdown_lines()) is None  # the stopping run, while the unit is active
    assert apps_checks.traceback_last_line(shutdown_tail()) is None  # the tail, between the exit and the new run
    killed = "[INFO] Service Frigate exited with code 256 (by signal 15)"
    assert apps_checks.traceback_last_line(shutdown_lines(killed)) is None
    crashed = "[INFO] Service Frigate exited with code 1 (by signal 0)"
    assert apps_checks.traceback_last_line(shutdown_lines(crashed)) == SHUTDOWN_LAST_LINE
    # A run that crashed after the orderly exit of the one before it is quoted
    assert apps_checks.traceback_last_line(shutdown_tail() + CRASH_LOOP_TAIL) == REFUSED_KEY_LINE
    # Another service's exit line, or more than the line itself, doesn't end the search
    nginx = "[INFO] Service NGINX exited with code 0 (by signal 0)"
    assert apps_checks.traceback_last_line(["Exception: bare", nginx]) == "Exception: bare"
    assert apps_checks.traceback_last_line(["Exception: bare", f"{ORDERLY_EXIT_LINE} and more"]) == "Exception: bare"


def test_frigate_stopping_for_its_own_restart_is_unknown(apps):
    """Decision 11: the unit is active while Frigate stops, and in auto-restart just after; neither quotes."""
    set_key(apps)
    with_model(apps, f"plus://{MODEL_ID}")
    stopping = {"ActiveState": "active", "SubState": "running", "NRestarts": "0"}
    unknown = ("unknown", f"Frigate isn't answering, so whether it loaded the Frigate+ model {MODEL_ID} is unknown.")
    check = frigate_plus_check(apps, **frigate_stopped(apps, shutdown_lines(), stopping))
    assert (check.status, check.detail) == unknown
    check = frigate_plus_check(apps, **frigate_stopped(apps, shutdown_tail()))
    assert (check.status, check.detail) == unknown


def test_a_zone_key_frigate_made_up_isnt_checked_or_quoted(apps):
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"]["picam_h265"]["zones"].update(
        {"zone_a6669b83": {"friendly_name": "Main St."}}
    ))
    assert config_group(apps)["config.zone_names"].status == "ok"
    add_zones(apps, "zone_1420_oak_st")
    detail = config_group(apps)["config.zone_names"].detail
    assert detail.startswith("1 zone name on camera picam_h265 looks like an address or a person's name.")
    assert "Main" not in detail and "a6669b83" not in detail


# The model's and the active profile's names, from the poster's last snapshot

MODEL_SENTENCE = "The running model's title looks like an address or a person's name. It is saved in the database."
FILE_SENTENCE = "The running model's file name looks like an address or a person's name. It is saved in the database."
PROFILE_SENTENCE = (
    "Frigate's active profile has a name that looks like an address or a person's name. It is saved in the database."
)
DETECTION_LINK = Fix(kind="link", text="Open the Detection page", href="/detection")


@pytest.mark.parametrize(
    "setup, status, detail, fix",
    [
        (None, "unknown", "The setup hasn't been read yet.", None),
        ({"gathered": False, "flagged": []}, "unknown", "The setup hasn't been read yet.", None),
        ({"gathered": False, "flagged": ["model_title"]}, "unknown", "The setup hasn't been read yet.", None),
        ({"gathered": True, "flagged": []}, "ok",
         "The running model's title and file name, and the active profile's name, don't look like an address or a "
         "person's name.",
         None),
        ({"gathered": True, "flagged": ["model_title"]}, "warn", MODEL_SENTENCE, DETECTION_LINK),
        ({"gathered": True, "flagged": ["model_file"]}, "warn", FILE_SENTENCE, DETECTION_LINK),
        ({"gathered": True, "flagged": ["profile"]}, "warn", PROFILE_SENTENCE, None),
        ({"gathered": True, "flagged": ["profile", "model_title"]}, "warn", f"{MODEL_SENTENCE} {PROFILE_SENTENCE}",
         DETECTION_LINK),
        ({"gathered": True, "flagged": ["model_title", "model_file", "profile"]}, "warn",
         f"{MODEL_SENTENCE} {FILE_SENTENCE} {PROFILE_SENTENCE}", DETECTION_LINK),
        ({"gathered": True, "flagged": ["profile", "model_file"]}, "warn", f"{FILE_SENTENCE} {PROFILE_SENTENCE}",
         DETECTION_LINK),
    ],
)
def test_setup_names_check(apps, setup, status, detail, fix):
    check = run_group(contracts.GROUP, apps.context(setup=setup)).checks
    (check,) = [c for c in check if c.id == "config.setup_names"]
    assert check.title == "Model and profile names"
    assert (check.status, check.detail, check.fix) == (status, detail, fix)


def test_no_check_quotes_a_name(apps):
    """The poster keeps only which facts were flagged, so a flagged title never reaches a check's detail."""
    from tm_control.modules.apps import checks as apps_module
    from tm_control.modules.setup_history.poster import Poster
    from tm_control.modules.setup_history.snapshot import Snapshot

    title, profile = "17 Maple Avenue Eastbound", "jane_doe_driveway"
    body = {"complete": True, "device": {"model_title": title}, "cameras": {"cam": {"profile": profile}}}
    poster = Poster(lambda: Snapshot(body, ("model_title", "profile")), lambda body: None)
    assert poster.run_once() is True
    context = apps.context(setup=poster.summary())
    details = [c.detail for c in run_group(contracts.GROUP, context).checks if c.id == "config.setup_names"]
    details += [c.detail for c in run_group(apps_module.GROUP, context).checks if c.id == "apps.setup_history"]
    assert len(details) == 2
    words = [word.lower() for word in (title + " " + profile.replace("_", " ")).split()]
    for detail in details:
        assert not any(word in detail.lower().replace("'", " ").split() for word in words)


# The Detection check (config.detection)

def detection_check(apps, reading, **detect):
    """config.detection with Node-RED's reading set (None: it can't say), and Frigate's detection per camera."""
    for name, on in detect.items():
        apps.edit_json(FRIGATE_CONFIG, lambda config, name=name, on=on: config["cameras"][name]["detect"].update(
            enabled=on))
    context = apps.context()
    context.probes["setup.counted"] = reading
    group = run_group(contracts.GROUP, context)
    return {check.id: check for check in group.checks}["config.detection"]


def two_cameras_a_and_b(apps):
    import copy

    def entries(data):
        data["sensors"]["cameras"] = {"a": {"enabled": True}, "b": {"enabled": True}}

    apps.edit_config_yml(entries)
    apps.edit_json(FRIGATE_CONFIG, lambda config: config.update(cameras={
        "a": config["cameras"]["picam_h265"], "b": copy.deepcopy(config["cameras"]["picam_h265"])}))


OFF_TODO = "Detection is off for picam_h265, so nothing is counted yet."
OFF_WARN = ("Detection is off for picam_h265, which counted here before, so counting has stopped. Turn Frigate "
            "detection back on.")


def test_detection_is_to_do_while_a_new_camera_has_it_off(apps):
    check = detection_check(apps, {"picam_h265": False}, picam_h265=False)
    assert (check.status, check.title, check.detail, check.fix) == (
        "todo", "Detection", OFF_TODO, contracts.CAMERAS_LINK)


def test_detection_is_a_warning_when_a_camera_that_counted_has_it_off(apps):
    check = detection_check(apps, {"picam_h265": True}, picam_h265=False)
    assert (check.status, check.detail, check.fix) == ("warn", OFF_WARN, contracts.CAMERAS_LINK)


def test_detection_is_a_warning_when_node_red_cannot_say(apps):
    check = detection_check(apps, None, picam_h265=False)
    assert (check.status, check.detail, check.fix) == ("warn", OFF_WARN, contracts.CAMERAS_LINK)


def test_detection_names_the_warning_first_then_the_to_do(apps):
    two_cameras_a_and_b(apps)
    check = detection_check(apps, {"a": True, "b": False}, a=False, b=False)
    assert (check.status, check.fix) == ("warn", contracts.CAMERAS_LINK)
    assert check.detail == (
        "Detection is off for a, which counted here before, so counting has stopped. Turn Frigate detection back on. "
        "Detection is off for b, so nothing is counted yet.")


def test_detection_lists_the_cameras_it_names(apps):
    two_cameras_a_and_b(apps)
    check = detection_check(apps, {"a": False, "b": False}, a=False, b=False)
    assert (check.status, check.detail) == ("todo", "Detection is off for a and b, so nothing is counted yet.")


def test_detection_to_do_when_no_camera_records(apps):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"]["picam_h265"].update(enabled=False))
    check = detection_check(apps, {})
    assert (check.status, check.fix, check.detail) == (
        "todo", contracts.CAMERAS_LINK,
        "No camera has both Frigate detection and Database capture on, so nothing is counted.")


def test_detection_is_ok_when_it_is_on(apps):
    for reading in ({"picam_h265": False}, {"picam_h265": True}, None):
        check = detection_check(apps, reading)
        assert (check.status, check.detail, check.fix) == ("ok", "Detection is on for picam_h265.", None)


def test_detection_asks_node_red_only_when_a_camera_is_off(apps):
    context = apps.context()
    group = run_group(contracts.GROUP, context)
    assert "setup.counted" not in context.probes
    assert {check.id: check for check in group.checks}["config.detection"].status == "ok"


def test_detection_is_unknown_when_frigate_does_not_answer(apps):
    apps.answers[FRIGATE_VERSION] = (None, None)
    check = detection_check(apps, {"picam_h265": True})
    assert (check.status, check.fix) == ("unknown", None)
    assert check.detail == "Frigate isn't answering, so detection can't be checked."


def test_detection_is_unknown_in_safe_mode(apps):
    safe_mode(apps)
    check = detection_check(apps, {"picam_h265": True})
    assert (check.status, check.fix) == ("unknown", None)
    assert check.detail == "Frigate is in safe mode, with no cameras, so detection can't be checked."


def test_detection_is_unknown_without_config_yml(apps):
    apps.config_yml.unlink()
    check = detection_check(apps, {})
    assert (check.status, check.detail) == ("unknown", "config.yml is missing, so detection can't be checked.")


# The Zones check's note (config.zones): to do until a recorded camera's zones change after its place was set up, or an
# administrator says they fit

ZONES_TODO = ("The zones of picam_h265 are as they were when this place was set up. Adjust them in Frigate to fit the "
              "street, or say on the Cameras page that they fit.")
ZONES_OK = ("Each enabled camera has zone_capture, zone_near, zone_far, and zone_radar, turned on. They were adjusted "
            "or confirmed for this place.")


def zones_check(apps, state, reading):
    """config.zones with the state store and Node-RED's reading set (None: it can't say)."""
    from tm_control.modules.apps import setup

    context = apps.context(state)
    context.probes[setup.COUNTED] = reading
    [check] = contracts.zones(context)
    return check


def move_a_corner(apps):
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"]["picam_h265"]["zones"]["zone_capture"].update(
        coordinates="0.11,0.12,0.53,0.14,0.55,0.56"))


def test_zones_are_to_do_while_a_new_camera_has_them_as_they_were(apps, state):
    check = zones_check(apps, state, {"picam_h265": False})
    assert (check.status, check.detail, check.fix) == ("todo", ZONES_TODO, contracts.CAMERAS_LINK)


def test_zones_of_a_camera_that_counted_under_an_earlier_version_are_done(apps, state):
    """Review focus 2: the first note of a camera in service starts as fitting."""
    check = zones_check(apps, state, {"picam_h265": True})
    assert (check.status, check.detail, check.fix) == ("ok", ZONES_OK, None)


def test_zones_wait_while_node_red_cant_say_whether_a_camera_with_no_note_counted(apps, state):
    """Review focus 1: flows from before this version answer 404; nothing reads done, and nothing is noted."""
    from tm_control.modules.location.setup_marks import ZoneNotes

    check = zones_check(apps, state, None)
    assert (check.status, check.fix) == ("unknown", None)
    assert check.detail == ("Node-RED didn't answer, so it isn't known yet whether the zones of picam_h265 were "
                            "adjusted for this place.")
    assert ZoneNotes(state).settle({"picam_h265": "any"}, None) == {"picam_h265": "pending"}  # no note was taken


def test_zones_moved_after_the_note_are_done(apps, state):
    assert zones_check(apps, state, {"picam_h265": False}).status == "todo"
    move_a_corner(apps)
    check = zones_check(apps, state, {"picam_h265": False})
    assert (check.status, check.detail, check.fix) == ("ok", ZONES_OK, None)


def test_zones_an_administrator_said_fit_are_done(apps, state):
    from tm_control.modules.cameras.zones import zones_hash
    from tm_control.modules.location.setup_marks import ZoneNotes

    assert zones_check(apps, state, {"picam_h265": False}).status == "todo"
    frigate = probes.frigate_config(apps.context())
    ZoneNotes(state).fit("picam_h265", zones_hash(frigate["cameras"]["picam_h265"]))
    check = zones_check(apps, state, {"picam_h265": False})
    assert (check.status, check.detail, check.fix) == ("ok", ZONES_OK, None)


def test_a_missing_zone_is_still_the_warning_with_a_note(apps, state):
    assert zones_check(apps, state, {"picam_h265": False}).status == "todo"
    apps.edit_json(FRIGATE_CONFIG, lambda config: config["cameras"]["picam_h265"]["zones"].pop("zone_far"))
    check = zones_check(apps, state, {"picam_h265": False})
    assert check.status == "warn"
    assert check.detail == (
        "Camera picam_h265 has no zone_far in Frigate; without zone_near and zone_far, events get a direction only "
        "from the radar. Draw the missing zones in Frigate, named exactly as listed."
    )
    assert check.fix == contracts.frigate_zones_link("picam_h265")


def test_zones_without_the_state_store_are_as_before(apps):
    context = apps.context()
    [check] = contracts.zones(context)
    assert (check.status, check.detail, check.fix) == (
        "ok", "Each enabled camera has zone_capture, zone_near, zone_far, and zone_radar, turned on.", None)
    assert "setup.counted" not in context.probes


def test_zones_with_no_camera_recorded_are_as_before(apps, state):
    apps.edit_config_yml(lambda data: data["sensors"]["cameras"]["picam_h265"].update(enabled=False))
    check = zones_check(apps, state, {"picam_h265": False})
    assert (check.status, check.detail) == (
        "ok", "Each enabled camera has zone_capture, zone_near, zone_far, and zone_radar, turned on.")


def test_zones_name_a_camera_by_its_key_and_frigates_name(apps, state):
    point_at(apps, NEUTRAL, "picam_h265")
    check = zones_check(apps, state, {NEUTRAL: False})
    assert check.status == "todo"
    assert check.detail.startswith(f"The zones of {NEUTRAL} (picam_h265) are as they were")
