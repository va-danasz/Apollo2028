"""The issue model: fixed severity per code, text form, filtering."""

import pytest

from apollo_debrief.issues import SEVERITY, DataIssue, IssueCode, Severity, of_severity


def test_every_code_has_a_severity():
    assert set(SEVERITY) == set(IssueCode)


@pytest.mark.parametrize("code, severity", [
    (IssueCode.CONFIG_INVALID, Severity.ERROR),
    (IssueCode.BAD_PURCHASE_DAY, Severity.ERROR),
    (IssueCode.UNKNOWN_ACTION_TYPE, Severity.WARNING),
    (IssueCode.GAME_LENGTH_ESTIMATED, Severity.WARNING),
    (IssueCode.PENDING_AT_END, Severity.INFO),
    (IssueCode.TEAM_NOT_FINISHED, Severity.INFO),
])
def test_severity_follows_from_code(code, severity):
    assert DataIssue(code=code, message="m").severity == severity


def test_codes_are_stable_strings():
    """Reports and tests rely on these values."""
    assert IssueCode.PENDING_AT_END == "pending_at_end"
    assert IssueCode("no_teams") is IssueCode.NO_TEAMS


def test_unknown_code_is_refused():
    with pytest.raises(ValueError):
        DataIssue(code="no_such_code", message="m")


def test_str_with_and_without_team():
    assert str(DataIssue(code=IssueCode.NO_TEAMS, message="nothing here")) == "nothing here"
    assert str(DataIssue(code=IssueCode.BAD_FIELD, message="bad", team="Owala")) == "Team 'Owala': bad"


def test_severity_is_in_the_dump():
    dumped = DataIssue(code=IssueCode.BAD_FIELD, message="m", team="T").model_dump()
    assert dumped == {"code": IssueCode.BAD_FIELD, "message": "m", "team": "T", "severity": Severity.WARNING}


def test_of_severity_keeps_order():
    issues = [
        DataIssue(code=IssueCode.PENDING_AT_END, message="1"),
        DataIssue(code=IssueCode.NO_TEAMS, message="2"),
        DataIssue(code=IssueCode.TEAM_NOT_FINISHED, message="3"),
    ]
    assert [i.message for i in of_severity(issues, Severity.INFO)] == ["1", "3"]
    assert [i.message for i in of_severity(issues, Severity.ERROR)] == ["2"]
    assert of_severity(issues, Severity.WARNING) == []
    assert of_severity([], Severity.ERROR) == []
