"""The system password, the bench login, and SSH. Every account, password, and file here is made up; nothing runs a
real command."""

import re
import stat
import pytest

from tm_control.adapters.command import CommandResult
from tm_control.core.auth import SetupCode
from tm_control.seal import SealError, accounts
from tm_control.seal.accounts import (
    empty_passwords,
    key_files,
    new_password,
    remove_keys,
    remove_login,
    set_password,
    ssh_off,
    working_passwords,
)
from tm_control.seal.stores import Layout

PASSWORD = "ABCD-EFGH-JKLM"
CLOUD_INIT_RULES = ("# Created by cloud-init v. 25.2 on a made-up day\n\n# User rules for tmdev\n"
                    "tmdev ALL=(ALL) NOPASSWD:ALL\n")
README = "#\n# Files in this directory are read by sudo.\n#\n"


class Commands:
    """Records each command and answers from a table of argv prefixes; anything else succeeds with no output."""

    def __init__(self, answers=None):
        self.calls, self.inputs = [], []
        self.answers = dict(answers or {})

    def run(self, argv, *, timeout=30, input=None, **options):
        self.calls.append(list(argv))
        if input is not None:
            self.inputs.append(input)
        for prefix, answer in self.answers.items():
            if tuple(argv[:len(prefix)]) == prefix:
                return answer.pop(0) if isinstance(answer, list) else answer
        return CommandResult(0, "", "", False)


def done(status=0, out="", err=""):
    return CommandResult(status, out, err, False)


@pytest.fixture
def layout(tmp_path):
    root = tmp_path / "root"
    sudoers = root / "etc/sudoers.d"
    sudoers.mkdir(parents=True)
    for name, text in (("90-cloud-init-users", CLOUD_INIT_RULES), ("README", README)):
        (sudoers / name).write_text(text)
        (sudoers / name).chmod(0o440)
    return Layout(root=root, codedir=root / "opt/traffic-monitor", state_dir=root / "var/lib/tm-control",
                  etc_dir=root / "etc/traffic-monitor", secrets_dir=root / "etc/traffic-monitor/secrets",
                  setup_code_file=root / "etc/traffic-monitor/setup-code",
                  as_installed_dir=root / "etc/traffic-monitor/as-installed",
                  update_dir=root / "var/lib/traffic-monitor/update", boot_dir=root / "boot/firmware",
                  system_home=root / "home/pi")


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(accounts, "pause", lambda seconds: None)


# The system password


def test_a_new_password_is_three_groups_of_four_from_the_codes_alphabet():
    letters = re.escape(SetupCode.ALPHABET)
    first, second = new_password(), new_password()
    assert re.fullmatch(rf"[{letters}]{{4}}-[{letters}]{{4}}-[{letters}]{{4}}", first)
    assert first != second


def test_the_password_goes_to_chpasswd_on_stdin_and_never_as_an_argument():
    commands = Commands()
    set_password("pi", PASSWORD, commands.run)
    assert commands.calls == [["/usr/sbin/chpasswd"]]
    assert commands.inputs == [f"pi:{PASSWORD}\n".encode("ascii")]


def test_a_failed_chpasswd_raises_without_the_password_in_its_text():
    commands = Commands({("/usr/sbin/chpasswd",): done(1, PASSWORD, f"chpasswd: line 1: {PASSWORD}")})
    with pytest.raises(SealError) as raised:
        set_password("pi", PASSWORD, commands.run)
    assert PASSWORD not in str(raised.value) and PASSWORD not in repr(raised.value)


@pytest.mark.parametrize("user", ["pi:root", "pi\nroot", "", "root"])
def test_a_name_chpasswd_would_misread_or_root_is_refused(user):
    commands = Commands()
    with pytest.raises(SealError):
        set_password(user, PASSWORD, commands.run)
    assert commands.calls == []


SHADOW = """\
root:*:20000:0:99999:7:::
daemon:*:20000:0:99999:7:::
pi:$y$j9T$made-up$made-up:20000:0:99999:7:::
tmdev:!:20000:0:99999:7:::
tmadmin:!*:20000::::::
old:!$6$made-up$made-up:20000:0:99999:7:::
open::20000:0:99999:7:::
broken
"""


