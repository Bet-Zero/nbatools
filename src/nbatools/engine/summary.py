"""Summarize selected rows without depending on the visible page or display precision."""

from dataclasses import replace
from typing import get_args

import numpy as np
import pandas as pd

from nbatools.data.basketball import SERIES
from nbatools.data.identity.alignment import historical_alignment
from nbatools.data.period_samples import credit_limits
from nbatools.data.player_games import BOX, CoverageGap
from nbatools.data.ratings import RATINGS, rating_value
from nbatools.data.seasons import int_to_season
from nbatools.engine.models import Advanced, Game, PlayerGameRequest, Sample, Shooting
from nbatools.engine.selection import UnsupportedOperation, measure
from nbatools.statistics.aggregate_metrics import METRIC_DESCRIPTORS, shooting_basis
from nbatools.statistics.player_advanced_metrics import (
    ADVANCED_INPUTS,
    advanced_measure,
    advanced_rates,
)
from nbatools.statistics.playoffs import appearance_runs
from nbatools.statistics.studies import SCORE_STATES

SHOTS = set(get_args(Shooting))
ADVANCED = set(get_args(Advanced))
RATES = SHOTS | ADVANCED | {"win_pct"}
WIN_CONTEXT = {"standing_pct": "Standings win %", "pregame_pct": "Pregame win %"}
CONTEXT_UNITS = {
    **WIN_CONTEXT,
    **SCORE_STATES,
    "previous_margin": "Previous team scoring margin",
    "rest": "Days of rest",
    "rest_advantage": "Rest advantage (days)",
    "experience_years": "Years of service",
}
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
ATTEMPTS = {
    "fta_rate": "fga",
    "fg_pct": "fga",
    "efg_pct": "fga",
    "ft_pct": "fta",
    "fg3_pct": "fg3a",
}
LABELS = {
    "pts": "PPG",
    "ast": "APG",
    "reb": "RPG",
    "blk": "BPG",
    "stl": "SPG",
    "minutes": "MPG",
    "tov": "TOV/G",
    "fta_rate": "FTA / FGA",
    "fg_pct": "FG%",
    "fg3_pct": "3P%",
    "ft_pct": "FT%",
    "efg_pct": "eFG%",
    "ts_pct": "TS%",
    "win_pct": "Win %",
}


def unit(request: PlayerGameRequest) -> str:
    metric, calc = request.metric, request.calculation
    if request.matchup and request.matchup.kind == "frequency":
        return "Win rate" if request.matchup.denominator == "eligible" else "Share of finals"
    if metric in CONTEXT_UNITS and calc not in INDEPENDENT:
        return CONTEXT_UNITS[metric]
    if request.basis == "clutch" and calc in ("games", "count"):
        return "games with credited actions"
    if request.basis == "on_off" and calc == "total":
        return "minutes" if metric == "minutes" else "points"
    if request.period == "OT" and calc in ("games", "count"):
        return "overtime games"
    if request.period == "OT" and calc == "average" and metric not in RATES:
        return f"{metric.upper()} / overtime game"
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
            "drought": "seasons",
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
    if (stat in SCORE_STATES or stat == "previous_margin") and calc not in INDEPENDENT:
        signed_total = stat in SCORE_STATES and stat.endswith("_margin") and calc == "total"
        if (not signed_total and calc not in ("average", "high", "low")) or (
            request.subject == "player" and "player" not in request.groups
        ):
            raise UnsupportedOperation(
                "Use an average, high or low by team or participating player. "
                "Only signed checkpoint margins can be summed."
            )
    if request.min_attempts and stat not in ATTEMPTS:
        raise UnsupportedOperation("Select a shooting rate with an attempt basis.")
    if stat in WIN_CONTEXT and calc in ("total", "rate"):
        raise UnsupportedOperation(
            "Use an average, high or low for standings or pregame win percentages."
        )
    if stat in RATINGS and calc not in INDEPENDENT:
        if request.subject != "team" or calc not in ("average", "rate", "high", "low"):
            raise UnsupportedOperation("Use a team rate or game high or low for ratings and pace.")
        if calc in ("high", "low"):
            rows[stat] = measure(rows, stat)
        return
    if calc == "rate" and stat not in RATES:
        raise UnsupportedOperation("Choose a rate metric.")
    if stat in RATES and calc == "total":
        raise UnsupportedOperation("Rates cannot be added. Choose rate or average.")
    if calc not in INDEPENDENT:
        if request.subject == "team" and stat in ADVANCED:
            raise UnsupportedOperation("This measure requires player and team boxes.")
        if stat in ADVANCED:
            if rows[list(ADVANCED_INPUTS[stat])].isna().any().any():
                if stat == "usg_pct" and rows.team_tov.isna().any():
                    raise CoverageGap(
                        "Usage rate requires verified team turnovers for every game. "
                        "They are unavailable for part of this sample."
                    )
                raise CoverageGap(
                    "The advanced rate needs a complete set of matching team and player inputs."
                )
            if calc in ("high", "low"):
                rows[stat] = measure(rows, stat)
        else:
            if stat not in rows:
                rows[stat] = measure(rows, stat)
            if request.period:
                # Legacy pooled or extreme calculations have no equivalent
                # proof. Distinguish an unknown input from a known 0/0.
                if (
                    stat in SHOTS
                    and rows[list(METRIC_DESCRIPTORS[stat].required_columns)].isna().any().any()
                ):
                    raise CoverageGap(
                        "An unresolved period credit can change this rate. Group by player "
                        "or team and choose a rate to inspect the possible values."
                    )
                if calc in ("high", "low") and stat not in SHOTS and rows[stat].isna().any():
                    raise CoverageGap("An unresolved period credit can change this extreme.")
            if stat not in RATES and rows[stat].isna().any():
                if stat == "tov" and request.subject == "team":
                    raise CoverageGap("Team turnovers are unqualified for this sample.")
                raise CoverageGap(f"Missing {stat} inputs for one or more selected games.")


