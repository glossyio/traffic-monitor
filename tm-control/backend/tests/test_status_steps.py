"""The setup steps' table, the page table, and the rule that every check is in one of the two."""

import json
from pathlib import Path

import pytest

from tm_control.modules.status.steps import NO_PAGE, PAGES, STEPS, known, page_for

FIXTURES = Path(__file__).resolve().parent / "fixtures"
ORIGIN = {"Origin": "http://tm-test.local"}
ADMIN = ("admin", "correct horse 1")


def test_the_steps_in_order():
    assert [(s.check, s.title, s.optional) for s in STEPS] == [
        ("time.plausible", "Clock", False),
        ("config.deployment", "Location", False),
        ("config.mounting", "Mounting", False),
        ("config.detection", "Detection", False),
        ("config.zones", "Zones", False),
        ("apps.first_count", "First count", False),
        ("network.wifi", "Wi-Fi", True),
        ("config.sharing", "Sharing", True),
    ]


@pytest.mark.parametrize(
    "check_id, href",
    [
        ("time.plausible", "/time"),
        ("config.mounting", "/location/mounting"),
        ("hardware.radar.ttyACM0", "/device#radar-settings"),
        ("hardware.detector.edgetpu_usb", "/detection"),
        ("device.storage.codedir", "/device"),
        ("apps.first_count", "/dashboard/"),
        ("services.frigate.service", None),
        ("hardware.hevc.present", None),
        ("network.wifi_country", None),
        ("not.a.check", None),
    ],
)
def test_page_for(check_id, href):
    page = page_for(check_id)
    assert (page.href if page else None) == href


def test_the_dashboard_is_another_apps_page_and_the_rest_are_not():
    assert page_for("apps.first_count").external is True
    assert page_for("apps.first_count").text == "Dashboard"
    assert page_for("config.zones").external is False
    assert page_for("config.zones").text == "Cameras"


def test_an_exact_id_wins_over_a_prefix_and_the_longest_prefix_wins():
    assert page_for("hardware.radar.ttyACM0").text == "Device"
    assert page_for("hardware.radar.ttyACM0").href == "/device#radar-settings"
    assert page_for("hardware.detector.coral").text == "Detection"
    assert page_for("device.power").href == "/device"
    assert page_for("network.wifi").href == "/network"  # not the prefix of network.wifi_country


def test_every_step_has_a_page():
    assert all(page_for(s.check) is not None for s in STEPS)


def test_no_key_is_in_both_tables():
    assert not set(PAGES) & NO_PAGE


def test_the_step_ids_are_unique():
    assert len({s.check for s in STEPS}) == len(STEPS)


def unknown_ids(report):
    return [c["id"] for g in report["groups"] for c in g["checks"] if not known(c["id"])]


def test_every_check_of_a_real_report_is_in_a_table(device_client, login):
    login(device_client, *ADMIN)
    r = device_client.post("/api/v1/status/rescan", json={}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert unknown_ids(r.json()) == []


def test_every_check_of_the_fake_report_is_in_a_table():
    report = json.loads((FIXTURES / "status_fake.json").read_text())
    assert unknown_ids(report) == []
