<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="static/img/readme/hero-still.svg">
    <img alt="Everyone counts. So count everyone. A Traffic Monitor on a post looks across three lanes and counts everyone who passes: 298 walking, 249 biking, 359 driving. www.trafficmonitor.ai, privacy-forward, open source roadway counter." src="static/img/readme/hero.svg" width="100%">
  </picture>
</p>

<h1 align="center">Traffic Monitor</h1>

<p align="center">
  The holistic roadway counter from <a href="https://www.trafficmonitor.ai/">TrafficMonitor.ai</a>.<br>
  A Raspberry Pi, a camera, a Doppler radar, and this open source software count everyone who goes by, and how fast.
</p>

<p align="center">
  <a href="https://www.roadwaybiome.com/shop/traffic-monitor-177"><img alt="Buy one built" src="static/img/readme/sign-buy.svg" height="54"></a>
  <a href="#build-your-own"><img alt="Build your own" src="static/img/readme/sign-build.svg" height="54"></a>
  <a href="https://docs.trafficmonitor.ai/"><img alt="Read the docs" src="static/img/readme/sign-docs.svg" height="54"></a>
</p>

<p align="center">
  <a href="https://github.com/glossyio/traffic-monitor/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/glossyio/traffic-monitor?color=005050"></a>
  <a href="LICENSE"><img alt="License: GPL-3.0" src="https://img.shields.io/github/license/glossyio/traffic-monitor?color=005050"></a>
  <a href="https://trafficmonitor.zulipchat.com"><img alt="Chat on Zulip" src="https://img.shields.io/badge/chat-Zulip-005050?logo=zulip"></a>
</p>

## Privacy by design

<p align="center">
  <img alt="A mock citation that says: You are counted, not tracked. This is not a ticket. What went by: bicycle. When: August 12, 12:00 pm. Which way: outbound. How fast: 12.4 mph. Name: not asked. Face: not matched. Plate: not read. Amount due: $0. Data processed locally. www.trafficmonitor.ai" src="static/img/readme/not-a-ticket.svg" width="720">
</p>

Our privacy-forward approach captures the what, when, which way, and how fast, not the who. Each passer-by becomes one row in a SQLite file on the device, and it stays there unless the owner shares it. By default, nothing in that row says who you are or follows you past the camera's view.

**The fine print.** The database holds no images or video, and plate and face recognition are off, unless the owner changes the settings. Short clips and snapshots, which can show faces and plates, are kept apart from the database for about an hour so the owner can check the counts. The owner makes the calls.

