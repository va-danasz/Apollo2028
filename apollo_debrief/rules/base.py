"""What every rule kind and group shares: the common settings, the template checks and the Finding they return."""

from dataclasses import dataclass, field
from enum import StrEnum
from string import Formatter
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from apollo_debrief.config_models import ActionCatalog
from apollo_debrief.english_text import has_phrase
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
    """What a rule found, before it becomes a Fact."""
    teams: tuple[str, ...]  # one team; several for a group; empty = about all teams together
    evidence: dict[str, int]
    magnitude: float  # for ordering only
    days: tuple[int, int] | None = None  # first and last day the finding is about (both included)
    params: dict[str, str] = field(default_factory=dict)  # other values for the sentence, e.g. a category label
    members: tuple["Finding", ...] = ()  # only for a group: the findings it is made of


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


# Different ways to say the same thing, e.g. ["at least", "or more"]. The first one is the wording of the template.
PhraseChoice = Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]],
                         Field(min_length=1)]


def check_placeholders(field: str, template: str, allowed: set[str], where: str) -> None:
    unknown = template_fields(template) - allowed
    if unknown:
        raise ValueError(f"{field} uses {', '.join(f'{{{u}}}' for u in sorted(unknown))}, which "
                         f"{where} does not provide there; allowed: "
                         f"{', '.join(f'{{{a}}}' for a in sorted(allowed))}")


class GroupBase(BaseModel):
    """The `group` part of a rule: when several teams' findings become one fact, and its sentence (see groups.py)."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    min_teams: int = Field(default=2, ge=2)
    importance: int | None = Field(default=None, ge=1, le=5)  # None = the rule's own importance
    template: str = Field(min_length=1)
    question: str | None = Field(default=None, min_length=1)

    EVIDENCE_KEYS: ClassVar[frozenset[str]]
    PARAM_KEYS: ClassVar[frozenset[str]] = frozenset()
    TEMPLATES: ClassVar[tuple[str, ...]] = ("template", "question")  # the settings with placeholders
    TEAM_PLACEHOLDER: ClassVar[str] = "teams"

    @model_validator(mode="after")
    def _check(self):
        for name in self.TEMPLATES:
            if (text := getattr(self, name)) is not None:
                check_placeholders(name, text, self.EVIDENCE_KEYS | self.PARAM_KEYS | {self.TEAM_PLACEHOLDER},
                                   "this kind of group")
        return self

    def template_for(self, evidence: dict[str, int]) -> str:
        return self.template

    def find(self, findings: list[Finding], features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        """The groups among the findings of one rule. Each has its findings as members."""
        raise NotImplementedError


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

    # Optional: what the LLM must keep when it rephrases a sentence or question of this rule (or of its group).
    # Used only for the texts that have the first phrase of a list; one phrase of that list is enough.
    required_phrases: list[PhraseChoice] = []

    # Optional: one fact for several teams with the same pattern. Kinds that can be grouped set the type.
    group: None = None

    EVIDENCE_KEYS: ClassVar[frozenset[str]]  # every key a Finding's evidence has (see also evidence_keys)
    PARAM_KEYS: ClassVar[frozenset[str]] = frozenset()  # every key a Finding's params have
    HAS_DAYS: ClassVar[bool]  # findings carry days (needed for section: by_days)
    NEEDS_GAME_LENGTH: ClassVar[bool] = False
    TEAM_PLACEHOLDER: ClassVar[str | None] = "team"  # None for kinds about all teams together

    @model_validator(mode="after")
    def _check(self):
        if self.section == BY_DAYS and not self.HAS_DAYS:
            raise ValueError(f"section '{BY_DAYS}' needs a kind about days; '{self.kind}' is not")
        if self.span_policy is not None and self.section != BY_DAYS:
            raise ValueError(f"span_policy is used only with section: {BY_DAYS}")
        if self.template_with_non_decisions is not None and not self.HAS_DAYS:
            raise ValueError(f"template_with_non_decisions needs a kind about days; '{self.kind}' is not")
        if self.group is not None and (self.group.importance or self.importance) < self.importance:
            raise ValueError("the importance of group must not be lower than the rule's own importance")
        allowed = self.evidence_keys | self.PARAM_KEYS
        if self.TEAM_PLACEHOLDER is not None:
            allowed |= {self.TEAM_PLACEHOLDER}
        where = f"kind '{self.kind}'"
        check_placeholders("template", self.template, allowed, where)
        if self.question is not None:
            check_placeholders("question", self.question, allowed, where)
        if self.template_with_non_decisions is not None:
            check_placeholders("template_with_non_decisions", self.template_with_non_decisions,
                               allowed | NON_DECISION_PARAMS, where)
        texts = [self.template, self.template_with_non_decisions, self.question]
        if self.group is not None:
            texts += [getattr(self.group, name) for name in self.group.TEMPLATES]
        for phrases in self.required_phrases:
            if not any(has_phrase(text, phrases[:1]) for text in texts if text is not None):
                raise ValueError(f"required_phrases: '{phrases[0]}' is not in any template or question of the rule; "
                                 "the first phrase of a list must be the wording used there")
        return self

    @property
    def evidence_keys(self) -> frozenset[str]:
        """Every evidence key of this kind's facts: its own, plus the non-decision count for kinds about days."""
        return self.EVIDENCE_KEYS | {NON_DECISION_COUNT} if self.HAS_DAYS else self.EVIDENCE_KEYS

    @property
    def effective_span_policy(self) -> SpanPolicy:
        return self.span_policy or SpanPolicy.MAJORITY

    def evaluate(self, features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        raise NotImplementedError
