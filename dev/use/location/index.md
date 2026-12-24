# Places and location

The control app's **Location** page records where the device is and which way its sensors face, and its **Mounting** page records how each sensor is mounted. Only the administrator sees the page, because it shows exact coordinates. A device that stays in one place works without it, so use it when you move the device, turn it, or plan to share its data.

## Places and deployments

A *place* is somewhere the device has been, is, or will be. Each place has an id such as `3f9a1c2e-si`, an optional description that only you see, and an optional location, its latitude and longitude. A place doesn't need a location: a device with none still counts and records its data, only without saying where. One place can hold sensors that face different ways, such as a corner with a radar looking down each street.

One place is always **In use**. The others are **Planned**, entered ahead of a move, or **Used**, where the device has been. Claiming a new device creates its first place, **First location**, with no location.

Each sensor at a place, facing one way, for one stretch of time, is a *deployment*. Every count and reading is stored with its deployment, so you can tell where it was taken after the device moves. Moving to another place, or moving or turning a sensor, starts a new deployment, and the earlier ones keep what they recorded.

The exact location is kept in the control app and in Node-RED's settings file, [`config.yml`](https://docs.trafficmonitor.ai/dev/configuration/node-red-config/#deployment). The database stores the place's id and the location rounded to 2 decimal places, about 1 km (0.6 mi), or no location for a place that has none. To keep a location out of the data, enter none for the place, or choose **No location** when you [download a copy](https://docs.trafficmonitor.ai/dev/use/sharing/#choose-the-location-in-the-copy).

## The Location page

**Location** is in the control app's menu, after **Cameras**. The card at the top shows the place in use: its description, its id, the location as the database stores it, the exact location, what the device [shares](https://docs.trafficmonitor.ai/dev/use/sharing/index.md), and the way each sensor faces. When the place has [mounting values from the last time the unit was there](#a-place-used-before), the card says so and has a **Mounting** button. Above the list, a line says how many pictures the device stores (**The device stores 3 reference pictures.**) once it stores any. Then come the list of places and, last, the [list of exact locations](#export-the-exact-locations). A copy of the database with no location, an approximate one, or the exact locations in it is on the [Sharing page](https://docs.trafficmonitor.ai/dev/use/sharing/#choose-the-location-in-the-copy). The card's **Sharing** line says **Not sharing**, **Data, with no location**, **Data, with an approximate location**, **Data and the exact location**, or, when the device [shares by file](https://docs.trafficmonitor.ai/dev/use/sharing/#share-by-file), **By file**.

Each place in the list shows its description, or **No description**, its mark (**In use**, **Planned**, or **Used**), its id, and its location as the database stores it. Select a place to open it. An open place shows:

- **Imported from your previous settings** for a place that came from an older version's data; see [Update with the installer](https://docs.trafficmonitor.ai/dev/build-your-own-device-diy/update-with-the-installer/#places-after-an-update).
- When the place was first and last used, or **Not used yet**. A used place and the place in use also show their **Time zone**, or **Not set**; see [Set the place's time zone](#set-the-places-time-zone).
- How many events were recorded there, and between which dates.
- Its [reference pictures](#reference-pictures), with how many there are, or **No reference picture is stored for this place.**
- Its deployments, newest first, grouped by when they were deployed: the sensors started together sit under one date, each with what it recorded, such as **Facing NE (40°) · 7.0 ft up · tilted 15°**. A radar deployed with a camera is indented under it. A sensor that ended before the rest of its group says when. A deployment that has ended has **Correct heading**. One that is running at the place in use has **Mounting** instead, because that is where it is changed. A list that has both kinds starts with a line that says which to use.
- Once the [public map](https://docs.trafficmonitor.ai/dev/use/sharing/#show-places-on-the-public-map) is on, how a used place or the place in use shows there: "Public map: its street block", "Public map: an approximate location, 0.8 mi (1.4 km) across", or "Public map: not shown". See [How a place shows on the public map](#how-a-place-shows-on-the-public-map).
- The buttons for what you can do with the place: **Deploy here** for a planned place, **Re-deploy here** for a used one, or **Mounting** for the place in use; **Edit** for a planned place; **Correct location** for a used place or the place in use that has a location; **Time zone** for a used place or the place in use; **Public map** for a used place or the place in use, once the map is on; and **Delete** for any place but the one in use.

**Before any place was recorded** counts the deployments that had already ended when the device got its first place. They belong to no place, and the database keeps them as they are. Deployments still running then joined that first place.

If Node-RED hasn't answered yet, as right after an update, a warning at the top says past places may be missing. Reload the page once Node-RED is running. Opening the control app's home page or Status page sets the places up too.

## Add a place

Choose **Add a place**, fill in what you know, and **Save**. The place is added as planned.

- **Description**: a name for the place, such as "Front of the school". It never leaves the device.
- **Coordinates**: the latitude and longitude, pasted from a maps app as one value, such as `45.52252, -122.69120`, or [picked on a map](#pick-the-point-on-a-map). Use a dot as the decimal mark. The device keeps five decimal places, about a metre. Use at least four, about 10 metres, for an exact location: with fewer, the form warns and says how coarse the point is (about 100 metres for three decimals, and coarser for fewer), and still saves it. Leave the field empty for a place with no location.
- **Time zone**: the unit's clock's time zone, unless you tick **This place is in a different time zone**. See [Set the place's time zone](#set-the-places-time-zone).
- **Facing**, for each sensor turned on in the settings: a compass point, `N`, `NE`, `E`, `SE`, `S`, `SW`, `W`, or `NW`, or **Not set**. See [Which way a sensor faces](#which-way-a-sensor-faces).

**Use this phone's location** fills in the coordinates from your phone's location. Browsers share a location only with pages opened over HTTPS, and the device uses plain HTTP, so the form usually says to paste coordinates instead.

### Pick the point on a map

Under the coordinates, **Pick on a map** opens a map. Tap the spot to place a pin, drag the pin to the exact place, and choose **Use this point**. The form fills in the coordinates with five decimal places, and you can still change them before you save. The same button is on **Correct location**.

The map is drawn by your phone or computer, not by the device. It opens at the coordinates in the field, else at the place in use, else over the region of the device's time zone: a wide view around that city, about the size of a time zone. The device finds the region from its own time zone, so it asks no one, and uses it only when its Wi-Fi country is set and is one of the countries that time zone covers. Otherwise it opens on the whole world. The installer changes the time zone only when it is given its `-z` option, so a device keeps the time zone it came with, the one chosen when its card was imaged or the image's, until you set it on the [Date and time page](https://docs.trafficmonitor.ai/dev/use/device-health/#the-date-and-time-page). Your browser asks the map's server, named in the dialog, for the pictures of the area you look at, and the device sends it nothing. The server sees the map tiles that cover the area you look at, squares of roughly one to two kilometres across, even when you zoom in as far as the map goes. That includes the area of the place in use the moment the map opens, even when you are adding a place somewhere else. Opened over the region, the map asks for tiles that cover an area thousands of kilometres across, which says little more than your phone's internet address already does. As any website does, the server also sees your phone's internet address. It never gets the exact point you choose. If the map can't load, the dialog says so and offers **Try again**; type or paste the coordinates instead.

The map isn't offered while your phone is on the device's own [hotspot](https://docs.trafficmonitor.ai/dev/use/wifi-hotspot/#phones), because the hotspot has no internet. The form says so; paste the coordinates, or open the page once the device is on your Wi-Fi.

To get coordinates from a maps app on your phone, in Google Maps press and hold the spot, then copy the coordinates shown. In Apple Maps, drop a pin; its card shows the coordinates. The phone's GPS needs no internet connection, though the app's map may not draw without one.

To change a planned place, open it and choose **Edit**. A place that has been used can't be edited; [correct it](#correct-a-wrong-location-or-heading) instead.

## Set the place's time zone

The device stores every time in UTC. To read a place's data by the hour on the clock where the device stood, such as the morning rush, you need the place's time zone, so each place has one, recorded with its data. It is recorded also when no location is stored, so a place whose location you keep to yourself can still be read in local time.

A place gets the time zone of the unit's clock unless you say otherwise. **Add a place**, **Edit**, and the deploy review show it under **Time zone**, in a line such as "America/New_York, the same as the unit's clock", above one box:

- Tick **This place is in a different time zone** for a place in another time zone. A list opens, the same list as on the [Date and time page](https://docs.trafficmonitor.ai/dev/use/device-health/#the-date-and-time-page): choose a name, or type part of one, such as `Berlin`, to find it. Unticking the box puts the clock's time zone back.
- The box is ticked when the place already has a time zone other than the clock's, so **Edit** shows it as it is.
- When the device can't say what its clock's time zone is, there is no line and no box: the list shows at once. If the list can't load, the box still works for the clock's time zone, and the field says why the list is off.

The time zone comes from the unit's clock, never from your phone or computer, because you may plan a place from somewhere else. It is saved as a name, so changing the unit's clock later doesn't change a place's records. The page can't clear a place's time zone. A planned place with none, from an older version or from an [import](#import-places-from-a-file) that left it blank, gets the unit's clock's time zone at its deploy review.

The review saves a changed time zone before it deploys, and the new deployments carry it from their start. When you re-deploy a used place and change its time zone there, the change also corrects the time zone on that place's stored deployments, and the review says so under the field: "Changing it corrects this place's stored deployments." For a place that is used or in use, its panel shows **Time zone**, with **Not set** when it has none, and its **Time zone** button opens a dialog with the same control. **Save** corrects the time zone on the place's stored deployments, the ended ones too. It starts no new deployment, and it doesn't move or change anything else. For a place with none, **Save** sets the unit's clock's time zone, or the one you choose. On the place in use with no time zone, the panel also says "This place has no time zone. Set one so its data can be read in local time."

A place's time zone isn't the device's clock. The [Date and time page](https://docs.trafficmonitor.ai/dev/use/device-health/#the-date-and-time-page) sets the clock, and the Location page never does. When the place in use has a time zone other than the clock's, its panel says "The unit's clock is set to" the clock's time zone and "Change it on **Date and time**", with a link to the page. The line only informs: a place can rightly differ from the clock, but a device whose clock is wrong for where it stands needs its clock changed on that page.

## Which way a sensor faces

A sensor's *heading* is the way it faces, in whole degrees clockwise from true north, from 0 to 359: 0 is north, 90 is east, 180 is south, and 270 is west. The page shows it with the nearest compass point, such as **NE (40°)**. A point covers the 45 degrees around its centre, so 23 to 67 degrees is `NE`, and 338 to 359 and 0 to 22 is `N`.

The page lets you pick one of the eight points, which sets the heading to the point's centre, as the [table of centres](https://docs.trafficmonitor.ai/dev/configuration/node-red-config/#if-your-file-still-says-bearing) lists. Nothing stores the point itself, only the number. A heading you measured more closely, such as 40 from a compass app, or typed into [`config.yml`](https://docs.trafficmonitor.ai/dev/configuration/node-red-config/#deployment) or an [imported file](#import-places-from-a-file), is kept as it is and listed first in the choices as **NE (40°)**, so opening the choice and closing it changes nothing. Pick a point only to replace it. Until you save or close the form, the measured heading stays in the list, so you can choose it again if you picked a point by mistake.

Use true north, not magnetic north, because the two differ by several degrees in many places, and a phone's compass app can show either. A heading is optional. **Not set** records that you haven't said.

A device updated from an older release has its earlier headings converted; see [Headings after an update](https://docs.trafficmonitor.ai/dev/build-your-own-device-diy/update-with-the-installer/#headings-after-an-update).

## Move or turn the device

When the device moves to another place, record it from that place: **Deploy here** if the place is planned, or **Re-deploy here** if the device has been there before. When a sensor is moved or turned at the place in use, record it on the [Mounting page](#record-how-the-unit-is-mounted).

1. Open the place, and choose **Deploy here** or **Re-deploy here**.
1. Check the review. For each sensor, it says whether a new deployment starts, the way the sensor faced before, and the way it faces now, which you can change. When the unit comes from another place, it also says that the mounting values and a radar's speed correction are cleared; record them again on the [Mounting page](#record-how-the-unit-is-mounted) after the deploy. Under the sensors are the place's [time zone](#set-the-places-time-zone), what the database will store for the place, and what the server receives, if the device shares its data. Once the [public map](https://docs.trafficmonitor.ai/dev/use/sharing/#show-places-on-the-public-map) is on, a block set apart, **On the public map**, follows.
1. Choose **Deploy** or **Re-deploy**.

The sharing line says what the server receives for the place you are deploying: "Traffic Monitor's server receives: no location", "… an approximate location, 0.42 mi (680 m) across" (the width is the place's own, at its latitude), or "… the exact location". For an own server it begins "Your server receives:", and with the upload off it says "Not sharing". A place with no location says "… an approximate location" alone. When the device [shares by file](https://docs.trafficmonitor.ai/dev/use/sharing/#share-by-file), the line says "By file: nothing is uploaded, and each copy you send carries the location you choose for it." Under the review are the box that keeps reference pictures at the place, and then **Cancel** and **Deploy**.

### On the public map

Only once the map is on

The public map isn't live yet. Until a release opens it, and until an administrator [turns it on](https://docs.trafficmonitor.ai/dev/use/sharing/#show-places-on-the-public-map), the review has no block about it, the Location page says nothing about it, and a deploy gives a place no choice for it. What follows is what you will see once it is on. A picture on this page that shows the map as on says so in its caption.

While the map is on, the review has a block headed **On the public map**, after what the server receives and before the pictures box. Its first line says in full what the place will show as:

- "This place will show as its street block, from the exact location." The map shows the street block, never the exact spot; the exact location is what the server works the block out from.
- "This place will show as an approximate location, 0.8 mi (1.4 km) across." The width is the size's, at the place's latitude.
- "This place won't be on the public map."

Under it, one line says where the choice came from: "The same as your last place.", "As you chose for this place before.", or "The same as the default." The first matters most. A choice carried over from your last place can be the street block, and the review is where you see that before the device stores it.

Under that, the box **Show this place differently** opens the same control the [Sharing page](https://docs.trafficmonitor.ai/dev/use/sharing/#show-places-on-the-public-map) has, with its three choices and the five sizes. Unticking the box puts the starting choice back. The choices the server doesn't receive are greyed, with the reason and a link to the Sharing page, so you can see why a finer one isn't there. When the device [shares by file](https://docs.trafficmonitor.ai/dev/use/sharing/#share-by-file), no server holds a place back, so every choice is offered, the street block included. A place with no location has no choices, and the block says "This place has no location, so there is nothing to show."

**Deploy** sends the choice with the deploy. If the device refuses it, because the map was turned off, or the server's choice changed, since the review opened, the dialog shows the device's message beside the button, the device hasn't moved, and the review says "Close this and open it again to see what changed."

The page waits while Node-RED starts the new deployments, then lists their ids, each with **Copy**. Counts from then on belong to the new deployments. Under the list is the next step, **Mounting**, which opens the page where you record how the unit is mounted. At a place the unit was at before, the values last saved there are offered, and the next step says so; **Use these values** and then **Save** confirm them. See [A place used before](#a-place-used-before).

Don't deploy twice

If Node-RED hasn't loaded the new settings within about 20 seconds, the page says the settings are saved and the deployments appear once Node-RED loads them. If the connection drops while the page waits, it says the settings may already be saved. In both cases, close the dialog and check the place in the list before you deploy again.

A deploy records none of a sensor's tilt, height, distance, or mount, at a place the unit was at before just as at a new one, because the unit was taken down and put up again. The sensors have none of the four until you record them on the Mounting page (see also [How a sensor is mounted](https://docs.trafficmonitor.ai/dev/configuration/node-red-config/#how-a-sensor-is-mounted)). The heading is the one you choose in the review, which starts from the place's last one.

A move usually also needs the camera's zones adjusted; see [First-time setup](https://docs.trafficmonitor.ai/dev/setup-guide/#6-adjust-the-zones).

## How a place shows on the public map

Only once the map is on

The public map isn't live yet. Until a release opens it, and an administrator [turns it on](https://docs.trafficmonitor.ai/dev/use/sharing/#show-places-on-the-public-map), a place's panel has neither the line nor the button below. This section describes what you will see once it is on.

Each place is chosen for the map on its own: [when you deploy it](#on-the-public-map), and afterwards from its panel on this page. A used place and the place in use show a line under their dates:

- "Public map: its street block"
- "Public map: an approximate location, 0.8 mi (1.4 km) across"
- "Public map: not shown", which is also what a place nobody has chosen for reads.
- "Public map: chosen, but not listed", for a place you chose to show that the map's list leaves out, with the reason under it: "This place has no usable location." or "The map lists 200 places at most."

A planned place has no line, because its choice is made when you deploy it.

The map lists at most 200 places: the place in use first, then the places the device has used, the ones changed most recently first. A place with no location, or with a location the map can't use, is never listed. A place left out stays chosen, and shows when there is room again.

Choose **Public map** in the panel to change a place. The dialog **Public map: [the place's description]** opens the control with its choices already open, starting at what the place shows now, or at **No location** for a place nobody has chosen for. It has the same three choices as the deploy review and the Sharing page, and greys what the server doesn't receive. Choose **Save**, or **Cancel** to leave it as it was. A save shows the place's new line at once. If the device refuses the choice, the dialog shows its message and stays open. When the refusal is because something changed in the meantime, such as what the server receives, the page reads the device again, and the dialog greys what is no longer allowed. If the map has been turned off in the meantime, the dialog closes after the message.

A used place keeps the street block only if it is shown that way already. The street block is chosen while the device is at the place, so for a place the device has left the dialog doesn't offer it as a new choice. For a place that is shown as its street block, the choice stays, with this warning: "The street block is chosen while the device is at the place. If you change it here, it can't be chosen again." You can look at the other choices and come back to it until you choose **Save**; once you save another choice, getting it back means deploying the place again. A place the device has left can therefore be shown as an approximate location, or not at all, unless it is already shown as its street block.

Changing a listed place between an area and its street block asks first, in a question titled **Change how it shows?**: "This place has been shown as [its street block / an approximate location]. Someone who saw both can put them together, which narrows down where the device is. Change it?" Choose **Change it** to go on. Changing the size of an area, turning a place off, and showing a place that isn't listed ask nothing.

## Record how the unit is mounted

The **Mounting** page records how each sensor is mounted at the place in use. Open it from the **Mounting** button in the place in use's panel in the list, from the **Mounting** link on a running deployment, from the button the deploy leaves, or from the card at the top while the place has [values from last time](#a-place-used-before) to confirm. Only the administrator sees it. It works on the unit's own [hotspot](https://docs.trafficmonitor.ai/dev/use/wifi-hotspot/index.md), because it needs no internet.

The page says in one sentence what it is for: "How the unit is mounted at this place." The numbers are stored with each deployment and help place the recorded paths on a street plan. Under the title are the **Units**, **Feet** or **Metres**, and the **Usual mount** row. Then comes a section for each sensor, with a camera first and its radar under it. A radar's section also records how the radar is aimed at the road, which the page uses to [correct the radar's speeds](#aim-the-radar). If Node-RED doesn't answer, the page warns that changes can't be saved, and **Save** stays off.

The page shows what you fill in every time, such as the height, the tilt, and a radar's angle into the road, and folds what is rarely changed into rows: **Usual mount**, **Which way it faces (heading)**, **The street**, **Intersection**, **Speed correction**, and **The radar reports**. A folded row shows its title and, beside or under it, what it holds, such as "155°, south-east." or "1 lane each way". Press the title to open the row, and press it again to fold it. A folded row is still part of the form: what is in it is checked and saved. A row opens by itself when it has something for you, and never folds by itself:

- **Which way it faces (heading)** starts open while the heading isn't set. You can fold it.
- **Usual mount** is open when no sensor has a height yet.
- **Intersection** starts open when the box is ticked, and opens when you tick it.
- **Speed correction** starts open when the angles are typed, and opens when you choose to type them.
- **The radar reports** opens when the radar reports other angles than the saved ones.
- A row opens when the page refuses a value inside it, so you see why. **Use these values** opens **The street**, **Intersection**, and **Speed correction** rows it fills in. It doesn't open **Usual mount**, whose title already names the mount, or the heading row.

A folded row that holds a value the page can't accept shows a warning mark beside its title, named "Needs attention". The page doesn't remember which rows were open: each visit starts as described above.

Many fields have a help button, a question mark in a circle at the end of the field's row (below the field when the row is too narrow). Press it to read how to measure the value, and press it again to close it. It is named for its field, such as "Help: Height above the road". Where this page quotes a help sentence, it is the one behind that button.

Everything is optional. Record what you know, and leave the rest empty. Use **Save** when you are done: nothing is recorded until then, and **Cancel** goes back to the Location page.

### Feet and metres

**Feet** is the default. Each length is shown in the unit you chose, and under it in the other, such as **7.0 ft (2.13 m)**. The page remembers your choice in the browser. The device stores metres, rounded to two decimals, so a length typed in feet is stored as the nearest centimetre, and a length you don't touch, or type back to what it showed, is saved exactly as it was. A comma works as the decimal mark too, as in 7,5, but not before exactly three digits, as in 1,000. A field that holds something that isn't a number says **Enter a number, such as 12 or 12.5.**, and **Save** stays off until you fix it.

### Start from a usual mount

Open the **Usual mount** row to pick one. Its title shows the mount you chose, or **My own measurements**. Picking a mount fills in a height and tilt for that mount in every camera and radar section, chooses **I measured the tilt**, and records the mount's name. It also fills in each radar's [angle into the road](#the-angle-into-the-road) when the mount has one, and for the window ticks [**This view takes in an intersection**](#at-an-intersection). It changes nothing else. Change the numbers afterwards to what you measured, or choose **My own measurements** to keep the numbers and drop the name of the mount. Nothing is saved until you choose **Save**. The three mounts are in [Usual mounts](https://docs.trafficmonitor.ai/dev/deployment-and-mounting-guide/#usual-mounts).

### Which way it faces

Each sensor has a row, **Which way it faces (heading)**, that holds a dial. Its title shows the heading, such as "155°, south-east.", or "Not set.", and the row starts open while it isn't set. The heading is in whole degrees clockwise from true north, as in [Which way a sensor faces](#which-way-a-sensor-faces). Set it in any of these ways:

- Tap or drag on the ring. North is at the top. The needle follows your finger, and a drag may leave the ring. Pressing the very centre changes nothing.
- Tap one of the eight compass points around the ring, which sets the heading to the point's centre. This is fine when the point is all you know.
- Type a number in **Degrees from north**. A number that isn't a whole number from 0 to 359 gets the message **Enter a whole number from 0 to 359.** An empty field changes nothing: use **Clear** to clear the heading.

The dial also says the heading in words, for example, "52°, north-east." The help button beside **Clear** says: "North is up on a map. A phone's compass shows magnetic north unless it is set to true north. If you only know the compass point, tap it." While the number field holds text the page can't send, **Save** stays off until you fix it or leave the field.

### Height, tilt, and distance

For each camera and radar that isn't following its camera (see [Radar](#a-radar-with-its-camera)), three values describe how it is aimed. Each has a help button that says how to measure it, in the words of the last column.

| Field                                  | What it is                                             | How to measure it                                                                                                   |
| -------------------------------------- | ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------- |
| **Height above the road**              | How high the lens is above the road.                   | "From the road surface straight below the camera up to the lens. Use a tape measure."                               |
| **Tilt below level**                   | How far the camera points down, in degrees.            | "How far the camera points down. 0 is level, 90 is straight down. Hold a phone's level app against the camera."     |
| **Distance to the centre of the view** | How far away the middle of the picture is on the road. | "Along the ground, from the spot right below the camera to the spot on the road at the very centre of the picture." |

The tilt and the distance describe the same thing from two sides, so with the height you measure one and the page works out the other. Choose **I measured the tilt** or **I measured the distance**. The other field is greyed out and shows what the page worked out. A tilt of 0 points at the horizon, so it has no distance, and the field stays empty. Choosing the other as the one you measured starts it from the number it showed, or, when the page can't work one out because there is no height yet, from the number you last typed in it, so switching changes no number.

The **side view** under the fields draws the road, the support with the unit on it at its height, and the line of sight down to the centre of the view, with the three values beside their parts. It follows what you type. With no height it says "Enter the height to see the side view."

The page records no roll, so level the camera from side to side when you mount it.

### A radar with its camera

A radar that a camera names has a checkbox, **Same as** and the camera's name. Tick it for a radar that sits in the same case as its camera: the section then reads "Takes picam_h265's heading, height, and tilt.", with your camera's name in place of `picam_h265`, and records the camera's values. Untick it to give the radar values of its own, which start as the camera's. The page never ticks the box for you, but it shows it ticked when the radar's values already equal the camera's. An air-quality monitor has the dial only, because it has no height or tilt to record.

A radar's [aim](#aim-the-radar), the next part, is always its own. Its section shows the angle into the road, the street, the intersection box, and the speed correction whether or not **Same as** is ticked.

### Aim the radar

A radar measures a vehicle's speed along its beam. A vehicle that crosses the beam at an angle is really going faster than the radar reads, by the cosine of that angle. The radar corrects for it when it is told the angle, one for traffic coming toward the unit, which it calls *inbound*, and one for traffic going away from it, which it calls *outbound*. In the radar's section, you say how the radar is aimed at the road. The page works out the two angles, and sends them to the radar when you save.

#### The angle into the road

**Angle into the road** is how far the radar points across the road, in degrees. 0 is straight along the road, and 90 is straight across; the page takes 0 to 89. The field's help button says so, and adds how to judge it ("Stand behind the unit, sight along it, and compare with the kerb.") and what inbound and outbound mean ("The radar calls traffic coming toward the unit inbound, and traffic going away outbound."). Under the field, the page says: "Leave it empty for no correction: speeds stay as the radar reads them. 0 is an angle too: with the street filled in, it still corrects for lanes off to the side." Use **Clear** beside the field to empty it. 0 is not the same as empty. The tripod and the pole [usual mounts](https://docs.trafficmonitor.ai/dev/deployment-and-mounting-guide/#usual-mounts) start from 45° and 30°. Aim as shallow as the site allows; see [Radar considerations](https://docs.trafficmonitor.ai/dev/deployment-and-mounting-guide/#radar-considerations).

The angle matters because the correction depends on it. Under the field, the page says how much a misjudged aim costs, such as "If the aim is 5° off, speeds are about 3% off." The page works that number out for your angle, and it grows as the angle does. When the aim is steep, or a lane is outside the beam, a line under it in orange says so and leads to the note further down the page: "This angle is steep: see the note below." or "A lane is outside the beam: see the note below."

The page works the numbers out again after each change, a moment after you stop typing. The help button says "The numbers below are worked out again after each change.", and under the field the page says "Working it out…" while it does. The numbers in the table below are in bold, and a number that changed is highlighted for a few seconds, so you can see what a change did.

#### The street

**The street** is a row below the table, folded until you open it. Its title says what it holds: **Not filled in**, or the lanes, such as "1 lane each way" or "2 lanes each way and a turning lane". Open it for the facts about the road. You can leave them out: "You can leave these out. They make the correction a little more exact and add the drawing." Under that, **Start from an example street** opens a [menu of three example streets](#start-from-an-example-street). While the row is folded, it shows the warning mark when a value in it can't be read or was refused, and, once the page has an angle and part of the street, when the street lacks a distance, a width, or a lane. **Use these values** from [a place used before](#a-place-used-before) opens the row when it fills in any of the street's facts. The help button of **Distance to the nearest traffic lane** says what to measure, as the table does.

| Field                                      | What to enter                                                                                                                                                                                                                                                                                                                                            |
| ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Distance to the nearest traffic lane**   | Straight across, from the unit to the near edge of the first lane that carries traffic. A sidewalk, a strip of grass, and a parking lane in between are part of it.                                                                                                                                                                                      |
| **Width of one lane**                      | One lane's width.                                                                                                                                                                                                                                                                                                                                        |
| **Inbound lanes (coming toward the unit)** | 0 to 3.                                                                                                                                                                                                                                                                                                                                                  |
| **Outbound lanes (going away from it)**    | 0 to 3.                                                                                                                                                                                                                                                                                                                                                  |
| **A turning lane in the middle**           | Tick it when a turning lane sits between the two directions.                                                                                                                                                                                                                                                                                             |
| **Inbound traffic is on**                  | **the near side** or **the far side**: which side of the road inbound traffic uses, as seen from the unit. **Don't know, or one shared lane (both directions use one angle, the angle into the road)**, chosen until you pick a side, takes a side back out. For a road with one lane that both directions share, enter one lane each way and choose it. |

With an angle and part of the street, the page says what is missing, such as "The street isn't drawn yet: it needs the width of one lane." Until the street is complete, both directions are corrected by the angle into the road alone. When the only thing missing is the side, because the road has one shared lane or you don't know the side, the page doesn't call that missing. It says "With one shared lane, or the side not known, the street isn't drawn and both directions are corrected by the angle into the road." The [limits of each value](https://docs.trafficmonitor.ai/dev/configuration/node-red-config/#how-a-sensor-is-mounted) are in the settings reference.

#### Start from an example street

Measuring a street takes a tape and some time, and the numbers of one street are often close to another's. **Start from an example street**, at the top of the street's row, opens a menu of three. Each has a name and a note under it. Choose one and the page fills in the distance, the lane width, the two lane counts, and the turning lane, in your unit. Then change every number you measured.

| Example                                                                          | Distance to the nearest lane | Width of one lane | Lanes      | Turning lane |
| -------------------------------------------------------------------------------- | ---------------------------- | ----------------- | ---------- | ------------ |
| **Neighbourhood street**: no centre line, one shared lane, parking on both sides | 20 ft (6.10 m)               | 10 ft (3.05 m)    | 1 each way | No           |
| **Business street**: one lane each way, parking on both sides                    | 20 ft (6.10 m)               | 11 ft (3.35 m)    | 1 each way | No           |
| **Arterial**: two lanes each way and a turning lane, no parking                  | 12 ft (3.66 m)               | 12 ft (3.66 m)    | 2 each way | Yes          |

These are examples. Their numbers are common on North American streets, and they are not the measurements of any street, so the page fills the fields and nothing else: it doesn't record which example you chose, and it doesn't mark the numbers as examples. From then on they are your own, and nothing keeps you from leaving one that is wrong. Correct each to what you measured. The distance takes in everything between the unit and the first lane that carries traffic, such as a sidewalk, a strip of grass, or a parking lane, which is why the examples with parking are 20 ft and not 10 ft.

The neighbourhood street has one lane that both directions share, so it also sets **Inbound traffic is on** to **Don't know, or one shared lane**. The page then corrects both directions by the angle into the road alone, and says so, as described above. The other two examples leave the side as it was. Nothing is saved until you [save](#what-saving-does).

#### The road from above

With an angle, the page draws the road as seen from above. The road runs left to right, the way the radar is aimed, and the unit is at the lower left. The lanes stack above it, the nearest at the bottom. Each lane has an arrow at its left end: it points left for inbound traffic, which comes toward the unit, and right for outbound. A turning lane has dashed edges and no arrow. The wedge is the radar's beam.

The heavier line along a lane is the part of the lane the radar sees. It needs the radar's height and tilt, which the page takes from the radar's section, or from its camera's when the radar follows it. A key under the drawing lists the lanes from the top down, each with that length, such as **Inbound: 38.2 ft**. A lane the beam meets only outside its strongest part reads **outside the beam's strongest part** and has no line.

Without an angle, the page says "Enter the angle into the road to see the road from above." With lanes and no height or tilt, it says "Enter the radar's height and tilt to see where the beam meets each lane."

#### What the correction does

Under the drawing, a table says what the correction does to each direction, with one column for inbound traffic ("Inbound, toward the unit") and one for outbound ("Outbound, going away"):

|                   | Inbound, toward the unit | Outbound, going away |
| ----------------- | ------------------------ | -------------------- |
| **Angle**         | 20.7°                    | 20.4°                |
| **Raises speeds** | 6.9%                     | 6.7%                 |
| **In the beam**   | 38.2 ft                  | 38.9 ft              |
| **At 30 mph**     | 0.9 s                    | 0.9 s                |

**Angle** is the one the page will send for that direction. It is the average of the angles at which the radar sees that direction's lanes, so the two directions can differ a little, because their lanes are at different distances from the unit. **Raises speeds** is how much the correction raises that direction's speeds. The page doesn't also say how far the radar reads low without the correction. It is the same fact seen from the other side: a radar that reads 6.5% low needs its speeds raised by 6.9% to be right. **In the beam** is how long a stretch of road a vehicle is in the beam for, which is how many readings the radar gets, and **At 30 mph** is the time that takes at 30 mph. Lengths are in the unit you chose. With more than one lane in a direction, the length is the shortest of that direction's lanes. When one direction has no such stretch, its cell shows a dash. When neither has, the two rows are left out.

Under the table, a direction with more than one lane adds a line such as "In the inbound lanes, nearest first, corrected speeds come out 0.4% high and 0.3% low." The page adds the sentence "Every lane in a direction gets the same correction." under that line, because a lane at the edge of the beam ends up a little off. The arithmetic takes the road as flat and straight.

The page may add notes:

- **A steep aim.** Above 35°, the page warns that the radar's readings of one vehicle differ by a large share, and that it sees each vehicle only briefly. Use the shallowest aim the site allows.
- **A lane outside the beam.** The page says that a lane passes outside the strongest part of the beam, that you should expect missed vehicles, small ones first, and that the speeds that are read are still right. It then gives an angle, a distance from the nearest lane, or both, that would bring every lane in, such as "aim the unit 55° into the road, or set it 9.7 ft (2.95 m) from the nearest lane." When no angle and no distance up to 30 m works, it says so.
- **The shorter range.** A radar's range depends on its model: 100 m for an OPS243-A and 60 m for an OPS243-C. Until the radar reports its model, the drawing and the lines use 60 m, and the page says so. The angles already saved stay as they are.

#### Typing the angles yourself

**Speed correction** is a row. Its title says "Worked out from the angle", or "Typed:" and the two angles you typed, and the row starts open while the angles are typed, and opens when you choose to type them. In it, **Worked out from the angle** is the default. Choose **I'll type the angles** to enter your own, in **Inbound angle** and **Outbound angle**. Use it when you know the angles better than the page does, or for a radar whose angles were set by hand before. The fields start from the pair the page worked out, so choosing it changes no number. The table then keeps its rows about the beam, drops **Raises speeds**, and its first row, **Angle, if worked out**, shows what the worked-out angles would be, such as 20.7° inbound and 20.4° outbound. The line about each lane and the sentence after it go. While the angles are typed, the page says "What the typed angles do to speeds is shown just above Save." Go back to **Worked out from the angle** and the page works the pair out again. A typed angle the page can't read, or the page refuses, shows the warning mark on the row while it is folded.

#### What saving does to the speeds

The [list above **Save**](#what-saving-does) has a line for each radar whose angles the save writes, such as:

> send TM_RADAR_SERIAL_PORT_00 20.7° inbound and 20.4° outbound. Inbound speeds rise 6.9% and outbound speeds 6.7%, from now on.

The two angles are the ones the radar is sent. Each direction's speeds rise or fall by the percentage shown, by the sign of the change; a direction that doesn't change reads "Outbound speeds don't change.", and when neither changes, "Speeds change by less than 0.1%." The line is there only when the save changes the angles by more than 0.05°, the smallest difference the control app counts.

Nothing reaches the radar until you save. A unit whose angle was written into `config.yml` by hand, or whose angles were saved before the radar reported its model, shows the line when the page opens, with "The radar isn't set to the correction these values give." after the angles, so you see what saving will do before you change anything.

Speeds recorded before a save keep the correction the radar had when it measured them. The radar's own report of its angles is kept with the time, so you can tell which correction was in force; see the [setup history](https://docs.trafficmonitor.ai/dev/data-and-payloads/setup-history/#setup_radar).

#### What the radar reports

**The radar reports** is the last row of a radar's section. Its title shows the two angles the radar says it is running, such as "20.7° inbound, 20.4° outbound", or **No answer yet**, **Other angles than saved**, or **No angles**, and it opens by itself when the radar reports other angles than the saved ones. Open it to see what the radar says it is running: "In force on the radar: 20.7° inbound, 20.4° outbound.", then its model and firmware. Below the radar's rows, always in view, a sentence points to [Radar settings](https://docs.trafficmonitor.ai/dev/use/device-health/#radar-settings) on the Device page, where its speed unit, slowest speed, signal threshold, and extra commands are. The radar takes about 10 seconds to take a change, and longer with more than one radar. A save that changes the angles waits up to 20 seconds for the radar, and says "Waiting for the radar to confirm the new angles…" beside **Save** meanwhile, so it usually ends at "Saved." with the new angles in force. Only when the radar hasn't confirmed them by the end of that wait does the page say "Saved. The radar hasn't confirmed the new angles yet." and offer **Check again**. **Check again** reads what the radar last reported, asks the radar nothing, and changes nothing you typed. When the radar agrees, the page says "Saved. The radar has confirmed the new angles."

When the radar reports angles other than the saved ones, the page says "The radar reports 0.0° inbound and 0.0° outbound, not the angles saved." Right after a save, this lasts only a few seconds. If it still shows after a minute, reboot the device on the [Device page](https://docs.trafficmonitor.ai/dev/use/device-health/#reboot-or-shut-down): the radar is set up again when it starts. Saving again wouldn't help: the angles are already saved, so there is nothing to save, and the radar is set up again only when the settings change or the device starts. A radar that doesn't report its angles at all, because its firmware is older than the speed correction, says so, and then there is nothing to compare. A radar that hasn't answered shows "The radar hasn't answered yet." with **Check again**.

### At an intersection

Tick **This view takes in an intersection** when the camera's view takes in a crossing, so that anyone using the data knows. The box is in the **Intersection** row, which is in the radar's section after the street, and it covers the radar and every enabled camera that names it. The row's title says **Yes** or **No**, and the row opens when you tick the box. A camera with no radar has a row and a box of its own, at the end of its section. A camera that a radar serves has none, and says "Its radar's section says whether this view takes in an intersection."

The tick is recorded with the deployment. It also changes which speeds the device keeps. At an intersection a radar can't tell one street from the other, so a radar speed goes only to an event that entered `zone_radar` and moved the way the radar saw. An event that never entered `zone_radar` gets no radar speed. Point the unit along one street, the one your zones count, and enter that street's angle and lanes. [At an intersection](https://docs.trafficmonitor.ai/dev/setup-guide/#at-an-intersection) explains how to draw the zones, and the [Cameras page](https://docs.trafficmonitor.ai/dev/use/cameras/#zone-advice-for-an-intersection) shows that advice under the camera's zones while the box is ticked. Once you tick it, the Mounting page says so under the box, with a link: "Once saved, the Cameras page shows how to draw the zones at an intersection." With an angle, the page also says what a vehicle on the cross street reads as: "At this angle a vehicle crossing at a right angle reads as 36% of its speed."

### A place used before

When the unit comes back to a place it was at before, the control app remembers what was last saved there for each sensor. Those values aren't recorded again by themselves, because the unit was taken down and put up again. Instead the Location page's card and the deploy's result say: "This place has mounting values from the last time the unit was here. They aren't recorded until you confirm them." A place with nothing to offer says "Next, record how the unit is mounted." after a deploy.

On the Mounting page, the sensor's section starts with "From last time:", then its height, tilt (or, without one, its distance), a radar's angle into the road, and the mount, such as "From last time: 12.0 ft up, tilted 15°, 30° into the road, pole or sign post, the street's facts, at an intersection". Choose **Use these values** to fill the fields in, check them, and choose **Save**. Saving confirms them, and the notice goes.

The angle and the street wait with the height and tilt. Deploying the place set the radar's two angles to 0, and they stay 0 until you save the values. A camera with a box of its own, one that no radar serves, is offered its tick too: its notice ends "at an intersection", and **Use these values** ticks the box. A radar whose angles were typed last time offers them too, such as "its typed angles: 18.9° inbound (coming toward the unit) and 18.6° outbound (going away)", and **Use these values** chooses **I'll type the angles**. Without typed angles it chooses **Worked out from the angle**, and the page works the pair out again for the range the radar reports now.

A radar ticked **Same as** its camera shows its own notice only when its values from last time aren't the camera's, or when it has an angle or a street waiting. There, **Use these values** fills in the radar's aim alone, or unticks the box and fills in its own values too. **Use these values** on the camera also fills in the aim of each radar that follows it and has values waiting, and the camera's notice says so: "Also TM_RADAR_SERIAL_PORT_00's aim: 30° into the road, the street's facts." Saving the camera alone would otherwise confirm the radar with an empty aim.

The notice stays until you save that sensor: there is no way to dismiss it. A value typed into `config.yml` by hand isn't remembered.

### Did the unit move or turn?

Changing a value that was already recorded raises a question, because a change can mean two things. Either you measured it better, and the record was wrong, or the unit really moved or turned, and the traffic from now on belongs to a new deployment. The page asks "Did the unit move or turn?" above **Save** when both of these hold:

- A value that was set is changed or cleared: the heading, the height, the one of tilt and distance that you measured, or a radar's angle into the road. Filling in an empty value doesn't count. The street's facts, the intersection box, and typed angles never count. The name of a usual mount never counts, but the height and tilt a usual mount fills in do when they replace values that were set, so switching from one mount to another after traffic was recorded can raise the question. The tilt or distance the page worked out is never a change of its own.
- The running deployment has recorded traffic, or Node-RED couldn't say. Before it has recorded anything, a change corrects it.

The question itself is only the two answers. The list above **Save** names the changes it asks about, such as "heading 40° to 62°" or "angle into the road 20° to 35°", and what each answer does to them:

- **No, it is where it was. I measured it better.** The running deployment's record is corrected in place. The [list above **Save**](#what-saving-does) says: "correct the running deployment's record for picam_h265: heading 40° to 62°."
- **Yes, it was moved or turned.** A new deployment starts now for each sensor with a change that counts. The list says: "start a new deployment for picam_h265: heading 40° to 62°. Traffic already recorded keeps the old values."

The page chooses one for you from the size of the change. It chooses the second when the heading turned by 20 degrees or more (the smaller angle: 350° to 10° is 20°), the height changed by 0.3 m (about a foot) or more, the tilt by 5 degrees or more, or the angle into the road by 10 degrees or more. It chooses the first for anything smaller. Change the answer if you know better. The page asks again, and chooses afresh, whenever the changes that count are no longer the ones you answered for. A change that isn't asked about, such as filling in a value for the first time, corrects the running deployment.

### What saving does

Between the question and **Save**, the page lists what this save will write, so you read it before you press anything. It starts "Saving will" and has a line for each thing the save does. The page builds the list from the control app's answer after each change, as it does the question, and a line that is new or has changed since the answer before is highlighted for a moment.

The lines come in this order for each sensor, a camera first and its radar after it:

- **A new deployment:** "start a new deployment for picam_h265: heading 40° to 62°. Traffic already recorded keeps the old values." It shows when you answered "Yes, it was moved or turned." and the sensor has a change that counts.
- **A correction:** "correct the running deployment's record for picam_h265: height 12.0 ft to 13.0 ft." It shows when the sensor has a running deployment and the save doesn't start a new one.
- **A save with no deployment:** "save for picam_h265: height 12.0 ft to 13.0 ft. It has no running deployment; one starts with the saved values when Node-RED loads the settings."

After "for" and the sensor's name, the line says what changes: each value that changes, with the old and the new in the unit you chose (the heading, the tilt, the height, the distance, the usual mount, and a radar's angle into the road, with "not set" for an empty one), then "the street's facts" when the street changes, then "the intersection box" when the box changes. A camera that a radar serves has no box line of its own, because its box is set from the radar's.

- **A radar's angles:** the line [described above](#what-saving-does-to-the-speeds), "send TM_RADAR_SERIAL_PORT_00 20.7° inbound and 20.4° outbound.", with what the angles do to the speeds.
- **A camera's tick:** "set the same tick on picam_h265, which this radar serves." It follows its radar's lines.
- **The settings:** "update this unit's settings." It is always the last line, because the control app keeps its own copy of what you saved.

A line shows only when the save writes what it names. A form where only the control app's copy is out of step with the unit's settings, for example after a hand edit of `config.yml`, has the last line alone.

When there is nothing to write, the list is one line, "Nothing to save: these are the saved values.", and **Save** is off. The page doesn't compare anything to decide this. The control app answers whether a save would write something, for the form exactly as you see it, and **Save** follows that answer. So a form you haven't touched can still be saved, when what it would write isn't what the unit has now. While the page waits for the control app's answer after a change, the list stays as it was. It goes when the check fails or a field holds text the page can't read, because the last answer is then for another form.

While Node-RED doesn't answer there is no list. The page says so at the top, "Node-RED didn't answer, so changes can't be saved now.", and **Save** is off.

Under the lines, **Show the names** is a row that folds, closed each time the page loads. Open it for the exact files and tables a save reaches:

- "Settings file: config.yml, under each sensor:" and the keys the save writes, such as `height_m` and `view_distance_m`. When the tilt is the measured value, a new height also works the distance out again, so the distance is written with the height. A radar's two angles are the keys `cosine_inbound_deg` and `cosine_outbound_deg`.
- "Database: tmdb.sqlite, the deployment table", when a line changes a deployment's record, and "setup_radar once the radar answers" when a radar's angles are sent, because the radar's answer is recorded there.
- "The control app's own copy: state.sqlite, survey_sensors", always. This is what lets the page offer your values again when the unit comes back to this place.
- With the upload on (the [Sharing page](https://docs.trafficmonitor.ai/dev/use/sharing/index.md)): that the deployment's record goes to the server with these values, and that what the radar then reports, its two angles among it, goes to the server too. Nothing is sent when the upload is off.

### The result

**Save** is on only while the [list above it](#what-saving-does) has something to save, the page has checked the form, and no field is refused. After a save the page says one of:

- "Saved."
- "Saved. A new deployment started for" the sensors that got one.
- "Saved. Node-RED hasn't loaded the settings yet; the new deployment appears once it does. Don't save again."
- The reason the save was refused, such as a value outside its limit, which shows under its field. Nothing is half saved: when a save is refused, the record and `config.yml` stay as they were.

The limits are a height above 0 and at most 100 m, a tilt from 0 to 90 degrees, a distance from 0 to 1,000 m, and a radar's angle into the road from 0 to 89 degrees. A refused value shows the reason under its field. After each change, the page waits a moment and then has the control app check the whole form, which is how it works out the tilt or distance and knows whether to ask a question. The control app doesn't save anything until you choose **Save**. If the check gets no answer, for example because the phone left the unit's Wi-Fi for a moment, the page says so under **Save** with **Try again**, and **Save** stays off until the check is answered.

What is stored

The five values (heading, tilt, height, distance, and the usual mount's name) are stored with each deployment, in `config.yml` under the sensor, and, with **Share data**, sent with the deployment rows. A radar's angle into the road, its street, and the intersection box are stored and sent the same way, and so are the two angles the page works out, in `config.yml` under the radar. They hold no place's coordinates or name. The control app keeps its own copy of the values you saved, in its own database, which is how it can offer them again when the unit comes back to the place. The list above **Save** names each of these, and its **Show the names** row says which file or table holds them. See [How a sensor is mounted](https://docs.trafficmonitor.ai/dev/configuration/node-red-config/#how-a-sensor-is-mounted).

## Correct a wrong location or heading

A correction is for a value that was entered wrong. It changes what the records already say, and starts no new deployment. If the device moved or was turned, [record that](#move-or-turn-the-device) or, at the place in use, [on the Mounting page](#record-how-the-unit-is-mounted) instead.

- **Correct location**, on a used place or the place in use, takes a new latitude and longitude, typed or [picked on a map](#pick-the-point-on-a-map). Every record from the place then says it was at the new point, rounded as each was stored. For the place in use, `config.yml` takes the new point too. A point more than about 1 km from the old one looks like a move, so the page asks a second time and gives the distance. A place with no location can't be corrected to one: add a new place with the location, and deploy it.
- **Correct heading**, on each deployment that has ended, takes the way the sensor really faced, as a compass point or **Not set**. Every record from that deployment then says so. A deployment that is running at the place in use is corrected on the [Mounting page](#record-how-the-unit-is-mounted) instead: change the heading there and, if the page asks, answer "No, it is where it was. I measured it better." The one exception is a sensor that is listed but turned off in `config.yml`, which has no section on the Mounting page: its running deployment keeps **Correct heading**, and `config.yml` takes the new heading too.

Each correction can have a **Reason**, which is kept with the correction on the device. Copies of the database already downloaded, and data already uploaded, keep the old values.

## Import places from a file

To plan several places at once, choose **Import places**. Pick a CSV file, or paste its lines into the box.

- The first line is the header. It starts with `description,lat,lon`, then has one column for each sensor turned on in the settings, named as in the settings, and may have a `timezone` column anywhere after `lon`. The dialog shows this device's header.
- Each further line is one place. Leave `lat` and `lon` both empty for a place with no location. A sensor's column holds the way it faces: a compass point (`n`, `ne`, `e`, `se`, `s`, `sw`, `w`, or `nw`), a heading in whole degrees from north (0 to 359, such as `40`), or nothing. A point is saved as its centre, so `e` is 90.
- The `timezone` column holds a time zone the device knows, such as `America/New_York`, or nothing. A place with none gets the unit's clock's time zone when it is deployed, as under [Set the place's time zone](#set-the-places-time-zone). A line with a time zone the device doesn't know is refused, and the preview names the line.
- A file can be up to 64 KiB.

For a device with the Pi camera and one radar:

```
description,lat,lon,timezone,picam_h265,TM_RADAR_SERIAL_PORT_00
Front of the school,45.52252,-122.69120,America/Los_Angeles,n,n
Corner by the park,,,,e,e
```

Choose **Preview** to see the places the file holds, each with its time zone when it has one, and, by line number, any lines with a problem. **Import** adds the places as planned. It's offered only when every line can be read, and it adds all of them or none.

## Reference pictures

A reference picture is two still pictures of a camera's view, one plain and one with Frigate's zone outlines drawn on it, with a data file of the zones. A place's pictures are listed in its panel on this page, under **Reference pictures (n)**, which says how many it holds. They are the ones you chose to keep with **Keep on this device** in the dialog described under [Take a reference picture](https://docs.trafficmonitor.ai/dev/use/cameras/#take-a-reference-picture), and, at a place where you turned it on, the ones the device [took by itself](#pictures-the-device-takes-on-its-own). The device takes none unless you turned that on for the place in use. A picture stays until an administrator deletes it or deletes its place: the device deletes none. A picture leaves the device one at a time from here, as [one picture's zip](#download-one-picture), or several at once with the database from the Sharing page, as [Include reference pictures](https://docs.trafficmonitor.ai/dev/use/sharing/#include-reference-pictures) describes. Either way, you look at both views of each picture first.

What is new: pictures kept on the device

A kept picture is an ordinary file on the device's card. Anyone who takes the card can read it, as they can read Frigate's snapshots, and anyone with an administrator's login on the device can see it. Kept pictures are in no [backup](https://docs.trafficmonitor.ai/dev/use/backup/index.md), and an [update's restore point](https://docs.trafficmonitor.ai/dev/development/software-update/#restoring-by-hand) doesn't hold them, so a reflashed card loses them. Nothing uploads them, and they are in no database. A picture leaves only in a download you confirmed after looking at both views.

The newest picture is first. Each one shows its time and camera, why it was taken, and both views, one above the other, each as wide as the panel so that you can see who is in them. They are never shrunk to thumbnails, because this list is where you decide what to delete.

The mark under the reason tells you what Frigate was tracking when the pictures were taken:

- **Frigate was tracking a person. Blur them before you share it, or leave it out.** A warning, shown above the views.
- **The device couldn't check for people. Look closely before you share it.** Frigate's detection was off or didn't answer.
- No mark when Frigate was tracking nobody. That is no promise that nobody is in either view, so look at both anyway.

### Take a reference picture here

The place in use has **Take a reference picture** for each enabled camera, with the camera's name beside it when the unit has more than one. It opens the same dialog as the [Cameras page](https://docs.trafficmonitor.ai/dev/use/cameras/#take-a-reference-picture), and **Keep on this device** in it stores the pictures under this place. The list updates once you keep one. A place that isn't in use has no such button, because the unit can only take a picture of what its cameras see now.

### Pictures the device takes on its own

The device can take a reference picture of each camera's view itself, at the place in use. This is off for every place until an administrator turns it on, and it covers the whole stay. A place nobody turned it on for stores nothing. When it is on, the device takes a picture about 10 minutes after something about the camera changes, once nobody is in view, and takes it again in daylight if the first was taken outside it.

Nothing is uploaded. The pictures are stored the way a picture you keep is, and the [warnings above](#reference-pictures) about the card hold for them too.

#### Turn it on or off

- **When you deploy.** The deploy review has a box, **Keep reference pictures at this place**, under what the place shares. It shows the place's choice as it was left, so it is unticked for a new place, and a place you deploy again keeps its choice unless you change it. Two lines under it say what the device will do and that the pictures show your street and stay on the device until you delete them.
- **At any time.** The place in use says "The device keeps reference pictures at this place." or "The device doesn't keep reference pictures at this place.", with **Keep pictures here** or **Stop keeping pictures**.

**Stop keeping pictures** asks "Stop keeping reference pictures at this place?" and says "The device takes no more here." and how many pictures stay. The box **Delete this place's pictures too** is unticked every time you are asked, so deleting the stored pictures is always a choice made then. Turning it off drops every picture the device was waiting to take, and keeps the stored ones unless you ticked the box. A picture the device was taking at that moment is not stored.

Only the place in use can be switched. When you deploy another place, the device stops waiting for pictures at the first one. The first place keeps its choice and its pictures, and the deploy review shows the choice when you deploy it again. The audit log records turning it on or off with the place's id and, when pictures were deleted, how many.

#### What starts a picture

At the place in use, with the choice on, the device starts a picture for a camera whose entry is on when:

- **You deploy the place.** Deploying a place other than the one in use, one deployed before included, starts one for every camera. Deploying the place that is already in use starts one for each camera whose heading changed. Ticking the box for the place already in use counts as turning it on.
- **You turn it on.** Every camera that is on gets one.
- **You save a camera's mounting** with a different heading, tilt, height, distance, or mount. If you answered "No, it is where it was. I measured it better." to [Did the unit move or turn?](#did-the-unit-move-or-turn), the view is the same and nothing starts.
- **A camera's setup changes in Frigate.** Each change that opens a new row in the camera's [setup history](https://docs.trafficmonitor.ai/dev/data-and-payloads/setup-history/index.md) starts one, within a few minutes.
- **You turn a camera's entry on, or add one that is on,** on the [Cameras page](https://docs.trafficmonitor.ai/dev/use/cameras/index.md).

A heading correction on a running deployment, a radar's change, a change to the device's own setup, and a correction of the place's location or time zone start nothing.

One picture waits for each camera at a place. A new start while one waits moves the picture to 10 minutes after that change, keeps its first reason, and starts its counts again. A new start also ends that camera's daylight round, described below, because the round would replace a picture of the old setup with one of the new.

The panel of the place in use has a line for each camera whose picture is waiting:

| Line                                                                                         | What is going on                                                       |
| -------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------- |
| A picture of *camera* is due about 10 minutes after the last change.                         | It waits for its first try.                                            |
| Someone was in view of *camera*. The device tries again every 5 minutes.                     | The last try's pictures showed a person, and were thrown away.         |
| *camera* gave no picture. The device tries again every 5 minutes, for a day.                 | The camera isn't sending, or the device is at its [limit](#the-limit). |
| *camera*'s picture will be taken again between 10:00 and 14:00.                              | A daylight round is waiting.                                           |
| The device stopped trying for a picture of *camera*. Change something, or take one yourself. | It gave up. Keeping a picture of that camera yourself clears the line. |

The page doesn't refresh itself. Load it again to see a waiting picture turn into a stored one.

#### When it is taken

1. **10 minutes after the last change.** The device then asks Frigate whether it is tracking a person, takes the two pictures, and asks again, as [the dialog on the Cameras page does](https://docs.trafficmonitor.ai/dev/use/cameras/#the-people-check).

1. **Once nobody is in view.** With a person in view, the device throws the two pictures away and tries again in 5 minutes. After an hour of that, it stores the next pair whatever it shows, with the mark that pair gets.

1. **When the camera sends nothing,** or the device is at its limit, it tries again every 5 minutes. After a day of that it gives up: the picture stays in the list of what waits, tries no more, and the Status page says so. A camera that starts sending again doesn't restart it. Any new change at that camera starts it again. Keeping a picture of that camera yourself, here or on the Cameras page, clears it, and so does turning the camera's entry off or removing it.

1. **Again in daylight.** A picture stored before 10:00 or from 14:00 on is taken again between 10:00 and 14:00 in the [place's time zone](#set-the-places-time-zone), or the unit's clock's when the place has none. With neither readable there is no second round. The device looks every 5 minutes and, in the window:

   - a pair with nobody in view replaces the picture;
   - a pair that couldn't be checked replaces a picture that was itself marked;
   - a pair with a person in it is thrown away, except on the window's last try, when it replaces a picture that was itself marked.

   The round ends when the window closes, whatever happened, so a camera that sent nothing in the window gets no second one. The replacement says **Taken again in daylight**, and the old picture is deleted. A picture stored inside the window gets no second round, and neither does a replacement.

The wait and the counts of 5 minutes, an hour, and a day run on the time since the unit started, not on its clock, so a clock that jumps when the unit finds the time doesn't move them. The window is read from the clock each time.

A picture's reason says what started it: **The unit was deployed here**, **Pictures were turned on for this place**, **The camera's mounting changed**, **The camera's setup changed in Frigate**, **Taken again in daylight**, or **Kept by an administrator** for one you kept yourself.

#### The marks

A picture the device took has one of the three [marks](#reference-pictures) above, and what to do depends on it:

- **Frigate was tracking a person.** Someone was in view for an hour of tries, so the device stored the pair anyway. Blur them before you share it or leave it out, or delete the picture and [take another](#take-a-reference-picture-here) when nobody is in view. A daylight try may replace it.
- **The device couldn't check for people.** Look closely at both views before you share it. This is the mark on every picture of a unit as installed; see [the people check](#the-people-check-needs-frigates-detection).
- **No mark.** Frigate listed nobody at either question. That is no promise that nobody is in either view, so look at both before you share it.

You look at both views of a picture before any download, whatever its mark; see [Download one picture](#download-one-picture).

#### Restarts

A waiting picture belongs to one power-on of the unit, because what a camera sees can change while the unit is off. When the control app starts, it drops every waiting picture from an earlier power-on. Restarting the control app alone keeps them all.

For the same reason the device never replaces a picture after a shutdown: a daylight round runs only in the power-on that began it. The first picture the device takes of a camera in a power-on in which nobody deployed, turned on, or saved the mounting at this place carries a quiet note under its reason: "The unit restarted before this picture, so it may not show this place." It is plain information, not a warning, and a restart shows nothing on any page by itself. The note is on the first picture of each camera only. A daylight replacement keeps the note of the picture it replaces.

This has a cost. A unit that loses power overnight after an evening deploy keeps its evening picture: the device doesn't take it again in the morning. To get a picture in daylight then, take one yourself from the place's panel, or turn the choice off and on, which starts a new picture for each camera. The evening picture stays until you delete it.

#### The limit

The device takes no more pictures on its own once it stores 200, or when less than 500 MB is free on its card. It deletes nothing to make room, and a replacement in daylight is refused the same way. The take tries again every 5 minutes for a day. The Status page's [**Reference pictures** check](https://docs.trafficmonitor.ai/dev/use/device-health/#the-reference-pictures-check) shows a warning that names the limit, and the Location page lists the pictures so you can delete some. A picture you keep yourself from the Cameras page or here needs only the free space, not a count below 200.

#### The people check needs Frigate's detection

The device asks Frigate whether it is tracking a person, and Frigate answers only while its detection is on for the camera. A unit as installed has detection off, so every picture the device takes is marked **The device couldn't check for people**. The device then keeps the first pair at once, with no hours of waiting for nobody to be in view, and a pair in daylight replaces a picture taken outside it at the first try in the window. Turn on **Frigate detection** in the camera's [settings](https://docs.trafficmonitor.ai/dev/use/cameras/#change-a-cameras-settings) for the check to work. [The people check](https://docs.trafficmonitor.ai/dev/use/cameras/#the-people-check) lists what it can miss.

### Download one picture

**Download** on a picture first opens a review step, **Look at both views before this picture leaves the device**. It says that the picture shows your street and whoever was in view, that anyone who has it can tell where the unit is, and that you should look at both views before you download it. Then it shows both views, each at the full width of the dialog, with the warning for a person or an unchecked picture above them. It has two boxes:

- **Include this place's exact location** puts the place's exact location, as it is now, in the data file. It is ticked when the place has a location and off, with the reason under it, when it has none.
- **I have looked at both views** starts unticked for every picture, every time, and can't be ticked until both views have loaded. If a view doesn't load, close the dialog and open it again. **Download** stays off until you tick it.

Both views have to be looked at because they are two separate pictures from the camera, taken a moment apart. Frigate's check for a person can miss someone far away, half hidden, or in poor light, and someone can walk into one view and not the other.

A download from here is always one picture, never several. It is the same zip as the Cameras page gives for a take: the two pictures, the data file, and the drawing of the zones. A place keeps its history, so it can hold several pictures of one camera, and the newest is the one that shows the zones as they are now. The audit log records each download with the place and the camera, and whether the location was included, never the location itself.

### Delete a picture

**Delete** on a picture asks first: **Delete this picture?** Both views are removed from the device. This can't be undone. Deleting a place deletes its pictures with it.

## Delete a place

Open the place and choose **Delete**, then confirm. The confirmation tells you how many reference pictures go with the place. A planned place is removed from the list. A used place's exact location is deleted with it, and the database keeps the rounded location stored with each of its records. The place's [reference pictures](#reference-pictures) are deleted from the device too, before the place is. Deleting can't be undone.

The place in use can't be deleted. Deploy another place first.

## Export the exact locations

**Export exact locations**, at the end of the page, saves a CSV file with one line for each place: its id, its exact latitude and longitude (empty for a place with no location), its time zone (empty for a place with none), its mark, and when it was added and last changed. It has no descriptions. Use it to match a copy of the database, which holds each place's id and rounded location (or none), with where the device really was, for analysis and mapping.

The page asks first, because the file says exactly where the device has been, and anyone you give it to can match it to the database by place id. To get the exact locations inside a copy of the database instead, see [Download your data](https://docs.trafficmonitor.ai/dev/use/sharing/#choose-the-location-in-the-copy) on the Sharing page.

## Download the database with a location

This download is on the **Download your data** card on the [Sharing page](https://docs.trafficmonitor.ai/dev/use/sharing/#download-your-data). Choose there which location the copy carries: [none, an approximate one, or the exact one](https://docs.trafficmonitor.ai/dev/use/sharing/#choose-the-location-in-the-copy).

## What leaves the device

- A place's description, and the reasons you give for corrections, never leave the device.
- A copy of the database holds the place's id and its location as the database stores it: about a neighborhood, at about 1 km. The exact location isn't in it, unless you chose **The exact location** under **Download your data** on the Sharing page, which adds each place's exact location in a table of its own. **An approximate location** adds an area that holds the device, and **No location** leaves the stored location out of the copy. See [Choose the location in the copy](https://docs.trafficmonitor.ai/dev/use/sharing/#choose-the-location-in-the-copy).
- Data you [share](https://docs.trafficmonitor.ai/dev/use/sharing/index.md) carries the location the server receives, which you choose on the Sharing page under [**Location the server receives**](https://docs.trafficmonitor.ai/dev/use/sharing/#choose-the-location-the-server-receives): no location, an area that holds the device, or the exact location, and only for the place in use. A device that never had a choice recorded sends the location as the database stores it; once the control app has rewritten its sharing settings, at the first load of the Status, Location, or Sharing page, it also sends an area at the database's own size. The exact location goes over `https` only. The file from [**Export exact locations**](#export-the-exact-locations), and the copy from [**Download your data**](https://docs.trafficmonitor.ai/dev/use/sharing/#choose-the-location-in-the-copy) with the exact locations, go where you send them.
- A camera's [reference picture](https://docs.trafficmonitor.ai/dev/use/cameras/#take-a-reference-picture) holds the exact location of the place in use unless you clear **Include this place's exact location**, and the pictures show the street. The zip goes where you send it.
- A [reference picture kept on the device](#reference-pictures), by you or by the device itself, stays on its card. It leaves only in a download you confirmed after looking at both views: the zip of that one picture, or the database copy from the Sharing page with the picture included. The file goes where you send it.
- Data you [share](https://docs.trafficmonitor.ai/dev/use/sharing/index.md) goes to the public map only for the places you chose, once the map is on, each as an approximate location or as its street block (never the exact spot, and an own server gets approximate locations only), and no place is on it until you choose it.
- A correction changes the device's own records only. Copies of the database already downloaded, and data already uploaded, keep the values they had.

To change these values in `config.yml` by hand, see [Edit the location by hand](https://docs.trafficmonitor.ai/dev/configuration/node-red-config/#edit-the-location-by-hand).
