# Share data

A Traffic Monitor shares nothing until an administrator turns it on. The control app's **Sharing** page, in its menu, is where an administrator downloads a copy of the device's data to the computer or phone they are using, and where they set what the device uploads to a server and what goes with it. Everyone who is logged in can see what the device shares and how the server last answered. Only the administrator can download the data or change anything.

The page has four parts, from the top. If the device was found uploading before anyone chose what it shares, a review alert comes first, as described under [After an update](#after-an-update). Then come the **Download your data** card, the table **Who can see where this device is**, and the section **Sharing with a server**, which is closed until you open it. The table says where each receiver of the device's location stands, so you can read it without opening anything. The section holds the form for the server, the access token, and what the device shares, and its header says which server it is, how the server last answered, and whether data is shared, for example "Traffic Monitor's server · Accepted an upload 4 minutes ago · Sharing data". A person who isn't an administrator reads the table and that header, and sees no buttons.

## Download your data

The **Download your data** card is the first thing on the page, and only an administrator sees it. It saves a copy of the device's database on the computer or phone you're using. Nothing is uploaded, and the page works the same whether or not **Share data** is on. The card shows the **Database size**, a control headed **Location in this copy** that sets which location the copy carries, the closed section **What this copy holds**, a box **Include reference pictures** with the number of [reference pictures](https://docs.trafficmonitor.ai/dev/use/location/#reference-pictures) the device stores, such as **Include reference pictures (4 stored)**, and one **Download** button. The box is off whenever the page opens. It is off and greyed, with "No reference picture is stored on this device." under it, when the device stores none. The copy holds pictures only when you tick the box and include them, one at a time, as [Include reference pictures](#include-reference-pictures) describes. Otherwise the copy holds no pictures, and a picture leaves the device only from its place on the Location page, after you look at it.

Choose **Download** and read the question. Its title names the choice: **Download the database without locations?**, **Download the database with approximate locations?**, or **Download the database with exact locations?**. It says what the file holds: everything in the device's database, which is the events, radar readings, and air quality readings it recorded, its deployments, and its watch log and setup history. It says what location the file carries and what it doesn't, and that the file holds no pictures or video, and no passwords or tokens. With pictures included, it names how many in the title and says "no video" instead, and a paragraph says what the pictures are. The part of those words that changes with your choice is in bold. It ends by saying that the device makes a copy first, so the download can take a few minutes to start. Nothing is asked of the device until you choose **Download** in the question; **Cancel** closes it.

The device then makes a consistent copy of the database, so the download starts after a wait, which can take a few minutes for a large database, and the card says so. The copy needs free space about the size of the database, as the [Data export](https://docs.trafficmonitor.ai/dev/ui/database/#download-the-database) page's download does. A copy with **No location**, or with the fifth size (3.4 mi, 5.4 km), needs about twice that while it is made, because the device then writes the copy again so that no location stays anywhere in the file. The device's counting pauses while it does, for about as long again as the wait before it. If the device can't make the copy, the browser has already left the Sharing page and shows a plain text page with the reason instead of a file: go back to the Sharing page, and reload it before you try again. Once a download has started, **Download** and the control stay off until you reload the page, so that a second copy isn't started by mistake while the first is still being made. On a phone joined to the unit's hotspot, see [Phones](https://docs.trafficmonitor.ai/dev/use/wifi-hotspot/#phones) for how downloads save.

### Choose the location in the copy

The database on the device stores each place's location rounded to about 1 km (0.6 mi), or no location for a place that has none. The control sets what a copy carries, and the device's database is never changed by it. Whenever the page opens, the control starts at the [default](#the-default), and shows it as a line above the choices, such as "An approximate location, 0.8 mi (1.4 km), the same as the default". The choices stay hidden until you tick **Different for this copy**, so a copy you take without choosing anything carries the default. Until you change the default, that is the database as it is, an approximate location at the fourth of the five sizes. The box is ticked when the page opens only if the control's value differs from the default. Unticking it puts the default back, even if you had chosen the exact location. The closed section **What this copy holds** is there either way.

- **No location** (under it: "Left out of this copy; this device's database still stores about 1 km, or 0.6 mi."): each place's latitude and longitude are left out. The `lat`, `lon`, and `location_precision` columns of the `deployment` table are empty in every row. Each place's id and time zone stay. The file is named `<hostname>_<time>_tmdb-no-locations.tar.gz` and holds `tmdb-no-locations.sqlite`.
- **An approximate location**: the database as it is, with the table of areas described under [What the copy adds](#what-the-copy-adds): an area for each place that the device has been at and that has a location. Choose the size of the area under **Area size**. The file is named `<hostname>_<time>_tmdb-approximate-locations.tar.gz` and holds `tmdb-approximate-locations.sqlite`.
- **The exact location** (under it: "Whoever receives it has the device's exact spot."): the database as it is, with each place's exact latitude and longitude. Use it when the person who analyzes the data should map it at the real places, and a separate list of places to match by id would be one more step. Its question carries a warning: this copy of the database includes the exact location of each place the device has been at, the database on the device keeps its rounded locations, and you should give the copy only to someone who should know where the device was. The file is named `<hostname>_<time>_tmdb-exact-locations.tar.gz` and holds `tmdb-exact-locations.sqlite`.

The file's name says what it holds, so nobody takes a copy with exact locations for the database you can share. The **Download the database** button on the [Data export](https://docs.trafficmonitor.ai/dev/ui/database/#download-the-database) page saves the database as it is, in a file named `<hostname>_<time>_tmdb.tar.gz`.

An area and the exact location need a place that the device has been at, one marked **In use** or **Used** on the [Location page](https://docs.trafficmonitor.ai/dev/use/location/index.md), that has a location. A planned place doesn't count, because the device was never there. Until there is one, the control says "No place this device has been at has a location yet, so the copy holds the database as it is." in place of the sizes, and the exact choice is off, with "No place this device has been at has an exact location yet." under it. A copy with an approximate location is then the database as it is, with an empty table of areas.

#### Area size

The five sizes are fixed squares of the map, and the copy holds, for each place, the circle that holds the square the place is in. The device is somewhere in the circle, and can be near its edge. The widths are the circles' diameters, shown in both units: miles first if you [chose feet](https://docs.trafficmonitor.ai/dev/use/location/#feet-and-metres) on the Mounting form, metric first if you chose metres. They are for the device's latitude, and shrink the further a device is from the equator, because a degree of longitude gets shorter. For a device at 45.52252, -122.69120:

| Size   | Width           | Area in the copy: its centre and `radius_m` | About how many homes fit in the circle |
| ------ | --------------- | ------------------------------------------- | -------------------------------------- |
| First  | 0.11 mi (170 m) | 45.523125, -122.690625 and 85               | 16                                     |
| Second | 0.21 mi (340 m) | 45.52375, -122.69125 and 170                | 68                                     |
| Third  | 0.42 mi (680 m) | 45.5225, -122.6925 and 340                  | 280                                    |
| Fourth | 0.8 mi (1.4 km) | 45.52, -122.69 and 680                      | 1,100                                  |
| Fifth  | 3.4 mi (5.4 km) | 45.535, -122.695 and 2719                   | 18,000                                 |

- **The fourth size** is the square the database's own rounding names: every place whose rounded location is the same falls in the same square. The copy then holds what the database stores for a place from now on.
- **The first three** are finer than the database's rounding. The question says so: "That is closer than the rounded location the database stores." Give such a copy only to someone who may know where the device is that closely.
- **The fifth** is wider than the rounding. The copy leaves each place's rounded location out, because it is closer than the area, so the area is the only location in the file.

Under the sizes, a made-up street grid shows what a circle of the chosen size takes in: "A made-up street grid, to show the size. About 280 homes fit in a circle 0.42 mi (680 m) across." The count is of the grid drawn there, not of real homes.

#### What this copy holds

The closed section **What this copy holds** shows, once you open it, what the file would hold for the choice, so you can look before you download. Its first line says it in a sentence, such as "Each place's location rounded to about 1 km (0.6 mi), as the database stores it." Under it are the rows for up to three places, the one in use first, and "and 4 more places" for the rest: the `deployment` table's `survey_id`, `lat`, `lon`, and `location_precision`, and the table the copy adds. The place in use is there even when it has no location: its `deployment` rows show with their location empty, and the added table has no row for it. The `deployment` rows are the database's own, so a place that was given its location after it started can show more than one row, each with the location it was stored with. The section asks the device again when you change the choice while it is open, and nothing in it is saved or sent.

### Include reference pictures

A reference picture is two stills of a camera's view, one plain and one with Frigate's zone outlines. Each shows your street and whoever was in view, so a picture leaves the device only after you look at it. Tick **Include reference pictures** under the location control, then choose **Download**. A review opens first, in place of the question.

The review lists every picture the device stores, one closed row each, grouped by place. A group's heading is the place's description, or its id when the place has none. The groups run in the order of their newest picture, and the newest picture is first inside a group. A row's heading shows the camera, the time, why the picture was taken, a warning icon when Frigate was tracking a person, and **Included** once you tick it.

To include a picture:

1. Open its row. The mark's line, both views at the full width of the dialog, and a note about a restart show.
1. Look at both views. They are two separate pictures from the camera, taken a moment apart, so someone can be in one and not the other.
1. Tick **Include this picture. I have looked at both views.** The box can't be ticked until both views have loaded. If a view doesn't load, the box stays off: close the review and open it again.

Each row is opened and ticked by hand because the tick is the only step between a stored picture and its leaving the device. No picture starts ticked, not even one with a person in it, and no control ticks several at once. A closed row loads no picture, so a device with many pictures loads only the ones you open. Closing the review, or opening it again, clears every tick.

A line says how many are included, such as "1 of 4 included". **Continue** is off while it is 0. Choose it, and the question follows, with its title naming the count of pictures. Nothing leaves the device until you choose **Download** in that question.

For a copy with an approximate location or none, the review says, above the list:

> These pictures show the street. Whoever has them may be able to tell where the unit is, whatever location the copy carries.

A picture's data file holds the place's exact location only in a copy with exact locations. In a copy with an approximate location or none, its `location` is empty, but the pictures themselves still show the street.

The archive then holds a folder, `reference-pictures`, and the database. The folder has four files for each picture you included, named as in [the zip of one picture](https://docs.trafficmonitor.ai/dev/use/cameras/#take-a-reference-picture): `<name>_clean.jpg`, `<name>_zones.jpg`, `<name>.json`, and `<name>_zones.svg`. The archive's name ends `-with-pictures`, and the database inside keeps its name:

| Copy                    | The file                                                            |
| ----------------------- | ------------------------------------------------------------------- |
| No location             | `<hostname>_<time>_tmdb-no-locations-with-pictures.tar.gz`          |
| An approximate location | `<hostname>_<time>_tmdb-approximate-locations-with-pictures.tar.gz` |
| The exact location      | `<hostname>_<time>_tmdb-exact-locations-with-pictures.tar.gz`       |

The audit log records the download with how many pictures it held, and never which. A picture that is in a copy you saved stays on the device too; delete it on the [Location page](https://docs.trafficmonitor.ai/dev/use/location/#delete-a-picture) when you no longer need it there.

When the device refuses, or the pictures are gone

The device prepares the chosen pictures for an hour. Deleting a picture or a place removes every picture waiting for a download at once, so a download that was waiting needs to be started again. The card shows the device's message and starts nothing when:

- A picture you included is gone: "A picture you included is no longer on the device. Reload the page and choose again."
- There is too little free space: "There isn't enough free space on the device to prepare the pictures for this download."
- Two pictures would have the same file name: "Two of the pictures you included would have the same file name. Leave one of them out."
- Node-RED on the device is older than the control app, as during a software update: "The download wasn't started. Node-RED on this device is older than the control app and can't add pictures. Finish the software update, or download without pictures."

If the hour passes, or the control app restarts, before the browser fetches the file, the browser shows a plain text page: "The reference pictures for this download are no longer waiting on the device. Start the download again from the Sharing page."

If a picture or place is deleted, or the hour ends, while the device is still making the copy, the browser reports a failed download instead. Start the download again.

### What the copy adds

A copy with an approximate or an exact location is the database as it is, with two more things in it, one table and one view:

| Copy        | Table                                                                                                                                                        | View                                                                                                                                                                     |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Approximate | `survey_approximate_location`: one row for each place, with its id, the centre of its area as `lat` and `lon`, and the area's radius in metres as `radius_m` | `deployment_approximate`: the `deployment` table with three more columns, `approximate_lat`, `approximate_lon`, and `approximate_radius_m`, from the place the row names |
| Exact       | `survey_exact_location`: one row for each place, with its id and its exact latitude and longitude                                                            | `deployment_exact`: the `deployment` table with two more columns, `exact_lat` and `exact_lon`, from the place the row names                                              |

A copy with no location has neither. In a copy with an approximate location at the fifth size, the `deployment` table's `lat`, `lon`, and `location_precision` are empty, as in a copy with no location, and the area is the only location in the file. In every other copy the `deployment` table itself is not changed. Its `lat` and `lon` still hold the location rounded, about 1 km (0.6 mi), as it was stored with each row, so a script that reads them gets the rounded location from every file, and an exact point can't be picked up by mistake. To list where the device was and when, with each deployment's sensor, start, end, and exact point:

```
SELECT sensorName,
       datetime(entryStartDateTime / 1000, 'unixepoch') AS started,
       datetime(entryEndDateTime / 1000, 'unixepoch') AS ended,
       exact_lat, exact_lon
FROM deployment_exact
ORDER BY entryStartDateTime;
```

For a copy with approximate locations, ask the same of `deployment_approximate` and give the area's `approximate_lat`, `approximate_lon`, and `approximate_radius_m`:

```
SELECT sensorName,
       datetime(entryStartDateTime / 1000, 'unixepoch') AS started,
       datetime(entryEndDateTime / 1000, 'unixepoch') AS ended,
       approximate_lat, approximate_lon, approximate_radius_m
FROM deployment_approximate
ORDER BY entryStartDateTime;
```

The times are in UTC, and `ended` is empty for a deployment that is still running. A place has one exact point and one area, so each covers every place the device has been at, past ones included, and not only the one in use.

The table holds the places the device has been at that have a location, and that the `deployment` table names. A planned place is never in it, and neither is a place the database doesn't name. The view's added columns are empty for:

- A place with no location.
- A place the control app no longer has, because you deleted it.
- A deployment from [before any place was recorded](https://docs.trafficmonitor.ai/dev/use/location/#the-location-page), which names no place.

A [correction](https://docs.trafficmonitor.ai/dev/use/location/#correct-a-wrong-location-or-heading) shows in the copy as corrected: the place has one point, and a corrected place has the new one, with its rows' rounded location corrected the same way, and its area is the one for the new point. A copy you downloaded earlier keeps the values it had, so two copies of the same device can differ, and the newer one is right. The copy doesn't hold the record of corrections.

The database on the device is unchanged: it never holds either table or view, and the **Download the database** button on the Data export page still saves rounded locations only. The device removes its working copy when the download ends, and a copy that leaves a location out holds no trace of it in the file's free space. The file you saved with an exact location says where the device was, so give it only to people who should know. The `survey_exact_location` table holds what the [`exact_location`](https://docs.trafficmonitor.ai/dev/data-and-payloads/data-overview/#the-location-in-a-database-copy) attribute holds when the server receives the exact location, and `survey_approximate_location` holds what the `approximate_location` attribute holds for an area.

## Who can see where this device is

The table under the download has one row for each receiver of the device's location, with what that receiver gets:

- **By default** is the [default](#the-default), with a **Change** button for an administrator.
- **A copy you download** says "The same as the default; chosen again at each download", because the download's control starts at the default each time the page opens and the choice is never saved.
- **Traffic Monitor's server**, **Your own server**, or **A server** (when none is chosen) says what the server receives:
  - With sharing off, it says "Not sharing".
  - With a location chosen for the server, it says the choice, and adds ", the same as the default" when the two are the same choice. When the server's area and the default's are different sizes and the page has no width to show for the server's, it says "An approximate location, a smaller area than the default" or "An approximate location, a larger area than the default". A person who isn't an administrator never sees the widths, and nobody does before a place has a location.
  - With sharing on and no location chosen for the server, it says "The location as the database stores it; not chosen yet".
  - For an exact choice on a server reached over http, it says "The location as the database stores it; the exact location goes over https only", because the exact location is sent over https only.
- **The public map** says "Not live yet" until a release opens the map. After that it says "Not shown" while sharing or the map's box is off, and once the map is on, "On; no place is shown yet", "1 place shown", or "[n] places shown", with ", [k] not listed" when the map's list leaves some of the chosen places out (see [Show places on the public map](#show-places-on-the-public-map)). Under it, once the map is live, the table says "Each place is set on the Location page." Everyone who is logged in reads the same row.

Under the table, the page says "A later change doesn't take back what was already sent." and, once a release opens the public map, "A copy of your data can be matched to its place on the public map by its counts." The second says that whoever has a copy of your data, and sees the public map, may be able to tell which place on the map the copy belongs to by comparing the copy's counts with the map's, whatever location the copy carries. The table only reports. Each choice is made where it applies: the download, the form in the section below, and the default's dialog.

### The default

The default is the location the device offers first, wherever a location leaves it. It is one setting for the whole device. It is **No location** or **An approximate location** of one of the five sizes. It is never the exact location: you choose the exact location where it applies, for a download or a server, and nowhere else. It starts as an approximate location at the fourth size, which is the location as the database stores it.

To change it, an administrator chooses **Change** in the table's first row. The dialog **Default location** holds the same choices as the download, without the exact one, and says "A download and a newly chosen server start here. Changing it doesn't change what a server receives now." and "The exact location is never a default: you choose it where it applies."

The default is used in two places. The download's control starts at it whenever the page opens. The server's control in the form starts at it when no location is chosen for the server, such as a new server or an upload turned on again, and goes back to it when you change the server on the form. Nothing else reads it.

Changing the default changes nothing that was already chosen. A server that has a location chosen keeps it, and a server whose choice was the same as the default shows its own choice, without "the same as the default", once the default is different. A device with sharing on and no location chosen for the server keeps sending the location as the database stores it until an administrator saves the form, whatever the default is. While that is so, the form says: "Not chosen yet. Until you save, the server receives the location as the database stores it." A default of **No location** therefore doesn't take the location out of what the server receives: choose No location for the server on the form and save.

A choice coarser than the database's own size, such as No location, isn't kept when the upload is turned off and on again: the server's control comes back at the default. To keep No location when sharing is turned off and on again, make No location the default.

## Choose the server

| Server                          | What differs                                                                                                                                                                                                                                                                                                                                                     |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Traffic Monitor's server**    | Already chosen on a device that has no server yet. Before you turn sharing on, or add a choice to it, you read the notice that says what is done with the data. The public map shows each place as an approximate location or as its street block.                                                                                                               |
| **Your own ThingsBoard server** | You give its host, its protocol (`https` or `http`), and, if it isn't on the standard port, its port. The notice doesn't apply to it. The public map box is offered for it too, and each place can be shown as an approximate location only. Once data leaves the device, it's your responsibility to make that server honour the choices you make on this page. |

Changing the server starts its choices again: the location the server receives goes back to the [default](#the-default), the public map is turned off, and every place's choice for the map is cleared. Each choice is given for one server, so make them again for the new one. When the server in use has a location choice, the map on, or a place shown on the map, the page asks first: "Changing the server starts its choices again, and each place's choice for the public map." Changing back to the old server doesn't bring its choices back.

## Set the access token

The server gives each device an access token. Open the section **Sharing with a server**, enter the token in **Access token**, and choose **Save token**. The page says "Set." or "Not set." and nothing else about the token: it never shows any part of it back, not even its last characters. A token takes letters, digits, and `. _ ~ -`, and is up to 256 characters long.

Saving the token restarts Node-RED, which takes about thirty seconds. The device counts nothing while it restarts. **Share data** can't be ticked until a token is set.

## Choose what the device shares

The form is in the section **Sharing with a server**. Open it by choosing its header, or by following the Status page's link to the token. The section stays open while you work in it and while the page reads the device's answer again after a save. Under **What this device shares** are two boxes, **Share data** and **Show this device on the public map**, and, between them, a control headed **Location the server receives**. Each box starts off, is ticked on its own, and is turned off in the same place: untick it and choose **Save**. **See an example** under a box shows what is sent, with made-up values. The location is one choice for the device, for the server in use, and it never starts at the exact location.

| Choice                                 | What it sends                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          | What it doesn't send                                                                                                                                                                                                                                                                                                                                                                                                               |
| -------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Share data**                         | Each [event](https://docs.trafficmonitor.ai/dev/data-and-payloads/events-payload/index.md) with its speed and direction and how long it [stood still and spent in each zone](https://docs.trafficmonitor.ai/dev/data-and-payloads/events-payload/#time-stopped-and-time-in-each-zone), the [radar](https://docs.trafficmonitor.ai/dev/data-and-payloads/radar-payload/index.md) and [air quality](https://docs.trafficmonitor.ai/dev/data-and-payloads/air-quality-aq-payload/index.md) readings, every five minutes whether each camera and radar was working (the [watch log](https://docs.trafficmonitor.ai/dev/data-and-payloads/watch-log/index.md)), the device's [setup history](https://docs.trafficmonitor.ai/dev/data-and-payloads/setup-history/index.md) whenever it changes (its software versions, which detection model is running, by its fingerprint, type, and size, and each camera's detection settings, with the shape of every mask and of every zone that is on, and the names you typed for those zones; and each radar's model, hardware revision, firmware version, when it was made, and the settings it runs with, among them the angles that correct its speeds, never its serial number), and its [device ID](https://docs.trafficmonitor.ai/dev/data-and-payloads/data-overview/#the-device-id). With them goes the place's id, the time zone you set for the place, which is sent also when no location is stored, and how each sensor is mounted: the way it faces and, when you have recorded them, its tilt, height, the distance to the centre of its view, and its usual mount; for a radar, its angle into the road and the lanes and their width; and for a radar or camera, whether the view takes in an intersection. Where the device is goes only as the location control below says. Only the fields on the list of what is shared are sent, so any other column of a deployment stays on the device. Turning this off stops every upload. | Images, video, plate reads, where an object was in the camera's picture (its [path](https://docs.trafficmonitor.ai/dev/data-and-payloads/object-paths/index.md) and where its boxes were), the device's name on the network, the rest of the device's settings, its Wi-Fi details, the descriptions you give places, a detection model's title and file name, the name of a Frigate profile, and the Raspberry Pi's serial number. |
| **Location the server receives**       | One of three choices for where the device is, described under [Choose the location the server receives](#choose-the-location-the-server-receives). It needs **Share data**.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | Any place but the one in use.                                                                                                                                                                                                                                                                                                                                                                                                      |
| **Show this device on the public map** | Each place you choose, as an approximate location or, for Traffic Monitor's server, as its street block. You choose each place when you deploy it, and can change it on the Location page. It needs **Share data**, and it's offered for both kinds of server. The box says **Not live yet** until a release opens the map.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | A place you haven't chosen, and the exact spot of any place: a street block is worked out by the server and shows the block, never the spot.                                                                                                                                                                                                                                                                                       |

The Share data box says: "Counts, speeds, radar and air-quality readings, and whether each sensor was working. Turning this off stops all uploads."

For Traffic Monitor's server, the page requires you to read the notice, and to tick **I've read the notice**, when a save turns **Share data** on, switches to Traffic Monitor's server, turns the public map on, or chooses a location more exact than the one in force. The order, from the least exact: no location; an approximate location at the fifth, fourth, third, second, and first size; the exact location. With no choice in force, the fourth size counts as the one in force. A save that only keeps, coarsens, or turns off a choice never requires it. When the notice changes, the device keeps sharing as you set it, and, while **Share data** is on, the page offers **I've read the notice** until someone ticks it and saves. Ticking it and choosing **Save** records your choices under the new version, and the Status page stops asking. A choice you make more exact after the change waits for you to read it.

### Choose the location the server receives

The control has the same three choices as the [download](#choose-the-location-in-the-copy), and shows the same widths. It starts at the choice in force for the server, and, with none, at the [default](#the-default). When the control's value is the default, it shows a line such as "An approximate location, 0.8 mi (1.4 km), the same as the default" and hides the choices until you tick **Different for this server**. The box is ticked at the start only when the value differs from the default. Turning **Share data** off, or changing the server, puts the control back at the default. While **Share data** is off, the control is off, with "Turn on Share data first." Under it, when a choice is in force, the page says when: "Chosen 3 minutes ago."

With the upload on and no choice in force, the form says "Not chosen yet. Until you save, the server receives the location as the database stores it." The note is hidden while the form's own **Share data** box is unticked.

- **No location** (under it: "Sent without coordinates; this device's database still stores about 1 km, or 0.6 mi."): the latitude, longitude, and location precision of every deployment row are sent empty, and nothing else says where the device is.
- **An approximate location**: choose the size of the area under **Area size**. The server receives an area of that size for the place in use, and under the sizes the page says: "The server receives an area this size for the place in use. The device is somewhere in it, and can be near its edge. Widths are for this device's latitude." The area is the circle that holds the square the place is in, described under [Area size](#area-size).
- **The exact location** (under it: "Whoever receives it has the device's exact spot."): the place in use's exact point, with its id, besides the rounded rows. It goes over `https` only. For an own server over `http`, the choice is off, with "The exact location is only sent over https." under it; a device that already has it chosen can still leave it.

What each choice sends, for a device at 45.52252, -122.69120. A deployment row's `lat`, `lon`, and `location_precision` mean the same in every case: the location rounded to about 1 km (0.6 mi), as the database stores it, or empty. The area is sent as `approximate_location`, with the place's id, the centre of the area as `lat` and `lon`, and `radius_m`, half its width.

| Choice                                    | The deployment rows                         | Sent beside them                                       |
| ----------------------------------------- | ------------------------------------------- | ------------------------------------------------------ |
| No location                               | Empty                                       | Nothing                                                |
| Approximate, first size, 0.11 mi (170 m)  | As the database stores them: 45.52, -122.69 | The area: 45.523125, -122.690625 and 85                |
| Approximate, second size, 0.21 mi (340 m) | As stored                                   | The area: 45.52375, -122.69125 and 170                 |
| Approximate, third size, 0.42 mi (680 m)  | As stored                                   | The area: 45.5225, -122.6925 and 340                   |
| Approximate, fourth size, 0.8 mi (1.4 km) | As stored                                   | The area: 45.52, -122.69 and 680                       |
| Approximate, fifth size, 3.4 mi (5.4 km)  | Empty                                       | The area: 45.535, -122.695 and 2719                    |
| The exact location                        | As stored                                   | The exact point, to five decimals: 45.52252, -122.6912 |

- **The fourth size** is the square the database's own rounding names, so the server gets, with the rows as stored, the area that says what the rounding means. It is also what a device sends that never had a choice recorded.
- **The first three** are finer than the database's rounding. Give them to a server whose owner may know where the device is that closely.
- **The fifth** is wider than the rounding, so the rows go without their location: the area is the only location the server gets.
- Nothing in a choice changes the database on the device.

Two notes appear under the control when they apply. While the place in use has no location, the page says: "Nothing is sent until the place in use has a location." And when no place the device has been at has a location, in place of the sizes it says: "No place this device has been at has a location yet, so no area is sent." Another place's area or exact point is never sent.

#### What is sent

The closed section **What is sent**, under the control, shows what the server would be sent of the location for the choice on the form, so you can look before you save. Open it: the device reads the open deployment rows of the place in use and shows a sentence, then the values as JSON, with this device's own numbers. It asks again when you change the choice while it is open, and nothing in it is saved or sent. The sentences are:

| Choice                           | The sentence                                                                                                                       |
| -------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| No location                      | "This place's data, with no latitude or longitude."                                                                                |
| First, second, or third size     | "This place's location rounded to about 1 km (0.6 mi), and a 0.42 mi (680 m) area that holds the device." (with that size's width) |
| Fourth size                      | "This place's location rounded to about 1 km (0.6 mi), as the database stores it."                                                 |
| Fifth size                       | "A 3.4 mi (5.4 km) area that holds the device, and no rounded location."                                                           |
| The exact location               | "This place's location rounded to about 1 km (0.6 mi), and its exact location."                                                    |
| No location for the place in use | "The place in use has no location, so none is sent."                                                                               |

The JSON holds a row for each sensor that is on, by its name, with its `lat` and `lon`, and the `survey_id`; beside them it holds the area, or the exact point. It shows the choice as Traffic Monitor's server would receive it, over `https`, so the exact point is in it whenever you pick the exact location and the place in use has a location. If the device can't read its rows, the section says why, and the rest of the form works.

The exact location is for you to give or keep

The database stores the location rounded, and the **Download the database** button on the [Data export](https://docs.trafficmonitor.ai/dev/ui/database/#download-the-database) page saves it as it is, so that file carries the rounded location only. The download on this page carries what you choose under **Location in this copy**: no location, an area that holds the device, or the exact location, which is in a copy only when you choose it. The exact location leaves the device in four ways, each your choice: the server receiving it, when you choose **The exact location** under **Location the server receives**; the copy of the database from [**Download your data**](#choose-the-location-in-the-copy) with **The exact location** chosen; the file from [**Export exact locations**](https://docs.trafficmonitor.ai/dev/use/location/#export-the-exact-locations) on the Location page; and a [reference picture](https://docs.trafficmonitor.ai/dev/use/cameras/#take-a-reference-picture) with the box **Include this place's exact location** ticked. The first goes to the server you chose, the others to whoever you give the file to. The pictures you [include in a copy](#include-reference-pictures) show the street whatever location the copy carries.

### Show places on the public map

The public map isn't live yet

Until a release opens the map, the box **Show this device on the public map** says **Not live yet** and can't be ticked, and nothing below appears on your device: the Location page and the deploy review say nothing about the map, and the table's row says "Not live yet". This section describes what you will see once it is. A picture on this page that shows the map as on says so in its caption.

The public map has one mark for each place you choose. The device gives the map a place only when you choose it, and never as the exact spot.

To turn it on, tick **Share data** and then **Show this device on the public map**, and choose **Save**. For Traffic Monitor's server you read the notice first, as [above](#choose-what-the-device-shares). The box's own sentence says what you give: for Traffic Monitor's server, "Each place you choose, as an approximate location or as its street block. You choose them on the Location page.", and for your own server, "Each place you choose, as an approximate location. What your server does with it is up to you." Your server gets the approximate location only: its control has no exact choice, and what the server does with it is the server's business.

Under the box, the form opens the choice for the place in use, headed with the place's description (or **No description**, or **The place in use** when the device couldn't list its places). It is the same control as the one for the location the server receives, headed **Public map**, with three choices:

- **No location** (under it: "This place isn't on the public map. The server still receives what you chose for it."): the place is left off the map. What the server receives for the place doesn't change.
- **An approximate location**, with the five sizes at this place's latitude: "The map shows a circle this size. Your device is somewhere in it, and can be near its edge." The circle is the one described under [Area size](#area-size), and a made-up street grid under the sizes shows what it takes in.
- **The exact location**, for Traffic Monitor's server only: "On the public map, Roadway Biome shows the street block, never the exact spot. Its server works the block out, and a block can take a while to appear. To see it or have it corrected, contact Roadway Biome." Under it, "If no block can be shown:" and the five sizes: the size of the circle the map shows until the server has worked the block out, or when it can't. It is greyed unless the server receives the exact location (see below).

For Traffic Monitor's server, beside the choices the form says: "An approximate location shows this place's counts and no street. The exact location names the street, shows the road's details such as its speed limit, and is what a neighbour looking for their street will find." With no place in use it says "No place is in use, so nothing shows yet. You choose each place when you deploy it."

A place can't show more exactly than the server receives, and the form shows why instead of hiding the choices. What the server receives is the control just above, so here the reasons stand on their own; on the Location page the same reasons carry a link, **Change what the server receives**, to this page.

- A size finer than the area the server receives is greyed, with "The server receives a larger area, so the map can't show a smaller one."
- The exact choice is greyed, with "The server doesn't receive the exact location.", unless the server receives the exact location.
- When the server receives no location, both the approximate and the exact choice are greyed, with "The server doesn't receive a location." Only **No location** is left.

The control follows the server's choice as the form has it, saved or not. If you change the server's choice to a coarser one, the place's choice moves with it and the form says so: "The place's choice changed to match what the server receives." The note stays until you pick the place's choice yourself or the form is saved. Making the server's choice finer leaves the place's choice where it was. A place's choice starts where the device says it should: the choice the place had, or, after the server has been changed, the [default](#the-default) held to what the server receives. It never starts at the exact location unless the place was shown that way before.

Under the control, the closed section **What the public map is given** shows, once you open it, the entry the map would be given for this place with the choice as it stands, or "Nothing about this place." It asks the device when you open it and when you change the choice while it is open, and nothing in it is saved or sent. While the form is changing the server, it says "Save the new server first to see what the public map is given." and asks nothing, because the device can only say what it would send to the server it has saved.

Only the place in use is chosen here. Every other place is chosen when you deploy it and from its panel on the [Location page](https://docs.trafficmonitor.ai/dev/use/location/#how-a-place-shows-on-the-public-map). **Save** sends the place's choice with the rest of the form, and a place that was deployed since the page loaded is never given the choice meant for the one before it: the page says "The place in use changed. Reload the page and try again." and reads the device again before you choose.

#### When a save changes other places

Changing what the server receives, or turning the map on, can change what the map shows for places other than the one in use. A choice finer than the server now receives can't be kept, and a place you chose before and that the server wasn't receiving can come back. When a save would do that, the device answers first and the page opens the question **This changes what the public map shows**, with a line for each kind of change that applies. For a count of 1 the first reads "1 place you chose before will show again.":

- "[n] places you chose before will show again."
- "[n] places' areas become [size], the size the server receives." The size is its width in both units, such as "3.4 mi (5.4 km) across".
- "[n] places shown as their street block are turned off, because the server won't receive the exact location."
- "[n] places are turned off, because the server won't receive a location.", in place of the line above when you choose **No location** for the server, because then every place shown goes, areas too.

**Save** makes the change, and **Cancel** leaves the form as it was and saves nothing. A save that turns the map off changes no place's choice, so turning it on again brings them back as they were, unless the server was changed in between, which starts every choice again.

#### How many places the map shows

The map lists at most 200 places, the place in use first and then the places the device has used, the ones changed most recently first. A place chosen to show that the list leaves out stays chosen, and the table's row says how many: with 14 places chosen and 2 of them left out, it reads "12 places shown, 2 not listed". A place with no location, or one the map can't use, is never listed. The [Location page](https://docs.trafficmonitor.ai/dev/use/location/#how-a-place-shows-on-the-public-map) says so beside the place.

## What the server already has

Turning a choice off stops the device sending. What the server already received stays there. To ask for it to be deleted, use the email address in the notice (for Traffic Monitor's server) or ask the operator of your own server.

## Check that the server gets the data

The server's status, which is the middle part of the header of **Sharing with a server**, and the **Sharing server** check in the Apps group of the [Status page](https://docs.trafficmonitor.ai/dev/use/device-health/#the-status-page), say how the server last answered. The device checks again after a save while it waits for the first upload. The control app never contacts the server itself: Node-RED records how each upload went.

| Status                           | Meaning and what to do                                                                                                                                                                                                                            |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Off                              | Nothing is uploaded.                                                                                                                                                                                                                              |
| Waiting for the first upload     | Sharing is on and no upload has been sent since the settings loaded. The device sends its [watch log](https://docs.trafficmonitor.ai/dev/data-and-payloads/watch-log/index.md) every five minutes.                                                |
| Accepted an upload 4 minutes ago | The server is taking the data.                                                                                                                                                                                                                    |
| No upload accepted for a while   | The server hasn't accepted an upload for more than 20 minutes. Check the device's internet connection on the [Network page](https://docs.trafficmonitor.ai/dev/use/wifi-hotspot/#the-network-page).                                               |
| Can't be reached                 | The device couldn't reach the server. The device keeps counting and recording, and an upload that fails isn't sent again, so the server misses what the device sent while it was offline. This is a warning, because an offline device is normal. |
| Refused the token                | The server doesn't accept this device's token. The Status page's **Check the token** link opens the token's section. This is a problem.                                                                                                           |
| Refused an upload                | The server turned down what the device sent. Ask the server's operator. This is a problem.                                                                                                                                                        |
| Answered with an error           | The server had an error. This is a warning; it usually passes. If it doesn't, ask the operator.                                                                                                                                                   |
| Not known                        | Node-RED isn't answering, so the status isn't known. See the Node-RED check in the Apps group.                                                                                                                                                    |

The **Sharing** check, in the Configuration group, says what is shared in one of four sentences: "Not sharing.", "Sharing data, with no location.", "Sharing data, with an approximate location.", or "Sharing data and the exact location.", and adds "The public map is on." when it is. It's a warning, with a **Review sharing** link, when the page needs a look: after an [update](#after-an-update), when no one has read the notice yet or it has changed, or when the [`sharing` block](https://docs.trafficmonitor.ai/dev/configuration/node-red-config/#sharing) in `config.yml` has a value the device ignores. Opening the Sharing page and choosing **Save** rewrites that block.

## After an update

A device that already uploaded before it had these choices keeps uploading, with the location as the database stores it: in the control's words, an approximate location at the fourth size, though no choice is recorded. Nothing finer is sent until an administrator chooses it. The first time someone opens the Status, Location, or Sharing page, the control app adds a `sharing` block to `config.yml` that records this, with the public map off. Node-RED reloads its settings once when that happens. A development build that has an older `sharing` block, one with an `exact_location` key and no `rounded_rows`, is rewritten at that first page load, and until then its rows go without coordinates; no released device has such a block. The Status page shows **Review sharing** until an administrator chooses **I've reviewed this** on the Sharing page or saves the page. Until an administrator ticks **I've read the notice** and saves the page, the Sharing check also says so.

The device doesn't upload its settings files, and the legacy dashboard has no Backup & Restore section. To keep a copy of your settings, see [Back up the device](https://docs.trafficmonitor.ai/dev/use/backup/index.md).

An old `config.yml` that still has the placeholder server `tb.server.com`, with the upload off, gets Traffic Monitor's server when the installer runs.

## What the installer's `-f` does to sharing

Running the installer with `-f` writes a fresh `config.yml` with the upload off and no `sharing` block, so every choice is turned off, and none is restored afterwards. The access token stays, because the device keeps it with its other secrets. Turning the upload back on by editing the file shares the rounded location, as the database stores it, and never a finer one, whether or not anyone opened a page in between: the exact location, an area finer than the database's rounding, and the public map are never turned on from the file. The control app then writes the `sharing` block back with the location at the database's size and the map off. Choose them again on this page.

## Where it's stored

The page writes the server and the choices to [`config.yml`](https://docs.trafficmonitor.ai/dev/configuration/node-red-config/#thingsboard), and keeps a record of each choice, with when it was made and which notice it was under, in the control app's own database. The `config.yml` copy is what Node-RED reads, so a choice you make by editing the file has no effect.
