"""Start the program: check the Python version, then hand over to apollo_debrief/cli.py."""

import sys
from pathlib import Path

from apollo_debrief.terminal import RED, RESET, use_color

# The Python version is pinned in .python-version. Checked before the other imports,
# because those may already fail on a different version. Only major.minor is compared.
_VERSION_FILE = Path(__file__).resolve().parent / ".python-version"
_RED, _RESET = (RED, RESET) if use_color(sys.stderr) else ("", "")
try:
    REQUIRED_PYTHON = ".".join(_VERSION_FILE.read_text(encoding="utf-8").strip().split(".")[:2])
except OSError:
    sys.exit(f"{_RED}ERROR: {_VERSION_FILE.name} is missing; it must name the Python version (e.g. 3.13).{_RESET}")
RUNNING_PYTHON = f"{sys.version_info.major}.{sys.version_info.minor}"
if RUNNING_PYTHON != REQUIRED_PYTHON:
    sys.exit(
        f"{_RED}ERROR: this program needs Python {REQUIRED_PYTHON}, "
        f"but it was started with Python {sys.version.split()[0]} ({sys.executable}).\n"
        f"Run it with the project's virtual environment: .venv/bin/python main.py{_RESET}"
    )

from apollo_debrief.cli import main  # noqa: E402 (must come after the version check)

if __name__ == "__main__":
    main()
