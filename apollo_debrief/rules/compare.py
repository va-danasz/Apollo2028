"""Rule kinds that compare the teams with each other."""

from fractions import Fraction
from statistics import median
from typing import ClassVar, Literal

from pydantic import Field

from apollo_debrief.config_models import ActionCatalog
from apollo_debrief.models import SessionFeatures
from apollo_debrief.rounding import round_half_up
from apollo_debrief.rules.base import Finding, RuleBase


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

    EVIDENCE_KEYS = frozenset({"category_decisions", "decisions", "share", "others_share"})
    PARAM_KEYS = frozenset({"category"})
    HAS_DAYS = False
    NEEDS_GAME_LENGTH = True  # to know which teams played the whole game
    MIN_TEAMS: ClassVar[int] = 3  # with fewer there is no "typical" to compare with

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        teams = [t for t in features.teams if t.decisions and len(t.complete_phases) == len(features.phases)]
        if len(teams) < self.MIN_TEAMS:
            return []
        findings = []
        for category in filter(catalog.counts_as_decision, catalog.categories):
            # Fractions: exact, so a difference of exactly min_difference is never lost to rounding.
            shares = {t.team: Fraction(100 * t.category_counts[category], t.decisions) for t in teams}
            for t in teams:
                others = median(share for name, share in shares.items() if name != t.team)
                difference = shares[t.team] - others
                if difference < self.min_difference or t.category_counts[category] < self.min_count:
                    continue
                findings.append(Finding(
                    team=t.team,
                    evidence={"category_decisions": t.category_counts[category], "decisions": t.decisions,
                              "share": round_half_up(shares[t.team]), "others_share": round_half_up(others)},
                    magnitude=float(difference),
                    params={"category": catalog.category_label(category)}))
        return findings
