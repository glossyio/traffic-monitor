"""The apps checks (Frigate, Node-RED with its config.yml and schema, go2rtc, the broker login) and their adapters."""

import http.server
import json
import socket
import struct
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from tm_control.adapters import frigate, go2rtc, httpjson, mqtt, nodered
from tm_control.adapters.command import CommandResult
from tm_control.adapters.systemd import AutomaticRestart
from tm_control.core.checks import Fix, run_group
from tm_control.modules import MODULES
from tm_control.modules.apps import checks as apps_checks
from tm_control.modules.apps import probes, setup
from tm_control.modules.apps.checks import DIAGNOSTICS, newest_migration
from tm_control.modules.apps.recovery import SPENT, WAITING, WATCHING, Summary
from tm_control.modules.services import units

from frigate_log import (
    CRASH_LOOP_TAIL,
    DETECTOR_MESSAGE,
    REFUSED_KEY_LINE,
    SAFE_MODE_LINES,
    shutdown_lines,
    shutdown_tail,
    validation_block,
)

# The URLs the `apps` fixture answers (conftest.FakeApps)
VERSION = "http://127.0.0.1:5000/api/version"
CONFIG = "http://127.0.0.1:5000/api/config"
STATS = "http://127.0.0.1:5000/api/stats"
NODE_RED_STATUS = "http://127.0.0.1:1880/tm-internal/status"
GO2RTC_STREAMS = "http://127.0.0.1:1984/api/streams"


def apps_group(apps):
    """The apps group with no unit states, which reads as Frigate neither starting nor stopping (the fixture's Context
    has no settings to ask systemd with)."""
    context = apps.context()
    context.probes[units.SHOW_UNITS] = {}
    group = run_group(apps_checks.GROUP, context)
    assert group.title == "Apps"
    return {check.id: check for check in group.checks}


def apps_group_with(apps, preset: dict):
    """The apps group, with some probes' results set beforehand (the fixture's Context has no settings, so a check
    that reaches systemd or the journal would fail). No unit states unless the preset gives them."""
    context = apps.context()
    context.probes[units.SHOW_UNITS] = {}
    context.probes.update(preset)
    group = run_group(apps_checks.GROUP, context)
    return {check.id: check for check in group.checks}


def frigate_unit(state="active", age=None, restarts="0", sub="running"):
    """frigate.service as show_units answers it; age is the seconds it has been active, None for no start time."""
    monotonic = "" if age is None else str(int((time.clock_gettime(time.CLOCK_MONOTONIC) - age) * 1_000_000))
    return {"frigate.service": {"LoadState": "loaded", "ActiveState": state, "SubState": sub, "NRestarts": restarts,
                                "ActiveEnterTimestamp": "", "ActiveEnterTimestampMonotonic": monotonic,
                                "InvocationID": ""}}


def phase_of(apps, states, restarts=None):
    context = apps.context()
    context.probes[units.SHOW_UNITS] = states
    context.probes[f"{units.AUTOMATIC_RESTARTS}.frigate.service"] = restarts
    return probes.frigate_phase(context)


@pytest.mark.parametrize("unit, expected", [
    ({"state": "activating", "sub": "start"}, "starting"),
    ({"age": 30}, "starting"),
    ({"age": 130}, None),
    ({}, None),                                              # active, and systemd gave no start time
    ({"state": "deactivating", "sub": "stop"}, "stopping"),
    ({"state": "failed", "sub": "failed"}, None),
    ({"state": "inactive", "sub": "dead"}, None),
])
def test_the_phase_follows_the_units_state_and_age(apps, unit, expected):
    # the unit is made here: the list above is built when the tests are collected, minutes before a long run gets here
    assert phase_of(apps, frigate_unit(**unit)) == expected


def test_no_unit_state_is_neither(apps):
    assert phase_of(apps, {}) is None


def test_frigates_own_restart_on_a_save_is_a_start(apps):
    saved = [AutomaticRestart("143", 100.1)]
    assert phase_of(apps, frigate_unit(age=30, restarts="1"), saved) == "starting"
    assert phase_of(apps, frigate_unit("activating", restarts="1", sub="auto-restart"), saved) == "starting"


def test_a_start_after_a_failure_is_not_starting(apps):
    crashes = [AutomaticRestart("1", at) for at in (100.1, 110.1, 120.1)]
    assert phase_of(apps, frigate_unit(age=5, restarts="3"), crashes) is None
    assert phase_of(apps, frigate_unit("activating", restarts="3", sub="auto-restart"), crashes) is None
    # a journal that can't tell why it restarted
    assert phase_of(apps, frigate_unit(age=5, restarts="2"), None) is None


def test_a_loop_of_its_own_restarts_is_not_starting(apps):
    loop = [AutomaticRestart("143", at) for at in (100.1, 140.1, 180.1, 220.1)]
    assert phase_of(apps, frigate_unit(age=5, restarts="4"), loop) is None


def test_a_unit_that_is_stopping_reads_as_stopping_whatever_came_before(apps):
    # the rule's order: deactivating comes before the restarts are read. So a Frigate that keeps crashing reads as
    # stopping for the moment each run ends, and a hand restart of a Frigate that failed once days ago doesn't quote
    # that old error while it stops
    crashes = [AutomaticRestart("1", at) for at in (100.1, 110.1, 120.1)]
    assert phase_of(apps, frigate_unit("deactivating", restarts="3", sub="stop"), crashes) == "stopping"
    assert phase_of(apps, frigate_unit("deactivating", restarts="2", sub="stop"), None) == "stopping"


def test_apps_module_comes_after_services_with_the_apps_and_config_groups():
    ids = [m.id for m in MODULES]
    assert ids[ids.index("services") + 1] == "apps"
    assert ids.index("apps") < ids.index("system")
    (module,) = [m for m in MODULES if m.id == "apps"]
    assert [g.id for g in module.check_groups] == ["apps", "config"]
    assert module.router.routes == []


def test_all_apps_checks_are_ok_on_a_healthy_device(apps):
    context = apps.context()
    context.probes[units.SHOW_UNITS] = {}  # no unit states: Frigate neither starting nor stopping, as in apps_group
    context.probes[setup.COUNTED] = {"picam_h265": True}  # the fixture's Context has no state to find the place with
    checks = {check.id: check for check in run_group(apps_checks.GROUP, context).checks}
    assert list(checks) == [
        "apps.frigate.reachable",
        "apps.frigate.cameras",
        "apps.nodered.reachable",
        "apps.nodered.config",
        "apps.nodered.schema",
        "apps.go2rtc.streams",
        "apps.broker.login",
        "apps.sharing_server",
        "apps.setup_history",
        "apps.reference_pictures",
        "apps.first_count",
    ]
    assert {c.id: c.status for c in checks.values() if c.status != "ok"} == {}
    assert [c.title for c in checks.values()] == [
        "Frigate", "Cameras", "Node-RED", "Node-RED configuration", "Database schema", "Camera streams", "MQTT broker",
        "Sharing server", "Setup history", "Reference pictures", "First count",
    ]
    # Each Frigate and go2rtc read happens once per report, however many checks use it.
    assert all(apps.asked(url) == 1 for url in (VERSION, CONFIG, STATS, NODE_RED_STATUS, GO2RTC_STREAMS))


# Frigate


def test_frigate_reachable_and_version_mismatch(apps):
    check = apps_group(apps)["apps.frigate.reachable"]
    assert check.status == "ok"
    assert "Frigate 0.18.1-cf67f08" in check.detail

    apps.answers[VERSION] = (200, b"0.17.2-0a1b2c3\n")
    check = apps_group(apps)["apps.frigate.reachable"]
    assert check.status == "warn"
    assert "0.17.2-0a1b2c3" in check.detail and "0.18.1" in check.detail


def test_frigate_down_has_a_restart_fix(apps):
    """Without an exception line in Frigate's journal, nothing is quoted (review focus 4)."""
    apps.answers[VERSION] = (None, None)
    checks = apps_group_with(apps, {probes.FRIGATE_JOURNAL: []})
    check = checks["apps.frigate.reachable"]
    assert check.status == "error"
    assert check.detail == (
        "Frigate isn't answering. Restart it; if it keeps stopping, download the diagnostics on the Device page."
    )
    assert check.fix == Fix(kind="restart", text="Restart Frigate", unit="frigate.service")
    assert checks["apps.frigate.cameras"].status == "unknown"
    # A Frigate that doesn't answer its version isn't asked for its config or stats: one timeout, not three.
    assert apps.asked(VERSION) == 1 and apps.asked(CONFIG) == 0 and apps.asked(STATS) == 0


