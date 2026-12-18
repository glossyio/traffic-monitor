# Control app and login

The device's [home page](https://docs.trafficmonitor.ai/v0.8.0/use/home-page/index.md) is its control app. It holds the device's accounts, and one login there opens the apps your account may use: the dashboards, Frigate, the Node-RED editor, and the camera feeds. [Cockpit](https://docs.trafficmonitor.ai/v0.8.0/use/system-admin/#cockpit) has its own address and its own login. Its Status, Device, and Date and time pages show whether the device works and help you fix it; see [Check and fix the device](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/index.md). Its Detection page shows the object detection model and lets the administrator change it; see [Choose the detection model](https://docs.trafficmonitor.ai/v0.8.0/use/detection/index.md). Its Cameras page keeps each camera's settings in step with Frigate; see [Cameras](https://docs.trafficmonitor.ai/v0.8.0/use/cameras/index.md). Its home page lists the steps of setting up a place for the administrator; see [Set up this place](https://docs.trafficmonitor.ai/v0.8.0/use/home-page/#set-up-this-place). Its Location page records where the device is and how precisely the database stores it; see [Places and location](https://docs.trafficmonitor.ai/v0.8.0/use/location/index.md). Its Sharing page chooses whether the device uploads its data to a server and how much of its location goes with it; see [Share data](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/index.md). Its About page names the open source projects the device is built on and gives the license notices. These accounts belong to the device. They're separate from the Raspberry Pi user account you created when you imaged the card. That account's password is the **system password**.

What the login protects

The login keeps people on your network out of the apps. The device uses plain HTTP, so passwords and images cross your network unencrypted. Use the device on a network you trust.

## Claim the device

A device that has no administrator yet sends every page to setup. That happens on a new device, after an update from a version without the login, and after [`reset-admin`](#if-the-administrators-password-is-lost). Setup has five steps: a welcome page, the operator agreement, the administrator account, the system password, and sharing.

You need the **setup code**, eight letters and digits written as `XXXX-XXXX`. It comes from one of two places:

- **A pre-built unit:** the card that came with the device.

- **A device you installed yourself:** the end of the installer's output, in a line like this one:

  ```
  This device isn't claimed yet. Open http://tm-01.local/ (or its IP address) and enter the setup code ABCD-EFGH
  to create the administrator account. The code works once.
  ```

  The installer prints the same code on every run until the device is claimed. The installer's log, `~/tmsetup-<date>-<time>.log` on the computer that ran it, has the same output. On the device, `sudo tm-control card` shows the code with the device's hotspot name and password, and `sudo cat /etc/traffic-monitor/setup-code` shows the code alone.

To claim the device:

1. Open `http://<device>/`. [Home page and apps](https://docs.trafficmonitor.ai/v0.8.0/use/home-page/index.md) explains how to find the address. On the device's own hotspot, the phone's sign-in window opens it for you; see [Wi-Fi and the hotspot](https://docs.trafficmonitor.ai/v0.8.0/use/wifi-hotspot/index.md).
1. Choose **Start setup**, read the operator agreement, and accept it.
1. Enter the setup code, then a username and password for the administrator account. Usernames are 3 to 32 characters: lowercase letters, digits, dots, dashes, and underscores. Passwords are at least 10 characters.
1. Choose **Claim this device**. You're logged in as the administrator.
1. Set a new [system password](#the-system-password), or choose **Skip and keep the current password**.
1. Choose **Not now**, or, on a device that already has a ThingsBoard access token, set up [sharing](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/index.md). Nothing is shared unless you turn it on, and the Sharing page is there later.

Step 3 of setup creates the administrator account

To read the operator agreement again later, open **About** in the menu and choose **operator agreement**. Everyone with an account can read it.

The code works once. After several wrong codes, setup makes you wait before the next try, a little longer after each wrong code.

When the operator agreement changes

An update can bring a new version of the operator agreement. Until the administrator accepts it, nobody can open the apps. The administrator sees the new version after logging in. Viewers see **Waiting for an administrator** until it's accepted.

## The system password

The system password is the password of the Raspberry Pi user account: the one you log in to Cockpit and SSH with. Setup offers to change it, with a **Use the same password as my account** checkbox. With the box ticked there is one password to remember and no spare, because the system password is how a lost administrator password is reset. Skip the step to keep the password the account has. On a device that came with a printed card, that is the system password on the card; set a new one if anyone else has seen the card.

To change it later, an administrator opens **System password** on the [Device page](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#system-password). Nothing shows the current password. Cockpit's **Accounts** page and `passwd` in a terminal work too.

If someone else installed the device, you may not know the account's name. Setup's system-password step, the Device page's **System password** section, and the home page's **Cockpit** tile show it to the administrator.

## Log in

Open the home page or any app. Without a session, the device shows its login page, then takes you to the page you asked for. You stay logged in for a week, and using the device keeps the session going. To log out, choose **Log out** in the menu. Frigate's own **Logout** also logs you out of the device.

After five wrong passwords in a row, the device makes you wait before the next try: a few seconds at first, and twice as long after each further wrong password, up to 5 minutes. It counts wrong passwords for the account and for the address they come from, so a wait for an account applies on every phone and computer. Sessions that are already logged in keep working. The count clears 15 minutes after the last wrong password, or when the login succeeds.

## Administrators and viewers

Each device has one administrator, the account created when it was claimed, and any number of viewers.

| App or page                                                                                     | Administrator                                                                                        | Viewer                                                                                                       |
| ----------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| Dashboard and Legacy Dashboard                                                                  | Yes                                                                                                  | Yes                                                                                                          |
| Downloads on the [Data export](https://docs.trafficmonitor.ai/v0.8.0/ui/database/index.md) page | Yes                                                                                                  | No                                                                                                           |
| Frigate: live view, review, and explore                                                         | Yes                                                                                                  | Yes                                                                                                          |
| Frigate: settings and the configuration editor                                                  | Yes                                                                                                  | No                                                                                                           |
| Node-RED editor and Camera feeds                                                                | Yes                                                                                                  | No                                                                                                           |
| The **Users** page                                                                              | Yes                                                                                                  | No                                                                                                           |
| Status, Device, and Date and time pages                                                         | Yes                                                                                                  | Read only; see [What viewers see](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#what-viewers-see) |
| The setup steps on the home page                                                                | Yes; see [Set up this place](https://docs.trafficmonitor.ai/v0.8.0/use/home-page/#set-up-this-place) | No                                                                                                           |
| The **Detection** page                                                                          | Yes                                                                                                  | Read only; see [The Detection page](https://docs.trafficmonitor.ai/v0.8.0/use/detection/#the-detection-page) |
| The **Cameras** page                                                                            | Yes                                                                                                  | No                                                                                                           |
| The **Software update** page                                                                    | Yes                                                                                                  | No                                                                                                           |
| The **Location** page                                                                           | Yes                                                                                                  | No                                                                                                           |
| The **Sharing** page                                                                            | Yes                                                                                                  | Read only; see [What viewers see](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#what-viewers-see) |
| The **About** page                                                                              | Yes                                                                                                  | Yes                                                                                                          |

A viewer who opens an administrator's app from a link sees a page that says so, with a way back to the home page.

Cockpit uses the Raspberry Pi user account, not these accounts.

### Add a viewer

1. Open **Users** from the menu.
1. Under **Add a viewer**, enter a username and a password, and choose **Add viewer**.
1. Give the person the username and password.

Each viewer's menu on the **Users** page has **Set a new password**, which also logs them out everywhere, and **Remove**.

## Change your password

Open **Account** from the menu. Under **Change your password**, enter your current password and the new one. Every other browser and phone where you were logged in is logged out; this one stays logged in. Wrong current passwords count toward the same wait as wrong logins.

**Log out everywhere**, on the same page, ends your sessions in every browser and on every phone, including the one you're using. Use it if you logged in on a device that isn't yours.

## If you forget a password

- **A viewer's password:** the administrator sets a new one on the **Users** page.
- **The administrator's password:** see the next section.
- **The system password:** the administrator sets a new one in **System password** on the Device page.

### If the administrator's password is lost

Someone who can log in to the device with the Raspberry Pi user account can start over. On a device that came with a printed card, the card has the account's name and its system password, unless the password has been changed since. Such a device has SSH turned off, so use Cockpit's terminal. Open a terminal over SSH, or in Cockpit at `http://<device>:9090`, and run:

```
sudo tm-control reset-admin
```

It removes every account, the administrator and all viewers, and prints a new setup code. Then [claim the device](#claim-the-device) again with that code. Your data and settings stay as they are.

## While an update runs

When an administrator starts an update from the **Software update** page (see [Update the software](https://docs.trafficmonitor.ai/v0.8.0/build-your-own-device-diy/update/index.md)), everyone who is signed in sees a line about it at the top of the home page: **An update to 0.8.1 is running** while it goes. Afterwards the line stays for a day after an update finishes or fails, for a day after the last step of one that stopped before it finished, and, for one that was cut off while it switched, until it is finished. An administrator's line has a **See it** button that opens the Software update page. A viewer sees the line alone. The line follows the update by itself while it runs.

Near the end the device stops answering for a few minutes while it switches to the new version. The Software update page says so and keeps trying. A page that can't reach the control app at that time says **The device is updating** instead of the control app isn't answering, and opens the app again by itself when the device answers. An app that you open meanwhile shows a page that says the Traffic Monitor is updating and tries again every 30 seconds. You don't need to do anything. The page also says that if it is still there after an hour, you should open Cockpit and restart the device, which finishes the update. The device's address `/update-switching` is what tells these pages that an update is under way. It answers anyone on your network with only a yes or a no.

## If the control app is down

When the control app doesn't answer, the apps can't check your login. Every app then shows a page that says the control app isn't answering, and the home page says **The control app isn't answering**. (While an update switches, they say that the device is updating instead; see [While an update runs](#while-an-update-runs).) To start it again:

- In a browser, open Cockpit at `http://<device>:9090`. It doesn't need the control app. Log in with your Raspberry Pi user account, go to **Services**, open `tm-control.service`, and restart it.

- Over SSH, run:

  ```
  sudo systemctl restart tm-control.service
  sudo journalctl -u tm-control.service -n 50   # if it stops again, the reason is in its log
  ```

An app that's down while the control app works, such as Frigate during a restart, shows a `502 Bad Gateway` error instead. [System administration](https://docs.trafficmonitor.ai/v0.8.0/use/system-admin/index.md) covers the services and their logs.
