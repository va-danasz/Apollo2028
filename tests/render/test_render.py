"""The text the program prints (render.py)."""

import pytest

from apollo_debrief.features.compute import compute_features
from apollo_debrief.issues import DataIssue, IssueCode
from apollo_debrief.models import Fact, PhaseName, RephrasedReport, Report, Section, SessionFacts, SessionInfo
from apollo_debrief.render import (
    RESET,
    render_categories,
    render_facts,
    render_features,
    render_issue,
    render_issues,
    render_session,
    render_team,
    render_wording,
)
from builders import action, make_catalog, make_config, session, team

RED = "\033[31m"

ERR = DataIssue(code=IssueCode.NO_TEAMS, message="no teams")
WARN = DataIssue(code=IssueCode.BAD_FIELD, message="bad id", team="Alpha")
INFO = DataIssue(code=IssueCode.PENDING_AT_END, message="pending", team="Beta")


# --- issues -----------------------------------------------------------------------------------

def test_render_issue_plain():
    assert render_issue(ERR, color=False) == "ERROR [no_teams] no teams"
    assert render_issue(WARN, color=False) == "WARNING [bad_field] Team 'Alpha': bad id"
    assert render_issue(INFO, color=False) == "INFO [pending_at_end] Team 'Beta': pending"


def test_render_issue_colored():
    assert render_issue(ERR, color=True) == f"{RED}ERROR [no_teams] no teams{RESET}"


def test_render_issue_multiline_is_indented():
    issue = DataIssue(code=IssueCode.CONFIG_INVALID, message="config/x.yaml is invalid:\nline 2\nline 3")
    assert render_issue(issue, color=False) == "ERROR [config_invalid] config/x.yaml is invalid:\n    line 2\n    line 3"


def test_render_issues_nothing_found():
    assert render_issues([], show_warnings=True, show_info=True, color=True) == "Errors: 0\nWarnings: 0\nInfo: 0"


def test_render_issues_counts_only_by_default():
    text = render_issues([ERR, WARN, WARN, INFO], show_warnings=False, show_info=False, color=False)
    assert text.splitlines() == [
        "Errors: 1",
        "  ERROR [no_teams] no teams",
        "Warnings: 2 (run with --warnings to list them)",
        "Info: 1 (run with --info to list them)",
    ]


def test_render_issues_listed_when_asked():
    text = render_issues([INFO, WARN], show_warnings=True, show_info=True, color=False)
    assert text.splitlines() == [
        "Errors: 0",
        "Warnings: 1",
        "  WARNING [bad_field] Team 'Alpha': bad id",
        "Info: 1",
        "  INFO [pending_at_end] Team 'Beta': pending",
    ]


def test_render_issues_no_hint_when_none_of_that_kind():
    text = render_issues([ERR], show_warnings=False, show_info=False, color=False)
    assert "run with" not in text


def test_render_issues_no_color_codes_when_off():
    assert "\033" not in render_issues([ERR, WARN, INFO], True, True, color=False)


def test_render_issues_zero_counts_are_not_colored():
    text = render_issues([], False, False, color=True)
    assert "\033" not in text


# --- session -----------------------------------------------------------------------------------

def test_render_session_everything_unknown():
    s = session(simulation_days=None)
    assert render_session(s).splitlines() == [
        "Session:     unknown",
        "Status:      unknown",
        "Exported at: unknown",
        "Teams:       0 read",
        "Game length: unknown",
    ]


def test_render_session_full():
    info = SessionInfo(session_code="96BE", session_status="completed", export_timestamp="2026-12-01",
                       total_players=3, active_players=None)
    text = render_session(session(team("A"), team("B"), info=info))
    assert "Session:     96BE" in text
    assert "Teams:       2 read (export: 3 players, unknown active)" in text
    assert "Game length: 364 days" in text


# --- team ----------------------------------------------------------------------------------------

def test_render_team_full():
    t = team("Maple", action(2, "unlock_hr_charts"), action(30), action(5, "buy_helicopter"), end_reason="completed")
    width = len("Dashboard unlocks")
    assert render_team(t, make_catalog()).splitlines() == [
        "Maple (3 actions, first: day 2, last: day 30, reached day 364 of 364, end_reason: completed)",
        f"  day   2  {'Dashboard unlocks':<{width}}  HR Charts",
        f"  day   5  {'Other':<{width}}  buy_helicopter",
        f"  day  30  {'Staffing':<{width}}  Hire Physician",
    ]


def test_render_team_full_without_actions():
    assert render_team(team("Idle"), make_catalog()) == \
        "Idle (0 actions, reached day 364 of 364, end_reason: unknown)"


def test_render_team_unknown_days():
    assert render_team(team("Maple", current_day=None, simulation_days=None), make_catalog()) == \
        "Maple (0 actions, reached day unknown of unknown, end_reason: unknown)"


# --- categories table ---------------------------------------------------------------------------------

def test_render_categories():
    teams = [team("Alpha", action(1), action(2), action(3, "unlock_hr_charts")), team("B")]
    lines = render_categories(teams, make_catalog()).splitlines()
    assert lines[0] == "Actions per category"
    assert lines[1].split() == ["Team", "Staffing", "Staff", "wellbeing", "Dashboard", "unlocks", "Total"]
    assert lines[2].split() == ["Alpha", "2", "0", "1", "3"]
    assert lines[3].split() == ["B", "0", "0", "0", "0"]
    assert len({len(line) for line in lines[1:]}) == 1  # columns line up


