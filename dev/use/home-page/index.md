# Home page and apps

Open `http://<device>/` in a browser on the same network. `<device>` is the hostname you set when you imaged the card, followed by `.local` (for example `http://tm-01.local/`), or the device's IP address.

The home page is the device's [control app](https://docs.trafficmonitor.ai/dev/use/control-app/index.md). A new device first asks you to claim it with its setup code; after that, the home page and every app ask you to log in. The home page shows the device's name, software version, serial number, and time, a one-line summary of its health, and links to the apps your account can open. Its menu has **Status**, **Device**, and **Date and time** (see [Check and fix the device](https://docs.trafficmonitor.ai/dev/use/device-health/index.md)), **Network** (see [Wi-Fi and the hotspot](https://docs.trafficmonitor.ai/dev/use/wifi-hotspot/index.md)), **Detection** (see [Choose the detection model](https://docs.trafficmonitor.ai/dev/use/detection/index.md)), **Cameras** and **Location** for administrators (see [Cameras](https://docs.trafficmonitor.ai/dev/use/cameras/index.md) and [Places and location](https://docs.trafficmonitor.ai/dev/use/location/index.md)), **Sharing** (see [Share data](https://docs.trafficmonitor.ai/dev/use/sharing/index.md)), your **Account**, the **Users** page for administrators, **About**, and **Log out**.

| Link             | Path                    | What it is                                                                                                                                                                                                                                                                                                                                                                | Who can open it                                                                    |
| ---------------- | ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| Dashboard        | `/dashboard/`           | The Traffic Monitor dashboards: [Monitoring](https://docs.trafficmonitor.ai/dev/ui/monitoring/index.md), which opens first, [Movements](https://docs.trafficmonitor.ai/dev/ui/movements/index.md), and [Data export](https://docs.trafficmonitor.ai/dev/ui/database/index.md). Switch pages in the sidebar.                                                               | Any user. The Data export downloads need an administrator.                         |
| Frigate          | `/frigate/`             | Object detection: live view, detections with snapshots and clips, zones, masks, and the Frigate settings. See [Tune object detection](https://docs.trafficmonitor.ai/dev/configuration/frigate-config/index.md).                                                                                                                                                          | Any user. Frigate's settings need an administrator.                                |
| Legacy Dashboard | `/ui/`                  | The older dashboard, with the same counts and speed statistics as Monitoring. It's the only dashboard that shows [air quality](https://docs.trafficmonitor.ai/dev/add-ons/air-quality/index.md) readings, and the Monitoring dashboard's counts follow its camera and radar selection. Its System Settings tab shows the device's name, time zone, and software versions. | Any user                                                                           |
| Node-RED editor  | `/nr/`                  | The flow editor, for developers. See [Dev environment](https://docs.trafficmonitor.ai/dev/development/dev-environment/index.md).                                                                                                                                                                                                                                          | Administrators                                                                     |
| Camera feeds     | `/feeds/`               | The camera streams the Pi camera produces, for checking that the camera works. It's for watching only: go2rtc's settings, stream editor, and log pages aren't available here.                                                                                                                                                                                             | Administrators                                                                     |
| Cockpit          | `http://<device>:9090/` | Services, logs, containers, and a terminal. See [System administration](https://docs.trafficmonitor.ai/dev/use/system-admin/#cockpit).                                                                                                                                                                                                                                    | Administrators see its link. Anyone with the Raspberry Pi user account can log in. |

Cockpit is the one app with its own port. It asks for the Raspberry Pi user account, not your control app login.

## Set up this place

While a unit still has setup to do, the administrator's home page shows a list called **Set up this place**, under the device card and above the apps. It follows the steps of [First-time setup](https://docs.trafficmonitor.ai/dev/setup-guide/index.md): **Clock**, **Location**, **Mounting**, **Detection**, **Zones**, and **First count**. Above the rows it says how many are done, such as **1 of 6 done**, and reminds you to do them with the unit mounted where it will count.

Each row shows a mark (a tick when the step is done, an open circle when it isn't, a triangle when it needs a look, a cross when something is wrong, a question mark when it couldn't be checked) and the check's own words. A step that isn't done usually has a link to the page where you do it; **First count** has none while it waits for detection. They are the same findings as the [Status page](https://docs.trafficmonitor.ai/dev/use/device-health/#setup-steps), which describes when each step is done. **Wi-Fi** and **Sharing** are listed after the six, with no mark, because they're optional and never counted. While the list shows and the page is on screen, the home page reads the device's checks again every 10 seconds, so a row turns to done soon after you finish it on another page.

- **Who sees it:** only the administrator. Viewers see no list.
- **When it goes:** when all six steps are done. After that it stays gone at this place. A step that later stops working, as when detection is turned off or Frigate stops, shows as a problem in the device card's sentence and on the Status page, not as a step. The list comes back when a step is new again, as when a camera is added.
- **Hide:** the **Hide** button under the rows hides the list. The device remembers it for the place the unit is at, so it stays hidden on every phone and computer, not just the one where you pressed it. Under the rows, **Moving the unit? Add the new place and deploy there** links to the [Location page](https://docs.trafficmonitor.ai/dev/use/location/index.md).
- **Show it again:** while the list is hidden and still has work to show, the Status page tells the administrator so, with a **Show the setup steps on Home** button.
- **After a move:** the list comes back by itself when the unit moves to another place, or its mounting changes to say it moved or turned, because the steps for the new place aren't done. See [Move or turn the device](https://docs.trafficmonitor.ai/dev/use/location/#move-or-turn-the-device).

Hide needs a place in use. A device that has none says "This device has no place in use yet."

## Getting back to the home page

Every app except Cockpit shows a small home button. Press it to come back to the home page. Viewers see it on the dashboards and Frigate. Administrators also see it on the Node-RED editor and the camera feeds.

- **Move it** if it covers something: drag it to either side of the window, at any height. It settles on the nearer side.
- **Tuck it away** by dragging it all the way to the left or right edge of the window and letting go there. A thin handle stays on the edge; press the handle to bring the button back. With the button selected from the keyboard, **Escape** tucks it.
- **Each app remembers its own spot**, separately in each browser.

On a computer the button also shows the device's name. If you share a screenshot of an app and would rather the name weren't in it, tuck the button first. On a narrow screen, such as a phone held upright, the button is the icon alone.

In an Android phone's sign-in window

The window that opens when a phone joins the device's hotspot has gestures of its own: dragging down reloads the page, and a drag that starts near a side goes back or forward. So there the button is hard to move. Pressing it and tucking it still work. To place the button where you like, open the device on a laptop or desktop computer instead.

The control app's tab, from the login page on, and the tab of each app with the button start with the device's name, so you can tell several devices apart in one browser window.

Finding the device's address

- If you set a hostname in Raspberry Pi Imager, `http://<hostname>.local/` works from most computers and phones on the same network.
- Otherwise, look the device up in your router's list of connected devices, or see [Find the IP address of your Raspberry Pi](https://www.raspberrypi.com/documentation/computers/remote-access.html#ip-address).
- A device whose Wi-Fi isn't on a network it knows runs its own hotspot. Join it, and your phone's sign-in window opens the home page; or open `http://10.42.0.1/`. See [Wi-Fi and the hotspot](https://docs.trafficmonitor.ai/dev/use/wifi-hotspot/index.md).

If the home page doesn't load

Apart from Cockpit, the apps accept connections only from the device, so they have no address of their own on your network. If the apps show a page saying the control app isn't answering, restart it as described in [If the control app is down](https://docs.trafficmonitor.ai/dev/use/control-app/#if-the-control-app-is-down). If nothing loads, open Cockpit at `http://<device>:9090`, log in with your Raspberry Pi user account, and check the services as described in [System administration](https://docs.trafficmonitor.ai/dev/use/system-admin/index.md). [Network ports](https://docs.trafficmonitor.ai/dev/reference/network/index.md) lists what the device opens. If the home page loads on a computer but times out on an Android phone, the phone's browser needs a permission; see [Troubleshooting](https://docs.trafficmonitor.ai/dev/help-and-faq/frequently-asked-questions/#troubleshooting).
