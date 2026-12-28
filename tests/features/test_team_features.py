"""Per-team features and the whole Features step (team_features, compute_features)."""

from apollo_debrief.config_models import OTHER_CATEGORY
from apollo_debrief.features.compute import compute_features, team_features
from apollo_debrief.phases import make_phases
from apollo_debrief.issues import IssueCode
from apollo_debrief.models import GapKind, PhaseName
from builders import action, codes, make_catalog, make_config, session, team

O, M, F = PhaseName.OPENING, PhaseName.MIDDLE, PhaseName.FINAL


def features(t, length=364):
    phases = make_phases(length, make_config().phases) if length is not None else []
    return team_features(t, length, phases, make_catalog())


# --- counts and timing -------------------------------------------------------------------

def test_typical_team():
    f = features(team("A",
                      action(1, "unlock_hr_charts"),
                      action(3), action(3, "hire_nurse"),
                      action(100, "peer_support"),
                      action(300), action(363, "hire_nurse", pending=True)))
    assert f.team == "A"
    assert f.total_actions == 6
    assert f.decisions == 5  # the dashboard unlock is not a decision
    assert f.decision_days == [3, 3, 100, 300, 363]
    assert [(a.purchase_day, a.action_type) for a in f.decision_actions] == [
        (3, "hire_doctor"), (3, "hire_nurse"), (100, "peer_support"), (300, "hire_doctor"), (363, "hire_nurse")]
    assert f.active_days == 4  # 3, 100, 300, 363
    assert (f.first_action_day, f.last_action_day) == (3, 363)
    assert f.last_day_reached == 364
    assert f.phase_counts == {O: 2, M: 1, F: 2}
    assert list(f.phase_counts) == [O, M, F]  # game order
    assert f.complete_phases == [O, M, F]
    assert f.phase_days_played == {O: 55, M: 236, F: 73}
    assert f.category_counts == {"staffing": 4, "staff_wellbeing": 1, "dashboard": 1}
    assert f.pending_at_end == 1
    assert (f.busiest_day.day, f.busiest_day.count) == (3, 2)
    assert [(g.kind, g.first_quiet_day, g.last_quiet_day) for g in f.gaps] == [
        (GapKind.BETWEEN, 101, 299), (GapKind.BETWEEN, 4, 99), (GapKind.BETWEEN, 301, 362),
        (GapKind.BEFORE_FIRST, 1, 2), (GapKind.AFTER_LAST, 364, 364)]


def test_team_without_actions():
    f = features(team("Idle"))
    assert (f.total_actions, f.decisions, f.active_days) == (0, 0, 0)
    assert f.first_action_day is None and f.last_action_day is None
    assert f.phase_counts == {O: 0, M: 0, F: 0}
    assert f.category_counts == {"staffing": 0, "staff_wellbeing": 0, "dashboard": 0}
    assert f.gaps == []
    assert f.busiest_day is None
    assert f.pending_at_end == 0


def test_only_dashboard_unlocks():
    f = features(team("A", action(1, "unlock_hr_charts"), action(2, "unlock_hr_charts")))
    assert (f.total_actions, f.decisions, f.active_days) == (2, 0, 0)
    assert f.first_action_day is None
    assert f.phase_counts == {O: 0, M: 0, F: 0}
    assert f.gaps == []
    assert f.busiest_day is None
    assert f.category_counts["dashboard"] == 2
    assert [a.purchase_day for a in f.non_decisions] == [1, 2]


def test_non_decisions_are_the_actions_left_out_of_the_timing():
    f = features(team("A", action(1, "unlock_hr_charts"), action(3), action(40, "unlock_hr_charts"),
                      action(50, "buy_unknown_thing")))
    assert [(a.purchase_day, a.action_type) for a in f.non_decisions] == [(1, "unlock_hr_charts"),
                                                                         (40, "unlock_hr_charts")]


def test_dashboard_unlocks_do_not_break_quiet_periods():
    f = features(team("A", action(10), action(50, "unlock_hr_charts"), action(100)))
    assert [(g.first_quiet_day, g.last_quiet_day) for g in f.gaps] == [(101, 364), (11, 99), (1, 9)]


def test_dashboard_unlocks_do_not_make_the_busiest_day():
    f = features(team("A", *(action(1, "unlock_hr_charts") for _ in range(5)), action(20)))
    assert (f.busiest_day.day, f.busiest_day.count) == (20, 1)


def test_many_actions_on_one_day():
    f = features(team("A", *(action(40) for _ in range(7))))
    assert (f.decisions, f.active_days) == (7, 1)
    assert (f.busiest_day.day, f.busiest_day.count) == (40, 7)
    assert f.phase_counts == {O: 7, M: 0, F: 0}


def test_phase_boundary_days():
    f = features(team("A", action(55), action(56), action(291), action(292)))
    assert f.phase_counts == {O: 1, M: 2, F: 1}


# --- categories -----------------------------------------------------------------------------

def test_unknown_type_is_other_and_counts_as_decision():
    f = features(team("A", action(10, "buy_helicopter"), action(20)))
    assert f.decisions == 2
    assert f.category_counts == {"staffing": 1, "staff_wellbeing": 0, "dashboard": 0, OTHER_CATEGORY: 1}
    assert list(f.category_counts)[-1] == OTHER_CATEGORY


