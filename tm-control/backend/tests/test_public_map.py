"""What a place may show on the public map, where a deploy's choice starts, and which places are listed."""

import pytest

from tm_control.core.state import State
from tm_control.modules.location.config import PublicPlace
from tm_control.modules.location.places import MapDisplay, Places, Survey, write_maps
from tm_control.modules.sharing import public_map
from tm_control.modules.sharing.consents import DATABASE_LEVEL, FILE, MAINTAINER, Consents, Level

OWN = "own:other.example.invalid"
NONE = Level("none", None)
EXACT = Level("exact", None)
DOCS_LAT, DOCS_LON = 45.52252, -122.69120


def survey(survey_id, status="in_use", lat=DOCS_LAT, lon=DOCS_LON, shown=None, updated="2026-01-01T00:00:00Z"):
    display, size = (None, None) if shown is None else shown
    return Survey(
        id=survey_id, description=None, lat=lat, lon=lon, status=status, source="ui", created_at=updated,
        updated_at=updated, headings=[], timezone=None, keep_pictures=False, map_display=display, map_size=size,
    )


@pytest.fixture
def state(tmp_path):
    state = State(tmp_path / "state.sqlite")
    state.migrate()
    return state


@pytest.mark.parametrize(
    ("level", "target", "expected"),
    [
        (NONE, MAINTAINER, None),
        (Level("approximate", 4), MAINTAINER, MapDisplay("area", 4)),
        (None, MAINTAINER, MapDisplay("area", 8)),
        (EXACT, MAINTAINER, MapDisplay("exact", 1)),
        (EXACT, OWN, MapDisplay("area", 1)),
        (EXACT, FILE, MapDisplay("exact", 1)),
        (Level("approximate", 4), FILE, MapDisplay("area", 4)),
        (NONE, FILE, None),
        (NONE, None, None),
        (Level("approximate", 4), None, None),
        (EXACT, None, None),
        (None, None, None),
    ],
)
def test_the_limit_for_each_level(level, target, expected):
    assert public_map.limit(level, target) == expected


@pytest.mark.parametrize(
    ("chosen", "level", "target", "expected"),
    [
        (MapDisplay("area", 2), Level("approximate", 4), MAINTAINER, MapDisplay("area", 4)),
        (MapDisplay("area", 8), Level("approximate", 4), MAINTAINER, MapDisplay("area", 8)),
        (MapDisplay("exact", 2), Level("approximate", 4), MAINTAINER, MapDisplay("off", 4)),
        (MapDisplay("off", 1), Level("approximate", 4), MAINTAINER, MapDisplay("off", 4)),
        (MapDisplay("area", 8), NONE, MAINTAINER, MapDisplay("off", 8)),
        (MapDisplay("exact", 1), NONE, MAINTAINER, MapDisplay("off", 1)),
        (MapDisplay("area", 8), EXACT, None, MapDisplay("off", 8)),
        (MapDisplay("exact", 1), EXACT, MAINTAINER, MapDisplay("exact", 1)),
        (MapDisplay("area", 1), EXACT, MAINTAINER, MapDisplay("area", 1)),
        (MapDisplay("off", 2), EXACT, MAINTAINER, MapDisplay("off", 2)),
        (MapDisplay("exact", 2), EXACT, OWN, MapDisplay("off", 2)),
        (MapDisplay("area", 1), EXACT, OWN, MapDisplay("area", 1)),
        (MapDisplay("exact", 1), EXACT, FILE, MapDisplay("exact", 1)),
        (MapDisplay("exact", 1), Level("approximate", 4), FILE, MapDisplay("off", 4)),
        (MapDisplay("area", 2), None, MAINTAINER, MapDisplay("area", 8)),
        (MapDisplay("area", 32), Level("approximate", 8), MAINTAINER, MapDisplay("area", 32)),
        (MapDisplay("off", 1), Level("approximate", 32), MAINTAINER, MapDisplay("off", 32)),
    ],
)
def test_held_makes_a_choice_no_finer_than_the_level(chosen, level, target, expected):
    assert public_map.held(chosen, level, target) == expected


def test_allowed_is_held_unchanged():
    level = Level("approximate", 4)
    assert public_map.allowed(MapDisplay("area", 4), level, MAINTAINER)
    assert public_map.allowed(MapDisplay("off", 4), level, MAINTAINER)
    assert not public_map.allowed(MapDisplay("area", 2), level, MAINTAINER)
    assert not public_map.allowed(MapDisplay("off", 2), level, MAINTAINER)
    assert not public_map.allowed(MapDisplay("exact", 4), level, MAINTAINER)


