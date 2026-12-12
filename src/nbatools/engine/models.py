"""Structured player-game inputs and presentation-independent results."""

from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from nbatools.data.seasons import int_to_season

Metric = Literal["pts", "ast", "reb"]
Venue = Literal["home", "away", "neutral"]
Positive = Annotated[int, Field(strict=True, gt=0)]
Bound = Annotated[int, Field(strict=True, ge=0)]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Outcome(_Input):
    wl: Literal["W", "L"]


class Threshold(_Input):
    stat: Metric
    min_value: Bound | None = None
    max_value: Bound | None = None

    @model_validator(mode="after")
    def check_bounds(self) -> Self:
        if self.min_value is None and self.max_value is None:
            raise ValueError("A threshold requires a bound")
        if (
            self.min_value is not None
            and self.max_value is not None
            and self.min_value > self.max_value
        ):
            raise ValueError("Minimum exceeds maximum")
        return self


class Last(_Input):
    last: Positive


class PlayerGameRequest(_Input):
    season: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}$")
    season_type: Literal["Regular Season", "Playoffs"]
    player_ids: tuple[Positive, ...] | None = None
    steps: tuple[Outcome | Threshold | Last, ...] = ()
    metric: Metric
    calculation: Literal["games", "count", "total", "average"]
    group_by: Literal["player", "player_venue"] = "player"
    minimum: Positive = 1
    rank: Literal["asc", "desc"] | None = None
    limit: Positive | None = None

    @model_validator(mode="after")
    def check_scope(self) -> Self:
        if self.season != int_to_season(int(self.season[:4])):
            raise ValueError("Expected consecutive season years")
        ids = self.player_ids
        if ids is not None and (not ids or len(set(ids)) != len(ids)):
            raise ValueError("Specify distinct players or omit player_ids for the league")
        if self.rank and self.calculation == "games":
            raise ValueError("Ranking needs a numeric calculation")
        return self


@dataclass(frozen=True)
class Game:
    game_id: str
    game_date: date
    team_id: int
    opponent_team_id: int
    wl: str
    venue: Venue
    pts: int
    ast: int
    reb: int


@dataclass(frozen=True)
class Sample:
    performances: int
    players: int
    total: int
    average: float | None


@dataclass(frozen=True)
class PlayerRow:
    player_id: int
    player_name: str
    venue: Venue | None
    sample: Sample
    game_ids: tuple[str, ...]
    value: int | float | tuple[Game, ...]
    rank: int | None = None
    tied: int = 1


@dataclass(frozen=True)
class PlayerGameResult:
    request: PlayerGameRequest
    generation: str
    cutoff: date
    matched: Sample
    qualified: Sample
    group_count: int
    rows: tuple[PlayerRow, ...]
