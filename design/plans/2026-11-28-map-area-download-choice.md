# One precision, the square, and the location in a downloaded copy

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Series:** `map-area`, three planned. This plan is PR 1. PR 2 = a device default, what the server receives, and how each place shows on the public map. PR 3 = the map choices in a downloaded copy, and sharing by file.

**Goal:** The Precision setting goes: the database stores a place's location rounded to about 1 km, or nothing when the place has none. In its place, the Download your data card asks what location a copy carries: none, an approximate location with an area size, or the exact location. The control that asks is built to be used again in PR 2, and the rule that turns a point into an area is a module of its own.

**Architecture:**
- **One precision.** `database_precision` leaves `config.yml`, Node-RED, the control app, the Location page, and the docs. Node-RED's engine always rounds to 2 places. Rows already stored are never changed.
- **The square.** A stdlib-only module in the control app turns an exact point and a size into an area: a centre and a radius. Node-RED does no geometry. The control app works each place's area out and hands it over.
- **One download route, one ticket.** The card's Download asks `POST /sharing/download` with the choice. The control app posts the copy's request to Node-RED under a ticket, as it does for the exact copy today, and answers a one-time link. Node-RED makes the kind of copy asked for on the throwaway copy, never on `tmdb.sqlite`. `POST /surveys/database-copy` and the card's plain link go.
- **The control** is a component of its own with a drawn sample of each size. The card puts "What this copy holds" under it: the rows the copy would hold, with this device's values, before anything is downloaded.

**Tech Stack:** Node-RED 5.0.10 function nodes (JavaScript in `flows.json`, `node:sqlite` in one node), Python (FastAPI, pydantic 2, ruamel.yaml; no new dependency), Vue 3 + Vuetify 3 + TypeScript (Vitest, jsdom; no new package), pytest with the function-node harness in `script/tests/test_node_red_flows.py`, the device tests in `script/devpi/tests`, Material for MkDocs.

**Spec:** "What it must do" below.

**Repo:** `glossyio/traffic-monitor`, on `feature/map-area-download-choice/396` off `dev`. #396 is this PR's own issue, a sub-issue of the series' parent, #397. All paths below are relative to the repo root.

