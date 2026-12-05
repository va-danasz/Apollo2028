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
    parser.add_argument(
        "-w", "--warnings",
        action="store_true",
        help="List every data warning, one per line (by default only their count is shown).",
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
    teams, warnings = extract_teams(raw, schema_map["teams"])

    hint = "" if args.warnings or not warnings else " (run with --warnings to list them)"
    print(f"Warnings found: {len(warnings)}{hint}")
    if args.warnings:
        for warning in warnings:
            print(f"  WARNING [{warning.code}] {warning}")
    print()

    for team in teams:
        actions = team.actions
        span = f", first: day {actions[0].purchase_day}, last: day {actions[-1].purchase_day}" if actions else ""
        print(f"{team.name} ({len(actions)} actions{span}, end_reason: {team.end_reason})")
        for action in actions:
            print(f"  day {action.purchase_day:>3}  {action.action_type}")
        print()


if __name__ == "__main__":
    main()
