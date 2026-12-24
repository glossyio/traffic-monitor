"""The Sharing page's Download card counts a download's wait, and stops when the web proxy stops waiting for the
copy. This holds the card's limit, and the minutes its sentence names, to the proxy's."""

import re

from tmsetup_render import REPO

PROXY = REPO / "container/revproxy/tm/locations/storefiles.conf.j2"
CARD = REPO / "tm-control/ui/src/modules/sharing/DownloadCard.vue"


def test_the_card_counts_for_as_long_as_the_proxy_waits_for_the_copy():
    minutes = int(re.search(r"proxy_read_timeout (\d+)m;", PROXY.read_text()).group(1))
    card = CARD.read_text()
    assert f"const WAIT_LIMIT_S = {minutes} * 60" in card
    assert f"stopped counting after {minutes} minutes" in card
