# System administration

## Cockpit

[Cockpit](https://cockpit-project.org/) is the device's system console in the browser. It shows the services and their logs, the Podman containers, system updates, and the user accounts, and it has a terminal, so most administration needs no SSH client.

Open `http://<device>:9090/`, with the same name or address you use for the home page, and log in with your Raspberry Pi user account. Administrators also have a **Cockpit** tile on the home page, which opens the same address and names the account to log in with.

Cockpit has its own port and its own login. It doesn't need the home page, the [control app](https://docs.trafficmonitor.ai/v0.8.0/use/control-app/index.md), or the apps, so it still opens when they don't. Use it when:

- the home page doesn't load, or a page says the control app isn't answering
- you want to restart a service, or read its log
- you need a terminal and have no SSH client
- you want to install system updates or change the system password

Who can open Cockpit

Anyone on your network can reach Cockpit's login page. Only the Raspberry Pi user account gets past it. The control app's accounts don't work there.

## Services

The Traffic Monitor runs as systemd services. The app containers run inside one Podman pod. nginx and the control app run on the host, outside the pod, so the home page and the login stay up when the pod is down.

Start with the control app's [Status page](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#the-status-page): it shows each service's state, and when one has stopped or keeps failing, its check has a **Restart** button. Use Cockpit or SSH for the rest, such as restarting the control app itself, or a service that looks running but misbehaves.

| Service                    | What it runs                                                                                                                                                                                                      |
| -------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `traffic-monitor.service`  | The pod that holds Frigate, Node-RED, and Plate Recognizer if installed                                                                                                                                           |
| `frigate.service`          | Frigate, object detection                                                                                                                                                                                         |
| `node-red-tm.service`      | Node-RED: the Traffic Monitor logic, dashboards, database, and MQTT broker                                                                                                                                        |
| `tm-control.service`       | The [control app](https://docs.trafficmonitor.ai/v0.8.0/use/control-app/index.md): the home page's data, the login, the device's accounts, and the status checks. nginx asks it to check the login for every app. |
| `revproxy.service`         | nginx, which serves the home page and the `/dashboard/`, `/frigate/`, and other paths                                                                                                                             |
| `plate-recognizer.service` | The optional [Plate Recognizer](https://docs.trafficmonitor.ai/v0.8.0/add-ons/plate-recognizer/index.md) add-on                                                                                                   |
| `go2rtc_server.service`    | go2rtc, which reads the Pi camera and streams it to Frigate. It runs on the host, not in the pod.                                                                                                                 |

Over SSH:

```
sudo systemctl status traffic-monitor.service   # or any service above
sudo systemctl restart node-red-tm.service      # after editing node-red-tm.env
sudo journalctl -u frigate.service -f           # follow a service's log
sudo podman ps                                  # running containers
```

## When to restart what

| After you                                          | Do this                                                                                                                                                                                                                                                                                                                                                                                                                |
| -------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Edit Node-RED's `config.yml`                       | Nothing. The Traffic Monitor reads the file again when you save it. If the change doesn't show, check the file for a YAML error. For the location, use the control app's [Location page](https://docs.trafficmonitor.ai/v0.8.0/use/location/index.md) instead; [Edit the location by hand](https://docs.trafficmonitor.ai/v0.8.0/configuration/node-red-config/#edit-the-location-by-hand) says what a hand edit does. |
| Edit `node-red-tm.env`                             | `sudo systemctl restart node-red-tm.service`. The container reads the file only when it starts.                                                                                                                                                                                                                                                                                                                        |
| Edit `frigate.env`                                 | `sudo systemctl restart frigate.service`.                                                                                                                                                                                                                                                                                                                                                                              |
| Change the MQTT broker login in `node-red-tm.env`  | `bash traffic-monitor/script/tmsetup.sh -t node-red-tm`. A restart isn't enough; [Env file settings](https://docs.trafficmonitor.ai/v0.8.0/configuration/environment/#node-red-tmenv) explains why.                                                                                                                                                                                                                    |
| Rename a camera in Frigate                         | Choose **Save & Restart** in Frigate's config editor, then point the camera's entry at the new name on the [Cameras page](https://docs.trafficmonitor.ai/v0.8.0/use/cameras/#after-renaming-a-camera-in-frigate).                                                                                                                                                                                                      |
| Change Frigate's config in its UI                  | Choose **Save & Restart** in Frigate's config editor, or restart `frigate.service`.                                                                                                                                                                                                                                                                                                                                    |
| Plug a radar back in, or swap one on the same port | Restart Node-RED. The [Status page](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#the-radar-check)'s radar row offers **Restart Node-RED**; `sudo systemctl restart node-red-tm.service` does the same. Node-RED gets the radars that are plugged in when it starts.                                                                                                                                        |
| Add a radar the device wasn't installed with       | Rerun the installer for Node-RED, which switches the radar's serial port on in the flows: `bash traffic-monitor/script/tmsetup.sh -t node-red-tm`.                                                                                                                                                                                                                                                                     |
| Add or change an AI accelerator                    | Rerun the installer with `-t detectors -t frigate`, then update Frigate's detector settings. See [Add an accelerator later](https://docs.trafficmonitor.ai/v0.8.0/reference/tmsetup/#add-an-accelerator-later).                                                                                                                                                                                                        |
| See a page saying the control app isn't answering  | `sudo systemctl restart tm-control.service`, or restart it in Cockpit on port 9090. See [If the control app is down](https://docs.trafficmonitor.ai/v0.8.0/use/control-app/#if-the-control-app-is-down).                                                                                                                                                                                                               |
| Move the device to a new site                      | Choose **Deploy here** on the new place on the [Location page](https://docs.trafficmonitor.ai/v0.8.0/use/location/#move-or-turn-the-device), then adjust the zones as in [First-time setup](https://docs.trafficmonitor.ai/v0.8.0/setup-guide/#6-adjust-the-zones).                                                                                                                                                    |

## The device's card

`sudo tm-control card` prints the device's address, the name and password of its [hotspot](https://docs.trafficmonitor.ai/v0.8.0/use/wifi-hotspot/index.md), and its setup code while it's unclaimed. It needs `sudo` because the code is in a file only root can read, and the password in a file only root and the installing user's group can. `sudo tm-control card --json` prints the same values as JSON. If you lose the administrator's password, `sudo tm-control reset-admin` starts the accounts over; see [If the administrator's password is lost](https://docs.trafficmonitor.ai/v0.8.0/use/control-app/#if-the-administrators-password-is-lost).

## SSH on a device that came assembled

A device that came assembled, with a printed card, has SSH turned off. Once it's on, a key always works; whether the system password works too depends on how the card the device was prepared with was written. To use SSH with a key:

1. Open Cockpit at `http://<device>:9090` and log in with the system account on the card.
1. On the **Accounts** page, open your account and add your public key under **Authorized public SSH keys**.
1. On the **Services** page, start and enable **ssh.service**.

A device you installed yourself has SSH as you set it when you wrote the card.

## Return a device to as-installed

If you prepare devices for other people, `sudo tm-control seal` returns a tested device to the state the installer left it in, prints its card, and powers it down. [Prepare units for other people](https://docs.trafficmonitor.ai/v0.8.0/build-your-own-device-diy/prepare-units/index.md) has the bench commands that drive it and print the card:

```
sudo tm-control seal --name <the device's name>
```

This can't be undone

The seal removes every account, place, recording, picture, saved Wi-Fi network, and log on the device. Nothing it removes can be brought back. Run it only on a device you mean to hand to someone else as new.

The seal is for a device you tested yourself. A device that comes back from someone else was in their hands with full access: the seal removes their data, but it can't vouch for the software. Write a new card and install again before it goes to the next person.

**What it removes:** the control app's accounts, places, sharing choices, pictures, and history; Node-RED's database and its own files; Frigate's recordings, clips, snapshots, and database; update logs and restore points; saved Wi-Fi networks, except the hotspot, and the record of the phones that joined the hotspot; the system's logs; the installer's traces and the system account's SSH keys; and the first-boot settings the card was written with.

**What it puts back:** Frigate's and Node-RED's settings files, from the copies the installer keeps of them. A device installed before version 0.8.0 has no copies: run the installer once with `-f` first. It also makes a new setup code and, at the end, a new system password.

**What it keeps:** the hotspot's name and password, the ThingsBoard access token, the installer's choice to leave the clock battery uncharged, the detection models, the software, and an air quality sensor's entry that was turned on.

**What it refuses**, before it changes anything:

- a name that isn't the device's
- a device that looks used (a place with a location, sharing turned on, or events over more than seven days), unless you add `--used-unit` for a device used on purpose, such as a demonstration unit
- a running install or update
- a Frigate+ key or the Plate Recognizer add-on
- another login account it wasn't told about, an account other than the system account whose password works, or an account with an empty password
- a device joined to a Wi-Fi network, or a card written with one
- a device with no hotspot, or with no hotspot password stored

**How it ends:** it prints the device's card once, as one line of JSON, then stops at the question `Is the card on paper? Type printed and press Enter:` and waits there up to 15 minutes for you to type the word `printed`. Then it sets the system password printed on the card, removes the account given with `--bench-login` (the one you tested with) and every SSH key, turns SSH off, takes the hotspot down, and powers the device down. The device stays off, with its power light red, until you power it on again: it doesn't restart by itself. The new system password takes effect only in that last step. With any other answer, or none, it stops before the last step with no login changed, and you can run it again; it then makes a new setup code and a new system password.

## Where things are

The settings and data live under `/opt/traffic-monitor/`. [Back up the device](https://docs.trafficmonitor.ai/v0.8.0/use/backup/index.md) says which of them to copy and how to put them back.

| Path                                    | Contents                                                                                                                                                                                                                                                                                   |
| --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `node-red-tm/config/config.yml`         | Traffic Monitor settings. See [config.yml settings](https://docs.trafficmonitor.ai/v0.8.0/configuration/node-red-config/index.md).                                                                                                                                                         |
| `node-red-tm/node-red-tm.env`           | Radar ports, database path, MQTT broker. See [Env file settings](https://docs.trafficmonitor.ai/v0.8.0/configuration/environment/#node-red-tmenv).                                                                                                                                         |
| `node-red-tm/db/tmdb.sqlite`            | The database. `db/backup/` holds the copy saved before the most recent schema change. After the upgrade that rounded the stored coordinates, that copy still has the exact ones, so don't share it.                                                                                        |
| `frigate/config/config.yml`             | Frigate's settings, including zones and masks.                                                                                                                                                                                                                                             |
| `frigate/config/model_cache/`           | The models Frigate runs, such as a [Frigate+](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/#better-models) model's two files. The control app's [Detection page](https://docs.trafficmonitor.ai/v0.8.0/use/detection/index.md) uploads, downloads, and deletes them. |
| `frigate/frigate.env`                   | Frigate's environment, including the Frigate+ API key, which comes from the device's secrets. See [Env file settings](https://docs.trafficmonitor.ai/v0.8.0/configuration/environment/#frigateenv).                                                                                        |
| `frigate/storage/`                      | Frigate's snapshots and recordings.                                                                                                                                                                                                                                                        |
| `plate-recognizer/plate-recognizer.env` | Plate Recognizer settings, if the add-on is installed. Its token and license key come from the device's secrets, which you set on the [Device page](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#tokens-and-keys).                                                             |

The control app and the installer keep a few files elsewhere. Read them, but don't edit them.

| Path                                 | Contents                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| ------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `/var/lib/tm-control/state.sqlite`   | The control app's accounts, the acceptance of the operator agreement, and a log of account changes. Only the control app writes it.                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `/etc/traffic-monitor/manifest.json` | What the installer installed and found, which the control app reads                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `/etc/traffic-monitor/secrets/`      | Passwords and keys the installer generated on the device, including the hotspot's password, which administrators can show on the [Network page](https://docs.trafficmonitor.ai/v0.8.0/use/wifi-hotspot/#show-the-password), and the tokens and keys you enter on the [Device page](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#tokens-and-keys), the [Detection page](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#frigate-plus), and the [Sharing page](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/#set-the-access-token) |
| `/etc/traffic-monitor/setup-code`    | The setup code, until the device is claimed                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
