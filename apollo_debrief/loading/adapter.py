"""Map the raw export dict to internal models, using paths from schema_map.yaml."""

from collections import Counter, defaultdict
from collections.abc import Callable

from apollo_debrief.config_models import (
    OTHER_CATEGORY,
    ActionCatalog,
    ActionsSection,
    SchemaMap,
    SessionSection,
)
from apollo_debrief.issues import DataIssue, IssueCode
from apollo_debrief.models import Action, LoadedSession, SessionInfo, Team

# action type -> team name -> number of actions of that type (0 if the export lists the type with no entries)
UnknownTypes = defaultdict[str, Counter[str]]

# A parser turns a raw export value into the wanted type, or returns None if the value is not valid.
Parser = Callable[[object], object]


# --- reading values ------------------------------------------------------------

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


def _is_absent(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def parse_text(value) -> str | None:
    """A non-blank string (stripped), or a whole number written as text (e.g. a numeric id)."""
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None


def parse_bool(value) -> bool | None:
    return value if isinstance(value, bool) else None


def int_parser(minimum: int) -> Parser:
    """Whole numbers >= minimum. A float with no fractional part (12.0) is accepted as 12; bool is not."""
    def parse(value) -> int | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, int) and value >= minimum:
            return value
        return None
    return parse


parse_count = int_parser(0)  # player counts
parse_day = int_parser(0)  # game days; negative days are invalid
parse_length = int_parser(1)  # simulation_days


class Lookup:
    """Result of reading one field through its list of paths."""

    def __init__(self, value, rejected: list[tuple[str, object]]):
        self.value = value  # the first valid value, or None
        self.rejected = rejected  # (path, raw value) of every present but invalid value, in path order

    @property
    def missing(self) -> bool:
        """No path had any value at all."""
        return self.value is None and not self.rejected

    def describe_rejected(self) -> str:
        return ", ".join(f"{path}={raw!r}" for path, raw in self.rejected)


def lookup(entry, paths: list[str], parse: Parser) -> Lookup:
    """Try the paths in order; return the first value that `parse` accepts.

    Absent and blank values are skipped. Present but invalid values are skipped too, and
    collected in `rejected`, so the caller can report them if no path gives a valid value.
    """
    rejected = []
    for path in paths:
        raw = get_path(entry, path)
        if _is_absent(raw):
            continue
        value = parse(raw)
        if value is not None:
            return Lookup(value, rejected)
        rejected.append((path, raw))
    return Lookup(None, rejected)


def read_optional(entry, paths: list[str], parse: Parser, field: str, issues: list[DataIssue],
                  team: str | None = None) -> object | None:
    """Read a field that may be missing. Present but invalid values give one BAD_FIELD warning."""
    found = lookup(entry, paths, parse)
    if found.value is None and found.rejected:
        issues.append(DataIssue(code=IssueCode.BAD_FIELD, team=team,
                                message=f"no valid {field} (found: {found.describe_rejected()}); treated as unknown"))
    return found.value


def read_expected(entry, paths: list[str], parse: Parser, field: str, issues: list[DataIssue],
                  code: IssueCode, team: str | None = None, consequence: str = "") -> object | None:
    """Read a field that should be there. Missing or invalid gives one issue with `code`."""
    found = lookup(entry, paths, parse)
    if found.value is None:
        problem = "missing" if found.missing else f"not valid (found: {found.describe_rejected()})"
        issues.append(DataIssue(code=code, team=team, message=f"{field} is {problem}{consequence}"))
    return found.value


# --- session -------------------------------------------------------------------

def extract_session_info(raw: dict, section: SessionSection, issues: list[DataIssue]) -> SessionInfo:
    """Read the session metadata. Missing fields stay None; fields of the wrong type are reported."""
    root = get_path(raw, section.path)
    if not isinstance(root, dict):
        issues.append(DataIssue(code=IssueCode.BAD_FIELD,
                                message=f"no session metadata found at '{section.path}'"))
        return SessionInfo()

    fields = section.fields
    return SessionInfo(
        session_code=read_optional(root, fields.session_code, parse_text, "session_code", issues),
        session_status=read_optional(root, fields.session_status, parse_text, "session_status", issues),
        export_timestamp=read_optional(root, fields.export_timestamp, parse_text, "export_timestamp", issues),
        total_players=read_optional(root, fields.total_players, parse_count, "total_players", issues),
        active_players=read_optional(root, fields.active_players, parse_count, "active_players", issues),
    )


# --- actions -------------------------------------------------------------------

