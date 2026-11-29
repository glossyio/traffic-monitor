"""Tie the guide to updating from the Software update page (docs/build-your-own-device-diy/update.md) to the page.

The guide tells an administrator what each check before a start means and what to do about it, so it must name every
check the page can show, by the title the device gives it. It sends the cases the page can't handle to the installer's
page, and it is written for someone who has never used SSH, so it gives no shell command.
"""

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
GUIDE = REPO / "docs" / "build-your-own-device-diy" / "update.md"
CHECKS = REPO / "tm-control" / "backend" / "tm_control" / "modules" / "update" / "checks.py"

# A row's title, either way checks.py writes one: Check(title="…") or model_copy(update={"title": "…"})
_TITLE = re.compile(r'\btitle="([^"]+)"|"title": "([^"]+)"')
# A Markdown link to a page, with or without an anchor
_LINK = r"\]\({}(#[^)\s]*)?\)"


def check_titles() -> set[str]:
    """Every title literal in checks.py: the checks the page can list before a start."""
    return {plain or keyed for plain, keyed in _TITLE.findall(CHECKS.read_text(encoding="utf-8"))}


def guide() -> str:
    return GUIDE.read_text(encoding="utf-8")


def test_the_page_has_the_ten_checks_this_guide_was_written_for():
    # A new or renamed check needs its row in the guide's table before this list changes.
    assert check_titles() == {
        "Update source",
        "Plate Recognizer add-on",
        "Update running",
        "Update cut off",
        "Internet",
        "Free storage",
        "Power",
        "Clock",
        "Restart waiting",
        "Installed files changed",
    }


def test_the_guide_names_every_check_the_page_can_show():
    text = guide()
    # Each check has its own row in the table, so deleting a row fails this as well as renaming a check
    missing = sorted(title for title in check_titles() if f"\n| **{title}** |" not in text)
    assert missing == []


def test_the_guide_sends_the_other_cases_to_the_installers_page():
    assert re.search(_LINK.format(re.escape("update-with-the-installer.md")), guide())


@pytest.mark.xfail(strict=True, reason="docs/use/backup.md is written in the next change, which links it here")
def test_the_guide_links_the_page_on_backing_up():
    assert re.search(_LINK.format(re.escape("../use/backup.md")), guide())


def test_the_guide_gives_no_ssh_command():
    text = guide()
    assert not re.search(r"^\s*```\s*(bash|sh|shell|console)\b", text, re.MULTILINE)
    assert "tmsetup.sh" not in text
