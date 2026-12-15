"""Removing and resetting what the list says. Everything happens in a tree under tmp_path; every account, name, network,
and value here is made up."""

import os
import pwd
import re
import stat
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from tm_control.adapters import network
from tm_control.adapters.command import CommandResult
from tm_control.core.manifest import load_manifest
from tm_control.core.settings import Settings
from tm_control.seal import SealError, wipe
from tm_control.seal.facts import TM_CONTROL
from tm_control.seal.stores import (
    CORAL_LABELS,
    FRIGATE_COPY,
    KEEP,
    NODE_RED_COPY,
    NODE_RED_DATA_KEEP,
    REMOVE,
    RESET,
    Layout,
    stores,
)
from tm_control.seal.wipe import (
    USER_DATA,
    air_quality_on,
    carry_out,
    clear_logs,
    empty,
    forget_wifi,
    leftovers,
    clear_leases,
    hotspot_down,
    links_in_place,
    new_setup_code,
    remove,
    restore_settings,
    scrub_first_boot,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
HOSTNAME = "tm-4f2a"
CODE_SHAPE = re.compile(r"[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{4}-[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{4}")
HOTSPOT_UUID = "uuid-hotspot"

# Entries that are folders without their contents; every other entry without contents is a file.
FOLDERS = {"control.etc", "control.secrets", "code.dir", "first_boot.partition", "system.kept.1", "system.kept.2",
           "account.installer.1", "account.installer.2", "root.traces.3", "network.wifi", "logs.journal",
           "bench.login", "ssh"}
KEPT_FOLDERS = {"node_modules", "model_cache"}

NODE_RED_COPY_TEXT = """\
deployment:
    survey_id: ''
sensors:
    airquality_monitors:
        sensorname01:
            enabled: false
            mqtt_topic_incoming: readings
thingsboard:
    enabled: false
    host: maintainer.example.org
"""
FRIGATE_COPY_TEXT = "mqtt:\n  enabled: true\ncameras:\n  picam_h265:\n    detect:\n      enabled: false\n"
NODE_RED_USED = """\
deployment:
    survey_id: 4c1e0f6a
    heading_deg: 270
sensors:
    airquality_monitors:
        sensorname01:
            enabled: {enabled}
            mqtt_topic_incoming: aq/site-one
            deployment:
                lat: 45.0001
                lon: -122.0001
thingsboard:
    enabled: true
    host: own.example.org
"""
FRIGATE_USED = "mqtt:\n  enabled: true\ncameras:\n  picam_h265:\n    detect:\n      enabled: true\n"
OLD_USER_DATA = "#cloud-config\nusers:\n  - name: tmdev\n    passwd: made-up-hash\n"


class Unit:
    """A used bench unit laid out under tmp_path: every entry of the list there, with a file in each folder."""

    def __init__(self, tmp_path, monkeypatch, *, air_quality=True):
        self.manifest = load_manifest(FIXTURES / "manifest.json")
        self.layout = Layout.of(Settings.from_env({}), self.manifest, Path("/home/pi"), root=tmp_path / "root")
        self.outside = tmp_path / "outside"
        self.calls, self.inputs = [], []
        self.migrate = None  # a function of argv, standing in for what tm-control migrate does to a file
        self.saved = [network.SavedWifi("uuid-home", "home", "home", True, 0, 0, False),
                      network.SavedWifi("uuid-cafe", "cafe", "cafe", True, 0, 0, False)]
        monkeypatch.setattr(network, "saved_wifi", lambda: self.saved)
        monkeypatch.setattr(wipe, "account_ids", lambda name: (os.getuid(), os.getgid()))
        self.nodered = self.layout.codedir / "node-red-tm/config/config.yml"
        self.frigate = self.layout.codedir / "frigate/config/config.yml"
        self._lay_out(air_quality)

    def _lay_out(self, air_quality):
        for entry in stores(self.layout):
            path = entry.path
            if entry.contents:
                path.mkdir(parents=True, exist_ok=True)
                for name in entry.keep:
                    if not (path / name).exists():
                        self._put(path / name, folder=name in KEPT_FOLDERS)
                if entry.only:
                    for pattern in entry.only:
                        self._file(path / pattern.replace("*", "20261201T000000Z"), "an old copy")
                elif entry.key != "control.copies":
                    self._file(path / f"{entry.key}-file", f"what {entry.key} holds")
                    self._file(path / f"{entry.key}-folder/inner", f"what {entry.key} holds inside")
            elif entry.mark != RESET:
                self._put(path, folder=entry.key in FOLDERS)
        copies = self.layout.as_installed_dir
        self._file(copies / FRIGATE_COPY, FRIGATE_COPY_TEXT, 0o600)
        self._file(copies / NODE_RED_COPY, NODE_RED_COPY_TEXT, 0o600)
        self._file(self.nodered, NODE_RED_USED.format(enabled="true" if air_quality else "false"), 0o640)
        self._file(self.frigate, FRIGATE_USED, 0o640)
        for folder in (self.nodered.parent, self.frigate.parent):
            self._file(folder / "config.yml.20261201T000000Z.bak", "an old setting")
            self._file(folder / "config.yml.20261101T000000Z.migrate.bak", "a moved setting")
            self._file(folder / "config.yml~", "an editor's copy")
        self._file(self.layout.setup_code_file, "ABCD-EFGH\n", 0o600)
        self._file(self.layout.root / "etc/NetworkManager/system-connections/tm-hotspot.nmconnection", "[wifi]\n")
        self._file(self.layout.root / "var/log/journal/machine/system.journal", "a log")
        for name in ("wtmp", "btmp", "lastlog"):
            self._file(self.layout.root / "var/log" / name, "a login record")
        self._file(self.layout.root / "var/lib/wtmpdb/wtmp.db", "a login record")
        self._file(self.layout.root / "var/lib/lastlog/lastlog2.db", "a login record")
        self._file(self.layout.boot_dir / "user-data", OLD_USER_DATA)
        (self.layout.root / "etc/cloud").mkdir(parents=True, exist_ok=True)
        self._file(self.layout.root / "etc/shadow", "pi:$y$made-up:20000::::::\n")
        self._file(self.layout.root / "etc/sudoers.d/90-cloud-init-users", "tmdev ALL=(ALL) NOPASSWD:ALL\n")
        self._file(self.layout.root / "etc/ssh/sshd_config", "PasswordAuthentication no\n")
        self._file(self.layout.system_home / "tmsetup-20261201T000000.log", "an install's log")
        self._file(self.layout.system_home / "enviroplus-monitor/settings.yml", "a sensor's settings")

    def _put(self, path, folder):
        if folder:
            self._file(path / "kept-file", "kept")
        else:
            self._file(path, f"what {path.name} holds")

    @staticmethod
    def _file(path, text, mode=0o644):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(mode)

    def run(self, argv, *, timeout=30, input=None, **options):
        self.calls.append(list(argv))
        if input is not None:
            self.inputs.append((list(argv), input))
        if "migrate" in argv:
            if self.migrate is not None:
                self.migrate(argv)
            return CommandResult(0, f"{argv[-1]}: up to date\n", "", False)
        if argv[-1] == "set-setup-code":
            # As on a device: storing the code opens the control app's database, which makes a new one in the state
            # folder the removing just emptied (WAL mode, so with its two side files).
            for name in ("state.sqlite", "state.sqlite-wal", "state.sqlite-shm"):
                self._file(self.layout.state_dir / name, "the new state database")
            return CommandResult(0, "stored\n", "", False)
        return CommandResult(0, "", "", False)

    def carry_out(self):
        return carry_out(self.layout, self.manifest, HOSTNAME, self.run)

    def code(self):
        return self.layout.setup_code_file.read_text()


@pytest.fixture
def unit(tmp_path, monkeypatch):
    return Unit(tmp_path, monkeypatch)


def snapshot(layout):
    """Bytes, mode, and owner of everything a KEEP entry speaks for (a folder without contents: the folder alone)."""
    found = {}
    for entry in stores(layout):
        if entry.mark != KEEP or not os.path.lexists(entry.path):
            continue
        paths = [entry.path]
        if entry.contents:
            paths += sorted(entry.path.rglob("*"))
        for path in paths:
            info = path.lstat()
            data = path.read_bytes() if stat.S_ISREG(info.st_mode) else None
            found[path] = (data, stat.S_IMODE(info.st_mode), info.st_uid, info.st_gid)
    return found


def names(folder):
    return sorted(path.name for path in folder.iterdir())


# empty() and remove()


def test_emptying_a_folder_keeps_the_names_it_is_told_to(tmp_path):
    for name in ("a", "b", "c"):
        (tmp_path / name).write_text(name)
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "inner").write_text("inner")
    assert empty(tmp_path, keep=("b",)) == 3
    assert names(tmp_path) == ["b"]


