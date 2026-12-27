import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import NoReturn


def use_color(stream) -> bool:
    """Colours only on a terminal, and not if the NO_COLOR environment variable is set."""
    return stream.isatty() and "NO_COLOR" not in os.environ


# The Python version is pinned in .python-version. Checked before the other imports,
# because those may already fail on a different version. Only major.minor is compared.
_RED, _RESET = ("\033[31m", "\033[0m") if use_color(sys.stderr) else ("", "")
_VERSION_FILE = Path(__file__).resolve().parent / ".python-version"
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

from apollo_debrief import __version__  # noqa: E402 (must come after the version check)
from apollo_debrief.features.compute import compute_features  # noqa: E402
from apollo_debrief.issues import DataIssue, IssueCode  # noqa: E402
from apollo_debrief.llm.client import OpenAiCompatibleClient  # noqa: E402
from apollo_debrief.llm.prompt import PROMPT_VERSION  # noqa: E402
from apollo_debrief.llm.rephrase import rephrase_report  # noqa: E402
from apollo_debrief.loading.adapter import extract_session  # noqa: E402
from apollo_debrief.loading.loader import ExportError, load_export  # noqa: E402
from apollo_debrief.models import ReportMetadata  # noqa: E402
from apollo_debrief.render import (  # noqa: E402
    render_categories,
    render_facts,
    render_features,
    render_issue,
    render_issues,
    render_session,
    render_team,
)
from apollo_debrief.report.build import build_report  # noqa: E402
from apollo_debrief.report.markdown import to_markdown  # noqa: E402
from apollo_debrief.rules.evaluate import evaluate_rules  # noqa: E402
from apollo_debrief.settings import (  # noqa: E402
    ROOT,
    ConfigError,
    config_hash,
    files_hash,
    load_action_catalog,
    load_config,
    load_llm_settings,
    load_rules,
    load_schema_map,
)
from apollo_debrief.store.record import line_records  # noqa: E402
from apollo_debrief.store.save import save_report  # noqa: E402
from apollo_debrief.validation.validate import validate_report  # noqa: E402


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
        "-o", "--output",
        type=Path,
        metavar="FOLDER",
        help="Folder to save the report in, relative to the current directory. "
             "Defaults to 'output_dir' in config/config.yaml.",
    )
    parser.add_argument(
        "-w", "--warnings",
        action="store_true",
        help="List every warning, one per line (by default only their count is shown). Errors are always listed.",
    )
    parser.add_argument(
        "-i", "--info",
        action="store_true",
        help="List every info message, one per line (by default only their count is shown).",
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
        "-a", "--actions",
        action="store_true",
        help="Also list every action of each team (by purchase day, with category), after a header line.",
    )
    parser.add_argument(
        "-f", "--features",
        action="store_true",
        help="Also show the computed features of each team (phases, quiet periods, busiest day).",
    )
    parser.add_argument(
        "-r", "--rules",
        action="store_true",
        help="Also show the facts found by the rules in config/rules.yaml, with their evidence.",
    )
    return parser.parse_args()


def fail(code: IssueCode, message: str) -> NoReturn:
    """Report a fatal error and stop."""
    print(render_issue(DataIssue(code=code, message=message), use_color(sys.stderr)), file=sys.stderr)
    sys.exit(1)


def main():
    args = parse_args()
    try:
        config = load_config()
        schema_map = load_schema_map()
        catalog = load_action_catalog()
        rules = load_rules()
        llm_settings = load_llm_settings()
    except ConfigError as e:
        fail(IssueCode.CONFIG_INVALID, str(e))

    # CLI path: relative to the current directory. Config path: relative to the project root.
    export_path = args.export if args.export else ROOT / config.fallback_export_path
    if not export_path.is_file():
        fail(IssueCode.EXPORT_NOT_FOUND,
             f"Session export not found: {export_path}\n"
             "Pass the export file as an argument (python main.py path/to/export.json) "
             "or set 'fallback_export_path' in config/config.yaml.")
    try:
        raw = load_export(export_path)
    except ExportError as e:
        fail(IssueCode.EXPORT_UNREADABLE, f"Cannot read the session export {export_path}: {e}")

    session = extract_session(raw, schema_map, catalog)

    features = compute_features(session, catalog, config)
    facts = evaluate_rules(features, rules, catalog)
    report = build_report(facts, rules, config.report)
    teams = [t.name for t in session.teams]

    llm_issues, llm_metadata, wording = [], {}, "template sentences (no LLM is set in .env)"
    if llm_settings:
        print(f"The LLM ({llm_settings.model}) is phrasing the report. This can take a few minutes...",
              file=sys.stderr, flush=True)
        result = rephrase_report(report, teams, rules, OpenAiCompatibleClient(llm_settings, config.llm), config)
        report, llm_issues = result.report, result.issues
        wording = f"{result.accepted} of {result.total} sentences by the LLM ({llm_settings.model})"
        if result.accepted < result.total:
            wording += ", the others are template sentences"
        if result.accepted:
            llm_metadata = {"model": llm_settings.model, "prompt_version": PROMPT_VERSION, "seed": config.llm.seed}
    problems = validate_report(report, teams, config)

    print(render_issues(session.issues + features.issues + facts.issues + llm_issues + problems, show_warnings=args.warnings,
                        show_info=args.info, color=use_color(sys.stdout)))
    print()
    if args.session:
        print(render_session(session))
        print()
    if args.categories:
        print(render_categories(session.teams, catalog))
        print()
    if args.features:
        print(render_features(features, catalog, config.gaps))
        print()
    if args.rules:
        print(render_facts(facts))
        print()
    if args.actions:
        for team in session.teams:
            print(render_team(team, catalog))
            print()

    markdown = to_markdown(report, config.report)
    output_dir = args.output if args.output else ROOT / config.output_dir
    try:
        metadata = ReportMetadata(program_version=__version__,
                                  created_at=datetime.now().astimezone().replace(microsecond=0),
                                  export_file=export_path.name, export_hash=files_hash(export_path),
                                  config_hash=config_hash(), **llm_metadata)
        report_path = save_report(markdown, metadata, line_records(report), output_dir)
    except OSError as e:
        fail(IssueCode.REPORT_NOT_SAVED, f"The report could not be saved in {output_dir}: {e}")
    print(f"Wording: {wording}")
    print(f"Report saved: {report_path.resolve()}")


if __name__ == "__main__":
    main()
