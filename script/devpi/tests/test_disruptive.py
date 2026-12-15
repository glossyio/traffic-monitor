"""Recovery: the stack comes back after a restart, a reboot, and a reset with no shutdown; the login fails closed and
can be reset; the control app's restart, time, and reboot actions work.

These stop services, reboot or reset the Pi, change its clock or time zone, or reset the unit's tm-control accounts, so
they run only with tmdev.py test --disruptive. Ask the person first. Two of them reboot the Pi, test_reboot_recovers
and test_reboot_from_the_control_app, and test_stack_recovers_after_an_unclean_reset resets it without shutting down.
"""

import hashlib
import io
import json
import re
import secrets
import shlex
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from devpi_checks import (API, RESTARTING_UNITS, Redacted, broker_login, db_query, detector_name,
                          entered_secret_states, find_hevc_decoder, frigate_host_devices, pi_now, podman_events,
                          publish_on_pi, read_root_file, request_from_this_machine, require_pii_free, role_vars,
                          session, skip_migration_dropin, start_argvs, status_checks, tm_login_or_none)

pytestmark = pytest.mark.disruptive

TM_CONTROL_PORT = role_vars()["tmsetup_tm_control_port"]
# A unit is active before its app answers; node-red-tm runs tmdb_migrate.py and then boots Node-RED.
# Only the HTTP status is checked.
APPS_UP = [
    ("Frigate API on port 5000", "curl -fsS -o /dev/null --max-time 10 http://localhost:5000/api/version"),
    ("Node-RED on port 1880", "curl -fsS -o /dev/null --max-time 10 http://localhost:1880/"),
    ("nginx on port 80", "curl -fsS -o /dev/null --max-time 10 http://localhost/"),
    (f"tm-control on port {TM_CONTROL_PORT}",
     f"curl -fsS -o /dev/null --max-time 10 http://localhost:{TM_CONTROL_PORT}{API}/health"),
]
RESTART_TIMEOUT_SECONDS = 5 * 60
REBOOT_TIMEOUT_SECONDS = 10 * 60


def not_ready(host):
    """What isn't back yet, or an empty list once every unit is active and Frigate, Node-RED, and nginx answer."""
    try:
        waiting = [unit for unit in RESTARTING_UNITS
                   if host.run(f"systemctl is-active {unit}").stdout.strip() != "active"]
        if not waiting:
            waiting = [app for app, probe in APPS_UP if host.run(probe).rc != 0]
        return waiting
    except RuntimeError:  # testinfra's SSH failure while the Pi reboots
        return ["SSH (the Pi is still booting)"]


def wait_until_ready(host, timeout):
    deadline = time.monotonic() + timeout
    while waiting := not_ready(host):
        assert time.monotonic() < deadline, f"after {timeout // 60} minutes, still waiting on: {waiting}"
        time.sleep(10)


def test_restart_recovers(host):
    with host.sudo():
        host.check_output("systemctl restart traffic-monitor.service")
    wait_until_ready(host, RESTART_TIMEOUT_SECONDS)


def test_reboot_recovers(host):
    host.ansible("reboot", f"reboot_timeout={REBOOT_TIMEOUT_SECONDS}", become=True, check=False)
    wait_until_ready(host, REBOOT_TIMEOUT_SECONDS)


# Through PID 1, 2 seconds later, so the SSH command returns before the Pi goes down without closing the connection.
# A transient timer may fire up to a minute late unless its accuracy is set.
UNCLEAN_RESET = ("systemd-run --on-active=2 --timer-property=AccuracySec=100ms "
                 "/bin/sh -c 'sync; echo b > /proc/sysrq-trigger'")


def unclean_reset(host):
    """Reset the Pi with no shutdown, as a power loss does, and wait until it boots again."""
    before = boot_id(host)
    assert before, "couldn't read the Pi's boot id"
    with host.sudo():
        host.check_output(UNCLEAN_RESET)
    deadline = time.monotonic() + REBOOT_TIMEOUT_SECONDS
    while boot_id(host) in (before, None):
        assert time.monotonic() < deadline, (
            f"the Pi didn't reset and come back within {REBOOT_TIMEOUT_SECONDS // 60} minutes")
        time.sleep(10)


def test_stack_recovers_after_an_unclean_reset(host):
    """A reset with no shutdown leaves the pod's containers in Podman's state, as a power loss does. The next boot's
    refresh removes them, which is where Podman 5.4.2 can crash (#268). The sync keeps the test about Podman's
    leftovers, not about what the SD card loses."""
    unclean_reset(host)
    wait_until_ready(host, REBOOT_TIMEOUT_SECONDS)
    refreshes = podman_events(host, "refresh")
    assert len(refreshes) == 1, refreshes
    removed = [entry for entry in podman_events(host, "remove") if entry["_PID"] == refreshes[0]["_PID"]]
    assert removed, "the refresh removed no containers, so the reset wasn't unclean"
    assert refreshes[0]["_CMDLINE"], f"the journal doesn't say which command did the refresh: {refreshes[0]}"
    assert " build " not in f"{refreshes[0]['_CMDLINE']} ", refreshes[0]


# Media numbers are handed out lowest-free, so unbinding the decoder and the ISP back end (which holds two)
# and rebinding them in the right order gives the decoder a different number, as a reboot sometimes does (#231).
DRIVERS = {"rpi-hevc-dec": "1000800000.codec", "pispbe": "1000880000.pisp_be"}
HEVC_SYMLINK = role_vars()["tmsetup_hevc_device"]


def bind(host, driver, action):
    host.check_output(f"echo {DRIVERS[driver]} > /sys/bus/platform/drivers/{driver}/{action}")


def test_frigate_follows_the_decoder_after_its_number_changes(host):
    """After the decoder's /dev/media number changes, the symlink and a restarted Frigate follow it."""
    before = find_hevc_decoder(host)
    with host.sudo():
        # The minors these two drivers hold; the camera front end keeps its own and isn't touched.
        # testinfra runs sudo commands with /bin/sh, which has no brace expansion, so both paths are spelled out.
        freed = sorted(int(line.split(":")[1]) for line in host.check_output(
            "cat /sys/bus/platform/devices/1000800000.codec/media*/dev"
            " /sys/bus/platform/devices/1000880000.pisp_be/media*/dev").splitlines())
        decoder_minor = int(host.check_output("cat /sys/bus/platform/devices/1000800000.codec/media*/dev").split(":")[1])
        try:
            # go2rtc's rpicam-vid holds the ISP; Frigate holds the decoder. Stopped inside the try so they always restart.
            host.check_output("systemctl stop frigate.service go2rtc_server.service")
            bind(host, "rpi-hevc-dec", "unbind")
            bind(host, "pispbe", "unbind")
            # Bound first, a driver takes the lowest freed number. The decoder gets it unless it's the one it had;
            # then the ISP back end goes first and takes the two lowest.
            order = ["pispbe", "rpi-hevc-dec"] if decoder_minor == min(freed) else ["rpi-hevc-dec", "pispbe"]
            for driver in order:
                bind(host, driver, "bind")
            host.check_output("udevadm settle")
        finally:
            for driver in DRIVERS:
                if not host.file(f"/sys/bus/platform/drivers/{driver}/{DRIVERS[driver]}").exists:
                    bind(host, driver, "bind")
            host.check_output("systemctl start go2rtc_server.service frigate.service")
    after = find_hevc_decoder(host)
    assert after != before, f"the decoder is still {before}; the rebind didn't change its number"
    assert host.run(f"readlink -f {HEVC_SYMLINK}").stdout.strip() == after
    wait_until_ready(host, RESTART_TIMEOUT_SECONDS)
    assert after in frigate_host_devices(host), f"Frigate was restarted but got {frigate_host_devices(host)}, not {after}"


def proxy_status(host, address, path):
    # Host header as a browser's would be, so the nginx image's stock default.conf (server_name localhost) doesn't answer.
    # host.run, not check_output: when curl can't connect it exits non-zero and still prints 000.
    return host.run(f"curl -s -o /dev/null -w '%{{http_code}}' --max-time 10 -H 'Host: {address}' "
                    f"http://localhost{path}").stdout.strip()


def admin_session_or_none(request, address):
    """The admin's session cookie when the inventory has tm_control_login and the unit is claimed, otherwise None."""
    login = tm_login_or_none(request)
    if login is None:
        return None
    try:
        return session(address, *login)
    except pytest.skip.Exception:  # unclaimed
        return None


def test_home_page_survives_a_stopped_pod(request, host, address):
    """nginx and tm-control run outside the pod, so with the pod stopped the home page loads and the login check
    still answers: /frigate/ is the login redirect without a session, and with the admin's, Frigate's 502."""
    cookie = admin_session_or_none(request, address)  # before the pod stops, though logging in doesn't need it
    expected = ("200", 502 if cookie else 302)
    try:
        with host.sudo():
            host.check_output("systemctl stop traffic-monitor.service")
        statuses = (proxy_status(host, address, "/"),
                    request_from_this_machine(address, "/frigate/", cookie=cookie).status)
        assert statuses == expected, (f"with the pod stopped, / and /frigate/ "
                                      f"({'with' if cookie else 'without'} a session) answered {statuses}")
    finally:
        with host.sudo():
            host.check_output("systemctl start traffic-monitor.service")
        wait_until_ready(host, RESTART_TIMEOUT_SECONDS)


# Makes the network unit's next start fail once, like the Podman panic in #232; its Restart=on-failure then brings it up.
NETWORK_DROPIN = "/run/systemd/system/tmnet-network.service.d/tmdev-fail-once.conf"
NETWORK_FAILED_ONCE = "/run/tmdev-tmnet-failed-once"
FAIL_ONCE = f'[Service]\nExecStartPre=/bin/sh -c "test -e {NETWORK_FAILED_ONCE} || {{ touch {NETWORK_FAILED_ONCE}; exit 1; }}"\n'


def test_pod_starts_after_its_network_unit_fails_once(host):
    """One failed start of tmnet-network.service, as at boot in #232, doesn't keep the pod down."""
    try:
        # Inside the try, so a setup that fails partway is still undone: each cleanup step is safe to run twice.
        with host.sudo():
            host.check_output("systemctl stop traffic-monitor.service tmnet-network.service")
            host.check_output(f"mkdir -p {NETWORK_DROPIN.rsplit('/', 1)[0]} && rm -f {NETWORK_FAILED_ONCE} "
                              f"&& printf %s {shlex.quote(FAIL_ONCE)} > {NETWORK_DROPIN} && systemctl daemon-reload")
            host.run("systemctl start traffic-monitor.service")  # before #232's fix, a dependency job fails here
        deadline = time.monotonic() + 120
        while host.run("systemctl is-active traffic-monitor.service").stdout.strip() != "active":
            assert time.monotonic() < deadline, "the pod didn't start after tmnet-network.service failed once (#232)"
            time.sleep(5)
        assert host.file(NETWORK_FAILED_ONCE).exists, "the drop-in didn't make tmnet-network.service fail"
    finally:
        with host.sudo():
            host.check_output(f"rm -f {NETWORK_DROPIN} {NETWORK_FAILED_ONCE} && systemctl daemon-reload")
            host.check_output("systemctl start tmnet-network.service traffic-monitor.service")
        wait_until_ready(host, RESTART_TIMEOUT_SECONDS)


