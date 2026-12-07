# map-area PR 2d: Choose how each place shows on the public map

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Series:** `map-area` PR 2d of 6 planned. PR 1 (#406), PR 2a (#422), and PR 2b (#433) are merged. PR 2c (#414) is the record and the API this PR's pages call. **PR 2d** is this plan. PR 3 = the map choices in a downloaded copy, and sharing by file (#399).

**Goal:** An administrator chooses how each place shows on the public map in three spots: the deploy review, a dialog on the place, and the Sharing form when the map is turned on. Each uses the one control the page already has for a location that leaves the device, never offers more than the server receives, and shows what the map would be given before anything is saved. The public map stays "Not live yet", and while it is, none of this shows.

**Architecture:**
- **One wrapper around the control.** `PlaceMapChoice.vue` turns a place's display into `LocationChoice`'s three choices and back, greys what the server's choice doesn't allow, and holds the panel "What the public map is given". The three spots use it and add only their own line and their own save.
- **The API decides; the page mirrors one small rule.** PR 2c's API answers the limit, where a choice starts, and what a save would change. The page repeats only "no finer than the server receives" (`placeMap.ts`), to grey choices against a server choice the Sharing form hasn't saved yet; a spec holds it to the API's table, and a refused save is shown as the API words it.
- **Nothing shows while the map isn't live.** The Location page and the deploy review read `public_map.on`; the Sharing form's box stays disabled with "Not live yet." as today.

**Tech Stack:** Vue 3 + Vuetify 3 + TypeScript (Vitest, jsdom; no new package), one small change to the FastAPI app's start for fake mode, Material for MkDocs.

**Spec:** "What it must do" below. It follows the design for the map area and the location on the Sharing page.

**Repo:** `glossyio/traffic-monitor`, on `feature/map-area-place-pages/435`. #435 is this PR's issue, a sub-issue of the series' parent, #397. Stacked on PR 2c's branch `feature/map-area-public-map/414` while that PR is open, else off `origin/dev`. All paths below are relative to the repo root.

**Status:** written 2026-12-03 beside PR 2c's plan, against `origin/dev` at `35a708ad`. It builds on PR 2c's API as that plan's "What it must do" has it; if PR 2c's Task 1 or its review changed a name or a word, this plan follows before it starts.

- **No migration** of either database. It was built on `feature/map-area-place-pages/435`, stacked on PR 2c's head `f84fbcd8`.
- **mounting-ux PR 1** (#431) changes the Mounting page's files, `docs/use/location.md` (its Mounting sections), and `tm-control/ui/README.md`. This PR changes `location.md` and the README in other sections, and `LocationPage.vue`, `DeployReview.vue`, and `PlaceDetails.vue`, which that PR doesn't touch. **rider-link** and **dashboard-time** touch nothing here.
- Whichever merges second rebases or merges `dev`. The API files are regenerated, never merged by hand.

Ten rulings were made while it was built and reviewed:

- **R1, the control's line is a slot.** `LocationChoice` has a `line` slot (its slot props are `{ different }`) in place of a `sameAs` prop. When it is given, it replaces the paragraph "{choice}, the same as the default" and shows whether or not the box is ticked. `PlaceMapChoice` fills it with the review's sentence, which follows the value ("This place will show as ..."), and, only while the box is unticked, the sentence about where the choice came from. A prop alone couldn't carry both sentences.
- **R2, the exact choice of a used place.** A used place that isn't shown as its street block when the control opens gets no exact choice. One that is keeps it, with the dialog's warning as the choice's note, and the choice stays live until the dialog saves: the device takes the block back until then (changed after the whole-branch review, which found it locked at the first click away).
- **R3, a place with no stored display.** It opens at No location, at the server's limit size or the database's size 8, because `off` at a finer size than the server receives is refused (PR 2c's R2).
- **R4, the server being changed.** `PlaceMapChoice` has a `serverChanging` prop. While it is true the panel says "Save the new server first to see what the public map is given." and asks nothing, because the preview has no server parameter.
- **R5, the server's kind.** `PlaceMapChoice` also takes `target`. The limit alone can't tell an own server whose limit is an area of the finest size (no exact choice is offered) from Traffic Monitor's server with an approximate location of that size (the exact choice is shown, greyed).
- **R6, a server that receives no location.** With the map on and the server receiving no location, the approximate and the exact choice are both greyed, never sprung back, with the new sentence "The server doesn't receive a location." and the link "Change what the server receives". Only No location is left. This is reachable, because PR 2c lets a place's choice stand while the server's is No location.
- **R7, a re-deployed place.** The deploy review of a used place gets no used-place restriction. The deploy route accepts the street block there, and only `PUT /surveys/{id}/map` refuses it with `not_here`, so a re-deploy is how a used place gets its street block again.
- **R8, the place's name in the Sharing form.** `GET /sharing`'s `map_place` has no description, so the form reads `GET /surveys` once for each place in use, for the heading and the place's widths, again when the place in use changes. A failed read shows the API's message under the box, and the control goes on with the download card's widths.
- **R9, a changed server in the form.** Changing the server in the form restarts the place's choice at the device's default, held to what the form's server choice receives, because `map_place`'s start is for the saved server and changing the server clears every display (PR 2c's Decision 8).
- **R10, the server-change question.** The question asked before the server is changed now says "Changing the server starts its choices again, and each place's choice for the public map." (item 5's sentence), and it is also asked when places are shown. The old text named the default and the map being turned off.

**Size** (an estimate, set against how PR 2a and PR 2b ran): about 35 files, +3,000 to 3,600 lines, about half of them tests. To maintain afterwards: one wrapper component and one dialog; one helper file with the mirrored rule; the three spots' lines.

**Decisions.** The maintainer's are marked (on 2026-12-03 he took the recommendations of PR 2c's plan). The rest are calls made while writing this, open to change at Task 1's stop.

1. **The control in the deploy review and a dialog on the place, not in the place form (maintainer).**
2. **The deploy review's line is set apart and names the kind in full (the design),** also when the choice is only carried over and the box under it is unticked. A unit moved from a count site to a home carries the exact location over, and this line is where the operator sees it.
3. **The review always sends its choice** while the map is on, so what the operator saw is what is stored (PR 2c's Decision 14).
4. **A dialog on a place, opened by a button "Public map" in the place's panel,** for the place in use and used places, only while the map is on.
5. **Changing a shown place between an area and its street block asks first (the design).** Changing a size, turning a place off, and showing a place that wasn't shown ask nothing.
6. **Turning the map on needs a choice for the place in use (the design).** The form opens the control when the box is ticked and sends the choice with the save. With no place in use the box can still be ticked, and the form says nothing shows yet.
7. **What a save would change is the API's to say.** The form shows PR 2c's `places_change` counts in a dialog and saves again with the confirmation.
8. **An own server gets the box in its own words, and no street block (the design),** behind the same "Not live yet" (maintainer).
9. **While the map isn't live or isn't on, the Location page and the deploy review show nothing about it (PR 2c's plan).**
10. **The drawn sample stays the picture of a size (maintainer):** the real map with internet is a follow-up.
11. **Fake mode gets a switch that makes the map live (maintainer),** for the screenshots and the UI's manual checks: `TM_CONTROL_FAKE_MAP_LIVE=1`.
12. **Plate Recognizer is shelved and is the exception here:** nothing in this plan touches it.

## What it must do

Words in quotes are drafts until Task 1's stop, where the maintainer also sees a sketch of each spot.

1. **The control for a place** (`PlaceMapChoice`), wherever it sits:
   - Its label is "Public map". Its three choices are the page's own: **No location** ("This place isn't on the public map. The server still receives what you chose for it."), **An approximate location** with the five sizes at this place's latitude in both units ("The map shows a circle this size. Your device is somewhere in it, and can be near its edge."), and **The exact location** ("On the public map, Roadway Biome shows the street block, never the exact spot. Its server works the block out, and a block can take a while to appear. To see it or have it corrected, contact Roadway Biome.").
   - Under the exact choice, when it is chosen: "If no block can be shown:" and the five sizes.
   - When the server receives no location at all, both the approximate and the exact choice are greyed with "The server doesn't receive a location." and the same link, and only No location is left (added while building; see R6).
   - A size finer than the server receives is greyed, with "The server receives a larger area, so the map can't show a smaller one." and a link "Change what the server receives" to the Sharing page. The exact choice is greyed with "The server doesn't receive the exact location." and the same link. For an own server the exact choice isn't offered.
   - With no location on the place: no choices, and "This place has no location, so there is nothing to show."
   - A closed panel, "What the public map is given", shows PR 2c's preview for the choice as it stands: the place's entry, or "Nothing about this place." In the Sharing form it passes the form's unsaved choice as `location` and `location_size`. The preview judges the https rule by the file's protocol and answers no reason: an `exact` choice under an http upload shows "Nothing about this place." (every save writes Traffic Monitor's server as https, so only a hand-edited file reaches it).
   - No location is sent at the size of the start or of the limit, never smaller: the API refuses `off` below the level's size (PR 2c's R2).
   - The preview has no server parameter. While the Sharing form is changing the server, the panel says "Save the new server first to see what the public map is given." and asks nothing (maintainer, Task 1's stop).
2. **The deploy review,** while the map is on: a block set apart from the review's other lines, headed "On the public map".
   - Its line names the kind in full (the width is an example): "This place will show as its street block, from the exact location.", "This place will show as an approximate location, 0.8 mi (1.4 km) across.", or "This place won't be on the public map."
   - Under it, where the choice came from: "The same as your last place.", "As you chose for this place before.", or "The same as the default."
   - Under that, one box, "Show this place differently", which opens the control. Unticking it puts the starting choice back.
   - Deploy sends the choice. A refused deploy (`map_off`, the 422) shows the API's message beside the button, the unit hasn't moved, and the review says "Close this and open it again to see what changed."
3. **A place's panel on the Location page,** while the map is on, for the place in use and used places:
   - a line (the width is an example): "Public map: its street block", "Public map: an approximate location, 0.8 mi (1.4 km) across", "Public map: not shown", or, for a place chosen to show that the list leaves out (`map.listed` false), "Public map: chosen, but not listed" with the reason ("this place has no usable location" when the place's `areas` is empty, which the API answers both for no point and for a point the square can't take; else "the map lists 200 places at most");
   - a button "Public map", which opens the dialog.
4. **The dialog** ("Public map: <the place's name>"): the control with its choices open, starting at the place's display, or at No location for a place with none. Save and Cancel.
   - At a used place the exact choice is offered only when the place is shown that way already, with "The street block is chosen while the device is at the place. If you change it here, it can't be chosen again." The choice stays live, with the warning, until the dialog saves.
   - Changing a listed place between an area and its street block asks first, in a dialog titled "Change how it shows?" with the button "Change it": "This place has been shown as [its street block / an approximate location]. Someone who saw both can put them together, which narrows down where the device is. Change it?"
   - The dialog draws no sample of its own; the control's sample under the sizes is the one.
   - A save shows the place's new line; a refusal shows the API's message in the dialog. A 409 `map_off` closes the dialog after its message and loads the page's state again.
5. **The Sharing form.**
   - The public map box is offered for both servers. For an own server its sentence is "Each place you choose, as an approximate location. What your server does with it is up to you."
   - Ticking the box, once live, opens the control for the place in use under it, headed with the place's name. It starts where the API says (`map_place`), never at the exact location unless this place was shown so before, and is held to the server's choice as the form has it, saved or not.
   - The save's `place_map` names the place: `{survey_id, display, size}`, the id from `GET /sharing`'s `map_place.survey_id`. A 409 `place_changed` shows the API's message ("The place in use changed. Reload the page and try again.") and the form loads the state again before the admin chooses again.
   - Beside the choices: "An approximate location shows this place's counts and no street. The exact location names the street, shows the road's details such as its speed limit, and is what a neighbour looking for their street will find."
   - With no place in use: "No place is in use, so nothing shows yet. You choose each place when you deploy it."
   - Changing the server's choice in the form to a coarser one moves the place's choice with it, and says so: "The place's choice changed to match what the server receives."
   - A save answered `places_change` opens a dialog, "This changes what the public map shows", with a line for each count above 0: "[n] places you chose before will show again.", "[n] places' areas become [size], the size the server receives.", "[n] places shown as their street block are turned off, because the server won't receive the exact location." For a count of 1 the lines are "1 place you chose before will show again.", "1 place's area becomes [size], the size the server receives.", "1 place shown as its street block is turned off, because the server won't receive the exact location." When the form's server choice is No location, the count of places turned off has its own line instead of the street-block one: "[n] places are turned off, because the server won't receive a location." (for 1: "1 place is turned off, because the server won't receive a location."). [size] is the width in both units with "across": "1.7 mi (2.8 km) across". **Save** sends the same body with the confirmation; **Cancel** leaves the form as it was.
   - The note under the server picker gains the places: "Changing the server starts its choices again, and each place's choice for the public map."
6. **The table "Who can see where this device is":** the public map's row says "Not live yet", "Not shown", "On; no place is shown yet", "1 place shown", or "[n] places shown", with ", [k] not listed" when the list leaves some out (`map_places.shown` counts the places left out too, so [n] is `shown` less `left_out`), and under it, only while the map is live, "Each place is set on the Location page."
7. **One sentence on the Sharing page,** under the table: "A copy of your data can be matched to its place on the public map by its counts.", only while `public_map_live`, as item 6's note is.
8. **Fake mode:** `TM_CONTROL_FAKE=1 TM_CONTROL_FAKE_MAP_LIVE=1` starts the app with the map live. Without the second variable nothing changes.
9. **What doesn't change:** the place form; PR 2c's API (this PR adds no route and no field, unless Task 1's stop finds the pages need one, which is then named there); `flows.json`; the notice; the public map box's "Not live yet".

## Where the code stands that this plan touches

Read at `origin/dev` `35a708ad`; PR 2c's additions are named as its plan has them.

- **The control:** `tm-control/ui/src/components/LocationChoice.vue` (props `areas`, `unit`, `noneNote`, `areaNote`, `noSizesNote`, `exactOff`, `noExact`, `detailsTitle`, `label`, `disabled`, `defaultChoice`, `differentLabel`; the line "{choice}, the same as the default"; the box decided once at mount, so a parent restarts it with a new `:key`), `components/areas.ts` (`Choice`, `Size`, `exactness`, `areaWords`, `choiceWords`), `components/AreaSample.vue`.
- **The review:** `modules/location/DeployReview.vue` (the state is taken as plain constants when it opens; `sharingLine`; the keep-pictures box; the deploy's body).
- **The page:** `modules/location/LocationPage.vue` (one expansion panel per place, with the buttons Mounting or Deploy here, Edit, Correct location, Time zone), `PlaceDetails.vue`, and `TimeZoneDialog.vue`, the pattern for a dialog on a place (an `open` model, `openings` as the control's key, `saved` and `stale` emits).
- **The form:** `modules/sharing/SharingForm.vue` (`publicMap`, `mapReason`, the box shown only for the maintainer's server, the body's `public_map`), `SharingPage.vue`, `WhoSees.vue` (the `map` row).
- **PR 2c's API** (read at its head `f84fbcd8`): `GET /surveys` (`surveys[].map`, schema `PlaceMap` `{display, size, listed}`, both null for none chosen; `surveys[].map_start`, `MapStart` `{display, size, source}`, null while the map is off; `public_map`, `MapState`), `PUT /surveys/{id}/map` (body `MapChoice` `{display, size}`), `GET /surveys/{id}/map/preview` (query `display`, `size`, `location`, `location_size`; answers `MapPreview` `{listed, payload}`; no server parameter), the deploy's `map` (`MapChoice`), `GET /sharing` (`map_places` `{shown, left_out}`, `map_place` `MapPlace` `{survey_id, display, size, source, has_location}`), `PUT /sharing` (`place_map` `PlaceMapIn` `{survey_id, display, size}`, `confirm_places`, 409 `places_change` with `detail` `{shown, resized, turned_off}`, 409 `place_changed`).
- **Fake mode:** `tm-control/backend/tm_control/app.py` (`create_app` loads the manifest), `core/settings.py` (`FAKE_MANIFEST`), and `TM_CONTROL_FAKE_PICTURES` as the pattern for a fake-mode variable.
- **Tests:** `tm-control/ui/tests/location-choice.spec.ts`, `deploy-review.spec.ts`, `location-page.spec.ts`, `place-details.spec.ts`, `sharing-form.spec.ts`, `sharing-page.spec.ts`, `who-sees.spec.ts`, `fake-api.ts`; `tm-control/backend/tests/test_app_core.py` (fake mode's start).

## Global Constraints

- **The names and the words are those in "What it must do".** No task picks another, and the words change only by the maintainer's edit.
- **The API's answer wins.** The page never stores, computes, or shows a display the API didn't answer or accept, and it shows a refusal in the API's words.
- **The mirrored rule lives in `placeMap.ts` only,** and its spec uses the same table as PR 2c's `test_held_makes_a_choice_no_finer_than_the_level` and `test_the_limit_for_each_level`.
- **No coordinate, area, or host in a console message or an error shown to a viewer.** The preview panel is an admin's.
- **UI work follows `tm-control/ui/README.md`:** conventional Vuetify, the one dark theme, system fonts, 44 px targets, results beside the form, no toasts, sentence case. Each UI task's implementer loads the `frontend-design` skill and works test-first; the README's rules win over the skill's taste. New design notes go in the README.
- Only `PinMap.vue` imports `maplibre-gl`. This PR draws no map.
- The API files (`tm-control/ui/src/api/openapi.json`, `schema.d.ts`) change only if Task 1 adds something to the API, and are then regenerated in that commit.
- No coordinate in any fixture, commit, PR text, or screenshot other than the docs' example `45.52252, -122.69120`, the fixtures' `45.0, -122.0`, and the square's fixed cases. No host in a fixture but `tb.example.invalid`, `other.example.invalid`, and the maintainer's public one.
- A sensor's heading and pose belong to the Mounting form: nothing here reads, writes, or shows them.
- The public map box stays "Not live yet": `tmsetup_sharing_public_map_live` keeps its default.
- No request to a public Overpass server, Nominatim, or another volunteer-run OpenStreetMap service, by a test, a session, or the code.
- Plate Recognizer is shelved: no change, pin, or bench item for it.
- Every commit ends with the trailer block from the repo's `CLAUDE.md` (Assisted-by / AI-Model / AI-Effort / AI-Role); never `Co-Authored-By`. Docs follow "Writing docs" in `docs/development/contributing.md`; `mkdocs build --strict` passes. Nothing public names a device, a bench site, a partner, a private repository or server, or another product as an example.
- The PR's title starts `map-area PR 2d: `, and its first body line is the `Series:` line.
- On a dev Pi: Frigate's detection, snapshots, and recording stay off. No item in this plan needs them.
- Off-device checks before each commit: the pinned Node image's `npm ci && npm run build && npm test` in `tm-control/ui`; `python -m pytest tm-control/backend/tests script/tests` for a task that touches the backend; `~/.venvs/tm-docs/bin/mkdocs build --strict` for docs tasks.

## Review Focus

1. **The page is older than the device's state.** The review or the dialog was opened, and then the map was turned off or the server's choice made coarser in another tab. The save's refusal shows in the API's words, nothing moved or changed, and the page loads its state again. Tests in Task 4 (`a refused deploy shows the message and says to open the review again`) and Task 5 (`a save refused as map_off closes the dialog and reloads`).
2. **The carried-over exact location.** A planned place whose choice starts at the last place's street block shows the full line with the box unticked, and Deploy sends `exact`. Test in Task 4 (`the line names the street block when it is only carried over`).
3. **A place with no location,** in each of the three spots: no choices, the sentence, and the deploy or the save still works and sends No location. Tests in Task 3 (`a place with no location shows the sentence and no choices`), Task 4 (`a place with no location deploys with no location for the map`), and Task 6 (`turning the map on at a place with no location sends off`).
4. **The Sharing form's unsaved choices.** The server's choice made coarser after the place's choice was made moves the place's choice and says so; unticking the map box drops `place_map` from the body; another server restarts the control. Tests in Task 6 (`a coarser server choice moves the place's choice`, `unticking the box sends no place_map`, `another server starts the place's choice again`).
5. **A phone and a keyboard.** At 375 px the control fits inside the review and the dialog without a sideways scroll, every greyed choice names its reason (`aria-describedby`), and the confirmation dialogs return focus to the button that opened them. Tests in Task 3 (`a greyed size names its reason`) and Task 9's manual item.

A viewer is covered by Task 7's tests: the table's row and nothing else.

---

### Task 1: The words and the sketches

**Files:** none (the plan's "What it must do" takes his edits).

- [ ] **Step 1: Show the maintainer, and stop:**
  - every sentence in "What it must do", items 1 to 7, in one list;
  - a text sketch of each spot at 375 px: the deploy review's block (the box unticked, and ticked), the place's panel with its line and button, the dialog, the Sharing form with the box ticked, the `places_change` dialog, and the table's row;
  - the design note for the UI README: why a place's choice is the same control as the server's; why the review's line is set apart; why nothing shows while the map isn't live;
  - anything the sketches need from the API that PR 2c doesn't answer.
- [x] **Step 2: Take his edits** into "What it must do". Nothing is built before this.
  - **Taken 2026-12-04:** "go with your recommendations, words as written". The words stand; added at the stop and taken: the singular lines and the [size] form of item 5's dialog, the question's title and button in item 4, the table's sentence only while live, and the panel's sentence while the server changes (item 1). The three open points: "Roadway Biome" is named; "Show this place differently" for all three sources; the dialog draws no sample of its own. The design note for the README is the one shown at the stop (one control; the review's block set apart; nothing while the map isn't live or on).

### Task 2: Fake mode's switch

**Files:**
- Modify: `tm-control/backend/tm_control/app.py`, `tm-control/ui/README.md` (the fake-mode section), `CLAUDE.md` (the fake-mode commands)
- Test: `tm-control/backend/tests/test_app_core.py`

**Interfaces:**
- Produces: in `create_app`, when `settings.fake` and the environment's `TM_CONTROL_FAKE_MAP_LIVE` is `"1"`, the loaded manifest's `sharing.public_map_live` is true. Outside fake mode the variable is ignored.

- [ ] **Step 1: Write the failing tests:** `test_fake_mode_can_start_with_the_map_live` (`GET /sharing`'s `public_map_live` true), `test_the_map_switch_does_nothing_outside_fake_mode`, `test_fake_mode_starts_with_the_map_not_live`.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write it.**
- [ ] **Step 4: Run** `python -m pytest tm-control/backend/tests`. PASS.
- [ ] **Step 5: Commit** ("Let fake mode start with the public map live").

### Task 3: The control for a place

**Files:**
- Create: `tm-control/ui/src/modules/location/placeMap.ts`, `tm-control/ui/src/modules/location/PlaceMapChoice.vue`, `tm-control/ui/tests/place-map.spec.ts`, `tm-control/ui/tests/place-map-choice.spec.ts`
- Modify: `tm-control/ui/src/components/LocationChoice.vue`, `tm-control/ui/tests/location-choice.spec.ts`, `tm-control/ui/tests/fake-api.ts`, `tm-control/ui/README.md`

**Interfaces:**
- Produces, `LocationChoice.vue` (every new prop optional, so the Sharing page's uses don't change):
  - `sameAs?: string`: the words after the line's comma (default "the same as the default").
  - `finest?: Size`: sizes finer than it are disabled and can't be picked; `finestNote?: string` is shown under the sizes while any is disabled, and each disabled size names it (`aria-describedby`).
  - `exactNote?: string`: replaces the exact choice's own note.
  - slots `finest-link` and `exact-off-link` (after the two reasons) and `exact` (under the exact note, while the exact choice is on).
- Produces, `placeMap.ts`:
  - `type MapChoice = components['schemas']['MapChoice']`, `MapLimit`, `MapStart`, `MapState` likewise.
  - `toChoice(map: { display: MapChoice['display']; size: Size }): Choice` (`off` → `none`, `area` → `approximate`) and `toMap(choice: Choice): MapChoice`.
  - `limitFor(server: Choice, target: 'maintainer' | 'own' | null): MapLimit` and `held(chosen: MapChoice, limit: MapLimit): MapChoice`: the API's rule, for a server choice a form hasn't saved.
  - `kindWords(chosen: MapChoice, areas: AreaSize[], unit: Unit): string`: "its street block", "an approximate location, 0.8 mi (1.4 km) across" (the width is an example), "not shown".
  - `startWords(source: MapStart['source']): string`: item 2's three.
- Produces, `PlaceMapChoice.vue`: `v-model` a `MapChoice`; props `placeId: string`, `areas: AreaSize[]` (empty for a place with no location), `limit: MapLimit`, `unit: Unit`, `start?: MapStart` (with it, the line and the box "Show this place differently"; without, the choices open), `usedPlace?: boolean` (the exact choice only while the value is `exact`), `server?: Choice` (the server's choice to preview by, when a form hasn't saved it). It asks `GET /surveys/{placeId}/map/preview` when the panel opens and when the choice changes while it is open, and shows the answer's place entry as lines, or "Nothing about this place."
- `fake-api.ts` gains a places state with the map on (`MAP_ON`: a place in use `area 4` listed, a planned place whose `map_start` is `last_place`, a used place set `off`, a used place with none) and a preview answer.

- [ ] **Step 1: Write the failing tests.**
  - `place-map.spec.ts`:
    - `limitFor follows the API's table`: none → `{off, null}`; approximate 4 → `{area, 4}`; exact for the maintainer's → `{exact, 1}`; exact for an own server → `{area, 1}`; no target → `{off, null}`.
    - `held follows the API's table`: the cases of PR 2c's `test_held_makes_a_choice_no_finer_than_the_level`, one for one.
    - `toChoice and toMap are each other's inverse`, `kindWords names each kind in full`, `startWords`.
  - `location-choice.spec.ts`: `sameAs replaces the line's last words`; `sizes finer than finest are disabled and name the note`; `a disabled size can't be picked by keyboard`; `exactNote replaces the note`; `the exact slot shows only while exact is chosen`; `without the new props the control is as before` (the file's existing cases still pass).
  - `place-map-choice.spec.ts`:
    - `the three choices carry the place's words`;
    - `a greyed size names its reason` and links to `/sharing`; `the exact choice is greyed with its reason`; `an own server is offered no exact choice`;
    - `with a start, the line and the box; unticking puts the start back`;
    - `the fallback size shows under the exact choice and is the value's size`;
    - `a place with no location shows the sentence and no choices`, and its value is `off`;
    - `a used place is offered the exact choice only while it is shown that way`;
    - `the panel asks the preview for the choice as it stands`, with `location` and `location_size` when `server` is given; `the panel says when nothing is given`; `a failed preview shows the API's message`.
- [ ] **Step 2: Run** the UI's tests. The new ones fail.
- [ ] **Step 3: Write it.** The README gains the design note from Task 1 and the control's new props.
- [ ] **Step 4: Run** `npm run build && npm test`. PASS.
- [ ] **Step 5: Commit** ("Add the control for how a place shows on the public map").

### Task 4: The deploy review

**Files:**
- Modify: `tm-control/ui/src/modules/location/DeployReview.vue`, `tm-control/ui/tests/deploy-review.spec.ts`, `tm-control/ui/README.md`

**Interfaces:**
- Consumes: Task 3; `state.public_map`, `place.map_start`, `place.areas`.
- Produces: while `state.public_map.on`, item 2's block; the deploy's body carries `map` (the control's value, or `{display: "off", size}` at the start's size for a place with no location). While it is off, no block and no `map`.

- [ ] **Step 1: Write the failing tests** in `deploy-review.spec.ts`.
  - `with the map off the review says nothing about it and sends no map`.
  - `the block is set apart and names an approximate location in full`, with `MAP_ON`'s planned place: the line, "The same as your last place.", the box unticked, and Deploy's body `map` `{area, 4}`.
  - `the line names the street block when it is only carried over`: `map_start` `{exact, 4, last_place}` → "This place will show as its street block, from the exact location.", and the body's `map` is `{exact, 4}`.
  - `a place shown before starts as it was`: "As you chose for this place before."
  - `ticking the box opens the control, and the line follows the choice`; `unticking puts the start back`.
  - `a place with no location deploys with no location for the map`.
  - `a refused deploy shows the message and says to open the review again`: 409 `map_off` and the 422.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write it.** The review's state stays plain constants taken when it opens.
- [ ] **Step 4: Run** `npm run build && npm test`. PASS.
- [ ] **Step 5: Commit** ("Show in the deploy review how the place will be on the public map").

### Task 5: The place's line and its dialog

**Files:**
- Create: `tm-control/ui/src/modules/location/PlaceMapDialog.vue`, `tm-control/ui/tests/place-map-dialog.spec.ts`
- Modify: `tm-control/ui/src/modules/location/LocationPage.vue`, `PlaceDetails.vue`, `tm-control/ui/tests/location-page.spec.ts`, `place-details.spec.ts`

**Interfaces:**
- Consumes: Task 3; `ConfirmDialog.vue`; `TimeZoneDialog.vue`'s pattern.
- Produces, `PlaceMapDialog.vue`: an `open` model; props `place: SurveyOut`, `map: MapState`; emits `saved: [place: SurveyOut]` and `stale: []` (the page loads its state again). It saves with `PUT /surveys/{id}/map`.
- Produces, `PlaceDetails.vue`: item 3's line. `LocationPage.vue`: the button and the dialog, for the place in use and used places while `public_map.on`.

- [ ] **Step 1: Write the failing tests.**
  - `place-details.spec.ts`: `the line for each display` (block, area with its width, not shown, no choice yet as not shown); `a chosen place the list leaves out says why`; `no line while the map is off`.
  - `location-page.spec.ts`: `the Public map button shows for used places and the place in use while the map is on`; `never for a planned place`; `never while the map is off`; `a saved choice updates the place's line`.
  - `place-map-dialog.spec.ts`:
    - `it opens at the place's display, and at No location for a place with none`;
    - `saving an area sends it and closes with the place`;
    - `changing a listed place from an area to its block asks first`, and `…from its block to an area`; `Cancel in the question keeps the dialog open and sends nothing`;
    - `changing a size, turning a place off, and showing an unshown place ask nothing`;
    - `a used place's block choice warns that it can't be chosen again`;
    - `a refusal shows the API's message`; `a save refused as map_off closes the dialog and reloads`;
    - `opening it again starts from the place as it is now` (a new key for the control).
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write it.**
- [ ] **Step 4: Run** `npm run build && npm test`. PASS.
- [ ] **Step 5: Commit** ("Change how a place shows on the public map from its panel").

### Task 6: The Sharing form

**Files:**
- Modify: `tm-control/ui/src/modules/sharing/SharingForm.vue`, `tm-control/ui/tests/sharing-form.spec.ts`, `tm-control/ui/tests/fake-api.ts`, `tm-control/ui/README.md`

**Interfaces:**
- Consumes: Task 3; `state.map_place`, `state.map_places`; PR 2c's `place_map`, `confirm_places`, and `places_change`.
- Produces: item 5. The body's `public_map` is `shareData && publicMap` for either server; `place_map` is `{survey_id: map_place.survey_id, ...the control's value}` while the box is ticked and a place is in use, and absent otherwise; `confirm_places` is sent only from the dialog's Save. A 409 `place_changed` shows its message and emits `reload`.

- [ ] **Step 1: Write the failing tests** in `sharing-form.spec.ts` (the state with the map live; `fake-api.ts` gains `SHARING_LIVE` and a `places_change` answer).
  - `the box is offered for an own server in its own words, with no exact choice in the control`.
  - `ticking the box opens the control for the place in use`, headed with its name, starting at `map_place`.
  - `the save sends the place's choice` (with `map_place.survey_id`); `unticking the box sends no place_map`; `a save refused as place_changed shows the message and reloads`.
  - `a coarser server choice moves the place's choice` and shows the sentence; `a finer one leaves it`.
  - `turning the map on at a place with no location sends off`; `with no place in use the form says nothing shows yet and sends no place_map`.
  - `another server starts the place's choice again`.
  - `a save answered places_change opens the dialog with a line for each count`; `Save in it sends the same body with confirm_places`; `Cancel leaves the form as it was and sends nothing`.
  - `the server note names the places' choices`.
  - `while the map is not live the box is disabled and no control shows`.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write it.** The rules for the boxes stay in `SharingForm`, as the README says.
- [ ] **Step 4: Run** `npm run build && npm test`. PASS.
- [ ] **Step 5: Commit** ("Choose the place in use's display when the public map is turned on").

### Task 7: The table's row and the page's sentence

**Files:**
- Modify: `tm-control/ui/src/modules/sharing/WhoSees.vue`, `SharingPage.vue`, `tm-control/ui/tests/who-sees.spec.ts`, `sharing-page.spec.ts`

- [ ] **Step 1: Write the failing tests.**
  - `who-sees.spec.ts`: `the map's row for each state`: not live; live and off; on with `shown` 0; 1; 3; 3 with `left_out` 1. `the row says where each place is set`. `a viewer sees the same row`.
  - `sharing-page.spec.ts`: `the page says a copy can be matched to its place on the map`, under the table.
- [ ] **Step 2: Run** them. They fail.
- [ ] **Step 3: Write it.**
- [ ] **Step 4: Run** `npm run build && npm test`. PASS.
- [ ] **Step 5: Commit** ("Say in the table how many places the public map shows").

### Task 8: Docs, screenshots, and the plan's public copy

**Files:**
- Modify: `docs/use/sharing.md`, `docs/use/location.md`, `docs/development/tm-control.md`, `tm-control/ui/README.md`, `CLAUDE.md`
- Modify or create: the screenshots in `docs/assets/images/` that show a changed spot (`sharing-page.png`, `location-deploy-review.png`, `location-page.png`, and, added after the whole-branch review, `sharing-public-map-place.png` for the Sharing form's control), taken in fake mode with the map live
- Create: `design/plans/2026-12-03-map-area-public-map-pages.md`

- [ ] **Step 1: The docs.**
  - `sharing.md`: under "Choose what the device shares", a section "Show places on the public map": that the map isn't live yet and the box says so; once it is, what turning it on asks, what each choice shows, the question when a save changes what the map shows, and an own server. The table's row. The sentence on a copy and its counts.
  - `location.md`: under "Move or turn the device", the review's block; a section "How a place shows on the public map": the line, the dialog, why a past place can only be an approximate location, and the 200 places. Both say they appear only once the map is on.
  - `tm-control.md` and the UI README: `PlaceMapChoice`, `placeMap.ts`'s mirrored rule and the spec that holds it, the dialog, the fake-mode switch.
  - `CLAUDE.md`: the `tm-control/` bullet's Location and Sharing clauses (the review's and the panel's choice; the form's turn-on), and the fake-mode commands.
- [ ] **Step 2: The screenshots,** in fake mode (`TM_CONTROL_FAKE_MAP_LIVE=1`), with the docs' example place only. A screenshot that shows the map as on says so in its caption, since a reader's own page says "Not live yet".
- [ ] **Step 3: The plan's public copy:** this plan, kept in `design/plans/` beside PR 2c's.
- [ ] **Step 4: Run** every off-device check and `mkdocs build --strict`. PASS.
- [ ] **Step 5: Commit** the docs and screenshots, then the plan's copy.

### Task 9: Pi plan and the PR

**Bench needs:** one `pii_free` unit with a camera entry enabled in `config.yml` (no detector needed), about 2 hours, after PR 2c's bench. A hand edit of `manifest.json` (the map set live, put back afterwards), asked for first. No migration. Frigate's detection, snapshots, and recording stay off.

- [ ] **Step 1: Pi plan,** as a logged `tmdev check`. Setup as PR 2c's: the catcher as the unit's own server over http, a placeholder token, a place at the docs' example point deployed.
  1. The whole installer of the branch; the device suite passes. As installed: the Location page and the deploy review show nothing about the map, and the Sharing box is disabled with "Not live yet."
  2. The map set live by hand. On the Sharing page: tick the box, the control opens for the place in use at the default; save with the third size: the table's row says "1 place shown", and the catcher's next deployments attribute holds the place with radius 340.
  3. The deploy review for a second place at the fixtures' point: the block says an approximate location "the same as your last place"; deploy: the catcher lists both. The place's panel shows its line.
  4. The dialog on the first place, now used: change its size, then turn it off: sent each time within a minute. No exact choice is offered (an own server).
  5. Make the server's choice coarser on the Sharing page: the dialog lists the count; Cancel saves nothing (the catcher receives nothing new); Save moves the places.
  6. Untick the map and save, tick it again: the dialog says how many places will show again.
  7. A viewer: the table's row, and no control anywhere.
  8. Put back: the map off, the manifest's flag false, the service restarted; the pages show nothing about the map again.
  9. **Manual, the maintainer's,** on a phone on the hotspot at about 375 px, with the map live: turn the map on for the place in use; deploy a place and read the block; change a past place; make the server's choice coarser and read the dialog; and, on a unit sharing the exact location over https with his own token, choose a place's street block in the review and change it to an area in the dialog (the question).
- [ ] **Step 2: Every off-device check once more** on the final branch; `git grep` the branch and its messages for issue numbers that aren't this repository's, device names, addresses, the catcher's address, and any coordinate that isn't allowed.
- [ ] **Step 3: The PR's text,** the template filled in, "Closes #435".
  - Title: `map-area PR 2d: Choose how each place shows on the public map`.
  - First body line: `Series: map-area PR 2d of 6 planned · stacked on <PR 2c's number, or dev> · next: PR 3, the map choices in a downloaded copy and sharing by file (#399) · map: #397`.
  - The release note: "The pages for the public map are in place for when it goes live: you'll choose how each place shows (an approximate location of a size you pick, its street block, or not at all) when you deploy it, from the place's panel, and when you turn the map on. The map is still not live, so none of this shows yet."
  - Also: the Docs list; the screenshots; the Pi plan's results; the limits (the street block was checked in fake mode and by hand only; the sizes are shown on the drawn sample, not on a map of the place); and the AI-assistance section.
  - The maintainer reads the commit messages and the PR text before any push.

## Later

- **PR 3:** the map choices and the record of what was agreed in a copy, and sharing by file.
- **The area on the real map,** with internet: #436. The page's sentence "with no internet the sizes are shown on a sample" comes with it.
- **Going live:** the notice's public map section, the flag, and a first-run step for the map if one is wanted.

