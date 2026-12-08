"""Reading one team's actions (extract_actions)."""

from collections import Counter, defaultdict

import pytest

from apollo_debrief.config_models import OTHER_CATEGORY, ActionsSection
from apollo_debrief.issues import IssueCode, Severity
from apollo_debrief.loading.adapter import extract_actions
from builders import OMIT, codes, make_catalog, make_schema, raw_action

TEAM = "Alpha"


def run(by_type, actions_map: ActionsSection | None = None, entry=None):
    """Run extract_actions on one team entry; returns (actions, issues, unknown_types)."""
    issues = []
    unknown = defaultdict(Counter)
    if entry is None:
        entry = {"final_metrics": {"actions_taken": by_type}}
    actions = extract_actions(entry, actions_map or make_schema().actions, make_catalog(), TEAM, issues, unknown)
    return actions, issues, unknown


# --- the normal case ----------------------------------------------------------------

def test_flattened_and_sorted_by_day_then_type():
    actions, issues, unknown = run({
        "hire_nurse": [raw_action(30, pending_id="p3"), raw_action(5, pending_id="p1")],
        "hire_doctor": [raw_action(30, pending_id="p2")],
        "unlock_hr_charts": [raw_action(1, pending_id="p0")],
    })
    assert [(a.purchase_day, a.action_type) for a in actions] == [
        (1, "unlock_hr_charts"), (5, "hire_nurse"), (30, "hire_doctor"), (30, "hire_nurse")]
    assert issues == []
    assert unknown == {}


def test_fields_of_an_action():
    (a,), _, _ = run({"hire_doctor": [raw_action(119, activation_day=139, pending_id="pending_ac6")]})
    assert a.action_type == "hire_doctor"
    assert a.category == "staffing"
    assert a.label == "Hire Physician"
    assert a.purchase_day == 119
    assert a.activation_day == 139
    assert a.pending is False
    assert a.pending_id == "pending_ac6"


def test_same_type_bought_twice_on_the_same_day():
    actions, issues, _ = run({"hire_nurse": [raw_action(10), raw_action(10)]})
    assert len(actions) == 2
    assert issues == []


def test_numeric_pending_id_becomes_text():
    (a,), _, _ = run({"hire_doctor": [raw_action(3, pending_id=17)]})
    assert a.pending_id == "17"


def test_float_whole_day_is_accepted():
    (a,), issues, _ = run({"hire_doctor": [raw_action(12.0, activation_day=20.0)]})
    assert (a.purchase_day, a.activation_day) == (12, 20)
    assert issues == []


def test_day_zero_is_accepted():
    (a,), issues, _ = run({"hire_doctor": [raw_action(0, activation_day=0)]})
    assert a.purchase_day == 0
    assert issues == []


# --- the actions field itself ---------------------------------------------------------------

def test_empty_actions_dict():
    assert run({}) == ([], [], {})


def test_empty_lists():
    actions, issues, _ = run({"hire_doctor": [], "hire_nurse": []})
    assert actions == [] and issues == []


def test_no_actions_field():
    actions, issues, _ = run(None, entry={"final_metrics": {}})
    assert actions == []
    assert codes(issues) == [IssueCode.NO_ACTIONS_FIELD]
    assert issues[0].severity == Severity.ERROR
    assert issues[0].team == TEAM


def test_no_final_metrics_at_all():
    _, issues, _ = run(None, entry={})
    assert codes(issues) == [IssueCode.NO_ACTIONS_FIELD]


@pytest.mark.parametrize("value", [[], [{"purchase_day": 1}], "hire_doctor", 5])
def test_actions_field_not_a_dict(value):
    actions, issues, _ = run(value)
    assert actions == []
    assert codes(issues) == [IssueCode.BAD_ACTIONS_FIELD]


@pytest.mark.parametrize("value", [None, {"purchase_day": 1}, "x", 3])
def test_one_type_not_a_list_others_kept(value):
    actions, issues, _ = run({"hire_doctor": value, "hire_nurse": [raw_action(4)]})
    assert [a.action_type for a in actions] == ["hire_nurse"]
    assert codes(issues) == [IssueCode.BAD_ACTION_LIST]
    assert "'hire_doctor'" in issues[0].message


@pytest.mark.parametrize("item", [None, 5, "day 3", [3, 13]])
def test_entry_not_a_dict_is_skipped(item):
    actions, issues, _ = run({"hire_doctor": [item, raw_action(8)]})
    assert [a.purchase_day for a in actions] == [8]
    assert codes(issues) == [IssueCode.BAD_ACTION_ENTRY]


# --- purchase_day ------------------------------------------------------------------------