# The status of a path through nginx, and how many lines of its page name Cockpit's port 9090. Only the two numbers
# come back, not the page.
RESCUE_PAGE = """\
page=$(curl -s --max-time 10 -H {host_header} -w '\\n%{{http_code}}' http://localhost{path})
printf '%s\\n' "$page" | tail -n 1
printf '%s\\n' "$page" | grep -c 9090"""
# The rescue page for a request made on the Pi to http://localhost/, whole: its Cockpit link names the address the
# request went to, through an nginx server-side include of $host. Nothing in it is secret.
RESCUE_PAGE_FROM_LOCALHOST = "curl -s --max-time 10 http://localhost/dashboard/"


def test_app_paths_fail_closed_when_tm_control_is_down(host, address):
    """With tm-control stopped, nginx can't check the login, so app paths answer 503 with the rescue page, which
    says to use Cockpit on port 9090, instead of letting anyone in. The home page still loads, and so does Cockpit at
    the rescue page's link, which names the address the request was sent to."""
    host_header = shlex.quote(f"Host: {address}")
    try:
        with host.sudo():
            host.check_output("systemctl stop tm-control.service")
        # A viewer path and an admin path: each auth snippet has its own error_page
        pages = {path: host.run(RESCUE_PAGE.format(host_header=host_header, path=path)).stdout.split()
                 for path in ("/frigate/", "/nr/")}
        from_localhost = host.run(RESCUE_PAGE_FROM_LOCALHOST).stdout
        home = proxy_status(host, address, "/")
        cockpit = host.run("curl -s -o /dev/null -w '%{http_code}' --max-time 10 http://localhost:9090/").stdout
    finally:
        with host.sudo():
            host.check_output("systemctl start tm-control.service")
        wait_until_ready(host, RESTART_TIMEOUT_SECONDS)
    wrong = {path: found for path, found in pages.items()
             if len(found) != 2 or found[0] != "503" or found[1] == "0"}
    assert not wrong, f"with tm-control stopped, (status, lines naming 9090) per path: {wrong}"
    link = (("http://localhost:9090/" in from_localhost), ("<!--#" in from_localhost))
    assert link == (True, False), ("with tm-control stopped, a request to http://localhost/ got a rescue page with "
                                   "(Cockpit's link naming localhost, an unprocessed include)")
    assert home == "200", f"with tm-control stopped, / answered {home}"
    assert cockpit == "200", f"with tm-control stopped, Cockpit at :9090/ answered {cockpit}"


CODE = r"[A-Z2-9]{4}-[A-Z2-9]{4}"
SETUP_CODE = re.compile(rf"Setup code: ({CODE})")
SETUP_CODE_FILE = f"{role_vars()['tmsetup_etc_dir']}/setup-code"
CODE_HELP = (f"Its setup code is in {SETUP_CODE_FILE} on the Pi (root only): claim it at /setup with the inventory's "
             "tm_control_login, or run `sudo tm-control reset-admin` for a new code")


def reset_admin(host):
    """Run sudo tm-control reset-admin: (exit code, why it failed or None, the new setup code Redacted or None).

    The command's output holds the code, so the CommandResult and the match are deleted here, before anything can
    fail with them in a local for pytest -l to print.
    """
    with host.sudo():
        result = host.run("tm-control reset-admin")
    rc = result.rc
    found = SETUP_CODE.search(result.stdout) if rc == 0 else None
    problem = None if found else (result.stderr.strip().splitlines() or ["no setup code in its output"])[-1]
    del result
    code = Redacted(found[1], "setup code") if found else None
    del found
    return rc, problem, code


def setup_code_from_file(host):
    """The setup code reset-admin wrote to its root-only file on the Pi, Redacted, or None. Never printed."""
    try:
        with host.sudo():
            result = host.run(f"cat {SETUP_CODE_FILE}")
    except RuntimeError:  # testinfra's SSH failure
        return None
    found = re.fullmatch(CODE, result.stdout.strip()) if result.rc == 0 else None
    del result
    code = Redacted(found[0], "setup code") if found else None
    del found
    return code


def claim_again(host, address, login, version, code):
    """Claim the unit with the inventory's login after reset-admin. Returns None when the unit is claimed afterwards,
    by this claim or because the reset never unclaimed it; otherwise why not, saying whether the unit is unclaimed
    or its state is unknown (the Pi didn't answer), and where the code is.

    Without the code from reset-admin's output (it didn't parse, or SSH dropped), it reads the code file instead.
    """
    if code is None:
        code = setup_code_from_file(host)
    if code is not None:
        username, password = login
        status = request_from_this_machine(address, f"{API}/setup/claim", "POST",
                                           body={"setup_code": code, "username": username, "password": password,
                                                 "eula_version": version}).status
        if status == 201:
            return None
        why = f"claiming with the new setup code answered {status}"
    else:
        why = f"couldn't read the new setup code from reset-admin's output or {SETUP_CODE_FILE}"
    answer = request_from_this_machine(address, f"{API}/setup/status")
    state = answer.json() if answer.status == 200 else None
    if not isinstance(state, dict) or "claimed" not in state:
        return (f"{why}; the unit's state is unknown, because GET {API}/setup/status answered {answer.status}. "
                f"If it's unclaimed: {CODE_HELP}")
    if state["claimed"]:
        return None
    return f"{why}; the unit is unclaimed now. {CODE_HELP}"


def test_reset_admin_then_claim(host, address, expect, tm_login):
    """An operator who lost the admin's password runs sudo tm-control reset-admin: every app path then sends the
    browser to /setup, and the new code claims the unit again.

    It claims with the inventory's tm_control_login, so the admin comes back and the tests after this one still log
    in. Sessions made before it end. Deletes every tm-control account on the unit, so pii_free (bench) units only.
    """
    if not expect["pii_free"]:
        pytest.skip("deletes every tm-control account on the unit; set tm_expect.pii_free: true (bench units only)")
    username, password = tm_login
    # Before anything changes: the login must work, or claiming with it afterwards would fail and leave the unit
    # unclaimed. session() skips while the unit is unclaimed.
    session(address, username, password)
    eula = request_from_this_machine(address, f"{API}/setup/eula")
    found = eula.json() if eula.status == 200 else None
    version = found.get("version") if isinstance(found, dict) else None
    assert version, f"GET {API}/setup/eula answered {eula.status} without a version"

    rc, problem, code = None, None, None
    try:
        rc, problem, code = reset_admin(host)
        redirect = request_from_this_machine(address, "/dashboard/")
    finally:
        # Claimed again even when something above fails. A failure here is the one to report: it replaces any
        # other, because the unit is left without an admin.
        unclaimed = claim_again(host, address, tm_login, version, code)
        if unclaimed:
            pytest.fail(unclaimed, pytrace=False)  # keeps the code file, which the message points to
        with host.sudo():
            host.check_output(f"rm -f {SETUP_CODE_FILE}")  # as tmsetup.sh does once the unit is claimed
    assert (rc, problem) == (0, None), "sudo tm-control reset-admin (exit code, problem); the unit is claimed again"
    assert (redirect.status, redirect.headers.get("Location")) == (302, "/setup"), "/dashboard/ after reset-admin"
    dashboard = request_from_this_machine(address, "/dashboard/", cookie=session(address, username, password))
    assert dashboard.status == 200, f"/dashboard/ with the reclaimed admin's session answered {dashboard.status}"


# --- The control app's actions (tm-control M3) ------------------------------------------------------------------------
# Each test logs in for itself: test_reset_admin_then_claim ends the sessions made before it.

UNIT_RESTART_SECONDS = 120  # a restart queued through the API: the unit stops, then starts with a new InvocationID
INVOCATION_ID = re.compile(r"[0-9a-f]{32}")


def invocation(host, unit):
    return host.check_output(f"systemctl show -p InvocationID --value {unit}")


def not_restarted(host, before, timeout):
    """Wait until each unit in before ({unit: its InvocationID}) is active with another InvocationID, for at most
    timeout seconds; the units that aren't."""
    deadline = time.monotonic() + timeout
    while True:
        waiting = [unit for unit, old in before.items()
                   if host.run(f"systemctl is-active {unit}").stdout.strip() != "active"
                   or invocation(host, unit) in ("", old)]
        if not waiting or time.monotonic() >= deadline:
            return waiting
        time.sleep(5)


def post_time(address, cookie, change):
    """POST /time: (HTTP status, the answer's JSON, or an empty dict when it isn't a 200)."""
    answer = request_from_this_machine(address, f"{API}/time", "POST", cookie, change)
    found = answer.json() if answer.status == 200 else None
    return answer.status, found if isinstance(found, dict) else {}


def test_restart_from_the_control_app(host, address, tm_login):
    """An admin's restart from the Status page restarts the unit, through polkit."""
    cookie = session(address, *tm_login)
    before = {"frigate.service": invocation(host, "frigate.service")}
    answer = request_from_this_machine(address, f"{API}/services/frigate.service/restart", "POST", cookie, {})
    assert answer.status == 202, f"POST {API}/services/frigate.service/restart answered {answer.status}"
    waiting = not_restarted(host, before, UNIT_RESTART_SECONDS)
    wait_until_ready(host, RESTART_TIMEOUT_SECONDS)
    assert not waiting, f"{UNIT_RESTART_SECONDS} s after the restart was queued, {waiting} wasn't active again"


STARTING_ROWS = ("apps.frigate.reachable", "apps.frigate.cameras", "apps.go2rtc.streams", "hardware.hevc.passed")
STARTING_WATCH_SECONDS = 100  # from the restart's request; under the control app's FRIGATE_START (120 from active)


