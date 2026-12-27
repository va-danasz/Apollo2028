"""Groups (several teams with the same pattern in one fact) and the rule kinds about all teams together."""

import pytest
from pydantic import ValidationError

from apollo_debrief.features.compute import compute_features
from apollo_debrief.models import Fact, Section
from apollo_debrief.report.verbalize import verbalize, verbalize_question
from apollo_debrief.rules.evaluate import evaluate_rules
from builders import action, make_catalog, make_config, make_rules, rule, session, team

QUIET = {"min_overlap": 0.5, "min_common_days": 20, "template": "{teams}: {common_days}"}
BUSY = {"min_overlap": 0.5, "min_common_days": 10, "template": "{teams}: {min_decisions_each}"}
LATE = {"max_days_apart": 7, "template": "{teams}: {earliest_first_day}-{latest_first_day}",
        "template_same_day": "{teams}: {latest_first_day}"}
IDLE = {"template": "{teams}"}
CATEGORY = {"template": "{teams}: {min_share} {category}, {others_share}"}


def facts(*teams, **rules) -> list[Fact]:
    features = compute_features(session(*teams), make_catalog(), make_config())
    return evaluate_rules(features, make_rules(**rules), make_catalog()).facts


def groups(*teams, **rules) -> list[Fact]:
    return [f for f in facts(*teams, **rules) if f.members]


def quiet(name, first, last):
    """A team whose only quiet period between decisions runs from day first to day last."""
    return team(name, action(first - 1), action(last + 1))


def quiet_groups(*teams, min_length_days=5, **settings) -> list[tuple]:
    return [(f.teams, f.evidence["first_common_day"], f.evidence["last_common_day"])
            for f in groups(*teams, q=rule(min_length_days=min_length_days, group={**QUIET, **settings}))]


# --- quiet at the same time -------------------------------------------------------------------

def test_quiet_group_has_the_common_days_and_its_members():
    a, b = quiet("A", 100, 150), quiet("B", 110, 160)
    result = facts(a, b, q=rule(group={**QUIET, "importance": 4}))
    group = result[0]  # the most important
    assert (group.teams, group.importance, group.section) == (("A", "B"), 4, Section.MIDDLE)
    assert group.evidence == {"first_common_day": 110, "last_common_day": 150, "common_days": 41}
    assert set(f.teams for f in group.members) == {("A",), ("B",)}
    assert all(member in result[1:] for member in group.members)  # the single facts are still there


def test_common_days_must_be_a_large_enough_part_of_each_period():
    # 41 common days: all of B, but only a third of A's 123
    teams = quiet("A", 78, 200), quiet("B", 110, 150)
    assert quiet_groups(*teams, min_overlap=0.5) == []
    assert quiet_groups(*teams, min_overlap=0.33) == [(("A", "B"), 110, 150)]


def test_exact_min_overlap_and_min_common_days_count():
    teams = quiet("A", 101, 140), quiet("B", 121, 160)  # 20 common days of 40
    assert quiet_groups(*teams, min_overlap=0.5, min_common_days=20) == [(("A", "B"), 121, 140)]
    assert quiet_groups(*teams, min_overlap=0.51) == []
    assert quiet_groups(*teams, min_common_days=21) == []


def test_short_periods_need_the_minimum_number_of_days():
    # the same 6 days: a full overlap, but too short
    teams = quiet("A", 100, 105), quiet("B", 100, 105)
    assert quiet_groups(*teams) == []
    assert quiet_groups(*teams, min_common_days=6) == [(("A", "B"), 100, 105)]


def test_a_chain_of_overlaps_is_not_one_group():
    # B overlaps with A and with C, but A and C have no common day
    teams = quiet("A", 60, 100), quiet("B", 80, 120), quiet("C", 101, 141)
    assert quiet_groups(*teams) == [(("A", "B"), 80, 100)]


def test_the_group_with_most_teams_is_taken_first():
    # A and B have more common days than all three together
    teams = quiet("A", 100, 150), quiet("B", 100, 150), quiet("C", 120, 170)
    assert quiet_groups(*teams) == [(("A", "B", "C"), 120, 150)]
    assert quiet_groups(*teams, min_teams=4) == []


def test_a_team_can_be_in_two_groups_at_different_times():
    a = team("A", action(99), action(151), action(250))  # quiet 100-150 and 152-249
    b, c = quiet("B", 100, 150), quiet("C", 160, 249)
    assert sorted(quiet_groups(a, b, c)) == [(("A", "B"), 100, 150), (("A", "C"), 160, 249)]


def test_section_follows_from_the_common_days():
    # A is quiet mostly in the middle game (56-291), the common days are mostly in the final stretch
    a, b = quiet("A", 260, 320), quiet("B", 285, 330)
    result = facts(a, b, q=rule(group=QUIET))
    assert [(f.teams, f.section) for f in result] == [
        (("A",), Section.MIDDLE), (("A", "B"), Section.FINAL), (("B",), Section.FINAL)]


# --- busy at the same time ------------------------------------------------------------------------

