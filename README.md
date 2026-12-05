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
```

## Output (current stage)
The first line shows how many data warnings were found (e.g. a missing `activation_day`).
Run with `--warnings` to list them, one per line, with a short code such as `[missing_activation_day]`.

Then, for each team: name, number of actions, first and last action day, and end reason,
followed by the team's actions sorted by purchase day:
```
Warnings found: 3 (run with --warnings to list them)

Owala (36 actions, first: day 2, last: day 335, end_reason: completed)
  day   2  unlock_aim_line_chart
  day   3  unlock_hr_charts
  ...
```

## Configuration
- `config/config.yaml`: tunable settings (e.g. the default export path).
- `config/schema_map.yaml`: where each field is found in the export (team name, end reason, actions).

Both files are checked at startup: a misspelled or missing key stops the program with a short error message.
