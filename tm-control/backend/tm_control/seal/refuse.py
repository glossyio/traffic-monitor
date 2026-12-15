"""What the seal refuses. Every refusal is decided while the apps still run and before anything is removed; this
module reads only. Its sentences are fixed text: they name an account, a secret, or a file the seal looked for, and
never quote a file's content or a secret's value."""

import os
import pwd
import stat

from ruamel.yaml import YAML

from tm_control.adapters import network
from tm_control.adapters.yamlfile import read_config, read_text
from tm_control.core.manifest import Manifest
from tm_control.core.secrets import Secrets, read_hotspot_password
from tm_control.core.settings import Settings
from tm_control.seal import accounts as account_files
from tm_control.seal import facts, wipe
from tm_control.seal.facts import USED_SPAN_SECONDS, StateFacts
from tm_control.seal.stores import FRIGATE_COPY, NODE_RED_COPY, Layout, stores

REGULAR_UIDS = range(1000, 60000)  # Debian's range for accounts people log in with

WRONG_NAME = "The name given isn't this unit's name. Give the name printed on its card: --name <this unit's name>."
UNFIT_HOSTNAME = "This unit's hostname isn't one the seal can write into the first-boot settings."
FAKE_MODE = "This is the control app's fake mode, not a unit."
UPDATING = "An update is part-way through on this unit. Let it finish, or restart the unit, then run the seal again."
PLATE_RECOGNIZER = "This unit has the Plate Recognizer add-on, which the seal doesn't handle."
NO_COPIES = ("This unit has no as-installed copy of its settings. Run the installer with -f, which makes one (and "
             "overwrites the unit's settings), then run the seal again.")
ON_WIFI = ("This unit is joined to a Wi-Fi network, and the seal forgets saved networks. Use a network cable or the "
           "unit's own hotspot.")
WIFI_UNREAD = "The seal couldn't read this unit's Wi-Fi networks."
CARD_WIFI = "This card was written with a Wi-Fi network. Write the card without one."
SYSTEM_ACCOUNT = ("The system account {name} is missing, or is root, the control app's own account, or the bench "
                  "login. Run the seal on a unit installed with its system account as the installing user.")
LOCATED = "This unit looks used: a place has a location."
SHARING = "This unit looks used: sharing is turned on."
SPANNED = "This unit looks used: its events span more than seven days."
STATE_UNREAD = "The seal couldn't read the control app's records, so it can't tell whether this unit was used."
FILE_UNREAD = "The seal couldn't read Node-RED's settings, so it can't tell whether this unit was used."
SPAN_UNREAD = "Node-RED didn't answer, so the seal can't tell how long this unit has recorded."
SHADOW_UNREAD = "The seal couldn't read the accounts' passwords."
LOCK = "Lock it with sudo passwd -l <name>, then run the seal again."
HOTSPOT_UNREAD = "The seal couldn't read the hotspot's profile."
NO_HOTSPOT = ("This unit has no hotspot profile, and its new owner needs the hotspot. Run the installer with -t wifi, "
              "which makes it, then run the seal again.")
NO_HOTSPOT_PASSWORD = ("The hotspot's password isn't stored on this unit, and the card prints it. Run the installer "
                       "with -t wifi, then run the seal again.")
USED_UNIT = "To seal a unit that was used on purpose, such as a demonstration unit, add --used-unit."


def signs_of_use(state: StateFacts | None, upload: bool | None, span: dict | None) -> list[str]:
    signs = []
    if state is None:
        signs.append(STATE_UNREAD)
    elif state.located_places:
        signs.append(LOCATED)
    if upload is None:
        signs.append(FILE_UNREAD)
    if (state is not None and state.sharing_granted) or upload:
        signs.append(SHARING)
    if span is None or not isinstance(span.get("event_count"), int):
        signs.append(SPAN_UNREAD)
    elif span["event_count"] and _spanned(span):
        signs.append(SPANNED)
    return signs


def _spanned(span: dict) -> bool:
    first, last = span.get("first_event"), span.get("last_event")
    numbers = all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in (first, last))
    return numbers and last - first > USED_SPAN_SECONDS


def _copy_ok(path) -> bool:
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return False
    except OSError:
        return False
    return read_config(path).data is not None


