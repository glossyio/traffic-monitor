______________________________________________________________________

## description: The Data export dashboard: download the database or a JSON export, and add comments for whoever analyzes the data.

# Data export

Open `http://<device>/dashboard/database`, or **Database** in the dashboard's sidebar. This page gets data off the device and lets you leave notes in it. Both downloads need the device's administrator login; a [viewer](https://docs.trafficmonitor.ai/dev/use/control-app/#administrators-and-viewers) can open the page but not download.

The Data export page

## Comments

A comment is a timestamped note stored in the `comments` table, for whoever analyzes the data later: a settings change, road work, an event in the area. Give it the text and your name; only the name is required. The dates and times say when the note applies, in the [device's time zone](https://docs.trafficmonitor.ai/dev/use/device-health/index.md):

| You fill in                 | The comment applies                   |
| --------------------------- | ------------------------------------- |
| An effective date and time  | from that moment                      |
| An effective date only      | from the start of that day            |
| An effective time only      | from that time today                  |
| Neither                     | from the moment you save it           |
| An expiration date and time | until that moment                     |
| An expiration date only     | through the end of that day           |
| An expiration time only     | until that time on the effective date |
| Neither                     | with no end                           |

[Data and privacy](https://docs.trafficmonitor.ai/dev/data-and-payloads/data-overview/#comments) lists the columns.

## Download the database

Downloads the whole database as a compressed archive named `<hostname>_<time>_tmdb.tar.gz`. The page shows the database's size in megabytes. The device first makes a consistent copy of the database, so a large one can take a minute or two before the download starts. The copy needs free space about the size of the database; if there isn't enough, the page says so. A 3 GB file can then take about 5 minutes to compress and several more to download. Cancel also works while the copy is being made: the download stops once the copy is done, and no archive is sent. If a download fails, you see the reason instead of a broken file.

On a phone joined to the unit's hotspot, see [Phones](https://docs.trafficmonitor.ai/dev/use/wifi-hotspot/#phones) for how downloads save on Android and on an iPhone.

This download holds the location rounded, as the database stores it. The **Download your data** card on the [Sharing page](https://docs.trafficmonitor.ai/dev/use/sharing/#download-your-data) saves a copy of it, and its **Location in this copy** choice can leave the location out, add an area that holds the device, or add each place's exact location: see [Choose the location in the copy](https://docs.trafficmonitor.ai/dev/use/sharing/#choose-the-location-in-the-copy).

Unpack the archive with `tar -xvzf` on Linux or Mac, or with [7-Zip](https://www.7-zip.org/) on Windows. Inside is `tmdb.sqlite`, which opens in [DB Browser for SQLite](https://sqlitebrowser.org/) or any SQLite library.

## Download JSON

Exports part of the data as JSON files in a compressed archive named `<hostname>_<time>_json.tar.gz`. Choose what to export and a start and end time, in your browser's time zone; they default to the last 7 days:

| Choice                                     | Contents                                                              |
| ------------------------------------------ | --------------------------------------------------------------------- |
| Everything                                 | The `events` table, the five radar tables, and the `airquality` table |
| All event types                            | The whole `events` table for the time range                           |
| One object type, such as `car` or `person` | The events of that type                                               |
| Air quality                                | The `airquality` table                                                |
| Radar                                      | The radar tables                                                      |

The [watch log](https://docs.trafficmonitor.ai/dev/data-and-payloads/watch-log/index.md) and the [setup history](https://docs.trafficmonitor.ai/dev/data-and-payloads/setup-history/index.md) aren't among the exports; they are in the database download.

The files are plain JSON, readable in any text editor or loaded straight into a notebook.
