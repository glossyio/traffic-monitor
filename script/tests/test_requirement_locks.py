"""The Python locks: every package a device (and the installer's Ansible) gets is an exact version with hashes.

`script/requirements` and `tm-control/backend/requirements.txt` name the packages we choose; each has a lock beside it
that `uv pip compile` made for the device's Python, with the indirect packages and the hash of every file. The first
lines of a lock hold the command that made it.
The last test here checks that the environment the tests run in holds the control app's lock's versions.
"""

import importlib.metadata
import re
import sys
from collections import namedtuple

import pytest
from tmsetup_render import REPO

PAIRS = [
    (REPO / "script/requirements", REPO / "script/requirements.lock"),
    (REPO / "tm-control/backend/requirements.txt", REPO / "tm-control/backend/requirements.lock"),
]
IDS = ["ansible", "tm-control"]

Locked = namedtuple("Locked", "version hashes")


def normalize(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def pinned(path):
    """Every requirement of a direct list, as {normalized name: version}; each must be name==version."""
    found = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9._-]+)==([^\s;]+)", line)
        assert match, f"{path.name}: {line!r} is not name==version"
        found[normalize(match.group(1))] = match.group(2)
    return found


def locked(path):
    """A lock's packages as {normalized name: Locked(version, [hashes])}."""
    text = path.read_text().replace("\\\n", " ")  # a package's hashes continue on following lines
    found = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "--")):
            continue
        match = re.match(r"([A-Za-z0-9._-]+)==([^\s;]+)(.*)", line)
        assert match, f"{path.name}: can't read {line!r}"
        found[normalize(match.group(1))] = Locked(match.group(2), re.findall(r"--hash=(\S+)", match.group(3)))
    return found


def installed(name):
    """The version of a package in the environment the tests run in, or None."""
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def differences(packages, version_of):
    """How an environment differs from a lock: a line for each locked package it holds at another version, or not at all."""
    found = []
    for name in sorted(packages):
        want = packages[name].version
        have = version_of(name)
        if have is None:
            found.append(f"{name} is not installed (the lock has {want})")
        elif have != want:
            found.append(f"{name} is {have} (the lock has {want})")
    return found


@pytest.mark.parametrize(("direct", "lock"), PAIRS, ids=IDS)
def test_every_locked_package_is_exact_and_hashed(direct, lock):
    packages = locked(lock)
    assert packages, f"{lock.name} holds no packages"
    for name, entry in packages.items():
        assert entry.version and entry.hashes, name
        assert all(h.startswith("sha256:") for h in entry.hashes), name


@pytest.mark.parametrize(("direct", "lock"), PAIRS, ids=IDS)
def test_the_lock_holds_every_direct_dependency_at_its_version(direct, lock):
    packages = locked(lock)
    for name, version in pinned(direct).items():
        assert name in packages, f"{name}: remake {lock.name} (see its first lines)"
        assert packages[name].version == version, f"{name}: remake {lock.name} (see its first lines)"


@pytest.mark.parametrize(("direct", "lock"), PAIRS, ids=IDS)
def test_the_lock_was_made_for_the_devices_python(direct, lock):
    header = "\n".join(lock.read_text().splitlines()[:3])
    assert "--python-version 3.13" in header and "--python-platform aarch64-unknown-linux-gnu" in header
    assert "--generate-hashes" in header


def test_the_installer_asks_for_one_ansible_version():
    assert re.fullmatch(r"ansible==\d+\.\d+\.\d+\n?", (REPO / "script/requirements").read_text())


def test_an_environment_at_the_locks_versions_has_no_differences():
    packages = {"fastapi": Locked("0.162.0", ["sha256:0"]), "idna": Locked("3.20", ["sha256:1"])}
    assert differences(packages, {"fastapi": "0.162.0", "idna": "3.20"}.get) == []


def test_another_version_and_a_missing_package_are_each_named():
    packages = {
        "opentelemetry-api": Locked("1.45.2", ["sha256:0"]),
        "idna": Locked("3.20", ["sha256:1"]),
        "h11": Locked("0.16.0", ["sha256:2"]),
    }
    assert differences(packages, {"opentelemetry-api": "1.46.0", "h11": "0.16.0"}.get) == [
        "idna is not installed (the lock has 3.20)",
        "opentelemetry-api is 1.46.0 (the lock has 1.45.2)",
    ]


HOW_TO_MATCH = (
    "This environment's packages aren't the ones a device runs. Install the control app's lock into it: "
    "{python} -m pip install --require-hashes -r {lock} "
    "(CONTRIBUTING.md, Testing). If requirements.txt has just changed, remake the lock first."
)


def test_this_environment_holds_the_control_apps_locked_packages():
    """The suites run the control app on the packages around them, so those are the ones a device installs."""
    lock = PAIRS[1][1]
    found = differences(locked(lock), installed)
    assert not found, "; ".join(found) + ". " + HOW_TO_MATCH.format(python=sys.executable, lock=lock)
