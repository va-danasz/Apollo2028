"""rules.yaml validation: kinds, sections, span policy, template placeholders, rule ids."""

import pytest
from pydantic import ValidationError

from apollo_debrief.models import GapKind, Section
from apollo_debrief.rules.base import BY_DAYS, SpanPolicy, template_fields
from apollo_debrief.rules.timing import FirstDecisionRule, NoDecisionsRule, QuietPeriodRule
from builders import make_rules, rule


def test_each_kind_is_parsed_into_its_model():
    rules = make_rules(a=rule("first_decision"), b=rule("no_decisions"), c=rule("quiet_period"))
    assert [type(r) for r in rules.rules.values()] == [FirstDecisionRule, NoDecisionsRule, QuietPeriodRule]


def test_defaults():
    r = make_rules(q=rule("quiet_period")).rules["q"]
    assert r.section == BY_DAYS
    assert r.span_policy is None
    assert r.effective_span_policy == SpanPolicy.MAJORITY
    assert r.gap_kinds == [GapKind.BETWEEN]


def test_fixed_section_is_a_section():
    assert make_rules(a=rule("no_decisions", section="final")).rules["a"].section == Section.FINAL


def test_empty_rule_list_is_valid():
    assert make_rules().rules == {}


@pytest.mark.parametrize("bad, match", [
    ({"section": "middle_game"}, "section"),
    ({"importance": 0}, "importance"),
    ({"importance": 6}, "importance"),
    ({"template": ""}, "template"),
    ({"min_length_days": 0}, "min_length_days"),
    ({"gap_kinds": []}, "gap_kinds"),
    ({"gap_kinds": ["during"]}, "gap_kinds"),
    ({"typo_setting": 1}, "typo_setting"),  # extra keys are refused
    ({"span_policy": "middle"}, "span_policy"),
])
def test_invalid_quiet_period_settings(bad, match):
    with pytest.raises(ValidationError, match=match):
        make_rules(q=rule("quiet_period", **bad))


def test_unknown_kind():
    with pytest.raises(ValidationError, match="'nope'"):
        make_rules(a={**rule("no_decisions"), "kind": "nope"})


@pytest.mark.parametrize("fraction", [0, 1, -0.1])
def test_min_fraction_out_of_range(fraction):
    with pytest.raises(ValidationError, match="min_fraction"):
        make_rules(a=rule("first_decision", min_fraction=fraction))


def test_settings_of_another_kind_are_refused():
    with pytest.raises(ValidationError, match="min_length_days"):
        make_rules(a=rule("first_decision", min_length_days=5))


def test_missing_kind_setting():
    entry = rule("first_decision")
    del entry["min_fraction"]
    with pytest.raises(ValidationError, match="min_fraction"):
        make_rules(a=entry)


@pytest.mark.parametrize("rule_id", ["Late", "1st", "late-start", "", "late start"])
def test_bad_rule_ids(rule_id):
    with pytest.raises(ValidationError):
        make_rules(**{rule_id: rule("no_decisions")})


# --- section and span policy ------------------------------------------------------------------

def test_by_days_needs_a_kind_about_days():
    with pytest.raises(ValidationError, match="'no_decisions' is not"):
        make_rules(a=rule("no_decisions", section="by_days"))


def test_span_policy_only_with_by_days():
    with pytest.raises(ValidationError, match="span_policy is used only with section: by_days"):
        make_rules(a=rule("quiet_period", section="middle", span_policy="start"))


@pytest.mark.parametrize("policy", list(SpanPolicy))
def test_span_policies(policy):
    assert make_rules(a=rule("quiet_period", span_policy=policy.value)).rules["a"].effective_span_policy == policy


# --- template placeholders ---------------------------------------------------------------------

def test_unknown_placeholder_is_refused_with_the_allowed_ones():
    with pytest.raises(ValidationError) as e:
        make_rules(a=rule("quiet_period", template="{team} {first_day}"))
    message = str(e.value)
    assert "{first_day}" in message
    assert "{first_quiet_day}, {last_quiet_day}, {length}, {non_decision_actions}, {team}" in message


def test_kind_setting_is_not_a_placeholder():
    """Only evidence may be mentioned; a setting such as min_length_days is not evidence."""
    with pytest.raises(ValidationError, match="min_length_days"):
        make_rules(a=rule("quiet_period", template="{team} more than {min_length_days} days"))


