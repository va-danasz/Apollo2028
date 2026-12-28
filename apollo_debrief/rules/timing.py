"""Rule kinds about when the teams decided: late starts, quiet periods, busy periods."""

from typing import Literal

from pydantic import Field

from apollo_debrief.config_models import ActionCatalog
from apollo_debrief.models import Gap, GapKind, SessionFeatures
from apollo_debrief.rounding import round_half_up
from apollo_debrief.rules.base import Finding, RuleBase
from apollo_debrief.rules.groups import BusyGroup, FirstDecisionGroup, QuietGroup, SameGroup, SteadyGroup


class FirstDecisionRule(RuleBase):
    """The team's first decision came after the first `min_fraction` of the game.

    Its days are the quiet days before that decision (from day 1).
    """
    kind: Literal["first_decision"]
    min_fraction: float = Field(gt=0, lt=1)
    group: FirstDecisionGroup | None = None

    EVIDENCE_KEYS = frozenset({"first_decision_day"})
    HAS_DAYS = True
    NEEDS_GAME_LENGTH = True

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        after = max(1, round_half_up(self.min_fraction * features.simulation_days))
        return [Finding(teams=(t.team,), evidence={"first_decision_day": t.first_action_day},
                        magnitude=t.first_action_day, days=(1, t.first_action_day - 1))
                for t in features.teams if t.first_action_day is not None and t.first_action_day > after]


class NoDecisionsRule(RuleBase):
    """The team made no decisions at all (actions that do not count as a decision are ignored)."""
    kind: Literal["no_decisions"]
    group: SameGroup | None = None

    EVIDENCE_KEYS = frozenset()
    HAS_DAYS = False

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        return [Finding(teams=(t.team,), evidence={}, magnitude=0) for t in features.teams if t.decisions == 0]


QUIET_KEYS = frozenset({"first_quiet_day", "last_quiet_day", "length"})


def _quiet_finding(team: str, gap: Gap) -> Finding:
    """A quiet period of a team as a finding, with QUIET_KEYS as evidence."""
    return Finding(
        teams=(team,),
        evidence={"first_quiet_day": gap.first_quiet_day, "last_quiet_day": gap.last_quiet_day, "length": gap.length},
        magnitude=gap.length,
        days=(gap.first_quiet_day, gap.last_quiet_day))


class QuietPeriodRule(RuleBase):
    """A quiet period (days without decisions) of at least `min_length_days`, of the given gap kinds.

    One finding per quiet period. The days after the last decision count only if the team played to the end
    (TeamFeatures.gaps_while_playing).
    """
    kind: Literal["quiet_period"]
    min_length_days: int = Field(ge=1)
    gap_kinds: list[GapKind] = Field(default=[GapKind.BETWEEN], min_length=1)
    group: QuietGroup | None = None

    EVIDENCE_KEYS = QUIET_KEYS
    HAS_DAYS = True

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        return [_quiet_finding(t.team, g) for t in features.teams for g in t.gaps_while_playing
                if g.kind in self.gap_kinds and g.length >= self.min_length_days]


class LongestQuietPeriodRule(RuleBase):
    """The longest quiet period of the session, if it stands out from the other teams.

    It lasts at least `min_length_days`, and at least `min_lead_days` more than the longest quiet period of
    any other team. Every kind of quiet period is compared, so that "the longest" is true: also before the
    first decision, and after the last one if the team played to the end. At most one finding; none if a
    team made no decisions at all, because that team was quiet for longer.
    """
    kind: Literal["longest_quiet_period"]
    min_length_days: int = Field(ge=1)
    min_lead_days: int = Field(ge=1)

    EVIDENCE_KEYS = QUIET_KEYS
    HAS_DAYS = True

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        if len(features.teams) < 2 or any(t.decisions == 0 for t in features.teams):
            return []
        longest = [(t.team, t.gaps_while_playing[0]) for t in features.teams if t.gaps_while_playing]
        longest.sort(key=lambda item: -item[1].length)
        if not longest:
            return []
        team, gap = longest[0]
        second = longest[1][1].length if len(longest) > 1 else 0  # 0: no other team had a quiet day
        if gap.length < self.min_length_days or gap.length - second < self.min_lead_days:
            return []
        return [_quiet_finding(team, gap)]


class BusyPeriodRule(RuleBase):
    """The `window_days` days in a row with the most decisions of the team, if at least `min_decisions`.

    At most one finding per team. Its days run from the first to the last decision in that window, so they
    may be fewer than window_days. Ties: the shorter period, then the earlier one.
    """
    kind: Literal["busy_period"]
    window_days: int = Field(ge=1)
    min_decisions: int = Field(ge=2)
    group: BusyGroup | None = None

    EVIDENCE_KEYS = frozenset({"first_busy_day", "last_busy_day", "decisions_in_period", "decisions"})
    HAS_DAYS = True

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        findings = []
        for t in features.teams:
            # One window starting at each decision: the busiest window always starts with a decision.
            windows = [[d for d in t.decision_days if first <= d < first + self.window_days]
                       for first in dict.fromkeys(t.decision_days)]
            days = max(windows, key=lambda w: (len(w), w[0] - w[-1], -w[0]), default=[])
            if len(days) >= self.min_decisions:
                findings.append(Finding(
                    teams=(t.team,),
                    evidence={"first_busy_day": days[0], "last_busy_day": days[-1],
                              "decisions_in_period": len(days), "decisions": t.decisions},
                    magnitude=len(days),
                    days=(days[0], days[-1])))
        return findings


class SteadyPaceRule(RuleBase):
    """The team decided throughout the game: none of its quiet periods was longer than `max_quiet_days`.

    The days before the first and after the last decision count too. Only teams that played the whole game.
    """
    kind: Literal["steady_pace"]
    max_quiet_days: int = Field(ge=1)
    group: SteadyGroup | None = None

    EVIDENCE_KEYS = frozenset({"longest_quiet_days"})
    HAS_DAYS = False  # about the whole game
    NEEDS_GAME_LENGTH = True  # to know which teams played the whole game

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        findings = []
        for t in features.teams:
            longest = max((g.length for g in t.gaps), default=0)
            if t.decisions and t.played_to_the_end and longest <= self.max_quiet_days:
                findings.append(Finding(teams=(t.team,), evidence={"longest_quiet_days": longest},
                                        magnitude=-longest))  # the shorter, the steadier
        return findings
