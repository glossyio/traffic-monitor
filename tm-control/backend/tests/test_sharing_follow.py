"""The follow step: config.yml's sharing: block kept equal to the consents in state.sqlite."""

import logging
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from tm_control.adapters import nodered
from tm_control.core.checks import Context
from tm_control.modules.apps import contracts
from tm_control.modules.location import square
from tm_control.modules.location.config import Deployment, NodeRedConfig, PlaceArea, PublicPlace, SharingBlock
from tm_control.modules.location.places import MapDisplay, Places
from tm_control.modules.sharing import follow, public_map
from tm_control.modules.sharing.consents import (
    DATABASE_LEVEL, FILE, MAINTAINER, OWN_SERVER, PRE_CONSENT, Consent, Consents, Level,
)

FIXTURES = Path(__file__).parent / "fixtures"
HOST, OTHER = "tb.example.invalid", "other.example.invalid"
NOTICE = "2026-11"
OFF_NOTE = "the upload was off in config.yml"
FOUND_NOTE = "the upload was on in config.yml with no choice recorded on the Sharing page"
CHANGED_NOTE = "the server changed in config.yml"
NO_BLOCK_NOTE = "config.yml had no sharing block"
UPLOAD_ON_NOTE = "the upload was turned on in config.yml"
SURVEY = "3f9a1c2e-si"
SECOND, TYPED = "5b7d9e1a-si", "7c1e3a5b-si"
NONE, EXACT = Level("none", None), Level("exact", None)
EIGHT = DATABASE_LEVEL


def approximate(size: int) -> Level:
    return Level("approximate", size)


# The docs' example point, and the fixtures' point (the config.yml fixture's own place).
DOCS_PLACE = Deployment(
    survey_id=SURVEY, lat=45.52252, lon=-122.69120, survey_id_invalid=False, coordinates_invalid=False, timezone=None
)
FIXTURE_AREAS = {  # size -> (lat, lon, radius_m) of the fixtures' point (45.0, -122.0)
    4: (45.0025, -122.0025, 341),
    8: (45.0, -122.0, 682),
}
HAND_BLOCK = (
    "\nsharing:\n"
    "    target: maintainer\n"
    "    host: tb.example.invalid\n"
    "    location: exact\n"
    "    rounded_rows: true\n"
    "    public_map: false\n"
    "    notice_version: '2026-11'\n"
)


@pytest.fixture
def unit(claimed_client, tmp_path, monkeypatch):
    """The claimed app's state with Node-RED's config.yml (the fixture's) in tmp_path; `writes` counts the calls to
    after_config_write."""
    app_state = claimed_client.app.state
    assert app_state.manifest.sharing.maintainer_host == HOST
    path = tmp_path / "node-red" / "config.yml"
    path.parent.mkdir()
    shutil.copy(FIXTURES / "node_red_config_ok.yml", path)
    app_state.config_path = path
    writes = []
    monkeypatch.setattr(app_state.nodered, "after_config_write", lambda: writes.append(True))
    return SimpleNamespace(app_state=app_state, path=path, writes=writes, consents=Consents(app_state.state))


def edit(unit, old, new):
    text = unit.path.read_text()
    assert old in text
    unit.path.write_text(text.replace(old, new, 1))


def turn_on(unit):
    edit(unit, "    enabled: false\n    host:", "    enabled: true\n    host:")


def block(unit) -> SharingBlock | None:
    return NodeRedConfig(unit.path).sharing_block()


def rows(unit) -> list[tuple]:
    con = unit.app_state.state.connect()
    try:
        return [tuple(row) for row in con.execute(
            "SELECT target, consent, granted, notice_version, user_id, note FROM sharing_consents ORDER BY id"
        )]
    finally:
        con.close()


def grant(unit, *names, target=MAINTAINER, version=NOTICE, level=None):
    """Record `names` as granted; a `level` is the choice in force (a granted `location` row)."""
    for name in names:
        unit.consents.record(target, name, True, version, None)
    if level is not None:
        unit.consents.record(target, "location", True, version, None, level=level)


def place(unit, survey_id=SURVEY, lat=45.0, lon=-122.0):
    """The file's place in use (the fixtures' point unless told otherwise)."""
    config = NodeRedConfig(unit.path)
    config.set_place(survey_id, lat, lon)
    assert config.save()


def show(unit, survey_id, display, size, status="in_use", lat=45.0, lon=-122.0, target=MAINTAINER):
    """A place in the store (the fixtures' point unless told otherwise) that shows `display` at `size` on the public
    map, chosen for `target` (the maintainer's server unless told otherwise)."""
    places = Places(unit.app_state.state)
    places.create(survey_id, None, lat, lon, [], "ui", status, None)
    public_map.store(unit.app_state.state, target, {survey_id: MapDisplay(display, size)})


def save(unit, *names, level=None):
    """As the Sharing page saves `names` and `level` for the maintainer's server: the block first, the rows second.
    "exact_location" among the names is an old row, which reads as exact."""
    share = Consent(consent="share_data", granted="share_data" in names, notice_version=NOTICE, at="x", user_id=None,
                    note=None)
    config = NodeRedConfig(unit.path)
    shown = EXACT if level is None and "exact_location" in names else level
    config.set_sharing(follow.wanted_block(MAINTAINER, HOST, share, shown, config.deployment(), "public_map" in names))
    assert config.save()
    grant(unit, *names, level=level)


