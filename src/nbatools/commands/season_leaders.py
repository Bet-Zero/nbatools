from __future__ import annotations

import math
import unicodedata
from pathlib import Path

import pandas as pd

from nbatools.commands._player_identity import canonicalize_player_names
from nbatools.commands._seasons import resolve_seasons
from nbatools.commands._single_season_boards import best_single_seasons
from nbatools.commands.data_utils import (
    build_role_filter_coverage_note,
    exact_coverage_failure,
    load_player_game_starter_roles_for_seasons,
    safe_divide,
    select_player_clutch_stats_for_base,
    team_value_mask,
)
from nbatools.commands.freshness import compute_current_through, compute_current_through_for_seasons
from nbatools.commands.playoff_history import (
    apply_series_situation_filter,
    series_situation_label,
)
from nbatools.commands.structured_results import LeaderboardResult, NoResult
from nbatools.data_source import data_exists, data_prefetch, data_read_csv

ALLOWED_STATS = {
    "pts": "pts_per_game",
    "points": "pts_per_game",
    "scoring": "pts_per_game",
    "ppg": "pts_per_game",
    "points per game": "pts_per_game",
    "pts_per_game": "pts_per_game",
    "reb": "reb_per_game",
    "rebound": "reb_per_game",
    "rebounds": "reb_per_game",
    "rpg": "reb_per_game",
    "rebounds per game": "reb_per_game",
    "reb_per_game": "reb_per_game",
    "oreb": "oreb_per_game",
    "offensive rebound": "oreb_per_game",
    "offensive rebounds": "oreb_per_game",
    "offensive rebounds per game": "oreb_per_game",
    "oreb_per_game": "oreb_per_game",
    "dreb": "dreb_per_game",
    "defensive rebound": "dreb_per_game",
    "defensive rebounds": "dreb_per_game",
    "defensive rebounds per game": "dreb_per_game",
    "dreb_per_game": "dreb_per_game",
    "ast": "ast_per_game",
    "assist": "ast_per_game",
    "assists": "ast_per_game",
    "apg": "ast_per_game",
    "assists per game": "ast_per_game",
    "ast_per_game": "ast_per_game",
    "stl": "stl_per_game",
    "steal": "stl_per_game",
    "steals": "stl_per_game",
    "spg": "stl_per_game",
    "steals per game": "stl_per_game",
    "stl_per_game": "stl_per_game",
    "blk": "blk_per_game",
    "block": "blk_per_game",
    "blocks": "blk_per_game",
    "bpg": "blk_per_game",
    "blocks per game": "blk_per_game",
    "blk_per_game": "blk_per_game",
    "tov": "tov_per_game",
    "turnover": "tov_per_game",
    "turnovers": "tov_per_game",
    "turnovers per game": "tov_per_game",
    "tov_per_game": "tov_per_game",
    "pf": "pf_total",
    "personal foul": "pf_total",
    "personal fouls": "pf_total",
    "foul": "pf_total",
    "fouls": "pf_total",
    "pf_total": "pf_total",
    "minutes": "minutes_total",
    "min": "minutes_total",
    "minutes_total": "minutes_total",
    "fgm": "fgm_total",
    "field goal made": "fgm_total",
    "field goals made": "fgm_total",
    "fgm_total": "fgm_total",
    "fga": "fga_total",
    "field goal attempted": "fga_total",
    "field goal attempts": "fga_total",
    "field goals attempted": "fga_total",
    "fga_total": "fga_total",
    "fg3a": "fg3a_total",
    "3pa": "fg3a_total",
    "three pointer attempted": "fg3a_total",
    "three pointer attempts": "fg3a_total",
    "three pointers attempted": "fg3a_total",
    "three-pointer attempted": "fg3a_total",
    "three-pointer attempts": "fg3a_total",
    "three-pointers attempted": "fg3a_total",
    "three point attempts": "fg3a_total",
    "three-point attempts": "fg3a_total",
    "three point attempted": "fg3a_total",
    "three-point attempted": "fg3a_total",
    "threes attempted": "fg3a_total",
    "fg3a_total": "fg3a_total",
    "ftm": "ftm_total",
    "free throw made": "ftm_total",
    "free throws made": "ftm_total",
    "ftm_total": "ftm_total",
    "fta": "fta_total",
    "free throw attempted": "fta_total",
    "free throw attempts": "fta_total",
    "free throws attempted": "fta_total",
    "fta_total": "fta_total",
    "plus_minus": "plus_minus_per_game",
    "plus minus": "plus_minus_per_game",
    "plus/minus": "plus_minus_per_game",
    "+/-": "plus_minus_per_game",
    "plus_minus_per_game": "plus_minus_per_game",
    "fg3m": "fg3m_per_game",
    "3pm": "fg3m_per_game",
    "threes": "fg3m_per_game",
    "threes made": "fg3m_per_game",
    "three pointers made": "fg3m_per_game",
    "three-point makes": "fg3m_per_game",
    "3 pointers made": "fg3m_per_game",
    "3-pointers made": "fg3m_per_game",
    "fg3m_per_game": "fg3m_per_game",
    "fg_pct": "fg_pct",
    "field goal percentage": "fg_pct",
    "field goal %": "fg_pct",
    "fg3_pct": "fg3_pct",
    "3pt_pct": "fg3_pct",
    "3p_pct": "fg3_pct",
    "three point percentage": "fg3_pct",
    "three-point percentage": "fg3_pct",
    "three point %": "fg3_pct",
    "three-point %": "fg3_pct",
    "ft_pct": "ft_pct",
    "free throw percentage": "ft_pct",
    "free throw %": "ft_pct",
    "efg": "efg_pct",
    "efg_pct": "efg_pct",
    "effective fg": "efg_pct",
    "effective field goal": "efg_pct",
    "effective field goal percentage": "efg_pct",
    "effective field goal %": "efg_pct",
    "ts": "ts_pct",
    "ts_pct": "ts_pct",
    "true shooting": "ts_pct",
    "true shooting percentage": "ts_pct",
    "true shooting %": "ts_pct",
    "net_rating": "net_rating",
    "off_rating": "off_rating",
    "def_rating": "def_rating",
    "games": "games_played",
    "games_played": "games_played",
    "win_pct": "win_pct",
    "games_20p": "games_20p",
    "20 point games": "games_20p",
    "20-point games": "games_20p",
    "games_30p": "games_30p",
    "30 point games": "games_30p",
    "30-point games": "games_30p",
    "games_40p": "games_40p",
    "40 point games": "games_40p",
    "40-point games": "games_40p",
    "games_10r": "games_10r",
    "10 rebound games": "games_10r",
    "10-rebound games": "games_10r",
    "double digit rebound games": "games_10r",
    "games_10a": "games_10a",
    "10 assist games": "games_10a",
    "10-assist games": "games_10a",
    "double digit assist games": "games_10a",
    # Game-log-derived advanced metrics
    "usage": "usg_pct",
    "usage_rate": "usg_pct",
    "usage rate": "usg_pct",
    "usage %": "usg_pct",
    "usage percentage": "usg_pct",
    "usg": "usg_pct",
    "usg_pct": "usg_pct",
    "usg%": "usg_pct",
    "assist percentage": "ast_pct",
    "assist %": "ast_pct",
    "ast%": "ast_pct",
    "ast_pct": "ast_pct",
    "rebound percentage": "reb_pct",
    "rebound %": "reb_pct",
    "reb%": "reb_pct",
    "reb_pct": "reb_pct",
    "turnover percentage": "tov_pct",
    "turnover %": "tov_pct",
    "turnover rate": "tov_pct",
    "tov%": "tov_pct",
    "tov_pct": "tov_pct",
}

