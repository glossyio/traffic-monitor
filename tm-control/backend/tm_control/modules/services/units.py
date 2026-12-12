"""The Traffic Monitor units that the Services list and the services checks show, and their state from systemd."""

import logging
import time
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel

from tm_control import fake
from tm_control.adapters import systemd
from tm_control.adapters.systemd import AutomaticRestart
from tm_control.core.checks import Fix

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Unit:
    unit: str
    title: str
    option: str | None = None  # the manifest option that installs it; None when every install has it
    restartable: bool = True  # tm-control can restart it (the unit is in tmsetup_tm_control_polkit)
    # The main process's exit status when the app restarts itself, which systemd counts in NRestarts like a failure,
    # and when it does that ("as <title> does when ...")
    restarts_itself_with: str | None = None
    restarts_itself_when: str | None = None
    # What to do when its own restarts come close together (RESTART_LOOP_SPACING); ends the Services row's loop wording
    restart_loop_hint: str = "Download the diagnostics on the Device page to see why."


# tm-control restarting itself is Cockpit's job, or the rescue console's; it isn't in the polkit list.
UNITS = [
    Unit("traffic-monitor.service", "Traffic Monitor pod"),
    # Saving Frigate's config, or restarting it from its own page, stops the container with SIGTERM (143). So does
    # `podman restart` by hand.
    Unit("frigate.service", "Frigate", restarts_itself_with="143",
         restarts_itself_when="its config is saved or it's restarted from its own page",
         restart_loop_hint="Check the Hardware group; if it's ok, download the diagnostics on the Device page."),
    Unit("node-red-tm.service", "Node-RED"),
    Unit("plate-recognizer.service", "Plate Recognizer", option="plate_recognizer"),
    Unit("go2rtc_server.service", "Camera streams (go2rtc)"),
    Unit("revproxy.service", "Web proxy (nginx)"),
    Unit("tm-control.service", "Control app", restartable=False),
]

# Units a check's fix may start that aren't rows in the Services list (they are in tmsetup_tm_control_polkit).
FIX_UNITS = ("tm-network-retry.service",)

PROPERTIES = ["LoadState", "ActiveState", "SubState", "NRestarts", "ActiveEnterTimestamp",
              "ActiveEnterTimestampMonotonic", "InvocationID"]
RUNNING = ("active", "reloading")


def units_for(manifest) -> list[Unit]:
    """UNITS without those whose option the manifest says is off (or doesn't list)."""
    return [unit for unit in UNITS if unit.option is None or manifest.options.get(unit.option, False)]


def restart_fix(unit_name: str) -> Fix | None:
    """The restart fix for a unit in UNITS, worded for the UI's button ("Restart Frigate"); None if it can't be
    restarted from here. Any check whose cure is a unit's restart uses it, so every such button reads the same."""
    unit = next((unit for unit in UNITS if unit.unit == unit_name), None)
    if unit is None or not unit.restartable:
        return None
    return Fix(kind="restart", text=f"Restart {unit.title}", unit=unit.unit)


class Service(BaseModel):
    unit: str
    title: str
    active_state: str  # systemd's ActiveState, or "unknown" when it couldn't be read
    sub_state: str
    since: str | None  # while running: when it became active, ISO 8601 with the device's offset
    restarts: int  # NRestarts: restarts after failures since it was last started by hand
    restartable: bool


def restart_or_log(unit: str) -> bool:
    """Restart the unit, as a background task after the response has been sent: restarting revproxy stops the nginx
    that carries it. A failure can only be logged, by its exit status (systemctl's stderr is no business of the log);
    the Status page shows the unit's state on its next refresh. Returns whether systemd took the request, for the feed
    recovery; the routes ignore it."""
    try:
        result = systemd.restart_unit(unit)
    except Exception as exc:
        log.error("systemctl restart %s failed (%s)", unit, type(exc).__name__)
        return False
    if result.returncode != 0 or result.timed_out:
        log.error("systemctl restart %s failed with exit status %s", unit, result.returncode)
        return False
    return True


def read_units(settings, units: list[Unit]) -> dict[str, dict[str, str]]:
    """PROPERTIES of each unit from systemd, or fake mode's states; a unit that couldn't be read is left out."""
    show = fake.show_units if settings.fake else systemd.show_units
    return show([unit.unit for unit in units], PROPERTIES)


def active_since(values: dict[str, str]) -> datetime | None:
    """When a running unit became active, in the device's time zone; None when it isn't running or has no time."""
    raw = values.get("ActiveEnterTimestamp", "")
    if values.get("ActiveState") not in RUNNING or not raw.startswith("@"):
        return None
    try:
        seconds = int(raw[1:])
    except ValueError:
        return None
    return datetime.fromtimestamp(seconds).astimezone() if seconds > 0 else None



