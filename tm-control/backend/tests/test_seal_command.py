"""`tm-control seal`: the order, the unit, the card, and the answer. Every outside thing is faked: commands, the lock,
the clock, the input, os.execvp, the journal, and the steps of the other seal modules. Nothing here removes, stops, or
starts anything on this computer. Every account, name, and value is made up; the card's three values are markers."""

import dataclasses
import json
import os
import pwd
import sys
from pathlib import Path

import pytest

from tm_control.adapters.command import CommandResult
from tm_control.core import card as card_module
from tm_control.core.card import Card
from tm_control.core.manifest import load_manifest
from tm_control.seal import SealError, accounts, check, command, facts, refuse, wipe
from tm_control.seal.command import (
    ANSWER,
    ANSWER_SECONDS,
    APP_UNITS,
    DONE,
    FAILED,
    AFTER_PRINTED,
    NOT_ROOT,
    PROMPT,
    REFUSED,
    START_UNITS,
    STOP_UNITS,
    STOPPED,
    card_line,
    drain_input,
    seal,
    take_lock,
    wait_for_answer,
    wait_for_apps,
)

HOSTNAME = "tm-4f2a"
CODE_MARK, HOTSPOT_MARK, PASSWORD_MARK = "CODEMARK-7Q2W", "HOTSPOTMARK-9X8Y", "PASSWORDMARK-3K4L"
MARKS = (CODE_MARK, HOTSPOT_MARK, PASSWORD_MARK)
CARD = Card(hostname=HOSTNAME, local_url=f"http://{HOSTNAME}.local/", hotspot_name="TM-4F2A",
            hotspot_password=HOTSPOT_MARK, hotspot_url="http://10.42.0.1/", claimed=False, setup_code=CODE_MARK)
KEYS = {"hostname", "local_url", "hotspot", "claimed", "setup_code", "system_user", "system_password", "device_id",
        "tm_version", "token_set"}


class BrokenStream:
    """A stream whose session has gone: every write raises."""

    def write(self, text):
        raise BrokenPipeError(32, "Broken pipe")

    def flush(self):
        raise BrokenPipeError(32, "Broken pipe")


