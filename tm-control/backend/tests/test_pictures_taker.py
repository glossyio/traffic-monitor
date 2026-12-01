"""The taker: the loop that takes a reference picture of a camera at a place an administrator opted in, once nobody is
in view, tries again while a camera isn't sending, and takes it again in daylight.

The app runs in fake mode with the claim's place in use and opted in, and three more camera entries in config.yml.
`shoot` is replaced: each call answers a mark ("clear", "person", "unchecked"), a NoShot code, or raises what it is
given, and the Shot it makes is made-up bytes (tests/jpegs.py), at the place in use as the real one reads it. The
clock is a ManualClock; `advance` moves both of its times. No camera, place, id, mark, or point reaches a log line.
"""

import logging
import re
import sqlite3
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests.jpegs import jpeg
from tests.test_api_cameras import ADMIN
from tests.test_api_cameras_reference import in_use
from tm_control.modules.cameras import shoot as shoot_module
from tm_control.modules.cameras.reference import Shot
from tm_control.modules.cameras.shoot import NoShot
from tm_control.modules.location.config import NodeRedConfig
from tm_control.modules.location.places import Places
from tm_control.modules.pictures import store as store_module
from tm_control.modules.pictures.clock import ManualClock
from tm_control.modules.pictures.store import Pictures
from tm_control.modules.pictures.takes import Takes
from tm_control.modules.pictures.taker import (
    FAILING_FOR, PERSON_FOR, RETRY, TICK, WAIT, Taker, start_takes,
)

LA = "America/Los_Angeles"
TOKYO = "Asia/Tokyo"
BOOT = "6c1f0a3e-8b2d-4f5a-9e7c-1d2b3a4c5e6f"
BOOT_B = "0a1b2c3d-0000-4000-8000-000000000000"
CAMERAS = ("cam_a", "cam_b", "cam_c")
CODES = ("not_found", "unavailable", "changed", "camera_off", "no_picture")
MARKS = {"clear": False, "person": True, "unchecked": None}
CAR = {"label": "car", "stationary": True}
WALKER = {"label": "person", "stationary": False}


def la(hour: int, minute: int = 0, day: int = 10) -> float:
    """Unix seconds at a local time in Los Angeles in June 2026."""
    return datetime(2026, 6, day, hour, minute, tzinfo=ZoneInfo(LA)).timestamp()


def objects(mark: str) -> dict:
    if mark == "unchecked":
        return {"checked": False, "before": None, "after": None, "person": None}
    seen = [CAR, WALKER] if mark == "person" else [CAR]
    return {"checked": True, "before": seen, "after": [CAR], "person": MARKS[mark]}


