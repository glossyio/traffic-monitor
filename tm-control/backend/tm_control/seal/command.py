"""`tm-control seal --name NAME [--bench-login NAME] [--used-unit]`: return a tested unit to its as-installed state,
check it, print its card once, and after the answer that the card is on paper, set the system password, remove the
bench login and the SSH keys, turn SSH off, and power the unit down.

Started from a session, it checks that it is root and was given this unit's name, then starts itself again as the
transient unit tm-seal (systemd-run --wait --pipe), which outlives the session: the card goes to standard output and
nowhere else, progress to standard error and the journal, and the answer comes on standard input.

Nothing about who can log in changes before the answer: the new system password is on the card, and the last step
sets it, then removes the bench login, the SSH keys, and SSH.

Exit statuses: DONE 0, the last step ran; REFUSED 1, refused and nothing changed; NOT_ROOT 2; STOPPED 3, stopped at
the answer (every login and SSH are as they were, so it can run again); FAILED 4, failed after the removing began.
"""

import fcntl
import json
import os
import pwd
import select
import sys
import syslog
import termios
import time
import urllib.error
import urllib.request
from http.client import HTTPException
from pathlib import Path

from tm_control.adapters import nodered
from tm_control.adapters.command import run as run_command
from tm_control.core import card as card_module
from tm_control.core.manifest import ManifestError, load_manifest
from tm_control.core.secrets import THINGSBOARD_ACCESS_TOKEN, Secrets
from tm_control.core.settings import Settings
from tm_control.seal import SealError, accounts, check, facts, refuse, wipe
from tm_control.seal.stores import Layout

UNIT = "tm-seal"
# systemd logs this as it stops the unit at the power-down, after the logs were cleared: without it, the description
# is the command line, which names the bench login.
DESCRIPTION = "Traffic Monitor seal"
ANSWER, ANSWER_SECONDS = "printed", 900
DONE, REFUSED, NOT_ROOT, STOPPED, FAILED = 0, 1, 2, 3, 4
STOP_UNITS = ("tm-control.service", "frigate.service", "node-red-tm.service", "traffic-monitor.service")
START_UNITS = ("traffic-monitor.service", "frigate.service", "node-red-tm.service", "tm-control.service",
               "revproxy.service")
APP_UNITS = ("traffic-monitor.service", "frigate.service", "node-red-tm.service", "revproxy.service",
             "go2rtc_server.service")
STOP_SECONDS, START_SECONDS, STATUS_SECONDS, POWEROFF_SECONDS, HEALTH_SECONDS = 300, 900, 30, 60, 5
MAX_ANSWER = 256  # bytes: a longer line is no answer
MAX_DRAIN = 1 << 20  # bytes discarded before the card at most

NOT_ROOT_LINE = "tm-control: seal must run as root: sudo tm-control seal --name <this unit's name>"
LOCK_HELD = "An install or update is running on this unit."
LOCK_UNREAD = "The seal couldn't open the run lock."
NO_MANIFEST = "The seal couldn't read the control app's manifest."
NO_UNIT = "systemd-run couldn't start the seal as a unit."
HOTSPOT_UP = "The hotspot didn't go down, so the phones that joined it may still be in its leases."
APPS_WOULDNT_STOP = "The apps didn't stop, so they were started again and nothing was removed."
ASK = ("The card is the line on standard output. Any other answer than printed, or none in 15 minutes, stops the "
       "seal before its last step. The system password on the card takes effect in the last step.")
AFTER_PRINTED = ("After printed, the seal sets the system password on the card, removes the bench login (if "
                 "--bench-login named one) and every SSH key, turns SSH off, takes the hotspot down, and powers the "
                 "unit down. It stays off and does not restart: its power light turns red. An SSH session to it ends "
                 "there. To start it sealed, power it on again.")