class World:
    """The seal's surroundings, all of them fakes that record what they were asked, in order, in events."""

    def __init__(self, tmp_path, settings, monkeypatch):
        self.settings = dataclasses.replace(settings, fake=False)
        self.tmp_path = tmp_path
        self.events, self.calls, self.journal = [], [], []
        self.lock_held = False
        self.refused = []
        self.wipe_error = None
        self.left = []
        self.missing = None
        self.faults = []
        self.keys = []
        self.failing = set()  # events whose command answers 1
        self.raising = {}  # step name -> exception it raises
        self.answer = "printed\n"  # typed after the card
        self.typed_before = ""  # typed before the card
        self.token_set = True
        self.read_end = self.write_end = None
        monkeypatch.setattr(command, "ROOT", tmp_path / "root")
        monkeypatch.setattr(command, "geteuid", lambda: 0)
        monkeypatch.setattr(command, "execvp", self.execvp)
        monkeypatch.setattr(command, "run", self.run)
        monkeypatch.setattr(command, "take_lock", self.take_lock)
        monkeypatch.setattr(command, "journal", self.journal.append)
        monkeypatch.setattr(command, "account", lambda name: pwd.struct_passwd(
            (name, "x", 1000, 1000, "", f"/home/{name}", "/bin/bash")))
        monkeypatch.setattr(command, "accounts_list", lambda: [])
        monkeypatch.setattr(command, "wait_for_apps", self.step("wait", lambda *a, **k: self.missing))
        monkeypatch.setattr(facts, "hostname", lambda: HOSTNAME)
        monkeypatch.setattr(refuse, "refusals", self.step("refusals", self.refusals))
        monkeypatch.setattr(wipe, "carry_out", self.step("carry_out", self.carry_out))
        monkeypatch.setattr(wipe, "leftovers", self.step("leftovers", lambda layout: self.left))
        monkeypatch.setattr(wipe, "clear_logs", self.step("clear_logs", lambda layout, run: None))
        monkeypatch.setattr(wipe, "clear_leases", self.step("clear_leases", lambda layout: None))
        self.hotspot_went_down = True
        monkeypatch.setattr(wipe, "hotspot_down", self.step("hotspot_down", self.hotspot_down))
        monkeypatch.setattr(check, "after_start", self.step("check", self.after_start))
        monkeypatch.setattr(accounts, "new_password", lambda: PASSWORD_MARK)
        monkeypatch.setattr(accounts, "remove_login", self.step("remove_login", lambda name, layout, run: None))
        monkeypatch.setattr(accounts, "remove_keys", self.step("remove_keys", lambda layout, homes: 2))
        monkeypatch.setattr(accounts, "key_files", self.step("key_files", lambda layout, homes: self.keys))
        monkeypatch.setattr(accounts, "ssh_off", self.step("ssh_off", lambda run: None))
        monkeypatch.setattr(card_module, "read_card", self.step("card", self.read_card))
        monkeypatch.setattr(command, "drain_input", self.drain_then_answer)
        # The seal reads the unit's files under its root, as Layout.of places them.
        self.token_file = tmp_path / "root" / self.settings.secrets_dir.relative_to("/") / "thingsboard_access_token"
        self.token_file.parent.mkdir(parents=True, exist_ok=True)

    def step(self, name, answer):
        def recorded(*args, **kwargs):
            self.events.append(name)
            if name in self.raising:
                raise self.raising[name]
            return answer(*args, **kwargs)

        return recorded

    def execvp(self, file, argv):
        self.events.append("execvp")
        self.exec_args = (file, list(argv))

    def take_lock(self, path):
        self.events.append("lock")
        self.lock_path = path
        return None if self.lock_held else 99

    def run(self, argv, *, timeout=30, input=None, **options):
        self.calls.append(list(argv))
        name = {"stop": "stop", "start": "start", "poweroff": "poweroff"}.get(argv[1] if len(argv) > 1 else "",
                                                                              argv[0].rsplit("/", 1)[-1])
        self.events.append(name)
        if name == "chpasswd":
            self.chpasswd_input = input
        if name in self.failing:
            return CommandResult(1, "", f"made-up failure {PASSWORD_MARK}", False)
        return CommandResult(0, "", "", False)

    def refusals(self, layout, manifest, settings, **asked):
        self.refusals_asked = asked
        self.layout = layout
        return list(self.refused)

    def carry_out(self, layout, manifest, hostname, run):
        self.hostname_given = hostname
        if self.wipe_error:
            raise self.wipe_error

    def after_start(self, layout, manifest, settings, **asked):
        self.check_asked = asked
        return list(self.faults)

    def read_card(self, settings, claimed=None):
        self.card_claimed = claimed
        return CARD

    def drain_then_answer(self, fd):
        """The real drain, then the person's answer, once the card is about to be shown."""
        drain_input(fd)
        if self.write_end is not None:
            os.write(self.write_end, self.answer.encode())
            os.close(self.write_end)
            self.write_end = None

    def hotspot_down(self, profile, run):
        self.hotspot_profile = profile
        return self.hotspot_went_down

    def manifest_value(self, key):
        return getattr(load_manifest(self.settings.manifest_path), key)

    def seal(self, **options):
        if self.token_set:
            self.token_file.write_text("a-made-up-token\n")
        read_end, self.write_end = os.pipe()
        os.write(self.write_end, self.typed_before.encode())
        self.read_end = read_end
        options.setdefault("name", HOSTNAME)
        options.setdefault("bench_login", "tmdev")
        options.setdefault("in_unit", True)
        try:
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(command, "INPUT_FD", read_end)
                return seal(self.settings, **options)
        finally:
            os.close(read_end)
            if self.write_end is not None:  # the seal stopped before the card
                os.close(self.write_end)
                self.write_end = None


@pytest.fixture
def world(tmp_path, settings, monkeypatch):
    return World(tmp_path, settings, monkeypatch)


FULL = ["lock", "refusals", "stop", "carry_out", "leftovers", "start", "wait", "check", "card", "chpasswd",
        "remove_login", "remove_keys", "key_files", "ssh_off", "clear_logs", "hotspot_down", "clear_leases",
        "poweroff"]
