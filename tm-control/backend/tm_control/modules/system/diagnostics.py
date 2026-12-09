"""The diagnostics text (GET /system/diagnostics) that an admin sends with a request for help: the device's facts, its
time state, the status report, the services, the manifest, the software update's state file and newest log, and the
last lines of each unit's journal.

The whole text is redacted before it leaves the device: every device secret's value, every secret-looking value in
the apps' .env files (the broker password can show up inside a URL in a log line), the entered secrets' values
(Node-RED's journal can show the ThingsBoard token as the MQTT username), the value after any password-,
token-, or secret-style key, the ticket in the file name of a database copy with exact locations, and the id of a stored
reference picture in an address, which nginx's access log holds. Frigate's names for the cameras are replaced too
(camera_names): they stay on the device. The names come from config.yml, Frigate's running config, Frigate's own
config file (so a stopped Frigate hides none), and the config.yml backups. So is the query string of every saved
change to Frigate's settings (config/set), which holds what was set, such as a zone's key and the name typed for it,
and in its percent-encoded form, which a login redirect's next= carries.
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from tm_control import fake
from tm_control.adapters import frigate, sysinfo, systemd
from tm_control.adapters.redact import REDACTED, redact, redact_words
from tm_control.adapters.yamlfile import read_config
from tm_control.core.checks import Report
from tm_control.core.secrets import DEVICE_SECRETS, MissingSecret, read_hotspot_password
from tm_control.modules.apps import probes
from tm_control.modules.cameras.names import is_neutral
from tm_control.modules.cameras.state import frigate_now
from tm_control.modules.location.config import ConfigError, NodeRedConfig, camera_entries
from tm_control.modules.services.units import read_units, service, units_for
from tm_control.modules.system.info import SystemInfo

JOURNAL_LINES = 50
# Frigate's own takes more: the feed recovery reads Frigate's stats and config every 30 seconds, and Frigate logs
# each request, so 50 lines would cover only a few minutes.
JOURNAL_LINES_BY_UNIT = {"frigate.service": 200}
UPDATE_LOG_LINES = 200  # of the newest update run's log
UPDATE_LOG_CAP = 512 * 1024  # bytes read from that log's end
# Relative to the code directory; a missing or unreadable one is skipped.
ENV_FILES = ("node-red-tm/node-red-tm.env", "frigate/frigate.env", "plate-recognizer/plate-recognizer.env")
ENV_SECRET_KEY = re.compile(r"PASSWORD|PASSWD|SECRET|TOKEN|KEY", re.IGNORECASE)
ENV_MIN_VALUE = 4  # shorter values would redact ordinary words
RADAR_COMMAND_MIN = 6  # a shorter extra command (OL, R<60) is a common word, so it isn't replaced
# A serial number this long and made only of hex digits is replaced; "unknown" (unreadable) isn't.
_SERIAL = re.compile(r"[0-9a-fA-F]{8,}")
# A saved change to Frigate's settings carries what it sets in the query string, and nginx's access log and Frigate's
# journal keep the request line. The zone editor's holds a zone's key and the name typed for it. A save made without a
# session is sent to the login page with its address percent-encoded in next=, so the encoded form is replaced too.
_CONFIG_SET = re.compile(r"(config(?:/|%2F)set(?:\?|%3F))\S+", re.IGNORECASE)


def env_secret_values(codedir: Path) -> list[str]:
    """The values of KEY=value lines in ENV_FILES whose key names a secret, as written, unquoted, and URL-encoded."""
    values = []
    for relative in ENV_FILES:
        try:
            text = (Path(codedir) / relative).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, sep, value = line.partition("=")
            if not sep or not ENV_SECRET_KEY.search(key):
                continue
            value = value.strip()
            unquoted = value.strip("\"'")
            values += [v for v in {value, unquoted, quote(unquoted, safe="")} if len(v) >= ENV_MIN_VALUE]
    return values


def radar_command_values(config_path: Path) -> list[str]:
    """A backstop for the radars' extra commands, which may hold a password: for every radar in config.yml, on or off,
    each command of RADAR_COMMAND_MIN characters or more, and the part after its first =, trimmed, when that is as long.
    A file that can't be read adds nothing."""
    try:
        radars = NodeRedConfig(config_path).radar_settings()
    except ConfigError:
        return []
    values = []
    for keys in radars.values():
        for command in keys.extra_commands:
            if len(command) >= RADAR_COMMAND_MIN:
                values.append(command)
            _, sep, after = command.partition("=")
            after = after.strip()
            if sep and len(after) >= RADAR_COMMAND_MIN:
                values.append(after)
    return values


