"""Select once, qualify, group, aggregate and rank before limiting a view."""

from dataclasses import replace
from itertools import groupby
from operator import attrgetter

import pandas as pd

from nbatools.data.data_source import data_generation_context
from nbatools.data.player_games import (
    EvidenceUnavailable,
    PlayerSeason,
    load_player_season,
    team_rows,
)
from nbatools.data.seasons import int_to_season
from nbatools.deadlines import remaining_query_work
from nbatools.engine.models import (
    Logic,
    PlayerGameRequest,
    PlayerGameResult,
    PlayerRow,
    Presence,
    Teams,
)
from nbatools.engine.selection import Selection, UnsupportedOperation
from nbatools.engine.summary import ATTEMPTS, games, number, prepare, result_value, sample

GROUP_FIELDS = {
    "player": "player_id",
    "team": "team_id",
    "opponent": "opponent_team_id",
    "outcome": "wl",
    "game": "game_id",
}
LABEL_FIELDS = {"player": "player_name", "team": "team_abbr", "opponent": "opponent_team_abbr"}


def _conditions(steps):
    for step in steps:
        yield step
        if isinstance(step, Logic):
            yield from _conditions(step.conditions)


def execute(
    request: PlayerGameRequest, *, drill: int | None = None, game_slice: slice | None = None
) -> PlayerGameResult:
    """Read only the pinned generation across the entire calculation."""
    with data_generation_context():
        start = int(request.season[:4])
        end = int((request.end_season or request.season)[:4])
        parts = []
        witnesses = []
        conditions = list(_conditions(request.steps))
        people = {step.player_id for step in conditions if isinstance(step, Presence)}
        missing_teams = set(request.team_ids or ()) | set(request.opponent_ids or ())
        for step in conditions:
            if isinstance(step, Teams):
                missing_teams.update(step.ids)
        missing_games = set(request.game_ids or ())
        for year in range(start, end + 1):
            remaining_query_work()
            part = load_player_season(int_to_season(year), request.season_type)
            rows = part.rows
            if missing_teams:
                missing_teams.difference_update(rows.team_id.unique())
            if missing_games:
                missing_games.difference_update(rows.game_id.unique())
            if request.subject == "team":
                parts.append(team_rows(rows))
                if people:
                    witnesses.append(rows[rows.player_id.isin(people)])
            elif request.player_ids:
                parts.append(rows[rows.player_id.isin(people.union(request.player_ids))])
            else:
                parts.append(rows)
        if missing_games or missing_teams:
            raise EvidenceUnavailable("Unknown team or game in this competition")
        combined = parts[0] if len(parts) == 1 else pd.concat(parts, ignore_index=True)
        source = pd.concat(witnesses, ignore_index=True) if witnesses else combined
        return _evaluate(
            request,
            replace(part, rows=combined),
            drill=drill,
            game_slice=game_slice,
            players=source,
        )


def _rank(rows: list[PlayerRow], descending: bool) -> list[PlayerRow]:
    ordered = sorted(
        [r for r in rows if r.value is not None], key=attrgetter("value"), reverse=descending
    )
    ranked = []
    for _, tied in groupby(ordered, key=attrgetter("value")):
        peers = list(tied)
        rank = len(ranked) + 1
        ranked.extend(replace(row, rank=rank, tied=len(peers)) for row in peers)
    return ranked + [r for r in rows if r.value is None]


def _groups(request, rows):
    if rows.empty:
        return
    if not request.groups:
        yield {}, rows
        return
    if "month" in request.groups:
        rows["month"] = rows.game_date.dt.strftime("%Y-%m")
    if "decade" in request.groups:
        rows["decade"] = rows.season.str[:3] + "0s"
    keys = [GROUP_FIELDS.get(k, k) for k in request.groups]
    grouped = rows.groupby(keys, dropna=False, observed=True)
    if grouped.ngroups > 5000:
        raise UnsupportedOperation("Too many groups. Narrow the subjects, dates or grouping.")
    for _, group in grouped:
        remaining_query_work()
        first = group.iloc[0]
        yield {k: number(first[c]) for k, c in zip(request.groups, keys)}, group


def _row(request, dimensions, group, game_slice):
    first = group.iloc[0]
    summary = sample(group, request.metric)
    label = " · ".join(
        str(first[LABEL_FIELDS[k]]) if k in LABEL_FIELDS else str(value)
        for k, value in dimensions.items()
    )
    value = result_value(request, group, summary, game_slice)
    return PlayerRow(
        player_id=dimensions.get("player"),
        player_name=first.player_name if "player" in dimensions else None,
        team_id=dimensions.get("team"),
        team_name=first.team_name if "team" in dimensions else None,
        venue=dimensions.get("venue"),
        group=dimensions,
        label=label or "All matches",
        sample=summary,
        game_ids=tuple(group.game_id),
        value=value,
        answer_value=None if isinstance(value, tuple) else value,
    )


def _evaluate(
    request: PlayerGameRequest,
    season: PlayerSeason,
    *,
    drill: int | None = None,
    game_slice: slice | None = None,
    players: pd.DataFrame | None = None,
) -> PlayerGameResult:
    selection = Selection(players if players is not None else season.rows)
    if request.end_date and request.end_date > season.cutoff:
        selection.uncertain = True
        selection.note(f"Only finals through {season.cutoff} are included.")
    if request.start_date and request.start_date > season.cutoff:
        raise EvidenceUnavailable("Requested dates follow the last available final")
    matched = selection.select(request, season.rows)
    prepare(request, matched)
    key = request.subject + "_id"
    # A minimum qualifies the subject before a split. For a season ranking
    # qualification is by subject-season, never by the entire career.
    grain = [key] + (["season"] if "season" in request.groups else [])
    by_subject = matched.groupby(grain)
    eligible = by_subject.game_id.transform("size").ge(request.minimum)
    if request.min_attempts:
        attempts = ATTEMPTS[request.metric]
        if matched[attempts].isna().any():
            raise EvidenceUnavailable("Incomplete attempts")
        eligible &= by_subject[attempts].transform("sum").ge(request.min_attempts)
    qualified = matched[eligible].copy()
    rows = []
    indices = {}
    for dimensions, group in _groups(request, qualified):
        row = _row(request, dimensions, group, game_slice)
        rows.append(row)
        if drill is not None:
            indices[tuple(dimensions.values())] = group.index
    if request.rank:
        rows = _rank(rows, request.rank == "desc")
        if selection.uncertain:
            selection.note("Ranks cover verified rows only. Missing games could change the order.")
    elif request.player_ids and "player" in request.groups:
        rows.sort(key=lambda r: request.player_ids.index(r.player_id))
    elif request.team_ids and "team" in request.groups:
        rows.sort(key=lambda r: request.team_ids.index(r.team_id))
    group_count = len(rows)
    if request.calculation != "games":
        rows = rows[: request.limit]
    if drill is not None:
        if not 0 <= drill < len(rows):
            raise IndexError("No such group")
        row = rows[drill]
        part = qualified.loc[indices[tuple(row.group.values())]]
        rows = [replace(row, value=games(part.iloc[game_slice or slice(None)]))]
    return PlayerGameResult(
        request,
        season.generation,
        season.cutoff,
        sample(matched, request.metric),
        sample(qualified, request.metric),
        group_count,
        tuple(rows),
        tuple(selection.notes),
        selection.excluded,
        not selection.uncertain,
    )
