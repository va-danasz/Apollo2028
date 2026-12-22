"""Rounding for the numbers shown to people."""

import math


def round_half_up(x: float) -> int:
    """Ordinary rounding (2.5 -> 3). Python's round() would round 2.5 to 2."""
    return math.floor(x + 0.5)