class Bench:
    """The app, the clock, the taker, and the replaced shoot."""

    def __init__(self, client, monkeypatch):
        self.client = client
        self.app = client.app.state
        self.place = in_use(client)["id"]  # the claim's first place is made when the page first asks
        self.places = Places(self.app.state)
        self.takes = Takes(self.app.state)
        self.pictures: Pictures = self.app.pictures
        self.clock = ManualClock(BOOT, 1000.0, la(20))
        self.device_zone: str | None = None
        self.answer = "clear"  # what shoot answers each camera, unless `by_camera` names it
        self.by_camera: dict = {}
        self.queue: list = []  # answers taken first, one per call, before the two above
        self.clean_offset = 0.0  # the clean frame's time, after the wall clock
        self.asked: list[str] = []
        config = NodeRedConfig(self.app.config_path)
        for name in CAMERAS:
            config.add_camera(name, f"frigate_{name}", True, None, None)
        config.save()
        self.places.set_keep_pictures(self.place, True)
        self.places.affirm(self.place, BOOT)  # an admin opted in during this power-on: no mark by default
        self.taker = self.new_taker()
        monkeypatch.setattr(shoot_module, "shoot", self._shoot)

    def new_taker(self, **kwargs) -> Taker:
        self.taker = Taker(self.app, self.clock, zone=self._device_zone, **kwargs)
        self.app.picture_taker = self.taker
        return self.taker

    def _device_zone(self):
        if isinstance(self.device_zone, Exception):
            raise self.device_zone
        return self.device_zone

    def _shoot(self, app_state, name):
        assert app_state is self.app
        self.asked.append(name)
        answer = self.queue.pop(0) if self.queue else self.by_camera.get(name, self.answer)
        if callable(answer):
            answer = answer()
        if isinstance(answer, BaseException):
            raise answer
        if answer in CODES:
            raise NoShot(answer)
        place = self.places.in_use()
        wall = self.clock.wall() + self.clean_offset
        return Shot(
            camera=name, survey_id=place.id if place else None, point=(45.0, -122.0), deployment_id=None, pose=None,
            clean=jpeg(1536, 864), zones_picture=jpeg(1536, 864)[:-2] + b"zones\xff\xd9", clean_at=wall,
            zones_at=wall + 1.0, width=1536, height=864, unit="m", zones=[], objects=objects(answer),
            tm_version="0.8.0", frigate_version="0.18.2-abc1234",
        )

    # Driving

    def start(self, cameras=("cam_a",), reason="deployed"):
        self.taker.request(self.place, cameras, reason)

    def advance(self, seconds: float) -> None:
        self.clock.advance(seconds)

    def step(self) -> None:
        self.taker.step()

    def after(self, seconds: float) -> None:
        self.advance(seconds)
        self.step()

    def jump_to(self, wall: float) -> None:
        """Move both clocks on to a wall time, and look once."""
        self.after(wall - self.clock.wall())

    def walk_to(self, wall: float) -> None:
        """Look every RETRY seconds until the wall clock reaches `wall`."""
        while self.clock.wall() + RETRY <= wall:
            self.after(RETRY)

    def keep_first(self, mark: str = "unchecked", camera: str = "cam_a"):
        """A first picture of the camera with the given mark, taken ten minutes after a start (20:10 by default, or
        an hour on for a person)."""
        before = {stored.id for stored in self.stored(camera)}
        self.start([camera])
        self.by_camera[camera] = mark
        self.after(WAIT)
        if mark == "person":
            for _ in range(int(PERSON_FOR // RETRY)):
                self.after(RETRY)
        del self.by_camera[camera]
        [picture] = [stored for stored in self.stored(camera) if stored.id not in before]
        assert picture.mark == mark
        return picture

    # Reading

    def take(self, camera: str = "cam_a"):
        found = [take for take in self.takes.waiting() if take.camera == camera]
        assert len(found) <= 1
        return found[0] if found else None

    def stored(self, camera: str | None = None):
        return [stored for stored in self.pictures.all() if camera is None or stored.camera == camera]

    def entries(self) -> list[str]:
        root = self.pictures.root
        return sorted(path.name for path in root.iterdir()) if root.exists() else []

    def audit(self) -> list[tuple]:
        with sqlite3.connect(self.app.state.path) as con:
            return con.execute(
                "SELECT action, detail, user_id FROM audit WHERE action LIKE 'picture.%' ORDER BY id"
            ).fetchall()

    def set_camera(self, name: str, enabled: bool | None) -> None:
        """Turn a camera's entry on or off, or (None) remove it."""
        config = NodeRedConfig(self.app.config_path)
        if enabled is None:
            config.remove_camera(name)
        else:
            config.set_camera(name, enabled, None, None)
        config.save()

    def deploy_other(self, keep: bool = False) -> str:
        other = "5e5e5e5e-si"
        self.places.create(other, "Elsewhere", 45.0, -122.0, [], "ui", "planned", None)
        self.places.set_in_use(other)
        self.places.set_keep_pictures(other, keep)
        return other


@pytest.fixture
def bench(claimed_client, login, monkeypatch):
    login(claimed_client, *ADMIN)
    return Bench(claimed_client, monkeypatch)


@pytest.fixture
def daylight(bench):
    bench.places.set_timezone(bench.place, LA)
    return bench


_HEX_ID = re.compile(r"[0-9a-f]{16}")


@pytest.fixture(autouse=True)
def nothing_named_in_a_log(caplog, request):
    """Across the file: no log line names a camera, a place, a picture's id, a mark, or a point."""
    caplog.set_level("DEBUG")
    yield
    forbidden = [*CAMERAS, "picam_h265", "frigate_cam", "-si", "45.0", "122.0", *MARKS, "person"]
    for record in caplog.records:
        text = record.getMessage() + (record.exc_text or "")
        assert not _HEX_ID.search(text), text
        assert not any(word in text for word in forbidden), text


def status_check(bench):
    from tm_control.core.checks import Context
    from tm_control.modules.pictures.checks import reference_pictures

    app = bench.app
    [check] = reference_pictures(Context(app.settings, app.manifest, app.secrets, app.state))
    return check


def taker_records(caplog):
    return [record for record in caplog.records if record.name == "tm_control.modules.pictures.taker"]


# Waiting


def test_the_constants():
    assert (WAIT, RETRY, PERSON_FOR, FAILING_FOR, TICK) == (600.0, 300.0, 3600.0, 86400.0, 30.0)


def test_nothing_happens_before_ten_minutes(bench):
    bench.start()
    bench.step()
    bench.after(WAIT - 1)
    assert bench.asked == [] and bench.stored() == []
    assert bench.take().due == 1000.0 + WAIT


def test_a_change_inside_the_wait_moves_it(bench):
    bench.start()
    bench.advance(300)
    bench.start(reason="mounting")
    bench.after(WAIT - 300)  # the first start's ten minutes
    assert bench.asked == []
    take = bench.take()
    assert (take.reason, take.due) == ("deployed", 1300.0 + WAIT)
    bench.after(299)
    assert bench.asked == []
    bench.after(1)
    assert bench.asked == ["cam_a"]


def test_a_take_is_tried_at_ten_minutes(bench):
    bench.start(["cam_a", "cam_b"])
    bench.after(WAIT)
    assert sorted(bench.asked) == ["cam_a", "cam_b"]
    assert len(bench.stored()) == 2


# The first picture


def test_a_clear_pair_is_stored(bench):
    bench.start(reason="setup")
    bench.after(WAIT)
    [picture] = bench.stored()
    assert (picture.survey_id, picture.camera, picture.reason, picture.mark) == (bench.place, "cam_a", "setup", "clear")
    assert (picture.boot_id, picture.after_restart, picture.kept_by) == (BOOT, False, None)
    assert bench.pictures.frame(picture.id, "clean.jpg") == jpeg(1536, 864)
    assert bench.pictures.frame(picture.id, "zones.jpg") == jpeg(1536, 864)[:-2] + b"zones\xff\xd9"
    assert bench.entries() == [picture.id]
    assert bench.take() is None
    assert bench.audit() == [("picture.taken", f"{bench.place} cam_a setup clear", None)]


def test_an_unchecked_pair_is_stored_at_once(bench):
    bench.answer = "unchecked"
    bench.start()
    bench.after(WAIT)
    assert bench.asked == ["cam_a"]
    [picture] = bench.stored()
    assert picture.mark == "unchecked"
    assert bench.take() is None
    assert bench.audit() == [("picture.taken", f"{bench.place} cam_a deployed unchecked", None)]


def test_a_person_means_again_in_five_minutes_and_nothing_stored(bench):
    bench.answer = "person"
    bench.start()
    bench.after(WAIT)
    assert bench.stored() == [] and bench.entries() == [] and bench.audit() == []
    take = bench.take()
    assert (take.person_since, take.due, take.failing_since) == (1600.0, 1600.0 + RETRY, None)
    bench.after(RETRY - 1)
    assert bench.asked == ["cam_a"]
    bench.after(1)
    assert bench.asked == ["cam_a", "cam_a"]
    assert bench.take().person_since == 1600.0  # the hour counts from the first


def test_the_first_clear_pair_within_the_hour_is_kept(bench):
    bench.queue = ["person", "person"]
    bench.start()
    bench.after(WAIT)
    bench.after(RETRY)
    assert bench.stored() == []
    bench.after(RETRY)
    [picture] = bench.stored()
    assert picture.mark == "clear" and bench.take() is None


def test_after_an_hour_of_people_the_next_pair_is_kept_marked_person(bench):
    bench.answer = "person"
    bench.start()
    bench.after(WAIT)
    for _ in range(int(PERSON_FOR // RETRY) - 1):
        bench.after(RETRY)
    assert bench.stored() == []  # 55 minutes
    bench.after(RETRY)
    [picture] = bench.stored()
    assert picture.mark == "person"
    assert len(bench.asked) == 13
    assert bench.take() is None
    assert bench.audit() == [("picture.taken", f"{bench.place} cam_a deployed person", None)]


# No pair


@pytest.mark.parametrize("code", CODES)
def test_a_camera_that_isnt_sending_is_tried_every_five_minutes(bench, code):
    bench.answer = code
    bench.start()
    bench.after(WAIT)
    assert bench.take().failing_since == 1600.0
    for tries in (2, 3, 4):
        bench.after(RETRY - 1)
        assert len(bench.asked) == tries - 1
        bench.after(1)
        assert len(bench.asked) == tries
    take = bench.take()
    assert (take.failing_since, take.gave_up, take.due) == (1600.0, False, 1600.0 + 4 * RETRY)
    assert bench.stored() == [] and bench.entries() == [] and bench.audit() == []


def test_a_pair_between_failures_starts_the_day_again(bench):
    bench.queue = ["no_picture", "no_picture", "person", "no_picture"]
    bench.start()
    bench.after(WAIT)
    bench.after(RETRY)
    assert bench.take().failing_since == 1600.0
    bench.after(RETRY)
    assert bench.take().failing_since is None
    bench.after(RETRY)
    again = bench.clock.boot()
    assert bench.take().failing_since == again
    bench.answer = "no_picture"
    bench.after(FAILING_FOR - (again - 1600.0))  # a day after the first failure, but not after the second's
    assert bench.take().gave_up is False
    bench.advance(again + FAILING_FOR - bench.clock.boot())
    bench.step()
    assert bench.take().gave_up is True


def test_after_a_day_the_take_gives_up_and_stays(bench):
    bench.answer = "no_picture"
    bench.start()
    bench.after(WAIT)
    bench.after(FAILING_FOR - RETRY)
    assert bench.take().gave_up is False
    bench.after(RETRY)
    take = bench.take()
    assert (take.gave_up, take.failing_since) == (True, 1600.0)
    asked = len(bench.asked)
    for _ in range(3):
        bench.after(RETRY)
    bench.after(FAILING_FOR)
    assert len(bench.asked) == asked
    assert bench.take().gave_up is True
    assert bench.takes.due(bench.clock.boot()) == []


def test_a_try_that_raises_gives_up_after_a_day(bench, caplog):
    bench.answer = RuntimeError("cam_a at 45.0")
    bench.start()
    bench.after(WAIT)
    assert bench.take().failing_since == 1600.0  # the raise starts the run, as a NoShot does
    bench.after(FAILING_FOR - RETRY)
    assert bench.take().gave_up is False
    assert status_check(bench).status == "ok"
    bench.after(RETRY)
    take = bench.take()
    assert (take.gave_up, take.failing_since) == (True, 1600.0)
    check = status_check(bench)
    assert check.status == "warn" and "stopped trying" in check.detail
    assert bench.stored() == [] and bench.entries() == [] and bench.audit() == []
    asked = len(bench.asked)
    bench.after(RETRY)
    assert len(bench.asked) == asked  # a take that gave up is not tried again
    [start, *rest] = taker_records(caplog)  # the failure is noted by its class only, once
    assert start.levelno == logging.WARNING and start.args == ("RuntimeError",)
    assert all(record.args == ("RuntimeError",) for record in rest)


def test_a_raise_continues_a_run_of_no_pair(bench):
    bench.queue = ["no_picture", "unavailable", "no_picture"]
    bench.answer = RuntimeError("cam_a")
    bench.start()
    bench.after(WAIT)
    for _ in range(5):
        bench.after(RETRY)  # three with no pair, then raises
    assert bench.take().failing_since == 1600.0  # a raise doesn't restart the run
    bench.after(FAILING_FOR - 5 * RETRY - RETRY)
    assert bench.take().gave_up is False
    bench.after(RETRY)
    assert bench.take().gave_up is True


def test_a_pair_after_raises_breaks_the_run(bench):
    bench.answer = RuntimeError("cam_a")
    bench.start()
    bench.after(WAIT)
    for _ in range(3):
        bench.after(RETRY)
    assert bench.take().failing_since == 1600.0
    bench.answer = "clear"
    bench.after(RETRY)
    [picture] = bench.stored()
    assert picture.reason == "deployed"
    assert bench.take() is None


def test_a_raise_after_a_pair_arrived_counts_too(bench, monkeypatch):
    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr(Pictures, "add", broken)
    bench.start()
    bench.after(WAIT)
    take = bench.take()
    assert (take.failing_since, take.gave_up) == (1600.0, False)  # the pair broke no run: the store kept nothing
    bench.after(FAILING_FOR)
    assert bench.take().gave_up is True and bench.stored() == []


def test_at_the_ceiling_a_take_also_gives_up_after_a_day(bench, monkeypatch):
    monkeypatch.setattr(Pictures, "has_room", lambda self: False)
    bench.start()
    bench.after(WAIT)
    bench.after(FAILING_FOR)
    assert bench.take().gave_up is True and bench.asked == []


def test_a_new_start_clears_a_give_up(bench):
    bench.answer = "no_picture"
    bench.start()
    bench.after(WAIT)
    bench.after(FAILING_FOR)
    assert bench.take().gave_up is True
    bench.start(reason="mounting")
    take = bench.take()
    assert (take.gave_up, take.reason, take.failing_since, take.due) == (
        False, "mounting", None, bench.clock.boot() + WAIT)
    bench.answer = "clear"
    bench.after(WAIT)
    [picture] = bench.stored()
    assert picture.reason == "mounting"


# Dropped


def test_a_take_for_a_place_no_longer_in_use_is_dropped(bench):
    bench.start()
    bench.deploy_other(keep=True)
    bench.after(WAIT)
    assert bench.asked == [] and bench.take() is None
    assert bench.stored() == [] and bench.entries() == []


def test_a_take_for_a_place_switched_off_is_dropped(bench):
    bench.start()
    bench.places.set_keep_pictures(bench.place, False)
    bench.after(WAIT)
    assert bench.asked == [] and bench.take() is None and bench.stored() == []


@pytest.mark.parametrize("enabled", [False, None], ids=["off", "gone"])
def test_a_take_for_a_camera_turned_off_or_gone_is_dropped(bench, enabled):
    bench.start(["cam_a", "cam_b"])
    bench.set_camera("cam_a", enabled)
    bench.after(WAIT)
    assert bench.asked == ["cam_b"]
    assert bench.take("cam_a") is None
    assert [stored.camera for stored in bench.stored()] == ["cam_b"]


def give_up(bench, cameras=("cam_a",)) -> None:
    """A take of each camera that gave up: a day with no pair."""
    bench.answer = "no_picture"
    bench.start(cameras)
    bench.after(WAIT)
    bench.after(FAILING_FOR)
    assert all(bench.take(camera).gave_up for camera in cameras)
    bench.answer = "clear"


@pytest.mark.parametrize("enabled", [False, None], ids=["off", "gone"])
def test_a_take_that_gave_up_is_dropped_when_its_camera_is_turned_off_or_gone(bench, enabled):
    give_up(bench, ("cam_a", "cam_b"))
    asked = len(bench.asked)
    bench.set_camera("cam_a", enabled)
    bench.step()  # nothing is due: the look reads the takes that gave up all the same
    assert bench.take("cam_a") is None
    assert bench.take("cam_b").gave_up is True
    assert len(bench.asked) == asked and bench.stored() == []


def test_a_take_that_gave_up_is_dropped_when_its_place_is_no_longer_in_use(bench):
    give_up(bench)
    bench.deploy_other(keep=True)
    bench.step()
    assert bench.take() is None and bench.stored() == []


def test_a_take_that_gave_up_is_dropped_when_the_switch_goes_off(bench):
    give_up(bench)
    bench.places.set_keep_pictures(bench.place, False)
    bench.step()
    assert bench.take() is None and bench.stored() == []


def test_a_take_that_gave_up_stays_while_its_camera_is_on(bench):
    give_up(bench)
    asked = len(bench.asked)
    for _ in range(10):  # the camera sends again: it tries no more
        bench.after(RETRY)
    assert bench.take().gave_up is True
    assert len(bench.asked) == asked and bench.stored() == []


def test_an_unreadable_config_drops_no_take_that_gave_up(bench, caplog):
    give_up(bench)
    bench.places.set_keep_pictures(bench.place, False)
    text = bench.app.config_path.read_text()
    bench.app.config_path.write_text("sensors: [\n")
    records = len(taker_records(caplog))
    for _ in range(3):
        bench.after(RETRY)
    assert bench.take().gave_up is True
    assert len(taker_records(caplog)) == records  # no take was tried: the failure noted stays as it was
    bench.app.config_path.write_text(text)
    bench.after(RETRY)
    assert bench.take() is None


def test_a_take_from_another_boot_is_dropped_at_a_look(bench):
    bench.takes.start(bench.place, "cam_a", "deployed", BOOT_B, 1000.0)
    bench.step()
    assert bench.asked == [] and bench.take() is None


def test_a_take_whose_shot_names_another_place_stores_nothing(bench):
    def deployed_elsewhere():
        bench.deploy_other(keep=True)
        return "clear"

    bench.queue = [deployed_elsewhere]
    bench.start()
    bench.after(WAIT)
    assert bench.asked == ["cam_a"]
    assert bench.stored() == [] and bench.entries() == [] and bench.audit() == []
    bench.after(RETRY)
    assert bench.take() is None and bench.asked == ["cam_a"]


# The anti-goal


def test_a_take_in_flight_when_the_switch_goes_off_stores_nothing(bench):
    def switched_off():
        bench.places.set_keep_pictures(bench.place, False)
        bench.takes.drop_place(bench.place)
        return "clear"

    bench.queue = [switched_off]
    bench.start()
    bench.after(WAIT)
    assert bench.asked == ["cam_a"]
    assert bench.stored() == [] and bench.entries() == [] and bench.audit() == []
    assert bench.take() is None


def test_a_take_in_flight_whose_switch_goes_off_and_on_again_stores_nothing(bench):
    def off_and_on():
        bench.places.set_keep_pictures(bench.place, False)
        bench.takes.drop_place(bench.place)
        bench.places.set_keep_pictures(bench.place, True)
        return "clear"

    bench.queue = [off_and_on]
    bench.start()
    bench.after(WAIT)
    assert bench.stored() == [] and bench.entries() == [] and bench.take() is None


def test_a_round_in_flight_when_the_switch_goes_off_replaces_nothing(daylight):
    first = daylight.keep_first("unchecked")

    def switched_off():
        daylight.places.set_keep_pictures(daylight.place, False)
        daylight.takes.drop_place(daylight.place)
        return "clear"

    daylight.queue = [switched_off]
    daylight.jump_to(la(10, day=11))
    assert [stored.id for stored in daylight.stored()] == [first.id] and daylight.entries() == [first.id]
    assert daylight.take() is None and len(daylight.audit()) == 1


def test_a_take_moved_by_a_new_start_mid_try_stores_nothing(bench):
    def moved():
        bench.start(reason="mounting")
        return "clear"

    bench.queue = [moved]
    bench.start()
    bench.after(WAIT)
    assert bench.asked == ["cam_a"]
    assert bench.stored() == [] and bench.entries() == [] and bench.audit() == []
    take = bench.take()
    assert (take.reason, take.due) == ("deployed", 1600.0 + WAIT)
    bench.after(WAIT - 1)
    assert bench.asked == ["cam_a"]
    bench.after(1)
    [picture] = bench.stored()
    assert picture.reason == "deployed"


# The ceiling


def test_at_the_count_no_picture_is_stored_and_the_take_retries(bench, monkeypatch):
    bench.keep_first("clear", camera="cam_b")
    monkeypatch.setattr(store_module, "PICTURES_MAX", 1)
    bench.start()
    bench.after(WAIT)
    assert bench.asked == ["cam_b"]  # no take at the ceiling
    take = bench.take()
    assert (take.due, take.failing_since) == (bench.clock.boot() + RETRY, bench.clock.boot())
    bench.after(RETRY)
    assert bench.asked == ["cam_b"] and len(bench.stored()) == 1


def test_under_the_free_space_floor_the_same(bench, monkeypatch):
    monkeypatch.setattr(Pictures, "has_room", lambda self: False)
    bench.start()
    bench.after(WAIT)
    bench.after(RETRY)
    assert bench.asked == [] and bench.stored() == []
    assert bench.take().failing_since == 1600.0


def test_room_again_within_the_day_stores_it(bench, monkeypatch):
    room = [False]
    monkeypatch.setattr(Pictures, "has_room", lambda self: room[0])
    bench.start()
    bench.after(WAIT)
    bench.after(RETRY)
    bench.after(RETRY)
    assert bench.asked == [] and bench.take().failing_since == 1600.0
    room[0] = True
    bench.after(RETRY)
    assert bench.asked == ["cam_a"]
    assert len(bench.stored()) == 1 and bench.take() is None


def test_a_daylight_replacement_at_the_ceiling_is_refused(daylight, monkeypatch):
    first = daylight.keep_first("unchecked")
    monkeypatch.setattr(store_module, "PICTURES_MAX", 1)
    asked = len(daylight.asked)
    daylight.jump_to(la(10, day=11))
    assert len(daylight.asked) == asked
    assert [stored.id for stored in daylight.stored()] == [first.id]
    take = daylight.take()
    assert (take.reason, take.replaces, take.window_day, take.gave_up) == ("daylight", first.id, "2026-06-11", False)
    monkeypatch.setattr(store_module, "PICTURES_MAX", 2)
    daylight.after(RETRY)
    [replaced] = daylight.stored()
    assert replaced.reason == "daylight" and replaced.id != first.id


# Daylight


@pytest.mark.parametrize("hour, minute", [(10, 0), (13, 59)])
def test_a_picture_kept_in_the_window_gets_no_round(daylight, hour, minute):
    daylight.start()
    daylight.advance(WAIT)
    daylight.clock.set(wall=la(hour, minute))
    daylight.step()
    assert len(daylight.stored()) == 1
    assert daylight.take() is None


@pytest.mark.parametrize("hour, minute", [(9, 59), (14, 0), (21, 0)])
def test_a_picture_kept_outside_it_gets_one(daylight, hour, minute):
    daylight.answer = "unchecked"
    daylight.start()
    daylight.advance(WAIT)
    daylight.clock.set(wall=la(hour, minute))
    daylight.step()
    [picture] = daylight.stored()
    take = daylight.take()
    assert (take.reason, take.replaces, take.due, take.window_day) == (
        "daylight", picture.id, 1600.0 + RETRY, None)
    assert (take.person_since, take.failing_since, take.gave_up, take.boot_id) == (None, None, False, BOOT)
    assert daylight.audit() == [("picture.taken", f"{daylight.place} cam_a deployed unchecked", None)]


def test_the_round_waits_for_the_window_then_tries(daylight):
    first = daylight.keep_first("unchecked")
    asked = len(daylight.asked)
    daylight.jump_to(la(9, 50, day=11))
    daylight.after(RETRY)
    assert len(daylight.asked) == asked  # 09:50 and 09:55: looks, no takes
    take = daylight.take()
    assert (take.replaces, take.window_day, take.due) == (first.id, None, daylight.clock.boot() + RETRY)
    daylight.after(RETRY)
    assert len(daylight.asked) == asked + 1
    assert daylight.stored()[0].reason == "daylight"


def test_a_clear_daylight_pair_replaces_the_picture(daylight):
    first = daylight.keep_first("unchecked")
    daylight.jump_to(la(10, day=11))
    [picture] = daylight.stored("cam_a")
    assert (picture.reason, picture.mark) == ("daylight", "clear")
    assert picture.id != first.id
    assert daylight.pictures.get(first.id) is None
    assert daylight.entries() == [picture.id]
    assert daylight.take() is None
    assert daylight.audit()[-1] == ("picture.replaced", f"{daylight.place} cam_a daylight clear", None)


@pytest.mark.parametrize("original", ["unchecked", "person"])
def test_an_unchecked_daylight_pair_replaces_a_marked_picture_at_once(daylight, original):
    first = daylight.keep_first(original)
    daylight.answer = "unchecked"
    asked = len(daylight.asked)
    daylight.jump_to(la(10, day=11))
    assert len(daylight.asked) == asked + 1
    [picture] = daylight.stored()
    assert (picture.reason, picture.mark) == ("daylight", "unchecked") and picture.id != first.id
    assert daylight.take() is None


def test_an_unchecked_daylight_pair_never_replaces_a_clear_one(daylight):
    first = daylight.keep_first("clear")
    daylight.answer = "unchecked"
    daylight.jump_to(la(10, day=11))
    daylight.walk_to(la(13, 55, day=11))
    assert daylight.take().window_day == "2026-06-11"
    asked = len(daylight.asked)
    assert asked == 1 + 48  # the first picture, then every 5 minutes from 10:00 to 13:55
    daylight.after(RETRY)  # 14:00
    assert len(daylight.asked) == asked
    assert [stored.id for stored in daylight.stored()] == [first.id]
    assert daylight.take() is None


@pytest.mark.parametrize("original, replaced", [("clear", False), ("unchecked", True), ("person", True)])
def test_a_person_at_the_last_try_replaces_only_a_marked_picture(daylight, original, replaced):
    first = daylight.keep_first(original)
    daylight.answer = "person"
    daylight.jump_to(la(13, 50, day=11))
    assert [stored.id for stored in daylight.stored()] == [first.id]  # not the last try
    assert daylight.take().window_day == "2026-06-11"
    daylight.after(RETRY)  # 13:55, the last
    if replaced:
        [picture] = daylight.stored()
        assert (picture.reason, picture.mark) == ("daylight", "person")
    else:
        assert [stored.id for stored in daylight.stored()] == [first.id]
    assert daylight.take() is None  # the round ends either way


def test_the_round_ends_with_its_window(daylight):
    first = daylight.keep_first("unchecked")
    daylight.answer = "no_picture"
    daylight.jump_to(la(10, day=11))
    daylight.walk_to(la(13, 55, day=11))
    take = daylight.take()
    assert (take.reason, take.gave_up, take.failing_since) == ("daylight", False, None)
    daylight.after(RETRY)
    assert daylight.take() is None
    asked = len(daylight.asked)
    daylight.answer = "clear"
    daylight.jump_to(la(10, day=12))
    daylight.after(RETRY)
    assert len(daylight.asked) == asked
    assert [stored.id for stored in daylight.stored()] == [first.id]


def test_a_raise_in_a_daylight_round_never_gives_up(daylight):
    daylight.new_taker(failing_for=3 * RETRY)  # a round looks at most 48 times a day: a short day shows it
    first = daylight.keep_first("unchecked")
    daylight.answer = RuntimeError("cam_a")
    asked = len(daylight.asked)
    daylight.jump_to(la(10, day=11))
    daylight.walk_to(la(13, 30, day=11))
    assert len(daylight.asked) - asked > 6  # well past the short day, inside the window
    take = daylight.take()
    assert (take.reason, take.gave_up, take.failing_since) == ("daylight", False, None)
    assert take.due == daylight.clock.boot() + RETRY  # it tries again in RETRY, as before
    assert [stored.id for stored in daylight.stored()] == [first.id]
    daylight.answer = "clear"
    daylight.after(RETRY)
    assert daylight.stored()[0].mark == "clear"


def test_a_window_that_passed_between_two_looks_ends_the_round(daylight):
    first = daylight.keep_first("unchecked")  # 20:10
    asked = len(daylight.asked)
    daylight.advance(la(15, day=11) - daylight.clock.wall())  # both clocks, with no look
    daylight.step()
    assert daylight.take() is None
    assert len(daylight.asked) == asked
    assert [stored.id for stored in daylight.stored()] == [first.id]


def test_a_picture_whose_clean_frame_lands_after_the_window_closed_keeps_its_round(daylight):
    daylight.start()
    daylight.advance(WAIT)
    daylight.clock.set(wall=la(13, 59) + 55.0)  # the look begins at 13:59:55
    daylight.clean_offset = 8.0  # and the clean frame lands at 14:00:03
    daylight.step()
    [first] = daylight.stored()
    assert first.clean_at == la(14) + 3.0
    assert daylight.take().replaces == first.id
    daylight.clean_offset = 0.0
    asked = len(daylight.asked)
    daylight.after(RETRY)  # 14:04:55: no 14:00 after the picture's own frame
    take = daylight.take()
    assert (take.reason, take.replaces, take.window_day) == ("daylight", first.id, None)
    daylight.walk_to(la(9, 55, day=11))
    assert len(daylight.asked) == asked and daylight.take().replaces == first.id
    daylight.jump_to(la(10, day=11))
    [picture] = daylight.stored()
    assert picture.reason == "daylight" and picture.id != first.id
    assert daylight.take() is None


def test_a_wall_clock_jump_doesnt_end_a_round_that_hasnt_begun(daylight):
    daylight.clock.set(wall=la(20, 50))
    first = daylight.keep_first("unchecked")  # 21:00
    assert first.clean_at == la(21)
    daylight.clock.set(wall=daylight.clock.wall() + 86400.0)  # the wall clock alone, a day on
    daylight.after(RETRY)
    take = daylight.take()
    assert (take.reason, take.replaces, take.window_day) == ("daylight", first.id, None)


def test_a_zone_where_it_is_inside_the_window_lets_the_next_look_try(daylight):
    first = daylight.keep_first("unchecked")  # 20:10 in Los Angeles
    daylight.places.set_timezone(daylight.place, "Asia/Shanghai")  # 20:15 there is 11:15 the next day
    asked = len(daylight.asked)
    daylight.after(RETRY)
    assert len(daylight.asked) == asked + 1
    [picture] = daylight.stored()
    assert picture.reason == "daylight" and picture.id != first.id


def test_a_daylight_picture_gets_no_second_round(daylight):
    daylight.keep_first("unchecked")
    daylight.clean_offset = 600.0  # a frame time past 14:00
    daylight.jump_to(la(13, 55, day=11))
    [picture] = daylight.stored()
    assert picture.reason == "daylight"
    assert daylight.take() is None
    asked = len(daylight.asked)
    daylight.jump_to(la(10, day=12))
    assert len(daylight.asked) == asked


def test_a_new_change_ends_the_cameras_daylight_round_and_keeps_its_picture(daylight):
    first = daylight.keep_first("unchecked")
    daylight.start(reason="mounting")
    take = daylight.take()
    assert (take.reason, take.replaces, take.window_day) == ("mounting", None, None)
    assert [stored.id for stored in daylight.stored()] == [first.id]
    daylight.after(WAIT)
    assert len(daylight.stored()) == 2
    assert daylight.pictures.get(first.id) is not None


def test_deleting_the_picture_ends_its_round(daylight):
    first = daylight.keep_first("unchecked")
    assert daylight.take().replaces == first.id
    daylight.pictures.delete(first.id)
    assert daylight.take() is None
    daylight.jump_to(la(10, day=11))
    assert daylight.stored() == []


@pytest.mark.parametrize("place_zone, device_zone, has_round", [
    (LA, TOKYO, True),
    (TOKYO, LA, False),
    (None, LA, True),
    (None, TOKYO, False),
    (None, None, False),
    (None, RuntimeError("no clock"), False),
    ("Nowhere/At_All", None, False),
])
def test_the_window_is_the_places_zone_then_the_devices_then_none(bench, place_zone, device_zone, has_round):
    # 20:10 in Los Angeles is 12:10 the next day in Tokyo.
    bench.places.set_timezone(bench.place, place_zone)
    bench.device_zone = device_zone
    bench.answer = "unchecked"
    bench.start()
    bench.after(WAIT)
    [picture] = bench.stored()
    take = bench.take()
    if has_round:
        assert (take.reason, take.replaces) == ("daylight", picture.id)
    else:
        assert take is None


def test_a_round_with_no_zone_left_ends(daylight):
    daylight.keep_first("unchecked")
    daylight.places.set_timezone(daylight.place, None)
    daylight.after(RETRY)
    assert daylight.take() is None and len(daylight.stored()) == 1


def test_a_round_for_a_camera_turned_off_ends(daylight):
    first = daylight.keep_first("unchecked")
    daylight.set_camera("cam_a", False)
    daylight.jump_to(la(10, day=11))
    assert daylight.take() is None and [stored.id for stored in daylight.stored()] == [first.id]


# Restarts


def restart(bench, boot_id=BOOT_B, boot=50.0, wall=None) -> int:
    """The unit (another boot id) or the control app alone (the same) starts again: a new clock and a new Taker,
    which sweeps."""
    bench.clock = ManualClock(boot_id, boot, bench.clock.wall() if wall is None else wall)
    bench.takes = Takes(bench.app.state)
    return bench.new_taker().sweep()


def test_takes_from_another_boot_are_dropped_at_start(daylight):
    daylight.keep_first("unchecked", camera="cam_c")
    assert daylight.take("cam_c").reason == "daylight"
    daylight.by_camera["cam_b"] = "person"
    daylight.start(["cam_b"])
    daylight.after(WAIT)
    assert daylight.take("cam_b").person_since is not None
    daylight.start(["cam_a"])
    assert restart(daylight) == 3
    assert daylight.takes.waiting() == []


def test_a_restart_of_the_control_app_keeps_the_takes(bench):
    bench.start()
    bench.advance(180)
    assert restart(bench, boot_id=BOOT, boot=bench.clock.boot()) == 0
    bench.step()
    bench.after(WAIT - 180 - 1)
    assert bench.asked == []
    bench.after(1)
    assert bench.asked == ["cam_a"] and len(bench.stored()) == 1


def test_a_daylight_round_never_crosses_a_boot(daylight):
    evening = daylight.keep_first("unchecked")
    assert restart(daylight, wall=la(9, day=11)) == 1
    for wall in (la(10, day=11), la(12, day=11), la(11, day=12), la(13, 55, day=13)):
        daylight.jump_to(wall)
    assert [stored.id for stored in daylight.stored()] == [evening.id]
    assert len(daylight.asked) == 1


def test_the_first_picture_after_a_restart_is_marked(bench):
    restart(bench)  # the place was affirmed in BOOT
    bench.pictures.add(bench._shoot(bench.app, "cam_c"), "manual", BOOT_B, kept_by=None)  # a manual keep counts not
    bench.asked.clear()
    bench.start(["cam_a", "cam_c"], reason="setup")
    bench.after(WAIT)
    assert {stored.camera: stored.after_restart for stored in bench.stored() if stored.reason == "setup"} == {
        "cam_a": True, "cam_c": True}
    bench.start(["cam_a"], reason="setup")
    bench.after(WAIT)
    newest = bench.stored("cam_a")[0]
    assert (newest.reason, newest.after_restart) == ("setup", False)
    bench.start(["cam_b"], reason="setup")
    bench.after(WAIT)
    assert bench.stored("cam_b")[0].after_restart is True


@pytest.mark.parametrize("reason", ["deployed", "opted_in", "mounting"])
def test_an_admins_deploy_opt_in_or_mounting_save_in_this_boot_means_no_mark(bench, reason):
    restart(bench)
    bench.places.affirm(bench.place, BOOT_B)  # what the deploy, the switch, and the mounting save record
    bench.start(reason=reason)
    bench.after(WAIT)
    [picture] = bench.stored()
    assert (picture.reason, picture.after_restart) == (reason, False)


@pytest.mark.parametrize("marked", [True, False])
def test_a_replacement_carries_the_mark(daylight, marked):
    restart(daylight)
    if not marked:
        daylight.places.affirm(daylight.place, BOOT_B)
    first = daylight.keep_first("unchecked")
    assert first.after_restart is marked
    daylight.jump_to(la(10, day=11))
    [picture] = daylight.stored()
    assert (picture.reason, picture.after_restart) == ("daylight", marked)


# Clocks


def test_a_wall_clock_jump_moves_no_wait(bench):
    bench.start()
    year = 365 * 86400.0
    bench.advance(300)
    bench.clock.set(wall=bench.clock.wall() + year)
    bench.step()
    bench.advance(200)
    bench.clock.set(wall=bench.clock.wall() - 2 * year)
    bench.step()
    assert bench.asked == []
    bench.after(99)
    assert bench.asked == []
    bench.after(1)  # the boot clock's ten minutes
    assert bench.asked == ["cam_a"]


# Failures and logs


def test_a_step_never_raises_and_logs_a_class_once(bench, caplog):
    bench.answer = RuntimeError("cam_a at 45.0")
    bench.start()
    bench.after(WAIT)
    for _ in range(9):
        bench.after(RETRY)
    assert len(bench.asked) == 10
    records = taker_records(caplog)
    assert len(records) == 1
    assert records[0].levelno == logging.WARNING and "RuntimeError" in records[0].getMessage()
    take = bench.take()
    assert (take.due, take.failing_since, take.gave_up) == (bench.clock.boot() + RETRY, 1600.0, False)
    bench.answer = "clear"
    bench.after(RETRY)
    records = taker_records(caplog)
    assert len(records) == 2 and records[1].levelno == logging.INFO and "RuntimeError" in records[1].getMessage()
    assert len(bench.stored()) == 1


def test_a_step_that_fails_before_any_take_never_raises(bench, caplog, monkeypatch):
    bench.start()
    bench.advance(WAIT)
    monkeypatch.setattr(Takes, "due", lambda self, now: (_ for _ in ()).throw(sqlite3.OperationalError("locked")))
    bench.step()
    bench.step()
    [record] = taker_records(caplog)
    assert "OperationalError" in record.getMessage()


def test_an_unreadable_config_tries_nothing_and_drops_nothing(bench, caplog):
    bench.start()
    bench.app.config_path.write_text("sensors: [\n")
    bench.after(WAIT)
    bench.after(RETRY)
    assert bench.asked == []
    assert bench.take().due == 1600.0  # left as it was
    assert len(taker_records(caplog)) == 1


def test_the_taker_logs_no_camera_place_id_or_mark(daylight, caplog):
    daylight.keep_first("person")
    daylight.queue = [RuntimeError(f"cam_a {daylight.place} 45.0 person"), "unchecked"]
    daylight.jump_to(la(10, day=11))
    daylight.after(RETRY)
    records = taker_records(caplog)
    assert [record.levelno for record in records] == [logging.WARNING, logging.INFO]
    assert len(daylight.audit()) == 2
    # The autouse check reads every record for the names; here, each says only the class.
    for record in records:
        assert record.args == ("RuntimeError",)


# The thread


def test_the_thread_sweeps_once_then_steps(bench, caplog):
    bench.takes.start(bench.place, "cam_b", "deployed", BOOT_B, 0.0)
    taker = bench.new_taker(wait=0.0, tick=0.01)
    bench.start()
    taker.start()
    try:
        deadline = time.monotonic() + 5
        while not bench.stored() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(bench.stored()) == 1
        assert bench.take("cam_b") is None
        [thread] = [thread for thread in threading.enumerate() if thread.name == "picture-taker"]
        assert thread.daemon
    finally:
        taker.stop()
    thread.join(timeout=5)
    assert not thread.is_alive()
    [record] = [record for record in taker_records(caplog) if "earlier power-on" in record.getMessage()]
    assert record.levelno == logging.INFO
    assert record.getMessage() == "reference picture takes: 1 from an earlier power-on dropped"
    assert record.args == (1,)  # the count and nothing else


def test_wake_ends_the_wait(bench):
    taker = bench.new_taker(wait=0.0, tick=3600.0)
    taker.start()
    try:
        time.sleep(0.05)  # the first step has run, with nothing due
        bench.start()
        taker.wake()
        deadline = time.monotonic() + 5
        while not bench.stored() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(bench.stored()) == 1
    finally:
        taker.stop()


# start_takes


def test_start_takes(bench, monkeypatch):
    bench.set_camera("cam_b", False)
    start_takes(bench.app, ["cam_a", "cam_b", "cam_a", "missing"], "setup")
    assert [(take.camera, take.reason, take.due) for take in bench.takes.waiting()] == [
        ("cam_a", "setup", 1000.0 + WAIT)]

    bench.places.set_keep_pictures(bench.place, False)
    start_takes(bench.app, ["cam_c"], "setup")
    assert bench.take("cam_c") is None

    bench.places.set_keep_pictures(bench.place, True)
    other = bench.deploy_other(keep=False)
    start_takes(bench.app, ["cam_c"], "deployed")
    bench.places.set_keep_pictures(other, True)
    start_takes(bench.app, ["cam_c"], "deployed")
    assert [(take.survey_id, take.camera) for take in bench.takes.waiting() if take.camera == "cam_c"] == [
        (other, "cam_c")]

    text = bench.app.config_path.read_text()
    bench.app.config_path.write_text("sensors: [\n")
    start_takes(bench.app, ["cam_a"], "mounting")  # nothing, and no error
    bench.app.config_path.write_text(text)

    def broken(*args):
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr(bench.taker, "request", broken)
    start_takes(bench.app, ["cam_a"], "mounting")  # never raises
    monkeypatch.setattr(Places, "in_use", lambda self: (_ for _ in ()).throw(sqlite3.OperationalError("locked")))
    start_takes(bench.app, ["cam_a"], "mounting")
