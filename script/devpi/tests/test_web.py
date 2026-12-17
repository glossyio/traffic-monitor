"""The reverse proxy, the login in front of the apps, and the apps behind it, on the Pi and from this machine.

The checks that log in (tm-control M2 and M3) skip until the inventory has the unit's admin login as tm_control_login.
They make their own viewer account, tmdev-viewer-<random>, and delete it afterwards.
"""

import io
import json
import re
import secrets
import shlex
import shutil
import socket
import sqlite3
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from contextlib import closing
from pathlib import Path

import pytest
import yaml
from devpi_checks import (API, TM_INTERNAL_STATUS, UNCLAIMED, NoRedirect, Redacted, broker_login, db_query,
                          detector_name, entered_secret_states, is_claimed, mounting_state, places_state,
                          read_root_file, request_from_this_machine, require_pii_free, retry_after, role_vars,
                          service_active_seconds, session, set_secret_table, status_checks, tm_internal_answer, tm_internal_token,
                          tm_login_or_none)

TM_CONTROL_PORT = role_vars()["tmsetup_tm_control_port"]
SECRETS_DIR = role_vars()["tmsetup_secrets_dir"]
# The secrets a person types in on the Device page; tmsetup creates each file empty, which means not set
ENTERED_SECRETS = role_vars()["tmsetup_entered_secret_names"]

# Prefix locations from `nginx -T`; exact (=), regex (~), and named (@) locations are skipped,
# since those are error pages and internal routes rather than apps.
LOCATION = re.compile(r"^\s*location\s+(?:\^~\s*)?(/\S*)\s*\{", re.MULTILINE)
DIRECT_PORTS = [(1880, "/"), (5000, "/api/version"), (1984, "/api/streams"), (TM_CONTROL_PORT, f"{API}/health")]
# Locations whose own path doesn't show them working, and what to request instead. /api/ itself is tm-control's 404;
# /assets/ serves only the UI's built files, so test_proxied_locations_respond requests one the home page names;
# /vendor/ serves only named files too (its own folder is a 404), so the charts library is requested.
PROBE_INSTEAD = {"/api/": f"{API}/health", "/vendor/": "/vendor/echarts.min.js"}
# Locations that must answer exactly this (/vendor/'s file has no login, so a redirect there is a fault). The rest
# pass with anything but a 404, a 5xx, or no answer, which includes the app paths' 302 to the login page.
MUST_ANSWER = {"/": "200", "/api/": "200", "/assets/": "200", "/vendor/": "200"}
# 404 on purpose; test_verify_and_auth_locations_are_hidden and test_tm_internal_is_hidden_behind_the_proxy check them
HIDDEN_LOCATIONS = {f"{API}/auth/verify", "/nr/tm-internal/"}
ASSET = re.compile(r"/assets/[\w.-]+\.(?:js|css)")


def http_status(host, url, host_header=None):
    header = f"-H {shlex.quote('Host: ' + host_header)} " if host_header else ""
    # host.run, not check_output: when curl can't connect it exits non-zero and still prints 000.
    return host.run(f"curl -s -o /dev/null -w '%{{http_code}}' --max-time 10 {header}{url}").stdout.strip()


def test_nginx_config_valid(host):
    with host.sudo():
        result = host.run("podman exec revproxy nginx -t")
    assert result.rc == 0, result.stderr.strip()


def location_fails(location, code):
    if location in MUST_ANSWER:
        return code != MUST_ANSWER[location]
    return code in ("000", "404") or code.startswith("5")


def test_proxied_locations_respond(host, address):
    """Every location the running proxy serves answers without a 404, a 5xx, or a timeout.

    Requests carry the Pi's address as Host, as a browser's would. With Host: localhost, the
    nginx image's stock default.conf (server_name localhost) would answer instead.
    """
    with host.sudo():
        config = host.check_output("podman exec revproxy nginx -T 2>/dev/null")
    locations = sorted(set(LOCATION.findall(config)) - HIDDEN_LOCATIONS)
    assert "/" in locations, f"no 'location /' in the running config; found {locations}"
    probes = dict(PROBE_INSTEAD)
    if "/assets/" in locations:
        home = host.run(f"curl -s --max-time 10 -H {shlex.quote('Host: ' + address)} http://localhost/").stdout
        asset = ASSET.search(home)
        assert asset, "the home page names no /assets/ file; was tm-control's UI built into the revproxy image?"
        probes["/assets/"] = asset.group(0)
    statuses = {path: http_status(host, f"http://localhost{probes.get(path, path)}", address) for path in locations}
    failing = {path: code for path, code in statuses.items() if location_fails(path, code)}
    assert not failing, f"proxied paths failing: {failing} (all: {statuses}; requested instead: {probes})"


@pytest.mark.parametrize("port, path", DIRECT_PORTS)
def test_direct_port_responds(host, port, path):
    code = http_status(host, f"http://localhost:{port}{path}")
    assert code == "200", f"http://localhost:{port}{path} returned {code}"


def test_home_page_reachable_from_this_machine(address):
    """The home page (tm-control's UI) opens without a session, from the network."""
    status = request_from_this_machine(address, "/").status
    assert status == 200, f"/ from this machine: {status}"


# Edge and ports (tm-control M1): from this machine, only nginx answers, and /feeds is view-only.
# Before M1 the pod also published Frigate's go2rtc (1964), port 8080, and Frigate's restream ports (8564, 8565).
# tm-control (M2) listens on 8090.
CLOSED_TO_NETWORK = [1880, 1964, 1984, 5000, 8080, 8564, 8565, 8971, TM_CONTROL_PORT]  # 1883: see the MQTT tests
CLOSED = ("refused", "timed out")


def port_state(address, port):
    """'open', 'refused', or 'timed out' from this machine, or the error's type. Never includes the address."""
    try:
        socket.create_connection((address, port), timeout=5).close()
    except ConnectionRefusedError:
        return "refused"
    except TimeoutError:
        return "timed out"
    except OSError as error:
        return type(error).__name__
    return "open"


def check_closed_to_this_machine(address, port):
    assert port_state(address, 80) == "open", "port 80 doesn't answer from this machine, so a closed port shows nothing"
    state = port_state(address, port)
    assert state in CLOSED, f"port {port} is {state} from this machine"


@pytest.mark.parametrize("port", CLOSED_TO_NETWORK)
def test_app_port_closed_to_the_network(address, port):
    """The apps listen on 127.0.0.1 only, so from this machine their ports refuse or time out."""
    check_closed_to_this_machine(address, port)


def status_from_this_machine(address, path, method="GET", cookie=None):
    """The HTTP status, or why there was none. Never includes the address.

    Redirects aren't followed: without a session every app path is a 302 to the login page, which answers 200.
    """
    return request_from_this_machine(address, path, method, cookie).status


@pytest.fixture(scope="module")
def admin_session(address, tm_login):
    """The inventory admin's session cookie (Redacted), from one login per module from this machine."""
    username, password = tm_login
    return session(address, username, password)


def user_ids_named(address, admin_session, username):
    """(status of the user list, ids of the accounts with this name, or None if the list couldn't be read).

    Only ids come back, so no caller's local holds the other accounts' names for pytest -l to print.
    """
    listing = request_from_this_machine(address, f"{API}/users", cookie=admin_session)
    found = listing.json() if listing.status == 200 else None
    users = found.get("users") if isinstance(found, dict) else None
    if not isinstance(users, list):
        return listing.status, None
    return listing.status, [user["id"] for user in users if user.get("username") == username]


def delete_user(address, admin_session, username):
    """Delete the account with this name, if there is one. It's found by name, so it goes even when the request that
    created it failed after the account was made."""
    status, ids = user_ids_named(address, admin_session, username)
    assert ids is not None, f"couldn't list the users to delete {username}: HTTP {status}"
    for user_id in ids:
        deleted = request_from_this_machine(address, f"{API}/users/{user_id}", "DELETE", admin_session)
        assert deleted.status == 204, (f"deleting the test account {username} answered HTTP {deleted.status}; "
                                       "delete it on the device's Users page")


@pytest.fixture(scope="module")
def viewer_session(address, admin_session):
    """A viewer account made through the API for these tests, logged in: yields its session cookie (Redacted).

    The account is deleted afterwards, even when a test, the login, or the account's creation fails.
    """
    username = f"tmdev-viewer-{secrets.token_hex(4)}"
    password = Redacted(secrets.token_urlsafe(18), "test viewer's password")
    try:
        created = request_from_this_machine(address, f"{API}/users", "POST", admin_session,
                                            {"username": username, "password": password})
        assert created.status == 201, f"creating the test viewer {username} answered HTTP {created.status}"
        yield session(address, username, password)
    finally:
        delete_user(address, admin_session, username)


@pytest.mark.parametrize(
    "path, method, expected",
    [
        ("/feeds/", "GET", 200),
        ("/feeds/api/streams", "GET", 200),
        ("/feeds/api", "GET", 403),
        ("/feeds/api/config", "GET", 403),
        ("/feeds/api/log", "GET", 403),
        ("/feeds/api/stream.mp4?src=exec:id", "GET", 403),
        ("/feeds/api/stream.mp4?src=exec%3Aid", "GET", 403),
        ("/feeds/api/stream.mp4?%73rc=rtsp://192.0.2.1/x", "GET", 403),
        ("/feeds/api/stream.mp4?SRC=picam_h265_detect&src=rtsp://192.0.2.1/x", "GET", 403),
        ("/feeds/api/ws?dst=picam_h265_detect", "GET", 403),
        ("/feeds/api/streams?src=x", "POST", 403),
    ],
)
def test_feeds_is_view_only_from_this_machine(address, admin_session, path, method, expected):
    """With the admin session: since M2 only admins can open /feeds/, and it stays view-only for them."""
    status = status_from_this_machine(address, path, method, admin_session)
    assert status == expected, f"{method} {path} returned {status}"


@pytest.mark.parametrize(
    "query, expected",
    [
        ("", 400),
        ("?files=tmdev-missing.json", 404),
        ("?files=../tmdb.sqlite", 400),
        ("?files=../temp-other.json", 400),
        ("?files=-v", 400),
        ("?files=a%20b.json", 400),
        # A database copy's ticket that was never made, or has run out: no ticket is 404, as a missing file is
        ("?files=tmdb-copy-" + "0" * 32, 404),
    ],
)
def test_data_export_errors_from_this_machine(address, admin_session, query, expected):
    """Node-RED's download endpoint answers through the proxy with real error statuses (#211, #223).

    With the admin session: since M2, /storefiles is for admins only."""
    status = status_from_this_machine(address, f"/storefiles{query}", cookie=admin_session)
    assert status == expected, f"/storefiles{query} returned {status}"


def download_link(address, admin_session):
    """A one-time /storefiles link for a file that doesn't exist (Redacted, so no failure prints it), or a failure."""
    answer = request_from_this_machine(address, f"{API}/auth/download-link", "POST", admin_session,
                                       {"files": "tmdev-missing.json"})
    url = answer.json().get("url") if answer.status == 200 and isinstance(answer.json(), dict) else None
    assert isinstance(url, str) and url.startswith("/storefiles?"), f"download-link answered HTTP {answer.status}"
    return Redacted(url, "download link")


def test_a_download_link_works_once_without_the_cookie(host, address, admin_session):
    """Android's sign-in window hands a download to a helper that sends no cookie; a link lets it in once.

    No file is downloaded: the link names a missing file, so Node-RED's 404 shows the login check passed.
    """
    url = download_link(address, admin_session)
    assert request_from_this_machine(address, url).status == 404, "the link's first use without a cookie"
    again = request_from_this_machine(address, url)
    # Redacted: if the token ever leaked into the redirect, pytest -l mustn't print it
    location = Redacted(again.headers.get("Location") or "", "login redirect")
    to_login, holds_token = location.startswith("/login?next="), "tm_token" in urllib.parse.unquote(location)
    expected = (302, True, False)
    assert (again.status, to_login, holds_token) == expected, "the link's second use: (status, to login, holds token)"

    # From the Pi itself to its own address: another client address than this machine's
    other = Redacted(shlex.quote(f"http://{address}{download_link(address, admin_session)}"), "download link")
    status = host.run(f"curl -s -o /dev/null -w '%{{http_code}}' --max-time 10 {other}").stdout.strip()
    assert status == "302", "a link used from another address"


def curl_outcome(result):
    """curl's exit code, the HTTP status it printed last, and whether the headers offered a file to save.

    The headers aren't returned: Content-Disposition's filename starts with the device ID.
    """
    lines = result.stdout.strip().splitlines()
    return result.rc, lines[-1] if lines else "", "content-disposition" in result.stdout.lower()


def test_failed_data_export_ends_the_download(host, expect, codedir, codeowner):
    """When tar fails, Node-RED ends the download instead of leaving it open (#223)."""
    if not expect["pii_free"]:
        pytest.skip("writes a file into the Pi's data folder; set tm_expect.pii_free: true (bench units only)")
    if codeowner == "root":
        pytest.skip("Node-RED runs as root, so it can read the planted file")
    temp = f"{codedir}/node-red-tm/db/temp"
    with host.sudo():
        if host.run(f"test -d {temp}").rc != 0:
            pytest.skip("Node-RED hasn't created db/temp yet")
        # An empty file only root can read: it exists, so validation passes, and tar fails on it.
        host.check_output(f"install -m 000 /dev/null {temp}/tmdev-unreadable.json")
    try:
        # Straight to Node-RED on the Pi, so nginx's read timeout can't end a download that Node-RED left open.
        result = host.run("curl -s -o /dev/null -D - -w '%{http_code}' --max-time 20 "
                          "'http://localhost:1880/storefiles?files=tmdev-unreadable.json'")
    finally:
        with host.sudo():
            host.check_output(f"rm -f {temp}/tmdev-unreadable.json")
    rc, status, offers_file = curl_outcome(result)
    # 500 if tar failed before sending anything; otherwise the connection is cut mid-download (curl exit 18).
    # Before #223's fix the download stayed open until curl gave up (exit 28).
    assert (rc, status) in {(0, "500"), (18, "200")}, f"curl exit {rc}, HTTP {status or 'none'}"
    if status == "500":
        assert not offers_file, "the browser would save the error as a file"


def test_data_export_tars_a_database_copy(host, expect, codedir):
    """The database download tars a VACUUM INTO copy, then removes it (2026-10-25)."""
    if not expect["pii_free"]:
        pytest.skip("downloads the whole database; set tm_expect.pii_free: true (bench units only)")
    # The archive stays on the Pi: only its file list comes back.
    listing = host.run("curl -sf --max-time 900 'http://localhost:1880/storefiles?files=/db/tmdb.sqlite' | tar tzf -")
    rc, members, stderr = listing.rc, listing.stdout.split(), listing.stderr.strip()
    assert (rc, members) == (0, ["tmdb.sqlite"]), stderr
    with host.sudo():
        leftovers = host.run(f"find {codedir}/node-red-tm/db/snapshot -mindepth 1").stdout.split()
    assert leftovers == []


def test_data_export_copy_failure_is_an_http_error(host, expect, codedir, codeowner):
    """If the database copy fails, the download is a 500 with no file to save."""
    if not expect["pii_free"]:
        pytest.skip("writes into the Pi's data folder; set tm_expect.pii_free: true (bench units only)")
    if codeowner == "root":
        pytest.skip("Node-RED runs as root, so it can write to the planted folder")
    snapshot = f"{codedir}/node-red-tm/db/snapshot"
    try:
        with host.sudo():
            # The copies' folder, owned by root and read-only, so Node-RED can't make the copy's own folder in it
            host.check_output(f"rm -rf {snapshot} && install -d -m 0555 -o root -g root {snapshot}")
        result = host.run("curl -s -o /dev/null -D - -w '%{http_code}' --max-time 60 "
                          "'http://localhost:1880/storefiles?files=/db/tmdb.sqlite'")
    finally:
        with host.sudo():
            host.check_output(f"rm -rf {snapshot}")
    rc, status, offers_file = curl_outcome(result)
    assert (rc, status) == (0, "500"), f"curl exit {rc}, HTTP {status or 'none'}"
    assert not offers_file, "the browser would save the error as a file"


def test_node_red_has_sqlite_for_the_database_copy(host):
    """A database copy's locations are written with Node's own sqlite module, which settings.js hands the flows as a
    global; the image's Node must have it."""
    with host.sudo():
        result = host.run("podman exec node-red-tm node -e \"require('node:sqlite')\"")
    assert result.rc == 0, result.stderr.strip().splitlines()[-1:] or f"exit {result.rc}"


# The three kinds of copy the Download your data card asks for, and the file each one's archive holds
COPY_KINDS = {"none": "tmdb-no-locations", "approximate": "tmdb-approximate-locations", "exact": "tmdb-exact-locations"}


def sharing_download_answer(address, cookie, location, size=None, pictures=None):
    """(HTTP status, the link as Redacted or None, the error's code or None) of POST /sharing/download for a copy with
    this location (and, for approximate, this size, and these picture ids, looked at) as this session. It also makes a
    one-time link and a ticket on the device, which run out in ten minutes; with pictures, a hand-over folder that
    waits an hour."""
    body = {"location": location} if size is None else {"location": location, "size": size}
    if pictures:
        body.update(pictures=pictures, looked=True)
    answer = request_from_this_machine(address, f"{API}/sharing/download", "POST", cookie, body)
    found = answer.json()
    found = found if isinstance(found, dict) else {}
    url = found.get("url")
    error = found.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    return answer.status, Redacted(url, "sharing download link") if isinstance(url, str) else None, code


def _link_request(address, cookie, url):
    """The request for a download link as this session, shared by the helpers that fetch one."""
    request = urllib.request.Request(f"http://{address}{url}")
    request.add_header("Cookie", cookie)
    return request


def list_archive(address, cookie, url):
    """List the tar.gz this link serves without keeping any of it: (HTTP status or why there was none, the
    Content-Disposition header, and the members as (name, is a directory, size) tuples). The response is read as a
    stream and every member's data is skipped as the reader moves on; nothing is written to disk, extracted, or opened,
    and the response is closed before this returns. Never raises for an HTTP, network, or archive error. The header
    names the device's host, so a caller compares it and never prints it."""
    request = _link_request(address, cookie, url)
    try:
        # The copy is made before the first byte, so the wait is the database's size
        with urllib.request.build_opener(NoRedirect).open(request, timeout=900) as response:
            status, disposition = response.status, response.headers.get("Content-Disposition") or ""
            with tarfile.open(fileobj=response, mode="r|gz") as packed:
                members = [(member.name.rstrip("/"), member.isdir(), member.size) for member in packed]
            return status, disposition, members
    except urllib.error.HTTPError as error:
        return error.code, "", []
    except (urllib.error.URLError, OSError, tarfile.TarError, EOFError) as error:
        return f"no answer or no archive ({type(getattr(error, 'reason', error)).__name__})", "", []


def download_to(address, cookie, url, path, headers=None):
    """Fetch this link from this machine into the file at this path, a block at a time (a database can be gigabytes).
    Returns the HTTP status, or why there was none. Never raises for an HTTP or network error, and nothing it returns
    holds the address, the cookie, or the link. Given a dict as `headers`, it fills it with the Content-Disposition
    header the answer carried (the archive's name), when it had one."""
    request = _link_request(address, cookie, url)
    try:
        # The copy is made before the first byte, so the wait is the database's size
        with urllib.request.build_opener(NoRedirect).open(request, timeout=900) as response, open(path, "wb") as saved:
            if headers is not None:
                headers["Content-Disposition"] = response.headers.get("Content-Disposition") or ""
            while block := response.read(1 << 20):
                saved.write(block)
            return response.status
    except urllib.error.HTTPError as error:
        return error.code
    except (urllib.error.URLError, OSError) as error:
        return f"no answer ({type(getattr(error, 'reason', error)).__name__})"


# What a copy adds, by kind: its table, the column that says it is a location, and the view over deployment
ADDED_BY_THE_COPY = {
    "approximate": ("survey_approximate_location", "deployment_approximate", "approximate_lat"),
    "exact": ("survey_exact_location", "deployment_exact", "exact_lat"),
}
ADDED_NAMES = [name for table, view, _ in ADDED_BY_THE_COPY.values() for name in (table, view)]
# The two tables a copy with a location adds for the public map's choices, once the map is live and the device shares
MAP_TABLES = ("sharing_consent", "survey_public_map")
MOST_MAP_PLACES = 200


