import sqlite3

import pytest

from tm_control.core.state import MIGRATIONS, State

NOW = "2026-10-27T12:00:00+00:00"


def _migrated(tmp_path):
    state = State(tmp_path / "state.sqlite")
    state.migrate()
    return state


def _add_user(con, username, role="admin"):
    with con:
        con.execute(
            "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
            (username, "placeholder-hash", role, NOW),
        )


def test_fresh_database_gets_every_migration(tmp_path):
    state = State(tmp_path / "state.sqlite")
    assert state.version() == 0
    assert state.migrate() == len(MIGRATIONS) == state.version() == 16


def test_migrate_twice_changes_nothing(tmp_path):
    state = _migrated(tmp_path)
    _add_user(state.connect(), "admin")
    assert state.migrate() == len(MIGRATIONS)
    assert state.connect().execute("SELECT count(*) FROM users").fetchone()[0] == 1


def test_migration_one_creates_the_tables(tmp_path):
    con = _migrated(tmp_path).connect()
    tables = {row["name"] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"users", "device", "eula_acceptances", "jobs", "audit"} <= tables


def test_failed_migration_leaves_the_version_and_tables_alone(tmp_path, monkeypatch):
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", ["CREATE TABLE t (a INTEGER); SELECT * FROM missing;"])
    state = State(tmp_path / "state.sqlite")
    with pytest.raises(sqlite3.OperationalError):
        state.migrate()
    assert state.version() == 0
    assert state.connect().execute("SELECT count(*) FROM sqlite_master WHERE name = 't'").fetchone()[0] == 0


def test_connection_uses_wal_and_foreign_keys(tmp_path):
    con = State(tmp_path / "state.sqlite").connect()
    assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert con.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    assert con.row_factory is sqlite3.Row


def test_users_role_is_constrained(tmp_path):
    con = _migrated(tmp_path).connect()
    with pytest.raises(sqlite3.IntegrityError):
        _add_user(con, "admin", role="root")


def test_usernames_are_unique_ignoring_case(tmp_path):
    con = _migrated(tmp_path).connect()
    _add_user(con, "admin")
    with pytest.raises(sqlite3.IntegrityError):
        _add_user(con, "Admin")


def test_deleting_a_user_keeps_their_eula_acceptance_and_jobs(tmp_path):
    con = _migrated(tmp_path).connect()
    _add_user(con, "admin")
    user_id = con.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()[0]
    with con:
        con.execute("INSERT INTO eula_acceptances (version, accepted_at, user_id) VALUES ('1', ?, ?)", (NOW, user_id))
        con.execute(
            "INSERT INTO jobs (id, name, requested_by, requested_at, status) VALUES ('j1', 'x', ?, ?, 'succeeded')",
            (user_id, NOW),
        )
    with con:
        con.execute("DELETE FROM users WHERE id = ?", (user_id,))
    assert [tuple(row) for row in con.execute("SELECT version, user_id FROM eula_acceptances")] == [("1", None)]
    assert [tuple(row) for row in con.execute("SELECT id, requested_by FROM jobs")] == [("j1", None)]


def test_jobs_refer_to_existing_users(tmp_path):
    con = _migrated(tmp_path).connect()
    with pytest.raises(sqlite3.IntegrityError), con:
        con.execute(
            "INSERT INTO jobs (id, name, requested_by, requested_at, status) VALUES ('j1', 'x', 42, ?, 'queued')",
            (NOW,),
        )


def test_migration_3_creates_the_survey_tables(tmp_path):
    con = _migrated(tmp_path).connect()
    tables = {row["name"] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"surveys", "survey_sensors", "survey_corrections"} <= tables
    with pytest.raises(sqlite3.IntegrityError):
        with con:
            con.execute(
                "INSERT INTO surveys (id, status, source, created_at, updated_at) "
                "VALUES ('0123abcd-si', 'elsewhere', 'ui', ?, ?)",
                (NOW, NOW),
            )


