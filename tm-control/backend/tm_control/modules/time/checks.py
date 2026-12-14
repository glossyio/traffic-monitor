"""The time check group: whether the device's clock can be right, and where its time comes from."""

from datetime import datetime

from tm_control.adapters import timedate
from tm_control.core.checks import Check, CheckGroup, Context, Fix
from tm_control.modules.apps import setup

# Before this, the clock was never set: a Pi keeps no time while it's off unless it has an RTC battery.
# POST /time refuses an earlier time too.
FLOOR = datetime.fromisoformat("2026-01-01T00:00:00Z")
# The clock chip and the clock may differ by this many seconds before they are said to disagree.
CHIP_SLACK = 3600
SET_IT = Fix(kind="link", text="Set the date and time", href="/time")


def clock(context: Context) -> list[Check]:
    """The unit's clock: its time is plausible (2026 or later), and, when no time source answers, its clock chip kept
    it. A clock that can't be trusted is to do on a unit being set up and a warning on one in service."""

    def check(status, detail, fix=None):
        return [Check(id="time.plausible", title="Clock", status=status, detail=detail, fix=fix)]

    def not_ok(detail):
        in_service = setup.unit_in_service(setup.counted(context))
        return check("warn" if in_service else "todo", detail, SET_IT)

    state = timedate.show()
    if state is None:
        return check("unknown", "The device's date and time couldn't be read.")
    now = datetime.fromisoformat(state.device_time)
    if now < FLOOR:
        return check("error", "The clock is wrong; set it on the Date and time page.", SET_IT)
    zone = f"Time zone {state.timezone}."
    if state.ntp.synchronized:
        return check("ok", f"Synchronized. {zone}")
    chip = timedate.chip_time()
    if chip is None:
        if not state.ntp.enabled:
            return check("ok", f"Set by hand. {zone}")
        return not_ok("No time source is reachable, so the clock runs on its own. Set the date and time, or join "
                      "Wi-Fi.")
    if chip < FLOOR.timestamp():
        return not_ok("The clock stopped while the unit was off, so it is behind by as long as the unit was off. "
                      "Set the date and time, or join Wi-Fi.")
    if abs(chip - int(now.timestamp())) > CHIP_SLACK:
        return not_ok("The clock and the unit's clock chip disagree. Set the date and time, or join Wi-Fi.")
    if state.ntp.enabled:
        return check("ok", f"No time source is reachable. The unit's clock has kept the time since it was last set. "
                           f"{zone}")
    return check("ok", f"The time service is off. The unit's clock has kept the time since it was last set. {zone}")


GROUP = CheckGroup("time", "Date and time", [clock])
