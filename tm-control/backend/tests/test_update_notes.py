"""What an update brings: a release's notes as GitHub holds them, or the pull requests merged since the installed
commit. github is replaced by a table of pages; no test reaches GitHub."""

import pytest

from tm_control.adapters.github import COMMITS_PER_PAGE, GithubError
from tm_control.modules.update import notes
from tm_control.modules.update.notes import CHANGES_MAX, NOTES_MAX, TITLE_MAX, changes_since, release_notes

REPO = "glossyio/traffic-monitor"
INSTALLED = "1" * 40
HEAD = "2" * 40


def sha(number: int) -> str:
    return f"{number:040x}"


def merge(number: int, title: str | None = "A change", branch: str = "a/b") -> dict:
    message = f"Merge pull request #{number} from {branch}"
    if title is not None:
        message += f"\n\n{title}"
    return {"sha": sha(10_000 + number), "message": message}


def plain(number: int) -> dict:
    return {"sha": sha(20_000 + number), "message": f"Do a thing {number}"}


def filler(count: int, start: int = 0) -> list[dict]:
    return [plain(start + n) for n in range(count)]


class Pages:
    """GitHub's pages of commits: page number to a list or an exception; a page not listed is empty."""

    def __init__(self, pages):
        self.pages = pages
        self.asked = []

    def commits(self, repo, head, page):
        self.asked.append((repo, head, page))
        value = self.pages.get(page, [])
        if isinstance(value, Exception):
            raise value
        return value


@pytest.fixture
def pages(monkeypatch):
    def install(table):
        fake = Pages(table)
        monkeypatch.setattr(notes, "github", fake)
        return fake

    return install


def test_a_releases_notes_are_kept_as_typed_with_its_address():
    text = "## What's new\r\n- a <b>thing</b>\n\n[link](https://example.com)"
    result = release_notes(REPO, "v0.8.1", text)
    assert (result.kind, result.text, result.changes, result.more) == ("release", text, [], False)
    assert result.url == "https://github.com/glossyio/traffic-monitor/releases/tag/v0.8.1"


def test_a_release_with_no_notes_has_empty_text():
    assert release_notes(REPO, "v0.8.1", "").text == ""


def test_notes_over_twenty_thousand_characters_are_cut_and_say_so():
    assert NOTES_MAX == 20_000
    result = release_notes(REPO, "v0.8.1", "x" * 20_001)
    assert len(result.text) == 20_000 and result.more is True
    assert release_notes(REPO, "v0.8.1", "x" * 20_000).more is False


def test_changes_are_the_pull_request_merges_before_the_installed_commit(pages):
    fake = pages({1: [
        merge(12, "Add a thing"), plain(1), {"sha": sha(5), "message": "Merge branch 'dev' into x"},
        merge(11, "Fix a thing"), {"sha": INSTALLED, "message": "the installed one"}, merge(10, "Old"),
    ]})
    result = changes_since(REPO, INSTALLED, HEAD)
    assert result.kind == "changes" and result.text == "" and result.more is False
    assert [(c.number, c.title) for c in result.changes] == [(12, "Add a thing"), (11, "Fix a thing")]
    assert [c.url for c in result.changes] == [
        "https://github.com/glossyio/traffic-monitor/pull/12", "https://github.com/glossyio/traffic-monitor/pull/11"]
    assert result.url == f"https://github.com/glossyio/traffic-monitor/compare/{INSTALLED}...{HEAD}"
    assert fake.asked == [(REPO, HEAD, 1)]


def test_a_merge_with_no_title_line_is_listed_by_number(pages):
    pages({1: [merge(7, None), merge(8, ""), {"sha": INSTALLED, "message": "x"}]})
    result = changes_since(REPO, INSTALLED, HEAD)
    assert [(c.number, c.title) for c in result.changes] == [(7, ""), (8, "")]


def test_a_title_is_one_line_of_at_most_two_hundred_characters(pages):
    pages({1: [
        merge(3, "Fix\ta\r thing\t\t here\x0b now"), merge(2, "T" * 300),
        merge(1, "First line\nsecond line"), {"sha": INSTALLED, "message": "x"},
    ]})
    result = changes_since(REPO, INSTALLED, HEAD)
    assert [c.title for c in result.changes] == ["Fix a thing here now", "T" * TITLE_MAX, "First line"]
    assert TITLE_MAX == 200


