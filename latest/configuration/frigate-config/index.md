# Tune object detection

[Frigate](https://frigate.video/) does the object detection. How well it works depends on the mounting height and angle, the camera, and the weather, so expect to adjust it for each site. The Traffic Monitor is not affiliated with the Frigate project.

The Traffic Monitor's [default Frigate config](https://github.com/glossyio/traffic-monitor/blob/main/container/frigate/config/config.yml.j2) is tuned for roadways seen from an oblique angle, with a side view of objects as they pass. Everything in it can be changed in Frigate's own UI, at **Settings > Configuration editor**, when you're logged in to the device as the administrator. Frigate's [configuration reference](https://docs.frigate.video/configuration/) explains every setting.

Frigate's own login is off. The device's [login](https://docs.trafficmonitor.ai/v0.8.0/use/control-app/index.md) passes your username and role on to Frigate: the administrator gets Frigate's admin role, and viewers its viewer role, which can watch and review but not change settings. Frigate's **Logout** logs you out of the device. Keep `auth: enabled: false` and the `proxy:` section as they are; with Frigate's login on, Frigate asks for a second login of its own, separate from the device's accounts.

## See what Frigate sees

Go to **Settings > Debug** to watch detections live with their scores, and the motion regions Frigate is checking. **Explore** lists past detections with their snapshots, which is the quickest way to find missed bikes or a tree that's being called a person.

The debug view shows how detection is performing

## Object filters

Frigate tracks `bicycle`, `person`, `car`, `motorcycle`, and `dog` by default. Each object type has two scores in the `objects: filters:` section of the config:

- `min_score` is the score needed to start tracking an object.
- `threshold` is the average score an object needs, over the time it's tracked, to count as a real detection.

The defaults set `bicycle` low, so most kinds of bike are detected, and `motorcycle` high, so a large e-bike isn't called a motorcycle. If you see false positives for a type, raise its `threshold`; if you miss objects, lower it. Frigate's [object filters](https://docs.frigate.video/configuration/object_filters/#object-scores) page describes these and the size and shape filters.

## Trucks and buses

A truck and a bus are counted as a `car` on every device, as a Frigate+ model counts them. A small model often calls one vehicle both a car and a truck, and Frigate would then count it twice. So the car counts and the car speed statistics include trucks and buses.

The installer does this with `labelmap` lines in the `model:` section of Frigate's config, which give a label of the model another name. On a device with a Coral, the model's labels 5 (`bus`) and 7 (`truck`) become `car`:

```
model:
  labelmap:
    5: car
    7: car
```

A Frigate+ model has `school_bus` and `garbage_truck` of its own. To count them, add them to `objects: track:`.

### A device installed before v0.8.0

An update doesn't change Frigate's config file. The lines below are for a device that still runs the model it was installed with: on the [Detection page](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#the-detection-page), **Model in use** shows **The installer's model** or **Frigate's built-in model**. Until you add them:

- A device with a Coral doesn't count trucks at all.
- A device with a Hailo reads its model with the wrong label list: a dog is seen as a `cat`, which isn't tracked.
- A device with no accelerator counts a bus as `bus`.

A device that runs a Frigate+ model or a model of your own needs no change. Don't add the lines there: `labelmap` renames labels by their number, so it would rename two of that model's own labels.

Open Frigate's configuration editor, make the change for your device, and choose **Save & Restart**.

On a device with a Coral, add the two `labelmap` lines under the existing `model:` section, after its other lines:

```
model:
  # ...the lines already there...
  labelmap:
    5: car
    7: car
```

On a device with a Hailo, add this whole section:

```
model:
  model_type: yolo-generic
  width: 320
  height: 320
  input_tensor: nhwc
  input_pixel_format: rgb
  input_dtype: int
  labelmap_path: /labelmap/coco-80.txt
```

On a device with no accelerator, add:

```
model:
  labelmap:
    5: car
```

On each of the three, then remove `- bus` from the list under `objects: track:`. Otherwise the Detection page shows `bus` amber, as tracked but not recognised, and Frigate logs a warning about it.

## Masks

Go to **Settings > Camera configuration > Masks / Zones**.

- A **motion mask** stops motion in an area, such as swaying branches or a timestamp overlay, from triggering detection.
- An **object mask** ignores detections of one object type in an area, such as a parked car that's detected every time the light changes.

Warning

Use masks sparingly. Over-masking makes objects harder to track. A motion mask isn't the tool for cutting false positives; adjust the object filters first.

Frigate's [masks](https://docs.frigate.video/configuration/masks) page has the details.

## Higher-resolution stream

The Pi camera is set up to produce two streams. Frigate uses `picam_h265_detect` at 1536×864 by default, which gives the best balance of detail and load. A second stream, `picam_h265_detect_hr`, runs at 2304×1296 for cases where objects are small in the frame. Both read the camera's whole sensor; the smaller stream is the same view scaled down.

To switch, change two things in the configuration editor under `cameras: picam_h265:`: the input `path` to `rtsp://{FRIGATE_GO2RTC_RTSP_USER}:{FRIGATE_GO2RTC_RTSP_PASSWORD}@host.containers.internal:8554/picam_h265_detect_hr`, and `detect: width: 2304` with `height: 1296`. Frigate fills in the `{…}` values from `frigate.env`. On a device installed at v0.8.0 or later, the [zones](https://docs.trafficmonitor.ai/v0.8.0/setup-guide/#6-adjust-the-zones) still fit: the installer's, and any you draw in Frigate's zone editor, are fractions of the picture. The higher resolution costs CPU and may lower the frame rate on a busy road.

## Speed without a radar

Frigate can estimate the speed of an object that crosses a zone set up for it: a zone with exactly four corners, with the real length of each side entered under `distances`. Frigate's [speed estimation](https://docs.frigate.video/configuration/zones/#speed-estimation) page shows how to draw one. Without such a zone, Frigate makes no estimate.

The shortest way is to use `zone_radar`, which Frigate's configuration as installed already draws with four corners: measure each side on the road and add the lengths under `distances`. The dashboards' speed figures (the [car speed statistics and Latest observations](https://docs.trafficmonitor.ai/v0.8.0/ui/monitoring/index.md), and the legacy dashboard's speeding card) count only objects that entered `zone_radar`, so a speed zone drawn elsewhere fills in each event's speed but not those figures.

Frigate's unit setting, `ui: unit_system:`, decides the units: with `metric` the side lengths are in metres and the speed in km/h, and with `imperial` they're in feet and the speed in mph. The device reads the setting from Frigate when either of them starts and every ten minutes. After you change it, choose **Save & Restart** in Frigate's configuration editor: the device forgets the old setting when Frigate stops and reads the new one within about half a minute of Frigate coming back. Until then an event keeps Frigate's estimate without a unit, so the estimate isn't used as the event's speed. A change that takes effect without a restart is seen within ten minutes.

The device saves Frigate's estimate with each event, with its unit and the direction it was moving across the picture, whether or not the radar gave a speed. When the radar gave none, or the camera has no radar, the event's speed is Frigate's, converted to the device's speed unit. [Direction and speed](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/events-payload/#direction-and-speed) has the rules. The estimate is rougher than a radar's: it depends on how well the zone's corners and lengths match the road, and it is an average of Frigate's last few estimates for the object.

A zone with side lengths lists an object only while it moves, so its time in an event's `zone_times` leaves out any time the object stood still. See [Time stopped and time in each zone](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/events-payload/#time-stopped-and-time-in-each-zone).

## Recordings and snapshots

By default, Frigate keeps a cropped snapshot of each detection and a recording of each alert and detection for about an hour, so you can check what was detected. The `record:` and `snapshots:` sections control this: set `enabled: false` to keep nothing, or raise `retain: days` to keep more. [Data and privacy](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/data-overview/index.md) describes what the device stores.

Frigate can also publish a cropped snapshot of each detected object on the device's [MQTT broker](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/integrations/#mqtt). The Traffic Monitor doesn't use these snapshots, so new installs turn them off with `mqtt: enabled: false` under `cameras: picam_h265:`. On an older install, add those lines in the configuration editor. Frigate keeps publishing the events the Traffic Monitor counts.

```
cameras:
  picam_h265:
    mqtt:
      enabled: false
```

## What Frigate sends out

The installer turns off Frigate's check for a newer version (`telemetry: version_check: false`), because the [Software update](https://docs.trafficmonitor.ai/v0.8.0/build-your-own-device-diy/update/index.md) page updates Frigate with the rest of the device.

A device with a Hailo needs the internet at Frigate's first start, when Frigate downloads its Hailo model once.

## Better models

[Frigate+](https://docs.frigate.video/plus/) is a paid service from the Frigate project, separate from the Traffic Monitor. You submit snapshots from your device, label them on the Frigate+ website, and Frigate+ trains a model on them, which can raise accuracy for a difficult site. Its documentation covers the account, labeling, and training.

### Enter the key

Frigate+ gives your account an API key. Enter it on the control app's Detection page, under [Frigate+](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#frigate-plus). The page checks the key's format, so a mis-pasted key is caught there. Saving or removing the key restarts Frigate, which takes about a minute. Traffic isn't counted until it's back.

### Submit snapshots

The key is all Frigate needs to submit snapshots. Open **Explore** in Frigate, select a detection, and submit its snapshot to Frigate+. The default config keeps snapshots on, but only for about an hour (see [Recordings and snapshots](#recordings-and-snapshots)), so submit them soon or keep them longer.

A snapshot you submit leaves the device: Frigate sends it to Frigate+, and it can show people.

### Use a model

A model trained by Frigate+ has to be built for the device's detector:

| Device            | Detector type to choose in Frigate+ |
| ----------------- | ----------------------------------- |
| Coral accelerator | `edgetpu`                           |
| Hailo accelerator | `hailo8l`                           |
| No accelerator    | `cpu`                               |

Choose the `yolov9` model type; `mobiledet` is the older one. The [Status page](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#the-status-page) tells you which detector the device has, in its Hardware group.

To use a model on a device that's online, any of these works:

- On the control app's Detection page, [paste the model's ID](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#use-a-model-by-its-id) into **Use a model by its ID** and choose **Download and use**. The page needs the key, and does the rest.

- Pick the model in Frigate's **Settings > System > Detectors and model**.

- In Frigate's **Settings > Configuration editor**, replace the whole `model:` section with only the model's path, then choose **Save & Restart**:

  ```
  model:
    path: plus://<model id>
  ```

  Remove every other key under `model:`; Frigate+ supplies them.

Frigate checks a model before it saves the change: if the model isn't on the device yet, it fetches it with your key, and if the key is missing or wrong, the model id is wrong, or the device is offline, it refuses the change, shows why, and changes nothing. A model it accepts is on the device as two files in `/opt/traffic-monitor/frigate/config/model_cache/`, named after the model id: `<model id>` and `<model id>.json`. Frigate loads it when it restarts.

### A device without internet

Frigate downloads a model only when one of its two files is missing, so a device that's offline can use a Frigate+ model too:

1. On another computer, download the model from Frigate+. You get two files: `<model id>` and `<model id>.json`.
1. On the control app's [Detection page](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#upload-a-model), choose **Upload a model** and pick both files. You can also upload a package from whoever trained the model, or the two files from another device, which you can [download](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#download-a-model) from its Detection page.
1. Choose **Use** on the model. Frigate reads the two files when it checks the config, without contacting Frigate+, and the device restarts Frigate. If either file is missing, Frigate refuses the change, because it would have to download the model.

The key is then needed only to submit snapshots, which takes internet as well.

### A model of your own

You can also run a model that doesn't come from Frigate+. On the [Detection page](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#upload-a-model), upload the model's file with its `.json`, or upload the file alone and fill in what Frigate needs to know about it; the page writes the `.json`. Choose **Use**, and the page writes the model's `model:` section for you: its path, input size, input layout, model type, and label map.

To do it by hand instead, copy the model's file into `/opt/traffic-monitor/frigate/config/model_cache/` over SSH, and set `path: /config/model_cache/<file>` in the `model:` section. Unlike a `plus://` model, it also needs the keys that describe it: `width`, `height`, `input_tensor`, `input_pixel_format`, `input_dtype`, `model_type`, and `labelmap_path`. Frigate's [reference config](https://docs.frigate.video/configuration/advanced/reference) lists their values. Remove the `labelmap` lines the installer wrote: they rename labels by their number, for the model the device was installed with (see [Trucks and buses](#trucks-and-buses)). The model must suit the device's detector, as a Frigate+ model must.

### What the installer keeps

Running the installer with `-f` replaces Frigate's config with a fresh copy, but keeps the `model:` section you chose, however you set it, as long as it isn't the installer's own model. Comments inside the section are lost. After you change the accelerator, a kept model may not suit the new one, and the Status page says so. [What `-f` replaces](https://docs.trafficmonitor.ai/v0.8.0/reference/tmsetup/#what-f-replaces) and [Add an accelerator later](https://docs.trafficmonitor.ai/v0.8.0/reference/tmsetup/#add-an-accelerator-later) have the details.

### The Frigate+ check

The Status page's Configuration group has a **Frigate+** check. It compares the key with the `model:` section of Frigate's config and says whether Frigate could use the model:

| Status       | Meaning                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| ------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Passed       | Frigate+ isn't in use: no key and no Frigate+ model. Or Frigate runs the Frigate+ model the config names. Without a key, it runs from the files on the device, and you can't submit snapshots.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| Warning      | A key is set, but Frigate runs the installer's model, its own default model (on a device without a Coral), or one of your own. Snapshots can be submitted. Once Frigate+ has trained a model, set it as in [Use a model](#use-a-model); **Choose a model** opens the Detection page's box for its ID.                                                                                                                                                                                                                                                                                                                                                                                              |
| Problem      | Frigate can't use the Frigate+ model the config names. Either no key is set and the model's files aren't on the device, so Frigate can't download it (**Set the key** opens the API key panel in the Detection page's Frigate+ section), or the model isn't built for the device's detector; where Frigate's log says why, the check quotes it. Also a problem: the model id has characters an id can't have, or Frigate isn't answering and its log has an error, which the check quotes. When Frigate+ gave Frigate no token for the key, as with a wrong key, the check says so, and **Set the key** opens the same panel. See [If Frigate stops over a model](#if-frigate-stops-over-a-model). |
| Couldn't run | Frigate's config is missing or isn't valid YAML, or Frigate isn't answering and its log has no error to quote. Or Frigate is in safe mode for a reason other than the model, so whether it can use the model is unknown; the Apps group's **Frigate** check says why.                                                                                                                                                                                                                                                                                                                                                                                                                              |

When Frigate can't use its config, for example because of a model built for another detector, it starts in safe mode: it answers and looks healthy, but has no cameras and counts nothing. The Apps group's **Frigate** check reports that as a problem, whatever the cause, and quotes Frigate's messages. Fix the config in Frigate's configuration editor, then choose **Save & Restart**.

### If Frigate stops over a model

Frigate refuses a model it can't fetch when you save, so it ends up with one only in ways that skip that check:

- you edit Frigate's `config.yml` over SSH,
- the installer keeps the `model:` section with `-f` after the key was removed, or
- the key is removed or changed while the model's files aren't on the device yet.

Frigate then fails each time it starts, restarts every few seconds, and counts nothing. On the Status page, Frigate's row in the Services group says it restarted after failures, and the **Frigate** and **Frigate+** checks quote the last error in Frigate's log.

To get Frigate running again, do one of these:

1. On the Detection page, under **Other models on this device**, choose [**Use**](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#use-a-model) on **The installer's model** (on a device without a Coral, on **Frigate's built-in model**). While Frigate isn't answering, the device edits Frigate's config itself and restarts Frigate.
1. Enter the right key on the Detection page, under [Frigate+](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#frigate-plus). Saving it restarts Frigate, which then fetches the model.
1. Upload the model's two files on the Detection page, as in [A device without internet](#a-device-without-internet), and choose **Use**.
1. As a last resort, over SSH, open Frigate's config as root with `sudo nano /opt/traffic-monitor/frigate/config/config.yml` and replace its `model:` section with the installer's. Copy it from the [default Frigate config](https://github.com/glossyio/traffic-monitor/blob/main/container/frigate/config/config.yml.j2), where its `path` names the `.tflite` file in `model_cache`, or from a backup beside the file, if an earlier run of the installer with `-f` left one. That is the section of a device with a Coral; on a device with a Hailo or with no accelerator, replace the section with that device's lines under [A device installed before v0.8.0](#installed-before-080). Then restart Frigate with `sudo systemctl restart frigate.service`.

Running the installer with `-f` doesn't help, because it keeps the `model:` section.

Info

A wrong key on its own never stops Frigate. When it starts, Frigate contacts Frigate+ only to download a model whose files are missing, so a model whose files are on the device keeps running whatever the key.
