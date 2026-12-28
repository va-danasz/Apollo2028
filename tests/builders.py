"""Builders for synthetic test data.

Tests never use real game exports (they must stay local): every export, team and action here is
made up. The schema map, catalog and config are built in code too, so the tests do not change
when the files in config/ are edited (tests/config/ checks those files separately).
"""

from apollo_debrief.config_models import ActionCatalog, Config, SchemaMap
from apollo_debrief.features.compute import compute_features
from apollo_debrief.issues import DataIssue, IssueCode
from apollo_debrief.models import Action, Fact, LoadedSession, Section, SessionFacts, SessionInfo, Team
from apollo_debrief.rules.evaluate import evaluate_rules
from apollo_debrief.rules.kinds import RulesConfig

OMIT = object()  # pass as a field value to leave the key out of the export entirely
_DEFAULT = object()

GAME_DAYS = 364

SCHEMA_DICT = {
    "session": {
        "path": "",
        "fields": {
            "session_code": ["session_code"],
            "session_status": ["session_status"],
            "export_timestamp": ["export_timestamp"],
            "total_players": ["total_players"],
            "active_players": ["active_players"],
        },
    },
    "teams": {
        "path": "players_data",
        "fields": {
            "name": ["player_name", "player_metadata.player_info.player_name"],
            "id": ["player_id"],
            "end_reason": ["simulation_metadata.end_reason"],
            "is_completed": ["simulation_metadata.is_completed"],
            "simulation_days": ["simulation_metadata.simulation_days"],
            "current_day": ["simulation_metadata.current_day", "final_metrics.simulation_days_completed"],
        },
    },
    "actions": {
        "path": "final_metrics.actions_taken",
        "fields": {
            "purchase_day": ["purchase_day"],
            "activation_day": ["activation_day"],
            "pending_id": ["pending_id"],
        },
    },
}

CATALOG_DICT = {
    "categories": {
        "staffing": {
            "label": "Staffing",
            "actions": {"hire_doctor": {"label": "Hire Physician", "done": "hired physicians"},
                        "hire_nurse": "Hire Nurse"},
        },
        "staff_wellbeing": {
            "label": "Staff wellbeing",
            "actions": {"peer_support": "Peer Support"},
        },
        "dashboard": {
            "label": "Dashboard unlocks",
            "counts_as_decision": False,
            "actions": {"unlock_hr_charts": "HR Charts"},
        },
    },
}


def make_schema() -> SchemaMap:
    return SchemaMap.model_validate(SCHEMA_DICT)


def make_catalog() -> ActionCatalog:
    return ActionCatalog.model_validate(CATALOG_DICT)


def make_config(opening_until=0.15, final_from=0.80, min_length_days=21, top_n=2,
                max_facts_per_section=3, from_facts=2, send_by="line",
                general=("G1?", "G2?", "G3?"), max_per_topic=None) -> Config:
    return Config.model_validate({
        "fallback_export_path": "data/does_not_exist.json",
        "output_dir": "does_not_exist",
        "phases": {"opening_until": opening_until, "final_from": final_from},
        "gaps": {"min_length_days": min_length_days, "top_n": top_n},
        "report": {"title": "Test report", "max_facts_per_section": {s: max_facts_per_section for s in Section},
                   "max_per_topic": max_per_topic or {},
                   "empty_section": "Nothing here.",
                   "questions": {"total": 3, "from_facts": from_facts, "general": list(general)}},
        "validation": {"banned_phrases": ["because", "due to", "best"]},
        "llm": {"send_by": send_by, "temperature": 0, "seed": 1, "attempts": 3, "max_tokens": 100, "timeout_seconds": 5},
    })


# --- raw export dicts (input of the Load step) ----------------------------------

def _put(d: dict, key: str, value) -> None:
    if value is not OMIT:
        d[key] = value


def raw_action(purchase_day, activation_day=_DEFAULT, pending_id=OMIT) -> dict:
    """One action entry. By default, it took effect 10 days after a valid purchase day.

    activation_day=OMIT leaves the key out (a pending action); None writes null.
    """
    if activation_day is _DEFAULT:
        valid_day = isinstance(purchase_day, int) and not isinstance(purchase_day, bool)
        activation_day = purchase_day + 10 if valid_day else OMIT
    item: dict = {}
    _put(item, "purchase_day", purchase_day)
    _put(item, "activation_day", activation_day)
    _put(item, "pending_id", pending_id)
    return item


def raw_team(name="Alpha", actions=OMIT, *, player_id=OMIT, current_day=GAME_DAYS, simulation_days=GAME_DAYS,
             is_completed=True, end_reason="completed") -> dict:
    """One entry of players_data. actions: dict action type -> list of entries (default: empty dict)."""
    meta: dict = {}
    _put(meta, "current_day", current_day)
    _put(meta, "simulation_days", simulation_days)
    _put(meta, "is_completed", is_completed)
    _put(meta, "end_reason", end_reason)
    team: dict = {"simulation_metadata": meta, "final_metrics": {}}
    _put(team, "player_name", name)
    _put(team, "player_id", player_id)
    _put(team["final_metrics"], "actions_taken", {} if actions is OMIT else actions)
    return team


