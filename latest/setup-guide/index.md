# First-time setup

Do these steps once the device is powered on, and again whenever you move it. You need a computer or phone on the same network or on the device's own hotspot, and the device's setup code or administrator login. A device without a radar also needs an SSH client for step 4.

As installed, the camera and the first radar are turned on in the Traffic Monitor's settings, but Frigate's object detection is off. Nothing is counted until you turn it on in step 5.

After you claim the device, the administrator's [home page](https://docs.trafficmonitor.ai/v0.8.0/use/home-page/index.md) lists the steps below under **Set up this place**. Each row shows whether its step is done and, when it isn't, what to do and a link to the page where you do it. The list goes by itself once steps 2 and 4 to 7 are done, and you can hide it sooner. Each step below names its row and says what turns it done.

## 1. Claim the device

Open `http://<device>/`, where `<device>` is the hostname you set when imaging the card followed by `.local`, or the device's IP address. [Home page and apps](https://docs.trafficmonitor.ai/v0.8.0/use/home-page/index.md) explains each link and how to find the address.

A device at the roadside has no network to join. If its Wi-Fi isn't on a network it knows, it runs its own hotspot, named `TM-` and four characters. Join it with the password from the device's card; your phone's sign-in window then opens the setup page by itself, or you can open `http://10.42.0.1/`. [Wi-Fi and the hotspot](https://docs.trafficmonitor.ai/v0.8.0/use/wifi-hotspot/index.md) has the details, including what to do on an iPhone or an Android 17 phone.

A device you didn't give a Wi-Fi network when imaging the card is reached through its hotspot. Join it, finish setup below, and then put the device on the network it will use: as the administrator, open **Network**, choose **Refresh**, pick the network, and type its password. The device tests the network and switches to it after a five-minute countdown; [Put the unit on a Wi-Fi network](https://docs.trafficmonitor.ai/v0.8.0/use/wifi-hotspot/#put-the-unit-on-a-wi-fi-network) walks through it. A Wi-Fi network you set in Imager works too, and shows up on that page as a saved network.

A device that hasn't been claimed opens its setup page:

1. Choose **Start setup**, and read and accept the operator agreement.
1. Enter the setup code from the end of the installer's output, or from the card that came with a pre-built unit. `sudo tm-control card` on the device shows it again.
1. Create the administrator account with a username and password, and choose **Claim this device**.
1. Optionally, set a new system password for Cockpit and SSH.

