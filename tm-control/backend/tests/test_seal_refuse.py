"""What the seal refuses, before it changes anything. Every account, name, and secret here is made up."""

import dataclasses
import json
import pwd
from pathlib import Path

import pytest

from tm_control.adapters import network
from tm_control.adapters.command import CommandResult
from tm_control.core.manifest import load_manifest
from tm_control.seal import facts, refuse
from tm_control.seal.facts import StateFacts
from tm_control.seal.refuse import refusals, signs_of_use
from tm_control.seal.stores import FRIGATE_COPY, NODE_RED_COPY, Layout

FIXTURES = Path(__file__).resolve().parent / "fixtures"
HOSTNAME = "tm-4f2a"
SECRET_VALUE = "a-made-up-frigate-plus-key-value"
FRESH = StateFacts(claimed=True, users=1, places=1, located_places=0, sharing_granted=False, setup_code_stored=False)
DAY = 86400
HASH = "$y$j9T$made-up-hash"
SHADOW = f"root:*:20000:0:99999:7:::\npi:{HASH}:20000:0:99999:7:::\ntmdev:!:20000:0:99999:7:::\n" \
         "tmadmin:!*:20000::::::\n"


def account(name, uid):
    return pwd.struct_passwd((name, "x", uid, uid, "", f"/home/{name}", "/bin/bash"))


class Unit:
    """A bench unit as the seal finds it after the bench's claim: nothing in use, and every question answered."""

    def __init__(self, tmp_path, settings, monkeypatch):
        self.manifest = load_manifest(FIXTURES / "manifest.json")
        self.settings = dataclasses.replace(settings, fake=False)
        self.layout = Layout.of(self.settings, self.manifest, Path("/home/" + self.manifest.installing_user),
                                root=tmp_path / "root")
        self.layout.as_installed_dir.mkdir(parents=True)
        (self.layout.as_installed_dir / FRIGATE_COPY).write_text("mqtt:\n  enabled: true\n")
        (self.layout.as_installed_dir / NODE_RED_COPY).write_text("thingsboard:\n    enabled: false\n")
        self.layout.secrets_dir.mkdir(parents=True)
        (self.layout.secrets_dir / "hotspot_password").write_text("HSPW-MADE-UP7\n")
        self.shadow = self.layout.root / "etc/shadow"
        self.shadow.write_text(SHADOW)
        self.config = self.layout.codedir / "node-red-tm/config/config.yml"
        self.config.parent.mkdir(parents=True)
        self.config.write_text("thingsboard:\n    enabled: false\n")
        self.accounts = [account("root", 0), account(self.manifest.installing_user, 1000),
                         account(self.manifest.codeowner, 999), account("tmdev", 1001), account("nobody", 65534)]
        self.state = FRESH
        self.span = {"event_count": 0, "first_event": None, "last_event": None}
        self.calls = []
        self.saved = [network.SavedWifi("uuid-home", "home", "home", True, 0, 0, False)]
        self.active = "uuid-hotspot"
        self.hotspot = network.Hotspot(True, "TM-4F2A", "wpa-psk", False)
        monkeypatch.setattr(facts, "hostname", lambda: HOSTNAME)
        monkeypatch.setattr(facts, "event_span", lambda settings: self.span)
        monkeypatch.setattr(network, "saved_wifi", lambda: self.saved)
        monkeypatch.setattr(network, "active_uuid", lambda name: self.active)
        monkeypatch.setattr(network, "hotspot", lambda profile: self.hotspot if profile == "tm-hotspot" else None)

    def run(self, argv, **kwargs):
        self.calls.append(list(argv))
        if argv == [facts.TM_CONTROL, "seal-facts"]:
            if self.state is None:
                return CommandResult(1, "", "", False)
            return CommandResult(0, json.dumps(dataclasses.asdict(self.state)) + "\n", "", False)
        return CommandResult(0, "", "", False)

    def asked(self, **changes):
        return {"layout": self.layout, "manifest": self.manifest, "settings": self.settings, "name": HOSTNAME,
                "bench_login": "tmdev", "used_unit": False, "run": self.run, "accounts": lambda: self.accounts,
                **changes}


@pytest.fixture
def unit(tmp_path, settings, monkeypatch):
    return Unit(tmp_path, settings, monkeypatch)