LOGINS = {"chpasswd", "remove_login", "remove_keys", "ssh_off"}


# Outside the unit


def test_without_root_nothing_starts(world, capsys, monkeypatch):
    monkeypatch.setattr(command, "geteuid", lambda: 1000)
    assert world.seal(in_unit=False) == NOT_ROOT
    assert world.events == []
    assert "sudo tm-control seal --name" in capsys.readouterr().err


def test_outside_the_unit_it_starts_itself_as_a_unit_with_the_same_flags(world):
    world.seal(in_unit=False)
    assert world.events == ["execvp"]
    assert world.exec_args == ("systemd-run", [
        "systemd-run", "--unit", "tm-seal", "--description", "Traffic Monitor seal", "--collect", "--quiet", "--wait",
        "--pipe", facts.TM_CONTROL, "seal", "--name", "tm-4f2a", "--bench-login", "tmdev", "--in-unit"])


def test_the_units_description_names_no_login():
    """systemd logs a unit's description as it stops it, which is after the seal cleared the logs, and without one
    the description is the command line, the bench login's name in it."""
    assert command.DESCRIPTION == "Traffic Monitor seal"


def test_outside_the_unit_the_used_unit_switch_is_passed_on_and_a_missing_login_is_left_out(world):
    world.seal(in_unit=False, bench_login=None, used_unit=True)
    assert world.exec_args[1][-4:] == ["--name", "tm-4f2a", "--used-unit", "--in-unit"]


def test_outside_the_unit_a_wrong_name_is_refused_before_the_unit_starts(world, capsys):
    assert world.seal(in_unit=False, name="tm-0000") == REFUSED
    assert world.events == []
    assert refuse.WRONG_NAME in capsys.readouterr().err


def test_a_unit_that_cant_be_started_is_a_refusal(world, monkeypatch):
    def missing(file, argv):
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(command, "execvp", missing)
    assert world.seal(in_unit=False) == REFUSED


# Inside the unit: refusals


def test_a_held_lock_is_a_refusal_and_nothing_stops(world, capsys):
    world.lock_held = True
    assert world.seal() == REFUSED
    assert world.events == ["lock"]
    assert world.lock_path == world.settings.update_dir / "lock"
    assert "An install or update is running on this unit." in capsys.readouterr().err


def test_a_refusal_prints_every_sentence_and_stops_nothing(world, capsys):
    world.refused = ["The first made-up sentence.", "The second made-up sentence."]
    assert world.seal() == REFUSED
    assert world.events == ["lock", "refusals"]
    err = capsys.readouterr().err
    assert "The first made-up sentence." in err and "The second made-up sentence." in err


def test_the_refusals_are_asked_with_the_commands_switches(world):
    world.seal(used_unit=True)
    assert world.refusals_asked["name"] == HOSTNAME
    assert world.refusals_asked["bench_login"] == "tmdev" and world.refusals_asked["used_unit"] is True
    assert world.layout.root == world.tmp_path / "root"
    assert world.layout.system_home == world.tmp_path / "root/home/pi"


def test_a_missing_system_account_is_a_refusal_by_itself(world, capsys, monkeypatch):
    def missing(name):
        raise KeyError(name)

    monkeypatch.setattr(command, "account", missing)
    assert world.seal() == REFUSED
    assert world.events == ["lock"]
    assert "The system account pi" in capsys.readouterr().err


def test_an_error_while_checking_is_a_refusal_named_by_its_class(world, capsys):
    world.raising = {"refusals": PermissionError(13, f"made-up {CODE_MARK}")}
    assert world.seal() == REFUSED
    assert world.events == ["lock", "refusals"]
    err = capsys.readouterr().err
    assert "PermissionError" in err and CODE_MARK not in err


def test_apps_that_wont_stop_are_started_again_and_it_is_a_refusal(world):
    world.failing = {"stop"}
    assert world.seal() == REFUSED
    assert world.events == ["lock", "refusals", "stop", "start"]


# Inside the unit: the order


