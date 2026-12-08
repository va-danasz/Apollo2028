"""Data models passed between the pipeline steps."""

from enum import StrEnum

from pydantic import BaseModel, computed_field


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
    activation_day: int | None = None  # the day it took effect; None = still pending when the game ended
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


class WarningCode(StrEnum):
    """Every kind of data problem the pipeline can report. Values are stable: tests and reports rely on them."""
    # session level
    BAD_SESSION_FIELD = "bad_session_field"
    PLAYER_COUNT_MISMATCH = "player_count_mismatch"
    NO_TEAMS = "no_teams"
    BAD_TEAMS_FIELD = "bad_teams_field"
    BAD_TEAM_ENTRY = "bad_team_entry"
    MISSING_TEAM_NAME = "missing_team_name"
    DUPLICATE_TEAM_NAME = "duplicate_team_name"
    NO_SIMULATION_DAYS = "no_simulation_days"
    SIMULATION_DAYS_DIFFER = "simulation_days_differ"
    UNKNOWN_ACTION_TYPE = "unknown_action_type"
    # team level
    BAD_IS_COMPLETED = "bad_is_completed"
    MISSING_SIMULATION_DAYS = "missing_simulation_days"
    MISSING_CURRENT_DAY = "missing_current_day"
    CURRENT_DAY_OUT_OF_RANGE = "current_day_out_of_range"
    COMPLETED_BEFORE_LAST_DAY = "completed_before_last_day"
    NO_ACTIONS_FIELD = "no_actions_field"
    BAD_ACTIONS_FIELD = "bad_actions_field"
    BAD_ACTION_LIST = "bad_action_list"
    BAD_ACTION_ENTRY = "bad_action_entry"
    MISSING_PURCHASE_DAY = "missing_purchase_day"
    MISSING_ACTIVATION_DAY = "missing_activation_day"
    ACTION_AFTER_LAST_DAY = "action_after_last_day"
    DUPLICATE_PENDING_ID = "duplicate_pending_id"
    # features step
    GAME_LENGTH_ESTIMATED = "game_length_estimated"
    GAME_LENGTH_UNKNOWN = "game_length_unknown"


class DataWarning(BaseModel):
    """A problem found in the data. Collected in a list; the caller decides how to show it."""
    code: WarningCode
    message: str
    team: str | None = None

    def __str__(self) -> str:
        return f"Team '{self.team}': {self.message}" if self.team else self.message


class LoadedSession(BaseModel):
    """Output of the Load step: the session metadata and teams, plus every data problem found while reading them."""
    info: SessionInfo
    simulation_days: int | None  # game length for the session (the teams' most common value); None if unknown
    teams: list[Team]
    warnings: list[DataWarning]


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
    BEFORE_FIRST = "before_first"  # from the start of the game to the first action
    BETWEEN = "between"  # between two consecutive action days
    AFTER_LAST = "after_last"  # from the last action to the last day the team reached


class Gap(BaseModel):
    """A quiet period: no purchases strictly between start_day and end_day."""
    kind: GapKind
    start_day: int  # the action day before the gap (0 = start of the game)
    end_day: int  # the action day after the gap (or the last day reached, for AFTER_LAST)

    @computed_field
    @property
    def length(self) -> int:
        """Days from start_day to end_day."""
        return self.end_day - self.start_day


class BusiestDay(BaseModel):
    day: int
    count: int  # number of actions bought on that day


class TeamFeatures(BaseModel):
    """Timing and mix of one team's actions. Days are purchase days."""
    team: str
    total_actions: int
    active_days: int  # number of distinct days with at least one purchase
    first_action_day: int | None  # None = no actions
    last_action_day: int | None
    last_day_reached: int | None  # current_day, or the game length if unknown
    phase_counts: dict[PhaseName, int]  # every phase, in game order; empty if the game length is unknown
    category_counts: dict[str, int]  # every catalog category in catalog order, then "other" if used
    longest_gaps: list[Gap]  # at least gaps.min_length_days long, longest first, at most gaps.top_n
    pending_at_end: int  # actions with no activation_day
    busiest_day: BusiestDay | None  # the earliest day with the most purchases; None = no actions


class SessionFeatures(BaseModel):
    """Output of the Features step."""
    simulation_days: int | None  # game length used for the phases; None if unknown
    phases: list[Phase]  # in game order; empty if the game length is unknown
    teams: list[TeamFeatures]  # in the same order as LoadedSession.teams
    warnings: list[DataWarning]  # problems found in this step only
