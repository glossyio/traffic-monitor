# Stored reference pictures in the database download

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Series:** `data-pack`. This plan is PR 4, the last of five planned. PR 1 = Download your data (#375), PR 2 = the people check (#386), PR 3a = reference pictures an administrator keeps (#391), PR 3b = reference pictures the device takes on its own (#403). All four are merged.

**Goal:** An administrator can put stored reference pictures in the database download from the Sharing page. They choose the pictures in a review step, opening each one and looking at both views before it can be included, and the archive carries them in a `reference-pictures/` folder beside the database.

**Architecture:**
- **The control app chooses, Node-RED packs.** The control app holds the pictures and must never open `tmdb.sqlite`. Node-RED makes the database copy and the archive and must never read the picture store. So the control app puts the chosen pictures' files in a folder of their own, and Node-RED's `tar` reads that folder.
- **The hand-over folder.** `<state directory>/handover/<name>/reference-pictures/` holds four files for each chosen picture: the two views as hard links to the stored files, and a data file and a drawing written new. Node-RED's container mounts `<state directory>/handover` read-only at `/handover`. A folder lives an hour and is then removed.
- **`tar` reads in place.** The copy's request gains the folder's name. When the download arrives, "Validate filenames, setup tar" checks the folder is there and names it to `tar` ahead of the database copy. No flow code opens, copies, or lists a picture.
- **The review.** With the card's box ticked, Download opens a list of every stored picture, one closed row each. Opening a row loads its two views; its tick works only once both have loaded. Nothing starts ticked.

**Tech Stack:** Python (FastAPI, pydantic 2, `os.link`, `threading.Timer`; no new dependency); Vue 3 + Vuetify 3 + TypeScript (Vitest, jsdom; no new package); three Node-RED function nodes edited in `flows.json`; the Ansible role (one mount, one folder, one line in Node-RED's unit); pytest with the function-node harness in `script/tests/test_node_red_flows.py`; the device tests in `script/devpi/tests`; Material for MkDocs.

**Spec:** "What it must do" below. The design it comes from is the maintainer's and isn't published.

**Repo:** `glossyio/traffic-monitor`, off `dev`, on `feature/data-pack-pictures-in-archive/410`. The issue, #410, is a sub-issue of #371. All paths below are relative to the repo root.

**Status:** written 2026-11-30 against `dev` at `ed00854c`.
- **No PR is open.** #403 (PR 3b), #402 and #405 (tmupdate PRs 4 and 5), #407 (radar-aim PR 3a), and #406 (map-area PR 1) are merged.
- **The download card is map-area PR 1's.** One control chooses the location a copy carries (none, approximate with a size, exact). One route, `POST /api/v1/sharing/download`, hands Node-RED the copy's request with `POST /tm-internal/database/copy` and answers a link for `tmdb-copy-<ticket>`. The copies are named `tmdb-no-locations`, `tmdb-approximate-locations`, and `tmdb-exact-locations`.
- **`state.sqlite` has 12 migrations.** This PR adds none.
- **Planned, with no branch yet, on the same files:** map-area PR 2 (#398: the Sharing page's layout and the card's starting choice) and radar-aim PR 3b (`flows.json`, the radar nodes). The maintainer's order (2026-11-30): this PR builds from `dev` now, and map-area PR 2's plan is written against it.
- **`flows.json` merges one PR at a time.** This PR edits three functions' code with a script. Whichever PR merges after another redoes its own edit on the new file with its script. Nobody resolves the JSON's text conflict by hand.
- **Text files that may need a merge** after another PR: `CLAUDE.md`, `docs/development/tm-control.md`, `docs/use/sharing.md`, `fake.py`, `DownloadCard.vue`, the UI's README. The API files are regenerated, never merged.

**Bench needs:** a unit marked `pii_free` with a camera that is sending, for about 2 hours. Node-RED is stopped and started twice (the deploy, and item 3) and the control app is restarted once. Frigate's detection stays off.

**Size** (estimates): about 40 files, +1,700 to 2,200 lines, a little over half of it tests and docs.

**To maintain afterwards:** one more mount on Node-RED's container and a line in its unit that makes the folder; one small module (`pictures/handover.py`); one more key in the copy request, held in step between the control app, its fake, and the flows by tests; a second review dialog that shares its picture part with the first.

**Decisions.** The maintainer's are marked. The rest are calls made while writing this, open to change.

1. **One archive (maintainer, the design).** The pictures go inside the database's `tar.gz`, not in a second file.
2. **A tick per picture, each opened (maintainer, 2026-11-30).** The review lists every stored picture as a closed row. Opening a row loads both views, and its tick, "Include this picture. I have looked at both views.", works only once both have loaded. Nothing starts ticked, a `person` picture is treated like any other, and there is no "tick all". This replaces the design's gallery with one tick for all.
3. **A place's pictures as a zip is not in this PR (maintainer, 2026-11-30).** A picture still downloads one at a time from its place. See Later.
4. **The archive's name ends `-with-pictures` (maintainer, 2026-11-30):** `<host>_<time>_tmdb-<no|approximate|exact>-locations-with-pictures.tar.gz`. The database inside keeps its name.
5. **The hand-over folder, mounted read-only into Node-RED (maintainer, the design, confirmed 2026-11-30),** with three changes he accepted that day:
   - the two views are hard links to the stored files, not copies;
   - `tar` reads the folder where it is, and Node-RED copies nothing at the claim;
   - a folder lives an hour, not the ticket's ten minutes. An hour is the limit Node-RED already puts on a database copy ("copy database first?" removes a snapshot folder older than that).
6. **This PR builds from `dev` before map-area PR 2 (maintainer, 2026-11-30).**
7. **A picture's data file holds the place's point only in a copy with exact locations (maintainer, 2026-11-30).** In a copy with an approximate location or none, `location` is `null`. The review then says that the pictures show the street. That sentence is a privacy position: its words are the maintainer's (Task 5 Step 1).
8. **The folder's name is its own 32 random hex characters, not the ticket.** The name goes on Node-RED's messages (in `tar`'s arguments), and the flows keep a ticket off every message. The name opens nothing: only Node-RED's container can read the mount.
9. **Node-RED says that it took the pictures.** Its answer to a request with pictures is `200 {"pictures": true}`. Flows from before this PR ignore the key and answer 204, and the control app then starts no download. Without this, a device in the middle of an update would give an archive without the pictures and not say so.
10. **Deleting a picture or a place removes every waiting hand-over folder,** so "removed from the device" is true at once. A download that was waiting for one fails and is started again.
11. **At most four folders wait.** A fifth removes the oldest. Node-RED holds at most four copy requests.
12. **Node-RED's start never depends on the folder.** The installer makes it, and Node-RED's unit makes it again before each start, as the revproxy's unit does for the update folder.
13. **The control app never removes `handover` itself,** only what is in it. A folder made again while Node-RED runs would leave the container looking at the old one.
14. **One audit row for the download, with a count:** `sharing.download` with ` pictures=<n>` after its detail. No row per picture, and no id.
15. **The rows are grouped by place, newest first within a place.** Marked pictures aren't sorted first: every row is closed and unticked, and a `person` row shows a warning icon in its heading. This differs from the design's "marked pictures first".
16. **The data file stays at `format_version` 2,** and the four files are named as in the one-picture zip.
17. **The names are this plan's:** `handover.py`, `Handover`, `Pictures.link`, the body's `pictures` and `looked`, the request's `pictures`, `PictureViews.vue`, `ArchivePictures.vue`, `tmsetup_tm_control_handover_dir`, and `/handover` in the container.
18. **Plate Recognizer is shelved and is the exception here:** no change, pin, or bench item for it.

## What it must do

1. **The rule is unchanged.** A picture leaves the device only in a download an administrator confirmed after looking at it. This PR adds a second such download. Nothing is uploaded.
2. **The request.** `POST /api/v1/sharing/download` takes two more keys:
   - `pictures`: a list of picture ids, empty when left out. Each is 16 lowercase hex characters and appears once; anything else is a 422.
   - `looked`: must be `true` when `pictures` isn't empty; otherwise a 422.
   With an empty list the route does what it does today, whatever `looked` is.
3. **What the route does with pictures,** in this order:
   1. The location's checks, as today.
   2. Each id must be a stored picture with both files; otherwise 409 `picture_gone` and nothing is made.
   3. Less than `FREE_MIN` free where the state directory is: 409 `no_space`.
   4. The hand-over folder is made (item 4).
   5. Node-RED is handed the copy's request with `"pictures": "<name>"`. Any failure removes the folder. An answer that isn't `{"pictures": true}` is 502 `nodered_old`.
   6. The link and the audit row, as today. The row's detail gains ` pictures=<n>`.
4. **The hand-over folder** is `<state directory>/handover/<name>/reference-pictures/`, with `<name>` from `secrets.token_hex(16)`. `handover`, `<name>`, and `reference-pictures` are mode 0700. For each picture it holds, named by `reference.stem`:
   - `<stem>_clean.jpg` and `<stem>_zones.jpg`: hard links to the stored `clean.jpg` and `zones.jpg`;
   - `<stem>.json`: `reference.data_file`, with the place's point as it is now only when the copy's location is `exact` and the place has one;
   - `<stem>_zones.svg`: the drawing, as the one-picture zip has it.
   The two written files are mode 0600 and carry the clean view's time as their modified time. Two pictures with the same stem are refused with 409 `same_name`, and nothing is left.
5. **A folder's life.**
   - It is removed an hour after it was made (`LIFE = 3600` seconds).
   - Making a fifth removes the oldest.
   - Every folder is removed when the control app starts, before it serves, and when an administrator deletes a picture, deletes a place, or turns a place's pictures off with "delete the stored ones".
   - Removing a folder never removes a stored picture's file.
   - `handover` itself is never removed.
6. **Node-RED's side of the request.** `POST /tm-internal/database/copy` takes an optional `pictures`: 32 lowercase hex characters. Anything else under that key is a 400 that names `pictures`. Kept with the request under its ticket. The answer is `200 {"pictures": true}` for a request with pictures and 204 with no body for one without, as today.
7. **The claim.** When a download arrives for a request that has `pictures`:
   - `/handover/<name>/reference-pictures` must be a directory. If it isn't, the answer is 404 with "The reference pictures for this download are no longer waiting on the device. Start the download again from the Sharing page.", one fixed error line is logged, and no copy is started.
   - `tar`'s arguments are ` -C /handover/<name> reference-pictures -C <snapshot> -- <copy name>.sqlite`: the pictures first, then the database.
   - The archive's name ends `<copy name>-with-pictures.tar.gz`.
   - The request stays under its ticket until it expires, so a second fetch (Android's sign-in window) gets the same pictures.
   A request without `pictures` is claimed exactly as today.
8. **The mount.** Node-RED's container has `<state directory>/handover` at `/handover`, read-only. On a device the state directory is `/var/lib/tm-control`.
   - The installer makes the folder (the code owner's, mode 0700) before Node-RED's unit is written, in a full run and with `-t node-red-tm` alone.
   - Node-RED's unit makes it again before each start, with the same owner and mode, and a failure of that step doesn't keep Node-RED down.
9. **The card.** Under the location control, a box "Include reference pictures (n stored)":
   - off whenever the page opens;
   - off and greyed, with a line saying why, when none is stored;
   - it replaces the item "Reference pictures stored" and its line.
10. **Download with the box ticked** opens the review instead of the question. The review's **Continue** hands the ticked ids back to the card, which then asks its question, with words that name the count. Confirming posts the choice, the ids, and `looked: true`.
11. **The review:**
    - reads `GET /api/v1/pictures` and the places' descriptions from `GET /api/v1/surveys` each time it opens;
    - one closed row per picture, grouped by place (a place's description, or its id when it has none), groups in the order of their newest picture, newest first inside a group;
    - a row's heading: the camera, the time, why it was taken, a warning icon for a `person` mark, and whether it is included;
    - an opened row: the mark's line, both views at the full width of the dialog's column, the restart note as plain text, and the tick;
    - the tick is off until both views have loaded, and stays off when a view fails to load;
    - a line "n of m included", and **Continue**, which is off while n is 0;
    - for a copy with an approximate location or none, the line of Decision 7 above the list;
    - closing or reopening it clears every tick.
12. **The one-picture download is unchanged:** the Location page's review, its box for the exact location, and `POST /api/v1/pictures/{id}/package`.
13. **After the download starts,** the card's line names the file as ending `tmdb-<kind>-locations-with-pictures.tar.gz`.
14. **Refusals shown on the card,** each with the API's message: `picture_gone`, `no_space`, `same_name`, `nodered_old`, and the ones it has today.
15. **Logs.** No picture's id, place, camera, or file name, no folder name, and no coordinate reaches a log line, an error message, an audit row, or the diagnostics. The control app logs one count when it removes folders at start.
16. **Fake mode.** The route, the folder, and the review work on a laptop, on fake mode's drawings. `FakeNodeRed.keep_copy` takes and refuses what the flows do and answers as they do. Fake mode has no `/storefiles`, so the link itself goes nowhere there, as today.
17. **What doesn't change:** the plain and the located copies without pictures; `GET /sharing/download/preview`; the picture store, its table, and its sweep; the taker; the data file's format; "copy database first?", "write locations into the copy", and every other node; Frigate's settings.

## Where the code stands that this plan touches

Read on `dev` at `ed00854c`.

- **The download** (`tm-control/backend/tm_control/modules/sharing/download.py`): `DownloadFacts` (`database_bytes`, `exact_places`, `pictures`, `areas`), `DownloadIn` (`location`, `size`), `copy_request(places, location, size)`, and `link(app_state, admin, address, body) -> tuple[str, str]`. `link` makes the ticket, calls `app_state.nodered.keep_copy(ticket, copy_request(...))`, turns a `NodeRedError` into 502 `nodered_error`, and issues the grant for `tmdb-copy-<ticket>`. `router.py`'s `start_download` runs the reconcile, calls `link`, and records `sharing.download`.
- **The adapter** (`adapters/nodered.py`): `keep_copy(self, ticket, request) -> None` posts `{"ticket": ticket, **request}` to `/database/copy`. `_call` returns the parsed body, or `None` for an empty one.
- **Fake mode** (`fake.py`): `FakeNodeRed.keep_copy` repeats the flows' validator and keeps the request in `self.copies[ticket]`.
- **The store** (`modules/pictures/store.py`): `Pictures(state, state_dir)` with `get`, `shot(stored, point)`, `frame`, `delete`, `delete_place`, `has_room`, `total`, `sweep`, and `_dir(picture_id)`; `ID`, `FREE_MIN`, `FRAMES`. `shot` reads both files and gives a `Shot`. `errors.py` has `storage_error`.
- **The files of a picture** (`modules/cameras/reference.py`): `stem(shot)`, `data_file(shot, with_location)`, `caption(shot)`, and `package`, which builds the zip's four entries. `modules/cameras/svg.py` has `reference_svg`, which embeds the clean view as base64, so a drawing is about a third larger than that view.
- **Where pictures are deleted:** `delete_picture` in `modules/pictures/router.py`; `delete_place` and `set_place_pictures` (with `delete_stored`) in `modules/location/router.py`.
- **Start** (`cli.py`): `serve` runs `app.state.pictures.sweep()` before uvicorn and logs two counts. `app.py` builds `app.state.pictures` and `app.state.clock`.
- **The flows** (`container/node-red-tm/data/flows.json`), all three on existing wires:
  - `19330a26e7147ec2`, "tm-internal: validate database copy": checks the ticket, the location, `rounded_rows`, and the places, and passes `msg.databaseCopy`.
  - `74bbeec1de9cbb88`, "tm-internal: keep database copy request": keeps the request in the global `database_copies` for 600000 ms, at most four, and answers 204.
  - `2398aa8b9ca25816`, "Validate filenames, setup tar": for `tmdb-copy-<ticket>` it reads the entry, sets `msg.snapshot`, `msg.copyKind`, `msg.tarArgs = ' -C ' + msg.snapshot + ' -- ' + copyName + '.sqlite'`, and `msg.downloadName = prefix + copyName + '.tar.gz'`, and puts the request in the flow's `copyRequests`.
  - The `exec` node `30d1dd9d6d580fa4` runs `tar czvf  - --checkpoint=1000` with `msg.tarArgs` appended. The image installs GNU `tar` (`container/node-red-tm/Containerfile.j2`).
- **Flows tests** (`script/tests/test_node_red_flows.py`): `copy_validator()`, `copy_msg(body)`, `COPY_CASES`, `NONE_BODY`, `APPROXIMATE_BODY`, `EXACT_BODY`; `keep_node()`; `claim(entry, files=COPY_FILES, steps=1, flow=None)`, `held_request(body)`, `TICKET`; `run_functions(steps, env, context, flow, modules)`.
- **Node-RED's unit** (`container/node-red-tm/node-red-tm.container.j2`): three `Volume=` lines, `User={{ tmsetup_codeowner_uid }}`, and three `ExecStartPre=-` lines in `[Service]`. The container runs as the code owner, which is the control app's user, so it can read that user's 0600 files.
- **The pattern for a mounted folder** is the revproxy's: `container/revproxy/revproxy.container.j2` (a `Volume=…:ro` and `ExecStartPre=-/usr/bin/mkdir -p …`), `tasks/revproxy_setup.yml` ("Create the update folder"), `script/tests/test_tmsetup_templates.py` (`test_the_revproxy_sees_the_update_folder_read_only`, `test_the_revproxy_makes_the_update_folder_again_before_each_start`), `script/tests/test_tmsetup_tasks.py` (`test_the_update_folder_is_made_before_the_revproxys_unit`), and `script/devpi/tests/test_services.py` (the same three on a device).
- **The role:** `tasks/tm-control_service.yml` has "Create the state directory" (`/var/lib/tm-control`, the code owner's, 0700). `tasks/node-red-tm_setup.yml` writes the quadlet files. `vars/main.yml` holds the shared fixed values (`tmsetup_update_dir`, `tmsetup_tm_control_dir`).
- **The UI** (`tm-control/ui/`):
  - `src/modules/sharing/DownloadCard.vue`: the card; `choice`, `size`, `items` (with "Reference pictures stored" and `PICTURES_NOTE`), `question`, `download()`, `started`, `fileName`, `FILE_KINDS`, `NO_MEDIA`, `NO_EXACT_BOLD`.
  - `src/modules/location/PictureReview.vue`: the one-picture review: the two `<img>`, `loaded`, `viewFailed`, `opened`, the mark's alert, the restart note, the location box, the tick, and the package request.
  - `src/modules/location/pictures.ts`: `storedUrl`, `reasonWords`, `markLine`, `restartNote`, `PictureOut`.
  - `src/components/ConfirmDialog.vue`, `src/components/download.ts` (`openDownload`).
  - Tests: `tests/download-card.spec.ts`, `picture-review.spec.ts`, `place-pictures.spec.ts`; `tests/fake-api.ts` (`pictureOut`, `picturesState`, `DOWNLOAD_FACTS`, `fakeApi`); `tests/mount.ts`.
- **Backend tests:** `test_api_sharing_download.py` (`admin`, `viewer`, `audit_rows`, `request_kept`, `located`), `test_api_pictures.py` (`kept(client)`), `test_pictures_store.py` (`shot(**changes)`), `test_fake_nodered.py`, `tests/jpegs.py`.
- **Device tests** (`script/devpi/tests/`): `test_web.py` has `test_a_copy_holds_the_location_that_was_chosen` (it fetches an archive into a temporary folder, skips above 500 MB, and removes it) and `test_a_kept_picture_is_listed_downloaded_and_deleted`; `test_services.py` has the revproxy's mount tests; `devpi_checks.py` has `require_pii_free`.
- **Docs:** `docs/use/sharing.md` (the card; "The pictures are in no download from this page"), `docs/use/location.md` ("Reference pictures"), `docs/use/backup.md`, `docs/data-and-payloads/data-overview.md`, `docs/development/tm-control.md`, `CLAUDE.md`, `tm-control/ui/README.md`, `script/devpi/README.md`. `docs/development/software-update.md` already uses "hand-over" for the updater's own file.

## Global Constraints

- **The names, the shapes, and the rules are those in "What it must do".** No task picks another, and the words on a screen change only by the maintainer's edit.
- **No session looks at a picture.** Tests use `tests/jpegs.py` and fake mode's drawings. Bench checks and device tests read statuses, headers, names, sizes, modes, link counts, and counts. A JPEG or a drawing from a device is never opened, decoded, described, extracted, or copied off it. What a picture shows is for the maintainer's eyes.
- **Nothing here turns Frigate's detection, snapshots, or recording on or off.** On a dev Pi they stay off for all of this PR.
- **No flow code reads a picture.** The flows check that the folder is a directory and name it to `tar`. No function node lists it, opens a file in it, or copies it.
- **Only a picture the request names leaves.** The folder holds the pictures in the body's `pictures` and no other.
- **Paths are built only from checked names:** a path under `pictures` from an id that matched `[0-9a-f]{16}`, and a path under `handover` or `/handover` from a name that matched `[0-9a-f]{32}`.
- **The control app never opens `tmdb.sqlite`.**
- **Nothing about a picture in a log line, an error message, or the diagnostics** (item 15).
- **`flows.json`:** only the `func` of `19330a26e7147ec2`, `74bbeec1de9cbb88`, and `2398aa8b9ca25816` changes. Edit the file with a script and write it back with `json.dumps(flows, indent=4, ensure_ascii=False)` and no trailing newline. Don't open the Node-RED editor on it. `flows_cred.json` is not touched. The `exec` node's command stays as it is.
- **The role follows the revproxy's pattern** for a mounted folder: the same three kinds of test, the path as one value in `vars/main.yml`.
- **No coordinate in any fixture, commit, PR text, or screenshot** other than the docs' example `45.52252, -122.69120` and the fixtures' `45.0, -122.0`.
- **Python:** CI and the devices run 3.13, where annotations are read when a class is made. Run the backend suite once under Python 3.13 or older before each hand-off.
- **UI work follows `tm-control/ui/README.md`:** conventional Vuetify, the one dark theme, system fonts, 44 px buttons, results beside the form, no toasts, sentence case. The UI task's implementer loads the `frontend-design` skill and works test-first; the README's rules win over the skill's taste. New design notes go in the README.
- The API files (`tm-control/ui/src/api/openapi.json`, `schema.d.ts`) are regenerated in the same commit as any model change.
- Plate Recognizer is shelved: no change, pin, or bench item for it.
- Every commit ends with the trailer block from the repo's `CLAUDE.md` (Assisted-by / AI-Model / AI-Effort / AI-Role); never `Co-Authored-By`. Docs follow "Writing docs" in `docs/development/contributing.md`; `mkdocs build --strict` passes. Nothing public names a device, a bench site, a partner, or a tool.
- The PR's title starts `data-pack PR 4: `, and its first body line is the `Series:` line.
- Off-device checks before each commit, from the repo root in the dev venv: `python -m pytest container/node-red-tm/schema/tests script/tests tm-control/backend/tests`; for a UI task also the pinned Node image's `npm ci && npm run build && npm test`; for a docs task `~/.venvs/tm-docs/bin/mkdocs build --strict`.

## Review Focus

1. **A picture leaves that the administrator didn't tick.** The folder holds exactly the request's pictures, and the page sends exactly the ticked ids. Tests in Task 1 (`test_make_holds_the_named_pictures_and_no_other`), Task 3 (`test_the_folder_holds_only_the_pictures_the_body_names`), and Task 5 (`the request holds the ticked ids and no other`).
2. **A device in the middle of an update:** the new control app with flows from before this PR. No download starts, the folder is removed, and the card says why. Tests in Task 3 (`test_older_flows_start_no_download_and_leave_no_folder`).
3. **The folder is gone when the download arrives:** the hour passed, the control app restarted, or a picture was deleted. The answer is the 404's sentence, never an archive without its pictures under a name that says it has them. Tests in Task 2 (`test_a_claim_whose_pictures_are_gone_is_refused_and_starts_no_copy`) and Task 3 (`test_deleting_a_picture_removes_the_waiting_folders`).
4. **Removing a folder removes a stored picture.** The views are hard links, so a careless removal would be a delete. Test in Task 1 (`test_removing_a_folder_leaves_the_stored_files`).
5. **Node-RED won't start because the folder is missing.** Counting stops when Node-RED is down. Tests in Task 4 (`test_node_red_makes_the_handover_folder_again_before_each_start`, `test_the_handover_folder_is_made_before_node_reds_unit`) and Pi plan item 3.
6. **A name or an id that isn't one.** `..`, a slash, 31 or 33 characters, capitals: refused before anything touches the disk, on both sides. Tests in Task 1 (`test_only_a_name_makes_a_path`), Task 2 (`test_copy_request_is_validated`'s new cases), and Task 3 (`test_download_refuses_ids_that_are_not_ids`).
7. **Android fetches the link twice.** Both fetches carry the pictures. Test in Task 2 (`test_a_second_fetch_gets_the_same_pictures`) and Pi plan item 7.
8. **A copy without locations that carries a location anyway.** A picture's data file holds the point only for `exact`. Test in Task 3 (`test_a_data_file_holds_the_point_only_in_an_exact_copy`).
9. **A tick set before the views are seen.** The tick is off until both views of that row have loaded, nothing starts ticked, and reopening clears every tick. Tests in Task 5 (`a row's tick is off until both of its views have loaded`, `reopening clears every tick`).
10. **The folder made again while Node-RED runs** (removed by hand, then made by the control app). Node-RED's container still looks at the old one, so downloads with pictures answer the 404's sentence until Node-RED restarts. Accepted; `docs/development/tm-control.md` says so (Task 6), and the control app never removes `handover` itself (Task 1, `test_clear_never_removes_the_handover_folder_itself`).

A viewer is covered by the route's existing test (`test_download_and_preview_are_admin_only`): the route is admin-only.

---

### Task 1: The hand-over folder (tricky)

**Files:**
- Create: `tm-control/backend/tm_control/modules/pictures/handover.py`
- Modify: `tm-control/backend/tm_control/modules/pictures/store.py`, `tm-control/backend/tm_control/modules/pictures/router.py`, `tm-control/backend/tm_control/modules/location/router.py`, `tm-control/backend/tm_control/app.py`, `tm-control/backend/tm_control/cli.py`
- Test: `tm-control/backend/tests/test_pictures_handover.py` (new), `test_pictures_store.py`, `test_api_pictures.py`, `test_api_surveys.py`

**Interfaces:**
- Produces, `store.py`: `Pictures.link(self, picture_id: str, name: Frame, target: Path) -> bool`: `os.link` from the stored file to `target`; `False` when the id isn't one or the stored file isn't there. An `OSError` other than a missing source is raised on.
- Produces, `handover.py`:
  - `HANDOVER = "handover"`, `FOLDER = "reference-pictures"`, `NAME = re.compile(r"[0-9a-f]{32}")`, `LIFE = 3600.0`, `MOST = 4`.
  - `class SameName(Exception)`: two pictures in one request with the same stem.
  - `class Handover(pictures: Pictures, state_dir: Path, later: Callable[[float, Callable[[], None]], None] = _later)`. `_later` starts a daemon `threading.Timer`.
    - `make(self, shots: list[tuple[Stored, Shot]], with_location: bool) -> str`: makes the folder of item 4 and returns its name. It removes the oldest folders first so that at most `MOST` wait, then asks `later(LIFE, …)` to drop this one. On `SameName` or any error it removes the folder it made and raises.
    - `drop(self, name: str) -> None`: removes that folder; a name that doesn't match `NAME`, or isn't there, does nothing.
    - `clear(self) -> int`: removes every entry under `handover` and returns how many. It makes `handover` (0700) when it is missing and never removes it.
    - `waiting(self) -> list[str]`: the names there, oldest first, for the tests.
  - Folders are removed with `shutil.rmtree`, which unlinks names and follows no link.
- Produces, `app.py`: `app.state.handover = Handover(app.state.pictures, settings.state_dir)`.
- Produces, `cli.py`: `serve` calls `app.state.handover.clear()` after the pictures' sweep, in both modes, inside the same kind of guard (a failure logs the exception's class and the app still serves), and logs `pictures handover: %d folders removed`.
- Produces, the three delete routes (`delete_picture`, `delete_place`, `set_place_pictures` when it deletes): each calls `app_state.handover.clear()` after its delete. A failure of that call is logged by its class and doesn't fail the delete.

- [ ] **Step 1: Write the failing tests,** in `test_pictures_handover.py`, with a `stored(pictures, **changes)` helper that adds a picture from `tests/jpegs.py`'s frames and returns `(Stored, Shot)`, and a `later` that records its calls.
  - `test_make_holds_the_named_pictures_and_no_other`: three stored, two handed over: `reference-pictures` holds exactly eight names, the four of each stem.
  - `test_the_views_are_hard_links_to_the_stored_files`: `os.stat` of `<stem>_clean.jpg` and the stored `clean.jpg` give the same `st_ino`, and `st_nlink` is 2; the same for the zones view.
  - `test_the_data_file_and_the_drawing_are_the_zips`: their bytes equal the entries `reference.package` gives for the same shot and `with_location`.
  - `test_modes_and_times`: the three directories are 0700; the two written files are 0600 with the clean view's time as `st_mtime`.
  - `test_the_point_is_in_the_data_file_only_with_location`: `with_location` true and a shot with a point: `location` holds it; false: `null`.
  - `test_two_pictures_with_one_stem_are_refused_and_nothing_is_left`: `SameName`, and `waiting()` is empty.
  - `test_a_write_that_fails_leaves_nothing`: with `os.link` patched to raise on the second picture: `make` raises, and `waiting()` is empty.
  - `test_a_fifth_folder_removes_the_oldest`.
  - `test_make_asks_for_its_drop_after_an_hour`: `later` was called once with `3600.0`, and calling what it was given removes the folder.
  - `test_removing_a_folder_leaves_the_stored_files`: after `drop` and after `clear`, both stored files are there with `st_nlink` 1 and their bytes unchanged.
  - `test_clear_never_removes_the_handover_folder_itself`: the directory's `st_ino` is the same before and after; a stray file under `handover` is removed and counted.
  - `test_only_a_name_makes_a_path(bad)`: for `..`, `../x`, `a` * 31, `a` * 33, `A` * 32, and `""`: `drop` does nothing and `shutil.rmtree` is never called.
  - `test_the_handover_logs_nothing` (with `caplog`, across the tests above).
  - `test_pictures_store.py`: `test_link_refuses_what_is_not_an_id(bad)` and `test_link_is_false_for_a_missing_file`.
  - `test_api_pictures.py`: `test_deleting_a_picture_removes_the_waiting_folders`. `test_api_surveys.py`: the same for a place's deletion and for turning its pictures off with the stored ones deleted.
- [ ] **Step 2: Run them.** They fail.
- [ ] **Step 3: Write `Pictures.link`, `handover.py`, the wiring, and the three calls.**
- [ ] **Step 4: Run** `python -m pytest tm-control/backend/tests`, and once under Python 3.13 or older. PASS.
- [ ] **Step 5: Commit** ("Put chosen reference pictures in a folder a download can read").

### Task 2: Node-RED takes a copy's pictures

**Files:**
- Modify: `container/node-red-tm/data/flows.json` (three functions' `func`, by a script kept in the ledger, not in the repo)
- Test: `script/tests/test_node_red_flows.py`

**Interfaces:**
- Produces, `19330a26e7147ec2`: `msg.databaseCopy.pictures` is the name, or `null` when the key is absent. A value that isn't a string matching `/^[0-9a-f]{32}$/` is refused as `pictures`. Its header comment says what the key is.
- Produces, `74bbeec1de9cbb88`: the kept entry gains `pictures`. With one, the answer is `msg.statusCode = 200` and `msg.payload = { pictures: true }`; without, 204 and `""` as now.
- Produces, `2398aa8b9ca25816`, for an entry with `pictures` (item 7):
  - the mount's path is in the function once, on a line of its own: `const handoverRoot = '/handover';`
  - `const handover = handoverRoot + '/' + entry.pictures;` used only after the name is checked against `/^[0-9a-f]{32}$/` again;
  - the folder check with `fs.statSync(handover + '/reference-pictures').isDirectory()` inside a `try`;
  - on a miss: `node.error("A database copy download was refused: its reference pictures are not waiting.")`, `msg.statusCode = 404`, the sentence of item 7, and a return before `msg.snapshot` is set or `copyRequests` is written;
  - `msg.tarArgs = ' -C ' + handover + ' reference-pictures -C ' + msg.snapshot + ' -- ' + copyName + '.sqlite'`;
  - `msg.downloadName = prefix + copyName + '-with-pictures.tar.gz'`.
  The request it puts in `copyRequests` is unchanged (`location`, `rounded_rows`, `places`): "write locations into the copy" needs no picture fact.

- [ ] **Step 1: Write the failing tests.** `NAME = "ab" * 16`. The harness gives a function Node's real `fs`, and a test machine has no `/handover`. So a helper `claim_with_pictures(tmp_path, entry, there=True, steps=1)` runs a copy of the node whose `handoverRoot` line names a folder under `tmp_path` (it asserts that the line as written is `const handoverRoot = '/handover';` and that it occurs once), and makes `<root>/NAME/reference-pictures` when `there` is true. Below, `ROOT` is that folder.
  - `test_copy_request_is_validated`: new `COPY_CASES`: each of the three bodies with `"pictures": NAME` passes; `"pictures"` as `""`, `NAME[:-1]`, `NAME + "a"`, `NAME.upper()`, `"../" + NAME[3:]`, `7`, `true`, and `null` is refused with detail `pictures`.
  - `test_the_validator_passes_the_name_or_null`.
  - `test_keep_answers_that_it_took_the_pictures`: 200 and `{"pictures": true}` with a name; 204 and `""` without; the kept entry holds `pictures`.
  - `test_validate_claims_a_request_with_pictures(kind, name)`: `msg["tarArgs"] == " -C " + ROOT + "/" + NAME + " reference-pictures -C " + msg["snapshot"] + " -- " + name + ".sqlite"`; the download's name ends `"_" + name + "-with-pictures.tar.gz"`; `copyRequests` holds the request without `pictures`; nothing is logged.
  - `test_a_claim_whose_pictures_are_gone_is_refused_and_starts_no_copy`: 404, the sentence, one logged line that holds no hex, no `snapshot` on the message, and `copyRequests` empty.
  - `test_a_second_fetch_gets_the_same_pictures`: `claim_with_pictures(..., steps=2)`: both messages name the same folder and two different snapshots.
  - `test_a_claim_without_pictures_is_as_before`: the existing assertions of `test_validate_claims_the_request_for_each_kind` still hold for an entry with `pictures: null` and for one without the key (a request kept by older flows).
  - `test_tar_takes_the_pictures_then_the_copy` (skipped without GNU `tar`): put one file in `ROOT/NAME/reference-pictures` and a `<name>.sqlite` in a second folder under `tmp_path`, take `msg["tarArgs"]` with the snapshot's path replaced by that second folder, run `tar czf <file>` with those arguments, and assert `tar tzf` lists `reference-pictures/` and its file before `<name>.sqlite`.
  - `test_no_flow_code_reads_a_picture`: in the three functions and every other function in the download's group, `/handover` appears only in `2398aa8b9ca25816`, and that function calls no `readFileSync`, `readdirSync`, `cpSync`, `copyFileSync`, or `createReadStream`.
- [ ] **Step 2: Run them.** They fail.
- [ ] **Step 3: Edit the three functions with the script.** Keep the script in the ledger so the edit can be redone after another PR's `flows.json` merges.
- [ ] **Step 4: Run** `python -m pytest script/tests` and `python3 -m json.tool container/node-red-tm/data/flows.json > /dev/null`. PASS. `git diff --stat` shows `flows.json` with only those three functions' lines changed.
- [ ] **Step 5: Commit** ("Let a database download carry a folder of reference pictures").

### Task 3: The route

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/download.py`, `tm-control/backend/tm_control/modules/sharing/router.py`, `tm-control/backend/tm_control/adapters/nodered.py`, `tm-control/backend/tm_control/fake.py`, `tm-control/ui/src/api/openapi.json`, `tm-control/ui/src/api/schema.d.ts`
- Test: `tm-control/backend/tests/test_api_sharing_download.py`, `test_fake_nodered.py`, `test_openapi_document.py`

**Interfaces:**
- Consumes: Task 1's `Handover` and `SameName`; Task 2's contract (the `pictures` key and the answer).
- Produces, `nodered.py`: `keep_copy(self, ticket: str, request: dict) -> bool`: `True` when the answer is an object whose `pictures` is `True`, else `False`.
- Produces, `fake.py`: `FakeNodeRed.keep_copy` refuses a `pictures` that isn't 32 lowercase hex characters as the flows do, keeps it in `self.copies[ticket]["pictures"]` (`None` when absent), and returns `True` only for a request with one. A switch `self.old_flows = False`: when true it ignores `pictures` and returns `False`, as flows from before this PR do.
- Produces, `download.py`:
  - `PictureId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")]`.
  - `DownloadIn` gains `pictures: list[PictureId] = []` and `looked: bool = False`, with a model validator: a repeated id, or `pictures` without `looked`, is a `ValueError`.
  - `link` follows item 3. The point for a picture is its place's `(lat, lon)` only when `body.location == "exact"` and the place has both. The messages:
    - 409 `picture_gone`: "A picture you included is no longer on the device. Reload the page and choose again."
    - 409 `no_space`: "There isn't enough free space on the device to prepare the pictures for this download."
    - 409 `same_name`: "Two of the pictures you included would have the same file name. Leave one of them out."
    - 502 `nodered_old`: "The download wasn't started. Node-RED on this device is older than the control app and can't add pictures. Finish the software update, or download without pictures."
    - an `OSError` from the store or the folder: `storage_error(error)`, raised `from None`.
  - The detail `link` returns ends ` pictures=<n>` when n is above 0.
- The link, the grant, and the name `tmdb-copy-<ticket>` are unchanged, so `redact()` needs no new rule.

- [ ] **Step 1: Write the failing tests,** in `test_api_sharing_download.py`, with a helper `kept_ids(client, n)` that keeps n takes (as `test_api_pictures.py`'s `kept` does) and returns their ids, and `folders(client)` that lists `handover`.
  - `test_download_with_pictures_makes_the_folder_and_hands_over_its_name`: one folder; the kept request's `pictures` is that folder's name; the answer is a link for `tmdb-copy-<ticket>`.
  - `test_the_folder_holds_only_the_pictures_the_body_names`: three kept, two named: eight files, their stems the two pictures'.
  - `test_a_data_file_holds_the_point_only_in_an_exact_copy(location, expected)`: `exact` holds `45.0, -122.0`; `approximate` and `none` hold `null`; `exact` for a place with no location holds `null`.
  - `test_the_audit_detail_counts_the_pictures`: `none pictures=2`; `exact places=1 pictures=2`; and no row holds an id or a folder's name.
  - `test_download_without_pictures_is_as_before`: no folder, the request has no `pictures` key, the detail has no ` pictures=`, whatever `looked` is.
  - `test_download_refuses_ids_that_are_not_ids(body)`: 422 for an id of 15 or 17 characters, capitals, `..`, a repeated id, a list that isn't one, and `pictures` with `looked` false or missing.
  - `test_a_picture_that_is_gone_starts_nothing(case)`: an id with no row, and a row whose `zones.jpg` was removed: 409 `picture_gone`, no folder, nothing kept by Node-RED, no audit row.
  - `test_no_room_starts_nothing`: with `Pictures.has_room` false: 409 `no_space`, no folder.
  - `test_older_flows_start_no_download_and_leave_no_folder`: with `old_flows`: 502 `nodered_old`, no folder, no grant, no audit row.
  - `test_node_red_refusing_leaves_no_folder(error)`: for each `NodeRedError` the existing test uses.
  - `test_a_disk_error_names_nothing`: with `os.link` raising an `OSError` whose text holds a path: 500 `storage`, and neither the answer nor `caplog` holds the path, an id, or the folder's name.
  - `test_no_picture_fact_reaches_a_log_line`: with `caplog` across a download with pictures: no record holds an id, a stem, a folder's name, or a coordinate.
  - `test_fake_nodered.py`: `keep_copy` takes and refuses `pictures` as the flows' cases do (the same list as Task 2's), and its answers match.
- [ ] **Step 2: Run them.** They fail.
- [ ] **Step 3: Write the adapter, the fake, the model, and `link`,** and regenerate the API files (the UI README's two commands).
- [ ] **Step 4: Run** `python -m pytest tm-control/backend/tests script/tests`, once more under Python 3.13 or older, and the UI's build and tests in the pinned Node image. PASS, with no component changed.
- [ ] **Step 5: Commit** ("Take the pictures a database download should carry").

### Task 4: The mount

**Files:**
- Modify: `script/ansible/roles/tmsetup/vars/main.yml`, `script/ansible/roles/tmsetup/tasks/tm-control_service.yml`, `script/ansible/roles/tmsetup/tasks/node-red-tm_setup.yml`, `container/node-red-tm/node-red-tm.container.j2`
- Test: `script/tests/test_tmsetup_templates.py`, `script/tests/test_tmsetup_tasks.py`, `script/devpi/tests/test_services.py`

**Interfaces:**
- Produces, `vars/main.yml`: `tmsetup_tm_control_handover_dir: /var/lib/tm-control/handover`, with a comment that says what it is, that the control app writes it as `handover` under its state directory, and that Node-RED's container reads it at `/handover`.
- Produces, both task files: a task "Create the hand-over folder for a download's pictures" with `ansible.builtin.file` `{path: "{{ tmsetup_tm_control_handover_dir }}", state: directory, owner: "{{ tmsetup_codeowner }}", group: "{{ tmsetup_codegroup }}", mode: "0700"}` and `become: true`. In `tm-control_service.yml` it follows "Create the state directory". In `node-red-tm_setup.yml` it comes before the task that writes the quadlet files, with a comment that it repeats the other so `-t node-red-tm` works alone.
- Produces, `node-red-tm.container.j2`:
  - `Volume={{ tmsetup_tm_control_handover_dir }}:/handover:ro`, with a comment: what the folder holds, that only `tar` reads it, and that Podman can't start the container without it.
  - in `[Service]`, before the other `ExecStartPre=` lines: `ExecStartPre=-/usr/bin/install -d -o {{ tmsetup_codeowner }} -g {{ tmsetup_codegroup }} -m 0700 {{ tmsetup_tm_control_handover_dir }}`, with a comment that the installer makes the folder and this makes it again if it was removed.

- [ ] **Step 1: Write the failing tests.**
  - `test_tmsetup_templates.py`: `test_node_red_sees_the_handover_folder_read_only` (exactly one `Volume=` line that names the folder, and it is `…:/handover:ro`); `test_node_red_makes_the_handover_folder_again_before_each_start` (exactly one `ExecStartPre=` that names it, equal to the line above with the defaults filled in, starting `ExecStartPre=-`); `test_the_handover_folder_is_under_the_control_apps_state_directory` (the value is `/var/lib/tm-control/handover`, the service template's `StateDirectory=tm-control` plus the control app's `handover.HANDOVER`).
  - `test_tmsetup_tasks.py`: `test_the_handover_folder_is_made_before_node_reds_unit` (in `node-red-tm_setup.yml`, the task comes before the quadlet template task and has the mapping above); `test_the_control_apps_tasks_make_the_handover_folder_too`.
  - `test_services.py`, on a device, reading only: `test_the_handover_folder_is_the_code_owners` (`stat`: a directory, the code owner's, mode 700); `test_node_red_sees_the_handover_folder_read_only` (`podman inspect node-red-tm`: one mount from the folder to `/handover`, `RW` false); `test_node_red_makes_the_handover_folder_again_before_each_start` (`systemctl show node-red-tm.service -p ExecStartPre` holds the `install` line and `ignore_errors=yes`).
- [ ] **Step 2: Run** `python -m pytest script/tests`. The new ones fail.
- [ ] **Step 3: Write the value, the two tasks, and the unit's two lines.**
- [ ] **Step 4: Run** `python -m pytest script/tests`. PASS.
- [ ] **Step 5: Commit** ("Mount the folder of a download's pictures into Node-RED, read-only").

### Task 5: The screens

**Files:**
- Create: `tm-control/ui/src/modules/location/PictureViews.vue`, `tm-control/ui/src/modules/sharing/ArchivePictures.vue`, `tm-control/ui/tests/picture-views.spec.ts`, `tm-control/ui/tests/archive-pictures.spec.ts`
- Modify: `tm-control/ui/src/modules/location/PictureReview.vue`, `tm-control/ui/src/modules/sharing/DownloadCard.vue`, `tm-control/ui/tests/picture-review.spec.ts`, `tm-control/ui/tests/download-card.spec.ts`, `tm-control/ui/tests/fake-api.ts`, `tm-control/ui/README.md`
- Create: `docs/assets/images/sharing-download-pictures.png`, `docs/assets/images/sharing-pictures-review.png`

**Interfaces:**
- Consumes: Task 3's body and messages; `GET /api/v1/pictures`; `GET /api/v1/surveys`.
- Produces, `PictureViews.vue`: the part the two reviews share. Prop `picture: PictureOut`. It shows the mark's alert, the two `<img>` with their captions, a view-failed alert, and the restart note, exactly as `PictureReview.vue` does today. `v-model:ready` (a boolean: both views loaded and none failed) and `v-model:failed`. It keeps no tick.
- Produces, `PictureReview.vue`: the same dialog as today, built on `PictureViews`. Its tests pass unchanged.
- Produces, `ArchivePictures.vue`: `v-model:open`; prop `location: 'none' | 'approximate' | 'exact'`; emit `confirm: [ids: string[]]`. It is item 11. The rows are `v-expansion-panels` (more than one may be open); a panel's content isn't rendered until it is first opened, so a closed row loads no image.
- Produces, `DownloadCard.vue`: the box of item 9 (`withPictures`); `chosen = ref<string[]>([])`; Download opens `ArchivePictures` when the box is ticked, else the question; on `confirm` it sets `chosen` and opens the question; `download()` adds `pictures: chosen.value, looked: true` when `chosen` isn't empty; `fileName` gains `-with-pictures` when the started download had pictures; the question's words follow Step 1.
- `tests/fake-api.ts`: no new fixture. The review's tests answer `GET /api/v1/surveys` with the fixture the Location page's tests already use, and build `GET /api/v1/pictures`' answer from `pictureOut({ id, survey_id, ... })` for pictures at two places.

- [ ] **Step 1: Show the maintainer the words and the design note, and stop.** The drafts:
  - The box: "Include reference pictures (n stored)". Under it when ticked: "You choose the pictures, and look at each one, after you press Download." Greyed, with none stored: "No reference picture is stored on this device."
  - The review's title: "Choose the pictures that leave the device with this download".
  - Its intro: "Each picture shows your street and whoever was in view. Open a picture, look at both views, and tick it to include it. A picture you don't tick stays on the device and out of the download."
  - The line for a copy with an approximate location or none (Decision 7, his to word or drop): "These pictures show the street. Whoever has them may be able to tell where the unit is, whatever location the copy carries."
  - A row's tick: "Include this picture. I have looked at both views." Its hint while the views load: "You can tick this once both views have loaded."
  - A row's heading state: "Included", or nothing.
  - The count: "n of m included". The buttons: "Close" and "Continue".
  - When the list can't be read: the API's message, and "Close this and try again."
  - The question, with pictures. The title gains the count: "Download the database with exact locations and 3 reference pictures?" (and "without locations, with 3 reference pictures?"; "with approximate locations and 3 reference pictures?"). Where a paragraph says "no pictures or video", it says "no video". One paragraph is added before the last: "It also holds the 3 reference pictures you included, in a folder named reference-pictures. Each has its two views, a data file, and a drawing of the zones."
  - After the download starts: the existing line, with the file's name ending `tmdb-<kind>-locations-with-pictures.tar.gz`.
  - The design note, for the README's Sharing section: the box sits under the location control because both decide what the copy carries; the pictures are chosen after Download, in their own step, because looking at them is the step; each picture is a closed row so that a device with many pictures loads only the ones the administrator opens, and so that a tick can only follow an opened row; nothing starts ticked, a `person` picture included, because the administrator answers for each picture that leaves; the tick's words say both things it means; there is no "tick all"; Continue leads to the same question as a download without pictures, so the last press before anything leaves is always that question's.
  Take his edits into this step's list before any test is written.
- [ ] **Step 2: Write the failing tests.**
  - `picture-views.spec.ts`: shows both views of the picture; `ready` is false until both `load`, then true; a view's `error` sets `failed`, shows the alert, and keeps `ready` false; a `person` picture shows its warning above the views; a picture taken after a restart shows its note outside any alert; another picture resets both.
  - `picture-review.spec.ts`: unchanged, and passing.
  - `archive-pictures.spec.ts`:
    - `lists every stored picture as a closed row, grouped by place`: the groups' headings are the places' descriptions (the id for a place with none), in the order of their newest picture; no `<img>` is in the document.
    - `opening a row loads its two views and no other row's`.
    - `a row's tick is off until both of its views have loaded`.
    - `a view that fails keeps that row's tick off`.
    - `nothing starts ticked, a person picture included`, and the `person` row's heading has the warning icon.
    - `the count follows the ticks, and Continue is off at none`.
    - `the request holds the ticked ids and no other`: Continue emits `confirm` with exactly the ticked ids.
    - `there is no control that ticks several`.
    - `the street line shows for none and approximate and not for exact`.
    - `reopening clears every tick` and reads the list again.
    - `a list that can't be read shows the API's message`.
  - `download-card.spec.ts`:
    - the box shows the count and is off when the page opens; with none stored it is greyed with its line; the old item and its line are gone.
    - with the box off, Download asks the question and posts no `pictures`.
    - with the box on, Download opens the review; after its `confirm` the question names the count; confirming posts `{location, size, pictures: [the ids], looked: true}`.
    - closing the review, or the question, posts nothing.
    - the started line's file name ends `-with-pictures.tar.gz` after a download with pictures, and as before without.
    - `picture_gone` shows the API's message, and Download works again.
    - the question's paragraphs with pictures say "no video" and hold the added paragraph.
- [ ] **Step 3: Run them.** They fail.
- [ ] **Step 4: Write `PictureViews.vue`, move `PictureReview.vue` onto it, then `ArchivePictures.vue` and the card.**
- [ ] **Step 5: Run** the UI's build and tests in the pinned Node image. PASS.
- [ ] **Step 6: Screenshots in fake mode** at 375 px and 1280 px: the card with the box ticked, the review with one row open and ticked and a `person` row closed, and the question with pictures. Fake mode's pictures are drawings, so these can be looked at. The two docs images come from the 1280 px set.
- [ ] **Step 7: Commit** ("Choose reference pictures for the database download, one opened row at a time").

### Task 6: Docs, device tests, and the plan's public copy

**Files:**
- Modify: `docs/use/sharing.md`, `docs/use/location.md`, `docs/use/backup.md`, `docs/data-and-payloads/data-overview.md`, `docs/development/tm-control.md`, `CLAUDE.md`, `script/devpi/README.md`
- Modify: `script/devpi/tests/test_web.py`
- Create: `design/plans/2026-11-30-data-pack-pictures-in-archive.md`

- [ ] **Step 1: The device test,** in `test_web.py`, on `pii_free` units only: `test_a_copy_with_pictures_holds_them`. It skips when the database is over 500 MB, as the copy test beside it does. In a `try` with a `finally` that deletes the picture and the fetched file:
  - keep a take, and read its `bytes` from the list;
  - `POST /sharing/download` with `{"location": "none", "pictures": [id], "looked": true}`;
  - while the link waits: `handover` holds one folder (counted with `sudo find`), and `sudo stat -c %h` of the stored `clean.jpg` reads 2;
  - fetch the link into a temporary folder: the `Content-Disposition` name ends `_tmdb-no-locations-with-pictures.tar.gz`;
  - `tar tzvf`: the members are `reference-pictures/`, four files with one stem, then `tmdb-no-locations.sqlite`; the two JPEG members' sizes add up to `bytes`. Nothing is extracted.
  - after the picture's delete: `handover` holds no folder, and the stored directory is gone.
  A failure names statuses, names' endings, sizes, and counts only.
- [ ] **Step 2: `docs/use/sharing.md`.** The card's paragraph: the box, and that the sentence "The pictures are in no download from this page" now reads that the copy holds pictures only when you tick the box and include them. A new section, "Include reference pictures": the review, one row a picture, why each is opened and ticked by hand, what the archive then holds (the `reference-pictures` folder, four files a picture) and how its name ends, that a picture's data file holds the exact location only in a copy with exact locations, and the sentence about the street. The two images.
- [ ] **Step 3: The other pages.**
  - `location.md`, "Reference pictures": a picture leaves one at a time from here, or several with the database from the Sharing page, and each is looked at first either way.
  - `backup.md`: the Sharing page's copy with pictures is still not a backup of the pictures: it holds only the ones you included.
  - `data-overview.md`, "Images do exist on the device": a kept picture can also leave in a database download an administrator included it in.
  - `tm-control.md`: the Sharing route's two keys and its refusals; a part for the hand-over folder: where it is, what it holds, hard links, its hour, when it is cleared, that it is never removed itself and why (Review Focus 10), the mount and the line in Node-RED's unit, the request's `pictures` key and Node-RED's answer, what an older Node-RED does, and that no flow code reads a picture. One sentence says that this folder isn't the updater's hand-over file.
  - `CLAUDE.md`: the control app's paragraph (a picture also leaves in a database download from the Sharing page, through the hand-over folder; Node-RED's container reads that folder and nothing else of the state directory); the flows' notes (the three functions and the rule that no flow code reads a picture); the role's notes (the mount and the folder).
  - `script/devpi/README.md`: the rows for `test_web.py` and `test_services.py`.
- [ ] **Step 4: The plan's public copy:** this file.
- [ ] **Step 5: Run** every off-device check and `mkdocs build --strict`. PASS.
- [ ] **Step 6: Commit** the device test, then the docs, then the plan's copy.

### Task 7: Pi plan and the PR

- [ ] **Step 1: Pi plan,** as a logged `tmdev check` on the bench unit, after `tmdev deploy <host> -- -t tm-control -t node-red-tm -t revproxy`. Frigate's detection stays off throughout; say so in the check. No item opens, extracts, or copies off a picture or a drawing.
  1. The device suite passes, with Task 4's three tests and Task 6's one among them. Node-RED's journal has a "Flows file" line that names the installed `flows.json`. `state.sqlite`'s `user_version` is still 12.
  2. The control app's journal since the deploy has the line `pictures handover: 0 folders removed`.
  3. Node-RED starts without the folder: `sudo systemctl stop node-red-tm.service`, `sudo rmdir /var/lib/tm-control/handover`, `sudo systemctl start node-red-tm.service`. It is active, and the folder is back as the code owner's, mode 700. Say in the check how long Node-RED was down.
  4. Keep two takes through the API. Download with both, location `none`, into a temporary folder on the unit. `tar tzvf` lists `reference-pictures/` with eight files and then `tmdb-no-locations.sqlite`; each picture's two JPEG sizes add up to its `bytes`; the file's name ends `-with-pictures.tar.gz`. Remove the file.
  5. Hard links: after item 4's request, `sudo stat -c '%h %i'` of a stored `clean.jpg` reads a link count of 2, and the folder's `_clean.jpg` for that picture has the same inode number. After `sudo systemctl restart tm-control.service`, `handover` is empty, the link count is 1, and the list still has both pictures.
  6. The location in the data files, read as true or false only: for a download with location `exact` (when the bench place has a location), `tar xzOf <file> <a .json member>` piped to a one-line Python that prints whether `location` is null: `False`. For `none`: `True`. No coordinate is printed or recorded.
  7. Two fetches of one link inside its ten minutes, with the session cookie: both archives list the pictures.
  8. A deleted picture: post a download with pictures and don't fetch it; `handover` holds one folder; delete one of its pictures; `handover` is empty; fetching the link answers 404 with the sentence of item 7.
  9. In both journals since the deploy, and in **Download diagnostics**: count lines that hold `handover/` followed by 32 hex, `tm-reference_`, a 16-hex picture id outside an access-log path, or a coordinate. Expect 0.
  10. Record the database's size and the seconds from the link's fetch to its first byte, for the PR text.
  11. **Manual, the maintainer's:** on a phone, on the unit's hotspot: tick the box, open the review, open and include a picture, and download. He says whether both views are large enough to see a person, and whether the archive opens on the phone.
  12. Leave the unit as it was: the test's pictures deleted, the fetched files removed.
- [ ] **Step 2: Every off-device check once more** on the final branch; `git grep` the branch and its messages for anything that must stay out of public text: device names, addresses, and any coordinate that isn't allowed.
- [ ] **Step 3: The PR's text,** the template filled in, "Closes" this PR's issue and "Part of #371".
  - Title: `data-pack PR 4: Include stored reference pictures in the database download`.
  - First body line: `Series: data-pack PR 4 of 5 · stacked on dev · next: none planned · map: #371`.
  - The release note: "The database download on the Sharing page can now carry reference pictures. Tick **Include reference pictures**, and after you press Download the device lists every stored picture. Open a picture, look at both views, and tick it to include it; nothing is included that you didn't open and tick. The archive then holds a `reference-pictures` folder beside the database, and its name ends `-with-pictures`. A picture's data file holds the place's exact location only when the copy carries exact locations. Nothing is uploaded."
  - Also: the Docs list; the screenshots; the Pi plan's results; the limits (an update in progress refuses a download with pictures until Node-RED is updated too; a download with pictures that waits more than an hour for its database copy fails and is started again; the one-hour and older-flows cases were tested off the device only); and the AI-assistance section.
  - The maintainer reads the commit messages and the PR text before any push.

## Later

- **A place's pictures without the database.** The same review and hand-over with no database copy: Node-RED would `tar` the folder alone. Asked for in the design; left out by the maintainer on 2026-11-30 because a place holds few pictures and one at a time works.
- **An approximate area in a picture's data file,** for a copy with approximate locations. It would be `format_version` 3.
- **The place's waiting line showing the time left** (`due_in`), asked for on 2026-11-29. Not part of this PR.
- **A Status check for hand-over folders that a failed timer left.** They are removed at the next start and at the next delete; nothing reports one meanwhile.
- **`tar -v` in the `exec` node.** Each member's name passes through one message on its way to the Dashboard's progress number, which keeps only the first digits. Dropping `-v` would change the progress display for every download.