[Control app and login](https://docs.trafficmonitor.ai/v0.8.0/use/control-app/index.md) explains each step, and how to add accounts for other people. If the device was claimed already, log in as the administrator.

## 2. Set the clock and the time zone

This is the **Clock** row. Every time the device records is stamped from its clock, so set it first. Open **Date and time** in the control app as the administrator. The page shows the device's clock beside your phone's or computer's. If they differ, choose **Set from this browser**, and check that the time zone is the one where the device stands. A unit at the roadside has no internet, so it keeps time from its own clock chip when it has a battery, and otherwise starts with a clock that is wrong after each power-off. The row is done when the clock is synchronized with a time source, or the unit's clock chip has kept the time. [The Date and time page](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#the-date-and-time-page) explains each button, and [The Clock check](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#the-clock-check) the sentences the row can show.

## 3. Mount the unit

The rest of the steps assume the unit is where it will count, because the location, the way it faces, and the zones all depend on where it stands. [Choose a site and mount](https://docs.trafficmonitor.ai/v0.8.0/deployment-and-mounting-guide/index.md) says how to choose the spot and fix the unit there. A trial on a table is fine to try the steps, but go through the location, Mounting, and zones steps again once the unit is in place.

## 4. Set the location and the sensors

This covers two rows, **Location** and **Mounting**.

**Location.** Each place the unit has stood is recorded as a place, with its own time zone, and the data the unit counts there is kept under it. Add the place where the unit stands now, and deploy there:

1. Open **Location** from the control app's menu, as the administrator.
1. Choose **Add a place**. Enter a description that only you see, paste the latitude and longitude from any maps app, and choose which way each sensor faces, as a compass point. Choose **Save**.
1. Open the new place in the list, choose **Deploy here**, check the review, and choose **Deploy**.

The review shows the place's time zone, which starts as the clock's. Change it there if the unit stands in another zone; [Set the place's time zone](https://docs.trafficmonitor.ai/v0.8.0/use/location/#set-the-places-time-zone) explains it. The row is done when the place in use has a time zone and, for the place the unit started with, a latitude and longitude. Recording a location is your choice: a place you add and deploy with no location also makes the row done, and a unit that stays in one place and never shares its data can count without one. A place that lacks only its time zone needs only that, which you pick on the Location page.

**Mounting.** To record the way the sensors face, and how the unit is mounted, choose **Mounting** on the place in use, and fill in the page. Set each sensor's heading on its dial, then its height above the road and its tilt or the distance to the centre of its view, and for a radar the angle into the road, or start from a usual mount. A radar needs its angle into the road so that it measures speeds right. The page records no roll, so level the camera from side to side when you mount it. The row is done when each camera and radar has its heading, and each radar its angle into the road. [Places and location](https://docs.trafficmonitor.ai/v0.8.0/use/location/index.md) explains each step, and how precisely the database stores the location.

Then check that the sensors in the Traffic Monitor's settings match the hardware. A device with the Pi camera and one radar needs no change. On a device without a radar, open **Cameras** in the control app, open the camera's **Settings**, and set **Radar** to **No radar**. The camera's other settings are there too, and [Cameras](https://docs.trafficmonitor.ai/v0.8.0/use/cameras/index.md) explains them. Turning off the radar itself takes a line in the settings file, so connect over SSH and open it:

```
sudo nano /opt/traffic-monitor/node-red-tm/config/config.yml
```

The camera and radar, as installed. A device without a radar needs `enabled: false` under `TM_RADAR_SERIAL_PORT_00`:

```
sensors:
    cameras:
        picam_h265:
            enabled: true
            camera_radar: TM_RADAR_SERIAL_PORT_00
    radars:
        TM_RADAR_SERIAL_PORT_00:
            enabled: true
```

Save with Ctrl+O and leave nano with Ctrl+X. The Traffic Monitor reads the file again as soon as you save it, so no restart is needed. A change that doesn't take effect usually means a YAML error, such as a wrong indent.

[config.yml settings](https://docs.trafficmonitor.ai/v0.8.0/configuration/node-red-config/index.md) describes every setting in this file, including the optional [ThingsBoard](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/integrations/index.md) upload.

## 5. Turn on detection

This is the **Detection** row. The row is done when Frigate's detection is on for each camera that is recorded.

1. Open **Cameras** from the home page, logged in as the administrator.
1. Choose **Settings** on the camera's row.
1. Turn on **Frigate detection**, and choose **Save**.

The switch takes effect when you save, without restarting Frigate; see [Change a camera's settings](https://docs.trafficmonitor.ai/v0.8.0/use/cameras/#change-a-cameras-settings). Frigate's live view then draws a box around anything that moves past the camera.

## 6. Adjust the zones

This is the **Zones** row. The row is done when you have adjusted the zones in Frigate after the place was set up, or have said they fit.

The Traffic Monitor looks for four zones with fixed names. A new device has all four drawn as a generic starting layout: `zone_capture` over the whole picture, `zone_far` over the top half, `zone_near` over the bottom half, and `zone_radar` in the middle. Drag their corners to fit your road.

1. In Frigate, go to **Settings > Camera configuration > Masks / Zones**.
1. Edit each zone in the table below, then save. Frigate restarts.

If the zones as they are already cover the street, open **Cameras** and choose **These zones fit** on the camera's line; [Whether a camera's zones fit](https://docs.trafficmonitor.ai/v0.8.0/use/cameras/#whether-a-cameras-zones-fit) says more.

| Zone           | Draw it over                                                                                                                                                                                                                                                                                                                                                                                        | Used for                                                                                                                                                                                                                                                                                                                    |
| -------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `zone_capture` | The whole roadway you want to count, including sidewalks that are clearly in view                                                                                                                                                                                                                                                                                                                   | Counting. An object is counted only if it passes through this zone.                                                                                                                                                                                                                                                         |
| `zone_near`    | The half of `zone_capture` closest to the device                                                                                                                                                                                                                                                                                                                                                    | Direction                                                                                                                                                                                                                                                                                                                   |
| `zone_far`     | The half of `zone_capture` farthest from the device                                                                                                                                                                                                                                                                                                                                                 | Direction. An object that enters `zone_near` and then `zone_far` is moving **outbound**, away from the device; the reverse is **inbound**.                                                                                                                                                                                  |
| `zone_radar`   | The part of the road the radar covers accurately, roughly a rectangle from curb to curb in the middle of the frame. Keep it on a device without a radar too: draw it where you can measure the road, and give it the lengths of its sides if Frigate is to estimate speeds; see [Speed without a radar](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/#speed-without-a-radar). | Speed statistics. Any object that enters a zone gets a speed from the radar, but the dashboards' speed statistics use only objects that passed through this zone. [Radar considerations](https://docs.trafficmonitor.ai/v0.8.0/deployment-and-mounting-guide/#radar-considerations) shows how to find the radar's coverage. |

The four zones drawn over a residential street

Installed before v0.8.0?

Those devices have four zones drawn for a sample street at a larger picture size, so they reach outside the picture. Draw them again as the table says.

Zones you draw for your own analysis, such as a stop-sign zone or a crosswalk, can have any other name. [Ideas and use cases](https://docs.trafficmonitor.ai/v0.8.0/help-and-faq/use-cases-and-scenarios/index.md) has examples. A zone's name is saved with every event that enters it and shared with the data, so name it for a direction or a lane, such as `zone_north` or `zone_lane_bus`, not for a street, an address, or a person; see [Zone names are saved with your data](https://docs.trafficmonitor.ai/v0.8.0/use/cameras/#zone-names-are-saved-with-your-data).

### At an intersection

Where the camera's view takes in a crossing, the radar can't tell one street from the other. A vehicle on the crossing street, or one that turns, can send readings that land on an event on the street you count. Draw the zones so that the radar's speeds belong to that street:

- Point the unit along one street, the one your zones count. Draw `zone_near`, `zone_far`, and `zone_radar` on that street, one after the other and all short of the crossing, where no cross traffic or turning vehicle passes.
- Keep `zone_capture` on that street too when speeds matter more to you than a count of the whole intersection.
- Give `zone_radar` the lengths of its sides, so that Frigate's own speed is recorded beside the radar's; see [Speed without a radar](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/#speed-without-a-radar). Where the two disagree widely, the radar's reading was probably another vehicle's.
- For turning counts, add a zone on each leg of the crossing, named for its compass direction: `zone_north`, `zone_south`, `zone_east`, and `zone_west`. The [Movements](https://docs.trafficmonitor.ai/v0.8.0/ui/movements/index.md) page counts vehicles by the zones they passed through.

Zones for a unit that looks along one street toward a crossing. The dashed leg zones are optional.

Then record that the camera's view takes in an intersection. Open **Location**, choose **Mounting** on the place in use, and tick **This view takes in an intersection** in the radar's section, or at the end of the camera's section on a unit with no radar; [At an intersection](https://docs.trafficmonitor.ai/v0.8.0/use/location/#at-an-intersection) says more. The tick is the `intersection` setting in the sensor's `deployment:` block, as in [How a sensor is mounted](https://docs.trafficmonitor.ai/v0.8.0/configuration/node-red-config/#how-a-sensor-is-mounted). On a camera with an enabled radar, a radar speed then goes only to an event that entered `zone_radar` and moved the way the radar saw. An event that never entered `zone_radar`, such as a vehicle seen only in a leg zone, gets no radar speed, and its `direction_source` is `zones_intersection`. Frigate's own speed still fills in where Frigate measured one, but Frigate measures a speed only in a zone whose side lengths you entered, usually `zone_radar`, so such an event usually has no speed at all. [Direction and speed](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/events-payload/#direction-and-speed) has the details.

## 7. Check the counts

This is the **First count** row. The row is done when every recorded camera has counted something at this place. Move something through the camera's view, or wait for traffic, and open **Dashboard** from the home page. It opens on [Monitoring](https://docs.trafficmonitor.ai/v0.8.0/ui/monitoring/index.md), which shows a count a few seconds after each object passes through `zone_capture`, and speed statistics for objects that also passed through `zone_radar`. Today's counts run from 04:00 to 04:00 local time.

No counts?

Work down the list:

1. **Frigate shows no boxes around moving objects.** Detection is off (step 5), or the camera is off: in the configuration editor, `cameras: picam_h265:` needs `enabled: true`. If the live view is black, open **Camera feeds** from the home page to check that the camera itself streams.
1. **Frigate detects objects, but the dashboard stays at zero.** The objects aren't passing through `zone_capture` (step 6), or the camera isn't recorded: on the control app's [Cameras page](https://docs.trafficmonitor.ai/v0.8.0/use/cameras/index.md), the camera needs **Frigate detection** and **Database capture** on, and Frigate's camera must have an entry, or the page shows it as new in Frigate. If your edits in the settings file don't take effect, check it for a YAML error.
1. **Counts but no speeds.** The radar must be `enabled: true` and named in the camera's `camera_radar`, and `zone_radar` must cover the road. The Status page's radar row says whether the radar is plugged in and read; see [The radar check](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#the-radar-check). A radar plugged in after Node-RED started needs a restart of Node-RED, which the row offers. A radar added after the software was installed needs `bash traffic-monitor/script/tmsetup.sh -t node-red-tm`.
1. **Still nothing.** Look at the logs in [System administration](https://docs.trafficmonitor.ai/v0.8.0/use/system-admin/index.md), then ask in the [chat](https://docs.trafficmonitor.ai/v0.8.0/help-and-faq/where-can-i-get-support/index.md).

## 8. Join Wi-Fi, share data, or show on the public map (optional)

The home page lists **Wi-Fi** and **Sharing** after the six steps. They are never to do: a unit that stays offline, or shares nothing, is working, and neither counts toward "done".

- **Wi-Fi:** to put the unit on a network, open **Network** as the administrator, choose **Refresh**, pick the network, and type its password; [Put the unit on a Wi-Fi network](https://docs.trafficmonitor.ai/v0.8.0/use/wifi-hotspot/#put-the-unit-on-a-wi-fi-network) walks through it.
- **Sharing:** the **Sharing** page chooses whether the unit uploads its data, how much of its location goes with it, and whether the place appears on the public map. Nothing is shared until you turn it on; [Share data](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/index.md) explains the choices.

## After you move the unit

Moving the unit to a new place starts the steps again. Add the new place on the **Location** page and deploy there, as in step 4. The list on the home page comes back, even if you hid it, and the rows that depend on the place, such as Zones and First count, read as to do again until you have set them for the new place. [Move or turn the device](https://docs.trafficmonitor.ai/v0.8.0/use/location/#move-or-turn-the-device) says what each kind of move changes.
