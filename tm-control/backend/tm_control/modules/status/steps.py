"""The setup steps in order, and the page that controls each check.

`STEPS` is the one table of the setup steps; the report lists them and lets only a required step's check read `todo`.
`PAGES` and `NO_PAGE` are the other table: every check id has a row in one of them (a test holds that against the real
checks). A key that ends in a dot is a prefix; an exact id wins over a prefix, and the longest prefix wins.
"""

from tm_control.core.checks import Page, Step

STEPS: tuple[Step, ...] = (
    Step(check="time.plausible", title="Clock"),
    Step(check="config.deployment", title="Location"),
    Step(check="config.mounting", title="Mounting"),
    Step(check="config.detection", title="Detection"),
    Step(check="config.zones", title="Zones"),
    Step(check="apps.first_count", title="First count"),
    Step(check="network.wifi", title="Wi-Fi", optional=True),
    Step(check="config.sharing", title="Sharing", optional=True),
)

_DATE_AND_TIME = Page(text="Date and time", href="/time")
_LOCATION = Page(text="Location", href="/location")
_MOUNTING = Page(text="Mounting", href="/location/mounting")
_CAMERAS = Page(text="Cameras", href="/cameras")
_DETECTION = Page(text="Detection", href="/detection")
_SHARING = Page(text="Sharing", href="/sharing")
_NETWORK = Page(text="Network", href="/network")
_RADARS = Page(text="Device", href="/device#radar-settings")
_DEVICE = Page(text="Device", href="/device")
_UPDATE = Page(text="Software update", href="/update")
_DASHBOARD = Page(text="Dashboard", href="/dashboard/", external=True)

PAGES: dict[str, Page] = {
    "time.plausible": _DATE_AND_TIME,
    "config.deployment": _LOCATION,
    "apps.reference_pictures": _LOCATION,
    "config.mounting": _MOUNTING,
    "config.detection": _CAMERAS,
    "config.cameras": _CAMERAS,
    "config.zones": _CAMERAS,
    "config.zone_names": _CAMERAS,
    "config.radars": _CAMERAS,
    "apps.frigate.cameras": _CAMERAS,
    "config.setup_names": _DETECTION,
    "config.frigate_plus": _DETECTION,
    "hardware.detector.": _DETECTION,
    "config.sharing": _SHARING,
    "config.thingsboard": _SHARING,
    "apps.sharing_server": _SHARING,
    "network.hotspot": _NETWORK,
    "network.wifi": _NETWORK,
    "network.internet": _NETWORK,
    "hardware.radar.": _RADARS,
    "device.": _DEVICE,
    "update.run": _UPDATE,
    "apps.first_count": _DASHBOARD,
}

NO_PAGE: frozenset[str] = frozenset(
    {
        "services.",
        "apps.frigate.reachable",
        "apps.nodered.reachable",
        "apps.nodered.config",
        "apps.nodered.schema",
        "apps.go2rtc.streams",
        "apps.broker.login",
        "apps.setup_history",
        "hardware.hevc.",
        "network.wifi_country",
    }
)


def _key_for(check_id: str, keys) -> str | None:
    """The table key for an id: the id itself, else the longest key that ends in a dot and starts the id."""
    if check_id in keys:
        return check_id
    prefixes = [key for key in keys if key.endswith(".") and check_id.startswith(key)]
    return max(prefixes, key=len) if prefixes else None


def page_for(check_id: str) -> Page | None:
    """The page that controls the check, or None when it has none (or isn't in a table)."""
    key = _key_for(check_id, PAGES.keys() | NO_PAGE)
    return PAGES.get(key) if key is not None else None


def known(check_id: str) -> bool:
    """Whether the check has a row in the page table or is in the no-page list."""
    return _key_for(check_id, PAGES.keys() | NO_PAGE) is not None
