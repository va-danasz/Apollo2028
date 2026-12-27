"""List where each line of a report comes from, to be saved next to it."""

from apollo_debrief.models import Fact, LineRecord, MemberRecord, Question, Report, Statement

QUESTIONS = "questions"  # the section name of the questions


def line_records(report: Report) -> list[LineRecord]:
    """One record per statement and question, in report order. (The sentence of an empty section has no record.)"""
    return ([_record(section.section, st) for section in report.sections for st in section.statements]
            + [_record(QUESTIONS, q) for q in report.questions])


def _record(section: str, item: Statement | Question) -> LineRecord:
    fact: Fact | None = item.fact
    if fact is None:
        written_by = "config"
    else:
        written_by = "template" if item.template_text is None else "llm"
    return LineRecord(
        section=section,
        rule=fact.rule_id if fact else None,
        teams=fact.teams if fact else (),
        evidence=fact.evidence if fact else {},
        labels=fact.params if fact else {},
        members=[MemberRecord(teams=m.teams, evidence=m.evidence, labels=m.params) for m in fact.members] if fact else [],
        template=item.text if item.template_text is None else item.template_text,
        text=item.text,
        written_by=written_by,
        rejected=item.rejected,
    )