# The other aggregation of each additive count, by its column name, so a
# question that asks for it ("total rebounds leaders", "personal fouls per game
# leaders") ranks that column rather than being refused. Percentages and rates
# have no such sibling: a season total of a percentage is not a statistic.
_ADDITIVE_COLUMNS = {
    column
    for column in ALLOWED_STATS.values()
    if column.endswith(("_per_game", "_total")) and not column.startswith("games")
}
for _column in sorted(_ADDITIVE_COLUMNS):
    _base = _column.removesuffix("_per_game").removesuffix("_total")
    for _sibling in (f"{_base}_per_game", f"{_base}_total"):
        ALLOWED_STATS.setdefault(_sibling, _sibling)
del _column, _base, _sibling


def _fill_aggregation_siblings(df: pd.DataFrame) -> pd.DataFrame:
    """Derive the missing per-game or total column of each additive count."""
    for column in sorted(_ADDITIVE_COLUMNS):
        base = column.removesuffix("_per_game").removesuffix("_total")
        total, per_game = f"{base}_total", f"{base}_per_game"
        if total in df.columns and per_game not in df.columns:
            df[per_game] = df[total] / df["games_played"]
    return df


DEFAULT_MIN_GAMES = 1
PERCENTAGE_STATS = {"fg_pct", "fg3_pct", "ft_pct", "efg_pct", "ts_pct"}
ADVANCED_RATE_STATS = {"usg_pct", "ast_pct", "reb_pct", "tov_pct"}
COUNT_LEADERBOARD_STATS = {"games_20p", "games_30p", "games_40p", "games_10r", "games_10a"}
# Season-advanced-only metrics that cannot be computed from game logs.
DATE_WINDOW_UNSUPPORTED_ADVANCED = {"net_rating", "off_rating", "def_rating"}
# Game-log-derived advanced metrics require team context merge.
GAME_LOG_DERIVED_ADVANCED = {"usg_pct", "ast_pct", "reb_pct", "tov_pct"}


def _normalize_stat(stat: str) -> str:
    key = stat.lower().strip()
    if key not in ALLOWED_STATS:
        allowed = ", ".join(sorted(ALLOWED_STATS.keys()))
        raise ValueError(f"Unsupported stat '{stat}'. Allowed stats: {allowed}")
    return ALLOWED_STATS[key]


def _normalize_date_value(value: str | None) -> pd.Timestamp | None:
    if value is None:
        return None
    ts = pd.to_datetime(value, errors="coerce")
    if pd.isna(ts):
        raise ValueError(f"Invalid date value: {value}")
    return pd.Timestamp(ts).normalize()


def _is_playoff_season_type(season_type: str | None) -> bool:
    if season_type is None:
        return False
    return season_type.strip().lower() in {"playoff", "playoffs"}


def _recommended_min_games(
    target_col: str,
    season_type: str | None = None,
    date_window_active: bool = False,
    opponent_active: bool = False,
) -> int:
    if target_col == "games_played" or target_col.endswith("_total"):
        # A season total needs no qualifying sample: "most total points".
        return 1
    if date_window_active or opponent_active:
        if target_col in COUNT_LEADERBOARD_STATS:
            return 1
        return 3
    if _is_playoff_season_type(season_type):
        if target_col in PERCENTAGE_STATS:
            return 3
        return 4
    if target_col in COUNT_LEADERBOARD_STATS:
        return 10
    if target_col in PERCENTAGE_STATS:
        return 20
    if target_col in ADVANCED_RATE_STATS:
        return 20
    return 20


def _latest_team_lookup_from_games(basic: pd.DataFrame) -> pd.DataFrame:
    keep = [
        c
        for c in ["player_id", "team_id", "team_abbr", "game_date", "game_id"]
        if c in basic.columns
    ]
    if "player_id" not in keep or len(keep) == 1:
        return pd.DataFrame(columns=["player_id", "team_id", "team_abbr"])

    latest = basic[keep].copy()

    if "game_date" in latest.columns:
        latest["_game_date_sort"] = pd.to_datetime(latest["game_date"], errors="coerce")
    else:
        latest["_game_date_sort"] = pd.NaT

    if "game_id" in latest.columns:
        latest["_game_id_sort"] = pd.to_numeric(latest["game_id"], errors="coerce")
    else:
        latest["_game_id_sort"] = range(len(latest))

    latest = latest.sort_values(
        by=["player_id", "_game_date_sort", "_game_id_sort"],
        ascending=[True, True, True],
        na_position="last",
    ).drop_duplicates(subset=["player_id"], keep="last")

    out_cols = [c for c in ["player_id", "team_id", "team_abbr"] if c in latest.columns]
    return latest[out_cols].copy()


def _load_roster_lookup(season: str) -> pd.DataFrame | None:
    rosters_path = Path(f"data/raw/rosters/{season}.csv")
    if not data_exists(rosters_path):
        return None

    rosters = data_read_csv(rosters_path)
    needed = [c for c in ["player_id", "team_id", "team_abbr"] if c in rosters.columns]
    if len(needed) < 3:
        return None

    return rosters[needed].drop_duplicates()


def _build_from_game_logs(basic: pd.DataFrame) -> pd.DataFrame:
    agg_spec: dict = {
        "games_played": ("game_id", "nunique"),
        "pts_total": ("pts", "sum"),
        "reb_total": ("reb", "sum"),
        "ast_total": ("ast", "sum"),
        "fg3m_total": ("fg3m", "sum"),
        "fgm_total": ("fgm", "sum"),
        "fga_total": ("fga", "sum"),
        "fg3a_total": ("fg3a", "sum"),
        "ftm_total": ("ftm", "sum"),
        "fta_total": ("fta", "sum"),
        "games_20p": ("pts", lambda s: int((s >= 20).sum())),
        "games_30p": ("pts", lambda s: int((s >= 30).sum())),
        "games_40p": ("pts", lambda s: int((s >= 40).sum())),
        "games_10r": ("reb", lambda s: int((s >= 10).sum())),
        "games_10a": ("ast", lambda s: int((s >= 10).sum())),
    }
    # Only aggregate optional columns when they exist in the data
    for col in ("oreb", "dreb", "stl", "blk", "tov", "plus_minus", "minutes", "pf"):
        if col in basic.columns:
            agg_spec[f"{col}_total"] = (col, "sum")
    if "wl" in basic.columns:
        # A player's record: the games he played that his team won or lost.
        agg_spec["wins"] = ("wl", lambda s: int(s.eq("W").sum()))
        agg_spec["losses"] = ("wl", lambda s: int(s.eq("L").sum()))

    group_keys = ["player_id", "player_name"]
    aggregate_columns = dict.fromkeys(column for column, _ in agg_spec.values())
    work = canonicalize_player_names(basic[[*group_keys, *aggregate_columns]])
    grouped = work.groupby(group_keys, as_index=False).agg(**agg_spec)

    grouped["pts_per_game"] = grouped["pts_total"] / grouped["games_played"]
    grouped["reb_per_game"] = grouped["reb_total"] / grouped["games_played"]
    grouped["ast_per_game"] = grouped["ast_total"] / grouped["games_played"]
    for col in ("oreb", "dreb", "stl", "blk", "tov", "plus_minus"):
        total_col = f"{col}_total"
        if total_col in grouped.columns:
            grouped[f"{col}_per_game"] = grouped[total_col] / grouped["games_played"]
    grouped["fg3m_per_game"] = grouped["fg3m_total"] / grouped["games_played"]

    grouped["fg_pct"] = safe_divide(grouped["fgm_total"], grouped["fga_total"], fill=None)
    grouped["fg3_pct"] = safe_divide(grouped["fg3m_total"], grouped["fg3a_total"], fill=None)
    grouped["ft_pct"] = safe_divide(grouped["ftm_total"], grouped["fta_total"], fill=None)
    grouped["efg_pct"] = safe_divide(
        grouped["fgm_total"] + 0.5 * grouped["fg3m_total"], grouped["fga_total"], fill=None
    )
    grouped["ts_pct"] = safe_divide(
        grouped["pts_total"],
        2 * (grouped["fga_total"] + 0.44 * grouped["fta_total"]),
        fill=None,
    )
    if "wins" in grouped.columns:
        grouped["win_pct"] = safe_divide(
            grouped["wins"], grouped["wins"] + grouped["losses"], fill=None
        )

    return grouped


