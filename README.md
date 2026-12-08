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
```
Flags can be combined, e.g. `main.py -w -s -c -f`.

## Tests
```bash
.venv/bin/python -m pytest
```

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

With `--categories`: a table with one row per team and the number of actions in each category.

Then one short line per team: name, number of actions and the last day reached out of the game
length, e.g. `NOVA HEALTH (34 actions, reached day 364 of 364)`.

With `--actions` (`-a`), each team gets a longer header (also the first and last action day and the
end reason), followed by its actions sorted by purchase day, each with its category and readable name:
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
- `config/config.yaml`: tunable settings: the default export path, the phase boundaries (as fractions
  of the game length) and what counts as a quiet period.
- `config/schema_map.yaml`: where each field is found in the export (session metadata, team name,
  game length, last day reached, end reason, actions).
- `config/actions.yaml`: the category and readable name of each action type. An action type that is
  not listed there is reported as a warning and counted under "Other". A category can be marked
  `counts_as_decision: false` to leave it out of the timing features.

All three files are checked at startup: a misspelled or missing key stops the program with a short error message.
