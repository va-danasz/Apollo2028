"""Rule kinds: what each kind of rule looks for in the features, and its settings in config/rules.yaml.

Every rule in rules.yaml names a `kind`. The kind decides which settings the rule takes, which evidence
its facts carry (the numbers a sentence may mention) and how it is evaluated. The models live here,
next to their evaluation code, and not in config_models.py: the settings and the code that uses them
change together.

To add a kind: subclass RuleBase, set `kind`, the ClassVars and `evaluate`, and add it to RuleSpec.
"""

from dataclasses import dataclass
from enum import StrEnum
from string import Formatter
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from apollo_debrief.features.compute import round_half_up
from apollo_debrief.models import GapKind, PhaseName, Section, SessionFeatures

BY_DAYS = "by_days"  # section value: the section follows from the phase of the fact's days

# Actions that do not count as a decision (e.g. dashboard unlocks) on the days of a fact. Every kind
# about days gives their number as evidence; when it is not 0, the fact also gets their names as params.
NON_DECISION_COUNT = "non_decision_actions"  # evidence
NON_DECISION_PARAMS = frozenset({
    "non_decision_labels",  # e.g. "Staff Details" or "4-AIM Trends, HR Charts and Staff Details"
    "non_decision_categories",  # e.g. "Dashboard unlocks"
})


class SpanPolicy(StrEnum):
    """Which phase decides the section when a fact's days fall into more than one phase."""
    START = "start"  # the phase of the first day
    MAJORITY = "majority"  # the phase with the most days; a tie goes to the earlier phase
    END = "end"  # the phase of the last day


@dataclass(frozen=True)
class Finding:
    """What a rule found for one team, before it becomes a Fact."""
    team: str
    evidence: dict[str, int]
    magnitude: float  # for ordering only
    days: tuple[int, int] | None = None  # first and last day the finding is about (both included)


def template_fields(template: str) -> set[str]:
    """The {placeholders} of a template. Only plain names are allowed: no {0}, {a.b}, {x:>3} or {x!r}."""
    fields = set()
    for _, name, spec, conversion in Formatter().parse(template):  # ValueError on unbalanced braces
        if name is None:
            continue
        if not name.isidentifier() or spec or conversion:
            raise ValueError(f"template placeholder {{{name}{'!' + conversion if conversion else ''}"
                             f"{':' + spec if spec else ''}}} must be a plain name, e.g. {{team}}")
        fields.add(name)
    return fields


class RuleBase(BaseModel):
    """Settings every rule has, whatever its kind."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: str
    section: Section | Literal["by_days"]
    span_policy: SpanPolicy | None = None  # only with section: by_days (default: majority)
    importance: int = Field(ge=1, le=5)
    template: str = Field(min_length=1)
    # Optional, only for kinds about days: used instead of `template` when actions that do not count as
    # a decision fall on the fact's days, so the sentence can mention them. Without it they are not mentioned.
    template_with_non_decisions: str | None = Field(default=None, min_length=1)

    # Optional: an open, neutral question about the fact, for the end of the report. Same placeholders as `template`.
    question: str | None = Field(default=None, min_length=1)

    EVIDENCE_KEYS: ClassVar[frozenset[str]]  # every key a Finding's evidence has (see also evidence_keys)
    HAS_DAYS: ClassVar[bool]  # findings carry days (needed for section: by_days)
    NEEDS_GAME_LENGTH: ClassVar[bool] = False
    TEAM_PLACEHOLDER: ClassVar[str] = "team"  # "teams" for kinds whose facts are about several teams

    @model_validator(mode="after")
    def _check(self):
        if self.section == BY_DAYS and not self.HAS_DAYS:
            raise ValueError(f"section '{BY_DAYS}' needs a kind about days; '{self.kind}' is not")
        if self.span_policy is not None and self.section != BY_DAYS:
            raise ValueError(f"span_policy is used only with section: {BY_DAYS}")
        if self.template_with_non_decisions is not None and not self.HAS_DAYS:
            raise ValueError(f"template_with_non_decisions needs a kind about days; '{self.kind}' is not")
        allowed = self.evidence_keys | {self.TEAM_PLACEHOLDER}
        self._check_placeholders("template", self.template, allowed)
        if self.question is not None:
            self._check_placeholders("question", self.question, allowed)
        if self.template_with_non_decisions is not None:
            self._check_placeholders("template_with_non_decisions", self.template_with_non_decisions,
                                     allowed | NON_DECISION_PARAMS)
        return self

    def _check_placeholders(self, field: str, template: str, allowed: set[str]) -> None:
        unknown = template_fields(template) - allowed
        if unknown:
            raise ValueError(f"{field} uses {', '.join(f'{{{u}}}' for u in sorted(unknown))}, which kind "
                             f"'{self.kind}' does not provide there; allowed: "
                             f"{', '.join(f'{{{a}}}' for a in sorted(allowed))}")

    @property
    def evidence_keys(self) -> frozenset[str]:
        """Every evidence key of this kind's facts: its own, plus the non-decision count for kinds about days."""
        return self.EVIDENCE_KEYS | {NON_DECISION_COUNT} if self.HAS_DAYS else self.EVIDENCE_KEYS

    @property
    def effective_span_policy(self) -> SpanPolicy:
        return self.span_policy or SpanPolicy.MAJORITY

    def evaluate(self, features: SessionFeatures) -> list[Finding]:
        raise NotImplementedError


