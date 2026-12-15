"""The record of a unit that the seal's device test takes before and after: what `differences` lets through, and what
it names. The records are made up: no device is asked."""

import base64
import contextlib
import copy
import json
import shlex
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devpi" / "tests"))
import unit_record  # noqa: E402

BACKEND = Path(__file__).resolve().parents[2] / "tm-control" / "backend"

CODE, STATE, SECRETS, HOME = "/opt/traffic-monitor", "/var/lib/tm-control", "/etc/traffic-monitor/secrets", "/home/pi"
TM_CONTROL = "/usr/local/lib/traffic-monitor/tm-control/backend/tm_control"
HASH_A, HASH_B = "a" * 64, "b" * 64


def entry(sha256=HASH_A, owner="root:root", mode="0644", kind="file"):
    return {"type": kind, "sha256": sha256, "owner": owner, "mode": mode}


def fresh():
    files = {
        f"{STATE}/state.sqlite": entry(owner="tmadmin:tmadmin", mode="0600"),
        f"{CODE}/node-red-tm/db/tmdb.sqlite": entry(owner="tmadmin:tmadmin"),
        f"{CODE}/frigate/config/frigate.db": entry(),
        f"{CODE}/frigate/config/frigate.db-wal": entry(),
        f"{CODE}/node-red-tm/db/tmdb.sqlite-journal": entry(owner="tmadmin:tmadmin"),
        f"{CODE}/frigate/config/config.yml": entry(owner="tmadmin:tmadmin"),
        f"{CODE}/frigate/config/.exports": entry(),
        f"{CODE}/frigate/config/.vacuum": entry(),
        f"{CODE}/frigate/config/.search_stats.json": entry(),
        f"{CODE}/node-red-tm/data/.config.runtime.json": entry(owner="tmadmin:tmadmin"),
        f"{CODE}/node-red-tm/node-red-tm.env": entry(owner="tmadmin:tmadmin", mode="0640"),
        f"{SECRETS}/thingsboard_access_token": entry(sha256=None, mode="0640"),
        "/etc/traffic-monitor/setup-code": entry(sha256=None, mode="0600"),
        "/boot/firmware/user-data": entry(),
        "/boot/firmware/network-config": entry(),
        "/var/lib/cloud/instance/user-data.txt": entry(),
        "/var/log/syslog": entry(sha256=None),
        "/run/traffic-monitor/network-scan.json": entry(sha256=None),
        f"{HOME}/.tmsetup/reboot-required": entry(owner="pi:pi"),
        f"{HOME}/.ansible": entry(sha256=None, owner="pi:pi", mode="0755", kind="dir"),
        f"{HOME}/tmsetup-20261210-101500.log": entry(owner="pi:pi"),
        f"{HOME}/.bash_history": entry(owner="pi:pi", mode="0600"),
        "/root/.ansible": entry(sha256=None, mode="0700", kind="dir"),
    }
    return {
        "layout": {"codedir": CODE, "state_dir": STATE, "secrets_dir": SECRETS, "system_home": HOME,
                   "boot_dir": "/boot/firmware", "setup_code_file": "/etc/traffic-monitor/setup-code",
                   "update_dir": "/var/lib/traffic-monitor/update"},
        "files": files,
        "images": ["localhost/frigate-tm:0.8.0@1111", "localhost/node-red-tm:0.8.0@2222"],
        "wifi": {"tm-hotspot": "802-11-wireless", "Wired connection 1": "802-3-ethernet"},
        "accounts": {"pi": {"password": True, "keys": False}, "tmdev": {"password": False, "keys": True}},
        "enabled": ["frigate.service", "tm-control.service"],
        "facts": {"claimed": False, "code_file": True,
                  "secrets": {"thingsboard_access_token": False, "frigate_plus_api_key": False}},
    }


def changed(change):
    sealed = copy.deepcopy(fresh())
    change(sealed)
    return unit_record.differences(fresh(), sealed)


def test_two_equal_records_have_no_differences():
    assert unit_record.differences(fresh(), fresh()) == []


