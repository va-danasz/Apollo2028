# Apollo2028
Generates a summary of the teams' actions based on the Apollo 2028 Healthcare Simulation Game

## Installation
Requires **Python 3.13** (pinned in `.python-version`; the program refuses to run on other versions).
```bash
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp -n .env.example .env   # then set your own values
```
`.env` holds the address, model name and optional API key of the local LLM server. It is not in git; never put a
real key in `.env.example`. Environment variables with the same names win over `.env`. Without
these settings the report is made of template sentences.

The server must have an OpenAI-compatible API (e.g. LM Studio, Ollama, llama.cpp) and run on your own machine or an
internal server: the sentences sent to it contain real team names. If the server keeps logs, switch off logging of
the requests' content.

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
| `tests/config/`   | reading the YAML files and the LLM settings, their error messages, the config models' rules, the action catalog, issue severities |
| `tests/loading/`  | reading the export file, value parsing and fallback paths, actions, teams, session-level checks  |
| `tests/features/` | game length, phases, quiet periods, busiest day, per-team features                               |
| `tests/rules/`    | rules.yaml validation (kinds, sections, templates), each rule kind, groups of teams, sections of facts, fact order |
| `tests/report/`   | picking the facts and the questions, filling the templates, the Markdown report                  |
| `tests/validation/` | checking the text: sections, team names, numbers, banned phrases, rephrased sentences          |
| `tests/llm/`      | the LLM client against a small test server; phrasing the report with a mock LLM: retries, fallback |
| `tests/store/`    | saving the report, its metadata and the evidence of each line, never overwriting                 |
| `tests/render/`   | the printed text (issue lists, session, teams, category table, features, facts, who wrote the sentences), joining lists in a sentence |
| `tests/test_pipeline.py` | every step together, from a raw export to the checked report, with a mock LLM             |
| `tests/cli/`      | `main.py` run as a separate program: flags, exit codes, broken config, wrong Python version, the LLM step with a fake server |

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
The report uses only some of these facts (see below). When a rule finds the same pattern for several teams (e.g. quiet
at the same time), there is one more fact about all of them, next to the single ones. A fact about all teams together
is marked `all teams`.

With `--categories`: a table with one row per team and the number of actions in each category.

The last two lines say who wrote the sentences (`Wording:`) and give the full path of the saved **debrief report**;
the report itself is not printed. It is a Markdown file with the sections Opening, Middle game, Final stretch,
Similar teams and outliers, and Questions for the debrief. The headings of the first three also give their days; a
period that reaches into another section is in the one with most of its days. Each section has a few facts, at most one
per team, or two if one of them is about several teams. They
are picked in two rounds: first one fact for each team, so that as many teams as possible are mentioned, then the
most important of the rest. A fact about a group of teams is used instead of the facts of its teams, never together with
them; the same period of a team is not mentioned twice either. It gives only their common numbers (e.g. the days when none of them made a decision). They are first written with the templates in `config/rules.yaml`. A section without facts gets one neutral sentence. The
comparison section names teams that used a much larger share of their decisions on one category than the others, and
may give the most used category of the whole session.

At the end are four **questions for the debrief**. At most three are about a fact in the report (the `question` of
its rule in `config/rules.yaml`; at most one per rule and per team), the rest are general questions from
`config/config.yaml`.

If a local LLM is set in `.env`, it then rewrites these sentences and the questions about facts; general questions
stay as they are. `llm.send_by` in `config/config.yaml` sets how much it gets at once: `line`, `section` or `report`.
- Every line is checked on its own: it must pass the check below, and keep every number and label of its template
  sentence, and the words without which it would be false or lose its point (`required_phrases` in `config/rules.yaml`,
  e.g. "at least" or "or more").
- A line that does not pass is asked for again (at most `llm.attempts` times). After that its template sentence is
  kept: warning `[llm_text_rejected]`.
- If the LLM gives no usable answer at all, the remaining template sentences are kept: warning `[llm_unavailable]`.

The `Wording:` line says how many sentences the LLM wrote. For one run without the LLM:
```bash
LLM_BASE_URL= LLM_MODEL= LLM_API_KEY= .venv/bin/python main.py
```

The text is checked before it is saved: every section and question is there, each sentence names the team(s) its
fact is about and no other team, every number is in the evidence of that fact, and none of the `banned_phrases` in
`config/config.yaml` (causes, praise, criticism) is used. A problem is listed as an error at the top, such as
`[report_number]`; the report is still saved, but should not be used until the template or question in `config/` is
fixed. The check cannot see everything (e.g. two numbers swapped), so read the report before using it.

The report is saved in `output/` (`output_dir` in `config/config.yaml`, or `--output`), as
`<export name>_<date>_<time>.md`. Next to it, a `.json` file with the same name says how it was made: program version, time,
export file, fingerprints (hashes) of the export and of the config files, the model (`template`: no LLM
sentence was used), the prompt version and the seed. Earlier reports are never overwritten. `output/` is not in git, because reports contain real team names
(the `.json` too).

The `.json` also lists where each line of the report comes from (`lines`, in report order): its section, rule, teams,
the numbers behind it (`evidence`; for a group also those of each team, in `members`), the template sentence, the final
text and who wrote it (`written_by`: `llm`, `template`, or `config` for a general question). `rejected` has the LLM's
texts that were not accepted for that line, and why.

With `--actions` (`-a`), each team gets a header (number of actions, first and last action day, last day
reached, end reason), followed by its actions sorted by purchase day, each with its category and readable name:
```
Errors: 0
Warnings: 0
Info: 3 (run with --info to list them)

Maple (30 actions, first: day 1, last: day 340, reached day 364 of 364, end_reason: completed)
  day   1  Dashboard unlocks   4-AIM Trends
  day   4  Dashboard unlocks   HR Charts
  ...
```

## Configuration
- `config/config.yaml`: tunable settings: the default export path, the output folder, the phase boundaries (as fractions
  of the game length), which quiet periods `--features` shows, and the report's title, number of facts per
  section (separately for each) and per topic, sentence for empty sections and general questions, the phrases the
  report may not use, and how the LLM is asked (how much at once, temperature, seed, attempts, thinking, length and time limits).
- `config/schema_map.yaml`: where each field is found in the export (session metadata, team name,
  game length, last day reached, end reason, actions).
- `config/actions.yaml`: the category and readable name of each action type, and what a team did in a sentence
  (`done`, e.g. "hired nurses"). An action type that is
  not listed there is reported as a warning and counted under "Other". A category can be marked
  `counts_as_decision: false` to leave it out of the timing features and of the comparison of the teams' categories.
- `config/rules.yaml`: the fact rules: what each looks for (its kind and settings), where its facts go in
  the report, their importance and a plain sentence template. The optional `group` part of a rule sets when several teams
  get one common fact (e.g. `min_overlap` and `min_common_days` for quiet periods). The kinds and their evidence are listed at
  the top of the file. A template may only use placeholders its kind provides; this is checked at startup.
  Actions that do not count as a decision (e.g. dashboard unlocks) never break a quiet period; a rule with a
  `template_with_non_decisions` mentions them when they fall on the fact's days, a rule without one does not.

All four files are checked at startup: a misspelled, missing or repeated key stops the program with a short error message.
