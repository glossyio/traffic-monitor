"""The square: an exact point and a size, turned into an area (a centre and a radius) that holds the point.

This module imports only the standard library, so it can be copied as one file. The fixed cases that pin the rule
are in tests/fixtures/square_cases.json.

A size counts units of 0.00125 degrees, one of SIZES. Each coordinate is worked on its own, as its magnitude in whole
millionths of a degree, and the result takes the coordinate's sign:

- `n` is the coordinate as stored to five places: that value times 100,000, rounded to a whole number, times 10.
- `h` is the magnitude in hundredths the way the database stores it: the binary number rounded to two places, halves
  away from zero, as SQLite's ROUND and coordinates.round_half_away do. The size-8 square is the square the stored row
  names, so it is centred on `h` and runs 5,000 millionths either side of that.
- Sizes 1, 2 and 4 cut the size-8 square into 8 // size pieces of 1,250 * size millionths each, and take the piece that
  holds `n` (the last one, when `n` is past the square's far edge). Size 32 is a square of 40,000 millionths whose edges
  are on the size-8 squares' edges.
- A latitude centre past 90 degrees is 90. A longitude centre past 180 wraps to the other side. A zero centre is 0.0.

The radius is that of the circle round the square's corners, in whole metres rounded up, at the centre's latitude.
"""

import math
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

SIZES = (1, 2, 4, 8, 32)

_UNIT = 1250  # millionths of a degree in one size
_PER_DEGREE = 1_000_000
_METRES_PER_DEGREE = 111_320
_FIELDS = {"lat": 90, "lon": 180}


class Area(NamedTuple):
    lat: float
    lon: float
    radius_m: int


def _check(lat, lon, size) -> None:
    """Raise ValueError, naming the field and never the value, for what isn't a size or a coordinate in range."""
    if type(size) is not int or size not in SIZES:
        raise ValueError("size must be one of the area sizes")
    for field, value in (("lat", lat), ("lon", lon)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{field} must be a number")
        if not math.isfinite(value) or abs(value) > _FIELDS[field]:
            raise ValueError(f"{field} must be a finite number in range")


def _centre(value: float, size: int) -> int:
    """The centre, in signed millionths of a degree, of the square of `size` that holds the coordinate."""
    magnitude = abs(float(value))
    five = Decimal(magnitude).quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP)
    n = int(five * 100_000) * 10
    h = int(Decimal(magnitude).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) * 100)
    if size == 8:
        centre = h * 10_000
    elif size == 32:
        centre = (h * 10_000 + 5_000) // 40_000 * 40_000 + 15_000
    else:
        start8 = h * 10_000 - 5_000
        width = _UNIT * size
        piece = max(min((n - start8) // width, 8 // size - 1), 0)
        centre = start8 + piece * width + width // 2
    return -centre if value < 0 else centre


def area(lat: float, lon: float, size: int) -> Area:
    """The area of `size` that holds the point. Raises ValueError for a size not in SIZES or a coordinate that is
    not a finite number in range; the message names `size`, `lat` or `lon` and never a value."""
    _check(lat, lon, size)
    lat_m = max(-90 * _PER_DEGREE, min(90 * _PER_DEGREE, _centre(lat, size)))
    lon_m = _centre(lon, size)
    if lon_m > 180 * _PER_DEGREE:
        lon_m -= 360 * _PER_DEGREE
    elif lon_m < -180 * _PER_DEGREE:
        lon_m += 360 * _PER_DEGREE
    centre_lat = lat_m / _PER_DEGREE + 0.0
    side = _UNIT * size / _PER_DEGREE * _METRES_PER_DEGREE
    radius = math.ceil(math.sqrt(side**2 + (side * math.cos(math.radians(centre_lat))) ** 2) / 2)
    return Area(centre_lat, lon_m / _PER_DEGREE + 0.0, radius)


def across_m(lat: float, size: int) -> int:
    """How wide the square of `size` that holds this latitude is, in whole metres: twice its radius."""
    return 2 * area(lat, 0.0, size).radius_m
