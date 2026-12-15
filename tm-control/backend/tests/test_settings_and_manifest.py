import dataclasses
import json
from pathlib import Path

import pytest

from tm_control.adapters.command import run
from tm_control.app import create_app
from tm_control.core.manifest import FrigateInfo, ManifestError, MapInfo, UpdateInfo, load_manifest
from tm_control.core.secrets import DEVICE_SECRETS, NAMES, NODE_RED_INTERNAL_TOKEN, FakeSecrets, MissingSecret, Secrets
from tm_control.core.settings import Settings
from tm_control.modules.apps import contracts

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_settings_default_to_the_device_paths():
    s = Settings.from_env({})
    assert s.state_dir == Path("/var/lib/tm-control")
    assert s.runtime_dir == Path("/run/tm-control")
    assert s.secrets_dir == Path("/etc/traffic-monitor/secrets")
    assert s.manifest_path == Path("/etc/traffic-monitor/manifest.json")
    assert s.setup_code_file == Path("/etc/traffic-monitor/setup-code")
    assert (s.host, s.port) == ("127.0.0.1", 8090)
    assert not s.fake


def test_the_seal_finds_the_as_installed_copies_and_the_boot_partition_on_a_device():
    s = Settings.from_env({})
    assert s.as_installed_dir == Path("/etc/traffic-monitor/as-installed")
    assert s.boot_dir == Path("/boot/firmware")


def test_the_as_installed_copies_and_the_boot_partition_follow_their_variables():
    s = Settings.from_env({"TM_CONTROL_AS_INSTALLED_DIR": "/f/as-installed", "TM_BOOT_DIR": "/g/boot"})
    assert (s.as_installed_dir, s.boot_dir) == (Path("/f/as-installed"), Path("/g/boot"))


def test_fake_mode_keeps_the_copies_and_the_boot_partition_under_its_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = Settings.from_env({"TM_CONTROL_FAKE": "1"})
    assert s.as_installed_dir == tmp_path / ".tm-control-fake" / "as-installed"
    assert s.boot_dir == tmp_path / ".tm-control-fake" / "boot"


def test_settings_follow_systemd_directories():
    s = Settings.from_env({"STATE_DIRECTORY": "/x", "RUNTIME_DIRECTORY": "/y"})
    assert (s.state_dir, s.runtime_dir) == (Path("/x"), Path("/y"))


def test_settings_variables_override_systemd_directories():
    s = Settings.from_env(
        {
            "STATE_DIRECTORY": "/x",
            "TM_CONTROL_STATE_DIR": "/a",
            "RUNTIME_DIRECTORY": "/y",
            "TM_CONTROL_RUNTIME_DIR": "/b",
            "TM_CONTROL_SECRETS_DIR": "/c",
            "TM_CONTROL_MANIFEST": "/d/manifest.json",
            "TM_CONTROL_BIND": "0.0.0.0:9000",
            "TM_CONTROL_SETUP_CODE_FILE": "/e/setup-code",
        }
    )
    assert (s.state_dir, s.runtime_dir, s.secrets_dir) == (Path("/a"), Path("/b"), Path("/c"))
    assert s.setup_code_file == Path("/e/setup-code")
    assert s.manifest_path == Path("/d/manifest.json")
    assert (s.host, s.port) == ("0.0.0.0", 9000)


@pytest.mark.parametrize("bind", ["8090", "127.0.0.1:", "127.0.0.1:http"])
def test_settings_reject_a_bad_bind(bind):
    with pytest.raises(ValueError, match="TM_CONTROL_BIND"):
        Settings.from_env({"TM_CONTROL_BIND": bind})


def test_fake_mode_flag():
    assert Settings.from_env({"TM_CONTROL_FAKE": "1"}).fake
    assert not Settings.from_env({"TM_CONTROL_FAKE": "0"}).fake


def test_fake_mode_defaults_to_the_fixture_manifest():
    assert Settings.from_env({"TM_CONTROL_FAKE": "1"}).manifest_path == FIXTURES / "manifest.json"
    s = Settings.from_env({"TM_CONTROL_FAKE": "1", "TM_CONTROL_MANIFEST": "/d/manifest.json"})
    assert s.manifest_path == Path("/d/manifest.json")


def test_fake_mode_keeps_its_state_under_the_current_directory(tmp_path, monkeypatch):
    """A laptop has no /var/lib/tm-control or /run/tm-control; fake mode uses ./.tm-control-fake/, which git ignores."""
    monkeypatch.chdir(tmp_path)
    s = Settings.from_env({"TM_CONTROL_FAKE": "1"})
    assert s.state_dir == tmp_path / ".tm-control-fake" / "state"
    assert s.runtime_dir == tmp_path / ".tm-control-fake" / "run"
    assert s.setup_code_file == tmp_path / ".tm-control-fake" / "setup-code"


