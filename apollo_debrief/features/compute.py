"""Features step: per-team timing and mix of actions, computed from the loaded session.

All days are purchase days: the day a team decided to act. (activation_day only says when
the game applied the action, after a delay the team does not choose.)
Timing uses only actions whose category counts as a decision (config/actions.yaml).
"""

import math
from collections import Counter

from apollo_debrief.config_models import OTHER_CATEGORY, ActionCatalog, Config, PhasesConfig
from apollo_debrief.issues import DataIssue, IssueCode
from apollo_debrief.models import (
    BusiestDay,
    Gap,
    GapKind,
    LoadedSession,
    Phase,
    PhaseName,
    SessionFeatures,
    Team,
    TeamFeatures,
)


def round_half_up(x: float) -> int:
    """Ordinary rounding (2.5 -> 3). Python's round() would round 2.5 to 2."""
    return math.floor(x + 0.5)


def game_length(session: LoadedSession, issues: list[DataIssue]) -> int | None:
    """The session's simulation_days; if missing, the latest day seen in the data (with a warning)."""
    if session.simulation_days is not None:
        return session.simulation_days
    seen = [t.current_day for t in session.teams if t.current_day is not None]
    seen += [a.purchase_day for t in session.teams for a in t.actions]
    if not seen:
        issues.append(DataIssue(code=IssueCode.GAME_LENGTH_UNKNOWN,
                                    message="game length unknown: actions are not split into phases"))
        return None
    estimate = max(seen)
    issues.append(DataIssue(code=IssueCode.GAME_LENGTH_ESTIMATED,
                                message=f"game length missing; using the latest day in the data ({estimate})"))
    return estimate


def make_phases(length: int, cfg: PhasesConfig) -> list[Phase]:
    """Split days 1..length into opening, middle and final stretch (inclusive day ranges)."""
    opening_last = max(1, round_half_up(cfg.opening_until * length))
    final_first = max(opening_last + 1, round_half_up(cfg.final_from * length) + 1)
    return [
        Phase(name=PhaseName.OPENING, first_day=1, last_day=opening_last),
        Phase(name=PhaseName.MIDDLE, first_day=opening_last + 1, last_day=final_first - 1),
        Phase(name=PhaseName.FINAL, first_day=final_first, last_day=length),
    ]


def phase_of(day: int, phases: list[Phase]) -> PhaseName:
    """The phase of a day. Days before the opening count as opening, days after the end as final."""
    opening, _, final = phases
    if day <= opening.last_day:
        return PhaseName.OPENING
    if day >= final.first_day:
        return PhaseName.FINAL
    return PhaseName.MIDDLE


def find_gaps(action_days: list[int], last_day_reached: int | None) -> list[Gap]:
    """Every quiet period (at least one day long), longest first (ties: the earlier one first).

    `action_days` must be sorted and distinct. A team with no actions has no gaps.
    Day 1 is taken as the first day a purchase is possible.
    Which gaps are long enough to mention is decided later (rules.yaml, and gaps in config.yaml for --features).
    """
    if not action_days:
        return []
    gaps = [Gap(kind=GapKind.BEFORE_FIRST, first_quiet_day=1, last_quiet_day=action_days[0] - 1)]
    gaps += [Gap(kind=GapKind.BETWEEN, first_quiet_day=a + 1, last_quiet_day=b - 1)
             for a, b in zip(action_days, action_days[1:])]
    if last_day_reached is not None:
        gaps.append(Gap(kind=GapKind.AFTER_LAST, first_quiet_day=action_days[-1] + 1, last_quiet_day=last_day_reached))
    gaps = [g for g in gaps if g.length >= 1]
    gaps.sort(key=lambda g: (-g.length, g.first_quiet_day))
    return gaps


def days_played(phase: Phase, last_day_reached: int | None) -> int:
    """Days of `phase` up to and including last_day_reached (all of it if that is unknown)."""
    last = phase.last_day if last_day_reached is None else min(phase.last_day, last_day_reached)
    return max(0, last - phase.first_day + 1)


def busiest_day(per_day: Counter[int]) -> BusiestDay | None:
    if not per_day:
        return None
    day, count = min(per_day.items(), key=lambda item: (-item[1], item[0]))
    return BusiestDay(day=day, count=count)


def team_features(team: Team, length: int | None, phases: list[Phase], catalog: ActionCatalog) -> TeamFeatures:
    days = [a.purchase_day for a in team.actions if catalog.counts_as_decision(a.category)]
    per_day = Counter(days)
    last_day_reached = team.current_day if team.current_day is not None else length

    phase_days_played = {p.name: days_played(p, last_day_reached) for p in phases}
    complete_phases = [p.name for p in phases if phase_days_played[p.name] == p.last_day - p.first_day + 1]

    phase_counts: dict[PhaseName, int] = {}
    if phases:
        phase_counts = dict.fromkeys(PhaseName, 0)
        for day in days:
            phase_counts[phase_of(day, phases)] += 1

    used = Counter(a.category for a in team.actions)
    category_counts = {c: used[c] for c in catalog.categories}
    if used[OTHER_CATEGORY]:
        category_counts[OTHER_CATEGORY] = used[OTHER_CATEGORY]

    return TeamFeatures(
        team=team.name,
        total_actions=len(team.actions),
        decisions=len(days),
        decision_days=sorted(days),
        active_days=len(per_day),
        first_action_day=min(days, default=None),
        last_action_day=max(days, default=None),
        last_day_reached=last_day_reached,
        phase_counts=phase_counts,
        phase_days_played=phase_days_played,
        complete_phases=complete_phases,
        category_counts=category_counts,
        gaps=find_gaps(sorted(per_day), last_day_reached),
        pending_at_end=(None if any(a.pending is None for a in team.actions)
                        else sum(1 for a in team.actions if a.pending)),
        busiest_day=busiest_day(per_day),
        non_decisions=[a for a in team.actions if not catalog.counts_as_decision(a.category)],
    )


def compute_features(session: LoadedSession, catalog: ActionCatalog, config: Config) -> SessionFeatures:
    """Features for every team, in the order of `session.teams`."""
    issues: list[DataIssue] = []
    length = game_length(session, issues)
    phases = make_phases(length, config.phases) if length is not None else []
    return SessionFeatures(
        simulation_days=length,
        phases=phases,
        teams=[team_features(t, length, phases, catalog) for t in session.teams],
        issues=issues,
    )
