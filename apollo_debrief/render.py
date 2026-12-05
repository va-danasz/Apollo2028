"""Turn pipeline results into the text the program prints."""

from apollo_debrief.models import DataWarning, Team


def render_warnings(warnings: list[DataWarning], show_all: bool) -> str:
    """First line: the number of warnings. With show_all, one line per warning below it."""
    hint = " (run with --warnings to list them)" if warnings and not show_all else ""
    lines = [f"Warnings found: {len(warnings)}{hint}"]
    if show_all:
        lines += [f"  WARNING [{w.code}] {w}" for w in warnings]
    return "\n".join(lines)


def render_team(team: Team) -> str:
    """Team header line, then one line per action (by purchase day)."""
    actions = team.actions
    span = f", first: day {actions[0].purchase_day}, last: day {actions[-1].purchase_day}" if actions else ""
    lines = [f"{team.name} ({len(actions)} actions{span}, end_reason: {team.end_reason})"]
    lines += [f"  day {a.purchase_day:>3}  {a.action_type}" for a in actions]
    return "\n".join(lines)