def counts_in_the_copy(path):
    """What the downloaded copy holds, as counts only: its integrity check, the rows of deployment with a lat and with a
    lat and no location_precision, which of the tables and views a copy adds it has, the rows of each added table
    (and, for the approximate one, those with a radius_m above 0), and the rows of each added view with its lat."""
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as copy:
        found = {
            "integrity_check": copy.execute("PRAGMA integrity_check").fetchone()[0],
            "deployment with a lat": copy.execute(
                "SELECT count(*) FROM deployment WHERE lat IS NOT NULL").fetchone()[0],
            "deployment with a lat and no location_precision": copy.execute(
                "SELECT count(*) FROM deployment WHERE lat IS NOT NULL AND location_precision IS NULL").fetchone()[0],
            "added": sorted(row[0] for row in copy.execute(
                f"SELECT name FROM sqlite_master WHERE name IN ({', '.join('?' * len(ADDED_NAMES))})", ADDED_NAMES)),
        }
        for table, view, column in ADDED_BY_THE_COPY.values():
            if table in found["added"]:
                found[table] = copy.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            if view in found["added"]:
                found[view] = copy.execute(f"SELECT count(*) FROM {view} WHERE {column} IS NOT NULL").fetchone()[0]
        if "survey_approximate_location" in found["added"]:
            found["survey_approximate_location with a radius_m"] = copy.execute(
                "SELECT count(*) FROM survey_approximate_location WHERE radius_m > 0").fetchone()[0]
        # The public map's two tables: which the copy has, and counts of their rows (never a lat or a lon)
        found["map tables"] = sorted(row[0] for row in copy.execute(
            f"SELECT name FROM sqlite_master WHERE name IN ({', '.join('?' * len(MAP_TABLES))})", MAP_TABLES))
        if "sharing_consent" in found["map tables"]:
            found["sharing_consent"] = copy.execute("SELECT count(*) FROM sharing_consent").fetchone()[0]
        if "survey_public_map" in found["map tables"]:
            found["survey_public_map"] = copy.execute("SELECT count(*) FROM survey_public_map").fetchone()[0]
            found["survey_public_map with a radius_m"] = copy.execute(
                "SELECT count(*) FROM survey_public_map WHERE radius_m > 0").fetchone()[0]
        return found


@pytest.mark.parametrize("location, size", [("none", None), ("approximate", 4), ("approximate", 32), ("exact", None)],
                         ids=["none", "approximate-4", "approximate-32", "exact"])
def test_a_copy_holds_the_location_that_was_chosen(host, address, admin_session, expect, codedir, location, size):
    """The archive from POST /sharing/download holds one file, named for the kind of copy, with the location that was
    chosen: none, no lat in `deployment` and no added table; approximate, the table survey_approximate_location and
    its view with a radius_m above 0 for each place, and, from size 32 up, a `deployment` table with no lat (it is
    finer than the area); exact, survey_exact_location and deployment_exact, and a `deployment` table that still
    carries its rounding. Once the public map is live and the device is sharing (`download.map_choices` in
    GET /sharing), a copy with a location also has the two tables of the public map's choices: sharing_consent with
    one row, and survey_public_map with at most 200 rows, each with a radius_m above 0; any other copy has neither.
    The device's own database never gets a table or a view, and keeps its rows' lat. No copy is left behind. An
    added table must have a row only when the database's deployment table names a place: the writer adds a place
    only when the copy's deployment rows name it, so a located place with no row (a unit with every sensor off) has
    none.

    Only counts are read and printed. The archive is fetched into a temporary folder here, removed afterwards, and
    not above 500 MB.
    """
    require_pii_free(expect)
    sharing = sharing_answer(address, admin_session)[1] or {}
    download = sharing.get("download") or {}
    places, bytes_ = download.get("exact_places"), download.get("database_bytes")
    # Whether the map is live and sharing is in force, read before the download starts
    map_choices = download.get("map_choices") is True
    if not isinstance(bytes_, int) or bytes_ > 500 * 1024 * 1024:
        pytest.skip("the database is over 500 MB or its size is unknown; the download isn't started by a test")
    if location == "exact" and places == 0:
        pytest.skip("no place this device has been at has a location (an exact copy answers 409)")
    live_sql = "SELECT count(*) FROM deployment WHERE lat IS NOT NULL"
    before = db_query(host, codedir, live_sql)[0][0]
    named_sql = "SELECT count(DISTINCT survey_id) FROM deployment WHERE survey_id IS NOT NULL"
    named = db_query(host, codedir, named_sql)[0][0]
    status, url, _ = sharing_download_answer(address, admin_session, location, size)
    assert status == 200 and url is not None, f"POST {API}/sharing/download for {location} answered HTTP {status}"
    folder = tempfile.mkdtemp(prefix="tmdev-copy-")
    try:
        archive, unpacked = Path(folder, "copy.tar.gz"), Path(folder, "unpacked")
        unpacked.mkdir()
        sent = {}
        fetched = download_to(address, admin_session, url, archive, sent)
        assert fetched == 200, f"fetching the database copy answered HTTP {fetched}"
        wanted = COPY_KINDS[location]
        assert sent["Content-Disposition"].endswith(f"_{wanted}.tar.gz\""), (
            f"the archive's name doesn't end _{wanted}.tar.gz")
        assert re.fullmatch(r'.*filename="tm-[0-9a-f]{16}_.+"', sent["Content-Disposition"]), (
            "the archive's name doesn't start with a device ID")
        with tarfile.open(archive) as packed:
            members = packed.getnames()
            assert members == [f"{wanted}.sqlite"], (
                f"the archive holds {len(members)} members, not just {wanted}.sqlite")
            packed.extract(members[0], unpacked, filter="data")
        found = counts_in_the_copy(unpacked / members[0])
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    after = db_query(host, codedir, live_sql)[0][0]
    assert found["integrity_check"] == "ok", "the copy's PRAGMA integrity_check isn't ok"
    adds = [] if location == "none" else list(ADDED_BY_THE_COPY[location][:2])
    assert found["added"] == sorted(adds), f"the copy adds {found['added']}, not {sorted(adds)}"
    emptied = location == "none" or size == 32
    if emptied:
        assert found["deployment with a lat"] == 0, (
            f"{found['deployment with a lat']} rows of the copy's deployment table have a lat")
    else:
        # The rows as stored: the live count from just before the download, to just after it, which a deployment
        # that starts meanwhile can raise
        assert before <= found["deployment with a lat"] <= after, (
            f"rows of the copy's deployment table with a lat: {found['deployment with a lat']}, "
            f"the database's: {before} before the download and {after} after it")
    if map_choices and location != "none":
        assert found["map tables"] == sorted(MAP_TABLES), (
            f"the copy has the public map's tables {found['map tables']}, not {sorted(MAP_TABLES)}")
        assert found["sharing_consent"] == 1, f"sharing_consent has {found['sharing_consent']} rows, not 1"
        shown = found["survey_public_map"]
        assert shown <= MOST_MAP_PLACES, f"survey_public_map has {shown} rows, over {MOST_MAP_PLACES}"
        assert found["survey_public_map with a radius_m"] == shown, (
            f"{shown - found['survey_public_map with a radius_m']} rows of survey_public_map have no radius_m above 0")
        print(f"{location} copy: sharing_consent {found['sharing_consent']} row, survey_public_map {shown} rows")
    else:
        assert found["map tables"] == [], f"the copy has the public map's tables {found['map tables']}, and shouldn't"
    if location == "approximate":
        rows = found["survey_approximate_location"]
        assert (1 if places and named else 0) <= rows <= places, (
            f"survey_approximate_location has {rows} rows for {places} places with a location "
            f"and {named} places the deployment table names")
        with_radius = found["survey_approximate_location with a radius_m"]
        assert with_radius == rows, f"{rows - with_radius} rows of survey_approximate_location have no radius_m above 0"
        assert (found["deployment_approximate"] >= 1) == (rows >= 1), (
            "deployment_approximate has an approximate_lat row only when survey_approximate_location has rows")
    if location == "exact":
        rows = found["survey_exact_location"]
        assert (1 if named else 0) <= rows <= places, (
            f"survey_exact_location has {rows} rows for {places} places with a location "
            f"and {named} places the deployment table names")
        assert (found["deployment_exact"] >= 1) == (rows >= 1), (
            "deployment_exact has an exact_lat row only when survey_exact_location has rows")
        key = "deployment with a lat and no location_precision"
        assert found[key] == 0, f"{found[key]} rows of the copy's deployment table have a lat and no location_precision"
    # The device's own database never holds a table or a view a copy adds, nor loses a lat, and the copy on the Pi is
    # gone
    holding = db_query(host, codedir, "SELECT count(*) FROM sqlite_master WHERE name IN "
                                      f"({', '.join(repr(name) for name in ADDED_NAMES + list(MAP_TABLES))})")[0][0]
    assert holding == 0, f"the device's tmdb.sqlite holds {holding} of the tables and views a copy adds"
    assert after >= before, f"the device's deployment table has {after} rows with a lat, after {before} before"
    # The copy is removed when the download ends, which can be a moment after the last byte reaches this machine
    for _ in range(10):
        with host.sudo():
            left = host.run(f"find {codedir}/node-red-tm/db/snapshot -mindepth 1").stdout.split()
        if not left:
            break
        time.sleep(1)
    assert left == [], f"db/snapshot holds {len(left)} entries after the download"


def test_no_copy_carries_map_choices_while_the_map_is_not_live(address, admin_session):
    """On a unit whose manifest says the public map isn't live, GET /sharing says no copy carries the map's choices
    (`download.map_choices` is false), so a download adds neither sharing_consent nor survey_public_map. Skipped on a
    unit where the map is live; test_a_copy_holds_the_location_that_was_chosen reads that case's archive."""
    status, state = sharing_answer(address, admin_session)
    assert status == 200 and state is not None, f"GET {API}/sharing with the admin session: HTTP {status}"
    if state.get("public_map_live") is True:
        pytest.skip("the unit's manifest says the public map is live")
    download = state.get("download")
    assert isinstance(download, dict), f"GET {API}/sharing gave an admin no download facts"
    assert download.get("map_choices") is False, (
        f"download.map_choices is {download.get('map_choices')!r} while public_map_live is false")


def test_camera_stream_needs_credentials(address):
    """go2rtc's RTSP server answers a DESCRIBE without credentials with 401."""
    request = f"DESCRIBE rtsp://{address}:8554/picam_h265_detect RTSP/1.0\r\nCSeq: 1\r\n\r\n"
    with socket.create_connection((address, 8554), timeout=5) as connection:
        connection.sendall(request.encode())
        reply = connection.recv(1024).decode(errors="replace").splitlines()
    status_line = reply[0] if reply else "go2rtc closed the connection without answering"
    assert status_line.startswith("RTSP/1.0 401"), status_line


def test_frigate_api_hides_the_rtsp_password(host):
    """Frigate fills the go2rtc RTSP password into the camera input, and its /api/config must not show it.

    Read on the Pi's port 5000, which needs no login; through the proxy it now needs a session. The comparison
    runs on the Pi, so the password never leaves it."""
    secret = f"{SECRETS_DIR}/go2rtc_rtsp_password"
    counts = host.run(
        'cfg=$(curl -sf --max-time 20 http://localhost:5000/api/config) && printf %s "$cfg" | grep -c ffmpeg; '
        f'printf %s "$cfg" | sudo grep -c -F -f {secret}'
    ).stdout.split()
    assert len(counts) == 2 and counts[0] != "0", "couldn't read Frigate's /api/config on the Pi's port 5000"
    assert counts[1] == "0", "Frigate's /api/config shows the go2rtc RTSP password"


def mqtt_connack(address, username=None, password=None, port=1883):
    """Send an MQTT 3.1.1 CONNECT and return the CONNACK return code: 0 accepted, 5 not authorized."""
    def field(text):
        data = text.encode()
        return len(data).to_bytes(2, "big") + data

    flags = 0x02 | (0x80 if username is not None else 0) | (0x40 if password is not None else 0)
    body = field("MQTT") + bytes([4, flags]) + (30).to_bytes(2, "big") + field("tmdev-check")
    body += (field(username) if username is not None else b"") + (field(password) if password is not None else b"")
    length, encoded = len(body), b""
    while True:
        length, digit = divmod(length, 128)
        encoded += bytes([digit | (0x80 if length else 0)])
        if not length:
            break
    with socket.create_connection((address, port), timeout=5) as connection:
        connection.sendall(b"\x10" + encoded + body)
        return connection.recv(4)[3]


def connack_code(address, username=None, password=None, port=1883):
    """mqtt_connack's return code, or -1 if the connection fails. Never raises, so no traceback shows the login."""
    try:
        return mqtt_connack(address, username, password, port)
    except Exception:
        return -1


def test_mqtt_port_follows_the_broker_login(host, address, expect, codedir):
    """MQTT is open to the network only with a broker login, and the broker enforces it (Task 10)."""
    username, password = broker_login(host, expect, codedir)
    if not (username and password):
        check_closed_to_this_machine(address, 1883)
        return
    # The assertion sees only the CONNACK codes, and connack_code never raises, so no message or traceback
    # carries the login.
    codes = (connack_code(address), connack_code(address, username, password + "x"),
             connack_code(address, username, password))
    assert codes == (5, 5, 0), f"CONNACK codes without, wrong, right login: {codes}"


# Retries for up to 30 seconds, because a deploy that restarts Node-RED leaves the broker down for a moment
PI_MQTT_CONNACK = """\
import socket, time
for attempt in range(30):
    try:
        s = socket.create_connection(('127.0.0.1', 1883), timeout=5)
        break
    except OSError:
        time.sleep(1)
s.sendall(bytes([0x10, 23]) + b'\\x00\\x04MQTT\\x04\\x02\\x00\\x1e\\x00\\x0btmdev-check')
print(s.recv(4)[3])
"""


def test_mqtt_broker_enforces_its_login_on_the_pi(host, expect, codedir):
    """On the Pi, a client without a login is refused exactly when a broker login is set."""
    username, password = broker_login(host, expect, codedir)
    expected = 5 if username and password else 0
    output = host.run("python3 -c " + shlex.quote(PI_MQTT_CONNACK)).stdout.strip()
    code = int(output) if output.isdigit() else -1
    assert code == expected, f"CONNACK without a login, on the Pi: {code}, expected {expected}"


FRIGATE_JOURNAL_COUNTS = (
    'out=$(journalctl -u frigate.service --since {since} --no-pager -o cat) || exit 3; '
    'printf "%s\\n" "$out" | grep -c .; printf "%s\\n" "$out" | grep -c -i "unable to connect to mqtt"'
)


def test_frigate_logs_in_to_the_mqtt_broker(host):
    """Frigate has reached the broker with its login since it last started (Task 10)."""
    with host.sudo():
        since = host.check_output("systemctl show -p ActiveEnterTimestamp --value frigate.service")
        assert since, "frigate.service has no start time; is it running?"
        result = host.run(FRIGATE_JOURNAL_COUNTS.format(since=shlex.quote(since)))
    assert result.rc != 3, "journalctl failed"
    counts = result.stdout.split()
    assert len(counts) == 2 and counts[0] != "0", f"couldn't count Frigate's journal lines since it started: {counts}"
    assert counts[1] == "0", f"{counts[1]} MQTT connection errors in Frigate's journal since it started"


# --- The login in front of the apps (tm-control M2) ------------------------------------------------------------------
# Every app path asks tm-control through nginx's auth_request (container/revproxy/tm/snippets/auth-*.conf).

APP_PATHS = ["/dashboard/", "/frigate/", "/ui/", "/nr/", "/feeds/", "/storefiles"]


@pytest.mark.parametrize("path", APP_PATHS)
def test_app_paths_redirect_to_login_without_a_session(address, path):
    """Without a session, each app path sends the browser to the login page, which returns to the path afterwards."""
    answer = request_from_this_machine(address, path)
    location = answer.headers.get("Location")
    if location == "/setup":
        pytest.skip(UNCLAIMED)
    expected = "/login?next=" + urllib.parse.quote(path, safe="/")
    assert (answer.status, location) == (302, expected), f"{path} without a session"


def test_redirects_are_relative(address):
    """nginx's own redirects keep the host and port the browser used (absolute_redirect off)."""
    answer = request_from_this_machine(address, "/frigate")
    assert (answer.status, answer.headers.get("Location")) == (301, "/frigate/")


HIDDEN_PATHS = {
    "verify": f"{API}/auth/verify",
    "verify-newline": f"{API}/auth/verify%0A",
    "verify-encoded-y": f"{API}/auth/verif%79",
    "verify-subpath": f"{API}/auth/verify/x",
    "verify-suffix": f"{API}/auth/verifyx",
    "auth": "/_auth",
    "auth-admin": "/_auth_admin",
}


@pytest.mark.parametrize("path", HIDDEN_PATHS.values(), ids=HIDDEN_PATHS.keys())
def test_verify_and_auth_locations_are_hidden(address, path):
    """Only nginx's internal /_auth locations may ask tm-control who's logged in, even when a client names a role.

    nginx itself answers: its HTML 404 page, not tm-control's JSON error, so the request never reached tm-control.
    """
    answer = request_from_this_machine(address, path, headers={"X-TM-Required-Role": "admin"})
    from_nginx = (answer.headers.get("Content-Type", "").startswith("text/html") and answer.json() is None
                  and b"<center>nginx" in answer.body)
    assert (answer.status, from_nginx) == (404, True), f"{path}: (status, nginx's own 404 page)"


def test_unavailable_page_is_served_for_errors(address):
    """The rescue page is internal: nginx serves it only for its own errors (see test_disruptive.py), never by name."""
    status = status_from_this_machine(address, "/unavailable.html")
    assert status == 404, f"/unavailable.html answered {status}"


# What an admin gets. Without files, /storefiles is Node-RED's own 400.
ADMIN_OPENS = [("/dashboard/", {200}), ("/frigate/", {200}), ("/ui/", {200}), ("/nr/", {200}), ("/feeds/", {200}),
               ("/storefiles", {400})]


@pytest.mark.parametrize("path, expected", ADMIN_OPENS, ids=[path for path, _ in ADMIN_OPENS])
def test_admin_session_opens_every_app(address, admin_session, path, expected):
    status = status_from_this_machine(address, path, cookie=admin_session)
    assert status in expected, f"{path} with the admin session answered {status}"


VIEWER_STATUSES = [("/nr/", 403), ("/feeds/", 403), ("/storefiles?files=x", 403), (f"{API}/users", 403),
                   ("/dashboard/", 200), ("/ui/", 200), ("/frigate/", 200)]


@pytest.mark.parametrize("path, expected", VIEWER_STATUSES, ids=[path for path, _ in VIEWER_STATUSES])
def test_viewer_gets_403_on_admin_paths(address, viewer_session, path, expected):
    """A viewer opens the dashboards and Frigate, and gets 403 on the admin apps and on tm-control's user list.

    The request sends no Accept header, as a script would; a page load gets the admin-only page instead
    (test_a_viewers_page_load_on_an_admin_app_goes_to_the_admin_only_page).
    """
    status = status_from_this_machine(address, path, cookie=viewer_session)
    assert status == expected, f"{path} with a viewer session answered {status}"


SCRIPT_LINE = b'<script src="/home-button.js" defer></script></head>'
PAGE = {"Accept": "text/html,application/xhtml+xml", "Accept-Encoding": "gzip"}
APP_PAGES = ["/dashboard/", "/frigate/", "/ui/", "/nr/", "/feeds/", "/feeds/stream.html"]


@pytest.mark.parametrize("path", APP_PAGES)
def test_app_pages_carry_the_home_button(address, admin_session, path):
    """nginx adds the script line to each app's page, once, and serves the page uncompressed to do it. No app may
    send a Content-Security-Policy, which could block the script."""
    answer = request_from_this_machine(address, path, cookie=admin_session, headers=PAGE)
    found = (answer.status, answer.headers.get("Content-Encoding"), answer.body.count(SCRIPT_LINE),
             answer.headers.get("Content-Security-Policy"))
    assert found == (200, None, 1, None), f"{path}: (status, Content-Encoding, script lines, Content-Security-Policy)"


def test_the_editors_node_html_gets_no_script_line(address, admin_session):
    """The Node-RED editor fetches its nodes' HTML with Accept: text/html. A node package whose editor HTML holds a
    literal </head> would get the line there; none does today."""
    answer = request_from_this_machine(address, "/nr/nodes", cookie=admin_session, headers=PAGE)
    found = (answer.status, answer.body.count(SCRIPT_LINE))
    assert found == (200, 0), "/nr/nodes: (status, script lines)"


def test_what_isnt_a_page_load_stays_compressed(address, admin_session):
    """The Dashboard compresses its page when asked; a request that isn't a page load must still get that."""
    answer = request_from_this_machine(address, "/dashboard/", cookie=admin_session,
                                       headers={"Accept": "*/*", "Accept-Encoding": "gzip"})
    found = (answer.status, answer.headers.get("Content-Encoding"))
    assert found == (200, "gzip"), "/dashboard/: (status, Content-Encoding)"


