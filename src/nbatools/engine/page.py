"""Bounded views of one calculation, shared by command line and HTTP."""

from dataclasses import replace
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import to_jsonable_python

from nbatools.data.data_source import data_generation_context
from nbatools.engine.analysis import AnalysisRequest
from nbatools.engine.exploration import (
    compare_subjects,
    counterpart,
    differences,
    measured,
    related_line,
)
from nbatools.engine.models import MissingGroup, PlayerGameRequest
from nbatools.engine.player_games import execute
from nbatools.engine.study.models import Name, StudyRequest
from nbatools.engine.summary import unit
from nbatools.notes import Note, note_info


class GenerationChanged(Exception):
    """The active generation changed after the first page."""


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    request: StudyRequest | AnalysisRequest | PlayerGameRequest
    view: Name | None = None
    order_by: str | None = Field(
        default=None,
        max_length=97,
        pattern=r"^-?[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$",
        description="Study column. Prefix with - for descending order. Unknown values last.",
    )
    generation: str | None = Field(default=None, min_length=1, max_length=160)
    offset: int = Field(default=0, strict=True, ge=0, le=1_000_000)
    page_size: int = Field(default=20, strict=True, ge=1, le=50)
    drill: int | None = Field(default=None, strict=True, ge=0, le=1_000_000)
    pair_logs: bool = Field(
        default=False,
        strict=True,
        description="Include the opposite participation log if both fit in one game page.",
    )

    @model_validator(mode="after")
    def require_version(self) -> Self:
        if self.pair_logs and (
            self.drill != 0
            or self.offset
            or isinstance(self.request, StudyRequest)
            or counterpart(self.request) is None
        ):
            raise ValueError("Pair only the first drill of a simple with/without question")
        if self.view is not None and (
            not isinstance(self.request, StudyRequest)
            or self.view not in {s.name for s in self.request.stages}
        ):
            raise ValueError("Select an existing stage")
        if self.order_by is not None:
            from nbatools.engine.study.schema import compile_stages

            if not isinstance(self.request, StudyRequest) or self.drill is not None:
                raise ValueError("Sort groups in a study view only")
            name = self.view or self.request.stages[-1].name
            if self.order_by.removeprefix("-") not in compile_stages(self.request)[name].columns:
                raise ValueError("Sort by an existing measured column")
        if (
            self.view or self.offset or self.drill is not None or self.order_by
        ) and not self.generation:
            raise ValueError("Paging and inspection require a generation")
        return self


def resolved_request(request: PlayerGameRequest | StudyRequest) -> dict:
    """Compact optional properties while keeping resolved groups and rank explicit."""
    if isinstance(request, StudyRequest):
        return request.model_dump(mode="json", exclude_defaults=True)
    data = request.model_dump(mode="json", exclude_none=True, exclude={"steps"})
    data["rank"] = request.rank
    if request.basis == "game":
        data.pop("basis")
    if request.sequence != "rolling":
        data.pop("overlap")
    data["steps"] = [s.model_dump(mode="json", exclude_defaults=True) for s in request.steps]
    return data


