"""Problems found in the config files or the data, with a fixed severity per kind.

- ERROR:   something could not be used: a config file, the export, a team or an action is missing
           from the result. Always shown in full.
- WARNING: the data is suspicious or incomplete, but the program could carry on
           (e.g. with a fallback value). Shown as a count; listed with --warnings.
- INFO:    worth knowing, but expected in normal games (e.g. an action still pending at the end).
           Shown as a count; listed with --info.

Every step collects its issues in a list in its result (e.g. LoadedSession.issues).
"""

from enum import StrEnum

from pydantic import BaseModel, computed_field


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class IssueCode(StrEnum):
    """Every kind of issue. Values are stable: tests and reports rely on them."""
    # fatal: the program stops
    CONFIG_INVALID = "config_invalid"
    EXPORT_NOT_FOUND = "export_not_found"
    EXPORT_UNREADABLE = "export_unreadable"
    REPORT_NOT_SAVED = "report_not_saved"
    # load, session level
    NO_TEAMS = "no_teams"
    BAD_TEAMS_FIELD = "bad_teams_field"
    BAD_TEAM_ENTRY = "bad_team_entry"
    MISSING_TEAM_NAME = "missing_team_name"
    PLAYER_COUNT_MISMATCH = "player_count_mismatch"
    NO_SIMULATION_DAYS = "no_simulation_days"
    SIMULATION_DAYS_DIFFER = "simulation_days_differ"
    UNKNOWN_ACTION_TYPE = "unknown_action_type"
    # load, any level: an optional field has values, but none of them is valid
    BAD_FIELD = "bad_field"
    # load, team level
    MISSING_SIMULATION_DAYS = "missing_simulation_days"
    MISSING_CURRENT_DAY = "missing_current_day"
    CURRENT_DAY_OUT_OF_RANGE = "current_day_out_of_range"
    COMPLETED_BEFORE_LAST_DAY = "completed_before_last_day"
    TEAM_NOT_FINISHED = "team_not_finished"
    NO_ACTIONS_FIELD = "no_actions_field"
    BAD_ACTIONS_FIELD = "bad_actions_field"
    BAD_ACTION_LIST = "bad_action_list"
    BAD_ACTION_ENTRY = "bad_action_entry"
    BAD_PURCHASE_DAY = "bad_purchase_day"
    BAD_ACTIVATION_DAY = "bad_activation_day"
    PENDING_AT_END = "pending_at_end"
    ACTION_AFTER_LAST_DAY = "action_after_last_day"
    DUPLICATE_PENDING_ID = "duplicate_pending_id"
    # features step
    GAME_LENGTH_ESTIMATED = "game_length_estimated"
    GAME_LENGTH_UNKNOWN = "game_length_unknown"
    # rules step
    RULE_SKIPPED = "rule_skipped"
    # LLM step
    LLM_UNAVAILABLE = "llm_unavailable"
    LLM_TEXT_REJECTED = "llm_text_rejected"
    # validation step: the text of the report
    REPORT_STRUCTURE = "report_structure"
    REPORT_TEAM_NAME = "report_team_name"
    REPORT_NUMBER = "report_number"
    REPORT_BANNED_PHRASE = "report_banned_phrase"


SEVERITY: dict[IssueCode, Severity] = {
    IssueCode.CONFIG_INVALID: Severity.ERROR,
    IssueCode.EXPORT_NOT_FOUND: Severity.ERROR,
    IssueCode.EXPORT_UNREADABLE: Severity.ERROR,
    IssueCode.REPORT_NOT_SAVED: Severity.ERROR,

    IssueCode.NO_TEAMS: Severity.ERROR,
    IssueCode.BAD_TEAMS_FIELD: Severity.ERROR,
    IssueCode.BAD_TEAM_ENTRY: Severity.ERROR,  # team skipped
    IssueCode.MISSING_TEAM_NAME: Severity.ERROR,  # team skipped
    IssueCode.PLAYER_COUNT_MISMATCH: Severity.WARNING,
    IssueCode.NO_SIMULATION_DAYS: Severity.ERROR,
    IssueCode.SIMULATION_DAYS_DIFFER: Severity.ERROR,  # every game is one year: a different value is a data error
    IssueCode.UNKNOWN_ACTION_TYPE: Severity.WARNING,
    IssueCode.BAD_FIELD: Severity.WARNING,

    IssueCode.MISSING_SIMULATION_DAYS: Severity.WARNING,  # the session's value is used
    IssueCode.MISSING_CURRENT_DAY: Severity.WARNING,
    IssueCode.CURRENT_DAY_OUT_OF_RANGE: Severity.WARNING,
    IssueCode.COMPLETED_BEFORE_LAST_DAY: Severity.WARNING,
    IssueCode.TEAM_NOT_FINISHED: Severity.INFO,
    IssueCode.NO_ACTIONS_FIELD: Severity.ERROR,  # the team would look as if it did nothing
    IssueCode.BAD_ACTIONS_FIELD: Severity.ERROR,
    IssueCode.BAD_ACTION_LIST: Severity.ERROR,  # actions skipped
    IssueCode.BAD_ACTION_ENTRY: Severity.ERROR,  # action skipped
    IssueCode.BAD_PURCHASE_DAY: Severity.ERROR,  # action skipped
    IssueCode.BAD_ACTIVATION_DAY: Severity.WARNING,  # action kept, activation day unknown
    IssueCode.PENDING_AT_END: Severity.INFO,
    IssueCode.ACTION_AFTER_LAST_DAY: Severity.WARNING,
    IssueCode.DUPLICATE_PENDING_ID: Severity.WARNING,

    IssueCode.GAME_LENGTH_ESTIMATED: Severity.WARNING,
    IssueCode.GAME_LENGTH_UNKNOWN: Severity.ERROR,

    IssueCode.RULE_SKIPPED: Severity.WARNING,  # a rule needs data that is missing (e.g. the game length)

    # the template sentences are used instead, so the report is complete
    IssueCode.LLM_UNAVAILABLE: Severity.WARNING,
    IssueCode.LLM_TEXT_REJECTED: Severity.WARNING,

    # the report is still saved, but should not be used before this is fixed (usually a template in config/)
    IssueCode.REPORT_STRUCTURE: Severity.ERROR,
    IssueCode.REPORT_TEAM_NAME: Severity.ERROR,
    IssueCode.REPORT_NUMBER: Severity.ERROR,
    IssueCode.REPORT_BANNED_PHRASE: Severity.ERROR,
}

_missing = set(IssueCode) - set(SEVERITY)
assert not _missing, f"issue codes without a severity: {_missing}"


class DataIssue(BaseModel):
    """One problem. The severity follows from the code (see SEVERITY)."""
    code: IssueCode
    message: str
    team: str | None = None

    @computed_field
    @property
    def severity(self) -> Severity:
        return SEVERITY[self.code]

    def __str__(self) -> str:
        return f"Team '{self.team}': {self.message}" if self.team else self.message


def of_severity(issues: list[DataIssue], severity: Severity) -> list[DataIssue]:
    return [i for i in issues if i.severity == severity]
