"""Groups: the same rule found the same pattern for several teams, so one fact can be about all of them.

A rule in config/rules.yaml may have a `group` part, with its own settings and sentence. Each class below
decides which findings of a rule belong together and works out their common numbers. Which class a rule uses
follows from its kind. A finding is in at most one group; a group never has the same team twice.
"""

from collections.abc import Callable
from fractions import Fraction
from statistics import median
from typing import ClassVar

from pydantic import Field

from apollo_debrief.config_models import ActionCatalog
from apollo_debrief.models import PhaseName, SessionFeatures
from apollo_debrief.phases import PHASE_NAMES, phase_of
from apollo_debrief.rounding import round_half_up
from apollo_debrief.rules.base import Finding, GroupBase
from apollo_debrief.rules.shares import category_shares


def common_days(findings: list[Finding]) -> tuple[int, int]:
    """The first and last day that all of the findings' days have in common."""
    return max(f.days[0] for f in findings), min(f.days[1] for f in findings)


def _length(days: tuple[int, int]) -> int:
    return days[1] - days[0] + 1


def _teams(findings: list[Finding]) -> tuple[str, ...]:
    return tuple(team for f in findings for team in f.teams)


def _take_groups(findings: list[Finding], candidates: Callable[[list[Finding]], list[list[Finding]]],
                 rank: Callable[[list[Finding]], tuple]) -> list[list[Finding]]:
    """The highest-ranked candidate group, then the best one of the findings that are left, and so on."""
    left, groups = list(findings), []
    while found := candidates(left):
        best = max(found, key=rank)
        groups.append(best)
        left = [f for f in left if not any(f is member for member in best)]
    return groups


class OverlapGroup(GroupBase):
    """Findings whose days overlap: all of them share at least `min_common_days` days, and these common days
    are at least `min_overlap` of each finding's own days (so a very long period is not grouped with short ones).

    The group with the most teams is taken first, then the one with the most common days, then the earliest.
    """
    min_overlap: float = Field(gt=0, le=1)
    min_common_days: int = Field(ge=1)

    def _overlapping(self, findings: list[Finding]) -> list[list[Finding]]:
        # Every group's common days start on some finding's first day and end on some finding's last day.
        groups = []
        for first in sorted({f.days[0] for f in findings}):
            for last in sorted({f.days[1] for f in findings}):
                length = _length((first, last))
                if length < self.min_common_days:
                    continue
                members = [f for f in findings if f.days[0] <= first and f.days[1] >= last
                           and length >= self.min_overlap * _length(f.days)]
                if len(members) >= self.min_teams:
                    groups.append(members)
        return groups

    def _groups(self, findings: list[Finding]) -> list[list[Finding]]:
        def rank(members: list[Finding]) -> tuple:
            days = common_days(members)
            return len(members), _length(days), -days[0]
        return _take_groups(findings, self._overlapping, rank)