def reset(unit):
    shutil.copy(FIXTURES / "node_red_config_ok.yml", unit.path)  # as tmsetup.sh -f leaves it: off, no block


def sharing_check(unit):
    """The Status page's Sharing check, on a copy of the unit's config.yml where the check reads it."""
    codedir = unit.path.parent.parent / "codedir"
    path = nodered.config_path(codedir)
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(unit.path, path)
    app_state = unit.app_state
    manifest = app_state.manifest.model_copy(update={"codedir": str(codedir)})
    context = Context(None, manifest, None, app_state.state, app_state.notice.version)
    [check] = contracts.sharing(context)
    return check


def test_wanted_block_is_the_kind_the_host_and_the_granted_choices():
    share = Consent(consent="share_data", granted=True, notice_version=NOTICE, at="x", user_id=1, note=None)
    no_place = DOCS_PLACE.model_copy(update={"survey_id": None})
    assert follow.wanted_block(
        MAINTAINER, "HTTPS://TB.example.invalid/", share, EXACT, no_place, True
    ) == SharingBlock(
        target="maintainer", host=HOST, location="exact", rounded_rows=True, public_map=True, notice_version=NOTICE
    )
    own = share.model_copy(update={"notice_version": OWN_SERVER})
    assert follow.wanted_block("own:" + OTHER, OTHER, own, None, no_place, False) == SharingBlock(
        target="own", host=OTHER, location="approximate", rounded_rows=True, public_map=False,
        notice_version=OWN_SERVER
    )
    withdrawn = share.model_copy(update={"granted": False})
    assert follow.wanted_block(MAINTAINER, HOST, withdrawn, None, no_place, False).notice_version is None
    assert follow.wanted_block(MAINTAINER, HOST, None, None, no_place, False).notice_version is None
    assert follow.wanted_block(None, None, None, None, no_place, False) == SharingBlock(
        location="approximate", rounded_rows=True
    )


GRANTED = Consent(consent="share_data", granted=True, notice_version=NOTICE, at="x", user_id=1, note=None)


@pytest.mark.parametrize(
    ("level", "location", "rounded_rows", "area"),
    [
        (NONE, "none", False, None),
        (approximate(1), "approximate", True, (45.523125, -122.690625, 85)),
        (approximate(2), "approximate", True, (45.52375, -122.69125, 170)),
        (approximate(4), "approximate", True, (45.5225, -122.6925, 340)),
        (approximate(8), "approximate", True, (45.52, -122.69, 680)),
        (approximate(32), "approximate", False, (45.535, -122.695, 2719)),
        (EXACT, "exact", True, None),
        (None, "approximate", True, (45.52, -122.69, 680)),  # no choice in force reads as the database's size
    ],
)
def test_wanted_block_for_each_level(level, location, rounded_rows, area):
    wanted = follow.wanted_block(MAINTAINER, HOST, GRANTED, level, DOCS_PLACE, False)
    assert (wanted.location, wanted.rounded_rows) == (location, rounded_rows)
    expected = None if area is None else PlaceArea(survey_id=SURVEY, lat=area[0], lon=area[1], radius_m=area[2])
    assert wanted.approximate_location == expected
    assert wanted.public_places == {}
    if expected is not None:  # the square's own answer, never a copy of its rule
        size = DATABASE_LEVEL.size if level is None else level.size
        assert tuple(square.area(DOCS_PLACE.lat, DOCS_PLACE.lon, size)) == area


@pytest.mark.parametrize(
    "change",
    [
        {"lat": None, "lon": None},
        {"lat": 45.0, "lon": None, "coordinates_invalid": True},
        {"lat": None, "lon": None, "coordinates_invalid": True},
        {"survey_id": None},
        {"survey_id": None, "survey_id_invalid": True},
    ],
    ids=["no point", "half a point", "a value that isn't a point", "no survey id", "an invalid survey id"],
)
def test_no_area_without_a_point_or_a_survey_id(change):
    place_in_use = DOCS_PLACE.model_copy(update=change)
    wanted = follow.wanted_block(MAINTAINER, HOST, GRANTED, approximate(4), place_in_use, False)
    assert wanted.approximate_location is None
    assert (wanted.location, wanted.rounded_rows) == ("approximate", True)


@pytest.mark.parametrize("share", [None, GRANTED.model_copy(update={"granted": False})], ids=["none", "withdrawn"])
def test_no_area_while_share_data_is_not_granted(share):
    wanted = follow.wanted_block(MAINTAINER, HOST, share, approximate(4), DOCS_PLACE, False)
    assert (wanted.location, wanted.rounded_rows, wanted.approximate_location) == ("approximate", True, None)


def test_an_upload_already_on_gets_the_databases_size(unit):
    turn_on(unit)
    place(unit)
    assert follow.run(unit.app_state) is True
    assert rows(unit) == [(MAINTAINER, "share_data", 1, PRE_CONSENT, None, FOUND_NOTE)]  # no location row
    assert unit.consents.level(MAINTAINER) is None
    assert unit.consents.review_needed()
    lat, lon, radius = FIXTURE_AREAS[8]
    assert block(unit) == SharingBlock(
        target="maintainer", host=HOST, location="approximate", rounded_rows=True,
        approximate_location=PlaceArea(survey_id=SURVEY, lat=lat, lon=lon, radius_m=radius),
        public_map=False, notice_version=PRE_CONSENT,
    )
    assert unit.writes == [True]

    before = unit.path.read_bytes()
    assert follow.run(unit.app_state) is False
    assert len(rows(unit)) == 1
    assert unit.path.read_bytes() == before and unit.writes == [True]