def extract_actions(entry: dict, actions_map: ActionsSection, catalog: ActionCatalog, team: str,
                    issues: list[DataIssue], unknown_types: UnknownTypes) -> list[Action]:
    """Flatten the 'action type -> list of entries' dict into Actions, sorted by purchase day.

    - missing/invalid purchase_day: the action is skipped (it cannot be placed on the timeline);
    - no activation_day: the action is pending (INFO);
    - activation_day not mapped in schema_map.yaml: pending is unknown (None), no issue;
    - invalid activation_day, or one before the purchase day: activation_day=None, not pending (WARNING);
    - repeated pending_id: both actions are kept.
    Action types missing from the catalog are kept under the "other" category and recorded in
    `unknown_types`; the caller reports them once for the whole session.
    """
    path = actions_map.path
    fields = actions_map.fields
    by_type = get_path(entry, path)
    if by_type is None:
        issues.append(DataIssue(code=IssueCode.NO_ACTIONS_FIELD, team=team,
                                message=f"no actions found at '{path}'"))
        return []
    if not isinstance(by_type, dict):
        issues.append(DataIssue(code=IssueCode.BAD_ACTIONS_FIELD, team=team,
                                message=f"'{path}' is not a dict, ignoring it"))
        return []

    actions = []
    for action_type, items in by_type.items():
        if not isinstance(items, list):
            issues.append(DataIssue(code=IssueCode.BAD_ACTION_LIST, team=team,
                                    message=f"actions of '{action_type}' are not a list, ignoring them"))
            continue
        known = catalog.lookup(action_type)
        if known is None:
            unknown_types[action_type][team] += 0  # listed even if the team has no entries of this type
        category, label = known if known else (OTHER_CATEGORY, action_type)

        for item in items:
            if not isinstance(item, dict):
                issues.append(DataIssue(code=IssueCode.BAD_ACTION_ENTRY, team=team,
                                        message=f"skipping malformed '{action_type}' entry: {item!r}"))
                continue
            pending_id = lookup(item, fields.pending_id, parse_text).value
            purchase_day = read_expected(item, fields.purchase_day, parse_day,
                                         f"purchase_day of '{action_type}' (pending_id={pending_id})",
                                         issues, IssueCode.BAD_PURCHASE_DAY, team, "; action skipped")
            if purchase_day is None:
                continue

            activation = lookup(item, fields.activation_day, parse_day)
            activation_day = activation.value
            # Without a mapped activation_day, a missing value says nothing about pending.
            pending = activation.missing if fields.activation_day else None
            if pending is None:
                pass
            elif pending:
                issues.append(DataIssue(code=IssueCode.PENDING_AT_END, team=team,
                                        message=f"'{action_type}' bought on day {purchase_day} was still "
                                                f"pending when the game ended"))
            elif activation_day is None:
                issues.append(DataIssue(code=IssueCode.BAD_ACTIVATION_DAY, team=team,
                                        message=f"'{action_type}' bought on day {purchase_day} has no valid "
                                                f"activation_day (found: {activation.describe_rejected()})"))
            elif activation_day < purchase_day:
                issues.append(DataIssue(code=IssueCode.BAD_ACTIVATION_DAY, team=team,
                                        message=f"'{action_type}' bought on day {purchase_day} has activation_day "
                                                f"{activation_day}, before the purchase; treated as unknown"))
                activation_day = None

            if known is None:
                unknown_types[action_type][team] += 1
            actions.append(Action(
                action_type=action_type,
                category=category,
                label=label,
                purchase_day=purchase_day,
                activation_day=activation_day,
                pending=pending,
                pending_id=pending_id,
            ))

    ids = Counter(a.pending_id for a in actions if a.pending_id is not None)
    for pending_id, count in ids.items():
        if count > 1:
            issues.append(DataIssue(code=IssueCode.DUPLICATE_PENDING_ID, team=team,
                                    message=f"pending_id '{pending_id}' appears {count} times"))

    # Stable, reproducible order: by day, then by action type.
    actions.sort(key=lambda a: (a.purchase_day, a.action_type))
    return actions


# --- checks --------------------------------------------------------------------

def check_team_days(team: Team, issues: list[DataIssue]) -> None:
    """Check simulation_days, current_day and the action days against each other."""
    sim, cur = team.simulation_days, team.current_day
    if sim is not None and cur is not None:
        if cur > sim:
            issues.append(DataIssue(code=IssueCode.CURRENT_DAY_OUT_OF_RANGE, team=team.name,
                                    message=f"current_day {cur} is after the last game day ({sim})"))
        elif cur < sim and team.is_completed:
            issues.append(DataIssue(code=IssueCode.COMPLETED_BEFORE_LAST_DAY, team=team.name,
                                    message=f"marked as completed, but reached only day {cur} of {sim}"))
        elif cur < sim:
            issues.append(DataIssue(code=IssueCode.TEAM_NOT_FINISHED, team=team.name,
                                    message=f"reached day {cur} of {sim} (end_reason: {team.end_reason})"))

    last_day = cur if cur is not None else sim
    if last_day is None:
        return
    late = [a for a in team.actions if a.purchase_day > last_day]
    if late:
        days = ", ".join(str(a.purchase_day) for a in late)
        issues.append(DataIssue(code=IssueCode.ACTION_AFTER_LAST_DAY, team=team.name,
                                message=f"{len(late)} action(s) bought after day {last_day} (days: {days}); kept"))


