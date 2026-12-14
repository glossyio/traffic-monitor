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
        if BenchUnit.claim_fails:
            raise DevPiError("the claim answered 403")
        BenchUnit.claimed = True
        BenchUnit.sessions[username] = password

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
