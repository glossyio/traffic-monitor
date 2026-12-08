"""Node-RED's unit, its start step tm-node-red-devices, and the control app's radar check agree on the list of radar
ports a start passed: one file under /run/traffic-monitor and one variable. The step imports nothing of the control
app, so each names them; this ties them together."""

import importlib.machinery
import importlib.util
import sys

import pytest
from tmsetup_render import REPO, load_role_yaml, render

sys.path.insert(0, str(REPO / "tm-control" / "backend"))

from tm_control.adapters import hardware  # noqa: E402

JOB = REPO / "tm-control" / "jobs" / "tm-node-red-devices"


@pytest.fixture
def job(monkeypatch):
    monkeypatch.setattr(sys, "dont_write_bytecode", True)  # no __pycache__ in jobs/, which the installer copies
    loader = importlib.machinery.SourceFileLoader("tm_node_red_devices", str(JOB))
    spec = importlib.util.spec_from_loader("tm_node_red_devices", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def node_red_unit():
    """Node-RED's unit, rendered with the variables test_tmsetup_templates.py's node_red_unit passes."""
    return render(
        "container/node-red-tm/node-red-tm.container.j2",
        tmsetup_codedir="/opt/traffic-monitor",
        tmsetup_codeowner="tmowner",
        tmsetup_codegroup="tmgroup",
        tmsetup_codeowner_uid=1000,
        tmsetup_tm_control_handover_dir=load_role_yaml("vars/main.yml")["tmsetup_tm_control_handover_dir"],
        tmsetup_libexec_dir=load_role_yaml("vars/main.yml")["tmsetup_libexec_dir"],
        tmsetup_radar_paths=load_role_yaml("defaults/main.yml")["tmsetup_radar_paths"],
    ).splitlines()


def test_the_unit_the_step_and_the_control_app_name_one_file_and_one_variable(job):
    unit = node_red_unit()
    assert job.NAME == hardware.NODE_RED_DEVICES_NAME == "TM_NODE_RED_DEVICES"
    assert f"PodmanArgs=${job.NAME}" in unit
    assert f"EnvironmentFile=-{hardware.NODE_RED_DEVICES}" in unit
    assert f"ExecStartPre=-/usr/bin/rm -f {hardware.NODE_RED_DEVICES}" in unit
    words = next(line for line in unit if "tm-node-red-devices" in line and line.startswith("ExecStartPre=")).split()
    assert words[words.index("--out") + 1] == str(hardware.NODE_RED_DEVICES)
    assert str(hardware.NODE_RED_DEVICES.parent) == "/run/traffic-monitor"  # the unit's RuntimeDirectory=


def test_the_control_app_reads_what_the_step_writes(job, tmp_path, monkeypatch):
    out = tmp_path / "node-red-devices.env"
    monkeypatch.setattr(job, "is_char_device", lambda path: path in {"/dev/ttyACM0", "/dev/ttyACM2"})
    assert job.main(["--out", str(out), "/dev/ttyACM0", "/dev/ttyACM1", "/dev/ttyACM2", "/dev/ttyACM3"]) == 0
    monkeypatch.setattr(hardware, "NODE_RED_DEVICES", out)
    assert hardware.node_red_devices() == {"/dev/ttyACM0", "/dev/ttyACM2"}
    monkeypatch.setattr(job, "is_char_device", lambda path: False)
    assert job.main(["--out", str(out), "/dev/ttyACM0"]) == 0
    assert hardware.node_red_devices() == set()
