"""Data models passed between the pipeline steps."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, computed_field, model_validator

from apollo_debrief.issues import DataIssue


class Action(BaseModel):
    """One action a team bought during the game.

    Days are game days (whole numbers). The game ends on the last simulation day
    (`LoadedSession.simulation_days`, 364 in the sample export).
    In the sample export, purchases happen from day 1 onwards.
    """
    action_type: str
    category: str  # category id from config/actions.yaml; "other" if the type is not listed there
    label: str  # readable name from config/actions.yaml; the action type itself if not listed there
    purchase_day: int  # the day the team bought the action
    activation_day: int | None = None  # the day it took effect; None = pending, or invalid in the export
    pending: bool | None = False
    # True only if the export has no activation day: still pending when the game ended;
    # None = unknown (activation_day is not mapped in schema_map.yaml)
    pending_id: str | None = None  # the export's id for this purchase


class Team(BaseModel):
    """One team in the session"""
    name: str
    id: str | None = None
    end_reason: str | None = None
    is_completed: bool | None = None
    simulation_days: int | None = None  # length of the game for this team, as in the export
    current_day: int | None = None  # the last day the team reached
    actions: list[Action] = []  # sorted by purchase_day, then action_type


class SessionInfo(BaseModel):
    """Session-level metadata. Every field is optional: older or newer exports may lack them."""
    session_code: str | None = None
    session_status: str | None = None
    export_timestamp: str | None = None  # kept as written in the export
    total_players: int | None = None
    active_players: int | None = None


class LoadedSession(BaseModel):
    """Output of the Load step: the session metadata and teams, plus every data problem found while reading them."""
    info: SessionInfo
    simulation_days: int | None  # game length for the session (the teams' most common value); None if unknown
    teams: list[Team]
    issues: list[DataIssue]


# --- Features step -----------------------------------------------------------

class PhaseName(StrEnum):
    OPENING = "opening"
    MIDDLE = "middle"
    FINAL = "final"


class Phase(BaseModel):
    """One phase of the game, as an inclusive range of game days."""
    name: PhaseName
    first_day: int
    last_day: int


class GapKind(StrEnum):
    BEFORE_FIRST = "before_first"  # from day 1 to the day before the first decision
    BETWEEN = "between"  # between two consecutive decision days
    AFTER_LAST = "after_last"  # from the day after the last decision to the last day the team reached


class Gap(BaseModel):
    """A quiet period: no decisions on any day from first_quiet_day to last_quiet_day (both included).

    Actions that do not count as a decision (e.g. dashboard unlocks) may fall inside it.
    """
    kind: GapKind
    first_quiet_day: int
    last_quiet_day: int

    @computed_field
    @property
    def length(self) -> int:
        """Number of days without a purchase."""
        return self.last_quiet_day - self.first_quiet_day + 1


class BusiestDay(BaseModel):
    day: int
    count: int  # number of actions bought on that day


class TeamFeatures(BaseModel):
    """Timing and mix of one team's actions. Days are purchase days.

    Timing fields (days, phases, gaps, busiest day) use only decisions: actions whose category
    counts as a decision in config/actions.yaml. total_actions and category_counts use every action.
    """
    team: str
    total_actions: int  # every action
    decisions: int  # actions that count as a decision
    decision_days: list[int]  # the day of each decision, in order; a day with two decisions is there twice
    decision_actions: list[Action]  # the decisions themselves, by purchase day
    active_days: int  # number of distinct days with at least one decision
    first_action_day: int | None  # None = no decisions
    last_action_day: int | None
    last_day_reached: int | None  # current_day, or the game length if unknown
    phase_counts: dict[PhaseName, int]  # every phase, in game order; empty if the game length is unknown
    # Days of each phase the team played (up to last_day_reached), in game order; empty if the game
    # length is unknown. Facts about a phase (e.g. a quiet final stretch) and team comparisons should
    # use only fully played phases (complete_phases): a team that stopped early did not "act less" there.
    phase_days_played: dict[PhaseName, int]
    complete_phases: list[PhaseName]  # phases played to their last day, in game order
    category_counts: dict[str, int]  # every catalog category in catalog order, then "other" if used
    gaps: list[Gap]  # every quiet period, longest first (ties: the earlier one first)
    pending_at_end: int | None  # actions still pending when the game ended (Action.pending); None = unknown
    busiest_day: BusiestDay | None  # the earliest day with the most decisions; None = no decisions
    # Actions that do not count as a decision (e.g. dashboard unlocks), by purchase day. They do not
    # break quiet periods, but a fact may mention them (template_with_non_decisions in rules.yaml).
    non_decisions: list[Action]

    @property
    def played_to_the_end(self) -> bool:
        """Whether the team played the whole game. False if the game length is unknown."""
        return PhaseName.FINAL in self.complete_phases

    @property
    def gaps_while_playing(self) -> list[Gap]:
        """The quiet periods, longest first, without the days after the last decision of a team that stopped early.

        Such a team did not go quiet, it no longer played.
        """
        return [g for g in self.gaps if g.kind != GapKind.AFTER_LAST or self.played_to_the_end]


class SessionFeatures(BaseModel):
    """Output of the Features step."""
    simulation_days: int | None  # game length used for the phases; None if unknown
    phases: list[Phase]  # in game order; empty if the game length is unknown
    teams: list[TeamFeatures]  # in the same order as LoadedSession.teams
    issues: list[DataIssue]  # problems found in this step only


# --- Rules step --------------------------------------------------------------

class Section(StrEnum):
    """Where a fact goes in the report. (The questions section is not made of facts.)"""
    OPENING = "opening"
    MIDDLE = "middle"
    FINAL = "final"
    COMPARE = "compare"  # similar teams and outliers


class Fact(BaseModel):
    """One thing worth saying, found by a rule in config/rules.yaml. Pure data: no wording.

    The sentence is made later from the rule's template (looked up by rule_id). Every number the
    sentence may contain is in `evidence`, so the final text can be checked against it.
    """
    model_config = ConfigDict(frozen=True)

    rule_id: str
    section: Section  # where it goes in the report
    teams: tuple[str, ...]  # several for a group; empty only if all_teams
    all_teams: bool = False  # about all teams together, without naming them ("All 9 teams...")
    days: tuple[int, int] | None = None  # first and last day it is about; None if it is not about days
    # When it happened: every phase the fact's days touch, in game order; empty if it is not about days.
    phases: tuple[PhaseName, ...] = ()
    topic: str | None = None  # from the rule: what the fact is about (e.g. "quiet"), to limit how many there are
    importance: int  # from the rule (1-5)
    magnitude: float  # how strong the pattern is (e.g. days of a quiet period); for ordering only, never shown
    evidence: dict[str, int]  # display-ready (already rounded) numbers the sentence may contain
    params: dict[str, str] = {}  # other values the sentence may contain (e.g. a category label)
    members: tuple["Fact", ...] = ()  # only for a group: the facts it was made of, one per team

    @model_validator(mode="after")
    def _teams_or_all(self):
        if self.all_teams == bool(self.teams):
            raise ValueError("a fact needs teams, or all_teams, but not both")
        return self


class SessionFacts(BaseModel):
    """Output of the Rules step. Facts are ordered by section, then importance (highest first), groups before
    single teams, then magnitude (highest first)."""
    facts: list[Fact]
    issues: list[DataIssue]  # problems found in this step only


# --- Report step -------------------------------------------------------------

class RejectedText(BaseModel):
    """A text of the LLM that was not used."""
    text: str
    problems: list[str]


class ReportText(BaseModel):
    """What statements and questions share: the text, and how the LLM step changed it."""
    text: str  # plain text, not Markdown
    template_text: str | None = None  # the template sentence that the LLM's text replaced; None = not replaced
    rejected: list[RejectedText] = []  # the LLM's texts for this line that were not accepted, in order


class Statement(ReportText):
    """One fact in words. The fact is kept, so the text can be checked against its evidence."""
    fact: Fact


class ReportSection(BaseModel):
    section: Section
    statements: list[Statement]  # most important first; empty if there is nothing to say


class Question(ReportText):
    """One question for the group."""
    fact: Fact | None = None  # the fact it is about; None = a general question


class Report(BaseModel):
    """Output of the Report step."""
    sections: list[ReportSection]  # every Section, in report order
    questions: list[Question]


# --- LLM step ----------------------------------------------------------------

class RephrasedReport(BaseModel):
    """Output of the LLM step."""
    report: Report  # texts the LLM could not phrase keep their template sentence
    issues: list[DataIssue]  # problems found in this step only
    accepted: int  # how many texts were phrased by the LLM...
    total: int  # ...of how many it was asked to (general questions are not sent)


# --- Store step --------------------------------------------------------------

class ReportMetadata(BaseModel):
    """How a saved report was made. If two reports differ, the hashes tell whether the data or the settings changed."""
    program_version: str
    created_at: datetime  # local time, with its UTC offset
    export_file: str  # file name only
    export_hash: str
    config_hash: str  # all files in config/ together
    model: str = "template"  # the LLM that phrased the report; "template" = none
    prompt_version: str | None = None
    seed: int | None = None  # of the first attempt at each text


class MemberRecord(BaseModel):
    """One team of a group, with its own numbers."""
    teams: tuple[str, ...]
    evidence: dict[str, int]
    labels: dict[str, str]


class LineRecord(BaseModel):
    """Where one line of a saved report comes from."""
    section: str  # a Section, or "questions"
    rule: str | None  # in rules.yaml; None = a general question from config.yaml
    teams: tuple[str, ...]  # empty for a fact about all teams together and for a general question
    evidence: dict[str, int]  # every number the line may contain
    labels: dict[str, str]  # Fact.params
    members: list[MemberRecord]  # only for a group of teams
    template: str  # the template sentence (or the general question)
    text: str  # what is in the report
    written_by: Literal["template", "llm", "config"]  # config: a general question
    rejected: list[RejectedText]
