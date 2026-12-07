"""tm-control migrate --node-red-radar-settings: Node-RED's start moves a hand-set R>, M>, or speed unit command out of
a radar's opt_api_commands_array into its typed key (speed_min, magnitude_min, speed_unit), so an old config.yml keeps
what its radar was sent. The printed lines and warnings name key paths, never a value or a command."""

import json
import re
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from tm_control.core import migrate

FIXTURES = Path(__file__).resolve().parent / "fixtures"
RADAR = "TM_RADAR_SERIAL_PORT_00"
DOTTED = f"sensors.radars.{RADAR}"
LIST_PATH = f"{DOTTED}.opt_api_commands_array"
EMPTY_LINE = "            opt_api_commands_array: '[]'\n"
YAML_KEY = "            opt_api_commands_array:\n"
AFTER_RADAR = "\n    airquality_monitors:\n"


def data(text):
    return YAML(typ="safe", pure=True).load(text)


def radar_of(path):
    return data(Path(path).read_text())["sensors"]["radars"][RADAR]


def output(capsys):
    captured = capsys.readouterr()
    return captured.out + captured.err


def printed_without_paths(capsys, config):
    """What was printed with the config's path and any backup's name taken out, so a check that a value isn't in it
    can't be failed by a temp directory's number or the backup's timestamp."""
    text = output(capsys).replace(str(config), "<config>")
    return re.sub(r"\(backup: [^)]*\)", "(backup: <name>)", text)


def warnings(text):
    return [line for line in text.splitlines() if "WARNING" in line]


def backups(config):
    return list(config.parent.glob("config.yml.*.bak"))


def yaml_lines(entries):
    """A block list's lines, each entry in double quotes (JSON's quoting is YAML's for these)."""
    return "".join(f"                - {json.dumps(entry)}\n" for entry in entries)


def new_lines(entries):
    """A block list's lines as the step writes a new list: plain where YAML allows it."""
    return "".join("                - " + (entry if re.fullmatch(r"[A-Za-z<>=]+", entry) else json.dumps(entry))
                   + "\n" for entry in entries)


def config_with(tmp_path, entries, enabled="true"):
    """A config.yml whose one radar holds this list of commands as a string (a Python list, written as the template
    does)."""
    text = (FIXTURES / "node_red_config_ok.yml").read_text()
    assert EMPTY_LINE in text
    line = "            opt_api_commands_array: '" + json.dumps(entries).replace("'", "''") + "'\n"
    text = text.replace(EMPTY_LINE, line)
    text = text.replace("            enabled: true\n            opt_api", f"            enabled: {enabled}\n            opt_api")
    path = tmp_path / "config.yml"
    path.write_text(text)
    assert json.loads(radar_of(path)["opt_api_commands_array"]) == entries
    return path


def config_with_yaml_list(tmp_path, entries):
    path = config_with(tmp_path, [])
    lines = YAML_KEY + yaml_lines(entries) if entries else "            opt_api_commands_array: []\n"
    path.write_text(path.read_text().replace(EMPTY_LINE, lines))
    assert radar_of(path)["opt_api_commands_array"] == entries
    return path


def with_keys(config, lines):
    """Put these lines (each a key under the radar) after its enabled key."""
    config.write_text(config.read_text().replace("            enabled: true\n            opt_api",
                                                 "            enabled: true\n" + lines + "            opt_api"))


def test_the_three_commands_move_into_their_keys_in_order(tmp_path, capsys):
    config = config_with(tmp_path, ["OL", "R>3\n", "M>30\n", "UK"])
    assert migrate.run_node_red_radar_settings(config) == 0
    assert radar_of(config) == {"enabled": True, "speed_unit": "kmph", "speed_min": 3, "magnitude_min": 30,
                                "opt_api_commands_array": ["OL"]}
    assert ("            enabled: true\n            speed_unit: kmph\n            speed_min: 3\n"
            "            magnitude_min: 30\n" + YAML_KEY + new_lines(["OL"]) + AFTER_RADAR) in config.read_text()
    assert len(backups(config)) == 1
    printed = printed_without_paths(capsys, config)
    for key, command in (("speed_unit", "the speed unit command"), ("speed_min", "the R> command"),
                         ("magnitude_min", "the M> command")):
        assert f"moved {command} in {LIST_PATH} into {DOTTED}.{key}" in printed
    assert "(backup: <name>)" in printed and warnings(printed) == []


