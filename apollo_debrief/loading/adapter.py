"""Map the raw export dict to internal models, using paths from schema_map.yaml."""

from collections import Counter, defaultdict

from apollo_debrief.config_models import (
    OTHER_CATEGORY,
    ActionCatalog,
    ActionsSection,
    SchemaMap,
    SessionSection,
)
from apollo_debrief.models import (
    Action,
    DataWarning,
    LoadedSession,
    SessionInfo,
    Team,
    WarningCode,
)

# action type -> team name -> number of actions of that type (0 if the export lists the type with no entries)
UnknownTypes = defaultdict[str, Counter[str]]


def get_path(obj, path: str):
    """Follow a dot-separated key path ("a.b.c") through nested dicts. Returns None if absent.

    An empty path returns `obj` itself.
    """
    if not path:
        return obj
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


def as_int(value, minimum: int = 0) -> int | None:
    """A whole number >= minimum (bool is not accepted). Anything else -> None."""
    if isinstance(value, int) and not isinstance(value, bool) and value >= minimum:
        return value
    return None


def as_day(value) -> int | None:
    """A day must be an int (bool is not accepted). Anything else -> None."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def extract_session_info(raw: dict, section: SessionSection, warnings: list[DataWarning]) -> SessionInfo:
    """Read the session metadata. Missing fields stay None; fields of the wrong type are reported."""
    root = get_path(raw, section.path)
    if not isinstance(root, dict):
        warnings.append(DataWarning(code=WarningCode.BAD_SESSION_FIELD,
                                    message=f"no session metadata found at '{section.path}'"))
        return SessionInfo()

    fields = section.fields
    values = {}
    for name in ("session_code", "session_status", "export_timestamp"):
        values[name] = as_text(first_value(root, getattr(fields, name)))
    for name in ("total_players", "active_players"):
        raw_value = first_value(root, getattr(fields, name))
        values[name] = as_int(raw_value)
        if raw_value is not None and values[name] is None:
            warnings.append(DataWarning(code=WarningCode.BAD_SESSION_FIELD,
                                        message=f"session {name} is {raw_value!r}, not a whole number; ignored"))
    return SessionInfo(**values)


def extract_actions(entry: dict, actions_map: ActionsSection, catalog: ActionCatalog, team: str,
                    warnings: list[DataWarning], unknown_types: UnknownTypes) -> list[Action]:
    """Flatten the 'action type -> list of entries' dict into Actions, sorted by purchase day.

    Problems are appended to `warnings`, never skipped silently:
    - missing/invalid purchase_day: the action is skipped (it cannot be placed on the timeline);
    - missing/invalid activation_day: the action is kept with activation_day=None;
    - repeated pending_id: both actions are kept.
    Action types missing from the catalog are kept under the "other" category and recorded in
    `unknown_types`; the caller reports them once for the whole session.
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
        known = catalog.lookup(action_type)
        if known is None:
            unknown_types[action_type][team] += 0  # listed even if the team has no entries of this type
        category, label = known if known else (OTHER_CATEGORY, action_type)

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

            if known is None:
                unknown_types[action_type][team] += 1
            actions.append(Action(
                action_type=action_type,
                category=category,
                label=label,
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


def check_team_days(team: Team, warnings: list[DataWarning]) -> None:
    """Check simulation_days, current_day and the action days against each other."""
    sim, cur = team.simulation_days, team.current_day
    if sim is not None and cur is not None:
        if cur > sim:
            warnings.append(DataWarning(code=WarningCode.CURRENT_DAY_OUT_OF_RANGE, team=team.name,
                                        message=f"current_day {cur} is after the last game day ({sim})"))
        elif team.is_completed and cur < sim:
            warnings.append(DataWarning(code=WarningCode.COMPLETED_BEFORE_LAST_DAY, team=team.name,
                                        message=f"marked as completed, but reached only day {cur} of {sim}"))

    last_day = cur if cur is not None else sim
    if last_day is None:
        return
    late = [a for a in team.actions if a.purchase_day > last_day]
    if late:
        days = ", ".join(str(a.purchase_day) for a in late)
        warnings.append(DataWarning(code=WarningCode.ACTION_AFTER_LAST_DAY, team=team.name,
                                    message=f"{len(late)} action(s) bought after day {last_day} "
                                            f"(days: {days}); kept"))


def session_simulation_days(teams: list[Team], warnings: list[DataWarning]) -> int | None:
    """The game length for the whole session: the teams' most common simulation_days value."""
    counts = Counter(t.simulation_days for t in teams if t.simulation_days is not None)
    if not counts:
        if teams:
            warnings.append(DataWarning(code=WarningCode.NO_SIMULATION_DAYS,
                                        message="no team has a valid simulation_days; game length unknown"))
        return None
    value = counts.most_common(1)[0][0]
    if len(counts) > 1:
        found = ", ".join(f"{days} ({n} team(s))" for days, n in sorted(counts.items()))
        warnings.append(DataWarning(code=WarningCode.SIMULATION_DAYS_DIFFER,
                                    message=f"teams have different simulation_days: {found}; using {value}"))
    return value


def report_unknown_types(unknown_types: UnknownTypes, warnings: list[DataWarning]) -> None:
    """One warning per unknown action type, for the whole session."""
    for action_type, per_team in sorted(unknown_types.items()):
        total = sum(per_team.values())
        warnings.append(DataWarning(
            code=WarningCode.UNKNOWN_ACTION_TYPE,
            message=f"action type '{action_type}' is not in config/actions.yaml "
                    f"({total} action(s) in {sum(1 for n in per_team.values() if n)} team(s)); "
                    f"counted as 'other'"))


def extract_session(raw: dict, schema: SchemaMap, catalog: ActionCatalog) -> LoadedSession:
    """Build the session metadata and the team list in export order, plus every data problem found on the way."""
    warnings: list[DataWarning] = []
    info = extract_session_info(raw, schema.session, warnings)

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
    unknown_types: UnknownTypes = defaultdict(Counter)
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

        raw_sim = first_value(entry, fields.simulation_days)
        simulation_days = as_int(raw_sim, minimum=1)
        if simulation_days is None:
            warnings.append(DataWarning(code=WarningCode.MISSING_SIMULATION_DAYS, team=name,
                                        message=f"simulation_days is {raw_sim!r}, not a positive whole number"))
        raw_cur = first_value(entry, fields.current_day)
        current_day = as_int(raw_cur)
        if current_day is None:
            warnings.append(DataWarning(code=WarningCode.MISSING_CURRENT_DAY, team=name,
                                        message=f"current_day is {raw_cur!r}, not a whole number"))

        team = Team(
            name=name,
            id=as_text(first_value(entry, fields.id)),
            end_reason=as_text(first_value(entry, fields.end_reason)),
            is_completed=is_completed,
            simulation_days=simulation_days,
            current_day=current_day,
            actions=extract_actions(entry, schema.actions, catalog, name, warnings, unknown_types),
        )
        check_team_days(team, warnings)
        teams.append(team)

    for name, count in Counter(t.name for t in teams).items():
        if count > 1:
            warnings.append(DataWarning(code=WarningCode.DUPLICATE_TEAM_NAME,
                                        message=f"Duplicate team name '{name}' appears {count} times"))
    if info.total_players is not None and entries and info.total_players != len(teams):
        warnings.append(DataWarning(code=WarningCode.PLAYER_COUNT_MISMATCH,
                                    message=f"the export says {info.total_players} players, "
                                            f"but {len(teams)} team(s) were read"))
    report_unknown_types(unknown_types, warnings)

    return LoadedSession(
        info=info,
        simulation_days=session_simulation_days(teams, warnings),
        teams=teams,
        warnings=warnings,
    )
