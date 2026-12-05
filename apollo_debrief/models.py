from pydantic import BaseModel


class Action(BaseModel):
    """One action a team bought during the game."""
    action_type: str
    purchase_day: int
    activation_day: int | None = None  # None: not (yet) active, e.g. bought near the end of the game
    pending_id: str | None = None


class Team(BaseModel):
    """One team in the session"""
    name: str
    id: str | None = None
    end_reason: str | None = None
    is_completed: bool | None = None
    actions: list[Action] = []  # sorted by purchase_day


class DataWarning(BaseModel):
    """A problem found while reading the export. Collected in a list; the caller decides how to show it."""
    code: str  # short kind, e.g. "missing_activation_day"; stable, so tests and reports can rely on it
    message: str
    team: str | None = None

    def __str__(self) -> str:
        return f"Team '{self.team}': {self.message}" if self.team else self.message