def test_a_frigate_restart_shows_no_problem_while_it_starts(host, address, tm_login):
    """While Frigate starts after a restart from the control app, no row that was passing before it reads as a
    problem: the rows say Frigate is starting. Restarts Frigate once."""
    cookie = session(address, *tm_login)
    checks = status_checks(address, cookie)
    watched = [check_id for check_id, (status, _) in checks.items()
               if status == "ok" and (check_id in STARTING_ROWS or check_id.startswith("hardware.detector."))]
    assert watched, "none of the rows was passing before the restart, so there is nothing to watch"
    before = {"frigate.service": invocation(host, "frigate.service")}
    answer = request_from_this_machine(address, f"{API}/services/frigate.service/restart", "POST", cookie, {})
    assert answer.status == 202, f"POST {API}/services/frigate.service/restart answered {answer.status}"
    problems = []
    deadline = time.monotonic() + STARTING_WATCH_SECONDS
    while time.monotonic() < deadline:
        checks = status_checks(address, cookie)
        problems += [(check_id, checks[check_id]) for check_id in watched
                     if checks.get(check_id, ("missing", None))[0] == "error"]
        time.sleep(STATUS_POLL_SECONDS)
    waiting = not_restarted(host, before, UNIT_RESTART_SECONDS)
    wait_until_ready(host, RESTART_TIMEOUT_SECONDS)
    assert not waiting, f"{UNIT_RESTART_SECONDS} s after the restart was queued, {waiting} wasn't active again"
    assert not problems, f"while Frigate started, rows that were passing read as a problem: {problems[:3]}"


def test_frigate_restarting_itself_stays_ok(host, address, tm_login):
    """Frigate restarts itself when its config is saved, which systemd counts as a restart after a failure. Restarted
    through Frigate's own API, as its Save does, the Services row stays ok and says so. A restart from the control app
    then clears the count, so the unit is as before."""
    cookie = session(address, *tm_login)
    before = {"frigate.service": invocation(host, "frigate.service")}
    try:
        host.check_output("curl -sS -o /dev/null --max-time 10 -X POST http://127.0.0.1:5000/api/restart")
        waiting = not_restarted(host, before, UNIT_RESTART_SECONDS)
        assert not waiting, f"{UNIT_RESTART_SECONDS} s after Frigate's own restart, frigate.service wasn't active again"
        count = host.check_output("systemctl show -p NRestarts --value frigate.service")
        assert count != "0", "systemd didn't count Frigate's own restart, so this test can't check the Services row"
        # The report is cached for 5 seconds, and may be from while Frigate was starting.
        found = wait_for_check(address, cookie, "services.frigate.service", "ok", 30)
        assert found[0] == "ok" and "restarted itself" in (found[1] or ""), (
            f"services.frigate.service after Frigate restarted itself: {found}")
    finally:
        # Put NRestarts back to 0, as a person's restart from the Status page would.
        before = {"frigate.service": invocation(host, "frigate.service")}
        request_from_this_machine(address, f"{API}/services/frigate.service/restart", "POST", cookie, {})
        not_restarted(host, before, UNIT_RESTART_SECONDS)
        wait_until_ready(host, RESTART_TIMEOUT_SECONDS)


TOKEN = "thingsboard_access_token"
# A test value, never a real token
TOKEN_PLACEHOLDER = "tmdev-placeholder-0001"
KEY = "frigate_plus_api_key"
# A test value, never a real key, in the format Frigate's PlusApi accepts (77 characters): the same placeholder as
# tm-control's tests, which these can't import
KEY_PLACEHOLDER = "tmdev000-0000-0000-0000-000000000001:0123456789abcdef0123456789abcdef01234567"
JOB_POLL_SECONDS = 2
# The job restarts each unit with a 120-second timeout (RESTART_TIMEOUT in tm-job-set-secret), after its file steps, so
# the wait has headroom and a slow restart shows as the job's own result
JOB_WAIT_SECONDS = UNIT_RESTART_SECONDS + 60


def wait_for_job(address, cookie, job_id, timeout):
    """Read GET /jobs/{id} until the job has succeeded or failed, for at most timeout seconds: (its last status, its
    last log lines). The set-secret job never logs a value."""
    deadline = time.monotonic() + timeout
    while True:
        answer = request_from_this_machine(address, f"{API}/jobs/{job_id}", cookie=cookie)
        job = answer.json() if answer.status == 200 else None
        status = job.get("status") if isinstance(job, dict) else f"HTTP {answer.status}"
        if status in ("succeeded", "failed") or time.monotonic() >= deadline:
            return status, (job.get("log") or [])[-5:] if isinstance(job, dict) else []
        time.sleep(JOB_POLL_SECONDS)


def secret_state(address, cookie, name):
    """GET /secrets' (set, whether the answer still carries an ending: no version from 0.8.0 does) for one entered
    secret, or the HTTP status when it can't be read. Booleans only, never part of a value, so a failure or a skip may
    print it."""
    answer = request_from_this_machine(address, f"{API}/secrets", cookie=cookie)
    found = answer.json() if answer.status == 200 else None
    listed = found.get("secrets") if isinstance(found, dict) else None
    for entry in listed if isinstance(listed, list) else []:
        if entry.get("name") == name:
            return entry.get("set"), entry.get("ends_with") is not None
    return f"HTTP {answer.status}"


def token_state(address, cookie):
    """secret_state for the ThingsBoard token."""
    return secret_state(address, cookie, TOKEN)


def set_secret(host, address, cookie, name, value, restarts, untouched):
    """Set (or, with "", remove) an entered secret through the control app, as the Device page does, and wait for the
    job and the restart of each unit in restarts; each unit in untouched must keep its InvocationID. Fails with what
    went wrong, naming the secret, never its value."""
    before = {unit: invocation(host, unit) for unit in restarts}
    kept = {unit: invocation(host, unit) for unit in untouched}
    action = f"POST {API}/secrets/{name}" if value else f"DELETE {API}/secrets/{name}"
    if value:
        answer = request_from_this_machine(address, f"{API}/secrets/{name}", "POST", cookie, {"value": value})
    else:
        answer = request_from_this_machine(address, f"{API}/secrets/{name}", "DELETE", cookie)
    started = answer.json() if answer.status == 202 else None
    job_id = started.get("id") if isinstance(started, dict) else None
    assert job_id, f"{action} answered {answer.status}"
    status, log = wait_for_job(address, cookie, job_id, JOB_WAIT_SECONDS)
    assert status == "succeeded", f"{action}: the job is {status} after {JOB_WAIT_SECONDS} s; its log ends {log}"
    waiting = not_restarted(host, before, UNIT_RESTART_SECONDS)
    assert not waiting, f"after {action}, {waiting} hadn't restarted"
    wait_until_ready(host, RESTART_TIMEOUT_SECONDS)
    restarted = [unit for unit, old in kept.items() if invocation(host, unit) != old]
    assert not restarted, f"after {action}, {restarted} restarted, which the job shouldn't touch"


def set_token(host, address, cookie, value):
    """Set (or, with "", remove) the ThingsBoard token through the control app, as the Device page does, and wait for
    the job and Node-RED's restart. Fails with what went wrong."""
    set_secret(host, address, cookie, TOKEN, value, ["node-red-tm.service"], [])


def test_set_and_remove_the_thingsboard_token_from_the_control_app(host, address, expect, codedir, tm_login):
    """An admin's Save on the Device page writes the ThingsBoard token's file and node-red-tm.env's line through the
    set-secret job and restarts Node-RED, and Remove empties both. Uses a placeholder, and leaves the token empty, as a
    pii_free unit has it; skips when a token is already set, since it couldn't put it back. The file and the line are
    compared on the Pi."""
    if not expect["pii_free"]:
        pytest.skip("writes the ThingsBoard token's file and node-red-tm.env; set tm_expect.pii_free: true "
                    "(bench units only)")
    cookie = session(address, *tm_login)
    before = token_state(address, cookie)
    if isinstance(before, tuple) and before[0] is True:
        pytest.skip("a ThingsBoard token is already set and can't be restored; remove it on the Device page first")
    assert before == (False, False), f"GET {API}/secrets before the test: {before}"
    del before
    line = "node-red-tm/node-red-tm.env:TM_THINGSBOARD_ACCESS_TOKEN"
    removed = False
    try:
        set_token(host, address, cookie, TOKEN_PLACEHOLDER)
        states = entered_secret_states(host, codedir, [TOKEN], {TOKEN: TOKEN_PLACEHOLDER})
        assert (states[f"secret {TOKEN}"], states[line]) == ("equal", "equal"), (
            f"after Save, (the file against the placeholder, the env line against the file): {states}")
        assert token_state(address, cookie) == (True, False), f"GET {API}/secrets after Save"
        set_token(host, address, cookie, "")
        removed = True
        states = entered_secret_states(host, codedir, [TOKEN], {TOKEN: ""})
        assert (states[f"secret {TOKEN}"], states[line]) == ("equal", "equal"), (
            f"after Remove, (the file against empty, the env line against the file): {states}")
        assert token_state(address, cookie) == (False, False), f"GET {API}/secrets after Remove"
    finally:
        if not removed:  # put the token back to empty, even when Save failed partway; a failure here chains
            try:
                set_token(host, address, cookie, "")
            except AssertionError as error:
                raise AssertionError(f"the placeholder token may still be set; remove it on the Device page ({error})")


def test_set_and_remove_the_frigate_plus_key_from_the_control_app(host, address, expect, codedir, tm_login):
    """An admin's Save on the Device page writes the Frigate+ API key's file and frigate.env's PLUS_API_KEY line
    through the set-secret job and restarts Frigate while Node-RED keeps running, and Remove empties both and restarts
    Frigate again. Uses a placeholder in Frigate's key format, so Frigate accepts it; with no plus:// model set and no
    snapshot submitted, Frigate never contacts Frigate+ with it. Leaves the key empty, as a pii_free unit has it; skips
    when a key is already set, since it couldn't put it back. The file and the line are compared on the Pi. Each step
    restarts Frigate, so the unit doesn't count traffic for about a minute each time."""
    if not expect["pii_free"]:
        pytest.skip("writes the Frigate+ API key's file and frigate.env; set tm_expect.pii_free: true "
                    "(bench units only)")
    cookie = session(address, *tm_login)
    before = secret_state(address, cookie, KEY)
    if isinstance(before, tuple) and before[0] is True:
        pytest.skip("a Frigate+ API key is already set and can't be restored; remove it on the Device page first")
    assert before == (False, False), f"GET {API}/secrets before the test: {before}"
    del before
    line = "frigate/frigate.env:PLUS_API_KEY"
    restarts, untouched = ["frigate.service"], ["node-red-tm.service"]
    removed = False
    try:
        set_secret(host, address, cookie, KEY, KEY_PLACEHOLDER, restarts, untouched)
        states = entered_secret_states(host, codedir, [KEY], {KEY: KEY_PLACEHOLDER})
        assert (states[f"secret {KEY}"], states[line]) == ("equal", "equal"), (
            f"after Save, (the file against the placeholder, the env line against the file): {states}")
        assert secret_state(address, cookie, KEY) == (True, False), f"GET {API}/secrets after Save"
        set_secret(host, address, cookie, KEY, "", restarts, untouched)
        removed = True
        states = entered_secret_states(host, codedir, [KEY], {KEY: ""})
        assert (states[f"secret {KEY}"], states[line]) == ("equal", "equal"), (
            f"after Remove, (the file against empty, the env line against the file): {states}")
        assert secret_state(address, cookie, KEY) == (False, False), f"GET {API}/secrets after Remove"
    finally:
        if not removed:  # put the key back to empty, even when Save failed partway; a failure here chains
            try:
                set_secret(host, address, cookie, KEY, "", restarts, [])
            except AssertionError as error:
                raise AssertionError(f"the placeholder key may still be set; remove it on the Device page ({error})")


