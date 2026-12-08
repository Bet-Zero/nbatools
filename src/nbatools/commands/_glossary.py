"""Centralized glossary of fuzzy-term definitions and product-policy defaults.

This module is the single source of truth for how the parser interprets
fuzzy, subjective, and shorthand terms.  Downstream code should read from
these data structures rather than hardcoding values.

Each entry records:
  - ``expansion``: what the term resolves to at parse time
  - ``shipped``: whether the term is currently supported in the parser

Spec mirror: docs/architecture/parser/specification.md §18
"""

from __future__ import annotations

from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Time terms (spec §18.1)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FuzzyTimeTerm:
    """Definition of a fuzzy time word and its deterministic expansion."""

    expansion: str
    shipped: bool = True


# --- last_n expansions (resolve to ``extract_last_n`` returning an int) ---
FUZZY_LAST_N_TERMS: dict[str, int] = {
    "recently": 10,
    "lately": 10,
    # "last game" is a one-game window, not a date phrase — "wemby blocks
    # last game" must not silently return a full-season list.
    "last game": 1,
}

# --- date-range expansions (resolve to ``extract_date_range``) ---


@dataclass(frozen=True, slots=True)
class DateRangeTerm:
    """A fuzzy time phrase that maps to a rolling date window."""

    regex: str
    days_back: int | None = None
    same_day: bool = False
    yesterday: bool = False
    # From the first of the current month through today.
    month_to_date: bool = False
    shipped: bool = True


FUZZY_DATE_TERMS: list[DateRangeTerm] = [
    # `last night` / `yesterday` → yesterday's date
    DateRangeTerm(regex=r"\b(?:last\s+night|yesterday)\b", yesterday=True),
    # `today` / `tonight` → today's date
    DateRangeTerm(regex=r"\b(?:today|tonight)\b", same_day=True),
    # `this month` / `so far this month` → the 1st of this month through today
    DateRangeTerm(regex=r"\bthis\s+month\b", month_to_date=True),
    # `past month` / `last month` → rolling 30 days
    DateRangeTerm(regex=r"\b(?:past|last)\s+month\b", days_back=30),
    # `last couple weeks` / `past 2 weeks` / `past few weeks` → rolling 14 days
    DateRangeTerm(regex=r"\b(?:past|last)\s+(?:couple|couple\s+of|few|2)\s+weeks?\b", days_back=14),
    # `this week` / `this past week` / `past week` → rolling 7 days
    DateRangeTerm(regex=r"\b(?:this\s+(?:past\s+)?|past\s+|last\s+)week\b", days_back=7),
]


# ---------------------------------------------------------------------------
# Opponent-quality definitions (spec §18.2) — reserved, not yet shipped
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OpponentQualityTerm:
    """A fuzzy opponent-quality bucket with concrete product policy."""

    definition: str
    resolved_definition: dict[str, object]
    shipped: bool = False


