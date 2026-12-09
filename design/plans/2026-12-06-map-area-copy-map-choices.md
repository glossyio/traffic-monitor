# map-area PR 3a: The public map's choices in a downloaded copy

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Series:** map-area PR 3a of 7 planned · stacked on dev · next: PR 3b, sharing by file (#459) · map: #397

**Goal:** Once the public map is live, a copy of the database that is downloaded with a location also carries what the owner chose for the map: one record of the choice (the map on or off, for which kind of server, under which notice) and the places chosen to show, none more exactly than the copy's own location.

**Architecture:** The control app works out a "map part" of the copy's request (the record and the list of places, held to the coarser of what the server receives and what the copy carries) and posts it with the request it already posts. Node-RED checks its shape, keeps it with the request, and its one copy-writing node adds two tables to the throwaway copy in the transaction it already runs. Node-RED's answer says which parts it took, and the control app starts no download when the map part wasn't taken. Nothing changes for a device where the map isn't live, where sharing is off, or for a copy with no location.

**Tech Stack:** Python 3.13 (FastAPI, pydantic), Node-RED function nodes (`node:sqlite`), Vue 3 + Vuetify 3, pytest, Vitest.

**Spec:** "What it must do" below. It follows the design for the map area and the location on the Sharing page.

**Repo:** `glossyio/traffic-monitor`, branch `feature/map-area-copy-map-choices/399` from `origin/dev`. Issue #399.

**Status:** written 2026-12-06 against `origin/dev` `65018249`, and built on `feature/map-area-copy-map-choices/399` from `476f9db8` (#458, the UI tests' time limit, merged since). The state database is at migration 15 and tmdb at 16 (`script/update.json`); this plan adds none to either. Open pull request: #419 (the AQI page; `flows.json`, other nodes). Built and not pushed, each touching files this plan edits: data-overhaul PR 2 (#443: `flows.json`, `DownloadCard.vue`'s sentence about what the file holds, `download-card.spec.ts`, `docs/use/sharing.md`, `docs/data-and-payloads/data-overview.md`, `test_node_red_flows.py`), data-overhaul PR 1 (#442: `flows.json`, `test_node_red_flows.py`), and rider-link (#425: `flows.json`, `test_node_red_flows.py`). None edits the four copy nodes. Whichever merges second re-serializes `flows.json` on top of the other; say so in the PR.

Seven rulings were made while it was built and reviewed:

- **R1, the refusal's last words.** At the maintainer's word, the refusal for an older Node-RED ends "Finish the software update, or download with no location.", since a copy with no location carries no map part.
- **R2, the test cases' name.** The copy's map cases are `COPY_MAP_CASES` in `script/tests/test_node_red_flows.py`, because `MAP_CASES` already named the public map preview's cases there and a second definition silently replaced them.
- **R3, a consent with no notice version.** The fake refuses a map part whose consent leaves out `notice_version`, as Node-RED's validator does (`null` is accepted; a missing key isn't). `COPY_MAP_CASES` also pins a place with no `mode` and one with no `radius_m`.
- **R4, an unusable map part.** The writer stops the copy for a map part it can't use, whatever the copy's kind, `none` included. The validator never lets a map part through with `none`, so only a corrupt request reaches it.
- **R5, the preview's test.** The check that the preview's two tables equal what the writer writes is a test of its own, beside the existing preview-versus-writer test.
- **R6, the cap before the hold.** A copy's places are the server's list first, at most 200, and then each of those held to the coarser level. Holding first let an approximate copy drop a street block and fill its slot with a place past the server's 200, which the server's list never names.
- **R7, no block in an approximate copy, checked twice.** Node-RED's validator also refuses a map part with a `mode: block` place when the copy is approximate (a 400 that names `map`), and the fake refuses the same. It is a shape rule with no geometry, a second check of what the control app already holds the places to; an exact copy still takes a block.

**Size:** 1,100 to 1,500 changed lines, a bit over half of them tests. No migration, no new dependency, no new route. What it adds to keep up: one more optional key in the copy request (checked in the validator and mirrored in the fake), two more copy-only tables, and one small module (`in_force.py`) that three readers share.

**Decisions.**

1. *(The maintainer's.)* The design's PR 3 is two pull requests. This is 3a, the copy; 3b is sharing by file. The series is seven.
2. *(The maintainer's.)* Two tables, no view: `survey_public_map` (`survey_id`, `mode`, `lat`, `lon`, `radius_m`) and `sharing_consent` (one row: `target`, `location`, `public_map`, `notice_version`).
3. *(The maintainer's.)* On a device where the map is live, a copy with a location carries the record whenever sharing is in force, and the record says whether the map is on, as the upload's `consents` attribute does. A copy with no location carries neither table. Before the map is live, no copy changes at all.
4. *(The maintainer's.)* With an operator's own server, the record's `target` is `own`. The host is in no copy.
5. *(The maintainer's.)* A Node-RED that doesn't answer that it took the map part gets no download, as for pictures.
6. The two tables are written together. `survey_public_map` has no row while the map is off.
7. The list is `public_map.entries`, held to the coarser of two levels: the one the server receives, and the copy's own choice. An approximate copy therefore never lists a street-block place, and never an area smaller than its own size.
8. A place is written only when the copy's `deployment` table names it, as for the two location tables.
9. One rule says what is in force (`modules/sharing/in_force.py`): the Sharing router, the Location router, and the download read it. PR 3b changes that one rule.
10. `NodeRed.keep_copy` answers which parts Node-RED took (`CopyTaken`), in place of one boolean.
11. The audit row's detail gains ` map_places=<n>` when the copy carries the record, before ` pictures=<n>`.
12. `DownloadFacts` gains `map_choices`, so the card can say what the file holds before the download is pressed.
13. A `config.yml` that can't be read is no share in force: the copy is as a device that isn't sharing makes it, and the facts say `map_choices` false. The Status page already reports the file.
14. Nothing changes in the upload, the gate, the `sharing:` block, or `sharing_consents`.

## What it must do

The words in quotes are final.

1. **When a copy carries the map's choices.** All three must hold: the device's manifest says the public map is live; the copy carries a location (approximate or exact); and sharing is in force (the upload is on and Share data is granted for the server it goes to). Otherwise the request, Node-RED's answer, the archive, and the file are what they are today.
2. **The record.** The copy gets the table `sharing_consent` with exactly one row:
   - `target`: `maintainer` or `own`. Never a host.
   - `location`: the copy's own choice, `approximate` or `exact`.
   - `public_map`: 1 when the public map is on for the server, else 0.
   - `notice_version`: the notice version Share data was granted under, as the upload's `consents` attribute carries it. It can be empty (NULL).
3. **The places.** The copy gets the table `survey_public_map` (`survey_id`, `mode`, `lat`, `lon`, `radius_m`), one row for each place the device's list holds: the place in use and used places chosen to show, at most 200, as the upload's `public_map.places` lists them. `mode` is `area` or `block`. `lat`, `lon`, and `radius_m` are the area the control app worked out. No row while `public_map` is 0.
4. **Held to the copy.** Each place is held to the coarser of what the server receives and what the copy carries:
   - An approximate copy of size S lists areas of size S or larger, and no `block` place.
   - An exact copy lists what the server's list holds.
   - With an operator's own server no place is ever `block`.
   - A server that receives no location lists no place; the record still says the map is on.
5. **Only places the copy names.** A place is written only when the copy's `deployment` table has a row for it.
6. **Node-RED does no geometry.** The control app works out every area. Node-RED checks the map part's shape and refuses anything else with a 400 that names `map`.
7. **An older Node-RED.** When Node-RED's answer doesn't say it took the map part, no download starts: 502 `nodered_old`, "The download wasn't started. Node-RED on this device is older than the control app and can't add the public map's choices. Finish the software update, or download with no location." A hand-over folder of pictures made for that download is removed.
8. **The preview.** "What this copy holds" shows the two tables after the ones it shows today: `sharing_consent`'s one row, and `survey_public_map`'s rows for the places the preview shows (up to three, the one in use first) that the database names.
9. **The card.** `GET /sharing`'s `download.map_choices` is true when point 1's first and third conditions hold (the map is live and sharing is in force). The download's question then says, for a copy with a location: "It also holds what you chose for the public map: whether the map is on, the kind of server that choice is for, and the places you chose to show, none more exactly than this copy's location."
10. **The audit row.** `sharing.download`'s detail gains ` map_places=<n>` when the copy carries the record (0 while the map is off), before ` pictures=<n>`. Never a place, an area, or a host.
11. **Copy-only.** Neither table is ever created in `tmdb.sqlite`, and no migration adds one.
12. **Not live.** On a device as installed (`public_map_live` false) every copy is what the version before this change makes: no `map` key is posted, and neither table exists.

## Where the code stands that this plan touches

- `tm-control/backend/tm_control/modules/sharing/download.py`: `copy_request(places, location, size) -> dict` builds `{"location", "rounded_rows", "places"}`; `link(app_state, admin, address, body) -> tuple[str, str]` posts it through `app_state.nodered.keep_copy(ticket, request)` and refuses with 502 `nodered_old` when pictures weren't taken; `preview(located, in_use, location, size, rows) -> CopyPreview`; `facts(app_state, report) -> DownloadFacts`; the table names `APPROXIMATE_TABLE`, `EXACT_TABLE`.
- `tm-control/backend/tm_control/modules/sharing/router.py`: `_state` builds `SharingState` (its `on` is `target is not None and upload.enabled and public_map.on(consents, target)`); `start_download` and `preview_download` call `download.link` and `download.preview` after `reconcile.ensure`.
- `tm-control/backend/tm_control/modules/location/router.py`: `_map_context(app_state, config) -> tuple[str | None, Level | None, bool]` is the same rule a second time.
- `tm-control/backend/tm_control/modules/sharing/public_map.py`: `entries(surveys, level, target) -> Listing`, `on(consents, target)`, `NOTHING`, `MOST = 200`; `PublicPlace(mode, lat, lon, radius_m)` in `modules/location/config.py`.
- `tm-control/backend/tm_control/adapters/nodered.py`: `keep_copy(self, ticket, request) -> bool`. `tm-control/backend/tm_control/fake.py`: `FakeNodeRed.keep_copy`, held to the validator by `test_the_fake_refuses_what_the_validator_refuses`.
- `container/node-red-tm/data/flows.json`, four function nodes: `19330a26e7147ec2` "tm-internal: validate database copy" (builds `msg.databaseCopy` from listed keys; an unknown key is ignored), `74bbeec1de9cbb88` "tm-internal: keep database copy request" (keeps the request; answers `200 {"pictures": true}` or 204), `2398aa8b9ca25816` "Validate filenames, setup tar" (claims the request into `flow.copyRequests[msg.snapshot]` as `{location, rounded_rows, places}`), `58c31afcc851a8e0` "write locations into the copy" (the one node that opens a database itself).
- `script/tests/test_node_red_flows.py`: the copy's fixtures and helpers (`TICKET`, `NAME`, `AREA_PLACE`, `NONE_BODY`, `APPROXIMATE_BODY`, `EXACT_BODY`, `COPY_CASES`, `PICTURE_CASES`, `copy_validator()`, `keep_node()`, `handed_over()`, `held_request()`, `writer_node()`, `run_writer()`, `query`, `tables`, `claim()`).
- `tm-control/ui/src/modules/sharing/DownloadCard.vue`: draws `preview.tables` one `v-table` for each, so a new table needs no drawing code; `question` builds the download question's paragraphs.
- `script/devpi/tests/test_web.py::test_a_copy_holds_the_location_that_was_chosen` reads a real archive's tables on a bench unit.

## Global Constraints

- Names, columns, codes, and words are the ones in "What it must do". Words in quotes are final.
- Node-RED does no geometry. No copy node may hold the square's rule (`test_no_copy_node_holds_the_squares_rule`).
- Only "write locations into the copy" opens a database itself, only the throwaway copy, never the file `TM_DATABASE_PATH_TMDB` names (`test_only_the_copy_writer_opens_a_database_itself`). No `CREATE` or `ALTER` reaches `tmdb.sqlite`, and no migration is added.
- No coordinate, area, host, ticket, or notice version in a log line, an audit row, or an error message.
- No coordinate in a fixture, commit, PR text, or screenshot other than the docs' example `45.52252, -122.69120`, the fixtures' `45.0, -122.0`, and the square's fixed cases (`AREA_PLACE` and `WIDE_PLACE` in the flows tests). Hosts in tests are `tb.example.invalid`, `other.example.invalid`, and the maintainer's public one.
- `public_map_live` stays false as installed (`tmsetup_sharing_public_map_live`); no installer option turns it on.
- `sharing_consents` rows are never edited or deleted.
- The flows' function tests run on Node 22 (dev and CI); the device's Node-RED runs Node 24, whose `node:sqlite` and SQLite differ. Bind only numbers, strings, and null (a JavaScript boolean is refused), and the writer's new statements are checked on a device in Task 9.
- `flows.json` is edited by program and written back as Node-RED writes it: `json.dumps(flows, indent=4, ensure_ascii=False)`, no trailing newline.
- CI and the devices run Python 3.13; the dev venv is 3.14. Run the backend suite once under 3.13 or older before a hand-off.
- A model or route change regenerates `tm-control/ui/src/api/openapi.json` and `schema.d.ts` in the same commit (`python -m tm_control dump-openapi`, then `npm run api:generate`), and `tm-control/ui/tests/fake-api.ts` follows.
- UI work follows `tm-control/ui/README.md` (conventional Vuetify, sentence case, no toasts).
- Services are judged by state, exit status, and API answers, never by a log's text.
- Plate Recognizer is the exception: nothing here pins, changes, or benches it.
- Frigate's detection, snapshots, and recording stay off on every dev Pi.
- Commits end with the repo's trailer block (`Assisted-by`, `AI-Model`, `AI-Effort`, `AI-Role`), never `Co-Authored-By`.
- Docs follow "Writing docs" in `docs/development/contributing.md`.
- Before each commit: `python -m pytest container/node-red-tm/schema/tests script/tests tm-control/backend/tests`; for a UI change, the UI build and Vitest in the pinned Node image; for a docs change, `mkdocs build --strict`.

## Review Focus

1. **An approximate copy that lists a place more exactly than itself.** A stored display finer than the copy (a smaller area, or the street block) must come out held or dropped. `test_map_part_holds_places_to_the_coarser_of_the_copy_and_the_server` (Task 5).
2. **A device where the map isn't live, or sharing is off.** No `map` key is posted, nothing is asked of Node-RED's answer, and the facts say false. `test_map_part_is_none_unless_live_sharing_and_a_location`, `test_a_copy_without_the_map_part_is_posted_as_before` (Task 5), and the device test (Task 8).
3. **An older Node-RED in the middle of an update.** It ignores the key and answers as before; a download must not start, and a pictures folder must not be left. `test_flows_from_before_the_map_part_start_no_download` (Task 5).
4. **A map part that isn't what the control app builds.** A wrong type, a host as `target`, a `location` that differs from the request's, places beside `public_map` false, a 201st place, a survey id twice, a map part on a copy with no location. Each is a 400 naming `map`, and the fake refuses the same. `COPY_MAP_CASES` (Task 3).
5. **The rebuilt copy.** A copy at the fifth size is emptied and written again into a second file; the two tables must be in the file that leaves, and a place the copy's `deployment` table doesn't name must not. `test_the_writer_adds_the_map_tables` (Task 4), and Task 9's item 5 on a device.

---

### Task 1: The words

**Files:** none (this plan's "What it must do").

- [ ] **Step 1: Stop for the maintainer.** Show the drafts in one message: point 7's refusal, point 9's sentence, and the two sentences Task 8 adds to `docs/use/sharing.md` (in that task's Step 3). Ask for edits. Nothing is built before the answer.
- [ ] **Step 2: Write the answer into "What it must do"** in the build's ledger, and use those words in every later task.

### Task 2: One rule for what is in force

**Files:**
- Create: `tm-control/backend/tm_control/modules/sharing/in_force.py`
- Modify: `tm-control/backend/tm_control/modules/location/router.py` (`_map_context`)
- Modify: `tm-control/backend/tm_control/modules/sharing/router.py` (`_state`)
- Test: `tm-control/backend/tests/test_sharing_in_force.py`

**Interfaces:**
- Consumes: `Consents`, `Level`, `target_key`, `normalize_host` (`modules/sharing/consents.py`); `Upload` (`modules/location/config.py`); `public_map.on`.
- Produces:

```python
class InForce(NamedTuple):
    target: str | None          # the consent rows' key: 'maintainer' or 'own:<host>'; None with no host
    sharing: bool               # the upload is on and Share data is granted for the target
    level: Level | None         # the location level in force for the target; None reads as the database's size
    map_on: bool                # sharing, and the public map is granted for the target
    notice_version: str | None  # the Share data grant's notice version while sharing, else None

def read(consents: Consents, upload: Upload, maintainer_host: str) -> InForce
```

- [ ] **Step 1: Write the failing tests** in `test_sharing_in_force.py`, with a `State` in `tmp_path` as `test_public_map.py`'s `state` fixture makes one:
  - `test_no_host_is_nothing_in_force`: an upload with an empty host reads `InForce(None, False, None, False, None)`, whatever rows exist.
  - `test_the_upload_off_is_not_sharing`: Share data and the map granted for `maintainer`, the upload off: `target == "maintainer"`, `sharing is False`, `map_on is False`, `notice_version is None`, and `level` is still the recorded level.
  - `test_sharing_reads_the_grant_and_its_notice`: the upload on, Share data granted under `"2026-12"`: `sharing is True`, `notice_version == "2026-12"`, `map_on is False`.
  - `test_the_map_is_on_only_with_both_grants`: with the map granted too, `map_on is True`; with the map granted and Share data withdrawn, both false.
  - `test_an_own_server_is_keyed_by_its_host`: host `tb.example.invalid`: `target == "own:tb.example.invalid"`, and rows granted for `maintainer` don't count.
- [ ] **Step 2: Run them.** `python -m pytest tm-control/backend/tests/test_sharing_in_force.py -q`. Expected: fail on the import.
- [ ] **Step 3: Write `in_force.py`** with `InForce` and `read`. Its docstring says it is the one place that reads what is in force, and names its three readers.
- [ ] **Step 4: Point the two routers at it, changing no answer.** `_map_context` returns `(found.target, found.level, found.map_on)` from `in_force.read`; `_state`'s `on` is `found.map_on`. Both keep their signatures.
- [ ] **Step 5: Run the suite.** `python -m pytest tm-control/backend/tests -q`. Expected: pass, with no existing test edited.
- [ ] **Step 6: Commit.** "Read what sharing is in force in one place".

### Task 3: Node-RED takes and keeps the map part (tricky)

**Files:**
- Modify: `container/node-red-tm/data/flows.json` (nodes `19330a26e7147ec2`, `74bbeec1de9cbb88`, `2398aa8b9ca25816`)
- Modify: `tm-control/backend/tm_control/adapters/nodered.py` (`keep_copy`)
- Modify: `tm-control/backend/tm_control/fake.py` (`FakeNodeRed.keep_copy`)
- Modify: `tm-control/backend/tm_control/modules/sharing/download.py` (`link` reads the new answer)
- Test: `script/tests/test_node_red_flows.py`, `tm-control/backend/tests/test_nodered_adapter.py`, `tm-control/backend/tests/test_fake_nodered.py`

**Interfaces:**
- Produces, the request's optional key `map`:

```json
{"consent": {"target": "maintainer", "location": "exact", "public_map": true, "notice_version": "2026-12"},
 "places": [{"survey_id": "3f9a1c2e-si", "mode": "area", "lat": 45.5225, "lon": -122.6925, "radius_m": 340}]}
```

- Produces, the validator's rules for it. Left out: `msg.databaseCopy.map` is `null`. Present, every one of these or a 400 `{"error": "bad_request", "detail": "map"}`:
  - the request's `location` isn't `none`;
  - `map` is an object with `consent` (an object) and `places` (an array);
  - `consent.target` is `maintainer` or `own`; `consent.location` equals the request's `location`; `consent.public_map` is `true` or `false`; `consent.notice_version` is `null` or a string matching `/^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$/`;
  - `places` has at most 200 entries, and none unless `consent.public_map` is `true`;
  - each place has a `survey_id` of the form the request's places use, never twice; `mode` `area` or `block`; a finite `lat` within 90 and `lon` within 180 as JSON numbers; a whole `radius_m` from 1 to 5000.
  - Only the listed keys are kept.
- Produces, the keeper's answer: 204 with no body when the request held neither pictures nor a map part; else 200 with an object that has `"pictures": true` when it held pictures and `"map": true` when it held a map part, and no other key.
- Produces, the claimed request: `flow.copyRequests[msg.snapshot]` is `{location, rounded_rows, places, map}`, `map` being `null` for a kept entry without the key.
- Produces, in `adapters/nodered.py`:

```python
class CopyTaken(NamedTuple):
    pictures: bool
    map: bool

def keep_copy(self, ticket: str, request: dict) -> CopyTaken
```

- Produces, in `fake.py`: `FakeNodeRed.keep_copy` returns `CopyTaken`, refuses a `map` the validator refuses (a `NodeRedError` as for its other keys), keeps it as `self.copies[ticket]["map"]` (`None` when left out), and has `flows_before_map: bool = False`, which ignores the key and never answers `map`. `old_flows` (flows from before the pictures) ignores both keys.

- [ ] **Step 1: Write the failing flows tests.**
  - Fixtures beside `PICTURE_CASES`: `MAP_CONSENT = {"target": "maintainer", "location": "exact", "public_map": True, "notice_version": "2026-12"}`, `MAP_PLACE = {**AREA_PLACE, "mode": "area"}`, `MAP_PART = {"consent": MAP_CONSENT, "places": [MAP_PLACE]}`, and `COPY_MAP_CASES`, a list of `(body, refused key or None)`:
    - accepted (`None`): `{**EXACT_BODY, "map": MAP_PART}`; the same with `mode` `block`; with `notice_version` `None`, `"own-server"`, and `"pre-consent"`; with `target` `own`; `{**APPROXIMATE_BODY, "map": ...}` with `consent.location` `approximate`; `public_map` `False` with `places` `[]`; 200 places.
    - refused (`"map"`): `{**NONE_BODY, "map": ...}`; `map` as `None`, a list, a string; no `consent`; no `places`; `target` `"tb.example.invalid"`, `"own:tb.example.invalid"`, `None`; `consent.location` differing from the request's; `public_map` `1`, `"true"`, `None`; `notice_version` `""`, 33 characters, `"2026 12"`, `7`; `public_map` `False` with one place; 201 places; one survey id twice; a survey id of the wrong form; `mode` `"exact"`; `lat` `"45.0"`, `None`, `91`; `lon` `181`; `radius_m` `0`, `5001`, `340.5`, `"340"`.
  - `test_copy_validator_takes_or_refuses_the_map_part` (parametrized over `COPY_MAP_CASES`): an accepted body leaves `msg.databaseCopy.map` equal to the body's `map`; a refused one answers 400 with the detail and hands nothing to the keeper.
  - `test_copy_validator_keeps_only_the_map_parts_keys`: extra keys in `map`, in `consent`, and in a place are gone from `msg.databaseCopy.map`.
  - `test_a_request_without_a_map_part_has_none`: `EXACT_BODY` leaves `msg.databaseCopy.map` as `None`.
  - `test_keep_answers_which_parts_it_took` (parametrized): neither, 204 and `""`; pictures only, 200 `{"pictures": True}`; the map part only, 200 `{"map": True}`; both, 200 `{"pictures": True, "map": True}`. Each time the kept entry's `map` is the part or `None`, and `msg.databaseCopy` is gone from the message.
  - `test_validate_claims_the_map_part_with_the_request`: with `held_request` carrying `map`, `flow.copyRequests[msg.snapshot]["map"]` is the part; with an entry that has no `map` key, it is `None`. `held_request` gains a `map=NO_KEY` parameter as it has for `pictures`.
  - Add the `COPY_MAP_CASES` bodies to `test_the_fake_refuses_what_the_validator_refuses`.
- [ ] **Step 2: Write the failing backend tests.**
  - `test_nodered_adapter.py::test_keep_copy_reads_which_parts_were_taken` (parametrized): the answers `None` (a 204), `{"pictures": True}`, `{"map": True}`, `{"pictures": True, "map": True}`, `{"map": "yes"}`, and `[]` give `CopyTaken(False, False)`, `(True, False)`, `(False, True)`, `(True, True)`, `(False, False)`, `(False, False)`.
  - `test_fake_nodered.py::test_the_fake_keeps_the_map_part_and_says_so`, and `test_flows_before_the_map_part_ignore_it` (`flows_before_map`: kept entry's `map` is `None`, the answer's `map` is `False`; `old_flows`: both false).
  - The existing tests in both files that read `keep_copy`'s answer as a boolean (`is True`, `is False`, `is expected`) read `.pictures` instead; change nothing else in them.
- [ ] **Step 3: Run them.** `python -m pytest script/tests/test_node_red_flows.py -k "map_part or keep_answers or claims_the_map or fake_refuses" tm-control/backend/tests/test_nodered_adapter.py tm-control/backend/tests/test_fake_nodered.py -q`. Expected: the new tests fail.
- [ ] **Step 4: Edit the three nodes** by program. Each node's opening comment says what the map part is in the style of its paragraph on pictures. The validator checks `map` after `pictures`. The claim copies `entry.map === undefined ? null : entry.map`.
- [ ] **Step 5: Change `keep_copy`, the fake, and `download.link`'s read of the answer** (`took.pictures`, where it read `took is True`). No other behaviour of `link` changes in this task.
- [ ] **Step 6: Run the suites.** `python -m pytest script/tests tm-control/backend/tests -q` and `python3 -m json.tool container/node-red-tm/data/flows.json >/dev/null`. Expected: pass. `git diff --stat` shows `flows.json` changed in three nodes only.
- [ ] **Step 7: Commit.** "Take a database copy's map part in Node-RED and say which parts were taken".

### Task 4: The writer adds the two tables (tricky)

**Files:**
- Modify: `container/node-red-tm/data/flows.json` (node `58c31afcc851a8e0`)
- Test: `script/tests/test_node_red_flows.py`

**Interfaces:**
- Consumes: the claimed request's `map` (Task 3).
- Produces, in a copy of kind `approximate` or `exact` whose request's `map` is an object, inside the transaction the node already runs and before the rows are emptied:

```sql
CREATE TABLE sharing_consent (target TEXT NOT NULL, location TEXT NOT NULL, public_map INTEGER NOT NULL,
    notice_version TEXT);
CREATE TABLE survey_public_map (survey_id TEXT PRIMARY KEY, mode TEXT NOT NULL, lat REAL NOT NULL,
    lon REAL NOT NULL, radius_m INTEGER NOT NULL);
```

  One `sharing_consent` row from `map.consent`, `public_map` bound as 1 or 0. One `survey_public_map` row for each of `map.places`, inserted with the same `WHERE EXISTS (SELECT 1 FROM deployment WHERE survey_id = $survey_id)` the location tables use. A copy of kind `none` gets neither table whatever its request holds. A `map` that is neither `null`, absent, nor an object with a `consent` object and a `places` array throws `database copy: the request's map part is not usable`.

- [ ] **Step 1: Write the failing tests**, with `run_writer` and the copy fixtures:
  - `test_the_writer_adds_the_map_tables` (parametrized over `exact`, `approximate` with rounded rows, and `approximate` at the fifth size, which is rebuilt): the file that leaves has `sharing_consent` with the one row `(target, location, 1, notice_version)` and `survey_public_map` with the place's row; a second place in `map.places` that `deployment` doesn't name has no row; `tmdb-rebuilt.sqlite` is gone.
  - `test_the_writer_writes_the_record_with_no_place_while_the_map_is_off`: `public_map` `False`, `places` `[]`: `sharing_consent` holds `(…, 0, …)`, `survey_public_map` exists and is empty.
  - `test_the_writer_stores_an_empty_notice_version_as_null`: `notice_version` `None` reads back as `None`.
  - `test_a_copy_with_no_location_never_gets_the_map_tables`: a claimed request of kind `none` with a `map` forced in gets neither table.
  - `test_a_copy_without_a_map_part_has_neither_table`: `map` `None`, and a request with no `map` key: `tables()` is what it is today for each kind.
  - `test_an_unusable_map_part_stops_the_copy`: `map` as a string, and as `{"consent": {}}`: the node throws the message above, and "catch database copy" removes the copy as for its other failures.
- [ ] **Step 2: Run them.** `python -m pytest script/tests/test_node_red_flows.py -k "map_tables or record_with_no_place or notice_version_as_null or neither_table or unusable_map" -q`. Expected: fail.
- [ ] **Step 3: Edit the writer** by program. Its opening comment gains the two tables. Bind `public_map` as `request.map.consent.public_map === true ? 1 : 0`.
- [ ] **Step 4: Run** `python -m pytest script/tests/test_node_red_flows.py -q`. Expected: pass. `test_only_the_copy_writer_opens_a_database_itself` and `test_no_copy_node_holds_the_squares_rule` pass unedited.
- [ ] **Step 5: Commit.** "Write the public map's choices into a database copy".

### Task 5: The control app works out the map part (tricky)

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/download.py`
- Modify: `tm-control/backend/tm_control/modules/sharing/router.py` (`_state`, `start_download`)
- Modify: `tm-control/ui/src/api/openapi.json`, `tm-control/ui/src/api/schema.d.ts`, `tm-control/ui/tests/fake-api.ts`
- Test: `tm-control/backend/tests/test_api_sharing_download.py`, `script/tests/test_node_red_flows.py`

**Interfaces:**
- Consumes: `in_force.read`, `InForce` (Task 2); `CopyTaken`, `FakeNodeRed.flows_before_map` (Task 3); `public_map.entries`, `public_map.NOTHING`; `Places(state).list()`.
- Produces, in `download.py`:

```python
MAP_TABLE = "survey_public_map"
CONSENT_TABLE = "sharing_consent"

def map_part(surveys: Sequence[Survey], location: str, size: int, found: InForce, live: bool) -> dict | None
def link(app_state, admin: User, address: str, body: DownloadIn, chosen_map: dict | None = None) -> tuple[str, str]
def facts(app_state, report: dict | None, map_choices: bool = False) -> DownloadFacts

class DownloadFacts(BaseModel):
    ...
    map_choices: bool  # a copy with a location carries the public map's choices
```

  `map_part` is `None` unless `live`, `location != "none"`, `found.sharing`, and `found.target is not None`. Otherwise it is Task 3's `map` value: `consent.target` is `"maintainer"` for the maintainer's target and `"own"` for any other; `consent.location` is `location`; `consent.public_map` is `found.map_on`; `consent.notice_version` is `found.notice_version`; `places` is `public_map.entries(surveys, level, found.target).places` in its order while `found.map_on`, else empty, where `level` is the coarser, by `exactness`, of the copy's level (`Level("exact", None)` or `Level("approximate", size)`) and the server's (`found.level`, or `DATABASE_LEVEL` for `None`).
- Produces, in `router.py`: `_chosen_map(app_state, location: str, size: int) -> dict | None`, which reads `config.yml` (unreadable: `None`), `in_force.read`, the manifest's `public_map_live`, and `Places(state).list()`, and calls `map_part`. `start_download` calls it here and `preview_download` in Task 6. `_state` calls `download.facts(app_state, report, map_choices=live and found.sharing)` with the `found` it already reads.

- [ ] **Step 1: Write the failing tests.** Add a helper `sharing_on(admin, **changes)` beside `locate_in_use` that sets the token, sets the map live as `test_api_sharing.py`'s `map_live` does, and saves the Sharing page with the upload on.
  - `test_map_part_is_none_unless_live_sharing_and_a_location` (parametrized): not live; the copy's location `none`; the upload off; no host. Each is `None`.
  - `test_map_part_says_the_map_is_off_with_no_place`: sharing, the map off, a place with a stored display: `consent.public_map is False` and `places == []`.
  - `test_map_part_holds_places_to_the_coarser_of_the_copy_and_the_server` (a table, each row a server level, a target, a stored display, the copy's choice, and the expected place or none), at the docs' example point:
    - the maintainer's server, exact; display `exact`; an exact copy: one place, `mode` `block`.
    - the same; an approximate copy at size 4: no place.
    - the maintainer's server, exact; display `area` size 1; an approximate copy at size 4: one place, `mode` `area`, `radius_m` the size-4 area's (`square.area(lat, lon, 4).radius_m`).
    - the maintainer's server, approximate size 8; display `area` size 2; an exact copy: `radius_m` the size-8 area's.
    - the maintainer's server, approximate size 8; display `area` size 2; an approximate copy at size 32: `radius_m` the size-32 area's.
    - the maintainer's server, no location; display `area` size 8; an exact copy: no place, and `consent.public_map is True`.
    - an own server, exact; display `exact` (stored by hand in the test's database); an exact copy: no place.
  - `test_no_value_of_an_approximate_map_part_is_the_places_point`: for the approximate rows above, no `lat` or `lon` in the part equals the place's own.
  - `test_map_part_for_an_own_server_names_no_host`: `consent.target == "own"`, and `"tb.example.invalid"` is nowhere in `json.dumps(part)`.
  - `test_map_part_carries_the_notice_the_share_was_granted_under`: the maintainer's server gives the notice's version; an own server gives `"own-server"`.
  - `test_map_part_lists_at_most_200_places`: 201 shown places give 200.
  - `test_a_copy_without_the_map_part_is_posted_as_before`: on a device that isn't live, the request `FakeNodeRed` kept has `map` `None`, and the body posted to it has no `map` key (assert on what the fake was handed).
  - `test_download_posts_the_map_part`: live and sharing, an exact copy: the kept request's `map` equals `map_part`'s answer, and the audit detail is `exact places=1 map_places=1`; with the map off it ends ` map_places=0`; with pictures the order is `… map_places=1 pictures=1`.
  - `test_flows_from_before_the_map_part_start_no_download`: `flows_before_map`: 502 `nodered_old` with point 7's message, no audit row, no grant issued; with pictures in the body, no hand-over folder is left.
  - `test_the_facts_say_whether_a_copy_carries_the_map_choices` (parametrized): not live, false; live with the upload off, false; live and sharing, true, whether the map is on or off.
  - `test_a_config_that_cannot_be_read_carries_no_map_part`: `map_choices` false and the kept request's `map` is `None`.
  - Extend `test_no_coordinate_ticket_or_token_reaches_a_log_line_or_an_audit_row` with a download that carries the map part.
  - In `script/tests/test_node_red_flows.py`, extend `test_the_control_app_names_the_copys_tables_as_the_writer_does` to hold `download.MAP_TABLE` and `download.CONSENT_TABLE` to the names in the writer's two new `CREATE TABLE` statements.
- [ ] **Step 2: Run them.** `python -m pytest tm-control/backend/tests/test_api_sharing_download.py -q`. Expected: the new tests fail.
- [ ] **Step 3: Write `map_part`, the two constants, `chosen_map` in `link`, and `map_choices` in `facts`.** `link` sets `request["map"]` only when `chosen_map` is not `None`, and after the pictures check raises point 7's `ApiError` when `chosen_map is not None and not took.map`; the existing `except BaseException` removes the folder. The module's docstring gains a sentence on the map part.
- [ ] **Step 4: Wire the routes** (`_chosen_map`, `start_download`, `_state`).
- [ ] **Step 5: Regenerate the API files** and add `map_choices: false` to `fake-api.ts`'s download facts.
- [ ] **Step 6: Run the suites.** `python -m pytest script/tests tm-control/backend/tests -q`, the backend once more under Python 3.12, and the UI build and Vitest in the pinned Node image. Expected: pass.
- [ ] **Step 7: Commit.** "Carry the public map's choices in a downloaded copy's request".

### Task 6: The preview shows the two tables

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/download.py` (`preview`)
- Modify: `tm-control/backend/tm_control/modules/sharing/router.py` (`preview_download`)
- Test: `tm-control/backend/tests/test_api_sharing_download.py`, `script/tests/test_node_red_flows.py`

**Interfaces:**
- Consumes: `map_part`, `_chosen_map`, `MAP_TABLE`, `CONSENT_TABLE` (Task 5).
- Produces:

```python
def preview(located, in_use, location, size, rows, chosen_map: dict | None = None) -> CopyPreview
```

  With `chosen_map`, `tables` gains, after the tables it has today and in this order: `PreviewTable(name=CONSENT_TABLE, columns=["target", "location", "public_map", "notice_version"], rows=[[…]])` with `public_map` as 1 or 0, and `PreviewTable(name=MAP_TABLE, columns=["survey_id", "mode", "lat", "lon", "radius_m"], rows=…)` with the map part's places that are among the places the preview shows and that `rows` has a deployment row for, in the map part's order.

- [ ] **Step 1: Write the failing tests.**
  - `test_preview_shows_the_map_tables` : live, sharing, the map on, the place in use shown as an area: the answer's last two tables are the two above, with one row each.
  - `test_preview_shows_the_record_alone_while_the_map_is_off`: `survey_public_map` is there with no row.
  - `test_preview_leaves_a_shown_place_out_of_the_map_table_when_no_row_names_it`.
  - `test_preview_has_no_map_table_for_a_copy_with_no_location`, and `test_preview_is_unchanged_while_the_map_is_not_live` (the answer equals today's for each choice).
  - In `script/tests/test_node_red_flows.py`, extend the test that compares `download.preview`'s tables with a written copy (near `what_node_red_answers`) with a map part: each of the two tables' rows in the preview equal the rows the writer wrote, read with `query`.
- [ ] **Step 2: Run them.** Expected: fail.
- [ ] **Step 3: Write it,** and pass `_chosen_map(app_state, location, size)` from `preview_download`.
- [ ] **Step 4: Run** `python -m pytest script/tests/test_node_red_flows.py tm-control/backend/tests/test_api_sharing_download.py -q`. Expected: pass.
- [ ] **Step 5: Commit.** "Show the public map's choices in the copy's preview".

### Task 7: The card says what the file holds

**Files:**
- Modify: `tm-control/ui/src/modules/sharing/DownloadCard.vue`
- Test: `tm-control/ui/tests/download-card.spec.ts`

**Interfaces:**
- Consumes: `DownloadFacts.map_choices` (Task 5).

- [ ] **Step 1: Write the failing tests.**
  - `says the copy holds the map choices for a copy with a location`: `map_choices` true, an approximate choice, then an exact one: the question holds point 9's sentence, after the paragraphs about the location and the pictures and before the sentence about the copy being made first.
  - `says nothing about the map for a copy with no location`, and `says nothing about the map when the facts say no`.
- [ ] **Step 2: Run them** in the pinned Node image: `npm test -- download-card`. Expected: fail.
- [ ] **Step 3: Add the paragraph** to `question`, and a line to the component's opening comment.
- [ ] **Step 4: Run the UI build and Vitest.** Expected: pass.
- [ ] **Step 5: Commit.** "Say in the download question that a copy holds the public map's choices".

### Task 8: Docs, device tests, and the plan's public copy

**Files:**
- Modify: `docs/use/sharing.md`, `docs/data-and-payloads/data-overview.md`, `docs/development/tm-control.md`, `CLAUDE.md`, `design/specs/2026-10-26-location-privacy-design.md`
- Modify: `script/devpi/tests/test_web.py`
- Create: `design/plans/2026-12-06-map-area-copy-map-choices.md`

- [ ] **Step 1: The device tests.**
  - `test_a_copy_holds_the_location_that_was_chosen`: read `public_map_live` and `download.map_choices` from `GET /sharing`. The archive's database must have both tables exactly when `map_choices` is true and the copy's location isn't `none`; then `sharing_consent` has one row and `survey_public_map` at most 200, each with a `radius_m` above 0. Otherwise it has neither. Only counts are read and printed.
  - `test_no_copy_carries_map_choices_while_the_map_is_not_live`: `public_map_live` false means `download.map_choices` is false.
  - Run `python -m pytest script/devpi/tests --collect-only -q`. Expected: both collect.
- [ ] **Step 2: `CLAUDE.md`.**
  - The Sharing page's `POST /sharing/download` text: `map_choices` in `download`, the map part, ` map_places=<n>`, and 502 `nodered_old` for a map part not taken.
  - The download group's paragraph: the request's `map` key, the keeper's answer (`pictures` and `map`), the claim, and the writer's two tables with their columns and the `deployment` filter.
  - The exception sentence under Storage becomes: the one exception is the `CREATE TABLE` and `CREATE VIEW` that "write locations into the copy" runs on a database download's throwaway copy, never on `tmdb.sqlite`: the location tables and views, and `survey_public_map` and `sharing_consent`.
  - `POST /tm-internal/database/copy`'s body in the name contracts: the optional `map`, its rules in one clause, and the answer.
  - One sentence for `modules/sharing/in_force.py` where the `sharing:` block's readers are named.
- [ ] **Step 3: `docs/use/sharing.md`,** inside the page's existing "not live yet" framing.
  - "What the copy adds": after the table, a paragraph and a two-row table for `sharing_consent` and `survey_public_map`, saying when a copy has them (point 1), what each column holds, that an approximate copy lists no place more exactly than itself and no street-block place, and that the device's own database never has either. The words: "Once the public map is live and the device is sharing, a copy with a location also holds what you chose for the map." and "The copy never names your own server: it says only that the choice is for a server of your own."
  - "What this copy holds": the two tables appear in the section.
  - The paragraph on the download question: point 9's sentence.
- [ ] **Step 4: The other pages.** `data-overview.md`'s "The location in a database copy" gains the two tables' columns. `tm-control.md`'s paragraph on the copy gains the map part and `in_force.py`. The public spec gains a dated note that a copy carries the map's choices, with a link to the plan's public copy.
- [ ] **Step 5: The plan's public copy:** this file, with its Status brought up to date and the rulings made while building listed.
- [ ] **Step 6: Run** `~/.venvs/tm-docs/bin/mkdocs build --strict` and `python -m pytest script/tests -q`. Expected: pass (`test_docs_addresses.py` among them).
- [ ] **Step 7: Commit.** "Document the public map's choices in a downloaded copy".

### Task 9: Pi plan and the PR

**Bench needs:** one `pii_free` unit, about 2 hours; the board's request is `map-area PR 3a`. A catcher on the dev machine as the unit's own server over http, with a placeholder token, as PR 2c's bench had. A hand edit of `manifest.json` (the map set live, put back afterwards), asked for first. No migration. Frigate's detection, snapshots, and recording stay off. Never point the unit at Traffic Monitor's server.

- [ ] **Step 1: Pi plan,** as a logged `tmdev check`. A place at the docs' example point is deployed. From each archive only table names, counts, `mode`, `radius_m`, and `sharing_consent`'s row are read; no `lat` or `lon` is printed.
  1. The whole installer of the branch; the device suite passes. As installed: `download.map_choices` is false, and a copy with an exact location has neither table.
  2. The map set live by hand, sharing on to the catcher, the map box off. An approximate copy at the third size: `sharing_consent` has one row, `own`, `approximate`, 0, `own-server`; `survey_public_map` exists with no row.
  3. The server receiving the first size, the map on, the place in use shown at the first size. An approximate copy at the third size: one row, `area`, `radius_m` 340. An exact copy: one row with a smaller `radius_m`.
  4. A copy at the fifth size: the `deployment` table's `lat` is empty in every row, both tables are in the file, the place's `radius_m` is the largest, and no `tmdb-rebuilt.sqlite` is in the archive or left on the unit.
  5. Record `node --version` and `SELECT sqlite_version()` from inside the Node-RED container beside item 4, so the result is tied to the pinned image.
  6. A copy with no location: neither table.
  7. A copy with a reference picture and the map part: the archive's name ends `-with-pictures`, and the database has both tables.
  8. Share data unticked: `map_choices` is false, and an exact copy has neither table.
  9. The audit rows of items 2 to 8 hold ` map_places=<n>` where the copy carried the record, and no place or host.
  10. Put back: the map off, the manifest's flag false, the service restarted, the upload off; an exact copy again has neither table.
  11. **Manual, the maintainer's,** with the map live: the download question's sentence and the two tables in "What this copy holds" on a phone at about 375 px; and, on a unit sharing the exact location over https with his own token, a place shown as its street block is `block` in an exact copy and absent from an approximate one.
- [ ] **Step 2: Every off-device check once more** on the final branch; `git grep` the branch and its messages for anything that isn't public: device names, addresses, the catcher's address, and any coordinate that isn't allowed.
- [ ] **Step 3: The PR's text,** the template filled in, "Closes #399".
  - Title: `map-area PR 3a: The public map's choices in a downloaded copy`.
  - First body line: `Series: map-area PR 3a of 7 planned · stacked on dev · next: PR 3b, sharing by file (#459) · map: #397`.
  - The release note: "Ready for when the public map goes live: a copy of the database downloaded with a location will also carry what you chose for the map, which is whether it is on and the places you chose to show, never more exactly than the copy's own location. The map is still not live, so no copy changes yet."
  - Also: the Docs list; the Pi plan's results; the limits (the street block was checked by hand only; no server reads the two tables yet); the note on `flows.json` and the unpushed branches; and the AI-assistance section.
  - The maintainer reads the commit messages and the PR text before any push.

## Later

- PR 3b: sharing by file, which gives an operator with no upload a record to carry in a copy.
- The server's side: reading the two tables as it reads an upload's `public_map` and `consents`.
- Going live (its own change): the notice's new version and its map section, and the installer's flag.

