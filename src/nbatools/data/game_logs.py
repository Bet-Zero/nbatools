"""Season game-log readers and player/team box-score joins."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pandas as pd

from nbatools.data.data_source import (
    data_exists,
    data_prefetch,
    data_read_csv,
    data_source_cache_key,
)
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.identity.players import canonicalize_player_names
from nbatools.data.schemas import normalize_season_type
from nbatools.statistics.shooting import add_advanced_pct_columns


def _combine_cached_frames(
    frames: list[pd.DataFrame],
    *,
    empty_factory: Callable[[], pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """Return caller-owned results without retaining a combined range frame."""
    if not frames:
        if empty_factory is None:
            raise ValueError("At least one cached season frame is required")
        return empty_factory()
    if len(frames) == 1:
        return frames[0].copy()
    return pd.concat(frames, ignore_index=True)


def _season_frame_cache_key(
    dataset: str,
    data_root: str,
    season_type: str,
    season: str,
) -> tuple[str, str, str, str]:
    return (dataset, data_root, normalize_season_type(season_type), season)


def _require_season_files(
    seasons: list[str],
    season_type: str,
    *,
    directory: str,
    dataset: str,
) -> None:
    safe = normalize_season_type(season_type)
    missing_paths = [
        f"{directory}/{season}_{safe}.csv"
        for season in seasons
        if not data_exists(f"{directory}/{season}_{safe}.csv")
    ]
    if missing_paths:
        raise FileNotFoundError(
            f"Missing {dataset} files for requested slice: " + ", ".join(missing_paths)
        )


def score_margin_plus_minus(df: pd.DataFrame) -> pd.DataFrame:
    """A team's plus-minus is its final margin: its points minus the other
    team's in the same game.

    The source column disagrees with the score in some games (fractional
    values, a wrong sign: 2021-22 to 2023-24 hold 9 to 20 such rows a
    season), so the margin comes from the two rows' points where both are
    present; a game without both rows keeps the stored value.
    """
    if not {"game_id", "pts", "plus_minus"} <= set(df.columns) or df.empty:
        return df
    pts = pd.to_numeric(df["pts"], errors="coerce")
    games = df["game_id"]
    rows = games.map(games.value_counts())
    game_pts = pts.groupby(games).transform("sum")
    margin = pts - (game_pts - pts)
    usable = (rows == 2) & pts.notna() & pts.groupby(games).transform("count").eq(2)
    team_key = next((c for c in ("team_id", "team_abbr") if c in df.columns), None)
    if team_key is not None:
        # Two rows of one team (its opponent's missing) are not a game's score.
        usable &= df[team_key].groupby(games).transform("nunique").eq(2)
    out = df.copy()
    out["plus_minus"] = margin.where(usable, pd.to_numeric(df["plus_minus"], errors="coerce"))
    return out


def _load_team_games_cached(season: str, season_type: str, data_root: str) -> pd.DataFrame:
    def load() -> pd.DataFrame:
        safe = normalize_season_type(season_type)
        path = f"data/raw/team_game_stats/{season}_{safe}.csv"
        df = score_margin_plus_minus(data_read_csv(path))
        # Historical extracts may carry the season only in the partition name.
        if "season" not in df:
            df["season"] = season
        if "season_type" not in df:
            df["season_type"] = season_type
        return add_advanced_pct_columns(df, zero_attempts=None)

    return FRAME_CACHE.get_or_load(
        _season_frame_cache_key("team_games", data_root, season_type, season), load
    )


def load_team_games_for_seasons(seasons: list[str], season_type: str) -> pd.DataFrame:
    """Load and concatenate team_game_stats CSVs for the given seasons."""
    data_root = data_source_cache_key()
    safe = normalize_season_type(season_type)
    available = [s for s in seasons if data_exists(f"data/raw/team_game_stats/{s}_{safe}.csv")]
    data_prefetch(f"data/raw/team_game_stats/{season}_{safe}.csv" for season in available)
    frames = [_load_team_games_cached(season, season_type, data_root) for season in available]
    if not frames:
        joined = ", ".join(seasons)
        raise FileNotFoundError(f"No team_game_stats files found for seasons: {joined}")
    return _combine_cached_frames(frames)


def _load_player_games_cached(season: str, season_type: str, data_root: str) -> pd.DataFrame:
    def load() -> pd.DataFrame:
        safe = normalize_season_type(season_type)
        path = f"data/raw/player_game_stats/{season}_{safe}.csv"
        df = canonicalize_player_names(data_read_csv(path))

        team_stats_path = f"data/raw/team_game_stats/{season}_{safe}.csv"
        if not data_exists(team_stats_path):
            raise FileNotFoundError(f"Missing team stats file: {team_stats_path}")

        team_stats = score_margin_plus_minus(data_read_csv(team_stats_path))
        # The team's final margin rides along for "games the Lakers won by 10+".
        team_columns = ["game_id", "team_id", "wl"]
        if "plus_minus" in team_stats.columns:
            team_stats = team_stats.rename(columns={"plus_minus": "team_plus_minus"})
            team_columns.append("team_plus_minus")
        team_stats = team_stats[team_columns].drop_duplicates(subset=["game_id", "team_id"])
        df = df.merge(team_stats, on=["game_id", "team_id"], how="left", suffixes=("", "_team"))

        if "wl_team" in df.columns:
            if "wl" in df.columns:
                df["wl"] = df["wl"].combine_first(df["wl_team"])
            else:
                df["wl"] = df["wl_team"]
            df = df.drop(columns=["wl_team"])

        df = add_advanced_pct_columns(df, zero_attempts=None)
        return add_usage_ast_reb_rate_columns(df, seasons=[season], season_type=season_type)

    return FRAME_CACHE.get_or_load(
        _season_frame_cache_key("player_games", data_root, season_type, season), load
    )


def attach_player_game_context_stats(
    df: pd.DataFrame, wanted: Any, *, strict: bool = False
) -> pd.DataFrame:
    """Add the ``team_<stat>`` / ``opponent_<stat>`` columns named in *wanted*.

    Player rows carry only their own box score; "games when the Lakers score
    120" or "when opponents make 15 threes" read the team rows of the same
    game, joined on the player's team and on his opponent.
    """
    from nbatools.data.schemas import PLAYER_GAME_CONTEXT_STATS

    wanted = {str(w).lower() for w in wanted or () if w}
    names = [n for n in PLAYER_GAME_CONTEXT_STATS if n in wanted and n not in df.columns]
    keys = {"game_id", "team_id", "opponent_team_id", "season", "season_type"}
    if not names:
        return df
    if df.empty or not keys.issubset(df.columns):
        # No games to join ("Kawhi games when they score 120" off the data):
        # the columns still exist, so the filter finds nothing.
        return df.assign(**{name: pd.Series(dtype="float64", index=df.index) for name in names})
    bases = sorted({n.split("_", 1)[1] for n in names})
    parts = []
    for season_type, group in df.groupby("season_type", sort=False):
        team = load_team_games_for_seasons(
            sorted(group["season"].astype(str).unique()), season_type
        )
        context_keys = ["game_date", "opponent_team_id"] if strict else []
        if strict and any(c not in team for c in context_keys):
            raise FileNotFoundError("Requested team context lacks date/opponent identity coverage")
        parts.append(
            team[["game_id", "team_id", *context_keys, *[b for b in bases if b in team.columns]]]
        )
    team = pd.concat(parts, ignore_index=True)
    out = df.copy()
    team["game_id"] = team["game_id"].astype(out["game_id"].dtype)
    team["team_id"] = team["team_id"].astype(out["team_id"].dtype)
    if strict and (
        team[["game_id", "team_id"]].isna().any().any()
        or team.duplicated(["game_id", "team_id"]).any()
    ):
        raise FileNotFoundError("Requested team/opponent context has ambiguous game/team keys")
    team = team.drop_duplicates(subset=["game_id", "team_id"])
    if strict and out.team_id.eq(out.opponent_team_id).any():
        raise FileNotFoundError("A player's team cannot be its own opponent")
    for side, key in (("team", "team_id"), ("opponent", "opponent_team_id")):
        side_names = [n for n in names if n.startswith(f"{side}_")]
        if not side_names:
            continue
        columns = {n.split("_", 1)[1]: n for n in side_names if n.split("_", 1)[1] in team}
        metadata = (
            {"game_date": "_context_date", "opponent_team_id": "_context_other"} if strict else {}
        )
        side_frame = team[["game_id", "team_id", *metadata, *columns]].rename(
            columns={"team_id": key, **metadata, **columns}
        )
        merged = out.merge(side_frame, on=["game_id", key], how="left")
        merged.index = out.index
        if strict:
            other_key = "opponent_team_id" if side == "team" else "team_id"
            dates = pd.to_datetime(merged["_context_date"], errors="coerce")
            player_dates = pd.to_datetime(merged["game_date"], errors="coerce")
            if not (dates.eq(player_dates) & merged["_context_other"].eq(merged[other_key])).all():
                raise FileNotFoundError(
                    "Requested context does not match the same game's date and opposing identities"
                )
            merged = merged.drop(columns=list(metadata.values()))
        out = merged
    return out


def load_player_games_for_seasons(
    seasons: list[str], season_type: str, *, player: str | None = None
) -> pd.DataFrame:
    """Load player_game_stats CSVs, merge win/loss from team stats, add pct columns.

    ``player`` keeps only the rows that player's selection could use from each
    season before combining, so a career sample never concatenates every
    league-wide season frame. Callers still select the player afterwards.
    """
    data_root = data_source_cache_key()
    safe = normalize_season_type(season_type)
    available = [s for s in seasons if data_exists(f"data/raw/player_game_stats/{s}_{safe}.csv")]
    if player and len(available) > 1:
        from nbatools.data.identity.entity_resolution import player_seasons_for_name

        candidate_seasons = player_seasons_for_name(player, available)
        if candidate_seasons is not None:
            available = [season for season in available if season in candidate_seasons]
    data_prefetch(
        f"data/raw/{kind}/{season}_{safe}.csv"
        for season in available
        for kind in ("player_game_stats", "team_game_stats", "player_season_advanced")
    )
    frames = [_load_player_games_cached(season, season_type, data_root) for season in available]
    if not frames:
        joined = ", ".join(seasons)
        raise FileNotFoundError(f"No player_game_stats files found for seasons: {joined}")
    if player:
        from nbatools.data.identity.players import player_rows_prefilter

        frames = player_rows_prefilter(frames, player)
        if len(frames) > 1:
            return pd.concat(frames, ignore_index=True)
    return _combine_cached_frames(frames)


def add_usage_ast_reb_rate_columns(
    df: pd.DataFrame,
    seasons: list[str] | tuple[str, ...],
    season_type: str,
) -> pd.DataFrame:
    """Merge usage/ast/reb rate columns from player_season_advanced files."""
    out = df.copy()
    safe = normalize_season_type(season_type)
    frames: list[pd.DataFrame] = []

    for season in seasons:
        adv_path = f"data/raw/player_season_advanced/{season}_{safe}.csv"
        if not data_exists(adv_path):
            continue

        adv = data_read_csv(adv_path)

        rename_map: dict[str, str] = {}
        if "usage_rate" in adv.columns:
            rename_map["usage_rate"] = "usg_pct"
        if "ast_pct" in adv.columns:
            rename_map["ast_pct"] = "ast_pct"
        elif "assist_percentage" in adv.columns:
            rename_map["assist_percentage"] = "ast_pct"
        if "reb_pct" in adv.columns:
            rename_map["reb_pct"] = "reb_pct"
        elif "rebound_percentage" in adv.columns:
            rename_map["rebound_percentage"] = "reb_pct"

        if not rename_map:
            continue

        keep_cols = [
            c for c in ["season", "player_id", "team_id", *rename_map.keys()] if c in adv.columns
        ]
        adv = adv[keep_cols].rename(columns=rename_map).drop_duplicates()

        if {"season", "player_id", "team_id"}.issubset(adv.columns):
            frames.append(adv)

    if not frames:
        return out

    adv_all = pd.concat(frames, ignore_index=True).drop_duplicates()
    out = out.merge(
        adv_all,
        on=["season", "player_id", "team_id"],
        how="left",
    )
    return out
