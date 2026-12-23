"""What stands in the way of starting an update, and what is only worth a warning. Only the checks that apply are
listed, in this order: the source, the add-on, a run in progress (the list ends there), a run cut off, then the five
rows that always show (internet, free storage, power, clock, a waiting restart), then a changed copy.

The page repeats two of tm-update's rules, because it doesn't import the installer's code: how much space an update
needs, and the flag that says a restart is waiting. `script/tests/test_update_check_rules.py` ties both.
"""

import os
from pathlib import Path

from ...adapters import network, sysinfo
from ...core.checks import Check, CheckGroup, Context, Fix, run_group
from ...core.manifest import Manifest
from ...core.settings import Settings
from ..system.checks import power_supply
from ..time.checks import clock as time_clock
from .run import Run
from .source import repo_of

RUN_THE_INSTALLER = Fix(kind="hint", text="Run the full installer by hand (bash script/tmsetup.sh).")
OPEN_THE_DEVICE_PAGE = Fix(kind="link", text="Device page", href="/device#power")

SPACE_BASE = 8_000_000_000  # bytes, before the database's share
REBOOT_REQUIRED = Path("/var/run/reboot-required")
CUT_OFF = "update.cut_off"


def space_needed(db_bytes: int) -> int:
    """8 GB plus 1.2 times the database, in whole bytes: tm-update's rule."""
    return SPACE_BASE + (db_bytes * 6 + 4) // 5


def _gb(n: int) -> str:
    return f"{n / 1e9:.1f} GB"


def _database_bytes(manifest: Manifest) -> int:
    """The database file's size by os.stat; the file is never opened. 0 when it isn't there."""
    try:
        return os.stat(Path(manifest.codedir) / "node-red-tm" / "db" / "tmdb.sqlite").st_size
    except OSError:
        return 0


def internet(context: Context) -> list[Check]:
    def check(status, detail):
        return [Check(id="update.internet", title="Internet", status=status, detail=detail)]

    answer = network.connectivity()
    if answer == "full":
        return check("ok", "Connected.")
    if answer in ("portal", "limited", "none"):
        return check(
            "warn",
            "The device doesn't seem to be connected to the internet. An update downloads the new version first.",
        )
    return check("unknown", "Whether the device is connected to the internet couldn't be read.")


def space(context: Context) -> list[Check]:
    def check(status, detail):
        return [Check(id="update.space", title="Free storage", status=status, detail=detail)]

    folder = context.settings.update_dir
    usage = sysinfo.disk(str(folder) if folder.is_dir() else "/")
    if usage is None:
        return check("unknown", "The device's free storage couldn't be read.")
    needed = space_needed(_database_bytes(context.manifest))
    if usage["free"] >= needed:
        return check("ok", f"{_gb(usage['free'])} free. The update needs {_gb(needed)}.")
    return check(
        "error",
        f"Only {_gb(usage['free'])} free. The update needs {_gb(needed)}. "
        "Free up space, for example by keeping Frigate's recordings for fewer days.",
    )


def power(context: Context) -> list[Check]:
    """The Status page's power row, as a warning at worst: a weak supply is worth a word, and the job copes."""
    return [
        row.model_copy(
            update={"id": "update.power", "title": "Power", "status": "warn" if row.status == "error" else row.status}
        )
        for row in power_supply(context)
    ]


def clock(context: Context) -> list[Check]:
    """The Date and time row; a clock before 2026 stays an error, because GitHub's certificate can't be checked. A
    setup step's to-do is a warning here: this row is no step."""
    return [
        row.model_copy(
            update={"id": "update.clock", "title": "Clock", "status": "warn" if row.status == "todo" else row.status}
        )
        for row in time_clock(context)
    ]


def restart(context: Context) -> list[Check]:
    def check(status, detail, fix=None):
        return [Check(id="update.restart", title="Restart waiting", status=status, detail=detail, fix=fix)]

    if REBOOT_REQUIRED.exists():
        return check(
            "error",
            "The device has a restart waiting from an earlier change. Restart it on the Device page, then come back.",
            OPEN_THE_DEVICE_PAGE,
        )
    return check("ok", "No restart is waiting.")


GROUP = CheckGroup("update", "Before you start", [internet, space, power, clock, restart])


def before_start(
    manifest: Manifest, run: Run | None, settings: Settings, probed: list[Check] | None = None
) -> list[Check]:
    """Every row that applies. `probed`, when given, stands in for the five rows that are probed (fake mode); a run
    in progress ends the list before anything is probed."""
    found = []
    if repo_of(manifest) is None:
        found.append(
            Check(
                id="update.source", title="Update source", status="error",
                detail="This device doesn't record where its updates come from, so it can't look for one.",
                fix=RUN_THE_INSTALLER,
            )
        )
    if manifest.options.get("plate_recognizer"):
        found.append(
            Check(
                id="update.addon", title="Plate Recognizer add-on", status="error",
                detail="The Plate Recognizer add-on is installed, and an update doesn't rebuild it.",
                fix=RUN_THE_INSTALLER,
            )
        )
    if run is not None and run.status == "running":
        found.append(
            Check(id="update.running", title="Update running", status="error", detail="An update is already running.")
        )
        return found
    if run is not None and run.status == "cut_off":
        found.append(
            Check(
                id=CUT_OFF, title="Update cut off", status="error",
                detail="An update was cut off while it was switching. Finish it before you start another.",
            )
        )
    if probed is not None:
        found.extend(probed)
    else:
        found.extend(run_group(GROUP, Context(settings, manifest, None)).checks)
    if manifest.git.modified:
        found.append(
            Check(
                id="update.modified", title="Installed files changed", status="warn",
                detail="Files in the installed version were changed by hand. An update replaces them.",
            )
        )
    return found


def blocks(checks: list[Check], *, retrying: bool) -> bool:
    """Whether any row is an error. A cut-off run's own row doesn't count when the start is its finish."""
    return any(check.status == "error" and not (retrying and check.id == CUT_OFF) for check in checks)
