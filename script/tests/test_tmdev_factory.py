"""tmdev.py factory card and script/devpi/factory.py: the codes that name units prepared for other people, the factory
inventory that keeps every code ever issued, and the edit of a freshly written card's user-data.

Every test points TM_FACTORY_INVENTORY at its own temporary folder. The card is a made-up user-data in the shape
Raspberry Pi Imager writes; nothing here reads a real card.
"""

import fcntl
import functools
import importlib.machinery
import importlib.util
import sys
import threading
import time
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


tmdev = load(DEVPI / "tmdev.py", "tmdev_for_factory")
factory = tmdev.factory  # the module tmdev.py itself uses, so a test's monkeypatch reaches the command
helper = load(REPO / "tm-control" / "jobs" / "tm-hotspot-setup", "tm_hotspot_setup_for_factory")
devpi_checks = load(DEVPI / "tests" / "devpi_checks.py", "devpi_checks_for_factory")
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


def test_a_temporary_file_a_killed_run_left_is_removed(tmp_path):
    path = tmp_path / "user-data"
    path.write_text(CARD)
    (tmp_path / ".user-data.k1ll3d.tmp").write_text(CARD)
    factory.write_user_data(path, "#cloud-config\nhostname: tm-4f2a\n")
    assert sorted(entry.name for entry in tmp_path.iterdir()) == ["user-data"]


def card(folder, *options, text=CARD):
    """Run factory card on a boot folder made under folder (user-data holding text) with a public key beside it."""
    boot = folder / "boot"
    boot.mkdir(parents=True)
    if isinstance(text, bytes):
        (boot / "user-data").write_bytes(text)
    else:
        (boot / "user-data").write_text(text)
    (boot / "cmdline.txt").write_text("")
    (boot / "config.txt").write_text("")
    pub = folder / "tm_dev.pub"
    pub.write_text(KEY + "\n")
    return tmdev.main(["factory", "card", str(boot), "--key", str(pub), *options]), boot


def test_factory_card_names_the_card_and_records_the_unit(tmp_path, capsys):
    status, boot = card(tmp_path, "--ai", "hailo8l")
    said = capsys.readouterr()
    name = yaml.safe_load((boot / "user-data").read_text())["hostname"]
    code = factory.UNIT_NAME.fullmatch(name).group(1)
    inventory = factory.load(tmp_path / "factory-units.yml")
    unit = factory.units(inventory)[name]
    assert status == 0 and any(c.isdigit() for c in code)
    assert unit["ansible_host"] == name + ".local" and unit["ansible_user"] == "tmdev"
    assert unit["ansible_ssh_private_key_file"] == str(tmp_path / "tm_dev")
    assert unit["tm_factory"]["system_user"] == "owner" and unit["tm_factory"]["wifi_country"] == "US"
    assert unit["tm_expect"]["ai_coprocessor"] == "hailo8l" and unit["tm_expect"]["environmental"] == []
    assert inventory["all"]["vars"]["tm_factory_codes"] == [code]
    assert said.out == (f"{name}: the card is ready. Its hotspot will be TM-{code.upper()}.\n"
                        "Unmount the card before you take it out.\n"
                        f"Added to {tmp_path / 'factory-units.yml'} (system account: owner, Wi-Fi country: US).\n")
    assert "notarealhash" not in said.out + said.err


def test_air_quality_the_country_and_the_address_are_recorded(tmp_path):
    status, boot = card(tmp_path, "--ai", "none", "--air-quality", "--country", "gb", "--address", "192.0.2.7")
    [unit] = factory.units(factory.load(tmp_path / "factory-units.yml")).values()
    assert status == 0 and unit["tm_factory"]["wifi_country"] == "GB" and unit["ansible_host"] == "192.0.2.7"
    assert unit["tm_expect"]["environmental"] == [{"name": "sensorname01", "model": "enviroplus-pms5003"}]


