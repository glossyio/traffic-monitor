"""Status checks: each module's check groups, run with a timeout per group, into the report behind GET /status.

A check function takes a Context and returns its Checks. Checks never raise: one that raises or doesn't finish in
time becomes a single `unknown` check that names the exception class or the timeout, never its message, which could
hold a command's output or a secret.
"""

import logging
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from typing import Any, Literal, NamedTuple, TypeVar

from pydantic import BaseModel

Status = Literal["ok", "todo", "warn", "error", "unknown"]
STATUSES: tuple[Status, ...] = ("ok", "todo", "warn", "error", "unknown")
TIMEOUT = 5.0  # seconds for each group, and so for a whole report: the groups run at the same time
TTL = 5.0  # seconds a report is reused before the checks run again

T = TypeVar("T")

log = logging.getLogger(__name__)

_TODO_WARNED: set[str] = set()  # ids already logged as a to-do outside the steps, once per process
_TODO_WARNED_LOCK = threading.Lock()


class Fix(BaseModel):
    """What the UI offers for a check that isn't ok: restart a unit, check again, open a page, or a hint to read."""

    kind: Literal["restart", "rescan", "link", "hint"]
    text: str
    unit: str | None = None  # restart: the systemd unit
    href: str | None = None  # link: a path in tm-control's UI, such as /time, or another app's (external)
    external: bool = False  # link: href is another app's page behind the proxy, such as Frigate's, not tm-control's


class Page(BaseModel):
    """The page that controls a check, which the UI links to for an administrator."""

    text: str  # the page's name: "Cameras"
    href: str
    external: bool = False  # another app's page, not a route of the control app


class Check(BaseModel):
    id: str
    title: str
    status: Status  # `todo` only on the check of a required step: a setting nobody has made, never a fault
    detail: str
    fix: Fix | None = None
    page: Page | None = None  # set by the report, from the page table; a check function leaves it out


class Step(BaseModel):
    """One setup step: the check that says whether it is done, and its name for a page that lacks the check."""

    check: str
    title: str
    optional: bool = False


class Group(BaseModel):
    id: str
    title: str
    checks: list[Check]


class Report(BaseModel):
    generated_at: str  # ISO 8601 with the device's offset, to the second
    summary: dict[Status, int]  # every status, 0 when no check has it
    groups: list[Group]
    steps: list[Step] = []  # the setup steps in order, from one table
    steps_hidden: bool = False  # an administrator hid the list on the home page for the place in use
    steps_open: bool = False  # the list has work: a step to do, or one not ok at a place never finished


class Context:
    """What the check functions of one report share: the app's settings, manifest, and secrets, the state database (None
    where a check has no use for it), the sharing notice's current version (None where a check has no use for it), and
    probe results.

    `probe(key, fn)` runs fn once per report (a command's output, an app's status) for every check that asks for
    the same key; `probes` holds the results.

    `setup` is the setup poster's summary (whether a snapshot was gathered, and which names it flagged); None where a
    check has no use for it.

    `feed` is the feed recovery's summary (whether it will restart Frigate, did, or has stopped trying, and how long
    ago its last restart was); None while its thread isn't running.
    """

    def __init__(self, settings, manifest, secrets, state=None, notice_version=None, setup=None, feed=None):
        self.settings = settings
        self.manifest = manifest
        self.secrets = secrets
        self.state = state
        self.notice_version = notice_version
        self.setup = setup
        self.feed = feed
        self.probes: dict[str, Any] = {}
        self._errors: dict[str, Exception] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._locks_lock = threading.Lock()

    def probe(self, key: str, fn: Callable[[], T]) -> T:
        """fn's result, run by the first caller for this key; later callers wait for it, and an error is re-raised."""
        with self._locks_lock:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            if key in self._errors:
                raise self._errors[key]
            if key not in self.probes:
                try:
                    self.probes[key] = fn()
                except Exception as exc:
                    self._errors[key] = exc
                    raise
            return self.probes[key]


CheckFn = Callable[[Context], list[Check]]


class CheckGroup(NamedTuple):
    id: str
    title: str
    fns: list[CheckFn]


def _unknown(group: CheckGroup, fn: CheckFn, detail: str) -> Check:
    name = getattr(fn, "__name__", "check")
    return Check(id=f"{group.id}.{name}", title=name.replace("_", " ").capitalize(), status="unknown", detail=detail)


def run_group(group: CheckGroup, context: Context, timeout: float = TIMEOUT) -> Group:
    """Run the group's functions at the same time, each in a worker thread, and collect their checks in order.

    A function still running after `timeout` is left to finish on its own (the command runner's timeout bounds it).
    """
    checks: list[Check] = []
    pool = ThreadPoolExecutor(max_workers=max(1, len(group.fns)), thread_name_prefix=f"check-{group.id}")
    try:
        futures = [pool.submit(fn, context) for fn in group.fns]
        _, pending = wait(futures, timeout=timeout)
        for fn, future in zip(group.fns, futures):
            if future in pending:
                checks.append(_unknown(group, fn, f"The check didn't finish within {timeout:g} seconds."))
                continue
            try:
                result = future.result()
                if not isinstance(result, list) or not all(isinstance(check, Check) for check in result):
                    raise TypeError("a check function returns a list of Check")
            except Exception as exc:
                checks.append(_unknown(group, fn, f"The check failed ({type(exc).__name__})."))
            else:
                checks.extend(result)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return Group(id=group.id, title=group.title, checks=checks)


