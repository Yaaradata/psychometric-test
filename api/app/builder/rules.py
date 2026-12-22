"""Rules config for the pathway builder (tech spec 6.4-6.6, ADR-0004). Versioned: any change to a
value here is a new `version`, so a stored `pathway_result` can always be explained again."""

from __future__ import annotations

from dataclasses import dataclass

# Entrance exams treated as high-competition while the sheet's `high_competition` is not set
# (NULL). ADR-0013: kept in one place; the content team will fill Y/N so this can go.
HIGH_COMPETITION_FALLBACK: tuple[str, ...] = (
    "EX_NEET_UG",
    "EX_JEE_MAIN",
    "EX_CLAT_UG",
    "EX_UPSC_CSE",
    "EX_NDA",
    "EX_CAT",
)


@dataclass(frozen=True, slots=True)
class RulesConfig:
    version: str = "1.0"
    # Rank score = S[main] + 0.5 x S[second] - conflict_penalty x conflicts + strength adjustment.
    conflict_penalty: int = 10
    strong_adjustment: int = 5
    not_yet_adjustment: int = -5
    # Idea fit (6.4): strong = score >= strong_min and no concerns; low = score < low_below or
    # >= low_concerns concerns; else partial.
    strong_min: int = 67
    low_below: int = 40
    low_concerns: int = 3
    reality_check_no_min: int = 2
    # Years-of-study limits in tenths of a year (3 -> 30); missing = no limit.
    study_year_limits: tuple[tuple[str, int], ...] = (("3", 30), ("4_5", 50))
    earn_soon_long_route: int = 50  # earn soon "quickly" conflicts with routes of >= 5 years
    confident: int = 5  # the confidence-5 rule
    rank_shown: int = 8
    alt_short_steps: int = 4
    next_actions: int = 3
    talk_it_over: int = 3
    worry_lines: int = 2
    high_competition_fallback: tuple[str, ...] = HIGH_COMPETITION_FALLBACK

    def study_limit(self, study_years: str | None) -> int | None:
        return dict(self.study_year_limits).get(study_years or "")


DEFAULT_RULES = RulesConfig()
