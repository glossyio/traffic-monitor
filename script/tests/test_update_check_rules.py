"""The control app's Software update page repeats two of tm-update's rules, because the page must not import the
installer's code: how much space an update needs, and which file says a restart is waiting. This test ties them."""

import sys

import pytest
from tmsetup_render import REPO

sys.path.insert(0, str(REPO / "script"))
sys.path.insert(0, str(REPO / "tm-control" / "backend"))

from tm_control.modules.update import checks  # noqa: E402
from tm_update import installed  # noqa: E402
from tm_update.paths import Paths  # noqa: E402


@pytest.mark.parametrize("db", [0, 1, 4, 5, 999_999_999, 2_500_000_000, 3 * 2**30])
def test_the_pages_space_sum_is_tm_updates(db):
    assert checks.space_needed(db) == installed.space_needed(db)


def test_the_pages_space_base_is_tm_updates():
    assert checks.SPACE_BASE == installed._BASE


def test_the_pages_restart_flag_is_tm_updates():
    assert checks.REBOOT_REQUIRED == Paths().reboot_required