Learn more: [Data and privacy](https://docs.trafficmonitor.ai/latest/data-and-payloads/data-overview/) lists everything it keeps.

## Why you'll like it

We believe open data can help tell the story of a street. Traffic Monitor was built by data nerds, for data nerds and transportation advocates, to capture and share the holistic roadway experience.

![Two hands holding a Traffic Monitor, a charcoal case with TrafficMonitor.ai on the front and a window for the camera and radar](static/img/readme/in-hand.jpg)

- **Multiple sensors, one record.** The camera knows what went by, the radar knows how fast, and an optional air quality sensor knows what's in the air. It all lands in one database.
- **No cloud required.** Once it's installed, it runs without the internet as an edge computer, right there on the street. It has its own Wi-Fi hotspot, so you can set it up from your phone.
- **Your data is an event-level file.** Download it from your browser and open it in Python, R, or any SQLite tool. [Every column is documented](https://docs.trafficmonitor.ai/latest/data-and-payloads/events-payload/).
- **It's a glass box.** The code is GPL, and the logic is in Node-RED flows you can open and rewire.
- **Right-to-repair.** It's built from off-the-shelf parts in a [3D-printable case](https://github.com/greendormer/tm-enclosure-3d), with [public build instructions](https://docs.trafficmonitor.ai/latest/build-your-own-device-diy/assembly-instructions/). Fix it, upgrade it, or take it apart to see how it works.

## On real streets

![Two Traffic Monitors on a wooden post, one charcoal and one blue, above an LED sign with the day's counts: bike 161, car 152](static/img/readme/on-a-post.jpg)

Traffic Monitors are out on porches, posts, and rooftops, counting around the clock. Some have been up for well over a year.

<img align="right" width="36%" alt="Hands holding a Traffic Monitor on a rooftop, above a street with a green bike lane" src="static/img/readme/on-a-rooftop.jpg">

**See it live.** The [Traffic Map](https://map.roadwaybiome.com) shows real streets in Portland, Oregon: how many people walk, bike, and drive by, hour by hour, and how fast. It's early days, with a handful of sites so far. Want your street on it? [Say hello](https://trafficmonitor.zulipchat.com/).

**See what it can show.** Over **57 days** around a pop-up plaza in Portland, three Traffic Monitors logged more than **1.4 million detection events**. [The case study](https://www.roadwaybiome.com/future-green-plaza) shows what changed on the street while the plaza was there, and after it was gone.

Both are by [Roadway Biome](https://www.roadwaybiome.com/), a product of Green Dormer Solutions, LLC.

<br clear="right">

**Ask your own question.** When does a school parking lot fill up? The order in which cars cross the camera's zones has the answer:

![A chart titled: Nearly 300 cars turn into the lot each school day. Arrivals peak at drop-off, around 8 am, and departures peak at pick-up, around 2:30 pm. 294 vehicles a day turn into the lot, against 76 before school began.](static/img/readme/school-parking-lot.png)

## Build your own

![The parts for four Traffic Monitors laid out on a table, with their 3D-printed cases](docs/assets/images/Screenshot_20260217_143355.png)

Start with a Raspberry Pi 5, a camera, and an AI accelerator. Add the radar for accurate speeds. [The parts list](https://docs.trafficmonitor.ai/latest/build-your-own-device-diy/recommended-hardware/) has the details.

Then put Raspberry Pi OS Lite (64-bit) on the card and choose how to install the software:

<table>
<tr>
<td width="50%" valign="top">

<img alt="On the Raspberry Pi: one line in a terminal, connected to one Traffic Monitor" src="static/img/readme/install-on-the-pi.svg" width="100%">

**Best for your first unit.** Log in to the Raspberry Pi over SSH and run one line.

</td>
<td width="50%" valign="top">

<img alt="From your own computer: a laptop connected to several Traffic Monitors at once" src="static/img/readme/install-from-a-computer.svg" width="100%">

**Best for several units.** Stay on your Linux or Mac computer and install to one, or a whole batch, over SSH.

</td>
</tr>
</table>

**On the Raspberry Pi**, after logging in to SSH run this command:

```bash
curl -fsSL https://raw.githubusercontent.com/glossyio/traffic-monitor/main/script/install.sh | bash
```

It asks for your password at the start and again about a minute in.

**Remote install from your own computer**, with commas between the Pi addresses if you have several:

```bash
git clone https://github.com/glossyio/traffic-monitor
bash traffic-monitor/script/tmsetup.sh -H <pi_address1>,<pi_address2> -l <username> -k -K
```

Either way, it takes 20-30 minutes or more to run, so kick it off and go make a coffee ☕. When it's done, it shows a setup code. From there [finish the setup from your phone or computer](https://docs.trafficmonitor.ai/latest/setup-guide/). 

[Install the software](https://docs.trafficmonitor.ai/latest/software-installation/) explains both ways in detail.

## Under the hood

Want to learn more? Traffic Monitor brings together open source projects you may already know, and installs and updates them as one.

| Job | Built with | Code |
|---|---|---|
| See and follow each object | [Frigate](https://github.com/blakeblackshear/frigate), on a Hailo or Coral accelerator | [`container/frigate`](container/frigate) |
| Match objects to radar speeds | [Node-RED](https://nodered.org/) | [`container/node-red-tm`](container/node-red-tm) |
| Keep the data | [SQLite](https://sqlite.org/) | [`schema`](container/node-red-tm/schema) |
| Run setup, login, and updates | FastAPI and Vue | [`tm-control`](tm-control) |
| Install it all | Ansible and Podman | [`script`](script) |

## Pick your lane

However you'd like to get involved, there's a lane for you.

| You want to… | Go this way |
|---|---|
| **Buy one**, assembled or as a kit | [Roadway Biome shop](https://www.roadwaybiome.com/shop/traffic-monitor-177) |
| **Have a street studied** | [Talk to Roadway Biome](https://www.roadwaybiome.com/contact-us) |
| **Build one** | [Choose your path](https://docs.trafficmonitor.ai/latest/getting-started/) |
| **Ask, or show off your setup** | [Zulip chat](https://trafficmonitor.zulipchat.com/) |
| **Work on the code** | [CONTRIBUTING.md](CONTRIBUTING.md). No Raspberry Pi needed: part of it [runs on a laptop](docs/development/tm-control.md#run-it-on-a-laptop). |
| **Report a security problem** | Privately, please: [SECURITY.md](SECURITY.md) |

---

Traffic Monitor is free software under the [GNU GPL v3.0](LICENSE). Thank you to [Frigate](https://github.com/blakeblackshear/frigate), [Node-RED](https://nodered.org/), and [go2rtc](https://github.com/AlexxIT/go2rtc), which it's built on and isn't affiliated with.

<p align="center">Built with 💚 in PDX for the world.</p>

<p align="center"><strong>Be Counted.</strong></p>
