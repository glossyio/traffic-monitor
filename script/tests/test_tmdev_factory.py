"""tmdev.py factory card and script/devpi/factory.py: the codes that name units prepared for other people, the factory
inventory that keeps every code ever issued, and the edit of a freshly written card's user-data.

Every test points TM_FACTORY_INVENTORY at its own temporary folder. The card is a made-up user-data in the shape
Raspberry Pi Imager writes; nothing here reads a real card.
"""

import importlib.machinery
import importlib.util
import sys
from pathlib import Path

import pytest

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
DevPiError = factory.DevPiError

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
