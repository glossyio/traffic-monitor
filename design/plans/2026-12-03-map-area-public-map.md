# map-area PR 2c: A place's display on the public map, in the record and the API

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Series:** `map-area` PR 2c of 6 planned. PR 1 (#406), PR 2a (#422), and PR 2b (#433) are merged. **PR 2c** is this plan. PR 2d = the pages that choose a place's display (#435; its own plan, `design/plans/2026-12-03-map-area-public-map-pages.md`). PR 3 = the map choices in a downloaded copy, and sharing by file (#399).

**Goal:** Each place has its own display on the public map: off, an approximate location of a size, or its street block from the exact location. A place gets one only by an administrator's choice, it is never more exact than the server receives, and the control app lists the shown places in `config.yml`, where the upload gate already reads them. No page chooses one yet (PR 2d), and the public map stays "Not live yet".

**Architecture:**
- **The rules are one module.** `modules/sharing/public_map.py` holds what a place's display may be for the server's level, where a deploy's choice starts, and which places are listed. The routes, the follow step, and the preview all call it.
- **The API stores only what a request names.** A deploy stores the display its body carries and nothing otherwise; where the choice starts (the last place's, or the default) is an answer the API gives for the review to show, never something it stores by itself.
- **The list is worked out when the block is written, and held to the server's level there.** Whatever the store holds, no entry in `public_places` is finer than the level in force.
- **The file first, then the store,** as every Location and Sharing save does today. A save that changes which places show writes `config.yml` in the same save, so Node-RED sends the deployments attribute again within seconds.
- **No flow changes.** PR 2a built the gate's rules for `public_places`; this PR fills the list and holds its preview to the gate with a test.

**Tech Stack:** Python (FastAPI, pydantic 2, ruamel.yaml; no new dependency), SQLite (one state migration), pytest with the function-node harness in `script/tests/test_node_red_flows.py`, the device tests in `script/devpi/tests`, Material for MkDocs. The UI changes by one sentence and its generated API files.

**Spec:** "What it must do" below. It follows the design for the map area and the location on the Sharing page.

**Repo:** `glossyio/traffic-monitor`, on `feature/map-area-public-map/414` off `origin/dev`. #414 is this PR's issue, a sub-issue of the series' parent, #397. All paths below are relative to the repo root.

**Status:** written 2026-12-03 against `origin/dev` at `35a708ad` (#422 and #433 merged), and built on `feature/map-area-public-map/414`. `state.sqlite` was at migration 14 and `tmdb` at 15 (`script/update.json`).

- **This PR adds state migration 15** and sets `state_schema` to 15 in `script/update.json`. No other open work added a state migration when it was written, so the number didn't depend on merge order. If one lands first, this takes the next number and `update.json` follows.
- **Open against `dev`: #419** (the AQI page): `flows.json` and a dashboard file. No overlap: this PR doesn't change `flows.json`.
- Other open work changes `script/update.json`, `CLAUDE.md`, `docs/development/tm-control.md`, and `script/tests/test_node_red_flows.py`. Whichever merges second merges `dev` and keeps both sides. The API files are regenerated, never merged by hand.

Ten rulings were made while it was built and reviewed:

- **R1, the order of a deploy's refusals.** A deploy's `map` is refused in the same order as `PUT /surveys/{id}/map`: 409 `map_off`, then 409 `no_location`, then the 422 with the field `map`.
- **R2, `off` at a finer size.** `off` at a size finer than the server's level is a 422 on `size`, because `allowed` is `held` unchanged. A page sends `off` at the level's size or larger.
- **R3, one transaction.** A place's displays and the server they were chosen for are written in one transaction, after every display is checked, so a failure or a bad request leaves the store as it was.
- **R4, the preview with no server.** With no server set, the map preview judges as Traffic Monitor's server, so a deploy review before any server is set still gets an answer. With the config file unreadable, it counts as https.
- **R5, where the shared types live.** `BodySize`, `Location`, `QuerySize`, and `DEFAULT_SIZE` moved from `modules/sharing/download.py` to `modules/location/areas.py`, because the download module imports the Location router. The download module imports them back.
- **R6, the form's save.** The Sharing form's save sends `confirm_places: false`, because the generated type makes a field with a default required. The form can't yet confirm a `places_change`: that is the next PR.
- **R7, `place_map` with the map off.** It is a 422 on `place_map` with "Turn on the public map first."
- **R8, the docs.** The docs table row's third column became "A place you haven't chosen, and the exact location.", and the paragraph on changing the server names the places' choices.
- **R9, `place_map` names its place (the whole-branch review).** A Sharing save's `place_map` is `{survey_id, display, size}`. A `survey_id` that isn't the place in use, an unknown one included, is 409 `place_changed` ("The place in use changed. Reload the page and try again."), so a choice the page made for one place is never stored on a place deployed since.
- **R10, a Sharing save's audit rows name the places (the whole-branch review).** After its `sharing.update` row, which still names `places` and no place, kind, or size, the save writes one `survey.map` row (`<id> display=<kind> size=<n>`, Decision 18) for each display it stores: its `place_map`'s and each one the hold changed. Displays cleared because the server changed get no row each.

**Size** (an estimate, set against how PR 2a and PR 2b ran: each merged at about twice its plan's figure): about 45 files, +2,800 to 3,400 lines, more than half of them tests. To maintain afterwards: two columns on a place and one `device` row; one module of rules; two routes; one list in the block; the test that holds the preview to the gate.

**Decisions.** The maintainer's are marked; the maintainer took the plan's thirteen recommendations on 2026-12-03. The rest are calls made while writing this, open to change.

1. **Each place has its own display, and a new place takes the last place's (maintainer, the design).** The exact location carries over this way and no other way: as where the deploy review's choice starts, shown before the deploy is confirmed.
2. **A place can be left off the map, and places used before the map was turned on start off (maintainer, the design).**
3. **A place is never shown more exactly than the server receives (maintainer, the design).** An area no smaller than the server's; the street block only while the server receives the exact location, and only for Traffic Monitor's server.
4. **Sizes nest; kinds don't (the design).** Making a size larger asks nothing. Nothing switches a place between an area and a block by itself.
5. **A place gets a display at a deploy only while the map is on for the device (maintainer).** With the map off, a deploy stores none, so no place deployed from now on appears on the day the map is turned on.
6. **Only the deploy review and a place's own dialog set a display (maintainer).** The place form doesn't. A planned place has none until it is deployed.
7. **A place put in use without the deploy review gets none (maintainer):** by a hand edit of `config.yml`, by the upgrade's import, or as a new unit's first place.
8. **Turning the map off keeps the places' displays; changing the server clears them (maintainer).** Turning the map on again while places have a display asks first, with how many will show.
9. **A save that leaves the map on holds every place to the server's choice, after asking.** A smaller area takes the server's size; a place shown from the exact location is set to off; with No location for the server every place is set to off. The save answers what would change and is repeated with a confirmation, so the rule has one copy, in the control app. A place set to off this way stays off when the server's choice is made finer again.
10. **A place shown as its street block stays so after the device moves on (maintainer).** A past place can be turned on only as an approximate location (the design).
11. **The list holds at most 200 places (maintainer):** the place in use, then used places, most recently changed first. A shown place past that isn't listed, and the API says how many aren't.
12. **The map for an operator's own server, for an approximate location only (the design), behind the same "Not live yet" (maintainer).**
13. **The largest size is offered for a place as for the server and a copy (maintainer).** No special case for 3.4 mi.
14. **A deploy stores only the display its request carries.** A request with none leaves the place as it is, so a page from before this PR, or any client that shows no review line, never puts a place on the map.
15. **The places' displays belong to one server.** A `device` row names the server they were chosen for; the follow step and the Sharing save clear them when the upload goes to another, by whatever path it changed.
16. **No flow changes, and no change to the notice.** Its public map section stays "Not offered yet." until the map goes live.
17. **The Sharing form's box loses "A point rounded to about 100 m" here, not in PR 2d (maintainer),** so the words are right in whichever release this PR reaches.
18. **Audit rows name a place by its id and the display by its kind and size** (`survey.map`, `<id> display=area size=4`), which identify no location.
19. **The Pi plan turns the map to live on the bench unit by a hand edit of `/etc/traffic-monitor/manifest.json` (maintainer),** put back afterwards. The installer has no option for it and gets none.
20. **Plate Recognizer is shelved and is the exception here:** nothing in this plan touches it.

## What it must do

Words in quotes are drafts until Task 1's stop. "The level" is the location level in force for the server the upload goes to, and the database's own size (8) when none is in force. "The map is on" means Share data and the public map are both granted for that server.

1. **The record.** State migration 15:
   - `surveys` gains `map_display` (`off`, `area`, `exact`, or NULL for none chosen) and `map_size` (1, 2, 4, 8, 32, or NULL). A place has both or neither, held by the size column's CHECK. The size is the area shown for `area`, the area the map shows when no block can be for `exact`, and kept for `off`.
   - `surveys.map_mode`, and `survey_sensors.map_block_ref` and `map_side`, are dropped (`ALTER TABLE … DROP COLUMN`; tried on SQLite 3.46.1 and 3.53.1 with their CHECKs). Nothing ever wrote them.
   - Every place and sensor row is kept.
   - A `device` row, `public_map_target`, names the server the displays were chosen for (`maintainer` or `own:<host>`, the consent rows' target key). It is written with every display.
2. **What a display may be** (`held`), for the level:
   - No location for the server: `off` only.
   - Approximate at size L: `off`, or `area` at L or larger.
   - Exact: `off`, or `area` at any size; `exact` only for Traffic Monitor's server.
   - A choice past the limit is made coarser this way: its size becomes L when it was smaller; `exact` becomes `off`; anything becomes `off` under No location.
3. **Where a deploy's choice starts** (`start`): the place's own display if it has one, `off` included; else a copy of the display of the place in use, if that has one; else the device default (No location is `off` at size 8; an approximate default is `area` at its size). Each is held to the level. The API answers it with its source; it stores nothing.
4. **A deploy** (`POST /api/v1/surveys/{id}/deploy`) takes an optional `map` (`{display, size}`): what the review showed, stored on the place in the same save.
   - Left out, the place's display stays as it is.
   - 409 `map_off` while the map isn't on: "Turn on the public map on the Sharing page first."
   - 422, field `map`, for a choice item 2 doesn't allow: "A place can't show more exactly than the server receives."
   - 409 `no_location` for `area` or `exact` at a place with no location: "This place has no location, so there is nothing to show."
5. **Setting one place** (`PUT /api/v1/surveys/{id}/map`, admins, body `{display, size}`) for the place in use or a used place. It answers the place.
   - 409 `map_off`, 422 (field `display` or `size`), and 409 `no_location`, as item 4.
   - 409 `not_used` for a planned place: "A planned place is chosen for when you deploy it."
   - 409 `not_here` for `exact` at a used place that isn't `exact` already: "The street block is chosen while the device is at the place."
   - It writes `config.yml`'s list first, then the place, then an audit row (`survey.map`, Decision 18). An unchanged choice writes nothing and no row.
6. **The list.** `sharing.public_places` in `config.yml` holds a place when the map is on, the place is in use or used, it has a location the square can take, and its display, held to the level, is `area` or `exact`.
   - An `area` entry is `{mode: area, lat, lon, radius_m}` from `square.area` at the place's size. An `exact` entry is `{mode: block, …}` with the area of its size. (The gate sends a `block` entry only over https with the exact location in force, as PR 2a built it.)
   - At most 200: the place in use, then used places, most recently changed first.
   - The follow step keeps it equal to the record on every reconcile, as it keeps the rest of the block. A hand edit is written back.
   - It is rewritten in the same save by: a deploy; `PUT …/map`; a location correction of a place in use or used; a place's deletion; and a Sharing save.
7. **The Sharing save** (`PUT /api/v1/sharing`).
   - `public_map: true` is allowed for an own server. "The public map isn't live yet." stays for both servers.
   - The body takes an optional `place_map` (`{survey_id, display, size}`): with `public_map` true it sets the display of the place in use in the same save, under item 5's rules but `map_off`. `survey_id` names the place the page showed. The refusals, in order: with `public_map` false 422 (field `place_map`); with no place in use 409 `no_place` ("No place is in use."); with a `survey_id` that isn't the place in use, an unknown one included, 409 `place_changed` ("The place in use changed. Reload the page and try again."); then `no_location` and the 422 as in item 5. Left out, no place's display is set, so a map turned on with no choice shows only places that already had one, after the confirmation below.
   - A save that leaves the map on holds every stored display to the level it saves (item 2) and stores the result.
   - A save that would change what the map lists, other than by its own `place_map`, answers 409 `places_change` ("Saving this changes what the public map shows.") with `detail` `{shown, resized, turned_off}`: places that will be listed and aren't now, areas that take a larger size, and places set to off. Nothing is saved. The same body with `confirm_places: true` saves.
   - A save that leaves the map off changes no display.
   - The audit row's field list gains `places` when a display was stored or cleared. A `survey.map` row follows it for each display stored (R10).
8. **Changing the server** clears every place's display: in the Sharing save, and in the follow step when the server changed in the file (Decision 15). It asks nothing, as the other choices start again today.
9. **What the API answers.**
   - `GET /surveys`: each place gains `map` (`{display, size, listed}`; display and size null for none chosen) and `map_start` (`{display, size, source}`, `source` one of `own`, `last_place`, `default`; null while the map is off). The state gains `public_map`: `{live, on, target, limit, shown, left_out}`, where `limit` is the most exact display item 2 allows now (`{display, size}`; `off` with a null size under No location), `shown` the places chosen to show, and `left_out` those of them the list doesn't hold.
   - `GET /sharing`: `map_places` (`{shown, left_out}`) for every user; and for admins `map_place`, the place in use and where its choice starts (`{survey_id, display, size, source, has_location}`; null with no place in use, and for a viewer).
10. **What the public map is given** (`GET /api/v1/surveys/{id}/map/preview`, admins, `Cache-Control: no-store`, no audit row). Query: `display`, `size`, and optionally `location` and `location_size`, the server's choice to judge by when a form hasn't saved it yet (default: the level). It answers `{listed, payload}`: `payload` is `{"public_map": {"places": {<id>: {mode, lat, lon, radius_m}}}}` as the gate would send it for this place alone, or with no place. It works for a planned place and while the map is off, since the deploy review and the Sharing form ask before either is true. A choice item 2 doesn't allow is 422.
11. **The box's words** on the Sharing form, for Traffic Monitor's server: "Each place you choose, as an approximate location or as its street block. You choose them on the Location page." The docs' table row follows.
12. **What doesn't change:** `flows.json`; the notice; what a server receives for any level; the deploy review and the Location page (PR 2d); the public map box, which stays "Not live yet", so on an installed device the map can't be turned on, every write above answers `map_off` or "isn't live yet", and the list stays empty.

## Where the code stands that this plan touches

Read at `origin/dev` `35a708ad`.

- **The store:** `tm-control/backend/tm_control/core/state.py` (migration 3 creates `map_mode`, `map_block_ref`, `map_side`; migration 5 copies the last two into the rebuilt `survey_sensors`; 14 is the newest); `modules/location/places.py` (`Survey`, `_SURVEY_COLUMNS`, `_LIST_ORDER`: in use, planned, then used by `updated_at`; `set_in_use` stamps both places' `updated_at`; `set_keep_pictures` is the pattern for a setter that leaves it alone).
- **The block:** `modules/location/config.py` already has `PublicPlace`, `SharingBlock.public_places`, `_parse_places`, and `set_sharing` writing the places as flow-style mappings.
- **The follow:** `modules/sharing/follow.py`: `wanted_block` (its docstring says "public_places is empty until a place lists itself"), `apply(app_state, config)`, and `run`, whose rules 1, 3, and 4 withdraw the map together with the level whenever they make the level coarser.
- **The Sharing routes:** `modules/sharing/router.py`: `SharingIn`, `SharingState`, `_check` (its map rule refuses any server but the maintainer's), `_record`, and `save_sharing`, which writes the file, then the rows, and runs the follow again when the rows fail.
- **The Location routes:** `modules/location/router.py`: `SurveyOut`, `PlacesState`, `DeployIn`, `deploy_place` (it calls `follow.apply` before the store changes), `correct_location` (it writes the file only for the place in use), `delete_place` (it writes no file).
- **The reconcile:** `modules/location/reconcile.py` puts a place in use without the deploy route in `_put_in_use`, `_create_in_use`, and `_follow`.
- **The level and the default:** `modules/sharing/consents.py` (`Level`, `DATABASE_LEVEL`, `exactness`, `Consents.level`, `target_key`, `MAINTAINER`); `modules/sharing/default.py` (`read`).
- **The preview's pattern:** `modules/sharing/sent.py` and `GET /sharing/preview`.
- **The gate** ("upload gate", `ae3349867027d005`): `publicMap()` sends `{places}` while the choices count and the map is on, each entry after `areaShape`, a block only with the exact location over https. "init config defaults" (`94136e5a6f092bb6`) passes `public_places` on when it is a mapping.
- **The page's words:** `tm-control/ui/src/modules/sharing/SharingForm.vue` (the map box's text), `docs/use/sharing.md` (the box's table row).
- **Tests:** `tm-control/backend/tests/test_state.py`, `test_places.py`, `test_sharing_follow.py` (`unit`, `grant`, `place`, `block`), `test_api_sharing.py` (`put`, `body`, `map_live`, `error`), `test_api_surveys.py` (`create`, `deploy`, `share`, `file_data`), `test_reconcile.py`, `test_openapi_document.py`; `script/tests/test_node_red_flows.py` (`gate`, `SHARING_ON`, `test_what_is_sent_is_what_the_gate_sends`), `script/tests/test_update_json.py`; `script/devpi/tests/test_web.py`.

## Global Constraints

- **The names and the words are those in "What it must do".** No task picks another, and the words change only by the maintainer's edit.
- **Nothing puts a place on the map but a request that names it:** a deploy's `map`, `PUT …/map`, or a Sharing save's `place_map`. The reconcile, the follow step, the import, and a request without those never store a display other than a coarser one (item 7) or none (item 8).
- **Never more exact than the server receives.** `held` is the only rule for it, and `entries` applies it to every place it lists, whatever the store holds.
- **Node-RED does no geometry, and `flows.json` doesn't change.**
- **The block is a copy of the record.** The control app reads `public_places` from the file only to compare it with what the record asks for.
- **No coordinate, area, or host in a log line, an audit row, or an error message.** Audit rows carry a place's id, a display's kind, and a size. The preview's answer holds coordinates: admins only, `no-store`, never logged.
- **`sharing_consents` rows are never edited or deleted.**
- **Python:** CI and the devices run 3.13; the dev venv is 3.14. Run the backend suite once under Python 3.13 or older before the hand-off. `places.py` has a method named `list`: annotate with its aliases (`_SurveyList`), never `list[...]`, below it.
- The API files (`tm-control/ui/src/api/openapi.json`, `schema.d.ts`) are regenerated in the same commit as any model or route change, and `tm-control/ui/tests/fake-api.ts` follows the new shapes so the UI builds.
- No coordinate in any fixture, commit, PR text, or screenshot other than the docs' example `45.52252, -122.69120`, the fixtures' `45.0, -122.0`, and the square's fixed cases. No host in a fixture but `tb.example.invalid`, `other.example.invalid`, and the maintainer's public one.
- A sensor's heading and pose belong to the Mounting form: nothing here reads, writes, or shows them.
- The public map box stays "Not live yet": `tmsetup_sharing_public_map_live` keeps its default, and no installer option is added.
- No request to a public Overpass server, Nominatim, or another volunteer-run OpenStreetMap service, by a test, a session, or the code.
- Services are judged by state, exit status, and API answers, never by log text.
- Plate Recognizer is shelved: no change, pin, or bench item for it.
- Every commit ends with the trailer block from the repo's `CLAUDE.md` (Assisted-by / AI-Model / AI-Effort / AI-Role); never `Co-Authored-By`. Docs follow "Writing docs" in `docs/development/contributing.md`; `mkdocs build --strict` passes. Nothing public names a device, a bench site, a partner, another repository or server, or another product as an example.
- The PR's title starts `map-area PR 2c: `, and its first body line is the `Series:` line.
- On a dev Pi: Frigate's detection, snapshots, and recording stay off. No item in this plan needs them.
- Off-device checks before each commit, from the repo root in the dev venv: `python -m pytest container/node-red-tm/schema/tests script/tests tm-control/backend/tests`; for tasks that regenerate the API files also the pinned Node image's `npm ci && npm run build && npm test`; for docs tasks `~/.venvs/tm-docs/bin/mkdocs build --strict`.

## Review Focus

1. **A deploy while the map is on.** The file as the deploy saves it lists the new place with its own area and the place it replaced as it was; it never holds one place's id beside another's area. A deploy without a `map` lists nothing new. Tests in Task 6 (`test_a_deploy_lists_the_new_place_in_the_same_save`, `test_a_deploy_without_a_map_shows_no_place_nobody_chose`).
2. **The server's choice made coarser by a path that asks nothing:** the upload turned off in the file, the server changed in the file, a missing block. No entry is finer than the level the block is written for, and none belongs to another server. Tests in Task 3 (`test_entries_are_held_to_the_level_whatever_the_store_holds`) and Task 4 (`test_a_missing_block_lists_no_place`, `test_a_changed_host_clears_the_places_displays`, `test_a_host_changed_while_the_upload_was_off_clears_them_too`).
3. **A listed place that isn't in use is corrected or deleted.** The list follows in the same request. Tests in Task 6 (`test_correcting_a_used_place_moves_its_entry_in_the_same_save`, `test_deleting_a_shown_place_takes_it_off_the_list`).
4. **A place the square can't take, a place with no location, more than 200 shown places.** None is an error; each is left out, and the API says a shown place isn't listed. Tests in Task 3 (`test_a_place_without_a_usable_point_is_left_out_and_counted`, `test_the_list_stops_at_200_with_the_place_in_use_first`) and Task 5 (`test_the_state_counts_the_places_left_out`).
5. **A page or a client from before this PR.** A Sharing save with no `place_map` and no `confirm_places` can still turn the map off and save every other field, and can't show a place without the confirmation. Tests in Task 7 (`test_an_old_pages_save_turns_the_map_off`, `test_turning_the_map_on_again_asks_before_places_show`).

A viewer is covered by each task's own tests: every new route answers 403, and `GET /sharing` gives a viewer counts only.

---

### Task 1: The words

**Files:** none (the plan's "What it must do" takes the maintainer's edits).

- [ ] **Step 1: Show the maintainer, and stop:**
  - the box's sentence (item 11) and the docs' table row that follows it;
  - the seven error messages: `map_off`, the 422, `no_location`, `not_used`, `not_here`, `no_place`, `places_change`;
  - the audit row's shape (Decision 18).
- [ ] **Step 2: Take the maintainer's edits** into "What it must do". Nothing is built before this.

### Task 2: The record

**Files:**
- Modify: `tm-control/backend/tm_control/core/state.py`, `modules/location/places.py`, `script/update.json`
- Test: `tm-control/backend/tests/test_state.py`, `test_places.py`

**Interfaces:**
- Produces, `state.py`: migration 15 appended (the next number if another landed first), in this order: `ALTER TABLE surveys DROP COLUMN map_mode`; `ALTER TABLE survey_sensors DROP COLUMN map_block_ref`; `… DROP COLUMN map_side`; `ALTER TABLE surveys ADD COLUMN map_display TEXT CHECK (map_display IN ('off', 'area', 'exact'))`; `ALTER TABLE surveys ADD COLUMN map_size INTEGER CHECK (map_size IN (1, 2, 4, 8, 32) AND (map_size IS NULL) = (map_display IS NULL))`. Its comment says what the two hold.
- Produces, `places.py`:
  - `class MapDisplay(NamedTuple)`: `display: str` (`off`, `area`, `exact`), `size: int` (one of `square.SIZES`).
  - `Survey` gains `map_display: str | None` and `map_size: int | None`; `_SURVEY_COLUMNS` gains both. `Survey.shown_as -> MapDisplay | None` (a property: None for none chosen).
  - `Places.set_maps(self, displays: dict[str, MapDisplay | None]) -> None`: writes each place's display (None clears it) in one transaction, and leaves `updated_at` alone. `ValueError`, before anything is written, for a display or size outside the lists.
  - `Places.clear_maps(self) -> int`: clears every place's display; the number it cleared.
- `script/update.json`: `state_schema` 15.

- [ ] **Step 1: Write the failing tests.**
  - `test_state.py`, by the pattern of `test_migration_12_adds_the_update_history_and_keeps_every_place`, from a database at the version before:
    - `test_migration_15_adds_the_map_display_and_keeps_every_place`: two places (one with `map_mode` set to `block` by hand) and two sensor rows (one with `map_block_ref` and `map_side` set) come back equal on every kept column; `map_display` and `map_size` are NULL; `PRAGMA table_info` names neither `map_mode`, `map_block_ref`, nor `map_side`; `PRAGMA foreign_key_check` is empty.
    - `test_a_place_has_a_display_and_a_size_or_neither`: `IntegrityError` for a display with no size, a size with no display, the display `point`, and size 3; `('off', 8)`, `('area', 32)`, and `('exact', 1)` are stored.
  - `test_places.py`:
    - `test_a_new_place_has_no_map_display`: both fields None, `shown_as` None.
    - `test_set_maps_writes_several_places_and_leaves_updated_at_alone`: two places set in one call, one cleared with None; each `updated_at` is unchanged.
    - `test_set_maps_refuses_a_display_or_size_it_does_not_know`: `ValueError` for `("point", 4)` and `("area", 3)`, and the other place named in the same call is unchanged.
    - `test_clear_maps_counts_what_it_cleared`: 2 of 3 places had one → 2, and all three read None.
- [ ] **Step 2: Run** `python -m pytest tm-control/backend/tests/test_state.py tm-control/backend/tests/test_places.py`. The new ones fail.
- [ ] **Step 3: Write the migration and `places.py`.** A test that named a dropped column follows.
- [ ] **Step 4: Run** `python -m pytest tm-control/backend/tests script/tests/test_update_json.py`. PASS.
- [ ] **Step 5: Commit** ("Give a place its public map display, and drop three columns nothing used").

### Task 3: The rules

**Files:**
- Create: `tm-control/backend/tm_control/modules/sharing/public_map.py`, `tm-control/backend/tests/test_public_map.py`

**Interfaces:**
- Consumes: Task 2's `MapDisplay`, `Survey`, `Places`; `consents.Level`, `DATABASE_LEVEL`, `Consents`, `MAINTAINER`; `square.area`; `config.PublicPlace`.
- Produces, `public_map.py` (level None reads as `DATABASE_LEVEL` everywhere; `target` is the consent rows' target key):
  - `MOST = 200`; `KEY = "public_map_target"`.
  - `limit(level: Level | None, target: str | None) -> MapDisplay | None`: the most exact display allowed. None under No location and with no target; `MapDisplay("area", L)` for approximate at L; for the exact level `MapDisplay("exact", 1)` when `target == MAINTAINER`, else `MapDisplay("area", 1)`.
  - `held(chosen: MapDisplay, level: Level | None, target: str | None) -> MapDisplay`: item 2. With no limit, `MapDisplay("off", chosen.size)`. Otherwise the size is the larger of the chosen and the limit's; `exact` under an `area` limit becomes `off`; `off` stays `off`.
  - `allowed(chosen, level, target) -> bool`: `held(…) == chosen`.
  - `start(own: MapDisplay | None, last: MapDisplay | None, default: Level, level: Level | None, target: str | None) -> tuple[MapDisplay, str]`: item 3, with the source `own`, `last_place`, or `default`. A default of No location is `MapDisplay("off", DATABASE_LEVEL.size)`.
  - `class Listing(NamedTuple)`: `places: dict[str, PublicPlace]`, `shown: int`, `left_out: int`. `NOTHING = Listing({}, 0, 0)`.
  - `entries(surveys: Sequence[Survey], level: Level | None, target: str | None) -> Listing`: item 6, over the places in use or used, in the order given. `shown` counts those whose held display is `area` or `exact`; `left_out` those of them with no point, a point `square.area` refuses, or past `MOST`.
  - `moved(surveys: Sequence[Survey], survey_id: str) -> list[Survey]`: the places as `Places.set_in_use(survey_id)` will leave them, for a list written before the store changes: that place first with status `in_use`, the place that was in use next with status `used`, the rest in their order.
  - `on(consents: Consents, target: str | None) -> bool`: `share_data` and `public_map` are granted for the target.
  - `chosen_for(state: State) -> str | None`: the `device` row.
  - `store(state: State, target: str, displays: dict[str, MapDisplay | None]) -> None`: `forget_other`, then `Places.set_maps`, then the row set to `target`.
  - `forget_other(state: State, target: str | None) -> int`: when a target is given and the row names another, `Places.clear_maps()` and the row removed; the number of displays cleared, else 0.
  - `class Changes(NamedTuple)`: `displays: dict[str, MapDisplay]`, `listing: Listing`, `shown: int`, `resized: int`, `turned_off: int`.
  - `changes(surveys: Sequence[Survey], listed_now: Collection[str], level: Level | None, target: str | None, own: dict[str, MapDisplay] | None = None) -> Changes`: item 7's hold. `displays` is every stored display that `held` changes, plus `own`; `listing` is `entries` over the places with those applied; `shown` counts listed ids in neither `listed_now` nor `own`; `resized` and `turned_off` count, among places in use or used, the `area` displays whose size grew and the `area` or `exact` displays that became `off`.
- The module's docstring states items 2, 3, and 6 and names the test that holds the preview to the gate (Task 8). Nothing in it logs.

- [ ] **Step 1: Write the failing tests** in `test_public_map.py` (places built as `Survey` values; the docs' point is 45.52252, -122.69120).
  - `test_the_limit_for_each_level(level, target, expected)`: none → None; approximate 4 → `("area", 4)`; None → `("area", 8)`; exact with `MAINTAINER` → `("exact", 1)`; exact with `own:other.example.invalid` → `("area", 1)`; any level with target None → None.
  - `test_held_makes_a_choice_no_finer_than_the_level(chosen, level, target, expected)`: under approximate 4: `area 2` → `area 4`; `area 8` → `area 8`; `exact 2` → `off 4`; `off 1` → `off 4`. Under none: `area 8` → `off 8`; `exact 1` → `off 1`. Under exact on the maintainer's: `exact 1`, `area 1`, `off 2` unchanged. Under exact on an own server: `exact 2` → `off 2`; `area 1` unchanged.
  - `test_allowed_is_held_unchanged`.
  - `test_where_a_choice_starts(own, last, default, level, target, expected)`: own `off 4` wins over a last place's `exact 1` → `(off 4, "own")`; no own, last `exact 1`, the exact level on the maintainer's → `(exact 1, "last_place")`; the same under approximate 4 → `(off 4, "last_place")`; neither, default approximate 2, level approximate 8 → `(area 8, "default")`; neither, default none → `(off 8, "default")`.
  - `test_entries_list_the_shown_places_as_the_gate_takes_them`: a place in use at the docs' point with `area 4` → `{mode: area, 45.5225, -122.6925, 340}`; a used place at 45.0, -122.0 with `exact 4`, the exact level on the maintainer's → `{mode: block, 45.0025, -122.0025, 341}`; a planned place with a display, a place set `off`, and a place with none are absent; `shown` 2, `left_out` 0.
  - `test_entries_are_held_to_the_level_whatever_the_store_holds`: the same two under approximate 8 → the first at 45.52, -122.69, 680 and the second absent; under none → no entry and `shown` 0; under exact for an own server → the second absent.
  - `test_a_place_without_a_usable_point_is_left_out_and_counted`: `area 4` with no latitude, and with latitude 91: no entry, `shown` 2, `left_out` 2.
  - `test_the_list_stops_at_200_with_the_place_in_use_first`: 201 shown places in list order → 200 entries, the place in use among them, the last used place absent, `left_out` 1.
  - `test_moved_puts_the_new_place_first_and_the_old_one_next`.
  - `test_store_records_the_server_and_forgets_another_servers_choices`: `store(state, MAINTAINER, {a: area 4})`, then `store(state, "own:other.example.invalid", {b: area 8})`: `a` reads None, `b` `area 8`, `chosen_for` the own target.
  - `test_forget_other_leaves_the_same_servers_choices_and_no_target_alone`: 0 for the same target and for None; the count for another, after which `chosen_for` is None.
  - `test_changes_hold_every_place_and_count_what_follows`: places in use or used `a` `area 2`, `b` `exact 1`, `c` `off 1`, `d` `area 8`, and `e` with none; `listed_now` `{a, b}`; approximate 4; `own` `{e: area 4}`. `displays` is `{a: area 4, b: off 4, c: off 4, e: area 4}`; the listing holds `a`, `d`, and `e`; `resized` 1, `turned_off` 1, `shown` 1 (`d`).
- [ ] **Step 2: Run** the file. It fails.
- [ ] **Step 3: Write `public_map.py`.**
- [ ] **Step 4: Run** `python -m pytest tm-control/backend/tests`. PASS.
- [ ] **Step 5: Commit** ("Work out what a place may show on the public map, and which places are listed").

### Task 4: The follow lists the places

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/follow.py`
- Test: `tm-control/backend/tests/test_sharing_follow.py`

**Interfaces:**
- Consumes: Task 3.
- Produces:
  - `wanted_block(target, host, share_data, level, place, public_map, places: dict[str, PublicPlace] | None = None) -> SharingBlock`: `public_places` is `places` while sharing data is granted and `public_map` is true, else empty. `sent.py`'s call is unchanged.
  - `apply(app_state, config: NodeRedConfig, surveys: Sequence[Survey] | None = None) -> bool`: as today, with the list from `public_map.entries(surveys, level, target)` when `public_map.on(consents, target)`; `surveys` None reads `Places(app_state.state).list()`. A caller passes the places as its own save will leave them.
  - `run(app_state) -> bool`: after rule 3, `public_map.forget_other(app_state.state, target)`; a count above 0 is logged ("sharing: %d places' map choices cleared, as the server changed").
- The module's docstring gains the list in rule 4's last step, the clearing after rule 3, and what `apply`'s `surveys` is for.

- [ ] **Step 1: Write the failing tests** (a helper `show(unit, survey_id, display, size, status="in_use", lat=45.0, lon=-122.0)` creates a place in the store and stores its display for the maintainer's target; `grant(unit, "share_data", "public_map", level=…)`).
  - `test_the_block_lists_a_shown_place`: map on, level approximate 4, the place in use `area 4` → the file's `public_places` is `{SURVEY: {mode: area, lat: 45.0025, lon: -122.0025, radius_m: 341}}` after `run`.
  - `test_no_place_is_listed_while_the_map_is_off`, and `test_no_place_is_listed_while_share_data_is_not_granted`: the display stays in the store; the block's list is empty.
  - `test_a_hand_added_place_is_written_back`: an entry typed into `public_places` is gone after `run`; an entry removed by hand is back.
  - `test_a_missing_block_lists_no_place`: map on, the block deleted → rule 4 withdraws the map, the new block lists nothing, and the display is still stored.
  - `test_a_changed_host_clears_the_places_displays`: the host edited in the file → after `run` every display is None and `chosen_for` is None.
  - `test_a_host_changed_while_the_upload_was_off_clears_them_too`: upload off (run), host edited (run) → cleared, though rule 3 withdrew nothing.
  - `test_turning_the_upload_off_keeps_the_places_displays`.
  - `test_apply_lists_the_places_it_is_given`: `apply(app_state, config, surveys)` with a second place added to the given list → `config`'s block lists both before anything is saved, and the store is unchanged.
  - `test_no_coordinate_in_any_log_line` extends the file's log test over a run that clears displays.
- [ ] **Step 2: Run** the file. The new ones fail.
- [ ] **Step 3: Write it.**
- [ ] **Step 4: Run** `python -m pytest tm-control/backend/tests script/tests`. PASS.
- [ ] **Step 5: Commit** ("Keep the sharing block's public places equal to the record").

### Task 5: Set one place, and what the API answers

**Files:**
- Modify: `tm-control/backend/tm_control/modules/location/router.py`, `modules/sharing/default.py` (its docstring: the default is now also where a place's map choice starts)
- Modify: `tm-control/ui/src/api/openapi.json`, `schema.d.ts`, `tm-control/ui/tests/fake-api.ts`
- Test: `tm-control/backend/tests/test_api_surveys.py`, `test_openapi_document.py`

**Interfaces:**
- Consumes: Tasks 2 to 4; `download.BodySize`; `default.read`.
- Produces, `location/router.py`:
  - `class MapChoice(BaseModel)`: `display: Literal["off", "area", "exact"]`, `size: BodySize` (required).
  - `class PlaceMap(BaseModel)`: `display: Literal["off", "area", "exact"] | None`, `size: Size | None`, `listed: bool`.
  - `class MapStart(BaseModel)`: `display: Literal["off", "area", "exact"]`, `size: Size`, `source: Literal["own", "last_place", "default"]`.
  - `class MapLimit(BaseModel)`: `display: Literal["off", "area", "exact"]`, `size: Size | None`.
  - `class MapState(BaseModel)`: `live: bool`, `on: bool`, `target: Literal["maintainer", "own"] | None`, `limit: MapLimit`, `shown: int`, `left_out: int`.
  - `SurveyOut.map: PlaceMap`, `SurveyOut.map_start: MapStart | None`; `PlacesState.public_map: MapState`. With an unreadable file: `on` false, `limit` `off`, zeros. `listed` is membership in `entries`' places for the record as it stands. `map_start` for the place in use is `start(own, None, …)`.
  - `PUT /{survey_id}/map` (`require_admin`, body `MapChoice`, response `SurveyOut`): item 5. `_reconciled` first; under the lock: the place, the refusals in item 5's order (`map_off`, `not_used`, `no_location`, the 422, `not_here`), then `follow.apply(app_state, config, surveys)` with the place's new display in the list, `save_config` when it changed, `public_map.store`, the audit row.
- The router's header comment lists the route.

- [ ] **Step 1: Write the failing tests** in `test_api_surveys.py` (helpers: `map_on(admin, level=…)` sets the token, makes the map live as `test_api_sharing.map_live` does, and saves Share data and the map with a level; `put_map(client, survey_id, display, size)`).
  - `test_setting_a_places_map_display_lists_it_in_the_same_save`: map on at approximate 4, the place in use at the docs' point; `PUT … {area, 4}` answers the place with `map` `{area, 4, listed: true}`; the file holds its entry (45.5225, -122.6925, 340) before any other request; one audit row `survey.map` with `<id> display=area size=4`.
  - `test_an_unchanged_choice_writes_nothing`: the same body again: no backup file added, no audit row.
  - `test_a_place_is_never_set_finer_than_the_server_receives(display, size, field)`: under approximate 4, `area 2` → 422 field `size`, `exact 4` → 422 field `display`; nothing stored.
  - `test_the_refusals_of_a_places_map(case)`: `map_off` with the map off; `not_used` for a planned place; `no_location` for a place created without a point; `not_here` for `exact` at a used place under the exact level; 404 for an unknown id; 403 for a viewer.
  - `test_a_used_place_can_be_shown_as_an_area_and_turned_off`: both list and unlist it in the file.
  - `test_a_place_shown_as_its_block_keeps_it_after_the_unit_moves`: `exact` at the place in use (the exact level, https, the maintainer's server), then another place deployed: the first is still `exact`, listed `mode: block`, and `PUT … {exact, 2}` on it is accepted.
  - `test_places_answer_their_map_display_and_where_a_deploy_would_start`: with the map on and the place in use `area 4`: a planned place's `map` is all null and not listed, its `map_start` `{area, 4, last_place}`; a used place set `off` answers `map_start` with source `own`; with no display on the place in use and the default at approximate 2 under level 8, a planned place's is `{area, 8, default}`.
  - `test_map_start_is_null_while_the_map_is_off`.
  - `test_the_state_says_what_the_map_allows(case)`: `public_map` for the map off (`on` false), on at approximate 4 (`limit` `{area, 4}`), on at exact on the maintainer's (`{exact, 1}`), No location (`{off, null}`), and `live` following the manifest.
  - `test_the_state_counts_the_places_left_out`: a shown place whose point the square refuses → `shown` 1, `left_out` 1, its `map.listed` false.
  - `test_openapi_document.py`: the route and the five models are declared.
- [ ] **Step 2: Run** `python -m pytest tm-control/backend/tests`. The new ones fail.
- [ ] **Step 3: Write it.**
- [ ] **Step 4: Regenerate the API files;** `fake-api.ts`'s places state takes the new fields (map off, nothing shown). Run the UI's build and tests. PASS.
- [ ] **Step 5: Run** `python -m pytest tm-control/backend/tests script/tests`. PASS.
- [ ] **Step 6: Commit** ("Set a place's public map display, and answer what the map allows").

### Task 6: A deploy, a correction, and a deletion keep the list

**Files:**
- Modify: `tm-control/backend/tm_control/modules/location/router.py`
- Modify: `tm-control/ui/src/api/openapi.json`, `schema.d.ts`
- Test: `tm-control/backend/tests/test_api_surveys.py`, `test_reconcile.py`

**Interfaces:**
- Consumes: Tasks 3 to 5.
- Produces:
  - `DeployIn.map: MapChoice | None = None`. `deploy_place`: item 4's refusals before anything is written; `follow.apply(app_state, config, surveys)` with `public_map.moved(places.list(), place.id)` and the place's new display in it; after `set_in_use`, `public_map.store` when `map` was given and differs; an audit row `survey.map` beside `survey.deploy` then.
  - `correct_location`: for a used place while the map is on, the file is loaded, `follow.apply` is given the places with the corrected point, and the file is saved when it changed, before the store. The place in use passes the corrected point in the same way.
  - `delete_place`: while the map is on, `follow.apply` with the places less this one, and the file saved when it changed, before the pictures and the place are removed.
- `reconcile.py` doesn't change: the tests below hold that it stores no display.

- [ ] **Step 1: Write the failing tests.**
  - `test_api_surveys.py`:
    - `test_a_deploy_lists_the_new_place_in_the_same_save`: map on at approximate 4, the place in use (the docs' point) `area 4`; deploy a planned place at 45.0, -122.0 with `map` `{area, 4}`: the file as the deploy saved it, read before any other request, lists both ids, the new one at 45.0025, -122.0025, 341 and the old one at 45.5225, -122.6925, 340.
    - `test_a_deploy_without_a_map_shows_no_place_nobody_chose`: the same deploy with no `map`: the new place has no display, and the list holds the old place alone.
    - `test_a_place_deployed_again_keeps_its_display`: a used place set `off`, deployed with no `map`, is still `off`; one that was `area 8` is listed again as it was.
    - `test_a_deploys_map_is_refused_as_a_places_is(case)`: `map_off`, the 422 with field `map`, `no_location`; in each the unit hasn't moved and the file is unchanged.
    - `test_a_deploy_can_choose_the_street_block`: the exact level on the maintainer's server over https: `map` `{exact, 4}` on a planned place is stored and listed `mode: block`.
    - `test_correcting_a_used_place_moves_its_entry_in_the_same_save`: a used place `area 1`, level exact; a correction across a square's edge changes its entry's centre in the file, read before any other request. With the map off, the same correction writes no file.
    - `test_correcting_the_place_in_use_moves_its_entry_and_its_area`.
    - `test_deleting_a_shown_place_takes_it_off_the_list`: in the file after the delete; with the map off no file is written.
  - `test_reconcile.py`:
    - `test_a_place_put_in_use_by_a_hand_edit_gets_no_display`: map on, `survey_id` edited in the file to a planned place's → after the reconcile that place is in use with no display and isn't listed.
    - `test_an_imported_place_and_a_first_place_get_no_display`.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write it.** `deploy_place`'s and the two others' docstrings say what they do to the list.
- [ ] **Step 4: Regenerate the API files.** Run `python -m pytest tm-control/backend/tests script/tests` and the UI's build and tests. PASS.
- [ ] **Step 5: Commit** ("Keep the public places right through a deploy, a correction, and a deletion").

### Task 7: The Sharing save

Marked tricky: one save writes the file, the consent rows, and the places' displays, and decides whether to ask first.

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/router.py`
- Modify: `tm-control/ui/src/modules/sharing/SharingForm.vue` (the box's sentence only), `tm-control/ui/tests/sharing-form.spec.ts`, `tm-control/ui/tests/fake-api.ts`, `tm-control/ui/src/api/openapi.json`, `schema.d.ts`
- Test: `tm-control/backend/tests/test_api_sharing.py`, `test_openapi_document.py`

**Interfaces:**
- Consumes: Tasks 3 to 5 (`MapChoice`, `MapStart`'s fields).
- Produces, `sharing/router.py`:
  - `class MapPlaces(BaseModel)`: `shown: int`, `left_out: int`. `class MapPlace(BaseModel)`: `survey_id: str`, `display: Literal["off", "area", "exact"]`, `size: Size`, `source: Literal["own", "last_place", "default"]`, `has_location: bool`.
  - `SharingState.map_places: MapPlaces`; `SharingState.map_place: MapPlace | None` (admins; `start(own, None, default, level, target)` for the place in use).
  - `SharingIn.place_map: MapChoice | None = None`, `SharingIn.confirm_places: bool = False`.
  - `_check`: the "only for Traffic Monitor's server" refusal goes; "isn't live yet" stays for both; `place_map` with `public_map` false is 422.
  - `save_sharing`, under the lock and after its checks: the places as stored, with every display dropped when `public_map.chosen_for` names another server than this save's; `place_map` judged by item 5's rules against the level being saved (`no_place`, `no_location`, the 422 with field `place_map`); then, when the save leaves the map on, `public_map.changes(…)` against the places listed now, and 409 `places_change` with its three counts as `detail` unless `confirm_places` or all three are 0. The block is written with `changes.listing.places`. After the rows: `public_map.forget_other`, then `public_map.store` when there is anything to store. A failure after the file is saved runs the follow again, as today.
  - The audit row's field list gains `places` (item 7).
- Produces, `SharingForm.vue`: the box's `text` is item 11's sentence. Nothing else in the form changes.

- [ ] **Step 1: Write the failing tests** in `test_api_sharing.py` (helpers: `place(client, display=None, size=None, status="in_use", lat=45.0, lon=-122.0)` creates a place in the store, with a display stored for the server in use; `displays(client)` reads every place's display).
  - `test_the_map_can_be_turned_on_for_an_own_server_once_live`: not live → 409 `map_not_live` for both servers; live → an own server's save records `public_map`.
  - `test_turning_the_map_on_with_a_choice_shows_the_place_in_use`: `public_map: true, place_map: {area, 8}` → the display stored, the file lists the place, `map_places.shown` 1, no confirmation asked.
  - `test_turning_the_map_on_with_no_choice_shows_no_place`: no display anywhere → saved without asking, the list empty.
  - `test_turning_the_map_on_again_asks_before_places_show`: two places with displays from before, the map off; `public_map: true` → 409 `places_change`, `detail` `{shown: 2, resized: 0, turned_off: 0}`, no consent row, the file unchanged; with `confirm_places: true` it saves and lists both.
  - `test_a_coarser_choice_for_the_server_holds_every_place`: map on at exact; places `area 2`, `exact 1`, `area 8`; a save at approximate 4 → 409 with `{shown: 0, resized: 1, turned_off: 1}`; confirmed → `area 4`, `off 4`, `area 8`, and the file lists two.
  - `test_no_location_for_the_server_turns_every_place_off`, and `test_a_place_turned_off_stays_off_when_the_choice_is_made_finer`.
  - `test_a_save_that_leaves_the_map_off_changes_no_display`: a coarser level with `public_map: false` stores nothing and asks nothing.
  - `test_an_old_pages_save_turns_the_map_off`: a body with neither new key and `public_map: false` saves, lists nothing, and keeps the displays.
  - `test_changing_the_server_clears_the_places_displays`: no confirmation; every display None afterwards; a `place_map` in the same save is stored for the new server.
  - `test_a_place_map_is_judged_by_the_level_being_saved`: a save at approximate 8 with `place_map` `{area, 4}` → 422 field `place_map`; `{exact, 8}` with the exact level saved in the same body on the maintainer's server → stored.
  - `test_a_place_map_needs_the_map_and_a_place(case)`: `public_map: false` → 422; no place in use → 409 `no_place`; a place with no location and `area` → 409 `no_location`.
  - `test_a_failed_save_of_the_displays_puts_the_file_back`: `public_map.store` made to raise → the error is raised, and the file's list equals the store's again.
  - `test_the_audit_row_names_places_and_never_a_display`: `places` is in the field list when a display changed; no size, kind, or id is.
  - `test_the_state_carries_the_map_counts_for_everyone_and_the_place_for_admins`: a viewer gets `map_places` and a null `map_place`; an admin gets `map_place` `{survey_id, area, 8, default, has_location: true}` for a place in use with no display under the database's size.
  - `test_openapi_document.py`: `SharingIn` has `place_map` and `confirm_places`.
  - `sharing-form.spec.ts`: the box's sentence is item 11's, and "rounded to about 100 m" appears nowhere on the form.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write it.** `save_sharing`'s docstring gains the order: the file, the rows, the displays.
- [ ] **Step 4: Regenerate the API files;** `fake-api.ts`'s `SHARING_STATE` and `SHARING_ON` take the new fields. Run the UI's build and tests, `python -m pytest tm-control/backend/tests script/tests`, and the backend suite once under Python 3.13 or older. PASS.
- [ ] **Step 5: Commit** ("Turn the public map on for the place in use, and hold every place to the server's choice").

### Task 8: What the public map is given

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/public_map.py`, `modules/location/router.py`, `tm-control/ui/src/api/openapi.json`, `schema.d.ts`
- Test: `tm-control/backend/tests/test_api_surveys.py`, `test_openapi_document.py`, `script/tests/test_node_red_flows.py`

**Interfaces:**
- Consumes: Task 3; `download.Location`, `QuerySize`, `DEFAULT_SIZE`.
- Produces, `public_map.py`:
  - `class MapPreview(BaseModel)`: `listed: bool`, `payload: dict[str, object]`.
  - `preview(survey: Survey, chosen: MapDisplay, level: Level | None, target: str | None, https: bool) -> MapPreview`: `entries` over this place alone, read as in use and with `chosen` as its display. An `exact` entry is left out when `https` is false, as the gate leaves it. `payload` is `{"public_map": {"places": {…}}}`.
- Produces, `location/router.py`: `GET /{survey_id}/map/preview` (`display`, `size: QuerySize`, `location: Location | None = None`, `location_size: QuerySize = DEFAULT_SIZE`; `require_admin`; `Cache-Control: no-store`) → `MapPreview`. The level is the query's when `location` is given, else the one in force. 404 for an unknown place; 422 for a choice `allowed` refuses, and for a `location` or size outside the lists.

- [ ] **Step 1: Write the failing tests.**
  - `test_api_surveys.py`:
    - `test_the_map_preview_shows_each_choice(display, size, expected)` for a place at the docs' point under the exact level on the maintainer's server: `off` → `listed` false and no place; `area` at 1, 2, 4, 8, 32 → the square's centres with 85, 170, 340, 680, 2719; `exact 4` → `mode: block` with the size-4 area.
    - `test_the_map_preview_works_for_a_planned_place_and_while_the_map_is_off`.
    - `test_the_map_preview_judges_by_the_level_it_is_given`: `display=area&size=2&location=approximate&location_size=4` → 422; `…&location_size=2` → listed, whatever is in force.
    - `test_the_map_preview_of_a_place_with_no_location_lists_nothing`.
    - `test_the_map_preview_is_for_admins_and_is_not_kept`: 401 without a session, 403 for a viewer, `no-store`, no audit row, no display stored.
  - `script/tests/test_node_red_flows.py`, beside `test_what_is_sent_is_what_the_gate_sends`: `test_the_public_map_preview_is_what_the_gate_sends(display, size, level, protocol)`, over `off`, `area` at each size, and `exact`, each under every level that allows it, over https and http:
    - the block is `follow.wanted_block(…, True, public_map.entries([place], level, target).places)` with the place's display set, dumped and passed through "init config defaults";
    - the gate's output attribute `public_map` equals `preview(…).payload["public_map"]`.
  - `test_openapi_document.py`: the route is declared.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write `preview` and the route.**
- [ ] **Step 4: Regenerate the API files.** Run `python -m pytest script/tests tm-control/backend/tests` and the UI's build. PASS.
- [ ] **Step 5: Commit** ("Answer what the public map would be given for a place").

### Task 9: Docs, device tests, the public spec, and the plan's public copy

**Files:**
- Modify: `docs/use/sharing.md`, `docs/configuration/node-red-config.md`, `docs/development/tm-control.md`, `CLAUDE.md`, `design/specs/2026-10-26-location-privacy-design.md`
- Modify: `script/devpi/tests/test_web.py`, `script/devpi/README.md` (if it lists the changed tests)
- Create: `design/plans/2026-12-03-map-area-public-map.md`

- [ ] **Step 1: The device tests** (only names and counts are asserted, never a value).
  - `test_a_places_map_is_for_admins(address, admin_session, viewer_session)`: a viewer's `PUT /surveys/<id>/map` and `GET …/map/preview?display=off&size=8` are `(403, ADMIN_ONLY)`; the admin's preview is 200 with `listed` a boolean and `payload.public_map.places` a mapping.
  - `test_places_carry_their_map_display(address, admin_session)`: each place in `GET /surveys` has `map` with its three keys; the state has `public_map`; on a unit whose state says `live` false, `on` is false, every `map.listed` is false, and every `map_start` is null.
  - `test_the_map_cannot_be_turned_on_while_it_is_not_live(address, admin_session)`: a `PUT /sharing` that repeats the state with `public_map: true` is refused (409 `map_not_live`, or 422 on a unit that doesn't share) and `GET /sharing` is unchanged afterwards, and a `PUT …/map` is 409 `map_off`; skipped on a unit whose state says `live`.
  - `test_sharing_matches_config_yml`, on `pii_free` units: `public_places` has `map_places.shown - map_places.left_out` entries.
- [ ] **Step 2: The docs.**
  - `sharing.md`: the box's table row takes item 11's sentence; "Changing the server starts its choices again" gains the places' choices. Nothing says how to choose a place: no page does yet.
  - `node-red-config.md`: the `public_places` row: the places an administrator chose to show, each an area or a block, written by the control app; empty while the map is "Not live yet".
  - `tm-control.md`: the Sharing module (`public_map.py`'s three rules, the follow's list and clearing, the save's `place_map`, `confirm_places`, and `places_change`), the Location module's two routes and the new fields, state migration 15 and the `device` row.
  - `CLAUDE.md`: the `tm-control/` bullet's Location and Sharing clauses (the `/surveys/{id}/map` routes, `place_map`); the state database's sentence (`surveys.map_display`, `map_size`, migration 15, the `device` row); the `sharing:` contract paragraph (`public_places` is written from the places' displays, held to the level, at most 200).
- [ ] **Step 3: The public spec.** Decision 7 gets a dated note under its heading: a place is shown as an approximate location of a size the operator chooses, or as its street block, which the server works out from the exact location the operator chose to send; the device picks no block and no side, and the sentence "the map never needs the exact location" no longer holds for a place shown as its block. Nothing else.
- [ ] **Step 4: The plan's copy for the repository:** this file as the plan reads, with the notes and prompts that are not for the repository left out, checked for any word that names a device, a bench site, or a place outside this repository.
- [ ] **Step 5: Run** every off-device check and `mkdocs build --strict`. PASS.
- [ ] **Step 6: Commit** the device tests, then the docs and the spec, then the plan's copy.

### Task 10: Pi plan and the PR

**Bench needs:** one `pii_free` unit with a camera entry enabled in `config.yml` (no detector needed), about 3 hours. `state.sqlite` moves to migration 15. Hand edits of `manifest.json` and `config.yml`, and one run of the installer with `-f`, which resets the unit's settings: each asked for first. Frigate's detection, snapshots, and recording stay off.

- [ ] **Step 1: Pi plan,** as a logged `tmdev check`. Frigate's detection stays off throughout; say so in the check.

  Setup, as PR 2a's: a catcher on the dev machine (kept outside the repo) that answers 200 to ThingsBoard's two HTTP paths and keeps each body with its kind, never the path; a placeholder access token; a place at the docs' example point, deployed; the catcher as the unit's own server over http, Share data on. Every write below is an API call with the admin's session: no page chooses a place yet.
  1. The whole installer of the branch (`tmdev deploy <host>`, no `-t`): `state.sqlite` is at 15, the three old columns are gone and the two new ones are there (names and counts only), every place is still listed, and the device suite passes.
  2. As installed: the Sharing box says its new sentence and "Not live yet"; `PUT /sharing` with the map on is 409 `map_not_live`; `PUT …/map` is 409 `map_off`; the block's `public_places` is empty.
  3. The map set live by hand (the manifest's `sharing.public_map_live`, then `tm-control.service` restarted), and turned on with no `place_map`: saved without a question, and the catcher's next deployments attribute has `public_map` with no place.
  4. For the place in use, `PUT …/map` at each size the level allows, then `off`: the catcher's next attribute, within a minute, holds the place with the square's centre and radius (for the docs' point 85, 170, 340, 680, 2719 m), or doesn't hold it; the preview said the same beforehand. A size finer than the server's is 422 and nothing is sent.
  5. Deploy a second place at the fixtures' point with the `map` its `map_start` offered (`last_place`): every attribute received afterwards lists both places, the new one with its own area. A third place deployed with no `map` is not listed.
  6. Change the first place, now used: sent within a minute, and no deployment row was added (counts). `exact` on it is 409 `not_here`.
  7. Make the server's choice coarser: the first save answers `places_change` with its counts and saves nothing; confirmed, the places take the server's size. No location for the server: every place is off and the list is empty.
  8. Correct a used place's location across a square's edge: its entry moves. Delete it: its entry is gone.
  9. Turn the map off and on: the places come back only after the confirmation. Change the server to the catcher under a second host name (its address in place of its name, or the other way; a port alone is the same server): every display is cleared (counts), and nothing is listed.
  10. Hand edits over SSH: an entry added to `public_places` is written back after the Status page loads; the installer with `-f` leaves the upload off, no block, and nothing listed.
  11. A viewer: the new routes answer 403, and `GET /sharing` gives counts and no place.
  12. In **Download diagnostics**: no coordinate of any place and no area's centre.
  13. Put back: the map turned off, then the manifest's flag to false and the service restarted; the state says `live` false and the list is empty.
  14. **Manual, the maintainer's (optional):** with a unit sharing the exact location over https with their own token and the map set live, a place set to `exact` is listed with `mode: block`.
- [ ] **Step 2: Every off-device check once more** on the final branch; `git grep` the branch and its messages for issue numbers that aren't this repository's, device names, addresses, the catcher's address, and any coordinate that isn't allowed.
- [ ] **Step 3: The PR's text,** the template filled in, "Closes #414".
  - Title: `map-area PR 2c: A place's display on the public map, in the record and the API`.
  - First body line: `Series: map-area PR 2c of 6 planned · stacked on dev · next: PR 2d, the pages that choose how a place shows on the public map (#435) · map: #397`.
  - The release note: "The Sharing page's public map box now says what the map will show: each place you choose, as an approximate location or as its street block. The map is still not live, and nothing about a place is sent for it."
  - Also: the Docs list; the Pi plan's results; the limits (no page chooses a place yet; the block display was checked off-device and by hand only; the list stops at 200 places; a place shown as its block isn't sent over http); and the AI-assistance section.
  - The maintainer reads the commit messages and the PR text before any push.

## Later

- **PR 2d:** the pages: the control in the deploy review, a dialog on a place, the Sharing form's turn-on, and the table's row. **PR 3:** the map choices and the record of what was agreed in a copy, and sharing by file.
- **The area on the real map,** with internet, in place of the drawn sample: #436, planned when going live is near.
- **A past place shown as its street block,** with its exact point sent for the purpose.
- **Going live:** the notice's public map section and its new version, `tmsetup_sharing_public_map_live`, and whether an own server's box goes live with it.