def _build_from_clutch_rows(clutch: pd.DataFrame) -> pd.DataFrame:
    clutch = canonicalize_player_names(clutch)
    grouped = (
        clutch.groupby(["player_id", "player_name"], as_index=False)
        .agg(
            games_played=("game_id", "nunique"),
            pts_total=("pts", "sum"),
            clutch_events=("clutch_events", "sum"),
            clutch_seconds=("clutch_seconds", "sum"),
        )
        .reset_index(drop=True)
    )
    grouped["pts_per_game"] = grouped["pts_total"] / grouped["games_played"]
    return grouped


def _merge_game_log_derived_advanced(
    grouped: pd.DataFrame,
    basic: pd.DataFrame,
    seasons: list[str],
    season_type: str,
) -> pd.DataFrame:
    """Compute USG%, AST%, REB%, TOV% from game-log aggregates with team context.

    These metrics are computed by aggregating raw box-score totals per player
    and matching them with the corresponding team totals for the games the
    player appeared in.  The formulas match those in player_advanced_metrics.py.
    """
    safe = season_type.lower().replace(" ", "_")

    # Load team game logs for the same seasons
    team_frames: list[pd.DataFrame] = []
    for s in seasons:
        tpath = Path(f"data/raw/team_game_stats/{s}_{safe}.csv")
        if data_exists(tpath):
            team_frames.append(data_read_csv(tpath))
    if not team_frames:
        return grouped

    team_df = pd.concat(team_frames, ignore_index=True)

    # Coerce numeric columns in team_df
    for col in ("minutes", "fgm", "fga", "fta", "tov", "reb"):
        if col in team_df.columns:
            team_df[col] = pd.to_numeric(team_df[col], errors="coerce").fillna(0)

    player_context_cols = ["game_id", "player_id", "team_id"]
    if not all(c in basic.columns for c in player_context_cols):
        return grouped

    # Build team context at (game_id, team_id) level — one row per team per game
    team_ctx = team_df[["game_id", "team_id", "minutes", "fgm", "fga", "fta", "tov", "reb"]].copy()
    team_ctx = team_ctx.rename(
        columns={
            "minutes": "team_minutes",
            "fgm": "team_fgm",
            "fga": "team_fga",
            "fta": "team_fta",
            "tov": "team_tov",
            "reb": "team_reb",
        }
    ).drop_duplicates(subset=["game_id", "team_id"])

    # Build opponent reb lookup at (game_id, team_id) level
    if "opponent_team_id" in basic.columns:
        opp_map = basic[["game_id", "team_id", "opponent_team_id"]].drop_duplicates(
            subset=["game_id", "team_id"]
        )
        opp_reb = (
            team_df[["game_id", "team_id", "reb"]]
            .rename(columns={"team_id": "opponent_team_id", "reb": "opp_reb"})
            .drop_duplicates(subset=["game_id", "opponent_team_id"])
        )
        opp_map = opp_map.merge(opp_reb, on=["game_id", "opponent_team_id"], how="left")
        team_ctx = team_ctx.merge(
            opp_map[["game_id", "team_id", "opp_reb"]].drop_duplicates(
                subset=["game_id", "team_id"]
            ),
            on=["game_id", "team_id"],
            how="left",
        )

    # Gather per-player-game stats
    player_stat_cols = ["game_id", "player_id", "team_id"]
    for col in ("fga", "fta", "tov", "minutes", "ast", "fgm", "reb"):
        if col in basic.columns:
            player_stat_cols.append(col)
    player_stats = basic[player_stat_cols].drop_duplicates()

    # Many-to-one merge: each player row finds its team context row
    merged = player_stats.merge(team_ctx, on=["game_id", "team_id"], how="left")

    # Coerce numerics
    for col in (
        "fga",
        "fta",
        "tov",
        "minutes",
        "ast",
        "fgm",
        "reb",
        "team_minutes",
        "team_fgm",
        "team_fga",
        "team_fta",
        "team_tov",
        "team_reb",
    ):
        if col in merged.columns:
            merged[col] = pd.to_numeric(merged[col], errors="coerce").fillna(0)
    if "opp_reb" in merged.columns:
        merged["opp_reb"] = pd.to_numeric(merged["opp_reb"], errors="coerce").fillna(0)

    # Aggregate per player
    player_agg = merged.groupby("player_id", as_index=False).agg(
        p_fga=("fga", "sum"),
        p_fta=("fta", "sum"),
        p_tov=("tov", "sum"),
        p_minutes=("minutes", "sum"),
        p_ast=("ast", "sum"),
        p_fgm=("fgm", "sum"),
        p_reb=("reb", "sum"),
        t_minutes=("team_minutes", "sum"),
        t_fgm=("team_fgm", "sum"),
        t_fga=("team_fga", "sum"),
        t_fta=("team_fta", "sum"),
        t_tov=("team_tov", "sum"),
        t_reb=("team_reb", "sum"),
        **(
            {
                "o_reb": ("opp_reb", "sum"),
            }
            if "opp_reb" in merged.columns
            else {}
        ),
    )

    # USG%: 100 * ((FGA + 0.44*FTA + TOV) * (TeamMin/5))
    #        / (Min * (TeamFGA + 0.44*TeamFTA + TeamTOV))
    player_actions = player_agg["p_fga"] + 0.44 * player_agg["p_fta"] + player_agg["p_tov"]
    team_actions = player_agg["t_fga"] + 0.44 * player_agg["t_fta"] + player_agg["t_tov"]
    usg_numer = player_actions * (player_agg["t_minutes"] / 5.0)
    usg_denom = player_agg["p_minutes"] * team_actions
    player_agg["usg_pct"] = (100.0 * usg_numer / usg_denom).where(usg_denom > 0)

    # AST%: 100 * AST / (((MIN / (TeamMIN/5)) * TeamFGM) - FGM)
    min_share = player_agg["p_minutes"] / (player_agg["t_minutes"] / 5.0)
    ast_denom = (min_share * player_agg["t_fgm"]) - player_agg["p_fgm"]
    player_agg["ast_pct"] = (100.0 * player_agg["p_ast"] / ast_denom).where(ast_denom > 0)

    # REB%: 100 * (REB * (TeamMIN/5)) / (MIN * (TeamREB + OppREB))
    if "o_reb" in player_agg.columns:
        reb_numer = player_agg["p_reb"] * (player_agg["t_minutes"] / 5.0)
        reb_denom = player_agg["p_minutes"] * (player_agg["t_reb"] + player_agg["o_reb"])
        player_agg["reb_pct"] = (100.0 * reb_numer / reb_denom).where(reb_denom > 0)

    # TOV%: 100 * TOV / (FGA + 0.44*FTA + TOV)
    tov_denom = player_agg["p_fga"] + 0.44 * player_agg["p_fta"] + player_agg["p_tov"]
    player_agg["tov_pct"] = (100.0 * player_agg["p_tov"] / tov_denom).where(tov_denom > 0)

    # Merge back into grouped
    adv_cols = ["player_id"]
    for col in ("usg_pct", "ast_pct", "reb_pct", "tov_pct"):
        if col in player_agg.columns:
            adv_cols.append(col)

    result = grouped.merge(player_agg[adv_cols], on="player_id", how="left", suffixes=("", "_gldr"))
    # If season-advanced already had usage_rate, keep it; game-log-derived is fallback
    for col in ("usg_pct", "ast_pct", "reb_pct", "tov_pct"):
        gldr_col = f"{col}_gldr"
        if gldr_col in result.columns:
            if col in result.columns:
                result[col] = result[col].combine_first(result[gldr_col])
            else:
                result[col] = result[gldr_col]
            result = result.drop(columns=[gldr_col])

    return result


