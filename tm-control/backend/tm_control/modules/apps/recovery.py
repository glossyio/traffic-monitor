"""The feed recovery: a background thread that restarts Frigate when a camera's feed has been stuck for STUCK_FOR
seconds (issue 288). Frigate's capture of a camera can stop and stay stopped, often after the clock steps ahead, and
nothing is counted until Frigate restarts.

Every INTERVAL seconds it takes one reading through feed.feed_states. A camera stuck on every reading for STUCK_FOR
seconds gets Frigate restarted, through restart_or_log as the Restart buttons do. A reading that shows the camera
working, or doesn't judge it (Frigate or go2rtc not answering, the camera turned off), starts its wait over. After a
restart it does nothing more until it has seen the feed work (a reading with a camera working and none stuck), and it
restarts Frigate at most RESTARTS_MAX times in any WINDOW, so it can't loop, even if a reading were always wrong.

Every wait is counted on the monotonic clock: the case this exists for is a clock that just jumped. Nothing here logs
or records a camera's name: a restart is one warning and one audit row (AUDIT_ACTION, no user, no detail), a restart
systemd didn't take is one error and no row (it still counts toward the limits), and a failed read is logged by its
exception's class once when it starts or its class changes, and once when it ends.
"""

import logging
import threading
import time
from collections.abc import Callable
from typing import NamedTuple

from tm_control.adapters import frigate, go2rtc
from tm_control.core.auth import Audit
from tm_control.modules.apps.feed import STUCK, WORKING, feed_states
from tm_control.modules.services.units import restart_or_log

log = logging.getLogger(__name__)

INTERVAL = 30  # seconds between readings
STUCK_FOR = 120  # seconds a camera is stuck on every reading before Frigate is restarted
RESTARTS_MAX = 3  # restarts in any WINDOW
WINDOW = 86400
NOTE_FOR = 86400  # how long the Cameras check says a restart happened
SETTLE = 60  # seconds after a restart before a stuck camera means the restart didn't help: the restart doesn't
             # wait, so a report can still see the Frigate that is stopping

WATCHING, WAITING, SPENT = "watching", "waiting", "spent"

FRIGATE = "frigate.service"
AUDIT_ACTION = "frigate.auto_restart"


class Summary(NamedTuple):
    state: str  # WATCHING: it will restart Frigate; WAITING: it did, and hasn't seen the feed work since;
                # SPENT: RESTARTS_MAX restarts in WINDOW, so it won't until one is older than that
    restarted_ago: float | None  # seconds since its last restart; None with none, or once it is older than
                                 # NOTE_FOR and the feed has been seen working since


def reading() -> dict[str, str]:
    """One reading through the adapters: Frigate's stats first, so a Frigate that doesn't answer costs one timeout."""
    stats = frigate.stats()
    if stats is None:
        return {}
    config = frigate.config()
    if config is None:
        return {}
    return feed_states(config, stats, go2rtc.streams())


def restart_frigate() -> bool:
    """restart_or_log(FRIGATE): the same restart the buttons make. Returns whether systemd took the request."""
    return restart_or_log(FRIGATE)


def record_restart(state) -> None:
    """One audit row: AUDIT_ACTION, no user, no detail."""
    Audit(state).record(None, AUDIT_ACTION)


