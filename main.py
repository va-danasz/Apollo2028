import argparse
import logging
import sys
from pathlib import Path

from apollo_debrief.settings import ROOT, load_yaml
from apollo_debrief.loading.adapter import extract_teams
from apollo_debrief.loading.loader import load_export


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a debrief of the teams' actions from a session export.")
    parser.add_argument(
        "export",
        nargs="?",
        type=Path,
        help="Path to the session export JSON, relative to the current directory. "
             "Defaults to 'fallback_export_path' in config/config.yaml.",
    )
    return parser.parse_args()


def main():
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    args = parse_args()
    config = load_yaml("config.yaml")
    schema_map = load_yaml("schema_map.yaml")

    # CLI path: relative to the current directory. Config path: relative to the project root.
    export_path = args.export if args.export else ROOT / config["fallback_export_path"]
    if not export_path.is_file():
        logging.error(
            "Session export not found: %s\n"
            "Pass the export file as an argument (python main.py path/to/export.json) "
            "or set 'fallback_export_path' in config/config.yaml.",
            export_path,
        )
        sys.exit(1)

    raw = load_export(export_path)
    teams = extract_teams(raw, schema_map["teams"])

    print(f"Teams ({len(teams)}):")
    for i, team in enumerate(teams, 1):
        print(f"- {i}. {team.name}")


if __name__ == "__main__":
    main()
