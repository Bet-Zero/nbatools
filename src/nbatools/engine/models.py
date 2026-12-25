"""Typed ordered selection, grouping and presentation-independent results."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from nbatools.data.arenas import BUILDINGS
from nbatools.data.research import CALENDAR_DAYS, CUP_STAGES, DAYS, GAME_CONTEXT, MONTHS
from nbatools.data.seasons import int_to_season
from nbatools.statistics.studies import SCORE_STATES

BoxMetric = Literal[
    "pts",
    "ast",
    "reb",
    "oreb",
    "dreb",
    "stl",
    "blk",
    "tov",
    "pf",
    "minutes",
    "plus_minus",
    "fgm",
    "fga",
    "fg3m",
    "fg3a",
    "ftm",
    "fta",
]
Shooting = Literal["fta_rate", "fg_pct", "fg3_pct", "ft_pct", "efg_pct", "ts_pct"]
Advanced = Literal["usg_pct", "ast_pct", "reb_pct", "tov_pct"]
Metric = (
    BoxMetric
    | Shooting
    | Advanced
    | Literal[
        "game_score",
        "double_double",
        "triple_double",
        "margin",
        "abs_margin",
        "final_margin",
        "final_abs_margin",
        "combined_pts",
        "opp_pts",
        "win_pct",
        "rest",
        "rest_advantage",
        "overtimes",
        "max_deficit",
        "max_lead",
        "q1_margin",
        "halftime_margin",
        "q3_margin",
        "q1_deficit",
        "q1_lead",
        "halftime_deficit",
        "halftime_lead",
        "q3_deficit",
        "q3_lead",
        "experience_years",
        "standing_pct",
        "pregame_pct",
        "previous_margin",
        "conference_rank",
        "division_rank",
        "series_game",
        "clutch_events",
        "off_rating",
        "def_rating",
        "net_rating",
        "pace",
    ]
)
Venue = Literal["home", "away", "neutral"]
Positive = Annotated[int, Field(strict=True, gt=0, le=2147483647)]
Bound = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=-100000, le=100000)]
Season = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}$")]
Period = Literal["Q1", "Q2", "Q3", "Q4", "H1", "H2", "OT"]
Group = Literal[
    "player",
    "team",
    "opponent",
    "venue",
    "outcome",
    "month",
    "weekday",
    "calendar_day",
    "calendar_month",
    "day_type",
    "cup_stage",
    "previous_result",
    "previous_venue",
    "arena",
    "all_star",
    "season",
    "decade",
    "game",
    "round",
    "series",
    "conference",
    "division",
    "role",
    "position",
    "lineup",
    "period",
    "period_result",
    "passer",
]
Side = Literal["team", "opponent"]


class MissingGroup(IndexError):
    """Requested drill lies outside the ranked result or explicit display limit."""


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Outcome(_Input):
    wl: Literal["W", "L"]


class Location(_Input):
    venue: Venue


class Threshold(_Input):
    stat: Metric
    min_value: Bound | None = None
    max_value: Bound | None = None
    owner: Literal["subject", "team", "opponent"] = "subject"
    strict_min: bool = Field(default=False, strict=True)
    strict_max: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def check_bounds(self) -> Self:
        if self.min_value is None and self.max_value is None:
            raise ValueError("A threshold requires a bound")
        if (self.strict_min and self.min_value is None) or (
            self.strict_max and self.max_value is None
        ):
            raise ValueError("Exclusive comparison needs a bound")
        if (
            self.min_value is not None
            and self.max_value is not None
            and self.min_value > self.max_value
        ):
            raise ValueError("Minimum exceeds maximum")
        if self.stat not in (
            "margin",
            "previous_margin",
            "q1_margin",
            "halftime_margin",
            "q3_margin",
            "final_margin",
            "plus_minus",
            "game_score",
            "rest_advantage",
            "net_rating",
        ) and any(v is not None and v < 0 for v in (self.min_value, self.max_value)):
            raise ValueError("Expected a nonnegative bound")
        return self


class Teams(_Input):
    side: Side
    ids: tuple[Positive, ...] = Field(min_length=1, max_length=36)


class Context(_Input):
    field: Literal[
        "role",
        "position",
        "rookie",
        "conference",
        "division",
        "playoff_team",
        "national_tv",
        "previous_result",
        "previous_venue",
        "weekday",
        "calendar_month",
        "calendar_day",
        "day_type",
        "cup_stage",
        "arena",
        "all_star",
        "round",
        "situation",
    ]
    value: Annotated[str, Field(min_length=1, max_length=32)]
    side: Side = "team"

    @model_validator(mode="after")
    def valid_value(self) -> Self:
        choices = {
            "role": {"starter", "bench"},
            "position": {"G", "F", "C"},
            "rookie": {"yes", "no"},
            "national_tv": {"yes", "no"},
            "previous_result": {"W", "L", "opener"},
            "previous_venue": {"home", "away", "neutral", "opener"},
            "weekday": DAYS,
            "calendar_month": MONTHS,
            "calendar_day": CALENDAR_DAYS.values(),
            "day_type": {"weekday", "weekend"},
            "cup_stage": {*CUP_STAGES, "cup"},
            "arena": BUILDINGS,
            "all_star": {"before", "after"},
            "playoff_team": {"yes", "no"},
            "conference": {"East", "West"},
            "division": {
                "Atlantic",
                "Central",
                "Midwest",
                "Pacific",
                "Northwest",
                "Southeast",
                "Southwest",
            },
            "round": {"First Round", "Second Round", "Conference Finals", "Finals"},
            "situation": {"elimination", "closeout", "deciding", "comeback", "clincher"},
        }
        if self.field in GAME_CONTEXT and self.side != "team":
            raise ValueError("Game context applies to both sides")
        if self.value not in choices[self.field]:
            raise ValueError("Invalid context value")
        if self.field in ("role", "position", "rookie") and self.side != "team":
            raise ValueError("This requires an individual player")
        return self


class Presence(_Input):
    player_id: Positive
    side: Side = "team"
    state: Literal["with", "without", "missed"] = "with"
    reason: Literal["reported_rest"] | None = None
    conditions: tuple[Threshold | Context, ...] = Field(default=(), max_length=8)

    @model_validator(mode="after")
    def check_player(self) -> Self:
        if self.reason and self.state != "missed":
            raise ValueError("An absence reason requires missed games")
        if self.conditions and self.state != "with":
            raise ValueError("Only an appearing player can have player conditions")
        for condition in self.conditions:
            if isinstance(condition, Context):
                if condition.field not in {"role", "position", "rookie"}:
                    raise ValueError("Use game and team context outside player conditions")
            elif (
                condition.owner != "subject"
                or condition.stat in SCORE_STATES
                or condition.stat == "previous_margin"
            ):
                raise ValueError("A named player's conditions describe that player")
        return self


class Logic(_Input):
    op: Literal["and", "or", "not"]
    conditions: tuple[Condition, ...] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def check_not(self) -> Self:
        if self.op == "not" and len(self.conditions) != 1:
            raise ValueError("Negation takes one condition")
        return self


Condition = Outcome | Location | Threshold | Presence | Teams | Context | Logic
Logic.model_rebuild()


def walk_conditions(steps, *, include_players=False):
    """Expose clause dependencies without moving an ordered game window."""
    for step in steps:
        if isinstance(step, Logic):
            yield from walk_conditions(step.conditions, include_players=include_players)
        else:
            yield step
            if include_players and isinstance(step, Presence):
                yield from step.conditions


class Last(_Input):
    last: Positive = Field(le=100000)


class WinRank(_Input):
    clock: Literal["as_of", "final", "entering"]
    size: Positive = Field(le=30)
    order: Literal["desc", "asc"] = "desc"


class Matrix(_Input):
    kind: Literal["matrix"]
    ranking: WinRank | None = None
    # An inspected pair restricts the output *after* deriving league membership.
    pair: tuple[Positive, Positive] | None = None


BattleMetric = Literal[
    "fg3m",
    "fgm",
    "fga",
    "fg3a",
    "ftm",
    "fta",
    "reb",
    "oreb",
    "dreb",
    "ast",
    "stl",
    "blk",
    "tov",
    "pf",
    "pts",
]


class Battle(_Input):
    kind: Literal["frequency"]
    stat: BattleMetric
    margin: Positive = Field(default=1, le=1000)
    exact_margin: bool = Field(default=False, strict=True)
    direction: Literal["more", "fewer"] = "more"
    lose: BattleMetric | None = None
    also_more: BattleMetric | None = None
    secondary_margin: Positive = Field(default=1, le=1000)
    exact_secondary: bool = Field(default=False, strict=True)
    denominator: Literal["eligible", "all"] = "eligible"
    band: BattleMetric | None = None
    cuts: tuple[Bound, ...] = Field(default=(), max_length=12)

    @model_validator(mode="after")
    def valid_bands(self) -> Self:
        if self.lose and self.also_more:
            raise ValueError("Choose one secondary signed comparison")
        if not (self.lose or self.also_more) and (
            self.secondary_margin != 1 or self.exact_secondary
        ):
            raise ValueError("A secondary difference requires a secondary measure")
        if bool(self.band) != bool(self.cuts) or sorted(set(self.cuts)) != list(self.cuts):
            raise ValueError("Bands need one measure and increasing edges")
        if self.denominator == "all" and self.band:
            raise ValueError("Bands require an oriented sample")
        return self


class PlayerGameRequest(_Input):
    matchup: Matrix | Battle | None = None
    named_sample: ClassVar[bool] = False
    season: Season
    season_type: Literal["Regular Season", "Playoffs"]
    end_season: Season | None = None
    score_coverage: Literal["verified_seasons"] | None = None
    start_date: date | None = None
    end_date: date | None = None
    subject: Literal["player", "team"] = "player"
    basis: Literal["game", "clutch", "on_off", "lineup"] = "game"
    court_minutes: Literal["together", "without"] | None = None
    period: Period | None = None
    player_ids: tuple[Positive, ...] | None = None
    team_ids: tuple[Positive, ...] | None = None
    opponent_ids: tuple[Positive, ...] | None = None
    game_ids: tuple[Annotated[str, Field(pattern=r"^[0-9]{10}$")], ...] | None = None
    steps: tuple[Condition | Last, ...] = ()
    metric: Metric
    split_by_player: Positive | None = None
    sequence: Literal["longest", "current", "runs", "run_count", "rolling"] | None = None
    width: Positive | None = Field(default=None, le=100)
    overlap: bool = Field(default=True, strict=True)
    calculation: Literal[
        "games",
        "count",
        "total",
        "average",
        "high",
        "low",
        "record",
        "rate",
        "distinct_games",
        "distinct_players",
        "team_games",
        "wins",
        "losses",
        "series_wins",
        "series_losses",
        "series_count",
        "titles",
        "appearances",
        "drought",
    ]
    group_by: Group | Literal["player_venue", "all"] | tuple[Group, ...] = "player"
    minimum: Positive = Field(default=1, le=100000)
    min_attempts: Positive | None = None
    rank: Literal["asc", "desc"] | None = None
    limit: Positive | None = Field(default=None, le=100000)
    # Old saved limits are fixed display caps. Only an explicit rank cutoff
    # changes the result population and keeps every tie across that cutoff.
    include_ties: bool | None = Field(default=None, strict=True)

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def iso_day(cls, value):
        if value is None or type(value) is date:
            return value
        if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
            raise ValueError("Use YYYY-MM-DD")
        return value

    @property
    def groups(self) -> tuple[str, ...]:
        if isinstance(self.group_by, tuple):
            return self.group_by
        if self.group_by == "player_venue":
            return ("player", "venue")
        return () if self.group_by == "all" else (self.group_by,)

    @model_validator(mode="after")
    def check_scope(self) -> Self:
        if self.score_coverage and (
            not self.end_season
            or self.game_ids
            or self.period
            or self.matchup
            or self.basis != "game"
            or self.sequence
            or self.start_date
            or self.end_date
            or hasattr(self, "analysis")
            or self.subject != "team"
            or self.calculation
            not in {"average", "high", "low", "count", "record", "wins", "losses", "distinct_games"}
            or not (
                self.metric in SCORE_STATES
                or any(isinstance(c, Threshold) and c.stat in SCORE_STATES for c in self.steps)
            )
        ):
            raise ValueError("Verified seasons require a team score-state query over whole seasons")
        if self.court_minutes and (
            self.basis != "on_off"
            or self.subject != "player"
            or len(self.player_ids or ()) != 2
            or not self.game_ids
            or self.metric != "minutes"
            or self.calculation not in {"total", "average"}
            or self.split_by_player
            or hasattr(self, "analysis")
        ):
            raise ValueError("Choose two teammates and rotation minutes for explicit game IDs")
        if self.include_ties and (
            not self.limit
            or not self.rank
            or self.calculation == "games"
            or self.matchup
            or hasattr(self, "analysis")
        ):
            raise ValueError("Choose a ranked game result and a cutoff, or use stat line top ranks")
        for season in (self.season, self.end_season):
            if season and season != int_to_season(int(season[:4])):
                raise ValueError("Expected consecutive season years")
        if self.end_season and not 0 <= int(self.end_season[:4]) - int(self.season[:4]) <= 34:
            raise ValueError("Invalid season range")
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("Reversed dates")
        for ids in (self.player_ids, self.team_ids, self.opponent_ids, self.game_ids):
            if ids is not None and (not 1 <= len(ids) <= 64 or len(set(ids)) != len(ids)):
                raise ValueError("Specify distinct IDs or omit for the league")
        if self.matchup:
            matrix = isinstance(self.matchup, Matrix)
            ranked = matrix and self.matchup.ranking
            if ranked and (
                self.season_type != "Regular Season"
                or (self.end_season and self.end_season != self.season)
                or (ranked.clock == "as_of" and not self.end_date)
            ):
                raise ValueError("Rank one regular season and give a date for a dated ranking")
            if matrix and self.matchup.pair and (not ranked or len(set(self.matchup.pair)) != 2):
                raise ValueError("Inspect two distinct teams from a ranked group")
            if (
                self.subject != "team"
                or self.basis != "game"
                or self.period
                or self.sequence
                or self.steps
                or self.player_ids
                or self.split_by_player
                or self.opponent_ids
                or self.rank
                or self.min_attempts
                or self.minimum != 1
                or self.limit
                or self.named_sample
                or hasattr(self, "analysis")
                or self.metric != "win_pct"
                or self.calculation != "record"
                or not (
                    self.group_by == ("team" if matrix else "all")
                    or not matrix
                    and self.group_by == "team"
                    and self.matchup.denominator == "eligible"
                    and not self.matchup.band
                )
                or (
                    (
                        self.team_ids is not None
                        if ranked
                        else not 2 <= len(self.team_ids or ()) <= 16
                    )
                    if matrix
                    else self.team_ids is not None
                    and (len(self.team_ids) != 1 or self.matchup.denominator != "eligible")
                )
            ):
                raise ValueError("Use a team record with one paired population")
        if self.basis == "lineup":
            if "subject" not in self.model_fields_set:
                object.__setattr__(self, "subject", "team")
            if "group_by" not in self.model_fields_set:
                object.__setattr__(self, "group_by", "lineup")
            if self.subject != "team" or self.groups != ("lineup",):
                raise ValueError("Group team units by lineup")
        elif "lineup" in self.groups:
            raise ValueError("Lineup grouping requires lineup evidence")
        elif self.subject == "team":
            if "group_by" not in self.model_fields_set:
                object.__setattr__(self, "group_by", "team")
            if self.player_ids or "player" in self.groups or self.calculation == "distinct_players":
                raise ValueError("Use presence conditions on team rows")
        if isinstance(self.group_by, tuple) and not 1 <= len(self.groups) <= 4:
            raise ValueError("Specify up to four grouping dimensions")
        if "passer" in self.groups and self.basis != "shots":
            raise ValueError("Credited passers require shot evidence")
        if {"period", "period_result"}.intersection(self.groups) and not (
            self.period and self.named_sample
        ):
            raise ValueError("Select period boxes in a named sample before splitting by period")
        if len(set(self.groups)) != len(self.groups):
            raise ValueError("Repeated dimension")

        if self.split_by_player and self.sequence:
            raise ValueError("Separate presence groups and runs")
        if self.subject == "player" and self.calculation in (
            "titles",
            "series_count",
            "series_wins",
            "series_losses",
        ):
            raise ValueError("Team series results do not establish player titles")
        if self.sequence:
            if self.groups != (self.subject,):
                raise ValueError("Sequences group by subject")
            if self.sequence == "rolling":
                if self.width is None or not self.rank:
                    raise ValueError("Ranked stretches require width and rank")
            elif self.calculation != "count" or self.width or not self.overlap:
                raise ValueError("Use count for runs, width and overlap only for rolling")
        elif self.width or not self.overlap:
            raise ValueError("Window options require rolling")

        def cost(step, depth):
            if depth > 4:
                raise ValueError("Condition tree is too deep")
            return 1 + sum(cost(child, depth + 1) for child in getattr(step, "conditions", ()))

        if len(self.steps) > 32 or sum(cost(s, 1) for s in self.steps) > 48:
            raise ValueError("Too many conditions")
        if self.rank and self.calculation == "games":
            raise ValueError("Ranking needs a numeric calculation")
        return self


@dataclass(frozen=True)
class Participant:
    player_id: int
    player_name: str | None
    side: Side
    participation: Literal["played", "did_not_play", "unknown"]
    stats: dict
    appearance_team_abbr: str | None


@dataclass(frozen=True)
class Game:
    game_id: str
    game_date: date
    team_id: int
    opponent_team_id: int
    wl: str
    venue: Venue
    pts: int | None
    ast: int | None
    reb: int | None
    team_abbr: str
    opponent_team_abbr: str
    player_id: int | None = None
    player_name: str | None = None
    stats: dict = field(default_factory=dict)
    participants: tuple[Participant, ...] = ()


@dataclass(frozen=True)
class Sample:
    performances: int
    players: int
    total: int | float | None
    average: float | None
    start_date: date | None
    end_date: date | None
    games: int = 0
    team_games: int = 0
    # A fraction of all finals is a hit test on winners, not a W–L record.
    wins: int | None = 0
    losses: int | None = 0
    numerator: float | None = None
    denominator: float | None = None
    totals: dict = field(default_factory=dict)
    teams: int = 0


@dataclass(frozen=True)
class PlayerRow:
    player_id: int | None
    player_name: str | None
    venue: Venue | None
    sample: Sample
    game_ids: tuple[str, ...]
    value: int | float | tuple[Game, ...] | None
    rank: int | None = None
    tied: int = 1
    team_id: int | None = None
    team_name: str | None = None
    group: dict = field(default_factory=dict)
    label: str = ""
    answer_value: float | int | None = None
    team_abbrs: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlayerGameResult:
    request: PlayerGameRequest
    generation: str
    cutoff: date
    matched: Sample
    qualified: Sample
    group_count: int
    rows: tuple[PlayerRow, ...]
    notes: tuple[str, ...] = ()
    excluded: int = 0
    complete: bool = True
    identities: dict = field(default_factory=dict)
    context_only: bool = False
    qualified_group_count: int | None = None
