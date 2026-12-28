"""End to end: run main.py as a separate process, as a user would.

Tests that need a broken config or Python version file run a copy of the program in a temporary folder.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from apollo_debrief.settings import ROOT, config_hash, files_hash
from builders import raw_action, raw_export, raw_team

ANSI = re.compile(r"\033\[")


def without_saved_line(stdout: str) -> str:
    """The output without its last line, which has the time in it."""
    text, saved = stdout.rstrip("\n").rsplit("\n", 1)
    assert saved.startswith("Report saved: ")
    return text


@pytest.fixture(autouse=True)
def output_dir(tmp_path, monkeypatch):
    """Every run saves its report here, never in the project's own output folder."""
    folder = tmp_path / "saved"
    monkeypatch.setattr(sys.modules[__name__], "OUTPUT", folder)
    return folder


OUTPUT = None  # set by the fixture above


def run(*args, cwd=None, main=ROOT / "main.py", env_extra=None, default_output=False):
    """default_output: leave out --output. Only with a copy of the program, which has its own output folder."""
    if not default_output:
        args = (*args, "--output", OUTPUT)
    env = {k: v for k, v in os.environ.items() if k != "NO_COLOR"}
    env.update({"LLM_BASE_URL": "", "LLM_MODEL": "", "LLM_API_KEY": ""})  # not the real .env
    env.update(env_extra or {})
    return subprocess.run([sys.executable, str(main), *map(str, args)], capture_output=True, text=True,
                          cwd=cwd or ROOT, env=env, timeout=60)


@pytest.fixture
def export_file(tmp_path):
    raw = raw_export(
        raw_team("Alpha", {
            "unlock_hr_charts": [raw_action(1, pending_id="p0")],
            "hire_doctor": [raw_action(5, pending_id="p1"), raw_action(363, activation_day=None, pending_id="p2")],
            "peer_support": [raw_action(120, pending_id="p3")],
        }),
        raw_team("Beta", {"buy_helicopter": [raw_action(40)]}, current_day=200, is_completed=False,
                 end_reason="timeout"),
    )
    path = tmp_path / "export.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


@pytest.fixture
def project_copy(tmp_path):
    """A copy of the program (code, config, version file) that a test may break."""
    dest = tmp_path / "project"
    dest.mkdir()
    shutil.copy(ROOT / "main.py", dest)
    shutil.copy(ROOT / ".python-version", dest)
    shutil.copytree(ROOT / "apollo_debrief", dest / "apollo_debrief",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "config", dest / "config")
    return dest


# --- normal runs ----------------------------------------------------------------------------

def test_default_output(export_file, output_dir):
    result = run(export_file)
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[0] == "Errors: 0"
    assert lines[1].startswith("Warnings: 1 (run with --warnings")  # the unknown action type
    assert lines[2].startswith("Info: 2 (run with --info")  # one pending action, one team not finished
    assert not any(line.startswith("Alpha (") for line in lines)  # the teams' actions: only with --actions
    assert result.stderr == ""
    assert lines[3] == "" and len(lines) == 6  # the report itself is not printed
    assert lines[4].startswith("Wording: template sentences")
    assert lines[5].startswith("Report saved: ")
    report, = output_dir.glob("*.md")
    lines = report.read_text(encoding="utf-8").splitlines()
    headings = [line for line in lines if line.startswith("#")]
    assert headings[1:] == ["## Opening (days 1–55)", "## Middle game (days 56–291)",
                            "## Final stretch (days 292–364)", "## Similar teams and outliers",
                            "## Questions for the debrief"]
    questions = lines[lines.index("## Questions for the debrief"):]
    assert sum(line.startswith("- ") and line.endswith("?") for line in questions) == 4
    assert headings[0].startswith("# ")
    # from the real rules.yaml: Alpha decided on days 5, 120 and 363
    assert any("Alpha" in line for line in lines[lines.index(headings[2]):])


def test_relative_path_from_another_directory(export_file):
    result = run(export_file.name, cwd=export_file.parent)
    assert result.returncode == 0, result.stderr


def test_all_flags(export_file):
    result = run(export_file, "-w", "-i", "-s", "-c", "-f", "-a", "-r")
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert re.search(r"(?m)^Facts: \d+$", out)
    assert "WARNING [unknown_action_type]" in out
    assert "INFO [pending_at_end] Team 'Alpha'" in out
    assert "INFO [team_not_finished] Team 'Beta'" in out
    assert "Session:     TEST01" in out
    assert "Actions per category" in out
    assert "Phases (364-day game): opening days 1-55" in out
    assert "Alpha (4 actions, first: day 1, last: day 363, reached day 364 of 364, end_reason: completed)" in out
    assert "  day   5  Staffing" in out


def test_long_flags_same_as_short(export_file):
    short = run(export_file, "-w", "-i", "-s", "-c", "-f", "-a", "-r")
    long = run(export_file, "--warnings", "--info", "--session", "--categories", "--features", "--actions",
               "--rules")
    assert without_saved_line(short.stdout) == without_saved_line(long.stdout)


