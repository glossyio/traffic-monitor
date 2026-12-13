"""The Location and Cameras pages' view of Node-RED's config.yml: the deployment keys and sensors they read, and the
place, per-sensor headings, and sensors.cameras entries they write in place.

Writes go through RoundTripFile (comments, key order, and quoting kept; a backup beside the file; an atomic replace).
Nothing here puts a coordinate, or any of the file's text, in an error: ConfigError carries a code, and for invalid
YAML the line and column.
"""

import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, NamedTuple

from pydantic import BaseModel
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import CommentMark, MarkedYAMLError, YAMLError
from ruamel.yaml.scalarstring import DoubleQuotedScalarString, ScalarString, SingleQuotedScalarString
from ruamel.yaml.tokens import CommentToken

from tm_control.adapters import nodered
from tm_control.adapters.yamlfile import ConcurrentEditError, ConfigRead, blank_line_after, put_after
from tm_control.core import radar_settings as rules
from tm_control.modules.location.coordinates import (
    SURVEY_ID,
    exact,
    normalize_survey_id,
    read_heading,
    valid_heading,
)
from tm_control.modules.location.mounting import (
    AIM_FIELDS,
    COSINE_KEYS,
    FIELDS,
    TICKS,
    Mounting,
    read as read_mounting,
    read_cosine,
)
from tm_control.modules.location.places import SensorHeading
from tm_control.modules.location.zones import read_zone
from tm_control.modules.sharing.consents import normalize_host

SENSOR_TYPES = ("cameras", "radars", "airquality_monitors")


class ConfigError(Exception):
    """Why config.yml couldn't be loaded or saved: missing, unreadable, invalid (not YAML, or not a mapping), changed
    (edited after it was loaded), or write_failed. Never carries the file's text."""

    def __init__(self, code: str, line: int | None = None, column: int | None = None):
        super().__init__(code)
        self.code = code
        self.line = line
        self.column = column


class Deployment(BaseModel):
    survey_id: str | None
    lat: float | None
    lon: float | None
    survey_id_invalid: bool
    # A lat or lon that is there but isn't a number in range, or only one of the two: lat and lon are then not a
    # point to follow or match, though the file has something in them.
    coordinates_invalid: bool
    timezone: str | None  # the zone's text when it has a zone's shape, else None (see zones.read_zone)


def _blank(value) -> bool:
    return value is None or value == ""


def _blank_coordinate(value) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _coordinate(value, kind: str) -> float | None:
    try:
        return exact(value, kind)
    except ValueError:
        return None


def _parse_deployment(data: Mapping) -> Deployment:
    block = data.get("deployment")
    if not isinstance(block, Mapping):
        block = {}
    raw_id = block.get("survey_id")
    survey_id = normalize_survey_id(raw_id)
    raw_lat, raw_lon = block.get("lat"), block.get("lon")
    lat, lon = _coordinate(raw_lat, "lat"), _coordinate(raw_lon, "lon")
    lat_blank, lon_blank = _blank_coordinate(raw_lat), _blank_coordinate(raw_lon)
    return Deployment(
        survey_id=survey_id,
        lat=lat,
        lon=lon,
        survey_id_invalid=not _blank(raw_id) and survey_id is None,
        coordinates_invalid=(
            (not lat_blank and lat is None) or (not lon_blank and lon is None) or lat_blank != lon_blank
        ),
        timezone=read_zone(block.get("timezone")),
    )


def read_deployment(read: ConfigRead) -> Deployment | None:
    """The deployment keys from a file already read with read_config; None when it couldn't be read.

    Lenient, like Node-RED's own defaults: a missing or invalid value reads as None, with the survey id flagged
    invalid. A database_precision key, which Node-RED no longer reads, is not read here either. The Status check
    reports bad coordinates from the raw file, not from here.
    """
    if read.data is None:
        return None
    return _parse_deployment(read.data)


class RadarKeys(NamedTuple):
    """A radar's own settings as the flows read them (core/radar_settings.py's rules)."""

    enabled: bool
    speed_unit: str  # a bad or blank key is "mph"
    speed_min: float | None  # None for blank or a value that doesn't read
    magnitude_min: int | None
    extra_commands: list[str]  # each entry's text, its own line ending set aside
    commands_readable: bool  # False when the key is neither blank nor a list of text in either form


def _mapping(value) -> Mapping:
    return value if isinstance(value, Mapping) else {}


class Upload(BaseModel):
    """The thingsboard: block, read as Node-RED reads it (see init config defaults)."""

    enabled: bool  # true only for the boolean true
    host: str | None  # as written, trimmed; None when blank
    # the scheme of a host that has one; else the protocol key, trimmed and lower-cased (so HTTP reads as http), and
    # https when missing or anything else. This is the scheme of the URL Node-RED uploads to.
    protocol: Literal["http", "https"]
    port: int | None  # an integer in 1..65535, else None
    host_has_scheme: bool  # the host starts with http:// or https:// (Node-RED then ignores protocol)


class PlaceArea(BaseModel):
    """The area of the place in use that an approximate location sends: {survey_id, lat, lon, radius_m}."""

    survey_id: str
    lat: float
    lon: float
    radius_m: int


class PublicPlace(BaseModel):
    """One place of the public map: shown as an area or as a block, at lat and lon, radius_m across."""

    mode: Literal["area", "block"]
    lat: float
    lon: float
    radius_m: int


class SharingBlock(BaseModel):
    """The sharing: block. Parsed as leniently as Node-RED parses it: a value that is not one of a key's own is that
    key's coarser value."""

    target: Literal["maintainer", "own"] | None = None
    host: str | None = None  # normalised: see consents.normalize_host
    location: Literal["none", "approximate", "exact"] = "none"
    rounded_rows: bool = False  # the deployment rows go out rounded to the database's size (False: emptied)
    approximate_location: PlaceArea | None = None
    public_map: bool = False
    public_places: dict[str, PublicPlace] = {}
    notice_version: str | None = None


def _parse_upload(data: Mapping) -> Upload:
    block = _mapping(data.get("thingsboard"))
    raw_host = block.get("host")
    host = raw_host.strip() if isinstance(raw_host, str) else ""
    protocol = block.get("protocol")
    protocol = protocol.strip().lower() if isinstance(protocol, str) else ""
    # Node-RED keeps a host's own scheme and uses `protocol` only for a host without one
    scheme = "https" if host.lower().startswith("https://") else "http" if host.lower().startswith("http://") else None
    port = block.get("port")
    if isinstance(port, str) and re.fullmatch(r"[0-9]+", port):  # a number quoted in YAML is used as it stands
        port = int(port)
    return Upload(
        enabled=block.get("enabled") is True,
        host=host or None,
        protocol=scheme or ("http" if protocol == "http" else "https"),
        port=port if isinstance(port, int) and not isinstance(port, bool) and 0 < port < 65536 else None,
        host_has_scheme=scheme is not None,
    )


