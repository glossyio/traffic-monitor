"""What the owner agreed to share: one row per change, and the latest row per target and consent is the answer.

A target is 'maintainer' (the maintainer's server), 'own:<host>' (an operator's own server), or 'file' (sharing by
file: nothing is uploaded, and each copy downloaded carries the location chosen for it, so 'file' has no `location`
row). A host named "file" is 'own:file', never the file target. Nothing in this module logs or audits a host; the host
is part of a target key and stays in the database.
"""

from typing import Literal, NamedTuple

from pydantic import BaseModel

from tm_control.core.auth import _reading, _timestamp, _writing
from tm_control.core.state import State

CONSENTS = ("share_data", "location", "public_map")
LEGACY_EXACT = "exact_location"  # old rows only: it reads as exact until a location row exists
MAINTAINER = "maintainer"
FILE = "file"  # the target of sharing by file: no upload, each copy chooses its own location
NOTICED = (MAINTAINER, FILE)  # the targets the maintainer's notice applies to
OWN_SERVER = "own-server"  # a row's notice_version for a consent given for an operator's own server
PRE_CONSENT = "pre-consent"  # a row's notice_version for a share that began before consent was recorded

_REVIEW_KEY = "sharing_review_needed"


TargetKind = Literal["maintainer", "own", "file"]  # what the API calls a target key


def api_kind(target: str | None) -> TargetKind | None:
    """What the API calls a consent target key: 'own' for any `own:<host>`, never its host; None for no target."""
    if target is None:
        return None
    if target == MAINTAINER:
        return "maintainer"
    return "file" if target == FILE else "own"


class Level(NamedTuple):
    """The location a server receives: 'none', 'approximate', or 'exact'. `size` is the area's width in the square's
    units, set only for approximate."""

    location: str
    size: int | None


FILE_LEVEL = Level("exact", None)  # what a place's map choice is held to by file: nothing but the copy's own choice
DATABASE_LEVEL = Level("approximate", 8)  # what the database stores: about 1 km, as the rows go out unchanged

_APPROXIMATE_SIZES = (32, 8, 4, 2, 1)  # coarse to exact


def exactness(level: Level) -> int:
    """0 for none, 1 to 5 for approximate at 32, 8, 4, 2, 1, and 6 for exact: a higher number is a finer location."""
    if level.location == "none":
        return 0
    if level.location == "exact":
        return len(_APPROXIMATE_SIZES) + 1
    return _APPROXIMATE_SIZES.index(level.size) + 1


def normalize_host(value) -> str | None:
    """The host as Node-RED compares it: trimmed, lower-case, without a leading http:// or https:// and without one
    trailing slash. None for a blank or non-string value."""
    if not isinstance(value, str):
        return None
    host = value.strip().lower()
    for scheme in ("http://", "https://"):
        if host.startswith(scheme):
            host = host[len(scheme):]
            break
    if host.endswith("/"):
        host = host[:-1]
    return host or None


def target_key(host, maintainer_host: str) -> str | None:
    """'maintainer' when `host` is the maintainer's, 'own:<host>' for any other, None for no host."""
    normalized = normalize_host(host)
    if normalized is None:
        return None
    if normalized == normalize_host(maintainer_host):
        return MAINTAINER
    return "own:" + normalized


class Consent(BaseModel):
    consent: str
    granted: bool
    notice_version: str
    at: str
    user_id: int | None
    note: str | None
    level: str | None = None
    size: int | None = None


class Consents:
    def __init__(self, state: State):
        self.state = state

    def latest(self, target: str) -> dict[str, Consent]:
        """The newest row per consent for `target`; a consent never recorded is absent. Rows are ordered by id
        (insertion order), not by time: a unit's clock can step back, and rows are never deleted."""
        with _reading(self.state) as con:
            rows = con.execute(
                "SELECT consent, granted, notice_version, at, user_id, note, level, size FROM sharing_consents "
                "WHERE target = ? ORDER BY id",
                (target,),
            ).fetchall()
        latest: dict[str, Consent] = {}
        for row in rows:  # oldest first, so a later row replaces an earlier one
            latest[row["consent"]] = Consent(**{**dict(row), "granted": bool(row["granted"])})
        return latest

    def granted(self, target: str, consent: str) -> bool:
        found = self.latest(target).get(consent)
        return found is not None and found.granted

    def level(self, target: str) -> Level | None:
        """The location level in force for `target`: the newest `location` row when it is granted. With no `location`
        row at all, a granted old `exact_location` row reads as exact. Otherwise no level is in force."""
        latest = self.latest(target)
        found = latest.get("location")
        if found is not None:
            return Level(found.level, found.size) if found.granted else None
        old = latest.get(LEGACY_EXACT)
        return Level("exact", None) if old is not None and old.granted else None

    def record(
        self,
        target: str,
        consent: str,
        granted: bool,
        notice_version: str,
        user_id: int | None,
        note: str | None = None,
        now: float | None = None,
        level: Level | None = None,
    ) -> None:
        """Record one change. A `location` row takes a level and every other consent refuses one; the level's size is
        stored for approximate only."""
        if (consent == "location") != (level is not None):
            raise ValueError("a level goes with the location consent, and only with it")
        with _writing(self.state) as con:
            con.execute(
                "INSERT INTO sharing_consents (target, consent, granted, notice_version, at, user_id, note, level, size) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    target, consent, int(granted), notice_version, _timestamp(now), user_id, note,
                    None if level is None else level.location,
                    level.size if level is not None and level.location == "approximate" else None,
                ),
            )

    def targets(self) -> list[str]:
        """Every target with any row, granted or not, in the order its first row was recorded."""
        with _reading(self.state) as con:
            rows = con.execute("SELECT target FROM sharing_consents GROUP BY target ORDER BY MIN(id)").fetchall()
        return [row["target"] for row in rows]

    def withdraw_all(self, target: str, user_id: int | None, note: str | None, now: float | None = None) -> list[str]:
        """Withdraw every consent whose latest row is granted, in one transaction; return their names. The old
        `exact_location` is withdrawn only for a target with no `location` row, and a `location` withdrawal keeps the
        level and size of the row it withdraws."""
        at = _timestamp(now)
        with _writing(self.state) as con:
            rows = con.execute(
                "SELECT consent, granted, notice_version, level, size FROM sharing_consents WHERE target = ? "
                "ORDER BY id",
                (target,),
            ).fetchall()
            latest = {row["consent"]: row for row in rows}
            names = ["share_data", *([LEGACY_EXACT] if "location" not in latest else []), "location", "public_map"]
            withdrawn = [name for name in names if name in latest and latest[name]["granted"]]
            for name in withdrawn:
                con.execute(
                    "INSERT INTO sharing_consents (target, consent, granted, notice_version, at, user_id, note, "
                    "level, size) VALUES (?, ?, 0, ?, ?, ?, ?, ?, ?)",
                    (
                        target, name, latest[name]["notice_version"], at, user_id, note,
                        latest[name]["level"], latest[name]["size"],
                    ),
                )
        return withdrawn

    def review_needed(self) -> bool:
        with _reading(self.state) as con:
            row = con.execute("SELECT value FROM device WHERE key = ?", (_REVIEW_KEY,)).fetchone()
        return row is not None and row["value"] == "1"

    def set_review_needed(self, needed: bool) -> None:
        with _writing(self.state) as con:
            con.execute(
                "INSERT OR REPLACE INTO device (key, value) VALUES (?, ?)", (_REVIEW_KEY, "1" if needed else "0")
            )