def test_output_is_reproducible(export_file):
    first, second = (without_saved_line(run(export_file, "-f", "-a", "-r").stdout) for _ in range(2))
    assert first == second


def test_no_colors_when_not_a_terminal(export_file):
    """stdout is a pipe here, so no colour codes even with errors present."""
    result = run(export_file, "-w", "-i")
    assert not ANSI.search(result.stdout)


def test_export_with_data_errors_still_runs(tmp_path):
    raw = raw_export(raw_team("A", {"hire_doctor": [raw_action(None), raw_action(3)]}), raw_team(None))
    path = tmp_path / "export.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    result = run(path, "-a")
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("Errors: 2\n")
    assert "[bad_purchase_day]" in result.stdout
    assert "[missing_team_name]" in result.stdout
    assert "A (1 actions" in result.stdout


def test_export_without_teams(tmp_path):
    path = tmp_path / "export.json"
    path.write_text("{}", encoding="utf-8")
    result = run(path, "-f", "-s", "-c", "-r", "-w")
    assert result.returncode == 0, result.stderr
    assert "ERROR [no_teams]" in result.stdout
    assert "ERROR [game_length_unknown]" in result.stdout
    assert "WARNING [rule_skipped]" in result.stdout
    assert "Facts: 0" in result.stdout


# --- the saved report --------------------------------------------------------------------------------

def test_report_is_saved_with_metadata(export_file, output_dir):
    result = run(export_file)
    assert result.returncode == 0, result.stderr
    report, = output_dir.glob("*.md")
    meta_file, = output_dir.glob("*.json")
    assert result.stdout.endswith(f"\nReport saved: {report}\n")
    assert re.fullmatch(r"export_\d{4}-\d\d-\d\d_\d{6}", report.stem)
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    assert meta["export_file"] == "export.json"
    assert meta["export_hash"] == files_hash(export_file)
    assert meta["config_hash"] == config_hash()


def test_default_output_folder_is_in_the_project(project_copy, export_file):
    result = run(export_file, main=project_copy / "main.py", cwd=project_copy.parent, default_output=True)
    assert result.returncode == 0, result.stderr
    assert len(list((project_copy / "output").glob("*.md"))) == 1


def test_invalid_report_is_an_error_but_is_saved(project_copy, export_file, output_dir):
    rules = project_copy / "config" / "rules.yaml"
    text = rules.read_text(encoding="utf-8")
    rules.write_text(text.replace("no decisions, from", "no decisions, failed, from"), encoding="utf-8")
    result = run(export_file, main=project_copy / "main.py")
    assert result.returncode == 0, result.stderr
    assert not result.stdout.startswith("Errors: 0")
    assert "ERROR [report_banned_phrase] Middle game: banned phrase 'failed' in \"Of all teams, Alpha" in result.stdout
    assert len(list(output_dir.glob("*.md"))) == 1


def test_saved_path_is_absolute(export_file):
    result = run(export_file, "-o", "sub/../here", cwd=export_file.parent, default_output=True)
    assert result.returncode == 0, result.stderr
    saved = Path(result.stdout.splitlines()[-1].removeprefix("Report saved: "))
    assert saved.is_absolute() and saved.is_file()
    assert saved.parent == (export_file.parent / "here").resolve()


def test_report_cannot_be_saved(export_file, output_dir):
    output_dir.write_text("a file, not a folder", encoding="utf-8")
    result = run(export_file)
    assert result.returncode == 1
    assert "ERROR [report_not_saved]" in result.stderr
    assert "Report saved" not in result.stdout


# --- the LLM --------------------------------------------------------------------------------------------