def test_fake_mode_still_follows_the_directory_variables():
    s = Settings.from_env({"TM_CONTROL_FAKE": "1", "TM_CONTROL_STATE_DIR": "/a", "TM_CONTROL_RUNTIME_DIR": "/b"})
    assert (s.state_dir, s.runtime_dir) == (Path("/a"), Path("/b"))


def test_manifest_fixture_loads():
    m = load_manifest(FIXTURES / "manifest.json")
    assert m.installing_user == "pi" and "frigate.conf" in m.revproxy_locations
    assert m.tm_version == "0.7.1-test" and m.git.branch == "test"
    assert m.probes.hevc_device == "/dev/rpi-hevc-dec" and len(m.probes.radar_paths) == 4
    assert m.homepage.colors["background"] == "#0C1120"


def test_manifest_fixture_says_the_tree_was_not_modified():
    assert load_manifest(FIXTURES / "manifest.json").git.modified is False


def test_an_older_manifest_without_git_modified_loads_as_not_modified(tmp_path):
    doc = json.loads((FIXTURES / "manifest.json").read_text())
    del doc["git"]["modified"]
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    assert load_manifest(path).git.modified is False


def test_an_older_manifest_without_frigate_loads_with_no_coral_model(tmp_path):
    doc = json.loads((FIXTURES / "manifest.json").read_text())
    del doc["frigate"]
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    assert load_manifest(path).frigate.coral_model is None


def test_an_older_manifest_has_no_section_for_another_detector(tmp_path):
    doc = json.loads((FIXTURES / "manifest.json").read_text())
    doc["frigate"].pop("default_models", None)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    assert load_manifest(path).frigate.default_models == {}
    doc["frigate"]["default_models"] = {"cpu": {"labelmap": {"5": "car"}}}
    path.write_text(json.dumps(doc))
    assert load_manifest(path).frigate.default_models == {"cpu": {"labelmap": {"5": "car"}}}


def test_an_older_manifest_without_network_loads_the_defaults(tmp_path):
    doc = json.loads((FIXTURES / "manifest.json").read_text())
    del doc["network"]
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    network = load_manifest(path).network
    assert (network.wifi_device, network.hotspot_profile, network.hotspot_address) == ("wlan0", "tm-hotspot", "10.42.0.1")


def test_the_fixture_manifest_names_the_sharing_values():
    sharing = load_manifest(FIXTURES / "manifest.json").sharing
    assert (sharing.maintainer_host, sharing.public_map_live) == ("tb.example.invalid", False)


def test_an_older_manifest_without_sharing_loads_the_defaults(tmp_path):
    doc = json.loads((FIXTURES / "manifest.json").read_text())
    del doc["sharing"]
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    sharing = load_manifest(path).sharing
    assert (sharing.maintainer_host, sharing.public_map_live) == ("tb.roadwaybiome.com", False)


def test_the_fixture_manifest_names_the_update_source():
    update = load_manifest(FIXTURES / "manifest.json").update
    assert (update.repo, update.channel) == ("example/traffic-monitor-test", "development")


def test_an_older_manifest_without_update_loads_the_defaults(tmp_path):
    doc = json.loads((FIXTURES / "manifest.json").read_text())
    del doc["update"]
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    update = load_manifest(path).update
    assert (update.repo, update.channel) == ("glossyio/traffic-monitor", "stable")


@pytest.mark.parametrize("block", [None, 5, [], {"repo": 12}, {"repo": None, "channel": "stable"},
                                   {"repo": "a/b", "channel": 3}])
def test_a_manifest_with_an_unusable_update_block_still_loads(tmp_path, block):
    doc = json.loads((FIXTURES / "manifest.json").read_text())
    doc["update"] = block
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    assert load_manifest(path).update == UpdateInfo(repo="", channel="stable")


def test_a_channel_this_version_does_not_know_still_loads(tmp_path):
    doc = json.loads((FIXTURES / "manifest.json").read_text())
    doc["update"]["channel"] = "beta"
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    assert load_manifest(path).update.channel == "beta"


def test_the_fixture_manifest_names_the_map_sources():
    info = load_manifest(FIXTURES / "manifest.json").map
    assert info.style_url == "https://tiles.openfreemap.org/styles/liberty"


def test_an_older_manifest_without_map_loads_with_the_map_off(tmp_path):
    doc = json.loads((FIXTURES / "manifest.json").read_text())
    del doc["map"]
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    assert load_manifest(path).map == MapInfo("")


def test_an_older_manifest_with_a_street_data_key_still_loads(tmp_path):
    doc = json.loads((FIXTURES / "manifest.json").read_text())
    doc["map"]["overpass_url"] = "https://street.example.invalid/api"
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    assert load_manifest(path).map == MapInfo("https://tiles.openfreemap.org/styles/liberty")


