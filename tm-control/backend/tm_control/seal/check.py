"""The seal's check of its own work, after the apps have started again and before the card: the unit must be as a
fresh install is. Each failure is a fixed sentence that names no value, and a question nothing answers is a failure,
never a pass."""

import os
import pwd
import stat
from pathlib import Path

from tm_control.adapters import network
from tm_control.core.manifest import Manifest
from tm_control.core.secrets import ENTERED_SECRETS, THINGSBOARD_ACCESS_TOKEN, Secrets
from tm_control.core.settings import Settings
from tm_control.seal import accounts, facts
from tm_control.seal.stores import Layout
from tm_control.seal.wipe import user_data_scrubbed

STATE_UNREAD = "The seal couldn't read the control app's records after the apps started."
CLAIMED = "The control app is claimed."
NO_CODE_STORED = "The control app has no setup code stored."
NO_CODE_FILE = "The setup code's file isn't there, or isn't root's alone."
ACCOUNT_LEFT = "The control app still has an account."
PLACE_LEFT = "The control app still has a place."
SPAN_UNREAD = "Node-RED didn't answer, so the seal can't tell whether its database is empty."
EVENTS_LEFT = "Node-RED's database still has events."
WIFI_UNREAD = "The seal couldn't read this unit's saved Wi-Fi networks."
WIFI_LEFT = "A saved Wi-Fi network is still there."
HOTSPOT_UNREAD = "The seal couldn't read the hotspot's profile."
NO_HOTSPOT = "The hotspot's profile is missing."
TOKEN_CHANGED = "The access token isn't as it was before the seal."
FILE_UNREAD = "The seal couldn't read Node-RED's settings."
UPLOAD_ON = "The upload is turned on in Node-RED's settings."
GRANT_LEFT = "The control app still records a sharing choice."
FRIGATE_SILENT = "Frigate didn't answer, so the seal can't tell whether detection is off."
DETECTION_ON = "A camera has detection turned on in Frigate."
USER_DATA_LEFT = "user-data on the boot partition isn't the five lines the seal writes."
NETWORK_CONFIG_LEFT = "The boot partition still has a network-config."
SHADOW_UNREAD = "The seal couldn't read the accounts' passwords."


def after_start(layout: Layout, manifest: Manifest, settings: Settings, *, token_was_set: bool,
                bench_login: str | None, run, accounts_list=pwd.getpwall) -> list[str]:
    """What isn't right; [] is a pass."""
    found = []
    state = facts.read_state_facts(run)
    if state is None:
        found.append(STATE_UNREAD)
    else:
        if state.claimed:
            found.append(CLAIMED)
        if not state.setup_code_stored:
            found.append(NO_CODE_STORED)
        if state.users:
            found.append(ACCOUNT_LEFT)
        if state.places:
            found.append(PLACE_LEFT)
    if not _root_only(layout.setup_code_file):
        found.append(NO_CODE_FILE)
    span = facts.event_span(settings)
    if span is None or not isinstance(span.get("event_count"), int) or isinstance(span["event_count"], bool):
        found.append(SPAN_UNREAD)
    elif span["event_count"]:
        found.append(EVENTS_LEFT)
    found += _network(manifest)
    secrets = Secrets(layout.secrets_dir)
    if secrets.is_set(THINGSBOARD_ACCESS_TOKEN) != token_was_set:
        found.append(TOKEN_CHANGED)
    found += [f"The {name} secret is set." for name in ENTERED_SECRETS
              if name != THINGSBOARD_ACCESS_TOKEN and secrets.is_set(name)]
    upload = facts.upload_on(layout)
    if upload is None:
        found.append(FILE_UNREAD)
    elif upload:
        found.append(UPLOAD_ON)
    if state is not None and state.sharing_granted:
        found.append(GRANT_LEFT)
    detection = facts.detection_on()
    if detection is None:
        found.append(FRIGATE_SILENT)
    elif detection:
        found.append(DETECTION_ON)
    user_data = layout.boot_dir / "user-data"
    if os.path.lexists(user_data) and not user_data_scrubbed(user_data):
        found.append(USER_DATA_LEFT)
    if os.path.lexists(layout.boot_dir / "network-config"):
        found.append(NETWORK_CONFIG_LEFT)
    found += _accounts(layout, manifest, bench_login, accounts_list())
    return found


def _root_only(path: Path) -> bool:
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600 and info.st_size > 0


def _network(manifest: Manifest) -> list[str]:
    found = []
    saved = network.saved_wifi()
    if saved is None:
        found.append(WIFI_UNREAD)
    elif saved:
        found.append(WIFI_LEFT)
    hotspot = network.hotspot(manifest.network.hotspot_profile)
    if hotspot is None:
        found.append(HOTSPOT_UNREAD)
    elif hotspot is False:
        found.append(NO_HOTSPOT)
    return found


def _accounts(layout: Layout, manifest: Manifest, bench_login: str | None, entries) -> list[str]:
    found = []
    try:
        fd = os.open(layout.root / "etc" / "shadow", os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, encoding="utf-8") as handle:
            shadow = handle.read()
    except (OSError, UnicodeDecodeError):
        found.append(SHADOW_UNREAD)
    else:
        others = [name for name in accounts.working_passwords(shadow) if name != manifest.installing_user]
        if others:
            found.append(f"An account other than the system account has a password that works: {', '.join(others)}.")
        empty = accounts.empty_passwords(shadow)
        if empty:
            found.append(f"An account has an empty password, which lets some logins in without one: "
                         f"{', '.join(empty)}.")
    homes = [layout.root / Path(entry.pw_dir).relative_to("/") for entry in entries
             if entry.pw_name != bench_login and Path(entry.pw_dir).is_absolute()]
    left = accounts.key_files(layout, homes)
    if left:
        found.append(f"An SSH key file is left for an account other than the bench login: "
                     f"{', '.join(str(path) for path in left)}.")
    return found