def test_the_keys_go_after_the_cosine_keys(tmp_path):
    config = config_with(tmp_path, ["R>3\n"])
    with_keys(config, "            cosine_inbound_deg: 12.5\n            cosine_outbound_deg: 20.0\n")
    assert migrate.run_node_red_radar_settings(config) == 0
    assert ("            enabled: true\n            cosine_inbound_deg: 12.5\n            cosine_outbound_deg: 20.0\n"
            "            speed_min: 3\n            opt_api_commands_array: []\n" + AFTER_RADAR) in config.read_text()


def test_the_keys_go_after_the_last_of_the_three_in_the_file(tmp_path):
    config = config_with(tmp_path, ["M>30\n"])
    config.write_text(config.read_text().replace(
        "            enabled: true\n            opt_api",
        "            cosine_inbound_deg: 12.5\n            enabled: true\n            note: kept\n            opt_api"))
    assert migrate.run_node_red_radar_settings(config) == 0
    assert ("            cosine_inbound_deg: 12.5\n            enabled: true\n            magnitude_min: 30\n"
            "            note: kept\n") in config.read_text()


def test_the_keys_go_at_the_end_of_a_radar_with_none_of_the_three(tmp_path):
    """After the list, and the blank line that followed the list follows the keys."""
    config = config_with(tmp_path, ["OL", "R>3\n"])
    text = config.read_text()
    config.write_text(text.replace("            enabled: true\n            opt_api", "            opt_api"))
    assert migrate.run_node_red_radar_settings(config) == 0
    assert radar_of(config) == {"opt_api_commands_array": ["OL"], "speed_min": 3}
    assert (YAML_KEY + new_lines(["OL"]) + "            speed_min: 3\n" + AFTER_RADAR) in config.read_text()


def test_comments_and_the_blank_line_after_the_radar_stay_where_they_were(tmp_path):
    config = config_with(tmp_path, ["R>3\n", "OL"])
    text = config.read_text().replace(
        "            enabled: true\n            opt_api",
        "            enabled: true  # on\n            # the extra commands, sent after ours\n            opt_api")
    text = text.replace("'[\"R>3\\n\", \"OL\"]'\n", "'[\"R>3\\n\", \"OL\"]'  # a note\n")
    config.write_text(text)
    assert migrate.run_node_red_radar_settings(config) == 0
    after = re.sub(r": +# a note", ":  # a note", config.read_text())
    assert after == text.replace(
        "            enabled: true  # on\n            # the extra commands, sent after ours\n"
        "            opt_api_commands_array: '[\"R>3\\n\", \"OL\"]'  # a note\n",
        "            enabled: true  # on\n            speed_min: 3\n"
        "            # the extra commands, sent after ours\n"
        "            opt_api_commands_array:  # a note\n" + new_lines(["OL"]))


@pytest.mark.parametrize("entries, key, value, line", [
    (["R>2.24\n"], "speed_min", 2.2, "speed_min: 2.2"),
    (["R>0\n"], "speed_min", 0, "speed_min: 0"),
    (["R> 7.0"], "speed_min", 7, "speed_min: 7"),
    (["  R>5\r\n"], "speed_min", 5, "speed_min: 5"),
    (["M>0\n"], "magnitude_min", 0, "magnitude_min: 0"),
    (["M>65535"], "magnitude_min", 65535, "magnitude_min: 65535"),
    (["UC"], "speed_unit", "cmps", "speed_unit: cmps"),
    ([" UM \n"], "speed_unit", "mps", "speed_unit: mps"),
    (["UF"], "speed_unit", "fps", "speed_unit: fps"),
])
def test_each_value_is_written_as_its_key_reads_it(tmp_path, entries, key, value, line):
    config = config_with(tmp_path, entries)
    assert migrate.run_node_red_radar_settings(config) == 0
    radar = radar_of(config)
    assert radar[key] == value and type(radar[key]) is type(value)
    assert f"            {line}\n" in config.read_text()
    assert radar["opt_api_commands_array"] == []


def test_the_last_of_two_entries_counts(tmp_path):
    config = config_with(tmp_path, ["R>3\n", "OL", "R>9\n", "UK", "UM"])
    assert migrate.run_node_red_radar_settings(config) == 0
    radar = radar_of(config)
    assert radar["speed_min"] == 9 and radar["speed_unit"] == "mps"
    assert radar["opt_api_commands_array"] == ["OL"]


