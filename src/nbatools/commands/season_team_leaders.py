from __future__ import annotations

from pathlib import Path

import pandas as pd

from nbatools.commands._franchise import name_by_latest_franchise
from nbatools.commands._seasons import resolve_seasons
from nbatools.commands._single_season_boards import (
    apply_win_bounds,
    best_single_seasons,
    win_bounds_caveat,
)
from nbatools.commands.data_utils import safe_divide, score_margin_plus_minus, team_value_mask
from nbatools.commands.freshness import compute_current_through, compute_current_through_for_seasons
from nbatools.commands.season_leaders import (
    ATTEMPT_LABEL,
    apply_attempt_qualifier,
    attempt_qualifier_column,
)
from nbatools.commands.structured_results import LeaderboardResult, NoResult
from nbatools.data_source import data_exists, data_read_csv

ALLOWED_STATS = {
    "games_played": "games_played",
    "games": "games_played",
    "pts": "pts_per_game",
    "points": "pts_per_game",
    "scoring": "pts_per_game",
    "ppg": "pts_per_game",
    "points per game": "pts_per_game",
    "pts_per_game": "pts_per_game",
    "opponent_pts": "opponent_pts_per_game",
    "opponent ppg": "opponent_pts_per_game",
    "opponent points": "opponent_pts_per_game",
    "opponent points per game": "opponent_pts_per_game",
    "opponent points allowed": "opponent_pts_per_game",
    "opponent points allowed per game": "opponent_pts_per_game",
    "opp ppg": "opponent_pts_per_game",
    "opp pts": "opponent_pts_per_game",
    "opp pts per game": "opponent_pts_per_game",
    "points allowed": "opponent_pts_per_game",
    "points allowed per game": "opponent_pts_per_game",
    "allow the fewest points": "opponent_pts_per_game",
    "allow the fewest points per game": "opponent_pts_per_game",
    "allow the most points": "opponent_pts_per_game",
    "allow the most points per game": "opponent_pts_per_game",
    "allowing the fewest points": "opponent_pts_per_game",
    "allowing the fewest points per game": "opponent_pts_per_game",
    "allowing the most points": "opponent_pts_per_game",
    "allowing the most points per game": "opponent_pts_per_game",
    "gave up the fewest points": "opponent_pts_per_game",
    "gave up the fewest points per game": "opponent_pts_per_game",
    "gave up the most points": "opponent_pts_per_game",
    "gave up the most points per game": "opponent_pts_per_game",
    "giving up the fewest points": "opponent_pts_per_game",
    "giving up the fewest points per game": "opponent_pts_per_game",
    "giving up the most points": "opponent_pts_per_game",
    "giving up the most points per game": "opponent_pts_per_game",
    "opponent_pts_per_game": "opponent_pts_per_game",
    "reb": "reb_per_game",
    "rebounds": "reb_per_game",
    "rpg": "reb_per_game",
    "rebounds per game": "reb_per_game",
    "reb_per_game": "reb_per_game",
    "ast": "ast_per_game",
    "assists": "ast_per_game",
    "apg": "ast_per_game",
    "assists per game": "ast_per_game",
    "ast_per_game": "ast_per_game",
    "stl": "stl_per_game",
    "steals": "stl_per_game",
    "spg": "stl_per_game",
    "steals per game": "stl_per_game",
    "stl_per_game": "stl_per_game",
    "blk": "blk_per_game",
    "blocks": "blk_per_game",
    "bpg": "blk_per_game",
    "blocks per game": "blk_per_game",
    "blk_per_game": "blk_per_game",
    "tov": "tov_per_game",
    "turnovers": "tov_per_game",
    "turnovers per game": "tov_per_game",
    "tov_per_game": "tov_per_game",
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
    "threes per game": "fg3m_per_game",
    "fg3m_per_game": "fg3m_per_game",
    "fg_pct": "fg_pct",
    "field goal percentage": "fg_pct",
    "field goal %": "fg_pct",
    "fg3_pct": "fg3_pct",
    "3pt_pct": "fg3_pct",
    "3p_pct": "fg3_pct",
    "three point percentage": "fg3_pct",
    "three-point percentage": "fg3_pct",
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
    "off_rating": "off_rating",
    "offense": "off_rating",
    "offensive rating": "off_rating",
    "off rating": "off_rating",
    "def_rating": "def_rating",
    "defense": "def_rating",
    "defensive rating": "def_rating",
    "def rating": "def_rating",
    "net_rating": "net_rating",
    "net": "net_rating",
    "net rating": "net_rating",
    "pace": "pace",
    "wins": "wins",
    "win_pct": "win_pct",
    "win pct": "win_pct",
    "win percentage": "win_pct",
    "winning percentage": "win_pct",
    "winning pct": "win_pct",
    "losses": "losses",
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
RECORD_STATS = {"wins", "losses", "win_pct"}
DATE_WINDOW_UNSUPPORTED_ADVANCED = {"off_rating", "def_rating", "net_rating", "pace"}
_ADVANCED_LABELS = {
    "off_rating": "Offensive rating",
    "def_rating": "Defensive rating",
    "net_rating": "Net rating",
    "pace": "Pace",
}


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


def _add_opponent_pts(work: pd.DataFrame) -> pd.DataFrame:
    """Add opponent points from trusted row context when available."""
    if "opponent_pts" in work.columns:
        work["opponent_pts"] = pd.to_numeric(work["opponent_pts"], errors="coerce")
        return work

    if {"pts", "plus_minus"}.issubset(work.columns):
        work["opponent_pts"] = pd.to_numeric(work["pts"], errors="coerce") - pd.to_numeric(
            work["plus_minus"], errors="coerce"
        )
        return work

    if {"game_id", "team_id", "opponent_team_id", "pts"}.issubset(work.columns):
        lookup = work.set_index(["game_id", "team_id"])["pts"]
        keys = list(zip(work["game_id"], work["opponent_team_id"], strict=False))
        work["opponent_pts"] = [lookup.get(key) for key in keys]
        return work

    if {"game_id", "team_abbr", "opponent_team_abbr", "pts"}.issubset(work.columns):
        lookup = work.set_index(["game_id", "team_abbr"])["pts"]
        keys = list(zip(work["game_id"], work["opponent_team_abbr"], strict=False))
        work["opponent_pts"] = [lookup.get(key) for key in keys]
        return work

    return work


def _recommended_min_games(
    target_col: str,
    season_type: str | None = None,
    date_window_active: bool = False,
    opponent_active: bool = False,
) -> int:
    if target_col in ("games_played", "wins", "losses"):
        return 1
    if date_window_active or opponent_active:
        return 3
    if _is_playoff_season_type(season_type):
        if target_col in PERCENTAGE_STATS or target_col == "win_pct":
            return 3
        return 4
    if target_col in PERCENTAGE_STATS or target_col == "win_pct":
        return 20
    return 20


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
    }
    for col in ("stl", "blk", "tov", "plus_minus"):
        if col in basic.columns:
            agg_spec[f"{col}_total"] = (col, "sum")

    # Pre-compute derived game context for aggregation
    work = basic.copy()
    work = _add_opponent_pts(work)
    if "opponent_pts" in work.columns:
        agg_spec["opponent_pts_total"] = ("opponent_pts", "sum")

    if "wl" in work.columns:
        work["_is_win"] = (work["wl"] == "W").astype(int)
        agg_spec["wins"] = ("_is_win", "sum")

    # One franchise is one row across a relocation or rename.
    work = name_by_latest_franchise(work)
    grouped = work.groupby(["team_id", "team_name", "team_abbr"], as_index=False).agg(**agg_spec)

    # Compute losses and win_pct from wins
    if "wins" in grouped.columns:
        grouped["losses"] = grouped["games_played"] - grouped["wins"]
        grouped["win_pct"] = safe_divide(grouped["wins"], grouped["games_played"], fill=None)
    else:
        grouped["wins"] = 0
        grouped["losses"] = grouped["games_played"]
        grouped["win_pct"] = None

    grouped["pts_per_game"] = grouped["pts_total"] / grouped["games_played"]
    grouped["reb_per_game"] = grouped["reb_total"] / grouped["games_played"]
    grouped["ast_per_game"] = grouped["ast_total"] / grouped["games_played"]
    for col in ("stl", "blk", "tov", "plus_minus"):
        total_col = f"{col}_total"
        if total_col in grouped.columns:
            grouped[f"{col}_per_game"] = grouped[total_col] / grouped["games_played"]
    if "opponent_pts_total" in grouped.columns:
        grouped["opponent_pts_per_game"] = grouped["opponent_pts_total"] / grouped["games_played"]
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

    return grouped


