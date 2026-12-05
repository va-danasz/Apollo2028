"""Map the raw export dict to internal models, using paths from schema_map.yaml."""

from collections import Counter

from apollo_debrief.config_models import ActionsSection, SchemaMap
from apollo_debrief.models import Action, DataWarning, LoadedSession, Team, WarningCode


def get_path(obj, path: str):
    """Follow a dot-separated key path ("a.b.c") through nested dicts. Returns None if absent."""
    for key in path.split("."):
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def first_value(entry: dict, paths: list[str]):
    """Return the first value among the paths that is not None or a blank string (later paths are fallbacks)."""
    for path in paths:
        value = get_path(entry, path)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        return value.strip() if isinstance(value, str) else value
    return None


def as_text(value) -> str | None:
    return None if value is None else str(value)


def as_day(value) -> int | None:
    """A day must be an int (bool is not accepted). Anything else -> None."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def extract_actions(entry: dict, actions_map: ActionsSection, team: str, warnings: list[DataWarning]) -> list[Action]:
    """Flatten the 'action type -> list of entries' dict into Actions, sorted by purchase day.

    Problems are appended to `warnings`, never skipped silently:
    - missing/invalid purchase_day: the action is skipped (it cannot be placed on the timeline);
    - missing/invalid activation_day: the action is kept with activation_day=None;
    - repeated pending_id: both actions are kept.
    """
    path = actions_map.path
    fields = actions_map.fields
    by_type = get_path(entry, path)
    if by_type is None:
        warnings.append(DataWarning(code=WarningCode.NO_ACTIONS_FIELD, team=team,
                                    message=f"no actions found at '{path}'"))
        return []
    if not isinstance(by_type, dict):
        warnings.append(DataWarning(code=WarningCode.BAD_ACTIONS_FIELD, team=team,
                                    message=f"'{path}' is not a dict, ignoring it"))
        return []

    actions = []
    for action_type, items in by_type.items():
        if not isinstance(items, list):
            warnings.append(DataWarning(code=WarningCode.BAD_ACTION_LIST, team=team,
                                        message=f"actions of '{action_type}' are not a list, ignoring them"))
            continue
        for item in items:
            if not isinstance(item, dict):
                warnings.append(DataWarning(code=WarningCode.BAD_ACTION_ENTRY, team=team,
                                            message=f"skipping malformed '{action_type}' entry: {item!r}"))
                continue
            raw_purchase = first_value(item, fields.purchase_day)
            raw_activation = first_value(item, fields.activation_day)
            pending_id = as_text(first_value(item, fields.pending_id))
            purchase_day = as_day(raw_purchase)
            activation_day = as_day(raw_activation)

            if purchase_day is None:
                warnings.append(DataWarning(
                    code=WarningCode.MISSING_PURCHASE_DAY, team=team,
                    message=f"skipping '{action_type}' (pending_id={pending_id}): purchase_day is {raw_purchase!r}"))
                continue
            if activation_day is None:
                warnings.append(DataWarning(
                    code=WarningCode.MISSING_ACTIVATION_DAY, team=team,
                    message=f"'{action_type}' bought on day {purchase_day} has no activation_day ({raw_activation!r})"))

            actions.append(Action(
                action_type=action_type,
                purchase_day=purchase_day,
                activation_day=activation_day,
                pending_id=pending_id,
            ))

    ids = Counter(a.pending_id for a in actions if a.pending_id is not None)
    for pending_id, count in ids.items():
        if count > 1:
            warnings.append(DataWarning(code=WarningCode.DUPLICATE_PENDING_ID, team=team,
                                        message=f"pending_id '{pending_id}' appears {count} times"))

    # Stable, reproducible order: by day, then by action type.
    actions.sort(key=lambda a: (a.purchase_day, a.action_type))
    return actions


def extract_session(raw: dict, schema: SchemaMap) -> LoadedSession:
    """Build the team list in export order, plus every data problem found on the way."""
    warnings: list[DataWarning] = []
    list_path = schema.teams.path
    fields = schema.teams.fields

    entries = get_path(raw, list_path)
    if entries is None or entries == []:
        warnings.append(DataWarning(code=WarningCode.NO_TEAMS, message=f"No teams found at '{list_path}'"))
        entries = []
    elif not isinstance(entries, list):
        warnings.append(DataWarning(code=WarningCode.BAD_TEAMS_FIELD,
                                    message=f"'{list_path}' is not a list ({type(entries).__name__}), no teams read"))
        entries = []

    teams = []
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            warnings.append(DataWarning(code=WarningCode.BAD_TEAM_ENTRY,
                                        message=f"Skipping {list_path}[{i}]: not a dict ({type(entry).__name__})"))
            continue
        name = as_text(first_value(entry, fields.name))
        if not name:
            warnings.append(DataWarning(code=WarningCode.MISSING_TEAM_NAME,
                                        message=f"Skipping {list_path}[{i}]: no team name"))
            continue

        is_completed = first_value(entry, fields.is_completed)
        if is_completed is not None and not isinstance(is_completed, bool):
            warnings.append(DataWarning(code=WarningCode.BAD_IS_COMPLETED, team=name,
                                        message=f"is_completed is {is_completed!r}, not true/false; treated as unknown"))
            is_completed = None

        teams.append(Team(
            name=name,
            id=as_text(first_value(entry, fields.id)),
            end_reason=as_text(first_value(entry, fields.end_reason)),
            is_completed=is_completed,
            actions=extract_actions(entry, schema.actions, name, warnings),
        ))

    for name, count in Counter(t.name for t in teams).items():
        if count > 1:
            warnings.append(DataWarning(code=WarningCode.DUPLICATE_TEAM_NAME,
                                        message=f"Duplicate team name '{name}' appears {count} times"))

    return LoadedSession(teams=teams, warnings=warnings)
