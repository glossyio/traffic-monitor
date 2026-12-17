"""Every docs address the device links to is a page of the docs, and in the nav.

The control app and the revproxy's pages link the docs under /latest/, and every released version keeps those links
for as long as a device runs it. A page that is renamed or left out of the nav would break them without a build
failing, so this reads the repo's files (no network) and holds each address to a real page.
"""

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

SOURCES = ("tm-control/ui/src", "tm-control/backend/tm_control", "container/revproxy")
# The operator agreement prints its address with no https://, so the scheme is optional.
ADDRESS = re.compile(r"(?:https://)?docs\.trafficmonitor\.ai/latest/([a-z0-9/-]+?)/?(?=[\"'`)\s#]|$)")

# The two addresses of the Software update page: a released control app links them under /latest/.
SOFTWARE_UPDATE_PAGES = {
    "build-your-own-device-diy/update-with-the-installer",
    "use/backup",
}


def linked_pages() -> dict[str, list[str]]:
    """Docs path (no .md) -> the files that link it, from the files git lists under SOURCES."""
    files = subprocess.run(
        ["git", "ls-files", "-z", "--", *SOURCES],
        cwd=REPO,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split("\0")
    found: dict[str, list[str]] = {}
    for name in filter(None, files):
        try:
            text = (REPO / name).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # a picture or a font holds no address
        for match in ADDRESS.finditer(text):
            found.setdefault(match.group(1), []).append(name)
    return found


def test_the_search_finds_addresses():
    # a regex that matches nothing would pass the tests below for nothing
    assert len(linked_pages()) >= 2


def test_the_search_reads_the_operator_agreement():
    agreement = "tm-control/backend/tm_control/modules/setup/EULA.md"
    assert agreement in linked_pages().get("deployment-and-mounting-guide", [])


def test_every_docs_address_the_device_links_is_a_page():
    missing = {path: files for path, files in linked_pages().items() if not (REPO / "docs" / f"{path}.md").is_file()}
    assert not missing, f"docs addresses with no page under docs/: {missing}"


def test_every_such_page_is_in_the_nav():
    nav = (REPO / "mkdocs.yml").read_text(encoding="utf-8")
    missing = {path: files for path, files in linked_pages().items() if f"{path}.md" not in nav}
    assert not missing, f"docs pages the device links that mkdocs.yml's nav doesn't list: {missing}"


def test_the_two_addresses_of_the_software_update_page():
    assert SOFTWARE_UPDATE_PAGES <= set(linked_pages())