def test_working_passwords_reads_locked_and_empty_fields_as_none():
    assert working_passwords(SHADOW) == ["pi"]


def test_an_empty_password_field_is_named_as_one():
    assert empty_passwords(SHADOW) == ["open"]


def test_key_files_finds_roots_and_each_homes_and_nothing_that_isnt_there(layout):
    for home in ("root", "home/pi", "home/tmdev"):
        (layout.root / home / ".ssh").mkdir(parents=True)
    (layout.root / "root/.ssh/authorized_keys").write_text("ssh-ed25519 made-up\n")
    (layout.root / "home/pi/.ssh/authorized_keys2").write_text("ssh-ed25519 made-up\n")
    (layout.root / "home/tmdev/.ssh/known_hosts").write_text("made-up\n")
    found = key_files(layout, [layout.root / "home/pi", layout.root / "home/tmdev", layout.root / "home/nobody"])
    assert found == [layout.root / "root/.ssh/authorized_keys", layout.root / "home/pi/.ssh/authorized_keys2"]


def test_removing_keys_takes_every_key_file_and_no_target(layout, tmp_path):
    target = tmp_path / "outside/keys"
    target.parent.mkdir()
    target.write_text("ssh-ed25519 made-up\n")
    for home in ("root", "home/pi", "home/tmdev"):
        (layout.root / home / ".ssh").mkdir(parents=True)
    (layout.root / "root/.ssh/authorized_keys").write_text("ssh-ed25519 made-up\n")
    (layout.root / "home/pi/.ssh/authorized_keys").write_text("ssh-ed25519 made-up\n")
    (layout.root / "home/pi/.ssh/authorized_keys2").write_text("ssh-ed25519 made-up\n")
    (layout.root / "home/tmdev/.ssh/authorized_keys").symlink_to(target)
    (layout.root / "home/tmdev/.ssh/known_hosts").write_text("made-up\n")
    homes = [layout.root / "home/pi", layout.root / "home/tmdev", layout.root / "home/nobody"]
    assert remove_keys(layout, homes) == 4
    assert key_files(layout, homes) == []
    assert target.read_text() == "ssh-ed25519 made-up\n"
    assert (layout.root / "home/tmdev/.ssh/known_hosts").exists()
    assert remove_keys(layout, homes) == 0


def test_removing_keys_never_goes_through_a_linked_ssh_folder(layout, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "authorized_keys").write_text("ssh-ed25519 made-up\n")
    (layout.root / "home/pi").mkdir(parents=True)
    (layout.root / "home/pi/.ssh").symlink_to(outside)
    with pytest.raises(SealError):
        remove_keys(layout, [layout.root / "home/pi"])
    assert (outside / "authorized_keys").exists()


# The bench login


def test_removing_a_login_takes_its_rule_its_sessions_and_its_home(layout):
    commands = Commands()
    remove_login("tmdev", layout, commands.run)
    assert commands.calls == [["visudo", "-c"], ["loginctl", "terminate-user", "tmdev"],
                              ["pkill", "-KILL", "-u", "tmdev"], ["userdel", "-r", "tmdev"]]
    sudoers = layout.root / "etc/sudoers.d"
    assert sorted(path.name for path in sudoers.iterdir()) == ["README"]
    assert (sudoers / "README").read_text() == README


def test_a_rules_file_with_another_accounts_line_keeps_that_line(layout):
    rules = layout.root / "etc/sudoers.d/90-cloud-init-users"
    rules.chmod(0o640)
    rules.write_text("# made-up\ntmdev ALL=(ALL) NOPASSWD:ALL\nother ALL=(ALL) ALL\ntmdevx ALL=(ALL) ALL\n"
                     "  tmdev ALL=(ALL) ALL\n#include /etc/made-up\n")
    rules.chmod(0o440)
    remove_login("tmdev", layout, Commands().run)
    assert rules.read_text() == "# made-up\nother ALL=(ALL) ALL\ntmdevx ALL=(ALL) ALL\n#include /etc/made-up\n"
    assert stat.S_IMODE(rules.stat().st_mode) == 0o440


