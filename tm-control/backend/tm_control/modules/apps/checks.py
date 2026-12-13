"""The apps check group: Frigate and its cameras, Node-RED with its config.yml and database schema, go2rtc's camera
streams, and the MQTT broker's login.

Details name cameras, zones, streams, and radars, never a URL, an input path, or another config value.
"""

import re
import time
from pathlib import Path

from tm_control.adapters import mqtt
from tm_control.core.checks import Check, CheckGroup, Context, Fix
from tm_control.core.secrets import FRIGATE_PLUS_API_KEY, VALUE_PATTERNS
from tm_control.modules.apps import probes, recovery, setup
from tm_control.modules.apps.feed import STREAM, STUCK, feed_states, has_reader
from tm_control.modules.pictures.checks import reference_pictures
from tm_control.modules.services.units import RESTART_LOOP_SPACING, restart_fix, restart_loop
from tm_control.modules.sharing.server import seconds_since, server_status

MIGRATION = re.compile(r"(\d{4})_.*\.sql")
ERRORS_SHOWN = 3
MESSAGE_MAX = 200
DIAGNOSTICS = Fix(kind="link", href="/device", text="Diagnostics")
SEE_DIAGNOSTICS = "if it keeps stopping, download the diagnostics on the Device page"
RERUN_NODE_RED = "Re-run the installer with tmsetup.sh -t node-red-tm"
MIGRATE_JOURNAL = "sudo journalctl -u node-red-tm | grep tmdb-migrate"
# Anything shaped like a Frigate+ key, in any case, is replaced before a log line is quoted
KEY_SHAPED = re.compile(VALUE_PATTERNS[FRIGATE_PLUS_API_KEY], re.IGNORECASE)
VALIDATION_MESSAGE = "Message : "  # how Frigate prints each error of a config that doesn't validate
# ValueError: ..., requests.exceptions.HTTPError: ..., Exception: ...; not podman's or systemd's bare "Error: ..."
TRACEBACK_END = re.compile(r"(\w+\.)*(\w+Error|\w*Exception)\b.*")
JOURNAL_PREFIX = re.compile(r"\d{4}-\d{2}-\d{2}T\S+ \S+ [^\s:]+(\[\d+\])?: ")  # journalctl -o short-iso
# Frigate's s6 supervisor stamps each line it forwards, after journalctl's prefix; two spaces follow the stamp
S6_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{1,9}\s+")
# s6's finish line when Frigate's process exited 0 (a Save & Restart, its Restart button, a stop, or the restart
# Frigate's watchdog makes when a detector process dies) or was killed by SIGTERM; a crash of Frigate's own process
# has a nonzero code, and the other services' lines name them, not Frigate
ORDERLY_EXIT = re.compile(r"\[INFO\] Service Frigate exited with code (0 \(by signal 0\)|256 \(by signal 15\))")
# What Frigate raises when its server refuses the Frigate+ key (PlusApi._refresh_token_if_needed); the server's
# JSON after it isn't matched
REFUSED_KEY = "Unable to refresh API token"
FRIGATE_SAFE_MODE_FIX = (
    "Fix it in Frigate's configuration editor (Settings, Configuration editor), then choose Save & Restart."
)


def listed(names, conjunction: str = "and") -> str:
    names = list(names)
    if len(names) <= 2:
        return f" {conjunction} ".join(names)
    return f"{', '.join(names[:-1])}, {conjunction} {names[-1]}"


def plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def duration(seconds: int) -> str:
    if seconds < 60:
        return "less than a minute"
    if seconds < 3600:
        return plural(seconds // 60, "minute")
    if seconds < 86400:
        return plural(seconds // 3600, "hour")
    return plural(seconds // 86400, "day")


def newest_migration(codedir) -> int | None:
    """The highest NNNN among <codedir>/node-red-tm/schema/migrations/NNNN_*.sql: the schema version this install's
    tmdb_migrate.py brings the database to."""
    try:
        names = [path.name for path in (Path(codedir) / "node-red-tm" / "schema" / "migrations").iterdir()]
    except OSError:
        return None
    numbers = [int(match[1]) for name in names if (match := MIGRATION.fullmatch(name))]
    return max(numbers, default=None)


# Lines quoted from Frigate's journal: only its config validation messages and a traceback's last line, each with
# anything shaped like a Frigate+ key replaced, and cut to MESSAGE_MAX. Here rather than in contracts.py, which imports
# this module, because the Frigate check below quotes them too.


def redact(line: str) -> str:
    """A log line fit to quote on the Status page: each key-shaped substring becomes <key>, then the line is put on
    one line and cut to MESSAGE_MAX, so a cut can't leave part of a key."""
    return _message(KEY_SHAPED.sub("<key>", str(line)))


def validation_messages(lines, limit: int | None = ERRORS_SHOWN) -> list[str]:
    """The text after "Message : " on each line of Frigate's config validation block, redacted; at most `limit`."""
    messages = []
    for line in lines:
        _, found, text = str(line).partition(VALIDATION_MESSAGE)
        if found and text.strip():
            messages.append(redact(text))
            if limit is not None and len(messages) >= limit:
                break
    return messages


def traceback_last_line(lines) -> str | None:
    """The last line that names an exception (ValueError: ..., Exception: ...), without journalctl's prefix and
    Frigate's s6 timestamp, redacted; None when there's none, or when Frigate's supervisor logged an orderly exit after
    the last one, since Frigate logs tracebacks of its own while it stops."""
    for line in reversed(list(lines)):
        text = str(line)
        if prefix := JOURNAL_PREFIX.match(text):  # a tail line; journal_lines gives the MESSAGE field alone
            text = text[prefix.end():]
        if stamp := S6_TIMESTAMP.match(text):
            text = text[stamp.end():]
        text = text.rstrip()
        if ORDERLY_EXIT.fullmatch(text):
            return None
        if TRACEBACK_END.fullmatch(text):
            return redact(text)
    return None


def quoted(message: str) -> str:
    """A quoted message without its own final period, for a sentence that adds one."""
    return message.rstrip(".") or message


# Frigate


def frigate(context: Context) -> list[Check]:
    def check(status, detail, fix=None):
        return [Check(id="apps.frigate.reachable", title="Frigate", status=status, detail=detail, fix=fix)]

    version = probes.frigate_version(context)
    if version is None:
        # Frigate's own restarts close together (decision 12): named from the loop's second restart on, since one
        # restart can't be told from a save. systemd is starting it again, so a restart here is pointless; the
        # Services row keeps the one that clears the count once the cause is gone.
        count = restart_loop(context, probes.FRIGATE)
        if count is not None:
            return check("error", f"Frigate isn't answering: it keeps stopping itself ({plural(count, 'restart')} so "
                                  f"far, the last two less than {RESTART_LOOP_SPACING // 60} minutes apart), and "
                                  f"systemd starts it again. {probes.FRIGATE.restart_loop_hint}", DIAGNOSTICS)
        # While the unit is being started, the journal read is the tail of the run before, which can hold that run's
        # error; a restart then would only start Frigate over. So the phase comes before the log.
        phase = probes.frigate_phase(context)
        if phase == "starting":
            return check("warn", "Frigate is starting, and isn't answering yet.")
        if phase == "stopping":
            return check("warn", "Frigate is stopping.")
        # The Frigate+ check quotes the same line with its model advice, but only for a plus:// model; without one,
        # this check is the only one that names a crash loop's cause. A quoted line is one Frigate's process crashed
        # on, which a restart alone repeats, so the fix is Diagnostics and the restart stays in the Services row.
        line = traceback_last_line(probes.frigate_journal(context))
        if line is not None:
            return check("error", f"Frigate isn't answering, and the last error in its log is: {quoted(line)}. Restart "
                                  "it from its Services row; if it keeps stopping, download the diagnostics on the "
                                  "Device page.", DIAGNOSTICS)
        return check("error", f"Frigate isn't answering. Restart it; {SEE_DIAGNOSTICS}.",
                     restart_fix("frigate.service"))
    config = probes.frigate_config(context)
    if probes.frigate_safe_mode(config):
        # Frigate 0.18 answers a config that doesn't validate by starting with no cameras, so it looks healthy.
        messages = validation_messages(probes.frigate_journal(context))
        said = f"Its log says: {'; '.join(quoted(m) for m in messages)}. " if messages else ""
        return check("error", f"Frigate {version} started in safe mode, with no cameras, because its config has an "
                              f"error, so nothing is counted. {said}{FRIGATE_SAFE_MODE_FIX}")
    expected = context.manifest.components.get("frigate")
    if expected and version.split("-", 1)[0] != expected:
        return check("warn", f"Frigate {version} is running, but this install expects {expected}. "
                             "Run the installer (tmsetup.sh) again to rebuild it.")
    return check("ok", f"Frigate {version} is running.")


def cameras(context: Context) -> list[Check]:
    """Each camera enabled in Frigate gets frames (camera_fps above 0), and Frigate reads the go2rtc stream of each
    camera that reads one (feed_states)."""

    def check(status, detail, fix=None):
        return [Check(id="apps.frigate.cameras", title="Cameras", status=status, detail=detail, fix=fix)]

    stats, config = probes.frigate_stats(context), probes.frigate_config(context)
    if stats is None or config is None:
        return check("unknown", "Frigate isn't answering, so its cameras can't be checked.")
    if probes.frigate_safe_mode(config):
        return check("unknown", "Frigate is in safe mode, with no cameras, so its cameras can't be checked; see the "
                                "Frigate check.")
    names = list(probes.frigate_cameras(config))
    if not names:
        return check("warn", "Frigate has no enabled camera, so nothing is counted. Enable one in Frigate's config.")
    stats_cameras = probes.mapping(stats.get("cameras"))

    def fps(name):
        value = probes.mapping(stats_cameras.get(name)).get("camera_fps")
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0

    # Frigate's stats keep a camera's last frame rate when its capture stops (issue 288); nothing reading the
    # camera's go2rtc stream is what shows it. A camera read directly isn't judged, and keeps the text below.
    states = feed_states(config, stats, probes.go2rtc_streams(context))
    stuck = [name for name in names if states.get(name) == STUCK]
    if stuck:
        one = len(stuck) == 1
        tail, fix = _stuck_tail(context.feed)
        return check(
            "error",
            f"Frigate reports frames from {listed(stuck)} but isn't reading {'its stream' if one else 'their streams'}"
            f", so {'its' if one else 'their'} numbers are old and nothing is counted.{tail}",
            fix,
        )
    stalled = [name for name in names if not fps(name) > 0]
    if stalled:
        phase = probes.frigate_phase(context)
        if phase == "starting":
            return check("warn", f"Frigate is starting, and has no frames from {listed(stalled)} yet.")
        if phase == "stopping":
            return check("warn", f"Frigate is stopping, and has no frames from {listed(stalled)}.")
        return check(
            "error",
            f"Frigate gets no frames from {listed(stalled)}. Restart Frigate; if that doesn't help, check the "
            "camera and the Camera streams check.",
            restart_fix("frigate.service"),
        )
    ago = context.feed.restarted_ago if context.feed is not None else None
    if ago is not None:
        return check("ok", f"Frigate gets frames from {listed(names)}. The device restarted Frigate "
                           f"{duration(int(ago))} ago, because it had stopped reading a camera's stream.")
    return check("ok", f"Frigate gets frames from {listed(names)}.")


def _stuck_tail(feed: recovery.Summary | None) -> tuple[str, Fix | None]:
    """What follows the Cameras check's sentence on a stuck camera, by the feed recovery's summary (None while its
    thread isn't running), and the check's fix."""
    restart = restart_fix("frigate.service")
    if feed is None:
        return " Restart Frigate; if that doesn't help, download the diagnostics on the Device page.", restart
    if feed.state == recovery.WAITING and feed.restarted_ago is not None and feed.restarted_ago < recovery.SETTLE:
        # No button: a second restart now would only start Frigate over
        return " The device just restarted Frigate, so this should clear within a minute.", None
    if feed.state == recovery.WAITING:
        when = f" {duration(int(feed.restarted_ago))} ago" if feed.restarted_ago is not None else ""
        return (f" The device restarted Frigate{when} and that didn't help, so it won't restart it again by itself. "
                "Download the diagnostics on the Device page.", DIAGNOSTICS)
    if feed.state == recovery.SPENT:
        return (f" The device has restarted Frigate {plural(recovery.RESTARTS_MAX, 'time')} in the last "
                f"{plural(recovery.WINDOW // 3600, 'hour')}, so it won't again by itself. Download the diagnostics on "
                "the Device page.", DIAGNOSTICS)
    return f" If this lasts {duration(recovery.STUCK_FOR)}, the device restarts Frigate by itself.", restart


# Node-RED


def node_red(context: Context) -> list[Check]:
    def check(status, detail, fix=None):
        return [Check(id="apps.nodered.reachable", title="Node-RED", status=status, detail=detail, fix=fix)]

    code, body = probes.nodered_status(context)
    if code is None:
        return check("error", f"Node-RED isn't answering. Restart it; {SEE_DIAGNOSTICS}.",
                     restart_fix("node-red-tm.service"))
    if code == 401:
        return check("error", f"Node-RED is running, but the internal token doesn't match. {RERUN_NODE_RED}.")
    if code != 200 or body is None:
        return check("error", f"Node-RED answered, but not with its status. {RERUN_NODE_RED}.")
    uptime = body.get("uptime_seconds")
    if isinstance(uptime, int) and not isinstance(uptime, bool):
        return check("ok", f"Node-RED up {duration(max(0, uptime))}.")
    return check("ok", "Node-RED is answering.")


def _message(text) -> str:
    """One of Node-RED's config errors, on one line and not too long."""
    line = " ".join(str(text).split())
    return line if len(line) <= MESSAGE_MAX else f"{line[:MESSAGE_MAX - 1]}…"


def node_red_configuration(context: Context) -> list[Check]:
    """config.yml parses on the host, and Node-RED loaded it without errors."""

    def check(status, detail):
        return [Check(id="apps.nodered.config", title="Node-RED configuration", status=status, detail=detail)]

    read = probes.config_yml(context)
    if read.problem == "missing":
        return check("error", f"config.yml is missing. {RERUN_NODE_RED} to write a new one.")
    if read.problem == "invalid":
        where = f"line {read.line}, column {read.column}" if read.line is not None else "it isn't a YAML mapping"
        return check("error", f"config.yml has a YAML error: {where}. Correct it; until then Node-RED keeps the "
                              "settings it loaded before.")
    body = probes.nodered_report(context)
    if body is None:
        return check("unknown", "Node-RED didn't give its status, so it's unknown whether it loaded config.yml.")
    errors = probes.mapping(body.get("config")).get("errors")
    errors = [_message(error) for error in errors] if isinstance(errors, list) else []
    if not errors:
        return check("ok", "Node-RED loaded config.yml without errors.")
    shown = "; ".join(errors[:ERRORS_SHOWN])
    if len(errors) > ERRORS_SHOWN:
        shown += f"; and {len(errors) - ERRORS_SHOWN} more"
    return check("warn", f"Node-RED reported {plural(len(errors), 'problem')} loading config.yml: {shown}. "
                         "Correct config.yml; Node-RED reads it again when it's saved.")


def database_schema(context: Context) -> list[Check]:
    """Node-RED's database is at the schema version of this install's newest migration."""

    def check(status, detail, fix=None):
        return [Check(id="apps.nodered.schema", title="Database schema", status=status, detail=detail, fix=fix)]

    body = probes.nodered_report(context)
    if body is None:
        return check("unknown", "Node-RED didn't give its status, so the database's schema version is unknown.")
    version = body.get("schema_version")
    if not isinstance(version, int) or isinstance(version, bool):
        return check("unknown", "Node-RED couldn't read the database's schema version. Download the diagnostics on "
                                "the Device page to see why.", DIAGNOSTICS)
    newest = newest_migration(context.manifest.codedir)
    if newest is None:
        return check("unknown", "This install's schema migrations couldn't be read. "
                                "Run the installer (tmsetup.sh) again.")
    if version < newest:
        return check("error", f"The database schema is behind ({version} of {newest}), so Node-RED can't write new "
                              f"data. See why with {MIGRATE_JOURNAL}, or in the diagnostics.", DIAGNOSTICS)
    if version > newest:
        return check("warn", f"The database schema (version {version}) is newer than this install (version "
                             f"{newest}). Install the Traffic Monitor version that updated it.")
    return check("ok", f"Schema version {version}, as this install expects.")


# go2rtc


def _running(producer) -> bool:
    """go2rtc lists a producer that isn't running with its source URL only."""
    return isinstance(producer, dict) and any(key != "url" for key in producer)


def camera_streams(context: Context) -> list[Check]:
    """Each go2rtc stream that a camera enabled in Frigate reads has a reader (Frigate itself; a `/feeds` viewer also
    counts) and a running source. Without a reader go2rtc never starts an `exec:` source, so the reader is judged
    first."""

    def check(status, detail, fix=None):
        return [Check(id="apps.go2rtc.streams", title="Camera streams", status=status, detail=detail, fix=fix)]

    restart = restart_fix("go2rtc_server.service")
    streams = probes.go2rtc_streams(context)
    if streams is None:
        return check("error", "go2rtc isn't answering, so the cameras get no video. Restart it.", restart)
    config = probes.frigate_config(context)
    if config is None:
        return check("unknown", "Frigate isn't answering, so the streams its cameras read can't be listed.")
    if probes.frigate_safe_mode(config):
        return check("unknown", "Frigate is in safe mode, with no cameras, so the streams its cameras read can't be "
                                "listed; see the Frigate check.")
    # While Frigate starts or stops, a stream it isn't reading is waiting for it, not a problem (a stopping Frigate ends
    # its readers before its unit is down); go2rtc's own problems are still reported first.
    phase = probes.frigate_phase(context)
    reads: dict[str, str] = {}  # stream -> the first camera that reads it
    for camera_name, camera in probes.frigate_cameras(config).items():
        for stream_input in probes.mapping(camera.get("ffmpeg")).get("inputs") or []:
            match = STREAM.search(str(probes.mapping(stream_input).get("path", "")))
            if match:
                reads.setdefault(match[1], camera_name)
    if not reads:
        return check("ok", "No camera in Frigate reads a go2rtc stream.")
    problems = []
    waiting = []  # streams Frigate isn't reading while it starts or stops
    frigates = False  # a stream Frigate reads has no reader, so its capture stopped
    for stream, camera_name in reads.items():
        if stream not in streams:
            problems.append(f"go2rtc has no stream {stream}, which camera {camera_name} reads")
        elif not has_reader(streams[stream]):
            if phase is not None:
                waiting.append(stream)
                continue
            problems.append(f"Frigate isn't reading stream {stream} for camera {camera_name}, so it gets no video")
            frigates = True
        elif not any(_running(p) for p in probes.mapping(streams[stream]).get("producers") or []):
            problems.append(f"stream {stream} for camera {camera_name} has no running source")
    if problems:
        detail = "; ".join(problems)
        detail = f"{detail[0].upper()}{detail[1:]}"
        if frigates:
            return check("error", f"{detail}. Restart Frigate; if that doesn't help, download the diagnostics on "
                                  "the Device page.", restart_fix("frigate.service"))
        return check("error", f"{detail}. Restart go2rtc; if that doesn't help, check the camera and its cable.",
                     restart)
    if waiting:
        named = f"{'stream' if len(waiting) == 1 else 'streams'} {listed(waiting)}"
        if phase == "starting":
            return check("warn", f"Frigate is starting, and isn't reading {named} yet.")
        return check("warn", f"Frigate is stopping, and isn't reading {named}.")
    return check("ok", f"{'Stream' if len(reads) == 1 else 'Streams'} {listed(reads)} running.")


# The MQTT broker


def mqtt_broker(context: Context) -> list[Check]:
    """While port 1883 is open to the network, the broker turns away clients without a login."""

    def check(status, detail, fix=None):
        return [Check(id="apps.broker.login", title="MQTT broker", status=status, detail=detail, fix=fix)]

    open_to_network = mqtt.port_1883_open_to_network()
    if open_to_network is None:
        return check("unknown", "The listening ports couldn't be read, so the broker's login couldn't be checked.")
    if not open_to_network:
        return check("ok", "Broker on this device only: port 1883 isn't open to the network.")
    refused = mqtt.anonymous_connect_refused()
    if refused is None:
        return check("unknown", "Port 1883 is open to the network, but the broker didn't answer, so its login "
                                "couldn't be checked.")
    if refused:
        return check("ok", "Login enforced on the network port: the broker turns away clients without one.")
    return check(
        "error",
        "The broker accepts clients without a login while port 1883 is open to the network. Restart Node-RED so it "
        "loads the login from node-red-tm.env; if it still accepts them, re-run the installer with tmsetup.sh "
        "-t node-red-tm.",
        restart_fix("node-red-tm.service"),
    )


# The sharing server


def sharing_server(context: Context) -> list[Check]:
    """How the server the upload goes to last answered, from the upload section of Node-RED's status (the one read
    the other checks share). Never the host, an answer's body, or a line of Node-RED's log."""

    def check(status, detail, fix=None):
        return [Check(id="apps.sharing_server", title="Sharing server", status=status, detail=detail, fix=fix)]

    now = time.time()
    server = server_status(probes.nodered_report(context), now)
    age = seconds_since(server.at, now) or 0
    if server.state == "off":
        return check("ok", "Nothing is being uploaded.")
    if server.state == "waiting":
        return check("ok", "Waiting for the first upload since the settings loaded.")
    if server.state == "ok":
        return check("ok", f"The server accepted an upload {duration(age)} ago.")
    if server.state == "stale":
        return check("warn", f"The server hasn't accepted an upload for {duration(age)}.")
    if server.state == "unreachable":
        return check("warn", "The server can't be reached. The device keeps recording; uploads that fail aren't sent "
                             "again.")
    if server.state == "refused":
        return check("error", "The server refused this device's token.",
                     Fix(kind="link", text="Check the token", href="/sharing#token"))
    if server.state == "rejected":
        return check("error", "The server refused an upload.")
    if server.state == "server_error":
        return check("warn", "The server answered with an error.")
    return check("unknown", "Node-RED didn't answer, so the server's status isn't known.")


# The setup history


SETUP_STALE_AFTER = 900  # seconds: three of the five-minute snapshots missed
SETUP_WAIT = 600  # seconds of Node-RED's uptime before a missing first snapshot is worth a warning


def setup_history(context: Context) -> list[Check]:
    """The control app's snapshot of the setup reached Node-RED recently, from the setup section of Node-RED's status
    (the one read the other checks share). Never a camera, a zone, a title, or a profile."""

    def check(status, detail):
        return [Check(id="apps.setup_history", title="Setup history", status=status, detail=detail)]

    body = probes.nodered_report(context)
    if body is None:
        return check("unknown", "Node-RED didn't answer, so the setup history's state isn't known.")
    if "setup" not in body:
        return check("warn", f"Node-RED's flows don't keep the setup history. {RERUN_NODE_RED}.")
    setup = body["setup"]
    if setup is None:
        uptime = body.get("uptime_seconds")
        if isinstance(uptime, int) and not isinstance(uptime, bool) and uptime >= SETUP_WAIT:
            return check("warn", "No snapshot of the setup has arrived since Node-RED started; if it stays this way, "
                                 "download the diagnostics on the Device page.")
        return check("ok", "Waiting for the first snapshot since Node-RED started.")
    age = seconds_since(setup.get("received_at"), time.time()) if isinstance(setup, dict) else None
    if age is None:
        return check("unknown", "Node-RED's report of the setup history can't be read, so its state isn't known.")
    if age > SETUP_STALE_AFTER:
        return check("warn", f"The last snapshot of the setup arrived {duration(age)} ago.")
    if setup.get("complete") is not True:
        return check(
            "ok",
            "The setup couldn't be read whole, so the recorded setup stays as it is. "
            "Look at the Frigate check and the Node-RED configuration check.",
        )
    return check("ok", "The model, the versions, and each camera's settings are recorded.")


GROUP = CheckGroup(
    "apps",
    "Apps",
    [frigate, cameras, node_red, node_red_configuration, database_schema, camera_streams, mqtt_broker, sharing_server,
     setup_history, reference_pictures, setup.first_count],
)
