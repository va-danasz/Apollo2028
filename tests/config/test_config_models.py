"""Validation rules of the config models, and the action catalog's look-ups."""

import pytest
from pydantic import ValidationError

from apollo_debrief.config_models import OTHER_CATEGORY, ActionCatalog, GapsConfig, PhasesConfig, QuestionsConfig, ReportConfig, SchemaMap
from builders import CATALOG_DICT, SCHEMA_DICT, make_catalog


# --- phases and gaps --------------------------------------------------------------

@pytest.mark.parametrize("opening, final", [(0.15, 0.8), (0.01, 0.99), (0.5, 0.51)])
def test_phases_valid(opening, final):
    PhasesConfig(opening_until=opening, final_from=final)


@pytest.mark.parametrize("opening, final", [
    (0.8, 0.15),  # wrong order
    (0.5, 0.5),  # equal
    (0, 0.8),  # 0 not allowed
    (0.15, 1),  # 1 not allowed
    (-0.1, 0.8),
    (0.15, 1.5),
])
def test_phases_invalid(opening, final):
    with pytest.raises(ValidationError):
        PhasesConfig(opening_until=opening, final_from=final)


@pytest.mark.parametrize("min_length, top_n", [(0, 2), (21, 0), (-1, 2)])
def test_gaps_invalid(min_length, top_n):
    with pytest.raises(ValidationError):
        GapsConfig(min_length_days=min_length, top_n=top_n)


def test_gaps_minimum_values():
    GapsConfig(min_length_days=1, top_n=1)


ONE_EACH = {"opening": 1, "middle": 1, "final": 1, "compare": 1}


@pytest.mark.parametrize("bad", [
    {"max_facts_per_section": 1}, {"max_facts_per_section": {**ONE_EACH, "middle": 0}},
    {"max_facts_per_section": {**ONE_EACH, "end": 1}}, {"title": ""}, {"empty_section": ""},
])
def test_report_invalid(bad):
    valid = {"title": "T", "max_facts_per_section": ONE_EACH, "empty_section": "E",
             "questions": {"total": 1, "from_facts": 0, "general": ["Q?"]}}
    ReportConfig.model_validate(valid)
    with pytest.raises(ValidationError):
        ReportConfig.model_validate({**valid, **bad})


def test_every_section_needs_a_limit():
    with pytest.raises(ValidationError, match="no limit for: final, compare"):
        ReportConfig.model_validate({"title": "T", "max_facts_per_section": {"opening": 1, "middle": 1},
                                     "empty_section": "E",
                                     "questions": {"total": 1, "from_facts": 0, "general": ["Q?"]}})


@pytest.mark.parametrize("bad, message", [
    ({"total": 0}, "total"),
    ({"from_facts": -1}, "from_facts"),
    ({"from_facts": 3}, "larger than total"),
    ({"general": ["A?"]}, "at least 2"),
    ({"general": ["A?", ""]}, "general"),
    ({"general": ["A?", "What about {team}?"]}, "general"),  # would be printed as it is
])
def test_questions_invalid(bad, message):
    valid = {"total": 2, "from_facts": 2, "general": ["A?", "B?"]}
    QuestionsConfig.model_validate(valid)
    with pytest.raises(ValidationError, match=message):
        QuestionsConfig.model_validate({**valid, **bad})


# --- schema map ------------------------------------------------------------------

def test_schema_map_needs_team_name():
    data = {**SCHEMA_DICT, "teams": {"path": "players_data", "fields": {}}}
    with pytest.raises(ValidationError, match="name"):
        SchemaMap.model_validate(data)


def test_schema_map_refuses_unknown_field():
    data = {**SCHEMA_DICT, "actions": {"path": "x", "fields": {"purchase_day": ["d"], "price": ["p"]}}}
    with pytest.raises(ValidationError, match="price"):
        SchemaMap.model_validate(data)