def test_the_steps_run_in_the_plans_order(world, capsys):
    assert world.seal() == DONE
    assert world.events == FULL
    stop, start, poweroff = (call for call in world.calls if call[1:2] in (["stop"], ["start"], ["poweroff"]))
    assert stop == ["systemctl", "stop", *STOP_UNITS]
    assert start == ["systemctl", "start", *START_UNITS]
    assert poweroff == ["systemctl", "poweroff"]
    assert world.hostname_given == HOSTNAME
    assert world.card_claimed is False


def test_the_check_is_told_the_token_was_set(world):
    world.seal()
    assert world.check_asked["token_was_set"] is True
    world.token_set = False
    world.token_file.unlink()
    world.seal()
    assert world.check_asked["token_was_set"] is False


def test_the_password_goes_to_chpasswd_for_the_system_account(world):
    world.seal()
    assert world.chpasswd_input == f"pi:{PASSWORD_MARK}\n".encode()


def test_a_failed_check_starts_no_password_change_and_prints_no_card(world, capsys):
    world.faults = ["A made-up fault."]
    assert world.seal() == FAILED
    assert world.events == FULL[:FULL.index("check") + 1]
    out, err = capsys.readouterr()
    assert out == "" and "A made-up fault." in err


@pytest.mark.parametrize("where", ["carry_out", "leftovers", "start", "wait"])
def test_a_failure_after_the_apps_stopped_starts_them_again(world, where, capsys):
    if where == "carry_out":
        world.wipe_error = SealError("A made-up step couldn't be done.")
    elif where == "leftovers":
        world.left = ["frigate.storage"]
    elif where == "start":
        world.failing = {"start"}
    else:
        world.missing = "frigate.service"
    assert world.seal() == FAILED
    assert world.events[-1] == "start" or (where == "start" and world.events.count("start") == 2)
    assert "chpasswd" not in world.events and capsys.readouterr().out == ""


def test_an_unexpected_error_after_the_apps_stopped_is_named_by_its_class_only(world, capsys):
    world.wipe_error = OSError(f"[Errno 5] made-up {CODE_MARK}")
    assert world.seal() == FAILED
    err = capsys.readouterr().err
    assert "OSError" in err and CODE_MARK not in err


# The card and the answer


def test_the_card_is_one_json_line_with_the_named_keys(world, capsys):
    world.seal()
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and out.endswith("\n")
    found = json.loads(out)
    assert set(found) == KEYS
    assert found["claimed"] is False
    assert found["setup_code"] == CODE_MARK and found["system_password"] == PASSWORD_MARK
    assert found["hotspot"] == {"name": "TM-4F2A", "password": HOTSPOT_MARK, "url": "http://10.42.0.1/"}
    assert found["system_user"] == "pi" and found["token_set"] is True
    assert found["tm_version"] == world.manifest_value("tm_version")
    assert found["device_id"] == world.manifest_value("device_id")


def test_card_line_holds_exactly_the_cards_values_and_the_five_more():
    line = card_line(CARD, system_user="pi", system_password=PASSWORD_MARK, device_id="tm-0123456789abcdef",
                     tm_version="0.8.0", token_set=False)
    assert json.loads(line) == {"hostname": HOSTNAME, "local_url": f"http://{HOSTNAME}.local/",
                                "hotspot": {"name": "TM-4F2A", "password": HOTSPOT_MARK, "url": "http://10.42.0.1/"},
                                "claimed": False, "setup_code": CODE_MARK, "system_user": "pi",
                                "system_password": PASSWORD_MARK, "device_id": "tm-0123456789abcdef",
                                "tm_version": "0.8.0", "token_set": False}
    assert line.endswith("\n") and line.count("\n") == 1


@pytest.mark.parametrize("answer, final", [("printed\n", True), ("  printed \n", True), ("no\n", False),
                                           ("PRINTED\n", False), ("", False)])
def test_only_the_word_printed_lets_the_last_step_run(world, answer, final):
    world.answer = answer
    assert world.seal() == (DONE if final else STOPPED)
    assert ("remove_login" in world.events) is final
    assert ("poweroff" in world.events) is final


