"""Which facts are picked for the report."""

from apollo_debrief.models import Fact, Section
from apollo_debrief.report.select import select_facts
from builders import fact


def select(facts: list[Fact], max_per_section: int, max_per_topic: dict[str, int] | None = None):
    """select_facts with the same limit for every section."""
    return select_facts(facts, {section: max_per_section for section in Section}, max_per_topic)


def test_select_takes_the_first_facts_in_order():
    a, b, c = fact("A"), fact("B"), fact("C")
    assert select([a, b, c], 2)[Section.OPENING] == [a, b]


def test_select_one_fact_per_team_and_the_next_team_moves_up():
    first, second, other = fact("A", rule_id="x"), fact("A", rule_id="y"), fact("B")
    assert select([first, second, other], 2)[Section.OPENING] == [first, other]


def test_select_same_team_in_different_sections():
    opening, final = fact("A"), fact("A", section=Section.FINAL)
    selected = select([opening, final], 1)
    assert selected[Section.OPENING] == [opening]
    assert selected[Section.FINAL] == [final]


def test_select_a_team_twice_if_one_of_the_facts_is_about_several_teams():
    own, own_2, pair, pair_2 = fact("A"), fact("A", rule_id="x"), fact("A", "B"), fact("A", "C")
    assert select([own, own_2], 3)[Section.OPENING] == [own]
    assert select([own, pair], 3)[Section.OPENING] == [own, pair]
    assert select([pair, own], 3)[Section.OPENING] == [pair, own]
    assert select([pair, pair_2], 3)[Section.OPENING] == [pair, pair_2]


def test_select_a_team_never_three_times():
    pairs = [fact("A", other) for other in "BCD"]
    assert select(pairs, 3)[Section.OPENING] == pairs[:2]
    assert select([fact("A"), *pairs], 4)[Section.OPENING] == [fact("A"), pairs[0]]


def test_select_never_the_same_fact_twice():
    pair = fact("A", "B")
    assert select([pair], 3)[Section.OPENING] == [pair]


def test_select_team_with_one_possible_section_comes_before_more_important_facts():
    busy = fact("A", section=Section.MIDDLE, importance=5)
    only = fact("B", section=Section.MIDDLE, importance=1)
    final = fact("A", section=Section.FINAL)
    selected = select([busy, only, final], 1)
    assert selected[Section.MIDDLE] == [only]
    assert selected[Section.FINAL] == [final]


def test_select_counts_sections_not_facts():
    # A has more facts than B, but all in one section; B can also go into the final stretch
    a1, a2, a3 = (fact("A", section=Section.MIDDLE, rule_id=r) for r in "xyz")
    b_middle = fact("B", section=Section.MIDDLE, importance=5)
    b_final = fact("B", section=Section.FINAL)
    selected = select([b_middle, a1, a2, a3, b_final], 1)
    assert selected[Section.MIDDLE] == [a1]
    assert selected[Section.FINAL] == [b_final]


def test_select_covers_a_team_with_its_most_important_fact():
    minor = fact("A", importance=2)
    major = fact("A", section=Section.FINAL, importance=4)
    other = fact("B", importance=1)
    selected = select([minor, other, major], 1)
    assert selected[Section.OPENING] == [other]  # A is already in the final stretch
    assert selected[Section.FINAL] == [major]


def test_select_fills_the_free_places_by_importance():
    a_final = fact("A", section=Section.FINAL, importance=5)
    b_final = fact("B", section=Section.FINAL, importance=5)
    a_opening = fact("A", importance=4)
    b_opening = fact("B", importance=3)
    selected = select([a_opening, b_opening, a_final, b_final], 2)
    assert selected[Section.FINAL] == [a_final, b_final]
    assert selected[Section.OPENING] == [a_opening, b_opening]
    assert select([a_opening, b_opening], 1)[Section.OPENING] == [a_opening]


def test_select_keeps_the_given_order_in_a_section():
    # B is covered first (one section only), but A's fact is more important
    a_opening = fact("A", importance=5)
    b_opening = fact("B", importance=1)
    a_final = fact("A", section=Section.FINAL)
    assert select([a_opening, b_opening, a_final], 2)[Section.OPENING] == [a_opening, b_opening]


def test_select_fact_about_several_teams_covers_all_of_them():
    pair = fact("A", "B", importance=5)
    a_final = fact("A", section=Section.FINAL)
    b_final = fact("B", section=Section.FINAL)
    c_final = fact("C", section=Section.FINAL)
    selected = select([pair, a_final, b_final, c_final], 1)
    assert selected[Section.OPENING] == [pair]
    assert selected[Section.FINAL] == [c_final]


def group(*members, section=Section.OPENING, importance=3) -> Fact:
    return fact(*(t for m in members for t in m.teams), section=section, importance=importance, members=members)


def test_select_never_uses_a_group_with_its_members():
    a, b = fact("A", section=Section.MIDDLE), fact("B", section=Section.FINAL)
    pair = group(a, b, section=Section.FINAL)
    selected = select([a, pair, b], 3)
    assert selected[Section.FINAL] == [pair]  # goes before its members, even in a later section
    assert selected[Section.MIDDLE] == []


