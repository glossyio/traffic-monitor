# tm-control UI

The control app's web pages: first-run setup, login, the home page with the device card and app tiles, the Status,
Device, Detection, and Date and time pages, the admin's Location and Software update pages, the account page, the admin's user list, and the About page. It's a Vue 3 + Vuetify 3 + TypeScript
app built with Vite. The UI only
shows what the API returns and posts what the operator types; the rules live in the Python backend
(`tm-control/backend`).

On a device, tmsetup copies these sources into the reverse proxy's build directory, and the revproxy image builds
them with `npm ci && npm run build` in a pinned Node container (`container/revproxy/Containerfile.j2`). nginx
serves the result at `/` (`container/revproxy/tm/locations/tm-control-ui.conf.j2`).

## Run it on a laptop (fake mode)

Fake mode runs the backend with the test manifest, fixed secrets, and a fake job runner, so the whole app works
without a Pi. Its state goes in `./.tm-control-fake/`, which git ignores. Run these from the repo root, in the dev
venv (see the repo's `CLAUDE.md`):

```bash
# 1. Start over as an unclaimed device. Prints the setup code to type on the setup page.
TM_CONTROL_FAKE=1 PYTHONPATH=tm-control/backend python -m tm_control fake-reset

# 2. Run the backend on 127.0.0.1:8090. Restart it after each fake-reset.
TM_CONTROL_FAKE=1 PYTHONPATH=tm-control/backend python -m tm_control serve

# 3. In another terminal, run the UI at http://localhost:5173. It sends /api and /logout to the backend.
cd tm-control/ui && npm ci && npm run dev

# 4. After an API change, update the API description the client is typed from.
PYTHONPATH=tm-control/backend python -m tm_control dump-openapi > tm-control/ui/src/api/openapi.json
cd tm-control/ui && npm run api:generate
```

In fake mode the fake Frigate tracks a car, so a reference picture's people check says nobody was tracked; start the
backend with `TM_CONTROL_FAKE_PERSON=1` to have it track a person too, and turn a camera's detection off on the Cameras
page to reach the line that says the device couldn't check.

The fake radar answers 3 seconds after a change, with its angles and the file's unit, slowest speed, and threshold. To see the Mounting page's other read-backs, start the
backend with `TM_CONTROL_FAKE_RADAR=late` (the radar keeps the answer it gave at the start and never answers a change,
so a save waits and says the radar hasn't confirmed yet), `silent` (no answer at all), or `no_angles` (an answer
without the two angles). Any other value stops the backend at start.

The Status page's fake report is a mixed one, with one setup step to do. Start the backend with
`TM_CONTROL_FAKE_STEPS=new` to see a unit nobody has set up (six steps to do) or `TM_CONTROL_FAKE_STEPS=done` to see
one with them done; any other value stops the backend at start. On the Cameras page a recorded camera's zones line and its These zones fit button
show at once, because the first read writes the camera's note as untouched; the button turns the line to "confirmed". The fake Node-RED
says a camera has counted 30 seconds after its deployment opens, which only matters for a note first made after that: its line
reads "confirmed as fitting" with no button, as on a unit that ran an earlier version.

To see the Sharing and Location pages' public map choices, which the test manifest keeps "Not live yet", start the
backend with `TM_CONTROL_FAKE_MAP_LIVE=1`. It is ignored outside fake mode.

To try the home button that nginx adds to each app's page, open `http://localhost:5173/home-button-demo.html` while
`npm run dev` runs. It's a stand-in app page with the button on it; add `?app=nr` (or `dashboard`, `ui`, `feeds`) to
try another app's spot. Drag it to either side, drop it at an edge to tuck it, and reload to see that it stays where
you left it. Logged in on the same address, it shows the fake device's name and puts it in the tab's title; without
the backend or a login, it's the icon alone. The build leaves this page out.

To see the pieces every page shares, open `http://localhost:5173/page-pieces-demo.html` while `npm run dev` runs. It
shows each piece in each of its states, at the width of the app's pages, and needs no backend and no login. Its words
are filler, apart from the help beside each heading, which says when to use the piece. The build leaves this page out
too. A new shared piece, or a new state of one, is added there (`src/pieces-demo/PiecesDemo.vue`), and the screenshot
tool pictures it (`--only pieces-demo`).

Before and after pictures of every page, at a phone's width and a desk's, come from the tool in
[`tm-control/screenshots/`](../screenshots/README.md): `node tm-control/screenshots/shots.mjs review`, from the repo
root. It is outside this folder because everything git lists here is packed for each unit's image build, and a unit has
no use for it.

`npm run build` writes the site to `dist/`, and the home button's script beside it as `dist/home-button.js` (the
build fails if that grows past 10 240 bytes), and `dist/third-party-licenses.txt`, the license texts of the libraries
bundled into the pages. The build tool writes that file (`build.license` in `vite.config.ts`); it is generated and never
edited, and the About page links to it. The build also copies the charts library that the Monitoring dashboard loads to
`dist/vendor/echarts.min.js`, with its license texts in `dist/vendor/echarts-licenses.txt` (`vite.charts.ts`); "Keeping
the credits current" in `docs/development/tm-control.md` says how it is kept. The oldest browsers the pages work in are
listed in `vite.browsers.ts`, because Vite's own list moves with its major versions. `npm test` runs the Vitest tests in
`tests/`. Each test may take up to 20 seconds (`testTimeout` in `vite.config.ts`), because drawing a page in jsdom on a
CI runner can take several times as long as on a laptop; the limit is there to catch a test that hangs. To use the same
Node as the device's build, run them in the pinned image:

```bash
podman run --rm -v "$PWD/tm-control/ui:/ui:Z" -w /ui docker.io/library/node:22.23.4-alpine \
    sh -c 'npm ci && npm run build && npm test'
```

Regenerate `package-lock.json` with npm 11 (`npx -y npm@11 install --package-lock-only`), not with the npm in
the device's Node image. Its npm 10.9.9 crashes while resolving Vitest 4.1.x. `npm ci` with that npm 10 installs
from an existing lockfile without trouble, so the image still builds and tests the UI.

## How the code is laid out

- `src/main.ts` loads the device's setup status, builds the theme from its colors, and mounts the app.
- `src/router.ts` decides where each navigation goes: an unclaimed device to `/setup`, no session to `/login`, an
  outstanding agreement to `/welcome` (admins) or `/waiting` (viewers), and `/users`, `/location`, `/location/mounting`,
  `/cameras`, and `/update` to admins only.
- `public/favicon.svg` is the project's logo, from its website with the editor's leftovers removed. Vite copies it to
  `dist/` as it is, file mode included; the device's sources have no world read, so the revproxy image's build
  stage makes `dist/` readable for nginx (`chmod -R a+rX`).
- `src/stores/session.ts` is the only store: the setup status, the logged-in user, and the device's hostname, which
  comes with `GET /setup/status`, so the pages before login have it too, and stays when the session ends.
