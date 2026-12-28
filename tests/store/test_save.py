"""The Store step: file names, content, and never overwriting an earlier report."""

import json
from datetime import datetime, timedelta, timezone

from apollo_debrief.models import (
    Fact, Question, RejectedText, Report, ReportMetadata, ReportSection, Section, Statement,
)
from apollo_debrief.store.record import line_records
from apollo_debrief.store.save import save_report
from builders import fact

CREATED = datetime(2026, 12, 22, 14, 30, 5, tzinfo=timezone(timedelta(hours=1)))


def metadata(export_file="game.json") -> ReportMetadata:
    return ReportMetadata(program_version="1.2.3", created_at=CREATED, export_file=export_file, export_hash="sha256:e",
                          config_hash="sha256:c")


def test_files_and_content(tmp_path):
    folder = tmp_path / "new" / "folder"
    path = save_report("# Zoë\n", metadata(), [], folder)
    assert path == folder / "game_2026-12-22_143005.md"
    assert path.read_text(encoding="utf-8") == "# Zoë\n"
    assert json.loads(path.with_suffix(".json").read_text(encoding="utf-8")) == {
        "program_version": "1.2.3", "created_at": "2026-12-22T14:30:05+01:00", "export_file": "game.json", "export_hash": "sha256:e",
        "config_hash": "sha256:c", "model": "template", "prompt_version": None, "seed": None, "lines": [],
    }


def test_same_second_gets_a_new_name(tmp_path):
    paths = [save_report(text, metadata(), [], tmp_path) for text in ("one", "two", "three")]
    assert [p.name for p in paths] == ["game_2026-12-22_143005.md", "game_2026-12-22_143005_2.md",
                                       "game_2026-12-22_143005_3.md"]
    assert [p.read_text(encoding="utf-8") for p in paths] == ["one", "two", "three"]
    assert len(list(tmp_path.glob("*.json"))) == 3


def test_leftover_metadata_file_is_not_overwritten(tmp_path):
    old = tmp_path / "game_2026-12-22_143005.json"
    old.write_text("old", encoding="utf-8")
    assert save_report("new", metadata(), [], tmp_path).name == "game_2026-12-22_143005_2.md"
    assert old.read_text(encoding="utf-8") == "old"


def test_dots_in_the_export_name_are_kept(tmp_path):
    assert save_report("x", metadata("game.v1.2.json"), [], tmp_path).name == "game.v1.2_2026-12-22_143005.md"


# --- where each line comes from ---------------------------------------------------------------------

def training_fact(*teams, members=(), **evidence) -> Fact:
    return fact(*teams, rule_id="quiet", section=Section.MIDDLE, evidence=evidence, params={"category": "Training"},
                members=members)


def report(*statements, questions=()) -> Report:
    return Report(sections=[ReportSection(section=s, statements=statements if s == Section.MIDDLE else [])
                            for s in Section], questions=questions)


def test_records_in_report_order_and_who_wrote_them():
    refused = RejectedText(text="Zoë.", problems=["the number 9 is missing"])
    records = line_records(report(
        Statement(text="On day 9, Zoë.", template_text="Zoë: 9.", rejected=[refused], fact=training_fact("Zoë", day=9)),
        Statement(text="B: 5.", rejected=[refused], fact=training_fact("B", day=5)),
        questions=[Question(text="B?", fact=training_fact("B", day=5)), Question(text="General?")]))
    assert [(r.section, r.rule, r.teams, r.template, r.text, r.written_by) for r in records] == [
        ("middle", "quiet", ("Zoë",), "Zoë: 9.", "On day 9, Zoë.", "llm"),
        ("middle", "quiet", ("B",), "B: 5.", "B: 5.", "template"),  # the LLM tried, but the template was kept
        ("questions", "quiet", ("B",), "B?", "B?", "template"),
        ("questions", None, (), "General?", "General?", "config"),
    ]
    assert [r.rejected for r in records] == [[refused], [refused], [], []]
    assert records[0].evidence == {"day": 9} and records[0].labels == {"category": "Training"}
    assert records[3].evidence == {} and records[3].members == []


def test_a_group_keeps_the_numbers_of_each_team(tmp_path):
    members = training_fact("Zoë", length=54), training_fact("B", length=48)
    group = training_fact("Zoë", "B", members=members, common_days=30)
    path = save_report("x", metadata(), line_records(report(Statement(text="T", fact=group))), tmp_path)
    text = path.with_suffix(".json").read_text(encoding="utf-8")
    assert "Zoë" in text  # readable, not \\u00eb
    line, = json.loads(text)["lines"]
    assert line["evidence"] == {"common_days": 30}
    assert line["members"] == [{"teams": ["Zoë"], "evidence": {"length": 54}, "labels": {"category": "Training"}},
                               {"teams": ["B"], "evidence": {"length": 48}, "labels": {"category": "Training"}}]
