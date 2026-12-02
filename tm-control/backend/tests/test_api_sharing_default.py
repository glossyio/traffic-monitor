"""The device's default location: /api/v1/sharing/default, and `default` in the Sharing state.

The default is one `device` row, `location_default`: `none` or `approximate:<size>`. It is never exact, it is where the
page's controls start, and it changes nothing that is sent or recorded.
"""

import pytest
from fastapi.testclient import TestClient  # noqa: F401  (the client fixtures come from conftest)

from tests.test_api_sharing import (
    ADMIN,
    ORIGIN,
    admin,  # noqa: F401  (fixture)
    audit_rows,
    error,
    get,
    put,
    rows,
    set_token,
    viewer_login,  # noqa: F401  (fixture)
)
from tm_control.modules.sharing import default as stored

URL = "/api/v1/sharing/default"


def put_default(client, **body):
    return client.put(URL, json=body, headers=ORIGIN)


def stored_value(client):
    con = client.app.state.state.connect()
    try:
        row = con.execute("SELECT value FROM device WHERE key = ?", (stored.KEY,)).fetchone()
        return None if row is None else row["value"]
    finally:
        con.close()


def set_stored(client, value):
    con = client.app.state.state.connect()
    try:
        with con:
            con.execute("INSERT OR REPLACE INTO device (key, value) VALUES (?, ?)", (stored.KEY, value))
    finally:
        con.close()


def test_a_new_unit_defaults_to_the_databases_size(admin, viewer_login):
    assert get(admin)["default"] == {"location": "approximate", "size": 8}
    viewer_login()
    assert get(admin)["default"] == {"location": "approximate", "size": 8}


@pytest.mark.parametrize(
    ("body", "value", "answer", "detail"),
    [
        ({"location": "none"}, "none", {"location": "none", "size": 8}, "none"),
        (
            {"location": "approximate", "size": 2}, "approximate:2",
            {"location": "approximate", "size": 2}, "approximate size=2",
        ),
        ({"location": "approximate"}, "approximate:8", {"location": "approximate", "size": 8}, "approximate size=8"),
        ({"location": "none", "size": 4}, "none", {"location": "none", "size": 8}, "none"),
    ],
)
def test_saving_a_default(admin, body, value, answer, detail):
    r = put_default(admin, **body)
    assert r.status_code == 200, r.text
    assert r.json()["default"] == answer
    assert stored_value(admin) == value
    assert get(admin)["default"] == answer
    assert audit_rows(admin) == [("sharing.default", detail)]


def test_the_default_is_never_exact(admin):
    for body in ({"location": "exact"}, {"location": "exact", "size": 8}):
        assert put_default(admin, **body).status_code == 422
    assert stored_value(admin) is None
    assert audit_rows(admin) == []


@pytest.mark.parametrize("size", [3, True, 8.0, "8"])
def test_the_default_refuses_a_size_it_does_not_know(admin, size):
    assert put_default(admin, location="approximate", size=size).status_code == 422
    assert stored_value(admin) is None
    assert audit_rows(admin) == []


@pytest.mark.parametrize("value", [None, "", "exact", "approximate:3", "approximate:", "none:8", "approximate:08"])
def test_a_default_that_cannot_be_read_is_the_databases_size(admin, value):
    if value is not None:
        set_stored(admin, value)
    assert get(admin)["default"] == {"location": "approximate", "size": 8}


def test_a_stored_default_is_read_back_as_stored(admin):
    set_stored(admin, "approximate:32")
    assert get(admin)["default"] == {"location": "approximate", "size": 32}
    set_stored(admin, "none")
    assert get(admin)["default"] == {"location": "none", "size": 8}


def test_changing_the_default_changes_nothing_that_is_sent(admin):
    set_token(admin)
    assert put(admin, location="approximate", size=4).status_code == 200
    file_before = admin.app.state.config_path.read_bytes()
    rows_before = rows(admin)
    location_before = get(admin)["location"]
    assert location_before["size"] == 4

    r = put_default(admin, location="none")
    assert r.status_code == 200, r.text
    assert r.json()["default"] == {"location": "none", "size": 8}
    assert admin.app.state.config_path.read_bytes() == file_before
    assert rows(admin) == rows_before
    assert get(admin)["location"] == location_before
    assert r.json()["location"] == location_before


def test_the_default_route_needs_an_admin(claimed_client, viewer_login, login):
    client = claimed_client
    assert client.put(URL, json={"location": "none"}, headers=ORIGIN).status_code == 401
    viewer_login()
    error(client.put(URL, json={"location": "none"}, headers=ORIGIN), 403, "forbidden")
    assert stored_value(client) is None
    login(client, *ADMIN)
    assert audit_rows(client) == []