class FeedRecovery:
    def __init__(
        self,
        read: Callable[[], dict[str, str]],
        restart: Callable[[], bool],
        record: Callable[[], None],
        clock: Callable[[], float] = time.monotonic,
        interval: float = INTERVAL,
    ):
        self._read = read
        self._restart = restart
        self._record = record
        self._clock = clock
        self._interval = interval
        self._stopped = threading.Event()
        self._lock = threading.Lock()  # guards everything below
        self._thread: threading.Thread | None = None
        self._since: dict[str, float] = {}  # camera -> when its unbroken run of stuck readings began
        self._restarts: list[float] = []  # when each restart within WINDOW was made
        self._last: float | None = None  # when the last restart was made, however long ago
        self._waiting = False  # it restarted Frigate and hasn't seen the feed work since
        self._failure: str | None = None  # the class name of the read failure last logged, until it ends

    def run_once(self) -> None:
        """Take one reading and do what follows from it. Never raises."""
        try:
            self._take()
            if self._due():
                self._restart_frigate()
        except Exception as error:  # noqa: BLE001: the thread must go on; a text could name a camera
            log.error("The feed recovery failed: %s", type(error).__name__)

    def _take(self) -> None:
        """Read, keep each stuck camera's run, and stop waiting once the feed is seen working."""
        failure = None
        try:
            states = self._read()
            states = states if isinstance(states, dict) else {}
        except Exception as error:  # noqa: BLE001: an unjudged reading; the text could name a camera or a URL
            states, failure = {}, type(error).__name__
        self._note(failure)
        now = self._clock()
        with self._lock:
            stuck = {name for name, state in states.items() if state == STUCK}
            self._since = {name: self._since.get(name, now) for name in stuck}
            if self._waiting and not stuck and any(state == WORKING for state in states.values()):
                self._waiting = False

    def _due(self) -> bool:
        """A camera has been stuck for STUCK_FOR, and neither a restart waits to be seen working nor are RESTARTS_MAX
        restarts younger than WINDOW."""
        now = self._clock()
        with self._lock:
            if not any(now - since >= STUCK_FOR for since in self._since.values()):
                return False
            return not self._waiting and not self._spent(now)

    def _spent(self, now: float) -> bool:
        """Called with the lock held."""
        self._restarts = [at for at in self._restarts if now - at < WINDOW]
        return len(self._restarts) >= RESTARTS_MAX

    def _restart_frigate(self) -> None:
        """Restart Frigate and, when systemd took the request, log and record it. Either way the restart counts (it
        waits to see the feed work, and toward RESTARTS_MAX), so a restart that keeps failing can't loop."""
        try:
            restarted = self._restart()
        except Exception as error:  # noqa: BLE001: the restart still counts; the text could name a unit's state
            restarted = False
            log.error("The feed recovery couldn't restart Frigate: %s", type(error).__name__)
        else:
            if not restarted:
                log.error("The feed recovery couldn't restart Frigate: systemctl failed")
        if restarted:
            try:
                self._record()
            except Exception as error:  # noqa: BLE001: the restart still counts; the text could name a path
                log.error("The feed recovery's record failed: %s", type(error).__name__)
            log.warning("Restarted Frigate: it had stopped reading a camera's stream for %d seconds", STUCK_FOR)
        with self._lock:
            self._last = self._clock()
            self._restarts.append(self._last)
            self._waiting = True
            self._since = {}

    def _note(self, failure: str | None) -> None:
        """Log a read failure's class when it starts or changes, and once when it ends."""
        with self._lock:
            before, self._failure = self._failure, failure
        if failure is not None and failure != before:
            log.warning("The feed recovery couldn't take a reading: %s", failure)
        elif failure is None and before is not None:
            log.info("The feed recovery takes readings again (it had failed: %s)", before)

    def summary(self) -> Summary:
        """What it will do, or did, for the Cameras check."""
        now = self._clock()
        with self._lock:
            state = WAITING if self._waiting else SPENT if self._spent(now) else WATCHING
            ago = None if self._last is None else now - self._last
            if ago is not None and ago > NOTE_FOR and not self._waiting:
                ago = None
            return Summary(state, ago)

    @property
    def started(self) -> bool:
        """start() has been called."""
        with self._lock:
            return self._thread is not None

    def start(self) -> None:
        """Run the loop on one daemon thread; a second call does nothing."""
        with self._lock:
            if self._thread is not None:
                return
            self._thread = threading.Thread(target=self._loop, name="feed-recovery", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stopped.set()

    def _loop(self) -> None:
        while not self._stopped.wait(self._interval):
            self.run_once()