def test_other_left_out_when_unused():
    assert OTHER_CATEGORY not in features(team("A", action(10))).category_counts


# --- pending ------------------------------------------------------------------------------

def test_pending_unknown_if_any_action_unknown():
    f = features(team("A", action(10, pending=True), action(20, pending=None)))
    assert f.pending_at_end is None


def test_pending_counts():
    f = features(team("A", action(360, pending=True), action(361, pending=True), action(10)))
    assert f.pending_at_end == 2


# --- teams that stopped early, and unknown days -------------------------------------------------

def test_team_stopped_early():
    f = features(team("A", action(10), action(90), current_day=100))
    assert f.last_day_reached == 100
    assert f.phase_days_played == {O: 55, M: 45, F: 0}
    assert f.complete_phases == [O]
    assert [(g.kind, g.first_quiet_day, g.last_quiet_day) for g in f.gaps] == [
        (GapKind.BETWEEN, 11, 89), (GapKind.AFTER_LAST, 91, 100), (GapKind.BEFORE_FIRST, 1, 9)]


def test_team_stopped_on_the_last_opening_day():
    f = features(team("A", current_day=55))
    assert f.complete_phases == [O]
    assert f.phase_days_played == {O: 55, M: 0, F: 0}


def test_team_stopped_one_day_before_the_end():
    f = features(team("A", current_day=363))
    assert f.complete_phases == [O, M]
    assert f.phase_days_played[F] == 72


def test_current_day_unknown_uses_game_length():
    f = features(team("A", action(10), current_day=None))
    assert f.last_day_reached == 364
    assert f.complete_phases == [O, M, F]
    assert f.gaps[0].last_quiet_day == 364


def test_game_length_unknown():
    f = features(team("A", action(10), action(200), current_day=None), length=None)
    assert f.last_day_reached is None
    assert f.phase_counts == {}
    assert f.phase_days_played == {}
    assert f.complete_phases == []
    # no gap after the last action: the end is unknown
    assert [g.kind for g in f.gaps] == [GapKind.BETWEEN, GapKind.BEFORE_FIRST]


def test_game_length_unknown_but_current_day_known():
    f = features(team("A", action(10), current_day=50), length=None)
    assert f.last_day_reached == 50
    assert f.phase_counts == {}
    assert f.gaps[0].kind == GapKind.AFTER_LAST


# --- compute_features --------------------------------------------------------------------------

def test_compute_features_keeps_team_order_and_session_phases():
    s = session(team("Zeta", action(5)), team("Alpha"), team("Mid", action(300)))
    result = compute_features(s, make_catalog(), make_config())
    assert [t.team for t in result.teams] == ["Zeta", "Alpha", "Mid"]
    assert result.simulation_days == 364
    assert [(p.first_day, p.last_day) for p in result.phases] == [(1, 55), (56, 291), (292, 364)]
    assert result.issues == []


def test_compute_features_does_not_repeat_load_issues():
    from apollo_debrief.issues import DataIssue
    load_issue = DataIssue(code=IssueCode.PENDING_AT_END, message="m")
    s = session(team("A"), issues=[load_issue])
    assert compute_features(s, make_catalog(), make_config()).issues == []


def test_compute_features_estimated_length():
    s = session(team("A", action(250), current_day=None), simulation_days=None)
    result = compute_features(s, make_catalog(), make_config())
    assert result.simulation_days == 250
    assert result.phases[-1].last_day == 250
    assert codes(result.issues) == [IssueCode.GAME_LENGTH_ESTIMATED]


def test_compute_features_unknown_length():
    s = session(team("A", current_day=None), simulation_days=None)
    result = compute_features(s, make_catalog(), make_config())
    assert result.simulation_days is None
    assert result.phases == []
    assert result.teams[0].phase_counts == {}
    assert codes(result.issues) == [IssueCode.GAME_LENGTH_UNKNOWN]


def test_compute_features_empty_session():
    result = compute_features(session(), make_catalog(), make_config())
    assert result.teams == []
    assert result.phases  # the session still has a game length


def test_compute_features_is_deterministic():
    s = session(team("A", action(5), action(5, "hire_nurse"), action(80, "peer_support")), team("B", action(200)))
    first = compute_features(s, make_catalog(), make_config()).model_dump()
    second = compute_features(s, make_catalog(), make_config()).model_dump()
    assert first == second


# --- playing to the end ----------------------------------------------------------------------------------

def test_days_after_the_last_decision_count_only_for_a_team_that_played_to_the_end():
    finished = features(team("A", action(10), action(100)))
    stopped = features(team("A", action(10), action(100), current_day=300))
    assert finished.played_to_the_end and not stopped.played_to_the_end
    assert [g.first_quiet_day for g in finished.gaps_while_playing] == [101, 11, 1]  # longest first
    assert [g.first_quiet_day for g in stopped.gaps_while_playing] == [11, 1]
    assert len(stopped.gaps) == 3  # still shown by --features


def test_played_to_the_end_is_false_if_the_game_length_is_unknown():
    assert not features(team("A", action(10), current_day=None), length=None).played_to_the_end
