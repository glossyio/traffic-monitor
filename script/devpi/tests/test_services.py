"""Host services and the Traffic Monitor pod: running, built, and not crash-looping; and what tm-control may do."""

import json
import re
import shlex
from pathlib import Path

import pytest
from devpi_checks import (API, RESTARTING_UNITS, podman_events, request_from_this_machine, require_pii_free,
                          role_vars, session, tm_login_or_none)

CORE_UNITS = [
    "go2rtc_server.service",
    "traffic-monitor.service",
    "frigate.service",
    "node-red-tm.service",
    "revproxy.service",
    "tm-control.service",
    "NetworkManager.service",
    "sysstat.service",
]


@pytest.mark.parametrize("unit", CORE_UNITS)
def test_unit_active(host, unit):
    state = host.run(f"systemctl is-active {unit}").stdout.strip()
    assert state == "active", f"{unit} is {state}"


def test_image_builds_succeeded(host):
    listing = host.check_output("systemctl list-units --all --plain --no-legend '*-build.service'")
    units = [line.split()[0] for line in listing.splitlines() if line.strip()]
    assert units, "no *-build.service units found"
    results = {unit: host.check_output(f"systemctl show -p Result --value {unit}") for unit in units}
    failed = {unit: result for unit, result in results.items() if result != "success"}
    assert not failed, f"image builds that didn't succeed: {failed}"


def test_build_units_run_the_throwaway_podman_command_first(host):
    listing = host.check_output("systemctl list-units --all --plain --no-legend '*-build.service'")
    units = [line.split()[0] for line in listing.splitlines() if line.strip()]
    assert units, "no *-build.service units found"
    command = role_vars()["tmsetup_podman_refresh_command"]
    shown = {unit: host.check_output(f"systemctl show -p ExecStartPre {unit}") for unit in units}
    missing = [unit for unit, line in shown.items() if f"argv[]={command} ; ignore_errors=yes" not in line]
    assert not missing, f"build units without 'ExecStartPre=-{command}': {missing}"


def test_no_image_build_did_the_boots_podman_refresh(host):
    """Only the Podman command that does a boot's state refresh can crash as in #268, so it must never be a build."""
    refreshes = podman_events(host, "refresh")
    if not refreshes:
        pytest.skip("this boot's Podman refresh is no longer in the journal")
    builds = [entry["_SYSTEMD_UNIT"] for entry in refreshes if " build " in f"{entry['_CMDLINE']} "]
    assert not builds, (f"this boot's Podman refresh ran in an image build: {builds}. If this boot started before "
                        "the build units got their ExecStartPre line, reboot once and run the test again.")
    if not all(entry["_CMDLINE"] for entry in refreshes):
        pytest.skip(f"the journal doesn't say which command did this boot's Podman refresh: {refreshes}")


@pytest.mark.parametrize("unit", RESTARTING_UNITS)
def test_no_crash_restarts(host, unit):
    restarts = int(host.check_output(f"systemctl show -p NRestarts --value {unit}"))
    assert restarts == 0, f"{unit} restarted itself {restarts} times since it was last started"


def test_plate_recognizer_absent_on_pii_free_unit(host, expect):
    require_pii_free(expect)
    assert not host.file("/etc/containers/systemd/plate-recognizer.container").exists, (
        "plate-recognizer is installed on a unit marked pii_free; its database may hold plate reads")


SET_SECRET_UNIT = "tm-job-set-secret.service"


def check_job_unit_is_static(host, unit, job):
    state = host.check_output(f"systemctl show -p UnitFileState --value {unit}")
    assert state == "static", f"{unit}'s UnitFileState is {state!r}"
    script = f"{role_vars()['tmsetup_libexec_dir']}/{job}"
    assert script in host.check_output(f"systemctl show -p ExecStart --value {unit}"), f"{unit} doesn't run {script}"
    found = host.file(script)
    mode = (found.is_file, found.user, found.group, oct(found.mode)) if found.exists else "missing"
    assert mode == (True, "root", "root", "0o755"), f"{script} (regular file, owner, group, mode): {mode}"


