"""The checks before an update starts: which rows appear and in what order, how each probed row reads its probe, and
what blocks a start. The probes (NetworkManager, the filesystem, the firmware's flags, timedatectl, the restart flag)
are stood in for; nothing here reads the machine."""

import copy
import json
from pathlib import Path

import pytest

from tm_control.adapters import network, sysinfo, timedate
from tm_control.core.checks import Check
from tm_control.core.manifest import Manifest, UpdateInfo
from tm_control.core.settings import Settings
from tm_control.modules.update import checks
from tm_control.modules.update.run import derive

FIXTURES = Path(__file__).parent / "fixtures"
BOOT = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
GB = 1_000_000_000


def manifest(codedir=None, **changes):
    base = copy.deepcopy(json.loads((FIXTURES / "manifest.json").read_text()))
    if codedir is not None:
        base["codedir"] = str(codedir)
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key].update(value)
        else:
            base[key] = value
    return Manifest.model_validate(base)


def the_run(status):
    found = derive(json.loads((FIXTURES / "update_state_running.json").read_text()), unit_running=True, marker=False,
                   boot_id=BOOT)
    return found.model_copy(update={"status": status})


class Machine:
    """The probes' answers, set by a test, and a record of what was asked."""

    def __init__(self, tmp_path):
        self.tmp_path = tmp_path
        self.connectivity = "full"
        self.free = 100 * GB
        self.disk_asked = []
        self.throttled = {"raw": "0x0", "now": [], "since_boot": []}
        self.device_time = "2026-11-28T10:00:00+00:00"
        self.shown = True
        self.restart = tmp_path / "reboot-required"
        self.codedir = tmp_path / "code"
        self.db_bytes = 0
        self.update_dir = tmp_path / "update"
        self.update_dir.mkdir()

    def settings(self):
        return Settings.from_env({"TM_CONTROL_BIND": "127.0.0.1:8090", "TM_UPDATE_DIR": str(self.update_dir)})

    def manifest(self, **changes):
        database = self.codedir / "node-red-tm" / "db"
        database.mkdir(parents=True, exist_ok=True)
        with open(database / "tmdb.sqlite", "wb") as file:
            file.truncate(self.db_bytes)
        return manifest(self.codedir, **changes)

    def before_start(self, run=None, **changes):
        return checks.before_start(self.manifest(**changes), run, self.settings())


@pytest.fixture
def machine(tmp_path, monkeypatch):
    machine = Machine(tmp_path)

    def disk(path):
        machine.disk_asked.append(path)
        if machine.free is None:
            return None
        return {"path": path, "total": 500 * GB, "used": 0, "free": machine.free}

    def throttled():
        if isinstance(machine.throttled, Exception):
            raise machine.throttled
        return machine.throttled

    def show():
        if not machine.shown:
            return None
        return timedate.TimeState(
            device_time=machine.device_time, timezone="UTC",
            ntp=timedate.Ntp(enabled=True, synchronized=True, available=True), rtc_time=None,
        )

    monkeypatch.setattr(network, "connectivity", lambda: machine.connectivity)
    monkeypatch.setattr(sysinfo, "disk", disk)
    monkeypatch.setattr(sysinfo, "throttled", throttled)
    monkeypatch.setattr(timedate, "show", show)
    monkeypatch.setattr(checks, "REBOOT_REQUIRED", machine.restart)
    return machine


def by_id(found):
    return {check.id: check for check in found}


def test_a_clean_unit_lists_the_five_probed_rows_and_nothing_else(machine):
    found = machine.before_start()
    assert [(c.id, c.status) for c in found] == [
        ("update.internet", "ok"), ("update.space", "ok"), ("update.power", "ok"), ("update.clock", "ok"),
        ("update.restart", "ok"),
    ]
    assert all(c.title and c.detail for c in found)
    assert not checks.blocks(found, retrying=False)


def test_the_rows_come_in_the_planned_order(machine):
    machine.restart.write_text("")
    everything = dict(update={"repo": ""}, options={"plate_recognizer": True},
                      git={"commit": "0" * 40, "branch": "x", "modified": True})
    found = machine.before_start(the_run("cut_off"), **everything)
    assert [c.id for c in found] == [
        "update.source", "update.addon", "update.cut_off", "update.internet", "update.space", "update.power",
        "update.clock", "update.restart", "update.modified",
    ]
    assert [c.title for c in found][2:] == [
        "Update cut off", "Internet", "Free storage", "Power", "Clock", "Restart waiting", "Installed files changed",
    ]
    assert by_id(found)["update.cut_off"].detail == (
        "An update was cut off while it was switching. Finish it before you start another."
    )