def test_an_entry_beside_a_set_key_is_removed_and_the_key_kept(tmp_path, capsys):
    config = config_with(tmp_path, ["R>3\n", "M>30\n", "UK"])
    with_keys(config, "            speed_unit: fps\n            speed_min: 7\n            magnitude_min: 40\n")
    assert migrate.run_node_red_radar_settings(config) == 0
    radar = radar_of(config)
    assert (radar["speed_unit"], radar["speed_min"], radar["magnitude_min"]) == ("fps", 7, 40)
    assert radar["opt_api_commands_array"] == []
    assert config.read_text().count("speed_min") == 1
    printed = printed_without_paths(capsys, config)
    assert f"removed the R> command from {LIST_PATH}, which sits beside {DOTTED}.speed_min" in printed
    assert f"removed the speed unit command from {LIST_PATH}, which sits beside {DOTTED}.speed_unit" in printed


def test_a_key_with_a_bad_value_counts_as_set(tmp_path, capsys):
    """The flows read the bad value as blank and say so by path; the step doesn't move an entry into it."""
    config = config_with(tmp_path, ["R>3\n", "OL"])
    with_keys(config, "            speed_min: fast\n")
    assert migrate.run_node_red_radar_settings(config) == 0
    assert radar_of(config)["speed_min"] == "fast" and radar_of(config)["opt_api_commands_array"] == ["OL"]
    assert "            speed_min: fast\n" in config.read_text() and config.read_text().count("speed_min") == 1
    printed = printed_without_paths(capsys, config)
    assert f"removed the R> command from {LIST_PATH}, which sits beside {DOTTED}.speed_min" in printed
    [backup] = backups(config)
    assert "R>3" in backup.read_text() and "fast" in backup.read_text()


def test_owned_entries_past_the_twentieth_are_moved_too(tmp_path):
    others = [f"X={number}" for number in range(21)]
    config = config_with(tmp_path, others + ["M>30\n"])
    assert migrate.run_node_red_radar_settings(config) == 0
    radar = radar_of(config)
    assert radar["magnitude_min"] == 30 and radar["opt_api_commands_array"] == others


def test_a_blank_key_that_is_there_takes_the_value_in_place(tmp_path):
    config = config_with(tmp_path, ["R>3\n", "UK"])
    with_keys(config, "            speed_min:\n            speed_unit: ''\n")
    assert migrate.run_node_red_radar_settings(config) == 0
    # a key keeps the quotes it had
    assert ("            enabled: true\n            speed_min: 3\n            speed_unit: 'kmph'\n"
            "            opt_api_commands_array: []\n") in config.read_text()
    assert radar_of(config)["speed_unit"] == "kmph"


def test_us_beside_a_blank_key_is_only_removed(tmp_path, capsys):
    config = config_with(tmp_path, ["US", "OL"])
    assert migrate.run_node_red_radar_settings(config) == 0
    radar = radar_of(config)
    assert "speed_unit" not in radar
    assert radar["opt_api_commands_array"] == ["OL"]
    assert f"removed the speed unit command from {LIST_PATH}, which adds nothing" in output(capsys)


def test_a_later_us_is_the_last_unit_and_leaves_no_key(tmp_path):
    config = config_with(tmp_path, ["UK", "US"])
    assert migrate.run_node_red_radar_settings(config) == 0
    radar = radar_of(config)
    assert "speed_unit" not in radar and radar["opt_api_commands_array"] == []


@pytest.mark.parametrize("entry", ["R>abc\n", "M>20.5\n", "R>10000.1\n", "M>-1", "R>", "R>1e2"])
def test_an_entry_that_does_not_read_is_left_with_a_warning(tmp_path, capsys, entry):
    config = config_with(tmp_path, ["OL", entry])
    original = config.read_text()
    assert migrate.run_node_red_radar_settings(config) == 0
    assert config.read_text() == original
    assert backups(config) == []
    printed = printed_without_paths(capsys, config)
    assert len(warnings(printed)) == 1 and LIST_PATH in warnings(printed)[0]
    assert entry.strip() not in printed.replace("R> or M>", "")
    assert "up to date" in printed


def test_an_entry_that_does_not_read_stays_in_a_list_that_changes(tmp_path, capsys):
    config = config_with(tmp_path, ["R>abc\n", "M>30\n", "M>x\n"])
    assert migrate.run_node_red_radar_settings(config) == 0
    radar = radar_of(config)
    assert radar["magnitude_min"] == 30 and "speed_min" not in radar
    assert radar["opt_api_commands_array"] == ["R>abc\n", "M>x\n"]
    assert len(warnings(output(capsys))) == 1


@pytest.mark.parametrize("entries", [["OL", "R<60\n"], ["r>3\n", "m>30\n", "uC", "^/+12.5\n"], [],
                                     ["R>\u00a03\n"], ["R>" + "1" * 80]])