def test_set_secret_job_unit_is_static(host):
    """The set-secret job's unit is static (never enabled, so it runs only when tm-control starts it through polkit),
    and runs the job's root-owned copy, which only root can change."""
    check_job_unit_is_static(host, SET_SECRET_UNIT, "tm-job-set-secret")


NETWORK_UNIT = "tm-job-network.service"


def test_network_job_unit_is_static(host):
    """The network job's unit, which changes the Wi-Fi hotspot, is static like the set-secret job's and runs the job's
    root-owned copy."""
    check_job_unit_is_static(host, NETWORK_UNIT, "tm-job-network")


JOIN_UNIT = "tm-job-network-join.service"


def test_network_join_job_unit_is_static(host):
    """The join job's unit, which tests a Wi-Fi network and switches the radio to it, is static like the network job's
    and runs the job's root-owned copy; and it has the time limits a run needs (a oneshot has none unless given)."""
    check_job_unit_is_static(host, JOIN_UNIT, "tm-job-network-join")
    limits = host.check_output(f"systemctl show -p TimeoutStartUSec -p TimeoutStopUSec {JOIN_UNIT}")
    found = dict(line.split("=", 1) for line in limits.splitlines() if "=" in line)
    assert found == {"TimeoutStartUSec": "15min", "TimeoutStopUSec": "2min"}, f"{JOIN_UNIT}'s time limits: {found}"


def test_ui_build_unit_finished(host):
    """The revproxy image, which builds tm-control's UI, was built by its Quadlet build unit. The unit doesn't remain
    active after it exits, so this checks its last run: it ran, exited 0, and systemd counted it a success."""
    output = host.check_output(
        "systemctl show -p Result -p ExecMainStatus -p ExecMainExitTimestamp revproxy-build.service")
    state = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
    assert state.get("ExecMainExitTimestamp"), "revproxy-build.service hasn't run since boot"
    found = (state.get("Result"), state.get("ExecMainStatus"))
    assert found == ("success", "0"), f"revproxy-build.service's last run (result, exit status) is {found}"


TM_CONTROL_LOCK = Path(__file__).resolve().parents[3] / "tm-control" / "backend" / "requirements.lock"


def package_pins(text):
    """{normalized name: version} for each `name==version` line of a pip freeze or a lock (hash lines are skipped)."""
    pins = {}
    for line in text.replace("\\\n", " ").splitlines():
        found = re.match(r"([A-Za-z0-9._-]+)==([^\s;]+)", line.strip())
        if found:
            pins[re.sub(r"[-_.]+", "-", found.group(1)).lower()] = found.group(2)
    return pins


def test_tm_control_venv_holds_exactly_the_locked_packages(host):
    """tm-control's venv has the packages of tm-control/backend/requirements.lock in this checkout, at those versions,
    and nothing else (pip itself aside). The lock comes from the checkout the test runs from, so deploy it first."""
    pip = f"{role_vars()['tmsetup_tm_control_dir']}/venv/bin/pip"
    installed = package_pins(host.check_output(f"{shlex.quote(pip)} freeze --disable-pip-version-check"))
    installed.pop("pip", None)
    assert installed == package_pins(TM_CONTROL_LOCK.read_text()), "tm-control's venv differs from the lock"


UPDATE_UNIT = "tm-job-update.service"


def test_the_update_job_is_static_and_runs_the_systems_python(host):
    """The update job's unit is static like the other jobs', runs the job's root-owned copy, and runs it with the
    system's Python (/usr/bin/python3), not tm-control's venv, which the update rewrites while the job runs."""
    check_job_unit_is_static(host, UPDATE_UNIT, "tm-job-update")
    command = host.check_output(f"systemctl show -p ExecStart --value {UPDATE_UNIT}")
    assert "path=/usr/bin/python3 ;" in command, f"{UPDATE_UNIT} doesn't run /usr/bin/python3: {command}"