def test_frigate_not_answering_quotes_the_logs_last_error(apps):
    apps.answers[VERSION] = (None, None)
    states = {"frigate.service": {"ActiveState": "active", "SubState": "running", "NRestarts": "3",
                                  "ActiveEnterTimestamp": "", "InvocationID": ""}}
    crashes = [AutomaticRestart("1", at) for at in (100.1, 110.1, 120.1)]  # nonzero exits are no loop of its own
    preset = {units.SHOW_UNITS: states, f"{units.AUTOMATIC_RESTARTS}.frigate.service": crashes,
              probes.FRIGATE_JOURNAL: CRASH_LOOP_TAIL}
    check = apps_group_with(apps, preset)["apps.frigate.reachable"]
    assert check.status == "error"
    assert check.detail == (f"Frigate isn't answering, and the last error in its log is: {REFUSED_KEY_LINE}. Restart "
                            "it from its Services row; if it keeps stopping, download the diagnostics on the Device "
                            "page.")
    assert check.fix == DIAGNOSTICS  # the Services row keeps the restart; a restart alone repeats the crash


def test_frigate_stopping_for_its_own_restart_quotes_nothing(apps):
    """A Save & Restart: Frigate's own shutdown tracebacks aren't the cause of a failure (decision 11)."""
    apps.answers[VERSION] = (None, None)
    for journal in (shutdown_lines(), shutdown_tail()):
        check = apps_group_with(apps, {probes.FRIGATE_JOURNAL: journal})["apps.frigate.reachable"]
        assert check.status == "error"
        assert check.detail == (
            "Frigate isn't answering. Restart it; if it keeps stopping, download the diagnostics on the Device page."
        )
        assert check.fix == Fix(kind="restart", text="Restart Frigate", unit="frigate.service")


def test_frigate_in_a_restart_loop_says_it_keeps_stopping_itself(apps):
    """Decision 12: Frigate's own restarts less than 2 minutes apart are a loop; named from the second restart on."""
    apps.answers[VERSION] = (None, None)
    loop = [AutomaticRestart("143", at) for at in (100.1, 140.1, 180.1, 220.1)]
    states = {"frigate.service": {"ActiveState": "activating", "SubState": "auto-restart", "NRestarts": "4",
                                  "ActiveEnterTimestamp": "", "InvocationID": ""}}
    preset = {units.SHOW_UNITS: states, f"{units.AUTOMATIC_RESTARTS}.frigate.service": loop,
              probes.FRIGATE_JOURNAL: shutdown_tail()}
    check = apps_group_with(apps, preset)["apps.frigate.reachable"]
    assert check.status == "error" and check.fix == DIAGNOSTICS
    assert check.detail == ("Frigate isn't answering: it keeps stopping itself (4 restarts so far, the last two less "
                            "than 2 minutes apart), and systemd starts it again. Check the Hardware group; if it's ok, "
                            "download the diagnostics on the Device page.")
    # After one restart of its own, nothing says loop yet, even when an older automatic restart (from before a hand
    # restart reset the count) is in the journal within the spacing: it is a start, as after a save
    states["frigate.service"]["NRestarts"] = "1"
    for restarts in (loop[:1], loop):
        preset[f"{units.AUTOMATIC_RESTARTS}.frigate.service"] = restarts
        check = apps_group_with(apps, preset)["apps.frigate.reachable"]
        assert (check.status, check.fix) == ("warn", None)
        assert check.detail == "Frigate is starting, and isn't answering yet."


def test_frigate_starting_says_so_without_a_restart(apps):
    apps.answers[VERSION] = (None, None)
    for unit in (frigate_unit("activating", sub="start"), frigate_unit(age=30)):
        preset = {units.SHOW_UNITS: unit, probes.FRIGATE_JOURNAL: CRASH_LOOP_TAIL}
        check = apps_group_with(apps, preset)["apps.frigate.reachable"]
        # while the unit starts, the journal read is the run before's tail: its error isn't quoted
        assert (check.status, check.fix) == ("warn", None)
        assert check.detail == "Frigate is starting, and isn't answering yet."


def test_frigate_stopping_says_so_without_a_restart(apps):
    apps.answers[VERSION] = (None, None)
    preset = {units.SHOW_UNITS: frigate_unit("deactivating", sub="stop"), probes.FRIGATE_JOURNAL: shutdown_tail()}
    check = apps_group_with(apps, preset)["apps.frigate.reachable"]
    assert (check.status, check.fix) == ("warn", None)
    assert check.detail == "Frigate is stopping."


def test_frigate_not_answering_after_the_start_time_is_the_error(apps):
    apps.answers[VERSION] = (None, None)
    preset = {units.SHOW_UNITS: frigate_unit(age=130), probes.FRIGATE_JOURNAL: []}
    check = apps_group_with(apps, preset)["apps.frigate.reachable"]
    assert check.status == "error"
    assert check.detail == (
        "Frigate isn't answering. Restart it; if it keeps stopping, download the diagnostics on the Device page."
    )
    assert check.fix == Fix(kind="restart", text="Restart Frigate", unit="frigate.service")


def test_a_young_frigate_that_keeps_crashing_still_quotes_the_error(apps):
    apps.answers[VERSION] = (None, None)
    crashes = [AutomaticRestart("1", at) for at in (100.1, 110.1, 120.1)]
    preset = {units.SHOW_UNITS: frigate_unit(age=5, restarts="3"),
              f"{units.AUTOMATIC_RESTARTS}.frigate.service": crashes, probes.FRIGATE_JOURNAL: CRASH_LOOP_TAIL}
    check = apps_group_with(apps, preset)["apps.frigate.reachable"]
    assert check.status == "error"
    assert check.detail == (f"Frigate isn't answering, and the last error in its log is: {REFUSED_KEY_LINE}. Restart "
                            "it from its Services row; if it keeps stopping, download the diagnostics on the Device "
                            "page.")
    assert check.fix == DIAGNOSTICS


def test_frigate_answering_an_error_page_is_not_a_version(apps):
    apps.answers[VERSION] = (502, b"<html><body>Bad Gateway</body></html>")
    assert apps_group_with(apps, {probes.FRIGATE_JOURNAL: []})["apps.frigate.reachable"].status == "error"


def test_camera_without_frames_is_an_error(apps):
    apps.edit_json(STATS, lambda stats: stats["cameras"]["picam_h265"].update(camera_fps=0.0))
    check = apps_group(apps)["apps.frigate.cameras"]
    assert check.status == "error"
    assert "picam_h265" in check.detail
    assert check.fix == Fix(kind="restart", text="Restart Frigate", unit="frigate.service")


def test_a_camera_without_frames_while_frigate_starts_or_stops_is_a_warning(apps):
    apps.edit_json(STATS, lambda stats: stats["cameras"]["picam_h265"].update(camera_fps=0.0))
    expected = [(frigate_unit(age=30), "Frigate is starting, and has no frames from picam_h265 yet."),
                (frigate_unit("deactivating", sub="stop"), "Frigate is stopping, and has no frames from picam_h265.")]
    for unit, detail in expected:
        check = apps_group_with(apps, {units.SHOW_UNITS: unit, probes.FRIGATE_JOURNAL: []})["apps.frigate.cameras"]
        assert (check.status, check.fix) == ("warn", None)
        assert check.detail == detail


def test_a_camera_without_frames_after_the_start_time_is_the_error(apps):
    apps.edit_json(STATS, lambda stats: stats["cameras"]["picam_h265"].update(camera_fps=0.0))
    for unit in (frigate_unit(age=130), {}):
        check = apps_group_with(apps, {units.SHOW_UNITS: unit, probes.FRIGATE_JOURNAL: []})["apps.frigate.cameras"]
        assert check.status == "error"
        assert check.fix == Fix(kind="restart", text="Restart Frigate", unit="frigate.service")
        assert check.detail.startswith("Frigate gets no frames from picam_h265.")


def test_a_camera_missing_from_the_stats_has_no_frames(apps):
    apps.edit_json(STATS, lambda stats: stats["cameras"].clear())
    check = apps_group(apps)["apps.frigate.cameras"]
    assert check.status == "error" and "picam_h265" in check.detail


