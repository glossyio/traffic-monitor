"""script/devpi/factory_unit.py: the client for a unit on the bench, and the live pass.

SSH and HTTP are recorders handed to the client: no test reaches a unit or the network. Values are made up.
"""

import importlib.machinery
import importlib.util
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

DEVPI = Path(__file__).resolve().parents[1] / "devpi"
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DEVPI))  # for factory_unit's own `import devlog`


def load(path, name):
    """A module by its path, with no bytecode left beside it."""
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    was, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = was
    return module


factory_unit = load(DEVPI / "factory_unit.py", "factory_unit_for_tests")
DevPiError = factory_unit.DevPiError

HOSTVARS = {"ansible_host": "tm-4f2a.local", "ansible_user": "tmdev", "ansible_ssh_private_key_file": "/keys/tm_dev",
            "tm_factory": {"system_user": "owner", "wifi_country": "US", "carded": "2026-12-10T18:04:05Z"},
            "tm_expect": {"pii_free": True, "cameras": [{"name": "picam_h265"}]}}


class Answer:
    def __init__(self, status, body=None, cookie=None):
        self.status, self.body = status, body
        self.headers = _Headers(cookie)

    def json(self):
        return self.body


class _Headers:
    def __init__(self, cookie):
        self.cookie = cookie

    def get_all(self, name):
        return [f"tm_session={self.cookie}; Path=/; HttpOnly"] if self.cookie and name == "Set-Cookie" else None


class Requests:
    """Answers by (method, path); records every request."""

    def __init__(self, answers):
        self.answers, self.sent = answers, []

    def __call__(self, address, path, method="GET", cookie=None, body=None, headers=None):
        self.sent.append({"address": address, "path": path, "method": method, "cookie": cookie, "body": body})
        answer = self.answers[(method, path)]
        return answer.pop(0) if isinstance(answer, list) else answer


class Runs:
    """SSH stand-in: the remote command (argv's last word) to a CompletedProcess's stdout and status."""

    def __init__(self, answers=None):
        self.answers, self.calls = answers or {}, []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        command = argv[-1]
        for start, (status, stdout) in self.answers.items():
            if command.startswith(start):
                return subprocess.CompletedProcess(argv, status, stdout, "")
        return subprocess.CompletedProcess(argv, 0, "", "")


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def unit(runs=None, requests=None, clock=None):
    clock = clock or Clock()
    return factory_unit.Unit("tm-4f2a", HOSTVARS, run=runs or Runs(), request=requests or Requests({}),
                             sleep=clock.sleep, clock=clock)


def test_ssh_uses_the_units_key_login_and_address_and_accepts_a_new_host_key():
    runs = Runs()
    unit(runs).ssh("true")
    argv, kwargs = runs.calls[0]
    assert argv[0] == "ssh" and argv[-2:] == ["tmdev@tm-4f2a.local", "true"]
    assert ["-i", "/keys/tm_dev"] == argv[argv.index("-i"):argv.index("-i") + 2]
    assert "StrictHostKeyChecking=accept-new" in argv and "BatchMode=yes" in argv
    assert kwargs["capture_output"] is True


def test_ssh_output_is_captured_and_an_error_quotes_none_of_it(capsys):
    runs = Runs({"sudo cat": (3, "MARKER")})
    with pytest.raises(DevPiError) as error:
        unit(runs).ssh("sudo cat /etc/x")
    assert "MARKER" not in str(error.value) and "sudo" in str(error.value) and "3" in str(error.value)
    captured = capsys.readouterr()
    assert "MARKER" not in captured.out + captured.err


