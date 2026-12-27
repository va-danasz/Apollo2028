"""The Report step: which facts are picked, the sentences made from them, and the Markdown text."""

import pytest

from apollo_debrief.features.compute import compute_features
from apollo_debrief.models import Fact, Question, Report, ReportSection, Section, SessionFacts, Statement
from apollo_debrief.report.build import build_report
from apollo_debrief.report.markdown import SECTION_TITLES, escape, to_markdown
from apollo_debrief.report.select import select_facts
from apollo_debrief.report.verbalize import verbalize
from apollo_debrief.rules.evaluate import evaluate_rules
from apollo_debrief.rules.timing import QuietPeriodRule
from builders import action, make_catalog, make_config, make_rules, rule, session, team


def fact(*teams, section=Section.OPENING, rule_id="r", evidence=None, params=None,
         importance=3) -> Fact:
    return Fact(rule_id=rule_id, section=section, teams=teams or ("Alpha",), importance=importance, magnitude=1,
                evidence=evidence or {}, params=params or {})


# --- selection ------------------------------------------------------------------------------

def test_select_takes_the_first_facts_in_order():
    a, b, c = fact("A"), fact("B"), fact("C")
    assert select_facts([a, b, c], 2)[Section.OPENING] == [a, b]


def test_select_one_fact_per_team_and_the_next_team_moves_up():
    first, second, other = fact("A", rule_id="x"), fact("A", rule_id="y"), fact("B")
    assert select_facts([first, second, other], 2)[Section.OPENING] == [first, other]


def test_select_same_team_in_different_sections():
    opening, final = fact("A"), fact("A", section=Section.FINAL)
    selected = select_facts([opening, final], 1)
    assert selected[Section.OPENING] == [opening]
    assert selected[Section.FINAL] == [final]


def test_select_fact_about_several_teams():
    single, pair, free = fact("A"), fact("A", "B"), fact("B")
    # the skipped pair does not block B
    assert select_facts([single, pair, free], 3)[Section.OPENING] == [single, free]
    assert select_facts([pair, single, free], 3)[Section.OPENING] == [pair]


def test_select_team_with_one_possible_section_comes_before_more_important_facts():
    busy = fact("A", section=Section.MIDDLE, importance=5)
    only = fact("B", section=Section.MIDDLE, importance=1)
    final = fact("A", section=Section.FINAL)
    selected = select_facts([busy, only, final], 1)
    assert selected[Section.MIDDLE] == [only]
    assert selected[Section.FINAL] == [final]


def test_select_counts_sections_not_facts():
    # A has more facts than B, but all in one section; B can also go into the final stretch
    a1, a2, a3 = (fact("A", section=Section.MIDDLE, rule_id=r) for r in "xyz")
    b_middle = fact("B", section=Section.MIDDLE, importance=5)
    b_final = fact("B", section=Section.FINAL)
    selected = select_facts([b_middle, a1, a2, a3, b_final], 1)
    assert selected[Section.MIDDLE] == [a1]
    assert selected[Section.FINAL] == [b_final]


def test_select_covers_a_team_with_its_most_important_fact():
    minor = fact("A", importance=2)
    major = fact("A", section=Section.FINAL, importance=4)
    other = fact("B", importance=1)
    selected = select_facts([minor, other, major], 1)
    assert selected[Section.OPENING] == [other]  # A is already in the final stretch
    assert selected[Section.FINAL] == [major]


def test_select_fills_the_free_places_by_importance():
    a_final = fact("A", section=Section.FINAL, importance=5)
    b_final = fact("B", section=Section.FINAL, importance=5)
    a_opening = fact("A", importance=4)
    b_opening = fact("B", importance=3)
    selected = select_facts([a_opening, b_opening, a_final, b_final], 2)
    assert selected[Section.FINAL] == [a_final, b_final]
    assert selected[Section.OPENING] == [a_opening, b_opening]
    assert select_facts([a_opening, b_opening], 1)[Section.OPENING] == [a_opening]


