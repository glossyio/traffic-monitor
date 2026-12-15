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


# --- Shared stand-ins for the commands -------------------------------------------------------------

import os
import subprocess

GIT = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
       "-c", "tag.gpgsign=false"]
FAKE_TMSETUP = """#!/bin/bash
printf '%s\\n' "$@" > "$FAKE_ARGS"
echo "ok: [tm-4f2a.local] => msg: This device isn't claimed yet. Open http://tm-4f2a.local/ (or its IP address)\
 and enter the setup code ABCD-EFGH to create the administrator account."
exit "${FAKE_EXIT:-0}"
"""


def make_checkout(root, version="0.8.0", tag=True):
    root.mkdir(parents=True)
    (root / "script" / "ansible" / "roles" / "tmsetup" / "vars").mkdir(parents=True)
    (root / "script" / "tmsetup.sh").write_text(FAKE_TMSETUP)
    (root / "script" / "ansible" / "roles" / "tmsetup" / "vars" / "main.yml").write_text(
        f"---\ntmsetup_tm_version: '{version}'  # the version\n")
    subprocess.run([*GIT, "init", "-q", str(root)], check=True)
    subprocess.run([*GIT, "-C", str(root), "add", "."], check=True)
    subprocess.run([*GIT, "-C", str(root), "commit", "-q", "-m", "release"], check=True)
    if tag:
        subprocess.run([*GIT, "-C", str(root), "tag", f"v{version}"], check=True)
    return root, subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                                check=True).stdout.strip()


def add_units(*names, **overrides):
    """List made-up units in the test's factory inventory; overrides is {name: {path: value}} (path 'tm_factory.x')."""
    path = factory.inventory_path()
    with factory.locked(path):
        inventory = factory.load(path)
        for name in names:
            entry = factory.unit_entry(address=f"{name}.local", login="tmdev", key_file="/keys/tm_dev",
                                       system_user="owner", country="US", ai="hailo8l", air_quality=False,
                                       carded="2026-12-10T18:04:05Z")
            for key, value in overrides.get(name, {}).items():
                *parents, last = key.split(".")
                target = entry
                for parent in parents:
                    target = target[parent]
                target[last] = value
            factory.add_unit(inventory, name, entry)
        factory.save(path, inventory)


class FakeUnit:
    """A Unit stand-in. Class attributes configure each unit by name; instances record what was asked."""
    reachable = {}      # name -> bool (default True)
    commits = {}        # name -> the manifest's commit
    answers_after = {}  # name -> whether wait_until_answering succeeds (default True)
    calls = []

    def __init__(self, name, hostvars, **kwargs):
        self.name, self.hostvars = name, hostvars
        self.address = hostvars.get("ansible_host", name)

    def ssh(self, command, **kwargs):
        FakeUnit.calls.append((self.name, "ssh", command))
        if not FakeUnit.reachable.get(self.name, True):
            raise DevPiError(f"ssh to {self.name} failed (exit 255)")
        return subprocess.CompletedProcess([], 0, "", "")

    def wait_until_answering(self, limit=600):
        FakeUnit.calls.append((self.name, "wait"))
        return FakeUnit.answers_after.get(self.name, True)

    def manifest(self):
        return {"tm_version": "0.8.0", "commit": FakeUnit.commits.get(self.name), "modified": False,
                "channel": "stable", "device_id": "tm-0123456789abcdef"}


@pytest.fixture
def fake_units(monkeypatch):
    for attribute in ("reachable", "commits", "answers_after"):
        monkeypatch.setattr(FakeUnit, attribute, {})
    monkeypatch.setattr(FakeUnit, "calls", [])
    monkeypatch.setattr(tmdev.factory_unit, "Unit", FakeUnit)
    return FakeUnit


@pytest.fixture
def installer(tmp_path, monkeypatch, fake_units):
    """A clean release checkout at v0.8.0 whose tmsetup.sh records its arguments; both units name its commit."""
    root, commit = make_checkout(tmp_path / "checkout")
    monkeypatch.setenv("FAKE_ARGS", str(tmp_path / "args"))
    monkeypatch.delenv("FAKE_EXIT", raising=False)
    add_units("tm-4f2a", "tm-9k3p")
    fake_units.commits.update({"tm-4f2a": commit, "tm-9k3p": commit})
    return root, commit


def installer_args(tmp_path):
    path = tmp_path / "args"
    return path.read_text().splitlines() if path.exists() else None


# --- Task 5: factory install -----------------------------------------------------------------------

def test_install_runs_the_installer_once_for_all_units(installer, tmp_path):
    root, commit = installer
    assert tmdev.main(["factory", "install", "tm-4f2a,tm-9k3p", "--src", str(root)]) == 0
    args = installer_args(tmp_path)
    assert args[args.index("-H") + 1] == "tm-4f2a.local,tm-9k3p.local"
    assert args[args.index("-l") + 1] == "tmdev"
    assert "-private-key=/keys/tm_dev" in args and args[args.index("-w") + 1] == "US"
    assert "e tmsetup_installing_user=owner" in args and "e tmsetup_allow_other_version=true" not in args
    assert "-y" in args and args[args.index("-L") + 1] == "/dev/null"
    for name in ("tm-4f2a", "tm-9k3p"):
        items = tmdev.recorded(name)
        assert items[tmdev.INSTALLED]["status"] == "pass"
        assert items[tmdev.INSTALLED]["note"] == f"0.8.0 ({commit[:7]}), stable"
        assert items[tmdev.CARD] == {**items[tmdev.CARD], "status": "pass", "note": "2026-12-10T18:04:05Z"}
    deploys = [row for row in devlog.read_index() if row["kind"] == "deploy"]
    assert sorted(row["host"] for row in deploys) == ["tm-4f2a", "tm-9k3p"] and all(row["ok"] for row in deploys)



def test_force_configs_rewrites_the_settings_and_says_so(installer, tmp_path):
    # For a detection model of your own: the installer's -f takes the model into the copy the seal puts back.
    root, commit = installer
    assert tmdev.main(["factory", "install", "tm-4f2a", "--src", str(root)]) == 0
    assert "-f" not in installer_args(tmp_path)
    tmdev.record("tm-4f2a", tmdev.TESTS, "pass")
    assert tmdev.main(["factory", "install", "tm-4f2a", "--src", str(root), "--force-configs"]) == 0
    assert "-f" in installer_args(tmp_path) and "-y" in installer_args(tmp_path)
    items = tmdev.recorded("tm-4f2a")
    assert items[tmdev.INSTALLED]["note"] == f"0.8.0 ({commit[:7]}), stable, settings rewritten"
    assert (items[tmdev.TESTS]["status"], items[tmdev.TESTS]["note"]) == ("skip", "installed again since")

@pytest.mark.parametrize("key, value, words", [
    ("tm_factory.wifi_country", "GB", "their Wi-Fi country differs"),
    ("tm_factory.system_user", "someone", "their system account differs"),
    ("ansible_ssh_private_key_file", "/keys/other", "their SSH key differs"),
    ("ansible_user", "other", "their bench login differs"),
])
def test_units_that_differ_cant_share_a_run(installer, tmp_path, capsys, key, value, words):
    root, _ = installer
    add_units("tm-9k3p", **{"tm-9k3p": {key: value}})
    assert tmdev.main(["factory", "install", "tm-4f2a,tm-9k3p", "--src", str(root)]) == 2
    assert f"tm-4f2a and tm-9k3p can't share a run: {words}. Install them in separate runs." in capsys.readouterr().err
    assert installer_args(tmp_path) is None and FakeUnit.calls == []


