"""Which facts get a question, and how general questions fill the rest."""

import pytest

from apollo_debrief.report.questions import facts_to_ask_about, make_questions
from apollo_debrief.models import Section
from builders import fact, make_config, make_rules, rule

RULES = make_rules(
    x=rule("no_decisions", question="X {team}?"),
    y=rule("no_decisions", question="Y {team}?"),
    z=rule("no_decisions", question="Z {team}?"),
    silent=rule("no_decisions"),
)


def asked(*facts, limit=2) -> list[tuple]:
    return [(f.rule_id, *f.teams) for f in facts_to_ask_about(list(facts), RULES, limit)]


def test_one_question_per_rule_about_its_strongest_fact():
    facts = [fact("A", rule_id="x", magnitude=40), fact("B", rule_id="x", magnitude=140), fact("C", rule_id="y")]
    assert asked(*facts) == [("x", "B"), ("y", "C")]


def test_equal_magnitude_takes_the_first():
    assert asked(fact("A", rule_id="x"), fact("B", rule_id="x")) == [("x", "A")]


def test_one_question_per_team():
    # A is taken by x, so y asks about its next team; z has no other team
    facts = [fact("A", rule_id="x"), fact("A", rule_id="y", magnitude=9), fact("B", rule_id="y"),
             fact("A", rule_id="z")]
    assert asked(*facts, limit=3) == [("x", "A"), ("y", "B")]


def test_importance_decides_which_rules_ask_but_not_the_order():
    facts = [fact("A", rule_id="x"), fact("B", rule_id="y"), fact("C", rule_id="z", importance=5)]
    assert asked(*facts) == [("x", "A"), ("z", "C")]


def test_a_section_without_a_question_comes_before_a_more_important_fact():
    facts = [fact("A", rule_id="x", importance=5), fact("B", rule_id="y", importance=4),
             fact("C", rule_id="z", section=Section.FINAL, importance=1)]
    assert asked(*facts) == [("x", "A"), ("z", "C")]
    assert asked(*facts, limit=3) == [("x", "A"), ("y", "B"), ("z", "C")]


def test_facts_about_several_teams_come_before_facts_about_one():
    facts = [fact("A", rule_id="x"), fact("B", "C", rule_id="y")]
    assert asked(*facts, limit=1) == [("y", "B", "C")]
    assert asked(fact("A", rule_id="x", importance=4), facts[1], limit=1) == [("x", "A")]


def test_the_comparing_section_comes_first_if_the_rest_is_equal():
    single, pair = fact("A", rule_id="x"), fact("B", "C", rule_id="y")
    assert asked(single, fact("B", rule_id="y", section=Section.COMPARE), limit=1) == [("y", "B")]
    assert asked(pair, fact("A", rule_id="x", section=Section.COMPARE), limit=1) == [("y", "B", "C")]


def test_the_strongest_fact_of_a_rule_can_be_in_another_section():
    facts = [fact("A", rule_id="x", magnitude=1), fact("B", rule_id="x", section=Section.FINAL, magnitude=2)]
    assert asked(*facts, limit=1) == [("x", "B")]


def test_a_group_has_its_own_question():
    rules = make_rules(x=rule("no_decisions", question="{team}?", group={"template": "{teams}", "question": "{teams}??"}),
                       y=rule("no_decisions", question="{team}?", group={"template": "{teams}"}))
    pairs = [fact("A", "B", rule_id=r, members=(fact("A", rule_id=r), fact("B", rule_id=r))) for r in "xy"]
    questions = make_questions(pairs, rules, make_config().report.questions)
    assert [q.text for q in questions] == ["A and B??", "G1?", "G2?"]  # y has no question for a group


def test_rules_without_a_question_are_skipped():
    assert asked(fact("A", rule_id="silent", importance=5), fact("A", rule_id="x")) == [("x", "A")]


def test_no_questions_from_facts_when_the_limit_is_zero():
    assert asked(fact("A", rule_id="x"), limit=0) == []


@pytest.mark.parametrize("facts, from_facts, expected", [
    ([], 2, ["G1?", "G2?", "G3?"]),
    ([fact("A", rule_id="x")], 2, ["X A?", "G1?", "G2?"]),
    ([fact("A", rule_id="x"), fact("B", rule_id="y"), fact("C", rule_id="z")], 2, ["X A?", "Y B?", "G1?"]),
    ([fact("A", rule_id="x"), fact("B", rule_id="y"), fact("C", rule_id="z")], 3, ["X A?", "Y B?", "Z C?"]),
])
def test_general_questions_fill_the_rest(facts, from_facts, expected):
    questions = make_questions(facts, RULES, make_config(from_facts=from_facts).report.questions)
    assert [q.text for q in questions] == expected
    assert [q.fact for q in questions] == facts[:from_facts] + [None] * (3 - len(facts[:from_facts]))