@pytest.mark.parametrize("purchase_day", [OMIT, None, "", "12", -1, 3.5, True, [], {}])
def test_bad_purchase_day_skips_the_action(purchase_day):
    actions, issues, _ = run({"hire_doctor": [raw_action(purchase_day, activation_day=20, pending_id="p9"),
                                              raw_action(2)]})
    assert [a.purchase_day for a in actions] == [2]
    assert codes(issues) == [IssueCode.BAD_PURCHASE_DAY]
    assert issues[0].severity == Severity.ERROR
    assert "pending_id=p9" in issues[0].message
    assert issues[0].message.endswith("; action skipped")


def test_purchase_day_fallback_path():
    actions_map = ActionsSection.model_validate(
        {"path": "final_metrics.actions_taken", "fields": {"purchase_day": ["day", "purchase_day"]}})
    actions, issues, _ = run({"hire_doctor": [{"purchase_day": 9}, {"day": 4, "purchase_day": 99}]}, actions_map)
    assert sorted(a.purchase_day for a in actions) == [4, 9]
    assert issues == []


# --- activation_day and pending ------------------------------------------------------------

@pytest.mark.parametrize("activation_day", [None, OMIT, "", "  "])
def test_no_activation_day_means_pending(activation_day):
    (a,), issues, _ = run({"hire_doctor": [raw_action(360, activation_day=activation_day)]})
    assert a.pending is True
    assert a.activation_day is None
    assert codes(issues) == [IssueCode.PENDING_AT_END]
    assert issues[0].severity == Severity.INFO
    assert "day 360" in issues[0].message


@pytest.mark.parametrize("activation_day", ["soon", -5, 2.5, False, []])
def test_invalid_activation_day_is_unknown_not_pending(activation_day):
    (a,), issues, _ = run({"hire_doctor": [raw_action(10, activation_day=activation_day)]})
    assert a.pending is False
    assert a.activation_day is None
    assert codes(issues) == [IssueCode.BAD_ACTIVATION_DAY]
    assert issues[0].severity == Severity.WARNING


def test_activation_before_purchase_is_unknown():
    (a,), issues, _ = run({"hire_doctor": [raw_action(10, activation_day=9)]})
    assert a.activation_day is None
    assert a.pending is False
    assert codes(issues) == [IssueCode.BAD_ACTIVATION_DAY]
    assert "before the purchase" in issues[0].message


def test_activation_on_purchase_day_is_fine():
    (a,), issues, _ = run({"hire_doctor": [raw_action(10, activation_day=10)]})
    assert a.activation_day == 10
    assert issues == []


def test_activation_not_mapped_means_pending_unknown():
    actions_map = ActionsSection.model_validate(
        {"path": "final_metrics.actions_taken", "fields": {"purchase_day": ["purchase_day"]}})
    (a,), issues, _ = run({"hire_doctor": [raw_action(10, activation_day=None)]}, actions_map)
    assert a.pending is None
    assert a.activation_day is None
    assert issues == []  # no PENDING_AT_END: nothing is known about activation


# --- unknown action types ----------------------------------------------------------------

def test_unknown_type_goes_to_other():
    (a,), issues, unknown = run({"buy_helicopter": [raw_action(50)]})
    assert a.category == OTHER_CATEGORY
    assert a.label == "buy_helicopter"
    assert issues == []  # reported once per session by the caller, not here
    assert unknown == {"buy_helicopter": Counter({TEAM: 1})}


def test_unknown_type_with_no_entries_is_still_recorded():
    _, _, unknown = run({"buy_helicopter": []})
    assert "buy_helicopter" in unknown
    assert unknown["buy_helicopter"][TEAM] == 0


def test_unknown_type_skipped_entries_are_not_counted():
    _, _, unknown = run({"buy_helicopter": [raw_action(None), raw_action(5), "junk"]})
    assert unknown["buy_helicopter"][TEAM] == 1


# --- pending ids ------------------------------------------------------------------------------

def test_duplicate_pending_id_keeps_both():
    actions, issues, _ = run({
        "hire_doctor": [raw_action(5, pending_id="p1")],
        "hire_nurse": [raw_action(6, pending_id="p1"), raw_action(7, pending_id="p1")],
    })
    assert len(actions) == 3
    assert codes(issues) == [IssueCode.DUPLICATE_PENDING_ID]
    assert "'p1' appears 3 times" in issues[0].message


def test_pending_id_twice_is_a_duplicate():
    _, issues, _ = run({"hire_doctor": [raw_action(5, pending_id="p1"), raw_action(6, pending_id="p1")]})
    assert codes(issues) == [IssueCode.DUPLICATE_PENDING_ID]
    assert "'p1' appears 2 times" in issues[0].message


def test_missing_pending_ids_are_not_duplicates():
    actions, issues, _ = run({"hire_doctor": [raw_action(5), raw_action(6)]})
    assert all(a.pending_id is None for a in actions)
    assert issues == []


def test_skipped_actions_do_not_count_as_duplicates():
    _, issues, _ = run({"hire_doctor": [raw_action(5, pending_id="p1"), raw_action(-1, pending_id="p1")]})
    assert codes(issues) == [IssueCode.BAD_PURCHASE_DAY]
