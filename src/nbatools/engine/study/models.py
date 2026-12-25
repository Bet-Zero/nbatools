"""Closed, typed instructions. Each stage can consume only complete earlier tables."""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, field_validator, model_validator

from nbatools.engine.analysis import AnalysisRequest, Minimum
from nbatools.engine.models import (
    Bound,
    Condition,
    Group,
    Last,
    Period,
    PlayerGameRequest,
    Positive,
    Season,
    _Input,
)
from nbatools.statistics.studies import GAME_MEASURES, SCORE_STATES


def _name(value):
    if value in {"constructor", "prototype"}:
        raise ValueError("Choose another name")
    return value


Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,23}$"), AfterValidator(_name)]
Ref = Annotated[str, Field(max_length=96, pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")]
Keys = Annotated[tuple[Name, ...], Field(max_length=6)]
Competition = Literal["Regular Season", "Playoffs"]
Order = Literal["asc", "desc"]
Operand = Bound | Ref


class Test(_Input):
    column: Ref
    op: Literal["ge", "gt", "le", "lt", "eq", "ne"]
    value: Operand


class Formula(_Input):
    id: Name
    op: Literal[
        "difference", "ratio", "share", "per_minute", "change", "count_if", "sum", "product"
    ]
    args: tuple[Operand, ...] = Field(default=(), max_length=2)
    tests: tuple[Test, ...] = Field(default=(), max_length=12)

    @model_validator(mode="after")
    def arity(self) -> Self:
        if self.op == "count_if":
            if self.args or not self.tests:
                raise ValueError("Count one or more tests")
        elif len(self.args) != 2 or self.tests:
            raise ValueError("A calculation takes two operands")
        return self


class Ranking(_Input):
    column: Ref
    order: Order
    within: Keys = ()
    # Restrict the final display after ranking the entire peer group.
    focus_id: Positive | None = None
    top: Positive | None = Field(default=None, le=100000)
    percentile: bool = Field(default=False, strict=True)
    weight: Ref | None = None


class Stage(_Input):
    name: Name
    compute: tuple[Formula, ...] = Field(default=(), max_length=12)
    having: tuple[Test, ...] = Field(default=(), max_length=16)
    rank: Ranking | None = None


class Source(Stage):
    season: Season
    end_season: Season | None = None
    season_type: Competition

    @property
    def years(self):
        return range(int(self.season[:4]), int((self.end_season or self.season)[:4]) + 1)


class Band(_Input):
    id: Name
    stat: Name
    cuts: tuple[Bound, ...] = Field(min_length=1, max_length=12)


class Binding(_Input):
    stage: Name
    on: dict[Name, Name] = Field(max_length=5)


class Boundary(Binding):
    column: Ref
    op: Literal["gt", "ge", "lt", "le"]


class Window(_Input):
    mode: Literal["first", "last", "rolling", "running", "before_move", "after_move"]
    size: Positive | None = Field(default=None, le=5000)
    clock: Literal["appearance", "team", "calendar"] = "appearance"
    reset: Literal["sample", "season", "career"] = "sample"
    max_gap: Positive | None = Field(default=None, le=365)
    after: tuple[Condition, ...] = Field(default=(), max_length=12)
    min_age: Positive | None = Field(default=None, le=100)
    max_age: Positive | None = Field(default=None, le=100)

    @model_validator(mode="after")
    def valid(self) -> Self:
        if (self.size is None) != (self.mode == "running"):
            raise ValueError("Supply a size for a finite window only")
        if self.mode == "rolling" and self.size > 365:
            raise ValueError("Choose a rolling window of at most 365")
        if self.min_age and self.max_age and self.min_age > self.max_age:
            raise ValueError("Check age limits")
        if self.mode.endswith("_move") and (self.clock != "appearance" or self.reset != "sample"):
            raise ValueError("Use a continuous appearance history for team changes")
        if self.reset == "career" and (self.clock != "appearance" or self.max_gap):
            raise ValueError("Count career appearances without breaks")
        return self


PeriodScope = Period | Literal["quarters", "halves"]


RecordBasis = Literal["game", "shots", "clutch"]


class ShotScope(_Input):
    zone: Literal["all", "two", "three", "corner", "left_corner", "right_corner", "above_break"] = (
        "all"
    )
    period: Period | None = None
    clutch: bool = Field(default=False, strict=True)
    assisted_by: tuple[Positive, ...] | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.assisted_by and len(set(self.assisted_by)) != len(self.assisted_by):
            raise ValueError("Choose distinct credited passers")
        if self.clutch and self.period in {"Q1", "Q2", "Q3", "H1"}:
            raise ValueError("Clutch actions require the fourth quarter or overtime")
        return self


class RecordSelection(AnalysisRequest):
    """Internal selection with the same validation and floors as game stat lines."""

    named_sample = True
    period: PeriodScope | None = None
    basis: RecordBasis = "game"
    shots: ShotScope | None = None


class Games(Source):
    kind: Literal["games"]
    period: PeriodScope | None = None
    basis: RecordBasis = "game"
    shots: ShotScope | None = None
    subject: Literal["player", "team"] = "player"
    player_ids: tuple[Positive, ...] | None = None
    team_ids: tuple[Positive, ...] | None = None
    opponent_ids: tuple[Positive, ...] | None = None
    game_ids: tuple[str, ...] | None = None
    start_date: date | None = Field(default=None, strict=False)
    end_date: date | None = Field(default=None, strict=False)
    steps: tuple[Condition | Last, ...] = ()
    opposed: bool = Field(default=False, strict=True)
    member: Binding | None = None
    boundary: Boundary | None = None
    window: Window | None = None
    by: tuple[Group, ...] = Field(default=(), max_length=4)
    bands: tuple[Band, ...] = Field(default=(), max_length=2)
    grid: bool = Field(default=False, strict=True)
    subtotals: Keys = ()
    measures: tuple[Name, ...] = Field(
        min_length=1, max_length=20, json_schema_extra={"items": {"enum": list(GAME_MEASURES)}}
    )
    minimums: tuple[Minimum, ...] = Field(default=(), max_length=8)

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def _dates(cls, value):
        return PlayerGameRequest.iso_day(value)

    @property
    def groups(self):
        return self.by or (self.subject,)

    @property
    def career_floor(self):
        """An explicit player-game floor bounds who could need debut evidence."""
        if (
            not self.window
            or self.window.reset != "career"
            or self.groups != ("player",)
            or self.subtotals
            or self.window.mode != "first"
        ):
            return None
        return max(
            (
                test.value
                for test in self.having
                if test.column == "games"
                and test.op in {"ge", "eq", "gt"}
                and isinstance(test.value, (float, int))
                and test.value > 1
            ),
            default=None,
        )

    @property
    def score_fields(self):
        # Tests and ranks refer to an actual lead or deficit in one game.
        # Preserve user-defined formulas with the same name.
        defined = {formula.id for formula in self.compute}
        tested = {test.column for formula in self.compute for test in formula.tests}
        if self.rank:
            tested.add(self.rank.column)
        return tuple(sorted((tested - defined) & SCORE_STATES.keys()))

    @property
    def rank_age_days(self):
        # Completed years are a per-game grouping. A precise rank also needs
        # the actual date, and must never shadow a user-defined formula.
        return (
            self.rank is not None
            and self.rank.column == "age_days"
            and "avg_age" in self.measures
            and {"player", "game"} <= set(self.groups)
            and not self.subtotals
            and not any(f.id == "age_days" for f in self.compute)
        )

    def selection(self):
        """Validate subject, dates, conditions, ids, grouping and floors through v1."""
        return RecordSelection(
            subject=self.subject,
            period=self.period,
            basis=self.basis,
            shots=self.shots,
            season=self.season,
            end_season=self.end_season,
            season_type=self.season_type,
            start_date=self.start_date,
            end_date=self.end_date,
            player_ids=self.player_ids,
            team_ids=self.team_ids,
            opponent_ids=self.opponent_ids,
            game_ids=self.game_ids,
            group_by=self.groups,
            steps=self.steps,
            analysis=dict(version="1", measures=["games"], minimums=self.minimums),
        )

    def read_request(self):
        request = self.selection()
        if self.window and self.window.after:
            return request.model_copy(update=dict(steps=request.steps + self.window.after))
        return request

    @property
    def keys(self):
        keys = self.groups + tuple(b.id for b in self.bands)
        if self.window:
            if self.window.mode in ("rolling", "running"):
                keys += ("window",)
            if self.window.mode.endswith("_move"):
                keys += ("move",)
        return keys


class Match(Stage):
    kind: Literal["match"]
    left: Name
    right: Name
    on: Keys
    mode: Literal["pair", "benchmark"] = "pair"


class Aggregate(_Input):
    id: Name
    op: Literal["distinct", "count", "sum", "mean", "median", "sd", "min", "max"]
    column: Ref | None = None
    weight: Ref | None = None


class Summary(Stage):
    kind: Literal["summary"]
    source: Name
    by: Keys
    count_empty: bool = Field(default=False, strict=True)
    metrics: tuple[Aggregate, ...] = Field(min_length=1, max_length=12)


class Derive(Stage):
    kind: Literal["derive"]
    source: Name


class Ratings(Source):
    kind: Literal["ratings"]
    player_ids: tuple[Positive, ...] | None = None
    measures: tuple[Literal["off_rating", "def_rating", "net_rating", "pace"], ...] = Field(
        min_length=1, max_length=4
    )


Operation = Annotated[Games | Match | Summary | Derive | Ratings, Field(discriminator="kind")]


class StudyRequest(_Input):
    version: Literal["2"]
    stages: tuple[Operation, ...] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def dependencies(self) -> Self:
        from nbatools.engine.study.schema import compile_stages

        compile_stages(self)
        return self
