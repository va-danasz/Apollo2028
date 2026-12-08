"""Reading the export file from disk (load_export)."""

import json

import pytest

from apollo_debrief.loading.loader import ExportError, load_export
from builders import raw_export, raw_team


def test_valid_export(tmp_path):
    path = tmp_path / "export.json"
    data = raw_export(raw_team("Alpha"))
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_export(path) == data


def test_non_ascii_text(tmp_path):
    path = tmp_path / "export.json"
    path.write_text(json.dumps({"players_data": [{"player_name": "Kórház Ő"}]}, ensure_ascii=False),
                    encoding="utf-8")
    assert load_export(path)["players_data"][0]["player_name"] == "Kórház Ő"


def test_empty_object(tmp_path):
    path = tmp_path / "export.json"
    path.write_text("{}", encoding="utf-8")
    assert load_export(path) == {}


def test_missing_file(tmp_path):
    with pytest.raises(ExportError, match="cannot open the file"):
        load_export(tmp_path / "nope.json")


def test_directory(tmp_path):
    with pytest.raises(ExportError, match="cannot open the file"):
        load_export(tmp_path)


def test_empty_file(tmp_path):
    path = tmp_path / "export.json"
    path.write_text("", encoding="utf-8")
    with pytest.raises(ExportError, match="not valid JSON"):
        load_export(path)


def test_broken_json_reports_position(tmp_path):
    path = tmp_path / "export.json"
    path.write_text('{\n  "a": 1,\n  "b": \n}', encoding="utf-8")
    with pytest.raises(ExportError, match=r"not valid JSON \(line 4, column 1"):
        load_export(path)


def test_not_utf8(tmp_path):
    path = tmp_path / "export.json"
    path.write_bytes('{"player_name": "Kórház"}'.encode("latin-1"))
    with pytest.raises(ExportError, match="not UTF-8"):
        load_export(path)


@pytest.mark.parametrize("content, found", [
    ("[]", "list"),
    ('[{"a": 1}]', "list"),
    ('"text"', "str"),
    ("42", "int"),
    ("null", "NoneType"),
])
def test_top_level_must_be_an_object(tmp_path, content, found):
    path = tmp_path / "export.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ExportError, match=f"expected a JSON object at the top level, found {found}"):
        load_export(path)