@pytest.mark.parametrize("fault, words", [("dirty", "has changes"), ("dev", "not a release"),
                                          ("untagged", "release tag")])
def test_a_checkout_that_isnt_a_clean_release_is_refused(tmp_path, monkeypatch, capsys, fake_units, fault, words):
    root, _ = make_checkout(tmp_path / "checkout", version="0.8.1-dev" if fault == "dev" else "0.8.0",
                            tag=fault != "untagged")
    if fault == "dirty":
        (root / "new-file").write_text("x")
    monkeypatch.setenv("FAKE_ARGS", str(tmp_path / "args"))
    add_units("tm-4f2a")
    assert tmdev.main(["factory", "install", "tm-4f2a", "--src", str(root)]) == 2
    err = capsys.readouterr().err
    assert words in err and "Check out a release tag, or add --rehearsal for a unit that won't ship." in err
    assert installer_args(tmp_path) is None and FakeUnit.calls == []


def test_a_rehearsal_installs_from_any_checkout_and_says_so(tmp_path, monkeypatch, fake_units):
    root, commit = make_checkout(tmp_path / "checkout", version="0.8.1-dev", tag=False)
    (root / "new-file").write_text("x")
    monkeypatch.setenv("FAKE_ARGS", str(tmp_path / "args"))
    add_units("tm-4f2a")
    fake_units.commits["tm-4f2a"] = commit
    assert tmdev.main(["factory", "install", "tm-4f2a", "--src", str(root), "--rehearsal"]) == 0
    assert "e tmsetup_allow_other_version=true" in installer_args(tmp_path)
    assert tmdev.recorded("tm-4f2a")[tmdev.INSTALLED]["note"].endswith(", rehearsal")
    [row] = [row for row in devlog.read_index() if row["kind"] == "deploy"]
    assert devlog.Run.load(devlog.log_dir() / row["run"]).meta["rehearsal"] is True


def test_a_unit_that_doesnt_answer_stops_the_run_before_the_installer(installer, tmp_path, capsys):
    root, _ = installer
    FakeUnit.reachable["tm-9k3p"] = False
    assert tmdev.main(["factory", "install", "tm-4f2a,tm-9k3p", "--src", str(root)]) == 2
    assert "tm-9k3p doesn't answer over SSH" in capsys.readouterr().err
    assert installer_args(tmp_path) is None and tmdev.recorded("tm-4f2a") == {}


def test_a_failed_installer_is_a_failed_install_for_every_unit(installer, monkeypatch):
    root, _ = installer
    monkeypatch.setenv("FAKE_EXIT", "4")
    assert tmdev.main(["factory", "install", "tm-4f2a,tm-9k3p", "--src", str(root)]) == 1
    for name in ("tm-4f2a", "tm-9k3p"):
        assert tmdev.recorded(name)[tmdev.INSTALLED] == {**tmdev.recorded(name)[tmdev.INSTALLED], "status": "fail",
                                                         "note": "the installer exited 4"}
    assert not any(row["ok"] for row in devlog.read_index() if row["kind"] == "deploy")


@pytest.mark.parametrize("stop", [KeyboardInterrupt, RuntimeError])
def test_an_install_cut_short_is_a_failed_install_for_every_unit(installer, monkeypatch, capsys, stop):
    # A unit installed before would otherwise keep its pass, and the seal's commit check reads a manifest written late.
    root, _ = installer
    assert tmdev.main(["factory", "install", "tm-4f2a,tm-9k3p", "--src", str(root)]) == 0
    capsys.readouterr()

    def cut_short(argv, path):
        raise stop

    monkeypatch.setattr(tmdev, "stream", cut_short)
    with pytest.raises(stop):
        tmdev.main(["factory", "install", "tm-4f2a,tm-9k3p", "--src", str(root)])
    out = capsys.readouterr().out
    for name in ("tm-4f2a", "tm-9k3p"):
        installed = tmdev.recorded(name)[tmdev.INSTALLED]
        assert (installed["status"], installed["note"]) == ("fail", "the install didn't finish")
        assert f"{name}: not installed: the install didn't finish." in out


def test_a_unit_that_names_another_commit_is_not_installed(installer):
    root, _ = installer
    FakeUnit.commits["tm-9k3p"] = "b" * 40
    assert tmdev.main(["factory", "install", "tm-4f2a,tm-9k3p", "--src", str(root)]) == 1
    assert tmdev.recorded("tm-4f2a")[tmdev.INSTALLED]["status"] == "pass"
    assert tmdev.recorded("tm-9k3p")[tmdev.INSTALLED]["note"] == "the unit doesn't name this commit"


def test_a_unit_that_doesnt_come_back_is_not_installed(installer):
    root, _ = installer
    FakeUnit.answers_after["tm-9k3p"] = False
    assert tmdev.main(["factory", "install", "tm-4f2a,tm-9k3p", "--src", str(root)]) == 1
    assert tmdev.recorded("tm-9k3p")[tmdev.INSTALLED]["status"] == "fail"


def test_an_install_marks_the_tests_as_not_run(installer):
    root, _ = installer
    for item in (tmdev.TESTS, tmdev.LIVE_PASS):
        tmdev.record("tm-4f2a", item, "pass")
    assert tmdev.main(["factory", "install", "tm-4f2a", "--src", str(root)]) == 0
    items = tmdev.recorded("tm-4f2a")
    for item in (tmdev.TESTS, tmdev.LIVE_PASS):
        assert (items[item]["status"], items[item]["note"]) == ("skip", "installed again since")
    assert tmdev.AIR_QUALITY not in items and tmdev.CARD not in items  # the record wasn't new, so no card line


def test_a_second_install_at_once_is_refused(installer, tmp_path, capsys):
    root, _ = installer
    with devlog.remote_install_lock():
        assert tmdev.main(["factory", "install", "tm-4f2a", "--src", str(root)]) == 2
    assert "another remote install" in capsys.readouterr().err and installer_args(tmp_path) is None


def test_the_installers_setup_code_is_not_in_the_saved_log(installer, capsys):
    root, _ = installer
    assert tmdev.main(["factory", "install", "tm-4f2a", "--src", str(root)]) == 0
    [row] = [row for row in devlog.read_index() if row["kind"] == "deploy"]
    saved = (devlog.log_dir() / row["run"] / "tmsetup.log").read_text()
    assert "ABCD-EFGH" not in saved and "<redacted>" in saved
    assert "ABCD-EFGH" not in capsys.readouterr().out


def test_an_unknown_unit_is_refused_before_anything(installer, tmp_path, capsys):
    root, _ = installer
    assert tmdev.main(["factory", "install", "tm-zzz2", "--src", str(root)]) == 2
    assert "has: tm-4f2a, tm-9k3p" in capsys.readouterr().err and installer_args(tmp_path) is None


# --- Task 6: factory claim and factory token -------------------------------------------------------

