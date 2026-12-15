"""Helpers for the device tests: inventory expectations and read-only probes of the Pi.

Named devpi_checks, not helpers, so it can't collide with another test directory's
module when several run in one pytest session.
"""

import ast
import base64
import email.message
import functools
import json
import re
import shlex
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
import yaml

ROLE_DEFAULTS = Path(__file__).resolve().parents[2] / "ansible" / "roles" / "tmsetup" / "defaults" / "main.yml"
ROLE_VARS = ROLE_DEFAULTS.parents[1] / "vars" / "main.yml"
SET_SECRET_JOB = Path(__file__).resolve().parents[3] / "tm-control" / "jobs" / "tm-job-set-secret"

DEFAULT_CODEDIR = "/opt/traffic-monitor"
DEFAULT_CODEOWNER = "tmadmin"
AI_COPROCESSORS = ("none", "edgetpu_usb", "edgetpu_pci", "hailo8l", "hailo8")
CAMERA_SOURCES = ("csi", "rtsp")
EXPECT_KEYS = {"pii_free", "live_traffic", "ai_coprocessor", "radars", "cameras", "environmental"}
# The /dev/media* device whose model is rpi-hevc-dec, the scan setup used before the udev symlink (#231).
FIND_HEVC = """for device in /dev/media*; do
  udevadm info -a -n "$device" 2>/dev/null | grep -q 'ATTR{model}=="rpi-hevc-dec"' && echo "$device"
done; true"""
# Units with Restart= set, where NRestarts counts crashes since the unit was last started.
RESTARTING_UNITS = ["go2rtc_server.service", "traffic-monitor.service", "frigate.service", "node-red-tm.service",
                    "revproxy.service", "tm-control.service"]
# tm-control's API through nginx, and its session cookie's name (tm_control/core/auth.py COOKIE_NAME)
API = "/api/v1"
SESSION_COOKIE = "tm_session"
UNCLAIMED = ("the unit isn't claimed yet: open http://<pi>/setup, follow setup with the code the installer printed, "
             "then put that admin login in the inventory as tm_control_login")
LOGIN_ATTEMPTS = 4


class Redacted(str):
    """A string, such as the Pi's address or a login, that pytest's output shows only as a placeholder.

    pytest prints a failing test's arguments, and with -l its locals, so a plain value there would show.
    """

    def __new__(cls, value, label):
        self = super().__new__(cls, value)
        self.label = label
        return self

    def __repr__(self):
        return f"<{self.label}>"


@functools.cache
def role_defaults():
    """The tmsetup role's defaults/main.yml, so the tests use the same device paths as the install."""
    return yaml.safe_load(ROLE_DEFAULTS.read_text())


@functools.cache
def role_vars():
    """The tmsetup role's vars/main.yml, for the fixed paths the install uses."""
    return yaml.safe_load(ROLE_VARS.read_text())


def radar_ports():
    return role_defaults()["tmsetup_radar_paths"]


def radar_env_names():
    """node-red-tm.env names the radars TM_RADAR_SERIAL_PORT_00.. in the order of tmsetup_radar_paths."""
    return [f"TM_RADAR_SERIAL_PORT_{index:02d}" for index in range(len(radar_ports()))]


def validate_expect(expect):
    """Check tm_expect for typos and fill in defaults; a bad entry fails every test on that host."""
    if not isinstance(expect, dict):
        pytest.fail("the inventory has no tm_expect for this host (see dev-pis.example.yml)", pytrace=False)
    problems = []
    if unknown := set(expect) - EXPECT_KEYS:
        problems.append(f"unknown keys {sorted(unknown)}")
    if expect.get("ai_coprocessor") not in AI_COPROCESSORS:
        problems.append(f"ai_coprocessor must be one of {', '.join(AI_COPROCESSORS)}")
    for key in ("radars", "cameras", "environmental"):
        entries = expect.get(key) or []
        if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
            problems.append(f"{key} must be a list of mappings, like the ones in dev-pis.example.yml")
            expect = {**expect, key: []}
    for radar in expect.get("radars") or []:
        if radar.get("port") not in radar_ports():
            problems.append(f"radar port {radar.get('port')!r} isn't one of {', '.join(radar_ports())}")
        if radar.get("env_name") not in radar_env_names():
            problems.append(f"radar env_name {radar.get('env_name')!r} isn't one of {', '.join(radar_env_names())}")
    for camera in expect.get("cameras") or []:
        if not camera.get("name"):
            problems.append("a camera has no name")
        if camera.get("source") not in CAMERA_SOURCES:
            problems.append(f"camera {camera.get('name')!r}: source must be one of {', '.join(CAMERA_SOURCES)}")
        elif camera["source"] == "csi" and camera.get("csi_port") not in (0, 1):
            problems.append(f"camera {camera.get('name')!r}: csi_port must be 0 or 1")
    for monitor in expect.get("environmental") or []:
        if not monitor.get("name"):
            problems.append("an environmental monitor has no name")
    if problems:
        pytest.fail("tm_expect in the inventory: " + "; ".join(problems), pytrace=False)
    return {
        "pii_free": bool(expect.get("pii_free")),
        "live_traffic": bool(expect.get("live_traffic")),
        "ai_coprocessor": expect["ai_coprocessor"],
        "radars": expect.get("radars") or [],
        "cameras": expect.get("cameras") or [],
        "environmental": expect.get("environmental") or [],
    }


