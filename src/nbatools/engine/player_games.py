"""Select appearances once, then qualify players, group, calculate and rank."""

from dataclasses import replace
from itertools import groupby
from operator import attrgetter
from typing import get_args

import pandas as pd

from nbatools.data.player_games import EvidenceUnavailable, PlayerSeason, load_player_season
from nbatools.engine.models import (
    Game,
    Last,
    Metric,
    Outcome,
    PlayerGameRequest,
    PlayerGameResult,
    PlayerRow,
    Sample,
)
from nbatools.statistics.aggregate_metrics import (
    aggregate_metric_value,
    require_known_metric_inputs,
)
from nbatools.statistics.filters import apply_stat_conditions
from nbatools.statistics.samples import select_most_recent_games

_STATS = {stat: stat for stat in get_args(Metric)}


def execute(
    request: PlayerGameRequest, *, drill: int | None = None, game_slice: slice | None = None
) -> PlayerGameResult:
    return _evaluate(
        request,
        load_player_season(request.season, request.season_type),
        drill=drill,
        game_slice=game_slice,
    )


def _require_appearances(rows: pd.DataFrame) -> None:
    unresolved = (~rows.participation.eq("played")).sum()
    if unresolved:
        raise EvidenceUnavailable(f"{unresolved} unresolved appearances could affect the sample")


def _select(request: PlayerGameRequest, rows: pd.DataFrame) -> pd.DataFrame:
    if request.player_ids is not None:
        rows = rows[rows.player_id.isin(request.player_ids)]
        missing = set(request.player_ids) - set(rows.player_id)
        if missing:
            raise EvidenceUnavailable(f"No player boxes for IDs {sorted(missing)}")
    rows = rows[~rows.participation.eq("did_not_play")]
    # A predicate can rule out an uncertain appearance. A window cannot skip
    # one and silently move an earlier game into its place.
    for step in request.steps:
        if rows.empty:
            break
        if isinstance(step, Last):
            rows = pd.concat(
                select_most_recent_games(group, step.last) for _, group in rows.groupby("player_id")
            )
            _require_appearances(rows)
        elif isinstance(step, Outcome):
            rows = rows[rows.wl.eq(step.wl)]
        else:
            require_known_metric_inputs(rows, [step.stat], operation="filter")
            rows = apply_stat_conditions(rows, [step.model_dump()], _STATS)
    _require_appearances(rows)
    metrics = _STATS if request.calculation == "games" else [request.metric]
    require_known_metric_inputs(rows, metrics, operation="calculation")
    return rows.sort_values(["game_date", "game_id"], ascending=False)


def _sample(rows: pd.DataFrame, metric: Metric) -> Sample:
    return Sample(
        performances=len(rows),
        players=rows.player_id.nunique(),
        total=int(rows[metric].sum()),
        average=aggregate_metric_value(rows, metric),
        start_date=None if rows.empty else rows.game_date.min().date(),
        end_date=None if rows.empty else rows.game_date.max().date(),
    )


def _summarize(
    request: PlayerGameRequest, group: pd.DataFrame, game_slice: slice | None = None
) -> PlayerRow:
    sample = _sample(group, request.metric)
    if request.calculation == "games":
        value = tuple(
            Game(
                r.game_id,
                r.game_date.date(),
                r.team_id,
                r.opponent_team_id,
                r.wl,
                r.venue,
                r.pts,
                r.ast,
                r.reb,
                r.team_abbr,
                r.opponent_team_abbr,
            )
            for r in group.iloc[: request.limit].iloc[game_slice or slice(None)].itertuples()
        )
    elif request.calculation == "count":
        value = sample.performances
    elif request.calculation == "total":
        value = sample.total
    else:
        value = sample.average
    first = group.iloc[0]
    return PlayerRow(
        player_id=int(first.player_id),
        player_name=first.player_name,
        venue=first.venue if request.group_by == "player_venue" else None,
        sample=sample,
        game_ids=tuple(group.game_id),
        value=value,
    )


def _rank(rows: list[PlayerRow], descending: bool) -> list[PlayerRow]:
    ordered = sorted(rows, key=attrgetter("value"), reverse=descending)
    ranked = []
    for _, tied in groupby(ordered, key=attrgetter("value")):
        peers = list(tied)
        rank = len(ranked) + 1
        ranked.extend(replace(row, rank=rank, tied=len(peers)) for row in peers)
    return ranked


def _evaluate(
    request: PlayerGameRequest,
    season: PlayerSeason,
    *,
    drill: int | None = None,
    game_slice: slice | None = None,
) -> PlayerGameResult:
    try:
        matched = _select(request, season.rows)
    except ValueError as exc:
        raise EvidenceUnavailable(str(exc)) from exc
    sizes = matched.groupby("player_id").game_id.transform("size")
    qualified = matched[sizes.ge(request.minimum)]
    keys = ["player_id"]
    if request.group_by == "player_venue":
        keys.append("venue")
    rows = [_summarize(request, group, game_slice) for _, group in qualified.groupby(keys)]
    if request.rank:
        rows = _rank(rows, request.rank == "desc")
    elif request.player_ids:
        rows.sort(key=lambda r: request.player_ids.index(r.player_id))
    group_count = len(rows)
    if request.calculation != "games":
        rows = rows[: request.limit]
    if drill is not None:
        if not 0 <= drill < len(rows):
            raise IndexError("No such group")
        row = rows[drill]
        group = qualified[
            qualified.player_id.eq(row.player_id) & qualified.game_id.isin(row.game_ids)
        ]
        games = request.model_copy(update={"calculation": "games", "limit": None, "rank": None})
        rows = [replace(row, value=_summarize(games, group, game_slice).value)]
    return PlayerGameResult(
        request=request,
        generation=season.generation,
        cutoff=season.cutoff,
        matched=_sample(matched, request.metric),
        qualified=_sample(qualified, request.metric),
        group_count=group_count,
        rows=tuple(rows),
    )