def test_a_fresh_bench_unit_is_not_refused(unit):
    assert refusals(**unit.asked()) == []


def test_refusals_change_nothing(unit):
    refusals(**unit.asked())
    assert unit.calls == [[facts.TM_CONTROL, "seal-facts"]]


def test_the_wrong_name_is_refused(unit):
    [sentence] = refusals(**unit.asked(name="tm-0000"))
    assert "name" in sentence and "tm-0000" not in sentence


def test_the_name_is_compared_in_lower_case(unit):
    assert refusals(**unit.asked(name="TM-4F2A")) == []


@pytest.mark.parametrize("hostname", ["tm_4f2a", "-tm-4f2a", "a" * 64])
def test_a_hostname_the_scrub_cant_write_is_refused(unit, monkeypatch, hostname):
    monkeypatch.setattr(facts, "hostname", lambda: hostname)
    assert refusals(**unit.asked(name=hostname)) == [refuse.UNFIT_HOSTNAME]
    assert refuse.UNFIT_HOSTNAME == "This unit's hostname isn't one the seal can write into the first-boot settings."


def test_fake_mode_is_refused(unit):
    [sentence] = refusals(**unit.asked(settings=dataclasses.replace(unit.settings, fake=True)))
    assert "fake mode" in sentence


def test_an_update_part_way_through_is_refused(unit):
    unit.layout.update_dir.mkdir(parents=True)
    (unit.layout.update_dir / "resume.json").write_text("{}")
    [sentence] = refusals(**unit.asked())
    assert "update" in sentence


def test_the_plate_recognizer_add_on_is_refused(unit):
    manifest = unit.manifest.model_copy(update={"options": {**unit.manifest.options, "plate_recognizer": True}})
    [sentence] = refusals(**unit.asked(manifest=manifest))
    assert "Plate Recognizer" in sentence


def test_a_unit_without_its_copies_is_refused_before_anything_stops(unit):
    (unit.layout.as_installed_dir / NODE_RED_COPY).unlink()
    assert refusals(**unit.asked()) == [refuse.NO_COPIES]
    assert refuse.NO_COPIES == ("This unit has no as-installed copy of its settings. Run the installer with -f, which "
                                "makes one (and overwrites the unit's settings), then run the seal again.")
    assert not [call for call in unit.calls if "systemctl" in call[0]]


@pytest.mark.parametrize("damage", ["not-yaml", "a-list", "a-folder", "a-link"])
def test_a_copy_that_isnt_a_yaml_file_is_refused(unit, damage):
    copy = unit.layout.as_installed_dir / FRIGATE_COPY
    copy.unlink()
    if damage == "not-yaml":
        copy.write_text("mqtt: [unclosed\n")
    elif damage == "a-list":
        copy.write_text("- one\n- two\n")
    elif damage == "a-folder":
        copy.mkdir()
    else:
        target = unit.layout.root / "elsewhere.yml"
        target.write_text("mqtt: {}\n")
        copy.symlink_to(target)
    assert refusals(**unit.asked()) == [refuse.NO_COPIES]


def test_a_set_frigate_plus_key_is_named_and_its_value_is_not(unit):
    (unit.layout.secrets_dir / "frigate_plus_api_key").write_text(SECRET_VALUE + "\n")
    [sentence] = refusals(**unit.asked())
    assert "frigate_plus_api_key" in sentence and SECRET_VALUE not in sentence


def test_the_access_token_may_be_set(unit):
    (unit.layout.secrets_dir / "thingsboard_access_token").write_text("a-made-up-token\n")
    assert refusals(**unit.asked()) == []


def test_another_account_is_named_and_refused(unit):
    unit.accounts.append(account("visitor", 1002))
    [sentence] = refusals(**unit.asked())
    assert "visitor" in sentence and "--bench-login" in sentence


def test_without_a_bench_login_that_account_is_another(unit):
    [sentence] = refusals(**unit.asked(bench_login=None))
    assert "tmdev" in sentence


def test_a_bench_login_that_is_the_system_account_is_refused(unit):
    unit.accounts = [entry for entry in unit.accounts if entry.pw_name != "tmdev"]
    [sentence] = refusals(**unit.asked(bench_login=unit.manifest.installing_user))
    assert unit.manifest.installing_user in sentence