def test_no_answer_in_fifteen_minutes_stops_before_the_last_step(world, monkeypatch, capsys):
    assert ANSWER_SECONDS == 900 and ANSWER == "printed"
    read_end, write_end = os.pipe()  # an input that stays open and says nothing
    monkeypatch.setattr(command, "ANSWER_SECONDS", 0.2)
    try:
        monkeypatch.setattr(command, "INPUT_FD", read_end)
        assert seal(world.settings, name=HOSTNAME, bench_login="tmdev", in_unit=True) == STOPPED
    finally:
        os.close(read_end)
        os.close(write_end)
    assert not {"remove_login", "ssh_off", "poweroff"} & set(world.events)
    assert "every login and SSH are as they were" in capsys.readouterr().err


def test_a_closed_session_is_no_answer_and_nothing_final_happens(world, monkeypatch):
    read_end, write_end = os.pipe()
    os.close(write_end)
    os.close(read_end)  # a descriptor that is gone: the read raises OSError
    monkeypatch.setattr(command, "INPUT_FD", read_end)
    assert seal(world.settings, name=HOSTNAME, bench_login="tmdev", in_unit=True) == STOPPED
    assert not {"remove_login", "ssh_off", "poweroff"} & set(world.events)


def test_a_line_that_cant_be_written_doesnt_stop_the_seal(world, monkeypatch):
    monkeypatch.setattr(sys, "stderr", BrokenStream())
    assert world.seal() == DONE
    assert world.events == FULL


def test_a_card_that_cant_be_written_is_no_answer(world, monkeypatch):
    monkeypatch.setattr(sys, "stdout", BrokenStream())
    world.answer = ""
    assert world.seal() == STOPPED


def test_the_seal_waits_at_a_prompt_on_its_own_line(world, monkeypatch, capsys):
    """At a terminal the cursor waits after the prompt, and the person's Enter ends the line."""
    monkeypatch.setattr(command, "isatty", lambda fd: True)
    assert world.seal() == DONE
    err = capsys.readouterr().err
    assert PROMPT.startswith("\n") and not PROMPT.endswith("\n") and "printed" in PROMPT
    assert PROMPT + "seal: Setting the system password." in err


def test_before_the_prompt_the_seal_says_what_printed_will_do(world, capsys):
    """A person answering should know the unit powers down, and that an SSH session to it ends."""
    world.seal()
    err = capsys.readouterr().err
    assert f"seal: {AFTER_PRINTED}\n" + PROMPT in err  # a blank line sets the question apart
    for words in ("system password", "SSH off", "hotspot", "powers the unit down", "session"):
        assert words in AFTER_PRINTED


def test_the_seal_says_the_unit_stays_off_and_doesnt_restart(world, capsys):
    """Before the answer and as it powers down: the unit halts, and someone has to power it on again."""
    assert "does not restart" in AFTER_PRINTED and "power it on" in AFTER_PRINTED
    assert world.seal() == DONE
    last = capsys.readouterr().err.rstrip("\n").rsplit("\n", 1)[-1]
    assert last.startswith("seal: ") and "stays off" in last and "power it on" in last


def test_without_a_terminal_the_prompt_ends_its_own_line(world, capsys):
    """Nothing echoes an answer that comes down a pipe, so the seal ends the prompt's line itself."""
    world.answer = "no\n"
    assert world.seal() == STOPPED
    assert PROMPT + "\nseal: Stopped before its last step" in capsys.readouterr().err


def test_no_answer_at_a_terminal_ends_the_prompts_line_before_the_stop(world, monkeypatch, capsys):
    monkeypatch.setattr(command, "isatty", lambda fd: True)
    world.answer = ""
    assert world.seal() == STOPPED
    assert PROMPT + "\nseal: Stopped before its last step" in capsys.readouterr().err


def test_a_line_typed_before_the_card_is_not_the_answer(world):
    world.typed_before, world.answer = "printed\n", ""
    assert world.seal() == STOPPED
    assert not LOGINS & set(world.events)


