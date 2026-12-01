"""What an update brings, for the offer the page shows: a release's notes as GitHub holds them (stable), or the pull
requests merged since the installed commit (development).

Everything here is text. The addresses are built from "https://github.com/", the repository name the caller checked
(is_repo), and a tag or commit the caller checked; none is copied from an answer.
"""

import re
from typing import Literal

from pydantic import BaseModel

from ...adapters import github
from ...adapters.github import COMMITS_PER_PAGE, GithubError

NOTES_MAX = 20_000  # characters of a release's notes that are kept
TITLE_MAX = 200  # characters of a pull request's title that are kept
CHANGES_MAX = 100  # pull requests listed
PAGES = 3  # pages of COMMITS_PER_PAGE commits asked for

_SITE = "https://github.com/"
_COMMIT = re.compile(r"[0-9a-f]{40}")
_TAG = re.compile(r"v[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}")
# The first line of the merge commit GitHub makes for a pull request: a number of 1 to 9 digits and a branch name
# with no space in it, and nothing after the name on that line.
_MERGE = re.compile(r"Merge pull request #([0-9]{1,9}) from [^\s]+(?:\r?\n|\Z)")


class PullRequest(BaseModel):
    number: int
    title: str
    url: str  # https://github.com/<repo>/pull/<number>


class Notes(BaseModel):
    kind: Literal["release", "changes"]
    text: str  # release: the notes as Markdown, "" when the release has none; changes: ""
    changes: list[PullRequest]  # changes: the merged pull requests, newest first; release: []
    more: bool  # release: the text was cut; changes: older ones aren't listed, or the list couldn't be read
    url: str  # the whole of it on GitHub: .../releases/tag/<tag>, or .../compare/<installed>...<commit>


def release_notes(repo: str, tag: str, body: str) -> Notes:
    """The release's notes as typed (never HTML to the reader), cut to NOTES_MAX characters."""
    if not _TAG.fullmatch(tag):
        raise ValueError("the tag is vX.Y.Z")
    return Notes(
        kind="release", text=body[:NOTES_MAX], changes=[], more=len(body) > NOTES_MAX,
        url=f"{_SITE}{repo}/releases/tag/{tag}",
    )


def _change(repo: str, message: str) -> PullRequest | None:
    found = _MERGE.match(message)
    if found is None:
        return None
    _, blank, rest = message.partition("\n\n")
    title = " ".join(rest.split("\n")[0].split()) if blank else ""
    return PullRequest(
        number=int(found[1]), title=title[:TITLE_MAX].rstrip(), url=f"{_SITE}{repo}/pull/{int(found[1])}",
    )


def changes_since(repo: str, installed_commit: str, commit: str) -> Notes:
    """The pull requests merged into commit's history after installed_commit, newest first. Never raises.

    Reads pages of commits until it meets installed_commit, a short page, CHANGES_MAX changes, or a GithubError,
    and keeps what it has read. more is true unless installed_commit was met.
    """
    if not (_COMMIT.fullmatch(installed_commit or "") and _COMMIT.fullmatch(commit or "")):
        return Notes(kind="changes", text="", changes=[], more=True, url=f"{_SITE}{repo}")
    changes: list[PullRequest] = []
    met = False
    for page in range(1, PAGES + 1):
        try:
            found = github.commits(repo, commit, page)
        except GithubError:
            break
        for item in found:
            if item["sha"] == installed_commit:
                met = True
                break
            change = _change(repo, item["message"])
            if change is not None:
                changes.append(change)
                if len(changes) >= CHANGES_MAX:
                    break
        if met or len(changes) >= CHANGES_MAX or len(found) < COMMITS_PER_PAGE:
            break
    return Notes(
        kind="changes", text="", changes=changes, more=not met,
        url=f"{_SITE}{repo}/compare/{installed_commit}...{commit}",
    )