def test_the_control_app_may_start_the_update_job_but_not_stop_it(host, codeowner):
    """Polkit lets the code owner start the update job and nothing more of it (start_only_units), so a stop is
    refused, as test_polkit_keeps_tm_control_to_its_units checks for another unit. A start isn't tried: it would run
    the job. Skipped while the job runs, in case polkit wrongly allowed the stop."""
    if codeowner == "root":
        pytest.skip("the code owner is root, which polkit doesn't limit")
    assert UPDATE_UNIT in role_vars()["tmsetup_tm_control_polkit"]["start_only_units"]
    assert UPDATE_UNIT not in role_vars()["tmsetup_tm_control_polkit"]["units"]
    state = host.check_output(f"systemctl show -p ActiveState --value {UPDATE_UNIT}")
    if state in ("active", "activating", "deactivating"):
        pytest.skip(f"{UPDATE_UNIT} is {state}; the test would stop an update's job if polkit allowed it")
    result = host.run(f"sudo -n -u {shlex.quote(codeowner)} systemctl --no-ask-password stop {UPDATE_UNIT}")
    refused = result.rc != 0 and REFUSED.search(result.stderr) is not None
    assert refused, f"as {codeowner}, stopping {UPDATE_UNIT} exited {result.rc}: {result.stderr.strip()[:200]}"


RESUME_UNIT = "tm-update-resume.service"
RESUME_MARKER = f"{role_vars()['tmsetup_update_dir']}/resume.json"


def test_the_resume_unit_is_enabled_and_idle_without_a_marker(host):
    """The launcher's unit is enabled, so it starts at boot. With no resume marker its condition fails: it is not
    active, and starting it by hand does nothing (ConditionResult no). Skipped while a marker exists, because a
    start would then carry on an update."""
    state = host.check_output(f"systemctl show -p UnitFileState --value {RESUME_UNIT}")
    assert state == "enabled", f"{RESUME_UNIT}'s UnitFileState is {state!r}"
    with host.sudo():
        if host.file(RESUME_MARKER).exists:
            pytest.skip(f"{RESUME_MARKER} exists: an update was cut off, and a start would carry it on")
        active = host.check_output(f"systemctl show -p ActiveState --value {RESUME_UNIT}")
        assert active == "inactive", f"{RESUME_UNIT} is {active} with no resume marker"
        started = host.run(f"systemctl start {RESUME_UNIT}")
        assert started.rc == 0, f"starting {RESUME_UNIT} exited {started.rc}: {started.stderr.strip()[:200]}"
        shown = host.check_output(f"systemctl show -p ConditionResult -p ActiveState {RESUME_UNIT}")
    found = dict(line.split("=", 1) for line in shown.splitlines() if "=" in line)
    assert found == {"ConditionResult": "no", "ActiveState": "inactive"}, f"{RESUME_UNIT} after a start: {found}"


def test_the_launcher_is_roots_and_only_root_can_change_it(host):
    """The resume launcher is a regular file in the job scripts' folder, root's, mode 0755: tm-control's code owner
    can't change what the resume unit runs as root."""
    script = f"{role_vars()['tmsetup_libexec_dir']}/tm-update-resume"
    found = host.file(script)
    mode = (found.is_file, found.user, found.group, oct(found.mode)) if found.exists else "missing"
    assert mode == (True, "root", "root", "0o755"), f"{script} (regular file, owner, group, mode): {mode}"


