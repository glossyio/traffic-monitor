# config.yml settings

The Traffic Monitor's own settings live in `/opt/traffic-monitor/node-red-tm/config/config.yml` on the device. The installer writes it from [this template](https://github.com/glossyio/traffic-monitor/blob/main/container/node-red-tm/config/config.yml.j2) on the first install and leaves it alone afterwards, unless you run the installer with `-f`.

The Traffic Monitor reads the file again whenever you save it, so changes take effect without a restart. If the file has a YAML error, it keeps the previous settings until the service restarts, and after a restart it has no settings at all until you fix the file.

Keep the three top-level sections (`thingsboard`, `deployment`, `sensors`) in the file. The file has no time settings: you set the device's time zone on the [Date and time](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#the-date-and-time-page) page, or with the installer's `-z` option, and an installer run without `-z` leaves it as it is. A `time` section left from an older install is ignored. The Default column below shows the values the template writes. A setting that's missing from the file behaves differently in a few cases:

- A camera or radar without `enabled` is off.
- A camera without `frigate_camera` is the Frigate camera with the same name as its entry.
- A radar without `speed_unit`, `speed_min`, or `magnitude_min` uses the default in the table below, and one without `opt_api_commands_array` gets no extra commands.
- ThingsBoard without `host` stays off.
- A device without a `sharing` section shares the rounded location only.
- A camera whose `camera_radar` names a radar that isn't in the file records its events without a radar, and Node-RED logs a warning. On a device without a radar, remove `camera_radar` or keep the radar's entry with `enabled: false`.

## thingsboard