def test_a_review_flag_is_cleared_when_the_upload_is_turned_off(unit):
    turn_on(unit)
    assert follow.run(unit.app_state) is True
    assert unit.consents.review_needed()
    assert sharing_check(unit).status == "warn"

    edit(unit, "    enabled: true\n    host:", "    enabled: false\n    host:")
    follow.run(unit.app_state)
    assert not unit.consents.review_needed()
    check = sharing_check(unit)
    assert (check.status, check.detail, check.fix) == ("ok", "Not sharing.", None)


@pytest.mark.parametrize("host", [HOST, "tb.server.com"])  # the default, and the template's old placeholder
def test_an_untouched_unit_gets_no_block_and_no_row(unit, host):
    edit(unit, "host: tb.example.invalid", f"host: {host}")
    before = unit.path.read_bytes()
    assert follow.run(unit.app_state) is False
    assert rows(unit) == []
    assert not unit.consents.review_needed()
    assert unit.path.read_bytes() == before and unit.writes == []


def test_a_reset_file_withdraws_everything_and_restores_nothing(unit):
    turn_on(unit)
    save(unit, "share_data", "public_map", level=EXACT)
    assert follow.run(unit.app_state) is False
    assert block(unit) == SharingBlock(
        target="maintainer", host=HOST, location="exact", rounded_rows=True, public_map=True, notice_version=NOTICE
    )

    reset(unit)
    before = unit.path.read_bytes()
    assert follow.run(unit.app_state) is False
    withdrawn = [row for row in rows(unit) if row[2] == 0]
    assert withdrawn == [
        (MAINTAINER, name, 0, NOTICE, None, OFF_NOTE) for name in ("share_data", "location", "public_map")
    ]
    assert unit.path.read_bytes() == before

    turn_on(unit)
    assert follow.run(unit.app_state) is True
    latest = unit.consents.latest(MAINTAINER)
    assert (latest["share_data"].granted, latest["share_data"].notice_version) == (True, PRE_CONSENT)
    assert latest["location"].note == OFF_NOTE and latest["public_map"].note == OFF_NOTE  # no second withdrawal
    assert unit.consents.level(MAINTAINER) is None
    assert block(unit) == SharingBlock(
        target="maintainer", host=HOST,
        location="approximate", rounded_rows=True, public_map=False,
        notice_version=PRE_CONSENT
    )


def test_a_reset_file_turned_back_on_unseen_withdraws_an_old_exact_location_and_the_map(unit):
    """tmsetup.sh -f, then the upload turned on by hand before any page or status check ran the follow step: the store
    still grants all three (the exact location as an old row), and the missing block means the rounded location
    only."""
    turn_on(unit)
    save(unit, "share_data", "exact_location", "public_map")
    reset(unit)
    turn_on(unit)
    count = len(rows(unit))

    assert follow.run(unit.app_state) is True
    assert rows(unit)[count:] == [
        (MAINTAINER, name, 0, NOTICE, None, NO_BLOCK_NOTE) for name in ("exact_location", "public_map")
    ]
    assert unit.consents.granted(MAINTAINER, "share_data")
    assert not unit.consents.review_needed()
    assert block(unit) == SharingBlock(
        target="maintainer", host=HOST,
        location="approximate", rounded_rows=True, public_map=False,
        notice_version=NOTICE
    )
    assert unit.writes == [True]
    assert follow.run(unit.app_state) is False


def test_a_missing_block_with_the_upload_off_is_left_missing(unit):
    turn_on(unit)
    save(unit, "share_data", level=EXACT)
    reset(unit)
    before = unit.path.read_bytes()
    assert follow.run(unit.app_state) is False
    assert unit.path.read_bytes() == before and unit.writes == []
    assert not [row for row in rows(unit) if row[5] == NO_BLOCK_NOTE]  # the upload off withdrew them first


def test_a_missing_block_without_a_host_is_left_missing(unit):
    turn_on(unit)
    save(unit, "share_data", level=EXACT)
    reset(unit)
    turn_on(unit)
    edit(unit, "    host: tb.example.invalid\n    protocol:", "    host:\n    protocol:")
    before = unit.path.read_bytes()
    assert follow.run(unit.app_state) is False
    assert unit.path.read_bytes() == before and unit.writes == []
    assert unit.consents.level(MAINTAINER) is None


def test_a_changed_host_withdraws_the_other_choices(unit):
    turn_on(unit)
    save(unit, "share_data", level=EXACT)
    assert block(unit).location == "exact"

    edit(unit, "host: tb.example.invalid", "host: other.example.invalid")  # thingsboard: comes first
    writes = len(unit.writes)
    assert follow.run(unit.app_state) is True
    old = unit.consents.latest(MAINTAINER)
    assert not old["location"].granted and old["location"].note == CHANGED_NOTE
    assert (old["location"].level, old["location"].size) == ("exact", None)  # a withdrawal keeps what it withdraws
    assert not old["share_data"].granted
    new = unit.consents.latest("own:" + OTHER)
    assert (new["share_data"].granted, new["share_data"].notice_version) == (True, PRE_CONSENT)
    assert block(unit) == SharingBlock(
        target="own", host=OTHER,
        location="approximate", rounded_rows=True, public_map=False,
        notice_version=PRE_CONSENT
    )
    assert len(unit.writes) == writes + 1

    assert follow.run(unit.app_state) is False  # nothing left to change