# The Detection page's upload, package, and delete, with a placeholder model that no one uses: 16 bytes would break
# Frigate. The sidecar is the repo's synthetic one, as a local model's: no id, and no per-camera counts, which
# must never reach a device.
FIXTURES = Path(__file__).resolve().parents[3] / "tm-control" / "backend" / "tests" / "fixtures"
SIDECAR_FIXTURE = FIXTURES / "model_sidecar.json"
PLACEHOLDER_MODEL = "tmdev-placeholder.tflite"
PLACEHOLDER_SIDECAR = PLACEHOLDER_MODEL + ".json"
PLACEHOLDER_BYTES = bytes(range(16))
OCTET_STREAM = {"Content-Type": "application/octet-stream"}


def placeholder_sidecar(detector):
    """The fixture's sidecar as a local model's for this detector, serialized."""
    record = json.loads(SIDECAR_FIXTURE.read_text())
    record.pop("id", None)
    record.pop("verifiedCounts", None)
    record["name"] = "tmdev placeholder"
    record["supportedDetectors"] = [detector]
    return json.dumps(record, indent=2).encode()


def listed_models(address, cookie):
    """GET /models' models by name; fails when the list can't be read."""
    answer = request_from_this_machine(address, f"{API}/models", cookie=cookie)
    found = answer.json() if answer.status == 200 else None
    models = found.get("models") if isinstance(found, dict) else None
    assert isinstance(models, list), f"GET {API}/models answered {answer.status}, not a model list"
    return {model.get("name"): model for model in models}


def delete_placeholder(address, cookie):
    """Delete the placeholder model if it's listed, whatever state it's in."""
    if PLACEHOLDER_MODEL in listed_models(address, cookie):
        deleted = request_from_this_machine(address, f"{API}/models/{PLACEHOLDER_MODEL}", "DELETE", cookie)
        assert deleted.status == 204, (f"DELETE {API}/models/{PLACEHOLDER_MODEL} answered {deleted.status}; delete the "
                                       "placeholder on the Detection page")


def test_upload_package_and_delete_a_model_from_the_control_app(host, address, expect, tm_login):
    """An admin uploads a placeholder model's sidecar and then its file, the pair is listed complete and usable for the
    unit's detector, its package is a zip of both files and SHA256SUMS that match what was sent and the listed hashes,
    and deleting it removes it. Frigate is never restarted: the placeholder isn't used. Leaves nothing behind, and
    skips when a placeholder from an earlier run is still listed, which this test didn't make."""
    require_pii_free(expect)
    cookie = session(address, *tm_login)
    if PLACEHOLDER_MODEL in listed_models(address, cookie):
        pytest.skip(f"{PLACEHOLDER_MODEL} is already listed; delete it on the Detection page first")
    detector = detector_name(expect)
    sidecar = placeholder_sidecar(detector)
    frigate = invocation(host, "frigate.service")
    sent = {PLACEHOLDER_MODEL: PLACEHOLDER_BYTES, PLACEHOLDER_SIDECAR: sidecar}
    try:
        for filename in (PLACEHOLDER_SIDECAR, PLACEHOLDER_MODEL):
            uploaded = request_from_this_machine(address, f"{API}/models/upload/{filename}", "PUT", cookie,
                                                 sent[filename], OCTET_STREAM)
            assert uploaded.status == 201, f"PUT {API}/models/upload/{filename} answered {uploaded.status}"
        entry = listed_models(address, cookie).get(PLACEHOLDER_MODEL)
        assert entry is not None, f"{PLACEHOLDER_MODEL} isn't listed after both uploads"
        assert (entry.get("complete"), entry.get("usable")) == (True, True), (
            f"the uploaded pair (complete, usable) for detector {detector}: "
            f"({entry.get('complete')}, {entry.get('usable')}); problem: {entry.get('problem')}")
        digests = {name: hashlib.sha256(data).hexdigest() for name, data in sent.items()}
        listed = {file.get("name"): (file.get("size"), file.get("sha256")) for file in entry.get("files", [])}
        assert listed == {name: (len(data), digests[name]) for name, data in sent.items()}, (
            f"the entry's files (name: size, sha256): {listed}")
        package = request_from_this_machine(address, f"{API}/models/{PLACEHOLDER_MODEL}/package", cookie=cookie)
        assert package.status == 200, f"GET {API}/models/{PLACEHOLDER_MODEL}/package answered {package.status}"
        with zipfile.ZipFile(io.BytesIO(package.body)) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        assert sorted(members) == sorted([*sent, "SHA256SUMS"]), f"the package's members: {sorted(members)}"
        assert {name: members[name] for name in sent} == sent, "the package's files differ from what was uploaded"
        sums = dict(reversed(line.split("  ", 1)) for line in members["SHA256SUMS"].decode().splitlines())
        assert sums == digests, f"the package's SHA256SUMS (name: hash) differ from the files': {sums}"
        deleted = request_from_this_machine(address, f"{API}/models/{PLACEHOLDER_MODEL}", "DELETE", cookie)
        assert deleted.status == 204, f"DELETE {API}/models/{PLACEHOLDER_MODEL} answered {deleted.status}"
        assert PLACEHOLDER_MODEL not in listed_models(address, cookie), f"{PLACEHOLDER_MODEL} is still listed"
        assert invocation(host, "frigate.service") == frigate, "frigate.service restarted; nothing here should"
    finally:
        try:
            delete_placeholder(address, cookie)
        except AssertionError as error:
            raise AssertionError(f"the placeholder model may still be there ({error})")


