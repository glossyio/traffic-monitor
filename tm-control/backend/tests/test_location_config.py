import shutil
from pathlib import Path

import pytest
import yaml

from tm_control.adapters.yamlfile import read_config
from tm_control.core import migrate
from tm_control.modules.location.config import (
    SHARING_KEYS,
    ConfigError,
    NodeRedConfig,
    PlaceArea,
    PublicPlace,
    RadarKeys,
    SharingBlock,
    Upload,
    read_deployment,
    sends_public_map,
    sharing_ignored,
    sharing_kind,
)
from tm_control.modules.location.mounting import Mounting
from tm_control.modules.location.places import SensorHeading

FIXTURE = Path(__file__).parent / "fixtures" / "node_red_config_ok.yml"
SURVEY = "3f9a1c2e-si"


@pytest.fixture
def path(tmp_path):
    target = tmp_path / "config.yml"
    shutil.copy(FIXTURE, target)
    return target


def backups(path):
    return list(path.parent.glob("config.yml.*.bak"))


def test_deployment_reads_the_fixture(path):
    deployment = NodeRedConfig(path).deployment()
    assert deployment.survey_id is None
    assert deployment.lat == 45.0
    assert deployment.lon == -122.0
    assert not deployment.survey_id_invalid


def test_deployment_normalises_quoted_and_upper_case_values(path):
    path.write_text(
        "deployment:\n    lat: '45.52252'\n    lon: '-122.6912'\n    survey_id: 3F9A1C2E-SI\n    database_precision: 2\n"
    )
    deployment = NodeRedConfig(path).deployment()
    assert deployment.lat == 45.52252
    assert deployment.lon == -122.6912
    assert deployment.survey_id == SURVEY


def test_deployment_flags_invalid_values(path):
    path.write_text("deployment:\n    survey_id: nope\n")
    deployment = NodeRedConfig(path).deployment()
    assert deployment.survey_id is None and deployment.survey_id_invalid


@pytest.mark.parametrize("value", ["'none'", "'1'", "1", "'x'"])
def test_a_database_precision_key_is_ignored(path, value):
    """Node-RED ignores the key now, so the deployment reads as it does without it, and the model has no precision."""
    path.write_text("deployment:\n    lat: 45.0\n    lon: -122.0\n    survey_id: 3f9a1c2e-si\n")
    without = NodeRedConfig(path).deployment()
    path.write_text(
        f"deployment:\n    lat: 45.0\n    lon: -122.0\n    survey_id: 3f9a1c2e-si\n    database_precision: {value}\n"
    )
    deployment = NodeRedConfig(path).deployment()
    assert deployment == without
    assert not any("precision" in field for field in type(deployment).model_fields)


def test_deployment_is_lenient_about_bad_coordinates(path):
    path.write_text("deployment:\n    lat: 123\n    lon: east\n")
    deployment = NodeRedConfig(path).deployment()
    assert deployment.lat is None
    assert deployment.lon is None


def test_deployment_without_a_block_is_the_defaults(path):
    path.write_text("sensors: {}\n")
    deployment = NodeRedConfig(path).deployment()
    assert (deployment.survey_id, deployment.lat, deployment.lon) == (None, None, None)
    assert not deployment.survey_id_invalid


def test_read_deployment_works_on_an_already_read_file(path):
    assert read_deployment(read_config(path)).lat == 45.0
    assert read_deployment(read_config(path.parent / "nope.yml")) is None


def test_sensors_lists_enabled_ones_with_the_copied_down_heading(path):
    config = NodeRedConfig(path)
    assert config.sensors() == [
        SensorHeading(sensor_type="cameras", sensor_name="picam_h265", heading_deg=0),
        SensorHeading(sensor_type="radars", sensor_name="TM_RADAR_SERIAL_PORT_00", heading_deg=0),
    ]
    config.set_sensor_heading("cameras", "picam_h265", 90)
    assert config.sensors()[0].heading_deg == 90


def test_sensors_reads_an_old_bearing_key(path):
    """A file not yet converted reads as Node-RED reads it: an old bearing is its point's centre, at the top level and
    in a sensor's own block, and a block with either key settles its own heading."""
    path.write_text(
        "deployment:\n    bearing: ' NE '\n"
        "sensors:\n    cameras:\n"
        "        a:\n            enabled: true\n"
        "        b:\n            enabled: true\n            deployment:\n                bearing: 'sw'\n"
        "        c:\n            enabled: true\n            deployment:\n                bearing: up\n"
        "        d:\n            enabled: true\n            deployment:\n                heading_deg: 100\n"
        "                bearing: 'n'\n"
        "        e:\n            enabled: true\n            deployment:\n                note: kept\n"
    )
    assert [(h.sensor_name, h.heading_deg) for h in NodeRedConfig(path).sensors()] == [
        ("a", 45), ("b", 225), ("c", None), ("d", 100), ("e", 45),
    ]


def test_a_blank_heading_adds_no_block_where_the_sensor_already_reads_blank(path):
    path.write_text("deployment:\n    heading_deg:\nsensors:\n    cameras:\n        cam:\n            enabled: true\n")
    config = NodeRedConfig(path)
    config.set_sensor_heading("cameras", "cam", None)
    assert config.save() is False
    assert "deployment" not in read_config(path).data["sensors"]["cameras"]["cam"]


def test_a_blank_heading_overrides_the_top_level_one_with_a_block_of_its_own(path):
    path.write_text(
        "deployment:\n    heading_deg: 0\nsensors:\n    cameras:\n        cam:\n            enabled: true\n"
    )
    config = NodeRedConfig(path)
    config.set_sensor_heading("cameras", "cam", None)
    assert config.save() is True
    assert read_config(path).data["sensors"]["cameras"]["cam"]["deployment"] == {"heading_deg": None}
    assert NodeRedConfig(path).sensors()[0].heading_deg is None


def test_a_blank_heading_is_written_into_a_block_the_sensor_has(path):
    path.write_text(
        "deployment:\n    heading_deg:\nsensors:\n    cameras:\n        cam:\n            enabled: true\n"
        "            deployment:\n                heading_deg: 90\n"
    )
    config = NodeRedConfig(path)
    config.set_sensor_heading("cameras", "cam", None)
    assert config.save() is True
    assert read_config(path).data["sensors"]["cameras"]["cam"]["deployment"] == {"heading_deg": None}
    assert "                heading_deg:\n" in path.read_text()


def test_a_heading_is_written_as_a_plain_number(path):
    config = NodeRedConfig(path)
    config.set_sensor_heading("cameras", "picam_h265", 0)
    config.set_sensor_heading("radars", "TM_RADAR_SERIAL_PORT_00", 359)
    config.save()
    text = path.read_text()
    assert "                heading_deg: 0\n" in text and "                heading_deg: 359\n" in text


@pytest.mark.parametrize("value", [-1, 360, 45.0, "45", "ne", True])
def test_set_sensor_heading_refuses_what_is_not_a_heading(path, value):
    config = NodeRedConfig(path)
    with pytest.raises(ValueError):
        config.set_sensor_heading("cameras", "picam_h265", value)


def test_setting_a_heading_removes_the_old_key(path):
    path.write_text(
        "sensors:\n    cameras:\n"
        "        a:\n            enabled: true\n            deployment:\n"
        "                bearing: 'n'  # the corner\n\n"
        "        b:\n            enabled: true\n            deployment:\n"
        "                heading_deg:\n                bearing: 'e'\n\n"
        "    radars:\n        r:\n            enabled: true\n"
    )
    config = NodeRedConfig(path)
    config.set_sensor_heading("cameras", "a", 200)
    config.set_sensor_heading("cameras", "b", None)
    config.save()
    text = path.read_text()
    assert "bearing" not in text
    assert "                heading_deg: 200  # the corner\n\n        b:\n" in text  # in its place, comment kept
    assert "                heading_deg:\n\n    radars:\n" in text  # the blank line before the next block stays
    assert [(h.sensor_name, h.heading_deg) for h in NodeRedConfig(path).sensors()] == [
        ("a", 200), ("b", None), ("r", None),
    ]


def test_sensor_heading_follows_the_engine_for_blank_and_invalid(path):
    path.write_text(
        "deployment:\n    heading_deg: 40.0\n"
        "sensors:\n    cameras:\n"
        "        a:\n            enabled: true\n"
        "        b:\n            enabled: true\n            deployment:\n                heading_deg:\n"
        "        c:\n            enabled: true\n            deployment:\n                heading_deg: 400\n"
        "        d:\n            enabled: true\n            deployment:\n                heading_deg: 'ne'\n"
    )
    assert [h.heading_deg for h in NodeRedConfig(path).sensors()] == [40, None, None, None]


def test_blank_headings_are_the_missing_and_empty_ones_not_the_invalid(path):
    path.write_text(
        "deployment:\n    heading_deg: ''\n"
        "sensors:\n    cameras:\n"
        "        a:\n            enabled: true\n"
        "        b:\n            enabled: true\n            deployment:\n                heading_deg:\n"
        "        c:\n            enabled: true\n            deployment:\n                heading_deg: 400\n"
        "        d:\n            enabled: true\n            deployment:\n                heading_deg: 90\n"
        "        e:\n            enabled: false\n"
        "        f:\n            enabled: true\n            deployment:\n                bearing: up\n"
        "        g:\n            enabled: true\n            deployment:\n                bearing: ''\n"
        "        h:\n            enabled: true\n            deployment:\n                bearing: 'w'\n"
        "        i:\n            enabled: true\n            deployment:\n                heading_deg:\n"
        "                bearing: up\n"
    )
    assert NodeRedConfig(path).blank_headings() == [("cameras", "a"), ("cameras", "b"), ("cameras", "g")]


def test_a_top_level_heading_that_is_not_one_makes_no_sensor_blank(path):
    path.write_text(
        "deployment:\n    heading_deg: 400\nsensors:\n    cameras:\n        a:\n            enabled: true\n"
    )
    assert NodeRedConfig(path).blank_headings() == []
    assert NodeRedConfig(path).sensors()[0].heading_deg is None


def test_set_place_writes_the_id_and_coordinates_and_keeps_comments(path):
    config = NodeRedConfig(path)
    config.set_place("3F9A1C2E-SI", 45.52252, -122.6912)
    assert config.save() is True
    text = path.read_text()
    assert "    # port: 8080" in text
    assert f"    survey_id: {SURVEY}\n\nsensors:" in text  # above the blank line that ended the block
    assert "    lat: 45.52252" in text and "    lon: -122.6912" in text
    deployment = NodeRedConfig(path).deployment()
    assert (deployment.survey_id, deployment.lat, deployment.lon) == (SURVEY, 45.52252, -122.6912)
    assert len(backups(path)) == 1


def test_set_place_keeps_the_templates_deployment_block_comments(path):
    path.write_text(
        "deployment:\n    lat: 45.0\n    lon: -122.0\n    heading_deg: 0\n"
        "    # a hand-written note\n"
        "    survey_id:  # names the place\n"
        "\nsensors: {}\n"
    )
    config = NodeRedConfig(path)
    config.set_place(SURVEY, 45.52252, -122.6912)
    config.save()
    text = path.read_text()
    assert "# a hand-written note" in text
    assert "# names the place" in text
    assert NodeRedConfig(path).deployment().survey_id == SURVEY


def test_set_place_keeps_a_comment_inside_the_deployment_block(path):
    path.write_text(path.read_text().replace("    heading_deg: 0\n", "    # keep me\n    heading_deg: 0\n", 1))
    config = NodeRedConfig(path)
    config.set_place(SURVEY, 45.52252, -122.6912)
    config.save()
    assert "    # keep me\n    heading_deg: 0" in path.read_text()