def test_the_fixture_manifest_names_the_coral_model():
    manifest = load_manifest(FIXTURES / "manifest.json")
    assert list(manifest.frigate.coral_model) == ["model_type", "width", "height", "path", "labelmap_path", "labelmap"]
    assert contracts.installer_model_file(manifest) == "yolov9-s-relu6-tpumax_512_int8_edgetpu.tflite"
    assert contracts.installer_model_file(manifest.model_copy(update={"frigate": FrigateInfo()})) is None


def test_the_fixture_manifest_has_a_section_for_each_other_detector():
    models = load_manifest(FIXTURES / "manifest.json").frigate.default_models
    assert set(models) == {"hailo8l", "cpu"} and models["cpu"] == {"labelmap": {"5": "car"}}


def test_manifest_error_names_the_path_not_the_content(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text("password: x\n")
    with pytest.raises(ManifestError) as error:
        load_manifest(path)
    assert str(path) in str(error.value)
    assert "password" not in str(error.value)
    assert error.value.__cause__ is None and error.value.__suppress_context__


def test_manifest_error_for_a_bad_field_names_the_field_not_the_value(tmp_path):
    doc = json.loads((FIXTURES / "manifest.json").read_text())
    doc["manifest_version"] = "secret-looking-value"
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    with pytest.raises(ManifestError) as error:
        load_manifest(path)
    assert "manifest_version" in str(error.value)
    assert "secret-looking-value" not in str(error.value)


def test_missing_manifest_names_the_path(tmp_path):
    with pytest.raises(ManifestError, match="nope.json"):
        load_manifest(tmp_path / "nope.json")


def test_missing_secret_names_only_the_secret(tmp_path):
    with pytest.raises(MissingSecret) as error:
        Secrets(tmp_path).session_key
    assert error.value.name == "tm_control_session_key"
    assert "tm_control_session_key" in str(error.value)
    assert str(tmp_path) not in str(error.value)


def test_secrets_are_read_with_whitespace_stripped(tmp_path):
    (tmp_path / "frigate_proxy_secret").write_text("placeholder-value\n")
    (tmp_path / "node_red_token_key").write_text("  \n")
    secrets = Secrets(tmp_path)
    assert secrets.frigate_proxy_secret == "placeholder-value"
    with pytest.raises(MissingSecret):
        secrets.node_red_token_key


def test_secrets_require_the_internal_token(settings):
    """tm-control reads Node-RED's /tm-internal/status with node_red_internal_token, so it doesn't start without it,
    and diagnostics redacts it with the other device secrets."""
    assert NODE_RED_INTERNAL_TOKEN == "node_red_internal_token"
    assert NODE_RED_INTERNAL_TOKEN in NAMES and NODE_RED_INTERNAL_TOKEN in DEVICE_SECRETS
    settings = dataclasses.replace(settings, fake=False)
    settings.secrets_dir.mkdir(parents=True)
    for name in NAMES:
        if name != NODE_RED_INTERNAL_TOKEN:
            (settings.secrets_dir / name).write_text(f"test-{name}-value\n")
    with pytest.raises(MissingSecret) as error:
        create_app(settings)
    assert error.value.name == NODE_RED_INTERNAL_TOKEN
    (settings.secrets_dir / NODE_RED_INTERNAL_TOKEN).write_text("test-internal-token-value\n")
    assert Secrets(settings.secrets_dir).node_red_internal_token == "test-internal-token-value"
    create_app(settings)


def test_fake_secrets_are_fixed_strings():
    assert FakeSecrets().session_key == FakeSecrets().session_key
    assert len({FakeSecrets().session_key, FakeSecrets().frigate_proxy_secret, FakeSecrets().node_red_token_key}) == 3


def test_command_runner_caps_output_and_times_out():
    r = run(["sh", "-c", "yes | head -c 100000"], max_output=1000)
    assert r.returncode == 0 and not r.timed_out
    assert 1000 < len(r.stdout) <= 1000 + 40
    r2 = run(["sleep", "5"], timeout=0.2)
    assert r2.timed_out


def test_command_runner_passes_input_and_keeps_stderr():
    r = run(["sh", "-c", "cat; echo oops >&2; exit 3"], input=b"hello")
    assert (r.returncode, r.stdout, r.stderr, r.timed_out) == (3, "hello", "oops\n", False)


def test_command_runner_refuses_a_command_string():
    with pytest.raises(TypeError):
        run("echo hi")


def test_command_runner_adds_to_the_environment(monkeypatch):
    monkeypatch.setenv("TM_TEST_KEPT", "kept")
    r = run(["sh", "-c", 'printf "%s %s" "$TZ" "$TM_TEST_KEPT"'], env={"TZ": "UTC"})
    assert (r.returncode, r.stdout) == (0, "UTC kept")
    monkeypatch.setenv("TZ", "Europe/Berlin")
    assert run(["sh", "-c", 'printf "%s" "$TZ"']).stdout == "Europe/Berlin"
