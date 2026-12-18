# Choose the detection model

The control app's **Detection** page shows what the device looks for and which AI model does the looking, and lets the administrator change the model without SSH. [Frigate](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/index.md) runs the model on the device's detector: a Coral or Hailo accelerator, or the processor when there's none. To get a better model for a difficult site, see [Better models](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/#better-models).

## The Detection page

**Detection** is in the control app's menu, after **Device**. The page opens with a line on what it's for, then four sections:

- **Object detection** gives the **Detector**, such as `edgetpu` for a Coral, and the **Running model**. It also tells you when Frigate isn't answering.
- **Model in use** is the model Frigate runs, as one card. The card holds everything about the running model, including [the objects it recognises and the objects the device tracks](#what-the-model-recognises). The card is always there once the page has loaded the models, even when Frigate isn't answering or doesn't name its model. The section is left out only when the page can't load the models.
- **[Frigate+](#frigate-plus)** is how to get a Frigate+ model, and where administrators set the API key and use a model by its ID.
- **Other models on this device** lists the rest, and its title counts them.

Each model is a card with its name, its kind (Frigate+ or local), and when it was trained and what it's built for (when it says). Select **Files and objects** on a card to see its files, with their sizes and the start of each file's SHA-256 hash, and [the objects it recognises](#what-the-model-recognises). A model with no list of objects has **Files** instead, and the running model's card with no files has **Objects**. A mark says when the model is:

| Mark                       | Meaning                                                                       |
| -------------------------- | ----------------------------------------------------------------------------- |
| In use                     | Frigate runs this model.                                                      |
| can't run on this detector | The model is built for another detector than the device's, so **Use** is off. |
| incomplete                 | The model has its file but not its `.json`, or the other way round.           |

The model the installer set up is shown as **The installer's model**. It has no `.json`, and it can't be deleted. A device without a Coral has no installer's model: Frigate then runs its own built-in model until you choose another, and the page shows it as **Frigate's built-in model**, which can't be deleted either. The installer still gives Frigate's built-in model its settings, and **Use** on **Frigate's built-in model** puts those back.

Everyone who can log in sees the models, the object lists, and the Frigate+ text. Administrators also get **Upload a model**, under the **Other models on this device** heading, then **Use**, **Download**, and **Delete** on each model, the Frigate+ API key, and **Use a model by its ID**. While Frigate runs another model, the device's default (the installer's model, or Frigate's built-in model on a device without a Coral) has a **Use** of its own.

When Frigate isn't answering, the page says so and shows what Frigate's config file says. The same when Frigate started in safe mode because it couldn't use its config: the page says so, nothing is detected meanwhile, and **Use** on a model, or on the installer's model, gives Frigate a config it can run. In both cases the model in use still has its card, made from the config file. The objects Frigate tracks aren't known while it's down, so that list is empty, and the recognised list is there only when the model has a `.json` or the installer's labels file. A model that Frigate runs but the device has no entry for gets a card too, named for the model or **Unknown model**.

## Upload a model

A model is a model file and a small `.json` file beside it, its *sidecar*, which tells Frigate how to use it. Choose **Upload a model** under **Other models on this device**, then pick one of these:

- **A package** from whoever trained the model: a zip or tar.gz with the model file and its `.json` at the top level, not inside a folder. A zip must be stored or deflate-compressed, which is what ordinary zip tools make. If the package has a `SHA256SUMS` file, the device checks the files against it.
- **The two files**, the model file and its `.json`. The `.json` must be named for the model file: `mine.tflite` and `mine.tflite.json`. The page sends the `.json` first.
- **A model file alone.** The page then asks for what Frigate needs to know about it and writes the `.json` for you. The settings are a name for the model list (the file name when left empty), the model type, the width and height of its input, the input tensor, the pixel format, optionally the input data type, and the labels, one per line in the model's order. On a device with a Coral or Hailo accelerator, the fields start with Frigate's example for that detector. The values come from the model's documentation; Frigate's [reference config](https://docs.frigate.video/configuration/advanced/reference) lists what each setting accepts.
- **A `.json` alone**, to finish a model file that's on the device already.

The page shows every file when you pick, because a Frigate+ model's file has no extension.

The limits are 100 MB for a model file, 2 MB for a `.json`, and at least 512 MB of free storage left afterwards. A model whose name is already on the device is refused; delete the old one first. A model file can't be named `default`, which the page keeps for the device's default. A model has to be built for the device's detector. The page marks one that isn't, and won't use it.

Take models only from a source you trust

A model is code that the detector runs. A model from an unknown source can make the device count wrongly or fail. Upload only models you trained, or that come from a source you trust.

## Use a model

Choose **Use** on a model and confirm. Frigate checks the whole configuration with the model in it and saves it, and then the device restarts Frigate. A restart takes about a minute, and the device counts nothing meanwhile. The page asks every few seconds and says when Frigate runs the model. If Frigate hasn't come back after 90 seconds, the page says so and links to the [Status page](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#the-status-page).

If Frigate refuses the change, the page shows Frigate's reason, and nothing changes. When Frigate isn't answering at all, the device edits Frigate's `config.yml` itself, keeps a backup beside it, and restarts Frigate. That's how **Use** on **The installer's model** gets a device out of a bad choice without SSH. On a device without a Coral, **Use** on **Frigate's built-in model** does the same.

The page refuses a **Use** in these cases:

- Frigate is restarting. Try again in a minute.
- Frigate is downloading a model by its [ID](#use-a-model-by-its-id), or the device is applying another model change. Wait for it to finish.
- The device's detector can't be told, because Frigate isn't answering and its config file can't be read, so the model can't be checked against it.
- Frigate's config sets a model inside a detector, which would override this one. Remove that model in Frigate's config editor first.
- The installer's model file is gone from the device.

## Download a model

**Download** saves a zip with the model's file, its `.json`, and a `SHA256SUMS` file. The files are byte for byte what's on the device, so the zip is a backup, or a way to put the same model on another device with **Upload a model**. A `.json` keeps every field it came with, including ones the page doesn't show.

A model without a `.json` the device can read downloads as its model file alone, under the file's own name, and the page says so before it starts. Whoever uploads that file is asked for [what Frigate needs to know about it](#upload-a-model). The installer's model and Frigate's built-in model download this way too. A device keeps their file names for its own copies, so rename such a file before you upload it.

## Delete a model

**Delete** asks first, then removes both of the model's files. It can't remove the model Frigate runs, the installer's model, or Frigate's built-in model. To delete the model that's running, use another model first, such as **The installer's model**.

## What the model recognises

The model in use's card holds two lists of objects. Select **Files and objects** on it to see them, above the model's files. The card first says that Frigate tracks only the objects in both lists, then gives:

- **Objects the running model recognises** is what the running model can detect. The line under its title says where the list came from: Frigate when it answers, otherwise the model's `.json` or the installer's labels file. Objects the device also tracks are filled. Frigate fills the gaps in a model's label map with entries named `unknown`, which the page leaves out, so its count can be lower than the label map's. An object is listed once even when the model has several labels the device counts as one, such as a car, a bus, and a truck; see [Trucks and buses](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/#trucks-and-buses).
- **Objects tracked on this device** is the objects Frigate is set to track, from its `objects:` `track` lists. Objects the running model doesn't recognise are amber, and the title counts them.

Each list with objects in it has a **Copy** button, and both lists are shown whenever **Files and objects** is open.

To track more of what the model recognises, change the lists in Frigate's configuration editor; see [Tune object detection](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/index.md). An object that's tracked but not recognised is also named on the card itself, under **Tracked but not recognised by the running model**, so you see it while **Files and objects** is closed. The model can't detect it, so the device never counts it.

The other models' cards each have their own **Objects it recognises** list, read from that model's `.json` or, for the installer's model, its labels file. Frigate's built-in model has none. On those cards, a line names the tracked objects that model doesn't recognise, which the device would stop counting if you switched to it.

The recognised list comes from Frigate, and the model's `.json` has a list of its own. They should agree. When Frigate's list has different objects, a line above the lists says "Frigate reports a different list than this model's .json." This is rare, and it usually means someone edited the label map in Frigate's config on purpose.

## Frigate+

[Frigate+](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/#better-models) trains models on snapshots from your device. There are three ways to get one onto it:

- **By its ID:** when the device has internet and a Frigate+ API key, an administrator [pastes the model's ID](#use-a-model-by-its-id) on this page, and Frigate downloads the model.
- **In Frigate:** pick the model in Frigate, under **Settings > System > Detectors and model**, and Frigate downloads it. Then choose [Use](#use-a-model) here if Frigate doesn't run it already.
- **Offline:** upload the model's two files on this page, as a package from whoever trained the model, or copied from another device's Frigate. See [A device without internet](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/#a-device-without-internet).

The text shows for everyone, and the section is there even when the page can't load the models. Administrators get two panels under it, above **Other models on this device**. Both are closed until you select their titles. A viewer sees the text and no panels.

### The API key

The panel titled **API key** holds the key. The Status page's **Set the key** opens it. The key is kept with the device's other secrets, not in `config.yml`.

- The page never shows the key back, not even part of it. Beside the panel's title is a short note on whether the key is set: "not set" or "set". A set key's note adds ", in use" while Frigate runs a Frigate+ model; "not set" never does. If you aren't sure which key the device has, save it again.
- **Save** stores what you typed. A key is 36 characters, a colon, and 40 lowercase letters or digits, as Frigate+ shows it; the page refuses anything else. The eye icon shows the key while you type.
- **Remove** asks first, then empties the key. Without a key, snapshots can't be submitted to Frigate+. A Frigate+ model whose files are on the device keeps running; one that isn't downloaded yet [stops Frigate](https://docs.trafficmonitor.ai/v0.8.0/configuration/frigate-config/#if-frigate-stops-over-a-model) until the key is set again, and the Status page's Frigate+ check says so.
- Saving or removing restarts Frigate, which takes about a minute. The device counts nothing meanwhile.

The ThingsBoard token is on the [Sharing page](https://docs.trafficmonitor.ai/v0.8.0/use/sharing/#set-the-access-token), and the Plate Recognizer keys are on the [Device page](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#tokens-and-keys).

### Use a model by its ID

The panel titled **Use a model by its ID** is for a model you've trained and have as an ID on the Frigate+ website. To download a model, the device needs the API key above, internet, and a Frigate that answers.

1. On the Frigate+ website, open your models and copy the model's ID: 32 characters, each 0-9 or a-f. An address that starts with `plus://` works too, and so does an ID with spaces around it. The page refuses anything else before it sends anything.
1. Paste it into **Model ID** and choose **Download and use**, then confirm.
1. Frigate downloads the model while it checks the configuration with the model in it. This can take a few minutes, and the device waits up to 10 minutes. The panel says that Frigate is downloading, and **Use**, **Upload a model**, **Download**, and **Delete** are off meanwhile. You can leave the page: the device keeps following the download, and when you open the page again it shows the download while it runs, or why it failed.
1. When Frigate has saved the configuration, the device restarts Frigate, which takes about a minute. The page then says when Frigate runs the model, as it does after [Use](#use-a-model). Traffic isn't counted while Frigate restarts.

If the device already has the model's two files, there's nothing to download: the box does what **Use** on the model's card does, and the confirmation is Use's too: it names the model and the button reads **Use**.

A download ends in one of these ways:

| What the panel says                                                   | What happened                                                                                                                                                                                                                                                                                               |
| --------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Frigate runs the model.                                               | Frigate downloaded the model, saved the configuration, and restarted.                                                                                                                                                                                                                                       |
| Frigate refused the model, with Frigate's reason.                     | Frigate checked the configuration and said no, for example because the key is wrong or Frigate+ doesn't know the ID. Frigate's config is unchanged.                                                                                                                                                         |
| Frigate didn't finish downloading the model in 10 minutes.            | The device stopped waiting. The download may have been slow, or Frigate may have refused the model too late for the device to hear. Check the device's internet connection, then try again.                                                                                                                 |
| Frigate stopped before the download finished.                         | Frigate restarted or went down, for example after a key change or a restart from the Status page, so the download was lost. Try again once Frigate runs.                                                                                                                                                    |
| Frigate answered with a number, or the download couldn't be followed. | Rare. Frigate answered the save with something unexpected, or the device couldn't keep following the download because of an error of its own. Try again, and if it repeats, [download the diagnostics](https://docs.trafficmonitor.ai/v0.8.0/use/device-health/#download-diagnostics) from the Device page. |

The device refuses to start a download when no key is set, when Frigate isn't answering (unlike **Use**, it doesn't edit Frigate's config file itself), or while another model change is going on.

A model built for another detector than the device's is downloaded, and Frigate then refuses it. Its files stay on the device, and it's listed under **Other models on this device** as unable to run here. A model whose download went wrong may stay on the device in a state Frigate won't load. Choose **Delete** on its card, then enter the ID again.
