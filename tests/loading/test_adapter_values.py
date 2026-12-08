"""Low-level value reading in the adapter: paths, parsers, fallbacks, and the issues they create."""

import pytest

from apollo_debrief.issues import IssueCode, Severity
from apollo_debrief.loading.adapter import (
    get_path,
    lookup,
    parse_bool,
    parse_count,
    parse_day,
    parse_length,
    parse_text,
    read_expected,
    read_optional,
)

# --- get_path ----------------------------------------------------------------------

NESTED = {"a": {"b": {"c": 5}}, "list": [1, 2], "none": None}


@pytest.mark.parametrize("path, expected", [
    ("a.b.c", 5),
    ("a.b", {"c": 5}),
    ("a.x", None),  # missing key
    ("a.b.c.d", None),  # going through a number
    ("list.0", None),  # lists are not indexed
    ("none.x", None),  # going through null
    ("x", None),
])
def test_get_path(path, expected):
    assert get_path(NESTED, path) == expected


def test_get_path_empty_returns_the_object_itself():
    assert get_path(NESTED, "") is NESTED
    assert get_path([1], "") == [1]


def test_get_path_on_non_dict_root():
    assert get_path([{"a": 1}], "a") is None
    assert get_path(None, "a") is None


# --- parsers -------------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("Owala", "Owala"),
    ("  Owala  ", "Owala"),  # stripped
    ("", None),
    ("   ", None),
    (42, "42"),  # numeric ids
    (0, "0"),
    (True, None),  # bool is not a number here
    (4.2, None),
    ([], None),
    ({}, None),
])
def test_parse_text(value, expected):
    assert parse_text(value) == expected


@pytest.mark.parametrize("value, expected", [
    (True, True), (False, False), ("true", None), (1, None), (0, None), (None, None),
])
def test_parse_bool(value, expected):
    assert parse_bool(value) == expected


@pytest.mark.parametrize("value, expected", [
    (0, 0),
    (1, 1),
    (364, 364),
    (12.0, 12),  # whole float accepted
    (12.5, None),
    (-1, None),
    (-0.0, 0),
    ("12", None),  # numbers written as text are not accepted
    (True, None),
    (False, None),
    (None, None),
    (float("nan"), None),
    (float("inf"), None),
])
def test_parse_day(value, expected):
    result = parse_day(value)
    assert result == expected
    assert result is None or type(result) is int


def test_parse_length_needs_at_least_one():
    assert parse_length(0) is None
    assert parse_length(1) == 1
    assert parse_length(364.0) == 364


def test_parse_count_allows_zero():
    assert parse_count(0) == 0
    assert parse_count(-3) is None


# --- lookup and fallbacks ----------------------------------------------------------------

def test_lookup_first_valid_path_wins():
    found = lookup({"a": 1, "b": 2}, ["a", "b"], parse_day)
    assert found.value == 1
    assert found.rejected == []
    assert not found.missing


def test_lookup_falls_back_when_first_is_absent_or_blank():
    assert lookup({"b": 2}, ["a", "b"], parse_day).value == 2
    assert lookup({"a": None, "b": 2}, ["a", "b"], parse_day).value == 2
    found = lookup({"a": "  ", "b": "x"}, ["a", "b"], parse_text)
    assert found.value == "x"
    assert found.rejected == []  # blank is treated as absent, not as invalid


def test_lookup_falls_back_when_first_is_invalid_and_remembers_it():
    found = lookup({"a": "soon", "b": 7}, ["a", "b"], parse_day)
    assert found.value == 7
    assert found.rejected == [("a", "soon")]


def test_lookup_nothing_valid():
    found = lookup({"a": "x", "b": -1}, ["a", "b"], parse_day)
    assert found.value is None
    assert not found.missing
    assert found.describe_rejected() == "a='x', b=-1"


def test_lookup_all_absent():
    found = lookup({}, ["a", "b"], parse_day)
    assert found.value is None
    assert found.missing


def test_lookup_no_paths():
    found = lookup({"a": 1}, [], parse_day)
    assert found.value is None
    assert found.missing


def test_lookup_zero_is_a_value_not_absent():
    assert lookup({"a": 0, "b": 5}, ["a", "b"], parse_day).value == 0


# --- read_optional / read_expected ------------------------------------------------------

def test_read_optional_missing_gives_no_issue():
    issues = []
    assert read_optional({}, ["a"], parse_text, "id", issues) is None
    assert issues == []


def test_read_optional_invalid_gives_one_warning():
    issues = []
    assert read_optional({"a": [], "b": {}}, ["a", "b"], parse_text, "id", issues, team="T") is None
    assert len(issues) == 1
    issue = issues[0]
    assert issue.code == IssueCode.BAD_FIELD
    assert issue.severity == Severity.WARNING
    assert issue.team == "T"
    assert "no valid id" in issue.message
    assert "a=[]" in issue.message and "b={}" in issue.message


def test_read_optional_valid_after_invalid_gives_no_issue():
    issues = []
    assert read_optional({"a": [], "b": "x"}, ["a", "b"], parse_text, "id", issues) == "x"
    assert issues == []


def test_read_expected_missing():
    issues = []
    assert read_expected({}, ["a"], parse_day, "current_day", issues, IssueCode.MISSING_CURRENT_DAY, "T") is None
    assert [(i.code, i.team, i.message) for i in issues] == [
        (IssueCode.MISSING_CURRENT_DAY, "T", "current_day is missing")]


def test_read_expected_invalid_with_consequence():
    issues = []
    read_expected({"a": "x"}, ["a"], parse_day, "purchase_day", issues, IssueCode.BAD_PURCHASE_DAY,
                  consequence="; action skipped")
    assert issues[0].message == "purchase_day is not valid (found: a='x'); action skipped"


def test_read_expected_valid():
    issues = []
    assert read_expected({"a": 3}, ["a"], parse_day, "d", issues, IssueCode.MISSING_CURRENT_DAY) == 3
    assert issues == []