def detector_name(expect):
    """The detector type the Detection page reports for this unit's inventory entry: Frigate's names for the
    co-processors, and cpu when there is none."""
    kind = expect["ai_coprocessor"]
    return "edgetpu" if kind.startswith("edgetpu") else "hailo8l" if kind.startswith("hailo8") else "cpu"


def require_pii_free(expect, reads="config.yml or tmdb.sqlite"):
    if not expect["pii_free"]:
        pytest.skip(f"reads {reads}; set tm_expect.pii_free: true (bench units only)")


def find_hevc_decoder(host):
    """The /dev/mediaN whose model is rpi-hevc-dec on this boot, found independently of the udev rule."""
    with host.sudo():
        found = host.check_output(FIND_HEVC).split()
    if not found:
        pytest.fail("no /dev/media* device with model rpi-hevc-dec", pytrace=False)
    return found[0]


def frigate_host_devices(host):
    """The host path of every device the running frigate container was given."""
    template = '{{range .HostConfig.Devices}}{{.PathOnHost}}{{"\\n"}}{{end}}'
    with host.sudo():
        return host.check_output(f"podman inspect frigate --format {shlex.quote(template)}").split()


def read_root_file(host, path):
    with host.sudo():
        return host.file(path).content_string


def wait_for_path(host, path, timeout, every=5, sleep=time.sleep, clock=time.monotonic):
    """Whether path exists on the Pi within timeout seconds, looking every few seconds."""
    deadline = clock() + timeout
    while True:
        if host.run(f"test -e {shlex.quote(path)}").rc == 0:
            return True
        if clock() >= deadline:
            return False
        sleep(every)


SCHEMA_RUNNER = "tmdb_migrate.py"


def skip_migration_dropin(unit_text):
    """A drop-in for Node-RED's unit that clears its ExecStartPre list and writes back every line of it but the schema
    runner's, in order and as the unit file holds them, so the other start steps (the hand-over folder, the config.yml
    steps, the device id, the radar ports) still run. ValueError when it can't be sure of the lines."""
    lines = [line for line in unit_text.splitlines() if line.startswith("ExecStartPre=")]
    if any(line.endswith("\\") for line in lines):
        raise ValueError("an ExecStartPre line goes on to the next line, which the drop-in doesn't copy")
    runners = [line for line in lines if SCHEMA_RUNNER in line]
    if len(runners) != 1:
        raise ValueError(f"no ExecStartPre line runs {SCHEMA_RUNNER}" if not runners
                         else f"{len(runners)} ExecStartPre lines run {SCHEMA_RUNNER}")
    return "".join(f"{line}\n" for line in ["[Service]", "ExecStartPre=", *(line for line in lines if line not in runners)])


def start_argvs(show):
    """Each ExecStartPre's command line, in order, from `systemctl show -p ExecStartPre --value`, without the times
    and statuses of its last run."""
    return re.findall(r"argv\[\]=(.*?) ; ignore_errors=", show)


def pi_json(host, url):
    """GET a URL on the Pi itself, so it works whatever ports the pod publishes, and parse the JSON."""
    return json.loads(host.check_output(f"curl -fsS --max-time 10 {shlex.quote(url)}"))


def pi_now(host):
    return float(host.check_output("date +%s"))


