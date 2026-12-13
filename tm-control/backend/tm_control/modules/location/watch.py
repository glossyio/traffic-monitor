"""The config watch: a background thread that makes the reconcile a status report makes (reconcile.unattended, with no
user) when the control app starts and whenever Node-RED's config.yml changes, so a file that tmsetup.sh -f or a hand
reset left without the place in use gets it back, with its headings, mountings, and a radar's two keys, with nobody
signed in.

Every INTERVAL seconds it reads the file's signature: its inode, size, and modification time in nanoseconds, or None
for a file that isn't there or can't be looked at. It makes a run at its first look, whatever the file holds, and at
every look where the signature differs from the one last handled. The signature handled is the one read before the run,
so the run's own save is looked at once more, and that second run finds nothing to write. Node-RED waits two seconds
after a change to the file before it sets a radar up, and a newer change in that time takes the older one's place, so a
reset file put right within a second usually never reaches the radar. There is no quiet period: it would lose that race.

On a unit nobody has claimed it marks the file as handled and makes no run: the claim reconciles by itself. While a
write holds reconcile_lock (unattended answers None) the file stays unhandled and the next look tries again. A run that
failed counts as handled, as it does for a status report; the next change, page, or report tries again. A look that
raised (the claim's read, or a run that raised past unattended) leaves the file unhandled. A claim that can't be read
is asked again at the next look; that read is not a run and isn't counted. At most RUNS_MAX runs, those that raised
among them, are made in any WINDOW, on the monotonic clock, so a file that something keeps rewriting can't keep
Node-RED reloading.

Nothing here logs a coordinate, an id, or anything read from the file: a failure is logged by its class name only, once
when it starts or its class changes (a warning) and once when a run next goes through (info), and the limit by its
counts, once each time it is reached. A run that goes through logs nothing, because every save from a page is followed
by one.
"""

import logging
import os
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

INTERVAL = 0.5  # seconds between looks: inside Node-RED's two seconds with about a second to spare
RUNS_MAX = 20  # runs, those that raised among them, in any WINDOW
WINDOW = 60.0  # seconds


def signature(path: Path) -> tuple[int, int, int] | None:
    """What a change shows in: the inode, the size, and the time in nanoseconds. None for a file that isn't there or
    can't be looked at."""
    try:
        found = os.stat(path)
    except OSError:
        return None
    return found.st_ino, found.st_size, found.st_mtime_ns


class ConfigWatch:
    def __init__(
        self,
        path: Path,
        claimed: Callable[[], bool],
        run: Callable[[], tuple[str | None, str | None] | None],
        interval: float = INTERVAL,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._path = path
        self._claimed = claimed
        self._run = run  # reconcile.unattended's shape: None when a write held the lock, else (places, sharing)
        self._interval = interval
        self._clock = clock
        self._stopped = threading.Event()
        self._lock = threading.Lock()  # guards _thread; run_once is only called from the watch's own thread
        self._thread: threading.Thread | None = None
        self._seen: object = object()  # the signature last handled; a private object, so the first look differs
        self._runs: deque[float] = deque()  # when each run within WINDOW was made, those that raised among them
        self._waiting = False  # RUNS_MAX was reached and has been logged
        self._failure: str | None = None  # the class name of the failure last logged, until a run goes through

    def run_once(self) -> bool:
        """One look at the file. True when it made a run. Never raises."""
        now = signature(self._path)
        if now == self._seen:  # self._seen starts as a private object(), so the first look always differs
            return False
        try:
            claimed = self._claimed()
        except Exception as error:  # noqa: BLE001: the thread must go on; the text could hold what the file does
            self._note(type(error).__name__)  # not a run: nothing to count, and the next look asks again
            return False
        if not claimed:
            self._seen = now  # the claim reconciles by itself
            return False
        if self._spent():
            return False
        try:
            result = self._run()
        except Exception as error:  # noqa: BLE001: likewise
            self._runs.append(self._clock())
            self._note(type(error).__name__)
            return False
        if result is None:  # a write holds the lock: the next look tries again
            return False
        self._runs.append(self._clock())
        self._seen = now  # as read before the run, so the run's own save is looked at once more
        self._note(result[0] or result[1])
        return True

    def _spent(self) -> bool:
        """Whether RUNS_MAX runs were made in the last WINDOW; warns once each time that starts."""
        now = self._clock()
        while self._runs and now - self._runs[0] >= WINDOW:
            self._runs.popleft()
        spent = len(self._runs) >= RUNS_MAX
        if spent and not self._waiting:
            log.warning("%d reconciles of config.yml in %d seconds: the next one waits", RUNS_MAX, int(WINDOW))
        self._waiting = spent
        return spent

    def _note(self, failure: str | None) -> None:
        """Log a failure's class when it starts or changes, and once when a run next goes through. `failure` is the
        class name of this look's failure, or None when its run went through."""
        before, self._failure = self._failure, failure
        if failure is not None and failure != before:
            log.warning("The reconcile after a change to config.yml failed: %s", failure)
        elif failure is None and before is not None:
            log.info("The reconcile after a change to config.yml works again (it had failed: %s)", before)

    @property
    def started(self) -> bool:
        """start() has been called."""
        with self._lock:
            return self._thread is not None

    def start(self) -> None:
        """Run the loop on one daemon thread; a second call does nothing. Its first look comes at once."""
        with self._lock:
            if self._thread is not None:
                return
            self._thread = threading.Thread(target=self._loop, name="config-watch", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stopped.set()

    def _loop(self, wait: Callable[[float], object] | None = None) -> None:
        wait = wait or self._stopped.wait
        while not self._stopped.is_set():
            self.run_once()
            wait(self._interval)
