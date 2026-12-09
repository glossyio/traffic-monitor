"""Keep config.yml's sharing: block equal to the record in state.sqlite and to the place the file names.

Node-RED reads the block, never state.sqlite, so the block is how a recorded choice reaches the upload; a hand edit of
it never grants anything. The record is the share_data and public_map consents and the location level (Consents.level:
none, an approximate size, or exact; none in force reads as the database's own size). The block's area is worked out
from the file's own deployment place with the square, only while sharing data is granted and the level is approximate.
Each run, for the target the upload goes to (the thingsboard: block's host):

1. The upload is off: every choice granted for the target (the level too) is withdrawn, and a review the Status page
   asks for is cleared, since nothing is shared.
2. The upload is on and sharing data isn't granted for the target (a unit upgraded with the upload on, or one turned
   on by hand): it is recorded as granted before consent was recorded (pre-consent, no user), and an admin is asked to
   review it. Nothing else is granted, so no level is in force and the block says the database's size.
3. Every choice granted for any other target is withdrawn, the level too: the server changed in the file (whether or
   not the block changed with it), and choices are kept for one target at a time, so switching back never revives old
   ones. With no host in the upload, that is every target. By file, while it is in force, is not another target (see
   below). Then every place's public map display is cleared when it was chosen for another target than the one in
   force (in_force.read), or no row says whose it is (public_map.forget_other), whatever the upload's state: a host
   edited while the upload was off has no choice left to withdraw, and its displays go all the same. A place's display
   is never otherwise changed here.
4. A file with no block (one replaced by tmsetup.sh -f, or a block deleted by hand) means the database's size and
   nothing beside it: a save writes the block before its rows, so a grant of the public map, of a level finer than the
   database's, or of an old exact_location row next to no block is withdrawn, never restored. A coarser level stays.
   Then the block is written to what the record asks for (wanted_block) when the file has one that means something
   else, or has none while the upload is on (an upgraded unit gets one at its first run); then Node-RED is told. With
   the upload off, or no host in it, a missing block stays missing. The block's public_places is the places the
   record chooses to show (public_map.entries, held to the level the block is written with) while the upload is on
   and share data and the public map are granted; in every other case it is empty, and the stored displays stay.

Sharing by file (the target 'file') lives only in state.sqlite: its share_data and public_map rows and the places'
displays chosen for it. It is in force while the upload is off and its Share data is granted (in_force.read), and the
block never shows it: with the upload off the block says nothing is shared, whatever by file grants, and a missing
block stays missing, so tmsetup.sh -f doesn't end it. While it is in force, rules 1 to 4 still read the upload's host
and leave its rows and displays alone. The file ends it in one way, the upload turned on: by file is then another
target, so rule 3 withdraws its choices (with UPLOAD_ON_NOTE) and clears its displays. A hand edit never grants it:
nothing here records a grant from the block, and a block that names it reads as no target.

`apply` is the last step on its own: it makes a NodeRedConfig's block equal to what the record and that config's own
upload and place ask for, and records and saves nothing. The Location routes call it before they save a deploy or a
location correction, so the area that goes with a new place is written in the same save. Their `surveys` are the
places as their own save will leave them (the new place in use, a corrected point), which the list is made from
before the store has changed; without it the list reads the store.

Runs from reconcile.ensure and reconcile.for_status_report, under app_state.reconcile_lock. Nothing here logs a host,
a coordinate, an area, a notice version, or a note: only counts and exception class names.
"""

import logging
from collections.abc import Sequence

from tm_control.modules.location import square
from tm_control.modules.location.config import (
    ConfigError, Deployment, NodeRedConfig, PlaceArea, PublicPlace, SharingBlock,
)
from tm_control.modules.location.places import Places, Survey
from tm_control.modules.sharing import in_force
from tm_control.modules.sharing import public_map as shown
from tm_control.modules.sharing.consents import (
    DATABASE_LEVEL, FILE, LEGACY_EXACT, MAINTAINER, PRE_CONSENT, Consent, Consents, Level, exactness, normalize_host,
    target_key,
)

log = logging.getLogger(__name__)

OFF_NOTE = "the upload was off in config.yml"
FOUND_NOTE = "the upload was on in config.yml with no choice recorded on the Sharing page"
CHANGED_NOTE = "the server changed in config.yml"
NO_BLOCK_NOTE = "config.yml had no sharing block"
UPLOAD_ON_NOTE = "the upload was turned on in config.yml"


def wanted_block(
    target: str | None,
    host: str | None,
    share_data: Consent | None,
    level: Level | None,
    place: Deployment,
    public_map: bool,
    places: dict[str, PublicPlace] | None = None,
) -> SharingBlock:
    """The sharing: block for these choices. target is the target key ('maintainer', 'own:<host>', or None), host the
    upload's; share_data the latest share_data row for the target (None when there is none), whose notice version the
    block carries while it is granted; level the location level in force (None is the database's size); place the
    file's deployment, whose point the area is worked out from. public_places is `places` while sharing data is
    granted and public_map is true, else empty."""
    kind = None if target is None else ("maintainer" if target == MAINTAINER else "own")
    sharing = share_data is not None and share_data.granted
    level = DATABASE_LEVEL if level is None else level
    rounded_rows = level.location == "exact" or (level.location == "approximate" and level.size != 32)
    area = _area(place, level.size) if sharing and level.location == "approximate" else None
    return SharingBlock(
        target=kind,
        host=normalize_host(host),
        location=level.location,
        rounded_rows=rounded_rows,
        approximate_location=area,
        public_map=public_map,
        public_places=dict(places or {}) if sharing and public_map else {},
        notice_version=share_data.notice_version if sharing else None,
    )


