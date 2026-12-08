"""What sharing is in force: the one reading the Sharing page, the Location page, and the download share."""

import pytest

from tm_control.core.state import State
from tm_control.modules.location.config import Upload
from tm_control.modules.sharing import in_force
from tm_control.modules.sharing.consents import FILE, FILE_LEVEL, MAINTAINER, Consents, Level

MAINTAINER_HOST = "tb.example.invalid"
OWN_HOST = "other.example.invalid"
OWN = "own:" + OWN_HOST
APPROXIMATE = Level("approximate", 4)


@pytest.fixture
def consents(tmp_path):
    state = State(tmp_path / "state.sqlite")
    state.migrate()
    return Consents(state)


def upload(host=MAINTAINER_HOST, enabled=True):
    return Upload(enabled=enabled, host=host, protocol="https", port=None, host_has_scheme=False)


def grant(consents, target, share=True, map_=False, version="2026-12", level=APPROXIMATE):
    consents.record(target, "share_data", share, version, None)
    consents.record(target, "location", True, version, None, level=level)
    consents.record(target, "public_map", map_, version, None)


def test_no_host_is_nothing_in_force(consents):
    grant(consents, MAINTAINER, map_=True)
    assert in_force.read(consents, upload(host=None), MAINTAINER_HOST) == (None, False, None, False, None)
    assert in_force.read(consents, upload(host="  "), MAINTAINER_HOST) == in_force.NOTHING


def test_the_upload_off_is_not_sharing(consents):
    grant(consents, MAINTAINER, map_=True)
    found = in_force.read(consents, upload(enabled=False), MAINTAINER_HOST)
    assert found.target == "maintainer"
    assert found.sharing is False
    assert found.map_on is False
    assert found.notice_version is None
    assert found.level == APPROXIMATE


def test_sharing_reads_the_grant_and_its_notice(consents):
    grant(consents, MAINTAINER)
    found = in_force.read(consents, upload(), MAINTAINER_HOST)
    assert found == ("maintainer", True, APPROXIMATE, False, "2026-12")


def test_the_map_is_on_only_with_both_grants(consents):
    grant(consents, MAINTAINER, map_=True)
    assert in_force.read(consents, upload(), MAINTAINER_HOST).map_on is True
    consents.record(MAINTAINER, "share_data", False, "2026-12", None)
    found = in_force.read(consents, upload(), MAINTAINER_HOST)
    assert (found.sharing, found.map_on, found.notice_version) == (False, False, None)


def test_a_share_that_was_never_recorded_is_not_sharing(consents):
    found = in_force.read(consents, upload(), MAINTAINER_HOST)
    assert found == ("maintainer", False, None, False, None)


def test_an_own_server_is_keyed_by_its_host(consents):
    grant(consents, MAINTAINER, map_=True)
    found = in_force.read(consents, upload(host="https://" + OWN_HOST.upper() + "/"), MAINTAINER_HOST)
    assert found.target == OWN
    assert (found.sharing, found.map_on, found.level) == (False, False, None)
    grant(consents, OWN, map_=True, version="own-server", level=Level("exact", None))
    found = in_force.read(consents, upload(host=OWN_HOST), MAINTAINER_HOST)
    assert found == (OWN, True, Level("exact", None), True, "own-server")


def grant_file(consents, map_=False, version="2026-12"):
    """By file records no location row: each copy chooses its own."""
    consents.record(FILE, "share_data", True, version, None)
    consents.record(FILE, "public_map", map_, version, None)


def test_by_file_is_in_force_while_the_upload_is_off(consents):
    grant_file(consents)
    found = in_force.read(consents, upload(enabled=False), MAINTAINER_HOST)
    assert found == ("file", True, Level("exact", None), False, "2026-12")
    assert found.level == FILE_LEVEL
    grant_file(consents, map_=True)
    assert in_force.read(consents, upload(enabled=False), MAINTAINER_HOST).map_on is True


def test_by_file_is_not_in_force_with_the_upload_on(consents):
    grant_file(consents, map_=True)
    grant(consents, MAINTAINER)
    found = in_force.read(consents, upload(enabled=True), MAINTAINER_HOST)
    assert found.target == "maintainer"
    assert found == ("maintainer", True, APPROXIMATE, False, "2026-12")


def test_by_file_needs_no_host(consents):
    grant_file(consents, map_=True)
    for host in (None, "", "  "):
        found = in_force.read(consents, upload(host=host, enabled=False), MAINTAINER_HOST)
        assert found == ("file", True, FILE_LEVEL, True, "2026-12")


def test_by_file_holds_whatever_host_the_upload_names(consents):
    grant_file(consents)
    found = in_force.read(consents, upload(host=OWN_HOST, enabled=False), MAINTAINER_HOST)
    assert found.target == "file"


def test_a_withdrawn_by_file_reads_as_the_uploads_server(consents):
    grant(consents, MAINTAINER)
    grant_file(consents, map_=True)
    consents.record(FILE, "share_data", False, "2026-12", None)
    found = in_force.read(consents, upload(enabled=False), MAINTAINER_HOST)
    assert found.target == "maintainer"
    assert found.sharing is False
    assert found.map_on is False
    assert in_force.read(consents, upload(host=None, enabled=False), MAINTAINER_HOST) == in_force.NOTHING


def test_by_file_takes_the_notice_of_its_own_share_data_grant(consents):
    grant_file(consents, version="2026-11")
    consents.record(FILE, "public_map", True, "2026-12", None)
    assert in_force.read(consents, upload(enabled=False), MAINTAINER_HOST).notice_version == "2026-11"
