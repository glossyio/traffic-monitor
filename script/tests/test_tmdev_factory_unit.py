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
    with pytest.raises(factory_unit.ClaimRefused, match="the claim answered 403") as error:
        unit(runs, requests).claim("bench", "PASSWORD-MARKER")
    assert "MARKER" not in str(error.value)


def test_a_claim_with_no_answer_is_its_own_error_and_a_refusal_isnt():
    runs = Runs({"sudo tm-control card --json": (0, json.dumps({"claimed": False, "setup_code": "CODE-MARKER"}))})
    requests = Requests({("GET", "/api/v1/setup/status"): Answer(200, {"claimed": False, "eula": {"version": "3"}}),
                         ("POST", "/api/v1/setup/claim"): Answer("no answer (TimeoutError)")})
    with pytest.raises(factory_unit.ClaimUnanswered) as error:
        unit(runs, requests).claim("bench", "PASSWORD-MARKER")
    assert "MARKER" not in str(error.value)
    requests = Requests({("GET", "/api/v1/setup/status"): Answer(200, {"claimed": False, "eula": {"version": "3"}}),
                         ("POST", "/api/v1/setup/claim"): Answer(403, {})})
    with pytest.raises(factory_unit.ClaimRefused) as error:
        unit(runs, requests).claim("bench", "PASSWORD-MARKER")
    assert not isinstance(error.value, factory_unit.ClaimUnanswered)


def test_a_claim_answered_with_an_error_may_have_been_taken():
    runs = Runs({"sudo tm-control card --json": (0, json.dumps({"claimed": False, "setup_code": "CODE-MARKER"}))})
    requests = Requests({("GET", "/api/v1/setup/status"): Answer(200, {"claimed": False, "eula": {"version": "3"}}),
                         ("POST", "/api/v1/setup/claim"): Answer(502, {"error": {"message": "CODE-MARKER"}})})
    with pytest.raises(factory_unit.ClaimErrored, match="the claim answered 502") as error:
        unit(runs, requests).claim("bench", "PASSWORD-MARKER")
    assert error.value.status == 502 and "MARKER" not in str(error.value)
    assert not isinstance(error.value, (factory_unit.ClaimRefused, factory_unit.ClaimNotSent))


def test_a_claim_answered_with_another_status_is_neither_a_refusal_nor_unsent():
    runs = Runs({"sudo tm-control card --json": (0, json.dumps({"claimed": False, "setup_code": "CODE-MARKER"}))})
    requests = Requests({("GET", "/api/v1/setup/status"): Answer(200, {"claimed": False, "eula": {"version": "3"}}),
                         ("POST", "/api/v1/setup/claim"): Answer(302, {})})
    with pytest.raises(DevPiError, match="the claim answered 302") as error:
        unit(runs, requests).claim("bench", "PASSWORD-MARKER")
    assert not isinstance(error.value, (factory_unit.ClaimRefused, factory_unit.ClaimNotSent))


@pytest.mark.parametrize("why", ["no status", "no setup code"])
def test_a_claim_that_fails_before_it_is_sent_says_so_and_sends_nothing(why):
    card = {"claimed": False, "setup_code": "CODE-MARKER"} if why == "no status" else {"claimed": True}
    runs = Runs({"sudo tm-control card --json": (0, json.dumps(card))})
    status = Answer(502, {}) if why == "no status" else Answer(200, {"claimed": False, "eula": {"version": "3"}})
    requests = Requests({("GET", "/api/v1/setup/status"): status})
    with pytest.raises(factory_unit.ClaimNotSent) as error:
        unit(runs, requests).claim("bench", "PASSWORD-MARKER")
    assert "MARKER" not in str(error.value)
    assert [sent for sent in requests.sent if sent["method"] == "POST"] == []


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


# --- Task 7: the live pass -------------------------------------------------------------------------

class PassUnit:
    """A Unit stand-in for the live pass: scripted polls, switch answers, and Frigate's read-back."""

    def __init__(self, cameras=("camera_1",), polls=(), on_ok=True, off_answers=(True,), detection=({"cam": False},)):
        self.clock_value = 0.0
        self.cameras_list, self.polls = list(cameras), list(polls)
        self.on_ok, self.off_answers, self.detections = on_ok, list(off_answers), list(detection)
        self.switches, self.polled = [], 0

    def clock(self):
        return self.clock_value

    def sleep(self, seconds):
        self.clock_value += seconds

    def cameras(self, cookie):
        return self.cameras_list

    def now(self):
        return 1000.0

    def set_detection(self, cookie, camera, on):
        self.switches.append((camera, on))
        if on:
            if isinstance(self.on_ok, BaseException):
                raise self.on_ok
            return self.on_ok
        answer = self.off_answers.pop(0) if self.off_answers else False
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def detection(self):
        return self.detections.pop(0) if len(self.detections) > 1 else self.detections[0]

    def events_since(self, since):
        assert since == 1000.0
        self.polled += 1
        poll = self.polls.pop(0) if self.polls else []
        if isinstance(poll, BaseException):
            raise poll
        return poll


