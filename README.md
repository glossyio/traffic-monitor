# Traffic Monitor

![GitHub Release](https://img.shields.io/github/v/release/glossyio/traffic-monitor)
![GitHub License](https://img.shields.io/github/license/glossyio/traffic-monitor)
<a href="https://trafficmonitor.zulipchat.com"><img alt="Chat on Zulip" src="https://img.shields.io/badge/chat-trafficmonitor.zulipchat.com-%236492FE?logo=zulip"></a>

[TrafficMonitor.ai](https://www.trafficmonitor.ai/), the Traffic Monitor, is open source smart city traffic monitoring software built with commodity hardware to capture holistic roadway usage. Utilizing edge machine learning object detection and Doppler radar, it counts pedestrians, bicycles, and cars and measures vehicle speeds.

![Traffic Monitor Roadway Graphic](static/img/tm-roadway-graphic.png)

## Highlights and capabilities
- 🧮 Reporting roadway utilization - counting cars 🚗, bicycles 🚲, pedestrians 🚶, and more! 🐕🐈🏍️🚜
- 🚨 Capturing roadway users' speeds - measuring speeds and direction, with a short-lived image and video of each event so you can check its work.
- 📷 Privacy-focused, local inferencing (no cloud required). Your data stays on the device, and it only sends what you specify.
- 📱 Set up from your phone - every device has its own Wi-Fi hotspot, one login for everything, a setup checklist, and software updates from the browser. No text editor needed to start counting!
- 🐘 Permanent, long-term deployment on roadways to monitor roadway usage.
- 🐜 Temporary, remote deployments utilizing the low-power footprint and batteries.
- 💡 Extensible with any Raspberry Pi-compatible sensors and components; e.g. an [Air Quality sensor](https://docs.trafficmonitor.ai/latest/add-ons/air-quality/) for gases (reducing, oxidizing, and ammonia), particulate matter (PM 1, 2.5, and 10), temperature, pressure, humidity, and light.

## Documentation 📚
Visit our official documentation at [docs.trafficmonitor.ai](https://docs.trafficmonitor.ai/) for an introduction, recommended hardware, deployment and mounting guide, setup guide, configuration, data payloads, and more.

## Build your own device (DIY) 🧑‍🔬
See the [Getting Started](https://docs.trafficmonitor.ai/latest/getting-started/) docs for the full walkthrough. Have a pre-built unit? The software is already on it, so skip to [Set it up](#set-it-up-).

### Hardware components
The Traffic Monitor is designed on the [Raspberry Pi 5](https://www.raspberrypi.com/products/raspberry-pi-5/) and a variety of commodity hardware to keep it accessible, low-cost, upgradable, and repairable. Start with a Pi, a camera, and an AI accelerator, then add a radar for accurate speeds. See the [Recommended Hardware](https://docs.trafficmonitor.ai/latest/build-your-own-device-diy/recommended-hardware/) docs for more information.

### Install the software
1. Install Raspberry Pi OS Lite (64-bit) with [RPi Imager](https://www.raspberrypi.com/documentation/computers/getting-started.html#install-using-imager). Set a hostname, username, and password, and turn on SSH while you're there.
2. Connect to your device via SSH, as that user, and run:

    ```bash
    curl -fsSL https://raw.githubusercontent.com/glossyio/traffic-monitor/main/script/install.sh | bash
    ```

3. Go make a coffee ☕ A first install takes 30 minutes or more, because it builds everything on the device.
4. Keep the **setup code** and hotspot password it shows at the end, and say yes to the reboot.

That line runs [a short script](script/install.sh) that downloads the latest release and starts the installer, which asks before it installs anything. Prefer to do it by hand, or install to several devices at once? See [Install the software](https://docs.trafficmonitor.ai/latest/software-installation/).

> [!WARNING]
> If your Raspberry Pi has a clock battery that isn't the official rechargeable one, end the line with `| bash -s -- -C no_clock_battery_charging` instead, because the installer turns on charging for it. See [Clock battery](https://docs.trafficmonitor.ai/latest/build-your-own-device-diy/recommended-hardware/#clock-battery).

## Set it up ✅
1. [Deploy and mount](https://docs.trafficmonitor.ai/latest/deployment-and-mounting-guide/) your TM.
2. Open `http://<hostname>.local/`, or join the device's own hotspot, and claim it with the setup code.
3. Follow the checklist on the home page: clock, location, mounting, detection, and zones. The [Setup Guide](https://docs.trafficmonitor.ai/latest/setup-guide/) walks through each one.
4. Start capturing roadway usage data!

## User Interfaces (UI) 🖥️
Everything starts at the home page, `http://<device>/`, where `<device>` is your device's IP address or its hostname followed by `.local`. One login opens every app your account can use. See [Home page and apps](https://docs.trafficmonitor.ai/latest/use/home-page/).

| Address | What it's for |
|---|---|
| `http://<device>/` | The home page: setup, status, cameras, location, sharing, Wi-Fi, software updates, and links to every app below |
| `http://<device>/dashboard/` | Your primary device dashboard. Use it to ensure the device is capturing events, see the latest events and summarized stats, and download your data. |
| `http://<device>/frigate/` | [Frigate](https://github.com/blakeblackshear/frigate), which does the object detection: live view, recent events, and zones |
| `http://<device>/ui/` | The legacy dashboard, still the one that shows air quality |
| `http://<device>/feeds/` | The [go2rtc](https://github.com/AlexxIT/go2rtc) camera streams, for viewing only. Use this if your cameras are giving errors in Frigate. Administrator only. |
| `http://<device>/nr/` | The [Node-RED](https://nodered.org/) flow editor, where the logic lives that connects events to speeds, creates event records, captures radar readings, and more. Primarily for developers. Administrator only. |
| `http://<device>:9090/` | [Cockpit](https://cockpit-project.org/) for system administration: services, logs, containers, and a terminal. Log in with your Raspberry Pi user account; the device's own login doesn't apply there. |

See [Network ports](https://docs.trafficmonitor.ai/latest/reference/network/) for the ports the device opens.

## Troubleshooting ⚠️
Start with the **Status** page. It checks the services, hardware, settings, network, and clock, and tells you what to do about anything that's wrong.

No events are being captured? Detection is off on a new device until you turn it on:
- On the **Cameras** page, open your camera's **Settings** and turn on **Frigate detection** and **Database capture**.
- In Frigate, check that the zones cover your roadway. An event has to pass through `zone_capture` to be counted.

Still stuck? See [Troubleshooting and FAQ](https://docs.trafficmonitor.ai/latest/help-and-faq/frequently-asked-questions/), or come ask in the [chat](https://trafficmonitor.zulipchat.com/). If you are having detection issues, review the [Frigate Camera Setup](https://docs.frigate.video/frigate/camera_setup) documentation.

## Screenshots
The Monitoring dashboard, at `http://<device>/dashboard/`: car speed statistics, counts by object for the day, the last 36 hours, and the last 10 days, and the latest events with their speeds.

![Monitoring dashboard with car speed statistics, counts by object type, and the latest events](docs/assets/images/tm-dash-2026-03-monitoring.png)

Dashboard sample, built in another tool from the granular backend data.

![Sample dashboard with counts by direction and car speeds over time](static/img/dashboard-sample-01.png)

Air quality sample, next to the car counts for the same day.

<img alt="Air quality charts for gases and particulate matter beside car counts" src="static/img/aq-dash1.png" width="300">

## Get involved 🩵
Code, docs, ideas, and deployment stories are all welcome!
- Say hello in the [Zulip chat](https://trafficmonitor.zulipchat.com/) or the [discussions](https://github.com/glossyio/traffic-monitor/discussions).
- Read [CONTRIBUTING.md](CONTRIBUTING.md) before you open a pull request.
- Found a security problem? Please report it privately; see [SECURITY.md](SECURITY.md).

Traffic Monitor is licensed under the [GNU General Public License v3.0](LICENSE). It is made possible by many open source projects, including [Frigate](https://github.com/blakeblackshear/frigate), [Node-RED](https://nodered.org/), and [go2rtc](https://github.com/AlexxIT/go2rtc).
