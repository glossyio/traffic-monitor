"""Strip secrets from text that leaves the device, such as the diagnostics download."""

import re
from collections.abc import Iterable

REDACTED = "<redacted>"

# A key that names a secret, then an optional closing quote and `=` or `:`, then the value up to the next whitespace.
# The key may end a longer name (TM_MQTT_BROKER_PASSWORD, NODE_RED_CREDENTIAL_SECRET, TM_NR_TOKEN_KEY) but not run
# on into another word (secrets_dir, tokens). Spaces and tabs only around the separator, so a key at a line's end
# doesn't take the next line's first word.
_KEY_VALUE = re.compile(
    r"(?i)(?:password|passwd|secret|token|setup[ _-]?code)(?:[_-]?key)?(?![A-Za-z0-9_])"
    r"[\"']?[ \t]*[=:][ \t]*(?P<value>\S+)"
)
# The ticket in the name of a database copy (files=tmdb-copy-<ticket>, made by POST /sharing/download; the name
# tmdb-exact-<ticket> was the exact copy's before it): for ten minutes it names the copy's request, which may hold
# exact locations, in Node-RED's memory, and nginx's access log holds it. The name before it stays, so the request can
# still be recognized.
_COPY_TICKET = re.compile(r"tmdb-(?:copy|exact)-(?P<value>[0-9a-f]{32})")
# A stored reference picture's id in an address (/api/v1/pictures/<id>/clean.jpg, .../package, a DELETE): 16 hex
# characters after `pictures/`. nginx's access log holds the request line, as asked, so the hex may be in either letter
# case, and a login redirect's next= holds the slashes percent-encoded (%2F, in either case), or encoded once more
# (%252F). The id opens nothing without an administrator's session; it is hidden because a picture's id, like its place
# and its camera, is nothing a request for help needs. The word `pictures` and what follows the id stay.
_PICTURE_ID = re.compile(r"(?i)pictures(?:/|%2F|%252F)(?P<value>[0-9a-f]{16})(?![0-9a-f])")


def _spans(text: str, values: list[str]) -> list[tuple[int, int]]:
    """Where text holds a secret: every occurrence of each value, the value after each secret-looking key, a database
    copy's ticket, and a stored picture's id."""
    spans = [
        match.span("value") for pattern in (_KEY_VALUE, _COPY_TICKET, _PICTURE_ID) for match in pattern.finditer(text)
    ]
    for value in sorted({value for value in values if value}):
        start = text.find(value)
        while start >= 0:
            spans.append((start, start + len(value)))
            start = text.find(value, start + 1)
    return spans


def redact(text: str, values: list[str]) -> str:
    """text with each secret replaced by REDACTED: every occurrence of each of `values`, the value after every
    secret-looking key (password=, token:, the setup code, ...), whose key and separator stay, and the ticket in the
    file name of a database copy (tmdb-copy-<ticket>), and the id of a stored picture in an
    address (pictures/<id>).

    Every span is found in the original text, then overlapping and touching spans are merged and each merged
    span becomes one REDACTED. So a value that is also a key's word (frigate.env's default password is "password")
    can't hide the secret after that key, and a value with spaces in it is redacted whole even after a key.
    """
    out, end = [], 0
    for start, stop in sorted(_spans(text, values)):
        if out and start <= end:  # overlaps or touches the span before it
            end = max(end, stop)
            continue
        if out:
            out.append(REDACTED)
        out.append(text[end:start])
        end = stop
    if not out:
        return text
    out.append(REDACTED)
    out.append(text[end:])
    return "".join(out)


_WORD_EDGE = "A-Za-z0-9_"
# Where a word may start: not after a letter, digit, or underscore; or directly after a percent escape (%3D), which
# ends in one; or after an escape that was encoded once more (%253D)
_LEFT_EDGE = rf"(?:(?<![{_WORD_EDGE}])|(?<=%[0-9A-Fa-f]{{2}})|(?<=%25[0-9A-Fa-f]{{2}}))"


def redact_words(text: str, words: Iterable[str]) -> str:
    """text with each of `words` replaced by REDACTED where it stands as a whole word: not directly after or before a
    letter, digit, or underscore, so a short word doesn't eat the longer ones that contain it. A percent escape
    directly before a word counts as an edge too, because an escape ends in a letter or a digit, and a login
    redirect's `next=` holds a camera's name after `%3D`. So does an escape that was encoded once more (`%252C`),
    which the redirect holds where the address already had an escape. The words are matched literally, the longest
    first; empty ones are ignored."""
    ordered = sorted({word for word in words if word}, key=len, reverse=True)
    if not ordered:
        return text
    pattern = re.compile(
        rf"{_LEFT_EDGE}(?:{'|'.join(re.escape(word) for word in ordered)})(?![{_WORD_EDGE}])"
    )
    return pattern.sub(REDACTED, text)