def test_editing_both_hosts_still_withdraws_the_old_server(unit):
    turn_on(unit)
    save(unit, "share_data", level=EXACT)
    assert block(unit).location == "exact"

    text = unit.path.read_text()
    assert text.count("host: tb.example.invalid") == 2  # thingsboard: and sharing:
    unit.path.write_text(text.replace("host: tb.example.invalid", "host: other.example.invalid"))
    assert follow.run(unit.app_state) is True
    old = unit.consents.latest(MAINTAINER)
    assert not old["share_data"].granted and not old["location"].granted
    assert old["location"].note == CHANGED_NOTE
    assert block(unit) == SharingBlock(
        target="own", host=OTHER,
        location="approximate", rounded_rows=True, public_map=False,
        notice_version=PRE_CONSENT
    )

    text = unit.path.read_text()
    unit.path.write_text(text.replace("host: other.example.invalid", "host: tb.example.invalid"))
    follow.run(unit.app_state)
    back = unit.consents.latest(MAINTAINER)
    assert (back["share_data"].granted, back["share_data"].notice_version) == (True, PRE_CONSENT)
    assert unit.consents.level(MAINTAINER) is None  # switching back never revives the level
    assert not unit.consents.granted("own:" + OTHER, "share_data")
    assert block(unit).location == "approximate"


@pytest.mark.parametrize("level", [NONE, approximate(32), approximate(4), EXACT], ids=["none", "32", "4", "exact"])
def test_a_granted_level_for_the_same_host_is_left_alone(unit, level):
    turn_on(unit)
    place(unit)
    save(unit, "share_data", level=level)
    before = unit.path.read_bytes()
    assert follow.run(unit.app_state) is False
    assert unit.writes == [] and unit.path.read_bytes() == before
    assert unit.consents.level(MAINTAINER) == level


def test_removing_the_host_withdraws_and_clears_the_block(unit):
    turn_on(unit)
    save(unit, "share_data", level=EXACT)

    edit(unit, "    host: tb.example.invalid\n    protocol:", "    host:\n    protocol:")
    assert follow.run(unit.app_state) is True
    latest = unit.consents.latest(MAINTAINER)
    assert not latest["share_data"].granted and not latest["location"].granted
    assert latest["share_data"].note == CHANGED_NOTE
    assert block(unit) == SharingBlock(location="approximate", rounded_rows=True)
    assert follow.run(unit.app_state) is False


def test_a_hand_set_exact_location_is_written_back(unit):
    turn_on(unit)
    grant(unit, "share_data")
    unit.path.write_text(unit.path.read_text() + HAND_BLOCK)
    assert block(unit).location == "exact"

    assert follow.run(unit.app_state) is True
    assert block(unit) == SharingBlock(
        target="maintainer", host=HOST,
        location="approximate", rounded_rows=True, public_map=False,
        notice_version=NOTICE
    )
    assert unit.writes == [True]
    assert unit.consents.level(MAINTAINER) is None  # a hand edit grants nothing

    assert follow.run(unit.app_state) is False
    assert unit.writes == [True]


MOVED = PlaceArea(survey_id=SURVEY, lat=45.0, lon=-122.0, radius_m=500)
PLACES = {SURVEY: PublicPlace(mode="area", lat=45.0, lon=-122.0, radius_m=500)}


@pytest.mark.parametrize(
    ("level", "key", "value"),
    [
        (NONE, "location", "exact"),
        (approximate(4), "location", "exact"),
        (NONE, "rounded_rows", True),
        (approximate(4), "rounded_rows", False),
        (approximate(4), "approximate_location", MOVED),
        (approximate(4), "approximate_location", None),
        (NONE, "approximate_location", MOVED),
        (approximate(4), "public_map", True),
        (approximate(4), "public_places", PLACES),
        (approximate(4), "target", None),
        (approximate(4), "notice_version", "2026-01"),
    ],
)
def test_a_hand_set_value_is_written_back(unit, level, key, value):
    turn_on(unit)
    place(unit)
    save(unit, "share_data", level=level)
    kept = block(unit)
    assert follow.run(unit.app_state) is False  # as the Sharing page saved it, nothing to do

    config = NodeRedConfig(unit.path)
    config.set_sharing(kept.model_copy(update={key: value}))
    assert config.save()
    assert block(unit) != kept

    assert follow.run(unit.app_state) is True
    assert block(unit) == kept
    assert unit.consents.level(MAINTAINER) == level  # nothing was granted by it
    assert unit.writes == [True]
    assert follow.run(unit.app_state) is False


@pytest.mark.parametrize(("granted", "location"), [(True, "exact"), (False, "approximate")])
def test_an_old_block_is_rewritten_at_the_first_follow(unit, granted, location):
    turn_on(unit)
    grant(unit, "share_data", *(["exact_location"] if granted else []))
    unit.path.write_text(
        unit.path.read_text()
        + "\nsharing:\n    target: maintainer\n    host: tb.example.invalid\n    exact_location: true\n"
        "    public_map: false\n    notice_version: '2026-11'\n"
    )
    assert "exact_location" in unit.path.read_text()

    assert follow.run(unit.app_state) is True
    assert block(unit) == SharingBlock(
        target="maintainer", host=HOST, location=location, rounded_rows=True, public_map=False, notice_version=NOTICE
    )
    assert "exact_location" not in unit.path.read_text()
    assert follow.run(unit.app_state) is False


