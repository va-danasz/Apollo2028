"""Rule kinds about what a team concentrated on within one phase."""

from collections import Counter
from typing import Annotated, Literal

from pydantic import Field

from apollo_debrief.config_models import OTHER_CATEGORY, ActionCatalog
from apollo_debrief.models import SessionFeatures
from apollo_debrief.phases import PHASE_NAMES, phase_of
from apollo_debrief.rules.base import Finding, MinCountPerPhase, PerPhase, RuleBase
from apollo_debrief.rules.groups import PhaseFocusGroup

# Above 50, so that at most one category per phase can reach it, and "most of their decisions" is true.
MinSharePerPhase = PerPhase[Annotated[float, Field(gt=50, le=100)]]


class PhaseFocusRule(RuleBase):
    """The team used at least `min_share` % of its decisions in a phase on one category, and at least `min_count`.

    Not compared with the other teams (see category_outlier for that). Only phases the team played to their
    last day. Decisions that are not in the catalog count in the total, but are never the focus.
    """
    kind: Literal["phase_focus"]
    min_share: MinSharePerPhase
    min_count: MinCountPerPhase
    group: PhaseFocusGroup | None = None

    EVIDENCE_KEYS = frozenset({"category_decisions", "phase_decisions"})
    PARAM_KEYS = frozenset({"category", "phase"})
    HAS_DAYS = True
    NEEDS_GAME_LENGTH = True  # for the phases

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        findings = []
        for t in features.teams:
            for phase in (p for p in features.phases if p.name in t.complete_phases):
                counts = Counter(a.category for a in t.decision_actions
                                 if phase_of(a.purchase_day, features.phases) == phase.name)
                total = counts.total()
                for category, count in counts.items():
                    if (category == OTHER_CATEGORY or count < self.min_count.of(phase.name)
                            or 100 * count < self.min_share.of(phase.name) * total):
                        continue
                    findings.append(Finding(
                        teams=(t.team,),
                        evidence={"category_decisions": count, "phase_decisions": total},
                        magnitude=count,
                        days=(phase.first_day, phase.last_day),
                        params={"category": catalog.category_label(category), "phase": PHASE_NAMES[phase.name]},
                        category=category))
        return findings
