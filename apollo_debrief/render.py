"""Turn pipeline results into the text the program prints."""

from collections import Counter

from apollo_debrief.config_models import ActionCatalog, GapsConfig
from apollo_debrief.issues import DataIssue, Severity, of_severity
from apollo_debrief.models import (
    GapKind, LoadedSession, PhaseName, RephrasedReport, SessionFacts, SessionFeatures, Team,
)
from apollo_debrief.terminal import RED, RESET

UNKNOWN = "unknown"


def _or_unknown(value) -> str:
    return UNKNOWN if value is None else str(value)


def plural(n: int, word: str) -> str:
    """'1 decision', '2 decisions'."""
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


# ANSI colour codes. Colours are only used when the caller asks for them (see terminal.use_color).
COLORS = {
    Severity.ERROR: RED,
    Severity.WARNING: "\033[38;5;208m",  # orange (256-colour palette)
    Severity.INFO: "\033[32m",  # green
}


def paint(text: str, severity: Severity, color: bool) -> str:
    return f"{COLORS[severity]}{text}{RESET}" if color else text


def render_issue(issue: DataIssue, color: bool) -> str:
    """One issue on one line (multi-line messages are indented)."""
    message = str(issue).replace("\n", "\n    ")
    return paint(f"{issue.severity.upper()} [{issue.code}] {message}", issue.severity, color)


def render_issues(issues: list[DataIssue], show_warnings: bool, show_info: bool, color: bool) -> str:
    """Errors: always listed. Warnings and info: a count, listed only when asked for."""
    lines = []
    errors = of_severity(issues, Severity.ERROR)
    lines.append(paint(f"Errors: {len(errors)}", Severity.ERROR, color and bool(errors)))
    lines += ["  " + render_issue(i, color) for i in errors]

    for severity, title, flag, show in ((Severity.WARNING, "Warnings", "--warnings", show_warnings),
                                        (Severity.INFO, "Info", "--info", show_info)):
        found = of_severity(issues, severity)
        hint = f" (run with {flag} to list them)" if found and not show else ""
        lines.append(paint(f"{title}: {len(found)}{hint}", severity, color and bool(found)))
        if show:
            lines += ["  " + render_issue(i, color) for i in found]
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
    lines = [f"{team.name} ({len(actions)} actions{span}{reached}, end_reason: {_or_unknown(team.end_reason)})"]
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


def render_features(features: SessionFeatures, catalog: ActionCatalog, gaps_cfg: GapsConfig) -> str:
    """Phase boundaries, then a short block per team with the computed features.

    Quiet periods: only those at least gaps_cfg.min_length_days long, at most gaps_cfg.top_n per team.
    """
    if features.phases:
        ranges = ", ".join(f"{PHASE_LABELS[p.name]} days {p.first_day}-{p.last_day}" for p in features.phases)
        lines = [f"Phases ({features.simulation_days}-day game): {ranges}"]
    else:
        lines = ["Phases: game length unknown"]
    for t in features.teams:
        lines.append("")
        span = (f", days {t.first_action_day}-{t.last_action_day}"
                if t.first_action_day is not None else "")
        lines.append(f"{t.team}: {t.total_actions} actions, {t.decisions} decisions on {t.active_days} days{span}"
                     f" (last day reached: {_or_unknown(t.last_day_reached)})")
        if t.phase_counts:
            lengths = {p.name: p.last_day - p.first_day + 1 for p in features.phases}
            lines.append("  per phase:     " + ", ".join(
                f"{PHASE_LABELS[p]} {n}" + ("" if p in t.complete_phases
                                            else f" (played {t.phase_days_played[p]} of {lengths[p]} days)")
                for p, n in t.phase_counts.items()))
        mix = ", ".join(f"{catalog.category_label(c)} {n}" for c, n in t.category_counts.items() if n)
        lines.append(f"  per category:  {mix or '-'}")
        gaps = "; ".join(f"days {g.first_quiet_day}-{g.last_quiet_day} ({g.length} days, {GAP_LABELS[g.kind]})"
                         for g in [g for g in t.gaps if g.length >= gaps_cfg.min_length_days][:gaps_cfg.top_n])
        lines.append(f"  quiet periods: {gaps or '-'}")
        busiest = f"day {t.busiest_day.day} ({plural(t.busiest_day.count, 'decision')})" if t.busiest_day else "-"
        lines.append(f"  busiest day:   {busiest}")
        lines.append(f"  pending at end: {_or_unknown(t.pending_at_end)}")
    return "\n".join(lines)


def render_facts(facts: SessionFacts) -> str:
    """Every fact the rules found, in report order, with its evidence (no sentences yet)."""
    lines = [f"Facts: {len(facts.facts)}"]
    for f in facts.facts:
        evidence = ", ".join(f"{k} {v}" for k, v in f.evidence.items()) or "-"
        phases = ", ".join(PHASE_LABELS[p] for p in f.phases) or "-"
        lines.append(f"  [{f.section}] {f.rule_id} (importance {f.importance}): {', '.join(f.teams) or 'all teams'}")
        lines.append(f"      evidence: {evidence}; phases: {phases}")
        lines += [f"      {k}: {v}" for k, v in f.params.items()]
    return "\n".join(lines)


def render_wording(rephrased: RephrasedReport | None, model: str | None) -> str:
    """Who wrote the sentences of the report. Both None: no LLM was used."""
    if rephrased is None:
        return "Wording: template sentences (no LLM is set in .env)"
    others = ", the others are template sentences" if rephrased.accepted < rephrased.total else ""
    return f"Wording: {rephrased.accepted} of {rephrased.total} sentences by the LLM ({model}){others}"