def test_ssh_that_runs_out_of_time_is_an_error():
    def slow(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"], output="MARKER")
    with pytest.raises(DevPiError, match="didn't end") as error:
        unit(slow).ssh("sudo true", timeout=5)
    assert "MARKER" not in str(error.value)


def test_the_manifests_five_values():
    manifest = {"tm_version": "0.8.0", "git": {"commit": "a" * 40, "modified": False, "branch": "main"},
                "update": {"channel": "stable", "repo": "x/y"}, "device_id": "tm-0123456789abcdef", "other": 1}
    runs = Runs({f"sudo cat {factory_unit.MANIFEST}": (0, json.dumps(manifest))})
    assert unit(runs).manifest() == {"tm_version": "0.8.0", "commit": "a" * 40, "modified": False,
                                     "channel": "stable", "device_id": "tm-0123456789abcdef"}


def test_a_manifest_that_isnt_json_is_an_error_that_quotes_nothing():
    runs = Runs({"sudo cat": (0, "MARKER{")})
    with pytest.raises(DevPiError) as error:
        unit(runs).manifest()
    assert "MARKER" not in str(error.value)


def test_the_setup_code_comes_from_the_card_and_a_claimed_unit_has_none():
    card = {"hostname": "tm-4f2a", "claimed": False, "setup_code": "CODE-MARKER", "hotspot": None,
            "local_url": "http://tm-4f2a.local/"}
    runs = Runs({"sudo tm-control card --json": (0, json.dumps(card, indent=2))})
    assert unit(runs).setup_code() == "CODE-MARKER"
    runs = Runs({"sudo tm-control card --json": (0, json.dumps({**card, "claimed": True, "setup_code": None}))})
    with pytest.raises(DevPiError, match="already claimed"):
        unit(runs).setup_code()
    runs = Runs({"sudo tm-control card --json": (0, "CODE-MARKER not json")})
    with pytest.raises(DevPiError) as error:
        unit(runs).setup_code()
    assert "MARKER" not in str(error.value)


def test_a_claim_sends_the_code_the_login_and_the_license_version():
    runs = Runs({"sudo tm-control card --json": (0, json.dumps({"claimed": False, "setup_code": "CODE-MARKER"}))})
    requests = Requests({("GET", "/api/v1/setup/status"): Answer(200, {"claimed": False, "eula": {"version": "3"}}),
                         ("POST", "/api/v1/setup/claim"): Answer(201, {})})
    unit(runs, requests).claim("bench", "PASSWORD-MARKER")
    sent = requests.sent[-1]
    assert sent["address"] == "tm-4f2a.local"
    assert sent["body"] == {"setup_code": "CODE-MARKER", "username": "bench", "password": "PASSWORD-MARKER",
                            "eula_version": "3"}


def test_a_refused_claim_says_the_status_and_no_value():
    runs = Runs({"sudo tm-control card --json": (0, json.dumps({"claimed": False, "setup_code": "CODE-MARKER"}))})
    requests = Requests({("GET", "/api/v1/setup/status"): Answer(200, {"claimed": False, "eula": {"version": "3"}}),
                         ("POST", "/api/v1/setup/claim"): Answer(403, {"error": {"message": "CODE-MARKER"}})})
    with pytest.raises(DevPiError, match="the claim answered 403") as error:
        unit(runs, requests).claim("bench", "PASSWORD-MARKER")
    assert "MARKER" not in str(error.value)


def test_a_session_is_the_cookie_the_login_sets():
    requests = Requests({("POST", "/api/v1/auth/login"): Answer(200, {}, cookie="abc")})
    assert unit(requests=requests).session("bench", "PASSWORD-MARKER") == "tm_session=abc"
    assert requests.sent[0]["body"] == {"username": "bench", "password": "PASSWORD-MARKER"}
    requests = Requests({("POST", "/api/v1/auth/login"): Answer(401, {})})
    with pytest.raises(DevPiError, match="401") as error:
        unit(requests=requests).session("bench", "PASSWORD-MARKER")
    assert "MARKER" not in str(error.value)


def test_the_token_goes_in_the_body_and_the_job_is_followed():
    runs = Runs()
    requests = Requests({
        ("POST", "/api/v1/secrets/thingsboard_access_token"): Answer(202, {"id": "j1"}),
        ("GET", "/api/v1/jobs/j1"): [Answer(200, {"status": "queued"}), Answer(200, {"status": "running"}),
                                     Answer(200, {"status": "succeeded"})]})
    unit(runs, requests).set_token("tm_session=abc", "TOKEN-MARKER")
    assert requests.sent[0]["body"] == {"value": "TOKEN-MARKER"} and requests.sent[0]["cookie"] == "tm_session=abc"
    assert [sent["path"] for sent in requests.sent[1:]] == ["/api/v1/jobs/j1"] * 3
    assert all("TOKEN-MARKER" not in " ".join(argv) for argv, _ in runs.calls)


def test_a_job_that_doesnt_succeed_in_time_is_an_error_with_its_last_status():
    requests = Requests({("POST", "/api/v1/secrets/thingsboard_access_token"): Answer(202, {"id": "j1"}),
                         ("GET", "/api/v1/jobs/j1"): Answer(200, {"status": "running"})})
    with pytest.raises(DevPiError, match="running"):
        unit(requests=requests).set_token("c", "TOKEN-MARKER")
    requests = Requests({("POST", "/api/v1/secrets/thingsboard_access_token"): Answer(202, {"id": "j1"}),
                         ("GET", "/api/v1/jobs/j1"): Answer(200, {"status": "failed"})})
    with pytest.raises(DevPiError, match="failed"):
        unit(requests=requests).set_token("c", "TOKEN-MARKER")


def test_a_token_the_control_app_refuses_shows_its_message_only():
    message = "The access token is letters and digits."
    requests = Requests({("POST", "/api/v1/secrets/thingsboard_access_token"): Answer(
        422, {"error": {"code": "validation", "message": message, "detail": None}})})
    with pytest.raises(DevPiError) as error:
        unit(requests=requests).set_token("c", "TOKEN-MARKER")
    assert message in str(error.value) and "MARKER" not in str(error.value)


def test_whether_a_token_is_set_comes_from_the_secrets_list():
    def answer(is_set):
        return Requests({("GET", "/api/v1/secrets"): Answer(200, {"secrets": [
            {"name": "frigate_plus_api_key", "set": True}, {"name": "thingsboard_access_token", "set": is_set}]})})
    assert unit(requests=answer(True)).token_set("c") is True
    assert unit(requests=answer(False)).token_set("c") is False
    with pytest.raises(DevPiError, match="500"):
        unit(requests=Requests({("GET", "/api/v1/secrets"): Answer(500, None)})).token_set("c")


def test_the_cameras_are_the_enabled_entries_keys():
    rows = [{"name": "camera_1", "enabled": True}, {"name": "camera_2", "enabled": False},
            {"name": None, "enabled": None, "frigate_camera": "other"}, {"name": "camera_3", "enabled": True}]
    requests = Requests({("GET", "/api/v1/cameras"): Answer(200, {"frigate": "ok", "rows": rows})})
    assert unit(requests=requests).cameras("c") == ["camera_1", "camera_3"]


def test_detection_is_switched_through_the_cameras_page():
    requests = Requests({("PUT", "/api/v1/cameras/camera_1/frigate-detection"): [Answer(200, {}), Answer(502, {})]})
    assert unit(requests=requests).set_detection("c", "camera_1", True) is True
    assert requests.sent[0]["body"] == {"enabled": True} and requests.sent[0]["cookie"] == "c"
    assert unit(requests=requests).set_detection("c", "camera_1", False) is False


def test_detection_is_read_from_frigate_fresh():
    config = {"cameras": {"picam_h265": {"detect": {"enabled": False}}, "other": {"detect": {"enabled": True}}}}
    runs = Runs({"curl": (0, json.dumps(config))})
    assert unit(runs).detection() == {"picam_h265": False, "other": True}
    command = runs.calls[0][0][-1]
    assert "X-Cache-Bypass: 1" in command and "127.0.0.1:5000/api/config" in command


def test_a_silent_frigate_is_none_not_off():
    assert unit(Runs({"curl": (7, "")})).detection() is None
    assert unit(Runs({"curl": (0, "not json")})).detection() is None
    assert unit(Runs({"curl": (0, json.dumps({"cameras": "x"}))})).detection() is None


def test_the_units_clock():
    assert unit(Runs({"date": (0, "1765000000\n")})).now() == 1765000000.0


def test_answering_follows_the_setup_status():
    requests = Requests({("GET", "/api/v1/setup/status"): [Answer("no answer (URLError)"),
                                                            Answer(200, {"claimed": True}), Answer(502, None)]})
    one = unit(requests=requests)
    assert one.answering() is False and one.answering() is True and one.answering() is False


def test_waiting_for_a_unit_stops_at_the_limit():
    clock = Clock()
    requests = Requests({("GET", "/api/v1/setup/status"): Answer("no answer (URLError)")})
    assert unit(requests=requests, clock=clock).wait_until_answering(limit=60) is False
    assert 60 <= clock.now <= 70
    requests = Requests({("GET", "/api/v1/setup/status"): [Answer(502, None), Answer(200, {"claimed": False})]})
    assert unit(requests=requests).wait_until_answering() is True


def test_the_events_query_names_real_columns_and_picks_the_right_rows(tmp_path):
    database = tmp_path / "tmdb.sqlite"
    connection = sqlite3.connect(database)
    connection.executescript((REPO / "container" / "node-red-tm" / "schema" / "schema.sql").read_text())
    rows = [("a", 1000.5, "inbound", 21.0, "radar"), ("b", 900.0, "outbound", 18.0, "radar"),
            ("c", 1001.0, "inbound", 15.0, "frigate"), ("d", 1002.0, "", 12.0, "radar"),
            ("e", 1003.0, None, 12.0, "radar")]
    connection.executemany("INSERT INTO events (id, start_time, direction_calc, speed_calc, speed_source) "
                           "VALUES (?, ?, ?, ?, ?)", rows)
    connection.commit()
    statement = factory_unit.event_statement(1000.0)
    assert "?" not in statement
    assert connection.execute(statement).fetchall() == [(1000.5, "inbound", 21.0)]


def test_events_since_runs_the_read_only_reader_as_root():
    runs = Runs({"sudo python3": (0, json.dumps([[1000.5, "inbound", 21.0]]))})
    assert unit(runs).events_since(1000.0) == [[1000.5, "inbound", 21.0]]
    command = runs.calls[0][0][-1]
    assert "mode=ro" in command and "/opt/traffic-monitor/node-red-tm/db/tmdb.sqlite" in command
    assert "1000.000" in command


def test_the_device_tests_helpers_load_when_no_request_is_handed_in():
    checks = factory_unit.checks()
    assert checks.API == "/api/v1" and checks.DEFAULT_CODEDIR == unit().codedir
    assert callable(checks.request_from_this_machine)