def number(value):
    if pd.isna(value):
        return None
    return value.item() if isinstance(value, np.generic) else value


def measurement(metric, totals, divisor, wins, losses, *, partial=False):
    """Aggregate a metric at source precision for one sample or a batch of groups."""
    total = totals.get(metric)
    average = numerator = denominator = None
    if metric in ADVANCED:
        if isinstance(divisor, np.ndarray):
            average = advanced_rates(totals, metric)
        else:
            average, numerator, denominator = advanced_measure(totals, metric)
    elif metric in RATES:
        if metric in SHOTS:
            numerator, denominator = shooting_basis(totals, metric, partial=partial)
        else:
            numerator, denominator = wins, wins + losses
        num, den = numerator, denominator
        if metric == "ts_pct" and num is not None and den is not None:
            num, den = 25 * num, 50 * totals["fga"] + 22 * totals["fta"]
        if isinstance(den, np.ndarray):
            average = np.divide(num, den, out=np.full(len(den), np.nan), where=den > 0)
        elif num is not None and den and den > 0:
            average = num / den
    elif total is not None and (isinstance(divisor, np.ndarray) or divisor):
        scale = {"minutes": 600, "game_score": 10}.get(metric, 1)
        if scale == 1:
            average = total / divisor
        else:
            ticks = (
                np.rint(total * scale) if isinstance(total, np.ndarray) else round(total * scale)
            )
            total = ticks / scale
            average = ticks / (scale * divisor)
    return total, average, numerator, denominator


def sample(rows: pd.DataFrame, metric: str) -> Sample:
    n = len(rows)
    columns = list(
        dict.fromkeys(
            k
            for k in (
                *BOX,
                "clutch_events",
                "margin",
                "opp_pts",
                "combined_pts",
                metric,
                *ADVANCED_INPUTS.get(metric, ()),
            )
            if k in rows and k not in RATES and k not in RATINGS and k not in WIN_CONTEXT
        )
    )
    if n:
        # Keep memory proportional to a column for multi-decade samples.
        if n > 10000:
            values = (float(rows[k].to_numpy(dtype=float, na_value=np.nan).sum()) for k in columns)
        else:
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
        if "team_id" in rows and (players > 1 or "presence_state" in rows)
        else rows
    )
    wins = int(sides.wl.eq("W").sum()) if "wl" in sides else 0
    losses = int(sides.wl.eq("L").sum()) if "wl" in sides else 0
    side_measures = {
        "margin",
        "abs_margin",
        "final_margin",
        "final_abs_margin",
        "combined_pts",
        "opp_pts",
        "rest",
        "rest_advantage",
        "overtimes",
        *SCORE_STATES,
        "previous_margin",
    }
    if len(sides) != n:
        for field in side_measures.intersection(totals):
            totals[field] = number(sides[field].sum(min_count=len(sides)))
    divisor = len(sides) if metric in side_measures else n
    if metric == "combined_pts" and n and sides.game_id.duplicated().any():
        # Both perspectives contain the entire score. Keep both for
        # inspection, but count the combined value once per NBA game.
        games = sides.drop_duplicates("game_id")
        divisor = len(games)
        totals[metric] = number(games[metric].sum(min_count=divisor))
    total, average, numerator, denominator = measurement(
        metric, totals, divisor, wins, losses, partial="period" in rows
    )
    if metric in WIN_CONTEXT and metric in sides and n:
        # These values describe the team at a point in time. Average them
        # once per team-game even when several of its players qualify.
        average = number(sides[metric].to_numpy(dtype=np.longdouble, na_value=np.nan).mean())
        if average is not None:
            average = float(average)
    if total is not None:
        totals[metric] = total
    if metric in RATINGS and "player_id" not in rows:
        average, numerator, denominator = rating_value(rows, metric)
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