class StatusCache:
    """The status report, reused for `ttl` seconds so that page loads and polling don't re-run every probe.

    `prepare`, when given, runs before the checks of each report that isn't the cached one, so they see what it did
    (the Location module's reconcile). It holds up the report while it runs; an error in it is logged by its class
    name and the report goes on.

    `steps` are the setup steps; only their required checks may read `todo`, and any other `todo` becomes a warning
    (logged once for the id). `page_for` gives each check's page by its id (None: no page). `hidden` says whether the
    list is hidden, called once per fresh report; what it raises is logged by its class and read as False. `done`
    is called once per fresh report with whether every required step's check is `ok`, and answers whether the place in
    use has had its steps all done; what it raises is logged and read the same way. `expire()` makes the next report
    run the checks again, whatever its age.
    """

    def __init__(
        self,
        groups: list[CheckGroup],
        context_factory: Callable[[], Context],
        ttl: float = TTL,
        timeout: float = TIMEOUT,
        prepare: Callable[[], None] | None = None,
        steps: Sequence[Step] = (),
        page_for: Callable[[str], Page | None] | None = None,
        hidden: Callable[[], bool] | None = None,
        done: Callable[[bool], bool] | None = None,
    ):
        self.groups = list(groups)
        self.context_factory = context_factory
        self.ttl = ttl
        self.timeout = timeout
        self.prepare = prepare
        self.steps = list(steps)
        self.page_for = page_for
        self.hidden = hidden
        self.done = done
        self._lock = threading.Lock()  # one report at a time; requests that arrive meanwhile get its result
        self._report: Report | None = None
        self._at = 0.0

    def expire(self) -> None:
        """The next report() runs the checks, whatever the cached one's age."""
        with self._lock:
            self._at = 0.0
            self._report = None

    def _finish(self, check: Check, required: set[str]) -> Check:
        """The check as the report holds it: a to-do outside the required steps a warning, and its page."""
        changes: dict[str, Any] = {}
        if check.status == "todo" and check.id not in required:
            changes["status"] = "warn"
            with _TODO_WARNED_LOCK:
                first = check.id not in _TODO_WARNED
                _TODO_WARNED.add(check.id)
            if first:
                log.warning(
                    "the status report turned a to-do check that is not a required step into a warning: %s", check.id
                )
        if self.page_for is not None:
            changes["page"] = self.page_for(check.id)
        return check.model_copy(update=changes) if changes else check

    def report(self, force: bool = False) -> Report:
        with self._lock:
            if not force and self._report is not None and time.monotonic() - self._at < self.ttl:
                return self._report
            if self.prepare is not None:
                try:
                    self.prepare()
                except Exception as error:
                    log.warning("the status report's prepare step failed: %s", type(error).__name__)
            context = self.context_factory()
            # Every group at once, so a hung app that several groups ask about costs one timeout, not one per group.
            with ThreadPoolExecutor(max_workers=max(1, len(self.groups)), thread_name_prefix="status") as pool:
                groups = list(pool.map(lambda group: run_group(group, context, self.timeout), self.groups))
            required = {step.check for step in self.steps if not step.optional}
            groups = [group.model_copy(update={"checks": [self._finish(c, required) for c in group.checks]}) for group in groups]
            summary = dict.fromkeys(STATUSES, 0)
            for group in groups:
                for check in group.checks:
                    summary[check.status] += 1
            steps_hidden = False
            if self.hidden is not None:
                try:
                    steps_hidden = bool(self.hidden())
                except Exception as error:
                    log.warning("the status report's hidden hook failed: %s", type(error).__name__)
            by_id = {check.id: check.status for group in groups for check in group.checks}
            step_statuses = [by_id.get(id) for id in required]  # None: its check function failed
            all_ok = bool(required) and all(status == "ok" for status in step_statuses)
            done = False
            if self.done is not None:
                try:
                    done = bool(self.done(all_ok))
                except Exception as error:
                    log.warning("the status report's done hook failed: %s", type(error).__name__)
            steps_open = bool(required) and ("todo" in step_statuses or (not all_ok and not done))
            self._report = Report(
                generated_at=datetime.now().astimezone().isoformat(timespec="seconds"),
                summary=summary,
                groups=groups,
                steps=list(self.steps),
                steps_hidden=steps_hidden,
                steps_open=steps_open,
            )
            self._at = time.monotonic()
            return self._report
