"""tm-control's own database (users, claim state, EULA record, jobs, audit), versioned by numbered migrations.

The device's StateDirectory holds it as state.sqlite. MIGRATIONS[0] is migration 1; PRAGMA user_version records
how many have been applied. Never edit a migration that has shipped; append a new one.
"""

import sqlite3
from pathlib import Path


def _centre(column: str) -> str:
    """SQL for the heading at the centre of an old bearing in `column`: one of the eight compass points, after trimming
    and lower-casing, gives its index times 45; anything else gives NULL."""
    points = ("n", "ne", "e", "se", "s", "sw", "w", "nw")
    whens = " ".join(f"WHEN '{point}' THEN {index * 45}" for index, point in enumerate(points))
    return f"CASE lower(trim({column}, ' ' || char(9, 10, 11, 12, 13))) {whens} END"


MIGRATIONS = [
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,  -- never reused: an old cookie or audit row never names a new user
        username TEXT NOT NULL UNIQUE COLLATE NOCASE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('admin', 'viewer')),
        session_epoch INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    );
    -- setup_code_hash, claimed_at
    CREATE TABLE device (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE eula_acceptances (
        id INTEGER PRIMARY KEY,
        version TEXT NOT NULL,
        accepted_at TEXT NOT NULL,
        user_id INTEGER REFERENCES users(id) ON DELETE SET NULL  -- kept as device history when the user goes
    );
    CREATE TABLE jobs (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        requested_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
        requested_at TEXT NOT NULL,
        finished_at TEXT,
        status TEXT NOT NULL
    );
    CREATE TABLE audit (id INTEGER PRIMARY KEY, at TEXT NOT NULL, user_id INTEGER, action TEXT NOT NULL, detail TEXT);
    """,
    # Which run of a job's unit is the job's own (core/jobs.py): the unit's InvocationID when the job was requested,
    # and its run's InvocationID once seen.
    """
    ALTER TABLE jobs ADD COLUMN prior_invocation TEXT;
    ALTER TABLE jobs ADD COLUMN invocation TEXT;
    """,
    # The unit's places (design section 5): the exact history of where it stood and which way its sensors faced.
    # map_mode, map_block_ref and map_side are created for the map feature and not written yet.
    """
    CREATE TABLE surveys (
        id TEXT PRIMARY KEY,  -- '<8 hex>-si'
        description TEXT,  -- private; never leaves the device
        lat REAL, lon REAL,  -- exact, at most 5 decimal places; NULL for no location
        status TEXT NOT NULL CHECK (status IN ('planned', 'in_use', 'used')),
        source TEXT NOT NULL,  -- 'ui' | 'csv' | 'default' | 'imported_config' | 'imported_backup'
        map_mode TEXT CHECK (map_mode IN ('block', 'rounded_point')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        created_by INTEGER REFERENCES users(id) ON DELETE SET NULL
    );
    CREATE TABLE survey_bearings (
        survey_id TEXT NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
        sensor_type TEXT NOT NULL,
        sensor_name TEXT NOT NULL,
        bearing TEXT NOT NULL,
        map_block_ref TEXT,
        map_side TEXT CHECK (map_side IN ('left', 'right', 'both')),
        PRIMARY KEY (survey_id, sensor_type, sensor_name)
    );
    CREATE TABLE survey_corrections (
        id INTEGER PRIMARY KEY,
        survey_id TEXT NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
        deployment_id TEXT,
        field TEXT NOT NULL CHECK (field IN ('location', 'bearing')),
        old_value TEXT,  -- 'lat,lon' (NULL for no location) or a bearing
        new_value TEXT,
        reason TEXT,
        source TEXT NOT NULL,  -- 'ui' | 'config'
        at TEXT NOT NULL,
        user_id INTEGER REFERENCES users(id) ON DELETE SET NULL
    );
    CREATE INDEX survey_corrections_survey ON survey_corrections (survey_id);
    """,
    # What the owner agreed to share, one row per change (design: the Sharing page). The latest row per target and
    # consent is the answer; older rows are the history. A deleted user leaves the row with no user.
    """
    CREATE TABLE sharing_consents (
        id INTEGER PRIMARY KEY,
        target TEXT NOT NULL,  -- 'maintainer' | 'own:<host>'
        consent TEXT NOT NULL CHECK (consent IN ('share_data', 'exact_location', 'public_map')),
        granted INTEGER NOT NULL CHECK (granted IN (0, 1)),
        notice_version TEXT NOT NULL,  -- the notice's version, 'own-server', or 'pre-consent'
        at TEXT NOT NULL,
        user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
        note TEXT
    );
    """,
    # Each sensor's heading in whole degrees from true north in place of its eight-point bearing (issue #357). Both
    # tables are rebuilt: survey_corrections.field's CHECK names the old field. A bearing becomes its point's centre,
    # anything else NULL, and each place keeps its sensors' order.
    f"""
    CREATE TABLE survey_sensors (
        survey_id TEXT NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
        sensor_type TEXT NOT NULL,
        sensor_name TEXT NOT NULL,
        heading_deg INTEGER CHECK (heading_deg BETWEEN 0 AND 359),  -- NULL for none
        map_block_ref TEXT,
        map_side TEXT CHECK (map_side IN ('left', 'right', 'both')),
        PRIMARY KEY (survey_id, sensor_type, sensor_name)
    );
    INSERT INTO survey_sensors (survey_id, sensor_type, sensor_name, heading_deg, map_block_ref, map_side)
        SELECT survey_id, sensor_type, sensor_name, {_centre("bearing")}, map_block_ref, map_side
        FROM survey_bearings ORDER BY rowid;
    DROP TABLE survey_bearings;
    CREATE TABLE survey_corrections_new (
        id INTEGER PRIMARY KEY,
        survey_id TEXT NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
        deployment_id TEXT,
        field TEXT NOT NULL CHECK (field IN ('location', 'heading_deg')),
        old_value TEXT,  -- 'lat,lon' (NULL for no location) or a heading in degrees (NULL for none)
        new_value TEXT,
        reason TEXT,
        source TEXT NOT NULL,  -- 'ui' | 'config'
        at TEXT NOT NULL,
        user_id INTEGER REFERENCES users(id) ON DELETE SET NULL
    );
    INSERT INTO survey_corrections_new
        (id, survey_id, deployment_id, field, old_value, new_value, reason, source, at, user_id)
        SELECT id, survey_id, deployment_id,
               CASE field WHEN 'bearing' THEN 'heading_deg' ELSE field END,
               CASE field WHEN 'bearing' THEN CAST({_centre("old_value")} AS TEXT) ELSE old_value END,
               CASE field WHEN 'bearing' THEN CAST({_centre("new_value")} AS TEXT) ELSE new_value END,
               reason, source, at, user_id
        FROM survey_corrections;
    DROP TABLE survey_corrections;
    ALTER TABLE survey_corrections_new RENAME TO survey_corrections;
    CREATE INDEX survey_corrections_survey ON survey_corrections (survey_id);
    """,
    # How each sensor is mounted at a place, beside its heading (issue #357): tilt below level, height above the road,
    # distance along the ground to the centre of the view, which of tilt and distance was measured (the other is worked
    # out), and the usual mount the values were started from. All NULL until the Mounting form saves them.
    """
    ALTER TABLE survey_sensors ADD COLUMN pitch_deg REAL;
    ALTER TABLE survey_sensors ADD COLUMN height_m REAL;
    ALTER TABLE survey_sensors ADD COLUMN view_distance_m REAL;
    ALTER TABLE survey_sensors ADD COLUMN measured TEXT CHECK (measured IN ('pitch', 'distance'));
    ALTER TABLE survey_sensors ADD COLUMN mount TEXT;
    """,
    # Whether a sensor's other four wait to be confirmed (issue #357): a move to a place used before records none of
    # them, and offers them until a save writes that sensor. Every row from before holds what config.yml has, so it
    # stays confirmed.
    """
    ALTER TABLE survey_sensors ADD COLUMN unconfirmed INTEGER NOT NULL DEFAULT 0 CHECK (unconfirmed IN (0, 1));
    """,
    # The place's time zone (issue #370): an IANA name the device lists, as picked, or NULL for none. Every place from
    # before has none until an admin sets one.
    """
    ALTER TABLE surveys ADD COLUMN timezone TEXT;
    """,
    # The reference pictures an admin keeps on the device (issue #387), one row per picture. Its two frames are files
    # beside this database, in pictures/<id>/ (modules/pictures/store.py); the row holds what the data file needs. The
    # place's point is never stored here: a download reads it from the place as it is then.
    """
    CREATE TABLE pictures (
        id TEXT PRIMARY KEY,  -- 16 hex; also the directory's name
        survey_id TEXT NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
        camera TEXT NOT NULL,  -- the sensors.cameras key
        reason TEXT NOT NULL CHECK (reason IN ('deployed', 'opted_in', 'mounting', 'setup', 'daylight', 'manual')),
        mark TEXT NOT NULL CHECK (mark IN ('clear', 'person', 'unchecked')),
        after_restart INTEGER NOT NULL DEFAULT 0 CHECK (after_restart IN (0, 1)),
        boot_id TEXT NOT NULL,
        clean_at REAL NOT NULL,  -- Unix seconds
        zones_at REAL NOT NULL,
        clean_bytes INTEGER NOT NULL,
        zones_bytes INTEGER NOT NULL,
        facts TEXT NOT NULL,  -- JSON: what the data file needs
        kept_by INTEGER REFERENCES users(id) ON DELETE SET NULL
    );
    CREATE INDEX pictures_survey ON pictures (survey_id, clean_at);
    """,
    # The radar's aim beside how it is mounted (issue #380): the angle into the road, the street's facts and the two
    # ticks, and the two cosine angles the place's last save wrote for the radar, typed or worked out (NULL for 0 and
    # 0), which a reset of config.yml gets back as they are; cosine_typed says whether a person typed them. Every row
    # from before holds none of them, and none of its angles are typed.
    """
    ALTER TABLE survey_sensors ADD COLUMN road_angle_deg REAL;
    ALTER TABLE survey_sensors ADD COLUMN lane_distance_m REAL;
    ALTER TABLE survey_sensors ADD COLUMN lane_width_m REAL;
    ALTER TABLE survey_sensors ADD COLUMN lanes_toward INTEGER;
    ALTER TABLE survey_sensors ADD COLUMN lanes_away INTEGER;
    ALTER TABLE survey_sensors ADD COLUMN turn_lane INTEGER;
    ALTER TABLE survey_sensors ADD COLUMN toward_side TEXT CHECK (toward_side IN ('near', 'far'));
    ALTER TABLE survey_sensors ADD COLUMN intersection INTEGER;
    ALTER TABLE survey_sensors ADD COLUMN cosine_typed INTEGER NOT NULL DEFAULT 0 CHECK (cosine_typed IN (0, 1));
    ALTER TABLE survey_sensors ADD COLUMN cosine_inbound_deg REAL;
    ALTER TABLE survey_sensors ADD COLUMN cosine_outbound_deg REAL;
    """,
    # A place's choice to keep reference pictures the device takes on its own (issue #393), and the takes that wait,
    # one row per place and camera. Times are seconds on the boot clock, so a row belongs to one power-on: boot_id names
    # it, and a row from another is dropped at start. pictures_boot_id is the power-on of the last deploy, opt-in, or
    # mounting save here.
    """
    ALTER TABLE surveys ADD COLUMN keep_pictures INTEGER NOT NULL DEFAULT 0 CHECK (keep_pictures IN (0, 1));
    ALTER TABLE surveys ADD COLUMN pictures_boot_id TEXT;  -- the power-on of the last deploy, opt-in, or mounting save here
    CREATE TABLE picture_takes (
        survey_id TEXT NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
        camera TEXT NOT NULL,
        reason TEXT NOT NULL CHECK (reason IN ('deployed', 'opted_in', 'mounting', 'setup', 'daylight')),
        boot_id TEXT NOT NULL,
        due REAL NOT NULL,  -- seconds on the boot clock: the next look
        person_since REAL,  -- boot clock: the first try that saw a person
        failing_since REAL,  -- boot clock: the first try in a row that gave no pictures
        replaces TEXT REFERENCES pictures(id) ON DELETE CASCADE,  -- a daylight round's picture
        window_day TEXT,  -- a daylight round's window, as the local date, once it has begun
        gave_up INTEGER NOT NULL DEFAULT 0 CHECK (gave_up IN (0, 1)),
        PRIMARY KEY (survey_id, camera)
    );
    """,
    # What became of each update the Software update page started or watched (issue #392): one row a run, kept to the
    # newest fifty. Ids, versions, commit ids, codes, times, and the restore point's folder name; no path, no log text,
    # nothing typed. `refused` is a start the job turned away, so it has a target and a reason and no run.
    """
    CREATE TABLE update_runs (
        run_id TEXT PRIMARY KEY,
        channel TEXT, from_version TEXT, from_commit TEXT, to_version TEXT, to_commit TEXT, to_tag TEXT,
        status TEXT NOT NULL CHECK (status IN ('ok', 'failed', 'interrupted', 'cut_off', 'refused')),
        reason TEXT, stage TEXT, started_at TEXT, ended_at TEXT,
        restore_point TEXT,  -- the folder's name
        recorded_at TEXT NOT NULL
    );
    """,
    # The street's lanes and side take the radar's words (issue #380): inbound is traffic coming toward the unit (the
    # radar's ^/+), outbound traffic going away from it (^/-). Each column keeps its values, and the side's CHECK
    # follows it.
    """
    ALTER TABLE survey_sensors RENAME COLUMN lanes_toward TO lanes_inbound;
    ALTER TABLE survey_sensors RENAME COLUMN lanes_away TO lanes_outbound;
    ALTER TABLE survey_sensors RENAME COLUMN toward_side TO inbound_side;
    """,
    # The location a server receives, as a level (map-area PR 2a). A `location` row holds the choice: `level` is none,
    # approximate, or exact, and `size` is the area's width in the square's units, for approximate only (1, 2, 4, 8, or
    # 32); every other consent has both NULL. The old `exact_location` rows stay as history, and are read only for a
    # server with no `location` row. The table is rebuilt for the wider CHECKs, every row copied with its id. The
    # `database_precision` device row was written once and never read.
    """
    CREATE TABLE sharing_consents_new (
        id INTEGER PRIMARY KEY,
        target TEXT NOT NULL,  -- 'maintainer' | 'own:<host>'
        consent TEXT NOT NULL CHECK (consent IN ('share_data', 'exact_location', 'public_map', 'location')),
        granted INTEGER NOT NULL CHECK (granted IN (0, 1)),
        notice_version TEXT NOT NULL,  -- the notice's version, 'own-server', or 'pre-consent'
        at TEXT NOT NULL,
        user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
        note TEXT,
        level TEXT CHECK (level IN ('none', 'approximate', 'exact')),  -- a `location` row's, else NULL
        size INTEGER CHECK (size IN (1, 2, 4, 8, 32)),  -- an approximate level's area, else NULL
        CHECK ((consent = 'location') = (level IS NOT NULL)),
        CHECK ((size IS NOT NULL) = (level IS 'approximate'))
    );
    INSERT INTO sharing_consents_new (id, target, consent, granted, notice_version, at, user_id, note)
        SELECT id, target, consent, granted, notice_version, at, user_id, note FROM sharing_consents ORDER BY id;
    DROP TABLE sharing_consents;
    ALTER TABLE sharing_consents_new RENAME TO sharing_consents;
    DELETE FROM device WHERE key = 'database_precision';
    """,
    # What a place shows on the public map (map-area PR 2c). map_display is off, area, or exact (NULL for none chosen),
    # and map_size is the area's width in the square's units: the area shown for `area`, the area the map shows when no
    # block can be for `exact`, and kept for `off`. A place has both or neither. map_mode, map_block_ref and
    # map_side were created with the places and nothing ever wrote them, so they go; every row is kept.
    """
    ALTER TABLE surveys DROP COLUMN map_mode;
    ALTER TABLE survey_sensors DROP COLUMN map_block_ref;
    ALTER TABLE survey_sensors DROP COLUMN map_side;
    ALTER TABLE surveys ADD COLUMN map_display TEXT CHECK (map_display IN ('off', 'area', 'exact'));
    ALTER TABLE surveys ADD COLUMN map_size INTEGER
        CHECK (map_size IN (1, 2, 4, 8, 32) AND (map_size IS NULL) = (map_display IS NULL));
    """,
    # A note of each camera's four zones (checklist PR 1): a hash of the zones as they were when the place was set up,
    # when it was noted, whether it waits to be taken again (due), and whether an administrator said the zones fit.
    # By the camera's config.yml key; no zone's name, no coordinate.
    """
    CREATE TABLE zone_notes (
        camera TEXT PRIMARY KEY,
        zones_hash TEXT NOT NULL,
        noted_at TEXT NOT NULL,
        due INTEGER NOT NULL DEFAULT 0 CHECK (due IN (0, 1)),
        fits INTEGER NOT NULL DEFAULT 0 CHECK (fits IN (0, 1))
    );
    """,
]


def _statements(script):
    """Split a migration into single statements, so they can all run inside one transaction."""
    *pieces, rest = script.split(";")
    statement = ""
    for piece in pieces:
        statement += piece + ";"
        if sqlite3.complete_statement(statement):  # a ; inside a string or trigger body doesn't end it
            yield statement
            statement = ""
    if (statement + rest).strip():
        yield statement + rest  # an unterminated statement: let SQLite report it


class State:
    def __init__(self, path: Path):
        self.path = Path(path)

    def connect(self) -> sqlite3.Connection:
        """A new connection. It may move between threads (FastAPI runs a dependency and its endpoint in
        different worker threads), but two threads must never use it at once."""
        con = sqlite3.connect(self.path, timeout=5, check_same_thread=False)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout = 5000")
        con.execute("PRAGMA journal_mode = WAL")
        con.execute("PRAGMA foreign_keys = ON")
        return con

    def version(self) -> int:
        con = self.connect()
        try:
            return con.execute("PRAGMA user_version").fetchone()[0]
        finally:
            con.close()

    def migrate(self) -> int:
        """Apply the pending migrations, each with its user_version in one transaction; return the new version.

        A database newer than this code (after a downgrade) is left as it is.
        """
        con = self.connect()
        con.isolation_level = None  # transactions are explicit below
        try:
            while True:
                con.execute("BEGIN IMMEDIATE")  # take the write lock before reading the version
                try:
                    version = con.execute("PRAGMA user_version").fetchone()[0]
                    if version >= len(MIGRATIONS):
                        con.execute("COMMIT")
                        return version
                    for statement in _statements(MIGRATIONS[version]):
                        con.execute(statement)
                    con.execute(f"PRAGMA user_version = {version + 1}")
                    con.execute("COMMIT")
                except BaseException:
                    con.execute("ROLLBACK")
                    raise
        finally:
            con.close()