def test_draining_stops_at_the_end_of_the_input():
    read_end, write_end = os.pipe()
    try:
        os.write(write_end, b"printed\nmore\n")
        drain_input(read_end)  # the input stays open: it returns once nothing is waiting
        os.write(write_end, b"after\n")
        assert os.read(read_end, 64) == b"after\n"
        os.write(write_end, b"printed\n")
        os.close(write_end)
        write_end = None
        drain_input(read_end)  # the end of the input: it returns rather than reading for ever
        assert os.read(read_end, 64) == b""
    finally:
        os.close(read_end)
        if write_end is not None:
            os.close(write_end)


def test_a_run_after_a_stop_at_the_answer_goes_the_whole_way(world):
    world.answer = ""
    assert world.seal() == STOPPED
    world.events.clear()
    world.answer = "printed\n"
    assert world.seal() == DONE
    assert world.events == FULL


# The last step


@pytest.mark.parametrize("how", ["no", "none", "a read that raises"])
def test_nothing_about_logins_changes_before_the_answer(world, monkeypatch, how):
    if how == "a read that raises":
        read_end, write_end = os.pipe()
        os.close(write_end)
        os.close(read_end)
        monkeypatch.setattr(command, "INPUT_FD", read_end)
        assert seal(world.settings, name=HOSTNAME, bench_login="tmdev", in_unit=True) == STOPPED
    else:
        world.answer = "no\n" if how == "no" else ""
        assert world.seal() == STOPPED
    assert not LOGINS & set(world.events)
    assert not any(word in call for call in world.calls for word in ("userdel", "disable"))


def test_the_last_step_sets_the_password_then_removes_the_login_the_keys_and_ssh(world):
    assert world.seal() == DONE
    assert world.events[world.events.index("card"):] == FULL[FULL.index("card"):]
    assert FULL[FULL.index("card"):] == ["card", "chpasswd", "remove_login", "remove_keys", "key_files", "ssh_off",
                                         "clear_logs", "hotspot_down", "clear_leases", "poweroff"]


def test_the_leases_are_cleared_again_in_the_last_step(world):
    assert world.seal() == DONE
    assert world.events.index("clear_leases") > world.events.index("ssh_off")
    assert world.events[-3:] == ["hotspot_down", "clear_leases", "poweroff"]
    assert world.hotspot_profile == world.manifest_value("network").hotspot_profile


def test_a_hotspot_that_wont_go_down_is_said_and_the_unit_still_powers_down(world, capsys):
    world.hotspot_went_down = False
    assert world.seal() == DONE
    assert world.events[-2:] == ["clear_leases", "poweroff"]
    assert "hotspot didn't go down" in capsys.readouterr().err


def test_a_key_file_left_at_the_last_step_keeps_the_unit_up(world, capsys):
    world.keys = [world.tmp_path / "root/home/pi/.ssh/authorized_keys"]
    assert world.seal() == FAILED
    assert "poweroff" not in world.events and "ssh_off" not in world.events
    assert any("seal:" in line for line in world.journal)


@pytest.mark.parametrize("step", ["remove_login", "ssh_off", "clear_logs"])
def test_a_failure_in_the_last_step_is_said_to_the_journal_and_the_unit_stays_up(world, step):
    world.raising = {step: SealError("A made-up step couldn't be done.")}
    assert world.seal() == FAILED
    assert "poweroff" not in world.events
    assert any("A made-up step couldn't be done." in line for line in world.journal)


def test_a_poweroff_systemd_refuses_is_a_failure(world):
    world.failing = {"poweroff"}
    assert world.seal() == FAILED


def test_without_a_bench_login_the_last_step_removes_no_account(world):
    assert world.seal(bench_login=None) == DONE
    assert "remove_login" not in world.events


# No value from the card in a line meant for a person


def test_no_progress_line_or_error_holds_a_value_from_the_card(world, capsys, monkeypatch):
    texts = []
    scenarios = [
        {}, {"answer": ""}, {"answer": "no\n"}, {"refused": ["A made-up refusal."]}, {"faults": ["A made-up fault."]},
        {"failing": {"chpasswd"}}, {"failing": {"poweroff"}}, {"keys": [Path("/made-up")]},
        {"raising": {"clear_logs": OSError(f"made-up {PASSWORD_MARK} {CODE_MARK} {HOTSPOT_MARK}")}},
        {"raising": {"card": RuntimeError(f"made-up {CODE_MARK}")}},
    ]
    for scenario in scenarios:
        fresh = World(world.tmp_path / f"s{len(texts)}", world.settings, monkeypatch)
        for key, value in scenario.items():
            setattr(fresh, key, value)
        try:
            fresh.seal()
        except Exception as error:  # noqa: BLE001 - an exception's text is a line a person may read too
            texts.append(f"{type(error).__name__}: {error}")
        out, err = capsys.readouterr()
        texts += [err, *fresh.journal]
    for text in texts:
        for mark in MARKS:
            assert mark not in text