def test_a_rules_file_left_with_only_an_include_is_kept(layout):
    rules = layout.root / "etc/sudoers.d/90-cloud-init-users"
    rules.chmod(0o640)
    rules.write_text("tmdev ALL=(ALL) NOPASSWD:ALL\n@includedir /etc/made-up\n")
    remove_login("tmdev", layout, Commands().run)
    assert rules.read_text() == "@includedir /etc/made-up\n"


def test_a_rules_file_that_is_a_link_is_left_alone(layout, tmp_path):
    target = tmp_path / "elsewhere"
    target.write_text("tmdev ALL=(ALL) NOPASSWD:ALL\n")
    (layout.root / "etc/sudoers.d/91-linked").symlink_to(target)
    remove_login("tmdev", layout, Commands().run)
    assert target.read_text() == "tmdev ALL=(ALL) NOPASSWD:ALL\n"


def test_a_login_that_is_already_gone_is_a_pass(layout):
    (layout.root / "etc/sudoers.d/90-cloud-init-users").unlink()
    commands = Commands({("loginctl",): done(1), ("pkill",): done(1), ("userdel",): done(6)})
    remove_login("tmdev", layout, commands.run)
    assert commands.calls[-1] == ["userdel", "-r", "tmdev"]


def test_a_login_still_running_is_ended_again_and_removed(layout):
    commands = Commands({("userdel",): [done(8), done(0)]})
    remove_login("tmdev", layout, commands.run)
    assert commands.calls[-3:] == [["userdel", "-r", "tmdev"], ["pkill", "-KILL", "-u", "tmdev"],
                                   ["userdel", "-r", "tmdev"]]


@pytest.mark.parametrize("failure", [("visudo",), ("userdel",)])
def test_a_failed_check_or_removal_raises(layout, failure):
    with pytest.raises(SealError):
        remove_login("tmdev", layout, Commands({failure: done(1)}).run)


@pytest.mark.parametrize("name", ["root", "", "tm dev", "../tmdev", "tmdev\nroot", "-r"])
def test_a_name_that_isnt_an_account_name_or_is_root_is_refused(layout, name):
    commands = Commands()
    with pytest.raises(SealError):
        remove_login(name, layout, commands.run)
    assert commands.calls == []
    assert (layout.root / "etc/sudoers.d/90-cloud-init-users").read_text() == CLOUD_INIT_RULES


# SSH


def ssh_answers(load="loaded", active="inactive\ninactive\n", enabled="disabled\ndisabled\n"):
    return {("systemctl", "show"): done(0, f"{load}\n"), ("systemctl", "is-active"): done(3, active),
            ("systemctl", "is-enabled"): done(1, enabled)}


def test_ssh_off_disables_the_service_and_a_loaded_socket():
    commands = Commands(ssh_answers())
    ssh_off(commands.run)
    assert commands.calls == [["systemctl", "disable", "--now", "ssh.service"],
                              ["systemctl", "show", "--property=LoadState", "--value", "ssh.socket"],
                              ["systemctl", "disable", "--now", "ssh.socket"],
                              ["systemctl", "is-active", "ssh.service", "ssh.socket"],
                              ["systemctl", "is-enabled", "ssh.service", "ssh.socket"]]


def test_ssh_off_leaves_a_socket_that_isnt_loaded():
    commands = Commands(ssh_answers(load="not-found", active="inactive\n", enabled="disabled\n"))
    ssh_off(commands.run)
    assert ["systemctl", "disable", "--now", "ssh.socket"] not in commands.calls
    assert commands.calls[-2:] == [["systemctl", "is-active", "ssh.service"],
                                   ["systemctl", "is-enabled", "ssh.service"]]


@pytest.mark.parametrize("answers", [
    {"enabled": "enabled\ndisabled\n"},
    {"enabled": "disabled\nenabled\n"},
    {"active": "active\ninactive\n"},
    {"active": "inactive\nactivating\n"},
    {"enabled": "disabled\n"},
], ids=["service-enabled", "socket-enabled", "service-active", "socket-starting", "an-answer-missing"])
def test_ssh_that_is_still_enabled_after_the_call_raises(answers):
    with pytest.raises(SealError):
        ssh_off(Commands(ssh_answers(**answers)).run)


def test_a_failed_disable_raises():
    commands = Commands({**ssh_answers(), ("systemctl", "disable"): done(1)})
    with pytest.raises(SealError):
        ssh_off(commands.run)