@pytest.mark.parametrize("login", ["root", "tmadmin", "nobody-here"])
def test_a_bench_login_that_is_root_the_code_owner_or_no_one_is_refused(unit, login):
    login = {"tmadmin": unit.manifest.codeowner}.get(login, login)
    unit.accounts = [entry for entry in unit.accounts if entry.pw_name != "tmdev"]
    [sentence] = refusals(**unit.asked(bench_login=login))
    assert "--bench-login" in sentence


def test_a_missing_system_account_is_refused(unit):
    unit.accounts = [entry for entry in unit.accounts if entry.pw_name != unit.manifest.installing_user]
    [sentence] = refusals(**unit.asked())
    assert unit.manifest.installing_user in sentence


def test_a_unit_on_a_wifi_network_is_refused(unit):
    unit.active = "uuid-home"
    assert refusals(**unit.asked()) == [refuse.ON_WIFI]


def test_wifi_that_cant_be_read_is_refused(unit):
    unit.saved = None
    [sentence] = refusals(**unit.asked())
    assert "Wi-Fi" in sentence


@pytest.mark.parametrize("sign", ["place", "sharing", "upload", "span"])
def test_each_sign_of_use_is_a_refusal_and_used_unit_lifts_it(unit, sign):
    if sign == "place":
        unit.state = dataclasses.replace(FRESH, located_places=1)
    elif sign == "sharing":
        unit.state = dataclasses.replace(FRESH, sharing_granted=True)
    elif sign == "upload":
        unit.config.write_text("thingsboard:\n    enabled: true\n")
    else:
        unit.span = {"event_count": 40, "first_event": 1_000_000.0, "last_event": 1_000_000.0 + 8 * DAY}
    sentences = refusals(**unit.asked())
    assert len(sentences) == 2 and sentences[-1] == refuse.USED_UNIT
    assert refuse.USED_UNIT == ("To seal a unit that was used on purpose, such as a demonstration unit, add "
                                "--used-unit.")
    assert refusals(**unit.asked(used_unit=True)) == []


def test_events_seven_days_apart_are_not_a_sign_and_a_second_more_is(unit):
    unit.span = {"event_count": 2, "first_event": 1_000_000.0, "last_event": 1_000_000.0 + 7 * DAY}
    assert refusals(**unit.asked()) == []
    unit.span = {"event_count": 2, "first_event": 1_000_000.0, "last_event": 1_000_000.0 + 7 * DAY + 1}
    assert len(refusals(**unit.asked())) == 2


def test_an_unanswered_question_about_use_is_a_refusal(unit):
    for silence in ("span", "state", "file"):
        unit.span = None if silence == "span" else {"event_count": 0, "first_event": None, "last_event": None}
        unit.state = None if silence == "state" else FRESH
        if silence == "file":
            unit.config.write_text("thingsboard: [unclosed\n")
        sentences = refusals(**unit.asked())
        assert len(sentences) == 2, silence
        assert refusals(**unit.asked(used_unit=True)) == [], silence


def test_every_refusal_comes_back_at_once(unit):
    (unit.layout.secrets_dir / "plate_recognizer_token").write_text("a-made-up-token\n")
    unit.state = dataclasses.replace(FRESH, located_places=2)
    sentences = refusals(**unit.asked(name="tm-0000"))
    assert len(sentences) == 4  # the name, the token, the place, and the line that names --used-unit


@pytest.mark.parametrize("state, upload, span, expected", [
    (FRESH, False, {"event_count": 0, "first_event": None, "last_event": None}, []),
    (None, None, None, [refuse.STATE_UNREAD, refuse.FILE_UNREAD, refuse.SPAN_UNREAD]),
    (dataclasses.replace(FRESH, located_places=1, sharing_granted=True), True,
     {"event_count": 1, "first_event": 0.0, "last_event": 9.0 * DAY}, [refuse.LOCATED, refuse.SHARING, refuse.SPANNED]),
], ids=["none", "unanswered", "all"])
def test_signs_of_use(state, upload, span, expected):
    assert signs_of_use(state, upload, span) == expected


CARD_WIFI = """\
network:
  version: 2
  wifis:
    renderer: NetworkManager
    wlan0:
      dhcp4: true
      access-points:
        "tm-bench-none":
          password: "placeholder-123"
"""


