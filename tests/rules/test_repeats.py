"""The rule kind repeated_action (the same action several times within a phase), and its groups."""

import pytest
from pydantic import ValidationError

from apollo_debrief.features.compute import compute_features
from apollo_debrief.issues import IssueCode
from apollo_debrief.models import Section
from apollo_debrief.report.verbalize import verbalize
from apollo_debrief.rules.evaluate import evaluate_rules
from builders import action, codes, facts, make_catalog, make_config, make_rules, rule, session, team

GROUP = {"template": "{teams} {action_done} {min_times_each}x in {phase}"}


def on(name, *days, action_type="hire_doctor"):
    """A team that chose the action on these days."""
    return team(name, *(action(d, action_type) for d in days))


def repeats(*teams, **settings) -> list[tuple]:
    """(teams, first day, last day) of every fact; the counts are in the evidence test."""
    return [(f.teams, *f.days) for f in facts(*teams, r=rule("repeated_action", **settings)).facts]


def test_repeated_action_evidence_and_sentence():
    rules = {"r": rule("repeated_action", template="{team} {action_done} {times}x, {first_day}-{last_day}")}
    f, = facts(on("A", 10, 300, 320, 320, 350), **rules).facts  # day 10 is in the opening
    assert f.evidence == {"times": 4, "first_day": 300, "last_day": 350, "non_decision_actions": 0}
    assert f.params == {"action_done": "hired physicians"}
    assert f.section == Section.FINAL and f.magnitude == 4
    assert verbalize(f, make_rules(**rules).rules["r"]) == "A hired physicians 4x, 300-350"


@pytest.mark.parametrize("days, expected", [
    # opening 1-55: at least 3
    ((1, 30, 55), [(("A",), 1, 55)]),
    ((1, 55), []),
    ((1, 30, 56), []),  # day 56 is in the middle game
    # middle game 56-291: at least 4
    ((56, 100, 200, 291), [(("A",), 56, 291)]),
    ((56, 100, 200), []),
    ((56, 100, 200, 292), []),
    # final stretch 292-364: at least 3
    ((292, 300, 364), [(("A",), 292, 364)]),
    # in two phases
    ((1, 2, 3, 300, 301, 302), [(("A",), 1, 3), (("A",), 300, 302)]),
])
def test_each_phase_has_its_own_minimum(days, expected):
    assert repeats(on("A", *days)) == expected


def test_minimum_is_a_setting():
    assert repeats(on("A", 10, 20), min_count={"opening": 2, "middle": 4, "final": 3}) == [(("A",), 10, 20)]


def test_several_times_on_one_day_only_is_not_a_repetition():
    assert repeats(on("A", 43, 43, 43)) == []
    assert repeats(on("A", 43, 43, 44)) == [(("A",), 43, 44)]


def test_different_actions_are_not_added_together():
    assert repeats(team("A", action(1), action(2), action(3, "hire_nurse"))) == []


@pytest.mark.parametrize("action_type", ["unlock_hr_charts", "buy_helicopter"])  # not a decision; unknown
def test_actions_that_are_left_out(action_type):
    assert repeats(on("A", 10, 20, 30, action_type=action_type)) == []


def test_repeated_actions_need_the_game_length():
    features = compute_features(session(on("A", 1, 2, 3)), make_catalog(), make_config())
    features = features.model_copy(update={"simulation_days": None, "phases": []})
    result = evaluate_rules(features, make_rules(r=rule("repeated_action", section="opening")), make_catalog())
    assert result.facts == [] and codes(result.issues) == [IssueCode.RULE_SKIPPED]


# --- groups -----------------------------------------------------------------------------------

def test_group_has_the_least_count_and_the_phase():
    rules = {"r": rule("repeated_action", group=GROUP)}
    a, b = on("A", 10, 20, 30, 40), on("B", 5, 6, 7)
    group = facts(a, b, **rules).facts[0]
    assert (group.teams, group.section) == (("A", "B"), Section.OPENING)
    assert group.evidence == {"min_times_each": 3}  # no days: the teams' own days can differ
    assert group.params == {"action_done": "hired physicians", "phase": "the opening"}
    assert group.days == (5, 40)  # for the section only
    assert [f.teams for f in group.members] == [("A",), ("B",)]
    assert verbalize(group, make_rules(**rules).rules["r"]) == "A and B hired physicians 3x in the opening"


@pytest.mark.parametrize("other", [
    on("B", 10, 20, 30, action_type="hire_nurse"),  # another action
    on("B", 300, 310, 320),  # another phase
    on("B", 10, 20),  # not repeated often enough
])
def test_only_the_same_action_in_the_same_phase_is_grouped(other):
    assert not any(f.members for f in facts(on("A", 10, 20, 30), other, r=rule("repeated_action", group=GROUP)).facts)


def test_group_needs_min_teams():
    teams = on("A", 1, 2, 3), on("B", 1, 2, 3)
    assert not any(f.members for f in facts(*teams, r=rule("repeated_action", group={**GROUP, "min_teams": 3})).facts)


# --- settings ---------------------------------------------------------------------------------

@pytest.mark.parametrize("bad", [
    {"min_count": 3},
    {"min_count": {"opening": 3, "middle": 4}},  # a phase is missing
    {"min_count": {"opening": 1, "middle": 4, "final": 3}},
    {"min_count": {"opening": 3, "middle": 4, "final": 3, "end": 3}},
    {"template": "{category}"},
    {"group": {"template": "{teams}: {times}"}},  # the teams' own counts differ
    {"group": {"template": "{teams}: {first_day}"}},  # and so do their days
])
def test_invalid_settings(bad):
    with pytest.raises(ValidationError):
        make_rules(r=rule("repeated_action", **bad))
