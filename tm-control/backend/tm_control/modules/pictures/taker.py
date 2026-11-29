"""The taker: a background thread that takes a reference picture of a camera at a place an administrator opted in,
ten minutes after the last change to it, once nobody is in view, and again in daylight.

A take waits in `picture_takes` (takes.py), one per place and camera. At each look (every TICK seconds) every take
that is due is tried, by the spec's items 24 to 29:

- It is dropped when it belongs to another power-on, its place isn't in use or isn't opted in, or the camera's entry
  is gone or off.
- At the ceiling, with no pair from `shoot` (a NoShot), or when the try fails with an error, it tries again in RETRY
  seconds; a first picture's take gives up after FAILING_FOR of such tries in a row, and stays. A take that gave up
  is never tried again, but each look drops it by the rule above, and an administrator's keep of that camera at that
  place drops it too.
- A first picture's pair is stored when it is clear or unchecked, and when a person has been in view for PERSON_FOR;
  else it is discarded and the take tries again in RETRY.
- A first picture kept outside the daylight window (window.py) turns its take into a daylight round for it, in the
  same transaction that stores it; the round looks every RETRY, tries in the window, replaces the picture by the rule
  in `_round`, and ends when the window closes. A replacement never gets a round.

A picture is stored only if, inside the store's transaction, the take's row is as it was when the try began and the
place is still in use and opted in (`_still_waits`), so a take in flight when the switch goes off, the place changes,
or a new change moves it stores nothing. Waits are counted on the boot clock; the window is read from the wall clock
at each look.

Nothing here logs a camera, place, id, mark, object, or an error's text: a failure is logged by its exception's class
only, once when it starts or changes and once when it ends, as the setup poster does.
"""

import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import replace

from tm_control.core.auth import Audit, _writing
from tm_control.modules.cameras import shoot as shooting
from tm_control.modules.cameras.reference import Shot, mark_of
from tm_control.modules.location.access import load_config
from tm_control.modules.location.places import Places, Survey
from tm_control.modules.pictures import store, window
from tm_control.modules.pictures.clock import Clock
from tm_control.modules.pictures.store import Stored
from tm_control.modules.pictures.takes import Take, Takes

log = logging.getLogger(__name__)

WAIT = 600.0  # seconds after the last change before a take is tried
RETRY = 300.0  # seconds to the next try or look
PERSON_FOR = 3600.0  # once a person has been in view this long, the next pair is kept, marked
FAILING_FOR = 86400.0  # a first picture's take with no pair for this long gives up
TICK = 30.0  # seconds between looks

# A take's row as its try began: what a new start, a give-up, or a round's end would change (R3).
_SAME = "survey_id = ? AND camera = ? AND boot_id = ? AND reason = ? AND due = ? AND replaces IS ?"
_UNCHANGED = object()  # a look with nothing due: the failure noted stays as it is


def _same(take: Take) -> tuple:
    return (take.survey_id, take.camera, take.boot_id, take.reason, take.due, take.replaces)


def _still_waits(con: sqlite3.Connection, take: Take) -> bool:
    """Item 25's check, inside the store's transaction: the take's row is as it was when its try began, and its place
    is in use with its flag on."""
    if con.execute(f"SELECT 1 FROM picture_takes WHERE gave_up = 0 AND {_SAME}", _same(take)).fetchone() is None:
        return False
    row = con.execute(
        "SELECT keep_pictures FROM surveys WHERE id = ? AND status = 'in_use'", (take.survey_id,)
    ).fetchone()
    return row is not None and row["keep_pictures"] == 1


def _after_restart(take: Take, boot_id: str) -> Callable[[sqlite3.Connection], bool]:
    """Item 27's mark, worked out in the store's transaction before the row goes in: this power-on isn't the one of
    the place's last deploy, opt-in, or mounting save, and the camera has no automatic picture at the place from it."""

    def decide(con: sqlite3.Connection) -> bool:
        place = con.execute("SELECT pictures_boot_id FROM surveys WHERE id = ?", (take.survey_id,)).fetchone()
        if place is not None and place["pictures_boot_id"] == boot_id:
            return False
        found = con.execute(
            "SELECT 1 FROM pictures WHERE survey_id = ? AND camera = ? AND boot_id = ? AND reason != 'manual' LIMIT 1",
            (take.survey_id, take.camera, boot_id),
        ).fetchone()
        return found is None

    return decide


