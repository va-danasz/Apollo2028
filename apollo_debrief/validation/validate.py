"""Validation step: check the text of a report against the facts behind it.

Works on any Report, whoever phrased it (the templates or, later, an LLM), and only lists the
problems; the caller decides what to do about them.

Not detected: evidence numbers used in each other's place (e.g. first and last day swapped), numbers
written as words, made-up team names next to the real one, and judgements that use no banned phrase.
"""

import re

from apollo_debrief.config_models import Config
from apollo_debrief.issues import DataIssue, IssueCode
from apollo_debrief.models import Fact, Report, Section
from apollo_debrief.report.markdown import QUESTIONS_TITLE, SECTION_TITLES

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_MASK = " # "  # stands for a name or label taken out of the text; keeps the words around it apart


def _whole(phrases: list[str]) -> str:
    """A pattern for any of the phrases as whole words, the longest first (so "Elite Hospital" before "Elite")."""
    options = "|".join(re.escape(p) for p in sorted(phrases, key=len, reverse=True))
    return rf"(?<!\w)(?:{options})(?!\w)"


def validate_report(report: Report, teams: list[str], config: Config) -> list[DataIssue]:
    """Every problem found, in report order; empty if the report is fine. `teams`: every team in the session."""
    issues = _structure(report, config.report.questions.total)
    texts = [(SECTION_TITLES[s.section], st.text, st.fact) for s in report.sections for st in s.statements]
    texts += [(QUESTIONS_TITLE, q.text, q.fact) for q in report.questions]
    for place, text, fact in texts:
        issues += [DataIssue(code=code, message=f'{place}: {problem} in "{text}"')
                   for code, problem in check_text(text, fact, teams, config.validation.banned_phrases)]
    return issues


def _structure(report: Report, questions: int) -> list[DataIssue]:
    problems = []
    found = [s.section for s in report.sections]
    if found != list(Section):
        problems.append(f"the sections should be {', '.join(Section)}, but are {', '.join(found) or 'missing'}")
    if len(report.questions) != questions:
        problems.append(f"there should be {questions} questions, but there are {len(report.questions)}")
    return [DataIssue(code=IssueCode.REPORT_STRUCTURE, message=p) for p in problems]


def check_text(text: str, fact: Fact | None, teams: list[str],
               banned_phrases: list[str]) -> list[tuple[IssueCode, str]]:
    """Problems of one sentence or question. fact=None: a general question, without team names or numbers."""
    if not text.strip():
        return [(IssueCode.REPORT_STRUCTURE, "empty text")]
    own_teams = fact.teams if fact else ()
    labels = list(fact.params.values()) if fact else []
    numbers = {str(n) for n in fact.evidence.values()} if fact else set()
    problems = []

    # Names and labels are taken out first: they may contain digits ("Team 7") or banned words ("Best Care").
    names = [n for n in [*teams, *labels] if n]
    mentioned: list[str] = []
    if names:
        pattern = re.compile(_whole(names))
        mentioned = pattern.findall(text)
        text = pattern.sub(_MASK, text)

    problems += [(IssueCode.REPORT_TEAM_NAME, f"team '{t}' is not named") for t in own_teams if t not in mentioned]
    problems += [(IssueCode.REPORT_TEAM_NAME, f"another team, '{name}', is named")
                 for name in dict.fromkeys(mentioned) if name not in own_teams and name not in labels]
    problems += [(IssueCode.REPORT_NUMBER, f"the number {n} is not in the evidence")
                 for n in dict.fromkeys(_NUMBER.findall(text)) if n not in numbers]
    if banned_phrases:
        found = re.findall(_whole(banned_phrases), text, re.IGNORECASE)
        problems += [(IssueCode.REPORT_BANNED_PHRASE, f"banned phrase '{p}'") for p in dict.fromkeys(found)]
    return problems