class BenchUnit:
    """A Unit stand-in for the control app's side. Class attributes configure it; `log` records what was asked."""
    claimed = False
    code = "CODE-MARKER"
    claim_fails = False
    sessions = {}       # username -> password that logs in
    token = False
    log = []
    seen_inventory = None

    def __init__(self, name, hostvars, **kwargs):
        self.name, self.hostvars = name, hostvars
        self.address = hostvars.get("ansible_host", name)

    def setup_status(self):
        return {"claimed": BenchUnit.claimed, "eula": {"version": "3"}}

    def setup_code(self):
        if BenchUnit.claimed:
            raise DevPiError("the unit's card has no setup code: it is already claimed")
        return BenchUnit.code

    def claim(self, username, password):
        BenchUnit.seen_inventory = factory.load(factory.inventory_path())
        BenchUnit.log.append(("claim", username, password))
        if BenchUnit.claim_fails is True:
            raise tmdev.factory_unit.ClaimRefused("the claim answered 403")
        if BenchUnit.claim_fails == "not sent":
            raise tmdev.factory_unit.ClaimNotSent("tm-4f2a doesn't answer")
        if BenchUnit.claim_fails == "before the claim":
            raise KeyboardInterrupt
        BenchUnit.claimed = True
        BenchUnit.sessions[username] = password
        if BenchUnit.claim_fails == "unanswered":  # the claim went through; its answer didn't come back
            raise tmdev.factory_unit.ClaimUnanswered("the claim got no answer")
        if BenchUnit.claim_fails == "errored":  # the claim went through; nginx answered 502
            raise tmdev.factory_unit.ClaimErrored(502)
        if BenchUnit.claim_fails == "unexpected":  # the claim went through; something else broke
            raise RuntimeError("an answer that couldn't be read")
        if BenchUnit.claim_fails == "interrupted":
            raise KeyboardInterrupt

    def session(self, username, password):
        if BenchUnit.sessions.get(username) != password:
            raise DevPiError("the login answered 401")
        return "tm_session=abc"

    def set_token(self, cookie, value):
        BenchUnit.log.append(("set_token", cookie, value))
        BenchUnit.token = True

    def token_set(self, cookie):
        return BenchUnit.token


@pytest.fixture
def bench(monkeypatch):
    monkeypatch.setattr(BenchUnit, "claimed", False)
    monkeypatch.setattr(BenchUnit, "claim_fails", False)
    monkeypatch.setattr(BenchUnit, "sessions", {})
    monkeypatch.setattr(BenchUnit, "token", False)
    monkeypatch.setattr(BenchUnit, "log", [])
    monkeypatch.setattr(BenchUnit, "seen_inventory", None)
    monkeypatch.setattr(tmdev.factory_unit, "Unit", BenchUnit)
    add_units("tm-4f2a")
    return BenchUnit


def login_of(name="tm-4f2a"):
    return factory.units(factory.load(factory.inventory_path()))[name].get("tm_control_login")


def test_claim_saves_the_login_before_it_claims(bench):
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 0
    seen = factory.units(bench.seen_inventory)["tm-4f2a"]["tm_control_login"]
    [(_, username, password)] = bench.log
    assert seen == {"username": "bench", "password": password} == login_of() and username == "bench"
    assert len(password) >= 24
    assert tmdev.recorded("tm-4f2a")[tmdev.CLAIMED]["status"] == "pass"


def test_a_failed_claim_leaves_no_login(bench, capsys):
    bench.claim_fails = True
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 2
    assert login_of() is None and "the claim answered 403" in capsys.readouterr().err
    assert tmdev.CLAIMED not in tmdev.recorded("tm-4f2a")


def test_a_claim_that_was_never_sent_leaves_no_login(bench, capsys):
    bench.claim_fails = "not sent"
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 2
    assert login_of() is None and "tm-4f2a doesn't answer" in capsys.readouterr().err
    assert tmdev.CLAIMED not in tmdev.recorded("tm-4f2a")


def test_a_claim_answered_with_an_error_keeps_its_login_and_the_next_run_finds_it(bench, capsys):
    bench.claim_fails = "errored"
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 2
    [(_, _, password)] = bench.log
    assert login_of() == {"username": "bench", "password": password}
    err = capsys.readouterr().err
    assert ("tm-4f2a answered the claim with an error (502), so its bench password stays in the factory inventory. "
            "Run factory claim again: it finds out whether the claim went through.") in err
    assert password not in err and "CODE-MARKER" not in err
    assert tmdev.CLAIMED not in tmdev.recorded("tm-4f2a")
    bench.claim_fails, bench.log = False, []
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 0
    assert bench.log == [] and "tm-4f2a: already claimed with the bench account." in capsys.readouterr().out


def test_a_claim_that_breaks_after_it_was_sent_keeps_its_login(bench):
    bench.claim_fails = "unexpected"
    with pytest.raises(RuntimeError):
        tmdev.main(["factory", "claim", "tm-4f2a"])
    [(_, _, password)] = bench.log
    assert login_of() == {"username": "bench", "password": password}
    assert tmdev.CLAIMED not in tmdev.recorded("tm-4f2a")


def test_a_claim_with_no_answer_keeps_its_login_and_the_next_run_finds_it(bench, capsys):
    bench.claim_fails = "unanswered"
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 2
    [(_, _, password)] = bench.log
    assert login_of() == {"username": "bench", "password": password}
    assert ("tm-4f2a didn't answer the claim, so its bench password stays in the factory inventory. Run factory "
            "claim again: it finds out whether the claim went through.") in capsys.readouterr().err
    bench.claim_fails, bench.log = False, []
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 0
    assert bench.log == [] and "tm-4f2a: already claimed with the bench account." in capsys.readouterr().out


@pytest.mark.parametrize("when", ["interrupted", "before the claim"])
def test_an_interrupted_claim_keeps_its_login_and_the_next_run_sorts_it_out(bench, when):
    bench.claim_fails = when
    with pytest.raises(KeyboardInterrupt):
        tmdev.main(["factory", "claim", "tm-4f2a"])
    [(_, _, password)] = bench.log
    assert login_of() == {"username": "bench", "password": password}
    bench.claim_fails, bench.log = False, []
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 0
    assert tmdev.recorded("tm-4f2a")[tmdev.CLAIMED]["status"] == "pass"
    assert BenchUnit.sessions["bench"] == login_of()["password"]


def test_a_unit_claimed_by_the_bench_account_is_a_pass_without_a_second_claim(bench, capsys):
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 0
    bench.log.clear()
    capsys.readouterr()
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 0
    assert bench.log == [] and "tm-4f2a: already claimed with the bench account." in capsys.readouterr().out


def test_a_unit_claimed_by_someone_else_is_refused(bench, capsys):
    bench.claimed = True
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 2
    assert ("tm-4f2a is claimed, and not with a bench account this inventory knows. factory claim only claims an"
            " unclaimed unit.") in capsys.readouterr().err
    assert bench.log == []


def test_claim_prints_no_code_and_no_password(bench, capsys):
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 0
    [(_, _, password)] = bench.log
    out, err = capsys.readouterr()
    assert "tm-4f2a: claimed with the bench account. Its password is in the factory inventory until the unit is" \
           " sealed." in out
    run = tmdev.unit_record("tm-4f2a", create=False).dir
    record = "".join(path.read_text() for path in run.iterdir() if path.is_file())
    for secret in ("CODE-MARKER", password):
        assert secret not in out + err + record