def test_migration_four_creates_the_consents_table(tmp_path):
    con = _migrated(tmp_path).connect()
    columns = [row["name"] for row in con.execute("PRAGMA table_info(sharing_consents)")]
    assert columns == ["id", "target", "consent", "granted", "notice_version", "at", "user_id", "note", "level", "size"]
    with pytest.raises(sqlite3.IntegrityError):
        with con:
            con.execute(
                "INSERT INTO sharing_consents (target, consent, granted, notice_version, at) "
                "VALUES ('maintainer', 'other', 1, 'v1', ?)",
                (NOW,),
            )


def test_migration_five_turns_bearings_into_headings(tmp_path, monkeypatch):
    """survey_bearings becomes survey_sensors with a heading in degrees (an old bearing's centre, else NULL), each
    place's rows in their order and the map columns kept; a bearing correction becomes a heading_deg one."""
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:4])
    state = _migrated(tmp_path)
    con = state.connect()
    with con:
        con.execute(
            "INSERT INTO surveys (id, status, source, created_at, updated_at) "
            "VALUES ('0123abcd-si', 'used', 'ui', ?, ?)",
            (NOW, NOW),
        )
        con.executemany(
            "INSERT INTO survey_bearings (survey_id, sensor_type, sensor_name, bearing, map_block_ref, map_side) "
            "VALUES ('0123abcd-si', ?, ?, ?, ?, ?)",
            [
                ("radars", "TM_RADAR_SERIAL_PORT_00", "ne", None, None),
                ("cameras", "picam_h265", "", "block-7", "left"),
                ("airquality_monitors", "sensorname01", " NW ", None, "both"),
            ],
        )
        con.executemany(
            "INSERT INTO survey_corrections "
            "(id, survey_id, deployment_id, field, old_value, new_value, reason, source, at) "
            "VALUES (?, '0123abcd-si', ?, ?, ?, ?, ?, 'ui', ?)",
            [
                (7, "1-0123abcd-d", "bearing", "n", "e", "Compass check", NOW),
                (9, None, "location", "45.0,-122.0", None, None, NOW),
                (11, "2-0123abcd-d", "bearing", "", "up", None, NOW),
            ],
        )
    con.close()

    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:5])
    assert state.migrate() == 5
    con = state.connect()
    tables = {row["name"] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "survey_bearings" not in tables
    rows = [tuple(row) for row in con.execute(
        "SELECT survey_id, sensor_type, sensor_name, heading_deg, map_block_ref, map_side FROM survey_sensors "
        "ORDER BY rowid"
    )]
    assert rows == [
        ("0123abcd-si", "radars", "TM_RADAR_SERIAL_PORT_00", 45, None, None),
        ("0123abcd-si", "cameras", "picam_h265", None, "block-7", "left"),
        ("0123abcd-si", "airquality_monitors", "sensorname01", 315, None, "both"),
    ]
    corrections = [tuple(row) for row in con.execute(
        "SELECT id, survey_id, deployment_id, field, old_value, new_value, reason, source, at FROM survey_corrections "
        "ORDER BY id"
    )]
    assert corrections == [
        (7, "0123abcd-si", "1-0123abcd-d", "heading_deg", "0", "90", "Compass check", "ui", NOW),
        (9, "0123abcd-si", None, "location", "45.0,-122.0", None, None, "ui", NOW),
        (11, "0123abcd-si", "2-0123abcd-d", "heading_deg", None, None, None, "ui", NOW),
    ]
    indexes = {row["name"] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert "survey_corrections_survey" in indexes

    with pytest.raises(sqlite3.IntegrityError), con:
        con.execute(
            "INSERT INTO survey_sensors (survey_id, sensor_type, sensor_name, heading_deg) "
            "VALUES ('0123abcd-si', 'cameras', 'other', 360)"
        )
    with pytest.raises(sqlite3.IntegrityError), con:
        con.execute(
            "INSERT INTO survey_corrections (survey_id, field, source, at) VALUES ('0123abcd-si', 'bearing', 'ui', ?)",
            (NOW,),
        )
    with pytest.raises(sqlite3.IntegrityError), con:
        con.execute(
            "INSERT INTO survey_sensors (survey_id, sensor_type, sensor_name, map_side) "
            "VALUES ('0123abcd-si', 'cameras', 'other', 'middle')"
        )
    with con:
        con.execute("DELETE FROM surveys WHERE id = '0123abcd-si'")  # the rows go with their place, as before
    assert con.execute("SELECT count(*) FROM survey_sensors").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM survey_corrections").fetchone()[0] == 0


def test_migration_six_adds_the_mounting_columns(tmp_path, monkeypatch):
    """The five facts' other four join a sensor's row: a row written before keeps its heading and NULLs, and measured
    is one of pitch or distance."""
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:5])
    state = _migrated(tmp_path)
    con = state.connect()
    with con:
        con.execute(
            "INSERT INTO surveys (id, status, source, created_at, updated_at) "
            "VALUES ('0123abcd-si', 'used', 'ui', ?, ?)",
            (NOW, NOW),
        )
        con.execute(
            "INSERT INTO survey_sensors (survey_id, sensor_type, sensor_name, heading_deg, map_block_ref) "
            "VALUES ('0123abcd-si', 'cameras', 'picam_h265', 40, 'block-7')"
        )
    con.close()

    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:6])
    assert state.migrate() == 6
    con = state.connect()
    columns = [row["name"] for row in con.execute("PRAGMA table_info(survey_sensors)")]
    assert columns == [
        "survey_id", "sensor_type", "sensor_name", "heading_deg", "map_block_ref", "map_side",
        "pitch_deg", "height_m", "view_distance_m", "measured", "mount",
    ]
    row = con.execute("SELECT * FROM survey_sensors").fetchone()
    assert (row["heading_deg"], row["map_block_ref"]) == (40, "block-7")
    assert [row[key] for key in ("pitch_deg", "height_m", "view_distance_m", "measured", "mount")] == [None] * 5
    with con:
        con.execute(
            "UPDATE survey_sensors SET pitch_deg = 15.0, height_m = 3.66, view_distance_m = 13.66, "
            "measured = 'pitch', mount = 'pole'"
        )
    with pytest.raises(sqlite3.IntegrityError), con:
        con.execute("UPDATE survey_sensors SET measured = 'both'")


