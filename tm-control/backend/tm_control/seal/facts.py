"""What the seal reads about a unit before and after it works. Every reader answers None when the question goes
unanswered, and the seal treats that as a refusal or a failure, never as a pass.

Root never opens state.sqlite: the seal reads it through `tm-control seal-facts`, a child that drops to the state's
owner as the other setup-code commands do. Nothing here opens tmdb.sqlite: Node-RED answers for it."""

import dataclasses
import json
import socket
from dataclasses import dataclass

from tm_control.adapters import frigate
from tm_control.adapters.nodered import NodeRed
from tm_control.adapters.yamlfile import read_config
from tm_control.core.auth import Device, Users
from tm_control.core.claim_cli import open_state
from tm_control.core.secrets import Secrets
from tm_control.core.settings import Settings
from tm_control.modules.apps import probes
from tm_control.modules.location.config import read_sharing
from tm_control.modules.location.places import Places
from tm_control.modules.sharing.consents import Consents
from tm_control.seal.stores import Layout

TM_CONTROL = "/usr/local/bin/tm-control"
USED_SPAN_SECONDS = 7 * 86400
FACTS_TIMEOUT = 60  # seconds: the child creates and migrates the state when there is none


@dataclass(frozen=True)
class StateFacts:
    claimed: bool
    users: int
    places: int
    located_places: int  # places with a location
    sharing_granted: bool  # Share data is granted for any target in the record
    setup_code_stored: bool


def hostname() -> str:
    return socket.gethostname()


def state_facts(settings: Settings) -> StateFacts:
    """Opens the state as its owner (claim_cli.open_state), so as root this drops root for good: run it in a child."""
    state = open_state(settings)
    device, places, consents = Device(state), Places(state).list(), Consents(state)
    return StateFacts(
        claimed=device.is_claimed(),
        users=len(Users(state).list()),
        places=len(places),
        located_places=sum(1 for place in places if place.lat is not None and place.lon is not None),
        sharing_granted=any(consents.granted(target, "share_data") for target in consents.targets()),
        setup_code_stored=device.setup_code_hash() is not None,
    )


def print_state_facts(settings: Settings) -> int:
    """The seal-facts command: one JSON line, exit 0."""
    print(json.dumps(dataclasses.asdict(state_facts(settings))))
    return 0


_TYPES = {field.name: field.type for field in dataclasses.fields(StateFacts)}


def read_state_facts(run) -> StateFacts | None:
    """Runs TM_CONTROL seal-facts as a child; None when it fails or answers anything but the six facts."""
    try:
        result = run([TM_CONTROL, "seal-facts"], timeout=FACTS_TIMEOUT)
    except OSError:
        return None
    if result.returncode != 0 or result.timed_out:
        return None
    try:
        found = json.loads(result.stdout)
    except ValueError:
        return None
    if not isinstance(found, dict) or set(found) != set(_TYPES):
        return None
    for name, kind in _TYPES.items():
        # bool is an int, so a whole number must not be a bool, and a bool must be one
        if type(found[name]) is not (bool if kind is bool else int) or (kind is int and found[name] < 0):
            return None
    return StateFacts(**found)


def upload_on(layout: Layout) -> bool | None:
    """thingsboard.enabled in Node-RED's config.yml; None when the file can't be read."""
    read = read_sharing(read_config(layout.codedir / "node-red-tm" / "config" / "config.yml"))
    return None if read is None else read[0].enabled


def event_span(settings: Settings) -> dict | None:
    """Node-RED's answer for the whole events table; None when it doesn't answer."""
    try:
        return NodeRed(Secrets(settings.secrets_dir).node_red_internal_token).event_span()
    except Exception:  # noqa: BLE001 - any failure to answer is the same unanswered question
        return None


def detection_on() -> bool | None:
    """Whether any camera has detection on in the config Frigate runs with, read past its API cache (a switch in its
    live view is kept in .runtime_state.json, not in its settings file). None when Frigate doesn't answer."""
    config = frigate.config()
    if config is None or not isinstance(config.get("cameras"), dict):
        return None
    found = False
    for camera in config["cameras"].values():
        detect = camera.get("detect") if isinstance(camera, dict) else None
        if not isinstance(detect, dict):
            return None
        found = found or detect.get("enabled") is True
    return found


def frigate_safe_mode() -> bool | None:
    """Whether Frigate started in safe mode (its settings didn't validate, so it runs with no cameras), as the Status
    page's check reads it from the config Frigate runs with. None when Frigate doesn't answer."""
    config = frigate.config()
    return None if config is None else probes.frigate_safe_mode(config)
