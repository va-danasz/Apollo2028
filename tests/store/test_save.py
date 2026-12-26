"""The Store step: file names, content, and never overwriting an earlier report."""

import json
from datetime import datetime, timedelta, timezone

from apollo_debrief.models import ReportMetadata
from apollo_debrief.store.save import save_report

CREATED = datetime(2026, 12, 22, 14, 30, 5, tzinfo=timezone(timedelta(hours=1)))


def metadata(export_file="game.json") -> ReportMetadata:
    return ReportMetadata(created_at=CREATED, export_file=export_file, export_hash="sha256:e", config_hash="sha256:c")


def test_files_and_content(tmp_path):
    folder = tmp_path / "new" / "folder"
    path = save_report("# Zoë\n", metadata(), folder)
    assert path == folder / "game_2026-12-22_143005.md"
    assert path.read_text(encoding="utf-8") == "# Zoë\n"
    assert json.loads(path.with_suffix(".json").read_text(encoding="utf-8")) == {
        "created_at": "2026-12-22T14:30:05+01:00", "export_file": "game.json", "export_hash": "sha256:e",
        "config_hash": "sha256:c", "model": "template", "prompt_version": None, "seed": None,
    }


def test_same_second_gets_a_new_name(tmp_path):
    paths = [save_report(text, metadata(), tmp_path) for text in ("one", "two", "three")]
    assert [p.name for p in paths] == ["game_2026-12-22_143005.md", "game_2026-12-22_143005_2.md",
                                       "game_2026-12-22_143005_3.md"]
    assert [p.read_text(encoding="utf-8") for p in paths] == ["one", "two", "three"]
    assert len(list(tmp_path.glob("*.json"))) == 3


def test_leftover_metadata_file_is_not_overwritten(tmp_path):
    old = tmp_path / "game_2026-12-22_143005.json"
    old.write_text("old", encoding="utf-8")
    assert save_report("new", metadata(), tmp_path).name == "game_2026-12-22_143005_2.md"
    assert old.read_text(encoding="utf-8") == "old"


def test_dots_in_the_export_name_are_kept(tmp_path):
    assert save_report("x", metadata("game.v1.2.json"), tmp_path).name == "game.v1.2_2026-12-22_143005.md"
