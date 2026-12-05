import json
from pathlib import Path


class ExportError(Exception):
    """The export file cannot be read as a session export."""


def load_export(path: Path) -> dict:
    """Read a session export JSON file and return the raw dict. Raises ExportError if that is not possible."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except OSError as e:
        raise ExportError(f"cannot open the file ({e.strerror})") from e
    except UnicodeDecodeError as e:
        raise ExportError("the file is not UTF-8 text") from e
    except json.JSONDecodeError as e:
        raise ExportError(f"the file is not valid JSON (line {e.lineno}, column {e.colno}: {e.msg})") from e
    if not isinstance(raw, dict):
        raise ExportError(f"expected a JSON object at the top level, found {type(raw).__name__}")
    return raw