@pytest.mark.parametrize(
    ("own", "last", "default", "level", "target", "expected"),
    [
        (MapDisplay("off", 4), MapDisplay("exact", 1), DATABASE_LEVEL, EXACT, MAINTAINER,
         (MapDisplay("off", 4), "own")),
        (None, MapDisplay("exact", 1), DATABASE_LEVEL, EXACT, MAINTAINER, (MapDisplay("exact", 1), "last_place")),
        (None, MapDisplay("exact", 1), DATABASE_LEVEL, Level("approximate", 4), MAINTAINER,
         (MapDisplay("off", 4), "last_place")),
        (None, None, Level("approximate", 2), Level("approximate", 8), MAINTAINER, (MapDisplay("area", 8), "default")),
        (None, None, NONE, Level("approximate", 8), MAINTAINER, (MapDisplay("off", 8), "default")),
        (MapDisplay("area", 2), None, NONE, Level("approximate", 8), MAINTAINER, (MapDisplay("area", 8), "own")),
    ],
)
def test_where_a_choice_starts(own, last, default, level, target, expected):
    assert public_map.start(own, last, default, level, target) == expected


def two_places():
    return [
        survey("a", "in_use", shown=("area", 4)),
        survey("b", "used", lat=45.0, lon=-122.0, shown=("exact", 4)),
        survey("c", "planned", shown=("area", 4)),
        survey("d", "used", shown=("off", 4)),
        survey("e", "used"),
    ]


def test_entries_list_the_shown_places_as_the_gate_takes_them():
    listing = public_map.entries(two_places(), EXACT, MAINTAINER)
    assert listing.places == {
        "a": PublicPlace(mode="area", lat=45.5225, lon=-122.6925, radius_m=340),
        "b": PublicPlace(mode="block", lat=45.0025, lon=-122.0025, radius_m=341),
    }
    assert (listing.shown, listing.left_out) == (2, 0)


def test_entries_are_held_to_the_level_whatever_the_store_holds():
    places = two_places()
    eight = public_map.entries(places, Level("approximate", 8), MAINTAINER)
    assert eight.places == {"a": PublicPlace(mode="area", lat=45.52, lon=-122.69, radius_m=680)}
    assert eight.shown == 1
    nothing = public_map.entries(places, NONE, MAINTAINER)
    assert nothing.places == {} and nothing.shown == 0
    unknown = public_map.entries(places, EXACT, None)
    assert unknown.places == {} and unknown.shown == 0
    own = public_map.entries(places, EXACT, OWN)
    assert list(own.places) == ["a"]
    assert own.places["a"].mode == "area"


def test_a_level_none_reads_as_the_databases():
    assert public_map.entries(two_places(), None, MAINTAINER) == public_map.entries(
        two_places(), DATABASE_LEVEL, MAINTAINER
    )


def test_a_place_without_a_usable_point_is_left_out_and_counted():
    places = [
        survey("a", "in_use", lat=None, lon=None, shown=("area", 4)),
        survey("b", "used", lat=91.0, lon=-122.0, shown=("area", 4)),
    ]
    listing = public_map.entries(places, EXACT, MAINTAINER)
    assert listing.places == {}
    assert (listing.shown, listing.left_out) == (2, 2)


def test_the_list_stops_at_200_with_the_place_in_use_first():
    places = [survey("p000", "in_use", shown=("area", 4))]
    places += [survey(f"p{n:03d}", "used", shown=("area", 4)) for n in range(1, 201)]
    listing = public_map.entries(places, EXACT, MAINTAINER)
    assert len(listing.places) == public_map.MOST == 200
    assert "p000" in listing.places and "p200" not in listing.places
    assert (listing.shown, listing.left_out) == (201, 1)


def test_nothing_is_empty():
    assert public_map.NOTHING == public_map.Listing({}, 0, 0)


def test_moved_puts_the_new_place_first_and_the_old_one_next():
    places = [
        survey("old", "in_use"), survey("plan", "planned"), survey("u1", "used"), survey("u2", "used"),
    ]
    moved = public_map.moved(places, "u1")
    assert [(s.id, s.status) for s in moved] == [
        ("u1", "in_use"), ("old", "used"), ("plan", "planned"), ("u2", "used"),
    ]
    again = public_map.moved(places, "old")
    assert [(s.id, s.status) for s in again] == [(s.id, s.status) for s in places]
    with pytest.raises(ValueError):
        public_map.moved(places, "nobody")


def test_moved_changes_which_places_are_listed_past_the_cap():
    places = [survey("p000", "in_use", shown=("area", 4))]
    places += [survey(f"p{n:03d}", "used", shown=("area", 4)) for n in range(1, 201)]
    listing = public_map.entries(public_map.moved(places, "p200"), EXACT, MAINTAINER)
    assert "p200" in listing.places and "p000" in listing.places and "p199" not in listing.places


def test_store_records_the_server_and_forgets_another_servers_choices(state):
    places = Places(state)
    for survey_id in ("a", "b"):
        places.create(survey_id, None, DOCS_LAT, DOCS_LON, [], "ui", "used", None)
    public_map.store(state, MAINTAINER, {"a": MapDisplay("area", 4)})
    assert public_map.chosen_for(state) == MAINTAINER
    assert places.get("a").shown_as == MapDisplay("area", 4)
    public_map.store(state, OWN, {"b": MapDisplay("area", 8)})
    assert places.get("a").shown_as is None
    assert places.get("b").shown_as == MapDisplay("area", 8)
    assert public_map.chosen_for(state) == OWN


