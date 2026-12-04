# map-area PR 2b: A default for the location that leaves, and the Sharing page by who sees what

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Series:** `map-area`, five planned. PR 1 is merged (#406). **PR 2a** = what the server receives (`design/plans/2026-12-01-map-area-server-location.md`). This plan is **PR 2b**. PR 2c = how each place shows on the public map. PR 3 = the map choices in a downloaded copy, and sharing by file.

**Goal:** A device default says what location each spot starts at: the download card, and a server with no choice yet. Each spot says "the same as the default" in a line, with a box to choose differently there. The Sharing page is laid out by who can see where the device is, with the server's settings in one section that is closed until opened. The page shows no part of the access token.

**Architecture:**
- **The default is a starting value.** It is one row in the control app's `device` table. Each spot stores its own choice; the line compares the two. Changing the default changes nothing a device sends.
- **One control.** `LocationChoice` gains the line and its box, as `TimeZonePick` has them, so the form, the card, and the default's own dialog use the same component.
- **The page is rearranged, not rewritten.** The form keeps its fields and its save. It moves into a closed section whose header says how the server last answered and whether data is shared, and a table above it says what each receiver gets.

**Tech Stack:** Python (FastAPI, pydantic 2; no new dependency), Vue 3 + Vuetify 3 + TypeScript (Vitest, jsdom; no new package), the device tests, Material for MkDocs. No state migration. One flow node changes, for Task 7b only (added 2026-12-02).

**Spec:** "What it must do" below. It follows the design for the map area and the location on the Sharing page.

**Repo:** `glossyio/traffic-monitor`, on `feature/map-area-sharing-default/413` off `dev`, after PR 2a has merged. #413 is this PR's issue, a sub-issue of the series' parent, #397. All paths below are relative to the repo root.

**Status:** written 2026-12-01 against `dev` at `42b7daa2` and PR 2a's plan, and built stacked on PR 2a (#422), which was open when this was built; this PR merges after it. The state database's migrations are PR 2a's: this plan adds none. Three rulings were made while it was built:

- **R1, a default changed while the page is open.** While the control's box is unticked, its value is the default, so the download card follows a new default. Ticked, the control keeps its own value. The form starts over from the state when the default changes, so a server's choice that now differs from the default shows ticked, at the server's own choice, and is never moved to the new default.
- **R2, two values in the form.** The database's level (an approximate location at size 8) stays what a server with no choice in force receives, and what the notice rule counts. The device default is only where the control starts.
- **R3, the "Not chosen yet" note.** It hides while the form's own Share data box is unticked: the note says what happens "until you save", and that save stops the upload, so the two would contradict each other.

**Size** (estimates): about 22 files, +1,000 to 1,400 and −250 lines, about half tests. To maintain afterwards: one `device` row and its route; two more props on the control; one table and one dialog on the page.

**Decisions.** The maintainer's are marked. The rest are calls he took on 2026-12-01 ("go with your recommendations"), open to change.

1. **A device default, chosen once, never the exact location (maintainer, the design).** It starts as an approximate location at the database's own size (size 8), which is what a device shares today.
2. **"The same as the default" is a comparison, not a link.** A spot's line shows when its stored choice equals the default. Changing the default later changes nothing already saved: a default the server's choice followed live would let a change of the default send the server a finer area with no notice read.
3. **The default is used in two spots here:** the download card whenever the page opens, and the form's control when no choice is in force for the server (a new server, an upload turned back on). PR 2c adds a first place.
4. **The default never changes what an upload sends by itself.** A server with no choice in force still receives the location as the database stores it (PR 2a's Decision 6), until the form is saved. While that is so, the form says it.
5. **The default is one row in the `device` table,** `location_default`, holding `none` or `approximate:<size>`. A missing row, or one that holds anything else (`exact` written by hand included), reads as `approximate:8`.
6. **The layout (the design's 4.6, and the maintainer's note of 2026-11-29):** a table, "Who can see where this device is", in place of the "Saved settings" card; then one section, "Sharing with a server", closed until opened, that holds Server, Access token, What this device shares, and the notice. Closed, its header shows the server, how it last answered, and whether data is shared.
7. **No part of the access token (maintainer, 2026-11-29).** The API stops answering its last four characters, so the page, the diagnostics, and any other reader have none. The Frigate+ key and Plate Recognizer's token still show theirs; an issue covers them, since Plate Recognizer is shelved and the Detection page isn't this PR's.
8. **First run's step 5 keeps the form as it is,** outside any closed section, with the control's line.
9. **The card's "and 1 more place" stays as built.**
10. **Plate Recognizer is shelved and is the exception here.**
11. **A choice coarser than the database's size doesn't survive the upload turned off and on (PR 2a's Decisions 6 and 7), and the default settles it (maintainer, 2026-12-02, at Task 1).** On the form the control comes back at the default, so an operator who wants No location to stick makes it the default. The upload turned on by hand in `config.yml` stays PR 2a's rule (the database's rounding, with the review warning). No code beyond this plan; one sentence in `docs/use/sharing.md`.

## What it must do

Words in quotes were fixed at Task 1's stop (the maintainer, 2026-12-02: "go with your recommendations"). `{choice}` is a choice in words: "No location", "An approximate location, {width}" ("An approximate location" when there is no width to show), or "The exact location". `{width}` is from `areaWords`.

1. **The default.** `GET /api/v1/sharing` gives everyone `default`: `{location: "none" | "approximate", size}` (`size` is 8 for none). `PUT /api/v1/sharing/default` (admins), body `{location, size}` with `size` defaulting to 8, saves it and answers the page's state. `exact`, or a size that isn't one of the five as written, is 422. Audit row `sharing.default`, with `none` or `approximate size=<n>`.
2. **Where it is used.**
   - The download card's control starts at it whenever the page opens.
   - The form's control starts at it when no choice is in force for the server, and goes back to it when the server is changed on the form.
   - Nothing else reads it. What a server with no choice in force receives is PR 2a's rule.
3. **The line.** When the control is given a default, it shows, above the choices: "{choice}, the same as the default", and one box. Unticked, the choices are hidden and the control's value is the default. Ticked, the choices show, starting at the default. Whether it is ticked is decided once, when the control appears: ticked when its value differs from the default. The closed panel under the control ("What is sent", "What this copy holds") shows either way.
   - The box on the form: "Different for this server". On the card: "Different for this copy".
   - On the form, while the upload is on and no choice is in force: "Not chosen yet. Until you save, the server receives the location as the database stores it."
4. **The page,** top to bottom: the review alert; Download your data; the table; "Sharing with a server".

   ```
   Who can see where this device is
     By default                  An approximate location, 0.8 mi (1.4 km)          [Change]
     A copy you download         The same as the default; chosen again at each download
     Traffic Monitor's server    An approximate location, 0.8 mi (1.4 km), the same as the default
     The public map              Not live yet

     A later change doesn't take back what was already sent.

   ▸ Sharing with a server
     Traffic Monitor's server · Accepted an upload 4 minutes ago · Sharing data
   ```

   - **The server's row** is named for the server ("Traffic Monitor's server", "Your own server", or "A server" with none chosen). Its value: "Not sharing" with the upload off; "{choice}, the same as the default" or "{choice}" for a choice in force, except that an approximate choice of another size than an approximate default, with no width to show for the server's size, is "An approximate location, a smaller area than the default" or "An approximate location, a larger area than the default" (the maintainer, 2026-12-02), so the two rows never read the same when they differ; "The location as the database stores it; not chosen yet" with the upload on and none in force; "The location as the database stores it; the exact location goes over https only" for an exact choice in force over http (PR 2a's rule for the old card: the gate sends the rows as stored and nothing exact).
   - **The map's row:** "Not live yet" while it isn't; else "Shown" or "Not shown".
   - A viewer sees the table without Change. Rows are label above value, as `StatusCard`'s: one under the other at 375 px, label and value side by side from `sm` up; Change is a 44 px text button.
   - **The section's header** is its title and one line: the server's name ("No server chosen" with none), how it last answered (today's words), and "Sharing data" or "Not sharing", joined by " · ". For an admin it opens to today's form, in today's order, with its own Save. For a viewer the header is plain text, not a panel (nothing to open), and "An administrator chooses what this device shares." shows under it.
   - The section stays as the admin left it while the page reads the state again, after a save, and while it checks for the first upload.
   - A page opened at `#token` (the Status page's "Set the token") opens the section and scrolls to the token.
5. **Change** opens a dialog, "Default location": the control without the exact choice, with "A download and a newly chosen server start here. Changing it doesn't change what a server receives now." and, under the choices, "The exact location is never a default: you choose it where it applies." Save and Cancel. A refused save shows in the dialog.
   - The control's label: "Default location". Its notes: under No location, "Nothing about where the device is; this device's database still stores about 1 km, or 0.6 mi."; under the sizes, "A download or a server starts with an area this size for each place. The device is somewhere in it, and can be near its edge. Widths are for this device's latitude."; with no sizes, "No place this device has been at has a location yet."
   - The control has no closed panel in the dialog: there is nothing to preview for a default.
6. **The token.** The page says "Set." or "Not set." `GET /sharing`'s `token` and `GET /secrets` answer no last characters for the access token.
7. **What doesn't change:** what any choice sends; the record; `config.yml`; the form's fields, rules, and save; the notice; the download's copies; first run's step 5 beyond the control's line; the Frigate+ key's and Plate Recognizer's last characters.

## Where the code stands that this plan touches

Read at `dev` `42b7daa2`, with PR 2a's plan for what it changes first.

- **The backend:** `tm-control/backend/tm_control/modules/sharing/router.py` (`SharingState`, `_state`, the routes), `consents.py` (the `device` table's key-and-value rows, read and written as `review_needed` is; PR 2a's `Level`), `download.py` (`Location`, `Size`, `BodySize`, `DEFAULT_SIZE`); `modules/secrets/router.py` (three secrets marked `shows_ending=True`, the access token among them; `SecretState.ends_with`).
- **The UI:** `tm-control/ui/src/components/LocationChoice.vue` and `areas.ts` (after PR 2a: the `label` prop, `Size`, `exactness`); `src/modules/sharing/SharingPage.vue` (the "Saved settings" card's `facts`, `serverStatus`, `SERVER_NAMES`, the `#token` scroll, the polling after a save), `SharingForm.vue` (`tokenLine`; after PR 2a the control and its panel), `DownloadCard.vue` (`choice` starts at approximate, size 8); `src/components/EnteredSecret.vue` (prints "Set, ending in …" from the same state); `src/modules/location/TimeZonePick.vue` (the line and its box); `src/modules/setup/SetupPage.vue` (step 5).
- **Tests:** `tm-control/backend/tests/test_api_sharing.py`, the secrets routes' tests (find with `git grep -ln ends_with tm-control/backend/tests`), `test_openapi_document.py`; `tm-control/ui/tests/location-choice.spec.ts`, `areas.spec.ts`, `sharing-page.spec.ts`, `sharing-form.spec.ts`, `download-card.spec.ts`, `setup-flow.spec.ts`, `fake-api.ts`; `script/devpi/tests/test_web.py` (`sharing_answer`, `sharing_snapshot`).
- **Docs:** `docs/use/sharing.md` (its opening, "Download your data", "Set the access token", "Choose what the device shares", "Check that the server gets the data"), `docs/use/device-health.md` (what the page shows of an entered value), `docs/development/tm-control.md`, `tm-control/ui/README.md` ("Sharing"), `CLAUDE.md`.

## Global Constraints

- **The names and the words are those in "What it must do".** No task picks another, and the words change only by the maintainer's edit.
- **The default changes nothing that is sent or recorded.** No code path reads it but the page's state.
- **The exact location is never a default,** in the API, the store, or the dialog.
- **No part of a secret** in an answer, a page, a log line, an audit row, or a test fixture. Fixtures use a placeholder.
- **No coordinate, host, token, or notice version in a log line, an audit row, or an error message.**
- **UI work follows `tm-control/ui/README.md`:** conventional Vuetify, the one dark theme, system fonts, 44 px targets, results beside the form, no toasts, sentence case. Each UI task's implementer loads the `frontend-design` skill and works test-first; the README's rules win over the skill's taste. New design notes go in the README.
- The API files (`tm-control/ui/src/api/openapi.json`, `schema.d.ts`) are regenerated in the same commit as any model or route change.
- **Python:** CI and the devices run 3.13; the dev venv is 3.14. Run the backend suite once under Python 3.13 or older before the hand-off.
- No coordinate in any fixture, commit, PR text, or screenshot other than the docs' example `45.52252, -122.69120` and the fixtures' `45.0, -122.0`.
- The public map box stays "Not live yet". Plate Recognizer is shelved: no change to it.
- Every commit ends with the trailer block from the repo's `CLAUDE.md`; never `Co-Authored-By`. Docs follow "Writing docs"; `mkdocs build --strict` passes. Nothing public names a device, a bench site, a partner, or another product as an example.
- The PR's title starts `map-area PR 2b: `, and its first body line is the `Series:` line.
- On a dev Pi: Frigate's detection, snapshots, and recording stay off. No item needs them.
- Off-device checks before each commit, as PR 2a's.

## Review Focus

1. **The default is changed while a server's choice is in force.** What the server receives doesn't change, `config.yml` isn't written, and the table shows the server's own choice without "the same as the default". Tests in Task 2 (`test_changing_the_default_changes_nothing_that_is_sent`) and Task 6 (`says the server's own choice when it differs from the default`).
2. **The `device` row holds something else:** missing, empty, `exact`, `approximate:3`, `approximate:`. It reads as an approximate location at size 8, and never as exact. Test in Task 2 (`test_a_default_that_cannot_be_read_is_the_databases_size`).
3. **The upload is on and nothing is chosen, with a default of No location.** The page never says the server receives no location: the table says the database's rounding, and the form says "Not chosen yet". Tests in Task 5 (`says the choice isn't made yet while the upload is on with none in force`) and Task 6 (`says what an upload with no choice sends`).
4. **The closed section hides something the admin needs.** A refused save, the token's note, and the first-upload check all happen inside it: it never closes by itself, and a `#token` link opens it. Tests in Task 6 (`stays open while the page reads the state again`, `opens at the token when the page is opened at #token`).
5. **A box unticked after choosing the exact location.** The control's value goes back to the default at once, and a download or a save started next sends the default, not the exact location. Test in Task 4 (`unticking puts the default back, also from the exact location`).

A viewer is covered by each task's own tests: the table without Change, no form, and 403 for the default's route.

---

### Task 1: The words and the page's sketch

- [ ] **Step 1: Show the maintainer, and stop:** the words of "What it must do", items 3, 4, and 5; item 4's sketch as a rough picture at 375 px and at 1280 px, with the section closed and open; and the design note for the UI README: why a table and a closed section; that the line is a comparison; that the default's dialog has no exact choice; that the section never closes by itself.
- [ ] **Step 2: Take his edits** into "What it must do" before any test is written.

### Task 2: The default in the control app

**Files:**
- Create: `tm-control/backend/tm_control/modules/sharing/default.py`, `tm-control/backend/tests/test_api_sharing_default.py`
- Modify: `tm-control/backend/tm_control/modules/sharing/router.py`, `tm-control/ui/src/api/openapi.json`, `schema.d.ts`, `tm-control/ui/tests/fake-api.ts`
- Test: `tm-control/backend/tests/test_api_sharing.py`, `test_openapi_document.py`

**Interfaces:**
- Consumes: PR 2a's `consents.Level` and `DATABASE_LEVEL`; `download.Size`, `BodySize`, `DEFAULT_SIZE`.
- Produces, `default.py`: `KEY = "location_default"`; `read(state: State) -> Level` (Decision 5's reading); `write(state: State, level: Level) -> None` (`ValueError` for exact, and for approximate without one of the five sizes).
- Produces, `router.py`:
  - `class DefaultLocation(BaseModel)`: `location: Literal["none", "approximate"]`, `size: Size`. `class DefaultIn(BaseModel)`: the same, with `size: BodySize = DEFAULT_SIZE`.
  - `SharingState.default: DefaultLocation`, for every user.
  - `PUT /sharing/default` (`require_admin`) → `SharingState`, by item 1. It holds `reconcile_lock` only to read the state it answers; it writes no file and no consent row.

- [ ] **Step 1: Write the failing tests** in `test_api_sharing_default.py`.
  - `test_a_new_unit_defaults_to_the_databases_size`: `default` is approximate, 8, for an admin and for a viewer.
  - `test_saving_a_default(body, stored)`: none → the row `none`; approximate 2 → `approximate:2`; the answer is the state with it; one audit row, `sharing.default`, with item 1's detail.
  - `test_the_default_is_never_exact`: `{"location": "exact"}` is 422, and nothing is stored or audited.
  - `test_the_default_refuses_a_size_it_does_not_know(size)` for 3, `true`, `8.0`, `"8"`.
  - `test_a_default_that_cannot_be_read_is_the_databases_size(value)` for a missing row, `""`, `exact`, `approximate:3`, `approximate:`, `none:8`.
  - `test_changing_the_default_changes_nothing_that_is_sent`: with size 4 in force for the server, save a default of none: `config.yml`'s bytes, the consent rows, and the state's `location` are as before.
  - `test_the_default_route_needs_an_admin`: 401 without a session, 403 for a viewer.
  - `test_openapi_document.py`: the route is declared.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write `default.py` and the route.**
- [ ] **Step 4: Regenerate the API files;** `fake-api.ts`'s `SHARING_STATE` gains `default`. Run `python -m pytest tm-control/backend/tests` and the UI's build and tests. PASS.
- [ ] **Step 5: Commit** ("Keep a default for the location that leaves the device").

### Task 3: No last characters for the access token

**Files:**
- Modify: `tm-control/backend/tm_control/modules/secrets/router.py`, `tm-control/ui/src/modules/sharing/SharingForm.vue`
- Test: the secrets routes' tests, `tm-control/backend/tests/test_api_sharing.py`, `tm-control/ui/tests/sharing-form.spec.ts`

**Interfaces:**
- Produces: the access token's entry has `shows_ending=False`, so `SecretState.ends_with` is null for it wherever it is answered. `SharingForm.vue`'s token line is "Set." or "Not set."

- [ ] **Step 1: Write the failing tests.** `test_the_access_token_answers_no_last_characters`: with a 20-character placeholder set, `GET /sharing`'s `token.ends_with` and the secrets route's are null, and neither answer's text holds the placeholder's last four. `test_the_frigate_plus_key_still_answers_its_last_characters`. In `sharing-form.spec.ts`: `says only that the token is set`.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Make the change.**
- [ ] **Step 4: Run** the backend suite and the UI's tests. PASS.
- [ ] **Step 5: Commit** ("Show no part of the access token").

### Task 4: The control's line

**Files:**
- Modify: `tm-control/ui/src/components/LocationChoice.vue`, `areas.ts`, `tm-control/ui/README.md`
- Test: `tm-control/ui/tests/location-choice.spec.ts`, `areas.spec.ts`

**Interfaces:**
- Produces, `areas.ts`: `choiceWords(choice: Choice, areas: AreaSize[], unit: Unit): string`, the `{choice}` of "What it must do".
- Produces, `LocationChoice.vue`, three optional props:
  - `defaultChoice?: Choice` and `differentLabel?: string`: with a default, item 3's line and box. Without one, the control is as it is today.
  - `noExact?: boolean`: the exact choice and its note aren't shown.
  - `detailsTitle` becomes optional: without it, no closed panel (the default's dialog).
- The box's state is the control's own, decided when it mounts; a parent that starts over gives the control a new `:key`, as `TimeZonePick`'s parents do.

- [ ] **Step 1: Write the failing tests.**
  - `areas.spec.ts`: `choiceWords` for none, size 4 with its width, size 4 with no areas, and exact.
  - `location-choice.spec.ts`:
    - `shows the line and hides the choices when the value is the default`
    - `shows the choices, ticked, when the value differs from the default`
    - `ticking shows the choices, starting at the default`
    - `unticking puts the default back, also from the exact location`
    - `names its box by the label it is given`
    - `shows the details panel with the choices hidden`
    - `has no line and no box without a default`
    - `leaves the exact choice out when told to`
    - `turns the box off when disabled`
    - `has no details panel without a title`
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write it.** The README's notes on the control say what the line compares and why the box's state is decided once.
- [ ] **Step 4: Run** the UI's build and tests. PASS.
- [ ] **Step 5: Commit** ("Say when a choice is the same as the default").

### Task 5: The form and the card start at the default

**Files:**
- Modify: `tm-control/ui/src/modules/sharing/SharingForm.vue`, `DownloadCard.vue`, `SharingPage.vue` (it passes the card the default), `tm-control/ui/src/modules/setup/SetupPage.vue` (only if step 5 needs the key)
- Test: `tm-control/ui/tests/sharing-form.spec.ts`, `download-card.spec.ts`, `sharing-page.spec.ts`, `setup-flow.spec.ts`

**Interfaces:**
- Consumes: Task 2's `SharingState.default`; Task 4's props.
- Produces: item 2 and item 3 on the form and the card. `DownloadCard` takes a `defaultChoice` prop. The card's question, its request, and its preview read the control's value as they do today.

- [ ] **Step 1: Write the failing tests.**
  - `download-card.spec.ts`: `starts at the default, with the line` (a default of none: the request a download sends says none); `sends the default when the box is never ticked`; `sends the exact location only after the box is ticked and exact chosen`.
  - `sharing-form.spec.ts`: `starts at the default when nothing is chosen for the server`; `shows the server's own choice, ticked, when it differs from the default`; `goes back to the default when the server is changed`; `says the choice isn't made yet while the upload is on with none in force`, and `doesn't say it once a choice is in force or the upload is off`; `needs the notice for a default more exact than what the server receives` (a default of size 2 on a unit that shares with none in force, under a changed notice).
  - `sharing-page.spec.ts`: `keeps the card's choice when the page reads the state again` follows.
  - `setup-flow.spec.ts`: step 5's form shows the line.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write it.**
- [ ] **Step 4: Run** the UI's build and tests. PASS.
- [ ] **Step 5: Commit** ("Start the download and a new server at the default").

### Task 6: The page by who sees what

**Files:**
- Create: `tm-control/ui/src/modules/sharing/WhoSees.vue`, `DefaultDialog.vue`, `tm-control/ui/tests/who-sees.spec.ts`, `default-dialog.spec.ts`
- Modify: `tm-control/ui/src/modules/sharing/SharingPage.vue`, `tm-control/ui/README.md`
- Test: `tm-control/ui/tests/sharing-page.spec.ts`

**Interfaces:**
- Consumes: `SharingState` (`default`, `location`, `enabled`, `target`, `public_map`, `public_map_live`, `server`, `download.areas`); `choiceWords`, `savedUnit()`; `LocationChoice` with `noExact`.
- Produces, `WhoSees.vue`: props `state: SharingState`, `admin: boolean`; emits `change`. Item 4's table and its sentence, as a list of rows, not a data table.
- Produces, `DefaultDialog.vue`: `v-model` (open), prop `state: SharingState`; emits `saved` with the state the API answers. Item 5.
- Produces, `SharingPage.vue`: item 4's order. The "Saved settings" card and its `facts` go. The section is one Vuetify expansion panel whose open state is the page's own; `serverStatus` moves to its header.

- [ ] **Step 1: Write the failing tests.**
  - `who-sees.spec.ts`: `says what each receiver gets(case)`: the default alone; a server at the default; `says the server's own choice when it differs from the default`; `says what an upload with no choice sends`; not sharing; an own server; no server chosen; the map not live, shown, and not shown. `shows Change to an admin only`.
  - `default-dialog.spec.ts`: `starts at the default`; `offers no exact location`; `saves the choice and hands back the state`; `shows a refused save and stays open`; `changes nothing when cancelled`.
  - `sharing-page.spec.ts`: `shows the table in place of the saved settings`; `keeps the server's section closed until it is opened`; `says how the server last answered and whether data is shared, while closed`; `stays open while the page reads the state again`, and after a save, and while it checks for the first upload; `opens at the token when the page is opened at #token`; `shows a viewer the header and no form`; `shows the new default after it is changed`. The tests of the summary card go; the review alert's, the load error's, and the polling's follow.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write it.** The page's header comment says the order and why the section never closes by itself. The README's "Sharing" section takes Task 1's design note and a new sketch of the page.
- [ ] **Step 4: Run** the UI's build and tests. PASS.
- [ ] **Step 5: Screenshots in fake mode** at 375 px and 1280 px: the page as it opens (closed), the section open, the default's dialog with a sample, a viewer's page, and the page on a unit that doesn't share. Retake `docs/assets/images/sharing-page.png` at the width the old one has.
- [ ] **Step 6: Commit** ("Lay the Sharing page out by who sees where the device is").

### Task 7: Docs, device tests, and the plan's public copy

**Files:**
- Modify: `docs/use/sharing.md`, `docs/use/device-health.md`, `docs/development/tm-control.md`, `CLAUDE.md`, `script/devpi/tests/test_web.py`
- Create: `design/plans/2026-12-01-map-area-default-and-sharing-page.md`

- [ ] **Step 1: The device tests.**
  - `test_sharing_is_readable_by_a_viewer_and_writable_by_an_admin_only`: both answers have `default`; a viewer's `PUT /sharing/default` is `(403, ADMIN_ONLY)`, and the default is as before.
  - `test_the_default_is_never_exact(address, admin_session)`: the admin's `PUT /sharing/default` with `exact` answers 422, and the default read after it is the one read before. It is saved again only when that read differs, so a passing run writes nothing.
  - `test_the_access_token_answers_no_last_characters(address, admin_session)`: `GET /sharing`'s `token` has `ends_with` null, whether or not a token is set. Nothing of the token is read.
- [ ] **Step 2: `docs/use/sharing.md`:** the page's order in its opening; a section "The default" (what it is, where each spot starts, that it is never the exact location, and that changing it changes nothing already chosen; and "To keep No location when sharing is turned off and on again, make No location the default."); the line and its box in "Download your data" and in "Choose what the device shares"; "Set the access token" says the page tells you whether a token is set; the server's status is in the section's header.
- [ ] **Step 3: The other pages.** `device-health.md`: the access token is no longer among the values that show their last four characters. `tm-control.md`: the default (`default.py`, the route, the `device` row), the page's two new components, and the secrets table's entry. `CLAUDE.md`: the `tm-control/` bullet's Sharing clause gains the default and its route.
- [ ] **Step 4: The plan's public copy:** this file, as written for the repository.
- [ ] **Step 5: Run** every off-device check and `mkdocs build --strict`. PASS.
- [ ] **Step 6: Commit** the device tests, then the docs, then the plan's copy.

### Task 7b: An emptied copy keeps no coordinate in its bytes (#423)

Added 2026-12-02, after the fix wave, on the maintainer's word ("put it in 2b"). The bug is PR 1's (#406) and is only on `dev`; [issue 423](https://github.com/glossyio/traffic-monitor/issues/423) is a sub-issue of #397. This PR closes it too.

**The bug.** "copy database" makes the copy with `VACUUM INTO` on the flows' connection, npm `sqlite3` 6.0.1, which bundles SQLite 3.52.0. SQLite 3.52.0 and 3.53.1 leave earlier row bytes in the unused space of an interior b-tree page after a split (300 rows at 45.52, -122.69: 346 copies of the latitude's double, against 300 with 3.46.1). "write locations into the copy" turns `secure_delete` on before it empties the rows, but that zeroes only what the emptying frees, so a No location copy, or one at the widest size, keeps those 46. `test_an_emptied_copy_holds_no_coordinate_in_its_bytes[none]` and `[approximate-32]` fail under Python 3.12 (SQLite 3.53.1) for this reason and pass under the dev venv's 3.46.1, which hides it. Reproduced off-device on 2026-12-02 with a 3.52.0 shell built from the npm package's own source; not yet seen on a unit.

**Files:**
- Modify: `container/node-red-tm/data/flows.json` (the node "write locations into the copy", `58c31afcc851a8e0`, only its `func`), `script/tests/test_node_red_flows.py`, and `CLAUDE.md` (the flows bullet's sentence on the writer)

- [ ] **Step 1: A test that fails under any SQLite.** The build tool's SQLite must not decide the result: build the copy as `make_copy_files` does, then write the stored latitude's and longitude's 8-byte doubles into unused space inside the file (between a page's cell pointer array and its cell content area, found from the page header, on an interior page when there is one), check they are there, run the writer for `none` and for `approximate-32`, and assert neither double is anywhere in the file, and that the rows and the other kinds are as before. Seen failing under 3.14 (3.46.1) before Step 2. Keep `test_an_emptied_copy_holds_no_coordinate_in_its_bytes` as it is: it must pass under 3.12 after Step 2.
- [ ] **Step 2: The fix.** When the writer empties rows (`emptyRows`), run `VACUUM` on the copy after `COMMIT` and before `close()`, so every page is written again from rows that hold no coordinate. Only for the emptied kinds: an exact or approximate copy keeps its rows' locations on purpose. The node's comment says why, in a sentence (SQLite can leave bytes in a page's unused space that `secure_delete` doesn't reach). A failure there goes to "catch database copy" like the others (the copy and its request are removed). Check "copy database first?"'s free-space rule (it leaves room for one copy) against a `VACUUM`, which needs about the copy's size again on the same disk, and say in the hand-off whether it needs more room; change it only with the maintainer's word.
- [ ] **Step 3: Edit `flows.json` with Python** (`json.load`, change the one `func`, `json.dumps(flows, indent=4, ensure_ascii=False)`, no trailing newline), and confirm the diff touches only that node's `func`.
- [ ] **Step 4: `CLAUDE.md`:** the flows bullet's writer sentence gains the `VACUUM` of an emptied copy.
- [ ] **Step 4a: The plan's public copy** (`design/plans/2026-12-01-map-area-default-and-sharing-page.md` on the branch) gains this task, the Tech Stack line, Task 8's item 8, and the PR text's "Closes", as here.
- [ ] **Step 5: Run** `script/tests/test_node_red_flows.py` under 3.14 and under `~/.local/bin/python3.12` (both pass, the two `[none]`/`[approximate-32]` cases included), `json.tool`, the round trip, and the grep. Check it against the mutants that drop the `VACUUM` and that run it before `COMMIT`.
- [ ] **Step 6: Commit** ("Rebuild an emptied database copy so no coordinate stays in its bytes"), with the trailer block.

**As built.** The rebuild is `VACUUM INTO` a second file in the copy's snapshot folder, `tmdb-rebuilt.sqlite`, the path a bound parameter, after `COMMIT`; then the connection closes, the first file is removed, and the second is renamed for its kind. A failure in it goes to "catch database copy", and no file is renamed for `tar`. The first version, an in-place `VACUUM` with `PRAGMA journal_mode = OFF`, was measured and tested on Node 22. Node-RED's image runs Node 24.22.3 (SQLite 3.54.1), whose `node:sqlite` has SQLite's defensive flag on by default and so ignores the pragma: the in-place `VACUUM` wrote a journal the copy's size beside it and a temporary file about the copy's size in `/var/tmp`. `VACUUM INTO` puts the data in neither: its own journal stays under 1 KB. In the pinned image, a 642 MB No location copy peaked at the first copy plus the rebuilt one in its folder, with nothing in `/var/tmp`. **The free-space rule:** "copy database first?" sets aside one more copy's size while any request in `copyRequests` will be rebuilt (the writer runs one rebuild at a time, so one is enough), and `docs/use/sharing.md`, `docs/use/wifi-hotspot.md`, and `docs/development/tm-control.md` say how much room a copy needs. **A limit:** `node:sqlite` is synchronous, so Node-RED does nothing else while the rebuild runs, about as long as the first copy took. The Sharing guide names that pause, and moving the rebuild off Node-RED's thread is left for later.

### Task 8: Pi plan and the PR

- [ ] **Step 1: Pi plan,** as a logged `tmdev check` on a bench unit marked `pii_free`. Frigate's detection stays off; say so in the check. The unit shares with nothing real: its own server is `tb.example.invalid`, with a placeholder token.
  1. The whole installer of the branch; the device suite passes.
  2. The Sharing page: the table; the section closed, with the server's line ("Can't be reached" is expected here); it opens to the form and stays open through a save.
  3. **Change** the default to No location. Reload: the card starts with "No location, the same as the default". Download: the archive's name ends `_tmdb-no-locations.tar.gz`.
  4. In the section, with Share data on and the third size saved: change the default to the first size. `config.yml`'s block is byte for byte as before, and the table's server row says the third size without "the same as the default".
  5. Untick Share data, save, tick it: the control shows the default with its line. Save: the block's `location` and area are the default's.
  6. The token: the page says "Set."; `GET /sharing`'s `token.ends_with` is null. From the Status page, the token's link opens the section at the token.
  7. A viewer: the table without Change, the header, and no form.
  8. **#423:** download a No location copy and a copy at the widest size. In each, neither the 8-byte double of any stored `deployment` latitude or longitude (read from the unit's `tmdb.sqlite`, read-only, on a `pii_free` unit) is anywhere in the file's bytes; say how many values were looked for. No coordinate goes into the check's text.
  9. **Manual, the maintainer's:** on a phone at 375 px, the table, the closed section, and the default's dialog.
- [ ] **Step 2: Every off-device check once more** on the final branch; `git grep` the branch and its messages for the names of other repositories, issue numbers that aren't this repository's, device names, addresses, and any coordinate that isn't allowed.
- [ ] **Step 3: The PR's text,** the template filled in, "Closes" this PR's issue and #423.
  - Title: `map-area PR 2b: A default for the location that leaves, and the Sharing page by who sees what`.
  - First body line: `Series: map-area PR 2b of 5 · stacked on dev · next: PR 2c, how each place shows on the public map · map: #397`.
  - The release note: "The Sharing page starts with **Who can see where this device is**: a default, a copy you download, the server, and the public map. The default is what a download and a newly chosen server start at; it is never the exact location, and changing it doesn't change what a server already receives. The server, its access token, and what the device shares are in one section, **Sharing with a server**, which is closed until you open it and says how the server last answered. The page no longer shows the access token's last four characters."
  - #423 needs no release note line: the copy it fixes is new in this release. The PR's Summary says what Task 7b fixed and that it was PR 1's bug.
  - Also: the Docs list; the screenshots; the Pi plan's results; the limits (the default changes nothing by itself; the Frigate+ key and Plate Recognizer's token still show their last characters); and the AI-assistance section.
  - The maintainer reads the commit messages and the PR text before any push.

## Later

- **PR 2c:** a first place starts at the default, and the map's row says which places show.
- **The other secrets' last characters** (the Frigate+ key's, Plate Recognizer's): #415.
- **Reading the default in more spots,** if a spot is added where a location leaves the device.

