"""0016 adds setup_radar.other_answers, the radar's other start-up answers as one JSON object, and shows it in
events_with_setup as radar_other_answers."""

import json
import sqlite3

from helpers import LATEST_VERSION, LEGACY_SCHEMA, SCHEMA_DIR, columns, create_db, migrate, query, tables, user_version


def at_version(tmp_path, n):
    """A database migrated through migration n only."""
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    for path in sorted((SCHEMA_DIR / "migrations").glob("*.sql"))[:n]:
        (migrations / path.name).write_text(path.read_text())
    db_path = tmp_path / "db" / "tmdb.sqlite"
    db_path.parent.mkdir()
    assert migrate("--db", db_path, "--migrations", migrations) == 0
    assert user_version(db_path) == n
    return db_path


def add_event(con, id, start_time, radar_name="R"):
    con.execute("INSERT INTO events (id, camera, label, start_time, radarName) VALUES (?, 'cam_a', 'car', ?, ?)",
                (id, start_time, radar_name))


def with_a_row_and_an_event(tmp_path):
    db_path = at_version(tmp_path, 15)
    con = sqlite3.connect(db_path)
    con.execute("INSERT INTO setup_radar (id, started, ended, radar, part_number, firmware_version, cosine_inbound_deg,"
                " cosine_outbound_deg, speed_unit, sampling_rate, speed_min, magnitude_min)"
                " VALUES ('r1', 100, NULL, 'R', 'OPS243-A', '1.2.1', 40.0, 40.0, 'mph', 20000, 5.0, 20.0)")
    add_event(con, "e1", 0.15)
    con.commit()
    con.close()
    return db_path


def test_0016_adds_the_column_and_keeps_every_row(tmp_path):
    db_path = with_a_row_and_an_event(tmp_path)
    before_info = {name: query(db_path, f"PRAGMA table_info({name})") for name in tables(db_path)}
    before_rows = {name: query(db_path, f"SELECT * FROM {name}") for name in tables(db_path)}
    assert migrate("--db", db_path, "--backup-dir", tmp_path / "backup") == 0
    assert user_version(db_path) == LATEST_VERSION
    assert tables(db_path) == set(before_info) - {"comments"}  # 0017 drops comments
    info = query(db_path, "PRAGMA table_info(setup_radar)")
    assert len(info) == 13
    assert info[:12] == before_info["setup_radar"]
    name, kind, notnull, default, pk = info[12][1:]
    assert (name, kind) == ("other_answers", "TEXT")
    assert (notnull, default, pk) == (0, None, 0)
    row = query(db_path, "SELECT * FROM setup_radar")
    assert len(row) == 1
    assert row[0][:12] == before_rows["setup_radar"][0]
    assert row[0][12] is None
    for name in set(before_info) - {"setup_radar", "comments"}:
        assert query(db_path, f"PRAGMA table_info({name})") == before_info[name]
        assert query(db_path, f"SELECT * FROM {name}") == before_rows[name]
    indexes = {name for (name,) in query(db_path, "SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert "index_setup_radar_radar_started" in indexes


def test_0016_the_view_keeps_its_columns_and_adds_one(tmp_path):
    db_path = at_version(tmp_path, 15)
    before = columns(db_path, "events_with_setup")
    assert migrate("--db", db_path, "--backup-dir", tmp_path / "backup") == 0
    assert columns(db_path, "events_with_setup") == before + ["radar_other_answers"]


def test_0016_the_view_shows_the_other_answers_of_the_row_in_force(tmp_path):
    db_path = at_version(tmp_path, 15)
    assert migrate("--db", db_path, "--backup-dir", tmp_path / "backup") == 0
    con = sqlite3.connect(db_path)
    con.execute("INSERT INTO setup_radar (id, started, ended, radar, part_number, other_answers)"
                " VALUES ('r1', 100, 200, 'R', 'OPS243-A', ?)", (json.dumps({"fft_size": 1024}),))
    con.execute("INSERT INTO setup_radar (id, started, ended, radar, part_number, other_answers)"
                " VALUES ('r2', 200, NULL, 'R', 'OPS243-A', NULL)")
    add_event(con, "first", 0.15)
    add_event(con, "second", 0.25)
    con.commit()
    rows = dict(con.execute("SELECT id, radar_other_answers FROM events_with_setup"))
    fft = dict(con.execute("SELECT id, json_extract(radar_other_answers, '$.fft_size') FROM events_with_setup"))
    con.close()
    assert rows == {"first": json.dumps({"fft_size": 1024}), "second": None}
    assert fft == {"first": 1024, "second": None}


def test_0016_applies_to_a_legacy_shaped_database(tmp_path):
    db_path = tmp_path / "tmdb.sqlite"
    create_db(db_path, LEGACY_SCHEMA.read_text())
    assert migrate("--db", db_path, "--backup-dir", tmp_path / "backup") == 0
    assert user_version(db_path) == LATEST_VERSION
    assert columns(db_path, "events_with_setup")[-1] == "radar_other_answers"
    assert query(db_path, "SELECT * FROM events_with_setup LIMIT 0") == []
