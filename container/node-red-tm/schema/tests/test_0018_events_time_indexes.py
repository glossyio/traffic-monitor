"""0018 adds indexes on the events table's times, so a query for a stretch of time no longer reads the whole table."""

import sqlite3

from helpers import LATEST_VERSION, SCHEMA_DIR, migrate, query, user_version

BY_FRAME = "SELECT label FROM events WHERE frame_time > 1761800005"
BY_START = "SELECT label, entered_zones FROM events WHERE start_time >= 1761800005 AND end_time < 1761800009"


def at_version_17(tmp_path):
    """A database migrated through 0017 only, with a few events."""
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    for path in sorted((SCHEMA_DIR / "migrations").glob("*.sql")):
        if int(path.name[:4]) <= 17:
            (migrations / path.name).write_text(path.read_text())
    db_path = tmp_path / "tmdb.sqlite"
    assert migrate("--db", db_path, "--migrations", migrations) == 0
    con = sqlite3.connect(db_path)
    con.executemany("INSERT INTO events (id, label, frame_time, start_time, end_time) VALUES (?, 'car', ?, ?, ?)",
                    [(str(n), 1761800000 + n, 1761800000 + n, 1761800001 + n) for n in range(20)])
    con.commit()
    con.close()
    return db_path


def plan(db_path, sql):
    return " ".join(row[3] for row in query(db_path, "EXPLAIN QUERY PLAN " + sql))


def test_0018_adds_both_indexes_and_changes_no_row(tmp_path):
    db_path = at_version_17(tmp_path)
    before = query(db_path, "SELECT * FROM events ORDER BY id")
    assert user_version(db_path) == 17 and "USING INDEX" not in plan(db_path, BY_FRAME) + plan(db_path, BY_START)
    assert migrate("--db", db_path, "--backup-dir", tmp_path / "backup") == 0
    assert user_version(db_path) == LATEST_VERSION
    assert "USING INDEX index_events_frame_time" in plan(db_path, BY_FRAME)
    assert "USING INDEX index_events_start_time" in plan(db_path, BY_START)
    assert query(db_path, "SELECT * FROM events ORDER BY id") == before
