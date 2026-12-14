"""The seal (sudo tm-control seal): a unit that was used and then sealed holds what a fresh install held.

This removes everything on the unit: the accounts, the places, the events, the database. It runs only with
`tmdev.py test <host> --wipe <host>`, on a PII-free bench unit that is unclaimed (a fresh install). Ask the person
first. When it fails part way, the unit may be left claimed by the test's made-up administrator: install again.

The seal is answered with nothing, so it stops before its last step (exit 3): the bench login and SSH stay, and the
unit stays up. Its card (one line on standard output) is read only for its key names and is never printed.
Detection: only with TM_DEV_SEAL_DETECTION=1 does the test turn one camera's detection on, through the Cameras page's
route, and leave it on for the seal to turn off; ask the person each time, as for any bench test that turns it on.
"""

import json
import os
import secrets
import shlex

import pytest
import unit_record
from devpi_checks import API, Redacted, is_claimed, pi_now, publish_on_pi, request_from_this_machine, session
from test_disruptive import (JOB_WAIT_SECONDS, TOKEN, TOKEN_PLACEHOLDER, made_up_after, made_up_camera,
                             setup_code_from_file, wait_for_job)

pytestmark = pytest.mark.wipes

CARD_KEYS = {"hostname", "local_url", "hotspot", "claimed", "setup_code", "system_user", "system_password",
             "device_id", "tm_version", "token_set"}
STOPPED = 3  # tm-control seal's status for "stopped at the answer"
WIFI = "tmdev-seal-check"  # a made-up network, never joined
DETECTION = os.environ.get("TM_DEV_SEAL_DETECTION") == "1"
BROKER_WAIT_SECONDS = 90


def frigate_detection(host):
    """Each camera's detect.enabled in Frigate's running config, read past its cache."""
    config = json.loads(host.check_output("curl -fsS --max-time 10 -H 'X-Cache-Bypass: 1' "
                                          "http://127.0.0.1:5000/api/config"))
    return {name: (camera.get("detect") or {}).get("enabled") for name, camera in (config.get("cameras") or {}).items()}


def use_the_unit(host, address, expect, codedir, node_red_config, frigate_config):
    """Claim the unit with a made-up administrator, add a viewer, plan a place at a made-up point and deploy there (so
    config.yml changes and a deployment row is written), enter a placeholder
    access token, save a made-up Wi-Fi network, and publish two made-up events; with TM_DEV_SEAL_DETECTION=1, turn one
    camera's detection on. Nothing here is real."""
    status = request_from_this_machine(address, f"{API}/setup/status").json()
    code = setup_code_from_file(host)
    assert code is not None, "couldn't read the unit's setup code from its root-only file"
    admin = f"tmdev-seal-{secrets.token_hex(3)}"
    password = Redacted(secrets.token_urlsafe(18), "the test administrator's password")
    claimed = request_from_this_machine(address, f"{API}/setup/claim", "POST",
                                        body={"setup_code": code, "username": admin, "password": password,
                                              "eula_version": status["eula"]["version"]})
    del code
    assert claimed.status == 201, f"claiming the unit answered {claimed.status}"
    cookie = session(address, admin, password)
    viewer = request_from_this_machine(address, f"{API}/users", "POST", cookie,
                                       {"username": f"{admin}-viewer",
                                        "password": Redacted(secrets.token_urlsafe(18), "the test viewer's password")})
    assert viewer.status == 201, f"adding a viewer answered {viewer.status}"
    place = request_from_this_machine(address, f"{API}/surveys", "POST", cookie,
                                      {"description": "made-up place", "lat": 1.5, "lon": 2.5})
    assert place.status == 201, f"planning a place answered {place.status}"
    deployed = request_from_this_machine(address, f"{API}/surveys/{place.json()['id']}/deploy", "POST", cookie, {})
    assert deployed.status == 200, f"deploying the place answered {deployed.status}"
    started = request_from_this_machine(address, f"{API}/secrets/{TOKEN}", "POST", cookie,
                                        {"value": TOKEN_PLACEHOLDER})
    job = started.json().get("id") if started.status == 202 else None
    assert job, f"entering the placeholder token answered {started.status}"
    assert wait_for_job(address, cookie, job, JOB_WAIT_SECONDS)[0] == "succeeded", "the token's job"
    with host.sudo():
        host.check_output(f"nmcli connection add type wifi con-name {WIFI} ifname wlan0 ssid {WIFI} "
                          "connection.autoconnect no")
    key, name, width, height = made_up_camera(host, expect, codedir, node_red_config, frigate_config)
    now = pi_now(host)
    for n in range(2):
        after = made_up_after(f"{now:.6f}-tmseal{n}", name, width, height, now - 3 + n, now - 2 + n)
        # The token's job restarts Node-RED, whose broker is gone for a few seconds after the job says it's done.
        publish_on_pi(host, "frigate/events", {"type": "end", "before": dict(after), "after": after},
                      wait=BROKER_WAIT_SECONDS)
    if DETECTION:
        turned = request_from_this_machine(address, f"{API}/cameras/{key}/frigate-detection", "PUT", cookie,
                                           {"enabled": True})
        assert turned.status == 200, f"turning detection on answered {turned.status}"
        assert frigate_detection(host).get(name) is True, "detection didn't turn on"