def _number(value, low: float, high: float) -> bool:
    """A number (not a bool, not text) from low to high. A number too large to compare is not one."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value) and low <= value <= high
    except OverflowError:  # an integer too large for a float
        return False


def _whole(value, low: int, high: int) -> bool:
    """A whole number from low to high. YAML's 340.0 is the number 340 to Node-RED, so it is one here."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value) and value == int(value) and low <= value <= high
    except OverflowError:
        return False


def _area_shape(value) -> dict | None:
    """The lat, lon, and radius_m of an area or a place when they have item 6's shape, else None."""
    value = _mapping(value)
    if not (_number(value.get("lat"), -90, 90) and _number(value.get("lon"), -180, 180)):
        return None
    if not _whole(value.get("radius_m"), 1, 5000):
        return None
    return {"lat": value["lat"], "lon": value["lon"], "radius_m": int(value["radius_m"])}


def _survey_id(value) -> bool:
    return isinstance(value, str) and SURVEY_ID.fullmatch(value) is not None


def _parse_area(value) -> PlaceArea | None:
    shape = _area_shape(value)
    if shape is None or not _survey_id(value.get("survey_id")):
        return None
    return PlaceArea(survey_id=value["survey_id"], **shape)


def _parse_place(key, value) -> PublicPlace | None:
    shape = _area_shape(value)
    if shape is None or not _survey_id(key) or _mapping(value).get("mode") not in ("area", "block"):
        return None
    return PublicPlace(mode=value["mode"], **shape)


def _parse_places(value) -> dict[str, PublicPlace]:
    places = {}
    for key, place in _mapping(value).items():
        kept = _parse_place(key, place)
        if kept is not None:
            places[key] = kept
    return places


def _parse_sharing(block) -> SharingBlock:
    block = _mapping(block)
    target, location, notice = block.get("target"), block.get("location"), block.get("notice_version")
    return SharingBlock(
        target=target if target in ("maintainer", "own") else None,
        host=normalize_host(block.get("host")),
        location=location if location in ("none", "approximate", "exact") else "none",
        rounded_rows=block.get("rounded_rows") is True,
        approximate_location=_parse_area(block.get("approximate_location")),
        public_map=block.get("public_map") is True,
        public_places=_parse_places(block.get("public_places")),
        notice_version=notice if isinstance(notice, str) and notice != "" else None,
    )


SHARING_KEYS = (
    "target", "host", "location", "rounded_rows", "approximate_location", "public_map", "public_places",
    "notice_version",
)


def _sharing_value_ignored(key: str, value) -> bool:
    """Whether _parse_sharing drops or changes this key's value. An empty key is not a value, and a host or notice
    version that is text is kept (a host may normalise differently, which the device reads the same)."""
    if value is None:
        return False
    if key == "target":
        return value not in ("maintainer", "own")
    if key == "location":
        return value not in ("none", "approximate", "exact")
    if key in ("rounded_rows", "public_map"):
        return not isinstance(value, bool)
    if key == "approximate_location":
        return not isinstance(value, Mapping) or (len(value) > 0 and _parse_area(value) is None)
    if key == "public_places":
        return not isinstance(value, Mapping) or len(_parse_places(value)) != len(value)
    return not isinstance(value, str)  # host and notice_version


def sharing_ignored(data: Mapping) -> bool:
    """The raw sharing: block of a config.yml already read holds something the device ignores: a block that isn't a
    mapping, a key it doesn't know (the old `exact_location` among them), or a value that isn't one of its key's own.
    No block, and an empty one, hold nothing."""
    block = data.get("sharing")
    if block is None:
        return False
    if not isinstance(block, Mapping):
        return True
    return any(key not in SHARING_KEYS or _sharing_value_ignored(key, value) for key, value in block.items())


def _chosen_for_the_upload_host(upload: Upload, block: SharingBlock | None) -> bool:
    """The sharing: block was made for the server the upload goes to."""
    return block is not None and block.host is not None and block.host == normalize_host(upload.host)


def sharing_kind(upload: Upload, block: SharingBlock | None) -> Literal["none", "no_location", "approximate", "exact"]:
    """What the upload sends of the location, read as the gate reads it. "none" with the upload off. When the sharing:
    block was made for the server the upload goes to: "exact" for the exact location over https (the gate sends it
    over nothing else); "approximate" for an approximate one; "no_location" for no location, whatever `rounded_rows`
    says, and when the rows aren't rounded (they go out emptied, with no area). Anything else, a missing block or one
    for another server included, is "approximate": the rows as the database stores them."""
    if not upload.enabled:
        return "none"
    if _chosen_for_the_upload_host(upload, block):
        if block.location == "exact" and upload.protocol == "https":
            return "exact"
        if block.location == "approximate":
            return "approximate"
        if block.location == "none" or not block.rounded_rows:
            return "no_location"
    return "approximate"


def sends_public_map(upload: Upload, block: SharingBlock | None) -> bool:
    """The gate sends the public map's places: the upload is on, the block was made for the server the upload goes
    to, and it asks for the map. The server's owner no longer matters."""
    return upload.enabled and _chosen_for_the_upload_host(upload, block) and block.public_map


def read_sharing(read: ConfigRead) -> tuple[Upload, SharingBlock | None] | None:
    """The upload and the sharing: block (None when the file has no `sharing:` key) from a file already read with
    read_config, leniently; None when it couldn't be read."""
    if read.data is None:
        return None
    return _parse_upload(read.data), (_parse_sharing(read.data["sharing"]) if "sharing" in read.data else None)


SHARING_COMMENT = "Written by the control app's Sharing page. A choice made here isn't recorded: use the page."


@dataclass(frozen=True)
class CameraEntry:
    """One sensors.cameras entry, read as Node-RED reads it."""

    name: str  # the key
    frigate_camera: str  # the field when it is a non-empty string, else the key
    enabled: bool  # enabled is True
    camera_radar: str | None  # a non-empty string, else None
    plate_recognizer: bool  # plate_recognizer is True
    # config.yml records the camera's view as an intersection, as mountings() reads it. False from camera_entries, which
    # sees only the entry; NodeRedConfig.cameras() fills it in.
    intersection: bool = False