def test_emptying_with_patterns_removes_only_what_matches(tmp_path):
    for name in ("frigate.env", "frigate.env.123~", "frigate.env.20261201T000000Z.bak", "config"):
        (tmp_path / name).write_text(name)
    assert empty(tmp_path, only=("*~", "*.bak")) == 2
    assert names(tmp_path) == ["config", "frigate.env"]


def test_emptying_a_folder_removes_a_link_and_leaves_its_target(tmp_path):
    folder, target = tmp_path / "folder", tmp_path / "target"
    folder.mkdir()
    target.mkdir()
    (target / "precious").write_text("precious")
    (tmp_path / "precious-file").write_text("precious")
    (folder / "to-a-folder").symlink_to(target)
    (folder / "to-a-file").symlink_to(tmp_path / "precious-file")
    (folder / "dangling").symlink_to(tmp_path / "nothing-here")
    assert empty(folder) == 3
    assert names(folder) == []
    assert (target / "precious").read_text() == "precious"
    assert (tmp_path / "precious-file").read_text() == "precious"


def test_a_link_in_place_of_a_folder_is_refused(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (target / "precious").write_text("precious")
    (tmp_path / "folder").symlink_to(target)
    with pytest.raises(SealError):
        empty(tmp_path / "folder")
    assert names(target) == ["precious"]


def test_a_file_in_place_of_a_folder_is_refused(tmp_path):
    (tmp_path / "folder").write_text("not a folder")
    with pytest.raises(SealError):
        empty(tmp_path / "folder")
    assert (tmp_path / "folder").read_text() == "not a folder"


def test_emptying_a_folder_that_isnt_there_is_nothing(tmp_path):
    assert empty(tmp_path / "not-there") == 0


def test_removing_a_link_leaves_its_target(tmp_path):
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "precious").write_text("precious")
    (tmp_path / "link").symlink_to(tmp_path / "target")
    assert remove(tmp_path / "link") is True
    assert not os.path.lexists(tmp_path / "link")
    assert (tmp_path / "target" / "precious").read_text() == "precious"


