"""Map the raw export dict to internal models, using paths from schema_map.yaml."""

from collections import Counter

from apollo_debrief.models import Action, DataWarning, Team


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


def as_day(value) -> int | None:
    """A day must be an int (bool is not accepted). Anything else -> None."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def extract_actions(entry: dict, teams_map: dict, team: str, warnings: list[DataWarning]) -> list[Action]:
    """Flatten the 'action type -> list of entries' dict into Actions, sorted by purchase day.

    Problems are appended to `warnings`, never skipped silently:
    - missing/invalid purchase_day: the action is skipped (it cannot be placed on the timeline);
    - missing/invalid activation_day: the action is kept with activation_day=None;
    - repeated pending_id: both actions are kept.
    """
    path = teams_map["actions_path"]
    fields = teams_map["action_fields"]
    by_type = get_path(entry, path)
    if by_type is None:
        warnings.append(DataWarning(code="no_actions_field", team=team, message=f"no actions found at '{path}'"))
        return []
    if not isinstance(by_type, dict):
        warnings.append(DataWarning(code="bad_actions_field", team=team, message=f"'{path}' is not a dict, ignoring it"))
        return []

    actions = []
    for action_type, items in by_type.items():
        if not isinstance(items, list):
            warnings.append(DataWarning(code="bad_action_list", team=team,
                                        message=f"actions of '{action_type}' are not a list, ignoring them"))
            continue
        for item in items:
            if not isinstance(item, dict):
                warnings.append(DataWarning(code="bad_action_entry", team=team,
                                            message=f"skipping malformed '{action_type}' entry: {item!r}"))
                continue
            raw_purchase = item.get(fields["purchase_day"])
            raw_activation = item.get(fields["activation_day"])
            pending_id = item.get(fields["pending_id"])
            purchase_day = as_day(raw_purchase)
            activation_day = as_day(raw_activation)

            if purchase_day is None:
                warnings.append(DataWarning(
                    code="missing_purchase_day", team=team,
                    message=f"skipping '{action_type}' (pending_id={pending_id}): purchase_day is {raw_purchase!r}"))
                continue
            if activation_day is None:
                warnings.append(DataWarning(
                    code="missing_activation_day", team=team,
                    message=f"'{action_type}' bought on day {purchase_day} has no activation_day ({raw_activation!r})"))

            actions.append(Action(
                action_type=action_type,
                purchase_day=purchase_day,
                activation_day=activation_day,
                pending_id=str(pending_id) if pending_id is not None else None,
            ))

    ids = Counter(a.pending_id for a in actions if a.pending_id is not None)
    for pending_id, count in ids.items():
        if count > 1:
            warnings.append(DataWarning(code="duplicate_pending_id", team=team,
                                        message=f"pending_id '{pending_id}' appears {count} times"))

    # Stable, reproducible order: by day, then by action type.
    actions.sort(key=lambda a: (a.purchase_day, a.action_type))
    return actions


def extract_teams(raw: dict, teams_map: dict) -> tuple[list[Team], list[DataWarning]]:
    """Build the team list in export order, plus every data problem found on the way."""
    warnings: list[DataWarning] = []
    list_path = teams_map["list_path"]
    entries = get_path(raw, list_path) or []
    if not entries:
        warnings.append(DataWarning(code="no_teams", message=f"No teams found at '{list_path}'"))

    teams = []
    for i, entry in enumerate(entries):
        name = first_value(entry, teams_map["name_paths"])
        if not name:
            warnings.append(DataWarning(code="missing_team_name", message=f"Skipping {list_path}[{i}]: no team name"))
            continue
        is_completed = get_path(entry, teams_map["is_completed_path"])
        teams.append(Team(
            name=name,
            id=first_value(entry, teams_map["id_paths"]),
            end_reason=first_value(entry, [teams_map["end_reason_path"]]),
            is_completed=is_completed if isinstance(is_completed, bool) else None,
            actions=extract_actions(entry, teams_map, name, warnings),
        ))

    for name, count in Counter(t.name for t in teams).items():
        if count > 1:
            warnings.append(DataWarning(code="duplicate_team_name", message=f"Duplicate team name '{name}' appears {count} times"))

    return teams, warnings
