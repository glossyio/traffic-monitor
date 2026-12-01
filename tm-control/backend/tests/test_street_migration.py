"""tm-control migrate --node-red-street: Node-RED's start renames the street's three keys (lanes_toward, lanes_away,
toward_side) to lanes_inbound, lanes_outbound and inbound_side in every deployment block of config.yml, where they stand,
with their comments. Nothing printed holds a value."""

import os
import re
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from tm_control.core import migrate

RADAR = "TM_RADAR_SERIAL_PORT_00"
RADAR_PATH = f"sensors.radars.{RADAR}.deployment"
OLD = ("lanes_toward", "lanes_away", "toward_side")
NEW = ("lanes_inbound", "lanes_outbound", "inbound_side")
BLOCK = (
    "heading_deg: 180\n"
    "road_angle_deg: 20.0\n"
    "lane_distance_m: 2.7\n"
    "lane_width_m: 3.4\n"
    "lanes_toward: 2\n"
    "lanes_away: 1\n"
    "turn_lane: true\n"
    "toward_side: far\n"
)


def indented(text, spaces):
    return "".join(" " * spaces + line + "\n" for line in text.splitlines())


def radar_config(tmp_path, block=BLOCK, enabled="true"):
    """A config.yml with one radar whose own deployment block is the given text (four-space YAML)."""
    text = (
        "sensors:\n"
        "    radars:\n"
        f"        {RADAR}:\n"
        f"            enabled: {enabled}\n"
        "            deployment:\n" + indented(block, 16)
    )
    path = tmp_path / "config.yml"
    path.write_text(text)
    return path


def data(path):
    return YAML(typ="safe", pure=True).load(Path(path).read_text())


def radar_block(path):
    return data(path)["sensors"]["radars"][RADAR]["deployment"]


def output(capsys):
    captured = capsys.readouterr()
    return captured.out + captured.err


def backups(config):
    return list(config.parent.glob("config.yml.*.bak"))


def steps(old, new, path=RADAR_PATH):
    return f"{path}.{old} to {new}"


def test_a_radars_three_keys_are_renamed_where_they_stand(tmp_path, capsys):
    config = radar_config(tmp_path)
    assert migrate.run_node_red_street(config) == 0
    block = radar_block(config)
    assert list(block) == ["heading_deg", "road_angle_deg", "lane_distance_m", "lane_width_m",
                           "lanes_inbound", "lanes_outbound", "turn_lane", "inbound_side"]
    assert (block["lanes_inbound"], block["lanes_outbound"], block["inbound_side"]) == (2, 1, "far")
    (backup,) = backups(config)
    assert "lanes_toward" in backup.read_text()
    printed = output(capsys)
    for old, new in zip(OLD, NEW):
        assert f"renamed {steps(old, new)}" in printed
    assert printed.startswith(f"tm-control migrate: {config}: renamed ")


def test_a_comment_stays_on_its_line(tmp_path):
    block = ("# above the block\n"
             "lanes_toward: 2  # both northbound\n"
             "lanes_away: 1\n"
             "toward_side: far   # the far side\n"
             "# below the block\n")
    config = radar_config(tmp_path, block)
    assert migrate.run_node_red_street(config) == 0
    lines = config.read_text().splitlines()
    (first,) = [line for line in lines if line.strip().startswith("lanes_inbound")]
    assert first.strip().startswith("lanes_inbound: 2") and first.endswith("# both northbound")
    assert re.search(r"lanes_inbound: 2 {2,}# both", first)
    (last,) = [line for line in lines if line.strip().startswith("inbound_side")]
    assert re.search(r"inbound_side: far {2,}# the far side$", last)
    assert any(line.strip() == "# above the block" for line in lines)
    assert any(line.strip() == "# below the block" for line in lines)
    assert lines.index(first.rstrip()) < lines.index(last.rstrip())


def test_only_the_three_lines_change(tmp_path):
    config = radar_config(tmp_path)
    before = config.read_text().splitlines()
    assert migrate.run_node_red_street(config) == 0
    after = config.read_text().splitlines()
    assert len(before) == len(after)
    changed = [(b, a) for b, a in zip(before, after) if b != a]
    assert [b.strip() for b, _ in changed] == ["lanes_toward: 2", "lanes_away: 1", "toward_side: far"]
    assert [a.strip() for _, a in changed] == ["lanes_inbound: 2", "lanes_outbound: 1", "inbound_side: far"]