ALLOWED = {
    "the access token's file": lambda r: r["files"][f"{SECRETS}/thingsboard_access_token"].update(mode="0600"),
    "the access token set": lambda r: r["facts"]["secrets"].update(thingsboard_access_token=True),
    "the control app's records": lambda r: r["files"][f"{STATE}/state.sqlite"].update(sha256=HASH_B),
    "Node-RED's database": lambda r: r["files"][f"{CODE}/node-red-tm/db/tmdb.sqlite"].update(sha256=HASH_B),
    "Frigate's database": lambda r: r["files"][f"{CODE}/frigate/config/frigate.db"].update(sha256=HASH_B),
    "the setup code": lambda r: r["files"]["/etc/traffic-monitor/setup-code"].update(sha256=HASH_B),
    "user-data scrubbed": lambda r: r["files"]["/boot/firmware/user-data"].update(sha256=HASH_B),
    "network-config gone": lambda r: r["files"].pop("/boot/firmware/network-config"),
    "cloud-init's cache gone": lambda r: r["files"].pop("/var/lib/cloud/instance/user-data.txt"),
    "cloud-init turned off": lambda r: r["files"].update({"/etc/cloud/cloud-init.disabled": entry()}),
    "the installer's traces gone": lambda r: r["files"].pop(f"{HOME}/.tmsetup/reboot-required"),
    "the installer's Ansible folder gone": lambda r: r["files"].pop(f"{HOME}/.ansible"),
    "root's Ansible folder gone": lambda r: r["files"].pop("/root/.ansible"),
    "the installer's log gone": lambda r: r["files"].pop(f"{HOME}/tmsetup-20261210-101500.log"),
    "a history file gone": lambda r: r["files"].pop(f"{HOME}/.bash_history"),
    "a log changed": lambda r: r["files"].update({"/var/log/syslog": entry(sha256=None, mode="0640")}),
    "a new log": lambda r: r["files"].update({"/var/log/journal/x/system.journal": entry(sha256=None)}),
    "a file in memory": lambda r: r["files"].pop("/run/traffic-monitor/network-scan.json"),
    "a lease written again": lambda r: r["files"].update({"/var/lib/NetworkManager/dnsmasq-wlan0.leases":
                                                          entry(sha256=None)}),
    "the networks' timestamps": lambda r: r["files"].update({"/var/lib/NetworkManager/timestamps": entry(sha256=None)}),
    "Frigate's exports file written again": lambda r: r["files"][f"{CODE}/frigate/config/.exports"].update(
        sha256=HASH_B),
    "Frigate's vacuum time written again": lambda r: r["files"][f"{CODE}/frigate/config/.vacuum"].update(
        sha256=HASH_B),
    "Frigate's search stats not written yet": lambda r: r["files"].pop(f"{CODE}/frigate/config/.search_stats.json"),
    "Node-RED's runtime file written again": lambda r: r["files"][
        f"{CODE}/node-red-tm/data/.config.runtime.json"].update(sha256=HASH_B),
    "a database's write-ahead log written again": lambda r: r["files"][f"{CODE}/frigate/config/frigate.db-wal"].update(
        sha256=HASH_B),
    "a database's shared memory made": lambda r: r["files"].update({f"{CODE}/frigate/config/frigate.db-shm": entry()}),
    "a database's journal gone": lambda r: r["files"].pop(f"{CODE}/node-red-tm/db/tmdb.sqlite-journal"),
    "Frigate's preview folders": lambda r: r["files"].update({
        f"{CODE}/frigate/storage/clips/previews": entry(sha256=None, mode="0755", kind="dir"),
        f"{CODE}/frigate/storage/clips/previews/picam_h265": entry(sha256=None, mode="0755", kind="dir")}),
    "the run lock the seal takes": lambda r: r["files"].update({
        "/var/lib/traffic-monitor/update/lock": entry(sha256=None)}),
    "Python's byte-code caches written by the seal": lambda r: r["files"].update({
        f"{TM_CONTROL}/__pycache__": entry(sha256=None, mode="0755", kind="dir"),
        f"{TM_CONTROL}/__pycache__/fake.cpython-313.pyc": entry()}),
}


def test_a_file_in_a_byte_code_cache_that_isnt_byte_code_is_named():
    path = f"{TM_CONTROL}/__pycache__/notes.txt"
    assert changed(lambda r: r["files"].update({path: entry()})) == [
        f"{path} is on the sealed unit but wasn't on the fresh one."]


def test_a_byte_code_file_outside_a_cache_is_named():
    path = f"{TM_CONTROL}/fake.pyc"
    assert changed(lambda r: r["files"].update({path: entry()})) == [
        f"{path} is on the sealed unit but wasn't on the fresh one."]


def test_a_byte_code_cache_outside_the_control_apps_code_is_named():
    """Only root's run of the seal writes byte code, and only in the control app's code folder: a cache in a folder
    the seal empties is named."""
    path = f"{STATE}/__pycache__/x.cpython-313.pyc"
    assert changed(lambda r: r["files"].update({path: entry()})) == [
        f"{path} is on the sealed unit but wasn't on the fresh one."]


