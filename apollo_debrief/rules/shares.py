"""The teams' category shares, used by the rule kinds and groups that compare teams."""

from fractions import Fraction

from apollo_debrief.models import SessionFeatures


def category_shares(features: SessionFeatures, category: str) -> dict[str, Fraction]:
    """The category's share of each team's decisions, in %, for the teams that can be compared.

    These played the whole game and made a decision. Fractions are exact, so a difference of exactly a
    rule's threshold is never lost to rounding.
    """
    return {t.team: Fraction(100 * t.category_counts[category], t.decisions) for t in features.teams
            if t.decisions and len(t.complete_phases) == len(features.phases)}