def secret_values(app_state) -> list[str]:
    """Every value to redact: each device secret that can be read, and on a device the .env files' secret values."""
    values = []
    for name in DEVICE_SECRETS:
        try:
            values.append(app_state.secrets.read(name))
        except (MissingSecret, ValueError):
            continue
    password = read_hotspot_password(app_state.settings.secrets_dir)
    if app_state.fake_network is not None:
        password = app_state.fake_network.password
    if password:  # an empty file means no password: nothing to redact
        values.append(password)
    values += radar_command_values(Path(app_state.config_path))
    if not app_state.settings.fake:
        values += env_secret_values(Path(app_state.manifest.codedir))
    return values


def camera_names(app_state) -> set[str]:
    """Frigate's names for the cameras, which stay on the device: each that differs from its entry's key; each Frigate
    camera that no entry points at, off or on, whether Frigate's running config or Frigate's config file names it (the
    file still does while Frigate is down or in safe mode, and after a Save that wasn't followed by a restart); and,
    from the config.yml backups beside the file (a save from the control app makes one), each frigate_camera value and each key
    that is neither a neutral name nor a key of the file now. So a Frigate log line from before a rename made on the
    Cameras page is covered. A file that can't be read, or isn't valid YAML, is skipped."""
    names = set()
    path = Path(app_state.config_path)
    read = read_config(path)
    current = camera_entries(read.data) if read.data is not None else []
    names.update(entry.frigate_camera for entry in current if entry.frigate_camera != entry.name)
    pointed = {entry.frigate_camera for entry in current}
    # Not the Cameras page's rows: those leave out a camera that is off, and its name must be replaced too
    cameras = frigate_now(app_state)[1]
    if cameras is not None:
        names.update(str(name) for name in cameras if str(name) not in pointed)
    in_file = frigate.config_file(app_state.manifest.codedir)
    if isinstance(in_file.data, dict):
        names.update(str(name) for name in probes.mapping(in_file.data.get("cameras")) if str(name) not in pointed)
    keys = {entry.name for entry in current}
    try:
        backups = sorted(path.parent.glob(f"{path.name}.*.bak"))
    except OSError:
        backups = []
    for backup in backups:
        old = read_config(backup)
        if old.data is None:
            continue
        for entry in camera_entries(old.data):
            if entry.frigate_camera != entry.name:
                names.add(entry.frigate_camera)
            if not is_neutral(entry.name) and entry.name not in keys:
                names.add(entry.name)
    return names


def _journal_lines(unit: str) -> int:
    """How many of the unit's last journal lines the diagnostics take."""
    return JOURNAL_LINES_BY_UNIT.get(unit, JOURNAL_LINES)


def _lines(lines: list[str] | None, what: str) -> str:
    if lines is None:
        return f"({what} couldn't be read.)"
    return "\n".join(lines) if lines else "(No entries.)"


def _status(report: Report) -> str:
    counts = ", ".join(f"{count} {status}" for status, count in report.summary.items())
    out = [f"Generated: {report.generated_at}", f"Summary: {counts}"]
    for group in report.groups:
        out.append(f"{group.title}:")
        for check in group.checks:
            fix = f" Fix: {check.fix.text}" if check.fix else ""
            out.append(f"  [{check.status}] {check.title} ({check.id}): {check.detail}{fix}")
    return "\n".join(out)


