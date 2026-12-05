"""Pydantic models for the files in config/.

extra="forbid": a misspelled key in a YAML file stops the program at startup
instead of silently producing empty values.
"""

from pathlib import Path

from pydantic import BaseModel, ConfigDict


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- config.yaml -----------------------------------------------------------

class Config(_Strict):
    fallback_export_path: Path  # relative to the project root


# --- schema_map.yaml -------------------------------------------------------

class TeamFields(_Strict):
    name: list[str]
    id: list[str] = []
    end_reason: list[str] = []
    is_completed: list[str] = []


class ActionFields(_Strict):
    purchase_day: list[str]
    activation_day: list[str] = []
    pending_id: list[str] = []


class TeamsSection(_Strict):
    path: str
    fields: TeamFields


class ActionsSection(_Strict):
    path: str
    fields: ActionFields


class SchemaMap(_Strict):
    teams: TeamsSection
    actions: ActionsSection
