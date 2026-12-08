"""Reading a whole session (extract_session) and the session/team-level checks."""

import pytest

from apollo_debrief.issues import IssueCode, Severity
from apollo_debrief.loading.adapter import (
    check_team_days,
    extract_session,
    extract_session_info,
    report_unknown_types,
    session_simulation_days,
)
from apollo_debrief.config_models import SessionSection
from builders import OMIT, action, codes, make_catalog, make_schema, raw_action, raw_export, raw_team, team


def load(raw):
    return extract_session(raw, make_schema(), make_catalog())


# --- happy path ----------------------------------------------------------------------

def test_complete_session():
    raw = raw_export(
        raw_team("Alpha", {"hire_doctor": [raw_action(3)], "unlock_hr_charts": [raw_action(1)]}, player_id="a1"),
        raw_team("Beta", {"peer_support": [raw_action(100), raw_action(50)]}, player_id=7),
    )
    s = load(raw)
    assert s.issues == []
    assert [t.name for t in s.teams] == ["Alpha", "Beta"]  # export order
    assert s.simulation_days == 364
    assert s.info.session_code == "TEST01"
    assert s.info.session_status == "completed"
    assert s.info.export_timestamp == "2026-12-01T10:00:00"
    assert (s.info.total_players, s.info.active_players) == (2, 2)

    alpha, beta = s.teams
    assert alpha.id == "a1" and beta.id == "7"
    assert alpha.end_reason == "completed"
    assert alpha.is_completed is True
    assert (alpha.simulation_days, alpha.current_day) == (364, 364)
    assert [a.action_type for a in alpha.actions] == ["unlock_hr_charts", "hire_doctor"]
    assert [a.purchase_day for a in beta.actions] == [50, 100]


def test_team_without_actions_is_kept():
    s = load(raw_export(raw_team("Idle", {})))
    assert [t.name for t in s.teams] == ["Idle"]
    assert s.teams[0].actions == []
    assert s.issues == []


def test_raw_export_is_not_changed():
    raw = raw_export(raw_team("Alpha", {"hire_doctor": [raw_action(3)]}))
    before = repr(raw)
    load(raw)
    assert repr(raw) == before


# --- session metadata -------------------------------------------------------------------

def test_session_fields_all_missing():
    raw = raw_export(raw_team("A"), session_code=OMIT, session_status=OMIT, export_timestamp=OMIT,
                     total_players=OMIT, active_players=OMIT)
    s = load(raw)
    assert s.info.model_dump() == {"session_code": None, "session_status": None, "export_timestamp": None,
                                   "total_players": None, "active_players": None}
    assert s.issues == []  # optional: missing is not a problem


def test_session_field_wrong_type():
    s = load(raw_export(raw_team("A"), total_players="nine", session_code=["x"]))
    assert s.info.total_players is None
    assert s.info.session_code is None
    assert codes(s.issues) == [IssueCode.BAD_FIELD, IssueCode.BAD_FIELD]
    assert all(i.team is None for i in s.issues)


def test_session_section_at_a_nested_path():
    section = SessionSection.model_validate({"path": "meta", "fields": {"session_code": ["code"]}})
    issues = []
    info = extract_session_info({"meta": {"code": "XY"}}, section, issues)
    assert info.session_code == "XY"
    assert issues == []


@pytest.mark.parametrize("raw", [{}, {"meta": "text"}, {"meta": [1]}])
def test_session_section_missing(raw):
    section = SessionSection.model_validate({"path": "meta", "fields": {"session_code": ["code"]}})
    issues = []
    info = extract_session_info(raw, section, issues)
    assert info.session_code is None
    assert codes(issues) == [IssueCode.BAD_FIELD]


# --- the team list -------------------------------------------------------------------------

@pytest.mark.parametrize("players_data", [OMIT, None, []])
def test_no_teams(players_data):
    s = load(raw_export(players_data=players_data, total_players=3))
    assert s.teams == []
    assert codes(s.issues) == [IssueCode.NO_TEAMS]  # no extra player-count or game-length issue
    assert s.simulation_days is None


@pytest.mark.parametrize("players_data, type_name", [({"a": {}}, "dict"), ("teams", "str"), (5, "int")])
def test_teams_field_not_a_list(players_data, type_name):
    s = load(raw_export(players_data=players_data, total_players=OMIT))
    assert s.teams == []
    assert codes(s.issues) == [IssueCode.BAD_TEAMS_FIELD]
    assert f"({type_name})" in s.issues[0].message


