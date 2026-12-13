# tmdb schema

The schema of the Traffic Monitor database (`tmdb.sqlite`) lives here as numbered SQL migrations. `tmdb_migrate.py` applies the ones a database doesn't have yet and records the version in SQLite's `PRAGMA user_version`. Node-RED reads and writes the tables but doesn't create them.

| Path | Purpose |
|---|---|
| `migrations/NNNN_name.sql` | One schema change per file, applied in order |
| `schema.sql` | The full current schema, generated from the migrations. Read this to see the data model. |
| `tmdb_migrate.py` | The runner. Standard library only, Python 3.11+ |
| `tmdb_device_id.py` | Puts the device ID in place of the Raspberry Pi's serial number in deployment rows that still hold it. Standard library only, Python 3.11+ |
| `tests/` | pytest suite that runs off-device with synthetic data |

## Changing the schema

Work on a branch from `dev`. Ship the migration in the same PR as the flow changes that use it, because a device applies the migration on the same restart that loads the new flows.

1. **Plan the change.** Prefer additive changes (see the rules below). On devices you can reach, check for drift first:

   ```bash
   sudo journalctl -u node-red-tm.service -b | grep 'tmdb-migrate: DRIFT'
   ```

2. **Write the migration** as `migrations/NNNN_short_name.sql`, using the next number.
3. **Regenerate `schema.sql`:**

   ```bash
   python3 container/node-red-tm/schema/tmdb_migrate.py --dump-schema > container/node-red-tm/schema/schema.sql
   ```

