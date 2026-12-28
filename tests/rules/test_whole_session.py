"""The rule kinds about all teams together: all_started, top_category and decision_range."""

import pytest
from pydantic import ValidationError

from apollo_debrief.report.verbalize import verbalize
from builders import action, facts, make_rules, mix, rule, team


def started(*days, max_fraction=0.15) -> list[dict]:
    teams = [team(name, *([action(day)] if day else [])) for name, day in zip("ABC", days)]
    return [f.evidence for f in facts(*teams, r=rule("all_started", max_fraction=max_fraction)).facts]


@pytest.mark.parametrize("days, expected", [
    ((1, 55, 20), [{"team_count": 3, "latest_first_day": 55}]),  # 0.15 of 364 is day 55
    ((1, 56, 20), []),
    ((1, None, 20), []),  # a team without decisions
    ((1, 2), []),  # fewer than 3 teams
])
def test_all_started(days, expected):
    assert started(*days) == expected


def test_top_category():
    rules = {"r": rule("top_category")}
    f, = facts(mix("A", 1, 4), mix("B", 3, 1), team("C"), **rules).facts
    assert (f.teams, f.all_teams, f.params) == ((), True, {"category": "Staff wellbeing"})
    assert f.evidence == {"team_count": 3, "category_decisions": 5, "decisions": 9, "share": 56}
    assert verbalize(f, make_rules(**rules).rules["r"]) == "3 teams: Staff wellbeing 56"


@pytest.mark.parametrize("teams", [
    [mix("A", 1, 2), mix("B", 2, 1), team("C")],  # a tie
    [mix("A", 1, 2), mix("B", 1, 2)],  # fewer than 3 teams
    [team("A"), team("B"), team("C")],
    [team("A", action(1, "buy_helicopter"), action(2, "buy_helicopter")), mix("B", 1, 0), team("C")],  # unknown type
])
def test_no_top_category(teams):
    assert facts(*teams, r=rule("top_category")).facts == []


def test_top_category_leaves_out_non_decisions():
    a = team("A", *(action(d, "unlock_hr_charts") for d in range(1, 6)), action(9))
    f, = facts(a, team("B"), team("C"), r=rule("top_category")).facts
    assert (f.params["category"], f.evidence["decisions"]) == ("Staffing", 1)


@pytest.mark.parametrize("teams, fewest, most, text", [
    ([mix("A", 1, 4), mix("B", 3, 0), mix("C", 2, 2)], 3, 5, "3 teams: 3-5"),
    ([mix("A", 1, 1), mix("B", 2, 0), mix("C", 0, 2)], 2, 2, "3 teams: 2"),
])
def test_decision_range(teams, fewest, most, text):
    rules = {"r": rule("decision_range")}
    f, = facts(*teams, **rules).facts
    assert (f.teams, f.all_teams, f.evidence) == ((), True, {"team_count": 3, "fewest": fewest, "most": most})
    assert verbalize(f, make_rules(**rules).rules["r"]) == text


@pytest.mark.parametrize("third", [
    None,  # fewer than 3 teams
    team("C"),  # no decisions
    team("C", action(1, "unlock_hr_charts")),  # not a decision
    mix("C", 1, 1, current_day=300),  # stopped early
])
def test_no_decision_range(third):
    teams = [mix("A", 1, 2), mix("B", 2, 2)] + ([third] if third else [])
    assert facts(*teams, r=rule("decision_range")).facts == []


@pytest.mark.parametrize("bad", [{"template_same_number": ""}, {"template_same_number": "{team}"}])
def test_invalid_decision_range_settings(bad):
    with pytest.raises(ValidationError):
        make_rules(r=rule("decision_range", **bad))


def test_rules_about_all_teams_cannot_name_a_team():
    with pytest.raises(ValidationError, match="team"):
        make_rules(r=rule("top_category", template="{team}"))