def answer(page: Page, *, include_related=True) -> dict:
    # Client versions are preconditions only. They never select a storage path.
    with data_generation_context() as active:
        if page.generation is not None and page.generation != active:
            raise GenerationChanged
        if isinstance(page.request, StudyRequest):
            from nbatools.engine.study.result import study_page

            content = to_jsonable_python(study_page(page, active))
            content["request"] = resolved_request(page.request)
            return content
        start, stop = page.offset, page.offset + page.page_size
        result = execute(
            page.request,
            drill=page.drill,
            group_slice=slice(start, stop),
            game_slice=slice(start, stop) if page.drill is not None else slice(0, 5),
        )
    if page.drill is None:
        visible = result.group_count
        if (
            page.request.calculation != "games"
            and page.request.limit
            and not page.request.include_ties
        ):
            visible = min(visible, page.request.limit)
        more = visible > stop
        rows = tuple(
            replace(
                row,
                game_ids=row.game_ids[: len(row.value)]
                if isinstance(row.value, tuple)
                else row.game_ids[:100],
            )
            for row in result.rows
        )
    else:
        row = result.rows[0]
        more = len(row.game_ids) > stop
        rows = (replace(row, game_ids=row.game_ids[start:stop]),)
    content = to_jsonable_python(replace(result, rows=rows))
    content["request"] = resolved_request(page.request)
    content["note_info"] = note_info(result.notes)
    if isinstance(population := getattr(result, "population_note", None), Note):
        content["population_info"] = population.info
    for field in ("group_club", "sample_clubs", "selection_count", "qualified_group_count"):
        if content.get(field) is None:
            content.pop(field, None)
    if page.request.include_ties:
        content["extra_ties"] = max(0, result.group_count - page.request.limit)
    if page.pair_logs and not more and content["complete"]:
        # Share the original game budget. Do not send a partial second log or
        # let the caller specify another query, generation or game list.
        remaining = page.page_size - len(rows[0].game_ids)
        if remaining and (other := counterpart(page.request)):
            try:
                related = answer(
                    Page(request=other, generation=active, page_size=remaining, drill=0),
                    include_related=False,
                )
            except MissingGroup:
                pass  # A valid one-sided result can have no opposite sample.
            else:
                if (
                    not related["has_more"]
                    and related["complete"]
                    and related["cutoff"] == content["cutoff"]
                ):
                    content["counterpart"] = related
    if page.drill is None and not page.request.period and page.request.basis == "game":
        # Only compare exhaustive partitions of one subject. Never treat
        # page neighbours or the first two leaderboard rows as a split.
        subject = page.request.subject
        keys = page.request.groups
        breakdown = (
            subject in ("player", "team")
            and len(keys) == 2
            and keys[0] == subject
            and keys[1] in ("venue", "outcome", "role")
            and len(getattr(page.request, subject + "_ids") or ()) == 1
            and not page.request.split_by_player
            and not page.request.rank
            and not page.request.limit
        )
        for item in content["rows"]:
            if (
                content["complete"]
                and not page.request.matchup
                and not page.request.sequence
                and (keys == (subject,) or breakdown)
                and (
                    isinstance(page.request, AnalysisRequest)
                    or page.request.calculation in ("average", "rate", "total", "record")
                )
                and (not item.get("evidence") or item["evidence"]["sample_complete"])
            ):
                item["line"] = related_line(item["sample"])
        if not start and not more and content["complete"]:
            if comparison := compare_subjects(page.request, content["rows"]):
                content["comparison"] = comparison
        if include_related and not start and (other := counterpart(page.request)):
            content["counterpart"] = answer(
                Page(request=other, generation=active, page_size=page.page_size),
                include_related=False,
            )
        if page.request.split_by_player or "counterpart" in content or breakdown:
            pair = content["rows"] + content.get("counterpart", {}).get("rows", [])
            if (
                len(pair) == 2
                and not start
                and not more
                and all("line" in row for row in pair)
                and pair[0][page.request.subject + "_id"] == pair[1][page.request.subject + "_id"]
                and content["complete"]
                and content.get("counterpart", {}).get("complete", True)
            ):
                a, b = pair
                measured_gap = differences(measured(a), measured(b))
                # A related per-game line cannot stand in for a missing requested
                # measure. Keep the original engine order for either direction.
                key = (
                    page.request.analysis.measures[0]
                    if isinstance(page.request, AnalysisRequest)
                    else "primary"
                )
                if not page.request.split_difference or (
                    {row["group"].get("presence") for row in pair} == {"with", "without"}
                    and a["player_id"] == page.request.player_ids[0]
                    and key in measured_gap
                ):
                    content["differences"] = differences(a["line"], b["line"]) | measured_gap
    return dict(
        content,
        offset=start,
        page_size=page.page_size,
        drill=page.drill,
        has_more=more,
        unit=unit(page.request),
    )
