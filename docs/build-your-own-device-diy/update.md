---
description: Update the Traffic Monitor software on a device that is already installed, and what an update keeps and replaces.
---

# Update the software

!!! tip "Update from the control app"

    An administrator can also update from the control app's **Software update** page: **Check for updates** asks GitHub for the newest version of the device's channel, and shows what it brings: a release's notes, or, on the Development channel, the pull requests merged since the installed version. The page also lists what could stop an update, such as too little free storage or a restart that is waiting, and keeps a history of the updates it ran. The update button, **Update to** that version, downloads, builds, and installs it, with the device keeping the old version running until the switch. The update saves the settings as a restore point, but not the counted data, so [download a copy of the database](../use/sharing.md#download-your-data) first. It can't install a version that needs the installer, and it can't update a device with the Plate Recognizer add-on or one with a detector that needs a driver; for those it says so and points to [Update with the installer](update-with-the-installer.md). Those steps always work, except while such an update is running: the installer then stops and asks you to wait.