def test_busy_group_counts_the_fewest_decisions_and_covers_every_period():
    a = team("A", action(100), action(110), action(120))
    b = team("B", action(105), action(110), action(115), action(125))
    group, = groups(a, b, r=rule("busy_period", group=BUSY))
    assert group.evidence == {"first_busy_day": 100, "last_busy_day": 125, "min_decisions_each": 3}
    for t in (a, b):
        assert len([x for x in t.actions if 100 <= x.purchase_day <= 125]) >= 3


# --- first decisions --------------------------------------------------------------------------------

@pytest.mark.parametrize("days, expected", [
    ((30, 37), [("A", "B")]),
    ((30, 38), []),
    ((30, 37, 38), [("B", "C")]),  # closer together than A and B
    ((30, 33, 36, 60, 61), [("A", "B", "C"), ("D", "E")]),
])
def test_first_decision_groups(days, expected):
    teams = [team(name, action(day)) for name, day in zip("ABCDE", days)]
    assert sorted(f.teams for f in groups(*teams, r=rule("first_decision", group=LATE))) == expected


@pytest.mark.parametrize("days, text", [((30, 33), "A and B: 30-33"), ((30, 30), "A and B: 30")])
def test_first_decision_group_sentence(days, text):
    rules = {"r": rule("first_decision", group=LATE)}
    group, = groups(*(team(n, action(d)) for n, d in zip("AB", days)), **rules)
    assert verbalize(group, make_rules(**rules).rules["r"]) == text


# --- no decisions -----------------------------------------------------------------------------------

def test_teams_without_decisions():
    rules = {"r": rule("no_decisions", question="{team}?", group={**IDLE, "question": "{teams}??"})}
    group, = groups(team("A"), team("B", action(3)), team("C"), **rules)
    assert (group.teams, group.evidence) == (("A", "C"), {})
    assert verbalize_question(group, make_rules(**rules).rules["r"]) == "A and C??"
    assert groups(team("A"), team("B", action(3)), **rules) == []


# --- same category -----------------------------------------------------------------------------------

def mix(name, staffing, wellbeing):
    return team(name, *(action(d + 1) for d in range(staffing)),
                *(action(d + 1, "peer_support") for d in range(wellbeing)))


def test_category_group_compares_with_the_teams_outside_it():
    # wellbeing: A 2/3 (66.7%), B 3/4 (75%), C 1/4, D 0
    rules = {"r": rule("category_outlier", min_difference=30, group=CATEGORY)}
    group = next(f for f in groups(mix("A", 1, 2), mix("B", 1, 3), mix("C", 3, 1), mix("D", 4, 0), **rules)
                 if f.params == {"category": "Staff wellbeing"})
    assert group.teams == ("A", "B")
    # 66.7 is rounded down: "at least 67%" would be false. The others: median of 25 and 0, rounded
    assert group.evidence == {"min_share": 66, "others_share": 13}


def test_category_group_needs_two_other_teams():
    teams = mix("A", 1, 4), mix("B", 1, 4), mix("C", 4, 0)
    result = facts(*teams, r=rule("category_outlier", min_difference=30, group=CATEGORY))
    assert [f.teams for f in result if f.params["category"] == "Staff wellbeing"] == [("A",), ("B",)]


# --- settings ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind, group", [
    ("quiet_period", {**QUIET, "min_overlap": 0}),
    ("quiet_period", {**QUIET, "min_overlap": 1.1}),
    ("quiet_period", {**QUIET, "min_common_days": 0}),
    ("quiet_period", {**QUIET, "min_teams": 1}),
    ("quiet_period", {**QUIET, "importance": 2}),  # the rule has 3
    ("quiet_period", {**QUIET, "template": "{team}"}),  # {teams}
    ("quiet_period", {**QUIET, "question": "{length}?"}),
    ("quiet_period", {**QUIET, "typo": 1}),
    ("quiet_period", LATE),  # the settings of another kind
    ("first_decision", {**LATE, "template_same_day": "{day}"}),
    ("top_category", IDLE),  # cannot be grouped
])
def test_invalid_group_settings(kind, group):
    with pytest.raises(ValidationError):
        make_rules(r=rule(kind, group=group))


def test_without_group_settings_there_are_no_groups():
    assert groups(quiet("A", 100, 150), quiet("B", 100, 150), q=rule()) == []


# --- all teams together ---------------------------------------------------------------------------------

def started(*days, max_fraction=0.15) -> list[dict]:
    teams = [team(name, *([action(day)] if day else [])) for name, day in zip("ABC", days)]
    return [f.evidence for f in facts(*teams, r=rule("all_started", max_fraction=max_fraction))]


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
    f, = facts(mix("A", 1, 4), mix("B", 3, 1), team("C"), **rules)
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
    assert facts(*teams, r=rule("top_category")) == []


def test_top_category_leaves_out_non_decisions():
    a = team("A", *(action(d, "unlock_hr_charts") for d in range(1, 6)), action(9))
    f, = facts(a, team("B"), team("C"), r=rule("top_category"))
    assert (f.params["category"], f.evidence["decisions"]) == ("Staffing", 1)


def test_rules_about_all_teams_cannot_name_a_team():
    with pytest.raises(ValidationError, match="team"):
        make_rules(r=rule("top_category", template="{team}"))
