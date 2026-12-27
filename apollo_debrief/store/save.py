"""Store step: save the report, and next to it a file about how it was made and where each line comes from."""

import json

from pathlib import Path

from apollo_debrief.models import LineRecord, ReportMetadata


def free_base_path(folder: Path, name: str) -> Path:
    """folder/name without extension, or name_2, name_3... if a report or metadata file already has that name."""
    base, n = folder / name, 1
    while any(_with_extension(base, ext).exists() for ext in ("md", "json")):
        n += 1
        base = folder / f"{name}_{n}"
    return base


def _with_extension(base: Path, extension: str) -> Path:
    """Not Path.with_suffix: an export name may contain dots, which that would cut off."""
    return base.with_name(f"{base.name}.{extension}")


def save_report(markdown: str, metadata: ReportMetadata, lines: list[LineRecord], folder: Path) -> Path:
    """Write <export name>_<date>_<time>.md and .json into folder (created if needed); returns the .md path.

    The .json has the metadata, and the lines under "lines". Never overwrites a file. Raises OSError if the files cannot be written.
    """
    folder.mkdir(parents=True, exist_ok=True)
    base = free_base_path(folder, f"{Path(metadata.export_file).stem}_{metadata.created_at:%Y-%m-%d_%H%M%S}")
    report_path = _with_extension(base, "md")
    details = {**metadata.model_dump(mode="json"), "lines": [line.model_dump(mode="json") for line in lines]}
    for path, text in ((report_path, markdown),
                       (_with_extension(base, "json"), json.dumps(details, indent=2, ensure_ascii=False) + "\n")):
        with open(path, "x", encoding="utf-8") as f:  # "x": fails if the file exists
            f.write(text)
    return report_path
