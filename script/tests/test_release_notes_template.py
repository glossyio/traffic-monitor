"""The release-notes template keeps to what the Software update page draws, and the checklist names its files.

Every device that checks shows the notes of the latest release. The page draws text, lists, bold, code, and links
that start https://, and shows an image, an HTML tag, or a table as the text it was typed as, so the template holds
none of those. The test reads files in the repo only (no network).
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEMPLATE = REPO / ".github" / "release-notes-template.md"
CONTRIBUTING = REPO / "CONTRIBUTING.md"

HEADINGS = ["## What's new", "## Before you update", "## Known issues"]
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]*)\)")
OWN_SITES = ("https://docs.trafficmonitor.ai/", "https://github.com/glossyio/traffic-monitor")
DOCS_LATEST = "https://docs.trafficmonitor.ai/latest/"


def text() -> str:
    return TEMPLATE.read_text(encoding="utf-8")


def test_the_template_has_the_three_headings_in_order():
    assert [line for line in text().splitlines() if line.startswith("#")] == HEADINGS


def test_the_template_holds_nothing_the_page_shows_as_typed():
    body = text()
    assert "<" not in body
    assert "![" not in body
    assert not [line for line in body.splitlines() if line.lstrip().startswith("|")]


def test_every_link_in_the_template_is_https_to_the_projects_own_sites():
    addresses = LINK.findall(text())
    assert addresses, "the template links the backup page"
    for address in addresses:
        assert address.startswith(OWN_SITES), address


def test_the_templates_docs_links_are_pages():
    for address in LINK.findall(text()):
        if address.startswith(DOCS_LATEST):
            path = address.removeprefix(DOCS_LATEST).strip("/")
            assert (REPO / "docs" / f"{path}.md").is_file(), address


def test_the_checklist_names_the_template_and_both_version_files():
    words = CONTRIBUTING.read_text(encoding="utf-8")
    assert "## Releasing" in words
    for name in (".github/release-notes-template.md", "vars/main.yml", "script/update.json"):
        assert name in words, name