def test_set_place_with_no_location_writes_empty_coordinates(path):
    config = NodeRedConfig(path)
    config.set_place(SURVEY, None, None)
    config.save()
    text = path.read_text()
    assert "    lat:\n" in text and "    lon:\n" in text
    data = read_config(path).data
    assert data["deployment"]["lat"] is None and data["deployment"]["lon"] is None
    deployment = NodeRedConfig(path).deployment()
    assert (deployment.lat, deployment.lon) == (None, None)


def test_deploy_creates_missing_deployment_blocks(path):
    path.write_text(
        "thingsboard:\n    enabled: false\n    # port: 8080\n\n"
        "sensors:\n    cameras:\n        picam_h265:\n            enabled: true\n"
    )
    config = NodeRedConfig(path)
    config.set_place(SURVEY, 45.52252, -122.6912)
    config.set_sensor_heading("cameras", "picam_h265", 225)
    assert config.save() is True
    data = read_config(path).data
    assert data["deployment"]["survey_id"] == SURVEY
    assert data["deployment"]["lat"] == 45.52252
    assert data["sensors"]["cameras"]["picam_h265"]["deployment"] == {"heading_deg": 225}
    assert "    # port: 8080" in path.read_text()
    assert NodeRedConfig(path).sensors() == [
        SensorHeading(sensor_type="cameras", sensor_name="picam_h265", heading_deg=225)
    ]


def test_deploy_creates_a_deployment_block_in_a_file_without_thingsboard(path):
    path.write_text("sensors:\n    cameras:\n        cam:\n            enabled: true\n")
    config = NodeRedConfig(path)
    config.set_place(SURVEY, None, None)
    config.save()
    assert read_config(path).data["deployment"]["survey_id"] == SURVEY


def test_set_sensor_heading_refuses_an_unknown_sensor(path):
    config = NodeRedConfig(path)
    with pytest.raises(KeyError):
        config.set_sensor_heading("cameras", "nope", 0)
    with pytest.raises(KeyError):
        config.set_sensor_heading("radars", "picam_h265", 0)
    with pytest.raises(KeyError):
        config.set_sensor_heading("wheels", "picam_h265", 0)


def test_concurrent_edit_is_refused(path):
    config = NodeRedConfig(path)
    with path.open("a") as handle:
        handle.write("# edited by hand\n")
    config.set_place(SURVEY, 45.52252, -122.6912)
    with pytest.raises(ConfigError) as error:
        config.save()
    assert error.value.code == "changed"
    assert path.read_text().endswith("# edited by hand\n")
    assert SURVEY not in path.read_text()
    assert backups(path) == []


def test_unchanged_edits_write_nothing(path):
    config = NodeRedConfig(path)
    config.set_survey_id(SURVEY)
    assert config.save() is True
    assert len(backups(path)) == 1
    config.set_survey_id(SURVEY)
    assert config.save() is False
    assert len(backups(path)) == 1


def test_setting_what_is_already_there_writes_nothing(path):
    config = NodeRedConfig(path)
    config.set_place(None, 45.0, -122.0)
    config.set_sensor_heading("cameras", "picam_h265", 90)
    assert config.save() is True
    again = NodeRedConfig(path)
    again.set_sensor_heading("cameras", "picam_h265", 90)
    assert again.save() is False


def test_errors_carry_a_code_and_no_file_text(tmp_path):
    with pytest.raises(ConfigError) as missing:
        NodeRedConfig(tmp_path / "nope.yml")
    assert missing.value.code == "missing"
    bad = tmp_path / "bad.yml"
    bad.write_text("deployment: [unclosed\n  lat: 45.52252\n")
    with pytest.raises(ConfigError) as invalid:
        NodeRedConfig(bad)
    assert invalid.value.code == "invalid"
    assert "45.52252" not in str(invalid.value)
    notmap = tmp_path / "list.yml"
    notmap.write_text("- 45.52252\n")
    with pytest.raises(ConfigError) as wrong:
        NodeRedConfig(notmap)
    assert wrong.value.code == "invalid"
    assert "45.52252" not in str(wrong.value)


def test_new_blocks_keep_the_blank_lines_between_sections(path):
    path.write_text(
        "thingsboard:\n    enabled: false\n    # port: 8080\n\n"
        "sensors:\n    cameras:\n        cam:\n            enabled: true\n\n"
        "    radars:\n        r:\n            enabled: true\n"
    )
    config = NodeRedConfig(path)
    config.set_place(SURVEY, None, None)
    config.set_sensor_heading("cameras", "cam", 0)
    config.save()
    text = path.read_text()
    assert "    # port: 8080\n\ndeployment:\n" in text
    assert "database_precision" not in text
    assert "survey_id: 3f9a1c2e-si\n\nsensors:\n" in text
    assert "                heading_deg: 0\n\n    radars:\n" in text


def test_two_saves_back_to_back_both_succeed(path):
    first = NodeRedConfig(path)
    first.set_survey_id(SURVEY)
    assert first.save() is True
    second = NodeRedConfig(path)
    second.set_place(SURVEY, 45.52252, -122.6912)
    assert second.save() is True
    deployment = NodeRedConfig(path).deployment()
    assert (deployment.survey_id, deployment.lat) == (SURVEY, 45.52252)
    assert len(backups(path)) == 2


def test_set_survey_id_writes_only_the_id(path):
    """Reconcile names the place in the file and leaves the operator's coordinate text as it was, byte for byte."""
    path.write_text(path.read_text().replace("lat: 45.0\n    lon: -122.0\n", "lat: 45.00000\n    lon: '-122,0'\n", 1))
    before = path.read_text()
    config = NodeRedConfig(path)
    config.set_survey_id("3F9A1C2E-SI")
    assert config.save() is True
    after = path.read_text()
    assert after == before.replace("    heading_deg: 0\n", f"    heading_deg: 0\n    survey_id: {SURVEY}\n", 1)
    with pytest.raises(ValueError):
        config.set_survey_id("nope")


def test_survey_id_goes_after_an_old_bearing_in_a_file_not_yet_converted(path):
    path.write_text(path.read_text().replace("    heading_deg: 0\n", "    bearing: 'n'\n", 1))
    before = path.read_text()
    config = NodeRedConfig(path)
    config.set_survey_id(SURVEY)
    config.save()
    assert path.read_text() == before.replace("    bearing: 'n'\n", f"    bearing: 'n'\n    survey_id: {SURVEY}\n", 1)
    path.write_text(before)
    config = NodeRedConfig(path)
    config.set_place(SURVEY, 45.0, -122.0)
    config.save()
    assert path.read_text() == before.replace("    bearing: 'n'\n", f"    bearing: 'n'\n    survey_id: {SURVEY}\n", 1)


def test_set_survey_id_creates_a_missing_deployment_block(path):
    path.write_text("thingsboard:\n    enabled: false\n\nsensors: {}\n")
    config = NodeRedConfig(path)
    config.set_survey_id(SURVEY)
    config.save()
    assert read_config(path).data["deployment"] == {"survey_id": SURVEY}
    assert NodeRedConfig(path).deployment().survey_id == SURVEY


@pytest.mark.parametrize(
    "block, invalid",
    [
        ("lat: 45.0\n    lon: -122.0\n", False),
        ("lat: '45.52252'\n    lon: '-122.6912'\n", False),
        ("lat:\n    lon:\n", False),
        ("lat: ' '\n    lon: ''\n", False),  # blank either way
        ("lat: 45,0\n    lon: -122.0\n", True),  # a decimal comma: text, not a number
        ("lat: 123\n    lon: -122.0\n", True),  # out of range
        ("lat: 45.0\n    lon:\n", True),  # only one of the two
        ("lon: -122.0\n", True),
    ],
)
def test_coordinates_invalid_flags_a_pair_that_isnt_one(path, block, invalid):
    path.write_text(f"deployment:\n    {block}")
    assert NodeRedConfig(path).deployment().coordinates_invalid is invalid


# the thingsboard: and sharing: blocks

HOST = "tb.example.invalid"
OTHER_HOST = "other.example.invalid"
CHOSEN = SharingBlock(
    target="own", host=HOST, location="exact", rounded_rows=True, public_map=True, notice_version="own-server"
)
AREA = PlaceArea(survey_id=SURVEY, lat=45.5225, lon=-122.6925, radius_m=340)
DOCS_BLOCK = SharingBlock(
    target="maintainer", host=HOST, location="approximate", rounded_rows=True, approximate_location=AREA,
    public_map=False, public_places={}, notice_version="2026-12",
)
TWO_PLACES = DOCS_BLOCK.model_copy(update={
    "public_map": True,
    "public_places": {
        SURVEY: PublicPlace(mode="area", lat=45.5225, lon=-122.6925, radius_m=340),
        "a1b2c3d4-si": PublicPlace(mode="block", lat=45.0, lon=-122.0, radius_m=50),
    },
})
OFF_BLOCK = SharingBlock(target=None, host=None, location="approximate", rounded_rows=True, notice_version=None)


def between(text, first, second):
    """The text from the line `first` up to (not including) the line `second`."""
    start = text.index(first)
    return text[start:text.index(second, start)]


@pytest.mark.parametrize("block, expected", [
    ("enabled: 'true'\nhost: tb.example.invalid", {"enabled": False}),
    ("enabled: true\nhost: tb.example.invalid", {"enabled": True, "protocol": "https", "port": None}),
    ("enabled: true\nhost: '  tb.example.invalid  '\nprotocol: http\nport: 8080",
     {"host": HOST, "protocol": "http", "port": 8080}),
    ("enabled: true\nhost: https://tb.example.invalid", {"host": "https://" + HOST, "host_has_scheme": True}),
    ("enabled: true\nhost: HTTP://tb.example.invalid", {"host_has_scheme": True}),
    ("enabled: true\nhost: tb.example.invalid", {"host_has_scheme": False}),
    ("enabled: true\nhost: '   '", {"host": None, "host_has_scheme": False}),
    ("enabled: true\nhost: 42", {"host": None}),
    ("enabled: true\nhost: tb.example.invalid\nprotocol: ftp", {"protocol": "https"}),
    ("enabled: true\nhost: tb.example.invalid\nport: '8080'", {"port": 8080}),
    ("enabled: true\nhost: tb.example.invalid\nport: '  8080'", {"port": None}),
    ("enabled: true\nhost: tb.example.invalid\nport: '80a'", {"port": None}),
    ("enabled: true\nhost: tb.example.invalid\nport: '0'", {"port": None}),
    ("enabled: true\nhost: tb.example.invalid\nport: '65536'", {"port": None}),
    ("enabled: true\nhost: tb.example.invalid\nport: 70000", {"port": None}),
    ("enabled: true\nhost: tb.example.invalid\nport: true", {"port": None}),
    ("", {"enabled": False, "host": None, "protocol": "https", "port": None}),
], ids=["enabled-string", "defaults", "trimmed", "scheme-in-host", "scheme-in-any-case", "no-scheme", "blank-host",
        "number-host", "unknown-protocol", "quoted-port", "port-with-space", "port-with-letters", "quoted-port-zero",
        "quoted-port-out-of-range", "port-out-of-range", "boolean-port", "no-values"])
def test_upload_reads_the_block_leniently(tmp_path, block, expected):
    indented = "".join("    " + line + "\n" for line in block.splitlines())
    target = tmp_path / "config.yml"
    target.write_text("thingsboard:\n" + indented if block else "thingsboard:\n")
    upload = NodeRedConfig(target).upload()
    for name, value in expected.items():
        assert getattr(upload, name) == value, name


