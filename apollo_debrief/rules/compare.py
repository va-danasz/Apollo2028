"""Rule kinds that compare the categories of the teams' decisions."""

from statistics import median
from typing import ClassVar, Literal

from pydantic import Field

from apollo_debrief.config_models import ActionCatalog
from apollo_debrief.models import SessionFeatures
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
                    params={"category": catalog.category_label(category)},
                    category=category))
        return findings
