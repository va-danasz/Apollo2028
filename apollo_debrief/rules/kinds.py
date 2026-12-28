"""The list of rule kinds, and the model of config/rules.yaml.

Every rule in rules.yaml names a `kind`. The kind decides which settings the rule takes, which evidence
its facts carry (the numbers a sentence may mention) and how it is evaluated. The kinds are models next to
their evaluation code (timing.py, repeats.py, focus.py, compare.py, similar.py, whole_session.py), and
not in config_models.py: the settings and the code that uses them change together.

To add a kind: subclass RuleBase (base.py), set `kind`, the ClassVars and `evaluate`, and add it to RuleSpec.
If its facts can be about several teams, give it a `group` setting (groups.py).
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from apollo_debrief.rules.compare import CategoryOutlierRule
from apollo_debrief.rules.focus import PhaseFocusRule
from apollo_debrief.rules.repeats import RepeatedActionRule
from apollo_debrief.rules.similar import SimilarMixRule
from apollo_debrief.rules.timing import (
    BusyPeriodRule,
    FirstDecisionRule,
    LongestQuietPeriodRule,
    NoDecisionsRule,
    QuietPeriodRule,
    SteadyPaceRule,
)
from apollo_debrief.rules.whole_session import AllStartedRule, DecisionRangeRule, TopCategoryRule

RuleSpec = Annotated[FirstDecisionRule | NoDecisionsRule | QuietPeriodRule | BusyPeriodRule | CategoryOutlierRule
                     | LongestQuietPeriodRule | RepeatedActionRule | PhaseFocusRule
                     | SteadyPaceRule | SimilarMixRule | AllStartedRule | TopCategoryRule | DecisionRangeRule,
                     Field(discriminator="kind")]
RuleId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]


class RulesConfig(BaseModel):
    """config/rules.yaml: every rule, keyed by its id (lower case letters, digits and _)."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    rules: dict[RuleId, RuleSpec]