def test_the_top_level_block_and_every_sensor_are_renamed(tmp_path, capsys):
    one = indented("lanes_toward: 2\nlanes_away: 1\ntoward_side: near\n", 4)
    own = indented("lanes_toward: 3\nlanes_away: 2\ntoward_side: far\n", 12)
    text = (
        "deployment:\n" + one +
        "sensors:\n"
        "    cameras:\n"
        "        picam:\n"
        "            deployment:\n" + own.replace("            ", "                ") +
        "    radars:\n"
        f"        {RADAR}:\n"
        "            enabled: false\n"
        "            deployment:\n" + indented("lanes_toward: 4\n", 16) +
        "    air_quality:\n"
        "        aq0:\n"
        "            deployment:\n" + indented("toward_side: far\n", 16)
    )
    config = tmp_path / "config.yml"
    config.write_text(text)
    assert migrate.run_node_red_street(config) == 0
    saved = data(config)
    assert saved["deployment"] == {"lanes_inbound": 2, "lanes_outbound": 1, "inbound_side": "near"}
    assert saved["sensors"]["cameras"]["picam"]["deployment"] == {
        "lanes_inbound": 3, "lanes_outbound": 2, "inbound_side": "far"}
    assert saved["sensors"]["radars"][RADAR]["deployment"] == {"lanes_inbound": 4}
    assert saved["sensors"]["air_quality"]["aq0"]["deployment"] == {"inbound_side": "far"}
    printed = output(capsys)
    for path, old, new in (("deployment", "lanes_toward", "lanes_inbound"),
                           ("sensors.cameras.picam.deployment", "lanes_away", "lanes_outbound"),
                           (RADAR_PATH, "lanes_toward", "lanes_inbound"),
                           ("sensors.air_quality.aq0.deployment", "toward_side", "inbound_side")):
        assert f"renamed {steps(old, new, path)}" in printed
    assert not any(key in config.read_text() for key in OLD)


def test_a_file_with_none_of_the_old_keys_is_left_alone(tmp_path, capsys):
    config = radar_config(tmp_path, "heading_deg: 180\nlanes_inbound: 2\n")
    os.utime(config, (1_000_000, 1_000_000))
    before = config.read_bytes()
    assert migrate.run_node_red_street(config) == 0
    assert config.read_bytes() == before
    assert config.stat().st_mtime == 1_000_000
    assert backups(config) == []
    assert output(capsys) == f"tm-control migrate: {config}: up to date\n"


def test_a_second_run_changes_nothing(tmp_path, capsys):
    config = radar_config(tmp_path)
    assert migrate.run_node_red_street(config) == 0
    output(capsys)
    after_first = config.read_bytes()
    count = len(backups(config))
    assert migrate.run_node_red_street(config) == 0
    assert config.read_bytes() == after_first
    assert len(backups(config)) == count
    assert output(capsys) == f"tm-control migrate: {config}: up to date\n"


@pytest.mark.parametrize("blank", ["", " ''"])
def test_an_old_key_beside_a_blank_new_one_fills_it(tmp_path, capsys, blank):
    block = f"lanes_inbound:{blank}\nlanes_toward: 2\nturn_lane: true\n"
    config = radar_config(tmp_path, block)
    assert migrate.run_node_red_street(config) == 0
    saved = radar_block(config)
    assert list(saved) == ["lanes_inbound", "turn_lane"]
    assert saved["lanes_inbound"] == 2
    printed = output(capsys)
    assert f"moved {RADAR_PATH}.lanes_toward into the blank lanes_inbound" in printed
    assert "WARNING" not in printed


def test_a_filled_key_keeps_its_own_comment(tmp_path):
    block = "lanes_inbound:   # new\nlanes_toward: 2  # old\n# about the turn lane\nturn_lane: true\n"
    config = radar_config(tmp_path, block)
    assert migrate.run_node_red_street(config) == 0
    text = config.read_text()
    lines = text.splitlines()
    (filled,) = [line for line in lines if line.strip().startswith("lanes_inbound")]
    assert filled.strip().startswith("lanes_inbound: 2") and filled.endswith("# new")
    assert "# old" not in text
    (comment,) = [i for i, line in enumerate(lines) if line.strip() == "# about the turn lane"]
    assert lines[comment + 1].strip() == "turn_lane: true"


def test_a_blank_old_key_beside_a_blank_new_one_is_removed_quietly(tmp_path, capsys):
    config = radar_config(tmp_path, "lanes_inbound:\nlanes_toward:\nturn_lane: true\n")
    assert migrate.run_node_red_street(config) == 0
    saved = radar_block(config)
    assert list(saved) == ["lanes_inbound", "turn_lane"]
    assert saved["lanes_inbound"] is None
    printed = output(capsys)
    assert f"removed {RADAR_PATH}.lanes_toward, which sat beside lanes_inbound" in printed
    assert "WARNING" not in printed


def test_an_old_key_beside_the_same_value_is_removed_quietly(tmp_path, capsys):
    config = radar_config(tmp_path, "lanes_inbound: 2\nlanes_toward: 2\nturn_lane: true\n")
    assert migrate.run_node_red_street(config) == 0
    assert list(radar_block(config)) == ["lanes_inbound", "turn_lane"]
    printed = output(capsys)
    assert f"removed {RADAR_PATH}.lanes_toward, which sat beside lanes_inbound" in printed
    assert "WARNING" not in printed