def active_for(values: dict[str, str], now: float | None = None) -> float | None:
    """The seconds since an active unit became active; None when it isn't active or systemd gives no usable time.

    The time is systemd's ActiveEnterTimestampMonotonic: microseconds on CLOCK_MONOTONIC, compared with that clock
    now, so setting the device's clock (a unit with no clock battery gets its time minutes after boot) doesn't move
    it. Empty, 0, not a number, or later than now is no time."""
    if values.get("ActiveState") != "active":
        return None
    try:
        micros = int(values.get("ActiveEnterTimestampMonotonic", ""))
    except ValueError:
        return None
    if micros <= 0:
        return None
    now = time.clock_gettime(time.CLOCK_MONOTONIC) if now is None else now
    age = now - micros / 1_000_000
    return age if age >= 0 else None

SHOW_UNITS = "services.show_units"


def unit_states(context) -> dict[str, dict[str, str]]:
    """read_units for the install's units, once per status report for every check that needs a unit's state."""
    units = units_for(context.manifest)
    return context.probe(SHOW_UNITS, lambda: read_units(context.settings, units))


def restarts(values: dict[str, str]) -> int:
    try:
        return max(0, int(values.get("NRestarts", "")))
    except ValueError:
        return 0


# Seconds between two of a unit's own restarts under which they're a loop, not two saves. Frigate's watchdog restarts
# it every 35 to 45 s when a detector process keeps dying, and a person saving twice waits about 20 s for Frigate to
# answer between saves.
RESTART_LOOP_SPACING = 120

AUTOMATIC_RESTARTS = "services.automatic_restarts"


def automatic_restarts(context, unit_name: str) -> list[AutomaticRestart] | None:
    """systemd.automatic_restarts for the unit, once per status report; None in fake mode, which has no journal."""
    return context.probe(f"{AUTOMATIC_RESTARTS}.{unit_name}",
                         lambda: None if context.settings.fake else systemd.automatic_restarts(unit_name))


def restart_causes(context, unit: Unit, count: int) -> list[str] | None:
    """For each of the unit's last `count` automatic restarts, oldest first: "failure" when it didn't follow the exit
    the unit makes when it restarts itself; "loop" when it did, but came within RESTART_LOOP_SPACING of the counted
    automatic restart before it (whatever that one followed); "itself" otherwise. A restart from before the last
    hand restart isn't paired, so a single counted restart is never a loop. From PID 1's journal this boot, read once
    per report. None when the journal can't tell."""
    if unit.restarts_itself_with is None:
        return ["failure"] * count  # nothing to tell apart, so the journal isn't read
    restarts = automatic_restarts(context, unit.unit)
    if restarts is None or len(restarts) < count:
        return None
    causes = []
    first = len(restarts) - count
    for index in range(first, len(restarts)):
        restart = restarts[index]
        previous = restarts[index - 1] if index > first else None
        if restart.status != unit.restarts_itself_with:
            causes.append("failure")
        elif (previous is not None and None not in (previous.at, restart.at)
              and 0 <= restart.at - previous.at <= RESTART_LOOP_SPACING):
            causes.append("loop")
        else:
            causes.append("itself")
    return causes


def last_restart_cause(context, unit: Unit) -> str | None:
    """The restart_causes entry of the unit's last counted automatic restart; None when NRestarts is 0 or the journal
    can't tell."""
    count = restarts(unit_states(context).get(unit.unit) or {})
    if count == 0:
        return None
    causes = restart_causes(context, unit, count)
    return causes[-1] if causes else None


def restart_loop(context, unit: Unit) -> int | None:
    """The unit's NRestarts when it's above 0 and the last of its counted restarts was a loop; None otherwise."""
    if last_restart_cause(context, unit) != "loop":
        return None
    return restarts(unit_states(context).get(unit.unit) or {})


def service(unit: Unit, values: dict[str, str] | None) -> Service:
    if values is None:
        return Service(
            unit=unit.unit,
            title=unit.title,
            active_state="unknown",
            sub_state="",
            since=None,
            restarts=0,
            restartable=unit.restartable,
        )
    since = active_since(values)
    return Service(
        unit=unit.unit,
        title=unit.title,
        active_state=values.get("ActiveState", ""),
        sub_state=values.get("SubState", ""),
        since=since.isoformat(timespec="seconds") if since else None,
        restarts=restarts(values),
        restartable=unit.restartable,
    )