def test_a_camera_disabled_in_frigate_isnt_expected_to_have_frames(apps):
    apps.edit_json(CONFIG, lambda config: config["cameras"]["picam_h265"].update(enabled=False))
    apps.edit_json(STATS, lambda stats: stats["cameras"]["picam_h265"].update(camera_fps=0.0))
    check = apps_group(apps)["apps.frigate.cameras"]
    assert check.status == "warn"
    assert check.detail.startswith("Frigate has no enabled camera")


STUCK_SENTENCE = ("Frigate reports frames from picam_h265 but isn't reading its stream, so its numbers are old and "
                  "nothing is counted.")


def test_a_camera_frigate_reports_frames_for_but_isnt_reading_is_an_error(apps):
    """Frigate's stats keep the last frame rate when its capture stops and its watchdog with it (issue 288)."""
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams["picam_h265_detect"].update(consumers=None))
    check = apps_group(apps)["apps.frigate.cameras"]
    assert check.status == "error"
    assert check.detail == (f"{STUCK_SENTENCE} Restart Frigate; if that doesn't help, download the diagnostics on "
                            "the Device page.")
    assert check.fix == Fix(kind="restart", text="Restart Frigate", unit="frigate.service")


def test_two_stuck_cameras_are_named_together(apps):
    def second_camera(config):
        config["cameras"]["second"] = json.loads(json.dumps(config["cameras"]["picam_h265"]))
        config["cameras"]["second"]["ffmpeg"]["inputs"][0]["path"] = (
            "rtsp://*:*@host.containers.internal:8554/second_detect")

    apps.edit_json(CONFIG, second_camera)
    apps.edit_json(STATS, lambda stats: stats["cameras"].update(second=dict(stats["cameras"]["picam_h265"])))
    apps.edit_json(GO2RTC_STREAMS, lambda streams: (streams["picam_h265_detect"].update(consumers=None),
                                                    streams.update(second_detect={"consumers": []})))
    check = apps_group(apps)["apps.frigate.cameras"]
    assert check.status == "error"
    assert check.detail.startswith(
        "Frigate reports frames from picam_h265 and second but isn't reading their streams, so their numbers are old "
        "and nothing is counted. Restart Frigate;")


def test_a_stuck_camera_is_reported_before_one_without_frames(apps):
    def second_camera(config):
        config["cameras"]["second"] = json.loads(json.dumps(config["cameras"]["picam_h265"]))
        config["cameras"]["second"]["ffmpeg"]["inputs"][0]["path"] = (
            "rtsp://*:*@host.containers.internal:8554/second_detect")

    apps.edit_json(CONFIG, second_camera)
    apps.edit_json(STATS, lambda stats: stats["cameras"].update(second={"camera_fps": 0.0}))
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams["picam_h265_detect"].update(consumers=None))
    check = apps_group(apps)["apps.frigate.cameras"]
    assert check.status == "error" and check.detail.startswith(STUCK_SENTENCE)


def test_a_camera_turned_off_with_an_old_frame_rate_is_not_stuck(apps):
    apps.edit_json(CONFIG, lambda config: config["cameras"]["picam_h265"].update(enabled=False))
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams["picam_h265_detect"].update(consumers=None))
    check = apps_group(apps)["apps.frigate.cameras"]
    assert check.status == "warn" and check.detail.startswith("Frigate has no enabled camera")


def test_cameras_still_trusts_the_frame_rate_when_go2rtc_does_not_answer(apps):
    apps.answers[GO2RTC_STREAMS] = (None, None)
    assert apps_group(apps)["apps.frigate.cameras"].status == "ok"


def test_a_camera_read_directly_keeps_todays_text(apps):
    apps.edit_json(CONFIG, lambda config: config["cameras"]["picam_h265"]["ffmpeg"]["inputs"][0].update(
        path="rtsp://*:*@192.0.2.10:554/stream"))
    check = apps_group(apps)["apps.frigate.cameras"]
    assert (check.status, check.detail) == ("ok", "Frigate gets frames from picam_h265.")


def test_the_camera_streams_row_is_unchanged_while_a_camera_is_stuck(apps):
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams["picam_h265_detect"].update(consumers=None))
    check = apps_group(apps)["apps.go2rtc.streams"]
    assert check.status == "error" and check.fix.unit == "frigate.service"
    assert check.detail.startswith("Frigate isn't reading stream picam_h265_detect for camera picam_h265")


def test_a_stuck_camera_keeps_its_row_while_frigate_starts(apps):
    """A stuck camera isn't a start's symptom: its row comes first and keeps the restart. The Camera streams row waits
    for the start time like any stream nobody reads, so for up to two minutes the two rows read differently."""
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams["picam_h265_detect"].update(consumers=None))
    checks = apps_group_with(apps, {units.SHOW_UNITS: frigate_unit(age=30), probes.FRIGATE_JOURNAL: []})
    check = checks["apps.frigate.cameras"]
    assert check.status == "error" and check.detail.startswith(STUCK_SENTENCE)
    assert check.fix == Fix(kind="restart", text="Restart Frigate", unit="frigate.service")
    check = checks["apps.go2rtc.streams"]
    assert (check.status, check.fix) == ("warn", None)
    assert check.detail == "Frigate is starting, and isn't reading stream picam_h265_detect yet."


def test_the_cameras_check_asks_go2rtc_once_per_report(apps):
    apps_group(apps)
    assert apps.asked(GO2RTC_STREAMS) == 1


def cameras_check(apps, feed, stuck=False):
    if stuck:
        apps.edit_json(GO2RTC_STREAMS, lambda streams: streams["picam_h265_detect"].update(consumers=None))
    group = run_group(apps_checks.GROUP, apps.context(feed=feed))
    return {check.id: check for check in group.checks}["apps.frigate.cameras"]


def test_a_stuck_camera_says_the_device_will_restart_frigate(apps):
    check = cameras_check(apps, Summary(WATCHING, None), stuck=True)
    assert check.detail == f"{STUCK_SENTENCE} If this lasts 2 minutes, the device restarts Frigate by itself."
    assert check.fix == Fix(kind="restart", text="Restart Frigate", unit="frigate.service")


def test_a_stuck_camera_after_a_restart_says_it_did_not_help(apps):
    check = cameras_check(apps, Summary(WAITING, 600.0), stuck=True)
    assert check.detail == (f"{STUCK_SENTENCE} The device restarted Frigate 10 minutes ago and that didn't help, so "
                            "it won't restart it again by itself. Download the diagnostics on the Device page.")
    assert check.status == "error" and check.fix == DIAGNOSTICS


@pytest.mark.parametrize("ago", [0.0, 20.0, 59.9])
def test_a_stuck_camera_just_after_a_restart_says_it_should_clear(apps, ago):
    """restart_unit doesn't wait, so a report can still see the old Frigate: no "didn't help" and no second button."""
    check = cameras_check(apps, Summary(WAITING, ago), stuck=True)
    assert check.detail == (f"{STUCK_SENTENCE} The device just restarted Frigate, so this should clear within a "
                            "minute.")
    assert check.status == "error" and check.fix is None


def test_a_stuck_camera_a_minute_after_a_restart_says_it_did_not_help(apps):
    check = cameras_check(apps, Summary(WAITING, 60.0), stuck=True)
    assert check.detail == (f"{STUCK_SENTENCE} The device restarted Frigate 1 minute ago and that didn't help, so "
                            "it won't restart it again by itself. Download the diagnostics on the Device page.")
    assert check.status == "error" and check.fix == DIAGNOSTICS


def test_a_stuck_camera_after_three_restarts_says_the_device_stopped_trying(apps):
    check = cameras_check(apps, Summary(SPENT, 3600.0), stuck=True)
    assert check.detail == (f"{STUCK_SENTENCE} The device has restarted Frigate 3 times in the last 24 hours, so it "
                            "won't again by itself. Download the diagnostics on the Device page.")
    assert check.status == "error" and check.fix == DIAGNOSTICS


def test_the_cameras_row_says_the_device_restarted_frigate(apps):
    check = cameras_check(apps, Summary(WATCHING, 10800.0))
    assert check.status == "ok" and check.detail == (
        "Frigate gets frames from picam_h265. The device restarted Frigate 3 hours ago, because it had stopped "
        "reading a camera's stream.")
    assert check.fix is None


def test_the_cameras_row_without_a_restart_keeps_todays_text(apps):
    check = cameras_check(apps, Summary(WATCHING, None))
    assert (check.status, check.detail, check.fix) == ("ok", "Frigate gets frames from picam_h265.", None)


SAFE_MODE_FIX = (
    "Fix it in Frigate's configuration editor (Settings, Configuration editor), then choose Save & Restart."
)


