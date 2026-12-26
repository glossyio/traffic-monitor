"""0015 renames three of the street's columns on deployment to inbound and outbound: no row is rewritten, and every
value is kept."""

import sqlite3

from helpers import LATEST_VERSION, LEGACY_SCHEMA, SCHEMA_DIR, columns, create_db, migrate, query, user_version

OLD_NAMES = ("lanes_toward", "lanes_away", "toward_side")  # as 0014 added them
STREET_COLUMNS = ["lane_width_m", "lanes_inbound", "lanes_outbound", "turn_lane", "inbound_side", "intersection"]
NEW_TYPES = {"lanes_inbound": "INTEGER", "lanes_outbound": "INTEGER", "inbound_side": "TEXT"}


def at_version_14(tmp_path):
    """A database migrated through 0014 only, with an open deployment that holds the eight aim facts and a closed one
    that holds none."""
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    for path in sorted((SCHEMA_DIR / "migrations").glob("*.sql"))[:14]:
        (migrations / path.name).write_text(path.read_text())
    db_path = tmp_path / "db" / "tmdb.sqlite"
    db_path.parent.mkdir()
    assert migrate("--db", db_path, "--migrations", migrations) == 0
    assert user_version(db_path) == 14
    con = sqlite3.connect(db_path)
    con.execute("INSERT INTO deployment (id, entryStartDateTime, entryEndDateTime, lat, lon, sensorType, sensorName,"
                " deviceName, survey_id, location_precision, heading_deg, road_angle_deg, lane_distance_m,"
                " lane_width_m, lanes_toward, lanes_away, turn_lane, toward_side, intersection)"
                " VALUES ('0-d', 1000, NULL, 45.0, -122.0, 'radars', 'radar_1_3fa9c2', 'tm-test', 'ab12cd34-si', 2,"
                " 90, 20.0, 2.7, 3.4, 2, 1, 1, 'far', 1)")
    con.execute("INSERT INTO deployment (id, entryStartDateTime, entryEndDateTime, lat, lon, sensorType, sensorName,"
                " deviceName, survey_id, location_precision, heading_deg)"
                " VALUES ('1-d', 1001, 2000, 45.0, -122.0, 'radars', 'radar_1_3fa9c2', 'tm-test', 'ab12cd34-si', 2,"
                " 90)")
    con.commit()
    con.close()
    return db_path


def test_0015_renames_the_three_columns_and_keeps_every_value(tmp_path):
    db_path = at_version_14(tmp_path)
    before = query(db_path, "SELECT * FROM deployment ORDER BY id")
    assert len(before) == 2
    assert migrate("--db", db_path, "--backup-dir", tmp_path / "backup") == 0
    assert user_version(db_path) == LATEST_VERSION
    names = columns(db_path, "deployment")
    start = names.index("lane_width_m")
    assert names[start:] == STREET_COLUMNS
    types = {row[1]: row[2] for row in query(db_path, "PRAGMA table_info(deployment)")}
    assert {name: types[name] for name in NEW_TYPES} == NEW_TYPES
    assert query(db_path, "SELECT * FROM deployment ORDER BY id") == before
    assert [name for name in OLD_NAMES if name in names] == []


def test_0015_applies_to_a_legacy_shaped_deployment_table(tmp_path):
    db_path = tmp_path / "tmdb.sqlite"
    create_db(db_path, LEGACY_SCHEMA.read_text())
    assert migrate("--db", db_path, "--backup-dir", tmp_path / "backup") == 0
    assert user_version(db_path) == LATEST_VERSION
    names = columns(db_path, "deployment")
    start = names.index("lane_width_m")
    assert names[start:] == STREET_COLUMNS
    assert [name for name in OLD_NAMES if name in names] == []


def test_0015_leaves_the_view_and_the_indexes(tmp_path):
    db_path = at_version_14(tmp_path)
    listed = "SELECT type, name FROM sqlite_master WHERE type IN ('view', 'index') ORDER BY type, name"
    before = query(db_path, listed)
    assert ("view", "events_with_setup") in before
    assert migrate("--db", db_path, "--backup-dir", tmp_path / "backup") == 0
    # 0017 drops comments, and its primary key's index with it; 0018 adds two indexes on events.
    added = [("index", "index_events_frame_time"), ("index", "index_events_start_time")]
    assert query(db_path, listed) == sorted(
        [row for row in before if row != ("index", "sqlite_autoindex_comments_1")] + added)
    query(db_path, "SELECT * FROM events_with_setup LIMIT 1")