def test_select_never_uses_the_same_days_of_a_team_twice():
    longest = fact("A", days=(200, 364), section=Section.MIDDLE, rule_id="longest", importance=5)
    end = fact("A", days=(200, 364), section=Section.FINAL, rule_id="end")
    earlier = fact("A", days=(20, 60), rule_id="end")
    other = fact("B", days=(200, 364), section=Section.FINAL, rule_id="end")
    selected = select([earlier, longest, end, other], 3)
    assert selected == {Section.OPENING: [earlier], Section.MIDDLE: [longest], Section.FINAL: [other],
                        Section.COMPARE: []}
    # also inside a group (which goes first here, because it is the only fact about B)
    pair = group(end, other, section=Section.FINAL)
    selected = select([longest, pair], 3)
    assert (selected[Section.MIDDLE], selected[Section.FINAL]) == ([], [pair])


def test_select_uses_the_members_if_the_group_does_not_fit():
    a, b = fact("A"), fact("B")
    pair = group(a, b)
    major = [fact("A", "C", importance=5), fact("A", "D", importance=5)]  # no room for A in a third fact
    assert select([*major, pair, a, b], 4)[Section.OPENING] == [*major, b]


def test_select_fact_about_all_teams_blocks_no_team():
    everyone = fact(rule_id="all", all_teams=True, importance=5, magnitude=0)
    a, b = fact("A"), fact("B")
    assert select([everyone, a, b], 3)[Section.OPENING] == [everyone, a, b]
    assert select([everyone, a, b], 2)[Section.OPENING] == [a, b]  # teams are covered first


# --- topics -----------------------------------------------------------------------------------

def quiet(name, **fields):
    return fact(name, rule_id=f"quiet_{name}", topic="quiet", **fields)


def test_topic_limit_leaves_the_place_to_another_fact():
    a, b, other = quiet("A", importance=5), quiet("B", importance=5), fact("C", importance=1)
    b_final = fact("B", section=Section.FINAL)
    facts = [a, b, other, b_final]
    assert select(facts, 2)[Section.OPENING] == [a, other]  # C has no other place
    assert select(facts, 3)[Section.OPENING] == [a, b, other]
    assert select(facts, 3, {"quiet": 1})[Section.OPENING] == [a, other]
    assert select(facts, 3, {"quiet": 2})[Section.OPENING] == [a, b, other]


def test_topic_limit_is_per_section_and_topic():
    a, a_final = quiet("A"), quiet("A", section=Section.FINAL)
    b = fact("B", topic="busy")
    selected = select([a, b, a_final], 3, {"quiet": 1, "busy": 1})
    assert (selected[Section.OPENING], selected[Section.FINAL]) == ([a, b], [a_final])


def test_a_team_with_no_other_fact_may_go_over_the_topic_limit():
    a, b = quiet("A"), quiet("B")
    assert select([a, b], 3, {"quiet": 1})[Section.OPENING] == [a, b]
    # but not over the limit of the section, and other teams go first
    c = fact("C", importance=1)
    assert select([a, b, c], 2, {"quiet": 1})[Section.OPENING] == [a, c]


def test_the_places_of_a_topic_are_for_its_most_important_facts():
    longest = quiet("A", section=Section.MIDDLE, importance=5)
    shorter = quiet("B", section=Section.MIDDLE, importance=4)
    a_opening, a_final, b_final = fact("A"), fact("A", section=Section.FINAL), fact("B", section=Section.FINAL)
    # B fits into fewer sections, so it is covered first, but not with the place of the longest one
    selected = select([a_opening, longest, shorter, a_final, b_final], 3, {"quiet": 1})
    assert (selected[Section.MIDDLE], selected[Section.FINAL]) == ([longest], [a_final, b_final])


def test_an_unused_place_of_a_topic_goes_to_its_next_fact():
    major = fact("A", importance=5)
    first, second = quiet("A", importance=4), quiet("B", importance=3)  # A already has a fact there
    assert select([major, first, second], 3, {"quiet": 1})[Section.OPENING] == [major, second]


def test_facts_without_a_topic_have_no_limit():
    facts = [fact(name) for name in "ABC"]
    assert select(facts, 3, {"quiet": 1})[Section.OPENING] == facts


def test_select_without_facts_has_every_section():
    assert select([], 3) == {s: [] for s in Section}


def test_each_section_has_its_own_limit():
    opening, final = [fact(t) for t in "ABC"], [fact(t, section=Section.FINAL) for t in "ABC"]
    limits = {Section.OPENING: 1, Section.MIDDLE: 1, Section.FINAL: 3, Section.COMPARE: 1}
    selected = select_facts(opening + final, limits)
    assert [len(selected[s]) for s in Section] == [1, 0, 3, 0]


def test_facts_about_all_teams_come_first_in_their_section():
    a, b = fact("A", importance=4), fact("B", importance=4)
    everyone = fact(importance=2).model_copy(update={"all_teams": True})
    assert select([a, b, everyone], 3)[Section.OPENING] == [everyone, a, b]
    assert select([a, b, everyone], 2)[Section.OPENING] == [a, b]  # only the order changes, not what is picked
