<!-- notice-version: 2026-12-16 -->
# Sharing with Traffic Monitor's server

This notice covers what your device sends to Traffic Monitor's server (tb.roadwaybiome.com), and what is done with it. The server is run by Green Dormer Solutions, LLC ("Green Dormer"), which sells products and services under the Roadway Biome brand. This notice doesn't cover a server you run yourself or any other server.

Sharing is off until you turn it on. Each choice below is separate, and you can turn each one off on this page at any time. The data on your device, and the dashboards on your device, stay yours whether you share or not.

## Share data

Your device sends its counts, speeds, and radar and air-quality readings. For each object it counted, it also sends how long the object stood still and how long it spent in each zone. Every five minutes it also sends whether each camera and radar was working, so that a quiet road can be told from a sensor that was off. It also sends the device's setup whenever it changes: which detection model is running (its fingerprint, type, and size, never its name), the software versions, and each camera's detection settings, including the shape of every mask and of every zone that is on, and the names you typed for those zones. It also sends each radar's model, hardware revision, firmware version, when it was made, and the settings it runs with, among them the angles used to correct its speeds. It doesn't send a radar's serial number. For each camera and radar, it also sends how the sensor is mounted, where you recorded it: which way it faces, how high it is above the road, how far it tilts down, how far away the middle of its view is, and the kind of mount (a tripod, a pole, or a window). For a radar it also sends how far it points across the road and the lanes you entered, and, for a radar or camera, whether the view takes in an intersection. It also sends the time zone you set for the place, also when no location is stored. It also sends its device ID, which tells its data from another device's. The device ID is worked out from the Raspberry Pi's serial number; the serial number itself isn't sent. With them goes the place's location, as much of it as you choose below. Read more at [docs.trafficmonitor.ai](https://docs.trafficmonitor.ai).

It doesn't send images, video, plate reads, where an object was in the camera's picture (the path it took and where its box was), your device's name on your network, the rest of your device's settings, your Wi-Fi details, or the descriptions you give places.

Green Dormer uses the data to run the service and to study traffic. It may also use it:

- to offer dashboards and reports beyond what your device shows, for people such as advocates and traffic engineers. Some may be free and some may be part of a paid account; Green Dormer intends to keep a free option.
- in advocacy for safer streets, where it may be combined with data from other devices in the same area.

What Green Dormer makes public from this data is meant to be aggregated, not one device's readings on their own. The public map is the exception, and it is a separate choice below.

How the data is used is governed by the [Roadway Biome Terms of Service](https://www.roadwaybiome.com/terms), which take precedence over this summary.

## The location the server receives

You choose one of three, and can change it on this page at any time.

**No location.** Your device sends its data without coordinates. The database on your device still stores each place's location rounded to about 1 km (0.6 mi).

**An approximate location.** Your device sends the location rounded to about 1 km (0.6 mi), as its database stores it, and an area of the size you chose that holds the device: a centre and a radius. The device can be anywhere in the area. A smaller area is closer than the rounded location; with the largest, the rounded location is left out. Green Dormer may use the area to place the device in its dashboards and reports and to run the service. It isn't published or given to anyone else.

**The exact location.** Your device also sends the exact coordinates of the place it is at. Green Dormer may use them to place the device accurately in its dashboards and reports (where your account has them), to work out which street block the device is on, and to run the service. Reports and advocacy may name that street block. The exact coordinates aren't published or given to anyone else.

"Anyone else" here doesn't include companies that store or process data for Green Dormer, only to do that work, or disclosures the law requires.

Choosing a coarser one stops your device sending the finer one. What was already received stays on the server and is handled under the Terms of Service; to ask for it to be deleted, see below.

## Show this device on the public map

Not offered yet.

## Turning sharing off

Turning off "Share data" stops every upload. What the server already has stays there. To ask for it to be deleted, contact Green Dormer at [info@roadwaybiome.com](mailto:info@roadwaybiome.com).

## Changes to this notice

If this notice changes, your device asks an administrator to read the new version. Sharing continues as you set it; anything new waits for your choice.
