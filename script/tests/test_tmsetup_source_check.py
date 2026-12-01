"""The installer's check on the folder it runs from (tasks/source_check.yml): a run from a folder that holds another
version than the device runs stops before it installs anything, unless the caller allows it. Off-device.

The facts are built by evaluating the file's own set_fact tasks in order against the role's vars and defaults, with
the registers given as Ansible returns them.
"""

import base64
import json
import shlex

import pytest
from tmsetup_render import evaluate, load_role_yaml

FILE = "tasks/source_check.yml"
PREFIX = "TMSetup - Source Check - "
A, B = "a" * 40, "b" * 40  # the folder's commit and the installed one


def manifest(commit=B, version="0.8.1", compact=False, text=None):
    """The slurp result of a manifest as the role writes it (to_nice_json), or of the given text."""
    data = {"codedir": "/opt/traffic-monitor", "git": {"branch": "main", "commit": commit, "modified": False},
            "tm_version": version, "update": {"channel": "stable", "repo": "glossyio/traffic-monitor"}}
    if text is None:
        text = json.dumps(data, separators=(",", ":")) if compact else json.dumps(data, indent=4, sort_keys=True)
    return {"content": base64.b64encode(text.encode()).decode()}


def decided(tags=("all",), folder=A, installed=None, ancestor=1, folder_dir="/home/pi/traffic-monitor", **given):
    """Every fact the file sets, each set_fact task seeing the facts of the ones before it. folder=None is a git
    that failed; ancestor=None is the ancestor question skipped."""
    variables = {
        **load_role_yaml("defaults/main.yml"), **load_role_yaml("vars/main.yml"),
        "ansible_run_tags": list(tags), "playbook_dir": folder_dir + "/script/ansible",
        "tmsetup_tm_control_git_commit_register": {"rc": 0, "stdout": folder} if folder else {"rc": 128, "stdout": ""},
        "tmsetup_source_check_manifest_register": manifest() if installed is None else installed,
        "tmsetup_source_check_ancestor_register": {"skipped": True} if ancestor is None else {"rc": ancestor},
        **given,
    }
    for task in load_role_yaml(FILE):
        for key, value in task.get("ansible.builtin.set_fact", {}).items():
            variables[key] = evaluate(value, **variables)
    return variables


PASSED = {"tmsetup_source_commit": A, "tmsetup_tm_control_git_commit_register": {"skipped": True}}


def task(name):
    return next(task for task in load_role_yaml(FILE) if task["name"] == PREFIX + name)


@pytest.mark.parametrize(("given", "problem"), [
    ({}, "whole_other"),                                        # no -t, an older folder
    ({"ancestor": 128}, "whole_other"),                         # the clone doesn't hold the installed commit
    ({"ancestor": 0}, ""),                                      # no -t, a later folder: an update
    ({"installed": manifest(commit=A)}, ""),
    ({"tags": ["frigate"], "installed": manifest(commit=A)}, ""),
    ({"tags": ["frigate"]}, "tag_other"),
    ({"tags": ["frigate"], "ancestor": 128}, "tag_other"),
    ({"tags": ["frigate"], "ancestor": 0}, "tag_newer"),
    ({"tags": ["detectors", "frigate"]}, "tag_other"),
    ({"tags": ["wifi"], "ancestor": None, **PASSED}, "tag_other"),
    ({"ancestor": None, **PASSED}, ""),                         # no git to ask which way
    ({"tags": ["frigate"], "folder": None, "ancestor": None}, ""),
    ({"tags": ["frigate"], "installed": {"failed": True, "msg": "file not found"}, "ancestor": None}, ""),
    ({"tags": ["frigate"], "installed": manifest(commit="unknown"), "ancestor": None}, ""),
    ({"tags": ["frigate"], "installed": manifest(text="not json"), "ancestor": None}, ""),
    ({"tags": ["frigate"], "tmsetup_allow_other_version": True}, ""),
    ({"tmsetup_allow_other_version": True}, ""),
    ({"tags": ["frigate"], "tmsetup_update_mode": True}, ""),
    ({"tmsetup_update_mode": True}, ""),
])
def test_the_rule(given, problem):
    assert decided(**given)["tmsetup_source_check_problem"] == problem