def test_a_list_with_nothing_owned_is_up_to_date_in_either_form(tmp_path, capsys, entries):
    """Letter case counts, a ^/ entry is the cosine step's, and an entry the flows refuse for its characters or its
    length isn't an owned command: each stays where it is, as the flows' error by path says."""
    (tmp_path / "string").mkdir()
    (tmp_path / "yaml").mkdir()
    for config in (config_with(tmp_path / "string", entries), config_with_yaml_list(tmp_path / "yaml", entries)):
        original = config.read_text()
        assert migrate.run_node_red_radar_settings(config) == 0
        assert config.read_text() == original
        assert output(capsys) == f"tm-control migrate: {config}: up to date\n"
        assert backups(config) == []


def test_a_yaml_list_is_converted_too(tmp_path):
    config = config_with_yaml_list(tmp_path, ["OL", "R>3\n", "R<60\n"])
    assert migrate.run_node_red_radar_settings(config) == 0
    assert radar_of(config) == {"enabled": True, "speed_min": 3, "opt_api_commands_array": ["OL", "R<60\n"]}
    assert ("            enabled: true\n            speed_min: 3\n" + YAML_KEY + yaml_lines(["OL", "R<60\n"])
            + AFTER_RADAR) in config.read_text()


def test_a_radar_that_is_off_is_converted_too(tmp_path):
    config = config_with(tmp_path, ["R>3\n"], enabled="false")
    assert migrate.run_node_red_radar_settings(config) == 0
    assert radar_of(config)["speed_min"] == 3


def test_each_radar_is_its_own(tmp_path):
    config = config_with(tmp_path, ["R>3\n"])
    config.write_text(config.read_text().replace(
        "    airquality_monitors:",
        "        TM_RADAR_SERIAL_PORT_01:\n            enabled: true\n"
        "            opt_api_commands_array: '[\"M>40\\n\"]'\n\n        TM_RADAR_SERIAL_PORT_02:\n\n"
        "    airquality_monitors:"))
    assert migrate.run_node_red_radar_settings(config) == 0
    radars = data(config.read_text())["sensors"]["radars"]
    assert radars[RADAR]["speed_min"] == 3 and "magnitude_min" not in radars[RADAR]
    second = radars["TM_RADAR_SERIAL_PORT_01"]
    assert second["magnitude_min"] == 40 and "speed_min" not in second
    assert len(backups(config)) == 1  # saved once


def test_a_file_with_no_radars_is_up_to_date(tmp_path, capsys):
    config = tmp_path / "config.yml"
    config.write_text("deployment:\n    heading_deg: 0\n")
    assert migrate.run_node_red_radar_settings(config) == 0
    assert config.read_text() == "deployment:\n    heading_deg: 0\n"
    assert output(capsys) == f"tm-control migrate: {config}: up to date\n"


@pytest.mark.parametrize("value", ["'not R>3 json'", "'[\"R>3\\n\", 5]'", "'   '", "5", "{a: R>3}",
                                   "\n                - R>3\n                - 5\n"])
def test_a_list_that_does_not_read_changes_nothing_and_is_not_warned_of_again(tmp_path, capsys, value):
    """The cosine step, which runs just before, warns of it by path."""
    config = config_with(tmp_path, [])
    text = config.read_text()
    config.write_text(text.replace("opt_api_commands_array: '[]'\n", f"opt_api_commands_array: {value}\n"))
    original = config.read_text()
    assert migrate.run_node_red_radar_settings(config) == 0
    assert config.read_text() == original
    assert output(capsys) == f"tm-control migrate: {config}: up to date\n"


@pytest.mark.parametrize("line", ["opt_api_commands_array:", "opt_api_commands_array: ''"])
def test_a_blank_list_is_up_to_date_and_silent(tmp_path, capsys, line):
    config = config_with(tmp_path, [])
    config.write_text(config.read_text().replace("opt_api_commands_array: '[]'", line))
    assert migrate.run_node_red_radar_settings(config) == 0
    assert output(capsys) == f"tm-control migrate: {config}: up to date\n"


def test_a_dry_run_writes_nothing(tmp_path, capsys):
    config = config_with(tmp_path, ["OL", "R>3\n", "M>30\n", "UK"])
    original = config.read_text()
    assert migrate.run_node_red_radar_settings(config, dry_run=True) == 0
    assert config.read_text() == original
    assert backups(config) == []
    printed = output(capsys)
    assert printed.startswith(f"tm-control migrate: {config}: would move the speed unit command in {LIST_PATH} into "
                              f"{DOTTED}.speed_unit, ")
    assert "backup" not in printed