def claimed_unit(bench):
    assert tmdev.main(["factory", "claim", "tm-4f2a"]) == 0
    bench.log.clear()


def test_token_reads_without_echo_and_records_only_that_one_is_set(bench, monkeypatch, capsys):
    claimed_unit(bench)
    prompts = []
    monkeypatch.setattr(tmdev, "terminal", lambda: True)
    monkeypatch.setattr(tmdev.getpass, "getpass", lambda prompt: prompts.append(prompt) or "TOKEN-MARKER")
    capsys.readouterr()
    assert tmdev.main(["factory", "token", "tm-4f2a"]) == 0
    assert prompts == ["Access token for tm-4f2a (not shown): "]
    assert bench.log == [("set_token", "tm_session=abc", "TOKEN-MARKER")]
    out, err = capsys.readouterr()
    assert "tm-4f2a: the access token is set. Sharing stays off until the owner turns it on." in out
    assert tmdev.recorded("tm-4f2a")[tmdev.TOKEN_SET]["status"] == "pass"
    run = tmdev.unit_record("tm-4f2a", create=False).dir
    record = "".join(path.read_text() for path in run.iterdir() if path.is_file())
    assert "TOKEN-MARKER" not in out + err + record


def test_token_from_a_pipe_takes_the_first_line(bench, monkeypatch):
    claimed_unit(bench)
    monkeypatch.setattr(tmdev, "terminal", lambda: False)
    monkeypatch.setattr(tmdev.sys, "stdin", __import__("io").StringIO("TOKEN-MARKER\nsecond line\n"))
    assert tmdev.main(["factory", "token", "tm-4f2a"]) == 0
    assert bench.log == [("set_token", "tm_session=abc", "TOKEN-MARKER")]


def test_token_without_a_claim_is_refused(bench, monkeypatch, capsys):
    monkeypatch.setattr(tmdev, "terminal", lambda: False)
    monkeypatch.setattr(tmdev.sys, "stdin", __import__("io").StringIO("TOKEN-MARKER\n"))
    assert tmdev.main(["factory", "token", "tm-4f2a"]) == 2
    assert "tm-4f2a has no bench account yet. Run factory claim first." in capsys.readouterr().err
    assert bench.log == []


def test_an_empty_token_is_refused_and_nothing_is_sent(bench, monkeypatch):
    claimed_unit(bench)
    monkeypatch.setattr(tmdev, "terminal", lambda: False)
    monkeypatch.setattr(tmdev.sys, "stdin", __import__("io").StringIO("\n"))
    assert tmdev.main(["factory", "token", "tm-4f2a"]) == 2
    assert bench.log == [] and tmdev.TOKEN_SET not in tmdev.recorded("tm-4f2a")


def test_a_token_the_unit_doesnt_list_as_set_is_a_failure(bench, monkeypatch):
    claimed_unit(bench)
    monkeypatch.setattr(tmdev, "terminal", lambda: False)
    monkeypatch.setattr(tmdev.sys, "stdin", __import__("io").StringIO("TOKEN-MARKER\n"))
    monkeypatch.setattr(BenchUnit, "token_set", lambda self, cookie: False)
    assert tmdev.main(["factory", "token", "tm-4f2a"]) == 2
    assert tmdev.TOKEN_SET not in tmdev.recorded("tm-4f2a")


# --- Task 7: factory test --------------------------------------------------------------------------

import json
import signal
import time

LivePass = tmdev.factory_unit.LivePass


@pytest.fixture
def tester(bench, monkeypatch):
    """A claimed unit, a terminal, a yes, a suite that passes, and a live pass that passes, each replaceable."""
    claimed_unit(bench)
    state = {"suite": ("182 passed, 14 skipped", True, []), "pytest": [], "pass": LivePass(True, 42.4, True, ""),
             "passes": [], "answer": "y", "asked": []}

    def fake_tests(argv, env):
        state["pytest"].append((argv, env))
        result, ok, results = state["suite"]
        run = devlog.Run.start("suite", env["TM_DEV_HOSTS"])
        (run.dir / "results.jsonl").write_text("".join(json.dumps(row) + "\n" for row in results))
        run.finish(result, ok)
        return 0 if ok else 1

    def fake_pass(unit, cookie, *, say):
        state["passes"].append(cookie)
        return state["pass"]

    monkeypatch.setattr(tmdev, "terminal", lambda: True)
    monkeypatch.setattr(tmdev, "run_device_tests", fake_tests)
    monkeypatch.setattr(tmdev.factory_unit, "live_pass", fake_pass)
    monkeypatch.setattr(tmdev, "ask", lambda prompt: state["asked"].append(prompt) or state["answer"])
    return state


def test_the_device_tests_run_against_the_factory_inventory_with_the_disruptive_ones(tester, monkeypatch):
    monkeypatch.setenv("TM_DEV_WIPE", "tm-4f2a")
    assert tmdev.main(["factory", "test", "tm-4f2a"]) == 0
    [(argv, env)] = tester["pytest"]
    assert env["TM_DEV_INVENTORY"] == str(factory.inventory_path()) and env["TM_DEV_HOSTS"] == "tm-4f2a"
    assert env["TM_DEV_DISRUPTIVE"] == "1" and "TM_DEV_WIPE" not in env
    assert argv[1:3] == ["-m", "pytest"] and argv[3].endswith("devpi/tests") and "no:cacheprovider" in argv


def test_the_counts_come_from_the_suites_row(tester):
    assert tmdev.main(["factory", "test", "tm-4f2a"]) == 0
    note = tmdev.recorded("tm-4f2a")[tmdev.TESTS]["note"]
    assert note.startswith("182 passed, 14 skipped (runs/") and "-suite-tm-4f2a" in note
    assert tmdev.recorded("tm-4f2a")[tmdev.LIVE_PASS] == {**tmdev.recorded("tm-4f2a")[tmdev.LIVE_PASS],
                                                          "status": "pass",
                                                          "note": "event after 42 s; detection off confirmed"}


def test_a_failed_suite_stops_before_the_live_pass(tester):
    tester["suite"] = ("170 passed, 3 failed", False, [])
    assert tmdev.main(["factory", "test", "tm-4f2a"]) == 1
    assert tmdev.recorded("tm-4f2a")[tmdev.TESTS]["status"] == "fail"
    assert tester["passes"] == [] and tester["asked"] == [] and tmdev.LIVE_PASS not in tmdev.recorded("tm-4f2a")


def test_a_suite_that_wrote_no_row_is_a_failure(tester, monkeypatch):
    monkeypatch.setattr(tmdev, "run_device_tests", lambda argv, env: 4)
    assert tmdev.main(["factory", "test", "tm-4f2a", "--checks-only"]) == 1
    assert tmdev.recorded("tm-4f2a")[tmdev.TESTS]["status"] == "fail"


