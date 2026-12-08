"""Turn pipeline results into the text the program prints."""

from collections import Counter

from apollo_debrief.config_models import ActionCatalog
from apollo_debrief.models import DataWarning, GapKind, LoadedSession, PhaseName, SessionFeatures, Team

UNKNOWN = "unknown"


def _or_unknown(value) -> str:
    return UNKNOWN if value is None else str(value)


def render_warnings(warnings: list[DataWarning], show_all: bool) -> str:
    """First line: the number of warnings. With show_all, one line per warning below it."""
    hint = " (run with --warnings to list them)" if warnings and not show_all else ""
    lines = [f"Warnings found: {len(warnings)}{hint}"]
    if show_all:
        lines += [f"  WARNING [{w.code}] {w}" for w in warnings]
    return "\n".join(lines)


def render_session(session: LoadedSession) -> str:
    """Session metadata block: code, status, export time, player counts and game length."""
    info = session.info
    players = f"{len(session.teams)} read"
    if info.total_players is not None or info.active_players is not None:
        players += f" (export: {_or_unknown(info.total_players)} players, {_or_unknown(info.active_players)} active)"
    length = f"{session.simulation_days} days" if session.simulation_days is not None else UNKNOWN
    return "\n".join([
        f"Session:     {_or_unknown(info.session_code)}",
        f"Status:      {_or_unknown(info.session_status)}",
        f"Exported at: {_or_unknown(info.export_timestamp)}",
        f"Teams:       {players}",
        f"Game length: {length}",
    ])


def render_team(team: Team, catalog: ActionCatalog) -> str:
    """Team header line, then one line per action (by purchase day) with its category and label."""
    actions = team.actions
    span = f", first: day {actions[0].purchase_day}, last: day {actions[-1].purchase_day}" if actions else ""
    reached = f", reached day {_or_unknown(team.current_day)} of {_or_unknown(team.simulation_days)}"
    lines = [f"{team.name} ({len(actions)} actions{span}{reached}, end_reason: {team.end_reason})"]
    width = max((len(catalog.category_label(a.category)) for a in actions), default=0)
    lines += [f"  day {a.purchase_day:>3}  {catalog.category_label(a.category):<{width}}  {a.label}"
              for a in actions]
    return "\n".join(lines)


def render_categories(teams: list[Team], catalog: ActionCatalog) -> str:
    """A table: one row per team, one column per action category, cells = number of actions."""
    used = Counter(a.category for t in teams for a in t.actions)
    # Categories in catalog order; empty columns are left out, except catalog categories (shown as 0).
    columns = [c for c in catalog.category_order() if c in catalog.categories or used[c]]
    headers = [catalog.category_label(c) for c in columns]

    name_width = max([len("Team"), *(len(t.name) for t in teams)])
    widths = [max(len(h), 3) for h in headers]
    header = ["Team".ljust(name_width), *(h.rjust(w) for h, w in zip(headers, widths)), "Total"]
    lines = ["Actions per category", "  ".join(header)]
    for t in teams:
        counts = Counter(a.category for a in t.actions)
        cells = [str(counts[c]).rjust(w) for c, w in zip(columns, widths)]
        lines.append("  ".join([t.name.ljust(name_width), *cells, str(len(t.actions)).rjust(5)]))
    return "\n".join(lines)


PHASE_LABELS = {PhaseName.OPENING: "opening", PhaseName.MIDDLE: "middle game", PhaseName.FINAL: "final stretch"}
GAP_LABELS = {GapKind.BEFORE_FIRST: "before the first action", GapKind.BETWEEN: "between actions",
              GapKind.AFTER_LAST: "after the last action"}


def render_features(features: SessionFeatures, catalog: ActionCatalog) -> str:
    """Phase boundaries, then a short block per team with the computed features."""
    if features.phases:
        ranges = ", ".join(f"{PHASE_LABELS[p.name]} days {p.first_day}-{p.last_day}" for p in features.phases)
        lines = [f"Phases ({features.simulation_days}-day game): {ranges}"]
    else:
        lines = ["Phases: game length unknown"]
    for t in features.teams:
        lines.append("")
        span = (f", days {t.first_action_day}-{t.last_action_day}"
                if t.first_action_day is not None else "")
        lines.append(f"{t.team}: {t.total_actions} actions on {t.active_days} days{span}"
                     f" (last day reached: {_or_unknown(t.last_day_reached)})")
        if t.phase_counts:
            lines.append("  per phase:     " + ", ".join(f"{PHASE_LABELS[p]} {n}" for p, n in t.phase_counts.items()))
        mix = ", ".join(f"{catalog.category_label(c)} {n}" for c, n in t.category_counts.items() if n)
        lines.append(f"  per category:  {mix or '-'}")
        gaps = "; ".join(f"days {g.start_day}-{g.end_day} ({g.length} days, {GAP_LABELS[g.kind]})"
                         for g in t.longest_gaps)
        lines.append(f"  quiet periods: {gaps or '-'}")
        busiest = f"day {t.busiest_day.day} ({t.busiest_day.count} actions)" if t.busiest_day else "-"
        lines.append(f"  busiest day:   {busiest}")
        lines.append(f"  pending at end: {t.pending_at_end}")
    return "\n".join(lines)
