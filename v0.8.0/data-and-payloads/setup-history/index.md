# Setup history

The detection model decides what the device counts. A different model, a moved zone, or a lower frame rate changes the numbers without the road changing, so a count means little unless you know the setup it was made with. The setup history records the setup over time, and a view ties each event to the setup in force when it started.

The device keeps three tables, `setup_device` for the whole unit, `setup_camera` for each camera, and `setup_radar` for each radar, and one view, `events_with_setup`. They are in the database, in the [Data export](https://docs.trafficmonitor.ai/v0.8.0/ui/database/index.md) page's database download. They are not in the JSON export. With [Share data](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/index.md) on, the rows of all three tables are also [uploaded](#what-the-device-uploads).

## How the rows work

A row says what was true from `started` until `ended`. The row in force has no `ended`. The device starts a new row only when something differs from the row in force, so a unit that is never changed has one row of each kind for months. Every few minutes the device compares the setup with the open rows. A list that is only reordered, such as the same zones in another order, is not a difference.

Times in these tables are Unix time in milliseconds, as in the deployment history. An event's `start_time` is in seconds, so the view compares `start_time * 1000`.

A camera has a row for each key under `sensors.cameras` in [config.yml](https://docs.trafficmonitor.ai/v0.8.0/configuration/node-red-config/#sensorscameras) whose Frigate camera exists, named by that key, the same name as `events.camera`. If two keys point at one Frigate camera, only the one that comes first in `config.yml` gets a row. A camera's row ends when its key leaves `config.yml`. A radar has a row for each key under `sensors.radars` the same way, and its row ends when its key leaves `config.yml`. A new camera row is also what makes the device take a reference picture of that camera, at a place that [keeps them](https://docs.trafficmonitor.ai/v0.8.0/use/location/#pictures-the-device-takes-on-its-own).

## setup_device

One row for each period in which these facts were the same. The primary key is `id`.

| Column                        | Type    | Meaning                                                             | Values                                                                                                                                                                                                     |
| ----------------------------- | ------- | ------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`                          | TEXT    | The row's id                                                        |                                                                                                                                                                                                            |
| `started`                     | INTEGER | When the row's facts began to hold                                  | Unix time in milliseconds                                                                                                                                                                                  |
| `ended`                       | INTEGER | When they stopped holding                                           | Unix time in milliseconds; empty while the row is in force                                                                                                                                                 |
| `tm_version`                  | TEXT    | The Traffic Monitor version installed                               | Such as `0.8.0`, or `0.8.0-dev` on an install made from the `dev` branch                                                                                                                                   |
| `tm_commit`                   | TEXT    | The commit the install was made from                                | Empty when the installer didn't know it                                                                                                                                                                    |
| `schema_version`              | INTEGER | The database's schema version                                       |                                                                                                                                                                                                            |
| `frigate_version`             | TEXT    | Frigate's version                                                   |                                                                                                                                                                                                            |
| `unit_system`                 | TEXT    | Frigate's unit system, which names the unit of a zone's `distances` | `metric` (metres) or `imperial` (feet)                                                                                                                                                                     |
| `detector`                    | TEXT    | The kind of detector Frigate uses                                   | Such as `edgetpu`, `hailo8l`, or `cpu`                                                                                                                                                                     |
| `model_id`                    | TEXT    | The Frigate+ model's id                                             | Empty for a model that isn't from Frigate+                                                                                                                                                                 |
| `model_file`                  | TEXT    | The model file's name                                               | Empty when the model has no file, as with Frigate's built-in model on a unit that detects on the processor                                                                                                 |
| `model_sha256`                | TEXT    | The SHA-256 of the model file                                       | Identifies the file whatever its name. Empty when `model_file` is, or when the file isn't there.                                                                                                           |
| `model_kind`                  | TEXT    | Where the model comes from                                          | `frigate_plus` (a Frigate+ model), `local` (a file someone uploaded), `installer_default` (the model the installer sets up for your accelerator), or `frigate_default` (the model that comes with Frigate) |
| `model_title`                 | TEXT    | The title the model was given                                       | Empty for a model with no title. It's text a person typed.                                                                                                                                                 |
| `model_trained_at`            | TEXT    | When a Frigate+ model was trained, as Frigate+ wrote it             | Empty for other models                                                                                                                                                                                     |
| `model_base`                  | TEXT    | The Frigate+ model's base model                                     | Empty for other models                                                                                                                                                                                     |
| `model_type`                  | TEXT    | The model's type, as Frigate reports it                             | Such as `yolonas`                                                                                                                                                                                          |
| `model_width`, `model_height` | INTEGER | The size of the picture the model takes in, in pixels               |                                                                                                                                                                                                            |
| `labels_available`            | TEXT    | The object labels the model can recognise                           | A JSON list, sorted, such as `["bicycle","car","person"]`. Empty (`NULL`) when the labels can't be read.                                                                                                   |

An empty column is `NULL`: the device couldn't read the fact, or it doesn't apply. A text fact longer than 128 characters, and a JSON fact (a list of labels, the zones, the masks, the thresholds) whose JSON is longer than 16,000 characters, are recorded as empty, never cut. The limits are counted as Node-RED counts them, so a character outside the basic plane, such as an emoji, counts as two.

## setup_camera

One row for each camera and period. The primary key is `id`; the rows of one camera are those with the same `camera`.

| Column                          | Type    | Meaning                                                                                                               | Values                                                           |
| ------------------------------- | ------- | --------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| `id`                            | TEXT    | The row's id                                                                                                          |                                                                  |
| `started`                       | INTEGER | When the row's facts began to hold                                                                                    | Unix time in milliseconds                                        |
| `ended`                         | INTEGER | When they stopped holding                                                                                             | Unix time in milliseconds; empty while the row is in force       |
| `camera`                        | TEXT    | The camera's key under `sensors.cameras` in `config.yml`                                                              | The same as `events.camera`                                      |
| `detect_width`, `detect_height` | INTEGER | The size of the picture Frigate detects on, in pixels                                                                 |                                                                  |
| `detect_fps`                    | INTEGER | The frame rate Frigate detects at                                                                                     |                                                                  |
| `stationary_threshold`          | INTEGER | Frigate's `detect.stationary.threshold`: how many frames an object goes without moving before it counts as stationary |                                                                  |
| `stationary_interval`           | INTEGER | Frigate's `detect.stationary.interval`: how many frames pass between detections on a stationary object                |                                                                  |
| `lens_hfov`                     | REAL    | The detect picture's horizontal field of view, in degrees                                                             | Empty. Nothing fills it yet.                                     |
| `labels_tracked`                | TEXT    | The object labels Frigate tracks on this camera                                                                       | A JSON list, sorted, such as `["car","person"]`                  |
| `thresholds`                    | TEXT    | The filter numbers of each tracked label                                                                              | A JSON object; see below                                         |
| `zones`                         | TEXT    | The camera's zones                                                                                                    | A JSON list; see below                                           |
| `masks`                         | TEXT    | The camera's masks                                                                                                    | A JSON object; see below                                         |
| `profile`                       | TEXT    | The key of Frigate's active profile                                                                                   | Set only when this camera defines that profile. Empty otherwise. |

The JSON columns are written with sorted keys and no spaces. The examples below have line breaks so you can read them.

### thresholds

Each tracked label's filter numbers from Frigate: any of `min_area`, `max_area`, `min_ratio`, `max_ratio`, `threshold`, and `min_score`. A label with none set is left out.

```
{
    "car": {"min_area": 5000, "threshold": 0.7},
    "person": {"min_score": 0.5}
}
```

### zones

A list of the camera's zones, sorted by `key`. Each zone has these fields, and nothing else: the name Frigate shows for a zone and its colour aren't kept.

| Field                                          | Meaning                                                                                                                                                                                                                      |
| ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `key`                                          | The zone's key in Frigate, such as `zone_capture`                                                                                                                                                                            |
| `enabled`                                      | Whether the zone is on                                                                                                                                                                                                       |
| `corners`                                      | The zone's corners as `[x, y]`, fractions of the picture from its top left corner, in the order Frigate stores them. Usually 0 to 1; a corner past the picture's edge is kept as it is, so a value can be below 0 or above 1 |
| `distances`                                    | The lengths of the zone's sides as entered in Frigate, in the unit `unit_system` names; `[]` when none                                                                                                                       |
| `inertia`, `loitering_time`, `speed_threshold` | The zone's settings in Frigate; `null` when not set                                                                                                                                                                          |
| `objects`                                      | The labels the zone counts, sorted                                                                                                                                                                                           |
| `filters`                                      | The zone's filter numbers for each label, as in `thresholds`                                                                                                                                                                 |

```
[
    {
        "key": "zone_capture",
        "enabled": true,
        "corners": [[0.12, 0.40], [0.88, 0.40], [0.95, 0.85], [0.05, 0.85]],
        "distances": [12.0, 4.5, 12.0, 4.5],
        "inertia": 3,
        "loitering_time": 0,
        "speed_threshold": null,
        "objects": ["bicycle", "car"],
        "filters": {}
    }
]
```

### masks

A mask is an area where Frigate ignores motion or objects. The column is `{}` for a camera with no masks. Otherwise it has these three keys, each a list of masks, and a mask is `{"enabled": <true or false>, "corners": [[x, y], ...]}`. The corners are fractions of the picture, as in `zones`. Frigate's own id and name for a mask aren't kept, and a mask with no shape (empty, or fewer than three corners) isn't recorded.

| Key              | Meaning                                                                                                                  |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `motion`         | Masks that stop motion in an area from starting a detection                                                              |
| `objects`        | Masks that ignore a detection in an area, for every label                                                                |
| `object_filters` | An object for each label that has a mask of its own: `{"<label>": [<mask>, ...]}`. A label appears only when it has one. |

```
{
    "motion": [{"enabled": true, "corners": [[0.0, 0.0], [1.0, 0.0], [1.0, 0.1], [0.0, 0.1]]}],
    "objects": [],
    "object_filters": {}
}
```

## setup_radar

One row for each radar and period. The primary key is `id`; the rows of one radar are those with the same `radar`. The columns hold what the radar itself answered when the device set it up, not what `config.yml` asks for, so a row also shows a radar that was replaced by another model, or that kept an angle you didn't expect.

| Column                | Type    | Meaning                                                                                                        | Values                                                                                                                                                                |
| --------------------- | ------- | -------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`                  | TEXT    | The row's id                                                                                                   |                                                                                                                                                                       |
| `started`             | INTEGER | When the row's answers began to hold                                                                           | Unix time in milliseconds                                                                                                                                             |
| `ended`               | INTEGER | When they stopped holding                                                                                      | Unix time in milliseconds; empty while the row is in force                                                                                                            |
| `radar`               | TEXT    | The radar's key under `sensors.radars` in `config.yml`                                                         | The same as `radarName` in the radar tables and in `events`, such as `TM_RADAR_SERIAL_PORT_00`                                                                        |
| `part_number`         | TEXT    | The radar's model, from its `Product` answer                                                                   | Such as `OPS243-A`                                                                                                                                                    |
| `firmware_version`    | TEXT    | The radar's firmware, from its `Version` answer                                                                |                                                                                                                                                                       |
| `cosine_inbound_deg`  | REAL    | The angle the radar says it corrects traffic coming toward it by, in degrees, from `InboundSensorAngleDegrees` | Empty when the radar didn't say. Not `0`.                                                                                                                             |
| `cosine_outbound_deg` | REAL    | The same for traffic going away, from `OutboundSensorAngleDegrees`                                             | Empty when the radar didn't say. Not `0`.                                                                                                                             |
| `speed_unit`          | TEXT    | The unit of the radar's speeds, from `Units`                                                                   | Such as `mph`                                                                                                                                                         |
| `sampling_rate`       | INTEGER | The samples the radar takes each second, from `SamplingRate`                                                   |                                                                                                                                                                       |
| `speed_min`           | REAL    | The lowest speed the radar reports, from `RequiredMinSpeed`, in `speed_unit`                                   |                                                                                                                                                                       |
| `magnitude_min`       | REAL    | The lowest signal strength the radar reports, from `MagnitudeMin`                                              |                                                                                                                                                                       |
| `other_answers`       | TEXT    | The rest of what the radar answered about itself and its settings, as one JSON object                          | The keys in [the radar's other answers](#the-radars-other-answers). A key the radar didn't answer is left out, and the column is empty when it answered none of them. |

After each setup of a radar, which runs when Node-RED starts and whenever you save `config.yml`, the device asks the radar these questions and compares the answers with the radar's open row. It ends the row and starts a new one only when a column's answer differs, or one of the other answers marked **Yes** below, so a radar nobody touches has one row for months. An answer the radar doesn't give is empty and never `0`, because a radar that said `0` is not a radar that said nothing; in `other_answers` its key is left out. A round of answers with no part number, as when the radar was unplugged or slow to answer, changes nothing, and the row in force stays. The radar's serial number isn't asked for or kept.

The two angle columns say what the radar was using, which can differ from what `config.yml` asks for until the next setup. The [`cosine_inbound_deg` and `cosine_outbound_deg` settings](https://docs.trafficmonitor.ai/v0.8.0/configuration/node-red-config/#the-radars-cosine-angles) are the ones you change.

### The radar's other answers

`other_answers` is text that holds one JSON object. Its keys are these, in this order, each from the answer named beside it.

| Key                          | From the radar's          | Meaning                                                                                              | A change starts a new row |
| ---------------------------- | ------------------------- | ---------------------------------------------------------------------------------------------------- | ------------------------- |
| `hardware_revision`          | `rev`                     | The radar board's hardware revision                                                                  | Yes                       |
| `flash`                      | `flash`                   | The size of the radar's flash memory, as it reports it                                               | Yes                       |
| `features`                   | `features`                | The connections the board has, as it names them                                                      | Yes                       |
| `build`                      | `Build`                   | The firmware's build                                                                                 | Yes                       |
| `manufacture_date`           | `MfgDate`                 | When the radar was made, as the radar writes it                                                      | Yes                       |
| `frequency_ghz`              | `Frequency_GHz`           | The frequency the radar transmits on, in GHz, as the radar measures it                               | No                        |
| `power`                      | `Power`                   | The radar's transmit power setting                                                                   | Yes                       |
| `operation_mode`             | `OperationMode`           | The mode the radar is set to work in, in the radar's own words                                       | Yes                       |
| `speed_max`                  | `RequiredMaxSpeed`        | The highest speed the radar reports, in `speed_unit`. Left out while the radar has no maximum speed. | Yes                       |
| `magnitude_max`              | `MagnitudeMax`            | The highest signal strength the radar reports                                                        | Yes                       |
| `required_direction`         | `RequiredDirection`       | Which directions of travel the radar reports                                                         | Yes                       |
| `inbound_velocity_factor`    | `InboundVelocityFactor`   | The factor the radar multiplies speeds coming toward it by, from `cosine_inbound_deg`                | Yes                       |
| `outbound_velocity_factor`   | `OutboundVelocityFactor`  | The same for speeds going away, from `cosine_outbound_deg`                                           | Yes                       |
| `sample_size`                | `SampleSize`              | The samples in each measurement                                                                      | Yes                       |
| `fft_size`                   | `FFTSize`                 | The size of the transform the radar runs on them                                                     | Yes                       |
| `fft_scale`                  | `FFTScale`                | The scale it applies to the transform                                                                | Yes                       |
| `resolution`                 | `Resolution`              | The smallest difference in speed the radar can tell apart, in `speed_unit`                           | Yes                       |
| `report_count`               | `ReportCount`             | How many readings the radar sends for each measurement                                               | Yes                       |
| `format_digits`              | `FormatDigits`            | How many decimal places the radar writes a speed with                                                | Yes                       |
| `output_speed`               | `OutputSpeed`             | Whether the radar reports speeds: `enabled` or `disabled`, as the radar says                         | Yes                       |
| `output_json`                | `OutputJSON`              | Whether it writes its readings as JSON                                                               | Yes                       |
| `output_time`                | `OutputTime`              | Whether each reading carries the radar's time                                                        | Yes                       |
| `output_human_readable_time` | `OutputHumanReadableTime` | Whether that time is written as a date and time                                                      | Yes                       |
| `output_magnitude`           | `OutputMagnitude`         | Whether each reading carries its signal strength                                                     | Yes                       |
| `output_units`               | `OutputUnits`             | Whether each reading carries its unit                                                                | Yes                       |
| `output_leds`                | `OutputLEDs`              | Whether the radar's lights are on                                                                    | Yes                       |
| `output_binary`              | `OutputBinary`            | Whether it sends readings in binary form                                                             | Yes                       |
| `output_classifier`          | `OutputClassifier`        | Whether it sends its classifier's output                                                             | Yes                       |
| `output_radar_object`        | `OutputRadarObject`       | Whether it sends its radar object output                                                             | Yes                       |
| `output_detected_object`     | `OutputDetectedObject`    | Whether it reports a speed for each object it detects, which is what the device records              | Yes                       |
| `output_interval_report`     | `OutputIntervalReport`    | When it sends its reports, in the radar's word (`immediate`, for one)                                | Yes                       |
| `ignore_watchdog_for_usb_tx` | `IgnoreWatchdogForUSBTX`  | Whether the radar ignores its watchdog while it sends over USB                                       | Yes                       |
| `power_mode`                 | `PowerMode`               | Whether the radar was active or idle when asked                                                      | No                        |
| `clock`                      | `Clock`                   | The radar's clock when asked, in seconds since 1970                                                  | No                        |
| `clock_timezone`             | `TZ`                      | The time zone the radar's clock is set to                                                            | No                        |
| `q2_count`                   | `Q2COUNT`                 | A count the radar measures and reports when asked: the number its answer starts with                 | No                        |

The device sets the radar's clock and its time zone at every setup and puts the radar idle while it asks, and `q2_count` and `frequency_ghz` are measurements that change by themselves (the radar works its frequency out from that count), so the five keys marked **No** are kept as they were when the row started and never start a row. Each `output_` key holds the radar's own word, `enabled` or `disabled` for all but `output_interval_report`. A key is left out when the radar didn't give its answer, so a radar of another model or firmware can have fewer.

Read a key with SQLite's `json_extract`:

```
SELECT radar, datetime(started / 1000, 'unixepoch') AS since,
       json_extract(other_answers, '$.build') AS build,
       json_extract(other_answers, '$.fft_size') AS fft_size
FROM setup_radar
WHERE ended IS NULL;
```

## events_with_setup

The view lists every column of `events`, then the setup in force when each event started. An event appears once, whatever the tables hold.

- `setup_device_id`, then the `setup_device` facts under a `setup_` prefix: `setup_tm_version`, `setup_model_file`, `setup_model_sha256`, and so on.
- `setup_camera_id`, then the `setup_camera` facts under a `camera_` prefix: `camera_detect_width`, `camera_zones`, `camera_profile`, and so on.
- `setup_radar_id`, then the `setup_radar` facts of the radar named in the event's `radarName` under a `radar_` prefix: `radar_part_number`, `radar_firmware_version`, `radar_cosine_inbound_deg`, `radar_cosine_outbound_deg`, `radar_speed_unit`, `radar_sampling_rate`, `radar_speed_min`, `radar_magnitude_min`, and `radar_other_answers`. An event with no radar has them empty.

The setup in force is the row with `started` at or before the event's `start_time` and with no `ended`, or an `ended` after it. An event with no row in force has the columns of that setup empty.

Replace `picam_h265` below with your camera's name.

How many events of each label each model counted, with the events that came before the setup history listed apart:

```
SELECT COALESCE(setup_model_file, '(no setup recorded)') AS model_file,
       label,
       COUNT(*) AS events
FROM events_with_setup
GROUP BY setup_model_file, label
ORDER BY setup_model_file, events DESC;
```

The events a camera recorded while its zones were as they are now, by label:

```
SELECT label, COUNT(*) AS events
FROM events_with_setup
WHERE camera = 'picam_h265'
  AND camera_zones = (SELECT zones FROM setup_camera
                      WHERE camera = 'picam_h265' AND ended IS NULL)
GROUP BY label
ORDER BY events DESC;
```

A radar that is set to correct for the angle it sits at reports a higher speed than it measured along its beam. To see an event's speed as the beam measured it, undo the correction in force when the event started. This one is for events whose speed came from the radar and that went toward the unit; use `radar_cosine_outbound_deg` for the ones going away. It uses SQLite's math functions, which recent builds of the `sqlite3` tool include:

```
SELECT id,
       speed_calc AS reported_speed,
       speed_calc * cos(radians(radar_cosine_inbound_deg)) AS beam_speed,
       radar_cosine_inbound_deg AS angle
FROM events_with_setup
WHERE speed_source = 'radar'
  AND direction_calc = 'inbound'
  AND radar_cosine_inbound_deg IS NOT NULL;
```

An event with an empty angle isn't in the answer: the radar didn't say what it used, so the correction isn't known.

To compare two models, compare their counts over periods of similar traffic, and check each model's `labels_available` first: a label a model can't recognise is never counted.

## What to know

- **A change made in Frigate's own screens is recorded within five minutes.** Events in between are tied to the earlier row.
- **A change made on the control app's pages is recorded sooner.** A camera entry you save on the [Cameras](https://docs.trafficmonitor.ai/v0.8.0/use/cameras/index.md) page is recorded about 30 seconds later. When you use another model on the [Detection](https://docs.trafficmonitor.ai/v0.8.0/use/detection/index.md) page, the device records it about 30 seconds later, and the new model's row starts when Frigate has restarted and answers.
- **While Frigate is down, nothing is recorded as changed.** When Frigate doesn't answer, runs in safe mode, or can't say which profile is active, the rows stay as they are, and the row for the new setup starts once it answers. A camera's row ends when its key leaves `config.yml`, whatever Frigate says.
- **Events from before this was installed have no row.** Their setup columns in the view are empty. The first rows start within a few minutes of an upgrade.
- **The Status page says when it stops.** The **Setup history** check on the [Status](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#the-setup-history-checks) page warns when no snapshot has arrived for 15 minutes.

## What the device uploads

With **Share data** on, the device sends the setup history to the server as one `setup` telemetry value, `{"device": [...], "cameras": [...], "radars": [...]}`: the rows of `setup_device`, `setup_camera`, and `setup_radar`. A list with no rows is left out, so a value can hold any of the three alone. There is no separate choice for it. [MQTT and ThingsBoard](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/integrations/#thingsboard) lists the fields sent and the three that never leave the device.

- **When a row opens or closes,** the device sends it. A change to the model sends the row that ended and the new one.
- **Zones that are off are not sent.** A camera row's `zones` holds only the zones that are on. When you turn a zone on, the device starts a new row for the camera, and that row is sent with the zone.
- **A camera that isn't captured is sent without its zones.** If a camera's **Database capture** is off on the [Cameras](https://docs.trafficmonitor.ai/v0.8.0/use/cameras/index.md) page, its row still goes out, with its detection settings and masks, but without `zones`. When the cameras that are captured change, the open rows are sent again, so the same row can arrive with `zones` at one time and without them at another. A row without `zones` says nothing about the camera's zones.
- **Every open row is sent again** after the cameras that are captured change, on the first complete snapshot after Node-RED starts, after the upload is turned on or its server changes, and once a day. A unit that starts sharing months after its rows opened still tells the server its setup, and an open row the server missed arrives again within a day at most. The radars' open rows are sent again after the radars' first setup when Node-RED starts, after the upload is turned on or its server changes, and once a day. The device checks every hour whether the radars' rows are due, so they arrive again within 25 hours.
- **A row can arrive more than once.** A server should keep one row for each `id`. A row that closed while sharing was off, or while the server couldn't be reached, is never sent after the fact. The server learns the setup from the open rows, and a close it missed shows as the start of the next row.
- **A radar's row** is sent with all thirteen columns of `setup_radar`: the radar's key, model, firmware version, the settings it runs with, among them the two angles that correct its speeds, and `other_answers` as an object with the keys above. It has no serial number, because the table has none.
- **A sent row** has the table's columns in order, less the three names that stay on the device (a radar's row has none), with the JSON columns as lists and objects, `zones` as described above, and `ended` empty while the row is in force.

## What an operator typed

The rows hold a few names a person chose, and they are saved with your data. They are a zone's `key`, a model's title (`model_title`) and file name (`model_file`), and a profile's key (`profile`). A zone's key is saved with every event already; see [Zone names are saved with your data](https://docs.trafficmonitor.ai/v0.8.0/use/cameras/#zone-names-are-saved-with-your-data). Don't name any of these after a street, a house number, or a person. The Status page's **Model and profile names** check warns when a model's title, the file name of a model you uploaded (the part before its last dot), or a profile's key looks like an address or a person's name, and never shows the name.

The key of a zone that is on, on a camera that is captured, is sent inside `zones`. Those are the zones the **Zone names** check reads. A zone that is off, and every zone of a camera that isn't captured, stays on the device, in the database and its download. A model's title, its file name, and a profile's key stay on the device, in the database and its download, and are never uploaded; [MQTT and ThingsBoard](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/integrations/#thingsboard) says what a server sees instead.

The names Frigate shows for zones, masks, and cameras are not kept. Frigate's own name for a camera, a camera's stream address, and a mask's id aren't either. The rows say which camera by its key in `config.yml`.