@pytest.mark.parametrize("level", [EXACT, approximate(1), approximate(2), approximate(4)],
                         ids=["exact", "1", "2", "4"])
def test_a_missing_block_withdraws_a_finer_level(unit, level):
    turn_on(unit)
    place(unit)
    grant(unit, "share_data", level=level)
    count = len(rows(unit))

    assert follow.run(unit.app_state) is True
    assert rows(unit)[count:] == [(MAINTAINER, "location", 0, NOTICE, None, NO_BLOCK_NOTE)]
    withdrawn = unit.consents.latest(MAINTAINER)["location"]
    assert (withdrawn.level, withdrawn.size) == (level.location, level.size)  # the row keeps what it withdrew
    assert unit.consents.level(MAINTAINER) is None
    lat, lon, radius = FIXTURE_AREAS[8]
    assert block(unit) == SharingBlock(
        target="maintainer", host=HOST, location="approximate", rounded_rows=True,
        approximate_location=PlaceArea(survey_id=SURVEY, lat=lat, lon=lon, radius_m=radius),
        public_map=False, notice_version=NOTICE,
    )
    assert follow.run(unit.app_state) is False


@pytest.mark.parametrize(
    ("level", "location", "rounded_rows", "sized"),
    [(NONE, "none", False, False), (approximate(32), "approximate", False, True),
     (approximate(8), "approximate", True, True)],
    ids=["none", "32", "8"],
)
def test_a_missing_block_keeps_a_coarser_level(unit, level, location, rounded_rows, sized):
    turn_on(unit)
    place(unit)
    grant(unit, "share_data", level=level)
    count = len(rows(unit))

    assert follow.run(unit.app_state) is True
    assert len(rows(unit)) == count  # no new row
    assert unit.consents.level(MAINTAINER) == level
    written = block(unit)
    assert (written.location, written.rounded_rows) == (location, rounded_rows)
    assert (written.approximate_location is not None) is sized
    assert follow.run(unit.app_state) is False


def test_a_missing_block_withdraws_the_map_and_keeps_a_coarser_level(unit):
    turn_on(unit)
    grant(unit, "share_data", "public_map", level=approximate(8))
    count = len(rows(unit))
    assert follow.run(unit.app_state) is True
    assert rows(unit)[count:] == [(MAINTAINER, "public_map", 0, NOTICE, None, NO_BLOCK_NOTE)]
    assert unit.consents.level(MAINTAINER) == approximate(8)
    assert block(unit).public_map is False


def test_a_reset_file_withdraws_the_level(unit):
    turn_on(unit)
    save(unit, "share_data", level=approximate(1))
    reset(unit)
    assert follow.run(unit.app_state) is False
    assert unit.consents.level(MAINTAINER) is None
    turn_on(unit)
    assert follow.run(unit.app_state) is True
    assert unit.consents.level(MAINTAINER) is None  # turned back on, it starts again at the database's size
    assert block(unit).location == "approximate"


def test_a_changed_host_withdraws_the_level(unit):
    turn_on(unit)
    save(unit, "share_data", level=approximate(2))
    edit(unit, "host: tb.example.invalid", "host: other.example.invalid")
    assert follow.run(unit.app_state) is True
    assert unit.consents.level(MAINTAINER) is None
    assert unit.consents.level("own:" + OTHER) is None
    edit(unit, "host: other.example.invalid", "host: tb.example.invalid")
    assert follow.run(unit.app_state) is True
    assert unit.consents.level(MAINTAINER) is None  # switching back doesn't bring it back


def test_apply_follows_the_place_the_file_names(unit):
    turn_on(unit)
    save(unit, "share_data", level=approximate(4))
    before = unit.path.read_bytes()
    config = NodeRedConfig(unit.path)
    config.set_place(SURVEY, 45.0, -122.0)  # a deploy's own change, not yet saved

    assert follow.apply(unit.app_state, config) is True
    lat, lon, radius = FIXTURE_AREAS[4]
    assert config.sharing_block().approximate_location == PlaceArea(survey_id=SURVEY, lat=lat, lon=lon, radius_m=radius)
    assert unit.path.read_bytes() == before and unit.writes == []  # nothing saved, nothing told
    assert unit.consents.level(MAINTAINER) == approximate(4)
    assert follow.apply(unit.app_state, config) is False  # already equal


def test_apply_sends_no_area_while_the_files_upload_is_off(unit):
    turn_on(unit)
    place(unit)
    save(unit, "share_data", "public_map", level=approximate(4))
    edit(unit, "    enabled: true\n    host:", "    enabled: false\n    host:")  # by hand, not yet followed
    before = unit.path.read_bytes()
    count = len(rows(unit))
    config = NodeRedConfig(unit.path)

    assert follow.apply(unit.app_state, config) is True
    assert config.sharing_block() == SharingBlock(
        target="maintainer", host=HOST, location="approximate", rounded_rows=True, public_map=False
    )
    assert unit.path.read_bytes() == before and unit.writes == []  # nothing saved, nothing told
    assert len(rows(unit)) == count  # nothing recorded
    assert unit.consents.level(MAINTAINER) == approximate(4)