def test_the_update_folder_is_roots(host):
    """The update folder is there on every device (the installer makes it, because the revproxy's unit mounts it),
    root's, and not writable by its group or by others: the code owner can't put a resume marker in it."""
    folder = role_vars()["tmsetup_update_dir"]
    with host.sudo():
        result = host.run(f"stat -c '%F|%U|%G|%a' {folder}")
    assert result.rc == 0, f"{folder} isn't there: {result.stderr.strip()[:200]}"
    kind, owner, group, mode = result.stdout.strip().split("|")
    assert kind == "directory", f"{folder} is a {kind}, not a folder"
    assert (owner, group) == ("root", "root"), f"{folder} is {owner}:{group}, not root:root"
    assert int(mode, 8) & 0o022 == 0, f"{folder} has mode {mode}: writable by its group or by others"


def test_the_revproxy_sees_the_update_folder_read_only(host):
    """The revproxy's container has the update folder mounted from the same path to the same path, read-only: nginx
    only tests whether the resume marker exists and can't write there."""
    folder = role_vars()["tmsetup_update_dir"]
    with host.sudo():
        mounts = json.loads(host.check_output("podman inspect revproxy --format '{{json .Mounts}}'"))
    found = [mount for mount in mounts if mount.get("Source") == folder and mount.get("Destination") == folder]
    assert len(found) == 1, f"{len(found)} mounts of {folder} to {folder} in the revproxy; its mounts: " + ", ".join(
        sorted(f"{mount.get('Source')} to {mount.get('Destination')}" for mount in mounts))
    assert found[0].get("RW") is False, f"the revproxy's mount of {folder} is writable: {found[0]}"


def test_the_revproxy_makes_the_update_folder_again_before_each_start(host):
    """A removed update folder would keep the revproxy from starting, so its unit runs mkdir -p on the folder first,
    and ignores a failure of that step. Only reads the unit's properties."""
    folder = role_vars()["tmsetup_update_dir"]
    shown = host.check_output("systemctl show revproxy.service -p ExecStartPre")
    assert "/usr/bin/mkdir" in shown and f"argv[]=/usr/bin/mkdir -p {folder} ;" in shown, (
        f"revproxy.service has no ExecStartPre running /usr/bin/mkdir -p {folder}: {shown}")
    assert "ignore_errors=yes" in shown, f"the revproxy's mkdir step doesn't ignore a failure: {shown}"


def test_the_handover_folder_is_the_code_owners(host, codeowner):
    """The control app writes a download's pictures under this folder, and Node-RED's container reads it. The installer
    makes it (the code owner's, mode 700), because Node-RED's unit mounts it. Only reads the folder's status."""
    folder = role_vars()["tmsetup_tm_control_handover_dir"]
    with host.sudo():
        result = host.run(f"stat -c '%F|%U|%a' {shlex.quote(folder)}")
    assert result.rc == 0, f"{folder} isn't there: {result.stderr.strip()[:200]}"
    kind, owner, mode = result.stdout.strip().split("|")
    assert (kind, owner, mode) == ("directory", codeowner, "700"), (
        f"{folder} (kind, owner, mode): {(kind, owner, mode)}, expected a directory, {codeowner}'s, mode 700")


def test_node_red_sees_the_handover_folder_read_only(host):
    """Node-RED's container has the folder at /handover, read-only: tar reads the chosen pictures there and can't
    write."""
    folder = role_vars()["tmsetup_tm_control_handover_dir"]
    with host.sudo():
        mounts = json.loads(host.check_output("podman inspect node-red-tm --format '{{json .Mounts}}'"))
    found = [mount for mount in mounts if mount.get("Source") == folder and mount.get("Destination") == "/handover"]
    assert len(found) == 1, f"{len(found)} mounts of {folder} to /handover in node-red-tm; its mounts: " + ", ".join(
        sorted(f"{mount.get('Source')} to {mount.get('Destination')}" for mount in mounts))
    assert found[0].get("RW") is False, f"node-red-tm's mount of {folder} is writable: {found[0]}"


