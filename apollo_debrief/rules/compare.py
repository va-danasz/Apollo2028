"""Rule kinds that compare the teams with each other."""

from statistics import median
from typing import ClassVar, Literal

from pydantic import Field

from apollo_debrief.config_models import ActionCatalog
from apollo_debrief.models import Gap, GapKind, PhaseName, SessionFeatures, TeamFeatures
from apollo_debrief.rounding import round_half_up
from apollo_debrief.rules.base import Finding, RuleBase
from apollo_debrief.rules.groups import CategoryGroup
from apollo_debrief.rules.shares import category_shares


class CategoryOutlierRule(RuleBase):
    """A category took up a much larger share of the team's decisions than is typical for the other teams.

    Shares are percentages of a team's decisions, so teams with many and few decisions can be compared;
    categories that do not count as a decision are left out. "Typical" is the median of the other teams.
    Only teams that played the whole game and made a decision are compared, and only if there are at
    least MIN_TEAMS of them. One finding per category in which a team stands out.
    """
    kind: Literal["category_outlier"]
    min_difference: float = Field(gt=0, le=100)  # percentage points above the others' median
    min_count: int = Field(ge=1)  # decisions of the team in the category
    group: CategoryGroup | None = None

    EVIDENCE_KEYS = frozenset({"category_decisions", "decisions", "share", "others_share"})
    PARAM_KEYS = frozenset({"category"})
    HAS_DAYS = False
    NEEDS_GAME_LENGTH = True  # to know which teams played the whole game
    MIN_TEAMS: ClassVar[int] = 3  # with fewer there is no "typical" to compare with

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        findings = []
        for category in filter(catalog.counts_as_decision, catalog.categories):
            shares = category_shares(features, category)
            if len(shares) < self.MIN_TEAMS:
                return []
            for t in (t for t in features.teams if t.team in shares):
                others = median(share for name, share in shares.items() if name != t.team)
                difference = shares[t.team] - others
                if difference < self.min_difference or t.category_counts[category] < self.min_count:
                    continue
                findings.append(Finding(
                    teams=(t.team,),
                    evidence={"category_decisions": t.category_counts[category], "decisions": t.decisions,
                              "share": round_half_up(shares[t.team]), "others_share": round_half_up(others)},
                    magnitude=float(difference),
                    params={"category": catalog.category_label(category)}))
        return findings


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

    EVIDENCE_KEYS = frozenset({"first_quiet_day", "last_quiet_day", "length"})
    HAS_DAYS = True

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        if len(features.teams) < 2 or any(t.decisions == 0 for t in features.teams):
            return []
        longest = [(t.team, self._longest(t)) for t in features.teams]
        longest.sort(key=lambda item: -(item[1].length if item[1] else 0))
        (team, gap), (_, second) = longest[:2]
        if gap is None or gap.length < self.min_length_days:
            return []
        if gap.length - (second.length if second else 0) < self.min_lead_days:
            return []
        return [Finding(teams=(team,), magnitude=gap.length, days=(gap.first_quiet_day, gap.last_quiet_day),
                        evidence={"first_quiet_day": gap.first_quiet_day, "last_quiet_day": gap.last_quiet_day,
                                  "length": gap.length})]

    @staticmethod
    def _longest(team: TeamFeatures) -> Gap | None:
        """After the last decision a team that stopped early was not quiet: it no longer played."""
        played_to_the_end = PhaseName.FINAL in team.complete_phases
        return next((g for g in team.gaps if g.kind != GapKind.AFTER_LAST or played_to_the_end), None)
