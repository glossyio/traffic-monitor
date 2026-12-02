# map-area PR 2a: What the server receives

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Series:** `map-area`, five planned. PR 1 is merged (#406). The design's PR 2 is split in three (the maintainer, 2026-12-01): **PR 2a** is this plan; **PR 2b** = a device default and the Sharing page by who sees what; **PR 2c** = how each place shows on the public map (planned after this one merges). PR 3 = the map choices in a downloaded copy, and sharing by file.

**Goal:** The Sharing page asks one question about the server, "what location does it receive", with the control the download card has: no location, an approximate location with an area size, or the exact location. A closed section shows what is sent, with this device's values. The upload's attributes take the shape the server's side will read, the public map's included, though the map stays "Not live yet".

**Architecture:**
- **The control app decides, Node-RED passes on.** The control app records the choice, works out the area of the place in use with `square.py`, and writes both into `config.yml`'s `sharing:` block. The upload gate does no geometry: it empties rows, passes an area on after a check of its shape, and sends the exact point as it does today.
- **One record.** The choice is a row in `sharing_consents`, with the notice's version, as the two boxes are today. The block in `config.yml` is always a copy of the record and of the place the file names, never the other way round.
- **What is sent is shown from the same values.** A route answers the location parts of the upload for a choice not yet saved, and a test passes the same inputs through the gate and compares the two.

**Tech Stack:** Node-RED 5.0.10 function nodes (JavaScript in `flows.json`), Python (FastAPI, pydantic 2, ruamel.yaml; no new dependency), Vue 3 + Vuetify 3 + TypeScript (Vitest, jsdom; no new package), pytest with the function-node harness in `script/tests/test_node_red_flows.py`, the device tests in `script/devpi/tests`, Material for MkDocs.

**Spec:** "What it must do" below. It follows the design for the map area and the location on the Sharing page.

**Repo:** `glossyio/traffic-monitor`, on `feature/map-area-server-location/398` off `dev`. #398 is this PR's issue, a sub-issue of the series' parent, #397; PR 2b's is #413 and PR 2c's is #414. All paths below are relative to the repo root.

**Status:** written 2026-12-01 against `dev` at `42b7daa2` (#406 and its follow-up #412 merged). The state database's last migration on `dev` is 12 (`update_runs`). No public PR is open. Built and not pushed:
- **data-pack PR 4** (#410): `modules/sharing/download.py` and `router.py` (the download's body gains `pictures` and `looked`), `DownloadCard.vue`, the copy's nodes in `flows.json` (not the gate), `fake.py`, `docs/use/sharing.md`, the API files.
- **radar-aim PR 3b** (#380): **state migration 13** (three columns of `survey_sensors` renamed), `upload-lists.json`, `examples.ts`, `sharing-form.spec.ts`, `location/router.py`, `flows.json`. This plan adds a state migration too: whichever merges second takes the next number.
- **tmupdate PR 6** (#409): the installer only. No overlap.
- Whichever merges second rebases. `flows.json` and the API files are never merged by hand: redo the edits by script and regenerate.

**Size** (estimates): about 45 files, +2,400 to 2,900 and −450 lines, more than half tests and docs. To maintain afterwards: one more consent with a level; three more keys in the block; a gate that no longer rounds a point of its own; one preview route and the test that holds it to the gate.

**Decisions.** The maintainer's are marked. The rest are calls made while writing this; the maintainer took them on 2026-12-01 ("go with your recommendations") and they stay open to change.

1. **One control wherever a location leaves the device, and each spot answers its own question (maintainer, the design).** The server's is one choice for the device.
2. **The exact location is never a default and never arrives already selected (the design).** A new server, an upload turned off and on again, and a missing `sharing:` block all end at a coarser choice.
3. **The design's PR 2 is three pull requests (maintainer, 2026-12-01).** This one holds everything the release, Node-RED, and the server's side depend on.
4. **The whole upload contract is here:** `sharing.public_map` as true or false, `public_places`, and the gate's rules for both are built and tested in this PR, though the control app lists no place until PR 2c.
5. **The server's choice is a `location` row in `sharing_consents`,** with two new columns, `level` and `size`. The old `exact_location` rows stay as history and are read only for a server that has no `location` row yet: granted reads as exact. Nothing writes them any more.
6. **With no location choice in force, an upload that is on sends what it sends today:** the rows as the database stores them, which in the control's words is an approximate location at the database's own size (size 8). That covers a unit from before this change, an upload turned on by hand in `config.yml`, and a server someone pointed the file at. Such a unit already asks for a review. The migration writes no row for it.
7. **Turning the upload off, or changing the server, withdraws the choice,** as it withdraws the exact location today. The form then starts at size 8 again (PR 2b: at the default). A missing `sharing:` block next to an upload that is on withdraws a choice finer than size 8, and the public map, as today's rule 4 does.
8. **The gate empties the rows only when the block was made for the server in use and doesn't say `rounded_rows: true`.** With no block, or a block for another server, the rows go as stored, which is today's documented rule ("a device without a `sharing` section shares the rounded location only").
9. **The area in the block is worked out from the place the file names,** and written in the same save as a deploy or a location correction, so Node-RED never loads a new place beside the old place's area. As a second check, the gate leaves out an `approximate_location` whose `survey_id` isn't the file's.
10. **Choosing a more exact level needs the notice read under the same rule as adding a choice today:** only when Share data is being turned on, or the notice has changed since it was read. The order, coarse to exact: none; approximate at 32, 8, 4, 2, 1; exact.
11. **The notice gets a new version, `2026-12`.** It says what the three levels send, and its "unless you chose otherwise on the Location page" goes. Its words are the maintainer's: Task 1 stops for them. The public map section stays "Not offered yet."
12. **"What is sent" reads the stored rows,** as "What this copy holds" does: the open deployment rows of the place in use, through Node-RED, never worked out from the place. It shows numbers; the upload carries the same values as text.
13. **No handling for a development unit's old block.** A bench unit that shares has `exact_location:` in its block and no `rounded_rows:`. After the update its rows go out without coordinates until the control app next follows the file (the first load of the Status, Location, or Sharing page), which rewrites the block and sends the rows again. No released unit has a block.
14. **The area is in the block only while Share data is on.** With the upload off the block says `location: approximate`, `rounded_rows: true`, and no area, so a deploy on a unit that doesn't share rewrites nothing.
15. **The widths the form shows are the download card's** (`download.areas` in `GET /sharing`), which only an admin gets. The form is for admins only.
16. **`sharing.update` audit rows name `location` among the changed fields, never a level or a size,** as they name the other fields today.
17. **The Pi plan reads what the unit sent from a catcher on the dev machine,** set as the unit's own server over http, with a placeholder token and the place at the docs' example point. The exact location, which goes only over https, is the maintainer's manual item.
18. **Plate Recognizer is shelved and is the exception here:** nothing in this plan touches it.

## What it must do

Words in quotes are drafts until Task 1's stop; after it they are fixed. `{width}` is an area's width in both units, such as "0.42 mi (680 m)", from `areaWords`.

1. **The choice.** On the Sharing form, under "What this device shares", the box "Share the exact location" becomes the control, headed "Location the server receives". It is one choice for the device, for the server in use.
   - It starts at the choice in force for the server. With none in force it starts at an approximate location, size 8.
   - With Share data off, the control is off, with "Turn on Share data first."
   - The exact choice is off, with its reason, for an own server over http: "The exact location is only sent over https." A chosen exact location stays usable, so it can be left.
   - With no area to show (no place the device has been at has a location), in place of the sizes: "No place this device has been at has a location yet, so no area is sent."
   - Under the control while the place in use has no location: "Nothing is sent until the place in use has a location."
   - The notes: under No location, "Sent without coordinates; this device's database still stores about 1 km, or 0.6 mi."; under the sizes, "The server receives an area this size for the place in use. The device is somewhere in it, and can be near its edge. Widths are for this device's latitude."; under the exact choice, the control's own "Whoever receives it has the device's exact spot."
   - Under the control while a choice is in force: "Chosen {how long ago}."
   - The Share data box's sentence loses its location clause: "Counts, speeds, radar and air-quality readings, and system health. Turning this off stops all uploads."
2. **What each choice sends.** `lat`, `lon`, and `location_precision` in a deployment row keep one meaning: the location rounded to about 1 km, or empty.

   | Choice | Deployment rows (the attribute's and the telemetry's) | Beside them |
   |---|---|---|
   | No location | emptied | nothing |
   | Approximate, size 1, 2, 4, or 8 | as stored | `approximate_location` |
   | Approximate, size 32 | emptied | `approximate_location` |
   | The exact location | as stored | `exact_location`, over https only, as today |

   - `approximate_location` is `{survey_id, lat, lon, radius_m}`: the area of the chosen size that holds the place in use, from `square.area`. It is sent only while the place in use has a location.
   - An emptied row has `lat` and `lon` as a row with no location has them today (an empty text where the row holds text, null where it holds a number), and `location_precision` null where the row carries it.
   - `consents` becomes `{share_data: true, location: "none" | "approximate" | "exact", public_map: true | false, notice_version, target}`. For a server the block wasn't made for, `location` is `"approximate"` (the rows as stored), `public_map` false, and the last two null.
   - `public_map` becomes `{places: {<survey_id>: {mode: "area" | "block", lat, lon, radius_m}}}` while the map is on for the server in use, and `{}` otherwise. Until PR 2c the list is empty.
3. **The record.** `sharing_consents` takes a consent named `location`, with `level` (`none`, `approximate`, `exact`) and `size` (one of the five, for approximate only). A granted row is the choice in force; a withdrawal keeps the level it withdraws, as it keeps the notice's version.
   - Read for a server: the newest `location` row when it is granted. With no `location` row at all, a granted `exact_location` row reads as exact. Otherwise no choice is in force.
   - The migration rebuilds `sharing_consents` for the wider CHECK and the two columns, keeps every row with its id, and deletes the unread `device` row `database_precision`.
4. **Saving** (`PUT /api/v1/sharing`). The body's `exact_location` becomes `location` and `size` (default 8; kept only for approximate); `public_map` becomes true or false.
   - Refused: exact with Share data off (422, "Turn on Share data first.", field `location`); exact over http (422, "The exact location is only sent over https.", field `location`); the map as today.
   - The notice (Traffic Monitor's server, upload on) is needed when the save turns Share data on, turns the map on, or chooses a more exact level than the one in force (size 8 when none is), under Decision 10's rule. A save that keeps or coarsens never needs it.
   - With the upload on, a level that differs from the one in force records one granted `location` row; an unchanged one records none, except under a newly read notice, as the other choices do. With the upload off, a level in force is withdrawn.
   - Changing the server withdraws every choice for the old one. The dialog asks when the old server has a level in force or the map on: "Changing the server starts its choices again: what it receives goes back to the default, and the public map is turned off."
5. **`config.yml`.** The block's keys, in this order: `target`, `host`, `location`, `rounded_rows`, `approximate_location`, `public_map`, `public_places`, `notice_version`.

   ```yaml
   sharing:
     target: maintainer
     host: tb.roadwaybiome.com
     location: approximate
     rounded_rows: true
     approximate_location: {survey_id: 3f9a1c2e-si, lat: 45.5225, lon: -122.6925, radius_m: 340}
     public_map: false
     public_places: {}
     notice_version: '2026-12'
   ```

   - `location` is the level in force, or `approximate` when none is (Decision 6). `rounded_rows` is false for No location and for size 32, else true.
   - `approximate_location` is empty unless Share data is granted, the level is approximate, and the file's `deployment` block has a survey id and a point.
   - The follow step keeps the block equal to the record and the file's place on every reconcile, as today. A hand edit grants nothing and is written back. A block in the old shape is rewritten at the first follow, and its `exact_location` key is removed.
   - A deploy and a location correction of the place in use write the block in the same save as their own change.
6. **The gate.** "The choices count" means, as today, that the block's `host` is the upload's host by the host rule.
   - Rows: emptied when the choices count and `location` is `none` or `rounded_rows` is not `true`. Otherwise each row is re-rounded to its own `location_precision`, never past 2, as today.
   - `approximate_location`: sent as given, as `{survey_id, lat, lon, radius_m}`, only when the choices count, `location` is `approximate`, its shape is right, and its `survey_id` is the file's `deployment.survey_id`. Otherwise `{}`, with one warning that names the reason and no value. The shape: a survey id of the form `<8 hex>-si`; a latitude from −90 to 90 and a longitude from −180 to 180, as numbers; `radius_m` a whole number from 1 to 5000.
   - `exact_location`: as today, while the choices count and `location` is `exact`.
   - `public_map`: `{places}` while the choices count and `public_map` is `true`, else `{}`. An area entry goes after the same check of its key and shape. A block entry goes only while `location` is `exact` and the upload is https, and is otherwise left out with one warning. An entry of another mode is left out. The gate never turns a block into an area.
   - "init config defaults" reads the block leniently, as today: a value that is not one of a key's own is that key's coarser value (`location` none, `rounded_rows` false, no area, the map off, no place). A missing block has no host, so its choices never count.
   - Neither node holds the square's rule, a size, or a width.
7. **What is sent.** `GET /api/v1/sharing/preview?location=…&size=…` (admins, `Cache-Control: no-store`, no audit row) answers `{has_location, payload}`: the location parts of the deployments attribute for that choice, for the place the file names, as the gate would send them. `payload.deployments` holds `{lat, lon}` for each open row by its sensor's name, and `deploymentTopLevel: {survey_id}`; `payload.approximate_location` or `payload.exact_location` is there when one would go.
   - The form shows it in the control's closed panel, titled "What is sent": a sentence, then the payload as indented JSON. It asks when the panel opens and again when the choice changes while it is open.
   - The sentences: none, "This place's data, with no latitude or longitude."; sizes 1, 2, 4, "This place's location rounded to about 1 km (0.6 mi), and a {width} area that holds the device."; size 8, "This place's location rounded to about 1 km (0.6 mi), as the database stores it."; size 32, "A {width} area that holds the device, and no rounded location."; exact, "This place's location rounded to about 1 km (0.6 mi), and its exact location." When `has_location` is false: "The place in use has no location, so none is sent."
   - Node-RED not answering or refusing: 502 `nodered_error` with Node-RED's reason alone, shown in the panel; the rest of the form works.
   - `EXACT_LOCATION_EXAMPLE` goes; the panel replaces it. The made-up example under Share data stays, and the map's example shows the new shape.
8. **Where else the choice shows.**
   - The deploy review's sharing line becomes "Traffic Monitor's server receives: no location", "… an approximate location, {width} across", or "… the exact location" ("Your server receives: …" for an own server; "Not sharing" with the upload off), with the width for the place being deployed, and "… an approximate location" alone when that place has no location. It has space above and below it.
   - The Location page's summary says "Not sharing", "Data, with no location", "Data, with an approximate location", or "Data and the exact location".
   - The Status page's Sharing check says "Not sharing.", "Sharing data, with no location.", "Sharing data, with an approximate location.", or "Sharing data and the exact location.", and "The public map is on." as today. Its review sentence is unchanged.
   - The Sharing page's "Saved settings" card: "Sharing" reads "Off" or "Data"; "Location sent" reads "None", "Approximate, {width}", "Approximate" (no width to show), or "Exact".
9. **The control.** `LocationChoice` takes a `label` for its radio group in place of the fixed "Location in this copy", ties each note to its radio with `aria-describedby`, and takes the sizes' type by one name (`Size` for the number, `AreaSize` for the API's object).
10. **The API beside the routes above.** `GET /sharing` gives `location` (`{location, size, recorded, at, notice_version}`) in place of `exact_location`. `GET /surveys` gives each place `areas` (the five widths at its latitude; empty with no location) and `sharing` as `{kind, target, size}`.
11. **The notice,** version `2026-12` (Decision 11).
12. **What doesn't change:** the download card and its copies; the access token; the server's status; `POST /sharing/reviewed`; what Share data sends apart from the rows' location; the upload lists; a place's stored rows; the page's layout; the public map box, which stays "Not live yet".

## Where the code stands that this plan touches

Read at `dev` `42b7daa2`.

- **The record:** `tm-control/backend/tm_control/modules/sharing/consents.py` (`CONSENTS`, `Consent`, `Consents.latest`, `granted`, `record`, `withdraw_all`); `core/state.py`, migration 4 (`sharing_consents`, with a CHECK on the three consent names).
- **The follow:** `modules/sharing/follow.py` (`wanted_block`, `run`, rules 1 to 4), called from `reconcile.ensure`, `reconcile.for_status_report`, and the Sharing routes. Nothing runs it at start: after an update it first runs when a page is loaded.
- **The block:** `modules/location/config.py`: `SharingBlock`, `_parse_sharing`, `SHARING_KEYS`, `_sharing_value_ignored`, `sharing_ignored`, `_chosen_for_the_upload_host`, `sharing_kind`, `sends_public_map`, `read_sharing`, `NodeRedConfig.sharing_block`, `.sharing`, `.set_sharing` (five keys, in order, comments kept), `Deployment` (the file's place).
- **The routes:** `modules/sharing/router.py`: `ConsentOut`, `SharingState`, `SharingIn`, `FIELDS`, `_settings`, `_check`, `_check_notice`, `_record`, `save_sharing`. `modules/location/router.py`: `PlacesState.sharing`, `SurveyOut`, `_survey_out`, `_state`, `deploy_place` and `correct_location` (each writes the place and saves).
- **The checks:** `modules/apps/contracts.py`: `sharing()`, `SHARING_WORDS`.
- **The square and the sizes:** `modules/location/square.py` (`SIZES`, `area`, `across_m`); `modules/sharing/download.py` (`Location`, `Size`, `QuerySize`, `BodySize`, `AreaSize`, `DEFAULT_SIZE`, `facts`).
- **The flows:** "upload gate" (`ae3349867027d005`): `chosen()` builds `consents`, `exact_location`, and `public_map`; `rowPlaces`, `coordinate`, `reRound`, `deploymentRow`. "init config defaults" (`94136e5a6f092bb6`) normalises the block's five keys. The deployments attribute is sent on every load of `config.yml`: the "deployment engine" (`689b64c16a889e0a`) always emits its fourth output, which feeds the template "set deployment client side attribute payload" (`9b0f7197fe82bbfa`). The attribute's rows hold `sensorType`, `lat`, `lon`, `heading_deg`, and `id`, as text; the survey id is in `deploymentTopLevel` only. A rate limit (`21944450ecc08385`) sits before the gate.
- **Flows tests** (`script/tests/test_node_red_flows.py`): `SHARING_OFF`, `SHARING_ON`, `CONSENTS_OFF`, `GATE_PLACE`, `GATE_THINGSBOARD`, `GATE_ATTRIBUTES`, `gate_run`, `gate`, `attributes`, `deployments_attribute`, `test_init_config_defaults_sharing`, and the `test_gate_…` block from `test_gate_adds_the_three_attributes_to_the_deployments_attribute` to `test_gate_reads_notice_version_as_init_config_defaults_does`.
- **Backend tests:** `test_state.py`, `test_sharing_consents.py`, `test_sharing_follow.py` (helpers `unit`, `edit`, `turn_on`, `block`, `rows`, `grant`, `save`, `reset`), `test_api_sharing.py` (helpers `body`, `put`, `get`, `rows`, `audit_rows`, `file_data`, `map_live`), `test_location_config.py`, `test_contract_checks.py`, `test_api_surveys.py`, `test_reconcile.py`, `test_openapi_document.py`.
- **The UI** (`tm-control/ui/`): `src/components/LocationChoice.vue`, `areas.ts`; `src/modules/sharing/SharingForm.vue`, `SharingPage.vue`, `ConsentBox.vue`, `examples.ts`, `DownloadCard.vue` (passes the control its notes); `src/modules/location/DeployReview.vue` (`SHARING_LINES`), `LocationPage.vue` (`SHARING_WORDS`); `src/modules/setup/SetupPage.vue` (step 5 reuses the form). Tests: `location-choice.spec.ts`, `sharing-form.spec.ts`, `sharing-page.spec.ts`, `deploy-review.spec.ts`, `location-page.spec.ts`, `download-card.spec.ts`, `setup-flow.spec.ts`, `fake-api.ts` (`SHARING_STATE`, `SHARING_ON`, `SHARING_NONE`, `DOWNLOAD_FACTS`).
- **Device tests** (`script/devpi/tests/test_web.py`): `sharing_answer`, `sharing_snapshot`, `test_sharing_is_readable_by_a_viewer_and_writable_by_an_admin_only`, `test_sharing_matches_config_yml`.
- **Docs:** `docs/use/sharing.md` ("Choose the server", "Choose what the device shares", "Check that the server gets the data", "After an update", "What the installer's `-f` does to sharing"), `docs/use/location.md` ("Move or turn the device", "What leaves the device"), `docs/use/device-health.md` (the Sharing check), `docs/configuration/node-red-config.md` (the `sharing` table), `docs/data-and-payloads/data-overview.md`, `docs/development/tm-control.md`, `tm-control/ui/README.md` ("Sharing"), `CLAUDE.md`, and `design/specs/2026-10-26-location-privacy-design.md` (decisions 5 and 6).

## Global Constraints

- **The names and the words are those in "What it must do".** No task picks another, and the words change only by the maintainer's edit.
- **Node-RED does no geometry.** No flow holds the square's rule, a size, or a width.
- **The block is a copy of the record.** Nothing but Node-RED acts on a choice read from `config.yml`; the control app reads the block only to compare it with what the record asks for, and to say what is being sent.
- **Never more than was chosen.** Every path that can't tell what was chosen (a missing key, a value of the wrong kind, a failed read) ends at the coarser reading. A missing block, or one for another server, ends at today's reading: the rows as stored and nothing beside them.
- **No coordinate, area, host, token, or notice version in a log line, an audit row, or an error message.** `sharing.update` rows name fields. The preview's answer holds coordinates: admins only, `no-store`, never logged.
- **`sharing_consents` rows are never edited or deleted,** by the migration or after it.
- **`flows.json`:** edit by script and write it back with `json.dumps(flows, indent=4, ensure_ascii=False)` and no trailing newline. Node ids stay. Only "upload gate" and "init config defaults" change.
- **Python:** CI and the devices run 3.13; the dev venv is 3.14. Run the backend suite once under Python 3.13 or older before the hand-off.
- **UI work follows `tm-control/ui/README.md`:** conventional Vuetify, the one dark theme, system fonts, 44 px targets, results beside the form, no toasts, sentence case. Each UI task's implementer loads the `frontend-design` skill and works test-first; the README's rules win over the skill's taste. New design notes go in the README.
- The API files (`tm-control/ui/src/api/openapi.json`, `schema.d.ts`) are regenerated in the same commit as any model or route change.
- No coordinate in any fixture, commit, PR text, or screenshot other than the docs' example `45.52252, -122.69120`, the fixtures' `45.0, -122.0`, and the square's fixed cases. No host in a fixture but `tb.example.invalid`, `other.example.invalid`, and the maintainer's public one.
- A sensor's heading and pose belong to the Mounting form: nothing here reads, writes, or shows them, beyond passing the deployment rows' other fields through as today.
- The public map box stays "Not live yet": `tmsetup_sharing_public_map_live` keeps its default.
- No request to a public Overpass server, Nominatim, or another volunteer-run OpenStreetMap service, by a test, a session, or the code.
- Services are judged by state, exit status, and API answers, never by log text.
- Plate Recognizer is shelved: no change, pin, or bench item for it.
- Every commit ends with the trailer block from the repo's `CLAUDE.md` (Assisted-by / AI-Model / AI-Effort / AI-Role); never `Co-Authored-By`. Docs follow "Writing docs" in `docs/development/contributing.md`; `mkdocs build --strict` passes. Nothing public names a device, a bench site, a partner, a repository or server that isn't public, or another product as an example.
- The PR's title starts `map-area PR 2a: `, and its first body line is the `Series:` line.
- On a dev Pi: Frigate's detection, snapshots, and recording stay off. No item in this plan needs them.
- Off-device checks before each commit, from the repo root in the dev venv: `python -m pytest container/node-red-tm/schema/tests script/tests tm-control/backend/tests`; for UI tasks also the pinned Node image's `npm ci && npm run build && npm test`; for docs tasks `~/.venvs/tm-docs/bin/mkdocs build --strict`.

## Review Focus

1. **An update in progress, or a block edited by hand.** New flows meet an old block (`exact_location: true`, no `location`): nothing exact is sent, and the rows go out emptied until the follow rewrites the block. A new control app meets old flows: the old gate finds no `exact_location` key and sends none. A key deleted by hand reads as its coarser value. A block deleted whole reads as today's rule, and the follow withdraws a finer choice. Tests in Task 3 (`test_a_block_in_the_old_shape_reads_as_no_location`), Task 4 (`test_an_old_block_is_rewritten_at_the_first_follow`, `test_a_missing_block_withdraws_a_finer_level`), and Task 5 (`test_gate_empties_the_rows_of_an_old_block_made_for_this_server`, `test_gate_sends_the_rows_as_stored_without_a_block`).
2. **A move while the choice is approximate.** The area that leaves with the new place's rows is the new place's, or none: never the old place's area beside the new place's survey id. Tests in Task 6 (`test_a_deploy_writes_the_new_places_area_in_the_same_save`) and Task 5 (`test_gate_leaves_out_an_area_for_another_survey`).
3. **The place in use has no location, the file names no place, or no sensor is enabled.** No area is written or sent, `exact_location` is empty as today, the preview says so, and the save still works. Tests in Task 4 (`test_no_area_without_a_point_or_a_survey_id`) and Task 7 (`test_the_preview_says_when_the_place_has_no_location`, `test_the_preview_with_no_open_row_names_the_survey_alone`).
4. **The upload turned off and on, a server changed and changed back, a `-f` install.** The exact location never comes back by itself, and a choice finer than size 8 never does either. Tests in Task 4 (`test_a_reset_file_withdraws_the_level`, `test_a_changed_host_withdraws_the_level`) and Task 6 (`test_turning_sharing_off_and_on_starts_at_the_databases_size`, `test_switching_back_to_a_server_never_revives_its_level`).
5. **A message that waited in the rate limit while the choice was made coarser.** It is judged by the config it is sent under, so a row queued before a change to No location leaves emptied. Test in Task 5 (`test_gate_judges_a_waiting_message_by_the_config_it_is_sent_under`).

A viewer is covered by each task's own tests: `GET /sharing` gives no token state and no host of an own server, and the preview and every write answer 403. A coordinate that ends on a rounding boundary is `square.py`'s, pinned by PR 1.

---

### Task 1: The words, and the notice's new version

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/NOTICE.md`
- Test: whichever backend tests name the notice's version as a literal (find with `git grep -n "2026-11" tm-control/backend/tests`); the flows tests' `"2026-11"` is a fixture of their own and stays.

- [ ] **Step 1: Show the maintainer, and stop:**
  - the words in "What it must do", items 1, 4, 7, and 8;
  - this draft of the notice's changes. Line 1 becomes `<!-- notice-version: 2026-12 -->`. In "Share data", the sentence "With them goes the location as your database stores it: rounded to about 1 km unless you chose otherwise on the Location page, or no location at all." becomes "With them goes the place's location, as much of it as you choose below." The section "Share the exact location" becomes:

    > ## The location the server receives
    >
    > You choose one of three, and can change it on this page at any time.
    >
    > **No location.** Your device sends its data without coordinates. The database on your device still stores each place's location rounded to about 1 km (0.6 mi).
    >
    > **An approximate location.** Your device sends the location rounded to about 1 km (0.6 mi), as its database stores it, and an area of the size you chose that holds the device: a centre and a radius. The device can be anywhere in the area. A smaller area is closer than the rounded location; with the largest, the rounded location is left out. Roadway Biome may use the area to place the device in its dashboards and reports and to run the service. It isn't published or given to anyone else.
    >
    > **The exact location.** Your device also sends the exact coordinates of the place it is at. Roadway Biome may use them to place the device accurately in its dashboards and reports (where your account has them), to work out which street block the device is on, and to run the service. Reports and advocacy may name that street block. The exact coordinates aren't published or given to anyone else.
    >
    > Choosing a coarser one stops your device sending the finer one. What was already received stays on the server and is handled under the Terms of Service; to ask for it to be deleted, see below.

  - the design note for the UI README: why the server's choice is the download card's control; that the form shows this device's real values under it and made-up ones under Share data; that the exact choice is never preselected.
- [ ] **Step 2: Take the maintainer's edits** into "What it must do" in the plan, then write `NOTICE.md`. Nothing else in the notice changes.
- [ ] **Step 3: Run** `python -m pytest tm-control/backend/tests`; a test that pinned `2026-11` as the current version follows. PASS.
- [ ] **Step 4: Commit** ("Say what each choice of location sends, in a new version of the sharing notice").

### Task 2: The record

**Files:**
- Modify: `tm-control/backend/tm_control/core/state.py`, `modules/sharing/consents.py`; `modules/sharing/router.py` and `follow.py` (only so they build: where they loop over `CONSENTS` today they name `share_data`, `LEGACY_EXACT`, and `public_map`, and go on reading and writing the old `exact_location` rows until Tasks 4 and 6)
- Test: `tm-control/backend/tests/test_state.py`, `test_sharing_consents.py`

**Interfaces:**
- Produces, `state.py`: one migration appended (13 on `dev` today; the next number if radar-aim PR 3b merged first). `sharing_consents` is rebuilt by the pattern migration 5 uses, with every row copied by id:
  - `consent` CHECK takes `'share_data', 'exact_location', 'public_map', 'location'`;
  - `level TEXT CHECK (level IN ('none', 'approximate', 'exact'))`, `size INTEGER CHECK (size IN (1, 2, 4, 8, 32))`;
  - `CHECK ((consent = 'location') = (level IS NOT NULL))`, `CHECK ((size IS NOT NULL) = (level IS 'approximate'))`;
  - then `DELETE FROM device WHERE key = 'database_precision'`.
- Produces, `consents.py`:
  - `CONSENTS = ("share_data", "location", "public_map")`; `LEGACY_EXACT = "exact_location"`.
  - `class Level(NamedTuple)`: `location: str` (`none`, `approximate`, `exact`), `size: int | None` (set only for approximate). `DATABASE_LEVEL = Level("approximate", 8)`.
  - `exactness(level: Level) -> int`: 0 for none; 1 to 5 for approximate at 32, 8, 4, 2, 1; 6 for exact.
  - `Consent` gains `level: str | None`, `size: int | None`.
  - `Consents.record(target, consent, granted, notice_version, user_id, note=None, now=None, level: Level | None = None)`: `ValueError` for `location` without a level and for any other consent with one; a level's size is stored only for approximate.
  - `Consents.level(target) -> Level | None`: item 3's reading.
  - `Consents.withdraw_all`: withdraws each granted consent among `share_data`, `location`, `public_map`, and `exact_location` only when the target has no `location` row. A `location` withdrawal row carries the level and size of the row it withdraws. It returns their names, as today.
- `Consents.latest` and `.granted` keep their meaning, and `latest` now carries `level` and `size`.

- [ ] **Step 1: Write the failing tests.**
  - `test_state.py`, by the pattern of `test_migration_12_adds_the_update_history_and_keeps_every_place`, from a database at the version before:
    - `test_the_location_migration_keeps_every_consent_row`: three rows (one `exact_location`, one with a user since deleted, one with a note) come back equal column for column, with the same ids, and `level` and `size` NULL.
    - `test_the_location_migration_removes_the_unread_precision_row`: a `device` row `database_precision` = `1` is gone; the other `device` rows stay.
    - `test_a_location_row_needs_a_level_and_only_it_has_one`: `IntegrityError` for a `location` row with no level and for a `share_data` row with one.
    - `test_a_size_goes_with_an_approximate_level_only`: `IntegrityError` for `approximate` with no size, for `exact` with size 8, and for size 3.
  - `test_sharing_consents.py`:
    - `test_constants` follows.
    - `test_the_level_in_force_is_the_newest_granted_location_row`: after `approximate` 4 then `none`, `level()` is `Level("none", None)`; another target's rows don't count.
    - `test_an_old_exact_location_row_reads_as_exact_until_a_location_row_exists`: granted → `Level("exact", None)`; withdrawn → None; after any `location` row, the old row is ignored.
    - `test_a_withdrawn_level_is_no_level`.
    - `test_withdraw_all_withdraws_the_level_and_keeps_what_it_was`: the new row is `granted` 0, `level` `approximate`, `size` 4.
    - `test_withdraw_all_withdraws_an_old_exact_row_only_while_no_location_row_exists`.
    - `test_exactness_orders_the_levels`: none < 32 < 8 < 4 < 2 < 1 < exact.
    - `test_record_refuses_a_level_on_another_consent_and_a_location_without_one`.
- [ ] **Step 2: Run** `python -m pytest tm-control/backend/tests/test_state.py tm-control/backend/tests/test_sharing_consents.py`. The new ones fail.
- [ ] **Step 3: Write the migration and `consents.py`.** The migration's comment says what the two columns hold and that the old `exact_location` rows stay as history.
- [ ] **Step 4: Run** `python -m pytest tm-control/backend/tests`. PASS: the routes and the follow still write `exact_location` rows, which the CHECK allows, and no `location` row exists yet, so `withdraw_all` treats them as today.
- [ ] **Step 5: Commit** ("Record the location a server receives as a level").

### Task 3: The block

**Files:**
- Modify: `tm-control/backend/tm_control/modules/location/config.py`, `modules/sharing/follow.py` and `router.py` (only so they build: `wanted_block` fills the new fields from today's two booleans; Tasks 4 and 6 rewrite them), `modules/apps/contracts.py` (only so it builds), `modules/location/router.py` (only so it builds: `PlacesState.sharing` maps the new kinds onto today's three until Task 6)
- Test: `tm-control/backend/tests/test_location_config.py`, `test_contract_checks.py`

**Interfaces:**
- Produces, `config.py`:
  - `class PlaceArea(BaseModel)`: `survey_id: str`, `lat: float`, `lon: float`, `radius_m: int`.
  - `class PublicPlace(BaseModel)`: `mode: Literal["area", "block"]`, `lat: float`, `lon: float`, `radius_m: int`.
  - `SharingBlock`: `target`, `host`, `location: Literal["none", "approximate", "exact"] = "none"`, `rounded_rows: bool = False`, `approximate_location: PlaceArea | None = None`, `public_map: bool = False`, `public_places: dict[str, PublicPlace] = {}`, `notice_version`.
  - `_parse_sharing`, as leniently as Node-RED: `location` one of the three, else `none`; `rounded_rows` and `public_map` true only for the boolean; an area or a place kept only when item 6's shape holds (the survey id by `coordinates.SURVEY_ID`), else dropped.
  - `SHARING_KEYS`: item 5's eight, in order. `sharing_ignored` is true for a key outside them (`exact_location` included), and for a value `_parse_sharing` drops or changes.
  - `sharing_kind(upload, block) -> Literal["none", "no_location", "approximate", "exact"]`, read as the gate reads: `none` with the upload off; `exact` when the choices count, `location` is `exact`, and the upload is https; `approximate` when they count and `location` is `approximate`; `no_location` when they count and `rounded_rows` isn't true; else `approximate`.
  - `sends_public_map(upload, block)`: the upload is on, the choices count, and `public_map` is true. The target no longer matters.
  - `NodeRedConfig.set_sharing(block)`: the eight keys in order, a block the file has keeping its comments and quoting, as today. `approximate_location` is one flow-style mapping or an empty key; `public_places` is a mapping whose entries are flow-style mappings, `{}` when empty. An `exact_location` key in the block is removed; any other unknown key stays, as today.

- [ ] **Step 1: Write the failing tests** in `test_location_config.py`.
  - `test_the_sharing_block_is_read_as_node_red_reads_it(given, expected)`: the docs' block of item 5 reads whole; `location: Exact`, `rounded_rows: "true"`, `public_map: 1` read as their coarser values; an area with `radius_m` 0, 5001, 1.5, or `"340"`, a latitude of 91, or a survey id `nope` is dropped; a `block` place and an `area` place are kept, and one with mode `point` is dropped.
  - `test_a_block_in_the_old_shape_reads_as_no_location`: `{target, host, exact_location: true, public_map: rounded_point, notice_version}` reads as `location` none, `rounded_rows` false, the map off, and `sharing_ignored` is true for it.
  - `test_set_sharing_writes_the_eight_keys_in_order`, `test_set_sharing_removes_the_old_exact_location_key_and_keeps_the_comments`, `test_set_sharing_round_trips(block)`: for the docs' block, an off block, and one with two public places, `sharing_block()` after a save and a fresh read equals the block.
  - `test_an_area_is_written_on_one_line`: the saved file holds `approximate_location: {survey_id: 3f9a1c2e-si, lat: 45.5225, lon: -122.6925, radius_m: 340}`.
  - `test_sharing_kind_reads_as_the_gate_does(case)`: each line of the rule above, with a block for another host and a missing block both `approximate`.
  - `test_the_public_map_is_sent_for_any_server_the_choice_was_made_for`.
  - `test_contract_checks.py`: a file with the new block is not "ignored"; one with `exact_location:` is.
- [ ] **Step 2: Run** `python -m pytest tm-control/backend/tests/test_location_config.py tm-control/backend/tests/test_contract_checks.py`. The new ones fail.
- [ ] **Step 3: Write it.** `SHARING_COMMENT` stays.
- [ ] **Step 4: Run** `python -m pytest tm-control/backend/tests`. PASS, with the callers' temporary mappings.
- [ ] **Step 5: Commit** ("Give the sharing block the location, the area, and the public places").

### Task 4: The follow

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/follow.py`
- Test: `tm-control/backend/tests/test_sharing_follow.py`

**Interfaces:**
- Consumes: Task 2's `Level`, `DATABASE_LEVEL`, `exactness`, `Consents.level`; Task 3's `SharingBlock`, `PlaceArea`; `square.area`; `config.Deployment`.
- Produces:
  - `wanted_block(target: str | None, host: str | None, share_data: Consent | None, level: Level | None, place: Deployment, public_map: bool) -> SharingBlock`: item 5's rules. `level` None is `DATABASE_LEVEL`. The area is `square.area(place.lat, place.lon, level.size)` under the place's survey id, and only when `share_data` is granted, the level is approximate, and the place has a valid survey id and both coordinates (`coordinates_invalid` false). `public_places` is empty (PR 2c fills it).
  - `apply(app_state, config: NodeRedConfig) -> bool`: sets `config`'s block to what the record and `config`'s own upload and deployment ask for, when the file has a block that means something else, or has none while the upload is on and has a host. It records nothing and saves nothing. True when it changed `config`.
  - `run(app_state) -> bool`: rules 1 to 3 as today, with the level among what is withdrawn. Rule 4 (no block, the upload on): the map and a level with `exactness` above `DATABASE_LEVEL`'s are withdrawn with `NO_BLOCK_NOTE`; an old `exact_location` grant is withdrawn as today. Then `apply`, save, `after_config_write`.
- The log lines stay counts and class names.

- [ ] **Step 1: Write the failing tests** (the helpers `grant` and `save` take a level).
  - `test_wanted_block_for_each_level(level, rounded_rows, area)`, for the docs' point: none → false, no area; 1, 2, 4, 8 → true, with the centres and radii of PR 1's table (85, 170, 340, 680); 32 → false, with radius 2719; exact → true, no area.
  - `test_no_area_without_a_point_or_a_survey_id(place)`: no latitude, coordinates that aren't a point, no survey id.
  - `test_no_area_while_share_data_is_not_granted`: the block says `approximate`, `rounded_rows` true, and no area.
  - `test_an_upload_already_on_gets_the_databases_size`: replaces `test_an_upload_already_on_is_recorded_flagged_and_given_a_block`'s block assertion: `location` approximate, `rounded_rows` true, the size-8 area, no `location` row written.
  - `test_an_old_block_is_rewritten_at_the_first_follow(granted, location)`: with an old `exact_location` row granted the new block says `exact`; with none it says `approximate`; either way the file has no `exact_location` key afterwards.
  - `test_a_hand_set_value_is_written_back(key, value)`: `location: exact`, `rounded_rows: true` next to a recorded none, an area moved by hand, `public_map: true`, a place added to `public_places`.
  - `test_a_missing_block_withdraws_a_finer_level(level)` for exact and sizes 1, 2, 4: one withdrawal row with the no-block note, and the block written at size 8. `test_a_missing_block_keeps_a_coarser_level(level)` for none, 32, and 8: no new row, the block written with it.
  - `test_a_reset_file_withdraws_the_level`, `test_a_changed_host_withdraws_the_level`: after them `Consents.level` is None for both servers.
  - `test_apply_follows_the_place_the_file_names`: with the level at size 4, `config.set_place` to the fixtures' point and then `apply`: the block's area is that place's (45.0025, -122.0025, 341), before anything is saved.
  - `test_apply_leaves_a_missing_block_missing_while_the_upload_is_off`.
  - `test_no_host_or_coordinate_in_any_log_line` extends `test_no_host_in_any_log_line`.
  - The other tests of the file follow the new block.
- [ ] **Step 2: Run** the file. The new ones fail.
- [ ] **Step 3: Write it.** The module's docstring gains the level in rules 1 to 4 and says what `apply` is for.
- [ ] **Step 4: Run** `python -m pytest tm-control/backend/tests`. PASS.
- [ ] **Step 5: Commit** ("Keep the sharing block's location and area equal to the record").

### Task 5: Node-RED reads the new block

Marked tricky: the one node every upload passes, and the only place a choice of No location takes effect.

**Files:**
- Modify: `container/node-red-tm/data/flows.json` (nodes `94136e5a6f092bb6` and `ae3349867027d005`)
- Test: `script/tests/test_node_red_flows.py`

**Interfaces:**
- Produces, "init config defaults": `msg.payload.sharing` always has the eight keys: `target` and `host` and `notice_version` as today; `location` one of the three, else `"none"`; `rounded_rows` and `public_map` true only for the boolean; `approximate_location` the given mapping or null; `public_places` the given mapping or `{}`. A missing block logs nothing.
- Produces, "upload gate": item 6, and item 2's `consents` and `public_map`. The check of an area's shape is one function in the gate, used for `approximate_location` and for each place. The warnings' ids are `upload:approximate_location`, `upload:public_place`, and `upload:public_block`, once per config load, with a reason and no value.
- Emptying uses the row's own types: a `lat` or `lon` that is text becomes `''`, any other becomes null, and `location_precision` becomes null when the row has the key. It applies to the attribute's rows and to both lists of the telemetry's.

- [ ] **Step 1: Write the failing tests.** `SHARING_OFF`, `SHARING_ON` (`location` exact, `rounded_rows` true, `public_map` true, one area place and one block place), and `CONSENTS_OFF` take the new shape; add `SHARING_AREA` (`location` approximate, `rounded_rows` true, the docs' size-4 area).
  - `test_init_config_defaults_sharing(given, expected)`: the cases of today's test in the new shape, and: `location: Exact`, `rounded_rows: "true"`, `public_map: "rounded_point"`, an `approximate_location` that is a list, `public_places` that is a list, and the old shape (`exact_location: true`) → `location` none, `rounded_rows` false.
  - `test_gate_adds_the_attributes_to_the_deployments_attribute`: `consents`, `approximate_location`, `exact_location`, and `public_map` are all there, each `{}` when nothing goes.
  - `test_gate_empties_the_rows_when_the_choice_says_so(sharing)` for none and for size 32: the attribute's rows have `lat` and `lon` `''`; the telemetry's rows in both lists have `lat`, `lon`, and `location_precision` null; every other field of the rows is as it was.
  - `test_gate_sends_the_rows_as_stored_for_the_finer_choices(sharing)` for sizes 1 to 8 and exact.
  - `test_gate_sends_the_rows_as_stored_without_a_block`, and `…_with_a_block_for_another_server`: with `SHARING_OFF` (no host), and with a none block for `other.example.invalid`, the rows are as stored, no area goes, and `consents` is `{share_data: true, location: "approximate", public_map: false, notice_version: null, target: null}`.
  - `test_gate_empties_the_rows_of_an_old_block_made_for_this_server`: the old shape through "init config defaults", then the gate.
  - `test_gate_empties_the_rows_when_rounded_rows_is_missing_or_not_true(value)` for a missing key, `"true"`, and 1.
  - `test_gate_sends_the_area_as_given`: with `SHARING_AREA`, `approximate_location` equals the block's four keys, and `consents.location` is `"approximate"`.
  - `test_gate_leaves_out_an_area_it_cannot_trust(area, reason)`: `radius_m` 0, 5001, 1.5, `"340"`; a latitude of 91; a longitude that is text; a survey id of another form; a list. `{}` goes, one warning is logged, and it holds none of the area's values.
  - `test_gate_leaves_out_an_area_for_another_survey`: the block's area names `7c41d09b-si` while `deployment.survey_id` is `3f9a1c2e-si`.
  - `test_gate_sends_no_area_unless_the_location_is_approximate(location)` for none and exact with an area in the block.
  - `test_gate_sends_the_exact_location_only_for_the_exact_choice`: replaces `test_gate_sends_the_exact_location_with_consent_a_matching_host_and_https`, with its http and upper-case cases; with `location` approximate nothing exact goes.
  - `test_gate_public_map_lists_the_places`: `{places: {…}}` with the area place; the block place goes with `SHARING_ON` over https, and is left out, with one warning, when `location` is approximate or the upload is http. `public_map: false` → `{}`. A place with mode `point`, or with a key that isn't a survey id, is left out. An own target sends the places as the maintainer's does.
  - `test_gate_never_turns_a_block_into_an_area`: with the block place left out, no entry for its survey id goes.
  - `test_gate_judges_a_waiting_message_by_the_config_it_is_sent_under`: one message through `gate_run` twice, the config changed to none between: the second output's rows are emptied.
  - `test_the_gate_holds_no_rule_for_the_square`: neither node's code holds `1250`, `0.00125`, `111320`, or `Math.cos`.
  - The tests the new shape breaks (`test_gate_names_…`, `test_gate_compares_hosts_by_the_shared_rule`, `test_gate_exact_location_needs_a_point_and_reads_quoted_numbers`, `test_gate_reads_notice_version_…`) follow, asserting what they assert today. `test_gate_public_map_is_a_rounded_point_for_the_maintainer_target_only` goes.
- [ ] **Step 2: Run** `python -m pytest script/tests/test_node_red_flows.py`. The new ones fail.
- [ ] **Step 3: Edit the two nodes by script.** The gate's header comment says what leaves for each choice and that it holds no geometry. `chosen()` no longer rounds a point for the map.
- [ ] **Step 4: Run** `python -m pytest script/tests tm-control/backend/tests` and `python3 -m json.tool container/node-red-tm/data/flows.json >/dev/null`. PASS.
- [ ] **Step 5: Commit** ("Send the location the Sharing page chose, and pass areas on").

### Task 6: The routes

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/router.py`, `modules/location/router.py`, `modules/apps/contracts.py`, `fake.py` (only if its seeded state needs the new shape)
- Modify: `tm-control/ui/src/api/openapi.json`, `schema.d.ts`, `tm-control/ui/tests/fake-api.ts`; `tm-control/ui/src/modules/sharing/SharingForm.vue`, `SharingPage.vue`, `modules/location/DeployReview.vue`, `LocationPage.vue` (only so they build against the new types; Tasks 8 and 9 rewrite them)
- Test: `tm-control/backend/tests/test_api_sharing.py`, `test_api_surveys.py`, `test_contract_checks.py`, `test_reconcile.py`, `test_openapi_document.py`

**Interfaces:**
- Consumes: Tasks 2 to 4.
- Produces, `sharing/router.py`:
  - `class LocationOut(BaseModel)`: `location: Location`, `size: Size` (8 when the level has none), `recorded: bool` (a choice is in force for this server), `at: str | None`, `notice_version: str | None`. With none in force it is `approximate`, 8, false.
  - `SharingState.location: LocationOut` in place of `exact_location`.
  - `SharingIn`: `location: Location`, `size: BodySize = DEFAULT_SIZE`, `public_map: bool`; no `exact_location`.
  - `FIELDS = ("target", "host", "protocol", "port", "enabled", "location", "public_map")`.
  - `_check`, `_check_notice`, and `_record` by item 4. `save_sharing` builds the file's block with `follow.wanted_block(target, host, share, level, config.deployment(), public_map)`.
- Produces, `location/router.py`:
  - `class SharingSummary(BaseModel)`: `kind: Literal["none", "no_location", "approximate", "exact"]` (`config.sharing()`), `target: Literal["maintainer", "own"] | None`, `size: Size | None` (the size in force, or 8, when `kind` is `approximate`).
  - `PlacesState.sharing: SharingSummary`. With an unreadable file: `none`, null, null.
  - `SurveyOut.areas: list[AreaSize]`: `across_m(place.lat, size)` for each size; empty without both coordinates.
  - `deploy_place` and `correct_location` (for the place in use) call `follow.apply(app_state, config)` after their own edits and before `save_config`.
- Produces, `contracts.py`: `SHARING_WORDS` for the four kinds (item 8).

- [ ] **Step 1: Write the failing tests.**
  - `test_api_sharing.py` (`body` sends `location` and `size`):
    - `test_a_new_unit_shares_nothing` follows: `location` is approximate, 8, not recorded.
    - `test_saving_a_level_records_it_and_writes_the_block(level)` for the seven: one `location` row with the level, the file's block as item 5 has it, and the answer's `location` recorded.
    - `test_an_unchanged_level_records_nothing`.
    - `test_a_size_is_kept_only_for_an_approximate_location`: `{"location": "exact", "size": 4}` records no size.
    - `test_the_exact_location_needs_share_data_and_https`: the two 422s, field `location`, nothing recorded.
    - `test_a_more_exact_level_needs_the_notice_only_when_it_has_changed(case)`: under the current notice, 8 → 2 and 2 → exact pass without a version; under an older one both are 422 until the version is sent; 2 → 32 and exact → none pass under any.
    - `test_turning_sharing_off_withdraws_the_level`, and `test_turning_sharing_off_and_on_starts_at_the_databases_size`: after exact, off, the state's `location` is approximate, 8, not recorded, and a save of that body records size 8, never exact.
    - `test_changing_the_server_withdraws_the_level`, and `test_switching_back_to_a_server_never_revives_its_level`.
    - `test_a_unit_from_before_reads_its_old_exact_row`: an `exact_location` row granted and no `location` row → the state says exact, recorded; a save that keeps it writes a `location` row and no `exact_location` row.
    - `test_the_audit_row_names_location_and_never_a_level`.
    - `test_a_body_with_the_old_keys_is_refused`: `exact_location: true` without `location` is 422.
    - `test_a_viewer_sees_the_level_and_no_token`.
    - The map's tests follow `public_map: true`.
  - `test_api_surveys.py`: `test_places_say_what_the_upload_sends(case)` for the four kinds, with the size; `test_a_place_carries_the_widths_for_its_latitude` (at 45.52252: 170, 340, 680, 1360, 5438; a place with no location: empty); `test_a_deploy_writes_the_new_places_area_in_the_same_save` (with size 4 in force, deploy a planned place at the fixtures' point: the file as saved by the deploy holds that place's survey id and its area, read before any other request); `test_a_location_correction_moves_the_area_in_the_same_save`; `test_a_deploy_on_a_unit_that_does_not_share_writes_no_block`.
  - `test_contract_checks.py`: the check's detail for each of the four kinds.
  - `test_openapi_document.py`: `SharingIn` has `location` and no `exact_location`.
- [ ] **Step 2: Run** `python -m pytest tm-control/backend/tests`. The new ones fail.
- [ ] **Step 3: Write it.** Both routers' header comments follow.
- [ ] **Step 4: Regenerate the API files;** `fake-api.ts`'s `SHARING_STATE`, `SHARING_ON`, and the places state take the new shape; the four Vue files read the new fields with today's words. Run the UI's build and tests. PASS.
- [ ] **Step 5: Run** `python -m pytest tm-control/backend/tests script/tests`, and the backend suite once under Python 3.13 or older. PASS.
- [ ] **Step 6: Commit** ("Save and answer the location the server receives").

### Task 7: What is sent

**Files:**
- Create: `tm-control/backend/tm_control/modules/sharing/sent.py`, `tm-control/backend/tests/test_api_sharing_preview.py`
- Modify: `tm-control/backend/tm_control/modules/sharing/router.py`, `tm-control/ui/src/api/openapi.json`, `schema.d.ts`
- Test: `script/tests/test_node_red_flows.py`, `tm-control/backend/tests/test_openapi_document.py`

**Interfaces:**
- Consumes: `follow.wanted_block`; `Level`; `NodeRed.deployments(survey_id)` (rows with `sensorName`, `entryEndDateTime`, `lat`, `lon`, `location_precision`); `download.Location`, `QuerySize`, `DEFAULT_SIZE`; `NODERED_MESSAGES`.
- Produces, `sent.py`:
  - `class SentPreview(BaseModel)`: `has_location: bool`, `payload: dict[str, object]`.
  - `open_rows(nodered, survey_id: str | None) -> list[dict]`: the place's rows that have no end, the newest for each sensor; an empty list for no survey id. A `NodeRedError` is raised on.
  - `preview(place: Deployment, level: Level, rows: list[dict]) -> SentPreview`: item 7's payload, from `wanted_block("maintainer", "tb.example.invalid", <a granted share>, level, place, False)`, so its `rounded_rows` and area are the ones a save would write. A row's `lat` and `lon` are null when the block empties rows or the row has no precision, else rounded to the smaller of the row's own precision and 2. `exact_location` is `{survey_id, lat, lon}` at 5 places, for the exact level with a survey id and a point. `deploymentTopLevel.survey_id` is the file's, or `""`.
- Produces, `router.py`: `GET /sharing/preview` (`location: Location`, `size: QuerySize = DEFAULT_SIZE`; `require_admin`; `Cache-Control: no-store`) → `SentPreview`. It runs `reconcile.ensure` first and answers its `ConfigError` as the other routes do; a `NodeRedError` is item 7's 502.

- [ ] **Step 1: Write the failing tests.**
  - `test_api_sharing_preview.py`, the fake's rows set by hand for a place at the docs' point with one camera, `picam`:
    - `test_the_preview_shows_each_choice(choice, expected)`: none → `{"deployments": {"picam": {"lat": None, "lon": None}, "deploymentTopLevel": {"survey_id": id}}}`; size 4 → the row at 45.52, -122.69 and `approximate_location` `{survey_id, 45.5225, -122.6925, 340}`; size 8 → the area 45.52, -122.69, 680; size 32 → null rows and the area 45.535, -122.695, 2719; exact → the row and `exact_location` at 45.52252, -122.6912.
    - `test_the_preview_shows_a_row_as_it_was_stored(row, expected)`: a row at 1 place shows 45.5, -122.7; a row stored with no location shows nulls though the place has one.
    - `test_the_preview_says_when_the_place_has_no_location`: `has_location` false, no area, no exact point.
    - `test_the_preview_with_no_open_row_names_the_survey_alone`; `test_the_preview_with_no_place_in_the_file`.
    - `test_the_preview_is_for_admins_and_is_not_kept`: 401 without a session, 403 for a viewer, `no-store`, no audit row, no consent row.
    - `test_the_preview_refuses_a_choice_it_does_not_know`: `location=street`, `size=3`, `size=08`.
    - `test_the_preview_says_so_when_node_red_does_not_answer(error)` for `unreachable` and `refused`: 502 `nodered_error`, `NODERED_MESSAGES`' words, no coordinate.
  - `script/tests/test_node_red_flows.py`: `test_what_is_sent_is_what_the_gate_sends(choice, database)`, for the seven choices over four databases (a row at 45.52, -122.69, 2; a row with no location; a row at 1 place; no enabled sensor), for a place at the docs' point and for one with no location:
    - the block is `wanted_block(…)` for the choice, dumped and passed through "init config defaults";
    - the gate's input is the deployments attribute as the template renders it from the same rows (`lat` and `lon` as text, empty for none);
    - from the gate's output keep each sensor row's `lat` and `lon` (text to a number, `''` to None), `deploymentTopLevel`, and `approximate_location` and `exact_location` when they aren't `{}`;
    - that equals `preview(…).payload`.
  - `test_openapi_document.py`: the route is declared.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write `sent.py` and the route.** `sent.py`'s docstring says the payload is the gate's, and names the test that holds it there.
- [ ] **Step 4: Regenerate the API files.** Run `python -m pytest script/tests tm-control/backend/tests` and the UI's build. PASS.
- [ ] **Step 5: Commit** ("Answer what the server would be sent for a choice of location").

### Task 8: The control's label and notes, and the form

**Files:**
- Modify: `tm-control/ui/src/components/LocationChoice.vue`, `areas.ts`, `tm-control/ui/src/modules/sharing/SharingForm.vue`, `DownloadCard.vue` (it passes `label`), `examples.ts`, `tm-control/ui/README.md`
- Test: `tm-control/ui/tests/location-choice.spec.ts`, `areas.spec.ts`, `sharing-form.spec.ts`, `download-card.spec.ts`, `setup-flow.spec.ts`, `fake-api.ts`

**Interfaces:**
- Consumes: Task 6's `SharingState.location`, `SharingIn`; Task 7's route and `SentPreview`; `state.download.areas`; `savedUnit()` from `modules/location/lengths.ts`; `agoAt`.
- Produces, `areas.ts`: `type Size = 1 | 2 | 4 | 8 | 32` (the name `AreaSize` for the number goes; the API's object keeps it); `Choice` uses `Size`; `exactness(choice: Choice): number`, the order of Decision 10.
- Produces, `LocationChoice.vue`: a required `label: string` prop for the radio group's `aria-label`; each radio carries `aria-describedby` naming the notes under it (None: `noneNote`; approximate: `areaNote` or `noSizesNote` while shown; exact: its own note, and `exactOff` while set). Nothing else about it changes.
- Produces, `SharingForm.vue`: in the exact box's place, the heading "Location the server receives" and the control (`label` the same words), by item 1; its closed panel "What is sent" by item 7; `noticeNeeded` by item 4; the body by item 4; the dialog's words by item 4. When the server is changed on the form, the control goes back to approximate, size 8.
- Produces, `examples.ts`: no `EXACT_LOCATION_EXAMPLE`; `PUBLIC_MAP_EXAMPLE` is `{ public_map: { places: { '3f9a1c2e-si': { mode: 'area', lat: 45.5225, lon: -122.6925, radius_m: 340 } } } }`; the Share data example's comment loses "rounded to the stored precision".

- [ ] **Step 1: Write the failing tests.**
  - `areas.spec.ts`: `exactness` orders none, 32, 8, 4, 2, 1, exact.
  - `location-choice.spec.ts`: `names the radio group by its label`; `ties each note to its radio` (the exact radio's `aria-describedby` names its note, and the reason while it is off).
  - `download-card.spec.ts`: `names its control "Location in this copy"`.
  - `sharing-form.spec.ts`, replacing the exact box's tests:
    - `starts the location at what the server receives now` (size 4 recorded → size 4 pressed), and `starts at the database's size when nothing is chosen yet`.
    - `turns the location off until Share data is on, and says why`.
    - `turns the exact choice off over http and says why`, `allows the exact location over https`.
    - `says nothing is sent until the place has a location`; `says no area is sent when no place has a location`.
    - `says since when the choice is in force`.
    - `sends the location and the size with a save`, and `sends the public map as true or false`.
    - `needs the notice for a more exact choice only after the notice changed`, `coarsens under a changed notice without reading it`.
    - `goes back to the database's size when the server is changed`, `asks before changing the server while a choice is in force`, with the dialog's words.
    - `asks what is sent only when the panel is opened`, `shows the sentence and the data for the choice(choice)` for none, size 4, size 8, size 32, and exact, `asks again when the choice changes while the panel is open`, `says so when the place in use has no location`, `keeps the form working when the preview can't be read`.
    - `shows an example for Share data and the map, and none for the location`.
    - `drops "On since" for the location and the map after the server is changed` follows today's.
  - `setup-flow.spec.ts`: step 5's form sends `location`.
- [ ] **Step 2: Run** the UI tests. The new ones fail.
- [ ] **Step 3: Write it.** The form's header comment follows. The README's "Sharing" section takes Task 1's design note, and its notes on the control say the label is the page's.
- [ ] **Step 4: Run** the UI's build and tests in the pinned Node image. PASS.
- [ ] **Step 5: Screenshots in fake mode** at 375 px and 1280 px: the form as it opens; each of the three choices; "What is sent" open for size 4 and for No location; Share data off; an own server over http; the dialog.
- [ ] **Step 6: Commit** ("Choose the location the server receives on the Sharing form").

### Task 9: The deploy review, the Location page, and the saved settings

**Files:**
- Modify: `tm-control/ui/src/modules/location/DeployReview.vue`, `LocationPage.vue`, `tm-control/ui/src/modules/sharing/SharingPage.vue`, `tm-control/ui/README.md`
- Test: `tm-control/ui/tests/deploy-review.spec.ts`, `location-page.spec.ts`, `sharing-page.spec.ts`

**Interfaces:**
- Consumes: Task 6's `PlacesState.sharing`, `SurveyOut.areas`, `SharingState.location`; `areaWords`, `savedUnit()`.
- Produces: item 8's three places, in its words.

- [ ] **Step 1: Write the failing tests.**
  - `deploy-review.spec.ts`: `says what the server receives(case)`: not sharing; the maintainer's with no location; approximate size 4 with the place's width ("0.42 mi (680 m) across" for feet); approximate for a place with no location; exact; an own server.
  - `location-page.spec.ts`: `says what is shared in the summary(kind)` for the four.
  - `sharing-page.spec.ts`: `shows what is shared in the summary` follows: "Location sent" for none, approximate with its width, approximate with no width, and exact; exact over http no longer has a case of its own.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write it.**
- [ ] **Step 4: Run** the UI's build and tests. PASS. Retake `docs/assets/images/sharing-page.png` and `location-page.png` at the widths the old ones have, and the deploy review's picture if the docs have one.
- [ ] **Step 5: Commit** ("Say what the server receives on the deploy review and the summaries").

### Task 10: Docs, device tests, the public spec, and the plan's public copy

**Files:**
- Modify: `docs/use/sharing.md`, `docs/use/location.md`, `docs/use/device-health.md`, `docs/configuration/node-red-config.md`, `docs/data-and-payloads/data-overview.md`, `docs/development/tm-control.md`, `CLAUDE.md`, `design/specs/2026-10-26-location-privacy-design.md`
- Modify: `script/devpi/tests/test_web.py`, `script/devpi/README.md` (if it lists the changed tests)
- Create: `design/plans/2026-12-01-map-area-server-location.md`

- [ ] **Step 1: The device tests.**
  - `sharing_snapshot` and `test_sharing_is_readable_by_a_viewer_and_writable_by_an_admin_only` read `location` in place of `exact_location`.
  - `test_the_sharing_preview_is_for_admins(address, admin_session, viewer_session)`: a viewer's `GET /sharing/preview?location=none` is `(403, ADMIN_ONLY)`; the admin's is 200 with `has_location` a boolean and `payload.deployments.deploymentTopLevel` there. Only the keys' names are asserted, never a value.
  - `test_sharing_matches_config_yml`, on `pii_free` units: the block has item 5's eight keys and no `exact_location`; `location` and `rounded_rows` agree with `GET /sharing`'s `location`; an area, when there is one, names the file's `deployment.survey_id`.
  - `test_places_carry_their_widths(address, admin_session)`: each place in `GET /surveys` has `areas` with five widths that grow, or none.
- [ ] **Step 2: `docs/use/sharing.md`.**
  - "Choose what the device shares": two boxes and the control. A table of what each of the three choices sends, with the docs' example widths; the notes on https, on a place with no location, and on the largest size; "What is sent"; when the notice is asked for.
  - "Choose the server": changing it starts the choices again.
  - "Check that the server gets the data": the Sharing check's four sentences.
  - "After an update": a device that already uploaded keeps sending the location as the database stores it; a development build's block is rewritten at the first page load, and until then its rows go without coordinates.
  - "What the installer's `-f` does to sharing": turning the upload back on by hand shares the rounded location, and never a finer one.
- [ ] **Step 3: The other pages.**
  - `location.md`: the deploy review's line, and "What leaves the device".
  - `device-health.md`: the Sharing check's words.
  - `node-red-config.md`: the `sharing` table with the eight keys, what a missing key and a missing section mean, and that `exact_location` is no longer a key.
  - `data-overview.md`: the sentence that ties `survey_exact_location` to the `exact_location` attribute stays true; add the same for `survey_approximate_location` and `approximate_location`. If a page under `docs/data-and-payloads/` lists the upload's attributes, it gains `approximate_location`, and the new `consents` and `public_map`.
  - `tm-control.md`: the Sharing module (the level, the routes, `sent.py`, the follow's `apply`), the Location module's `sharing` and `areas`, the state migration.
  - `CLAUDE.md`: the `tm-control/` bullet's Sharing clause; the `sharing:` contract paragraph (the eight keys, the level, what a missing block and a missing key mean, the area's survey id); the gate's sentence in the `thingsboard` bullet (`approximate_location`, `consents`, `public_map {places}`); the state database's sentence (`sharing_consents` gains the level).
- [ ] **Step 4: The public spec.** Decision 5's table gets a dated note above it: the exact-location checkbox became one choice of three for what the server receives, with what each sends; "the map never needs the exact location" is left for PR 2c's note. Decision 6: "one checkbox per consent" gets a note that the location is one choice with three levels, recorded with its level. Nothing else.
- [ ] **Step 5: The plan's public copy:** this file without the maintainer's notes and the prompt that starts the build, and with no name of anything that isn't public.
- [ ] **Step 6: Run** every off-device check and `mkdocs build --strict`. PASS.
- [ ] **Step 7: Commit** the device tests, then the docs and the spec, then the plan's copy.

### Task 11: Pi plan and the PR

- [ ] **Step 1: Pi plan,** as a logged `tmdev check` on a bench unit marked `pii_free`. Frigate's detection stays off throughout; say so in the check.

  Setup, before item 1: a catcher on the dev machine (a small script kept outside the repo) that answers 200 to ThingsBoard's two HTTP paths and keeps each body with its kind, and never the path, which holds the token. On the unit as it is (a `dev` build): a placeholder access token; a planned place at the docs' example point, deployed; the catcher as the unit's own server over http, Share data on.
  1. On the `dev` build, the catcher's newest deployments attribute has the rows at 45.52, -122.69 and `consents` in the old shape. `config.yml`'s block has `exact_location: false`.
  2. The whole installer of the branch (`tmdev deploy <host>`, no `-t`). Before any page is opened, note what the catcher's newest deployments attribute holds (Decision 13 expects the rows without coordinates). Then open the Status page: the block has the eight keys and no `exact_location`; within a minute the catcher has the rows at 45.52, -122.69, `approximate_location` at 45.52, -122.69 with radius 680, and `consents.location` `approximate`.
  3. The device suite passes.
  4. The Sharing page shows the control at the fourth size. For each of No location and the five sizes, in turn: open "What is sent", save, and compare the catcher's next deployments attribute with the panel and with item 2's table. The areas for the docs' point: 85, 170, 340, 680, 2719 m, with the centres of the square's table. The telemetry's `deployments` rows are emptied for No location and the largest size.
  5. The exact choice is off, with its reason. `PUT /sharing` with `location: exact` answers 422.
  6. With the third size saved, deploy a second planned place at the fixtures' point. Every deployments attribute the catcher received afterwards holds the new survey id with the new place's area (45.0025, -122.0025, 341) or with none; none holds the new id beside the old area.
  7. Untick Share data and save, then tick it: the control is back at the fourth size, and the catcher's next attribute says so. On the unit, `sharing_consents` has one more `location` row that is not granted (counts only).
  8. Hand edits, over SSH: `location: exact` is written back after the Status page loads, and nothing exact arrived; with `rounded_rows:` deleted, the next attribute's rows are empty until the Status page loads; with the whole block deleted, the rows arrive as stored with no area, and the block is back after the Status page loads.
  9. Save the first size, delete the block, load the Status page: the control shows the fourth size, and the first size is withdrawn.
  10. The installer with `-f`: the upload is off and there is no block; the page says Off; turning Share data on starts at the fourth size.
  11. A viewer: no control, and the preview answers 403.
  12. The Status page's Sharing check says the sentence for No location, and for an approximate location.
  13. In **Download diagnostics**: no coordinate of either place, at any precision used above, and no placeholder token.
  14. **Manual, the maintainer's:** the form on a phone at 375 px; and, with a unit sharing over https with the maintainer's own token, the exact choice: the notice is asked for, and `exact_location` arrives.
- [ ] **Step 2: Every off-device check once more** on the final branch; `git grep` the branch and its messages for the names of repositories that aren't public, their issue numbers, device names, addresses, the catcher's address, and any coordinate that isn't allowed.
- [ ] **Step 3: The PR's text,** the template filled in, "Closes" this PR's issue.
  - Title: `map-area PR 2a: What the server receives`.
  - First body line: `Series: map-area PR 2a of 5 · stacked on dev · next: PR 2b, a device default and the Sharing page by who sees what · map: #397`.
  - The release note: "On the Sharing page, **Share the exact location** is now one choice of three for what the server receives: no location, an approximate location with an area size you choose, or the exact location. A closed section, **What is sent**, shows the location parts of the upload with this device's values before you save. A device that already shares keeps sending what it sent: the location as the database stores it, or the exact location where that was on. The sharing notice has a new version that says what each choice sends."
  - Also: the Docs list; the screenshots; the Pi plan's results; the limits (the widths are for one latitude; a development build's rows go without coordinates between the update and the first page load; the public map's attributes have their new shape but no place is listed yet; a unit nobody opens a page on keeps its old block; the exact choice was checked off-device and by hand only); and the AI-assistance section.
  - The maintainer reads the commit messages and the PR text before any push.

## Changes while building

What differs from the plan above, as built:

1. **An upload that is off reads as nothing shared.** `follow.apply` treats an upload that is off in `config.yml`, or a file with no host, as nothing shared: the block says `approximate`, `rounded_rows` true, no area, no map, and no notice version, whatever the record still holds. Decision 14 holds for the deploy and correction routes, which call `apply` directly.
2. **The audit names `location` more often.** A `sharing.update` row names `location` whenever the save records or withdraws a `location` consent row (the first save of the default is one), as well as when the effective level changes. It never names a level or a size.
3. **The preview lists only the sensors that are on.** `GET /sharing/preview` takes `location` and `size` only, as planned, and answers for the choice as Traffic Monitor's server would be sent it, over https: the upload's protocol plays no part, because the form turns the exact choice off for an own server over http. It lists only the open rows of the sensors enabled in `config.yml`, because the deployment engine sends no row for a sensor that is off.
4. **The size types moved.** `Size` and `AreaSize`, the API's size types, live in `modules/location/areas.py`, and `download.py` re-exports them, because the Location router and the download module would otherwise import each other.
5. **The state migration is number 14,** after radar-aim PR 3b's 13, which merged first. `script/update.json`'s `state_schema` counts it.
6. **No location empties the rows whatever `rounded_rows` says.** The gate empties the rows when the choices count and `location` is `none` or `rounded_rows` isn't `true` (item 6 above says so now), so a hand edit that pairs `location: none` with `rounded_rows: true` sends no coordinates. `sharing_kind` reads that block as `no_location`, as the gate does.

## Later

- **PR 2b:** a device default for the location that leaves, its "the same as the default" line, and the Sharing page laid out by who sees what. **PR 2c:** each place's display on the public map, which fills `public_places`. **PR 3:** the map choices and the record of what was agreed in a copy, and sharing by file.
- **A choice for each place, for the server.**
- **Reading the stored rows on the Location page:** its stored line is still worked out.
- **A check that an area is one of the squares** (`is_area`), for whoever receives one.
- **Running the follow when the control app starts,** which would close Decision 13's gap for a unit nobody opens a page on. Not taken now: the reconcile also creates and imports places, and has never run before a device is claimed.