def _prepare_advanced_rows(adv: pd.DataFrame) -> pd.DataFrame:
    if "player_id" not in adv.columns:
        return pd.DataFrame(columns=["player_id"])

    work = adv.copy()

    if "games_played" in work.columns:
        work["games_played"] = pd.to_numeric(work["games_played"], errors="coerce")
    else:
        work["games_played"] = pd.NA

    if "as_of_date" in work.columns:
        work["_as_of_date_sort"] = pd.to_datetime(work["as_of_date"], errors="coerce")
    else:
        work["_as_of_date_sort"] = pd.NaT

    if "team_abbr" in work.columns:
        work["_is_tot"] = work["team_abbr"].astype(str).str.upper().eq("TOT")
    else:
        work["_is_tot"] = False

    work = work.sort_values(
        by=["player_id", "_is_tot", "games_played", "_as_of_date_sort"],
        ascending=[True, False, False, False],
        na_position="last",
    ).drop_duplicates(subset=["player_id"], keep="first")

    keep_cols = [
        c
        for c in [
            "player_id",
            "team_id",
            "team_abbr",
            "games_played",
            "ts_pct",
            "usage_rate",
            "net_rating",
            "off_rating",
            "def_rating",
        ]
        if c in work.columns
    ]
    return work[keep_cols].copy()


def _merge_advanced_if_available(grouped: pd.DataFrame, adv_path: Path) -> pd.DataFrame:
    if not data_exists(adv_path):
        return grouped

    adv = data_read_csv(adv_path)
    adv = _prepare_advanced_rows(adv)

    if adv.empty or "player_id" not in adv.columns:
        return grouped

    merged = grouped.merge(adv, on="player_id", how="left", suffixes=("", "_adv"))

    if "games_played_adv" in merged.columns:
        merged["games_played"] = merged["games_played"].combine_first(merged["games_played_adv"])
        merged = merged.drop(columns=["games_played_adv"])

    for col in [
        "ts_pct",
        "usage_rate",
        "net_rating",
        "off_rating",
        "def_rating",
        "team_id",
        "team_abbr",
    ]:
        adv_col = f"{col}_adv"
        if adv_col in merged.columns:
            if col in merged.columns:
                merged[col] = merged[col].combine_first(merged[adv_col])
            else:
                merged[col] = merged[adv_col]
            merged = merged.drop(columns=[adv_col])

    # Map usage_rate (season-advanced column name) -> usg_pct (canonical name)
    if "usage_rate" in merged.columns and "usg_pct" not in merged.columns:
        merged["usg_pct"] = merged["usage_rate"]
    elif "usage_rate" in merged.columns and "usg_pct" in merged.columns:
        merged["usg_pct"] = merged["usg_pct"].combine_first(merged["usage_rate"])

    return merged


#: The attempt column each shooting rate is qualified by when the question
#: says only "attempts".
_RATE_ATTEMPT_COLUMN = {
    "fg_pct": "fga_total",
    "efg_pct": "fga_total",
    "ts_pct": "fga_total",
    "fg3_pct": "fg3a_total",
    "ft_pct": "fta_total",
}
_ATTEMPT_STAT_COLUMN = {"fga": "fga_total", "fg3a": "fg3a_total", "fta": "fta_total"}
ATTEMPT_LABEL = {
    "fga_total": "field-goal attempts",
    "fg3a_total": "three-point attempts",
    "fta_total": "free-throw attempts",
}


def attempt_qualifier_column(target_col: str, attempt_stat: str | None) -> str | None:
    """The attempt column a stated shot-attempt minimum applies to."""
    if attempt_stat:
        return _ATTEMPT_STAT_COLUMN.get(attempt_stat)
    return _RATE_ATTEMPT_COLUMN.get(target_col)


def apply_attempt_qualifier(
    df: pd.DataFrame,
    attempt_col: str,
    min_attempts: float,
    per_game: bool,
) -> pd.DataFrame:
    """Keep players (or teams) who reached the stated attempt minimum.

    A stated minimum is the qualification rule: it replaces the default
    attempt floor and the default games floor, so "minimum 100 attempts"
    admits a 100-attempt shooter however few games he played.
    """
    attempts = pd.to_numeric(df[attempt_col], errors="coerce").fillna(0)
    if per_game:
        attempts = attempts / df["games_played"].where(df["games_played"] > 0)
    return df[attempts >= min_attempts].copy()


