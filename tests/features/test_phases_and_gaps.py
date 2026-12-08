"""Building blocks of the Features step: game length, phases, quiet periods, busiest day."""

from collections import Counter

import pytest

from apollo_debrief.config_models import GapsConfig, PhasesConfig
from apollo_debrief.features.compute import (
    _round_half_up,
    busiest_day,
    days_played,
    find_gaps,
    game_length,
    make_phases,
    phase_of,
)
from apollo_debrief.issues import IssueCode, Severity
from apollo_debrief.models import Gap, GapKind, Phase, PhaseName
from builders import action, codes, session, team

DEFAULT_PHASES = PhasesConfig(opening_until=0.15, final_from=0.80)


# --- rounding ------------------------------------------------------------------------------

@pytest.mark.parametrize("x, expected", [(2.5, 3), (3.5, 4), (2.4999, 2), (0.5, 1), (0.0, 0), (54.6, 55), (291.2, 291)])
def test_round_half_up(x, expected):
    assert _round_half_up(x) == expected


# --- game_length ---------------------------------------------------------------------------

def test_game_length_from_session():
    issues = []
    assert game_length(session(team("A", current_day=10), simulation_days=364), issues) == 364
    assert issues == []


def test_game_length_estimated_from_data():
    issues = []
    s = session(team("A", action(250), current_day=None), team("B", action(40), current_day=200),
                simulation_days=None)
    assert game_length(s, issues) == 250
    assert codes(issues) == [IssueCode.GAME_LENGTH_ESTIMATED]
    assert issues[0].severity == Severity.WARNING
    assert "(250)" in issues[0].message


def test_game_length_estimated_from_current_day_only():
    issues = []
    assert game_length(session(team("A", current_day=300), simulation_days=None), issues) == 300


@pytest.mark.parametrize("teams", [[], [team("A", current_day=None)]])
def test_game_length_unknown(teams):
    issues = []
    assert game_length(session(*teams, simulation_days=None), issues) is None
    assert codes(issues) == [IssueCode.GAME_LENGTH_UNKNOWN]
    assert issues[0].severity == Severity.ERROR


# --- make_phases -----------------------------------------------------------------------------

def test_phases_of_a_364_day_game():
    """The ranges documented in config/config.yaml."""
    assert make_phases(364, DEFAULT_PHASES) == [
        Phase(name=PhaseName.OPENING, first_day=1, last_day=55),
        Phase(name=PhaseName.MIDDLE, first_day=56, last_day=291),
        Phase(name=PhaseName.FINAL, first_day=292, last_day=364),
    ]


def test_phase_boundary_rounds_half_up():
    phases = make_phases(10, PhasesConfig(opening_until=0.25, final_from=0.75))  # 2.5 -> 3, 7.5 -> 8
    assert [(p.first_day, p.last_day) for p in phases] == [(1, 3), (4, 8), (9, 10)]


@pytest.mark.parametrize("length", range(1, 400))
def test_phases_cover_every_day_once(length):
    opening, middle, final = make_phases(length, DEFAULT_PHASES)
    assert [opening.name, middle.name, final.name] == list(PhaseName)
    assert opening.first_day == 1
    assert middle.first_day == opening.last_day + 1
    assert final.first_day == middle.last_day + 1
    assert final.last_day == length
    assert opening.last_day >= 1  # the opening is never empty


@pytest.mark.parametrize("length", range(3, 400))
def test_no_empty_phase_from_three_days(length):
    for p in make_phases(length, DEFAULT_PHASES):
        assert p.first_day <= p.last_day, p


@pytest.mark.parametrize("opening, final", [(0.01, 0.02), (0.98, 0.99), (0.4, 0.41)])
def test_extreme_phase_settings_still_cover_the_game(opening, final):
    phases = make_phases(364, PhasesConfig(opening_until=opening, final_from=final))
    assert phases[0].first_day == 1
    assert phases[1].first_day == phases[0].last_day + 1
    assert phases[2].first_day == phases[1].last_day + 1
    assert phases[2].last_day == 364


# --- phase_of ----------------------------------------------------------------------------------

