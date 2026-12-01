from pydantic import BaseModel


class Team(BaseModel):
    """One team in the session"""
    name: str
    id: str | None = None
