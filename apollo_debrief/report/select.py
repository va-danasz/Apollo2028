"""Pick the facts that go into the report."""

from apollo_debrief.models import Fact, Section


def select_facts(facts: list[Fact], max_per_section: dict[Section, int],
                 max_per_topic: dict[str, int] | None = None) -> dict[Section, list[Fact]]:
    """At most max_per_section facts for each section; every section is present in the result.

    First one fact for each team, so that as many teams as possible are in the report, then the most important
    remaining facts. Facts must come in the order of SessionFacts (most important first), and keep it, but in
    each section the facts about all teams come first, as an introduction.

    max_per_topic: at most this many facts with a topic in each section. These places are kept for the topic's
    most important facts, so that a less important one does not take them only because its team is covered first.
    Only a team that would not be in the report at all may go over the limit, if its section still has a free place.

    A team is in at most one fact of a section, or in two if at least one of them is about several teams
    (see _has_room_for). The same thing is never said twice, not even in different sections (see _say_the_same).
    A fact about all teams names none, so it covers no team and leaves every team free.
    """
    limits = max_per_topic or {}
    selected: dict[Section, list[Fact]] = {section: [] for section in Section}

    def topic_is_full(fact: Fact) -> bool:
        return fact.topic in limits and sum(f.topic == fact.topic for f in selected[fact.section]) >= limits[fact.topic]

    def is_among_the_first_of_its_topic(fact: Fact) -> bool:
        if fact.topic not in limits:
            return True
        same = [f for f in facts if (f.section, f.topic) == (fact.section, fact.topic)]
        return fact in same[:limits[fact.topic]]

    def add_if_free(fact: Fact) -> bool:
        chosen = selected[fact.section]
        if fact in chosen or len(chosen) >= max_per_section[fact.section]:
            return False
        if not all(_has_room_for(team, fact, chosen) for team in fact.teams):
            return False
        if any(_say_the_same(f, fact) for others in selected.values() for f in others):
            return False
        chosen.append(fact)
        return True

    covered: set[str] = set()
    for over_limit in (False, True):
        for team, candidates in _by_team_fewest_sections_first(facts):
            if team in covered:  # maybe by a fact about several teams
                continue
            for fact in candidates:
                if (over_limit or is_among_the_first_of_its_topic(fact)) and add_if_free(fact):
                    covered.update(fact.teams)
                    break

    for fact in facts:
        if not topic_is_full(fact):
            add_if_free(fact)
    return {section: sorted(chosen, key=lambda f: (not f.all_teams, facts.index(f)))
            for section, chosen in selected.items()}


def _has_room_for(team: str, fact: Fact, chosen: list[Fact]) -> bool:
    """Whether the team can be in this fact too, next to the facts chosen for the section."""
    others = [f for f in chosen if team in f.teams]
    return not others or (len(others) == 1 and (len(fact.teams) > 1 or len(others[0].teams) > 1))


def _say_the_same(a: Fact, b: Fact) -> bool:
    """A group and one of its members, or two facts (or their members) about the same days of the same team.

    Two rules can find the same period, e.g. a long quiet period that is also the longest of the session.
    """
    return a in b.members or b in a.members or not _periods(a).isdisjoint(_periods(b))


def _periods(fact: Fact) -> set[tuple]:
    return {(f.teams, f.days) for f in fact.members or (fact,) if f.days is not None}


def _by_team_fewest_sections_first(facts: list[Fact]) -> list[tuple[str, list[Fact]]]:
    """Each team with its facts, most important first (ties: groups first, then the given order).

    Teams that fit into the fewest sections come first, because they have the fewest other places if a section
    is full. Ties: the team with the most important fact, then the team that comes first in the facts.
    """
    by_team: dict[str, list[Fact]] = {}
    for fact in sorted(facts, key=lambda f: (-f.importance, not f.members)):
        for team in fact.teams:
            by_team.setdefault(team, []).append(fact)
    return sorted(by_team.items(), key=lambda item: len({f.section for f in item[1]}))
