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
.venv/bin/python main.py --warnings            # also list every data warning (short: -w)
.venv/bin/python main.py --session             # also show the session metadata (short: -s)
.venv/bin/python main.py --categories          # also show actions per category for each team (short: -c)
.venv/bin/python main.py --features            # also show the computed features of each team (short: -f)
```
Flags can be combined, e.g. `main.py -w -s -c -f`.

## Tests
```bash
.venv/bin/python -m pytest
```

## Output (current stage)
The first line shows how many data warnings were found (e.g. a missing `activation_day`).
Run with `--warnings` to list them, one per line, with a short code such as `[missing_activation_day]`.

With `--session`: session code, status, export time, number of teams (and the player counts
written in the export) and the game length in days.

With `--features`: the phase boundaries (opening / middle game / final stretch, in days), then for
each team: actions per phase and per category, the longest quiet periods, the busiest day and the
number of actions still pending at the end. All days are purchase days.

With `--categories`: a table with one row per team and the number of actions in each category.

Then, for each team: name, number of actions, first and last action day, the last day reached
out of the game length, and end reason, followed by the team's actions sorted by purchase day,
each with its category and readable name:
```
Warnings found: 3 (run with --warnings to list them)

Owala (36 actions, first: day 2, last: day 335, reached day 364 of 364, end_reason: completed)
  day   2  Dashboard unlocks   4-AIM Trends
  day   3  Dashboard unlocks   HR Charts
  ...
```

## Configuration
- `config/config.yaml`: tunable settings: the default export path, the phase boundaries (as fractions
  of the game length) and what counts as a quiet period.
- `config/schema_map.yaml`: where each field is found in the export (session metadata, team name,
  game length, last day reached, end reason, actions).
- `config/actions.yaml`: the category and readable name of each action type. An action type that is
  not listed there is reported as a warning and counted under "Other".

All three files are checked at startup: a misspelled or missing key stops the program with a short error message.