class QuietGroup(OverlapGroup):
    """Teams that were quiet at the same time. The fact is about their common days, when none of them decided."""
    EVIDENCE_KEYS = frozenset({"first_common_day", "last_common_day", "common_days"})

    def find(self, findings: list[Finding], features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        groups = []
        for members in self._groups(findings):
            first, last = days = common_days(members)
            groups.append(Finding(
                teams=_teams(members),
                evidence={"first_common_day": first, "last_common_day": last, "common_days": _length(days)},
                magnitude=_length(days), days=days, members=tuple(members)))
        return groups


class BusyGroup(OverlapGroup):
    """Teams that were busy at the same time.

    The fact's days run from the first to the last day of all the busy periods together: each team made at
    least `min_decisions_each` decisions between them (its own busy period is inside).
    """
    EVIDENCE_KEYS = frozenset({"first_busy_day", "last_busy_day", "min_decisions_each"})

    def find(self, findings: list[Finding], features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        groups = []
        for members in self._groups(findings):
            days = min(f.days[0] for f in members), max(f.days[1] for f in members)
            least = min(f.evidence["decisions_in_period"] for f in members)
            groups.append(Finding(
                teams=_teams(members),
                evidence={"first_busy_day": days[0], "last_busy_day": days[1], "min_decisions_each": least},
                magnitude=least, days=days, members=tuple(members)))
        return groups


class FirstDecisionGroup(GroupBase):
    """Teams whose first decisions came at most `max_days_apart` days apart (the earliest and the latest).

    The group with the most teams is taken first, then the one closest together, then the earliest.
    """
    max_days_apart: int = Field(ge=0)
    template_same_day: str = Field(min_length=1)  # used instead of template if they all started on the same day

    EVIDENCE_KEYS = frozenset({"earliest_first_day", "latest_first_day"})
    TEXTS = ("template", "template_same_day", "question")

    def template_for(self, evidence: dict[str, int]) -> str:
        same = evidence["earliest_first_day"] == evidence["latest_first_day"]
        return self.template_same_day if same else self.template

    def find(self, findings: list[Finding], features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        def day(finding: Finding) -> int:
            return finding.evidence["first_decision_day"]

        def candidates(left: list[Finding]) -> list[list[Finding]]:
            windows = [[f for f in left if first <= day(f) <= first + self.max_days_apart]
                       for first in sorted({day(f) for f in left})]
            return [w for w in windows if len(w) >= self.min_teams]

        def rank(members: list[Finding]) -> tuple:
            days = [day(f) for f in members]
            return len(members), min(days) - max(days), -min(days)

        groups = []
        for members in _take_groups(findings, candidates, rank):
            earliest, latest = min(map(day, members)), max(map(day, members))
            groups.append(Finding(
                teams=_teams(members), evidence={"earliest_first_day": earliest, "latest_first_day": latest},
                magnitude=earliest, days=(1, earliest - 1), members=tuple(members)))
        return groups


class SameGroup(GroupBase):
    """Every team the rule found, for patterns without days or numbers (no decisions at all)."""
    EVIDENCE_KEYS = frozenset()

    def find(self, findings: list[Finding], features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        if len(findings) < self.min_teams:
            return []
        return [Finding(teams=_teams(findings), evidence={}, magnitude=0, members=tuple(findings))]


class SteadyGroup(GroupBase):
    """Every team that decided throughout the game. The number is the longest quiet period of any of them."""
    EVIDENCE_KEYS = frozenset({"longest_quiet_days"})

    def find(self, findings: list[Finding], features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        if len(findings) < self.min_teams:
            return []
        longest = max(f.evidence["longest_quiet_days"] for f in findings)
        return [Finding(teams=_teams(findings), evidence={"longest_quiet_days": longest}, magnitude=-longest,
                        members=tuple(findings))]


class CategoryGroup(GroupBase):
    """Teams that stood out in the same category.

    `others_share` is worked out again, as the median of the teams outside the group. With fewer than
    MIN_OTHERS of them there is nothing typical to compare with, so the teams are not grouped.
    """
    EVIDENCE_KEYS = frozenset({"min_share", "others_share"})
    PARAM_KEYS = frozenset({"category"})
    MIN_OTHERS: ClassVar[int] = 2

    def find(self, findings: list[Finding], features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        by_category: dict[str, list[Finding]] = {}
        for finding in findings:
            by_category.setdefault(finding.category, []).append(finding)

        groups = []
        for category, members in by_category.items():
            teams = _teams(members)
            shares = category_shares(features, category)
            others = [share for team, share in shares.items() if team not in teams]
            if len(members) < self.min_teams or len(others) < self.MIN_OTHERS:
                continue
            least: Fraction = min(shares[team] for team in teams)
            groups.append(Finding(
                teams=teams,
                # rounded down: "at least 33%" must also be true for 33.4%, and "at least 34%" is not for 33.6%
                evidence={"min_share": int(least), "others_share": round_half_up(median(others))},
                magnitude=min(f.magnitude for f in members),
                params={"category": catalog.category_label(category)}, category=category, members=tuple(members)))
        return groups


class RepeatedActionGroup(GroupBase):
    """Teams that repeated the same action in the same phase.

    The sentence names the phase, not days: the teams may have done it at different times within the phase, and
    days from the first to the last time any of them chose it read as if every team had done it all along.
    """
    EVIDENCE_KEYS = frozenset({"min_times_each"})
    PARAM_KEYS = frozenset({"action_done", "phase"})

    def find(self, findings: list[Finding], features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        # a finding's days are all in one phase
        same: dict[tuple[PhaseName, str], list[Finding]] = {}
        for finding in findings:
            same.setdefault((phase_of(finding.days[0], features.phases), finding.action_type), []).append(finding)

        groups = []
        for (phase, action_type), members in same.items():
            if len(members) < self.min_teams:
                continue
            days = min(f.days[0] for f in members), max(f.days[1] for f in members)
            least = min(f.evidence["times"] for f in members)
            groups.append(Finding(
                teams=_teams(members),
                evidence={"min_times_each": least}, magnitude=least, days=days,
                params={**members[0].params, "phase": PHASE_NAMES[phase]}, action_type=action_type,
                members=tuple(members)))
        return groups


class PhaseFocusGroup(GroupBase):
    """Teams that used most of their decisions in the same phase on the same category.

    Without numbers: "most" is true for every member, because the rule's min_share is above 50%.
    """
    EVIDENCE_KEYS = frozenset()
    PARAM_KEYS = frozenset({"category", "phase"})

    def find(self, findings: list[Finding], features: SessionFeatures, catalog: ActionCatalog) -> list[Finding]:
        # a finding's days are those of its phase
        same: dict[tuple[tuple[int, int], str], list[Finding]] = {}
        for finding in findings:
            same.setdefault((finding.days, finding.category), []).append(finding)
        return [Finding(teams=_teams(members), evidence={}, magnitude=min(f.magnitude for f in members), days=days,
                        params=members[0].params, category=category, members=tuple(members))
                for (days, category), members in same.items() if len(members) >= self.min_teams]
