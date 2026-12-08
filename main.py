import argparse
import logging
import sys
from pathlib import Path

# The Python version is pinned in .python-version. Checked before the other imports,
# because those may already fail on a different version.
REQUIRED_PYTHON = (Path(__file__).resolve().parent / ".python-version").read_text(encoding="utf-8").strip()
RUNNING_PYTHON = f"{sys.version_info.major}.{sys.version_info.minor}"
if RUNNING_PYTHON != REQUIRED_PYTHON:
    sys.exit(
        f"ERROR: this program needs Python {REQUIRED_PYTHON}, "
        f"but it was started with Python {sys.version.split()[0]} ({sys.executable}).\n"
        f"Run it with the project's virtual environment: .venv/bin/python main.py"
    )

from pydantic import ValidationError  # noqa: E402 (must come after the version check)

from apollo_debrief.features.compute import compute_features  # noqa: E402
from apollo_debrief.loading.adapter import extract_session  # noqa: E402
from apollo_debrief.loading.loader import ExportError, load_export  # noqa: E402
from apollo_debrief.render import (  # noqa: E402
    render_categories,
    render_features,
    render_session,
    render_team,
    render_warnings,
)
from apollo_debrief.settings import ROOT, load_action_catalog, load_config, load_schema_map  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a debrief of the teams' actions from a session export.")
    parser.add_argument(
        "export",
        nargs="?",
        type=Path,
        help="Path to the session export JSON, relative to the current directory. "
             "Defaults to 'fallback_export_path' in config/config.yaml.",
    )
    parser.add_argument(
        "-w", "--warnings",
        action="store_true",
        help="List every data warning, one per line (by default only their count is shown).",
    )
    parser.add_argument(
        "-s", "--session",
        action="store_true",
        help="Also show the session metadata (session code, status, export time, player counts, game length).",
    )
    parser.add_argument(
        "-c", "--categories",
        action="store_true",
        help="Also show a table of the number of actions per category for each team.",
    )
    parser.add_argument(
        "-f", "--features",
        action="store_true",
        help="Also show the computed features of each team (phases, quiet periods, busiest day).",
    )
    return parser.parse_args()


def fail(message: str, *args) -> None:
    """Report a fatal error and stop."""
    logging.error(message, *args)
    sys.exit(1)


def main():
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    args = parse_args()
    try:
        config = load_config()
    except ValidationError as e:
        fail("config/config.yaml is invalid:\n%s", e)
    try:
        schema_map = load_schema_map()
    except ValidationError as e:
        fail("config/schema_map.yaml is invalid:\n%s", e)
    try:
        catalog = load_action_catalog()
    except ValidationError as e:
        fail("config/actions.yaml is invalid:\n%s", e)

    # CLI path: relative to the current directory. Config path: relative to the project root.
    export_path = args.export if args.export else ROOT / config.fallback_export_path
    if not export_path.is_file():
        fail(
            "Session export not found: %s\n"
            "Pass the export file as an argument (python main.py path/to/export.json) "
            "or set 'fallback_export_path' in config/config.yaml.",
            export_path,
        )
    try:
        raw = load_export(export_path)
    except ExportError as e:
        fail("Cannot read the session export %s: %s", export_path, e)

    session = extract_session(raw, schema_map, catalog)

    features = compute_features(session, catalog, config)

    print(render_warnings(session.warnings + features.warnings, show_all=args.warnings))
    print()
    if args.session:
        print(render_session(session))
        print()
    if args.categories:
        print(render_categories(session.teams, catalog))
        print()
    if args.features:
        print(render_features(features, catalog))
        print()
    for team in session.teams:
        print(render_team(team, catalog))
        print()


if __name__ == "__main__":
    main()