def camera_entries(data: Mapping) -> list[CameraEntry]:
    """Every sensors.cameras entry of a parsed config.yml, in file order. An entry that isn't a mapping (`main_st:` with
    nothing under it) reads as the defaults: Frigate's name is the key, and it is off."""
    found = []
    for name, entry in _mapping(_mapping(data.get("sensors")).get("cameras")).items():
        entry = _mapping(entry)
        field, radar = entry.get("frigate_camera"), entry.get("camera_radar")
        found.append(CameraEntry(
            name=str(name),
            frigate_camera=str(field) if isinstance(field, str) and field != "" else str(name),
            enabled=entry.get("enabled") is True,
            camera_radar=str(radar) if isinstance(radar, str) and radar != "" else None,
            plate_recognizer=entry.get("plate_recognizer") is True,
        ))
    return found


# Comments and blank lines, as ruamel keeps them. The text after a mapping's last line (a blank line, the comment above
# the next key) is stored in the trailing comment of the deepest last scalar inside it, after that scalar's own end of
# line. The helpers below move that text when an edit changes which scalar is last.


def _last_leaf(owner, key):
    """(container, key, index) of the comment slot that holds the text after owner[key]: the deepest last item of a
    block mapping or sequence, else the key itself."""
    container, index = owner, key
    while True:
        value = container[index]
        if not isinstance(value, (CommentedMap, CommentedSeq)) or not value or value.fa.flow_style():
            return container, index, 2 if isinstance(container, CommentedMap) else 0
        container, index = value, (list(value.keys())[-1] if isinstance(value, CommentedMap) else len(value) - 1)


def _split_after(owner, key) -> tuple[list | None, int, str, str]:
    """The comment slot after owner[key] (its list and index; None when it has none), and its text split into the last
    line's own end of line (and end-of-line comment) and the text after it."""
    container, index, slot = _last_leaf(owner, key)
    comments = container.ca.items.get(index)
    if not comments or comments[slot] is None:
        return None, slot, "", ""
    own, newline, after = comments[slot].value.partition("\n")
    return comments, slot, own + newline, after


def _text_after(owner, key) -> str:
    return _split_after(owner, key)[3]


def _take_after(owner, key) -> str:
    """Remove and return the text after owner[key]'s last line (its own end-of-line comment stays)."""
    comments, slot, own, after = _split_after(owner, key)
    if comments is not None:
        if own.strip():
            comments[slot].value = own
        else:
            comments[slot] = None
    return after


def _put_after(owner, key, text: str) -> None:
    """Put text after owner[key]'s last line, after what is there already."""
    if not text:
        return
    container, index, slot = _last_leaf(owner, key)
    comments = container.ca.items.setdefault(index, [None, None, None, None])
    if comments[slot] is None:
        comments[slot] = CommentToken("\n" + text, CommentMark(0), None)
    else:
        own = comments[slot].value
        comments[slot].value = (own if own.endswith("\n") else own + "\n") + text


def _lines(text: str) -> list[str]:
    return text.splitlines(keepends=True)


def _is_comment(line: str) -> bool:
    return line.lstrip().startswith("#")


def _drop_trailing(lines: list[str], test) -> list[str]:
    while lines and test(lines[-1]):
        lines = lines[:-1]
    return lines


def _blank_line(line: str) -> bool:
    return not line.strip()


def _set(entry: CommentedMap, key: str, value, after: tuple[str, ...]) -> None:
    """Set key in place, keeping its comment and a string's quoting; a new key goes after the first of `after` that
    the entry has, else first."""
    if key in entry:
        old = entry[key]
        if isinstance(old, ScalarString) and isinstance(value, str):
            value = type(old)(value)
        entry[key] = value
        return
    keys = list(entry.keys())
    position = next((keys.index(name) + 1 for name in after if name in entry), 0)
    entry.insert(position, key, value)


def _remove(entry: CommentedMap, key: str) -> None:
    if key in entry:
        del entry[key]
        entry.ca.items.pop(key, None)


def _flow_map(values: Mapping) -> CommentedMap:
    """A mapping written on one line, `{a: 1, b: 2}`."""
    mapping = CommentedMap(values)
    mapping.fa.set_flow_style()
    return mapping


def _places_map(places: Mapping) -> CommentedMap:
    """The public places: a block mapping of one-line mappings, or {} with none."""
    mapping = CommentedMap({key: _flow_map(place.model_dump()) for key, place in places.items()})
    if not mapping:
        mapping.fa.set_flow_style()
    return mapping


def _write(block: CommentedMap, key: str, value, after: str | None) -> None:
    """Set key in place (its comment and a string's quoting stay) or add it after `after`."""
    old = block.get(key)
    if isinstance(old, ScalarString) and isinstance(value, str) and not isinstance(value, ScalarString):
        value = type(old)(value)
    put_after(block, key, value, after=after)


def _append(owner: CommentedMap, key, value, holder=None) -> None:
    """Add key at the end of owner. It takes the text that ended owner (the blank line before the next block, and
    any comment above it), and when owner's last two keys have a blank line between them, its new last two do too.
    holder: (parent, key) for owner, where the text is when owner is empty."""
    keys = list(owner.keys())
    if keys:
        after = _take_after(owner, keys[-1])
    elif holder is not None:
        after = _take_after(*holder)
    else:
        after = ""
    if not keys:
        owner.fa.set_block_style()  # an empty mapping reads as {}
    owner[key] = value
    _put_after(owner, key, after)
    if len(keys) >= 2:
        before = (owner.ca.items.get(keys[-1]) or [None, None])[1] or []
        if _text_after(owner, keys[-2]).startswith("\n") or (before and _blank_line(before[0].value)):
            _put_after(owner, keys[-1], "\n")


def _heading_key(block: CommentedMap) -> str:
    """The key survey_id follows: heading_deg, or an old bearing in a file not yet converted."""
    return "bearing" if "bearing" in block and "heading_deg" not in block else "heading_deg"


def _drop_bearing(owner: CommentedMap, key, block: CommentedMap, heading_deg: int | None) -> None:
    """Remove an old bearing key from a sensor's deployment block (owner[key] is the sensor's entry, which holds the
    block): heading_deg takes its place and comment when the block has none yet, and the text after the sensor's last
    line stays where it was."""
    if "heading_deg" in block:
        after = _take_after(owner, key)
        _remove(block, "bearing")
        _put_after(owner, key, after)
        return
    block.insert(list(block.keys()).index("bearing"), "heading_deg", heading_deg)
    tokens = block.ca.items.pop("bearing", None)
    del block["bearing"]
    if tokens is not None:
        block.ca.items["heading_deg"] = tokens
        if tokens[2] is not None:  # an end-of-line comment keeps two spaces before it
            text = "heading_deg:" + ("" if heading_deg is None else f" {heading_deg}")
            tokens[2].start_mark = CommentMark(block.lc.col + len(text) + 2)