def test_evidence_of_another_kind_is_refused():
    with pytest.raises(ValidationError, match="first_decision_day"):
        make_rules(a=rule("quiet_period", template="{team} {first_decision_day}"))


def test_template_without_placeholders_is_valid():
    make_rules(a=rule("no_decisions", template="Some team did nothing."))


@pytest.mark.parametrize("template", ["{team", "team}", "{team} {"])
def test_unbalanced_braces(template):
    with pytest.raises(ValidationError):
        make_rules(a=rule("no_decisions", template=template))


@pytest.mark.parametrize("template", ["{0}", "{}", "{team.name}", "{team[0]}", "{team:>10}", "{team!r}"])
def test_only_plain_placeholders(template):
    with pytest.raises(ValidationError, match="must be a plain name"):
        make_rules(a=rule("no_decisions", template=template))


# --- template_with_non_decisions -----------------------------------------------------------------

def test_template_with_non_decisions_may_use_names():
    r = make_rules(q=rule(template_with_non_decisions="{team} {length} apart from {non_decision_labels} "
                                                       "({non_decision_categories}, {non_decision_actions})"))
    assert r.rules["q"].template_with_non_decisions.startswith("{team}")


def test_main_template_may_use_the_count_but_not_the_names():
    make_rules(q=rule(template="{team} {non_decision_actions}"))
    with pytest.raises(ValidationError, match=r"template uses \{non_decision_labels\}"):
        make_rules(q=rule(template="{team} {non_decision_labels}"))


def test_template_with_non_decisions_checks_placeholders():
    with pytest.raises(ValidationError, match=r"template_with_non_decisions uses \{nope\}"):
        make_rules(q=rule(template_with_non_decisions="{team} {nope}"))


def test_template_with_non_decisions_needs_a_kind_about_days():
    with pytest.raises(ValidationError, match="template_with_non_decisions needs a kind about days"):
        make_rules(a=rule("no_decisions", template_with_non_decisions="{team}"))


def test_kind_without_days_has_no_non_decision_count():
    with pytest.raises(ValidationError, match="non_decision_actions"):
        make_rules(a=rule("no_decisions", template="{team} {non_decision_actions}"))


def test_empty_template_with_non_decisions():
    with pytest.raises(ValidationError, match="template_with_non_decisions"):
        make_rules(q=rule(template_with_non_decisions=""))


def test_template_fields():
    assert template_fields("{team} from {a} to {b}, {{literal}}") == {"team", "a", "b"}
    assert template_fields("no placeholders") == set()


def test_rules_are_frozen():
    r = make_rules(a=rule("no_decisions")).rules["a"]
    with pytest.raises(ValidationError):
        r.importance = 5


# --- question -----------------------------------------------------------------------------------

def test_question_is_optional():
    assert make_rules(r=rule()).rules["r"].question is None
    assert make_rules(r=rule(question="{team}, {length}?")).rules["r"].question == "{team}, {length}?"


@pytest.mark.parametrize("question", ["{day}?", "{non_decision_labels}?", "{team!r}?", ""])
def test_question_invalid(question):
    with pytest.raises(ValidationError, match="question|placeholder"):
        make_rules(r=rule(question=question))


# --- required phrases -----------------------------------------------------------------------------

@pytest.mark.parametrize("phrases", [
    [["quiet", "silent"]],  # the template
    [["what"]],  # the question, in another case
    [["both"], ["quiet"]],  # the template of the group
])
def test_required_phrases_can_come_from_any_text_of_the_rule(phrases):
    r = rule("no_decisions", template="{team} was quiet", question="What did {team} do?", required_phrases=phrases,
             group={"template": "{teams} were both silent"})
    assert make_rules(a=r).rules["a"].required_phrases == phrases


@pytest.mark.parametrize("phrases", [
    [["silent", "quiet"]],  # the first one is not the wording of the template
    [["qui"]],  # not a whole word
    [[]], [[" "]], ["quiet"],
])
def test_invalid_required_phrases(phrases):
    with pytest.raises(ValidationError, match="required_phrases"):
        make_rules(a=rule("no_decisions", template="{team} was quiet", required_phrases=phrases))
