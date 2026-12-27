"""Validation step: check the text of a report against the facts behind it.

Works on any Report, whoever phrased it (the templates or, later, an LLM), and only lists the
problems; the caller decides what to do about them.

A text phrased by the LLM is also compared with the template sentence it replaces (check_rephrased).

Not detected: evidence numbers used in each other's place (e.g. first and last day swapped), numbers
written as words, made-up team names next to the real one, and judgements that use no banned phrase.
"""

import re

from apollo_debrief.config_models import Config
from apollo_debrief.english_text import has_phrase, whole_words
from apollo_debrief.issues import DataIssue, IssueCode
from apollo_debrief.models import Fact, Report, Section
from apollo_debrief.report.markdown import QUESTIONS_TITLE, SECTION_TITLES

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_MASK = " # "  # stands for a name or label taken out of the text; keeps the surrounding words apart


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


def _labels(fact: Fact | None) -> list[str]:
    return list(fact.params.values()) if fact else []


def _mask_names(text: str, names: list[str]) -> tuple[str, list[str]]:
    """The text without the names, and the names found in it."""
    names = [n for n in names if n]
    if not names:
        return text, []
    pattern = re.compile(whole_words(names))
    return pattern.sub(_MASK, text), pattern.findall(text)


def check_text(text: str, fact: Fact | None, teams: list[str],
               banned_phrases: list[str]) -> list[tuple[IssueCode, str]]:
    """Problems of one sentence or question. fact=None: a general question, without team names or numbers."""
    if not text.strip():
        return [(IssueCode.REPORT_STRUCTURE, "empty text")]
    own_teams = fact.teams if fact else ()
    labels = _labels(fact)
    numbers = {str(n) for n in fact.evidence.values()} if fact else set()
    problems = []

    # Names and labels are taken out first: they may contain digits ("Team 7") or banned words ("Best Care").
    text, mentioned = _mask_names(text, [*teams, *labels])

    problems += [(IssueCode.REPORT_TEAM_NAME, f"team '{t}' is not named") for t in own_teams if t not in mentioned]
    problems += [(IssueCode.REPORT_TEAM_NAME, f"another team, '{name}', is named")
                 for name in dict.fromkeys(mentioned) if name not in own_teams and name not in labels]
    problems += [(IssueCode.REPORT_NUMBER, f"the number {n} is not in the evidence")
                 for n in dict.fromkeys(_NUMBER.findall(text)) if n not in numbers]
    if banned_phrases:
        found = re.findall(whole_words(banned_phrases), text, re.IGNORECASE)
        problems += [(IssueCode.REPORT_BANNED_PHRASE, f"banned phrase '{p}'") for p in dict.fromkeys(found)]
    return problems


def check_rephrased(original: str, text: str, fact: Fact | None, teams: list[str], banned_phrases: list[str],
                    required_phrases: list[list[str]]) -> list[tuple[IssueCode, str]]:
    """Problems of a text that replaces `original`: those of check_text, and anything that got lost or changed form.

    required_phrases: from the fact's rule. If the first phrase of a list is in `original`, the text must have
    at least one of the list.
    """
    problems = check_text(text, fact, teams, banned_phrases)
    names = [*teams, *_labels(fact)]
    old, old_names = _mask_names(original, names)
    new, new_names = _mask_names(text, names)
    kept = set(_NUMBER.findall(new))
    problems += [(IssueCode.REPORT_NUMBER, f"the number {n} is missing")
                 for n in dict.fromkeys(_NUMBER.findall(old)) if n not in kept]
    problems += [(IssueCode.REPORT_STRUCTURE, f"'{label}' is missing")
                 for label in dict.fromkeys(_labels(fact)) if label in old_names and label not in new_names]
    problems += [(IssueCode.REPORT_STRUCTURE, f"it must say {' or '.join(repr(p) for p in phrases)}")
                 for phrases in required_phrases if has_phrase(old, phrases[:1]) and not has_phrase(new, phrases)]
    if len(text.splitlines()) > 1:
        problems.append((IssueCode.REPORT_STRUCTURE, "it has more than one line"))
    if original.endswith("?") != text.endswith("?"):
        problems.append((IssueCode.REPORT_STRUCTURE,
                         "it should be a question" if original.endswith("?") else "it should not be a question"))
    return problems