def test_a_block_with_an_area_loses_it_when_the_upload_is_turned_off(unit):
    turn_on(unit)
    place(unit)
    save(unit, "share_data", level=approximate(4))
    assert block(unit).approximate_location is not None
    edit(unit, "    enabled: true\n    host:", "    enabled: false\n    host:")

    assert follow.run(unit.app_state) is True
    assert unit.consents.level(MAINTAINER) is None
    assert block(unit) == SharingBlock(target="maintainer", host=HOST, location="approximate", rounded_rows=True)
    assert follow.run(unit.app_state) is False


def test_apply_leaves_a_missing_block_missing_while_the_upload_is_off(unit):
    config = NodeRedConfig(unit.path)
    assert follow.apply(unit.app_state, config) is False
    assert config.sharing_block() is None
    turn_on(unit)
    config = NodeRedConfig(unit.path)
    assert follow.apply(unit.app_state, config) is True  # on, with a host: a block is made
    assert config.sharing_block() is not None


def test_a_reformatted_block_that_means_the_same_is_left_alone(unit):
    turn_on(unit)
    grant(unit, "share_data")
    unit.path.write_text(
        unit.path.read_text()
        + "\nsharing:\n    notice_version: \"2026-11\"   # moved by hand\n    host: HTTPS://TB.example.invalid/\n"
        "    target: maintainer\n    location: approximate\n    rounded_rows: true\n    public_map: false\n"
    )
    before = unit.path.read_bytes()
    assert follow.run(unit.app_state) is False
    assert unit.path.read_bytes() == before and unit.writes == []


@pytest.mark.parametrize("content", [None, "thingsboard: [\n", "- just a list\n"])
def test_an_unreadable_file_is_left_alone(unit, content):
    if content is None:
        unit.path.unlink()
    else:
        unit.path.write_text(content)
    assert follow.run(unit.app_state) is False
    assert rows(unit) == [] and unit.writes == []
    if content is not None:
        assert unit.path.read_text() == content


def test_no_host_or_coordinate_in_any_log_line(unit, caplog):
    caplog.set_level(logging.DEBUG)
    turn_on(unit)
    place(unit)
    follow.run(unit.app_state)  # recorded as found on, the block written, with an area
    save(unit, "share_data", "public_map", level=approximate(4))
    follow.run(unit.app_state)  # nothing to do
    reset(unit)
    turn_on(unit)
    follow.run(unit.app_state)  # no block: the finer level and the map withdrawn, the block written
    edit(unit, "host: tb.example.invalid", "host: other.example.invalid")
    follow.run(unit.app_state)  # the server changed
    edit(unit, "    enabled: true\n    host:", "    enabled: false\n    host:")
    grant(unit, "share_data", target="own:" + OTHER, version=OWN_SERVER)
    follow.run(unit.app_state)  # the upload off
    unit.path.write_text("thingsboard: [\n")
    follow.run(unit.app_state)  # unreadable

    messages = [record.getMessage() for record in caplog.records]
    assert any(record.name == follow.__name__ for record in caplog.records)  # it does log, by counts
    texts = (
        "example.invalid", NOTICE, PRE_CONSENT, OWN_SERVER, OFF_NOTE, FOUND_NOTE, CHANGED_NOTE, NO_BLOCK_NOTE, "own:",
        "45.", "122", SURVEY, "radius", "approximate",
    )
    for text in texts:
        assert not [message for message in messages if text in message], text



def map_on(unit, level=None):
    """The map turned on for the maintainer's server, as the Sharing page saves it, at `level`."""
    turn_on(unit)
    place(unit)
    save(unit, "share_data", "public_map", level=approximate(4) if level is None else level)


def listed(unit) -> dict[str, PublicPlace]:
    return block(unit).public_places


def test_the_block_lists_a_shown_place(unit):
    map_on(unit)
    show(unit, SURVEY, "area", 4)
    assert listed(unit) == {}  # nothing has followed the record yet

    assert follow.run(unit.app_state) is True
    lat, lon, radius = FIXTURE_AREAS[4]
    assert listed(unit) == {SURVEY: PublicPlace(mode="area", lat=lat, lon=lon, radius_m=radius)}
    assert follow.run(unit.app_state) is False


def test_the_block_lists_an_exact_choice_as_a_block_where_the_level_allows(unit):
    map_on(unit, EXACT)
    show(unit, SURVEY, "exact", 4)
    assert follow.run(unit.app_state) is True
    assert listed(unit)[SURVEY].mode == "block"


def test_a_display_finer_than_the_level_is_listed_held_to_it(unit):
    map_on(unit)
    show(unit, SURVEY, "area", 1)  # stored finer than the level now allows
    assert follow.run(unit.app_state) is True
    lat, lon, radius = FIXTURE_AREAS[4]
    assert listed(unit) == {SURVEY: PublicPlace(mode="area", lat=lat, lon=lon, radius_m=radius)}


def test_no_place_is_listed_while_the_map_is_off(unit):
    turn_on(unit)
    place(unit)
    save(unit, "share_data", level=approximate(4))
    show(unit, SURVEY, "area", 4)
    follow.run(unit.app_state)
    assert listed(unit) == {}
    assert public_map.chosen_for(unit.app_state.state) == MAINTAINER
    assert Places(unit.app_state.state).get(SURVEY).shown_as == MapDisplay("area", 4)