OPPONENT_QUALITY_TERMS: dict[str, OpponentQualityTerm] = {
    "good teams": OpponentQualityTerm(
        "Latest regular-season standings snapshot: win_pct >= .500",
        {
            "metric": "win_pct",
            "operator": ">=",
            "value": 0.5,
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "winning teams": OpponentQualityTerm(
        "Latest regular-season standings snapshot: win_pct >= .500",
        {
            "metric": "win_pct",
            "operator": ">=",
            "value": 0.5,
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "top teams": OpponentQualityTerm(
        "Latest regular-season standings snapshot: conference_rank <= 6",
        {
            "metric": "conference_rank",
            "operator": "<=",
            "value": 6,
            "scope": "conference",
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "contenders": OpponentQualityTerm(
        "Latest regular-season standings snapshot: conference_rank <= 6",
        {
            "metric": "conference_rank",
            "operator": "<=",
            "value": 6,
            "scope": "conference",
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "top 10 teams": OpponentQualityTerm(
        "Latest regular-season standings snapshot: top 10 teams by league win percentage",
        {
            "metric": "win_pct_rank",
            "operator": "top_n",
            "value": 10,
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "top 5 teams": OpponentQualityTerm(
        "Latest regular-season standings snapshot: top 5 teams by league win percentage",
        {
            "metric": "win_pct_rank",
            "operator": "top_n",
            "value": 5,
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "top seeded teams": OpponentQualityTerm(
        "Latest regular-season standings snapshot: conference_rank <= 6",
        {
            "metric": "conference_rank",
            "operator": "<=",
            "value": 6,
            "scope": "conference",
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "playoff teams": OpponentQualityTerm(
        "Latest regular-season standings snapshot: conference_rank <= 10",
        {
            "metric": "conference_rank",
            "operator": "<=",
            "value": 10,
            "scope": "conference",
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "non-playoff teams": OpponentQualityTerm(
        "Latest regular-season standings snapshot: conference_rank > 10",
        {
            "metric": "conference_rank",
            "operator": ">",
            "value": 10,
            "scope": "conference",
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "teams over .500": OpponentQualityTerm(
        "Latest regular-season standings snapshot: win_pct > .500",
        {
            "metric": "win_pct",
            "operator": ">",
            "value": 0.5,
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "losing teams": OpponentQualityTerm(
        "Latest regular-season standings snapshot: win_pct < .500",
        {
            "metric": "win_pct",
            "operator": "<",
            "value": 0.5,
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "teams .500 or worse": OpponentQualityTerm(
        "Latest regular-season standings snapshot: win_pct <= .500",
        {
            "metric": "win_pct",
            "operator": "<=",
            "value": 0.5,
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "teams under .500": OpponentQualityTerm(
        "Latest regular-season standings snapshot: win_pct < .500",
        {
            "metric": "win_pct",
            "operator": "<",
            "value": 0.5,
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "top-10 defenses": OpponentQualityTerm(
        "Latest regular-season team advanced table: top 10 by defensive rating",
        {
            "metric": "def_rating_rank",
            "operator": "top_n",
            "value": 10,
            "source": "team_season_advanced",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "top-10 offenses": OpponentQualityTerm(
        "Latest regular-season team advanced table: top 10 by offensive rating",
        {
            "metric": "off_rating_rank",
            "operator": "top_n",
            "value": 10,
            "source": "team_season_advanced",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "elite defenses": OpponentQualityTerm(
        "Latest regular-season team advanced table: top 5 by defensive rating",
        {
            "metric": "def_rating_rank",
            "operator": "top_n",
            "value": 5,
            "source": "team_season_advanced",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
    "bad teams": OpponentQualityTerm(
        "Latest regular-season standings snapshot: win_pct < .400",
        {
            "metric": "win_pct",
            "operator": "<",
            "value": 0.4,
            "source": "standings_snapshots",
            "snapshot": "latest_regular_season",
        },
        shipped=True,
    ),
}


# ---------------------------------------------------------------------------
# Subjective / skill terms (spec §18.3) — reserved, not yet shipped
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SubjectiveTerm:
    """A fuzzy skill or quality term — reserved for future phases."""

    definition: str
    shipped: bool = False


SUBJECTIVE_TERMS: dict[str, SubjectiveTerm] = {
    "best games": SubjectiveTerm("Ranked by Game Score (default); by points if specified"),
    "biggest games": SubjectiveTerm("Ranked by points scored"),
    "best stretch": SubjectiveTerm(
        "Stretch queries default to rolling average Game Score unless an explicit metric is named",
        shipped=True,
    ),
    "hottest": SubjectiveTerm(
        "Stretch queries rank the rolling per-game average of the requested stat; "
        "if no stat is named, they default to rolling average Game Score",
        shipped=True,
    ),
    "efficient": SubjectiveTerm(
        "Stretch queries without an explicit stat rank rolling True Shooting %",
        shipped=True,
    ),
    "clutch": SubjectiveTerm("Last 5 min of 4th quarter or OT, score within 5"),
    "close games": SubjectiveTerm("Final margin of 5 points or fewer", shipped=True),
    "one-possession games": SubjectiveTerm("Final margin of 3 points or fewer", shipped=True),
    "blowouts": SubjectiveTerm("Final margin of 15 points or more", shipped=True),
    "all-around games": SubjectiveTerm("Undefined — not yet shipped"),
    "catch-and-shoot": SubjectiveTerm("Undefined — not yet shipped"),
    "transition scorer": SubjectiveTerm("Undefined — not yet shipped"),
}
