"""Every docs page's front matter is YAML that MkDocs can read.

MkDocs takes a page's front matter from between two `---` lines at the top of the file and reads it as YAML. When that
YAML doesn't parse (a description with a colon in it and no quotes is the usual cause), MkDocs says nothing, and
neither does `mkdocs build --strict`: it prints the lines as page text, so the description becomes a heading above the
page's title and the page gets the site's general description. A description with ` #` in it and no quotes does
parse, and loses everything from the `#` on, which YAML reads as a comment. This reads each page's first lines as
MkDocs 1.6.1 does (`get_data` in `mkdocs/utils/meta.py`) and fails where the build stays quiet. It builds nothing and
uses no network.
"""

import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "docs"

# MkDocs' own two patterns, copied from mkdocs/utils/meta.py of the version the docs build pins
MKDOCS = "1.6.1"
YAML_RE = re.compile(r"^-{3}[ \t]*\n(.*?\n)(?:\.{3}|-{3})[ \t]*\n", re.UNICODE | re.DOTALL)
META_RE = re.compile(r"^[ ]{0,3}(?P<key>[A-Za-z0-9_-]+):\s*(?P<value>.*)")

OPENS = re.compile(r"\s*-{3}[ \t]*\n")  # a `---` line before any text: front matter was meant

NOT_YAML = (
    "the front matter isn't valid YAML, so the docs site prints it as page text. Put the description in double "
    'quotes, as in `description: "Counts: cars and bicycles."`'
)
NOT_FENCED = "the front matter must start on the file's first line and end with a `---` line of its own"
NOT_KEYS = "the front matter must be `key: value` lines"
NOT_TEXT = "the description must be text, and not empty"
CUT_SHORT = (
    "the description has ` #` in it, which YAML reads as the start of a comment, so the docs site drops the rest. "
    "Put the description in double quotes"
)
FIRST_LINE = "the first line reads as `key: value`, which the docs site takes as metadata and leaves off the page"


def pages() -> list[Path]:
    return sorted(DOCS.rglob("*.md"))


def source(page: Path) -> str:
    # as MkDocs opens a page: UTF-8, a byte order mark dropped, every line ending read as \n
    return page.read_text(encoding="utf-8-sig")


def cut_short(front: str) -> bool:
    """Whether a description without quotes has a `#` after it on its line, where YAML's comment took the rest."""
    lines = front.split("\n")
    for key, value in yaml.compose(front, Loader=yaml.SafeLoader).value:
        if key.value == "description" and value.style is None:
            end = value.end_mark
            if lines[end.line][end.column :].lstrip().startswith("#"):
                return True
    return False


def fault(text: str) -> str | None:
    """What the docs site would misread in a page's first lines, in words; None when it reads them as written."""
    match = YAML_RE.match(text)
    if match is None:
        if OPENS.match(text):
            return NOT_FENCED
        if META_RE.match(text.split("\n", 1)[0]):
            return FIRST_LINE
        return None
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return NOT_YAML
    if not isinstance(data, dict):
        return NOT_KEYS
    if "description" in data and not (isinstance(data["description"], str) and data["description"].strip()):
        return NOT_TEXT
    if "description" in data and cut_short(match.group(1)):
        return CUT_SHORT
    return None


def test_the_search_finds_the_pages():
    # a folder name that matches nothing would pass the test below for nothing
    assert len(pages()) >= 40


def test_the_patterns_are_the_pinned_mkdocs():
    # a version bump can change how MkDocs reads a page's first lines, and the copies here wouldn't follow
    pins = (REPO / "docs-site" / "requirements.txt").read_text(encoding="utf-8")
    assert re.findall(r"^mkdocs==(\S+)", pins, re.MULTILINE) == [MKDOCS], (
        "the docs build's MkDocs isn't the version YAML_RE and META_RE were copied from: compare them with "
        "mkdocs/utils/meta.py in the pinned version, then set MKDOCS to it"
    )


def test_every_page_starts_as_the_docs_site_reads_it():
    faults = {str(page.relative_to(REPO)): found for page in pages() if (found := fault(source(page))) is not None}
    assert not faults, "docs pages whose first lines the docs site would misread:\n" + "\n".join(
        f"  {page}: {found}" for page, found in faults.items()
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # read as written
        ('---\ndescription: "The Monitoring dashboard: counts and charts."\n---\n\n# Monitoring\n', None),
        ("---\ndescription: Counts and charts.\n---\n\n# Monitoring\n", None),
        ("---\ndescription: >-\n  Two lines, the second\n  with a colon: here.\n---\n\n# Home\n", None),
        ('---\ndescription: "Ends with three dots."\n...\n\n# Title\n', None),
        ("# Contributing\n\nNote: a page needs no front matter.\n", None),
        ('---\ndescription: "Settings for radar #2."\n---\n\n# Radar\n', None),
        ("---\ndescription: >-\n  Settings for\n  radar #2.\n---\n\n# Radar\n", None),
        ("---\n# shown in search results\ndescription: Settings for the radar.\n---\n\n# Radar\n", None),
        # misread, each without a word from the build
        ("---\ndescription: The Monitoring dashboard: counts and charts.\n---\n\n# Monitoring\n", NOT_YAML),
        ("---\ndescription: No closing line.\n\n# Title\n", NOT_FENCED),
        ("\n---\ndescription: Starts on the second line.\n---\n\n# Title\n", NOT_FENCED),
        ("---\nOnly a sentence.\n---\n\n# Title\n", NOT_KEYS),
        ("---\n\n---\n\n# Title\n", NOT_KEYS),
        ("---\ndescription:\n---\n\n# Title\n", NOT_TEXT),
        ("---\ndescription: 2026\n---\n\n# Title\n", NOT_TEXT),
        ("---\ndescription: Settings for radar #2.\n---\n\n# Radar\n", CUT_SHORT),
        ("---\ndescription: Settings for\n  radar #2 and its port.\n---\n\n# Radar\n", CUT_SHORT),
        ("Note: read this first.\n\n# Title\n", FIRST_LINE),
    ],
)
def test_the_check_tells_a_misread_page_from_a_good_one(text, expected):
    assert fault(text) == expected
