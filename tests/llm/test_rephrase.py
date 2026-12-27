"""The LLM step with a mock LLM: accepted texts, retries, and falling back to the template sentence."""

import pytest

from apollo_debrief.issues import IssueCode, Severity
from apollo_debrief.llm.client import LlmError
from apollo_debrief.llm.prompt import line_system_prompt, lines_system_prompt, read_lines
from apollo_debrief.llm.rephrase import rephrase_report
from apollo_debrief.models import Fact, Question, Report, ReportSection, Section, Statement
from builders import codes, make_config, make_rules, rule
from mock_llm import MockLlm

CONFIG = make_config()  # 3 attempts, seed 1
TEAMS = ["Alpha", "Beta"]
RULES = make_rules(r=rule("no_decisions"))


def fact(team: str) -> Fact:
    return Fact(rule_id="r", section=Section.OPENING, teams=(team,), importance=3, magnitude=1, evidence={"day": 9})


def make_report() -> Report:
    """Three texts for the LLM: two statements and one question about a fact. The general question is not sent."""
    opening = [Statement(text=f"{t} started on day 9.", fact=fact(t)) for t in TEAMS]
    return Report(
        sections=[ReportSection(section=s, statements=opening if s == Section.OPENING else []) for s in Section],
        questions=[Question(text="What did Alpha do?", fact=fact("Alpha")), Question(text="General?")])


def texts(report: Report) -> list[str]:
    return [st.text for s in report.sections for st in s.statements] + [q.text for q in report.questions]


def test_every_text_is_replaced():
    original = make_report()
    llm = MockLlm("On day 9, Alpha started.", "On day 9, Beta started.", "What was Alpha doing?")
    result = rephrase_report(original, TEAMS, RULES, llm, CONFIG)
    assert texts(result.report) == ["On day 9, Alpha started.", "On day 9, Beta started.", "What was Alpha doing?",
                                    "General?"]
    assert (result.accepted, result.total, result.issues) == (3, 3, [])
    assert original == make_report()  # not changed
    assert [c.user for c in llm.calls] == ["Line: Alpha started on day 9.", "Line: Beta started on day 9.",
                                           "Line: What did Alpha do?"]
    assert all(c.system == line_system_prompt(["because", "due to", "best"]) and c.seed == 1 for c in llm.calls)
    assert "because, due to, best" in llm.calls[0].system


def test_retry_with_another_seed_and_the_problem():
    llm = MockLlm("Alpha started.", LlmError("slow"), "On day 9, Alpha started.", "On day 9, Beta started.", "Alpha?")
    result = rephrase_report(make_report(), TEAMS, RULES, llm, CONFIG)
    assert (result.accepted, result.issues) == (3, [])
    assert [c.seed for c in llm.calls] == [1, 2, 3, 1, 1]
    assert "the number 9 is missing" in llm.calls[1].user
    assert "not accepted" not in llm.calls[3].user  # the next text starts clean


def test_required_phrase_of_the_rule():
    rules = make_rules(r=rule("no_decisions", template="{team} started", required_phrases=[["started", "began"]]))
    llm = MockLlm("Alpha: day 9.", "Alpha began on day 9.", "Day 9: Beta started.", "What was Alpha doing?")
    result = rephrase_report(make_report(), TEAMS, rules, llm, CONFIG)
    assert texts(result.report)[:2] == ["Alpha began on day 9.", "Day 9: Beta started."]
    assert "it must say 'started' or 'began'" in llm.calls[1].user


def test_every_rejected_text_is_kept_with_its_line():
    llm = MockLlm("1. Alpha started.\n2. On day 9, Beta started.\n3. What was Alpha doing?",
                  LlmError("slow"), "Alpha began.", "On day 9, Alpha started.")
    result = rephrase_report(make_report(), TEAMS, RULES, llm, make_config(send_by="report"))
    alpha, beta = result.report.sections[0].statements
    assert [(r.text, r.problems) for r in alpha.rejected] == [("Alpha started.", ["the number 9 is missing"]),
                                                              ("Alpha began.", ["the number 9 is missing"])]
    assert (alpha.text, alpha.template_text) == ("On day 9, Alpha started.", "Alpha started on day 9.")
    assert beta.rejected == []


def test_line_that_keeps_its_template_has_every_attempt():
    llm = MockLlm("a", "b", "c", "On day 9, Beta started.", "What was Alpha doing?")
    alpha = rephrase_report(make_report(), TEAMS, RULES, llm, CONFIG).report.sections[0].statements[0]
    assert [r.text for r in alpha.rejected] == ["a", "b", "c"]
    assert (alpha.text, alpha.template_text) == ("Alpha started on day 9.", None)


def test_rejected_text_keeps_the_template_sentence():
    llm = MockLlm("Alpha started.", "Alpha was the best on day 9.", "Beta started on day 9.",
                  "On day 9, Beta started.", "What was Alpha doing?")
    result = rephrase_report(make_report(), TEAMS, RULES, llm, CONFIG)
    assert texts(result.report)[:2] == ["Alpha started on day 9.", "On day 9, Beta started."]
    assert result.accepted == 2
    [issue] = result.issues
    assert (issue.code, issue.severity) == (IssueCode.LLM_TEXT_REJECTED, Severity.WARNING)
    assert issue.message.startswith('Opening: the template sentence "Alpha started on day 9." was kept')
    assert "another team, 'Beta', is named" in issue.message