def service_active_seconds(host, unit):
    """How long a service has been active, from systemd's monotonic stamp against the Pi's uptime,
    so a jump of the wall clock since the start doesn't change it."""
    entered = int(host.check_output(f"systemctl show -p ActiveEnterTimestampMonotonic --value {unit}"))
    uptime = float(host.check_output("cut -d' ' -f1 /proc/uptime"))
    return uptime - entered / 1e6


def broker_login(host, expect, codedir):
    """The broker login in node-red-tm.env, as Redacted (username, password); each is empty when none is set."""
    if not expect["pii_free"]:
        pytest.skip("reads node-red-tm.env; set tm_expect.pii_free: true (bench units only)")
    with host.sudo():
        text = host.run(f"grep '^TM_MQTT_BROKER_' {codedir}/node-red-tm/node-red-tm.env").stdout
    values = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    return (Redacted(values.get("TM_MQTT_BROKER_USERNAME", ""), "broker username"),
            Redacted(values.get("TM_MQTT_BROKER_PASSWORD", ""), "broker password"))


# Run on the Pi with the topic, the payload in base64, and the port: an MQTT 3.1.1 CONNECT without a login, one QoS 0
# PUBLISH, and a DISCONNECT. Prints the CONNACK code, 0 when the message went out.
PI_MQTT_PUBLISH = """\
import base64, socket, sys
topic, payload, port = sys.argv[1].encode(), base64.b64decode(sys.argv[2]), int(sys.argv[3])

def remaining(length):
    encoded = b''
    while True:
        length, digit = divmod(length, 128)
        encoded += bytes([digit | (0x80 if length else 0)])
        if not length:
            return encoded

s = socket.create_connection(('127.0.0.1', port), timeout=5)
s.sendall(bytes([0x10, 23]) + b'\\x00\\x04MQTT\\x04\\x02\\x00\\x1e\\x00\\x0btmdev-event')
code = s.recv(4)[3]
if code == 0:
    body = len(topic).to_bytes(2, 'big') + topic + payload
    s.sendall(b'\\x30' + remaining(len(body)) + body + b'\\xe0\\x00')
s.close()
print(code)
"""


def publish_on_pi(host, topic, payload, port=1883, wait=0):
    """Publish one QoS 0 message, the payload as JSON, on the Pi's own broker without a login.

    Raises with the CONNACK code when the broker refuses, as it does when a broker login is set. With wait, a broker
    that doesn't answer at all (Node-RED restarting, as it does after an entered secret changes) is tried again every
    second until wait seconds have passed; a refusal is an answer and is never waited out.
    """
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    command = f"python3 -c {shlex.quote(PI_MQTT_PUBLISH)} {shlex.quote(topic)} {encoded} {int(port)}"
    deadline = time.monotonic() + wait
    while True:
        result = host.run(command)
        code = result.stdout.strip()
        if code or time.monotonic() >= deadline:
            break
        time.sleep(1)
    if result.rc != 0 or code != "0":
        raise AssertionError(f"the Pi's broker didn't take the message: CONNACK {code or 'none'}, exit {result.rc}")


