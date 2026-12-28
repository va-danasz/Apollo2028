"""Pick the questions for the debrief: some about the facts in the report, the rest general."""

from apollo_debrief.config_models import QuestionsConfig
from apollo_debrief.models import Fact, Question, Section
from apollo_debrief.report.verbalize import verbalize_question
from apollo_debrief.rules.kinds import RulesConfig


def facts_to_ask_about(facts: list[Fact], rules: RulesConfig, limit: int) -> list[Fact]:
    """At most `limit` of the report's facts (given and returned in report order).

    At most one per rule, so the questions differ, and at most one per team. Each next fact is, if possible:
    from a section without a question yet, then with the highest importance, then about several teams, then from
    the comparing section (it is about the whole game). Of the facts of one rule that are equal in all of this,
    the one with the highest magnitude is used: magnitudes can only be compared within a rule.
    """
    free = [f for f in facts if rules.rules[f.rule_id].part_for(f).question is not None]
    chosen: list[Fact] = []

    def preference(fact: Fact) -> tuple:  # the lowest is the best
        return (any(f.section == fact.section for f in chosen), -fact.importance, len(fact.teams) < 2,
                fact.section != Section.COMPARE)

    while free and len(chosen) < limit:
        first = min(free, key=preference)
        equal = [f for f in free if f.rule_id == first.rule_id and preference(f) == preference(first)]
        best = max(equal, key=lambda f: f.magnitude)
        chosen.append(best)
        free = [f for f in free if f.rule_id != best.rule_id and set(f.teams).isdisjoint(best.teams)]
    return [f for f in facts if f in chosen]


def make_questions(facts: list[Fact], rules: RulesConfig, cfg: QuestionsConfig) -> list[Question]:
    """cfg.total questions: at most cfg.from_facts about facts, then general ones in config order."""
    questions = [Question(text=verbalize_question(f, rules.rules[f.rule_id]), fact=f)
                 for f in facts_to_ask_about(facts, rules, cfg.from_facts)]
    return questions + [Question(text=text) for text in cfg.general[:cfg.total - len(questions)]]
