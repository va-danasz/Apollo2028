"""Rule kinds about the same action chosen several times."""

from typing import Literal

from apollo_debrief.config_models import OTHER_CATEGORY, ActionCatalog
from apollo_debrief.models import Action, PhaseName, SessionFeatures
from apollo_debrief.phases import phase_of
from apollo_debrief.rules.base import Finding, MinCountPerPhase, RuleBase
from apollo_debrief.rules.groups import RepeatedActionGroup


class RepeatedActionRule(RuleBase):
    """The team chose the same action at least `min_count` times within one phase.

    One finding for each such action and phase. Its days run from the first to the last time in that phase.
    Not a repetition: the same action several times on one day only (that is one larger decision). Action
    types that are not in the catalog are left out, because they have no readable name.
    """
    kind: Literal["repeated_action"]
    min_count: MinCountPerPhase
    group: RepeatedActionGroup | None = None

    EVIDENCE_KEYS = frozenset({"times", "first_day", "last_day"})
    PARAM_KEYS = frozenset({"action_done"})
    HAS_DAYS = True
    NEEDS_GAME_LENGTH = True  # for the phases

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        findings = []
        for t in features.teams:
            repeats: dict[tuple[PhaseName, str], list[Action]] = {}
            for a in t.decision_actions:
                if a.category != OTHER_CATEGORY:
                    repeats.setdefault((phase_of(a.purchase_day, features.phases), a.action_type), []).append(a)
            for (phase, action_type), actions in repeats.items():
                first, last = actions[0].purchase_day, actions[-1].purchase_day
                if len(actions) < self.min_count.of(phase) or first == last:
                    continue
                findings.append(Finding(
                    teams=(t.team,),
                    evidence={"times": len(actions), "first_day": first, "last_day": last},
                    magnitude=len(actions),
                    days=(first, last),
                    params={"action_done": catalog.action_done(action_type)},
                    action_type=action_type))
        return findings
