"""Two helpers of the device tests, with no unit: the drop-in that starts Node-RED once without the schema runner
(test_schema_behind_shows_an_error), and the wait for a file a timer writes after a boot
(test_the_retry_timer_is_waiting)."""

import importlib.util
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

DEVPI_CHECKS = Path(__file__).resolve().parents[1] / "devpi" / "tests" / "devpi_checks.py"
_spec = importlib.util.spec_from_file_location("devpi_checks_start_lines_under_test", DEVPI_CHECKS)
devpi_checks = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(devpi_checks)

NODE_RED_UNIT = Path(__file__).resolve().parents[2] / "container" / "node-red-tm" / "node-red-tm.container.j2"

UNIT = """\
[Unit]
Description=Node-RED

[Service]
ExecStartPre=-/usr/bin/install -d -m 0700 /var/lib/tm-control/handover
ExecStartPre=-/usr/sbin/runuser -u tmadmin -- /usr/bin/timeout 25m /usr/bin/python3 /opt/x/schema/tmdb_migrate.py --db /opt/x/tmdb.sqlite
ExecStartPre=-/usr/sbin/runuser -u tmadmin -- /usr/bin/timeout 60 /usr/local/bin/tm-control migrate --node-red-headings /opt/x/config.yml
ExecStartPre=-/usr/bin/rm -f /run/traffic-monitor/node-red-devices.env
ExecStart=/usr/bin/podman run --name node-red-tm
"""


def test_the_drop_in_keeps_every_start_line_but_the_schema_runners():
    assert devpi_checks.skip_migration_dropin(UNIT) == (
        "[Service]\n"
        "ExecStartPre=\n"
        "ExecStartPre=-/usr/bin/install -d -m 0700 /var/lib/tm-control/handover\n"
        "ExecStartPre=-/usr/sbin/runuser -u tmadmin -- /usr/bin/timeout 60 /usr/local/bin/tm-control migrate "
        "--node-red-headings /opt/x/config.yml\n"
        "ExecStartPre=-/usr/bin/rm -f /run/traffic-monitor/node-red-devices.env\n")


@pytest.mark.parametrize("unit, reason", [
    (UNIT.replace("tmdb_migrate.py", "other.py"), "no ExecStartPre line runs tmdb_migrate.py"),
    (UNIT.replace("ExecStartPre=-/usr/bin/rm", "ExecStartPre=-/usr/bin/python3 tmdb_migrate.py; /usr/bin/rm"),
     "2 ExecStartPre lines run tmdb_migrate.py"),
    (UNIT.replace("node-red-devices.env\n", "node-red-devices.env \\\n  --more\n"),
     "an ExecStartPre line goes on to the next line"),
])
def test_a_unit_the_drop_in_cant_be_sure_of_is_refused(unit, reason):
    with pytest.raises(ValueError, match=re.escape(reason)):
        devpi_checks.skip_migration_dropin(unit)


def test_the_node_red_unit_has_one_schema_runner_line_on_one_line_each():
    """The template the installer renders: the drop-in finds what it needs there."""
    lines = [line for line in NODE_RED_UNIT.read_text().splitlines() if line.startswith("ExecStartPre=")]
    assert sum("tmdb_migrate.py" in line for line in lines) == 1
    assert not any(line.endswith("\\") for line in lines)


def test_the_start_lines_are_read_from_systemctls_answer():
    show = ("{ path=/usr/bin/install ; argv[]=/usr/bin/install -d /x ; ignore_errors=yes ; start_time=[n/a] ; "
            "stop_time=[n/a] ; pid=0 ; code=(null) ; status=0/0 }\n"
            "{ path=/usr/bin/rm ; argv[]=/usr/bin/rm -f /run/y ; ignore_errors=yes ; start_time=[Mon 2026-12-14] ; "
            "stop_time=[Mon 2026-12-14] ; pid=812 ; code=exited ; status=0/0 }")
    assert devpi_checks.start_argvs(show) == ["/usr/bin/install -d /x", "/usr/bin/rm -f /run/y"]


class FileHost:
    """A unit whose file appears after a number of looks."""

    def __init__(self, appears_after):
        self.looks, self.appears_after = 0, appears_after

    def run(self, command):
        self.looks += 1
        return SimpleNamespace(rc=0 if self.looks > self.appears_after else 1, stdout="", stderr="")


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def test_the_wait_ends_when_the_file_appears():
    host, clock = FileHost(appears_after=3), Clock()
    assert devpi_checks.wait_for_path(host, "/run/x.json", 150, every=5, sleep=clock.sleep, clock=clock)
    assert host.looks == 4 and clock.now == 15


def test_the_wait_gives_up_at_its_limit():
    host, clock = FileHost(appears_after=1000), Clock()
    assert not devpi_checks.wait_for_path(host, "/run/x.json", 150, every=5, sleep=clock.sleep, clock=clock)
    assert clock.now == 150


def test_the_retry_timers_first_run_is_inside_the_wait():
    """The device test's limit covers the timer's delay after a boot, with its accuracy and a run on top."""
    timer = (Path(__file__).resolve().parents[1] / "ansible" / "roles" / "tmsetup" / "templates" / "network"
             / "tm-network-retry.timer.j2").read_text()
    boot = int(re.search(r"^OnBootSec=(\d+)s$", timer, re.MULTILINE).group(1))
    accuracy = int(re.search(r"^AccuracySec=(\d+)s$", timer, re.MULTILINE).group(1))
    network_tests = (DEVPI_CHECKS.parent / "test_network.py").read_text()
    limit = int(re.search(r"^RETRY_FIRST_RUN_SECONDS = (\d+)", network_tests, re.MULTILINE).group(1))
    assert limit >= boot + accuracy + 30
