"""The rule kinds busy_period (activity) and category_outlier (teams compared with each other)."""

import pytest
from pydantic import ValidationError

from apollo_debrief.features.compute import compute_features
from apollo_debrief.issues import IssueCode
from apollo_debrief.models import Section
from apollo_debrief.report.verbalize import verbalize
from apollo_debrief.rules.evaluate import evaluate_rules
from builders import action, codes, make_catalog, make_config, make_rules, rule, session, team


def facts(*teams, **rules):
    features = compute_features(session(*teams), make_catalog(), make_config())
    return evaluate_rules(features, make_rules(**rules), make_catalog()).facts


# --- busy_period ---------------------------------------------------------------------------

def busy(*days, **settings) -> list[tuple]:
    found = facts(team("A", *(action(d) for d in days)), r=rule("busy_period", **settings))
    return [(f.evidence["first_busy_day"], f.evidence["last_busy_day"], f.evidence["decisions_in_period"])
            for f in found]


def test_busy_period_evidence_and_section():
    f, = facts(team("A", action(5), action(100), action(110), action(110), action(200)), r=rule("busy_period"))
    assert f.evidence == {"first_busy_day": 100, "last_busy_day": 110, "decisions_in_period": 3, "decisions": 5,
                          "non_decision_actions": 0}
    assert f.section == Section.MIDDLE


@pytest.mark.parametrize("days, expected", [
    ((10, 20, 39), [(10, 39, 3)]),  # day 39 is the 30th day
    ((10, 20, 40), []),  # day 40 is the 31st
    ((10, 20), []),  # fewer than min_decisions
    ((), []),
])
def test_busy_period_limits(days, expected):
    assert busy(*days) == expected


def test_busy_period_overlapping_windows():
    assert busy(1, 25, 40, 45, 50) == [(25, 50, 4)]


def test_busy_period_ties():
    assert busy(1, 10, 20, 100, 105, 110) == [(100, 110, 3)]  # the shorter period
    assert busy(1, 5, 11, 100, 105, 110) == [(1, 11, 3)]  # equally long: the earlier one


def test_busy_period_ignores_non_decisions():
    t = team("A", action(10), action(11, "unlock_hr_charts"), action(12))
    assert facts(t, r=rule("busy_period")) == []


# --- category_outlier ------------------------------------------------------------------------

def mix(name, staffing, wellbeing, **extra):
    """A team with this many decisions in each category."""
    return team(name, *(action(d + 1) for d in range(staffing)),
                *(action(d + 1, "peer_support") for d in range(wellbeing)), **extra)


def outliers(*teams, **settings) -> list[tuple]:
    return [(f.teams[0], f.params["category"], f.evidence["share"], f.evidence["others_share"])
            for f in facts(*teams, r=rule("category_outlier", **settings))]


def test_outlier_evidence_and_sentence():
    rules = {"r": rule("category_outlier", template="{team}: {share}% {category}, others {others_share}%",
                       min_difference=30)}
    f, = facts(mix("A", 1, 2), mix("B", 3, 1), mix("C", 3, 1), **rules)  # B and C: staffing only 21 points above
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


# --- longest_quiet_period ----------------------------------------------------------------------

def quiet(name, length, **extra):
    """A team whose longest quiet period has this many days, from day 11 (then a decision every 10 days)."""
    return team(name, action(1), action(10), *(action(d) for d in range(11 + length, 365, 10)), **extra)


def longest(*teams, **settings) -> list[tuple]:
    return [(f.teams, f.evidence["first_quiet_day"], f.evidence["last_quiet_day"], f.evidence["length"])
            for f in facts(*teams, r=rule("longest_quiet_period", **settings))]


def test_longest_quiet_period():
    f, = facts(quiet("A", 40), quiet("B", 146), quiet("C", 106), r=rule("longest_quiet_period"))
    assert f.teams == ("B",) and f.days == (11, 156) and f.section == Section.MIDDLE
    assert f.evidence == {"first_quiet_day": 11, "last_quiet_day": 156, "length": 146, "non_decision_actions": 0}


def test_longest_quiet_period_limits():
    teams = quiet("A", 80), quiet("B", 60)
    assert longest(*teams, min_length_days=80, min_lead_days=20) == [(("A",), 11, 90, 80)]
    assert longest(*teams, min_length_days=81) == []
    assert longest(*teams, min_lead_days=21) == []
    assert longest(quiet("A", 80), quiet("B", 80), min_lead_days=1) == []  # no single longest one


def test_longest_is_compared_with_every_kind_of_quiet_period():
    late, stops = team("Late", *(action(d) for d in range(200, 365, 10))), team("Quiet end", action(1), action(150))
    assert longest(quiet("A", 146), late) == [(("Late",), 1, 199, 199)]
    assert longest(quiet("A", 146), stops) == [(("Quiet end",), 151, 364, 214)]


def test_longest_ignores_the_days_after_a_team_stopped_playing():
    stopped = team("Stopped", action(1), action(5), current_day=250)  # days 6-250 without a decision
    assert longest(quiet("A", 100), stopped) == [(("A",), 11, 110, 100)]


def test_no_longest_quiet_period_if_no_team_had_a_quiet_day():
    every_day = [action(d) for d in range(1, 365)]
    assert longest(team("A", *every_day), team("B", *every_day), min_length_days=1, min_lead_days=1) == []


def test_no_longest_quiet_period_without_a_fair_comparison():
    assert longest(quiet("A", 146)) == []
    assert longest(quiet("A", 146), team("Idle")) == []  # Idle was quiet all game


# --- settings ----------------------------------------------------------------------------------

@pytest.mark.parametrize("kind, bad", [
    ("busy_period", {"window_days": 0}),
    ("busy_period", {"min_decisions": 1}),
    ("busy_period", {"template": "{category}"}),
    ("longest_quiet_period", {"min_length_days": 0}),
    ("longest_quiet_period", {"min_lead_days": 0}),
    ("category_outlier", {"min_difference": 0}),
    ("category_outlier", {"min_count": 0}),
    ("category_outlier", {"section": "by_days"}),
])
def test_invalid_settings(kind, bad):
    with pytest.raises(ValidationError):
        make_rules(r=rule(kind, **bad))