def _area(place: Deployment, size: int) -> PlaceArea | None:
    """The area of `size` that holds the place in use, or None without a survey id and a point."""
    if place.survey_id is None or place.coordinates_invalid or place.lat is None or place.lon is None:
        return None
    try:
        found = square.area(place.lat, place.lon, size)
    except ValueError:  # a point the square can't take: no area, as for no point
        return None
    return PlaceArea(survey_id=place.survey_id, lat=found.lat, lon=found.lon, radius_m=found.radius_m)


def apply(app_state, config: NodeRedConfig, surveys: Sequence[Survey] | None = None) -> bool:
    """Set `config`'s sharing: block to what the record and `config`'s own upload and place ask for, when the file has
    a block that means something else, or none while the upload is on and has a host. Records nothing and saves
    nothing; True when it changed `config`. The caller holds app_state.reconcile_lock. `surveys` are the places the
    list is made from: a caller whose own save changes them passes them as that save will leave them, and None reads
    the store."""
    consents = Consents(app_state.state)
    upload = config.upload()
    host = normalize_host(upload.host)
    target = target_key(host, app_state.manifest.sharing.maintainer_host)
    current = config.sharing_block()
    if current is None and (target is None or not upload.enabled):
        return False  # a missing block stays missing
    if target is None or not upload.enabled:
        # Nothing is shared: whatever the record still grants (a hand edit not yet followed by run) goes no further
        # than the database's size, with no area, no notice and no map.
        wanted = wanted_block(target, host, None, None, config.deployment(), False)
    else:
        latest = consents.latest(target)
        level = consents.level(target)
        places: dict[str, PublicPlace] = {}
        if shown.on(consents, target):
            if surveys is None:
                surveys = Places(app_state.state).list()
            places = shown.entries(surveys, level, target).places
        wanted = wanted_block(
            target, host, latest.get("share_data"), level, config.deployment(),
            _granted(latest.get("public_map")), places,
        )
    if current == wanted:
        return False
    config.set_sharing(wanted)
    return True


def run(app_state) -> bool:
    """Follow config.yml (see the module's docstring); True when it wrote the file. The caller holds
    app_state.reconcile_lock. A file that can't be read is left alone (False); a ConfigError from saving it (changed
    since it was read, or not writable) is raised."""
    try:
        config = NodeRedConfig(app_state.config_path)
    except ConfigError:
        return False
    consents = Consents(app_state.state)
    maintainer_host = app_state.manifest.sharing.maintainer_host
    upload = config.upload()
    host = normalize_host(upload.host)
    target = target_key(host, maintainer_host)
    current = config.sharing_block()
    found = in_force.read(consents, upload, maintainer_host)  # before any row below is written

    if not upload.enabled:
        if target is not None:
            withdrawn = consents.withdraw_all(target, None, OFF_NOTE)
            if withdrawn:
                log.info("sharing: %d choices withdrawn, as the upload is off", len(withdrawn))
        if consents.review_needed():
            consents.set_review_needed(False)
            log.info("sharing: the review was cleared, as the upload is off")
    elif target is not None and not consents.granted(target, "share_data"):
        consents.record(target, "share_data", True, PRE_CONSENT, None, note=FOUND_NOTE)
        consents.set_review_needed(True)
        log.info("sharing: an upload found on was recorded for review")
    changed = ended = 0
    for other in consents.targets():
        # the current target's rows were handled above, so no row is withdrawn twice; by file in force is kept
        if other in (target, found.target):
            continue
        if other == FILE:
            ended += len(consents.withdraw_all(other, None, UPLOAD_ON_NOTE))
        else:
            changed += len(consents.withdraw_all(other, None, CHANGED_NOTE))
    if changed:
        log.info("sharing: %d choices withdrawn, as the server changed", changed)
    if ended:
        log.info("sharing: %d choices withdrawn, as sharing by file ended", ended)
    cleared = shown.forget_other(app_state.state, found.target)
    if cleared:
        log.info("sharing: %d places' map choices cleared, as the server changed", cleared)

    if current is None and target is not None:
        # Rule 4: nothing is restored into a missing block
        latest = consents.latest(target)
        withdrawn = 0
        location = latest.get("location")
        if location is not None and location.granted and exactness(
            Level(location.level, location.size)
        ) > exactness(DATABASE_LEVEL):
            consents.record(
                target, "location", False, location.notice_version, None, note=NO_BLOCK_NOTE,
                level=Level(location.level, location.size),
            )
            withdrawn += 1
        old = latest.get(LEGACY_EXACT)
        if location is None and _granted(old):
            consents.record(target, LEGACY_EXACT, False, old.notice_version, None, note=NO_BLOCK_NOTE)
            withdrawn += 1
        map_row = latest.get("public_map")
        if _granted(map_row):
            consents.record(target, "public_map", False, map_row.notice_version, None, note=NO_BLOCK_NOTE)
            withdrawn += 1
        if withdrawn:
            log.info("sharing: %d choices withdrawn, as the block was missing", withdrawn)
    if not apply(app_state, config):
        return False
    if not config.save():
        return False
    app_state.nodered.after_config_write()
    log.info("sharing: the sharing block was written")
    return True


def _granted(consent: Consent | None) -> bool:
    return consent is not None and consent.granted