@pytest.mark.parametrize("protocol", ["http", "https", None])
@pytest.mark.parametrize("scheme, expected", [
    ("http://", "http"), ("HTTP://", "http"), ("https://", "https"), ("HTTPS://", "https"), ("", None),
])
def test_a_host_with_a_scheme_decides_the_protocol_as_node_red_builds_the_url(tmp_path, scheme, expected, protocol):
    """Node-RED keeps a host's own scheme and ignores `protocol` then; without one the protocol (https by default)."""
    target = tmp_path / "config.yml"
    lines = ["enabled: true", f"host: {scheme}tb.example.invalid"] + ([f"protocol: {protocol}"] if protocol else [])
    target.write_text("thingsboard:\n" + "".join(f"    {line}\n" for line in lines))
    upload = NodeRedConfig(target).upload()
    assert upload.host_has_scheme is (scheme != "")
    assert upload.protocol == (expected or protocol or "https")


def test_upload_without_a_block_is_off(tmp_path):
    target = tmp_path / "config.yml"
    target.write_text("deployment:\n    lat: 45.0\n")
    upload = NodeRedConfig(target).upload()
    assert upload.enabled is False and upload.host is None and upload.port is None


def test_set_upload_keeps_comments_and_writes_the_port_only_when_given(path):
    config = NodeRedConfig(path)
    config.set_upload(True, OTHER_HOST, "https", None)
    assert config.save() is True
    text = path.read_text()
    assert text.startswith(
        f"thingsboard:\n    enabled: true\n    host: {OTHER_HOST}\n    protocol: https\n    # port: 8080\n\ndeployment:"
    )
    assert "port" not in read_config(path).data["thingsboard"]

    config = NodeRedConfig(path)
    config.set_upload(True, OTHER_HOST, "http", 8080)
    config.save()
    text = path.read_text()
    assert f"    protocol: http\n    # port: 8080\n    port: 8080\n\ndeployment:" in text
    upload = NodeRedConfig(path).upload()
    assert (upload.host, upload.protocol, upload.port) == (OTHER_HOST, "http", 8080)

    config = NodeRedConfig(path)
    config.set_upload(False, OTHER_HOST, "http", None)
    config.save()
    text = path.read_text()
    assert "    enabled: false\n    host: other.example.invalid\n    protocol: http\n    # port: 8080\n\ndeployment:" in text
    assert len(backups(path)) >= 1


def test_set_upload_keeps_the_quoting_of_a_value_it_changes(path):
    path.write_text("thingsboard:\n    enabled: true\n    host: 'tb.example.invalid'  # the server\n    protocol: http\n")
    config = NodeRedConfig(path)
    config.set_upload(True, OTHER_HOST, "http", None)
    config.save()
    assert "    host: 'other.example.invalid' # the server\n" in path.read_text()  # ruamel keeps one space


def test_set_upload_creates_the_block_first_when_it_is_missing(path):
    path.write_text("deployment:\n    lat: 45.0\n    lon: -122.0\n")
    config = NodeRedConfig(path)
    config.set_upload(True, HOST, "https", 443)
    config.save()
    assert path.read_text().startswith("thingsboard:\n    enabled: true\n    host: tb.example.invalid\n")
    upload = NodeRedConfig(path).upload()
    assert (upload.enabled, upload.host, upload.protocol, upload.port) == (True, HOST, "https", 443)
    assert read_config(path).data["deployment"]["lat"] == 45.0


@pytest.mark.parametrize("protocol, port", [("ftp", None), ("http", 0), ("http", 65536), ("http", True)])
def test_set_upload_refuses_a_value_that_is_not_one(path, protocol, port):
    with pytest.raises(ValueError):
        NodeRedConfig(path).set_upload(True, HOST, protocol, port)


def test_sharing_block_is_none_without_the_key_and_all_off_for_a_non_mapping(path):
    assert NodeRedConfig(path).sharing_block() is None
    for text in ("sharing:\n", "sharing: []\n", "sharing: 3\n", "sharing: [maintainer]\n"):
        path.write_text(text)
        assert NodeRedConfig(path).sharing_block() == SharingBlock()


DOCS_RAW = {
    "target": "maintainer", "host": HOST, "location": "approximate", "rounded_rows": True,
    "approximate_location": {"survey_id": SURVEY, "lat": 45.5225, "lon": -122.6925, "radius_m": 340},
    "public_map": False, "public_places": {}, "notice_version": "2026-12",
}
GOOD_AREA = DOCS_RAW["approximate_location"]


def with_area(**changes):
    return SharingBlock(approximate_location=AREA.model_copy(update=changes))


GOOD_PLACE = {"mode": "block", "lat": 45.0, "lon": -122.0, "radius_m": 50}


@pytest.mark.parametrize("given, expected", [
    (DOCS_RAW, DOCS_BLOCK),
    ({"location": "none"}, SharingBlock(location="none")),
    ({"location": "exact"}, SharingBlock(location="exact")),
    ({"location": "Exact"}, SharingBlock()),
    ({"location": True}, SharingBlock()),
    ({"rounded_rows": "true"}, SharingBlock()),
    ({"rounded_rows": 1}, SharingBlock()),
    ({"public_map": 1}, SharingBlock()),
    ({"public_map": "true"}, SharingBlock()),
    ({"public_map": True}, SharingBlock(public_map=True)),
    ({"target": "everyone"}, SharingBlock()),
    ({"target": "maintainer"}, SharingBlock(target="maintainer")),
    ({"notice_version": 3}, SharingBlock()),
    ({"notice_version": ""}, SharingBlock()),
    ({"notice_version": "2026-11"}, SharingBlock(notice_version="2026-11")),
    ({"host": "HTTPS://TB.Example.invalid/"}, SharingBlock(host=HOST)),
    ({"host": 42}, SharingBlock()),
    ({"host": "   "}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"radius_m": 1}}, with_area(radius_m=1)),
    ({"approximate_location": GOOD_AREA | {"radius_m": 5000}}, with_area(radius_m=5000)),
    ({"approximate_location": GOOD_AREA | {"lat": 90, "lon": -180}}, with_area(lat=90, lon=-180)),
    ({"approximate_location": GOOD_AREA | {"radius_m": 0}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"radius_m": 5001}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"radius_m": 1.5}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"radius_m": 10**400}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"lat": 10**400}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"lon": float("nan")}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"radius_m": float("inf")}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"radius_m": "340"}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"radius_m": True}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"lat": 91}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"lon": 180.5}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"lat": "45.0"}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"lon": True}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"survey_id": "nope"}}, SharingBlock()),
    ({"approximate_location": GOOD_AREA | {"survey_id": "3F9A1C2E-si"}}, SharingBlock()),
    ({"approximate_location": {k: v for k, v in GOOD_AREA.items() if k != "lon"}}, SharingBlock()),
    ({"approximate_location": "somewhere"}, SharingBlock()),
    ({"public_places": {SURVEY: GOOD_PLACE | {"mode": "area"}}},
     SharingBlock(public_places={SURVEY: PublicPlace(mode="area", lat=45.0, lon=-122.0, radius_m=50)})),
    ({"public_places": {SURVEY: GOOD_PLACE}},
     SharingBlock(public_places={SURVEY: PublicPlace(mode="block", lat=45.0, lon=-122.0, radius_m=50)})),
    ({"public_places": {SURVEY: GOOD_PLACE | {"mode": "point"}}}, SharingBlock()),
    ({"public_places": {SURVEY: GOOD_PLACE | {"radius_m": 5001}}}, SharingBlock()),
    ({"public_places": {"nope": GOOD_PLACE}}, SharingBlock()),
    ({"public_places": {SURVEY: "here"}}, SharingBlock()),
    ({"public_places": [GOOD_PLACE]}, SharingBlock()),
    ({"public_places": {SURVEY: GOOD_PLACE | {"mode": "point"}, "a1b2c3d4-si": GOOD_PLACE}},
     SharingBlock(public_places={"a1b2c3d4-si": PublicPlace(mode="block", lat=45.0, lon=-122.0, radius_m=50)})),
])
def test_the_sharing_block_is_read_as_node_red_reads_it(path, given, expected):
    path.write_text(yaml.safe_dump({"sharing": given}))
    assert NodeRedConfig(path).sharing_block() == expected


def test_a_whole_number_written_with_a_point_is_a_whole_number(path):
    """YAML's 340.0 is the number 340 to Node-RED, which cannot tell the two apart."""
    path.write_text(
        "sharing:\n    approximate_location: {survey_id: 3f9a1c2e-si, lat: 45, lon: -122, radius_m: 340.0}\n"
    )
    area = NodeRedConfig(path).sharing_block().approximate_location
    assert area == PlaceArea(survey_id=SURVEY, lat=45, lon=-122, radius_m=340)
    assert type(area.radius_m) is int


def test_a_block_in_the_old_shape_reads_as_no_location(path):
    old = {"target": "maintainer", "host": HOST, "exact_location": True, "public_map": "rounded_point",
           "notice_version": "2026-11"}
    path.write_text(yaml.safe_dump({"sharing": old}))
    config = NodeRedConfig(path)
    block = config.sharing_block()
    assert (block.location, block.rounded_rows, block.public_map, block.public_places) == ("none", False, False, {})
    assert block.approximate_location is None
    assert block.target == "maintainer" and block.notice_version == "2026-11"
    assert sharing_ignored(read_config(path).data) is True


def test_the_eight_keys_are_item_five_in_order():
    assert SHARING_KEYS == (
        "target", "host", "location", "rounded_rows", "approximate_location", "public_map", "public_places",
        "notice_version",
    )


@pytest.mark.parametrize("given, ignored", [
    (DOCS_RAW, False),
    ({}, False),
    (None, False),
    ({"location": None, "rounded_rows": None, "approximate_location": None, "public_places": None}, False),
    ({"approximate_location": None, "public_places": {}}, False),
    ({"exact_location": False}, True),
    ({"unknown": 1}, True),
    ({"location": "Exact"}, True),
    ({"location": 3}, True),
    ({"rounded_rows": "true"}, True),
    ({"public_map": 1}, True),
    ({"public_map": "none"}, True),
    ({"approximate_location": GOOD_AREA | {"radius_m": 5001}}, True),
    ({"approximate_location": "here"}, True),
    ({"public_places": {SURVEY: GOOD_PLACE | {"mode": "point"}}}, True),
    ({"public_places": {SURVEY: GOOD_PLACE}}, False),
    ({"public_places": {SURVEY: GOOD_PLACE, "nope": GOOD_PLACE}}, True),
    ({"public_places": [GOOD_PLACE]}, True),
    ({"target": "everyone"}, True),
    ([], True),
])
def test_sharing_ignored_flags_what_the_device_does_not_read(given, ignored):
    assert sharing_ignored({"sharing": given}) is ignored


def test_sharing_ignored_is_false_without_a_block():
    assert sharing_ignored({}) is False


def test_set_sharing_creates_the_block_after_thingsboard_and_keeps_the_blank_lines(path):
    config = NodeRedConfig(path)
    config.set_sharing(CHOSEN)
    assert config.save() is True
    text = path.read_text()
    assert between(text, "thingsboard:", "deployment:") == (
        "thingsboard:\n    enabled: false\n    host: tb.example.invalid\n    protocol: http\n    # port: 8080\n"
        "\n"
        "sharing:\n"
        "    # Written by the control app's Sharing page. A choice made here isn't recorded: use the page.\n"
        "    target: own\n"
        "    host: tb.example.invalid\n"
        "    location: exact\n"
        "    rounded_rows: true\n"
        "    approximate_location:\n"
        "    public_map: true\n"
        "    public_places: {}\n"
        "    notice_version: 'own-server'\n"
        "\n"
    )
    assert NodeRedConfig(path).sharing_block() == CHOSEN