def test_frigate_in_safe_mode_is_an_error_that_quotes_the_messages(apps):
    """Frigate in safe mode answers its version and has no cameras, so nothing else looks wrong (review focus 3)."""
    apps.edit_json(CONFIG, lambda config: config.update(safe_mode=True))
    check = apps_group_with(apps, {probes.FRIGATE_JOURNAL: SAFE_MODE_LINES})["apps.frigate.reachable"]
    assert check.status == "error"
    assert check.detail == (
        "Frigate 0.18.1-cf67f08 started in safe mode, with no cameras, because its config has an error, so nothing "
        f"is counted. Its log says: {DETECTOR_MESSAGE}. {SAFE_MODE_FIX}"
    )
    assert check.fix is None


def test_frigate_in_safe_mode_quotes_at_most_three_messages(apps):
    apps.edit_json(CONFIG, lambda config: config.update(safe_mode=True))
    lines = validation_block("first", "second", "third", "fourth")
    check = apps_group_with(apps, {probes.FRIGATE_JOURNAL: lines})["apps.frigate.reachable"]
    assert "Its log says: first; second; third. " in check.detail
    assert "fourth" not in check.detail


def test_frigate_in_safe_mode_without_journal_lines_still_errors(apps):
    apps.edit_json(CONFIG, lambda config: config.update(safe_mode=True))
    check = apps_group_with(apps, {probes.FRIGATE_JOURNAL: []})["apps.frigate.reachable"]
    assert check.status == "error"
    assert check.detail == (
        "Frigate 0.18.1-cf67f08 started in safe mode, with no cameras, because its config has an error, so nothing "
        f"is counted. {SAFE_MODE_FIX}"
    )
    assert check.fix is None


def test_frigate_not_in_safe_mode_is_ok_as_before(apps):
    context = apps.context()
    check = {c.id: c for c in run_group(apps_checks.GROUP, context).checks}["apps.frigate.reachable"]
    assert check.status == "ok" and check.detail == "Frigate 0.18.1-cf67f08 is running."
    assert probes.FRIGATE_JOURNAL not in context.probes  # the journal is read only for safe mode


def test_safe_mode_leaves_the_camera_and_stream_checks_unknown(apps):
    apps.edit_json(CONFIG, lambda config: config.update(safe_mode=True, cameras={}))
    checks = apps_group_with(apps, {probes.FRIGATE_JOURNAL: SAFE_MODE_LINES})
    assert checks["apps.frigate.reachable"].status == "error"
    assert (checks["apps.frigate.cameras"].status, checks["apps.frigate.cameras"].detail) == (
        "unknown", "Frigate is in safe mode, with no cameras, so its cameras can't be checked; see the Frigate check.",
    )
    assert (checks["apps.go2rtc.streams"].status, checks["apps.go2rtc.streams"].detail) == (
        "unknown",
        "Frigate is in safe mode, with no cameras, so the streams its cameras read can't be listed; see the Frigate "
        "check.",
    )
    # go2rtc not answering still wins: its streams are gone whatever Frigate's state
    apps.answers[GO2RTC_STREAMS] = (None, None)
    check = apps_group_with(apps, {probes.FRIGATE_JOURNAL: SAFE_MODE_LINES})["apps.go2rtc.streams"]
    assert check.status == "error" and check.fix.unit == "go2rtc_server.service"


# Node-RED


def test_nodered_up_and_its_token(apps):
    check = apps_group(apps)["apps.nodered.reachable"]
    assert check.status == "ok"
    assert check.detail.startswith("Node-RED up")
    [headers] = [headers for url, headers in apps.requests if url == NODE_RED_STATUS]
    assert headers == {"X-TM-Internal-Token": "fake-node_red_internal_token-not-secret"}


def test_nodered_status_token_mismatch_names_the_fix(apps):
    apps.answers[NODE_RED_STATUS] = (401, b'{"error":"unauthorized"}')
    checks = apps_group(apps)
    check = checks["apps.nodered.reachable"]
    assert check.status == "error"
    assert "internal token doesn't match" in check.detail
    assert "tmsetup.sh -t node-red-tm" in check.detail
    assert check.fix is None  # a restart wouldn't help
    # The 401's body is JSON too; it isn't Node-RED's status.
    assert checks["apps.nodered.config"].status == "unknown"
    assert checks["apps.nodered.schema"].status == "unknown"
    assert "schema version is unknown" in checks["apps.nodered.schema"].detail


def test_nodered_down_has_a_restart_fix(apps):
    apps.answers[NODE_RED_STATUS] = (None, None)
    checks = apps_group(apps)
    check = checks["apps.nodered.reachable"]
    assert check.status == "error"
    assert check.fix == Fix(kind="restart", text="Restart Node-RED", unit="node-red-tm.service")
    assert checks["apps.nodered.config"].status == "unknown"


def test_nodered_without_the_status_endpoint_is_an_error(apps):
    apps.answers[NODE_RED_STATUS] = (404, b"Cannot GET /tm-internal/status")
    check = apps_group(apps)["apps.nodered.reachable"]
    assert check.status == "error"
    assert "tmsetup.sh -t node-red-tm" in check.detail


@pytest.mark.parametrize(
    "seconds, expected",
    [(11, "less than a minute"), (60, "1 minute"), (150, "2 minutes"), (3 * 3600 + 5, "3 hours"),
     (86400 * 2, "2 days")],
)
def test_nodered_uptime_reads_as_a_duration(apps, seconds, expected):
    apps.edit_json(NODE_RED_STATUS, lambda status: status.update(uptime_seconds=seconds))
    assert apps_group(apps)["apps.nodered.reachable"].detail.startswith(f"Node-RED up {expected}")


def test_nodered_config_errors_are_a_warning(apps):
    errors = [
        "bad indentation of a mapping entry (7:4)",
        "sensors.cameras.picam_h265.deployment.heading_deg isn't a whole number from 0 to 359",
        "third message",
        "fourth message",
        "fifth message",
    ]
    apps.edit_json(NODE_RED_STATUS, lambda status: status["config"].update(errors=errors))
    check = apps_group(apps)["apps.nodered.config"]
    assert check.status == "warn"
    assert all(message in check.detail for message in errors[:3])
    assert "fourth message" not in check.detail and "and 2 more" in check.detail


def test_nodered_config_without_errors_is_ok(apps):
    assert apps_group(apps)["apps.nodered.config"].status == "ok"


def test_yaml_error_is_reported_without_the_file_content(apps):
    apps.config_yml.write_text(
        "thingsboard:\n"
        "    enabled: false\n"
        "    access_token: canary-not-a-secret\n"
        "   protocol: http\n"
    )
    check = apps_group(apps)["apps.nodered.config"]
    assert check.status == "error"
    assert check.detail.startswith("config.yml has a YAML error: line 4, column 4.")
    assert "canary" not in check.detail and "protocol" not in check.detail and "thingsboard" not in check.detail


def test_a_missing_config_yml_is_an_error(apps):
    apps.config_yml.unlink()
    check = apps_group(apps)["apps.nodered.config"]
    assert check.status == "error"
    assert "missing" in check.detail


# Database schema


def test_schema_behind_is_an_error_with_the_journal_hint(apps):
    (apps.migrations / "0002_events_index.sql").write_text("-- synthetic\n")
    apps.edit_json(NODE_RED_STATUS, lambda status: status.update(schema_version=0))
    check = apps_group(apps)["apps.nodered.schema"]
    assert check.status == "error"
    assert "0 of 2" in check.detail
    assert "Node-RED can't write new data" in check.detail
    assert "sudo journalctl -u node-red-tm | grep tmdb-migrate" in check.detail
    assert check.fix == Fix(kind="link", href="/device", text="Diagnostics")


def test_schema_current_is_ok(apps):
    check = apps_group(apps)["apps.nodered.schema"]
    assert check.status == "ok"
    assert "schema version 1" in check.detail.lower()


def test_schema_newer_than_the_install_is_a_warning(apps):
    apps.edit_json(NODE_RED_STATUS, lambda status: status.update(schema_version=3))
    check = apps_group(apps)["apps.nodered.schema"]
    assert check.status == "warn"
    assert "newer than this install" in check.detail


def test_schema_unknown_when_nodered_is_down(apps):
    apps.edit_json(NODE_RED_STATUS, lambda status: status.update(schema_version=None))  # the DB couldn't be read
    assert apps_group(apps)["apps.nodered.schema"].status == "unknown"
    apps.answers[NODE_RED_STATUS] = (None, None)
    assert apps_group(apps)["apps.nodered.schema"].status == "unknown"


