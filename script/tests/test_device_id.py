"""The device's id in its data: the rule, held to two made-up serials, as the installer works it out.

The installer is the only place that works the id out (tasks/set_vars.yml); Node-RED and the control app read it.
"""

import hashlib
import json
import sys

from tmsetup_render import REPO, evaluate, load_role_yaml

sys.path.insert(0, str(REPO / "tm-control" / "backend"))
from tm_control.modules.system.router import FAKE_SERIAL  # noqa: E402

FIXTURE_MANIFEST = REPO / "tm-control" / "backend" / "tests" / "fixtures" / "manifest.json"

LABEL = "traffic-monitor device id v1:"
# Made-up serials only. The first is fake mode's serial.
PAIRS = [
    ("0000000012345678", "tm-63a7708f7d308c94"),
    ("1000000089abcdef", "tm-1abebab24d3db63d"),
]
SERIAL_FACT = "TMSetup - Main - Set RPi serial number fact"
ID_FACT = "TMSetup - Main - Set the device id fact"


def reference(serial):
    return "tm-" + hashlib.sha256((LABEL + serial).encode()).hexdigest()[:16]


def id_task():
    (task,) = [task for task in load_role_yaml("tasks/set_vars.yml") if task["name"] == ID_FACT]
    return task


def installers(serial):
    return evaluate(id_task()["ansible.builtin.set_fact"]["tmsetup_device_id"], tmsetup_raspberry_pi_serial=serial)


def test_the_installer_works_out_the_fixed_ids():
    for serial, expected in PAIRS:
        assert installers(serial) == expected == reference(serial)


def test_the_serial_is_trimmed_and_lower_cased():
    assert installers("1000000089ABCDEF") == "tm-1abebab24d3db63d"
    assert installers(" 1000000089abcdef\n") == "tm-1abebab24d3db63d"


def test_no_serial_gives_no_id():
    assert installers("") == ""
    assert installers("  ") == ""


def test_the_id_is_set_right_after_the_serial_on_every_run():
    tasks = load_role_yaml("tasks/set_vars.yml")
    names = [task["name"] for task in tasks]
    assert names.index(ID_FACT) == names.index(SERIAL_FACT) + 1
    task = id_task()
    assert "when" not in task and "tags" not in task


def test_fake_modes_pair_follows_the_rule():
    assert json.loads(FIXTURE_MANIFEST.read_text())["device_id"] == reference(FAKE_SERIAL)


def test_the_docs_example_follows_the_rule():
    """Data and privacy shows how to work the id out by hand: its label, serial, id, and the 16 characters its command
    prints agree with the rule."""
    text = (REPO / "docs" / "data-and-payloads" / "data-overview.md").read_text(encoding="utf-8")
    assert f"`{LABEL}`" in text
    assert f"printf '%s' '{LABEL}1000000089abcdef' | sha256sum | cut -c1-16" in text
    assert ("1000000089abcdef", "tm-1abebab24d3db63d") in PAIRS
    assert "prints `1abebab24d3db63d`, so the ID is `tm-1abebab24d3db63d`" in text