def test_removing_a_folder_or_a_file_and_then_nothing(tmp_path):
    (tmp_path / "folder" / "inner").mkdir(parents=True)
    (tmp_path / "file").write_text("x")
    assert remove(tmp_path / "folder") is True
    assert remove(tmp_path / "file") is True
    assert remove(tmp_path / "file") is False
    assert names(tmp_path) == []


# The whole list


def test_every_remove_entry_is_gone_and_every_keep_entry_is_as_it_was(unit):
    before = snapshot(unit.layout)
    unit.carry_out()
    assert leftovers(unit.layout) == []
    after = snapshot(unit.layout)
    assert after == before
    for entry in stores(unit.layout):
        if entry.mark == REMOVE and not entry.contents:
            assert not os.path.lexists(entry.path), entry.key
    assert (unit.layout.system_home / "enviroplus-monitor/settings.yml").read_text() == "a sensor's settings"
    assert names(unit.layout.codedir / "node-red-tm/data") == sorted(NODE_RED_DATA_KEEP)


def test_the_settings_are_the_copies_after_the_seal(tmp_path, monkeypatch):
    unit = Unit(tmp_path, monkeypatch, air_quality=False)
    unit.carry_out()
    assert unit.nodered.read_text() == NODE_RED_COPY_TEXT
    assert unit.frigate.read_text() == FRIGATE_COPY_TEXT
    for path in (unit.nodered, unit.frigate):
        assert stat.S_IMODE(path.lstat().st_mode) == 0o640
        assert stat.S_ISREG(path.lstat().st_mode)