# Run on the Pi with the topic to publish an empty message on, the topic to wait on, the port, and the seconds to wait;
# the broker's login, if any, on standard input as two lines (empty when none). An MQTT 3.1.1 client (clean session,
# client id tmdev-ask) subscribes to the second topic at QoS 0, waits for the SUBACK, publishes on the first, and reads
# packets until a PUBLISH on the second topic arrives after the SUBACK or the time is up. Prints one JSON line:
# {"connack": <code>, "cameras": null} when the broker refuses or nothing came, else {"connack": 0, "cameras": {name:
# {"objects": <the list's length, null when it isn't a list>, "detect": <config.detect when a boolean, else null>}}}.
PI_MQTT_ASK = r"""import json, socket, sys, time
ask, wait, port, seconds = sys.argv[1].encode(), sys.argv[2].encode(), int(sys.argv[3]), float(sys.argv[4])
user, password = (sys.stdin.read().split('\n') + ['', ''])[:2]
user, password = user.encode(), password.encode()

def remaining(length):
    encoded = b''
    while True:
        length, digit = divmod(length, 128)
        encoded += bytes([digit | (0x80 if length else 0)])
        if not length:
            return encoded

def text(value):
    return len(value).to_bytes(2, 'big') + value

sock = socket.create_connection(('127.0.0.1', port), timeout=5)
buffer = bytearray()

def take(count, deadline):
    while len(buffer) < count:
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError('timed out')
        sock.settimeout(left)
        try:
            chunk = sock.recv(65536)
        except socket.timeout:
            raise TimeoutError('timed out')
        if not chunk:
            raise ConnectionError('the broker closed the connection')
        buffer.extend(chunk)
    data = bytes(buffer[:count])
    del buffer[:count]
    return data

def packet(deadline):
    first = take(1, deadline)[0]
    length, shift = 0, 0
    while True:
        digit = take(1, deadline)[0]
        length |= (digit & 0x7F) << shift
        shift += 7
        if not digit & 0x80:
            break
        if shift >= 28:
            raise ValueError('a remaining length of more than four bytes')
    return first, take(length, deadline)

def show(code, cameras):
    print(json.dumps({'connack': code, 'cameras': cameras}))

flags = 0x02 | (0x80 if user else 0) | (0x40 if user and password else 0)
body = b'\x00\x04MQTT\x04' + bytes([flags]) + b'\x00\x1e' + text(b'tmdev-ask')
if user:
    body += text(user) + (text(password) if password else b'')
sock.sendall(b'\x10' + remaining(len(body)) + body)
first, body = packet(time.monotonic() + 5)
if first >> 4 != 2 or len(body) != 2:
    raise ValueError('no CONNACK')
if body[1]:
    show(body[1], None)
    sys.exit(0)
body = b'\x00\x01' + text(wait) + b'\x00'
sock.sendall(b'\x82' + remaining(len(body)) + body)
deadline = time.monotonic() + 5
while True:
    first, body = packet(deadline)
    if first >> 4 == 9:
        if len(body) != 3 or body[2] == 0x80:
            raise ValueError('the subscription was refused')
        break
body = text(ask)
sock.sendall(b'\x30' + remaining(len(body)) + body)
payload = None
try:
    deadline = time.monotonic() + seconds
    while payload is None:
        first, body = packet(deadline)
        if first >> 4 != 3:
            continue
        size = int.from_bytes(body[:2], 'big')
        if body[2:2 + size] == wait:
            payload = body[2 + size + (2 if first & 0x06 else 0):]
except TimeoutError:
    pass
sock.sendall(b'\xe0\x00')
sock.close()
if payload is None:
    show(0, None)
    sys.exit(0)
try:
    answer = json.loads(payload)
except ValueError:
    answer = None
cameras = {}
for name, entry in (answer.items() if isinstance(answer, dict) else []):
    entry = entry if isinstance(entry, dict) else {}
    config = entry.get('config')
    detect = config.get('detect') if isinstance(config, dict) else None
    objects = entry.get('objects')
    cameras[name] = {'objects': len(objects) if isinstance(objects, list) else None,
                     'detect': detect if isinstance(detect, bool) else None}
show(0, cameras)
"""


def ask_frigate_on_pi(host, login, wait=5):
    """Ask Frigate for its cameras' activity on the Pi's own broker: publish an empty frigate/onConnect and wait up to
    `wait` seconds for frigate/camera_activity. login is (username, password), each empty when the broker has none.

    Returns {camera: {"objects": count or None, "detect": bool or None}}, or None when no answer came. Raises with the
    CONNACK code when the broker refuses. The login goes to the script on standard input, never as an argument, and
    no message here holds the answer's content. The command and its result, which hold the login, are dropped before
    anything can raise, so pytest -l prints neither.
    """
    user, password = login
    delimiter = "TMDEV_LOGIN_END"
    if any(char in value for value in (user, password) for char in "\r\n") or delimiter in (user, password):
        raise AssertionError("the broker login has a line break the script can't take on standard input")
    command = (f"python3 -c {shlex.quote(PI_MQTT_ASK)} frigate/onConnect frigate/camera_activity 1883 {float(wait)} "
               f"<<'{delimiter}'\n{user}\n{password}\n{delimiter}\n")
    result = host.run(command)
    del command
    stdout, stderr, rc = result.stdout, result.stderr, result.rc
    del result
    try:
        answer = json.loads(stdout.strip())
        code, cameras = answer["connack"], answer["cameras"]
    except (ValueError, KeyError, TypeError):
        last = (stderr.strip().splitlines() or ["no output"])[-1][:200]
        raise AssertionError(f"asking the Pi's broker failed with exit {rc}: {last}") from None
    if code != 0:
        raise AssertionError(f"the Pi's broker didn't take the message: CONNACK {code}, exit {rc}")
    return cameras


