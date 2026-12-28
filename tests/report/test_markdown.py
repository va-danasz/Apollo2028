"""The Markdown text of a report."""

import pytest

from apollo_debrief.models import Question, Report, ReportSection, Section, Statement
from apollo_debrief.report.markdown import SECTION_TITLES, escape, to_markdown
from builders import fact, make_config


def test_every_section_has_a_title():
    assert set(SECTION_TITLES) == set(Section)


def test_markdown():
    statements = [Statement(text=t, fact=fact()) for t in ("One.", "*Two*.")]
    report = Report(sections=[ReportSection(section=Section.OPENING, statements=statements),
                              ReportSection(section=Section.COMPARE, statements=[])],
                    questions=[Question(text="Why _now_?"), Question(text="And then?")])
    assert to_markdown(report, make_config().report) == (
        "# Test report\n\n"
        "## Opening\n\n- One.\n- \\*Two\\*.\n\n"
        "## Similar teams and outliers\n\nNothing here.\n\n"
        "## Questions for the debrief\n\n- Why \\_now\\_?\n- And then?\n")


@pytest.mark.parametrize("text, expected", [
    ("Juniper's 4-AIM (31 days).", "Juniper's 4-AIM (31 days)."),
    ("Team_1", "Team_1"),
    ("_Stars_", r"\_Stars\_"),
    ("<b>[x](y)`", r"\<b\>\[x\](y)\`"),
    ("a\\b", r"a\\b"),
])
def test_escape(text, expected):
    assert escape(text) == expected
