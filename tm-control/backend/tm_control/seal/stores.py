"""Every place the software keeps data on a unit, each marked remove, reset, or keep: the one list the seal carries
out and its check reads. Tests hold it to the control app's settings, the folders the containers mount, the folders
the installer makes, and the secret lists, so a new place with no entry fails a test."""

import fnmatch
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from tm_control.core.manifest import Manifest
from tm_control.core.secrets import ENTERED_SECRETS, GENERATED_SECRETS, HOTSPOT_PASSWORD, THINGSBOARD_ACCESS_TOKEN
from tm_control.core.settings import Settings

REMOVE, RESET, KEEP = "remove", "reset", "keep"
FRIGATE_COPY, NODE_RED_COPY = "frigate-config.yml", "node-red-config.yml"
CORAL_LABELS = "labels-coco17.txt"  # the installer puts the Coral model's labels beside Frigate's settings
# What the installer writes in Node-RED's data folder (flows.json is rendered, the rest copied), and the modules the
# image's build installs there. Node-RED's own hidden files go, and come back at its next start.
NODE_RED_DATA_KEEP = ("flows.json", "flows_cred.json", "README.md", "settings.js", "package.json",
                      "package-lock.json", "upload-lists.json", "node_modules")
BACKUPS = ("*~", "*.bak")  # Ansible's backup: true names, and the control app's RoundTripFile backups
# What goes from NetworkManager's own folder: the leases (the phones that joined the hotspot, and the networks the unit
# joined) and the networks seen. Its secret key, state, and own settings stay.
NM_STATE = ("*.lease", "*.leases", "seen-bssids", "timestamps")
HISTORY = (".bash_history", ".python_history", ".lesshst", ".viminfo", ".wget-hsts", ".sudo_as_admin_successful")


@dataclass(frozen=True)
class Layout:
    root: Path  # "/" on a device; a test's folder
    codedir: Path  # the manifest's
    state_dir: Path  # the settings'
    etc_dir: Path  # the manifest file's folder
    secrets_dir: Path
    setup_code_file: Path
    as_installed_dir: Path
    update_dir: Path  # its parent is the updater's own folder
    boot_dir: Path
    system_home: Path  # the system account's home

    @classmethod
    def of(cls, settings: Settings, manifest: Manifest, system_home: Path, root: Path = Path("/")) -> "Layout":
        def under(path) -> Path:
            return root / Path(path).relative_to("/")

        return cls(
            root=root,
            codedir=under(manifest.codedir),
            state_dir=under(settings.state_dir),
            etc_dir=under(settings.manifest_path.parent),
            secrets_dir=under(settings.secrets_dir),
            setup_code_file=under(settings.setup_code_file),
            as_installed_dir=under(settings.as_installed_dir),
            update_dir=under(settings.update_dir),
            boot_dir=under(settings.boot_dir),
            system_home=under(system_home),
        )


@dataclass(frozen=True)
class Store:
    key: str
    path: Path
    mark: str  # REMOVE, RESET, or KEEP
    what: str  # a few words a person can read
    contents: bool = False  # REMOVE: the folder stays, what is inside goes. KEEP: everything inside stays too
    keep: tuple[str, ...] = ()  # REMOVE with contents: names directly inside that stay
    only: tuple[str, ...] = ()  # REMOVE with contents: when given, only names that match one of these go
    reset: str = ""  # RESET: the step that does it
    empty: bool = False  # KEEP: a secret that must be empty for the seal to run


def _numbered(key: str, paths: Iterable[Path], mark: str, what: str, **options) -> list[Store]:
    return [Store(f"{key}.{n}", path, mark, what, **options) for n, path in enumerate(paths, start=1)]


