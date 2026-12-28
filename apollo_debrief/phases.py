"""The phases of the game: their days, and which phase a day belongs to."""

from apollo_debrief.config_models import PhasesConfig
from apollo_debrief.models import Phase, PhaseName
from apollo_debrief.rounding import round_half_up


# As in a sentence: "5 of its 6 decisions in the final stretch".
PHASE_NAMES = {PhaseName.OPENING: "the opening", PhaseName.MIDDLE: "the middle game",
               PhaseName.FINAL: "the final stretch"}


def make_phases(length: int, cfg: PhasesConfig) -> list[Phase]:
    """Split days 1..length into opening, middle and final stretch (inclusive day ranges)."""
    opening_last = max(1, round_half_up(cfg.opening_until * length))
    final_first = max(opening_last + 1, round_half_up(cfg.final_from * length) + 1)
    return [
        Phase(name=PhaseName.OPENING, first_day=1, last_day=opening_last),
        Phase(name=PhaseName.MIDDLE, first_day=opening_last + 1, last_day=final_first - 1),
        Phase(name=PhaseName.FINAL, first_day=final_first, last_day=length),
    ]


def phase_of(day: int, phases: list[Phase]) -> PhaseName:
    """The phase of a day. Days before the opening count as opening, days after the end as final."""
    opening, _, final = phases
    if day <= opening.last_day:
        return PhaseName.OPENING
    if day >= final.first_day:
        return PhaseName.FINAL
    return PhaseName.MIDDLE