def refusals(layout: Layout, manifest: Manifest, settings: Settings, *, name: str, bench_login: str | None,
             used_unit: bool, run, accounts=pwd.getpwall) -> list[str]:
    """Every sentence that applies, in a fixed order. Reads only: it stops, removes, and writes nothing."""
    found = []
    if name.strip().lower() != facts.hostname().strip().lower():
        found.append(WRONG_NAME)
    if not wipe.HOSTNAME.fullmatch(facts.hostname()):
        found.append(UNFIT_HOSTNAME)
    if settings.fake:
        found.append(FAKE_MODE)
    if (layout.update_dir / "resume.json").exists():
        found.append(UPDATING)
    if manifest.options.get("plate_recognizer"):
        found.append(PLATE_RECOGNIZER)
    secrets = Secrets(layout.secrets_dir)
    for entry in stores(layout):
        if entry.empty and secrets.is_set(entry.path.name):
            found.append(f"The {entry.path.name} secret is set on this unit. Clear it, then run the seal again.")
    if not all(_copy_ok(layout.as_installed_dir / copy) for copy in (FRIGATE_COPY, NODE_RED_COPY)):
        found.append(NO_COPIES)
    entries = accounts()
    # the last step removes the SSH keys of each, after it has removed the bench login and its home
    homes = account_files.homes(layout, [entry for entry in entries if entry.pw_name != bench_login])
    linked = [*wipe.links_in_place(layout), *account_files.linked_key_folders(layout, homes)]
    found += [f"{path} is a link where the seal expects a folder. Put the folder back, then run the seal again."
              for path in dict.fromkeys(linked)]
    found += _account_refusals(manifest, bench_login, entries)
    found += _password_refusals(layout, manifest)
    found += _wifi_refusals(manifest)
    found += _hotspot_refusals(layout, manifest)
    if _card_has_network(layout):
        found.append(CARD_WIFI)
    if not used_unit:
        signs = signs_of_use(facts.read_state_facts(run), facts.upload_on(layout), facts.event_span(settings))
        if signs:
            found += [*signs, USED_UNIT]
    return found


def _account_refusals(manifest: Manifest, bench_login: str | None, entries) -> list[str]:
    found = []
    by_name = {entry.pw_name: entry for entry in entries}
    system, owner = manifest.installing_user, manifest.codeowner
    if system not in by_name or system in ("root", owner) or by_name[system].pw_uid == 0 or system == bench_login:
        found.append(SYSTEM_ACCOUNT.format(name=system))
    if bench_login is not None and (bench_login not in by_name or bench_login in ("root", owner)
                                    or by_name[bench_login].pw_uid == 0):
        found.append(f"--bench-login {bench_login} names no account the seal can remove: it is missing, root, or the "
                     "control app's own account.")
    others = sorted(entry.pw_name for entry in entries if entry.pw_uid in REGULAR_UIDS
                    and entry.pw_name not in (system, owner, bench_login))
    if others:
        found.append(f"This unit has other accounts: {', '.join(others)}. Name the bench login with --bench-login, "
                     "or remove the others, then run the seal again.")
    return found


def _password_refusals(layout: Layout, manifest: Manifest) -> list[str]:
    """What the check after the wipe reads in /etc/shadow, which the seal changes only in its last step: refused now,
    before anything is removed."""
    shadow = account_files.read_shadow(layout)
    if shadow is None:
        return [SHADOW_UNREAD]
    found = []
    others = [name for name in account_files.working_passwords(shadow) if name != manifest.installing_user]
    if others:
        found.append(f"An account other than the system account has a password that works: {', '.join(others)}. "
                     f"{LOCK}")
    empty = account_files.empty_passwords(shadow)
    if empty:
        found.append(f"An account has an empty password, which lets some logins in without one: {', '.join(empty)}. "
                     f"{LOCK}")
    return found


def _hotspot_refusals(layout: Layout, manifest: Manifest) -> list[str]:
    """The hotspot's profile and stored password, which the seal keeps as they are: refused now if the check after the
    wipe would find them missing."""
    hotspot = network.hotspot(manifest.network.hotspot_profile)
    if hotspot is None:
        return [HOTSPOT_UNREAD]
    if hotspot is False:
        return [NO_HOTSPOT]
    if hotspot.key_mgmt and not read_hotspot_password(layout.secrets_dir):
        return [NO_HOTSPOT_PASSWORD]
    return []


def _card_has_network(layout: Layout) -> bool:
    """Whether the boot partition's network-config holds anything but comments: a network written on the card, kept
    by cloud-init where forgetting NetworkManager's profiles may not reach it. Imager writes one of comments only when
    no network is set. A file that can't be read or parsed counts as one."""
    path = layout.boot_dir / "network-config"
    if not os.path.lexists(path):
        return False
    try:
        return YAML(typ="safe", pure=True).load(read_text(path)) is not None
    except Exception:  # noqa: BLE001 - unreadable, not a regular file, or not YAML: the seal can't tell
        return True


def _wifi_refusals(manifest: Manifest) -> list[str]:
    saved = network.saved_wifi()
    active = network.active_uuid(manifest.network.wifi_device)
    if saved is None or active is None:
        return [WIFI_UNREAD]
    if active and active in {profile.uuid for profile in saved}:
        return [ON_WIFI]
    return []
