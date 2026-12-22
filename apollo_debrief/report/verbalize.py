"""Turn facts into sentences with the templates of config/rules.yaml."""

from apollo_debrief.english_text import join_list
from apollo_debrief.models import Fact
from apollo_debrief.rules.base import NON_DECISION_COUNT
from apollo_debrief.rules.kinds import RuleSpec


def verbalize(fact: Fact, rule: RuleSpec) -> str:
    """The fact as plain text. `rule` is the rule that found it (fact.rule_id).

    Uses template_with_non_decisions if the rule has one and such actions fell on the fact's days.
    """
    template = rule.template
    if rule.template_with_non_decisions is not None and fact.evidence.get(NON_DECISION_COUNT, 0) > 0:
        template = rule.template_with_non_decisions
    return _fill(template, fact, rule)


def verbalize_question(fact: Fact, rule: RuleSpec) -> str:
    """The rule's question about the fact. The rule must have one."""
    return _fill(rule.question, fact, rule)


def _fill(template: str, fact: Fact, rule: RuleSpec) -> str:
    return template.format(**{**fact.evidence, **fact.params, rule.TEAM_PLACEHOLDER: join_list(list(fact.teams))})
