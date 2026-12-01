"""What every signed-in user is told about an update: that one is running, was cut off, or ended within the last day,
and the Status page's one row about it. Both read the run only, never GitHub; the notice names the target's version and
a short commit and nothing else, so it can go to a viewer.

The device's clock can be wrong or jump. A run that ended in the future, or more than a day ago, gives no notice, and a
time that can't be read gives none either.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from tm_control.core.checks import Check, CheckGroup, Context, Fix
from tm_control.modules.update import run as runs
from tm_control.modules.update.run import Run

DAY = 86_400  # seconds a finished run is still told about
SOFTWARE_UPDATE = Fix(kind="link", text="Software update", href="/update")


class Notice(BaseModel):
    status: Literal["running", "ok", "failed", "interrupted", "cut_off"]
    version: str | None  # the target's version
    commit: str | None  # the first 7 characters of the target's commit
    at: str | None  # ok and failed: when it ended


def _recent(text: str | None, now: datetime) -> bool:
    moment = runs.when(text)
    return moment is not None and 0 <= (now - moment).total_seconds() <= DAY


def notice(run: Run | None, now: datetime) -> Notice | None:
    """The notice for the run, or None when there is nothing to say. `now` is an aware time."""
    if run is None:
        return None
    if run.status in ("ok", "failed"):
        if not _recent(run.finished_at, now):
            return None
    elif run.status == "interrupted":
        if not _recent(runs.last_stage_time(run), now):
            return None
    return Notice(
        status=run.status, version=run.to_version, commit=run.to_commit[:7] if run.to_commit else None,
        at=run.finished_at if run.status in ("ok", "failed") else None,
    )


def software_update(context: Context) -> list[Check]:
    def check(status, detail, fix=None):
        return [Check(id="update.run", title="Software update", status=status, detail=detail, fix=fix)]

    run = runs.read_folder(context.settings.update_dir)
    if run is not None and run.status == "running":
        target = run.to_version or (f"commit {run.to_commit[:7]}" if run.to_commit else None)
        name = f"An update to {target}" if target else "An update"
        return check(
            "ok",
            f"{name} is running. Apps can be slow until it ends, and the device stops answering for a few minutes "
            "while it switches.",
            SOFTWARE_UPDATE,
        )
    if run is not None and run.status == "cut_off":
        return check(
            "error", "An update was cut off while it was switching. Finish it on the Software update page.",
            SOFTWARE_UPDATE,
        )
    return check("ok", "No update is running.")


GROUP = CheckGroup("update", "Software update", [software_update])
