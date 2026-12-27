"""The home page guide lists the control app's menu. This holds the list to the menu, so a new page's pull request
fails until the guide names it. Home is the page the guide is about, so it isn't in the list."""

import re

from tmsetup_render import REPO

MODULES = REPO / "tm-control/ui/src/modules"
GUIDE = REPO / "docs/use/home-page.md"


def menu_titles() -> list[str]:
    titles = []
    for index in sorted(MODULES.glob("*/index.ts")):
        nav = re.search(r"nav:\s*\[(.*?)\]\s*,?\s*\n\}", index.read_text(), re.S)
        titles += re.findall(r"title:\s*'([^']+)'", nav.group(1)) if nav else []
    return titles


def test_the_menu_has_the_entries_this_test_expects_to_find():
    assert {"Status", "Software update", "About"} <= set(menu_titles())


def test_the_guide_names_every_entry_of_the_menu():
    guide = GUIDE.read_text()
    missing = [title for title in menu_titles() if title != "Home" and f"**{title}**" not in guide]
    assert missing == []