def shooting_line(totals):
    """Pooled fractions from the required credits, separately for each measure."""
    return {
        k: measurement(k, totals, 1, 0, 0)[1]
        for k in sorted(SHOTS)
        if all(totals.get(c) is not None for c in METRIC_DESCRIPTORS[k].required_columns)
    }


def drill_games(request, group, game_slice):
    visible = group.iloc[game_slice or slice(None)]
    records = games(visible)
    if (
        request.calculation not in ("average", "rate", "total", "record")
        and not hasattr(request, "analysis")
        or request.period
        or request.sequence
        or request.basis != "game"
        or request.groups != (request.subject,)
        or len(group) > 1500
        or group.game_id.duplicated().any()
    ):
        return records
    ordered = group.sort_values(["game_date", "game_id"]).set_index("game_id")
    # Compute complete windows before slicing, including windows crossing a
    # page boundary. A shotless game counts toward five but adds no attempts.
    fields = [k for k in BOX if k in ordered]
    window = ordered[fields].rolling(5, min_periods=5).sum()
    totals = {k: window[k].to_numpy() for k in fields}
    size = np.full(len(window), 5)
    averages = {k: measurement(k, totals, size, 0, 0)[1] for k in fields} | shooting_line(totals)

    def enriched(game):
        index = window.index.get_loc(game.game_id)
        points = {"rolling5_" + k: number(v[index]) for k, v in averages.items()}
        return replace(game, stats=game.stats | shooting_line(game.stats) | points)

    return tuple(map(enriched, records))


def games(group: pd.DataFrame) -> tuple[Game, ...]:
    columns = [
        k
        for k in (
            *BOX,
            "margin",
            "season",
            "presence_state",
            "clock_ranges",
            "clutch_events",
            "assisted_fgm",
            "assisted_pts",
            "opp_pts",
            "team_pts",
            "combined_pts",
            "abs_margin",
            "final_margin",
            "final_abs_margin",
            "final_team_pts",
            "final_opp_pts",
            "game_pts",
            "period",
            "period_result",
            "rest",
            "rest_advantage",
            "overtimes",
            "arena",
            "weekday",
            "calendar_day",
            "calendar_month",
            "previous_result",
            "previous_venue",
            "previous_margin",
            "day_type",
            "cup_stage",
            "all_star",
            *SCORE_STATES,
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
    if "period" in group:
        # Keep unknown credits null in every log. The optional bounds
        # are constraints on that record, never new observed box scores.
        limits = {}
        for stat in BOX:
            low, high = credit_limits(stat)
            if low in group and group[stat].isna().any():
                for k, source in (("min", low), ("max", high)):
                    limits[stat + "_" + k] = group[source].where(group[stat].isna())
        if limits:
            group = group.assign(**limits)
            columns.extend(limits)
    return tuple(
        Game(
            r.game_id,
            r.game_date.date(),
            r.team_id,
            r.opponent_team_id,
            r.wl,
            r.venue,
            number(getattr(r, "pts", None)),
            number(getattr(r, "ast", None)),
            number(getattr(r, "reb", None)),
            r.team_abbr,
            r.opponent_team_abbr,
            getattr(r, "player_id", None),
            getattr(r, "player_name", None),
            {k: number(getattr(r, k)) for k in columns},
        )
        for r in group.itertuples()
    )


def drought(request, team, seasons):
    years = range(int(request.season[:4]), int((request.end_season or request.season)[:4]) + 1)
    played = [int_to_season(y) for y in years if team in historical_alignment(int_to_season(y))]
    return appearance_runs(sorted(seasons), played)


def result_value(
    request: PlayerGameRequest, group: pd.DataFrame, summary: Sample, game_slice: slice | None
):
    calc = request.calculation
    if calc == "appearances":
        return len(group.drop_duplicates([request.subject + "_id", "season"]))
    if calc == "drought":
        return drought(request, int(group.team_id.iat[0]), group.season.unique())["longest_drought"]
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
