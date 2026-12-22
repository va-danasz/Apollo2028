"""The report as Markdown text."""

import re

from apollo_debrief.config_models import ReportConfig
from apollo_debrief.models import Report, Section

SECTION_TITLES = {
    Section.OPENING: "Opening",
    Section.MIDDLE: "Middle game",
    Section.FINAL: "Final stretch",
    Section.COMPARE: "Similar teams and outliers",
}

QUESTIONS_TITLE = "Questions for the debrief"

# Characters that could change the formatting, e.g. in a team name such as "*Stars*".
# An underscore inside a word (Team_1) is harmless and stays readable.
_SPECIAL = re.compile(r"[\\`*\[\]<>]|(?<![^\W_])_|_(?![^\W_])")


def escape(text: str) -> str:
    return _SPECIAL.sub(r"\\\g<0>", text)


def _bullets(texts: list[str]) -> str:
    return "\n".join(f"- {escape(text)}" for text in texts)


def to_markdown(report: Report, cfg: ReportConfig) -> str:
    """Title, each section as a heading and a bullet list (cfg.empty_section if it has no statements), then the questions."""
    blocks = [f"# {cfg.title}"]
    for s in report.sections:
        blocks.append(f"## {SECTION_TITLES[s.section]}")
        blocks.append(_bullets([st.text for st in s.statements]) or cfg.empty_section)
    blocks += [f"## {QUESTIONS_TITLE}", _bullets([q.text for q in report.questions])]
    return "\n\n".join(blocks) + "\n"
