"""Features step: per-team timing and mix of actions, computed from the loaded session.

All days are purchase days: the day a team decided to act. (activation_day only says when
the game applied the action, after a delay the team does not choose.)
"""

import math
from collections import Counter

from apollo_debrief.config_models import OTHER_CATEGORY, ActionCatalog, Config, GapsConfig, PhasesConfig
from apollo_debrief.models import (
    BusiestDay,
    DataWarning,
    Gap,
    GapKind,
    LoadedSession,
    Phase,
    PhaseName,
    SessionFeatures,
    Team,
    TeamFeatures,
    WarningCode,
)


def _round_half_up(x: float) -> int:
    """Ordinary rounding (2.5 -> 3). Python's round() would round 2.5 to 2."""
    return math.floor(x + 0.5)


def game_length(session: LoadedSession, warnings: list[DataWarning]) -> int | None:
    """The session's simulation_days; if missing, the latest day seen in the data (with a warning)."""
    if session.simulation_days is not None:
        return session.simulation_days
    seen = [t.current_day for t in session.teams if t.current_day is not None]
    seen += [a.purchase_day for t in session.teams for a in t.actions]
    if not seen:
        warnings.append(DataWarning(code=WarningCode.GAME_LENGTH_UNKNOWN,
                                    message="game length unknown: actions are not split into phases"))
        return None
    estimate = max(seen)
    warnings.append(DataWarning(code=WarningCode.GAME_LENGTH_ESTIMATED,
                                message=f"game length missing; using the latest day in the data ({estimate})"))
    return estimate


def make_phases(length: int, cfg: PhasesConfig) -> list[Phase]:
    """Split days 1..length into opening, middle and final stretch (inclusive day ranges)."""
    opening_last = max(1, _round_half_up(cfg.opening_until * length))
    final_first = max(opening_last + 1, _round_half_up(cfg.final_from * length) + 1)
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


def find_gaps(action_days: list[int], last_day_reached: int | None, cfg: GapsConfig) -> list[Gap]:
    """The longest quiet periods, longest first (ties: the earlier one first).

    `action_days` must be sorted and distinct. A team with no actions has no gaps.
    """
    if not action_days:
        return []
    gaps = [Gap(kind=GapKind.BEFORE_FIRST, start_day=0, end_day=action_days[0])]
    gaps += [Gap(kind=GapKind.BETWEEN, start_day=a, end_day=b) for a, b in zip(action_days, action_days[1:])]
    if last_day_reached is not None and last_day_reached > action_days[-1]:
        gaps.append(Gap(kind=GapKind.AFTER_LAST, start_day=action_days[-1], end_day=last_day_reached))
    long_enough = [g for g in gaps if g.length >= cfg.min_length_days]
    long_enough.sort(key=lambda g: (-g.length, g.start_day))
    return long_enough[:cfg.top_n]


def busiest_day(per_day: Counter[int]) -> BusiestDay | None:
    if not per_day:
        return None
    day, count = min(per_day.items(), key=lambda item: (-item[1], item[0]))
    return BusiestDay(day=day, count=count)


def team_features(team: Team, length: int | None, phases: list[Phase],
                  catalog: ActionCatalog, cfg: Config) -> TeamFeatures:
    days = [a.purchase_day for a in team.actions]
    per_day = Counter(days)
    last_day_reached = team.current_day if team.current_day is not None else length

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
        total_actions=len(days),
        active_days=len(per_day),
        first_action_day=min(days, default=None),
        last_action_day=max(days, default=None),
        last_day_reached=last_day_reached,
        phase_counts=phase_counts,
        category_counts=category_counts,
        longest_gaps=find_gaps(sorted(per_day), last_day_reached, cfg.gaps),
        pending_at_end=sum(1 for a in team.actions if a.activation_day is None),
        busiest_day=busiest_day(per_day),
    )


def compute_features(session: LoadedSession, catalog: ActionCatalog, config: Config) -> SessionFeatures:
    """Features for every team, in the order of `session.teams`."""
    warnings: list[DataWarning] = []
    length = game_length(session, warnings)
    phases = make_phases(length, config.phases) if length is not None else []
    return SessionFeatures(
        simulation_days=length,
        phases=phases,
        teams=[team_features(t, length, phases, catalog, config) for t in session.teams],
        warnings=warnings,
    )
