"""The seal's check of its own work, after the apps start again. Every account, value, and network here is made up."""

import dataclasses
import json
from pathlib import Path

import pytest

from tm_control.adapters import network
from tm_control.adapters.command import CommandResult
from tm_control.core.manifest import load_manifest
from tm_control.core.settings import Settings
from tm_control.seal import check, facts
from tm_control.seal.check import after_start
from tm_control.seal.facts import StateFacts
from tm_control.seal.stores import Layout
from tm_control.seal.wipe import USER_DATA

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TOKEN = "a-made-up-access-token"
KEY_VALUE = "a-made-up-frigate-plus-key"
HOTSPOT_PASSWORD = "HSPW-MADE-UP7"
HASH = "$y$j9T$made-up-hash"
KEY_LINE = "ssh-ed25519 AAAAmade-up-key bench"
SHADOW = f"root:*:20000:0:99999:7:::\npi:{HASH}:20000:0:99999:7:::\ntmdev:!:20000:0:99999:7:::\n" \
         "tmadmin:!*:20000::::::\n"
UNCLAIMED = StateFacts(claimed=False, users=0, places=0, located_places=0, sharing_granted=False,
                       setup_code_stored=True)


class Sealed:
    """A unit as the seal leaves it before the card: every check passes."""

    def __init__(self, tmp_path, monkeypatch):
        self.manifest = load_manifest(FIXTURES / "manifest.json")
        self.settings = Settings.from_env({})
        self.layout = Layout.of(self.settings, self.manifest, Path("/home/pi"), root=tmp_path / "root")
        root = self.layout.root
        self._file(self.layout.setup_code_file, "ABCD-EFGH\n", 0o600)
        for name in ("frigate_plus_api_key", "plate_recognizer_token", "plate_recognizer_license_key"):
            self._file(self.layout.secrets_dir / name, "")
        self._file(self.layout.secrets_dir / "thingsboard_access_token", TOKEN + "\n", 0o640)
        self._file(self.layout.secrets_dir / "hotspot_password", HOTSPOT_PASSWORD + "\n", 0o640)
        self.config = self.layout.codedir / "node-red-tm/config/config.yml"
        self._file(self.config, "thingsboard:\n    enabled: false\n")
        self._file(self.layout.boot_dir / "user-data", USER_DATA.format(hostname="tm-4f2a"))
        self._file(root / "etc/shadow", SHADOW, 0o640)
        self._file(root / "home/tmdev/.ssh/authorized_keys", KEY_LINE + "\n")
        (root / "home/pi").mkdir(parents=True)
        self.state = UNCLAIMED
        self.span = {"event_count": 0, "first_event": None, "last_event": None}
        self.saved = []
        self.hotspot = network.Hotspot(True, "TM-4F2A", "wpa-psk", False)
        self.detection = False
        monkeypatch.setattr(facts, "event_span", lambda settings: self.span)
        monkeypatch.setattr(facts, "detection_on", lambda: self.detection)
        self.safe_mode = False
        monkeypatch.setattr(facts, "frigate_safe_mode", lambda: self.safe_mode)
        monkeypatch.setattr(network, "saved_wifi", lambda: self.saved)
        monkeypatch.setattr(network, "hotspot", lambda profile: self.hotspot if profile == "tm-hotspot" else None)

    @staticmethod
    def _file(path, text, mode=0o644):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(mode)

    def run(self, argv, **options):
        if argv == [facts.TM_CONTROL, "seal-facts"] and self.state is not None:
            return CommandResult(0, json.dumps(dataclasses.asdict(self.state)) + "\n", "", False)
        return CommandResult(1, "", "", False)

    def asked(self, **changes):
        return {"layout": self.layout, "manifest": self.manifest, "settings": self.settings, "token_was_set": True,
                "run": self.run, **changes}


@pytest.fixture
def sealed(tmp_path, monkeypatch):
    return Sealed(tmp_path, monkeypatch)


def test_a_sealed_unit_passes_the_check(sealed):
    assert after_start(**sealed.asked()) == []


def test_a_unit_without_the_access_token_passes_when_it_had_none(sealed):
    (sealed.layout.secrets_dir / "thingsboard_access_token").write_text("")
    assert after_start(**sealed.asked(token_was_set=False)) == []


