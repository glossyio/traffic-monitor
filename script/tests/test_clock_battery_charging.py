"""The Raspberry Pi 5's clock (RTC) battery: the installer turns its charging on in the boot configuration it manages,
unless the device holds the file that says to leave it off. tmsetup.sh -C no_clock_battery_charging writes that file,
and every later run and update reads it, so the choice stays until someone removes the file."""

import re
import subprocess

import pytest
import tm_update_support  # noqa: F401  (puts script/ on sys.path for tm_update)
from tm_update.installed import OPTIONS_KEPT_IN_FILES
from tmsetup_render import REPO, load_role_yaml, render

TEMPLATE = "script/ansible/roles/tmsetup/templates/traffic-monitor-config.txt.j2"
LINE = "dtparam=rtc_bbat_vchg=3000000"
OPTION = "no_clock_battery_charging"
RECORD = "TMSetup - Main - Record that the clock battery is left uncharged"
READ = "TMSetup - Main - Read whether the clock battery is left uncharged"
RENDER = "TMsetup - Main - Copy firmware configuration"


def boot_config(left_off, found=()):
    """The boot configuration's lines, for a device that holds the file or not, with the named detectors found."""
    detectors = {
        name: {**entry, "exists": name in found}
        for name, entry in load_role_yaml("defaults/main.yml")["tmsetup_detectors"].items()
    }
    text = render(
        TEMPLATE,
        tmsetup_detectors=detectors,
        tmsetup_clock_battery_charging_off_register={"stat": {"exists": left_off}},
    )
    return text.splitlines()


def main_task(name):
    (task,) = [task for task in load_role_yaml("tasks/main.yml") if task["name"] == name]
    return task


def test_charging_is_on_unless_the_device_holds_the_choice():
    assert boot_config(left_off=False).count(LINE) == 1
    assert not [line for line in boot_config(left_off=True) if "rtc_bbat_vchg" in line]


def test_the_clock_line_changes_nothing_else_in_the_boot_configuration():
    for found in ((), ("edgetpu_pci",), ("hailo8l",)):
        on, off = boot_config(False, found), boot_config(True, found)
        active = [line for line in off if line and not line.startswith("#")]
        assert [line for line in on if line and not line.startswith("#")] == [*active[:2], LINE, *active[2:]]
        assert active[:2] == ["dtoverlay=vc4-kms-v3d,cma-512", "max_framebuffers=2"]


def test_leaving_charging_off_takes_out_the_clock_block_and_nothing_else():
    """Blank lines too: a unit whose file never held the block gets the same file when it leaves charging off, so
    the installer asks for no restart."""
    for found in ((), ("edgetpu_pci",), ("hailo8l",)):
        on, off = boot_config(False, found), boot_config(True, found)
        start, end = on.index("## Clock (RTC) battery"), on.index(LINE) + 2
        assert on[end - 1] == ""  # the block's own blank line
        assert off == [*on[:start], *on[end:]]


def test_the_choice_is_recorded_then_read_then_rendered():
    names = [task["name"] for task in load_role_yaml("tasks/main.yml")]
    assert names.index(RECORD) < names.index(READ) < names.index(RENDER)
    record, read, rendered = main_task(RECORD), main_task(READ), main_task(RENDER)
    # the same tag as the boot configuration, so -t detectors alone turns charging off or on again
    assert record["tags"] == read["tags"] == rendered["tags"] == ["detectors"]
    assert record["become"] is True and read["become"] is True
    assert "tmsetup_bool_no_clock_battery_charging" in str(record["when"])
    assert record["ansible.builtin.copy"]["dest"] == "{{ tmsetup_clock_battery_charging_off_file }}"
    assert read["ansible.builtin.stat"] == {"path": "{{ tmsetup_clock_battery_charging_off_file }}"}
    assert read["register"] == "tmsetup_clock_battery_charging_off_register"
    # a run without the option, and an update, still read the choice: nothing skips the read or the render
    assert "when" not in read and "when" not in rendered
    # the line takes effect at a restart
    assert rendered["notify"] == "TMSetup - Flag for reboot"


def test_the_choice_lives_in_the_settings_folder_and_is_off_by_default():
    assert load_role_yaml("vars/main.yml")["tmsetup_clock_battery_charging_off_file"] == (
        "{{ tmsetup_etc_dir }}/no-clock-battery-charging"
    )
    assert load_role_yaml("defaults/main.yml")["tmsetup_bool_no_clock_battery_charging"] is False


def test_the_installer_takes_the_option_and_an_update_leaves_the_choice_to_the_file():
    script = (REPO / "script" / "tmsetup.sh").read_text(encoding="utf-8")
    names = re.search(r"declare -a _VALID_CUSTOM_VARS=\(([^)]*)\)", script).group(1)
    assert OPTION in re.findall(r'"([a-z_]+)"', names)
    assert OPTION in OPTIONS_KEPT_IN_FILES


CHOICE = " --extra-vars tmsetup_bool_no_clock_battery_charging=true"


def check_option_tags(extra_args):
    """_check_option_tags cut out of the script by its text, run on the arguments the options built."""
    text = (REPO / "script" / "tmsetup.sh").read_text(encoding="utf-8")
    start = text.index("_check_option_tags() {")
    function = text[start : text.index("\n}\n", start) + 3]
    snippet = f'{function}\n_EXTRA_ARGS="$1"\n_check_option_tags'
    return subprocess.run(
        ["bash", "-c", snippet, "bash", extra_args], capture_output=True, text=True, timeout=10, check=False
    )


@pytest.mark.parametrize(
    ("extra_args", "refused"),
    [
        (CHOICE, False),  # a whole run
        (" --tags detectors" + CHOICE, False),
        (CHOICE + " --tags frigate --tags detectors", False),
        (" --tags frigate" + CHOICE, True),
        (CHOICE + " --tags node-red-tm --tags wifi", True),
        (" --tags frigate", False),  # no choice to drop
        ("", False),
    ],
)
def test_the_option_is_refused_with_tags_that_would_drop_it(extra_args, refused):
    """Only the detectors tag runs the task that records the choice. Any other tags alone would leave the battery
    charging and say nothing."""
    result = check_option_tags(extra_args)
    assert result.returncode == (1 if refused else 0), result.stdout + result.stderr
    assert ("-t detectors" in result.stdout) is refused


def test_the_installer_checks_the_options_before_it_makes_anything():
    lines = (REPO / "script" / "tmsetup.sh").read_text(encoding="utf-8").splitlines()
    assert lines.count("_check_option_tags || exit 1") == 1 and lines.count("done") == 1
    # "done" at the start of a line ends the loop that reads the options
    assert lines.index("done") < lines.index("_check_option_tags || exit 1") < lines.index('mkdir -p "${TM_TMP_DIR}"')
