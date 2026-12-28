"""The command line: read the arguments and files, run the pipeline, print and save the results."""

import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import NoReturn

from apollo_debrief import __version__
from apollo_debrief.config_models import Config, LlmSettings
from apollo_debrief.issues import DataIssue, IssueCode
from apollo_debrief.llm.client import LlmClient, OpenAiCompatibleClient
from apollo_debrief.llm.prompt import PROMPT_VERSION
from apollo_debrief.loading.loader import ExportError, load_export
from apollo_debrief.models import ReportMetadata
from apollo_debrief.pipeline import PipelineResult, run_pipeline
from apollo_debrief.render import (
    render_categories,
    render_facts,
    render_features,
    render_issue,
    render_issues,
    render_session,
    render_team,
    render_wording,
)
from apollo_debrief.report.markdown import to_markdown
from apollo_debrief.settings import (
    ROOT,
    ConfigError,
    Configs,
    config_hash,
    files_hash,
    load_configs,
    load_llm_settings,
)
from apollo_debrief.store.record import line_records
from apollo_debrief.store.save import save_report
from apollo_debrief.terminal import use_color


def main() -> None:
    args = parse_args()
    configs, llm_settings = read_settings()
    # CLI paths: relative to the current directory. Config paths: relative to the project root.
    export_path = args.export or ROOT / configs.config.fallback_export_path
    output_dir = args.output or ROOT / configs.config.output_dir
    raw = read_export(export_path)

    llm = OpenAiCompatibleClient(llm_settings, configs.config.llm) if llm_settings else None
    if llm:
        print(f"The LLM ({llm.model}) is phrasing the report. This can take a few moments...",
              file=sys.stderr, flush=True)
    result = run_pipeline(raw, configs, llm)

    print_result(result, configs, args)
    report_path = save(result, configs.config, llm, export_path, output_dir)
    print(render_wording(result.rephrased, llm.model if llm else None))
    print(f"Report saved: {report_path.resolve()}")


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


def read_settings() -> tuple[Configs, LlmSettings | None]:
    """The files in config/ and the LLM settings (None: no LLM is set). Stops the program if any is unusable."""
    try:
        return load_configs(), load_llm_settings()
    except ConfigError as e:
        fail(IssueCode.CONFIG_INVALID, str(e))


def read_export(path: Path) -> dict:
    """The content of the session export. Stops the program if it cannot be read."""
    if not path.is_file():
        fail(IssueCode.EXPORT_NOT_FOUND,
             f"Session export not found: {path}\n"
             "Pass the export file as an argument (python main.py path/to/export.json) "
             "or set 'fallback_export_path' in config/config.yaml.")
    try:
        return load_export(path)
    except ExportError as e:
        fail(IssueCode.EXPORT_UNREADABLE, f"Cannot read the session export {path}: {e}")


def print_result(result: PipelineResult, configs: Configs, args: argparse.Namespace) -> None:
    """The issues, then the parts asked for with flags, each followed by an empty line."""
    blocks = [render_issues(result.issues, show_warnings=args.warnings, show_info=args.info,
                            color=use_color(sys.stdout))]
    if args.session:
        blocks.append(render_session(result.session))
    if args.categories:
        blocks.append(render_categories(result.session.teams, configs.catalog))
    if args.features:
        blocks.append(render_features(result.features, configs.catalog, configs.config.gaps))
    if args.rules:
        blocks.append(render_facts(result.facts))
    if args.actions:
        blocks += [render_team(team, configs.catalog) for team in result.session.teams]
    for block in blocks:
        print(block, end="\n\n")


def save(result: PipelineResult, config: Config, llm: LlmClient | None, export_path: Path, output_dir: Path) -> Path:
    """Save the report with its metadata; returns its path. Stops the program if that is not possible."""
    llm_metadata = {}
    if llm and result.rephrased.accepted:  # otherwise every sentence is from a template
        llm_metadata = {"model": llm.model, "prompt_version": PROMPT_VERSION, "seed": config.llm.seed}
    try:
        metadata = ReportMetadata(program_version=__version__,
                                  created_at=datetime.now().astimezone().replace(microsecond=0),
                                  export_file=export_path.name, export_hash=files_hash(export_path),
                                  config_hash=config_hash(), **llm_metadata)
        markdown = to_markdown(result.report, result.features.phases, config.report)
        return save_report(markdown, metadata, line_records(result.report), output_dir)
    except OSError as e:
        fail(IssueCode.REPORT_NOT_SAVED, f"The report could not be saved in {output_dir}: {e}")