# Where the seal waits: the cursor stays after it, on its own line, so a person sees it waits for them.
PROMPT = "\nseal: Is the card on paper? Type printed and press Enter: "
STOPPED_LINE = ("Stopped before its last step: every login and SSH are as they were. Run the seal again to finish; it "
                "makes a new setup code and a new system password.")

# What reaches outside the process; tests replace each one.
run = run_command
execvp = os.execvp
geteuid = os.geteuid
account = pwd.getpwnam
accounts_list = pwd.getpwall
clock = time.monotonic
sleep = time.sleep
INPUT_FD = 0
isatty = os.isatty
ROOT = Path("/")


def journal(text: str) -> None:
    try:
        syslog.openlog(UNIT)
        syslog.syslog(syslog.LOG_INFO, text)
    except OSError:
        pass


def prompt() -> None:
    """The question the seal waits at, on standard error with no line end. Not in the journal: say(ASK) is."""
    try:
        sys.stderr.write(PROMPT)
        sys.stderr.flush()
    except (OSError, ValueError):
        pass


def end_prompt_line(answered: bool) -> None:
    """A terminal echoes the Enter of an answer; a pipe, or no answer, leaves the line open, so end it here."""
    try:
        if not (answered and isatty(INPUT_FD)):
            sys.stderr.write("\n")
            sys.stderr.flush()
    except (OSError, ValueError):
        pass


def say(line: str) -> None:
    """A progress line: fixed text, on standard error (a closed stream is passed over) and in the journal."""
    text = f"seal: {line}"
    try:
        print(text, file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass
    journal(text)


def _failed(error: Exception, last: bool = False) -> None:
    # A SealError's text is fixed. Anything else is named by its class alone: its text can't be vouched for.
    reason = str(error) if isinstance(error, SealError) else f"{type(error).__name__} (no words for this failure)"
    say(f"Failed: {reason}" + (" The unit stays up." if last else ""))


def take_lock(path: Path) -> int | None:
    """The run lock tmsetup.sh and tm-update take, held until this process ends; None when another holds it. A
    missing file is made as tmsetup.sh makes it (appended to, never replaced); a link is never opened."""
    if not os.path.lexists(path):
        old = os.umask(0o022)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644))
        finally:
            os.umask(old)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    return fd


def _systemctl(verb: str, units: tuple[str, ...], seconds: float) -> bool:
    try:
        result = run(["systemctl", verb, *units], timeout=seconds)
    except OSError:
        return False
    return result.returncode == 0 and not result.timed_out


