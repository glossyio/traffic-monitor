---
description: Update the Traffic Monitor software from the control app's Software update page, what each check before an update means, and what to do when an update stops.
---

# Update the software

An administrator updates the Traffic Monitor software from the control app's **Software update** page. Viewers don't have the page; [While an update runs](../use/control-app.md#while-an-update-runs) says what they see. The device downloads and builds the new version while the old one keeps counting, and switches to the new version at the end.

!!! info "A device on a version before 0.8.0"

    A device on a version before 0.8.0 has no Software update page, so an administrator finds no **Software update** in the menu. Update such a device once with the installer, as [Update with the installer](update-with-the-installer.md) describes; later updates can use the page. That page also covers the other cases the Software update page sends you to the installer for, such as a device with the Plate Recognizer add-on.

## Before you update

* Read the release's notes. Once a check finds a release, the page shows them under **Release notes**, with a link to the whole release on GitHub.
* Save a copy of the database, as [Back up the device](../use/backup.md) describes. The update saves the settings as a restore point, but not the counted data.
* Keep the device connected to the internet until the switch. It downloads the new version and everything the version needs before it changes anything.
* Allow the time. In the page's words, downloading and building the new version can take half an hour. Then the device stops counting, and the page stops answering, for about 3 minutes while it switches, and longer if it restarts.
* Open the guides you need while you have the internet. The page's links to this site need it, and each one says so. On the unit's own hotspot, it also says that the hotspot has none.

## Choose a channel

Open **Software update** from the menu. Under **Channel**, the channel the device is on is already chosen.

| Channel | What it offers |
|---|---|
| **Stable releases** | The latest release. Most devices should run this. The page shows the release's notes. |
| **Development (newest, can break)** | The newest work merged into the project, before it is released. Instead of notes, the page lists the pull requests merged since the installed version, under **Changes since this version**. |

A device on Development goes back to Stable only when the next release comes out, because an update never installs an older version.

## Check for updates

Choose **Check for updates**. The device asks GitHub nothing until you press it, and no more than once a minute. It sends the repository's name and the installed version's commit id, and no device name, serial number, or location; [What Check sends to GitHub](../development/software-update.md#what-check-sends-to-github) lists all of it. If GitHub can't be reached, the page says so under the button. If you check again within a minute, or GitHub is limiting requests from your network, it says how long to wait.

| The page says | What it means |
|---|---|
| "Version 0.8.1 is available", or on Development, "12 changes since this version are available" | An update is available. The notes or the changes follow, then the checks below and the **Update to** button. |
| "This device is up to date." | There is nothing to install. |
| "This device is newer than the latest release." | The device runs a newer version than the channel offers, such as a Development version checked against Stable. There is nothing to install. |
| "This device can't be updated from here. Update it with the installer." | Use [Update with the installer](update-with-the-installer.md). |

## The checks before a start

Under **Before you start**, above the button that starts an update, the page lists what could stop it. A row shown as a problem stops a start, and the button stays disabled until it is fixed. A warning doesn't stop anything.

| Check | Stops a start | What to do |
|---|---|---|
| **Update source** | Yes | The device doesn't record where its updates come from, and **Check for updates** is disabled. Use [Update with the installer](update-with-the-installer.md). |
| **Plate Recognizer add-on** | Yes | An update doesn't rebuild the add-on. Use [Update with the installer](update-with-the-installer.md). |
| **Update running** | Yes | Wait for it to end. While an update runs, the page shows its stages instead of the checks. |
| **Update cut off** | Yes, but not **Finish the update** | An update was cut off while it switched. Finish it first; see [If an update stops](#if-an-update-stops). |
| **Internet** | No, a warning | Connect the device to the internet. The update downloads the new version first. |
| **Free storage** | Yes | Free some space, for example by keeping Frigate's recordings for fewer days. The update needs 8 GB plus 1.2 times the size of the database, and the row gives both numbers. |
| **Power** | No, a warning | Do what the row says, such as checking the power supply and its cable, before a long build. |
| **Clock** | Yes, when the date is before 2026 | Set the date and time on the [Date and time page](../use/device-health.md#the-date-and-time-page). A clock with no time source is only a warning. |
| **Restart waiting** | Yes | Restart the device with **Reboot the device** on the [Device page](../use/device-health.md#reboot-or-shut-down), then come back. |
| **Installed files changed** | No, a warning | Files of the installed version were changed by hand. An update replaces them. |

The first four rows and **Installed files changed** show only when they apply. When there is an update to start, the other five always show; otherwise only the ones that need a look do. A check the device can't make says so and stops nothing. A clear list isn't a promise: the update checks again by itself when it starts, and if it stops, the page says why.

## Start the update

![The Software update page in the control app on a computer, with an update on offer on the Development channel: the Channel choice, Check for updates, the changes since this version, the Before you start checks, the sentence about the restore point and backing up, and the Update to button](../assets/images/software-update-page.png)

Choose the button that names the update: the version, such as **Update to 0.8.1**, or on Development the commit, such as **Update to commit 2da617a**. The page asks first and says how long it takes; choose **Start the update**. The page then lists the update's stages as it goes through them:

| Stage | What the device does |
|---|---|
| **Download** | Downloads the new version from GitHub. |
| **Check** | Checks that it is the version the check found, and that it can be installed on this device. |
| **Prepare** | Downloads what the new version needs, and tries its changes to the settings. |
| **Build** | Builds the new version's apps. |
| **Restore point** | Saves the settings. |
| **Switch** | Stops the apps, installs the new version, and starts it. The device stops counting and stops answering for about 3 minutes. |
| **Restart** | Restarts the device, only when the new version needs it. |
| **Verify** | Waits for the new version to answer. |
| **Clean up** | Removes what the update no longer needs. |

You can close this page. The update carries on. Nothing in use changes before **Switch**: until then the device runs and counts with the old version.

Everyone signed in sees a line about the update on the home page, and the pages that can't reach the device during the switch say that it is updating and try again by themselves; see [While an update runs](../use/control-app.md#while-an-update-runs), and the **Software update** row on the [Status page](../use/device-health.md#the-status-page).

When the update is done, the page says "Updated to 0.8.1" and that the settings from before are saved on the device as a restore point. If you had the page open during the update, choose **Reload** to get the new version's page.

## If an update stops

Under **Last update**, the page says how the last update ended and, when it stopped, shows its stages. A start that the device refused shows above it, under **The update didn't start**. **Try again** starts the same version again, after asking. When a check stops it, the button is disabled and the check shows above it. Find the words on your screen in the first column:

| The page shows | What it means | What to do |
|---|---|---|
| A reason that says "nothing was changed", or that ends "then try again", and **Try again** | The update stopped before the switch. The device still runs the old version. | Do what the reason says, such as connecting the device, freeing space, or restarting it. Where it says "The log below has the details", open **Log** at the end of the page. Then choose **Try again**. |
| "The update stopped before it finished (a restart or a power cut)." | A restart or a power cut stopped the update. With "Nothing was changed.", it stopped before the switch and the device runs the old version. Without it, the switch had begun, and the device may be on the new version. | With "Nothing was changed.", choose **Try again**. Without it, look at the [Status page](../use/device-health.md#the-status-page) first, and choose **Try again** if the device isn't working: it installs the same version again. |
| "The update was cut off while it was switching." and **Finish the update** | The switch began and didn't end. | Choose **Finish the update**, or restart the device: the update finishes when it starts. No other update can start before this one is finished. |
| "The update failed while it switched to the new version" or "The new version didn't answer in time after the switch", then "The device may be on the new version, so look at the Status page." | The apps were started again. The device may be on the new version. | Look at the [Status page](../use/device-health.md#the-status-page). If the device isn't working, connect it to the internet and choose **Try again** once: it installs the same version again. A try that fails at **Download** can't be tried again, and each try saves the settings as they are then as a new restore point. The device keeps the two newest, so a second try loses the one from before the update. If it fails again, [ask for help](../help-and-faq/where-can-i-get-support.md) and send the [diagnostics](#when-you-ask-for-help). Contributors: [Restoring by hand](../development/software-update.md#restoring-by-hand). |
| A reason that ends "Update it with the installer.", and **How to update with the installer** | This device, or this version, can't be updated from the page. | Use [Update with the installer](update-with-the-installer.md). |
| "Another install or update is running on this device. Wait for it to end." | Someone is running the installer, or an update is still ending. | Wait, then try again. |
| "The version the last check found isn't offered any more", "That version isn't newer than the one installed", or "That isn't the version the last check found" | The last check is out of date. | Choose **Check for updates** again. |
| "The update failed. The log below has the details." | The update failed in a way the page has no words for. | Open **Log** at the end of the page, then try again. If it fails again, [ask for help](../help-and-faq/where-can-i-get-support.md) with the diagnostics. |
| "The device's data comes from a newer version than that one, so it wasn't installed." | The version on offer is older than the one that last changed the device's data. | Wait for a newer version and choose **Check for updates** again, or use [Update with the installer](update-with-the-installer.md). |
| No **Try again** under a failed update | Trying the same version again would fail the same way. | Do what the reason says. |

### The page says the device is updating for more than an hour

While the device switches, a page that can't reach it says that the Traffic Monitor is updating and tries again every 30 seconds. If you still see that page after an hour, restart the device from Cockpit:

1. Open [Cockpit](../use/system-admin.md#cockpit) at `http://<device>:9090/`, with the name or address you use for the home page.
2. Log in with your Raspberry Pi user account.
3. Restart the device: on the **Overview** page, choose **Reboot**.

The update finishes when the device starts.

## History

**History**, near the end of the page, lists the updates the page has run, newest first. Each row shows the versions it went between, such as 0.8.0 → 0.8.1, how it ended (such as "Updated" or "Stopped before it finished"), and when. The page lists the newest 20, and the device keeps 50. The history starts with the version that brought the Software update page; updates from before it, and updates with the installer, aren't in it.

## When you ask for help

Send the diagnostics with your question: **Download diagnostics** on the Device page saves them, and they hold the update's state, its history, and the end of its newest log; see [Download diagnostics](../use/device-health.md#download-diagnostics). The **Log** panel at the end of the Software update page shows the end of the update's log, with **Refresh** and a button that copies it.