def _latest_advanced_team_rows(adv: pd.DataFrame) -> pd.DataFrame:
    work = adv.copy()

    if "as_of_date" in work.columns:
        work["_as_of_date_sort"] = pd.to_datetime(work["as_of_date"], errors="coerce")
    else:
        work["_as_of_date_sort"] = pd.NaT

    work = work.sort_values(
        by=["team_id", "_as_of_date_sort"],
        ascending=[True, False],
        na_position="last",
    ).drop_duplicates(subset=["team_id"], keep="first")

    keep_cols = [
        c
        for c in [
            "team_id",
            "team_name",
            "team_abbr",
            "games_played",
            "off_rating",
            "def_rating",
            "net_rating",
            "pace",
        ]
        if c in work.columns
    ]
    return work[keep_cols].copy()


def _merge_advanced_if_available(df: pd.DataFrame, adv_path: Path) -> pd.DataFrame:
    if not data_exists(adv_path):
        return df

    adv = data_read_csv(adv_path)
    adv = _latest_advanced_team_rows(adv)

    if adv.empty:
        return df

    merged = df.merge(adv, on="team_id", how="left", suffixes=("", "_adv"))

    for col in ["team_name", "team_abbr", "off_rating", "def_rating", "net_rating", "pace"]:
        adv_col = f"{col}_adv"
        if adv_col in merged.columns:
            if col in merged.columns:
                merged[col] = merged[col].combine_first(merged[adv_col])
            else:
                merged[col] = merged[adv_col]
            merged = merged.drop(columns=[adv_col])

    if "games_played_adv" in merged.columns:
        merged["games_played"] = pd.to_numeric(merged["games_played"], errors="coerce")
        merged["games_played_adv"] = pd.to_numeric(merged["games_played_adv"], errors="coerce")
        merged["games_played"] = merged[["games_played", "games_played_adv"]].max(
            axis=1, skipna=True
        )
        merged = merged.drop(columns=["games_played_adv"])

    return merged


