"""Where tm-control keeps its files and where it listens, read from the environment that tm-control.service sets."""

import os
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
# Fake mode (a dev machine, no device files) reads the test fixture unless TM_CONTROL_MANIFEST says otherwise.
FAKE_MANIFEST = PACKAGE_DIR.parent / "tests" / "fixtures" / "manifest.json"
FAKE_STATUS = PACKAGE_DIR.parent / "tests" / "fixtures" / "status_fake.json"  # fake mode's status report groups
FAKE_FIXTURES = PACKAGE_DIR.parent / "tests" / "fixtures"  # fake mode's Frigate config and model sidecar
# Fake mode's files, under the directory it runs in (the repo root's is in .gitignore), unless variables say otherwise
FAKE_DIR = ".tm-control-fake"
EULA_PATH = PACKAGE_DIR / "modules" / "setup" / "EULA.md"


def _systemd_directory(value):
    """The first path of a systemd STATE_DIRECTORY or RUNTIME_DIRECTORY value, which is colon-separated."""
    return value.split(":")[0] if value else None


def _bind(value):
    """Split host:port, as in 127.0.0.1:8090 or [::1]:8090."""
    host, _, port = value.rpartition(":")
    if not host or not port.isdigit():
        raise ValueError(f"TM_CONTROL_BIND must be host:port, not {value!r}")
    return host.removeprefix("[").removesuffix("]"), int(port)


@dataclass(frozen=True)
class Settings:
    state_dir: Path
    runtime_dir: Path
    secrets_dir: Path
    manifest_path: Path
    host: str
    port: int
    fake: bool
    eula_path: Path
    setup_code_file: Path  # the root-only copy of the setup code that tmsetup and reset-admin write
    network_run_dir: Path = Path("/run/traffic-monitor")  # root's network job writes its scan and retry files here
    update_dir: Path = Path("/var/lib/traffic-monitor/update")  # tm-update's state file and resume marker are here
    as_installed_dir: Path = Path("/etc/traffic-monitor/as-installed")  # the installer's copies of the two config.yml
    boot_dir: Path = Path("/boot/firmware")  # the boot partition, where a card's first-boot files are

    @classmethod
    def from_env(cls, environ=None):
        env = os.environ if environ is None else environ
        fake = env.get("TM_CONTROL_FAKE") == "1"
        fake_dir = Path.cwd() / FAKE_DIR if fake else None
        state_dir = (
            env.get("TM_CONTROL_STATE_DIR")
            or _systemd_directory(env.get("STATE_DIRECTORY"))
            or (fake_dir / "state" if fake else "/var/lib/tm-control")
        )
        runtime_dir = (
            env.get("TM_CONTROL_RUNTIME_DIR")
            or _systemd_directory(env.get("RUNTIME_DIRECTORY"))
            or (fake_dir / "run" if fake else "/run/tm-control")
        )
        setup_code_file = env.get("TM_CONTROL_SETUP_CODE_FILE") or (
            fake_dir / "setup-code" if fake else "/etc/traffic-monitor/setup-code"
        )
        manifest = env.get("TM_CONTROL_MANIFEST") or (FAKE_MANIFEST if fake else "/etc/traffic-monitor/manifest.json")
        host, port = _bind(env.get("TM_CONTROL_BIND") or "127.0.0.1:8090")
        return cls(
            state_dir=Path(state_dir),
            runtime_dir=Path(runtime_dir),
            secrets_dir=Path(env.get("TM_CONTROL_SECRETS_DIR") or "/etc/traffic-monitor/secrets"),
            manifest_path=Path(manifest),
            host=host,
            port=port,
            fake=fake,
            eula_path=EULA_PATH,
            setup_code_file=Path(setup_code_file),
            network_run_dir=Path(
                env.get("TM_NETWORK_RUN_DIR") or (fake_dir / "network" if fake else "/run/traffic-monitor")
            ),
            update_dir=Path(
                env.get("TM_UPDATE_DIR") or (fake_dir / "update" if fake else "/var/lib/traffic-monitor/update")
            ),
            as_installed_dir=Path(
                env.get("TM_CONTROL_AS_INSTALLED_DIR")
                or (fake_dir / "as-installed" if fake else "/etc/traffic-monitor/as-installed")
            ),
            boot_dir=Path(env.get("TM_BOOT_DIR") or (fake_dir / "boot" if fake else "/boot/firmware")),
        )