def test_migration_seven_leaves_every_row_confirmed(tmp_path, monkeypatch):
    """A row's mounting is marked unconfirmed when a move brings it back; every row from before holds what the file
    has, so it stays confirmed."""
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:6])
    state = _migrated(tmp_path)
    con = state.connect()
    with con:
        con.execute(
            "INSERT INTO surveys (id, status, source, created_at, updated_at) "
            "VALUES ('0123abcd-si', 'used', 'ui', ?, ?)",
            (NOW, NOW),
        )
        con.execute(
            "INSERT INTO survey_sensors (survey_id, sensor_type, sensor_name, heading_deg, pitch_deg, height_m, "
            "measured, mount) VALUES ('0123abcd-si', 'cameras', 'picam_h265', 40, 15.0, 3.66, 'pitch', 'pole')"
        )
    con.close()

    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:8])
    assert state.migrate() == 8
    con = state.connect()
    columns = [row["name"] for row in con.execute("PRAGMA table_info(survey_sensors)")]
    assert columns[-1] == "unconfirmed"
    row = con.execute("SELECT * FROM survey_sensors").fetchone()
    assert (row["heading_deg"], row["height_m"], row["mount"], row["unconfirmed"]) == (40, 3.66, "pole", 0)
    with pytest.raises(sqlite3.IntegrityError), con:
        con.execute("UPDATE survey_sensors SET unconfirmed = 2")


def test_migration_8_adds_the_zone_and_keeps_every_place(tmp_path, monkeypatch):
    """A place from before keeps every column and has no time zone."""
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:7])
    state = _migrated(tmp_path)
    con = state.connect()
    with con:
        con.execute(
            "INSERT INTO surveys (id, description, lat, lon, status, source, created_at, updated_at) "
            "VALUES ('0123abcd-si', 'a note', 45.0, -122.0, 'used', 'ui', ?, ?)",
            (NOW, NOW),
        )
    con.close()

    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:8])
    assert state.migrate() == 8
    con = state.connect()
    assert "timezone" in [row["name"] for row in con.execute("PRAGMA table_info(surveys)")]
    row = con.execute("SELECT * FROM surveys").fetchone()
    assert (row["id"], row["description"], row["lat"], row["lon"], row["status"]) == (
        "0123abcd-si", "a note", 45.0, -122.0, "used")
    assert row["timezone"] is None


