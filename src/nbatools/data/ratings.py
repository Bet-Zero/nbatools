"""Match rates to either the entire recorded season or measured game possessions."""

import pandas as pd

from nbatools.data.data_source import data_exists
from nbatools.data.player_games import CoverageGap, team_rows
from nbatools.data.schemas import normalize_season_type
from nbatools.data.verified import read_csv

POSSESSION_BASIS = "Game possessions from NBA TeamGameLogs. Pace uses both sides per 48 minutes."
RATINGS = {"off_rating", "def_rating", "net_rating", "pace"}


def ratings(rows, season, kind):
    suffix = f"{season}_{normalize_season_type(kind)}.csv"
    game_path = f"raw/team_game_advanced/{suffix}"
    try:
        if data_exists(game_path):
            source = read_csv(game_path, dtype={"game_id": str})
            source["game_id"] = source.game_id.str.zfill(10)
            source["game_date"] = pd.to_datetime(source.game_date)
            keys = ["game_id", "team_id", "game_date", "wl", "season", "season_type"]
            if (
                len(source) != len(rows)
                or not (source.possessions.gt(0) & source.minutes.gt(0)).all()
            ):
                raise ValueError("Missing advanced team games")
            values = source[[*keys, "possessions", "minutes"]].rename(
                columns={"minutes": "elapsed"}
            )
            joined = rows.merge(values, on=keys, how="left", validate="one_to_one")
            opponents = values[["game_id", "team_id", "possessions"]].rename(
                columns={"team_id": "opponent_team_id", "possessions": "opp_possessions"}
            )
            joined = joined.merge(
                opponents, on=["game_id", "opponent_team_id"], how="left", validate="one_to_one"
            )
            if (
                joined[["possessions", "opp_possessions", "elapsed"]].isna().any().any()
                or not joined.groupby("game_id").elapsed.nunique().eq(1).all()
            ):
                raise ValueError("Unmatched advanced team games")
            return (
                joined,
                POSSESSION_BASIS,
            )
        source = read_csv(f"raw/team_season_advanced/{suffix}")
        if not source.season.eq(season).all() or not source.season_type.eq(kind).all():
            raise ValueError("Wrong season")
        source = source.set_index("team_id")
        if not source.index.is_unique:
            raise ValueError("Duplicate season ratings")
        result = rows.copy()
        for col in [*RATINGS, "games_played", "wins", "losses"]:
            result["season_" + col] = result.team_id.map(source[col])
        if (
            not result.groupby("team_id")
            .game_id.transform("size")
            .eq(result.season_games_played)
            .all()
        ):
            raise ValueError("Season games differ")
        if (
            not result.wl.eq("W")
            .groupby(result.team_id)
            .transform("sum")
            .eq(result.season_wins)
            .all()
        ):
            raise ValueError("Season wins differ")
        return result, "NBA season ratings cover complete team seasons only, at source precision."
    except (ValueError, KeyError, OSError, TypeError) as exc:
        raise CoverageGap(
            f"Team ratings and possessions are unverified for {season} {kind}."
        ) from exc


def rating_value(rows, metric):
    if rows.empty:
        return None, None, None
    if "possessions" not in rows or rows.possessions.isna().any():
        if "season_games_played" not in rows or rows.season_games_played.isna().any():
            return None, None, None
        if (
            rows.team_id.nunique() != 1
            or rows.season.nunique() != 1
            or len(rows) != rows.season_games_played.iat[0]
        ):
            return None, None, None
        value = rows["season_" + metric].iat[0]
        return (float(value) if pd.notna(value) else None), None, None
    own, other = int(rows.possessions.sum()), int(rows.opp_possessions.sum())
    scored, allowed = int(rows.pts.sum()), int(rows.opp_pts.sum())
    return possession_rate(metric, own, other, scored, allowed, float(rows.elapsed.sum()))


def possession_rate(metric, own, other, scored, allowed, minutes):
    """Compute one exact group or parallel group totals on the same basis."""
    if metric == "pace":
        return 24 * (own + other) / minutes, (own + other) / 2, minutes
    if metric == "off_rating":
        return 100 * scored / own, scored, own
    if metric == "def_rating":
        return 100 * allowed / other, allowed, other
    return 100 * (scored * other - allowed * own) / (own * other), None, None


def attach_game_clocks(players, season, kind, *, optional=False):
    """Use five players times the verified duration, never the sum of rounded logs."""
    suffix = f"{season}_{normalize_season_type(kind)}.csv"
    if not data_exists(f"raw/team_game_advanced/{suffix}"):
        return (
            players,
            "Team minutes use reported box totals where a verified clock is unavailable.",
        )
    try:
        sides, _ = ratings(team_rows(players), season, kind)
    except CoverageGap:
        if not optional:
            raise
        # Ancillary time in a team box must never prevent a count, score
        # or record. Withhold it identically on the board and in the drill.
        return (
            players.assign(team_minutes=float("nan"), opp_minutes=float("nan")),
            "Unverified team minutes are omitted from supporting totals.",
        )
    keys = ["game_id", "team_id"]
    context = sides[[*keys, "possessions", "opp_possessions", "elapsed"]]
    rows = players.merge(context, on=keys, how="left", validate="many_to_one")
    rows["team_minutes"] = rows["opp_minutes"] = 5 * rows.elapsed
    return rows, "Team minutes use five times the verified game duration."


def precise_player_clocks(rows):
    """Qualify reported NBA PlayerGameLogs ticks against independent game durations.

    Use only on the current slice, whose source retains fractional player minutes.
    A matching sum cannot resolve a rounded zero or override a scorer clock.
    """
    ticks = rows.reported_minutes * 600
    keys = [rows.game_id, rows.team_id]
    valid_tick = ticks.sub(ticks.round()).abs().le(1e-7) & ticks.between(
        0, rows.elapsed * 600 + 1e-7
    )
    side = ticks.round().groupby(keys).transform("sum")
    matches = valid_tick & side.eq((rows.elapsed * 3000).round())
    pair = (
        matches.groupby(rows.game_id).transform("all")
        & rows.groupby("game_id").team_id.transform("nunique").eq(2)
        & rows.groupby("game_id").elapsed.transform("nunique").eq(1)
    )
    precise = pair & rows.reported_minutes.gt(0) & rows.exact_minutes.isna()
    if not precise.any():
        return rows, False
    values = rows.exact_minutes.where(~precise, ticks.round() / 600)
    return rows.assign(exact_minutes=values, minutes=values.fillna(rows.minutes)), True