def _services(app_state) -> str:
    units = units_for(app_state.manifest)
    values = read_units(app_state.settings, units)
    out = []
    for unit in units:
        state = service(unit, values.get(unit.unit))
        since = f", since {state.since}" if state.since else ""
        out.append(f"{state.unit}: {state.active_state} ({state.sub_state}){since}, {state.restarts} restarts")
    return "\n".join(out)


def redacted(app_state, lines: list[str]) -> list[str]:
    """The lines with every secret and every Frigate camera name replaced, as the diagnostics text is: for the lines
    other pages show (the Software update page's log)."""
    if not lines:
        return []
    text = redact_words(redact("\n".join(lines), secret_values(app_state)), camera_names(app_state))
    return text.split("\n")


def _update(app_state) -> tuple[str | None, list[str] | None, list[str]]:
    """The update's state file's text, the newest run's log's last lines (None when there is none), and the two update
    units. Local imports: the update module imports this one."""
    from tm_control.modules.update import logs
    from tm_control.modules.update.run import JOB_UNIT, RESUME_UNIT

    fake = app_state.fake_update
    if fake is not None:
        return fake.state_text(), fake.log_lines(), [JOB_UNIT, RESUME_UNIT]
    folder = app_state.settings.update_dir
    return logs.state_text(folder), logs.newest_log(folder, UPDATE_LOG_LINES, UPDATE_LOG_CAP), [JOB_UNIT, RESUME_UNIT]


def _update_history(app_state) -> str:
    """One line a past update, newest first: its id, how it ended and why, and the versions it moved between. Local
    import, as in _update."""
    from tm_control.modules.update import history

    rows = history.newest(app_state.state, history.KEPT)
    lines = [
        f"{row.run_id} {row.status} {row.reason or '-'} {row.from_version or '-'} -> {row.to_version or '-'}"
        for row in rows
    ]
    return "\n".join(lines) if lines else "(No updates yet.)"


def build(app_state, info: SystemInfo, hostname: str, now: datetime) -> str:
    """The diagnostics text, redacted. hostname is already limited to [A-Za-z0-9.-]."""
    settings = app_state.settings
    time_state = fake.time_state() if settings.fake else sysinfo.time_state()
    sections = [
        ("Device", json.dumps(info.model_dump(), indent=2)),
        ("Date and time", _lines(time_state, "timedatectl")),
        ("Status", _status(app_state.status.report())),
        ("Services", _services(app_state)),
        ("Manifest", app_state.manifest.model_dump_json(indent=2)),
    ]
    update_state, update_log, update_units = _update(app_state)
    sections.append(("Update state", update_state if update_state is not None else "(No update state file.)"))
    sections.append(("Update history", _update_history(app_state)))
    sections.append(
        (f"Update log (last {UPDATE_LOG_LINES} lines)", "\n".join(update_log) if update_log else "(No update log.)")
    )
    names = update_units + [unit.unit for unit in units_for(app_state.manifest)]
    tail = fake.journal_tail if settings.fake else systemd.journal_tail
    # All at once, so a slow journal costs one timeout rather than one per unit.
    with ThreadPoolExecutor(max_workers=max(1, len(names)), thread_name_prefix="journal-tail") as pool:
        tails = list(pool.map(lambda name: tail(name, _journal_lines(name)), names))
    for name, lines in zip(names, tails):
        sections.append((f"Journal: {name} (last {_journal_lines(name)} lines)", _lines(lines, "The journal")))
    header = [
        "Traffic Monitor diagnostics",
        f"Device: {hostname}",
        f"Generated: {now.isoformat(timespec='seconds')}",
        "Passwords, tokens, and other secrets in this text are replaced with <redacted>.",
        "Camera names from Frigate are replaced too.",
        "So is the Raspberry Pi's serial number.",
    ]
    text = "\n".join(header) + "\n" + "".join(f"\n== {title} ==\n{body}\n" for title, body in sections)
    text = _CONFIG_SET.sub(lambda match: match.group(1) + REDACTED, text)
    values = secret_values(app_state) + ([info.serial] if _SERIAL.fullmatch(info.serial) else [])
    return redact_words(redact(text, values), camera_names(app_state))