PI_FRAME_SIZES = r"""import json, sys, urllib.error, urllib.parse, urllib.request

BASE = "http://127.0.0.1:%s/api" % (sys.argv[1] if len(sys.argv) > 1 else "5000")

def get(url, timeout):
    # Past Frigate's 5 s cache, as the control app asks
    request = urllib.request.Request(url, headers={"X-Cache-Bypass": "1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return answer.status, answer.headers, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read()
    except Exception:
        return 0, {}, b""

def size_of(body):
    # The size is in the first frame header (SOF0-SOF15, except DHT 0xC4, JPG 0xC8, and DAC 0xCC)
    if body[:2] != b"\xff\xd8":
        return None
    at = 2
    while at + 4 <= len(body):
        if body[at] != 0xFF:
            return None
        marker = body[at + 1]
        if marker == 0xFF:
            at += 1
            continue
        if marker in (0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
            at += 2
            continue
        if marker == 0xD9:
            return None
        length = int.from_bytes(body[at + 2:at + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if at + 9 > len(body):
                return None
            return [int.from_bytes(body[at + 7:at + 9], "big"), int.from_bytes(body[at + 5:at + 7], "big")]
        at += 2 + length
    return None

def frame(name, query):
    url = BASE + "/" + urllib.parse.quote(name, safe="") + "/latest.jpg?" + query
    status, headers, body = get(url, 10)
    return {"status": status, "type": headers.get("Content-Type", ""), "bytes": len(body), "size": size_of(body),
            "offline": headers.get("X-Frigate-Offline", "").lower() == "true"}

status, _, body = get(BASE + "/config", 20)
cameras = json.loads(body)["cameras"]
out = []
for name, camera in cameras.items():
    detect = camera.get("detect") or {}
    out.append({"detect": [detect.get("width"), detect.get("height")],
                "clean": frame(name, "quality=95"), "zones": frame(name, "quality=95&zones=1")})
print(json.dumps(out))
"""


def frame_sizes_on_pi(host):
    """Measure the two frames Frigate gives for each camera (the control app's reference picture asks for the same two:
    latest.jpg at quality 95, plain and with zones=1), on the Pi, into memory. Returns one dict for each camera in the
    config's order: {"detect": [w, h], "clean": {...}, "zones": {...}}, each answer with status, type, bytes, size (from
    the JPEG's frame header, or None) and offline. No camera name and no byte of a picture comes back, and nothing is
    written on the Pi. Raises with numbers only."""
    result = host.run(f"python3 -c {shlex.quote(PI_FRAME_SIZES)} 5000")
    stdout, stderr, rc = result.stdout, result.stderr, result.rc
    del result
    try:
        frames = json.loads(stdout.strip())
        if not isinstance(frames, list):
            raise ValueError
    except ValueError:
        # The last line's exception class only: its text could carry a URL, and a URL holds a camera's name
        last = (stderr.strip().splitlines() or ["no output"])[-1].split(":")[0][:80]
        raise AssertionError(f"measuring Frigate's frames failed with exit {rc}: {last}") from None
    return frames


PODMAN_EVENT_FIELDS = ("_CMDLINE", "_SYSTEMD_UNIT", "_PID")


def journal_text(value):
    """A journal JSON field as text: the journal gives a byte array for a value that isn't valid UTF-8, and null
    for one it left out, such as a value over 4096 bytes."""
    if isinstance(value, list):
        return bytes(value).decode(errors="replace")
    return value if isinstance(value, str) else ""


def podman_events(host, event):
    """This boot's journal entries for one of root's Podman events, such as refresh or remove, oldest first. Each is
    a dict with the Podman command (_CMDLINE), the unit it ran in (_SYSTEMD_UNIT), and its process id (_PID), each a
    string, empty when the entry doesn't have it. No entries gives []; a journalctl that fails fails the test."""
    command = (f"journalctl -b -q --no-pager -o json --output-fields={','.join(PODMAN_EVENT_FIELDS)} "
               f"_UID=0 PODMAN_EVENT={shlex.quote(event)}")
    with host.sudo():
        result = host.run(command)
    if result.rc != 0 and result.stderr.strip():
        pytest.fail(f"journalctl couldn't read Podman's {event} events: {result.stderr.strip()}", pytrace=False)
    entries = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    return [{field: journal_text(entry.get(field)) for field in PODMAN_EVENT_FIELDS} for entry in entries]


