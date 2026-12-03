# mounting-ux: a shorter Mounting page that says what a save writes (PR 1 and PR 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Series:** `mounting-ux`, two planned. **PR 1** = the page's shape: a help button on each field that has help, rows that fold, the two directions as a table, and the sentences moved to their places (the UI only). **PR 2** = the list above Save that says what this save writes, and three example streets (each needs a small addition to the API). PR 2 is stacked on PR 1, and both merge after one bench on PR 2's head.

**Goal:** The Mounting page is about half as tall for the same unit, a person who comes back to change one number reaches it and Save without reading a paragraph, the page says above Save what this save writes, and a street can be started from an example.

**Architecture:**
- **Two small components carry the shape.** `FieldHelp.vue` puts a help button at the end of a field's row and the help under the field. `FoldRow.vue` is a row that shows a title and a value and opens when pressed. Every field's help and every row on the page use these two, so there is one of each to read and to keep.
- **One file holds the rule for rows.** `rows.ts` says which rows start open, when one opens itself, and what each row's title shows. It holds no rule of the API's.
- **The API says what a save writes.** The dry run's answer and the page's state gain `writes` (for each sensor a save would write, every field it would change) and `would_write`. The page builds each line of the list from them and compares nothing itself.
- **One table of words.** `saveFields.json` gives each field the API can name its words and its place in the list. A Python test holds the table to the backend's list of fields, so a field added to the API fails the suite until the page has a word or a place for it.
- **The example streets are the API's,** beside the usual mounts, and choosing one only fills the form.

**Tech Stack:** Vue 3 and Vuetify 3 (components and utility classes only), TypeScript, Vitest; FastAPI and Pydantic for the two additions; pytest; Material for MkDocs. No new dependency.

**Spec:** "What it must do" below. It comes from a design that isn't published; where they differ, this plan wins and the builder says so.

**Repo:** `glossyio/traffic-monitor`. PR 1 on `feature/mounting-page-rows/431` off `dev`; PR 2 on `feature/mounting-save-list/432`, stacked on PR 1's branch. All paths below are relative to the repo root.