class Taker:
    def __init__(
        self,
        app_state,
        clock: Clock,
        *,
        wait: float = WAIT,
        retry: float = RETRY,
        person_for: float = PERSON_FOR,
        failing_for: float = FAILING_FOR,
        tick: float = TICK,
        zone: Callable[[], str | None],
    ):
        self._app = app_state
        self._clock = clock
        self._wait_for = wait
        self._retry = retry
        self._person_for = person_for
        self._failing_for = failing_for
        self._tick = tick
        self._zone = zone  # the device clock's time zone
        self._takes = Takes(app_state.state)
        self._places = Places(app_state.state)
        self._stopped = threading.Event()
        self._lock = threading.Condition()  # guards everything below; the loop waits on it
        self._now = False  # a wake() came: the current wait ends at once
        self._thread: threading.Thread | None = None
        self._failure: str | None = None  # the class name of the failure last logged, until it ends

    # Starting a take

    def request(self, survey_id: str, cameras: Iterable[str], reason: str) -> None:
        """Start (or move) a take for each camera at the place, due WAIT from now (Takes.start's rules)."""
        boot_id = self._clock.boot_id()
        due = self._clock.boot() + self._wait_for
        for camera in dict.fromkeys(cameras):
            self._takes.start(survey_id, camera, reason, boot_id, due)

    def sweep(self) -> int:
        """Drop every take from another power-on; how many."""
        return self._takes.drop_other_boots(self._clock.boot_id())

    # A look

    def step(self) -> None:
        """One look at every due take. Never raises: a failure is noted by its class (see _note)."""
        try:
            failure = self._look()
        except Exception as error:  # noqa: BLE001: the loop must go on; the text could name a camera
            failure = type(error).__name__
        if failure is not _UNCHANGED:
            self._note(failure)

    def _look(self):
        now = self._clock.boot()
        due = self._takes.due(now)
        gave_up = [take for take in self._takes.waiting() if take.gave_up]
        if not due:
            # No take is tried, so the failure noted stays as it is, whatever happens to the ones that gave up.
            try:
                if gave_up:
                    self._sift(gave_up, *self._facts())
            except Exception:  # noqa: BLE001: left for the next look, as with an unreadable config.yml (R9)
                pass
            return _UNCHANGED
        boot_id, place, enabled = self._facts()  # config.yml unreadable: nothing is tried or dropped this look
        self._sift(gave_up, boot_id, place, enabled)
        failure = None
        for take in due:
            failure = self._try(take, now, boot_id, place, enabled) or failure
        return failure

    def _facts(self) -> tuple[str, Survey | None, set[str]]:
        """This boot's id, the place in use, and the cameras whose entry is on; raises when config.yml can't be read."""
        boot_id = self._clock.boot_id()
        config = load_config(self._app)
        enabled = {entry.name for entry in config.cameras() if entry.enabled}
        return boot_id, self._places.in_use(), enabled

    @staticmethod
    def _belongs(take: Take, boot_id: str, place: Survey | None, enabled: set[str]) -> bool:
        """Item 24.1: the take is of this boot, at the place in use with its flag on, of a camera whose entry is on."""
        return (take.boot_id == boot_id and place is not None and place.id == take.survey_id and place.keep_pictures
                and take.camera in enabled)

    def _sift(self, gave_up: list[Take], boot_id: str, place: Survey | None, enabled: set[str]) -> None:
        """Drop each take that gave up and no longer belongs (item 24.1). None is tried: one that gave up tries no
        more, even when its camera sends again (item 24.5)."""
        for take in gave_up:
            if not self._belongs(take, boot_id, place, enabled):
                self._drop(take)

    def _try(self, take: Take, now: float, boot_id: str, place: Survey | None, enabled: set[str]) -> str | None:
        """Item 24 for one take; the class name of what raised, or None."""
        if not self._belongs(take, boot_id, place, enabled):
            self._drop(take)
            return None
        if take.reason == "daylight":
            return self._round(take, now, boot_id, place)
        return self._first(take, now, boot_id, place)

    def _first(self, take: Take, now: float, boot_id: str, place: Survey) -> str | None:
        again = replace(take, due=now + self._retry)
        try:
            shot = self._shoot(take)
            if shot is None:
                self._save(take, self._failing(again, now))
                return None
            again = replace(again, failing_since=None)  # a pair breaks a run of failures
            if mark_of(shot.objects) == "person":
                since = now if take.person_since is None else take.person_since
                if now - since < self._person_for:
                    self._save(take, replace(again, person_since=since))
                    return None
            self._keep_first(take, shot, now, boot_id, place)
        except Exception as error:  # noqa: BLE001: left for the next look; the text could name a camera
            # A try that raises counts as one with no pair (item 24.5): the run begins here or goes on from the
            # take's own start of it (`again` may have cleared it, if a pair came before the raise).
            self._quietly_save(take, self._failing(replace(again, failing_since=take.failing_since), now))
            return type(error).__name__
        return None

    def _failing(self, take: Take, now: float) -> Take:
        if take.failing_since is None:
            return replace(take, failing_since=now)
        if now - take.failing_since >= self._failing_for:
            return replace(take, gave_up=True)
        return take

    def _keep_first(self, take: Take, shot: Shot, now: float, boot_id: str, place: Survey) -> None:
        """Store a first picture; its take goes, or becomes the picture's daylight round, in the same transaction."""
        local = window.local(shot.clean_at, self._zone_of(place))
        round_due = None if local is None or window.inside(local) else now + self._retry

        def after(con: sqlite3.Connection, stored: Stored) -> None:
            key = (take.survey_id, take.camera)
            if round_due is None:
                con.execute("DELETE FROM picture_takes WHERE survey_id = ? AND camera = ?", key)
            else:
                con.execute(
                    "UPDATE picture_takes SET reason = 'daylight', replaces = ?, due = ?, person_since = NULL, "
                    "failing_since = NULL, window_day = NULL, gave_up = 0 WHERE survey_id = ? AND camera = ?",
                    (stored.id, round_due, *key),
                )

        stored = self._app.pictures.add(
            shot, take.reason, boot_id, after_restart=_after_restart(take, boot_id),
            guard=lambda con: _still_waits(con, take), after=after,
        )
        if stored is not None:
            self._audit("picture.taken", stored)

    def _round(self, take: Take, now: float, boot_id: str, place: Survey) -> str | None:
        """A daylight round's look. Outside the window it looks again; once its window has begun and closed, or
        closed since the last look, it ends.
        In the window it tries, and the pair is judged against the picture it would replace:

        - `clear` replaces it; so does any other pair when the picture is marked and the pair is `unchecked` or this
          is the window's last try;
        - a `person` pair at the last try with a clear picture ends the round;
        - anything else is discarded, and it tries again.
        """
        zone, wall = self._zone_of(place), self._clock.wall()
        local = window.local(wall, zone)
        if local is None:
            self._drop(take)  # no zone left to read the window in
            return None
        day = local.date().isoformat()
        if take.window_day is not None and (take.window_day != day or not window.inside(local)):
            self._drop(take)  # its window closed
            return None
        inside = window.inside(local)
        again = replace(take, due=now + self._retry, window_day=day if inside else None)
        try:
            old = self._app.pictures.get(take.replaces) if take.replaces else None
            if old is None:
                self._drop(take)  # the picture is gone (its row took the round with it)
                return None
            if not inside:
                # A window that began and closed between two looks ends the round too (R10). The last look's wall
                # time comes from the boot clock (it was `retry` before this look was due), so a wall clock's jump
                # can't fake a close, and it is read in the zone as it is now. A close counts only after the
                # picture's own clean frame: the look that stored it may have begun before a 14:00 it landed after.
                since = max(wall - (now - (take.due - self._retry)), old.clean_at)
                last = window.local(since, zone)
                if last is not None and window.closed_between(last, local):
                    self._drop(take)
                else:
                    self._save(take, again)
                return None
            shot = self._shoot(take)
            if shot is None:
                self._save(take, again)
                return None
            mark, marked, last = mark_of(shot.objects), old.mark != "clear", window.last_try(local, self._retry)
            if mark == "clear" or (marked and (mark == "unchecked" or last)):
                stored = self._app.pictures.add(
                    shot, "daylight", boot_id, after_restart=old.after_restart,
                    guard=lambda con: _still_waits(con, take), replaces=old.id,
                )
                if stored is not None:
                    self._audit("picture.replaced", stored)
            elif mark == "person" and last:
                self._drop(take)
            else:
                self._save(take, again)
        except Exception as error:  # noqa: BLE001: left for the next look; the text could name a camera
            self._quietly_save(take, again)
            return type(error).__name__
        return None

    def _shoot(self, take: Take) -> Shot | None:
        """A pair of the take's camera at its place; None at the ceiling, with no pair, or with a pair that names
        another place or camera."""
        pictures = self._app.pictures
        if pictures.total()[0] >= store.PICTURES_MAX or not pictures.has_room():
            return None
        try:
            shot = shooting.shoot(self._app, take.camera)
        except shooting.NoShot:
            return None
        if (shot.survey_id, shot.camera) != (take.survey_id, take.camera):
            return None
        return shot

    def _zone_of(self, place: Survey) -> str | None:
        """The place's time zone, else the device clock's; None when neither can be read."""
        if place.timezone:
            return place.timezone
        try:
            return self._zone()
        except Exception:  # noqa: BLE001: no zone means no daylight round
            return None

    def _audit(self, action: str, stored: Stored) -> None:
        Audit(self._app.state).record(
            None, action, f"{stored.survey_id} {stored.camera} {stored.reason} {stored.mark}"
        )

    # Writing a take back, only if nothing else changed it since its try began

    def _save(self, before: Take, after: Take) -> None:
        with _writing(self._app.state) as con:
            con.execute(
                "UPDATE picture_takes SET due = ?, person_since = ?, failing_since = ?, replaces = ?, window_day = ?, "
                f"gave_up = ?, reason = ? WHERE {_SAME}",
                (after.due, after.person_since, after.failing_since, after.replaces, after.window_day,
                 1 if after.gave_up else 0, after.reason, *_same(before)),
            )

    def _quietly_save(self, before: Take, after: Take) -> None:
        try:
            self._save(before, after)
        except Exception:  # noqa: BLE001: the try's own failure is the one noted
            pass

    def _drop(self, take: Take) -> None:
        with _writing(self._app.state) as con:
            con.execute(f"DELETE FROM picture_takes WHERE {_SAME}", _same(take))

    def _note(self, failure: str | None) -> None:
        """Log a failure's class when it starts or changes, and once when it ends."""
        with self._lock:
            before, self._failure = self._failure, failure
        if failure is not None and failure != before:
            log.warning("A reference picture take failed: %s", failure)
        elif failure is None and before is not None:
            log.info("Reference picture takes work again (they had failed: %s)", before)

    # The thread

    def start(self) -> None:
        """Run the loop on one daemon thread; a second call does nothing."""
        with self._lock:
            if self._thread is not None:
                return
            self._thread = threading.Thread(target=self._loop, name="picture-taker", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._stopped.set()
            self._lock.notify_all()

    def wake(self) -> None:
        """End the current wait, so the next look is now."""
        with self._lock:
            self._now = True
            self._lock.notify_all()

    def _wait(self, seconds: float) -> None:
        with self._lock:
            end = time.monotonic() + seconds
            while not self._now and not self._stopped.is_set():
                remaining = end - time.monotonic()
                if remaining <= 0:
                    break
                self._lock.wait(remaining)
            self._now = False

    def _loop(self) -> None:
        try:
            dropped = self.sweep()
        except Exception as error:  # noqa: BLE001: the loop must go on; the next start sweeps again
            self._note(type(error).__name__)
        else:
            log.info("reference picture takes: %d from an earlier power-on dropped", dropped)  # the count only
        while not self._stopped.is_set():
            self.step()
            if self._stopped.is_set():
                break
            self._wait(self._tick)


def start_takes(app_state, cameras: Iterable[str], reason: str) -> None:
    """Ask the taker for a take of each of `cameras` whose config.yml entry is enabled, at the place in use when its
    flag is on. Nothing when config.yml can't be read. Never raises; it doesn't take reconcile_lock (callers may hold
    it), because the store's check at the end of a try is what keeps a stale take from storing anything."""
    try:
        place = Places(app_state.state).in_use()
        if place is None or not place.keep_pictures:
            return
        try:
            config = load_config(app_state)
        except Exception:  # noqa: BLE001: an unreadable config.yml starts nothing
            return
        enabled = {entry.name for entry in config.cameras() if entry.enabled}
        wanted = [camera for camera in dict.fromkeys(cameras) if camera in enabled]
        if wanted:
            app_state.picture_taker.request(place.id, wanted, reason)
    except Exception as error:  # noqa: BLE001: a take not started is no caller's failure; the text could name one
        log.warning("A reference picture take couldn't be started: %s", type(error).__name__)
