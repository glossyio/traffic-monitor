import fnmatch
import json
from pathlib import Path

import pytest

from tm_control.core.manifest import Manifest
from tm_control.core.settings import Settings
from tm_control.seal.stores import KEEP, REMOVE, RESET, Layout, Store, speaks_for, stores

FIXTURES = Path(__file__).resolve().parent / "fixtures"
MANIFEST = Manifest.model_validate(json.loads((FIXTURES / "manifest.json").read_text()))


@pytest.fixture
def layout(tmp_path):
    return Layout.of(Settings.from_env({}), MANIFEST, Path("/home/owner"), root=tmp_path)


def test_a_layout_puts_every_path_under_its_root(tmp_path, layout):
    assert layout.root == tmp_path
    assert layout.codedir == tmp_path / "opt/traffic-monitor"
    assert layout.state_dir == tmp_path / "var/lib/tm-control"
    assert layout.etc_dir == tmp_path / "etc/traffic-monitor"
    assert layout.secrets_dir == tmp_path / "etc/traffic-monitor/secrets"
    assert layout.setup_code_file == tmp_path / "etc/traffic-monitor/setup-code"
    assert layout.as_installed_dir == tmp_path / "etc/traffic-monitor/as-installed"
    assert layout.update_dir == tmp_path / "var/lib/traffic-monitor/update"
    assert layout.boot_dir == tmp_path / "boot/firmware"
    assert layout.system_home == tmp_path / "home/owner"


def test_keys_are_unique(layout):
    keys = [entry.key for entry in stores(layout)]
    assert len(keys) == len(set(keys))


def test_every_path_is_absolute_and_under_the_layout(layout):
    for entry in stores(layout):
        assert entry.path.is_absolute(), entry.key
        assert entry.path.is_relative_to(layout.root) and entry.path != layout.root, entry.key


def test_every_mark_is_one_of_three(layout):
    assert {entry.mark for entry in stores(layout)} == {REMOVE, RESET, KEEP}


def test_every_reset_names_a_step_of_the_seal(layout):
    from tm_control.seal.accounts import LATER_RESETS
    from tm_control.seal.wipe import WIPE_RESETS

    resets = {entry.reset for entry in stores(layout) if entry.mark == RESET}
    assert resets == WIPE_RESETS | LATER_RESETS
    assert not WIPE_RESETS & LATER_RESETS
    assert all(not entry.reset for entry in stores(layout) if entry.mark != RESET)


def _removed_by(folder: Store, path: Path) -> bool:
    """Whether emptying folder takes path with it: path is inside it, and the name directly inside it that leads
    to path is not kept."""
    if not folder.contents or not path.is_relative_to(folder.path) or path == folder.path:
        return False
    name = path.relative_to(folder.path).parts[0]
    if name in folder.keep:
        return False
    if folder.only:
        return any(fnmatch.fnmatch(name, pattern) for pattern in folder.only)
    return True


def test_no_entry_kept_or_reset_is_removed_by_a_folder_emptied_around_it(layout):
    entries = stores(layout)
    for folder in (entry for entry in entries if entry.mark == REMOVE):
        for entry in entries:
            if entry.mark in (KEEP, RESET):
                assert not _removed_by(folder, entry.path), (folder.key, entry.key)


def test_no_folder_emptied_whole_is_the_root_a_home_or_too_short(layout):
    homes = {layout.system_home, layout.root / "root", layout.root / "home"}
    for entry in stores(layout):
        if entry.mark == REMOVE and not entry.only:
            assert entry.path not in homes, entry.key
            assert len(entry.path.relative_to(layout.root).parts) >= 2, entry.key


def test_the_options_belong_to_their_marks(layout):
    for entry in stores(layout):
        if entry.keep or entry.only:
            assert entry.mark == REMOVE and entry.contents, entry.key
        if entry.empty:
            assert entry.mark == KEEP and entry.key.startswith("secret."), entry.key
        if entry.mark == RESET:
            assert not entry.contents, entry.key


def test_speaks_for_an_exact_path(layout):
    entry = speaks_for(layout.codedir / "frigate/frigate.env", stores(layout))
    assert entry is not None and entry.key == "frigate.env"


def test_speaks_for_a_path_inside_a_folder_the_list_takes_whole(layout):
    entry = speaks_for(layout.codedir / "frigate/storage/clips/some-file.mp4", stores(layout))
    assert entry is not None and entry.key == "frigate.storage"
    entry = speaks_for(layout.codedir / "frigate/config/model_cache/model.tflite", stores(layout))
    assert entry is not None and entry.key == "frigate.models"


def test_speaks_for_nothing_inside_a_kept_folder_without_its_contents(layout):
    assert speaks_for(layout.codedir / "a-new-folder", stores(layout)) is None
    assert speaks_for(layout.etc_dir / "a-new-file", stores(layout)) is None


def test_speaks_for_nothing_inside_a_folder_emptied_only_of_some_names(layout):
    """Node-RED's folder loses only its backups, so a new file or folder there needs its own entry."""
    assert speaks_for(layout.codedir / "node-red-tm/a-new-folder", stores(layout)) is None


def test_the_clock_battery_choice_stays(layout):
    """The installer's record that the clock battery is left uncharged is a fact about the unit's hardware, not about
    its owner, so a seal keeps it; the install folder's own entry doesn't speak for what is inside it."""
    entry = speaks_for(layout.etc_dir / "no-clock-battery-charging", stores(layout))
    assert entry is not None
    assert (entry.key, entry.mark) == ("control.clock_battery", KEEP)


def test_the_installers_build_files_stay(layout):
    """The code folder's tmp holds the drivers the installer builds on a first install: code only, kept whole."""
    entry = speaks_for(layout.codedir / "tmp/hailort-drivers/x", stores(layout))
    assert entry is not None
    assert (entry.key, entry.mark, entry.contents) == ("code.tmp", KEEP, True)


def test_the_authorized_keys_wait_for_the_last_step(layout):
    """The system account's and root's authorized_keys are reset in the last step, after the answer; known_hosts goes
    with the rest."""
    by_path = {entry.path: entry for entry in stores(layout)}
    for path in (layout.system_home / ".ssh/authorized_keys", layout.root / "root/.ssh/authorized_keys"):
        assert (by_path[path].mark, by_path[path].reset) == (RESET, "keys"), path
    assert by_path[layout.system_home / ".ssh/known_hosts"].mark == REMOVE
