"""Rule kinds about when one team decided: late starts, quiet periods, busy periods."""

from typing import Literal

from pydantic import Field

from apollo_debrief.config_models import ActionCatalog
from apollo_debrief.models import GapKind, PhaseName, SessionFeatures
from apollo_debrief.rounding import round_half_up
from apollo_debrief.rules.base import Finding, RuleBase
from apollo_debrief.rules.groups import BusyGroup, FirstDecisionGroup, QuietGroup, SameGroup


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


class QuietPeriodRule(RuleBase):
    """A quiet period (days without decisions) of at least `min_length_days`, of the given gap kinds.

    One finding per quiet period. A quiet period after the last decision is used only if the team
    played the final stretch to its end; otherwise the team stopped playing rather than went quiet.
    """
    kind: Literal["quiet_period"]
    min_length_days: int = Field(ge=1)
    gap_kinds: list[GapKind] = Field(default=[GapKind.BETWEEN], min_length=1)
    group: QuietGroup | None = None

    EVIDENCE_KEYS = frozenset({"first_quiet_day", "last_quiet_day", "length"})
    HAS_DAYS = True

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        findings = []
        for t in features.teams:
            for g in t.gaps:
                if g.kind not in self.gap_kinds or g.length < self.min_length_days:
                    continue
                if g.kind == GapKind.AFTER_LAST and PhaseName.FINAL not in t.complete_phases:
                    continue
                findings.append(Finding(
                    teams=(t.team,),
                    evidence={"first_quiet_day": g.first_quiet_day, "last_quiet_day": g.last_quiet_day,
                              "length": g.length},
                    magnitude=g.length,
                    days=(g.first_quiet_day, g.last_quiet_day)))
        return findings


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