def test_home_button_script_is_served_without_a_login(address):
    """/home-button.js loads with no session, as JavaScript, is never served stale, and fits its size limit."""
    answer = request_from_this_machine(address, "/home-button.js")
    kind = (answer.headers.get("Content-Type") or "").split(";")[0]
    found = (answer.status, kind, answer.headers.get("Cache-Control"), len(answer.body) <= 10240)
    assert found == (200, "application/javascript", "no-cache", True), \
        "/home-button.js: (status, type, Cache-Control, within 10240 bytes)"


def test_the_charts_library_is_served_without_a_login(address):
    """/vendor/echarts.min.js, which the Monitoring dashboard's radar charts load, comes from the device: with no
    session, as JavaScript, never served stale, and whole (ECharts is about 1.1 MB)."""
    answer = request_from_this_machine(address, "/vendor/echarts.min.js")
    kind = (answer.headers.get("Content-Type") or "").split(";")[0]
    found = (answer.status, kind, answer.headers.get("Cache-Control"), len(answer.body) > 500_000,
             b".echarts=" in answer.body[:4096])
    assert found == (200, "application/javascript", "no-cache", True, True), \
        "/vendor/echarts.min.js: (status, type, Cache-Control, over 500 000 bytes, sets window.echarts)"


def test_a_vendor_file_that_isnt_there_is_a_404(address):
    """Never the control app's page with a 200: a browser would try to run it as a script."""
    answer = request_from_this_machine(address, "/vendor/none.js")
    assert answer.status == 404, f"/vendor/none.js answered {answer.status}"


def test_setup_status_names_the_unit_without_a_login(host, address):
    """The login, setup, and agreement pages put the unit's name in the tab and the title. Only whether it matches
    comes back, so no device name reaches the output."""
    answer = request_from_this_machine(address, f"{API}/setup/status")
    body = answer.json() if answer.status == 200 else {}
    same = isinstance(body, dict) and body.get("hostname") == host.run("hostname").stdout.strip()
    assert (answer.status, same) == (200, True), "GET /setup/status without a session: (status, names this unit)"


def test_the_favicon_is_served_without_a_login(address):
    """The control app's tab icon. Vite copies public/ files with their own mode, and the sources arrive with no
    world read, so a file nginx's worker can't read answers 403 and the browser shows another app's icon."""
    answer = request_from_this_machine(address, "/favicon.svg")
    kind = (answer.headers.get("Content-Type") or "").split(";")[0]
    assert (answer.status, kind) == (200, "image/svg+xml"), "/favicon.svg: (status, type)"


@pytest.mark.parametrize("path", ["/nr/", "/feeds/", "/storefiles?files=x"])
def test_a_viewers_page_load_on_an_admin_app_goes_to_the_admin_only_page(address, viewer_session, path):
    """A viewer who opens an admin app in a browser lands on /admin-only, not on a bare 403."""
    answer = request_from_this_machine(address, path, cookie=viewer_session, headers={"Accept": "text/html"})
    found = (answer.status, answer.headers.get("Location"))
    assert found == (302, "/admin-only"), f"{path}: (status, Location)"


COCKPIT_PORT = 9090


def test_cockpit_answers_at_the_root_of_its_own_port(address):
    """Cockpit is the rescue console: its login page loads at http://<device>:9090/, with no path, and without
    nginx or the control app's login."""
    answer = request_from_this_machine(f"{address}:{COCKPIT_PORT}", "/")
    html = answer.headers.get("Content-Type", "").startswith("text/html")
    assert (answer.status, html) == (200, True), "Cockpit on port 9090: (status, an HTML page)"


def test_nginx_does_not_proxy_cockpit(address):
    """/system/ is no app's path any more: nginx serves the control app's page for it and asks for no login."""
    answer = request_from_this_machine(address, "/system/")
    assert (answer.status, answer.headers.get("Location")) == (200, None), "/system/ without a session"


def system_account_fields(address, cookie):
    """{field: whether it names an account, or None if it's null} for the two answers that carry the system
    account's name. Only that comes back, so no local holds the name for pytest -l to print."""
    device = request_from_this_machine(address, f"{API}/system/device", cookie=cookie).json()
    info = request_from_this_machine(address, f"{API}/system/info", cookie=cookie).json()
    tm = info.get("tm") if isinstance(info, dict) else None
    values = {
        "GET /system/device's system_user": device.get("system_user", "") if isinstance(device, dict) else "",
        "GET /system/info's tm.installing_user": tm.get("installing_user", "") if isinstance(tm, dict) else "",
    }
    return {field: None if value is None else isinstance(value, str) and value != "" for field, value in values.items()}


def test_only_administrators_get_the_system_accounts_name(address, admin_session, viewer_session):
    """The Cockpit tile and setup name the system account for administrators; a viewer gets null in both answers that
    carry the name (#265). No value goes in the message, only which field of whose answer was wrong."""
    wrong = [f"the admin's {field}" for field, named in system_account_fields(address, admin_session).items()
             if named is not True]
    wrong += [f"the viewer's {field}" for field, named in system_account_fields(address, viewer_session).items()
              if named is not None]
    assert not wrong, "wrong: " + "; ".join(wrong)


# Headers a client could send to pass as an admin: Frigate reads the user's role from X-Forwarded-Groups (and would
# read Remote-*), and treats X-Server-Port 5000 as its internal, unauthenticated port. nginx sets X-Forwarded-User and
# -Groups from tm-control's answer and clears Remote-*; Frigate's own nginx sets X-Server-Port.
CLIENT_ROLE_HEADERS = {
    "forwarded-groups-and-remote-role": {"X-Forwarded-User": "admin", "X-Forwarded-Groups": "admin",
                                         "Remote-Role": "admin"},
    "remote-role-only": {"Remote-Role": "admin"},
    "server-port-5000": {"X-Server-Port": "5000"},
}
FRIGATE_ADMIN_ONLY = "/frigate/api/config/raw"


@pytest.mark.parametrize("headers", CLIENT_ROLE_HEADERS.values(), ids=CLIENT_ROLE_HEADERS.keys())
def test_frigate_ignores_client_supplied_roles(address, viewer_session, headers):
    status = request_from_this_machine(address, FRIGATE_ADMIN_ONLY, cookie=viewer_session, headers=headers).status
    assert status == 403, f"a viewer sending {sorted(headers)} got {status} from {FRIGATE_ADMIN_ONLY}"


def test_frigate_admin_page_opens_for_the_admin(address, admin_session):
    """The control for the test above: the same page opens with the admin session."""
    status = status_from_this_machine(address, FRIGATE_ADMIN_ONLY, cookie=admin_session)
    assert status == 200, f"{FRIGATE_ADMIN_ONLY} with the admin session answered {status}"


def user_in_json(address, path, cookie, username, *keys):
    """What an app's JSON at `path` says about its user, as (status, is JSON, the user found, it's `username`, role).

    Only bools and the role come back, so no local in a test holds a name for a failure or pytest -l to print.
    The user is at body[keys...]["username"]; tm-control lowercases usernames.
    """
    answer = request_from_this_machine(address, path, cookie=cookie)
    found = answer.json() if answer.status == 200 else None
    is_json = isinstance(found, dict)
    for key in keys:
        found = found.get(key) if isinstance(found, dict) else None
    named = found.get("username") if isinstance(found, dict) else None
    role = found.get("role") if isinstance(found, dict) else None
    return answer.status, is_json, bool(named), named == username.lower(), role


def test_frigate_knows_the_user(address, admin_session, tm_login):
    """The proxy passes who's logged in, and Frigate takes it: its profile is the inventory's admin, as admin."""
    status, is_json, has_user, same_user, role = user_in_json(address, "/frigate/api/profile", admin_session,
                                                              tm_login[0])
    assert is_json and has_user, f"/frigate/api/profile answered {status} without a user"
    assert same_user, "Frigate's profile names another user than tm_control_login's"
    assert role == "admin", f"Frigate gives the admin the role {role!r}"


def test_node_red_editor_opens_with_the_proxy_token(address, admin_session, tm_login):
    """For an admin, the proxy adds the editor token, so the editor opens without a login of its own (settings.js)."""
    without = status_from_this_machine(address, "/nr/settings")
    assert without == 302, f"/nr/settings without a session answered {without}"
    status, is_json, has_user, same_user, _ = user_in_json(address, "/nr/settings", admin_session, tm_login[0],
                                                           "user")
    assert is_json, f"/nr/settings with the admin session answered {status}, not settings"
    assert has_user, "Node-RED's settings name no user, so the editor would ask for its own login"
    assert same_user, "Node-RED's editor names another user than tm_control_login's"


LISTEN_SHOWN = {"127.0.0.1", "[::1]", "0.0.0.0", "[::]", "*", "[::ffff:127.0.0.1]"}


def tm_control_listeners(host):
    """The addresses tm-control's port listens on, and the listening pids. The raw ss output can hold the Pi's LAN
    address, so it stays in here, where pytest -l in the test can't print it."""
    with host.sudo():
        lines = [line for line in host.check_output(f"ss -Htlnp 'sport = :{TM_CONTROL_PORT}'").splitlines()
                 if line.strip()]
    # Loopback and wildcard addresses as they are; any other is the Pi's own address, which stays out of the run log
    listening = sorted({local if local.rsplit(":", 1)[0] in LISTEN_SHOWN else "<a LAN address>"
                        for local in (line.split()[3] for line in lines)})
    return listening, sorted(set(re.findall(r"pid=(\d+)", "\n".join(lines))))


def test_tm_control_listens_on_loopback_only(host):
    """tm-control listens on 127.0.0.1 only, and the listener is tm-control.service's own process."""
    listening, pids = tm_control_listeners(host)
    assert listening == [f"127.0.0.1:{TM_CONTROL_PORT}"], f"listening on port {TM_CONTROL_PORT}: {listening}"
    with host.sudo():
        cgroups = {pid: host.check_output(f"cat /proc/{pid}/cgroup") for pid in pids}
    others = {pid: cgroup for pid, cgroup in cgroups.items() if "/tm-control.service" not in cgroup}
    assert pids and not others, f"port {TM_CONTROL_PORT} isn't held by tm-control.service: pids {pids}, {others}"


# The cookie is on the Pi's command line while curl runs, but never under sudo, whose log would keep it.
FRIGATE_CONFIG_COUNTS = """\
cfg=$(curl -sf --max-time 20 -H {host_header} -H {cookie_header} http://localhost/frigate/api/config) || exit 3
printf %s "$cfg" | grep -c '"cameras"'
sudo test -s {secret} || exit 4
printf %s "$cfg" | sudo grep -c -F -f {secret}"""


def frigate_config_counts(host, address, cookie):
    """FRIGATE_CONFIG_COUNTS's exit code and counts. The command holds the cookie, so its CommandResult stays in here,
    where neither an assertion nor pytest -l in the test can print it."""
    result = host.run(FRIGATE_CONFIG_COUNTS.format(host_header=shlex.quote(f"Host: {address}"),
                                                   cookie_header=shlex.quote(f"Cookie: {cookie}"),
                                                   secret=f"{SECRETS_DIR}/frigate_proxy_secret"))
    return result.rc, result.stdout.split()


def test_frigate_config_hides_the_proxy_secret(host, address, expect, admin_session):
    """Frigate's config, which an admin reads through the proxy, doesn't show the secret that proves a request came
    through the proxy (FRIGATE_PROXY_AUTH_SECRET in frigate.env). Compared on the Pi, so the value never leaves it."""
    if not expect["pii_free"]:
        pytest.skip("compares a device secret with Frigate's config; set tm_expect.pii_free: true (bench units only)")
    rc, counts = frigate_config_counts(host, address, admin_session)
    assert rc != 3, "couldn't read /frigate/api/config through the proxy with the admin session"
    assert rc != 4, "the frigate_proxy_secret file is missing or empty"
    assert len(counts) == 2 and counts[0] != "0", f"/frigate/api/config isn't Frigate's config: {counts}"
    assert counts[1] == "0", "Frigate's /api/config shows the proxy secret"


# The secrets the control app added (M2 and M3), and the entered secrets. Prints each one's name and how many of the SSH
# user's install logs hold its value, so the values never leave the Pi. tmsetup.sh writes ~/tmsetup-*.log for the user
# who ran it, so on-Pi deploys leave it here and remote ones (-H) on the dev machine. `test -s` first: an empty pattern
# file would match nothing. An empty file is "missing" for a generated secret and "unset" for an entered one, which
# has no value to look for.
CONTROL_APP_SECRETS = ["tm_control_session_key", "frigate_proxy_secret", "node_red_token_key",
                       "node_red_internal_token"]
INSTALL_LOG_COUNTS = """\
ls ~/tmsetup-*.log >/dev/null 2>&1 || exit 3
count() {{
  file={secrets_dir}/$1
  if sudo test -s "$file"; then
    echo "$1 $(sudo grep -l -F -f "$file" ~/tmsetup-*.log | wc -l)"
  else
    echo "$1 $2"
  fi
}}
for name in {names}; do count "$name" missing; done
for name in {entered}; do count "$name" unset; done"""


def test_no_secret_in_the_install_log(host, expect):
    """tmsetup.sh copies all of its output into its log; none of the control app's secrets, nor an entered secret
    that is set, may be in it. The setup code may be: the installer prints it on purpose."""
    if not expect["pii_free"]:
        pytest.skip("compares device secrets with the install logs; set tm_expect.pii_free: true (bench units only)")
    result = host.run(INSTALL_LOG_COUNTS.format(names=" ".join(CONTROL_APP_SECRETS), entered=" ".join(ENTERED_SECRETS),
                                                secrets_dir=SECRETS_DIR))
    rc, output = result.rc, result.stdout
    if rc == 3:
        pytest.skip("no ~/tmsetup-*.log for the SSH user on the Pi; a remote deploy (-H) keeps the log on the "
                    "dev machine, so deploy with --on-pi to check it")
    counts = dict(line.split(" ", 1) for line in output.splitlines() if " " in line)
    assert sorted(counts) == sorted(CONTROL_APP_SECRETS + ENTERED_SECRETS), f"couldn't check every secret: {counts}"
    leaked = {name: count for name, count in counts.items()
              if count != "0" and not (name in ENTERED_SECRETS and count == "unset")}
    assert not leaked, f"install logs holding a secret (number of logs, or missing): {leaked}"


# --- The status page, the control app's actions, and Node-RED's internal endpoint (tm-control M3) ---------------------

# The inventory's hailo8 is set up as hailo8l, as in test_ai_coprocessor.py
DETECTOR_KIND = {"hailo8": "hailo8l"}
# The status page's runtime assumptions, which only a device shows: Frigate and Node-RED answer tm-control, and the
# sandboxed tm-control sees the pod's published 1883 with ss
APPS_OK = ["apps.frigate.reachable", "apps.nodered.reachable", "apps.nodered.schema", "apps.broker.login"]
CONFIG_CHECKS = [
    "config.cameras", "config.detection", "config.zones", "config.zone_names", "config.radars", "config.deployment",
    "config.mounting", "config.thingsboard", "config.sharing",
]
# Setup steps a unit may not have finished: each reads "to do" until it is, which isn't a fault
STEP_TODO = ["config.detection", "config.mounting", "config.deployment", "config.zones", "time.plausible"]


def test_status_report_agrees_with_the_inventory(address, expect, admin_session):
    """The status report matches the inventory: the expected accelerator, each radar, and the apps are ok, every
    service runs, and no name contract is broken. On a bench unit this also checks what the status page assumes about
    the device: tm-control reads USB ids from sysfs (lsusb can't start in its sandbox), sees port 1883 with ss, and
    go2rtc shows its producing stream with more than its url."""
    checks = status_checks(address, admin_session)
    kind = DETECTOR_KIND.get(expect["ai_coprocessor"], expect["ai_coprocessor"])
    expected = {"hardware.detector.none": {"warn"}} if kind == "none" else {f"hardware.detector.{kind}": {"ok"}}
    expected |= {f"hardware.radar.{radar['port'].rsplit('/', 1)[1]}": {"ok"} for radar in expect["radars"]}
    expected |= {check_id: {"ok"} for check_id in checks if check_id.startswith("services.")}
    expected |= {check_id: {"ok"} for check_id in APPS_OK}
    if expect["cameras"]:
        expected["apps.go2rtc.streams"] = {"ok"}
    expected |= {check_id: {"ok", "warn"} for check_id in CONFIG_CHECKS}
    expected["time.plausible"] = {"ok", "warn"}  # a bench unit may have no time source
    expected |= {check_id: expected[check_id] | {"todo"} for check_id in STEP_TODO}
    expected["apps.first_count"] = {"ok", "todo"}  # nothing is counted until detection is on, and never a fault
    assert any(check_id.startswith("services.") for check_id in checks), "the status report has no services checks"
    problems = []
    for check_id, wanted in sorted(expected.items()):
        status, detail = checks.get(check_id, ("missing", None))
        if status not in wanted:
            problems.append(f"{check_id}: {status}" + (f" ({detail})" if detail else ""))
    problems += [f"{check_id}: {status} ({detail}), which the inventory doesn't expect"
                 for check_id, (status, detail) in sorted(checks.items())
                 if check_id.startswith(("hardware.detector.", "hardware.radar.")) and check_id not in expected]
    assert not problems, "status checks that don't match the inventory: " + "; ".join(problems)


# The issue codes the config.cameras check reads from the rows (tm_control/modules/cameras/state.py); the zones and
# radar codes belong to other checks, and so does detect_off (the Detection check)
CAMERAS_CHECK_CODES = {"not_paired", "duplicate", "gone", "camera_off", "capture_off"}


def test_cameras_page_agrees_with_the_status_check(address, admin_session):
    """The Cameras page and the config.cameras check come from the same comparison, so they agree in every state,
    including the installer's, with Frigate's detection off: Frigate answers, and the check's status is the worst
    level among the rows' issues that are the check's (error, else warn, else ok). A failure names keys and Frigate's
    camera names, as the page does behind the login."""
    answer = request_from_this_machine(address, f"{API}/cameras", cookie=admin_session)
    state = answer.json() if answer.status == 200 else None
    assert isinstance(state, dict), f"GET {API}/cameras with the admin session answered HTTP {answer.status}"
    assert state.get("frigate") == "ok", f"the Cameras page says Frigate is {state.get('frigate')}"
    status, detail = status_checks(address, admin_session).get("config.cameras", ("missing", None))
    marked = [(row["name"] or f"Frigate's {row['frigate_camera']}", issue["level"], issue["code"])
              for row in state["rows"] for issue in row.get("issues", []) if issue["code"] in CAMERAS_CHECK_CODES]
    levels = {level for _, level, _ in marked}
    expected = "error" if "error" in levels else "warn" if "warn" in levels else "ok"
    assert status == expected, (
        f"config.cameras is {status} ({detail}), but the Cameras page's rows say {expected}: "
        + ("; ".join(f"{name}: {level} {code}" for name, level, code in marked) or "no issue")
    )
    # The Detection check says detection is off once, here: ok when no row has detect_off, else to do or a warning
    # (to do too when no camera is recorded at all: an entry with Database capture on, its Frigate camera on)
    off = [row["name"] or f"Frigate's {row['frigate_camera']}" for row in state["rows"]
           if any(issue["code"] == "detect_off" for issue in row.get("issues", []))]
    detection, detection_detail = status_checks(address, admin_session).get("config.detection", ("missing", None))
    recorded = [row for row in state["rows"] if row.get("name") and row.get("enabled") is True
                and row.get("in_frigate") == "on" and row.get("duplicate_of") is None]
    wanted = {"todo", "warn"} if off else {"ok"} if recorded else {"todo"}
    assert detection in wanted, (
        f"config.detection is {detection} ({detection_detail}), but the Cameras page's rows with detect_off are "
        f"{off or 'none'}, which want {sorted(wanted)}"
    )


JPEG_START = b"\xff\xd8\xff"
PEOPLE_RESULTS = ("seen", "none", "unchecked")  # the take's `people`


