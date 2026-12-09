# radar-settings: the radar's own settings on the Device page (PR 1, PR 2, and PR 3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Series:** `radar-settings`, three planned. **PR 1** = the device side: three typed keys for a radar (its speed unit, the slowest speed it reports, and its signal threshold), the extra commands as a list with one rule for line endings, and a start step that moves hand-set commands into the keys. **PR 2** = the control app's API: read and save a radar's settings. **PR 3** = the Device page's "Radar settings" section, the Mounting page's row, and the guides. PR 2 is stacked on PR 1 and PR 3 on PR 2. PR 1 is benched alone on a unit with a radar; PR 2 and PR 3 are benched once, on PR 3's head.

**Goal:** An administrator sets a radar's speed unit, slowest speed, signal threshold, and extra commands on the Device page, sees what the radar reports back, and no longer edits `config.yml` by hand for any of them.

**Architecture:**
- **Three typed keys sit beside the two cosine keys.** Node-RED's "init config defaults" builds the radar's commands from them, in the places the fixed commands have today, so a radar with nothing set is sent the same bytes as before.
- **One Python file holds every rule** (`core/radar_settings.py`): the units, the defaults, the limits, which commands a key owns, and the line ending an extra command gets. The flows repeat its tables and prefixes, and flows tests hold the two together. The page holds none of it.
- **A start step converts an old file.** When Node-RED starts, a hand-set `R>`, `M>`, or unit command moves out of the extra commands into its key, as the cosine angles did.
- **The control app writes `config.yml` itself,** through a route, as the Mounting and Cameras pages do. No root job. The config watch then runs the radar's setup, and the save waits for the radar's newer answer.
- **The page is one section with one small form per radar.** Its sentences are one JSON table keyed by the API's reason codes, held to the backend's list by a test.

**Tech Stack:** Node-RED function nodes (JavaScript), Python 3.13 (FastAPI, Pydantic, the round-trip YAML writer already in use), Vue 3 and Vuetify 3 (components and utility classes only), TypeScript, Vitest, pytest, Material for MkDocs. No new dependency, no tmdb migration, no `state.sqlite` migration.

**Spec:** "What it must do" below. Where it differs from the design it came from, this plan wins.

**Repo:** `glossyio/traffic-monitor`. PR 1 on `feature/radar-settings-keys/462` off `dev`; PR 2 on `feature/radar-settings-api/463`, stacked on PR 1's branch; PR 3 on `feature/radar-settings-page/464`, stacked on PR 2's. Issues: parent #461, PR 1 #462, PR 2 #463, PR 3 #464; each PR's body says `Closes` for its own. All paths below are relative to the repo root.