def test_a_settings_file_that_was_missing_gets_the_code_owners_and_0640(unit, monkeypatch):
    unit.frigate.unlink()
    asked = []
    monkeypatch.setattr(wipe, "account_ids", lambda name: asked.append(name) or (os.getuid(), os.getgid()))
    restore_settings(unit.layout, unit.manifest, unit.run)
    assert unit.frigate.read_text() == FRIGATE_COPY_TEXT
    assert stat.S_IMODE(unit.frigate.stat().st_mode) == 0o640
    assert asked == ["tmadmin"]


def test_the_migrations_run_as_the_installer_runs_them(unit):
    unit.carry_out()
    migrations = [call for call in unit.calls if "migrate" in call]
    assert migrations == [
        [TM_CONTROL, "migrate", "--secrets-dir", str(unit.layout.secrets_dir), "--node-red-config", str(unit.nodered)],
        ["/usr/sbin/runuser", "-u", "tmadmin", "--", TM_CONTROL, "migrate", "--frigate-config", str(unit.frigate)],
    ]


def test_a_failed_migration_stops_the_seal(unit):
    def failing(argv, **options):
        if "migrate" in argv:
            return CommandResult(1, "", "WARNING: something", False)
        return unit.run(argv, **options)

    with pytest.raises(SealError):
        restore_settings(unit.layout, unit.manifest, failing)


def test_an_air_quality_entry_that_was_on_is_put_back(unit):
    unit.carry_out()
    found = YAML(typ="safe", pure=True).load(unit.nodered.read_text())
    expected = YAML(typ="safe", pure=True).load(NODE_RED_COPY_TEXT)
    expected["sensors"]["airquality_monitors"]["sensorname01"] = {"enabled": True,
                                                                   "mqtt_topic_incoming": "aq/site-one"}
    assert found == expected
    assert "45.0001" not in unit.nodered.read_text()
    assert "    airquality_monitors:\n        sensorname01:\n            enabled: true\n" in unit.nodered.read_text()


def test_an_air_quality_entry_that_was_off_is_the_copys(tmp_path, monkeypatch):
    unit = Unit(tmp_path, monkeypatch, air_quality=False)
    unit.carry_out()
    assert unit.nodered.read_text() == NODE_RED_COPY_TEXT


def test_an_air_quality_entry_the_copy_lacks_is_added(unit):
    copy = unit.layout.as_installed_dir / NODE_RED_COPY
    copy.write_text("thingsboard:\n    enabled: false\n")
    restore_settings(unit.layout, unit.manifest, unit.run)
    found = YAML(typ="safe", pure=True).load(unit.nodered.read_text())
    assert found == {"thingsboard": {"enabled": False},
                     "sensors": {"airquality_monitors": {"sensorname01": {"enabled": True,
                                                                          "mqtt_topic_incoming": "aq/site-one"}}}}


@pytest.mark.parametrize("data, expected", [
    (None, {}),
    ({}, {}),
    ({"sensors": None}, {}),
    ({"sensors": {"airquality_monitors": ["not", "a", "mapping"]}}, {}),
    ({"sensors": {"airquality_monitors": {"a": {"enabled": "true"}, "b": None,
                                          "c": {"enabled": True, "deployment": {"lat": 1}, "topic": "t"}}}},
     {"c": {"enabled": True, "topic": "t"}}),
], ids=["no-file", "empty", "no-sensors", "a-list", "only-the-one-that-is-on"])
def test_air_quality_on_takes_only_entries_that_are_on(data, expected):
    assert air_quality_on(data) == expected


def test_no_backup_is_left_beside_the_settings(unit):
    def migrate_with_a_backup(argv):
        path = Path(argv[-1])
        (path.parent / f"{path.name}.20261212T000000Z.migrate.bak").write_text("what migrate kept")

    unit.migrate = migrate_with_a_backup
    unit.carry_out()
    assert names(unit.nodered.parent) == ["config.yml"]
    assert names(unit.frigate.parent) == ["config.yml", CORAL_LABELS, "model_cache"]


