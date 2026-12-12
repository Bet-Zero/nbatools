"""Summarize selected rows without depending on the visible page or display precision."""

from typing import get_args

import numpy as np
import pandas as pd

from nbatools.data.player_games import BOX, EvidenceUnavailable
from nbatools.engine.models import Advanced, Game, PlayerGameRequest, Sample, Shooting
from nbatools.engine.selection import UnsupportedOperation, measure
from nbatools.statistics.aggregate_metrics import shooting_basis
from nbatools.statistics.player_advanced_metrics import ADVANCED_INPUTS, advanced_basis

SHOTS = set(get_args(Shooting))
ADVANCED = set(get_args(Advanced))
RATES = SHOTS | ADVANCED | {"win_pct"}
INDEPENDENT = {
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
    if calc in INDEPENDENT:
        return {
            "games": "games",
            "count": "games",
            "record": "W–L",
            "distinct_games": "NBA games",
            "distinct_players": "players",
            "team_games": "team games",
        }.get(calc, calc)
    if metric in RATES:
        return LABELS.get(metric, metric.upper().replace("_PCT", "%"))
    if calc == "average":
        return LABELS.get(metric, metric.upper().replace("_", " ") + "/G")
    return metric.upper().replace("_", " ")


def prepare(request: PlayerGameRequest, rows: pd.DataFrame):
    stat, calc = request.metric, request.calculation
    if calc == "rate" and stat not in RATES:
        raise UnsupportedOperation("Choose a rate metric.")
    if stat in RATES and calc == "total":
        raise UnsupportedOperation("Rates cannot be added. Choose rate or average.")
    if request.min_attempts and stat not in ATTEMPTS:
        raise UnsupportedOperation("Select a shooting rate with an attempt basis.")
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
        rows.drop_duplicates(["game_id", "team_id"])
        if "team_id" in rows and "player_id" in rows
        else rows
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
    )


def games(group: pd.DataFrame) -> tuple[Game, ...]:
    columns = [
        k
        for k in (
            *BOX,
            "margin",
            "opp_pts",
            "team_pts",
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
