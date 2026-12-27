"""Pick the questions for the debrief: some about the facts in the report, the rest general."""

from apollo_debrief.config_models import QuestionsConfig
from apollo_debrief.models import Fact, Question
from apollo_debrief.report.verbalize import question_template, verbalize_question
from apollo_debrief.rules.kinds import RulesConfig


def facts_to_ask_about(facts: list[Fact], rules: RulesConfig, limit: int) -> list[Fact]:
    """At most `limit` of the report's facts (given and returned in report order).

    At most one per rule, so the questions differ, and at most one per team. Rules with the highest
    importance go first (ties: the rule that comes first in the report). Of a rule's facts the one with
    the highest magnitude is used: magnitudes can only be compared within a rule.
    """
    by_rule: dict[str, list[Fact]] = {}
    for fact in facts:
        if question_template(fact, rules.rules[fact.rule_id]) is not None:
            by_rule.setdefault(fact.rule_id, []).append(fact)

    chosen: list[Fact] = []
    asked: set[str] = set()
    for rule_facts in sorted(by_rule.values(), key=lambda fs: -max(f.importance for f in fs)):
        free = [f for f in rule_facts if asked.isdisjoint(f.teams)]
        if free and len(chosen) < limit:
            best = max(free, key=lambda f: f.magnitude)
            chosen.append(best)
            asked.update(best.teams)
    return [f for f in facts if f in chosen]


def make_questions(facts: list[Fact], rules: RulesConfig, cfg: QuestionsConfig) -> list[Question]:
    """cfg.total questions: at most cfg.from_facts about facts, then general ones in config order."""
    questions = [Question(text=verbalize_question(f, rules.rules[f.rule_id]), fact=f)
                 for f in facts_to_ask_about(facts, rules, cfg.from_facts)]
    return questions + [Question(text=text) for text in cfg.general[:cfg.total - len(questions)]]