def stores(layout: Layout) -> tuple[Store, ...]:
    root, code, state, etc = layout.root, layout.codedir, layout.state_dir, layout.etc_dir
    var, home, boot, secrets = layout.update_dir.parent, layout.system_home, layout.boot_dir, layout.secrets_dir
    nodered, frigate = code / "node-red-tm", code / "frigate"
    kept_secrets = (*GENERATED_SECRETS, HOTSPOT_PASSWORD, THINGSBOARD_ACCESS_TOKEN)
    empty_secrets = tuple(name for name in ENTERED_SECRETS if name != THINGSBOARD_ACCESS_TOKEN)
    entries = [
        # The control app
        Store("control.state", state, REMOVE, "accounts, places, sharing choices, audit rows, update history, "
              "pictures, hand-overs, model packages", contents=True),
        Store("control.etc", etc, KEEP, "the control app's install folder; each thing in it has its own entry"),
        Store("control.setup_code", layout.setup_code_file, RESET, "the setup code", reset="setup_code"),
        Store("control.manifest", etc / "manifest.json", KEEP, "what the installer installed"),
        Store("control.clock_battery", etc / "no-clock-battery-charging", KEEP,
              "the choice to leave the clock battery uncharged"),
        Store("control.hotspot_firewall", etc / "hotspot-firewall.nft", KEEP, "the hotspot's firewall rules"),
        Store("control.copies", layout.as_installed_dir, KEEP, "the installer's copies of the two settings files",
              contents=True),
        Store("control.secrets", secrets, KEEP, "the secrets folder"),
        *(Store(f"secret.{name}", secrets / name, KEEP, "a secret the unit keeps") for name in kept_secrets),
        *(Store(f"secret.{name}", secrets / name, KEEP, "an entered secret that must be empty", empty=True)
          for name in empty_secrets),
        Store("control.run", root / "run/tm-control", KEEP, "the control app's jobs (memory; gone at power-off)",
              contents=True),
        Store("network.run", root / "run/traffic-monitor", KEEP, "the network jobs' files (memory; gone at "
              "power-off)", contents=True),
        Store("control.code", root / "usr/local/lib/traffic-monitor", KEEP, "the control app's code", contents=True),
        Store("control.jobs", root / "usr/local/libexec/traffic-monitor", KEEP, "the root jobs", contents=True),
        # The code folder
        Store("code.dir", code, KEEP, "the code folder; each thing in it has its own entry"),
        Store("nodered.folder", nodered, REMOVE, "the installer's backups of Node-RED's files", contents=True,
              only=BACKUPS),
        Store("nodered.env", nodered / "node-red-tm.env", KEEP, "Node-RED's environment: generated secrets and the "
              "access token's line"),
        Store("nodered.db", nodered / "db", REMOVE, "events, radar readings, deployments, setup history",
              contents=True),
        Store("nodered.config", nodered / "config", REMOVE, "the settings' backups", contents=True,
              keep=("config.yml",)),
        Store("nodered.settings", nodered / "config/config.yml", RESET, "Node-RED's settings: the place, the upload, "
              "the sharing block", reset="node_red_settings"),
        Store("nodered.data", nodered / "data", REMOVE, "Node-RED's own files and an editor's changes",
              contents=True, keep=NODE_RED_DATA_KEEP),
        Store("nodered.schema", nodered / "schema", KEEP, "the database's migrations", contents=True),
        Store("nodered.devices", var / "node-red-devices.last", KEEP, "the radar ports the last start passed"),
        Store("frigate.folder", frigate, REMOVE, "the installer's backups of Frigate's files", contents=True,
              only=BACKUPS),
        Store("frigate.env", frigate / "frigate.env", KEEP, "Frigate's environment: generated secrets"),
        Store("frigate.storage", frigate / "storage", REMOVE, "recordings, clips, snapshots, exports",
              contents=True),
        # Frigate keeps a camera's detection switch in .runtime_state.json, not in its settings file
        Store("frigate.config", frigate / "config", REMOVE, "Frigate's database, live switches, and the settings' "
              "backups", contents=True, keep=("config.yml", "model_cache", CORAL_LABELS)),
        Store("frigate.settings", frigate / "config/config.yml", RESET, "Frigate's settings",
              reset="frigate_settings"),
        Store("frigate.models", frigate / "config/model_cache", KEEP, "the detection models", contents=True),
        Store("code.services", code / "services", KEEP, "the installer's services", contents=True),
        Store("code.utils", code / "utils", KEEP, "helper scripts", contents=True),
        Store("code.revproxy", code / "revproxy", KEEP, "the web server's settings and pages", contents=True),
        Store("code.plate", code / "plate-recognizer", KEEP, "the Plate Recognizer add-on (a unit with it is "
              "refused)", contents=True),
        Store("code.tmp", code / "tmp", KEEP, "the drivers the installer builds (code only)", contents=True),
        # Updates
        Store("update.dir", layout.update_dir, REMOVE, "update logs, state, and work", contents=True,
              keep=("lock",)),
        Store("update.restore", var / "restore", REMOVE, "restore points", contents=True),
        Store("update.src", var / "src", KEEP, "source trees (code only)", contents=True),
        Store("update.venv", var / "venv", KEEP, "the updater's Ansible (code only)", contents=True),
        # Programs and the system
        Store("go2rtc", root / "var/lib/go2rtc", KEEP, "the camera streamer", contents=True),
        Store("images", root / "var/lib/containers", KEEP, "container images and their build cache",
              contents=True),
        Store("network.wifi", root / "etc/NetworkManager/system-connections", RESET, "saved Wi-Fi networks; the "
              "hotspot's stays", reset="wifi_networks"),
        Store("network.state", root / "var/lib/NetworkManager", REMOVE, "leases: the phones that joined the "
              "hotspot, and the networks the unit joined", contents=True, only=NM_STATE),
        *_numbered("network.settings", (root / "etc/NetworkManager/conf.d",
                                        root / "etc/NetworkManager/dnsmasq-shared.d"),
                   KEEP, "the installer's network settings", contents=True),
        Store("logs.journal", root / "var/log/journal", RESET, "the system's logs", reset="logs"),
        # Debian 13 keeps login records in two databases beside the older files; each is cut to nothing
        *_numbered("logs.logins", (root / "var/log/wtmp", root / "var/log/btmp", root / "var/log/lastlog",
                                   root / "var/lib/wtmpdb/wtmp.db", root / "var/lib/lastlog/lastlog2.db"),
                   RESET, "login records", reset="logs"),
        *_numbered("logs.first_boot", (root / "var/log/cloud-init.log", root / "var/log/cloud-init-output.log"),
                   REMOVE, "the first boot's logs"),
        # The card's first-boot files
        Store("first_boot.partition", boot, KEEP, "the boot partition: the firmware's own files"),
        Store("first_boot.user_data", boot / "user-data", RESET, "the first-boot settings: the bench login and the "
              "password hash", reset="first_boot"),
        Store("first_boot.network", boot / "network-config", REMOVE, "the first boot's network settings"),
        Store("first_boot.cache", root / "var/lib/cloud", REMOVE, "cloud-init's copy of the first-boot settings",
              contents=True),
        Store("first_boot.off", root / "etc/cloud/cloud-init.disabled", RESET, "cloud-init turned off for good",
              reset="first_boot"),
        # Accounts
        *_numbered("account.history", (home / name for name in HISTORY), REMOVE, "the system account's history"),
        # The keys open the unit until the answer, so they go in the last step
        Store("account.keys.1", home / ".ssh/authorized_keys", RESET, "the system account's SSH keys",
              reset="keys"),
        Store("account.keys.2", home / ".ssh/known_hosts", REMOVE, "the system account's known hosts"),
        Store("account.installer.1", home / ".tmsetup", REMOVE, "the installer's traces"),
        Store("account.installer.2", home / ".ansible", REMOVE, "the installer's traces"),
        Store("account.installer.3", home, REMOVE, "the installer's logs", contents=True, only=("tmsetup-*.log",)),
        Store("root.traces.1", root / "root/.bash_history", REMOVE, "root's traces"),
        Store("root.traces.2", root / "root/.ssh/authorized_keys", RESET, "root's SSH keys", reset="keys"),
        Store("root.traces.3", root / "root/.ansible", REMOVE, "root's traces"),
        Store("account.password", root / "etc/shadow", RESET, "the system account's password",
              reset="system_password"),
        Store("bench.login", root / "etc/sudoers.d", RESET, "the bench login's sudo rule", reset="bench_login"),
        Store("ssh", root / "etc/ssh", RESET, "SSH, turned off", reset="ssh"),
        *_numbered("system.kept", (root / "etc/systemd/journald.conf.d", root / "lib/firmware/hailo",
                                   root / "etc/localtime"), KEEP, "the installer's system settings"),
    ]
    return tuple(entries)


def _whole(entry: Store) -> bool:
    return entry.contents and ((entry.mark == REMOVE and not entry.only) or entry.mark == KEEP)


def speaks_for(path: Path, entries: Iterable[Store]) -> Store | None:
    """The entry that says what happens to path: one whose path is exactly it, or a folder the list takes as a whole
    (everything in it goes but its keep-list, or everything in it stays) with path inside it. The deepest wins."""
    found = None
    for entry in entries:
        if entry.path == path or (_whole(entry) and path.is_relative_to(entry.path)):
            if found is None or len(entry.path.parts) > len(found.path.parts):
                found = entry
    return found


def matches(name: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatch(name, pattern) for pattern in patterns)