@pytest.mark.parametrize("message", [
    "Merge branch 'dev' into x", "Merge pull request #x from a/b\n\nT", "merge pull request #5 from a/b\n\nT",
    " Merge pull request #5 from a/b\n\nT", "Merge pull request #1234567890 from a/b\n\nT",
    "Merge pull request #5 from a b\n\nT", "Merge pull request #5 from \n\nT", "Merge pull request #5\n\nT",
    "Merge pull request # 5 from a/b\n\nT",
])
def test_other_merges_and_look_alikes_are_not_changes(pages, message):
    pages({1: [{"sha": sha(1), "message": message}, {"sha": INSTALLED, "message": "x"}]})
    assert changes_since(REPO, INSTALLED, HEAD).changes == []


def test_reading_goes_on_to_the_next_page_until_the_installed_commit(pages):
    fake = pages({
        1: filler(COMMITS_PER_PAGE - 1) + [merge(9, "Nine")],
        2: [merge(8, "Eight"), {"sha": INSTALLED, "message": "x"}],
    })
    result = changes_since(REPO, INSTALLED, HEAD)
    assert [c.number for c in result.changes] == [9, 8] and result.more is False
    assert [page for _, _, page in fake.asked] == [1, 2]


def test_reading_stops_after_three_pages_and_says_there_are_more(pages):
    assert notes.PAGES == 3
    fake = pages({page: filler(COMMITS_PER_PAGE, page * 1000) for page in (1, 2, 3, 4)})
    result = changes_since(REPO, INSTALLED, HEAD)
    assert result.more is True and result.changes == []
    assert [page for _, _, page in fake.asked] == [1, 2, 3]


def test_a_short_page_without_the_installed_commit_says_there_are_more(pages):
    fake = pages({1: [merge(4, "Four")] + filler(5), 2: [merge(3, "Three")]})
    result = changes_since(REPO, INSTALLED, HEAD)
    assert [c.number for c in result.changes] == [4] and result.more is True
    assert [page for _, _, page in fake.asked] == [1]


def test_a_hundred_changes_are_listed_at_most(pages):
    assert CHANGES_MAX == 100
    fake = pages({1: [merge(n) for n in range(300, 200, -1)], 2: [merge(n) for n in range(200, 100, -1)]})
    result = changes_since(REPO, INSTALLED, HEAD)
    assert len(result.changes) == 100 and result.more is True
    assert [page for _, _, page in fake.asked] == [1]
    fake = pages({1: [merge(n) for n in range(300, 250, -1)] + filler(50), 2: [merge(n) for n in range(250, 100, -1)]})
    result = changes_since(REPO, INSTALLED, HEAD)
    assert len(result.changes) == 100 and result.more is True
    assert [page for _, _, page in fake.asked] == [1, 2]


def test_a_failed_page_keeps_what_was_read_and_says_there_are_more(pages):
    pages({1: [merge(6, "Six")] + filler(COMMITS_PER_PAGE - 1), 2: GithubError("offline")})
    result = changes_since(REPO, INSTALLED, HEAD)
    assert [c.number for c in result.changes] == [6] and result.more is True


def test_a_first_page_that_fails_gives_an_empty_list_and_the_address(pages):
    pages({1: GithubError("rate_limited", 30)})
    result = changes_since(REPO, INSTALLED, HEAD)
    assert result.kind == "changes" and result.changes == [] and result.more is True
    assert result.url == f"https://github.com/glossyio/traffic-monitor/compare/{INSTALLED}...{HEAD}"


@pytest.mark.parametrize("installed", ["unknown", "", "1" * 39, "G" * 40])
def test_an_installed_commit_that_is_not_an_id_asks_for_nothing(pages, installed):
    fake = pages({1: [merge(1)]})
    result = changes_since(REPO, installed, HEAD)
    assert result.changes == [] and result.more is True
    assert result.url == "https://github.com/glossyio/traffic-monitor"
    assert fake.asked == []
