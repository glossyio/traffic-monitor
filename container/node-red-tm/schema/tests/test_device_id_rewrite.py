"""tmdb_device_id.py puts the device id in place of the Raspberry Pi's serial number in deployment rows that still hold
it, at every start of Node-RED. Made-up serials and a placeholder token only; nothing from the env file may be printed."""

import os
import sqlite3
import subprocess
import sys

import pytest

from helpers import SCHEMA_DIR, migrate, query

import tmdb_device_id  # noqa: E402  (helpers puts the schema folder on the path)

SCRIPT = SCHEMA_DIR / "tmdb_device_id.py"
SERIAL = "1000000089abcdef"
OTHER_SERIAL = "2000000089abcdef"
DEVICE_ID = "tm-1abebab24d3db63d"
TOKEN = "tb-placeholder-0001"
PREFIX = "tmdb-device-id: "
NOTHING_FOR_THE_ENV = "nothing to do: no env file"
NOT_SET = "nothing to do: TM_RPI_SN is not set"
NOT_AN_ID = "nothing to do: TM_DEVICE_ID is not a device id"
THE_SAME = "nothing to do: TM_RPI_SN and TM_DEVICE_ID are the same"
NO_DATABASE = "nothing to do: no database yet"
NO_ROW = "no deployment row holds the serial number"

# id, end, deviceName: the serial (open), the serial (ended), undefined, NULL, another device's serial, the id
ROWS = [("0-d", None, SERIAL), ("1-d", 2000.0, SERIAL), ("2-d", None, "undefined"), ("3-d", None, None),
        ("4-d", None, OTHER_SERIAL), ("5-d", None, DEVICE_ID)]
ALL_COLUMNS = "SELECT * FROM deployment ORDER BY id"


def env_text(*lines):
    return "\n".join(["TM_VERSION=0.0.0", f"TM_THINGSBOARD_ACCESS_TOKEN={TOKEN}", *lines]) + "\n"


GOOD_ENV = env_text(f"TM_RPI_SN={SERIAL}", f"TM_DEVICE_ID={DEVICE_ID}")


def fill(db_path):
    """A migrated database at db_path holding ROWS."""
    assert migrate("--db", db_path) == 0
    con = sqlite3.connect(db_path)
    for number, (row_id, end, device_name) in enumerate(ROWS):
        con.execute("INSERT INTO deployment (id, entryStartDateTime, entryEndDateTime, lat, lon, sensorType,"
                    " sensorName, deviceName, survey_id, location_precision, heading_deg, timezone)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (row_id, 1000.0 + number, end, 45.52, -122.69, "radars", "TM_RADAR_SERIAL_PORT_00",
                     device_name, "ab12cd34-si", 2, 90, "America/New_York"))
    con.commit()
    con.close()


@pytest.fixture
def database(db_path, capsys):
    fill(db_path)
    capsys.readouterr()  # the runner's own lines
    return db_path


def run(capsys, db, env_path):
    code = tmdb_device_id.main(["--db", str(db), "--env", str(env_path)])
    out = capsys.readouterr()
    return code, out.out, out.err


def write_env(tmp_path, text):
    path = tmp_path / "node-red-tm.env"
    path.write_text(text)
    return path


def other_columns(db):
    con = sqlite3.connect(db)
    try:
        cursor = con.execute(ALL_COLUMNS)
        names = [description[0] for description in cursor.description]
        keep = [i for i, name in enumerate(names) if name != "deviceName"]
        return [tuple(row[i] for i in keep) for row in cursor.fetchall()]
    finally:
        con.close()


def device_names(db):
    return dict(query(db, "SELECT id, deviceName FROM deployment ORDER BY id"))


def test_rows_with_this_devices_serial_get_the_id(tmp_path, capsys, database):
    before = other_columns(database)
    code, out, err = run(capsys, database, write_env(tmp_path, GOOD_ENV))
    assert code == 0
    assert out == ""
    assert err == f"{PREFIX}replaced the serial number in 2 deployment rows\n"
    assert device_names(database) == {"0-d": DEVICE_ID, "1-d": DEVICE_ID, "2-d": "undefined", "3-d": None,
                                      "4-d": OTHER_SERIAL, "5-d": DEVICE_ID}
    assert other_columns(database) == before


def test_a_second_run_writes_nothing(tmp_path, capsys, database):
    env = write_env(tmp_path, GOOD_ENV)
    assert run(capsys, database, env)[0] == 0
    before = database.read_bytes()
    code, _, err = run(capsys, database, env)
    assert code == 0
    assert err == f"{PREFIX}{NO_ROW}\n"
    assert database.read_bytes() == before


UNUSABLE = {
    "no env file": (None, NOTHING_FOR_THE_ENV),
    "no TM_DEVICE_ID line": (env_text(f"TM_RPI_SN={SERIAL}"), NOT_AN_ID),
    "an empty TM_DEVICE_ID": (env_text(f"TM_RPI_SN={SERIAL}", "TM_DEVICE_ID="), NOT_AN_ID),
    "upper-case hex": (env_text(f"TM_RPI_SN={SERIAL}", "TM_DEVICE_ID=tm-1ABEBAB24D3DB63D"), NOT_AN_ID),
    "15 characters": (env_text(f"TM_RPI_SN={SERIAL}", "TM_DEVICE_ID=tm-1abebab24d3db63"), NOT_AN_ID),
    "no tm- prefix": (env_text(f"TM_RPI_SN={SERIAL}", "TM_DEVICE_ID=1abebab24d3db63d"), NOT_AN_ID),
    "not an id": (env_text(f"TM_RPI_SN={SERIAL}", "TM_DEVICE_ID=not-an-id"), NOT_AN_ID),
    "no TM_RPI_SN line": (env_text(f"TM_DEVICE_ID={DEVICE_ID}"), NOT_SET),
    "an empty TM_RPI_SN": (env_text("TM_RPI_SN=", f"TM_DEVICE_ID={DEVICE_ID}"), NOT_SET),
    "the same value twice": (env_text(f"TM_RPI_SN={DEVICE_ID}", f"TM_DEVICE_ID={DEVICE_ID}"), THE_SAME),
}


