"""The area sizes as the API names them, shared by the Location and Sharing answers.

Kept apart from square.py, which imports only the standard library, and from sharing/download.py, which imports the
Location router (so the router can't import it)."""

from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator

Size = Literal[1, 2, 4, 8, 32]


def _not_a_boolean_or_a_fraction(value):
    """A body's size is a number already. JSON `true` would read as 1 and `8.0` as 8, so neither is a size as
    written: the wrong value is refused, not taken for the nearest one."""
    if isinstance(value, (bool, float)):
        raise ValueError("size is one of the sizes, as a whole number")
    return value


BodySize = Annotated[Size, BeforeValidator(_not_a_boolean_or_a_fraction)]  # Size, from a body


class AreaSize(BaseModel):
    size: Size
    # The diameter of the circle that holds the square of that size (twice its radius_m), in whole metres, at the
    # card's latitude
    across_m: int