def test_schema_unknown_without_migration_files(apps):
    (apps.migrations / "0001_baseline.sql").unlink()
    assert apps_group(apps)["apps.nodered.schema"].status == "unknown"


def test_newest_migration_reads_the_highest_number(tmp_path):
    migrations = tmp_path / "node-red-tm" / "schema" / "migrations"
    migrations.mkdir(parents=True)
    assert newest_migration(tmp_path) is None
    for name in ("0001_baseline.sql", "0003_x.sql", "README.md", "0009_draft.sql.bak", "12_short.sql"):
        (migrations / name).write_text("")
    assert newest_migration(tmp_path) == 3
    assert newest_migration(tmp_path / "missing") is None


# go2rtc


def test_go2rtc_streams_with_a_running_producer_are_ok(apps):
    check = apps_group(apps)["apps.go2rtc.streams"]
    assert check.status == "ok"
    assert "picam_h265_detect" in check.detail


def test_go2rtc_stream_without_producer_is_an_error(apps):
    # An idle producer is listed with only its source URL; Frigate is still reading, so the source is go2rtc's to fix.
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams["picam_h265_detect"].update(
        producers=[{"url": "exec:rpicam-vid --camera 0 -o -"}],
    ))
    check = apps_group(apps)["apps.go2rtc.streams"]
    assert check.status == "error"
    assert "picam_h265_detect" in check.detail and "picam_h265 " in check.detail
    assert "exec:" not in check.detail and "rtsp://" not in check.detail and "8554" not in check.detail
    assert check.fix == Fix(kind="restart", text="Restart Camera streams (go2rtc)", unit="go2rtc_server.service")


def test_a_stream_frigate_isnt_reading_asks_for_a_frigate_restart(apps):
    """go2rtc starts an exec: source only while someone reads the stream, so no reader means Frigate's capture
    stopped: restarting go2rtc doesn't help, restarting Frigate does (seen on a bench unit after a clock jump)."""
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams["picam_h265_detect"].update(
        producers=[{"url": "exec:rpicam-vid --camera 0 -o -"}], consumers=None,
    ))
    check = apps_group(apps)["apps.go2rtc.streams"]
    assert check.status == "error"
    assert check.detail.startswith("Frigate isn't reading stream picam_h265_detect for camera picam_h265")
    assert "exec:" not in check.detail and "rtsp://" not in check.detail and "8554" not in check.detail
    assert check.fix == Fix(kind="restart", text="Restart Frigate", unit="frigate.service")


def test_a_stream_frigate_isnt_reading_while_it_starts_or_stops_is_a_warning(apps):
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams["picam_h265_detect"].update(
        producers=[{"url": "exec:rpicam-vid --camera 0 -o -"}], consumers=None,
    ))
    expected = [(frigate_unit(age=30), "Frigate is starting, and isn't reading stream picam_h265_detect yet."),
                (frigate_unit("deactivating", sub="stop"), "Frigate is stopping, and isn't reading stream "
                                                           "picam_h265_detect.")]
    for unit, detail in expected:
        check = apps_group_with(apps, {units.SHOW_UNITS: unit, probes.FRIGATE_JOURNAL: []})["apps.go2rtc.streams"]
        assert (check.status, check.fix) == ("warn", None)
        assert check.detail == detail


def test_two_streams_frigate_isnt_reading_while_it_starts_or_stops_are_named_together(apps):
    def edit(config):
        camera = config["cameras"]["picam_h265"]
        config["cameras"]["second"] = {**camera, "ffmpeg": {"inputs": [
            {"path": "rtsp://*:*@host.containers.internal:8554/second_detect", "roles": ["detect"]}]}}

    apps.edit_json(CONFIG, edit)
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams.update(
        picam_h265_detect={**streams["picam_h265_detect"], "consumers": None},
        second_detect={"producers": [{"url": "exec:x"}], "consumers": None},
    ))
    named = "streams picam_h265_detect and second_detect"
    expected = [(frigate_unit(age=30), f"Frigate is starting, and isn't reading {named} yet."),
                (frigate_unit("deactivating", sub="stop"), f"Frigate is stopping, and isn't reading {named}.")]
    for unit, detail in expected:
        check = apps_group_with(apps, {units.SHOW_UNITS: unit, probes.FRIGATE_JOURNAL: []})["apps.go2rtc.streams"]
        assert (check.status, check.fix) == ("warn", None)
        assert check.detail == detail


def test_a_starting_frigate_doesnt_hide_go2rtcs_own_problem(apps):
    def edit(config):
        camera = config["cameras"]["picam_h265"]
        config["cameras"]["second"] = {**camera, "ffmpeg": {"inputs": [
            {"path": "rtsp://*:*@host.containers.internal:8554/second_detect", "roles": ["detect"]}]}}

    apps.edit_json(CONFIG, edit)
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams.update(
        picam_h265_detect={**streams["picam_h265_detect"], "consumers": None},
        second_detect={"producers": [{"url": "exec:x"}], "consumers": [{"id": 9, "format_name": "rtsp"}]},
    ))
    preset = {units.SHOW_UNITS: frigate_unit(age=30), probes.FRIGATE_JOURNAL: []}
    check = apps_group_with(apps, preset)["apps.go2rtc.streams"]
    assert check.status == "error" and check.fix.unit == "go2rtc_server.service"
    assert "second_detect" in check.detail and "picam_h265_detect" not in check.detail


def test_a_running_stream_without_a_reader_is_still_frigates(apps):
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams["picam_h265_detect"].update(consumers=[]))
    check = apps_group(apps)["apps.go2rtc.streams"]
    assert check.status == "error" and check.fix.unit == "frigate.service"


def test_a_stream_nobody_reads_and_one_without_a_source_name_both_and_fix_frigate_first(apps):
    def edit(config):
        camera = config["cameras"]["picam_h265"]
        config["cameras"]["second"] = {**camera, "ffmpeg": {"inputs": [
            {"path": "rtsp://*:*@host.containers.internal:8554/second_detect", "roles": ["detect"]}]}}

    apps.edit_json(CONFIG, edit)
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams.update(
        picam_h265_detect={**streams["picam_h265_detect"], "consumers": None},
        second_detect={"producers": [{"url": "exec:x"}], "consumers": [{"id": 9, "format_name": "rtsp"}]},
    ))
    check = apps_group(apps)["apps.go2rtc.streams"]
    assert check.status == "error" and check.fix.unit == "frigate.service"
    assert "Frigate isn't reading stream picam_h265_detect" in check.detail
    assert "stream second_detect for camera second has no running source" in check.detail


def test_go2rtc_without_the_stream_frigate_reads_is_an_error(apps):
    apps.edit_json(GO2RTC_STREAMS, lambda streams: streams.pop("picam_h265_detect"))
    check = apps_group(apps)["apps.go2rtc.streams"]
    assert check.status == "error" and "picam_h265_detect" in check.detail


def test_go2rtc_stream_names_drop_the_query(apps):
    apps.edit_json(CONFIG, lambda config: config["cameras"]["picam_h265"]["ffmpeg"]["inputs"][0].update(
        path="rtsp://*:*@host.containers.internal:8554/picam_h265_detect?video=h265",
    ))
    assert apps_group(apps)["apps.go2rtc.streams"].status == "ok"


def test_go2rtc_not_answering_is_an_error(apps):
    apps.answers[GO2RTC_STREAMS] = (None, None)
    check = apps_group(apps)["apps.go2rtc.streams"]
    assert check.status == "error"
    assert check.fix.unit == "go2rtc_server.service"


# The MQTT broker's login


def test_broker_check_only_connects_when_1883_is_open(apps, monkeypatch):
    calls = []
    monkeypatch.setattr(mqtt, "anonymous_connect_refused", lambda *args, **kwargs: calls.append(1))
    apps.ss = (
        "LISTEN 0      4096       127.0.0.1:1883      0.0.0.0:*\n"
        "LISTEN 0      4096           [::1]:1883         [::]:*\n"
        "LISTEN 0      4096         0.0.0.0:80        0.0.0.0:*\n"
    )
    check = apps_group(apps)["apps.broker.login"]
    assert check.status == "ok"
    assert "broker on this device only" in check.detail.lower()
    assert calls == []