def fault(sealed, name):
    root = sealed.layout.root
    if name == "claimed":
        sealed.state = dataclasses.replace(UNCLAIMED, claimed=True)
    elif name == "no code stored":
        sealed.state = dataclasses.replace(UNCLAIMED, setup_code_stored=False)
    elif name == "no code file":
        sealed.layout.setup_code_file.unlink()
    elif name == "an account":
        sealed.state = dataclasses.replace(UNCLAIMED, users=1)
    elif name == "a place":
        sealed.state = dataclasses.replace(UNCLAIMED, places=1)
    elif name == "an event":
        sealed.span = {"event_count": 3, "first_event": 1.0, "last_event": 2.0}
    elif name == "a network":
        sealed.saved = [network.SavedWifi("uuid-home", "home", "home", True, 0, 0, False)]
    elif name == "no hotspot":
        sealed.hotspot = False
    elif name == "token gone":
        (sealed.layout.secrets_dir / "thingsboard_access_token").write_text("")
    elif name == "a key set":
        (sealed.layout.secrets_dir / "frigate_plus_api_key").write_text(KEY_VALUE)
    elif name == "upload on":
        sealed.config.write_text("thingsboard:\n    enabled: true\n")
    elif name == "a grant":
        sealed.state = dataclasses.replace(UNCLAIMED, sharing_granted=True)
    elif name == "detection on":
        sealed.detection = True
    elif name == "safe mode":
        sealed.safe_mode = True
    elif name == "no hotspot password":
        (sealed.layout.secrets_dir / "hotspot_password").unlink()
    elif name == "user-data":
        (sealed.layout.boot_dir / "user-data").write_text(f"#cloud-config\nusers:\n  - passwd: {HASH}\n")
    elif name == "network-config":
        (sealed.layout.boot_dir / "network-config").write_text("# only comments\n")
    elif name == "a second password":
        (root / "etc/shadow").write_text(SHADOW.replace("tmdev:!:", f"tmdev:{HASH}:"))
    elif name == "an empty password":
        (root / "etc/shadow").write_text(SHADOW.replace("tmadmin:!*:", "tmadmin::"))
    else:
        raise AssertionError(name)


FAULTS = ["claimed", "no code stored", "no code file", "an account", "a place", "an event", "a network", "no hotspot",
          "token gone", "a key set", "upload on", "a grant", "detection on", "user-data", "network-config",
          "a second password", "an empty password", "safe mode", "no hotspot password"]


@pytest.mark.parametrize("name", FAULTS)
def test_each_fault_is_one_sentence_and_names_no_value(sealed, name):
    fault(sealed, name)
    [sentence] = after_start(**sealed.asked())
    for value in (TOKEN, KEY_VALUE, HASH, KEY_LINE, "AAAAmade-up-key", "ABCD-EFGH", HOTSPOT_PASSWORD):
        assert value not in sentence


def test_the_faults_say_different_things(sealed, tmp_path, monkeypatch):
    sentences = set()
    for name in FAULTS:
        unit = Sealed(tmp_path / name.replace(" ", "-"), monkeypatch)
        fault(unit, name)
        sentences.update(after_start(**unit.asked()))
    assert len(sentences) == len(FAULTS)


def test_every_fault_comes_back_at_once(sealed):
    fault(sealed, "an event")
    fault(sealed, "a second password")
    fault(sealed, "detection on")
    assert len(after_start(**sealed.asked())) == 3


def test_a_silent_frigate_fails_the_check(sealed):
    sealed.detection = None
    assert after_start(**sealed.asked()) == [check.FRIGATE_SILENT]


@pytest.mark.parametrize("silence", ["state", "node-red", "wifi", "hotspot", "file", "shadow"])
def test_a_question_nothing_answers_is_a_failure(sealed, silence):
    if silence == "state":
        sealed.state = None
    elif silence == "node-red":
        sealed.span = None
    elif silence == "wifi":
        sealed.saved = None
    elif silence == "hotspot":
        sealed.hotspot = None
    elif silence == "file":
        sealed.config.write_text("thingsboard: [unclosed\n")
    else:
        (sealed.layout.root / "etc/shadow").unlink()
    [sentence] = after_start(**sealed.asked())
    assert sentence


@pytest.mark.parametrize("password", ["", None])
def test_a_hotspot_without_security_needs_no_stored_password(sealed, password):
    sealed.hotspot = network.Hotspot(True, "TM-4F2A", "", False)
    if password is None:
        (sealed.layout.secrets_dir / "hotspot_password").unlink()
    else:
        (sealed.layout.secrets_dir / "hotspot_password").write_text(password)
    assert after_start(**sealed.asked()) == []


def test_key_files_are_left_to_the_last_step(sealed):
    """The keys go after the answer, so the check passes over every authorized_keys file."""
    root = sealed.layout.root
    (root / "home/pi/.ssh").mkdir()
    (root / "home/pi/.ssh/authorized_keys").write_text(KEY_LINE + "\n")
    assert after_start(**sealed.asked()) == []
