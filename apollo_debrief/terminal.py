"""Colours on the terminal.

main.py uses this before it has checked the Python version, so it may import only the standard library
and must also run on older versions.
"""

import os

RED = "\033[31m"
RESET = "\033[0m"


def use_color(stream) -> bool:
    """Colours only on a terminal, and not if the NO_COLOR environment variable is set."""
    return stream.isatty() and "NO_COLOR" not in os.environ
