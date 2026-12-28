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
    """Every kind of issue, with its fixed severity. Values are stable: tests and reports rely on them."""
    severity: Severity

    def __new__(cls, value: str, severity: Severity):
        """Called for each line below: the member is the text (value), and also has a severity."""
        member = str.__new__(cls, value)
        member._value_ = value
        member.severity = severity
        return member

    # fatal: the program stops
    CONFIG_INVALID = "config_invalid", Severity.ERROR
    EXPORT_NOT_FOUND = "export_not_found", Severity.ERROR
    EXPORT_UNREADABLE = "export_unreadable", Severity.ERROR
    REPORT_NOT_SAVED = "report_not_saved", Severity.ERROR
    # load, session level
    NO_TEAMS = "no_teams", Severity.ERROR
    BAD_TEAMS_FIELD = "bad_teams_field", Severity.ERROR
    BAD_TEAM_ENTRY = "bad_team_entry", Severity.ERROR  # team skipped
    MISSING_TEAM_NAME = "missing_team_name", Severity.ERROR  # team skipped
    PLAYER_COUNT_MISMATCH = "player_count_mismatch", Severity.WARNING
    NO_SIMULATION_DAYS = "no_simulation_days", Severity.ERROR
    SIMULATION_DAYS_DIFFER = "simulation_days_differ", Severity.ERROR  # every game should be one year
    UNKNOWN_ACTION_TYPE = "unknown_action_type", Severity.WARNING
    # load, any level: an optional field has values, but none of them is valid
    BAD_FIELD = "bad_field", Severity.WARNING
    # load, team level
    MISSING_SIMULATION_DAYS = "missing_simulation_days", Severity.WARNING  # the session's value is used
    MISSING_CURRENT_DAY = "missing_current_day", Severity.WARNING
    CURRENT_DAY_OUT_OF_RANGE = "current_day_out_of_range", Severity.WARNING
    COMPLETED_BEFORE_LAST_DAY = "completed_before_last_day", Severity.WARNING
    TEAM_NOT_FINISHED = "team_not_finished", Severity.INFO
    NO_ACTIONS_FIELD = "no_actions_field", Severity.ERROR  # the team would look as if it did nothing
    BAD_ACTIONS_FIELD = "bad_actions_field", Severity.ERROR
    BAD_ACTION_LIST = "bad_action_list", Severity.ERROR  # actions skipped
    BAD_ACTION_ENTRY = "bad_action_entry", Severity.ERROR  # action skipped
    BAD_PURCHASE_DAY = "bad_purchase_day", Severity.ERROR  # action skipped
    BAD_ACTIVATION_DAY = "bad_activation_day", Severity.WARNING  # action kept, activation day unknown
    PENDING_AT_END = "pending_at_end", Severity.INFO
    ACTION_AFTER_LAST_DAY = "action_after_last_day", Severity.WARNING
    DUPLICATE_PENDING_ID = "duplicate_pending_id", Severity.WARNING
    # features step
    GAME_LENGTH_ESTIMATED = "game_length_estimated", Severity.WARNING
    GAME_LENGTH_UNKNOWN = "game_length_unknown", Severity.ERROR
    # rules step
    RULE_SKIPPED = "rule_skipped", Severity.WARNING  # a rule needs data that is missing (e.g. the game length)
    # LLM step: the template sentences are used instead, so the report is complete
    LLM_UNAVAILABLE = "llm_unavailable", Severity.WARNING
    LLM_TEXT_REJECTED = "llm_text_rejected", Severity.WARNING
    # validation step: the text of the report. It is still saved, but should not be used before this is fixed
    # (usually a template in config/)
    REPORT_STRUCTURE = "report_structure", Severity.ERROR
    REPORT_TEAM_NAME = "report_team_name", Severity.ERROR
    REPORT_NUMBER = "report_number", Severity.ERROR
    REPORT_BANNED_PHRASE = "report_banned_phrase", Severity.ERROR


class DataIssue(BaseModel):
    """One problem. The severity follows from the code (see IssueCode)."""
    code: IssueCode
    message: str
    team: str | None = None

    @computed_field
    @property
    def severity(self) -> Severity:
        return self.code.severity

    def __str__(self) -> str:
        return f"Team '{self.team}': {self.message}" if self.team else self.message


def of_severity(issues: list[DataIssue], severity: Severity) -> list[DataIssue]:
    return [i for i in issues if i.severity == severity]
