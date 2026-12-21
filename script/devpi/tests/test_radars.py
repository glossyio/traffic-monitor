"""Radars: on their serial ports, passed to Node-RED at its start, and configured under the expected names; no serial
node switched off, and the ports of the others closed by the flows."""

import json
import re
import shlex

import pytest
from devpi_checks import radar_env_names, read_root_file, require_pii_free

ENV_LINE = re.compile(r"^(TM_RADAR_SERIAL_PORT_0[0-3])=(.*)$", re.MULTILINE)
DEVICES_FILE = "/run/traffic-monitor/node-red-devices.env"


@pytest.fixture
def radars(expect):
    if not expect["radars"]:
        pytest.skip("no radars expected")
    return expect["radars"]


def test_expected_radars_present(host, radars):
    missing = [radar["port"] for radar in radars if not host.file(radar["port"]).exists]
    assert not missing, f"missing radar ports: {missing}; check the USB cables"


def test_no_unexpected_serial_devices(host, expect):
    found = set(host.run("ls /dev/ttyACM* 2>/dev/null").stdout.split())
    extra = sorted(found - {radar["port"] for radar in expect["radars"]})
    assert not extra, f"serial devices not in the inventory: {extra}"


def test_node_red_gets_the_radars(host, expect):
    """Node-RED's unit names no radar port; its last start listed the expected ports and no other, and the running
    container has each of them."""
    unit = host.file("/etc/containers/systemd/node-red-tm.container").content_string
    assert not re.findall(r"^AddDevice=", unit, re.MULTILINE), "node-red-tm.container still names a device"
    devices = host.file(DEVICES_FILE)
    assert devices.exists, (
        f"{DEVICES_FILE} is missing: Node-RED hasn't started with this unit; restart node-red-tm.service")
    listed = set(re.findall(r"--device=(\S+)", devices.content_string))
    expected = {radar["port"] for radar in expect["radars"]}
    assert listed == expected, (
        f"Node-RED's last start listed {sorted(listed)}, expected {sorted(expected)}; restart node-red-tm.service")
    with host.sudo():
        missing = [port for port in sorted(expected)
                   if host.run(f"podman exec node-red-tm test -c {shlex.quote(port)}").rc != 0]
    assert not missing, f"the node-red-tm container doesn't have {missing}"


def test_radar_names_match_ports(host, radars, expect, codedir, node_red_config):
    # Reads only the TM_RADAR_SERIAL_PORT_* lines; the env file also holds secrets.
    with host.sudo():
        lines = host.run(f"grep -E '^TM_RADAR_SERIAL_PORT_0[0-3]=' {codedir}/node-red-tm/node-red-tm.env").stdout
    ports = dict(ENV_LINE.findall(lines))
    configured = (node_red_config.get("sensors") or {}).get("radars") or {}
    problems = []
    for radar in radars:
        name = radar["env_name"]
        if ports.get(name) != radar["port"]:
            problems.append(f"{name} is {ports.get(name)!r} in node-red-tm.env, expected {radar['port']}")
        if not (configured.get(name) or {}).get("enabled"):
            problems.append(f"sensors.radars.{name} isn't enabled in config.yml")
    assert not problems, "; ".join(problems)


# Prints only the serial nodes' id, type, port, and whether each is off, so nothing else in the file is read back.
SERIAL_NODES = """\
import json, sys
nodes = json.load(open(sys.argv[1], encoding="utf-8"))
print(json.dumps([{key: node.get(key) for key in ("id", "type", "serialport", "serial", "d")} for node in nodes
                  if node.get("type") in ("serial-port", "serial in", "serial out", "serial control")]))
"""


def env_ports(host, codedir):
    """Each radar name's port in node-red-tm.env. The file holds secrets, so the Pi sends back only its
    TM_RADAR_SERIAL_PORT_ lines; the caller has checked that the unit is pii_free."""
    with host.sudo():
        lines = host.run(f"grep -E '^TM_RADAR_SERIAL_PORT_0[0-3]=' {codedir}/node-red-tm/node-red-tm.env").stdout
    return {name: port.strip() for name, port in ENV_LINE.findall(lines)}


