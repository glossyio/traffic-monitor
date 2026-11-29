import logging
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient

from tm_control.app import create_app
from tm_control.core.auth import COOKIE_NAME, MAX_AGE, Device, NodeRedToken, SetupCode, Users
from tm_control.core.secrets import FakeSecrets
from tm_control.modules import MODULES, Module
from tm_control.modules.auth.deps import current_user, require_admin
from tm_control.modules.setup.eula import Eula

BASE = "http://tm-test.local"
ORIGIN = {"Origin": BASE}
ADMIN = ("admin", "correct horse 1")
VIEWER = ("viewer", "viewer pass 1")


def other_client(client):
    """A second browser on the same app, with its own cookie jar."""
    return TestClient(client.app, base_url=BASE)


def add_viewer(client):
    Users(client.app.state.state).create(*VIEWER, "viewer")


def verify(client, uri="/dashboard/", role="viewer"):
    """verify as nginx's /_auth (role viewer) or /_auth_admin (role admin) calls it."""
    return client.get("/api/v1/auth/verify", headers={"X-Original-URI": uri, "X-TM-Required-Role": role})


def login_next(r):
    """The decoded next= of a 401's X-TM-Redirect."""
    redirect = urlsplit(r.headers["X-TM-Redirect"])
    assert redirect.path == "/login"
    return parse_qs(redirect.query)["next"][0]


def set_cookie_headers(r):
    return [v for k, v in r.headers.multi_items() if k == "set-cookie"]


