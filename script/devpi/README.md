# Dev-Pi tools

`tmdev.py` deploys this checkout to development Raspberry Pis over SSH and runs commands on them. It also records PR checks and runs the device tests in `tests/`. Everything it does is written to a run log on your machine, so you can see later what ran on which Pi, from which code, and how it went.

Use these tools only with bench units, not field devices.

## What stays on your machine

Three files name real devices or record what ran on them. All three live outside the repo, and the tools refuse paths inside any git work tree:

| What | Default location | Override |
|---|---|---|
| Dev-Pi inventory | `~/.config/traffic-monitor/dev-pis.yml` | `TM_DEV_INVENTORY` |
| Run log | `${XDG_STATE_HOME:-~/.local/state}/traffic-monitor/dev-tests/` | `TM_DEV_LOG_DIR` |
| Factory inventory ([units for other people](#units-for-other-people)) | `~/.config/traffic-monitor/factory-units.yml` | `TM_FACTORY_INVENTORY` |

Keep device names, addresses, and log contents out of commits and PR text. Use placeholders.

## Setup

1. Set up the dev venv from [CONTRIBUTING.md](../../CONTRIBUTING.md#testing). It provides `ansible-inventory`, which `tmdev.py` uses to read the inventory.
   - Remote deploys run `tmsetup.sh` on your machine, and it creates its own venv with `python3 -m venv`. On Debian or Ubuntu that needs the `python3-venv` package.
   - On-Pi deploys need `rsync` on both machines.
2. Create an SSH key without a passphrase, once per dev machine:

   ```bash
   ssh-keygen -t ed25519 -N '' -f ~/.ssh/tm_dev -C tm-dev
   ```

   These steps use the name `tm_dev`, but any name works. With another name, pass it to `pi-login` as `--key <name>`, and set the inventory's `ansible_ssh_private_key_file` to it.

3. Give each Pi a `tmdev` login. It logs in with that key only (it has no password) and runs `sudo` without a password. `tmsetup.sh` and the tests need root but can't type a password over SSH, and Raspberry Pi OS 6.2 and later asks for one by default. Your own account doesn't change and keeps its sudo password.

   - **New card** (Raspberry Pi OS Trixie images from 24 November 2025 on, written with Raspberry Pi Imager 2.0 or later): set up the card in Imager as usual. Then, before the Pi's first boot, open the card's boot partition and add the `tmdev` entry to the `users:` list in `user-data`. Cloud-init creates the login at first boot, so you never have to log in to the Pi.

     ```bash
     .venv/bin/python script/devpi/tmdev.py pi-login                       # prints the entry, with ~/.ssh/tm_dev.pub filled in
     .venv/bin/python script/devpi/tmdev.py pi-login --key my_pi_key      # another key in ~/.ssh, or a path to one
     ```

     `--key` takes a key name in `~/.ssh` or a path to the key. Either way, only the `.pub` file is read. Given an inventory host, as in `pi-login tm-dev-01`, it uses that host's login and key.

     Keep a single `users:` list, and match its indentation. A second `users:` key replaces the first, including your own user. `user-data` also holds your password (or its hash) from Imager, so don't share the file.
   - **A Pi that's already running**, or an older image: print the setup commands, then run them on the Pi while logged in as your own account.

     ```bash
     .venv/bin/python script/devpi/tmdev.py pi-login --shell [--key <name>]
     ```

   Then check from your machine. This also accepts the Pi's host key, so do it before the first deploy. Deploys, `run`, and the tests won't accept a new host key on their own:

   ```bash
   ssh -i ~/.ssh/tm_dev tmdev@<pi> sudo -n true && echo ok      # use your key's name
   ```

   Whoever holds that private key has root on the Pi, so use this only on bench units. To remove the login, run `sudo userdel -r tmdev`. Then also do one of these:
   - for a login made with `--shell`: `sudo rm /etc/sudoers.d/090-tmdev`;
   - for a cloud-init login: delete its line with `sudo visudo -f /etc/sudoers.d/90-cloud-init-users`.
4. Copy the template, fill it in, and check it:

   ```bash
   mkdir -p ~/.config/traffic-monitor
   cp script/devpi/dev-pis.example.yml ~/.config/traffic-monitor/dev-pis.yml
   chmod 600 ~/.config/traffic-monitor/dev-pis.yml
   .venv/bin/python script/devpi/tmdev.py hosts
   ```

   Set `tm_expect.pii_free: true` only for a unit that has never recorded real-world data, never had plate recognition enabled, and still has the empty entered secret files it was installed with (`/etc/traffic-monitor/secrets/`: the ThingsBoard token, the Frigate+ API key, and the Plate Recognizer token and license key). The flag allows checks, including ones an AI assistant runs, that read `config.yml` and `tmdb.sqlite` under `/opt/traffic-monitor`. It's the only exception to CLAUDE.md's rule against reading that path on a Pi. Images, video clips, plate reads, and secrets are never read.

   To test what `tmsetup.sh` does when sudo asks for a password, add a second entry for the same Pi that logs in as your own account. Use another name, such as `tm-dev-01-owner`.

   Once you've claimed the Pi (open `http://<pi>/setup` and use the setup code the installer printed), add its administrator login as `tm_control_login`, with `username` and `password`. The device tests log in with it to check the login in front of the apps. Without it, those checks are skipped. The tests make their own viewer account, `tmdev-viewer-<random>`, and delete it afterwards.

## Deploying

```bash
.venv/bin/python script/devpi/tmdev.py deploy tm-dev-01 -- -t revproxy           # remote: tmsetup.sh -H from this machine
.venv/bin/python script/devpi/tmdev.py deploy tm-dev-01 --on-pi -- -t base       # on-Pi: tmsetup.sh run on the Pi itself
```

The two modes:
- **Remote** runs this checkout's `tmsetup.sh` with `-H`, `-l`, and `--private-key`, all taken from the inventory.
- **On-Pi** copies the working tree, including uncommitted changes, to `~/tm-src` on the Pi, then runs `tmsetup.sh` there as a local install. Use it when a test plan calls for a run on the device, such as a sudo prompt or a non-root run.
  - The copy leaves out `.git`, `docs/`, `static/`, and git-ignored files.
  - The installer gets the copied tree's commit and branch (`tmsetup_source_commit` and `tmsetup_source_branch`), so the unit's install manifest names them even without `.git`. A branch name with a character other than letters, digits, `.`, `_`, `/`, and `-` is left out, and the manifest then says `unknown` for it.
  - When the tree has an edited tracked file or a new file that git doesn't ignore, the installer also gets `tmsetup_source_modified=true`, and the manifest records `git.modified`, which the Device page shows next to the commit.

Both modes:
- pass everything after `--` to `tmsetup.sh`;
- add `-y`, so **the Pi reboots** if the installer flags a reboot;
- pass `-d` when the inventory sets `tmsetup_codedir`;
- pass `tmsetup_allow_other_version=true`, so the installer's check on the folder's version doesn't stop a deploy of another commit or branch. To try the check on a unit, add `-a "e tmsetup_allow_other_version=false"` after `--`.

## Running commands

```bash
.venv/bin/python script/devpi/tmdev.py run tm-dev-01 -- 'systemctl is-active frigate.service node-red-tm.service'
.venv/bin/python script/devpi/tmdev.py run local -- python -m pytest container/node-red-tm/schema/tests
```

`run` behaves like `ssh`: the words after `--` are joined with spaces and go to the Pi's shell, so quote a compound command as one word (`-- 'cmd1; cmd2'`). With the host `local`, bash runs it on your machine instead, with tmdev's venv first on `PATH`, so `python` is the dev venv's even in a `--src` worktree that has no `.venv`.

Each command's output is shown and also saved as `cmd-NNN.out`. A line in `commands.log` records the command, the time, and the exit code. The files go into the host's open PR check, or into `adhoc/<date>/` when that host has none (see [Several checks at once](#several-checks-at-once) for `run local`). `tmdev.py` exits with the command's exit code.

Output, logged commands, and saved deploy logs have values that look like secrets replaced with `<redacted>`. That covers:
- `KEY=value` and `"key": value` pairs where a part of the key, split at `_`, `.`, or `-`, is `password`, `pass`, `pwd`, `secret`, `token`, `api_key`, `access_key`, or `credential`;
- `Authorization:` headers and `Bearer` tokens;
- passwords in URLs, such as `mqtt://user:<redacted>@host`.

It's a safety net, not a filter, so don't print secrets on purpose.

## PR checks

A check turns a PR's "On a Raspberry Pi" test plan into a logged checklist:

```bash
T=".venv/bin/python script/devpi/tmdev.py"
$T check start --host tm-dev-01 --title "Cockpit on port 9090"
$T run tm-dev-01 -- 'curl -sS -o /dev/null -w "%{http_code}\n" http://localhost:9090/'   # cmd-001
$T check item ":9090/ shows the Cockpit login" pass --evidence cmd-001
$T check item "Logging in and the Terminal page work" manual --note "needs the Pi user's password"
$T check status        # the checklist so far
$T check end           # closes the check and adds its row to the log
```

The statuses are `pass`, `fail`, `skip`, and `manual`. Use `manual` for an item that's waiting on a person, such as a password, a visual check, or a physical action.

Recording an item again replaces its status. For example, record `pass --note "confirmed by <name>"` once the person has done it. To do that after `check end`, run `check reopen <run dir>`. Ending the check again adds a new row to the log.

The check's result is:
- **fail** if any item failed;
- **pending** if any item is still `manual`;
- **pass** otherwise.

### Several checks at once

Each host has at most one open check, and a check on `local` is one more host. So two sessions can bench two units at the same time, from the same machine or the same run log: `check start --host tm-dev-02` refuses only while `tm-dev-02` already has a check open.

A command for a Pi always goes with that Pi's check:
- `run tm-dev-02` logs in `tm-dev-02`'s check, or in `adhoc/<date>/` when it has none, never in another host's check.
- `deploy tm-dev-02` takes `--src` and the PR number from `tm-dev-02`'s check only. With no check on that host, it deploys this checkout.

The other commands name no Pi, so with two or more checks open they need `--host`:

```bash
$T check item "Frigate starts" pass --evidence cmd-003 --host tm-dev-02
$T check status --host tm-dev-02
$T check end --host tm-dev-02
$T run local --host tm-dev-02 -- bash -n script/tmsetup.sh   # logged in tm-dev-02's check, run in its --src
```

Without `--host`, they stop with an error that lists the open checks and their hosts. With only one check open, they use it, as before, whichever unit it is on: `run local` without `--host` then logs in that check and runs in its `--src`, even when the check is another session's bench of another unit. `check reopen` refuses only when the check's host has another one open.

Each open check is a file `active-check-<host>` in the log directory, holding the check's run directory. Older versions of `tmdev.py` kept a single `active-check` file; it still counts as the open check of the host its `meta.json` names. While it does, `check start` and `check reopen` on that host refuse, and `check end` on that check removes it; nothing renames it, so the older session that wrote it can still find its check. The run directory stays either way. A session still running an older `tmdev.py`, from a branch that doesn't have this change, sees only that single file, so it can't find a check the newer version opened.

### Testing another branch

The tools can test a branch that doesn't contain them, such as an open PR that this one isn't based on. Add a worktree for that branch and open the check with `--src`:

```bash
git worktree add ../tm-pr210 feature/switch_nginxconf_from_dict
$T check start --host tm-dev-01 --pr 210 --title "revproxy location files" --src ../tm-pr210
$T deploy tm-dev-01 -- -t revproxy          # deploys ../tm-pr210, logged as PR 210
$T run local -- bash -n script/tmsetup.sh   # local commands run in ../tm-pr210
```

While that check is open:
- `deploy tm-dev-01` uses its `--src` checkout and PR number, unless you pass `--src` or `--pr`. A deploy to another host doesn't.
- `run local` runs in that checkout (with another check open too, add `--host tm-dev-01`).
- `checklist.md` names the code under test, and also the checkout the tools ran from.

`--src` must be the top of a git work tree containing `script/tmsetup.sh`.

Reading `tmdb.sqlite` while Node-RED runs can make a Node-RED write fail if it lands at the same moment, because `node-red-node-sqlite` sets no busy timeout. That includes `tmdb_migrate.py --check`. It's acceptable on a bench unit, but keep reads short.

## Device tests

The tests in `tests/` compare a Pi with its `tm_expect` entry. Each one checks some of the following:
- **Expected:** what the inventory says the Pi has.
- **Present:** what's actually attached.
- **Configured:** what the installer rendered.
- **Working:** the runtime APIs and data.

A failure therefore tells you whether to look at the hardware, the inventory, or the installer.

```bash
.venv/bin/python script/devpi/tmdev.py test tm-dev-01                          # one Pi
.venv/bin/python script/devpi/tmdev.py test                                    # every Pi in the inventory
.venv/bin/python script/devpi/tmdev.py test tm-dev-01,tm-dev-02                # several Pis
.venv/bin/python script/devpi/tmdev.py test tm-dev-01 -- -k radar              # pytest options after --
.venv/bin/python script/devpi/tmdev.py test tm-dev-01 --disruptive             # also restart services and reboot the Pi
.venv/bin/python script/devpi/tmdev.py test tm-dev-01 --wipe tm-dev-01         # also seal the unit: removes everything on it
```

| Module | Checks |
|---|---|
| `test_platform.py` | Pi 5, 64-bit OS, no throttling or under-voltage, free space, SoC temperature, and the clock battery's charging voltage (3 V, or 0 on a unit that holds the installer's file for leaving charging off) |
| `test_services.py` | Host services, `tm-control.service`, and pod containers active, image builds succeeded and the UI's build unit finished, the image build units run the throwaway Podman command first and no image build did the boot's Podman refresh, no crash restarts, no Plate Recognizer on `pii_free` units; polkit refuses the control app's user any unit not on its list and any transient unit, and lets it reboot, power off, and set NTP but not halt; PID 1 logs how each start job ended, which the control app reads for its jobs; the set-secret job's unit is static and runs a root-owned copy of the job; the update job's unit is static and runs the system's Python, and the control app may not stop it; the resume unit is enabled and does nothing without a marker; the resume launcher is a regular file, root's, mode 0755; the update folder is there on every device, root's, and not writable by its group or by others; the revproxy's container mounts the update folder read-only, from and to the same path, and its unit makes that folder again before each start, ignoring a failure; the hand-over folder (a database download's pictures) is there on every device, the code owner's, mode 700, Node-RED's container mounts it at `/handover` read-only, and its unit makes it again before each start, ignoring a failure; `tm-control.service` has the `video` group, and with `tm_control_login` the Device page's power and throttling flags can be read; `tm-control.service` may write only Frigate's and Node-RED's config directories (its `ReadWritePaths`), and nginx proxies model uploads with the 100 MB limit while every other API path keeps nginx's default; polkit also lets the control app's user start `tm-network-retry.service`; the control app may open a netlink socket (`AF_NETLINK`), which `iw` needs to read the Wi-Fi country; the installer kept its copies of Frigate's and Node-RED's `config.yml` (both there, root's, mode 0600, never opened); and `sudo tm-control seal` with a name that isn't the unit's refuses and stops nothing |
| `test_seal.py` | `--wipe` only: a unit used and then sealed holds what it held as a fresh install (see "The seal test" below) |
| `test_web.py` | `nginx -t`; every location in the running proxy config answers; Node-RED, Frigate, go2rtc, and control app ports on the Pi, and the control app listening on 127.0.0.1 only; the home page from your machine; from your machine, the app ports are closed, `/feeds/` is view-only, and the camera stream asks for a login; Frigate's API doesn't show the camera stream's password; data export errors; Frigate logged in to the MQTT broker; the two internal endpoints that correct a place's location and a deployment's heading refuse a POST without the token on the Pi (no login needed); and, on `pii_free` units, a failed download ending, a failed database copy answering with an error, the database download tarring a copy, and MQTT on port 1883 open only with a broker login that the broker enforces |
| `test_web.py` (login) | Without a session every app path redirects to the login page (or to `/setup` while unclaimed); the login check's own paths and the rescue page are hidden; redirects are relative; repeated wrong logins back off. With `tm_control_login`: the admin opens every app; a viewer gets 403 on the admin apps; Frigate ignores roles a client sends and knows who's logged in; the Node-RED editor opens without its own login. On `pii_free` units, Frigate's config doesn't show the control app's secrets, and the install logs show neither those nor an entered secret that's set |
| `test_web.py` (status) | With `tm_control_login`: the status report agrees with the inventory (the expected AI accelerator, each radar, every service, Frigate, Node-RED and its database schema, the broker login, and with a camera its go2rtc streams are ok, and no name contract is an error); a viewer reads the status, services, device facts, and time, and gets 403 on every action, on the diagnostics, and on the Cameras page's API; Node-RED's internal status endpoint and its people-check route (`/tm-internal/cameras/<key>/objects`) answer 404 through the proxy, even for the admin; a reference picture is a zip of four files whose data file is `format_version` 2 with the four-key `objects` block, and a take on a camera with detection off says `unchecked` with no lists; the pictures an administrator keeps are for administrators only (no session is a redirect or a 401, a viewer gets 403 on the list, a frame, a delete, and a package); on `pii_free` units, a take kept on the device is listed with the two frames' sizes, its directory is mode 700 and its two files mode 600 and the service user's (read with `stat`, never opened), the package of that one picture is a zip of four files whose JPEGs have the stored sizes, and after the delete the frame is a 404 and the directory is gone (statuses, sizes, and modes only; the test deletes what it kept even when it fails, and skips when no place is in use or less than 500 MB is free); on `pii_free` units, a database download that names a kept picture (and says it was looked at) makes one hand-over folder and the stored views have two names each (the folder's views are hard links), and the archive's name ends `-with-pictures.tar.gz`; it lists the `reference-pictures` folder, four files with one stem, then the database, and the two JPEGs' sizes add up to the picture's `bytes`; after the picture's delete no folder waits and the stored directory is gone (skipped above 500 MB, with no place in use, and with no camera to take; the archive is listed and never extracted; the test deletes what it kept even when it fails; statuses, names' endings, sizes, link counts, and counts only); on `pii_free` units, the list of pictures answers `limit` and a `waiting` list whose entries have exactly the five keys `survey_id`, `camera`, `reason`, `state`, and `due_in` (types and key names only, nothing is started), and the kernel's boot id, which a waiting take belongs to, reads as 36 characters as the service user; the Sharing page's download is for admins: a viewer's `GET /sharing` has `download` null and both `POST /sharing/download` and `GET /sharing/download/preview` answer 403, while the admin gets the database's size, the count of places with a location, the five area sizes' widths (growing, or none when no place has a location), a one-time link, and the rows the copy would hold; the Sharing page's preview of what the server is sent (`GET /sharing/preview`) is for admins too, a viewer gets 403 and the admin's answer has a boolean `has_location` and the deployments' `deploymentTopLevel` (key names and the type only, never a value); the device's default location (`GET /sharing`'s `default`) reads the same for the admin and a viewer, and a viewer's `PUT /sharing/default` answers 403 and leaves it as it was; the default is never the exact location: the admin's `PUT /sharing/default` with it answers 422 and the default stays as it was (a passing run writes nothing); no entered secret's answer has a key besides `name`, `restarts`, `set`, and `title`, in `GET /secrets` or in `GET /sharing`'s `token`; every place in `GET /surveys` has `areas`, the five sizes' widths growing, or none; the Location page has no Precision setting (`PUT /surveys/precision` and the old `POST /surveys/database-copy` are gone, and with the token on a `pii_free` unit Node-RED's `POST /tm-internal/deployments/precision` answers 404); the Location page's places (`GET /surveys`) are for admins, with the reconcile done and one place in use; how each sensor is mounted at that place (`GET` and `PUT /surveys/<place>/mounting`) is for admins too, lists every enabled sensor with its facts (a radar's angle, street, and correction too) and the three usual mounts, and a dry run that sends the facts back changes nothing and starts no deployment; the Date and time page's time zone and NTP switch match `timedatectl`; changing a place's time zone (`PUT /surveys/<place>/timezone`) is for admins, and a viewer gets 403; every place in `GET /surveys` has a `timezone` (a name or null) and `clock_timezone` matches `timedatectl`; `GET /secrets` lists the ThingsBoard token and the Frigate+ key, and the Plate Recognizer ones only where the add-on is installed (the Detection page, not the Device page, shows the Frigate+ key); the Configuration group has the Frigate+ check, and it is ok or a warning on a healthy unit; the Cameras page says Frigate answers, and the cameras check's status is the worst level among the page's rows' issues that are the check's (error, warning, or ok when there are none), in every state, Frigate's detection off included. On `pii_free` units, the internal status endpoint and the people-check route refuse requests without their token on the Pi, and with it the status endpoint gives the database's size as a whole number, the Sharing page's link downloads a copy of the database (an approximate location) once without the cookie (skipped above 500 MB) and is refused from another address, a copy with no location, an approximate one at sizes 4 and 32, and the exact one (skipped above 500 MB, and the exact one when no place has a location) each come as an archive named for its kind, with no `deployment` row that has a `lat` where the kind empties them (none and size 32), the added tables and views only the kind's, the approximate table's rows all with a `radius_m` above 0, and the device's own database holding none of them and as many rows with a `lat` as before (counts only), the route answers 404 for an unknown key and, for each camera in Frigate, 200 with `answered` true and `objects` null where detection is off or a list of `label` and `stationary` objects where it is on (statuses, booleans, and lengths only; the question publishes `frigate/onConnect` and changes nothing in Frigate), the place in use on the Location page is `config.yml`'s, and `config.yml` has no `database_precision`; the `sharing:` block in `config.yml`, when there is one, has its eight keys in order and no `exact_location`, its `location` is the level `GET /sharing` gives for the server, `rounded_rows` is false only for no location and the widest size, and an area names the file's `deployment.survey_id` (keys, booleans, and level names only, since the file holds the place's coordinates); the diagnostics text holds none of the device's secrets, no entered secret that's set, and not the broker password; `config.yml` holds no secret; and each env line that carries an entered secret, `frigate.env`'s `PLUS_API_KEY` included, matches its file; the Detection page's model list names the device's detector and the running model for an admin and a viewer, lists the installer's model with its hash on a Coral unit, and answers no per-camera counts from a model's record, and the list's `fetch` field, the last Frigate+ download, is there for an admin and null for a viewer; using a Frigate+ model by an ID that isn't 32 hex characters is 403 for a viewer and 422 for an admin, before anything is sent to Frigate; the Network group has exactly its four checks, and none is `unknown` on a healthy unit; on `pii_free` units, once Node-RED has been up two minutes (skipped before), each radar the host expects has `info` in the internal status, with its eight answers and `answered_at` and its part number and firmware version as text. On any unit, once Node-RED has been up two minutes (skipped before), the Mounting page's answer gives each radar the host expects a `correction.in_force` with a part number and `answered_at` |
| `test_network.py` | The hotspot's profile (address, priority, device, IPv6 off), its password file (root and the code group, mode 640; never its contents), its firewall table and unit, the DNS file that sends every name to the unit, the retry timer and its state file (valid JSON, no password), the Wi-Fi country, and that the old Wi-Fi check is gone (no cron entry, no sudoers file, no scripts in `utils`); on the hotspot's address, a request with a foreign `Host` is redirected to the hotspot and one for the unit's own name or address is not, and the setup status names the hotspot only there; `sudo tm-control card --json` has its five keys and a 14-character password, and exits 2 without `sudo` (the test prints only the keys and the length, so no password reaches the test log) |
| `test_ai_coprocessor.py` | The expected co-processor and no other, its device and driver, Frigate's `AddDevice`, and a detector process (that has run an inference, with `live_traffic`) |
| `test_radars.py` | Expected serial ports and no extras, the ports Node-RED's last start listed, and that its container has them, the `TM_RADAR_SERIAL_PORT_*` names in `node-red-tm.env` and `config.yml`, no serial node switched off in the unit's `flows.json`, and, for the port of each radar name the host has no radar for and `config.yml` doesn't turn on, at most one `serial port ... error` line in Node-RED's journal since its start and a `... stopped` line after it (these two on `pii_free` units) |
| `test_cameras.py` | CSI sensors, the HEVC decoder's udev symlink and the decoder passed to the running Frigate container, Frigate cameras producing frames, go2rtc streams, `config.yml` camera entries, and Frigate answering `frigate/onConnect` with `frigate/camera_activity` on the Pi's broker (counts and booleans only), and Frigate's two reference frames for each camera that is on and sending being whole JPEGs at the detect size (byte counts, widths, and heights only, to size the kept pictures' ceiling; no picture is kept or opened; no deploy, and detection stays as it is) |
| `test_environmental.py` | Air-quality monitors enabled in `config.yml` and writing recent readings |
| `test_dataflow.py` | The install manifest says what the unit runs (its version is `X.Y.Z` or `X.Y.Z-dev`, its update channel is `development` exactly for `-dev`, its update repository is `<owner>/<repo>`, and its commit is a full commit id or `unknown`); `tmdb_migrate.py --check` passes (skipped for code from before #208), no plate reads, new radar and event rows (with `live_traffic`), deployment rows rounded and one open per enabled sensor on the configured survey, and, with `tm_control_login`, every survey id on an open `deployment` row is a place on the Location page (a deleted place's closed rows keep its id); the newest `watch_camera` and `watch_radar` rows are on a five-minute mark within 400 seconds of now, cover each camera and radar in `config.yml`, and agree with Frigate's stats and configuration (whether each camera is on, with no frame rate while it is off) and the inventory's radars (an enabled radar answered the power-state question and says whether it is on) (skipped for the first 11 minutes after Node-RED starts; reads only); the setup history has one open `setup_device` row (its `tm_version`, `schema_version`, and `frigate_version` are the manifest's, `PRAGMA user_version`, and Frigate's), one open `setup_camera` row for each `config.yml` camera that Frigate has (its detect size and zone keys are Frigate's), `events_with_setup` has as many rows as `events`, and Node-RED's status says the last snapshot was complete and arrived within 400 seconds (skipped for the first 2 minutes after `tm-control` or Node-RED starts; reads only), and the setup history has one open `setup_radar` row for each expected radar, with a part number, and none for another (skipped for the first 2 minutes after Node-RED starts; reads only) |
| `test_update.py` | What an update leaves on a device that has run one (each test skips on a device with no `update/state.json`): after an update that ended ok, no throwaway `prepare-*` image tag is left, each first stage of a two-stage build has its `stage-*` tag (the stages are the checkout's `tmsetup_update_images`), and the manifest names the commit the update installed with `git.modified` false (skipped when a later install rewrote the manifest); after any run that ended, no `resume.json` is left; and the restore points are root's alone (mode 700, `restore.json` mode 600), which the test lists and never reads; the update job's mirror and source trees are root's and no one else can write them (skipped on a device that never fetched a version); and `/update-switching` answers 404 with no body when no update has a resume marker (skipped while the marker is there) |
| `test_disruptive.py` | The stack recovers after a pod restart, after a reboot, and after a reset with no shutdown: units active, and Frigate, Node-RED, nginx, and the control app answering; Frigate follows the HEVC decoder after its `/dev/media` number changes; the home page loads with the pod stopped; the pod starts after its network unit fails once; with the control app stopped, app paths answer 503 with the rescue page; on `pii_free` units with `tm_control_login`, `sudo tm-control reset-admin` sends app paths to `/setup`, and claiming the Pi again with the inventory's login works. With `tm_control_login`: a restart from the control app restarts Frigate, and no row of the status report that was passing reads as a problem while Frigate starts; Frigate restarting itself through its own API leaves its Services row ok; a new time zone from it restarts the pod and nginx, and Node-RED's log times follow it; a reboot from it comes back without the control app or nginx restarting after a failure; and on `pii_free` units, a time set through it becomes the Pi's, saving and removing the ThingsBoard token through it writes and empties its file and env line and restarts Node-RED, and the same for the Frigate+ key restarts Frigate and leaves Node-RED running, and a database schema behind the migrations shows as an error on the status page (`--disruptive` only), and on `pii_free` units with `tm_control_login`, uploading a placeholder model's two files through the control app, listing it, downloading its package, and deleting it leaves Frigate's invocation unchanged (it never uses the placeholder), and, with no Frigate+ key set, using a Frigate+ model by its ID is refused with 409 `no_key` and leaves Frigate's invocation unchanged (it never contacts Frigate+); on `pii_free` units without a broker login, a made-up Frigate event published on the Pi's broker becomes an `events` row with its path, its boxes as fractions of the camera's detect size, no sub-label, no speed from Frigate, and no time stopped, and a made-up run of five messages for one object, `new` to `end`, becomes a row with the time it stood still, one stop, and its time in its zone; and on `pii_free` units with `tm_control_login`, the feed recovery: a camera's capture stopped with `SIGSTOP` inside Frigate's container makes the Cameras check an error that says the device will restart Frigate, the control app restarts Frigate by itself, and the check comes back ok and says it did, with one `Restarted Frigate` line in the control app's journal; and a camera turned off with Frigate's own switch for 3 minutes restarts nothing, and it is turned back on with its detection as it was. Run these two after every Frigate or go2rtc version change: the rule rests on how those two behave |

Some checks need a particular setup. Without it they're skipped, and the summary says why:
- **`pii_free`:** checks that read `config.yml`, `node-red-tm.env`, the unit's `flows.json`, or `tmdb.sqlite`, that write into the Pi's data folder, that compare the Pi's secrets with what it shows (on the Pi, so no value leaves it), that read Node-RED's internal token, that change the Pi's clock, that stop a camera's capture or turn a camera off, or that reset the control app's accounts.
- **`tm_control_login`:** checks that log in to the control app. They're also skipped, with a message, while the Pi is unclaimed.
- **The unit's radio on its hotspot:** the checks that call the hotspot's address (the foreign-host redirect and the setup status). They're skipped, with a message, while the unit is on a saved network. They don't change the unit's Wi-Fi.
- **`live_traffic`:** checks for new radar and event rows, and that the detector has run an inference.
- **The relevant hardware in `tm_expect`:** the radar, camera, and environmental checks.

Two login checks leave something behind:
- **The reset-admin test** (`--disruptive`, `pii_free` units with `tm_control_login`) deletes every control app account on the Pi, including viewers that people made, and ends every browser session. It then re-creates only the inventory's administrator, so everyone else has to be added again.
- **The login backoff test** makes six wrong logins. The control app remembers the failures against your machine's address for 15 minutes, unless a successful login from it clears them sooner. Meanwhile, one more wrong password from your machine makes you wait a few seconds. Without `tm_control_login`, a second run within those 15 minutes skips the test, because it can't clear the count first.

**The made-up event tests** (`--disruptive`, `pii_free` units without a broker login) publish made-up Frigate messages on `frigate/events` on the Pi's broker, which turns nothing on in Frigate: one `end` message alone, with an id ending in `-tmdev0`, and a run of five messages for one object, `new`, three `update`s, and `end`, with an id ending in `-tmdev1` and frame times counted from a minute before, so nothing waits. Each makes one row, which stays in `tmdb.sqlite`. Their label, `tmdev_check`, and their only zone, `zone_tmdev`, keep them out of every dashboard count. When the unit is sharing data, the events are uploaded like real ones.

**The seal test** (`--wipe <host>`, naming the one host under test again) removes everything on the unit. It runs only on a `pii_free` unit that is unclaimed, as a fresh install leaves it, and it fails otherwise. Before it uses the unit it also fails, naming what is in the way, when the unit has a login account the seal would refuse, an account other than the system account with a working password, no hotspot profile, or no stored hotspot password, or when its Wi-Fi is joined to a network. It records the unit (each file's path, owner, mode, a link's target, and for most files a hash; never a file's content, and never a hash of a picture, a clip, a log, a secret, the setup code, or a saved network), then uses it: it claims the unit with a made-up administrator, adds a viewer, plans a place at a made-up point and deploys there (so `config.yml` changes and a deployment row is written), enters a placeholder ThingsBoard token, saves a made-up Wi-Fi network that is never joined, and publishes two made-up events. It runs `sudo tm-control seal --used-unit` with nothing on its input, so the seal stops before its last step: every login (the system password and the SSH keys included), SSH, and the power stay as they were. Then it records the unit again and expects no difference but the ones the seal is allowed to leave (the token, the databases' bytes and the files SQLite keeps beside them, the setup code, the first-boot files, the installer's traces, the logs, the run lock the seal takes, the files the apps write again at a start, the empty preview folders Frigate makes, and Python's byte-code caches in the control app's code folder). The card is read only for its key names. With `TM_DEV_SEAL_DETECTION=1` it also turns one camera's detection on before the seal and checks that the seal turned it off: ask the maintainer first, as for any test that turns detection on. When it fails part way, the unit can be left claimed by the made-up administrator; install again.

**The unclean reset test** (`--disruptive`) resets the Pi without shutting it down, after a `sync`, as a power loss
would. It checks that every app comes back and that no image build did the boot's Podman refresh (#268).

The control app's actions in `test_disruptive.py` put back what they change, but you'll notice them while they run:
- **The time zone test** sets the Pi to another zone and back, through the control app. Each change restarts the pod and nginx, so the apps are down for a minute or two, twice.
- **The clock test** (`pii_free` units) turns NTP off, sets the clock 2 minutes ahead and then back, and turns NTP on again. A Pi without a time source can end up a second or two off.
- **The token test** (`pii_free` units) sets the ThingsBoard token to a placeholder and then removes it, through the control app. Each step restarts Node-RED. It leaves the token empty, as a `pii_free` unit has it, and skips when a token is already set.
- **The Frigate+ key test** (`pii_free` units) does the same with the Frigate+ API key. Each step restarts Frigate, so traffic isn't counted for about a minute each time. The placeholder has the format Frigate accepts, and Frigate never contacts Frigate+ with it while no `plus://` model is set and no snapshot is submitted. It leaves the key empty and skips when a key is already set.
- **The model test** (`pii_free` units) uploads a 16-byte placeholder model and its sidecar through the control app, downloads the package, and deletes the model again. It never chooses the placeholder, which would stop Frigate. It leaves the model folder as it was, and skips when a placeholder from an earlier run is still listed.
- **The schema test** (`pii_free` units) stops Node-RED, sets the schema version of `tmdb.sqlite` to 0, and starts Node-RED once without its migration, through a drop-in in `/run`. Then it stops Node-RED, puts the version and the unit back, and starts it again.
- **The feed recovery tests** (`pii_free` units) each restart the control app first, so its feed recovery starts with a clean memory, and the first restarts it again at its end, so nothing it did stays counted. The first stops one camera's capture inside Frigate's container until the device restarts Frigate, so that camera isn't counted for about 4 minutes. The second turns that camera off with Frigate's own switch for 3 minutes and back on. Neither turns on detection, snapshots, or recording; if turning the camera back on turned detection on, the test turns it off again and fails.
- **The reboot test** reboots the Pi from the control app, like `test_reboot_recovers` does with `reboot`.

If one of these runs is cut off before it puts things back, for example by killing it or pressing Ctrl-C twice, set the
Pi back yourself:
- **Time zone:** set it on the Date and time page, or run `sudo timedatectl set-timezone <zone>` and then
  `sudo systemctl restart traffic-monitor.service revproxy.service`, so the containers pick it up.
- **NTP:** turn it on on the Date and time page, or run `sudo timedatectl set-ntp true`.
- **The ThingsBoard token:** remove it on the Device page, under Tokens and keys.
- **The Frigate+ key:** remove it on the Detection page.
- **A camera's capture still stopped:** run `sudo systemctl restart frigate.service`.
- **A camera still turned off:** turn it on with its switch in Frigate's live view. A restart of Frigate doesn't turn it back on: Frigate keeps the switch and sets it again at start.
- **The placeholder model:** delete `tmdev-placeholder.tflite` on the Detection page.
- **The schema test's drop-in:** run `sudo rm -f /run/systemd/system/node-red-tm.service.d/tmdev-skip-migration.conf`
  and `sudo systemctl daemon-reload`. Until you remove it, or the Pi reboots, every start of Node-RED skips the database
  migration. The test also sets the database's schema version to 0, and the migration can't bring it back, because
  `0002_deployment_survey.sql` fails when it runs a second time. With `node-red-tm.service` still stopped
  (`sudo systemctl stop node-red-tm.service`), set `user_version` back to the number of the newest file in
  `container/node-red-tm/schema/migrations/` (the number its name starts with) as the code owner, which is `tmadmin` unless you changed
  it:
  `sudo runuser -u <owner> -- python3 -c "import sqlite3; con = sqlite3.connect('/opt/traffic-monitor/node-red-tm/db/tmdb.sqlite', isolation_level=None); con.execute('PRAGMA user_version = <number>'); con.close()"`.
  Then run `sudo systemctl restart node-red-tm.service`.

The tests keep secrets, such as session cookies and setup codes, out of their normal output. Don't add `-vv` or `--log-level=DEBUG` to a run whose output you'll share: the more detail pytest prints, the likelier it is to show one.

Each run is logged as `summary.md` and `results.jsonl`. Their code is what the last deploy to that host put on the Pi (with several hosts, the summary lists each one's last deploy), which can be another checkout (see [Testing another branch](#testing-another-branch)). `tmdev.py test` turns off pytest's cache, because its entries would name the host inside the repo.

The tests run only when `TM_DEV_HOSTS` names the hosts. `tmdev.py test` sets it; if you run pytest yourself, set it. Otherwise every device test is skipped, so running the repo's other tests never touches a Pi. If it's set but the inventory is missing, pytest stops with an error instead of skipping.

Before any test runs, each host is checked once for an SSH connection and passwordless sudo. If either is missing, that host's tests fail right away with the reason.

## Real Frigate events from a video file

Made-up messages on `frigate/events` test the flows, but not what Frigate itself sends: when it flags an object as stationary, which zones it lists, how often it updates. For that, a bench unit can play a video file as a camera, the way Frigate's own contributor docs set one up. It was first done for the time stopped bench (#347), and is written down so it can be done again.

**Rules first.** The clip comes from the maintainer, who has checked it for faces and anything else that identifies a person. Turning on Frigate's detection follows the hard rule in `AGENTS.md`: ask the maintainer first, each time, and only on the loop camera. The request says how many times detection will be turned on, and the consent, the times it went on and off, and the confirmation that it is off are recorded in the `tmdev check`. Recording and snapshots stay off, so Frigate keeps no picture, and nobody but the maintainer looks at the clip, a frame, or the live view.

**The clip.** One continuous take from a camera that doesn't move, a few minutes long, 16:9, ideally 1536×864 at 10 frames a second. Put it on the unit at `<install dir>/frigate/storage/tmdev/loop.mp4`, which Frigate sees as `/media/frigate/tmdev/loop.mp4`. The first one was HEVC, 8 minutes 34 seconds, 19 MB, and Frigate decoded it in software at 10 fps without skipping frames.

**The camera.** Paste this under `cameras:` in Frigate's configuration editor and choose **Save & Restart**:

```yaml
  tmdev_loop:
    enabled: true
    type: generic
    mqtt:
      enabled: false
    ffmpeg:
      hwaccel_args: []
      inputs:
        - path: /media/frigate/tmdev/loop.mp4
          input_args: -re -stream_loop -1 -fflags +genpts
          roles:
            - detect
    detect:
      enabled: false
      width: 1536
      height: 864
      fps: 10
    record:
      enabled: false
    snapshots:
      enabled: false
    objects:
      track:
        - car
```

- `hwaccel_args: []` makes Frigate decode the file in software, since the unit's hardware decoder is set up for the camera's own stream. Only cars are tracked, so a person in the clip never becomes an object.
- `-re` plays the file in real time and `-stream_loop -1` starts it again the moment it ends. So each pass starts one clip length after the one before, and the same cars come at the same points in every pass, which lets you line events up with the clip by time alone. A restart of Frigate starts the clip from the beginning, about ten seconds later.
- After **Save & Restart**, confirm in `/api/config` (sent with `X-Cache-Bypass: 1`) that detection is off for `tmdev_loop` and for the unit's own camera before asking to turn it on, because Frigate remembers the switch across restarts. Detection is then turned on with the Cameras page's Frigate detection switch.

**Zones.** Draw them in Frigate's zone editor on `tmdev_loop`, with names that start `zone_tmdev_`, so the rows are in no dashboard count. A zone holds an object when the bottom middle of its box is inside, so a car parked beside a lane can count in the lane's zone; draw a parking zone generously. A zone with side lengths (speed estimation) lists an object only while it moves. Without the flows' own zones (`zone_capture`, `zone_near`, `zone_far`, `zone_radar`), events are still recorded. The zones then give no direction, so an event has a direction and a speed only when the paired radar had readings in its window, and those are the bench's, not the clip's.

**The Cameras page entry.** Add one for `tmdev_loop` and pair it with the unit's radar, before detection goes on: Node-RED records nothing from a Frigate camera without an enabled entry. The page gives the entry a neutral key (`camera_` and a number and six letters or digits), which is what the rows carry.

**Watching the messages without seeing pictures.** Run a small listener on the Pi that subscribes to `frigate/events` on the unit's broker and writes one line for each message with only the fields the test needs (frame times, `stationary`, `current_zones`, and so on), and read only that file. Delete it afterwards. Stop the listener in a `tmdev.py run` of its own: `pkill -f <pattern>` also matches the remote shell when any word of the same command contains the pattern.

**The radar** measures the bench, not the clip. To test anything that uses its readings, insert made-up `radar_dov` rows (with the maintainer's OK) with a `deployment_id` of their own, covering an event's window before that event ends, and delete them by that `deployment_id` afterwards. A write to `tmdb.sqlite` while Node-RED runs can make one of its own writes fail if they land at the same moment, so keep it to one short transaction.

**What Frigate 0.18.2 did** on the first run, with its defaults at 10 frames a second (stationary after 10 seconds without moving, which is 100 frames; an object given up 5 seconds after it was last seen, 50 frames):
- A passing car sent 14 to 19 messages over about 4 seconds in view, and its event ended about 5 seconds after its last frame.
- A car that parked was flagged stationary about 10 seconds after it stopped moving; a stationary object got an update once a minute (the longest gap between two messages was 60.2 seconds).
- Cars parked through the whole clip kept one id across the jump back to the clip's start.
- A parked car hidden for a second by a passing one was lost: its event ended as if it had moved, so it was recorded, and Frigate found it again under a new id.

**Afterwards.** Turn detection off with the Cameras page's switch (or `PUT /api/camera/tmdev_loop/set/detect` with `{"value": "OFF"}` on the unit's port 5000), and confirm it in `/api/config` sent with `X-Cache-Bypass: 1`. Frigate keeps that switch across restarts, so a restart alone doesn't turn it off. Record the switch-off and its confirmation in the `tmdev check`. Then remove the Cameras page entry and the camera from Frigate's config, restart Frigate, and delete the clip. The session's rows stay in `tmdb.sqlite`, along with the entry's deployment and watch log rows.

## Units for other people

The `factory` commands are for a person who prepares units for other people. The first, `factory card`, gets a freshly written card ready before the unit's first boot; the rest install, claim, test, and seal the unit (see [the bench commands](#the-bench-commands) below). The person's guide is the docs page [Prepare units for other people](../../docs/build-your-own-device-diy/prepare-units.md).

1. Write the card with Raspberry Pi Imager. Any hostname will do, because the command replaces it. Set a user name and password: that account becomes the unit's own system account. Set nothing for Wi-Fi.
2. Mount the card's boot partition on your machine and run the command, before the card has ever started a Pi. On a card that has started a Pi, the command changes the file, but the Pi doesn't read it again.

   ```bash
   .venv/bin/python script/devpi/tmdev.py factory card <boot partition> --ai hailo8l                  # the unit's AI accelerator
   .venv/bin/python script/devpi/tmdev.py factory card <boot partition> --ai none --air-quality --country GB
   ```

   `--ai` is one of `none`, `edgetpu_usb`, `edgetpu_pci`, `hailo8l`, or `hailo8`. `--air-quality` records that the unit has the air quality monitor. `--country` is the unit's Wi-Fi country (default `US`). `--address` is how the bench reaches the unit, recorded in the inventory (default `<name>.local`). `--login` and `--key` work as for `pi-login`.
3. Unmount the card before you take it out.

The command edits `user-data` on the card:

- It gives the unit a name: `tm-` and a four-character code of letters and digits other than 0, 1, I, and O, with at least one digit, such as `tm-4f2a`. When the installer sets up the unit's hotspot, the hotspot takes the same four characters (`TM-4F2A`), so one code names the unit on a network and on its hotspot.
- It adds the key-only `tmdev` login that `pi-login` prints.
- It turns off password login over SSH, so the account made in Imager can't log in over SSH. SSH stays on for the key.
- It moves the account made in Imager to the head of the card's list of accounts, ahead of `tmdev`. Raspberry Pi OS gives the first account it makes user and group ID 1000, so the unit's own account keeps them, and `tmdev` gets the next.

The account's own settings are left as they are. The file is written again whole, so its comments and layout are not kept. It holds that account's password hash: the command never prints the file or quotes it.

The command also lists the unit in the factory inventory, with its accelerator, its Wi-Fi country, and the standard unit's camera and radar. The inventory is an Ansible inventory, kept outside any repo with mode 0600. It names real units, and each unit's name is its hotspot's name, so never commit it. The command writes it again whole each time, so edits are kept but comments are not. It keeps every code it has ever issued, so no code is given twice, even after a unit leaves the list. A code whose card couldn't be written stays used too. Run the command again on a card it has already named and the unit keeps its name. A card fresh from Imager always gets a new name, even when the hostname typed in Imager is a listed unit's.

### The bench commands

After the card, each stage is one command, run with the unit's name from the factory inventory:

```bash
.venv/bin/python script/devpi/tmdev.py factory install tm-4f2a[,tm-9k3p]   # the installer over the bench login, from a release tag (--rehearsal: any checkout; --force-configs: the installer's -f)
.venv/bin/python script/devpi/tmdev.py factory claim tm-4f2a               # claim with the bench account "bench"; its password goes in the inventory
.venv/bin/python script/devpi/tmdev.py factory token tm-4f2a               # the access token, asked without echo or read from a pipe
.venv/bin/python script/devpi/tmdev.py factory test tm-4f2a                # the device tests (--disruptive included), then one live pass
.venv/bin/python script/devpi/tmdev.py factory seal tm-4f2a                # tm-control seal over SSH, the printed card, the answer
.venv/bin/python script/devpi/tmdev.py factory status [tm-4f2a]            # every unit's progress, or one unit's record
```

- **The record.** Each unit has one open record in the run log: a run of kind `unit` with fixed items (card made, installed, claimed, access token set, device tests, live pass, air quality reading, sealed). It isn't a check, so `check` commands never see it. An install marks the tests as not run, and a seal that powered the unit down closes the record, which adds its row to `LOG.md`. No item holds a setup code, a password, or a token.
- **The bench account.** `factory claim` keeps the bench account's login on the unit's inventory entry as `tm_control_login`, where the device tests read a login, so `factory test` runs them against the factory inventory as it is. The seal removes the unit's entry; its code stays issued.
- **The live pass.** `factory test` asks, turns Frigate's detection on for the unit's one camera through the control app, waits up to five minutes for an event with a direction and a radar speed, and turns detection off again, read back from Frigate's `/api/config` with `X-Cache-Bypass: 1`, however the pass ends. It exits 3, with a line in capitals, when it can't confirm detection is off. On a dev Pi, the project's rule on turning detection on still applies: its question isn't the maintainer's consent.
- **The page.** `factory seal` writes the card's page only under `$XDG_RUNTIME_DIR/tm-factory/` (refused unless that is tmpfs or ramfs), opens it, and deletes it on every way out. When the opener is a snap (a program in `/snap/bin`, a script that runs one, or, for `xdg-open`, a default browser whose desktop file is in snapd's folder), the page goes in that snap's own `$XDG_RUNTIME_DIR/snap.<name>/tm-factory/` instead, because snap confinement keeps the browser out of the rest; the clean-up empties and removes every snap's page folder. `TM_FACTORY_INSERT` names another template than `~/.config/traffic-monitor/insert-template.html` or the default `script/devpi/insert-template.html`, and `TM_FACTORY_OPEN` another opener than `xdg-open`.
- **One remote install at a time.** `tmsetup.sh -H` writes every remote run's hosts to one file, `~/.tmsetup/inventory`, so `factory install` and `tmdev.py deploy` (without `--on-pi`) both take `~/.tmsetup/remote-install.lock` and refuse while another holds it.
- **The setup code is hidden in the run log,** in a key and in the installer's sentence, so a deploy's saved output no longer shows a new dev unit's code: read it on the unit with `sudo tm-control card`.

## The run log

The log lives on your machine, outside the repo, at `~/.local/state/traffic-monitor/dev-tests/` by default. It follows `$XDG_STATE_HOME` if you set that, and `TM_DEV_LOG_DIR` overrides it. Run `tmdev.py log --path` to print the exact location.

Every message, `summary.md`, and `checklist.md` gives the full path of its run directory. The `runs/...` links in `LOG.md` are relative to the log directory.

```text
~/.local/state/traffic-monitor/dev-tests/
  LOG.md          one row per deploy, check, or test run, newest last
  runs.jsonl      the same rows as JSON lines
  log.lock        held while a row is added to either, so two sessions' rows don't mix, and while a check
                  opens, so two sessions can't both find a host free
  active-check-<host>  the host's open check: its run directory
  runs/<UTC time>-<kind>-<host>[-pr<N>]/
    meta.json     host, code under test (branch, commit, uncommitted files), tools if they differ, arguments, result
    tmsetup.log   deploys (on-Pi deploys also keep rsync.log)
    summary.md    device-test runs, with results.jsonl
    checklist.md  checks, with commands.log and cmd-NNN.out
  adhoc/<date>/   commands run while their host had no check open
```

To see how a Pi did:
- **Latest rows:** `tmdev.py log` shows them, and `tmdev.py log --path` prints where the log is.
- **One run:** open the row's directory. Each `summary.md` and `checklist.md` also names the last deploy to that host, so you can tell which code the Pi was running.
