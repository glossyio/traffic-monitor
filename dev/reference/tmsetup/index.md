# Installer options

`script/tmsetup.sh` in the repository installs and updates the Traffic Monitor. Run it from the device, or from another computer with `-H`. [Install the software](https://docs.trafficmonitor.ai/dev/software-installation/index.md) and [Update with the installer](https://docs.trafficmonitor.ai/dev/build-your-own-device-diy/update-with-the-installer/index.md) show the usual runs.

```
bash traffic-monitor/script/tmsetup.sh [flags]
```

## Flags

| Flag             | Meaning                                                                                                                                                                                                                                                                                                                                                     |
| ---------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `-h`             | Show the usage text and exit.                                                                                                                                                                                                                                                                                                                               |
| `-y`             | Answer yes to every prompt, including the reboot.                                                                                                                                                                                                                                                                                                           |
| `-v`             | Verbose output. Repeat for more.                                                                                                                                                                                                                                                                                                                            |
| `-f`             | Replace the user-editable settings files with fresh copies from the templates. See [What `-f` replaces](#what-f-replaces).                                                                                                                                                                                                                                  |
| `-t TAG`         | Run one component, plus anything that has to change with it. Repeat for several. See [Tags](#tags).                                                                                                                                                                                                                                                         |
| `-T`             | List the tags and exit.                                                                                                                                                                                                                                                                                                                                     |
| `-C NAME[,NAME]` | Turn on an optional component: `plate_recognizer` (see [Plate Recognizer](https://docs.trafficmonitor.ai/dev/add-ons/plate-recognizer/index.md)), or `mqtt_lan`, which creates an MQTT broker login when there isn't one (see [Connect from other devices](https://docs.trafficmonitor.ai/dev/data-and-payloads/integrations/#connect-from-other-devices)). |
| `-u`             | Also upgrade the operating system's packages (`apt full-upgrade`).                                                                                                                                                                                                                                                                                          |
| `-d PATH`        | Install folder. Default `/opt/traffic-monitor`. The docs assume the default.                                                                                                                                                                                                                                                                                |
| `-o USER`        | Owner of the installed files and processes. Default `tmadmin`, created by the installer.                                                                                                                                                                                                                                                                    |
| `-g GROUP`       | Group of the installed files. Default `tmadmin`.                                                                                                                                                                                                                                                                                                            |
| `-w CODE`        | The Wi-Fi country, a two-letter code such as `US` or `GB`. Without it, the installer asks when the device has none and the run includes the `wifi` tag; with `-y` or a remote run it keeps the device's country, or sets `US` when there is none. See [The Wi-Fi country](https://docs.trafficmonitor.ai/dev/use/wifi-hotspot/#the-wi-fi-country).          |
| `-x`             | Install from this folder even when it holds another version than the device runs. See [A folder at another version](#a-folder-at-another-version).                                                                                                                                                                                                          |
| `-z TIMEZONE`    | Time zone for the system and the dashboards, as a [tz database name](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones). There is no default: without it, the installer leaves the device's time zone as it is.                                                                                                                                  |
| `-L PATH`        | Where to write the installer's log.                                                                                                                                                                                                                                                                                                                         |
| `-a ARG`         | Pass an extra argument to the underlying Ansible run, without its leading hyphen.                                                                                                                                                                                                                                                                           |

Remote runs:

| Flag             | Meaning                                                                                                                                                                             |
| ---------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `-H HOST[,HOST]` | Install to these devices over SSH instead of the local machine. Separate several with commas. The computer you run it from needs Python 3.12 or later, for the installer's Ansible. |
| `-l USER`        | The SSH username on the devices.                                                                                                                                                    |
| `-k`             | Ask for the SSH password.                                                                                                                                                           |
| `-K`             | Ask for the password for administrator rights (sudo). Needed on Raspberry Pi OS unless you've set up passwordless sudo.                                                             |

## Tags

Each tag reruns one part of the install. Without `-t`, everything runs. The pod, the reverse proxy, and the control app that checks every login have to change together, so the `podman`, `frigate`, `node-red-tm`, `go2rtc`, `revproxy`, and `tm-control` tags each update all three.

A tag runs only from a folder at the version the device runs; see [A folder at another version](#a-folder-at-another-version).

| Tag                | What it does                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `base`             | Operating system packages, the owner account, and Cockpit. It runs with every `-t`.                                                                                                                                                                                                                                                                                                                                                                                      |
| `full_upgrade`     | The `apt full-upgrade`, when `-u` is given                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `wifi`             | The Wi-Fi country, the [hotspot](https://docs.trafficmonitor.ai/dev/use/wifi-hotspot/index.md) (its profile, its password file, the firewall that keeps phones on it from reaching other networks, and the DNS that sends every name on it to the device), and the timer that moves the radio between a saved network and the hotspot. It sets the hotspot's password to the one in the password file, and never restarts a hotspot that is up.                          |
| `go2rtc`           | The camera streaming service on the host, and the stream login Frigate uses to read it                                                                                                                                                                                                                                                                                                                                                                                   |
| `detectors`        | Detects the Coral or Hailo accelerator, installs its driver, and writes the boot configuration. See [Add an accelerator later](#add-an-accelerator-later).                                                                                                                                                                                                                                                                                                               |
| `podman`           | The container runtime and the pod                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `frigate`          | Frigate's container, settings, and the devices it needs                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `node-red-tm`      | Node-RED's container, flows, and settings. The flows it writes have the serial nodes of each radar port that isn't there switched off, so Node-RED opens no port for a radar the device doesn't have. Rerun it after adding a radar. A radar the device was installed with needs no rerun after it is unplugged and plugged back in: restart Node-RED. The exception is a radar that was unplugged while the installer or an update ran: rerun this tag once it is back. |
| `plate-recognizer` | The optional Plate Recognizer container                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `revproxy`         | The reverse proxy, with the home page built into its image                                                                                                                                                                                                                                                                                                                                                                                                               |
| `tm-control`       | The [control app](https://docs.trafficmonitor.ai/dev/use/control-app/index.md) and its service, the `tm-control` command, the record of what was installed that the control app reads, and the setup code while the device isn't claimed. It also updates Frigate's `config.yml` from earlier versions: the stream login and the settings for the device's login.                                                                                                        |

## One run at a time

Only one installer run can work on a device at a time. If you start a second run on the device while another is running, it prints "Another install or update is running on this device. Wait for it to finish, then run tmsetup.sh again." and exits before it asks whether to continue or installs anything (with `-f`, that is after the overwrite question). Runs started with `-H` don't take part in this: run them one at a time yourself.

## A folder at another version

The installer compares the commit of the folder it runs from with the commit the device records as installed. It stops before it installs anything from the folder when:

- a run with `-t` comes from a folder at any other commit, because a tag would leave the device running parts of two versions
- a run without `-t` comes from a folder that isn't at the installed commit or a later one, because it would put older code over a newer database

A run without `-t` from a later commit is an update, and goes ahead. So does a run the installer can't judge: a first install, a device whose record names no commit, or a folder git can't read.

When it stops, the installer prints both versions and what to do. For an older folder, that is two commands that bring the folder to the device's version, `git fetch origin` and `git merge --ff-only` with the installed commit. Run them, then run the same installer command again. For a tag from a newer folder, run the installer without `-t`.

The installer tells a later folder from an older one by git's history. A clone made with `--depth` doesn't hold that history, so a run from one stops even when it is newer, and the two commands refuse. They also refuse in a folder with commits of its own. Use a full clone, or `-x`.

`-x` installs from the folder anyway: use it to go back to an older version on purpose, or to move to another branch. `-y` doesn't answer for it. With `-H`, each device is compared by itself. With `-u`, a run on the device has upgraded the system's packages before the installer compares.

## The device's card

When a run on the device ends while the device is unclaimed, the installer shows its **card** on the terminal: the setup code, and the hotspot's name and password. The card goes only to the terminal, so the hotspot's password stays out of the installer's log; the setup code is still in it. A run from another computer with `-H` prints a reminder only. `sudo tm-control card` prints the card on the device at any time.

## What `-f` replaces

Every run replaces the container images, service units, Node-RED flows, and the reverse proxy configuration. These files are kept unless you pass `-f`:

- `/opt/traffic-monitor/node-red-tm/config/config.yml`
- `/opt/traffic-monitor/node-red-tm/node-red-tm.env`
- `/opt/traffic-monitor/frigate/config/config.yml`, which holds zones and masks drawn in Frigate
- `/opt/traffic-monitor/frigate/frigate.env`. Its Frigate+ key comes from the device's secrets.
- `/opt/traffic-monitor/plate-recognizer/plate-recognizer.env`, if Plate Recognizer is installed. Its token and license key come from the device's secrets.

With `-f`, each is replaced by a fresh copy from its template, and the old file stays next to it with a timestamp in its name so you can copy your settings back. The MQTT broker login carries into the fresh `node-red-tm.env` and `frigate.env`. The fresh `config.yml` has the upload off, so every [sharing](https://docs.trafficmonitor.ai/dev/use/sharing/#what-the-installers-f-does-to-sharing) choice is turned off and none is restored. A fresh Frigate config has detection off and the generic starting zones, so afterwards turn detection on and redo your zones and masks, as in [First-time setup](https://docs.trafficmonitor.ai/dev/setup-guide/index.md).

The fresh Frigate config keeps one thing from the old one: the `model:` section, if you chose a model, whether in Frigate's model picker, its configuration editor, or by hand (see [Better models](https://docs.trafficmonitor.ai/dev/configuration/frigate-config/#better-models)). It's kept even when Frigate can't load that model; see [If Frigate stops over a model](https://docs.trafficmonitor.ai/dev/configuration/frigate-config/#if-frigate-stops-over-a-model). The installer's own model section isn't kept, so the fresh copy gets the one for the accelerator the installer finds. A change you made inside the installer's section, such as another `labelmap` line, isn't kept either; copy it back from the old file. Comments inside a kept section are lost; its keys keep their order. If the old config isn't valid YAML, the fresh copy gets the installer's model section, and the installer says so.

No run, with or without `-f`, replaces the device's accounts, its setup code, or the passwords and keys in `/etc/traffic-monitor/secrets/`, including the ThingsBoard token, the Frigate+ API key, and the Plate Recognizer token and license key you entered. The installer writes those values into `node-red-tm.env`, `frigate.env`, and `plate-recognizer.env` on every run, so a fresh copy from `-f` has them too. The installer takes no secret value as an option: enter the ThingsBoard token on the [Sharing page](https://docs.trafficmonitor.ai/dev/use/sharing/#set-the-access-token), the Plate Recognizer values on the [Device page](https://docs.trafficmonitor.ai/dev/use/device-health/#tokens-and-keys), and the Frigate+ key on the [Detection page](https://docs.trafficmonitor.ai/dev/use/detection/#frigate-plus).

## Add an accelerator later

After you add or change a Coral or Hailo accelerator, rerun two tags and reboot when the installer asks:

```
bash traffic-monitor/script/tmsetup.sh -t detectors -t frigate
```

That installs the driver and gives Frigate's container the device. Frigate's own `config.yml` still names the old detector, because the installer writes its `detectors:` and `model:` sections only when it creates the file. Either edit those two sections by hand to match the [template](https://github.com/glossyio/traffic-monitor/blob/main/container/frigate/config/config.yml.j2), or add `-f` to the command above and then redo your Frigate settings, as [What `-f` replaces](#what-f-replaces) describes.

`-f` keeps a model you chose, such as a Frigate+ model, and that model may not suit the new accelerator. If it doesn't, Frigate can't use it and counts nothing, and the Status page reports the problem. Pick a model built for the new accelerator (see [Use a model](https://docs.trafficmonitor.ai/dev/configuration/frigate-config/#use-a-model)), or, to get the installer's model for it, delete the `model:` section in Frigate's configuration editor before you run the installer with `-f`.

## Reboots

The installer edits the boot configuration and installs kernel drivers, so it asks to reboot when needed. On the device, it prompts, and with `-y` it doesn't ask. Either way the reboot starts one minute later. Remote devices reboot by themselves. Services stay stopped until the reboot.
