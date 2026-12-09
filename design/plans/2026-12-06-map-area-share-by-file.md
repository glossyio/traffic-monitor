# map-area PR 3b: Share by file

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Series:** map-area PR 3b of 7 planned · stacked on PR 3a (#468) · next: none planned on the device · map: #397

**Goal:** An operator whose device never uploads can still read the notice and record what they share with Traffic Monitor's server, the public map included, and then send copies of the data by file. Nothing is uploaded and no access token is needed.

**Architecture:** "By file" is a third target of the consent record, `file`, beside the maintainer's server and an operator's own. It lives only in the control app's database: `config.yml` keeps the upload off and a `sharing:` block that says nothing is shared, so Node-RED sends nothing and no flow changes. One rule (`in_force.py`, from PR 3a) says which target is in force, and the Sharing page, the Location page, the follow step, the Status check, and the download read it. A copy downloaded with a location then carries the record PR 3a added, for Traffic Monitor's server.

**Tech Stack:** Python 3.13 (FastAPI, pydantic), Vue 3 + Vuetify 3, pytest, Vitest.

**Spec:** "What it must do" below.

**Repo:** `glossyio/traffic-monitor`, branch `feature/map-area-share-by-file/459`, from PR 3a's branch while that is open, else from `origin/dev`. Issue #459.

**Status:** written 2026-12-06 against `origin/dev` `65018249`, and built 2026-12-08 on PR 3a's branch (`feature/map-area-copy-map-choices/399`, pull request #468, at `b8ab4df3`), stacked on it. The state database is at migration 15; this plan adds none (`sharing_consents.target` is free text). No flow, no tmdb migration, no installer change. The words were approved as drafted at Task 1, and the section's title "Sharing with a server" stays. Tasks 2 to 9 are built and reviewed, one commit each (Task 5 has a follow-up commit that names a target's kind in one place), and Task 10 (this one) is the docs. Task 11 is done: the Pi plan ran twice, the second time after R9's last change, with the put-back in the order R9 and R10 need (the public map unticked first, then Share data, which asks), and the pull request is #477. Open pull requests: #468 (PR 3a), #467, #466, #465, and #419; data-overhaul PR 2 (#465) edits `docs/use/sharing.md` and `DownloadCard.vue`, which this plan edits too. Issue #455 (the fallback sizes' heading) is folded into Task 7.

What each task produced:

- **Task 2:** the target `file`, `FILE_LEVEL`, and `NOTICED` in `consents.py`; the third branch of `in_force.read`; and `public_map.limit` allowing the street block for a target in `NOTICED`.
- **Task 3:** the follow step leaves by file alone while the upload is off, and ends it, with the note `UPLOAD_ON_NOTE`, when the upload is turned on in the file.
- **Task 4:** `GET`/`PUT /sharing` by file, with 409 `map_not_live`, the withdrawal of a server's choices (and of by file's when a server is saved), and `_state` reading the target and the level from `in_force.read`.
- **Task 5:** the Location page's `sharing.kind` and `map.target` by file, the place map routes by file, and the Status check's words. A follow-up commit gave a consent target's kind one function and a test of the block a deploy by file leaves.
- **Task 6:** a copy by file records `maintainer` and holds each place to its own choice.
- **Task 7:** the place's control offers every display by file, and the fallback sizes' heading is point 16's (#455).
- **Task 8:** the Sharing form by file.
- **Task 9:** the Sharing page's header, table, and download card, and the deploy review's and Location page's lines, by file.

Ten rulings were made while it was built and reviewed:

- **R1, an operator's own server in the tests.** It is `other.example.invalid`, because the test manifest's maintainer host is `tb.example.invalid`.
- **R2, the location of a by-file save.** A by-file save ignores the body's location and size, so turning by file off is never refused for a location the form sent. Only the public map ticked with Share data off is refused (422 "Turn on Share data first.").
- **R3, one source for the page's state.** `in_force.read` is the one source of the target and the level for the Sharing page's state, and the sentence in `in_force.py` that said the page still worked them out itself is gone.
- **R4, the audit row's other side.** The audit row's "after" side is read through the same rule, so a switch to or from by file also names `location`, because by file has no level of its own.
- **R5, a target's kind in one place.** A consent target's kind for the API (`maintainer`, `own`, `file`) is one function, `consents.api_kind`, with one type, `consents.TargetKind`, used by the Sharing and Location routers and their models.
- **R6, a copy's record never says `file`.** It says `maintainer` for every target the notice applies to (`NOTICED`), and it doesn't use `api_kind`.
- **R7, withdrawing by file takes all its rows at once.** No lone public map grant is left for the follow step to end with the wrong note.
- **R8, the page's reading of "sharing".** The Sharing page treats a device as sharing when the upload is on or by file is in force (`enabled || target === 'file'`), so the header, the table, and the form read it the same way. The UI's `limitFor` takes its target type from the generated schema.
- **R9, turning by file off asks first.** Turning by file off leaves Traffic Monitor's server in force, so the save clears every place's choice for the public map itself (the places' displays are kept only when chosen both for the save's own target and for the one in force once the rows are written, so choosing by file with Share data off, from a server, still clears that server's choices as any change of server does), and its answer starts the place in use from the default. The form asks first when the map is on or any place holds a choice for by file, shown or not and also while the map is withdrawn or no longer live (`GET /sharing`'s `map_places.stored`), in its own words (point 14). Share data unticked for a server keeps the places' choices, as before.
- **R10, a device that is no longer live refuses only a grant.** By file with Share data on while the map isn't live is 409 `map_not_live`, "Sharing by file isn't offered until the public map is live.", only when Share data isn't granted for `file` once the file has been followed; the check is made after the follow step for that reason. A save that keeps by file is taken with the public map unticked, so its map can be withdrawn on its own, as a server's can; with the map ticked it is 409 `map_not_live`, "The public map isn't live yet." The device test that sends a by-file save to a unit that isn't live skips on a unit where by file is in force.

**Size:** 2,000 to 2,600 changed lines, a bit over half of them tests; about a third is the UI. No migration and no new route. What it adds to keep up: a third value of `target` everywhere the API names one, one more branch in the rule that says what is in force, and the form's by-file state.

**Decisions.**

1. *(The maintainer's.)* By file is its own consent target, `file`, with its own `share_data` and `public_map` rows under the notice's version and no `location` row: each copy chooses its own location. Nothing of it is written to `config.yml`.
2. *(The maintainer's.)* One way of sharing at a time. By file means the upload is off. A by-file save withdraws the choices recorded for a server; a save for a server, or the upload turned on in the file, withdraws by file's. A hand edit can end by file and can never grant it.
3. *(The maintainer's.)* Switching between a server and by file clears every place's map choice, as any change of server does, behind the same question.
4. *(The maintainer's.)* By file is offered only once the public map is live. Until then the form doesn't show it and the API refuses to grant it; a device where it is already in force can keep it with the map unticked (R10).
5. *(The maintainer's.)* By file, a place may take any display, the street block included, because no server level limits it. Each copy holds the list to its own choice (PR 3a). "The street block is chosen while the device is at the place" stays as it is.
6. *(The maintainer's.)* The notice's words about sharing by file, and how a copy is sent, come with the notice's next version when the map goes live. This PR changes no word of `NOTICE.md`.
7. *(The maintainer's.)* Issue #455 is done here (Task 7): it is three files of wording in the control this PR rewords for by file, this PR has the stop where the maintainer reads the words, and the control is out of sight until the map is live, so nothing is gained by a pull request of its own. Issue #436 (the area drawn on the real map) stays out.
8. The API says `"file"` as a third value of `target` in `SharingState`, `SharingIn`, `MapState`, and `SharingSummary`. `SharingState.enabled` keeps its meaning (the upload is on), so it is false by file. In a save, `target: "file"` with `enabled: true` grants by file.
9. A by-file save writes the upload off with the maintainer's host, https, and no port, as choosing Traffic Monitor's server does.
10. In a copy, the record's `target` is `maintainer`: by file is a way of sharing with that server.
11. The installer's `-f` doesn't end by file: `-f` rewrites `config.yml`, and by file isn't in it. The docs say so.
12. First run is unchanged. Its form shows only once a token is set, and by file is chosen on the Sharing page.
13. `GET /sharing/preview` is unchanged, and the form doesn't ask it by file.
14. By file with Share data unticked is "not sharing": the save withdraws by file, and the page then shows Traffic Monitor's server with sharing off.
15. By file can always be turned off, also on a device where the map is no longer live.

## What it must do

The words in quotes are final: the maintainer approved them as drafted at Task 1, and the section's title "Sharing with a server" stays.

1. **A third choice.** The Sharing form's "Server" group has a third choice, "I send my data by file", shown while the public map is live, and also whenever by file is in force. Under it, when chosen: "Nothing is uploaded, and no access token is needed. You download a copy of your data and send it yourself. Each copy carries the location you choose when you download it."
2. **In force.** By file is in force while the upload is off in `config.yml` and Share data is granted for the target `file`.
3. **A by-file save** (`PUT /sharing` with `target: "file"`, `enabled: true`):
   - needs the map to be live to grant by file: otherwise 409 `map_not_live`, "Sharing by file isn't offered until the public map is live.", before "The public map isn't live yet." and the notice's 422; a save that keeps by file in force while the map isn't live is taken with the public map unticked (it withdraws `public_map` and leaves Share data), and is 409 `map_not_live`, "The public map isn't live yet.", with it ticked (R10);
   - needs no access token;
   - needs the current notice version as a save for Traffic Monitor's server does (turning Share data on, turning the map on, or switching to by file), and records its rows under the notice's version;
   - writes `config.yml` with the upload off, the maintainer's host, https, no port, and a `sharing:` block that says nothing is shared;
   - withdraws every choice recorded for a server, records `share_data` granted for `file`, and `public_map` granted or withdrawn as asked;
   - records no `location` row, and ignores the body's `host`, `protocol`, `port`, `location`, and `size`.
4. **Turning it off.** `target: "file"` with `enabled: false` withdraws by file's rows; `public_map: true` beside it is 422 "Turn on Share data first." It is accepted whether or not the map is live.
5. **A save for a server** withdraws by file's rows, as it withdraws another server's.
6. **The file can end it.** With the upload turned on in `config.yml` by hand, the next follow withdraws by file's rows (the note: "the upload was turned on in config.yml") and clears the places' map choices, and the upload is then the share found on, as today. Nothing in `config.yml` can grant by file.
7. **What `GET /sharing` answers by file:** `target: "file"`, `enabled: false`, `share_data` and `public_map` from `file`'s rows, `location.recorded: false`, `notice_current` by the notice rule, `map_places` and `map_place` for the map by file. A viewer sees `target: "file"` and never an own server's host.
8. **Nothing is sent.** The `sharing:` block by file is the block of a device that shares nothing: no area, no `public_map`, no `public_places`, no notice version. No flow changes.
9. **The public map by file.** The map is on when Share data and the public map are both granted for `file`. A place may take any display. The places' choices are stored for `file` (`public_map_target`), and cleared when the target in force changes.
10. **A save that changes other places** asks first as today (409 `places_change`), judged against what by file lists.
11. **A copy by file** (PR 3a's record): `sharing_consent.target` is `maintainer`; the places are held to the copy's own choice and nothing else, so an exact copy lists a street-block place as `block` and an approximate copy leaves it out.
12. **The Location page and a deploy.** `GET /surveys` answers `sharing.kind: "file"` and `map.target: "file"` with the limit `exact` at size 1. A deploy's `map`, `PUT /surveys/{id}/map`, and `GET /surveys/{id}/map/preview` work by file; the preview answers as for Traffic Monitor's server over https.
13. **The Status page.** The Sharing check says "Sharing by file. Nothing is uploaded.", with " The public map is on." after it when it is, and warns as it does for Traffic Monitor's server when the notice has changed since by file was granted.
14. **The form by file:**
    - no token section, and Share data is never greyed for a missing token;
    - the Share data box says: "The data in each copy you send: counts, speeds, radar and air-quality readings, and system health. Nothing is uploaded.";
    - in place of the location control, under the heading "Location": "Each copy carries the location you choose when you download it.";
    - the public map box and the place in use's control as for Traffic Monitor's server, the street block offered; the box's sentence gains "A copy lists them no more exactly than its own location.";
    - a place that isn't shown says: "This place isn't on the public map. A copy you send still carries the location you choose for it.";
    - the notice section, with its box, as for Traffic Monitor's server;
    - a change to or from by file asks "Change the server?" when a choice would be lost, with today's text;
    - turning by file off (Share data unticked) clears every place's choice for the map in the same save, and asks first when the map is on or any place holds a choice for by file, also while the map isn't live: "Turn off sharing by file?", "Turning it off clears each place's choice for the public map. A street block can be chosen again only while the device is at the place.", and the button "Turn it off" (R9).
15. **The rest of the page by file:**
    - the section's header line: "Traffic Monitor's server, by file · Nothing is uploaded · Sharing data";
    - the table's server row is named "Traffic Monitor's server, by file" and says "Each copy carries the location you choose for it"; its map row counts as it does for a server;
    - the download card has the line "You share by file. Download a copy here and send it yourself.";
    - the deploy review's sharing line: "By file: nothing is uploaded, and each copy you send carries the location you choose for it."; the Location page's summary says "By file".
16. **The fallback sizes' heading** (#455): the heading above the street block's sizes becomes "Until the block is ready, or if it can't be found, show a circle this size:".
17. **The installer's `-f`** leaves by file in force; the docs say so and say how to turn it off.
18. **The audit.** `sharing.update` names `target` and `enabled` as it does for a change of server. No new action, and never a host.

## Where the code stands that this plan touches

- `tm-control/backend/tm_control/modules/sharing/consents.py`: `MAINTAINER`, `OWN_SERVER`, `PRE_CONSENT`, `Level`, `DATABASE_LEVEL`, `exactness`, `target_key`; `Consents.latest/granted/level/record/targets/withdraw_all`.
- `tm-control/backend/tm_control/modules/sharing/in_force.py` (PR 3a): `InForce(target, sharing, level, map_on, notice_version)` and `read(consents, upload, maintainer_host)`.
- `tm-control/backend/tm_control/modules/sharing/follow.py`: `run` (rule 1 withdraws the host's target while the upload is off; rule 3's loop withdraws every other target and calls `shown.forget_other(app_state.state, target)`); `apply` and `wanted_block` (a "nothing shared" block is `wanted_block(target, host, None, None, config.deployment(), False)`).
- `tm-control/backend/tm_control/modules/sharing/router.py`: `SharingState`, `SharingIn`, `_kind`, `_notice_current`, `_state`, `_settings`, `_server_for`, `_check`, `_check_notice`, `_record`, `_plan_places`, `save_sharing`.
- `tm-control/backend/tm_control/modules/sharing/public_map.py`: `limit` allows `exact` only for `MAINTAINER`; `forget_other(state, target)`, `store(state, target, displays)`, `chosen_for(state)`.
- `tm-control/backend/tm_control/modules/location/router.py`: `_map_context`, `_MapView.state` and `MapState.target`, `SharingSummary` and `_sharing_summary`, the place preview's `https`.
- `tm-control/backend/tm_control/modules/apps/contracts.py`: `sharing(context)`, `SHARING_WORDS`, `_notice_warning`.
- `tm-control/backend/tm_control/modules/sharing/download.py` (PR 3a): `map_part`'s `consent.target`.
- `tm-control/ui/src/modules/sharing/`: `SharingForm.vue` (`type Target`, `load`, `saved`, `serverChanged`, `shareDataReason`, `mapReason`, `noticeNeeded`, `noticeOffered`, `limit`, `ask`, `save`), `SharingPage.vue` (`serverLine`), `WhoSees.vue` (`server`, `map`), `DownloadCard.vue`, `words.ts` (`SERVER_NAMES`).
- `tm-control/ui/src/modules/location/`: `placeMap.ts` (`limitFor`), `PlaceMapChoice.vue` (`NONE_NOTE`, `FALLBACK`), `DeployReview.vue` (`sharingWords`), `LocationPage.vue` (`SHARING_WORDS`).

## Global Constraints

- Names, codes, and words are the ones in "What it must do". The words in quotes are final.
- By file writes nothing to `config.yml` but the upload off and a block that says nothing is shared. No flow, no `upload-lists.json`, and no installer file changes in this PR.
- `sharing_consents` rows are never edited or deleted. No migration is added.
- `NOTICE.md` isn't edited.
- No coordinate, area, host, or notice version in a log line, an audit row, or an error message.
- No coordinate in a fixture, commit, PR text, or screenshot other than the docs' example `45.52252, -122.69120`, the fixtures' `45.0, -122.0`, and the square's fixed cases. Hosts in tests are `tb.example.invalid`, `other.example.invalid`, and the maintainer's public one.
- `public_map_live` stays false as installed; no installer option turns it on.
- CI and the devices run Python 3.13; the dev venv is 3.14. Run the backend suite once under 3.13 or older before a hand-off.
- A model or route change regenerates `tm-control/ui/src/api/openapi.json` and `schema.d.ts` in the same commit (`python -m tm_control dump-openapi`, then `npm run api:generate`), and `tm-control/ui/tests/fake-api.ts` follows.
- `placeMap.ts`'s `limitFor` and `held` stay case for case with `test_public_map.py`'s tables.
- UI work follows `tm-control/ui/README.md`: conventional Vuetify, 44 px targets, sentence case, no toasts. UI tasks are written test-first.
- The fields `GET /sharing` and `GET /surveys` answer are added to, never renamed: a page left open across an update still reads them.
- Services are judged by state, exit status, and API answers, never by a log's text.
- Plate Recognizer is the exception: nothing here pins, changes, or benches it.
- Frigate's detection, snapshots, and recording stay off on every dev Pi. A bench unit with a placeholder token is never pointed at Traffic Monitor's server with the upload on.
- Commits end with the repo's trailer block (`Assisted-by`, `AI-Model`, `AI-Effort`, `AI-Role`), never `Co-Authored-By`.
- Docs follow "Writing docs" in `docs/development/contributing.md`.
- Before each commit: `python -m pytest script/tests tm-control/backend/tests`; for a UI change, the UI build and Vitest in the pinned Node image; for a docs change, `mkdocs build --strict`.

## Review Focus

1. **By file must send nothing.** After a by-file save from a device that was uploading, the file must be the file of a device that shares nothing, and stay so through every follow, a deploy, and a place's map change. `test_by_file_leaves_the_file_as_not_sharing` (Task 4), `test_by_file_lists_no_place_in_the_block` (Task 3), `test_a_deploy_by_file_writes_no_place_into_the_block` (Task 5), and Task 11's item 7 on a device.
2. **Two ways at once.** No sequence of saves and hand edits may leave a server's choices and by file's both granted. `test_by_file_withdraws_the_servers_choices`, `test_saving_a_server_withdraws_by_file` (Task 4), `test_turning_the_upload_on_by_hand_ends_by_file` (Task 3).
3. **Map choices that outlive their target.** A street block chosen by file must not survive a switch to a server that can't take it, and a server's choices must not reappear by file. `test_switching_to_or_from_by_file_clears_the_places_choices` (Task 4), and the follow test above.
4. **A device that stops being live while by file is in force** (a manifest rewritten by the installer). The page must still show by file and let it be turned off; a copy must carry no record. `test_by_file_can_be_turned_off_while_the_map_is_not_live` (Task 4), the form's `shows by file when it is in force though the map is not live` (Task 8).
5. **An approximate copy by file.** By file has no server level, so the copy's own choice is the only hold: an approximate copy must drop a street-block place and widen a smaller area. `test_a_by_file_copy_is_held_to_its_own_choice` (Task 6).

---

### Task 1: The words and the sketch

**Files:** none (this plan's "What it must do").

- [ ] **Step 1: Stop for the maintainer.** Show, in one message: every quoted draft in points 1, 3, 6, 13, 14, 15, and 16; the docs section's opening sentences from Task 10's Step 2; and this sketch of the form by file:

```text
Server
  ( ) Traffic Monitor's server (<host>)
  ( ) Your own ThingsBoard server
  (•) I send my data by file
      Nothing is uploaded, and no access token is needed. You download a copy of
      your data and send it yourself. Each copy carries the location you choose
      when you download it.

What this device shares
  [x] Share data
      The data in each copy you send: counts, speeds, radar and air-quality
      readings, and system health. Nothing is uploaded.
  Location
      Each copy carries the location you choose when you download it.
  [x] Show this device on the public map
      Each place you choose, as an approximate location or as its street block.
      You choose them on the Location page. A copy lists them no more exactly
      than its own location.
      <the place in use's control>

The notice
  Read the sharing notice (version …)      [ ] I've read the notice
                                                                   [ Save ]
```

  Ask two things beside the words: whether the section's title "Sharing with a server" stays, and whether #455's heading is the one in point 16. Nothing is built before the answer.
- [ ] **Step 2: Write the answer into "What it must do"** in the build's ledger, and use those words in every later task.

### Task 2: The target `file`, and what is in force

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/consents.py`
- Modify: `tm-control/backend/tm_control/modules/sharing/in_force.py`
- Modify: `tm-control/backend/tm_control/modules/sharing/public_map.py` (`limit`)
- Test: `tm-control/backend/tests/test_sharing_in_force.py`, `tm-control/backend/tests/test_public_map.py`, `tm-control/backend/tests/test_sharing_consents.py`

**Interfaces:**
- Produces, in `consents.py`:

```python
FILE = "file"                      # the target of sharing by file: no upload, each copy chooses its own location
FILE_LEVEL = Level("exact", None)  # what a place's map choice is held to by file: nothing but the copy's own choice
NOTICED = (MAINTAINER, FILE)       # the targets the maintainer's notice applies to
```

- Produces, in `in_force.read`: while `not upload.enabled` and `consents.granted(FILE, "share_data")`, the answer is `InForce(FILE, True, FILE_LEVEL, consents.granted(FILE, "public_map"), <that Share data grant's notice version>)`, whatever host the upload names, with or without one. Every other case is PR 3a's.
- Produces, in `public_map.limit`: the exact level allows `MapDisplay("exact", 1)` for a target in `NOTICED`, and `MapDisplay("area", 1)` for any other. Nothing else in the module changes.

- [ ] **Step 1: Write the failing tests.**
  - `test_sharing_in_force.py::test_by_file_is_in_force_while_the_upload_is_off`: Share data granted for `file`, the upload off: `InForce("file", True, Level("exact", None), False, "2026-12")`; with the map granted, `map_on` is true.
  - `test_by_file_is_not_in_force_with_the_upload_on`: the same rows, the upload on to the maintainer's host: the target is `"maintainer"`.
  - `test_by_file_needs_no_host`: the upload off with an empty host and by file granted: the target is `"file"`.
  - `test_a_withdrawn_by_file_reads_as_the_uploads_server`: by file granted then withdrawn, the upload off: the target is the host's and `sharing` is false.
  - `test_public_map.py`: add to `test_the_limit_for_each_level`'s table `(Level("exact", None), "file", MapDisplay("exact", 1))`, `(Level("approximate", 4), "file", MapDisplay("area", 4))`, `(Level("none", None), "file", None)`; and to `test_held_makes_a_choice_no_finer_than_the_level`'s, a street block held by file at the exact level stays, and at approximate size 4 turns off.
  - `test_sharing_consents.py::test_an_own_server_named_file_is_not_the_file_target`: `target_key("file", MAINTAINER_HOST) == "own:file"`.
- [ ] **Step 2: Run them.** `python -m pytest tm-control/backend/tests/test_sharing_in_force.py tm-control/backend/tests/test_public_map.py tm-control/backend/tests/test_sharing_consents.py -q`. Expected: the new cases fail.
- [ ] **Step 3: Write the three constants, the branch in `read`, and `limit`'s rule.** `consents.py`'s docstring names the third target.
- [ ] **Step 4: Run** `python -m pytest tm-control/backend/tests -q`. Expected: pass.
- [ ] **Step 5: Commit.** "Add sharing by file as a consent target and say when it is in force".

### Task 3: The follow step leaves by file alone, and ends it with the upload (tricky)

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/follow.py` (`run`, the module's docstring)
- Test: `tm-control/backend/tests/test_sharing_follow.py`

**Interfaces:**
- Consumes: `FILE`, `in_force.read` (Task 2).
- Produces: `UPLOAD_ON_NOTE = "the upload was turned on in config.yml"`. In `run`, with `found = in_force.read(...)` read before any row is written:
  - rule 3's loop withdraws each target other than the host's and other than `found.target`; `file`, when it is withdrawn there, is withdrawn with `UPLOAD_ON_NOTE`, any other with `CHANGED_NOTE`;
  - the places' choices are cleared for `found.target` (`shown.forget_other(app_state.state, found.target)`);
  - rules 1, 2, and 4 and `apply` are unchanged: they read the host's target.

- [ ] **Step 1: Write the failing tests,** with the file's helpers (`unit`, `edit`, `turn_on`, `block`, `rows`, `grant`, `place`, `show`):
  - `test_by_file_stays_while_the_upload_is_off`: `grant(unit, "share_data", "public_map", target="file")`, a place shown as its street block for `file`; `follow.run` twice: no new row, the display is still there, and `public_map.chosen_for` is `"file"`.
  - `test_by_file_lists_no_place_in_the_block`: the same; a file with a block has `public_map` false, `public_places` empty, no area, and no notice version after the run; a file with no block still has none.
  - `test_turning_the_upload_on_by_hand_ends_by_file`: then `turn_on(unit)` and run: `file`'s rows are withdrawn with `UPLOAD_ON_NOTE`, the display is cleared, the host's target has the pre-consent Share data row, and the review flag is set.
  - `test_by_file_survives_a_reset_file`: by file in force; the file replaced by one with the upload off and no `sharing:` block (what `-f` leaves): the run withdraws nothing and writes no block.
  - `test_a_hand_edit_cannot_grant_by_file`: a block edited to `target: file` with `public_map: true`, the upload off, no row: after the run no row exists for `file`, and the block is the "nothing shared" one.
  - `test_another_servers_rows_are_still_withdrawn_by_file`: by file in force and an old grant for `own:other.example.invalid`: the run withdraws the own server's with `CHANGED_NOTE` and leaves `file`'s.
- [ ] **Step 2: Run them.** `python -m pytest tm-control/backend/tests/test_sharing_follow.py -q`. Expected: the new tests fail (by file is withdrawn as "another server").
- [ ] **Step 3: Change `run`** as the Interfaces say, and add a paragraph on by file to the module's docstring: where it lives, that the block never shows it, and how the file ends it.
- [ ] **Step 4: Run** `python -m pytest tm-control/backend/tests -q`. Expected: pass.
- [ ] **Step 5: Commit.** "Keep sharing by file through the follow step, and end it when the upload is turned on".

### Task 4: Saving and reading by file (tricky)

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/router.py`
- Modify: `tm-control/ui/src/api/openapi.json`, `tm-control/ui/src/api/schema.d.ts`, `tm-control/ui/tests/fake-api.ts`
- Test: `tm-control/backend/tests/test_api_sharing.py`

**Interfaces:**
- Consumes: `FILE`, `FILE_LEVEL`, `NOTICED`, `in_force.read` (Task 2); `follow.wanted_block`.
- Produces:
  - `SharingState.target: Literal["maintainer", "own", "file"] | None` and `SharingIn.target: Literal["maintainer", "own", "file"]`; `_kind(FILE) == "file"`.
  - `_server_for` answers `(FILE, maintainer_host, "https", None)` for `target: "file"`.
  - `_check`: by file, no token is asked for; `enabled` true while the map isn't live is 409 `map_not_live` with point 3's message; `public_map` true with `enabled` false stays the 422.
  - The notice rule (`_notice_current`, `_check_notice`, the rows' version, `regrant`) treats a target in `NOTICED` as it treats the maintainer's; by file there is no level, so "a more exact level" is never true.
  - `save_sharing` by file: the file gets `config.set_upload(False, host, protocol, port)` and `follow.wanted_block(MAINTAINER, host, None, None, config.deployment(), False)`; `_record` runs for `FILE` with no level and none in force; the places are planned and stored for `FILE` at `FILE_LEVEL`, and no list goes into the block.
  - `_plan_places(app_state, body, target, level, old: InForce)`: "listed now" is `public_map.entries(surveys, old.level, old.target).places` while `old.map_on`, in place of the `upload` and `old_target` it took.
  - `_state` reads `found = in_force.read(...)`: `target=_kind(found.target)`, the consents and the map facts from `found.target` and `found.level`, `enabled=upload.enabled`, and `host` shown to a viewer only when the upload's own host is the maintainer's.
  - The audit's "before" counts by file in force as sharing: `enabled` is `upload.enabled or old.target == FILE`.

- [ ] **Step 1: Write the failing tests,** with the file's helpers (`admin`, `viewer_login`, `notice`, `set_token`, `body`, `put`, `get`, `rows`, `file_data`, `error`, `map_live`, `place`, `displays`, `listed`, `map_on`) and a new `by_file(client, **changes)` that sets the map live and saves `target="file"` with the notice read:
  - `test_by_file_is_refused_while_the_map_is_not_live`: 409 `map_not_live`; no row, the file unchanged.
  - `test_by_file_needs_no_token_and_turns_the_upload_off`: no token set; 200; the file's `thingsboard.enabled` is false and its host is the maintainer's.
  - `test_by_file_records_its_own_rows_and_no_location`: the rows for `file` are Share data granted under the notice's version, and no `location` row for any target is granted.
  - `test_by_file_needs_the_notice`: without `notice_version`, 422 on `notice_version`; turning the map on later under a changed notice needs it again; a save that keeps everything doesn't.
  - `test_by_file_leaves_the_file_as_not_sharing`: from sharing the exact location with the map on and a place listed, a by-file save leaves a `sharing:` block equal to `follow.wanted_block(MAINTAINER, MAINTAINER_HOST, None, None, <the file's place>, False)`, and a `GET /sharing` after it writes nothing.
  - `test_by_file_withdraws_the_servers_choices`: after it, nothing is granted for `maintainer`.
  - `test_saving_a_server_withdraws_by_file`: by file, then a save for the maintainer's server (token set): nothing is granted for `file`; the same for an own server.
  - `test_switching_to_or_from_by_file_clears_the_places_choices`: a place shown for the server; a by-file save clears it and `chosen_for` is `"file"` only once a display is stored; the reverse the same.
  - `test_the_state_says_file_while_by_file_is_in_force`: `target == "file"`, `enabled is False`, `share_data.granted`, `location.recorded is False`, `notice_current is True`, `server.state == "off"`.
  - `test_by_file_with_share_data_off_is_not_sharing`: `target="file", enabled=False`: `file`'s rows withdrawn; the state then says `target == "maintainer"` and `enabled is False`.
  - `test_by_file_can_be_turned_off_while_the_map_is_not_live`: by file in force, then `map_live(client, False)`: the state still says `"file"`; `enabled=False` is accepted; `enabled=True` is 409.
  - `test_the_map_by_file_takes_the_street_block`: `public_map=True` with `place_map` `exact` for the place in use: stored; `map_place.display == "exact"`; `listed(client)` is empty.
  - `test_a_by_file_save_asks_before_other_places_change`: the map turned off and on again by file with a place chosen before: 409 `places_change` with `shown: 1`, then 200 with `confirm_places`.
  - `test_a_viewer_sees_by_file_and_no_host_of_an_own_server`: by file in force over a file whose host was hand-edited to `tb.example.invalid` with the upload off: the viewer's `target` is `"file"` and `host` is `None`.
  - `test_the_audit_row_names_the_change_to_by_file`: `sharing.update`'s detail names `target` and never a host; from an upload that was on it doesn't name `enabled`.
  - `test_by_file_ignores_a_host_and_a_location_in_the_body`.
- [ ] **Step 2: Run them.** `python -m pytest tm-control/backend/tests/test_api_sharing.py -q`. Expected: the new tests fail (422 on `target`).
- [ ] **Step 3: Change the models and the save path** as the Interfaces say. Keep the order the route has: follow, judge everything, the file, the rows, the displays.
- [ ] **Step 4: Change `_state`.**
- [ ] **Step 5: Regenerate the API files;** `fake-api.ts` gains `SHARING_BY_FILE` (a `SharingState` with `target: 'file'`, `enabled: false`, Share data and the map granted, the map live) for the UI tasks.
- [ ] **Step 6: Run** `python -m pytest script/tests tm-control/backend/tests -q`, the backend once under Python 3.12, and the UI build and Vitest. Expected: pass.
- [ ] **Step 7: Commit.** "Save and read sharing by file on the Sharing page's API".

### Task 5: The places, a deploy, and the Status check by file

**Files:**
- Modify: `tm-control/backend/tm_control/modules/location/router.py`
- Modify: `tm-control/backend/tm_control/modules/apps/contracts.py`
- Modify: `tm-control/ui/src/api/openapi.json`, `tm-control/ui/src/api/schema.d.ts`, `tm-control/ui/tests/fake-api.ts`
- Test: `tm-control/backend/tests/test_api_surveys.py`, `tm-control/backend/tests/test_contract_checks.py`

**Interfaces:**
- Consumes: `FILE`, `in_force.read`; `_map_context` already answers `(found.target, found.level, found.map_on)` (PR 3a), so it answers `("file", FILE_LEVEL, …)` by file with no change.
- Produces:
  - `MapState.target: Literal["maintainer", "own", "file"] | None`; `_MapView.state` says `"file"` for `FILE`.
  - `SharingSummary.kind: Literal["none", "no_location", "approximate", "exact", "file"]` and `.target` with `"file"`; `_sharing_summary` answers `SharingSummary(kind="file", target="file", size=None)` while by file is in force.
  - The place preview (`GET /surveys/{id}/map/preview`) uses `https = True` by file.
  - `contracts.sharing`: by file in force, the detail is point 13's, and `_notice_warning` warns with `SHARING_NOTICE` when `file`'s Share data grant isn't under the current notice.

- [ ] **Step 1: Write the failing tests.**
  - `test_api_surveys.py::test_the_places_say_by_file`: `sharing == {"kind": "file", "target": "file", "size": None}`; `map.target == "file"`, `map.on` by the grants, `map.limit == {"display": "exact", "size": 1}`.
  - `test_a_deploy_by_file_stores_the_street_block`: a deploy with `map` `exact`: stored for the place.
  - `test_a_deploy_by_file_writes_no_place_into_the_block`: after it, and after `PUT /surveys/{id}/map` for a used place, the file's `sharing:` block lists no place and the upload is off.
  - `test_the_place_preview_by_file_answers_as_over_https`: with the file's protocol hand-set to `http`, the preview of an `exact` choice still lists the place.
  - `test_the_map_is_off_by_file_without_its_grant`: `PUT /surveys/{id}/map` is 409 `map_off` while by file has no public map grant.
  - `test_contract_checks.py::test_the_sharing_check_says_by_file`, `test_the_sharing_check_says_the_map_is_on_by_file`, and `test_by_file_under_an_older_notice_warns`.
- [ ] **Step 2: Run them.** Expected: fail.
- [ ] **Step 3: Write it.** Regenerate the API files; `fake-api.ts` gains a `PlacesState` by file (`MAP_BY_FILE`).
- [ ] **Step 4: Run** `python -m pytest script/tests tm-control/backend/tests -q` and the UI build and Vitest. Expected: pass.
- [ ] **Step 5: Commit.** "Show sharing by file on the Location page's API and in the Status check".

### Task 6: A copy by file

**Files:**
- Modify: `tm-control/backend/tm_control/modules/sharing/download.py` (`map_part`)
- Test: `tm-control/backend/tests/test_api_sharing_download.py`

**Interfaces:**
- Consumes: `map_part(surveys, location, size, found, live)` (PR 3a), `FILE`, `NOTICED`.
- Produces: `consent.target` is `"maintainer"` for a target in `NOTICED`, `"own"` for any other. Nothing else changes: by file `found.level` is `FILE_LEVEL`, so the coarser level is the copy's own.

- [ ] **Step 1: Write the failing tests,** with a `by_file(client, **changes)` helper as Task 4's:
  - `test_a_by_file_copy_says_traffic_monitors_server`: `consent == {"target": "maintainer", "location": "exact", "public_map": True, "notice_version": <the notice's>}`, and `"file"` is nowhere in the part.
  - `test_a_by_file_copy_is_held_to_its_own_choice` (a table): a street-block place in an exact copy is `block`; in an approximate copy at size 4 it is absent; an area of size 1 in an approximate copy at size 4 has the size-4 `radius_m`; in an exact copy, the size-1 `radius_m`.
  - `test_the_facts_say_a_by_file_copy_carries_the_map_choices`: `map_choices` is true by file on a live device, and false once the manifest says the map isn't live.
  - `test_a_by_file_download_is_audited_as_any_other`: the detail is `exact places=1 map_places=1`.
- [ ] **Step 2: Run them.** Expected: the first fails (`own`).
- [ ] **Step 3: Change the one expression.**
- [ ] **Step 4: Run** `python -m pytest tm-control/backend/tests/test_api_sharing_download.py -q`. Expected: pass.
- [ ] **Step 5: Commit.** "Carry the by-file record in a downloaded copy".

### Task 7: The rule and the place's control in the UI

**Files:**
- Modify: `tm-control/ui/src/modules/location/placeMap.ts`, `tm-control/ui/src/modules/location/PlaceMapChoice.vue`
- Test: `tm-control/ui/tests/place-map.spec.ts`, `tm-control/ui/tests/place-map-choice.spec.ts`

**Interfaces:**
- Consumes: `MapState['target']` with `'file'` (Task 5).
- Produces: `limitFor(server: Choice, target: 'maintainer' | 'own' | 'file' | null): MapLimit`, with `file` judged as `maintainer`; `PlaceMapChoice`'s not-shown note is point 14's by file (`target === 'file'`), and `FALLBACK` is point 16's.

- [ ] **Step 1: Write the failing tests.**
  - `place-map.spec.ts`: the three rows Task 2 added to the backend's limit table, in `limitFor`'s table; `held` for a street block under by file's limit.
  - `place-map-choice.spec.ts`: `says what a copy carries when a place is not shown by file`; `offers the street block by file`; `heads the fallback sizes with what they are for` (point 16's words, and the old heading is gone).
- [ ] **Step 2: Run them** in the pinned Node image: `npm test -- place-map`. Expected: fail.
- [ ] **Step 3: Write it.** The component's opening comment names `file` beside `own`.
- [ ] **Step 4: Run the UI build and Vitest.** Expected: pass.
- [ ] **Step 5: Commit.** "Offer the street block by file, and say what the fallback sizes are for".

### Task 8: The Sharing form by file (tricky)

**Files:**
- Modify: `tm-control/ui/src/modules/sharing/SharingForm.vue`
- Test: `tm-control/ui/tests/sharing-form.spec.ts`

**Interfaces:**
- Consumes: `SharingState` with `target: 'file'`, `SHARING_BY_FILE`, `SHARING_LIVE` (fake-api); `limitFor` (Task 7); `PlaceMapChoice`.
- Produces: point 14, and this state: `type Target = 'maintainer' | 'own' | 'file'`; the form reads a state as sharing when `state.enabled || state.target === 'file'`; by file the body is `{target: 'file', host: null, protocol: 'https', port: null, enabled, location, size, public_map, notice_version, confirm_places, place_map?}` with `location` and `size` left at the device's default.

- [ ] **Step 1: Write the failing tests.**
  - `offers by file only while the public map is live`: no third radio with `SHARING_STATE`; one with `SHARING_LIVE`.
  - `shows by file when it is in force though the map is not live`: `SHARING_BY_FILE` with `public_map_live: false` shows the radio, chosen.
  - `does not offer by file in first run`.
  - `loads a by-file state with Share data and the map ticked`.
  - `by file shows no token section and never asks for a token`: with `token.set` false, Share data can be ticked.
  - `by file shows a line in place of the location control`: the heading "Location", point 14's sentence, no "Location the server receives", and no request to `/api/v1/sharing/preview`.
  - `by file offers the street block for the place in use`: the control's exact choice isn't greyed.
  - `by file sends target file and no host`: the PUT body.
  - `by file needs the notice read before it is turned on`: Save is disabled until the box is ticked; `notice_version` is sent.
  - `a by-file state that only keeps its choices needs no notice`.
  - `asks before changing to by file when a choice would be lost`, and `asks before changing from by file`: the "Change the server?" dialog; Cancel sends nothing.
  - `unticking Share data by file unticks the map`.
  - `says the refusal when by file is not offered` (a 409 `map_not_live` shows the API's message).
- [ ] **Step 2: Run them** in the pinned Node image: `npm test -- sharing-form`. Expected: fail.
- [ ] **Step 3: Write it.** Keep the form's sections and order; by file changes what each section shows, and adds no section. The component's opening comment gains a paragraph on by file.
- [ ] **Step 4: Run the UI build and Vitest,** and look at the form in fake mode with `TM_CONTROL_FAKE_MAP_LIVE=1` at 375 px. Expected: pass; nothing wider than the screen.
- [ ] **Step 5: Commit.** "Add sharing by file to the Sharing form".

### Task 9: The rest of the pages by file

**Files:**
- Modify: `tm-control/ui/src/modules/sharing/SharingPage.vue`, `WhoSees.vue`, `DownloadCard.vue`, `words.ts`
- Modify: `tm-control/ui/src/modules/location/DeployReview.vue`, `LocationPage.vue`
- Modify: `tm-control/ui/README.md`
- Test: `tm-control/ui/tests/sharing-page.spec.ts`, `who-sees.spec.ts`, `download-card.spec.ts`, `deploy-review.spec.ts`, `location-page.spec.ts`

**Interfaces:**
- Consumes: `SHARING_BY_FILE`, `MAP_BY_FILE` (fake-api).
- Produces: `SERVER_NAMES.file`; `DownloadCard` gains the prop `byFile?: boolean`, which `SharingPage` sets from `state.target === 'file'`; point 15's words.

- [ ] **Step 1: Write the failing tests.**
  - `sharing-page.spec.ts`: `heads the section with by file and no upload status`; `starts no wait for a first upload after a by-file save`.
  - `who-sees.spec.ts`: `names the by-file row and says each copy chooses`; `counts the places shown by file`; `says not shown by file with the map off`.
  - `download-card.spec.ts`: `says where a by-file copy goes`; `says nothing about by file otherwise`.
  - `deploy-review.spec.ts`: `says sharing is by file`, and the block "On the public map" offers the street block.
  - `location-page.spec.ts`: `says By file in the summary`.
- [ ] **Step 2: Run them.** Expected: fail.
- [ ] **Step 3: Write it.** The UI README's paragraphs on the Sharing page and the place control gain by file.
- [ ] **Step 4: Run the UI build and Vitest.** Expected: pass.
- [ ] **Step 5: Commit.** "Say sharing by file on the Sharing and Location pages".

### Task 10: Docs, device tests, and the plan's public copy

**Files:**
- Modify: `docs/use/sharing.md`, `docs/use/location.md`, `docs/use/device-health.md`, `docs/development/tm-control.md`, `CLAUDE.md`, `design/specs/2026-10-26-location-privacy-design.md`
- Modify: `script/devpi/tests/test_web.py`
- Create: `design/plans/2026-12-06-map-area-share-by-file.md`

- [ ] **Step 1: The device test.** `test_sharing_by_file_is_refused_while_the_map_is_not_live`, beside `test_the_map_cannot_be_turned_on_while_it_is_not_live`: a `PUT /sharing` with `target: "file"`, `enabled: true` on a unit as installed answers 409 `map_not_live`, and `GET /sharing` is unchanged after it. `python -m pytest script/devpi/tests --collect-only -q` collects it.
- [ ] **Step 2: `docs/use/sharing.md`,** inside the page's "not live yet" framing.
  - A section "Share by file" after "Choose the server". Drafts for Task 1: "If your device has no internet, or you don't want it to upload, you can still share with Traffic Monitor's server: you read the notice, the device records what you chose, and you send copies of your data yourself." and "Nothing is uploaded, and you need no access token." It says what the form shows, that each copy's location is chosen at the download, that a copy with a location carries the choices (with a link to "What the copy adds"), that one way of sharing is in force at a time, and that the choice appears once the public map is live.
  - "Choose the server": a third row in the table; the paragraph on changing the server covers by file.
  - "Who can see where this device is": the by-file row's words.
  - "Show places on the public map": by file, every display is offered; the heading above the fallback sizes (point 16) where the page quotes it.
  - "What the installer's `-f` does to sharing": by file stays in force, and how to turn it off.
  - "Where it's stored": by file is recorded only in the control app's database, and `config.yml` says the upload is off.
- [ ] **Step 3: The other pages.** `location.md`: the deploy review's sharing line and the summary's "By file". `device-health.md`: the Sharing check's by-file detail. `tm-control.md`: the target `file`, `in_force.py`'s rule, and the follow step. The public spec: a dated note with a link to the plan's public copy.
- [ ] **Step 4: `CLAUDE.md`.** The Sharing page's text (the third target, what a by-file save writes, 409 `map_not_live`); the Location page's `map` and `sharing` answers; the `sharing:` block's paragraph (by file is never in it; the follow step's rule; `-f`); `sharing_consents`'s targets.
- [ ] **Step 5: The plan's public copy:** this file with its Status brought up to date, the rulings made while building listed in public words.
- [ ] **Step 6: Run** `~/.venvs/tm-docs/bin/mkdocs build --strict` and `python -m pytest script/tests -q`. Expected: pass.
- [ ] **Step 7: Commit.** "Document sharing by file".

### Task 11: Pi plan and the PR

**Bench needs:** one `pii_free` unit with its access token not set, about 2.5 hours, after PR 3a's bench; the board's request is `map-area PR 3b`. A catcher on the dev machine as an own server over http, with a placeholder token, for item 7 only. A hand edit of `manifest.json` (the map set live, put back afterwards), asked for first. No migration. Frigate's detection, snapshots, and recording stay off.

- [ ] **Step 1: Pi plan,** as a logged `tmdev check`. A place at the docs' example point is deployed. From an archive only table names, counts, `mode`, `radius_m`, and `sharing_consent`'s row are read.
  1. The whole installer of the branch; the device suite passes. As installed: the form has no third choice, and the API refuses by file.
  2. The map set live by hand. With no token set: choose by file, read the notice, save. `config.yml` has the upload off and a `sharing:` block that says nothing is shared; the page's header and table say by file; the Status page's Sharing check says so.
  3. Tick the public map and choose the street block for the place in use; save. The Location page shows the place's line. The block still lists no place.
  4. An approximate copy at the third size: `sharing_consent` is `maintainer`, `approximate`, 1, the notice's version; `survey_public_map` has no row. An exact copy: one row, `block`.
  5. Change the place to an area at the first size from its panel. An approximate copy at the third size: one row, `area`, `radius_m` 340.
  6. Deploy a second place at the fixtures' point: the review's sharing line says by file, and its block offers the street block; deploy; an exact copy lists both.
  7. Start the catcher, set the placeholder token, and choose the own server (the catcher, http): the question asks; Save. By file's choices are gone, both places' map choices are cleared, and the catcher receives uploads whose `consents.target` is `own`. Choose by file again and save: the upload is off in the file, and the catcher receives nothing in the next six minutes. Clear the token again, so the unit's secret file is empty as installed, and confirm the page says "Not set."
  8. By file in force; by hand, set the upload on in `config.yml` with the catcher's host: after the Sharing page is opened, by file is ended, and the Status page asks for a review. Turn the upload off on the page.
  9. By file in force again; by hand, remove the `sharing:` block and leave the upload off (what `-f` leaves): the page still says by file.
  10. A viewer: the page says by file, and offers no control.
  11. Put back: Share data unticked, the token cleared, the upload off, the file's host as it was, the manifest's flag false, the service restarted; the API refuses by file again and the pages show nothing about it.
  12. **Manual, the maintainer's,** on a phone on the hotspot at about 375 px, with the map live: the form by file and its words, the notice, the table's row, the download card's line, the deploy review's line, and the fallback sizes' heading on the place's control.
- [ ] **Step 2: Every off-device check once more** on the final branch; `git grep` the branch and its messages for anything that isn't public: device names, addresses, the catcher's address, and any coordinate that isn't allowed.
- [ ] **Step 3: The PR's text,** the template filled in, "Closes #459" and "Closes #455".
  - Title: `map-area PR 3b: Share by file`.
  - First body line: `Series: map-area PR 3b of 7 planned · stacked on <PR 3a's number, or dev> · next: none planned on the device · map: #397`.
  - The release note: "Ready for when the public map goes live: a device that never uploads will be able to share by file. You read the notice, the device records what you chose (the public map included), and each copy you download with a location carries that record. Nothing is uploaded and no access token is needed. It appears with the public map, which is still not live."
  - Also: the Docs list; screenshots of the form by file (fake mode, the map live, said in the caption); the Pi plan's results; the limits (no server reads a copy's record yet; the notice's words on sharing by file come with its next version); and the AI-assistance section.
  - The maintainer reads the commit messages and the PR text before any push.

## Later

- Going live (its own change): the notice's next version, with its public map section, its words on sharing by file, and how a copy is sent; the installer's flag.
- The server's side: loading a copy and reading its record.
- First run: offering by file there, if operators ask for it.