**Status:** written 2026-12-06 against `dev` at `476f9db8`.
- **Base:** `dev`. The Mounting page's rows and help buttons are merged (#439, #440), so this series is the one that changes the row "The radar reports".
- **Open work that shares files:** an outside pull request (#419) adds an air-quality dashboard tab and changes `flows.json`. This series changes two function nodes on the `init-config` tab and nothing on its tabs. Whichever merges second merges `dev` in and applies its own change again by node id, with the file re-serialized as Node-RED writes it; nobody merges the JSON text by hand.
- **Not open yet, same files:** the two unbuilt pieces of `data-overhaul` (#442, #443) may touch `flows.json`, `config.yml.j2`, or `CLAUDE.md`. Check at each kickoff.

**Size** (estimates):

| | Files | Lines | To maintain afterwards |
|---|---|---|---|
| PR 1 | about 14 | +1,300, −150; over half tests | One rules file (about 150 lines), about 90 more lines in "init config defaults", one start step (about 120 lines), three keys in the config reference |
| PR 2 | about 14 | +1,100, −100; half tests | A module of about 260 lines (two routes), one reader and one writer in `NodeRedConfig` (about 90 lines), about 40 lines of fake mode |
| PR 3 | about 18 | +1,300, −60; half tests | Two components (about 110 and 230 lines), one JSON table of about 25 sentences, one section in two guides |

**Bench needs:** one unit with a radar (an OPS243-A), twice. PR 1 alone: about two hours, starting with the questions in Task 1. PR 3's head: about two hours of the builder's logged checks, then the maintainer's five tasks on a phone. Node-RED restarts several times, the radar's unit is changed and put back, and `setup_radar` gains rows. Nothing is reflashed, no database is reset, and Frigate's detection stays off. The unit is asked for at build time, not before.

## Decisions

Each is marked with where it came from: **(maintainer, date)**, **(design)**, **(code)** for what the repository already does, or **(call)** for this plan's own, which the maintainer reads.

1. **Three keys, named as `setup_radar` names what the radar answers:** `speed_unit`, `speed_min`, `magnitude_min`, under `sensors.radars.<name>`. **(call)** They are settings, and the same words in the setup history are what the radar said; the two are compared by name.
2. **A drop-down for the speed unit, with all five units of the maker's note:** mph, km/h, m/s, ft/s, cm/s. **(maintainer, 2026-12-06)** This sets aside the earlier rule that the radar's units get no box. It holds because every reading carries its own unit and the event step already converts between all five.
3. **The key holds the radar's own word for the unit:** `mph`, `kmph`, `mps`, `fps`, `cmps`. **(maintainer, 2026-12-07, after asking the radar)** The bench radar answers these words to `U?` and reports them in its readings. One vocabulary: what is saved, what `setup_radar.speed_unit` holds, and what the page compares are the same text.
4. **No box for range units.** **(maintainer, 2026-12-06)** Only the maker's range radars have them, and the flows read no range. A range radar's unit can go in the extra commands.
5. **No other box:** not the fastest speed, the strongest signal, or the transmit power. **(maintainer, 2026-12-06)** The list covers them.
6. **The slowest speed is a number in the radar's own unit.** **(maintainer, 2026-12-06)** The box shows that unit after the number.
7. **Blank means the same speed as 5 mph:** 5 mph, 8 km/h, 2.2 m/s, 7.3 ft/s, 224 cm/s. **(maintainer, 2026-12-06)** A typed number stays as typed when the unit changes, and the page says to check it.
8. **Limits.** `speed_min`: 0 to 10000, one decimal. `magnitude_min`: a whole number from 0 to 65535. 0 turns a limit off, as the maker's note says of `R>0` and `M>0`. **(call)** One rule for every unit; the read-back is what catches a typing mistake.
9. **The commands keep their places.** The unit's command goes where `US` is, `M>` and `R>` stay where they are. **(call, for his read)** An earlier answer moved the two to after the extra commands, so that a unit set there couldn't change what the number means. With the unit as a key, and a unit command refused in the list, nothing after `R>` can change the unit, and a radar with nothing set is sent today's exact bytes.
10. **Line endings by length.** An extra command of one or two characters is sent as typed; a longer one gets a line feed. **(maintainer, 2026-12-06)** An entry that already ends in a line ending (a hand-typed old file) is sent as it is. **(call)**
11. **The list is a YAML list.** The control app writes one; the flows read a list or the old string that holds a JSON list, for good. The installer's template writes `[]`. The start step rewrites a list only when it changes it. **(design; the last sentence is a call:** a rewrite of every device's file for form alone would leave a kept backup on each.)
12. **What the list refuses:** a command a key owns (`^/`, `R>`, `M>`, and the five unit commands), a character outside printable ASCII, more than 80 characters, an empty row, and a twenty-first command. **(design; the numbers are calls.)** 80 holds the longest command in the maker's note (a network's password); 20 keeps a setup inside the 30 seconds the setup guard allows a radar.
13. **In the flows, a refused entry is not sent,** and the list gets one config error for each kind, by key path, never the entry's text. **(code:** as a `^/` entry today.)
14. **The start step moves a hand-set `R>n`, `M>n`, or unit command into its blank key.** The last one in the list counts; beside a key that is set the entry is removed; one that doesn't read is left, with a warning by key path. **(code:** as the cosine step.) A radar that an extra `UK` had set to km/h gets 8 km/h from then on, which may open one `setup_radar` row. **(call, for his read)**
15. **Removing a command doesn't undo it.** The setup ends with `A!`, which stores the radar's settings, so a setting stays until another command changes it. The page says so. No factory reset is sent. **(code and call)**
16. **Where a command can go** is in "What it must do". In short: no upload, no log line, no audit row, no diagnostics; on the device, `config.yml`, its backups, and the restore points; off the device, a copy a person saves. Nothing is kept in `state.sqlite`, so `tmsetup.sh -f` puts a radar's settings back to the installer's. **(code and call)**
17. **The audit row** `radar.settings` holds the radar's key, the names of the settings that changed, and how many extra commands there are, never a command's text. **(maintainer)**
18. **A route, not a root job.** A new module, `radars`, for administrators: `GET /radars/settings` and `PUT /radars/{name}/settings`. **(call)** Sending a radar its settings again (#428) and adding a radar would later live in the same module and section.
19. **A save waits up to 20 seconds for the radar,** as a Mounting save does: confirmed means the radar answered after the save with the unit, the slowest speed, and the threshold the file asks for. An extra command can't be confirmed by itself. **(code and call)**
20. **A radar that is off shows in the section.** Its settings are saved and nothing is sent until it is on; the save doesn't wait. **(call)**
21. **The Mounting page's row drops the two values and links to the section.** **(design)**
22. **Three pull requests and two benches.** **(maintainer, 2026-12-06)**
23. **`FieldHelp.vue` moves to `src/components/`,** since two pages now use it. **(call)**
24. **The docs link the maker's newest API note** (revision AF, September 2026) in place of revision Y. **(call)**

## Where this plan stops

- No range units and no range readings. No box for any other setting of the radar.
- Sending a radar its settings again without a change (#428), and adding a radar from the control app, are later work in the same section.
- No factory reset of the radar, and no way to send a command once without saving it.
- The dashboards' fixed numbers (cars over 25, the list of events over 20) stay numbers in the device's speed unit, as the guide already says.
- Recorded speeds are never converted. Rows written before a change of unit keep their unit.
- `setup_radar`, the upload's lists, tmdb, and `state.sqlite` don't change.
- Where the angle into the road sits on the Mounting page is left alone.

## Global Constraints

- **The Mounting form owns the two angles.** Nothing here sends `^/`, and the list refuses it.
- **A setting the flows need in order to read the radar gets no box.** The report format (`OJ`, `OU`, `OT`, `ON`, `OS`, `O3`, and the rest) stays fixed. The unit is the one exception (Decision 2).
- **Nothing set means nothing changes.** For the installer's `config.yml`, `FIXED_RADAR_COMMANDS` in `script/tests/test_node_red_flows.py` is not edited, and a radar's `api_commands` is that list and the two zero angles.
- **No secret and no command text** in a log line, an audit row, an error, a warning, or a job's output. Errors name a key's path or a reason code. Tests use made-up commands, and no test prints one on failure beyond pytest's own diff.
- **The rules live once, in Python.** The flows repeat tables and prefixes only, each pinned by a flows test. The page formats and chooses words by the API's codes and flags; it works out no default, limit, or comparison.
- **The API only gains.** `RadarInForce` keeps its nine fields and its name; no existing assertion in `tests/test_api_mounting.py` is edited except an import path.
- **`flows.json` is edited by a script and written as Node-RED writes it:** `json.dumps(flows, indent=4, ensure_ascii=False)`, no trailing newline. The diff touches the two function nodes' `func` and nothing else.
- **Conventional Vuetify 3.** Components, props, and utility classes. No new `<style>` block beyond the one `scroll-margin-top` rule the section needs, and no new dependency.
- **375 px first.** No horizontal scroll at 375 or at 320 px. Every press target is at least 44 px. Nothing depends on hover.
- **The hotspot with no internet.** No request to anywhere but the device's own API. Icons come from `@mdi/js`.
- **Tests first,** each task. The UI suite runs in the device's pinned Node image; the backend suites run once under Python 3.13 or 3.12 before a push.
- **UI tasks** load `frontend-design`, `superpowers:test-driven-development`, and `superpowers:verification-before-completion`. The constraints here win over the design skill's taste.
- **Each new component starts with a comment that says what it is for.** The maintainer reads all UI code and has little front-end experience: small files, plain names, no cleverness.
- **No dev Pi is contacted** without the maintainer's word, and Frigate's detection, snapshots, and recording are never turned on.
- **Docs ride with the code.** No project, product, or service is named as an example of anything; the maker's API note is linked as the docs already do.
- **Commits** end with the repository's `Assisted-by` trailer block. No AI-provenance comments in code.

## Review Focus

What the spec implies and no task's tests would otherwise exercise, most likely first. Each has its test in the task named.

1. **A hand-edited list in a shape nobody planned:** a YAML list that holds a number or a mapping, a string that isn't JSON, thirty entries, an entry of spaces. Expected: the radar still gets the Traffic Monitor's own commands and its angles, the list gets one config error by key path, and the page shows the list as unreadable until a save replaces it (Tasks 4, 10, and 11).
2. **The unit changes while a slowest speed is typed.** Expected: the number is kept, the page says it is now read in the new unit, and the radar's answer is compared in that unit (Tasks 3, 12, and 18).
3. **The radar never answers:** unplugged, off, Node-RED stopped, or a firmware that leaves a fact out. Expected: the save completes and says the radar hasn't confirmed, nothing waits longer than 20 seconds, and a fact the answer doesn't carry is not counted as a difference (Tasks 11, 12, and 18).
4. **The file changes under the form:** a second administrator, or a hand edit, between loading and Save. Expected: a 409, the page says the settings changed and loads them again, and nothing is half written (Tasks 12 and 18).
5. **The page and the API are of different versions for a moment during an update.** Expected: with no `/radars/settings` route the section says it couldn't load and offers Try again, and the rest of the Device page works; the Mounting row's link still opens the Device page (Task 19).

## What it must do

### The keys

Under `sensors.radars.<name>`, beside `enabled` and the two cosine keys:

| Key | A value that counts | Blank or missing | What the radar is sent |
|---|---|---|---|
| `speed_unit` | `mph`, `kmph`, `mps`, `fps`, or `cmps` | `mph` | `US`, `UK`, `UM`, `UF`, or `UC` |
| `speed_min` | a number from 0 to 10000 after rounding to one decimal | the same speed as 5 mph in the radar's unit: 5, 8, 2.2, 7.3, or 224 | `R>` and the number, such as `R>5` or `R>2.2`, and a line feed |
| `magnitude_min` | a whole number from 0 to 65535 | 20 | `M>` and the number, and a line feed |
| `opt_api_commands_array` | a list of text | no extra commands | each entry that isn't refused, in order |

- A value that doesn't count is read as blank, with a config error that names the key's path and never the value: `<path>.speed_unit isn't one of mph, kmph, mps, fps, cmps`, `<path>.speed_min isn't a number from 0 to 10000`, `<path>.magnitude_min isn't a whole number from 0 to 65535`.
- A number is written in a command without a trailing `.0`: `5`, `2.2`, `224`.
- After "init config defaults", a radar's entry in `global.config` holds what is in force: the unit's word, and the two numbers as sent.
- A radar that is off is settled the same way and sent nothing, as today.

### What the radar is sent

The setup's order doesn't change: `PI`, the clock, the time zone, then this list, then `PA` and `A!`.

```text
OJ  <unit>  F2 S2 K+ IG ON OU OT Oh Oc @O @|300⏎  OM  M><threshold>⏎  OS  R><slowest speed>⏎  O3
<each extra command>
^/+<inbound>⏎  ^/-<outbound>⏎
```

`⏎` is a line feed. With no key set, `<unit>` is `US`, the threshold is 20, and the slowest speed is 5: byte for byte what a radar gets today.

### Extra commands

**The forms read.** A YAML list of text. A string that holds a JSON list of text, as older files have. Blank or missing: none. Anything else: none, and the error `<path>.opt_api_commands_array isn't a list of text`.

**Each entry,** in order:

1. One line ending at its end (`\r\n`, `\n`, or `\r`) is set aside. The rest is the entry's text.
2. A text the table below refuses is not sent.
3. Otherwise the radar is sent the text, then the entry's own line ending if it had one; without one, nothing more when the text is one or two characters, and a line feed when it is longer.

| Code | The rule, checked in this order | The flows' config error, after the list's path | The page's sentence |
|---|---|---|---|
| `empty` | nothing but spaces | ` holds an entry that isn't 1 to 80 printable characters, which is never sent.` | Type a command, or remove this row. |
| `characters` | a character outside space to `~` | the same | Use letters, digits, and symbols only. |
| `too_long` | more than 80 characters | the same | Too long: 80 characters at most. |
| `cosine` | starts with `^/` once trimmed | today's sentence, unchanged | This sets the speed correction. Change the angle on the Mounting page. |
| `speed_min` | starts with `R>` once trimmed | ` holds a slowest-speed command (R>), which is never sent from there. Set speed_min.` | This sets the slowest speed. Use the box above. |
| `magnitude_min` | starts with `M>` once trimmed | ` holds a signal-threshold command (M>), which is never sent from there. Set magnitude_min.` | This sets the signal threshold. Use the box above. |
| `speed_unit` | is `UC`, `UF`, `UK`, `UM`, or `US` once trimmed | ` holds a speed unit command, which is never sent from there. Set speed_unit.` | This sets the speed unit. Use the box above. |

- Letter case counts: `r>`, `m>`, and `uC` are a range radar's commands and pass.
- At most 20 entries are read. A longer list gets ` holds more than 20 commands; the rest are never sent.` The page's sentence, for the list: "20 commands at most." (code `too_many`).
- The list gets each error once, however many entries earn it.
- The flows send an entry's text as the file holds it. The API trims each command before it checks and stores it.

### The start step

`tm-control migrate --node-red-radar-settings <config.yml>` is the fourth `ExecStartPre` line of `node-red-tm.service`, after `--node-red-street` and before `tmdb_device_id.py`: as the code owner, under `timeout 60`, failure ignored. `--dry-run` prints what it would do. For each radar whose list reads (in either form) and holds an `R>`, `M>`, or unit entry:

- **`R>n`:** `n` is read as `speed_min` is. The last entry that reads counts. With the key blank, the key is written; with the key set, the entry is only removed. An entry that doesn't read is left where it is, with a warning by key path.
- **`M>n`:** the same, for `magnitude_min`.
- **A unit command:** the last counts. `US` beside a blank key is only removed, since mph is what a blank key means.
- **New keys** go after the last of `enabled`, `cosine_inbound_deg`, and `cosine_outbound_deg` that the radar has, in the order `speed_unit`, `speed_min`, `magnitude_min`.
- **The list** is written back without the moved entries, as a YAML list. A list the step doesn't change keeps the form it has.
- Nothing printed holds a value or a command: each line names key paths, as "moved the R> command in `<path>` into `<path>.speed_min`".
- `^/` entries are the cosine step's, which runs first.

### The API (PR 2)

Module `radars`, for administrators only, mounted after `location`.

**`GET /api/v1/radars/settings`** answers:

```text
units:    [{value, label, speed_min_default}]        the five, in the order mph, km/h, m/s, ft/s, cm/s
limits:   {speed_min_max, magnitude_min_max, magnitude_min_default, command_max, commands_max}
reported: bool                                       false when Node-RED didn't answer
radars:   [{
  name, enabled,
  speed_unit,                 the key as the flows read it
  speed_min, magnitude_min,   the typed values; null for blank
  extra_commands,             each without its own line ending; [] when the list can't be read
  commands_readable,          false when the key is neither a list of text nor blank
  expected: {speed_unit, speed_min, magnitude_min},   what the radar should answer for this file
  reported,                   RadarInForce, or null
  differs                     whether what the radar reports isn't what is expected; null with no answer
}]
```

- Every `sensors.radars` entry that is a mapping is listed, on or off, in the file's order.
- `differs` compares the unit's word, the slowest speed (apart by 0.05 or more), and the threshold. A fact the answer doesn't carry isn't compared; with none of the three, `differs` is null.
- A settings file that can't be read is answered as the Mounting routes answer it.

**`PUT /api/v1/radars/{name}/settings`** takes `{speed_unit, speed_min, magnitude_min, extra_commands}` (the two numbers null for blank).

- 404 `unknown_radar` when the file has no such radar.
- 422 `validation`, message "Some values can't be saved.", with `detail: {errors: [{field, index, reason}]}`. `field` is one of the four; `index` is the command's place in the list, else null; `reason` is `not_a_unit`, `speed_min_range`, `magnitude_min_range`, `too_many`, or one of the table's seven codes. Every problem is listed, not only the first. Nothing the client sent is in the answer.
- It writes the three keys and the list through `NodeRedConfig`, with a backup beside the file, and answers 409 `changed` on a concurrent edit, as a Mounting save does. A blank number removes its key; `mph` removes `speed_unit`; an empty list is written as `[]`.
- When the file changed and the radar is on, it waits up to 20 seconds for the radar's answer.
- It answers `{radar, saved, confirmed}`: `radar` as `GET` gives it, `saved` whether the file changed, `confirmed` true or false after a wait, and null when there was none.
- One audit row when the file changed: action `radar.settings`, detail `<name>: <the changed settings' names>; commands=<n>`.

### The Device page's section (PR 3)

For administrators, after "Tokens and keys" and before "Diagnostics". Closed when the page opens; opened by its heading or by a link to `/device#radar-settings`. At 375 px, opened, one radar:

```text
| ^ Radar settings                       |
|   TM_RADAR_SERIAL_PORT_00              |
|   OPS243-A, firmware 1.2.1.            |
|   [ Speed unit            mph     v ](?)|
|   [ Slowest speed reported       mph ](?)|
|     Blank uses 5 mph.                  |
|   [ Signal threshold                ](?)|
|     Blank uses 20.                     |
|   Extra commands                    (?)|
|   Sent after the Traffic Monitor's own,|
|   top to bottom, each time the radar   |
|   is set up.                           |
|   [ R<60                    ] Remove   |
|   Add a command                        |
|   (!) A command can change the kind of |
|       report the radar sends. ...      |
|   Saving sends these to the radar now  |
|   and each time it is set up. ...      |
|   [ Save ]                             |
```

Every sentence, and when it shows:

| Where | Sentence |
|---|---|
| Under the radar's name | "OPS243-A, firmware 1.2.1." from the radar's answer, as the Mounting row builds it. With no answer: "No answer from the radar yet." |
| A radar that is off | "This radar is off. Its settings are saved, and sent when it is turned on." |
| Speed unit, help | "The unit the radar reports speeds in. The Traffic Monitor sets mph unless you change it. Speeds recorded from then on are in the new unit; earlier records keep theirs." |
| Slowest speed reported, hint | "Blank uses 5 mph." with the API's default for the unit chosen in the form. |
| Slowest speed reported, help | "The radar reports nothing slower than this. 0 turns the limit off." |
| Under it, when the form's unit isn't the saved one and the box holds a number | "This number is now read in km/h. Check it." |
| Signal threshold, hint | "Blank uses 20." |
| Signal threshold, help | "The radar reports nothing weaker than this. 0 turns the limit off. The maker calls it magnitude." |
| A box out of range | "A number from 0 to 10000." or "A whole number from 0 to 65535." |
| A unit the API doesn't list | "Choose one of the listed units." |
| The radar reports other values | "The radar reports 7 mph and 20, not the values saved." and a **Check again** button, which loads the section again. |
| Extra commands, under the heading | "Sent after the Traffic Monitor's own, top to bottom, each time the radar is set up." |
| Extra commands, help | "Type each command as the maker's API note writes it, with no line ending. The device adds the ending a command needs. A command is kept as typed in the device's settings file and in its backups, so think twice before putting a password in one." |
| The list can't be read | "The extra commands in the settings file can't be read. Saving replaces them with the list here." |
| Whenever the list has a row | "A command can change the kind of report the radar sends. The Traffic Monitor may then record no speeds, or wrong ones." |
| Whenever a loaded row is gone from the form | "Removing a command stops sending it. It doesn't undo it: the radar keeps a setting until another command changes it." |
| Above Save | "Saving sends these to the radar now and each time it is set up. It starts no new deployment; the setup history notes what changed." |
| Beside Save, while waiting | "Waiting for the radar to confirm…" |
| After a save | "Saved. The radar confirmed." / "Saved. The radar hasn't confirmed yet." with **Check again** / "Saved." for a radar that is off. |
| Save is off | When the form is as loaded. |
| A 409 | "The settings changed since this page loaded. They have been loaded again." |
| The section can't load | "Couldn't load the radar settings." and **Try again**. |
| No radar in the file | "This device has no radar set up." |

- The unit's choices read "mph", "km/h", "m/s", "ft/s", "cm/s", from the API.
- **Remove** is a text button; **Add a command** adds an empty row and is off at 20 rows.
- A refused command shows its sentence under its row after Save, and the save writes nothing.
- A viewer sees no section.

### The Mounting page's row (PR 3)

The row "The radar reports" keeps its title and the angles' sentences, and ends with the model line, "OPS243-A, firmware 1.2.1." The slowest speed and the threshold are no longer shown there. The link is a sentence at the end of the radar's section, outside the folded rows: "This radar's other settings are under Radar settings on the Device page.", the words "Radar settings on the Device page" a link to `/device#radar-settings`.

### Where a command can go

- **Uploads:** nowhere. The upload's lists name no key of `config.yml`, and the setup history takes only the radar's listed answers.
- **Logs:** nowhere. The flows' errors name key paths. No debug node on the radar's tab writes to the journal (a test now holds that), and Node-RED keeps its context in memory.
- **The audit log:** a count.
- **The diagnostics:** `config.yml` isn't in them. As a backstop, each extra command of six characters or more, and the part after its first `=` when that is six or more, joins the values the diagnostics blank out.
- **On the device:** `config.yml`, its ten newest backups beside it and any that a start step kept, and the update's restore points (root only).
- **Off the device:** a copy of `config.yml` that a person saves. The backup guide says so.

### Docs

- `docs/use/device-health.md`: a "Radar settings" section after "Tokens and keys", and its line in "What viewers see".
- `docs/configuration/node-red-config.md`: the three keys, the list's two forms, the line-ending rule, what the list refuses, and the link to the maker's newest note.
- `docs/use/location.md`: the row's new last line.
- `docs/use/backup.md`: a saved copy of the settings holds the extra commands as typed.
- `docs/data-and-payloads/radar-payload.md` and `events-payload.md`: "mph unless another unit is chosen under Radar settings", and the unit words Task 1 saw in a reading.
- `docs/development/tm-control.md`, `tm-control/ui/README.md`, and `CLAUDE.md`, in the PR that changes what each describes.

## Files

**PR 1**

| File | What |
|---|---|
| `tm-control/backend/tm_control/core/radar_settings.py` (new) | Every rule: units, defaults, limits, owned commands, refusals, endings. |
| `tm-control/backend/tm_control/core/migrate.py`, `cli.py` | The start step and its flag. |
| `container/node-red-tm/data/flows.json` | "init config defaults": the keys, the commands, the list. |
| `container/node-red-tm/node-red-tm.container.j2`, `container/node-red-tm/config/config.yml.j2` | The fourth start line; the list's default `[]`. |
| `tm-control/backend/tests/test_radar_settings_rules.py`, `test_radar_settings_migration.py` (new) | Tests. |
| `script/tests/test_node_red_flows.py`, `test_tmsetup_templates.py`, `fixtures/radar_rounds.json` | Tests; a round in another unit from Task 1. |
| `docs/configuration/node-red-config.md`, `docs/data-and-payloads/radar-payload.md`, `events-payload.md`, `docs/development/tm-control.md`, `CLAUDE.md` | Docs. |
| `design/plans/2026-12-06-radar-settings.md` (new) | This plan's public copy. |

**PR 2**

| File | What |
|---|---|
| `tm-control/backend/tm_control/modules/radars/__init__.py`, `router.py`, `reported.py` (new) | The module; the radar's answer readers, moved from `location/router.py`. |
| `tm-control/backend/tm_control/modules/__init__.py`, `modules/location/router.py`, `modules/location/config.py` | Mount it; import the moved readers; the reader and writer of the keys. |
| `tm-control/backend/tm_control/fake.py`, `modules/system/diagnostics.py` | Fake radars answer the file's settings; the backstop. |
| `tm-control/backend/tests/test_api_radars.py` (new), `test_location_config.py`, `test_fake_nodered.py`, `test_openapi_document.py`, the diagnostics' tests | Tests. |
| `tm-control/ui/src/api/openapi.json`, `schema.d.ts` | Regenerated. |
| `docs/development/tm-control.md`, `docs/use/backup.md`, `CLAUDE.md` | Docs. |

**PR 3**

| File | What |
|---|---|
| `tm-control/ui/src/components/FieldHelp.vue` | Moved from `modules/location/`. |
| `tm-control/ui/src/modules/device/RadarSettings.vue`, `RadarSettingsForm.vue` (new) | The section; one radar's form. |
| `tm-control/ui/src/modules/device/radarSettingsWords.json` (new) | The sentence for each reason code. |
| `tm-control/ui/src/modules/device/DevicePage.vue` | Shows the section. |
| `tm-control/ui/src/modules/location/radarAim.ts`, `RadarAim.vue`, and the files that import `FieldHelp` | The row; the import. |
| `tm-control/ui/tests/radar-settings.spec.ts` (new), `device-page.spec.ts`, `mounting-page.spec.ts`, `fake-api.ts` | Tests. |
| `script/tests/test_radar_settings_words.py` (new) | Holds the words to the backend's codes. |
| `docs/use/device-health.md`, `docs/use/location.md`, `docs/assets/images/device-radar-settings.png` (new), `location-mounting-radar.png`, `tm-control/ui/README.md`, `CLAUDE.md` | Docs. |

## Part A: radar-settings PR 1, the radar's settings as keys

### Task 1: Ask the radar

No code. On a bench unit with a radar, with the maintainer's word, and with the PR's Pi checks recorded by `tmdev check` (`--host` on every command). It uses what `dev` does today: an entry typed into `opt_api_commands_array` in the unit's `config.yml`, then the radar's answer in `GET /tm-internal/status` (`radars.<name>.info`) and the newest `setup_radar` row. Tasks 2 to 5 may start beside it; Task 6 waits for it.

- [ ] **Step 1:** Note the radar's `info` as found, and keep a copy of the unit's `config.yml`.
- [ ] **Step 2: The unit's words.** For each of `UK`, `UM`, `UF`, `UC`, then `US`: add the entry, wait for the answer, and record `info.speed_unit` and the unit a reading carries (`radar_timed_speed_counts.units`, which arrives without traffic). Expected for Decision 3: `kmph`, `mps`, `fps`, `cmps`, `mph`.
- [ ] **Step 3: What a change of unit does to the slowest speed.** With `UK` as the only entry, record `info.speed_min`: 5 (the number is kept) or about 8 (the radar converted it). Either fits the plan; the docs say which.
- [ ] **Step 4: Decimals and zero.** `R>2.2\n`: is `info.speed_min` 2.2? Then `R>0\n` and `M>0\n`: what do `info.speed_min` and `info.magnitude_min` hold? If the radar takes no decimal, Decision 7's table becomes 5, 8, 2, 7, 224 and `speed_min` a whole number: tell the maintainer before Task 2 is committed.
- [ ] **Step 5: The line ending.** `R<60` with no ending: does `other_answers.speed_max` change? Then `R<60\n`: it should read 60. Then `R<0\n` to undo.
- [ ] **Step 6:** Put `config.yml` back, wait for the answer, and confirm `info` is as Step 1 found it. Record each answer and, for Step 2's km/h round, add the radar's answers to `script/tests/fixtures/radar_rounds.json` as a second round (no serial number is in a round; the engine never asks for one).
- [ ] **Step 7:** If an answer contradicts a Decision, stop and tell the maintainer which, with what the radar said.

### Task 2: `core/radar_settings.py`, the rules

**Files:** Create `tm-control/backend/tm_control/core/radar_settings.py`; test `tm-control/backend/tests/test_radar_settings_rules.py`.

**Interfaces, produced:**

```python
UNITS: dict[str, Unit]            # by the radar's word, in the order mph, kmph, mps, fps, cmps
class Unit(NamedTuple): command: str; label: str; speed_min_default: float
DEFAULT_UNIT = "mph"
SPEED_MIN_MAX = 10000
MAGNITUDE_MIN_DEFAULT = 20
MAGNITUDE_MIN_MAX = 65535
COMMAND_MAX = 80
COMMANDS_MAX = 20
REASONS = ("empty", "characters", "too_long", "cosine", "speed_min", "magnitude_min", "speed_unit")   # a command's
SAVE_REASONS = ("not_a_unit", "speed_min_range", "magnitude_min_range", "too_many", *REASONS)       # all a save can answer

def read_unit(value) -> str | None            # the word when it is one of UNITS' keys, else None
def read_speed_min(value) -> float | None     # a real number (not a bool), one decimal, 0 to SPEED_MIN_MAX
def read_magnitude_min(value) -> int | None   # a whole number (5.0 counts, True doesn't), 0 to MAGNITUDE_MIN_MAX
def number_text(value: float) -> str          # 5.0 -> "5", 2.2 -> "2.2"
def split_ending(entry: str) -> tuple[str, str]   # ("R<60", "\n"); one ending at most
def owner(text: str) -> str | None            # "cosine", "speed_min", "magnitude_min", "speed_unit", or None
def refusal(text: str) -> str | None          # one of REASONS, in that order, or None
def sent(entry: str) -> str | None            # what the radar gets for a list entry; None when refused
def owned_value(text: str) -> tuple[str, object] | None   # ("speed_min", 3.0), ("speed_unit", "kmph"), (key, None) when it doesn't read
def expected(unit, speed_min, magnitude_min) -> tuple[str, float, int]   # blank filled in: what the radar should answer
```

- [ ] **Step 1: Write the failing tests.** Tables, one row a case:
  - `UNITS` is exactly `{"mph": ("US", "mph", 5), "kmph": ("UK", "km/h", 8), "mps": ("UM", "m/s", 2.2), "fps": ("UF", "ft/s", 7.3), "cmps": ("UC", "cm/s", 224)}`, in that order, and each default is within 2 percent of 5 mph (`default * metres per second of the unit` against `5 * 0.44704`).
  - `read_speed_min`: `5` → 5.0, `2.24` → 2.2, `0` → 0.0, `10000` → 10000.0; `None`, `""`, `"5"`, `True`, `-0.1`, `10000.06`, `float("nan")`, `[5]` → None.
  - `read_magnitude_min`: `20` → 20, `20.0` → 20, `0` → 0, `65535` → 65535; `20.5`, `-1`, `65536`, `"20"`, `True`, `None` → None.
  - `refusal`: `""` and `"   "` → `empty`; `"OL\n"` and `"R<60é"` → `characters`; 81 characters → `too_long`, 80 → None; `" ^/+20"` → `cosine`; `"R>3"` → `speed_min`; `"M>30"` → `magnitude_min`; each of `UC UF UK UM US` → `speed_unit`; `"r>3"`, `"m>30"`, `"uC"`, `"R<60"`, `"OL"`, `"$C=my network"` → None.
  - `sent`: `"OL"` → `"OL"`; `"R<60"` → `"R<60\n"`; `"R<60\n"` → `"R<60\n"`; `"OL\n"` → `"OL\n"`; `"K=2\r"` → `"K=2\r"`; `"R>3\n"` → None.
  - `owned_value`: `"R>3\n"` → `("speed_min", 3.0)`; `"R> 2.24"` → `("speed_min", 2.2)`; `"R>abc"` → `("speed_min", None)`; `"M>30"` → `("magnitude_min", 30)`; `" UK "` → `("speed_unit", "kmph")`; `"OL"` and `"^/+20"` → None.
  - `expected("kmph", None, None)` → `("kmph", 8, 20)`; `expected("mph", 7.0, 30)` → `("mph", 7.0, 30)`.
- [ ] **Step 2:** Run them; they fail on the missing module.
- [ ] **Step 3:** Write the module. Rounding is half away from zero on the double's exact value, as `cosine_command` in `core/migrate.py` rounds, so the flows' `toFixed(1)` agrees. Printable means `" " <= c <= "~"` for every character. The file's first comment says what it is: the one place the radar's settings are ruled, which the flows repeat and tests hold.
- [ ] **Step 4:** Run the tests; they pass. Commit.

### Task 3: The three keys in "init config defaults"

**Files:** Modify `container/node-red-tm/data/flows.json` (node `94136e5a6f092bb6`); test `script/tests/test_node_red_flows.py`, beside the cosine tests, with `radar_config` and `radar_setup`.

**Interfaces, produced:** a radar's settled entry holds `speed_unit` (the word), `speed_min` and `magnitude_min` (the numbers sent), and `api_commands` in the spec's order.

- [ ] **Step 1: Write the failing tests.**
  - `test_a_new_devices_radar_is_sent_what_it_was`: `radar_setup(new_device_config())` gives `[*FIXED_RADAR_COMMANDS, *ZERO_COSINE]`, with `FIXED_RADAR_COMMANDS` as it is today, and no error.
  - `test_radar_setting_keys`, parametrized: `{}` → `US`, `M>20\n`, `R>5\n`; `{"speed_unit": "kmph"}` → `UK`, `R>8\n`; `mps` → `UM`, `R>2.2\n`; `fps` → `UF`, `R>7.3\n`; `cmps` → `UC`, `R>224\n`; `{"speed_min": 7, "magnitude_min": 30}` → `R>7\n`, `M>30\n`; `{"speed_min": 2.24}` → `R>2.2\n`; `{"speed_min": 0, "magnitude_min": 0}` → `R>0\n`, `M>0\n`. Each asserts the command at the fixed list's index of `US`, `M>20\n`, and `R>5\n`, the rest of the list unchanged, and the three settled values.
  - `test_radar_setting_keys_that_do_not_read`: each bad value from Task 2's tables gives the default's command and exactly the spec's error for that key, as `(text, True)`, holding no value.
  - `test_radar_setting_tables_match_the_control_apps`: for each unit in `core/radar_settings.UNITS`, the node's command and default equal the Python table's, and a value one step past each limit is refused by both.
  - `test_a_radar_that_is_off_is_settled_too`.
- [ ] **Step 2:** Run them; they fail.
- [ ] **Step 3:** Add `settleSettings(sensor, path)` beside `settleCosine`, and build `api_commands` from it. The unit table and the two limits are constants at the function's top, under a comment that names `core/radar_settings.py` as their source. Edit by script; write the file as Node-RED does.
- [ ] **Step 4:** Run the flows tests; all pass, and `git diff --stat` shows one node's `func` changed. Commit.

### Task 4: The list, its endings, and what it refuses (tricky)

**Files:** as Task 3.

- [ ] **Step 1: Write the failing tests.**
  - `test_extra_commands_as_a_list`: `opt_api_commands_array=["OL", "R<60"]` sends `"OL"`, `"R<60\n"` between `O3` and the angles.
  - `test_extra_commands_in_the_old_string`: `'["OL", "R<60\\n"]'` sends the same two.
  - `test_an_entry_keeps_its_own_ending`: `["OL\n", "K=2\r"]` are sent as they are.
  - `test_an_owned_command_in_the_extras_is_never_sent`, parametrized over `"R>3"`, `" R>3\n"`, `"M>30"`, `"UK"`, `"^/+20.0\n"`: the entry is left out, its neighbours are sent, and the list has exactly that kind's error once, twice-listed entries included.
  - `test_entries_that_are_not_commands`: `["", "   ", "x" * 81, "R<60é", 5, {"a": 1}]` beside `"OL"`: a list holding a non-text entry is "isn't a list of text" and sends nothing extra; a list of text sends `OL` only, with the one "printable characters" error.
  - `test_the_twenty_first_command_is_not_sent`: 25 entries send 20 and give the one error.
  - `test_extra_commands_that_do_not_parse`: the existing table, with the error's new words (`EXTRAS_NOT_A_LIST` changes to "isn't a list of text").
  - `test_the_flows_send_what_the_control_app_says`: for every entry in one shared list of about 30 (the cases above and Task 2's), the node sends exactly `radar_settings.sent(entry)`, and leaves out exactly those it returns None for. This replaces `test_the_flows_drop_what_the_control_app_calls_a_cosine_command`, whose cases join the list.
  - `test_no_debug_node_on_the_radar_tabs_writes_to_the_journal`: no `debug` node on `capture-radar` or `init-config` has `console` true.
  - No error text in any case holds an entry's text.
- [ ] **Step 2:** Run them; they fail.
- [ ] **Step 3:** Rewrite `extraCommands(sensor, path)` to the spec's three steps and table. One error per kind per list.
- [ ] **Step 4:** Run the flows tests; all pass. Commit.

### Task 5: The start step (tricky)

**Files:** Modify `tm-control/backend/tm_control/core/migrate.py`, `cli.py`, `container/node-red-tm/node-red-tm.container.j2`; test `tm-control/backend/tests/test_radar_settings_migration.py` (new, shaped as `test_cosine_migration.py`), `script/tests/test_tmsetup_templates.py`.

**Interfaces, produced:** `migrate.run_node_red_radar_settings(config_path, dry_run=False) -> int`; the flag `--node-red-radar-settings PATH`, listed in the "give at least one of" message.

- [ ] **Step 1: Write the failing tests,** each from a `config.yml` text to the text afterwards and the printed lines:
  - a string list `'["OL", "R>3\\n", "M>30\\n", "UK"]'` becomes the three keys after `enabled` (and after the cosine keys when present), in the spec's order, and a YAML list holding `OL`; comments and the blank line after the radar stay where they were;
  - two `R>` entries: the last counts;
  - a key that is set: the entry is removed and the key is untouched;
  - `US` beside a blank key: removed, no key written;
  - `"R>abc"`: left in the list (which is otherwise converted only if another entry moved), with one warning that names the list's path and no value;
  - a list with nothing owned, in either form: the file is byte for byte unchanged and the step prints "up to date";
  - a list that is already YAML and holds `R>3`: the key is written and the list rewritten;
  - a radar that is off is converted too; a file with no radars, and a list that doesn't read, change nothing;
  - `--dry-run` writes nothing and prints "would move …";
  - no printed line holds `3`, `30`, `abc`, or `UK`;
  - running it twice changes nothing the second time.
  - In `test_tmsetup_templates.py`: the unit has the line `--node-red-radar-settings /opt/traffic-monitor/node-red-tm/config/config.yml`, after the `--node-red-street` line and before the device id's.
- [ ] **Step 2:** Run them; they fail.
- [ ] **Step 3:** Write `_radar_settings_change`, `_apply_radar_settings_change`, and the runner beside the cosine step, using `radar_settings.owned_value` and `split_ending`, `_radars`, `_move_after`, and `_save_node_red`. A new list is a `CommentedSeq` in block style; an empty one is `[]`. Add the flag to `cli.py` and the `ExecStartPre` line to the unit.
- [ ] **Step 4:** Run the backend and the template tests; all pass. Commit.

### Task 6: The template, the reference, and `CLAUDE.md`

- [ ] **Step 1:** `config.yml.j2`: `opt_api_commands_array: []`, and `test_tmsetup_templates.py`'s pin with it. `test_init_config_defaults_loads_the_new_config_template` still passes.
- [ ] **Step 2:** `docs/configuration/node-red-config.md`: the radars' table gains the three keys with their values and defaults; `opt_api_commands_array` becomes "a list of text" with a YAML example; a section "The radar's own settings" (what blank means, the unit's words, that a number is in the radar's unit, what Task 1 Step 3 found); a section "Extra commands" (one command an entry, the line-ending rule, what is never sent from the list and where to set it, that an older file's string is still read and what the start step moves, that removing a command doesn't undo it). The maker's note's link becomes revision AF's. Follow the docs' style rules.
- [ ] **Step 3:** `radar-payload.md` and `events-payload.md`: the unit's sentences and the words Task 1 saw. `docs/development/tm-control.md`: the start step beside the other three.
- [ ] **Step 4:** `CLAUDE.md`: the overwrite paragraph's start steps (a fourth, and what it moves), the `capture-radar` bullet (the keys, the order, the ending rule, what is dropped), and the name contracts (the flows' tables and `core/radar_settings.py`).
- [ ] **Step 5:** Copy this plan to `design/plans/2026-12-06-radar-settings.md`, leaving out the planning notes that are kept privately.
- [ ] **Step 6:** `mkdocs build --strict` passes. Commit.

### Task 7: The bench, PR 1 alone

The unit from Task 1, the PR's Pi checks recorded by `tmdev check`. Frigate's detection stays off.

1. Before the deploy, note the radar's `info` and the number of `setup_radar` rows.
2. **Nothing set, nothing changes.** Deploy PR 1's head. After Node-RED's start the radar's `info` is as noted and no `setup_radar` row opened.
3. **The slowest speed.** `speed_min: 7` in `config.yml`: within about 15 seconds `info.speed_min` is 7 and a `setup_radar` row opened. Remove the key: 5.
4. **The unit.** `speed_unit: kmph`: `info.speed_unit` is `kmph` and `info.speed_min` is 8; the next `radar_timed_speed_counts` row carries the unit's word. Back to blank: `mph` and 5.
5. **The list.** `opt_api_commands_array: [R<60]`: `other_answers.speed_max` is 60. Then `[R<0]`: no maximum. Then `[]`.
6. **An owned command by hand.** `[R>9]`: `info.speed_min` stays 5, and the Status page's configuration check names the list's path and no command.
7. **An old file.** Stop Node-RED, write the list as `'["R>3\n", "M>30\n", "UK"]'`, start it: the file has the three keys and `[]`, a kept backup is beside it, and `info` shows 3, 30, and `kmph`. Put the file back.
8. The device tests pass (`tmdev test`).
9. `info` is as item 1 found it. Note the `setup_radar` rows the bench opened.

- [ ] **Step 1:** Run the nine items; record each with what was seen.
- [ ] **Step 2:** Fix what the bench finds, with a test first. End the check; release the unit when it is done.

### Task 8: Review, PR 1's text, and the hand-over

- [ ] **Step 1:** Run every suite (`python -m pytest container/node-red-tm/schema/tests script/tests tm-control/backend/tests`, once under Python 3.12 or 3.13), the syntax checks in `CLAUDE.md`, and `mkdocs build --strict`.
- [ ] **Step 2:** Prepare the flows review (the per-node diff) for the maintainer.
- [ ] **Step 3:** A whole-branch review in a fresh context.
- [ ] **Step 4:** Draft PR 1's text: the Series line (`Series: radar-settings PR 1 of 3 planned · stacked on dev · next: PR 2, the control app's API for a radar's settings · map: #461`); what a radar is sent and that nothing changes with nothing set; the keys and the list's rule; what the start step moves, and the one case that changes a device (Decision 14); Task 1's answers; the bench's tally; the docs pages; "AI assistance". Show the maintainer the commits and the text, and push on his word.

## Part B: radar-settings PR 2, the API

### Task 9: The radar's answer readers move to `modules/radars/reported.py`

- [ ] **Step 1:** Move `RadarInForce`, `_in_force`, `_reported`, `_reported_or_none`, and `_answered_ms` from `modules/location/router.py` to `modules/radars/reported.py` as `RadarInForce`, `in_force`, `reported`, `reported_or_none`, `answered_ms`; `location/router.py` imports them. Nothing else changes: the existing suite passes unedited but for import paths, and the regenerated `openapi.json` is identical. Commit.

### Task 10: `NodeRedConfig` reads and writes the keys

**Files:** Modify `tm-control/backend/tm_control/modules/location/config.py`; test `tests/test_location_config.py`.

**Interfaces, produced:**

```python
class RadarKeys(NamedTuple):
    enabled: bool
    speed_unit: str                # as the flows read it: a bad or blank key is "mph"
    speed_min: float | None        # None for blank or a value that doesn't read
    magnitude_min: int | None
    extra_commands: list[str]      # each entry's text, its own line ending set aside
    commands_readable: bool        # False when the key is neither blank nor a list of text in either form

def radar_settings(self) -> dict[str, RadarKeys]     # every sensors.radars entry that is a mapping, in file order
def set_radar_settings(self, name: str, speed_unit: str, speed_min: float | None,
                       magnitude_min: int | None, extra_commands: list[str]) -> list[str]
    # writes the four; returns the names of those that changed, in that order; KeyError for an unknown radar
```

- [ ] **Step 1: Write the failing tests:** each form of the list read; a list with a number in it is unreadable; a blank number removes its key and `mph` removes `speed_unit`; new keys go after the last of `enabled` and the cosine keys; a value already there isn't rewritten, so `save()` returns False for a form as loaded; an empty list is `[]`; a list in the old string becomes a YAML list on the first save that changes it; comments and the other radars are untouched; the returned names are exactly what changed.
- [ ] **Step 2:** Run; they fail. **Step 3:** Write the two methods with `core/radar_settings` and the helpers `set_radar_cosine` uses. **Step 4:** Run; pass. Commit.

### Task 11: `GET /radars/settings`

**Files:** Create `modules/radars/__init__.py`, `router.py`; modify `modules/__init__.py`; test `tests/test_api_radars.py` (new).

- [ ] **Step 1: Write the failing tests:** a viewer gets 403 and no login 401; the answer's `units` and `limits` are `core/radar_settings`'s; a new device's radar answers `speed_unit` "mph", the two numbers null, `extra_commands` `[]`, `expected` `{mph, 5, 20}`, and `differs` false against fake mode's answer; a file with `speed_min: 7` and a radar that answers 5 gives `differs` true; an answer without `speed_min` and `magnitude_min` but the right unit gives false, and an answer with none of the three gives null; Node-RED unreachable gives `reported` false and every radar's `reported` and `differs` null, status 200; an unreadable list gives `commands_readable` false and `[]`; a radar that is off is listed; a file that can't be read answers as `GET /surveys/{id}/mounting` does for the same file.
- [ ] **Step 2:** Run; they fail. **Step 3:** Write the models (`UnitChoice`, `Limits`, `Expected`, `RadarSettings`, `RadarSettingsState`) and the route. `differs` is one function, `_differs(expected, info) -> bool | None`, with the 0.05 rule. **Step 4:** Run; pass. Commit.

### Task 12: `PUT /radars/{name}/settings` (tricky)

**Files:** as Task 11.

- [ ] **Step 1: Write the failing tests:**
  - a save of `{kmph, null, null, ["R<60"]}` writes the file as Task 10 says, answers `saved` true, and in fake mode `confirmed` true once the fake radar answers; the audit row is `radar.settings` with `<name>: speed_unit, extra_commands; commands=1`;
  - a save that changes the unit and keeps a typed slowest speed writes both, and waits for that number in the new unit;
  - a form as loaded answers `saved` false, `confirmed` null, writes no backup and no audit row;
  - a radar that is off: `saved` true, `confirmed` null, and no wait (the test's sleep is never called);
  - `TM_CONTROL_FAKE_RADAR` `silent` and `late`: `confirmed` false after the time limit, which the test shortens;
  - Node-RED unreachable: the file is written, `confirmed` false, status 200;
  - 404 `unknown_radar`;
  - 422 with every problem listed: a unit that isn't one, `speed_min` 10000.1, `magnitude_min` 20.5, 21 commands, and one command for each of the seven codes with its `index`; the answer's text holds none of the commands sent, and nothing was written;
  - a command sent with spaces around it is stored trimmed;
  - 409 `changed` when the file is edited between the load and the save;
  - a command that looks like a secret (`$P=placeholder-password`) is in no log record (`caplog`), no audit row, and no answer but the saved list itself.
- [ ] **Step 2:** Run; they fail.
- [ ] **Step 3:** Write the route: validate with `radar_settings` (every error collected), write, tell fake mode (`after_config_write`), wait with a `_wait_for_radar(nodered, name, expected, saved_at)` shaped as the Mounting save's wait (the same interval and `RADAR_TIMEOUT`, imported, not copied), record the audit row, answer.
- [ ] **Step 4:** Run; pass. Commit.

### Task 13: Fake mode's radars answer the file's settings

- [ ] **Step 1: Write the failing tests** in `tests/test_fake_nodered.py`: after a change of the three keys and `RADAR_ANSWERS_AFTER`, a fake radar's `info` holds `expected(...)` for the file; the three modes behave as they do for the angles.
- [ ] **Step 2:** `FakeNodeRed._reload` keeps each radar's `RadarKeys`, and `_answer_radars` answers from them. Run; pass. Commit.

### Task 14: The diagnostics' backstop

- [ ] **Step 1: Write the failing test:** with `["OL", "$P=placeholder-password", "L=bench 12"]` in a radar's list, a diagnostics text that holds `placeholder-password` or `$P=placeholder-password` (put there by a made-up journal line) comes out with both blanked, and `OL` is not blanked anywhere.
- [ ] **Step 2:** In `modules/system/diagnostics.py`, `secret_values` adds each extra command of six characters or more and the part after its first `=` when that is six or more, read through `NodeRedConfig.radar_settings()`; a file that can't be read adds nothing. Run; pass. Commit.

### Task 15: The API's files, the docs, and PR 2's text

- [ ] **Step 1:** Merge `dev` into the branch. Regenerate `openapi.json` and `schema.d.ts` (the two commands in `tm-control/ui/README.md`); `test_openapi_document.py` gains the two routes. The diff of `openapi.json` shows added paths and schemas and no removed or renamed one.
- [ ] **Step 2:** `docs/development/tm-control.md`: the module and its routes. `docs/use/backup.md`: a saved copy of the settings holds the extra commands as typed. `CLAUDE.md`: the module in the `tm-control/` bullet, the audit row, and the backstop.
- [ ] **Step 3:** Every suite, once under Python 3.12 or 3.13. A whole-branch review in a fresh context.
- [ ] **Step 4:** Draft PR 2's text (Series line: `PR 2 of 3 planned · stacked on #<PR 1> · next: PR 3, the Device page's section · map: #461`), show the maintainer, push on his word. PR 2 is not benched alone.

## Part C: radar-settings PR 3, the pages

### Task 16: `FieldHelp.vue` moves to `src/components/`

- [ ] **Step 1:** Move the file, change its importers and `tests/field-help.spec.ts`. No other line changes. The UI build and tests pass in the pinned Node image. Commit.

### Task 17: The table of words, and the test that holds it to the API

**Files:** Create `tm-control/ui/src/modules/device/radarSettingsWords.json`, `script/tests/test_radar_settings_words.py`.

- [ ] **Step 1: Write the failing test,** shaped as `test_mounting_save_words.py`: the file's keys are exactly `radar_settings.SAVE_REASONS`; every value is a non-empty sentence; the sentences with a number in them hold `COMMAND_MAX`, `COMMANDS_MAX`, `SPEED_MIN_MAX`, and `MAGNITUDE_MIN_MAX` as the Python has them.
- [ ] **Step 2:** Write the file with the sentences of "The Device page's section" and the refusal table. Run; pass. Commit.

### Task 18: `RadarSettingsForm.vue`, one radar's form (tricky)

**Files:** Create `tm-control/ui/src/modules/device/RadarSettingsForm.vue`; test `tm-control/ui/tests/radar-settings.spec.ts` (new); modify `tests/fake-api.ts` (a `RADAR_SETTINGS` fixture: one radar on with an answer, one off).

**Interfaces:** props `radar` (the API's `RadarSettings`), `units`, `limits`; emits `saved` with the answer's `radar`, and `reload`. It asks the API itself on Save.

- [ ] **Step 1: Write the failing tests:**
  - the form shows the saved unit, empty boxes with the hints "Blank uses 5 mph." and "Blank uses 20.", and the unit after the slowest speed's number;
  - choosing km/h changes the hint to "Blank uses 8 km/h." and, with a number in the box, shows "This number is now read in km/h. Check it.";
  - Save is off for a form as loaded and on after any change; Add a command adds a row and is off at `commands_max`; Remove takes a row away and shows the "doesn't undo it" sentence;
  - the warning shows only while the list has a row;
  - Save sends exactly `{speed_unit, speed_min, magnitude_min, extra_commands}` with blank boxes as null, shows "Waiting for the radar to confirm…" while the request is out, and then the sentence for `confirmed` true, false, and null;
  - a 422 puts each sentence under its own box or row by `field` and `index`, and the form keeps what was typed;
  - a 409 shows its sentence and emits `reload`;
  - `differs` true shows "The radar reports 7 mph and 20, not the values saved." and Check again emits `reload`; `reported` null shows "No answer from the radar yet.";
  - a radar that is off shows its sentence; an unreadable list shows its sentence and an empty list;
  - each help button opens its paragraph, and every button is at least 44 px.
- [ ] **Step 2:** Run; they fail.
- [ ] **Step 3:** Write the component: `v-select`, two `v-text-field`s (`type="number"`, `inputmode="decimal"`), the rows as `v-text-field` with a text button, `FieldHelp` for the four helps, `v-alert` with no `type` for the warning, as the Mounting page's notes are. The words come from `radarSettingsWords.json` and the sentences table; the numbers come from the props.
- [ ] **Step 4:** Run the UI build and tests in the pinned Node image; pass. Commit.

### Task 19: The section on the Device page

**Files:** Create `RadarSettings.vue`; modify `DevicePage.vue`; test `tests/device-page.spec.ts`, `radar-settings.spec.ts`.

- [ ] **Step 1: Write the failing tests:** an administrator sees the headings in the order … "Tokens and keys", "Radar settings", "Diagnostics"; the section is closed until its heading is pressed and asks the API only when first opened; `/device#radar-settings` opens it; a viewer sees no section and no request is made; one form per radar, each under its name; no radar shows "This device has no radar set up."; a failed load shows its sentence and Try again, and the rest of the page is there; a form's `reload` loads the section again.
- [ ] **Step 2:** Run; they fail.
- [ ] **Step 3:** Write `RadarSettings.vue` with the "Tokens and keys" panel's markup (the title button inside the `h2`, the `id`, `scroll-margin-top`), and add it to `DevicePage.vue` in one line for administrators.
- [ ] **Step 4:** Run in the pinned Node image; pass. Commit.

### Task 20: The Mounting page's row

**Files:** Modify `radarAim.ts`, `RadarAim.vue`; test `tests/mounting-page.spec.ts`.

- [ ] **Step 1: Write the failing tests:** the row's last line is "OPS243-A, firmware 1.2.1."; the radar's section ends, outside the folded rows, with "This radar's other settings are under Radar settings on the Device page.", which holds a link to `/device#radar-settings`; "Slowest speed reported" and "Signal threshold" appear nowhere on the page; with no model and no firmware the sentence about the settings still shows.
- [ ] **Step 2:** `radarFacts` returns the model and firmware only; the row adds the sentence with a `router-link`. Run; pass. Commit.

### Task 21: The guides, the README, the pictures, and the fit

- [ ] **Step 1:** `docs/use/device-health.md`: "Radar settings", written for a person who has never seen a radar command: what each of the three does, what blank means, what the page shows when the radar reports something else, how to add and remove a command, the two cautions (a command can stop the device reading the radar; removing doesn't undo), and what a viewer sees. `docs/use/location.md`: the row.
- [ ] **Step 2:** `tm-control/ui/README.md`: the section's layout and rules under "Status, Device, and Date and time", and the row under the Mounting notes. `CLAUDE.md`: the Device page's section and the row.
- [ ] **Step 3:** In fake mode, measure the section opened with one radar and with two at 375 and 320 px: no horizontal scroll, every target at least 44 px, nothing cut. Take `device-radar-settings.png` and retake `location-mounting-radar.png`.
- [ ] **Step 4:** `mkdocs build --strict` and the UI suite pass. Commit.

### Task 22: The bench, on PR 3's head

A unit with a radar, on a bench unit, the checks recorded by `tmdev check`. Frigate's detection stays off.

**The builder's items:**

1. The stack's head is installed, and the section opens from its heading and from the Mounting row's link.
2. **The slowest speed.** Type 7, Save: "Saved. The radar confirmed."; `config.yml` has `speed_min: 7`; `setup_radar` has a new row. Empty the box, Save: 5 again.
3. **The unit.** Choose km/h, Save: the radar confirms, the hint reads 8 km/h, and the next reading's unit is the new word. Back to mph.
4. **A command.** Add `R<60`, Save: `other_answers.speed_max` is 60. Remove it and add `R<0`, Save: no maximum. Remove that.
5. **Refusals.** `^/+20`, `R>4`, `M>30`, `UK`, a row of spaces, and 81 characters each show their sentence, and `config.yml` is untouched.
6. **The radar reports other values.** With `speed_min: 9` typed into `config.yml` by hand while the page is open, Check again shows the page as saved; with the radar unplugged or its port closed, a save says the radar hasn't confirmed, within about 20 seconds.
7. **A radar that is off** in `config.yml` shows its sentence and saves without waiting.
8. **The audit log** has a `radar.settings` row for each save with a count and no command; the downloaded diagnostics hold no command.
9. **A viewer** sees no section; `GET /api/v1/radars/settings` answers a viewer 403.
10. **On the hotspot with no internet,** at 375 px: no horizontal scroll, no failed request to another host.
11. The device tests pass.
12. The unit's `config.yml` and the radar's `info` are as the bench found them.

**The maintainer's five tasks,** on a phone on the unit's hotspot:

1. From the Mounting page, find where the radar's slowest speed is changed.
2. Set it to 3, then back to the Traffic Monitor's own.
3. Switch the radar to km/h, read what the page tells you, and switch back.
4. Add the command `R<60`, save, then undo it.
5. Type `^/+20` and `R>4` as commands and read what the page says.

He notes for each: whether he reached it without help, any sentence that didn't say what he needed, and anything the page said that the radar didn't do.

- [ ] **Step 1:** Get a bench unit with a radar, start the check, run the twelve items.
- [ ] **Step 2:** Hand the unit to the maintainer for the five tasks.
- [ ] **Step 3:** Fix what the bench finds, on the PR it belongs to, with a test first. End the check; restore the unit.

### Task 23: Review, PR 3's text, and the hand-over

- [ ] **Step 1:** Run every suite and the UI build and tests in the pinned Node image.
- [ ] **Step 2:** A whole-branch review in a fresh context.
- [ ] **Step 3:** Draft PR 3's text (Series line: `PR 3 of 3 planned · stacked on #<PR 2> · next: none · map: #461`): the section and each new file with what it is for, the sentences, the row's change, the measurements and pictures, the bench's tally, the docs pages, "AI assistance". Show the maintainer the commits and the text, and push on his word.
- [ ] **Step 4:** PR 1 merges, then PR 2, then PR 3, each retargeted to `dev` when the branch below it is deleted. Update the open PRs' Series lines if anything changed.

---

## Self-review, done when this was written

- **Coverage.** The keys and their limits: Tasks 2 and 3. The commands and their order: Task 3. The line ending: Tasks 2 and 4. The list in two forms: Tasks 4, 5, and 10. The refusals and their sentences: Tasks 2, 4, 12, 17, and 18. Other settings checked against a real radar, and the unit on a radar in another unit: Task 1 and Task 7 items 3 to 5. Where a command can go, and the audit row: Tasks 4, 12, and 14, and Task 22 item 8. The route that writes the keys: Tasks 10 to 12. The docs: Tasks 6, 15, and 21. The split: Parts A to C. The bench: Tasks 1, 7, and 22. The Mounting row: Task 20. The section's words: "The Device page's section".
- **Names.** `radar_settings`, `UNITS`, `Unit`, `REASONS`, `SAVE_REASONS`, `read_unit`, `read_speed_min`, `read_magnitude_min`, `number_text`, `split_ending`, `owner`, `refusal`, `sent`, `owned_value`, `expected`, `settleSettings`, `extraCommands`, `run_node_red_radar_settings`, `--node-red-radar-settings`, `RadarKeys`, `set_radar_settings`, `RadarSettings`, `RadarSettingsState`, `Expected`, `UnitChoice`, `Limits`, `radar.settings`, `unknown_radar`, `RadarSettingsForm`, `radarSettingsWords.json` are spelled the same wherever they appear.
- **Not checked while planning,** for the builder to find out and say: the decimals (Task 1); what the radar answers for a slowest speed of 0 (Task 1 Step 4); whether a `CommentedSeq` written under `mapping_indent=4` indents as the docs' example shows (Task 5); how the location routes turn a `ConfigError` into an answer, which Task 11 reuses; whether `v-text-field` with `type="number"` takes a decimal comma on a phone set to a locale that uses one (Task 18; if not, `type="text"` with `inputmode="decimal"`).