Uploads events, readings, and device telemetry to a [ThingsBoard](https://thingsboard.io/) server. The control app's [Sharing page](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/index.md) writes `enabled`, `host`, `protocol`, and `port`, so you rarely edit them here. See [MQTT and ThingsBoard](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/integrations/index.md).

| Setting    | Type              | Default                                                                | Meaning                                                                                                                          |
| ---------- | ----------------- | ---------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `enabled`  | `true` or `false` | `false`                                                                | Turn the upload on.                                                                                                              |
| `host`     | text              | `tb.roadwaybiome.com` (Traffic Monitor's server, set by the installer) | The server's hostname. If it starts with `http://` or `https://`, that is used and `protocol` is ignored. Required when enabled. |
| `protocol` | `http` or `https` | `https`                                                                | How to reach the server.                                                                                                         |
| `port`     | number            | none                                                                   | Set it only if the server isn't on the standard port for the protocol.                                                           |

The device's access token isn't in this file. Set it on the Sharing page's [Access token](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/#set-the-access-token) section; it's kept with the device's other secrets.

## sharing

What the device shares, and for which server. The control app's [Sharing page](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/index.md) writes this section when an administrator saves it, and Node-RED reads it. A choice made here by hand has no effect, so you never need to edit it.

| Setting                | Type                                               | Meaning                                                                                                                                                                                                                                                                                                                                     |
| ---------------------- | -------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `target`               | `maintainer` or `own`                              | Whether the choices were made for Traffic Monitor's server or for an operator's own.                                                                                                                                                                                                                                                        |
| `host`                 | text                                               | The server the choices were made for. They count only while `thingsboard.host` is the same server.                                                                                                                                                                                                                                          |
| `location`             | `none`, `approximate`, or `exact`                  | The location the server receives: none, an area that holds the device, or the exact location, which goes over `https` only. It is `approximate` when no choice is in force.                                                                                                                                                                 |
| `rounded_rows`         | `true` or `false`                                  | Whether the deployment rows go with their rounded location, as the database stores it. It is `false` for no location and for the widest area size, which sends the area alone. With `location` `none`, the rows go without a location whatever this says.                                                                                   |
| `approximate_location` | `survey_id`, `lat`, `lon`, and `radius_m`          | The area that holds the place in use, which goes to the server when `location` is `approximate`. The control app works it out from the `deployment:` block below and writes it in the same save as a deploy or a correction. It is empty while the upload is off, when `location` isn't `approximate`, and while the place has no location. |
| `public_map`           | `true` or `false`                                  | Whether the device is shown on the public map.                                                                                                                                                                                                                                                                                              |
| `public_places`        | a mapping, empty while the map is **Not live yet** | The places an administrator chose to show on the public map, each an area or a block, by place id. The control app writes it, and a hand edit is written back.                                                                                                                                                                              |
| `notice_version`       | text                                               | The version of the sharing notice the choice was made under. `own-server` for an operator's own server, where the notice doesn't apply, and `pre-consent` for an upload that was on before any choice was recorded.                                                                                                                         |

The block has these eight keys and no others: `exact_location`, which an earlier development build wrote, is no longer a key, and the control app removes it. A value that isn't one of a key's own reads as that key's coarser one: `location` as `none`, `rounded_rows` as `false`, no area, no map, and no place.

A missing `sharing` section means the device shares the rounded location only, as the database stores it, and no map. When the upload is on, the control app writes the section back, and withdraws a choice finer than that and the map, even if they were chosen before the section went missing. A section with a missing key reads each missing key as its coarser value. The installer's `-f` leaves the section out; see [What the installer's `-f` does to sharing](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/#what-the-installers-f-does-to-sharing).

## deployment

Where the device is. Every event and reading is stored with a deployment id that points at these values. The control app's [Location page](https://docs.trafficmonitor.ai/v0.8.0/use/location/index.md) writes them when you claim the device, deploy it to a place, or correct a value, so you rarely edit them here. All of them are optional.

| Setting       | Type                                                  | Default | Meaning                                                                                                                                                                                                                                                                                                |
| ------------- | ----------------------------------------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `survey_id`   | `<8 lower-case hex digits>-si`, such as `3f9a1c2e-si` | empty   | The place in use, with no coordinates in it. The Location page writes it. Each device makes its own ids, and two devices never need to share one. Upper case is folded to lower case; an id in any other form is ignored and logged as an error.                                                       |
| `lat`         | decimal degrees, such as `45.52252`                   | empty   | Latitude of the place in use, optional, with five decimal places at most. The database stores it rounded to 2 decimal places, about 1 km; this file and the control app keep the exact value.                                                                                                          |
| `lon`         | decimal degrees, such as `-122.69120`                 | empty   | Longitude, optional, with the same rules as `lat`. Set both or neither: a row with only one gets neither.                                                                                                                                                                                              |
| `timezone`    | a time zone name, such as `America/New_York`          | empty   | The place in use's time zone, recorded with its deployments, also when no location is stored. The control app writes it from the zone you set for the place, and puts it back when it differs, so a hand edit doesn't last. A value that isn't a name of this shape is ignored and logged as an error. |
| `heading_deg` | a whole number from 0 to 359                          | empty   | The way the camera and radar face, in degrees clockwise from true north: 0 is north, 90 is east, 180 is south, and 270 is west. Optional; a value that isn't a whole number in that range is logged as an error.                                                                                       |

A change of `survey_id`, or of a sensor's `heading_deg`, `pitch_deg`, `height_m`, `view_distance_m`, or `mount`, or, for a radar, of `road_angle_deg`, closes that sensor's current deployment and starts a new one. A change of `lat`, `lon`, or `timezone` doesn't: a new time zone is written onto the current deployment and the place's earlier ones. While `survey_id` is empty, current deployments stay as they are, and a change of any of these waits until you set one. When you first set `survey_id`, a current deployment with no survey id, the same heading, the same mounting, and, for a radar, the same `road_angle_deg` takes it over and keeps its deployment id. The street's facts, which a radar's `deployment:` block can also hold, don't have to match: the deployment takes the ones in `config.yml`.

A `deployment:` block under a camera or radar can hold `heading_deg`, for a device whose cameras face different ways, and the four mounting settings below. A `lat` or `lon` there isn't read, because the location belongs to the whole device. Node-RED removes it the next time it starts. Until then, the Status page's Location check warns about it; when that is all it warns about, its **Restart Node-RED** button removes it at once.

### How a sensor is mounted

Beside its heading, each sensor can record how it is mounted. The four settings go under the sensor's own `deployment:` block, because they differ from one sensor to the next. A radar that sits with a camera can hold the same values. All of them are optional and empty by default.

| Setting           | Type                          | Meaning                                                                                                                                                                                                                          |
| ----------------- | ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `pitch_deg`       | a number from 0 to 90         | How far below level the centre of the sensor's view points, in degrees, rounded to one decimal. 0 is level, and 90 is straight down.                                                                                             |
| `height_m`        | a number above 0, at most 100 | How high the sensor is above the road, in metres, rounded to two decimals.                                                                                                                                                       |
| `view_distance_m` | a number from 0 to 1,000      | How far along the ground the centre of the view is, in metres, rounded to two decimals.                                                                                                                                          |
| `mount`           | `tripod`, `pole`, or `window` | The usual mount the sensor was set up from. The file and the database accept any 1 to 32 lower-case letters, digits, and underscores. The control app saves one of the three, or the key the file already holds for that sensor. |

A number is rounded first, and the limit applies to the rounded value. A value outside its limit, or one that isn't a number, is ignored, and the Status page lists a config error that names the setting's path but not its value. `mount` is case-sensitive: `Pole` is an error. Tilt and distance describe the same thing from two sides: with the height and one of them, the other follows. The control app's [Mounting page](https://docs.trafficmonitor.ai/v0.8.0/use/location/#record-how-the-unit-is-mounted) writes whichever you measured and works out the other; you can also write the values by hand.

A hand edit of any of the five starts a new deployment, just as a change of heading does.

A radar's `deployment:` block can also say which way it points at the road and what the road looks like. The Mounting page's [Aim the radar](https://docs.trafficmonitor.ai/v0.8.0/use/location/#aim-the-radar) section fills them in. These are optional and empty by default, and they take the same rounding rule and the same handling of a bad value as the five above.

| Setting           | Type                         | Meaning                                                                                                                                                                                                                                                                                                                                       |
| ----------------- | ---------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `road_angle_deg`  | a number from 0 to 89        | The angle between the radar's beam and the road, in degrees, rounded to one decimal. 0 is straight along the road, and 89 is almost straight across it.                                                                                                                                                                                       |
| `lane_distance_m` | a number from 0 to 100       | How far across the road from the radar the near edge of the first lane that carries traffic is, in metres, rounded to two decimals.                                                                                                                                                                                                           |
| `lane_width_m`    | a number above 0, at most 10 | The width of one lane, in metres, rounded to two decimals.                                                                                                                                                                                                                                                                                    |
| `lanes_inbound`   | a whole number from 0 to 3   | How many lanes carry inbound traffic, which comes toward the unit.                                                                                                                                                                                                                                                                            |
| `lanes_outbound`  | a whole number from 0 to 3   | How many lanes carry outbound traffic, which goes away from the unit.                                                                                                                                                                                                                                                                         |
| `turn_lane`       | `true`                       | There is a turning lane in the middle of the road. Leave it out, or set `false`, for none.                                                                                                                                                                                                                                                    |
| `inbound_side`    | `near` or `far`              | The side of the radar's view the inbound traffic is on.                                                                                                                                                                                                                                                                                       |
| `intersection`    | `true`                       | The sensor's view takes in an intersection. This one also works on a camera, and for a camera with an enabled radar it changes how the radar's speeds are matched to events; see [Direction and speed](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/events-payload/#direction-and-speed). Leave it out, or set `false`, otherwise. |

On a camera only `intersection` is read, and the other seven are ignored. An air quality monitor takes none of them.

A hand edit of `road_angle_deg` starts a new deployment, as a change of the mounting does. A change of any of the other seven corrects the deployment that is running, and starts no new one.

#### Writing them from the control app

The Mounting page writes the eight for a radar, with its two [cosine angles](#the-radars-cosine-angles), and you can write them by hand as well. When you save a radar there, the page asks first whether the unit moved or turned, and corrects the open deployment in place when it was only measured better. A hand edit has no such question. The page only records the mounting of cameras and radars: an air quality monitor keeps its heading.

If you write the tick by hand, note that Node-RED matches a radar's speeds to events by the camera's own tick, so set `intersection` in the camera's block. A tick written only on the radar's block changes that matching only once the control app saves the radar or its camera and copies the tick to the camera. The control app reads a radar as ticked when its own block or any enabled camera that names it has the tick. When it saves the radar, it writes the tick to the radar and to every enabled camera that names it.

#### After a reset of this file

A reset of this file, such as `tmsetup.sh -f`, gets back what was saved through the control app for the place in use: the angle, the street's facts, the ticks, and the two cosine keys, exactly as saved. The control app puts them back within a few seconds of the reset, without being opened, and usually before Node-RED has sent the radar the reset file's angles: Node-RED waits two seconds after a change before it sets a radar up. If the control app isn't running, it puts them back when it starts. Only values written by hand and never saved are lost. For a radar whose angle was only written by hand, the reset starts a new deployment once the control app puts the place back, and writing the angle in again starts another. See also [Edit the location by hand](#edit-the-location-by-hand).

#### When the unit moves

A move (**Deploy here** at another place) records none of these. It removes them, and the two cosine keys, from the file, so the radar is sent `0` and `0` until the new place's values are saved.

### If your file still says `bearing`

Before this release, the file held `bearing`, one of eight compass points (`n`, `ne`, `e`, `se`, `s`, `sw`, `w`, `nw`), in place of `heading_deg`. Node-RED converts it for you each time it starts, before it records anything: each `bearing` becomes `heading_deg`, written as the centre of its point.

| Old `bearing` | `heading_deg` |
| ------------- | ------------- |
| `n`           | 0             |
| `ne`          | 45            |
| `e`           | 90            |
| `se`          | 135           |
| `s`           | 180           |
| `sw`          | 225           |
| `w`           | 270           |
| `nw`          | 315           |

A `bearing` that is empty becomes an empty `heading_deg`. One that isn't one of the eight, such as `north`, is left in the file as it is, with a warning in the `node-red-tm.service` log that names the key but not its value. Write `heading_deg` in its place.

A `bearing` written into the file while Node-RED runs stays there until Node-RED next starts. Meanwhile Node-RED reads one of the eight points as its centre, so the device keeps recording, and any other value as no heading. The Status page's Location check warns about a `bearing` that holds a value, in the top-level `deployment` block and in the block of each sensor that is enabled. For one of the eight points it says to restart Node-RED, which converts it, and that if the warning is still there after the restart, the conversion failed and the `node-red-tm.service` log says why. For any other value, which Node-RED leaves, it says to write `heading_deg` and delete the `bearing`. An empty `bearing` isn't reported. Nothing writes `bearing` any more.

### Edit the location by hand

Use the [Location page](https://docs.trafficmonitor.ai/v0.8.0/use/location/index.md) to move the device or fix a value. If you edit this section by hand instead, Node-RED applies the change as soon as you save the file, and the control app records it within a few seconds, whether or not anyone has it open. On a device nobody has claimed yet, it records it at the claim. Every save counts, so finish an edit before you save it. What each edit does:

- **`survey_id` set to a place the page lists** is a move there. The file takes that place's location, replacing any `lat` or `lon` you changed in the same edit. Node-RED starts the new deployments as soon as you save, at the location the file held then, and the control app gives them the place's location when it records the move. If the place has no location, those deployments keep the one the file held. The sensors keep the mounting the file holds. The values last saved for that place aren't written; the control app offers them until someone saves them, as after **Deploy here**.
- **`survey_id` set to an id the page doesn't list** becomes a new place, in use, at this file's `lat` and `lon`.
- **Only `lat` or `lon` changed** is a correction of the place in use, as **Correct location** would be: the place's stored rows take the new location.
- **`survey_id` emptied**, as `tmsetup.sh -f` leaves it, is put back: the control app writes the place in use's id into the file again, and gives each sensor with an empty heading the way it faces at that place, together with how it was last recorded as mounted there. Only a mounting saved for this use goes back: values offered after a move that nobody has saved yet stay out. A sensor whose heading in the reset file is blank, or equal to the one stored for the place, gets its mounting back. The exception is a sensor whose reset file already gives it a value for `pitch_deg`, `height_m`, `view_distance_m`, `mount`, or any of the eight above, or a radar whose two cosine keys aren't both 0; it gets nothing back. A sensor that gets everything back starts no new deployment. Neither does a radar that had an angle into the road, when the angle was saved through the control app. A radar whose angle was only written by hand loses it (see [How a sensor is mounted](#how-a-sensor-is-mounted)). A radar gets its two cosine keys back with its mounting, as saved. A different heading someone wrote stays, and so does a mounting setting; that sensor gets nothing back and starts a new deployment. If the place has a location, `lat` and `lon` get it back, whatever the file holds, because after a reset they come from the installer, not from you; correct a place's location on the Location page. If the place has none, a location in the file is a correction, as above. A typo stays as you typed it.
- **`timezone` changed or emptied** is put back to the zone the control app holds for the place in use, and the place's stored deployments get that zone too. Set a place's time zone in the control app instead. A file with no `timezone` key, at a place with no time zone, is left as it is.
- **`lat` and `lon` both emptied**, when the place in use has a location, are put back too, because a place's location can be corrected but not removed. To keep the location out of the database, enter none for the place when you add it. To keep it out of a copy of the data, choose **No location** when you [download a copy](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/#choose-the-location-in-the-copy).
- **A `lat` or `lon` that isn't a number in range**, such as one with a typo, stays in the file as you typed it. New deployments store no location until you fix it, and the Status page's Location check names the key.

On a device upgraded from a release that recorded coordinates, the update leaves `survey_id` empty, and the control app fills it in the first time it's opened after Node-RED has started; see [Places after an update](https://docs.trafficmonitor.ai/v0.8.0/build-your-own-device-diy/update-with-the-installer/#places-after-an-update).

## sensors.cameras

One entry per camera. The control app's [Cameras page](https://docs.trafficmonitor.ai/v0.8.0/use/cameras/index.md) edits them. The entry's name is the camera's name in the database and in everything the device shares. `frigate_camera` says which Frigate camera the entry is; without it, the entry's name is also the camera's name in Frigate. The default camera is `picam_h265`. Events from a Frigate camera that no entry points at, or from a disabled camera, aren't recorded. If two entries point at the same Frigate camera, the first one in the file is used and the other is logged as an error.

To rename a camera in Frigate, rename it in Frigate's config and choose **Save & Restart**. Frigate uses a new camera name only after it restarts, so **Save** alone changes nothing yet. Then open the control app's [Cameras page](https://docs.trafficmonitor.ai/v0.8.0/use/cameras/#after-renaming-a-camera-in-frigate) and point the camera's entry at the new name. The entry keeps its name, so the camera's data carries on under the same name. Until the entry points at the new name, that camera's events aren't recorded, and the Status page's **Cameras in config.yml** check shows an error.

| Setting            | Type                                | Default                   | Meaning                                                                                                                              |
| ------------------ | ----------------------------------- | ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| `frigate_camera`   | a camera name from Frigate's config | none                      | Frigate's name for this camera, when it differs from the entry's name. It stays on the device.                                       |
| `enabled`          | `true` or `false`                   | `true` for `picam_h265`   | Record this camera's events. Frigate keeps running either way.                                                                       |
| `camera_radar`     | a radar name from `sensors.radars`  | `TM_RADAR_SERIAL_PORT_00` | The radar that supplies speeds for this camera. One radar can serve several cameras. Leave it out on a device without a radar.       |
| `plate_recognizer` | `true` or `false`                   | `false`                   | Send this camera's events to the [Plate Recognizer](https://docs.trafficmonitor.ai/v0.8.0/add-ons/plate-recognizer/index.md) add-on. |
| `deployment`       | block                               | inherited                 | Per-camera `heading_deg`, and how it is [mounted](#how-a-sensor-is-mounted).                                                         |

## sensors.radars

One entry per radar. A radar's name is the name of the variable that holds its serial port in [node-red-tm.env](https://docs.trafficmonitor.ai/v0.8.0/configuration/environment/index.md), `TM_RADAR_SERIAL_PORT_00` through `TM_RADAR_SERIAL_PORT_03`.

| Setting                  | Type                                   | Default                                                                                      | Meaning                                                                                                                                                                                                                                                                                                          |
| ------------------------ | -------------------------------------- | -------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `enabled`                | `true` or `false`                      | `true` for `TM_RADAR_SERIAL_PORT_00`                                                         | Read this radar. Set it to `false` on a device without a radar.                                                                                                                                                                                                                                                  |
| `cosine_inbound_deg`     | a number from 0 to 89                  | blank, which is `0`                                                                          | The angle, in degrees, between the radar's beam and traffic coming toward the unit. The radar divides every inbound speed by the cosine of this angle, so it corrects the speed of a vehicle that crosses the beam at an angle. One decimal is kept. See [The radar's cosine angles](#the-radars-cosine-angles). |
| `cosine_outbound_deg`    | a number from 0 to 89                  | blank, which is `0`                                                                          | The same for traffic going away from the unit.                                                                                                                                                                                                                                                                   |
| `speed_unit`             | `mph`, `kmph`, `mps`, `fps`, or `cmps` | blank, which is `mph`                                                                        | The unit of the radar's speeds: miles per hour, kilometers per hour, meters per second, feet per second, or centimeters per second. See [The radar's own settings](#the-radars-own-settings).                                                                                                                    |
| `speed_min`              | a number from 0 to 10000               | blank, which is the same speed as 5 mph: `5`, `8`, `2.2`, `7.3`, or `224` for the five units | The slowest speed the radar reports, in the radar's unit. One decimal is kept. `0` turns the limit off.                                                                                                                                                                                                          |
| `magnitude_min`          | a whole number from 0 to 65535         | blank, which is `20`                                                                         | The weakest signal the radar reports. `0` turns the limit off.                                                                                                                                                                                                                                                   |
| `opt_api_commands_array` | a list of text                         | `[]`                                                                                         | Extra [OPS243 API](https://omnipresense.com/wp-content/uploads/2026/09/AN-010-AF_API_Interface.pdf) commands, one to an entry. See [Extra commands](#extra-commands).                                                                                                                                            |
| `deployment`             | block                                  | inherited                                                                                    | Per-radar `heading_deg`, and how it is [mounted](#how-a-sensor-is-mounted).                                                                                                                                                                                                                                      |

### The radar's own settings

The three keys set what the radar reports. A key that is blank or missing uses its default, and a radar with none of them set is sent miles per hour, a slowest speed of 5, and a signal threshold of 20.

- `speed_unit` sets the unit of every speed the radar reports, so it sets the unit in the [radar tables](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/radar-payload/index.md) and in an [event's](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/events-payload/index.md) `speed_calc`. The five words are the ones the radar itself answers with.
- `speed_min` is a speed in the radar's unit, whatever the unit is. The radar ignores anything slower. The radar keeps the number when the unit changes: with a slowest speed of 5, a change from `mph` to `kmph` makes it 5 km/h, not 8. A blank `speed_min` follows the unit, which is why the default is 8 for `kmph`.
- `magnitude_min` is a signal strength with no unit. The radar ignores a reading with a weaker signal, which keeps small or distant objects out of the tables. A lower number lets more through.
- A value that doesn't count is read as blank. The [Status](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/index.md) page's **Node-RED configuration** check reports the key's path, and never its value.
- The settings are sent each time the radar is set up, after the Traffic Monitor's own commands. A radar that is switched off is sent nothing.

The [maker's API note](https://omnipresense.com/wp-content/uploads/2026/09/AN-010-AF_API_Interface.pdf) lists every command the radar takes.

### The radar's cosine angles

A radar measures the speed along its beam. A vehicle that crosses the beam at an angle is moving faster than the radar reports, by the cosine of that angle, and the radar corrects for it when you tell it the angle. The two keys give the angle for each direction because a radar can face the road at a different angle for traffic coming and going. A blank key is `0`, which leaves the speed as measured.

- A key that is a number below 0 or above 89, a number in quotes, or anything else that isn't a number is treated as `0`. The [Status](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/index.md) page's **Node-RED configuration** check reports the key's path, and never its value.
- The Traffic Monitor sends the angles after the extra commands, so that no extra command can change them. A blank key is sent as `0`, which replaces an angle set in the radar some other way.
- The speeds in the [radar tables](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/radar-payload/index.md) are as the radar reported them, with the correction in force already applied. The [setup history](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/setup-history/#setup_radar) records which angles the radar reported, and when.
- The control app sets these keys when it saves a radar's mounting: it writes the pair worked out from the angle into the road, the street, the height, and the tilt, or the pair a person typed, and `0` and `0` when the radar has no angle into the road (a file with no keys stays without them, which reads the same). A pair you set by hand is kept, and shown as typed, until a save changes it. A move to another place removes both keys, so the radar is sent `0` and `0` until the new place is measured. On the Mounting page you enter the angle into the road, or type the two angles; see [Aim the radar](https://docs.trafficmonitor.ai/v0.8.0/use/location/#aim-the-radar). You can also set the keys by editing this file.
- Each time you save this file the radar is set up again, one setup at a time. A save waits until two seconds pass with no newer save, so several quick edits set the radar up once. A save made while a setup is running waits for it to finish, and only the latest of those is used. If a radar never reports that its setup is done, the next one goes ahead after 30 seconds for each enabled radar, counted from the start of the setup.

### Extra commands

`opt_api_commands_array` holds commands for the radar that no key above covers, such as the ones in the maker's API note. Write one command to an entry. This one sets the fastest speed the radar reports, in the radar's unit, to 60:

```
radars:
    TM_RADAR_SERIAL_PORT_00:
        enabled: true
        opt_api_commands_array:
            - "R<60"
```

The commands are sent in order, after the Traffic Monitor's own commands and the radar's own settings, and before the two cosine angles.

- A command is sent as you wrote it. A command of one or two characters is sent as it is; a longer one gets a line ending, because a command that sets a number isn't complete without one. An entry in double quotes can end with its own line ending (`"R<60\n"`), and that one is sent instead.
- A command that sets something a key covers is never sent from the list: a `^/` command (the cosine angles), an `R>` command (`speed_min`), an `M>` command (`magnitude_min`), and a unit command (`US`, `UK`, `UM`, `UF`, `UC`; `speed_unit`). Set the key instead. The Status page's **Node-RED configuration** check names the list's key for each kind, once.
- An entry is never sent if it is empty or only spaces, is longer than 80 characters, or has a character that isn't printable ASCII (a space, a letter, a digit, or a symbol, up to `~`). Spaces inside a command are fine. An entry after the twentieth is not sent either.
- An older file may hold the list as a string, `'["R<60"]'`. It is read the same way.
- Taking a command out of the list doesn't undo it. The setup saves the radar's settings in the radar, and it doesn't reset them first. To undo a command, send the command that reverses it: for example, `R<0` turns off a fastest-speed limit set with `R<60`.

When Node-RED starts, it moves a hand-set `^/+n` or `^/-n` into `cosine_inbound_deg` or `cosine_outbound_deg`, and an `R>`, `M>`, or unit command into `speed_min`, `magnitude_min`, or `speed_unit`. A key that is blank takes the number or unit from the last such entry; a key that is set keeps its own value, and the entry is removed either way. A `US` entry beside a blank `speed_unit` is only removed, because blank already means `mph`. An entry that doesn't read is left in the list, and the start-up log names its key. The step saves the file, with a backup beside it, only when something changed.

## sensors.airquality_monitors

One entry per [air quality sensor](https://docs.trafficmonitor.ai/v0.8.0/add-ons/air-quality/index.md), named as the middle part of the topic the sensor publishes to: `aq/<name>/readings`.

| Setting               | Type              | Default    | Meaning                                                                                 |
| --------------------- | ----------------- | ---------- | --------------------------------------------------------------------------------------- |
| `enabled`             | `true` or `false` | `false`    | Record this sensor's readings. Readings from a sensor that isn't enabled are dropped.   |
| `mqtt_topic_incoming` | text              | `readings` | Present in the template but not used. The device subscribes to every topic under `aq/`. |

## addons.plate_recognizer

Only needed with the [Plate Recognizer](https://docs.trafficmonitor.ai/v0.8.0/add-ons/plate-recognizer/index.md) add-on. The section isn't in the template; add it.

| Setting   | Type         | Default                | Meaning                                                                                                                                            |
| --------- | ------------ | ---------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| `url`     | URL          | none                   | The add-on's address inside the device, `http://plate-recognizer:8080`.                                                                            |
| `regions` | list of text | `us`, `us-or`, `us-wa` | The region codes Plate Recognizer may match plates to, for example `[gb]`. A value that isn't a list of text, or an empty list, means the default. |

The API token and license key aren't in this file. Set them on the control app's [Device page](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#tokens-and-keys); plates aren't read until they're set.