LIST_KEY = "opt_api_commands_array"
VERSION_KEYS = ("speed_unit", "speed_min", "magnitude_min", LIST_KEY)  # the keys a radar's settings version covers


def _radar_version(radar: Mapping) -> str:
    """The first 16 hex characters of SHA-256 over the radar's four keys as the file holds them: the raw values, a
    missing key left out and a blank one kept as null, serialised in one fixed way. It names a state of the keys and
    holds none of their text."""
    held = {key: radar[key] for key in VERSION_KEYS if key in radar}
    try:
        text = json.dumps(held, sort_keys=True, default=str)
    except (TypeError, ValueError):  # a hand-written mapping with mixed keys, or a YAML alias that holds itself
        text = repr(held)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _blank_value(value) -> bool:
    return value is None or value == ""


def _radar_keys(radar: Mapping) -> RadarKeys:
    value = radar.get(LIST_KEY)
    read = [] if _blank_value(value) else rules.read_list(value)
    return RadarKeys(
        enabled=radar.get("enabled") is True,
        speed_unit=rules.read_unit(radar.get("speed_unit")) or rules.DEFAULT_UNIT,
        speed_min=rules.read_speed_min(radar.get("speed_min")),
        magnitude_min=rules.read_magnitude_min(radar.get("magnitude_min")),
        extra_commands=[rules.split_ending(entry)[0] for entry in read or []],
        commands_readable=read is not None,
    )


def _setting_value(key: str, value):
    """What goes in the file: a unit's word, a whole speed as a whole number, else the float; a threshold as an int."""
    if key == "speed_min":
        return int(value) if float(value).is_integer() else float(value)
    return value if key == "speed_unit" else int(value)


def _command_list(entries: list[str]) -> CommentedSeq:
    """The list as written: block style with every entry double-quoted, so a command such as `#x` or `R>5: a` stays one
    string; `[]` when empty."""
    seq = CommentedSeq(DoubleQuotedScalarString(entry) for entry in entries)
    if entries:
        seq.fa.set_block_style()
    else:
        seq.fa.set_flow_style()
    return seq


def _enabled_sensors_of(data: Mapping) -> list[tuple[str, str, object]]:
    """(type, name, the sensor's own `deployment` value) for every enabled sensor of a parsed config.yml, in the file's
    order."""
    return [
        (sensor_type, str(name), sensor.get("deployment"))
        for sensor_type in SENSOR_TYPES
        for name, sensor in _mapping(_mapping(data.get("sensors")).get(sensor_type)).items()
        if isinstance(sensor, Mapping) and sensor.get("enabled") is True
    ]


def _heading_blocks_of(data: Mapping) -> list[tuple[str, str, Mapping]]:
    """(type, name, block) for every enabled sensor, with the deployment block its heading comes from, as Node-RED's
    init config defaults copies it down: the sensor's own block when that has a heading_deg or an old bearing key
    (even a blank one), else the top-level block."""
    top = _mapping(data.get("deployment"))
    found = []
    for sensor_type, name, own in _enabled_sensors_of(data):
        settles = isinstance(own, Mapping) and ("heading_deg" in own or "bearing" in own)
        found.append((sensor_type, name, own if settles else top))
    return found


def mountings_of(data: Mapping) -> list[Mounting]:
    """Every enabled sensor of a parsed config.yml, in the file's order, with how it is mounted as the engine reads it:
    each of the four other keys, and each of the eight (a radar's seven and the intersection tick), is the sensor's own
    block's when that has the key (even blank), else the top-level block's, as init config defaults copies them down,
    and the heading is the one the sensor's heading block gives. A block that isn't a mapping is no block."""
    top = _mapping(data.get("deployment"))
    found = []
    for (sensor_type, name, own), (_, _, heading_block) in zip(
        _enabled_sensors_of(data), _heading_blocks_of(data), strict=True
    ):
        raw = {key: heading_block[key] for key in ("heading_deg", "bearing") if key in heading_block}
        for key in (*FIELDS[1:], *AIM_FIELDS):
            source = own if isinstance(own, Mapping) and key in own else top
            if key in source:
                raw[key] = source[key]
        found.append(read_mounting(sensor_type, name, raw))
    return found