def test_a_failed_chpasswd_keeps_the_unit_up_and_removes_no_login(world, capsys):
    world.failing = {"chpasswd"}
    assert world.seal() == FAILED
    assert not {"remove_login", "remove_keys", "ssh_off", "poweroff"} & set(world.events)
    assert "The unit stays up." in capsys.readouterr().err


# The parts


def test_the_lock_is_taken_once_and_refused_to_a_second_taker(tmp_path):
    path = tmp_path / "update" / "lock"
    first = take_lock(path)
    try:
        assert first is not None
        assert take_lock(path) is None
    finally:
        os.close(first)
    assert path.is_file() and path.stat().st_size == 0
    second = take_lock(path)
    assert second is not None
    os.close(second)


def test_the_lock_is_never_taken_through_a_link(tmp_path):
    (tmp_path / "elsewhere").write_text("")
    (tmp_path / "update").mkdir()
    (tmp_path / "update" / "lock").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(OSError):
        take_lock(tmp_path / "update" / "lock")


def test_wait_for_answer_reads_one_line(tmp_path):
    for answer, expected in (("printed\n", True), ("printed", True), ("print\n", False), ("x" * 300, False)):
        read_end, write_end = os.pipe()
        os.write(write_end, answer.encode())
        os.close(write_end)
        try:
            assert wait_for_answer(read_end, 1.0) is expected, answer
        finally:
            os.close(read_end)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def active(*inactive):
    def run(argv, **options):
        return CommandResult(0 if argv[-1] not in inactive else 3,
                             "inactive\n" if argv[-1] in inactive else "active\n", "", False)

    return run


def test_wait_for_apps_passes_when_every_unit_is_active_and_both_apps_answer(settings, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(command, "clock", clock)
    monkeypatch.setattr(command, "sleep", clock.sleep)
    monkeypatch.setattr(command, "health_status", lambda port: 200)
    monkeypatch.setattr(command, "node_red_answers", lambda settings: True)
    monkeypatch.setattr(facts, "detection_on", lambda: False)
    assert wait_for_apps(settings, active()) is None
    assert clock.now == 0.0


@pytest.mark.parametrize("missing, expected", [
    ("unit", "frigate.service"), ("health", "the control app"), ("node-red", "Node-RED"), ("frigate", "Frigate"),
])
def test_wait_for_apps_names_what_is_still_missing_at_the_limit(settings, monkeypatch, missing, expected):
    clock = Clock()
    monkeypatch.setattr(command, "clock", clock)
    monkeypatch.setattr(command, "sleep", clock.sleep)
    monkeypatch.setattr(command, "health_status", lambda port: 503 if missing == "health" else 200)
    monkeypatch.setattr(command, "node_red_answers", lambda settings: missing != "node-red")
    monkeypatch.setattr(facts, "detection_on", lambda: None if missing == "frigate" else False)
    run = active("frigate.service") if missing == "unit" else active()
    found = wait_for_apps(settings, run, limit=20.0, every=5.0)
    assert found is not None and expected in found
    assert clock.now == 20.0


def test_wait_for_apps_asks_tm_control_and_the_units_an_update_waits_for(settings, monkeypatch):
    asked = []
    monkeypatch.setattr(command, "health_status", lambda port: 200)
    monkeypatch.setattr(command, "node_red_answers", lambda settings: True)
    monkeypatch.setattr(facts, "detection_on", lambda: False)
    wait_for_apps(settings, lambda argv, **options: asked.append(argv[-1]) or active()(argv))
    assert asked == ["tm-control.service", *APP_UNITS]