def seal(host, system_user):
    """Run the seal with nothing on its input: (exit status, the card's key names). The card itself is dropped."""
    login = host.check_output("id -un").strip()
    name = host.check_output("hostname").strip()
    argv = ["tm-control", "seal", "--name", name, "--used-unit"]
    if login != system_user:
        argv += ["--bench-login", login]
    with host.sudo():
        result = host.run(f"{shlex.join(argv)} </dev/null")
    rc, lines = result.rc, result.stdout.strip().splitlines()
    del result
    try:
        keys = set(json.loads(lines[-1])) if lines else set()
    except (ValueError, TypeError):
        keys = set()
    del lines
    return rc, keys


def test_a_sealed_unit_equals_a_fresh_install(host, address, expect, codedir, node_red_config, frigate_config):
    assert expect["pii_free"] is True, "the seal's test runs only on a unit marked tm_expect.pii_free: true"
    assert not is_claimed(address), "the unit is claimed; the seal's test starts from a fresh install"
    manifest = unit_record.unit_manifest(host)
    footing = unit_record.accounts_in_the_way(host.check_output("getent passwd"), system_user=manifest.installing_user,
                                              code_owner=manifest.codeowner, login=host.check_output("id -un").strip())
    wifi = host.run(f"nmcli -g GENERAL.CONNECTION device show {shlex.quote(manifest.network.wifi_device)}")
    footing += unit_record.wifi_in_the_way(wifi.stdout if wifi.rc == 0 else "", manifest.network.hotspot_profile)
    assert footing == [], " ".join(footing)
    layout = unit_record.unit_layout(host)
    with host.sudo():
        copies = [host.file(f"{layout.as_installed_dir}/{name}").exists
                  for name in ("frigate-config.yml", "node-red-config.yml")]
    assert copies == [True, True], "the installer's two copies aren't both there"
    fresh = unit_record.take(host, layout)
    in_the_way = unit_record.in_the_way_from_the_record(fresh, system_user=manifest.installing_user,
                                                        hotspot_profile=manifest.network.hotspot_profile,
                                                        secrets_dir=str(layout.secrets_dir))
    assert in_the_way == [], " ".join(in_the_way)

    use_the_unit(host, address, expect, codedir, node_red_config, frigate_config)
    print(f"seal test: the detection part {'ran' if DETECTION else 'did not run (TM_DEV_SEAL_DETECTION unset)'}")
    rc, keys = seal(host, unit_record.unit_manifest(host).installing_user)
    sealed = unit_record.take(host, layout)

    assert rc == STOPPED, f"the seal exited {rc}, not {STOPPED} (stopped at the answer)"
    assert keys == CARD_KEYS, "the card's key names"
    # Every difference, one a line: each names a path and what about it changed, never a file's content.
    different = unit_record.differences(fresh, sealed)
    assert different == [], f"{len(different)} differences:\n" + "\n".join(different)
    assert sealed["facts"]["secrets"][TOKEN] is True, "the access token wasn't kept"
    assert not any(frigate_detection(host).values()), "detection is on in Frigate after the seal"