def test_no_place_is_listed_while_share_data_is_not_granted():
    listing = {SURVEY: PublicPlace(mode="area", lat=45.0025, lon=-122.0025, radius_m=341)}
    withdrawn = Consent(consent="share_data", granted=False, notice_version=NOTICE, at="x", user_id=None, note=None)
    for share in (None, withdrawn):
        block = follow.wanted_block(MAINTAINER, HOST, share, approximate(4), DOCS_PLACE, True, listing)
        assert block.public_places == {}
    granted = withdrawn.model_copy(update={"granted": True})
    assert follow.wanted_block(MAINTAINER, HOST, granted, approximate(4), DOCS_PLACE, False, listing).public_places == {}
    assert follow.wanted_block(MAINTAINER, HOST, granted, approximate(4), DOCS_PLACE, True, listing).public_places == listing


def test_a_hand_added_place_is_written_back(unit):
    map_on(unit)
    show(unit, SURVEY, "area", 4)
    follow.run(unit.app_state)
    config = NodeRedConfig(unit.path)
    wanted = config.sharing_block()
    config.set_sharing(wanted.model_copy(update={"public_places": {
        **wanted.public_places, TYPED: PublicPlace(mode="area", lat=1.0, lon=2.0, radius_m=300)
    }}))
    assert config.save()
    assert TYPED in listed(unit)

    assert follow.run(unit.app_state) is True
    assert list(listed(unit)) == [SURVEY]

    config = NodeRedConfig(unit.path)
    config.set_sharing(config.sharing_block().model_copy(update={"public_places": {}}))
    assert config.save()
    assert follow.run(unit.app_state) is True
    assert list(listed(unit)) == [SURVEY]


def test_a_missing_block_lists_no_place(unit):
    map_on(unit)
    show(unit, SURVEY, "area", 4)
    follow.run(unit.app_state)
    assert listed(unit)
    reset(unit)
    turn_on(unit)

    assert follow.run(unit.app_state) is True
    assert not unit.consents.granted(MAINTAINER, "public_map")  # rule 4 withdrew the map
    assert listed(unit) == {}
    assert Places(unit.app_state.state).get(SURVEY).shown_as == MapDisplay("area", 4)


def test_a_changed_host_clears_the_places_displays(unit):
    map_on(unit)
    show(unit, SURVEY, "area", 4)
    follow.run(unit.app_state)
    assert listed(unit)

    edit(unit, "host: tb.example.invalid", "host: other.example.invalid")
    assert follow.run(unit.app_state) is True
    assert Places(unit.app_state.state).get(SURVEY).shown_as is None
    assert public_map.chosen_for(unit.app_state.state) is None
    assert listed(unit) == {}


def test_a_host_changed_while_the_upload_was_off_clears_them_too(unit):
    map_on(unit)
    show(unit, SURVEY, "area", 4)
    edit(unit, "    enabled: true\n    host:", "    enabled: false\n    host:")
    follow.run(unit.app_state)
    assert Places(unit.app_state.state).get(SURVEY).shown_as == MapDisplay("area", 4)

    edit(unit, "host: tb.example.invalid", "host: other.example.invalid")
    follow.run(unit.app_state)  # rule 3 has no choice of the old server left to withdraw
    assert Places(unit.app_state.state).get(SURVEY).shown_as is None
    assert public_map.chosen_for(unit.app_state.state) is None


def test_turning_the_upload_off_keeps_the_places_displays(unit):
    map_on(unit)
    show(unit, SURVEY, "area", 4)
    follow.run(unit.app_state)
    edit(unit, "    enabled: true\n    host:", "    enabled: false\n    host:")
    follow.run(unit.app_state)
    assert Places(unit.app_state.state).get(SURVEY).shown_as == MapDisplay("area", 4)
    assert public_map.chosen_for(unit.app_state.state) == MAINTAINER


def test_apply_lists_the_places_it_is_given(unit):
    map_on(unit)
    show(unit, SURVEY, "area", 4)
    follow.run(unit.app_state)
    places = Places(unit.app_state.state)
    surveys = places.list()
    second = surveys[0].model_copy(update={"id": SECOND, "status": "used", "lat": 45.5, "lon": -122.5})
    before = unit.path.read_bytes()
    writes = len(unit.writes)
    config = NodeRedConfig(unit.path)

    assert follow.apply(unit.app_state, config, [*surveys, second]) is True
    assert set(config.sharing_block().public_places) == {SURVEY, SECOND}
    assert unit.path.read_bytes() == before and len(unit.writes) == writes
    assert [place.id for place in places.list()] == [SURVEY]  # the store is unchanged
    assert follow.apply(unit.app_state, config, [*surveys, second]) is False


def test_no_coordinate_in_any_log_line_when_displays_are_cleared(unit, caplog):
    caplog.set_level(logging.DEBUG)
    map_on(unit)
    show(unit, SURVEY, "area", 4)
    follow.run(unit.app_state)
    edit(unit, "host: tb.example.invalid", "host: other.example.invalid")
    follow.run(unit.app_state)  # the server changed: the displays are cleared

    messages = [record.getMessage() for record in caplog.records]
    assert any("map choices cleared" in message for message in messages)
    for text in ("example.invalid", "45.", "122", SURVEY, "own:", "radius", "area"):
        assert not [message for message in messages if text in message], text


# Sharing by file: the record's third target, in force while the upload is off. It lives only in state.sqlite.

NOTHING_SHARED = SharingBlock(target="maintainer", host=HOST, location="approximate", rounded_rows=True)


def by_file(unit):
    """By file in force, with the map on and the place in use shown as its street block, chosen for by file."""
    grant(unit, "share_data", "public_map", target=FILE)
    show(unit, SURVEY, "exact", 4, target=FILE)


