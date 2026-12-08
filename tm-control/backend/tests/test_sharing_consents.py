import pytest

from tm_control.core.auth import Users
from tm_control.core.state import State
from tm_control.modules.sharing.consents import (
    CONSENTS,
    DATABASE_LEVEL,
    FILE,
    FILE_LEVEL,
    LEGACY_EXACT,
    MAINTAINER,
    NOTICED,
    OWN_SERVER,
    PRE_CONSENT,
    Consents,
    Level,
    exactness,
    normalize_host,
    target_key,
)

# The same inputs and answers as SHARING_HOST_CASES in script/tests/test_node_red_flows.py
# (test_init_config_defaults_sharing). The two lists must stay equal.
SHARING_HOST_CASES = [
    ("tb.example.invalid", "tb.example.invalid"),
    ("HTTPS://TB.Example.invalid/", "tb.example.invalid"),
    ("http://tb.example.invalid", "tb.example.invalid"),
    ("https://tb.example.invalid/", "tb.example.invalid"),
    ("  tb.example.invalid  ", "tb.example.invalid"),
    ("tb.example.invalid//", "tb.example.invalid/"),
    ("https://", None),
    ("", None),
    ("   ", None),
    (42, None),
    (None, None),
]

HOST = "tb.example.invalid"


@pytest.fixture
def state(tmp_path):
    state = State(tmp_path / "state.sqlite")
    state.migrate()
    return state


@pytest.fixture
def consents(state):
    return Consents(state)


def test_constants():
    assert CONSENTS == ("share_data", "location", "public_map")
    assert LEGACY_EXACT == "exact_location"
    assert DATABASE_LEVEL == Level("approximate", 8)
    assert (MAINTAINER, OWN_SERVER, PRE_CONSENT) == ("maintainer", "own-server", "pre-consent")


def test_latest_is_the_newest_row_per_consent_and_target(consents):
    consents.record(MAINTAINER, "share_data", True, "v1", None, now=1000)
    consents.record(MAINTAINER, "share_data", False, "v1", None, note="changed my mind", now=2000)
    consents.record(MAINTAINER, "exact_location", True, "v1", None, now=1500)
    consents.record("own:" + HOST, "share_data", True, OWN_SERVER, None, now=3000)
    latest = consents.latest(MAINTAINER)
    assert set(latest) == {"share_data", "exact_location"}  # public_map was never recorded
    assert latest["share_data"].granted is False
    assert latest["share_data"].note == "changed my mind"
    assert latest["share_data"].at == "1970-01-01T00:33:20+00:00"
    assert latest["exact_location"].granted is True
    assert latest["exact_location"].notice_version == "v1"
    assert consents.latest("own:" + HOST)["share_data"].notice_version == OWN_SERVER
    assert consents.latest("own:other.example.invalid") == {}


def test_two_rows_in_the_same_second_resolve_to_the_later_insert(consents):
    consents.record(MAINTAINER, "share_data", True, "v1", None, now=1000)
    consents.record(MAINTAINER, "share_data", False, "v1", None, now=1000)
    assert consents.latest(MAINTAINER)["share_data"].granted is False
    consents.record(MAINTAINER, "share_data", True, "v1", None, now=1000)
    assert consents.granted(MAINTAINER, "share_data") is True


def test_a_clock_that_steps_back_does_not_reorder_the_rows(consents):
    consents.record(MAINTAINER, "share_data", True, "v1", None, now=5000)
    consents.record(MAINTAINER, "share_data", False, "v1", None, now=1000)  # the clock stepped back
    assert consents.latest(MAINTAINER)["share_data"].granted is False
    assert consents.granted(MAINTAINER, "share_data") is False
    consents.record(MAINTAINER, "share_data", True, "v1", None, now=2000)
    consents.withdraw_all(MAINTAINER, None, "stepped back", now=500)
    assert consents.granted(MAINTAINER, "share_data") is False


def test_record_without_a_time_uses_the_current_time(consents):
    consents.record(MAINTAINER, "share_data", True, PRE_CONSENT, None)
    assert consents.latest(MAINTAINER)["share_data"].at.startswith("20")


def test_granted_is_false_for_a_consent_never_recorded(consents):
    assert consents.granted(MAINTAINER, "share_data") is False
    consents.record(MAINTAINER, "share_data", True, "v1", None, now=1000)
    assert consents.granted(MAINTAINER, "share_data") is True
    assert consents.granted(MAINTAINER, "public_map") is False
    assert consents.granted("own:" + HOST, "share_data") is False


