"""The sentences made from facts and rule templates."""

import pytest

from apollo_debrief.report.verbalize import verbalize
from apollo_debrief.rules.timing import QuietPeriodRule
from builders import fact, make_rules, rule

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