class NodeRedConfig:
    """config.yml loaded for reading and editing. Edit with the set_* methods, then save()."""

    def __init__(self, path: Path):
        self._path = Path(path)
        self._blank_to_move = None  # the blank line to hand to a new deployment block's last key at save time
        try:
            self._file = nodered.open_config(self._path)
        except FileNotFoundError:
            raise ConfigError("missing") from None
        except (OSError, UnicodeDecodeError):
            raise ConfigError("unreadable") from None
        except MarkedYAMLError as error:
            mark = error.problem_mark or error.context_mark
            if mark is None:
                raise ConfigError("invalid") from None
            raise ConfigError("invalid", mark.line + 1, mark.column + 1) from None
        except YAMLError:
            raise ConfigError("invalid") from None
        if not isinstance(self._file.data, CommentedMap):
            raise ConfigError("invalid")

    # reading

    def deployment(self) -> Deployment:
        """The deployment keys, leniently: see read_deployment."""
        return _parse_deployment(self._file.data)

    def _heading_blocks(self) -> list[tuple[str, str, Mapping]]:
        return _heading_blocks_of(self._file.data)

    def _enabled_sensors(self) -> list[tuple[str, str, object]]:
        return _enabled_sensors_of(self._file.data)

    def sensors(self) -> list[SensorHeading]:
        """Every enabled sensor with its heading as the engine reads it (see read_heading); None when blank or not a
        heading."""
        return [
            SensorHeading(sensor_type=sensor_type, sensor_name=name, heading_deg=read_heading(block))
            for sensor_type, name, block in self._heading_blocks()
        ]

    def mountings(self) -> list[Mounting]:
        """Every enabled sensor, in sensors()'s order, with how it is mounted as the engine reads it: see mountings_of.
        Read by mounting.read, so `measured` and `cosine_typed` are None: the file doesn't say."""
        return mountings_of(self._file.data)

    def listed_sensors(self) -> set[tuple[str, str]] | None:
        """(type, name) of every sensor the file lists under any type, on or off; None when `sensors` isn't a mapping,
        and the engine then ends no deployment."""
        sensors = self._file.data.get("sensors")
        if not isinstance(sensors, Mapping):
            return None
        return {(str(sensor_type), str(name)) for sensor_type, block in sensors.items() for name in _mapping(block)}

    def cameras(self) -> list[CameraEntry]:
        """The sensors.cameras entries, each with its intersection tick as mountings() reads it (the camera's own
        block's, else the top-level block's); a camera that is off is no mounting, so its tick reads false."""
        ticked = {m.sensor_name for m in self.mountings() if m.sensor_type == "cameras" and m.intersection is True}
        return [replace(entry, intersection=entry.name in ticked) for entry in camera_entries(self._file.data)]

    def radars(self) -> dict[str, bool]:
        """Each sensors.radars entry's name, and whether it is on."""
        radars = _mapping(_mapping(self._file.data.get("sensors")).get("radars"))
        return {str(name): _mapping(radar).get("enabled") is True for name, radar in radars.items()}

    def camera_radars(self) -> dict[tuple[str, str], tuple[str, str]]:
        """Each enabled camera whose camera_radar names an enabled radar -> that radar, as (type, name): the camera's
        intersection tick is the radar's (decision 17; mounting.with_cameras_ticks). A camera with no radar has a tick
        of its own."""
        enabled = {(sensor_type, name) for sensor_type, name, _ in self._enabled_sensors()}
        found = {}
        for camera in camera_entries(self._file.data):
            key, radar = ("cameras", camera.name), ("radars", camera.camera_radar)
            if camera.camera_radar is not None and key in enabled and radar in enabled:
                found[key] = radar
        return found

    def radar_cosines(self) -> dict[str, tuple[float, float]]:
        """Every sensors.radars entry's (inbound, outbound) pair, on or off, read as init config defaults reads the two
        keys (mounting.read_cosine): a key that isn't a number from 0 to 89 is 0."""
        radars = _mapping(_mapping(self._file.data.get("sensors")).get("radars"))
        return {str(name): read_cosine(radar) for name, radar in radars.items()}

    def radar_settings(self) -> dict[str, RadarKeys]:
        """Every sensors.radars entry that is a mapping, on or off, in file order, with its settings read as init config
        defaults reads them."""
        radars = _mapping(_mapping(self._file.data.get("sensors")).get("radars"))
        return {str(name): _radar_keys(radar) for name, radar in radars.items() if isinstance(radar, Mapping)}

    def radar_versions(self) -> dict[str, str]:
        """The radars radar_settings lists, each with the version of its four keys (see _radar_version), which changes
        whenever one of them does, by hand or by a save."""
        radars = _mapping(_mapping(self._file.data.get("sensors")).get("radars"))
        return {str(name): _radar_version(radar) for name, radar in radars.items() if isinstance(radar, Mapping)}

    def blank_headings(self) -> list[tuple[str, str]]:
        """(type, name) of every enabled sensor whose heading, as the engine copies it down, is missing or empty: the
        block it comes from holds no heading_deg and no old bearing with a value. One that holds a value the reader
        refuses, which sensors() also reads as None, isn't blank."""
        return [
            (sensor_type, name)
            for sensor_type, name, block in self._heading_blocks()
            if _blank(block.get("heading_deg")) and _blank(block.get("bearing"))
        ]

    def upload(self) -> Upload:
        """The thingsboard: block, leniently: see _parse_upload."""
        return _parse_upload(self._file.data)

    def sharing_block(self) -> SharingBlock | None:
        """The sharing: block, leniently; None when the file has no `sharing:` key at all."""
        data = self._file.data
        return _parse_sharing(data["sharing"]) if "sharing" in data else None

    def sharing(self) -> Literal["none", "no_location", "approximate", "exact"]:
        """What the upload sends: see sharing_kind."""
        return sharing_kind(self.upload(), self.sharing_block())

    # editing

    def _deployment_block(self) -> CommentedMap:
        """The top-level deployment block, created (after thingsboard when that is there, else at the end) when it is
        missing or empty."""
        data = self._file.data
        block = data.get("deployment")
        if isinstance(block, CommentedMap):
            return block
        if block is not None:
            raise ConfigError("invalid")
        block = CommentedMap()
        if "deployment" in data:
            data["deployment"] = block
        elif "thingsboard" in data:
            position = list(data.keys()).index("thingsboard") + 1
            data.insert(position, "deployment", block)
            above = data["thingsboard"]
            if isinstance(above, CommentedMap) and above and position < len(data) - 1:
                self._blank_to_move = (above, list(above.keys())[-1], block)
        else:
            data["deployment"] = block
        return block

    def set_place(self, survey_id: str | None, lat: float | None, lon: float | None) -> None:
        """Write deployment.survey_id (lower case) and lat and lon; None leaves a key empty (`lat:`)."""
        if survey_id is not None and normalize_survey_id(survey_id) is None:
            raise ValueError("survey_id must be a survey id")
        lat = exact(lat, "lat")
        lon = exact(lon, "lon")
        block = self._deployment_block()
        put_after(block, "lat", lat)
        put_after(block, "lon", lon, after="lat")
        put_after(block, "survey_id", None if survey_id is None else survey_id.lower(), after=_heading_key(block))

    def set_survey_id(self, survey_id: str) -> None:
        """Write deployment.survey_id (lower case) alone, leaving lat and lon as the file has them."""
        if normalize_survey_id(survey_id) is None:
            raise ValueError("survey_id must be a survey id")
        block = self._deployment_block()
        put_after(block, "survey_id", survey_id.lower(), after=_heading_key(block))

    def set_timezone(self, zone: str | None) -> bool:
        """Write deployment.timezone as plain text, after survey_id when the block lacks the key. None blanks a
        key that is there and adds none. True when this changed the block's value, compared as the file holds it (not as
        read_zone reads it: a number, an empty string, or a name with spaces inside quotes is changed); False, and the
        block untouched, when the key already holds exactly that value, or is missing or blank with None given."""
        if zone is not None and read_zone(zone) != zone:
            raise ValueError("timezone must be a time zone name")
        if zone is None:
            block = self._file.data.get("deployment")
            if not isinstance(block, CommentedMap) or "timezone" not in block:
                return False
            if block["timezone"] in (None, ""):
                return False
        else:
            block = self._deployment_block()
            held = block.get("timezone")
            if isinstance(held, str) and held == zone:
                return False
        put_after(block, "timezone", zone, after="survey_id")
        return True

    def set_sensor_heading(self, sensor_type: str, sensor_name: str, heading_deg: int | None) -> None:
        """Write sensors.<type>.<name>.deployment.heading_deg as a plain number, or blank for None, creating the sensor's
        deployment block when it has none and the heading says something the top-level one doesn't. An old bearing key
        in the block goes: heading_deg takes its place and comment when the block has no heading_deg yet.

        Raises ValueError for a value that isn't a heading, KeyError for a sensor that isn't in the file, and
        ConfigError("invalid") for a deployment value that isn't a mapping.
        """
        if heading_deg is not None and not valid_heading(heading_deg):
            raise ValueError("heading_deg must be a whole number from 0 to 359, or None")
        if sensor_type not in SENSOR_TYPES:
            raise KeyError(sensor_type)
        sensors = _mapping(_mapping(self._file.data.get("sensors")).get(sensor_type))
        sensor = sensors.get(sensor_name)
        if not isinstance(sensor, CommentedMap):
            raise KeyError(sensor_name)
        block = sensor.get("deployment")
        if block is None:
            if heading_deg is None and read_heading(_mapping(self._file.data.get("deployment"))) is None:
                return  # it reads blank already (the engine copies the top-level heading down): no block to add
            block = self._add_block(sensors, sensor_name)
        elif not isinstance(block, CommentedMap):
            raise ConfigError("invalid")
        if "bearing" in block:
            _drop_bearing(sensors, sensor_name, block, heading_deg)
        put_after(block, "heading_deg", heading_deg)

    @staticmethod
    def _add_block(sensors: CommentedMap, sensor_name: str) -> CommentedMap:
        """A new `deployment:` block at the end of a sensor's entry, holding a blank heading_deg. The text after the
        sensor's last line (a blank line, the comment above the next sensor) moves to the block's, whatever the sensor's
        last key held, a block list included."""
        sensor = sensors[sensor_name]
        block = CommentedMap()
        tail = _take_after(sensors, sensor_name)
        sensor["deployment"] = block
        block["heading_deg"] = None
        _put_after(sensors, sensor_name, tail)
        return block

    def set_sensor_mounting(self, sensor_type: str, sensor_name: str, mounting: Mounting | None) -> None:
        """Write how a sensor is mounted under sensors.<type>.<name>.deployment: the heading as set_sensor_heading
        writes it, then pitch_deg, height_m, view_distance_m, and mount after it in that order, and after the mount the
        eight (AIM_FIELDS' order), each a plain value; a tick is written true. A value that is None, or a tick that
        isn't set, removes its key. `measured`, `cosine_typed`, and the typed angles are the control app's alone and are
        never written. A mounting of None removes the four keys and the eight and leaves the heading alone. A sensor
        with nothing to say gets no block.

        Raises KeyError for a sensor that isn't in the file and ConfigError("invalid") for a deployment value that isn't
        a mapping."""
        if sensor_type not in SENSOR_TYPES:
            raise KeyError(sensor_type)
        sensors = _mapping(_mapping(self._file.data.get("sensors")).get(sensor_type))
        sensor = sensors.get(sensor_name)
        if not isinstance(sensor, CommentedMap):
            raise KeyError(sensor_name)
        if mounting is not None:
            self.set_sensor_heading(sensor_type, sensor_name, mounting.heading_deg)
        values = {key: None if mounting is None else getattr(mounting, key) for key in (*FIELDS[1:], *AIM_FIELDS)}
        for key in TICKS:
            values[key] = True if values[key] is True else None
        block = sensor.get("deployment")
        if block is None:
            if all(value is None for value in values.values()):
                return
            block = self._add_block(sensors, sensor_name)
        elif not isinstance(block, CommentedMap):
            raise ConfigError("invalid")
        previous = "heading_deg"
        for key, value in values.items():
            if value is None:
                if key in block:
                    tail = _take_after(sensors, sensor_name)  # the text after the sensor's last line stays after it
                    _remove(block, key)
                    _put_after(sensors, sensor_name, tail)
                continue
            _write(block, key, value, previous)
            previous = key

    def set_radar_cosine(self, name: str, inbound: float | None, outbound: float | None) -> None:
        """Write sensors.radars.<name>'s two cosine keys as plain numbers after `enabled`, inbound first. None removes a
        key. A number is written, except that 0 isn't written where the key is absent, so a file with no keys stays as
        it is, and a value the key already holds is left alone.

        Raises KeyError for a radar that isn't in the file."""
        radar = _mapping(_mapping(self._file.data.get("sensors")).get("radars")).get(name)
        if not isinstance(radar, CommentedMap):
            raise KeyError(name)
        previous = "enabled"
        for way, value in (("inbound", inbound), ("outbound", outbound)):
            key = COSINE_KEYS[way]
            if value is None:
                if key in radar:
                    radars = self._file.data["sensors"]["radars"]
                    tail = _take_after(radars, name)
                    _remove(radar, key)
                    _put_after(radars, name, tail)
                continue
            held = radar.get(key)
            if key in radar and isinstance(held, (int, float)) and not isinstance(held, bool) and held == value:
                previous = key
                continue
            if key not in radar and value == 0:
                continue
            _write(radar, key, float(value), previous)
            previous = key

    def set_radar_settings(
        self, name: str, speed_unit: str, speed_min: float | None, magnitude_min: int | None,
        extra_commands: list[str],
    ) -> list[str]:
        """Write sensors.radars.<name>'s speed_unit, speed_min, magnitude_min, and opt_api_commands_array from values
        the caller has already checked and trimmed. A key that already reads as the value is left alone (an old string
        list that reads the same included), so a form as loaded writes nothing. "mph" removes speed_unit, None removes
        a number's key. A new key goes after the last of `enabled` and the two cosine keys the radar has, in that order;
        the list is a block list of double-quoted entries as given, no line endings (`[]` when empty), that stays where it
        is, or goes after the rest when new. Comments elsewhere stay.

        Returns the names of what changed, in the order speed_unit, speed_min, magnitude_min, extra_commands.
        Raises KeyError for a radar that isn't a mapping in the file."""
        radars = _mapping(_mapping(self._file.data.get("sensors")).get("radars"))
        radar = radars.get(name)
        if not isinstance(radar, CommentedMap):
            raise KeyError(name)
        held = _radar_keys(radar)
        wanted = {
            "speed_unit": (speed_unit or rules.DEFAULT_UNIT, held.speed_unit),
            "speed_min": (speed_min, held.speed_min),
            "magnitude_min": (magnitude_min, held.magnitude_min),
        }
        changed = [key for key, (new, old) in wanted.items() if new != old]
        entries = list(extra_commands)
        if not held.commands_readable or held.extra_commands != entries:
            changed.append("extra_commands")
        if not changed:
            return []
        tail = _take_after(radars, name)  # the text after the radar's last line stays after its new last line
        anchors = [key for key in ("enabled", *COSINE_KEYS.values()) if key in radar]
        order = list(radar.keys())
        previous = max(anchors, key=order.index) if anchors else None
        for key in ("speed_unit", "speed_min", "magnitude_min"):
            new = wanted[key][0]
            if key in changed:
                if new is None or (key == "speed_unit" and new == rules.DEFAULT_UNIT):
                    _remove(radar, key)
                    continue
                _write(radar, key, _setting_value(key, new), previous)
            if key in radar:
                previous = key
        if "extra_commands" in changed:
            if entries or LIST_KEY in radar:
                _write(radar, LIST_KEY, _command_list(entries), previous)
        _put_after(radars, name, tail)
        return [key for key in ("speed_unit", "speed_min", "magnitude_min", "extra_commands") if key in changed]

    def set_upload(self, enabled: bool, host: str, protocol: str, port: int | None) -> None:
        """Write thingsboard.enabled, host (trimmed), protocol and port, in that order, creating the block (first in
        the file) when it is missing. port None removes the key; a commented `# port:` line stays a comment.

        Raises ValueError for a protocol that isn't http or https and a port that isn't 1 to 65535."""
        if protocol not in ("http", "https"):
            raise ValueError("protocol must be http or https")
        if port is not None and (isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65536):
            raise ValueError("port must be a number from 1 to 65535")
        data = self._file.data
        block = data.get("thingsboard")
        if not isinstance(block, CommentedMap) or not block:
            if block is not None and not isinstance(block, CommentedMap):
                raise ConfigError("invalid")
            after = _take_after(data, "thingsboard") if "thingsboard" in data else None
            block = CommentedMap()
            if "thingsboard" in data:
                data["thingsboard"] = block
            else:
                data.insert(0, "thingsboard", block)
            block.fa.set_block_style()
            created_after = "\n" if after is None else after  # the text below the block, put there once it has keys
        else:
            created_after = None
        _write(block, "enabled", enabled, None)
        _write(block, "host", host.strip(), "enabled")
        _write(block, "protocol", protocol, "host")
        if port is not None:
            _write(block, "port", port, "protocol")
        elif "port" in block:
            after = _take_after(data, "thingsboard")
            _remove(block, "port")
            _put_after(data, "thingsboard", after)
        if created_after is not None:
            _put_after(data, "thingsboard", created_after)

    def set_sharing(self, block: SharingBlock) -> None:
        """Write the eight sharing: keys in order (SHARING_KEYS). A block the file has keeps its comments and quoting,
        a missing key is added and a misplaced one moved, so the eight come first in that order, and an old
        `exact_location` key is removed (any other unknown key stays); a missing, empty or non-mapping value is
        replaced by a new block (the block belongs to the Sharing page), created after thingsboard: (at the end of
        the file without it), with the comment SHARING_COMMENT above its first key. None is written as an empty key,
        notice_version single-quoted, the area and each public place as a one-line mapping, no places as {}."""
        values = {
            "target": block.target,
            "host": block.host,
            "location": block.location,
            "rounded_rows": block.rounded_rows,
            "approximate_location": None if block.approximate_location is None else _flow_map(
                block.approximate_location.model_dump()
            ),
            "public_map": block.public_map,
            "public_places": _places_map(block.public_places),
            "notice_version": None if block.notice_version is None else SingleQuotedScalarString(block.notice_version),
        }
        data = self._file.data
        current = data.get("sharing")
        if isinstance(current, CommentedMap) and current:
            # The text after the block (a blank line, the comment above the next key) follows whichever key is last.
            after = _take_after(data, "sharing")
            _remove(current, "exact_location")
            for position, (key, value) in enumerate(values.items()):
                if key in current:
                    _write(current, key, value, None)
                    if list(current.keys()).index(key) != position:
                        kept, comments = current[key], current.ca.items.pop(key, None)
                        del current[key]
                        current.insert(position, key, kept)
                        if comments is not None:
                            current.ca.items[key] = comments
                else:
                    current.insert(position, key, value)
            _put_after(data, "sharing", after)
            return
        created = CommentedMap(values)
        created.yaml_set_comment_before_after_key("target", before=SHARING_COMMENT, indent=4)
        if "sharing" in data:
            after = _take_after(data, "sharing")
            data["sharing"] = created
            _put_after(data, "sharing", after)
        elif "thingsboard" in data and list(data.keys())[-1] != "thingsboard":
            data.insert(list(data.keys()).index("thingsboard") + 1, "sharing", created)
            above = data["thingsboard"]
            if isinstance(above, CommentedMap) and above:
                blank_line_after(above, list(above.keys())[-1], created, "notice_version", move=False)
        else:
            _append(data, "sharing", created)
            if "thingsboard" in data and list(data.keys())[-2] == "thingsboard" and not _text_after(
                data, "thingsboard"
            ).startswith("\n"):
                _put_after(data, "thingsboard", "\n")  # a blank line between the two blocks, as elsewhere

    def _camera(self, name: str) -> tuple[CommentedMap, object]:
        """sensors.cameras and the key that reads as name. Raises KeyError for a camera that isn't in the file."""
        sensors = self._file.data.get("sensors")
        cameras = sensors.get("cameras") if isinstance(sensors, CommentedMap) else None
        if isinstance(cameras, CommentedMap):
            for key in cameras:
                if str(key) == name:
                    return cameras, key
        raise KeyError(name)

    @staticmethod
    def _unshared(cameras: CommentedMap, key) -> None:
        """Refuse an entry that carries an anchor (`main_st: &cam`) or is the same object as another entry (through an
        alias, `picam_h265: *cam`): an edit to it would change every entry that shares it."""
        entry = cameras[key]
        if entry is None:
            return
        anchor = getattr(entry, "anchor", None)
        if getattr(anchor, "value", None) is not None:
            raise ConfigError("invalid")
        if any(other is entry for name, other in cameras.items() if name != key):
            raise ConfigError("invalid")

    @staticmethod
    def _entry(cameras: CommentedMap, key) -> CommentedMap:
        """An entry to edit; one with nothing under it (`main_st:`) becomes an empty mapping."""
        entry = cameras[key]
        if entry is None:
            entry = cameras[key] = CommentedMap()
        elif not isinstance(entry, CommentedMap):
            raise ConfigError("invalid")
        return entry

    def add_camera(
        self, name: str, frigate_camera: str, enabled: bool, camera_radar: str | None, plate_recognizer: bool | None
    ) -> None:
        """Add sensors.cameras.<name> at the end of the block, creating the block (at the end of sensors) and sensors
        (at the end of the file) when they are missing. None writes no camera_radar or plate_recognizer key.

        Raises ValueError when name is already a camera."""
        entry = CommentedMap()
        entry["frigate_camera"] = frigate_camera
        entry["enabled"] = enabled
        if camera_radar is not None:
            entry["camera_radar"] = camera_radar
        if plate_recognizer is not None:
            entry["plate_recognizer"] = plate_recognizer
        data = self._file.data
        sensors = data.get("sensors")
        if sensors is None and "sensors" not in data:
            _append(data, "sensors", CommentedMap([("cameras", CommentedMap([(name, entry)]))]))
            return
        if sensors is None:
            sensors = data["sensors"] = CommentedMap()
        elif not isinstance(sensors, CommentedMap):
            raise ConfigError("invalid")
        cameras = sensors.get("cameras")
        if cameras is None and "cameras" not in sensors:
            _append(sensors, "cameras", CommentedMap([(name, entry)]), holder=(data, "sensors"))
            return
        if cameras is None:
            cameras = sensors["cameras"] = CommentedMap()
        elif not isinstance(cameras, CommentedMap):
            raise ConfigError("invalid")
        if any(str(key) == name for key in cameras):
            raise ValueError("a camera already has that name")
        _append(cameras, name, entry, holder=(sensors, "cameras"))

    def set_camera(self, name: str, enabled: bool, camera_radar: str | None, plate_recognizer: bool | None) -> None:
        """Set a camera's enabled, camera_radar (None removes the key), and plate_recognizer (None leaves the key as it
        is). A key the entry doesn't have yet is added in the order add_camera writes them.

        Raises KeyError for a camera that isn't in the file, ConfigError("invalid") for an entry shared through an
        alias (see _unshared)."""
        cameras, key = self._camera(name)
        self._unshared(cameras, key)
        entry = self._entry(cameras, key)
        after = _take_after(cameras, key)
        _set(entry, "enabled", enabled, ("frigate_camera",))
        if camera_radar is None:
            _remove(entry, "camera_radar")
        else:
            _set(entry, "camera_radar", camera_radar, ("enabled",))
        if plate_recognizer is not None:
            _set(entry, "plate_recognizer", plate_recognizer, ("camera_radar", "enabled"))
        _put_after(cameras, key, after)

    def point_camera(self, name: str, frigate_camera: str) -> None:
        """Set a camera's frigate_camera, as the entry's first key when it has none.

        Raises KeyError for a camera that isn't in the file, ConfigError("invalid") for an entry shared through an
        alias (see _unshared)."""
        cameras, key = self._camera(name)
        self._unshared(cameras, key)
        self._point(cameras, key, frigate_camera)

    def _point(self, cameras: CommentedMap, key, frigate_camera: str) -> None:
        entry = self._entry(cameras, key)
        after = _take_after(cameras, key)
        _set(entry, "frigate_camera", frigate_camera, ())
        _put_after(cameras, key, after)

    def rename_camera(self, old: str, new: str) -> None:
        """Re-key a camera in place: its position, the comments on and above it, and every key under it stay. When
        the entry has no frigate_camera (or one that names no camera: empty, or not a string), it gets frigate_camera:
        <old> as its first key, so that it still names the Frigate camera it named.

        Raises KeyError for a camera that isn't in the file, ConfigError("invalid") for an entry shared through an
        alias (see _unshared), ValueError when new is already a camera."""
        cameras, key = self._camera(old)
        if any(str(other) == new for other in cameras):
            raise ValueError("a camera already has that name")
        self._unshared(cameras, key)
        if cameras[key] is not None and not isinstance(cameras[key], CommentedMap):
            raise ConfigError("invalid")
        position = list(cameras.keys()).index(key)
        comments = cameras.ca.items.pop(key, None)
        entry = cameras.pop(key)
        cameras.insert(position, new, entry)
        if comments is not None:
            cameras.ca.items[new] = comments
        field = entry.get("frigate_camera") if entry is not None else None
        if not isinstance(field, str) or field == "":
            self._point(cameras, new, str(key))

    def remove_camera(self, name: str) -> None:
        """Remove a camera with the comment directly above it. The blank lines around it close up as the file has them
        between its other entries, and the text after it (a blank line, the comment above what comes next) stays.

        Raises KeyError for a camera that isn't in the file."""
        cameras, key = self._camera(name)
        sensors = self._file.data["sensors"]
        keys = list(cameras.keys())
        position = keys.index(key)
        after = _take_after(cameras, key)
        cameras.ca.items.pop(key, None)  # its own line's comments, and any kept before its key
        del cameras[key]
        if position > 0:
            # The text between the entry above and this one ends with this one's comment: drop that, and the blank
            # lines then left at its end, and keep what came after this one.
            previous = keys[position - 1]
            between = _drop_trailing(_drop_trailing(_lines(_take_after(cameras, previous)), _is_comment), _blank_line)
            _put_after(cameras, previous, "".join(between) + after)
            return
        # The first entry's comment is kept with the cameras key, as the lines before the block's first key (the block
        # holds the same list).
        slot = sensors.ca.items.setdefault("cameras", [None, None, None, None])
        if slot[3] is None:
            slot[3] = []
        above = slot[3]
        while above and _is_comment(above[-1].value):
            above.pop()
        if not cameras:
            # `cameras:` with nothing under it, as a person would leave it (an empty mapping would print as {}, after
            # the text that follows it)
            sensors["cameras"] = None
            if not any(_is_comment(token.value) for token in above):
                above.clear()
            _put_after(sensors, "cameras", after)
            return
        # The comment that was above the next entry moves up with it; the blank line between them goes.
        lines = _drop_trailing(_drop_trailing(_lines(after)[::-1], _blank_line)[::-1], _blank_line)
        above.extend(
            CommentToken(line.lstrip(" "), CommentMark(len(line) - len(line.lstrip(" "))), None) for line in lines
        )
        following = cameras.ca.items.get(keys[1])
        if following is not None and following[1]:
            while following[1] and _blank_line(following[1][0].value):
                following[1].pop(0)

    def save(self) -> bool:
        """Write the file when the edits changed it. True when it did (a backup is beside it); False, and nothing
        written, when it is as it was loaded."""
        if self._blank_to_move is not None:
            owner, key, block = self._blank_to_move
            self._blank_to_move = None
            if block:
                blank_line_after(owner, key, block, list(block.keys())[-1], move=False)
        try:
            return self._file.save() is not None
        except ConcurrentEditError:
            raise ConfigError("changed") from None
        except OSError:
            raise ConfigError("write_failed") from None