def test_migration_9_creates_the_pictures_table(tmp_path):
    con = _migrated(tmp_path).connect()
    columns = [row["name"] for row in con.execute("PRAGMA table_info(pictures)")]
    assert columns == [
        "id", "survey_id", "camera", "reason", "mark", "after_restart", "boot_id", "clean_at", "zones_at",
        "clean_bytes", "zones_bytes", "facts", "kept_by",
    ]
    indexes = {row["name"] for row in con.execute("PRAGMA index_list(pictures)")}
    assert "pictures_survey" in indexes


def _picture(con, picture_id, survey_id, reason="manual", mark="clear"):
    con.execute(
        "INSERT INTO pictures (id, survey_id, camera, reason, mark, boot_id, clean_at, zones_at, clean_bytes, "
        "zones_bytes, facts) VALUES (?, ?, 'camera_1', ?, ?, 'boot', 1.0, 2.0, 3, 4, '{}')",
        (picture_id, survey_id, reason, mark),
    )


def test_deleting_a_place_takes_its_picture_rows(tmp_path):
    con = _migrated(tmp_path).connect()
    with con:
        for survey_id in ("0123abcd-si", "4567cdef-si"):
            con.execute(
                "INSERT INTO surveys (id, status, source, created_at, updated_at) VALUES (?, 'used', 'ui', ?, ?)",
                (survey_id, NOW, NOW),
            )
        _picture(con, "0123456789abcdef", "0123abcd-si")
        _picture(con, "fedcba9876543210", "4567cdef-si")
    with con:
        con.execute("DELETE FROM surveys WHERE id = '0123abcd-si'")
    assert [row["id"] for row in con.execute("SELECT id FROM pictures")] == ["fedcba9876543210"]


def test_a_picture_needs_a_place_a_reason_and_a_mark_it_knows(tmp_path):
    con = _migrated(tmp_path).connect()
    with con:
        con.execute(
            "INSERT INTO surveys (id, status, source, created_at, updated_at) "
            "VALUES ('0123abcd-si', 'used', 'ui', ?, ?)",
            (NOW, NOW),
        )
    for picture_id, survey_id, reason, mark in [
        ("0000000000000001", "missing-si", "manual", "clear"),
        ("0000000000000002", "0123abcd-si", "later", "clear"),
        ("0000000000000003", "0123abcd-si", "manual", "maybe"),
    ]:
        with pytest.raises(sqlite3.IntegrityError), con:
            _picture(con, picture_id, survey_id, reason, mark)


def test_deleting_the_keeping_admin_keeps_the_picture(tmp_path):
    con = _migrated(tmp_path).connect()
    _add_user(con, "admin")
    user_id = con.execute("SELECT id FROM users").fetchone()[0]
    with con:
        con.execute(
            "INSERT INTO surveys (id, status, source, created_at, updated_at) "
            "VALUES ('0123abcd-si', 'used', 'ui', ?, ?)",
            (NOW, NOW),
        )
        _picture(con, "0123456789abcdef", "0123abcd-si")
        con.execute("UPDATE pictures SET kept_by = ?", (user_id,))
    with con:
        con.execute("DELETE FROM users WHERE id = ?", (user_id,))
    assert [tuple(row) for row in con.execute("SELECT id, kept_by FROM pictures")] == [("0123456789abcdef", None)]


