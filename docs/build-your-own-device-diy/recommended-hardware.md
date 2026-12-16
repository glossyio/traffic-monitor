---
description: "The parts for a Traffic Monitor: Raspberry Pi 5, camera, AI accelerator, radar, enclosure, power, and the optional air quality sensor."
---

# Hardware

The core parts are the Raspberry Pi 5, a microSD card, a camera, and an AI accelerator. A radar adds accurate speeds, and an air quality sensor adds environmental readings. You can swap parts, but the docs and the default settings assume the parts below.

What each combination gives you:

1. **Camera and AI accelerator**: object detection and counts. The lowest cost.
2. **Add a radar** for speeds and the direction of travel. Without a radar, direction comes from the zones, and a speed only from a Frigate [speed zone](../configuration/frigate-config.md#speed-without-a-radar), which is rougher.
3. **Add an air quality sensor** for gases, particulate matter, temperature, pressure, humidity, and light.
4. **Add cameras** to watch more directions with the same accelerator. The software supports several cameras and up to four radars, paired in any pattern. See [Cameras](#cameras).

![Exploded view of the Traffic Monitor showing the enclosure, Raspberry Pi, camera, radar, and air quality sensor](../assets/images/tm-mark1-exploded-description-bg_grey-text_white.png)

## Parts list

We are not affiliated with the stores or companies linked here. These are parts contributors have used or tested; if you've tested others, post in the [discussions](https://github.com/glossyio/traffic-monitor/discussions).

* [ ] Computer: [Raspberry Pi 5](https://www.raspberrypi.com/products/raspberry-pi-5/), 4 GB or 8 GB
    * [ ] Power: the official [27 W USB-C power supply](https://www.pishop.us/product/raspberry-pi-27w-usb-c-power-supply-black-us/)
    * [ ] Cooling: the [Raspberry Pi active cooler](https://www.raspberrypi.com/products/active-cooler/)
    * [ ] Clock battery (optional): the official [Raspberry Pi RTC battery](https://www.raspberrypi.com/products/rtc-battery/)
* [ ] Storage: a microSD card of 32 GB or more, such as the [Raspberry Pi SD card](https://www.raspberrypi.com/products/sd-cards/) or the [SanDisk Extreme Pro](https://www.westerndigital.com/products/memory-cards/sandisk-extreme-pro-uhs-i-microsd?sku=SDSQXCD-128G-GN6MA)
* [ ] Camera: [Raspberry Pi Camera Module 3](https://www.raspberrypi.com/products/camera-module-3/), wide angle, plus a [Raspberry Pi 5 camera cable](https://www.raspberrypi.com/products/camera-cable/)
* [ ] AI accelerator: see [AI accelerator](#ai-accelerator)
* [ ] Radar (recommended): [OmniPreSense OPS243-A](https://omnipresense.com/product/ops243-doppler-radar-sensor/)
* [ ] Enclosure: see [Enclosure](#enclosure)
* [ ] Air quality sensor (optional): [Enviro+](https://www.pishop.us/product/enviro-for-raspberry-pi/) with the [PMS5003 particulate matter sensor](https://www.pishop.us/product/pms5003-particulate-matter-sensor-with-cable/) and a [male-to-female GPIO ribbon cable](https://www.pishop.us/product/male-to-female-gpio-ribbon-cable/)
* [ ] Screws: assorted M3 for the boards and enclosure, M2.5×10 mm for the Raspberry Pi

![All Traffic Monitor parts laid out on a table before assembly](../assets/images/Screenshot_20260217_143355.png)

## Computer

The [Raspberry Pi 5](https://www.raspberrypi.com/products/raspberry-pi-5/) with 4 GB of memory runs the standard setup. Choose 8 GB if you plan to add sensors or other applications. Add the [active cooler](https://www.raspberrypi.com/products/active-cooler/); it's inexpensive and prevents throttling on hot days.

!!! warning

    The Raspberry Pi 4 and earlier can't supply enough power over USB for the accelerator and the radar together, which causes resets and dropped readings. Some people have run object detection alone on older models.

### Storage

A good microSD card of 32 GB or more holds the system and the database. Both the [Raspberry Pi SD card](https://www.raspberrypi.com/products/sd-cards/?variant=sd-64gb) and the [SanDisk Extreme Pro](https://www.westerndigital.com/products/memory-cards/sandisk-extreme-pro-uhs-i-microsd?sku=SDSQXCD-128G-GN6MA) have been tested. An NVMe (M.2) drive is faster and more durable, and some M.2 HATs hold both a drive and a Coral accelerator.

### Power

The Raspberry Pi 5 needs a 27 W supply (5 V at 5 A). A weaker supply, such as an older Raspberry Pi adapter, causes resets and throttling. The device itself draws 6 to 14 W while detecting, and every part is powered from the Raspberry Pi.

* **Mains:** the official [27 W USB-C power supply](https://www.pishop.us/product/raspberry-pi-27w-usb-c-power-supply-black-us/).
* **Power over Ethernet:** a PoE HAT such as the [Waveshare PoE HAT (F)](https://www.waveshare.com/poe-hat-f.htm) or [Waveshare PoE M.2 HAT+](https://www.waveshare.com/PoE-M.2-HAT-Plus.htm), with a PoE+ source such as the [Raspberry Pi PoE+ injector](https://www.raspberrypi.com/products/poe-plus-injector/).
* **Battery for about a day:** a portable power station such as a [Jackery Explorer 300](https://www.jackery.com/products/jackery-explorer-300-v2-portable-power-station), with the official power supply plugged into it. A 300 Wh station lasts about a day.

??? note "Longer off-grid use: custom battery and solar"

    **Battery.** Use a 12 V or 24 V [LiFePO₄](https://en.wikipedia.org/wiki/Lithium_iron_phosphate_battery) battery and a [buck converter](https://en.wikipedia.org/wiki/Buck_converter) that steps it down to 5 V at 5 A. Size the battery from the device's draw of about 13 W: a 12 V, 10 Ah battery (120 Wh) lasts about 9 hours, and 24 hours needs 13 × 24 = 312 Wh, a 12 V battery of about 30 Ah.

    **Solar.** Add a [photovoltaic](https://en.wikipedia.org/wiki/Photovoltaics) panel and a [charge controller](https://en.wikipedia.org/wiki/Charge_controller) to the battery setup. Size the panel for the worst month:

    1. Look up your daily [solar potential](https://profilesolar.com/countries/US/). Portland, Oregon, gets about 7.15 kWh/day in summer and 1.42 kWh/day in winter per kW of panel.
    2. Multiply by the panel size. A 100 W panel in a Portland winter produces about 1.42 × 0.1 = 142 Wh per day.
    3. Allow for the controller. A PWM controller passes about 80%, so 142 × 0.8 = 113 Wh per day.
    4. Compare with the 312 Wh the device uses per day. A 100 W panel isn't enough; a Portland winter needs about 300 W of panel.

    Real output depends on panel angle, cloud, shade from trees, and snow. This setup is a prototype, not a tested product.

### Clock battery

A Raspberry Pi keeps no time while it's off. With the official [Raspberry Pi RTC battery](https://www.raspberrypi.com/products/rtc-battery/) on the Raspberry Pi 5's battery connector, the clock keeps running, so a device with no internet starts with the right time after a power cut. The battery is optional: without one, a device with no internet needs its time set on the [Date and time page](../use/device-health.md#the-date-and-time-page) after it has been off.

The battery is rechargeable, and the Raspberry Pi charges it only when its boot configuration sets a charging voltage. The installer sets 3.0 V, the value in [Raspberry Pi's documentation](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#real-time-clock-rtc), on every device, with or without a battery. Charging starts at the restart the installer asks for.

!!! warning "Fit only the official rechargeable battery"

    Raspberry Pi doesn't recommend a non-rechargeable lithium cell on this connector, and says not to use a lithium-ion cell. If your device has any cell other than the official battery, leave charging off. On a new device, add the option to the [install line](../software-installation.md):

    ```bash
    curl -fsSL https://raw.githubusercontent.com/glossyio/traffic-monitor/main/script/install.sh | bash -s -- -C no_clock_battery_charging
    ```

    On a device that's already installed, run the installer with the `detectors` tag, and restart when the installer asks:

    ```bash
    bash traffic-monitor/script/tmsetup.sh -t detectors -C no_clock_battery_charging
    ```

    The device remembers the choice through later installer runs and updates.

??? note "Check the charging, or turn it back on"

    `cat /sys/class/rtc/rtc0/charging_voltage` prints `3000000` while charging is on and `0` while it's off.

    To charge the battery again after leaving it off, remove the file that records the choice, rerun the tag, and restart when the installer asks:

    ```bash
    sudo rm /etc/traffic-monitor/no-clock-battery-charging
    bash traffic-monitor/script/tmsetup.sh -t detectors
    ```

## Cameras

The [Raspberry Pi Camera Module 3](https://www.raspberrypi.com/products/camera-module-3/) in its wide-angle version is the tested camera. It needs the [Raspberry Pi 5 camera cable](https://www.raspberrypi.com/products/camera-cable/), sold separately. The [Raspberry Pi Global Shutter camera](https://www.raspberrypi.com/products/raspberry-pi-global-shutter-camera/) has been tested too, for faster motion or a custom lens, with the same cable. It needs camera stream settings that match its sensor, because the defaults are for Camera Module 3. They're in `/var/lib/go2rtc/go2rtc.yaml`, which every update replaces, so redo them after updating.

The Raspberry Pi 5 has two camera connectors, so it can take two Raspberry Pi cameras. Network cameras also work; see [Frigate's camera recommendations](https://docs.frigate.video/frigate/hardware#cameras). Choose one that streams H.265 (HEVC), which the Raspberry Pi 5 decodes in hardware. H.264 works with software decoding but costs CPU, so keep to one or two such cameras.

## AI accelerator

An AI accelerator runs the object detection model at over 100 frames per second with a few milliseconds per inference, enough for several cameras. Without one, Frigate detects on the CPU, which is slower and misses more objects on a busy road, so an accelerator is recommended for any deployment with a camera.

1. **Recommended:** [Raspberry Pi AI HAT+](https://www.raspberrypi.com/products/ai-hat/) with the Hailo-8 or Hailo-8L.
2. **Older:** [Coral USB Accelerator](https://coral.ai/products/accelerator). It has become expensive and hard to find.
3. **Older:** [Coral M.2 Accelerator B+M key](https://coral.ai/products/m2-accelerator-bm/) (not the A+E key) on the [Raspberry Pi M.2 HAT+](https://www.raspberrypi.com/products/m2-hat-plus/).

Frigate's [supported detectors](https://docs.frigate.video/configuration/object_detectors) lists other options. The installer detects the Coral and Hailo accelerators and configures Frigate for whichever it finds.

## Radar

The [OmniPreSense OPS243-A](https://omnipresense.com/product/ops243-doppler-radar-sensor/) Doppler radar measures speed and direction up to about 100 m away and is certified with the same tests as law-enforcement speed radars. It connects over USB.

## Air quality sensor

The [Enviro+](https://www.pishop.us/product/enviro-for-raspberry-pi/) board with the [PMS5003 particulate matter sensor](https://www.pishop.us/product/pms5003-particulate-matter-sensor-with-cable/) measures gases, particulates, temperature, pressure, humidity, and light. It plugs into the Raspberry Pi's GPIO header through a [male-to-female ribbon cable](https://www.pishop.us/product/male-to-female-gpio-ribbon-cable/), which reaches the sensor's place in the enclosure. [Air quality sensor](../add-ons/air-quality.md) covers the software.

## Enclosure

* **Print it.** The 3D-printable enclosure is open source at [greendormer/tm-enclosure-3d](https://github.com/greendormer/tm-enclosure-3d), with a parts list.

    ![Printed enclosure with the front open, showing the camera and radar](../assets/images/Screenshot_20260217_135531.png)
    ![Three assembled Traffic Monitors in printed enclosures](../assets/images/Screenshot_20260217_135645.png)

* **Adapt a junction box.** A waterproof electrical box of about 9 × 7 × 4 inches, such as the [TICONN IP67 ABS enclosure](https://www.amazon.com/gp/product/B0B87X944Z), holds the parts, the camera, and the radar with some modification.
