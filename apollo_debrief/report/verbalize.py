"""Turn facts into sentences with the templates of config/rules.yaml."""

from apollo_debrief.english_text import join_list
from apollo_debrief.models import Fact
from apollo_debrief.rules.base import NON_DECISION_COUNT
from apollo_debrief.rules.kinds import RuleSpec


def verbalize(fact: Fact, rule: RuleSpec) -> str:
    """The fact as plain text. `rule` is the rule that found it (fact.rule_id).

    A group uses the template of the rule's `group`. Otherwise template_with_non_decisions is used if the
    rule has one and such actions fell on the fact's days.
    """
    if fact.members:
        return _fill(rule.group.template_for(fact.evidence), fact, rule.group.TEAM_PLACEHOLDER)
    template = rule.template
    if rule.template_with_non_decisions is not None and fact.evidence.get(NON_DECISION_COUNT, 0) > 0:
        template = rule.template_with_non_decisions
    return _fill(template, fact, rule.TEAM_PLACEHOLDER)


def verbalize_question(fact: Fact, rule: RuleSpec) -> str:
    """The rule's question about the fact. It must have one (see question_template)."""
    placeholder = rule.group.TEAM_PLACEHOLDER if fact.members else rule.TEAM_PLACEHOLDER
    return _fill(question_template(fact, rule), fact, placeholder)


def question_template(fact: Fact, rule: RuleSpec) -> str | None:
    """The question for this fact (a group has its own), or None if there is none."""
    return rule.group.question if fact.members else rule.question


def _fill(template: str, fact: Fact, team_placeholder: str | None) -> str:
    values = {**fact.evidence, **fact.params}
    if team_placeholder is not None:
        values[team_placeholder] = join_list(list(fact.teams))
    return template.format(**values)