def test_migration_ten_adds_the_radars_columns(tmp_path, monkeypatch):
    """The radar's aim joins a sensor's row: a row from before keeps its values, holds nothing in the ten and 0 in
    cosine_typed, and the two checks refuse what isn't a side or a tick."""
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:9])
    state = _migrated(tmp_path)
    con = state.connect()
    with con:
        con.execute(
            "INSERT INTO surveys (id, status, source, created_at, updated_at) "
            "VALUES ('0123abcd-si', 'used', 'ui', ?, ?)",
            (NOW, NOW),
        )
        con.execute(
            "INSERT INTO survey_sensors (survey_id, sensor_type, sensor_name, heading_deg, pitch_deg, height_m, "
            "measured, mount, unconfirmed) "
            "VALUES ('0123abcd-si', 'radars', 'TM_RADAR_SERIAL_PORT_00', 40, 15.0, 3.66, 'pitch', 'pole', 1)"
        )
    con.close()

    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:10])
    assert state.migrate() == 10
    con = state.connect()
    columns = [row["name"] for row in con.execute("PRAGMA table_info(survey_sensors)")]
    assert columns[-11:] == [
        "road_angle_deg", "lane_distance_m", "lane_width_m", "lanes_toward", "lanes_away", "turn_lane", "toward_side",
        "intersection", "cosine_typed", "cosine_inbound_deg", "cosine_outbound_deg",
    ]
    row = con.execute("SELECT * FROM survey_sensors").fetchone()
    kept = ("heading_deg", "pitch_deg", "height_m", "measured", "mount", "unconfirmed")
    assert [row[key] for key in kept] == [40, 15.0, 3.66, "pitch", "pole", 1]
    assert [row[key] for key in columns[-11:] if key != "cosine_typed"] == [None] * 10
    assert row["cosine_typed"] == 0
    with con:
        con.execute("UPDATE survey_sensors SET toward_side = 'near', cosine_typed = 1, turn_lane = 1")
    for statement in ("UPDATE survey_sensors SET toward_side = 'left'", "UPDATE survey_sensors SET cosine_typed = 2"):
        with pytest.raises(sqlite3.IntegrityError), con:
            con.execute(statement)


def test_migration_11_keeps_every_place_off_and_creates_the_takes_table(tmp_path, monkeypatch):
    """A place from before keeps every column and does not keep pictures until an administrator says so."""
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:10])
    state = _migrated(tmp_path)
    con = state.connect()
    with con:
        con.execute(
            "INSERT INTO surveys (id, description, lat, lon, status, source, created_at, updated_at) "
            "VALUES ('0123abcd-si', 'a note', 45.0, -122.0, 'used', 'ui', ?, ?)",
            (NOW, NOW),
        )
    con.close()

    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:11])
    assert state.migrate() == 11
    con = state.connect()
    row = con.execute("SELECT * FROM surveys").fetchone()
    assert (row["id"], row["description"], row["lat"], row["status"]) == ("0123abcd-si", "a note", 45.0, "used")
    assert (row["keep_pictures"], row["pictures_boot_id"]) == (0, None)
    columns = [row["name"] for row in con.execute("PRAGMA table_info(picture_takes)")]
    assert columns == [
        "survey_id", "camera", "reason", "boot_id", "due", "person_since", "failing_since", "replaces", "window_day",
        "gave_up",
    ]
    with pytest.raises(sqlite3.IntegrityError), con:
        con.execute("UPDATE surveys SET keep_pictures = 2")


def _take(con, survey_id, camera="camera_1", reason="deployed", replaces=None):
    con.execute(
        "INSERT INTO picture_takes (survey_id, camera, reason, boot_id, due, replaces) VALUES (?, ?, ?, 'boot', 1.0, ?)",
        (survey_id, camera, reason, replaces),
    )


def test_a_pictures_deletion_takes_its_daylight_round_and_a_places_takes_go_with_it(tmp_path):
    con = _migrated(tmp_path).connect()
    with con:
        for survey_id in ("0123abcd-si", "4567cdef-si"):
            con.execute(
                "INSERT INTO surveys (id, status, source, created_at, updated_at) VALUES (?, 'used', 'ui', ?, ?)",
                (survey_id, NOW, NOW),
            )
        _picture(con, "0123456789abcdef", "0123abcd-si")
        _take(con, "0123abcd-si", "camera_1", "daylight", "0123456789abcdef")
        _take(con, "0123abcd-si", "camera_2")
        _take(con, "4567cdef-si")
    with con:
        con.execute("DELETE FROM pictures WHERE id = '0123456789abcdef'")
    assert [(row["survey_id"], row["camera"]) for row in con.execute("SELECT * FROM picture_takes ORDER BY survey_id, camera")] == [
        ("0123abcd-si", "camera_2"), ("4567cdef-si", "camera_1"),
    ]
    with con:
        con.execute("DELETE FROM surveys WHERE id = '0123abcd-si'")
    assert [row["survey_id"] for row in con.execute("SELECT survey_id FROM picture_takes")] == ["4567cdef-si"]
    with pytest.raises(sqlite3.IntegrityError), con:
        con.execute("UPDATE picture_takes SET reason = 'manual'")


