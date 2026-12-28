"""The rule kind similar_mix (teams that divided their decisions among the categories in a similar way)."""

import pytest
from pydantic import ValidationError

from apollo_debrief.models import Section
from apollo_debrief.report.verbalize import verbalize
from builders import action, facts, make_rules, mix, rule, team


def similar(*teams, **settings) -> list[tuple]:
    return [f.teams for f in facts(*teams, r=rule("similar_mix", **settings)).facts]


@pytest.mark.parametrize("b, evidence, text", [
    (mix("B", 7, 3), {"min_share": 70, "max_share": 80}, "A and B: Staffing 70-80"),
    (mix("B", 4, 1), {"min_share": 80, "max_share": 80}, "A and B: Staffing 80"),
])
def test_similar_mix_evidence_and_sentence(b, evidence, text):
    rules = {"r": rule("similar_mix")}
    f, = facts(mix("A", 8, 2), b, mix("C", 1, 9), **rules).facts
    assert (f.teams, f.evidence, f.params) == (("A", "B"), evidence, {"category": "Staffing"})
    assert f.section == Section.COMPARE and f.members == ()
    assert verbalize(f, make_rules(**rules).rules["r"]) == text


def test_exact_max_difference_counts():
    teams = mix("A", 8, 2), mix("B", 7, 3)  # 10% of the decisions
    assert similar(*teams, max_difference=10) == [("A", "B")]
    assert similar(*teams, max_difference=9.9) == []


def test_any_two_teams_of_a_group_must_be_similar():
    # A-B and B-C differ by 10, A-C by 20; D is far from all of them
    teams = mix("A", 9, 1), mix("B", 8, 2), mix("C", 7, 3), mix("D", 1, 9)
    assert similar(*teams, max_difference=15) == [("A", "B")]
    assert similar(*teams, max_difference=20) == [("A", "B", "C")]


def test_the_closest_teams_come_first_and_each_team_is_in_one_group():
    teams = mix("A", 20, 0), mix("B", 18, 2), mix("C", 13, 7), mix("D", 12, 8)  # A-B 10, C-D 5, B-C 25
    assert similar(*teams) == [("C", "D"), ("A", "B")]


def test_the_same_category_must_be_first():
    assert similar(mix("A", 6, 5), mix("B", 5, 6)) == []  # only 9% apart
    assert similar(mix("A", 5, 5), mix("B", 5, 5)) == []  # a tie


def test_min_decisions():
    assert similar(mix("A", 4, 0), mix("B", 5, 0), min_decisions=4) == [("A", "B")]
    assert similar(mix("A", 4, 0), mix("B", 5, 0), min_decisions=5) == []


@pytest.mark.parametrize("other", [
    team("Idle"),
    mix("Stopped", 8, 2, current_day=300),
    team("Unknown", *(action(d, "buy_helicopter") for d in range(1, 11))),
])
def test_teams_that_are_left_out(other):
    assert similar(mix("A", 8, 2), other) == []


def test_unknown_actions_count_in_the_difference():
    helicopters = [action(d, "buy_helicopter") for d in (1, 2)]
    a = team("A", *(action(d) for d in range(1, 9)), *helicopters)  # 8 staffing of 10
    assert similar(a, mix("B", 10, 0), max_difference=19) == []
    assert similar(a, mix("B", 10, 0), max_difference=20) == [("A", "B")]


@pytest.mark.parametrize("teams", [(team("Idle"), team("Idle too")), (mix("A", 9, 1),), ()])
def test_nothing_to_compare(teams):
    assert similar(*teams) == []


@pytest.mark.parametrize("bad", [
    {"max_difference": -1}, {"max_difference": 100}, {"min_decisions": 0}, {"template": "{team}"},
    {"template_same_share": ""}, {"section": "by_days"}, {"group": {"template": "{teams}"}},
])
def test_invalid_settings(bad):
    with pytest.raises(ValidationError):
        make_rules(r=rule("similar_mix", **bad))