@pytest.mark.parametrize(("value", "problem"), [("true", ""), ("false", "tag_other"), (False, "tag_other")])
def test_the_permission_is_read_as_a_boolean(value, problem):
    assert decided(tags=["frigate"], tmsetup_allow_other_version=value)["tmsetup_source_check_problem"] == problem


def test_only_gits_commit_is_read():
    other = "c" * 40
    text = json.dumps({"components": {"commit": other}, "git": {"branch": "dev", "commit": B}, "tm_version": "0.8.1"})
    for installed in (manifest(text=text), manifest(compact=True)):
        assert f"  git -C /home/pi/traffic-monitor merge --ff-only {B}" in \
            decided(tags=["frigate"], installed=installed)["tmsetup_source_check_lines"]


def test_a_tag_from_an_older_folder_prints_the_two_commands():
    version = load_role_yaml("vars/main.yml")["tmsetup_tm_version"]
    assert decided(tags=["frigate"])["tmsetup_source_check_lines"] == [
        "This folder holds a different version from the one the device runs.",
        f"  This folder: aaaaaaa (version {version})",
        "  The device:  bbbbbbb (version 0.8.1)",
        "A tag (-t) installs one part from this folder, so the device would run parts of two versions.",
        "To make this folder match the device, run these two commands, then the same installer command again:",
        "  git -C /home/pi/traffic-monitor fetch origin",
        f"  git -C /home/pi/traffic-monitor merge --ff-only {B}",
        "To install from this folder anyway, add -x.",
    ]


def test_a_tag_from_a_newer_folder_says_to_run_without_a_tag():
    version = load_role_yaml("vars/main.yml")["tmsetup_tm_version"]
    assert decided(tags=["frigate"], ancestor=0)["tmsetup_source_check_lines"] == [
        "This folder holds a different version from the one the device runs.",
        f"  This folder: aaaaaaa (version {version})",
        "  The device:  bbbbbbb (version 0.8.1)",
        "A tag (-t) installs one part from this folder, so the device would run parts of two versions.",
        "This folder is newer than the device. To update the whole device to it, run the installer without -t.",
        "To install only this part anyway, add -x.",
    ]


def test_a_whole_run_from_an_older_folder_prints_the_two_commands():
    version = load_role_yaml("vars/main.yml")["tmsetup_tm_version"]
    assert decided()["tmsetup_source_check_lines"] == [
        "This folder holds a different version from the one the device runs.",
        f"  This folder: aaaaaaa (version {version})",
        "  The device:  bbbbbbb (version 0.8.1)",
        "This folder is not at the version the device runs or a later one: it is older, or from another branch. "
        "Installing it would put older code over the device's newer database and settings.",
        "To make this folder match the device, run these two commands, then the same installer command again:",
        "  git -C /home/pi/traffic-monitor fetch origin",
        f"  git -C /home/pi/traffic-monitor merge --ff-only {B}",
        "To install this folder's version anyway, add -x.",
    ]


def test_a_passed_commit_gets_no_git_commands():
    version = load_role_yaml("vars/main.yml")["tmsetup_tm_version"]
    lines = decided(tags=["wifi"], ancestor=None, **PASSED)["tmsetup_source_check_lines"]
    assert not [line for line in lines if line.startswith("  git ")]
    assert lines == [
        "This folder holds a different version from the one the device runs.",
        f"  This folder: aaaaaaa (version {version})",
        "  The device:  bbbbbbb (version 0.8.1)",
        "A tag (-t) installs one part from this folder, so the device would run parts of two versions.",
        "Run the tag from a copy of the version the device runs, or run the installer without -t.",
        "To install from this folder anyway, add -x.",
    ]


