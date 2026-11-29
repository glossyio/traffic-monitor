"""The square: an exact point and a size to an area. The fixed cases are tests/fixtures/square_cases.json.

Only the example coordinates allowed in this repo's tests appear here.
"""

import ast
import json
import math
import random
from pathlib import Path

import pytest

from tm_control.modules.location import coordinates, square

CASES = json.loads((Path(__file__).parent / "fixtures" / "square_cases.json").read_text())
EARTH_RADIUS_M = 6_371_008.8


def _values():
    """Longitudes the database could store: every 0.01 degree boundary and the middle of each, then random ones."""
    values = [k / 100000 for k in range(500, 17_999_501, 1000)]
    rng = random.Random(7)
    values += [round(rng.uniform(-179.9, 179.9), 5) for _ in range(20_000)]
    return values


def _millionths(degrees: float) -> int:
    return round(degrees * 1_000_000)


def _metres_between(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['lat']},{c['lon']}@{c['size']}")
def test_the_fixed_cases(case):
    got = square.area(case["lat"], case["lon"], case["size"])
    assert got == (case["centre_lat"], case["centre_lon"], case["radius_m"])


def test_a_zero_centre_is_never_negative_zero():
    got = square.area(-0.00499, -0.00499, 8)
    assert (math.copysign(1, got.lat), math.copysign(1, got.lon)) == (1.0, 1.0)


def test_size_8_is_the_square_the_database_stores():
    for value in _values():
        assert square.area(0.0, value, 8).lon == coordinates.round_half_away(value, 2), value


def test_sizes_nest():
    chain = (1, 2, 4, 8, 32)
    for value in _values():
        mine = _millionths(value)
        edges = {}
        for size in chain:
            centre = _millionths(square.area(0.0, value, size).lon)
            centre += 360_000_000 * round((mine - centre) / 360_000_000)  # a centre past 180 degrees wraps; undo it
            half = 625 * size
            edges[size] = (centre - half, centre + half)
        assert edges[1][0] <= mine <= edges[1][1], value
        for inner, outer in zip(chain, chain[1:]):
            assert edges[outer][0] <= edges[inner][0] and edges[inner][1] <= edges[outer][1], (value, inner)


def test_the_squares_mirror_at_zero():
    for case in CASES:
        if abs(case["lon"]) == 180.0 or 0.0 in (case["lat"], case["lon"]):
            continue  # a wrapped centre isn't a mirror, and zero has no sign to swap
        flipped = square.area(-case["lat"], -case["lon"], case["size"])
        assert flipped == (-case["centre_lat"] + 0.0, -case["centre_lon"] + 0.0, case["radius_m"])


@pytest.mark.parametrize("size", square.SIZES)
def test_the_circle_holds_the_point(size):
    rng = random.Random(7)
    for _ in range(5000):
        lat = round(rng.uniform(-85, 85), 5)
        lon = round(rng.uniform(-180, 180), 5)
        got = square.area(lat, lon, size)
        assert _metres_between(got.lat, got.lon, lat, lon) <= got.radius_m, (lat, lon)


def test_across_m():
    assert [square.across_m(45.52252, size) for size in square.SIZES] == [170, 340, 680, 1360, 5438]


@pytest.mark.parametrize(
    ("args", "field"),
    [
        ((45.52252, -122.6912, 0), "size"),
        ((45.52252, -122.6912, 3), "size"),
        ((45.52252, -122.6912, "8"), "size"),
        ((45.52252, -122.6912, True), "size"),
        ((90.00001, -122.6912, 8), "lat"),
        ((math.nan, -122.6912, 8), "lat"),
        ((None, -122.6912, 8), "lat"),
        (("45", -122.6912, 8), "lat"),
        ((45.52252, 180.00001, 8), "lon"),
        ((45.52252, math.inf, 8), "lon"),
        ((45.52252, None, 8), "lon"),
        ((45.52252, "-122", 8), "lon"),
        ((True, -122.6912, 8), "lat"),
        ((-math.inf, -122.6912, 8), "lat"),
    ],
)
def test_refuses(args, field):
    with pytest.raises(ValueError) as caught:
        square.area(*args)
    assert field in str(caught.value)
    assert not any(ch.isdigit() for ch in str(caught.value))


def test_across_m_refuses_what_area_refuses():
    for args in ((45.52252, 3), (math.nan, 8), (91.0, 8)):
        with pytest.raises(ValueError):
            square.across_m(*args)


def test_the_module_stands_alone():
    tree = ast.parse(Path(square.__file__).read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported <= {"math", "decimal", "typing"}
