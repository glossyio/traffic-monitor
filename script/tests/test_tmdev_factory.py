"""tmdev.py factory card and script/devpi/factory.py: the codes that name units prepared for other people, the factory
inventory that keeps every code ever issued, and the edit of a freshly written card's user-data.

Every test points TM_FACTORY_INVENTORY at its own temporary folder. The card is a made-up user-data in the shape
Raspberry Pi Imager writes; nothing here reads a real card.
"""

import functools
import importlib.machinery
import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

DEVPI = Path(__file__).resolve().parents[1] / "devpi"
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DEVPI))  # for factory's and tmdev's own `import devlog`


def load(path, name):
    """A script or module by its path, with no bytecode left beside it."""
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    was, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = was
    return module


factory = load(DEVPI / "factory.py", "factory_under_test")
helper = load(REPO / "tm-control" / "jobs" / "tm-hotspot-setup", "tm_hotspot_setup_for_factory")
devpi_checks = load(DEVPI / "tests" / "devpi_checks.py", "devpi_checks_for_factory")
tmdev = load(DEVPI / "tmdev.py", "tmdev_for_factory")
DevPiError = factory.DevPiError

CARD = (Path(__file__).resolve().parent / "fixtures" / "imager_user_data.yml").read_text()
KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMadeUpForTheTestsMadeUpForTheTestsMadeUp bench@example"
SET = {"hostname", "manage_etc_hosts", "user", "users", "ssh_pwauth", "runcmd"}
edit = functools.partial(factory.edit_user_data, hostname="tm-4f2a", login="tmdev", public_key=KEY)

ENTRY = factory.unit_entry(address="tm-4f2a.local", login="tmdev", key_file="/k", system_user="owner",
                           country="US", ai="hailo8l", air_quality=False, carded="2026-12-10T18:04:05Z")


@pytest.fixture(autouse=True)
def inventory(tmp_path, monkeypatch):
    """This test's own factory inventory."""
    path = tmp_path / "factory-units.yml"
    monkeypatch.setenv("TM_FACTORY_INVENTORY", str(path))
    return path


def test_the_alphabet_is_the_hotspot_helpers():
    assert factory.ALPHABET == helper.ALPHABET.lower()
    code = factory.new_code(set())
    assert helper.new_name("TM-", "tm-" + code) == "TM-" + code.upper()


def test_the_accelerator_words_and_the_expectation_keys_are_the_device_tests():
    assert factory.AI == devpi_checks.AI_COPROCESSORS
    entry = factory.unit_entry(address="tm-4f2a.local", login="tmdev", key_file="/k", system_user="owner",
                               country="US", ai="hailo8l", air_quality=False, carded="2026-12-10T18:04:05Z")
    assert set(entry["tm_expect"]) == set(devpi_checks.EXPECT_KEYS)


def test_a_code_is_four_of_the_alphabet_with_a_digit():
    codes = {factory.new_code(set()) for _ in range(200)}
    assert len(codes) > 190
    assert all(factory.CODE.fullmatch(code) and any(c.isdigit() for c in code) for code in codes)


def test_a_code_is_never_issued_twice():
    picks = iter("aaaa" "4f2a" "4f2a" "9zzz")        # all letters, issued, issued again, free
    assert factory.new_code({"4f2a"}, choice=lambda alphabet: next(picks)) == "9zzz"


def test_no_code_left_is_a_refusal_not_a_loop():
    with pytest.raises(DevPiError, match="no unused code"):
        factory.new_code(set(), choice=lambda alphabet: "a")


def test_a_listed_units_code_is_issued_even_when_the_list_lost_it(tmp_path):
    inventory = factory.load(tmp_path / "none.yml")        # no file: the empty inventory
    factory.add_unit(inventory, "tm-4f2a", ENTRY)
    inventory["all"]["vars"]["tm_factory_codes"] = []      # a hand edit
    assert factory.issued(inventory) == {"4f2a"}


def test_a_removed_unit_keeps_its_code_issued(tmp_path):
    inventory = factory.load(tmp_path / "none.yml")
    factory.add_unit(inventory, "tm-4f2a", ENTRY)
    factory.remove_unit(inventory, "tm-4f2a")
    assert factory.units(inventory) == {} and factory.issued(inventory) == {"4f2a"}