def test_a_second_run_on_the_same_card_keeps_its_name(tmp_path, capsys):
    _, boot = card(tmp_path, "--ai", "hailo8l")
    first = (boot / "user-data").read_text()
    capsys.readouterr()
    assert tmdev.main(["factory", "card", str(boot), "--key", str(tmp_path / "tm_dev.pub"), "--ai", "hailo8l"]) == 0
    inventory = factory.load(tmp_path / "factory-units.yml")
    assert (boot / "user-data").read_text() == first
    assert len(factory.units(inventory)) == 1 and len(inventory["all"]["vars"]["tm_factory_codes"]) == 1
    said = capsys.readouterr().out.splitlines()
    assert "this card already had its name" in said[0] and said[2].startswith("Still in ")


def test_a_fresh_card_typed_with_a_listed_units_name_gets_a_new_code(tmp_path, capsys):
    _, boot = card(tmp_path / "a", "--ai", "hailo8l")
    name = yaml.safe_load((boot / "user-data").read_text())["hostname"]
    typed = CARD.replace('hostname: "placeholder"', f'hostname: "{name}"')   # Imager remembered the name
    status, again = card(tmp_path / "b", "--ai", "hailo8l", text=typed)
    inventory = factory.load(tmp_path / "factory-units.yml")
    assert status == 0 and yaml.safe_load((again / "user-data").read_text())["hostname"] != name
    assert len(factory.units(inventory)) == 2 and "the card is ready" in capsys.readouterr().out.splitlines()[-3]


def test_a_second_card_gets_another_code(tmp_path):
    card(tmp_path / "a", "--ai", "hailo8l")            # the helper makes the folder
    card(tmp_path / "b", "--ai", "hailo8l")            # the fixture points both at one inventory
    inventory = factory.load(tmp_path / "factory-units.yml")
    assert len(factory.units(inventory)) == 2 and len(set(inventory["all"]["vars"]["tm_factory_codes"])) == 2


@pytest.mark.parametrize("options, text", [(("--ai", "hailo8l"), "#cloud-config\nhostname: placeholder\n"),
                                           (("--ai", "hailo8l", "--country", "usa"), CARD),
                                           (("--ai", "hailo8l", "--login", "Not A Login"), CARD)],
                         ids=["no-account", "country", "login"])
def test_a_refused_card_changes_nothing(tmp_path, options, text):
    status, boot = card(tmp_path, *options, text=text)
    assert status == 2 and (boot / "user-data").read_text() == text
    assert not (tmp_path / "factory-units.yml").exists()