def _apply_default_guardrails(
    df: pd.DataFrame,
    target_col: str,
    min_games: int,
    season_type: str | None = None,
    date_window_active: bool = False,
    opponent_active: bool = False,
    num_seasons: int = 1,
    attempt_floors: bool = True,
) -> pd.DataFrame:
    effective_min_games = max(
        min_games,
        _recommended_min_games(
            target_col,
            season_type=season_type,
            date_window_active=date_window_active,
            opponent_active=opponent_active,
        ),
    )
    df = df[df["games_played"] >= effective_min_games].copy()
    if not attempt_floors:
        # A stated attempt minimum is the qualification rule.
        return df

    fga_floor = 400 * num_seasons
    fg3a_floor = 150 * num_seasons
    fta_floor = 100 * num_seasons

    if target_col in {"fg_pct", "efg_pct", "ts_pct"} and "fga_total" in df.columns:
        df = df[df["fga_total"] >= fga_floor].copy()

    if target_col == "fg3_pct" and "fg3a_total" in df.columns:
        df = df[df["fg3a_total"] >= fg3a_floor].copy()

    if target_col == "ft_pct" and "fta_total" in df.columns:
        df = df[df["fta_total"] >= fta_floor].copy()

    return df


def _leaderboard_context_columns(target_col: str) -> list[str]:
    if target_col == "win_pct":
        return ["wins", "losses"]
    if target_col == "wins":
        return ["losses"]
    if target_col == "losses":
        return ["wins"]
    if target_col == "opponent_pts_per_game":
        return ["opponent_pts_total", "pts_per_game", "plus_minus_per_game"]
    if target_col in {"fg_pct", "efg_pct"}:
        return ["fgm_total", "fga_total"]
    if target_col == "ts_pct":
        return ["fga_total", "fta_total"]
    if target_col == "fg3_pct":
        return ["fg3m_total", "fg3a_total"]
    if target_col == "ft_pct":
        return ["ftm_total", "fta_total"]
    return []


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
    home_only: bool = False,
    away_only: bool = False,
    wins_only: bool = False,
    losses_only: bool = False,
    last_n: int | None = None,
    per_season: bool = False,
    team: str | None = None,
    min_wins: int | None = None,
    max_wins: int | None = None,
    min_attempts: float | None = None,
    min_attempts_per_game: bool = False,
    attempt_stat: str | None = None,
) -> LeaderboardResult | NoResult:
    if per_season and not season and start_season and end_season:
        # "most team points in a single season": one row per team season.
        return best_single_seasons(
            build_result,
            dict(locals()),
            target_col=_normalize_stat(stat),
            name_col="team_name",
            full_seasons_only=season_type == "Regular Season",
        )
    safe = season_type.lower().replace(" ", "_")

    try:
        seasons = resolve_seasons(season, start_season, end_season)
    except ValueError:
        return NoResult(query_class="leaderboard", reason="no_data")

    multi_season = len(seasons) > 1

    if limit <= 0:
        raise ValueError("limit must be greater than 0")
    attempt_col = None
    if min_attempts is not None:
        if min_attempts <= 0:
            raise ValueError("min_attempts must be greater than 0")
        attempt_col = attempt_qualifier_column(_normalize_stat(stat), attempt_stat)
        if attempt_col is None:
            raise ValueError(f"A shot-attempt minimum does not apply to {stat}")
    if min_games < 1:
        raise ValueError("min_games must be at least 1")

    target_col = _normalize_stat(stat)
    start_ts = _normalize_date_value(start_date)
    end_ts = _normalize_date_value(end_date)
    if start_ts is not None and end_ts is not None and start_ts > end_ts:
        raise ValueError("start_date must be less than or equal to end_date")

    date_window_active = start_ts is not None or end_ts is not None

    if multi_season and target_col in DATE_WINDOW_UNSUPPORTED_ADVANCED:
        raise ValueError(
            f"Multi-season leaderboard not supported for '{target_col}'. "
            "Use points, threes, eFG%, TS%, rebounds, or assists."
        )
    if date_window_active and target_col in DATE_WINDOW_UNSUPPORTED_ADVANCED:
        raise ValueError(
            f"Date-window leaderboard not supported for '{target_col}'. "
            "Use points, threes, eFG%, TS%, rebounds, or assists in a date window."
        )
    if opponent and target_col in DATE_WINDOW_UNSUPPORTED_ADVANCED:
        raise ValueError(
            f"Opponent-filtered leaderboard not supported for '{target_col}'. "
            "Use points, threes, eFG%, TS%, rebounds, or assists."
        )
    if (
        home_only or away_only or wins_only or losses_only
    ) and target_col in DATE_WINDOW_UNSUPPORTED_ADVANCED:
        raise ValueError(
            f"Game-filtered leaderboard not supported for '{target_col}'. "
            "Use points, threes, eFG%, TS%, rebounds, or assists."
        )

    # Load and concatenate game logs across all seasons
    frames: list[pd.DataFrame] = []
    for s in seasons:
        basic_path = Path(f"data/raw/team_game_stats/{s}_{safe}.csv")
        if data_exists(basic_path):
            # Margins (and opponent points) come from the score.
            frames.append(score_margin_plus_minus(data_read_csv(basic_path)))

    if not frames:
        return NoResult(query_class="leaderboard", reason="no_data")

    basic = pd.concat(frames, ignore_index=True)

    if "game_date" in basic.columns:
        basic["game_date"] = pd.to_datetime(basic["game_date"], errors="coerce").dt.normalize()

    if start_ts is not None and "game_date" in basic.columns:
        basic = basic[basic["game_date"] >= start_ts].copy()

    if end_ts is not None and "game_date" in basic.columns:
        basic = basic[basic["game_date"] <= end_ts].copy()

    if opponent:
        opp_mask = team_value_mask(basic, opponent, prefix="opponent_")
        basic = basic[opp_mask].copy()

    if home_only and "is_home" in basic.columns:
        basic = basic[basic["is_home"] == 1].copy()

    if away_only and "is_away" in basic.columns:
        basic = basic[basic["is_away"] == 1].copy()

    if wins_only and "wl" in basic.columns:
        basic = basic[basic["wl"] == "W"].copy()

    if losses_only and "wl" in basic.columns:
        basic = basic[basic["wl"] == "L"].copy()

    if last_n is not None and last_n > 0 and "game_date" in basic.columns:
        # Keep only each team's most recent N games
        basic = basic.sort_values(
            ["team_id", "game_date", "game_id"], ascending=[True, False, False]
        )
        basic = basic.groupby("team_id", group_keys=False).head(last_n).copy()

    if basic.empty:
        return NoResult(
            query_class="leaderboard",
            reason="no_match",
            notes=["No games matched the specified filters"],
        )

    df = _fill_aggregation_siblings(_build_from_game_logs(basic))

    game_filter_active = home_only or away_only or wins_only or losses_only or last_n is not None
    if not multi_season and not date_window_active and not opponent and not game_filter_active:
        adv_path = Path(f"data/raw/team_season_advanced/{seasons[0]}_{safe}.csv")
        df = _merge_advanced_if_available(df, adv_path)

    if "games_played" not in df.columns:
        raise ValueError("games_played column is required")

    if target_col not in df.columns:
        if (
            target_col in _ADVANCED_LABELS
            and not multi_season
            and not date_window_active
            and not opponent
            and not game_filter_active
        ):
            # "best defense this year" before the season's team ratings are
            # published: the ratings file was read and has no such rating. Say
            # which, not a column name. The board is not swapped for points
            # allowed (query guide).
            raise ValueError(
                f"{_ADVANCED_LABELS[target_col]} isn't in the {seasons[0]} "
                f"{season_type.lower()} team data; no other stat was ranked in its place."
            )
        raise ValueError(f"Column '{target_col}' not available")

    df = _apply_default_guardrails(
        df,
        target_col,
        min_games,
        season_type=season_type,
        date_window_active=date_window_active or game_filter_active,
        opponent_active=bool(opponent),
        num_seasons=len(seasons),
        attempt_floors=attempt_col is None,
    )
    if attempt_col is not None:
        df = apply_attempt_qualifier(df, attempt_col, min_attempts, min_attempts_per_game)

    df = apply_win_bounds(df, min_wins, max_wins)

    if team is not None and not df.empty:
        # "Lakers best scoring season": rank one team's seasons.
        df = df[team_value_mask(df, team)].copy()

    if df.empty:
        return NoResult(
            query_class="leaderboard",
            reason="no_match",
            notes=["No games matched the specified filters"],
        )

    out_cols = ["team_name", "team_abbr", "team_id", *dict.fromkeys(["games_played", target_col])]
    out_cols.extend(
        col
        for col in _leaderboard_context_columns(target_col)
        if col in df.columns and col not in out_cols
    )
    if (min_wins is not None or max_wins is not None) and "wins" not in out_cols:
        out_cols.append("wins")
    missing = [c for c in out_cols if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required output columns: {missing}")

    result = (
        df[out_cols]
        .sort_values(
            by=list(dict.fromkeys([target_col, "games_played", "team_name"])),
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

    if multi_season:
        current_through = compute_current_through_for_seasons(seasons, season_type)
    else:
        current_through = compute_current_through(seasons[0], season_type)

    caveats: list[str] = []
    bounds = win_bounds_caveat(min_wins, max_wins)
    if bounds:
        caveats.append(bounds)
    if attempt_col is not None:
        unit = ATTEMPT_LABEL[attempt_col] + (" per game" if min_attempts_per_game else "")
        caveats.append(f"qualified: at least {min_attempts:g} {unit}")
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
        caveats.append(f"filtered to each team's last {last_n} games")

    return LeaderboardResult(
        leaders=result,
        current_through=current_through,
        caveats=caveats,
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
