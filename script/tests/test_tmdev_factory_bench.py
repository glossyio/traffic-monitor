"""tmdev.py's bench commands for units prepared for other people: factory install, claim, token, test, seal, and
status, and the record each unit gets in the run log.

Every test points TM_FACTORY_INVENTORY and TM_DEV_LOG_DIR at its own temporary folder, and replaces every transport
(SSH, the control app, the installer, the device tests) with a stand-in: no test reaches a unit, a printer, or the
network. Card values are made-up markers.
"""

import importlib.machinery
import importlib.util
import sys
from pathlib import Path

import pytest

DEVPI = Path(__file__).resolve().parents[1] / "devpi"
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DEVPI))  # for tmdev's own `import devlog`


def load(path, name):
    """A script by its path, with no bytecode left beside it."""
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    was, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = was
    return module


tmdev = load(DEVPI / "tmdev.py", "tmdev_for_factory_bench")
devlog, factory = tmdev.devlog, tmdev.factory
DevPiError = devlog.DevPiError


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """This test's own factory inventory, run log, and HOME (where the remote install lock lives)."""
    monkeypatch.setenv("TM_FACTORY_INVENTORY", str(tmp_path / "state" / "factory-units.yml"))
    monkeypatch.setenv("TM_DEV_LOG_DIR", str(tmp_path / "log"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return tmp_path


# --- Task 2: the lock remote installs share ------------------------------------------------------

def test_a_dev_deploy_takes_the_same_lock(monkeypatch, tmp_path):
    seen = []

    def fake_stream(argv, save_to=None, *args, **kwargs):
        with pytest.raises(DevPiError, match="another remote install"):
            with devlog.remote_install_lock():
                pass
        seen.append(argv)
        return 0

    monkeypatch.setattr(tmdev, "stream", fake_stream)
    assert tmdev.deploy_remote("tm-dev-01", {"ansible_host": "10.0.0.9"}, REPO, [], tmp_path / "t.log") == 0
    assert seen and "-H" in seen[0]
    with devlog.remote_install_lock():  # free afterwards
        pass


# --- Task 3: a unit's record ---------------------------------------------------------------------

def unit_runs():
    return sorted((devlog.log_dir() / "runs").glob("*-unit-*"))


def test_the_first_item_opens_a_units_record_and_later_ones_join_it():
    tmdev.record("tm-4f2a", tmdev.CARD, "pass")
    tmdev.record("tm-4f2a", tmdev.INSTALLED, "pass", "0.8.0 (abc1234), stable")
    [run] = unit_runs()
    meta = devlog.Run.load(run).meta
    assert meta["kind"] == "unit" and meta["host"] == "tm-4f2a" and meta["title"] == "Unit tm-4f2a"
    assert tmdev.recorded("tm-4f2a")[tmdev.INSTALLED]["note"] == "0.8.0 (abc1234), stable"
    assert list(tmdev.recorded("tm-4f2a")) == [tmdev.CARD, tmdev.INSTALLED]
    assert "Installed" in (run / "checklist.md").read_text()


def test_recording_an_item_again_replaces_it():
    tmdev.record("tm-4f2a", tmdev.TESTS, "fail", "3 failed")
    tmdev.record("tm-4f2a", tmdev.TESTS, "pass", "182 passed")
    assert tmdev.recorded("tm-4f2a")[tmdev.TESTS]["status"] == "pass"
    assert len(tmdev.recorded("tm-4f2a")) == 1


def test_an_unknown_status_is_refused():
    with pytest.raises(DevPiError, match="status"):
        tmdev.record("tm-4f2a", tmdev.TESTS, "great")


def test_a_units_record_is_not_an_open_check():
    tmdev.record("tm-4f2a", tmdev.CARD, "pass")
    assert tmdev.open_checks() == {}
    assert tmdev.pick_check(required=False) is None


def test_two_units_have_two_records():
    tmdev.record("tm-4f2a", tmdev.CARD, "pass")
    tmdev.record("tm-9k3p", tmdev.CARD, "pass")
    assert len(unit_runs()) == 2
    assert tmdev.unit_record("tm-4f2a", create=False).dir != tmdev.unit_record("tm-9k3p", create=False).dir


def test_a_note_is_redacted():
    tmdev.record("tm-4f2a", tmdev.CLAIMED, "pass", "password: hunter22")
    [run] = unit_runs()
    assert "hunter22" not in (run / "items.jsonl").read_text()
    assert "hunter22" not in (run / "checklist.md").read_text()


def test_no_record_reads_as_empty():
    assert tmdev.recorded("tm-4f2a") == {}
    assert tmdev.unit_record("tm-4f2a", create=False) is None
    assert unit_runs() == []


def test_closing_writes_the_log_row_and_a_new_item_then_opens_a_new_record():
    tmdev.record("tm-4f2a", tmdev.SEALED, "pass")
    tmdev.close_record("tm-4f2a", "pass (sealed)", True)
    log = (devlog.log_dir() / "LOG.md").read_text()
    assert "| unit | tm-4f2a |" in log and "pass (sealed)" in log
    assert tmdev.unit_record("tm-4f2a", create=False) is None
    assert tmdev.recorded("tm-4f2a") == {}
    tmdev.record("tm-4f2a", tmdev.CARD, "pass")
    assert len(unit_runs()) == 2


def test_status_lists_each_unit_with_its_items(capsys):
    path = factory.inventory_path()
    inventory = factory.load(path)
    for name, aq in (("tm-4f2a", False), ("tm-9k3p", True)):
        factory.add_unit(inventory, name, factory.unit_entry(
            address=f"{name}.local", login="tmdev", key_file="/k", system_user="owner", country="US", ai="hailo8l",
            air_quality=aq, carded="2026-12-10T18:04:05Z"))
    factory.save(path, inventory)
    tmdev.record("tm-4f2a", tmdev.INSTALLED, "pass", "0.8.0 (abc1234), stable")
    tmdev.record("tm-4f2a", tmdev.TESTS, "fail")
    assert tmdev.main(["factory", "status"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "tm-4f2a  tm-4f2a.local  ai=hailo8l  air_quality=no  Installed=pass  Device tests=fail"
    assert lines[1] == "tm-9k3p  tm-9k3p.local  ai=hailo8l  air_quality=yes"
    assert tmdev.main(["factory", "status", "tm-4f2a"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# Unit tm-4f2a") and "| Device tests | FAIL |" in out
    assert tmdev.main(["factory", "status", "tm-9k3p"]) == 0
    assert "no record" in capsys.readouterr().out
    assert tmdev.main(["factory", "status", "tm-zzz2"]) == 2
