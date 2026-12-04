"""The area sizes as the API names them, shared by the Location and Sharing answers.

Kept apart from square.py, which imports only the standard library, and from sharing/download.py, which imports the
Location router (so the router can't import it)."""

from typing import Literal

from pydantic import BaseModel

Size = Literal[1, 2, 4, 8, 32]


class AreaSize(BaseModel):
    size: Size
    # The diameter of the circle that holds the square of that size (twice its radius_m), in whole metres, at the
    # card's latitude
    across_m: int