def health_status(port: int) -> int | None:
    """GET the control app's health endpoint on the loopback, with no proxy: its status, or None for no answer."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/v1/health", timeout=HEALTH_SECONDS) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code
    except (urllib.error.URLError, HTTPException, OSError, ValueError):
        return None


def node_red_answers(settings: Settings) -> bool:
    try:
        return nodered.status(Secrets(settings.secrets_dir).node_red_internal_token)[0] == 200
    except Exception:  # noqa: BLE001 - no token or no answer: Node-RED isn't answering yet
        return False


def _first_missing(settings: Settings, run) -> str | None:
    for unit in ("tm-control.service", *APP_UNITS):
        try:
            result = run(["systemctl", "is-active", unit], timeout=STATUS_SECONDS)
        except OSError:
            return unit
        if result.stdout.strip() != "active":
            return unit
    if health_status(settings.port) != 200:
        return "the control app's health check"
    if not node_red_answers(settings):
        return "Node-RED's internal status"
    if facts.detection_on() is None:  # the check reads Frigate's running config next
        return "Frigate's API"
    return None


def wait_for_apps(settings: Settings, run, limit: float = 300.0, every: float = 5.0) -> str | None:
    """Wait in rounds until the control app and the units an update waits for are active and the control app, Node-RED,
    and Frigate answer. None when a round passes; otherwise, at the limit, what is still missing."""
    deadline = clock() + limit
    while True:
        missing = _first_missing(settings, run)
        if missing is None:
            return None
        if clock() >= deadline:
            return missing
        sleep(every)


def card_line(card: card_module.Card, *, system_user: str, system_password: str, device_id: str, tm_version: str,
              token_set: bool) -> str:
    """The card as one line of JSON: the keys of `tm-control card --json` and five more."""
    values = json.loads(card_module.render_json(card))
    values.update(system_user=system_user, system_password=system_password, device_id=device_id,
                  tm_version=tm_version, token_set=token_set)
    return json.dumps(values) + "\n"


def drain_input(fd: int) -> None:
    """Discard what is waiting on the input, so a line typed before the card is shown is never taken as the answer:
    flush a terminal's queue, then read while something is waiting, stopping at the end of the input or after
    MAX_DRAIN bytes."""
    try:
        termios.tcflush(fd, termios.TCIFLUSH)
    except (termios.error, OSError, ValueError):
        pass  # not a terminal: a pipe, or a session that has gone
    drained = 0
    try:
        while drained < MAX_DRAIN and select.select([fd], [], [], 0)[0]:
            chunk = os.read(fd, 4096)
            if not chunk:
                return
            drained += len(chunk)
    except (OSError, ValueError):
        pass


def wait_for_answer(fd: int, seconds: float) -> bool:
    """True only for a first line that is ANSWER once stripped. The end of the input, a read error, another word, a
    line longer than MAX_ANSWER, or the time running out is False."""
    deadline = time.monotonic() + seconds
    data = b""
    try:
        while b"\n" not in data:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
                return False
            chunk = os.read(fd, MAX_ANSWER)
            if not chunk:
                break
            data += chunk
            if len(data.split(b"\n", 1)[0]) > MAX_ANSWER:
                return False
    except (OSError, ValueError):
        return False
    try:
        return data.split(b"\n", 1)[0].decode("utf-8").strip() == ANSWER
    except UnicodeDecodeError:
        return False


def seal(settings: Settings, *, name: str, bench_login: str | None = None, used_unit: bool = False,
         in_unit: bool = False) -> int:
    if geteuid() != 0:
        try:
            print(NOT_ROOT_LINE, file=sys.stderr, flush=True)
        except (OSError, ValueError):
            pass
        return NOT_ROOT
    if name.strip().lower() != facts.hostname().strip().lower():
        say(refuse.WRONG_NAME)
        return REFUSED
    if not in_unit:
        argv = ["systemd-run", "--unit", UNIT, "--description", DESCRIPTION, "--collect", "--quiet", "--wait",
                "--pipe", facts.TM_CONTROL, "seal", "--name", name]
        if bench_login:
            argv += ["--bench-login", bench_login]
        if used_unit:
            argv.append("--used-unit")
        try:
            execvp(argv[0], [*argv, "--in-unit"])
        except OSError:
            say(NO_UNIT)
        return REFUSED
    try:
        lock = take_lock(settings.update_dir / "lock")
    except OSError:
        say(LOCK_UNREAD)
        return REFUSED
    if lock is None:
        say(LOCK_HELD)
        return REFUSED
    return _in_unit(settings, name, bench_login, used_unit)  # the lock is held until the process ends


def _in_unit(settings: Settings, name: str, bench_login: str | None, used_unit: bool) -> int:
    try:
        manifest = load_manifest(settings.manifest_path)
    except ManifestError:
        say(NO_MANIFEST)
        return REFUSED
    try:
        system = account(manifest.installing_user)
    except KeyError:
        say(refuse.SYSTEM_ACCOUNT.format(name=manifest.installing_user))
        return REFUSED
    say("Checking the unit.")
    try:
        layout = Layout.of(settings, manifest, Path(system.pw_dir), root=ROOT)
        sentences = refuse.refusals(layout, manifest, settings, name=name, bench_login=bench_login,
                                    used_unit=used_unit, run=run)
        token_was_set = Secrets(layout.secrets_dir).is_set(THINGSBOARD_ACCESS_TOKEN)
    except Exception as error:  # noqa: BLE001 - nothing has changed yet, so it is a refusal
        say(f"The seal couldn't check the unit: {type(error).__name__}. Nothing was changed.")
        return REFUSED
    if sentences:
        for sentence in sentences:
            say(sentence)
        return REFUSED

    say("Stopping the apps.")
    if not _systemctl("stop", STOP_UNITS, STOP_SECONDS):
        _systemctl("start", START_UNITS, START_SECONDS)
        say(APPS_WOULDNT_STOP)
        return REFUSED

    try:
        say("Removing and resetting.")
        wipe.carry_out(layout, manifest, facts.hostname(), run)
        left = wipe.leftovers(layout)
        if left:
            raise SealError(f"Some places still hold data: {', '.join(left)}.")
        say("Starting the apps.")
        if not _systemctl("start", START_UNITS, START_SECONDS):
            raise SealError("The apps didn't start.")
        say("Waiting for the apps.")
        missing = wait_for_apps(settings, run)
        if missing is not None:
            raise SealError(f"The apps didn't all come up: still waiting for {missing}.")
    except Exception as error:  # noqa: BLE001 - every failure here ends the same way, with the apps started again
        _failed(error)
        _systemctl("start", START_UNITS, START_SECONDS)
        return FAILED

    say("Checking its own work.")
    try:
        faults = check.after_start(layout, manifest, settings, token_was_set=token_was_set, run=run)
    except Exception as error:  # noqa: BLE001
        _failed(error)
        return FAILED
    if faults:
        for fault in faults:
            say(fault)
        return FAILED

    try:
        say("Making a new system password.")
        password = accounts.new_password()
        line = card_line(card_module.read_card(settings, claimed=False), system_user=manifest.installing_user,
                         system_password=password, device_id=manifest.device_id, tm_version=manifest.tm_version,
                         token_set=token_was_set)
    except Exception as error:  # noqa: BLE001
        _failed(error)
        return FAILED
    drain_input(INPUT_FD)  # a line typed before the card is not the answer
    try:
        sys.stdout.write(line)
        sys.stdout.flush()
    except (OSError, ValueError):
        pass  # the session has gone, so no answer will come either
    del line
    say(ASK)
    say(AFTER_PRINTED)
    prompt()
    answered = wait_for_answer(INPUT_FD, ANSWER_SECONDS)
    end_prompt_line(answered)
    if not answered:
        del password
        say(STOPPED_LINE)
        return STOPPED

    try:
        say("Setting the system password.")
        try:
            accounts.set_password(manifest.installing_user, password, run)
        finally:
            del password
        if bench_login:
            say("Removing the bench login.")
            accounts.remove_login(bench_login, layout, run)
        homes = [layout.root / Path(entry.pw_dir).relative_to("/") for entry in accounts_list()
                 if Path(entry.pw_dir).is_absolute()]
        say("Removing the SSH keys.")
        accounts.remove_keys(layout, homes)
        left = accounts.key_files(layout, homes)
        if left:
            raise SealError(f"An SSH key file is still there: {', '.join(str(path) for path in left)}.")
        say("Turning SSH off.")
        accounts.ssh_off(run)
        say("Clearing the logs, taking the hotspot down, clearing its leases, and powering down. The unit stays "
            "off until you power it on again.")
        wipe.clear_logs(layout, run)
        if not wipe.hotspot_down(manifest.network.hotspot_profile, run):
            say(HOTSPOT_UP)
        wipe.clear_leases(layout)
        if not _systemctl("poweroff", (), POWEROFF_SECONDS):
            raise SealError("systemd didn't take the request to power down.")
    except Exception as error:  # noqa: BLE001 - a unit that stays up is the sign
        _failed(error, last=True)
        return FAILED
    return DONE