def test_bad_team_entry_is_skipped_others_kept():
    raw = raw_export(raw_team("A"), total_players=OMIT)
    raw["players_data"] = ["junk", raw_team("A"), None]
    s = load(raw)
    assert [t.name for t in s.teams] == ["A"]
    assert codes(s.issues) == [IssueCode.BAD_TEAM_ENTRY, IssueCode.BAD_TEAM_ENTRY]
    assert "players_data[0]" in s.issues[0].message
    assert "players_data[2]" in s.issues[1].message


@pytest.mark.parametrize("name", [OMIT, None, "", "   ", True, 3.5, ["A"]])
def test_team_without_valid_name_is_skipped(name):
    s = load(raw_export(raw_team(name), raw_team("B"), total_players=OMIT))
    assert [t.name for t in s.teams] == ["B"]
    assert codes(s.issues) == [IssueCode.MISSING_TEAM_NAME]
    assert s.issues[0].severity == Severity.ERROR
    assert "players_data[0]" in s.issues[0].message


def test_team_name_fallback_path():
    entry = raw_team(OMIT)
    entry["player_metadata"] = {"player_info": {"player_name": "Nested"}}
    s = load(raw_export(entry))
    assert [t.name for t in s.teams] == ["Nested"]


def test_team_name_is_stripped_and_numbers_accepted():
    s = load(raw_export(raw_team("  Owala "), raw_team(42)))
    assert [t.name for t in s.teams] == ["Owala", "42"]


# --- player counts -------------------------------------------------------------------------

def test_player_count_mismatch():
    s = load(raw_export(raw_team("A"), raw_team("B"), total_players=3))
    assert codes(s.issues) == [IssueCode.PLAYER_COUNT_MISMATCH]
    assert "3 players, but 2 team(s)" in s.issues[0].message


def test_skipped_team_causes_player_count_mismatch():
    s = load(raw_export(raw_team("A"), raw_team(None)))  # total_players = 2 by default
    assert IssueCode.PLAYER_COUNT_MISMATCH in codes(s.issues)


def test_no_mismatch_without_total_players():
    s = load(raw_export(raw_team("A"), total_players=OMIT))
    assert s.issues == []


def test_active_players_is_not_checked():
    s = load(raw_export(raw_team("A"), active_players=0))
    assert s.issues == []


# --- team-level fields -------------------------------------------------------------------------

def test_current_day_fallback_path():
    entry = raw_team("A", current_day=OMIT)
    entry["final_metrics"]["simulation_days_completed"] = 364
    s = load(raw_export(entry))
    assert s.teams[0].current_day == 364
    assert s.issues == []


def test_missing_current_day():
    s = load(raw_export(raw_team("A", current_day=OMIT)))
    assert s.teams[0].current_day is None
    assert codes(s.issues) == [IssueCode.MISSING_CURRENT_DAY]
    assert s.issues[0].team == "A"


def test_missing_simulation_days_of_one_team():
    s = load(raw_export(raw_team("A", simulation_days=OMIT), raw_team("B")))
    assert codes(s.issues) == [IssueCode.MISSING_SIMULATION_DAYS]
    assert s.issues[0].severity == Severity.WARNING
    assert s.simulation_days == 364  # taken from the other team


@pytest.mark.parametrize("simulation_days", [0, -364, "364", 364.5])
def test_invalid_simulation_days(simulation_days):
    s = load(raw_export(raw_team("A", simulation_days=simulation_days)))
    assert s.teams[0].simulation_days is None
    assert IssueCode.MISSING_SIMULATION_DAYS in codes(s.issues)
    assert "not valid" in s.issues[0].message


def test_no_team_has_simulation_days():
    s = load(raw_export(raw_team("A", simulation_days=OMIT), raw_team("B", simulation_days=OMIT)))
    assert s.simulation_days is None
    assert codes(s.issues).count(IssueCode.NO_SIMULATION_DAYS) == 1


@pytest.mark.parametrize("value", ["yes", "true", 1, 0])
def test_is_completed_must_be_a_bool(value):
    s = load(raw_export(raw_team("A", is_completed=value)))
    assert s.teams[0].is_completed is None
    assert codes(s.issues) == [IssueCode.BAD_FIELD]