def test_withdraw_all_writes_a_row_only_for_what_is_granted(consents, state):
    consents.record(MAINTAINER, "share_data", True, "v1", None, now=1000)
    consents.record(MAINTAINER, "exact_location", True, "v1", None, now=1000)
    consents.record(MAINTAINER, "exact_location", False, "v1", None, now=1100)
    consents.record(MAINTAINER, "public_map", True, "v1", None, now=1000)
    rows_before = state.connect().execute("SELECT count(*) FROM sharing_consents").fetchone()[0]
    withdrawn = consents.withdraw_all(MAINTAINER, None, "host changed", now=2000)
    assert sorted(withdrawn) == ["public_map", "share_data"]
    rows_after = state.connect().execute("SELECT count(*) FROM sharing_consents").fetchone()[0]
    assert rows_after == rows_before + 2
    latest = consents.latest(MAINTAINER)
    assert [latest[name].granted for name in ("share_data", "exact_location", "public_map")] == [False] * 3
    assert latest["share_data"].note == "host changed"
    assert latest["share_data"].at == "1970-01-01T00:33:20+00:00"
    assert consents.withdraw_all(MAINTAINER, None, "again", now=3000) == []


def test_the_level_in_force_is_the_newest_granted_location_row(consents):
    assert consents.level(MAINTAINER) is None
    consents.record(MAINTAINER, "location", True, "v1", None, now=1000, level=Level("approximate", 4))
    assert consents.level(MAINTAINER) == Level("approximate", 4)
    consents.record(MAINTAINER, "location", True, "v1", None, now=1100, level=Level("none", None))
    assert consents.level(MAINTAINER) == Level("none", None)
    consents.record("own:" + HOST, "location", True, "own-server", None, now=1200, level=Level("exact", None))
    assert consents.level(MAINTAINER) == Level("none", None)  # another target's rows don't count
    assert consents.level("own:" + HOST) == Level("exact", None)
    assert consents.latest(MAINTAINER)["location"].level == "none"
    assert consents.latest(MAINTAINER)["location"].size is None


def test_an_old_exact_location_row_reads_as_exact_until_a_location_row_exists(consents):
    consents.record(MAINTAINER, LEGACY_EXACT, True, "v1", None, now=1000)
    assert consents.level(MAINTAINER) == Level("exact", None)
    consents.record(MAINTAINER, LEGACY_EXACT, False, "v1", None, now=1100)
    assert consents.level(MAINTAINER) is None
    consents.record(MAINTAINER, LEGACY_EXACT, True, "v1", None, now=1200)
    consents.record(MAINTAINER, "location", True, "v1", None, now=1300, level=Level("approximate", 2))
    assert consents.level(MAINTAINER) == Level("approximate", 2)
    consents.record(MAINTAINER, "location", False, "v1", None, now=1400, level=Level("approximate", 2))
    assert consents.level(MAINTAINER) is None  # the old row is ignored once a location row exists


def test_a_withdrawn_level_is_no_level(consents):
    consents.record(MAINTAINER, "location", True, "v1", None, now=1000, level=Level("exact", None))
    consents.record(MAINTAINER, "location", False, "v1", None, now=1100, level=Level("exact", None))
    assert consents.level(MAINTAINER) is None


def test_withdraw_all_withdraws_the_level_and_keeps_what_it_was(consents):
    consents.record(MAINTAINER, "share_data", True, "v1", None, now=1000)
    consents.record(MAINTAINER, "location", True, "v1", None, now=1000, level=Level("approximate", 4))
    assert sorted(consents.withdraw_all(MAINTAINER, None, "off", now=2000)) == ["location", "share_data"]
    found = consents.latest(MAINTAINER)["location"]
    assert (found.granted, found.level, found.size, found.notice_version) == (False, "approximate", 4, "v1")
    assert consents.level(MAINTAINER) is None


