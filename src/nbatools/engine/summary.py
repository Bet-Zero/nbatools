"""Summarize selected rows without depending on the visible page or display precision."""

from typing import get_args

import numpy as np
import pandas as pd

from nbatools.data.basketball import SERIES
from nbatools.data.identity.alignment import historical_alignment
from nbatools.data.player_games import BOX, EvidenceUnavailable
from nbatools.data.ratings import RATINGS, rating_value
from nbatools.data.seasons import int_to_season
from nbatools.engine.models import Advanced, Game, PlayerGameRequest, Sample, Shooting
from nbatools.engine.selection import UnsupportedOperation, measure
from nbatools.statistics.aggregate_metrics import shooting_basis
from nbatools.statistics.player_advanced_metrics import ADVANCED_INPUTS, advanced_basis
from nbatools.statistics.playoffs import appearance_runs

SHOTS = set(get_args(Shooting))
ADVANCED = set(get_args(Advanced))
RATES = SHOTS | ADVANCED | {"win_pct"}
INDEPENDENT = {
    *SERIES,
    "appearances",
    "drought",
    "count",
    "games",
    "record",
    "wins",
    "losses",
    "distinct_games",
    "distinct_players",
    "team_games",
}
ATTEMPTS = {"fg_pct": "fga", "efg_pct": "fga", "ft_pct": "fta", "fg3_pct": "fg3a"}
LABELS = {
    "pts": "PPG",
    "ast": "APG",
    "reb": "RPG",
    "blk": "BPG",
    "stl": "SPG",
    "minutes": "MPG",
    "tov": "TOV/G",
    "fg_pct": "FG%",
    "fg3_pct": "3P%",
    "ft_pct": "FT%",
    "efg_pct": "eFG%",
    "ts_pct": "TS%",
    "win_pct": "Win %",
}


def unit(request: PlayerGameRequest) -> str:
    metric, calc = request.metric, request.calculation
    if request.period and calc in ("games", "count"):
        return "periods"
    if request.period and calc == "average" and metric not in RATES:
        return f"{metric.upper()} / {request.period}"
    if request.sequence == "run_count":
        return "runs"
    if calc in ("games", "count") and request.subject not in request.groups:
        return "performances" if request.subject == "player" else "team games"
    if calc in INDEPENDENT:
        return {
            "games": "games",
            "count": "games",
            "record": "W–L",
            "distinct_games": "NBA games",
            "distinct_players": "players",
            "team_games": "team games",
        }.get(calc, calc)
    if metric in RATINGS:
        return "possessions / 48 min" if metric == "pace" else "points / 100 possessions"
    if metric in RATES:
        return LABELS.get(metric, metric.upper().replace("_PCT", "%"))
    if calc == "average":
        return LABELS.get(metric, metric.upper().replace("_", " ") + "/G")
    return metric.upper().replace("_", " ")


def prepare(request: PlayerGameRequest, rows: pd.DataFrame):
    stat, calc = request.metric, request.calculation
    if request.min_attempts and stat not in ATTEMPTS:
        raise UnsupportedOperation("Select a shooting rate with an attempt basis.")
    if stat in RATINGS and calc not in INDEPENDENT:
        if request.subject != "team" or calc not in ("average", "rate"):
            raise UnsupportedOperation("Use team rate for ratings and pace.")
        return
    if calc == "rate" and stat not in RATES:
        raise UnsupportedOperation("Choose a rate metric.")
    if stat in RATES and calc == "total":
        raise UnsupportedOperation("Rates cannot be added. Choose rate or average.")
    if calc not in INDEPENDENT:
        if request.subject == "team" and stat in ADVANCED:
            raise UnsupportedOperation("This measure requires player and team boxes.")
        if stat in ADVANCED:
            if calc in ("high", "low"):
                raise UnsupportedOperation("Use a grouped rate for advanced metrics.")
            if rows[list(ADVANCED_INPUTS[stat])].isna().any().any():
                raise EvidenceUnavailable("Unqualified advanced rate inputs")
        else:
            if stat not in rows:
                rows[stat] = measure(rows, stat)
            if stat not in RATES and rows[stat].isna().any():
                raise EvidenceUnavailable(f"Missing {stat} inputs")


def number(value):
    if pd.isna(value):
        return None
    return value.item() if isinstance(value, np.generic) else value


