"""The rule kind phase_focus (most decisions of a phase on one category), and its groups."""

import pytest
from pydantic import ValidationError

from apollo_debrief.models import Section
from apollo_debrief.report.verbalize import verbalize
from builders import action, facts, make_rules, rule, team

STAFFING, WELLBEING, UNKNOWN = "hire_doctor", "peer_support", "buy_helicopter"
GROUP = {"template": "{teams}: {category} in {phase}"}


def chose(name, first_day, staffing, wellbeing=0, unknown=0, **extra):
    """A team with this many decisions of each kind, one per day from first_day."""
    types = [STAFFING] * staffing + [WELLBEING] * wellbeing + [UNKNOWN] * unknown
    return team(name, *(action(first_day + i, t) for i, t in enumerate(types)), **extra)


def focus(*teams, **settings) -> list[tuple]:
    """(section, category, its decisions, all decisions in the phase) of every fact."""
    return [(f.section, f.params["category"], f.evidence["category_decisions"], f.evidence["phase_decisions"])
            for f in facts(*teams, r=rule("phase_focus", **settings)).facts]


def test_phase_focus_evidence_and_sentence():
    template = "{team}: {category_decisions} of {phase_decisions} in {phase}, {category}"
    rules = {"r": rule("phase_focus", template=template)}
    t = team("A", action(10), action(300), action(310, "hire_nurse"), action(320), action(330, WELLBEING))
    f, = facts(t, **rules).facts
    assert f.evidence == {"category_decisions": 3, "phase_decisions": 4, "non_decision_actions": 0}
    assert f.params == {"category": "Staffing", "phase": "the final stretch"}
    assert (f.section, f.days, f.magnitude) == (Section.FINAL, (292, 364), 3)
    assert verbalize(f, make_rules(**rules).rules["r"]) == "A: 3 of 4 in the final stretch, Staffing"


@pytest.mark.parametrize("first_day, staffing, wellbeing, expected", [
    (1, 3, 2, [(Section.OPENING, "Staffing", 3, 5)]),  # exactly 60%
    (1, 4, 3, []),  # 57%
    (1, 2, 0, []),  # too few
    (56, 4, 0, [(Section.MIDDLE, "Staffing", 4, 4)]),
    (56, 3, 0, []),  # the middle game needs 4
    (292, 1, 3, [(Section.FINAL, "Staff wellbeing", 3, 4)]),
])
def test_share_and_count(first_day, staffing, wellbeing, expected):
    assert focus(chose("A", first_day, staffing, wellbeing)) == expected


def test_each_phase_has_its_own_minimums():
    t = team("A", *(action(d) for d in (1, 2, 300, 301)), action(3, WELLBEING), action(302, WELLBEING))  # 2 of 3 twice
    count = {"opening": 2, "middle": 2, "final": 2}
    assert [s for s, *_ in focus(t, min_count=count)] == [Section.OPENING, Section.FINAL]
    assert [s for s, *_ in focus(t, min_count={**count, "opening": 3})] == [Section.FINAL]
    share = {"opening": 60, "middle": 60, "final": 70}
    assert [s for s, *_ in focus(t, min_count=count, min_share=share)] == [Section.OPENING]


def test_only_phases_played_to_the_end():
    assert focus(chose("A", 292, 3, current_day=363)) == []
    assert focus(chose("A", 1, 3, current_day=100)) == [(Section.OPENING, "Staffing", 3, 3)]


def test_unknown_actions_count_in_the_total_but_are_no_focus():
    assert focus(chose("A", 1, 0, unknown=3)) == []
    assert focus(chose("A", 1, 3, unknown=1)) == [(Section.OPENING, "Staffing", 3, 4)]
    assert focus(chose("A", 1, 3, unknown=3)) == []


def test_non_decisions_do_not_change_the_share():
    unlocks = [action(d, "unlock_hr_charts") for d in range(1, 9)]
    assert focus(team("A", action(1), action(2), action(3), *unlocks)) == [(Section.OPENING, "Staffing", 3, 3)]


# --- groups -----------------------------------------------------------------------------------

def test_group_of_the_same_category_in_the_same_phase():
    rules = {"r": rule("phase_focus", group=GROUP)}
    group = facts(chose("A", 292, 5), chose("B", 300, 3, 1), **rules).facts[0]
    assert (group.teams, group.section, group.evidence, group.magnitude) == (("A", "B"), Section.FINAL, {}, 3)
    assert [f.evidence["category_decisions"] for f in group.members] == [5, 3]
    assert verbalize(group, make_rules(**rules).rules["r"]) == "A and B: Staffing in the final stretch"


@pytest.mark.parametrize("other", [chose("B", 292, 0, 3), chose("B", 1, 3), chose("B", 292, 2)])
def test_other_category_phase_or_no_focus_is_not_grouped(other):
    assert not any(f.members for f in facts(chose("A", 292, 3), other, r=rule("phase_focus", group=GROUP)).facts)


# --- settings ---------------------------------------------------------------------------------

@pytest.mark.parametrize("bad", [
    {"min_share": 60},
    {"min_share": {"opening": 60, "middle": 60}},  # a phase is missing
    {"min_share": {"opening": 50, "middle": 60, "final": 60}},
    {"min_share": {"opening": 60, "middle": 60, "final": 101}},
    {"min_count": {"opening": 1, "middle": 4, "final": 3}},
    {"template": "{share}"},
    {"group": {"template": "{teams}: {category_decisions}"}},  # the teams' own counts differ
])
def test_invalid_settings(bad):
    with pytest.raises(ValidationError):
        make_rules(r=rule("phase_focus", **bad))
