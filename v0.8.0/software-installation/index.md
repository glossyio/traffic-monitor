# Install the software

The Traffic Monitor runs on a Raspberry Pi 5 with Raspberry Pi OS Lite (64-bit). One installer script sets up the operating system, detects the radars and the AI accelerator, builds the containers on the device, and reboots when it needs to.

## Prepare the card

1. Open [Raspberry Pi Imager](https://www.raspberrypi.com/documentation/computers/getting-started.html#install-using-imager) on your computer, with the microSD card in a card reader.
1. Choose **Raspberry Pi OS (other) > Raspberry Pi OS Lite (64-bit)**. The full desktop image works but installs software the Traffic Monitor doesn't use.
1. In [OS customization](https://www.raspberrypi.com/documentation/computers/getting-started.html#advanced-options), set a hostname, a username and password, your Wi-Fi network, and turn on SSH. The hostname becomes the device's address on your network: `http://<hostname>.local/`.
1. Write the card, put it in the Raspberry Pi, and power it on. The first boot takes a few minutes.

## Install on the device

The device needs an internet connection during the install. Afterwards it runs offline.

Connect over SSH with the username and hostname you chose:

```
ssh <username>@<hostname>.local
```

A clock battery that isn't the official one

The installer turns on charging for the Raspberry Pi 5's [clock battery](https://docs.trafficmonitor.ai/v0.8.0/build-your-own-device-diy/recommended-hardware/#clock-battery). If the device has a cell on its battery connector that isn't the official rechargeable battery, add `-C no_clock_battery_charging` to the installer command, as shown in the note below the command or under [Install from another computer](#install-from-another-computer).

Then run this line, as that user and without `sudo`:

```
curl -fsSL https://raw.githubusercontent.com/glossyio/traffic-monitor/main/script/install.sh | bash
```

It runs [a short script](https://github.com/glossyio/traffic-monitor/blob/main/script/install.sh) that checks for a 64-bit Raspberry Pi, installs git if it's missing, downloads the latest release to the `traffic-monitor` folder in your home folder, and starts the installer. If that folder is already there, it downloads nothing and shows the command that runs the installer again.

Add installer options, or run the steps by hand

[Installer options](https://docs.trafficmonitor.ai/v0.8.0/reference/tmsetup/index.md) go at the end of the line, after `bash -s --`. For example, to leave the clock battery uncharged:

```
curl -fsSL https://raw.githubusercontent.com/glossyio/traffic-monitor/main/script/install.sh | bash -s -- -C no_clock_battery_charging
```

To do the same by hand, download the repository and run the installer, with any options at the end of the last line:

```
sudo apt update && sudo apt install -y git
git clone https://github.com/glossyio/traffic-monitor
bash traffic-monitor/script/tmsetup.sh
```

The installer asks for your password when it needs administrator rights. If the device has no Wi-Fi country yet, it also asks for one, as a two-letter code such as `US` or `GB`, because the device's hotspot needs it; press Enter for `US`. A first install takes 30 minutes or more. Building Frigate's container image compiles ffmpeg on the device, which alone takes about 20 minutes with little output, so leave it running.

Near the end, the installer shows the device's card on the terminal: its **setup code**, which you need once to claim the device and create its administrator account, and the name and password of its hotspot. Keep them; the hotspot's password isn't in the installer's log, and `sudo tm-control card` prints the card again. [Control app and login](https://docs.trafficmonitor.ai/v0.8.0/use/control-app/#claim-the-device) says where else to find the setup code.

Then the installer asks to reboot. A first install always needs the reboot, with or without an AI accelerator, because it changes the Raspberry Pi's boot settings for the camera and any accelerator it found. The services start after the reboot. After it, open `http://<hostname>.local/`, claim the device with the setup code, and continue with [First-time setup](https://docs.trafficmonitor.ai/v0.8.0/setup-guide/index.md). A device that isn't on a network you can reach runs its own hotspot. Join it with the password from the card, and your phone's sign-in window opens the setup page. Once the device is claimed, an administrator can put it on a Wi-Fi network from the control app's Network page; see [Wi-Fi and the hotspot](https://docs.trafficmonitor.ai/v0.8.0/use/wifi-hotspot/index.md). The Wi-Fi network you set in Imager works too, and the Network page lists it as a saved network.

The installer's flags, such as a different install folder or time zone, are listed in [Installer options](https://docs.trafficmonitor.ai/v0.8.0/reference/tmsetup/index.md).

## Install from another computer

The same script can install or update one or more devices over SSH from a Linux or Mac computer. Each device needs Raspberry Pi OS, a network connection, and an address you can reach.

```
git clone https://github.com/glossyio/traffic-monitor
bash traffic-monitor/script/tmsetup.sh -H <address>[,<address>] -l <username> -k -K
```

| Flag | Meaning                                                                           |
| ---- | --------------------------------------------------------------------------------- |
| `-H` | The devices' hostnames or IP addresses, separated by commas                       |
| `-l` | The username you set when imaging the cards. It must be the same on every device. |
| `-k` | Ask for the SSH password                                                          |
| `-K` | Ask for the password for administrator rights. Raspberry Pi OS requires it.       |

Remote devices reboot by themselves when the install needs it. The installer prints a setup code for each device, labeled with the device's address. A remote run doesn't ask for a Wi-Fi country. It keeps the device's, or sets `US` when the device has none; add `-w <code>` to set another, as in [Installer options](https://docs.trafficmonitor.ai/v0.8.0/reference/tmsetup/index.md). The hotspot's password isn't printed, because it would end up in the installer's log. Run `sudo tm-control card` on each device to read it.

## Next steps

1. [Choose a site and mount](https://docs.trafficmonitor.ai/v0.8.0/deployment-and-mounting-guide/index.md) the device.
1. [First-time setup](https://docs.trafficmonitor.ai/v0.8.0/setup-guide/index.md): claim the device, set the clock, record the location and how it is mounted, turn on detection, adjust the zones, and check the first count.