class FirstDecisionRule(RuleBase):
    """The team's first decision came after the first `min_fraction` of the game.

    Its days are the quiet days before that decision (from day 1).
    """
    kind: Literal["first_decision"]
    min_fraction: float = Field(gt=0, lt=1)

    EVIDENCE_KEYS = frozenset({"first_decision_day"})
    HAS_DAYS = True
    NEEDS_GAME_LENGTH = True

    def evaluate(self, features: SessionFeatures) -> list[Finding]:
        after = max(1, round_half_up(self.min_fraction * features.simulation_days))
        return [Finding(team=t.team, evidence={"first_decision_day": t.first_action_day},
                        magnitude=t.first_action_day, days=(1, t.first_action_day - 1))
                for t in features.teams if t.first_action_day is not None and t.first_action_day > after]


class NoDecisionsRule(RuleBase):
    """The team made no decisions at all (actions that do not count as a decision are ignored)."""
    kind: Literal["no_decisions"]

    EVIDENCE_KEYS = frozenset()
    HAS_DAYS = False

    def evaluate(self, features: SessionFeatures) -> list[Finding]:
        return [Finding(team=t.team, evidence={}, magnitude=0) for t in features.teams if t.decisions == 0]


class QuietPeriodRule(RuleBase):
    """A quiet period (days without decisions) of at least `min_length_days`, of the given gap kinds.

    One finding per quiet period. A quiet period after the last decision is used only if the team
    played the final stretch to its end; otherwise the team stopped playing rather than went quiet.
    """
    kind: Literal["quiet_period"]
    min_length_days: int = Field(ge=1)
    gap_kinds: list[GapKind] = Field(default=[GapKind.BETWEEN], min_length=1)

    EVIDENCE_KEYS = frozenset({"first_quiet_day", "last_quiet_day", "length"})
    HAS_DAYS = True

    def evaluate(self, features: SessionFeatures) -> list[Finding]:
        findings = []
        for t in features.teams:
            for g in t.gaps:
                if g.kind not in self.gap_kinds or g.length < self.min_length_days:
                    continue
                if g.kind == GapKind.AFTER_LAST and PhaseName.FINAL not in t.complete_phases:
                    continue
                findings.append(Finding(
                    team=t.team,
                    evidence={"first_quiet_day": g.first_quiet_day, "last_quiet_day": g.last_quiet_day,
                              "length": g.length},
                    magnitude=g.length,
                    days=(g.first_quiet_day, g.last_quiet_day)))
        return findings


RuleSpec = Annotated[FirstDecisionRule | NoDecisionsRule | QuietPeriodRule, Field(discriminator="kind")]
RuleId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]


class RulesConfig(BaseModel):
    """config/rules.yaml: every rule, keyed by its id (lower case letters, digits and _)."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    rules: dict[RuleId, RuleSpec]
