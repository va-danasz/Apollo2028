"""Rule kinds about teams that are like each other."""

from fractions import Fraction
from itertools import combinations
from typing import Literal

from pydantic import Field

from apollo_debrief.config_models import OTHER_CATEGORY, ActionCatalog
from apollo_debrief.models import SessionFeatures, TeamFeatures
from apollo_debrief.rounding import round_half_up
from apollo_debrief.rules.base import Finding, RuleBase

Mix = dict[str, Fraction]  # category -> its share of the team's decisions, in %


def category_mix(team: TeamFeatures, catalog: ActionCatalog) -> Mix:
    """The share of every category that counts as a decision, "other" included. The team must have decisions."""
    return {c: Fraction(100 * team.category_counts.get(c, 0), team.decisions)
            for c in catalog.category_order() if catalog.counts_as_decision(c)}


def mix_difference(a: Mix, b: Mix) -> Fraction:
    """How many % of its decisions one team would have to make in other categories to have the other team's mix."""
    return sum((abs(a[c] - b[c]) for c in a), Fraction(0)) / 2


def top_category(mix: Mix) -> str | None:
    """The category with the largest share; None if there is a tie, or if it is "other" (it says nothing)."""
    top = max(mix, key=mix.get)
    return top if top != OTHER_CATEGORY and list(mix.values()).count(mix[top]) == 1 else None


class SimilarMixRule(RuleBase):
    """Teams that divided their decisions among the categories in a similar way, with the same category first.

    Any two teams of a finding differ by at most `max_difference` (see mix_difference). Only teams that played
    the whole game and made at least `min_decisions`, because with few decisions a match can be a coincidence.
    A team is in at most one finding: the two closest teams start one, then the closest team that fits all of
    its teams is added, and so on.
    """
    kind: Literal["similar_mix"]
    max_difference: float = Field(ge=0, lt=100)  # % of the decisions
    min_decisions: int = Field(ge=1)
    template_same_share: str = Field(min_length=1)  # used instead of template if min_share and max_share are equal

    EVIDENCE_KEYS = frozenset({"min_share", "max_share"})
    PARAM_KEYS = frozenset({"category"})
    TEXTS = ("template", "template_same_share", "question")
    TEAM_PLACEHOLDER = "teams"
    HAS_DAYS = False
    NEEDS_GAME_LENGTH = True  # to know which teams played the whole game

    def template_for(self, evidence: dict[str, int]) -> str:
        return self.template_same_share if evidence["min_share"] == evidence["max_share"] else self.template

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        mixes = {t.team: category_mix(t, catalog) for t in features.teams
                 if t.played_to_the_end and t.decisions >= self.min_decisions}
        by_top: dict[str, list[str]] = {}
        for team, mix in mixes.items():
            if (top := top_category(mix)) is not None:
                by_top.setdefault(top, []).append(team)

        findings = []
        for category, left in by_top.items():
            while group := self._closest(left, mixes):
                left = [t for t in left if t not in group]
                teams = [t for t in mixes if t in group]  # in the order of the session
                shares = [round_half_up(mixes[t][category]) for t in teams]
                widest = max(mix_difference(mixes[a], mixes[b]) for a, b in combinations(teams, 2))
                findings.append(Finding(
                    teams=tuple(teams), evidence={"min_share": min(shares), "max_share": max(shares)},
                    magnitude=-float(widest),  # the closest teams first
                    params={"category": catalog.category_label(category)}, category=category))
        return findings

    def _closest(self, teams: list[str], mixes: dict[str, Mix]) -> list[str]:
        """The closest two teams, and every team that can still be added to them; empty if no two are close enough."""
        def distance(group: tuple[str, ...]) -> Fraction:
            return max(mix_difference(mixes[a], mixes[b]) for a, b in combinations(group, 2))

        candidates, group = list(combinations(teams, 2)), ()
        while candidates and distance(best := min(candidates, key=distance)) <= self.max_difference:
            group = best
            candidates = [(*group, t) for t in teams if t not in group]
        return list(group)