def session_simulation_days(teams: list[Team], issues: list[DataIssue]) -> int | None:
    """The game length for the whole session: the teams' most common simulation_days value.

    On a tie, the value that appears first in the export wins.
    """
    counts = Counter(t.simulation_days for t in teams if t.simulation_days is not None)
    if not counts:
        if teams:
            issues.append(DataIssue(code=IssueCode.NO_SIMULATION_DAYS,
                                    message="no team has a valid simulation_days; game length unknown"))
        return None
    value = counts.most_common(1)[0][0]
    if len(counts) > 1:
        found = ", ".join(f"{days} ({n} team(s))" for days, n in sorted(counts.items()))
        issues.append(DataIssue(code=IssueCode.SIMULATION_DAYS_DIFFER,
                                message=f"teams have different simulation_days: {found}; using {value}"))
    return value


def report_unknown_types(unknown_types: UnknownTypes, issues: list[DataIssue]) -> None:
    """One warning per unknown action type, for the whole session."""
    for action_type, per_team in sorted(unknown_types.items()):
        total = sum(per_team.values())
        issues.append(DataIssue(
            code=IssueCode.UNKNOWN_ACTION_TYPE,
            message=f"action type '{action_type}' is not in config/actions.yaml "
                    f"({total} action(s) in {sum(1 for n in per_team.values() if n)} team(s)); "
                    f"counted as 'other'"))


# --- session -------------------------------------------------------------------

def extract_session(raw: dict, schema: SchemaMap, catalog: ActionCatalog) -> LoadedSession:
    """Build the session metadata and the team list in export order, plus every issue found on the way."""
    issues: list[DataIssue] = []
    info = extract_session_info(raw, schema.session, issues)

    list_path = schema.teams.path
    fields = schema.teams.fields
    entries = get_path(raw, list_path)
    if entries is None or entries == []:
        issues.append(DataIssue(code=IssueCode.NO_TEAMS, message=f"No teams found at '{list_path}'"))
        entries = []
    elif not isinstance(entries, list):
        issues.append(DataIssue(code=IssueCode.BAD_TEAMS_FIELD,
                                message=f"'{list_path}' is not a list ({type(entries).__name__}), no teams read"))
        entries = []

    teams = []
    unknown_types: UnknownTypes = defaultdict(Counter)
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            issues.append(DataIssue(code=IssueCode.BAD_TEAM_ENTRY,
                                    message=f"Skipping {list_path}[{i}]: not a dict ({type(entry).__name__})"))
            continue
        name = read_expected(entry, fields.name, parse_text, f"team name of {list_path}[{i}]", issues,
                             IssueCode.MISSING_TEAM_NAME, consequence="; team skipped")
        if name is None:
            continue

        team = Team(
            name=name,
            id=read_optional(entry, fields.id, parse_text, "id", issues, name),
            end_reason=read_optional(entry, fields.end_reason, parse_text, "end_reason", issues, name),
            is_completed=read_optional(entry, fields.is_completed, parse_bool, "is_completed", issues, name),
            simulation_days=read_expected(entry, fields.simulation_days, parse_length, "simulation_days", issues,
                                          IssueCode.MISSING_SIMULATION_DAYS, name),
            current_day=read_expected(entry, fields.current_day, parse_day, "current_day", issues,
                                      IssueCode.MISSING_CURRENT_DAY, name),
            actions=extract_actions(entry, schema.actions, catalog, name, issues, unknown_types),
        )
        check_team_days(team, issues)
        teams.append(team)

    # Team names are unique: the game does not allow two teams with the same name.
    if info.total_players is not None and entries and info.total_players != len(teams):
        issues.append(DataIssue(code=IssueCode.PLAYER_COUNT_MISMATCH,
                                message=f"the export says {info.total_players} players, "
                                        f"but {len(teams)} team(s) were read"))
    report_unknown_types(unknown_types, issues)

    return LoadedSession(
        info=info,
        simulation_days=session_simulation_days(teams, issues),
        teams=teams,
        issues=issues,
    )
