"""The rule kind category_outlier (teams compared with each other)."""

import pytest
from pydantic import ValidationError

from apollo_debrief.features.compute import compute_features
from apollo_debrief.issues import IssueCode
from apollo_debrief.models import Section
from apollo_debrief.report.verbalize import verbalize
from apollo_debrief.rules.evaluate import evaluate_rules
from builders import action, codes, facts, make_catalog, make_config, make_rules, mix, rule, session, team


def outliers(*teams, **settings) -> list[tuple]:
    return [(f.teams[0], f.params["category"], f.evidence["share"], f.evidence["others_share"])
            for f in facts(*teams, r=rule("category_outlier", **settings)).facts]


def test_outlier_evidence_and_sentence():
    rules = {"r": rule("category_outlier", template="{team}: {share}% {category}, others {others_share}%",
                       min_difference=30)}
    f, = facts(mix("A", 1, 2), mix("B", 3, 1), mix("C", 3, 1), **rules).facts  # B and C: staffing only 21 points above
    assert f.evidence == {"category_decisions": 2, "decisions": 3, "share": 67, "others_share": 25}
    assert f.params == {"category": "Staff wellbeing"}
    assert f.section == Section.COMPARE and f.phases == ()
    assert verbalize(f, make_rules(**rules).rules["r"]) == "A: 67% Staff wellbeing, others 25%"


def test_shares_are_compared_not_counts():
    # A made many more decisions, in the same proportions
    assert outliers(mix("A", 20, 20), mix("B", 2, 2), mix("C", 3, 3)) == []


def test_exact_min_difference_counts():
    teams = mix("A", 13, 7), mix("B", 1, 1), mix("C", 1, 1)  # staffing 65% and 50%
    assert outliers(*teams, min_difference=15) == [("A", "Staffing", 65, 50)]
    assert outliers(*teams, min_difference=15.1) == []


def test_median_of_the_others_leaves_out_the_team_itself():
    # wellbeing: A 100, B 50, C 20, D 0; the median of the others is 20 for A
    teams = mix("A", 0, 4), mix("B", 2, 2), mix("C", 4, 1), mix("D", 4, 0)
    assert ("A", "Staff wellbeing", 100, 20) in outliers(*teams)


def test_min_count():
    teams = mix("A", 0, 2), mix("B", 3, 1), mix("C", 3, 1)
    assert outliers(*teams, min_count=2, min_difference=50) == [("A", "Staff wellbeing", 100, 25)]
    assert outliers(*teams, min_count=3, min_difference=50) == []


def test_non_decisions_do_not_change_the_shares():
    unlocks = [action(d, "unlock_hr_charts") for d in range(1, 9)]
    a = team("A", action(1), action(2, "peer_support"), *unlocks)
    assert outliers(a, mix("B", 1, 1), mix("C", 1, 1)) == []


@pytest.mark.parametrize("third", [
    None,
    team("Idle"),  # no decisions
    mix("Stopped", 3, 1, current_day=300),  # did not play the whole game
])
def test_fewer_than_three_comparable_teams(third):
    teams = [mix("A", 0, 4), mix("B", 4, 0)] + ([third] if third else [])
    assert outliers(*teams) == []


def test_unknown_action_types_are_not_compared():
    a = team("A", *(action(d, "buy_helicopter") for d in (1, 2, 3)))
    assert all(name != "A" for name, *_ in outliers(a, mix("B", 1, 1), mix("C", 1, 1)))


def test_outliers_need_the_game_length():
    features = compute_features(session(team("A", action(1))), make_catalog(), make_config())
    features = features.model_copy(update={"simulation_days": None, "phases": []})
    result = evaluate_rules(features, make_rules(r=rule("category_outlier")), make_catalog())
    assert result.facts == [] and codes(result.issues) == [IssueCode.RULE_SKIPPED]


# --- settings ----------------------------------------------------------------------------------

@pytest.mark.parametrize("bad", [
    {"min_difference": 0},
    {"min_count": 0},
    {"section": "by_days"},
])
def test_invalid_settings(bad):
    with pytest.raises(ValidationError):
        make_rules(r=rule("category_outlier", **bad))