def _apply_default_guardrails(
    df: pd.DataFrame,
    target_col: str,
    min_games: int,
    season_type: str | None = None,
    date_window_active: bool = False,
    opponent_active: bool = False,
    num_seasons: int = 1,
    series_situation: bool = False,
    floor_out: list[int] | None = None,
) -> pd.DataFrame:
    if series_situation:
        # A team plays at most a few game 7s or closeout games a season: one
        # season needs one game, a span three; shooting floors are absolute.
        df = df[df["games_played"] >= max(min_games, 1 if num_seasons == 1 else 3)].copy()
        return _apply_attempt_floors(df, target_col, fga_floor=20, fg3a_floor=10, fta_floor=10)
    recommended = _recommended_min_games(
        target_col,
        season_type=season_type,
        date_window_active=date_window_active,
        opponent_active=opponent_active,
    )
    # Early in a regular season nobody has 20 games or 200 shots: the season
    # floors are at most half of what the leader in this sample has. Window,
    # opponent and playoff samples keep their own small fixed floors.
    early_season = (
        not df.empty
        and not date_window_active
        and not opponent_active
        and not _is_playoff_season_type(season_type)
    )

    # A window or one opponent ("vs the Celtics", "last 10 games", "in
    # December") is a few games: a season's attempt floor left the board
    # empty, so attempts scale the same way.
    small_sample = (
        not df.empty
        and (date_window_active or opponent_active)
        and not _is_playoff_season_type(season_type)
    )

    def _capped(floor: int, column: str, *, attempts: bool = False) -> int:
        if not (early_season or (attempts and small_sample)) or column not in df.columns:
            return floor
        most = pd.to_numeric(df[column], errors="coerce").max()
        if pd.isna(most):
            return floor
        return min(floor, max(1, math.ceil(0.5 * most)))

    games_floor = _capped(recommended, "games_played")
    if small_sample and "games_played" in df.columns:
        # "who led the Lakers in scoring against the Celtics in 2023-24": two
        # meetings, and nobody can reach the three-game floor, which left the
        # board empty. Only then the floor is half the most games anyone
        # played (one of two meetings); with three or more it stays.
        most_games = pd.to_numeric(df["games_played"], errors="coerce").max()
        if pd.notna(most_games) and most_games < games_floor:
            games_floor = max(1, math.ceil(0.5 * most_games))
    effective_min_games = max(min_games, games_floor)
    if floor_out is not None:
        floor_out.append(effective_min_games)
    df = df[df["games_played"] >= effective_min_games].copy()

    if _is_playoff_season_type(season_type):
        fga_floor = 40 * num_seasons
        fg3a_floor = 20 * num_seasons
        fta_floor = 10 * num_seasons
    else:
        fga_floor = _capped(200 * num_seasons, "fga_total", attempts=True)
        fg3a_floor = _capped(100 * num_seasons, "fg3a_total", attempts=True)
        fta_floor = _capped(50 * num_seasons, "fta_total", attempts=True)
    return _apply_attempt_floors(
        df, target_col, fga_floor=fga_floor, fg3a_floor=fg3a_floor, fta_floor=fta_floor
    )


# A span's record needs at most this many games: a long career is not
# required to qualify for "best record since 2010".
_WIN_PCT_SPAN_CAP = {"regular": 400, "playoffs": 50}


def _win_pct_floor(
    df: pd.DataFrame, min_games: int, season_type: str | None = None, num_seasons: int = 1
) -> int:
    """A record board counts players with at least half the most games played.

    A player who went 3-0 is not the best record of a season; the floor scales
    with the sample (a season in progress, a span). One postseason counts any
    player with a full series, so a swept team's players can rank.
    """
    if df.empty:
        return min_games
    if _is_playoff_season_type(season_type):
        cap = 4 if num_seasons == 1 else _WIN_PCT_SPAN_CAP["playoffs"]
    else:
        cap = _WIN_PCT_SPAN_CAP["regular"]
    return max(min_games, min(math.ceil(df["games_played"].max() / 2), cap))


def _apply_attempt_floors(
    df: pd.DataFrame, target_col: str, *, fga_floor: int, fg3a_floor: int, fta_floor: int
) -> pd.DataFrame:
    if target_col in {"fg_pct", "efg_pct", "ts_pct"} and "fga_total" in df.columns:
        df = df[df["fga_total"] >= fga_floor].copy()

    if target_col == "fg3_pct" and "fg3a_total" in df.columns:
        df = df[df["fg3a_total"] >= fg3a_floor].copy()

    if target_col == "ft_pct" and "fta_total" in df.columns:
        df = df[df["fta_total"] >= fta_floor].copy()

    # Advanced rate stats also need sufficient volume
    if target_col in ADVANCED_RATE_STATS and "fga_total" in df.columns:
        df = df[df["fga_total"] >= fga_floor].copy()

    return df


def _leaderboard_context_columns(target_col: str) -> list[str]:
    if target_col in {"fg_pct", "efg_pct"}:
        return ["fgm_total", "fga_total"]
    if target_col == "ts_pct":
        return ["fga_total", "fta_total"]
    if target_col == "fg3_pct":
        return ["fg3m_total", "fg3a_total"]
    if target_col == "ft_pct":
        return ["ftm_total", "fta_total"]
    if target_col == "win_pct":
        return ["wins", "losses"]
    return []


# ---------------------------------------------------------------------------
# Position group mappings
# ---------------------------------------------------------------------------

POSITION_GROUPS: dict[str, set[str]] = {
    "guard": {"G", "G-F"},
    "guards": {"G", "G-F"},
    "forward": {"F", "F-G", "F-C"},
    "forwards": {"F", "F-G", "F-C"},
    "center": {"C", "C-F"},
    "centers": {"C", "C-F"},
    "big": {"C", "C-F", "F-C"},
    "bigs": {"C", "C-F", "F-C"},
    "big men": {"C", "C-F", "F-C"},
    "big man": {"C", "C-F", "F-C"},
    "wings": {"F", "F-G", "G-F"},
    "wing": {"F", "F-G", "G-F"},
}


def _resolve_position_filter(position: str | None) -> set[str] | None:
    """Resolve a position group name to a set of NBA position codes."""
    if position is None:
        return None
    key = position.lower().strip()
    return POSITION_GROUPS.get(key)


def _load_roster_positions(seasons: list[str]) -> pd.DataFrame:
    """Load roster data and return player_id -> position mapping."""
    frames: list[pd.DataFrame] = []
    for s in seasons:
        rpath = Path(f"data/raw/rosters/{s}.csv")
        if data_exists(rpath):
            frames.append(data_read_csv(rpath))
    if not frames:
        return pd.DataFrame(columns=["player_id", "position"])
    rosters = pd.concat(frames, ignore_index=True)
    if "player_id" not in rosters.columns or "position" not in rosters.columns:
        return pd.DataFrame(columns=["player_id", "position"])
    # Keep the most recent roster entry per player
    rosters = rosters.drop_duplicates(subset=["player_id"], keep="last")
    return rosters[["player_id", "position"]].copy()


def _load_roster_experience(seasons: list[str]) -> pd.DataFrame:
    """Load per-season roster experience: (season, player_id, experience_years).

    Rookie status is season-specific, so rows are kept per (season,
    player_id) pair rather than deduped across seasons.
    """
    frames: list[pd.DataFrame] = []
    for s in seasons:
        rpath = Path(f"data/raw/rosters/{s}.csv")
        if data_exists(rpath):
            frames.append(data_read_csv(rpath))
    if not frames:
        return pd.DataFrame(columns=["season", "player_id", "experience_years"])
    rosters = pd.concat(frames, ignore_index=True)
    required = {"season", "player_id", "experience_years"}
    if not required.issubset(rosters.columns):
        return pd.DataFrame(columns=["season", "player_id", "experience_years"])
    rosters = rosters[["season", "player_id", "experience_years"]].copy()
    rosters["experience_years"] = pd.to_numeric(rosters["experience_years"], errors="coerce")
    return rosters.drop_duplicates(subset=["season", "player_id"])


def _name_key(name: object) -> str:
    text = unicodedata.normalize("NFKD", str(name))
    return "".join(ch for ch in text if not unicodedata.combining(ch)).casefold().strip()


