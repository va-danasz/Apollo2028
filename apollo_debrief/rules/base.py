"""What every rule kind shares: the common settings, the template checks and the Finding a kind returns."""

from dataclasses import dataclass, field
from enum import StrEnum
from string import Formatter
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from apollo_debrief.config_models import ActionCatalog
from apollo_debrief.models import Section, SessionFeatures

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
    params: dict[str, str] = field(default_factory=dict)  # other values for the sentence, e.g. a category label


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
    PARAM_KEYS: ClassVar[frozenset[str]] = frozenset()  # every key a Finding's params have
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
        allowed = self.evidence_keys | self.PARAM_KEYS | {self.TEAM_PLACEHOLDER}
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

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        raise NotImplementedError