**Status:** written 2026-12-02 against `dev` at `756c7254`.
- **Base:** `dev`. Nothing open changes the Mounting page's files (`MountingPage.vue`, `RadarAim.vue`, `radarAim.ts`, `HeadingDial.vue`, `mounting.py`, the mounting routes, `tests/mounting-page.spec.ts`).
- **Open work that shares files:**
  - The two map-area pull requests (one open, one built) change other parts of `modules/location/router.py` (the places' routes, not the mounting routes), three other paragraphs of `docs/use/location.md` (none in the Mounting sections), `docs/development/tm-control.md`, `tests/test_openapi_document.py`, the committed `openapi.json` with its `schema.d.ts`, and `CLAUDE.md`.
  - An outside pull request adds an air-quality dashboard tab; it touches only the flows.
  - Handling: PR 1 touches no backend file. PR 2 regenerates `openapi.json` and `schema.d.ts` after merging `dev` into its branch and never merges those two files by hand. The docs tasks come last in each PR, after `dev` is merged in.
- **The other series that meets this one,** the radar's own settings on the Device page, is designed and not planned. "The row both series share" below says what each does.

**Size** (estimates):

| | Files | Lines | To maintain afterwards |
|---|---|---|---|
| PR 1 | about 16 | +1,300, −500; half tests | Two components of about 60 lines each, `rows.ts` (about 90 lines), one table component (about 50), and one rule that every later field on the page follows |
| PR 2 | about 20 | +1,500, −150; half tests | About 90 lines in the API, `saveList.ts` (about 160), two components (about 70 and 45 lines), one JSON table of 18 rows that each new field joins, and three rows of street numbers |

**Bench needs:** one unit with a camera and a radar, once, on PR 2's head: about two hours of the builder's logged checks and then the maintainer's five tasks on a phone. Nothing is reflashed, no database is reset, and Frigate's detection stays off.

## Decisions

The maintainer's, from the design and from his answers on 2026-12-02. Nothing here reopens them.

1. **Three places for a sentence:** on the page, behind the field's help button, or the docs only. The table in "What it must do" places every sentence.
2. **Rows that fold are plain rows,** not boxed panels: a line above, the title and its value on a button, the content at the page's full width. Measured: a boxed panel leaves 293 px inside at 375 px, the heading dial is 288 px, and one of the street's labels is cut inside the box today.
3. **The help button is an icon at the end of the field's row, and drops under the field when the row is too tight.** No label is ever cut to make room for it.
4. **Six rows:** Usual mount, Which way it faces (heading), The street, Intersection, Speed correction, The radar reports. One rule says when a row is open.
5. **The two directions are a table,** Save stays at the end and is not fixed to the screen, and nothing is remembered between visits.
6. **One list above Save, in plain words,** with "Show the names" one press away. The question keeps its heading and its two choices and loses its own lines.
7. **A sensor with no running deployment** gets a line that says one starts: "It has no running deployment; one starts with the saved values when Node-RED loads the settings."
8. **"Show the names" says that a radar's angles are uploaded too,** in the radar's own report, when a save changes them.
9. **Three example streets,** as a menu that fills the fields and records nothing. They are example streets on the page, in the docs, in the code, and in commit text, and nothing calls them typical.
10. **No UX review.** The maintainer's bench of the built page on a phone is the review, with five tasks.
11. **One bench, on PR 2's head.** Each PR gets fake-mode screenshots, the measurements, and his read of the code; the unit and the phone see the stack once.

The plan's own calls, each cheap to change before it is built:

- a. **Where each help button lands** comes from a width each field asks for (the table in Task 3), not from a breakpoint. At 375 px it sits in the row for the height, the tilt, the heading, and the angle into the road, and under the field for the two long distances.
- b. **A screen reader still hears a field's help as its description while the help is folded.** The field keeps `aria-describedby`, as today.
- c. **A row's title is a heading that holds a button** (`h2` for the page's own row, `h3` inside a sensor's section), the accordion pattern.
- d. **A row opens itself when its reason becomes true and never closes itself.** A person who folds a ticked Intersection row leaves it folded; its title still says "Yes".
- e. **The radar's line says "rise" and "fall"** where today's says "raises" and "lowers".
- f. **While Node-RED doesn't answer there is no list.** Today's warning stays, and Save is off as today.
- g. **The page's state carries `writes` and `would_write` too,** so a page as loaded can say "Nothing to save" without sending a dry run. One effect to know: Save becomes available on a form as loaded when the control app's own copy differs from the settings file (after a hand edit of the file), and the list then reads only "update this unit's settings."
- h. **The table of words is a JSON file** that the page imports and the Python test reads, as the About page's credits are.
- i. **The street row's title** uses the words in Task 5.
- j. **The heading's help button** sits in its number field's row beside **Clear**, as the angle's does.
- k. **The lane distance's new help sentence** ships in PR 2, with the example streets it explains.
- l. **The height is accepted within 10% of the estimate** (Tasks 11 and 20). Over that, the builder lists the blocks and asks; no sentence is cut to make the number.
- m. **Use these values** opens the street, intersection, and speed correction rows it fills, and not the page's Usual mount row, whose title already shows the mount.

## Where this plan stops

- No change to what a save does, to the rules of the question, to the geometry, or to any key the API already answers.
- No new page, steps, or tabs. One form, one question, one Save.
- The radar's own settings (the slowest speed, the signal threshold, extra commands) are another series. So are sending a radar its angles again (issue 428) and adding a radar from the control app.
- Nothing records which example street a street's numbers started from.
- The help button and the rows are used on the Mounting page only.

## Global Constraints

- **Conventional Vuetify 3.** Components, props, and utility classes. No new `<style>` block and no new dependency; `tm-control/ui/README.md`'s rules win over taste.
- **375 px first.** No horizontal scroll at 375 or at 320 px. Every press target is at least 44 px. Nothing depends on hover.
- **The hotspot with no internet.** No new request to anywhere but the device's own API. Icons come from `@mdi/js`.
- **The page works nothing out.** Every number shown comes from the API. The page formats, chooses words by the API's flags, and compares shown text only to choose a highlight.
- **The bench's sentences stay word for word** (the list in "What it must do"). The diff of `radarAim.ts` and the two pages shows none of them changed, only moved.
- **"Example streets", never "typical".** No project, product, or map service is named as an example of anything.
- **The API only gains.** PR 1 changes no file under `tm-control/backend/`. PR 2 adds keys and changes none: `changes`, `ask`, `suggested`, `new_deployments`, and `review()` are untouched, and no existing assertion in `tests/test_mounting.py` or `tests/test_api_mounting.py` is edited.
- **Nothing new is remembered between visits.** The Units choice stays the page's only stored value.
- **Tests first,** each task. The UI suite runs in the device's pinned Node image (`podman run … node:22.23.4-alpine sh -c 'npm ci && npm run build && npm test'`, from `CLAUDE.md`); the backend suites run once under Python 3.13 or 3.12 before a push.
- **UI tasks** load `frontend-design`, `superpowers:test-driven-development`, and `superpowers:verification-before-completion`. The constraints here win over the design skill's taste.
- **Each new component starts with a comment that says what it is for,** as `Marked.vue` does. The maintainer reads all UI code and has little front-end experience: small files, plain names, no cleverness.
- **Commits** end with the repository's `Assisted-by` trailer block. No AI-provenance comments in code.

## Review Focus

What the spec implies and no task's tests would otherwise exercise, most likely first. Each has its test in the task named.

1. **A folded row holds a field in error.** A person types a bad number, folds the row, and Save is off with nothing in sight to say why. Expected: the folded row shows the "Needs attention" mark, and a field the API refuses opens its row (Task 9).
2. **A narrower phone or a larger font.** Expected: no horizontal scroll at 320 px, the help button under the field where the row is tight, and no label cut that isn't cut today (Tasks 11 and 20, measured).
3. **The dry run fails, or Node-RED stops answering, while the list is shown.** Expected: the list never states what the last answer no longer supports; Save is off and the list is the last answered one or none (Task 17).
4. **The page and the API are of different versions for a moment during an update.** Expected: an answer with no `writes`, `would_write`, or `streets` leaves the page working as it does today, with no example button and Save on for a changed form (Tasks 17 and 18).
5. **More than one radar, a radar with no camera, and long sensor names.** Expected: each row's button points at its own content (unique ids), a line of the list wraps inside 343 px, and the table doesn't scroll sideways (Tasks 6, 8, and 20).

## What it must do

### The help button

- A 44 px icon button (a question mark in a circle) at the end of a field's row. Pressing it opens the help in a paragraph under the field, in the page's flow; pressing it again closes it.
- It is named for its field ("Help: Height above the road"), says whether it is open (`aria-expanded`), and points at its paragraph (`aria-controls`).
- The paragraph stays open until it is closed. A load of the page closes every help.
- When the row is too tight for the whole label and the button, the button goes on the next line under the field.

### Every sentence, and where it goes

"Help" means behind the field's help button. A sentence not listed (a label, a button, an error) stays as it is.

**The page and a sensor's five**

| Today | After |
|---|---|
| "How the unit is mounted at this place. The numbers are stored with each deployment and help place the recorded paths on a street plan." | The first sentence stays. The second leaves the page; the docs have it. |
| "North is up on a map. A phone's compass shows magnetic north unless it is set to true north. If you only know the compass point, tap it." | Help, inside the heading's row. |
| "From the road surface straight below the camera up to the lens. Use a tape measure." | Help. |
| "How far the camera points down. 0 is level, 90 is straight down. Hold a phone's level app against the camera." | Help. |
| "Along the ground, from the spot right below the camera to the spot on the road at the very centre of the picture." | Help. |
| "Takes picam_h265's heading, height, and tilt." | Stays. |
| "Ticking this records it, so anyone using the data knows." (a camera's own box) | Stays, inside the camera's Intersection row. |
| "Its radar's section says whether this view takes in an intersection." | Stays. |
| "From last time: …" with **Use these values** | Stays. |

**The radar's part**

| Today | After |
|---|---|
| "How far the radar points across the road. 0 is straight along the road, 90 is straight across." | Help, first. |
| "Leave it empty for no correction: speeds stay as the radar reads them. 0 is an angle too: with the street filled in, it still corrects for lanes off to the side." | Stays under the field, word for word. |
| "Stand behind the unit, sight along it, and compare with the kerb." | Help, second. |
| "The radar calls traffic coming toward the unit inbound, and traffic going away outbound." | Help, third. |
| "If the aim is 5° off, speeds are about 3% off." | Stays. |
| "This angle is steep: see the note below." and "A lane is outside the beam: see the note below." | Stay, word for word, as links. |
| "Working it out…" | Stays. |
| "The numbers below are worked out again after each change." | Help, as the angle's last sentence. |
| "You can leave these out. They make the correction a little more exact and add the drawing." | Stays, as the first line inside the street's row. |
| "Straight across, from the unit to the near edge of the first lane that carries traffic." | Help. PR 2 adds one sentence after it: "A sidewalk, a strip of grass, and a parking lane in between are part of it." |
| "Don't know, or one shared lane (both directions use one angle, the angle into the road)" | Stays, word for word. |
| The intersection box's note (three sentences), "At this angle a vehicle crossing at a right angle reads as 36% of its speed.", and "Once saved, the Cameras page shows how to draw the zones at an intersection." | All stay, inside the Intersection row. |
| "Inbound (coming toward the unit): 20.4°. The radar reads 6.3% low without the correction, which raises its speeds by 6.7%. A vehicle is in the beam for 57.4 ft (17.5 m), about 1.3 seconds at 30 mph." and the same for outbound | A table (below). "Reads 6.3% low" is no longer shown. |
| "In the inbound lanes, nearest first, corrected speeds come out exact and 0.1% high." | Stays, under the table. |
| "Every lane in a direction gets the same correction." | Shown only together with the line before it. |
| The steep, outside, and range notes | Stay. |
| "The street isn't drawn yet: it needs … Until it is, both directions are corrected by the angle into the road." | Stays. PR 2 gives it other words when only the side is missing. |
| "Speed correction", its two choices, the two fields, and "What the typed angles do to speeds is shown just above Save." | All stay, inside the Speed correction row. |
| "In force on the radar: 20.4° inbound, 20.7° outbound." and the other read-back sentences | Stay, in the row "The radar reports". |
| "OPS243-A, firmware 1.2.1. Slowest speed reported: 5 mph. Signal threshold: 20." | Stays, inside that row. |

**The question and Save** (PR 2)

| Today | After |
|---|---|
| The question's lines, one for each change that counts | Move into the list above Save. |
| "The record of the running deployment is corrected." and "A new deployment starts now for …. Traffic already recorded keeps the old values." | Move into the list, as its lines. |
| The line above Save for each radar | Becomes a line of the list. |
| "Waiting for the radar to confirm the new angles…" (and "radars") | Stays, word for word, beside Save. |
| "Saved." and the sentences after it, with **Check again** | Stay. |

**The sentences a bench test relied on,** which stay word for word: the angle's "Leave it empty …" pair; the two links "This angle is steep: see the note below." and "A lane is outside the beam: see the note below."; "Working it out…"; "Don't know, or one shared lane (both directions use one angle, the angle into the road)"; the intersection box's three notes; "Speed correction" with its two choices, its two fields, and "What the typed angles do to speeds is shown just above Save."; and the waiting line beside Save.

### The layout

```
< Location
Mounting
<the place's description>
<its id>
How the unit is mounted at this place.

Units  (o) Feet  ( ) Metres
v Usual mount          Pole or sign post
------------------------------------------
picam_h265
Camera
v Which way it faces (heading)
  155°, south-east.
[ Height above the road    12.0 ft ] (?)
  12.0 ft (3.66 m)
(o) I measured the tilt
( ) I measured the distance
[ Tilt below level            15 ° ] (?)
[ Distance to the centre of the view
                           44.8 ft ]
  44.8 ft (13.65 m)
(?)
         (the side view)
------------------------------------------
TM_RADAR_SERIAL_PORT_00
Radar
[x] Same as picam_h265
Takes picam_h265's heading, height, and
tilt.

[ Angle into the road  20 ° ] [Clear] (?)
Leave it empty for no correction: speeds
stay as the radar reads them. 0 is an
angle too: with the street filled in, it
still corrects for lanes off to the side.
If the aim is 5° off, speeds are about
3% off.
       (the road from above)
               Inbound,     Outbound,
               toward the   going
               unit         away
Angle          20.4°        20.7°
Raises speeds  6.7%         6.9%
In the beam    57.4 ft      60.9 ft
At 30 mph      1.3 s        1.4 s
v The street           1 lane each way
v Intersection                      No
v Speed correction
  Worked out from the angle
v The radar reports
  20.4° inbound, 20.7° outbound
------------------------------------------
(the question, when it is asked)
(the list)
[Save] [Cancel]
```

**The rows.** A label and its value share a line when they fit, and the value goes under the label when they don't.

| Row | Where | Its title shows | Opens to |
|---|---|---|---|
| Usual mount | The page, once | The mount's title, or "My own measurements" | The radio group as it is today. |
| Which way it faces (heading) | Each sensor that has a dial today | "155°, south-east." or "Not set." | The dial, its field, **Clear**, and the help button. |
| The street | A radar | "Not filled in", or the lanes ("1 lane each way", "2 lanes each way and a turning lane") | The six fields (and from PR 2 the example streets). |
| Intersection | A radar; a camera with no radar | "Yes" or "No" | The box and its notes. |
| Speed correction | A radar | "Worked out from the angle", or "Typed:" and the two typed angles | Its two choices, and the two fields while the angles are typed. |
| The radar reports | A radar | The two angles, or "No answer yet", "Other angles than saved", "No angles" | The whole sentence, **Check again** where it applies, and the radar's facts. |

**When a row is open.** A folded row never hides something that needs attention.

- A row starts folded, except: the heading while it is not set; the usual mount on a page where no sensor has a height yet; the Intersection row while its box is ticked; Speed correction while the angles are typed; the radar's report while it gives other angles than the saved ones.
- The street starts folded even when it is filled in. That replaces today's rule, which opens it on a page that loads with any of the six set.
- A row opens itself when its reason above becomes true, and when the API refuses a field inside it.
- A folded row with a field in error inside, or the street while it lacks a distance, a width, or a lane, shows a warning mark beside its title, named "Needs attention". A side that isn't known is no warning.
- **Use these values** opens the rows it fills.
- The person can fold any row again. A folded row is sent and checked like an open one.

**The two directions as a table.** A compact `v-table`, the directions as columns.

- The columns' headings are "Inbound, toward the unit" and "Outbound, going away".
- The rows are the API's numbers, formatted as now: "Angle", "Raises speeds", "In the beam" (a length in the page's unit only), and the time in the beam at the speed today's sentence names ("At 30 mph"). The last two are left out when the API gives none.
- A number that changed since the answer before is highlighted in its cell, as in the sentences today.
- While the angles are typed, the first row is "Angle, if worked out" and the "Raises speeds" row is left out.

**The order inside a radar's part:** the angle's row with its help button; the "Leave it empty …" sentences; "If the aim is 5° off …"; the two links; "Working it out…"; the road from above; the table; the lanes' line; the notes; then the four rows in the order of the table above.

### The list above Save (PR 2)

Between the question and Save, whenever Node-RED answers.

```
Did the unit move or turn?
( ) No, it is where it was. I measured
    it better.
(o) Yes, it was moved or turned.

Saving will
 - start a new deployment for
   TM_RADAR_SERIAL_PORT_00: angle into the
   road 20° to 35°, the street's facts.
   Traffic already recorded keeps the old
   values.
 - send TM_RADAR_SERIAL_PORT_00 35.2°
   inbound and 35.2° outbound. Inbound
   speeds rise 14.7% and outbound speeds
   14.5%, from now on.
 - update this unit's settings.
v Show the names
[Save] [Cancel]
```

**The lines.** Each is shown only when it is true of this save, and each comes from the API's answer. Sensors are in the page's order; a sensor's own lines stay together.

| Line | When |
|---|---|
| "start a new deployment for *sensor*: *what changed*. Traffic already recorded keeps the old values." | The question is asked, the answer chosen is "Yes, it was moved or turned.", and the sensor has a change that counts. |
| "correct the running deployment's record for *sensor*: *what changed*." | Any other sensor that has a running deployment and something in *what changed*. |
| "save for *sensor*: *what changed*. It has no running deployment; one starts with the saved values when Node-RED loads the settings." | The same, for a sensor with no running deployment. |
| "send *radar* *a*° inbound and *b*° outbound. Inbound speeds rise *x*% and outbound speeds *y*%, from now on." | The save changes the radar's two angles. |
| "set the same tick on *camera*, which this radar serves." | The save writes the intersection box on a camera that a radar serves. It follows that radar's lines. |
| "update this unit's settings." | The save writes anything at all. Always last. |

- ***What changed*** lists, in the API's order: each of the heading, the height, the tilt or the distance, the usual mount, and the angle into the road that changed, with both values in the page's unit only ("height 12.0 ft to 13.0 ft", "usual mount Tripod beside the road to Pole or sign post", "heading not set to 155°"); then "the street's facts" when any of the street's six changed; then "the intersection box" when it changed, for a radar or for a camera with a box of its own.
- **The radar's line** has the cases today's line has. Both changes under 0.1%: "send *radar* *a*° inbound and *b*° outbound. Speeds change by less than 0.1%." One direction unchanged: "… Inbound speeds rise *x*%, from now on. Outbound speeds don't change." (and the other way round). Opposite signs: "Inbound speeds rise *x*% and outbound speeds fall *y*%, from now on." On a form as loaded, "The radar isn't set to the correction these values give." comes right after the first sentence.
- **A sensor the save writes with nothing in *what changed* and no change of angles** (only which of the tilt and the distance was measured, or only the control app's own copy) has no line of its own. "update this unit's settings." covers it.
- **Nothing to write:** the list is one line, "Nothing to save: these are the saved values.", with no "Saving will" above it, and Save is off.
- A new or changed line is highlighted for a moment, as the lines above Save are today.

**Show the names** is a row that folds, closed on every load, shown whenever the save writes anything. Open, it lists:

| Line | When |
|---|---|
| "Settings file: config.yml, under each sensor: *keys*" | A changed field is a key of `config.yml`. The keys are the API's names, in its order. |
| "Database: tmdb.sqlite, the deployment table" | A line starts or corrects a deployment, or says one starts. |
| "Database: tmdb.sqlite, the deployment table; setup_radar once the radar answers" | That, and a radar's angles change. With the angles alone: "Database: tmdb.sqlite, setup_radar once the radar answers". |
| "The control app's own copy: state.sqlite, survey_sensors" | Always. |
| "With the upload on (the Sharing page), the deployment's record goes to the server with these values." | With a deployment line. |
| "What the radar then reports, its two angles among it, goes to the server too." | A radar's angles change, after the sentence above. Alone it reads "With the upload on (the Sharing page), what the radar then reports, its two angles among it, goes to the server." |

**Which field goes where.** This is the table `saveFields.json` holds and the Python test checks.

| Field | Words | Values shown | Reaches a deployment's record | A key of `config.yml` |
|---|---|---|---|---|
| `heading_deg`, `pitch_deg`, `height_m`, `view_distance_m`, `mount`, `road_angle_deg` | "heading", "tilt", "height", "distance", "usual mount", "angle into the road" | yes | yes | yes |
| `lane_distance_m`, `lane_width_m`, `lanes_inbound`, `lanes_outbound`, `turn_lane`, `inbound_side` | "the street's facts" | no | yes | yes |
| `intersection` | "the intersection box" | no | yes | yes |
| `cosine_inbound_deg`, `cosine_outbound_deg` | none: the radar's line | no | no | yes |
| `measured`, `cosine_typed` | none | no | no | no |

### What the API adds (PR 2)

- **`writes`** on the answer of `PUT /surveys/{id}/mounting` and on the state of `GET /surveys/{id}/mounting`: a list with one entry for each sensor a save would write, in the answer's order of sensors, each `{sensor_type, sensor_name, fields}`. `fields` names every field whose value the save would change from the one the page was given, in this order: the five, `measured`, the angle into the road, the street's six, `intersection`, `cosine_typed`, then `cosine_inbound_deg` and `cosine_outbound_deg` (each when the angle a save writes is more than 0.05° from the file's). A sensor the save writes only into the control app's own copy has an empty `fields`.
- **`would_write`:** whether the save would write anything. It is `writes` not being empty.
- On `GET`, both describe a save of the form exactly as loaded. After a save, both describe what it wrote.
- **`streets`** on the state of `GET`, beside `mounts`: the three example streets.

| `key` | `title` | `note` | `lane_distance_m` | `lane_width_m` | `lanes_inbound` | `lanes_outbound` | `turn_lane` | `shared_lane` |
|---|---|---|---|---|---|---|---|---|
| `neighbourhood` | Neighbourhood street | No centre line: one shared lane, parking on both sides | 6.10 | 3.05 | 1 | 1 | false | true |
| `business` | Business street | One lane each way, parking on both sides | 6.10 | 3.35 | 1 | 1 | false | false |
| `arterial` | Arterial | Two lanes each way and a turning lane, no parking | 3.66 | 3.66 | 2 | 2 | true | false |

Held in metres as feet converted, as the usual mounts are: in feet they read 20.0 and 10.0, 20.0 and 11.0, 12.0 and 12.0.

### Example streets (PR 2)

```
^ The street           1 lane each way
  You can leave these out. They make the
  correction a little more exact and add
  the drawing.
  [ Start from an example street   v ]
  Example numbers for this kind of street.
  Change any you measured.
  [ Distance to the nearest traffic lane
                            20.0 ft ]
    20.0 ft (6.10 m)
  (?)
  [ Width of one lane       11.0 ft ]
  …
```

- **The control** is a button that opens a menu of the three, the first thing inside the street's row after its first line. Each entry shows the title and, under it, the note. It is a menu and not a select: nothing is chosen, the fields are filled once and then belong to the person.
- **Choosing one** replaces the distance, the width, the two counts, and the turning lane. The shared-lane street also sets the side to "Don't know, or one shared lane"; the other two leave the side as it is. Nothing is asked first: nothing is saved until Save, and Cancel puts back what was loaded.
- **The line under the button** is always there: "Example numbers for this kind of street. Change any you measured."
- **Nothing is recorded.** The street's facts are saved as if typed.
- **The line for a shared lane.** When the side is the only thing the API says is missing, the line under the drawing reads: "With one shared lane, or the side not known, the street isn't drawn and both directions are corrected by the angle into the road."

### The row both series share

The row "The radar reports" keeps the radar's facts as today: "OPS243-A, firmware 1.2.1. Slowest speed reported: 5 mph. Signal threshold: 20." When the radar's own settings get their section on the Device page (planned, another series), the line becomes "OPS243-A, firmware 1.2.1. Its other settings are under Radar settings on the Device page.", the last words a link to `/device#radar-settings`. Whichever of the two series merges second makes that change. If that section is on `dev` when Task 7 starts, Task 7 makes it; otherwise this series leaves the line as it is.

## Files

**PR 1**

| File | What |
|---|---|
| `tm-control/ui/tests/mounting-fixtures.ts` (new) | The Mounting tests' fixtures and helpers, moved out of the page's spec so new specs can use them. |
| `tm-control/ui/src/modules/location/FieldHelp.vue` (new) | The help button and its paragraph. |
| `tm-control/ui/src/modules/location/FoldRow.vue` (new) | A row that folds. |
| `tm-control/ui/src/modules/location/rows.ts` (new) | Which rows are open, and each row's title. |
| `tm-control/ui/src/modules/location/DirectionsTable.vue` (new) | The two directions' numbers as a table. |
| `MountingPage.vue`, `RadarAim.vue`, `radarAim.ts`, `HeadingDial.vue` | Use the above; sentences moved. |
| `tm-control/ui/tests/field-help.spec.ts`, `fold-row.spec.ts`, `mounting-rows.spec.ts`, `directions-table.spec.ts` (new); `mounting-page.spec.ts`, `heading-dial.spec.ts` | Tests. |
| `tm-control/ui/README.md`, `docs/use/location.md`, `docs/assets/images/location-mounting.png`, `location-mounting-radar.png` | Docs. |
| `design/plans/2026-12-02-mounting-ux.md` (new) | This plan's public copy. |

**PR 2**

| File | What |
|---|---|
| `tm-control/backend/tm_control/modules/location/mounting.py` | `WRITE_FIELDS`, `Write`, `changed_fields`, `Street`, `STREETS`. |
| `tm-control/backend/tm_control/modules/location/router.py` | `writes`, `would_write`, `streets` on the two models and routes. |
| `tm-control/backend/tests/test_api_mounting_writes.py`, `test_mounting_streets.py` (new); `test_openapi_document.py` | Tests. |
| `tm-control/ui/src/api/openapi.json`, `schema.d.ts` | Regenerated. |
| `tm-control/ui/src/modules/location/saveFields.json` (new) | The table of words. |
| `script/tests/test_mounting_save_words.py` (new) | Holds the table to the backend's fields and the upload's lists. |
| `tm-control/ui/src/modules/location/saveList.ts` (new) | The list's lines and the names, from the API's answer. |
| `tm-control/ui/src/modules/location/SaveList.vue` (new) | Draws the list and "Show the names". |
| `tm-control/ui/src/modules/location/StreetExamples.vue` (new) | The example streets' button and menu. |
| `MountingPage.vue`, `RadarAim.vue`, `radarAim.ts`, `lengths.ts` | Use the above. |
| `tm-control/ui/tests/save-list.spec.ts`, `mounting-save-list.spec.ts`, `street-examples.spec.ts` (new); `mounting-page.spec.ts`, `lengths.spec.ts` | Tests. |
| `tm-control/ui/README.md`, `docs/use/location.md`, `docs/development/tm-control.md`, `CLAUDE.md`, `docs/assets/images/location-mounting-save.png` (new), `location-mounting-radar.png` | Docs. |

---

## Part A: mounting-ux PR 1, the page's shape

### Task 1: Move the Mounting tests' fixtures to a file of their own

Mechanical. New specs need the same fixtures, and the page's spec is 2,611 lines already.

**Files:**
- Create: `tm-control/ui/tests/mounting-fixtures.ts`
- Modify: `tm-control/ui/tests/mounting-page.spec.ts`

**Interfaces:**
- Produces: `mounting-fixtures.ts` exports everything the spec defines above its first `describe`: the fixtures (`CAMERA`, `OWN_RADAR`, `AIR`, `IN_USE`, `PLACES`, `MOUNTS`, and the rest), the route keys (`SURVEYS`, `MOUNTING`, `SAVE`), the builders (`sensor`, `mounting`, `out`, `puts`, `refused`), the page helpers (`open`, `pause`, `dryRuns`, `saves`, `section`, `fieldOf`, `hasField`, `buttonOf`, `type`, `pick`, `press`), and the label constants (`HEIGHT`, `TILT`, `DISTANCE`, `HEADING`, `MEASURED_TILT`, `MEASURED_DISTANCE`, `SAME`, `STAYED`, `MOVED`). Names and bodies unchanged.

- [ ] **Step 1:** Move the definitions; the spec imports them. No test body changes.
- [ ] **Step 2:** Run `npm test -- mounting-page`. Expected: 127 passed, as before.
- [ ] **Step 3:** Commit: `Move the Mounting tests' fixtures to a file of their own`.

### Task 2: `FieldHelp.vue`, the help button

**What it is for:** one field's help. It lays out the field (and a button beside it, such as **Clear**) in a row with a help button at the end, and shows the help in a paragraph under the row while the button is pressed in.

**Files:**
- Create: `tm-control/ui/src/modules/location/FieldHelp.vue`
- Test: `tm-control/ui/tests/field-help.spec.ts`

**Interfaces:**
- Produces: `<FieldHelp label="Height above the road" :help-id="id">` with two slots: the default slot holds the field and anything beside it; the `help` slot holds the help's text. Props: `label: string` (the field's label, for the button's name) and `helpId: string` (the paragraph's id, which the caller also gives the field as `aria-describedby`). It holds its own open state, closed when made. It emits nothing.
- Markup: a `div.d-flex.flex-wrap.align-start.ga-3` holding the default slot and a `v-btn` (`icon`, `variant="text"`, `:size="44"`, `mdiHelpCircleOutline`); then `v-expand-transition` around `<p :id="helpId" v-show="open" class="text-body-2 text-secondary mt-2">`. The caller decides when the button wraps by giving its field a `min-width` (Task 3).

- [ ] **Step 1: Write the failing tests** (`field-help.spec.ts`; mount with Vuetify as `heading-dial.spec.ts` does, a plain `<input>` in the default slot, "Use a tape measure." in the `help` slot):

```ts
it('the button is named for its field and starts closed', () => {
  const button = wrapper.find('button')
  expect(button.attributes('aria-label')).toBe('Help: Height above the road')
  expect(button.attributes('aria-expanded')).toBe('false')
  expect(button.attributes('aria-controls')).toBe('h1')
  expect(wrapper.find('#h1').isVisible()).toBe(false)
})
it('a press shows the help under the field, and another hides it', async () => {
  await wrapper.find('button').trigger('click')
  expect(wrapper.find('#h1').isVisible()).toBe(true)
  expect(wrapper.find('#h1').text()).toBe('Use a tape measure.')
  expect(wrapper.find('button').attributes('aria-expanded')).toBe('true')
  await wrapper.find('button').trigger('click')
  expect(wrapper.find('#h1').isVisible()).toBe(false)
})
it('the help stays in the page while it is hidden, so the field can still be described by it', () => {
  expect(wrapper.find('#h1').exists()).toBe(true)
})
it('the button is a 44 px target and is not a submit button', () => {
  expect(wrapper.find('button').attributes('type')).toBe('button')
  expect(wrapper.find('button').attributes('style')).toContain('44px')
})
```

- [ ] **Step 2:** Run `npm test -- field-help`. Expected: FAIL, the component doesn't exist.
- [ ] **Step 3:** Write `FieldHelp.vue` to the interface above, with the opening comment that says what it is for.
- [ ] **Step 4:** Run `npm test -- field-help`. Expected: 4 passed.
- [ ] **Step 5:** Commit: `Add the help button for a field of the Mounting page`.

### Task 3: Help buttons on the five's fields

**Files:**
- Modify: `tm-control/ui/src/modules/location/MountingPage.vue` (the height, the tilt, the distance, and the introduction), `HeadingDial.vue` (the number field's row)
- Test: `tm-control/ui/tests/mounting-page.spec.ts`, `heading-dial.spec.ts`

**Interfaces:**
- Consumes: `FieldHelp` (Task 2).
- Each field keeps its label, its `max-width`, its hint, and its `aria-describedby`, and gains a `min-width`. The widths were measured on `dev` (the label's natural width at 16 px, plus the 32 px the field keeps free, plus room for another font):

| Field | Label, px | `min-width` | At 375 px (row 343) | At 320 px (row 288) |
|---|---|---|---|---|
| Height above the road | 171 | `min(13.5rem, 100%)` | button in the row | in the row |
| Tilt below level | 113 | `min(10rem, 100%)` | in the row | in the row |
| Distance to the centre of the view | 256 | `min(19rem, 100%)` | under the field | under the field |
| Degrees from north, with **Clear** (81 px) | 152 | `min(11.5rem, 100%)` | in the row | under |
| Angle into the road, with **Clear** (Task 7) | 147 | `min(11.5rem, 100%)` | in the row | under |
| Distance to the nearest traffic lane (Task 7) | 264 | `min(19.5rem, 100%)` | under | under |

- The introduction becomes "How the unit is mounted at this place."

- [ ] **Step 1: Write the failing tests** in `mounting-page.spec.ts`:
  - `'each of the height, the tilt, and the distance has a help button, closed, that opens its sentence'`: for `[HEIGHT, 'From the road surface straight below the camera up to the lens. Use a tape measure.']`, `[TILT, "How far the camera points down. 0 is level, 90 is straight down. Hold a phone's level app against the camera."]`, and `[DISTANCE, 'Along the ground, from the spot right below the camera to the spot on the road at the very centre of the picture.']`: the camera's section has one button named `Help: <label>`; the element its `aria-controls` names holds exactly the sentence and `isVisible()` is false; after a click it is true; the field's `aria-describedby` includes that id.
  - `'the introduction is one sentence'`: `wrapper.text()` contains "How the unit is mounted at this place." and not "help place the recorded paths".
  - In `heading-dial.spec.ts`, `'the help is behind a button named for the dial'`: one button named "Help: Which way it faces (heading)"; the paragraph it controls holds "North is up on a map. A phone's compass shows magnetic north unless it is set to true north. If you only know the compass point, tap it." and is not visible until pressed.
- [ ] **Step 2:** Run both specs. Expected: the new tests FAIL; the introduction's existing assertion (in `'it lists a section for each sensor, the radar after its camera'`) is edited to the one sentence.
- [ ] **Step 3:** Wrap each field's row in `FieldHelp`, move each sentence into its `help` slot unchanged, and set the `min-width`s. In `HeadingDial.vue` the field and **Clear** go in `FieldHelp`'s default slot; the dial takes the label for the button's name from its own `label` prop.
- [ ] **Step 4:** Run both specs. Expected: all pass. A test that read a help sentence from `wrapper.text()` still passes, since the text stays in the page.
- [ ] **Step 5:** Commit: `Put the five's help behind a help button`.

### Task 4: `FoldRow.vue`, a row that folds

**What it is for:** one part of the page that is rarely touched. It shows a line with a title and the part's value; a press opens the part under it at the page's full width, and another press folds it. While folded it can show a warning mark.

**Files:**
- Create: `tm-control/ui/src/modules/location/FoldRow.vue`
- Test: `tm-control/ui/tests/fold-row.spec.ts`

**Interfaces:**
- Produces: `<FoldRow v-model="open" name="street" title="The street" value="1 lane each way" :level="3" :attention="false">` with the part in the default slot. Props: `modelValue: boolean`, `name: string` (set as `data-row`, for tests), `title: string`, `value?: string`, `level: 2 | 3`, `attention?: boolean`. Emits `update:modelValue`.
- Markup, modelled on the Network page's `CollapsePanel.vue` with no card: a `div.border-t` with `data-row`; inside it a heading (`h2` or `h3`, `text-body-1`) that holds one `v-btn` (`block`, `variant="text"`, `height="auto"`, `min-height="44"`, `class="text-none justify-start px-0"`) with `aria-expanded` and `aria-controls`; the button's content is a chevron (`mdiChevronDown`, `mdiChevronUp` when open), the title, the warning icon (`mdiAlertCircle`, `color="warning"`, `role="img"`, `aria-label="Needs attention"`) only while `attention` and folded, and the value in a `span[data-row-value].text-secondary` that wraps under the title when the line is full. Then `v-expand-transition` around a `div` with the id and `v-show`, so the part stays in the page while folded.
- The id is made with Vue's `useId()`, so two rows never share one.
- If a `v-btn` can't hold two lines without a `<style>` block, the value goes on a line under the button instead (as `CollapsePanel`'s summary does) and the button's `aria-describedby` names it. The builder says which in the PR's text.

- [ ] **Step 1: Write the failing tests** (`fold-row.spec.ts`):

```ts
it('folded, it shows its title and value and hides its part', () => {
  const button = row.find('button')
  expect(button.text()).toContain('The street')
  expect(row.find('[data-row-value]').text()).toBe('1 lane each way')
  expect(button.attributes('aria-expanded')).toBe('false')
  expect(row.find(`[id="${button.attributes('aria-controls')}"]`).isVisible()).toBe(false)
})
it('a press asks to open, and the part shows when the parent agrees', async () => {
  await row.find('button').trigger('click')
  expect(row.emitted('update:modelValue')).toEqual([[true]])
  await row.setProps({ modelValue: true })
  expect(row.find('button').attributes('aria-expanded')).toBe('true')
  expect(row.find('[data-part]').isVisible()).toBe(true)
})
it('the title is a heading of the level given', () => {
  expect(row.find('h3 button').exists()).toBe(true)
})
it('the mark shows only while folded and attention is asked for', async () => {
  await row.setProps({ attention: true })
  expect(row.find('[aria-label="Needs attention"]').exists()).toBe(true)
  await row.setProps({ modelValue: true })
  expect(row.find('[aria-label="Needs attention"]').exists()).toBe(false)
})
it('two rows have different ids', () => { /* mount two, compare aria-controls */ })
it('the part stays in the page while folded', () => {
  expect(row.find('[data-part]').exists()).toBe(true)
})
```

- [ ] **Step 2:** Run `npm test -- fold-row`. Expected: FAIL, no component.
- [ ] **Step 3:** Write `FoldRow.vue` to the interface, with its opening comment.
- [ ] **Step 4:** Run `npm test -- fold-row`. Expected: 6 passed.
- [ ] **Step 5:** Commit: `Add a row that folds for the Mounting page`.

### Task 5: `rows.ts`, which rows are open and what their titles say

**Files:**
- Create: `tm-control/ui/src/modules/location/rows.ts`
- Test: `tm-control/ui/tests/mounting-rows.spec.ts`

**Interfaces:**
- Consumes: `ReadBack` and `AimForm` from `radarAim.ts`; `facingWords` from `heading.ts`.
- Produces:

```ts
export type RowName = 'heading' | 'street' | 'intersection' | 'cosine' | 'report'
export type RowsOpen = Record<RowName, boolean>
export interface RowFacts {
  heading: number | null
  intersection: boolean
  cosineTyped: boolean
  report: ReadBack['kind'] | null // null for a sensor that isn't a radar
}
// The rows that have a reason to be open: heading not set, box ticked, angles typed, the radar reports other angles
export function wanted(facts: RowFacts): RowsOpen // street is always false
// Opens each row whose reason has just become true; closes none
export function opened(open: RowsOpen, before: RowsOpen, now: RowsOpen): RowsOpen
// The page's Usual mount row: open while no sensor has a height
export function mountWanted(sensors: { height_m: number | null }[]): boolean
// The row that holds a field the API can refuse, by the API's name for it
export const ROW_OF_FIELD: Record<string, RowName>
export function streetTitle(aim: AimForm): string
export function cosineTitle(typed: boolean, inbound: string, outbound: string): string
export function reportTitle(readBack: ReadBack, inbound: string | null, outbound: string | null): string
```

- `ROW_OF_FIELD`: `heading_deg` to `heading`; the street's six to `street`; `intersection` to `intersection`; `cosine_typed`, `cosine_inbound_deg`, and `cosine_outbound_deg` to `cosine`.
- `streetTitle`, from the form's own fields (no number is worked out; the counts are the two radio groups' values): none of the six entered, "Not filled in"; something entered and no lane either way, "No lanes yet"; equal counts, "1 lane each way" or "*n* lanes each way"; both ways and unequal, "2 lanes inbound, 1 outbound"; one way only, "1 lane inbound" or "2 lanes outbound"; and " and a turning lane" after any of the last three when the box is ticked.
- `cosineTitle`: "Worked out from the angle"; typed with both fields filled, "Typed: 20.4° inbound, 20.7° outbound" (the fields' text, with the degree sign); typed with a field empty, "Typed".
- `reportTitle`: `agrees`, "20.4° inbound, 20.7° outbound" (the angles the radar reported, formatted by `radarAim.ts`'s `angle`); `none`, "No answer yet"; `differs`, "Other angles than saved"; `no_angles`, "No angles".

- [ ] **Step 1: Write the failing tests** (`mounting-rows.spec.ts`), one `it` for each function, with these cases as assertions:
  - `wanted({ heading: null, intersection: false, cosineTyped: false, report: 'agrees' })` equals `{ heading: true, street: false, intersection: false, cosine: false, report: false }`; with `heading: 155, intersection: true, cosineTyped: true, report: 'differs'` it equals `{ heading: false, street: false, intersection: true, cosine: true, report: true }`; `report: 'none'` and `'no_angles'` give `report: false`.
  - `opened`: a reason that goes false to true opens a folded row; one that stays true leaves a row the person folded as it is; one that goes true to false closes nothing.
  - `mountWanted([{ height_m: null }, { height_m: null }])` is true; with one height set it is false; with no sensors it is true.
  - `ROW_OF_FIELD` has exactly the ten keys above.
  - `streetTitle` for each of the seven cases above, by its exact words.
  - `cosineTitle` and `reportTitle` for each case above, by its exact words.
- [ ] **Step 2:** Run `npm test -- mounting-rows`. Expected: FAIL, no module.
- [ ] **Step 3:** Write `rows.ts`.
- [ ] **Step 4:** Run `npm test -- mounting-rows`. Expected: all pass.
- [ ] **Step 5:** Commit: `Add the rule for the Mounting page's rows`.

### Task 6: The usual mount, the heading, and a camera's own box as rows

**Files:**
- Modify: `tm-control/ui/src/modules/location/MountingPage.vue`
- Test: `tm-control/ui/tests/mounting-page.spec.ts`

**Interfaces:**
- Consumes: `FoldRow` (Task 4); `wanted`, `mountWanted`, `RowsOpen` (Task 5); `facingWords`.
- Produces: each `Section` of the page gains `rows: RowsOpen`, set from `wanted(…)` when the page loads and again after Cancel and after a save's reload. The page gains `mountOpen: boolean`, set from `mountWanted(state.sensors)` at the same moments. Task 7 passes `section.rows` to `RadarAim`; Task 9 changes them.
- The Usual mount row: `name="mount"`, `:level="2"`, title "Usual mount", value the chosen mount's title or "My own measurements"; inside it today's radio group, with its label.
- The heading row, for each sensor that shows a dial today: `name="heading"`, `:level="3"`, title "Which way it faces (heading)", value `facingWords(heading)`; inside it the dial. The dial keeps its group label.
- A camera with no radar: `name="intersection"`, `:level="3"`, title "Intersection", value "Yes" or "No"; inside it the camera's box and "Ticking this records it, so anyone using the data knows."

- [ ] **Step 1: Write the failing tests:**
  - `'the usual mount is a row that shows the mount, folded once a sensor has a height'`: with `CAMERA` (a height, mount `pole`) the `[data-row="mount"]` button has `aria-expanded` "false" and its value reads "Pole or sign post"; with every sensor's `height_m` null it is "true"; with `mount: null` the value reads "My own measurements".
  - `'a heading that is set is a folded row that shows it, and one that is not set is open'`: with `heading_deg: 155` the camera's `[data-row="heading"]` is folded and its value is "155°, south-east."; the "Degrees from north" field is not visible; with `heading_deg: null` it is open and the value is "Not set.".
  - `'a press opens the heading row, and the dial inside works as before'`: after a click the field is visible; typing 62 sends a dry run with `heading_deg: 62`.
  - `'a camera with no radar has an Intersection row, open while its box is ticked'`: value "No" and folded; with `intersection: true`, value "Yes" and open, and the note is visible.
  - `'two sensors with a dial have rows that point at their own parts'`: with a camera and a radar that doesn't follow it, the two heading rows' `aria-controls` differ.
- [ ] **Step 2:** Run `npm test -- mounting-page`. Expected: the new tests FAIL.
- [ ] **Step 3:** Wrap the three parts. Existing tests that type into "Degrees from north" on a sensor whose heading is set keep working, since a folded part stays in the page; a test that asserts the field is in sight opens the row first.
- [ ] **Step 4:** Run `npm test -- mounting-page heading-dial`. Expected: all pass.
- [ ] **Step 5:** Commit: `Fold the usual mount, the heading, and a camera's intersection box into rows`.

### Task 7: The radar's part: the angle's help, four rows, and the new order

**Files:**
- Modify: `tm-control/ui/src/modules/location/RadarAim.vue`, `radarAim.ts` (`AimForm` loses its `street` flag), `MountingPage.vue` (passes the rows)
- Test: `tm-control/ui/tests/mounting-page.spec.ts`

**Interfaces:**
- Consumes: `FieldHelp`, `FoldRow`, `RowsOpen`, `RowName`, `streetTitle`, `cosineTitle`, `reportTitle`.
- Produces: `RadarAim` gains the prop `rows: RowsOpen` and the event `row: [name: RowName, open: boolean]`; the page sets `section.rows[name] = open` on it. `AimForm.street` goes: the street's open flag is `rows.street` (the page's `refuse()` sets that instead; Task 9 completes it).
- The angle's row is a `FieldHelp` holding the field and **Clear**. Its help, in this order: "How far the radar points across the road. 0 is straight along the road, 90 is straight across. Stand behind the unit, sight along it, and compare with the kerb. The radar calls traffic coming toward the unit inbound, and traffic going away outbound. The numbers below are worked out again after each change." The "Leave it empty …" sentences stay under the row, always shown, then "If the aim is 5° off …".
- "Distance to the nearest traffic lane" gets a `FieldHelp` with today's sentence.
- The four rows (`:level="3"`), after the notes, in this order: `street` ("The street", `streetTitle`), `intersection` ("Intersection", "Yes" or "No"), `cosine` ("Speed correction", `cosineTitle`), `report` ("The radar reports", `reportTitle`). The street row's first line is "You can leave these out. They make the correction a little more exact and add the drawing." The title "The street (optional)" goes.
- The street row's `attention`: the API's `aim.street_missing` names something other than `inbound_side`.
- The rest of the order is "The order inside a radar's part" in the spec.

- [ ] **Step 1: Write the failing tests** (in the describe `"a radar's aim"`):
  - `'the bench's sentences are on the page word for word'`: a list of literal strings, copied from `radarAim.ts` and the two components at `756c7254` (`git show 756c7254:tm-control/ui/src/modules/location/radarAim.ts`), each found in `wrapper.text()` of a page with an angle, a ticked box, and typed angles: the "Leave it empty …" pair, the two links' words (on a state whose aim has each note), "Don't know, or one shared lane (both directions use one angle, the angle into the road)", the box's three notes, "Speed correction" with its two choices and the two fields' labels, and "What the typed angles do to speeds is shown just above Save.". The "Leave it empty …" paragraph `isVisible()` with the help closed.
  - `'the angle has a help button whose four sentences are closed until pressed'`: the button "Help: Angle into the road"; the paragraph holds the four sentences above in that order and is not visible; the field's `aria-describedby` includes its id.
  - `'the four rows show their values, folded'`: for a radar with one lane each way, no tick, a worked-out pair, and an answer that agrees: values "1 lane each way", "No", "Worked out from the angle", "20.4° inbound, 20.7° outbound"; all four `aria-expanded` "false".
  - `'a street that is filled in starts folded'` (replaces the test of today's rule).
  - `'the Intersection row is open while the box is ticked, Speed correction while the angles are typed, and the report while the radar gives other angles'`: three states, each row `aria-expanded` "true" and its value "Yes", "Typed: 20.4° inbound, 20.7° outbound", "Other angles than saved".
  - `'the street row is marked while the street lacks a distance, a width, or a lane, and not for the side alone'`: `street_missing: ['lane_width_m']` shows the mark on the folded row; `['inbound_side']` shows none.
  - `'the rows come after the drawing, in order'`: the `data-row` values inside the radar's section are `['street', 'intersection', 'cosine', 'report']`, and the first follows the `svg` of the road.
- [ ] **Step 2:** Run. Expected: the new tests FAIL.
- [ ] **Step 3:** Reshape `RadarAim.vue`. No sentence's words change; `TICK_NOTE`, `TICK_ZONES`, `crossNote`, and the read-back functions are used as they are.
- [ ] **Step 4:** Update the existing tests that opened the street by its old title or relied on it opening itself on load: they press the row's button. Run `npm test -- mounting-page`. Expected: all pass.
- [ ] **Step 5:** Commit: `Fold the street, the intersection box, the speed correction, and the radar's report into rows`.

### Task 8: The two directions as a table

**What `DirectionsTable.vue` is for:** it shows the numbers the API worked out for the two directions side by side, so each sits beside the other direction's, and highlights a number that changed.

**Files:**
- Create: `tm-control/ui/src/modules/location/DirectionsTable.vue`
- Modify: `radarAim.ts` (`directionRows` replaces `directionLines`), `RadarAim.vue`
- Test: `tm-control/ui/tests/directions-table.spec.ts`, `mounting-page.spec.ts`

**Interfaces:**
- Produces, in `radarAim.ts`: `export interface DirectionRow { label: string; inbound: string; outbound: string }` and `export function directionRows(aim: Aim, unit: Unit, typed: boolean): DirectionRow[]`, built with the formatters `directionLines` uses today (`angle`, `percent`, `shown`). Rows: `Angle` (or `Angle, if worked out` while typed); `Raises speeds` (left out while typed); `In the beam` and `At 30 mph` (each left out when the API gives none for either direction; the speed in the label is the one today's sentence names, from the same place). `directionLines` and its tests go.
- `DirectionsTable.vue`: props `rows: DirectionRow[]` and `marks?: boolean[][]`; a `v-table density="compact"` with a `thead` of an empty cell, "Inbound, toward the unit", and "Outbound, going away" (`th scope="col"`), and a `tbody` row for each row with `th scope="row"` and two cells, each number in a `Marked` (`font-weight-bold`, `on` from `marks[row][1]` and `[2]`).
- `RadarAim.vue` gives `useMarks` the rows as lines (`[words(label), number(inbound), number(outbound)]`), as it does the sentences today.

- [ ] **Step 1: Write the failing tests:**
  - `directions-table.spec.ts`, `'it draws the two directions as columns'`: with rows `[{ label: 'Angle', inbound: '20.4°', outbound: '20.7°' }, { label: 'Raises speeds', inbound: '6.7%', outbound: '6.9%' }]` the column headings read "Inbound, toward the unit" and "Outbound, going away", and the body's cells read `[['Angle', '20.4°', '20.7°'], ['Raises speeds', '6.7%', '6.9%']]`. `'a marked cell is highlighted'`: with `marks: [[false, true, false]]` only the first row's inbound cell has `tm-mark--on`.
  - `mounting-page.spec.ts`, `'directionRows gives the four rows in the page's unit'` (through the page): the radar's table reads Angle 20.4° and 20.7°, Raises speeds 6.7% and 6.9%, In the beam 57.4 ft and 60.9 ft, At 30 mph 1.3 s and 1.4 s; after **Metres** the third row reads 17.5 m and its outbound value in metres; `wrapper.text()` holds no "reads 6.3% low".
  - `'while the angles are typed the table says so and leaves the raise out'`: the first row's label is "Angle, if worked out" and there is no "Raises speeds" row.
  - `'a number that changes is highlighted in its cell'`: after a dry run answers another inbound angle, that cell has `tm-mark--on` and the outbound cell doesn't.
  - `'"Every lane in a direction gets the same correction." shows only with the lanes' line'`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Write `directionRows` and `DirectionsTable.vue`, and use them in `RadarAim.vue`.
- [ ] **Step 4:** Run `npm test -- directions-table mounting-page`. Expected: all pass. The tests of the two old paragraphs are replaced by the ones above.
- [ ] **Step 5:** Commit: `Show the two directions' numbers as a table`.

### Task 9: Rows that open themselves, and the mark (tricky)

**Files:**
- Modify: `tm-control/ui/src/modules/location/MountingPage.vue`, `RadarAim.vue`
- Test: `tm-control/ui/tests/mounting-page.spec.ts`

**Interfaces:**
- Consumes: `wanted`, `opened`, `ROW_OF_FIELD` (Task 5); `section.rows` (Task 6).
- The page keeps, for each section, the `wanted(…)` of the answer before. After each dry run's answer, each save's answer, and each change of the form, it sets `section.rows = opened(section.rows, before, now)`.
- `refuse()`: a refused field that `ROW_OF_FIELD` names opens that row of the refused sensor's section (it replaces the line that opened the street).
- `usePrevious(section)` opens `street`, `intersection`, and `cosine` where the values it fills have any of the six, a tick, or typed angles.
- `attention` for each row: `heading` while the dial's field holds text that isn't sent (its error); `cosine` while a typed field is in error; `street` as in Task 7 or while one of its fields is in error.

- [ ] **Step 1: Write the failing tests:**
  - `'ticking the box by a usual mount opens the Intersection row'`: pick the mount whose `intersection` is true; the radar's row becomes open.
  - `'a row the person folded stays folded'`: with a ticked box, fold the row, change the height, `pause()`; the row is still folded and its value still reads "Yes".
  - `'a refused field opens its row'`: the dry run answers `refused('lane_width_m', 1, …)`; the radar's street row is open and the message shows under the field. The same for `cosine_inbound_deg` and the Speed correction row.
  - `'a folded row with a bad number shows the mark'`: open the heading row, type 400, fold it; `[aria-label="Needs attention"]` is in the row's button and Save is off.
  - `'Use these values opens the rows it fills'`: with a `previous` that has lanes and a tick, the street and intersection rows are open after the press.
  - `'the report opens itself when a later answer gives other angles'`: after **Check again** answers `differs: true`, the row is open.
  - `'Cancel puts the rows back as loaded'`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. Focus stays where it was when a row opens itself; nothing scrolls.
- [ ] **Step 4:** Run `npm test -- mounting-page`. Expected: all pass.
- [ ] **Step 5:** Commit: `Open a row when it needs attention, and mark a folded one that holds an error`.

### Task 10: README and the guide, for the shape

**Files:**
- Modify: `tm-control/ui/README.md`, `docs/use/location.md`

- [ ] **Step 1:** Merge `dev` into the branch.
- [ ] **Step 2: `tm-control/ui/README.md`:**
  - "The Mounting page": the new order; the two components and what each is for; the rule for rows (the spec's list); that a folded part stays in the page and is sent; that nothing is remembered.
  - "The radar's aim on the Mounting page": the line "Never hidden: the angle, the effect of saving (above Save), and what the radar reports. …" becomes: the angle and the effect of saving are never hidden; the radar's two angles stay in sight in the row's title, and the row opens itself when they aren't the saved ones. The street's rule of opening on a page that loads with a fact set goes. The two paragraphs of numbers become the table, with why "reads low" left.
  - "Design notes": the help button (why not the field's hint, one panel, a dialog, a tooltip, or the docs alone: the reasons in "Defaults rejected" style), where it lands and the widths table from Task 3, and that the field keeps its description for a screen reader.
  - "Defaults rejected" gains: boxed panels for the rows (293 px inside at 375, the dial is 288); every part a row; steps; a tab for each sensor; Save fixed to the screen.
- [ ] **Step 3: `docs/use/location.md`,** the Mounting sections, in the guide's own voice and not this plan's: "Record how the unit is mounted" says the page folds what is rarely changed and how to open a row; a short part on the help button; "Start from a usual mount", "Which way it faces", "The street", "At an intersection", "Typing the angles yourself", and "What the radar reports" each say the part is a row and what its title shows; "What the correction does" describes the table; any sentence that left the page is in the guide ("The numbers are stored with each deployment and help place the recorded paths on a street plan." and what "reads low" meant).
- [ ] **Step 4:** Run `~/.venvs/tm-docs/bin/mkdocs build --strict`. Expected: no warning.
- [ ] **Step 5:** Commit: `Describe the Mounting page's rows and help buttons`.

### Task 11: Measure the page in fake mode, and retake the pictures

No unit is needed. A headless browser against fake mode (`TM_CONTROL_FAKE=1`; `TM_CONTROL_FAKE_RADAR` unset, then `late`), dark theme, at 375, 320, and 1280 px. The measuring script isn't part of the repository; the numbers go in the PR's text.

**The state measured,** the same as before the pass: one camera on a pole (heading 155°, 12 ft, tilted 15°), its radar following it with 20° into the road and one lane each way at 20 ft and 11 ft; and the first visit, with nothing set.

| | Before, measured on `dev` | Estimate | Accepted up to |
|---|---|---|---|
| Set, at 375 px | 4,698 px | about 2,500 | 2,750 |
| First visit, at 375 px | 3,123 px in fake mode (3,293 at the bench, with no heading) | about 2,600 | 2,860 |
| Set, at 320 px | 4,942 px | none | reported only |

- [ ] **Step 1:** Run the script for both states at the three widths. Record the page's height and each block's.
- [ ] **Step 2: Check the fit.** At 375 and at 320: `document.documentElement.scrollWidth` is the window's width (no horizontal scroll). At 375: no `.v-field-label` has `scrollWidth > clientWidth`; each help button's top equals its field's top for the height, the tilt, the heading, and the angle, and is below its field for the two long distances. At 320: list any label that is cut ("Distance to the nearest traffic lane" is cut by 8 px there, as it is today).
- [ ] **Step 3:** If a height is over what is accepted, list the ten tallest blocks and ask the maintainer. Don't cut a sentence to make the number.
- [ ] **Step 4:** With every row open and every help open, take a screenshot at 375: nothing overlaps, and the page still ends with Save.
- [ ] **Step 5:** Retake `docs/assets/images/location-mounting.png` and `location-mounting-radar.png` in fake mode, as the README says the others were taken. Commit: `Retake the Mounting page's pictures`.

### Task 12: Review, PR 1's text, and the hand-over

- [ ] **Step 1:** Run the UI suite and build in the pinned Node image. Expected: the build passes and every test passes.
- [ ] **Step 2:** Confirm `git diff origin/dev --stat -- tm-control/backend` is empty, and that the diff adds no `<style>` block and no dependency.
- [ ] **Step 3:** A whole-branch review in a fresh context, on the most capable model.
- [ ] **Step 4:** Copy this plan to `design/plans/2026-12-02-mounting-ux.md` without "Draft public texts" and "Private notes".
- [ ] **Step 5:** Draft PR 1's text from the template: the Series line first; each new component with what it is for, in one line each; the measurements; screenshots at 375 px of the set page, the first visit, and one row and one help open; the docs pages changed; "AI assistance" filled in. Show the maintainer the commits and the text. Push and open the PR on his word. It doesn't merge until the bench in Part B.

---

## Part B: mounting-ux PR 2, what a save writes, and example streets

### Task 13: The API says what a save would write (tricky)

**Files:**
- Modify: `tm-control/backend/tm_control/modules/location/mounting.py`, `router.py`
- Create: `tm-control/backend/tests/test_api_mounting_writes.py`
- Modify: `tm-control/backend/tests/test_openapi_document.py`; regenerate `tm-control/ui/src/api/openapi.json` and `schema.d.ts`

**Interfaces:**
- Produces, in `mounting.py`:

```python
# Every field a Write can name, in the order it names them
WRITE_FIELDS = (*FIELDS, "measured", *AIM_FIELDS, "cosine_typed", *COSINE_FIELDS)

class Write(BaseModel):
    sensor_type: str
    sensor_name: str
    fields: list[str]  # of WRITE_FIELDS, in its order; empty when only the control app's own copy changes

def changed_fields(
    before: Mounting, after: Mounting,
    file_pair: tuple[float, float] | None, pair: tuple[float, float] | None,
) -> list[str]:
    """Each of FIELDS, measured, AIM_FIELDS, and cosine_typed (as a bool) whose value on `after` isn't `before`'s, and,
    with both pairs given (a radar), each cosine key whose angle in `pair` is more than ANGLE_APART_DEG from
    `file_pair`'s."""
```

- In `router.py`: `MountingOut` and `MountingState` gain `writes: list[Write]` and `would_write: bool`. The loop in `save_mounting` that builds `written` and `tick_only` moves, unchanged, into one helper that `place_mounting` calls too, with the form as loaded: every sensor of the state named with the values a page would send back. A dry run's and a state's `writes` have one entry for each sensor in `written`, in the answer's order of sensors, with `changed_fields(before[key], each, radars.file(name), radars.pair(each))` for a radar and no pairs for another sensor. A save's answer lists what it wrote, and `would_write` is false when it wrote nothing.
- `review()` and its call are untouched.

- [ ] **Step 1: Write the failing tests** (`test_api_mounting_writes.py`, with the fixtures and helpers of `test_api_mounting.py`: `admin`, `recorded`, `first_place`, `put`, `item`, `mounting`, `of`, `fill_camera`, `CAMERA`, `RADAR`, `POLE`, `POLE_DISTANCE`, `CASE_A`). Where a list of fields below disagrees with the fixture, the rule in Interfaces decides and the builder says so:

```python
def test_a_dry_run_names_every_field_a_save_would_change(admin, recorded):
    in_use = first_place(admin)
    answer = put(admin, in_use, [item(CAMERA, **POLE)], dry_run=True).json()
    assert answer["would_write"] is True
    assert answer["writes"] == [{
        "sensor_type": "cameras", "sensor_name": CAMERA[1],
        "fields": ["pitch_deg", "height_m", "view_distance_m", "mount", "measured"],
    }]
    # what counts for the question is as before
    assert {(c["field"], c["counts"]) for c in answer["changes"]} == {
        ("pitch_deg", False), ("height_m", False), ("mount", False),
    }

def test_a_radars_street_and_angles_are_named(admin, recorded):
    in_use = first_place(admin)
    answer = put(admin, in_use, [item(RADAR, **CASE_A)], dry_run=True).json()
    fields = of(answer["writes"], RADAR)["fields"]
    assert [f for f in fields if f.startswith("lane")] == [
        "lane_distance_m", "lane_width_m", "lanes_inbound", "lanes_outbound"]
    assert "inbound_side" in fields and "road_angle_deg" in fields
    assert fields[-2:] == ["cosine_inbound_deg", "cosine_outbound_deg"]

def test_saved_values_sent_again_would_write_nothing(admin, recorded):
    in_use = first_place(admin)
    put(admin, in_use, [item(CAMERA, **POLE)], moved=False)
    answer = put(admin, in_use, [item(CAMERA, **POLE)], dry_run=True).json()
    assert answer["would_write"] is False and answer["writes"] == []

def test_what_was_measured_alone_is_named(admin, recorded):
    in_use = first_place(admin)
    put(admin, in_use, [item(CAMERA, **POLE)], moved=False)
    other = {**POLE, "measured": "distance", "view_distance_m": POLE_DISTANCE}
    del other["pitch_deg"]
    answer = put(admin, in_use, [item(CAMERA, **other)], dry_run=True).json()
    assert of(answer["writes"], CAMERA)["fields"] == ["measured"] and answer["changes"] == []
```

  And, by name and assertion:
  - `test_a_camera_written_for_its_radars_tick_is_named`: a dry run that ticks the radar's box, with the camera left out of the body, has an entry for the radar whose fields hold `intersection` and one for the camera whose fields are exactly `["intersection"]`.
  - `test_typing_the_angles_names_the_choice_and_the_keys`: `cosine_typed: true` with a pair more than 0.05° from the file's gives fields that end `["cosine_typed", "cosine_inbound_deg", "cosine_outbound_deg"]`; a typed pair where only the inbound angle differs names `cosine_inbound_deg` and not the other.
  - `test_the_state_agrees_with_a_dry_run_of_the_form_as_loaded`, parametrized over: the place as first deployed; after a save of `POLE` and `CASE_A`; after that save with the place's rows removed from the control app's copy (so the copy differs from the file); after a hand edit of `height_m` in `config.yml`; with the tick written by hand on the camera's block only. Each: `GET`'s `writes` and `would_write` equal those of a dry run whose body is every sensor of the `GET` answer cut to `SensorMountingIn`'s keys.
  - `test_a_place_just_deployed_would_write_nothing`: `would_write` is false. If it is true on this fixture, stop and tell the maintainer what differs: it decides whether Save is on when the page first opens.
  - `test_a_save_answers_what_it_wrote`: a save's answer has the same `writes` its dry run had and `would_write` true; the same save again answers `[]` and false.
  - `test_a_dry_run_while_node_red_is_silent_still_lists_its_writes`.
  - In `test_openapi_document.py`: `MountingOut` and `MountingState` each have `writes` (items a `$ref` ending `/Write`) and `would_write` (boolean), both required.
- [ ] **Step 2:** Run `python -m pytest tm-control/backend/tests/test_api_mounting_writes.py -q`. Expected: FAIL, no `writes` in the answer.
- [ ] **Step 3:** Implement. Then regenerate: `PYTHONPATH=tm-control/backend python -m tm_control dump-openapi > tm-control/ui/src/api/openapi.json` and `(cd tm-control/ui && npm run api:generate)`.
- [ ] **Step 4:** Run `python -m pytest tm-control/backend/tests -q` under the dev venv and once under Python 3.12 or 3.13. Expected: all pass, and `git diff --stat tm-control/backend/tests/test_mounting.py tm-control/backend/tests/test_api_mounting.py` is empty.
- [ ] **Step 5:** Commit: `Say in the mounting's answer which fields a save would write`.

### Task 14: The example streets in the API

**Files:**
- Modify: `tm-control/backend/tm_control/modules/location/mounting.py`, `router.py`
- Create: `tm-control/backend/tests/test_mounting_streets.py`
- Regenerate: `openapi.json`, `schema.d.ts`

**Interfaces:**
- Produces, in `mounting.py`, beside `Mount` and `MOUNTS`: `class Street(BaseModel)` with `key: str`, `title: str`, `note: str`, `lane_distance_m: float`, `lane_width_m: float`, `lanes_inbound: int`, `lanes_outbound: int`, `turn_lane: bool`, `shared_lane: bool = False`; and `STREETS`, the three rows of the spec's table, with a comment that they are examples to start from, held in metres as feet converted. `MountingState` gains `streets: list[Street]`, set to `list(STREETS)` on both of `place_mounting`'s returns.

- [ ] **Step 1: Write the failing tests:**

```python
def test_the_three_example_streets():
    assert [(s.key, s.title, s.lane_distance_m, s.lane_width_m, s.lanes_inbound, s.lanes_outbound, s.turn_lane,
             s.shared_lane) for s in STREETS] == [
        ("neighbourhood", "Neighbourhood street", 6.10, 3.05, 1, 1, False, True),
        ("business", "Business street", 6.10, 3.35, 1, 1, False, False),
        ("arterial", "Arterial", 3.66, 3.66, 2, 2, True, False),
    ]
    assert [s.note for s in STREETS] == [
        "No centre line: one shared lane, parking on both sides",
        "One lane each way, parking on both sides",
        "Two lanes each way and a turning lane, no parking",
    ]

def test_each_example_is_a_street_the_rules_accept():
    # checked() takes each one's numbers on a radar with an angle, with the side "near" (and none for the shared lane)

def test_in_feet_they_read_as_round_numbers():
    assert [(round(s.lane_distance_m / 0.3048, 1), round(s.lane_width_m / 0.3048, 1)) for s in STREETS] == [
        (20.0, 10.0), (20.0, 11.0), (12.0, 12.0)]

def test_the_state_lists_them(admin):
    assert [s["key"] for s in mounting(admin, first_place(admin))["streets"]] == ["neighbourhood", "business", "arterial"]

def test_no_text_calls_them_typical():
    # no title or note of STREETS holds "typical" in any letter case
```

- [ ] **Step 2:** Run. Expected: FAIL, no `STREETS`.
- [ ] **Step 3:** Implement and regenerate the two API files.
- [ ] **Step 4:** Run `python -m pytest tm-control/backend/tests -q`. Expected: all pass.
- [ ] **Step 5:** Commit: `Add three example streets to the mounting's answer`.

### Task 15: The table of words, and the test that holds it to the API

**Files:**
- Create: `tm-control/ui/src/modules/location/saveFields.json`, `script/tests/test_mounting_save_words.py`

**Interfaces:**
- Produces: `saveFields.json`, an object with one entry for each field, in `WRITE_FIELDS`' order, each `{"words": string | null, "values": boolean, "record": boolean, "file": boolean}`, with the values of "Which field goes where" in the spec (`words` is "heading", "tilt", "height", "distance", "usual mount", "angle into the road", "the street's facts" for each of the six, "the intersection box", and `null` for the last four).

- [ ] **Step 1: Write the failing test** (`script/tests/test_mounting_save_words.py`; `REPO` from `tmsetup_render`, the backend on `sys.path` as `test_update_check_rules.py` does):

```python
WORDS = json.loads((REPO / "tm-control/ui/src/modules/location/saveFields.json").read_text())
LISTS = json.loads((REPO / "container/node-red-tm/data/upload-lists.json").read_text())

def test_every_field_the_api_can_name_has_a_row_and_no_other():
    assert list(WORDS) == list(mounting.WRITE_FIELDS)

def test_the_fields_that_reach_a_deployments_record():
    assert [f for f, row in WORDS.items() if row["record"]] == [*mounting.FIELDS, *mounting.AIM_FIELDS]

def test_the_fields_that_are_keys_of_the_settings_file():
    assert {f for f, row in WORDS.items() if row["file"]} == {
        *mounting.FIELDS, *mounting.AIM_FIELDS, *mounting.COSINE_FIELDS}

def test_a_field_has_words_exactly_when_it_reaches_the_record():
    assert all((row["words"] is not None) == row["record"] for row in WORDS.values())

def test_values_are_shown_for_exactly_the_fields_the_question_lists():
    assert [f for f, row in WORDS.items() if row["values"]] == [*mounting.FIELDS, *mounting.RADAR_FIELDS]

def test_the_street_and_the_box_are_only_named():
    assert {WORDS[f]["words"] for f in mounting.STREET_FIELDS} == {"the street's facts"}
    assert WORDS["intersection"]["words"] == "the intersection box"

def test_the_upload_sentences_are_true():
    # "the deployment's record goes to the server with these values"
    assert {f for f, row in WORDS.items() if row["record"]} <= set(LISTS["deployment"])
    # "what the radar then reports, its two angles among it, goes to the server"
    assert set(mounting.COSINE_FIELDS) <= set(LISTS["setup_radar"])
```

- [ ] **Step 2:** Run `python -m pytest script/tests/test_mounting_save_words.py -q`. Expected: FAIL, no file.
- [ ] **Step 3:** Write `saveFields.json`.
- [ ] **Step 4:** Run. Expected: 7 passed. Then add a made-up field to `WRITE_FIELDS` locally, see the first test fail, and take it out again.
- [ ] **Step 5:** Commit: `Add the words for each field a save can write, held to the API's list`.

### Task 16: `saveList.ts`, the list's lines

**Files:**
- Create: `tm-control/ui/src/modules/location/saveList.ts`
- Modify: `tm-control/ui/src/modules/location/lengths.ts` (one formatter), `radarAim.ts` (`saveLine` goes; its cases move here)
- Test: `tm-control/ui/tests/save-list.spec.ts`, `lengths.spec.ts`

**Interfaces:**
- Consumes: `saveFields.json`; `Line`, `words`, `number` from `marks.ts`; the API's types `SensorMounting`, `Change`, `Write`, `Mount`; `angle`, `percent`, `showsZero` from `radarAim.ts`.
- Produces:

```ts
// lengths.ts: a length in the page's unit with its unit, "12.0 ft" or "3.66 m"
export function one(metres: number | null, unit: Unit): string

export interface SaveInput {
  loaded: SensorMounting[] // the page's state: where the old values and the running deployments are read
  sensors: SensorMounting[] // the answer's, or the state's for a form as loaded
  changes: Change[]
  writes: Write[]
  wouldWrite: boolean
  ask: boolean
  moved: boolean | null // the answer chosen to "Did the unit move or turn?"
  untouched: boolean // the form is as loaded
  unit: Unit
  mounts: Mount[]
}
export type SaveKind = 'new' | 'correct' | 'plain' | 'radar' | 'tick' | 'settings'
export interface SaveItem { kind: SaveKind; line: Line }
export function saveItems(input: SaveInput): SaveItem[] // empty when nothing would be written
export const NOTHING = 'Nothing to save: these are the saved values.'
export function names(input: SaveInput): string[] // the lines of "Show the names"
```

- The rules are "The list above Save" in the spec. Numbers (the values, the angles, the percentages) are `number` parts, so they are bold and can be highlighted. A value that isn't set reads "not set"; a mount reads as its title.
- A missing `writes` is read as `[]` by the caller (Task 17), not here.

- [ ] **Step 1: Write the failing tests** (`save-list.spec.ts`; fixtures from `mounting-fixtures.ts`; `text = (items) => items.map((i) => textOf(i.line))`):

```ts
it('a corrected height reads in the page unit only, and the settings line comes last', () => {
  expect(text(saveItems(input({
    changes: [change('cameras', 'picam_h265', 'height_m', true)],
    writes: [write('cameras', 'picam_h265', ['height_m', 'view_distance_m'])],
    sensors: [{ ...CAMERA, height_m: 3.96 }, OWN_RADAR],
  })))).toEqual([
    "correct the running deployment's record for picam_h265: height 12.0 ft to 13.0 ft.",
    "update this unit's settings.",
  ])
})
it('with "Yes", a sensor whose change counts starts a new deployment', () => {
  // ask: true, moved: true, the radar's angle 20 to 35 and its lane width
  expect(text(saveItems(…))[0]).toBe(
    "start a new deployment for TM_RADAR_SERIAL_PORT_00: angle into the road 20° to 35°, the street's facts. " +
      'Traffic already recorded keeps the old values.')
})
it('with "No", the same change corrects the record', () => {
  expect(text(saveItems(…))[0]).toBe(
    "correct the running deployment's record for TM_RADAR_SERIAL_PORT_00: angle into the road 20° to 35°, " +
      "the street's facts.")
})
it('a sensor with no running deployment gets the line that says one starts', () => {
  // loaded deployment_id null
  expect(text(saveItems(…))[0]).toBe(
    'save for picam_h265: height 12.0 ft to 13.0 ft. It has no running deployment; one starts with the saved ' +
      'values when Node-RED loads the settings.')
})
it("a radar's changed angles are a line of their own", () => {
  expect(text(saveItems(…))).toContain(
    'send TM_RADAR_SERIAL_PORT_00 35.2° inbound and 35.2° outbound. Inbound speeds rise 14.7% and outbound ' +
      'speeds 14.5%, from now on.')
})
```

  And, by name and exact words:
  - `'the radar's line has today's cases'`: both under 0.1%, "send TM_RADAR_SERIAL_PORT_00 20.4° inbound and 20.7° outbound. Speeds change by less than 0.1%."; outbound unchanged, "… Inbound speeds rise 6.7%, from now on. Outbound speeds don't change."; inbound unchanged, "… Outbound speeds fall 2.0%, from now on. Inbound speeds don't change."; opposite signs, "… Inbound speeds rise 6.7% and outbound speeds fall 2.0%, from now on."; `untouched`, "send TM_RADAR_SERIAL_PORT_00 20.4° inbound and 20.7° outbound. The radar isn't set to the correction these values give. Inbound speeds rise 6.7% and outbound speeds 6.9%, from now on."
  - `'a ticked box is named for the radar and set on its camera'`: writes for the radar (`['intersection']`) and its camera (`['intersection']`) give, in order, "correct the running deployment's record for TM_RADAR_SERIAL_PORT_00: the intersection box.", "set the same tick on picam_h265, which this radar serves.", "update this unit's settings."
  - `'a camera with a box of its own names it in its own line'`.
  - `'the usual mount is corrected even with "Yes"'`: with `ask` and `moved: true`, a sensor whose only change is the mount reads "correct the running deployment's record for picam_h265: usual mount Tripod beside the road to Pole or sign post."
  - `'a first heading reads from "not set"'`: "heading not set to 155°".
  - `'what was measured alone gives only the settings line'`: writes `[write('cameras', 'picam_h265', ['measured'])]` gives exactly `["update this unit's settings."]`.
  - `'a write of the control app's copy alone gives only the settings line'`: fields `[]`.
  - `'nothing to write gives no items'`: `wouldWrite: false` gives `[]`.
  - `'sensors come in the page's order, each one's lines together'`.
  - `'metres read in metres'`: `unit: 'm'` gives "height 3.66 m to 3.96 m".
  - `names`: for the radar example with "Yes", exactly `["Settings file: config.yml, under each sensor: road_angle_deg, lane_width_m, cosine_inbound_deg, cosine_outbound_deg", "Database: tmdb.sqlite, the deployment table; setup_radar once the radar answers", "The control app's own copy: state.sqlite, survey_sensors", "With the upload on (the Sharing page), the deployment's record goes to the server with these values.", "What the radar then reports, its two angles among it, goes to the server too."]`; for the angles alone, the Database line is "Database: tmdb.sqlite, setup_radar once the radar answers" and the last is the sentence's stand-alone form; for `measured` alone, exactly `["The control app's own copy: state.sqlite, survey_sensors"]`; the keys are in `saveFields.json`'s order with no key twice.
  - `lengths.spec.ts`: `one(3.66, 'ft')` is "12.0 ft", `one(3.66, 'm')` is "3.66 m".
- [ ] **Step 2:** Run `npm test -- save-list lengths`. Expected: FAIL.
- [ ] **Step 3:** Write `saveList.ts` and `one`.
- [ ] **Step 4:** Run. Expected: all pass.
- [ ] **Step 5:** Commit: `Build the list of what a save writes from the API's answer`.

### Task 17: The list on the page (tricky)

**What `SaveList.vue` is for:** it draws what `saveList.ts` built: "Saving will" and one bullet for each line, or the one line that says there is nothing to save, and under them the row "Show the names".

**Files:**
- Create: `tm-control/ui/src/modules/location/SaveList.vue`
- Modify: `tm-control/ui/src/modules/location/MountingPage.vue`
- Test: `tm-control/ui/tests/mounting-save-list.spec.ts`, `mounting-page.spec.ts`

**Interfaces:**
- Consumes: `saveItems`, `names`, `NOTHING`, `SaveItem` (Task 16); `FoldRow`; `MarkedLine`, `useMarks`.
- `SaveList.vue`: props `items: SaveItem[]`, `names: string[]`, `epoch: number`. With items: a `div[data-save-list]` holding `<p>Saving will</p>`, a `ul` with one `li` for each item (a `MarkedLine`, marked by `useMarks` as the lines above Save are today), and a `FoldRow` (`name="names"`, title "Show the names", `:level="3"`, closed when made and on each new `epoch`) holding one `p` for each name. With no items: `div[data-save-list]` holding only `NOTHING`.
- The page: `found = answer ?? state`; `writes = found.writes ?? []`; `wouldWrite = found.would_write ?? dirty` (an API from before this change has neither, and the page then works as it did). `canSave` reads `wouldWrite` where it reads `dirty || radarsChanging.length > 0` today; its other conditions stay. The list is drawn between the question and Save while `state.nodered`. The question keeps its heading and two choices; `changeLines`, the two sentences under the choices, and the `data-save-lines` block go. `FIELD_WORDS` goes; the words come from `saveFields.json`.

- [ ] **Step 1: Write the failing tests** (`mounting-save-list.spec.ts`):
  - `'a page as loaded with nothing to write says so, and Save is off'`: state `would_write: false`; `[data-save-list]` reads exactly "Nothing to save: these are the saved values."; Save is disabled; there is no "Show the names".
  - `'a change that would write lists it, and Save is on'`: type a height; the dry run answers `writes` and `would_write: true`; the list reads "Saving will", the corrected line, and "update this unit's settings."; Save is enabled.
  - `'typing a value back says there is nothing to save'`: the second dry run answers `would_write: false`; Save is disabled.
  - `'the question has only its two choices, and the list follows the answer chosen'`: with `ask: true`, the text under the question's heading holds the two choices and no line of what changed; with **Yes** the list's first line starts "start a new deployment for"; after picking **No** it starts "correct the running deployment's record for", with no new request sent.
  - `'the list sits between the question and Save'`: document order.
  - `'a changed line is highlighted, and one that didn't change is not'`.
  - `'Show the names is closed, and opens to the keys this save writes'`: closed on load; after a press it holds "Settings file: config.yml, under each sensor: height_m, view_distance_m"; after a save and reload it is closed again.
  - `'while Node-RED doesn't answer there is no list'`: state `nodered: false`; no `[data-save-list]`; the warning shows; Save is disabled.
  - `'a dry run that fails leaves Save off and states nothing new'`: the second dry run answers 500; Save is disabled; the list is the first answer's or absent, and never holds the typed value.
  - `'an answer from an older API, with no writes or would_write, leaves the page working'`: the state and the dry run lack both keys; after a change Save is enabled and the list reads only "update this unit's settings."; nothing throws.
  - `'a form as loaded whose radar is not set to its correction can be saved'`: state `would_write: true` with the radar's `correction.would_change`; the radar's line holds "The radar isn't set to the correction these values give."; Save is enabled.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Write `SaveList.vue` and wire the page.
- [ ] **Step 4:** Update the existing tests in the describes `'the question'` and `'saving'` that read the question's own lines or the old line above Save: they read the list instead, by the new words. Every existing fixture built by `mounting()` and `out()` gains `writes: []` and `would_write: false` as defaults, and the tests that save set them. Run `npm test`. Expected: all pass.
- [ ] **Step 5:** Commit: `Say above Save what this save writes`.

### Task 18: The example streets on the page

**What `StreetExamples.vue` is for:** a button that opens a menu of the API's example streets and tells its parent which one was chosen. It fills nothing itself.

**Files:**
- Create: `tm-control/ui/src/modules/location/StreetExamples.vue`
- Modify: `RadarAim.vue`, `radarAim.ts` (`missingNote`), `MountingPage.vue` (passes `streets`)
- Test: `tm-control/ui/tests/street-examples.spec.ts`, `mounting-page.spec.ts`

**Interfaces:**
- Consumes: the API's `Street` type; `shown` from `lengths.ts`.
- `StreetExamples.vue`: props `streets: Street[]`, `disabled?: boolean`; emits `choose: [street: Street]`. A `v-menu` whose activator is a `v-btn` (`variant="outlined"`, `append-icon` `mdiMenuDown`) reading "Start from an example street", holding a `v-list` with one two-line `v-list-item` for each street (`title`, and `note` as the subtitle). Under the button, always: "Example numbers for this kind of street. Change any you measured." With no streets it draws nothing.
- `RadarAim.vue`: the component is the first thing in the street's row after its first line. On `choose` it sets the distance and the width (the text `shown(metres, unit)` gives), the two counts, and the turning lane, and sets the side to "Don't know, or one shared lane" only when `shared_lane`; then it emits its change as any edit does.
- `missingNote`: when `aim.street_missing` is exactly `['inbound_side']`, "With one shared lane, or the side not known, the street isn't drawn and both directions are corrected by the angle into the road."; otherwise today's sentence.
- The lane distance's help gains its second sentence: "A sidewalk, a strip of grass, and a parking lane in between are part of it."

- [ ] **Step 1: Write the failing tests:**
  - `street-examples.spec.ts`: `'the button opens a menu of the three, each with its note'` (titles "Neighbourhood street", "Business street", "Arterial"; the notes of the spec's table); `'choosing one tells the parent which'` (`emitted('choose')[0][0].key` is "business"); `'the line under the button says the numbers are examples'`; `'with no streets there is no button'`; `'nothing on it says typical'`.
  - `mounting-page.spec.ts`: `'an example street fills the fields in feet, and the side is left alone'`: with the side "near" chosen, choosing **Business street** gives distance "20.0", width "11.0", one lane each way, the turning lane unticked, and the side still "near"; the dry run 400 ms later carries `lane_distance_m: 6.1`, `lane_width_m: 3.35`.
  - `'in metres the same street reads 6.10 and 3.35'`.
  - `'the shared-lane street sets the side to Don't know'`: **Neighbourhood street** selects "Don't know, or one shared lane (both directions use one angle, the angle into the road)" and sends `inbound_side: null`.
  - `'the arterial ticks the turning lane and sets two lanes each way'`: distance "12.0", width "12.0".
  - `'a number filled by an example can be corrected'`: type 18 over the distance; the next dry run carries 18 ft in metres.
  - `'Cancel puts back what was loaded'`.
  - `'with only the side missing, the line reads as a settled state'`: `street_missing: ['inbound_side']` shows the new sentence and not "The street isn't drawn yet"; `['lane_width_m']` shows today's.
  - `'an API with no streets shows no button'`: a state without the key.
  - `'the lane distance's help has both sentences'`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Write the component and wire it.
- [ ] **Step 4:** Run `npm test`. Expected: all pass.
- [ ] **Step 5:** Commit: `Start a street from one of three example streets`.

### Task 19: Docs, the README, and `CLAUDE.md`, for PR 2

**Files:**
- Modify: `docs/use/location.md`, `docs/development/tm-control.md`, `tm-control/ui/README.md`, `CLAUDE.md`

- [ ] **Step 1:** Merge `dev` into the branch. If `openapi.json` or `schema.d.ts` conflict, take `dev`'s and regenerate both (Task 13 Step 3); never merge them by hand.
- [ ] **Step 2: `docs/use/location.md`:**
  - "The street": the example streets, said to be examples with numbers common on North American streets, never called typical; that they only fill the fields, that nothing records which was chosen, and that each number should be corrected to what was measured; the three, with their numbers in feet and metres; what the distance takes in (a sidewalk, a strip of grass, a parking lane); the shared lane's sentence.
  - "What saving does" and "Did the unit move or turn?": the list above Save, each of its lines and when it shows, "Nothing to save", and "Show the names" with what each of its lines means. The "What is stored" note agrees with the list.
- [ ] **Step 3: `docs/development/tm-control.md`:** the `GET /surveys/{id}/mounting` row gains `streets`, `writes`, and `would_write`; the `PUT` row gains the last two, with the order of `fields` and that they only add to the answer.
- [ ] **Step 4: `tm-control/ui/README.md`:** "The Mounting page" gains the list (its lines, where each comes from, that the page compares nothing), `saveFields.json` and the test that holds it, the fallback for an older API, and the example streets (a menu and not a select or a radio group, and why nothing is recorded). "Defaults rejected" gains: the names always in the open; a line under each field; a select for the streets; recording the kind of street; filling the parking lane's width as the distance.
- [ ] **Step 5: `CLAUDE.md`:** in the `tm-control/` bullet's Location sentence, the mounting routes' answer names `writes`, `would_write`, and `streets`, and `script/tests/test_mounting_save_words.py` is named with what it holds together.
- [ ] **Step 6:** Run `mkdocs build --strict`. Expected: no warning. Commit: `Describe the list above Save and the example streets`.

### Task 20: Measure again, and the pictures

- [ ] **Step 1:** Run Task 11's measurements again on PR 2's head, with the street's row once folded and once open with the example button. Record the heights; the set page with nothing to save is accepted up to 2,750 px, as before.
- [ ] **Step 2:** Screenshots at 375 px: the list with "Yes" chosen for a radar with a long name (each line wraps inside the page), "Show the names" open, the menu open, and "Nothing to save". At 320 px: no horizontal scroll with the list and the table in sight.
- [ ] **Step 3:** Take `docs/assets/images/location-mounting-save.png` (the question, the list, and Save) and retake `location-mounting-radar.png` with the street's row open. Use them in the guide. Commit: `Add the pictures of the list and the example streets`.

### Task 21: The bench, once, on PR 2's head

A unit with a camera and a radar, taken through the bench board, with the PR's Pi checks recorded by `tmdev check` (`--host` on every command). Frigate's detection stays off; nothing here needs it. The unit's place in use may get new deployments; say so when asking for the unit.

**The builder's items,** each a `check item` with what was seen:

1. The stack's head is installed (`tmdev deploy`), and the page opens for the place in use with the rows as the rule says for the unit's state.
2. **A height corrected.** Change the height by 1 ft; with the question asked, answer "No". The list says "correct the running deployment's record for …: height …". Save. The open `deployment` row keeps its id and has the new `height_m`; `config.yml` has it.
3. **A move.** Change the heading; answer "Yes". The list says "start a new deployment for …". Save. A new row is open for that sensor and the old one is ended.
4. **An angle.** Set an angle into the road on the radar. The list has the radar's line with two angles. Save. The radar confirms; `setup_radar` has a new row with those angles; the row "The radar reports" shows them in its title.
5. **An example street.** Choose one, correct one number, save. The radar's open row keeps its id and has the street's facts.
6. **The tick.** Tick the radar's box. The list has the camera's line. Save. Both blocks in `config.yml` have the tick.
7. **Nothing to save.** With the form as saved, the list reads "Nothing to save: these are the saved values." and Save is off.
8. **The names.** For items 2, 4, and 5, "Show the names" lists exactly the keys that the diff of `config.yml` (against its backup) shows changed.
9. **Node-RED stopped.** The warning shows, there is no list, and Save is off; after a start the page loads and works.
10. **No answer from the radar** (unplugged, or its port closed): the row's title says "No answer yet" or "Other angles than saved" as the case is, and a save still completes.
11. The device tests pass (`tmdev test`).

**The maintainer's five tasks,** on a phone on the unit's hotspot with no internet, the page as built:

1. Change the height and save.
2. Set an angle on a radar that has none.
3. Fill a street from an example and correct a number.
4. Tick the intersection box and find the zones' advice.
5. Find what the radar reports and its model.

He notes for each: whether he reached it without reading a paragraph on the way, anything he looked for and didn't find, and anything in the list above Save that didn't match what the save did.

- [ ] **Step 1:** Ask for the unit on the board, start the check, and run the eleven items.
- [ ] **Step 2:** Hand the unit to the maintainer for the five tasks.
- [ ] **Step 3:** Fix what the bench finds, on the PR it belongs to, with a test first. End the check; restore the unit as the board asks.

### Task 22: Review, PR 2's text, and the hand-over

- [ ] **Step 1:** Run every suite: `python -m pytest container/node-red-tm/schema/tests script/tests tm-control/backend/tests` (once under Python 3.12 or 3.13) and the UI build and tests in the pinned Node image. Expected: all pass.
- [ ] **Step 2:** Confirm that the API only gained: `git diff <PR 1's head> -- tm-control/ui/src/api/openapi.json` shows added properties and schemas and no removed or renamed one.
- [ ] **Step 3:** A whole-branch review in a fresh context.
- [ ] **Step 4:** Draft PR 2's text: the Series line; what a save's list says and where each line comes from; each new component and file with what it is for; the two things that behave differently (Save is off when nothing would be written; Save can be on for a form as loaded when the control app's copy differs from the file); the measurements and screenshots; the bench's tally; the docs pages changed; "AI assistance". Show the maintainer the commits and the text, and push on his word.
- [ ] **Step 5:** After the bench, PR 1 merges, then PR 2 (retargeted to `dev` when PR 1's branch is deleted). Update the open PRs' Series lines if anything changed.

---

## Self-review, done when this was written

- **Coverage.** The help button: Tasks 2, 3, 7. Every row of the sentences' table: Tasks 3, 7, 8, 17, 18 (the lane distance's added sentence and the shared lane's words in 18). The rows and their rule: Tasks 4 to 7 and 9. The table: Task 8. Save at the end: unchanged, checked in Task 11 Step 4. The list, its lines, and the names: Tasks 13, 15, 16, 17. The example streets: Tasks 14 and 18. The test that fails on a field with no word: Task 15. Docs and README: Tasks 10 and 19. The fit and the height: Tasks 11 and 20. The bench and the five tasks: Task 21. The shared row: "The row both series share" and Task 7.
- **Names.** `FieldHelp`, `FoldRow`, `RowName`, `RowsOpen`, `wanted`, `opened`, `mountWanted`, `ROW_OF_FIELD`, `DirectionRow`, `directionRows`, `WRITE_FIELDS`, `Write`, `changed_fields`, `Street`, `STREETS`, `saveFields.json`, `SaveInput`, `SaveItem`, `saveItems`, `names`, `NOTHING`, `one`, `SaveList`, `StreetExamples` are spelled the same wherever they appear.
- **Not checked while planning,** for the builder to find out and say: whether a place just deployed already answers `would_write` false (Task 13); whether a `v-btn` holds a title and a value on two lines with utility classes alone (Task 4); the exact fields of the two fixtures in Task 13's first tests; the speed in the "At 30 mph" label when the radar reports in another unit (it follows today's sentence).