def test_select_keeps_the_given_order_in_a_section():
    # B is covered first (one section only), but A's fact is more important
    a_opening = fact("A", importance=5)
    b_opening = fact("B", importance=1)
    a_final = fact("A", section=Section.FINAL)
    assert select_facts([a_opening, b_opening, a_final], 2)[Section.OPENING] == [a_opening, b_opening]


def test_select_fact_about_several_teams_covers_all_of_them():
    pair = fact("A", "B", importance=5)
    a_final = fact("A", section=Section.FINAL)
    b_final = fact("B", section=Section.FINAL)
    c_final = fact("C", section=Section.FINAL)
    selected = select_facts([pair, a_final, b_final, c_final], 1)
    assert selected[Section.OPENING] == [pair]
    assert selected[Section.FINAL] == [c_final]


def group(*members, section=Section.OPENING, importance=3) -> Fact:
    return Fact(rule_id="r", section=section, teams=tuple(t for m in members for t in m.teams),
                importance=importance, magnitude=1, evidence={}, members=members)


def test_select_never_uses_a_group_with_its_members():
    a, b = fact("A", section=Section.MIDDLE), fact("B", section=Section.FINAL)
    pair = group(a, b, section=Section.FINAL)
    selected = select_facts([a, pair, b], 3)
    assert selected[Section.FINAL] == [pair]  # goes before its members, even in a later section
    assert selected[Section.MIDDLE] == []


def test_select_never_uses_the_same_days_of_a_team_twice():
    def period(name, days, **settings):
        return fact(name, **settings).model_copy(update={"days": days})

    longest = period("A", (200, 364), section=Section.MIDDLE, rule_id="longest", importance=5)
    end = period("A", (200, 364), section=Section.FINAL, rule_id="end")
    earlier = period("A", (20, 60), rule_id="end")
    other = period("B", (200, 364), section=Section.FINAL, rule_id="end")
    selected = select_facts([earlier, longest, end, other], 3)
    assert selected == {Section.OPENING: [earlier], Section.MIDDLE: [longest], Section.FINAL: [other],
                        Section.COMPARE: []}
    # also inside a group (which goes first here, because it is the only fact about B)
    pair = group(end, other, section=Section.FINAL)
    selected = select_facts([longest, pair], 3)
    assert (selected[Section.MIDDLE], selected[Section.FINAL]) == ([], [pair])


def test_select_uses_the_members_if_the_group_does_not_fit():
    a, b = fact("A"), fact("B")
    pair = group(a, b)
    major = fact("A", rule_id="major", importance=5)
    assert select_facts([major, pair, a, b], 3)[Section.OPENING] == [major, b]


def test_select_fact_about_all_teams_blocks_no_team():
    everyone = Fact(rule_id="all", section=Section.OPENING, teams=(), all_teams=True, importance=5, magnitude=0,
                    evidence={})
    a, b = fact("A"), fact("B")
    assert select_facts([everyone, a, b], 3)[Section.OPENING] == [everyone, a, b]
    assert select_facts([everyone, a, b], 2)[Section.OPENING] == [a, b]  # teams are covered first


def test_select_without_facts_has_every_section():
    assert select_facts([], 3) == {s: [] for s in Section}


# --- sentences ------------------------------------------------------------------------------

QUIET = {"first_quiet_day": 10, "last_quiet_day": 40, "length": 31}
LABELS = {"non_decision_labels": "HR Charts", "non_decision_categories": "Dashboard unlocks"}


def sentence(count, params, **settings) -> str:
    rules = make_rules(r=rule(template="{team}: {length} days", **settings))
    return verbalize(fact("Alpha", evidence={**QUIET, "non_decision_actions": count}, params=params), rules.rules["r"])


@pytest.mark.parametrize("count, params, expected", [
    (0, {}, "Alpha: 31 days"),
    (2, LABELS, "Alpha: 31 days, only HR Charts"),
])
def test_template_depends_on_non_decisions(count, params, expected):
    with_non_decisions = "{team}: {length} days, only {non_decision_labels}"
    assert sentence(count, params, template_with_non_decisions=with_non_decisions) == expected


