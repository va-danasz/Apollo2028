"""Report step: select the facts to mention and put them into sentences (the template report, no LLM)."""

from apollo_debrief.config_models import ReportConfig
from apollo_debrief.models import Report, ReportSection, SessionFacts, Statement
from apollo_debrief.report.questions import make_questions
from apollo_debrief.report.select import select_facts
from apollo_debrief.report.verbalize import verbalize
from apollo_debrief.rules.kinds import RulesConfig


def build_report(facts: SessionFacts, rules: RulesConfig, cfg: ReportConfig) -> Report:
    """Every section in report order; a section without facts has no statements."""
    selected = select_facts(facts.facts, cfg.max_facts_per_section, cfg.max_per_topic)
    sections = [
        ReportSection(section=section,
                      statements=[Statement(text=verbalize(f, rules.rules[f.rule_id]), fact=f) for f in chosen])
        for section, chosen in selected.items()
    ]
    in_report = [f for chosen in selected.values() for f in chosen]
    return Report(sections=sections, questions=make_questions(in_report, rules, cfg.questions))
