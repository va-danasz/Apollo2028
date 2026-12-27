"""Rules step: evaluate the rules of config/rules.yaml on the features, producing facts with evidence.

The rules decide WHAT may be said. Wording comes later, from each rule's template.
"""

from apollo_debrief.config_models import ActionCatalog
from apollo_debrief.english_text import join_list
from apollo_debrief.issues import DataIssue, IssueCode
from apollo_debrief.models import Fact, Phase, PhaseName, Section, SessionFacts, SessionFeatures, TeamFeatures
from apollo_debrief.phases import phase_of
from apollo_debrief.rules.base import BY_DAYS, NON_DECISION_COUNT, Finding, SpanPolicy
from apollo_debrief.rules.kinds import RulesConfig

SECTION_OF_PHASE = {PhaseName.OPENING: Section.OPENING, PhaseName.MIDDLE: Section.MIDDLE,
                    PhaseName.FINAL: Section.FINAL}
SECTION_ORDER = list(Section)


def days_per_phase(days: tuple[int, int], phases: list[Phase]) -> dict[PhaseName, int]:
    """How many of the days first..last (both included) fall into each phase, in game order."""
    first, last = days
    return {p.name: max(0, min(last, p.last_day) - max(first, p.first_day) + 1) for p in phases}


def phases_of(days: tuple[int, int], phases: list[Phase]) -> tuple[PhaseName, ...]:
    """Every phase the days touch, in game order. Days outside the game count to the nearest phase."""
    touched = tuple(name for name, n in days_per_phase(days, phases).items() if n > 0)
    return touched or (phase_of(days[0], phases),)


def section_by_days(days: tuple[int, int], phases: list[Phase], policy: SpanPolicy) -> Section:
    if policy == SpanPolicy.START:
        return SECTION_OF_PHASE[phase_of(days[0], phases)]
    if policy == SpanPolicy.END:
        return SECTION_OF_PHASE[phase_of(days[1], phases)]
    counts = days_per_phase(days, phases)
    if not any(counts.values()):
        return SECTION_OF_PHASE[phase_of(days[0], phases)]
    best = max(counts.values())
    return SECTION_OF_PHASE[next(name for name, n in counts.items() if n == best)]  # tie: the earlier phase


def non_decisions_on(days: tuple[int, int], team: TeamFeatures,
                     catalog: ActionCatalog) -> tuple[int, dict[str, str]]:
    """Number of non-decision actions bought on days first..last, and their names (empty if none).

    Names and categories are listed once each, in order of their first purchase in that range.
    """
    first, last = days
    actions = [a for a in team.non_decisions if first <= a.purchase_day <= last]
    if not actions:
        return 0, {}
    labels = list(dict.fromkeys(a.label for a in actions))
    categories = list(dict.fromkeys(catalog.category_label(a.category) for a in actions))
    return len(actions), {"non_decision_labels": join_list(labels), "non_decision_categories": join_list(categories)}


def evaluate_rules(features: SessionFeatures, rules: RulesConfig, catalog: ActionCatalog) -> SessionFacts:
    """Every fact of every rule.

    A group (several teams with the same pattern) is a fact of its own, next to the facts it is made of;
    which of them the report uses is decided later (report/select.py).

    Order: section (report order), then importance (highest first), groups before single teams, magnitude
    (highest first), then rule id and team order. Facts that tie on all of these keep the order the rule
    found them in.
    """
    issues: list[DataIssue] = []
    facts: list[Fact] = []
    for rule_id, rule in rules.rules.items():
        if (rule.NEEDS_GAME_LENGTH or rule.section == BY_DAYS) and not features.phases:
            issues.append(DataIssue(code=IssueCode.RULE_SKIPPED,
                                    message=f"rule '{rule_id}' was not evaluated: the game length is unknown"))
            continue
        findings = rule.evaluate(features, catalog)
        if rule.group is not None:
            findings = findings + rule.group.find(findings, features, catalog)
        facts += [_fact(rule_id, rule, finding, features, catalog) for finding in findings]

    team_order = {t.team: i for i, t in enumerate(features.teams)}
    facts.sort(key=lambda f: (SECTION_ORDER.index(f.section), -f.importance, not f.members, -f.magnitude, f.rule_id,
                              [team_order[t] for t in f.teams]))
    return SessionFacts(facts=facts, issues=issues)


def _fact(rule_id: str, rule, finding: Finding, features: SessionFeatures, catalog: ActionCatalog) -> Fact:
    evidence, params = dict(finding.evidence), dict(finding.params)
    if rule.HAS_DAYS and not finding.members:  # a group's sentence does not mention such actions
        team = next(t for t in features.teams if t.team == finding.teams[0])
        evidence[NON_DECISION_COUNT], names = non_decisions_on(finding.days, team, catalog)
        params |= names
    has_days = finding.days is not None and features.phases
    if rule.section == BY_DAYS:
        section = section_by_days(finding.days, features.phases, rule.effective_span_policy)
    else:
        section = rule.section
    importance = rule.importance
    if finding.members and rule.group.importance is not None:
        importance = rule.group.importance
    return Fact(
        rule_id=rule_id,
        section=section,
        teams=finding.teams,
        all_teams=not finding.teams,
        days=finding.days,
        phases=phases_of(finding.days, features.phases) if has_days else (),
        importance=importance,
        magnitude=finding.magnitude,
        evidence=evidence,
        params=params,
        members=tuple(_fact(rule_id, rule, m, features, catalog) for m in finding.members),
    )
