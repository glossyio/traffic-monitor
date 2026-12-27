---
description: Use the control app's Status, Device, and Date and time pages to see whether a Traffic Monitor works, restart what stopped, download diagnostics, reboot, and set the clock.
---

# Check and fix the device

Four pages in the [control app](control-app.md)'s menu tell you whether the device works and let the administrator fix the common problems from a phone, without SSH. A fifth, [Detection](detection.md), shows the object detection model and changes it:

* **Status** checks the services, apps, settings, hardware, network, and clock, and offers a fix for what's wrong.
* **Device** shows the device's facts and software versions, and has the diagnostics download, reboot, and shut down.
* **Date and time** compares the device's clock with your phone's or computer's and sets it.
* **Network** shows the device's names and addresses, and lets the administrator change the hotspot. See [The Network page](wifi-hotspot.md#the-network-page).

The [home page](home-page.md) shows the Status page's summary under the device's name, such as **Everything is working**. Tap it to open the Status page.

## The Status page

The page opens with one sentence about the whole device:

| Summary | Meaning |
|---|---|
| Everything is working | Every check passed, and every setup step is done. |
| No problems found. 4 steps left to set up. | Nothing is wrong, but some of the [setup steps](#setup-steps) aren't done. |
| Working, with 2 things to look at | Some checks have a warning, and none has a problem. |
| 2 problems need attention | At least one check has a problem. |
| Some checks couldn't run | Some checks couldn't get an answer, and none found a warning or a problem. |

When setup steps are left too, the sentence ends with how many: **Working, with 2 things to look at. 4 steps left to set up.** The mark beside the sentence is the worst one in the report, and an open circle when only setup steps are left.

Below it, each check shows a mark, its name, and one or two sentences about what it found and what to do. A tick means it passed, an open circle a setup step that isn't done yet, a triangle a warning, a cross a problem, and a question mark that the check couldn't run. A viewer is shown no link to a page only an administrator can open. The page checks again every 10 seconds while it's open. **Refresh** checks at once.

The checks come in groups:

| Group | What it checks |
|---|---|
| Services | Each Traffic Monitor service: running, stopped, starting, or running after restarts that followed failures. Frigate restarts itself when you save its config; that doesn't count as a failure. When it restarts itself again and again within minutes, as when its AI accelerator has failed, that does count, and the row says so. |
| Apps | Frigate answers, isn't in safe mode (with no cameras because of a config error), and gets frames from each camera. While Frigate starts or stops, the Frigate, Cameras, and Camera streams checks wait instead of showing a problem with a **Restart Frigate** button: a restart then would only start it over. The Frigate check shows a warning that says so. The other two show a question mark until Frigate answers, then a warning until they pass. Two minutes after Frigate started, a check that still isn't passing shows the problem. The Cameras check also says when Frigate reports frames from a camera whose stream it has stopped reading; see [When a camera's feed stops](#when-a-cameras-feed-stops). When Frigate stopped on an error, the Frigate check quotes it. When Frigate isn't answering because it keeps stopping itself, the check says so and points at the Hardware group and the diagnostics. Node-RED answers, loaded `config.yml` without errors, and has its database at the version this install expects. The camera streams run, and Frigate reads them. The MQTT broker requires its login while port 1883 is open to the network. The Sharing server check says how the server the device uploads to last answered; see [Check that the server gets the data](sharing.md#check-that-the-server-gets-the-data). The Setup history check says whether the device is recording the detection model and camera settings; see [The setup history checks](#the-setup-history-checks). The First count check says whether anything has been counted at this place; see [The setup steps](#setup-steps). |
| Configuration | Frigate and `config.yml` agree on the names that link them: each Frigate camera has an entry under `sensors.cameras` that is enabled (see [The camera checks](#the-camera-checks)), it has the zones `zone_capture`, `zone_near`, `zone_far`, and `zone_radar`, Frigate's detection is on for each camera that is recorded, no other zone has a name that looks like an address or a person's name, each radar under `sensors.radars` is named after one of the `TM_RADAR_SERIAL_PORT_` variables in `node-red-tm.env`, and each camera's radar is enabled. The Location check is a problem when a `deployment` value in `config.yml` is one Node-RED won't accept, such as a coordinate out of range or a heading that isn't a whole number from 0 to 359, and names the key. It warns when a sensor still has its own `lat` or `lon`, when a `bearing`, the old name for which way a sensor faces, is still in the file (Node-RED converts one of the eight compass points when it next starts, and any other value is yours to replace with `heading_deg`, as [If your file still says `bearing`](../configuration/node-red-config.md#if-your-file-still-says-bearing) explains), when the device's places haven't been set up since an update, which the control app does by itself once Node-RED answers, and when `survey_id` names a place the device doesn't have, and links to the [Location page](location.md). It is a setup step to do while the place in use is the first one the unit made and has no latitude and longitude, or has no time zone. The Mounting check reads each sensor's heading and each radar's angle into the road, and links to the [Mounting page](location.md#record-how-the-unit-is-mounted). In safe mode Frigate has no cameras, so the checks that read them, here and in the Apps group, report that they couldn't run and point at the Frigate check. It also checks the ThingsBoard upload: its settings, and that a token is set when the upload is on. The Sharing check says what the device shares, in one of five sentences ("Not sharing.", "Sharing data, with no location.", "Sharing data, with an approximate location.", "Sharing data and the exact location.", or, when the device [shares by file](sharing.md#share-by-file), "Sharing by file. Nothing is uploaded."), adds "The public map is on." when it is, and warns when the [Sharing page](sharing.md) needs a look, as it does when the notice has changed since sharing by file was chosen. The Frigate+ check says whether a Frigate+ key and a Frigate+ model are set together, and whether Frigate can use the model; see [The Frigate+ check](../configuration/frigate-config.md#the-frigate-check). The Model and profile names check warns when the running model's title, a local model's file name, or Frigate's active profile has a name that looks like an address or a person's name, because all three are saved in the database; see [The setup history checks](#the-setup-history-checks). See [config.yml settings](../configuration/node-red-config.md) and [First-time setup](../setup-guide.md). |
| Hardware | Each AI accelerator, from plugged in to passed to Frigate and listed in its config, or a warning when there's none and Frigate detects on the CPU. Whether detection works is Frigate's to report: when its detector keeps failing, Frigate restarts itself, and the Services and Apps rows say so. The video decoder Frigate uses for the camera. While Frigate starts or stops, the decoder check shows a warning that says so, and an accelerator's check shows a question mark until Frigate answers. Each radar, from plugged in to read by Node-RED. |
| Network | The device's [Wi-Fi](wifi-hotspot.md), in four checks. An offline device is normal, so none of them is a problem for lack of internet. See [The Network group](#the-network-group). |
| Device | Free storage (a warning under 2 GB, a problem under 512 MB), free memory (a warning under 200 MB), the processor's temperature (a warning from 80 °C, a problem from 85 °C), and the power supply: whether the Pi ran short of power or slowed itself down since it started. |
| Date and time | Whether the clock was ever set, and whether it keeps time, from the internet or from the unit's own clock chip. See [The Clock check](#the-clock-check). |
| Software update | Whether an update is running or was cut off while it switched. **No update is running** passes. While one runs, the row passes and says that apps can be slow and that the device stops answering for a few minutes when it switches. A cut-off update is a problem, with a link to the **Software update** page, where **Finish the update** carries it on; see [If an update stops](../build-your-own-device-diy/update.md#if-an-update-stops). |

### Setup steps

Six checks are also steps of setting up a unit. A step that nobody has done yet reads **To do**, with an open circle, instead of a warning, because nothing is broken: the unit hasn't been set up. The top sentence counts the ones left, and each one's row sits in the group of its check: Clock under Date and time, First count under Apps, and the other four under Configuration.

| Step | It is done when | What to do |
|---|---|---|
| **Clock** | The clock is synchronized, or the unit's clock chip has kept the time. See [The Clock check](#the-clock-check). | Set the date and time, or join Wi-Fi. |
| **Location** | The place in use has a time zone and, when it is the place the unit started with, a latitude and longitude. A place you added and deployed with no location is done: leaving it out is your choice. | On the [Location page](location.md), add the place where the unit is, with its time zone, and deploy there. If the place lacks only its time zone, pick it there. |
| **Mounting** | Each camera and radar has its heading, and each radar its angle into the road. | Set them on the [Mounting page](location.md#record-how-the-unit-is-mounted). |
| **Detection** | Frigate's detection is on for each camera that is recorded. | Turn it on for the camera on the [Cameras page](cameras.md#change-a-cameras-settings). |
| **Zones** | Each recorded camera's zones were adjusted after the place was set up, or an administrator said they fit. | Adjust the zones in Frigate, or choose **These zones fit** on the [Cameras page](cameras.md#the-cameras-page). |
| **First count** | Every recorded camera has counted something at this place. | Move something through the view and open the [Dashboard](../ui/monitoring.md). If nothing arrives, check in Frigate that `zone_capture` covers the area to count. |

**Wi-Fi** and **Sharing** are two more steps, which are optional. They are listed after the six, and are never to do: a unit that stays offline, or doesn't share, is working.

The administrator's [home page](home-page.md#set-up-this-place) lists the same steps under **Set up this place**, and **Hide** there hides the list. While it is hidden and still has work to show, the Status page tells the administrator so, below the summary sentence and the line with **Refresh**: **The setup steps are hidden on Home.** Its **Show the setup steps on Home** button shows them again and goes to the home page. Hiding changes nothing on this page: the steps still count in the top sentence, and each row stays in its group.

The Clock and Detection steps are to do only until the place has counted for the first time. After that, the same finding is a warning, because something that worked has stopped: detection turned off for a camera that counted here before, or a clock that has lost the time. Putting another place in use, or moving the unit, starts new deployments, which haven't counted yet, so those two read as to do again until they have. The other four steps don't depend on it: Location and Mounting are to do until the values are set, First count until each recorded camera has counted at the place, and Zones until the zones change or you say they fit.

### The Clock check

The unit's clock chip, which a Raspberry Pi 5 keeps running from a clock battery while the unit is off, is how the check tells a unit whose clock is right from one whose clock has stopped. The check passes when the clock is synchronized with a time source, and also when no time source is reachable but the chip reads 2026 or later and is within an hour of the clock. A clock set by hand on a device whose chip can't be read passes when internet time is off.

Each sentence that passes ends with the device's time zone, as the first one below does, so a wrong zone is seen. Each one that is to do or a warning ends with **Set the date and time, or join Wi-Fi.**

| What it says | Result |
|---|---|
| **Synchronized. Time zone Europe/Berlin.** | Passed. |
| **No time source is reachable. The unit's clock has kept the time since it was last set.** | Passed. The unit is offline, and its battery kept the time. |
| **The time service is off. The unit's clock has kept the time since it was last set.** | Passed. Internet time is turned off, and the chip has the time. |
| **Set by hand.** | Passed. Internet time is turned off, and the device has no clock chip it can read. |
| **The clock stopped while the unit was off, so it is behind by as long as the unit was off.** | To do, or a warning once the unit has counted. The chip reads a date before 2026, as it does when it had no battery power while the unit was off. |
| **The clock and the unit's clock chip disagree.** | To do, or a warning once the unit has counted. |
| **No time source is reachable, so the clock runs on its own.** | To do, or a warning once the unit has counted. This is the reading when the chip can't be read. |
| **The clock is wrong; set it on the Date and time page.** | A problem: the date is before 2026. |

### The Network group

| Check | What it says |
|---|---|
| Hotspot | **On as `TM-4F2A`, at `http://10.42.0.1/`** while the hotspot is up. **Standing by** while the device is on a saved network; the hotspot starts when that network is out of reach. **Off by choice** when the hotspot is turned off. A problem when the hotspot isn't set up (rerun the installer with `-t wifi`), the Wi-Fi radio is switched off, the hotspot should be on and isn't (**Restart the hotspot**), the hotspot has no password (**Set a password** opens the [Network page](wifi-hotspot.md#change-the-password); see also [A hotspot you set up by hand](wifi-hotspot.md#a-hotspot-you-set-up-by-hand)), a USB Wi-Fi adapter has taken the built-in radio's place, or the hotspot's firewall isn't loaded. A warning when the hotspot isn't secured with WPA2. |
| Wi-Fi network | The network the device is on and its signal, or that it has no saved network, or that none of the saved networks is in reach. The [Network page](wifi-hotspot.md#saved-networks) lists the saved networks and lets an administrator join a network, reorder them, and forget them. |
| Internet | **Reachable**, or **Not reachable. That's normal for an offline unit.** It also says when the network needs a sign-in page, so the device has no internet. It is never a warning or a problem. |
| Wi-Fi country | The country, or a warning that none is set. Rerun the installer with `-t wifi` and it asks; see [The Wi-Fi country](wifi-hotspot.md#the-wi-fi-country). |

A check that can't read the Wi-Fi state shows a question mark.

### Fix a problem

A check that isn't passing offers one of these:

* **A Restart button**, such as **Restart Frigate**, for a service that stopped or keeps failing. The Hotspot check's **Restart the hotspot** has the device look at its Wi-Fi radio and start the hotspot if it should be on. The device asks first and says what you'll notice, for example that traffic isn't counted while Frigate restarts. A note under the button says when the restart is under way.
* **Re-scan hardware**, at the end of the Hardware group while one of its checks isn't passing. It runs every check again at once, so you don't wait for the next check after you plug a device back in or follow the check's advice.
* **A link** to the page that fixes it, such as **Set the date and time**, **Diagnostics** on the Device page, or **Set the token** or **Check the token** for the ThingsBoard upload, which open the token's section of the [Sharing page](sharing.md#set-the-access-token), or **Review sharing**, which opens the same page, or **Set the key** and **Choose a model** for Frigate+, which open the API key panel and the **Use a model by its ID** panel in the Frigate+ section of the [Detection page](detection.md#frigate-plus), or **Open the Location page** for the Location check, or **Open the Cameras page** (see [Cameras](cameras.md)) for the camera, zone, and radar-pairing checks.
* **A sentence** with the next step, such as rerunning the installer for Node-RED (`tmsetup.sh -t node-red-tm`; see [Installer options](../reference/tmsetup.md)).

### The camera checks

The **Cameras in config.yml** check compares Frigate's cameras with the entries under `sensors.cameras` in `config.yml`. An entry points at the Frigate camera named by its `frigate_camera` setting, or, when it has none, at the camera with the same name as the entry. The control app's [Cameras page](cameras.md) keeps the two in step; each problem below links to it, and the page marks the camera each one is about.

| Result | Meaning |
|---|---|
| Problem | A camera that is on in Frigate, with Frigate's detection on, has no entry pointing at it, so its events aren't recorded. Or two entries point at the same Frigate camera, and only the first is used. |
| Warning | An entry is enabled, but Frigate doesn't have that camera, or has it turned off. Or a camera's events are dropped: its **Database capture** is off while Frigate detects objects on it. That is fine if you turned it off on purpose. |
| Passed | Every camera that is on in Frigate has an entry. A camera with detection on is recorded when its **Database capture** is on; one with both off detects nothing and drops nothing. A camera with no entry passes when its Frigate detection is off. The **Detection** check, below, says when detection is off. |
| Couldn't run | Frigate isn't answering or is in safe mode, so it has no cameras to compare, or `config.yml` can't be read. |

The check names an entry by its name in `config.yml` and, when that differs, Frigate's name for the camera in brackets.

The **Detection** check looks at the same pairs, a camera that has **Database capture** on and is on in Frigate:

| Result | Meaning |
|---|---|
| To do | Frigate's detection is off for a camera that hasn't counted at this place yet, so nothing is counted yet. It is also to do when no camera has both Frigate detection and **Database capture** on. Turn **Frigate detection** on in the camera's settings on the [Cameras page](cameras.md#change-a-cameras-settings). |
| Warning | Detection is off for a camera that counted here before, so counting has stopped. Turn it back on. When some cameras are new and others have counted, the row says both, and is a warning. |
| Passed | Detection is on for each recorded camera. |
| Couldn't run | Frigate isn't answering or is in safe mode, or `config.yml` can't be read. |

The **First count** check, in the Apps group, says whether each recorded camera has counted something that entered `zone_capture` at this place, the test the Dashboard's counts use. It reads **Waiting for detection.** while detection is off, and otherwise names the cameras that haven't counted yet. It passes once every recorded camera has. Its link, **Open the Dashboard**, shows the counts. It couldn't run when Node-RED doesn't answer, or runs flows from before this check.

The **Zones** check looks at the same pairs: it warns when a camera that is on in Frigate and enabled in `config.yml` lacks one of the zones the flows expect, or has one turned off in Frigate (in its configuration or from its live view), because an object never enters a zone that is off. Zones are drawn in Frigate, so when one camera has the problem, its link, **Edit its zones in Frigate**, opens Frigate's masks and zones settings at that camera; with several, it opens the Cameras page, which links each one. When the four zones are all there, the check is a setup step: it is to do for a recorded camera whose zones are still as they were when the place was set up, and passes once you change a zone in Frigate, or choose **These zones fit** on the Cameras page. The control app remembers each camera's four zones, and nothing else about them, to tell. A camera that has already counted when the device first looks at its zones, as on a unit that ran an earlier version, passes the step, and its Cameras line reads "Zones: confirmed as fitting this place." A move to another place makes the note due again. The **Zone names** check warns when one of those cameras has a zone that is on and whose name looks like an address or a person's name, because the name is saved with every event that enters the zone. It counts the names and doesn't show them, because the [diagnostics file](#download-diagnostics) includes the checks; the Cameras page shows which, and [Zone names are saved with your data](cameras.md#zone-names-are-saved-with-your-data) says what it looks for. The **Radar names** check warns when a camera is paired with a radar that is missing from `sensors.radars` or turned off. The camera is still recorded, but it gets no speed or direction from a radar. A radar named differently from the `node-red-tm.env` variables is a problem, and has no link, because you fix that name in `config.yml`.

### When a camera's feed stops

Frigate can stop reading a camera's stream and not start again by itself. This has been seen after the clock moved ahead by several minutes, as it does when a device that was off for a while gets its time from the internet. Frigate then keeps reporting the last frame rate it measured, and nothing is counted for that camera. The **Cameras** check is a problem while this lasts.

The device looks for this every 30 seconds. When a camera has been in that state for 2 minutes, the device restarts Frigate, and traffic is counted again about a minute later. Every camera stops for that restart. Right after the restart, the **Cameras** check may say that the device just restarted Frigate and that this should clear within a minute. For the next 24 hours it says that the device restarted Frigate, and how long ago.

The device doesn't keep restarting Frigate. After a restart it waits until it has seen a camera work before it would restart Frigate again, and it restarts Frigate at most 3 times in 24 hours. When a restart didn't help, or it has reached that limit, the **Cameras** check says so and links to the diagnostics. The **Camera streams** check still offers **Restart Frigate**.

Three cases aren't covered:

* A camera that Frigate reads from the camera's own address, not through the device's camera streams. Its **Cameras** check works as before.
* A camera whose stream someone is watching on the [Camera feeds](home-page.md) page. The device sees the stream being read, and waits until they leave.
* Two cameras that read the same stream. While one of them works, the other one's stream is being read too, so the device sees nothing wrong.

The control app can't restart itself. If it stops, see [If the control app is down](control-app.md#if-the-control-app-is-down).

### The radar check

The Hardware group has a row for each radar that is plugged in or turned on in `config.yml`. The device counts without a radar: when one is unplugged or fails, the camera keeps counting, and no radar speed is recorded until the radar is back.

| Result | Meaning and what to do |
|---|---|
| Passed: open in Node-RED | Node-RED reads the radar. The row gives the time since its last reading. |
| Problem: its radar is not plugged in | `config.yml` turns on a radar whose port isn't there: its cable is out, or the radar has failed. Plug it in, or turn the radar off in `config.yml`. |
| Problem: it wasn't there when Node-RED last started | Node-RED gets the radars that are plugged in when it starts. Choose **Restart Node-RED**; counting stops for about a minute. Restarting the device does the same. |
| Problem: Node-RED hasn't opened the port | Choose **Restart Node-RED**. If that doesn't help, unplug the radar and plug it back in. |
| Warning | The radar is plugged in but not turned on in `config.yml`, or no line in `node-red-tm.env` names its port. The row says which. |
| Couldn't run | Something the check reads couldn't be read. The row says what; choose **Restart Node-RED** when it offers it. |

Each time Node-RED starts, it logs a line like `serial port /dev/ttyACM1 error: … cannot open` for each radar port with nothing plugged in, and a second one when `config.yml` turns that radar on. That is expected.

### The reference pictures check

At a place where you turned on [pictures the device takes on its own](location.md#pictures-the-device-takes-on-its-own), the **Reference pictures** check, in the Apps group, says whether the device can keep taking them. It reads the place in use only, and links to the Location page.

| Result | Meaning and what to do |
|---|---|
| Passed: no place keeps reference pictures | The place in use doesn't have the choice on. |
| Passed: reference pictures are kept at the place in use | Nothing is wrong. The line says how many pictures the device stores. |
| Warning: the device has stopped taking reference pictures | It stores 200, the most it takes on its own, or less than 500 MB is free on its card, and the line says which. Nothing is deleted. Delete pictures you don't need on the [Location page](location.md#the-limit), or free space on the card. |
| Warning: the device stopped trying for a picture of a camera | The camera gave no picture for a day. The line names the camera as `config.yml` does. Check the camera on this page, then change something at that camera or take a picture yourself. The warning goes after you keep a picture of that camera on the device, and when you turn the camera's entry off or remove it. A camera that starts sending again doesn't clear it. |

### The setup history checks

The device records the detection model, its software versions, and each camera's settings, so a count can be tied to the setup that made it; see [Setup history](../data-and-payloads/setup-history.md). Two checks watch it.

The **Setup history** check, in the Apps group:

| Result | Meaning and what to do |
|---|---|
| Passed: the model, the versions, and each camera's settings are recorded | A snapshot of the setup arrived in the last 15 minutes and was complete. |
| Passed: the setup couldn't be read whole, so the recorded setup stays as it is | The snapshots arrive, but one couldn't be made whole: Frigate didn't answer, is in safe mode, or didn't say which profile is active, `config.yml` couldn't be read, or the control app failed to gather the snapshot. Nothing was compared. Look at the Frigate check and the Node-RED configuration check. If both pass, [download the diagnostics](#download-diagnostics) and send them with your question. When the control app itself failed, it logs `The setup snapshot failed` once, when the failure starts, so the line can be older than the file's last 50; the log of `tm-control.service` in [Cockpit](system-admin.md#cockpit) has it. The setup is recorded again once the snapshot can be read whole. |
| Passed: waiting for the first snapshot | Node-RED started less than 10 minutes ago. |
| Warning: no snapshot has arrived since Node-RED started | Nothing has reached Node-RED for 10 minutes. The control app sends a snapshot every five minutes, so look at the Services group for the control app, and if it stays this way, [download the diagnostics](#download-diagnostics). |
| Warning: the last snapshot arrived a while ago | The same, after a snapshot had arrived. Nothing is lost: the rows stay as they are, and the next snapshot brings them up to date. |
| Warning: Node-RED's flows don't keep the setup history | The flows on the device are older than the control app. Re-run the installer with `tmsetup.sh -t node-red-tm`. |
| Couldn't run | Node-RED isn't answering, or its report of the setup history can't be read, so its state isn't known. |

The **Model and profile names** check, in the Configuration group, warns when the running model's title, the file name of a model you uploaded (the part before its last dot), or the key of Frigate's active profile, looks like an address or a person's name. All three are saved in the database. Numbers in a title or a file name don't count: the `512` in `bikes-512` is a size. The check never shows the name. For a model, **Open the Detection page** takes you to the [Detection](detection.md) page, where you can use another model. For a profile, rename it in Frigate's config. It couldn't run until the control app has read the setup once.

## The Device page

The card at the top shows the device's name, its Raspberry Pi model and memory, the Traffic Monitor version, the [device ID](../data-and-payloads/data-overview.md#the-device-id), the Raspberry Pi's serial number, how long it has been running, its free storage, the processor's temperature, and the power supply's state. It also lists each connected link, Ethernet or Wi-Fi, with its IP address and MAC address, and **Network details** opens the [Network page](wifi-hotspot.md#the-network-page). If the device can't read its network state, the card leaves the list out. **Software** lists the versions of Frigate, Node-RED, go2rtc, nginx, and the Hailo driver if installed, the Traffic Monitor commit, the operating system, and the kernel.

### Tokens and keys

Administrators set the credentials the device uses for outside services in **Tokens and keys**. The section is closed when the page opens; select its heading to open it. It lists the Plate Recognizer API token and license key when the [Plate Recognizer](../add-ons/plate-recognizer.md) add-on is installed. Each is kept with the device's other secrets, not in `config.yml`. The ThingsBoard access token is on the [Sharing page](sharing.md#set-the-access-token), next to the choices about what the device uploads, and the [Frigate+](../configuration/frigate-config.md#better-models) API key is on the [Detection page](detection.md#frigate-plus), next to the models it fetches.

* A value is never shown back, not even part of it. The page says only whether each one is set. If you aren't sure which value the device has, save it again.
* **Save** stores what you typed in the box. The eye icon shows it while you type. A Plate Recognizer value takes printable ASCII characters without spaces, up to 256 characters.
* **Remove** asks first, then empties the value. Without the Plate Recognizer values plates aren't read.
* Saving or removing restarts the app that uses the value, and the page waits for it. The license key restarts one app and takes about thirty seconds. The Plate Recognizer API token restarts the add-on and Node-RED, which takes about a minute. Traffic isn't counted while Node-RED restarts.

An older device may have kept a token in `config.yml` or in the add-on's env file, or a Frigate+ key in `frigate.env`. The installer moves it to the device's secrets, so uploads, plate reads, and Frigate+ keep working, and the Sharing page, the Device page, and the Detection page show each as set. A warning on the Status page's ThingsBoard upload check says when `config.yml` still holds a token key, which nothing reads, or when the upload is on without a token.

### System password

Administrators can set a new password for the system account, the one for Cockpit and SSH. Open **System password**, enter the new password twice, and choose **Set system password**. The password the account had stops working. Nothing shows a system password, so keep the new one somewhere safe. The section names the account.

### Radar settings

Administrators change what a radar reports in **Radar settings**. The section is closed when the page opens; select its heading to open it. It has a form for each radar listed under `sensors.radars` in `config.yml`, a radar that is turned off included, headed by the radar's name and, when the radar has answered, its model and firmware, such as "OPS243-A, firmware 1.2.1." Until it has answered, the form says "No answer from the radar yet." The angles that correct the radar's speeds aren't here: they belong to how the radar is aimed at the road, on the [Location page](location.md#what-the-radar-reports).

![The Device page's Radar settings opened on a phone: the speed unit, the slowest speed and the signal threshold with their hints, one extra command with its Remove button, Add a command, the warning about commands, and Save](../assets/images/device-radar-settings.png){ width="300" }

* **Speed unit** is the unit the radar reports speeds in: mph, km/h, m/s, ft/s, or cm/s. The device sets mph unless you change it. Speeds recorded after a change are in the new unit, and earlier records keep theirs.
* **Slowest speed reported** is a number in that unit. The radar reports nothing slower. `0` turns the limit off. Leave the box blank for the default, which the hint under the box names: 5 mph, or the same speed in the unit you chose. When you change the unit, the number stays as typed, and the form says "This number is now read in km/h. Check it."
* **Signal threshold** is a whole number with no unit, from 0 to 65535. The radar reports nothing with a weaker signal, which keeps small or distant objects out of the tables. A lower number lets more through. `0` turns the limit off. Leave it blank for the default, 20. The radar's maker calls this setting magnitude.
* **Extra commands** are commands for the radar that no box covers, written as the radar's maker writes them in its [API note](https://omnipresense.com/wp-content/uploads/2026/09/AN-010-AF_API_Interface.pdf), such as `R<60`, which sets the fastest speed the radar reports to 60 in its unit. Type each one without a line ending: the device adds the ending a command needs. They are sent after the device's own commands, from the top of the list down, each time the radar is set up. A command is 1 to 80 letters, digits, spaces, and symbols, and the list holds 20 commands at most. **Add a command** adds an empty row, and **Remove** takes its row out of the list.

The page refuses a command that sets something a box already sets, and says so under its row: a command that sets the speed correction (change the angle on the [Location page](location.md#what-the-radar-reports)), the slowest speed, the signal threshold, or the speed unit. When any row is refused, **Save** writes nothing. The [`config.yml` settings](../configuration/node-red-config.md#the-radars-own-settings) name the keys behind the boxes, and [Extra commands](../configuration/node-red-config.md#extra-commands) lists what a command may be.

**Save** sends the settings to the radar now, and the device sends them again each time it sets the radar up. It starts no new deployment, and the [setup history](../data-and-payloads/setup-history.md#setup_radar) notes what changed. Save stays off while the form is as loaded. After a save, the page waits up to about 20 seconds for the radar to answer, and says "Waiting for the radar to confirm…" meanwhile. It then says "Saved. The radar confirmed." or, when the radar hasn't answered in time, "Saved. The radar hasn't confirmed yet." with **Check again**. A radar that is turned off keeps its settings, which are sent when it is turned on; its form says so, and a save there says only "Saved."

If the radar answers with other values than the saved ones, the form says "The radar reports 7 mph and 20, not the values saved." with **Check again**. Right after a save this lasts a few seconds. **Check again** loads the saved settings and what the radar last reported, and asks the radar nothing; it puts back the saved values in any box you changed and didn't save. If it still shows after a minute, reboot the device: the radar is set up again when it starts.

!!! warning "A command can stop the device from reading the radar"

    A command can change the kind of report the radar sends. The device may then record no speeds, or wrong ones. The form says so whenever the list has a row. Use only commands you have looked up in the maker's note, and look at the radar's speeds afterwards.

!!! warning "Removing a command doesn't undo it"

    Taking a command out of the list stops it being sent. The radar keeps what the command set until another command changes it. To undo a command, send the command that reverses it, such as `R<0` for `R<60`.

A command is kept as typed in `config.yml` and in every saved copy of it, such as the [copies you save](backup.md#save-the-settings), so don't put a password in one. The diagnostics blank a command of six characters or more.

??? info "When something doesn't go as planned"
    * If the page can't read the list in the file, it says so, and saving replaces the list with the one on the page.
    * If the file changes between opening the section and **Save**, because someone else saved or the file was edited by hand, the page says "The settings changed since this page loaded. They have been loaded again." and nothing is written.
    * If the page can't load the settings, it says "Couldn't load the radar settings." and offers **Try again**; the rest of the page keeps working.

### Download diagnostics

When you ask for help, send the diagnostics with your question. It's a text file with the device's facts, its date and time settings, every status check, the services' states, what the installer installed and found, the software update's state file, a line for each of the last 50 updates the control app has recorded, the last 200 lines of its newest log, and the last 50 lines of each service's log, including the two services that run an update. Frigate's log gets the last 200 lines, because Frigate writes a few lines each time the device [checks its cameras' feeds](#when-a-cameras-feed-stops), every 30 seconds. Passwords, keys, tokens, and the setup code are replaced with `<redacted>`. So are the names Frigate uses for cameras whenever they differ from the camera's name in `config.yml`, because the name in `config.yml` is the one the device records and shares, and Frigate's own name stays on the device. What a saved change to Frigate's settings held, such as a zone's name, is replaced too. The Raspberry Pi's serial number is replaced as well. The file still holds the device's name and [ID](../data-and-payloads/data-overview.md#the-device-id), the names of its Wi-Fi network and hotspot, and the user name it was installed under; replace any you don't want to share. The file's own name holds the device's name too, so rename the file as well if you replace it.

* **Download diagnostics** saves the file.
* **Copy** puts the text on the clipboard, ready to paste into a message. If the browser doesn't allow it, the page shows the text in a box, already selected, for you to copy.

The camera names replaced are Frigate's cameras that have a different name in `config.yml`, Frigate's cameras that no entry in `config.yml` points at (read from Frigate and from Frigate's own configuration file, so they are covered while Frigate isn't running), and the names found in the copies of `config.yml` that the control app saves beside it. It saves one each time it changes `config.yml`, from the [Cameras page](cameras.md) or the [Location page](location.md), and keeps the last ten. A short name is replaced only when it stands alone as a word, so `front` is replaced in "front camera" but not in "frontage". Four limits:

* If you renamed a camera by editing `config.yml` by hand, there is no saved copy with the old name. The old name can then appear in log lines from before the change, until they scroll out of the logs.
* A short, everyday name such as `front` is replaced wherever that word appears in the file. That errs on the side of hiding too much.
* On a device whose `config.yml` still names a camera by the name you gave it in Frigate, that name is the one the device records, so it isn't replaced. [Switch the camera to a neutral name](cameras.md#use-a-neutral-camera-name) first.
* When Frigate isn't answering and its configuration file can't be read (a YAML mistake in it, for example), a camera that has no entry in `config.yml` yet can't be recognized, so its name can appear in the log lines.

### Reboot or shut down

**Reboot the device** and **Shut down the device** each ask before they act. A reboot takes about two minutes, during which no page answers. If something such as a system update is holding the device up, or the control app isn't allowed to, the device says it can't reboot or shut down right now. Try again in a few minutes, and if it keeps happening, download the diagnostics.

!!! warning "Shut down only when you can reach the device"

    After a shutdown, nothing starts the device again from the network. To turn it back on, unplug its power and plug it back in.

## The Date and time page

The page shows two clocks side by side: **This device** and **This browser** (the phone or computer you're using), each with its date and offset from UTC. Under them, a sentence says whether they agree, or how far apart they are and whether their time zones differ.

* **Set from this browser** sends your browser's time and time zone to the device. If the device already has its time from the internet, it keeps that time, and only the time zone changes. Otherwise it takes your browser's time. If the device doesn't know your browser's time zone, which can happen when your phone or computer has a newer list of zones, it still takes the time, leaves its time zone as it was, and asks you to pick one from the list.
* **Time zone**: pick a zone, type part of its name to find it, then choose **Save time zone**. This page sets the device's time zone; the installer's `-z` option is another way (see [Installer options](../reference/tmsetup.md)), and an installer run without it leaves the zone as it is. The dashboards show times, and start each day at 04:00, in the device's time zone.
* **Keep time from the internet** turns internet time on or off. The sentence under the switch says where the device's time comes from now.

Changing the time zone restarts Frigate, Node-RED, and the web proxy, so they all use the new zone. The page stops answering for a moment, and traffic isn't counted for about a minute. The page says so above **Save time zone** and above **Set from this browser**, before you choose either.

Moving the clock ahead by more than about 20 seconds stops Frigate's camera feed, and a move of a few minutes can stop it until Frigate restarts. So when a change moves the clock ahead by that much, the device restarts Frigate and the page says so. Traffic isn't counted for about a minute. Moving the clock back restarts nothing, unless internet time briefly puts the device's later time back while it's being set, and then the page says so.

!!! info "When the device has no internet"

    A Raspberry Pi keeps no time while it's off, unless it has a clock battery. A unit with one keeps the time of its clock chip through a power-off, and the Status page's **Clock** check reads that chip and passes while it has the time, so an offline unit that was set once isn't told to set it again; see [The Clock check](#the-clock-check). Setting the time on this page writes it to the clock chip as well, so a unit with a battery keeps the time you set through its next power-off. A device without a battery, or with a flat one, starts with a clock that may be wrong, and the check says so: it is a setup step to do on a unit being set up, a warning on one that has counted, and a problem if the date is before 2026. Open **Date and time** on your phone or computer and choose **Set from this browser**. The clock is usually behind after a power-off, so this moves it ahead and restarts Frigate; the camera is back in about a minute. Internet time stays on, so the device corrects its clock by itself once it's online. If the device's clock was ahead, turning internet time back on puts that wrong time back, so the device sets your time again, leaves internet time off, and the page says so. Turn on **Keep time from the internet** once the device is online. If that puts the wrong time back for a moment, the device restarts Frigate; the camera is back in about a minute. If a later correction stops the camera, the device restarts Frigate by itself within a few minutes; see [When a camera's feed stops](#when-a-cameras-feed-stops). A device that is never online keeps time from its own clock, which drifts; set it again now and then.

## What viewers see

Viewers see all five pages, and the [Sharing](sharing.md) page, but can't change anything:

* **Status**: the same checks, without the Restart and Re-scan buttons, and without a link to a page only an administrator can open.
* **Device**: the card and the software versions, without **Tokens and keys**, **Radar settings**, **Diagnostics**, and **Power**.
* **Detection**: the models and the label lists, without the action buttons and the Frigate+ key form; see [Choose the detection model](detection.md#the-detection-page).
* **Date and time**: the clocks, the time zone, and where the time comes from, without the button, the zone picker, or the switch.
* **Network**: the addresses and the hotspot's state, without the hotspot's password or any control.
* **Sharing**: what the device shares and how the server last answered, without the server's address when it's an operator's own, the token, the form, or the **Download your data** card.