def test_a_reference_picture_is_a_zip_of_four_files(address, admin_session, expect):
    """For the first entry whose camera is on in Frigate: a take holds two JPEGs that answer as no-store pictures, the
    package without the location is a zip of the four files under the answer's stem, and its data file has no location,
    the entry's key as the camera, and not Frigate's name for it. After DELETE the pictures are gone.

    pii_free units only, because this process receives the pictures' bytes. It reads their status, type, headers, and
    length, and never writes, prints, or opens them; a failure names statuses, lengths, and keys only."""
    require_pii_free(expect)
    answer = request_from_this_machine(address, f"{API}/cameras", cookie=admin_session)
    state = answer.json() if answer.status == 200 else None
    assert isinstance(state, dict), f"GET {API}/cameras with the admin session answered HTTP {answer.status}"
    rows = [row for row in state.get("rows", []) if row.get("name") and row.get("in_frigate") == "on"
            and row.get("duplicate_of") is None]
    if not rows:
        pytest.skip("no entry whose camera is on in Frigate")
    key, frigate_name = rows[0]["name"], rows[0]["frigate_camera"]
    base = f"{API}/cameras/{urllib.parse.quote(key, safe='')}/reference"
    taken = request_from_this_machine(address, base, "POST", admin_session, {})
    found = taken.json() if taken.status == 200 else None
    assert isinstance(found, dict), f"POST {base} answered HTTP {taken.status}"
    held = f"{base}/{found['ticket']}"
    try:
        assert found.get("people") in PEOPLE_RESULTS, f"the take's people is not one of {PEOPLE_RESULTS}"
        for picture in ("clean.jpg", "zones.jpg"):
            shown = request_from_this_machine(address, f"{held}/{picture}", cookie=admin_session)
            facts = (shown.status, shown.headers.get("Content-Type"), shown.headers.get("Cache-Control"),
                     shown.body[:3] == JPEG_START)
            assert facts == (200, "image/jpeg", "no-store", True), (
                f"{key}'s {picture}: (status, type, cache, starts as a JPEG) {facts}, {len(shown.body)} bytes")
        package = request_from_this_machine(address, f"{held}/package?location=false", cookie=admin_session)
        assert (package.status, package.headers.get("Content-Type")) == (200, "application/zip"), (
            f"{key}'s package: HTTP {package.status}, {package.headers.get('Content-Type')}")
        stem = found["stem"]
        with zipfile.ZipFile(io.BytesIO(package.body)) as archive:
            names = sorted(archive.namelist())
            text = archive.read(f"{stem}.json").decode("utf-8") if f"{stem}.json" in names else ""
        wanted = sorted(f"{stem}{end}" for end in ("_clean.jpg", "_zones.jpg", ".json", "_zones.svg"))
        assert names == wanted, f"{key}'s zip holds {names}, not {wanted}"
        data = json.loads(text)
        assert (data.get("location"), data.get("camera")) == (None, key), (
            f"{key}'s data file: location is {'set' if data.get('location') else data.get('location')}, "
            f"camera is {data.get('camera')}")
        names_frigates_camera = frigate_name != key and frigate_name in text
        del text
        assert not names_frigates_camera, f"{key}'s data file holds Frigate's name for the camera"
        # Version 2's `objects`: its four keys; only the counts and the booleans are kept, never a label
        objects = data.get("objects")
        found_keys = sorted(objects) if isinstance(objects, dict) else None
        assert (data.get("format_version"), found_keys) == (2, ["after", "before", "checked", "person"]), (
            f"the data file: format_version {data.get('format_version')}, objects' keys {found_keys}")
        if rows[0].get("detect") is False:
            # (people, before is null, after is null, checked, person): booleans and a word, never a list
            facts = (found["people"], objects["before"] is None, objects["after"] is None, objects["checked"],
                     objects["person"])
            assert facts == ("unchecked", True, True, False, None), (
                f"detection is off for the camera: (people, before is null, after is null, checked, person) {facts}")
    finally:
        dropped = request_from_this_machine(address, held, "DELETE", admin_session)
    assert dropped.status == 204, f"DELETE {base}/<ticket> answered HTTP {dropped.status}"
    gone = request_from_this_machine(address, f"{held}/clean.jpg", cookie=admin_session)
    assert gone.status == 404, f"{key}'s clean.jpg after DELETE answered HTTP {gone.status}"


# The control app's state directory (systemd's StateDirectory=tm-control): a kept picture is pictures/<id>/ under it
TM_CONTROL_STATE = "/var/lib/tm-control"
PICTURE_MODES = {"dir": "700", "file": "600"}  # item 2: the directories 0700, the two files 0600
NO_SESSION = (302, 401)  # an app path redirects to the login page; the API answers 401


def picture_ids(address, cookie):
    """The ids of the pictures the device holds now (a failure never shows them), or None if the list can't be read."""
    answer = request_from_this_machine(address, f"{API}/pictures", cookie=cookie)
    found = answer.json() if answer.status == 200 else None
    pictures = found.get("pictures") if isinstance(found, dict) else None
    if not isinstance(pictures, list):
        return None
    return {one.get("id") for one in pictures}


def test_a_kept_picture_is_listed_downloaded_and_deleted(host, address, admin_session, expect, codeowner):
    """For the first entry whose camera is on in Frigate, at the place in use: Keep on this device stores a take (201),
    and the list then holds it with `bytes` equal to the two held frames' Content-Lengths; its directory is 0700 and
    its two files 0600, all the service user's (read with `stat`, never opened); the package of that one picture is a
    zip of four files whose JPEG entries are the stored sizes; and after DELETE the frame is a 404 and the directory is
    gone. Whatever the test stored is deleted at the end, even when it fails.

    pii_free units only, because this process receives the pictures' bytes. It reads statuses, sizes, modes, owners,
    and counts, and never writes, prints, opens, or copies a picture off the device; a failure names those only. It
    skips when there is no place in use, no camera to take, or less than the free space a keep needs."""
    require_pii_free(expect)
    answer = request_from_this_machine(address, f"{API}/cameras", cookie=admin_session)
    state = answer.json() if answer.status == 200 else None
    assert isinstance(state, dict), f"GET {API}/cameras with the admin session answered HTTP {answer.status}"
    rows = [row for row in state.get("rows", []) if row.get("name") and row.get("in_frigate") == "on"
            and row.get("duplicate_of") is None]
    if not rows:
        pytest.skip("no entry whose camera is on in Frigate")
    before = picture_ids(address, admin_session)
    assert before is not None, f"GET {API}/pictures with the admin session didn't list the pictures"
    key = rows[0]["name"]
    base = f"{API}/cameras/{urllib.parse.quote(key, safe='')}/reference"
    taken = request_from_this_machine(address, base, "POST", admin_session, {})
    found = taken.json() if taken.status == 200 else None
    assert isinstance(found, dict), f"POST {base} answered HTTP {taken.status}"
    held = f"{base}/{found['ticket']}"
    picture_id = None
    try:
        if found.get("survey_id") is None:
            pytest.skip("the take has no place, so it can't be kept: no place is in use")
        held_sizes = []
        for frame in ("clean.jpg", "zones.jpg"):
            shown = request_from_this_machine(address, f"{held}/{frame}", cookie=admin_session)
            length = shown.headers.get("Content-Length")
            assert shown.status == 200 and length is not None and int(length) == len(shown.body), (
                f"the held {frame}: HTTP {shown.status}, Content-Length {length}, {len(shown.body)} bytes")
            held_sizes.append(int(length))
        kept = request_from_this_machine(address, f"{held}/keep", "POST", admin_session, {})
        refused = kept.json() if kept.status != 201 else None
        code = refused.get("error", {}).get("code") if isinstance(refused, dict) else None
        if kept.status == 409 and code in ("no_place", "no_space"):
            pytest.skip(f"the device refused the keep ({code}): no place in use, or less than 500 MB free")
        picture = kept.json() if kept.status == 201 else None
        assert isinstance(picture, dict) and picture.get("id"), f"POST .../keep answered HTTP {kept.status} ({code})"
        picture_id, place = picture["id"], picture["survey_id"]
        sizes = sum(held_sizes)
        assert picture.get("bytes") == sizes, (
            f"the kept picture's bytes are {picture.get('bytes')}, the frames' {sizes}")

        listing = request_from_this_machine(address, f"{API}/pictures?survey_id={urllib.parse.quote(place, safe='')}",
                                            cookie=admin_session)
        listed = listing.json() if listing.status == 200 else None
        mine = [one for one in (listed or {}).get("pictures", []) if one.get("id") == picture_id]
        assert len(mine) == 1, (
            f"GET {API}/pictures for the place: HTTP {listing.status}, {len(mine)} rows for the picture")
        assert (mine[0]["bytes"], mine[0]["camera"], mine[0]["reason"]) == (sizes, key, "manual"), (
            f"the listed picture's (bytes, camera is the entry's key, reason): ({mine[0]['bytes']}, "
            f"{mine[0]['camera'] == key}, {mine[0]['reason']}); the frames hold {sizes}")
        assert listed["stored"] >= 1 and listed["stored_bytes"] >= sizes, (
            f"the list's stored {listed['stored']}, stored_bytes {listed['stored_bytes']}; the picture's {sizes}")

        # The directory and its files: mode and owner from stat, never opened
        directory = f"{TM_CONTROL_STATE}/pictures/{picture_id}"
        paths = [f"{TM_CONTROL_STATE}/pictures", directory, f"{directory}/clean.jpg", f"{directory}/zones.jpg"]
        statted = host.run("sudo stat -c '%a %U %s' " + " ".join(paths))
        rows_found = [line.split() for line in statted.stdout.strip().splitlines()]
        assert statted.rc == 0 and len(rows_found) == 4, f"stat of the picture's directory: exit {statted.rc}"
        modes = [row[0] for row in rows_found]
        owners = {row[1] for row in rows_found}
        stored_sizes = [int(row[2]) for row in rows_found[2:]]
        assert modes == ["700", "700", "600", "600"] and owners == {codeowner} and stored_sizes == held_sizes, (
            f"modes of (pictures, the picture's directory, clean.jpg, zones.jpg) {modes}, "
            f"owned only by the service user: {owners == {codeowner}}, the files' sizes {stored_sizes} "
            f"against the frames' {held_sizes}")

        package = request_from_this_machine(address, f"{API}/pictures/{picture_id}/package", "POST", admin_session,
                                            {"location": False, "looked": True})
        assert (package.status, package.headers.get("Content-Type")) == (200, "application/zip"), (
            f"POST .../package: HTTP {package.status}, {package.headers.get('Content-Type')}")
        with zipfile.ZipFile(io.BytesIO(package.body)) as archive:
            count = len(archive.namelist())
            jpegs = sorted(entry.file_size for entry in archive.infolist() if entry.filename.endswith(".jpg"))
        assert count == 4 and jpegs == sorted(held_sizes), (
            f"the picture's zip holds {count} entries, with JPEG sizes {jpegs}; "
            f"the stored sizes are {sorted(held_sizes)}")
        unlooked = request_from_this_machine(address, f"{API}/pictures/{picture_id}/package", "POST", admin_session,
                                             {"location": False, "looked": False})
        assert unlooked.status == 422, f"POST .../package with looked false answered HTTP {unlooked.status}"
    finally:
        if picture_id:  # the one this test kept, whatever the list says
            request_from_this_machine(address, f"{API}/pictures/{picture_id}", "DELETE", admin_session)
        # and any the keep stored but didn't answer for
        for stray in (picture_ids(address, admin_session) or set()) - before:
            request_from_this_machine(address, f"{API}/pictures/{stray}", "DELETE", admin_session)
        request_from_this_machine(address, held, "DELETE", admin_session)
    gone = request_from_this_machine(address, f"{API}/pictures/{picture_id}/clean.jpg", cookie=admin_session)
    still = host.run(f"sudo test -e {TM_CONTROL_STATE}/pictures/{picture_id}").rc == 0
    assert (gone.status, still) == (404, False), (
        f"after DELETE the frame answered HTTP {gone.status} and its directory is "
        f"{'still there' if still else 'gone'}")
    again = request_from_this_machine(address, f"{API}/pictures/{picture_id}", "DELETE", admin_session)
    assert again.status == 204, f"a second DELETE answered HTTP {again.status}, not 204"


def handover_folders(host):
    """How many entries wait under the control app's hand-over folder (a download's pictures), by name only."""
    found = host.run(f"sudo find {TM_CONTROL_STATE}/handover -mindepth 1 -maxdepth 1")
    assert found.rc == 0, f"listing the hand-over folder: exit {found.rc}"
    return len(found.stdout.split())


def test_a_copy_with_pictures_holds_them(host, address, admin_session, expect):
    """For the first entry whose camera is on in Frigate, at the place in use: with a take kept, POST /sharing/download
    for a copy with no location, naming that picture and `looked`, makes one hand-over folder, and the stored
    clean.jpg and zones.jpg each have two names (link count 2: the folder's views are hard links, not copies). The
    archive's name ends `_tmdb-no-locations-with-pictures.tar.gz`, and it lists the `reference-pictures` folder, four
    files with one stem (the two views, the data file, and the drawing), then `tmdb-no-locations.sqlite`; the two JPEG
    members' sizes add up to the picture's `bytes`. After the picture's DELETE no folder waits and the stored directory
    is gone. Whatever the test kept is deleted at the end, even when it fails.

    pii_free units only, because this process receives the archive. It reads statuses, headers, member names' endings,
    sizes, link counts, and counts, and never writes, prints, opens, or copies a picture off the device: the archive is
    read as a stream, only its members' names, kinds, and sizes are kept, and every member's data is skipped; nothing is
    written to disk. A failure names only statuses, the fixed endings, sizes, and counts, never a name or a header.
    Skips above 500 MB, as the copy test does, with no place in use, with no camera to take, or with less than the free
    space a keep needs."""
    require_pii_free(expect)
    download = (sharing_answer(address, admin_session)[1] or {}).get("download") or {}
    database = download.get("database_bytes")
    if not isinstance(database, int) or database > 500 * 1024 * 1024:
        pytest.skip("the database is over 500 MB or its size is unknown; the download isn't started by a test")
    answer = request_from_this_machine(address, f"{API}/cameras", cookie=admin_session)
    state = answer.json() if answer.status == 200 else None
    assert isinstance(state, dict), f"GET {API}/cameras with the admin session answered HTTP {answer.status}"
    rows = [row for row in state.get("rows", []) if row.get("name") and row.get("in_frigate") == "on"
            and row.get("duplicate_of") is None]
    if not rows:
        pytest.skip("no entry whose camera is on in Frigate")
    before = picture_ids(address, admin_session)
    assert before is not None, f"GET {API}/pictures with the admin session didn't list the pictures"
    waiting = handover_folders(host)
    base = f"{API}/cameras/{urllib.parse.quote(rows[0]['name'], safe='')}/reference"
    taken = request_from_this_machine(address, base, "POST", admin_session, {})
    found = taken.json() if taken.status == 200 else None
    assert isinstance(found, dict), f"POST {base} answered HTTP {taken.status}"
    held = f"{base}/{found['ticket']}"
    picture_id = None
    try:
        if found.get("survey_id") is None:
            pytest.skip("the take has no place, so it can't be kept: no place is in use")
        kept = request_from_this_machine(address, f"{held}/keep", "POST", admin_session, {})
        refused = kept.json() if kept.status != 201 else None
        code = refused.get("error", {}).get("code") if isinstance(refused, dict) else None
        if kept.status == 409 and code in ("no_place", "no_space"):
            pytest.skip(f"the device refused the keep ({code}): no place in use, or less than 500 MB free")
        picture = kept.json() if kept.status == 201 else None
        assert isinstance(picture, dict) and picture.get("id"), f"POST .../keep answered HTTP {kept.status} ({code})"
        picture_id, place = picture["id"], picture["survey_id"]
        listing = request_from_this_machine(address, f"{API}/pictures?survey_id={urllib.parse.quote(place, safe='')}",
                                            cookie=admin_session)
        listed = listing.json() if listing.status == 200 else None
        mine = [one for one in (listed or {}).get("pictures", []) if one.get("id") == picture_id]
        assert len(mine) == 1, f"GET {API}/pictures for the place: HTTP {listing.status}, {len(mine)} rows"
        stored = mine[0]["bytes"]

        status, url, code = sharing_download_answer(address, admin_session, "none", pictures=[picture_id])
        assert status == 200 and url is not None, (
            f"POST {API}/sharing/download with a picture answered HTTP {status} ({code})")

        # While the link waits: one more folder, and the stored views are the folder's views (two names each)
        folders = handover_folders(host)
        assert folders == waiting + 1, f"the hand-over folder holds {folders} entries, not {waiting + 1}"
        stored_files = [f"{TM_CONTROL_STATE}/pictures/{picture_id}/{frame}" for frame in ("clean.jpg", "zones.jpg")]
        linked = host.run("sudo stat -c %h " + " ".join(stored_files))
        assert linked.rc == 0 and linked.stdout.split() == ["2", "2"], (
            f"link counts of the stored (clean.jpg, zones.jpg): {linked.stdout.split()}, exit {linked.rc}")

        fetched, disposition, members = list_archive(address, admin_session, url)
        assert fetched == 200, f"fetching the database copy with pictures answered HTTP {fetched}"
        ending = f"_{COPY_KINDS['none']}-with-pictures.tar.gz\""
        named = disposition.endswith(ending)
        del disposition  # it names the device's host
        assert named, "the archive's name doesn't end _tmdb-no-locations-with-pictures.tar.gz"

        # The members' names, kinds, and sizes only. Each check is a boolean or a count first, so a failing assert
        # never shows a name (it carries the place, the camera, and the time)
        names = [name for name, _, _ in members]
        shaped = len(members) == 6 and members[0][:2] == ("reference-pictures", True)
        assert shaped, (
            f"the archive lists {len(members)} members, and its first is "
            f"{'a' if members and members[0][1] else 'not a'} directory")
        last = names[-1] == f"{COPY_KINDS['none']}.sqlite"
        assert last, "the archive's last member isn't tmdb-no-locations.sqlite"
        folder_prefix = "reference-pictures/"
        in_folder = all(name.startswith(folder_prefix) for name in names[1:-1])
        assert in_folder, "the four files aren't all inside the reference-pictures folder"
        inside = [name.removeprefix(folder_prefix) for name in names[1:-1]]
        ends = ("_clean.jpg", "_zones.jpg", ".json", "_zones.svg")
        stems = {name[: -len(end)] for name in inside for end in ends if name.endswith(end)}
        wanted = sorted(f"{stem}{end}" for stem in stems for end in ends)
        one_stem = len(stems) == 1 and sorted(inside) == wanted
        counts = [sum(name.endswith(end) for name in inside) for end in ends]
        assert one_stem, (
            f"the four files share {len(stems)} stems; how many end {', '.join(ends)}: {counts}")
        jpegs = sum(size for name, _, size in members if name.endswith(".jpg"))
        assert jpegs == stored, f"the archive's JPEG sizes add up to {jpegs}, the picture's bytes are {stored}"
    finally:
        if picture_id:
            request_from_this_machine(address, f"{API}/pictures/{picture_id}", "DELETE", admin_session)
        for stray in (picture_ids(address, admin_session) or set()) - before:
            request_from_this_machine(address, f"{API}/pictures/{stray}", "DELETE", admin_session)
        request_from_this_machine(address, held, "DELETE", admin_session)
    # Deleting a picture removes every waiting folder, and the stored directory with it
    left = handover_folders(host)
    still = host.run(f"sudo test -e {TM_CONTROL_STATE}/pictures/{picture_id}").rc == 0
    assert (left, still) == (0, False), (
        f"after the picture's DELETE the hand-over folder holds {left} entries and the stored directory is "
        f"{'still there' if still else 'gone'}")


def test_pictures_need_an_admin_on_the_pi(address, viewer_session):
    """Kept pictures are for admins. Without a session the list and a frame are a redirect or a 401; a viewer gets
    require_admin's 403 on the list, a frame, a delete, and a package, whatever the id (a made-up one, so nothing a
    person kept is touched)."""
    nobody = "0" * 16
    for path in (f"{API}/pictures", f"{API}/pictures/{nobody}/clean.jpg"):
        status = request_from_this_machine(address, path).status
        assert status in NO_SESSION, f"GET {path.replace(nobody, '<id>')} with no session answered {status}"
    for method, path, body in (
        ("GET", f"{API}/pictures", None),
        ("GET", f"{API}/pictures/{nobody}/zones.jpg", None),
        ("DELETE", f"{API}/pictures/{nobody}", None),
        ("POST", f"{API}/pictures/{nobody}/package", {"location": False, "looked": True}),
    ):
        refusal = admin_refusal(request_from_this_machine(address, path, method, viewer_session, body))
        assert refusal == (403, ADMIN_ONLY), (
            f"{method} {path.replace(nobody, '<id>')} with a viewer session (status, message) {refusal}")


WAITING_KEYS = {"survey_id", "camera", "reason", "state", "due_in"}