def test_non_decisions_not_mentioned_without_a_template_for_them():
    assert sentence(2, LABELS) == "Alpha: 31 days"


def test_kind_without_days():
    rules = make_rules(r=rule("no_decisions", template="{team} made no decisions."))
    assert verbalize(fact("Alpha"), rules.rules["r"]) == "Alpha made no decisions."


def test_braces_in_a_team_name_are_plain_text():
    rules = make_rules(r=rule("no_decisions", template="{team} made no decisions."))
    assert verbalize(fact("{length}"), rules.rules["r"]) == "{length} made no decisions."


def test_kind_about_several_teams(monkeypatch):
    monkeypatch.setattr(QuietPeriodRule, "TEAM_PLACEHOLDER", "teams")
    rules = make_rules(r=rule(template="{teams} were quiet"))
    assert verbalize(fact("A", "B", "C"), rules.rules["r"]) == "A, B and C were quiet"


# --- the whole step ---------------------------------------------------------------------------

def test_build_report_from_a_session():
    rules = make_rules(late=rule("first_decision", template="{team} started on day {first_decision_day}."))
    s = session(team("A", action(30)), team("B", action(50)), team("C", action(40)))
    config = make_config(max_facts_per_section=2)
    facts = evaluate_rules(compute_features(s, make_catalog(), config), rules, make_catalog())
    report = build_report(facts, rules, config.report)

    assert [x.section for x in report.sections] == list(Section)
    opening = report.sections[0].statements
    assert [x.text for x in opening] == ["B started on day 50.", "C started on day 40."]
    assert opening[0].fact == facts.facts[0]
    assert all(x.statements == [] for x in report.sections[1:])
    assert [q.text for q in report.questions] == ["G1?", "G2?", "G3?"]  # the rule has no question


def test_build_report_asks_only_about_facts_in_the_report():
    rules = make_rules(late=rule("first_decision", importance=5, template="{team}"),
                       quiet=rule(section="opening", question="{team}?"))
    s = session(team("A", action(30), action(60)), team("B", action(1), action(40)))
    config = make_config(max_facts_per_section=1)
    facts = evaluate_rules(compute_features(s, make_catalog(), config), rules, make_catalog())
    assert {f.rule_id for f in facts.facts} == {"late", "quiet"}
    assert [q.text for q in build_report(facts, rules, config.report).questions] == ["G1?", "G2?", "G3?"]


def test_build_report_without_facts():
    report = build_report(SessionFacts(facts=[], issues=[]), make_rules(), make_config().report)
    assert [x.section for x in report.sections] == list(Section)


# --- Markdown -----------------------------------------------------------------------------------

def test_every_section_has_a_title():
    assert set(SECTION_TITLES) == set(Section)


def test_markdown():
    statements = [Statement(text=t, fact=fact()) for t in ("One.", "*Two*.")]
    report = Report(sections=[ReportSection(section=Section.OPENING, statements=statements),
                              ReportSection(section=Section.COMPARE, statements=[])],
                    questions=[Question(text="Why _now_?"), Question(text="And then?")])
    assert to_markdown(report, make_config().report) == (
        "# Test report\n\n"
        "## Opening\n\n- One.\n- \\*Two\\*.\n\n"
        "## Similar teams and outliers\n\nNothing here.\n\n"
        "## Questions for the debrief\n\n- Why \\_now\\_?\n- And then?\n")


@pytest.mark.parametrize("text, expected", [
    ("Juniper's 4-AIM (31 days).", "Juniper's 4-AIM (31 days)."),
    ("Team_1", "Team_1"),
    ("_Stars_", r"\_Stars\_"),
    ("<b>[x](y)`", r"\<b\>\[x\](y)\`"),
    ("a\\b", r"a\\b"),
])
def test_escape(text, expected):
    assert escape(text) == expected