def test_an_air_quality_unit_records_its_reading(tester):
    add_units("tm-4f2a", **{"tm-4f2a": {"tm_expect.environmental": [dict(factory.AIR_QUALITY)]}})
    factory_inventory = factory.load(factory.inventory_path())
    factory.set_login(factory_inventory, "tm-4f2a", "bench", BenchUnit.sessions["bench"])
    factory.save(factory.inventory_path(), factory_inventory)
    tester["suite"] = ("2 passed", True, [
        {"test": "test_environmental.py::test_monitors_enabled[x]", "outcome": "passed"},
        {"test": "test_environmental.py::test_readings_recent[x]", "outcome": "passed"},
        {"test": "test_status.py::test_other", "outcome": "failed"}])
    assert tmdev.main(["factory", "test", "tm-4f2a", "--checks-only"]) == 0
    assert tmdev.recorded("tm-4f2a")[tmdev.AIR_QUALITY]["status"] == "pass"
    tester["suite"] = ("1 passed, 1 failed", True, [
        {"test": "test_environmental.py::test_monitors_enabled[x]", "outcome": "passed"},
        {"test": "test_environmental.py::test_readings_recent[x]", "outcome": "failed"}])
    tmdev.main(["factory", "test", "tm-4f2a", "--checks-only"])
    assert tmdev.recorded("tm-4f2a")[tmdev.AIR_QUALITY]["status"] == "fail"


def test_a_unit_without_air_quality_records_no_reading(tester):
    assert tmdev.main(["factory", "test", "tm-4f2a", "--checks-only"]) == 0
    assert tmdev.AIR_QUALITY not in tmdev.recorded("tm-4f2a")


def test_the_live_pass_asks_first_and_no_is_no(tester, capsys):
    tester["answer"] = "n"
    assert tmdev.main(["factory", "test", "tm-4f2a", "--live-only"]) == 2
    assert tester["passes"] == [] and tmdev.LIVE_PASS not in tmdev.recorded("tm-4f2a")
    assert tester["asked"] == [
        "This turns object detection on for tm-4f2a's camera until the pass ends. Frigate records what the camera\n"
        "sees in that time, and the seal removes it. Continue? [y/N] "]


@pytest.mark.parametrize("answer", ["yes", "Y", " y "])
def test_yes_goes_on(tester, answer):
    tester["answer"] = answer
    assert tmdev.main(["factory", "test", "tm-4f2a", "--live-only"]) == 0 and tester["passes"]


def test_live_only_skips_the_suite_and_checks_only_skips_the_pass(tester):
    assert tmdev.main(["factory", "test", "tm-4f2a", "--live-only"]) == 0
    assert tester["pytest"] == [] and len(tester["passes"]) == 1
    assert tmdev.main(["factory", "test", "tm-4f2a", "--checks-only"]) == 0
    assert len(tester["pytest"]) == 1 and len(tester["passes"]) == 1 and len(tester["asked"]) == 1


def test_a_failed_pass_is_recorded_with_its_reason(tester):
    tester["pass"] = LivePass(False, None, True, "no event in 300 s")
    assert tmdev.main(["factory", "test", "tm-4f2a", "--live-only"]) == 1
    row = tmdev.recorded("tm-4f2a")[tmdev.LIVE_PASS]
    assert (row["status"], row["note"]) == ("fail", "no event in 300 s")


def test_detection_that_cant_be_confirmed_off_is_said_and_fails(tester, capsys):
    tester["pass"] = LivePass(True, 12.0, False, "")
    assert tmdev.main(["factory", "test", "tm-4f2a", "--live-only"]) == 3
    assert ("DETECTION MAY STILL BE ON for tm-4f2a. Open its Cameras page and turn Frigate detection off, then run"
            " this again.") in capsys.readouterr().out
    row = tmdev.recorded("tm-4f2a")[tmdev.LIVE_PASS]
    assert (row["status"], row["note"]) == ("fail", "detection not confirmed off")


def test_test_without_a_terminal_is_refused_unless_checks_only(tester, monkeypatch):
    monkeypatch.setattr(tmdev, "terminal", lambda: False)
    assert tmdev.main(["factory", "test", "tm-4f2a"]) == 2
    assert tmdev.main(["factory", "test", "tm-4f2a", "--live-only"]) == 2
    assert tester["pytest"] == [] and tester["passes"] == []
    assert tmdev.main(["factory", "test", "tm-4f2a", "--checks-only"]) == 0


def test_test_without_a_bench_account_is_refused(bench, monkeypatch):
    monkeypatch.setattr(tmdev, "terminal", lambda: True)
    assert tmdev.main(["factory", "test", "tm-4f2a"]) == 2


def test_checks_only_and_live_only_dont_go_together(tester):
    with pytest.raises(SystemExit):
        tmdev.main(["factory", "test", "tm-4f2a", "--checks-only", "--live-only"])


def test_a_hang_up_or_a_terminate_during_the_pass_is_an_interrupt():
    for number in (signal.SIGHUP, signal.SIGTERM):
        before = signal.getsignal(number)
        with pytest.raises(KeyboardInterrupt):
            with tmdev.signals_interrupt():
                os.kill(os.getpid(), number)
                time.sleep(1)  # the handler runs before this returns
        assert signal.getsignal(number) == before


# --- Task 9: factory seal --------------------------------------------------------------------------

import io

CARD = {"hostname": "tm-4f2a", "local_url": "http://tm-4f2a.local/",
        "hotspot": {"name": "TM-4F2A", "password": "HOTSPOT-MARKER", "url": "http://10.42.0.1/"}, "claimed": False,
        "setup_code": "CODE-MARKER", "system_user": "owner", "system_password": "SYSTEM-MARKER",
        "device_id": "tm-0123456789abcdef", "tm_version": "0.8.0", "token_set": True}
MARKERS = ("HOTSPOT-MARKER", "CODE-MARKER", "SYSTEM-MARKER")
COMMIT = "abc1234" + "0" * 33


class Stdin(io.StringIO):
    def close(self):
        self.closed_text = self.getvalue()
        self.was_closed = True


class SealProcess:
    """The SSH process running the seal: scripted progress, one card line (or none), and an exit status. ends_at
    says when it ends on its own: 'card' (before the answer, like a timeout), else after the answer."""

    def __init__(self, argv, card=None, status=0, progress=("seal: Checking the unit.\n",), ends_before_answer=False):
        self.argv = argv
        self.stdin = Stdin()
        self.stdin.was_closed = False
        self.stdout = io.StringIO(card if card is not None else "")
        self.stderr = io.StringIO("".join(progress))
        self.status, self.ends_before_answer = status, ends_before_answer
        self.no_card = card is None
        self.killed = False

    def poll(self):
        if self.no_card or self.ends_before_answer or self.stdin.was_closed or self.stdin.getvalue():
            return self.status
        return None

    def wait(self, timeout=None):
        return self.status

    def kill(self):
        self.killed = True

    terminate = kill


class SealUnit:
    manifest_value = {"tm_version": "0.8.0", "commit": COMMIT, "modified": False, "channel": "stable",
                      "device_id": "tm-0123456789abcdef"}
    token = True
    claimed = True  # False after a seal that stopped: the accounts went before the card
    answers = [False]  # answering() after "printed"; the last value repeats

    def __init__(self, name, hostvars, **kwargs):
        self.name, self.hostvars = name, hostvars
        self.address = hostvars.get("ansible_host", name)
        self.now_value = 0.0
        self.answers = list(SealUnit.answers)

    def clock(self):
        return self.now_value

    def sleep(self, seconds):
        self.now_value += seconds

    def ssh_argv(self):
        return ["ssh", "-i", "/keys/tm_dev", f"tmdev@{self.address}"]

    def manifest(self):
        return dict(SealUnit.manifest_value)

    def setup_status(self):
        return {"claimed": SealUnit.claimed, "eula": {"version": "3"}}

    def session(self, username, password):
        if not SealUnit.claimed:
            raise DevPiError("the login answered 409")
        return "tm_session=abc"

    def token_set(self, cookie):
        return SealUnit.token

    def answering(self):
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


