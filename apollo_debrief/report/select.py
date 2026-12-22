"""Pick the facts that go into the report."""

from apollo_debrief.models import Fact, Section


def select_facts(facts: list[Fact], max_per_section: int) -> dict[Section, list[Fact]]:
    """The first max_per_section facts of each section, at most one per team; every section is present.

    Facts must come in the order of SessionFacts (most important first), and keep it. A fact about
    several teams is left out if any of them already has a fact in that section.
    """
    selected: dict[Section, list[Fact]] = {section: [] for section in Section}
    mentioned: dict[Section, set[str]] = {section: set() for section in Section}
    for fact in facts:
        chosen, teams = selected[fact.section], mentioned[fact.section]
        if len(chosen) < max_per_section and teams.isdisjoint(fact.teams):
            chosen.append(fact)
            teams.update(fact.teams)
    return selected