@pytest.fixture
def llm_env():
    """The settings of a fake LLM server that adds "In this game, " to the start of every line it gets."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            lines = body["messages"][1]["content"].removeprefix("Lines:\n")
            text = re.sub(r"(?m)^(?:Line: |(\d+\. ))", r"\1In this game, ", lines)
            reply = json.dumps({"choices": [{"message": {"content": text}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield {"LLM_BASE_URL": f"http://127.0.0.1:{httpd.server_port}/v1", "LLM_MODEL": "fake"}
    httpd.shutdown()
    thread.join()
    httpd.server_close()


def test_report_phrased_by_the_llm(export_file, output_dir, llm_env):
    result = run(export_file, env_extra=llm_env)
    assert result.returncode == 0, result.stderr
    assert "The LLM (fake) is phrasing the report" in result.stderr
    assert re.search(r"(?m)^Wording: (\d+) of \1 sentences by the LLM \(fake\)$", result.stdout)
    report, = output_dir.glob("*.md")
    assert "- In this game, Of all teams, Alpha had the longest period" in report.read_text(encoding="utf-8")
    meta = json.loads(report.with_suffix(".json").read_text(encoding="utf-8"))
    assert meta["model"] == "fake" and meta["prompt_version"] and meta["seed"] is not None
    assert re.fullmatch(r"\d+\.\d+\.\d+", meta["program_version"])
    # the .json lists exactly the lines of the report
    assert [line["text"] for line in meta["lines"]] == [
        line.removeprefix("- ") for line in report.read_text(encoding="utf-8").splitlines() if line.startswith("- ")]
    assert {line["written_by"] for line in meta["lines"]} == {"llm", "config"}


def test_llm_not_running_gives_the_template_report(export_file, output_dir):
    result = run(export_file, "-w", env_extra={"LLM_BASE_URL": "http://127.0.0.1:1/v1", "LLM_MODEL": "m"})
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("Errors: 0")
    assert result.stdout.count("WARNING [llm_unavailable]") == 1
    assert "Wording: 0 of " in result.stdout
    report, = output_dir.glob("*.md")
    assert "- Of all teams, Alpha had the longest period" in report.read_text(encoding="utf-8")
    assert json.loads(report.with_suffix(".json").read_text(encoding="utf-8"))["model"] == "template"


def test_incomplete_llm_settings_stop_the_program(export_file):
    result = run(export_file, env_extra={"LLM_MODEL": "m"})
    assert result.returncode == 1
    assert "ERROR [config_invalid]" in result.stderr and "LLM_BASE_URL" in result.stderr


# --- fatal errors ------------------------------------------------------------------------------------

def test_export_not_found(tmp_path):
    result = run(tmp_path / "missing.json")
    assert result.returncode == 1
    assert "ERROR [export_not_found]" in result.stderr
    assert result.stdout == ""


def test_export_is_a_directory(tmp_path):
    result = run(tmp_path)
    assert result.returncode == 1
    assert "[export_not_found]" in result.stderr


@pytest.mark.parametrize("content", ["{not json", "[]", ""])
def test_export_unreadable(tmp_path, content):
    path = tmp_path / "export.json"
    path.write_text(content, encoding="utf-8")
    result = run(path)
    assert result.returncode == 1
    assert "ERROR [export_unreadable]" in result.stderr


def test_unknown_flag(export_file):
    result = run(export_file, "--nope")
    assert result.returncode == 2  # argparse
    assert "unrecognized arguments" in result.stderr


def test_fallback_export_path(project_copy):
    (project_copy / "data").mkdir()
    (project_copy / "data" / "e.json").write_text(json.dumps(raw_export(raw_team("Fallback"))), encoding="utf-8")
    config = project_copy / "config" / "config.yaml"
    text = re.sub(r"(?m)^fallback_export_path:.*$", "fallback_export_path: data/e.json",
                  config.read_text(encoding="utf-8"))
    config.write_text(text, encoding="utf-8")

    result = run("-a", main=project_copy / "main.py", cwd=project_copy.parent)  # path is relative to the project
    assert result.returncode == 0, result.stderr
    assert "Fallback (0 actions" in result.stdout


def test_missing_fallback_export(project_copy):
    config = project_copy / "config" / "config.yaml"
    text = re.sub(r"(?m)^fallback_export_path:.*$", "fallback_export_path: data/nothing.json",
                  config.read_text(encoding="utf-8"))
    config.write_text(text, encoding="utf-8")
    result = run(main=project_copy / "main.py")
    assert result.returncode == 1
    assert "[export_not_found]" in result.stderr
    assert "fallback_export_path" in result.stderr


@pytest.mark.parametrize("file", ["config.yaml", "schema_map.yaml", "actions.yaml", "rules.yaml"])
def test_broken_config_stops_the_program(project_copy, export_file, file):
    (project_copy / "config" / file).write_text("unexpected_key: 1\n", encoding="utf-8")
    result = run(export_file, main=project_copy / "main.py")
    assert result.returncode == 1
    assert "ERROR [config_invalid]" in result.stderr
    assert f"config/{file}" in result.stderr
    assert result.stdout == ""


def test_missing_config_file(project_copy, export_file):
    (project_copy / "config" / "actions.yaml").unlink()
    result = run(export_file, main=project_copy / "main.py")
    assert result.returncode == 1
    assert "config/actions.yaml not found" in result.stderr


def test_wrong_python_version(project_copy, export_file):
    (project_copy / ".python-version").write_text("3.9\n", encoding="utf-8")
    result = run(export_file, main=project_copy / "main.py")
    assert result.returncode == 1
    assert "needs Python 3.9" in result.stderr


def test_python_version_patch_part_is_ignored(project_copy, export_file):
    major_minor = f"{sys.version_info.major}.{sys.version_info.minor}"
    (project_copy / ".python-version").write_text(f"{major_minor}.99\n", encoding="utf-8")
    assert run(export_file, main=project_copy / "main.py").returncode == 0


def test_missing_python_version_file(project_copy, export_file):
    (project_copy / ".python-version").unlink()
    result = run(export_file, main=project_copy / "main.py")
    assert result.returncode == 1
    assert ".python-version is missing" in result.stderr


# --- the real export, if there is one locally (never committed) ----------------------------------

REAL_EXPORTS = sorted(Path(ROOT / "data").glob("*.json"))


@pytest.mark.parametrize("path", REAL_EXPORTS or [pytest.param(None, marks=pytest.mark.skip("no local export"))],
                         ids=lambda p: p.name if p else "none")
def test_real_export_runs(path):
    result = run(path, "-s", "-c", "-f", "-a", "-r")
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("Errors: ")
    assert "[report_" not in result.stdout  # the text passes the validation