@pytest.mark.parametrize("listen", ["0.0.0.0:1883", "[::]:1883", "*:1883", "192.0.2.10:1883"])
def test_broker_accepting_anonymous_clients_is_an_error(apps, monkeypatch, listen):
    monkeypatch.setattr(mqtt, "anonymous_connect_refused", lambda *args, **kwargs: False)
    apps.ss = f"LISTEN 0      4096       127.0.0.1:1883      0.0.0.0:*\nLISTEN 0      4096   {listen}   0.0.0.0:*\n"
    check = apps_group(apps)["apps.broker.login"]
    assert check.status == "error"
    assert "accepts clients without a login while port 1883 is open to the network" in check.detail


def test_broker_refusing_anonymous_clients_on_the_network_port_is_ok(apps, monkeypatch):
    monkeypatch.setattr(mqtt, "anonymous_connect_refused", lambda *args, **kwargs: True)
    apps.ss = "LISTEN 0      4096       0.0.0.0:1883      0.0.0.0:*\n"
    check = apps_group(apps)["apps.broker.login"]
    assert check.status == "ok" and "login enforced on the network port" in check.detail.lower()


def test_broker_not_answering_on_the_network_port_is_unknown(apps, monkeypatch):
    monkeypatch.setattr(mqtt, "anonymous_connect_refused", lambda *args, **kwargs: None)
    apps.ss = "LISTEN 0      4096       0.0.0.0:1883      0.0.0.0:*\n"
    assert apps_group(apps)["apps.broker.login"].status == "unknown"


def test_ss_failing_makes_the_broker_check_unknown(apps, monkeypatch):
    monkeypatch.setattr(mqtt, "run", lambda argv, **kwargs: CommandResult(1, "", "ss: error", False))
    assert apps_group(apps)["apps.broker.login"].status == "unknown"


def test_ss_is_run_as_a_short_probe(monkeypatch):
    seen = {}

    def run(argv, **kwargs):
        seen.update(argv=argv, **kwargs)
        return CommandResult(0, "", "Cannot open netlink socket: Address family not supported by protocol\n", False)

    monkeypatch.setattr(mqtt, "run", run)
    assert mqtt.port_1883_open_to_network() is False
    assert seen["argv"] == ["ss", "-ltnH"]
    assert seen["timeout"] <= 4 and seen["max_output"] <= 65536


def test_mqtt_connect_packet_is_well_formed():
    packet = mqtt.connect_packet()
    body = (
        b"\x00\x04MQTT"  # protocol name
        + b"\x04"  # protocol level 4: MQTT 3.1.1
        + b"\x02"  # connect flags: clean session, no user name or password
        + b"\x00\x1e"  # keepalive, 30 seconds
        + b"\x00\x10tm-control-check"  # client id
    )
    assert packet == b"\x10" + bytes([len(body)]) + body


class Broker:
    """A TCP server on a free loopback port that reads one packet and answers `reply` (or closes on None)."""

    def __init__(self, reply):
        self.reply = reply
        self.received = b""
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        connection, _ = self.server.accept()
        with connection:
            connection.settimeout(2)
            self.received = connection.recv(1024)
            if self.reply is not None:
                connection.sendall(self.reply)
                time.sleep(0.2)

    def close(self):
        self.server.close()
        self.thread.join(timeout=2)


@pytest.mark.parametrize(
    "reply, expected",
    [(b"\x20\x02\x00\x00", False), (b"\x20\x02\x00\x05", True), (b"\x20\x02\x00\x04", True), (None, None),
     (b"\x20\x02\x00\x03", None), (b"HTTP/1.1", None)],
)
def test_anonymous_connect_reads_the_connack(reply, expected):
    broker = Broker(reply)
    try:
        assert mqtt.anonymous_connect_refused("127.0.0.1", broker.port, timeout=2) is expected
    finally:
        broker.close()
    assert broker.received == mqtt.connect_packet()