def test_a_bad_display_leaves_the_store_as_it_was(state):
    places = Places(state)
    for survey_id in ("a", "b"):
        places.create(survey_id, None, DOCS_LAT, DOCS_LON, [], "ui", "used", None)
    public_map.store(state, MAINTAINER, {"a": MapDisplay("area", 4)})
    with pytest.raises(ValueError):
        public_map.store(state, OWN, {"b": MapDisplay("area", 3)})
    with pytest.raises(ValueError):
        public_map.store(state, OWN, {"b": MapDisplay("sideways", 4)})
    assert public_map.chosen_for(state) == MAINTAINER
    assert places.get("a").shown_as == MapDisplay("area", 4)
    assert places.get("b").shown_as is None


def test_a_failed_write_rolls_the_clearing_back_too(state, monkeypatch):
    places = Places(state)
    places.create("a", None, DOCS_LAT, DOCS_LON, [], "ui", "used", None)
    public_map.store(state, MAINTAINER, {"a": MapDisplay("area", 4)})

    def fail(con, displays):
        raise RuntimeError("disk")

    monkeypatch.setattr(public_map, "write_maps", fail)
    with pytest.raises(RuntimeError):
        public_map.store(state, OWN, {"a": MapDisplay("area", 8)})
    assert public_map.chosen_for(state) == MAINTAINER
    assert places.get("a").shown_as == MapDisplay("area", 4)


def test_forget_other_leaves_the_same_servers_choices_and_no_target_alone(state):
    places = Places(state)
    places.create("a", None, DOCS_LAT, DOCS_LON, [], "ui", "used", None)
    public_map.store(state, MAINTAINER, {"a": MapDisplay("area", 4)})
    assert public_map.forget_other(state, MAINTAINER) == 0
    assert public_map.forget_other(state, None) == 0
    assert places.get("a").shown_as == MapDisplay("area", 4)
    assert public_map.forget_other(state, OWN) == 1
    assert public_map.chosen_for(state) is None
    assert places.get("a").shown_as is None
    assert public_map.forget_other(state, OWN) == 0


def _unclaimed(state, displays):
    """Store displays with no `public_map_target` row saying whose they are, as no route does."""
    con = state.connect()
    try:
        with con:
            write_maps(con, displays)
    finally:
        con.close()


def test_displays_no_row_claims_are_cleared(state):
    places = Places(state)
    for survey_id in ("a", "b"):
        places.create(survey_id, None, DOCS_LAT, DOCS_LON, [], "ui", "used", None)
    _unclaimed(state, {"a": MapDisplay("area", 4)})
    assert public_map.chosen_for(state) is None
    assert public_map.forget_other(state, None) == 0  # no target: nothing is judged
    assert public_map.forget_other(state, MAINTAINER) == 1
    assert places.get("a").shown_as is None
    assert public_map.forget_other(state, MAINTAINER) == 0

    _unclaimed(state, {"a": MapDisplay("area", 4)})
    public_map.store(state, MAINTAINER, {"b": MapDisplay("area", 8)})
    assert places.get("a").shown_as is None
    assert places.get("b").shown_as == MapDisplay("area", 8)
    assert public_map.chosen_for(state) == MAINTAINER


def test_on_needs_share_data_and_the_public_map_for_the_target(state):
    consents = Consents(state)
    assert not public_map.on(consents, MAINTAINER)
    consents.record(MAINTAINER, "share_data", True, "v1", None)
    assert not public_map.on(consents, MAINTAINER)
    consents.record(MAINTAINER, "public_map", True, "v1", None)
    assert public_map.on(consents, MAINTAINER)
    assert not public_map.on(consents, OWN)
    assert not public_map.on(consents, None)
    consents.record(MAINTAINER, "share_data", False, "v1", None)
    assert not public_map.on(consents, MAINTAINER)


def test_changes_hold_every_place_and_count_what_follows():
    places = [
        survey("a", "in_use", shown=("area", 2)),
        survey("b", "used", shown=("exact", 1)),
        survey("c", "used", shown=("off", 1)),
        survey("d", "used", shown=("area", 8)),
        survey("e", "used"),
    ]
    found = public_map.changes(
        places, {"a", "b"}, Level("approximate", 4), MAINTAINER, own={"e": MapDisplay("area", 4)}
    )
    assert found.displays == {
        "a": MapDisplay("area", 4), "b": MapDisplay("off", 4), "c": MapDisplay("off", 4), "e": MapDisplay("area", 4),
    }
    assert set(found.listing.places) == {"a", "d", "e"}
    assert (found.resized, found.turned_off, found.shown) == (1, 1, 1)
    assert found.listing.shown == 3


def test_changes_with_nothing_to_hold_change_nothing():
    places = [survey("a", "in_use", shown=("area", 8)), survey("b", "planned", shown=("area", 1))]
    found = public_map.changes(places, {"a"}, Level("approximate", 8), MAINTAINER)
    assert found.displays == {"b": MapDisplay("area", 8)}
    assert (found.resized, found.turned_off, found.shown) == (0, 0, 0)
    assert set(found.listing.places) == {"a"}