@pytest.fixture
def sealer(monkeypatch, tmp_path):
    """A unit installed, claimed, tested, with a token; a terminal; answers typed in turn; a seal that hands over the
    card; pages written in a memory-backed folder (the check replaced) and opened by nothing."""
    monkeypatch.setattr(SealUnit, "manifest_value", dict(SealUnit.manifest_value))
    monkeypatch.setattr(SealUnit, "token", True)
    monkeypatch.setattr(SealUnit, "claimed", True)
    monkeypatch.setattr(SealUnit, "answers", [False])
    monkeypatch.setattr(tmdev.factory_unit, "Unit", SealUnit)
    add_units("tm-4f2a", "tm-9k3p")
    inventory = factory.load(factory.inventory_path())
    factory.set_login(inventory, "tm-4f2a", "bench", "PASSWORD-MARKER")
    factory.save(factory.inventory_path(), inventory)
    for item, note in ((tmdev.INSTALLED, "0.8.0 (abc1234), stable"), (tmdev.CLAIMED, ""), (tmdev.TOKEN_SET, ""),
                       (tmdev.TESTS, "182 passed"), (tmdev.LIVE_PASS, "event after 12 s")):
        tmdev.record("tm-4f2a", item, "pass", note)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    (tmp_path / "run").mkdir(mode=0o700)
    monkeypatch.delenv("TM_FACTORY_INSERT", raising=False)
    monkeypatch.setattr(tmdev.factory_insert, "filesystem_type", lambda path: "tmpfs")
    monkeypatch.setattr(tmdev.factory_insert, "opener", lambda: ["true"])
    state = {"answers": ["tm-4f2a", "yes"], "asked": [], "process": None, "opened": [], "forgot": [],
             "card": json.dumps(CARD) + "\n", "status": 0, "ends_before_answer": False,
             "progress": ("seal: Checking the unit.\n", "seal: Removing and resetting.\n")}

    def fake_ask(prompt):
        state["asked"].append(prompt)
        answer = state["answers"].pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def fake_start(argv):
        state["process"] = SealProcess(argv, card=state["card"], status=state["status"], progress=state["progress"],
                                       ends_before_answer=state["ends_before_answer"])
        return state["process"]

    def fake_open(path, popen=None):
        state["opened"].append(path)
        state["page"] = path.read_text()
        state["page_mode"] = path.stat().st_mode & 0o777

    monkeypatch.setattr(tmdev, "terminal", lambda: True)
    monkeypatch.setattr(tmdev, "ask", fake_ask)
    monkeypatch.setattr(tmdev, "start_seal", fake_start)
    monkeypatch.setattr(tmdev.factory_insert, "open_page", fake_open)
    monkeypatch.setattr(tmdev, "forget_host_key", lambda address: state["forgot"].append(address))
    state["pages"] = tmp_path / "run" / "tm-factory"
    return state


def pages_left(sealer):
    return list(sealer["pages"].iterdir()) if sealer["pages"].exists() else []


def everything_written(name="tm-4f2a"):
    """Every file of every unit run, and the factory inventory."""
    text = ""
    for run in (devlog.log_dir() / "runs").glob(f"*-unit-{name}*"):
        text += "".join(path.read_text() for path in run.iterdir() if path.is_file())
    return text


def test_a_tested_unit_with_a_token_is_sealed(sealer, capsys):
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 0
    process = sealer["process"]
    assert process.argv == ["ssh", "-i", "/keys/tm_dev", "tmdev@tm-4f2a.local",
                            "sudo tm-control seal --name tm-4f2a --bench-login tmdev"]
    assert process.stdin.closed_text == "printed\n"
    [row] = [row for row in devlog.read_index() if row["kind"] == "unit"]
    assert row["result"] == "pass (sealed)" and row["ok"]
    inventory = factory.load(factory.inventory_path())
    assert "tm-4f2a" not in factory.units(inventory) and "4f2a" in factory.issued(inventory)
    assert sealer["forgot"] == ["tm-4f2a.local"] and pages_left(sealer) == []
    assert ("tm-4f2a has stopped answering and is powering down. When its power light turns red, unplug it and put "
            "the card in its box.") in capsys.readouterr().out
    assert sealer["page_mode"] == 0o600 and all(marker in sealer["page"] for marker in MARKERS)


def test_the_progress_is_shown_and_saved(sealer, capsys):
    sealer["progress"] = ("seal: Checking the unit.\n", "seal: token: abc123\n")
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 0
    out = capsys.readouterr().out
    assert "seal: Checking the unit." in out and "abc123" not in out
    saved = [path for run in (devlog.log_dir() / "runs").glob("*-unit-tm-4f2a*") for path in run.glob("seal.log")]
    assert saved and "seal: Checking the unit." in saved[0].read_text() and "abc123" not in saved[0].read_text()


@pytest.mark.parametrize("missing, option", [("tests", "--untested"), ("live pass", "--untested"),
                                             ("token", "--no-token"), ("release", "--rehearsal")])
def test_each_refusal_is_lifted_only_by_its_own_option(sealer, capsys, missing, option):
    if missing == "tests":
        tmdev.record("tm-4f2a", tmdev.TESTS, "fail")
    elif missing == "live pass":
        tmdev.record("tm-4f2a", tmdev.LIVE_PASS, "skip", "installed again since")
    elif missing == "token":
        SealUnit.token = False
        sealer["card"] = json.dumps({**CARD, "token_set": False}) + "\n"
    else:
        SealUnit.manifest_value["tm_version"] = "0.8.1-dev"
    others = [o for o in ("--untested", "--no-token", "--rehearsal") if o != option]
    assert tmdev.main(["factory", "seal", "tm-4f2a", *others]) == 2
    assert sealer["process"] is None and sealer["asked"] == []
    capsys.readouterr()
    assert tmdev.main(["factory", "seal", "tm-4f2a", option]) == 0


def test_a_changed_tree_is_a_release_refusal(sealer, capsys):
    SealUnit.manifest_value["modified"] = True
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 2
    assert ("tm-4f2a runs a version that isn't a release. Add --rehearsal for a unit that won't ship."
            in capsys.readouterr().err)


@pytest.mark.parametrize("note", ["0.8.0 (abc1234), stable, rehearsal",
                                  "0.8.0 (abc1234), stable, rehearsal, settings rewritten"])
def test_a_rehearsal_install_is_a_release_refusal_though_its_manifest_looks_released(sealer, capsys, note):
    tmdev.record("tm-4f2a", tmdev.INSTALLED, "pass", note)
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 2
    assert ("tm-4f2a runs a version that isn't a release. Add --rehearsal for a unit that won't ship."
            in capsys.readouterr().err)
    assert sealer["process"] is None
    assert tmdev.main(["factory", "seal", "tm-4f2a", "--rehearsal"]) == 0


