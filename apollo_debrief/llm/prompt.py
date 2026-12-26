"""The prompts for the LLM: for one line (a sentence or question), or for several numbered lines at once."""

import re

# Saved with every report: change it whenever a text below changes.
PROMPT_VERSION = "2"

_RULES = """\
You edit a short debrief report about a hospital-management game played by several teams. \
The reader is a facilitator who is not technical.

{task} Change only HOW it is said, never WHAT is said.

Facts:
- Keep every number and day, written as digits, and keep clear what each number refers to. Never calculate or round.
- Copy team names exactly, and the names of categories, charts and dashboards too.
- Add nothing: no teams, numbers, actions, reasons or effects.
- "Made no decisions" does not mean "did nothing". If a line lists other actions, keep them.
- "The typical share" compares a team with the other teams. Do not call it an average, a target or a normal value.

Style:
- Plain, everyday English. A statement has at most two short sentences.
- A question stays one open, neutral question about the same topic.
- Neutral: no praise, no criticism, no advice. Avoid words that hint at a judgement, such as inactive, slow, late, \
neglected, struggled, strong or weak.
- Never use these words: {banned}.
"""

_ONE_LINE = """
Answer with the rewritten line only: no quotation marks, no formatting, no comments.

Examples (made-up teams and numbers, never use them):
Line: Team Alpha made no decisions from day 401 to day 450 (50 days). Its only actions in that time were: Example Chart.
Answer: From day 401 to day 450 (50 days), Team Alpha made no decisions. Its only actions in that time were: Example Chart.
Line: What was Team Alpha paying attention to between day 401 and day 450?
Answer: Between day 401 and day 450, what was Team Alpha focusing on?"""

_NUMBERED = """- The lines are read one after the other, so vary how they start: some with the team, some with the days.

Lines:
- Answer with the same number of lines, in the same order, with the same line numbers. Never merge, split or skip lines.
- Every line must be clear on its own: name its team, and do not refer to another line.
- Write only the numbered lines: no headings, no quotation marks, no formatting, no comments.

Example (made-up teams and numbers, never use them):
Lines:
1. Team Alpha made no decisions from day 401 to day 450 (50 days). Its only actions in that time were: Example Chart.
2. Team Beta made no decisions from day 410 to day 460 (51 days).
3. Team Beta made 12 of its 48 decisions between day 470 and day 490.
Answer:
1. From day 401 to day 450 (50 days), Team Alpha made no decisions. Its only actions in that time were: Example Chart.
2. Team Beta went 51 days without a decision, from day 410 to day 460.
3. Of its 48 decisions, Team Beta made 12 between day 470 and day 490."""

_LINE = re.compile(r"\s*(\d+)[.):]\s+(.*\S)\s*")


def line_system_prompt(banned_phrases: list[str]) -> str:
    return _system("Rewrite the line you get so that it reads naturally.", _ONE_LINE, banned_phrases)


def lines_system_prompt(banned_phrases: list[str]) -> str:
    return _system("Rewrite the numbered lines you get so that they read naturally together.", _NUMBERED,
                   banned_phrases)


def _system(task: str, ending: str, banned_phrases: list[str]) -> str:
    return _RULES.format(task=task, banned=", ".join(banned_phrases) or "(none)") + ending


def line_prompt(text: str, problems: list[str]) -> str:
    """problems: what was wrong with the previous answer; empty if there was none."""
    if not problems:
        return f"Line: {text}"
    return f"Line: {text}\n\nAn earlier answer was not accepted: {'; '.join(problems)}. Write a new one."


def lines_prompt(texts: list[str]) -> str:
    return "Lines:\n" + "\n".join(f"{n}. {text}" for n, text in enumerate(texts, start=1))


def read_lines(answer: str, count: int) -> list[str] | None:
    """The texts of the numbered lines; None unless they are exactly 1, 2... count, with nothing else."""
    found = [_LINE.fullmatch(line) for line in answer.splitlines() if line.strip()]
    if not all(found) or [int(m[1]) for m in found] != list(range(1, count + 1)):
        return None
    return [m[2] for m in found]