# Wi-Fi, the first-boot files, the setup code, the logs


def test_every_saved_network_is_forgotten_and_the_hotspot_is_not(unit):
    assert forget_wifi(unit.run) == 2
    assert unit.calls == [["nmcli", "connection", "delete", "uuid", "uuid-home"],
                          ["nmcli", "connection", "delete", "uuid", "uuid-cafe"]]
    assert all(HOTSPOT_UUID not in call for call in unit.calls)


def test_wifi_that_cant_be_read_or_forgotten_stops_the_seal(unit):
    unit.saved = None
    with pytest.raises(SealError):
        forget_wifi(unit.run)
    unit.saved = [network.SavedWifi("uuid-home", "home", "home", True, 0, 0, False)]
    with pytest.raises(SealError):
        forget_wifi(lambda argv, **options: CommandResult(10, "", "", False))


def test_user_data_is_the_five_lines_with_the_units_name(unit):
    unit.carry_out()
    assert (unit.layout.boot_dir / "user-data").read_text() == (
        "#cloud-config\nhostname: tm-4f2a\nmanage_etc_hosts: true\nusers: []\nssh_pwauth: false\n")
    assert USER_DATA.format(hostname=HOSTNAME) == (unit.layout.boot_dir / "user-data").read_text()
    assert (unit.layout.root / "etc/cloud/cloud-init.disabled").is_file()
    assert names(unit.layout.boot_dir) == ["kept-file", "user-data"]


def test_a_unit_with_no_user_data_gets_none(unit):
    (unit.layout.boot_dir / "user-data").unlink()
    (unit.layout.root / "etc/cloud").rmdir()
    scrub_first_boot(unit.layout, HOSTNAME)
    assert not (unit.layout.boot_dir / "user-data").exists()
    assert not (unit.layout.root / "etc/cloud").exists()


@pytest.mark.parametrize("hostname", ["", "tm-4f2a\nusers: [x]", "-tm", "tm 4f2a", "a" * 64])
def test_a_hostname_that_isnt_one_writes_no_user_data(unit, hostname):
    with pytest.raises(SealError):
        scrub_first_boot(unit.layout, hostname)
    assert (unit.layout.boot_dir / "user-data").read_text() == OLD_USER_DATA


def test_the_new_code_reaches_the_file_and_the_command_and_nothing_else(unit):
    assert new_setup_code(unit.layout, unit.run) is None
    text = unit.code()
    assert CODE_SHAPE.fullmatch(text.removesuffix("\n")) and text.endswith("\n") and text.count("\n") == 1
    code = text.strip()
    assert stat.S_IMODE(unit.layout.setup_code_file.stat().st_mode) == 0o600
    owner = unit.layout.state_dir.stat().st_uid
    assert unit.inputs == [(["/usr/sbin/runuser", "-u", pwd.getpwuid(owner).pw_name, "--", TM_CONTROL,
                             "set-setup-code"], f"{code}\n".encode("ascii"))]
    assert all(code not in " ".join(call) for call in unit.calls)


def test_a_code_the_state_refuses_stops_the_seal_without_the_code_in_its_text(unit):
    def refusing(argv, **options):
        return CommandResult(3, "claimed\n", "", False)

    with pytest.raises(SealError) as raised:
        new_setup_code(unit.layout, refusing)
    assert unit.code().strip() not in str(raised.value)


def test_a_second_run_finds_nothing_to_remove_and_still_makes_a_new_code(unit):
    unit.carry_out()
    first = unit.code()
    calls = len(unit.calls)
    unit.carry_out()
    assert leftovers(unit.layout) == []
    assert unit.code() != first and CODE_SHAPE.fullmatch(unit.code().strip())
    assert sum(1 for call in unit.calls[calls:] if call[-1] == "set-setup-code") == 1


def test_the_logs_are_rotated_vacuumed_and_the_login_records_cut_to_nothing(unit):
    record = unit.layout.root / "var/log/wtmp"
    clear_logs(unit.layout, unit.run)
    assert unit.calls == [["journalctl", "--rotate"], ["journalctl", "--vacuum-time=1s"]]
    for path in (record, unit.layout.root / "var/log/btmp", unit.layout.root / "var/log/lastlog",
                 unit.layout.root / "var/lib/wtmpdb/wtmp.db", unit.layout.root / "var/lib/lastlog/lastlog2.db"):
        assert path.read_bytes() == b"", path


