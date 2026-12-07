"""What sharing is in force for the server the upload goes to: the one place that reads it.

Three readers ask: the Sharing page (`router._state`), the Location page's public map (`location.router._map_context`),
and the database download, whose copy carries the choices that were in force when it was made. None of them repeats the
rule, so a copy can't hold a choice the page doesn't show. No host leaves this module: `target` is a consent row's key,
and callers that name a server say only 'maintainer' or 'own'.
"""

from typing import NamedTuple

from tm_control.modules.location.config import Upload
from tm_control.modules.sharing import public_map
from tm_control.modules.sharing.consents import Consents, Level, normalize_host, target_key


class InForce(NamedTuple):
    target: str | None  # the consent rows' key: 'maintainer' or 'own:<host>'; None with no host
    sharing: bool  # the upload is on and Share data is granted for the target
    level: Level | None  # the location level in force for the target; None reads as the database's size
    map_on: bool  # sharing, and the public map is granted for the target
    notice_version: str | None  # the Share data grant's notice version while sharing, else None


NOTHING = InForce(None, False, None, False, None)


def read(consents: Consents, upload: Upload, maintainer_host: str) -> InForce:
    """What is in force for the upload's server. No host: nothing. The level is the recorded one even while the upload
    is off, as the pages show it."""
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