def test_no_value_or_command_is_printed(tmp_path, capsys):
    config = config_with(tmp_path, ["OL-SECRET", "R>3\n", "M>30\n", "UK", "R>abc\n"])
    assert migrate.run_node_red_radar_settings(config, dry_run=True) == 0
    assert migrate.run_node_red_radar_settings(config) == 0
    printed = printed_without_paths(capsys, config)
    assert "<config>" in printed and "moved" in printed  # there was something to check
    for value in ("3", "30", "abc", "UK", "kmph", "SECRET"):
        assert value not in printed


def test_running_it_twice_changes_nothing_the_second_time(tmp_path, capsys):
    config = config_with(tmp_path, ["OL", "R>3\n", "M>30\n", "UK"])
    assert migrate.run_node_red_radar_settings(config) == 0
    once = config.read_text()
    output(capsys)
    assert migrate.run_node_red_radar_settings(config) == 0
    assert config.read_text() == once
    assert output(capsys) == f"tm-control migrate: {config}: up to date\n"
    assert len(backups(config)) == 1
    # and the cosine step, which runs first at every start, reads the list it left without a word
    assert migrate.run_node_red_cosine(config) == 0
    assert output(capsys) == f"tm-control migrate: {config}: up to date\n"


def test_a_file_that_is_not_there_is_an_error(tmp_path, capsys):
    assert migrate.run_node_red_radar_settings(tmp_path / "missing.yml") == 1
    assert "ERROR" in output(capsys)


def radars_text(first_list, tail="", second="", lead=""):
    """A file of radars only: the first holds these lines for its list, last in its block."""
    text = ("sensors:\n    radars:\n        " + RADAR + ":\n            enabled: true\n" + lead
            + "            opt_api_commands_array:\n" + first_list)
    return text + second + tail


def test_a_yaml_list_that_is_the_last_key_of_a_radar_is_converted_beside_the_next_radar(tmp_path):
    second = "        TM_RADAR_SERIAL_PORT_01:\n            enabled: true\n            opt_api_commands_array: []\n"
    config = tmp_path / "config.yml"
    config.write_text(radars_text(yaml_lines(["OL", "R>3\n", "R<60\n"]), second=second))
    assert migrate.run_node_red_radar_settings(config) == 0
    text = config.read_text()
    assert text == radars_text(yaml_lines(["OL", "R<60\n"]), second=second, lead="            speed_min: 3\n")
    radars = data(text)["sensors"]["radars"]
    assert radars[RADAR] == {"enabled": True, "speed_min": 3, "opt_api_commands_array": ["OL", "R<60\n"]}
    assert radars["TM_RADAR_SERIAL_PORT_01"] == {"enabled": True, "opt_api_commands_array": []}


@pytest.mark.parametrize("ending", ["\n", ""], ids=["newline", "no-newline"])
def test_a_yaml_list_that_ends_the_file_is_converted(tmp_path, ending):
    config = tmp_path / "config.yml"
    config.write_text(radars_text(yaml_lines(["R>3\n", "OL"])).rstrip("\n") + ending)
    assert migrate.run_node_red_radar_settings(config) == 0
    assert radar_of(config) == {"enabled": True, "speed_min": 3, "opt_api_commands_array": ["OL"]}
    assert config.read_text().startswith(radars_text(yaml_lines(["OL"]), lead="            speed_min: 3\n").rstrip("\n"))


def test_a_yaml_list_emptied_at_the_end_of_the_file_is_still_a_list(tmp_path):
    config = tmp_path / "config.yml"
    config.write_text(radars_text(yaml_lines(["R>3\n"])))
    assert migrate.run_node_red_radar_settings(config) == 0
    assert radar_of(config) == {"enabled": True, "speed_min": 3, "opt_api_commands_array": []}


@pytest.mark.parametrize("entries", [["R>3\n", "OL"], ["R>3\n"]], ids=["list-kept", "list-emptied"])
@pytest.mark.parametrize("form", ["string", "yaml"])
def test_a_comment_line_above_the_list_key_stays_where_it_was(tmp_path, form, entries):
    """A comment between a blank key above and the list is the list key's own, whatever form the list is rewritten in."""
    config = (config_with if form == "string" else config_with_yaml_list)(tmp_path, entries)
    config.write_text(config.read_text().replace(
        "            opt_api", "            speed_unit:\n            # kept: the units\n            opt_api"))
    assert migrate.run_node_red_radar_settings(config) == 0
    assert radar_of(config)["speed_min"] == 3
    assert "            speed_unit:\n            # kept: the units\n            opt_api_commands_array:" in config.read_text()