def test_no_serial_node_is_switched_off(host, expect, codedir):
    """The unit's flows.json is the repo's file: no serial node of any radar name has "d" (Node-RED's "disabled"),
    because the flows open and close each radar's port from config.yml. Only on pii_free units, since it reads under
    the code folder."""
    require_pii_free(expect, "the unit's flows.json")
    with host.sudo():
        nodes = json.loads(host.check_output(
            "python3 -c " + shlex.quote(SERIAL_NODES) + " " + shlex.quote(f"{codedir}/node-red-tm/data/flows.json")))
    ports = {node["id"]: node["serialport"][2:-1] for node in nodes if node["type"] == "serial-port"}
    assert sorted(ports.values()) == radar_env_names()
    off = sorted(ports[node["id"]] if node["type"] == "serial-port" else str(ports.get(node["serial"]))
                 for node in nodes if node["d"] is not None)
    assert not off, f"serial nodes switched off for {off}; re-run tmsetup.sh -t node-red-tm"


# Prints how many lines Node-RED has logged since the given time, then "<line number>:<match>" for each match, in the
# journal's order: only the words looked for come back.
NODE_RED_PORT_LINES = (
    'out=$(journalctl -u node-red-tm.service --since {since} --no-pager -o cat) || exit 3; '
    'printf "%s\\n" "$out" | grep -c .; printf "%s\\n" "$out" | grep -n -o -F -e {error} -e {stopped}'
)
PORTS_SETTLED_S = 30  # the flows close the unused ports a few seconds after config.yml is first read


def test_a_port_that_is_not_there_is_tried_once_then_stopped(host, expect, codedir, node_red_config):
    """Since Node-RED last started, the port of a radar name the host has no radar for, and that config.yml doesn't
    turn on, has at most one "serial port <path> error" line (the serial module tries every port when the flows
    start) and a "<path> stopped" line after it (the flows ended the retries). Only on pii_free units, since it reads
    config.yml and node-red-tm.env's radar lines."""
    require_pii_free(expect, "config.yml and node-red-tm.env's radar lines")
    expected = {radar["env_name"] for radar in expect["radars"]}
    configured = (node_red_config.get("sensors") or {}).get("radars") or {}
    on = {name for name, radar in configured.items() if (radar or {}).get("enabled") is True}
    paths = sorted({port for name, port in env_ports(host, codedir).items()
                    if name not in expected | on and port and not host.file(port).exists})
    if not paths:
        pytest.skip("every radar name has a radar or is turned on")
    with host.sudo():
        since = host.check_output("systemctl show -p ActiveEnterTimestamp --value node-red-tm.service")
        assert since, "node-red-tm.service has no start time; is it running?"
        started = host.check_output("systemctl show -p ActiveEnterTimestampMonotonic --value node-red-tm.service")
        up = float(host.check_output("cat /proc/uptime").split()[0]) - int(started) / 1_000_000
        if up < PORTS_SETTLED_S:
            pytest.skip(f"Node-RED has been up for {up:.0f} s; its ports settle within {PORTS_SETTLED_S} s")
        problems = []
        for path in paths:
            error, stopped = f"serial port {path} error", f"{path} stopped"
            result = host.run(NODE_RED_PORT_LINES.format(since=shlex.quote(since), error=shlex.quote(error),
                                                         stopped=shlex.quote(stopped)))
            assert result.rc != 3, "journalctl failed"
            count, *matches = result.stdout.splitlines() or ["0"]
            assert count != "0", "Node-RED has logged nothing since its start"
            found = [match.split(":", 1)[1] for match in matches]
            if found.count(error) > 1:
                problems.append(f"{path}: {found.count(error)} error lines")
            if not found or found[-1] != stopped:
                problems.append(f"{path}: no stop after its last line")
    assert not problems, f"in Node-RED's journal since it started: {problems}"