def test_pictures_say_what_waits_and_the_limit(address, admin_session, expect):
    """The list of pictures answers `limit`, the most the device takes on its own, and `waiting`, a list of the takes it
    will try, each with the five keys the page's lines are made from. Nothing starts or changes a take: a unit as
    installed has none, so the list is usually empty, and the test reads the shape only.

    pii_free units only, because the list names a place and a camera. It reads types and key names, never a value of
    a take, and a failure names none."""
    require_pii_free(expect)
    answer = request_from_this_machine(address, f"{API}/pictures", cookie=admin_session)
    found = answer.json() if answer.status == 200 else None
    assert isinstance(found, dict), f"GET {API}/pictures with the admin session answered HTTP {answer.status}"
    limit, waiting = found.get("limit"), found.get("waiting")
    assert isinstance(limit, int) and not isinstance(limit, bool) and limit > 0, (
        f"the list's limit is {type(limit).__name__}, not a positive whole number")
    assert isinstance(waiting, list), f"the list's waiting is {type(waiting).__name__}, not a list"
    shapes = sorted({tuple(sorted(take)) if isinstance(take, dict) else None for take in waiting}, key=str)
    assert all(shape == tuple(sorted(WAITING_KEYS)) for shape in shapes), (
        f"the keys of the {len(waiting)} waiting takes, as distinct sets: {shapes}; expected {sorted(WAITING_KEYS)}")


def test_the_boot_id_is_readable_by_the_control_app(host, expect, codeowner):
    """A waiting take belongs to one power-on, which the control app reads from the kernel's boot id. As the service
    user the file reads as 36 characters (a UUID in text). Only the length is checked and printed: the id is not a
    secret, but nothing needs it.

    pii_free units only, like the rest of the pictures' tests."""
    require_pii_free(expect)
    found = host.run(f"sudo -n runuser -u {shlex.quote(codeowner)} -- cat /proc/sys/kernel/random/boot_id")
    assert found.rc == 0, f"reading the boot id as the service user: exit {found.rc}"
    assert len(found.stdout.strip()) == 36, (
        f"the boot id read as the service user is {len(found.stdout.strip())} characters, not 36")


NETWORK_CHECKS = ["network.hotspot", "network.wifi", "network.internet", "network.wifi_country"]


def test_the_status_report_has_the_network_checks(address, admin_session):
    """The Network group has exactly its four checks. None is unknown on a healthy unit: a check that can't read its
    source (NetworkManager, iw) says unknown, so this catches a sandbox or permission that stops it."""
    checks = status_checks(address, admin_session)
    network = {check_id: status for check_id, (status, _) in checks.items() if check_id.startswith("network.")}
    assert sorted(network) == sorted(NETWORK_CHECKS), f"the network checks are {sorted(network)}"
    unknown = {check_id: checks[check_id][1] for check_id, status in network.items() if status == "unknown"}
    assert not unknown, f"network checks that are unknown: {unknown}"


# require_admin's refusal (tm_control/modules/auth/deps.py), which the cross-site check's 403 doesn't say
ADMIN_ONLY = "Only an admin can do this."
VIEWER_ACTIONS = [
    ("POST", f"{API}/services/frigate.service/restart", 403),
    ("POST", f"{API}/status/rescan", 403),
    ("POST", f"{API}/system/reboot", 403),
    ("POST", f"{API}/system/power-off", 403),
    ("POST", f"{API}/time", 403),
    ("GET", f"{API}/system/diagnostics", 403),
    ("GET", f"{API}/cameras", 403),
    ("POST", f"{API}/cameras", 403),
    ("PUT", f"{API}/cameras/picam_h265", 403),
    ("POST", f"{API}/cameras/picam_h265/frigate-camera", 403),
    ("POST", f"{API}/cameras/picam_h265/neutral-name", 403),
    ("DELETE", f"{API}/cameras/picam_h265", 403),
    ("PUT", f"{API}/cameras/picam_h265/frigate-detection", 403),
    ("POST", f"{API}/cameras/picam_h265/reference", 403),
    ("GET", f"{API}/cameras/picam_h265/reference/made-up-ticket/clean.jpg", 403),
    ("GET", f"{API}/cameras/picam_h265/reference/made-up-ticket/package?location=false", 403),
    ("DELETE", f"{API}/cameras/picam_h265/reference/made-up-ticket", 403),
    # The place's id is made up: require_admin answers before the route looks for the place
    ("PUT", f"{API}/surveys/made-up-place/mounting", 403),
    ("GET", f"{API}/status", 200),
    ("GET", f"{API}/services", 200),
    ("GET", f"{API}/system/info", 200),
    ("GET", f"{API}/time", 200),
]
# Actions that would change the unit even with an empty body: sent only after the guard below
GUARDED_ACTIONS = {
    f"{API}/system/reboot", f"{API}/system/power-off", f"{API}/cameras/picam_h265/neutral-name",
    f"{API}/cameras/picam_h265/frigate-detection",
    # Let through, it would hold a picture of the street in the control app's memory
    f"{API}/cameras/picam_h265/reference",
}


def admin_refusal(answer):
    """(HTTP status, the error's message or None) of an answer, to compare with (403, ADMIN_ONLY)."""
    found = answer.json()
    error = found.get("error") if isinstance(found, dict) else None
    return answer.status, error.get("message") if isinstance(error, dict) else None


@pytest.mark.parametrize("method, path, expected", VIEWER_ACTIONS,
                         ids=[f"{method} {path.removeprefix(API)}" for method, path, _ in VIEWER_ACTIONS])
def test_viewer_gets_403_on_every_action(address, viewer_session, method, path, expected):
    """A viewer reads the status, the services, the device's facts, and the time, and every action is refused before
    anything runs. Each write sends an empty change, so POST /time would change nothing even if it were let through,
    and DELETE /cameras/picam_h265 is refused for a camera Frigate has.

    A viewer's reboot, power-off, neutral name, Frigate detection switch, or reference picture is sent only after a
    harmless action, a re-scan, was refused as admin-only: if require_admin ever let viewers through, the Pi would
    reboot, power off until someone power-cycles it, re-key its camera, switch Frigate's detection, or hold a picture of
    the street.
    """
    if path in GUARDED_ACTIONS:
        guard = admin_refusal(request_from_this_machine(address, f"{API}/status/rescan", "POST", viewer_session, {}))
        if guard != (403, ADMIN_ONLY):
            pytest.fail(f"a viewer's POST {API}/status/rescan answered {guard}, not require_admin's 403, so {path} "
                        "wasn't sent: it would change the unit", pytrace=False)
    answer = request_from_this_machine(address, path, method, viewer_session, {} if method in ("POST", "PUT") else None)
    if expected == 200:
        assert answer.status == 200, f"{method} {path} with a viewer session answered {answer.status}"
        return
    refusal = admin_refusal(answer)
    assert refusal == (403, ADMIN_ONLY), f"{method} {path} with a viewer session (status, message)"


def test_the_network_page_reports_the_radios_own_address(host, address, admin_session):
    """GET /network gives the Wi-Fi radio's hardware address as the device has it (upper case, colons), and its body
    holds no password: only GET /network/hotspot/password does. Skips on a unit with no built-in Wi-Fi radio."""
    device = role_vars()["tmsetup_wifi_device"]
    radio = host.run(f"cat /sys/class/net/{device}/address")
    if radio.rc != 0:
        pytest.skip(f"the unit has no {device}")
    answer = request_from_this_machine(address, f"{API}/network", cookie=admin_session)
    state = answer.json() if answer.status == 200 else None
    assert isinstance(state, dict), f"GET {API}/network answered HTTP {answer.status}"
    wifi = state.get("wifi") or {}
    assert wifi.get("mac") == radio.stdout.strip().upper(), f"GET {API}/network: wifi.mac isn't {device}'s address"
    assert not any("password" in key.lower() for key in json_keys(state)), (
        f"GET {API}/network has a key that names a password: {sorted(set(json_keys(state)))}")


def nmcli_values(host, keys, uuid):
    """The values of these nmcli settings for one profile, as `sudo nmcli -g` prints them (one per line, with ':' and
    '\\' escaped), or None when nmcli can't show it."""
    result = host.run(f"sudo nmcli -g {','.join(keys)} connection show uuid {shlex.quote(uuid)}")
    if result.rc != 0:
        return None
    lines = result.stdout.split("\n")
    return [re.sub(r"\\(.)", r"\1", lines[i]) if i < len(lines) else "" for i in range(len(keys))]


def wifi_client_profiles(host):
    """{uuid: the network's name} of the Wi-Fi client (infrastructure) profiles `sudo nmcli` lists, or None when it
    can't list them. The hotspot (access point mode) is left out, as the page leaves it out."""
    listing = host.run("sudo nmcli -t -f UUID,TYPE connection show")
    if listing.rc != 0:
        return None
    found = {}
    for line in listing.stdout.splitlines():
        uuid, _, kind = line.partition(":")
        if kind != "802-11-wireless":
            continue
        values = nmcli_values(host, ["802-11-wireless.mode", "802-11-wireless.ssid", "connection.id"], uuid)
        if values is None:
            return None
        mode, ssid, profile_name = values
        if mode == "infrastructure":
            found[uuid] = ssid or profile_name
    return found


def test_the_wifi_networks_answer_matches_networkmanager(host, address, admin_session):
    """GET /network/wifi lists the saved networks NetworkManager has as Wi-Fi client profiles, by uuid with the
    network's name, and its body has no password or key. Skips on a unit with no built-in Wi-Fi radio."""
    device = role_vars()["tmsetup_wifi_device"]
    if host.run(f"cat /sys/class/net/{device}/address").rc != 0:
        pytest.skip(f"the unit has no {device}")
    expected = wifi_client_profiles(host)
    assert expected is not None, "sudo nmcli couldn't list the Wi-Fi client profiles"
    answer = request_from_this_machine(address, f"{API}/network/wifi", cookie=admin_session)
    state = answer.json() if answer.status == 200 else None
    assert isinstance(state, dict), f"GET {API}/network/wifi answered HTTP {answer.status}"
    saved = state.get("saved")
    assert isinstance(saved, list), f"GET {API}/network/wifi has no saved list (readable: {state.get('readable')})"
    assert {entry.get("uuid"): entry.get("name") for entry in saved} == expected, (
        f"GET {API}/network/wifi's saved networks (uuid: name) differ from nmcli's Wi-Fi client profiles")
    secret_keys = sorted({key for key in json_keys(state) if "password" in key.lower() or "psk" in key.lower()})
    assert not secret_keys, f"GET {API}/network/wifi has keys that name a password: {secret_keys}"


# Each one would change the Wi-Fi if a viewer were let through; none can, because require_admin answers first. The scan
# is sent first and alone: only when it was refused as admin-only is anything else sent. The bodies are valid and use a
# placeholder name, so a refusal can't come from validation.
WIFI_ADMIN_ACTIONS = [
    ("/network/wifi/scan", {}),
    ("/network/wifi/join", {"name": "placeholder-network"}),
    ("/network/wifi/join/switch", {}),
    ("/network/wifi/join/cancel", {}),
    ("/network/wifi/forget", {"uuid": "00000000-0000-0000-0000-000000000000"}),
    ("/network/wifi/order", {"uuids": []}),
]


@pytest.mark.parametrize("path, body", WIFI_ADMIN_ACTIONS,
                         ids=[path.removeprefix("/network/") for path, _ in WIFI_ADMIN_ACTIONS])
def test_a_viewer_cannot_start_a_scan_or_a_join(address, viewer_session, path, body):
    """A viewer's scan, join, Switch now, Cancel, Forget, or reorder of the Wi-Fi networks gets require_admin's 403."""
    if path != WIFI_ADMIN_ACTIONS[0][0]:
        guard = admin_refusal(request_from_this_machine(address, f"{API}{WIFI_ADMIN_ACTIONS[0][0]}", "POST",
                                                        viewer_session, {}))
        if guard != (403, ADMIN_ONLY):
            pytest.fail(f"a viewer's POST {API}{WIFI_ADMIN_ACTIONS[0][0]} answered {guard}, not require_admin's 403, "
                        f"so POST {API}{path} wasn't sent: it could change the unit's Wi-Fi", pytrace=False)
    answer = request_from_this_machine(address, f"{API}{path}", "POST", viewer_session, body)
    assert admin_refusal(answer) == (403, ADMIN_ONLY), f"POST {API}{path} with a viewer session (status, message)"


def json_keys(value):
    """Every object key anywhere in parsed JSON."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield str(key)
            yield from json_keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from json_keys(inner)


def test_a_viewer_cannot_read_the_hotspot_password(address, viewer_session):
    """The hotspot's password is for admins: a viewer gets require_admin's 403, and the answer holds no password."""
    answer = request_from_this_machine(address, f"{API}/network/hotspot/password", cookie=viewer_session)
    assert admin_refusal(answer) == (403, ADMIN_ONLY), f"GET {API}/network/hotspot/password with a viewer session"
    assert "password" not in (answer.json() or {}), "a viewer's refusal has a password key"


@pytest.mark.parametrize("path", ["/nr/tm-internal/status", "/nr/tm-internal", "/nr/TM-Internal/status",
                                  "/nr/tm-internal/cameras/x/objects"])
def test_tm_internal_is_hidden_behind_the_proxy(address, admin_session, path):
    """Node-RED's internal status endpoint is for tm-control on the Pi only: nginx itself answers 404 for it, even to
    the admin, whose requests to /nr/ carry the editor token."""
    answer = request_from_this_machine(address, path, cookie=admin_session)
    from_nginx = (answer.headers.get("Content-Type", "").startswith("text/html") and answer.json() is None
                  and b"<center>nginx" in answer.body)
    assert (answer.status, from_nginx) == (404, True), f"{path} with the admin session: (status, nginx's own 404 page)"


def test_tm_internal_needs_the_token_on_the_pi(host, expect):
    """On the Pi, Node-RED's internal status answers 401 without the token or with a wrong one, and with the token,
    its status with the database's schema version."""
    if not expect["pii_free"]:
        pytest.skip("reads a device secret; set tm_expect.pii_free: true (bench units only)")
    token = tm_internal_token(host)
    refused = (tm_internal_answer(host)[0], tm_internal_answer(host, "tmdev-wrong-token")[0])
    assert refused == ("401", "401"), f"without a token and with a wrong one, {TM_INTERNAL_STATUS} answered {refused}"
    status, body = tm_internal_answer(host, token)
    # Only the version is kept: the body also holds the deployment's location
    version = body.get("schema_version") if isinstance(body, dict) else None
    del body
    assert status == "200", f"with the token, {TM_INTERNAL_STATUS} answered {status}"
    assert isinstance(version, int) and not isinstance(version, bool), (
        f"Node-RED's status gives schema_version as {type(version).__name__}, not an integer")


def test_tm_internal_status_has_the_database_size(host, expect):
    """With the token, Node-RED's internal status gives database_bytes, the size of tmdb.sqlite for the Sharing page's
    Download your data card: a whole number above 0, not a boolean. Only the number is kept."""
    if not expect["pii_free"]:
        pytest.skip("reads a device secret; set tm_expect.pii_free: true (bench units only)")
    token = tm_internal_token(host)
    status, body = tm_internal_answer(host, token)
    size = body.get("database_bytes") if isinstance(body, dict) else None
    del body
    assert status == "200", f"with the token, {TM_INTERNAL_STATUS} answered {status}"
    assert isinstance(size, int) and not isinstance(size, bool), (
        f"Node-RED's status gives database_bytes as {type(size).__name__}, not an integer")
    assert size > 0, "Node-RED's status gives database_bytes as 0 or less"


def test_tm_internal_status_has_the_upload_section(host, expect):
    """With the token, Node-RED's internal status has the upload section tm-control's Sharing server check reads: its
    four keys, the switch a boolean, the two times null or text, and the last failure null or one of the four reasons.
    Only the shape is kept; no value is printed."""
    if not expect["pii_free"]:
        pytest.skip("reads a device secret; set tm_expect.pii_free: true (bench units only)")
    token = tm_internal_token(host)
    status, body = tm_internal_answer(host, token)
    upload = body.get("upload") if isinstance(body, dict) else None
    del body
    assert status == "200", f"with the token, {TM_INTERNAL_STATUS} answered {status}"
    assert isinstance(upload, dict), f"Node-RED's status has no upload section (it is {type(upload).__name__})"
    assert sorted(upload) == ["enabled", "last_failure", "last_failure_at", "last_ok_at"], (
        f"the upload section's keys: {sorted(upload)}")
    problems = [] if isinstance(upload["enabled"], bool) else ["enabled isn't a boolean"]
    problems += [f"{key} is neither null nor text" for key in ("last_ok_at", "last_failure_at")
                 if upload[key] is not None and not isinstance(upload[key], str)]
    if upload["last_failure"] not in (None, "unreachable", "refused", "rejected", "server_error"):
        problems.append("last_failure is none of null, unreachable, refused, rejected, server_error")
    assert not problems, "Node-RED's upload section: " + "; ".join(problems)


OBJECTS_URL = "http://127.0.0.1:1880/tm-internal/cameras/{key}/objects"


def camera_keys(node_red_config):
    """The keys under sensors.cameras in config.yml, with each entry's Frigate camera (its frigate_camera, else the
    key)."""
    entries = ((node_red_config or {}).get("sensors") or {}).get("cameras") or {}
    return [(key, (entry or {}).get("frigate_camera") or key) for key, entry in entries.items()]


def test_tm_internal_objects_needs_the_token_on_the_pi(host, expect, node_red_config):
    """On the Pi, the people check's question (what Frigate is tracking on a camera) answers 401 without the token or
    with a wrong one, for the first sensors.cameras key. Nothing is published to Frigate: the token is checked first.
    A failure names the two statuses only."""
    require_pii_free(expect)
    keys = camera_keys(node_red_config)
    if not keys:
        pytest.skip("no entry under sensors.cameras")
    url = OBJECTS_URL.format(key=urllib.parse.quote(keys[0][0], safe=""))
    refused = (tm_internal_answer(host, url=url)[0], tm_internal_answer(host, "tmdev-wrong-token", url)[0])
    assert refused == ("401", "401"), f"without a token and with a wrong one, the objects route answered {refused}"


def test_tm_internal_objects_answers_for_each_camera(host, expect, node_red_config, frigate_config):
    """On a pii_free Pi with the token: an unknown key answers 404; each sensors.cameras key whose camera is in Frigate
    answers 200 with answered true; where Frigate's config has detection off (or the camera off) for it, objects is
    null, and where detection is on, objects is a list whose elements have the keys label and stationary and no
    others. Asking publishes frigate/onConnect on the broker and changes nothing in Frigate.

    Nothing from an answer is kept but statuses, booleans, and the list's length: a failure names the camera by its
    position and says which of those was wrong, never its key, Frigate's name for it, or an object."""
    require_pii_free(expect)
    keys = camera_keys(node_red_config)
    if not keys:
        pytest.skip("no entry under sensors.cameras")
    token = tm_internal_token(host)
    status, body = tm_internal_answer(host, token, OBJECTS_URL.format(key="tmdev-no-such-camera"))
    unknown = (status, body.get("error") if isinstance(body, dict) else None)
    assert unknown == ("404", "unknown_camera"), f"an unknown key answered (status, error) {unknown}"
    in_frigate = frigate_config.get("cameras") or {}
    problems = []
    checked = 0
    for position, (key, frigate_name) in enumerate(keys):
        camera = in_frigate.get(frigate_name)
        if not isinstance(camera, dict):
            continue
        checked += 1
        status, body = tm_internal_answer(host, token, OBJECTS_URL.format(key=urllib.parse.quote(key, safe="")))
        answered = body.get("answered") if isinstance(body, dict) else None
        objects = body.get("objects") if isinstance(body, dict) else None
        del body
        if status != "200" or answered is not True:
            problems.append(f"camera {position}: status {status}, answered {answered}")
            continue
        detecting = (camera.get("detect") or {}).get("enabled") is True and camera.get("enabled") is not False
        if not detecting:
            if objects is not None:
                problems.append(f"camera {position}: detection is off, but objects is a {type(objects).__name__}")
        elif not isinstance(objects, list):
            problems.append(f"camera {position}: detection is on, but objects is {type(objects).__name__}")
        else:
            shapes = sum(1 for one in objects if not isinstance(one, dict) or sorted(one) != ["label", "stationary"])
            if shapes:
                problems.append(f"camera {position}: {shapes} of {len(objects)} objects lack exactly label and stationary")
        del objects
    if not checked:
        pytest.skip("no sensors.cameras entry whose camera is in Frigate")
    assert len(problems) == 0, "the objects route: " + "; ".join(problems)


# info is set after the radar's setup, which runs when the flows start; the same wait as for the radar's first
# setup_radar row (test_dataflow.py's SETUP_FIRST_ROWS_SECONDS)
RADAR_INFO_SECONDS = 2 * 60
RADAR_INFO_KEYS = ["answered_at", "cosine_inbound_deg", "cosine_outbound_deg", "firmware_version", "magnitude_min",
                   "part_number", "sampling_rate", "speed_min", "speed_unit"]


