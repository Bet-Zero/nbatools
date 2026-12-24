"""A versioned stat line compiles to ordered selection, floors, summary, tests and rank."""

from typing import Literal, Self

from pydantic import Field, model_validator

from nbatools.engine.models import Bound, Group, PlayerGameRequest, Positive, _Input
from nbatools.statistics.stat_lines import MEASURES


class Minimum(_Input):
    stat: Literal["games", "fga", "fg3a", "fta"]
    minimum: Positive = Field(le=100000)
    by: tuple[Group, ...] = Field(min_length=1, max_length=4)


class Cutoff(_Input):
    column: str
    op: Literal["gt", "ge", "lt", "le", "eq", "ne"]
    value: Bound


class StatLine(_Input):
    version: Literal["1"]
    measures: tuple[str, ...] = Field(
        min_length=1, max_length=20, json_schema_extra={"items": {"enum": list(MEASURES)}}
    )
    minimums: tuple[Minimum, ...] = Field(default=(), max_length=8)
    having: tuple[Cutoff, ...] = Field(default=(), max_length=16)
    rank_by: str | None = None
    within: tuple[Group, ...] = Field(default=(), max_length=4)
    top: Positive | None = Field(default=None, le=100000)

    @model_validator(mode="after")
    def references(self) -> Self:
        columns = set(self.measures)
        if len(columns) != len(self.measures) or columns - MEASURES.keys():
            raise ValueError("Choose distinct stat line measures")
        for test in self.having:
            if test.column not in columns:
                raise ValueError("Filter a calculated column")
            definition = MEASURES[test.column]
            if test.value < 0 and definition.metric != "plus_minus":
                raise ValueError("Use a nonnegative cutoff")
            if definition.maximum_fraction is not None and test.value > definition.maximum_fraction:
                raise ValueError("Use fractions for rate cutoffs")
        if self.rank_by is not None and self.rank_by not in columns:
            raise ValueError("Rank by a calculated column")
        if not self.rank_by and (self.top or self.within):
            raise ValueError("Peer groups and top ranks require a ranking")
        return self


class AnalysisRequest(PlayerGameRequest):
    """Share ordered game selection. The first column supplies the legacy summary fields."""

    analysis: StatLine

    @model_validator(mode="before")
    @classmethod
    def resolve_primary(cls, data):
        if isinstance(data, dict) and "analysis" in data:
            line = StatLine.model_validate(data["analysis"])
            first = MEASURES[line.measures[0]]
            return (
                dict(metric=first.metric, calculation=first.calculation) | data | {"analysis": line}
            )
        return data

    @property
    def sample_keys(self) -> set[str]:
        """All keys needed before summary, including independent floor dimensions."""
        return set(self.groups).union(*(rule.by for rule in self.analysis.minimums))

    @model_validator(mode="after")
    def validate_plan(self) -> Self:
        plan = self.analysis
        first = MEASURES[plan.measures[0]]
        if (self.metric, self.calculation) != (first.metric, first.calculation):
            raise ValueError("The primary summary must match the first column")
        if (
            ((self.basis != "game" or self.period) and not self.named_sample)
            or self.sequence
            or (self.split_by_player and self.named_sample)
            or self.subject not in self.groups
        ):
            raise ValueError("Use game records grouped by subject for stat lines")
        if self.minimum != 1 or self.min_attempts is not None:
            raise ValueError("Use keyed minimums for stat lines")
        if bool(self.rank) != bool(plan.rank_by):
            raise ValueError("Specify both the rank direction and column")
        if len(set(plan.within)) != len(plan.within) or not set(plan.within) < set(self.groups):
            raise ValueError("Peer keys must be a proper subset of the group keys")
        unavailable = {"lineup"}
        if self.basis != "shots":
            unavailable.add("passer")
        if not self.period:
            unavailable.update(("period", "period_result"))
        if self.subject == "team":
            unavailable.update(("player", "role", "position"))
        if self.season_type != "Playoffs":
            unavailable.update(("round", "series"))
        if unavailable.intersection(self.sample_keys):
            raise ValueError("Choose keys available for this subject and competition")
        seen = set()
        for floor in plan.minimums:
            keys = frozenset(floor.by)
            if len(keys) != len(floor.by) or self.subject not in keys:
                raise ValueError("Each minimum needs distinct keys including the subject")
            if (floor.stat, keys) in seen:
                raise ValueError("Repeated minimum on the same sample")
            seen.add((floor.stat, keys))
        return self
