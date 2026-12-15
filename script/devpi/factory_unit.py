"""Talk to one unit that is being prepared for someone else: SSH over the bench login, the control app's routes from
this computer, Frigate's running config, and the unit's events.

What it reads can hold a setup code, a password, or a token, so it prints and logs nothing it reads. SSH output is
captured and handed back, and an error names the command's first word and its exit status, never its output.
Every transport is handed in, so the tests run with none.
"""

import importlib.machinery
import importlib.util
import json
import shlex
import subprocess
import sys
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from devlog import DevPiError

SSH_OPTIONS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=accept-new",
               "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4"]
MANIFEST = "/etc/traffic-monitor/manifest.json"
TOKEN = "thingsboard_access_token"
JOB_SECONDS = 180
JOB_EVERY = 2
WAIT_EVERY = 5
EVENT_SQL = ("SELECT start_time, direction_calc, speed_calc FROM events WHERE start_time >= ? AND speed_source = 'radar' "
             "AND direction_calc IN ('inbound', 'outbound') ORDER BY start_time LIMIT 1")
FRIGATE_CONFIG = "curl -fsS --max-time 10 -H 'X-Cache-Bypass: 1' http://127.0.0.1:5000/api/config"
# devpi_checks.db_query's reader: Python's sqlite3, read-only. It takes no parameters, so a value goes in the statement.
READER = ("import json, sqlite3, sys; "
          "con = sqlite3.connect('file:' + sys.argv[1] + '?mode=ro', uri=True); "
          "print(json.dumps(con.execute(sys.argv[2]).fetchall()))")
LIVE_PASS_SECONDS, LIVE_PASS_EVERY, OFF_TRIES = 300, 5, 3
READ_AGAIN = 5  # seconds before Frigate is asked again when it gave no answer to the read-back
POLL_TRIES = 3  # failed polls in a row that fail the pass: one lost read isn't worth another switch-on
CHECKS = Path(__file__).resolve().parent / "tests" / "devpi_checks.py"
_checks = None


def checks():
    """The device tests' helpers (devpi_checks.py), loaded once and only when used: they need PyYAML and pytest."""
    global _checks
    if _checks is None:
        loader = importlib.machinery.SourceFileLoader("devpi_checks_for_factory_unit", str(CHECKS))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        was, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            loader.exec_module(module)
        finally:
            sys.dont_write_bytecode = was
        _checks = module
    return _checks


def event_statement(since):
    """EVENT_SQL with the time in place, as a number."""
    return EVENT_SQL.replace("?", f"{float(since):.3f}")


