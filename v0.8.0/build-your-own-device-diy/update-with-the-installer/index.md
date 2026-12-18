# Update with the installer

An update reruns the installer from a newer copy of the repository. Your data and your settings stay; the containers are rebuilt.

Most devices update from the control app's **Software update** page; see [Update the software](https://docs.trafficmonitor.ai/v0.8.0/build-your-own-device-diy/update/index.md). Use the installer's steps below for:

- a device on a version before 0.8.0, which has no Software update page (after this one update, later ones can use the page)
- a device with the Plate Recognizer add-on
- a device whose detector needs a driver
- a release whose notes say it needs the installer
- a device installed from a branch or a changed copy of the repository
- several devices at once, from a computer
- a device whose control app doesn't start

## Before you update

- Read the [release notes](https://github.com/glossyio/traffic-monitor/releases). A release that needs a fresh image says so.
- Download a copy of the database. On a version before 0.8.0, use the [Data export](https://docs.trafficmonitor.ai/v0.8.0/ui/database/#download-the-database) page; on 0.8.0 or later, [Back up the device](https://docs.trafficmonitor.ai/v0.8.0/use/backup/index.md) describes how.
- Make sure the device has an internet connection. The update downloads packages and rebuilds the container images. Rebuilding Frigate's image compiles ffmpeg on the device, which can take about 20 minutes.
- If the device has a clock battery that isn't the official rechargeable one, add `-C no_clock_battery_charging` to the installer run below. Otherwise the installer turns on charging for the [clock battery](https://docs.trafficmonitor.ai/v0.8.0/build-your-own-device-diy/recommended-hardware/#clock-battery).

## Update

Connect to the device over SSH, then update the clone you installed from and rerun the whole installer:

```
cd traffic-monitor
git pull
bash script/tmsetup.sh
```

Run the whole installer rather than a single tag, because one version's changes can span several components.

While an update from the Software update page is running, the installer stops at once and asks you to wait.

Restart when the installer asks. When the services come back, the Node-RED service applies any database schema changes before it opens the database. [Schema versions](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/data-overview/#schema-versions) describes the copy it saves first.

Every app asks for the device's login, and the Node-RED editor has no login of its own: it opens for the device's administrator. If the device has no administrator account yet, every page opens the setup page instead. Claim the device with the setup code from the end of the installer's output; until the device is claimed, `sudo cat /etc/traffic-monitor/setup-code` also shows it. [Control app and login](https://docs.trafficmonitor.ai/v0.8.0/use/control-app/index.md) walks through setup and adding accounts.

The installer printed `tm-control migrate: WARNING` or `ERROR`

The installer brings Frigate's configuration up to date, moves the ThingsBoard and Plate Recognizer tokens out of `config.yml` and the add-on's env file and a Frigate+ key out of `frigate.env`, and warns about what it can't change safely. An `ERROR` line means the installer stopped; the last item below covers the two causes. Each warning names the camera, stream, setting, or file. To find the warnings later:

```
grep -E 'tm-control migrate: (WARNING|ERROR)' ~/tmsetup-*.log
```

**A camera input or stream without a login.** A camera's input `path` in Frigate's configuration reads a stream on port 8554 without a login. If that path points at this device, for example by its IP address, add `{FRIGATE_GO2RTC_RTSP_USER}:{FRIGATE_GO2RTC_RTSP_PASSWORD}@` before the host in Frigate's configuration editor. The [higher-resolution stream](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/#higher-resolution-stream) section shows a complete path. If it points at another device, leave it as it is.

**An `auth`, `proxy`, or `tls` setting.** The installer adds the settings that turn off Frigate's own login and let Frigate trust the user and role that the device's login passes on. It leaves a section that's already there as it is, and warns when a setting in it would get in the way:

- `auth.enabled` or `tls.enabled` is true or missing: Frigate asks for its own login as well as the device's, or serves its port over TLS, which the device doesn't use.
- A `proxy` setting doesn't match, followed by `auth was not added` when the file had no `auth` section: Frigate could trust user and role headers the device doesn't set, so the installer leaves Frigate's own login on.

Change each named setting to match the [default Frigate config](https://github.com/glossyio/traffic-monitor/blob/main/container/frigate/config/config.yml.j2), in `/opt/traffic-monitor/frigate/config/config.yml` over SSH. Then run `bash script/tmsetup.sh -t frigate`, which adds what's still missing, and restart Frigate with `sudo systemctl restart frigate.service`.

**A token or key that wasn't moved.** The installer moves a ThingsBoard token, a Plate Recognizer token, and a license key that it finds in `config.yml` or in `plate-recognizer.env`, and a Frigate+ key typed into `frigate.env`, to the device's secrets, and deletes the keys from `config.yml`. It leaves a value that isn't text, or that has a character a token can't have, such as a space, and warns about it. A Frigate+ key moves only in the format Frigate+ shows it in, on its own or between double quotes; for a key it leaves, the installer writes the device's own key, or none, into `frigate.env`. It also warns when a value differs from the one the device already holds. The device keeps the value it holds, and `config.yml` and the env files are backed up with a timestamp, so the other value stays in the backup. That backup's name ends in `.migrate.bak`, and it stays until you delete it. Enter the ThingsBoard token on the control app's [Sharing page](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/#set-the-access-token), the Plate Recognizer values on its [Device page](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#tokens-and-keys), or the Frigate+ key on its [Detection page](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#frigate-plus), and delete a key the installer left in `config.yml`.

**A file that is a symbolic link, or a YAML error (`ERROR`).** The installer refuses to change a `config.yml` or env file that is a symbolic link, and stops. Replace the link with the file itself, then run the installer again. A YAML error in Node-RED's `config.yml` also stops the installer, as one in Frigate's does. Fix the error in `/opt/traffic-monitor/node-red-tm/config/config.yml`, then run the installer again.

A Frigate `config.yml` that you saved and put back may lack the camera stream login and the proxy settings. [Put a copy back](https://docs.trafficmonitor.ai/v0.8.0/use/backup/#put-a-copy-back) has the command that adds them.

Port 1883 accepts MQTT connections only from the device itself unless the broker has a login. If a display board, Home Assistant, or another device on your network reads MQTT from this device, give the broker a login and give it to that device; see [Connect from other devices](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/integrations/#connect-from-other-devices).

Open `http://<device>/`, log in, and check the [Monitoring dashboard](https://docs.trafficmonitor.ai/v0.8.0/ui/monitoring/index.md) for new counts. After an update from a version without the Location page, that first visit to the control app also sets up the device's places; see [Places after an update](#places-after-an-update).

To update several devices from your computer, use the remote form of the installer described in [Install the software](https://docs.trafficmonitor.ai/v0.8.0/software-installation/#install-from-another-computer).

## Places after an update

An update from a version without the control app's Location page brings the location settings up to date:

- The installer removes `database_precision` from `config.yml`, whatever it holds, because the database always stores the location rounded to about 1 km. Any `lat` and `lon` under a camera or radar leave `config.yml` when Node-RED first starts after the update, because the location belongs to the whole device, and Node-RED's log names each sensor.
- When Node-RED first starts, it saves a copy of the database, gives each location in the stored rows a place id, and rounds the stored coordinates to two decimal places, once. The copy keeps the exact rows until the next update that changes the database replaces it; see [Schema versions](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/data-overview/#schema-versions).

Then open the control app and log in, as any user. The first time its home page, Status page, or [Location page](https://docs.trafficmonitor.ai/v0.8.0/use/location/index.md) opens after Node-RED has started, the control app sets up the device's places:

- Each location in the saved copy becomes a used place, marked **Imported from your previous settings**.
- The place at the location in `config.yml` becomes the place in use, and the control app writes its id into `config.yml`, so the deployments running now carry on. If no imported place is at that location, for example because it changed while the device was off, the control app makes a new place from `config.yml`, and new deployments start.
- A device with no location in `config.yml` gets a new place in use with no location. Its past places are imported all the same.

Open the control app before the next update

The control app reads the past places from the saved copy, and the next update that changes the database replaces it. Open the control app before then, and keep the copy until the Location page lists the places. If Node-RED hasn't answered yet, the Status page's Location check says the places haven't been set up, and the control app tries again each time a page that shows the checks opens.

If there's no copy, or the control app can't read it, the control app skips the import and makes only the place in use, from `config.yml`. The past places' records stay in the database, grouped by place id, but the Location page doesn't list those places.

A device whose sensors had their own coordinates

The update gives each sensor's own location a place of its own. Once the control app writes the place in use into `config.yml`, each sensor whose location differed from the device's starts a new deployment there. Its earlier records stay with their own place, which the Location page lists as used. A copy of `config.yml` saved beside it keeps the sensor's own `lat` and `lon`.

## Headings after an update

A release that records which way each sensor faces in whole degrees replaces the compass point called `bearing`. The update converts what the device holds, and starts no new deployment:

- When Node-RED next starts, before it records anything, it rewrites each `bearing` in `config.yml` as `heading_deg`, the centre of its compass point. A value that isn't one of the eight points stays as it is, with a warning in Node-RED's log. [If your file still says `bearing`](https://docs.trafficmonitor.ai/v0.8.0/configuration/node-red-config/#if-your-file-still-says-bearing) has the table of centres and what to do about such a value.
- At the same start, the database migration fills each deployment row's `heading_deg` the same way and removes the `bearing` column. It first saves a copy of the database, when there is room for one, and that copy keeps the old values.
- The control app's places keep their sensors' headings in the same way.

A dashboard or script that read `bearing`, from the database or from ThingsBoard, has to read `heading_deg` now; see [Integrations](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/integrations/#thingsboard).

## Comments after an update

Versions before 0.8.0 had a comment form on the Data export page. The form is gone, and when Node-RED first starts after the update, the database migration removes the `comments` table and overwrites its rows. Keep notes about a site, such as road work or a settings change, in your own records.

To keep the notes a device already holds, download the database before you update; that file has the `comments` table. The copy of the database that the migration saves first, when there is room for one, has it too, until the next update that changes the database replaces that copy; see [Schema versions](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/data-overview/#schema-versions). Don't share that copy: it is the database as it was before the update, with everything an earlier version stored.

## Sharing after an update

A device that was already uploading to ThingsBoard keeps uploading after an update, with the location as the database stores it, about 1 km. Nothing finer is sent, and the exact location stops until an administrator chooses it under **Location the server receives**. Open the control app's [Sharing page](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/index.md), check the choices, and choose **I've reviewed this** or **Save**; until then the Status page shows **Review sharing**. A device that doesn't upload isn't affected. An old placeholder server address in `config.yml` (`tb.server.com`) changes to Traffic Monitor's server, and only while the upload is off.

The device doesn't upload its settings files, and the legacy dashboard has no Backup & Restore section. To keep a copy of your settings, see [Back up the device](https://docs.trafficmonitor.ai/v0.8.0/use/backup/index.md).

## Frigate's settings after an update

An update doesn't change Frigate's config file. A device installed before v0.8.0 keeps the labels and zones it was installed with until you change them in Frigate:

- To count trucks and buses as cars, add the lines in [A device installed before v0.8.0](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/#installed-before-080).
- Its zones were drawn for a larger picture and reach outside it. Draw them again; see the note under [6. Adjust the zones](https://docs.trafficmonitor.ai/v0.8.0/setup-guide/#6-adjust-the-zones).

## What an update changes

An update replaces the container images, service units, Node-RED flows, and the reverse proxy configuration. It keeps your settings files, the database, Frigate's recordings, and the device's accounts. With `-f`, it also replaces the settings files with fresh copies from the templates and keeps each old file beside the new one with a timestamp. The fresh `config.yml` has the upload off, which turns off every [sharing](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/#what-the-installers-f-does-to-sharing) choice. [What `-f` replaces](https://docs.trafficmonitor.ai/v0.8.0/reference/tmsetup/#what-f-replaces) lists the files.

Use `-f` when a release changes the settings files and you want the new template. Afterwards, turn Frigate's detection back on and redo your settings from the timestamped copies: the `sensors` section of `config.yml`, and zones in Frigate. [First-time setup](https://docs.trafficmonitor.ai/v0.8.0/setup-guide/index.md) walks through each. You don't need to copy back `survey_id`, `lat`, `lon`, the headings, or how each sensor is mounted: within a few seconds of the installer writing the file, the control app puts back the place in use, its location, the way each sensor faces there, and what was saved for it on the Mounting page, a radar's speed correction included. Nobody needs to open it; see [Edit the location by hand](https://docs.trafficmonitor.ai/v0.8.0/configuration/node-red-config/#edit-the-location-by-hand).

Node-RED flow changes made in the editor on the device are replaced on every update. Commit them to the repository instead; see [Dev environment](https://docs.trafficmonitor.ai/v0.8.0/development/dev-environment/index.md).

## Update one component

Each installer tag reruns one component, plus anything that has to change with it; see [Tags](https://docs.trafficmonitor.ai/v0.8.0/reference/tmsetup/#tags). For example, after adding a radar the device wasn't installed with:

```
bash script/tmsetup.sh -t node-red-tm
```

After an update from the Software update page

An update from the Software update page doesn't change the folder you installed from, so afterwards that folder holds an older version than the device runs. A tag installs its component from the folder, and the tags that [Tags](https://docs.trafficmonitor.ai/v0.8.0/reference/tmsetup/#tags) says change together install the control app from there too. So the installer compares the two versions first and stops when they differ. It prints the two commands that bring the folder to the device's version; run them, then run the tag again. [A folder at another version](https://docs.trafficmonitor.ai/v0.8.0/reference/tmsetup/#a-folder-at-another-version) has the rule.

[Installer options](https://docs.trafficmonitor.ai/v0.8.0/reference/tmsetup/index.md) lists the tags and flags.