def test_tm_internal_status_has_each_radars_answers(host, expect):
    """With the token, Node-RED's internal status gives each radar the host expects an `info` with the eight answers
    the radar's setup history keeps and `answered_at`, and the part number and firmware version are text. Only the
    shape is kept, not even a radar's name or answer is printed, and the status's `info` has no serial number."""
    if not expect["radars"]:
        pytest.skip("the host expects no radar")
    require_pii_free(expect, "a device secret")
    active = service_active_seconds(host, "node-red-tm.service")
    if active < RADAR_INFO_SECONDS:
        pytest.skip(f"node-red-tm.service has been active for {active:.0f} seconds; a radar's info comes after its "
                    f"setup, so check again after {RADAR_INFO_SECONDS} seconds")
    status, body = tm_internal_answer(host, tm_internal_token(host))
    radars = body.get("radars") if isinstance(body, dict) else None
    del body
    assert status == "200", f"with the token, {TM_INTERNAL_STATUS} answered {status}"
    assert isinstance(radars, dict), f"Node-RED's status has no radars section (it is {type(radars).__name__})"
    problems = []
    for radar in expect["radars"]:
        info = radars.get(radar["env_name"])
        info = info.get("info") if isinstance(info, dict) else None
        if not isinstance(info, dict):
            problems.append(f"{radar['env_name']} has no info, though Node-RED has been up {active:.0f} seconds")
        elif sorted(info) != RADAR_INFO_KEYS:
            problems.append(f"{radar['env_name']}'s info has the keys {sorted(info)}, not {RADAR_INFO_KEYS}")
        else:
            problems += [f"{radar['env_name']}'s info.{key} isn't text"
                         for key in ("part_number", "firmware_version") if not isinstance(info[key], str)]
    assert not problems, "Node-RED's radar answers: " + "; ".join(problems)


# The eight facts a deployment row records about where a radar points and what the street looks like (migration 0014).
# Node-RED's list of a place's deployments carries all of them, empty (null) where nothing was recorded.
DEPLOYMENT_AIM_KEYS = ["road_angle_deg", "lane_distance_m", "lane_width_m", "lanes_inbound", "lanes_outbound",
                       "turn_lane", "inbound_side", "intersection"]