def test_a_card_that_cannot_be_written_leaves_no_unit_and_keeps_its_code(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(factory, "write_user_data", lambda *a: (_ for _ in ()).throw(OSError(30, "Read-only file system")))
    status, boot = card(tmp_path, "--ai", "hailo8l")
    inventory = factory.load(tmp_path / "factory-units.yml")
    assert status == 2 and (boot / "user-data").read_text() == CARD
    assert factory.units(inventory) == {} and len(factory.issued(inventory)) == 1
    assert "No unit was added" in capsys.readouterr().err


def test_a_second_run_that_cannot_write_keeps_the_unit_listed(tmp_path, monkeypatch):
    _, boot = card(tmp_path, "--ai", "hailo8l")
    before = factory.load(tmp_path / "factory-units.yml")
    monkeypatch.setattr(factory, "write_user_data", lambda *a: (_ for _ in ()).throw(OSError(30, "Read-only file system")))
    assert tmdev.main(["factory", "card", str(boot), "--key", str(tmp_path / "tm_dev.pub"), "--ai", "hailo8l"]) == 2
    assert factory.load(tmp_path / "factory-units.yml") == before


def test_a_damaged_inventory_stops_before_the_card(tmp_path):
    (tmp_path / "factory-units.yml").write_text("[]")
    status, boot = card(tmp_path, "--ai", "hailo8l")
    assert status == 2 and (boot / "user-data").read_text() == CARD
    assert (tmp_path / "factory-units.yml").read_text() == "[]"


def test_two_runs_at_once_take_turns(tmp_path):
    lock = open(str(tmp_path / "factory-units.yml") + ".lock", "a")
    fcntl.flock(lock, fcntl.LOCK_EX)
    done = []
    worker = threading.Thread(target=lambda: done.append(card(tmp_path, "--ai", "hailo8l")[0]))
    worker.start()
    time.sleep(0.5)
    assert done == []                                  # waiting for the lock
    fcntl.flock(lock, fcntl.LOCK_UN)
    worker.join(timeout=10)
    assert done == [0]


@pytest.mark.parametrize("text", [b"#cloud-config\nhostname: \xff\xfe\n", CARD + "when: 2026-99-99\n"], ids=["not-utf8", "bad-date"])
def test_a_card_that_cant_be_read_as_cloud_config_is_an_error_not_a_traceback(tmp_path, capsys, text):
    status, boot = card(tmp_path, "--ai", "hailo8l", text=text)
    assert status == 2 and "ERROR: This card's user-data isn't a cloud-config file" in capsys.readouterr().err
    assert (boot / "user-data").read_bytes() == (text if isinstance(text, bytes) else text.encode())
    assert not (tmp_path / "factory-units.yml").exists()


def test_an_inventory_that_cant_be_read_is_an_error(tmp_path, capsys):
    (tmp_path / "factory-units.yml").mkdir()             # read_text: IsADirectoryError
    status, boot = card(tmp_path, "--ai", "hailo8l")
    assert status == 2 and "couldn't be read" in capsys.readouterr().err
    assert (boot / "user-data").read_text() == CARD


def test_an_inventory_lock_that_cant_be_made_is_an_error(tmp_path, monkeypatch, capsys):
    (tmp_path / "a-file").write_text("")
    monkeypatch.setenv("TM_FACTORY_INVENTORY", str(tmp_path / "a-file" / "factory-units.yml"))
    status, boot = card(tmp_path, "--ai", "hailo8l")
    assert status == 2 and "lock" in capsys.readouterr().err
    assert (boot / "user-data").read_text() == CARD


def test_an_inventory_that_cant_be_saved_leaves_the_card(tmp_path, monkeypatch, capsys):
    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(factory.tempfile, "mkstemp", full)
    status, boot = card(tmp_path, "--ai", "hailo8l")
    assert status == 2 and "No space left on device" in capsys.readouterr().err
    assert (boot / "user-data").read_text() == CARD and not (tmp_path / "factory-units.yml").exists()


def test_a_relative_key_is_recorded_as_an_absolute_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    status, _ = card(tmp_path, "--ai", "hailo8l", "--key", "./tm_dev.pub")
    [unit] = factory.units(factory.load(tmp_path / "factory-units.yml")).values()
    assert status == 0 and unit["ansible_ssh_private_key_file"] == str(tmp_path / "tm_dev")


def test_the_login_is_kept_on_the_units_entry_and_removed(tmp_path):
    path = tmp_path / "factory-units.yml"
    inventory = factory.load(path)
    factory.add_unit(inventory, "tm-4f2a", factory.unit_entry(
        address="tm-4f2a.local", login="tmdev", key_file="/k", system_user="owner", country="US", ai="hailo8l",
        air_quality=False, carded="2026-12-10T18:04:05Z"))
    factory.set_login(inventory, "tm-4f2a", factory.BENCH_USER, "p")
    factory.save(path, inventory)
    loaded = factory.load(path)
    assert factory.units(loaded)["tm-4f2a"]["tm_control_login"] == {"username": "bench", "password": "p"}
    factory.clear_login(loaded, "tm-4f2a")
    factory.save(path, loaded)
    assert "tm_control_login" not in factory.units(factory.load(path))["tm-4f2a"]


def test_an_unknown_unit_is_a_refusal_that_lists_the_units(tmp_path):
    inventory = factory.load(tmp_path / "none.yml")
    with pytest.raises(DevPiError, match="the factory inventory has: none"):
        factory.unit(inventory, "tm-4f2a")
    factory.add_unit(inventory, "tm-9k3p", dict(ENTRY))
    factory.add_unit(inventory, "tm-4f2a", dict(ENTRY))
    assert factory.unit(inventory, "tm-4f2a")["ansible_host"] == "tm-4f2a.local"
    with pytest.raises(DevPiError, match="tm-zzz2.*has: tm-9k3p, tm-4f2a"):
        factory.unit(inventory, "tm-zzz2")
