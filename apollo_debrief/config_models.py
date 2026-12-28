"""Pydantic models for the files in config/ and for the LLM settings (environment variables).

extra="forbid": a misspelled key in a YAML file stops the program at startup
instead of silently producing empty values.
"""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, SecretStr, StringConstraints, model_validator

from apollo_debrief.models import Section

OTHER_CATEGORY = "other"  # category of action types missing from actions.yaml
OTHER_CATEGORY_LABEL = "Other"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- config.yaml -----------------------------------------------------------

class PhasesConfig(_Strict):
    """Phase boundaries as fractions of the game length."""
    opening_until: float = Field(gt=0, lt=1)
    final_from: float = Field(gt=0, lt=1)

    @model_validator(mode="after")
    def _ordered(self):
        if self.opening_until >= self.final_from:
            raise ValueError("opening_until must be smaller than final_from")
        return self


class GapsConfig(_Strict):
    min_length_days: int = Field(ge=1)
    top_n: int = Field(ge=1)


# General questions are used as they are: no {placeholders}.
PlainText = Annotated[str, StringConstraints(pattern=r"^[^{}]+$")]


class QuestionsConfig(_Strict):
    """The questions at the end of the report."""
    total: int = Field(ge=1)
    from_facts: int = Field(ge=0)  # at most this many are about a fact in the report; the rest are general
    general: list[PlainText]

    @model_validator(mode="after")
    def _enough(self):
        if self.from_facts > self.total:
            raise ValueError("from_facts must not be larger than total")
        if len(self.general) < self.total:
            raise ValueError(f"general needs at least {self.total} questions (total), "
                             "for a report without facts to ask about")
        return self


class ReportConfig(_Strict):
    title: str = Field(min_length=1)
    max_facts_per_section: dict[Section, Annotated[int, Field(ge=1)]]
    max_per_topic: dict[str, Annotated[int, Field(ge=1)]] = {}  # topic of a rule -> facts per section
    empty_section: str = Field(min_length=1)  # the sentence for a section without facts
    questions: QuestionsConfig

    @model_validator(mode="after")
    def _every_section(self):
        if missing := [s.value for s in Section if s not in self.max_facts_per_section]:
            raise ValueError(f"max_facts_per_section has no limit for: {', '.join(missing)}")
        return self


class ValidationConfig(_Strict):
    # whole words, upper or lower case; not blank
    banned_phrases: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]]


class LlmConfig(_Strict):
    """How the LLM is asked. Where it is: LlmSettings."""
    send_by: Literal["line", "section", "report"]  # how much of the report is sent in one request
    temperature: float = Field(ge=0, le=2)
    seed: int
    attempts: int = Field(ge=1)  # per line on its own, before its template sentence is kept
    max_tokens: int = Field(ge=1)
    # "none" switches off the model's thinking; null = not sent, for a server that does not know this setting
    reasoning_effort: Literal["none", "low", "medium", "high"] | None = None
    timeout_seconds: float = Field(gt=0, allow_inf_nan=False)


class Config(_Strict):
    fallback_export_path: Path  # relative to the project root
    output_dir: Path  # relative to the project root
    phases: PhasesConfig
    gaps: GapsConfig
    report: ReportConfig
    validation: ValidationConfig
    llm: LlmConfig


# --- environment variables / .env --------------------------------------------

class LlmSettings(_Strict):
    """Where the LLM is. The aliases are the names of the environment variables."""
    # hide_input_in_errors: an error message must never show the API key
    model_config = ConfigDict(hide_input_in_errors=True)

    base_url: str = Field(alias="LLM_BASE_URL", pattern=r"^https?://\S+$")
    model: str = Field(alias="LLM_MODEL")
    api_key: SecretStr | None = Field(default=None, alias="LLM_API_KEY")  # local servers usually need none


# --- schema_map.yaml -------------------------------------------------------

class SessionFields(_Strict):
    session_code: list[str] = []
    session_status: list[str] = []
    export_timestamp: list[str] = []
    total_players: list[str] = []
    active_players: list[str] = []


class TeamFields(_Strict):
    name: list[str]
    id: list[str] = []
    end_reason: list[str] = []
    is_completed: list[str] = []
    simulation_days: list[str] = []
    current_day: list[str] = []


class ActionFields(_Strict):
    purchase_day: list[str]
    activation_day: list[str] = []
    pending_id: list[str] = []


class SessionSection(_Strict):
    path: str = ""  # "" = the export root
    fields: SessionFields


class TeamsSection(_Strict):
    path: str
    fields: TeamFields


class ActionsSection(_Strict):
    path: str
    fields: ActionFields


class SchemaMap(_Strict):
    session: SessionSection
    teams: TeamsSection
    actions: ActionsSection


# --- actions.yaml ----------------------------------------------------------

class ActionNames(_Strict):
    """How reports name an action. In the file, a plain text is short for only a label."""
    label: str
    # What a team did, after its name and in the past tense: "hired nurses". Optional, see ActionCatalog.action_done.
    done: str | None = Field(default=None, min_length=1)

    @model_validator(mode="before")
    @classmethod
    def _label_only(cls, data):
        return {"label": data} if isinstance(data, str) else data


class ActionCategory(_Strict):
    label: str
    # False: not a hospital-management decision (e.g. dashboard unlocks). Such actions are listed and
    # counted per category, but left out of the timing features (phases, quiet periods, busiest day).
    counts_as_decision: bool = True
    actions: dict[str, ActionNames]  # by action type


class ActionCatalog(_Strict):
    """Category and readable label of each action type. Look-ups go through `lookup`."""
    categories: dict[str, ActionCategory]

    _index: dict[str, tuple[str, ActionNames]] = PrivateAttr(default_factory=dict)  # action type -> (category, names)

    @model_validator(mode="after")
    def _build_index(self):
        if OTHER_CATEGORY in self.categories:
            raise ValueError(f"'{OTHER_CATEGORY}' is reserved for action types missing from the catalog")
        # Reports name a category only by its label, so two with the same one could not be told apart.
        labels = {OTHER_CATEGORY_LABEL.casefold(): OTHER_CATEGORY}
        for category_id, category in self.categories.items():
            same = labels.setdefault(category.label.strip().casefold(), category_id)
            if same != category_id:
                raise ValueError(f"categories '{same}' and '{category_id}' have the same label, '{category.label}'")
            for action_type, names in category.actions.items():
                if action_type in self._index:
                    raise ValueError(f"action type '{action_type}' is listed in both "
                                     f"'{self._index[action_type][0]}' and '{category_id}'")
                self._index[action_type] = (category_id, names)
        return self

    def lookup(self, action_type: str) -> tuple[str, str] | None:
        """(category id, label) of an action type, or None if it is not in the catalog."""
        if action_type not in self._index:
            return None
        category_id, names = self._index[action_type]
        return category_id, names.label

    def action_done(self, action_type: str) -> str:
        """What a team did, to put after its name: 'hired nurses', or 'chose "Hire Nurse"' if the file has no such text.

        The action type must be in the catalog.
        """
        _, names = self._index[action_type]
        return names.done or f'chose "{names.label}"'

    def category_label(self, category_id: str) -> str:
        if category_id in self.categories:
            return self.categories[category_id].label
        return OTHER_CATEGORY_LABEL

    def counts_as_decision(self, category_id: str) -> bool:
        """Whether actions of this category count in the timing features. 'other' (unknown types) does."""
        category = self.categories.get(category_id)
        return category.counts_as_decision if category else True

    def category_order(self) -> list[str]:
        """Category ids in file order, with 'other' last."""
        return [*self.categories, OTHER_CATEGORY]
