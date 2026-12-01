"""The control app's example picture of the zones at an intersection is the docs' picture.

The Cameras page shows `intersection-zones.svg` beside the page, and the setup guide shows `intersection-zones.svg`
in the docs. Two copies could drift apart, and a page that explains one picture while the other changed would
mislead, so one test holds the two files byte for byte the same. A change to the picture goes into both.
"""

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

DOCS = REPO / "docs/assets/images/intersection-zones.svg"
APP = REPO / "tm-control/ui/src/modules/cameras/intersection-zones.svg"


def test_the_docs_and_the_app_share_one_picture():
    assert DOCS.is_file(), "the docs' picture is missing"
    assert APP.is_file(), "the control app's copy is missing"
    assert APP.read_bytes() == DOCS.read_bytes(), (
        "the app's copy of the picture differs from the docs'; "
        "copy docs/assets/images/intersection-zones.svg over tm-control/ui/src/modules/cameras/intersection-zones.svg"
    )