def test_the_printed_commands_quote_the_folder():
    lines = decided(tags=["frigate"], folder_dir="/home/pi/my tm")["tmsetup_source_check_lines"]
    assert "  git -C '/home/pi/my tm' fetch origin" in lines
    assert f"  git -C '/home/pi/my tm' merge --ff-only {B}" in lines


@pytest.mark.parametrize("folder", ["/home/pi/my tm", "/home/pi/pat's tm", '/home/pi/a "b" $c'])
def test_the_command_lines_are_quoted_for_a_shell(folder):
    """The text of each git line reads back in a shell as the same words, whatever the folder's name holds.

    On the terminal Ansible prints the lines as JSON, which escapes a double quote and a backslash, so a folder named
    with an apostrophe or a double quote doesn't paste as printed; a space and $ do.
    """
    lines = decided(tags=["frigate"], folder_dir=folder)["tmsetup_source_check_lines"]
    commands = [shlex.split(line) for line in lines if line.startswith("  git ")]
    assert commands == [["git", "-C", folder, "fetch", "origin"], ["git", "-C", folder, "merge", "--ff-only", B]]


def test_a_manifest_without_a_version_says_unknown():
    text = json.dumps({"git": {"branch": "dev", "commit": B}})
    assert "  The device:  bbbbbbb (version unknown)" in \
        decided(tags=["frigate"], installed=manifest(text=text))["tmsetup_source_check_lines"]


def test_the_check_runs_on_every_run_right_after_the_update_stop():
    tasks = load_role_yaml("tasks/main.yml")
    index = next(i for i, task in enumerate(tasks)
                 if task.get("ansible.builtin.import_tasks", {}).get("file") == "source_check.yml")
    assert tasks[index]["tags"] == ["always"]
    assert tasks[index - 1]["name"] == "TMSetup - Main - Stop while an update is running"
    assert tasks[index + 1]["name"] == "TMSetup - Main - Set variables"


def test_no_read_can_fail_the_run():
    manifest_read = task("Read the installed manifest")
    ancestor = task("Ask git whether the folder holds the installed commit or a later one")
    assert manifest_read["failed_when"] is False
    assert ancestor["failed_when"] is False
    git_reads = [task for task in load_role_yaml(FILE) if task["name"].startswith(PREFIX + "Read the git ")]
    assert len(git_reads) == 3
    for each in (ancestor, *git_reads):
        assert each["delegate_to"] == "localhost"
        assert each["become"] is False
        assert isinstance(each["ansible.builtin.command"]["argv"], list)


def test_an_update_reads_no_manifest():
    when = task("Read the installed manifest")["when"]
    assert evaluate("{{ " + when + " }}", tmsetup_update_mode=True) is False
    assert evaluate("{{ " + when + " }}", tmsetup_update_mode=False) is True


@pytest.mark.parametrize(("given", "asks"), [
    ({"installed": manifest(commit="unknown")}, False),
    ({"folder": None}, False),
    ({"installed": manifest(commit=A)}, False),
    (PASSED, False),
    ({}, True),
])
def test_git_is_asked_only_about_a_full_commit_id(given, asks):
    when = task("Ask git whether the folder holds the installed commit or a later one")["when"]
    assert evaluate("{{ " + when + " }}", **decided(**given)) is asks


def test_the_stop_and_its_lines_share_one_condition():
    said, stop = task("Say what was found"), task("Stop")
    assert said["when"] == stop["when"]
    assert said["ansible.builtin.debug"]["msg"] == "{{ tmsetup_source_check_lines }}"
    assert evaluate("{{ " + stop["when"] + " }}", tmsetup_source_check_problem="") is False
    for problem in ("tag_newer", "tag_other", "whole_other"):
        assert evaluate("{{ " + stop["when"] + " }}", tmsetup_source_check_problem=problem) is True
    assert stop["ansible.builtin.fail"]["msg"] == (
        "The installer stopped here and installed nothing from this folder. The lines above say what to do.")
