# Back up the device

An update doesn't delete your data. The copies on this page are for a card that fails, or an update that goes wrong. An administrator saves the database from the Data export page, and the settings files with Cockpit or over SSH.

## What an update saves, and what it doesn't

| What                                                                                                                                                                 | Saved by an update?                                                                                                                                                                                                                                                                            |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| The device's settings: the two `config.yml` files, go2rtc's settings, the env files, the accounts and places in the control app's database, and the device's secrets | Yes, as a restore point on the device. The two newest are kept. See [the restore point](https://docs.trafficmonitor.ai/v0.8.0/development/software-update/#the-restore-point) for what it holds.                                                                                               |
| The database of counts, speeds, and readings                                                                                                                         | No. When an update changes the database's layout, the device first saves one copy of it on the device, when there is room for one, and the next such change replaces that copy. See [Schema versions](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/data-overview/#schema-versions). |
| Frigate's recordings and snapshots                                                                                                                                   | No                                                                                                                                                                                                                                                                                             |
| Kept reference pictures                                                                                                                                              | No                                                                                                                                                                                                                                                                                             |
| Frigate's detection models                                                                                                                                           | No                                                                                                                                                                                                                                                                                             |

The restore point and the database's one copy are on the same card as the data, so neither helps when the card fails. Save a copy somewhere else before an update, and now and then between updates.

## Save the database

Use the **Download the database** button on the [Data export page](https://docs.trafficmonitor.ai/v0.8.0/ui/database/#download-the-database). It saves the database as it is to the computer or phone you're using, in a file named `<device-id>_<time>_tmdb.tar.gz`. The **Download your data** card on the [Sharing page](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/#download-your-data) makes copies for sharing instead, with the location you choose added or left out, and they aren't for putting back.

## Save the settings

Two files hold the settings a person edits:

- `/opt/traffic-monitor/node-red-tm/config/config.yml`: the device's settings, including its places and sensors.
- `/opt/traffic-monitor/frigate/config/config.yml`: Frigate's settings, including cameras, zones, and masks.

With Cockpit, open `http://<device>:9090/` and log in with the Raspberry Pi user account, as [System administration](https://docs.trafficmonitor.ai/v0.8.0/use/system-admin/#cockpit) describes. Turn on **Administrative access**, which the settings files need, open **Tools → File Browser**, go to each file's folder, and download the file.

Over SSH, the files belong to the device's own account, so first copy each one to your home folder, readable by you alone. On the device:

```
sudo cat /opt/traffic-monitor/node-red-tm/config/config.yml > ~/node-red-config.yml
sudo cat /opt/traffic-monitor/frigate/config/config.yml > ~/frigate-config.yml
chmod 600 ~/node-red-config.yml ~/frigate-config.yml
```

Then fetch the two copies. Run this on your computer, not on the device:

```
scp <username>@<hostname>.local:node-red-config.yml .
scp <username>@<hostname>.local:frigate-config.yml .
```

When you have them, remove the copies from the device's home folder: `rm ~/node-red-config.yml ~/frigate-config.yml`.

Keep these copies private

Node-RED's `config.yml` holds the device's exact location. Keep the copy where only people who should know where the device is can read it, and don't post it or attach it to a question. A radar's extra commands are in it as typed, so a password typed into one is in the copy. Frigate's `config.yml` holds a camera's login if you typed one into a stream's address. The device's own tokens and keys are not in these two files, because the device keeps them apart. After a fresh install, enter them again on their pages: the ThingsBoard token on the [Sharing page](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/#set-the-access-token), the Plate Recognizer token and license key on the [Device page](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#tokens-and-keys), and the Frigate+ key on the [Detection page](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#frigate-plus).

## What these copies leave out

- The accounts, the places and their exact locations, and the choices you made on the Sharing page are in the control app's own database. It has no download, so a new install sets them up again. An update's restore point holds a copy of that database on the device.
- Kept pictures leave the device one at a time, from their place on the [Location page](https://docs.trafficmonitor.ai/v0.8.0/use/location/#download-one-picture), or with a database copy from the Sharing page. That copy holds only the pictures you [included](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/#include-reference-pictures), so it isn't a backup of them.
- The models Frigate runs are downloaded one at a time on the [Detection page](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#download-a-model).
- Frigate's recordings and snapshots are in `/opt/traffic-monitor/frigate/storage/`. Copy them from there with `sudo` if you want to keep them; they can be large.

## Put a copy back

Do this over SSH, on the device, with a copy you saved earlier. The command that updates Frigate's settings runs as the code owner, which the steps assume is `tmadmin`, the installer's default; use the owner you chose with `-o` if you chose another.

### The database

The download is a `.tar.gz` file. Unpack it on your computer, and copy the `tmdb.sqlite` inside it to the device, for example to your home folder.

Put back only the plain download, the one whose file is named `tmdb.sqlite`. A copy from the Sharing page is not for putting back. One that holds approximate or exact locations (`tmdb-approximate-locations.sqlite`, `tmdb-exact-locations.sqlite`) would leave its table of locations in the device's database, and every later download of the database would carry it. One without locations (`tmdb-no-locations.sqlite`) would leave the device's deployments with none, and so would an approximate copy at [the fifth size](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/#choose-the-location-in-the-copy).

Then, on the device:

```
sudo systemctl stop node-red-tm.service
sudo rm -f /opt/traffic-monitor/node-red-tm/db/tmdb.sqlite-journal /opt/traffic-monitor/node-red-tm/db/tmdb.sqlite-wal /opt/traffic-monitor/node-red-tm/db/tmdb.sqlite-shm
sudo cp ~/tmdb.sqlite /opt/traffic-monitor/node-red-tm/db/tmdb.sqlite
sudo systemctl start node-red-tm.service
```

Copying over the device's file keeps its owner and permissions. The removal clears a journal that a crash may have left, which SQLite would otherwise apply to the copy.

When Node-RED starts, it brings a copy from an older version up to date, as [Schema versions](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/data-overview/#schema-versions) describes. It can't use a copy from a newer version than the device runs: it leaves that copy as it is and logs a warning. Put back a copy from this version or an older one.

### The settings files

Copy each file back over the device's file, then restart the service that reads it. Read the warning below the steps before you put back Node-RED's `config.yml`.

```
sudo cp ~/node-red-config.yml /opt/traffic-monitor/node-red-tm/config/config.yml
sudo cp ~/frigate-config.yml /opt/traffic-monitor/frigate/config/config.yml
sudo systemctl restart node-red-tm.service
sudo systemctl restart frigate.service
```

A Frigate `config.yml` saved before the device had its stream login and proxy settings lacks them. Run this to add what is missing, then restart Frigate again:

```
sudo -u tmadmin tm-control migrate --frigate-config /opt/traffic-monitor/frigate/config/config.yml
sudo systemctl restart frigate.service
```

The command prints `up to date` when nothing is missing.

Put back Node-RED's `config.yml` only where the copy was taken

The control app reads a put-back `config.yml` as a hand edit of the location. A `survey_id` that a place on the device has is a move to that place, and an id it doesn't have becomes a new place in use. A changed `lat` or `lon` is a correction of the place in use, which changes the location stored with its records already in the database. Node-RED starts new deployments as soon as the file is saved. [Edit the location by hand](https://docs.trafficmonitor.ai/v0.8.0/configuration/node-red-config/#edit-the-location-by-hand) lists each case. Put the file back when the device is at the place the copy was taken. If the device has moved or its location has been corrected since, make those changes again on the [Location page](https://docs.trafficmonitor.ai/v0.8.0/use/location/index.md) instead of putting the old file back, or copy back only the parts you need.