def test_a_login_record_that_is_a_link_is_not_followed(unit):
    record = unit.layout.root / "var/log/btmp"
    record.unlink()
    (unit.outside / "precious").parent.mkdir(parents=True)
    (unit.outside / "precious").write_text("precious")
    record.symlink_to(unit.outside / "precious")
    clear_logs(unit.layout, unit.run)
    assert (unit.outside / "precious").read_text() == "precious"


def test_a_journal_that_wont_clear_stops_the_seal(unit):
    with pytest.raises(SealError):
        clear_logs(unit.layout, lambda argv, **options: CommandResult(1, "", "", False))


# What is left, and links where folders should be


def test_leftovers_names_an_entry_that_is_still_there(unit):
    unit.carry_out()
    (unit.layout.codedir / "frigate/storage/clips").mkdir()
    (unit.layout.codedir / "frigate/storage/clips/a-clip").write_text("some-file-content")
    (unit.layout.system_home / ".bash_history").write_text("some-history-content")
    found = leftovers(unit.layout)
    assert found == ["frigate.storage", "account.history.1"]
    assert "content" not in " ".join(found)


def test_leftovers_reads_the_first_boot_files_and_the_code(unit):
    unit.carry_out()
    (unit.layout.boot_dir / "user-data").write_text(OLD_USER_DATA)
    unit.layout.setup_code_file.unlink()
    assert leftovers(unit.layout) == ["control.setup_code", "first_boot.user_data"]


def test_a_link_where_a_folder_should_be_is_found(unit):
    db = unit.layout.codedir / "node-red-tm/db"
    unit.outside.mkdir()
    (unit.outside / "precious").write_text("precious")
    for path in db.iterdir():
        remove(path)
    db.rmdir()
    db.symlink_to(unit.outside)
    assert links_in_place(unit.layout) == [db]


def test_a_link_above_a_folder_the_seal_empties_is_found(unit):
    home = unit.layout.system_home
    real = unit.outside / "pi"
    real.parent.mkdir(parents=True)
    home.rename(real)
    home.symlink_to(real)
    found = links_in_place(unit.layout)
    assert home in found


def test_a_link_where_a_folder_should_be_stops_the_seal_before_anything_goes(unit):
    db = unit.layout.codedir / "node-red-tm/db"
    unit.outside.mkdir()
    (unit.outside / "precious").write_text("precious")
    for path in db.iterdir():
        remove(path)
    db.rmdir()
    db.symlink_to(unit.outside)
    with pytest.raises(SealError):
        unit.carry_out()
    assert (unit.layout.state_dir / "control.state-file").exists()
    assert unit.calls == []
    assert (unit.outside / "precious").read_text() == "precious"


def test_settings_that_are_a_link_are_not_read_through_and_the_link_is_replaced(unit):
    target = unit.outside / "elsewhere.yml"
    target.parent.mkdir(parents=True)
    target.write_text(NODE_RED_USED.format(enabled="true"))
    unit.nodered.unlink()
    unit.nodered.symlink_to(target)
    restore_settings(unit.layout, unit.manifest, unit.run)
    assert not unit.nodered.is_symlink()
    assert unit.nodered.read_text() == NODE_RED_COPY_TEXT
    assert target.read_text() == NODE_RED_USED.format(enabled="true")


def test_the_authorized_keys_stay_until_the_last_step(unit):
    keys = [unit.layout.system_home / ".ssh/authorized_keys", unit.layout.root / "root/.ssh/authorized_keys"]
    for path in keys:
        unit._file(path, "ssh-ed25519 made-up\n", 0o600)
    unit.carry_out()
    assert all(path.exists() for path in keys)
    assert not (unit.layout.system_home / ".ssh/known_hosts").exists()
    assert leftovers(unit.layout) == []


