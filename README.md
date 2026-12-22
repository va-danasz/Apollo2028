# Apollo2028
Generates a summary of the teams' actions based on the Apollo 2028 Healthcare Simulation Game

## Installation
Requires **Python 3.13** (pinned in `.python-version`; the program refuses to run on other versions).
```bash
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Usage
```bash
.venv/bin/python main.py path/to/export.json   # path relative to the current directory
.venv/bin/python main.py                       # uses fallback_export_path from config/config.yaml
.venv/bin/python main.py --warnings            # also list every warning (short: -w)
.venv/bin/python main.py --info                # also list every info message (short: -i)
.venv/bin/python main.py --session             # also show the session metadata (short: -s)
.venv/bin/python main.py --categories          # also show actions per category for each team (short: -c)
.venv/bin/python main.py --features            # also show the computed features of each team (short: -f)
.venv/bin/python main.py --rules               # also show the facts found by config/rules.yaml (short: -r)
.venv/bin/python main.py --actions             # also list every action of each team (short: -a)
.venv/bin/python main.py --output some/folder  # save the report there instead of output/ (short: -o)
```
Flags can be combined, e.g. `main.py -w -s -c -f -r`.

## Tests
pytest is installed with the other packages from `requirements.txt`. Run from the project root:
```bash
.venv/bin/python -m pytest                          # every test
.venv/bin/python -m pytest tests/loading            # one pipeline step only
.venv/bin/python -m pytest tests/features/test_team_features.py   # one file
.venv/bin/python -m pytest -k pending               # tests whose name contains "pending"
.venv/bin/python -m pytest -v                       # one line per test
.venv/bin/python -m pytest -x                       # stop at the first failure
.venv/bin/python -m pytest --cov                    # also show which lines of the program no test ran
.venv/bin/python -m pytest --cov --cov-report=html  # as a web page instead: open htmlcov/index.html
.venv/bin/python -m pytest --cov --cov-report=html --cov-report=term   # both
```
Coverage settings are in `.coveragerc`. It counts branches too (both sides of every `if`), and the runs of
`main.py` started by `tests/cli/`. 100% means every line and branch ran in some test, not that every result was
checked.

The tests use made-up data only (built in `tests/builders.py`), never a real export. They also build their own
schema map, catalog and config, so editing `config/` does not change their results. Only
`tests/config/test_settings.py` checks that the real files in `config/` load.

| Folder            | What it checks                                                                                   |
|-------------------|--------------------------------------------------------------------------------------------------|
| `tests/config/`   | reading the YAML files and their error messages, the config models' rules, the action catalog, issue severities |
| `tests/loading/`  | reading the export file, value parsing and fallback paths, actions, teams, session-level checks  |
| `tests/features/` | game length, phases, quiet periods, busiest day, per-team features                               |
| `tests/rules/`    | rules.yaml validation (kinds, sections, templates), each rule kind, sections of facts, fact order |
| `tests/report/`   | picking the facts, filling the templates, the Markdown report                                    |
| `tests/validation/` | checking the text: sections, team names, numbers, banned phrases                               |
| `tests/store/`    | saving the report and its metadata, never overwriting                                            |
| `tests/render/`   | the printed text (issue lists, session, teams, category table, features)                         |
| `tests/cli/`      | `main.py` run as a separate program: flags, exit codes, broken config, wrong Python version      |

`tests/cli/test_main.py` also runs the program on every `data/*.json` export found locally (only checks that it
runs without a crash); without one that test is skipped.

## Output (current stage)
The first lines report the problems found in the data, in three levels:
- **Errors** (red): something could not be used, e.g. an action without a valid purchase day was left out.
  Always listed in full.
- **Warnings** (orange): suspicious or incomplete data; the program carried on. Only the count is shown;
  `--warnings` lists them.
- **Info** (green): worth knowing but normal, e.g. an action still pending when the game ended.
  Only the count is shown; `--info` lists them.

Each line has a short code, such as `[pending_at_end]`. Colours are used only in a terminal, and not when
the `NO_COLOR` environment variable is set. If a config file or the export cannot be read, the program
prints an error the same way and stops.

With `--session`: session code, status, export time, number of teams (and the player counts
written in the export) and the game length in days.

With `--features`: the phase boundaries (opening / middle game / final stretch, in days), then for
each team: actions per phase and per category, the longest quiet periods, the busiest day and the
number of actions still pending at the end. All days are purchase days. Phases, quiet periods and
the busiest day count only decisions: categories marked `counts_as_decision: false` in
`config/actions.yaml` (dashboard unlocks) are left out of them.

With `--rules`: every fact found by the rules in `config/rules.yaml`, in report order (section, then
importance), each with its evidence (the numbers the report may mention) and the phases it touches.
The report uses only some of these facts (see below).

With `--categories`: a table with one row per team and the number of actions in each category.

The last line is the full path of the saved **debrief report**; the report itself is not printed. It is a
Markdown file with the sections Opening, Middle game, Final stretch and
Similar teams and outliers, and Questions for the debrief. Each section has the most important facts, at most one per team, written with
the templates in `config/rules.yaml`. A section without facts gets one neutral sentence. The
comparison section names teams that used a much larger share of their decisions on one category than the others.

At the end are three **questions for the debrief**. At most two are about a fact in the report (the `question` of
its rule in `config/rules.yaml`; at most one per rule and per team), the rest are general questions from
`config/config.yaml`.

The text is checked before it is saved: every section and question is there, each sentence names the team(s) its
fact is about and no other team, every number is in the evidence of that fact, and none of the `banned_phrases` in
`config/config.yaml` (causes, praise, criticism) is used. A problem is listed as an error at the top, such as
`[report_number]`; the report is still saved, but should not be used until the template or question in `config/` is
fixed. The check cannot see everything (e.g. two numbers swapped), so read the report before using it.

The report is saved in `output/` (`output_dir` in `config/config.yaml`, or `--output`), as
`<export name>_<date>_<time>.md`. Next to it, a `.json` file with the same name says how it was made: time,
export file, fingerprints (hashes) of the export and of the config files, and the model (`template`: no LLM
was used). Earlier reports are never overwritten. `output/` is not in git, because reports contain real team names.

With `--actions` (`-a`), each team gets a header (number of actions, first and last action day, last day
reached, end reason), followed by its actions sorted by purchase day, each with its category and readable name:
```
Errors: 0
Warnings: 0
Info: 3 (run with --info to list them)

Owala (36 actions, first: day 2, last: day 335, reached day 364 of 364, end_reason: completed)
  day   2  Dashboard unlocks   4-AIM Trends
  day   3  Dashboard unlocks   HR Charts
  ...
```

## Configuration
- `config/config.yaml`: tunable settings: the default export path, the output folder, the phase boundaries (as fractions
  of the game length), which quiet periods `--features` shows, and the report's title, number of facts per
  section, sentence for empty sections and general questions,
  and the phrases the report may not use.
- `config/schema_map.yaml`: where each field is found in the export (session metadata, team name,
  game length, last day reached, end reason, actions).
- `config/actions.yaml`: the category and readable name of each action type. An action type that is
  not listed there is reported as a warning and counted under "Other". A category can be marked
  `counts_as_decision: false` to leave it out of the timing features.
- `config/rules.yaml`: the fact rules: what each looks for (its kind and settings), where its facts go in
  the report, their importance and a plain sentence template. The kinds and their evidence are listed at
  the top of the file. A template may only use placeholders its kind provides; this is checked at startup.
  Actions that do not count as a decision (e.g. dashboard unlocks) never break a quiet period; a rule with a
  `template_with_non_decisions` mentions them when they fall on the fact's days, a rule without one does not.

All four files are checked at startup: a misspelled, missing or repeated key stops the program with a short error message.
