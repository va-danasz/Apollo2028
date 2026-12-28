"""The rule kinds about when teams acted: first_decision, no_decisions, quiet_period, longest_quiet_period,
busy_period and steady_pace."""

import pytest
from pydantic import ValidationError

from apollo_debrief.models import PhaseName, Section
from builders import action, facts, make_rules, quiet_for, rule, team

O, M, F = PhaseName.OPENING, PhaseName.MIDDLE, PhaseName.FINAL


def found(result) -> list[tuple]:
    return [(f.rule_id, f.teams, f.section, f.evidence) for f in result.facts]


# --- first_decision ----------------------------------------------------------------------------

def test_first_decision_after_the_threshold():
    # min_fraction 0.05 of 364 = day 18: a first decision on day 19 counts, on day 18 it does not
    result = facts(team("Late", action(19)), team("OnTime", action(18)), team("None"),
                   late=rule("first_decision", min_fraction=0.05))
    assert found(result) == [("late", ("Late",), Section.OPENING, {"first_decision_day": 19, "non_decision_actions": 0})]
    assert result.facts[0].phases == (O,)  # its days are 1-18, the quiet days before the decision


def test_first_decision_ignores_non_decisions():
    result = facts(team("A", action(1, "unlock_hr_charts"), action(100)), late=rule("first_decision"))
    assert result.facts[0].evidence == {"first_decision_day": 100, "non_decision_actions": 1}
    assert result.facts[0].params == {"non_decision_labels": "HR Charts", "non_decision_categories": "Dashboard unlocks"}
    assert result.facts[0].phases == (O, M)


def test_first_decision_on_day_one_never_counts():
    """A tiny fraction rounds to day 0; a decision on day 1 still is not late."""
    assert facts(team("A", action(1)), late=rule("first_decision", min_fraction=0.001)).facts == []


def test_first_decision_with_section_by_days():
    result = facts(team("A", action(200)), late=rule("first_decision", section="by_days"))
    assert result.facts[0].section == Section.MIDDLE  # days 1-199: 55 opening, 144 middle


# --- no_decisions --------------------------------------------------------------------------

def test_no_decisions():
    result = facts(team("Idle"), team("Dashboard", action(1, "unlock_hr_charts")), team("Busy", action(5)),
                   idle=rule("no_decisions"))
    assert found(result) == [("idle", ("Idle",), Section.OPENING, {}),
                             ("idle", ("Dashboard",), Section.OPENING, {})]
    assert result.facts[0].phases == ()


def test_no_decisions_works_without_game_length():
    result = facts(team("Idle", current_day=None), simulation_days=None, idle=rule("no_decisions"))
    assert len(result.facts) == 1
    assert result.issues == []


# --- quiet_period ------------------------------------------------------------------------------

def test_quiet_period_between_decisions():
    result = facts(team("A", action(10), action(60), action(300)),  # between: 11-59 (49), 61-299 (239)
                   quiet=rule("quiet_period", min_length_days=49))
    assert found(result) == [  # report order: the opening fact first
        ("quiet", ("A",), Section.OPENING, {"first_quiet_day": 11, "last_quiet_day": 59, "length": 49,
                                            "non_decision_actions": 0}),
        ("quiet", ("A",), Section.MIDDLE, {"first_quiet_day": 61, "last_quiet_day": 299, "length": 239,
                                            "non_decision_actions": 0}),
    ]
    assert [f.phases for f in result.facts] == [(O, M), (M, F)]
    longer = facts(team("A", action(10), action(60), action(300)), quiet=rule(min_length_days=50))
    assert [f.evidence["length"] for f in longer.facts] == [239]


def test_quiet_period_gap_kinds():
    t = team("A", action(100), action(200))  # before: 1-99, between: 101-199, after: 201-364
    assert [f.evidence["first_quiet_day"] for f in facts(t, q=rule(min_length_days=1)).facts] == [101]
    kinds = ["before_first", "after_last"]
    assert sorted(f.evidence["first_quiet_day"] for f in facts(t, q=rule(gap_kinds=kinds)).facts) == [1, 201]


def test_quiet_end_only_for_teams_that_played_to_the_end():
    rules = {"end": rule(gap_kinds=["after_last"], min_length_days=10)}
    assert len(facts(team("A", action(100)), **rules).facts) == 1
    assert facts(team("Stopped", action(100), current_day=300), **rules).facts == []


def test_span_policy_is_used():
    t = team("A", action(281), action(309))  # quiet 282-308: 10 middle, 17 final
    assert facts(t, q=rule(min_length_days=20)).facts[0].section == Section.FINAL
    assert facts(t, q=rule(min_length_days=20, span_policy="start")).facts[0].section == Section.MIDDLE


def test_quiet_period_with_fixed_section():
    result = facts(team("A", action(281), action(309)), q=rule(section="compare", min_length_days=20))
    assert result.facts[0].section == Section.COMPARE
    assert result.facts[0].phases == (M, F)  # phases are still computed


# --- longest_quiet_period ----------------------------------------------------------------------

def longest(*teams, **settings) -> list[tuple]:
    return [(f.teams, f.evidence["first_quiet_day"], f.evidence["last_quiet_day"], f.evidence["length"])
            for f in facts(*teams, r=rule("longest_quiet_period", **settings)).facts]