@pytest.mark.parametrize("day, expected", [
    (0, PhaseName.OPENING),  # before day 1 counts as opening
    (1, PhaseName.OPENING),
    (55, PhaseName.OPENING),
    (56, PhaseName.MIDDLE),
    (291, PhaseName.MIDDLE),
    (292, PhaseName.FINAL),
    (364, PhaseName.FINAL),
    (500, PhaseName.FINAL),  # after the end counts as final
])
def test_phase_of(day, expected):
    assert phase_of(day, make_phases(364, DEFAULT_PHASES)) == expected


# --- days_played ---------------------------------------------------------------------------------

MIDDLE = Phase(name=PhaseName.MIDDLE, first_day=56, last_day=291)


@pytest.mark.parametrize("last_day_reached, expected", [
    (None, 236),  # unknown: all of it
    (364, 236),
    (291, 236),
    (290, 235),
    (100, 45),
    (56, 1),
    (55, 0),
    (1, 0),
    (0, 0),
])
def test_days_played(last_day_reached, expected):
    assert days_played(MIDDLE, last_day_reached) == expected


# --- find_gaps --------------------------------------------------------------------------------------

def gaps(days, last, min_length=21, top_n=2):
    return [(g.kind, g.first_quiet_day, g.last_quiet_day, g.length)
            for g in find_gaps(days, last, GapsConfig(min_length_days=min_length, top_n=top_n))]


def test_gap_length():
    assert Gap(kind=GapKind.BETWEEN, first_quiet_day=10, last_quiet_day=30).length == 21


def test_no_actions_no_gaps():
    assert gaps([], 364) == []


def test_all_three_kinds():
    result = gaps([30, 100], 200, min_length=1, top_n=10)
    assert result == [
        (GapKind.AFTER_LAST, 101, 200, 100),
        (GapKind.BETWEEN, 31, 99, 69),
        (GapKind.BEFORE_FIRST, 1, 29, 29),
    ]


def test_first_action_on_day_one_has_no_gap_before():
    assert gaps([1, 2, 3], 3, min_length=1, top_n=10) == []


def test_consecutive_days_have_no_gap():
    assert gaps([10, 11], 11, min_length=1, top_n=10) == [(GapKind.BEFORE_FIRST, 1, 9, 9)]


def test_min_length_is_inclusive():
    # before: 1-20 = 20 days, between: 22-42 = 21 days
    assert gaps([21, 43], 43) == [(GapKind.BETWEEN, 22, 42, 21)]


def test_top_n_keeps_the_longest():
    days = [1, 30, 80, 200]  # gaps between: 28, 49, 119
    assert gaps(days, 200, top_n=2) == [(GapKind.BETWEEN, 81, 199, 119), (GapKind.BETWEEN, 31, 79, 49)]
    assert len(gaps(days, 200, top_n=1)) == 1
    assert len(gaps(days, 200, top_n=10)) == 3


def test_ties_earlier_gap_first():
    assert gaps([1, 32, 63], 63, min_length=1, top_n=10) == [
        (GapKind.BETWEEN, 2, 31, 30), (GapKind.BETWEEN, 33, 62, 30)]


def test_unknown_last_day_has_no_gap_after():
    assert gaps([100], None, min_length=1) == [(GapKind.BEFORE_FIRST, 1, 99, 99)]


def test_action_on_last_day_has_no_gap_after():
    assert gaps([364], 364, min_length=1) == [(GapKind.BEFORE_FIRST, 1, 363, 363)]


def test_action_after_last_day_reached_has_no_gap_after():
    """An action bought after current_day (reported by the Load step) must not create a negative gap."""
    assert gaps([10, 250], 200, min_length=1, top_n=10) == [
        (GapKind.BETWEEN, 11, 249, 239), (GapKind.BEFORE_FIRST, 1, 9, 9)]


def test_whole_game_quiet_after_a_single_action():
    assert gaps([1], 364) == [(GapKind.AFTER_LAST, 2, 364, 363)]


# --- busiest_day ----------------------------------------------------------------------------------------

def test_busiest_day_none_without_actions():
    assert busiest_day(Counter()) is None


def test_busiest_day_most_actions():
    result = busiest_day(Counter({5: 1, 40: 3, 100: 2}))
    assert (result.day, result.count) == (40, 3)


def test_busiest_day_tie_earliest_wins():
    result = busiest_day(Counter({100: 2, 40: 2, 70: 2}))
    assert (result.day, result.count) == (40, 2)