def test_withdraw_all_withdraws_an_old_exact_row_only_while_no_location_row_exists(consents):
    consents.record(MAINTAINER, LEGACY_EXACT, True, "v1", None, now=1000)
    assert consents.withdraw_all(MAINTAINER, None, "off", now=2000) == [LEGACY_EXACT]
    assert consents.latest(MAINTAINER)[LEGACY_EXACT].granted is False

    consents.record("own:" + HOST, LEGACY_EXACT, True, "own-server", None, now=1000)
    consents.record("own:" + HOST, "location", False, "own-server", None, now=1100, level=Level("none", None))
    assert consents.withdraw_all("own:" + HOST, None, "off", now=2000) == []
    assert consents.latest("own:" + HOST)[LEGACY_EXACT].granted is True  # history, left alone


def test_exactness_orders_the_levels():
    levels = [
        Level("none", None),
        Level("approximate", 32),
        Level("approximate", 8),
        Level("approximate", 4),
        Level("approximate", 2),
        Level("approximate", 1),
        Level("exact", None),
    ]
    assert [exactness(level) for level in levels] == [0, 1, 2, 3, 4, 5, 6]


def test_record_refuses_a_level_on_another_consent_and_a_location_without_one(consents, state):
    with pytest.raises(ValueError):
        consents.record(MAINTAINER, "location", True, "v1", None)
    with pytest.raises(ValueError):
        consents.record(MAINTAINER, "share_data", True, "v1", None, level=Level("none", None))
    with pytest.raises(ValueError):
        consents.record(MAINTAINER, LEGACY_EXACT, True, "v1", None, level=Level("none", None))
    assert state.connect().execute("SELECT count(*) FROM sharing_consents").fetchone()[0] == 0


def test_a_level_stores_its_size_for_approximate_only(consents, state):
    consents.record(MAINTAINER, "location", True, "v1", None, level=Level("exact", 8))
    consents.record(MAINTAINER, "location", True, "v1", None, level=Level("none", 4))
    rows = state.connect().execute("SELECT level, size FROM sharing_consents ORDER BY id").fetchall()
    assert [tuple(row) for row in rows] == [("exact", None), ("none", None)]


def test_a_deleted_user_leaves_the_row_with_no_user(consents, state):
    user = Users(state).create("admin", "correct horse 1", "admin")
    consents.record(MAINTAINER, "share_data", True, "v1", user.id, now=1000)
    assert consents.latest(MAINTAINER)["share_data"].user_id == user.id
    Users(state).delete(user.id)
    assert consents.latest(MAINTAINER)["share_data"].user_id is None
    assert consents.granted(MAINTAINER, "share_data") is True


@pytest.mark.parametrize(
    "host, maintainer_host, expected",
    [
        ("TB.Example.invalid", "tb.example.invalid", "maintainer"),
        ("https://tb.example.invalid/", "tb.example.invalid", "maintainer"),
        ("other.example.invalid", "tb.example.invalid", "own:other.example.invalid"),
        (None, "tb.example.invalid", None),
        ("  ", "tb.example.invalid", None),
    ],
)
def test_target_key(host, maintainer_host, expected):
    assert target_key(host, maintainer_host) == expected


def test_an_own_server_named_file_is_not_the_file_target():
    assert target_key("file", "tb.example.invalid") == "own:file"
    assert target_key("file", "tb.example.invalid") != FILE


def test_the_file_target_and_its_level():
    assert (FILE, FILE_LEVEL, NOTICED) == ("file", Level("exact", None), (MAINTAINER, FILE))


def test_targets_lists_every_target_with_a_row_in_the_order_first_recorded(consents):
    assert consents.targets() == []
    consents.record("own:" + HOST, "share_data", True, OWN_SERVER, None, now=3000)
    consents.record(MAINTAINER, "share_data", True, "v1", None, now=1000)  # an earlier clock, a later row
    consents.record("own:" + HOST, "share_data", False, OWN_SERVER, None, now=4000)
    consents.withdraw_all(MAINTAINER, None, None)
    assert consents.targets() == ["own:" + HOST, MAINTAINER]  # withdrawn ones too


def test_review_flag_round_trips(consents, state):
    assert consents.review_needed() is False
    consents.set_review_needed(True)
    assert consents.review_needed() is True
    row = state.connect().execute("SELECT value FROM device WHERE key = 'sharing_review_needed'").fetchone()
    assert row is not None
    consents.set_review_needed(False)
    assert consents.review_needed() is False


@pytest.mark.parametrize("value, expected", SHARING_HOST_CASES)
def test_the_host_rule_matches_node_reds(value, expected):
    assert normalize_host(value) == expected
