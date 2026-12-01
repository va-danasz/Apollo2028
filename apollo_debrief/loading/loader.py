import json
from pathlib import Path


def load_export(path: Path) -> dict:
    """Read a session export JSON file and return the raw dict."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)