def test_no_answer_stops_asking_but_keeps_finished_texts():
    llm = MockLlm("On day 9, Alpha started.", LlmError("a"), LlmError("b"), LlmError("server down"))
    result = rephrase_report(make_report(), TEAMS, RULES, llm, CONFIG)
    assert texts(result.report) == ["On day 9, Alpha started.", "Beta started on day 9.", "What did Alpha do?",
                                    "General?"]
    assert len(llm.calls) == 4
    assert codes(result.issues) == [IssueCode.LLM_UNAVAILABLE]
    assert result.issues[0].severity == Severity.WARNING
    assert result.issues[0].message == "server down; 2 of 3 texts keep their template sentence"


def test_nothing_to_rephrase():
    empty = Report(sections=[ReportSection(section=s, statements=[]) for s in Section],
                   questions=[Question(text="General?")] * 3)
    result = rephrase_report(empty, TEAMS, RULES, MockLlm(), CONFIG)
    assert (result.report, result.accepted, result.total, result.issues) == (empty, 0, 0, [])


# --- several lines at once ------------------------------------------------------------------------

BOTH = "Lines:\n1. Alpha started on day 9.\n2. Beta started on day 9."


def test_by_section():
    llm = MockLlm("1. On day 9, Alpha started.\n2. Day 9: Beta started.", "What was Alpha doing?")
    result = rephrase_report(make_report(), TEAMS, RULES, llm, make_config(send_by="section"))
    assert texts(result.report) == ["On day 9, Alpha started.", "Day 9: Beta started.", "What was Alpha doing?",
                                    "General?"]
    assert (result.accepted, result.total, result.issues) == (3, 3, [])
    assert [c.user for c in llm.calls] == [BOTH, "Line: What did Alpha do?"]  # a section of one line: sent as a line
    banned = ["because", "due to", "best"]
    assert [c.system for c in llm.calls] == [lines_system_prompt(banned), line_system_prompt(banned)]


def test_by_report():
    llm = MockLlm("1. On day 9, Alpha started.\n2. Day 9: Beta started.\n3. What was Alpha doing?")
    result = rephrase_report(make_report(), TEAMS, RULES, llm, make_config(send_by="report"))
    assert (result.accepted, result.issues) == (3, [])
    assert [c.user for c in llm.calls] == [BOTH + "\n3. What did Alpha do?"]
    assert result.report.questions[0].text == "What was Alpha doing?"


def test_only_the_bad_line_is_asked_for_again():
    llm = MockLlm("1. On day 9, Alpha started.\n2. Beta started.", "On day 9, Beta started.", "What was Alpha doing?")
    result = rephrase_report(make_report(), TEAMS, RULES, llm, make_config(send_by="section"))
    assert texts(result.report)[:2] == ["On day 9, Alpha started.", "On day 9, Beta started."]
    assert result.accepted == 3
    assert llm.calls[1].user.startswith("Line: Beta started on day 9.\n")
    assert "the number 9 is missing" in llm.calls[1].user


def test_swapped_lines_are_not_accepted():
    llm = MockLlm("1. On day 9, Beta started.\n2. On day 9, Alpha started.",
                  "Alpha: day 9.", "Beta: day 9.", "What was Alpha doing?")
    result = rephrase_report(make_report(), TEAMS, RULES, llm, make_config(send_by="section"))
    assert texts(result.report)[:2] == ["Alpha: day 9.", "Beta: day 9."]


@pytest.mark.parametrize("bad", ["1. On day 9, Alpha started, and so did Beta.", LlmError("cut off")])
def test_unusable_answer_for_several_lines_falls_back_to_single_lines(bad):
    llm = MockLlm(bad, "Alpha: day 9.", "Beta: day 9.", "What was Alpha doing?")
    result = rephrase_report(make_report(), TEAMS, RULES, llm, make_config(send_by="section"))
    assert (result.accepted, result.issues) == (3, [])
    assert llm.calls[1].user == "Line: Alpha started on day 9."


def test_server_down_when_sending_by_report():
    llm = MockLlm(*[LlmError("down")] * 4)
    result = rephrase_report(make_report(), TEAMS, RULES, llm, make_config(send_by="report"))
    assert result.report == make_report()
    assert codes(result.issues) == [IssueCode.LLM_UNAVAILABLE]


@pytest.mark.parametrize("answer, expected", [
    ("1. A\n2. B", ["A", "B"]),
    (" 1) A \n\n2: B\n", ["A", "B"]),
    ("1. A", None),
    ("1. A\n2. B\n3. C", None),
    ("2. B\n1. A", None),
    ("Here you are:\n1. A\n2. B", None),
    ("1. A\nand more\n2. B", None),
    ("", None),
])
def test_read_lines(answer, expected):
    assert read_lines(answer, 2) == expected