def test_set_sharing_writes_none_as_empty_keys(path):
    config = NodeRedConfig(path)
    config.set_sharing(SharingBlock())
    config.save()
    text = path.read_text()
    assert (
        "    target:\n    host:\n    location: none\n    rounded_rows: false\n    approximate_location:\n"
        "    public_map: false\n    public_places: {}\n    notice_version:\n\ndeployment:"
    ) in text
    assert read_config(path).data["sharing"] == {
        "target": None, "host": None, "location": "none", "rounded_rows": False, "approximate_location": None,
        "public_map": False, "public_places": {}, "notice_version": None,
    }
    assert NodeRedConfig(path).sharing_block() == SharingBlock()


def test_set_sharing_at_the_end_of_a_file_without_thingsboard(path):
    path.write_text("deployment:\n    lat: 45.0\n    lon: -122.0\n\nsensors:\n    cameras:\n        cam:\n            enabled: true\n")
    config = NodeRedConfig(path)
    config.set_sharing(CHOSEN)
    config.save()
    data = read_config(path).data
    assert list(data) == ["deployment", "sensors", "sharing"]
    assert NodeRedConfig(path).sharing_block() == CHOSEN


def test_set_sharing_after_a_last_thingsboard_block_leaves_a_blank_line(path):
    path.write_text("deployment:\n    lat: 45.0\n\nthingsboard:\n    enabled: false\n")
    config = NodeRedConfig(path)
    config.set_sharing(CHOSEN)
    config.save()
    assert "thingsboard:\n    enabled: false\n\nsharing:\n" in path.read_text()
    assert NodeRedConfig(path).sharing_block() == CHOSEN
    path.write_text("thingsboard:\n    enabled: false\n")
    config = NodeRedConfig(path)
    config.set_sharing(CHOSEN)
    config.save()
    assert path.read_text().startswith("thingsboard:\n    enabled: false\n\nsharing:\n")


def test_set_sharing_fills_a_sharing_key_with_nothing_under_it(path):
    path.write_text(path.read_text().replace("deployment:", "sharing:\n\ndeployment:", 1))
    config = NodeRedConfig(path)
    config.set_sharing(CHOSEN)
    config.save()
    assert list(read_config(path).data)[:3] == ["thingsboard", "sharing", "deployment"]
    assert NodeRedConfig(path).sharing_block() == CHOSEN
    assert "notice_version: 'own-server'\n\ndeployment:" in path.read_text()


def test_set_sharing_twice_changes_only_values(path):
    first = NodeRedConfig(path)
    first.set_sharing(CHOSEN)
    first.save()
    written = path.read_text()

    again = NodeRedConfig(path)
    again.set_sharing(CHOSEN)
    assert again.save() is False
    assert path.read_text() == written

    change = NodeRedConfig(path)
    change.set_sharing(CHOSEN.model_copy(update={"location": "none", "public_map": False}))
    assert change.save() is True
    assert path.read_text() == written.replace("location: exact", "location: none").replace(
        "public_map: true", "public_map: false"
    )


@pytest.mark.parametrize("text", [
    "    location: exact\n",
    "    notice_version: old\n    target: maintainer\n",
    "    public_map: false\n    notice_version: old\n    location: none\n    host: x.example.invalid\n"
    "    target: own\n",
    "    notice_version: old\n    public_map: true  # kept\n    unknown: 1\n",
], ids=["partial", "shuffled-two", "reversed", "with-extra-key"])
def test_set_sharing_puts_the_keys_in_order_whatever_the_block_had(path, text):
    path.write_text("thingsboard:\n    enabled: false\n\nsharing:\n    # my note\n" + text + "\ndeployment:\n    lat: 45.0\n")
    config = NodeRedConfig(path)
    config.set_sharing(CHOSEN)
    assert config.save() is True
    loaded = read_config(path).data
    assert list(loaded["sharing"])[:8] == list(SHARING_KEYS)
    assert loaded["deployment"] == {"lat": 45.0}
    assert NodeRedConfig(path).sharing_block() == CHOSEN
    written = path.read_text()
    assert "    # my note\n    target:" in written
    assert "\n\ndeployment:\n" in written
    if "# kept" in text:
        assert any(line.startswith("    public_map: true") and "# kept" in line for line in written.splitlines())
    again = NodeRedConfig(path)
    again.set_sharing(CHOSEN)
    assert again.save() is False
    assert path.read_text() == written


@pytest.mark.parametrize("value", ["[]", "3", "[maintainer]", "{}", "yes"])
def test_set_sharing_replaces_a_value_that_is_not_a_mapping(path, value):
    path.write_text(f"thingsboard:\n    enabled: false\n\nsharing: {value}\n\ndeployment:\n    lat: 45.0\n")
    config = NodeRedConfig(path)
    config.set_sharing(CHOSEN)
    assert config.save() is True
    loaded = read_config(path).data
    assert list(loaded) == ["thingsboard", "sharing", "deployment"]
    assert list(loaded["sharing"]) == list(SHARING_KEYS)
    assert NodeRedConfig(path).sharing_block() == CHOSEN
    assert "notice_version: 'own-server'\n\ndeployment:\n" in path.read_text()


@pytest.mark.parametrize("value", ["[]", "3", "[a]", "yes"])
def test_set_upload_refuses_a_thingsboard_that_is_not_a_mapping(path, value):
    path.write_text(f"thingsboard: {value}\n")
    with pytest.raises(ConfigError) as wrong:
        NodeRedConfig(path).set_upload(True, HOST, "https", None)
    assert wrong.value.code == "invalid"


def test_set_sharing_keeps_a_comment_a_person_added(path):
    first = NodeRedConfig(path)
    first.set_sharing(CHOSEN)
    first.save()
    path.write_text(path.read_text().replace("public_map: true", "public_map: true  # on"))
    config = NodeRedConfig(path)
    config.set_sharing(CHOSEN.model_copy(update={"host": OTHER_HOST}))
    config.save()
    text = path.read_text()
    assert "    public_map: true  # on\n" in text
    assert f"    host: {OTHER_HOST}\n" in text


def upload(enabled=True, host=HOST, protocol="https"):
    return Upload(enabled=enabled, host=host, protocol=protocol, port=None, host_has_scheme=False)


def kind(block, **upload_values):
    return sharing_kind(upload(**upload_values), block)


@pytest.mark.parametrize("case, block, upload_values, expected", [
    ("off", CHOSEN, {"enabled": False}, "none"),
    ("exact", CHOSEN, {}, "exact"),
    ("exact, host as the file writes it", CHOSEN, {"host": "HTTPS://TB.Example.invalid/"}, "exact"),
    ("exact over http reads as the rows' own choice", CHOSEN, {"protocol": "http"}, "approximate"),
    ("exact over http with the rows emptied", CHOSEN.model_copy(update={"rounded_rows": False}),
     {"protocol": "http"}, "no_location"),
    ("approximate", DOCS_BLOCK, {}, "approximate"),
    ("approximate with the rows emptied (size 32)", DOCS_BLOCK.model_copy(update={"rounded_rows": False}), {},
     "approximate"),
    ("no location", SharingBlock(target="own", host=HOST, location="none"), {}, "no_location"),
    ("a location of none that says to round the rows (a hand edit: none empties them all the same)",
     SharingBlock(target="own", host=HOST, location="none", rounded_rows=True), {}, "no_location"),
    ("another host", CHOSEN, {"host": OTHER_HOST}, "approximate"),
    ("another host, no location", SharingBlock(host=HOST, location="none"), {"host": OTHER_HOST}, "approximate"),
    ("no host in the block", CHOSEN.model_copy(update={"host": None}), {}, "approximate"),
    ("no block", None, {}, "approximate"),
    ("a block in the old shape", SharingBlock(target="own", host=HOST), {}, "no_location"),
])
def test_sharing_kind_reads_as_the_gate_does(case, block, upload_values, expected):
    assert kind(block, **upload_values) == expected


def test_sharing_reads_the_saved_file_as_the_gate_does(path):
    def make(enabled, upload_host, block):
        config = NodeRedConfig(path)
        config.set_upload(enabled, upload_host, "https", None)
        config.set_sharing(block)
        config.save()
        return NodeRedConfig(path).sharing()

    assert make(False, HOST, CHOSEN) == "none"
    assert make(True, HOST, CHOSEN) == "exact"
    assert make(True, OTHER_HOST, CHOSEN) == "approximate"
    assert make(True, HOST, DOCS_BLOCK) == "approximate"
    assert make(True, "http://tb.example.invalid", CHOSEN) == "approximate"


def test_the_public_map_is_sent_for_any_server_the_choice_was_made_for(path):
    def make(enabled, upload_host, block):
        config = NodeRedConfig(path)
        config.set_upload(enabled, upload_host, "https", None)
        config.save()
        return sends_public_map(NodeRedConfig(path).upload(), block)

    assert make(True, HOST, CHOSEN) is True  # an own server too: the target no longer matters
    assert make(True, HOST, MAP) is True
    assert make(True, "HTTPS://TB.Example.invalid/", MAP) is True
    assert make(True, HOST, None) is False
    assert make(False, HOST, MAP) is False
    assert make(True, HOST, MAP.model_copy(update={"public_map": False})) is False
    assert make(True, HOST, MAP.model_copy(update={"target": None})) is True
    assert make(True, OTHER_HOST, MAP) is False  # chosen for another server
    assert make(True, HOST, MAP.model_copy(update={"host": None})) is False


MAP = CHOSEN.model_copy(update={"target": "maintainer", "location": "approximate"})


def test_the_sharing_kind_is_approximate_when_the_file_has_no_sharing_block(path):
    config = NodeRedConfig(path)
    config.set_upload(True, HOST, "https", None)
    config.save()
    assert NodeRedConfig(path).sharing() == "approximate"


def test_the_sharing_kind_of_a_file_whose_upload_is_on(path):
    assert NodeRedConfig(path).sharing() == "none"
    path.write_text(path.read_text().replace("enabled: false\n    host", "enabled: true\n    host", 1))
    assert NodeRedConfig(path).sharing() == "approximate"


def test_the_saved_file_loads_as_node_red_would(path):
    config = NodeRedConfig(path)
    config.set_upload(True, HOST, "https", None)
    config.set_sharing(CHOSEN)
    config.save()
    loaded = yaml.safe_load(path.read_text())
    assert loaded["sharing"] == {
        "target": "own",
        "host": HOST,
        "location": "exact",
        "rounded_rows": True,
        "approximate_location": None,
        "public_map": True,
        "public_places": {},
        "notice_version": "own-server",
    }
    assert loaded["thingsboard"]["enabled"] is True
    assert loaded["deployment"]["lat"] == 45.0


def test_set_sharing_writes_the_eight_keys_in_order(path):
    config = NodeRedConfig(path)
    config.set_sharing(DOCS_BLOCK)
    config.save()
    text = path.read_text()
    assert between(text, "sharing:", "deployment:") == (
        "sharing:\n"
        "    # Written by the control app's Sharing page. A choice made here isn't recorded: use the page.\n"
        "    target: maintainer\n"
        "    host: tb.example.invalid\n"
        "    location: approximate\n"
        "    rounded_rows: true\n"
        "    approximate_location: {survey_id: 3f9a1c2e-si, lat: 45.5225, lon: -122.6925, radius_m: 340}\n"
        "    public_map: false\n"
        "    public_places: {}\n"
        "    notice_version: '2026-12'\n"
        "\n"
    )
    assert list(read_config(path).data["sharing"]) == list(SHARING_KEYS)


def test_an_area_is_written_on_one_line(path):
    config = NodeRedConfig(path)
    config.set_sharing(DOCS_BLOCK)
    config.save()
    assert (
        "    approximate_location: {survey_id: 3f9a1c2e-si, lat: 45.5225, lon: -122.6925, radius_m: 340}\n"
        in path.read_text()
    )


