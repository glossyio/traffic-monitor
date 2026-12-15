traffic-monitor
==============

Traffic monitoring solution node-red flow

### About

Traffic Monitor built with edge ML for object detection and radar for speed monitoring. Learn more at www.trafficmonitor.ai

### package-lock.json

The image installs Node-RED's modules with `npm ci` from this lock, so every build installs the same versions. Remake it after you change `package.json`, or `tmsetup_node_red_tm_version` and its digest in `script/ansible/roles/tmsetup/vars/main.yml`; `script/tests/test_node_red_lock.py` fails until you do. Run the commands below from the repo root. They make the lock inside the image the Containerfile builds from, with that image's npm, which is also the npm that runs `npm ci`. npm starts from the packages installed in the image, so Node-RED's own dependencies keep the versions the image was built with. npm keeps their addresses and hashes in `node_modules/.package-lock.json`, but uses that record only when it's newer than every folder in `node_modules`, and in the image it isn't; `touch` makes npm use it.

```sh
vars=script/ansible/roles/tmsetup/vars/main.yml
image="docker.io/nodered/node-red:$(sed -n "s/^tmsetup_node_red_tm_version: '\(.*\)'$/\1/p" $vars)@$(sed -n "s/^tmsetup_node_red_tm_image_digest: '\(.*\)'$/\1/p" $vars)"
lock=container/node-red-tm/data/package-lock.json
podman run --rm -i --entrypoint sh "$image" -c 'touch node_modules/.package-lock.json && cat > package.json && npm install --package-lock-only --omit=dev --no-audit --no-fund >&2 && cat package-lock.json' < container/node-red-tm/data/package.json > "$lock.new" && mv "$lock.new" "$lock"
```

`overrides` in `package.json` moves two packages that Node-RED and the broker node pin to versions with known vulnerabilities: `ws` 7.5.13, which Node-RED's editor uses, to 7.5.14, and `mongodb` to 7.10.0. The override names `ws@7.5.13` so that the MQTT client's own `ws` 8 stays where it is; `script/tests/test_node_red_lock.py` checks both. Remove an override when a new Node-RED or broker node brings a fixed version itself. Don't run `npm audit fix` here: it replaces Node-RED with an old release, because `package.json` asks for any version of it.

When only an override changes, remake the lock from the committed one instead, so that only the packages the overrides touch move. Run these from the repo root:

```sh
vars=script/ansible/roles/tmsetup/vars/main.yml
image="docker.io/nodered/node-red:$(sed -n "s/^tmsetup_node_red_tm_version: '\(.*\)'$/\1/p" $vars)@$(sed -n "s/^tmsetup_node_red_tm_image_digest: '\(.*\)'$/\1/p" $vars)"
cd container/node-red-tm/data
tar c package.json package-lock.json | podman run --rm -i --entrypoint sh "$image" -c 'mkdir /tmp/lock && cd /tmp/lock && tar x && npm install --package-lock-only --omit=dev --no-audit --no-fund >&2 && cat package-lock.json' > package-lock.json.new && mv package-lock.json.new package-lock.json
```

### upload-lists.json

What the ThingsBoard upload may send. `settings.js` reads it when Node-RED starts and puts it in the global context as `upload_lists`, and the "upload gate" function on the `thingsboard` tab sends only what it lists:

- `telemetry`: the kinds of telemetry, such as `event` and `radar`.
- `attributes`: the client attributes.
- `event`: the fields of an event. A field that isn't listed is saved on the device and left out of the upload.
- `deployment`: the fields of a deployment row, in the telemetry's two lists and in each sensor's entry of the `deployments` attribute, which includes how the sensor is mounted (`heading_deg`, `pitch_deg`, `height_m`, `view_distance_m`, `mount`) and the place's time zone (`timezone`, on the rows only: the attribute's entries don't carry it). It also lists the eight facts about where a radar points and the street in its view (`road_angle_deg`, `lane_distance_m`, `lane_width_m`, `lanes_inbound`, `lanes_outbound`, `turn_lane`, `inbound_side`, and, for a radar or a camera, `intersection`). A field that isn't listed is left out of the upload. `test_every_deployment_row_key_is_on_the_upload_list` checks that every key the engine's rows and the attribute's template write is on it.
- `watch_camera` and `watch_radar`: the fields of the watch log's camera and radar rows, which go out as the telemetry kind `watch`. `test_watch_fields_agree` checks each list against the table's columns and the INSERT that writes it.
- `setup_device`, `setup_camera`, and `setup_radar`: the fields of the setup history's device, camera, and radar rows, which go out as the telemetry kind `setup`. The device and camera lists are their tables' columns less `model_title`, `model_file`, and `profile`, which are names a person typed and stay on the device; the radar list is all thirteen columns of `setup_radar`. A camera row's `zones` leaves with only the zones that are on, and not at all for a camera that isn't captured; that rule is in the setup engine and the upload gate, not on a list.
- `setup_radar_other_answers`: the keys a radar row's `other_answers` object may carry. The gate leaves out any other key, and a listed key whose value isn't text or a number. The list is the radar setup engine's `OTHER` list, in its order; `test_setup_fields_agree` checks the two against each other.

Keep one name per line, so that two changes that each add a name don't conflict. When the file is missing or isn't JSON, `upload_lists` is `null` and the gate sends nothing. The installer copies the file on every run and restarts Node-RED when it changes. The gate sends nothing when any list is missing. A new event column goes in this list, or in `KEPT_ON_THE_UNIT` in `script/tests/test_node_red_flows.py` when it stays on the device; `test_event_fields_agree` checks the list against the flows and the schema. A new setup column goes on its list, or in `SETUP_KEPT_ON_THE_UNIT` in the same file when it stays on the device; `test_setup_fields_agree` and `test_every_setup_radar_column_is_on_the_upload_list` check it.