def test_optional_team_fields_missing():
    s = load(raw_export(raw_team("A", is_completed=OMIT, end_reason=OMIT)))
    t = s.teams[0]
    assert (t.id, t.end_reason, t.is_completed) == (None, None, None)
    assert s.issues == []


# --- check_team_days -----------------------------------------------------------------------

def check(t):
    issues = []
    check_team_days(t, issues)
    return issues


def test_days_all_fine():
    assert check(team("A", action(1), action(364))) == []


def test_current_day_after_game_end():
    issues = check(team("A", current_day=400))
    assert codes(issues) == [IssueCode.CURRENT_DAY_OUT_OF_RANGE]


def test_completed_but_stopped_early():
    issues = check(team("A", current_day=200, is_completed=True))
    assert codes(issues) == [IssueCode.COMPLETED_BEFORE_LAST_DAY]  # and not also TEAM_NOT_FINISHED


@pytest.mark.parametrize("is_completed", [False, None])
def test_not_finished(is_completed):
    issues = check(team("A", current_day=200, is_completed=is_completed, end_reason="timeout"))
    assert codes(issues) == [IssueCode.TEAM_NOT_FINISHED]
    assert issues[0].severity == Severity.INFO
    assert "reached day 200 of 364 (end_reason: timeout)" in issues[0].message


def test_action_after_current_day():
    issues = check(team("A", action(150), action(210), action(205), current_day=200, is_completed=False))
    assert codes(issues) == [IssueCode.TEAM_NOT_FINISHED, IssueCode.ACTION_AFTER_LAST_DAY]
    assert "2 action(s) bought after day 200 (days: 205, 210)" in issues[1].message


def test_action_on_the_last_day_is_fine():
    assert check(team("A", action(364))) == []


def test_action_after_game_end_when_current_day_unknown():
    issues = check(team("A", action(365), current_day=None))
    assert codes(issues) == [IssueCode.ACTION_AFTER_LAST_DAY]
    assert "after day 364" in issues[0].message


def test_no_day_information_at_all():
    assert check(team("A", action(999), current_day=None, simulation_days=None)) == []


def test_action_after_last_day_is_kept_in_the_session():
    raw = raw_export(raw_team("A", {"hire_doctor": [raw_action(300)]}, current_day=200, is_completed=False))
    s = load(raw)
    assert len(s.teams[0].actions) == 1
    assert IssueCode.ACTION_AFTER_LAST_DAY in codes(s.issues)


# --- session_simulation_days --------------------------------------------------------------------

def test_most_common_game_length():
    issues = []
    teams = [team("A", simulation_days=364), team("B", simulation_days=100), team("C", simulation_days=364)]
    assert session_simulation_days(teams, issues) == 364
    assert codes(issues) == [IssueCode.SIMULATION_DAYS_DIFFER]
    assert issues[0].severity == Severity.ERROR
    assert "100 (1 team(s)), 364 (2 team(s)); using 364" in issues[0].message


def test_game_length_tie_first_in_export_wins():
    issues = []
    teams = [team("A", simulation_days=100), team("B", simulation_days=364)]
    assert session_simulation_days(teams, issues) == 100


def test_game_length_ignores_unknown():
    issues = []
    teams = [team("A", simulation_days=None), team("B", simulation_days=364)]
    assert session_simulation_days(teams, issues) == 364
    assert issues == []


def test_game_length_no_teams():
    issues = []
    assert session_simulation_days([], issues) is None
    assert issues == []


# --- unknown action types ------------------------------------------------------------------------

def test_unknown_types_reported_once_per_session():
    raw = raw_export(
        raw_team("A", {"buy_helicopter": [raw_action(5), raw_action(6)], "zz_new": []}),
        raw_team("B", {"buy_helicopter": [raw_action(7)]}),
        raw_team("C", {"buy_helicopter": []}),
    )
    s = load(raw)
    unknown = [i for i in s.issues if i.code == IssueCode.UNKNOWN_ACTION_TYPE]
    assert len(unknown) == 2
    assert "'buy_helicopter'" in unknown[0].message  # sorted by type
    assert "(3 action(s) in 2 team(s))" in unknown[0].message
    assert "'zz_new'" in unknown[1].message
    assert "(0 action(s) in 0 team(s))" in unknown[1].message
    assert all(i.team is None and i.severity == Severity.WARNING for i in unknown)


def test_report_unknown_types_empty():
    issues = []
    report_unknown_types({}, issues)
    assert issues == []