def test_longest_quiet_period():
    f, = facts(quiet_for("A", 40), quiet_for("B", 146), quiet_for("C", 106), r=rule("longest_quiet_period")).facts
    assert f.teams == ("B",) and f.days == (11, 156) and f.section == Section.MIDDLE
    assert f.evidence == {"first_quiet_day": 11, "last_quiet_day": 156, "length": 146, "non_decision_actions": 0}


def test_longest_quiet_period_limits():
    teams = quiet_for("A", 80), quiet_for("B", 60)
    assert longest(*teams, min_length_days=80, min_lead_days=20) == [(("A",), 11, 90, 80)]
    assert longest(*teams, min_length_days=81) == []
    assert longest(*teams, min_lead_days=21) == []
    assert longest(quiet_for("A", 80), quiet_for("B", 80), min_lead_days=1) == []  # no single longest one


def test_longest_is_compared_with_every_kind_of_quiet_period():
    late, stops = team("Late", *(action(d) for d in range(200, 365, 10))), team("Quiet end", action(1), action(150))
    assert longest(quiet_for("A", 146), late) == [(("Late",), 1, 199, 199)]
    assert longest(quiet_for("A", 146), stops) == [(("Quiet end",), 151, 364, 214)]


def test_longest_ignores_the_days_after_a_team_stopped_playing():
    stopped = team("Stopped", action(1), action(5), current_day=250)  # days 6-250 without a decision
    assert longest(quiet_for("A", 100), stopped) == [(("A",), 11, 110, 100)]


def test_no_longest_quiet_period_if_no_team_had_a_quiet_day():
    every_day = [action(d) for d in range(1, 365)]
    assert longest(team("A", *every_day), team("B", *every_day), min_length_days=1, min_lead_days=1) == []


def test_no_longest_quiet_period_without_a_fair_comparison():
    assert longest(quiet_for("A", 146)) == []
    assert longest(quiet_for("A", 146), team("Idle")) == []  # Idle was quiet all game


# --- busy_period ---------------------------------------------------------------------------

def busy(*days, **settings) -> list[tuple]:
    found = facts(team("A", *(action(d) for d in days)), r=rule("busy_period", **settings)).facts
    return [(f.evidence["first_busy_day"], f.evidence["last_busy_day"], f.evidence["decisions_in_period"])
            for f in found]


def test_busy_period_evidence_and_section():
    f, = facts(team("A", action(5), action(100), action(110), action(110), action(200)), r=rule("busy_period")).facts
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
    assert facts(t, r=rule("busy_period")).facts == []


# --- steady_pace -------------------------------------------------------------------------------

def every(name, step, first=1, **extra):
    """A team with a decision every `step` days from day `first` to the end of the game."""
    return team(name, *(action(d) for d in range(first, 365, step)), **extra)


def steady(*teams, **settings) -> list[tuple]:
    return [(f.teams, f.evidence["longest_quiet_days"])
            for f in facts(*teams, r=rule("steady_pace", **settings)).facts]


def test_steady_pace():
    f, = facts(every("A", 28), r=rule("steady_pace")).facts  # days 1, 29 ... 337: 27 quiet days each time
    assert (f.teams, f.section, f.evidence, f.days) == (("A",), Section.COMPARE, {"longest_quiet_days": 27}, None)


def test_max_quiet_days_is_included():
    assert steady(every("A", 28), max_quiet_days=27) == [(("A",), 27)]
    assert steady(every("A", 28), max_quiet_days=26) == []


def test_days_before_the_first_and_after_the_last_decision_count():
    assert steady(every("Late", 10, first=32)) == []  # 31 quiet days
    assert steady(team("Quiet end", *(action(d) for d in range(1, 334, 10)))) == []  # last decision on day 331


@pytest.mark.parametrize("other", [
    team("Idle"),
    team("Dashboard", *(action(d, "unlock_hr_charts") for d in range(1, 365, 10))),
    team("Stopped", *(action(d) for d in range(1, 300, 10)), current_day=300),
])
def test_teams_that_cannot_be_steady(other):
    assert steady(other) == []


def test_the_steadiest_team_comes_first_and_the_group_has_the_longest_quiet_period():
    teams = every("A", 28), every("B", 10), every("C", 60)
    assert steady(*teams) == [(("B",), 9), (("A",), 27)]
    group = {"template": "{teams}: {longest_quiet_days}"}
    assert steady(*teams, group=group)[0] == (("A", "B"), 27)
    assert len(steady(*teams, group={**group, "min_teams": 3})) == 2


# --- settings ----------------------------------------------------------------------------------

@pytest.mark.parametrize("kind, bad", [
    ("busy_period", {"window_days": 0}),
    ("busy_period", {"min_decisions": 1}),
    ("busy_period", {"template": "{category}"}),
    ("steady_pace", {"max_quiet_days": 0}),
    ("steady_pace", {"section": "by_days"}),
    ("longest_quiet_period", {"min_length_days": 0}),
    ("longest_quiet_period", {"min_lead_days": 0}),
])
def test_invalid_settings(kind, bad):
    with pytest.raises(ValidationError):
        make_rules(r=rule(kind, **bad))