def test_by_file_stays_while_the_upload_is_off(unit):
    by_file(unit)
    count = len(rows(unit))
    before = unit.path.read_bytes()
    for _ in range(2):
        assert follow.run(unit.app_state) is False
        assert len(rows(unit)) == count
        assert Places(unit.app_state.state).get(SURVEY).shown_as == MapDisplay("exact", 4)
        assert public_map.chosen_for(unit.app_state.state) == FILE
    assert unit.consents.granted(FILE, "share_data") and unit.consents.granted(FILE, "public_map")
    assert unit.path.read_bytes() == before and unit.writes == []


def test_by_file_lists_no_place_in_the_block(unit):
    by_file(unit)
    assert follow.run(unit.app_state) is False
    assert block(unit) is None  # a file with no block still has none

    place(unit)
    config = NodeRedConfig(unit.path)
    config.set_sharing(SharingBlock(
        target="maintainer", host=HOST, location="exact", rounded_rows=True,
        approximate_location=PlaceArea(survey_id=SURVEY, lat=45.0, lon=-122.0, radius_m=682), public_map=True,
        public_places={SURVEY: PublicPlace(mode="block", lat=45.0, lon=-122.0, radius_m=341)}, notice_version=NOTICE,
    ))
    assert config.save()
    assert follow.run(unit.app_state) is True
    assert block(unit) == NOTHING_SHARED  # no map, no place, no area, no notice
    assert unit.consents.granted(FILE, "share_data") and unit.consents.granted(FILE, "public_map")
    assert Places(unit.app_state.state).get(SURVEY).shown_as == MapDisplay("exact", 4)
    assert follow.run(unit.app_state) is False


def test_turning_the_upload_on_by_hand_ends_by_file(unit):
    by_file(unit)
    follow.run(unit.app_state)
    count = len(rows(unit))

    turn_on(unit)
    assert follow.run(unit.app_state) is True
    added = rows(unit)[count:]
    assert (MAINTAINER, "share_data", 1, PRE_CONSENT, None, FOUND_NOTE) in added
    assert sorted(row for row in added if row[0] == FILE) == [
        (FILE, name, 0, NOTICE, None, UPLOAD_ON_NOTE) for name in ("public_map", "share_data")
    ]
    assert not unit.consents.granted(FILE, "share_data") and not unit.consents.granted(FILE, "public_map")
    assert Places(unit.app_state.state).get(SURVEY).shown_as is None
    assert public_map.chosen_for(unit.app_state.state) is None
    assert unit.consents.review_needed()
    assert block(unit).target == "maintainer" and block(unit).public_places == {}
    assert follow.run(unit.app_state) is False


def test_by_file_survives_a_reset_file(unit):
    by_file(unit)
    unit.path.write_text(unit.path.read_text() + HAND_BLOCK)
    follow.run(unit.app_state)
    assert block(unit) == NOTHING_SHARED
    count = len(rows(unit))
    writes = len(unit.writes)

    reset(unit)  # as tmsetup.sh -f leaves it: the upload off, no sharing: block
    before = unit.path.read_bytes()
    assert follow.run(unit.app_state) is False
    assert len(rows(unit)) == count
    assert unit.path.read_bytes() == before and len(unit.writes) == writes
    assert unit.consents.granted(FILE, "share_data") and unit.consents.granted(FILE, "public_map")
    assert public_map.chosen_for(unit.app_state.state) == FILE


def test_a_hand_edit_cannot_grant_by_file(unit):
    unit.path.write_text(
        unit.path.read_text()
        + "\nsharing:\n    target: file\n    host: tb.example.invalid\n    location: exact\n    rounded_rows: true\n"
        "    public_map: true\n    notice_version: '2026-11'\n"
    )
    assert follow.run(unit.app_state) is True
    assert [row for row in rows(unit) if row[0] == FILE] == []
    assert not unit.consents.granted(FILE, "share_data")
    assert block(unit) == NOTHING_SHARED
    assert follow.run(unit.app_state) is False


def test_another_servers_rows_are_still_withdrawn_by_file(unit):
    grant(unit, "share_data", target="own:" + OTHER, version=OWN_SERVER)
    by_file(unit)
    assert follow.run(unit.app_state) is False
    own = unit.consents.latest("own:" + OTHER)
    assert not own["share_data"].granted and own["share_data"].note == CHANGED_NOTE
    assert unit.consents.granted(FILE, "share_data") and unit.consents.granted(FILE, "public_map")
    assert public_map.chosen_for(unit.app_state.state) == FILE


def test_no_host_note_or_notice_in_any_log_line_by_file(unit, caplog):
    caplog.set_level(logging.DEBUG)
    grant(unit, "share_data", target="own:" + OTHER, version=OWN_SERVER)
    by_file(unit)
    follow.run(unit.app_state)  # another server's rows withdrawn, by file kept
    turn_on(unit)
    follow.run(unit.app_state)  # by file ended, the displays cleared

    messages = [record.getMessage() for record in caplog.records]
    assert any("sharing by file ended" in message for message in messages)  # it does log, by counts
    texts = (
        "example.invalid", NOTICE, PRE_CONSENT, OWN_SERVER, UPLOAD_ON_NOTE, CHANGED_NOTE, FOUND_NOTE, "own:", "45.",
        "122", SURVEY,
    )
    for text in texts:
        assert not [message for message in messages if text in message], text