def test_a_link_named_like_a_byte_code_cache_is_named():
    path = f"{TM_CONTROL}/__pycache__"
    assert changed(lambda r: r["files"].update({path: entry(sha256=None, kind="link")})) == [
        f"{path} is on the sealed unit but wasn't on the fresh one."]


def test_a_byte_code_file_that_goes_is_named():
    path = f"{TM_CONTROL}/__pycache__/x.cpython-313.pyc"
    before = fresh()
    before["files"][path] = entry()
    sealed = copy.deepcopy(before)
    sealed["files"].pop(path)
    assert unit_record.differences(before, sealed) == [f"{path} was on the fresh unit but is gone from the sealed one."]


def test_a_root_owned_companion_of_the_control_apps_records_is_named():
    """Only the control app and seal-facts open state.sqlite, both as its owner: a companion owned by anyone else is
    the trace of another opening it."""
    path = f"{STATE}/state.sqlite-shm"
    assert changed(lambda r: r["files"].update({path: entry(mode="0600")})) == [
        f"{path} is on the sealed unit but wasn't on the fresh one."]


def test_a_companion_of_the_control_apps_records_with_their_owner_is_allowed():
    path = f"{STATE}/state.sqlite-wal"
    assert changed(lambda r: r["files"].update({path: entry(owner="tmadmin:tmadmin", mode="0600")})) == []


def test_a_companion_that_isnt_a_file_is_named():
    path = f"{CODE}/node-red-tm/db/tmdb.sqlite-wal"
    assert changed(lambda r: r["files"].update({path: entry(sha256=None, mode="0755", kind="dir")})) == [
        f"{path} is on the sealed unit but wasn't on the fresh one."]


def test_a_companion_whose_owner_changed_is_named():
    path = f"{CODE}/frigate/config/frigate.db-wal"
    found = changed(lambda r: r["files"][path].update(owner="tmadmin:tmadmin", sha256=HASH_B))
    assert found == [f"{path} changed: its owner."]


def test_a_file_in_frigates_preview_folder_is_still_named():
    """Frigate makes its preview folders while it runs; a preview in them would be data, so a file there is named."""
    path = f"{CODE}/frigate/storage/clips/previews/picam_h265/1.mp4"
    assert changed(lambda r: r["files"].update({path: entry(sha256=None)})) == [
        f"{path} is on the sealed unit but wasn't on the fresh one."]


def test_a_companion_of_a_file_that_isnt_a_database_is_named():
    path = f"{CODE}/frigate/config/config.yml-wal"
    assert changed(lambda r: r["files"].update({path: entry()})) == [
        f"{path} is on the sealed unit but wasn't on the fresh one."]


def test_the_run_lock_going_is_named():
    def lock_gone(r):
        r["files"].pop("/var/lib/traffic-monitor/update/lock")
    def with_lock(r):
        r["files"]["/var/lib/traffic-monitor/update/lock"] = entry(sha256=None)
    before = fresh()
    with_lock(before)
    sealed = copy.deepcopy(before)
    lock_gone(sealed)
    assert unit_record.differences(before, sealed) == [
        "/var/lib/traffic-monitor/update/lock was on the fresh unit but is gone from the sealed one."]


def test_another_file_beside_frigates_settings_is_still_named():
    """Only the files Frigate and Node-RED write at a start are passed over: another hidden file there is named."""
    found = changed(lambda r: r["files"].update({f"{CODE}/frigate/config/.timeline": entry()}))
    assert found == [f"{CODE}/frigate/config/.timeline is on the sealed unit but wasn't on the fresh one."]


@pytest.mark.parametrize("change", ALLOWED.values(), ids=ALLOWED.keys())
def test_each_allowed_difference_alone_is_no_difference(change):
    assert changed(change) == []


def test_a_database_must_be_on_both():
    found = changed(lambda r: r["files"].pop(f"{CODE}/frigate/config/frigate.db"))
    assert found == [f"{CODE}/frigate/config/frigate.db was on the fresh unit but is gone from the sealed one."]


def test_a_trace_that_appears_is_a_difference():
    found = changed(lambda r: r["files"].update({f"{HOME}/.python_history": entry(owner="pi:pi")}))
    assert found == [f"{HOME}/.python_history is on the sealed unit but wasn't on the fresh one."]