def test_migration_12_adds_the_update_history_and_keeps_every_place(tmp_path, monkeypatch):
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:11])
    state = _migrated(tmp_path)
    con = state.connect()
    with con:
        con.execute(
            "INSERT INTO surveys (id, description, lat, lon, status, source, created_at, updated_at) "
            "VALUES ('0123abcd-si', 'a note', 45.0, -122.0, 'used', 'ui', ?, ?)",
            (NOW, NOW),
        )
    con.close()

    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:12])
    assert state.migrate() == 12
    con = state.connect()
    assert con.execute("SELECT count(*) FROM surveys").fetchone()[0] == 1
    assert [row["name"] for row in con.execute("PRAGMA table_info(update_runs)")] == [
        "run_id", "channel", "from_version", "from_commit", "to_version", "to_commit", "to_tag", "status", "reason",
        "stage", "started_at", "ended_at", "restore_point", "recorded_at",
    ]
    with con:
        con.execute("INSERT INTO update_runs (run_id, status, recorded_at) VALUES ('a', 'refused', ?)", (NOW,))
    with pytest.raises(sqlite3.IntegrityError), con:
        con.execute("INSERT INTO update_runs (run_id, status, recorded_at) VALUES ('b', 'running', ?)", (NOW,))
    with pytest.raises(sqlite3.IntegrityError), con:
        con.execute("INSERT INTO update_runs (run_id, status, recorded_at) VALUES ('a', 'ok', ?)", (NOW,))


def test_migration_13_renames_the_streets_columns_and_keeps_the_values(tmp_path, monkeypatch):
    """The street's three columns take the names inbound and outbound; a radar's row keeps its values, and the side is
    still only near or far."""
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:12])
    state = _migrated(tmp_path)
    con = state.connect()
    with con:
        con.execute(
            "INSERT INTO surveys (id, status, source, created_at, updated_at) "
            "VALUES ('0123abcd-si', 'used', 'ui', ?, ?)",
            (NOW, NOW),
        )
        con.execute(
            "INSERT INTO survey_sensors (survey_id, sensor_type, sensor_name, heading_deg, lanes_toward, lanes_away, "
            "toward_side) VALUES ('0123abcd-si', 'radars', 'TM_RADAR_SERIAL_PORT_00', 40, 2, 1, 'far')"
        )
    con.close()

    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:13])
    assert state.migrate() == 13
    con = state.connect()
    row = con.execute("SELECT lanes_inbound, lanes_outbound, inbound_side FROM survey_sensors").fetchone()
    assert tuple(row) == (2, 1, "far")
    with pytest.raises(sqlite3.IntegrityError), con:
        con.execute("UPDATE survey_sensors SET inbound_side = 'left'")
    with pytest.raises(sqlite3.OperationalError):
        con.execute("SELECT toward_side FROM survey_sensors")


def _at_migration_13(tmp_path, monkeypatch):
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:13])
    state = _migrated(tmp_path)
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:14])  # the location migration is the last
    return state


def test_the_location_migration_keeps_every_consent_row(tmp_path, monkeypatch):
    state = _at_migration_13(tmp_path, monkeypatch)
    con = state.connect()
    _add_user(con, "gone")
    user_id = con.execute("SELECT id FROM users WHERE username = 'gone'").fetchone()[0]
    with con:
        con.execute(
            "INSERT INTO sharing_consents (target, consent, granted, notice_version, at) "
            "VALUES ('maintainer', 'exact_location', 1, '2026-11', ?)",
            (NOW,),
        )
        con.execute(
            "INSERT INTO sharing_consents (target, consent, granted, notice_version, at, user_id) "
            "VALUES ('maintainer', 'share_data', 1, '2026-11', ?, ?)",
            (NOW, user_id),
        )
        con.execute(
            "INSERT INTO sharing_consents (target, consent, granted, notice_version, at, note) "
            "VALUES ('own:tb.example.invalid', 'public_map', 0, 'own-server', ?, 'host changed')",
            (NOW,),
        )
        con.execute("DELETE FROM users WHERE id = ?", (user_id,))  # the row stays, with no user
    columns = "id, target, consent, granted, notice_version, at, user_id, note"
    before = [tuple(row) for row in con.execute(f"SELECT {columns} FROM sharing_consents ORDER BY id")]
    con.close()
    assert len(before) == 3 and before[1][6] is None

    assert state.migrate() == 14
    con = state.connect()
    after = [tuple(row) for row in con.execute(f"SELECT {columns}, level, size FROM sharing_consents ORDER BY id")]
    assert [row[:8] for row in after] == before
    assert [row[8:] for row in after] == [(None, None)] * 3