def test_while_a_run_is_running_nothing_is_probed(machine, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a probe ran")

    monkeypatch.setattr(network, "connectivity", refuse)
    monkeypatch.setattr(sysinfo, "disk", refuse)
    monkeypatch.setattr(sysinfo, "throttled", refuse)
    monkeypatch.setattr(timedate, "show", refuse)
    found = machine.before_start(the_run("running"), update={"repo": ""}, options={"plate_recognizer": True},
                                 git={"commit": "0" * 40, "branch": "x", "modified": True})
    assert [c.id for c in found] == ["update.source", "update.addon", "update.running"]
    assert checks.blocks(found, retrying=False)


def test_a_changed_copy_is_still_listed_after_the_probed_rows(machine):
    found = machine.before_start(git={"commit": "0" * 40, "branch": "x", "modified": True})
    assert [c.id for c in found][-1] == "update.modified"
    assert by_id(found)["update.modified"].status == "warn"


@pytest.mark.parametrize(("value", "status"), [("full", "ok"), ("portal", "warn"), ("limited", "warn"),
                                               ("none", "warn"), ("unknown", "unknown"), (None, "unknown")])
def test_the_internet_row_follows_networkmanagers_word(machine, value, status):
    machine.connectivity = value
    row = by_id(machine.before_start())["update.internet"]
    assert row.status == status
    if status == "ok":
        assert row.detail == "Connected."
    if status == "warn":
        assert row.detail == (
            "The device doesn't seem to be connected to the internet. An update downloads the new version first."
        )
    assert not checks.blocks([row], retrying=False)


@pytest.mark.parametrize(("free", "db", "status"), [(9_000_000_000, 0, "ok"), (7_999_999_999, 0, "error"),
                                                     (8_000_000_000, 0, "ok"), (10_000_000_000, 2_000_000_000, "error"),
                                                     (10_400_000_000, 2_000_000_000, "ok")])
def test_the_space_row_uses_the_updates_own_sum(machine, free, db, status):
    machine.free, machine.db_bytes = free, db
    row = by_id(machine.before_start())["update.space"]
    needed = checks.space_needed(db)
    assert row.status == status
    assert f"{needed / 1e9:.1f} GB" in row.detail and f"{free / 1e9:.1f} GB" in row.detail
    assert checks.blocks([row], retrying=False) is (status == "error")


def test_the_space_row_words(machine):
    machine.free = 9_100_000_000
    assert by_id(machine.before_start())["update.space"].detail == "9.1 GB free. The update needs 8.0 GB."
    machine.free, machine.db_bytes = 6_200_000_000, 0
    row = by_id(machine.before_start())["update.space"]
    assert row.status == "error"
    assert row.detail == (
        "Only 6.2 GB free. The update needs 8.0 GB. Free up space, for example by keeping Frigate's recordings for "
        "fewer days."
    )


def test_the_space_sum_is_eight_gb_and_one_and_a_fifth_of_the_database():
    assert checks.SPACE_BASE == 8_000_000_000
    assert [checks.space_needed(db) for db in (0, 1, 5, 2_500_000_000)] == [8_000_000_000, 8_000_000_002,
                                                                           8_000_000_006, 11_000_000_000]


def test_the_space_row_measures_the_update_folders_filesystem_or_the_roots(machine):
    machine.before_start()
    assert machine.disk_asked == [str(machine.update_dir)]
    machine.disk_asked.clear()
    machine.update_dir.rmdir()
    machine.before_start()
    assert machine.disk_asked == ["/"]


def test_a_missing_database_counts_as_empty(machine):
    machine.free = 8_000_000_000
    machine.before_start()  # writes the file
    (machine.codedir / "node-red-tm" / "db" / "tmdb.sqlite").unlink()
    found = checks.before_start(manifest(machine.codedir), None, machine.settings())
    assert by_id(found)["update.space"].status == "ok"


def test_storage_that_cannot_be_read_is_unknown_and_blocks_nothing(machine):
    machine.free = None
    row = by_id(machine.before_start())["update.space"]
    assert row.status == "unknown"
    assert not checks.blocks([row], retrying=False)


def test_under_voltage_is_a_warning_and_blocks_nothing(machine):
    machine.throttled = {"raw": "0x1", "now": ["under_voltage"], "since_boot": ["under_voltage"]}
    row = by_id(machine.before_start())["update.power"]
    assert (row.id, row.title, row.status) == ("update.power", "Power", "warn")
    assert row.detail
    assert not checks.blocks([row], retrying=False)


def test_a_clock_before_2026_blocks_and_links_the_date_and_time_page(machine):
    machine.device_time = "2025-06-01T00:00:00+00:00"
    row = by_id(machine.before_start())["update.clock"]
    assert (row.id, row.title, row.status) == ("update.clock", "Clock", "error")
    assert row.fix is not None and row.fix.kind == "link" and row.fix.href == "/time"
    assert checks.blocks([row], retrying=False)


def test_a_waiting_restart_blocks_and_links_the_device_page(machine):
    machine.restart.write_text("")
    row = by_id(machine.before_start())["update.restart"]
    assert row.status == "error"
    assert row.detail == (
        "The device has a restart waiting from an earlier change. Restart it on the Device page, then come back."
    )
    assert row.fix is not None and row.fix.kind == "link" and row.fix.href == "/device#power"
    assert row.fix.text == "Device page"
    machine.restart.unlink()
    assert by_id(machine.before_start())["update.restart"].detail == "No restart is waiting."


def test_a_probe_that_raises_becomes_an_unknown_row_with_its_own_id(machine):
    machine.throttled = OSError("no vcgencmd")
    found = by_id(machine.before_start())
    assert found["update.power"].status == "unknown"
    assert "no vcgencmd" not in found["update.power"].detail
    assert found["update.internet"].status == "ok"
    assert not checks.blocks(list(found.values()), retrying=False)


def test_a_cut_off_run_blocks_a_new_start_but_not_its_own_finish(machine):
    found = machine.before_start(the_run("cut_off"))
    assert by_id(found)["update.cut_off"].status == "error"
    assert checks.blocks(found, retrying=False) is True
    assert checks.blocks(found, retrying=True) is False


def test_a_cut_off_run_with_low_space_blocks_its_finish_too(machine):
    machine.free = 1 * GB
    found = machine.before_start(the_run("cut_off"))
    assert checks.blocks(found, retrying=True) is True


def test_the_other_runs_do_not_add_the_cut_off_row(machine):
    for status in ("failed", "ok", "interrupted"):
        assert "update.cut_off" not in [c.id for c in machine.before_start(the_run(status))]


def test_probed_rows_given_stand_in_for_the_five(machine, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a probe ran")

    monkeypatch.setattr(network, "connectivity", refuse)
    given = [Check(id=f"update.{name}", title=name, status="ok", detail="fine") for name in
             ("internet", "space", "power", "clock", "restart")]
    found = checks.before_start(machine.manifest(), None, machine.settings(), probed=given)
    assert found == given


def test_each_optional_row_appears_only_when_it_applies(machine):
    def optional(found):
        return [c.id for c in found if not c.id.startswith(("update.internet", "update.space", "update.power",
                                                              "update.clock", "update.restart"))]

    only_source = machine.before_start(the_run("failed"), update={"repo": "not a repo"})
    assert optional(only_source) == ["update.source"]
    assert optional(machine.before_start(the_run("ok"), update={"repo": "a/b"})) == []
    assert optional(machine.before_start(options={"plate_recognizer": True})) == ["update.addon"]
    modified = machine.before_start(git={"commit": "0" * 40, "branch": "x", "modified": True})
    assert optional(modified) == ["update.modified"]
    assert all(c.title and c.detail for c in only_source)


def test_an_unusable_update_block_is_an_unknown_source(machine):
    unusable = machine.manifest(update="nonsense")
    assert unusable.update == UpdateInfo(repo="", channel="stable")
    found = checks.before_start(unusable, None, machine.settings())
    assert [c.id for c in found][0] == "update.source"
    assert [c.id for c in found if c.id == "update.source"] == ["update.source"]


def test_the_space_row_gives_both_numbers_with_one_decimal(machine):
    machine.db_bytes = 2_000_000_000
    machine.free = 10_000_000_000
    row = by_id(machine.before_start())["update.space"]
    assert row.status == "error"
    assert row.detail == (
        "Only 10.0 GB free. The update needs 10.4 GB. Free up space, for example by keeping Frigate's recordings "
        "for fewer days."
    )
    machine.free = 12_345_000_000
    assert by_id(machine.before_start())["update.space"].detail == "12.3 GB free. The update needs 10.4 GB."


def test_a_source_that_is_unknown_still_lists_the_probed_rows(machine):
    found = machine.before_start(update={"repo": ""})
    assert [c.id for c in found][0] == "update.source"
    assert "update.internet" in [c.id for c in found]


def test_a_to_do_clock_is_a_warning_in_the_update_checks(monkeypatch):
    from tm_control.core.checks import Context, Fix

    link = Fix(kind="link", text="Set the date and time", href="/time")
    row = Check(id="time.plausible", title="Clock", status="todo", detail="Set the date and time.", fix=link)
    monkeypatch.setattr(checks, "time_clock", lambda context: [row])
    (found,) = checks.clock(Context(settings=None, manifest=None, secrets=None))
    assert (found.id, found.title, found.status) == ("update.clock", "Clock", "warn")
    assert found.detail == "Set the date and time." and found.fix == link
