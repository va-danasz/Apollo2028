"""Map the raw export dict to internal models, using paths from schema_map.yaml."""

import logging
from collections import Counter

from apollo_debrief.models import Team


def get_path(obj, path: str):
    """Follow a dot-separated key path ("a.b.c") through nested dicts. Returns None if absent."""
    for key in path.split("."):
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def first_value(entry: dict, paths: list[str]) -> str | None:
    """Return the first non-empty value among the paths (later paths are fallbacks)."""
    for path in paths:
        value = get_path(entry, path)
        if value:
            return str(value).strip()
    return None


def extract_teams(raw: dict, teams_map: dict) -> list[Team]:
    """Build the team list in export order. teams_map is the 'teams' section of schema_map.yaml."""
    list_path = teams_map["list_path"]
    entries = get_path(raw, list_path) or []
    if not entries:
        logging.warning("No teams found at '%s'", list_path)

    teams = []
    for i, entry in enumerate(entries):
        name = first_value(entry, teams_map["name_paths"])
        if not name:
            logging.warning("Skipping %s[%d]: no team name", list_path, i)
            continue
        teams.append(Team(name=name, id=first_value(entry, teams_map["id_paths"])))

    for name, count in Counter(t.name for t in teams).items():
        if count > 1:
            logging.warning("Duplicate team name '%s' appears %d times", name, count)

    return teams
