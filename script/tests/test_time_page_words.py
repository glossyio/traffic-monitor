"""The Date and time page says, before a press, which clock jump restarts Frigate. The number is the backend's."""

import sys

from tmsetup_render import REPO

sys.path.insert(0, str(REPO / "tm-control" / "backend"))

from tm_control.modules.time.router import FRIGATE_JUMP_SECONDS  # noqa: E402


def test_the_page_names_the_clock_jump_the_backend_restarts_frigate_for():
    page = (REPO / "tm-control/ui/src/modules/time/TimePage.vue").read_text()
    assert f"moves ahead by more than {FRIGATE_JUMP_SECONDS} seconds" in page