def test_a_file_only_on_the_sealed_unit_is_named():
    found = changed(lambda r: r["files"].update({f"{CODE}/frigate/storage/clips/x.jpg": entry(sha256=None)}))
    assert found == [f"{CODE}/frigate/storage/clips/x.jpg is on the sealed unit but wasn't on the fresh one."]


def test_a_changed_settings_file_names_what_changed_and_no_content():
    found = changed(lambda r: r["files"][f"{CODE}/frigate/config/config.yml"].update(sha256=HASH_B, mode="0600"))
    assert found == [f"{CODE}/frigate/config/config.yml changed: its contents, its mode."]
    assert HASH_A not in found[0] and HASH_B not in found[0]


def test_an_extra_account_is_named():
    found = changed(lambda r: r["accounts"].update({"visitor": {"password": True, "keys": False}}))
    assert found == ["The account visitor is on the sealed unit but wasn't on the fresh one."]


def test_an_account_that_gained_a_key_file_is_named():
    found = changed(lambda r: r["accounts"]["pi"].update(keys=True))
    assert found == ["The account pi changed: a key file."]


def test_an_extra_wifi_profile_is_named():
    found = changed(lambda r: r["wifi"].update({"made-up-network": "802-11-wireless"}))
    assert found == ["The network profile made-up-network is on the sealed unit but wasn't on the fresh one."]


def test_a_newly_enabled_unit_is_named():
    found = changed(lambda r: r["enabled"].append("ssh-extra.service"))
    assert found == ["The unit ssh-extra.service is enabled on the sealed unit but wasn't on the fresh one."]


def test_an_image_that_went_is_named():
    found = changed(lambda r: r["images"].remove("localhost/node-red-tm:0.8.0@2222"))
    assert found == ["The image localhost/node-red-tm:0.8.0@2222 was on the fresh unit but is gone from the sealed "
                     "one."]


def test_a_claimed_unit_is_a_difference():
    assert changed(lambda r: r["facts"].update(claimed=True)) == ["The fact claimed changed: False, then True."]


def test_another_secret_set_is_a_difference():
    found = changed(lambda r: r["facts"]["secrets"].update(frigate_plus_api_key=True))
    assert found == ["The fact secret frigate_plus_api_key changed: False, then True."]


def test_what_a_start_writes_is_allowed_only_by_name(monkeypatch):
    path = f"{CODE}/node-red-tm/data/.made-up-start-file"
    found = changed(lambda r: r["files"].update({path: entry(owner="tmadmin:tmadmin")}))
    assert found == [f"{path} is on the sealed unit but wasn't on the fresh one."]
    monkeypatch.setattr(unit_record, "RESTART_WRITES", ("{codedir}/node-red-tm/data/.made-up-start-file",))
    assert changed(lambda r: r["files"].update({path: entry(owner="tmadmin:tmadmin")})) == []


# take(): the plan it sends to the Pi, read from the store list


class FakeHost:
    """Answers take()'s one command with a made-up record and keeps the plan it was sent."""

    class Result:
        rc, stderr = 0, ""
        stdout = json.dumps({"files": {}, "images": [], "wifi": {}, "accounts": {}, "enabled": [],
                             "facts": {"claimed": False, "code_file": True, "secrets": {}}})

    def __init__(self):
        self.plan = None

    @contextlib.contextmanager
    def sudo(self):
        yield

    def run(self, command):
        self.plan = json.loads(base64.b64decode(shlex.split(command)[-1]))
        return self.Result()


def layout(tmp_path):
    from tm_control.core.manifest import Manifest
    from tm_control.core.settings import Settings
    from tm_control.seal.stores import Layout

    manifest = Manifest.model_validate(json.loads((BACKEND / "tests/fixtures/manifest.json").read_text()))
    return Layout.of(Settings.from_env({}), manifest, Path("/home/pi"))


def test_the_record_compares_only_what_it_records():
    assert {key for key, _ in unit_record.FIELDS} == {"sha256", "type", "owner", "mode", "target"}


def test_a_link_with_a_new_target_is_named():
    record = fresh()
    record["files"]["/etc/localtime"] = entry(sha256=None, kind="link") | {"target": "/usr/share/zoneinfo/Etc/UTC"}
    sealed = copy.deepcopy(record)
    sealed["files"]["/etc/localtime"]["target"] = "/usr/share/zoneinfo/Europe/Berlin"
    assert unit_record.differences(record, sealed) == ["/etc/localtime changed: its target."]