def test_the_open_deployments_carry_the_aim_keys(host, expect, node_red_config):
    """With the token, Node-RED's list of the place in use's deployments (GET /tm-internal/deployments?survey_id=)
    gives every open row the eight aim keys, null or not. Only the key names are checked, so no value, coordinate, or
    place id is printed or kept."""
    require_pii_free(expect, "a device secret and config.yml")
    survey_id = str((node_red_config.get("deployment") or {}).get("survey_id") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{8}-si", survey_id):
        pytest.skip("config.yml names no place in use (deployment.survey_id)")
    status, body = tm_internal_answer(host, tm_internal_token(host),
                                      f"http://127.0.0.1:1880/tm-internal/deployments?survey_id={survey_id}")
    rows = body.get("deployments") if isinstance(body, dict) else None
    del body
    assert status == "200", f"with the token, GET /tm-internal/deployments?survey_id= answered {status}"
    assert isinstance(rows, list), f"the deployments answer has no list (it is {type(rows).__name__})"
    open_rows = [row for row in rows if isinstance(row, dict) and row.get("entryEndDateTime") is None]
    if not open_rows:
        pytest.skip("the place in use has no open deployment row")
    missing = sorted({key for row in open_rows for key in DEPLOYMENT_AIM_KEYS if key not in row})
    assert not missing, f"an open deployment row lacks the keys {missing}"


# The writes the Location page makes through tm-control. The ids are well formed but belong to nothing, and the body
# holds no coordinate (an empty body on the copy's route, which would refuse it), so a request that got past the token
# check would change nothing.
TM_INTERNAL_WRITES = [
    "http://127.0.0.1:1880/tm-internal/surveys/3f9a1c2e-si/location",
    "http://127.0.0.1:1880/tm-internal/deployments/1-00000000-d/heading",
    "http://127.0.0.1:1880/tm-internal/database/copy",
]


@pytest.mark.parametrize("url", TM_INTERNAL_WRITES, ids=[url.rsplit("/tm-internal/", 1)[1] for url in TM_INTERNAL_WRITES])
def test_tm_internal_writes_need_the_token_on_the_pi(host, url):
    """On the Pi, the internal endpoints that correct a place's location, a deployment's heading, and hold the request
    for a database copy (its location and the places' points) answer 401 to a POST without the token or with a wrong
    one, before they read the body. No token is read, so this runs on every unit."""
    refused = (tm_internal_answer(host, url=url, body={})[0], tm_internal_answer(host, "tmdev-wrong-token", url, {})[0])
    assert refused == ("401", "401"), f"without a token and with a wrong one, POST {url} answered {refused}"


# The diagnostics through the proxy with the admin session, then: how many lines are the status section's header, and
# for each device secret, each entered secret that is set, and the broker password when node-red-tm.env sets one, how
# many lines of the text hold its value. The values stay on the Pi: each is piped to grep as its pattern, never put on
# a command line. The cookie is on curl's command line, never under sudo, whose log would keep it. `test -s` first: an
# empty pattern matches every line. An empty file is "missing" for a generated secret and "unset" for an entered one.
DIAGNOSTICS_COUNTS = """\
diag=$(mktemp) || exit 3
trap 'rm -f "$diag"' EXIT
curl -sf --max-time 90 -H {host_header} -H {cookie_header} -o "$diag" http://localhost{path} || exit 3
grep -c -x -F '== Status ==' "$diag"
count() {{
  file={secrets_dir}/$1
  if sudo test -s "$file"; then
    echo "$1 $(sudo cat "$file" | grep -c -F -f - "$diag")"
  else
    echo "$1 $2"
  fi
}}
for name in {names}; do count "$name" missing; done
for name in {entered}; do count "$name" unset; done
password=$(sudo sed -n 's/^TM_MQTT_BROKER_PASSWORD=//p' {env_file} | head -n 1)
if [ -n "$password" ]; then
  echo "TM_MQTT_BROKER_PASSWORD $(printf '%s\\n' "$password" | grep -c -F -f - "$diag")"
fi"""


def diagnostics_counts(host, address, cookie, codedir):
    """DIAGNOSTICS_COUNTS's exit code and output lines. The command holds the cookie, so its CommandResult stays in
    here, where neither an assertion nor pytest -l in the test can print it."""
    result = host.run(DIAGNOSTICS_COUNTS.format(host_header=shlex.quote(f"Host: {address}"),
                                                cookie_header=shlex.quote(f"Cookie: {cookie}"),
                                                path=f"{API}/system/diagnostics",
                                                names=" ".join(role_vars()["tmsetup_secret_names"]),
                                                entered=" ".join(ENTERED_SECRETS), secrets_dir=SECRETS_DIR,
                                                env_file=shlex.quote(f"{codedir}/node-red-tm/node-red-tm.env")))
    return result.rc, result.stdout.splitlines()


def test_diagnostics_has_no_secret_value(host, address, expect, codedir, admin_session):
    """The diagnostics text an admin downloads holds none of the device's secrets, nor an entered secret that is set,
    nor the broker password, which Node-RED's journal can print on a connection error. Compared on the Pi, so no value
    leaves it."""
    if not expect["pii_free"]:
        pytest.skip("compares device secrets and node-red-tm.env with the diagnostics; set tm_expect.pii_free: true "
                    "(bench units only)")
    rc, lines = diagnostics_counts(host, address, admin_session, codedir)
    assert rc != 3, f"couldn't download {API}/system/diagnostics through the proxy with the admin session"
    assert lines and lines[0] != "0", "the diagnostics text has no == Status == section"
    counts = dict(line.split(" ", 1) for line in lines[1:] if " " in line)
    missing = sorted(set(role_vars()["tmsetup_secret_names"] + ENTERED_SECRETS) - set(counts))
    assert not missing, f"couldn't check {missing}"
    leaked = {name: count for name, count in counts.items()
              if count != "0" and not (name in ENTERED_SECRETS and count == "unset")}
    assert not leaked, f"secrets in the diagnostics text (lines holding the value, or missing): {leaked}"


# The diagnostics through the proxy with the admin session, then: how many lines hold the file name of a database copy
# with a ticket after it, and how many hold that name with the ticket replaced. The cookie is on
# curl's command line, as in DIAGNOSTICS_COUNTS.
COPY_TICKET_COUNTS = """\
diag=$(mktemp) || exit 3
trap 'rm -f "$diag"' EXIT
curl -sf --max-time 90 -H {host_header} -H {cookie_header} -o "$diag" http://localhost{path} || exit 3
grep -c -E 'tmdb-copy-[0-9a-f]{{32}}' "$diag"
grep -c -F 'tmdb-copy-<redacted>' "$diag"
exit 0"""


def copy_ticket_counts(host, address, cookie):
    """COPY_TICKET_COUNTS's exit code and output lines. The command holds the cookie, so its CommandResult stays in
    here, as in diagnostics_counts."""
    result = host.run(COPY_TICKET_COUNTS.format(host_header=shlex.quote(f"Host: {address}"),
                                                cookie_header=shlex.quote(f"Cookie: {cookie}"),
                                                path=f"{API}/system/diagnostics"))
    return result.rc, result.stdout.splitlines()


def test_diagnostics_hides_a_database_copy_ticket(host, address, admin_session):
    """nginx's log holds the ticket in the file name of a database copy, whatever location it carries, and the
    diagnostics quote that log with the ticket replaced. The request here is for a ticket that was never made (32
    zeros, a 404), so no copy is made and no list of places is involved. Counted on the Pi."""
    path = "/storefiles?files=tmdb-copy-" + "0" * 32
    status = status_from_this_machine(address, path, cookie=admin_session)
    assert status == 404, f"a database copy link whose ticket was never made answered {status}"
    rc, lines = copy_ticket_counts(host, address, admin_session)
    assert rc == 0 and len(lines) == 2, (
        f"couldn't download {API}/system/diagnostics through the proxy with the admin session")
    shown, hidden = lines
    assert shown == "0", f"{shown} lines of the diagnostics text hold a database copy's ticket"
    assert hidden != "0", "the diagnostics text doesn't hold the request just made, so nothing was checked"


# --- The entered secrets ---------------------------------------------------------------------------------------------

# The keys that held a secret in config.yml before the entered secrets; tm-control migrate moves them out
FORMER_SECRET_KEYS = [("thingsboard", "access_token"), ("addons", "plate_recognizer", "token")]
# The install manifest tm-control reads its options from (tasks/tm-control_service.yml); it holds no secret
MANIFEST = f"{role_vars()['tmsetup_etc_dir']}/manifest.json"


def has_key(data, path):
    for part in path[:-1]:
        data = data.get(part) if isinstance(data, dict) else None
    return isinstance(data, dict) and path[-1] in data


def test_config_yml_holds_no_secret_key(node_red_config):
    """config.yml holds no secret: the ThingsBoard token and the Plate Recognizer token live in the secrets directory,
    and the installer moved any that config.yml held. Only the keys' names are reported, never a value."""
    present = [".".join(path) for path in FORMER_SECRET_KEYS if has_key(node_red_config, path)]
    assert not present, f"config.yml still holds {present}, which nothing reads"


def test_env_secret_lines_match_the_secret_files(host, expect, codedir):
    """Each env line that carries an entered secret (the set-secret job's table) equals the secret's file, whether set
    or empty. Env files that aren't there, such as the add-on's on a unit without it, are skipped. Compared on the Pi,
    so no value leaves it."""
    if not expect["pii_free"]:
        pytest.skip("compares device secrets with node-red-tm.env; set tm_expect.pii_free: true (bench units only)")
    states = entered_secret_states(host, codedir, list(set_secret_table()))
    assert states.get("node-red-tm/node-red-tm.env:TM_THINGSBOARD_ACCESS_TOKEN") != "absent", (
        "node-red-tm.env is missing")
    assert states.get("frigate/frigate.env:PLUS_API_KEY") != "absent", "frigate.env is missing"
    differ = {label: state for label, state in states.items() if state not in ("equal", "absent")}
    assert not differ, f"env lines that don't match their secret's file: {differ}"


def test_secrets_lists_only_the_installed_addons_values(host, address, admin_session):
    """GET /secrets lists the ThingsBoard token and the Frigate+ API key, and the Plate Recognizer token and license
    key only where the add-on is installed (never on a pii_free unit, test_plate_recognizer_absent_on_pii_free_unit).
    Only the names are kept. Installed means what tm-control goes by, the manifest's options.plate_recognizer, not
    whether the unit file is there."""
    answer = request_from_this_machine(address, f"{API}/secrets", cookie=admin_session)
    found = answer.json() if answer.status == 200 else None
    listed = found.get("secrets") if isinstance(found, dict) else None
    names = [entry.get("name") for entry in listed] if isinstance(listed, list) else None
    del found, listed
    assert names is not None, f"GET {API}/secrets answered {answer.status}, not a list of secrets"
    read = host.run(f"sudo -n cat {MANIFEST}")
    assert read.rc == 0, f"couldn't read {MANIFEST} (exit {read.rc})"
    options = json.loads(read.stdout).get("options")
    add_on = options.get("plate_recognizer") if isinstance(options, dict) else None
    assert isinstance(add_on, bool), f"{MANIFEST} has no options.plate_recognizer true or false"
    expected = ENTERED_SECRETS if add_on else ["thingsboard_access_token", "frigate_plus_api_key"]
    assert names == expected, f"GET {API}/secrets with the add-on {'installed' if add_on else 'not installed'}"


def test_frigate_plus_check_is_on_the_status_page(address, admin_session):
    """The status report's Configuration group has the Frigate+ check, and on a unit the inventory lists, which the
    status agreement test takes as healthy, it is ok (no key, or a key paired with a plus:// model) or a warning (a key
    without one), never an error or unknown. Its detail quotes only redacted log lines, so a failure may show it."""
    answer = request_from_this_machine(address, f"{API}/status", cookie=admin_session)
    report = answer.json() if answer.status == 200 else None
    groups = report.get("groups") if isinstance(report, dict) else None
    assert isinstance(groups, list), f"GET {API}/status answered HTTP {answer.status}, not a status report"
    config = next((group for group in groups if group.get("id") == "config"), None)
    assert config is not None, f"the status report has no Configuration group: {[group.get('id') for group in groups]}"
    found = {check.get("id"): (check.get("status"), check.get("detail")) for check in config.get("checks", [])}
    assert "config.frigate_plus" in found, f"the Configuration group has no Frigate+ check: {sorted(found)}"
    status, detail = found["config.frigate_plus"]
    assert status in ("ok", "warn"), f"config.frigate_plus: {status}" + (f" ({detail})" if detail else "")


SHA256_HEX = re.compile(r"[0-9a-f]{64}")


def models_answer(address, cookie):
    """GET /models as this session: (HTTP status, the answer's JSON or None, the body's text)."""
    answer = request_from_this_machine(address, f"{API}/models", cookie=cookie)
    found = answer.json() if answer.status == 200 else None
    return answer.status, found if isinstance(found, dict) else None, answer.body.decode(errors="replace")


@pytest.mark.parametrize("role", ["admin", "viewer"])
def test_models_lists_the_device_detector_and_the_running_model(request, address, expect, role):
    """Any signed-in user reads the Detection page's model list: the detector is the inventory's co-processor as
    Frigate names it, the labels Frigate tracks are listed, and a Coral unit lists the installer's model as one file
    with its hash. The inventory has no field for Frigate being healthy, so what Frigate answers is checked only
    against itself: when it answers, the running model comes from it."""
    state = models_answer(address, request.getfixturevalue(f"{role}_session"))[1]
    assert state is not None, f"GET {API}/models as {role} didn't answer 200 with a JSON object"
    assert state.get("detector") == detector_name(expect), (
        f"the detector for ai_coprocessor {expect['ai_coprocessor']!r} as {role}: {state.get('detector')!r}")
    assert isinstance(state.get("frigate_answers"), bool), "frigate_answers isn't true or false"
    running = state.get("running")
    assert isinstance(running, dict) and set(running) == {"name", "kind", "source"}, (
        f"running's keys: {sorted(running) if isinstance(running, dict) else running!r}")
    if state["frigate_answers"]:
        assert running["source"] == "frigate" and running["kind"] is not None, (
            f"Frigate answers, but the running model (kind, source) is ({running['kind']}, {running['source']})")
    labels = state.get("labels")
    tracked = labels.get("tracked") if isinstance(labels, dict) else None
    assert isinstance(tracked, list) and tracked, "labels.tracked is empty: Frigate's config tracks no label"
    if expect["ai_coprocessor"].startswith("edgetpu"):
        defaults = [model for model in state.get("models", []) if model.get("kind") == "installer_default"]
        assert len(defaults) == 1, f"a Coral unit lists {len(defaults)} installer defaults, not one"
        files = defaults[0].get("files")
        assert isinstance(files, list) and len(files) == 1, f"the installer's model has {files!r} for files"
        assert SHA256_HEX.fullmatch(files[0].get("sha256") or ""), "the installer's model file has no 64-digit sha256"


def test_models_answers_no_verified_counts(address, admin_session, viewer_session):
    """The per-camera counts a Frigate+ record keeps in its sidecar are never sent, to an admin or a viewer."""
    found = {role: "verifiedCounts" in models_answer(address, cookie)[2]
             for role, cookie in {"admin": admin_session, "viewer": viewer_session}.items()}
    assert found == {"admin": False, "viewer": False}, (
        f"GET {API}/models has verifiedCounts, by role: {found}")


def test_models_fetch_record_is_for_admins_only(address, admin_session, viewer_session):
    """GET /models carries the last Frigate+ download for an admin, as `fetch` (null when there is none), and a viewer's
    `fetch` is null whatever an admin started. Nothing here starts a download."""
    admin = models_answer(address, admin_session)[1]
    viewer = models_answer(address, viewer_session)[1]
    assert admin is not None and "fetch" in admin, f"GET {API}/models as admin has no fetch key"
    assert viewer is not None and "fetch" in viewer, f"GET {API}/models as viewer has no fetch key"
    assert viewer["fetch"] is None, "GET /models as viewer: fetch isn't null"


def test_using_a_plus_model_by_id_checks_the_id_and_the_role_first(address, admin_session, viewer_session):
    """POST /models/plus/<id>/use refuses a viewer (403, require_admin's) and, for an admin, an ID that isn't 32
    lowercase hex characters (422 bad_id). Both come before the gate, the Frigate+ key, and any call to Frigate or to
    Frigate+, so nothing changes on the unit."""
    path = f"{API}/models/plus/not-an-id/use"
    refusal = admin_refusal(request_from_this_machine(address, path, "POST", viewer_session, {}))
    assert refusal == (403, ADMIN_ONLY), f"POST {path} with a viewer session (status, message)"
    answer = request_from_this_machine(address, path, "POST", admin_session, {})
    found = answer.json() if answer.status == 422 else None
    error = found.get("error") if isinstance(found, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    assert (answer.status, code) == (422, "bad_id"), f"POST {path} with an admin session (status, code)"


def test_time_state_matches_timedatectl(host, address, admin_session):
    """The Date and time page's time zone and NTP switch are the device's, as timedatectl reports them."""
    answer = request_from_this_machine(address, f"{API}/time", cookie=admin_session)
    state = answer.json() if answer.status == 200 else None
    assert isinstance(state, dict), f"GET {API}/time answered {answer.status}"
    found = (state.get("timezone"), (state.get("ntp") or {}).get("enabled"))
    device = (host.check_output("timedatectl show -p Timezone --value"),
              host.check_output("timedatectl show -p NTP --value") == "yes")
    assert found == device, "(time zone, NTP on) from GET /time and from timedatectl differ"


def test_surveys_needs_an_admin(address, admin_session, viewer_session):
    """The Location page's places are for admins: a viewer gets require_admin's 403, and the admin gets the places with
    the reconcile done and exactly one place in use. Only ids and states are kept: the
    places hold coordinates."""
    refusal = admin_refusal(request_from_this_machine(address, f"{API}/surveys", cookie=viewer_session))
    assert refusal == (403, ADMIN_ONLY), f"GET {API}/surveys with a viewer session (status, message)"
    state = places_state(address, admin_session)
    in_use = [place.get("id") for place in state["surveys"] if place.get("status") == "in_use"]
    assert state.get("reconcile") == "done", f"GET {API}/surveys: reconcile is {state.get('reconcile')!r}, not 'done'"
    assert len(in_use) == 1 and state.get("in_use") == in_use[0], (
        f"GET {API}/surveys: in_use is {state.get('in_use')!r} and the places in use are {in_use}")
    assert "precision" not in state, f"GET {API}/surveys still has a precision"


def test_the_precision_routes_are_gone(address, admin_session):
    """The Location page has no Precision setting: nothing is registered at PUT /surveys/precision (the path falls to
    /surveys/{survey_id}, which takes no PUT) and the database copy's old route is gone too, so neither answers 2xx.
    Only statuses are kept."""
    stale = [("PUT", f"{API}/surveys/precision", {"precision": "none"}), ("POST", f"{API}/surveys/database-copy", {})]
    found = [(method, path.removeprefix(API),
              request_from_this_machine(address, path, method, admin_session, body).status)
             for method, path, body in stale]
    assert all(status in (404, 405) for _, _, status in found), f"routes that are still there: {found}"


def test_node_red_has_no_precision_route_on_the_pi(host, expect):
    """On the Pi, with the token, Node-RED's POST /tm-internal/deployments/precision answers 404: the flows no longer
    take a precision. The body holds none, so a route that was still there would change nothing."""
    if not expect["pii_free"]:
        pytest.skip("reads a device secret; set tm_expect.pii_free: true (bench units only)")
    url = "http://127.0.0.1:1880/tm-internal/deployments/precision"
    status = tm_internal_answer(host, tm_internal_token(host), url, {})[0]
    assert status == "404", f"with the token, POST /tm-internal/deployments/precision answered {status}"


def test_a_places_time_zone_needs_an_admin(address, admin_session, viewer_session):
    """A place's time zone is changed by admins: a viewer's PUT gets require_admin's 403. The viewer sends the zone the
    place in use already has, so the request would change nothing even if it were let through."""
    state = places_state(address, admin_session)
    place = next((one for one in state["surveys"] if one.get("id") == state.get("in_use")), None)
    assert place is not None, f"GET {API}/surveys lists no place in use"
    answer = request_from_this_machine(address, f"{API}/surveys/{place['id']}/timezone", "PUT", viewer_session,
                                       {"timezone": place.get("timezone")})
    assert admin_refusal(answer) == (403, ADMIN_ONLY), (
        f"PUT {API}/surveys/<place in use>/timezone with a viewer session (status, message)")


def test_surveys_answer_each_places_zone_and_the_clocks(host, address, admin_session):
    """Every place in GET /surveys has a `timezone` (a name or null), and `clock_timezone` is the zone the device's
    clock is set to, as timedatectl reports it. Only the keys and the clock's zone are checked: a place's zone
    needn't match the clock's."""
    state = places_state(address, admin_session)
    lacking = [index for index, place in enumerate(state["surveys"]) if "timezone" not in place]
    assert not lacking, f"GET {API}/surveys: places without a timezone key, by position: {lacking}"
    wrong = [index for index, place in enumerate(state["surveys"])
             if place["timezone"] is not None and not isinstance(place["timezone"], str)]
    assert not wrong, f"GET {API}/surveys: places whose timezone is neither a name nor null, by position: {wrong}"
    clock = host.check_output("timedatectl show -p Timezone --value")
    assert state.get("clock_timezone") == clock, "clock_timezone from GET /surveys and from timedatectl differ"


# The keys of one sensor in GET and PUT /surveys/<place>/mounting (SensorMounting in the Location module's router)
MOUNTING_SENSOR_KEYS = {
    "sensor_type", "sensor_name", "heading_deg", "pitch_deg", "height_m", "view_distance_m", "measured", "mount",
    "road_angle_deg", "lane_distance_m", "lane_width_m", "lanes_inbound", "lanes_outbound", "turn_lane",
    "inbound_side", "intersection", "cosine_typed", "cosine_inbound_deg", "cosine_outbound_deg",
    "camera", "radar", "same_as_camera", "deployment_id", "recorded", "previous", "aim", "correction",
}
# What a PUT sends back for each sensor: the five facts and `measured`, the eight (a radar's seven and the tick), the
# radar's typed angles, and which sensor it is
MOUNTING_SENT_KEYS = ("sensor_type", "sensor_name", "heading_deg", "pitch_deg", "height_m", "view_distance_m",
                      "measured", "mount", "road_angle_deg", "lane_distance_m", "lane_width_m", "lanes_inbound",
                      "lanes_outbound", "turn_lane", "inbound_side", "intersection", "cosine_typed",
                      "cosine_inbound_deg", "cosine_outbound_deg")
# The keys of one usual mount in the answer's `mounts`
MOUNT_KEYS = {"key", "title", "height_m", "pitch_deg", "road_angle_deg", "intersection"}


def test_mounting_needs_an_admin(address, admin_session, viewer_session):
    """How each sensor is mounted is for admins: a viewer's read and save of the place in use's mounting get
    require_admin's 403, and the admin's read answers 200. The viewer's save is a dry run with an empty list, so it
    would change nothing if it were let through."""
    place, _ = mounting_state(address, admin_session)
    path = f"{API}/surveys/{place}/mounting"
    for method, body in (("GET", None), ("PUT", {"sensors": [], "dry_run": True})):
        refusal = admin_refusal(request_from_this_machine(address, path, method, viewer_session, body))
        assert refusal == (403, ADMIN_ONLY), (
            f"{method} {API}/surveys/<place in use>/mounting with a viewer session (status, message)")


def test_mounting_lists_every_enabled_sensor(address, admin_session):
    """GET /surveys/<place in use>/mounting lists each enabled sensor with the keys of SensorMounting and the usual
    mounts with theirs, and says whether Node-RED answered. Each sensor appears once."""
    _, state = mounting_state(address, admin_session)
    assert isinstance(state.get("nodered"), bool), "GET .../mounting: nodered isn't true or false"
    wrong = [f"{sensor.get('sensor_type')}.{sensor.get('sensor_name')}: {sorted(set(sensor) ^ MOUNTING_SENSOR_KEYS)}"
             for sensor in state["sensors"] if not isinstance(sensor, dict) or set(sensor) != MOUNTING_SENSOR_KEYS]
    assert not wrong, f"GET .../mounting: sensors whose keys differ from SensorMounting's (the difference): {wrong}"
    names = [(sensor["sensor_type"], sensor["sensor_name"]) for sensor in state["sensors"]]
    assert len(names) == len(set(names)), f"GET .../mounting lists a sensor more than once: {names}"
    mounts = state.get("mounts")
    assert isinstance(mounts, list) and [mount.get("key") for mount in mounts] == ["tripod", "pole", "window"], (
        "GET .../mounting: mounts aren't tripod, pole, and window")
    assert all(set(mount) == MOUNT_KEYS for mount in mounts), (
        f"GET .../mounting: a mount's keys aren't {sorted(MOUNT_KEYS)}")


def test_a_radars_mounting_has_what_the_radar_reports(host, expect, address, admin_session):
    """For each radar the host expects, GET .../mounting gives its sensor a `correction` whose `in_force` holds what the
    radar answered: a part number as text and the time of the answer. Only the shape is checked, so no part number,
    angle, or time is printed. Skips before Node-RED has been up long enough for a radar's first answer."""
    if not expect["radars"]:
        pytest.skip("the host expects no radar")
    active = service_active_seconds(host, "node-red-tm.service")
    if active < RADAR_INFO_SECONDS:
        pytest.skip(f"node-red-tm.service has been active for {active:.0f} seconds; a radar's answer comes after its "
                    f"setup, so check again after {RADAR_INFO_SECONDS} seconds")
    _, state = mounting_state(address, admin_session)
    radars = {sensor["sensor_name"]: sensor for sensor in state["sensors"] if sensor.get("sensor_type") == "radars"}
    problems = []
    for radar in expect["radars"]:
        sensor = radars.get(radar["env_name"])
        correction = sensor.get("correction") if isinstance(sensor, dict) else None
        in_force = correction.get("in_force") if isinstance(correction, dict) else None
        if not isinstance(in_force, dict):
            problems.append(f"{radar['env_name']} has no correction.in_force, though Node-RED has been up "
                            f"{active:.0f} seconds")
        else:
            problems += [f"{radar['env_name']}'s correction.in_force.{key} isn't text, or is empty"
                         for key in ("part_number", "answered_at")
                         if not isinstance(in_force.get(key), str) or not in_force[key]]
    assert not problems, "GET .../mounting, the radars' answers: " + "; ".join(problems)


def test_a_mounting_dry_run_changes_nothing(address, admin_session):
    """Sending every sensor's values back as they are, as a dry run, answers saved: false with no change, no question,
    no new deployment, and the place's deployments are the same before and after. Skips while Node-RED isn't
    answering, because the deployments can't be listed then."""
    place, state = mounting_state(address, admin_session)
    if not state.get("nodered"):
        pytest.skip("Node-RED didn't answer GET .../mounting")

    def deployment_ids():
        answer = request_from_this_machine(address, f"{API}/surveys/{place}/deployments", cookie=admin_session)
        found = answer.json() if answer.status == 200 else None
        rows = found.get("deployments") if isinstance(found, dict) else None
        assert isinstance(rows, list), f"GET {API}/surveys/<place in use>/deployments answered HTTP {answer.status}"
        return sorted(row.get("id") for row in rows)

    before = deployment_ids()
    sent = [{key: sensor[key] for key in MOUNTING_SENT_KEYS} for sensor in state["sensors"]]
    answer = request_from_this_machine(address, f"{API}/surveys/{place}/mounting", "PUT", admin_session,
                                       {"sensors": sent, "dry_run": True})
    result = answer.json() if answer.status == 200 else None
    assert isinstance(result, dict), (
        f"the dry run of PUT {API}/surveys/<place in use>/mounting answered HTTP {answer.status}")
    found = {key: result.get(key) for key in ("saved", "changes", "ask", "suggested", "new_deployments")}
    assert found == {"saved": False, "changes": [], "ask": False, "suggested": None, "new_deployments": []}, (
        "the dry run's (saved, changes, ask, suggested, new_deployments)")
    assert deployment_ids() == before, "the place's deployments differ after a dry run"


def test_surveys_name_the_roles_map_sources(address, admin_session):
    """The Location page's map comes from the install's settings: GET /surveys carries the role's map address,
    which a browser fetches (the device never does), and the device's region to open the map over when there is no
    place to start from: a {lat, lon} or null, depending on its time zone and Wi-Fi country. An empty or non-https
    address would be null."""
    wanted = {"style_url": role_vars()["tmsetup_map_style_url"]}
    sources = places_state(address, admin_session).get("map")
    assert isinstance(sources, dict), f"GET {API}/surveys: map is a {type(sources).__name__}, not an object"
    got = {key: sources.get(key) for key in wanted}
    assert got == wanted, f"GET {API}/surveys: map is not the role's tmsetup_map_style_url"
    assert "overpass_url" not in sources, f"GET {API}/surveys: map still has overpass_url"
    region = sources.get("region")
    numbers = isinstance(region, dict) and all(
        isinstance(region.get(axis), (int, float)) and not isinstance(region.get(axis), bool) for axis in ("lat", "lon"))
    assert region is None or numbers, (
        f"GET {API}/surveys: map.region is neither null nor an object with a numeric lat and lon")


def test_in_use_place_matches_config_yml(address, admin_session, usable_host, expect, codedir):
    """The place in use the Location page shows is the one config.yml holds, and config.yml has no database_precision:
    the database stores one precision, and tm-control migrate removed the key the installer used to render. GET
    /surveys reconciles the file (it can write the in-use place into it), so config.yml is read after it, not from the
    module's earlier read."""
    require_pii_free(expect)
    state = places_state(address, admin_session)
    config = yaml.safe_load(read_root_file(usable_host, f"{codedir}/node-red-tm/config/config.yml"))
    deployment = config.get("deployment") or {}
    wanted = str(deployment.get("survey_id") or "").lower() or None
    assert state.get("in_use") == wanted, (
        f"the place in use from GET {API}/surveys and from config.yml: {state.get('in_use')} and {wanted}")
    assert "database_precision" not in deployment, (
        "config.yml still has deployment.database_precision, which nothing reads")


def sharing_answer(address, cookie, method="GET", path="", body=None):
    """/sharing<path> as this session: (HTTP status, the answer's JSON object or None). Never raises, and nothing
    here keeps the token's state or the server's host for a failure to print."""
    answer = request_from_this_machine(address, f"{API}/sharing{path}", method=method, cookie=cookie, body=body)
    found = answer.json()
    return answer.status, found if isinstance(found, dict) else None


def sharing_snapshot(state):
    """What a refused save must leave alone: the share switch, the server's kind, the two recorded boxes, and the
    location the server receives (its level and size, the two a form shows). Booleans, the kind ("maintainer", "own" or
    None), a level's name, and a size only, so a failure may print it."""
    chosen = state.get("location") or {}
    return (state.get("enabled"), state.get("target"),
            *((state.get(key) or {}).get("granted") for key in ("share_data", "public_map")),
            chosen.get("location"), chosen.get("size"))


def test_sharing_is_readable_by_a_viewer_and_writable_by_an_admin_only(address, admin_session, viewer_session):
    """Any signed-in user may read the Sharing page's state: a viewer's answer says it isn't writable and has no token
    state, and the admin's says it is. A viewer's save is refused with require_admin's 403 (the body is empty, so were
    the refusal to regress the answer would be a 422 that writes nothing), and the admin's (enabled, target, Share
    data, public map, the location the server receives and its size) is the same before and after."""
    admin_status, admin_state = sharing_answer(address, admin_session)
    assert admin_status == 200 and admin_state is not None, (
        f"GET {API}/sharing with the admin session: HTTP {admin_status}")
    assert admin_state.get("writable") is True, (
        f"the admin's GET {API}/sharing says writable is {admin_state.get('writable')!r}")
    viewer_status, viewer_state = sharing_answer(address, viewer_session)
    assert viewer_status == 200 and viewer_state is not None, (
        f"GET {API}/sharing with a viewer session: HTTP {viewer_status}")
    assert (viewer_state.get("writable"), viewer_state.get("token")) == (False, None), (
        "a viewer's GET /sharing (writable, token present): "
        f"{(viewer_state.get('writable'), viewer_state.get('token') is not None)}")
    # The device's default location is read by everyone, a level's name and a size only
    admin_default, viewer_default = admin_state.get("default"), viewer_state.get("default")
    assert isinstance(admin_default, dict) and isinstance(viewer_default, dict), (
        f"default in GET {API}/sharing for the admin and a viewer: {type(admin_default).__name__}, "
        f"{type(viewer_default).__name__}")
    assert viewer_default == admin_default, (
        f"the default in GET {API}/sharing for a viewer and the admin: {viewer_default} and {admin_default}")
    before = sharing_snapshot(admin_state)
    refused = request_from_this_machine(address, f"{API}/sharing", method="PUT", cookie=viewer_session, body={})
    assert admin_refusal(refused) == (403, ADMIN_ONLY), f"PUT {API}/sharing with a viewer session (status, message)"
    refused = request_from_this_machine(address, f"{API}/sharing/default", method="PUT", cookie=viewer_session,
                                        body={"location": "none"})
    assert admin_refusal(refused) == (403, ADMIN_ONLY), (
        f"PUT {API}/sharing/default with a viewer session (status, message)")
    after_status, after_state = sharing_answer(address, admin_session)
    assert after_status == 200 and after_state is not None, (
        f"GET {API}/sharing with the admin session after the refused PUT: HTTP {after_status}")
    assert sharing_snapshot(after_state) == before, (
        "(enabled, target, share_data and public_map granted, location, size) before and after a viewer's refused PUT: "
        f"{before} and {sharing_snapshot(after_state)}")
    assert after_state.get("default") == admin_default, (
        f"the default before and after a viewer's refused PUT {API}/sharing/default: "
        f"{admin_default} and {after_state.get('default')}")


def test_the_default_is_never_exact(address, admin_session):
    """The device's default location is none or an approximate one: PUT /sharing/default with the exact location is a
    422, whatever the unit has, and the default read after it is the one read before. The default is saved again only
    when that read differs, so a passing run writes nothing: no audit row, and no `device` row on a unit that had none.
    Nothing a choice sends or the record holds depends on the default."""
    status, state = sharing_answer(address, admin_session)
    assert status == 200 and state is not None, f"GET {API}/sharing with the admin session: HTTP {status}"
    before = state.get("default")
    assert isinstance(before, dict) and before.get("location") in ("none", "approximate"), (
        f"the default in GET {API}/sharing: {before}")
    refused, _ = sharing_answer(address, admin_session, "PUT", "/default", {"location": "exact", "size": 8})
    _, after = sharing_answer(address, admin_session)
    now = (after or {}).get("default")
    put_back = None
    if now != before:  # the refused PUT changed it: put it back before failing
        saved, _ = sharing_answer(address, admin_session, "PUT", "/default",
                                  {"location": before["location"], "size": before["size"]})
        _, restored = sharing_answer(address, admin_session)
        put_back = (saved, (restored or {}).get("default") == before)
    assert refused == 422, f"PUT {API}/sharing/default with the exact location answered HTTP {refused}"
    assert now == before, (
        f"the default before and after a refused PUT {API}/sharing/default: {before} and {now}; "
        f"saved again (HTTP status, the same as before): {put_back}")


def test_no_entered_secret_answers_an_ending(address, admin_session):
    """No answer about an entered secret holds part of it: each entry of GET /secrets, and GET /sharing's token, has
    the keys name, restarts, set, and title and no other, whether or not the secret is set. Only key names are read."""
    answer = request_from_this_machine(address, f"{API}/secrets", cookie=admin_session)
    found = answer.json() if answer.status == 200 else None
    listed = found.get("secrets") if isinstance(found, dict) else None
    assert isinstance(listed, list) and listed, f"GET {API}/secrets answered {answer.status}, not a list of secrets"
    status, state = sharing_answer(address, admin_session)
    assert status == 200 and state is not None, f"GET {API}/sharing with the admin session: HTTP {status}"
    token = state.get("token")
    assert isinstance(token, dict), f"token in GET {API}/sharing for the admin: {type(token).__name__}"
    keys = {str(entry.get("name")): sorted(entry) for entry in listed if isinstance(entry, dict)}
    keys["GET /sharing token"] = sorted(token)
    del found, listed, state, token
    wanted = ["name", "restarts", "set", "title"]
    assert all(found == wanted for found in keys.values()), f"the keys of each entered secret's answer: {keys}"


def test_the_sharing_preview_is_for_admins(address, admin_session, viewer_session):
    """GET /sharing/preview, which answers what the server would be sent for a location not yet saved, is for admins: a
    viewer gets require_admin's 403, and the admin gets `has_location` (a boolean) and a payload with the deployments'
    `deploymentTopLevel`. Only the keys' names and the type of `has_location` are asserted, never a value: the payload
    holds coordinates."""
    path = f"{API}/sharing/preview?location=none"
    refused = request_from_this_machine(address, path, cookie=viewer_session)
    assert admin_refusal(refused) == (403, ADMIN_ONLY), f"GET {path} with a viewer session (status, message)"
    answer = request_from_this_machine(address, path, cookie=admin_session)
    assert answer.status == 200, f"GET {path} with the admin session answered HTTP {answer.status}"
    found = answer.json()
    assert isinstance(found, dict) and isinstance(found.get("has_location"), bool), (
        f"GET {path}: has_location is {type(found.get('has_location')).__name__ if isinstance(found, dict) else None}")
    deployments = (found.get("payload") or {}).get("deployments")
    keys = sorted(deployments) if isinstance(deployments, dict) else None
    assert keys is not None and "deploymentTopLevel" in keys, f"GET {path}: the payload's deployments hold the keys {keys}"
    del found


SHARING_DOWNLOAD_LINK = "/storefiles?files=tmdb-copy-"
APPROXIMATE_SIZES = [1, 2, 4, 8, 32]


def test_the_sharing_download_is_for_admins(address, admin_session, viewer_session):
    """The Download your data card is for admins. A viewer's GET /sharing has download null, and their POST
    /sharing/download and GET /sharing/download/preview are refused with require_admin's 403 (the body is a valid
    one, so were the refusal to regress nothing but the link would be made). The admin's GET gives the database's size,
    a whole count of places with a location, and the five sizes' widths in whole metres, growing, or none when no place
    has a location; their POST gives a one-time link to a copy (held as Redacted), and the preview its rows."""
    viewer_status, viewer_state = sharing_answer(address, viewer_session)
    assert viewer_status == 200 and viewer_state is not None, (
        f"GET {API}/sharing with a viewer session: HTTP {viewer_status}")
    assert "download" in viewer_state and viewer_state["download"] is None, (
        f"a viewer's GET {API}/sharing: download is {'missing' if 'download' not in viewer_state else 'not null'}")
    refused = request_from_this_machine(address, f"{API}/sharing/download", "POST", viewer_session,
                                        {"location": "none"})
    assert admin_refusal(refused) == (403, ADMIN_ONLY), (
        f"POST {API}/sharing/download with a viewer session (status, message)")
    refused = request_from_this_machine(address, f"{API}/sharing/download/preview?location=none", cookie=viewer_session)
    assert admin_refusal(refused) == (403, ADMIN_ONLY), (
        f"GET {API}/sharing/download/preview with a viewer session (status, message)")

    admin_status, admin_state = sharing_answer(address, admin_session)
    assert admin_status == 200 and admin_state is not None, (
        f"GET {API}/sharing with the admin session: HTTP {admin_status}")
    download = admin_state.get("download")
    assert isinstance(download, dict), f"the admin's GET {API}/sharing: download is {type(download).__name__}"
    size, places = download.get("database_bytes"), download.get("exact_places")
    assert isinstance(size, int) and not isinstance(size, bool) and size > 0, (
        f"download.database_bytes is {type(size).__name__}, not a whole number above 0")
    assert isinstance(places, int) and not isinstance(places, bool) and places >= 0, (
        f"download.exact_places is {type(places).__name__}, not a whole number from 0 up")
    areas = download.get("areas")
    assert isinstance(areas, list), f"download.areas is {type(areas).__name__}, not a list"
    if places == 0:
        assert areas == [], f"download.areas has {len(areas)} sizes for a device with no place that has a location"
    else:
        sizes = [one.get("size") if isinstance(one, dict) else None for one in areas]
        widths = [one.get("across_m") if isinstance(one, dict) else None for one in areas]
        assert sizes == APPROXIMATE_SIZES, f"download.areas holds the sizes {sizes}, not {APPROXIMATE_SIZES}"
        assert all(isinstance(width, int) and not isinstance(width, bool) and width > 0 for width in widths), (
            "a width in download.areas isn't a whole number of metres above 0")
        assert widths == sorted(set(widths)), "the widths in download.areas don't grow with the size"

    status, link, _ = sharing_download_answer(address, admin_session, "approximate")
    assert link is not None, f"POST {API}/sharing/download with the admin session answered HTTP {status}"
    assert link.startswith(SHARING_DOWNLOAD_LINK), f"the link doesn't start {SHARING_DOWNLOAD_LINK}"
    preview = request_from_this_machine(address, f"{API}/sharing/download/preview?location=approximate&size=8",
                                        cookie=admin_session)
    found = preview.json() if preview.status == 200 else None
    tables = found.get("tables") if isinstance(found, dict) else None
    del found
    assert isinstance(tables, list) and tables, (
        f"GET {API}/sharing/download/preview with the admin session answered HTTP {preview.status}, not its tables")


def sharing_download_link(address, admin_session):
    """A one-time link from POST /sharing/download for a copy with an approximate location (Redacted, so no failure
    prints it), or a failure."""
    status, url, _ = sharing_download_answer(address, admin_session, "approximate")
    assert url is not None and url.startswith(SHARING_DOWNLOAD_LINK), (
        f"POST {API}/sharing/download answered HTTP {status}")
    return url


def test_a_sharing_download_link_works_once_without_the_cookie(host, address, admin_session, expect):
    """Android's sign-in window hands the Sharing page's download to a helper that sends no cookie; the link lets it in
    once, from the address it was made for. The first use downloads a copy of the database with an approximate
    location (skipped above 500 MB), unpacked here only to count its members; a second use is sent to the login with
    no token in it. A link used from another address is refused and spent, so that check starts no copy."""
    require_pii_free(expect)
    state = sharing_answer(address, admin_session)[1] or {}
    size = (state.get("download") or {}).get("database_bytes")
    if not isinstance(size, int) or size > 500 * 1024 * 1024:
        pytest.skip("the database is over 500 MB or its size is unknown; the download isn't started by a test")
    url = sharing_download_link(address, admin_session)
    folder = tempfile.mkdtemp(prefix="tmdev-sharing-download-")
    try:
        archive = Path(folder, "download.tar.gz")
        # An empty Cookie header: the first use carries no session
        fetched = download_to(address, "", url, archive)
        assert fetched == 200, f"the link's first use without a cookie answered HTTP {fetched}"
        with tarfile.open(archive) as packed:
            members = packed.getnames()
        wanted = f"{COPY_KINDS['approximate']}.sqlite"
        assert members == [wanted], f"the download holds {len(members)} members, not just {wanted}"
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    again = request_from_this_machine(address, url)
    # Redacted: if the token ever leaked into the redirect, pytest -l mustn't print it
    location = Redacted(again.headers.get("Location") or "", "login redirect")
    to_login, holds_token = location.startswith("/login?next="), "tm_token" in urllib.parse.unquote(location)
    assert (again.status, to_login, holds_token) == (302, True, False), (
        "the link's second use: (status, to login, holds token)")

    # From the Pi itself to its own address: another client address than this machine's
    other = Redacted(shlex.quote(f"http://{address}{sharing_download_link(address, admin_session)}"), "download link")
    status = host.run(f"curl -s -o /dev/null -w '%{{http_code}}' --max-time 10 {other}").stdout.strip()
    assert status == "302", "a link used from another address"


def test_the_notice_is_served(address, viewer_session):
    """GET /sharing/notice gives any signed-in user the notice: a version and non-empty Markdown."""
    status, notice = sharing_answer(address, viewer_session, path="/notice")
    assert status == 200 and notice is not None, f"GET {API}/sharing/notice with a viewer session: HTTP {status}"
    version, markdown = notice.get("version"), notice.get("markdown")
    assert isinstance(version, str) and version, "the notice has no version"
    assert isinstance(markdown, str) and markdown.strip(), "the notice has no text"


def test_the_sharing_server_check_is_on_the_status_page(address, admin_session):
    """The Apps group has apps.sharing_server. On a unit that isn't sharing it is ok; on one that is, it is one of
    ok, warn and error (a server's refusal or silence is the operator's to fix), never unknown or missing. Its detail
    is fixed text naming no host or token."""
    sharing = sharing_answer(address, admin_session)[1]
    assert sharing is not None, f"GET {API}/sharing with the admin session isn't a sharing state"
    status, detail = status_checks(address, admin_session).get("apps.sharing_server", ("missing", None))
    if sharing.get("enabled") is True:
        assert status in ("ok", "warn", "error"), f"apps.sharing_server is {status} on a unit that is sharing"
    else:
        assert status == "ok", f"apps.sharing_server is {status} ({detail}) on a unit that isn't sharing"


# The keys of config.yml's sharing: block, in order (SHARING_KEYS in the Location module's config.py)
SHARING_BLOCK_KEYS = ["target", "host", "location", "rounded_rows", "approximate_location", "public_map",
                      "public_places", "notice_version"]


def test_sharing_matches_config_yml(address, admin_session, usable_host, expect, codedir):
    """The upload's switch is the one config.yml holds (thingsboard.enabled is true), and with no sharing: block there,
    neither the public map nor a location finer than the database's has been agreed to. GET /sharing follows the file
    (it can write what the file says into the consent rows), so config.yml is read after it. A block has the eight keys
    and no `exact_location`, its `location` is the level GET /sharing says the server receives, `rounded_rows` is
    false exactly for no location and for the widest size, and an area, when there is one, names the file's own
    `deployment.survey_id`. `public_places` has as many entries as GET /sharing's `map_places` says are shown and
    listed. Only keys, booleans, level names, counts, and the survey id's equality are kept: the file holds the
    server's host and the place's coordinates."""
    require_pii_free(expect)
    status, state = sharing_answer(address, admin_session)
    assert status == 200 and state is not None, f"GET {API}/sharing with the admin session: HTTP {status}"
    config = yaml.safe_load(read_root_file(usable_host, f"{codedir}/node-red-tm/config/config.yml"))
    enabled = (config.get("thingsboard") or {}).get("enabled") is True
    assert state.get("enabled") is enabled, (
        f"enabled from GET {API}/sharing and from config.yml: {state.get('enabled')!r} and {enabled}")
    chosen = state.get("location") or {}
    block = config.get("sharing")
    if block is None:
        assert (state.get("public_map") or {}).get("granted") is False, (
            f"config.yml has no sharing: block, but GET {API}/sharing grants the public map")
        if enabled:
            assert chosen.get("location") != "exact" and chosen.get("size") in (8, 32, None), (
                f"config.yml has no sharing: block, but GET {API}/sharing says the server receives "
                f"{chosen.get('location')!r} at size {chosen.get('size')!r}")
    else:
        assert list(block) == SHARING_BLOCK_KEYS, f"the keys of config.yml's sharing: block: {list(block)}"
        assert block["location"] == chosen.get("location"), (
            f"location in config.yml's sharing: block and from GET {API}/sharing: {block['location']!r} and "
            f"{chosen.get('location')!r}")
        rounded = chosen.get("location") != "none" and not (
            chosen.get("location") == "approximate" and chosen.get("size") == 32)
        assert block["rounded_rows"] is rounded, (
            f"rounded_rows in config.yml's sharing: block is {block['rounded_rows']!r} for the choice "
            f"{chosen.get('location')!r} at size {chosen.get('size')!r}")
        area = block["approximate_location"]
        if area:
            wanted = str((config.get("deployment") or {}).get("survey_id") or "").lower()
            assert str(area.get("survey_id") or "").lower() == wanted, (
                "the survey id of config.yml's approximate_location is not the file's deployment.survey_id")
        # The public map's list is a copy of the record: GET /sharing counts the places chosen to show and those the
        # list leaves out, and the file holds the difference. Counts only; the entries hold coordinates.
        counts = state.get("map_places") or {}
        shown, left_out = counts.get("shown"), counts.get("left_out")
        assert isinstance(shown, int) and isinstance(left_out, int), (
            f"map_places in GET {API}/sharing (shown, left_out): {type(shown).__name__}, {type(left_out).__name__}")
        listed = block["public_places"]
        assert isinstance(listed, dict) or not listed, (
            f"public_places in config.yml's sharing: block is a {type(listed).__name__}")
        assert len(listed or {}) == shown - left_out, (
            f"entries in config.yml's public_places, and map_places.shown - map_places.left_out from GET {API}/sharing: "
            f"{len(listed or {})} and {shown} - {left_out}")
    del config


def test_places_carry_their_widths(address, admin_session):
    """Each place in GET /surveys has `areas`: the five sizes' widths at its latitude, growing with the size, or none
    for a place with no location. Whole numbers of metres only; no coordinate is read."""
    state = places_state(address, admin_session)
    for index, place in enumerate(state["surveys"]):
        areas = place.get("areas")
        assert isinstance(areas, list), f"GET {API}/surveys: place {index} has areas of type {type(areas).__name__}"
        if not areas:
            continue
        sizes = [one.get("size") if isinstance(one, dict) else None for one in areas]
        widths = [one.get("across_m") if isinstance(one, dict) else None for one in areas]
        assert sizes == APPROXIMATE_SIZES, f"GET {API}/surveys: place {index} has areas for the sizes {sizes}"
        assert all(isinstance(width, int) and not isinstance(width, bool) and width > 0 for width in widths), (
            f"GET {API}/surveys: a width of place {index} isn't a whole number of metres above 0")
        assert widths == sorted(set(widths)), f"GET {API}/surveys: the widths of place {index} don't grow"


MAP_DISPLAY_KEYS = {"display", "size", "listed"}


def place_in_use(state):
    """The place in use from a places state, or a failure that names the route and no coordinate."""
    place = next((one for one in state["surveys"] if one.get("id") == state.get("in_use")), None)
    assert place is not None, f"GET {API}/surveys lists no place in use"
    return place


def test_a_places_map_is_for_admins(address, admin_session, viewer_session):
    """A place's display on the public map is set and previewed by admins: a viewer's PUT /surveys/<id>/map and
    GET .../map/preview get require_admin's 403. The viewer's PUT sends the display `off` at the database's own size,
    which no unit refuses for a reason of its own, so were the refusal to regress the answer would still change
    nothing a map shows (an unchanged choice writes nothing). The admin's preview answers 200 with `listed` a boolean
    and `payload.public_map.places` a mapping, whatever the unit's map state: it judges for a place that isn't
    chosen yet. Statuses, messages, and types only: the payload holds coordinates."""
    place_id = place_in_use(places_state(address, admin_session))["id"]
    path = f"/surveys/{place_id}/map"
    refused = request_from_this_machine(address, f"{API}{path}", "PUT", viewer_session, {"display": "off", "size": 8})
    assert admin_refusal(refused) == (403, ADMIN_ONLY), f"PUT {API}/surveys/<place in use>/map with a viewer session"
    query = "display=off&size=8"
    refused = request_from_this_machine(address, f"{API}{path}/preview?{query}", cookie=viewer_session)
    assert admin_refusal(refused) == (403, ADMIN_ONLY), (
        f"GET {API}/surveys/<place in use>/map/preview with a viewer session")
    answer = request_from_this_machine(address, f"{API}{path}/preview?{query}", cookie=admin_session)
    assert answer.status == 200, f"GET {API}/surveys/<place in use>/map/preview with the admin session: {answer.status}"
    found = answer.json()
    assert isinstance(found, dict) and isinstance(found.get("listed"), bool), (
        f"listed in the map preview: {type((found or {}).get('listed')).__name__ if isinstance(found, dict) else None}")
    places = ((found.get("payload") or {}).get("public_map") or {}).get("places")
    assert isinstance(places, dict), f"payload.public_map.places in the map preview is a {type(places).__name__}"


def test_places_carry_their_map_display(address, admin_session):
    """Each place in GET /surveys has `map` (display, size, listed), and the state has `public_map` with its six keys.
    On a unit where the map isn't live, it isn't on, no place is listed, and no place has a `map_start`, which is
    given only while the map is on. Key names, booleans, and nulls only: a place's display says nothing of where it
    is, but nothing here needs a value."""
    state = places_state(address, admin_session)
    summary = state.get("public_map")
    assert isinstance(summary, dict), f"public_map in GET {API}/surveys is a {type(summary).__name__}"
    assert set(summary) == {"live", "on", "target", "limit", "shown", "left_out"}, (
        f"the keys of public_map in GET {API}/surveys: {sorted(summary)}")
    wrong = [index for index, place in enumerate(state["surveys"])
             if not isinstance(place.get("map"), dict) or set(place["map"]) != MAP_DISPLAY_KEYS
             or not isinstance(place["map"].get("listed"), bool) or "map_start" not in place]
    assert not wrong, f"GET {API}/surveys: places without a well-formed map or a map_start key, by position: {wrong}"
    if summary.get("live") is not False:
        return
    assert summary.get("on") is False, "GET /surveys says the public map is on while it isn't live"
    listed = [index for index, place in enumerate(state["surveys"]) if place["map"]["listed"]]
    started = [index for index, place in enumerate(state["surveys"]) if place["map_start"] is not None]
    assert not listed, f"GET {API}/surveys: places listed while the map isn't live, by position: {listed}"
    assert not started, f"GET {API}/surveys: places with a map_start while the map isn't live, by position: {started}"


def test_the_map_cannot_be_turned_on_while_it_is_not_live(address, admin_session):
    """On a unit whose manifest says the public map isn't live, a save that repeats the state with the public map on
    is refused (409 `map_not_live`; 422 on a unit that doesn't share, whose Share data box comes first; 409 `no_token`
    on one that shares with no access token set, as a `pii_free` unit keeps it, since the token is checked first),
    the state read after it is the one read before, and PUT /surveys/<id>/map is 409 `map_off`, since a place can't
    be chosen for a map that isn't on. Skipped on a unit where the map is live. The place in use is sent `off` at the
    database's own size, so nothing would change were the refusal to regress."""
    status, state = sharing_answer(address, admin_session)
    assert status == 200 and state is not None, f"GET {API}/sharing with the admin session: HTTP {status}"
    if state.get("public_map_live") is True:
        pytest.skip("the unit's manifest says the public map is live")
    chosen = state.get("location") or {}
    body = {"target": state.get("target") or "maintainer", "protocol": state.get("protocol") or "https",
            "enabled": state.get("enabled") is True, "location": chosen.get("location") or "approximate",
            "size": chosen.get("size") or 8, "public_map": True}
    if body["target"] == "own":
        body.update(host=state.get("host"), port=state.get("port"))
    refused = request_from_this_machine(address, f"{API}/sharing", "PUT", admin_session, body)
    found = refused.json()
    error = found.get("error") if isinstance(found, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    if not body["enabled"]:
        expected = (422, "validation")
    elif (state.get("token") or {}).get("set") is not True:
        expected = (409, "no_token")
    else:
        expected = (409, "map_not_live")
    assert (refused.status, code) == expected, f"PUT {API}/sharing with the public map on: {(refused.status, code)}"
    after_status, after = sharing_answer(address, admin_session)
    assert after_status == 200 and after is not None, f"GET {API}/sharing after the refused PUT: HTTP {after_status}"
    assert sharing_snapshot(after) == sharing_snapshot(state), (
        f"(enabled, target, share_data and public_map granted, location, size) before and after the refused PUT: "
        f"{sharing_snapshot(state)} and {sharing_snapshot(after)}")
    place_id = place_in_use(places_state(address, admin_session))["id"]
    refused = request_from_this_machine(address, f"{API}/surveys/{place_id}/map", "PUT", admin_session,
                                        {"display": "off", "size": 8})
    found = refused.json()
    error = found.get("error") if isinstance(found, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    assert (refused.status, code) == (409, "map_off"), (
        f"PUT {API}/surveys/<place in use>/map while the map isn't on: {(refused.status, code)}")


def test_sharing_by_file_is_refused_while_the_map_is_not_live(address, admin_session):
    """On a unit whose manifest says the public map isn't live, a save for sharing by file with Share data on is
    refused (409 `map_not_live`), whatever the unit's token or state, since by file needs no token and is offered
    only once the map is live, and the state read after it is the one read before. Skipped on a unit where the map is
    live, and on one where by file is in force, where such a save keeps it and is taken."""
    status, state = sharing_answer(address, admin_session)
    assert status == 200 and state is not None, f"GET {API}/sharing with the admin session: HTTP {status}"
    if state.get("public_map_live") is True:
        pytest.skip("the unit's manifest says the public map is live")
    if state.get("target") == "file":
        pytest.skip("sharing by file is in force on the unit: a save that keeps it is taken")
    body = {"target": "file", "enabled": True, "location": "approximate", "size": 8, "public_map": False}
    refused = request_from_this_machine(address, f"{API}/sharing", "PUT", admin_session, body)
    found = refused.json()
    error = found.get("error") if isinstance(found, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    assert (refused.status, code) == (409, "map_not_live"), (
        f"PUT {API}/sharing for sharing by file with the public map not live: {(refused.status, code)}")
    after_status, after = sharing_answer(address, admin_session)
    assert after_status == 200 and after is not None, f"GET {API}/sharing after the refused PUT: HTTP {after_status}"
    assert sharing_snapshot(after) == sharing_snapshot(state), (
        f"(enabled, target, share_data and public_map granted, location, size) before and after the refused PUT: "
        f"{sharing_snapshot(state)} and {sharing_snapshot(after)}")


# Last in the module: it leaves this machine's address backing off for a few seconds.
def test_login_backs_off(request, address):
    """After five failed logins, the next one must wait (tm_control/core/auth.py Backoff) and is told how long.

    The user is made up, but the backoff also counts this machine's address, and remembers it for 15 minutes after
    the last failure. So the test starts from a clean count: with tm_control_login, a successful login clears it;
    without one, it skips if the address is still backing off from an earlier run. At the end it waits out the
    Retry-After, and the next successful login from this machine clears the count.
    """
    if not is_claimed(address):
        pytest.skip(UNCLAIMED)
    login = tm_login_or_none(request)
    if login is not None:
        session(address, *login)  # a fresh login, not the module's cached one, so it resets this address's count
    username = f"tmdev-nobody-{secrets.token_hex(4)}"
    answers = []
    for _ in range(6):
        answers.append(request_from_this_machine(address, f"{API}/auth/login", "POST",
                                                 body={"username": username, "password": "tmdev-wrong-password"}))
        if login is None and len(answers) < 6 and answers[-1].status == 429:
            pytest.skip("this machine's address is still backing off from an earlier run: log in once from this "
                        "machine, or wait 15 minutes (or add tm_control_login, which lets the test clear it)")
    statuses = [answer.status for answer in answers]
    wait = answers[-1].headers.get("Retry-After") or ""
    if statuses[-1] == 429:
        time.sleep(retry_after(answers[-1]))
    assert statuses == [401] * 5 + [429], f"six wrong logins answered {statuses}"
    assert wait.isdigit() and int(wait) > 0, f"the 429 says Retry-After {wait!r}"