- `src/title.ts` builds the tab's title (`tm-01 · Status | Traffic Monitor` with a page name, `tm-01 | Traffic Monitor`
  on setup, login, and the agreement pages, and `Traffic Monitor` when the name is unknown, as on the error page). A page's name comes from its menu entry, or from `meta.title` in its route where it
  has none (the page for a viewer who opened an administrator's app, for one).
- `src/colors.ts` holds the default colors and the check for a device's own. It imports nothing, so the home button's
  script can use it without pulling in Vuetify; `src/theme.ts` re-exports `DEFAULT_COLORS`.
- `src/home-button/` is the home button nginx adds to each proxied app's page. `place.ts` is its logic as plain
  functions (which app a path belongs to, where a drop settles, what the browser remembers, the title's prefix),
  `main.ts` draws the button and handles the pointer and keyboard, and `entry.ts` starts it. It imports no Vue,
  Vuetify, or Pinia, and nothing that does, because it runs on other programs' pages and has to stay small.
  `vite.home-button.config.ts` is a second Vite build that turns `entry.ts` into one file, `dist/home-button.js`, after
  the main build, without emptying `dist/`. It fails the build when the file is over 10 240 bytes. The demo page
  `home-button-demo.html` is used by `npm run dev` only and isn't built.
- `src/api/client.ts` is the API client. `schema.d.ts` is generated from `openapi.json`; don't edit either by hand.
  The status, services, system info, and time endpoints declare their responses, so their types come from
  `schema.d.ts`. The older endpoints don't yet, and `types.ts` describes their bodies.
- `src/modules/<name>/` holds one feature's pages and an `index.ts` with its routes and menu entries. The `location`
  module is the Location page (`LocationPage.vue`), a place's panel (`PlaceDetails.vue`), and its dialogs: adding or
  editing a place (`PlaceForm.vue`), the deploy review (`DeployReview.vue`), corrections (`CorrectDialog.vue`), and
  importing (`ImportPlaces.vue`). A place's stored reference pictures are listed by `PlacePictures.vue` in its panel,
  with the review step before a download in `PictureReview.vue`, both views of one picture in `PictureViews.vue` (which
  the Sharing page's review of the pictures in a database download shares), and their words and addresses in
  `pictures.ts`. The
  Mounting page (`MountingPage.vue`) is the place in use's mounting, with the
  heading dial (`HeadingDial.vue`), the side view (`MountSideView.vue`), and the lengths in feet or metres
  (`lengths.ts`); a radar's section adds its aim (`RadarAim.vue`), with the road from above (`RoadTopView.vue`), the
  two directions' table (`DirectionsTable.vue`), and the aim's sentences in `radarAim.ts`. The page's help buttons are
  `FieldHelp.vue` and its rows that fold are `FoldRow.vue` (both in `src/components/`, shared with other pages), and
  `rows.ts` holds which rows are open and what each title shows (see "The help buttons and the rows that fold"). Its
  `coordinates.ts` shows coordinates, checks a pasted pair (`parsePair`) before the form sends it, and measures how far
  a correction moves a point (`distanceKm`). It never rounds: the API sends the stored coordinates already rounded, and
  its answer wins over the form's check. `heading.ts` is the compass rule (`compassPoint`, `pointCentre`, `facing`,
  `headingChoices`) and `HeadingPick.vue` the one pick that uses it. `TimeZonePick.vue` is the one time zone control,
  and `timezones.ts` holds the list it offers and the time zone a place starts with.
- The `cameras` module is the Cameras page (`CamerasPage.vue`), a camera's settings form (`CameraEdit.vue`), and `rows.ts`,
  which holds the rules the page asks of a row (`rowState`, `zonesText`, `radarChoices`, `pointChoices`) so the page and
  its actions ask the same questions. Design notes: the page is a bordered `v-expansion-panels` accordion, one panel
  per camera and one open at a time, in the Location page's conventions (load, error, and 409-reload; no custom CSS),
  with the key in bold because it is the name saved with the data, and Frigate's name beside it in the secondary color
  because it stays on the device. A panel's header is the camera's summary, with what it opens in words beside the
  chevron (Settings, or Add as new for a Frigate camera no entry points at), so the boxes can say "in Settings"; the
  settings form opens right under it, inside the row, and the row's boxes and buttons sit below the form, outside the
  header, because a header is a button and can't hold links or buttons. A new Frigate camera's panel doesn't open while
  Frigate can't be compared.
  Each row's first words are its two switches, Frigate detection and Database capture, because an event is recorded
  only when both are on; `CameraEdit` sets Frigate's with its own request after the settings' `PUT`, and only when it
  changed. Only Off in Frigate is a chip. What the Status page's camera checks report about a row (the API's `issues`)
  is a compact tonal `v-alert` in the row, in the check's color, worded by `issueBoxes` with what to do on this page
  (a zones box links to Frigate's masks and zones settings at that camera), and one alert above the list counts the
  rows that need attention. An entry in step has no box, nor has a new Frigate camera whose detection is off (it drops
  nothing, so the API reports no issue for it; it keeps Point and Add as new), and while Frigate can't be compared a row
  shows its settings and nothing about Frigate. The actions that need the comparison (Point at this, Add as new, Use a
  neutral camera name, Remove) are offered only while Frigate answers and has cameras. Point, Use a neutral camera
  name, and Remove confirm first in a dialog (the error color only for Remove); Add as new opens `CameraEdit` with
  `adding`, which POSTs. A save that works closes the panel; one that fails keeps it open with the reason inside it. A
  refused action shows the API's message above the list, and a 409 or 404 (another admin got there first) loads it
  again.
  Every write answers with the whole new state, which replaces the page's, so there is no second request.
  A camera's other zones (`otherZonesText`) are a secondary-color line under the zones line, because their names are
  saved with every event. Names with a word the backend's name check doesn't know get a note (`zoneNote`): a tonal
  `v-alert` with no `type`, so it takes the neutral color and no icon and reads quieter than an issue box, because it
  isn't a problem and doesn't count toward the alert above the list. A name that looks like an address is an issue box.
  A key Frigate made up (`zone_a9bacc03`) is what an event saves, so it leads; Frigate's name follows it in brackets
  only so the operator can find the zone in Frigate.
  A recorded camera's zones have one more line, from the API's `zones_note` (`zonesNoteLine` in `rows.ts`: untouched,
  changed, fits, or none). Only while the zones are untouched does it carry the link to Frigate's zones and the button
  These zones fit, an outlined primary button that POSTs `/cameras/{name}/zones/fit` and takes the page's new state
  from the answer, as every other action does. The page decides nothing: a camera that isn't recorded, or whose note
  isn't known yet, or that has a zone missing or turned off (its issue box says so), gets no line.
  A row recorded at an intersection (`intersection` true) has the zone advice under those lines (`intersectionAdvice`),
  a neutral note with **Show the example**; "The intersection tick, and the zone advice" has it.
  The Radar field is a drop-down, because the radars are a short fixed list and a typed name could only be wrong:
  each shows its state under its name, a radar `config.yml` doesn't set up can't be chosen, and a radar the file
  names that the unit doesn't have is listed as missing so the field says what the file says. Vuetify's select shows
  nothing for a `null` value, so the form holds "No radar" as an empty string and turns it back into `null` on Save.
  The plates switch is there only when the add-on is installed; otherwise Save sends `null` and leaves the file's value
  alone. A 422 for the radar shows under the field, every other failure inside the form.
  Reference picture: an entry in step offers it, as a text button with the row's other actions while Frigate answers
  (`canTake` in `reference.ts`, which also holds the pictures' addresses and the legend's rows). It
  opens `ReferencePicture.vue`, one dialog the page keeps, in two steps. The first has the intro and the note on what
  the picture gives away, and only Take the pictures: the note comes before any picture, because what it asks (make
  sure nobody is in either picture, which the admin answers for; share them as you would the exact location) is
  decided before the take, not after, and it stays above the pictures on the second step. The device asks Frigate
  whether it is tracking a person on the camera when the pictures are taken, so the note says what that check can and
  can't promise. The second step opens with one line, between the note and the pictures, because it is about these
  pictures and is read before them (`peopleLine` in `reference.ts`, an alert marked `data-people`): a warning when
  Frigate was tracking a person, and plain information for the other two, "Frigate wasn't tracking a person" and "the
  device couldn't check", because neither of them is a finding. The `seen` warning is solid (`variant="flat"`), so it
  doesn't read as part of the note above it, which is a tonal warning. Its text is the navy, not white (`on-warning`
  in `theme.ts`; see Color below). The line never disables a button: Save the zip and
  Take again work the same for all three, because the admin answers for the pictures. It follows the newest take and
  goes with the pictures when they are dropped. Below it the second step shows the two pictures side by side on a
  desktop and stacked on a phone (`v-col cols="12" md="6"`), the
  zones' legend with a `v-sheet` swatch in each zone's colour, the location box, and Save the zip, Take again, and
  Close. The pictures are plain `<img>` elements pointing at the device: the session cookie authorizes them, and the
  page keeps no copy of them, so nothing is left once the dialog closes; closing it, or taking again, tells the device
  to drop them. A picture that fails to load, or a 404 from Save, means
  the device no longer holds them, so the dialog goes back to its first step and says so rather than showing a broken
  picture with a working Save button. In fake mode the three lines are reached without changing code: the line for
  "wasn't tracking" is the default, `TM_CONTROL_FAKE_PERSON=1` gives the warning, and a camera whose detection switch
  on the Cameras page is off gives the "couldn't check" line.
- `src/components/` holds what several pages share: the device card, the confirmation dialog, the list of checks and
  their status marks (`status.ts`), "20 seconds ago" in words (`relative-time.ts`), waiting for a root job
  (`jobs.ts`, used by setup's system password and the entered secrets), one entered secret's form
  (`EnteredSecret.vue`, the Device page's tokens and keys, the Detection page's Frigate+ key, and the Sharing page's token), copying text
  (`clipboard.ts`, the diagnostics and the label lists; `CopyButton.vue`, an icon button that copies one value),
  saving a file (`download.ts`, the diagnostics and the model packages and files), a link to the docs site
  (`DocsLink.vue`, the Software update page's guides), and the waiting line (`WaitingLine.vue`, what is happening and
  the time so far, until a limit, when it emits `stopped`; `elapsed.ts`, "3:12", which the Wi-Fi join uses too). Use the line for a
  wait of more than about ten seconds whose end the page may not see. It also holds the pieces every page is meant to be
  built from (see "The pieces every page shares"):
  - `PageHead.vue`: a page's title and the one line under it. For every page after login but Home.
  - `SectionHeading.vue`: a section's heading, with a help button when the section has something to explain.
  - `FoldRow.vue`: the one way to fold a part away. Plain inside a long form, `boxed` for a section that stands alone.
  - `ResultLine.vue`: what the last action said, beside the control that caused it.
  - `Callout.vue`: something that needs doing or knowing now, with the link or the button that deals with it.
  - `StageList.vue`: a wait that has several stages.
- The `network` module is the Network page (`NetworkPage.vue`), the hotspot's settings for admins
  (`HotspotSettings.vue`, its name-or-password dialog `HotspotField.vue`, and `rules.ts`, the name and password rules),
  `FactRow.vue` (a label above a value with its Copy button), and `summary.ts`, the words for the unit's links and
  internet that the Device page's card reuses.
- The `sharing` module is the Sharing page (`SharingPage.vue`: the review alert, the order of the page, the section's
  open state, and the polling after a save), the table "Who can see where this device is" (`WhoSees.vue`), the
  default's dialog (`DefaultDialog.vue`), its Download your data card for admins (`DownloadCard.vue`, with `size.ts` for
  the database's size in words), its form for admins (`SharingForm.vue`, in the closed section), `words.ts` (the two
  server names), one choice's box (`ConsentBox.vue`), `ArchivePictures.vue` (the review of
  the reference pictures a database download carries), and `examples.ts`, the three sample payloads the "See an
  example" buttons show.
- The `update` module is the Software update page (`UpdatePage.vue`), for admins only, after Date and time in the menu:
  what is installed, the check, the offer with what it brings, the checks before a start, the start, the history, and
  the log. `RunProgress.vue` works out the rows of a run's stages, which `StageList.vue` (in `src/components/`) draws,
  `ReleaseNotes.vue` draws a release's notes as text, `Changes.vue` a Development offer's list of changes,
  `BeforeStart.vue` the checks, and `History.vue` the past runs. `update.ts` holds `useUpdate()`, which reads
  `GET /update` and asks again every 3 seconds while a run goes on, as `useJoin()` does for a Wi-Fi join, and
  `words.ts` the words for the stage ids and reason codes the device sends.
- The `about` module is the About page (`AboutPage.vue`), open to every signed-in user and last in the menu. It makes no
  request of its own. `credits.json` is its list of credits, one row per project; `script/tests/test_about_credits.py`
  checks it against the dependencies. `RoadParade.vue` and `parade.ts` are the parade, described in "The About page" below.
  `AgreementPage.vue` (`/about/agreement`, linked from the About page, with no menu entry) shows the operator agreement
  again, from `GET /setup/eula`, at its full height (`EulaText`'s `full`). `EulaText` breaks long words, because the
  agreement prints web addresses that are wider than a phone.
- `src/next.ts` decides where to go after login, and refuses to send anyone off the device.

## The About page

The page asks the device for nothing and fetches nothing, so it reads the same on the hotspot with no internet. Its
sentences and the order of its groups are in `AboutPage.vue`; the credits are the rows of `credits.json`, kept current
as `docs/development/tm-control.md` describes.

The parade is deliberate. After the page's last line sits a traffic cone with no visible label (a button whose
`aria-label` is "Count some traffic"). A click opens a strip of road, one traveler crosses it every 2 seconds, and a
tally counts them; a second click closes it. It stores and sends nothing, it stops when the page is left, and with
reduced motion nothing moves but the tally still counts. It is an Easter egg, so it is not in the user docs.

## Design notes

Who uses it: people who claim and run a pre-built Traffic Monitor. Many aren't technical, many are on a phone at the
roadside, joined to the device's own hotspot, with no internet. So the pages have to read clearly on a 375 px
screen, load with nothing from the internet, and say plainly what to do next.

### Color

The colors come from the device's home-page theme (`tmsetup_homepage_colors`), which `GET /api/v1/setup/status`
returns, so the setup and login pages already use them. `src/theme.ts` maps them onto one dark Vuetify theme:

| Theme color       | Default   | Used for                                                                 |
|-------------------|-----------|--------------------------------------------------------------------------|
| `background`      | `#0C1120` | The page background                                                      |
| `header_text`     | `#3a82ff` | Page headings (as on the old home page), primary buttons, links, focus   |
| `body_text`       | `#f8fafc` | Body text and text on cards                                              |
| `link_hover_text` | `#8895a7` | Secondary text: hints, labels, the "Step 2 of 4" line                    |
| (derived) surface | `#181d2b` | Cards and dialogs: the background mixed with 5% of the body text color   |
| (Vuetify) error   | `#CF6679` | Error messages and the red confirm buttons ("Remove viewer")             |

Contrast, for the defaults: body text on the background is about 18:1 and secondary text about 6:1. The blue is
5.2:1 against the navy, so headings and links pass WCAG AA. White text on the blue would be only 3.6:1, and white on
the red about 3.5:1, so filled buttons use the navy as their text color (5.2:1 on both). `theme.ts` picks whichever
of the background and body text colors reads better on each button color, so a device with other colors keeps
readable buttons. Warning, info, and success colors stay Vuetify's dark-theme defaults. They appear only as alert
text and as the status marks on the Status page, which against the navy are 5.2:1 (error) to 7.9:1 (warning); the
alert's faint tint lowers that a little. The one solid warning, the reference picture's "tracking a person" line,
turns that around: its text is the navy on the orange (7.9:1), chosen by `theme.ts` the same way as a button's,
because white on the orange would be about 2.4:1.

### Type

System fonts only, so nothing is downloaded: `system-ui, -apple-system, "Segoe UI", Roboto, "Noto Sans",
"Helvetica Neue", Arial, sans-serif`. The manifest's font name (`Helvetica`) is ignored, because a font name alone
falls back unpredictably on Android and Windows. The scale uses Vuetify's typography classes:

- Device name on the home page: `text-h4` (34 px).
- Page titles: `text-h5` (24 px), in the heading color.
- Section titles: `text-h6` (20 px).
- Body and form text: `text-body-1` (16 px). Hints and labels: `text-body-2` (14 px) in the secondary color.
- The setup code field: monospace, larger, with wider letter spacing, so it reads like the code printed on the card.

The font stack and sentence-case buttons are set in `src/styles/settings.scss`, Vuetify's documented SASS settings,
because Vuetify writes Roboto and capitals into its CSS. The only other CSS:

- `src/styles/focus.css`: a 2 px keyboard focus ring in the primary color. Vuetify's own focus cue is too faint to
  see on the filled buttons (about 1.2:1), and raising its opacity can't reach the 3:1 a focus indicator needs.
- `maplibre-gl/dist/maplibre-gl.css`, the map library's own stylesheet, for the Location page's map, its zoom buttons,
  its attribution, and its marker. Only `PinMap.vue` imports it, so it loads with the map and not with the page. The
  library draws all of that itself, so there is nothing in Vuetify to use instead; the marker takes the theme's
  `primary`.
- Three small scoped style blocks: the setup code field; spacing for the operator agreement's headings and
  paragraphs, which come from markdown and can't take Vuetify's classes; and tabular digits for the clocks on the
  Date and time page.
- `touch-action: none`, as a style attribute on the heading dial's ring only (`HeadingDial.vue`), so a finger dragged
  on the ring turns the needle instead of scrolling the page. It is behaviour, not look; Vuetify has no class for it.
- The Mounting page's highlight of a number that changed (`MarkedLine.vue`, a scoped block): a background in the
  warning color at 30% that fades out, and no fade with `prefers-reduced-motion`. See "What the bench changed,
  2026-12-02".

### Layout

Pages before login (setup, login, the agreement pages) have no menu: one column, at most 480 px wide, centered, with
a small `tm-01 | Traffic Monitor` line, as in the app bar, above the page title. Pages after login have the app bar and a menu drawer that stays
open from the `md` breakpoint (960 px) up and slides in below it. Content is left-aligned and at most 760 px wide.
Below `md` a page has 64 px of room under its end, so a browser's bar at the bottom of a phone's screen (Android
Firefox's, with the address bar at the bottom) never covers its last button.

Setup (one page, five steps):

```text
+--------------------------------+
| Traffic Monitor                |
| Step 3 of 5                    |
| [=========-----]               |
|                                |
| Create the administrator       |
| account                        |
|                                |
| Setup code                     |
| [ ABCD-EFGH        ]  (mono)   |
| Username  [            ]       |
| Password  [            ]       |
| Confirm   [            ]       |
|                                |
| [Back]      [Claim this device]|
+--------------------------------+
```

The fifth step is Sharing. The paragraph (nothing is shared unless the admin turns it on) is always there. When the
ThingsBoard token is already set (an upgraded device that had one), the Sharing page's own form (`SharingForm` with
`firstRun`, whose button reads "Save and finish") sits under it; without a token there is no form, since the token
is entered on the Sharing page later. "Not now" ends setup either way. If the state can't be read, the step is the
paragraph and "Not now".

Home (desktop; on a phone the drawer hides behind the menu button and the tiles stack):

```text
+-----------+------------------------------------------------+
| Traffic Monitor                                     (bar)  |
+-----------+------------------------------------------------+
| Home      |  +------------------------------------------+  |
| Status    |  | tm-device                       (h4)     |  |
| Device    |  | Traffic Monitor 0.7.1                    |  |
| Date and  |  | Serial number   Device time              |  |
|   time    |  | 000000001234    2026-10-27 14:32 (UTC-4) |  |
| Account   |  | (x) 2 problems need attention   (link)   |  |
| Users     |  +------------------------------------------+  |
|           |  Apps                                          |
|           |  [Dashboard] [Frigate] [Legacy dashboard]      |
|           |  Device administration         (admins only)   |
|           |  [Node-RED] [Camera feeds] [Cockpit]           |
| admin     |                                                |
| Log out   |                                                |
+-----------+------------------------------------------------+
```

Account: the username and role, then "Change your password", then "Log out everywhere". Users: who can view the
data, an "Add a viewer" form, and the list of accounts, each viewer with a menu to set a new password or remove them.

Above the device card the home page can show up to two lines, both a plain `v-alert` with a "See it" link at the end,
the Wi-Fi join's (admins only, `JoinBanner.vue`) below the software update's (`UpdateBanner.vue`, everyone):

```text
+------------------------------------+
| (i) An update to 0.8.1 is running. |  info while it runs
|     The device stops answering     |
|     for a few minutes while it     |
|     switches.            [See it]  |  admins only: to /update
+------------------------------------+
| (v) Updated to 0.8.1 2 hours ago.  |  success for a day after an update
+------------------------------------+  ends, then nothing; the other
                                          endings are warnings
```

The update line is the only thing a viewer is told about an update, so that a person who opens the home page while
the device is switching knows why it goes quiet. A viewer sees the line and no link, because the Software update page
is for admins. The words are `noticeLine` in `modules/update/words.ts`: the version, else `commit` and the first
seven characters, else nothing. The control app decides how long an ending is shown (a day). The banner asks when the
home page loads and every 10 seconds while the update runs, works out "2 hours ago" again every minute, shows nothing
when it can't read its first answer, and leaves its line alone when a later ask fails, because the device is expected to
go quiet in the switch.

Under the device card, for an administrator, the setup steps (`SetupSteps.vue`, drawn from `GET /status`'s `steps`):

```text
+------------------------------------------+
| Set up this place      1 of 6 done       |  h6, then a text-body-2 count
| Do these with the unit mounted where     |
| it will count.                           |
| (v) Clock                                |  mark, name, the check's words
| (o) Location                             |  and its link, from steps.ts
|     Add the place where the unit is ...  |
|     Open the Location page               |
| (o) Mounting ... Detection ... Zones ... |
| (o) First count                          |
|     Wi-Fi (optional)                     |  no mark; never counted
|     Sharing (optional)                   |
| Moving the unit? Add the new place and   |
| deploy there                             |  link to /location
|                              [ Hide ]    |  outlined, 44 px, right
+------------------------------------------+
| Apps ...                                 |
```

- It is a list on the page, not a card: the device card is the page's one card, because the device is the one object,
  and a second card would give the checklist the same weight as the device's name. The list uses the page's own
  `h2` and secondary text, as the apps' headings do.
- The page works out nothing. `steps.ts` looks each step's check up in the report by id, in the report's order, and
  shapes a row: the mark from the check's status, the check's `detail`, and its link (a counted step's link is the
  check's `fix` link; an optional step's is "Open the <page> page", from the check's `page`). A step whose check isn't in
  the report gets the question mark and "Couldn't be checked." The count is the rows that aren't optional and are `ok`.
  `showSteps` is true for an administrator while the report says `steps_open` and doesn't say `steps_hidden`. The device
  works `steps_open` out; a report without it shows no list.
  The list never names a place: no description and no coordinate, because the check's words carry none.
- Polling (`components/visiblePoll.ts`, the composable the Status page uses too): the home page reads `GET /status`
  every 10 seconds only while the list shows and the page is visible, skips a tick while a read runs, and reads at once
  when the page becomes visible again. A viewer's page makes no extra request and polls nothing. A read that fails
  leaves the last report drawn.
- Hide sends `PUT /status/steps` and takes `hidden` from its answer. A read that was asked before the answer came may
  still carry the old value, so the page counts each Hide answer and drops an older read's. A refusal ("This device has
  no place in use yet.") shows under the button. The Status page, for an administrator while the report says both
  `steps_hidden` and `steps_open`, shows "The setup steps are hidden on Home." and a button "Show the setup steps on
  Home" that sends `hidden: false` and goes to `/`. When the list has no work the home page has none, hidden or not, so
  the line would offer nothing.

The page shown when the session can't be loaded (`App.vue`: the control app is stopped, or the device is) is a column
of its own with the red error and Try again. It asks nginx's `/update-switching` once, with a plain `fetch` (never the
API client, which would send the question to the control app that isn't there). A 204 means an update is switching, and
the page becomes "The device is updating": an info notice that the device stops answering for a few minutes and that
the page keeps trying, no red error and no button, and the session is tried again every 10 seconds, one try at a time.
When the session answers, the page reloads, because the tab may hold the page of the version before (opened during the
switch, it can run the old code against the new control app), and the reload starts the router's guard from a fresh
start. The page stays the "updating" one until the browser has loaded the new one, and nothing is asked once the session
has answered: no page behind the login mounts first. The reload goes through `src/reload.ts`, one function, because a
test can't spy on `window.location.reload` in jsdom. A 401 that arrives while the browser is on the login page doesn't
send it to the login page again.
Any other answer, or none, leaves the error page and Try again as they were.

### Copy

- Name things as the operator knows them: the device, the setup code on the card, the system password (the Linux
  password for Cockpit and SSH), administrator and viewer.
- Buttons say what happens: "Start setup", "Claim this device", "Set system password", "Skip and keep the current
  password", "Log in", "Change password", "Add viewer", "Remove viewer", "Log out everywhere". A result uses the same
  verb ("Password changed").
- Errors show the API's own message, which says what went wrong, and add the next step where the API can't know it,
  such as "Check that this phone is still on the device's network" when the device doesn't answer.
- Results appear next to the form that caused them and stay there, rather than in a toast that disappears.
- Sentence case, no exclamation marks, no apologies.
- A link to the docs site goes through `DocsLink.vue`, which opens a new tab and says that it needs the internet. A
  sentence that names another page of the app links to it.
- On the unit's own hotspot, the login and setup pages open with a tonal info note (`HotspotNote.vue`): no internet,
  then three numbered steps from the phone's sign-in window to a browser, which saves the downloads the window can't.
  Copy the `.local` address comes first, because the second step (Use this network as is on Android, Use Without
  Internet on an iPhone) closes the window and the note with it; the third names the Nearby devices permission an
  Android 17 browser needs. The address has a Copy button and is text, not a link, because a link would open inside
  the phone's sign-in window.

### Principles

- One memorable element: the device card, which reads like the label on the box, with the device's name as the
  largest text in the app. Everything else is quiet.
- Cards only for things that are objects (the device, an app to open); forms sit directly on the page.
- Nothing depends on hover. The main action on each page is a large button (44 px tall), and menu rows are 48 px.
- Keyboard focus is always visible, and moving between setup steps puts the focus on the new step's heading.
- Nothing waits forever: the system-password step stops waiting for the device after two minutes and lets setup go
  on, and the skip button, which reads "Continue without waiting" then, works while it waits.
- That step stacks its two buttons, each the width of the column, "Set system password" on top: the skip button's
  words don't fit beside it, and side by side they wrapped with the quieter one first.

### What the screenshot review changed

The first build was checked in fake mode at 375 px and 1366 px wide. These changed after that review:

- The red confirm buttons had white text at 3.5:1. They now get the navy, like the blue buttons.
- The menu used Vuetify's compact "nav" list, whose 13 px text is small on a phone. It's a plain list now (16 px).
- Checkboxes sat 8 px inside the text column; they now line up with it.
- Fake mode showed the laptop's own hostname on the device card, which would end up in shared screenshots. Fake
  mode now reports `tm-fake`, as it already reported a fake serial number.

### Defaults rejected

- Vuetify's capitalized buttons: harder to read, and capitals read as shouting.
- Vuetify's stepper header for setup: its four labelled steps wrap or truncate at 375 px. "Step 3 of 4" with a
  progress bar says the same in one line.
- Toasts (snackbars) for results: they vanish before someone glancing at a phone reads them.
- Icon-only row actions on the users page: a menu with words is clearer, and fits a phone.
- Stat tiles with big numbers on the home page: the device has no live numbers to show yet, and the next milestone's
  status checks get their own page.
- A web font, or Roboto from Google: the device is often offline.

### The pieces every page shares

The pages grew one at a time, and each found its own way to open, fold, and say what happened. These six pieces are the
one way for each, so that learning one page teaches the rest. They bring no new color, font, or icon set: the fold,
the help button, and the stage list are the forms that worked best on one page, made to stand alone. Mounting uses the
fold and Software update the stage list; the other pages take the pieces up one page at a time. The sample page
(`page-pieces-demo.html`) shows them all.

- **The opening** (`PageHead.vue`): the title is the menu's word, and one line under it says what you can do there. A
  person often arrives from a link, such as a check's fix, and the line tells them they are in the right place. The
  page passes its line in. Home doesn't use it, because it opens with the unit's name; nor do the pages before login,
  where the step's heading is the title.
- **A section's heading** (`SectionHeading.vue`): one look for every `h2` and `h3`. Its help says how to find a value or
  what a word means, and never what an action will do, which stays in view. The button is `FieldHelp`'s, so help looks
  and works the same beside a field and beside a heading.
- **The fold** (`FoldRow.vue`): for what only some people need, sometimes. Its title carries the part's value, and a mark
  when something inside needs a look, so nothing is hidden by being folded. It has two looks and one behavior: plain
  inside a long form, where a box would take width from the fields, and boxed for a section that stands alone.
- **The result line** (`ResultLine.vue`): a success is one line with the OK mark, with the next step after it where there
  is one. An error is an alert. An alert means something needs doing, so a success isn't one. The line's place
  (`role="status"`) is in the page before there is a result, because a screen reader announces text that arrives in a
  place it knows, and can miss a place that arrives with its text. The gap above a result comes with it, so there is no
  empty space under the control until then. A page clears the result when the next action starts: the same words again would
  change nothing on the page, so nobody would see or hear that they are new.
- **The callout** (`Callout.vue`): an alert that says what is wrong and carries the way there, a link to what fixes it or
  a button for something on this page. A link to a page of this app goes through the router, and isn't drawn for a
  person who can't open that page, so the text has to make sense alone. A link to another app on the unit, such as
  Frigate, or to a web address is marked `external`: it is a plain link the browser follows, and it is always drawn. The
  router knows nothing about who may open another app's page, so the page that uses the callout has to judge that for a
  viewer.
- **The stage list** (`StageList.vue`): what is done, what is running, and what is to come. It draws plain rows and knows
  nothing about an update; `RunProgress.vue` works those out.

At 375 px the sample page's longest fold puts its value under its title, each callout's button is under its text, and
nothing scrolls sideways, folds shut or open. The boxed fold has 4 px above and below its row for the button's focus
ring, which reaches that far past the button and which the card would otherwise cut off.

Rejected:

- The help button inside the heading: a screen reader's list of headings would read "Hotspot, Help: Hotspot".
- A bigger title, and the arrow at the right, for the boxed fold, as the Network page's panels have: two looks for one
  behavior is enough, and the box is the difference worth keeping.
- The callout's button beside its text: on a phone it leaves the sentence a few words a line.
- A sentence for every page's opening written now, in one file: a sentence no page shows is one nobody reads or checks.
  The file comes with the first page that uses it.

### Status, Device, and Date and time

The same people use these pages, often on a phone at the roadside, on the device's hotspot, with no internet and no
SSH. Their one job is to answer "is it working, and if not, what do I do" at a glance, in sunlight, and then to let
an admin do the few things that fix it. The notes above still hold: the device's colors, system fonts, cards only
for objects, no toasts, results where they happened, nothing that depends on hover.

#### Color and type

- No new colors. The five check statuses use Vuetify's dark-theme success (`#4CAF50`), warning (`#FB8C00`), and
  error (`#CF6679`), and the secondary text color for "unknown" and for "to do", only on each check's status mark and
  the verdict's icon. Titles and details stay in the text colors: a page of colored rows looks alarming and says nothing.
- Shape carries the status as well as color: a tick (`mdiCheckCircle`), an open circle (`mdiCircleOutline`, "To do",
  for a setup step nobody has done, which is neither fine nor a fault), a triangle (`mdiAlert`), a cross
  (`mdiCloseCircle`), and a question mark (`mdiHelpCircle`). Each row also names its status for screen readers
  ("Problem: Frigate"). Both live in `src/components/status.ts`.
- The verdict is `text-h5` in the body text color, not the heading blue, which would fight the status icon beside
  it. Group titles are `text-h6`, check titles `text-body-1`, details `text-body-2` in the secondary color.
- The two clocks are `text-h4` with tabular digits, so the time doesn't shift sideways as it ticks.

#### Layout

Each page has one bold thing: the verdict on Status, the card on Device, the two clocks on Date and time. Content is
left-aligned and at most 760 px wide, as on the other pages.

Status (an admin's view; viewers see the same list with no buttons but Refresh):

```text
+----------------------------------+
| Status                      (h5) |
| (x) 2 problems need         (h5) |
|     attention                    |
| Checked just now        [Refresh]|
|                                  |
| Services                    (h6) |
| (v) Traffic Monitor pod          |
|     Running since 09:12.         |
| (x) Frigate                      |
|     Stopped after a failure.     |
|                 [Restart Frigate]|
|     Frigate is restarting. ...   |
|                                  |
| Hardware                    (h6) |
| (!) Radar on /dev/ttyACM1        |
|     A radar is plugged in, but   |
|     it isn't enabled. ...        |
| (v) HEVC decoder                 |
|     /dev/media1, reached ...     |
|                [Re-scan hardware]|
+----------------------------------+
```

- The verdict sums up the report: "Everything is working", "Working, with N things to look at" (warnings only),
  "N problems need attention" (any error), or "Some checks couldn't run" (unknowns and nothing worse). Setup steps left
  are counted after it, as "N steps left to set up." (`verdict` in `status.ts`: "No problems found. 4 steps left to set
  up." when only steps are left, with the open circle beside it, and the same words after another sentence, such as
  "1 problem needs attention. 4 steps left to set up."). The home page's device card shows the same sentence as a link
  to `/status`. The UI counts what the report's `summary` says and decides no step itself.
- One plain list per group, with no tiles, counts, or collapsing: a problem is never hidden behind a tap.
- A check's fix shows as the API words it (`CheckList.vue`). A restart fix is a button named for the unit ("Restart
  Frigate"), right-aligned under the detail, for admins only. A group with any re-scan fix gets one "Re-scan
  hardware" button at its end. A link fix is a link at the end of the detail; a hint is a sentence after it. A link to a page only an administrator can open is left out for a viewer
  (`components/links.ts` asks the router whether the route is `adminOnly`); an address the router doesn't know, such as
  the Dashboard's, is drawn.
- A restart asks first and says what the person will notice ("The camera view stops for about a minute while Frigate
  restarts."; `modules/status/restarts.ts`). Its result stays under the button until the check stops offering the
  restart.
- The list checks again every 10 seconds while the page is visible, and at once when it becomes visible again. A row
  that changes just changes, with no animation. When the device stops answering, the last list stays, with the error
  above it, and "Checked 2 minutes ago" keeps counting.
- "Checked ... ago" counts from when the page received the report, on the phone's clock, not from the report's own
  time: the device's clock may be wrong, which is one of the things the page reports.

Device:

```text
+----------------------------------+
| Device                      (h5) |
| +------------------------------+ |
| | tm-device              (h4)  | |
| | Raspberry Pi 5 Model B Rev   | |
| | 1.0, 8 GB memory             | |
| | Traffic Monitor 0.8.0        | |
| | Device ID                    | |
| | Serial number                | |
| | Running for                  | |
| | Storage                      | |
| | 23 GB free of 58 GB          | |
| | [=======-------------------] | |
| | Temperature                  | |
| | Power                        | |
| +------------------------------+ |
| Software                    (h6) |
| Frigate 0.18.1    Node-RED 5.0.8 |
| go2rtc 1.9.14     nginx 1.31.0   |
| Commit 2da617a on dev   ...      |
| +------------------------------+ |
| | Tokens and keys     (h6)  v  | |
| +------------------------------+ |
|   opened:                        |
|   Credentials this device ...    |
|   Plate Recognizer API token     |
|   Set.                           |
|   [ Plate Recognizer token   (o)]|
|   [Save] [Remove]                |
| +------------------------------+ |
| | System password     (h6)  v  | |
| +------------------------------+ |
| +------------------------------+ |
| | Radar settings      (h6)  v  | |
| +------------------------------+ |
|   opened (one form per radar):   |
|   TM_RADAR_SERIAL_PORT_00        |
|   OPS243-A, firmware 1.2.1.      |
|   [ Speed unit       mph    v ](?)|
|   [ Slowest speed   mph      ](?)|
|    Blank uses 5 mph.             |
|   [ Signal threshold         ](?)|
|    Blank uses 20.                |
|   Extra commands             (?) |
|   [ R<60            ]    Remove  |
|   Add a command                  |
|   (!) A command can change ...   |
|   [ Save ]                       |
| Diagnostics                 (h6) |
| [Download diagnostics] [Copy]    |
| Power                       (h6) |
| [Reboot the device]              |
| [Shut down the device]           |
+----------------------------------+
```

- The device card is the home page's card, extended: the one card, because the device is the one object. The storage
  line has the app's only bar, because it shows a proportion, which words do badly.
- Diagnostics and Power are for admins only. Copy uses the browser's clipboard on HTTPS and, on the plain HTTP a
  device is usually reached over, the older select-and-copy. That can be refused, because the tap that asked for it
  was a few seconds ago by the time the text arrives (iOS Safari is strict). Then the text appears in a read-only
  box, already selected, with "Copy the text from the box below." A later Copy or Download hides the box again.
  Selecting sets the range as well as calling `select()`, which iOS Safari ignores on a read-only textarea.
- Tokens and keys is for admins only, between Software and Diagnostics: one form per secret `GET /secrets` lists,
  but the Frigate+ API key, whose form is on the Detection page, and the ThingsBoard access token, whose form is on
  the Sharing page. The Plate Recognizer token and license key appear only on a device with the add-on. The section
  ends with "The Frigate+ API key is on the Detection page. The ThingsBoard token is on the Sharing page.", each
  last phrase a link (`/detection#frigate-plus`, `/sharing`), so an admin who looks for either here finds it. It's
  one expansion panel, closed when the page opens; a link to `/device#tokens-and-keys` opens it and scrolls to it. (A
  link to `/device#power` scrolls to Power, which is no panel; the update's waiting restart links there.) The page shows
  no problem in the panel, so closing it hides nothing a person needs to see: the Status page warns about a missing
  token. The panel's title, a button, sits inside the `h2`, so the heading stays a heading for
  screen readers. Each form is a small heading
  with the secret's name, a line saying whether it's set ("Set." or "Not set."), a field that is always empty when the
  page loads, Save, and Remove when there's something to remove. No part of the value is ever shown back, so the field
  can't hold the current one; an admin who isn't sure which value the device has saves it again. The field hides
  what's typed, with an eye button ("Show"/"Hide") to check a long token before saving it, and it's emptied once the
  device has the value.
- Saving or removing restarts the apps that read the value, so it takes as long as they do. While the job runs, an
  info line under the buttons says so ("Saving. Node-RED restarts, which takes about thirty seconds."), as setup's
  system-password step does, rather than leaving only a spinner for half a minute. The time is the sum of each app's
  (Node-RED and Plate Recognizer about thirty seconds, Frigate about a minute). Frigate's note adds "Traffic isn't
  counted while it does.", because the page says "Frigate restarted." when its container is up, before detection
  has started again. Remove asks first and names both
  the restart and what stops ("The upload to ThingsBoard stops until a token is set again."). Save doesn't ask:
  the section's paragraph already says it restarts the app, and a second tap for every token would be noise.
- The result stays under the form: "Saved. Node-RED restarted.", or "The value wasn't saved." with the job's log
  lines. When the log says the secret is written (an app failed to restart after the write), the headline says "The
  value was saved, but a restart failed." instead, so it doesn't contradict the log. Or, when the device never reports (the page waits five minutes, because the job can wait out two
  restarts), a warning to reload the page in a minute.
- System password is for admins only, after Tokens and keys (`SystemPassword.vue`): one expansion panel built as
  Radar settings is, closed, opened by `/device#system-password`, that asks nothing until Set system password posts
  to `POST /system/password` and follows the job as setup's step 4 does; the account's name is the system info's
  `installing_user`, and the fields are emptied once the job says it set the password, because no page shows one.
- Radar settings is for admins only, between System password and Diagnostics (`RadarSettings.vue`, one
  `RadarSettingsForm.vue` for each radar `GET /radars/settings` lists). It is one expansion panel built as Tokens and
  keys is, closed when the page opens, with the title inside the `h2`; a link to `/device#radar-settings` opens it,
  loads it, then scrolls to it (one `scroll-margin-top` rule clears the app bar). It asks the API only when first
  opened, so a closed section costs the page no request, and again for Check again, for Try again, and after a 409.
  When the route is missing (the page and the API at different versions during an update) the section says "Couldn't
  load the radar settings." with Try again and the rest of the page works.
  A device with no radar in the file says "This device has no radar set up."
- A form is the radar's name, its model line ("OPS243-A, firmware 1.2.1.", or "No answer from the radar yet."; the
  Mounting row's formatter), then the Speed unit select (the API's `units`, `FieldHelp` on each field), the Slowest
  speed reported and Signal threshold boxes, the Extra commands, and Save. The two boxes are text fields with
  `inputmode="decimal"` read by `decimal()` from `lengths.ts` (a comma is a decimal mark, as on the Mounting page);
  blank sends null, a number goes as a JSON number, and text that isn't a number shows the box's range sentence and
  sends nothing, so the framework's 422 can't be caused. The hints are the API's defaults ("Blank uses 5 mph." for the
  unit chosen in the form, "Blank uses 20."). Ranges stay the API's: a 422 puts each sentence under its box or its
  row. The form works out no default, limit, or comparison.
- Changing the unit while a slowest speed is typed keeps the number and says "This number is now read in km/h. Check
  it." The number isn't converted: the device keeps the number when the unit changes.
- Extra commands are one text field and a text Remove button for each row (at least 44 px tall, 56 px to sit level with the field), then
  Add a command (off at the API's `commands_max`). A refused row shows its sentence under it after Save and the save
  writes nothing; the list's own refusal (too many) shows under the list. A tonal warning shows whenever the list has
  a row, and a plain sentence when a loaded command is gone from the list ("Removing a command stops sending it. It
  doesn't undo it ..."), because removing a command doesn't reset the radar. A list the file holds in a shape that
  can't be read starts empty, says so, and keeps Save on, because saving is what puts it right. The commands'
  sentences are `radarSettingsWords.json` (the SAVE_REASONS codes and nothing else; `script/tests/
  test_radar_settings_words.py` holds it to `core/radar_settings.py`), and the section's other sentences are in the
  templates.
- Save sends `{speed_unit, speed_min, magnitude_min, extra_commands, version}` and waits up to 20 seconds with
  "Waiting for the radar to confirm..." beside it; the result is "Saved. The radar confirmed.", "Saved. The radar
  hasn't confirmed yet." with Check again, or "Saved." for a radar that is off. It is off while the form is as loaded.
  A 409 (`config_changed`: the version is stale or the file changed in the save) shows "The settings changed since
  this page loaded. They have been loaded again." and loads the section again; any other error shows the API's
  message above Save. After a save, the radar the API gives back replaces that radar in the list, and the form starts
  its fields from it but keeps its result line until the next edit.
- A radar that is off shows "This radar is off. Its settings are saved, and sent when it is turned on." and, when
  Node-RED still holds an answer, its model line, but never "The radar reports ..., not the values saved.": nothing is
  sent to an off radar, so a difference is expected, and the off sentence says when they're sent. For a
  radar that is on, `differs` shows that sentence as a tonal alert (no `type`, as the Mounting row's) with Check
  again, leaving out what the answer doesn't carry.
- The notes are tonal alerts and plain text, never toasts: no color but the theme's, and nothing depends on hover.
  Checked in fake mode at 375 and 320 px with one radar and with two: no horizontal scroll, every button and link at
  least 44 px.
- Reboot and Shut down each ask first. After the device accepts, the page says "Rebooting. This page will stop
  answering for about two minutes." in place of the buttons. When something such as an update holds the shutdown off,
  the API's message shows there instead.

Date and time (below 600 px the clocks stack, the device's first):

```text
+----------------------------------+
| Date and time               (h5) |
| This device                      |
| 14:32:07                    (h4) |
| Oct 28, 2026                     |
| UTC-07:00                        |
| This browser                     |
| 14:35:12                    (h4) |
| ...                              |
| The device is 3 minutes behind   |
| this browser.                    |
| [Set from this browser]          |
|                                  |
| [Time zone: America/Los_A... v]  |
| [Save time zone]                 |
|                                  |
| (o) Keep time from the internet  |
|     The device has no time       |
|     source right now, so its     |
|     clock runs on its own.       |
+----------------------------------+
```

- Both clocks tick on from the last answer. The sentence under them compares the instants, and the offsets from UTC
  the clocks show, so two names for one zone (`Etc/UTC` and `UTC`) don't read as different. The device reports whole
  seconds, so its clock can trail the browser's by a second; the sentence allows five.
- "Set from this browser" is the filled main button when the clocks differ, and outlined when they agree. It sends
  the browser's time and time zone, and the result says what the device did: "Time set from this browser.", or "The
  device already keeps time from the internet, so only the time zone changed.", followed by "Frigate and Node-RED are
  restarting." when the zone changed, or by "The clock moved ahead, so Frigate is restarting. The camera view is back
  in about a minute." when the time moved ahead by more than 20 seconds (`restarting` lists `frigate.service`; the
  device restarts Frigate because such a step stops its camera feed). When the device doesn't know the browser's zone
  (its tzdata can be older), the time still goes on and the result adds "The device doesn't know this browser's time
  zone (<zone>), so pick one below." When the device had to leave internet time off to keep the new time
  (`ntp_left_off`), the result says so and asks to turn on Keep time from the internet once the device is online.
  When internet time reached a time source while the time was being set (`ntp_took_over`), the result says the device
  got the time from the internet and keeps that, not the browser's. The Frigate sentence follows any of these.
- Each change on the page clears the results of earlier ones, which it may have made untrue.
- A viewer sees the clocks, the sentence, the time zone, and whether the device keeps time from the internet, with
  no button, picker, or switch, and the page ends with "An administrator can set the time and time zone here."

#### Using a model by its ID, 2026-11-13

A Frigate+ model could only be used once it was on the device, which meant Frigate's own settings page or an upload,
and a person with a phone and the model's ID on the Frigate+ website had to leave the control app for the first.
The Frigate+ section now has a second panel, beside the key's: paste the ID, and Frigate downloads the model. It sits
with the key because the key is what it needs, and it is a panel because it's for the one time a model is chosen, so
it needn't take room on a page most people read. The download takes minutes, so the panel opens when one runs and the
page follows it instead of holding a request, and the Status page's Frigate+ warning (a key, no Frigate+ model) now
links to it.

#### What the screenshot review changed

The pages were checked in fake mode at 375 px and 1366 px wide, as an admin and as a viewer.

- Tapping the time zone picker put the caret where the finger landed, so typing "Berlin" made
  "America/Los_AngBerleles" and an empty list. The picker now selects its text when it gets focus, so typing replaces
  the zone.
- After a zone change and turning NTP off, the earlier "already keeps time from the internet" result still sat under
  "Set from this browser" and contradicted the switch below it. Each change now clears the earlier results.
- A "Time zone" heading sat right above a picker whose own label reads "Time zone". The heading is gone; a viewer
  sees "Time zone" as a label above the zone's name, like the card's facts.
- Tokens and keys (checked in fake mode at 375 px and 1366 px, with and without the Plate Recognizer add-on): the
  first build showed only a spinner on Save while the job ran, which on a device lasts half a minute or more. The
  info line under the buttons came from that.
- Looked at and kept: each token's name shows twice, as the form's heading and as the field's label. The heading
  carries the "Set." line, and the label is what a screen reader announces in the field.
- Looked at and kept: when Frigate is down, three checks offer "Restart Frigate", and a restart's result shows under
  all three, because each button does the same thing and the result tells the person not to press the others. On a
  wide screen the right-aligned buttons sit far from their row's text, but they line up in one column with Refresh,
  and one layout for every width keeps the list simple.

#### Defaults rejected

- Dashboard tiles with counts per group, a donut, or badges per section: the verdict sentence says it in words.
- Colored row backgrounds: color only on the status marks.
- Collapsible groups: a problem must never be hidden behind a tap.
- A snackbar for "Restarting": results stay under the button that caused them.
- An icon-only or "Fix" button: each button names what it acts on.
- A `datetime-local` input for setting the time: the browser already knows the time, and typing it at the roadside
  is error-prone.
- Animating list changes when the checks refresh.
- A gauge for the temperature.
- "Checked ... ago" from the report's own time: wrong whenever the device's clock is.

### Detection

The same people, the same rules. The page answers "what does this device look for, and with which model". It is also
where the Frigate+ API key lives, and where a Frigate+ model is used by its ID, since the key is how Frigate gets a
Frigate+ model. Everyone who can log in sees it all; admins also get the key's form, the ID form, and the actions that
change the model (upload, use, download, delete), which sit in this layout without moving anything.

The page keeps the running model in one place, its card under "Model in use", and has four sections in this order:
Object detection, Model in use, Frigate+, Other models on this device.

```text
+------------------------------------+
| Detection                     (h1) |
| See which model Frigate detects ...|
|                                    |
| Object detection              (h2) |
| [! Frigate isn't answering; ...]   |
| Detector        Running model      |
| edgetpu         My model, a local  |
|                 model              |
|                                    |
| Model in use                  (h2) |
| +--------------------------------+ |
| | My model  (In use)        (h3) | |  <- tinted
| | Local model, trained 2026-10.. | |
| | Tracked but not recognised by  | |  <- outside the fold: visible
| | the running model: !dog! !cat! | |     while it is closed
| | [Download]                     | |
| | (Frigate runs My model.)       | |
| | v Files and objects            | |  <- open here; "Objects" with no files
| |   Frigate tracks only the      | |
| |   objects in both lists.       | |
| |   (Frigate reports a different | |  <- only when the lists differ
| |    list than this model's      | |
| |    .json.)                     | |
| |   Objects the running model    | |
| |   recognises (3) (h4)  [Copy]  | |
| |   As Frigate reports them.     | |
| |   [person] [bicycle] (car)     | |  <- [filled] = tracked
| |   Filled: tracked on this      | |
| |   device.                      | |
| |   Objects tracked on this      | |
| |   device (6, 2 not recognised) | |
| |   (h4)                 [Copy]  | |
| |   (person) (car) !dog! !cat!   | |  <- !amber! = not recognised
| |   Amber: the running model     | |
| |   doesn't recognise it.        | |
| |   mine.tflite, 2.0 KB, SHA-256 | |
| |   mine.tflite.json, 433 bytes  | |
| +--------------------------------+ |
|                                    |
| Frigate+                      (h2) |  <- outside the panel
| When the device is online and has  |
| a Frigate+ API key, an             |
| administrator can use a model by   |
| its ID below, or ...               |  <- both paragraphs: everyone
| When it's offline, an              |
| administrator can upload ...       |
| > API key  set                     |  <- admins: two panels, closed (an
| > Use a model by its ID            |     h3 holds each title); a viewer
|                                    |     sees no panels
|                                    |
| Other models on this device (2)(h2)|
| [Upload a model]                   |
| (Deleted ... result, if any)       |
| +--------------------------------+ |
| | The installer's model     (h3) | |
| | yolov9-s-...edgetpu.tflite     | |
| | [Use] [Download]               | |  <- filled, outlined
| | > Files                        | |
| +--------------------------------+ |
| +--------------------------------+ |
| | Test site yolov9          (h3) | |
| | Frigate+ model, trained ...    | |
| | [Use] [Download] [Delete]      | |  <- filled, outlined, error outlined
| | v Files and objects            | |
| |   0123...cdef, 4.0 KB, SHA-256 | |
| |   0123...cdef.json, 433 bytes  | |
| |   Objects it recognises (3)(h4)| |
| |   [Copy] [person] [bicycle] .. | |
| |   Filled: tracked on this      | |
| |   device.                      | |
| |   Doesn't recognise 2 objects  | |
| |   tracked on this device:      | |
| |   !dog! !cat!                  | |
| +--------------------------------+ |
| (No other models on this device.)  |  <- when there are none
+------------------------------------+
```

A viewer sees the same page without Upload, the card buttons, and the two Frigate+ panels, and keeps the Copy buttons
and the Frigate+ text.

- A line under the title says what the page is for, in two sentences so a viewer isn't told the page lets them
  switch models.
- The detector and the running model are two facts, label above value, in the Device page's Software grid.
  "Detector", not "Hardware detector", because the value is `cpu` on a device without an accelerator; "Running
  model", because the page's verb for the state is "runs". The detector is named as Frigate and a model's sidecar
  name it, so it can be matched against the "for edgetpu" under each model. When Frigate doesn't answer, a warning
  above the facts says the page shows what Frigate's config file says.
- Each model is a bordered card (`border rounded-lg`): its title in an h3, so a screen reader can step between models,
  then its facts on one line, starting with its kind ("Frigate+ model" or "Local model"). The border says each card is
  one choice. Only the card Frigate runs is tinted, with the theme's `surface` (no elevation, no new color). A card
  shows what decides a switch, and its files and objects wait in its own closed fold, titled "Files and objects", or
  "Files" for a model with no labels. The fold's title is a plain button, not a heading, and the fold is transparent so
  the tint shows through. Each model looks the same wherever it's listed.
- The fold has one line per file with its size and the first 12 characters of its SHA-256. The full hash is the hash's
  tooltip, for comparing with a download's SHA256SUMS on a computer; on a phone the 12 characters are enough to tell
  two files apart. A file's name shows only when it isn't the title already. The installer's model has no sidecar, so
  it's titled "The installer's model", with its file name as its facts line. At 375 px each of those lines wraps to
  two, "SHA-256" and its hash staying together. A file name may break anywhere (`word-break: break-all`, scoped in
  `ModelBlock.vue`): the names that are long are IDs, and otherwise a 32-character Frigate+ name that fills a card's
  line leaves its comma to start the next one.
- The card in use is always there once the models have loaded, so the running model's lists have a home whether
  Frigate answers or not. The page makes the card when the list has none. A default with no file on the device
  (Frigate's built-in model on a device without a Coral, which the API can't list) gets one with "Built into
  Frigate." as its facts line ("Set up by the installer." for the installer's model) and no files; a running model
  with no entry in the list gets one titled with its name, or "Unknown model" when Frigate gave none, with no buttons
  and no file lines. Without the first, a CPU device's one choice would be a button with no
  card. The other cards are as the API lists them.
- One chip per model at most, in words: "In use" (in the heading blue), "can't run on this detector", or
  "incomplete" (a model file without its sidecar, or the other way round). The API's reason, when it has one, is a
  line under the facts.
- The card in use's fold holds the running model's lists, in this order: the sentence "Frigate tracks only the objects
  that are in both lists.", the "different list" line when it applies, "Objects the running model recognises" with its
  source line, "Objects tracked on this device", then the file lines. The sentence says how the two lists relate, so
  "dog" in the second list and not the first is never tracked. The second is "Objects tracked on this device", not "by
  this model", because it's Frigate's `objects: track` config, not the model's; the wording sends someone to the right
  place to change it. The fold is titled "Files and objects", or "Objects" on a card with no files. The lists
  (`RunningLists.vue`) are plain h4-headed lists, always shown inside the fold: the page's earlier two closed panels
  were rows to open inside a card that is itself a row to open, and a fold never sits inside a fold.
- The running model's list is Frigate's, as `labels.recognised` says, with `labels.source` naming where it came from
  in a caption; for a model with no `.json`, such as Frigate's built-in model, it's the only list there is. When it's
  Frigate's and the objects differ from the model's `.json`, as sets, one plain line says so. It has no alert color:
  it's rare, and usually a deliberate label-map edit. The `.json`'s own list isn't shown a second time on the card in
  use, so the card has one list of what the model recognises. The other models' cards keep theirs.
- The label lists are chips because they are many short words that wrap well on a phone. Each list's Copy puts it on
  the clipboard comma-separated, ready to paste elsewhere, and says "Copied." beside the button for two seconds; a
  refused copy says so and stays.
- A chip can carry one of two marks, each with a legend in words that shows only when a chip has it, so color is never
  the only cue. Filled (`variant="tonal"`, the heading blue) is a recognised object the device tracks. Amber
  (`variant="outlined" color="warning"`) is a tracked object the running model doesn't recognise, and wins over filled.
  The amber objects also sit on the card in use outside its fold, under its facts and above its buttons, because
  they're the one thing here that means counts are missing and it shouldn't take an open fold to see them. The tracked
  list's title counts them ("(6, 2 not recognised)"). An other-model card's fold names what a switch would lose the
  same way.
- Frigate+ is its own section, between the model in use and the other models, because the key and the ways to get a
  Frigate+ model come before a list of models already on the device. Its heading is an h2 outside any panel, and its
  two paragraphs show for everyone. An admin gets two panels under them, "API key" and "Use a model by its ID", both
  closed when the page opens, on the page's background rather than Vuetify's `surface`, so the card in use stays the
  only tinted thing. The key's state is grey text beside the first title: "not set" or "set",
  with ", in use" while Frigate runs a Frigate+ model, and nothing until the secrets answer. A viewer gets the text
  and no panels. The section does not wait for `GET /models`, so it shows, and the key's form works, when the models
  can't load. The Status page's "Set the key" links to `/detection#frigate-plus`, which opens the key's panel and
  scrolls to the section, and its "Choose a model" to `/detection#frigate-plus-model`, which opens the ID panel the
  same way. The panels' content is rendered while closed (`eager`), so the page's height is known when the link
  scrolls. Each panel's title, a button, sits inside an h3 (`text-body-1`, like the Location page's panels), with its
  words ("API key", "Use a model by its ID") in `text-subtitle-1 font-weight-medium`, the size of `EnteredSecret`'s
  own h3 on the Device page. At `text-h6` they read as large as the section's h2. The key's form is the Device page's
  (`EnteredSecret.vue`) without its own heading and state line.
- The ID panel (`PlusModelById.vue`) is a short paragraph on where the ID is, one field, "Model ID", and one 44 px
  button, "Download and use". The field takes a pasted `plus://` address and surrounding spaces, and says "A model ID
  is 32 characters, each 0-9 or a-f." under itself for anything else, with the button off, so nothing wrong is sent.
  The confirmation says the download can take a few minutes and the restart about one. An ID of a model the device
  already has, with both its files, is confirmed as a Use ("Use <title>?", Use's own text and button), since the
  server takes the short path; the request is the same. The page's `working` flag also covers a running download, so
  Use, Upload a model, Download, and Delete are off meanwhile (the key's panel stays open to Save and Remove), and the
  panel shows an info alert, "Frigate is downloading the model. This can take a few minutes. You can leave this
  page.", under the button. The page asks `GET /models` every 3 seconds while the record says `downloading`, with no
  limit of its own, because the server ends the record; a download begun elsewhere opens the panel and is followed the
  same way. A `saved` record is a Use's restart: the page waits for Frigate as after a Use. A `refused` or `failed`
  one shows its message under the button, Frigate's own words included, also when it's found on opening the page.
- The admin's actions are buttons on each card, 44 px tall, in order of weight: Use (filled, not on the model in use),
  Download (outlined, any model whose model file is on the device), and Delete (red outline, when the API says it can
  be). "Upload a model" sits under the "Other models" heading, above the cards it adds to, visible with nothing to
  open. The device's default (the installer's model, or Frigate's built-in model on a device without a Coral) has its
  own Use when Frigate runs something else, which puts it back through `POST /models/default/use`; the defaults have
  no Delete. A Use that can't work is disabled, with the reason under it ("It's built for hailo8l, and this device
  detects with edgetpu.").
- "Upload a model" opens a dialog: one package, or a model file with or without its .json, sent the .json first. A
  model file sent alone opens a form for what Frigate needs to know about it, filled in with Frigate's documented
  example for a Coral or a Hailo-8L; only the labels are always the person's to type. A .json sent alone finishes a
  model file already on the device. The picker shows every file, because a Frigate+ model file has no extension and
  a phone's picker would hide it behind a filter; the device tells the kinds apart by name.
- Download saves a model with both its files as a package (`<name>.zip`), without asking. A model without a .json
  the device can read, and a default, downloads as its model file alone, under its own name, after a dialog that says
  so and that whoever uploads the file fills in what Frigate needs to know about it; for a default it also says to
  rename the file first, because a device keeps that name for its own copy. That dialog's button is primary, not the
  error colour, since a download changes nothing.
- Use and Delete ask first. Use says Frigate restarts and that traffic isn't counted meanwhile; after the device
  accepts, "Frigate is restarting." shows under the model, and the page asks again every 3 seconds until Frigate
  answers with the model ("Frigate runs My model."), or, after 90 seconds, points to the Status page. Each result
  shows where its action was: on the model's card (it moves to "Model in use" with the card when Frigate runs it),
  or, for a deleted model, above the other models' cards. An API refusal shows its message there, Frigate's
  own words included.

#### What changed on 2026-11-13

The running model's lists lived in a section of their own at the top, apart from the card for the same model, so
"what is this device running" was answered in two places, and the Frigate+ key sat after the long list of other
models. The page now keeps the running model in one place:

- The two label lists, the sentence about them, and the "different list" line moved from the top section into the card
  in use's fold. The amber "not recognised" chips moved onto the card, outside the fold. The top section is now the
  detector, the running model, and Frigate's alerts.
- The card in use is always there, so the lists show when the running model has no entry or can't be read.
- Frigate+ moved above the other models and lost its panel around the text. Its heading and two paragraphs are
  plain, and the key is the one panel, "API key".

The two closed label panels, the three-panel layout, and the placement of Frigate+ last, described in the notes below,
are the layout before this change.

#### What the screenshot review changed

The page was checked in fake mode at 375 px and 1366 px wide, as an admin and as a viewer, and through the
`#frigate-plus` link.

- At 375 px a file line broke between "SHA-256" and its hash. The two now stay together.

After the page was reshaped into blocks and panels, it was checked again the same way, and at 360 px for the
narrowest phones:

- Vuetify gives panels the `surface` color, so the closed panels were as tinted as the block in use, which then
  didn't stand out. The panels take the page's background now.
- The key's state sat against its name ("Frigate+ API keyNot set"). Vuetify 3.13 has no column-gap class, so a
  scoped rule sets the gap.
- Inside the panel, a Frigate+ model's 32-character file name filled a block's line at 360 and 375 px, and its comma
  started the next line. Narrower panel padding only moved the break, so the file name may now break anywhere.

After the page was reshaped into four sections, it was checked again at 375 px and 1366 px, as an admin and as a viewer,
through the `#frigate-plus` link, and through a Use and a Delete:

- The fold's title text touched the edge of its hover and focus band, because the title had no side padding to keep it
  aligned with the card's text. The fold now reaches 8 px past that text on each side, and the title and content pad
  it back.
- A closed card looked bottom-heavy, with the card's padding under the title's own. The fold takes back 8 px of it.
- On a Coral unit running the installer's model, Frigate's list had 91 entries, 74 of them `unknown`, so the top list
  read "(91)" over rows of `unknown` chips while the card said 17. The API now leaves `unknown` out of every list.
- Looked at and kept: at 375 px each list title in the fold wraps and its Copy sits on its own row. Nothing overlaps,
  and Copy sat on its own row inside the old panels too.
- The panel titles ("API key", and "Use a model by its ID" after it) were at `text-h6`, as large as the "Frigate+" h2
  above them, and had no heading around them. Each now sits in an h3 at the size of the Device page's key titles.

#### Defaults rejected

- A data table of the models: its columns don't fit 375 px, and most cells are empty for the installer's model.
- `v-card` per model: a Vuetify card reads as something to open. The cards here are a border and, for the one in use,
  the surface tint; the maintainer asked for the border after the first build, so that each model reads as one choice.
- A strict accordion (one panel open at a time): comparing the two label lists needs both open.
- "Expand for …" as a panel title: the chevron says that; the title names and counts what's inside.
- The full hash on the page: 64 characters wrap into a block that hides the rest of the line.
- A color or icon per object: the labels are Frigate's words, and copying them is the job. Color on a chip says only
  whether it's tracked or missing.
- One accordion for all the other models: it hid Upload and put a fold inside a fold.

### Location

For admins only, because the places hold exact coordinates. The page answers "where does the database think this
unit is, and how precisely", and lists the places the unit has been or will go. Adding, deploying, correcting, and
importing places open dialogs from this page, so they move nothing on it.

```text
+----------------------------------+
| Location                    (h5) |
| (!) Node-RED hasn't answered yet |  only then
| +------------------------------+ |
| | Front of the school    (h4)  | |
| | In use                       | |
| | 34b17422-si                  | |
| | Stored in the database       | |
| | 45.52, -122.69               | |
| | Exact location               | |
| | 45.52252, -122.69120         | |
| | Sharing      Not sharing     | |
| | Facing, picam_h265           | |
| | NE (40°)                     | |
| | (!) This place has mounting  | |  only while values from last
| |     values from the last ... | |  time wait to be confirmed
| |     [Mounting]               | |
| +------------------------------+ |
| Places                      (h6) |
| [Add a place] [Import places]    |
| +------------------------------+ |
| | Front of the school (In use) | |  opened
| | 34b17422-si                  | |
| | 45.52, -122.69               | |
| | First used    Last used      | |
| | No events recorded at this   | |
| | place.                       | |
| | Deployments (4)              | |
| | | Deployed Nov 7, 10:15 PM,  | |  newest first; the running one
| | | running now                | |  has a blue left border
| | | picam_h265                 | |
| | | Facing NE (40°) · 7.0 ft up| |  what is recorded, in the
| | | · tilted 15°  Mounting     | |  Mounting page's unit
| | |   TM_RADAR_SERIAL_PORT_00  | |  indented under its camera
| | |   No heading set  Mounting | |
| | | Deployed Nov 2, ... to ... | |  grey left border
| | | picam_h265                 | |
| | | Facing N (0°)              | |
| | |   Correct heading          | |  an ended one
| | [Mounting] [Correct location]| |  by status, see below
| +------------------------------+ |
| | No description (Used)      v | |
| +------------------------------+ |
+----------------------------------+
```

- The place in use is the page's one card, the device card's `StatusCard`, because it's the one object the page is
  about. It shows both the coordinates the database stores and the exact ones, labelled "Stored in the database" and
  "Exact location", so an admin sees what the rounding does to their point.
- "Exact locations" is the page's last section, below the places: one paragraph and one button, "Export exact
  locations", outlined, primary, and large. It asks first, in a `ConfirmDialog` whose confirm button is the primary
  colour, not the error colour, because nothing is destroyed, only handed out. The export comes from `GET
  /surveys/export` and is saved with `saveBlob`, as the Detection page's downloads are. The place in use's "Sharing"
  line says "Not sharing", "Data, with no location", "Data, with an approximate location", or "Data and the exact
  location". The deploy review's line says what the server receives, from `state.sharing`: "Traffic Monitor's server
  receives: no location" (or "Your server receives: …" for an own server), "an approximate location, 0.42 mi (680 m)
  across", or "the exact location", and "Not sharing" with the upload off. The width is the place being deployed's own
  (`place.areas`, said by `areaWords` in the unit the Mounting page remembers); a place with no location says "an
  approximate location" alone. The line has space above and below it (`my-4`), because it sits between the stored
  coordinates and the box for reference pictures.
- The download of the database used to have a button here. It moved to the Sharing page's Download your data card, which
  now asks which location the copy carries (`POST /sharing/download`, one route for all three kinds), and the Location
  page no longer starts a database download. The card's design notes, in the Sharing section below, describe the
  question and why the control stays off after a start. This page's "Exact locations" paragraph ends in a
  `router-link` to `/sharing` (text-primary, as the Device page links to Sharing).
- The Precision setting is gone (map-area PR 1): the database stores each place's location rounded to two places, about
  1 km, or nothing, so there is no choice to make, the stored location shows to two places everywhere ("45.50", not
  "45.5"), and the "Exact locations" paragraph says what the database stores.
- Each place is a bordered panel, as on the Detection page: its title says the description, the status chip, the id
  in the secondary color, and the stored coordinates, so a closed list still says what each place is. The chip is in
  the heading blue only for the place in use. The panels open independently, and opening one asks for its events
  and deployments once.
- The deployments are a list, not a table: a sensor name such as `TM_RADAR_SERIAL_PORT_00` and two dates don't fit
  four columns at 375 px, and each deployment has a button. Its line says what is recorded: "Facing NE (40°) · 7.0 ft
  up · tilted 15°", in the unit the Mounting page last used (`savedUnit`), and only the parts that are set.
- The list is grouped by the deploy each row came from, newest first, so a place with four deployments reads as two
  deploys of a camera and its radar, and the current one is on top on a phone. Rows that start within a second of a
  group's first row are one deploy: this version's engine starts every row of a config load at the same instant, and
  released versions' rows, which imported places hold, can be a millisecond or so apart. The group's heading holds the
  start, the latest end, or "running now" (so the border's color isn't the only signal), and names a day once when it
  started and ended on the same one. A row shows its own end only when the heading doesn't say it. Cameras come first, and a
  radar deployed with a camera is indented under it. That's order, not pairing: on a device with two cameras the
  radars sit under the last one, since the API doesn't send `camera_radar`.
- The main button is named by the place's status (`deployWords`): "Deploy here" for a planned place and "Re-deploy
  here" for a used one. The review's title and its dialog's name use the same words, and its button reads "Deploy" or
  "Re-deploy". The place in use isn't deployed to: its main button is "Mounting", a link to the Mounting page, where
  its headings and mounting change.
- While any sensor of the place in use has values from last time (`previous` in `GET /surveys/{id}/mounting`), the
  card ends with a tonal warning, "This place has mounting values from the last time the unit was here. They aren't
  recorded until you confirm them.", and a Mounting button. It goes once each such sensor is saved there. It sits in
  the card, because it is about the place in use. A mounting the page can't read shows nothing here; the Mounting page
  says why. Each load of the page asks again, keeps the last answer until the new one arrives (so the warning and the
  running rows' buttons don't flicker), and drops an answer that isn't the newest request's (after a deploy, the old
  place's refusal can arrive last).
- Delete asks first and says what goes. For a used place: its exact location is deleted, and the database keeps the
  rounded one stored with each record. The place in use has no Delete.
- When Node-RED hasn't answered the first reconcile, or `config.yml` can't be read, a warning at the top says so, and
  for a bad file points to the Location check on the Status page. When Node-RED doesn't answer the usage counts, the
  panels leave out "First used" and "Last used" rather than saying a used place was never used.
- `formatStored` pads the API's stored values to two places ("45.00", not "45"); the values are already rounded, so
  padding changes no digit. Nothing on the page rounds a coordinate.
- A panel's facts, events, and deployments are `PlaceDetails.vue`; the page keeps the buttons, because they open the
  page's dialogs.

#### Adding a place, and the deploy review

```text
+----------------------------------+   +----------------------------------+
| Add a place                      |   | Deploy here                      |
| [Description                   ] |   | Corner by the park               |
|  Private: it never leaves the    |   | 0f0e0d0c-si                      |
|  device                          |   |                                  |
| [Coordinates                   ] |   | picam_h265                       |
|  Paste latitude, longitude ...   |   | New deployment starts      (blue)|
|  (under 4 decimals: a warning)   |   | Was N (0°), now [NE  v]          |
| [Pick on a map]                  |   | TM_RADAR_SERIAL_PORT_00          |
| [Use this phone's location]      |   | New deployment starts            |
|  (HTTPS only; else one sentence) |   | Was not set, now [Not set v]     |
| Which way each sensor faces here |   |                                  |
| [Facing, picam_h265          v]  |   | Stored in the database:          |
| [Facing, TM_RADAR_SERIAL_...  v] |   | 45.0, -122.0                     |
|                  [Cancel] [Save] |   | Not sharing                      |
+----------------------------------+   | Counts from now on attach to the |
                                       | new deployment.                  |
                                       |               [Cancel] [Deploy]  |
                                       +----------------------------------+
```

- The form (`PlaceForm.vue`) is a dialog with a `v-model` for whether it's open, as `ConfirmDialog` is, and starts
  over each time it opens. "Edit" on a planned place opens it with the place's values; a used place has "Correct
  location" instead.
- The coordinates are one field, because a maps app copies "latitude, longitude" as one string. `parsePair` checks
  it as it's typed: a decimal comma, the wrong order (which puts the longitude out of the latitude's range), or
  anything else that isn't a pair shows "Enter latitude, longitude with a dot as the decimal mark" and disables Save.
  A blank field saves a place with no location. The backend still quantises what's sent to five places.
- "Use this phone's location" shows only on a secure page, because browsers refuse the location to any other; on
  plain HTTP one sentence says so instead. It asks for the precise reading and writes it into the field at five
  decimal places, where the admin can still see and change it before saving. A refusal shows the browser's own
  reason.
- Each sensor's heading starts at the place's own, else at the sensor's heading in `config.yml` now, in the form and
  the review alike (`startingHeadings`). A new place starting at "Not set" would have saved a blank heading that the
  review then offered as the place's choice.
- A sensor's heading is whole degrees, 0 to 359, clockwise from north; a compass point is only a way to pick one and
  to read one, and nothing stores a point. `HeadingPick.vue` is the one eight-point pick, used by the place form, the
  review, and the correction, so the three can't drift apart. Choosing a point gives its centre (N is 0, NE 45, and
  so on). It lists a heading that isn't a centre first, titled by `facing` ("NE (40°)"), so a heading set elsewhere
  (the CSV, a later page, a file someone edited) is shown as it is, and opening the pick and leaving it never rounds
  it to a point; the Correct button stays off until the heading differs from the deployment's. The pick remembers
  the last such heading it was given while it is mounted, so after a tap on a point the measured one is still listed
  and can be chosen again (in the review, the row goes back to "Unchanged"). Because of that memory, the place form
  keys each pick by the place and the correction keys its pick by the deployment: both dialogs stay mounted and are
  reused, and an unkeyed pick would offer one place's heading for another. The review needs no key, since the page
  mounts a new one each time it opens. The card, the
  deployment lines, the review's "Was ...", and the import's preview all read a heading with `facing`: "NE (40°)",
  or "Not set" (the deployment line says "No heading set"). `heading.ts` repeats the backend's compass rule
  (`coordinates.py`), because the UI needs it to title a pick; a test holds it to the same table.
- The review (`DeployReview.vue`) is the one step on the page that changes what's recorded, so it says the
  consequences in words, one sensor at a time: "New deployment starts" (in the heading blue), the
  heading it had (in words, "Was NE (40°)"), and a pick for the one to deploy with. Moving to another place starts a new deployment for every
  sensor, as the deployment engine does. Then what the database will store for the place, rounded by the API, what's
  shared, and that counts from now on attach to the new deployment (only when one starts).
- The place in use has no review: a turn, like any other change of how the unit is mounted, is recorded on the
  Mounting page, which asks the API whether it was a move.
- Deploy sends every enabled sensor's heading, so what's recorded is what the review showed. While the API waits for
  Node-RED, the dialog says "Waiting for Node-RED to reload the settings", Cancel is disabled, and a click beside the
  dialog doesn't close it (`persistent`), so the answer isn't lost. The review then gives way to the result: the new
  deployment ids, each with Copy, or, when Node-RED hasn't reloaded the settings, a warning that the settings are
  saved and not to deploy again; Deploy is gone by then, so it can't be pressed twice. The list and any open panels
  load again behind the dialog. Under the result is the next step, with a Mounting button: "Next, record how the unit
  is mounted.", or, when the deploy's answer lists `previous` sensors, "This place has mounting values from the last
  time the unit was here. They aren't recorded until you confirm them." (the words await the maintainer's read). A
  move records none of the four mounting values, so the Mounting page is what comes after every deploy.
- A connection that drops while the API waits doesn't get the app's usual "try again": `config.yml` may be written
  by then. The review says the settings may already be saved and to check the place before deploying again, Deploy
  is gone, and the page loads the places, which show whether the deploy happened.
- When the API refuses a save or a deploy because something changed since the page loaded (409), the dialog shows
  its message and the page loads the places again behind it.
- While the public map is on, the review has a block set apart, "On the public map", after what is shared: the place's
  `PlaceMapChoice` with the API's start (`map_start`), disabled while it deploys, as the review's other controls are.
  Deploy sends its value as `map`; with the map off there is no
  block and no `map`. A deploy refused as `map_off` (409) or as a choice finer than the server receives (422 on `map`)
  shows the API's message and says to close the review and open it again.
- While the public map is on, a used place's and the place in use's panel says how it shows there ("Public map: its
  street block", "an approximate location, 0.42 mi (680 m) across", or "not shown", which is also what a place nobody
  chose for reads; a place chosen to show that the list leaves out says "chosen, but not listed" with the reason in a
  line under it) and has a **Public map** button after Time zone. It opens `PlaceMapDialog.vue`: the control for a place
  with its choices open, starting at the place's display (No location for a place with none), Save and Cancel. The
  control is disabled while Save sends it. Save is always on, as in the Time zone dialog; the API writes nothing for a
  choice the place already has. A listed place changing between an area and its street block is asked first in a
  ConfirmDialog ("Change how it shows?", "Change it"); a size change, turning a place off, and showing a place the list
  leaves out ask nothing. Vuetify returns no focus from a dialog opened without an activator, so the dialog puts it back
  on Save when the question closes. A refusal shows the API's message in the dialog, and any 409, a 422 (a choice finer
  than the server receives, which means the server's choice changed elsewhere), or a server failure also asks the page
  to load again, so the open dialog greys what the new limit takes away; a 409 `map_off` closes the dialog, because the
  map is off, and the page shows the message beside the place (the dialog's `refused` event). A saved choice loads the
  page's places again, as a time zone does: the save's answer carries no usage facts, and the other places' starts and
  the map's counts follow the change. No button or line shows for a planned place (its choice is made when it is
  deployed) or while the map is off.
- The deploy dialog keeps showing its review while it fades out, rather than emptying first, and each opening starts
  a fresh review. Both dialogs are named by their title for screen readers.

#### Picking the point on a map

`MapPickButton.vue` sits under the coordinates field of the place form and of "Correct location". It opens
`MapPicker.vue`, a dialog around `PinMap.vue`, which is the only file that imports the map library (MapLibre GL).

- The first requests outside the device. Until an admin presses "Pick on a map" the page asks nothing of any other
  host. After that the phone's browser, not the device, asks the host of `map.style_url` for the style, tiles, fonts,
  and sprites of the area on screen. That is allowed because an admin asked for it with a button that says what it
  is, and the exact point is never sent: a tap only reads the map and then fills a field. What the host learns is the
  area on screen, never the point: the tiles that cover the view. Its vector tiles stop at zoom 14, so even the
  closest view asks for squares about 1.7 km on a side (at 45.5° N). The picker names the host and says the device
  sends it nothing; it doesn't state the tile size. Every request is made with no referrer (`transformRequest`), and
  the page's referrer policy (`index.html`, `same-origin`) does the same for the links in the map's corner, the
  attribution, which open their sites with no Referer; the device's own requests keep theirs, which the CSRF check
  falls back on. The control app's backend makes no request. The map's address comes from the API
  (`PlacesState.map`), never from the UI's code; an address that isn't `https://` is off, and with none there is no
  button.
- The hotspot has no internet, so on it the button gives way to one sentence that says so and says to type or paste
  the coordinates, or to come back once the device is on Wi-Fi. The page knows it is on the hotspot from
  `GET /setup/status`.
- The picker opens at the point already in the field (zoom 17), else at the place in use (zoom 14), else over the
  device's region (zoom 3), else on the whole world. A tap places the pin and the marker, which takes the theme's
  `primary`, can be dragged to the exact spot. A tap on the marker itself isn't a tap on the map: MapLibre would
  deliver it to the map's click as well and move the pin a little. North stays up and the map stays flat, for the
  mouse, a touch, and the keyboard alike; nothing here uses a bearing or a tilt. A double click or double tap doesn't
  zoom (`doubleClickZoom: false`), because each tap of it would place the pin too; pinch, the wheel, and the buttons
  zoom.
- The region is for a place with nothing to start from, so the map doesn't open on the whole world. The backend works
  it out from the device's own files (`modules/location/region.py`, `MapSources.region`): the city of the time zone,
  from the Pi's own time-zone data, rounded to two places, and null with no map. The data is two tzdata tables:
  `zone1970.tab` answers first, and a zone it doesn't list (it merged many names away, such as `Europe/Amsterdam`) is
  looked up in `zone.tab` beside it. Legacy aliases such as `US/Pacific` give none. The region is used only when the
  Wi-Fi country is set and is one of the countries the zone's row lists. The installer sets the zone only with `-z`, and
  a unit's zone is the imager's or the image's unless changed. It sets the Wi-Fi country (`US` when the device has
  none), so a unit whose zone is a US one passes the check and opens over that zone's city until the zone is set on the
  Date and time page; the check keeps a zone from sending the map to a country the Wi-Fi isn't set for. Rejected:
  looking up the device's internet address, and time-zone boundary data. Both come from outside the device, and the
  maintainer ruled out any outside request for this. The region isn't private: it is a time zone's city, `GET /surveys`
  is admin-only, and the map's host learns little more at this zoom than the phone's internet address tells it. The zoom
  is 3, a wide view around the city, about the size of a time zone. A time zone's city often sits at the zone's edge
  (Los Angeles at the south end of the Pacific zone), so the view has to be wide to show much of the zone around the
  city. Zoom 5 showed only the south of California and zoom 4 only California and part of its neighbours; a fake-mode
  review at 375 and 1280 px found zoom 3 holds the whole Pacific zone on a phone and, on a wide screen, runs from
  Portland to Mexico. Going further out or in is one constant (`REGION_ZOOM` in `PinMap.vue`) and its test. Fake mode is
  in the Pacific zone with Wi-Fi country US, so it shows this.
- "Use this point" writes the field at five decimal places, as the device keeps an exact location, and the admin can
  still change it before saving. It waits for the map itself to set the pin (a tap or a drag) and is off while the
  map has failed, so the field's own point is never written back as a pick. Typed coordinates with fewer than four
  decimal places get one warning line in the warning color under the field, with the size they will be rounded to; it
  never blocks Save, because a rough location is a choice, not a mistake. `saved` and `corrected` say whether the map
  set the coordinates last.
- The picker is full-screen on a phone (below `sm`) and 720 px wide above. Like the other Location dialogs it is
  `persistent`, so a drag that ends outside the map can't close it; Cancel is the way out.
- A map that can't load says so, in place of the map, with "Try again", which starts the map afresh. Any `error`
  before the map's `load`, or no `load` in 10 seconds, counts as a failure, by design (a map that half-loads is of no
  use for placing a pin), so one missing tile on a flaky connection can show the failure message. The map stays
  mounted while the dialog fades out and goes at after-leave, so the dialog's body doesn't collapse. A browser that
  can't make the map at all (no WebGL2) and a map file that can't be fetched get the same message. A page loaded
  before an upgrade needs a reload: its map file is gone, so the picker says the map failed, and Try again asks for
  the file again (`MapPicker.vue` imports it by hand, since `defineAsyncComponent` keeps a failed load).
- The map library, its stylesheet, and its worker are a chunk of their own, loaded the first time the picker opens
  (a dynamic `import()` in `MapPicker.vue`), so the page's first download doesn't grow by them. The worker is a
  separate `.mjs` file, which nginx serves as JavaScript (`mime.types` has no `mjs`). The entry chunk grew by about
  6.6 kB (2 kB gzipped), from `MapPickButton.vue`, `MapPicker.vue`, the coordinate helpers, and the two forms'
  changes, because `LocationPage` imports them directly; `PinMap.vue` is in the lazy chunk, and none of the entry's
  growth is library code.

#### Corrections, and importing places

- A correction is for a value entered wrong, never for a move, and both dialogs (`CorrectDialog.vue`) open by saying
  so: "Use this only if the location was entered wrong. Every record from this place will say it was at the new
  point. If the unit moved, deploy it to the place it moved to instead." The heading's says the same of its deployment
  and points to the Mounting page of the place in use for a turn, and both end with
  "Copies and uploads that already left the device keep the old values." The button reads "Correct", not "Save".
- "Correct location" shows only for a used place or the place in use that has a point: a correction needs one, and
  a place with none is planned anew. The field starts at the exact point and can't be left blank. A new point more
  than about 1 km from the old one (`distanceKm`) gets a second confirmation, with a red button, that gives the
  distance and says to deploy instead. The same point again is allowed, because correcting again is how a correction
  whose stored rows weren't re-rounded (502) is finished; the same heading isn't, because there's nothing to finish.
- "Correct heading" is a text button on the "Facing" line of a deployment that has ended, so a long list stays compact
  on a phone. A running deployment at the place in use has "Mounting" there instead, a link to the Mounting page: what
  runs is changed there, where the API decides whether it is a correction or a move. A running deployment whose sensor
  has no section on that page (a sensor disabled in `config.yml` since its deployment started keeps its open row, and
  the page lists enabled sensors only) keeps "Correct heading", so its heading can still be fixed; the Location page
  passes `PlaceDetails` the sensors it read from `GET /surveys/{id}/mounting`, and while that is unknown it offers
  Mounting.
- The import is preview, then import. Preview sends the text as a dry run and lists the places the API read, by
  line, with the lines it couldn't read in an error above them. Import sends the same text again and is enabled only
  when the preview found places and no errors; any change to the text forgets the preview. The API creates every
  place or none. A file is read into the same box as pasted text, so what's previewed is always on screen, and
  64 KiB, the API's limit, is checked before anything is sent. The dialog is `scrollable`, so a long preview scrolls
  under the title and the buttons stay in view, and `persistent`, so a click beside it can't hide the result.

#### A place's time zone

The device stores times in UTC, so anyone who counts a place's data by local hour needs the place's time zone. Almost
every place is in the same time zone as the unit's clock, so that is what a place gets unless someone says otherwise,
and choosing another takes a tick first, so it isn't changed by accident. The time zone belongs to the place, not to
the unit: the Location page never sets the device's clock, and the Date and time page never sets a place's time zone.
The page only says when the two differ. (Not to be confused with Frigate's zones, the areas drawn on a camera's
picture, which this page doesn't touch.)

```text
+----------------------------------+   +----------------------------------+
| Add a place                      |   | Add a place                      |
| ...                              |   | ...                              |
| [Pick on a map]                  |   | [Pick on a map]                  |
| Time zone                        |   | Time zone                        |
| America/Los_Angeles, the same as |   | [x] This place is in a different |
| the unit's clock                 |   |     time zone                    |
| [ ] This place is in a different |   | [Time zone  America/New_York  v] |
|     time zone                    |   |  Recorded with this place's data,|
|  Recorded with this place's data,|   |  also when no location is stored.|
|  also when no location is stored.|   | Which way each sensor faces here |
| Which way each sensor faces here |   | ...                              |
| ...                              |   +----------------------------------+
+----------------------------------+     ticked: the list opens
  also Edit, the deploy review (after
  the sensors, before "Stored in the
  database"), and the Time zone dialog

  A panel, the place in use:
| First used    Last used   Time zone        |
| 3 days ago    In use now  America/New_York |
| The unit's clock is set to                 |  only when the two differ
| America/Los_Angeles. Change it on Date and |  "Date and time" links to /time
| time.                                      |
| ...                                        |
| [Mounting] [Correct location] [Time zone]  |
```

- One control, `TimeZonePick.vue`, wherever a place's time zone is set: Add a place, Edit, the deploy review, and
  the Time zone dialog, so the four can't drift apart. It says the time zone in words and has one box, "This place is
  in a different time zone".
  - Unticked, the place gets the clock's time zone (`clock_timezone` in `GET /surveys`), and the line names it: "the
    same as the unit's clock". The name is saved with the place, not a "follow the clock" marker, because the clock
    can be changed later and the place's records must keep the time zone they were made in.
  - Ticked, the list opens under the box, starting at the same time zone. Unticking puts the clock's back.
  - The box starts ticked when the place already has a time zone other than the clock's, so Edit shows it as it is.
  - When the clock's time zone is unknown (null, or an empty name, which the page reads as unknown), there is no line
    and no box: the list shows at once, empty unless the place has a time zone.
  - The hint, "Recorded with this place's data, also when no location is stored.", always shows, because an admin who
    chose No location stored wouldn't expect anything about the place to be kept.
- The list is the Date and time page's picker: a `v-autocomplete` over `GET /time/timezones`, outlined, labelled
  "Time zone", with its text selected on focus, so typing "Berlin" replaces the time zone (that page's screenshot
  review found the caret landing mid-name). The page asks for the list once, when it opens, and passes it to every
  control. When it can't be loaded, the box still works, since the clock's time zone needs no list; ticked, the field
  shows the error in place of the hint and is disabled, and the form still saves everything else. Emptying its text
  changes nothing: Vuetify clears a single list's model when its text is emptied, so the control ignores the empty
  value, keeps the last name, and shows it again when the list loses focus. That is what keeps the page from clearing a
  time zone. The place form also leaves `timezone` out of its body when there is none (the clock's is unknown and none
  was picked), so an edit keeps the stored one and a new place has none, and the review sends no time zone it doesn't
  have.
- The browser's time zone isn't used. The unit's clock is set for where the unit is, and a place planned from a desk
  in another time zone would get the desk's.
- The review saves a changed time zone with its own request (`PUT /surveys/{id}/timezone`) before it deploys, and
  deploys only once that is answered. A refusal shows beside the buttons and deploys nothing. The deploy then writes
  the place's time zone into the settings with its id, so the new deployments carry it from their start. An unchanged
  time zone sends no request. A planned place with none (from an import with the column blank, or from before this
  version) gets the clock's at its review. For a used place, a line under the control says "Changing it corrects this
  place's stored deployments." while the choice differs from the saved one (a place with none counts as differing),
  because the same save rewrites that place's stored rows, which the planned place's doesn't; it is gone once the review
  has saved the choice. It doesn't say "It starts no new deployment", which would be untrue in a review that starts
  them. The review asks the page to load the places again (`stale`) when the request failed in any way, and when the
  deploy then failed after a request this review sent, so the page doesn't keep showing the old time zone beside a
  store that has the new one; a 409 asks once.
- Each used place and the place in use show "Time zone" on their panel, with "Not set" for none, beside First used
  and Last used. It shows also when Node-RED didn't answer, because the time zone comes from the control app. Their
  "Time zone" button, after Correct location, opens the dialog, which has the same control: for a place with none,
  Save sets the clock's. A planned place has neither, because Edit shows its time zone. The dialog's sentence says what
  a change does to the records, as the corrections' do, but its button reads Save, not Correct: setting a time zone for
  the first time isn't correcting a mistake. A 409 or a 5xx makes the page load the places again, because after a 502
  the time zone is saved though its rows weren't updated.
  Save is never disabled for an unchanged time zone, so a save that failed halfway can be finished, as Correct location
  allows the same point again; it waits only when there is no time zone to send (no clock time zone, none chosen),
  because the page never sends null.
- Two lines, in normal text and only on the place in use, because neither is an error:
  - With no time zone (a place from before this version): "This place has no time zone. Set one so its data can be
    read in local time."
  - When its time zone and the clock's differ: "The unit's clock is set to `<time zone>`. Change it on Date and
    time.", with "Date and time" a link to `/time`. The line points to that page instead of offering to set the clock
    here, because changing the clock's time zone restarts Frigate, Node-RED, and nginx. It shows nothing when the
    clock's time zone is unknown, or when the place has none (the first line says that). Two names for one time zone
    (such as `Asia/Calcutta` and `Asia/Kolkata`) read as different; that is rare, and the line only informs.
- Rejected: the list always open (most places never need it, and an open list invites a stray tap); starting from the
  browser's time zone (above); a list grouped by region or by UTC offset (the Date and time page's flat list is the one
  admins know, and typing a city finds it).

#### The heading dial

`HeadingDial.vue` is how the Mounting page sets which way a sensor faces: a ring to tap or drag, the eight compass
points as buttons around it, and a number field for an exact heading. It is a plain input (`heading`, `label`,
`disabled`; it emits `update:heading`) and sends nothing to the API. `HeadingPick` stays the pick for the place form,
the review, and the correction.

```text
+----------------------------------+
| Heading                          |  the label
|(NW)          (N)          (NE)   |  44 px round buttons
|       .-------+-------.          |
|      /            /    \         |  needle in the primary color
|(W)  +         o         +  (E)   |  ring 200 px, a tick at each point
|      \                 /         |
|       '-------+-------'          |
|(SW)          (S)          (SE)   |
| 52°, north-east.                 |  facingWords
| [Degrees from north 52][Clear](?)|  the help button ends the row
|  Enter a whole number from 0 to  |  only for a number outside 0 to 359
|  359.                            |
| North is up on a map. A phone's  |  secondary text, after (?) is
| compass shows magnetic north ... |  pressed
+----------------------------------+
```

At 1280 px the dial stays on the left at the same size, and the words, the field, Clear, its help button, and the
help's paragraph sit in a column beside it (`v-row` with `v-col cols="12" sm="auto"` and `v-col cols="12" sm`); below
600 px they stack under it.

- The dial is 288 px square at every width, which leaves room for a card's padding inside a phone's 343 px: three
  rows of Vuetify utilities (`d-inline-flex flex-column`, each row `d-flex justify-space-between align-center`). The
  middle row is W, a 200 px SVG, E; the top and bottom rows stretch to the same width, so N and S sit over the
  centre and each corner point sits exactly on its 45° line. No CSS positions anything. Drawing the points inside the
  SVG was rejected: SVG has no buttons, and a `<g role="button">` would have to rebuild focus, Enter, and Space by hand.
- The points are real `v-btn`s, round and 44 px (`icon :size="44"`, the text "NE" as their content), outlined in the
  body text color. The one whose centre is the heading is filled `primary` with `aria-pressed="true"`; at 52° none
  is filled, because pressing NE would change 52 to 45. Each is named "NE, north-east, 45°", which keeps the visible
  letters in the name for voice control. Tab goes through them in reading order (NW, N, NE, W, E, SW, S, SE), then the
  field, then Clear.
- The SVG (`width`, `height`, and `viewBox` attributes) holds the ring (`secondary`, on a `surface` face), a tick at
  each of the eight points, the hub, and the needle in `primary`. Its colors come from Vuetify's `text-*` classes and
  `currentColor`, so a device's own colors follow. It is `aria-hidden`, since the words and the buttons say all of it.
- A press on the ring sets the heading there, and a drag follows the finger: `pointerdown` takes pointer capture, so
  the drag keeps going when it leaves the ring, and `pointermove` sets it until `pointerup`, `pointercancel`, or
  `lostpointercapture` (a hidden tab, say), so a drag that lost its pointer never follows a later hover.
  `angleAt` turns the point into whole degrees clockwise with up as 0 (right 90, down 180, left 270), and 359.5
  rounds to 0, so a drag across the top goes 358, 359, 0, 1 without a jump. A press on the hub (within 12 px of the
  centre) changes nothing, because the angle there is noise. `touch-action: none` on the SVG only, so a drag on
  the ring turns the needle instead of scrolling the page; a swipe anywhere else still scrolls.
- The words under the dial are `facingWords`: "52°, north-east.", or "Not set." A `d-sr-only` live region says the
  same after a point, Clear, a tap, or the end of a drag, never at each step of a drag, and not while typing,
  because the field reads out its own value; leaving the field says the heading it set, so the region never holds an
  older one.
- The field is a `v-text-field` with `inputmode="numeric"`, the label "Degrees from north", and at most 12 rem wide
  (its `max-width` prop). The text is sent whenever it is a whole number from 0 to 359, key by key, so the needle
  follows the typing. Anything else ("52.5", "-1") is not sent and the field says "Enter a whole number from 0 to
  359." Typing "400" sends 4, then 40, and refuses the third key: the heading is 40 while the field shows "400" and
  the message. An empty field changes nothing and says nothing: it is the moment between deleting a number and typing
  the next, and only Clear clears the heading (the maintainer chose this on review). Leaving the field puts it back
  in step with the heading ("400" becomes 40, "05" becomes 5, an empty box shows the heading again) and clears the
  message. When the heading changes by a point, a tap, or Clear, the field shows it (empty for Clear) and any
  message goes.
- Clear is an outlined button beside the field, 56 px tall to line up with it, and off while there is no heading,
  since there is nothing to clear (it was **Not set**, filled while there was no heading, until the bench of
  2026-12-02; see "What the bench changed, 2026-12-02"). With no heading the needle is gone, the hub stays, and the
  field is empty.
- The help is behind a help button at the end of the field's row (`FieldHelp.vue`, see "The help buttons and the rows
  that fold"), named "Help: Which way it faces (heading)" from the dial's own label. Pressed, it shows a line under
  the row in the secondary color: "North is up on a map. A phone's compass shows magnetic north unless it is set to
  true north. If you only know the compass point, tap it." The field keeps `aria-describedby` on that line, which
  stays in the page while it is hidden, so a screen reader still reads it.
- The label is a `text-body-1` line above the dial, and the whole dial is a `role="group"` named by it, so a screen
  reader says which sensor's heading a button belongs to.
- It emits `invalid` while the field holds text that isn't sent (its message is showing) and again when the message
  goes. A dial that goes away with the message showing (its radar now follows its camera) says false first. The page
  turns Save off while any dial says true, and marks a folded heading row, since the text sits in the dial and the page
  can't see it. Leaving the field puts its text back in step with the heading and so ends the message, which is why a
  folded row's mark mostly shows only while the field keeps the focus.
- Disabled: the buttons and the field are Vuetify's disabled ones, the SVG is drawn at Vuetify's disabled opacity
  (its `opacity` attribute, 0.38) and ignores the pointer, and `touch-action` is left off, so the page scrolls over
  it. The words stay at full strength, since the heading is still a fact.

The dial was checked in a scratch mount at 375 px and 1280 px wide: a measured heading (52), a point's centre (45),
Not set, disabled, a number outside 0 to 359, a drag that went off the ring, and a point pressed from the keyboard.

- The field had a "°" suffix, which Vuetify puts at the far end of the box, so it read as a stray mark, away from the
  number. It's gone: the label says degrees, and the words above say "52°".
- The button beside the field (44 px) sat higher than the field (56 px). It's 56 px tall now, so the two line up.
- Looked at and kept: at 375 px the dial leaves about 55 px free on its right, and the field's message wraps onto two
  lines under the 12 rem field.
- Looked at and kept: a pressed point that also has keyboard focus is a shade darker, from Vuetify's focus overlay, as
  every filled button is; the focus ring around it is what shows the focus.

Defaults rejected for the dial:

- A slider (`v-slider`) from 0 to 359: it puts north at both ends, so a turn from 350 to 10 crosses the whole bar.
- The eight-point `v-select` alone, as `HeadingPick`: a heading measured with a phone (52) can't be entered.
- `v-number-input`: it quietly clamps 400 to 359 when the field loses focus, and its plus and minus buttons repeat
  what the points and the ring do.
- Dragging the needle's tip only: a small target on a phone. Any press on the ring moves the needle there.
- The ring as a keyboard slider (`role="slider"`, arrow keys): a ninth stop that repeats the field. Keyboard users
  type the number or press a point.
- Points in compass order for Tab (N, NE, E, ...): it needs `tabindex` juggling, and reading order matches what's seen.
- A larger dial on a wide screen: one size is one set of numbers to test, and a mouse doesn't need more room.

#### Lengths and the side view

The control app stores metres. Feet exist only on the page, in `lengths.ts`: `shown` (the text of a field: one decimal
in feet, two in metres, empty for no length), `decimal` (a plain number as typed, with one comma and no dot read as
the decimal mark, since many phones' keypads have no dot, but not a comma before exactly three digits, "1,000", which
may be a thousands separator), `typed` (what was typed, as metres to two decimals, null for nothing or for text that
isn't a number), `both` ("7.0 ft (2.13 m)", the chosen unit first), and `savedUnit` and `saveUnit`. A foot
is 0.3048 m, and rounding is half away from zero, as the backend rounds (`toFixed` works on the number's exact value, as
the backend does). The unit is feet until someone chooses metres, because the usual mounts are whole feet (7, 12, and
16), so feet are the unit they are round in; each length is shown in both, so metres are always there. The browser
remembers the choice in `localStorage` under `tm.mounting.unit`. A browser may refuse its storage, so every read and
write is inside `try`, and a refusal means feet and a choice that lasts until the page is closed.

`MountSideView.vue` is the page's drawing of one sensor: `heightM`, `pitchDeg`, `distanceM`, and `unit` in, nothing out.
It is a picture, not a calculator. The page passes the API's dry-run values, where the API has already worked out
whichever of tilt and distance isn't measured, and the drawing lays out the three it is given.

```text
+------------------------------------+
|              15°                   |  the tilt, above the unit
|        7.0 ft [#]__                |  the height beside the support, the unit on it
|               |    ----____        |  the line of sight, in the primary color
|               |            ----o   |  o: the centre of the view, on the road
|  -------------+-----------------   |  the road
|               |<--- 26.1 ft --->|  |  the distance along the ground
+------------------------------------+
```

- One scale for both directions, so the support and the ground point both fit in the 300 by 180 drawing: the smaller
  of what the height and what the distance allow. A distance that is missing asks for no room. The unit keeps its size
  when the support is short (0.5 m at 286 m is a unit sitting on the road), and the height's label moves up to stay
  clear of the road.
- Colors are Vuetify's, as in the dial: the road, the support, and the distance's ruler are `text-secondary`; the unit,
  the line of sight, and the ground point are `text-primary`; labels are the text color. All of it is `currentColor`,
  with `width`, `height`, and `viewBox` attributes and no CSS. The drawing is a fixed 300 px wide, like the dial's 200,
  which leaves room inside a card's padding on a phone's 343 px.
- A missing value leaves its part dashed and unlabelled. With no tilt, the line of sight is dashed (it still runs to the
  ground point, if the distance is there); with no distance, the ruler under the road is dashed and has no label,
  which is also what a tilt of 0 looks like, since the centre of the view is then at the horizon and the line runs level
  to the edge. With a tilt above 0 and no distance (the API gives none when it would be over 1,000 m), the line of
  sight is solid and runs at that tilt to the right edge or the road, whichever it meets first, and a tilt of 90
  draws it straight down. With neither value, the line of sight is a dashed stand-in. A tilt of 90 with a distance of
  0 also draws the line straight down over the support. With no height there is nothing to draw: one line, "Enter the
  height to see the side view."
- The text alternative says what the labels say: "Side view. The unit is 7.0 ft above the road. Its tilt is 15° below
  level. The centre of its view is 26.1 ft along the ground.", and "not set" for a missing tilt or distance. The SVG is
  `role="img"` with that as its `aria-label`; the text inside it is for people who can see it.

The side view was checked in a scratch mount at 375 px and 1280 px wide: a full set of values in feet and in metres, a
tilt of 0, a tilt of 90, no height, a height of 100 m and one of 0.5 m, 0.5 m with a 286 m distance, a missing tilt, a
missing distance, and only a height.

- At 0.5 m and 286 m the height's label sat on the road line, over a support too short to hold it. It now stays above
  the road.
- Looked at and kept: at a tilt of 90 the line of sight lies over the support, so the support shows a blue stripe; and
  at 1280 px the drawing stays at 300 px on the left, like the dial.

Defaults rejected for the side view:

- A drawing that stretches to the card's width: its text would scale with it, and a label that is 12 px on a phone is
  17 px on a desktop.
- A separate scale for height and distance, so a tall support and a far ground point both look large: it draws the wrong
  tilt, and the tilt is what the drawing is for.
- Working the missing value out in the drawing: the API already does, and a second copy would drift from it.

#### The Mounting page

`MountingPage.vue`, at `/location/mounting`, is where an admin records how the unit is mounted at the place in use. It
is admin-only, like the Location page, and has no menu entry of its own: the Location page leads to it. It reads
`GET /surveys` for the place in use, then `GET /surveys/{id}/mounting`, and writes with `PUT` on the same path.

```text
+----------------------------------+
| < Location                       |  a text link back
| Mounting                    (h5) |
| Front of the school              |
| a1b2c3d4-si                      |
| How the unit is mounted at this  |
| place.                           |
| (!) Node-RED didn't answer, ...  |  only then
| Units  (o) Feet  ( ) Metres      |
| -------------------------------- |
| v Usual mount                    |  a row (h2); the mount's title,
|   Pole or sign post              |  or "My own measurements"
| -------------------------------- |
| picam_h265                  (h6) |
| Camera                           |
| (i) From last time: 12.0 ft up,  |  only with `previous`
|     tilted 15°, pole or sign post|
|     [Use these values]           |
| -------------------------------- |
| v Which way it faces (heading)   |  a row (h3), the dial inside
|   155°, south-east.              |
| [Height above the road 12.0 ft]? |  help button (?) in the row
|  12.0 ft (3.66 m)                |
| (o) I measured the tilt          |
| ( ) I measured the distance      |
| [Tilt below level          15 °]?|
| [Distance to the centre of the   |
|  view                  44.8 ft]  |  greyed: the dry run's value
|  44.8 ft (13.66 m)               |
| (?)                              |  under the field: too long for
|   (the side view)                |  the row
| Its radar's section says whether |  a camera a radar serves; with no
| this view takes in an            |  radar it has an Intersection row
| intersection.                    |
| -------------------------------- |
| TM_RADAR_SERIAL_PORT_00     (h6) |
| Radar                            |
| [x] Same as picam_h265           |
| Takes picam_h265's heading,      |
| height, and tilt.                |
|   (the radar's aim)              |  ticked or not; see "The radar's
|                                  |  aim on the Mounting page"
| -------------------------------- |
| Did the unit move or turn?       |  only when the dry run asks
| (o) No, it is where it was. I    |
|     measured it better.          |
| ( ) Yes, it was moved or turned. |
| Saving will                      |  the list: what a save writes,
|  - correct the running           |  from the API's `writes`; one
|    deployment's record for       |  line, "Nothing to save: ...",
|    picam_h265: heading 40° to    |  when `would_write` is false
|    62°.                          |
|  - update this unit's settings.  |
| v Show the names                 |  a row (h3), folded
| [Save] [Cancel]  Saved.          |  the result beside the buttons
+----------------------------------+
```

The diagram draws each row folded, which is how it starts (`v` folded, `^` open). "The help buttons and the rows that
fold" below says when a row opens and what a title shows.

- The order is the order of the work at the roadside. Where it is and what it is for come first, so a person who
  followed a link knows what the numbers will do. The units come before any number, because every length on the page
  is shown in them. The usual mounts come before the sections, because picking one fills every section at once, and a
  person who starts from one only adjusts after; they are one row that folds (see "The help buttons and the rows that
  fold"), open when the page loads and no sensor has a height yet, folded otherwise. Then one section per sensor,
  in the API's order (each camera, its radar under it, the other radars, the rest), titled with the sensor's name,
  since that is what the deployments list shows. Last the question, then the list of what the save writes, then Save:
  the question and the list are about the save, so they sit where the save is.
- Inside a section, what the person does in order: which way it faces (a row, open only while it isn't set), then how
  high, then the tilt or the distance, then the picture that checks it, then, for a camera no radar serves, its
  Intersection row. The notice of last time's values goes at the top of its section, not after the drawing: it offers
  to fill the fields below it, and on a phone an offer under the drawing would be found only after the fields were
  typed in. What is entered at every visit (the height, the tilt or the distance, and for a radar the angle) is never
  folded; what is rarely changed is a row.
- At 375 px a section is one column: the heading's row, then each field at 20 rem with its lines under it and its help
  button at the end of its row or under it (see the widths table below), then the side view (300 px), all
  left-aligned. Each field shows its value in the other unit under it ("12.0 ft (3.66 m)", `both`); its help is
  behind the button. A section has no card around it: the page is one form, and a top border with the sensor's name as
  an `h2` separates the sections, as the Location page's sections are separated.
- The usual mounts are a radio group, not a select, so the three and "My own measurements" are read without a tap,
  inside the Usual mount row; its title shows the mount chosen (the shared one, else "My own measurements", else
  nothing). Picking a mount sets, in every camera's and radar's section that isn't following a camera, the height, the
  tilt, "I measured the tilt", and the mount's key; nothing is saved until Save. It also fills the angle into the road
  of every radar, following or not, when the mount has one, and ticks the intersection boxes when the mount has the tick
  (see "The radar's aim on the Mounting page" and "The intersection tick, and the zone advice"); a mount without an
  angle or a tick leaves those as they are. "My own measurements" clears the key in those sections and leaves the
  numbers. The group starts at the key every such section shares, at "My own measurements" when none has a key and one
  has a number, and at nothing otherwise, and is chosen the same way again after **Use these values** and after "Same
  as" is ticked or unticked, so it never shows a mount the form won't save.
- Lengths: each length field keeps the metres it was loaded with until someone types in it, so switching between feet
  and metres, or leaving a field untouched, never sends a value that went through feet and back. Text typed back to
  what the page last put in the field gives that value back too: a height saved as 3.00 m reads "9.8" in feet, which
  typed would be 2.99 m, so a digit typed and deleted changes nothing. A field emptied clears that value. A comma
  is the decimal mark when there is one and no dot ("7,5"). A field with text `typed` can't read ("1,000", "abc")
  says "Enter a number, such as 12 or 12.5." under it, isn't sent, and keeps Save off; the page sends no dry run
  while one does, since the API couldn't check what the person meant. A negative or a number past a limit is sent,
  and the API's sentence shows under the field. The tilt is read the same way, in degrees.
- One of tilt and distance is measured and the other worked out. The person picks which with two radio buttons; the
  other field is disabled and shows the value the last dry run worked out. Choosing the other as measured starts it
  from that shown value, so switching alone changes no number. A switch made while a dry run is waiting or on its way,
  or while **Try again** is offered, sends that dry run first and starts from its answer, so a height typed just before
  the switch is the one the value is worked out for. When the API works none out (no height), the field starts from what
  was last typed in it, so a tilt typed before the height survives a switch to the distance and back; a field that was
  never measured holds nothing, so a tilt of 0 switched to the distance starts empty and not at a distance from before.
  The one that stops being measured forgets any text it couldn't read, since it is no longer sent: only the height and
  the measured one can hold the form back. The page does no trigonometry: a tilt of 0 shows an empty distance because
  the API gives none. (The road from above uses sine and cosine only to place its shapes; see "The road from above".)
- After each change the page waits 400 ms and sends the whole form as a dry run; a counter drops any answer that
  isn't the newest request's. Every section is sent every time, a following radar as `same_as_camera: true`, because
  a save writes only the sensors it names; a radar's item, following or not, also carries its eleven aim fields
  (see "The radar's aim on the Mounting page"). Save is on only while the answer's `would_write` is true (the
  newest dry run's, or the state's for a form as loaded), not while a dry run is waiting or was refused, while a field
  can't be read, while a heading dial's number field holds text that isn't sent (the dial says so with `invalid`; see
  "The heading dial"), and while Node-RED doesn't answer. A folded row is sent and checked like an open one: its fields
  stay in the page.
- "Same as <camera>" is never ticked for the person. It starts ticked only when the API says `same_as_camera`, which
  it does only while the radar's five values equal its camera's; ticking it is always the person's act. Ticked, the
  section hides the dial, the fields, and the side view, and says "Takes <camera>'s heading, height, and tilt."; the
  radar's aim stays under that line, because the aim is the radar's own either way. Unticking shows them again, filled
  with the camera's values as the form has them, so the radar starts where it was.
  A ticked radar shows its own values from last time when its four differ from its camera's, when the camera has none,
  or when it has an aim waiting: otherwise the camera's notice offers them and one save confirms both. Its **Use these
  values** unticks it, with the camera's heading, and fills the rest from last time, so its own values are never
  overwritten unseen; when its four are its camera's, it stays ticked and fills only the aim. A camera's **Use these
  values** also fills the aim of each radar that follows it (see "The radar's aim on the Mounting page").
- The question sits in the page above Save, shown when the newest dry run says `ask`, with the dry run's `suggested`
  answer already chosen: its title and the two answers, and nothing else. What each answer does, and to which changes,
  is said once, in the list under it, for every kind of change (see the next bullet).
  The person's answer holds while the changes that count stay as they were; once they differ (another turn, say), the
  dry run's new `suggested` is chosen again. It isn't a dialog: the answer is part of the form and belongs beside what
  changed, a dialog would hide the numbers it asks about, and a change to a field while the question shows asks the API
  again. A 409 `answer_needed` from a save sends a dry run at once, so the question appears.
- The list above Save (`SaveList.vue`, its lines built by `saveList.ts`, the field words in `saveFields.json`) says
  what this save writes, in the order of the form: "Saving will", then a bullet for each thing. For each sensor in the
  page's order, one of "start a new deployment for picam_h265: heading 40° to 62°. Traffic already recorded keeps the
  old values." (the question was answered "moved" and a change of the sensor counts), "correct the running deployment's
  record for picam_h265: ..." (the sensor has a `deployment_id`), or "save for picam_h265: ... It has no running
  deployment; one starts with the saved values when Node-RED loads the settings."; then, for a radar whose `writes`
  entry names a cosine key, "send TM_RADAR_SERIAL_PORT_00 20.7° inbound and 20.4° outbound. ..." with what the
  angles do to speeds; then, for each camera that radar serves whose box the save writes, "set the same tick on
  picam_h265, which this radar serves."; and last always "update this unit's settings.", the control app's own copy. The
  words after the sensor's name are what changed, in the API's order: each value of the five and the angle into the
  road that `changes` says changed, with the old value (from the state the page loaded) and the new (from the answer),
  as "height 12.0 ft to 13.0 ft", then "the street's facts" and "the intersection box" when `writes` names them (a
  camera a radar serves has no box words of its own, since its tick follows the radar's). Where each thing comes from:
  the values from `changes` and the answer's `sensors`; what is written from `writes`; the angles and their effect from
  the radar's `correction`. The page compares nothing to say any of it: it formats, and chooses "rise" or "fall" by the
  sign of an answered change, as the line above Save did. A line that is new or has changed since the answer before is
  marked whole for a moment (`marks.ts`), and a load, the first or the one after a save, marks nothing.
  - With `would_write` false the list is the one line "Nothing to save: these are the saved values." and Save is off.
    `would_write` is the answer's: for a form as loaded, `GET`'s, which describes a save of the form exactly as
    loaded, so a form nobody touched can have a list and Save on (a radar not set to its correction, or copies of the
    settings that disagree with the file, which gives the settings line alone), and a form as loaded that a save would
    refuse has `[]` and false.
  - While a dry run is waiting or on its way the last answered list stays, since Save is off then. After a dry run
    that failed or was refused, or while a field holds text that can't be read, there is no list: the last answer is for
    another form.
  - **Show the names** is a `FoldRow` under the lines (`names` in `saveList.ts`), closed each time the page loads or
    reloads (the page's load counter, `epoch`). It says which file and tables the save reaches: the keys of `config.yml`
    that `writes` names (`file` in `saveFields.json`), `tmdb.sqlite`'s deployment table when a line changes a
    deployment's record and `setup_radar` when a radar's angles are sent, the control app's own copy
    (`state.sqlite`, `survey_sensors`), and what goes to the server with the upload on. It is a row that folds, as the
    page's others do, and not a tooltip, because nothing on the page may depend on a hover.
  - `saveFields.json` has one row for each name the API can put in a `writes` entry (`WRITE_FIELDS`): its words, whether
    its values are shown, whether it reaches a deployment's record, whether it is a key of `config.yml`.
    `script/tests/test_mounting_save_words.py` holds it to the API's list and order, to the fields that reach a record
    and the file's keys, and to the upload's lists (`container/node-red-tm/data/upload-lists.json`), so a sentence
    in the list or the names can't say more than the code does. A field the API gains needs a row, or that test fails.
  - An API from before `writes` and `would_write` (the page may be open across an update) says neither: the page then
    treats a form that differs from what it loaded as one a save writes (`answeredLoaded`), as it did before, and its
    lines are the sensors' own lines without a `writes` entry to name them, so only the settings line shows.
- The result stays beside Save until the form changes again (a radar's "hasn't confirmed" sentence can also give way to
  a **Check again** answer; see "The radar's aim on the Mounting page"): "Saved.", "Saved. A new deployment started for
  ...", "Saved. Node-RED hasn't loaded the settings yet; the new deployment appears once it does. Don't save again.", or
  the API's sentence. After a save the page loads the mounting again, so a sensor whose last values were confirmed loses
  its notice and Save is off until the next change. While a save is on its way every control that changes the form is
  off (the units, the usual mounts, "Same as", Use these values, the dial, and the fields), because the reload after it
  would replace an edit made meanwhile; so are a radar's aim fields and **Check again**. A save that changed a radar's
  angles adds the radar's own sentences to the result (see "The radar's aim on the Mounting page").
- The notice of last time's values is a tonal info alert in its section: "From last time: 12.0 ft up, tilted 15°, pole
  or sign post" (a distance, "44.8 ft to the centre of the view", where there is no tilt, so a distance measured
  without a height still has something to offer) and **Use these values**, which fills the section's fields, the
  measured choice, and the mount, and on a radar its aim; the notice then names the aim too (see "The radar's aim on
  the Mounting page"). A camera no radar serves has a tick of its own, which a move removes with the rest, so its
  notice names it after the mount ("From last time: 12.0 ft up, tilted 15°, pole or sign post, at an intersection") and
  **Use these values** ticks its box again; a camera a radar serves never names a tick, which is its radar's. A notice
  is offered only when it has something of its own to name. A served camera's row can hold its radar's tick and
  nothing else (a radar's save stores the tick on each camera that names it, and the camera's height and tilt may
  never have been entered): that camera gets no notice, and its following radar's own notice offers the radar's aim.
  Nothing is recorded until Save, and the dry run then lists them as filled-in values, which don't count, so nothing
  is asked.
  The Location page's card and the deploy review's result say the same in one sentence with a **Mounting** button
  (the words await the maintainer's read).
- A refused value (422 with `detail.index` and `detail.field`) shows the API's sentence under that section's field and
  opens the row that holds the field (`ROW_OF_FIELD` in `rows.ts`), so the sentence is seen; a refusal of anything
  without a field of its own shows in its section, and one with no index under Save. A save's
  refusal shows its sentence once: under its field when the page shows that field, else beside Save. A 409 other
  than `answer_needed` loads the page again. A dry run that fails any other way (no answer from the device, a 500)
  shows its sentence under Save with **Try again**, which sends the same dry run, since nothing else would send one
  until the form changed; Save stays off until one is answered. No place in use, or a mounting the API refuses to
  read, shows a warning in place of the form.
- Cancel goes back to the Location page and sends nothing.
- The page, the dial, the side view, and the lengths are in the entry chunk, because the routes import their pages
  directly, as every other page's do. The entry chunk is 723.74 kB (237.74 kB gzipped), up from 696.74 kB (229.36 kB)
  before the dial, the lengths, the side view, and the page, and the Location page's changes for it.

The page was checked in fake mode at 375 px and 1280 px wide: the form as a fresh device has it, a usual mount picked,
a heading set on the dial by a press and a drag, the result after a save, a radar following its camera and unticked,
the question after a turn, the result that names the new deployments, and the notice of last time's values after a
deploy away and back.

- "Distance to the centre of the view" was cut off as the field's floated label at 14 rem. The three fields are 20 rem
  now, which holds it and still fits a phone's column.
- The height and distance fields kept an empty row for their message while they had no value, so their help sat
  further below them than the tilt's. All three leave out the row when there is nothing in it.
- Looked at and kept: at 1280 px the dial's words, field, and help sit beside it, because the side-by-side layout
  switches at 600 px of window width (Vuetify's `sm`), and in the page's 760 px column there is room for both. At
  375 px they stack under it.
- Looked at and kept: a mouse drag that starts on the dial's ring and runs over the page's text selects nothing in
  Chromium (the ring's pointer capture keeps the events), so the dial needs no `preventDefault`.
- Looked at and kept: a long result ("Saved. A new deployment started for picam_h265 and TM_RADAR_SERIAL_PORT_00.")
  wraps under Save and Cancel instead of beside them, on a phone and on a wide screen.
- Looked at and kept, in a second check: **Try again** sits at the top right of its alert, as on the page's load
  error, and on a phone the sentence wraps beside it; a following radar's own notice sits between "Same as" and
  "Takes …", so it is seen before the line it replaces; and on a phone a question line in both units can wrap
  inside a length ("13.0" at the end of one line, "ft (3.96 m)" on the next), which still reads.

Defaults rejected for the page:

- A dialog for the whole form on the Location page: a dial, three fields, and a drawing per sensor don't fit a phone's
  dialog, and the Location page behind it would show none of it.
- A question for each field, or for each sensor: the API asks once for a save, and one answer covers it.
- Working the numbers out in the browser (the distance from the tilt, whether to ask, the suggested answer): the API
  does, and two copies of the rules would drift. The page compares nothing to turn Save on: the API's `would_write`
  does.
- A select for the usual mounts: the titles are long and a person would have to open it to see the choices.
- A tick that sets itself when the numbers happen to match: following the camera would then be the page's choice, and
  later changes to the camera would move the radar without the person deciding it.
- The names of the files and tables always in the open under the list: most people don't need them, and on a phone five
  more lines push Save down. They fold in a row of their own, and a person who wants them is one press away.
- A line under each field saying what saving does to it: the form has twenty or so fields and one save, and the person
  reads one list of what is written, not a sentence at every field, which also couldn't say that a change starts a
  new deployment or that it is only the control app's own copy.
- Deciding in the page whether Save is on, from the form and what was loaded: the API knows what a save would write
  (a typed angle that moves less than 0.05°, a tick copied to another block, a form as loaded the file and the store
  disagree about), and the page's two comparisons would drift from it. The page uses its own comparison only when
  the API says neither `writes` nor `would_write`.

#### The help buttons and the rows that fold

The Mounting page keeps what is entered at every visit in sight (the height, the tilt or the distance, the angle into
the road, the table, the effect of saving) and folds what is rarely changed. Three places hold a sentence: on the page,
behind a field's help button, or in the docs only; the docs' "Record how the unit is mounted" is the third. Four new
files do it, each starting with a comment that says what it is for (summarized here):

- `FieldHelp.vue` (in `src/components/`, shared with the Device page's radar settings) is the help button of one field. The default slot holds the field and anything beside it (such as
  **Clear**); a help button ends the row. While the button is pressed in, the `help` slot's text shows in a paragraph
  under the row. The paragraph stays in the page while it is hidden, so the field can name it in `aria-describedby`
  (`helpId`) and a screen reader still reads it. The caller gives its field a `min-width`, which is what makes the
  button drop under the field when the row is too tight.
- `FoldRow.vue` (in `src/components/`, the one fold for every page) is one part that is rarely touched, as a plain row
  that folds: a line above it, then a heading that holds one button showing the part's title and its value, and under
  the button the part itself at the page's full width. The heading is an `h2` for the page's own row and an `h3` inside
  a sensor's section, so the button sits in a heading as a screen reader expects. The part stays in the page while
  folded, so its fields are still checked and sent. The row holds nothing itself: the parent says whether it is open
  (`v-model`) and when it opens by itself; the person can always fold it again.
- `rows.ts` says which rows are open, which row a refused field belongs to, and what each row's title shows while it
  is folded. It works nothing out: the titles are the form's own values put into words.
- `DirectionsTable.vue` is the two directions' numbers side by side (see "The radar's aim on the Mounting page").

**The help button.** A 44 px icon button (a question mark in a circle, from `@mdi/js`) at the end of the field's row.
It is named for its field ("Help: Height above the road"), says whether it is open (`aria-expanded`), and points at
its paragraph (`aria-controls`). The paragraph is in the page's flow under the row (`text-body-2`, secondary color),
stays open until it is pressed again or the person leaves the page (a save's reload doesn't close it: the component
keeps its own state), and is the field's description for a screen reader while it is folded. Sections give each help
its own id (`useId` once for the page, then the section's place and the field), so two radars never share one.

Where the button lands comes from a width each field asks for, not from a breakpoint: the row is a wrapping flex row,
the field has a `min-width`, and the button goes on the next line when the field and the button no longer fit. No
label is cut to make room for it. The widths are the label's natural width at 16 px, plus the 32 px the field keeps
free, plus room for another font. These are the designed widths; the last column is where each button landed,
measured in fake mode.

| Field | Label, px | `min-width` | At 375 px (row 343), designed | At 320 px (row 288), designed | Measured at 375 / 320 |
|---|---|---|---|---|---|
| Height above the road | 171 | `min(13.5rem, 100%)` | in the row | in the row | in the row / in the row |
| Tilt below level | 113 | `min(10rem, 100%)` | in the row | in the row | in the row / in the row |
| Distance to the centre of the view | 256 | `min(19rem, 100%)` | under the field | under the field | under the field / under the field |
| Degrees from north, with **Clear** (81 px) | 152 | `min(11.5rem, 100%)` | in the row | under | in the row / under the field |
| Angle into the road, with **Clear** | 147 | `min(17.5rem, 100%)` on the div that holds the field and **Clear** | in the row | under | in the row / under the field |
| Distance to the nearest traffic lane | 264 | `min(19.5rem, 100%)` | under | under | under the field / under the field |

Measured in fake mode in a headless browser (dark theme, every row open): a button is in the row when its top equals its
field's top, and under the field when it is below it. At 1280 px every button is in the row. The angle's field has no
`min-width` of its own to rely on: a percentage in `min-width` does not count toward the width of the div that holds the
field and **Clear**, so that div itself asks for `min(17.5rem, 100%)`. The field and **Clear** need 277 px and
17.5rem is 280, so with the 12 px gap and the 44 px button the row needs 336 px: it fits at 375 px and not at 320 px.
Without it the help button landed on **Clear** at every width.

**The rows.** Six, and the page's one rule says when each is open. A label and its value share a line when they fit,
and the value goes under the label when they don't.

| Row | Where | Its title shows | Opens to |
|---|---|---|---|
| Usual mount | The page, once | The mount's title, or "My own measurements" | The radio group |
| Which way it faces (heading) | Each sensor that has a dial and isn't following its camera | "155°, south-east." or "Not set." | The dial, its field, **Clear**, and the help button |
| The street | A radar | "Not filled in", or the lanes ("1 lane each way", "2 lanes each way and a turning lane", "No lanes yet") | The six fields |
| Intersection | A radar; a camera no radar serves | "Yes" or "No" | The box and its notes |
| Speed correction | A radar | "Worked out from the angle", or "Typed:" and the two typed angles ("Typed" while either field is empty) | Its two choices, and the two fields while the angles are typed |
| The radar reports | A radar, once the API has a `correction` | The two angles, or "No answer yet", "Other angles than saved", "No angles" | The whole sentence, **Check again** where it applies, and the radar's model and firmware |

- **Plain rows, not boxed.** A line above, then the title and its value on one button, then the part at the page's
  full width. The value shares the title's line (inside the button, so a press anywhere on it folds the row) and
  wraps under the title when it doesn't fit.
- **When a row is open.** A row starts folded, except: the heading while it is not set; the usual mount while no sensor
  has a height yet; the Intersection row while its box is ticked; Speed correction while the angles are typed; the
  radar's report while it gives other angles than the saved ones (`wanted`). The street starts folded even when it is
  filled in: it replaces the old rule, which opened the street on a page that loaded with any of its six set.
- **A row opens itself when its reason becomes true** (false before, true now: `opened`), and never closes itself. A
  person who folds a ticked Intersection row leaves it folded, and its title still says "Yes". The page looks after
  each change of the form, each dry run's answer, and each load. The usual mount row is set from the first load only.
- **A save's reload keeps each row as the person left it** (each section keeps its `rows` and `wanted` by the sensor's
  key) and opens any whose reason became true. Nothing is remembered between visits: Cancel, or leaving the page,
  drops which rows were open, and the Units choice stays the page's only stored value.
- **A refused field opens its row**, so its sentence is seen. **Use these values** opens the street, Intersection, and
  Speed correction rows it fills (the street when last time had any of its six, Intersection when it had the tick,
  Speed correction when its angles were typed), and not Usual mount, whose title already shows the mount.
- **A folded row never hides something that needs attention.** While a row is folded and holds a field in error, it
  shows a warning mark beside its title, named "Needs attention". The mark is a `span` with `role="img"` and that name
  around the icon, because Vuetify's `v-icon` renders `aria-hidden="true"` unless it has a click handler, and a screen
  reader would never hear a plain icon. It shows for: the heading (the dial's field holds text that isn't sent, or the
  API refused it), the street (the answer says it lacks a distance, a width, or a lane, one of its two lengths can't be
  read, or the API refused a field; a side that isn't known is no warning), Speed correction (a typed angle can't be
  read or was refused), and Intersection (refused). The radar's report has no mark. The heading's mark mostly shows only
  while the field keeps the focus, because the dial puts its text back on blur, and folding the row moves the focus.
- **The person can fold any row again.** A folded row is sent and checked like an open one, and Save waits while a
  dial's number field holds text that isn't sent, folded or not.

**Looked at, for the bench.** With the field focused and holding "400", the first tap on Save may only blur the field,
which puts the text back to the heading. The page doesn't try to catch that tap.

Defaults rejected for the help buttons and the rows:

- The field's own hint for the help: the length fields' hints already show the other unit's value ("12.0 ft (3.66 m)"),
  and a hint of two or three sentences under every field is the length the page is cutting.
- One panel of help for the whole page: it is far from the field a person is measuring for, and nothing says which
  sentence belongs to which field.
- A dialog for a field's help: it covers the field the person is reading about.
- A tooltip: it needs hover, and nothing depends on hover.
- The docs alone: the unit's own hotspot has no internet, which is where the page is used.
- Boxed panels for the rows (Vuetify's expansion panels, as the street used to be): a box leaves 293 px inside at
  375 px, the heading dial is 288 px, and one of the street's labels was cut inside the box.
- Every part a row: the height, the tilt or the distance, and the angle are entered at every visit, and a fold would
  cost a tap to see numbers that are always wanted.
- Steps, one part at a time: the form is sent and checked as a whole after each change, and the question and Save
  belong to the whole form.
- A tab for each sensor: a radar's values may be its camera's ("Same as"), the two sections are read side by side, and
  a tab would hide a sensor whose field was refused.
- Save fixed to the screen: it would cover the fields on a 375 px screen. The page ends with Save, with 64 px of room
  under it for a phone's browser bar (see "What the bench changed, 2026-12-02").

#### The road from above

`RoadTopView.vue` draws one radar's street seen from above: `aim`, `roadAngleDeg`, `laneWidthM`, and `unit` in, nothing
out. The page takes all four from one answer (the newest dry run's, or the load's), as it does the side view's, so the
drawing never mixes an angle from one answer with lanes from another. It is a picture, not a calculator: every number
it shows is a field of the answer, and every shape is placed from one.

```text
+------------------------------------+
|                         /     .'   |  the beam: a plain wedge from the
|  ----------------------/----.'---  |  unit, 20° wide (beam_across_deg)
|  >           ==========  .'        |  outbound lane: its arrow, and its
|  ------------------/----.'-------  |  stretch as a heavier line
|  <       ========= .'              |  inbound lane
|  ---------------/--'-------------  |  the near edge of the first lane
|            /  .'                   |
|       / .'                         |
|  [#]'                              |  the unit, lower left
|                                    |
|  > Outbound: 61.4 ft               |  the key, one row per lane, in
|  < Inbound: 47.2 ft                |  the bands' order, top down
+------------------------------------+
```

- What it shows. The road runs left to right, the way the radar is aimed; across the road is up, so the unit sits at the
  lower left and the lanes are stacked above it, the nearest lowest, in `aim.lanes`' order. Each lane is a band
  `laneWidthM` wide around its `centre_m`, edged with thin lines, and a turning lane's edges are dashed. Each traffic
  lane carries a small arrow at its left end, pointing the way its traffic goes: left for an inbound lane, coming toward
  the unit, and right for an outbound one. Its stretch, from `from_m` to `to_m`, is a heavier line along the band's
  centre; a lane that is `outside` has none. The beam is a wedge from the unit at `roadAngleDeg`, `aim.beam_across_deg`
  wide, out to `aim.range_m` or the drawing's edge, whichever comes first.
- What it leaves out: the kerb, the gap between the unit and the first lane (it is simply empty road), the cross
  street, the lane's angle, the percentages, and the advice. Those are the lines beside the drawing, in words, where
  they can be read out and wrapped on a phone.
- The labels are a key under the road, not on the bands (the maintainer's choice, 2026-11-30). Each row starts with the
  mark its band carries, then its word by `kind` (`inbound` Inbound, `outbound` Outbound, `turn` Turning) and its
  stretch in the page's unit ("Inbound: 47.2 ft", `shown` of `stretch_m`), or, for a lane outside, "Inbound: outside the
  beam's strongest part". Inbound and outbound are the page's words for the two directions (see "The radar's aim on the
  Mounting page"): the drawing has lanes only once the street has them, and the street's fields say what the two words
  mean. A traffic lane's mark is its arrow; a turning lane's band has no arrow, so its row starts with a short dashed
  line, like the band's dashed edges, and the word alone. The rows are 12 px text, like the side view's labels, 18 px
  apart, in the bands' order from the top, so the farthest lane is the first row and the nearest the last, as they are
  seen. The longest row, "Outbound: outside the beam's strongest part" with its mark, is about 280 px of the 300, which
  the screenshot review checks. The mark and the order together match a row to its band; nothing has to be counted,
  since at most one lane is turning and the arrows tell the two directions apart. The text alternative lists the lanes
  nearest first instead, on purpose: read aloud, a list goes outward from the unit, as `aim.lanes` does, while the eye
  reads the key top down, as the bands are stacked.
- How seven lanes fit at 300 px. The drawing is 300 px wide at every width, like the side view, and has one scale for
  both directions, so the wedge's angle is the real one. The scale is the smaller of what fits the longest stretch's
  end (`to_m`) across the width, less the margins, and what fits the farthest lane's far edge into the road's part of
  the drawing, at most 200 px tall; with no stretch, the range takes the stretch's place. The drawing's height follows:
  the road's part at that scale, then the key. Seven lanes 3.5 m wide whose stretches end near 60 m give bands about
  16 px tall and a drawing about 290 px tall. With a 100 m range and a low tilt, stretches can reach the range, and
  the bands are about 10 px tall: too thin for a 12 px label, which is why the labels are in the key, but enough for
  the arrow (6 px) and the heavier line (4 px). The key's seven rows add 126 px.
- Why the beam is a plain wedge. What the person sets is the aim across the road, and the wedge shows exactly that: its
  direction and its width. Where the beam really meets the road also depends on the height and the tilt, and that is
  what the heavier lines show, from the API. A wedge that shaded the beam's strength, or drew its true outline on the
  road, would need the beam's geometry worked out in the browser.
- Colors are the side view's: the lane lines and the arrows are `text-secondary`, the unit, the wedge, and the heavier
  lines `text-primary` (the wedge filled at a low `fill-opacity` with solid edges), the key the text color. All of it
  is `currentColor`, with `width`, `height`, and `viewBox` attributes and no CSS.
- Sine and cosine of the angle and of the beam's two edges place the wedge, and the lane bands' edges are a centre
  plus and minus half a width at the scale. That is the scaling a drawing needs: this drawing uses trigonometry only to
  place its shapes at the scale, and no number it shows comes from it. No angle, stretch, length, or percentage is
  worked out, and no length shown is a subtraction: a stretch's label is the answer's `stretch_m`.
- With no angle (`roadAngleDeg` null) there is no drawing, only the line "Enter the angle into the road to see the road
  from above.", as the side view has one for the height. Street facts entered with no angle show that line too,
  because the API gives no aim, and so nothing about the street, without an angle; the note of what the street lacks
  appears once an angle is entered.
- With an angle and no lanes it draws the unit and the beam, and the key's place holds "Add the street's lanes to see
  them here." When the answer says the street lacks a fact (`aim.street_missing` isn't empty), the drawing leaves that
  line out (the maintainer's choice, 2026-11-30), because the radar's section names exactly what is missing: a person
  who entered the lanes and not the width would otherwise be told to add the lanes.
- With lanes that have no stretch and aren't outside or turning (the radar has no height or tilt), it draws the bands,
  the arrows, and the beam, the key's rows have no lengths, and under them is the line "Enter the radar's height and
  tilt to see where the beam meets each lane."
- The text alternative is the SVG's `aria-label` (`role="img"`), as in the side view, and names each direction's angle
  and each lane's stretch: "The road from above. The unit points 20° into the road. Worked out from the angle, inbound
  traffic is seen at 18.9° and outbound at 18.6°. Lanes, nearest first: inbound, 47.2 ft in the beam; turning; outbound,
  outside the beam's strongest part." With no lanes, its last sentence is "No lanes are entered."; with lanes and no
  stretch, the lanes are named without a length, and the visible line follows.

The words are the maintainer's: a choice he has made is marked as his, and every other sentence is a proposal awaiting
his read, as the Mounting page's are.

The drawing was checked in a scratch mount at 375 px and 1280 px wide: one lane each way, seven lanes with a 60 m range
(one of them turning), seven lanes with a 100 m range in metres, a lane outside the beam, no lanes, no angle, lanes with
no height or tilt, an angle of 89, and an angle of 0 with both lanes outside (the longest key rows).

- The first build cut the wedge's far side with a straight line between the two ray ends clipped to the drawing's top,
  which made the beam look narrower than it is where it met the edge. The wedge is now the unit and the two far ends,
  cut to the road's part (the left, right, top, and bottom edges), so a beam that runs off the drawing is cut square
  to it, and one that stops at its range stops at its range.
- With one lane each way the road's part was 90 px tall, and the wedge was cut by the top soon after it left the unit.
  The road's part is now at least 130 px tall, which costs about 40 px of empty road above two lanes and shows the
  wedge's shape.
- The longest key row, "Outbound: outside the beam's strongest part", ends about 280 px across in the sans font
  of the screenshot machine, 20 px short of the edge, at both widths: it fits there. A font a few percent wider would
  still fit, and a much wider one would clip the row's last word, because the SVG's text doesn't wrap. That is left as
  the notes had it; nothing on this page was made to depend on it (the key's words are also in the text alternative).
- Seven lanes with a 60 m range gave bands about 17 px tall and a drawing 288 px tall; with a 100 m range the bands are
  about 10 px tall, and the arrows and heavier lines are still clear. Both are close to the figures above.
- Looked at and kept: a turning lane's dashed edges lie over its neighbours' solid ones, so the pair reads as a dashed
  line on a solid one; the turning row's short dashed mark matches it. At 1280 px the drawing stays at 300 px on the
  left, like the side view.
- With the answer's `aim` null and an angle typed, the drawing shows the same one line as with no angle, as the notes
  say for street facts without an angle; Task 23 should say so if the page can ever pass that pair.

Defaults rejected for the road from above:

- A map underneath: the phone has no internet on the hotspot, a map would show the place's exact location in every
  screenshot, and it adds nothing to where the beam meets each lane.
- Dragging the beam to set the angle: a fingertip on a 300 px drawing is a few degrees wide, and the angle is measured
  at the roadside by sighting along the unit, then typed. The drawing would also become an input, with focus, keys,
  and a live region to build, as the heading dial needed.
- Working the stretches out in the browser: the API already does, and a second copy of the geometry would drift from
  it. The drawing only places what it is given.
- Labels on the bands themselves: they read more directly, but at seven lanes with a 100 m range a band is about 10 px
  tall and a 12 px label can't fit. One place for the labels at every size is one layout to test.
- A separate, larger scale across the road, so the lanes look wider: it draws the wrong angle, and the angle is what
  the drawing is for (the side view rejected it for the tilt).
- Color alone for the two directions: the arrows and the words say it, and two blues on the navy are hard to tell apart.

#### The radar's aim on the Mounting page

A radar's section gains its aim: the angle into the road, the street, the intersection tick, the road from above, what
the correction does, and what the radar reports. It shows whether or not "Same as" is ticked, because the aim is the
radar's own either way. For a radar that doesn't follow its camera it comes after the side view; for one that does,
after the line "Takes <camera>'s heading, height, and tilt."

```text
+----------------------------------+
| TM_RADAR_SERIAL_PORT_00     (h6) |
| Radar                            |
| [x] Same as picam_h265           |
| Takes picam_h265's heading,      |
| height, and tilt.                |
| [Angle into the road 20 °][Clear]|  road_angle_deg, with its help
|                              (?) |  button, under it when too tight
|  Leave it empty for no           |  stays under the field
|  correction: speeds stay as the  |
|  radar reads them. 0 is an angle |
|  too: with the street filled in, |
|  it still corrects for lanes ... |
|  If the aim is 5° off, speeds    |  with an aim: error_percent
|  are about 3% off.               |
|  This angle is steep: see the    |  only with aim.steep, a link
|  note below.                     |
|  Working it out…                 |  only while a dry run is out
|   (the road from above)          |
|          Inbound,    Outbound,   |  the table, one column for
|          toward the  going away  |  each direction
|          unit                    |
| Angle           20.4°    20.7°   |
| Raises speeds   6.7%     6.9%    |
| In the beam     57.4 ft  60.9 ft |
| At 30 mph       1.3 s    1.4 s   |
|  In the inbound lanes, nearest   |  a direction with more than one
|  first, ...                      |  lane: left_over_percent
|  Every lane in a direction gets  |  only with the line above
|  the same correction.            |
| (!) At this angle the radar's    |  aim.steep
|     readings of one vehicle ...  |
| (!) A lane passes outside the    |  aim.outside
|     strongest part of the ...    |
| (i) The radar hasn't reported    |  correction.range_assumed
|     its model, so ...            |
|  The street isn't drawn yet: it  |  aim.street_missing
|  needs the width of one lane.    |
| -------------------------------- |
| v The street  1 lane each way    |  rows, folded as they start; the
| -------------------------------- |  value shares the title's line
| v Intersection                No |  when it fits (h3 each)
| -------------------------------- |
| v Speed correction               |  and wraps under the title when
|   Worked out from the angle      |  it doesn't
| -------------------------------- |
| v The radar reports              |
|   20.4° inbound, 20.7° outbound  |
+----------------------------------+
| ...                              |
| Saving will                      |  the list above Save: for each
|  - send TM_RADAR_SERIAL_PORT_00  |  radar whose `writes` entry names
|    20.7° inbound and 20.4°       |  a cosine key, with the effect
|    outbound. Inbound speeds rise |  from its `correction`
|    5.7% and outbound speeds     |
|    5.5%, from now on.            |
| [Save] [Cancel]                  |
+----------------------------------+
```

Each row opened shows its part under the title, at the page's full width:

```text
| ^ The street  1 lane each way    |  the street, opened
|   You can leave these out. They  |
|   make the correction a little   |
|   more exact and add the drawing.|
|   [Start from an example street v]|  a menu of `streets`
|   Example numbers for this kind  |
|   of street. Change any you      |
|   measured.                      |
|   [Distance to the nearest ...]  |  lane_distance_m, its hint
|    3.0 ft (0.91 m)               |  under it, then its help button
|   (?)                            |  (too long for the row to hold it)
|   [Width of one lane    11.5 ft] |  lane_width_m
|    11.5 ft (3.51 m)              |
|   Inbound lanes (coming toward   |  lanes_inbound
|   the unit)                      |
|   ( ) 0  (o) 1  ( ) 2  ( ) 3     |
|   Outbound lanes (going away     |  lanes_outbound
|   from it)                       |
|   ( ) 0  (o) 1  ( ) 2  ( ) 3     |
|   [ ] A turning lane in the      |  turn_lane
|       middle                     |
|   Inbound traffic is on          |  inbound_side
|   (o) the near side              |
|   ( ) the far side               |
|   ( ) Don't know, or one shared  |  chosen while empty; sends null
|       lane (both directions ...  |
| ^ Intersection                   |  the box, opened
|   [ ] This view takes in an      |
|       intersection               |
|   Point the unit along one       |  the tick's note, secondary text
|   street, the one your zones ... |
|   At this angle a vehicle ...    |  with an aim: cross_percent
| ^ Speed correction               |  the choice, opened
|   (o) Worked out from the angle  |
|   ( ) I'll type the angles       |
|   [Inbound angle         18.9 °] |  only while typed
|    Coming toward the unit        |  its hint
|   [Outbound angle        18.6 °] |
|    Going away from the unit      |
|   What the typed angles do to    |
|   speeds is shown just above     |
|   Save.                          |
| ^ The radar reports              |  the report, opened
|   In force on the radar: 18.9°   |  correction.in_force
|   inbound, 18.6° outbound.       |
|   OPS243-A, firmware 1.2.1.      |  the model line
|                                  |
| This radar's other settings are  |  after the rows, always in view;
| under Radar settings on the      |  the last words are the link
| Device page.                     |
```

- The order follows the work, as the rest of the page does. The angle into the road comes first, with its help button,
  because it is the one fact a correction needs, with the height and tilt the radar already has. Under it, the lines
  that say what a misjudged aim costs and, by a link, where the notes are. Then the picture that checks it all, as the
  side view checks the five, and under it the table that says what the picture means in numbers, then the notes that
  warn about this aim. After them the four rows, which are about the site and the radar and are rarely changed: the
  street (optional, and it only refines the angle), the intersection box, the choice to type the angles (it overrides
  what the person has just read, and a person should see the worked-out angles before choosing to replace them), and
  what the radar reports (last: it is about the radar as it runs now, not about the form, and **Check again** belongs
  beside it). The rule for the rows is in "The help buttons and the rows that fold".
- Never hidden: the angle and the effect of saving (above Save). The radar's two angles stay in sight in the title of
  its report row, and the row opens itself when they aren't the saved ones. The street, the intersection box, the
  speed correction, and the radar's report are rows that fold (`FoldRow.vue`, an `h3` each); the facts in a folded
  row stay and are sent, and the drawing still shows the lanes. The street's rule of opening on a page that loads with
  any of its six set is gone: it starts folded, and its title ("Not filled in", or the lanes) says what is in it.
  Plain rows replace the flat expansion panel the street was in (the maintainer's choice, 2026-11-30, now changed by
  his answer of 2026-12-02); see "Defaults rejected for the help buttons and the rows".
- The two directions are inbound and outbound, the radar's own words, in place of toward and away (the maintainer's
  choice, 2026-11-30): what the radar answers (`InboundSensorAngleDegrees`), the `cosine_inbound_deg` and
  `cosine_outbound_deg` keys, `direction_calc` in the flows, and the docs, which already say inbound for toward the
  device and outbound for away from it. In traffic work "inbound" can also mean toward a city centre, so the page says
  what the two words mean in its own terms, "coming toward the unit" and "going away from it". It says so first in the
  angle into the road's help, which every radar's part shows before anything in it uses the words: the help's third
  sentence is "The radar calls traffic coming toward the unit inbound, and traffic going away outbound." (the
  maintainer's choice, 2026-11-30). It says so again once in each group where a person meets them: the street's lane
  counts ("Inbound lanes (coming toward the unit)", "Outbound lanes (going away from it)"); the lines for each direction
  (the table's headings "Inbound, toward the unit" and "Outbound, going away"); the typed fields' hints ("Coming toward
  the unit", "Going away from the unit"; the maintainer's choice, 2026-11-30), since with typed angles and no angle
  into the road no table shows;
  and a "From last time" notice with typed angles, which sits at the top of the section, above the help, so it says it
  in place, by the same rule: "its typed angles: 18.9° inbound (coming toward the unit) and 18.6° outbound (going
  away)".
- Where the words appear without saying again what they mean: the drawing, which has lanes only once the street has
  them, and whose arrows show the way each lane goes; the notes; the read-back and its differing note; and the lines
  above Save, also after a hand edit of the keys with no angle into the road. These can show real angles, not only 0.0°,
  and each comes after the angle's help in its radar's part, or, in the list above Save, after every radar's part. The
  one place the words come before the help is a "From last time" notice with typed angles, and it says what they mean
  itself (above).
- The fields. The angle (`road_angle_deg`) is a `v-text-field` like the tilt (20 rem, `inputmode="decimal"`, the "°"
  suffix), read in degrees the same way, in one row with **Clear** and its help button. The help holds, in order, how
  far the radar points across the road, how to judge it, what inbound and outbound mean (see the two directions
  above), and "The numbers below are worked out again after each change." Under the field stay, word for word, the
  pair that says empty is not 0 ("Leave it empty for no correction: ..."), and, with an aim, "If the aim is 5° off,
  speeds are about 3% off." (`aim.error_percent`). The two lengths of the street (`lane_distance_m`, `lane_width_m`)
  are the page's length fields, in its unit, each showing the other unit under it (`both`), with the distance's help
  behind a button that drops under the field (see the widths table); the width has none. The lane counts
  (`lanes_inbound`, `lanes_outbound`) are inline radio groups, 0 to 3, so the four choices are seen without a tap and
  nothing else can be entered; a count nobody chose stays unset and is sent as loaded. The turning lane (`turn_lane`) is
  a checkbox; unticked, a box that loaded empty sends empty again, through the tick's rule (`tickValue`), so ticking and
  unticking it changes nothing and leaves Save off. The side (`inbound_side`, `near`, `far`, or empty) is a radio group
  of three: "Inbound traffic is on", then "the near side", "the far side", and "Don't know, or one shared lane (both
  directions use one angle, the angle into the road)" (the third choice the maintainer's, 2026-12-01; its words changed
  after the bench and the re-bench, see "What the bench changed, 2026-12-02"). The label reads into the first two and no
  longer into every choice; the third stands on its own. The third choice is there because a group of two has no way
  back to nothing once a side is tapped, while a length can be emptied and a count set to 0, which the API reads as not
  entered: after a mis-tap on a side with no street, "The street isn't drawn yet" would stay for good and the side would
  be recorded. **Don't know** is the one chosen while `inbound_side` is empty, as loaded and after **Use these values**
  with no side, and choosing it sends `inbound_side` as null. The radio holds a word of the part's own for it, which
  `RadarAim.vue` turns to null as it emits the choice, so the form and the item sent hold null, never the word. The lane
  counts keep 0 to 3 and no **Don't know**, since 0 already means not entered. The side is shown with any lane counts,
  because whether it matters is the API's rule (`street_missing` names `inbound_side` when it is needed). With only the
  side missing, the street is not a gap but a settled state (one shared lane, or a side nobody knows), so the note
  under the table (`missingNote`) reads "With one shared lane, or the side not known, the street isn't drawn and both
  directions are corrected by the angle into the road." and not "The street isn't drawn yet: it needs which side
  inbound traffic is on."
- **Start from an example street** (`StreetExamples.vue`) is the first thing in the street's row, under its hint:
  an outlined button, 44 px tall, that opens a `v-menu` of the API's `streets` (`GET .../mounting`'s `streets`, three,
  from `STREETS` in `mounting.py`), each a two-line item with the street's `title` and `note`, and under the button
  "Example numbers for this kind of street. Change any you measured." Choosing one runs `useStreet` in `RadarAim.vue`,
  which fills what the street's numbers are, once, as if they were typed: the distance and the width as the text the
  field shows in the page's unit (the page turns that text into metres as it does for any typed text, so the same rules
  apply: a field whose text equals what it loaded with keeps the loaded metres), the two lane counts, and the turning
  lane; and, for the street whose `shared_lane` is true, the side as **Don't know, or one shared lane**. The other two
  leave the side as it was. The numbers are held in metres by the API (20 ft, 10 ft, 11 ft, and 12 ft, converted), and
  shown in the page's unit like any length. It is a menu, not a select or a radio group: nothing is
  chosen, and nothing is remembered, so there is no value for a select to show and no state for a radio to hold; the
  button is a verb ("Start from") and the fields are the person's from the moment they are filled. For the same
  reason nothing records which street was used: no key is sent, stored, or shown, the fields don't say "example", and
  the API's `streets` never come back in a save. With no `streets` (an API from before them) the menu is not drawn. The
  menu is off while the controls are (a save on its way). The distance's help says what the distance takes in: "Straight
  across, from the unit to the near edge of the first lane that carries traffic. A sidewalk, a strip of grass, and a
  parking lane in between are part of it." Both examples with parking on both sides are 20 ft for that reason.
- The two directions are a table (`DirectionsTable.vue`, built from `directionRows` in `radarAim.ts`), a compact
  `v-table` with one column for inbound ("Inbound, toward the unit") and one for outbound ("Outbound, going away"), so
  each number sits beside the other direction's. It shows the rows it is given and works nothing out. Its rows:
  - **Angle**, the angle that direction's correction uses (always shown).
  - **Raises speeds**, what the correction raises that direction's speeds by (left out while the angles are typed).
  - **In the beam**, the length of the stretch of road in the beam, and **At 30 mph**, the seconds a vehicle is in it
    ("1.3 s"; the words "30 mph" are fixed, as the API's field is `seconds_at_30_mph`). Both show when at least one
    direction has a stretch (the API gave both its length and its time); a direction without one shows "—" in its cell.
    With neither direction having one, both rows are left out.
  A length in the table has the page's unit only, never the other in brackets, and keeps the page's one format
  (`shown`: one decimal in feet, two in metres, "17.50 m"); the notes' lengths are `both` ("47.2 ft (14.40 m)"). The
  headings may wrap (`text-wrap`), so the table doesn't scroll sideways at 375 px.
- "The radar reads 5.4% low" is no longer shown. It is the same fact as "raises its speeds by 6.7%" seen from the other
  side (a speed read 6.3% low is raised by about 6.7%), so the table keeps the one that says what the correction does.
  The API still gives `reads_low_percent`.
- The lane-by-lane line is `text-body-2` in the secondary color under the table, and "Every lane in a direction gets
  the same correction." follows it, shown only with it (a direction with more than one lane). The steep and outside
  notes are tonal warnings, and the range note a tonal info alert, each a block of its own; the street note is plain
  text, because nothing is wrong with leaving the street out.
- The highlight marks table cells. A number that reads differently in the same place of the same row from the answer
  before is highlighted in its cell (`Marked`, bold). A row that is new, or whose label changed, has both its number
  cells highlighted, since rows are compared by position and a label that moved means a different row. The row's
  label cell is never highlighted, and a load highlights nothing. The comparison is of the text shown (`useMarks`).
- While the angles are typed, the first row reads "Angle, if worked out" (in place of the line "Worked out from the
  angle, they would be 18.9° inbound and 18.6° outbound.") and the Raises speeds row is left out (it describes the
  worked-out correction, not the typed one, so showing it would describe a correction that isn't being saved); the
  beam rows stay, and the lane-by-lane line and the sentence after it go. Typed angles with no angle into the road
  have no `aim`, so there is no drawing and no table: only the two typed fields, and what saving does above Save.
- The speed correction is a row (title "Worked out from the angle", or "Typed: 18.9° inbound, 18.6° outbound") that
  opens to a radio group: "Worked out from the angle" (the default) or "I'll type the angles", which
  shows two degree fields under it, "Inbound angle" and "Outbound angle", each with its direction as its hint (the
  maintainer's choice, 2026-11-30; see the two directions above). Choosing to type starts them from
  `correction.cosine_inbound_deg` and `.cosine_outbound_deg`, the pair a save would write, so the switch alone changes
  no number; going back sends the two as `null`.
- What the radar reports is a row (its title is the two angles, or "No answer yet", "Other angles than saved", or "No
  angles", and it opens itself when the radar gives angles other than the saved ones). It shows `correction.in_force`,
  in plain text, in two parts. The angles: "In force on the radar:
  18.9° inbound, 18.6° outbound." while they agree with the file; with `differs`, a neutral note in their place (a tonal
  `v-alert` with no `type`, as the Cameras page's zone note), "The radar reports 0.0° inbound and 0.0° outbound, not the
  angles saved. It takes them about 10 seconds after a change. If this still shows after a minute, reboot the device on
  the Device page: the radar is set up again when it starts." (the last sentence the maintainer's, 2026-12-01), because
  a difference is ordinary for some seconds after a save. It doesn't say to save again: the file already holds the
  pair, so Save is off for a form nobody touched, and a save that writes nothing doesn't change `config.yml`, which is
  what sets the radar up again; **Check again** reads only what the radar last reported. A reboot starts Node-RED, which
  sets every radar up, and the Device page's **Reboot** is always there. With an answer that holds no
  angles, "The radar didn't report its angles. Its firmware may be older than the speed correction."; with no answer at
  all, "The radar hasn't answered yet.", also a neutral note. A radar that reports one angle only (`differs` is then
  null while that one agrees) shows it and says the other is missing: "In force on the radar: 18.9° inbound. It didn't
  report the outbound angle."; when that one doesn't agree, the differing note names the missing one as "no outbound
  angle" ("The radar reports 0.0° inbound and no outbound angle, not the angles saved. ..."). Then the radar's facts,
  after the angles: "OPS243-A, firmware 1.2.1." (`part_number`, `firmware_version`; a fact the radar didn't give is
  left out, and with none the row has no line for it). The link is not in the row: the last thing in a radar's
  section, outside every fold and shown for every radar, is the paragraph "This radar's other settings are under
  Radar settings on the Device page.", the last words a link to `/device#radar-settings` (a `router-link`; the
  quiet `text-body-2 text-secondary mt-6` sentence the page uses between rows). The slowest speed and the signal
  threshold aren't shown here: they are the Device page's, where they can be changed.
- **Check again** is a text button 44 px tall (`min-height`), in the append slot of the differing note and of the
  no-answer note, top right, as **Try again** does on the page's errors, and after the result's "hasn't confirmed"
  sentence (below). It sends the form as it stands as a dry run, at once (a dry run already waiting goes now instead
  of after its 400 ms), and its whole answer replaces the form's answer, as any dry run's does, so the drawing, the
  lines, and the read-back all come from it. It never loads the page again, so nothing typed is lost. Any dry run
  brings the newest report too, so the read-back also follows each change.
- In the list above Save (see "The list above Save" in "The Mounting page"), a radar whose `writes` entry names one of
  its two cosine keys has a line of its own, after its sensor line: "send TM_RADAR_SERIAL_PORT_00 20.7° inbound and
  20.4° outbound. Inbound speeds rise 5.7% and outbound speeds 5.5%, from now on." The two angles are the
  `correction`'s pair, the one a save would write, shown at one decimal; the radar's name starts the line, even when
  there is one radar, so it reads the same with one radar and with four (the maintainer's choice, 2026-11-30). The
  verb is "rise" or "fall" by the sign of `inbound_change_percent` and `outbound_change_percent`, the number shown
  without its sign; opposite signs say both ("Inbound speeds rise 5.7% and outbound speeds fall 2.0%, from now on."); a
  direction whose change is 0.0 reads "Outbound speeds don't change." (or "Inbound speeds don't change."), and with
  both 0.0, "Speeds change by less than 0.1%." Whether the line shows is the API's rule (`writes` names a cosine key
  only when the pair moves by more than 0.05°), not `correction.would_change`, which no longer decides whether the line
  shows; the page still reads it to count the radars a save waits for. While the form is as it was loaded
  (`untouched`), "The radar isn't set to the correction these values give." follows the angles (the maintainer's
  choice), so the line is there from the first load and Save is on: an angle written by hand, a hand edit of the keys,
  or a pair saved while the radar hadn't said its model all leave the radar on a correction the values don't give, and
  the page says so before anything is changed. The line is plain text: it says what a save does, and nothing is
  wrong. A radar `writes` leaves out has no line.
- After a save that changed a radar's angles, the result beside Save says it: with `radar_answered` false, "Saved. The
  radar hasn't confirmed the new angles yet. That takes about 10 seconds, and longer with more than one radar. Press
  Check again in a few seconds.", which reads as a wait, never as a fault, followed by its own **Check again**, so the
  button the sentence names is always beside it, even for a radar whose read-back shows no note. When a radar whose
  pair changed (its line was above Save) had `range_assumed` and "Worked out from the angle", with an `aim` in the
  save's answer, the result gains "The angles were worked out for the shorter range (60 m). If they change once the
  radar reports its model, this page shows a change to save.", with the 60 filled from that `aim.range_m` (typed
  angles weren't worked out, so they get no such sentence). With a new deployment as well, the radar's sentences
  follow the deployment's, after a single "Saved.". The page then loads the mounting again, as after every save, and
  the reloaded read-back shows the note with **Check again** while the radar catches up.
- The "hasn't confirmed" sentence doesn't wait for a change to the form, as other results do: **Check again** changes no
  field. When a **Check again** answer (from the result or from a note) has, for every radar whose pair the save
  changed (by the dry run before it; when that named none, every radar on the page, since the save can change a pair
  the dry run didn't expect, as when the radar reports its model in between), an `in_force` and `differs` false, the sentence and its button give way to "Saved. The radar has confirmed
  the new angles." (the maintainer's choice, 2026-11-30, rather than "Saved." alone, so the line that said "hasn't
  confirmed" visibly resolves). That reads the answer's `differs`, which the API worked out against the file's pair; the
  browser compares nothing. A radar that gave fewer than both angles has `differs` null, which the API counts as
  confirmed once it answers, but which can't say the angles are the new ones: when every such radar has an `in_force`
  and none `differs`, the sentence and its button give way to "Saved." alone, and the read-back says what the radar
  reported (as built; the review notes had left this result waiting until the form changed, which it never would).
  Only a **Check again** answer can end the wait: any change to the form clears the whole result, as for every save,
  and a dry run is sent only after a change. A range sentence and a deployment's sentence stay as they were.
- What is sent. Every radar's item carries all eleven every time, following or not: the angle, the street's six, the
  tick, `cosine_typed`, and the two typed angles, which are `null` while "Worked out from the angle" is chosen. A field
  nobody touched is sent as loaded, as the lengths are, and the street's lengths go in metres. A camera's item and an
  air-quality monitor's carry none of them, except a camera's own tick (see the next section).
- **Use these values** fills the angle, the street, and the tick; with `previous.cosine_typed` it chooses "I'll type the
  angles" and fills the two, otherwise it chooses "Worked out from the angle" and sends no pair, so the API works the
  pair out again for the range the radar reports now. It opens the rows it fills (see "The help buttons and the rows
  that fold"). The notice names what it fills: "From last time: 12.0 ft up,
  tilted 15°, 30° into the road, pole or sign post, the street's facts, at an intersection", and with typed angles it
  ends "its typed angles: 18.9° inbound (coming toward the unit) and 18.6° outbound (going away)". On a camera it also
  fills the aim of each radar that follows it and has values waiting, and the camera's notice names that radar too. A
  following radar is saved whenever its camera's values change, so filling the camera alone would confirm the radar with
  an empty aim and lose its own last values; filling both keeps one press for one unit.
- Picking a usual mount also fills every radar's angle into the road, following or not, when the mount has one (tripod
  45°, pole 30°); the window mount has none and leaves each angle as it is. The tripod's 45° is steep by the API's
  measure (`aim.steep`), so picking it shows the steep note at once, and that stays (the maintainer's choice,
  2026-11-30): the note is as true of a tripod, and the pole's 30° doesn't show it.
- The list names a changed angle into the road as it names a heading ("start a new deployment for
  TM_RADAR_SERIAL_PORT_00: angle into the road 20° to 35°."); the street's facts, the tick, and typed angles never count
  for the question, and the list names the street's facts and the box in words only ("the street's facts", "the
  intersection box"), with no values.
- A refused radar field shows the API's sentence under it, as the five do; a refused count, side, or tick under its
  group.

Where each number comes from (the page works none of them out):

| Shown                                             | From the answer                                              |
|---------------------------------------------------|--------------------------------------------------------------|
| "If the aim is 5° off, speeds are about 3% off."  | `aim.error_percent`                                          |
| A direction's angle and "Raises speeds"           | `angle_deg`, `raises_percent` of `aim.inbound` or `.outbound` |
| "In the beam 47.2 ft", "At 30 mph 1.1 s"          | the direction's `stretch_m`, `seconds_at_30_mph`             |
| Each lane's left-over                             | `aim.lanes[].left_over_percent`, by the lane's `kind`        |
| "differ by up to 43%"                             | `aim.spread_percent`                                         |
| "aim the unit 55°", "set it 9.7 ft (2.95 m)"      | `aim.advice_angle_deg`, `aim.advice_distance_m`              |
| "reads as 36% of its speed"                       | `aim.cross_percent`                                          |
| What the street lacks                             | `aim.street_missing`                                         |
| Whether the range note and its line after a save show | `correction.range_assumed`                               |
| "the shorter range (60 m)"                        | `aim.range_m` (it is 60 whenever the note shows)             |
| The typed fields' starting values                 | `correction.cosine_inbound_deg`, `.cosine_outbound_deg`      |
| "Saving raises ... by 5.7%"                       | `correction.inbound_change_percent`, `.outbound_change_percent` |
| Whether the radar's line shows above Save         | the sensor's `writes` entry names a cosine key               |
| "In force on the radar: 18.9° inbound ..."        | `correction.in_force`, and `correction.differs`              |
| "hasn't confirmed the new angles yet"             | `radar_answered`; replaced after `differs` false             |
| 5°, 30 m, 10 seconds, a minute, 30 mph, 0.1%       | none: fixed words in the sentences (below)                   |

The fixed numbers are not answers but part of what a sentence means. `error_percent` is by definition the error for an
aim 5° off, and `seconds_at_30_mph` the time at 30 mph, so the 5° and the 30 mph name what the answered number is; 30 m
is how far the API's search for a distance goes; the 10 seconds and the minute describe how often the radar is set up;
and 0.1% is the rounding of a change the API gives to one decimal. They are written into the sentences, not read, and a
change to one in the API would change the field's meaning, and so the sentence, in the same pull request.

The words are the maintainer's: a choice he has made is marked as his, and every other sentence above is a proposal
awaiting his read.

As built: the radar's part is its own component, `RadarAim.vue`, because the page would otherwise have reached about
1,300 lines; the page keeps the form, what is sent, the dry run, Save, and the list above it (`SaveList.vue`), and the
part shows the form and emits what was typed or chosen, as the dial does. The sentences are functions in `radarAim.ts`,
which formats the answered numbers (one decimal, a length in both units; the sign read for "rise" or "fall" is in
`saveList.ts`) and works none out. The list above Save sits inside Save's block, under its one rule, so it reads as part
of the save. Whether steep shows is `aim.steep` alone, so the tests give the answer's word on steep at any angle and
assume no threshold. The entry chunk is 807.39 kB (263.63 kB gzipped), up from 784.01 kB (256.54 kB) with the road from
above built and not yet used.

The radar's part was checked in fake mode at 375 px and 1280 px wide: an angle with no street, the street with the
drawing (a pole, two lanes inbound and one outbound), a steep angle (the tripod), lanes outside the beam with neither
advice, typed angles, the line above Save after a change and on first load (an angle written into the fake's
`config.yml` by hand), a save the radar confirmed, and the read-back with `TM_CONTROL_FAKE_RADAR` `late` (the result
waits, the read-back differs, and **Check again** leaves both), `silent` (no answer, and the 60 m note, since the radar
never said its model), and `no_angles` (the note, and a save that ends at "Saved.").

- The lane counts' labels, "Inbound lanes (coming toward the unit)" and "Outbound lanes (going away from it)", were cut
  short at 375 px, because Vuetify's group label is one line with an ellipsis. They are the group's `label` slot now,
  with Vuetify's `text-wrap` class, and wrap onto a second line.
- The lines above Save first had a rule of their own over Save's, two rules where the sketch has one. They are inside
  Save's block now, under its rule.
- Looked at and kept: the street's panel spans the column at 1280 px while its fields stay 20 rem, as the Location
  page's panels do; the neutral notes' **Check again** sits at the top right and the sentence wraps beside it, as
  **Try again** does; a long result ("Saved. The radar hasn't confirmed ...") wraps under Save, with its **Check again**
  under it; and with one lane outside, the direction with no stretch drops its last sentence, and while typed its line,
  so "Outbound (going away from the unit)" stands alone.
- The side's **Not set** (added after the review, 2026-12-01) was looked at in fake mode at 375 px and 1280 px, as
  loaded, after "the near side", and after **Not set** again. It adds one row at the foot of the street's panel, under
  "the far side", and nothing else moves; at 375 px each choice is its own line, as before. As loaded it is the one
  chosen, so an empty side no longer shows as a group with nothing chosen.

Defaults rejected for the radar's aim:

- A second page for the radar: its aim depends on the height and tilt on this page (a following radar's on its
  camera's), and one save with one question keeps a move and its new aim in one deployment.
- A slider for the angle: 0 to 89 under a fingertip is a few degrees a pixel, and the angle is measured and typed, like
  the tilt.
- A button that applies the correction apart from Save: it would be a second way to change the radar, without the
  question that a changed angle asks. The effect of saving is stated above Save instead.
- The percentages worked out in the browser: the API works them out, and two copies would drift.
- Loading the page again to check the radar: it would throw away what was typed. **Check again** sends a dry run.
- A dialog for the street: it would hide the drawing that the facts change.
- A number field for the lane counts: a phone's keypad for a choice of four, and a 4 or a 1.5 to refuse.
- A select for the example streets: a select shows the value chosen, and nothing here is a chosen value. The fields
  hold the numbers the person ends up with, edited or not, so a select would keep saying "Business street" over numbers
  that no longer are. A radio group would do the same, and take up three rows of a phone's screen.
- Recording the kind of street: it would be a fourth fact about the street that nothing reads, and it would come to say
  "business street" of a road whose numbers were all changed. The numbers are the record.
- Filling the width of a parking lane in as the distance: the distance is to the first lane that carries traffic, so
  a parking lane in between is part of it, and the example numbers (20 ft with parking on both sides) already count it.
  The page doesn't ask for a parking lane's width, because the API has no field for one and the distance is the one
  measurement a person can take with a tape.

#### The intersection tick, and the zone advice

On the Mounting page the tick is a checkbox in the radar's Intersection row, after the street's row: "This view takes
in an intersection", sent as the radar's `intersection`. The row's title says "Yes" or "No", and the row opens itself
when the box becomes ticked (see "The help buttons and the rows that fold"). It sits with the radar because the rule
it changes is about the radar's speeds: at an intersection a radar speed goes only to an event that entered `zone_radar`
and moved the way the radar saw. The API copies a radar's tick to each camera that names it, so one box covers the radar
and its cameras. The box starts as the API reads the radar, which is ticked when its own block or any enabled camera
that names it is. So a radar ticked only through its camera starts ticked, and unticking it sends the radar's
`intersection` as false; the save then writes that to the radar and to its cameras.

- The note sits under the box in the secondary color, always, as the box's help, because a person deciding whether to
  tick needs it (the maintainer's choice, 2026-11-30): "Point the unit along one street, the one your zones count, and
  enter that street's angle and lanes. Traffic on the cross street and turning vehicles are still picked up, at the
  wrong speed, and a reading can land on the wrong vehicle. Ticking this records it, so anyone using the data knows."
  With an aim, one more line: "At this angle a vehicle crossing at a right angle reads as 36% of its speed."
  (`aim.cross_percent`).
- A camera whose `radar` is `null` has a box of its own, in an Intersection row at the end of its section after the
  side view, with the note's last sentence under it, sent as the camera's `intersection`.
- A camera whose `radar` is set (an enabled radar serves it, whichever camera that radar's `camera` names) has no box,
  sends no `intersection`, and shows the line "Its radar's section says whether this view takes in an
  intersection." The API ignores such a camera's own tick, so a box there would do nothing.
- An air-quality monitor has neither.
- A usual mount with the tick (the window) ticks each radar's box and each box of a camera with no radar; a camera a
  radar serves gets it through its radar at the save. A mount without the tick leaves every box as it is.
- The tick never counts for the question and is never listed in it.

On the Cameras page, a row whose `intersection` is true has the zone advice under its zones lines (after the zones line
and the other zones), as a compact tonal `v-alert` with no `type`, like the zone-name note: neutral, because nothing is
wrong, and quieter than an issue box. It leads with one line and lists three:

```text
+--------------------------------------+
| picam_h265                           |  the row's header
| Recommended zones present: ...       |  the zones lines
| +----------------------------------+ |
| | This view is recorded as an      | |  the advice: a neutral note
| | intersection. For the radar's    | |
| | speeds to belong to one street:  | |
| | - Draw zone_near, zone_far, and  | |
| |   zone_radar on the street the   | |
| |   unit points along, ...         | |
| | - Give zone_radar the lengths of | |
| |   its sides in Frigate, ...      | |
| | - Zones on the crossing's legs,  | |
| |   for turning counts, get no ... | |
| | [Show the example]               | |
| |   (the picture, when shown)      | |
| +----------------------------------+ |
| [Reference picture]                  |  the row's buttons
+--------------------------------------+
```

- **Show the example** is a text button 44 px tall (`min-height`) at the end of the note; it opens the picture in place,
  under the button and inside the note, at the note's width, and becomes **Hide the example**. Its `aria-expanded` is
  true while the picture shows, so a screen reader says whether it is open. The picture is a `v-img`
  with its `max-width` prop at 600, its own width, so on a wide screen it isn't enlarged past it; no CSS. In place,
  because the picture illustrates the lines just above it; a dialog would cover them. `hasBody(row)` counts the advice,
  so a row with only the advice below its header still opens.
- The picture is an image file, `intersection-zones.svg` beside the page, a byte-for-byte copy of the docs' picture
  (a test compares the two), shown with `v-img` from the address Vite gives for an import of the file. Not a
  component: a second copy of its markup would drift from the docs', and the test can only hold two files the same.
  The `v-img` is in the page only while the example is shown, so the 10 kB picture loads only when asked for. Its
  `alt` is the setup guide's text for the same picture. It has its own light background, so it reads on the dark page
  as a card would.
- The advice shows whenever the row is recorded as an intersection, with or without a radar, as the setup guide shows
  it always; its first line speaks of the radar's speeds because that is what the tick changes.

The words on both pages are the maintainer's: a choice he has made is marked as his, and every other sentence is a
proposal awaiting his read.

Defaults rejected for the tick and the advice:

- The tick on the Cameras page: it is a fact about how the unit is mounted, saved with the deployment and asked with
  the rest of the mounting, and on the Cameras page it would be a second place to set it. That page shows the advice
  the tick calls for.
- A box on every camera, even one a radar serves: the API ignores that camera's own tick.
- The advice as a warning: nothing is wrong at an intersection; the advice is how to draw the zones there.
- The picture always open: it is about 840 px tall at its own width and would push the row's buttons off a phone's
  screen on every visit.
- The picture as a Vue component, drawn with the theme's colors: a copy of the docs' picture that a test can't compare.

The tick and the advice were checked in fake mode at 375 px and 1280 px wide (the tick on the radar, with its note and
the cross-street line; a camera a radar serves; the Cameras page's advice closed and open). The fake device's camera
has a radar, so a camera's own box and a camera's recorded tick are covered by tests only.

- Looked at and kept, before the rows: the tick sits right after the street's panel, above the drawing, and its note
  and the cross-street line read as one block of secondary text under the box at both widths. A served camera's line
  closes its section, under the side view, as a plain secondary sentence.
- The picture reads on the dark page: it keeps its own light background, so it looks like a card, with the zone names
  and the beam clear at 1280 px, where it is 600 px wide. At 375 px it is about 270 px wide, and the zone names are
  small (about 6 px); they can be read, and the picture is the docs' own, so a larger text goes into both files if
  the maintainer wants one.
- The picture sits under the button inside the note, so the lines it illustrates stay in view above it; at 375 px the
  note's own padding leaves the picture a little narrower than the screen.

#### What the bench changed, 2026-12-02

The maintainer used the page on a unit with a radar, on a phone (Android Firefox). Every save did what it should; what
he asked for is about reading the page. The wider clean-up he also asked for (fewer words, and what each change does to
the unit and the data) is a design of its own, later; these are his specific points.

- **Two angles on one page got mixed up.** He typed the angle into the road into the heading's field, then pressed the
  dial's **Not set** meaning the street's side. The dial's label on the Mounting page is now "Which way it faces
  (heading)", the word the deployments use, and its button is **Clear**. Clear is an action, not a state, so it is an
  outlined button that is off while there is no heading (nothing to clear), with no `aria-pressed`; the words under
  the dial still say "Not set." The field's rule is unchanged: an empty field changes nothing, only Clear clears.
- **The side's third choice** read "Don't know (with lanes both ways, only the angle into the road is used)" after
  the bench. At the re-bench the maintainer asked that it also name the road with one lane both directions share,
  and say that one angle is used: it now reads "Don't know, or one shared lane (both directions use one angle, the
  angle into the road)". A shared lane is entered as one lane each way with this choice, and the API then works the
  pair from the angle alone. With lanes one way only the side isn't needed and the street is used whichever is
  chosen, so a one-way street has no word of its own here (his choice of the two proposed).
- **Empty is not 0.** He meant to clear the angle and saved 0, which with the street set still corrects (the lanes are
  off to the side), so the radar took 6.5° and 8.5°. The angle has a **Clear** button beside it, like the dial's:
  outlined, 56 px tall to line up with the field, off while the field is empty. The field and the button sit in one
  row (`d-flex align-start ga-3`), the field growing up to its 20 rem, so at 375 px both fit on one line. The help
  says the difference after "90 is straight across.": "Leave it empty for no correction: speeds stay as the radar
  reads them. 0 is an angle too: with the street filled in, it still corrects for lanes off to the side."
- **Save under the browser's bar.** On Android Firefox, with its address bar at the bottom, Save sat under the bar at
  the end of the page; desktop Firefox and the hotspot's sign-in window don't have the bar. The app's shell has no
  fixed height and no inner scroller (`App.vue`: the document scrolls; Vuetify's `.v-application__wrap` only has a
  `min-height` of `100dvh`), so nothing in the layout holds the page's end up; Firefox for Android can leave the
  bottom of a page behind its bottom toolbar (Mozilla's bug 1921339 is about exactly that). The fix is in the shell,
  so it covers every page whose last control is at the bottom: below `md` the page's container has 64 px of room
  under it (`pb-16`, from `pb-6`), more than the bar's height. From `md` up it stays as it was.
- **What Save waits for.** A save that changes a radar's angles waits up to 20 s for the radar to answer, and only the
  spinner showed. While such a save is on its way, a line in the result's place beside Save says "Waiting for the
  radar to confirm the new angles…" ("radars" with more than one), as a `role="status"` line. A save that changes no
  radar's angles shows no line.
- **A note far below its cause.** With a steep aim, or a lane outside the beam, the warning is under the drawing, a
  phone's screen or two below the angle. Under "If the aim is 5° off …" a short line in the warning color names it
  and links to it: "This angle is steep: see the note below." and "A lane is outside the beam: see the note below."
  Each is a link to its alert (an `id` from `useId`, `tabindex="-1"`); a press scrolls the alert into view and moves
  the focus to it, without a change to the address, which the router would read as a new page.
- **The tick.** Once a box is ticked (a radar's, or a camera's own), a line under its note says "Once saved, the
  Cameras page shows how to draw the zones at an intersection.", "Cameras page" a link. "Once saved" because the
  Cameras page reads the saved tick, and leaving this page drops what wasn't saved. When the line appears after a
  tick, it is highlighted as a changed number is (below), so the eye finds it (the re-bench); a load
  doesn't highlight it.
- **What changed, and when.** The page works the numbers out again 400 ms after each change, and nothing showed it.
  - The numbers in the directions table, and in "If the aim is 5° off …", are bold (`font-weight-bold`), so they
    stand out from the words around them.
  - After an answer, a number that reads differently from the answer before is highlighted in the warning color, at
    30%, for 3 s, then fades out over 2 s (1.5 s and 1 s at the bench; at the re-bench the
    maintainer found them gone before a phone was scrolled to them); a line that wasn't there before, or whose words changed, is highlighted
    whole, and so is a line above Save. A load (the first, and the one after a save) highlights nothing. The highlight
    compares the text the page shows, line by line and number by number: it changes nothing but a background, works
    out no value, and holds no rule of the API's. With `prefers-reduced-motion` the fade is off: the highlight shows
    and goes, and nothing moves in either case.
  - The angle's help ends with "The numbers below are worked out again after each change.", and under the field
    "Working it out…" shows while a dry run waits or is on its way. It isn't a live region:
    read out after each key, it would talk over the typing.
  - While the angles are typed, under the two fields: "What the typed angles do to speeds is shown just above Save."
    The table's first row then shows the worked-out angles, which don't follow the typing. The bench's
    words ("While the angles are typed, only the line above Save changes with them.") read awkwardly and didn't say
    where to look (the re-bench); the line above Save does change as the angles are typed, before any save.
  - No button to work it out again: the page already does it after every change, and **Check again** is the button
    that asks for the radar's newest report. A second button would do what happens anyway.
- **The camera's notice after a move back** (his item 10, not seen on the bench): a test holds that a camera a ticked
  radar serves, whose last values are its heading and the tick only, shows no "From last time:" line.

The highlight needs one more small scoped style block, in `Marked.vue`: one element (a `span` by default, the tick's
line a `p`) with a background in the warning color at 30% while it is marked, which fades out when the mark goes, and
no transition with `prefers-reduced-motion`. `MarkedLine.vue`, the component that draws a line of words and numbers,
draws each part with it. Vuetify has a background class for each color but none at a share of one, and no fade for
a background.

#### A place's reference pictures

The pictures a place has kept are in its panel, under its deployments (`PlacePictures.vue`, with the review step in
`PictureReview.vue` and the words and addresses in `pictures.ts`), because a picture belongs to a place and is deleted
with it. Each row shows both views at a width where a person can be seen, one above the other at the column's width,
never as a thumbnail, because the list is also where an administrator decides what to delete. A row says when the
picture was taken, which camera, and why (`reasonWords`), then its mark: a `person` is a tonal warning and an
`unchecked` picture tonal information (`markLine`), and a clear picture has no line. The note on the first picture after
a restart (`restartNote`) is plain text under the reason, never an alert, and never changes the mark's line.

A download is one picture, so the review step shows one pair and its tick, "I have looked at both views", starts off
every time the dialog opens or its picture changes; Download stays off until it is ticked. The tick can't be set until
both views have loaded (the box's hint says so), and a view that fails to load shows an alert and keeps the box and
Download off, because the tick is the only step between a stored picture and its leaving the device; the two images
load at once for that reason, where the list's are lazy. A `person` picture's
warning sits above the views, where it is read first, and the restart note under them. The location box is the
Cameras page's, started on when the place has a point and off, with a hint, when it has none. The dialog closes when
the zip is saved, so the next download starts with a fresh look. Both views, the mark's line, the failed-view alert, and
the restart note are `PictureViews.vue`, which keeps no tick and says through `v-model:ready` and `v-model:failed`
what the views did; the Sharing page's review of many pictures (below) is built on the same part.

The list's images are plain `<img loading="lazy">` on the device's addresses (`/api/v1/pictures/{id}/clean.jpg` and
`zones.jpg`), authorized by the session cookie, and the page keeps no copy. The Location page asks for a place's
pictures when its panel opens, as it does the events, and reads them, the places, and so the counts again after a
delete or a keep. The count above the places is the sum of the places' own counts. A delete shows the API's message
beside the row it was for, and a load that fails says why in the section, so a place with a list that couldn't be read
isn't called empty. Deleting a place deletes its pictures, so its confirmation says how many go with it. The place in
use offers **Take a reference picture** for each enabled camera, which opens the Cameras page's dialog; its **Keep on
this device** sits beside Save the zip after a take at a place, and a take with no place has no such button.

The pictures were checked in fake mode at 375 px and 1280 px wide, with one picture of each mark (the fake Frigate
tracks a person with `TM_CONTROL_FAKE_PERSON=1`, and a camera whose detection is off gives the unchecked mark; none
makes a picture "after a restart", so that note is covered by tests only). The Keep line sits under the dialog's
buttons, outside the part that scrolls, so it stays in view at 375 px with the buttons it explains. The location box
in the review hides the empty space under it when the place has a point, so the two boxes sit together; the hint
stays for a place with none. Looked at and kept: a row's two views stacked at the column's width make a long list, which
is the point of the list (a person has to be seen); the browser loads a row's pictures only when it nears the screen.

#### Keeping pictures at a place

The device can take a place's reference pictures by itself, after a deploy and after a camera's mounting or its setup in
Frigate changes. Where that happens is the place's choice, and the page asks for it in two spots.

- **The box is in the deploy review** (`DeployReview.vue`, "Keep reference pictures at this place", after the line that
  says what is shared). The review is the one step that says what will be recorded from now on, so the choice belongs
  with the other recordings. It starts at the place's last choice (`keep_pictures`), so a place deployed again keeps
  none, or keeps them, knowingly. Deploy sends the box's value whichever way it is set, and the box is off while the
  deploy runs, like the rest of the review. Two plain lines under it say when the pictures are taken, that they show the
  street, and that they stay until they are deleted.
- **The switch is with the pictures, not with the place's buttons** (`PlacePictures.vue`, the place in use only),
  because it is about them. A line says whether the device keeps pictures, and one button turns it the other way:
  "Keep pictures here" sends the request at once, since it deletes nothing; "Stop keeping pictures" asks first.
- **Turning it off never deletes unless the box is ticked.** The question says the device takes no more and how many it
  has, which stay, and offers "Delete this place's pictures too", unticked every time it opens, so deleting is always a
  choice made then. A place with none stored has no such sentence and no box. The confirm button is the primary color,
  because turning it off deletes nothing, and turns the error color while the box is ticked, because then it does.
- **What waits is a line per take, in plain text** (`waitingLine` in `pictures.ts`), above the buttons, from
  `GET /pictures` (`waiting`), read again with the list. A take is named by the camera's key, as the pictures are. The
  times in the lines are the device's rules (10 minutes, 5 minutes, 10:00 to 14:00), written as it keeps them; the page
  works none of them out. They are not alerts: nothing is wrong while the device waits for a person to leave the view.

#### What the screenshot review changed

The page was checked in fake mode at 375 px and 1280 px wide, with a used place opened, the coarser precision
chosen, and the delete confirmation open. The corrections, the far-move confirmation, and the import's preview and
result were checked at the same widths. The place form, the review, and the result were checked at the same widths.

- "Deployments" was both a fact (the count) and the list's heading. The heading now carries the count,
  "Deployments (2)".
- A deployment that started and ended on the same day repeated the date. The end now shows the time only.
- The deployments ran together; they're further apart now.
- The precision's paragraph said the exact location "stays on this page", which isn't where it's kept. It now says
  "kept only on this device, outside the database", and a line under the checkbox says what happens without it.
- At 375 px the review's "Stored in the database: 45.0, -122.0" broke between the two numbers, which read as two
  values. The pair now stays on one line.
- "Correct heading" (it was "Correct bearing") was a small button, in smaller type than the "Facing N" beside it.
  It's the normal size now.
- At 375 px the import's example header broke inside a sensor's name; it now breaks only after a comma. The preview
  appeared below the fold, with Preview and Import scrolled away; the dialog now scrolls its content instead.

After the first bench runs, the page was checked again in fake mode at 375 px and 1280 px wide, with a deploy history
on one place, the precision panel open, and No location stored chosen:

- The precision sat between the card and the places, pushing the places off the first screen for a setting most devices
  never change. It moved to the end, with its choices closed and the current one in the panel's title. A first version
  put the whole section in the panel and a note under the card; the header and the reason read better together, in view.
- A flat list of four deployments with four dates read as four events. They're grouped by deploy now.
- "Deploy here" on a place the unit had already used, or on the one it's at, said the wrong thing. The button now
  follows the status.
- "Also round the rows" read wrong for No location stored, which removes the location. It has its own words now.
- `column-gap-2` isn't a Vuetify class, so the deployment line's gap came only from its button's padding. It's `gc-2`
  now.

Headings in degrees (checked in fake mode at 375 px and 1280 px wide: the card for the place in use, a deployment's
line with Correct heading and its dialog, the deploy review, the place form, and a pick opened on a measured heading):

- At 375 px the review's row, "Was NE (40°), now" and its pick, squeezed the pick to "NE (4..." because the words
  don't wrap. The row wraps now, so the pick drops under the words on a phone and stays beside them on a wide screen,
  and the pick is wide enough for "NE (40°)" (11 rem, not 9).
- Looked at and kept: a pick on a measured heading lists it first and again by its point below ("NE (40°)", then
  "NE"), so a person can see that choosing NE changes the heading to 45. It stays listed after a point is chosen,
  so a tap on the wrong point can be undone without Cancel.

The map pin (checked in fake mode at 375 and 1280 px wide, with the real map: the form with its button, the picker
with and without a pin, the failure message, the hotspot sentence, and the warning; the marker was tapped and dragged
and the picker closed mid-fade, in a real browser):

- Tapping the marker moved the pin a little, because the tap also reached the map's own click. A tap on the marker is
  ignored now. Dragging it, and tapping the map beside it, still move the pin.
- The map was removed the moment the dialog began to close, so the dialog's body collapsed while it faded. The map
  now stays until the dialog has left.
- On a phone the failure's alert grew to fill the dialog, and with a first fix squashed to a sliver, because a
  Vuetify alert sets its own flex size and the dialog's body is a column. The alert sits in a block of its own now.
- The failure still said "Tap the map to place the pin" under the message. With no map, that line is gone.
- The sentence on the hotspot and the warning about decimals sat tight under the field's hint and read as more of
  the hint. They have more room above.
- The keyboard could still rotate the map (shift with the arrow keys); that is off now too.
- Looked at and kept: "Use this point" with no pin is dim, as every disabled button is; the line under the map says
  what to do.
- Looked at and kept: the map is light on the dark theme. It is the map's own style, and the library's attribution
  stays as it draws it.

The Mounting page's way in (checked in fake mode at 375 and 1280 px wide: the place in use's card with the notice of
last time's values, its panel with a running and two ended deploys, and the deploy review's result after a deploy back
to a place used before):

- Looked at and kept: at 375 px "Correct heading" on an ended deployment drops under its line, which now carries the
  height and the tilt too; on a running one, "Mounting" still fits beside "Facing SE (120°)", since a move records none
  of the four.
- Looked at and kept: the card's notice is a tonal warning inside the card, so it reads as part of the place in use,
  and its Mounting button is outlined, as the deploy result's is; the place's own panel has the filled one.

#### Defaults rejected

- A data table of the deployments: see above.
- A select for the precision: three choices read better side by side, and the current one shows without a tap.
- A strict accordion: comparing two places needs both open.
- Icon-only actions in each panel: each button names what it does.
- Separate latitude and longitude fields: a pasted pair would have to be split by hand, and two fields are where the
  wrong order goes unnoticed.
- A table for the review (sensor, before, after): its columns don't fit 375 px, and "New deployment starts" is a
  sentence, not a cell.
- Showing the deployment ids before Deploy: they don't exist until Node-RED starts the deployments, and the review is
  about consequences, not ids.
- Closing the review on its own after a deploy: the ids are what an admin may need to copy, and the warning that
  Node-RED hasn't reloaded must stay until it's read.
- A table for the import's preview: a sensor column per sensor doesn't fit 375 px. Each place is a short list item,
  as the deployments are.
- One Import button that previews and imports in one go: the preview is what lets an admin catch a wrong column
  before anything is created.
- OpenStreetMap's own tiles: its usage policy is for light use, not for an app that every install's phones would
  ask. The install names a source in the manifest, which a site can change.
- An address search on the map: it would send an address, which is exactly what a private place is, to a search
  service. A pin picked on the map needs nothing typed.
- Tiles kept on the device for offline use: the unit would store and update a map, on a card that is for its data,
  to serve a page used a few times; and a phone with no internet can type or paste a point.
- A map on the hotspot: the phone has no internet there, so the map could only fail. One sentence says so instead.

### Network

For everyone who is signed in. The page answers "how do I reach this unit, and what is it connected to", which a
person at the roadside needs when the phone has to join the unit's hotspot or someone has to find it on a router's
client list. It shows names, hardware (MAC) addresses, and IP addresses, which are exactly the things typed into
another device, so every one has a Copy button. The Device page carries a short summary of the same facts.

```text
+----------------------------------+
| Network                     (h5) |
| (!) The network state couldn't   |  only when NetworkManager did
|     be read ...      [Try again] |  not answer; then only the names
| This device                 (h6) |
| Name                             |
| tm-ab12                   [copy] |
| Local name                       |
| tm-ab12.local             [copy] |
| Ethernet                         |
| Connected                        |
| MAC address                      |
| 2C:CF:67:00:AB:11         [copy] |
| IP address                       |
| 192.168.1.57              [copy] |
| Gateway                          |
| 192.168.1.1               [copy] |
| DNS server                       |
| 192.168.1.1               [copy] |
| Wi-Fi                            |
| On its hotspot (TM-AB12)         |
| MAC address ...                  |
| Internet                         |
| Not reachable                    |
| Hotspot                     (h6) |
| State                            |
| On                               |
| Name                             |
| TM-AB12                   [copy] |
| Name hidden                      |
| No                               |
| Address                          |
| http://10.42.0.1/                |
| http://tm-ab12.local/            |
+----------------------------------+
```

- Label above value, as on the other pages. A link's details (MAC, IP, gateway, DNS) sit under the link's own line
  as the same label-above-value pairs, indented by a left border so they read as belonging to it. One column at every
  width: a MAC address and an IPv6 address are too long for two columns at 375 px, and the value wraps (`text-break`)
  rather than push the Copy button off the screen.
- Copy sits right after the value, on the same line, so the tap target is next to what it copies. Its label says what it
  copies and where it belongs ("Copy Ethernet MAC address", "Copy hotspot name"), because a screen reader hears the
  button without the text beside it. A check replaces the icon for two seconds. When the browser refuses, "Select the text to copy
  it." appears beside the button, as the Device page's diagnostics do when they show the text in a box.
- The lines are plain words from `summary.ts`: "HomeNet, signal 72%", "On its hotspot (TM-AB12)", "Joining a
  network", "Not connected", "Switched off". The internet line is "Reachable", "Not reachable", "Needs a sign-in
  page", or "Not checked yet". The words live in one place, so the Device page's summary and this page can't differ.
- A unit without Ethernet shows no Ethernet row. A unit without a built-in radio says "No built-in Wi-Fi radio".
  When NetworkManager didn't answer, both would be wrong (they only mean "none found"), so the page shows the names
  and the warning, and nothing else.
- A viewer sees the hotspot read-only (state, name, whether the name is hidden, the addresses) with "An administrator
  can change the hotspot here.", and never a password or a control. An admin sees the settings below instead.
- The Device page appends one line per connected link ("Ethernet", "Wi-Fi") to its card and a "Network details" link
  to this page. If the network state can't be read, the card is the same as before: the summary is an addition, never
  something the page waits for or fails on.

#### The page's layout: one screen

On a laptop the page has to fit one screen, and the part people come for is the Wi-Fi networks and a join, not the
unit's addresses or the hotspot's settings. So This device and Hotspot are folded panels (`CollapsePanel.vue`) side by
side in one `v-row`, each in a `md="6"` column (one column below `md`), and Wi-Fi networks is full width below them and
never folds. The join card stays above all of them, also never folded: it carries the countdown and its buttons.

```text
| Network                     (h5) |
| [join card, when there is a join]|
| +-----------------+ +----------+ |  md and up: two columns
| | This device   v | | Hotspot v| |  folded: a summary under the title
| | tm-ab12.local   | | TM-AB12  | |  This device: the .local name and the addresses in use
| | 192.168.1.57, ..| | Fallback | |  Hotspot: its name, or "Hotspot off"; under the name, the
| |                 | | only. ...| |  fallback line while the unit is on a Wi-Fi network
| +-----------------+ +----------+ |
| Wi-Fi networks              (h6) |
```

- Both panels start folded on every visit and nothing is remembered between visits: a remembered "open" would hide the
  summary the next person expects, and a stale choice is worse than one more tap.
- The panel's heading is the page's `h2`, and the button that folds it is inside the heading, as in the accordion
  pattern. `v-expansion-panel`'s title is a button with no heading around it, which would take "This device" and
  "Hotspot" out of a screen reader's list of headings, so the panel is a small component of its own made of `v-card`,
  `v-btn`, and `v-expand-transition`. Its content stays mounted while folded: a job started in the panel and its notice
  go on, and the page can open the panel when they have news.
- A folded panel never hides something that needs attention. The Hotspot panel opens itself when a change it made starts,
  and again when that change ends with a failure, an unreported result, or a refusal, so the device's words are on screen;
  a folded panel that holds such words shows a warning mark ("Needs attention") beside its title. The person can fold it
  again. This device has nothing of that kind, so it opens only when asked. A join's lock message is not news: the card
  above it says what is happening, so the panels stay folded under a join.
- An anchor in the address opens its panel and scrolls to it: `#this-device`, `#hotspot` (and `#wifi-networks`, which
  only scrolls), below the app bar (`scroll-margin-top`, as on the Device and Detection pages). The Status page's "Set a
  password" fix for a hotspot with no password links to `/network#hotspot` (`SET_A_PASSWORD` in
  `modules/network/checks.py`), so an admin lands on the open panel with the password row. The Device page and the join
  banner link to plain `/network`.
- The summary is two lines at most (the fallback line may wrap in a narrow column): the unit's `.local` name, then the addresses in use (the cable's when it is
  connected, the Wi-Fi's when it has one), then for Hotspot its name or "Hotspot off". Hotspot's second line is the
  fallback line ("Fallback only. This unit is on HomeNet.", grey like This device's addresses), shown only while the
  unit is on a Wi-Fi network and the hotspot is on, because then the hotspot isn't on air and the name alone reads as if
  it were. A unit without a hotspot has no panel, only the sentence that says so.
- Open, the Hotspot panel then starts with one grey sentence on when the hotspot would start and how the unit gets
  back to a network (`fallbackNote` in `summary.ts`; the 5 minutes is `tm-network-retry`'s timer, and the minute is
  NetworkManager's, measured at about 75 seconds). It is grey text, not a `v-alert`, and it neither opens the panel nor
  sets its warning mark: it describes how the unit normally works, and an alert on this page means something needs
  doing.
- Viewers get the same panels, with the read-only facts inside and no control but the heading's own button.

#### The hotspot's settings (admins)

```text
| Hotspot                     (h6) |
| (o-) Hotspot on                  |  switch; off asks first
| Name                             |
| TM-AB12 [copy]          [Change] |
| Password                         |
| ••••••••          [Show] [Change]|  Show asks the device, Hide forgets
| (-o) Hide the name               |  switch; asks first
| Address                          |
| http://10.42.0.1/                |
| http://tm-ab12.local/            |
| (i) Saved. The hotspot restarted.|  the job's result, kept after it
| A hotspot on a pole is visible ...|
+----------------------------------+
```

- Every change is `POST /network/hotspot`, which starts a root job that restarts the hotspot, and the page follows
  the job. One change at a time: every control is disabled while a job runs, and an alert says what is happening.
- The password is fetched from the device (`GET /network/hotspot/password`) each time Show is tapped, and dropped on
  Hide or when anything changes. The row shows dots otherwise. A hotspot without a password says "None. Anyone nearby
  can join." and offers "Set a password" in place of Show and Change.
- The new name and password are typed into a dialog (`HotspotField.vue`). The field shows what is typed, and there is
  no second field to type it again: a hidden field typed twice protects against a typo the person can't see, but on
  a phone at the roadside the person is about to write the password down and give it to every phone, so seeing it
  once is the better check. The dialog itself is the confirmation: it says to write the password down and that every
  phone must rejoin, and its button names the action ("Change name", "Change password", "Set password"). The button
  stays disabled until the rules pass, and the rule's message appears under the field.
- The rules are the API's, repeated in `rules.ts` so a bad value is refused before the device is asked, with the
  API's words: a name is 1 to 32 bytes of UTF-8 (counted with `TextEncoder`, so accents and emoji count more than
  one) with no control character and no space at either end, and a password is 8 to 63 printable ASCII characters
  with no space at either end. The API checks again and its 422 message would show in the page's alert.
- The warnings come before the change, in the dialog the change goes through. A name or password change warns only
  while the hotspot is up ("The hotspot restarts, and phones on it are disconnected. Each phone must rejoin by
  hand."). Turning off, hiding, and showing the name again ask in a confirm dialog; turning on does not ask. Turning
  off says the unit has no wireless way in without its Wi-Fi network and needs an Ethernet cable. Hiding says the
  hotspot can still be found by scanning and that Android needs the network added by hand with Hidden network ticked.
  When the page was opened over the hotspot (`session.status.hotspot`), every warning that applies ends "You're on
  the hotspot now, so this page stops answering when you save." A long warning is split into paragraphs
  (`ConfirmDialog` and `HotspotField` start a paragraph at each line break).
- Losing the unit is expected. The restart often disconnects the phone the admin is using, so once the device has
  accepted the change, a request that fails to reach it while the job runs is not an error: the page says "This page
  lost the unit, which is expected when your phone is on the hotspot. Join <name> again, then reload this page." (with
  the new name), or after turning off, "The hotspot is off. Reach the unit on its Wi-Fi network or by Ethernet." Any
  other failure (the device refusing the change, a failed job) is an error with the device's words.
- A failed job shows its log lines, as the Device page's secrets do. A line ending "the settings are saved" adds "The
  settings were saved, but the hotspot didn't restart." above it, because the change is then in place and only the
  restart failed; the page loads the state again either way.
- Under the settings, one paragraph says why: a hotspot on a pole is visible to anyone passing and public Wi-Fi maps
  record where names are seen; hiding the name reduces that and only turning the hotspot off prevents it.

#### The Wi-Fi networks section

Below "This device" and "Hotspot" (`WifiNetworks.vue`, from `GET /network/wifi`), shown when the network state could
be read. Everyone sees the two lists; only an admin gets Refresh, Forget, and Move up / Move down.

```text
| Wi-Fi networks              (h6) |
| Saved networks                   |
| The unit joins the first of      |
| these it finds.                  |
| HomeNet                          |
| [Joined] [Hidden]                |
| Forget  [down]                   |
| ---------------------------------|
| Depot                            |
| [Not in range] [Couldn't join]   |
| The unit couldn't join this ...  |
| Forget  [up]                     |
| Nearby networks       [Refresh]  |
| Looked 1 minute ago              |
| (wifi4) HomeNet (lock) [Saved]   |
| (wifi3) CafeGuest                |
| Open networks can't be joined.   |
+----------------------------------+
```

- A saved row is a list item with the name on the first line, its marks (chips) under it, and its buttons under
  those, on one line: Forget first, then the Move buttons. The buttons sit on their own line at every width, as the
  hotspot's Change and Show do, so a long name wraps (`text-break`) instead of pushing them off a phone's screen, and
  the row has the same shape at 375 px and 1366 px. Forget comes first so it stays where the eye lands after the
  name, in the same place on every row, whichever Move buttons the row has. The marks are "Joined" (in use), "In range" or
  "Not in range" (nothing when the unit can't tell), "Couldn't join", "Hidden", and "Not joined by itself". The
  "Couldn't join" tip is a line of text under the chips, not a tooltip: a tooltip needs a hover, and the phone at
  the roadside has none.
- Move up and Move down exist only for networks the unit joins by itself, because only those have a place in the
  order: none above the first, none below the last. A tap sends every such network's uuid in the new order (`moved()`
  in `networks.ts`), so the unit never has to guess which ones the page meant; a list that changed meanwhile comes back
  as 409 `stale_order` and its message is shown. Networks that aren't automatic come last and have only Forget.
- A nearby row is the signal (an icon by quarter, with the percentage as its label), the name with a lock after it for
  networks that need a password, and the marks "Joined" and "Saved". A network the unit can't join, by kind, has the reason under
  its name (`whyNot()`). The list is the strongest first, as the API sends it.
- Refresh starts a scan (a root job; the unit's hotspot pauses for a few seconds) and the page follows it. The line
  above the list says when the unit last looked ("Looked 3 minutes ago"), and the unit looks only when asked, so the
  page never shows a list as newer than it is.
- One job runs at a time. While a scan, a forget, or a reorder runs, every control in the section is disabled, and so
  is every control when the parent says a join is pending (`locked`). A failed job shows its log lines, as the
  hotspot's does, and the page loads both answers again whatever the outcome.
- Forgetting asks first. For the network in use the question says where the unit goes: onto its hotspot when that is
  on (with the hotspot's name), or nowhere when it is off, which is the warning about the Ethernet cable. After
  forgetting the network in use, a page that loses the unit says the unit left the network and how to reach it on the
  hotspot; for any other network, a lost request is an ordinary error.
- With the radio switched off, the section says so and shows nothing else (the lists would be stale). Without a radio,
  it says only that. When the unit couldn't read the networks, it says that.

#### Joining a network (admins)

An admin taps **Join** on a nearby network that needs a password and isn't in use (never on an open, enterprise, or
WPA3-only one, which the unit can't join, and never for a viewer). The unit tests the network, and if the test passes
it counts down 5 minutes and then switches to it. The page is usually open on a phone in Android's sign-in window while
the unit's hotspot goes away for the test, so the words matter more than the layout.

```text
| Join HomeNet                     |   dialog
| The unit tests HomeNet first.    |
| Its hotspot is away for up to a  |
| minute, then comes back with the |
| result. A phone on the hotspot   |
| must rejoin TM-AB12 by hand ...  |
| You're on the hotspot now, so    |   only over the hotspot
| this page stops answering ...    |
| The unit's Wi-Fi MAC address     |
| 2C:CF:67:00:AB:12         [copy] |
| A network that only admits ...   |
| Password for HomeNet             |   or "Uses the saved password."
| [____________________]           |   shows what is typed
|        [Cancel] [Test and join]  |

| Network                     (h5) |
| +------------------------------+ |   the result card, above This device
| | HomeNet works                | |
| | The unit's address there: .. | |
| | Wi-Fi MAC address: ..        | |
| | Or open: http://tm-ab12.local/ |
| | Internet: reachable          | |
| | Joining HomeNet in 4:58      | |
| | [Cancel]       [Switch now]  | |
| | When the unit joins HomeNet, | |
| | its hotspot stops. Join ...  | |
| +------------------------------+ |
| This device                 (h6) |
```

- The card (`JoinCard.vue`) sits above "This device" whenever the unit has a join to show, in every stage from the
  test to a result nobody has dismissed. It is the page's one place for the join, so the sections below say only that
  they are locked. A viewer sees the same card with no buttons; an admin gets Switch now and Cancel during the
  countdown, and Dismiss on a result.
- The phone's view changes while the join runs, so the card says what to do next at each stage, not only what
  happened. While the unit tests, the card says so; if the page can't reach the unit (the usual case over the
  hotspot) it says that is expected and names the hotspot to rejoin. If the unit was on a Wi-Fi network instead
  (`join.before` is that network's profile), the hotspot never appears, so the card says the unit goes back to where it
  was by itself. The page keeps asking (`useJoin()` in `join.ts`) every 2 seconds for as long as a join is pending, whether or not the last request worked, and the first answer
  that does arrive shows the result. A request that fails is not an error here, so the card never shows one for it.
- The countdown is the device's number, counted down by the page between answers so the clock moves every second
  though the page asks every 2. At 390 px it reads as one column: the address and the MAC address each on a line,
  then the clock, then Cancel and Switch now side by side, then the sentence about the hotspot. The times are
  `m:ss`, never seconds.
- The address, the MAC address, and the `.local` name are plain text; Copy is beside the address, and beside the MAC
  address in the "couldn't join" sentence, where the person has to type it into a router's list (a viewer gets Copy too: it
  changes nothing). The `.local` name is
  not a link: inside a phone's sign-in window a link opens in that window, as `HotspotNote` explains.
- After Join is sent and before the unit reports a join, the card says it is testing. If the unit reports none within
  15 seconds while the page can still reach it, the page says "The test didn't start. Try again." and drops the card.
- One thing happens at a time across the whole page. While the join is pending, and while a scan, forget, reorder, or
  hotspot change runs, every control in the Wi-Fi networks and Hotspot sections is disabled. The section that started a
  job keeps its own "working" line; the other is disabled and says why ("Finish or cancel the Wi-Fi join first." for
  a join, "Wait for the Wi-Fi change to finish." for the other section's job). `NetworkPage` ORs the sections' reports
  (`busy`) with the pending join.
- The home page shows one line (`JoinBanner.vue`) to an admin while a join exists, with a "See it" link: the admin may
  not have the Network page open when the countdown ends. It asks when the home page loads and keeps asking while a join is
  pending (the same `useJoin` as the Network page, so the time moves and the line changes when the join ends). It
  shows nothing when it can't read the first answer.

#### What the screenshot review changed

The page was checked in fake mode at 375 px and 1366 px wide, as an admin and as a viewer, and at 375 px with a joined
network (a long name, an IPv6 address, two DNS servers, "Needs a sign-in page"), with the network unreadable, and
after a tap on Copy that worked and one the browser refused.

- On the Device card the "Network details" link was in the small default type, a hard target on a phone. It is
  body-sized now.
- Looked at and kept: the page is the same for admins and viewers, so the two sets of screenshots match.
- Looked at and kept: when the browser refuses a copy, the line "Select the text to copy it." wraps under the value at
  375 px and the button drops to its own line beside it. It is short-lived and says what to do, and a wider layout for
  one rare state would cost every other row.
- Looked at and kept: an IPv6 address and a long network name fit at 375 px without pushing Copy off the screen.
- Looked at and kept: the Wi-Fi value on the Device card breaks after a "·" at 375 px, so the MAC address sits on its
  own line. It is one address per line, not a cut in the middle of one.

The Wi-Fi networks section was checked in fake mode at 390 px and 1280 px wide, as an admin and as a viewer, and at 390
px with the page's answer replaced by a busy one (a joined network with a very long name, one that couldn't be joined,
a hidden one, one that isn't automatic, a long enterprise network), with the radio off, and with the Forget question
open for a network not in use and for the one in use.

- Forget and Refresh were the default text buttons, which pad their label, so "Forget" started 20 px right of the
  network's name and "Refresh" ended 20 px short of the column's edge. They are pulled back by their padding (`ms-n4`
  and `me-n4`) so the label lines up with the text above it.
- Forget was on the right edge, with the Move buttons on the left. At 1280 px that put it the whole width of the
  column from the name it belongs to, and its place moved with the row. It is now first in the row, next to the Move buttons.
- The lock sat at the right end of the row when a name wrapped, away from the name it belongs to. It is part of the
  name's line now and follows its last word.
- Looked at and kept: the viewer's rows have no buttons and no empty line where they would be, so its list is shorter
  than the admin's.
- Looked at and kept: a very long network name wraps at 390 px in the saved row, the nearby row, and the Forget
  question's title, without pushing a button off the screen.

The hotspot's settings were checked at 375 px: the page, Show, each dialog (name, a name over 32 bytes, password,
hide, turn off), the same dialogs with the page opened over the hotspot, the lost-unit message, and after turning off.

- The hide dialog was one block of six lines. `ConfirmDialog` now starts a paragraph at each line break, so the
  restart warning, the hiding sentences, and the "you're on the hotspot" sentence read apart.
- Change, Show, and Hide were the small default text buttons, a hard target on a phone; they are large (44 px) now.
- Looked at and kept: the lost-unit message is an info alert, not an error, and the name above it is still the old one
  because the page can't ask the device any more.
- Looked at and kept: a rule's message wraps and hyphenates under the field at 375 px; it stays readable.

The join was checked in fake mode at 390 px (and the countdown at 1280 px), as an admin and as a viewer: the Wi-Fi
section with Join, the dialog for a network not saved, a saved one, one with a too-short password, one opened over the
hotspot, and one while the unit is on a network; the testing card, the countdown, switching, joined, cancelled, and the
failures the fake can reach (a wrong password, a network that gave no address); the sections locked by a join; and the
home page's banner. Cards the fake can't reach (not in range, busy, could not run, switch failed, interrupted, the sign-in
page network, the page that lost the unit, a very long name) were checked with the page's answer replaced.

- The dialog's three or four sentences about what happens were one block of text. They are paragraphs now (the test, what
  a phone must do, the switch), so a person can find the part about their phone.
- The countdown card had the icon in a left column, which left the MAC address line too narrow at 390 px: it broke after
  "Wi-Fi MAC address:". The icon sits beside the title now and the lines under it use the card's whole width.
- Copy dropped under the unit's address on its own line. The address and its Copy button stay together now
  (`text-no-wrap`), so the pair moves to the next line as one.
- The sentence that says the hotspot stops and to join the network too was small and grey, as a footnote. It is the
  instruction a phone on the hotspot needs, so it is in the card's normal text.
- The lines of the countdown touched each other, in particular the sign-in page sentence under "Or open". They have a line
  of space between them.
- The Wi-Fi section's controls were greyed out with no reason beside them, and the join card is a screen above them.
  The section says why, in the same words as the hotspot's.
- "See it" on the home page was a small text button next to the line it belongs to, a hard target on a phone. It is
  large (44 px).
- Looked at and kept: with the fake, a join reaches `joined` within the 2-second poll, so "The unit is joining ... now" is
  seen only with a stubbed answer, and the card then shows both addresses where the fake has them.
- Looked at and kept: a very long network name wraps in the title, the clock line, and both sentences about the hotspot
  without pushing a button off the screen.
- Looked at and kept: the same card, with no buttons, for a viewer; the viewer's countdown still moves every second.

#### Defaults rejected

- A progress bar for the countdown: the clock is the information, and a bar needs the start time, which the page doesn't
  have after a reload.
- A link on the `.local` name or the unit's address in the card: inside a phone's sign-in window it would open in that
  window, which can't reach the new network.
- A Cancel button while the unit tests: the test runs for a minute at most, with the radio away from the page that
  would press it.
- A table of links and addresses: its columns don't fit 375 px, and there are at most two links.
- A chip or colored dot for connected or not: the words say it, and "Not connected" isn't an error on a unit that has
  a cable or a hotspot but not both.
- Showing the hotspot's address as links: inside a phone's sign-in window a link opens in that window, so the address
  is plain text (as `HotspotNote` does).
- A second "type it again" field for the password: see above; the dialog shows the value and asks the person to write
  it down instead.
- Dots with a reveal toggle inside the dialog's field, as the entered secrets use: those are values the device keeps and
  never shows back, but this password is one the person must read and hand to every phone.
- A refresh timer: an address changes when the unit changes network, and the person has just done that; the page loads
  when opened, and "Try again" reloads it.

### Sharing

The page says what the device uploads and to which server, for everyone signed in, and lets an admin change it. It is
built from conventional Vuetify parts and no CSS beyond spacing (and one `scroll-margin-top`, as the Device page has,
so the Status page's "Check the token" link doesn't land under the app bar).

- **Where the state lives.** `SharingPage` reads `GET /sharing` and holds the answer. It passes it to `SharingForm` as
  a prop. The form copies it into its own fields (server, host, protocol, port, the Share data and map boxes, the
  location choice, "I've read the notice") and sends them with `PUT /sharing`; the API's answer goes back up as
  `saved` and replaces the page's copy. The form starts its fields again from the state only when the saved choices
  or the default change, not when the token's state or the server's answer does, so a host typed before the token job
  finishes isn't lost. The form is the content of the page's closed section, so it mounts the first time the section
  is opened.
- **The rules for the boxes are in one place, `SharingForm`.** Share data and the public map are each their own
  `ConsentBox`, never ticked unless the saved state says so, never bundled. A box that can't be ticked says why in a
  line under it ("Set the access token first.", "Turn on Share data first.", "Not live yet."). A box that is already
  ticked is never disabled, so a choice can always be withdrawn where it was given: untick it and save. Unticking
  Share data unticks the map and puts the location back at its default. Changing the server does the same for the map
  and the location (the choices were made for the old server) and asks first, in a dialog, when a location was chosen,
  the map was on, or a place is shown ("Changing the server starts its choices again, and each place's choice for the
  public map.").
- **The public map's box and the place in use's choice, in `SharingForm` too.** The box is offered for both servers,
  an own server's in its own words (it gets approximate locations only, so its control has no exact choice). Once the
  map is live and the box is ticked, the control for the place in use (`PlaceMapChoice`) opens under it, headed with the
  place's name, which the form reads from `GET /surveys` once for each place in use (again when `map_place` names another
  place, keeping only the latest answer), together with the place's widths (a failed read shows the
  API's message and the control goes on with `download.areas`; a place with no location has no widths, so the control
  says so and the save sends `off`). The choice starts at `map_place`, or at the device's default after the server was
  changed, held to what the server receives as the form has it (`limitFor` and `held`, the mirror of the API's rule,
  because the form's server choice isn't saved yet); a coarser server choice moves it and the form says so, a finer one
  leaves it. Ticking the box again gives the control a new `:key`, so it starts again. The body's `place_map` names the
  place (`map_place.survey_id`) and is left out, not null, while the box is unticked, the map isn't live, or no place is
  in use ("No place is in use, so nothing shows yet."). A 409 `places_change` opens a dialog with a line for each count
  above zero (`turned_off` is street blocks unless the form's server choice is No location, when every shown place
  goes and the line says so); its Save sends the same body with `confirm_places: true`, and Cancel leaves the form as
  it was and sends nothing. Focus returns to the form's Save button when this dialog, the "Change the server?"
  question, or the "Turn off sharing by file?" question closes, because none of them has an activator for Vuetify to give it back to; after a save one of them started,
  it returns once the save ends, unless the save opened the public map question, which keeps it until it closes. A 409
  `place_changed` shows the API's message and asks the page to read `GET /sharing` again; `map_place` is part of what
  makes the form start from the state again.
- **By file is the third choice of server** ("I send my data by file", `target` `file`): nothing is uploaded, no token
  is needed, and each copy the admin downloads carries the location chosen for it. It is offered only while the public
  map is live (and while it is in force, so it can be turned off after the map is not), and never in first run. The API
  keeps `enabled` as "the upload is on", so by file `enabled` is false; every part of the page that asks "is this
  device sharing?" therefore asks `enabled || target === 'file'`, and none reads `enabled` alone. The form's by-file
  words, and what it leaves out (the token section, the location control, the preview), are in `SharingForm`'s header
  comment. The other parts follow it: the section's header line says "Traffic Monitor's server, by file · Nothing is
  uploaded · Sharing data" (there is no upload to say how it last answered, so the page leaves out its "Off", and a
  save by file starts no wait for a first upload); the table's server row is named "Traffic Monitor's server, by file"
  and says "Each copy carries the location you choose for it" (there is no location of its own to compare with the
  default), and its public map row counts places as it does for a server; the Download your data card, which is how
  the data leaves, says "You share by file. Download a copy here and send it yourself." above its control
  (`byFile`, set by the page from `target`; the card says nothing of it otherwise). Turning by file off (Share data
  unticked while by file is in force and still chosen) leaves Traffic Monitor's server in force, and the API clears
  every place's choice for the map in that save, so the form asks first when the map is on, a place is shown, or a
  place holds a choice for by file (`map_places.stored`, counted also while the map is withdrawn or no longer live), in a
  `ConfirmDialog` in the primary colour as "Change the server?" is: "Turn off sharing by file?", "Turning it off clears each place's choice for the public map. A street block can be chosen again only while the device is at the place.",
  and "Turn it off". With nothing to lose it saves at once. A change of server asks its own question, never this one.
- **What the server receives.** Under "What this device shares", the exact-location box became a `LocationChoice`
  labelled "Location the server receives": the control the Download your data card uses, because both answer one
  question, what location leaves the device, and every place a location leaves should read the same way. Each use
  passes its own label and notes. The server's is one choice for the device, saved with the form's Save under the
  notice's rules; the card's is for one download and is never saved. Its heading is an `h3` in the card's style, and
  the control's `label` is the same words, so a screen reader announces the group by the heading's name. The reason it
  is off ("Turn on Share data first.") sits under the heading, before the radios, so it is read first. "Nothing is
  sent until the place in use has a location." and "Chosen {how long ago}." sit under the control, the second in the
  small secondary text of the other "On since" lines, and only while a choice is in force for the server being used.
- **This device's values under the control, made-up ones under Share data.** "What is sent", the control's closed
  section, asks `GET /sharing/preview` and shows the location parts of the upload for the choice on the form: the
  stored rows of the place in use, as the upload gate would send them. The examples under Share data and the map stay
  made up, because they show what kind of data goes, not this device's. The exact location's example went: the panel
  shows the real thing. The section is closed until opened and asks again when the choice changes while it is open,
  as the download card's does; it shows one sentence for the choice (with the area's width in both units, or "an
  area" with no width when the form has none), then the answer as indented JSON. Without the download facts (which
  hold the widths) the control shows no sizes and no "no area" note, since it can't tell whether a place has a
  location, and keeps the size in force. A place with no location says so in the sentence instead. A failed read shows the API's
  message in the section and the rest of the form works.
- **The exact choice is never preselected.** The control starts at the choice in force for the server, or, with none,
  at the device's default, which is never the exact location. Turning Share data off and on again, or changing the
  server, starts it at the default again. Size 8, the database's own rounding, is still what a server with no choice
  in force receives and what the notice rule measures against; the default is only where the control starts. A
  chosen exact location stays a live radio when it can no longer be chosen (an own server over http), so it can be
  left; saving it there is refused by the API with its reason, which the form shows.
- **The notice** ("I've read the notice") is for the maintainer's server only. It is needed when the save adds
  something to what is shared: Share data turned on, the server just changed to the maintainer's, or, while the notice
  has changed since it was read, the map turned on or a location more exact than the one in force. `exactness()` in
  `components/areas.ts` puts the choices in order for that: none, then the sizes from 32 down to 1, then the exact
  location; with none in force, size 8 is the one to beat. Save stays disabled until the box is ticked. A save that
  only keeps or coarsens never needs it, so an admin can withdraw or coarsen under a changed notice without reading
  it. While the notice has changed and Share data is on, the box is offered anyway (never pre-ticked), because
  ticking it is how the choices are recorded under the new version and the Status warning clears. The page sends a
  notice version only with the box shown and ticked.
- **Who can see where this device is.** The page is laid out by who receives the device's location, because that is
  the question a person brings to it: a table of four rows (the default, a copy you download, the server, the public
  map), each saying what that receiver gets, in place of the "Saved settings" card. It is a list of rows (`WhoSees.vue`),
  label above value on a phone and side by side from `sm` up, as `StatusCard`'s rows are, not a data table: four rows
  need no sorting or headers. It only reports; every choice is made where it applies (the card, the form, and the
  default's dialog). The server's row names the server ("Traffic Monitor's server", "Your own server", "A server" with
  none chosen) and says: "Not sharing" with the upload off; the choice in force, with "the same as the default" while
  the two are equal as choices; "The location as the database stores it; not chosen yet" with the upload on and none in
  force, whatever the default is (the page never says the server receives no location then); and, for an exact choice
  reached over http (only a hand edit of `protocol` leaves one in force), "The location as the database stores it; the
  exact location goes over https only", because the gate sends the rows as stored and nothing exact. The widths come
  from `download.areas`, which only an admin's answer holds, so a viewer's rows say "An approximate location" with no
  width, as an admin's do while no place has a location, and a viewer's have no Change. Viewers never get the widths:
  they are for the device's latitude, so they would say roughly how far north it is. Without a width for the server's
  size, an approximate choice of another size than an approximate default says "An approximate location, a smaller
  area than the default" or "..., a larger area than the default" (`exactness` gives the direction), so the two rows
  never read the same when they differ. By file the row is named "Traffic Monitor's server, by file" and says "Each
  copy carries the location you choose for it". The map's row is "Not live yet", "Not shown", "On; no place is shown yet",
  "1 place shown", or "[n] places shown", with ", [k] not listed" when the list leaves some out (`map_places`, which a
  viewer's answer holds too, so the row reads the same to everyone; its `shown` counts every place chosen to show, the
  ones left out among them, so the row's count is `shown` less `left_out`). While the map is live a smaller line under
  it says "Each place is set on the Location page."; before that there is nothing to set, so it says nothing. While the
  map is live (`public_map_live`), one sentence under the table, for everyone, says "A copy of your data can be matched
  to its place on the public map by its counts." (`SharingPage.vue`), because a copy's counts are what links it to a
  place on the map, whatever location the copy carries; before that there is no map to match a copy to.
- **The default is a starting value, compared, never followed.** A spot's line, "{choice}, the same as the default",
  shows when its value equals the default. Changing the default changes nothing already saved: a server's choice that
  followed the default live would let a change of the default send the server a finer area with no notice read. So
  the table's server row says "the same as the default" only while the two are equal. The default's dialog
  (`DefaultDialog.vue`) is `LocationChoice` with `noExact` and no `detailsTitle`: no exact choice (the exact location is
  never a default; it is chosen where it applies, under that spot's rules), and no closed panel (there is nothing to
  preview for a default). It starts at the default each time it opens, shows a refused save inside itself, between
  the text and the buttons where scrolling never hides it, and stays open, and hands the page the state the API
  answers, which replaces the page's: the form starts over from it (its control gets a new `:key`), dropping any edits
  not yet saved, and the card follows it while its box is unticked. The dialog's save only replaces the state: it
  starts no check for a first upload and leaves the section open or closed.
- **The box's state is decided once,** when the control appears, as `TimeZonePick`'s: ticked when the value differs
  from the default. A box that followed the value would untick itself when a person picks the default's own size, and
  hide the choices under their hand. A parent that starts over gives the control a new `:key`.
- **Sharing with a server is one section, closed until opened,** because most visits read the table and leave. It is
  one Vuetify expansion panel (its title inside an `h2`, the accordion pattern) whose header says the three things a
  closed section must: which server ("No server chosen" with none), how it last answered (the Status check's words,
  shorter), and whether data is shared, joined by " · ". It never closes by itself: a refused save, the token's
  note, and the first-upload check all show inside it, so its open state is the page's own ref, not the API's, and
  nothing that reads the state again touches it. A `#token` link (the Status page's "Set the token") opens it, waits
  for the content to render and the panel to finish growing, and then scrolls to the token (scrolling while it grows
  stops at the page's old end). For a viewer the header is plain text with "An administrator chooses what this device
  shares." under it: nothing to open, so no chevron that does nothing. Viewers and admins alike read the table; after
  a save that leaves the upload on, the page reads the state again every 5 seconds for up to a minute while the
  server's answer is `waiting` or `unknown`.
- **The page, as a sketch** (an admin, the section closed; the review alert shows above the card only when an upload
  was found on that nobody chose):

  ```text
  Sharing
  +-----------------------------------------------------+
  | Download your data                                  |
  |   Location in this copy                             |
  |   An approximate location, 0.8 mi (1.4 km), the     |
  |   same as the default                               |
  |   [ ] Different for this copy                       |
  |   > What this copy holds                            |
  |   [Download]                                        |
  +-----------------------------------------------------+
  +-----------------------------------------------------+
  | Who can see where this device is                    |
  |  By default            An approximate location, ... [Change]
  |  A copy you download   The same as the default; ...  |
  |  Traffic Monitor's server   An approximate loc...    |
  |  The public map        Not live yet                  |
  |  A later change doesn't take back what was already  |
  |  sent.                                              |
  +-----------------------------------------------------+
  +-----------------------------------------------------+
  | Sharing with a server                             v |  opens to the form: Server,
  | Traffic Monitor's server . Accepted an upload ...   |  Access token, What this
  +-----------------------------------------------------+  device shares, The notice, Save
  ```

- **Two Save buttons.** The token has its own (`EnteredSecret`'s `saveText`, "Save token"; it saves the token through
  the secrets API and restarts Node-RED), and the form has "Save" for the server and the choices. The token's form
  also sits in a bordered sheet so the two read as separate.
- **Polling is quiet.** A failed check while the page waits for the first upload stops the checking and shows nothing,
  because the form above still works; only the page's first read shows an error.
- **Download your data.** The card is the first on the page and only admins see it. It's a `StatusCard` so it looks
  like the table below it: the size is the card's one item (none when the device can't say), and the control,
  button, message, and note sit in its slot. Under the heading "Location in this copy" is a `LocationChoice`: no
  location, an approximate one of five sizes, or the exact one. It starts at an approximate location, size 8 (the
  database's own rounding, so a download that is never changed is the database as it is plus the area table), whenever
  the page opens. The card passes the control the words that depend on where it sits (the whole note under No
  location, the sizes' note, the reason there are no sizes, the reason the exact choice is off), so the words that
  belong to the card are in the card, not in the control. The widths are `facts.areas`, and the unit is `savedUnit()`,
  read once when the card is set up, so the card follows the Mounting page's unit (miles first for feet, metric first
  for metres). With no place that has a location, `areas` is empty: the control says so instead of showing sizes, the
  exact choice is off with its reason, and the approximate choice downloads the database as it is, at size 8: the card
  reads size 8 everywhere then (its words, the preview's query, and the request), even when the page read the state
  again after the last located place was removed with another size chosen, and the chosen size is kept for when the
  sizes come back.
  The question is a `ConfirmDialog` with a primary button rather than a warning one, because a download changes nothing
  on the device. Its title and middle paragraphs depend on the choice; the first paragraph (what the file holds) and the
  last (the device makes a copy first) are always the same. The part of the middle paragraphs that changes with the
  choice (the width, "no location", "the exact location", and the like) is in bold. The card hands `ConfirmDialog` its
  `paragraphs`, each a string or a list of pieces (`text`, and `bold` for one in bold), instead of `text`: the dialog
  shows pieces as plain markup, never `v-html`, and the words read the same with or without the bold, which a test
  checks. Download asks the one route, `POST /sharing/download`, with `{location, size}`, whatever the choice, and
  `pictures` and `looked: true` too when the review confirmed at least one picture. The 409s (no exact location, and
  with pictures `picture_gone`, `no_space`, and `same_name`) and the 502s (Node-RED, and `nodered_old`) show the API's
  message on the card and open nothing. The choice, the open
  section, the message, and "started" are the card's own state, so the page reading its state again (after a save, after
  "I've reviewed this") changes none of them. Once a download has started, Download and the control stay off until the
  page is reloaded, because each download makes a full copy of the database on the device. In the card, a waiting block
  (`data-part="waiting"`) holds the waiting line with the time so far, what the page can't tell, and why Download stays
  off, as plain lines and not an alert, because nothing needs doing. It names the file for the kind
  (`tmdb-no-locations`, `tmdb-approximate-locations`, or `tmdb-exact-locations`, then `-with-pictures` when the download
  carried pictures, then `.tar.gz`). The count is the browser's clock from the answer to `POST /sharing/download`. The
  browser saves the file by itself and nothing tells the page when it starts, so the line counts on, and stops at
  `WAIT_LIMIT_S`, the 30 minutes the web proxy waits for the copy (`proxy_read_timeout` in `storefiles.conf.j2`;
  `script/tests/test_download_wait_limit.py` holds the two together). The line then emits `stopped`, and the card's
  sentence under it drops its words about the time, which is no longer shown. In fake mode the answered link points at
  `/storefiles`, which the dev server doesn't serve, so nothing downloads.
- **Reference pictures in the download (`ArchivePictures.vue`).** Under the location control sits one box, "Include
  reference pictures (n stored)", off whenever the page opens and greyed, with its line, when none is stored. It sits
  under the location control because both decide what the copy carries. With it ticked, Download opens a review
  instead of the question, so the pictures are chosen after Download, in their own step: looking at them is the step.
  The review reads `GET /pictures` and `GET /surveys` each time it opens and lists every stored picture as a closed
  `v-expansion-panel`, grouped by place (the place's description, or its id) with the groups in the order of their
  newest picture. Each picture is a closed row so that a device with many pictures loads only the ones the
  administrator opens (Vuetify renders a panel's content only once it is first opened, which a test checks), and so
  that a tick can only follow an opened row: the tick, "Include this picture. I have looked at both views.", is off
  until both of that row's views have loaded and stays off when one fails. Nothing starts ticked, a `person` picture
  included, because the administrator answers for each picture that leaves; a `person` row's heading has a warning
  icon, since every row is closed and the alert is inside it. The tick's words say both things it means. There is no
  "tick all". Closing the dialog, or opening it again, clears every tick and every open row. For a copy with an
  approximate location or none a line says that the
  pictures show the street, whatever location the copy carries. Continue hands the ticked ids to the card, and leads to
  the same question as a download without pictures (its title names the count, "no pictures or video" becomes "no
  video", and one paragraph says what the pictures are), so the last press before anything leaves is always that
  question's. The request holds exactly the ticked ids. Fake mode's pictures are drawings, so the review can be run
  and looked at there.
- **What this copy holds (the control's closed section).** It is closed until opened: the page doesn't ask the backend
  for the rows of a copy nobody is looking at. Opened, and again whenever the choice changes while it is open, it asks
  `GET /sharing/download/preview` with the choice and shows one sentence for the choice, then each table the answer
  holds as a small table (its name as the caption, a dash for an empty cell) and "and {n} more places". A place can have
  several `deployment` rows (one for each location it was stored with) or none, so a table can be longer or empty. Only
  the latest answer is kept, so a slow answer to an earlier choice never replaces a newer one. A failed read shows the
  API's message in the section (Node-RED's reason) and nothing else on the card changes: Download still works. The
  tables are the database's own columns, so their names are not reworded; a name can break after an underscore, and a
  table scrolls sideways when a phone is too narrow for it.
  - **Location choice (`components/LocationChoice.vue`).** One control asks what location leaves the device, wherever
  a location leaves: the Download your data card and the Sharing form's "Location the server receives" use it, and the
  choice for how each place shows on the public map is to use the same control, so the three read the same way. Sizes
  are five buttons, not a slider, because only five sizes exist and each one is a fixed square: a slider would suggest
  any width in between. The sample under the sizes (`AreaSample.vue`) is a drawn, made-up street grid, not the
  device's map: it shows how big the area is without showing where the device is, and it puts no mark at the circle's
  centre, because the device can be anywhere in the area and a centre mark reads as "here". For the same reason a lot
  is drawn as a house-sized rectangle, never as a divider or an outline: the circle sits on the centre of a block,
  where the four middle lots meet, and a line between them would cross there as a plus. The widths come from the API
  (`GET /sharing`'s `download.areas`, worked out at this device's latitude), so the page holds no copy of the rule
  that makes an area. The caption's home count is of the made-up grid (two columns of ten lots to a block), a rough
  sense of scale, not a count of real homes. The words that depend on where the control sits are props (the `label` of
  the radio group among them), and what the copy holds, or what the upload sends, goes in its default slot, in a panel
  that starts closed. Each radio names the notes under it with `aria-describedby`, so a screen reader reads a choice
  with its note. The none and exact choices each have their note under them in smaller text (`text-body-2`, indented
  under the label, as the approximate choice's note is), not in brackets after the label, so the three read the same
  way; the exact choice's reason for being off shows under its note. The size is kept when another choice is picked. A
  chosen exact location stays a live radio when exact is turned off, so it can be left.
  - **The control's line for a device default (`defaultChoice`, `differentLabel`).** Given a default, the control says
  its value in a line, "{choice}, the same as the default" (`choiceWords` in `areas.ts`), with one box, named by the
  caller ("Different for this server", "Different for this copy"), as `TimeZonePick` does for a time zone; the choices
  show only when the box is ticked, and the closed panel shows either way. The line compares the value with the default
  as a choice: no location is the same whatever size is kept beside it, an approximate location at the same size, and
  the exact location never (a default is never exact). Whether the box is ticked is decided once, when the control
  mounts (ticked when the value differs), so picking the default's own choice behind a ticked box doesn't make the line
  jump in; a parent that starts over (another server, a reset form) gives the control a new `:key`, as `TimeZonePick`'s
  parents do. Unticking puts the default back, also from the exact location, so what a download or a save sends next is
  never what was chosen behind the box. While the box is unticked the value is the default, so a changed
  `defaultChoice` moves it; ticked, the control keeps its own value. `noExact` leaves out the exact radio and its notes
  (the default's dialog), a missing `detailsTitle` leaves out the closed panel, and `disabled` turns the box off too.
  Without a default there is no line and no box, and the control reads as before.
  - **The control for a place on the public map (`modules/location/PlaceMapChoice.vue`).** One control. A place's choice
    for the public map uses `LocationChoice`, the same control as the server's choice, because it is the same decision:
    how much of the location leaves the device. Sizes finer than the server receives are greyed with their reason and a
    link to the Sharing page, never hidden, so the admin sees why. In the Sharing form (`noServerLink`) the reasons have
    no link: the server's choice is the control just above, and the link would lead to the page it is on. The wrapper
    holds the place's words, turns the API's `MapChoice` (`display` off, area, or exact) into the control's names and
    back (`placeMap.ts`), and has the closed panel "What the public map is given", which asks `GET
    /surveys/{id}/map/preview` for the choice as it stands (and for the Sharing form's unsaved server choice, as
    `location` and `location_size`) and shows the place's entry, or "Nothing about this place." What a server's choice
    allows is the API's (`limit` in `GET /surveys`'s `public_map`); `limitFor` and `held` in `placeMap.ts` repeat its
    rule for a server choice a form hasn't saved, and their spec is the backend's own table of cases; the control holds
    each pick to the limit with the same `held`, so the rule is written once. A choice is never held below the limit's
    size, even `off`, which the API refuses.
  - **By file, the control is given `target` `file`.** A place may then take any display, the street block included,
    because each copy holds the list to its own location: the API's `limit` is the street block at size 1 (the form uses
    the same, since no server's level holds it), so `held` changes no pick and nothing is greyed. A place that isn't
    shown says what a copy carries ("This place isn't on the public map. A copy you send still carries the location you
    choose for it.") in place of the sentence about a server. The deploy review says "By file: nothing is uploaded, and
    each copy you send carries the location you choose for it." in place of "{server} receives: ...", the Location page's
    summary says "By file", and the review's block offers the street block.
  - **The deploy review's block is set apart.** It names the kind in full even while its box is unticked: a choice
  carried over from the last place can be the street block, and the review is where the admin sees that before it is
  stored. That is why `LocationChoice` has a scoped slot `line` (slot props `{ different }`), which replaces the "the
  same as the default" paragraph and shows whether or not the box is ticked, and why the sentence belongs to the
  wrapper (`lineWords` in `placeMap.ts`), not to the control.
  - **Nothing about the public map shows on the Location page or in the deploy review while the map isn't live or isn't
  on.** A pointer to the Sharing page would be the only trace there of a feature that isn't live.
  - **What `LocationChoice` gained for a place, all optional.** `finest` disables the sizes finer than it (a disabled
    button, so a click or a key doesn't pick it), and `finestNote` shows under the sizes while any is disabled, each
    disabled size naming it with `aria-describedby`; `exactNote` replaces the exact choice's own note; the slots
    `finest-link` and `exact-off-link` follow the two reasons, and `exact` goes under the exact choice while it is on
    (the size to fall back on when no street block can be shown; none is greyed there, because the exact choice is on
    offer only where the limit is the street block, whose size is 1). `approximateOff` is `exactOff` for the approximate
    choice (the radio is greyed unless it is the one on, the reason shows under it and the radio names it, and the slot
    `approximate-off-link` follows), which the place's control uses when the server receives no location: both choices
    are greyed with "The server doesn't receive a location." and the link to the Sharing page, and only No location is
    left. A slot's wrapper is drawn only when the slot is given. A used place is offered the exact choice only while it
    is shown that way when the control mounts, with a warning in place of the note. The radio stays live after the value
    moves
  away, until the parent saves: the API takes the block back until then, so a click to look at another choice gives
  nothing up, and the dialog's "Change how it shows?" question still stands between the click and the save.

#### What the screenshot review changed

The page was checked in fake mode at 375 px and 1366 px wide, as an admin (a new device, the token set, Share data and
the exact location ticked with their examples open, the saved state, the own-server fields, and the question about
changing the server) and as a viewer.

  - The card was titled "What this device shares", the same as the section of boxes below it. It is "Saved settings"
  now, which also says that it shows what is saved, not what is ticked. - The token's field and its Save sat in the
  page's flow, so the token's Save and the form's Save read as one pair. The token is in a bordered sheet, and its
  button reads "Save token". - The Protocol drop-down had Vuetify's underlined style next to the outlined text fields.
  It is outlined. - "I've read the notice" was 8 px left of the other checkboxes (a negative margin copied from the
  license page). It lines up with them now. - The "Saved." line disappeared at once when the saved state came back
  with a normalised value (the form started again from it and counted that as an edit). It waits for the form to
  settle. - Looked at and kept: the reason line under a disabled box is in normal text, not the secondary color,
  because it is the instruction a person needs; the boxes' text wraps to five lines at 375 px, which keeps the words
  the plan asks for.
- Looked at and kept: a viewer sees the card and one sentence, with no empty space where the form would be.

The first-run step and the Location page's "Exact locations" were checked the same way, in fake mode at 375 px and
1366 px wide (setup with and without a token; the section and its confirmation on the Location page). What changed:

- With no token, "Not now" was a text button with the text button's inner padding, so it sat 20 px right of the
  paragraph above it, as the only thing on the step. It is a filled button then, and an outlined one under the form's
  "Save and finish", so the two never look alike.
- Looked at and kept: the Location page's Precision paragraph still says a later update will export the database with
  each place's exact location. The new file lists the places, not the database, so the sentence is still true.
  (Since changed: the database copy now exists, and the paragraph points at Download your data on the Sharing page.)
- Looked at and kept: the export confirmation uses the primary colour, not the error colour used for deletes.


The Download your data card (map-area PR 1) was checked in fake mode at 375 px and 1280 px wide, as an admin: as it
opens, each of the five sizes with its sample, "What this copy holds" open for size 4, No location, and the exact
location, each question, and a device with no place that has a location.

- At 375 px the preview's tables ran off the panel's right edge, so the last column (`location_precision`, `radius_m`)
  was cut off with no sign that the table scrolls. The cells have less padding, the tables go out to the panel's edges,
  and a column's name breaks after an underscore, so all the columns fit at 375 px and the table still scrolls on
  narrower screens (checked at 320 px).
- The sample's houses are visible at the four smaller sizes. At 1.4 km the lots are small rows that read as houses. At
  5.4 km no lot is drawn (a lot is drawn only while its short side is at least 3 px, which ends at about 1.7 km
  across), and the blocks are a fine texture that reads as "a lot of buildings", which is what that size should say.
  Nothing was changed in the sample. No mark is at the circle's centre at any size.
- The size buttons stack one to a row at 375 px (each is about 135 px wide and the choice's indent leaves about 250),
  and sit four and one at 1280 px. All are 44 px tall.
- The question's title hyphenates a long word at 375 px ("with-out locations?"), which is the shared `ConfirmDialog`
  title's own hyphenation; it was left, and the dialog's other uses show it too.
- With no place that has a location: the sizes' place says so in one sentence, the exact choice is off with its reason
  under it, and the preview's tables show their columns with no rows.

The Sharing form's location choice (map-area PR 2a) was checked in fake mode at 375 px and 1280 px wide, as an admin:
the form as it opens (Share data off), each of the three choices, "What is sent" open for the exact location, size 4,
and No location, a saved choice ("Chosen just now."), an own server over http, and the question about changing the
server. It read well and nothing was changed:

- Looked at and kept: with Share data off the whole control is dimmed, with the sizes and the sample still drawn. The
  reason ("Turn on Share data first.") sits above the radios in normal text, so it is read before the dimmed part.
- Looked at and kept: the heading is in the same type as the "Share data" box's title, so the two read as peers.
- Looked at and kept: "Chosen just now." is under the closed section, as small secondary text, and reads as a note
  to the whole control.
- Looked at and kept: after the server is changed on the form the sizes show the default (0.8 mi) again, the exact
  choice is off with its reason, and the question's words are those the plan gives.
- At 375 px the JSON in "What is sent" is inside a bordered sheet that scrolls sideways when a line is too wide; none
  of the shown lines needed it.

The page by who sees what (map-area PR 2b) was checked in fake mode at 375 px and 1280 px wide: an admin's page as it
opens on a unit that doesn't share and on one that does (section closed), the section open, the default's dialog with
a size chosen, a page opened at `#token`, and a viewer's page. What changed:

- At 375 px the table's rows ran together: a value and the next row's label had 4 px between them, so a label read as
  the end of the value above. Each row has 12 px under it at 375 px (4 px from `sm` up, where the label sits beside
  its value).
- Change was a small text button under the default's value, with the text button's own padding, so its word sat 4 px
  right of the value above it. It is a large text button, 44 px tall, pulled left by its padding.
- A viewer's section header was 16 px in from the table card's title; it is 24 px, the card title's own inset.
- Opened at `#token`, the page scrolled to the heading of the table, not the token: the section was still growing and
  the page was too short to scroll further. It waits for the panel's transition to end (or 600 ms, with none), then
  scrolls.
- The "Set." line in the token section is there once (the form's; `EnteredSecret` is given `hide-title`).
- Looked at and kept: the form inside the open section is 48 px narrower than the page's cards (the panel's own
  24 px on each side), so the size buttons stack as they did, and its text lines up with the headers above it.
- Looked at and kept: the open section's title row has a lighter background than the closed one (Vuetify's active
  state), and the chevron turns up.
- Looked at and kept: the dialog scrolls inside itself at 375 px, with Cancel and Save always in view; the 44 px size
  buttons and the sample are the control's own.
- Looked at and kept: the table's title is `text-h5`, `text-sm-h4`, as the download card's, so the two read as peers.

#### Defaults rejected

- Switches instead of checkboxes: a switch reads as taking effect at once, and nothing here does until Save.
- One "I agree" box for all three choices: each choice has its own box, with its own example and its own withdrawal.
- A tooltip for each example: a phone has no hover. The example opens under the box, in the page's flow.
- The notice in a dialog: a long text in a dialog scrolls twice on a phone. It opens in place, in the license page's
  box.
- Polling for as long as the page is open: the first upload takes a minute at most, and a page left open on a unit
  with the server down would ask every 5 seconds for ever.
- A progress bar or polling for the download: the device doesn't report progress, and the browser's own download list
  shows the transfer once it starts. The waiting line says what to expect instead.
- A link in the waiting block for the download: the address is good for ten minutes, and a link left on the page would
  let a later click start another copy. The page opens it once and keeps no link.

### Software update

For admins only. The page answers "is there a newer version, and can this unit take it from here", starts the update,
and then follows it while the unit builds, switches, and perhaps restarts. The person may be on the unit's hotspot,
where the page loses the unit for minutes during the switch, so the page has to stay calm about that and keep the
last thing it knew on screen. It is built from conventional Vuetify parts and no CSS beyond spacing. The page decides
nothing: the device answers with codes (`relation`, `status`, `reason`, stage ids), and `words.ts` and the page put them
into words.

```text
+----------------------------------+
| Software update             (h5) |
| Traffic Monitor 0.8.0 · Stable · |  ", modified" after the commit
| commit 2da617a                   |  for a changed copy
|                                  |
| Updating to 0.8.1           (h6) |  while a run goes on (or a start
| (i) The device isn't answering...|  is pending): only when lost
| (v) Download                     |
| (v) Check                        |
| (o) Prepare           (spinner)  |
| ( ) Build                        |  the known stages still to come,
| ( ) Restore point                |  in the secondary color
| ...                              |
| You can close this page. The     |
| update carries on.               |
|                                  |
|   or, after a run:               |
| The update didn't start     (h6) |  only after a start the device
| (x) Another install or update... |  refused; the run's ending stays
| Last update                 (h6) |
| (x) The new version's images     |
|     didn't build, so nothing ... |
|     Detail: ...                  |
| (v) Prepare (x) Build            |  the stages as they ended: a
|                                  |  failed run's last one crossed
| [Try again]                      |  or Finish the update, or Reload
|                                  |
|   when no run goes on:           |
| Channel                     (h6) |
| (o) Stable releases              |
| ( ) Development (newest, can     |
|     break)                       |
|     A device on Development goes |
|     back to Stable only when ... |
| [Check for updates]  Last checked|  filled until another button is
| Checking asks GitHub. Nothing is |  the main one
| sent until you press it.         |
| (x) GitHub could not be reached..|  a failed check, beside it
| Version 0.8.1 is available.      |  or up to date, newer, or "update
| Released Nov 20, 2026            |  it with the installer" + docs link
| Release notes               (h6) |  only for an offer that is ahead;
| +------------------------------+ |  Stable: the release's notes in a
| | Fixes                        | |  box that scrolls; Development:
| | - ...                        | |  the heading is "Changes since
| +------------------------------+ |  this version" over rows "#390 Title"
| Read the release on GitHub       |
| Before you start            (h6) |  every check when there is
| (x) Plate Recognizer add-on      |  something to start, else only the
|     ... Run the full installer...|  ones that aren't ok, else no part;
| The update saves the settings as |  the Status page's marks
| a restore point. It doesn't save |  (CheckList)
| the counted data: download the   |
| database first. How to back up   |  a docs link, new tab
| [Update to 0.8.1]                |  disabled while a check fails
| +------------------------------+ |
| | History                   v  | |  folded; the runs, newest first
| +------------------------------+ |
| +------------------------------+ |
| | Log                       v  | |  folded; loaded when opened
| +------------------------------+ |
+----------------------------------+
```

- **Nothing goes online by itself.** Opening the page reads `GET /update`, which never asks GitHub. Only Check for
  updates does (`POST /update/check`), and the hint under the button says so. The device allows one check a minute; a
  second one inside the minute is a 429, and its message (with the wait) shows in an error alert under the button, as
  does any other failed check.
- **The channel** is two radio choices, preselected from the installed channel each time the device names one. The
  sentence about going back to Stable sits under the Development choice, lined up with its label, as plain secondary
  text (not inside the radio's label, where the radio button sat centred on four lines at 375 px). A check asks about
  the chosen channel, and an offer shows only while its channel is the one chosen, so "Update to 0.8.1" never sits under
  Development.
- **The offer** is worded by its relation: "Version 0.8.1 is available." with the release date in the secondary color
  (Stable), "12 changes since this version are available (commit 6666666)." (Development; "1 change ... is"), "This
  device is up to date.", "This device is newer than the latest release.", or, for histories that split and a commit
  GitHub doesn't know, "This device can't be updated from here. Update it with the installer." with a link to the
  docs' page on updating with the installer (`INSTALLER_DOCS`). The update button names the target: "Update to 0.8.1",
  or "Update to commit 6666666".
- **The notes** show only under an offer that is ahead and has notes (`offer.notes`). The part's `h2` is named for what
  it shows: "Release notes" for a Stable offer, "Changes since this version" for a Development one. A Stable offer's
  notes are `ReleaseNotes` in a bordered box that scrolls past 360 px, as the license text does; with no text the page
  says "This release has no notes.", and with `more` "The notes are longer than shown here." A Development offer is
  `Changes`: one row a pull request ("#390 Title"), each linked to it; with `more` and some rows "Older changes aren't
  listed here.", and with `more` and none "The list of changes couldn't be read."; with neither, "No pull requests were
  merged since this version." Both end with a link to the whole of it on GitHub ("Read the release on GitHub", "See
  every change on GitHub"). The text is from GitHub, so it is never HTML (no `v-html`, no new package): the notes go through
  `ReleaseNotes`, titles are text, and the page draws a link only when its address starts `https://github.com/`
  (`githubLink` in `update.ts`; the backend builds them, and a page that gets another address shows the words with no
  link). Every link opens in a new tab with `rel="noopener noreferrer"`. `marked` 18.1.1's lexer can take seconds on
  some hostile text (about 4 s for 20 000 characters of `*a_` in Node); notes are written only by the project's
  release authors and capped at 20 000 characters by the backend, so this is accepted.
- **Before you start** (`BeforeStart.vue`) is the API's `checks` drawn by the Status page's `CheckList` (its marks,
  title, detail, and hint), then the sentence about the restore point with a link to the dashboard's Data export page
  (`/dashboard/database`, a plain link in the same tab, since the Dashboard is another app behind the proxy), whose
  Download the database saves the database as it is. The Sharing page's Download your data card makes copies for
  sharing, which aren't for putting back, so the sentence doesn't link there. With something to start (an offer that is ahead, or a last run with
  a button: Try again or Finish the update; a failed run whose reason a retry can't help has none, though `retry` is
  set) every row shows; otherwise only the rows that aren't ok, and with none there is no part at all. The restore
  point's sentence shows above Update to ... and above Try again, never above Finish the update: the switch had begun,
  so the restore point exists, and the sentence would send the admin to download the database mid-switch. The
  sentence ends with a link, "How to back up", to the docs' page on backing up (`BACKUP_DOCS`), after the Data
  export link and opening in a new tab with `rel="noopener noreferrer"` (`text-no-wrap`, so at 375 px it moves whole to the
  next line and never breaks inside "How to back up"), so the sentence's instruction stands without the
  internet and the link is for the admin who wants the settings files too. It belongs to the sentence, so it is left
  out wherever the sentence is. Both docs addresses (`INSTALLER_DOCS` and `BACKUP_DOCS`, in `words.ts`) are a contract
  with every released control app, which links them under `/latest/`, so a docs page keeps its path;
  `script/tests/test_docs_addresses.py` holds each address that the UI, tm-control, and the revproxy link to a page of
  the docs that is in the nav. The part sits
  right above the button it explains: Update to ..., or, when the last run has Try again or Finish the update, that
  run's, so a disabled button has its reason above it. When Update to ... also shows, is disabled, and the full list
  sits above the last run's button, the rows that stop it (the errors) show again right above Update, under "Why Update
  is disabled"; Update stays visible and disabled, as the run's button stays for a cut-off switch. The update button is
  disabled while `can_start` is false (any check is an error; a warning doesn't block it), and Try again and Finish the
  update while `can_retry` is false. They differ: a
  cut-off switch can be carried on past a check that would stop a new start. Check for updates is disabled while the
  installed copy's source is unknown (`installed.source_known` false), and the checks say why.
- **Check is outlined when another button is filled.** Check for updates is filled until another button is the one to
  press: Update to ..., the last run's Try again or Finish the update, or Reload. Those are real choices, so each of
  them is filled where it shows.
- **The start asks first** (`ConfirmDialog`, in the primary colour: it isn't a delete), with the time it takes and that
  it then stops counting, and the page stops answering, for about 3 minutes, and longer if it restarts. Try again asks
  with the same words. It posts the offer's channel and commit and nothing else, once: a second press while the first
  start is on its way does nothing. A refusal (an old check, another update) shows the API's message under the button,
  and the page asks the device again, so a run another tab started is followed and a check the device forgot is gone.
- **While it runs** the controls for a new check and start are hidden, because the device would refuse a start anyway,
  and the run takes their place right under the installed line. `RunProgress` lists `run.stages` in the file's order:
  done (the Status page's tick), running (a small spinner), and, after the current stage, the stages a run still goes
  through as not started, in the secondary color. `reboot` isn't among those: the unit restarts only when the installer
  asks, so listing it would say it will. While it restarts, the stages after the switch still show as to come. The
  Switch row carries "(the device stops answering for about 3 minutes)" and the Restart row, when the run has one, "(a
  few more minutes while it restarts)", in the secondary color beside the title, whether the row is still to come,
  running, or done. No other stage has a note. A stage this version doesn't know shows by its id, and then nothing is
  listed as to come. A run the device reads over an older run's final file has no stages; it shows "An update is
  running" with no list, and an unreadable one says the page can't read its stages and points at the log. The heading
  names a Stable target by its version, or by its release tag (without the `v`) until the run's check has read the
  version. While a start is pending (`started.status` `starting`) the section says only "Starting the update" and that
  the page can be closed: the run in the same answer may still be an older one's. The away notice and "You can close
  this page." are written once, in `UpdatePage.vue`; `RunProgress` only works out the list's rows.
- **Losing the unit is expected.** `useUpdate()` asks every 3 seconds while `run.status` is `running` or `cut_off`, or
  a start is `starting` (fake mode answers a start with the run itself), and gives up on one ask after 8 seconds. A
  switch that was cut off is normally carried on by the device itself once it has started again, and it may answer
  before it does, so the page keeps asking then too. An ask that
  fails, times out, or gets an error answer while it follows a run is not an error: the last stages stay, an info
  alert says the unit isn't answering and that this is expected, and the page keeps asking. The first answer that
  arrives clears it. Only a failed first load is an error (with Try again).
- **The end replaces the progress in the same place,** under "Last update": a success alert "Updated to 0.8.1 at
  Dec 3, 2026, 9:34 AM." (the browser's own date and time, from the run's finish) and, when the run names a restore
  point, "The settings from before are saved on the device as a restore point." (the folder's name stays on the
  device), an
  error alert with the reason's words, the `detail` as "Detail: ...", and the docs or Status page link where the words
  call for one, or a warning for a run that a restart or power cut stopped ("Nothing was changed." when it stopped
  before the switch) or cut off in the switch. The stages show as they ended: a failed run's last row is the failed
  one (a cross), whatever its finish time, because both writers give the failing stage one; an interrupted or cut-off
  run's unfinished row is stopped (a triangle). After an update that ended ok they would only be a column of ticks, so
  they don't show. Try again (asks first, like the start) and Finish the update (doesn't ask: it carries on a switch
  that was already confirmed) post the run's own target, `retry`, and show only when the device gives one. After a
  failure whose reason means the same start would be refused the same way (`SAME_AGAIN` in `words.ts`: the four that
  need the installer, `stale_check`, `not_forward`, and `schema_newer`), there is no Try again. After an update that
  ended ok while the page was open (the page saw it running), "This page is from the version before." and Reload. A
  start the device refused (`started.status` `failed`) is newer than any run, so it comes first, under "The update
  didn't start", and stays until the next start, the next check that works, or a restart of the control app; the page
  has no Dismiss for it. It shows above the last run's ending, never in its place: a refused Finish the update or Try
  again must leave that button (and the run's stages) where they were, or the switch could no longer be finished from
  the page. With no run, it stands alone.
- **The history** is a folded expansion panel above the log, built like it (`History.vue`, its title inside the `h2`).
  It lists `history` from the answer, newest first as the device sends it: the status mark in the Status page's
  shapes (a tick, a cross, a triangle), "0.8.0 → 0.8.1" (a commit, as `commit 6666666`, where a run names no version;
  a row with no from side, as a refused start has, shows its target alone), one line of words from `historyWords` in `words.ts`, and the date and time of its end (or start) in the browser's
  locale. "Updated"; for a failure, the reason's words; "Stopped before it finished"; "Cut off while switching"; and
  for a start the job turned away "Didn't start: another install or update was running" (`busy`) or "Didn't start". An
  empty history says "No update has been run from this page yet."
- **The log** is one expansion panel at the end, its title inside the `h2` as on the Device page, folded on every visit
  and loaded each time it is opened (`GET /update/log`), with Refresh (also when the log is empty) and a Copy button. The run's own log comes first,
  then the two units' journal lines after a blank line, in one bordered box in Vuetify's monospace class that scrolls
  past 360 px and wraps long lines, so nothing scrolls sideways at 375 px.
- **Reason words** (`words.ts`) are one sentence and the next step where there is one, and never the code. The four
  that need the installer end "Update it with the installer." and link the docs' page on updating with the
  installer; `switch_failed` and `health_failed` say the unit may be on the new version and link the Status page. A code this version doesn't know
  reads "The update failed. The log below has the details." The lookups take only the words' own entries
  (`Object.hasOwn`), so an id such as `constructor` is unknown too.

#### What the screenshot review changed

The page was checked in fake mode at 375 px and 1366 px wide: before a check, the Development offer, the Stable offer
(checked in the page), the start's question, a Stable run to its end with the page open and the page opened after it, a
Development run to `build_failed` with the log open, and a second check inside the minute. With the page's answer
replaced: up to date, newer, histories that split, a blocking check and a warning, the unit not answering in the
switch, a run cut off in the switch, one stopped in Build, `health_failed`, a start refused as busy, a run read over an
older run's final file, and one the page can't read.

- "Channel" was the radio group's own small grey label, indented 16 px from the text above it. It is a section heading
  (`h2`) now, as on the Sharing page, and the group takes it as its accessible name.
- The sentence about going back to Stable was part of the Development radio's label, so at 375 px the radio button sat
  in the middle of four lines. It is a line of its own under the choice, lined up with the label.
- A Development offer one commit ahead read "1 changes ... are available". It reads "1 change ... is available".
- The result of a run had no heading, so a page opened days later showed an alert with nothing to say it was about the
  last update. It is under "Last update" now, and a refused start under "The update didn't start", above it.
- With a run cut off or failed, Check for updates and Finish the update (or Try again) were both filled. Check is
  outlined whenever another button is the one to press.
- On the bench the page went quiet in the switch and that surprised the person who pressed Update. The start's question
  and the Switch and Restart rows now say the page stops answering, and for about how long, before and during it. No
  extra confirmation step was added.
- Looked at and kept: in fake mode, after a Stable run ends ok, the page still offers 0.8.1, because the fake unit's
  version doesn't change and the control app doesn't restart. On a unit the control app restarts in the switch and
  forgets the check, so the offer is gone.
- Fake mode writes every stage of a failed run as finished, and so does a device: both writers stamp the failing
  stage too. The page drew that as a column of ticks above the error. A failed run's last row is the failed one now,
  whatever its finish time.
- The wait after a second check inside the minute read "Wait a little before checking again. Wait 19 seconds before
  the next try." The API's message is its first sentence alone now ("A check was made a moment ago."), and the
  client's (`messageOf`, which every page shares) adds the wait.

#### What the second screenshot review changed

The notes, the checks, and the history were checked in fake mode at 375 px and 1366 px wide, with the page's answer
replaced where fake mode has no such state: a Stable offer with notes (raw HTML in them, and a line with no spaces), a
Development offer with its changes, no notes, a list that couldn't be read, a blocking check and a warning, a failed
run and a cut-off switch with the checks beside their buttons, a run that ended ok with a restore point, no known
update source, and the history with one row of each status. A Stable run to its end was followed on the fake device.

- The checks sat after the channel and the Check button, far below a disabled Try again or Finish the update, so the
  reason for a disabled button was a screen away. They sit right above the last run's button now, and above Update
  to ... when there is no such button.
- With a cut-off or failed run and an offer that is ahead, the checks sat above the run's button only, so a disabled
  Update to ... had no reason in sight. The rows that stop it show again right above it.
- A Development offer with no changes listed and nothing left out said the list couldn't be read. It says no pull
  request was merged, which is what an empty whole list means.
- Looked at and kept: the notes' own headings are not bold in the review browser, which has one weight of its font;
  the computed weight is bold.

#### What changed after the page was first finished

- A device test showed "What's new" twice, the part's heading over the release's own first heading, so the part is now
  named for what it shows: "Release notes", or "Changes since this version" on Development, which `Changes` no longer
  repeats.
- A refused start, or one whose answer was lost, left the page on its old state: an idle layout under "An update is
  already running.", or a dead offer with Update still enabled. The page asks the device again after any refusal.
- The page stopped asking at a cut-off switch, which the device normally carries on by itself a moment later. It keeps
  asking while a run is cut off.
- In the seconds after a start, the answer can still hold an older run, so the heading named that run's target over
  its stages. While a start is pending the section says only "Starting the update".
- A Stable run read "Updating to commit 00c7737" until its check had read the version. It names the release tag's
  version until then.
- Try again sat under words that say to use the installer, and after other reasons the same start refuses the same
  way. Those reasons have no Try again; every other one, and one this version doesn't know, keeps it.
- While the device restarted, the rows for Verify and Clean up disappeared. They stay as to come.
- The away notice and "You can close this page." were written in two places, and the ending's button chose what to do
  by its own label. Each is written once now, and the ending says with a flag whether its button finishes a switch.

#### The home page's banner, and the page that isn't answered

Checked in fake mode at 375 px, as an admin and as a viewer: no notice, a run under way, and the ending after it (the
line changed by itself, with the page open), and a cut-off switch with the notice replaced. The "isn't answering" page
was checked with the session's answers and `/update-switching` replaced, for 204 and for 404.

- Kept as it looked: the update line is the same `v-alert` as the Wi-Fi join's, so the two read as one family, and at
  375 px a four-line running notice still leaves the device card in the first screen.
- "2 hours ago" is counted from the moment of the last answer and then once a minute, so a home page left open for a
  day doesn't say "just now" about an update that ended yesterday.

#### Defaults rejected

- A banner for admins only: the viewer is the one who can't see the Software update page and has no other way to know
  why the device goes quiet.
- A "Try again" button on the "isn't answering" page while an update switches: the page already tries by itself, and a
  button next to a red error says something is wrong.
- A progress bar or percentage for the run: the stages take very different times (Build can take half an hour), so a
  bar would stall and jump. The list of stages says where it is.
- A stepper (`v-stepper`) for the stages: its header doesn't fit 375 px, and a run's stages are a list that a later
  version can add to.
- A red error while the unit is away: that is the switch working as it should.
- A toast for "Update started" or the end: the run's own section says it, where the button was.
- Checking for updates when the page opens: the person decides when the unit talks to GitHub.
- A Dismiss for a refused start: the device keeps it until the next start or the next check that works, and a page that
  hid it would show it again on the next visit.
- `v-html`, or a Markdown package that makes HTML, for the notes: they are text from the internet. `ReleaseNotes`
  draws a short list of elements itself, and the page draws no link that isn't GitHub's.
- A table or a timeline for the history: a list of three short lines per run fits 375 px, and a run's date is
  enough to tell them apart.
- Checks hidden under a fold: a disabled button needs its reason in sight, so they sit above it.
- A switch for the channel: a switch reads as taking effect at once, and the channel only says what the next check asks
  about.

### The home button

The apps nginx proxies (Dashboard 2.0, the legacy dashboard, Frigate, the Node-RED editor, and the camera feeds) have
no way back to the control app, and in a phone's sign-in window there's no address bar to retype it in. So nginx adds
one script line to each app's page, and the script draws a button that links to `/`. The nginx side is described in
[tm-control](../../docs/development/tm-control.md#the-home-button).

- **Size.** A round button 40 px across, with a touch target of 46 px (the link's own box plus 3 px on each side that
  take the press). A window under 600 px wide is narrow, and there the button is the icon alone; wider, it's a pill
  with the icon and the device's name, cut with an ellipsis when the name is long. Resting at 60% opacity, it goes solid
  on hover, focus, or touch. It stays 8 px inside the window and clear of a phone's notch and home bar.
- **Two edges.** A drag (a movement of more than 8 px; less is a press, which goes home) ends with the button on the
  left or right edge, whichever is nearer, at the height it was dropped. A button that can rest anywhere
  tends to end up over the middle of a page, and the tuck needs an edge to go to anyway. Its starting spot is the
  bottom right in every app, except Frigate on a narrow screen, where it starts higher on the right edge so it clears
  Frigate's bottom bar.
- **Tuck instead of remove.** Dropping the button within 12 px of an edge, or pressing Escape while it has focus,
  shrinks it to a thin handle that stays on the edge. Pressing the handle brings the button back. There's no setting that
  removes it for good, because once it's gone there is nowhere inside another program's page to offer "show it again".
  Each app's side, height, and tucked state are kept in one `localStorage` entry, `tm-home-button`, keyed by the
  app's path (`dashboard`, `frigate`, `ui`, `nr`, `feeds`). Storage that is missing, refuses writes, or holds something
  unusable means the defaults, quietly.
- **Shadow root.** The button lives in a shadow root, so an app's styles can't change it and its styles can't leak
  into the app. A page that is embedded in another page (a stream inside a dashboard) gets no button, and nothing is
  drawn when printing. The icon is the house from `@mdi/js`; the project's logo, which is the control app's favicon,
  doesn't read as "home" at 20 px.
- **Colors.** The device's `background`, `header_text`, and `body_text` colors (the last for the name), with the control
  app's defaults until the device answers (or if it doesn't).
- **The name.** The script asks `GET /api/v1/system/device` after it draws the button. With an answer, the button shows
  the name and the tab's title becomes `tm-01 · <the app's own title>`, kept in place when the app changes its title
  (Frigate does on every view). Without one, the button is the icon alone and the title is untouched.
- **After a drag.** The click that ends a drag is swallowed once, and only if it comes straight away (Enter on the
  focused link makes a click of its own, later). A hover with no button down cancels a drag whose release was missed.

What was considered and rejected:

- A full-width bar on top of every app. Frigate and the Node-RED editor size themselves to the full window, so a bar
  pushes their bottom edge off the screen. Avoiding that means wrapping each app in a frame, which hides the app's real
  address; bookmarks, the return-after-login link, and the sign-in window's downloads all depend on it.
- Each app's own hooks. The Node-RED editor can load an extra script and the dashboards can carry a link, but Frigate
  and go2rtc offer nothing: three mechanisms, a change to the flows, and two apps still without a way home.
- A service worker that adds the button in the browser. Service workers need HTTPS, and the device serves plain HTTP.
- The device's name written into the page by nginx, which is one more copy made at install and stale after a rename.
- A hand-written script beside nginx's static files: no type check, and its tests would need a setup of their own.