def test_a_link_in_place_of_roots_ssh_folder_is_found(unit):
    ssh = unit.layout.root / "root/.ssh"
    unit.outside.mkdir()
    remove(ssh)
    ssh.symlink_to(unit.outside)
    assert ssh in links_in_place(unit.layout)


NM_NAMES = ("dnsmasq-wlan0.leases", "internal-16f3b164-e0c6-367e-915e-2f15e99c168f-eth0.lease", "seen-bssids",
            "timestamps", "secret_key", "NetworkManager.state", "NetworkManager-intern.conf")


def test_the_leases_go_and_networkmanagers_own_key_stays(unit):
    folder = unit.layout.root / "var/lib/NetworkManager"
    for name in NM_NAMES:
        unit._file(folder / name, f"what {name} holds")
    unit.carry_out()
    assert names(folder) == ["NetworkManager-intern.conf", "NetworkManager.state", "secret_key"]


def test_a_lease_written_again_after_the_removing_is_no_leftover(unit):
    """NetworkManager runs through the seal and writes its files again; the last step clears them once more."""
    unit.carry_out()
    unit._file(unit.layout.root / "var/lib/NetworkManager/timestamps", "written again")
    assert leftovers(unit.layout) == []


def test_clearing_the_leases_again_takes_only_the_leases(unit):
    folder = unit.layout.root / "var/lib/NetworkManager"
    for name in NM_NAMES:
        unit._file(folder / name, f"what {name} holds")
    clear_leases(unit.layout)
    assert names(folder) == ["NetworkManager-intern.conf", "NetworkManager.state", "secret_key"]


@pytest.mark.parametrize("status, down", [(0, True), (10, True), (1, False)])
def test_the_hotspot_goes_down_by_its_profile_name(status, down):
    calls = []

    def run(argv, **options):
        calls.append(list(argv))
        return CommandResult(status, "", "", False)

    assert hotspot_down("tm-hotspot", run) is down  # 10: not active, so already down
    assert calls == [["nmcli", "connection", "down", "id", "tm-hotspot"]]


def test_the_new_state_database_is_no_leftover(unit):
    """Storing the new setup code makes the control app's new database in the state folder the removing emptied;
    that database (and its side files) is what a fresh install holds, not something left."""
    unit.carry_out()
    assert names(unit.layout.state_dir) == ["state.sqlite", "state.sqlite-shm", "state.sqlite-wal"]
    assert leftovers(unit.layout) == []


def test_anything_else_in_the_state_folder_is_a_leftover(unit):
    unit.carry_out()
    (unit.layout.state_dir / "pictures").mkdir()
    assert leftovers(unit.layout) == ["control.state"]


def test_the_state_folder_must_be_empty_before_the_new_database_is_made(unit, monkeypatch):
    """Whether the old database went is judged before the new one exists: a state.sqlite still there when the code
    would be stored stops the seal, and the code is never stored."""
    scrub = wipe.scrub_first_boot

    def scrub_then_a_stray(layout, hostname):
        scrub(layout, hostname)
        unit._file(layout.state_dir / "state.sqlite", "the old database")

    monkeypatch.setattr(wipe, "scrub_first_boot", scrub_then_a_stray)
    with pytest.raises(SealError, match="control.state"):
        unit.carry_out()
    assert not any(call[-1] == "set-setup-code" for call in unit.calls)


def test_the_coral_models_labels_stay(unit):
    """On a unit with a Coral the installer puts the model's labels beside Frigate's settings; Frigate won't start
    without them, so the seal keeps them."""
    labels = unit.layout.codedir / "frigate/config/labels-coco17.txt"
    unit._file(labels, "person\nbicycle\n")
    unit.carry_out()
    assert labels.read_text() == "person\nbicycle\n"


def test_the_installers_build_files_stay(unit):
    """The installer builds the Coral's driver package and clones the Hailo's driver in the code folder's tmp, only on a
    first install; it is public code and a built package, so the seal keeps it and a sealed unit holds what a fresh
    one held."""
    clone = unit.layout.codedir / "tmp/hailort-drivers/README.md"
    unit._file(clone, "a driver's readme")
    unit.carry_out()
    assert clone.read_text() == "a driver's readme"