def test_the_location_migration_removes_the_unread_precision_row(tmp_path, monkeypatch):
    state = _at_migration_13(tmp_path, monkeypatch)
    con = state.connect()
    with con:
        con.execute("INSERT INTO device (key, value) VALUES ('database_precision', '1')")
        con.execute("INSERT INTO device (key, value) VALUES ('sharing_review_needed', '1')")
    con.close()
    assert state.migrate() == 14
    rows = dict(tuple(row) for row in state.connect().execute("SELECT key, value FROM device"))
    assert "database_precision" not in rows
    assert rows["sharing_review_needed"] == "1"


def _consent(con, consent, level=None, size=None):
    with con:
        con.execute(
            "INSERT INTO sharing_consents (target, consent, granted, notice_version, at, level, size) "
            "VALUES ('maintainer', ?, 1, '2026-12', ?, ?, ?)",
            (consent, NOW, level, size),
        )


def test_a_location_row_needs_a_level_and_only_it_has_one(tmp_path):
    con = _migrated(tmp_path).connect()
    _consent(con, "location", "none")
    _consent(con, "share_data")
    with pytest.raises(sqlite3.IntegrityError):
        _consent(con, "location")
    with pytest.raises(sqlite3.IntegrityError):
        _consent(con, "share_data", "none")
    with pytest.raises(sqlite3.IntegrityError):
        _consent(con, "location", "wide")


def test_a_size_goes_with_an_approximate_level_only(tmp_path):
    con = _migrated(tmp_path).connect()
    for size in (1, 2, 4, 8, 32):
        _consent(con, "location", "approximate", size)
    _consent(con, "location", "exact")
    with pytest.raises(sqlite3.IntegrityError):
        _consent(con, "location", "approximate")
    with pytest.raises(sqlite3.IntegrityError):
        _consent(con, "location", "exact", 8)
    with pytest.raises(sqlite3.IntegrityError):
        _consent(con, "location", "none", 8)
    with pytest.raises(sqlite3.IntegrityError):
        _consent(con, "location", "approximate", 3)