def test_validation_errors_use_the_shape(claimed_client):
    r = claimed_client.post("/api/v1/auth/login", json={"username": 5}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation"


def test_auth_module_is_registered():
    assert "auth" in [m.id for m in MODULES]


def test_verify_sends_an_unclaimed_device_to_setup(client):
    r = verify(client, "/frigate/")
    assert (r.status_code, r.headers["X-TM-Redirect"]) == (401, "/setup")


def test_verify_without_a_session_redirects_to_login_with_next(claimed_client):
    r = verify(claimed_client, "/dashboard/")
    assert (r.status_code, r.headers["X-TM-Redirect"]) == (401, "/login?next=/dashboard/")
    assert r.json()["error"]["code"] == "unauthenticated"


@pytest.mark.parametrize(
    "uri, expected",
    [
        ("//evil", "/"),
        ("http://evil/x", "/"),
        ("/ok?a=1", "/ok?a=1"),
        ("/ok?a=1&b=2", "/ok?a=1&b=2"),
        ("/\\evil", "/"),
        ("evil", "/"),
        ("", "/"),
        ("/frigate/review#frag", "/frigate/review"),
        ("/a b", "/"),
    ],
)
def test_verify_sanitizes_next(claimed_client, uri, expected):
    r = verify(claimed_client, uri)
    assert r.status_code == 401 and login_next(r) == expected


def test_verify_without_an_original_uri_uses_the_root(claimed_client):
    r = claimed_client.get("/api/v1/auth/verify", headers={"X-TM-Required-Role": "viewer"})
    assert r.status_code == 401 and login_next(r) == "/"


def test_verify_returns_identity_headers_for_a_logged_in_admin(claimed_client, login):
    login(claimed_client, *ADMIN)
    r = verify(claimed_client, "/nr/", role="admin")
    assert r.status_code == 200
    assert r.headers["X-TM-User"] == "admin" and r.headers["X-TM-Role"] == "admin"
    assert r.headers["X-TM-Frigate-Secret"] == FakeSecrets().frigate_proxy_secret
    claims = NodeRedToken(FakeSecrets().node_red_token_key).verify(r.headers["X-TM-NR-Token"])
    assert claims["u"] == "admin" and claims["r"] == "admin"
    assert "set-cookie" not in r.headers  # a fresh cookie isn't re-issued


def test_verify_gives_viewers_no_node_red_token_and_403_on_admin_paths(claimed_client, login):
    add_viewer(claimed_client)
    login(claimed_client, *VIEWER)
    r = verify(claimed_client, "/dashboard/")
    assert r.status_code == 200 and r.headers["X-TM-User"] == "viewer" and r.headers["X-TM-Role"] == "viewer"
    assert r.headers["X-TM-Frigate-Secret"] == FakeSecrets().frigate_proxy_secret
    assert "X-TM-NR-Token" not in r.headers
    r = verify(claimed_client, "/nr/", role="admin")
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    assert "X-TM-User" not in r.headers and "X-TM-Redirect" not in r.headers


def verify_page(client, uri, role, accept="text/html,application/xhtml+xml,*/*;q=0.8"):
    headers = {"X-Original-URI": uri, "X-TM-Required-Role": role, "Accept": accept}
    return client.get("/api/v1/auth/verify", headers=headers)


@pytest.mark.parametrize("uri", ["/nr/", "/feeds/", "/storefiles?files=x"])
def test_verify_sends_a_viewers_page_load_on_an_admin_path_to_the_admin_only_page(claimed_client, login, uri):
    add_viewer(claimed_client)
    login(claimed_client, *VIEWER)
    r = verify_page(claimed_client, uri, "admin")
    assert r.status_code == 401 and r.json()["error"]["code"] == "admin_only"
    assert r.headers["X-TM-Redirect"] == "/admin-only"
    assert not [name for name in r.headers if name.lower().startswith("x-tm-") and name.lower() != "x-tm-redirect"]


@pytest.mark.parametrize("accept", ["*/*", "application/json", "", "text/plain, image/*"])
def test_verify_still_refuses_a_viewers_other_requests_on_an_admin_path(claimed_client, login, accept):
    add_viewer(claimed_client)
    login(claimed_client, *VIEWER)
    r = verify_page(claimed_client, "/nr/", "admin", accept=accept)
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    assert "X-TM-User" not in r.headers and "X-TM-Redirect" not in r.headers


def test_verify_reads_accept_in_any_case(claimed_client, login):
    add_viewer(claimed_client)
    login(claimed_client, *VIEWER)
    assert verify_page(claimed_client, "/nr/", "admin", accept="TEXT/HTML").status_code == 401


def test_accept_changes_nothing_for_anyone_else(claimed_client, login):
    assert verify_page(claimed_client, "/nr/", "admin").headers["X-TM-Redirect"].startswith("/login?next=")
    login(claimed_client, *ADMIN)
    assert verify_page(claimed_client, "/nr/", "admin").status_code == 200
    add_viewer(claimed_client)
    viewer = other_client(claimed_client)
    login(viewer, *VIEWER)
    assert verify_page(viewer, "/dashboard/", "viewer").status_code == 200


def test_a_viewers_page_load_on_an_admin_path_waits_for_the_license_first(claimed_client, login, monkeypatch):
    """The license check comes before the role check, so a waiting viewer sees /waiting, not /admin-only."""
    add_viewer(claimed_client)
    login(claimed_client, *VIEWER)
    monkeypatch.setattr(claimed_client.app.state, "eula", Eula(version="2", markdown="# New terms\n"))
    r = verify_page(claimed_client, "/nr/", "admin")
    assert (r.status_code, r.headers["X-TM-Redirect"]) == (401, "/waiting")
    assert r.json()["error"]["code"] == "eula_required"


IDENTITY_HEADERS = ("X-TM-User", "X-TM-Role", "X-TM-Frigate-Secret", "X-TM-NR-Token", "X-TM-Redirect")


def assert_not_found_without_identity(r):
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert not [name for name in IDENTITY_HEADERS if name in r.headers]
    assert "set-cookie" not in r.headers


@pytest.mark.parametrize("headers", [
    {},
    {"X-TM-Required-Role": ""},
    {"X-TM-Required-Role": "root"},
    {"X-TM-Required-Role": "Viewer"},
    {"X-TM-Required-Role": "admin "},
    {"X-TM-Required-Role": "viewer,admin"},
])
def test_verify_is_not_found_without_the_role_header_only_nginx_sets(claimed_client, login, headers):
    """Only nginx's /_auth locations set X-TM-Required-Role; any other caller gets 404 and no identity."""
    login(claimed_client, *ADMIN)
    assert_not_found_without_identity(claimed_client.get("/api/v1/auth/verify", headers={"X-Original-URI": "/nr/", **headers}))


def test_verify_is_not_found_without_the_role_header_on_an_unclaimed_device(client):
    assert_not_found_without_identity(client.get("/api/v1/auth/verify"))


@pytest.mark.parametrize("path", ["/api/v1/auth/verify%0A", "/api/v1/auth/verify%0a", "/api/v1/auth/verify/"])
@pytest.mark.parametrize("role", [None, "viewer"])
def test_verify_with_a_suffix_never_answers_with_identity(claimed_client, login, path, role):
    """nginx re-escapes a decoded newline when it proxies /api/, and Starlette's route pattern ends in $, which
    Python also matches before a trailing newline. Refused even if a role header got through."""
    add_viewer(claimed_client)
    login(claimed_client, *VIEWER)
    headers = {"X-Original-URI": "/frigate/", **({"X-TM-Required-Role": role} if role else {})}
    r = claimed_client.get(path, headers=headers, follow_redirects=False)
    assert r.status_code != 200
    assert not [name for name in IDENTITY_HEADERS if name in r.headers]


def test_verify_blocks_everyone_until_the_current_eula_is_accepted(claimed_client, login, monkeypatch):
    add_viewer(claimed_client)
    viewer = other_client(claimed_client)
    login(claimed_client, *ADMIN)
    login(viewer, *VIEWER)
    monkeypatch.setattr(claimed_client.app.state, "eula", Eula(version="2", markdown="# New terms\n"))

    r = verify(claimed_client, "/frigate/")
    assert (r.status_code, r.headers["X-TM-Redirect"]) == (401, "/welcome")
    assert r.json()["error"]["code"] == "eula_required"
    r = verify(viewer, "/frigate/")  # a redirect to the waiting page, not nginx's bare 403 page
    assert (r.status_code, r.headers["X-TM-Redirect"]) == (401, "/waiting")
    assert r.json()["error"]["code"] == "eula_required"

    Device(claimed_client.app.state.state).accept_eula("2", 1)
    assert verify(claimed_client, "/frigate/").status_code == 200
    assert verify(viewer, "/frigate/").status_code == 200


def test_verify_rejects_a_cookie_after_the_user_is_deleted(claimed_client, login):
    add_viewer(claimed_client)
    login(claimed_client, *VIEWER)
    users = Users(claimed_client.app.state.state)
    users.delete(users.by_username("viewer").id)
    assert verify(claimed_client).status_code == 401


def test_a_deleted_users_cookie_never_becomes_a_new_users_session(claimed_client, login):
    add_viewer(claimed_client)
    cookie = login(claimed_client, *VIEWER)
    users = Users(claimed_client.app.state.state)
    viewer = users.by_username("viewer")
    users.delete(viewer.id)
    newcomer = users.create("newcomer", "newcomer pass 1", "admin")
    assert newcomer.id != viewer.id
    claimed_client.cookies.set(COOKIE_NAME, cookie)
    assert verify(claimed_client, "/nr/", role="admin").status_code == 401


def test_the_previous_owners_cookie_dies_with_a_new_claim(claimed_client, login):
    cookie = login(claimed_client, *ADMIN)
    device = Device(claimed_client.app.state.state)
    device.unclaim(SetupCode.hash_code(SetupCode.generate()))
    device.claim("newowner", "another pass 12", claimed_client.app.state.eula.version)
    claimed_client.cookies.set(COOKIE_NAME, cookie)
    assert verify(claimed_client, "/nr/", role="admin").status_code == 401


def test_a_cookie_from_a_recreated_database_is_refused(claimed_client):
    """A fresh state.sqlite would hand out id 1 again; the random first epoch still refuses the old cookie."""
    admin = Users(claimed_client.app.state.state).by_username("admin")
    for epoch in (0, 1):
        if epoch != admin.session_epoch:
            claimed_client.cookies.set(COOKIE_NAME, claimed_client.app.state.sessions.issue(admin.id, epoch))
            assert verify(claimed_client).status_code == 401


def test_login_sets_a_cookie_and_session_shows_the_user(claimed_client):
    r = claimed_client.post("/api/v1/auth/login", json={"username": "Admin", "password": ADMIN[1]}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["user"]["username"] == "admin"
    assert set(r.json()["user"]) == {"id", "username", "role", "created_at"}  # no session_epoch
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}=")
    flags = [part.strip().lower() for part in cookie.split(";")[1:]]
    assert "httponly" in flags and "samesite=lax" in flags and "path=/" in flags and f"max-age={MAX_AGE}" in flags
    assert "secure" not in flags
    s = claimed_client.get("/api/v1/auth/session").json()
    assert s["claimed"] and s["eula_accepted"] and s["user"]["username"] == "admin"


def test_login_fails_the_same_way_for_a_wrong_password_and_an_unknown_user(claimed_client, caplog):
    caplog.set_level(logging.WARNING)
    wrong = claimed_client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "placeholder-wrong"}, headers=ORIGIN
    )
    unknown = claimed_client.post(
        "/api/v1/auth/login", json={"username": "nobody", "password": "placeholder-wrong"}, headers=ORIGIN
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() and wrong.json()["error"]["code"] == "unauthenticated"
    assert "set-cookie" not in wrong.headers
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("admin" in m and "testclient" in m for m in warnings)
    assert any("nobody" in m for m in warnings)
    assert "placeholder-wrong" not in caplog.text


def test_login_backs_off_after_five_failures(claimed_client):
    for _ in range(5):
        r = claimed_client.post("/api/v1/auth/login", json={"username": "admin", "password": "x" * 10}, headers=ORIGIN)
        assert r.status_code == 401
    r = claimed_client.post("/api/v1/auth/login", json={"username": "admin", "password": ADMIN[1]}, headers=ORIGIN)
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
    assert int(r.headers["Retry-After"]) >= 1


def test_login_backs_off_per_user_across_addresses(claimed_client):
    for _ in range(5):
        claimed_client.app.state.login_backoff.record_failure("user:admin", time.monotonic())
    r = claimed_client.post("/api/v1/auth/login", json={"username": "ADMIN", "password": ADMIN[1]}, headers=ORIGIN)
    assert r.status_code == 429


def test_successful_login_resets_the_backoff(claimed_client):
    backoff = claimed_client.app.state.login_backoff
    for _ in range(4):
        claimed_client.post("/api/v1/auth/login", json={"username": "admin", "password": "x" * 10}, headers=ORIGIN)
    claimed_client.post("/api/v1/auth/login", json={"username": "admin", "password": ADMIN[1]}, headers=ORIGIN)
    assert len(backoff) == 0


def test_a_login_counts_as_a_failure_while_its_password_is_checked(claimed_client, monkeypatch):
    """So parallel guesses can't all pass the backoff check during argon2's verify."""
    backoff = claimed_client.app.state.login_backoff
    keys_during_check = []
    real = Users.authenticate

    def spy(self, username, password):
        keys_during_check.append(len(backoff))
        return real(self, username, password)

    monkeypatch.setattr(Users, "authenticate", spy)
    r = claimed_client.post("/api/v1/auth/login", json={"username": "admin", "password": ADMIN[1]}, headers=ORIGIN)
    assert r.status_code == 200
    assert keys_during_check == [2] and len(backoff) == 0  # the IP and user keys, then forgiven


def test_login_on_an_unclaimed_device_is_409(client):
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": ADMIN[1]}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_claimed"


def test_logout_clears_the_cookie_and_get_logout_redirects(claimed_client, login):
    login(claimed_client, *ADMIN)
    r = claimed_client.post("/api/v1/auth/logout", headers=ORIGIN, json={})
    assert r.status_code == 204 and f'{COOKIE_NAME}=""' in r.headers["set-cookie"]
    assert verify(claimed_client).status_code == 401

    login(claimed_client, *ADMIN)
    r = claimed_client.get("/logout", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, "/login")
    assert f'{COOKIE_NAME}=""' in r.headers["set-cookie"]
    assert verify(claimed_client).status_code == 401


def test_logout_everywhere_invalidates_the_other_session(claimed_client, login):
    second = other_client(claimed_client)
    login(claimed_client, *ADMIN)
    login(second, *ADMIN)
    assert verify(second).status_code == 200
    r = claimed_client.post("/api/v1/auth/logout-everywhere", headers=ORIGIN, json={})
    assert r.status_code == 204
    assert verify(second).status_code == 401
    assert verify(claimed_client).status_code == 401


def test_logout_everywhere_needs_a_session(claimed_client):
    r = claimed_client.post("/api/v1/auth/logout-everywhere", headers=ORIGIN, json={})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"


def test_session_is_never_401_on_an_unclaimed_device(client):
    r = client.get("/api/v1/auth/session")
    assert r.status_code == 200 and r.json() == {"claimed": False, "eula_accepted": False, "user": None}


def test_session_is_never_401_without_a_login(claimed_client):
    r = claimed_client.get("/api/v1/auth/session")
    assert r.status_code == 200 and r.json() == {"claimed": True, "eula_accepted": True, "user": None}
    claimed_client.cookies.set(COOKIE_NAME, "garbage")
    assert claimed_client.get("/api/v1/auth/session").json()["user"] is None


def issue_old_cookie(client, days=2):
    """A valid cookie for the admin, issued `days` ago."""
    app = client.app
    admin = Users(app.state.state).by_username("admin")
    return app.state.sessions.issue(admin.id, admin.session_epoch, now=time.time() - days * 86400)


def test_old_cookie_is_refreshed(claimed_client):
    claimed_client.cookies.set(COOKIE_NAME, issue_old_cookie(claimed_client))
    r = verify(claimed_client)
    assert r.status_code == 200
    (cookie,) = set_cookie_headers(r)
    assert cookie.startswith(f"{COOKIE_NAME}=") and f"Max-Age={MAX_AGE}" in cookie
    new = cookie.split(";")[0].split("=", 1)[1]
    assert claimed_client.app.state.sessions.load(new).iat >= int(time.time()) - 5


def test_expired_cookie_is_401(claimed_client):
    claimed_client.cookies.set(COOKIE_NAME, issue_old_cookie(claimed_client, days=8))
    assert verify(claimed_client).status_code == 401


@pytest.fixture
def probe_client(settings, monkeypatch):
    """An app with a route behind current_user and one behind require_admin, beside the real modules."""
    router = APIRouter()

    @router.get("/me")
    def me(user=Depends(current_user)):
        return {"username": user.username}

    @router.get("/admin-only")
    def admin_only(user=Depends(require_admin)):
        return {"username": user.username}

    monkeypatch.setattr("tm_control.modules.MODULES", [*MODULES, Module("probe", router)])
    client = TestClient(create_app(settings), base_url=BASE)
    Device(client.app.state.state).claim(*ADMIN, client.app.state.eula.version)
    return client


def test_current_user_needs_a_session_and_refreshes_an_old_cookie(probe_client, login):
    r = probe_client.get("/api/v1/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"

    probe_client.cookies.set(COOKIE_NAME, issue_old_cookie(probe_client))
    r = probe_client.get("/api/v1/me")
    assert r.status_code == 200 and r.json() == {"username": "admin"}
    (cookie,) = set_cookie_headers(r)
    assert cookie.startswith(f"{COOKIE_NAME}=")

    login(probe_client, *ADMIN)
    assert set_cookie_headers(probe_client.get("/api/v1/me")) == []


def test_require_admin_refuses_viewers(probe_client, login):
    add_viewer(probe_client)
    login(probe_client, *VIEWER)
    r = probe_client.get("/api/v1/admin-only")
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    login(probe_client, *ADMIN)
    assert probe_client.get("/api/v1/admin-only").status_code == 200


# Download links: Android's sign-in window hands a download to a helper that sends no cookie


def link(client, files="/db/tmdb.sqlite"):
    return client.post("/api/v1/auth/download-link", json={"files": files}, headers=ORIGIN)


def admin_link(client, login, files="/db/tmdb.sqlite"):
    login(client, *ADMIN)
    return link(client, files).json()["url"]


def test_an_admin_gets_a_link_with_the_token_last(claimed_client, login):
    url = admin_link(claimed_client, login)
    assert url.startswith("/storefiles?files=/db/tmdb.sqlite&tm_token=")
    assert len(url.rpartition("=")[2]) == 43


def test_a_links_files_are_encoded(claimed_client, login):
    files = "a b.json,c&d=e.json"
    query = parse_qs(urlsplit(admin_link(claimed_client, login, files)).query)
    assert list(query) == ["files", "tm_token"] and query["files"] == [files]


def test_a_link_needs_an_admin_on_the_devices_own_page(claimed_client, login):
    assert link(claimed_client).status_code == 401
    login(claimed_client, *ADMIN)
    assert claimed_client.post("/api/v1/auth/download-link", json={"files": "x.json"}).status_code == 403  # no Origin
    add_viewer(claimed_client)
    viewer = other_client(claimed_client)
    login(viewer, *VIEWER)
    assert link(viewer).status_code == 403


@pytest.mark.parametrize("files", ["", "x" * 2049])
def test_a_link_needs_files(claimed_client, login, files):
    login(claimed_client, *ADMIN)
    assert link(claimed_client, files).status_code == 422


def test_verify_passes_a_database_copy_link_once_without_a_session(claimed_client, login):

    login(claimed_client, *ADMIN)
    r = claimed_client.post(
        "/api/v1/sharing/download", json={"location": "approximate", "size": 8},
        headers={**ORIGIN, "Content-Type": "application/json"},
    )
    assert r.status_code == 200, r.text
    url = r.json()["url"]
    assert "files=tmdb-copy-" in url
    helper = other_client(claimed_client)
    assert verify(helper, url, role="admin").status_code == 200
    assert verify(helper, url, role="admin").status_code == 401


def test_a_link_passes_verify_once_without_a_cookie(claimed_client, login):
    url = admin_link(claimed_client, login)
    helper = other_client(claimed_client)
    r = verify(helper, url, role="admin")
    assert r.status_code == 200
    assert (r.headers["X-TM-User"], r.headers["X-TM-Role"]) == ("admin", "admin")
    assert "X-TM-Frigate-Secret" not in r.headers and "X-TM-NR-Token" not in r.headers
    assert set_cookie_headers(r) == []
    assert verify(helper, url, role="admin").status_code == 401


def test_a_request_with_a_session_leaves_the_link_unused(claimed_client, login):
    url = admin_link(claimed_client, login)
    r = verify(claimed_client, url, role="admin")
    assert r.status_code == 200 and "X-TM-Frigate-Secret" in r.headers
    assert verify(other_client(claimed_client), url, role="admin").status_code == 200


@pytest.mark.parametrize(
    "change",
    [
        lambda url: url.replace("/storefiles?", "/storefiles/?"),
        lambda url: url.replace("/storefiles?", "/dashboard/?"),
        lambda url: url.replace("/storefiles?", "/frigate/../storefiles?"),
        lambda url: url + "&files=events.json",
        lambda url: url + "&other=1",
        lambda url: url + "&tm_token=" + url.rpartition("=")[2],
        lambda url: url.replace("tmdb.sqlite", "tmdb.sqlite-wal"),
    ],
)
def test_verify_refuses_a_link_that_was_changed(claimed_client, login, change):
    url = admin_link(claimed_client, login)
    assert verify(other_client(claimed_client), change(url), role="admin").status_code == 401


def test_a_link_opens_no_viewer_location(claimed_client, login):
    url = admin_link(claimed_client, login)
    assert verify(other_client(claimed_client), url, role="viewer").status_code == 401


def test_verify_refuses_a_link_from_another_address_and_spends_it(claimed_client, login):
    url = admin_link(claimed_client, login)
    elsewhere = TestClient(claimed_client.app, base_url=BASE, client=("10.42.0.24", 50000))
    assert verify(elsewhere, url, role="admin").status_code == 401
    assert verify(other_client(claimed_client), url, role="admin").status_code == 401


def test_a_link_ends_with_the_users_sessions(claimed_client, login):
    url = admin_link(claimed_client, login)
    users = Users(claimed_client.app.state.state)
    users.bump_epoch(users.by_username("admin").id)
    assert verify(other_client(claimed_client), url, role="admin").status_code == 401


def test_a_link_waits_for_the_license_agreement_like_a_session(claimed_client, login, monkeypatch):
    url = admin_link(claimed_client, login)
    monkeypatch.setattr(claimed_client.app.state, "eula", Eula(version="2", markdown="# New terms\n"))
    assert verify(other_client(claimed_client), url, role="admin").status_code == 401


def test_the_login_redirect_leaves_the_token_out(claimed_client):
    r = verify(claimed_client, "/storefiles?files=x.json&tm_token=PLACEHOLDER", role="admin")
    assert r.status_code == 401 and login_next(r) == "/storefiles?files=x.json"


def test_no_log_line_holds_the_token(claimed_client, login, caplog):
    caplog.set_level(logging.INFO)
    url = admin_link(claimed_client, login)
    verify(other_client(claimed_client), url, role="admin")
    assert "download link made" in caplog.text and "download link used" in caplog.text
    assert url.rpartition("=")[2] not in caplog.text
