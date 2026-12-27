"""Pick the facts that go into the report."""

from apollo_debrief.models import Fact, Section


def select_facts(facts: list[Fact], max_per_section: int) -> dict[Section, list[Fact]]:
    """At most max_per_section facts for each section, at most one per team; every section is present.

    Two rounds: first one fact for each team, so that as many teams as possible are in the report, then the
    most important remaining facts. Facts must come in the order of SessionFacts (most important first), and
    keep it. A fact about several teams is left out if any of them already has a fact in that section.
    """
    selected: dict[Section, list[Fact]] = {section: [] for section in Section}

    def add_if_free(fact: Fact) -> bool:
        chosen = selected[fact.section]
        if len(chosen) >= max_per_section or any(not set(f.teams).isdisjoint(fact.teams) for f in chosen):
            return False
        chosen.append(fact)
        return True

    covered: set[str] = set()
    for team, candidates in _by_team_fewest_sections_first(facts):
        if team in covered:  # by a fact about several teams
            continue
        for fact in candidates:
            if add_if_free(fact):
                covered.update(fact.teams)
                break

    for fact in facts:
        add_if_free(fact)
    return {section: sorted(chosen, key=facts.index) for section, chosen in selected.items()}


def _by_team_fewest_sections_first(facts: list[Fact]) -> list[tuple[str, list[Fact]]]:
    """Each team with its facts, most important first (ties: in the given order).

    Teams that fit into the fewest sections come first, because they have the fewest other places if a section
    is full. Ties: the team with the most important fact, then the team that comes first in the facts.
    """
    by_team: dict[str, list[Fact]] = {}
    for fact in sorted(facts, key=lambda f: -f.importance):
        for team in fact.teams:
            by_team.setdefault(team, []).append(fact)
    return sorted(by_team.items(), key=lambda item: len({f.section for f in item[1]}))