def db_query(host, codedir, sql):
    """Run one read-only query on the Pi's tmdb.sqlite and return the rows.

    node-red-node-sqlite sets no busy timeout, so a Node-RED write landing during this
    read can fail; keep queries short.
    """
    script = ("import json, sqlite3, sys; "
              "con = sqlite3.connect('file:' + sys.argv[1] + '?mode=ro', uri=True); "
              "print(json.dumps(con.execute(sys.argv[2]).fetchall()))")
    database = f"{codedir}/node-red-tm/db/tmdb.sqlite"
    with host.sudo():
        output = host.check_output(f"python3 -c {shlex.quote(script)} {shlex.quote(database)} {shlex.quote(sql)}")
    return json.loads(output)


# --- tm-control's login, over HTTP from this machine -------------------------------------------------------------
# Logins, cookies, and setup codes stay out of assertion messages: values are Redacted, answers show only their
# status, and comparisons with a login are made into a bool before they're asserted, so pytest can't print them.

def tm_control_login(hostvars):
    """The dev Pi's admin login from the inventory's tm_control_login, as Redacted (username, password).

    Skips when the inventory has none, so the login checks wait until a person has claimed the unit.
    """
    login = hostvars.get("tm_control_login")
    if not login:
        pytest.skip("needs the dev Pi's admin login: claim the unit, then set tm_control_login in the inventory "
                    "(see dev-pis.example.yml)")
    if not isinstance(login, dict) or not login.get("username") or not login.get("password"):
        pytest.fail("tm_control_login in the inventory must be a mapping with username and password", pytrace=False)
    return (Redacted(str(login["username"]), "tm_control_login username"),
            Redacted(str(login["password"]), "tm_control_login password"))


def tm_login_or_none(request):
    """The tm_login fixture's (username, password), or None when the inventory has no tm_control_login."""
    try:
        return request.getfixturevalue("tm_login")
    except pytest.skip.Exception:
        return None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # report the 3xx itself


class Answer:
    """One HTTP answer: status (an int, or a string saying why there was none), headers, and body.

    Its repr shows only the status: the headers can carry a session cookie, and the body a username.
    """

    def __init__(self, status, headers=None, body=b""):
        self.status = status
        self.headers = headers if headers is not None else email.message.Message()
        self.body = body

    def __repr__(self):
        return f"<HTTP {self.status}>"

    def json(self):
        """The body parsed as JSON, or None if it isn't JSON."""
        try:
            return json.loads(self.body)
        except ValueError:
            return None


def request_from_this_machine(address, path, method="GET", cookie=None, body=None, headers=None):
    """Send one request to the Pi's port 80 from this machine and return its Answer. Redirects aren't followed.

    A write (any method but GET and HEAD) is sent as JSON with Origin: http://<address>, as the device's own pages
    send it; tm-control refuses any other write (tm_control/core/csrf.py). A body that is bytes is sent as it is, and
    headers can then name its Content-Type, as the model upload does. Never raises for an HTTP or network error, so
    no traceback shows the cookie or the body.
    """
    # The body goes straight into the request, whose repr doesn't show it: a local holding it as bytes would print
    # under pytest -l, password included.
    data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"http://{address}{path}", method=method, data=data)
    for name, value in (headers or {}).items():
        request.add_header(name, value)
    if cookie is not None:
        request.add_header("Cookie", cookie)
    if method not in ("GET", "HEAD"):
        if not request.has_header("Content-type"):
            request.add_header("Content-Type", "application/json")
        request.add_header("Origin", f"http://{address}")
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=30) as response:
            return Answer(response.status, response.headers, response.read())
    except urllib.error.HTTPError as error:
        return Answer(error.code, error.headers, error.read())
    except (urllib.error.URLError, OSError) as error:
        return Answer(f"no answer ({type(getattr(error, 'reason', error)).__name__})")


def is_claimed(address):
    """Whether the device has an admin, from tm-control's open /setup/status."""
    answer = request_from_this_machine(address, f"{API}/setup/status")
    status = answer.json() if answer.status == 200 else None
    if not isinstance(status, dict) or "claimed" not in status:
        pytest.fail(f"GET {API}/setup/status answered HTTP {answer.status}, not tm-control's status", pytrace=False)
    return bool(status["claimed"])


def session_cookie(answer):
    """The Cookie header value for the session cookie an answer sets (Redacted), or None."""
    for header in answer.headers.get_all("Set-Cookie") or []:
        pair = header.split(";", 1)[0].strip()
        if pair.startswith(SESSION_COOKIE + "="):
            return Redacted(pair, "session cookie")
    return None


