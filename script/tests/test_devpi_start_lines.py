"""A helper of the device tests, with no unit: the drop-in that starts Node-RED once without the schema runner
(test_schema_behind_shows_an_error)."""

import importlib.util
import re
from pathlib import Path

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