@pytest.mark.parametrize("case", list(UNUSABLE))
def test_nothing_changes_without_two_usable_values(tmp_path, capsys, database, case):
    text, line = UNUSABLE[case]
    env = tmp_path / "node-red-tm.env" if text is None else write_env(tmp_path, text)
    before = database.read_bytes()
    code, out, err = run(capsys, database, env)
    assert code == 0
    assert (out, err) == ("", f"{PREFIX}{line}\n")
    assert database.read_bytes() == before


def test_only_the_two_keys_are_read(tmp_path, capsys, database):
    text = env_text(f"#TM_RPI_SN={OTHER_SERIAL}", f"XTM_RPI_SN={OTHER_SERIAL}", f"TM_RPI_SN_OLD={OTHER_SERIAL}",
                    f"TM_RPI_SN={SERIAL}", "TM_DEVICE_ID=tm-0000000000000000", f"TM_DEVICE_ID={DEVICE_ID}")
    code, _, err = run(capsys, database, write_env(tmp_path, text))
    assert code == 0
    assert err == f"{PREFIX}replaced the serial number in 2 deployment rows\n"
    names = device_names(database)
    assert names["0-d"] == names["1-d"] == DEVICE_ID
    assert names["4-d"] == OTHER_SERIAL


def test_a_missing_database_is_not_created(tmp_path, capsys, db_path):
    code, _, err = run(capsys, db_path, write_env(tmp_path, GOOD_ENV))
    assert code == 0
    assert err == f"{PREFIX}{NO_DATABASE}\n"
    assert not db_path.exists()


def test_a_database_without_the_table_fails_quietly(tmp_path, capsys, db_path):
    sqlite3.connect(db_path).close()
    code, out, err = run(capsys, db_path, write_env(tmp_path, GOOD_ENV))
    assert code == 1
    assert (out, err) == ("", f"{PREFIX}ERROR: OperationalError\n")


UNREADABLE = "ERROR: PermissionError"


def test_an_unreadable_database_folder_fails_quietly(tmp_path, capsys, database):
    if os.geteuid() == 0:
        pytest.skip("root reads a folder whatever its mode")
    env = write_env(tmp_path, GOOD_ENV)
    folder = database.parent
    folder.chmod(0o000)
    try:
        code, out, err = run(capsys, database, env)
    finally:
        folder.chmod(0o755)
    assert code == 1
    assert (out, err) == ("", f"{PREFIX}{UNREADABLE}\n")


def test_a_path_with_address_characters_is_converted(tmp_path, capsys):
    folder = tmp_path / "a#b?c%41"
    folder.mkdir()
    db = folder / "tmdb.sqlite"
    fill(db)
    env = write_env(tmp_path, GOOD_ENV)
    capsys.readouterr()
    before = sorted(path.relative_to(tmp_path) for path in tmp_path.rglob("*"))
    code, out, err = run(capsys, db, env)
    assert code == 0
    assert (out, err) == ("", f"{PREFIX}replaced the serial number in 2 deployment rows\n")
    names = device_names(db)
    assert names["0-d"] == names["1-d"] == DEVICE_ID
    assert names["4-d"] == OTHER_SERIAL
    assert sorted(path.relative_to(tmp_path) for path in tmp_path.rglob("*")) == before


def test_no_value_from_the_env_file_is_printed(tmp_path, capsys, db_path):
    printed = []
    assert migrate("--db", db_path) == 0
    capsys.readouterr()
    for text, _ in [(GOOD_ENV, None), (GOOD_ENV, None), *UNUSABLE.values()]:
        env = tmp_path / "missing.env" if text is None else write_env(tmp_path, text)
        printed.append(run(capsys, db_path, env))
    missing = tmp_path / "missing" / "tmdb.sqlite"
    printed.append(run(capsys, missing, write_env(tmp_path, GOOD_ENV)))
    empty = tmp_path / "empty.sqlite"
    sqlite3.connect(empty).close()
    printed.append(run(capsys, empty, write_env(tmp_path, GOOD_ENV)))
    closed = tmp_path / "closed"
    closed.mkdir()
    sqlite3.connect(closed / "tmdb.sqlite").close()
    closed.chmod(0o000)
    try:
        printed.append(run(capsys, closed / "tmdb.sqlite", write_env(tmp_path, GOOD_ENV)))
    finally:
        closed.chmod(0o755)
    for _, out, err in printed:
        for value in (SERIAL, DEVICE_ID[3:], TOKEN):
            assert value not in out and value not in err


def test_it_runs_with_the_system_python_alone():
    result = subprocess.run([sys.executable, "-I", str(SCRIPT), "--help"], capture_output=True, text=True,
                            timeout=30)
    assert result.returncode == 0