def test_what_is_saved_loads_the_same(tmp_path):
    path = tmp_path / "state" / "factory-units.yml"
    inventory = factory.load(path)
    for name in ("tm-2345", "tm-2e45", "tm-4f2a"):         # codes YAML could read as numbers
        factory.add_unit(inventory, name, ENTRY)
    factory.save(path, inventory)
    assert factory.load(path) == inventory
    assert factory.load(path)["all"]["vars"]["tm_factory_codes"] == ["2345", "2e45", "4f2a"]
    assert path.stat().st_mode & 0o777 == 0o600 and path.parent.stat().st_mode & 0o777 == 0o700
    assert [entry.name for entry in path.parent.iterdir() if entry.name != path.name + ".lock"] == [path.name]


@pytest.mark.parametrize("text", [": not yaml [", "[]", "all: 7", "all:\n  children:\n    tm_factory:\n      hosts: [a]\n",
                                  "all:\n  vars:\n    tm_factory_codes: [7]\n", "all:\n  vars:\n    tm_factory_codes: [toolong]\n",
                                  "all:\n  vars:\n    when: 2026-99-99\n"])
def test_a_damaged_inventory_is_refused(tmp_path, text):
    path = tmp_path / "factory-units.yml"
    path.write_text(text)
    with pytest.raises(DevPiError) as refusal:
        factory.load(path)
    assert "Nothing was changed" in str(refusal.value) and text not in str(refusal.value)


