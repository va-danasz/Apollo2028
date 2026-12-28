"""Run every step on one export, from the raw JSON to the checked report.

Prints nothing, saves nothing and reads no files, so tests and measurements can call it directly.
"""

from dataclasses import dataclass

from apollo_debrief.features.compute import compute_features
from apollo_debrief.issues import DataIssue
from apollo_debrief.llm.client import LlmClient
from apollo_debrief.llm.rephrase import rephrase_report
from apollo_debrief.loading.adapter import extract_session
from apollo_debrief.models import LoadedSession, RephrasedReport, Report, SessionFacts, SessionFeatures
from apollo_debrief.report.build import build_report
from apollo_debrief.rules.evaluate import evaluate_rules
from apollo_debrief.settings import Configs
from apollo_debrief.validation.validate import validate_report


@dataclass(frozen=True)
class PipelineResult:
    """What each step gave."""
    session: LoadedSession
    features: SessionFeatures
    facts: SessionFacts
    rephrased: RephrasedReport | None  # None: no LLM was used
    report: Report  # the final one: phrased by the LLM if there is one, otherwise the template report
    issues: list[DataIssue]  # of every step, in the order of the steps


def run_pipeline(raw: dict, configs: Configs, llm: LlmClient | None = None) -> PipelineResult:
    """raw: the content of the export. Without an LLM the report keeps its template sentences."""
    config, rules = configs.config, configs.rules
    session = extract_session(raw, configs.schema_map, configs.catalog)
    features = compute_features(session, configs.catalog, config)
    facts = evaluate_rules(features, rules, configs.catalog)
    report = build_report(facts, rules, config.report)
    teams = [t.name for t in session.teams]

    rephrased = rephrase_report(report, teams, rules, llm, config) if llm else None
    if rephrased:
        report = rephrased.report
    problems = validate_report(report, teams, config)

    issues = [*session.issues, *features.issues, *facts.issues, *(rephrased.issues if rephrased else []), *problems]
    return PipelineResult(session=session, features=features, facts=facts, rephrased=rephrased, report=report,
                          issues=issues)