def test_public_places_are_written_one_to_a_line(path):
    config = NodeRedConfig(path)
    config.set_sharing(TWO_PLACES)
    config.save()
    assert between(path.read_text(), "    public_places:", "    notice_version") == (
        "    public_places:\n"
        "        3f9a1c2e-si: {mode: area, lat: 45.5225, lon: -122.6925, radius_m: 340}\n"
        "        a1b2c3d4-si: {mode: block, lat: 45.0, lon: -122.0, radius_m: 50}\n"
    )


OLD_BLOCK = (
    "thingsboard:\n    enabled: false\n\nsharing:\n    # my note\n    target: maintainer  # the maintainer's\n"
    "    host: tb.example.invalid\n    exact_location: true  # old\n    public_map: rounded_point\n"
    "    notice_version: '2026-11'\n    extra: kept\n\ndeployment:\n    lat: 45.0\n"
)


def test_set_sharing_removes_the_old_exact_location_key_and_keeps_the_comments(path):
    path.write_text(OLD_BLOCK)
    config = NodeRedConfig(path)
    config.set_sharing(DOCS_BLOCK)
    assert config.save() is True
    written = path.read_text()
    loaded = read_config(path).data
    assert "exact_location" not in loaded["sharing"]
    assert "exact_location" not in written
    assert list(loaded["sharing"]) == [*SHARING_KEYS, "extra"]  # another unknown key stays, after the eight
    assert loaded["sharing"]["extra"] == "kept"
    assert "    # my note\n    target: maintainer  # the maintainer's\n" in written
    assert "    notice_version: '2026-12'\n" in written  # the quoting stays
    assert "\n\ndeployment:\n" in written
    assert NodeRedConfig(path).sharing_block() == DOCS_BLOCK
    assert sharing_ignored(loaded) is True  # the unknown key
    again = NodeRedConfig(path)
    again.set_sharing(DOCS_BLOCK)
    assert again.save() is False
    assert path.read_text() == written


def test_set_sharing_replaces_an_area_and_keeps_its_comment(path):
    first = NodeRedConfig(path)
    first.set_sharing(DOCS_BLOCK)
    first.save()
    path.write_text(path.read_text().replace("radius_m: 340}", "radius_m: 340}  # the area"))
    moved = DOCS_BLOCK.model_copy(update={"approximate_location": AREA.model_copy(update={"radius_m": 680})})
    config = NodeRedConfig(path)
    config.set_sharing(moved)
    assert config.save() is True
    assert "radius_m: 680}  # the area\n" in path.read_text()
    assert NodeRedConfig(path).sharing_block() == moved
    config = NodeRedConfig(path)
    config.set_sharing(DOCS_BLOCK.model_copy(update={"approximate_location": None}))
    config.save()
    assert NodeRedConfig(path).sharing_block().approximate_location is None


@pytest.mark.parametrize("block", [DOCS_BLOCK, OFF_BLOCK, TWO_PLACES, CHOSEN], ids=["docs", "off", "places", "exact"])
def test_set_sharing_round_trips(path, block):
    config = NodeRedConfig(path)
    config.set_sharing(block)
    config.save()
    assert NodeRedConfig(path).sharing_block() == block
    assert sharing_ignored(read_config(path).data) is False
    text = path.read_text()
    again = NodeRedConfig(path)
    again.set_sharing(block)
    assert again.save() is False
    assert path.read_text() == text
    # the places can go, and the area can come back
    other = NodeRedConfig(path)
    other.set_sharing(TWO_PLACES if block is not TWO_PLACES else DOCS_BLOCK)
    other.save()
    assert NodeRedConfig(path).sharing_block() == (TWO_PLACES if block is not TWO_PLACES else DOCS_BLOCK)


def mounting(name="picam_h265", sensor_type="cameras", **values):
    return Mounting(sensor_type=sensor_type, sensor_name=name, **values)


def test_mountings_reads_the_file_as_the_engine_does(path):
    """Each enabled sensor, in sensors()'s order, read by mounting.read: a good value rounded and kept, a refused one
    None, an old bearing its point's centre, a disabled sensor left out; `measured` is never in the file."""
    path.write_text(
        "sensors:\n    cameras:\n"
        "        a:\n            enabled: true\n            deployment:\n                heading_deg: 40\n"
        "                pitch_deg: 15.04\n                height_m: 3.666\n                view_distance_m: 13.66\n"
        "                mount: pole\n"
        "        b:\n            enabled: true\n            deployment:\n                heading_deg: 400\n"
        "                pitch_deg: 95\n                height_m: 0\n                view_distance_m: '12'\n"
        "                mount: Pole\n"
        "        c:\n            enabled: true\n            deployment:\n                bearing: ' NE '\n"
        "        d:\n            enabled: false\n            deployment:\n                height_m: 2\n"
        "    radars:\n        r:\n            enabled: true\n"
    )
    assert NodeRedConfig(path).mountings() == [
        mounting("a", heading_deg=40, pitch_deg=15.0, height_m=3.67, view_distance_m=13.66, mount="pole"),
        mounting("b"),
        mounting("c", heading_deg=45),
        mounting("r", "radars"),
    ]
    assert [(m.sensor_type, m.sensor_name) for m in NodeRedConfig(path).mountings()] == [
        (h.sensor_type, h.sensor_name) for h in NodeRedConfig(path).sensors()
    ]


def test_mountings_takes_a_key_from_the_top_level_block_when_the_sensor_has_none_of_its_own(path):
    """init config defaults copies the top-level deployment block down key by key: a sensor with no height_m of its own
    gets the top-level one, and a key of the sensor's own, even a blank one, wins."""
    path.write_text(
        "deployment:\n    heading_deg: 90\n    height_m: 3.0\n    pitch_deg: 20\n    mount: tripod\n"
        "sensors:\n    cameras:\n"
        "        plain:\n            enabled: true\n"
        "        own_height:\n            enabled: true\n            deployment:\n                height_m: 4.5\n"
        "        blank_height:\n            enabled: true\n            deployment:\n                height_m:\n"
        "        own_heading:\n            enabled: true\n            deployment:\n                heading_deg: 10\n"
    )
    assert NodeRedConfig(path).mountings() == [
        mounting("plain", heading_deg=90, height_m=3.0, pitch_deg=20.0, mount="tripod"),
        mounting("own_height", heading_deg=90, height_m=4.5, pitch_deg=20.0, mount="tripod"),
        mounting("blank_height", heading_deg=90, pitch_deg=20.0, mount="tripod"),
        mounting("own_heading", heading_deg=10, height_m=3.0, pitch_deg=20.0, mount="tripod"),
    ]


SENSOR_BLOCK = (
    "sensors:\n    cameras:\n        cam:\n            enabled: true\n            deployment:\n"
    "                heading_deg: 90  # facing the road\n                note: kept\n\n"
    "    radars:\n        r:\n            enabled: true\n"
)


def test_set_sensor_mounting_writes_the_keys_in_order_after_the_heading(path):
    path.write_text(SENSOR_BLOCK)
    config = NodeRedConfig(path)
    config.set_sensor_mounting("cameras", "cam", mounting(
        "cam", heading_deg=40, pitch_deg=15.0, height_m=3.66, view_distance_m=13.66, measured="pitch", mount="pole",
    ))
    assert config.save() is True
    assert path.read_text() == (
        "sensors:\n    cameras:\n        cam:\n            enabled: true\n            deployment:\n"
        "                heading_deg: 40  # facing the road\n                pitch_deg: 15.0\n"
        "                height_m: 3.66\n                view_distance_m: 13.66\n                mount: pole\n"
        "                note: kept\n\n"
        "    radars:\n        r:\n            enabled: true\n"
    )  # measured is the store's alone: the file holds the five
    assert NodeRedConfig(path).mountings()[0] == mounting(
        "cam", heading_deg=40, pitch_deg=15.0, height_m=3.66, view_distance_m=13.66, mount="pole",
    )


def test_set_sensor_mounting_keeps_comments_and_other_keys(path):
    """A round trip changes the bytes only in the sensor's own block."""
    path.write_text(
        "# the unit\nthingsboard:\n    enabled: false  # off\n\ndeployment:\n    lat: 45.0\n    lon: -122.0\n\n"
        + SENSOR_BLOCK
    )
    before = path.read_text()
    config = NodeRedConfig(path)
    config.set_sensor_mounting("cameras", "cam", mounting("cam", heading_deg=90, height_m=2.13, mount="tripod"))
    config.save()
    after = path.read_text()
    block = "            deployment:\n                heading_deg: 90  # facing the road\n"
    head, tail = before.split(block)
    assert after.startswith(head + block) and after.endswith("                note: kept\n\n    radars:\n"
                                                              "        r:\n            enabled: true\n")
    assert after[len(head + block):] == (
        "                height_m: 2.13\n                mount: tripod\n" + tail
    )


def test_a_none_value_removes_its_key(path):
    path.write_text(
        "sensors:\n    cameras:\n        cam:\n            enabled: true\n            deployment:\n"
        "                heading_deg: 90\n                pitch_deg: 15.0  # tilt\n                height_m: 3.66\n"
        "                view_distance_m: 13.66\n                mount: pole\n\n"
        "    radars:\n        r:\n            enabled: true\n"
    )
    config = NodeRedConfig(path)
    config.set_sensor_mounting("cameras", "cam", mounting("cam", heading_deg=90, height_m=3.66, mount=None))
    config.save()
    assert path.read_text() == (
        "sensors:\n    cameras:\n        cam:\n            enabled: true\n            deployment:\n"
        "                heading_deg: 90\n                height_m: 3.66\n\n"
        "    radars:\n        r:\n            enabled: true\n"
    )  # the blank line after the sensor stays where it was


def test_none_removes_the_four_and_keeps_the_heading(path):
    path.write_text(
        "sensors:\n    cameras:\n        cam:\n            enabled: true\n            deployment:\n"
        "                heading_deg: 90\n                pitch_deg: 15.0\n                height_m: 3.66\n"
        "                view_distance_m: 13.66\n                mount: pole\n"
    )
    config = NodeRedConfig(path)
    config.set_sensor_mounting("cameras", "cam", None)
    assert config.save() is True
    assert read_config(path).data["sensors"]["cameras"]["cam"]["deployment"] == {"heading_deg": 90}
    config = NodeRedConfig(path)
    config.set_sensor_mounting("cameras", "cam", None)  # nothing left to remove
    assert config.save() is False


def test_set_sensor_mounting_creates_the_deployment_block(path):
    config = NodeRedConfig(path)
    config.set_sensor_mounting("radars", "TM_RADAR_SERIAL_PORT_00", mounting(
        "TM_RADAR_SERIAL_PORT_00", "radars", heading_deg=270, height_m=2.13, mount="tripod",
    ))
    config.save()
    assert read_config(path).data["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["deployment"] == {
        "heading_deg": 270, "height_m": 2.13, "mount": "tripod",
    }
    # a mounting of values with no heading, over a top-level heading that reads blank, still gets its own block
    path.write_text("deployment:\n    heading_deg:\nsensors:\n    cameras:\n        cam:\n            enabled: true\n")
    config = NodeRedConfig(path)
    config.set_sensor_mounting("cameras", "cam", mounting("cam", height_m=3.66))
    config.save()
    assert read_config(path).data["sensors"]["cameras"]["cam"]["deployment"] == {"heading_deg": None, "height_m": 3.66}
    # nothing to say, nothing added
    path.write_text("deployment:\n    heading_deg:\nsensors:\n    cameras:\n        cam:\n            enabled: true\n")
    config = NodeRedConfig(path)
    config.set_sensor_mounting("cameras", "cam", mounting("cam"))
    config.set_sensor_mounting("cameras", "cam", None)
    assert config.save() is False


