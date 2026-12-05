"""Data models passed between the pipeline steps."""

from enum import StrEnum

from pydantic import BaseModel


class Action(BaseModel):
    """One action a team bought during the game.

    Days are game days (whole numbers). The game ends on the last simulation day
    (`simulation_metadata.simulation_days`, 364 in the sample export).
    In the sample export, purchases happen from day 1 onwards.
    """
    action_type: str
    purchase_day: int  # the day the team bought the action
    activation_day: int | None = None  # the day it took effect; None = still pending when the game ended
    pending_id: str | None = None  # the export's id for this purchase


class Team(BaseModel):
    """One team in the session"""
    name: str
    id: str | None = None
    end_reason: str | None = None
    is_completed: bool | None = None
    actions: list[Action] = []  # sorted by purchase_day, then action_type


class WarningCode(StrEnum):
    """Every kind of data problem the loader can report. Values are stable: tests and reports rely on them."""
    # session level
    NO_TEAMS = "no_teams"
    BAD_TEAMS_FIELD = "bad_teams_field"
    BAD_TEAM_ENTRY = "bad_team_entry"
    MISSING_TEAM_NAME = "missing_team_name"
    DUPLICATE_TEAM_NAME = "duplicate_team_name"
    # team level
    BAD_IS_COMPLETED = "bad_is_completed"
    NO_ACTIONS_FIELD = "no_actions_field"
    BAD_ACTIONS_FIELD = "bad_actions_field"
    BAD_ACTION_LIST = "bad_action_list"
    BAD_ACTION_ENTRY = "bad_action_entry"
    MISSING_PURCHASE_DAY = "missing_purchase_day"
    MISSING_ACTIVATION_DAY = "missing_activation_day"
    DUPLICATE_PENDING_ID = "duplicate_pending_id"


class DataWarning(BaseModel):
    """A problem found while reading the export. Collected in a list; the caller decides how to show it."""
    code: WarningCode
    message: str
    team: str | None = None

    def __str__(self) -> str:
        return f"Team '{self.team}': {self.message}" if self.team else self.message


class LoadedSession(BaseModel):
    """Output of the Load step: the teams, plus every data problem found while reading them."""
    teams: list[Team]
    warnings: list[DataWarning]