def test_node_red_makes_the_handover_folder_again_before_each_start(host, codeowner):
    """A removed folder would keep Node-RED from starting, so its unit installs the folder first, and ignores a failure
    of that step. Only reads the unit's properties."""
    folder = role_vars()["tmsetup_tm_control_handover_dir"]
    shown = host.check_output("systemctl show node-red-tm.service -p ExecStartPre")
    install = f"/usr/bin/install -d -o {codeowner} -g "
    assert install in shown and f"-m 0700 {folder} ;" in shown, (
        f"node-red-tm.service has no ExecStartPre installing {folder} for {codeowner}: {shown}")
    line = next(part for part in shown.split("{") if f"-m 0700 {folder} ;" in part)
    assert "ignore_errors=yes" in line, f"node-red-tm's step that makes {folder} doesn't ignore a failure: {line}"


# tm-control runs as the code owner, and polkit lets that user start, stop, and restart only the units in
# tmsetup_tm_control_polkit (vars/main.yml; templates/tm-control/50-traffic-monitor.rules.j2). The checks below try
# two things off that list. Each is harmless if polkit wrongly allows it:
# - starting sysstat-collect.service records one sysstat sample, as its timer does every 10 minutes;
# - systemd-run starts a transient unit, as root, that runs /bin/true and does nothing.
OFF_THE_LIST_UNIT = "sysstat-collect.service"
OFF_THE_LIST = {
    "start-a-unit-off-the-list": f"systemctl --no-ask-password start {OFF_THE_LIST_UNIT}",
    "start-a-transient-unit": "systemd-run --no-ask-password --quiet /bin/true",
}
# systemd's refusal: polkit said no, or it wanted a password that --no-ask-password doesn't ask for
REFUSED = re.compile(r"access denied|interactive authentication required", re.IGNORECASE)


@pytest.mark.parametrize("command", OFF_THE_LIST.values(), ids=OFF_THE_LIST.keys())
def test_polkit_keeps_tm_control_to_its_units(host, codeowner, command):
    if codeowner == "root":
        pytest.skip("the code owner is root, which polkit doesn't limit")
    assert OFF_THE_LIST_UNIT not in role_vars()["tmsetup_tm_control_polkit"]["units"]
    # Otherwise systemctl would fail for the missing unit, and the refusal wouldn't show polkit's rule
    load_state = host.check_output(f"systemctl show -p LoadState --value {OFF_THE_LIST_UNIT}")
    assert load_state == "loaded", f"{OFF_THE_LIST_UNIT} is {load_state}; pick another unit off the list"
    result = host.run(f"sudo -n -u {shlex.quote(codeowner)} {command}")
    refused = result.rc != 0 and REFUSED.search(result.stderr) is not None
    assert refused, f"as {codeowner}, `{command}` exited {result.rc}: {result.stderr.strip()[:200]}"


# The polkit actions tm-control uses (tmsetup_tm_control_polkit's actions), asked as the code owner. None of these
# changes anything: logind's Can* methods only answer what polkit would say, and set-ntp gets the current value.
# CanHalt is the control: halting isn't on the list, so polkit would ask for a password ("challenge").
LOGIND_CAN = "busctl call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager {}"
LOGIND_EXPECTED = {"CanReboot": 's "yes"', "CanPowerOff": 's "yes"', "CanHalt": 's "challenge"'}


def as_code_owner(host, codeowner, command):
    return host.run(f"sudo -n runuser -u {shlex.quote(codeowner)} -- {command}")


def test_polkit_allows_only_the_listed_actions(host, codeowner):
    """The code owner may reboot, power off, and set NTP, and nothing more of logind's: halting still needs a password.
    test_polkit_keeps_tm_control_to_its_units checks the units."""
    if codeowner == "root":
        pytest.skip("the code owner is root, which polkit doesn't limit")
    assert "org.freedesktop.login1.halt" not in role_vars()["tmsetup_tm_control_polkit"]["actions"]
    found = {method: as_code_owner(host, codeowner, LOGIND_CAN.format(method)).stdout.strip()
             for method in LOGIND_EXPECTED}
    assert found == LOGIND_EXPECTED, f"logind's answers to {codeowner}"
    ntp = "true" if host.check_output("timedatectl show -p NTP --value") == "yes" else "false"
    result = as_code_owner(host, codeowner, f"timedatectl --no-ask-password set-ntp {ntp}")
    assert result.rc == 0, (
        f"as {codeowner}, timedatectl set-ntp {ntp} exited {result.rc}: {result.stderr.strip()[:200]}")


