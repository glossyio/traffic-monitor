# Troubleshooting and FAQ

## Troubleshooting

The dashboard shows no counts

Follow the checklist in [First-time setup](https://docs.trafficmonitor.ai/v0.8.0/setup-guide/#7-check-the-counts). The usual causes, in order: detection is off in Frigate, the objects don't pass through `zone_capture`, or the camera isn't enabled in `config.yml`.

Counts, but no speeds

The radar must be enabled in [config.yml](https://docs.trafficmonitor.ai/v0.8.0/configuration/node-red-config/#sensorsradars) and named in the camera's `camera_radar`, `zone_radar` must cover the road, and the device must be at a shallow angle to the traffic. The Status page's [radar row](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#the-radar-check) says whether the radar is plugged in and read: a radar plugged in after Node-RED started needs a restart of Node-RED, and one added after the software was installed needs `bash traffic-monitor/script/tmsetup.sh -t node-red-tm`.

Frigate shows no camera image

Open **Camera feeds** from the home page, logged in as the administrator. If the `picam_h265_detect` stream plays there, the camera and its stream work, and the fault is between Frigate and the stream. Either the camera is off in Frigate's configuration editor, where `cameras: picam_h265:` needs `enabled: true`, or Frigate's video decoding is failing, which shows as ffmpeg errors in the `frigate.service` log. If the stream doesn't play, check the camera cable, then look at the `go2rtc_server.service` log in [System administration](https://docs.trafficmonitor.ai/v0.8.0/use/system-admin/index.md).

Detection is slow or misses objects

Without an AI accelerator, Frigate detects on the CPU and can't keep up with a busy road. [Hardware](https://docs.trafficmonitor.ai/v0.8.0/build-your-own-device-diy/recommended-hardware/#ai-accelerator) lists the supported accelerators. If you added one after installing, see [Add an accelerator later](https://docs.trafficmonitor.ai/v0.8.0/reference/tmsetup/#add-an-accelerator-later). With an accelerator, see [Tune object detection](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/index.md).

The home page opens on a computer but not on an Android phone

On Android 17, an app needs the **Nearby devices** permission to reach anything on the phone's own Wi-Fi network. Despite its name, the permission covers the local network. A browser without it times out on every device there, including your router's page and a Traffic Monitor on its own hotspot, while computers reach the device. Allow it once for each browser you use:

1. On the phone, open **Settings > Apps** and choose the browser.
1. Choose **Permissions > Nearby devices > Allow**.
1. Open the device's address again.

Chrome asks for the permission when you open a device's address and takes you to its **App info** page, where step 2 is the same. In Firefox, follow the steps yourself. Android's [local network protection](https://developer.android.com/privacy-and-security/local-network-permission) page describes the permission.

On the device's own hotspot, the phone's sign-in window opens the control app without the permission, and a browser needs one more step: keeping the network. See [Wi-Fi and the hotspot](https://docs.trafficmonitor.ai/v0.8.0/use/wifi-hotspot/#phones).

The hotspot doesn't show up on my phone

If its name is hidden, the phone doesn't list it. On Android, choose **Add network**, type the name, and tick **Hidden network**. See [Hide the name](https://docs.trafficmonitor.ai/v0.8.0/use/wifi-hotspot/#hide-the-name).

The first install seems stuck

Building Frigate's container image compiles ffmpeg on the device, which takes about 20 minutes with little output. Leave it running. The whole first install takes 30 minutes or more.

A database download fails

See [Data export](https://docs.trafficmonitor.ai/v0.8.0/ui/database/#download-the-database).

The Status page says the database schema is behind

Each time Node-RED starts, it updates the database's tables to the version the installed software expects. If an update fails, it's undone, and Node-RED runs on the old tables, where it may not be able to save new data. To see why it failed, run this over SSH or in Cockpit's terminal:

```
sudo journalctl -u node-red-tm | grep tmdb-migrate
```

If Node-RED started recently, the [diagnostics](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#download-diagnostics) on the Device page show the same lines. Restarting Node-RED tries the update again. If it fails again, [ask for help](https://docs.trafficmonitor.ai/v0.8.0/help-and-faq/where-can-i-get-support/index.md) and attach the diagnostics.

I edited config.yml and nothing changed

The Traffic Monitor reads the file again when you save it, so a change that doesn't take effect usually means a YAML error, such as a wrong indent or a missing space after a colon. The `node-red-tm.service` log in [System administration](https://docs.trafficmonitor.ai/v0.8.0/use/system-admin/index.md) shows the error. Fix the file before you restart the service; [config.yml settings](https://docs.trafficmonitor.ai/v0.8.0/configuration/node-red-config/index.md) explains why.

## Privacy

### What does the device record?

The database records what passed (a label such as `car`), when, how fast, and through which zones. It holds no images and no plate numbers with the default settings. Frigate keeps a cropped snapshot and a short clip of each detection for about an hour, so you can check what it saw, and you can turn that off. By default, the device sends no images or video anywhere: everything is processed on the device, and the database holds only metadata. It uploads nothing until an administrator turns on [sharing](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/index.md). The live view, the recordings, and Frigate's snapshots are behind the device's [login](https://docs.trafficmonitor.ai/v0.8.0/use/control-app/index.md), which decides who on your network can open the apps. It isn't a control on the images themselves: anyone with an account can see them, and they're ordinary files on the device's card. [Data and privacy](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/data-overview/#privacy) explains, and lists the features that would change what's stored.

### Why this design?

The Traffic Monitor is built privacy-first because we believe in:

- **Ethical and transparent monitoring.** The code, the architecture, and the models are open, so anyone can see what the device does, and operators, especially public bodies, can be held to account.
- **Community safety and trust.** Detection runs on the device, nothing is sent to an outside server unless you set it up, and the data stays in your control.
- **Unbiased data collection.** Detection runs without human bias, but machine learning models can carry [algorithmic bias](https://en.wikipedia.org/wiki/Algorithmic_bias). We use public-domain and open source models wherever possible and name the models in use.

To keep an area out of view, aim the camera so the area is out of frame. A motion mask doesn't hide it; see [Data and privacy](https://docs.trafficmonitor.ai/v0.8.0/data-and-payloads/data-overview/#privacy).

## Capacity

### How many objects can it track at once?

More than a busy street produces. The practical limit is objects hiding each other, as at the start of a race, where the camera can't see the person behind another.

The AI accelerator runs an inference in about 10 ms, which is about 100 inferences per second, and Frigate runs several inferences per frame when there's motion in several places. On a road with trees casting moving shadows, Frigate has been seen checking more than 18 motion regions and tracking 9 labeled objects at once, with inference time still around 9 ms. The video is decoded in hardware, and the CPU, which encodes the camera stream and runs motion detection, had headroom to spare. Frigate's discussions [#7491](https://github.com/blakeblackshear/frigate/discussions/7491) and [#18326](https://github.com/blakeblackshear/frigate/discussions/18326) explain how detections per frame are bounded.

A road where shadows produce many motion regions, all checked for objects