def test_using_a_plus_model_by_id_without_a_key_changes_nothing(host, address, expect, tm_login):
    """With no Frigate+ API key set, an admin's POST /models/plus/<id>/use for a model the device doesn't have is
    refused with 409 no_key, before anything is sent to Frigate's config save or to Frigate+: the download record
    (GET /models "fetch", which lasts until the next download, a successful Use, or a restart) is as it was, and
    frigate.service keeps its invocation. The ID is 32 f's, not a model. Skips when a key is set, since the refusal
    is about the key."""
    require_pii_free(expect)
    cookie = session(address, *tm_login)
    state = secret_state(address, cookie, KEY)
    if state != (False, False):
        pytest.skip(f"the Frigate+ key isn't empty ({state}); remove it on the Detection page first")
    path = f"{API}/models/plus/{'f' * 32}/use"
    frigate = invocation(host, "frigate.service")
    before = request_from_this_machine(address, f"{API}/models", cookie=cookie).json()
    assert isinstance(before, dict), f"GET {API}/models before the POST"
    answer = request_from_this_machine(address, path, "POST", cookie, {})
    found = answer.json() if answer.status == 409 else None
    error = found.get("error") if isinstance(found, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    assert (answer.status, code) == (409, "no_key"), f"POST {path} with no key (status, code)"
    listed = request_from_this_machine(address, f"{API}/models", cookie=cookie).json()
    assert isinstance(listed, dict) and listed.get("fetch") == before.get("fetch"), (
        f"GET {API}/models: the download record changed from {before.get('fetch')} to {listed.get('fetch')}")
    assert invocation(host, "frigate.service") == frigate, "frigate.service restarted; nothing here should"


# POST /time's restarting after a new time zone (CONTAINERS in tm_control/modules/time/router.py)
ZONE_UNITS = ["traffic-monitor.service", "revproxy.service"]
TEST_ZONES = ["Pacific/Auckland", "UTC", "America/Los_Angeles"]
# Node-RED starts each log line with its own time, in its container's zone ("28 Oct 14:41:35 - [info] ..."). This keeps
# each such line's journal time, in seconds since the epoch, and Node-RED's time, and nothing else: a line can quote
# the broker password.
NODE_RED_TIMES = r"s/^([0-9]+)\.[0-9]+ .*: [0-9]{1,2} [A-Z][a-z]{2} ([0-9]{2}:[0-9]{2}:[0-9]{2}) - \[.*/\1 \2/p"
CLOCK_SLACK_SECONDS = 60
API_UP_SECONDS = 120  # nginx and tm-control back after a time zone change, before the zone is put back


def device_zone(host):
    return host.check_output("timedatectl show -p Timezone --value")


def other_zone(zone):
    """A test zone whose offset from UTC isn't zone's now, so a container still in zone shows in its log times."""
    now = datetime.now(UTC)
    offset = now.astimezone(ZoneInfo(zone)).utcoffset()
    return next(test_zone for test_zone in TEST_ZONES if now.astimezone(ZoneInfo(test_zone)).utcoffset() != offset)


def node_red_clock_offsets(host, invocation_id, zone):
    """For Node-RED's last log lines in this run of node-red-tm.service: how many seconds the time Node-RED wrote is
    from the journal's time for the line, read in zone."""
    assert INVOCATION_ID.fullmatch(invocation_id), "node-red-tm.service has no invocation ID"
    with host.sudo():
        output = host.check_output(f"journalctl _SYSTEMD_INVOCATION_ID={invocation_id} -o short-unix --no-pager "
                                   f"| sed -nE {shlex.quote(NODE_RED_TIMES)} | tail -n 5")
    offsets = []
    for line in output.splitlines():
        epoch, clock = line.split()
        journal = datetime.fromtimestamp(int(epoch), ZoneInfo(zone))
        hours, minutes, seconds = map(int, clock.split(":"))
        logged = hours * 3600 + minutes * 60 + seconds
        difference = logged - (journal.hour * 3600 + journal.minute * 60 + journal.second)
        offsets.append((difference + 43200) % 86400 - 43200)  # a line logged across midnight
    return offsets


def api_answers(host, address, timeout):
    """Whether tm-control answers through nginx within timeout seconds: all that a request to the API needs. The apps
    in the pod may still be down."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            if proxy_status(host, address, f"{API}/health") == "200":
                return True
        except RuntimeError:  # testinfra's SSH failure
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(5)


def restore_zone(host, address, cookie, zone):
    """Put the device's time zone back through the API, as a person would, or, when that fails or the containers don't
    restart, with timedatectl and a restart of the containers. Only then wait for the whole stack: a container that
    didn't come back after the change mustn't keep the zone from being restored."""
    if device_zone(host) == zone:
        return
    restored = False
    if api_answers(host, address, API_UP_SECONDS):
        try:
            before = {unit: invocation(host, unit) for unit in ZONE_UNITS}
            status, _ = post_time(address, cookie, {"timezone": zone})
            if status == 200:
                restored = not not_restarted(host, before, UNIT_RESTART_SECONDS) and device_zone(host) == zone
        except Exception:  # anything that went wrong here: the fallback below does it instead
            restored = False
    if not restored:
        with host.sudo():
            host.check_output(f"timedatectl set-timezone {shlex.quote(zone)}")
            host.check_output("systemctl restart " + " ".join(ZONE_UNITS))
    assert device_zone(host) == zone, "the device's time zone wasn't restored; set it on the Date and time page"
    wait_until_ready(host, RESTART_TIMEOUT_SECONDS)


def test_timezone_change_restarts_the_containers(host, address, tm_login):
    """A new time zone from the Date and time page restarts the pod and nginx, so the containers see it: Node-RED's
    log times match the journal's, read in the new zone. The original zone is put back afterwards, which restarts
    them again."""
    cookie = session(address, *tm_login)
    original = device_zone(host)
    zone = other_zone(original)
    before = {unit: invocation(host, unit) for unit in [*ZONE_UNITS, "node-red-tm.service"]}
    try:
        status, result = post_time(address, cookie, {"timezone": zone})
        assert status == 200, f"POST {API}/time with the time zone {zone} answered {status}"
        restarting = result.get("restarting")
        assert sorted(restarting or []) == sorted(ZONE_UNITS), f"POST {API}/time's restarting is {restarting}"
        waiting = not_restarted(host, before, UNIT_RESTART_SECONDS)
        assert device_zone(host) == zone, f"timedatectl doesn't show {zone}"
        assert not waiting, f"{UNIT_RESTART_SECONDS} s after the time zone changed, {waiting} hadn't restarted"
        wait_until_ready(host, RESTART_TIMEOUT_SECONDS)
        offsets = node_red_clock_offsets(host, invocation(host, "node-red-tm.service"), zone)
        assert offsets, "Node-RED has logged no line with its own time since it restarted"
        assert all(abs(offset) <= CLOCK_SLACK_SECONDS for offset in offsets), (
            f"Node-RED's log times are {offsets} s from the journal's read in {zone}: its container is in another zone")
    finally:
        restore_zone(host, address, cookie, original)


TIME_AHEAD_SECONDS = 120
TIME_SLACK_SECONDS = 5
FEED_BACK_SECONDS = 90  # Frigate's restart, then its first frames from go2rtc


NTP_READ_SECONDS = 10


def iso(epoch):
    return datetime.fromtimestamp(epoch, UTC).isoformat()


def ntp_enabled(address, cookie):
    """Whether GET /time shows NTP on within NTP_READ_SECONDS."""
    deadline = time.monotonic() + NTP_READ_SECONDS
    while True:
        answer = request_from_this_machine(address, f"{API}/time", cookie=cookie)
        state = answer.json() if answer.status == 200 else None
        if isinstance(state, dict) and (state.get("ntp") or {}).get("enabled") is True:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(2)


def test_set_time_from_the_api(host, address, expect, tm_login):
    """With NTP off, the time an admin sets from the browser becomes the device's. The test sets it 2 minutes ahead,
    which restarts Frigate, waits for the feed to be back, then sets it back, which restarts nothing, and turns NTP on
    again; a unit with a time source then resyncs."""
    if not expect["pii_free"]:
        pytest.skip("changes the device's clock; set tm_expect.pii_free: true (bench units only)")
    cookie = session(address, *tm_login)
    answer = request_from_this_machine(address, f"{API}/time", cookie=cookie)
    state = answer.json() if answer.status == 200 else None
    assert isinstance(state, dict), f"GET {API}/time answered {answer.status}"
    if (state.get("ntp") or {}).get("enabled") is not True:
        pytest.skip("NTP is off on this unit; the test turns it off and back on")
    moved = fell_back = False
    back = None  # the step back's restarting, when it answered 200
    try:
        status, _ = post_time(address, cookie, {"ntp": False})
        assert status == 200, f"POST {API}/time turning NTP off answered {status}"
        before = {"frigate.service": invocation(host, "frigate.service")}
        target = int(pi_now(host)) + TIME_AHEAD_SECONDS
        status, result = post_time(address, cookie, {"time": iso(target)})
        moved = status == 200
        assert status == 200, f"POST {API}/time with a time answered {status}"
        assert result.get("time_kept_from_ntp") is False, "with NTP off, the device kept its own time"
        off = pi_now(host) - target
        assert abs(off) <= TIME_SLACK_SECONDS, f"the Pi's clock is {off:.0f} s from the time that was set"
        assert result.get("restarting") == ["frigate.service"], "a 2-minute step ahead should restart Frigate"
        waiting = not_restarted(host, before, UNIT_RESTART_SECONDS)
        assert not waiting, f"{UNIT_RESTART_SECONDS} s after the clock moved ahead, frigate.service hadn't restarted"
        for check_id in ("apps.go2rtc.streams", "apps.frigate.cameras"):
            found = wait_for_check(address, cookie, check_id, "ok", FEED_BACK_SECONDS)
            assert found[0] == "ok", f"{check_id} {FEED_BACK_SECONDS} s after Frigate restarted: {found}"
    finally:
        # Each step runs even when the one before it fails. Whether NTP is back on is the Pi's word, not the API's.
        try:
            if moved:  # back to about the right time, for a unit without a time source
                status, result = post_time(address, cookie, {"time": iso(int(pi_now(host)) - TIME_AHEAD_SECONDS)})
                if status == 200:
                    back = result.get("restarting")
        finally:
            try:
                post_time(address, cookie, {"ntp": True})
            finally:
                if host.run("timedatectl show -p NTP --value").stdout.strip() != "yes":
                    with host.sudo():
                        host.check_output("timedatectl set-ntp true")
                    fell_back = True
    assert not fell_back, f"POST {API}/time didn't turn NTP back on; it was turned on with timedatectl"
    assert ntp_enabled(address, cookie), f"GET {API}/time doesn't show NTP on {NTP_READ_SECONDS} s after it was"
    assert back in (None, []), f"setting the clock back restarted {back}"


# The feed recovery (issue 288). Its rule rests on how Frigate and go2rtc behave: a capture that stops keeps its last
# camera_fps in Frigate's stats, a camera turned off shows in Frigate's /api/config, and go2rtc lists a stream's readers
# as consumers. Nothing ties those to the control app off the device, so run these two on every Frigate or go2rtc pin
# bump. Neither turns on detection, snapshots, or recording, and neither reads an image.
FRIGATE_UNIT = "frigate.service"
FRIGATE_CONTAINER = "frigate"  # ContainerName= in container/frigate/frigate.container.j2
GO2RTC_STREAM = re.compile(r":8554/([^?#]+)")  # STREAM in tm-control's modules/apps/feed.py
CAMERAS_CHECK = "apps.frigate.cameras"
FEED_WORKING_SECONDS = 120  # a camera read through go2rtc gets frames and is read, after Frigate's (re)start
FEED_STUCK_SECONDS = 90  # from the SIGSTOP until go2rtc drops the reader and the Cameras row says so (bench: ~45 s)
# From then until the feed recovery restarts Frigate: up to 30 s to its first stuck reading, 120 s of stuck readings,
# and the restart itself (about 15 s on the bench; Podman stops a container within 10 s), with a minute to spare.
FEED_RESTART_SECONDS = 240
FEED_RECOVERED_SECONDS = 120  # from the restart until the feed is read again and the row says the device restarted it
CAMERA_OFF_SECONDS = 180  # longer than the 2 minutes, with a reading's 30 s on either side
HEALTH_SECONDS = 60


def pi_json_or_none(host, url, fresh=False):
    """GET a URL on the Pi and parse the JSON; None while it doesn't answer (Frigate restarting). fresh reads past
    Frigate's API cache."""
    header = "-H 'X-Cache-Bypass: 1' " if fresh else ""
    result = host.run(f"curl -fsS --max-time 10 {header}{shlex.quote(url)}")
    if result.rc != 0:
        return None
    try:
        found = json.loads(result.stdout)
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def detect_stream(camera_config):
    """The go2rtc stream a Frigate camera's detect input reads, or None, as tm-control's feed.detect_stream."""
    for stream_input in (camera_config.get("ffmpeg") or {}).get("inputs") or []:
        if isinstance(stream_input, dict) and "detect" in (stream_input.get("roles") or []):
            found = GO2RTC_STREAM.search(str(stream_input.get("path", "")))
            return found[1] if found else None
    return None


def camera_feed(host, camera):
    """Numbers only: the camera's switch and detection in Frigate's running config, its camera_fps and capture_pid,
    its detect stream, and how many readers go2rtc lists on it (None when go2rtc doesn't list it or an answer didn't
    come)."""
    config = pi_json_or_none(host, "http://127.0.0.1:5000/api/config", fresh=True) or {}
    entry = (config.get("cameras") or {}).get(camera) or {}
    numbers = ((pi_json_or_none(host, "http://127.0.0.1:5000/api/stats") or {}).get("cameras") or {}).get(camera) or {}
    streams = pi_json_or_none(host, "http://127.0.0.1:1984/api/streams") or {}
    stream = detect_stream(entry)
    listed = streams.get(stream) if stream else None
    return {
        "enabled": entry.get("enabled"),
        "detect": (entry.get("detect") or {}).get("enabled"),
        "fps": numbers.get("camera_fps"),
        "capture_pid": numbers.get("capture_pid"),
        "stream": stream,
        "readers": len(listed.get("consumers") or []) if isinstance(listed, dict) else None,
    }


def is_working(look):
    fps = look["fps"]
    return (look["enabled"] is True and isinstance(fps, (int, float)) and fps > 0 and bool(look["readers"]))


def working_camera(host, timeout):
    """A camera Frigate reads through a go2rtc stream that gets frames and is read, waiting up to timeout seconds for
    one; None when there is none."""
    deadline = time.monotonic() + timeout
    while True:
        config = pi_json_or_none(host, "http://127.0.0.1:5000/api/config", fresh=True) or {}
        for camera in sorted(config.get("cameras") or {}):
            if is_working(camera_feed(host, camera)):
                return camera
        if time.monotonic() >= deadline:
            return None
        time.sleep(STATUS_POLL_SECONDS)


def restart_tm_control(host):
    """Restart the control app, so the feed recovery's memory (its wait after a restart and its limit of 3) starts
    clean, and wait for its health."""
    with host.sudo():
        host.check_output("systemctl restart tm-control.service")
    deadline = time.monotonic() + HEALTH_SECONDS
    health = f"curl -fsS -o /dev/null --max-time 5 http://localhost:{TM_CONTROL_PORT}{API}/health"
    while host.run(health).rc != 0:
        assert time.monotonic() < deadline, f"tm-control didn't answer its health {HEALTH_SECONDS} s after a restart"
        time.sleep(2)


def wait_for_detail(address, cookie, check_id, wanted, text, timeout):
    """Read the status report until check_id has the status wanted and text in its detail, for at most timeout
    seconds; its last (status, detail)."""
    deadline = time.monotonic() + timeout
    while True:
        found = status_checks(address, cookie).get(check_id, ("missing", None))
        if (found[0] == wanted and text in (found[1] or "")) or time.monotonic() >= deadline:
            return found
        time.sleep(STATUS_POLL_SECONDS)


def frigate_signal(host, signal, pid):
    """Send a signal to a process in Frigate's container; whether it was sent."""
    with host.sudo():
        return host.run(f"podman exec {FRIGATE_CONTAINER} sh -c {shlex.quote(f'kill -{signal} {int(pid)}')}").rc == 0


def capture_pid(host, camera, timeout):
    """The pid of the camera's capture process in Frigate's container, once Frigate's stats and the container agree on
    it, waiting up to timeout seconds; None when they don't. For a while after Frigate starts, its stats still name the
    previous run's processes, so a pid from them alone could be another process's."""
    deadline = time.monotonic() + timeout
    while True:
        pid = camera_feed(host, camera)["capture_pid"]
        if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
            with host.sudo():
                found = host.run(f"podman exec {FRIGATE_CONTAINER} ps -o args= -p {pid}")
            if found.rc == 0 and found.stdout.strip() == f"frigate.capture:{camera}":
                return pid
        if time.monotonic() >= deadline:
            return None
        time.sleep(STATUS_POLL_SECONDS)


def restarted_lines(host, since):
    """How many 'Restarted Frigate' warnings the control app has logged since the epoch second since."""
    with host.sudo():
        lines = host.check_output(f"journalctl -u tm-control.service --since @{int(since)} -o cat --no-pager")
    return sum("Restarted Frigate" in line for line in lines.splitlines())


def set_camera(host, camera, on, feature="enabled"):
    """Turn a camera's feature on or off with Frigate's own switch, as its live view does (enabled: the camera itself);
    whether Frigate took it."""
    body = json.dumps({"value": "ON" if on else "OFF"})
    url = f"http://127.0.0.1:5000/api/camera/{quote(camera, safe='')}/set/{feature}"
    answer = host.run(f"curl -fsS --max-time 10 -X PUT -H 'Content-Type: application/json' "
                      f"-d {shlex.quote(body)} {shlex.quote(url)}")
    try:
        return answer.rc == 0 and json.loads(answer.stdout).get("success") is True
    except (ValueError, AttributeError):
        return False


def test_a_stalled_camera_feed_gets_frigate_restarted(host, address, expect, tm_login):
    """The feed recovery restarts Frigate when a camera's capture has stopped while Frigate keeps its last frame rate.
    Stops the capture with SIGSTOP inside Frigate's container, which makes go2rtc drop its reader, as a clock step
    ahead can; then the Cameras row is an error that says the device will restart Frigate, the control app restarts
    Frigate about 2 minutes later, and the row is ok and says it did. Counting stops for about 4 minutes."""
    if not expect["pii_free"]:
        pytest.skip("stops a camera's capture for about 4 minutes and restarts Frigate; set tm_expect.pii_free: true "
                    "(bench units only)")
    cookie = session(address, *tm_login)
    camera = working_camera(host, FEED_WORKING_SECONDS)
    if camera is None:
        pytest.skip("no camera that Frigate reads through a go2rtc stream gets frames and is read")
    began = pi_now(host)
    restart_tm_control(host)
    before = invocation(host, FRIGATE_UNIT)
    pid = capture_pid(host, camera, FEED_WORKING_SECONDS)
    assert pid is not None, (f"Frigate's stats name no capture_pid that is {camera}'s capture process in its container "
                             f"{FEED_WORKING_SECONDS} s on: {camera_feed(host, camera)}")
    try:
        assert frigate_signal(host, "STOP", pid), f"couldn't stop {camera}'s capture in Frigate's container"
        stuck = wait_for_detail(address, cookie, CAMERAS_CHECK, "error", "If this lasts 2 minutes", FEED_STUCK_SECONDS)
        look = camera_feed(host, camera)
        assert stuck[0] == "error" and "If this lasts 2 minutes" in (stuck[1] or ""), (
            f"{CAMERAS_CHECK} {FEED_STUCK_SECONDS} s after {camera}'s capture stopped: {stuck}; the feed: {look}")
        assert look["readers"] == 0 and isinstance(look["fps"], (int, float)) and look["fps"] > 0, (
            f"a stopped capture no longer looks as the rule expects (no reader, the last frame rate kept): {look}")
        waiting = not_restarted(host, {FRIGATE_UNIT: before}, FEED_RESTART_SECONDS)
        assert not waiting, f"{FEED_RESTART_SECONDS} s after the Cameras row said so, Frigate hadn't been restarted"
        back = wait_for_detail(address, cookie, CAMERAS_CHECK, "ok", "The device restarted Frigate",
                               FEED_RECOVERED_SECONDS)
        assert back[0] == "ok" and "The device restarted Frigate" in (back[1] or ""), (
            f"{CAMERAS_CHECK} {FEED_RECOVERED_SECONDS} s after the restart: {back}")
        look = camera_feed(host, camera)
        assert is_working(look), f"{camera}'s feed after the restart: {look}"
        assert restarted_lines(host, began) == 1, "the control app didn't log exactly one 'Restarted Frigate'"
    finally:
        if invocation(host, FRIGATE_UNIT) == before:  # never restarted: the stopped capture is still there
            frigate_signal(host, "CONT", pid)
            with host.sudo():
                host.run(f"systemctl restart {FRIGATE_UNIT}")
            wait_until_ready(host, RESTART_TIMEOUT_SECONDS)
        restart_tm_control(host)  # forget this restart, so a run of this test alone leaves nothing counted


def put_camera_back(host, camera, detect):
    """Turn the camera back on, trying again while Frigate doesn't answer (it may be restarting, and it replays the
    camera's switch at start), then put detection back as it was (detect) and wait for this camera's feed; what
    couldn't be put back, as sentences."""
    deadline = time.monotonic() + RESTART_TIMEOUT_SECONDS
    while True:
        set_camera(host, camera, True)
        look = camera_feed(host, camera)
        if look["enabled"] is True or time.monotonic() >= deadline:
            break
        time.sleep(STATUS_POLL_SECONDS)
    left = []
    if look["enabled"] is not True:
        left.append(f"{camera} is still turned off {RESTART_TIMEOUT_SECONDS} s on: {look}")
    if look["detect"] is True and detect is not True:  # never leave detection on (CLAUDE.md, dev Pis)
        set_camera(host, camera, False, "detect")
        look = camera_feed(host, camera)
    if look["detect"] != detect:
        left.append(f"{camera}'s detection was {detect} before and is {look['detect']} now")
    deadline = time.monotonic() + FEED_WORKING_SECONDS
    while not is_working(look) and time.monotonic() < deadline:
        time.sleep(STATUS_POLL_SECONDS)
        look = camera_feed(host, camera)
    if not is_working(look):
        left.append(f"{camera}'s feed isn't working {FEED_WORKING_SECONDS} s after it was turned back on: {look}")
    return left


def test_a_camera_turned_off_gets_no_restart(host, address, expect, tm_login):
    """Frigate repeats a turned-off camera's last frame rate and nothing reads its stream, which is the stuck state's
    look; the feed recovery reads the camera's switch and leaves Frigate alone. Turns the camera off with Frigate's own
    switch for 3 minutes, then on again; detection stays as it was."""
    if not expect["pii_free"]:
        pytest.skip("turns a camera off for 3 minutes; set tm_expect.pii_free: true (bench units only)")
    cookie = session(address, *tm_login)
    camera = working_camera(host, FEED_WORKING_SECONDS)
    if camera is None:
        pytest.skip("no camera that Frigate reads through a go2rtc stream gets frames and is read")
    detect = camera_feed(host, camera)["detect"]
    restart_tm_control(host)  # so the feed recovery would restart Frigate, were it to judge the camera stuck
    before = invocation(host, FRIGATE_UNIT)
    rows, look, restarted = [], None, None
    try:
        assert set_camera(host, camera, False), f"Frigate didn't take turning {camera} off"
        deadline = time.monotonic() + CAMERA_OFF_SECONDS
        while time.monotonic() < deadline:
            rows.append(status_checks(address, cookie).get(CAMERAS_CHECK))
            time.sleep(STATUS_POLL_SECONDS)
        look = camera_feed(host, camera)
        restarted = invocation(host, FRIGATE_UNIT) != before
    finally:
        # Fails here, whichever assert failed first, so what is left on the unit is always in the output.
        left = put_camera_back(host, camera, detect)
        assert not left, "not put back: " + "; ".join(left)
    assert not restarted, f"Frigate was restarted while {camera} was turned off"
    stuck = [row for row in rows if row and "isn't reading" in (row[1] or "")]
    assert not stuck, f"{CAMERAS_CHECK} said a camera turned off was stuck: {stuck[0]}"
    assert look["enabled"] is False and look["readers"] == 0 and isinstance(look["fps"], (int, float)) \
        and look["fps"] > 0, (f"a camera turned off no longer looks stuck in Frigate's stats ({look}), so this test "
                              "no longer checks the rule's guard; see the rule in tm-control's modules/apps/feed.py")


# Clears node-red-tm.service's ExecStartPre, which is tmdb_migrate.py and tm-control migrate --node-red-headings, for the
# next start, so Node-RED runs on a database that the migration hasn't brought up to date, as after a failed one. Without
# it, the migration would run again from version 0, fail on a migration that isn't idempotent (0002's ADD COLUMN), and
# Node-RED wouldn't start. So the test sets user_version back itself, and if it's cut off, that has to be done by hand.
# Skipping the heading conversion for that one start is harmless: the flows read an old bearing as its point's centre,
# and the next start converts it.
SKIP_MIGRATION = "/run/systemd/system/node-red-tm.service.d/tmdev-skip-migration.conf"
RADAR_DEVICES = "/run/traffic-monitor/node-red-devices.env"  # the radar ports, written again at each start
NODE_RED_DB = "node-red-tm/db/tmdb.sqlite"
SET_USER_VERSION = ("import sqlite3, sys; con = sqlite3.connect(sys.argv[1], isolation_level=None); "
                    "con.execute('PRAGMA user_version = %d' % int(sys.argv[2])); con.close()")
SCHEMA_TIMEOUT_SECONDS = 180  # Node-RED's start, then its first status
STATUS_POLL_SECONDS = 6  # GET /status is cached for 5 seconds


def set_user_version(host, codeowner, codedir, version):
    """Set tmdb.sqlite's user_version as the code owner, who owns it. Only while node-red-tm.service is stopped."""
    host.check_output(f"sudo -n runuser -u {shlex.quote(codeowner)} -- python3 -c {shlex.quote(SET_USER_VERSION)} "
                      f"{shlex.quote(f'{codedir}/{NODE_RED_DB}')} {int(version)}")


def wait_for_check(address, cookie, check_id, wanted, timeout):
    """Read the status report until check_id has the status wanted, for at most timeout seconds; its last
    (status, detail)."""
    deadline = time.monotonic() + timeout
    while True:
        found = status_checks(address, cookie).get(check_id, ("missing", None))
        if found[0] == wanted or time.monotonic() >= deadline:
            return found
        time.sleep(STATUS_POLL_SECONDS)


def test_schema_behind_shows_an_error(host, address, expect, codedir, codeowner, tm_login):
    """While Node-RED runs on a database whose schema is behind this install's migrations, the status page's schema
    check is an error that points to the migration's journal lines. Sets tmdb.sqlite's user_version to 0 with Node-RED
    stopped, starts it once without the schema runner (every other start step still runs, the radar ports' among
    them), and puts both back afterwards: the version, the start lines, and the radar ports are as they were."""
    if not expect["pii_free"]:
        pytest.skip("writes the schema version of the Pi's tmdb.sqlite; set tm_expect.pii_free: true "
                    "(bench units only)")
    cookie = session(address, *tm_login)
    before = status_checks(address, cookie).get("apps.nodered.schema")
    assert before and before[0] == "ok", f"apps.nodered.schema before the test: {before}"
    start_lines = host.check_output("systemctl show -p ExecStartPre --value node-red-tm.service")
    fragment = host.check_output("systemctl show -p FragmentPath --value node-red-tm.service")
    drop_ins = host.check_output("systemctl show -p DropInPaths --value node-red-tm.service")
    for path in drop_ins.split():
        assert "ExecStartPre" not in read_root_file(host, path), (
            f"{path} changes node-red-tm.service's start lines, which the test's drop-in would undo")
    try:
        dropin = skip_migration_dropin(read_root_file(host, fragment))
    except ValueError as error:
        pytest.fail(f"node-red-tm.service ({fragment}): {error}", pytrace=False)
    radar_devices = host.run(f"cat {RADAR_DEVICES}").stdout
    original = None
    try:
        with host.sudo():
            host.check_output("systemctl stop node-red-tm.service")
        original = db_query(host, codedir, "PRAGMA user_version")[0][0]
        set_user_version(host, codeowner, codedir, 0)
        with host.sudo():
            host.check_output(f"mkdir -p {SKIP_MIGRATION.rsplit('/', 1)[0]} "
                              f"&& printf %s {shlex.quote(dropin)} > {SKIP_MIGRATION} "
                              "&& systemctl daemon-reload && systemctl start node-red-tm.service")
        behind = wait_for_check(address, cookie, "apps.nodered.schema", "error", SCHEMA_TIMEOUT_SECONDS)
    finally:
        # Each step runs even when the one before it fails, and each is safe to run twice, so a setup that failed
        # partway is still undone. The migration can't bring user_version back: from 0 it would fail on 0002.
        try:
            with host.sudo():
                host.check_output("systemctl stop node-red-tm.service")
            if original is not None:
                set_user_version(host, codeowner, codedir, original)
        finally:
            try:
                with host.sudo():
                    host.check_output(f"rm -f {SKIP_MIGRATION} && systemctl daemon-reload")
            finally:
                with host.sudo():
                    host.check_output("systemctl start node-red-tm.service")
                wait_until_ready(host, RESTART_TIMEOUT_SECONDS)
    assert behind[0] == "error" and "journalctl" in (behind[1] or ""), (
        f"apps.nodered.schema with user_version 0: {behind}")
    after = wait_for_check(address, cookie, "apps.nodered.schema", "ok", SCHEMA_TIMEOUT_SECONDS)
    assert after[0] == "ok", f"apps.nodered.schema after user_version was put back: {after}"
    assert db_query(host, codedir, "PRAGMA user_version")[0][0] == original
    now = host.check_output("systemctl show -p ExecStartPre --value node-red-tm.service")
    assert start_argvs(now) == start_argvs(start_lines), "node-red-tm.service's start lines changed"
    assert host.run(f"cat {RADAR_DEVICES}").stdout == radar_devices, "Node-RED's radar ports changed"


def boot_id(host):
    """This boot's id, or None while the Pi doesn't answer over SSH."""
    try:
        result = host.run("cat /proc/sys/kernel/random/boot_id")
    except RuntimeError:  # testinfra's SSH failure while the Pi reboots
        return None
    return result.stdout.strip() if result.rc == 0 else None


# Last in the module: it reboots the Pi.
def test_reboot_from_the_control_app(host, address, tm_login):
    """Reboots the Pi. An admin's reboot from the Device page goes through polkit, and the stack comes back without
    tm-control or nginx restarting after a failure."""
    cookie = session(address, *tm_login)
    before = boot_id(host)
    assert before, "couldn't read the Pi's boot id"
    answer = request_from_this_machine(address, f"{API}/system/reboot", "POST", cookie, {})
    if answer.status == 409:
        pytest.fail("tm-control answered 409: logind won't reboot now. Something may be holding it off, such as an "
                    "update (systemd-inhibit --list on the Pi), or polkit doesn't allow it "
                    "(test_polkit_allows_only_the_listed_actions)", pytrace=False)
    assert answer.status == 202, f"POST {API}/system/reboot answered {answer.status}"
    deadline = time.monotonic() + REBOOT_TIMEOUT_SECONDS
    while boot_id(host) in (before, None):
        assert time.monotonic() < deadline, (
            f"the Pi didn't reboot and come back within {REBOOT_TIMEOUT_SECONDS // 60} minutes")
        time.sleep(10)
    wait_until_ready(host, REBOOT_TIMEOUT_SECONDS)
    restarts = {unit: host.check_output(f"systemctl show -p NRestarts --value {unit}")
                for unit in ("tm-control.service", "revproxy.service")}
    assert restarts == dict.fromkeys(restarts, "0"), f"restarts after failures since the reboot: {restarts}"


HOTSPOT_PROFILE = role_vars()["tmsetup_hotspot_profile"]
# A test value, never a real name; the job's rules allow it (1 to 32 bytes, no space at either end)
HOTSPOT_NAME_PLACEHOLDER = "TM-PLACEHOLDER"
HOTSPOT_JOB_SECONDS = 90


def hotspot_name(address, cookie):
    """GET /network's hotspot name, or None when the unit has no hotspot or the answer isn't a network state."""
    answer = request_from_this_machine(address, f"{API}/network", cookie=cookie)
    state = answer.json() if answer.status == 200 else None
    hotspot = state.get("hotspot") if isinstance(state, dict) else None
    return hotspot.get("name") if isinstance(hotspot, dict) else None


def change_hotspot_name(address, cookie, name):
    """POST /network/hotspot with only the name and wait for the network job. Fails with what went wrong; the
    request has no password, and neither has the job's log."""
    answer = request_from_this_machine(address, f"{API}/network/hotspot", "POST", cookie, {"name": name})
    started = answer.json() if answer.status == 202 else None
    job_id = started.get("id") if isinstance(started, dict) else None
    assert job_id, f"POST {API}/network/hotspot answered {answer.status}"
    status, log = wait_for_job(address, cookie, job_id, HOTSPOT_JOB_SECONDS)
    assert status == "succeeded", f"the hotspot job is {status} after {HOTSPOT_JOB_SECONDS} s; its log ends {log}"


def test_the_hotspot_name_changes_through_the_job_and_back(host, address, tm_login):
    """An admin's change of the hotspot's name runs the network job, and NetworkManager's profile then holds the new
    name; the old name is posted back at the end. Uses a placeholder name. Run it over Ethernet or from a network
    other than the hotspot: a hotspot that is up restarts when its name changes, and would drop a phone or laptop
    connected to it. Skips on a unit with no hotspot."""
    cookie = session(address, *tm_login)
    original = hotspot_name(address, cookie)
    if original is None:
        pytest.skip(f"the unit has no {HOTSPOT_PROFILE} hotspot")
    wanted = HOTSPOT_NAME_PLACEHOLDER if original != HOTSPOT_NAME_PLACEHOLDER else HOTSPOT_NAME_PLACEHOLDER + "-2"
    read_ssid = f"nmcli -g 802-11-wireless.ssid connection show {shlex.quote(HOTSPOT_PROFILE)}"
    try:
        change_hotspot_name(address, cookie, wanted)
        with host.sudo():
            found = host.check_output(read_ssid)
        assert found == wanted, f"after the change, {HOTSPOT_PROFILE}'s ssid isn't the placeholder: {found!r}"
        assert hotspot_name(address, cookie) == wanted, f"GET {API}/network after the change doesn't show the new name"
    finally:  # put the name back, even when the change failed partway; a failure here chains
        try:
            change_hotspot_name(address, cookie, original)
        except AssertionError as error:
            raise AssertionError(f"the hotspot's name may still be the placeholder; set it on the Network page ({error})")
    with host.sudo():
        restored = host.check_output(read_ssid)
    assert restored == original, f"after putting the name back, {HOTSPOT_PROFILE}'s ssid isn't the original: {restored!r}"


WIFI_DEVICE = role_vars()["tmsetup_wifi_device"]
SCAN_JOB_SECONDS = 120
ORDER_JOB_SECONDS = 60
SCAN_FRESH_SECONDS = 30


def wifi_networks(address, cookie):
    """GET /network/wifi parsed, or None when it doesn't answer 200 with an object."""
    answer = request_from_this_machine(address, f"{API}/network/wifi", cookie=cookie)
    found = answer.json() if answer.status == 200 else None
    return found if isinstance(found, dict) else None


def start_wifi_job(address, cookie, path, body, seconds):
    """POST a /network/wifi change and wait for the network job. Fails with what went wrong. None of the bodies this
    module sends has a password."""
    answer = request_from_this_machine(address, f"{API}/network/wifi/{path}", "POST", cookie, body)
    started = answer.json() if answer.status == 202 else None
    job_id = started.get("id") if isinstance(started, dict) else None
    assert job_id, f"POST {API}/network/wifi/{path} answered {answer.status}"
    status, log = wait_for_job(address, cookie, job_id, seconds)
    assert status == "succeeded", f"the {path} job is {status} after {seconds} s; its log ends {log}"


def test_a_scan_lists_nearby_networks(host, address, tm_login):
    """An admin's Refresh runs the network job, and the page then shows a scan from the last 30 seconds. What the scan
    hears depends on where the bench is, so only its age and the lists' shape are checked. Skips on a unit with no
    built-in Wi-Fi radio, or with it switched off."""
    if host.run(f"cat /sys/class/net/{WIFI_DEVICE}/address").rc != 0:
        pytest.skip(f"the unit has no {WIFI_DEVICE}")
    cookie = session(address, *tm_login)
    before = wifi_networks(address, cookie)
    assert before is not None, f"GET {API}/network/wifi didn't answer 200 with an object"
    if before.get("radio") != "on":
        pytest.skip(f"the Wi-Fi radio is {before.get('radio')}")
    start_wifi_job(address, cookie, "scan", {}, SCAN_JOB_SECONDS)
    after = wifi_networks(address, cookie)
    assert after is not None, f"GET {API}/network/wifi after the scan didn't answer 200 with an object"
    age = after.get("scanned_seconds_ago")
    assert isinstance(age, int) and age < SCAN_FRESH_SECONDS, f"scanned_seconds_ago after a scan is {age!r}"
    assert isinstance(after.get("nearby"), list), "GET /network/wifi has no nearby list after a scan"


def profile_priority(host, uuid):
    """connection.autoconnect-priority of a profile as nmcli prints it, or None when it can't be read."""
    result = host.run(f"sudo nmcli -g connection.autoconnect-priority connection show uuid {shlex.quote(uuid)}")
    return result.stdout.strip() if result.rc == 0 else None


def add_throwaway_profile(host, uuid, name):
    """Add a client profile with this uuid, kept only in NetworkManager's memory (save no), and fail on a bad exit
    status. The test makes the uuid and the placeholder name. The profile has no password: its key management is
    WPA-PSK with the secret flag "not saved", so the command line (which sudo writes to the journal) holds none. The
    test never joins it."""
    result = host.run(
        f"sudo nmcli connection add save no type wifi ifname {WIFI_DEVICE} "
        f"con-name {shlex.quote(name)} ssid {shlex.quote(name)} connection.uuid {uuid} "
        "wifi-sec.key-mgmt wpa-psk 802-11-wireless-security.psk-flags 2 connection.autoconnect yes")
    code = result.rc
    del result
    assert code == 0, f"adding the throwaway profile exited {code}"


def test_a_throwaway_network_is_ordered_and_forgotten_through_the_jobs(host, address, tm_login):
    """A client profile made over SSH with a placeholder name and no password is put first in the order through the
    network job, which gives it the highest priority; Forget then removes it. The profile starts in NetworkManager's
    memory only, but the order step makes NetworkManager save it to disk until the test deletes it, and a run killed
    between the order and the delete leaves a placeholder-named profile behind. The other saved networks' priorities
    are put back as they were, and the profile is deleted at the end even when a check fails. The radio is never asked
    to join. Skips on a unit with no built-in Wi-Fi radio."""
    if host.run(f"cat /sys/class/net/{WIFI_DEVICE}/address").rc != 0:
        pytest.skip(f"the unit has no {WIFI_DEVICE}")
    cookie = session(address, *tm_login)
    name = f"tmdev-placeholder-{secrets.token_hex(3)}"
    state = wifi_networks(address, cookie)
    assert state is not None and state.get("readable"), f"GET {API}/network/wifi isn't readable before the test"
    others = [(entry["uuid"], entry["name"]) for entry in state["saved"] if entry["automatic"]]
    original = {uuid: profile_priority(host, uuid) for uuid, _ in others}
    assert None not in original.values(), "couldn't read a saved network's priority before the test"
    uuid = str(uuid4())  # set before the add, so the cleanup deletes it even after a failed add
    try:
        add_throwaway_profile(host, uuid, name)
        listed = wifi_networks(address, cookie)
        assert listed is not None and uuid in [entry["uuid"] for entry in listed["saved"]], (
            f"GET {API}/network/wifi doesn't list the throwaway profile")
        order = [uuid, *[other for other, _ in others]]
        start_wifi_job(address, cookie, "order", {"uuids": order}, ORDER_JOB_SECONDS)
        assert profile_priority(host, uuid) == str(len(order)), (
            f"after the order, the throwaway profile's priority isn't {len(order)} (the first of {len(order)})")
        start_wifi_job(address, cookie, "forget", {"uuid": uuid}, ORDER_JOB_SECONDS)
        gone = host.run(f"sudo nmcli -g connection.uuid connection show uuid {uuid}")
        assert gone.rc != 0, "after Forget, NetworkManager still has the throwaway profile"
        after = wifi_networks(address, cookie)
        assert after is not None and uuid not in [entry["uuid"] for entry in after["saved"]], (
            f"GET {API}/network/wifi still lists the throwaway profile after Forget")
    finally:
        host.run(f"sudo nmcli connection delete uuid {uuid}")
        for other, priority in original.items():
            host.run(f"sudo nmcli connection modify uuid {shlex.quote(other)} "
                     f"connection.autoconnect-priority {shlex.quote(priority)}")


MADE_UP_EVENT_SECONDS = 15


def made_up_camera(host, expect, codedir, node_red_config, frigate_config):
    """The first enabled camera entry that names a camera Frigate has, as (key, Frigate's name, detect width, detect
    height). Skips unless the unit is PII-free, its broker has no login, and there is such an entry."""
    require_pii_free(expect)
    username, password = broker_login(host, expect, codedir)
    if username and password:
        pytest.skip("the broker has a login, and the made-up event is published without one")
    cameras = (node_red_config.get("sensors") or {}).get("cameras") or {}
    frigate_cameras = frigate_config.get("cameras") or {}
    entries = [(key, entry.get("frigate_camera") or key) for key, entry in cameras.items()
               if isinstance(entry, dict) and entry.get("enabled") is True]
    entries = [(key, name) for key, name in entries if name in frigate_cameras]
    if not entries:
        pytest.skip("no enabled camera entry in config.yml names a camera Frigate has")
    key, name = entries[0]
    detect = frigate_cameras[name]["detect"]
    return key, name, detect["width"], detect["height"]


def made_up_after(event_id, name, width, height, start, last):
    """A made-up Frigate `after` for a car-sized tmdev_check object in zone_tmdev, seen from start to last."""
    return {
        "id": event_id, "camera": name, "label": "tmdev_check", "sub_label": ["tmdev person", 0.99],
        "stationary": False, "position_changes": 2, "entered_zones": ["zone_tmdev"], "current_zones": [],
        "box": [width / 2, height / 2, width, height],
        "snapshot": {"frame_time": last - 0.5, "box": [0, 0, width / 2, height / 2], "score": 0.9},
        "average_estimated_speed": 0, "velocity_angle": 0,
        "path_data": [[[0.1, 0.9], start], [[0.4, 0.8], last - 0.5], [[0.75, 0.75], last]],
        "top_score": 0.9, "frame_time": last, "start_time": start, "end_time": last, "score": 0.9,
        "area": width * height / 4, "ratio": width / height, "motionless_count": 0, "attributes": {},
    }


def made_up_row(host, codedir, event_id, columns):
    """The event's row, waiting up to MADE_UP_EVENT_SECONDS for it."""
    query = f"SELECT {columns} FROM events WHERE id = '{event_id}'"
    deadline = time.monotonic() + MADE_UP_EVENT_SECONDS
    rows = db_query(host, codedir, query)
    while not rows and time.monotonic() < deadline:
        time.sleep(1)
        rows = db_query(host, codedir, query)
    assert rows, f"no events row for the made-up event within {MADE_UP_EVENT_SECONDS} s"
    return rows[0]


def test_a_made_up_event_is_recorded_with_its_path_and_boxes(host, expect, codedir, node_red_config, frigate_config):
    """A made-up Frigate end message on the Pi's broker becomes a row with its path and boxes, and a sub-label that
    isn't a logo label isn't saved. An end alone has no time stopped or time in each zone. Writes one row into
    tmdb.sqlite, which stays: its label (tmdev_check) and its only zone (zone_tmdev) keep it out of every dashboard
    count. Publishing an event turns nothing on in Frigate."""
    key, name, width, height = made_up_camera(host, expect, codedir, node_red_config, frigate_config)
    now = pi_now(host)
    event_id = f"{now:.6f}-tmdev0"
    after = made_up_after(event_id, name, width, height, now - 2, now - 0.5)
    publish_on_pi(host, "frigate/events", {"type": "end", "before": dict(after), "after": after})
    (camera, sub_label, points, box, best_box, best_frame_time, frigate_speed, speed_calc, speed_source,
     stationary_time, stops, zone_times) = made_up_row(
        host, codedir, event_id, "camera, sub_label, json_array_length(path_data), box, best_box, best_frame_time, "
        "frigate_speed, speed_calc, speed_source, stationary_time, stops, zone_times")
    assert (camera, sub_label, points) == (key, None, 3)
    assert (box, best_box) == ("[0.5,0.5,0.5,0.5]", "[0,0,0.5,0.5]"), "the boxes aren't fractions of the detect size"
    assert best_frame_time is not None
    # Frigate's 0 is no estimate. A radar paired with the camera can still have seen real traffic in the event's
    # window, so the speed is empty only when the radar gave none.
    assert frigate_speed is None and speed_source != "frigate"
    assert (speed_calc is None) == (speed_source is None)
    # no new message came before the end, so there is no tally
    assert (stationary_time, stops, zone_times) == (None, None, None)


def test_a_made_up_run_of_messages_is_recorded_with_its_times(host, expect, codedir, node_red_config, frigate_config):
    """Five made-up Frigate messages for one object, new to end, each one's `before` the `after` of the one before,
    become a row with the time it stood still and the time in its zone. The frame times are made up, counted from a
    minute ago, so nothing waits. Writes one row into tmdb.sqlite, which stays, as the end-only test's does."""
    key, name, width, height = made_up_camera(host, expect, codedir, node_red_config, frigate_config)
    t = round(pi_now(host)) - 60
    event_id = f"{t:.6f}-tmdev1"
    steps = [("new", 0, False, []), ("update", 2, False, ["zone_tmdev"]), ("update", 14, True, ["zone_tmdev"]),
             ("update", 40, False, ["zone_tmdev"]), ("end", 45, False, ["zone_tmdev"])]
    before = None
    for kind, at, stationary, zones in steps:
        after = made_up_after(event_id, name, width, height, t, t + at)
        after.update(stationary=stationary, current_zones=zones, end_time=t + 50 if kind == "end" else None)
        publish_on_pi(host, "frigate/events", {"type": kind, "before": before or dict(after), "after": after})
        before = dict(after)
    camera, stationary_time, stops, zone_times = made_up_row(
        host, codedir, event_id, "camera, stationary_time, stops, zone_times")
    assert camera == key
    assert (stationary_time, stops) == (26, 1), "the time stood still or the number of stops isn't the made-up run's"
    assert json.loads(zone_times) == {"zone_tmdev": {"time": 43, "stationary": 26}}