def test_schema_map_field_must_be_a_list():
    data = {**SCHEMA_DICT, "teams": {"path": "players_data", "fields": {"name": "player_name"}}}
    with pytest.raises(ValidationError):
        SchemaMap.model_validate(data)


# --- action catalog ------------------------------------------------------------------

def test_lookup_known_and_unknown():
    catalog = make_catalog()
    assert catalog.lookup("hire_doctor") == ("staffing", "Hire Physician")
    assert catalog.lookup("unlock_hr_charts") == ("dashboard", "HR Charts")
    assert catalog.lookup("not_a_type") is None
    assert catalog.lookup("") is None


def test_action_done_falls_back_to_the_label():
    assert make_catalog().action_done("hire_doctor") == "hired physicians"
    assert make_catalog().action_done("hire_nurse") == 'chose "Hire Nurse"'


@pytest.mark.parametrize("names", [{"done": "hired"}, {"label": "Hire", "done": ""}, {"label": "Hire", "typo": "x"}, None])
def test_invalid_action_names(names):
    with pytest.raises(ValidationError):
        ActionCatalog.model_validate({"categories": {"a": {"label": "A", "actions": {"hire": names}}}})


def test_category_labels():
    catalog = make_catalog()
    assert catalog.category_label("staffing") == "Staffing"
    assert catalog.category_label(OTHER_CATEGORY) == "Other"
    assert catalog.category_label("never_heard_of_it") == "Other"


def test_counts_as_decision():
    catalog = make_catalog()
    assert catalog.counts_as_decision("staffing") is True  # default
    assert catalog.counts_as_decision("dashboard") is False  # set in the file
    assert catalog.counts_as_decision(OTHER_CATEGORY) is True  # unknown types count


def test_category_order_is_file_order_then_other():
    assert make_catalog().category_order() == ["staffing", "staff_wellbeing", "dashboard", OTHER_CATEGORY]


def test_empty_catalog():
    catalog = ActionCatalog(categories={})
    assert catalog.category_order() == [OTHER_CATEGORY]
    assert catalog.lookup("hire_doctor") is None


def test_same_action_type_in_two_categories_is_refused():
    data = {"categories": {
        "a": {"label": "A", "actions": {"hire_doctor": "x"}},
        "b": {"label": "B", "actions": {"hire_doctor": "y"}},
    }}
    with pytest.raises(ValidationError, match="listed in both 'a' and 'b'"):
        ActionCatalog.model_validate(data)


def test_other_is_reserved():
    data = {"categories": {OTHER_CATEGORY: {"label": "Misc", "actions": {}}}}
    with pytest.raises(ValidationError, match="reserved"):
        ActionCatalog.model_validate(data)


def test_category_needs_label_and_actions():
    with pytest.raises(ValidationError):
        ActionCatalog.model_validate({"categories": {"a": {"actions": {}}}})
    with pytest.raises(ValidationError):
        ActionCatalog.model_validate({"categories": {"a": {"label": "A"}}})


def test_two_catalogs_do_not_share_their_index():
    """The look-up index is per instance (PrivateAttr with a default factory)."""
    first = make_catalog()
    other = ActionCatalog.model_validate({"categories": {"x": {"label": "X", "actions": {"foo": "Foo"}}}})
    assert first.lookup("foo") is None
    assert other.lookup("hire_doctor") is None
    assert make_catalog().lookup("hire_doctor") is not None
    assert CATALOG_DICT["categories"]["staffing"]["actions"]["hire_doctor"]["label"] == "Hire Physician"


@pytest.mark.parametrize("first, second, match", [
    ("Staffing", "Staffing", "'a' and 'b' have the same label"),
    ("Staffing", " staffing", "'a' and 'b' have the same label"),
    ("Staffing", "Other", "'other' and 'b' have the same label"),  # the label of unknown action types
])
def test_two_categories_cannot_have_the_same_label(first, second, match):
    with pytest.raises(ValidationError, match=match):
        ActionCatalog.model_validate({"categories": {"a": {"label": first, "actions": {}},
                                                     "b": {"label": second, "actions": {}}}})
