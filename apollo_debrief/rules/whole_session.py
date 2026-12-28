"""Rule kinds about the whole session: one fact about all teams together, without naming them."""

from typing import ClassVar, Literal

from pydantic import Field

from apollo_debrief.config_models import ActionCatalog
from apollo_debrief.models import SessionFeatures
from apollo_debrief.rounding import round_half_up
from apollo_debrief.rules.base import Finding, RuleBase


class WholeSessionRule(RuleBase):
    """What these kinds share: no {team} placeholder, and no fact for fewer than MIN_TEAMS teams."""
    MIN_TEAMS: ClassVar[int] = 3  # "all 2 teams" would read badly, and says little
    TEAM_PLACEHOLDER = None
    HAS_DAYS = False


class AllStartedRule(WholeSessionRule):
    """Every team made its first decision within the first `max_fraction` of the game."""
    kind: Literal["all_started"]
    max_fraction: float = Field(gt=0, le=1)

    EVIDENCE_KEYS = frozenset({"team_count", "latest_first_day"})
    NEEDS_GAME_LENGTH = True

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        days = [t.first_action_day for t in features.teams]
        if len(days) < self.MIN_TEAMS or None in days or max(days) > round_half_up(self.max_fraction * features.simulation_days):
            return []
        return [Finding(teams=(), evidence={"team_count": len(days), "latest_first_day": max(days)}, magnitude=0)]


class TopCategoryRule(WholeSessionRule):
    """The category with the most decisions of all teams together; nothing if two categories tie.

    Every decision counts, also those of teams that stopped early or used an unknown action type.
    """
    kind: Literal["top_category"]

    EVIDENCE_KEYS = frozenset({"team_count", "category_decisions", "decisions", "share"})
    PARAM_KEYS = frozenset({"category"})

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        decisions = sum(t.decisions for t in features.teams)
        if len(features.teams) < self.MIN_TEAMS or not decisions:
            return []
        counts = {c: sum(t.category_counts.get(c, 0) for t in features.teams)
                  for c in catalog.category_order() if catalog.counts_as_decision(c)}
        top = max(counts, key=counts.get)
        if top not in catalog.categories or list(counts.values()).count(counts[top]) > 1:
            return []  # "Other" (unknown action types) says nothing, and a tie has no single top category
        return [Finding(teams=(), magnitude=0, params={"category": catalog.category_label(top)},
                        evidence={"team_count": len(features.teams), "category_decisions": counts[top],
                                  "decisions": decisions, "share": round_half_up(100 * counts[top] / decisions)})]


class DecisionRangeRule(WholeSessionRule):
    """The fewest and the most decisions of a team, without saying which teams these are.

    Nothing if a team stopped early (its count cannot be compared) or made no decisions (see no_decisions).
    """
    kind: Literal["decision_range"]
    template_same_number: str = Field(min_length=1)  # used instead of template if every team made as many decisions

    EVIDENCE_KEYS = frozenset({"team_count", "fewest", "most"})
    TEXTS = ("template", "template_same_number", "question")
    NEEDS_GAME_LENGTH = True  # to know which teams played the whole game

    def template_for(self, evidence: dict[str, int]) -> str:
        return self.template_same_number if evidence["fewest"] == evidence["most"] else self.template

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        teams = features.teams
        if len(teams) < self.MIN_TEAMS or not all(t.decisions and t.played_to_the_end for t in teams):
            return []
        counts = [t.decisions for t in teams]
        return [Finding(teams=(), evidence={"team_count": len(teams), "fewest": min(counts), "most": max(counts)},
                        magnitude=0)]