def sample(rows: pd.DataFrame, metric: str) -> Sample:
    n = len(rows)
    columns = list(
        dict.fromkeys(
            k
            for k in (
                *BOX,
                "margin",
                "opp_pts",
                "combined_pts",
                metric,
                *ADVANCED_INPUTS.get(metric, ()),
            )
            if k in rows and k not in RATES
        )
    )
    if n:
        values = rows[columns].to_numpy(dtype=float, na_value=np.nan).sum(axis=0)
        totals = {
            k: None if np.isnan(v) else int(v) if v.is_integer() else float(v)
            for k, v in zip(columns, values)
        }
    else:
        totals = dict.fromkeys(columns, 0)
    players = rows.player_id.nunique() if "player_id" in rows else 0
    sides = (
        rows.drop_duplicates(["game_id", "team_id"]) if "team_id" in rows and players > 1 else rows
    )
    wins = int(sides.wl.eq("W").sum()) if "wl" in sides else 0
    losses = int(sides.wl.eq("L").sum()) if "wl" in sides else 0
    side_measures = {
        "margin",
        "abs_margin",
        "combined_pts",
        "opp_pts",
        "rest",
        "rest_advantage",
        "overtimes",
    }
    if len(sides) != n:
        for field in side_measures.intersection(totals):
            totals[field] = number(sides[field].sum(min_count=len(sides)))
    total = totals.get(metric)
    numerator = denominator = None
    divisor = len(sides) if metric in side_measures else n
    average = total / divisor if divisor and total is not None else None
    if metric == "game_score" and total is not None and n:
        tenths = int(np.rint(rows[metric].to_numpy() * 10).sum())
        total = totals[metric] = tenths / 10
        average = tenths / (10 * n)
    if metric in RATINGS:
        average, numerator, denominator = rating_value(rows, metric)
    if metric in RATES:
        if metric in SHOTS:
            numerator, denominator = shooting_basis(totals, metric)
        elif metric in ADVANCED:
            numerator, denominator = advanced_basis(totals, metric)
        else:
            numerator, denominator = wins, wins + losses
        if numerator is not None and denominator and denominator > 0:
            average = numerator / denominator * (100 if metric in ADVANCED else 1)
            if metric == "ts_pct":
                average = 25 * numerator / (50 * totals["fga"] + 22 * totals["fta"])
    return Sample(
        n,
        players,
        total,
        average,
        rows.game_date.min().date() if n else None,
        rows.game_date.max().date() if n else None,
        rows.game_id.nunique(),
        len(sides),
        wins,
        losses,
        numerator,
        denominator,
        totals,
        rows.team_id.nunique() if "team_id" in rows else 0,
    )


def games(group: pd.DataFrame) -> tuple[Game, ...]:
    columns = [
        k
        for k in (
            *BOX,
            "margin",
            "opp_pts",
            "team_pts",
            "combined_pts",
            "abs_margin",
            "rest",
            "rest_advantage",
            "overtimes",
            "role",
            "series_game",
            "round",
            "pregame_pct",
            "standing_pct",
            "network",
            "possessions",
            "opp_possessions",
            "elapsed",
            "experience_years",
            "rookie",
            "position",
            "conference",
            "division",
            "opp_conference",
            "opp_division",
            *SHOTS,
            "triple_double",
            "double_double",
            "game_score",
        )
        if k in group
    ]
    return tuple(
        Game(
            r.game_id,
            r.game_date.date(),
            r.team_id,
            r.opponent_team_id,
            r.wl,
            r.venue,
            number(r.pts),
            number(r.ast),
            number(r.reb),
            r.team_abbr,
            r.opponent_team_abbr,
            getattr(r, "player_id", None),
            getattr(r, "player_name", None),
            {k: number(getattr(r, k)) for k in columns},
        )
        for r in group.itertuples()
    )


def result_value(
    request: PlayerGameRequest, group: pd.DataFrame, summary: Sample, game_slice: slice | None
):
    calc = request.calculation
    if calc == "appearances":
        return group.season.nunique()
    if calc == "drought":
        if request.subject != "team" or group.team_id.nunique() != 1:
            raise UnsupportedOperation("Droughts require one team per group.")
        team = int(group.team_id.iloc[0])
        years = range(int(request.season[:4]), int((request.end_season or request.season)[:4]) + 1)
        played = [int_to_season(y) for y in years if team in historical_alignment(int_to_season(y))]
        return appearance_runs(sorted(group.season.unique()), played)["longest_drought"]
    if calc in SERIES:
        completed = group[group.series_won | group.series_lost]
        if calc in ("titles", "series_wins"):
            completed = completed[completed.series_won]
        elif calc == "series_losses":
            completed = completed[completed.series_lost]
        if calc == "titles":
            completed = completed[completed["round"].eq("Finals")]
        return completed.series.nunique()
    if calc == "games":
        return games(group.iloc[: request.limit].iloc[game_slice or slice(None)])
    if calc in ("high", "low"):
        values = group[request.metric]
        return number(values.max() if calc == "high" else values.min())
    if calc == "record":
        return summary.wins / summary.team_games if summary.team_games else None
    return {
        "average": summary.average,
        "rate": summary.average,
        "total": summary.total,
        "wins": summary.wins,
        "losses": summary.losses,
        "count": summary.performances,
        "distinct_games": summary.games,
        "team_games": summary.team_games,
        "distinct_players": summary.players,
    }[calc]