def test_a_card_written_with_a_wifi_network_is_refused(unit):
    unit.layout.boot_dir.mkdir(parents=True)
    (unit.layout.boot_dir / "network-config").write_text(CARD_WIFI)
    sentences = refusals(**unit.asked())
    assert sentences == [refuse.CARD_WIFI]
    assert refuse.CARD_WIFI == "This card was written with a Wi-Fi network. Write the card without one."
    assert "placeholder-123" not in " ".join(sentences)


def test_a_card_whose_network_config_holds_only_comments_is_not_refused(unit):
    unit.layout.boot_dir.mkdir(parents=True)
    (unit.layout.boot_dir / "network-config").write_text("# This file holds the network settings.\n#network:\n\n")
    assert refusals(**unit.asked()) == []


@pytest.mark.parametrize("damage", ["not-yaml", "a-folder"])
def test_a_network_config_the_seal_cant_read_is_refused(unit, damage):
    unit.layout.boot_dir.mkdir(parents=True)
    if damage == "not-yaml":
        (unit.layout.boot_dir / "network-config").write_text("network: [unclosed\n")
    else:
        (unit.layout.boot_dir / "network-config").mkdir()
    assert refusals(**unit.asked()) == [refuse.CARD_WIFI]


def test_a_link_where_a_folder_the_seal_empties_should_be_is_refused(unit):
    elsewhere = unit.layout.root / "elsewhere"
    elsewhere.mkdir()
    storage = unit.layout.codedir / "frigate/storage"
    storage.parent.mkdir(parents=True)
    storage.symlink_to(elsewhere)
    [sentence] = refusals(**unit.asked())
    assert str(storage) in sentence and "link" in sentence


# What the check after the wipe would fail on, refused before it


def test_another_account_with_a_password_that_works_is_named_and_its_hash_is_not(unit):
    unit.shadow.write_text(SHADOW.replace("root:*:", f"root:{HASH}:"))
    [sentence] = refusals(**unit.asked())
    assert "root" in sentence and HASH not in sentence and "passwd -l" in sentence


def test_an_empty_password_is_refused(unit):
    unit.shadow.write_text(SHADOW.replace("tmadmin:!*:", "tmadmin::"))
    [sentence] = refusals(**unit.asked())
    assert "tmadmin" in sentence and "empty" in sentence


def test_passwords_that_cant_be_read_are_refused(unit):
    unit.shadow.unlink()
    assert refusals(**unit.asked()) == [refuse.SHADOW_UNREAD]


def test_a_missing_hotspot_profile_is_refused(unit):
    unit.hotspot = False
    assert refusals(**unit.asked()) == [refuse.NO_HOTSPOT]


def test_a_hotspot_that_cant_be_read_is_refused(unit):
    unit.hotspot = None
    assert refusals(**unit.asked()) == [refuse.HOTSPOT_UNREAD]


def test_a_secured_hotspot_without_its_stored_password_is_refused(unit):
    (unit.layout.secrets_dir / "hotspot_password").unlink()
    assert refusals(**unit.asked()) == [refuse.NO_HOTSPOT_PASSWORD]


def test_an_open_hotspot_needs_no_stored_password(unit):
    unit.hotspot = network.Hotspot(True, "TM-4F2A", "", False)
    (unit.layout.secrets_dir / "hotspot_password").unlink()
    assert refusals(**unit.asked()) == []


def test_a_linked_ssh_folder_in_any_home_is_refused_before_anything_goes(unit, tmp_path):
    """The last step removes the keys of every account's home after the password is set; a linked .ssh there would
    stop it then, so it is refused now."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "authorized_keys").write_text("a made-up key\n")
    unit.accounts.append(account("backup", 34))
    home = unit.layout.root / "home/backup"
    home.mkdir(parents=True)
    (home / ".ssh").symlink_to(outside)
    [sentence] = refusals(**unit.asked())
    assert str(home / ".ssh") in sentence and "link" in sentence


def test_a_linked_ssh_folder_in_the_bench_logins_home_is_not_refused(unit, tmp_path):
    """The last step removes the bench login, home and all, before it reads the homes, so its .ssh is never read."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "authorized_keys").write_text("a made-up key\n")
    home = unit.layout.root / "home/tmdev"
    home.mkdir(parents=True, exist_ok=True)
    (home / ".ssh").symlink_to(outside)
    assert refusals(**unit.asked()) == []