def test_a_broker_that_accepts_then_closes_before_the_disconnect_still_accepts_anonymous(monkeypatch):
    """The courtesy DISCONNECT can fail once the CONNACK said yes; the broker still accepted a client without a
    login, so the answer stays False rather than None."""
    closed = threading.Event()
    server = socket.create_server(("127.0.0.1", 0))

    def serve():
        connection, _ = server.accept()
        connection.recv(1024)
        connection.sendall(b"\x20\x02\x00\x00")
        connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # close with a reset
        connection.close()
        closed.set()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    failures = []
    create_connection = socket.create_connection

    class Client:
        """The real connection, holding the DISCONNECT back until the broker's reset has arrived."""

        def __init__(self, *args, **kwargs):
            self.connection = create_connection(*args, **kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.connection.close()

        def __getattr__(self, name):
            return getattr(self.connection, name)

        def sendall(self, data):
            if data == b"\xe0\x00":
                assert closed.wait(2)
                self.connection.settimeout(2)
                try:
                    while self.connection.recv(1):
                        pass
                except OSError:
                    pass
                try:
                    return self.connection.sendall(data)
                except OSError as exc:
                    failures.append(type(exc).__name__)
                    raise
            return self.connection.sendall(data)

    monkeypatch.setattr(mqtt.socket, "create_connection", Client)
    try:
        assert mqtt.anonymous_connect_refused("127.0.0.1", server.getsockname()[1], timeout=2) is False
    finally:
        server.close()
        thread.join(timeout=2)
    assert failures, "the DISCONNECT went through, so this test proved nothing"


def free_port():
    with socket.create_server(("127.0.0.1", 0)) as server:
        return server.getsockname()[1]


def test_anonymous_connect_to_nothing_is_none():
    assert mqtt.anonymous_connect_refused("127.0.0.1", free_port(), timeout=1) is None


# The adapters never raise


class Handler(http.server.BaseHTTPRequestHandler):
    status = 200
    body = b"not json"
    posted: list = []  # (path, Content-Type, body) of each POST or PUT
    methods: list = []  # the method of each POST or PUT
    bypass: list = []  # the X-Cache-Bypass header of each request, None when it had none

    def do_GET(self):
        Handler.bypass.append(self.headers.get("X-Cache-Bypass"))
        self.send_response(self.status)
        self.end_headers()
        self.wfile.write(self.body)

    def do_POST(self):
        received = self.rfile.read(int(self.headers["Content-Length"]))
        Handler.posted.append((self.path, self.headers["Content-Type"], received))
        Handler.methods.append(self.command)
        self.do_GET()

    do_PUT = do_POST

    def log_message(self, *args):
        pass


@pytest.fixture
def http_app():
    """A real HTTP server on a free loopback port whose answer the test sets on Handler."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture
def silent_app():
    """A loopback port that accepts connections and never answers, like a wedged app."""
    server = socket.create_server(("127.0.0.1", 0))
    yield f"http://127.0.0.1:{server.getsockname()[1]}"
    server.close()


def test_frigate_adapter_gives_up_on_an_app_that_never_answers(silent_app, monkeypatch):
    monkeypatch.setattr(httpjson, "TIMEOUT", 0.5)
    monkeypatch.setattr(frigate, "BASE", f"{silent_app}/api")
    started = time.monotonic()
    assert frigate.version() is None
    assert frigate.config() is None
    assert time.monotonic() - started < 3


def test_the_http_timeout_is_three_seconds():
    assert httpjson.TIMEOUT == 3


def test_adapters_never_raise_on_timeout_or_bad_json(http_app, monkeypatch, tmp_path):
    monkeypatch.setattr(frigate, "BASE", f"{http_app}/api")
    monkeypatch.setattr(nodered, "STATUS_URL", f"{http_app}/tm-internal/status")
    monkeypatch.setattr(go2rtc, "STREAMS_URL", f"{http_app}/api/streams")
    monkeypatch.setattr(Handler, "body", b"{not json")
    assert frigate.config() is None and frigate.stats() is None and go2rtc.streams() is None
    assert nodered.status("token") == (200, None)
    assert frigate.version() is None  # not a version string

    monkeypatch.setattr(Handler, "body", b"[1, 2]")  # JSON, but not an object
    assert frigate.config() is None and go2rtc.streams() is None and nodered.status("token") == (200, None)

    monkeypatch.setattr(Handler, "status", 500)
    monkeypatch.setattr(Handler, "body", b'{"message": "error"}')
    assert frigate.config() is None and frigate.version() is None
    assert nodered.status("token") == (500, {"message": "error"})

    monkeypatch.setattr(Handler, "status", 200)
    monkeypatch.setattr(Handler, "body", b"0.18.1-cf67f08\n")
    assert frigate.version() == "0.18.1-cf67f08"

    def broken(*args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(httpjson._OPENER, "open", broken)
    assert httpjson.get(f"{http_app}/x") == (None, None)
    assert httpjson.get_json(f"{http_app}/x") == (None, None)
    assert frigate.config() is None and nodered.status("token") == (None, None)


def test_nodered_status_is_none_none_when_nothing_answers(monkeypatch):
    monkeypatch.setattr(nodered, "STATUS_URL", f"http://127.0.0.1:{free_port()}/tm-internal/status")
    assert nodered.status("token") == (None, None)


def test_http_reads_go_to_loopback_only():
    with pytest.raises(ValueError):
        httpjson.get("http://192.0.2.1:5000/api/version")


def test_http_posts_go_to_loopback_only_and_answer_like_gets(http_app, monkeypatch):
    with pytest.raises(ValueError):
        httpjson.post("http://192.0.2.1:5000/api/config/save", b"x", "text/plain")
    monkeypatch.setattr(Handler, "posted", [])
    monkeypatch.setattr(Handler, "body", b'{"message": "saved"}')
    assert httpjson.post(f"{http_app}/save?a=b", b"model: {}\n", "text/plain") == (200, b'{"message": "saved"}')
    assert Handler.posted == [("/save?a=b", "text/plain", b"model: {}\n")]
    monkeypatch.setattr(Handler, "status", 400)
    assert httpjson.post(f"{http_app}/save", b"x", "text/plain") == (400, b'{"message": "saved"}')
    monkeypatch.setattr(httpjson, "MAX_BODY", 4)
    assert httpjson.post(f"{http_app}/save", b"x", "text/plain") == (400, None)

    def broken(*args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(httpjson._OPENER, "open", broken)
    assert httpjson.post(f"{http_app}/save", b"x", "text/plain") == (None, None)


def test_frigate_config_raw_and_save(http_app, monkeypatch):
    monkeypatch.setattr(frigate, "BASE", f"{http_app}/api")
    monkeypatch.setattr(Handler, "posted", [])
    monkeypatch.setattr(Handler, "body", json.dumps("mqtt:\n  enabled: false\n").encode())
    assert frigate.config_raw() == "mqtt:\n  enabled: false\n"
    for body in (b"{not json", b'{"a": 1}', b"null"):
        monkeypatch.setattr(Handler, "body", body)
        assert frigate.config_raw() is None
    monkeypatch.setattr(Handler, "body", b'{"success": false, "message": "Your configuration is invalid."}')
    assert frigate.save_config("model: {}\n") == (200, "Your configuration is invalid.")
    assert Handler.posted == [("/api/config/save?save_option=saveonly", "text/plain", b"model: {}\n")]
    monkeypatch.setattr(Handler, "status", 400)
    assert frigate.config_raw() is None
    for body in (b"{not json", b'{"message": 3}', b"[]"):
        monkeypatch.setattr(Handler, "body", body)
        assert frigate.save_config("x") == (400, None)


def test_frigate_set_detect_uses_the_live_switch(http_app, monkeypatch):
    """Frigate's PUT /api/camera/<name>/set/detect, the live view's switch: no restart, and Frigate keeps it."""
    monkeypatch.setattr(frigate, "BASE", f"{http_app}/api")
    monkeypatch.setattr(Handler, "posted", [])
    monkeypatch.setattr(Handler, "methods", [])
    monkeypatch.setattr(Handler, "body", b'{"success": true}')
    assert frigate.set_detect("oak ave", False) is True
    assert frigate.set_detect("picam_h265", True) is True
    assert Handler.posted == [
        ("/api/camera/oak%20ave/set/detect", "application/json", b'{"value": "OFF"}'),
        ("/api/camera/picam_h265/set/detect", "application/json", b'{"value": "ON"}'),
    ]
    assert Handler.methods == ["PUT", "PUT"]
    for status, body in ((200, b'{"success": false}'), (200, b"not json"), (400, b'{"success": true}')):
        monkeypatch.setattr(Handler, "status", status)
        monkeypatch.setattr(Handler, "body", body)
        assert frigate.set_detect("picam_h265", True) is False


def test_frigate_config_skips_frigates_api_cache(http_app, monkeypatch):
    """Frigate's nginx keeps a GET of /api/ for 5 seconds; a switch just set must show at once."""
    monkeypatch.setattr(frigate, "BASE", f"{http_app}/api")
    monkeypatch.setattr(Handler, "bypass", [])
    monkeypatch.setattr(Handler, "body", b'{"cameras": {}}')
    assert frigate.config() == {"cameras": {}}
    assert Handler.bypass == ["1"]


def test_a_body_over_the_cap_is_no_answer(http_app, monkeypatch):
    monkeypatch.setattr(httpjson, "MAX_BODY", 16)
    monkeypatch.setattr(Handler, "body", b'{"padding": "' + b"x" * 64 + b'"}')
    assert httpjson.get_json(f"{http_app}/x") == (200, None)


def test_config_yml_reader_never_raises(tmp_path):
    path = tmp_path / "node-red-tm" / "config" / "config.yml"
    assert nodered.config(tmp_path) == nodered.ConfigRead(None, "missing")
    path.parent.mkdir(parents=True)
    path.write_text("- a list\n- not a mapping\n")
    assert nodered.config(tmp_path) == nodered.ConfigRead(None, "invalid")
    path.write_text("a: [unclosed\n")
    read = nodered.config(tmp_path)
    assert read.data is None and read.problem == "invalid" and read.line is not None
    path.write_bytes(b"\xff\xfe\x00bad")
    assert nodered.config(tmp_path).data is None
    path.write_text("deployment:\n    lat: 1.5\n")
    assert nodered.config(tmp_path) == nodered.ConfigRead({"deployment": {"lat": 1.5}}, None)
    path.chmod(0o000)
    try:
        read = nodered.config(tmp_path)
        assert read.data is None or read.problem is None  # unreadable, unless the tests run as root
    finally:
        path.chmod(0o600)


def test_ss_missing_or_timing_out_is_none(monkeypatch):
    def missing(argv, **kwargs):
        raise FileNotFoundError("ss")

    monkeypatch.setattr(mqtt, "run", missing)
    assert mqtt.port_1883_open_to_network() is None
    monkeypatch.setattr(mqtt, "run", lambda argv, **kwargs: CommandResult(-9, "", "", True))
    assert mqtt.port_1883_open_to_network() is None


# The sharing server's answer, from Node-RED's status

SERVER_HOST = "tb.example.invalid"


def ago(seconds: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def upload_status(apps, **upload):
    """The upload section as Node-RED reports it, with each key ending in _ago given as seconds before now (the times
    are made when the test runs, not when it is collected)."""
    given = {key[:-4] + "_at" if key.endswith("_ago") else key: ago(value) if key.endswith("_ago") else value
             for key, value in upload.items()}
    apps.edit_json(NODE_RED_STATUS, lambda body: body["upload"].update(
        {"enabled": True, "last_ok_at": None, "last_failure_at": None, "last_failure": None} | given
    ))


TOKEN_FIX = Fix(kind="link", text="Check the token", href="/sharing#token")


@pytest.mark.parametrize(
    "upload, status, phrase, fix",
    [
        ({"enabled": False}, "ok", "Nothing is being uploaded.", None),
        ({}, "ok", "Waiting for the first upload since the settings loaded.", None),
        ({"last_ok_ago": 30}, "ok", "The server accepted an upload less than a minute ago.", None),
        ({"last_ok_ago": 300}, "ok", "The server accepted an upload 5 minutes ago.", None),
        ({"last_ok_ago": 2 * 3600}, "warn", "The server hasn't accepted an upload for 2 hours.", None),
        ({"last_ok_ago": 3 * 86400 + 5}, "warn", "The server hasn't accepted an upload for 3 days.", None),
        (
            {"last_failure_ago": 10, "last_failure": "unreachable"},
            "warn",
            "The server can't be reached. The device keeps recording; uploads that fail aren't sent again.",
            None,
        ),
        (
            {"last_ok_ago": 60, "last_failure_ago": 10, "last_failure": "refused"},
            "error",
            "The server refused this device's token.",
            TOKEN_FIX,
        ),
        ({"last_failure_ago": 10, "last_failure": "rejected"}, "error", "The server refused an upload.", None),
        ({"last_failure_ago": 10, "last_failure": "server_error"}, "warn",
         "The server answered with an error.", None),
        # an upload accepted after the failure puts the failure behind it
        ({"last_ok_ago": 10, "last_failure_ago": 100, "last_failure": "refused"}, "ok",
         "The server accepted an upload less than a minute ago.", None),
    ],
)
def test_sharing_server_check(apps, upload, status, phrase, fix):
    upload_status(apps, **upload)
    check = apps_group(apps)["apps.sharing_server"]
    assert check.title == "Sharing server"
    assert (check.status, check.detail, check.fix) == (status, phrase, fix)


def test_sharing_server_check_is_unknown_when_node_red_does_not_answer(apps):
    apps.answers[NODE_RED_STATUS] = (None, None)
    check = apps_group(apps)["apps.sharing_server"]
    assert (check.status, check.fix) == ("unknown", None)
    assert check.detail == "Node-RED didn't answer, so the server's status isn't known."


def test_sharing_server_check_is_unknown_without_an_upload_section(apps):
    apps.edit_json(NODE_RED_STATUS, lambda body: body.pop("upload"))
    assert apps_group(apps)["apps.sharing_server"].status == "unknown"


def test_sharing_server_check_uses_the_one_status_read(apps):
    upload_status(apps)
    apps_group(apps)
    assert apps.asked(NODE_RED_STATUS) == 1


def test_sharing_server_check_shows_no_host(apps):
    for upload in (
        {"last_failure_ago": 10, "last_failure": "refused"},
        {"last_failure_ago": 10, "last_failure": "rejected"},
        {"last_ok_ago": 5000},
        {"last_ok_ago": 5, "host": SERVER_HOST, "last_error": f"connect to {SERVER_HOST} failed"},
    ):
        upload_status(apps, **upload)
        check = apps_group(apps)["apps.sharing_server"]
        assert "example" not in check.detail and "invalid" not in check.detail


# The setup history: when the last snapshot of the setup arrived, from Node-RED's status


def setup_section(apps, **setup):
    """Node-RED's setup section with each key ending in _ago given as seconds before now."""
    given = {key[:-4] + "_at" if key.endswith("_ago") else key: ago(value) if key.endswith("_ago") else value
             for key, value in setup.items()}
    apps.edit_json(NODE_RED_STATUS, lambda body: body.update(setup={"complete": True, "changed_at": None} | given))


@pytest.mark.parametrize(
    "edit, status, detail",
    [
        (lambda apps: apps.edit_json(NODE_RED_STATUS, lambda body: body.pop("setup")),
         "warn", "Node-RED's flows don't keep the setup history. Re-run the installer with tmsetup.sh -t node-red-tm."),
        (lambda apps: apps.edit_json(NODE_RED_STATUS, lambda body: body.update(setup=None, uptime_seconds=599)),
         "ok", "Waiting for the first snapshot since Node-RED started."),
        (lambda apps: apps.edit_json(NODE_RED_STATUS, lambda body: body.update(setup=None, uptime_seconds=600)),
         "warn", "No snapshot of the setup has arrived since Node-RED started; if it stays this way, download the "
                 "diagnostics on the Device page."),
        (lambda apps: setup_section(apps, received_ago=1200),
         "warn", "The last snapshot of the setup arrived 20 minutes ago."),
        (lambda apps: setup_section(apps, received_ago=901, complete=True),
         "warn", "The last snapshot of the setup arrived 15 minutes ago."),
        (lambda apps: setup_section(apps, received_ago=890, complete=False),
         "ok", "The setup couldn't be read whole, so the recorded setup stays as it is. "
               "Look at the Frigate check and the Node-RED configuration check."),
        (lambda apps: setup_section(apps, received_ago=10, complete=False),
         "ok", "The setup couldn't be read whole, so the recorded setup stays as it is. "
               "Look at the Frigate check and the Node-RED configuration check."),
        (lambda apps: setup_section(apps, received_ago=10, complete=True),
         "ok", "The model, the versions, and each camera's settings are recorded."),
    ],
)
def test_setup_history_check(apps, edit, status, detail):
    edit(apps)
    check = apps_group(apps)["apps.setup_history"]
    assert check.title == "Setup history"
    assert (check.status, check.detail, check.fix) == (status, detail, None)


def test_setup_history_check_is_unknown_when_node_red_does_not_answer(apps):
    apps.answers[NODE_RED_STATUS] = (None, None)
    check = apps_group(apps)["apps.setup_history"]
    assert (check.status, check.fix) == ("unknown", None)
    assert check.detail == "Node-RED didn't answer, so the setup history's state isn't known."


def test_setup_history_check_uses_the_one_status_read(apps):
    apps_group(apps)
    assert apps.asked(NODE_RED_STATUS) == 1


def test_setup_history_check_is_unknown_for_a_time_it_cannot_read(apps):
    setup_section(apps, received_at="not a time")
    assert apps_group(apps)["apps.setup_history"].status == "unknown"


def test_setup_history_comes_before_the_reference_pictures_check_and_first_count_is_last():
    assert apps_checks.GROUP.fns[-3:] == [apps_checks.setup_history, apps_checks.reference_pictures, setup.first_count]


# Reference pictures the device takes on its own (data-pack PR 3b)


@pytest.fixture
def pictures_context(claimed_client, login):
    """A report's Context over the claimed fake device's state (its one place is in use, keeping none)."""
    from tm_control.core.checks import Context
    from tm_control.modules.location.places import Places

    login(claimed_client, "admin", "correct horse 1")
    assert claimed_client.get("/api/v1/surveys").status_code == 200  # the first read settles the claim's place
    app = claimed_client.app
    place = Places(app.state.state).in_use()
    assert place is not None and place.keep_pictures is False
    context = Context(app.state.settings, app.state.manifest, app.state.secrets, app.state.state)
    return context, place, app


def _pictures_check(context):
    from tm_control.modules.pictures.checks import reference_pictures

    [check] = reference_pictures(context)
    return check


@pytest.mark.parametrize("case, status", [
    ("none_kept", "ok"),
    ("kept_and_fine", "ok"),
    ("at_the_count", "warn"),
    ("under_the_floor", "warn"),
    ("a_take_gave_up", "warn"),
    ("the_ceiling_at_a_place_that_keeps_none", "ok"),
    ("another_places_take_gave_up", "ok"),
])
def test_reference_pictures_check(pictures_context, monkeypatch, case, status):
    from dataclasses import replace

    from tm_control.modules.location.places import Places
    from tm_control.modules.pictures import store
    from tm_control.modules.pictures.takes import Takes

    context, place, app = pictures_context
    places, takes = Places(app.state.state), Takes(app.state.state)
    if case != "none_kept" and case != "the_ceiling_at_a_place_that_keeps_none":
        places.set_keep_pictures(place.id, True)
    if case in ("at_the_count", "the_ceiling_at_a_place_that_keeps_none"):
        monkeypatch.setattr(store, "PICTURES_MAX", 0)
    if case == "under_the_floor":
        monkeypatch.setattr(store.Pictures, "has_room", lambda self: False)
    if case in ("a_take_gave_up", "another_places_take_gave_up"):
        survey_id = place.id
        if case == "another_places_take_gave_up":
            survey_id = places.create("bbbbbbbb-si", "Elsewhere", None, None, [], "ui", "planned", None).id
        takes.start(survey_id, "picam_h265", "deployed", "boot-a", 10.0)
        [take] = [t for t in takes.waiting() if t.survey_id == survey_id]
        takes.save(replace(take, failing_since=1.0, gave_up=True))
    check = _pictures_check(context)
    assert (check.id, check.title, check.status) == ("apps.reference_pictures", "Reference pictures", status)
    if case in ("none_kept", "the_ceiling_at_a_place_that_keeps_none"):
        assert check.detail == "No place keeps reference pictures." and check.fix is None
    elif case in ("kept_and_fine", "another_places_take_gave_up"):  # another place's give-up isn't this one's
        assert check.detail == "Reference pictures are kept at the place in use. 0 are stored." and check.fix is None
    elif case == "at_the_count":
        assert check.detail == (
            "The device has stopped taking reference pictures: it stores 0, the most it keeps. "
            "Delete some on the Location page."
        )
    elif case == "under_the_floor":
        assert check.detail == "The device has stopped taking reference pictures: less than 500 MB is free on its card."
    else:
        assert check.detail == "The device stopped trying for a picture of picam_h265: for a day the camera gave none."
        assert place.id not in check.detail
    if status == "warn":
        assert check.fix is not None and (check.fix.kind, check.fix.href) == ("link", "/location")


def test_the_check_with_no_state_reads_ok(apps):
    check = apps_group(apps)["apps.reference_pictures"]
    assert check.status == "ok" and check.detail == "No place keeps reference pictures."