4. **Update the flows and docs.** Change the nodes that write or read the new table or column, usually a prepared `INSERT` and the function node that builds its `$params`. Update the table docs in `docs/data-and-payloads/`.
5. **Run the tests** (see [Running the tests](#running-the-tests)).
   - They don't see SQL that function nodes build in JavaScript, so check those queries on the Pi.
   - If the migration transforms data, as a table rebuild or backfill does, add a test that migrates a synthetic database from the previous version and checks the rows.
6. **Test the upgrade on a Pi** (see [Testing on a Pi](#testing-on-a-pi)).
7. **Open the PR to `dev`.** In the template's Testing section, include:
   - the `tmdb-migrate` log lines and the `--check` result from the Pi
   - how long a heavy migration took
   - whether the change is additive or destructive; a destructive change also needs a line in the release notes

Rules for migrations:

- **Never edit, renumber, or delete a merged migration.** Devices may already have applied it. Fix mistakes with a new migration.
- **Leave out `BEGIN`, `COMMIT`, and `PRAGMA user_version`.** The runner wraps each file in a transaction and sets the version, so a failing file leaves nothing behind. It refuses a file that has them, or `VACUUM`. That check also rejects a trigger's `END`, so a migration that needs a trigger must extend it.
- **Prefer additive changes:** new tables, `ALTER TABLE ... ADD COLUMN`, `CREATE INDEX IF NOT EXISTS`. Dropping a column and retyping one need a note in the release notes. Drop a plain column with `ALTER TABLE ... DROP COLUMN`, which is the case when the column is not a key, is not indexed, and is not named by a view, a trigger, or a constraint. Keep SQLite's [table rebuild procedure](https://www.sqlite.org/lang_altertable.html#otheralter) for the rest, including retyping a column. Prefer `DROP COLUMN` where it applies, because a rebuild from a fixed column list would also drop whatever else a drifted table holds.
- **Rename a column only for a name no release has had.** Use `ALTER TABLE ... RENAME COLUMN`, which is the case when no view or trigger names the column (SQLite 3.25 added it, and the runner's floor is 3.40). A rename counts as a destructive change for the PR text and the release notes, because whatever reads the database by the old name, a query, a dashboard, or an export, stops working. `0015` is the example: it renamed three `deployment` columns that only a development build had.
- **Drop a table** in the PR that removes every node that reads or writes it, and start the file with `PRAGMA secure_delete = ON;`. Without it the dropped rows' text can stay in the file's free pages, depending on how SQLite was built. A drop is a destructive change for the PR text and the release notes. `0017` is the example: it dropped `comments`.
- **A file that needs a column** starts with the exact line `-- tmdb-migrate: needs-column <table>.<column>`. The runner applies the file only to a database whose table has that column. Otherwise it logs `tmdb-migrate: <file>: skipped, <table> has no column <column>`, sets the version, and goes on. SQLite has no "if the column exists", so this is how a file that changes or drops a column stays safe on an older table shape. Put the part that every shape needs in a file of its own: `0008` adds `heading_deg` to every `deployment` table, and `0009` and `0010`, which start with this line, fill it from `bearing` and drop `bearing`. Put a drop in a file of its own, after the file that converts the data, so that a drop that fails leaves the data converted, and write a conversion so that running it on rows that already have the new value changes nothing (`0009` fills only the rows whose `heading_deg` is NULL). The line must be the file's first, above any header comment. A file with a line like it anywhere else, or with a first line that starts like it (`-- tmdb-migrate:`) and isn't this exact form, is refused, as a file with `BEGIN` is. A byte order mark before it is ignored.
- **Check drift reports before relying on a column.** Some devices have older table shapes. A migration that assumes the current shape fails there, and those devices keep running at the previous version. For example, a `deployment` table in the legacy shape (`entryDateTime`, `orientation`, `address`, no `bearing`) is reported as drift. Migrations `0002` and `0008` still apply to it, and `0009` and `0010` are skipped because the table has no `bearing`.
- **Views:** `events_with_setup` (from `0007`) is the first view in tmdb. It names every column of the three setup tables (`setup_device`, `setup_camera` and, from `0013`, `setup_radar`), so a later migration that adds a column to any of them must drop and recreate the view to show it. A column added to `events` shows up in the view without that, but SQLite refuses to drop or rename an `events` column while the view names it, so a migration that does that drops the view first and recreates it.
- **Keep migrations fast.** Node-RED is down while they run, and so is its MQTT broker, which Frigate publishes to. Events in that window are lost. Time anything that touches the large `radar_*` tables against a copy of a big database first.
- **Use SQL that SQLite 3.40 supports.** That's the oldest SQLite the runner may meet on a device.

## Running the tests

From the repo root, in the dev venv:

```bash
python3 -m venv .venv                                                           # once, with the next two lines
.venv/bin/pip install --require-hashes -r tm-control/backend/requirements.lock
.venv/bin/pip install -r script/requirements-dev
.venv/bin/python -m pytest container/node-red-tm/schema/tests
```

The tests check:

- the runner: versioning, rollback, backups, drift, and `--check`
- that every static SQL statement in `flows.json` compiles against the migrated schema
- that `schema.sql` matches the migrations

They use synthetic data only. Never add a copy of a device's database.

## On the device

`tmsetup.sh -t node-red-tm` copies `tmdb_migrate.py`, `tmdb_device_id.py`, `migrations/`, `schema.sql`, and this README to `{{ tmsetup_codedir }}/node-red-tm/schema/` and overwrites them on every run. It also deletes files in `migrations/` that aren't in the repo, such as one left from a test.

- `node-red-tm.service` runs the script as `ExecStartPre`, as the code owner, so the tables are current before any flow runs.
- If a migration fails, it's rolled back, and Node-RED starts anyway on the previous version.
- The runner is stopped after 25 minutes, before the service's 30-minute start timeout, so Node-RED still starts. An unfinished migration is rolled back, and the next start tries again.
- After the migrations, `node-red-tm.service` runs `tmdb_device_id.py` the same way, at every start. It reads `TM_RPI_SN` and `TM_DEVICE_ID` from `node-red-tm.env`, changes only `deployment.deviceName`, and logs how many rows it changed. If it fails, Node-RED starts anyway.
- Node-RED reports the database's `user_version` as `schema_version` at its internal `/tm-internal/status`. tm-control's Status page compares it with the newest migration in the install's `migrations/`: behind is an error that tells the operator to run `sudo journalctl -u node-red-tm | grep tmdb-migrate` (or read the diagnostics), and newer is a warning.
- Deploying from the Node-RED editor doesn't restart the service, so it doesn't apply migrations. See "Database schema" in `docs/development/dev-environment.md`.

Read the runner's output:

```bash
sudo journalctl -u node-red-tm.service -b | grep tmdb-migrate
```

Check a database without changing it (default code owner and install directory shown):

```bash
sudo runuser -u tmadmin -- python3 /opt/traffic-monitor/node-red-tm/schema/tmdb_migrate.py \
    --db /opt/traffic-monitor/node-red-tm/db/tmdb.sqlite --check
```

## Testing on a Pi

Use a test Pi, not a field device. It should run the current `dev` with a database that has data, so you test the upgrade from the previous version. It shouldn't have an active Node-RED project, or Node-RED loads the project's flows instead of the deployed ones. The paths below use the default install directory.

1. Run the `--check` command from [On the device](#on-the-device). Expect `up to date at version <N-1>` and exit code 0.
2. In the Pi's clone of the repo, check out your branch: `git fetch && git switch <branch>`.
3. If the migration is heavy, such as an index or table rebuild on a `radar_*` table, time it on a copy of the database. The time includes the backup the device makes first, and it must stay well under the runner's 25-minute limit. Put the copy on the SD card, because `/tmp` may be in RAM:

   ```bash
   mkdir -p ~/tmdb-timing
   sudo systemctl stop node-red-tm.service
   sudo cp /opt/traffic-monitor/node-red-tm/db/tmdb.sqlite ~/tmdb-timing/
   sudo systemctl start node-red-tm.service
   sudo chown -R "$USER": ~/tmdb-timing
   time python3 container/node-red-tm/schema/tmdb_migrate.py \
       --db ~/tmdb-timing/tmdb.sqlite --backup-dir ~/tmdb-timing/backup
   rm -rf ~/tmdb-timing
   ```

4. Deploy with `bash script/tmsetup.sh -t node-red-tm`.
5. Read the runner's output (see [On the device](#on-the-device)).
   - Expect `backed up … tmdb-v<N-1>-….sqlite`, then `applied NNNN_short_name.sql`, then `migrated … from version <N-1> to <N>`, and no new `DRIFT` lines.
   - An `ERROR` line means the migration was rolled back and Node-RED is running on the previous schema.
6. Run `--check` again. Expect `up to date at version <N>` and exit code 0.
7. Check that data arrives.
   - In the Node-RED editor, click the `select latest 5 rows from <table>` inject on the table's tab and read the debug sidebar. New rows should fill the new column.
   - Also open the dashboards that read the table.
8. Restart with `sudo systemctl restart node-red-tm.service`. The log should say `up to date at version <N>`, and `db/backup/` should still hold just the one backup.
   - For `0002`, that backup is `tmdb-v<N>-<time>.sqlite`, where N is the version the device was on before. A unit upgrading from a release (0.7.1 or earlier) has `tmdb-v0-…`, because it adopts the baseline on the same start, and a unit that already ran a development build with the baseline has `tmdb-v1-…`. It is kept until the next schema change succeeds. It holds the exact coordinates from before the rounding, so it isn't de-identified. Deleting it is the operator's call.

Before you switch the test Pi to a branch without your migration, clean up by hand. The deploy copies migration files but never deletes them, and the runner leaves a database alone when it's newer than its migrations.

1. Stop `node-red-tm.service`.
2. Delete your migration from `/opt/traffic-monitor/node-red-tm/schema/migrations/`.
3. If you need the previous schema back, copy the pre-migration backup from `/opt/traffic-monitor/node-red-tm/db/backup/` over `tmdb.sqlite`, as `tmadmin`. Rows written since the migration are lost.
4. Deploy the other branch, then start `node-red-tm.service`.

## Command line

```text
tmdb_migrate.py --db PATH           apply pending migrations (backing up first), then report drift
tmdb_migrate.py --db PATH --check   report version, pending migrations, and drift; change nothing
tmdb_migrate.py --dump-schema       print the schema the migrations create
```

Options:

- `--migrations DIR` defaults to `migrations/` next to the script.
- `--backup-dir DIR` defaults to `backup/` next to the database.

Exit codes:

- `0`: success.
- `1`: a migration or backup failed, or `--check` found pending migrations or drift.
- `2`: the migrations directory is invalid, for example because of a numbering gap.

Output lines start with `tmdb-migrate:`. Drift lines start with `tmdb-migrate: DRIFT`.

- **Pending migrations.** Before applying them to a database that already has tables, the runner copies it to `backup/tmdb-v<version>-<UTC time>.sqlite`. It skips the copy when only the baseline (`0001`) is pending, because that only adds what's missing. The copy replaces any earlier backup of the same version, so a migration that fails on every start doesn't add a copy each time. Backups of other versions are deleted once every migration has applied, so a failed run keeps them. The copy needs free space of 1.2 times the database size. If deleting the other backups would make that much room, it deletes them first; if not, it keeps them and skips the new copy with a warning.
- **Drift.** After migrating, the runner compares table, column, index, and view names, and declared column types, with the schema the migrations create, and logs each difference. It doesn't compare `NOT NULL`, defaults, or keys, and it never changes anything.

Run it as the user Node-RED runs as. A database or `backup/` it creates belongs to whoever ran it, and Node-RED can't write a root-owned database. Only run apply mode while Node-RED is stopped. `node-red-node-sqlite` sets no busy timeout, so Node-RED's writes fail while a migration holds the lock. `--check` only reads, for a few milliseconds, but a Node-RED write that lands in that instant can still fail.