EIGHT = {
    "road_angle_deg": 20.0, "lane_distance_m": 4.5, "lane_width_m": 3.5, "lanes_inbound": 2, "lanes_outbound": 1,
    "turn_lane": True, "inbound_side": "near", "intersection": True,
}


def test_mountings_reads_the_eight_as_the_engine_does(path):
    """Each of the eight comes from the sensor's own block when that has the key (even blank), else the top-level
    block, as the five do; a block with nothing under it, or one that isn't a mapping, takes the top level's."""
    path.write_text(
        "deployment:\n    heading_deg: 90\n    road_angle_deg: 30\n    lane_width_m: 3.5\n    turn_lane: true\n"
        "    intersection: true\n    inbound_side: far\n"
        "sensors:\n    radars:\n"
        "        empty:\n            enabled: true\n            deployment:\n"
        "        own:\n            enabled: true\n            deployment:\n                road_angle_deg: 20.04\n"
        "                lane_distance_m: 4.5\n                lanes_inbound: 2.0\n                lanes_outbound: 4\n"
        "                turn_lane:\n                inbound_side: sideways\n"
        "        listed:\n            enabled: true\n            deployment: [1]\n"
        "    cameras:\n        cam:\n            enabled: true\n            deployment:\n"
        "                intersection:\n                road_angle_deg: 20\n"
    )
    found = {m.sensor_name: m for m in NodeRedConfig(path).mountings()}
    top = {"heading_deg": 90, "road_angle_deg": 30.0, "lane_width_m": 3.5, "turn_lane": True, "intersection": True,
           "inbound_side": "far"}
    assert found["empty"] == mounting("empty", "radars", **top)
    assert found["listed"] == mounting("listed", "radars", **top)
    assert found["own"] == mounting(
        "own", "radars", heading_deg=90, road_angle_deg=20.0, lane_distance_m=4.5, lane_width_m=3.5, lanes_inbound=2,
        intersection=True,
    )  # lanes_outbound 4 and a side that isn't one are none; a blank tick of its own is none, over the top level's
    assert found["cam"] == mounting("cam", heading_deg=90)  # a camera has the intersection tick and nothing else


def test_set_sensor_mounting_writes_the_eight_in_order_after_the_mount(path):
    path.write_text(
        "sensors:\n    radars:\n        r:\n            enabled: true\n            deployment:\n"
        "                heading_deg: 90  # facing the road\n                note: kept\n"
    )
    config = NodeRedConfig(path)
    config.set_sensor_mounting("radars", "r", mounting("r", "radars", heading_deg=90, height_m=2.13, mount="tripod",
                                                       **EIGHT))
    assert config.save() is True
    assert path.read_text() == (
        "sensors:\n    radars:\n        r:\n            enabled: true\n            deployment:\n"
        "                heading_deg: 90  # facing the road\n                height_m: 2.13\n"
        "                mount: tripod\n                road_angle_deg: 20.0\n                lane_distance_m: 4.5\n"
        "                lane_width_m: 3.5\n                lanes_inbound: 2\n                lanes_outbound: 1\n"
        "                turn_lane: true\n                inbound_side: near\n                intersection: true\n"
        "                note: kept\n"
    )
    assert NodeRedConfig(path).mountings()[0] == mounting("r", "radars", heading_deg=90, height_m=2.13, mount="tripod",
                                                          **EIGHT)
    again = NodeRedConfig(path)  # the same values again change nothing
    again.set_sensor_mounting("radars", "r", mounting("r", "radars", heading_deg=90, height_m=2.13, mount="tripod",
                                                      **EIGHT))
    assert again.save() is False


def test_the_eight_go_in_when_the_sensor_has_no_mount(path):
    path.write_text("sensors:\n    radars:\n        r:\n            enabled: true\n")
    config = NodeRedConfig(path)
    config.set_sensor_mounting("radars", "r", mounting("r", "radars", heading_deg=90, road_angle_deg=20.0))
    config.save()
    assert read_config(path).data["sensors"]["radars"]["r"]["deployment"] == {"heading_deg": 90, "road_angle_deg": 20.0}
    # a camera's tick alone, with no heading, still gets its block
    path.write_text("deployment:\n    heading_deg:\nsensors:\n    cameras:\n        cam:\n            enabled: true\n")
    config = NodeRedConfig(path)
    config.set_sensor_mounting("cameras", "cam", mounting("cam", intersection=True))
    config.save()
    assert read_config(path).data["sensors"]["cameras"]["cam"]["deployment"] == {
        "heading_deg": None, "intersection": True}


def test_a_none_removes_its_key(path):
    path.write_text(
        "sensors:\n    radars:\n        r:\n            enabled: true\n            deployment:\n"
        "                heading_deg: 90\n                height_m: 2.13\n                road_angle_deg: 20.0  # in\n"
        "                lane_distance_m: 4.5\n                turn_lane: true\n                inbound_side: near\n\n"
        "    cameras:\n        cam:\n            enabled: true\n"
    )
    config = NodeRedConfig(path)
    config.set_sensor_mounting("radars", "r", mounting("r", "radars", heading_deg=90, height_m=2.13,
                                                       road_angle_deg=20.0, lane_distance_m=4.5))
    config.save()
    assert path.read_text() == (
        "sensors:\n    radars:\n        r:\n            enabled: true\n            deployment:\n"
        "                heading_deg: 90\n                height_m: 2.13\n                road_angle_deg: 20.0  # in\n"
        "                lane_distance_m: 4.5\n\n"
        "    cameras:\n        cam:\n            enabled: true\n"
    )  # the blank line after the sensor stays where it was


def test_none_removes_the_eight_with_the_four(path):
    path.write_text(
        "sensors:\n    radars:\n        r:\n            enabled: true\n            deployment:\n"
        "                heading_deg: 90\n                height_m: 2.13\n                mount: tripod\n"
        + "".join(f"                {key}: {str(value).lower() if isinstance(value, bool) else value}\n"
                  for key, value in EIGHT.items())
    )
    config = NodeRedConfig(path)
    config.set_sensor_mounting("radars", "r", None)
    assert config.save() is True
    assert read_config(path).data["sensors"]["radars"]["r"]["deployment"] == {"heading_deg": 90}
    config = NodeRedConfig(path)
    config.set_sensor_mounting("radars", "r", None)
    assert config.save() is False


def test_a_file_from_before_reads_the_same_after_the_step(path, capsys):
    """A radar's street under the names from before, after tm-control migrate's street step, reads the counts and the
    side it held."""
    path.write_text(
        "sensors:\n    radars:\n        r:\n            enabled: true\n            deployment:\n"
        "                heading_deg: 90\n                lanes_toward: 2\n                lanes_away: 1\n"
        "                toward_side: far\n"
    )
    assert migrate.run_node_red_street(path) == 0
    capsys.readouterr()
    [found] = NodeRedConfig(path).mountings()
    assert (found.lanes_inbound, found.lanes_outbound, found.inbound_side) == (2, 1, "far")


RADARS = (
    "sensors:\n    radars:\n"
    "        TM_RADAR_SERIAL_PORT_00:\n            enabled: true  # in use\n"
    "            opt_api_commands_array: '[]'\n\n"
    "        TM_RADAR_SERIAL_PORT_01:\n            enabled: false\n            cosine_inbound_deg: 12.5\n"
    "            cosine_outbound_deg: 7\n"
    "        TM_RADAR_SERIAL_PORT_02:\n            enabled: true\n            cosine_inbound_deg: 'abc'\n"
)


def test_radar_cosines(path):
    """Every radar entry's pair, on or off, read as init config defaults reads them: a key that isn't a number from 0
    to 89 is 0."""
    path.write_text(RADARS + "        TM_RADAR_SERIAL_PORT_03: 5\n")
    assert NodeRedConfig(path).radar_cosines() == {
        "TM_RADAR_SERIAL_PORT_00": (0.0, 0.0), "TM_RADAR_SERIAL_PORT_01": (12.5, 7.0),
        "TM_RADAR_SERIAL_PORT_02": (0.0, 0.0), "TM_RADAR_SERIAL_PORT_03": (0.0, 0.0),
    }
    path.write_text("sensors:\n    cameras:\n        cam:\n            enabled: true\n")
    assert NodeRedConfig(path).radar_cosines() == {}


