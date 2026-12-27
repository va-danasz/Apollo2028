"""Turn facts into sentences with the templates of config/rules.yaml."""

from apollo_debrief.english_text import join_list
from apollo_debrief.models import Fact
from apollo_debrief.rules.base import RulePart
from apollo_debrief.rules.kinds import RuleSpec


def verbalize(fact: Fact, rule: RuleSpec) -> str:
    """The fact as plain text. `rule` is the rule that found it (fact.rule_id)."""
    part = rule.part_for(fact)
    return _fill(part.template_for(fact.evidence), fact, part)


def verbalize_question(fact: Fact, rule: RuleSpec) -> str:
    """The rule's question about the fact. The part of the rule the fact belongs to must have one."""
    part = rule.part_for(fact)
    return _fill(part.question, fact, part)


def _fill(template: str, fact: Fact, part: RulePart) -> str:
    values = {**fact.evidence, **fact.params}
    if part.TEAM_PLACEHOLDER is not None:
        values[part.TEAM_PLACEHOLDER] = join_list(list(fact.teams))
    return template.format(**values)