def test_the_inventory_may_not_live_in_a_repo(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.setenv("TM_FACTORY_INVENTORY", str(tmp_path / "factory-units.yml"))
    with pytest.raises(DevPiError, match="inside the git work tree"):
        factory.inventory_path()


def test_the_card_gets_the_name_the_bench_login_and_key_only_ssh():
    text, system = edit(CARD)
    data = yaml.safe_load(text)
    assert text.startswith("#cloud-config\n") and system == "owner"
    assert data["hostname"] == "tm-4f2a" and data["manage_etc_hosts"] is True
    assert data["users"] == [yaml.safe_load(CARD)["user"], factory.bench_login("tmdev", KEY)]
    assert "user" not in data and "groups" not in data
    assert data["ssh_pwauth"] is False and data["runcmd"].count(factory.SSH_ON) == 1


def test_everything_else_on_the_card_loads_the_same():
    card = (CARD.replace('layout: "us"', 'layout: "no"')           # YAML reads a bare no as false,
            .replace('"America/Los_Angeles"', '"1234"')            # digits as a number,
            .replace("preserve_sources_list: true", 'preserve_sources_list: true\n  at: "12:30:00"'))  # and a time
    before, after = yaml.safe_load(card), yaml.safe_load(edit(card)[0])
    assert {k: v for k, v in after.items() if k not in SET} == {k: v for k, v in before.items() if k not in SET}
    assert after["keyboard"]["layout"] == "no" and after["users"][0]["sudo"] is None
    assert after["timezone"] == "1234" and after["apt"]["at"] == "12:30:00"
    assert after["users"][0] == before["user"]                      # Imager's account, whole, password hash included
    assert after["runcmd"] == before["runcmd"]                      # the SSH line was there; the rest stays


def test_the_bench_login_is_the_entry_pi_login_prints():
    printed = yaml.safe_load("users:\n" + tmdev.cloud_init_user("tmdev", KEY))
    assert printed["users"] == [factory.bench_login("tmdev", KEY)]


def test_a_card_from_an_older_imager_keeps_its_account_in_the_list():
    old = ("#cloud-config\nhostname: placeholder\nusers:\n- name: owner\n  groups: users,adm,sudo\n"
           "  lock_passwd: false\n  passwd: $6$madeup$notarealhash\nenable_ssh: true\n")
    text, system = edit(old)
    data = yaml.safe_load(text)
    assert system == "owner" and data["users"] == [yaml.safe_load(old)["users"][0], factory.bench_login("tmdev", KEY)]
    assert data["enable_ssh"] is True and data["runcmd"] == [factory.SSH_ON] and "user" not in data


def test_a_bench_login_already_in_users_is_replaced_and_imagers_account_comes_first():
    card = CARD + "users:\n- name: tmdev\n  lock_passwd: true\n"     # a bench login from an earlier hand edit
    data = yaml.safe_load(edit(card)[0])
    assert data["users"] == [yaml.safe_load(CARD)["user"], factory.bench_login("tmdev", KEY)]


def test_imagers_account_moves_whole_with_whatever_it_holds():
    card = CARD.replace("  sudo: null\n", "  sudo: null\n  uid: 1500\n")
    assert yaml.safe_load(edit(card)[0])["users"][0]["uid"] == 1500


def test_editing_twice_changes_nothing_more():
    once = edit(CARD)[0]
    assert edit(once)[0] == once


def test_a_card_name_is_read_only_when_it_is_a_code():
    assert factory.card_name(edit(CARD)[0], "tmdev") == "tm-4f2a"
    assert factory.card_name(CARD, "tmdev") is None and factory.card_name("not: [yaml", "tmdev") is None
    typed = CARD.replace('hostname: "placeholder"', 'hostname: "TM-4F2A"')    # the name typed in Imager, no bench login
    assert factory.card_name(typed, "tmdev") is None
    assert factory.card_name(edit(CARD)[0], "other") is None                 # another bench login's card


@pytest.mark.parametrize("card", [
    CARD.replace("#cloud-config\n", "", 1),                        # no first line
    "#cloud-config\n- a\n- b\n",                                    # not a mapping
    "#cloud-config\nuser: [unclosed\n",                             # not YAML
    "#cloud-config\nhostname: placeholder\n",                       # no account
    "#cloud-config\nusers:\n- name: owner\n- name: other\n",        # two accounts
    CARD.replace('name: "owner"', 'name: "tmdev"'),                 # the bench login's name
    CARD + "users: owner\n",                                        # users: that isn't a list
    CARD + "users:\n- name: other\n",                              # a second account beside Imager's
    CARD.replace("runcmd:\n  - [ systemctl, enable, --now, ssh ]", "runcmd: reboot\nx:"),
], ids=["no-header", "not-a-mapping", "not-yaml", "no-account", "two-accounts", "bench-name", "users-text", "second-account", "runcmd-text"])
def test_an_unrecognised_card_is_refused(card):
    with pytest.raises(DevPiError) as refusal:
        edit(card)
    assert "notarealhash" not in str(refusal.value) and "owner" not in str(refusal.value)


def test_a_cloud_config_line_with_crlf_or_trailing_spaces_is_taken():
    assert edit(CARD.replace("\n", "\r\n"))[0] == edit(CARD)[0]
    assert edit(CARD.replace("#cloud-config\n", "#cloud-config  \n", 1))[0] == edit(CARD)[0]


def test_a_value_yaml_cant_build_is_refused_not_a_traceback():
    with pytest.raises(DevPiError, match="isn't a cloud-config file"):
        edit(CARD + "when: 2026-99-99\n")


def test_a_boot_partition_needs_its_three_files(tmp_path):
    for missing in ("user-data", "cmdline.txt", "config.txt"):
        boot = tmp_path / missing
        boot.mkdir()
        for name in {"user-data", "cmdline.txt", "config.txt"} - {missing}:
            (boot / name).write_text("")
        with pytest.raises(DevPiError, match="isn't a card's boot partition"):
            factory.check_boot(boot)
    with pytest.raises(DevPiError, match="isn't a card's boot partition"):
        factory.check_boot(tmp_path / "nowhere")


def test_the_card_is_written_whole_or_not_at_all(tmp_path, monkeypatch):
    path = tmp_path / "user-data"
    path.write_text(CARD)
    monkeypatch.setattr(factory.os, "replace", lambda *names: (_ for _ in ()).throw(OSError(5, "Input/output error")))
    with pytest.raises(OSError):
        factory.write_user_data(path, "#cloud-config\nhostname: tm-4f2a\n")
    assert path.read_text() == CARD and [entry.name for entry in tmp_path.iterdir()] == ["user-data"]
