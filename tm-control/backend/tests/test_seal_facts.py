import json
from pathlib import Path

import pytest

from tm_control.adapters import frigate
from tm_control.adapters.command import CommandResult
from tm_control.adapters.nodered import NodeRed, NodeRedError
from tm_control.core.auth import Device
from tm_control.core.claim_cli import open_state
from tm_control.core.manifest import load_manifest
from tm_control.core.settings import Settings
from tm_control.modules.location.places import Places
from tm_control.modules.sharing.consents import Consents
from tm_control.seal import facts
from tm_control.seal.facts import StateFacts, print_state_facts, read_state_facts, state_facts
from tm_control.seal.stores import Layout

PASSWORD = "a made-up password 1"


def test_a_new_state_has_nothing_in_it(settings):
    assert state_facts(settings) == StateFacts(False, 0, 0, 0, False, False)


def test_a_claim_counts_its_user_and_retires_nothing_else(settings):
    Device(open_state(settings)).claim("owner", PASSWORD, "2026-01")
    found = state_facts(settings)
    assert (found.claimed, found.users) == (True, 1)


def test_a_stored_setup_code_is_seen(settings):
    Device(open_state(settings)).set_setup_code_hash("a-made-up-hash")
    assert state_facts(settings).setup_code_stored is True


def test_a_place_with_a_point_is_a_located_place(settings):
    places = Places(open_state(settings))
    places.create("3f9a1c2e-si", "no point", None, None, [], "ui", "planned", None)
    places.create("4a0b2d3f-si", "a point", 45.5, -122.7, [], "ui", "planned", None)
    found = state_facts(settings)
    assert (found.places, found.located_places) == (2, 1)


def test_a_share_data_grant_for_any_target_is_seen(settings):
    consents = Consents(open_state(settings))
    consents.record("maintainer", "share_data", False, "2026-12", None)
    assert state_facts(settings).sharing_granted is False
    consents.record("own:tb.example.org", "share_data", True, "2026-12", None)
    assert state_facts(settings).sharing_granted is True


def test_the_seal_facts_command_prints_one_line_of_the_six(settings, capsys):
    Device(open_state(settings)).claim("owner", PASSWORD, "2026-01")
    assert print_state_facts(settings) == 0
    out = capsys.readouterr().out
    assert out.count("\n") == 1
    assert StateFacts(**json.loads(out)) == state_facts(settings)


GOOD = json.dumps({"claimed": False, "users": 0, "places": 1, "located_places": 0, "sharing_granted": False,
                   "setup_code_stored": True})


def answering(returncode, stdout):
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        return CommandResult(returncode, stdout, "", False)

    run.calls = calls
    return run


def test_reading_the_facts_runs_the_command_as_a_child():
    run = answering(0, GOOD + "\n")
    assert read_state_facts(run) == StateFacts(False, 0, 1, 0, False, True)
    assert run.calls == [[facts.TM_CONTROL, "seal-facts"]]


@pytest.mark.parametrize("returncode, stdout", [
    (1, GOOD), (0, "not json"), (0, json.dumps({"claimed": False})), (0, json.dumps([1, 2])),
    (0, GOOD.replace('"users": 0', '"users": "0"')), (0, GOOD.replace('"claimed": false', '"claimed": 0')),
], ids=["status", "text", "missing-keys", "list", "users-text", "claimed-number"])
def test_facts_that_cant_be_read_are_none(returncode, stdout):
    assert read_state_facts(answering(returncode, stdout)) is None


def test_a_command_that_wont_start_is_none():
    def run(argv, **kwargs):
        raise FileNotFoundError(argv[0])

    assert read_state_facts(run) is None


def test_upload_on_reads_the_thingsboard_switch(tmp_path):
    layout = Layout.of(Settings.from_env({}), load_manifest(Path(__file__).parent / "fixtures" / "manifest.json"),
                       Path("/home/owner"), root=tmp_path)
    config = layout.codedir / "node-red-tm/config/config.yml"
    assert facts.upload_on(layout) is None
    config.parent.mkdir(parents=True)
    config.write_text("thingsboard:\n    enabled: false\n")
    assert facts.upload_on(layout) is False
    config.write_text("thingsboard:\n    enabled: true\n")
    assert facts.upload_on(layout) is True
    config.write_text("thingsboard: [unclosed\n")
    assert facts.upload_on(layout) is None


def test_the_event_span_is_none_when_node_red_doesnt_answer(settings, monkeypatch):
    def silent(self):
        raise NodeRedError("unreachable")

    monkeypatch.setattr(NodeRed, "event_span", silent)
    assert facts.event_span(settings) is None


def test_the_event_span_is_node_reds_answer(settings, monkeypatch):
    settings.secrets_dir.mkdir()
    (settings.secrets_dir / "node_red_internal_token").write_text("a-made-up-token\n")
    span = {"event_count": 2, "first_event": 1.0, "last_event": 2.0}
    monkeypatch.setattr(NodeRed, "event_span", lambda self: span)
    assert facts.event_span(settings) == span


@pytest.mark.parametrize("config, expected", [
    (None, None),
    ({"cameras": {"a": {"detect": {"enabled": False}}, "b": {"detect": {"enabled": False}}}}, False),
    ({"cameras": {"a": {"detect": {"enabled": False}}, "b": {"detect": {"enabled": True}}}}, True),
    ({"cameras": {}}, False),
    ({"cameras": "nope"}, None),
    ({"cameras": {"a": {"detect": "nope"}}}, None),
], ids=["silent", "off", "one-on", "no-cameras", "bad-cameras", "bad-detect"])
def test_detection_is_read_from_frigates_running_config(monkeypatch, config, expected):
    monkeypatch.setattr(frigate, "config", lambda: config)
    assert facts.detection_on() is expected


@pytest.mark.parametrize("config, expected", [(None, None), ({"cameras": {}}, False),
                                             ({"safe_mode": True, "cameras": {}}, True)])
def test_safe_mode_is_read_from_frigates_running_config(monkeypatch, config, expected):
    monkeypatch.setattr(frigate, "config", lambda: config)
    assert facts.frigate_safe_mode() is expected


def test_the_seal_facts_command_is_on_the_command_line(settings, monkeypatch, capsys):
    from tm_control.cli import main

    monkeypatch.setattr("os.geteuid", lambda: 1000)
    monkeypatch.delenv("STATE_DIRECTORY", raising=False)
    monkeypatch.setenv("TM_CONTROL_STATE_DIR", str(settings.state_dir))
    assert main(["seal-facts"]) == 0
    assert StateFacts(**json.loads(capsys.readouterr().out)) == StateFacts(False, 0, 0, 0, False, False)
