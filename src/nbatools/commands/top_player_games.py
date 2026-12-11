from pathlib import Path

import pandas as pd

from nbatools.commands._seasons import resolve_seasons
from nbatools.commands.data_utils import team_value_mask
from nbatools.commands.freshness import compute_current_through_for_seasons
from nbatools.commands.playoff_history import (
    apply_series_situation_filter,
    series_situation_label,
)
from nbatools.commands.structured_results import LeaderboardResult, NoResult
from nbatools.data_source import data_exists, data_read_csv

ALLOWED_STATS = {
    "pts": "pts",
    "reb": "reb",
    "ast": "ast",
    "stl": "stl",
    "blk": "blk",
    "fgm": "fgm",
    "fga": "fga",
    "fg3m": "fg3m",
    "fg3a": "fg3a",
    "ftm": "ftm",
    "fta": "fta",
    "tov": "tov",
    "pf": "pf",
    "minutes": "minutes",
    "plus_minus": "plus_minus",
}


def _select_output_columns(
    df: pd.DataFrame,
    required: list[str],
    optional: list[str],
) -> list[str]:
    missing = [col for col in required if col not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns for output: {missing}")

    selected: list[str] = []
    for col in [*required, *optional]:
        if col not in df.columns or col in selected:
            continue
        selected.append(col)
    return selected


def _load_season_games(season: str, safe: str, path: Path) -> pd.DataFrame:
    df = data_read_csv(path)

    # Some player game logs lack a 'wl' column. Derive it from team game stats
    # when available so filters and result displays can share the same context.
    if "wl" not in df.columns:
        team_path = Path(f"data/raw/team_game_stats/{season}_{safe}.csv")
        if data_exists(team_path):
            team_wl = data_read_csv(team_path, usecols=["game_id", "team_id", "wl"])
            team_wl = team_wl.drop_duplicates(subset=["game_id", "team_id"])
            df = df.merge(team_wl, on=["game_id", "team_id"], how="left")
    return df


def build_result(
    season: str | None,
    stat: str,
    limit: int = 10,
    season_type: str = "Regular Season",
    ascending: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
    home_only: bool = False,
    away_only: bool = False,
    wins_only: bool = False,
    losses_only: bool = False,
    last_n: int | None = None,
    opponent: str | None = None,
    min_value: float | None = None,
    start_season: str | None = None,
    end_season: str | None = None,
    series_situation: str | None = None,
    most_recent: bool = False,
) -> LeaderboardResult | NoResult:
    """Rank single player games by ``stat``.

    ``most_recent`` lists the qualifying games newest first instead ("the
    last time someone scored 50"): the bar filters first, then the dates
    order what is left, and ``limit`` counts games (every player who cleared
    the bar in them is listed).
    """
    safe = season_type.lower().replace(" ", "_")
    # "most points in a game since 2000" ranks every game in the span.
    seasons = resolve_seasons(season, start_season, end_season)
    paths = {s: Path(f"data/raw/player_game_stats/{s}_{safe}.csv") for s in seasons}
    paths = {s: path for s, path in paths.items() if data_exists(path)}

    if not paths:
        return NoResult(query_class="leaderboard", reason="no_data")

    stat = stat.lower().strip()
    if stat not in ALLOWED_STATS:
        allowed = ", ".join(sorted(ALLOWED_STATS.keys()))
        return NoResult(
            query_class="leaderboard",
            reason="unsupported",
            result_status="no_result",
            notes=[f"Unsupported stat '{stat}'. Allowed stats: {allowed}"],
        )

    if limit <= 0:
        return NoResult(
            query_class="leaderboard",
            reason="unsupported",
            result_status="no_result",
            notes=["limit must be greater than 0"],
        )

    frames = [_load_season_games(s, safe, path) for s, path in paths.items()]
    df = frames[0] if len(frames) == 1 else pd.concat(frames, ignore_index=True)
    if series_situation:
        df = apply_series_situation_filter(df, list(paths), series_situation)

    col = ALLOWED_STATS[stat]
    if col not in df.columns:
        raise ValueError(f"Column '{col}' not found in player game stats")

    # Apply filters
    if "game_date" in df.columns:
        df["game_date"] = pd.to_datetime(df["game_date"], errors="coerce")

    if start_date is not None and "game_date" in df.columns:
        df = df[df["game_date"] >= pd.to_datetime(start_date)].copy()

    if end_date is not None and "game_date" in df.columns:
        df = df[df["game_date"] <= pd.to_datetime(end_date)].copy()

    if opponent:
        opp_mask = team_value_mask(df, opponent, prefix="opponent_")
        df = df[opp_mask].copy()

    if home_only and "is_home" in df.columns:
        df = df[df["is_home"] == 1].copy()

    if away_only and "is_away" in df.columns:
        df = df[df["is_away"] == 1].copy()

    if wins_only and "wl" in df.columns:
        df = df[df["wl"] == "W"].copy()

    if losses_only and "wl" in df.columns:
        df = df[df["wl"] == "L"].copy()

    if last_n is not None and last_n > 0 and "game_date" in df.columns:
        df = df.sort_values(["game_date", "game_id"], ascending=[False, False]).head(last_n).copy()

    if min_value is not None:
        df = df[pd.to_numeric(df[col], errors="coerce") >= min_value].copy()

    if df.empty:
        return NoResult(
            query_class="leaderboard",
            reason="no_match",
            notes=["No games matched the specified filters"],
        )

    required_cols = [
        "player_name",
        "player_id",
        "team_abbr",
        "game_date",
        "game_id",
        col,
        "opponent_team_abbr",
        "is_home",
        "is_away",
        "season",
        "season_type",
    ]
    optional_cols = [
        "team_id",
        "team_name",
        "opponent_team_id",
        "opponent_team_name",
        "wl",
        "minutes",
        "pts",
        "reb",
        "ast",
        "stl",
        "blk",
        "fgm",
        "fga",
        "fg3m",
        "fg3a",
        "ftm",
        "fta",
        "tov",
        "pf",
        "plus_minus",
        "fg_pct",
        "fg3_pct",
        "ft_pct",
        "efg_pct",
        "ts_pct",
    ]
    out_cols = _select_output_columns(df, required_cols, optional_cols)

    if most_recent:
        # ``limit`` counts games here: every player who cleared the bar in
        # those games, best first ("last time someone scored 35" when two did
        # in that game).
        order = df[out_cols].sort_values(
            by=["game_date", "game_id", col, "player_name"],
            ascending=[False, False, False, True],
        )
        games = order["game_id"].drop_duplicates().head(limit)
        order = order[order["game_id"].isin(games)]
        limit = len(order)
    else:
        order = df[out_cols].sort_values(
            by=[col, "game_date", "player_name"],
            ascending=[ascending, True, True],
        )
    result = order.head(limit).reset_index(drop=True)

    result.insert(0, "rank", range(1, len(result) + 1))

    current_through = compute_current_through_for_seasons(list(paths), season_type)

    caveats: list[str] = []
    if len(paths) > 1:
        caveats.append(f"single games ranked across {min(paths)} to {max(paths)}")
    if series_situation:
        caveats.append(f"playoff series situation: {series_situation_label(series_situation)}")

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
    ascending: bool = False,
) -> None:
    result = build_result(
        season=season,
        stat=stat,
        limit=limit,
        season_type=season_type,
        ascending=ascending,
    )
    if isinstance(result, NoResult):
        print("no matching games")
        return
    print(result.to_labeled_text(), end="")