def _message(answer):
    """The control app's own message from an error answer, or None."""
    body = answer.json() if hasattr(answer, "json") else None
    error = body.get("error") if isinstance(body, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    return message if isinstance(message, str) else None


class ClaimNotSent(DevPiError):
    """The claim failed before it was sent, so the unit didn't take it."""


class ClaimRefused(DevPiError):
    """The unit refused the claim (a 4xx answer), so it didn't take it."""


class ClaimUnanswered(DevPiError):
    """The claim was sent and no answer came back, so whether the unit took it isn't known."""


class ClaimErrored(DevPiError):
    """The claim was answered with an error (a 5xx, which the unit's nginx can send while the control app still
    completes it), so whether the unit took it isn't known."""

    def __init__(self, status):
        super().__init__(f"the claim answered {status}")
        self.status = status


class Unit:
    def __init__(self, name, hostvars, *, run=subprocess.run, request=None, sleep=time.sleep, clock=time.monotonic):
        self.name = name
        self.address = hostvars.get("ansible_host", name)
        self.login = hostvars.get("ansible_user")
        self.key = hostvars.get("ansible_ssh_private_key_file")
        self.port = hostvars.get("ansible_port")
        made = hostvars.get("tm_factory") or {}
        self.system_user = made.get("system_user")
        self.country = made.get("wifi_country")
        self.codedir = hostvars.get("tmsetup_codedir") or "/opt/traffic-monitor"  # devpi_checks.DEFAULT_CODEDIR
        self.expect = hostvars.get("tm_expect") or {}
        self._run, self._request, self.sleep, self.clock = run, request, sleep, clock

    # --- SSH ---------------------------------------------------------------------------------

    def ssh_argv(self):
        argv = ["ssh", *SSH_OPTIONS]
        if self.key:
            argv += ["-i", str(Path(self.key).expanduser())]
        if self.port:
            argv += ["-p", str(self.port)]
        return [*argv, f"{self.login}@{self.address}" if self.login else self.address]

    def ssh(self, command, *, input=None, timeout=60, check=True):
        """Run command on the unit and hand back its CompletedProcess, output captured. With check, a status other
        than 0 is a DevPiError naming the command's first word and the status."""
        word = command.split()[0] if command.split() else "ssh"
        if word == "sudo" and len(command.split()) > 1:
            word = f"sudo {command.split()[1]}"
        try:
            result = self._run([*self.ssh_argv(), command], input=input, capture_output=True, text=True,
                               timeout=timeout)
        except subprocess.TimeoutExpired:
            raise DevPiError(f"{word} on {self.name} didn't end in {timeout:g} s") from None
        if check and result.returncode == 255:
            raise DevPiError(f"ssh to {self.name} failed (exit 255)")
        if check and result.returncode:
            raise DevPiError(f"{word} on {self.name} exited {result.returncode}")
        return result

    def manifest(self):
        """Five values of the install manifest, which holds no secret."""
        text = self.ssh(f"sudo cat {MANIFEST}").stdout
        try:
            data = json.loads(text)
            git, update = data.get("git") or {}, data.get("update") or {}
            return {"tm_version": data.get("tm_version"), "commit": git.get("commit"), "modified": git.get("modified"),
                    "channel": update.get("channel"), "device_id": data.get("device_id")}
        except (ValueError, AttributeError):
            raise DevPiError(f"{self.name}'s manifest isn't the JSON the installer writes") from None

    def setup_code(self):
        """The setup code, from the card the unit prints for root. It goes back to the caller and nowhere else."""
        result = self.ssh("sudo tm-control card --json")
        try:
            card = json.loads(result.stdout)
            claimed, code = card["claimed"], card["setup_code"]
        except (ValueError, KeyError, TypeError):
            raise DevPiError(f"{self.name}'s card isn't the JSON tm-control card --json prints") from None
        if claimed or not code:
            raise DevPiError("the unit's card has no setup code: it is already claimed")
        return code

    def now(self):
        """The unit's clock, Unix seconds."""
        text = self.ssh("date +%s").stdout.strip()
        try:
            return float(text)
        except ValueError:
            raise DevPiError(f"{self.name}'s clock didn't answer with a number") from None

    def detection(self):
        """Each camera's detect.enabled in Frigate's running config, read past its cache; None when Frigate doesn't
        answer, which is never read as off."""
        result = self.ssh(FRIGATE_CONFIG, check=False)
        if result.returncode:
            return None
        try:
            cameras = json.loads(result.stdout).get("cameras")
            return {name: bool((camera.get("detect") or {}).get("enabled")) for name, camera in cameras.items()}
        except (ValueError, AttributeError, TypeError):
            return None

    def events_since(self, since):
        """The first event at or after since with a radar speed and a direction, read-only from tmdb.sqlite."""
        database = f"{self.codedir}/node-red-tm/db/tmdb.sqlite"
        command = (f"sudo python3 -c {shlex.quote(READER)} {shlex.quote(database)} "
                   f"{shlex.quote(event_statement(since))}")
        try:
            rows = json.loads(self.ssh(command).stdout)
        except ValueError:
            raise DevPiError(f"{self.name}'s events couldn't be read") from None
        return rows if isinstance(rows, list) else []

    # --- The control app -------------------------------------------------------------------

    def _ask(self, path, method="GET", cookie=None, body=None):
        request = self._request or checks().request_from_this_machine
        return request(self.address, f"/api/v1{path}", method=method, cookie=cookie, body=body)

    def setup_status(self):
        answer = self._ask("/setup/status")
        status = answer.json() if answer.status == 200 else None
        return status if isinstance(status, dict) and "claimed" in status else None

    def answering(self):
        return self.setup_status() is not None

    def wait_until_answering(self, limit=600):
        deadline = self.clock() + limit
        while True:
            if self.answering():
                return True
            if self.clock() >= deadline:
                return False
            self.sleep(WAIT_EVERY)

    def claim(self, username, password):
        """Claim the unit. The exception says whether it may have taken the claim: ClaimNotSent and ClaimRefused say
        it didn't; anything else, or nothing, says it may have."""
        try:
            status = self.setup_status()
            if status is None:
                raise DevPiError(f"{self.name} doesn't answer")
            code = self.setup_code()
        except DevPiError as exc:
            raise ClaimNotSent(str(exc)) from None
        body = {"setup_code": code, "username": username, "password": password,
                "eula_version": (status.get("eula") or {}).get("version")}
        del code
        answer = self._ask("/setup/claim", "POST", body=body)
        del body
        if not isinstance(answer.status, int):
            raise ClaimUnanswered(f"the claim got {answer.status}")
        if 400 <= answer.status < 500:
            raise ClaimRefused(f"the claim answered {answer.status}")
        if answer.status >= 500:
            raise ClaimErrored(answer.status)
        if answer.status != 201:
            raise DevPiError(f"the claim answered {answer.status}")

    def session(self, username, password):
        """The Cookie header's value for a new session."""
        answer = self._ask("/auth/login", "POST", body={"username": username, "password": password})
        cookie = None
        if answer.status == 200:
            for header in answer.headers.get_all("Set-Cookie") or []:
                pair = header.split(";", 1)[0].strip()
                if pair.startswith("tm_session="):  # devpi_checks.SESSION_COOKIE
                    cookie = pair
        if cookie is None:
            raise DevPiError(f"the login answered {answer.status}")
        return cookie

    def set_token(self, cookie, value):
        """Enter the access token through the control app, then follow its job for at most JOB_SECONDS."""
        answer = self._ask(f"/secrets/{TOKEN}", "POST", cookie=cookie, body={"value": value})
        if answer.status == 422:
            message = _message(answer)
            raise DevPiError(f"the control app refused the token: {message}" if message
                             else "the control app refused the token")
        body = answer.json() if answer.status == 202 else None
        job = body.get("id") if isinstance(body, dict) else None
        if not isinstance(job, str):
            raise DevPiError(f"entering the token answered {answer.status}")
        deadline, last = self.clock() + JOB_SECONDS, "unknown"
        while True:
            answer = self._ask(f"/jobs/{urllib.parse.quote(job, safe='')}", cookie=cookie)
            body = answer.json() if answer.status == 200 else None
            last = body.get("status", last) if isinstance(body, dict) else last
            if last == "succeeded":
                return
            if last == "failed" or self.clock() >= deadline:
                raise DevPiError(f"the job that sets the token is {last}")
            self.sleep(JOB_EVERY)

    def token_set(self, cookie):
        answer = self._ask("/secrets", cookie=cookie)
        body = answer.json() if answer.status == 200 else None
        if not isinstance(body, dict) or not isinstance(body.get("secrets"), list):
            raise DevPiError(f"the secrets list answered {answer.status}")
        return any(isinstance(row, dict) and row.get("name") == TOKEN and row.get("set") is True
                   for row in body["secrets"])

    def cameras(self, cookie):
        """The keys of the enabled entries in config.yml's sensors.cameras, from the Cameras page's list."""
        answer = self._ask("/cameras", cookie=cookie)
        body = answer.json() if answer.status == 200 else None
        if not isinstance(body, dict) or not isinstance(body.get("rows"), list):
            raise DevPiError(f"the cameras list answered {answer.status}")
        return [row["name"] for row in body["rows"]
                if isinstance(row, dict) and isinstance(row.get("name"), str) and row.get("enabled") is True]

    def set_detection(self, cookie, camera, on):
        answer = self._ask(f"/cameras/{urllib.parse.quote(camera, safe='')}/frigate-detection", "PUT", cookie=cookie,
                           body={"enabled": bool(on)})
        return answer.status == 200


# --- The live pass -------------------------------------------------------------------------------

@dataclass(frozen=True)
class LivePass:
    passed: bool
    seconds: float | None  # from detection on to the event's row being read
    off: bool  # detection read back as off for every camera
    why: str  # "", "no event in 300 s", "interrupted", or the failure's words


def _turn_off(unit, cookie, camera):
    """Turn detection off, up to OFF_TRIES times, then read Frigate's own answer. An interrupt here counts as a try
    and never stops the turning off."""
    for _ in range(OFF_TRIES):
        try:
            if unit.set_detection(cookie, camera, False):
                break
        except (Exception, KeyboardInterrupt):  # noqa: BLE001 - every try counts, whatever it raised
            pass
    state = None
    for attempt in range(OFF_TRIES):
        try:
            if attempt:
                unit.sleep(READ_AGAIN)  # a Frigate busy with the switch may not answer at once
            state = unit.detection()
            if state is not None:
                break
        except (Exception, KeyboardInterrupt):  # noqa: BLE001
            state = None
    return state is not None and not any(state.values())


def live_pass(unit, cookie, *, say, limit=LIVE_PASS_SECONDS, every=LIVE_PASS_EVERY):
    """Turn Frigate's detection on for the unit's one camera in use, wait up to limit seconds for an event with a
    direction and a radar speed, and turn detection off again, confirmed in Frigate's own answer, however the wait
    ends. Nothing is turned on for a unit with no camera in use, or more than one."""
    cameras = unit.cameras(cookie)
    if len(cameras) != 1:
        raise DevPiError("the live pass is for a unit with one camera in use")
    camera, since = cameras[0], unit.now()
    passed, seconds, why = False, None, ""
    try:
        try:
            if not unit.set_detection(cookie, camera, True):
                raise DevPiError("detection didn't turn on")
            started = unit.clock()
            say("Detection is on. Move past the unit now.")
            failed_polls = 0
            while True:
                try:
                    found = unit.events_since(since)
                except Exception:  # noqa: BLE001 - counted; the last one is judged below as before
                    failed_polls += 1
                    if failed_polls >= POLL_TRIES:
                        raise
                    found = None
                else:
                    failed_polls = 0
                if found:
                    passed, seconds = True, unit.clock() - started
                    break
                if unit.clock() - started >= limit:
                    why = f"no event in {limit:g} s"
                    break
                unit.sleep(every)
        except KeyboardInterrupt:
            why = "interrupted"
        except DevPiError as exc:
            why = str(exc)
        except Exception as exc:  # noqa: BLE001 - its text could quote what a command printed
            why = f"error ({type(exc).__name__})"
    finally:
        off = _turn_off(unit, cookie, camera)
    return LivePass(passed=passed, seconds=seconds, off=off, why=why)