def test_set_radar_cosine_writes_the_keys_after_enabled(path):
    path.write_text(RADARS)
    config = NodeRedConfig(path)
    config.set_radar_cosine("TM_RADAR_SERIAL_PORT_00", 20.0, 10.5)
    assert config.save() is True
    assert path.read_text() == (
        "sensors:\n    radars:\n"
        "        TM_RADAR_SERIAL_PORT_00:\n            enabled: true  # in use\n"
        "            cosine_inbound_deg: 20.0\n            cosine_outbound_deg: 10.5\n"
        "            opt_api_commands_array: '[]'\n\n"
        "        TM_RADAR_SERIAL_PORT_01:\n            enabled: false\n            cosine_inbound_deg: 12.5\n"
        "            cosine_outbound_deg: 7\n"
        "        TM_RADAR_SERIAL_PORT_02:\n            enabled: true\n            cosine_inbound_deg: 'abc'\n"
    )
    assert read_config(path).data["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["cosine_inbound_deg"] == 20.0
    config = NodeRedConfig(path)  # a key that is there is replaced in place, and None removes one
    config.set_radar_cosine("TM_RADAR_SERIAL_PORT_01", 30.0, None)
    config.save()
    assert read_config(path).data["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_01"] == {
        "enabled": False, "cosine_inbound_deg": 30.0}
    config = NodeRedConfig(path)
    config.set_radar_cosine("TM_RADAR_SERIAL_PORT_00", 20.0, 10.5)  # what is there already
    assert config.save() is False


def test_a_zero_writes_no_new_key(path):
    path.write_text(RADARS)
    config = NodeRedConfig(path)
    config.set_radar_cosine("TM_RADAR_SERIAL_PORT_00", 0.0, 0)  # no keys: the file stays as it is
    assert config.save() is False
    config.set_radar_cosine("TM_RADAR_SERIAL_PORT_00", 0.0, 5.0)  # only the one with a value is added
    config.save()
    assert read_config(path).data["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"] == {
        "enabled": True, "cosine_outbound_deg": 5.0, "opt_api_commands_array": "[]"}
    config = NodeRedConfig(path)
    config.set_radar_cosine("TM_RADAR_SERIAL_PORT_01", 0.0, 0.0)  # a key that is there is written, 0 or not
    config.save()
    assert read_config(path).data["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_01"] == {
        "enabled": False, "cosine_inbound_deg": 0.0, "cosine_outbound_deg": 0.0}


def test_set_radar_cosine_keeps_comments_and_the_extra_commands(path):
    path.write_text(RADARS.replace("'[]'", "'[\"^/+30.0\\n\"]'  # by hand"))
    before = path.read_text()
    config = NodeRedConfig(path)
    config.set_radar_cosine("TM_RADAR_SERIAL_PORT_00", 20.0, 10.0)
    config.save()
    after = path.read_text()
    assert "enabled: true  # in use" in after and "# by hand" in after
    assert after == before.replace(
        "enabled: true  # in use\n", "enabled: true  # in use\n            cosine_inbound_deg: 20.0\n"
        "            cosine_outbound_deg: 10.0\n", 1)
    assert read_config(path).data["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["opt_api_commands_array"] == (
        '["^/+30.0\\n"]')


def test_set_radar_cosine_for_a_radar_not_in_the_file_is_a_key_error(path):
    config = NodeRedConfig(path)
    with pytest.raises(KeyError):
        config.set_radar_cosine("TM_RADAR_SERIAL_PORT_09", 20.0, 10.0)
    path.write_text("sensors:\n    cameras:\n        cam:\n            enabled: true\n")
    config = NodeRedConfig(path)
    with pytest.raises(KeyError):
        config.set_radar_cosine("TM_RADAR_SERIAL_PORT_00", 0.0, 0.0)
    assert config.save() is False


def test_set_sensor_mounting_for_a_sensor_not_in_the_file_is_a_key_error(path):
    config = NodeRedConfig(path)
    with pytest.raises(KeyError):
        config.set_sensor_mounting("cameras", "nope", mounting("nope", heading_deg=1))
    with pytest.raises(KeyError):
        config.set_sensor_mounting("cameras", "nope", None)
    with pytest.raises(KeyError):
        config.set_sensor_mounting("lidars", "picam_h265", None)
    assert config.save() is False


@pytest.mark.parametrize("block, expected", [
    ("    timezone: America/New_York\n", "America/New_York"),
    ("    timezone: '  Europe/Berlin '\n", "Europe/Berlin"),
    ("    timezone:\n", None),
    ("    timezone: ''\n", None),
    ("", None),
    ("    timezone: 5\n", None),
    ("    timezone: not a zone!\n", None),
    ("    timezone: '../../etc/passwd'\n", None),
    ("    timezone: a/b/c/d\n", None),
], ids=["name", "trimmed", "blank", "empty", "missing", "number", "words", "path", "four-parts"])
def test_deployment_reads_the_zone(path, block, expected):
    path.write_text(f"deployment:\n    lat: 45.0\n    lon: -122.0\n{block}")
    assert NodeRedConfig(path).deployment().timezone == expected


def test_deployment_without_a_block_has_no_zone(path):
    path.write_text("thingsboard:\n    enabled: false\n")
    assert NodeRedConfig(path).deployment().timezone is None


def test_set_timezone_writes_plain_text_after_the_survey_id(path):
    path.write_text(
        "deployment:\n    lat: 45.0\n    lon: -122.0\n    survey_id: 3f9a1c2e-si\n"
        "    heading_deg: 0\n"
    )
    config = NodeRedConfig(path)
    config.set_timezone("Asia/Tokyo")
    assert config.save() is True
    text = path.read_text()
    assert "    survey_id: 3f9a1c2e-si\n    timezone: Asia/Tokyo\n    heading_deg: 0\n" in text
    assert "'Asia/Tokyo'" not in text and '"Asia/Tokyo"' not in text
    assert NodeRedConfig(path).deployment().timezone == "Asia/Tokyo"
    assert read_config(path).data["deployment"]["timezone"] == "Asia/Tokyo"


def test_set_timezone_replaces_a_zone_in_place(path):
    path.write_text("deployment:\n    timezone: Asia/Tokyo  # kept\n    survey_id: 3f9a1c2e-si\n")
    config = NodeRedConfig(path)
    config.set_timezone("Europe/Berlin")
    config.save()
    text = path.read_text()
    assert text.startswith("deployment:\n    timezone: Europe/Berlin ") and "# kept\n    survey_id: 3f9a1c2e-si\n" in text
    assert NodeRedConfig(path).deployment().timezone == "Europe/Berlin"


def test_set_timezone_adds_a_missing_block(path):
    path.write_text("thingsboard:\n    enabled: false\n")
    config = NodeRedConfig(path)
    config.set_timezone("Asia/Tokyo")
    config.save()
    assert NodeRedConfig(path).deployment().timezone == "Asia/Tokyo"


def test_set_timezone_none_blanks_the_key(path):
    path.write_text("deployment:\n    lat: 45.0\n    lon: -122.0\n    timezone: Asia/Tokyo\n    heading_deg: 0\n")
    config = NodeRedConfig(path)
    config.set_timezone(None)
    assert config.save() is True
    assert "Asia/Tokyo" not in path.read_text()
    assert "    timezone:" in path.read_text()
    assert NodeRedConfig(path).deployment().timezone is None
    assert read_config(path).data["deployment"]["timezone"] is None


def test_set_timezone_none_adds_no_key(path):
    before = path.read_text()
    config = NodeRedConfig(path)
    config.set_timezone(None)
    assert config.save() is False
    assert path.read_text() == before
    assert "timezone" not in before


def test_set_timezone_none_adds_no_key_to_a_file_without_the_block(path):
    path.write_text("thingsboard:\n    enabled: false\n")
    config = NodeRedConfig(path)
    config.set_timezone(None)
    assert config.save() is False
    assert path.read_text() == "thingsboard:\n    enabled: false\n"


def test_set_timezone_keeps_the_files_comments(path):
    config = NodeRedConfig(path)
    config.set_timezone("Asia/Tokyo")
    config.save()
    text = path.read_text()
    assert "    # port: 8080" in text
    assert "    timezone: Asia/Tokyo\n\nsensors:" in text  # above the blank line that ended the block
    assert "sensors:\n    cameras:\n        picam_h265:" in text
    again = NodeRedConfig(path)
    again.set_timezone(None)
    again.save()
    assert "    # port: 8080" in path.read_text()


def test_set_timezone_to_what_is_there_writes_nothing(path):
    config = NodeRedConfig(path)
    config.set_timezone("Asia/Tokyo")
    config.save()
    again = NodeRedConfig(path)
    again.set_timezone("Asia/Tokyo")
    assert again.save() is False


@pytest.mark.parametrize("block, given, changed", [
    ("", "Asia/Tokyo", True),  # no key: it is added
    ("    timezone: Asia/Tokyo\n", "Asia/Tokyo", False),
    ("    timezone: Europe/Berlin\n", "Asia/Tokyo", True),
    ("    timezone:\n", "Asia/Tokyo", True),
    ("    timezone: 5\n", "Asia/Tokyo", True),  # the raw value is compared, not what read_zone makes of it
    ("    timezone: ''\n", "Asia/Tokyo", True),
    ('    timezone: " Asia/Tokyo "\n', "Asia/Tokyo", True),
    ('    timezone: "Asia/Tokyo"\n', "Asia/Tokyo", False),  # the same text, quoted
    ("", None, False),  # missing, nothing to blank
    ("    timezone:\n", None, False),  # blank already
    ("    timezone: ''\n", None, False),
    ("    timezone: Asia/Tokyo\n", None, True),
    ("    timezone: 5\n", None, True),
], ids=["add", "same", "other", "blank", "number", "empty", "spaces-quoted", "same-quoted", "none-missing",
        "none-blank", "none-empty", "none-blanks", "none-number"])
def test_set_timezone_answers_whether_the_value_changed(path, block, given, changed):
    path.write_text(f"deployment:\n    lat: 45.0\n    lon: -122.0\n{block}")
    before = path.read_text()
    config = NodeRedConfig(path)
    assert config.set_timezone(given) is changed
    assert config.save() is changed  # a False answer is a file the save leaves as it is
    assert (path.read_text() == before) is (not changed)
    assert not changed or NodeRedConfig(path).deployment().timezone == given


def test_set_timezone_answers_for_a_file_without_the_block(path):
    path.write_text("thingsboard:\n    enabled: false\n")
    config = NodeRedConfig(path)
    assert config.set_timezone(None) is False
    assert config.set_timezone("Asia/Tokyo") is True


def test_set_timezone_refuses_what_is_not_a_zone(path):
    config = NodeRedConfig(path)
    for value in ("not a zone!", "", "   "):
        with pytest.raises(ValueError):
            config.set_timezone(value)


# radar settings

LISTED = (
    "sensors:\n    radars:\n"
    "        TM_RADAR_SERIAL_PORT_00:\n            enabled: true  # in use\n"
    "            opt_api_commands_array:\n"
    "                - OL\n"
    "                - 'R>5'\n"
    "\n"
    "        TM_RADAR_SERIAL_PORT_01:\n            enabled: true\n"
)


def test_a_mounting_save_keeps_the_blank_line_after_a_radars_block_list(path):
    """A radar whose last key is a block list, a blank line, then another radar: a new deployment block goes after the
    list, and the blank line stays after the radar's last line."""
    path.write_text(LISTED)
    config = NodeRedConfig(path)
    config.set_sensor_mounting("radars", "TM_RADAR_SERIAL_PORT_00", mounting(
        "TM_RADAR_SERIAL_PORT_00", sensor_type="radars", heading_deg=90, pitch_deg=5.0))
    assert config.save() is True
    text = path.read_text()
    assert "                - 'R>5'\n            deployment:\n" in text
    assert "                pitch_deg: 5.0\n\n        TM_RADAR_SERIAL_PORT_01:" in text
    assert read_config(path).data["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["opt_api_commands_array"] == [
        "OL", "R>5"]


R0, R1 = "TM_RADAR_SERIAL_PORT_00", "TM_RADAR_SERIAL_PORT_01"


def radar_file(*lines, second="        TM_RADAR_SERIAL_PORT_01:\n            enabled: false\n"):
    """A file whose first radar has the given lines (each already indented 12) and a second one after a blank line."""
    return ("sensors:\n    radars:\n        TM_RADAR_SERIAL_PORT_00:\n"
            + "".join(f"            {line}\n" for line in lines) + "\n" + second)


def keys_of(path, name=R0):
    return NodeRedConfig(path).radar_settings()[name]


def test_radar_settings_reads_each_form_of_the_list(path):
    for value, commands, readable in [
        ("opt_api_commands_array:\n                - OL\n                - \"R>5\\n\"", ["OL", "R>5"], True),
        ("opt_api_commands_array: '[\"OL\", \"R>5\\n\"]'", ["OL", "R>5"], True),
        ("opt_api_commands_array: []", [], True),
        ("opt_api_commands_array: '[]'", [], True),
        ("opt_api_commands_array:", [], True),
        ("opt_api_commands_array: ''", [], True),
        ("", [], True),
        ("opt_api_commands_array:\n                - OL\n                - 5", [], False),
        ("opt_api_commands_array: '[\"OL\", 5]'", [], False),
        ("opt_api_commands_array: 'OL'", [], False),
        ("opt_api_commands_array: '   '", [], False),
        ("opt_api_commands_array: 7", [], False),
    ]:
        path.write_text(radar_file("enabled: true", value) if value else radar_file("enabled: true"))
        keys = keys_of(path)
        assert (keys.extra_commands, keys.commands_readable) == (commands, readable), value


def test_radar_settings_sets_each_entrys_own_ending_aside(path):
    path.write_text(radar_file("opt_api_commands_array: '[\"OL\\r\\n\", \"R>5\\n\", \"x\\r\"]'"))
    assert keys_of(path).extra_commands == ["OL", "R>5", "x"]


def test_radar_settings_reads_the_three_values_as_the_flows_do(path):
    path.write_text(radar_file("enabled: true", "speed_unit: kmph", "speed_min: 7", "magnitude_min: 30.0"))
    assert keys_of(path) == RadarKeys(True, "kmph", 7.0, 30, [], True)
    path.write_text(radar_file("enabled: yes please", "speed_unit: furlongs", "speed_min: -1", "magnitude_min: 2.5"))
    assert keys_of(path) == RadarKeys(False, "mph", None, None, [], True)  # bad is as blank
    path.write_text(radar_file("speed_unit:", "speed_min: ''", "magnitude_min: abc"))
    assert keys_of(path) == RadarKeys(False, "mph", None, None, [], True)
    path.write_text(radar_file("speed_min: 2.25", "magnitude_min: true", "speed_unit: MPH"))
    assert keys_of(path) == RadarKeys(False, "mph", 2.3, None, [], True)


def test_radar_settings_lists_every_radar_that_is_a_mapping_in_file_order(path):
    path.write_text(
        "sensors:\n    radars:\n        b:\n            enabled: false\n        c: 5\n"
        "        a:\n            enabled: true\n        d:\n")
    assert list(NodeRedConfig(path).radar_settings()) == ["b", "a"]
    path.write_text("sensors:\n    cameras:\n        cam:\n            enabled: true\n")
    assert NodeRedConfig(path).radar_settings() == {}


def test_set_radar_settings_adds_new_keys_after_the_last_of_enabled_and_the_cosines(path):
    path.write_text(radar_file(
        "enabled: true  # in use", "cosine_inbound_deg: 20.0", "cosine_outbound_deg: 10.0", "opt_api_commands_array: []"))
    config = NodeRedConfig(path)
    changed = config.set_radar_settings(R0, "kmph", 8.5, 25, [])
    assert changed == ["speed_unit", "speed_min", "magnitude_min"]
    assert config.save() is True
    assert path.read_text() == radar_file(
        "enabled: true  # in use", "cosine_inbound_deg: 20.0", "cosine_outbound_deg: 10.0", "speed_unit: kmph",
        "speed_min: 8.5", "magnitude_min: 25", "opt_api_commands_array: []")
    path.write_text(radar_file("enabled: true", "cosine_inbound_deg: 5.0"))  # only the inbound key
    config = NodeRedConfig(path)
    config.set_radar_settings(R0, "fps", 7, 20, [])
    config.save()
    assert path.read_text() == radar_file("enabled: true", "cosine_inbound_deg: 5.0", "speed_unit: fps", "speed_min: 7",
                                          "magnitude_min: 20")


def test_set_radar_settings_writes_a_whole_speed_as_a_whole_number(path):
    path.write_text(radar_file("enabled: true"))
    config = NodeRedConfig(path)
    config.set_radar_settings(R0, "mps", 2.0, 20, [])
    config.save()
    text = path.read_text()
    assert "speed_min: 2\n" in text and "magnitude_min: 20\n" in text
    assert "speed_min: 2.0" not in text


def test_a_blank_number_removes_its_key_and_mph_removes_the_unit(path):
    path.write_text(radar_file(
        "enabled: true", "speed_unit: kmph  # asked", "speed_min: 7", "magnitude_min: 30", "opt_api_commands_array: []"))
    config = NodeRedConfig(path)
    assert config.set_radar_settings(R0, "mph", None, None, []) == ["speed_unit", "speed_min", "magnitude_min"]
    assert config.save() is True
    assert path.read_text() == radar_file("enabled: true", "opt_api_commands_array: []")


def test_a_value_the_file_holds_is_left_alone_and_a_form_as_loaded_saves_nothing(path):
    path.write_text(radar_file(
        "enabled: true  # in use", "speed_unit: kmph  # asked", "speed_min: 7  # slow", "magnitude_min: 30.0",
        "opt_api_commands_array:\n                - OL\n                - 'R>5'"))
    before = path.read_text()
    keys = keys_of(path)
    config = NodeRedConfig(path)  # an int 7 in the file is 7.0 as read, and 30.0 is 30
    assert config.set_radar_settings(R0, keys.speed_unit, keys.speed_min, keys.magnitude_min, keys.extra_commands) == []
    assert config.save() is False
    assert path.read_text() == before and backups(path) == []


@pytest.mark.parametrize("lines", [
    ["enabled: true"],
    ["enabled: true", "speed_unit: mph", "speed_min:", "magnitude_min: ''"],
    ["enabled: true", "speed_unit: furlongs", "speed_min: abc"],
    ["enabled: true", "opt_api_commands_array: '[]'"],
    ["enabled: true", "opt_api_commands_array:"],
    ["enabled: true", "opt_api_commands_array: '[\"OL\\n\"]'"],
    ["enabled: true", "opt_api_commands_array: [\"OL\\n\"]"],
], ids=["bare", "explicit-mph-and-blanks", "bad-values-read-as-blank", "old-empty-string", "blank-list", "old-string-list",
        "list-with-an-ending"])
def test_a_form_as_loaded_saves_nothing_in_every_shape(path, lines):
    path.write_text(radar_file(*lines))
    keys = keys_of(path)
    config = NodeRedConfig(path)
    assert config.set_radar_settings(R0, keys.speed_unit, keys.speed_min, keys.magnitude_min, keys.extra_commands) == []
    assert config.save() is False
    assert backups(path) == []


def test_the_list_is_written_as_a_block_list_of_double_quoted_entries(path):
    path.write_text(radar_file("enabled: true"))
    config = NodeRedConfig(path)
    assert config.set_radar_settings(R0, "mph", None, None, ["#x", "- y", "R>5: a", "$P=x", 'say "hi"']) == [
        "extra_commands"]
    config.save()
    text = path.read_text()
    assert text == radar_file(
        "enabled: true", "opt_api_commands_array:", '    - "#x"', '    - "- y"',
        '    - "R>5: a"', '    - "$P=x"', '    - "say \\"hi\\""')
    assert keys_of(path).extra_commands == ["#x", "- y", "R>5: a", "$P=x", 'say "hi"']
    assert read_config(path).data["sensors"]["radars"][R0]["opt_api_commands_array"] == [
        "#x", "- y", "R>5: a", "$P=x", 'say "hi"']


def test_an_empty_list_is_written_as_brackets(path):
    path.write_text(radar_file("enabled: true", "opt_api_commands_array:\n                - OL"))
    config = NodeRedConfig(path)
    assert config.set_radar_settings(R0, "mph", None, None, []) == ["extra_commands"]
    config.save()
    assert path.read_text() == radar_file("enabled: true", "opt_api_commands_array: []")
    path.write_text(radar_file("enabled: true"))  # no key and nothing to say: no key
    config = NodeRedConfig(path)
    assert config.set_radar_settings(R0, "mph", None, None, []) == []
    assert config.save() is False


def test_an_old_string_list_becomes_a_yaml_list_on_the_first_save_that_changes_it(path):
    path.write_text(radar_file("enabled: true", "speed_min: 5", "opt_api_commands_array: '[\"OL\"]'  # old"))
    config = NodeRedConfig(path)
    assert config.set_radar_settings(R0, "mph", 5.0, None, ["OL", "R>9"]) == ["extra_commands"]
    config.save()
    text = path.read_text()
    assert 'opt_api_commands_array:' in text and '# old\n                - "OL"\n' in text  # the comment stays
    assert read_config(path).data["sensors"]["radars"][R0]["opt_api_commands_array"] == ["OL", "R>9"]
    assert keys_of(path).extra_commands == ["OL", "R>9"]


def test_a_changed_list_is_written_whole_from_the_entries_given_with_no_endings(path):
    path.write_text(radar_file("enabled: true", "opt_api_commands_array: '[\"OL\\n\", \"A!\"]'"))
    config = NodeRedConfig(path)
    config.set_radar_settings(R0, "mph", None, None, ["OL", "A!", "FV"])
    config.save()
    assert read_config(path).data["sensors"]["radars"][R0]["opt_api_commands_array"] == ["OL", "A!", "FV"]
    assert path.read_text() == radar_file(
        "enabled: true", "opt_api_commands_array:", '    - "OL"', '    - "A!"', '    - "FV"')


def test_an_unreadable_list_is_replaced_by_what_is_sent(path):
    path.write_text(radar_file("enabled: true", "opt_api_commands_array:\n                - OL\n                - 5"))
    assert keys_of(path).commands_readable is False
    config = NodeRedConfig(path)
    assert config.set_radar_settings(R0, "mph", None, None, []) == ["extra_commands"]
    config.save()
    assert keys_of(path).commands_readable is True


def test_set_radar_settings_keeps_comments_and_the_other_radars(path):
    path.write_text(
        "# top\nsensors:\n    radars:\n        # first\n        TM_RADAR_SERIAL_PORT_00:\n"
        "            enabled: true  # in use\n            speed_min: 7  # slow\n\n"
        "        # second\n        TM_RADAR_SERIAL_PORT_01:\n            enabled: false  # off\n"
        "            speed_min: 9\n            opt_api_commands_array: '[\"OL\"]'\n\n    cameras: {}\n")
    before = path.read_text()
    config = NodeRedConfig(path)
    assert config.set_radar_settings(R0, "kmph", 7.0, 20, ["OL"]) == ["speed_unit", "magnitude_min", "extra_commands"]
    config.save()
    after = path.read_text()
    assert after == before.replace(
        "            speed_min: 7  # slow\n",
        "            speed_unit: kmph\n            speed_min: 7  # slow\n            magnitude_min: 20\n"
        "            opt_api_commands_array:\n                - \"OL\"\n", 1)
    assert len(backups(path)) == 1


def test_set_radar_settings_on_a_radar_that_ends_in_a_block_list_keeps_the_blank_line(path):
    path.write_text(LISTED)
    config = NodeRedConfig(path)
    config.set_radar_settings(R0, "mph", 6.0, None, ["OL", "R>5"])
    config.save()
    assert path.read_text() == LISTED.replace(
        "            opt_api_commands_array:\n", "            speed_min: 6\n            opt_api_commands_array:\n", 1)
    config = NodeRedConfig(path)  # a longer list: the blank line stays after the last entry
    config.set_radar_settings(R0, "mph", 6.0, None, ["OL", "R>5", "FV"])
    config.save()
    text = path.read_text()
    assert '                - "FV"\n\n        TM_RADAR_SERIAL_PORT_01:' in text
    path.write_text(LISTED)  # a key added after the list ... the list is not last once a key goes after it
    config = NodeRedConfig(path)
    config.set_radar_settings(R0, "mph", None, 30, ["OL", "R>5"])
    config.save()
    assert read_config(path).data["sensors"]["radars"][R0]["magnitude_min"] == 30
    assert "\n\n        TM_RADAR_SERIAL_PORT_01:" in path.read_text()
    assert path.read_text().count("\n\n") == 1


def test_set_radar_settings_for_a_radar_not_in_the_file_is_a_key_error(path):
    path.write_text(radar_file("enabled: true", "c: 1").replace("c: 1", "speed_min: 3") + "        d: 5\n")
    config = NodeRedConfig(path)
    with pytest.raises(KeyError):
        config.set_radar_settings("TM_RADAR_SERIAL_PORT_09", "mph", None, None, [])
    with pytest.raises(KeyError):
        config.set_radar_settings("d", "mph", None, None, [])  # not a mapping
    path.write_text("sensors:\n    cameras:\n        cam:\n            enabled: true\n")
    config = NodeRedConfig(path)
    with pytest.raises(KeyError):
        config.set_radar_settings(R0, "mph", None, None, [])
    assert config.save() is False


MOUNTINGS_FILES = {
    "fixture": None,
    "top-level heading copied down": (
        "deployment:\n    heading_deg: 90\n    height_m: 3.0\n    road_angle_deg: 12.5\n"
        "sensors:\n    cameras:\n"
        "        plain:\n            enabled: true\n"
        "        own:\n            enabled: true\n            deployment:\n                heading_deg: 10\n"
        "        off:\n            enabled: false\n"
        "    radars:\n        r:\n            enabled: true\n            deployment:\n                height_m:\n"
        "    airquality_monitors:\n        aq:\n            enabled: true\n"
    ),
}


@pytest.mark.parametrize("name", list(MOUNTINGS_FILES))
def test_mountings_of_reads_a_parsed_file_as_the_class_does(path, name):
    from tm_control.modules.location.config import mountings_of

    text = MOUNTINGS_FILES[name]
    if text is not None:  # else the fixture the `path` fixture copied
        path.write_text(text)
    parsed = yaml.safe_load(path.read_text())
    found = mountings_of(parsed)
    assert found and found == NodeRedConfig(path).mountings()