def raw_export(*teams: dict, **session) -> dict:
    """A whole export. Session fields can be overridden (or left out with OMIT)."""
    export: dict = {}
    fields = {
        "session_code": "TEST01",
        "session_status": "completed",
        "export_timestamp": "2026-12-01T10:00:00",
        "total_players": len(teams),
        "active_players": len(teams),
        "players_data": list(teams),
    }
    fields.update(session)
    for key, value in fields.items():
        _put(export, key, value)
    return export


# --- internal models (input of the Features step) -------------------------------

def action(day: int, action_type="hire_doctor", pending: bool | None = False, activation_day=OMIT) -> Action:
    """An Action as the Load step would build it, with category and label from the test catalog."""
    known = make_catalog().lookup(action_type)
    category, label = known if known else ("other", action_type)
    if activation_day is OMIT:
        activation_day = None if pending else day + 10
    return Action(action_type=action_type, category=category, label=label, purchase_day=day,
                  activation_day=activation_day, pending=pending)


def team(name="Alpha", *actions: Action, current_day=GAME_DAYS, simulation_days=GAME_DAYS, **extra) -> Team:
    return Team(name=name, actions=sorted(actions, key=lambda a: (a.purchase_day, a.action_type)),
                current_day=current_day, simulation_days=simulation_days, **extra)


def mix(name, staffing, wellbeing, **extra) -> Team:
    """A team with this many decisions in each category."""
    return team(name, *(action(d + 1) for d in range(staffing)),
                *(action(d + 1, "peer_support") for d in range(wellbeing)), **extra)


def quiet_between(name, first, last) -> Team:
    """A team whose only quiet period between decisions runs from day first to day last."""
    return team(name, action(first - 1), action(last + 1))


def quiet_for(name, length, **extra) -> Team:
    """A team whose longest quiet period has this many days, from day 11 (then a decision every 10 days)."""
    return team(name, action(1), action(10), *(action(d) for d in range(11 + length, GAME_DAYS + 1, 10)), **extra)


def session(*teams: Team, simulation_days=GAME_DAYS, info: SessionInfo | None = None,
            issues: list[DataIssue] | None = None) -> LoadedSession:
    return LoadedSession(info=info or SessionInfo(), simulation_days=simulation_days, teams=list(teams),
                         issues=issues or [])


def codes(issues: list[DataIssue]) -> list[IssueCode]:
    return [i.code for i in issues]


# --- rules (input of the Rules step) ----------------------------------------------

def rule(kind="quiet_period", **settings) -> dict:
    """One rule entry of rules.yaml, with defaults that make it valid for its kind."""
    defaults = {
        "first_decision": {"section": "opening", "min_fraction": 0.05, "template": "{team}: {first_decision_day}"},
        "no_decisions": {"section": "opening", "template": "{team}"},
        "quiet_period": {"section": "by_days", "min_length_days": 21,
                         "template": "{team}: {first_quiet_day}-{last_quiet_day} ({length})"},
        "longest_quiet_period": {"section": "by_days", "min_length_days": 60, "min_lead_days": 20,
                                 "template": "{team}: {length}"},
        "busy_period": {"section": "by_days", "window_days": 30, "min_decisions": 3,
                        "template": "{team}: {decisions_in_period}"},
        "steady_pace": {"section": "compare", "max_quiet_days": 30, "template": "{team}: {longest_quiet_days}"},
        "repeated_action": {"section": "by_days", "min_count": {"opening": 3, "middle": 4, "final": 3},
                            "template": "{team} {action_done}: {times}"},
        "phase_focus": {"section": "by_days", "min_share": {"opening": 60, "middle": 60, "final": 60},
                        "min_count": {"opening": 3, "middle": 4, "final": 3},
                        "template": "{team}: {category} {category_decisions}/{phase_decisions}"},
        "category_outlier": {"section": "compare", "min_difference": 15, "min_count": 1,
                             "template": "{team}: {category} {share}"},
        "similar_mix": {"section": "compare", "max_difference": 15, "min_decisions": 4,
                        "template": "{teams}: {category} {min_share}-{max_share}",
                        "template_same_share": "{teams}: {category} {max_share}"},
        "all_started": {"section": "opening", "max_fraction": 0.15, "template": "{team_count}: {latest_first_day}"},
        "decision_range": {"section": "compare", "template": "{team_count} teams: {fewest}-{most}",
                           "template_same_number": "{team_count} teams: {most}"},
        "top_category": {"section": "compare", "template": "{team_count} teams: {category} {share}"},
    }[kind]
    return {"kind": kind, "importance": 3, **defaults, **settings}


def make_rules(**rules: dict) -> RulesConfig:
    return RulesConfig.model_validate({"rules": rules})


def facts(*teams: Team, simulation_days=GAME_DAYS, **rules: dict) -> SessionFacts:
    """What the Rules step finds in a session of these teams."""
    features = compute_features(session(*teams, simulation_days=simulation_days), make_catalog(), make_config())
    return evaluate_rules(features, make_rules(**rules), make_catalog())


# --- facts (input of the Report step and the later ones) ----------------------------

def fact(*teams: str, **fields) -> Fact:
    """A fact about these teams (default: Alpha, or no team with all_teams=True). Any field of Fact can be given."""
    if not teams and not fields.get("all_teams"):
        teams = ("Alpha",)
    defaults = {"rule_id": "r", "section": Section.OPENING, "importance": 3, "magnitude": 1, "evidence": {}}
    return Fact(teams=teams, **{**defaults, **fields})
