"""What sharing is in force, and for which target: the one place that reads it.

There are three targets: Traffic Monitor's server ('maintainer'), an operator's own server ('own:<host>'), and sharing
by file ('file'), where nothing is uploaded and each copy carries the location chosen for it. By file is in force while
the upload is off and Share data is granted for it, with or without a host; otherwise the upload's server is the
target, as the upload names it.

Three readers ask: the Sharing page (`router._state`), the Location page's public map (`location.router._map_context`),
and the database download, whose copy carries the choices that were in force when it was made, so a copy can't hold a
choice the page doesn't show. `router._state` still works out the target and the level itself beside this answer, from
the same reads; a change to the rule here must change it there too. `target` is a consent row's key, `own:<host>` for
an operator's server: a reader that names the server says only 'maintainer' or 'own' (download.map_part), and none
logs or audits it.
"""

from typing import NamedTuple

from tm_control.modules.location.config import Upload
from tm_control.modules.sharing import public_map
from tm_control.modules.sharing.consents import FILE, FILE_LEVEL, Consents, Level, normalize_host, target_key


class InForce(NamedTuple):
    target: str | None  # the consent rows' key: 'maintainer', 'own:<host>', or 'file'; None with no host, no by file
    sharing: bool  # Share data is granted for the target, and the upload is on (by file: off)
    level: Level | None  # the location level in force for the target; None reads as the database's size
    map_on: bool  # sharing, and the public map is granted for the target
    notice_version: str | None  # the Share data grant's notice version while sharing, else None


NOTHING = InForce(None, False, None, False, None)


def read(consents: Consents, upload: Upload, maintainer_host: str) -> InForce:
    """What is in force. By file while the upload is off and Share data is granted for it: its level is FILE_LEVEL,
    and the host doesn't matter. Otherwise the upload's server: no host is nothing, and the level is the recorded one
    even while the upload is off, as the pages show it."""
    if not upload.enabled:
        by_file = consents.latest(FILE)
        share = by_file.get("share_data")
        if share is not None and share.granted:
            map_ = by_file.get("public_map")
            return InForce(FILE, True, FILE_LEVEL, map_ is not None and map_.granted, share.notice_version)
    target = target_key(normalize_host(upload.host), maintainer_host)
    if target is None:
        return NOTHING
    latest = consents.latest(target)
    share = latest.get("share_data")
    sharing = upload.enabled and share is not None and share.granted
    return InForce(
        target=target,
        sharing=sharing,
        level=consents.level(target),
        map_on=sharing and public_map.on(consents, target),
        notice_version=share.notice_version if sharing else None,
    )