def test_migration_15_adds_the_map_display_and_keeps_every_place(tmp_path, monkeypatch):
    """A place gains its public map display (none chosen), and the three columns nothing wrote are gone; every place
    and sensor row keeps what it held."""
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:14])
    state = _migrated(tmp_path)
    con = state.connect()
    with con:
        con.execute(
            "INSERT INTO surveys (id, description, lat, lon, status, source, map_mode, created_at, updated_at) "
            "VALUES ('0123abcd-si', 'a note', 45.0, -122.0, 'used', 'ui', 'block', ?, ?)",
            (NOW, NOW),
        )
        con.execute(
            "INSERT INTO surveys (id, status, source, created_at, updated_at) VALUES ('4567abcd-si', 'planned', 'csv', ?, ?)",
            (NOW, NOW),
        )
        con.execute(
            "INSERT INTO survey_sensors (survey_id, sensor_type, sensor_name, heading_deg, map_block_ref, map_side) "
            "VALUES ('0123abcd-si', 'cameras', 'picam_h265', 40, 'block-7', 'left')"
        )
        con.execute(
            "INSERT INTO survey_sensors (survey_id, sensor_type, sensor_name, heading_deg) "
            "VALUES ('4567abcd-si', 'radars', 'TM_RADAR_SERIAL_PORT_00', NULL)"
        )
    surveys_before = [tuple(row) for row in con.execute(
        "SELECT id, description, lat, lon, status, source, created_at, updated_at, created_by, timezone, keep_pictures, "
        "pictures_boot_id FROM surveys ORDER BY id")]
    sensors_before = [tuple(row) for row in con.execute(
        "SELECT survey_id, sensor_type, sensor_name, heading_deg, pitch_deg, height_m, view_distance_m, measured, mount, "
        "unconfirmed, road_angle_deg, lane_distance_m, lane_width_m, lanes_inbound, lanes_outbound, turn_lane, "
        "inbound_side, intersection, cosine_typed, cosine_inbound_deg, cosine_outbound_deg "
        "FROM survey_sensors ORDER BY survey_id")]
    con.close()

    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:15])
    assert state.migrate() == 15
    con = state.connect()
    assert [tuple(row) for row in con.execute(
        "SELECT id, description, lat, lon, status, source, created_at, updated_at, created_by, timezone, keep_pictures, "
        "pictures_boot_id FROM surveys ORDER BY id")] == surveys_before
    assert [tuple(row) for row in con.execute(
        "SELECT survey_id, sensor_type, sensor_name, heading_deg, pitch_deg, height_m, view_distance_m, measured, mount, "
        "unconfirmed, road_angle_deg, lane_distance_m, lane_width_m, lanes_inbound, lanes_outbound, turn_lane, "
        "inbound_side, intersection, cosine_typed, cosine_inbound_deg, cosine_outbound_deg "
        "FROM survey_sensors ORDER BY survey_id")] == sensors_before
    assert [tuple(row) for row in con.execute("SELECT map_display, map_size FROM surveys")] == [(None, None)] * 2
    names = {table: [row["name"] for row in con.execute(f"PRAGMA table_info({table})")]
             for table in ("surveys", "survey_sensors")}
    for gone in ("map_mode", "map_block_ref", "map_side"):
        assert gone not in names["surveys"] + names["survey_sensors"]
    assert {"map_display", "map_size"} <= set(names["surveys"])
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []


def _place_with_map(con, survey_id, display, size):
    with con:
        con.execute(
            "INSERT INTO surveys (id, status, source, map_display, map_size, created_at, updated_at) "
            "VALUES (?, 'used', 'ui', ?, ?, ?, ?)",
            (survey_id, display, size, NOW, NOW),
        )


def test_a_place_has_a_display_and_a_size_or_neither(tmp_path):
    con = _migrated(tmp_path).connect()
    _place_with_map(con, "00000001-si", None, None)
    for survey_id, display, size in (("00000002-si", "off", 8), ("00000003-si", "area", 32), ("00000004-si", "exact", 1)):
        _place_with_map(con, survey_id, display, size)
    for display, size in (("area", None), (None, 8), ("point", 4), ("area", 3)):
        with pytest.raises(sqlite3.IntegrityError):
            _place_with_map(con, "00000009-si", display, size)


def test_migration_16_adds_the_zone_notes_and_keeps_every_place(tmp_path, monkeypatch):
    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:15])
    state = _migrated(tmp_path)
    con = state.connect()
    with con:
        con.execute(
            "INSERT INTO surveys (id, description, lat, lon, status, source, created_at, updated_at) "
            "VALUES ('0123abcd-si', 'a note', 45.0, -122.0, 'used', 'ui', ?, ?)",
            (NOW, NOW),
        )
    con.close()

    monkeypatch.setattr("tm_control.core.state.MIGRATIONS", MIGRATIONS[:16])
    assert state.migrate() == 16
    con = state.connect()
    assert con.execute("SELECT count(*) FROM surveys").fetchone()[0] == 1
    assert [row["name"] for row in con.execute("PRAGMA table_info(zone_notes)")] == [
        "camera", "zones_hash", "noted_at", "due", "fits",
    ]
    with con:
        con.execute("INSERT INTO zone_notes (camera, zones_hash, noted_at) VALUES ('cam', 'h', ?)", (NOW,))
    assert tuple(con.execute("SELECT due, fits FROM zone_notes").fetchone()) == (0, 0)
    with pytest.raises(sqlite3.IntegrityError), con:
        con.execute("UPDATE zone_notes SET due = 2")