def run_pass(one, limit=300, every=5):
    said = []
    result = factory_unit.live_pass(one, "c", say=said.append, limit=limit, every=every)
    return result, said


def test_a_radar_event_ends_the_pass_with_its_time():
    one = PassUnit(polls=[[], [], [[1001.0, "inbound", 21.0]]])
    result, said = run_pass(one)
    assert result == factory_unit.LivePass(passed=True, seconds=10.0, off=True, why="")
    assert said == ["Detection is on. Move past the unit now."]
    assert one.switches == [("camera_1", True), ("camera_1", False)]


def test_no_event_in_five_minutes_is_a_fail_with_detection_off():
    one = PassUnit()
    result, _ = run_pass(one)
    assert result.passed is False and result.why == "no event in 300 s" and result.off is True
    assert one.switches[-1] == ("camera_1", False) and 300 <= one.clock_value <= 305


def test_an_interrupt_during_the_wait_still_turns_detection_off():
    one = PassUnit(polls=[[], KeyboardInterrupt()])
    result, _ = run_pass(one)
    assert result.why == "interrupted" and result.off is True and result.passed is False
    assert one.switches[-1] == ("camera_1", False)


def test_an_error_while_turning_detection_on_still_turns_it_off():
    one = PassUnit(on_ok=factory_unit.DevPiError("the unit doesn't answer"))
    result, said = run_pass(one)
    assert result.passed is False and "doesn't answer" in result.why and said == []
    assert one.switches == [("camera_1", True), ("camera_1", False)]
    one = PassUnit(on_ok=False)
    result, _ = run_pass(one)
    assert result.why == "detection didn't turn on" and one.switches[-1] == ("camera_1", False)


def test_an_unexpected_error_in_the_wait_still_turns_detection_off_and_quotes_nothing():
    one = PassUnit(polls=[ValueError("MARKER")] * factory_unit.POLL_TRIES)
    result, _ = run_pass(one)
    assert one.switches[-1] == ("camera_1", False) and "MARKER" not in result.why and "ValueError" in result.why


def test_a_poll_that_fails_now_and_then_doesnt_fail_the_pass():
    lost = factory_unit.DevPiError("python3 on tm-4f2a didn't end in 60 s")
    one = PassUnit(polls=[lost, [], lost, lost, [[1001.0, "outbound", -9.0]]])
    result, _ = run_pass(one)
    assert result.passed is True and result.off is True


def test_polls_that_fail_three_times_in_a_row_fail_the_pass():
    lost = factory_unit.DevPiError("python3 on tm-4f2a didn't end in 60 s")
    one = PassUnit(polls=[[], lost, lost, lost, [[1001.0, "outbound", -9.0]]])
    result, _ = run_pass(one)
    assert result.passed is False and result.why == "python3 on tm-4f2a didn't end in 60 s" and result.off is True
    assert one.polled == 4 and one.switches[-1] == ("camera_1", False)


def test_detection_that_cant_be_read_back_off_isnt_off():
    assert run_pass(PassUnit(detection=(None,)))[0].off is False
    assert run_pass(PassUnit(detection=({"cam": True, "other": False},)))[0].off is False
    assert run_pass(PassUnit(detection=({"cam": False, "other": False},)))[0].off is True


def test_a_frigate_that_doesnt_answer_the_read_back_is_asked_again_after_a_wait():
    one = PassUnit(polls=[[[1001.0, "outbound", -9.0]]], detection=(None, {"cam": False}))
    result, _ = run_pass(one)
    assert result.off is True
    assert one.clock_value == factory_unit.READ_AGAIN  # the pass itself found its event at once


def test_a_frigate_that_never_answers_the_read_back_is_asked_three_times_and_isnt_off():
    reads = []
    one = PassUnit(polls=[[[1001.0, "outbound", -9.0]]], detection=(None,))
    real = one.detection
    one.detection = lambda: reads.append(1) or real()
    assert run_pass(one)[0].off is False and len(reads) == factory_unit.OFF_TRIES


def test_turning_off_is_tried_three_times():
    one = PassUnit(off_answers=[False, KeyboardInterrupt(), False, True])
    result, _ = run_pass(one)
    assert one.switches.count(("camera_1", False)) == 3
    one = PassUnit(off_answers=[False, True])
    run_pass(one)
    assert one.switches.count(("camera_1", False)) == 2


def test_a_unit_with_two_cameras_in_use_gets_no_pass_and_nothing_is_turned_on():
    for cameras in (("camera_1", "camera_2"), ()):
        one = PassUnit(cameras=cameras)
        with pytest.raises(factory_unit.DevPiError, match="one camera in use"):
            run_pass(one)
        assert one.switches == []