def test_the_refusals_come_together_in_their_words(sealer, capsys):
    tmdev.record("tm-4f2a", tmdev.TESTS, "fail")
    SealUnit.token = False
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 2
    err = capsys.readouterr().err
    assert ("tm-4f2a hasn't passed its device tests and live pass on what is installed. Run factory test, or add "
            "--untested.") in err
    assert "tm-4f2a has no access token. Run factory token, or add --no-token." in err


def test_a_unit_not_installed_or_claimed_by_this_flow_is_refused(sealer, capsys):
    tmdev.record("tm-4f2a", tmdev.CLAIMED, "fail")
    assert tmdev.main(["factory", "seal", "tm-4f2a", "--untested", "--no-token", "--rehearsal"]) == 2
    assert sealer["process"] is None


def test_a_unit_whose_commit_isnt_the_records_is_refused(sealer, capsys):
    SealUnit.manifest_value["commit"] = "def5678" + "0" * 33
    assert tmdev.main(["factory", "seal", "tm-4f2a", "--untested"]) == 2
    assert ("tm-4f2a was installed again since its record. Run factory install and factory test for it."
            in capsys.readouterr().err)
    assert sealer["process"] is None


def test_the_page_is_checked_before_the_seal_starts(sealer, monkeypatch, tmp_path, capsys):
    template = tmp_path / "insert.html"
    template.write_text(tmdev.factory_insert.DEFAULT_TEMPLATE.read_text().replace("$setup_code", "setup code"))
    monkeypatch.setenv("TM_FACTORY_INSERT", str(template))
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 2
    assert "doesn't show $setup_code" in capsys.readouterr().err and sealer["process"] is None
    monkeypatch.delenv("TM_FACTORY_INSERT")
    monkeypatch.setattr(tmdev.factory_insert, "filesystem_type", lambda path: "ext4")
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 2 and sealer["process"] is None


def test_a_wrong_name_typed_starts_nothing(sealer, capsys):
    sealer["answers"] = ["tm-9k3p"]
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 2
    assert sealer["process"] is None
    assert sealer["asked"] == ["Sealing removes everything on tm-4f2a and can't be undone. Type the unit's name to go "
                               "on: "]


def test_the_seals_command_quotes_what_the_inventory_gives(sealer):
    path = factory.inventory_path()
    inventory = factory.load(path)
    factory.units(inventory)["tm-4f2a"]["ansible_user"] = "tmdev; touch x"  # a hand edit
    factory.save(path, inventory)
    tmdev.main(["factory", "seal", "tm-4f2a"])
    assert sealer["process"].argv[-1] == "sudo tm-control seal --name tm-4f2a --bench-login 'tmdev; touch x'"


def test_seal_never_adds_used_unit(sealer):
    tmdev.main(["factory", "seal", "tm-4f2a"])
    assert "--used-unit" not in " ".join(sealer["process"].argv)


def test_no_is_answered_and_the_unit_stays_on_the_bench(sealer, capsys):
    sealer["answers"] = ["tm-4f2a", "no"]
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 1
    assert sealer["process"].stdin.closed_text == "no\n"
    row = tmdev.recorded("tm-4f2a")[tmdev.SEALED]
    assert (row["status"], row["note"]) == ("fail", "stopped at the answer")
    assert "tm-4f2a" in factory.units(factory.load(factory.inventory_path())) and pages_left(sealer) == []
    assert ("tm-4f2a is not sealed. Its bench login still works. Destroy the page if any of it printed: the next run "
            "makes a new card.") in capsys.readouterr().out


def test_an_answer_after_the_unit_stopped_waiting_finishes_nothing(sealer, capsys):
    sealer["ends_before_answer"], sealer["status"] = True, 3
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 1
    assert sealer["process"].stdin.getvalue() == ""
    row = tmdev.recorded("tm-4f2a")[tmdev.SEALED]
    assert (row["status"], row["note"]) == ("fail", "the unit stopped waiting")
    assert "The unit stopped waiting. tm-4f2a is not sealed." in capsys.readouterr().out
    assert pages_left(sealer) == [] and "tm-4f2a" in factory.units(factory.load(factory.inventory_path()))


@pytest.mark.parametrize("status, words", [
    (1, "The unit refused, and nothing on it changed."),
    (4, "The seal failed after it began removing. The bench login still works: read the lines above, and run factory"
        " seal again."),
    (255, "The connection dropped. The seal goes on by itself and stops at its answer: wait a few minutes, then run"
          " factory seal again."),
    (2, "The seal ended with status 2."),
])
def test_a_seal_that_ends_with_no_card_says_why(sealer, capsys, status, words):
    sealer["card"], sealer["status"] = None, status
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 1
    assert words in capsys.readouterr().out
    row = tmdev.recorded("tm-4f2a")[tmdev.SEALED]
    assert (row["status"], row["note"]) == ("fail", words)
    assert sealer["opened"] == []


def test_a_refusal_from_the_unit_says_nothing_changed(sealer, capsys):
    sealer["card"], sealer["status"] = None, 1
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 1
    assert "The unit refused, and nothing on it changed." in capsys.readouterr().out


@pytest.mark.parametrize("card", [dict(CARD, hostname="tm-9k3p"), dict(CARD, token_set=False), "not json"])
def test_a_card_for_another_unit_is_answered_no(sealer, capsys, card):
    sealer["card"] = (card if isinstance(card, str) else json.dumps(card)) + "\n"
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 1
    assert sealer["process"].stdin.closed_text == "no\n" and sealer["opened"] == []
    out = capsys.readouterr().out
    assert "The unit's card isn't what this command expects. Nothing was printed." in out
    assert not any(marker in out for marker in MARKERS)


def test_a_seal_run_again_after_one_that_stopped_isnt_refused(sealer, capsys):
    sealer["answers"] = ["tm-4f2a", "no"]
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 1
    SealUnit.claimed = False  # the stopped seal removed the accounts, the bench account among them
    sealer["answers"] = ["tm-4f2a", "yes"]
    capsys.readouterr()
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 0
    assert sealer["process"].stdin.closed_text == "printed\n"
    assert "couldn't be read" not in capsys.readouterr().err


def test_after_a_seal_that_stopped_the_card_still_needs_the_token(sealer, capsys):
    SealUnit.claimed = False
    sealer["card"] = json.dumps({**CARD, "token_set": False}) + "\n"
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 1
    assert sealer["process"].stdin.closed_text == "no\n" and sealer["opened"] == []
    assert "The unit's card isn't what this command expects. Nothing was printed." in capsys.readouterr().out


def test_an_unclaimed_unit_the_flow_never_claimed_is_still_refused(sealer, capsys):
    SealUnit.claimed = False
    tmdev.record("tm-4f2a", tmdev.CLAIMED, "fail")
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 2
    assert sealer["process"] is None


def test_one_lost_answer_isnt_a_unit_powered_down(sealer, capsys):
    SealUnit.answers = [False, True]  # one request lost, then the unit answers again and stays up
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 1
    assert tmdev.recorded("tm-4f2a")[tmdev.SEALED]["status"] == "fail"
    assert "tm-4f2a" in factory.units(factory.load(factory.inventory_path())) and sealer["forgot"] == []


