"""tmdev.py's bench commands for units prepared for other people: factory install, claim, token, test, seal, and
status, and the record each unit gets in the run log.

Every test points TM_FACTORY_INVENTORY and TM_DEV_LOG_DIR at its own temporary folder, and replaces every transport
(SSH, the control app, the installer, the device tests) with a stand-in: no test reaches a unit, a printer, or the
network. Card values are made-up markers.
"""

import importlib.machinery
import importlib.util
import sys
from pathlib import Path

import pytest

DEVPI = Path(__file__).resolve().parents[1] / "devpi"
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DEVPI))  # for tmdev's own `import devlog`


def load(path, name):
    """A script by its path, with no bytecode left beside it."""
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    was, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = was
    return module


tmdev = load(DEVPI / "tmdev.py", "tmdev_for_factory_bench")
devlog, factory = tmdev.devlog, tmdev.factory
DevPiError = devlog.DevPiError


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """This test's own factory inventory, run log, and HOME (where the remote install lock lives)."""
    monkeypatch.setenv("TM_FACTORY_INVENTORY", str(tmp_path / "state" / "factory-units.yml"))
    monkeypatch.setenv("TM_DEV_LOG_DIR", str(tmp_path / "log"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return tmp_path


# --- Task 2: the lock remote installs share ------------------------------------------------------

def test_a_dev_deploy_takes_the_same_lock(monkeypatch, tmp_path):
    seen = []

    def fake_stream(argv, save_to=None, *args, **kwargs):
        with pytest.raises(DevPiError, match="another remote install"):
            with devlog.remote_install_lock():
                pass
        seen.append(argv)
        return 0

    monkeypatch.setattr(tmdev, "stream", fake_stream)
    assert tmdev.deploy_remote("tm-dev-01", {"ansible_host": "10.0.0.9"}, REPO, [], tmp_path / "t.log") == 0
    assert seen and "-H" in seen[0]
    with devlog.remote_install_lock():  # free afterwards
        pass