def test_polkit_lets_tm_control_start_the_wifi_retry(host, codeowner):
    """The rules file lets the code owner start tm-network-retry.service, which the Network checks' fix starts. Not
    tried here: a start would run the retry, which can move the radio. The unit is in the role's list, and the
    installed rules name it."""
    unit = "tm-network-retry.service"
    assert unit in role_vars()["tmsetup_tm_control_polkit"]["units"]
    if codeowner == "root":
        pytest.skip("the code owner is root, which polkit doesn't limit")
    with host.sudo():
        rules = host.file("/etc/polkit-1/rules.d/50-traffic-monitor.rules").content_string
    assert f'"{unit}"' in rules, f"/etc/polkit-1/rules.d/50-traffic-monitor.rules doesn't name {unit}"


def test_tm_control_can_read_the_wifi_country(host):
    """tm-control.service may open a netlink socket (AF_NETLINK), which iw needs to read the Wi-Fi country for the
    Network checks."""
    families = host.check_output("systemctl show -p RestrictAddressFamilies --value tm-control.service").split()
    assert "AF_NETLINK" in families, f"tm-control.service's RestrictAddressFamilies are {families}"


def test_tm_control_has_the_video_group(request, host, address):
    """tm-control runs with the video group, which vcgencmd needs to read the firmware's power and throttling flags,
    so the Device page shows them."""
    groups = host.check_output("systemctl show -p SupplementaryGroups --value tm-control.service").split()
    assert "video" in groups, f"tm-control.service's SupplementaryGroups are {groups}"
    login = tm_login_or_none(request)
    if login is None:
        pytest.skip("tm-control.service has the video group; reading GET /system/info's throttled needs "
                    "tm_control_login in the inventory")
    answer = request_from_this_machine(address, f"{API}/system/info", cookie=session(address, *login))
    info = answer.json() if answer.status == 200 else None
    assert isinstance(info, dict), f"GET {API}/system/info answered {answer.status}"
    assert info.get("throttled") is not None, f"GET {API}/system/info has no throttled flags: vcgencmd failed"


def test_pid1_logs_how_each_start_job_ended(host):
    """tm-control learns how a root job ended from PID 1's journal entry for the end of the job unit's start job,
    which carries INVOCATION_ID, JOB_TYPE, and JOB_RESULT (tm_control/core/jobs.py); a finished job unit is unloaded,
    so systemctl no longer shows it. Read-only: this reads the entry for tm-control.service's own current run, rather
    than starting the job unit, which would change a password."""
    invocation = host.check_output("systemctl show -p InvocationID --value tm-control.service")
    assert invocation, "tm-control.service has no invocation ID; is it running?"
    with host.sudo():
        output = host.check_output(
            "journalctl -b -u tm-control.service -o json --output-fields=INVOCATION_ID,JOB_TYPE,JOB_RESULT,_PID "
            "--no-pager | grep -F JOB_RESULT | tail -n 50")
    entries = [json.loads(line) for line in output.splitlines() if line.strip()]
    ended = [(entry.get("_PID"), entry.get("JOB_TYPE"), entry.get("JOB_RESULT"))
             for entry in entries if entry.get("INVOCATION_ID") == invocation]
    assert ended == [("1", "start", "done")], (
        f"PID 1's job-end entries for tm-control.service's current run (pid, type, result): {ended}; "
        f"{len(entries)} job-end entries this boot")