def test_render_categories_other_column_only_when_used():
    catalog = make_catalog()
    assert "Other" not in render_categories([team("A", action(1))], catalog)
    lines = render_categories([team("A", action(1, "buy_helicopter"))], catalog).splitlines()
    assert lines[1].split()[-2:] == ["Other", "Total"]
    assert lines[2].split() == ["A", "0", "0", "0", "1", "1"]


def test_render_categories_no_teams():
    lines = render_categories([], make_catalog()).splitlines()
    assert len(lines) == 2


# --- features ----------------------------------------------------------------------------------------

def render(*teams, simulation_days=364, **gaps):
    s = session(*teams, simulation_days=simulation_days)
    config = make_config(**gaps)
    return render_features(compute_features(s, make_catalog(), config), make_catalog(), config.gaps)


def test_render_features_full_team():
    text = render(team("A", action(1, "unlock_hr_charts"), action(3), action(3), action(300, "peer_support")))
    assert text.splitlines() == [
        "Phases (364-day game): opening days 1-55, middle game days 56-291, final stretch days 292-364",
        "",
        "A: 4 actions, 3 decisions on 2 days, days 3-300 (last day reached: 364)",
        "  per phase:     opening 2, middle game 0, final stretch 1",
        "  per category:  Staffing 2, Staff wellbeing 1, Dashboard unlocks 1",
        "  quiet periods: days 4-299 (296 days, between actions); days 301-364 (64 days, after the last action)",
        "  busiest day:   day 3 (2 decisions)",
        "  pending at end: 0",
    ]


def test_render_features_quiet_periods_filtered_by_config():
    t = team("A", action(1), action(30), action(80), action(200), current_day=200)  # gaps: 28, 49, 119 days
    assert "  quiet periods: days 81-199 (119 days, between actions); days 31-79 (49 days, between actions)" in render(t)
    assert "  quiet periods: days 81-199 (119 days, between actions)\n" in render(t, top_n=1)
    assert "  quiet periods: -" in render(t, min_length_days=120)
    # the threshold is inclusive: 49 days is enough for min_length_days 49
    assert "days 31-79 (49 days" in render(t, min_length_days=49)


def test_render_features_busiest_day_singular():
    assert "  busiest day:   day 10 (1 decision)" in render(team("A", action(10)))


def test_render_features_team_without_actions():
    lines = render(team("Idle")).splitlines()
    assert "Idle: 0 actions, 0 decisions on 0 days (last day reached: 364)" in lines
    assert "  per category:  -" in lines
    assert "  quiet periods: -" in lines
    assert "  busiest day:   -" in lines


def test_render_features_partly_played_phases():
    text = render(team("A", action(10), current_day=100))
    assert ("  per phase:     opening 1, middle game 0 (played 45 of 236 days), "
            "final stretch 0 (played 0 of 73 days)") in text


def test_render_features_unknown_length():
    text = render(team("A", current_day=None), simulation_days=None)
    assert text.splitlines()[0] == "Phases: game length unknown"
    assert "per phase" not in text
    assert "(last day reached: unknown)" in text


def test_render_features_pending_unknown():
    text = render(team("A", action(10, pending=None)))
    assert "  pending at end: unknown" in text


# --- facts -------------------------------------------------------------------------------------------

def test_render_facts():
    facts = SessionFacts(issues=[], facts=[
        Fact(rule_id="quiet", section=Section.MIDDLE, teams=("A",), phases=(PhaseName.MIDDLE, PhaseName.FINAL),
             importance=3, magnitude=27, evidence={"first_quiet_day": 282, "last_quiet_day": 308, "length": 27},
             params={"non_decision_labels": "HR Charts"}),
        Fact(rule_id="idle", section=Section.OPENING, teams=("B", "C"), importance=5, magnitude=0, evidence={}),
    ])
    assert render_facts(facts).splitlines() == [
        "Facts: 2",
        "  [middle] quiet (importance 3): A",
        "      evidence: first_quiet_day 282, last_quiet_day 308, length 27; phases: middle game, final stretch",
        "      non_decision_labels: HR Charts",
        "  [opening] idle (importance 5): B, C",
        "      evidence: -; phases: -",
    ]


def test_render_fact_about_all_teams():
    f = Fact(rule_id="all", section=Section.OPENING, teams=(), all_teams=True, importance=2, magnitude=0, evidence={})
    assert "  [opening] all (importance 2): all teams" in render_facts(SessionFacts(facts=[f], issues=[]))


def test_render_no_facts():
    assert render_facts(SessionFacts(facts=[], issues=[])) == "Facts: 0"


# --- who wrote the sentences ---------------------------------------------------------------------

@pytest.mark.parametrize("accepted, expected", [
    (None, "Wording: template sentences (no LLM is set in .env)"),
    (9, "Wording: 9 of 9 sentences by the LLM (m)"),
    (4, "Wording: 4 of 9 sentences by the LLM (m), the others are template sentences"),
])
def test_render_wording(accepted, expected):
    rephrased = None if accepted is None else RephrasedReport(
        report=Report(sections=[], questions=[]), issues=[], accepted=accepted, total=9)
    assert render_wording(rephrased, "m") == expected