**Status:** written 2026-11-28 against `dev` at `9cedc5de` (#391 merged). No public PR is open. Three branches are built and not yet pushed, and one piece is not planned yet:
- **data-pack PR 3b, pictures the device takes on its own** (#393): edits `modules/location/router.py`, `places.py`, `LocationPage.vue`, `DeployReview.vue`, `docs/use/location.md`, one node in `flows.json` (the setup engine, not one of this plan's), `core/state.py` (a migration), and the API files.
- **radar-aim PR 3, the API** (#380): edits `modules/location/config.py`, `reconcile.py`, `router.py`, `places.py`, `core/state.py` (a migration), `docs/configuration/node-red-config.md`, and the API files. Two of its comment lines sit in paragraphs this plan deletes.
- **tmupdate PR 4** (#392): edits `core/state.py`, `fake.py`, and the API files.
- **data-pack PR 4, pictures in the archive** (not planned yet) was going to change `POST /tm-internal/database/exact-copy`, its `files=` name, and `redact()`. After this plan those are `POST /tm-internal/database/copy`, `tmdb-copy-<ticket>`, and one route for the card, `POST /sharing/download`; its plan starts from them.
- Whichever merges second rebases. This plan adds no migration to tmdb or to `state.sqlite`, so it takes no number from the two that do. `flows.json` is edited by 3b and by this plan: redo this plan's edits by script on the new file, and regenerate the API files; don't resolve either by hand.

**Size** (estimates): about 60 files, +2,000 and −900 lines, well over half of it tests and docs. To maintain afterwards: one small module with fixed cases; one control and its sample; one copy path in the flows where there was one, now with three kinds; one setting, three routes, and seven flow nodes fewer.

**Decisions.** The maintainer's are marked. The rest are calls made while writing this, open to change.

1. **The Precision setting goes; the database stores 2 decimal places or nothing (maintainer, the design).** `location_precision` stays on each row as the record: 2 or NULL from now on. A row stored at 1 place by a development build stays as it is. A development unit that was set to 10 km or to none gets no notice: its next deployment stores about 1 km.
2. **A copy carries no location, an approximate one, or the exact one (maintainer, the design).** The approximate location is added to the copy as a table, the way the exact one is, and is never in the device's database. The copy starts at "approximate, the database's own size" until PR 2 brings a device default.
3. **Five fixed area sizes, shown in miles and metric (maintainer, the design).**
4. **The area rule follows the database's own rounding.** The size-8 square is the square the stored row names, by the rounding the database uses. See "What it must do", item 2.
5. **A centre past 180° wraps to the other side, and one past 90° stays at 90°.** Only a point within about 500 m of the antimeridian or a pole meets it.
6. **One route for the card, and the old two go.** `POST /sharing/download` takes the choice. `POST /surveys/database-copy` and the plain link (`DATABASE_FILES`) are removed. The Dashboard's Data export page keeps its own plain download, unchanged.
7. **Every kind of copy has a ticket and a name that says its kind:** `tmdb-no-locations`, `tmdb-approximate-locations`, `tmdb-exact-locations`. The "approximate, size 8" copy is the database as it is plus the area table, so it is named approximate too; the Dashboard's download stays `tmdb`.
8. **Node-RED's hand-over is renamed** from `/tm-internal/database/exact-copy` to `/tm-internal/database/copy`, and the ticket in the link from `tmdb-exact-<ticket>` to `tmdb-copy-<ticket>`, since neither is only for exact locations now.
9. **Rows emptied in a copy leave nothing behind in the file.** The writer turns on SQLite's `secure_delete` before it empties `lat` and `lon`, so the old values aren't left in the file's free space.
10. **No location on any place:** the approximate choice still downloads the database as it is, with no sizes to pick; the exact choice is off, with its reason.
11. **Area widths come from the control app,** worked out at the place in use's latitude (or the first place with a location), so the page holds no copy of the rule. They follow the unit the Mounting page remembers: miles first for feet, metric first for metres.
12. **The sample is drawn,** a made-up street grid with house lots, with the chosen size's circle over it and no mark at its centre. The real map under a circle waits for PR 2, where one place is being chosen.
13. **"What this copy holds" is asked from the control app** (`GET /sharing/download/preview`) and built from the same request the download posts, and a test compares it with what Node-RED writes. Changed 2026-11-28 after the review of Tasks 1 to 6 (maintainer): the `deployment` rows it shows are read from the database, through Node-RED's `GET /tm-internal/deployments`, and are no longer worked out from the place. A row keeps the location it was stored with, so a row that started before its place had a location holds none, and the worked-out row said otherwise.
14. **`state.sqlite` keeps the `device` row `database_precision`,** unread. PR 2's migration, which changes the places' table anyway, removes it.
15. **The words in item 9 of "What it must do" are a draft for the maintainer to edit** before the control is built (Task 7, Step 1). Edited 2026-11-28: miles to two decimals under 0.5 mi; "about 1 km" gains "(0.6 mi)" on the card (", or 0.6 mi" inside the No location choice's own brackets); the rest as drafted. The Location page's kept sentence reads "each place's exact location" in place of "each place's exact one" (made in Task 8).
16. **Plate Recognizer is shelved and is the exception here,** as in the download card's first plan: the question says nothing about plate numbers.
17. **After the review of Tasks 1 to 6 (2026-11-28).** The maintainer took the reviewer's recommendations: the preview reads the stored rows (Decision 13), and the Minor findings are fixed in one wave (Task 6b). Two points the review raised and left open are the reviewer's calls, open to change: the radius rule stays as item 2 has it, with its limit named in the PR (north of about 55° a square's corner can be 1 to 5 m outside the circle), and the two size-32 squares at 0° stay as the rule gives them.
18. **After the build of Tasks 6b to 9 (maintainer, 2026-11-29).** The No location and exact choices lose their notes in brackets: each note shows as smaller text under its choice, as the approximate choice's do (item 9). The question puts in bold the part of its words that changes with the choice (item 9). Both are Task 8b. A Sharing page change he asked for at the same time (Server, Access token, and What this device shares in one section, closed by default, with the server's status and the sharing choices shown while it is closed) is PR 2's, without showing any part of the token.

## What it must do

1. **One precision.**
   - Node-RED stores `lat` and `lon` rounded to 2 decimal places with `location_precision` 2 when the place in use has a location, and all three NULL when it has none. A `database_precision` key in `config.yml` is ignored and logged nowhere.
   - An open row keeps the location it was stored with. No stored row is rewritten by this change.
   - `tm-control migrate --node-red-config` removes `deployment.database_precision` from `config.yml`, whatever its value, with the backup it always makes. `config.yml.j2` no longer renders it.
   - Gone: the Location page's Precision section; `PUT /api/v1/surveys/precision`; `precision` in `GET /surveys` and `GET /sharing`; Node-RED's `POST /tm-internal/deployments/precision`; `deployment.database_precision` in Node-RED's status and in the uploaded `deploymentTopLevel`; the precision the control app kept to put back after a reset.
   - The upload gate re-rounds each deployment row to the row's own `location_precision`, and never to more than 2 places. A row without the key goes out at 2.
   - The Location page says: "The database stores each place's location rounded to about 1 km (0.6 mi). To keep a location out of the data, enter none for the place, or choose No location when you download a copy."
2. **The square.** `tm_control/modules/location/square.py`, importing only `math`, `decimal`, and `typing`.
   - `SIZES = (1, 2, 4, 8, 32)`. A size counts units of 0.00125°.
   - For one coordinate, as stored to 5 decimal places, work on its magnitude and give the result the coordinate's sign:
     - `n` is the magnitude in millionths of a degree: the 5-place value times 100,000, rounded to a whole number, times 10.
     - `h` is the magnitude in hundredths as the database stores it: the binary number rounded to 2 places, halves away from zero, as SQLite's `ROUND` and `coordinates.round_half_away` do.
     - **Size 8:** the centre is `h × 10,000`. Its square starts at `start8 = h × 10,000 − 5,000`.
     - **Sizes 1, 2, 4:** with `S = 1,250 × size`, the piece is `min((n − start8) // S, 8 // size − 1)`, never below 0, and the centre is `start8 + piece × S + S / 2`.
     - **Size 32:** with `index = (h × 10,000 + 5,000) // 40,000`, the centre is `index × 40,000 − 5,000 + 20,000`.
   - A latitude centre past 90° is 90°. A longitude centre past 180° wraps (180.015° is −179.985°). A zero centre is `0.0`, never `-0.0`.
   - The radius, at the centre's latitude, in whole metres, rounded up: with `d = 1,250 × size / 1,000,000 × 111,320`, it is `ceil(sqrt(d² + (d × cos(latitude))²) / 2)`.
   - `area(lat, lon, size) -> Area(lat, lon, radius_m)`; `across_m(lat, size) -> int` is twice the radius of the square that holds `lat`.
   - For the docs' example point 45.52252, -122.69120:

     | `size` | Centre | `radius_m` |
     |---|---|---|
     | 1 | 45.523125, -122.690625 | 85 |
     | 2 | 45.52375, -122.69125 | 170 |
     | 4 | 45.5225, -122.6925 | 340 |
     | 8 | 45.52, -122.69 | 680 |
     | 32 | 45.535, -122.695 | 2719 |

3. **The choice.** A copy's location is one of:
   - **No location.** The copy's `deployment` rows have `lat`, `lon`, and `location_precision` NULL. `timezone` and `survey_id` stay. No table is added.
   - **An approximate location,** with a size. The copy gains the table `survey_approximate_location (survey_id TEXT PRIMARY KEY, lat REAL NOT NULL, lon REAL NOT NULL, radius_m INTEGER NOT NULL)`, one row for each place the device has been at that has a location and that the copy's `deployment` table names, and the view `deployment_approximate`: `deployment` plus `approximate_lat`, `approximate_lon`, `approximate_radius_m`. At sizes 1, 2, 4, and 8 the `deployment` rows are as stored. At size 32 they are emptied as for No location, because they are finer than the choice.
   - **The exact location.** As today: `survey_exact_location` and `deployment_exact`, with its warning.
4. **The card.** Download your data shows the control headed "Location in this copy" in place of the box. It starts at an approximate location, size 8, whenever the page opens. Download asks first, in a question whose words depend on the choice. After a start, Download and the control stay off until the page is reloaded.
5. **The request.** `POST /api/v1/sharing/download` (admins), body `{"location": "none" | "approximate" | "exact", "size": 1 | 2 | 4 | 8 | 32}` (`size` defaults to 8 and matters only for approximate), answers `{"url": "/storefiles?files=tmdb-copy-<ticket>&tm_token=<token>"}` with `Cache-Control: no-store`.
   - It runs the reconcile, reads the places the device has been at that have a location, posts the copy's request to Node-RED, and makes the one-time link.
   - Exact with no such place: 409 `no_exact_locations`, "No place this device has been at has a location, so a copy can't hold an exact one."
   - Node-RED not answering or refusing: 502 `nodered_error`, "The download wasn't started. " and the reason, with no link made.
   - Audit row `sharing.download` with the detail `none`, `approximate size=<size> places=<n>`, or `exact places=<n>`.
6. **Node-RED's part.** `POST /tm-internal/database/copy`, body `{ticket, location, rounded_rows, places}`:
   - `ticket`: 32 lowercase hex characters.
   - `none`: `rounded_rows` false and `places` an empty list.
   - `approximate`: `rounded_rows` true or false; 0 to 10000 places, each `survey_id`, `lat`, `lon` as today and `radius_m` a whole number from 1 to 5000.
   - `exact`: `rounded_rows` true; 1 to 10000 places, each `survey_id`, `lat`, `lon`.
   - Anything else is a 400 that names the key. The request is kept in memory only, under the ticket, for 600 s, at most four, all dropped when the flows start; 204 with no body. No coordinate is logged or put in an error.
   - `GET /storefiles?files=tmdb-copy-<ticket>` claims the request at the start, makes the `VACUUM INTO` copy as today, writes the kind into the copy, and renames it: `tmdb-no-locations.sqlite`, `tmdb-approximate-locations.sqlite`, or `tmdb-exact-locations.sqlite`. The archive is `<hostname>_<time>_` and that name with `.tar.gz`.
   - An unknown or expired ticket answers 404 with today's words.
7. **What this copy holds.** `GET /api/v1/sharing/download/preview?location=…&size=…` (admins, `Cache-Control: no-store`, no audit row) answers the rows the copy would hold for up to three places, the place in use first: the `deployment` table's `survey_id`, `lat`, `lon`, `location_precision`, and the added table's rows, with `more_places` for the rest. The card shows it under the control, closed until opened, and asks again when the choice changes while it is open.
   - The `deployment` rows are the database's own (Decision 13): for each place shown, one row for each different `lat`, `lon`, `location_precision` its deployment rows hold, the newest row's first. An emptied copy (No location, and size 32) shows one row with the three empty for each place shown that the database names.
   - A place no deployment row names shows no row in `deployment` and none in the added table, as the writer leaves it out.
   - Node-RED not answering or refusing: 502 `nodered_error` with Node-RED's reason alone (today's words: "Node-RED didn't answer." and the others).
8. **The sizes' widths.** `GET /sharing` gives an admin `download.areas`: for each size, `across_m`, at the latitude of the place in use when it has a location, else of the first place the device has been at that has one; an empty list when there is none.
9. **The words** (a draft, Decision 15). `{width}` is an area's width in both units, such as "0.42 mi (680 m)".
   - The control's heading on the card: "Location in this copy".
   - The choices: "No location", "An approximate location", "The exact location". Under "No location", in smaller text: "Left out of this copy; this device's database still stores about 1 km, or 0.6 mi." Under "The exact location", in smaller text: "Whoever receives it has the device's exact spot." (Decision 18; until then each note was in brackets after its choice.)
   - Under the approximate choice: the label "Area size", the five widths, and "The copy holds an area this size for each place. The device is somewhere in it, and can be near its edge. Widths are for this device's latitude."
   - With no place that has a location, in place of the sizes: "No place this device has been at has a location yet, so the copy holds the database as it is." Under the exact choice: "No place this device has been at has an exact location yet."
   - The sample's caption: "A made-up street grid, to show the size. About {n} homes fit in a circle {width} across."
   - The closed section: "What this copy holds". Its sentence: for none, "No location: each place's latitude and longitude are left out."; for sizes 1, 2, 4, "Each place's location rounded to about 1 km (0.6 mi), and a {width} area that holds the device."; for size 8, "Each place's location rounded to about 1 km (0.6 mi), as the database stores it."; for size 32, "A {width} area that holds the device, and no rounded location."; for exact, "Each place's location rounded to about 1 km (0.6 mi), and its exact location." With more places than shown: "and {n} more places".
   - The question's title: none, "Download the database without locations?"; approximate, "Download the database with approximate locations?"; exact, "Download the database with exact locations?".
   - The question's paragraphs. First, always, today's "The file holds everything in this device's database: …". Last, always, today's "The device makes a copy first, …". Between them:
     - none: "This copy holds no location: each place's latitude and longitude are left out. Each place's id and time zone stay. The database on this device still stores each location rounded to about 1 km (0.6 mi)." Then "The file holds no pictures or video, and no passwords or tokens."
     - approximate, size 8: "Each place's location is in it rounded to about 1 km (0.6 mi), as the database stores it. The file holds no exact location, no pictures or video, and no passwords or tokens."
     - approximate, sizes 1, 2, 4: "This copy adds, for each place the device has been at, an area {width} across that holds the device. That is closer than the rounded location the database stores. Give the copy only to someone who may know where the device is that closely." Then "The file holds no exact location, no pictures or video, and no passwords or tokens."
     - approximate, size 32: "This copy holds, for each place the device has been at, an area {width} across that holds the device. The rounded location is left out, because it is closer than that." Then the same last sentence.
     - exact: today's two paragraphs, word for word.
   - In bold in the question (Decision 18), the part that changes with the choice: none, "no location" in "This copy holds no location"; size 8, "rounded to about 1 km (0.6 mi)"; sizes 1, 2, 4, the `{width}`; size 32, the `{width}` and "The rounded location is left out"; every approximate choice, "no exact location" in the last sentence; exact, "the exact location" in "includes the exact location of each place". The words don't change.
   - The note after a start: today's, with the file name for the kind.
10. **What doesn't change:** the Dashboard's Data export page, its plain download, and its archive's name; the exact copy's table, view, file name, and warning; `GET /surveys/export`; `POST /auth/download-link`; the reference pictures' line on the card; the upload's choices on the Sharing form.

## Where the code stands that this plan touches

Read at `dev` `9cedc5de`.

- **Flows, Precision** (tab `init-config`):
  - "init config defaults" (`94136e5a6f092bb6`) checks `database_precision` and defaults it to `'2'`.
  - "deployment engine" (`689b64c16a889e0a`) reads it as `precision`, rounds a new row with `location(lat, lon, places)`, and in `keepRow` re-rounds an open row when the precision is coarser than the row's (`fineness`).
  - "tm-internal: config loaded" (`2b50b0bfb900ff09`) puts `database_precision` in `tm_status.deployment`.
  - The route `POST /tm-internal/deployments/precision`: http in `4f6a97b580e88ab5` → "tm-internal: check token" `90ea3834beb653d7` → "tm-internal: validate precision" `09eeb422484c0b40` → switch `68e62b15570b6394` → sqlite `db7c70a85f045770` and `e1ed1757d394e260` → `d64eec52af1bd3c4` → http responses.
  - "upload gate" (`ae3349867027d005`, tab `thingsboard`): `PRECISION`, `unitPlaces`, `rowPlaces`. The template "set deployment client side attribute payload" (`9b0f7197fe82bbfa`) sends `deploymentTopLevel.database_precision`.
- **Flows, the copy:** http in `208618ccc9a81219` (`/tm-internal/database/exact-copy`), "tm-internal: validate exact copy" `19330a26e7147ec2` (`msg.exactCopy`), "tm-internal: keep exact copy list" `74bbeec1de9cbb88` (global `exact_copies`), and on `ui-database`: "Validate filenames, setup tar" `2398aa8b9ca25816` (claims into the flow's `exactCopyPlaces`), "copy database first?" `a7ea83d9c70f2981` (counts a copy under two names), "stop if cancelled" `5ce2b1e89783a67e`, "write exact locations into the copy" `58c31afcc851a8e0` (the one node that uses `global.get("sqlite")`), "database copy failed" `3a226e9922929100`, "remove database copies left by a restart" `19275be7a9ef0fe2`.
- **Flows tests** (`script/tests/test_node_red_flows.py`): the engine's precision tests (`test_engine_stores_two_decimals_without_a_valid_precision`, three `test_engine_lowers_precision_…`), `test_precision_rewrite_…` (two), `test_gate_leaves_the_engines_rows_as_they_are`, the `test_exact_copy_list_…` validators, and the writer's block: `make_database`, the fixture `exact_copy_files`, `run_writer`, `query`, `needs_node_sqlite`, `WRITER`, `EXACT_NAME`, `PLACE`, `LIVE_ROWS`, `test_exact_writer_…`, `test_validate_claims_the_list_for_an_exact_copy`, `test_free_space_counts_an_earlier_copy_under_either_name`, `test_only_the_copy_writer_opens_a_database_itself`.
- **The control app** (`tm-control/backend/tm_control/`):
  - `modules/location/coordinates.py`: `PRECISIONS`, `is_coarser`, `normalize_precision`, `round_half_away(value, places)`, `stored(lat, lon, precision)`, `exact`.
  - `modules/location/config.py`: `DEFAULT_PRECISION`, `Deployment.precision`, `.precision_invalid`, `.precision_missing`, `_precision`, `NodeRedConfig.set_precision`; `set_timezone` puts a new key after `database_precision`.
  - `modules/location/reconcile.py`: `_first_run` writes the default precision; `_follow` calls `_keep_precision` and, restoring a reset file, puts the kept one back.
  - `modules/location/places.py`: `kept_precision`, `keep_precision` (the `device` table's `database_precision` row); `Places.located()`.
  - `modules/location/router.py`: `PrecisionIn`, `PUT /precision`, `PlacesState.precision`, `_survey_out(survey, precision, usage, pictures)`, `_one`, `_state`; `database_copy` (`POST /database-copy`), `DatabaseCopyOut`, `NODERED_MESSAGES`, `_nodered_error`.
  - `modules/sharing/download.py`: `DATABASE_FILES`, `DownloadFacts`, `database_bytes`, `facts`, `link`. `modules/sharing/router.py`: `SharingState.precision`, `start_download`.
  - `modules/apps/contracts.py`, `location()`: the precision problem and the ok line "… is in use at precision …".
  - `core/migrate.py`: the step "add deployment.database_precision".
  - `adapters/nodered.py`: `set_precision`, `keep_exact_copy`. `adapters/redact.py`: `_COPY_TICKET`. `fake.py`: `FakeNodeRed.set_precision`, `keep_exact_copy`, `exact_copies`, and `database_precision` in its report.
- **Backend tests:** `test_api_surveys.py` (seven precision tests, eight `test_database_copy_…`), `test_reconcile.py`, `test_location_config.py`, `test_location_migration.py`, `test_entered_secrets_migration.py`, `test_contract_checks.py`, `test_coordinates.py`, `test_nodered_adapter.py`, `test_fake_nodered.py`, `test_api_sharing.py`, `test_api_sharing_download.py`, `test_api_auth.py`, `test_redact.py`, `test_openapi_document.py`, and the fixtures `nodered_status.json` and `node_red_config_old_template.yml`.
- **The UI** (`tm-control/ui/`):
  - `src/modules/location/LocationPage.vue`: the Precision section, its state (`precisionOpen` to `savePrecision`), and its confirm dialog. `coordinates.ts`: `Precision`, `PRECISIONS`, `isCoarser`, `formatStored(lat, lon, places?)`. `DeployReview.vue` reads `state.precision`.
  - `src/modules/location/TimeZonePick.vue` is the shape PR 2's "same as the default" line follows; this PR doesn't use it. `lengths.ts`: `Unit`, `savedUnit()`.
  - `src/modules/sharing/DownloadCard.vue`: the box, two questions, two routes. `SharingPage.vue` mounts it for an admin.
  - `tests/location-page.spec.ts`, `coordinates.spec.ts`, `deploy-review.spec.ts`, `download-card.spec.ts`, `sharing-page.spec.ts`, `fake-api.ts` (`PLACES_STATE` has `precision: '1'`; `DOWNLOAD_FACTS`).
- **Device tests** (`script/devpi/tests/test_web.py`): the two checks of `precision` in `GET /surveys`, `test_database_copy_needs_an_admin`, `test_a_database_copy_holds_exact_locations_and_the_database_does_not`, `test_diagnostics_hides_a_database_copy_ticket`, `test_the_sharing_download_is_for_admins`, `test_a_sharing_download_link_works_once_without_the_cookie`.
- **Docs:** `docs/use/location.md` ("Choose the precision" and five mentions), `docs/use/sharing.md` ("Download your data", "Include each place's exact location", "What the copy adds"), `docs/configuration/node-red-config.md`, `docs/data-and-payloads/data-overview.md`, `docs/build-your-own-device-diy/update.md`, `docs/development/tm-control.md`, `tm-control/ui/README.md`, `CLAUDE.md`, and `design/specs/2026-10-26-location-privacy-design.md` (section "2. Precision").

## Global Constraints

- **The names and the words are those in "What it must do".** No task picks another, and the words change only by the maintainer's edit.
- **Never `tmdb.sqlite`.** Every statement that empties rows or adds a table runs on a download's throwaway copy. The writer keeps its refusal of the live database's path. The control app never opens tmdb.
- **Node-RED does no geometry.** No flow holds the square's rule or a size; the flows pass on what the control app worked out.
- **No coordinate, link, token, or ticket in a log line, an audit row, or an error message.** Error texts name a key or a step.
- **`flows.json`:** edit by script and write it back with `json.dumps(flows, indent=4, ensure_ascii=False)` and no trailing newline. Node ids stay. A removed node's id also leaves its group's `nodes` list. No node on the Dashboard's pages is edited beyond the six on `ui-database` that Task 5 names.
- **Python:** CI and the devices run 3.13. Run the backend suite once under Python 3.13 or older before the hand-off.
- **UI work follows `tm-control/ui/README.md`:** conventional Vuetify, the one dark theme, system fonts, 44 px targets, results beside the form, no toasts, sentence case. Each UI task's implementer loads the `frontend-design` skill and works test-first; the README's rules win over the skill's taste. New design notes go in the README.
- The API files (`tm-control/ui/src/api/openapi.json`, `schema.d.ts`) are regenerated in the same commit as any model or route change.
- No coordinate in any fixture, commit, PR text, or screenshot other than the docs' example `45.52252, -122.69120`, the fixtures' `45.0, -122.0`, and the square's fixed cases in item 2 and Task 1.
- Plate Recognizer is shelved: no change, pin, or bench item for it.
- Every commit ends with the trailer block from the repo's `CLAUDE.md` (Assisted-by / AI-Model / AI-Effort / AI-Role); never `Co-Authored-By`. Docs follow "Writing docs" in `docs/development/contributing.md`; `mkdocs build --strict` passes. Nothing public names a device, a bench site, a partner, or a tool.
- The PR's title starts `map-area PR 1: `, and its first body line is the `Series:` line.
- On a dev Pi: Frigate's detection, snapshots, and recording stay off. No item in this plan needs them.
- Off-device checks before each commit, from the repo root in the dev venv: `python -m pytest container/node-red-tm/schema/tests script/tests tm-control/backend/tests`; for UI tasks also the pinned Node image's `npm ci && npm run build && npm test`; for docs tasks `~/.venvs/tm-docs/bin/mkdocs build --strict`.

## Review Focus

1. **No place with a location** (a new unit, or one whose places were never given one). The card opens, approximate downloads the database as it is with an empty area table, no sizes are offered, and exact is off with its reason; a stale page that asks for exact gets the 409 on the card and nothing opens. Tests in Task 6 (`test_an_approximate_copy_with_no_located_place_is_the_database_as_it_is`, `test_an_exact_copy_needs_a_located_place`) and Task 8 (`offers no sizes and no exact copy when no place has a location`).
2. **An update in progress, or a file edited by hand.** The new control app can meet the old flows (no `/tm-internal/database/copy`), a status body that still has `deployment.database_precision`, and a `config.yml` that still has the key. The download answers 502 on the card; the key is ignored by every reader and removed by migrate. Tests in Task 3 (`test_a_database_precision_key_is_ignored`, `test_migrate_removes_database_precision_whatever_it_holds`), Task 4 (`test_init_config_ignores_database_precision`), and Task 6 (`test_download_makes_no_link_when_node_red_refuses_the_request`).
3. **A link fetched twice, late, or after a restart.** Android's sign-in window fetches a download twice; each fetch makes its own copy of the same kind. A ticket that ran out, or one from before the flows restarted, answers the 404 words and makes no copy. Tests in Task 5 (`test_a_claimed_request_outlives_its_ticket`, `test_validate_refuses_an_unknown_or_expired_ticket`, `test_starting_the_flows_drops_the_copy_requests`).
4. **A coordinate that ends exactly on a rounding boundary** (0.01500, 45.52500). The stored row and every area must name the same square. Tests in Task 1 (`test_size_8_is_the_square_the_database_stores`, `test_sizes_nest`).
5. **An emptied copy that still holds the coordinates in its bytes.** After a No location or size-32 copy, the file holds no stored latitude anywhere, free space included. Test in Task 5 (`test_an_emptied_copy_holds_no_coordinate_in_its_bytes`).

A viewer is covered by each task's own tests: `download` is `null`, both routes answer 403, and the page shows no card. A point at the antimeridian or a pole is in Task 1's fixed cases.

---

### Task 1: The square

**Files:**
- Create: `tm-control/backend/tm_control/modules/location/square.py`, `tm-control/backend/tests/test_square.py`, `tm-control/backend/tests/fixtures/square_cases.json`

**Interfaces:**
- Produces: `SIZES: tuple[int, ...]`; `class Area(NamedTuple)`: `lat: float`, `lon: float`, `radius_m: int`; `area(lat: float, lon: float, size: int) -> Area`; `across_m(lat: float, size: int) -> int`. Both raise `ValueError` for a size not in `SIZES` (a `bool` or a string is not a size), and for a coordinate that is not a finite number in range; the message names `size`, `lat`, or `lon` and never a value.
- The module imports nothing from `tm_control`, so it can be copied as one file. Its docstring states the rule of item 2 and names the cases file.

- [ ] **Step 1: Write `square_cases.json`:** a list of `{"lat", "lon", "size", "centre_lat", "centre_lon", "radius_m"}`, five rows (sizes 1, 2, 4, 8, 32, in that order) for each point:

  | Point | Centres (lat, lon) by size | Radii |
  |---|---|---|
  | 45.52252, -122.69120 | item 2's table | 85, 170, 340, 680, 2719 |
  | -45.52252, 122.69120 | item 2's, signs swapped | the same |
  | 0.0, 0.0 | (0.000625, 0.000625), (0.00125, 0.00125), (0.0025, 0.0025), (0.0, 0.0), (0.015, 0.015) | 99, 197, 394, 788, 3149 |
  | 0.00499, -0.00499 | (0.004375, -0.004375), (0.00375, -0.00375), (0.0025, -0.0025), (0.0, 0.0), (0.015, -0.015) | the same |
  | 0.005, -0.005 | (0.005625, -0.005625), (0.00625, -0.00625), (0.0075, -0.0075), (0.01, -0.01), (0.015, -0.015) | the same |
  | 0.015, -0.015 (stored 0.01) | (0.014375, -0.014375), (0.01375, -0.01375), (0.0125, -0.0125), (0.01, -0.01), (0.015, -0.015) | the same |
  | 0.025, -0.025 (stored 0.03) | (0.025625, -0.025625), (0.02625, -0.02625), (0.0275, -0.0275), (0.03, -0.03), (0.015, -0.015) | the same |
  | 45.525, -122.695 (stored 45.52, -122.69) | (45.524375, -122.694375), (45.52375, -122.69375), (45.5225, -122.6925), (45.52, -122.69), (45.535, -122.695) | 85, 170, 340, 680, 2719 |
  | 45.0, -122.0 | (45.000625, -122.000625), (45.00125, -122.00125), (45.0025, -122.0025), (45.0, -122.0), (45.015, -122.015) | 86, 171, 341, 682, 2727 |
  | 59.99999, 10.0 | (59.999375, 10.000625), (59.99875, 10.00125), (59.9975, 10.0025), (60.0, 10.0), (60.015, 10.015) | 78, 156, 312, 623, 2489 |
  | 45.0, 180.0 | lat as 45.0's above; lon -179.999375, -179.99875, -179.9975, 180.0, -179.985 | 86, 171, 341, 682, 2727 |
  | 45.0, -180.0 | lat as 45.0's above; lon 179.999375, 179.99875, 179.9975, -180.0, 179.985 | the same |
  | 90.0, 0.0 | lat 90.0 at every size; lon as 0.0's above | 70, 140, 279, 557, 2227 |

- [ ] **Step 2: Write the failing tests** in `test_square.py`.
  - `test_the_fixed_cases(case)`: `area(...)` equals each row, compared exactly.
  - `test_size_8_is_the_square_the_database_stores`: for every value `k / 100000` with `k` from 500 to 17,999,500 in steps of 1000, and 20,000 values from `random.Random(7)` in ±179.9 rounded to 5 places (clear of the wrap at 180°): the size-8 centre of `area(0.0, value, 8)` equals `coordinates.round_half_away(value, 2)`.
  - `test_sizes_nest`, on the same values: with a size's square running `1250 × size / 2` millionths either side of its centre, the value is inside its size-1 square (edges count), size 1 is inside 2, 2 inside 4, 4 inside 8, and 8 inside 32.
  - `test_the_squares_mirror_at_zero`: `area(-lat, -lon, size)` is `area(lat, lon, size)` with both signs swapped, for the cases' points away from ±180.
  - `test_the_circle_holds_the_point`: for 5,000 points from `random.Random(7)` with latitude in ±85, and each size: the great-circle distance from the area's centre to the point, on a sphere of radius 6,371,008.8 m, is at most `radius_m`.
  - `test_across_m`: at 45.52252 the five sizes give 170, 340, 680, 1360, 5438.
  - `test_refuses(args, field)`: sizes 0, 3, `"8"`, `True`; `lat` 90.00001, `nan`, `None`, `"45"`; `lon` 180.00001, `inf`: `ValueError` whose text holds `field` and no digit.
  - `test_the_module_stands_alone`: parsed with `ast`, every import in `square.py` is `math`, `decimal`, or `typing`.
- [ ] **Step 3: Run** `python -m pytest tm-control/backend/tests/test_square.py`. FAIL: no module.
- [ ] **Step 4: Write `square.py`** by item 2. `h` comes from the module's own `Decimal(float(magnitude)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`, times 100, as a whole number; the centre is worked in whole millionths and divided by 1,000,000 at the end, with `+ 0.0`.
- [ ] **Step 5: Run** the file again, then `python -m pytest tm-control/backend/tests`. PASS.
- [ ] **Step 6: Commit** ("Add the rule that turns a point into an area").

### Task 2: The Location page without Precision

**Files:**
- Modify: `tm-control/ui/src/modules/location/LocationPage.vue`, `coordinates.ts`, `DeployReview.vue`, `index.ts` (its comment), `tm-control/ui/tests/location-page.spec.ts`, `coordinates.spec.ts`, `deploy-review.spec.ts`, `tm-control/ui/README.md`

**Interfaces:**
- Produces, `coordinates.ts`: `formatStored(lat: number | null, lon: number | null): string`, padded to 2 places ("45.50, -122.70"), "No location stored" for none. Gone: `Precision`, `PRECISIONS`, `isCoarser`.
- Produces, `LocationPage.vue`: no Precision section, state, or dialog, and no request to `/surveys/precision`. The "Exact locations" paragraph becomes item 1's two sentences, followed by today's sentence about the list and its link to Sharing.
- The page and the review stop reading `state.precision`, which the API still sends until Task 3.

- [ ] **Step 1: Write the failing tests.**
  - `location-page.spec.ts`: the `describe` for the precision goes. New: `has no precision setting` (no heading "Precision", no "Change the precision"); `says what the database stores` (item 1's sentence); `shows the stored location to two places` (a place stored at 45.5, -122.7 reads "45.50, -122.70").
  - `coordinates.spec.ts`: `formatStored` pads to two places and has no third argument; the `PRECISIONS` and `isCoarser` tests go.
  - `deploy-review.spec.ts`: the stored line shows two places whatever `precision` the state carries.
- [ ] **Step 2: Run** the UI tests. The new ones fail.
- [ ] **Step 3: Make the change.** In the README, the notes on the Precision section become one line that says the setting went and why the stored location shows two places; the page's ASCII sketch loses the section.
- [ ] **Step 4: Run** the UI's build and tests in the pinned Node image. PASS.
- [ ] **Step 5: Commit** ("Take the Precision setting off the Location page").

### Task 3: The control app without Precision

**Files:**
- Modify: `tm-control/backend/tm_control/modules/location/coordinates.py`, `config.py`, `reconcile.py`, `places.py`, `router.py`; `modules/sharing/router.py`; `modules/apps/contracts.py`; `core/migrate.py`; `adapters/nodered.py`; `fake.py`
- Modify: `tm-control/ui/src/api/openapi.json`, `schema.d.ts`, `tm-control/ui/tests/fake-api.ts`
- Test: `tm-control/backend/tests/test_api_surveys.py`, `test_reconcile.py`, `test_location_config.py`, `test_location_migration.py`, `test_entered_secrets_migration.py`, `test_contract_checks.py`, `test_coordinates.py`, `test_nodered_adapter.py`, `test_fake_nodered.py`, `test_api_sharing.py`, `test_openapi_document.py`, `tests/fixtures/node_red_config_old_template.yml`

**Interfaces:**
- Produces, `coordinates.py`: `STORED_PLACES = 2`; `stored(lat, lon) -> tuple[float | None, float | None]`. Gone: `PRECISIONS`, `is_coarser`, `normalize_precision`.
- Produces, `config.py`: `Deployment` without `precision`, `precision_invalid`, `precision_missing`. Gone: `DEFAULT_PRECISION`, `_precision`, `NodeRedConfig.set_precision`. `set_timezone` puts a new `timezone` key after `survey_id`.
- Produces, `reconcile.py`: no `_keep_precision`; `_first_run` writes the survey id alone; a reset file gets back everything it does today except a precision.
- Produces, `places.py`: no `kept_precision`, `keep_precision`. The `device` row is left unread (Decision 14).
- Produces, `location/router.py`: no `PrecisionIn`, no `PUT /precision`, no `PlacesState.precision`; `_survey_out(survey, usage, pictures)`. `sharing/router.py`: no `SharingState.precision`.
- Produces, `contracts.py`: `location()` has no precision problem, and its ok line is "Place {id} is in use."
- Produces, `migrate.py`: in `--node-red-config`, the step `("remove deployment.database_precision", "removed deployment.database_precision")` whenever the `deployment` mapping holds the key, whatever its value, saved with the others through `_save_node_red`. Nothing adds the key.
- Produces, `adapters/nodered.py` and `fake.py`: no `set_precision`. `FakeNodeRed` stores every new row at 2 places (or none), and its report's `deployment` is `{"survey_id": …}`.

- [ ] **Step 1: Write the failing tests.**
  - `test_coordinates.py`: `stored(45.52252, -122.6912) == (45.52, -122.69)`; `stored(None, -122.0) == (None, None)`; `stored(2.675, 2.675) == (2.67, 2.67)` (the binary number, as before).
  - `test_location_config.py`: `test_a_database_precision_key_is_ignored(value)` for `'none'`, `'1'`, `1`, `'x'`: the deployment reads as it does without the key, and the model has no `precision` field. A new `timezone` key lands after `survey_id`.
  - `test_reconcile.py`: the kept-precision tests go. `test_a_first_run_writes_no_precision`; `test_a_reset_file_gets_no_precision_back` (a `device` row `database_precision` = `1` is in the store; the file after the reconcile has no such key).
  - `test_api_surveys.py`: the seven precision tests go. `test_the_precision_route_is_gone` (`PUT /api/v1/surveys/precision` is refused with the status the router gives an unknown path, and writes no audit row); `test_places_state_has_no_precision`; `test_a_places_stored_location_is_two_places`.
  - `test_api_sharing.py`: the state has no `precision`.
  - `test_contract_checks.py`: a file with `database_precision: bad` is `ok`; the ok line has no "precision"; and `test_a_status_body_from_older_flows_reads_the_same`: the checks that read Node-RED's status give the same answers when its `deployment` still carries `database_precision`.
  - `test_location_migration.py`: `test_migrate_removes_database_precision_whatever_it_holds(value)` for `'2'`, `'1'`, `'none'`, `2`, and empty: the key is gone, the other keys and comments stay, and a backup is beside the file; `test_migrate_adds_no_precision`; a dry run prints "would remove deployment.database_precision". `test_entered_secrets_migration.py` and the old-template fixture follow.
  - `test_nodered_adapter.py`, `test_fake_nodered.py`: no `set_precision`; the fake's report has no `database_precision`; a fake place with a location starts rows at two places.
  - `test_openapi_document.py`: `/api/v1/surveys/precision` is not declared.
- [ ] **Step 2: Run** `python -m pytest tm-control/backend/tests`. The new ones fail.
- [ ] **Step 3: Make the change,** module by module in the order of the Interfaces. In `reconcile.py`'s and `router.py`'s header comments, take the precision out of the sentences that list what is restored and what is audited.
- [ ] **Step 4: Regenerate the API files** (the UI README's two commands); `fake-api.ts` loses `precision` from the places state and the sharing state. Run the UI's build and tests. PASS.
- [ ] **Step 5: Run** `python -m pytest tm-control/backend/tests script/tests`, and the backend suite once under Python 3.13 or older. PASS.
- [ ] **Step 6: Commit** ("Take the Precision setting out of the control app").

### Task 4: Node-RED without Precision

**Files:**
- Modify: `container/node-red-tm/data/flows.json`, `container/node-red-tm/config/config.yml.j2`, `tm-control/backend/tests/fixtures/nodered_status.json`
- Test: `script/tests/test_node_red_flows.py`

**Interfaces:**
- Produces, "init config defaults": `database_precision` is deleted from `msg.payload.deployment` when it is there, and nothing is logged for it.
- Produces, "deployment engine": a new row's location is 2 places with `location_precision` 2, or all NULL; `keepRow` never changes an open row's `lat`, `lon`, or `location_precision`. `precisionPlaces`, `precision`, and `fineness` go.
- Produces, "tm-internal: config loaded": `tm_status.deployment` is `{survey_id}`.
- Produces: the route `POST /tm-internal/deployments/precision` is gone: its http in, and every node that only it reaches (`90ea3834beb653d7`, `09eeb422484c0b40`, `68e62b15570b6394`, `db7c70a85f045770`, `e1ed1757d394e260`, `d64eec52af1bd3c4`, and each http response node that nothing else feeds). Check each by its `wires` before removing it.
- Produces, "upload gate": `rowPlaces(row)` is 2 for a row without `location_precision`; NULL for `null`, `"none"`, a fraction, or a negative; else the smaller of the row's own and 2. `PRECISION` and `unitPlaces` go.
- Produces, the deployments template: `deploymentTopLevel` holds `survey_id` alone.
- Produces, `config.yml.j2`: no `database_precision` line.

- [ ] **Step 1: Write the failing tests.**
  - `test_init_config_ignores_database_precision(value)` for `'none'`, `'1'`, `'x'`, `7`: `global.config.deployment` has no such key, and the node logged nothing.
  - `test_engine_stores_two_decimals_whatever_the_file_says(value)` replaces `test_engine_stores_two_decimals_without_a_valid_precision`: with `database_precision` `none`, `1`, `2`, or missing in `global.config.deployment`, a new row is 45.52, -122.69, 2.
  - `test_engine_leaves_an_open_rows_location_as_stored(row)` replaces the three `test_engine_lowers_precision_…`: an open row at 1 place, and one with no location while the file has one, come back unchanged, with no rewrite; a zone change still rewrites the row's zone alone and sends the row's own `lat`, `lon`, and `location_precision`.
  - `test_the_precision_route_is_gone`: no http in has the url, no node has the removed names, and every id in every node's `wires`, every link node's `links`, and every group's `nodes` is a node in the file. The two `test_precision_rewrite_…` go.
  - `test_status_names_the_survey_and_no_precision`.
  - `test_gate_rounds_a_row_to_its_own_places_and_never_past_two(row, lat)`: no key → 2 places; 1 → 1; 2 → 2; 5 → 2; `null` → no location. `test_gate_ignores_database_precision`: the same rows with `database_precision: 'none'` in the config give the same answers. `test_the_deployments_attribute_has_no_precision`.
  - `test_the_config_template_has_no_precision`: `config.yml.j2` holds no `database_precision`.
- [ ] **Step 2: Run** `python -m pytest script/tests/test_node_red_flows.py`. The new ones fail.
- [ ] **Step 3: Edit the nodes by script,** and take `database_precision` out of `nodered_status.json`.
- [ ] **Step 4: Run** `python -m pytest script/tests tm-control/backend/tests` and `python3 -m json.tool container/node-red-tm/data/flows.json >/dev/null`. PASS.
- [ ] **Step 5: Commit** ("Store one precision in Node-RED").

### Task 5: Node-RED makes the three kinds of copy

Marked tricky: the one node that writes a database file, and the one place a copy's rows are emptied.

**Files:**
- Modify: `container/node-red-tm/data/flows.json` (nodes `208618ccc9a81219`, `19330a26e7147ec2`, `74bbeec1de9cbb88`, `2398aa8b9ca25816`, `a7ea83d9c70f2981`, `5ce2b1e89783a67e`, `58c31afcc851a8e0`, `3a226e9922929100`, `19275be7a9ef0fe2`)
- Test: `script/tests/test_node_red_flows.py`

**Interfaces:**
- Produces: `POST /tm-internal/database/copy` by item 6. The validator is named "tm-internal: validate database copy" and hands on `msg.databaseCopy = {ticket, location, rounded_rows, places}`, with `msg.payload` and `msg.req.body` removed on both outputs; a place keeps only its listed keys. The keeper is named "tm-internal: keep database copy request" and holds `{location, rounded_rows, places, expires}` in the global `database_copies`.
- Produces, "Validate filenames, setup tar": a request for exactly one name `tmdb-copy-<32 hex>` claims the ticket's request into the flow's `copyRequests[msg.snapshot]`, and sets `msg.copyKind` (`none`, `approximate`, `exact`), `msg.tarArgs`, and `msg.downloadName` for the kind's file name (item 6). `tmdb-exact-<ticket>` is no longer a name it knows.
- Produces, the writer, named "write locations into the copy": for `msg.copyKind`, on the copy only, in one `BEGIN IMMEDIATE` transaction:
  - `exact`: as today.
  - `approximate`: item 3's table, filled as the exact table is (only a place the copy's `deployment` names), and item 3's view.
  - whenever the request's `rounded_rows` is false (`none`, and `approximate` at size 32): `UPDATE deployment SET lat = NULL, lon = NULL, location_precision = NULL`, with `PRAGMA secure_delete = ON` run on the connection before the transaction.
  - Then the rename to the kind's file name. Without `msg.copyKind` the message passes through. Its checks (the snapshot folder, the missing copy, the live database, no `node:sqlite`, no request) stay, and its errors start "database copy:".
- Produces: "copy database first?" counts an earlier copy under any of the four file names. "stop if cancelled", "database copy failed", and "remove database copies left by a restart" drop `copyRequests` and `database_copies` where they dropped the old two.
- Consumes: nothing from other tasks. The control app's side is Task 6.

- [ ] **Step 1: Write the failing tests,** renaming the block's helpers as they go (`copy_files`, `run_writer(files, request, …)`).
  - `test_copy_request_is_validated(body, detail)`: item 6's rules, one refusal for each: a bad ticket; an unknown `location`; `none` with a place, or with `rounded_rows` true; `approximate` with a `radius_m` of 0, 5001, 1.5, `"340"`, or missing, or with `rounded_rows` missing; `exact` with no place, with `rounded_rows` false; 10001 places; a repeated survey id; a string latitude. Accepted: each kind's smallest body, `approximate` with no place, and 10000 places.
  - `test_copy_validator_leaves_no_request_body_on_either_output`, `test_copy_request_keeps_only_its_keys_per_place` (an approximate place keeps four keys, an exact one three).
  - `test_validate_claims_the_request_for_each_kind(kind, name)`: the tar arguments and the download name end `tmdb-no-locations`, `tmdb-approximate-locations`, `tmdb-exact-locations`.
  - `test_validate_refuses_an_unknown_or_expired_ticket`, and `test_the_old_exact_name_is_not_a_copy` (`tmdb-exact-` and 32 hex is refused as any other file name is).
  - `test_a_claimed_request_outlives_its_ticket`, `test_starting_the_flows_drops_the_copy_requests`, `test_a_copy_that_ends_early_drops_its_claimed_request`, `test_free_space_counts_an_earlier_copy_under_any_name(name)`.
  - `test_exact_writer_…`: today's tests, on the new request shape, unchanged in what they assert.
  - `test_approximate_writer_adds_its_table_and_view_and_leaves_deployment_alone`: for `{survey_id, lat: 45.5225, lon: -122.6925, radius_m: 340}`, the table holds that row, the view's `approximate_radius_m` is 340 on the place's rows and NULL on others, and `SELECT * FROM deployment` equals the live database's.
  - `test_approximate_writer_leaves_out_a_place_the_database_never_names`.
  - `test_a_copy_without_rounded_rows_empties_every_deployment_row(kind)` for `none` and for `approximate` with `rounded_rows` false: every row's `lat`, `lon`, and `location_precision` are NULL, `survey_id` and `timezone` are as they were, and the live database is untouched.
  - `test_a_none_copy_adds_no_table`.
  - `test_an_emptied_copy_holds_no_coordinate_in_its_bytes`: with rows stored at 45.52, -122.69, the copy's bytes hold `struct.pack(">d", 45.52)` before the writer runs and neither that nor `struct.pack(">d", -122.69)` after it, for both emptied kinds. And `test_the_writer_turns_secure_delete_on_before_it_empties_rows`: in the node's code, `PRAGMA secure_delete = ON` comes before `BEGIN IMMEDIATE`.
  - `test_the_writer_never_touches_the_live_database`, `…_refuses_the_live_database_and_a_folder_outside_snapshot`, `…_fails_closed_without_sqlite`, `…_refuses_a_copy_with_no_request`, `…_passes_other_downloads_through`, `test_only_the_copy_writer_opens_a_database_itself`: today's, renamed.
  - `test_no_copy_node_holds_the_squares_rule`: none of the nine nodes' code holds `1250`, `111320`, or `Math.cos`.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Edit the nine nodes by script.** Each node's header comment says what it now does for the three kinds.
- [ ] **Step 4: Run** `python -m pytest script/tests` and the JSON check. PASS. The backend's adapter test for `keep_exact_copy` still passes, since the control app changes in Task 6.
- [ ] **Step 5: Commit** ("Make a copy of the database with no, approximate, or exact locations").

### Task 6: The control app's download

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/download.py`, `modules/sharing/router.py`, `modules/location/router.py` (the copy's route and its model go), `adapters/nodered.py`, `adapters/redact.py`, `fake.py`
- Modify: `tm-control/ui/src/api/openapi.json`, `schema.d.ts`, `tm-control/ui/tests/fake-api.ts`, `tm-control/ui/src/modules/sharing/DownloadCard.vue` (only so it builds: it asks the one route with `{location: exact ? 'exact' : 'approximate', size: 8}`; Task 8 rewrites it)
- Test: `tm-control/backend/tests/test_api_sharing_download.py`, `test_api_surveys.py`, `test_api_auth.py`, `test_nodered_adapter.py`, `test_fake_nodered.py`, `test_redact.py`, `test_openapi_document.py`, `script/tests/test_node_red_flows.py`, `tm-control/ui/tests/download-card.spec.ts`

**Interfaces:**
- Consumes: Task 1's `SIZES`, `area`, `across_m`; Task 3's `stored(lat, lon)`; Task 5's route and its body.
- Produces, `download.py`:
  - `APPROXIMATE_TABLE = "survey_approximate_location"`, `EXACT_TABLE = "survey_exact_location"`, `PREVIEW_PLACES = 3`.
  - `class AreaSize(BaseModel)`: `size: Literal[1, 2, 4, 8, 32]`, `across_m: int`.
  - `DownloadFacts` gains `areas: list[AreaSize]` (item 8). `exact_places` keeps its name and meaning.
  - `class DownloadIn(BaseModel)`: `location: Literal["none", "approximate", "exact"]`, `size: Literal[1, 2, 4, 8, 32] = 8`.
  - `copy_request(places: list[Survey], location: str, size: int) -> dict`: `{"location", "rounded_rows", "places"}` by item 6: no places for `none`; `area()` of each place for `approximate`, with `rounded_rows` false only at size 32; the exact points for `exact`. `places` is `Places.located()`'s list.
  - `class PreviewTable(BaseModel)`: `name: str`, `columns: list[str]`, `rows: list[list[str | float | int | None]]`. `class CopyPreview(BaseModel)`: `tables: list[PreviewTable]`, `more_places: int`.
  - `preview(places: list[Survey], in_use: str | None, location: str, size: int) -> CopyPreview`: built from `copy_request`'s answer for the first `PREVIEW_PLACES` places, the one in use first. `deployment`'s row is `[survey_id, *stored(lat, lon), 2]`, or `[survey_id, None, None, None]` when `rounded_rows` is false. The added table's rows are the request's places, in its columns' order. `none` has the one table.
  - `link(app_state, admin: User, address: str, body: DownloadIn) -> tuple[str, str]`: the link and the audit detail, by item 5. `DATABASE_FILES` goes.
- Produces, `sharing/router.py`: `POST /sharing/download` takes `DownloadIn`; `GET /sharing/download/preview` (`location`, `size` as query parameters with the same types and default; `require_admin`; `Cache-Control: no-store`) → `CopyPreview`. Both call `reconcile.ensure` first, as `database_copy` did, and answer its `ConfigError` the same way.
- Produces, `adapters/nodered.py`: `keep_copy(self, ticket: str, request: dict) -> None` posts `{"ticket": ticket, **request}` to `/database/copy`; `keep_exact_copy` goes. `fake.py`: `FakeNodeRed.copies: dict[str, dict]`, and `keep_copy` refuses a body Task 5's validator would refuse, with `NodeRedError("bad_request", 400)`.
- Produces, `adapters/redact.py`: `_COPY_TICKET` matches `tmdb-copy-` and `tmdb-exact-` before 32 hex characters.
- Gone: `POST /surveys/database-copy`, `DatabaseCopyOut`.

- [ ] **Step 1: Write the failing tests.**
  - `test_api_surveys.py`: the eight `test_database_copy_…` go; `test_the_database_copy_route_is_gone` stays behind.
  - `test_api_sharing_download.py`:
    - `test_an_admin_gets_the_sizes_widths`: with the place in use at the fixtures' 45.0, -122.0, `areas` is sizes 1, 2, 4, 8, 32 with 172, 342, 682, 1364, 5454. With the place in use unlocated and a used place located, the used place's latitude is the one used. With no located place, `[]`.
    - `test_copy_request_for_each_choice`: `none` → `{"location": "none", "rounded_rows": False, "places": []}`; `approximate` 4 at the docs' point → one place `{survey_id, 45.5225, -122.6925, 340}` and `rounded_rows` true; `approximate` 32 → `rounded_rows` false and radius 2719; `exact` → the point and `rounded_rows` true. A planned place is in none of them.
    - `test_download_posts_the_request_and_answers_a_link(choice)`: the fake holds one request equal to `copy_request`'s under the link's ticket; the URL matches `^/storefiles\?files=tmdb-copy-[0-9a-f]{32}&tm_token=[A-Za-z0-9_-]+$`; `cache-control: no-store`; the audit detail is item 5's.
    - `test_an_approximate_copy_with_no_located_place_is_the_database_as_it_is`: 200, the request's places are `[]`.
    - `test_an_exact_copy_needs_a_located_place`: 409 `no_exact_locations`, no request kept, no grant, no audit row.
    - `test_download_refuses_a_body_it_does_not_know(body)`: no body, `{"location": "rounded"}`, `{"location": "approximate", "size": 3}`: 422, nothing kept.
    - `test_download_makes_no_link_when_node_red_refuses_the_request(error)`: for `unreachable`, `refused`, and a 404 from older flows: 502 `nodered_error`, the message starts "The download wasn't started.", no grant, no audit row.
    - `test_download_and_preview_are_admin_only`.
    - `test_preview_shows_the_rows_for_each_choice`: at the docs' point, size 4: `deployment` `[[id, 45.52, -122.69, 2]]` and `survey_approximate_location` `[[id, 45.5225, -122.6925, 340]]`; size 32 and `none`: `[[id, None, None, None]]`; `exact`: the exact row. With five located places, three are shown, the one in use first, and `more_places` is 2.
    - `test_preview_writes_no_audit_row_and_keeps_nothing`.
    - `test_no_coordinate_ticket_or_token_reaches_a_log_line_or_an_audit_row`, with `caplog`, over a download and a preview of each kind.
  - `test_api_auth.py`: the copy link's verify test uses the new route and name.
  - `test_redact.py`: both ticket names are hidden, with the name before the ticket kept.
  - `test_nodered_adapter.py`, `test_fake_nodered.py`: `keep_copy` posts the body to `/database/copy`; the fake refuses what the node refuses.
  - `script/tests/test_node_red_flows.py`:
    - `test_the_preview_shows_what_the_writer_writes(location, size)` for all seven choices: `copy_request` for a place at the docs' point is run through Task 5's validator and writer on a copy whose rows are stored at 45.52, -122.69; the copy's `deployment` location columns and its added table's rows for the place equal `preview`'s tables.
    - `test_the_control_app_names_the_copys_tables_as_the_writer_does`: `APPROXIMATE_TABLE` and `EXACT_TABLE` are in the writer's code. `test_the_control_app_names_the_database_as_the_download_flow_does` goes.
    - `test_the_fake_refuses_what_the_validator_refuses`: Task 5's refusal cases through `FakeNodeRed.keep_copy`.
  - `test_openapi_document.py`: the preview path is declared; the copy's old path isn't.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write it.** `sharing/router.py`'s and `download.py`'s header comments say what the one route does now.
- [ ] **Step 4: Regenerate the API files;** `fake-api.ts`'s `DOWNLOAD_FACTS` gains `areas` (the five sizes at 45.0's widths) and a `COPY_PREVIEW`; make the card's one-line change and its spec's two route tests follow. Run the UI's build and tests. PASS.
- [ ] **Step 5: Run** `python -m pytest tm-control/backend/tests script/tests`, and the backend suite under Python 3.13 or older. PASS.
- [ ] **Step 6: Commit** ("Ask one route for a copy of the database, with the location it carries").

### Task 6b: The fixes from the review of Tasks 1 to 6

Added 2026-11-28. The review is `review-tasks1-6.md` in the build's ledger; its finding numbers are in brackets below. Three commits, in this order.

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/download.py`, `modules/sharing/router.py`, `modules/location/router.py` (its header comment), `fake.py` (only if `FakeNodeRed.deployments` lacks a key the flows' query returns)
- Modify: `container/node-red-tm/data/flows.json` (the upload gate's header comment line, by script)
- Modify: `tm-control/ui/src/api/openapi.json`, `schema.d.ts`, `tm-control/ui/tests/fake-api.ts` (only if the API files change)
- Test: `tm-control/backend/tests/test_api_sharing_download.py`, `test_square.py`, `test_location_config.py`, `script/tests/test_node_red_flows.py`

**Interfaces:**
- Produces, `download.py`:
  - `shown(places: list[Survey], in_use: str | None) -> list[Survey]`: the first `PREVIEW_PLACES`, the one in use first.
  - `stored_rows(nodered, places: list[Survey]) -> dict[str, list[tuple[float | None, float | None, int | None]]]`: for each place, `nodered.deployments(place.id)`, each row cut to `(lat, lon, location_precision)` (a finite number or None; a whole number that is not a `bool`, or None), the different values only, the newest row's first; an empty list for a place with no row. A `NodeRedError` is raised on.
  - `preview(places, in_use, location, size, rows) -> CopyPreview`, where `rows` is `stored_rows`' answer for `shown(places, in_use)`: item 7's rows. `deployment` holds, for each place shown, `[survey_id, lat, lon, location_precision]` for each stored value, or the one row `[survey_id, None, None, None]` when the request's `rounded_rows` is false and the place has a row. The added table holds the request's places that have a row. `more_places` is as before. `STORED_PRECISION` goes.
  - `Size` and `QuerySize` refuse a `bool`, a number with a fraction part, and `8.0` in a body; the query refuses text that is not one of `1`, `2`, `4`, `8`, `32` exactly (so `08`).
- Produces, `sharing/router.py`: the preview route reads `stored_rows` after the reconcile, and answers a `NodeRedError` as item 7 says, with `NODERED_MESSAGES`' words and no prefix.
- `CopyPreview`'s shape doesn't change, so Task 8 consumes it as written; a place can now have more than one `deployment` row, or none.

- [ ] **Step 1: The preview reads the stored rows [1].** Write the failing tests, then the change.
  - `test_api_sharing_download.py`, with the fake's rows set by hand for the place in use at the docs' point:
    - `test_preview_shows_the_rows_the_database_holds(case)`: rows stored before the place had a location → `deployment` `[[id, None, None, None]]` and, at size 8, the added table's row all the same; rows at 1 place (45.5, -122.7, the values the UI fixtures already use) → `[[id, 45.5, -122.7, 1]]`; rows at two stored values → two rows, the newest's first; no row for the place → no row in either table.
    - `test_an_emptied_preview_shows_one_empty_row_for_a_place_the_database_names` for `none` and size 32.
    - `test_preview_says_so_when_node_red_does_not_answer(error)` for `unreachable` and `refused`: 502 `nodered_error`, the message is `NODERED_MESSAGES`' own, and no coordinate is in it.
    - `test_preview_shows_the_rows_for_each_choice` and the three-places tests follow the new rows.
  - `script/tests/test_node_red_flows.py`: `test_the_preview_shows_what_the_writer_writes` runs for each of the seven choices over four databases: the row stored at 45.52, -122.69, 2; stored with no location; stored at 1 place; and no row for the place. `rows` comes from running the SQL of "read survey deployments" (`5d5d7f4aabe982c2`) on the fixture, so the preview is fed what Node-RED would answer. The copy's `deployment` location columns for the place, with repeats dropped, and its added table's rows equal the preview's.
  - Commit ("Show the rows the database holds in what a copy holds").
- [ ] **Step 2: Refuse a size that isn't one of the five as written [3].** `test_download_refuses_a_body_it_does_not_know` gains `{"location": "approximate", "size": true}`, `8.0`, and `1.5`; the preview's refusals gain `size=08` and `size=8.0`. Regenerate the API files if the schema changed. Commit ("Refuse a size that is not a whole number of the five").
- [ ] **Step 3: Tests and comments.**
  - [2] `test_download_reads_the_places_after_the_reconcile` and the same for the preview: a place a hand edit to `config.yml` made since the last read is in the request the fake keeps, and in the preview. `test_download_answers_a_config_that_cannot_be_saved_as_the_location_page_does`.
  - [4] `location/router.py`'s header reads "(and the deployment id)"; `download.py`'s comment on `facts` names `POST /sharing/download`; the upload gate's over-long header line is wrapped (by script; the function's code doesn't change).
  - [5] `test_engine_rounds_halves_away_from_zero` uses 0.125, -0.125 (0.13, -0.13).
  - Parked: `test_refuses` gains `lon` None and a string, a `bool` latitude, and `-inf`; `test_location_accepts_the_values_the_engine_accepts` loses its `database_precision` cases.
  - Commit ("Pin the reconcile before a download, and tidy after the review").
- [ ] **Step 4: Run** `python -m pytest container/node-red-tm/schema/tests script/tests tm-control/backend/tests`, the backend suite under Python 3.13 or older, the UI's build and tests, and the JSON check. PASS.

### Task 7: The control

**Files:**
- Create: `tm-control/ui/src/components/LocationChoice.vue`, `AreaSample.vue`, `areas.ts`, `tm-control/ui/tests/location-choice.spec.ts`, `area-sample.spec.ts`, `areas.spec.ts`
- Modify: `tm-control/ui/README.md`

**Interfaces:**
- Produces, `areas.ts`:
  - `type Choice = { location: 'none' | 'approximate' | 'exact'; size: 1 | 2 | 4 | 8 | 32 }`
  - `areaWords(acrossM: number, unit: 'ft' | 'm'): string`: miles to two decimals under 0.5 mi, else to one decimal; metric as metres to the nearest 10 under 1000 m, else kilometres to one decimal; the unit's own first, the other in parentheses.
  - `homesInside(acrossM: number): number`: on the sample's grid, the lots whose centre is within `acrossM / 2` of the centre of a block. The grid, in metres: blocks 100 wide and 200 long, 20 m of street between them (a block every 120 east to west and every 220 north to south), each block two columns of ten lots, a lot 50 deep and 20 wide.
  - `homesWords(count: number): string`: two significant figures, with a thousands comma.
- Produces, `AreaSample.vue`: props `acrossM: number`, `unit: 'ft' | 'm'`. One SVG, `role="img"`, labelled by item 9's caption, which also shows under it. The view is a square 1.25 times `acrossM` on a side; blocks always; lots only when a lot's short side is at least 3 px in a 320 px view; the circle outlined and lightly filled; nothing marks its centre. Colours are the theme's.
- Produces, `LocationChoice.vue`:
  - `v-model: Choice`; `v-model:detailsOpen: boolean`.
  - Props: `areas: AreaSize[]`, `unit: 'ft' | 'm'`, `noneNote: string`, `areaNote: string`, `noSizesNote: string`, `exactOff?: string`, `detailsTitle: string`, `disabled?: boolean`.
  - A radio group of item 9's three choices (`noneNote` in the parentheses). Under the approximate choice, when it is chosen: with `areas`, the label "Area size", one button for each size showing `areaWords`, `areaNote`, and the sample for the chosen size; with no `areas`, `noSizesNote` alone. `exactOff`, when set, turns the exact choice off and shows under it. A closed panel titled `detailsTitle` holds the default slot.
  - Picking a size also chooses approximate. The size is kept when another choice is picked, so coming back shows the same size.

- [ ] **Step 1: Show the maintainer item 9's words, the sample's drawing as a rough picture, and the design note, and stop.** The note, for the UI README: why one control and where PR 2 uses it; that sizes are buttons, not a slider, because only five exist; why the sample is drawn and has no mark at its centre; that widths come from the API; that the caption's count is of a made-up grid. Take his edits into item 9 before any test is written.
- [ ] **Step 2: Write the failing tests.**
  - `areas.spec.ts`: `areaWords` gives, for feet, "0.11 mi (170 m)", "0.21 mi (340 m)", "0.42 mi (680 m)", "0.8 mi (1.4 km)", "3.4 mi (5.4 km)" for 170, 340, 680, 1360, 5438, and for metres "170 m (0.11 mi)" and "1.4 km (0.8 mi)". `homesInside` gives 16, 68, 276, 1092, 17596 for the same five. `homesWords` gives "16", "68", "280", "1,100", "18,000".
  - `area-sample.spec.ts`: `draws lots under a small circle and only blocks under the largest`; `marks no centre` (the SVG has one circle, and no element at the view's centre other than it); `says how wide the circle is and how many homes fit`.
  - `location-choice.spec.ts`: `shows the three choices with this spot's note`; `shows the sizes and the sample only for an approximate location`; `labels each size in both units, the remembered one first`; `choosing a size chooses an approximate location`; `keeps the size when another choice is picked and picked back`; `shows the reason and no sizes when there are none`; `turns the exact choice off with its reason`; `keeps a chosen exact location usable when it is turned off` (so it can be left); `opens and closes the details`; `turns everything off when disabled`.
- [ ] **Step 3: Run them.** They fail.
- [ ] **Step 4: Write `areas.ts`, the sample, and the control.**
- [ ] **Step 5: Run** the UI's build and tests. PASS.
- [ ] **Step 6: Commit** ("Add the control for the location that leaves the device").

### Task 8: The card asks what location the copy carries

**Files:**
- Modify: `tm-control/ui/src/modules/sharing/DownloadCard.vue`, `tm-control/ui/tests/download-card.spec.ts`, `sharing-page.spec.ts`, `fake-api.ts`, `tm-control/ui/README.md`

**Interfaces:**
- Consumes: Task 6's `DownloadFacts.areas`, `POST /api/v1/sharing/download`, `GET /api/v1/sharing/download/preview`, `CopyPreview`; Task 7's `LocationChoice`, `areaWords`, `Choice`; `savedUnit()` from `modules/location/lengths.ts`.
- Produces: the card with the control in the box's place, started at `{location: 'approximate', size: 8}`; item 9's notes passed as props; `exactOff` set when `facts.exact_places` is 0; the question's title and paragraphs for the choice; the one request; the file name in the note for the kind. Under the control, "What this copy holds": item 9's sentence, then each of the preview's tables as a small table (its name as a caption, a dash for an empty cell; a place can have several `deployment` rows, or none), then "and {n} more places". The preview is asked when the section opens and again when the choice changes while it is open; a failure shows the API's message in the section and leaves the rest of the card working. The choice, the error, and "started" stay the card's own state.

- [ ] **Step 1: Write the failing tests** in `download-card.spec.ts`, replacing the box's.
  - `starts at an approximate location of the database's own size`
  - `offers no sizes and no exact copy when no place has a location`
  - `asks before a download, in words for the choice(choice)`, for none, size 8, size 4, size 32, and exact: the title and the paragraphs of item 9; no request yet.
  - `sends nothing when the question is cancelled`
  - `asks the one route with the choice and opens its link(choice)`: one `POST /api/v1/sharing/download` whose body is the choice; `openDownload` once; the note names the kind's file.
  - `keeps Download and the control off after a download has started`
  - `shows the API's message and opens nothing when the download can't start`, for a 502 and for the 409.
  - `asks what the copy holds only when the section is opened`
  - `shows the rows the copy would hold, with a dash for an empty cell`
  - `asks again when the choice changes while the section is open`
  - `says how many more places the copy holds`
  - `keeps the card working when the preview can't be read`
  - In `sharing-page.spec.ts`: `keeps the choice when the page reads the state again` replaces the tick's test.
- [ ] **Step 2: Run them.** They fail.
- [ ] **Step 3: Rewrite the card.** Its header comment says what it asks and where the copy's kinds are made. The README's notes on the card follow.
- [ ] **Step 4: Run** the UI's build and tests. PASS.
- [ ] **Step 5: Screenshots in fake mode** at 375 px and 1280 px: the card as it opens, each of the five sizes' samples, "What this copy holds" open for size 4 and for No location, each question, and the card with no located place. Retake `docs/assets/images/sharing-page.png` and `location-page.png` at the widths the old ones have.
- [ ] **Step 6: Commit** ("Choose the location a downloaded copy carries").

### Task 8b: The choices' notes under them, and the question's bold

Added 2026-11-29 (Decision 18), after Task 9 was built; it goes on top of Task 9's last commit.

**Files:**
- Modify: `tm-control/ui/src/components/LocationChoice.vue`, `tm-control/ui/src/modules/sharing/DownloadCard.vue`, `tm-control/ui/src/components/ConfirmDialog.vue` (only if it can't show a bold part as it is), `tm-control/ui/README.md`
- Modify: `docs/use/sharing.md` (wherever it quotes a choice with its brackets), `docs/assets/images/sharing-page.png` (retaken), `design/plans/2026-11-28-map-area-download-choice.md` (the public copy gains Decision 18, item 9's changes, and this task)
- Test: `tm-control/ui/tests/location-choice.spec.ts`, `download-card.spec.ts`, `confirm-dialog.spec.ts` (if it changes)

**Interfaces:**
- `LocationChoice.vue`: the three radios' labels are "No location", "An approximate location", "The exact location". `noneNote` is now the whole note under No location (the card passes item 9's sentence); the note under the exact choice is the control's own. When `exactOff` is set, the reason shows under the exact choice's note.
- The question's paragraphs carry their bold parts as data (text and bold pieces), never as HTML: no `v-html`.

- [ ] **Step 1: Write the failing tests.** `location-choice.spec.ts`: `shows each choice's note under it, not in brackets` (for none and exact; the label has no bracket); `shows the exact choice's reason under its note when it is off`. `download-card.spec.ts`: `puts in bold the part of the question that changes with the choice(choice)` for none, size 8, size 4, size 32, and exact: the bold pieces are item 9's, and each paragraph's text is unchanged.
- [ ] **Step 2: Run them.** They fail.
- [ ] **Step 3: Write it.** The README's notes on the control and the card follow.
- [ ] **Step 4: Screenshots in fake mode** at 375 px: the card as it opens, the No location and exact choices, each of the five questions. Retake `docs/assets/images/sharing-page.png` as before.
- [ ] **Step 5: Docs and the public plan copy.** `sharing.md` quotes the choices as the page shows them now. The public copy takes Decision 18, item 9's two changes, and this task, and nothing private.
- [ ] **Step 6: Run** the UI's build and tests, and `mkdocs build --strict`. PASS.
- [ ] **Step 7: Commit** ("Put the choices' notes under them, and the choice's words in bold").

### Task 9: Docs, device tests, the public spec, and the plan's public copy

**Files:**
- Modify: `docs/use/location.md`, `docs/use/sharing.md`, `docs/configuration/node-red-config.md`, `docs/data-and-payloads/data-overview.md`, `docs/build-your-own-device-diy/update.md`, `docs/development/tm-control.md`, `docs/ui/database.md`, `CLAUDE.md`, `design/specs/2026-10-26-location-privacy-design.md`
- Modify: `script/devpi/tests/test_web.py`, `script/devpi/README.md` (if it lists the changed tests)
- Create: `design/plans/2026-11-28-map-area-download-choice.md`

- [ ] **Step 1: The device tests.**
  - The two checks of `precision` in `GET /surveys` become: the state has no `precision`, and `config.yml` on a `pii_free` unit has no `database_precision`.
  - `test_the_precision_routes_are_gone(address, admin_session, host)`: `PUT /api/v1/surveys/precision` is refused, and on the Pi `POST /tm-internal/deployments/precision` with the token answers 404.
  - `test_the_sharing_download_is_for_admins`: a viewer's `POST /sharing/download` and `GET /sharing/download/preview` are `(403, ADMIN_ONLY)`; the admin's `download.areas` is five sizes with widths that grow, or empty when `exact_places` is 0.
  - `test_a_copy_holds_the_location_that_was_chosen(choice, …)`, on `pii_free` units only, replacing `test_a_database_copy_holds_exact_locations_and_the_database_does_not`, for `none`, `approximate` 4, `approximate` 32, and `exact`: the archive's name ends with the kind's, and only counts leave the Pi, as in the test it replaces: the rows of `deployment` with a `lat`, the rows of the added table, and, for approximate, the added table's rows whose `radius_m` is above 0. The emptied kinds have no `deployment` row with a `lat`; `none` has no added table. Afterwards the live database has as many rows with a `lat` as before and no added table.
  - `test_a_download_link_works_once_without_the_cookie` for the Sharing route, and `test_diagnostics_hides_a_database_copy_ticket`, use `tmdb-copy-`.
- [ ] **Step 2: `docs/use/sharing.md`.**
  - "Download your data" describes the control: the three choices, what each puts in the file, the sizes with the docs' example widths, the sample, "What this copy holds", and the three file names.
  - "Include each place's exact location" becomes "Choose the location in the copy", with the old anchor's links fixed, and keeps the exact copy's warning.
  - "What the copy adds" gains the approximate table and view, with a query like the exact one's, and says what a No location copy and the largest size leave out.
  - The "Share data" row loses "unless you chose another precision". Nothing else in the upload's section changes: the server's choice is PR 2's.
- [ ] **Step 3: The other pages.**
  - `location.md`: "Choose the precision" goes, with every link to its anchor (in `sharing.md` and `node-red-config.md` too). "Places and deployments", "The Location page", "Correct a wrong location or heading", and "What leaves the device" say the database stores about 1 km, and how to keep a location out of the data: enter none, or choose No location for a copy. The screenshot's alt text loses the Precision section.
  - `node-red-config.md`: the `database_precision` row, the paragraph on lowering and raising it, and its sentences in "Edit the location by hand" go; `lat` says the database stores it rounded to 2 decimal places.
  - `data-overview.md`: `location_precision` is 2, or empty with no coordinates, and a row from before this change can hold 1; "The exact location in a database copy" becomes "The location in a database copy", with the three kinds.
  - `update.md`: the installer removes `database_precision`; the two later mentions go.
  - `database.md`: the sentence that points to the Sharing page names the choice.
  - `tm-control.md`: the Location module's routes and internal endpoints lose the precision; the copy's section, the download links, the Sharing module's table (`areas`, the body, the preview), `square.py`, and the migrate paragraph follow.
  - `CLAUDE.md`: the `tm-control/` bullet's Location clause; "Overwrite semantics" (migrate removes the key); the download-links bullet; the `ui-database` paragraph (the request, the three kinds, the names, `secure_delete`); the internal endpoints' list; the gate's sentence on rounding.
- [ ] **Step 4: The public spec,** `design/specs/2026-10-26-location-privacy-design.md`: section "2. Precision" gets a dated note at its top that the setting was removed before any release and the database stores 2 places or nothing, with the reason in two sentences, and which of the section's bullets no longer hold (the setting, lowering it, and `database_precision` in the lists of `config.yml` keys). The bullets stay as the record of what was decided then. Goal 2's sentence says a location is kept out of what leaves by choosing No location there, or out of the database by entering none. Decisions 5 to 7 are not touched: they are PR 2's.
- [ ] **Step 5: The plan's public copy:** this file without its closing notes and without the kickoff prompts.
- [ ] **Step 6: Run** every off-device check and `mkdocs build --strict`. PASS.
- [ ] **Step 7: Commit** the device tests, then the docs and the spec, then the plan's copy.

### Task 10: Pi plan and the PR

- [ ] **Step 1: Pi plan,** as a logged `tmdev check` on a bench unit marked `pii_free`. Frigate's detection stays off throughout; say so in the check.
  1. Before the deploy, on the unit as it is (a `dev` build): choose **About 10 km** on the Location page, so `config.yml` holds `database_precision: '1'` and the open rows are at 1 place. Note the count of rows at 1.
  2. The whole installer (`tmdev deploy <host>`, no `-t`). Its output names "removed deployment.database_precision"; `config.yml` has no such key and a backup is beside it; Node-RED started; the device suite passes.
  3. The rows noted in item 1 are still at 1 place. Deploy to a planned place with a location: its new rows are at 2 places.
  4. The Location page has no Precision section and shows the stored location to two places.
  5. Sharing, Download as the card opens: the archive's name ends `_tmdb-approximate-locations.tar.gz`; `deployment` in it equals the device's; `survey_approximate_location` has as many rows as the card's count of places.
  6. Reload, the smallest size, open "What this copy holds", then Download: the file's rows for the place in use are the ones the section showed, and so are the rows of the place used before it, which are at 1 place (item 1).
  7. Reload, the largest size: every `deployment` row in the file has no `lat`, `lon`, or `location_precision`, and keeps its `timezone`; the table is there.
  8. Reload, No location: the name ends `_tmdb-no-locations.tar.gz`; no row has a `lat`; no table was added.
  9. Reload, the exact location: the warning shows; the name ends `_tmdb-exact-locations.tar.gz`; the table and view are as before this change.
  10. After items 5 to 9: the device's `tmdb.sqlite` still holds its rows' locations and no added table; five `sharing.download` audit rows with the kinds and counts, and no coordinate.
  11. `sudo systemctl stop node-red-tm.service`, then Download: the message is on the card and the browser stays on the page. Start the service again.
  12. The Dashboard's Data export page still downloads `_tmdb.tar.gz`, with no added table.
  13. In **Download diagnostics**, every `tm_token=` value and every `tmdb-copy-` ticket from the items above is redacted.
  14. **Manual, the maintainer's:** on a phone, the samples for the five sizes at 375 px; on an Android phone in the sign-in window on the unit's hotspot, a download of each kind saves.
- [ ] **Step 2: Every off-device check once more** on the final branch; `git grep` the branch for the name of any repository other than this one, issue numbers from outside this repository, device names, and any coordinate that isn't allowed.
- [ ] **Step 3: The PR's text,** the template filled in, "Closes" this PR's issue.
  - Title: `map-area PR 1: One precision, and the location a downloaded copy carries`.
  - First body line: `Series: map-area PR 1 of 3 · stacked on dev · next: PR 2, a device default, what the server receives, and how each place shows on the public map · map: #397`.
  - The release note: "The Precision setting is gone: the database stores each place's location rounded to about 1 km, or nothing for a place with no location. **Download your data** on the Sharing page now asks what location the copy carries: none, an approximate location with an area size you choose, or the exact location. A closed section shows the rows the copy would hold before you download it. A device that was set to about 10 km or to no location stores about 1 km from its next deployment; rows already stored stay as they are."
  - Also: the Docs list; the screenshots; the Pi plan's results; the limits (widths are for one latitude; the sample is made up; a row stored at 1 place stays, and a row that started before its place had a location holds none until the next deployment; north of about 55° a square's corner can be 1 to 5 m outside its circle, because the radius uses one length for a degree; the unread `device` row; two downloads at once behave as before, #328); and the AI-assistance section.
  - The maintainer reads the commit messages and the PR text before any push.

## Later

- **PR 2** uses the control for the server's choice and each place's map display, adds the device default and its "same as the default" line, the real map under a circle, and "What is sent". Its migration removes the unread `device` row.
- **A check that an area is one of the squares** (`is_area`), for whoever receives one. Not needed on the device in this PR.
- **Pictures in the archive** (data-pack PR 4) add a flag to this plan's copy request.
- **The area as four corners** beside the centre and radius.
- **The two size-32 squares at 0°.** The rule mirrors at the equator and the prime meridian, so the first size-32 square on each side runs 0.005° past zero and the two overlap. A check of areas (`is_area`, the map's) must take both.
