"""Bounded views of one calculation, shared by command line and HTTP."""

from dataclasses import replace
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import to_jsonable_python

from nbatools.data.data_source import data_generation_context
from nbatools.engine.models import PlayerGameRequest
from nbatools.engine.player_games import execute


class GenerationChanged(Exception):
    """The active generation changed after the first page."""


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    request: PlayerGameRequest
    generation: str | None = Field(default=None, min_length=1, max_length=160)
    offset: int = Field(default=0, strict=True, ge=0, le=1_000_000)
    page_size: int = Field(default=20, strict=True, ge=1, le=50)
    drill: int | None = Field(default=None, strict=True, ge=0, le=1_000_000)

    @model_validator(mode="after")
    def require_version(self) -> Self:
        if (self.offset or self.drill is not None) and not self.generation:
            raise ValueError("Paging and inspection require a generation")
        return self


def unit(request: PlayerGameRequest) -> str:
    if request.calculation in ("games", "count"):
        return "games"
    if request.calculation == "average":
        return {"pts": "PPG", "ast": "APG", "reb": "RPG"}[request.metric]
    return request.metric.upper()


def answer(page: Page) -> dict:
    # Client versions are preconditions only. They never select a storage path.
    with data_generation_context() as active:
        if page.generation is not None and page.generation != active:
            raise GenerationChanged
        start, stop = page.offset, page.offset + page.page_size
        result = execute(
            page.request,
            drill=page.drill,
            game_slice=slice(start, stop) if page.drill is not None else slice(0, 5),
        )
    if page.drill is None:
        more = len(result.rows) > stop
        rows = tuple(
            replace(
                row,
                game_ids=row.game_ids[:5] if isinstance(row.value, tuple) else row.game_ids[:100],
            )
            for row in result.rows[start:stop]
        )
    else:
        row = result.rows[0]
        more = len(row.game_ids) > stop
        rows = (replace(row, game_ids=row.game_ids[start:stop]),)
    return dict(
        to_jsonable_python(replace(result, rows=rows)),
        offset=start,
        page_size=page.page_size,
        drill=page.drill,
        has_more=more,
        unit=unit(page.request),
        notes=[],
    )
