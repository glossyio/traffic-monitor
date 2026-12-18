# Prepare units for other people

When you build Traffic Monitors for other people, each unit goes through the same stages on your bench: a card, an install, a claim, the access token, a test, and a seal. One command runs each stage. A sealed unit is back to the state the installer left it in, with its own setup code and system password on a printed card that goes in its box. No copy of the card is kept.

## What you need

- This repository checked out at a release tag, with its dev tools installed: `python3 -m venv .venv && .venv/bin/pip install -r script/requirements-dev`.
- A bench network with a cable for each unit. The units join it by Ethernet: the seal refuses a unit that has joined a Wi-Fi network.
- A printer you control.
- For each unit, a card written by Raspberry Pi Imager, with a user name and password set (that account becomes the unit's system account) and nothing set for Wi-Fi.

Every command here runs from the repository's folder as `.venv/bin/python script/devpi/tmdev.py factory <stage>`. The examples use a unit named `tm-4f2a`.

## The stages

| Stage       | Command                                            | What it does                                                                             |
| ----------- | -------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| Card        | `factory card <boot partition> --ai <accelerator>` | Names the card's unit and adds the bench login, before its first boot                    |
| Install     | `factory install tm-4f2a`                          | Installs the release over the bench login                                                |
| Claim       | `factory claim tm-4f2a`                            | Claims the unit with a bench account                                                     |
| Token       | `factory token tm-4f2a`                            | Enters the access token for the data server                                              |
| Test        | `factory test tm-4f2a`                             | Runs the device checks, then one live pass with a real object                            |
| Air quality | by hand                                            | Only for a unit with the air quality sensor: see [Air quality units](#air-quality-units) |
| Seal        | `factory seal tm-4f2a`                             | Removes everything the bench added, prints the card, and powers the unit down            |

`factory status` lists your units and how far each one got. Every stage can be run again, and a command that refuses says why before it changes anything.

### Card

Write the card with Raspberry Pi Imager, mount its boot partition, and run `factory card` on it before the card ever starts a Pi. The command gives the unit its name, such as `tm-4f2a`, which its hotspot shares (`TM-4F2A`). It adds the bench login, a key-only account the other commands use and the seal removes, and lists the unit in the factory inventory on your computer. [The dev-Pi tools' README](https://github.com/glossyio/traffic-monitor/blob/main/script/devpi/README.md#units-for-other-people) lists its options.

Before you eject the card, check on the computer it is plugged into that the file `user-data` on its boot partition isn't empty. A card written through a network mount, such as sshfs, can end up with an empty `user-data` while the mount still shows the whole file. A unit that starts from that card has SSH off, and the install can't reach it.

### Install

Put the card in the unit, connect it to the bench network, and power it on. Once it answers, install:

```
.venv/bin/python script/devpi/tmdev.py factory install tm-4f2a
.venv/bin/python script/devpi/tmdev.py factory install tm-4f2a,tm-9k3p   # several units in one run
```

The command runs the installer for every unit named, from your checkout. It refuses a checkout with changes, a version that isn't a release, or a checkout that isn't at its release tag. Units of one run must share a Wi-Fi country, a system account name, the bench login, and its key; install units that differ in separate runs. Only one install runs at a time on your computer.

A unit counts as installed when the installer finishes without an error and the unit reports the checkout's version. A unit installed from a release offers later releases on its [Software update](https://docs.trafficmonitor.ai/v0.8.0/build-your-own-device-diy/update/index.md) page. Installing a unit again marks its earlier tests as not run, so it is tested again before it is sealed.

If the install fails, read the installer's output above the failure, fix the cause, and run the command again.

### Claim

```
.venv/bin/python script/devpi/tmdev.py factory claim tm-4f2a
```

The command claims the unit with a bench account named `bench`, whose password it makes. The password stays in the factory inventory until the unit is sealed, and the seal removes the account. The command refuses a unit that someone else has claimed.

### Token

```
.venv/bin/python script/devpi/tmdev.py factory token tm-4f2a
```

The command asks for the access token without showing it, or reads the first line of what you pipe to it, such as the output of a password manager. It never takes the token as an argument. The unit keeps the token, and sharing stays off until its owner turns it on during setup.

### Test

```
.venv/bin/python script/devpi/tmdev.py factory test tm-4f2a
```

First the command runs the device checks, including the ones that restart the services and the unit, which take about 40 minutes. A unit that fails a check gets no live pass: read the failures, fix them, and run the command again.

Then the live pass checks the whole path from the camera and the radar to the database. The command asks before it turns object detection on for the unit's camera. While detection is on, the unit tracks and counts what moves in front of it, so your bench ends up in its counts; the seal removes them.

Aim the unit along a room or a hallway with about eight metres clear in front of it. When the command says "Detection is on", start close in front of the unit and walk away from it through the middle of its view at an ordinary pace. Walk back and repeat until the pass ends. The pass needs the direction the unit's zones give, and walking away takes you from the near zone into the far one; walking across in front of the unit, or toward it, usually doesn't. An ordinary walk is enough for the radar.

The pass ends at the first event with a direction and a radar speed, or after five minutes. Either way, the command turns detection off again and checks that Frigate reports it off. If it can't confirm that, it says so in capitals and exits with status 3: open the unit's Cameras page and turn Frigate's detection off by hand.

`--checks-only` runs the device checks alone, and `--live-only` the live pass alone, so a failed pass can be tried again without the 40 minutes.

## Air quality units

For a unit with the air quality sensor, do these steps after the token and before the test. Everything under the bench login is removed with it, so the sensor's software belongs to the unit's system account.

1. Log in over the bench login, then become the system account (here `owner`):

   ```
   ssh -i ~/.ssh/tm_dev tmdev@tm-4f2a.local
   sudo -iu owner
   ```

1. Install the sensor's software as that account, following the [Air quality sensor](https://docs.trafficmonitor.ai/v0.8.0/add-ons/air-quality/#sensor-software) page, with `mqtt_broker_name` set to `localhost` and no broker login. Restart the unit when the setup script asks, before you go on.

1. Turn the sensor's entry on in `config.yml`, as that page's [Turn the sensor on](https://docs.trafficmonitor.ai/v0.8.0/add-ons/air-quality/#turn-the-sensor-on-in-the-traffic-monitor) section says.

1. If you know where the unit is going, set the site's location keys now, using the town's coordinates and not the address.

1. Run `factory test`. It records whether a reading arrived.

## The printed card

`factory seal` prints one card for the unit's box. It shows the unit's address, its Wi-Fi network and password, the setup code, the system account and its password, and four numbered lines that take the new owner from the plug to the setup page. Its foot shows the unit's device ID and version. A rehearsal unit's card says so.

The page comes from a template, [`insert-template.html`](https://github.com/glossyio/traffic-monitor/blob/main/script/devpi/insert-template.html). To change it, copy it to `~/.config/traffic-monitor/insert-template.html` and edit the copy, or name another file in `TM_FACTORY_INSERT`. The comment at its top lists the values it can show. The command refuses a template that doesn't show the Wi-Fi network and password, the setup code, and the system account and password, before the seal starts.

The command opens the page with your desktop's opener. A browser can keep the page's address, with the unit's name, in its history, so a private window is better: set `TM_FACTORY_OPEN="firefox --private-window"`, or name another program in `TM_FACTORY_OPEN`. A browser installed as a snap, as Firefox is on Ubuntu, can read only its own folder in memory, so for one the command writes the page there.

To run the commands over SSH from another computer, connect with `ssh -X` so the page opens on that computer's screen, and print from that window. With Firefox from a snap, first run `export XAUTHORITY=$HOME/.Xauthority` in that shell, or Firefox can't reach the screen.

Nobody keeps a copy of a card. The command writes the page to memory, opens it for you to print, and deletes it when you answer, whether or not it printed.

Don't paste a card into a document, and don't print it to a PDF. Either one is a copy that outlives the unit's box, and a document in a cloud service is a copy on someone else's computer.

Print on a printer you control, and make sure the print system doesn't keep a copy. On Linux, CUPS keeps each printed job's document for a day unless told otherwise. On the computer the page is printed from, add the line `PreserveJobFiles No` to `/etc/cups/cupsd.conf`, then run `sudo systemctl restart cups`.

If a page is lost or smeared before you answer, answer no. The unit stays on the bench, and the next run makes a new card.

## Seal

```
.venv/bin/python script/devpi/tmdev.py factory seal tm-4f2a
```

The command refuses a unit that hasn't passed its device checks and live pass on what is installed, or that has no access token, unless you add `--untested` or `--no-token`. It asks you to type the unit's name, then starts the unit's own seal and shows its progress. When the seal has made the unit's card, the command opens the page. Print it, check that you can read every line, close its window, and type `yes`. The unit then sets its new system password, removes the bench login and every SSH key, turns SSH off, and powers down. The command waits until the unit has stopped answering for 20 seconds, removes it from the factory inventory, and says to unplug it and put the card in its box once its power light turns red.

The unit waits 15 minutes for your answer. With any other answer, or none, nothing is finished: the unit stays on the bench with its bench login, and the next run makes a new card. If the unit's power light doesn't turn red, its last step failed: the card that printed is its card, and the journal for `tm-seal` says why.

Seal one unit at a time on each computer. Each run of the command first deletes every card page left on that computer, so a second run in another terminal deletes the first unit's page, even while it is printing.

### What the seal removes and keeps

The seal removes the accounts, places, recordings, pictures, logs, and saved Wi-Fi networks the bench added. It puts Frigate's and Node-RED's settings back as the installer wrote them, and makes a new setup code and system password. It keeps the software, the detection models, the hotspot's name and password, and the access token. [Return a device to as-installed](https://docs.trafficmonitor.ai/v0.8.0/use/system-admin/#return-a-device-to-as-installed) has the full lists and what the seal refuses.

### A detection model of your own

The seal puts Frigate's settings back from the copy the installer made, so a model chosen on the [Detection page](https://docs.trafficmonitor.ai/v0.8.0/use/detection/index.md) is kept only when that copy names it. Upload the model and choose **Use**, then install again with `--force-configs`, which rewrites the settings files as installed and takes the model into the copy:

```
.venv/bin/python script/devpi/tmdev.py factory install tm-4f2a --force-configs
```

It also puts Frigate's other settings back as installed. The unit must be tested again before the seal, and the model must suit the unit's AI accelerator: the seal checks that Frigate starts with it, and stops otherwise. A Frigate+ model chosen by its ID can't ship this way, because the seal refuses a unit with a Frigate+ key.

On an air quality unit, `--force-configs` also turns the sensor's entry in `config.yml` off again: turn it back on, as in [Air quality units](#air-quality-units), before you test the unit.

## The record

Each unit gets a record in the dev tools' run log, on your computer: when it was installed and from which version, claimed, given its token, the device checks' counts, the live pass and how long it took, and sealed. `factory status tm-4f2a` shows one unit's record, and `tmdev.py log` lists the sealed units with the rest of the log. The record holds no setup code, password, or token.

## A rehearsal

To try the flow on a unit that won't ship, add `--rehearsal` to `factory install` and `factory seal`. The install then runs from any checkout, and the seal accepts a version that isn't a release. The unit's card says "Rehearsal unit: not for shipping". Write a new card for a rehearsal unit before you use it for anything else.

## The card as JSON

On a unit that hasn't been sealed, `sudo tm-control card --json` prints its card's values as JSON, for checking them on the bench. A sealed unit has SSH turned off, so the command can't be run on it.

```
{
  "hostname": "tm-4f2a",
  "local_url": "http://tm-4f2a.local/",
  "hotspot": {"name": "TM-4F2A", "password": "ABCD-EFGH-JKLM", "url": "http://10.42.0.1/"},
  "claimed": false,
  "setup_code": "ABCD-EFGH"
}
```

`setup_code` is `null` once the unit is claimed. The command needs `sudo`, and it prints to the terminal only. Nothing stores or logs the card.
