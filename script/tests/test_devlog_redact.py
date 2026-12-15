"""script/devpi/devlog.py: what the run log hides, and the one lock remote installs share.

Every value here is made up. HOME points at a temporary folder for the lock's tests.
"""

import importlib.machinery
import importlib.util
import sys
from pathlib import Path

import pytest

DEVPI = Path(__file__).resolve().parents[1] / "devpi"


def load(path, name):
    """A module by its path, with no bytecode left beside it."""
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    was, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = was
    return module


devlog = load(DEVPI / "devlog.py", "devlog_for_redact")


@pytest.mark.parametrize("text", ['"setup_code": "ABCD-EFGH"', "setup-code=ABCD-EFGH", "SETUP_CODE: ABCD-EFGH",
                                  "and enter the setup code ABCD-EFGH to create the administrator account."])
def test_a_setup_code_is_hidden(text):
    assert "ABCD-EFGH" not in devlog.redact(text) and "<redacted>" in devlog.redact(text)


def test_other_text_about_setup_is_left_alone():
    for text in ("the setup code works once", "tmsetup.log", "run sudo tm-control card on it"):
        assert devlog.redact(text) == text


def test_what_was_hidden_before_still_is_and_what_was_shown_still_shows():
    hidden = ['FRIGATE_MQTT_PASSWORD=hunter22', '"access_token": "abc123"', "Authorization: Bearer abc123",
              "mqtt://user:hunter22@host", '"system_password": "ABCD-EFGH-JKLM"']
    shown = ["ansible_ssh_private_key_file: /home/you/.ssh/tm_dev", "keyboard: us", "X-Cache-Bypass: 1",
             "tmsetup_codedir: /opt/traffic-monitor", "-a e tmsetup_installing_user=owner"]
    assert all("<redacted>" in devlog.redact(text) for text in hidden)
    assert all(devlog.redact(text) == text for text in shown)


def test_a_second_remote_install_is_refused_while_one_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    with devlog.remote_install_lock():
        assert (tmp_path / ".tmsetup" / "remote-install.lock").exists()
        with pytest.raises(devlog.DevPiError, match="another remote install"):
            with devlog.remote_install_lock():
                pass
    with devlog.remote_install_lock():  # free again once the first has ended
        pass