def retry_after(answer):
    try:
        return min(max(int(answer.headers.get("Retry-After", "5")), 1), 60)
    except ValueError:
        return 5


def session(address, username, password):
    """Log in over HTTP from this machine, as the login page does, and return the Cookie header value (Redacted).

    Skips while the unit is unclaimed. Waits out the login backoff (429 with Retry-After) a few times, since
    test_login_backs_off leaves this machine's address backing off for a few seconds.
    """
    for _ in range(LOGIN_ATTEMPTS):
        answer = request_from_this_machine(address, f"{API}/auth/login", "POST",
                                           body={"username": username, "password": password})
        if answer.status != 429:
            break
        time.sleep(retry_after(answer))
    if answer.status == 409:
        pytest.skip(UNCLAIMED)
    cookie = session_cookie(answer) if answer.status == 200 else None
    if cookie is None:
        pytest.fail(f"logging in as {username!r} from this machine answered HTTP {answer.status}"
                    + (" without a session cookie" if answer.status == 200 else ""), pytrace=False)
    return cookie


def status_checks(address, cookie):
    """tm-control's status report (GET /status, cached for 5 seconds) as {check id: (status, detail)}.

    Details name cameras, zones, radars, and device paths, never a secret, so a failure may show them.
    """
    answer = request_from_this_machine(address, f"{API}/status", cookie=cookie)
    report = answer.json() if answer.status == 200 else None
    groups = report.get("groups") if isinstance(report, dict) else None
    if not isinstance(groups, list):
        pytest.fail(f"GET {API}/status answered HTTP {answer.status}, not a status report", pytrace=False)
    return {check["id"]: (check["status"], check["detail"]) for group in groups for check in group.get("checks", [])}


def places_state(address, cookie, wait=30):
    """The Location page's places (GET /surveys, admin only) as a dict, once the reconcile has run.

    The status report runs the reconcile, so on a claimed unit it reads "done" as soon as Node-RED answers; this
    asks again for up to `wait` seconds while it reads "waiting_nodered". Fails, without showing the body (which
    holds the places' coordinates), if the answer isn't a places state. Callers keep ids only.
    """
    deadline = time.monotonic() + wait
    while True:
        answer = request_from_this_machine(address, f"{API}/surveys", cookie=cookie)
        state = answer.json() if answer.status == 200 else None
        if not isinstance(state, dict) or not isinstance(state.get("surveys"), list):
            pytest.fail(f"GET {API}/surveys answered HTTP {answer.status}, not the places", pytrace=False)
        if state.get("reconcile") != "waiting_nodered" or time.monotonic() >= deadline:
            return state
        time.sleep(2)


def mounting_state(address, cookie):
    """The place in use's mounting (GET /surveys/<id>/mounting, admin only) as (the place's id, the answer as a dict).

    Fails, without showing the body, when the unit has no place in use or the answer isn't a mounting state. The
    five facts hold no coordinate, name, or description, so a failure may show them; the place's id isn't one either.
    """
    place = places_state(address, cookie).get("in_use")
    if not isinstance(place, str) or not place:
        pytest.fail(f"GET {API}/surveys names no place in use", pytrace=False)
    answer = request_from_this_machine(address, f"{API}/surveys/{place}/mounting", cookie=cookie)
    state = answer.json() if answer.status == 200 else None
    if not isinstance(state, dict) or not isinstance(state.get("sensors"), list):
        pytest.fail(f"GET {API}/surveys/<place in use>/mounting answered HTTP {answer.status}, not a mounting state",
                    pytrace=False)
    return place, state


def tm_internal_token(host):
    """Node-RED's internal token, which tm-control sends with each read of 127.0.0.1:1880/tm-internal/status, read as
    root and Redacted. Never print it; only tests on pii_free units read it."""
    path = f"{role_vars()['tmsetup_secrets_dir']}/node_red_internal_token"
    with host.sudo():
        result = host.run(f"cat {path}")
    token = Redacted(result.stdout.strip() if result.rc == 0 else "", "node_red_internal_token")
    del result
    if not token:
        pytest.fail(f"{path} is missing or empty on the Pi; re-run tmsetup.sh", pytrace=False)
    return token


