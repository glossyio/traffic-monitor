"""0017 drops the comments table, whose form left the Data export page, and overwrites the dropped rows."""

import sqlite3

from helpers import ALL_TABLES, LATEST_VERSION, SCHEMA_DIR, migrate, query, tables, user_version

MIGRATION = SCHEMA_DIR / "migrations" / "0017_drop_comments.sql"
MARKER = "tmtest note marker"


def at_version_16(tmp_path, notes=3):
    """A database migrated through 0016 only, with synthetic comments and one event."""
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    for path in sorted((SCHEMA_DIR / "migrations").glob("*.sql")):
        if int(path.name[:4]) < 17:
            (migrations / path.name).write_text(path.read_text())
    db_path = tmp_path / "tmdb.sqlite"
    assert migrate("--db", db_path, "--migrations", migrations) == 0
    con = sqlite3.connect(db_path)
    con.executemany("INSERT INTO comments (id, entryDateTime, comment, commenter_name) VALUES (?, ?, ?, ?)",
                    [(f"note-{i}", "2026-12-01T10:00:00.000Z", f"{MARKER} {i} " + "x" * 300, "tester")
                     for i in range(notes)])
    con.execute("INSERT INTO events (id, camera, label, speed_calc) VALUES ('event-1', 'camera_1', 'car', 31.5)")
    con.commit()
    con.close()
    assert user_version(db_path) == 16
    return db_path


def test_the_drop_removes_the_table_and_nothing_else(tmp_path, capsys):
    db_path = at_version_16(tmp_path)
    events = query(db_path, "SELECT * FROM events")
    assert migrate("--db", db_path, "--backup-dir", tmp_path / "backup") == 0
    assert user_version(db_path) == LATEST_VERSION
    assert tables(db_path) == ALL_TABLES and "comments" not in ALL_TABLES
    assert query(db_path, "SELECT * FROM events") == events
    assert "DRIFT" not in capsys.readouterr().err
    assert migrate("--db", db_path, "--check") == 0


def test_the_copy_made_first_keeps_the_notes(tmp_path):
    db_path = at_version_16(tmp_path)
    assert migrate("--db", db_path, "--backup-dir", tmp_path / "backup") == 0
    [copy] = (tmp_path / "backup").iterdir()
    assert copy.name.startswith("tmdb-v16-") and copy.suffix == ".sqlite"
    assert query(copy, "SELECT id FROM comments ORDER BY id") == [("note-0",), ("note-1",), ("note-2",)]


def test_the_notes_text_is_not_left_in_the_file(tmp_path):
    """With secure_delete off on the connection, only the migration's own line overwrites the dropped rows."""
    db_path = at_version_16(tmp_path, notes=60)
    assert MARKER.encode() in db_path.read_bytes()
    con = sqlite3.connect(db_path, isolation_level=None)
    try:
        con.execute("PRAGMA secure_delete = OFF")
        con.executescript(f"BEGIN IMMEDIATE;\n{MIGRATION.read_text()}\n;\nCOMMIT;")
    finally:
        con.close()
    assert "comments" not in tables(db_path)
    assert MARKER.encode() not in db_path.read_bytes()


def test_a_database_without_the_table_moves_on(tmp_path, capsys):
    db_path = at_version_16(tmp_path)
    con = sqlite3.connect(db_path)
    con.execute("DROP TABLE comments")
    con.commit()
    con.close()
    assert migrate("--db", db_path, "--backup-dir", tmp_path / "backup") == 0
    assert user_version(db_path) == LATEST_VERSION
    assert "ERROR" not in capsys.readouterr().err