def test_the_pi_script_records_a_links_target_outside_the_private_places():
    assert 'os.readlink(path)' in unit_record.PI_RECORD


def test_the_pi_script_compiles():
    compile(unit_record.PI_RECORD, "pi-record", "exec")


def test_take_walks_every_place_the_store_list_names_but_the_images(tmp_path):
    from tm_control.seal.stores import stores

    host, units = FakeHost(), layout(tmp_path)
    record = unit_record.take(host, units)
    assert set(host.plan["roots"]) == {str(entry.path) for entry in stores(units)} - {unit_record.IMAGES}
    assert record["layout"]["codedir"] == str(units.codedir)


def test_take_records_private_places_by_path_only(tmp_path):
    host, units = FakeHost(), layout(tmp_path)
    unit_record.take(host, units)
    private = {str(units.codedir / "frigate/storage"), str(units.state_dir / "pictures"),
               str(units.state_dir / "handover"), "/var/log", str(units.secrets_dir), str(units.setup_code_file),
               "/etc/NetworkManager/system-connections", "/etc/shadow", "/var/lib/NetworkManager"}
    assert private <= set(host.plan["paths_only"])


# What the seal would refuse, read before the test uses the unit

PASSWD = """root:x:0:0:root:/root:/bin/bash
nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin
tmadmin:x:999:999::/var/lib/tmadmin:/usr/sbin/nologin
pi:x:1000:1000:,,,:/home/pi:/bin/bash
tmdev:x:1001:1001::/home/tmdev:/bin/bash
"""


def test_another_account_is_named_before_the_unit_is_used():
    keep = {"system_user": "pi", "code_owner": "tmadmin", "login": "tmdev"}
    assert unit_record.accounts_in_the_way(PASSWD, **keep) == []
    found = unit_record.accounts_in_the_way(PASSWD + "owner:x:1002:1002::/home/owner:/bin/bash\n", **keep)
    assert len(found) == 1 and "owner" in found[0]
    # The test's own login is the system account on a unit it installed: the owner's account is then in the way.
    found = unit_record.accounts_in_the_way(PASSWD, system_user="tmdev", code_owner="tmadmin", login="tmdev")
    assert len(found) == 1 and "pi" in found[0]


@pytest.mark.parametrize("answer, in_the_way", [("", False), ("--\n", False), ("tm-hotspot\n", False),
                                                 ("home-network\n", True), ("Wired connection 1\n", True)])
def test_a_unit_on_a_wifi_network_is_named_before_the_unit_is_used(answer, in_the_way):
    found = unit_record.wifi_in_the_way(answer, "tm-hotspot")
    assert bool(found) is in_the_way
    assert all("home-network" not in sentence for sentence in found)


def test_networkmanagers_own_files_must_stay_as_they_were():
    record = fresh()
    record["files"]["/var/lib/NetworkManager/secret_key"] = entry(sha256=None, mode="0600")
    sealed = copy.deepcopy(record)
    sealed["files"].pop("/var/lib/NetworkManager/secret_key")
    assert unit_record.differences(record, sealed) == [
        "/var/lib/NetworkManager/secret_key was on the fresh unit but is gone from the sealed one."]


IN_THE_WAY = {"system_user": "pi", "hotspot_profile": "tm-hotspot", "secrets_dir": SECRETS}


def with_hotspot_password(record):
    record["files"][f"{SECRETS}/hotspot_password"] = entry(sha256=None, mode="0640")
    return record


def test_a_fresh_record_has_nothing_in_the_way():
    assert unit_record.in_the_way_from_the_record(with_hotspot_password(fresh()), **IN_THE_WAY) == []


def test_another_working_password_is_named_before_the_unit_is_used():
    record = with_hotspot_password(fresh())
    record["accounts"]["root"] = {"password": True, "keys": False}
    found = unit_record.in_the_way_from_the_record(record, **IN_THE_WAY)
    assert len(found) == 1 and "root" in found[0] and "pi" not in found[0].split()


def test_a_missing_hotspot_is_named_before_the_unit_is_used():
    record = with_hotspot_password(fresh())
    record["wifi"].pop("tm-hotspot")
    found = unit_record.in_the_way_from_the_record(record, **IN_THE_WAY)
    assert len(found) == 1 and "hotspot" in found[0]


def test_a_missing_hotspot_password_is_named_before_the_unit_is_used():
    found = unit_record.in_the_way_from_the_record(fresh(), **IN_THE_WAY)
    assert len(found) == 1 and "password" in found[0]