def build_result(
    season: str | None = None,
    stat: str = "pts",
    limit: int = 10,
    season_type: str = "Regular Season",
    min_games: int = DEFAULT_MIN_GAMES,
    ascending: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
    start_season: str | None = None,
    end_season: str | None = None,
    opponent: str | None = None,
    position: str | None = None,
    home_only: bool = False,
    away_only: bool = False,
    wins_only: bool = False,
    losses_only: bool = False,
    last_n: int | None = None,
    clutch: bool = False,
    rookies_only: bool = False,
    sophomores_only: bool = False,
    role: str | None = None,
    team: str | None = None,
    min_attempts: float | None = None,
    min_attempts_per_game: bool = False,
    attempt_stat: str | None = None,
    series_situation: str | None = None,
    per_season: bool = False,
    player: str | list[str] | None = None,
    min_total: float | None = None,
    exact_min_games: bool = False,
    team_last_n: int | None = None,
) -> LeaderboardResult | NoResult:
    if per_season and not season and start_season and end_season:
        # A record over a few games of a season in progress is not a season;
        # a postseason is as long as the team's run.
        return best_single_seasons(
            build_result,
            dict(locals()),
            target_col=_normalize_stat(stat),
            name_col="player_name",
            # Per-game boards rank full seasons, as the team boards do: Luka
            # 20 games into 2026-27 is not "the highest scoring season".
            # Totals and counts ("most total points", "most 40-point games")
            # need no floor; a stated games minimum or a date window keeps
            # its own sample.
            full_seasons_only=not _is_playoff_season_type(season_type)
            and not (
                _normalize_stat(stat) == "games_played"
                or _normalize_stat(stat).endswith("_total")
                or _normalize_stat(stat) in COUNT_LEADERBOARD_STATS
                or min_total is not None
                or min_games != DEFAULT_MIN_GAMES
                or exact_min_games
                or start_date is not None
                or end_date is not None
            ),
        )
    safe = season_type.lower().replace(" ", "_")

    # Resolve the list of seasons to load
    try:
        seasons = resolve_seasons(season, start_season, end_season)
    except ValueError:
        return NoResult(query_class="leaderboard", reason="no_data")

    notes: list[str] = []
    multi_season = len(seasons) > 1
    team_display_name: str | None = None
    opponent_display_name: str | None = None

    # Validate params
    if limit <= 0:
        raise ValueError("limit must be greater than 0")
    if min_games < 1:
        raise ValueError("min_games must be at least 1")

    target_col = _normalize_stat(stat)
    attempt_col: str | None = None
    if min_attempts is not None:
        if min_attempts <= 0:
            raise ValueError("min_attempts must be greater than 0")
        attempt_col = attempt_qualifier_column(target_col, attempt_stat)
        if target_col not in PERCENTAGE_STATS or attempt_col is None:
            return NoResult(
                query_class="leaderboard",
                reason="unsupported",
                result_status="no_result",
                notes=[
                    "a shot-attempt minimum qualifies shooting-percentage leaderboards only; "
                    f"'{target_col}' is not one"
                ],
            )
    start_ts = _normalize_date_value(start_date)
    end_ts = _normalize_date_value(end_date)
    if start_ts is not None and end_ts is not None and start_ts > end_ts:
        raise ValueError("start_date must be less than or equal to end_date")

    date_window_active = start_ts is not None or end_ts is not None

    # For multi-season, advanced stats (usage_rate, net_rating, etc.) are not
    # reliable across season boundaries — disable them.
    if multi_season and target_col in DATE_WINDOW_UNSUPPORTED_ADVANCED:
        raise ValueError(
            f"Multi-season leaderboard not supported for '{target_col}'. "
            "Use scoring, rebounds, assists, threes, eFG%, TS%, or threshold game counts."
        )
    if date_window_active and target_col in DATE_WINDOW_UNSUPPORTED_ADVANCED:
        raise ValueError(
            f"Date-window leaderboard not supported for '{target_col}'. "
            "Use scoring, rebounds, assists, threes, eFG%, TS%, or threshold game counts."
        )
    if opponent and target_col in DATE_WINDOW_UNSUPPORTED_ADVANCED:
        raise ValueError(
            f"Opponent-filtered leaderboard not supported for '{target_col}'. "
            "Use scoring, rebounds, assists, threes, eFG%, TS%, or threshold game counts."
        )
    if (
        home_only or away_only or wins_only or losses_only or series_situation
    ) and target_col in DATE_WINDOW_UNSUPPORTED_ADVANCED:
        raise ValueError(
            f"Game-filtered leaderboard not supported for '{target_col}'. "
            "Use scoring, rebounds, assists, threes, eFG%, TS%, or threshold game counts."
        )

    # Download the same verified seasons in parallel before the ordered reads.
    paths = [Path(f"data/raw/player_game_stats/{s}_{safe}.csv") for s in seasons]
    available = [path for path in paths if data_exists(path)]
    data_prefetch(available)
    frames = [data_read_csv(path) for path in available]

    if not frames:
        return NoResult(query_class="leaderboard", reason="no_data")

    basic = pd.concat(frames, ignore_index=True)
    del frames

    # Player game logs lack a 'wl' column — derive it from team game stats
    # so that wins_only / losses_only filters can be applied.
    if (wins_only or losses_only or target_col == "win_pct") and "wl" not in basic.columns:
        team_frames: list[pd.DataFrame] = []
        for s in seasons:
            team_path = Path(f"data/raw/team_game_stats/{s}_{safe}.csv")
            if data_exists(team_path):
                tf = data_read_csv(team_path, usecols=["game_id", "team_id", "wl"])
                team_frames.append(tf)
        if team_frames:
            team_wl = pd.concat(team_frames, ignore_index=True).drop_duplicates(
                subset=["game_id", "team_id"]
            )
            basic = basic.merge(team_wl, on=["game_id", "team_id"], how="left")

    if "game_date" in basic.columns:
        basic["game_date"] = pd.to_datetime(basic["game_date"], errors="coerce").dt.normalize()

    if start_ts is not None and "game_date" in basic.columns:
        basic = basic[basic["game_date"] >= start_ts].copy()

    if end_ts is not None and "game_date" in basic.columns:
        basic = basic[basic["game_date"] <= end_ts].copy()

    if opponent:
        opp_mask = team_value_mask(basic, opponent, prefix="opponent_")
        basic = basic[opp_mask].copy()
        if "opponent_team_name" in basic.columns and not basic.empty:
            opponent_display_name = str(
                basic.sort_values("game_date")["opponent_team_name"].iloc[-1]
            )

    # "most points in game 7s": the player's games in that series situation.
    if series_situation:
        basic = apply_series_situation_filter(basic, seasons, series_situation)

    if home_only and "is_home" in basic.columns:
        basic = basic[basic["is_home"] == 1].copy()

    if away_only and "is_away" in basic.columns:
        basic = basic[basic["is_away"] == 1].copy()

    if wins_only and "wl" in basic.columns:
        basic = basic[basic["wl"] == "W"].copy()

    if losses_only and "wl" in basic.columns:
        basic = basic[basic["wl"] == "L"].copy()

    # Team-scoped leaders ("Lakers leading scorer"): restrict to games the
    # player logged for that team. A mid-season trade keeps only the games
    # played for the requested team, which is the correct scope.
    # A list ("Lakers and Celtics leading scorers") ranks both rosters together.
    if team is not None and "team_abbr" in basic.columns:
        teams = [team] if isinstance(team, str) else list(team)
        wanted = {str(value).upper() for value in teams}
        basic = basic[basic["team_abbr"].astype(str).str.upper().isin(wanted)].copy()
        if len(wanted) == 1 and "team_name" in basic.columns and not basic.empty:
            # Headlines name the team ("3 Los Angeles Lakers players").
            team_display_name = str(basic.sort_values("game_date")["team_name"].iloc[-1])
        if basic.empty:
            return NoResult(
                query_class="leaderboard",
                reason="no_match",
                notes=[f"No games found for {' / '.join(teams)} in the requested scope"],
            )

    if team is not None and team_last_n and "game_date" in basic.columns:
        # "Who led the Lakers in scoring last game": the team's last N games
        # (after the other filters), every player who played in them.
        recent = (
            basic[["game_id", "game_date"]]
            .drop_duplicates()
            .sort_values(["game_date", "game_id"], ascending=[False, False])
            .head(team_last_n)
        )
        basic = basic[basic["game_id"].isin(recent["game_id"])].copy()

    if last_n is not None and last_n > 0 and "game_date" in basic.columns:
        # Keep only each player's most recent N games
        basic = basic.sort_values(
            ["player_id", "game_date", "game_id"], ascending=[True, False, False]
        )
        basic = basic.groupby("player_id", group_keys=False).head(last_n).copy()

    if basic.empty:
        return NoResult(
            query_class="leaderboard",
            reason="no_match",
            notes=["No games matched the specified filters"],
        )

    # Position-group filtering: restrict to players matching a position group
    position_codes = _resolve_position_filter(position)
    position_filtered = False
    if position_codes is not None:
        roster_pos = _load_roster_positions(seasons)
        if not roster_pos.empty and "player_id" in basic.columns:
            eligible_ids = roster_pos[roster_pos["position"].isin(position_codes)][
                "player_id"
            ].unique()
            basic = basic[basic["player_id"].isin(eligible_ids)].copy()
            position_filtered = True
        if basic.empty:
            return NoResult(query_class="leaderboard", reason="no_match")

    # Starter/bench role filtering: every requested player-game must have a
    # trusted starter assignment. Partial leaderboards are wrong answers.
    role_caveat: str | None = None
    if role is not None:
        roles = load_player_game_starter_roles_for_seasons(seasons, season_type)
        join_cols = ["game_id", "team_id", "player_id"]
        if roles.empty or not set(join_cols).issubset(basic.columns):
            detail = exact_coverage_failure(
                basic,
                roles,
                dataset="player_game_starter_roles",
                key_columns=join_cols,
                trust_column="role_source_trusted",
                reason_column="role_validation_reason",
            )
            return NoResult(
                query_class="leaderboard",
                reason="filter_not_supported",
                notes=[build_role_filter_coverage_note(role, detail=detail)],
            )
        # The game logs carry an untrusted native starter_flag; rename the
        # trusted dataset's columns so the merge can't collide with it.
        lookup = roles[join_cols + ["starter_flag", "role_source_trusted"]].drop_duplicates(
            subset=join_cols
        )
        lookup = lookup.rename(
            columns={
                "starter_flag": "_role_starter_flag",
                "role_source_trusted": "_role_source_trusted",
            }
        )
        work = basic.merge(lookup, on=join_cols, how="left")
        coverage_failure = exact_coverage_failure(
            basic,
            roles,
            dataset="player_game_starter_roles",
            key_columns=join_cols,
            trust_column="role_source_trusted",
            reason_column="role_validation_reason",
        )
        if coverage_failure:
            return NoResult(
                query_class="leaderboard",
                reason="filter_not_supported",
                notes=[build_role_filter_coverage_note(role, detail=coverage_failure)],
            )
        trusted = pd.to_numeric(work["_role_source_trusted"], errors="coerce").fillna(0).eq(1)
        expected_flag = 1 if role == "starter" else 0
        flags = pd.to_numeric(work["_role_starter_flag"], errors="coerce").fillna(-1)
        basic = (
            work.loc[trusted & flags.eq(expected_flag)]
            .drop(columns=["_role_starter_flag", "_role_source_trusted"])
            .copy()
        )
        role_caveat = f"filtered to {role} games using trusted starter-role data"
        if basic.empty:
            return NoResult(
                query_class="leaderboard",
                reason="no_match",
                notes=[f"No {role} games matched the specified filters"],
            )

    # Experience filtering: a rookie is a 0-experience season, a sophomore a
    # 1-experience season, so the restriction is per (season, player_id)
    # pair. Both lean on the same roster-experience data and refuse honestly
    # when that data is missing rather than label an unfiltered leaderboard.
    rookies_filtered = False
    experience_label = "rookie" if rookies_only else "sophomore" if sophomores_only else None
    if experience_label is not None:
        target_experience = 0 if rookies_only else 1
        roster_exp = _load_roster_experience(seasons)
        experience_pairs = roster_exp[roster_exp["experience_years"] == target_experience][
            ["season", "player_id"]
        ].drop_duplicates()
        if experience_pairs.empty:
            return NoResult(
                query_class="leaderboard",
                reason="filter_not_supported",
                notes=[
                    f"{experience_label} filter unavailable: no roster experience data "
                    "for the requested seasons"
                ],
            )
        if "season" in basic.columns:
            basic = basic.merge(experience_pairs, on=["season", "player_id"], how="inner")
        else:
            basic = basic[basic["player_id"].isin(experience_pairs["player_id"].unique())].copy()
        rookies_filtered = True
        if basic.empty:
            return NoResult(
                query_class="leaderboard",
                reason="no_match",
                notes=[f"No {experience_label} games matched the specified filters"],
            )

    clutch_executed = False
    if clutch:
        clutch_rows, clutch_note = select_player_clutch_stats_for_base(basic, seasons, season_type)
        if clutch_note:
            return NoResult(
                query_class="leaderboard",
                reason="filter_not_supported",
                notes=[clutch_note],
            )
        if clutch_rows.empty:
            return NoResult(query_class="leaderboard", reason="no_match")
        df = _build_from_clutch_rows(clutch_rows)
        clutch_executed = True

    if not clutch_executed:
        df = _build_from_game_logs(basic)
    df = _fill_aggregation_siblings(df)

    # Compute game-log-derived advanced metrics (USG%, AST%, REB%, TOV%)
    # These work in any context (multi-season, date-window, opponent-filtered).
    if target_col in GAME_LOG_DERIVED_ADVANCED:
        df = _merge_game_log_derived_advanced(df, basic, seasons, season_type)

    latest_team_lookup = _latest_team_lookup_from_games(basic)
    if not latest_team_lookup.empty:
        df = df.merge(latest_team_lookup, on="player_id", how="left")

    # For single season, try roster lookup and advanced stats merge
    if not multi_season:
        the_season = seasons[0]
        roster_lookup = _load_roster_lookup(the_season)
        if roster_lookup is not None and "team_abbr" not in df.columns:
            df = df.merge(
                roster_lookup[["player_id", "team_abbr"]].drop_duplicates("player_id"),
                on="player_id",
                how="left",
            )

        adv_path = Path(f"data/raw/player_season_advanced/{the_season}_{safe}.csv")
        game_filter_active = (
            home_only
            or away_only
            or wins_only
            or losses_only
            or last_n is not None
            or bool(series_situation)
        )
        if not date_window_active and not opponent and not game_filter_active:
            df = _merge_advanced_if_available(df, adv_path)

        if roster_lookup is not None and "team_abbr" in df.columns:
            roster_fill = (
                roster_lookup[["player_id", "team_abbr"]]
                .drop_duplicates("player_id")
                .rename(columns={"team_abbr": "team_abbr_roster"})
            )
            df = df.merge(roster_fill, on="player_id", how="left")
            df["team_abbr"] = df["team_abbr"].fillna(df["team_abbr_roster"])
            df = df.drop(columns=["team_abbr_roster"])
    else:
        # Multi-season: use latest season roster for team_abbr backfill
        latest_season = seasons[-1]
        roster_lookup = _load_roster_lookup(latest_season)
        if roster_lookup is not None and "team_abbr" not in df.columns:
            df = df.merge(
                roster_lookup[["player_id", "team_abbr"]].drop_duplicates("player_id"),
                on="player_id",
                how="left",
            )

    if "games_played" not in df.columns:
        raise ValueError("games_played column required")

    if clutch_executed and target_col not in df.columns:
        return NoResult(
            query_class="leaderboard",
            reason="unsupported",
            notes=[f"clutch leaderboard does not support '{target_col}' yet"],
        )

    if target_col not in df.columns:
        raise ValueError(f"Column '{target_col}' not available for season leaders output")

    game_filter_active = (
        home_only
        or away_only
        or wins_only
        or losses_only
        or last_n is not None
        or bool(series_situation)
    )

    win_pct_floor: int | None = None
    if clutch_executed:
        df = df[df["games_played"] >= min_games].copy()
    elif series_situation and (
        target_col.endswith("_total") or target_col in COUNT_LEADERBOARD_STATS
    ):
        # A total over a handful of game 7s needs no games floor.
        df = df[df["games_played"] >= min_games].copy()
    elif target_col == "win_pct":
        win_pct_floor = _win_pct_floor(
            df, min_games, season_type=season_type, num_seasons=len(seasons)
        )
        df = df[df["games_played"] >= win_pct_floor].copy()
    elif attempt_col is not None:
        if attempt_col not in df.columns:
            raise ValueError(f"Column '{attempt_col}' not available for the attempt minimum")
        df = df[df["games_played"] >= min_games].copy()
        df = apply_attempt_qualifier(df, attempt_col, min_attempts, min_attempts_per_game)
    elif exact_min_games:
        # "players who average 25 vs the Celtics": every player's average over
        # the games he played, with no qualifying floor.
        df = df[df["games_played"] >= min_games].copy()
    else:
        floor_out: list[int] = []
        df = _apply_default_guardrails(
            df,
            target_col,
            min_games,
            season_type=season_type,
            date_window_active=date_window_active or game_filter_active,
            opponent_active=bool(opponent),
            num_seasons=len(seasons),
            series_situation=bool(series_situation),
            floor_out=floor_out,
        )
        if min_total is not None and target_col.endswith("_per_game") and floor_out:
            notes.append(f"qualified: at least {floor_out[0]} games")

    if player is not None and not df.empty:
        # "LeBron best scoring season": rank one player's qualified seasons.
        wanted = {_name_key(name) for name in ([player] if isinstance(player, str) else player)}
        df = df[df["player_name"].map(_name_key).isin(wanted)].copy()

    if min_total is not None and not df.empty:
        # "how many players scored 2000 points": every player at the line,
        # not a top-N cut.
        df = df[df[target_col] >= min_total].copy()
        limit = max(limit, len(df), 1)

    if df.empty and min_total is None:
        return NoResult(
            query_class="leaderboard",
            reason="no_match",
            notes=["No games matched the specified filters"],
        )

    out_cols = ["player_name", "player_id"]
    if "team_abbr" in df.columns:
        out_cols.append("team_abbr")
    out_cols.extend(dict.fromkeys(["games_played", target_col]))
    out_cols.extend(
        col
        for col in _leaderboard_context_columns(target_col)
        if col in df.columns and col not in out_cols
    )
    if attempt_col is not None and attempt_col not in out_cols:
        out_cols.append(attempt_col)
    if clutch_executed:
        out_cols.extend(
            [c for c in ["pts_total", "clutch_events", "clutch_seconds"] if c != target_col]
        )

    result = (
        df[out_cols]
        .sort_values(
            by=list(dict.fromkeys([target_col, "games_played", "player_name"])),
            ascending=[ascending, True]
            if target_col == "games_played"
            else [ascending, False, True],
        )
        .head(limit)
        .reset_index(drop=True)
    )

    result.insert(0, "rank", range(1, len(result) + 1))

    if multi_season:
        result["seasons"] = f"{seasons[0]} to {seasons[-1]}"
    else:
        result["season"] = seasons[0]
    result["season_type"] = season_type

    # Freshness
    if multi_season:
        current_through = compute_current_through_for_seasons(seasons, season_type)
    else:
        current_through = compute_current_through(seasons[0], season_type)

    caveats: list[str] = []
    if min_total is not None:
        caveats.append(f"every player with at least {min_total:g} ({target_col})")
    if win_pct_floor is not None:
        caveats.append(
            "record: games played that the player's team won or lost; "
            f"at least {win_pct_floor} games"
        )
    if attempt_col is not None:
        amount = f"{min_attempts:g}"
        unit = ATTEMPT_LABEL[attempt_col] + (" per game" if min_attempts_per_game else "")
        games_rule = f" and {min_games}+ games" if min_games > 1 else ""
        caveats.append(f"qualified: at least {amount} {unit}{games_rule}")
    if date_window_active:
        caveats.append("leaderboard computed from game-log window; season-advanced stats excluded")
    if multi_season:
        caveats.append(
            "multi-season leaderboard aggregated from game logs; season-advanced stats excluded"
        )
    if opponent:
        caveats.append(f"filtered to games vs {opponent.upper()}")
    if home_only:
        caveats.append("filtered to home games only")
    if away_only:
        caveats.append("filtered to away games only")
    if wins_only:
        caveats.append("filtered to wins only")
    if losses_only:
        caveats.append("filtered to losses only")
    if last_n is not None:
        caveats.append(f"filtered to each player's last {last_n} games")
    if series_situation:
        caveats.append(f"playoff series situation: {series_situation_label(series_situation)}")
    if target_col in GAME_LOG_DERIVED_ADVANCED:
        if date_window_active or multi_season or opponent or game_filter_active:
            caveats.append(f"{target_col} recomputed from filtered game-log sample")
    if position_filtered:
        caveats.append(f"filtered to position group: {position}")
    if rookies_filtered:
        caveats.append("filtered to rookies: roster experience of 0 years in each season")
    if role_caveat:
        caveats.append(role_caveat)
    if clutch_executed:
        caveats.append("clutch filter: last five minutes of 4Q/OT, score within five")

    return LeaderboardResult(
        leaders=result,
        current_through=current_through,
        notes=notes,
        caveats=caveats,
        metadata={
            key: value
            for key, value in (
                ("team_name", team_display_name),
                ("opponent_name", opponent_display_name),
            )
            if value
        },
    )


def run(
    season: str,
    stat: str,
    limit: int = 10,
    season_type: str = "Regular Season",
    min_games: int = DEFAULT_MIN_GAMES,
    ascending: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
) -> None:
    result = build_result(
        season=season,
        stat=stat,
        limit=limit,
        season_type=season_type,
        min_games=min_games,
        ascending=ascending,
        start_date=start_date,
        end_date=end_date,
    )
    if isinstance(result, NoResult):
        print("no matching games")
        return
    print(result.to_labeled_text(), end="")
