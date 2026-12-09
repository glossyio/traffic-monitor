"""The start step of Node-RED's unit that lists the radar ports that exist (tm-control/jobs/tm-node-red-devices)."""

import ast
import importlib.machinery
import importlib.util
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

JOB = Path(__file__).resolve().parents[2] / "jobs" / "tm-node-red-devices"
PORTS = ["/dev/ttyACM0", "/dev/ttyACM1", "/dev/ttyACM2", "/dev/ttyACM3"]


@pytest.fixture
def job(monkeypatch):
    monkeypatch.setattr(sys, "dont_write_bytecode", True)  # no __pycache__ in jobs/, which the installer copies
    loader = importlib.machinery.SourceFileLoader("tm_node_red_devices", str(JOB))
    spec = importlib.util.spec_from_loader("tm_node_red_devices", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_the_ports_that_exist_are_listed_in_the_order_given(job, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(job, "is_char_device", lambda path: path in {"/dev/ttyACM1", "/dev/ttyACM0"})
    out = tmp_path / "node-red-devices.env"
    assert job.main(["--out", str(out), *PORTS]) == 0
    assert out.read_text() == "TM_NODE_RED_DEVICES=--device=/dev/ttyACM0 --device=/dev/ttyACM1\n"
    assert stat.S_IMODE(out.stat().st_mode) == 0o644
    assert capsys.readouterr().out == "passed: /dev/ttyACM0 /dev/ttyACM1\n"
    assert [entry.name for entry in tmp_path.iterdir()] == ["node-red-devices.env"]


def test_no_port_writes_the_line_with_nothing_after_it(job, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(job, "is_char_device", lambda path: False)
    out = tmp_path / "node-red-devices.env"
    assert job.main(["--out", str(out), *PORTS]) == 0
    assert out.read_text() == "TM_NODE_RED_DEVICES=\n"
    assert capsys.readouterr().out == "passed: none\n"
    assert job.main(["--out", str(out)]) == 0  # no path at all is the same
    assert out.read_text() == "TM_NODE_RED_DEVICES=\n"


def test_a_real_character_device_is_listed_and_other_things_are_not(job):
    assert job.devices(["/dev/null", "/dev/does-not-exist", "/dev/shm"]) == ["/dev/null"]


@pytest.mark.parametrize("path", [
    "/dev/ttyACM0:/dev/x", "/dev/tty ACM0", "--privileged", "/dev/../etc/passwd", "/dev/a/../b", "/dev/./null",
    "/tmp/ttyACM0", "/dev/", "/dev", "dev/null", "",
])
def test_a_path_that_could_carry_an_option_is_never_listed(job, monkeypatch, path):
    monkeypatch.setattr(job, "is_char_device", lambda path: True)
    assert job.devices([path]) == []


def test_a_port_named_twice_is_listed_once(job, monkeypatch):
    monkeypatch.setattr(job, "is_char_device", lambda path: True)
    assert job.devices(["/dev/ttyACM1", "/dev/ttyACM0", "/dev/ttyACM1"]) == ["/dev/ttyACM1", "/dev/ttyACM0"]


def test_the_file_is_replaced_whole(job, tmp_path, monkeypatch):
    out = tmp_path / "node-red-devices.env"
    out.write_text("TM_NODE_RED_DEVICES=--device=/dev/ttyACM0 --device=/dev/ttyACM3\nOLD=1\n")
    monkeypatch.setattr(job, "is_char_device", lambda path: path == "/dev/ttyACM2")
    assert job.main(["--out", str(out), *PORTS]) == 0
    assert out.read_text() == "TM_NODE_RED_DEVICES=--device=/dev/ttyACM2\n"
    assert [entry.name for entry in tmp_path.iterdir()] == ["node-red-devices.env"]


def test_a_temporary_file_a_cut_off_run_left_doesnt_stop_the_write(job, tmp_path, monkeypatch, clock):
    run, lib = tmp_path / "run", tmp_path / "lib"
    run.mkdir()
    lib.mkdir()
    out, last = run / "node-red-devices.env", lib / "node-red-devices.last"
    (run / f".{out.name}.{os.getpid()}.tmp").write_text("left by a run that was cut off\n")
    (lib / f".{last.name}.{os.getpid()}.tmp").write_text("left by a run that was cut off\n")
    monkeypatch.setattr(job, "is_char_device", lambda path: path == "/dev/ttyACM0")
    assert job.main(["--out", str(out), "--last", str(last), *PORTS]) == 0
    assert out.read_text() == last.read_text() == "TM_NODE_RED_DEVICES=--device=/dev/ttyACM0\n"
    assert [entry.name for entry in run.iterdir()] == [out.name]
    assert [entry.name for entry in lib.iterdir()] == [last.name]


def test_a_folder_that_is_not_there_is_exit_1_and_one_sentence(job, tmp_path, capsys):
    out = tmp_path / "missing" / "node-red-devices.env"
    assert job.main(["--out", str(out), "/dev/null"]) == 1
    captured = capsys.readouterr()
    assert captured.err == f"could not write {out}: FileNotFoundError\n" and captured.out == ""
    assert list(tmp_path.iterdir()) == []


class Clock:
    """A monotonic clock that moves only when the step sleeps."""

    def __init__(self):
        self.now = 100.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(job, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(job, "clock", clock.monotonic)
    monkeypatch.setattr(job, "sleep", clock.sleep)
    return clock


def test_a_port_the_last_start_passed_is_waited_for(job, tmp_path, monkeypatch, capsys, clock):
    """At a boot the step can run before a healthy radar's port appears: it waits for a port the last start passed."""
    out, last = tmp_path / "node-red-devices.env", tmp_path / "node-red-devices.last"
    last.write_text("TM_NODE_RED_DEVICES=--device=/dev/ttyACM0\n")
    monkeypatch.setattr(job, "is_char_device", lambda path: path == "/dev/ttyACM0" and clock.now >= 103)
    assert job.main(["--out", str(out), "--last", str(last), "--wait", "15", *PORTS]) == 0
    assert out.read_text() == last.read_text() == "TM_NODE_RED_DEVICES=--device=/dev/ttyACM0\n"
    assert capsys.readouterr().out == "waited 3.0 s for /dev/ttyACM0\npassed: /dev/ttyACM0\n"
    assert max(clock.sleeps) <= 0.5


def test_the_wait_ends_at_its_limit_and_the_next_start_doesnt_wait(job, tmp_path, monkeypatch, capsys, clock):
    out, last = tmp_path / "node-red-devices.env", tmp_path / "node-red-devices.last"
    last.write_text("TM_NODE_RED_DEVICES=--device=/dev/ttyACM0 --device=/dev/ttyACM1\n")
    monkeypatch.setattr(job, "is_char_device", lambda path: path == "/dev/ttyACM1")
    assert job.main(["--out", str(out), "--last", str(last), "--wait", "15", *PORTS]) == 0
    assert clock.now == 115
    assert out.read_text() == last.read_text() == "TM_NODE_RED_DEVICES=--device=/dev/ttyACM1\n"
    assert capsys.readouterr().out == "waited 15.0 s for /dev/ttyACM0\npassed: /dev/ttyACM1\n"
    clock.sleeps.clear()
    assert job.main(["--out", str(out), "--last", str(last), "--wait", "15", *PORTS]) == 0
    assert clock.sleeps == [] and capsys.readouterr().out == "passed: /dev/ttyACM1\n"


@pytest.mark.parametrize("remembered", [
    None, "", "TM_NODE_RED_DEVICES=\n", "OTHER=--device=/dev/ttyACM0\n", "TM_NODE_RED_DEVICES=--device=/dev/ttyACM9\n",
    "TM_NODE_RED_DEVICES=--device=/dev/../dev/ttyACM0 /dev/ttyACM0 --device=/dev/ttyACM1\n",
])
def test_nothing_is_waited_for_that_the_last_start_didnt_pass_or_this_one_isnt_given(job, tmp_path, monkeypatch, capsys,
                                                                                     clock, remembered):
    out, last = tmp_path / "node-red-devices.env", tmp_path / "node-red-devices.last"
    if remembered is not None:
        last.write_text(remembered)
    monkeypatch.setattr(job, "is_char_device", lambda path: path == "/dev/ttyACM1")
    assert job.main(["--out", str(out), "--last", str(last), "--wait", "15", *PORTS]) == 0
    assert clock.sleeps == [] and capsys.readouterr().out == "passed: /dev/ttyACM1\n"
    assert last.read_text() == "TM_NODE_RED_DEVICES=--device=/dev/ttyACM1\n"


def test_no_wait_is_the_list_as_it_is(job, tmp_path, monkeypatch, capsys, clock):
    out, last = tmp_path / "node-red-devices.env", tmp_path / "node-red-devices.last"
    last.write_text("TM_NODE_RED_DEVICES=--device=/dev/ttyACM0\n")
    monkeypatch.setattr(job, "is_char_device", lambda path: False)
    assert job.main(["--out", str(out), "--last", str(last), *PORTS]) == 0
    assert clock.sleeps == [] and capsys.readouterr().out == "passed: none\n"


def test_a_last_list_that_cant_be_written_is_exit_1_after_the_list(job, tmp_path, monkeypatch, capsys, clock):
    out, last = tmp_path / "node-red-devices.env", tmp_path / "missing" / "node-red-devices.last"
    monkeypatch.setattr(job, "is_char_device", lambda path: path == "/dev/ttyACM0")
    assert job.main(["--out", str(out), "--last", str(last), "--wait", "15", *PORTS]) == 1
    captured = capsys.readouterr()
    assert captured.out == "passed: /dev/ttyACM0\n"
    assert captured.err == f"could not write {last}: FileNotFoundError\n"
    assert out.read_text() == "TM_NODE_RED_DEVICES=--device=/dev/ttyACM0\n"
    assert sorted(entry.name for entry in tmp_path.iterdir()) == ["node-red-devices.env"]


def test_the_script_runs_as_the_unit_runs_it(tmp_path):
    out, last = tmp_path / "node-red-devices.env", tmp_path / "node-red-devices.last"
    result = subprocess.run([sys.executable, "-EP", str(JOB), "--out", str(out), "--last", str(last), "--wait", "15",
                             "/dev/null", "/dev/does-not-exist"], capture_output=True, text=True, timeout=10)
    assert (result.returncode, result.stdout, result.stderr) == (0, "passed: /dev/null\n", "")
    assert out.read_text() == last.read_text() == "TM_NODE_RED_DEVICES=--device=/dev/null\n"


def test_the_script_imports_only_the_standard_library_and_runs_nothing():
    tree = ast.parse(JOB.read_text())
    imported = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import)
                for alias in node.names}
    imported |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported <= sys.stdlib_module_names
    assert not imported & {"subprocess", "socket"}
