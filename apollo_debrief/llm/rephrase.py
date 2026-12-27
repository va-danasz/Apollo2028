"""LLM step: let the LLM phrase the sentences of the template report.

The LLM gets one line, one section or the whole report at a time (llm.send_by in config.yaml). In every case
each line stays tied to its own fact and is checked against it. A line that is not accepted is asked for
again on its own, and after that keeps its template sentence, so the report is always complete.
"""

from collections.abc import Callable

from apollo_debrief.config_models import Config
from apollo_debrief.issues import DataIssue, IssueCode
from apollo_debrief.llm.client import LlmClient, LlmError
from apollo_debrief.llm.prompt import line_prompt, line_system_prompt, lines_prompt, lines_system_prompt, read_lines
from apollo_debrief.models import Question, RejectedText, RephrasedReport, Report, Statement
from apollo_debrief.report.markdown import QUESTIONS_TITLE, SECTION_TITLES
from apollo_debrief.rules.kinds import RulesConfig
from apollo_debrief.validation.validate import check_rephrased

Item = Statement | Question
Check = Callable[[Item, str], list[str]]  # (the template sentence's item, the new text) -> problems


def rephrase_report(report: Report, teams: list[str], rules: RulesConfig, llm: LlmClient,
                    config: Config) -> RephrasedReport:
    """A new report; the given one is not changed. `teams`: every team in the session.
    `rules`: only for their required_phrases; the LLM never gets the rules.

    General questions stay as they are in the config. If the LLM gives no usable answer to any attempt at
    a line, it is not asked again: the remaining lines keep their template sentence.
    """
    report = report.model_copy(deep=True)
    sections: list[tuple[str, list[Item]]] = [(SECTION_TITLES[s.section], list(s.statements)) for s in report.sections]
    sections.append((QUESTIONS_TITLE, [q for q in report.questions if q.fact is not None]))
    lines = [(place, item) for place, items in sections for item in items]

    def check(item: Item, text: str) -> list[str]:
        return [problem for _, problem in
                check_rephrased(item.text, text, item.fact, teams, config.validation.banned_phrases,
                                rules.rules[item.fact.rule_id].required_phrases)]

    issues: list[DataIssue] = []
    accepted = 0
    try:
        for batch in _batches(sections, config.llm.send_by):
            answers = _ask_together([item for _, item in batch], llm, config) if len(batch) > 1 else None
            for i, (place, item) in enumerate(batch):
                text = answers[i] if answers else None
                problems = check(item, text) if text is not None else []
                if problems:
                    item.rejected.append(RejectedText(text=text, problems=problems))
                if text is None or problems:
                    text, problems = _ask_alone(item, problems, check, llm, config)
                if problems:
                    issues.append(DataIssue(code=IssueCode.LLM_TEXT_REJECTED, message=(
                        f'{place}: the template sentence "{item.text}" was kept; '
                        f'the LLM\'s last text was "{text}" ({"; ".join(problems)})')))
                else:
                    item.template_text, item.text = item.text, text
                    accepted += 1
    except LlmError as e:
        issues.append(DataIssue(code=IssueCode.LLM_UNAVAILABLE, message=(
            f"{e}; {len(lines) - accepted} of {len(lines)} texts keep their template sentence")))
    return RephrasedReport(report=report, issues=issues, accepted=accepted, total=len(lines))


def _batches(sections: list[tuple[str, list[Item]]], send_by: str) -> list[list[tuple[str, Item]]]:
    """The lines (with the title of their section) that are sent together."""
    by_section = [[(place, item) for item in items] for place, items in sections if items]
    if send_by == "section":
        return by_section
    lines = [line for section in by_section for line in section]
    return [lines] if send_by == "report" else [[line] for line in lines]


def _ask_together(items: list[Item], llm: LlmClient, config: Config) -> list[str] | None:
    """One unchecked text per item; None if there is no answer or its lines cannot be matched to the items."""
    try:
        answer = llm.complete(lines_system_prompt(config.validation.banned_phrases),
                              lines_prompt([item.text for item in items]), seed=config.llm.seed)
    except LlmError:
        return None  # each line is asked for alone; if the server is down, that will tell
    return read_lines(answer, len(items))


def _ask_alone(item: Item, problems: list[str], check: Check, llm: LlmClient, config: Config) -> tuple[str, list[str]]:
    """The LLM's last text and its problems (none = accepted). Raises LlmError if no attempt gave a text.

    problems: what was wrong with the line in the answer for several lines, if there was one.
    Texts that are not accepted are added to item.rejected.
    """
    system = line_system_prompt(config.validation.banned_phrases)
    text, error = None, None
    for attempt in range(config.llm.attempts):
        try:
            # another seed each time, otherwise the same answer could come back
            answer = llm.complete(system, line_prompt(item.text, problems), seed=config.llm.seed + attempt)
        except LlmError as e:
            error = e
            continue
        text, problems = answer, check(item, answer)
        if not problems:
            break
        item.rejected.append(RejectedText(text=text, problems=problems))
    if text is None:
        raise error
    return text, problems
