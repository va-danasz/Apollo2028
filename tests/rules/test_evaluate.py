"""The Rules step: sections and phases of facts, skipped rules, fact order."""

import pytest
from pydantic import ValidationError

from apollo_debrief.features.compute import compute_features
from apollo_debrief.phases import make_phases
from apollo_debrief.issues import IssueCode, Severity
from apollo_debrief.models import Fact, PhaseName, Section
from apollo_debrief.rules.evaluate import (
    days_per_phase,
    evaluate_rules,
    non_decisions_on,
    phases_of,
    section_by_days,
)
from apollo_debrief.rules.base import SpanPolicy
from builders import action, codes, facts, make_catalog, make_config, make_rules, rule, session, team

O, M, F = PhaseName.OPENING, PhaseName.MIDDLE, PhaseName.FINAL
PHASES = make_phases(364, make_config().phases)  # opening 1-55, middle 56-291, final 292-364


# --- phases of a day range -------------------------------------------------------------------

def test_days_per_phase():
    assert days_per_phase((50, 300), PHASES) == {O: 6, M: 236, F: 9}
    assert days_per_phase((60, 60), PHASES) == {O: 0, M: 1, F: 0}


@pytest.mark.parametrize("days, expected", [
    ((1, 55), (O,)), ((55, 56), (O, M)), ((282, 308), (M, F)), ((40, 300), (O, M, F)),
    ((400, 410), (F,)),  # outside the game: the nearest phase
])
def test_phases_of(days, expected):
    assert phases_of(days, PHASES) == expected


@pytest.mark.parametrize("days, policy, expected", [
    ((282, 308), SpanPolicy.MAJORITY, Section.FINAL),  # 10 middle, 17 final
    ((282, 308), SpanPolicy.START, Section.MIDDLE),
    ((282, 308), SpanPolicy.END, Section.FINAL),
    ((16, 56), SpanPolicy.MAJORITY, Section.OPENING),  # 40 opening, 1 middle
    ((283, 300), SpanPolicy.MAJORITY, Section.MIDDLE),  # 9 middle, 9 final: tie goes to the earlier phase
    ((400, 410), SpanPolicy.MAJORITY, Section.FINAL),
])
def test_section_by_days(days, policy, expected):
    assert section_by_days(days, PHASES, policy) == expected


# --- actions that are not decisions, on the days of a fact ----------------------------------------

def test_non_decisions_inside_a_quiet_period_are_counted_and_named():
    t = team("A", action(10), action(50, "unlock_hr_charts"), action(60, "unlock_hr_charts"),
             action(70, "buy_unknown_thing"), action(100))  # an unknown type counts as a decision
    result = facts(t, quiet=rule(min_length_days=20))
    assert [(f.evidence["first_quiet_day"], f.evidence["non_decision_actions"], f.params) for f in result.facts] == [
        (11, 2, {"non_decision_labels": "HR Charts", "non_decision_categories": "Dashboard unlocks"}),
        (71, 0, {}),
    ]


def test_non_decisions_on_the_edges_of_the_days_count():
    t = compute_features(session(team("A", action(5, "unlock_hr_charts"), action(9, "unlock_hr_charts"),
                                      action(10, "unlock_hr_charts"))), make_catalog(), make_config()).teams[0]
    assert non_decisions_on((5, 9), t, make_catalog())[0] == 2
    assert non_decisions_on((6, 8), t, make_catalog()) == (0, {})


def test_non_decision_names_in_order_of_first_purchase():
    catalog = make_catalog()
    t = compute_features(session(team("A")), catalog, make_config()).teams[0]
    t = t.model_copy(update={"non_decisions": [
        action(3, "unlock_hr_charts").model_copy(update={"label": "B view"}),
        action(4, "unlock_hr_charts").model_copy(update={"label": "A view"}),
        action(5, "unlock_hr_charts").model_copy(update={"label": "B view"}),
    ]})
    assert non_decisions_on((1, 10), t, catalog) == (3, {"non_decision_labels": "B view and A view",
                                                         "non_decision_categories": "Dashboard unlocks"})


def test_kinds_without_days_have_no_non_decision_evidence():
    result = facts(team("A", action(1, "unlock_hr_charts")), idle=rule("no_decisions"))
    assert result.facts[0].evidence == {}
    assert result.facts[0].params == {}


# --- game length unknown -----------------------------------------------------------------------

def test_rules_needing_the_game_length_are_skipped_with_a_warning():
    features = compute_features(session(team("A", action(30), action(200))), make_catalog(), make_config())
    features = features.model_copy(update={"simulation_days": None, "phases": []})  # as if it were unknown
    result = evaluate_rules(features, make_rules(late=rule("first_decision"), quiet=rule("quiet_period"),
                                                 fixed=rule("quiet_period", section="middle")), make_catalog())
    assert codes(result.issues) == [IssueCode.RULE_SKIPPED, IssueCode.RULE_SKIPPED]
    assert result.issues[0].severity == Severity.WARNING
    assert "'late'" in result.issues[0].message and "'quiet'" in result.issues[1].message
    # a fixed-section quiet period still works, but its facts have no phases
    assert [(f.rule_id, f.phases) for f in result.facts] == [("fixed", ())]


# --- order and the Fact model --------------------------------------------------------------------

def test_facts_are_ordered_by_section_importance_magnitude_rule_and_team():
    result = facts(
        team("B", action(30), action(200)),  # late start 30; quiet 31-199 (169, middle)
        team("A", action(40), action(100)),  # late start 40; quiet 41-99 (59, middle)
        team("C"),
        quiet=rule(min_length_days=50, importance=3),
        late=rule("first_decision", importance=3),
        idle=rule("no_decisions", section="final", importance=5),
        also_late=rule("first_decision", importance=3),
    )
    assert [(f.section, f.rule_id, f.teams[0]) for f in result.facts] == [
        (Section.OPENING, "also_late", "A"),  # day 40 > day 30
        (Section.OPENING, "late", "A"),
        (Section.OPENING, "also_late", "B"),
        (Section.OPENING, "late", "B"),
        (Section.MIDDLE, "quiet", "B"),  # 169 days
        (Section.MIDDLE, "quiet", "A"),  # 59 days
        (Section.FINAL, "idle", "C"),
    ]


def test_importance_before_magnitude():
    result = facts(team("A", action(100)), team("B", action(30)),
                   low=rule("first_decision", importance=1), high=rule("first_decision", importance=4))
    assert [(f.rule_id, f.teams[0]) for f in result.facts] == [("high", "A"), ("high", "B"), ("low", "A"),
                                                               ("low", "B")]


def test_facts_are_reproducible():
    teams = [team(n, action(d), action(d + 60)) for n, d in [("X", 30), ("Y", 30), ("Z", 50)]]
    first = facts(*teams, q=rule(min_length_days=21), late=rule("first_decision"))
    assert first == facts(*teams, q=rule(min_length_days=21), late=rule("first_decision"))


def test_fact_is_frozen_and_needs_a_team():
    fact = Fact(rule_id="r", section=Section.OPENING, teams=("A",), importance=3, magnitude=1, evidence={})
    with pytest.raises(ValidationError):
        fact.importance = 5
    with pytest.raises(ValidationError):
        Fact(rule_id="r", section=Section.OPENING, teams=(), importance=3, magnitude=1, evidence={})
    with pytest.raises(ValidationError):
        Fact(rule_id="r", section=Section.OPENING, teams=("A",), all_teams=True, importance=3, magnitude=1, evidence={})