TM_INTERNAL_STATUS = "http://127.0.0.1:1880/tm-internal/status"
TM_INTERNAL_HEADER = "X-TM-Internal-Token"  # tm_control/adapters/nodered.py


def tm_internal_answer(host, token=None, url=TM_INTERNAL_STATUS, body=None):
    """(HTTP status, JSON body or None) of one of Node-RED's internal endpoints, asked on the Pi with this token or
    none: a GET, or a POST of this JSON body.

    The token is on curl's command line, never under sudo, whose log would keep it; the CommandResult holds it, so it
    stays in here, where neither an assertion nor pytest -l in the test can print it.
    """
    header = "" if token is None else "-H " + shlex.quote(f"{TM_INTERNAL_HEADER}: {token}") + " "
    post = "" if body is None else "-X POST -H 'Content-Type: application/json' -d " + shlex.quote(json.dumps(body)) + " "
    result = host.run(f"curl -s --max-time 10 -w '\\n%{{http_code}}' {header}{post}{url}")
    text, _, status = result.stdout.rpartition("\n")
    del result
    try:
        return status, json.loads(text)
    except ValueError:
        return status, None


# --- The entered secrets (the ThingsBoard token, the Plate Recognizer token and license key) -----------------------

@functools.cache
def set_secret_table():
    """The set-secret job's SECRETS table ({name: {"pattern", "env": [(env file relative to codedir, key)],
    "restart"}}), the one list of which env lines carry each entered secret. Read from the job's source without
    running it, so no __pycache__ lands beside the job, which tmsetup installs."""
    tree = ast.parse(SET_SECRET_JOB.read_text(), filename=str(SET_SECRET_JOB))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(target, "id", None) == "SECRETS" for target in node.targets):
            return ast.literal_eval(node.value)
    raise LookupError(f"{SET_SECRET_JOB} has no SECRETS table")


# Run as root on the Pi with one JSON argument: {"secrets_dir", "codedir", "expected": {name: value}, "entries":
# [[name, env file relative to codedir, key]]}. Prints one line per item, "<label> <state>", and never a value:
# - "secret <name>": the secret's file, stripped as tmsetup and tm-control read it, against the expected value (only
#   ever a test's placeholder): equal, different, or missing (no file);
# - "<env file>:<key>": the last KEY= line, the one podman uses, against the secret's file: equal, different, missing
#   (no such line, or no secret file), or absent (no env file, as for an add-on that isn't installed).
SECRET_STATES = """\
import json, os, sys
request = json.loads(sys.argv[1])
def secret(name):
    try:
        with open(os.path.join(request["secrets_dir"], name), "rb") as file:
            return file.read().strip()
    except FileNotFoundError:
        return None
def env_value(path, key):
    value, prefix = None, key.encode() + b"="
    with open(path, "rb") as file:
        for line in file.read().splitlines():
            if line.startswith(prefix):
                value = line[len(prefix):]
    return value
for name, expected in request["expected"].items():
    found = secret(name)
    print("secret " + name, "missing" if found is None else "equal" if found == expected.encode() else "different")
for name, relpath, key in request["entries"]:
    path = os.path.join(request["codedir"], relpath)
    if not os.path.isfile(path):
        print(relpath + ":" + key, "absent")
        continue
    found, value = secret(name), env_value(path, key)
    state = "missing" if found is None or value is None else "equal" if value == found else "different"
    print(relpath + ":" + key, state)
"""


def entered_secret_states(host, codedir, names, expected=None):
    """{label: state} from SECRET_STATES for these entered secrets' env lines, and for each name in expected
    ({name: placeholder}), its file. Compared on the Pi as root, so no secret leaves it; only a placeholder is ever
    sent to it."""
    table = set_secret_table()
    request = {
        "secrets_dir": role_vars()["tmsetup_secrets_dir"],
        "codedir": codedir,
        "expected": expected or {},
        "entries": [[name, relpath, key] for name in names for relpath, key in table[name]["env"]],
    }
    with host.sudo():
        output = host.check_output(f"python3 -c {shlex.quote(SECRET_STATES)} {shlex.quote(json.dumps(request))}")
    states = dict(line.rsplit(" ", 1) for line in output.splitlines() if " " in line)
    labels = [f"secret {name}" for name in request["expected"]] + [f"{relpath}:{key}"
                                                                   for _, relpath, key in request["entries"]]
    assert sorted(states) == sorted(labels), f"the Pi's comparison didn't cover every item: {sorted(states)}"
    return states