def test_down_means_twenty_seconds_with_no_answer(sealer, monkeypatch):
    clocks = []
    real = SealUnit.answering

    def answering(self):
        clocks.append(self.now_value)
        return real(self)

    monkeypatch.setattr(SealUnit, "answering", answering)
    SealUnit.answers = [True, False, False, True, False]  # an answer in the middle starts the quiet over
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 0
    first_of_the_last_quiet = clocks[4]
    assert clocks[-1] - first_of_the_last_quiet >= tmdev.DOWN_QUIET


def test_a_last_step_that_fails_is_said_at_once(sealer, capsys):
    SealUnit.answers = [True]
    sealer["status"] = 4  # the seal took printed, then its last step failed while the session still held
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 1
    row = tmdev.recorded("tm-4f2a")[tmdev.SEALED]
    assert (row["status"], row["note"]) == ("fail", "the last step failed")
    out = capsys.readouterr().out
    assert ("tm-4f2a's last step failed and it stays up, not sealed: read the seal's lines above. Don't ship it, and "
            "destroy the card that printed.") in out
    assert "didn't power down" not in out
    assert "tm-4f2a" in factory.units(factory.load(factory.inventory_path()))


def test_a_seal_that_stopped_before_printed_reached_it_is_not_sealed(sealer, capsys):
    SealUnit.answers = [True]
    sealer["status"] = 3  # the 15 minutes ended as the answer was written
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 1
    row = tmdev.recorded("tm-4f2a")[tmdev.SEALED]
    assert (row["status"], row["note"]) == ("fail", "the unit stopped waiting")
    out = capsys.readouterr().out
    assert "The unit stopped waiting. tm-4f2a is not sealed. Its bench login still works." in out
    assert "didn't power down" not in out


def test_an_interrupt_while_the_unit_powers_down_is_recorded_with_words(sealer, capsys, monkeypatch):
    calls = []

    def answering(self):
        calls.append(1)
        if len(calls) > 1:
            raise KeyboardInterrupt
        return True

    monkeypatch.setattr(SealUnit, "answering", answering)
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 1
    row = tmdev.recorded("tm-4f2a")[tmdev.SEALED]
    assert (row["status"], row["note"]) == ("fail", "interrupted while powering down")
    assert ("Stopped waiting for tm-4f2a to power down. It was told to finish: if its power light turns red, it is "
            "sealed and the card that printed is its card. Its record stays open, and it stays in the factory "
            "inventory.") in capsys.readouterr().out
    assert "tm-4f2a" in factory.units(factory.load(factory.inventory_path())) and pages_left(sealer) == []


def test_a_unit_that_stays_up_is_not_sealed(sealer, capsys):
    SealUnit.answers = [True]
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 1
    row = tmdev.recorded("tm-4f2a")[tmdev.SEALED]
    assert (row["status"], row["note"]) == ("fail", "the unit is still up")
    assert "tm-4f2a" in factory.units(factory.load(factory.inventory_path()))
    assert "tm-4f2a didn't power down, so its last step failed." in capsys.readouterr().out


def test_the_page_is_deleted_on_every_way_out(sealer, monkeypatch):
    def run(answers=None, **changes):
        sealer.update(changes)
        sealer["answers"] = answers or ["tm-4f2a", "yes"]
        sealer["opened"].clear()
        tmdev.main(["factory", "seal", "tm-4f2a"])
        return pages_left(sealer)

    assert run() == []
    add_units("tm-4f2a")
    inventory = factory.load(factory.inventory_path())
    factory.set_login(inventory, "tm-4f2a", "bench", "PASSWORD-MARKER")
    factory.save(factory.inventory_path(), inventory)
    for item in (tmdev.INSTALLED, tmdev.CLAIMED, tmdev.TESTS, tmdev.LIVE_PASS):
        tmdev.record("tm-4f2a", item, "pass", "0.8.0 (abc1234), stable" if item == tmdev.INSTALLED else "")
    assert run(["tm-4f2a", "no"]) == []
    assert run(ends_before_answer=True, status=255) == []
    sealer["ends_before_answer"], sealer["status"] = False, 0
    assert run(["tm-4f2a", KeyboardInterrupt()]) == []
    assert sealer["process"].stdin.was_closed and sealer["process"].stdin.getvalue() == ""

    def failing_open(path, popen=None):
        raise DevPiError("the page couldn't be opened (exit 3)")
    monkeypatch.setattr(tmdev.factory_insert, "open_page", failing_open)
    assert run() == []
    assert sealer["process"].stdin.closed_text == "no\n"


def test_no_value_of_the_card_reaches_the_terminal_or_the_record(sealer, capsys, monkeypatch):
    def run(answers, **changes):
        sealer.update(changes)
        sealer["answers"] = list(answers)
        tmdev.main(["factory", "seal", "tm-4f2a"])

    run(["tm-4f2a", "no"])
    run(["tm-4f2a", KeyboardInterrupt()])
    run(["tm-4f2a", "yes"], ends_before_answer=True, status=3)
    run(["tm-4f2a", "yes"], ends_before_answer=False, status=0)
    out, err = capsys.readouterr()
    for marker in MARKERS + ("PASSWORD-MARKER",):
        assert marker not in out + err + everything_written()


def test_a_rehearsal_page_says_it_is_one(sealer):
    SealUnit.manifest_value["tm_version"] = "0.8.1-dev"
    assert tmdev.main(["factory", "seal", "tm-4f2a", "--rehearsal"]) == 0
    assert "Rehearsal unit: not for shipping" in sealer["page"]


def test_a_page_for_a_unit_that_ships_doesnt_say_rehearsal(sealer):
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 0
    assert "Rehearsal" not in sealer["page"]


def test_seal_without_a_terminal_is_refused(sealer, monkeypatch):
    monkeypatch.setattr(tmdev, "terminal", lambda: False)
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 2 and sealer["process"] is None


def test_a_page_left_by_an_earlier_run_is_removed_first(sealer):
    sealer["pages"].mkdir(mode=0o700)
    (sealer["pages"] / "insert-tm-4f2a.html").write_text("old")
    sealer["answers"] = ["tm-9k3p"]
    tmdev.main(["factory", "seal", "tm-4f2a"])
    assert pages_left(sealer) == []


def test_the_seals_own_question_is_left_out_and_its_last_words_come_before_ours(sealer, monkeypatch, capsys):
    sealer["progress"] = ("seal: Making a new system password.\n",
                          "seal: The card is the line on standard output. Any other answer than printed, or none in "
                          "15 minutes, stops the seal before its last step.\n",
                          "seal: After printed, the seal sets the system password on the card and powers down.\n",
                          "\nseal: Is the card on paper? Type printed and press Enter: \n")
    seen_before_question = []

    def ask(prompt):
        if prompt.startswith("The card for"):
            seen_before_question.append(capsys.readouterr().out)
        return sealer["answers"].pop(0)

    monkeypatch.setattr(tmdev, "ask", ask)
    assert tmdev.main(["factory", "seal", "tm-4f2a"]) == 0
    out = seen_before_question[0] + capsys.readouterr().out
    assert "seal: After printed" in seen_before_question[0]
    assert "standard output" not in out and "Type printed" not in out