def test_tm_control_may_write_the_two_config_directories(host, codedir):
    """tm-control.service's sandbox is read-only apart from its own directories, Frigate's config directory (the
    Detection page's model_cache and config.yml) and Node-RED's (the config.yml the Location page writes)."""
    paths = host.check_output("systemctl show -p ReadWritePaths --value tm-control.service").split()
    expected = [f"{codedir}/frigate/config", f"{codedir}/node-red-tm/config"]
    assert sorted(paths) == sorted(expected), f"tm-control.service's ReadWritePaths are {paths}, not {expected}"


# A 2 MB body, over nginx's default 1 MB limit, sent from the Pi to nginx on port 80 with no session and no Origin
# header, and the Host header the other tests send. curl's default Expect: 100-continue stays: nginx checks the size
# from the headers and refuses before any body is sent. Nothing in the body is a secret, and no request is let
# through to change anything.
BODY_MB = 2
PUT_BODY = ("head -c {size} /dev/zero | curl -s -o /dev/null -w '%{{http_code}}' --max-time 30 -X PUT "
            "-H {host_header} -H 'Content-Type: application/octet-stream' --data-binary @- http://localhost{path}")


def put_two_megabytes(host, address, path):
    return host.run(PUT_BODY.format(size=BODY_MB * 1024 * 1024, host_header=shlex.quote(f"Host: {address}"),
                                    path=path)).stdout.strip()


def test_model_uploads_are_proxied_with_the_larger_limit(host, address):
    """nginx lets a model upload's body through up to 100 MB, and keeps its default 1 MB limit for every other API
    path. Without a session or an Origin header, a 2 MB upload reaches tm-control, whose cross-site check answers 403,
    where nginx's own limit would have answered 413; the same body to the secrets path is stopped by nginx."""
    found = (put_two_megabytes(host, address, f"{API}/models/upload/x.tflite"),
             put_two_megabytes(host, address, f"{API}/secrets/x"))
    assert found == ("403", "413"), (
        f"a 2 MB PUT to {API}/models/upload/x.tflite and to {API}/secrets/x answered {found}, not (403, 413)")


# The seal (tm-control seal): these two change nothing. The test that seals a unit is test_seal.py, run only with
# tmdev.py test <host> --wipe <host>.
AS_INSTALLED = f"{role_vars()['tmsetup_etc_dir']}/as-installed"  # the role's tmsetup_as_installed_dir
COPIES = ("frigate-config.yml", "node-red-config.yml")


def test_the_installer_kept_its_two_copies(host):
    """The installer keeps a copy of Frigate's and Node-RED's config.yml as it wrote them, which the seal puts back:
    both are there, root's, mode 0600. Their content isn't read. A unit with neither was installed before the copies:
    a skip, not a failure; one copy alone fails."""
    with host.sudo():
        found = {name: (f.exists, f.user if f.exists else None, f.group if f.exists else None,
                        oct(f.mode) if f.exists else None)
                 for name in COPIES for f in [host.file(f"{AS_INSTALLED}/{name}")]}
    if not any(there for there, *_ in found.values()):
        pytest.skip("installed before the installer kept copies; one run with -f makes them")
    assert found == {name: (True, "root", "root", "0o600") for name in COPIES}, f"the copies in {AS_INSTALLED}"


def active_since(host, units):
    return {unit: host.check_output(f"systemctl show -p ActiveEnterTimestamp --value {unit}") for unit in units}


def test_the_seal_refuses_a_name_that_isnt_the_units(host):
    """sudo tm-control seal with a name that isn't the unit's hostname refuses (exit 1) before it starts its unit or
    stops anything: every service keeps the time it became active."""
    before = active_since(host, CORE_UNITS)
    with host.sudo():
        result = host.run("tm-control seal --name not-this-unit </dev/null")
    rc, said = result.rc, result.stderr
    del result
    assert rc == 1, f"sudo tm-control seal --name not-this-unit exited {rc}"
    assert "isn't this unit's name" in said
    assert active_since(host, CORE_UNITS) == before