@pytest.mark.parametrize("blank", ["", " ''"])
def test_a_blank_old_key_beside_a_set_new_one_is_removed_quietly(tmp_path, capsys, blank):
    config = radar_config(tmp_path, f"lanes_inbound: 2\nlanes_toward:{blank}\nturn_lane: true\n")
    assert migrate.run_node_red_street(config) == 0
    saved = radar_block(config)
    assert list(saved) == ["lanes_inbound", "turn_lane"] and saved["lanes_inbound"] == 2
    printed = output(capsys)
    assert f"removed {RADAR_PATH}.lanes_toward, which sat beside lanes_inbound" in printed
    assert "WARNING" not in printed


def test_two_different_values_keep_the_new_one_and_warn_by_path(tmp_path, capsys):
    config = radar_config(tmp_path, "toward_side: far\ninbound_side: near\n")
    assert migrate.run_node_red_street(config) == 0
    assert radar_block(config) == {"inbound_side": "near"}
    captured = capsys.readouterr()
    assert captured.err == (
        f"tm-control migrate: WARNING {config}: {RADAR_PATH}.toward_side held another value than inbound_side "
        "beside it; removed. The backup has it.\n"
    )
    for value in ("far", "near"):
        assert value not in (captured.out + captured.err).replace(str(config), "")
    (backup,) = backups(config)
    assert "toward_side: far" in backup.read_text()


def test_a_value_is_moved_as_it_is(tmp_path, capsys):
    block = "lanes_toward: 4\ntoward_side: left\nlanes_away: '2'\n"
    config = radar_config(tmp_path, block)
    assert migrate.run_node_red_street(config) == 0
    saved = radar_block(config)
    assert saved == {"lanes_inbound": 4, "inbound_side": "left", "lanes_outbound": "2"}
    assert isinstance(saved["lanes_outbound"], str)
    printed = re.sub(r"\(backup: [^)]*\)", "", output(capsys).replace(str(config), ""))
    assert "left" not in printed and "'2'" not in printed


def test_a_list_value_is_moved_as_it_is(tmp_path, capsys):
    config = radar_config(tmp_path, "lanes_toward: [1, 2]\n")
    assert migrate.run_node_red_street(config) == 0
    assert radar_block(config) == {"lanes_inbound": [1, 2]}


def test_a_moved_value_is_never_printed(tmp_path, capsys):
    config = radar_config(tmp_path, "lanes_inbound:\nlanes_toward: 4242\ntoward_side: leftmost\n")
    assert migrate.run_node_red_street(config, dry_run=True) == 0
    assert migrate.run_node_red_street(config) == 0
    printed = output(capsys).replace(str(config), "<config>")
    printed = re.sub(r"\(backup: [^)]*\)", "", printed)
    assert "4242" not in printed and "leftmost" not in printed


def test_blocks_that_are_not_mappings_are_skipped(tmp_path, capsys):
    config = tmp_path / "config.yml"
    config.write_text("deployment:\nsensors:\n")
    assert migrate.run_node_red_street(config) == 0
    assert output(capsys) == f"tm-control migrate: {config}: up to date\n"
    config.write_text("deployment:\n    lanes_toward\nsensors:\n    radars:\n        R0: just a string\n"
                      "        R1:\n            deployment:\n")
    assert migrate.run_node_red_street(config) == 0
    assert output(capsys) == f"tm-control migrate: {config}: up to date\n"


def test_a_dry_run_writes_nothing_and_says_what_it_would_do(tmp_path, capsys):
    config = radar_config(tmp_path, "lanes_inbound:\nlanes_toward: 2\nlanes_away: 1\ntoward_side: far\n"
                                    "inbound_side: far\n")
    before = config.read_text()
    assert migrate.run_node_red_street(config, dry_run=True) == 0
    assert config.read_text() == before and backups(config) == []
    assert output(capsys) == (
        f"tm-control migrate: {config}: would move {RADAR_PATH}.lanes_toward into the blank lanes_inbound, "
        f"rename {RADAR_PATH}.lanes_away to lanes_outbound, "
        f"remove {RADAR_PATH}.toward_side, which sat beside inbound_side\n"
    )


def test_a_missing_file_is_an_error(tmp_path, capsys):
    assert migrate.run_node_red_street(tmp_path / "missing.yml") == 1
    assert f"ERROR reading {tmp_path / 'missing.yml'}" in output(capsys)


def test_an_unforeseen_error_prints_its_kind_only(tmp_path, capsys, monkeypatch):
    config = radar_config(tmp_path)

    def explode(*args, **kwargs):
        raise RuntimeError("holds-the-value-4242")

    monkeypatch.setattr(migrate, "_street_changes", explode)
    assert migrate.run_node_red_street(config) == 1
    printed = output(capsys)
    assert "RuntimeError" in printed and "4242" not in printed
