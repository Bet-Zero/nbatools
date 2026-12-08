import re
from datetime import date

import pandas as pd

from nbatools.commands._condition_utils import (
    TEAM_GAME_EXTRA_STATS,
    apply_stat_conditions,
    attach_opponent_stats,
    normalize_stat_conditions,
)
from nbatools.commands._seasons import resolve_seasons
from nbatools.commands.data_utils import (
    WINDOW_SCOPES,
    apply_last_n_sample,
    build_opponent_mask,
    filter_without_player,
    last_n_outcome,
    last_n_window_game_ids,
    load_team_games_for_seasons,
    team_value_mask,
)
from nbatools.commands.freshness import compute_current_through_for_seasons
from nbatools.commands.playoff_history import (
    apply_series_situation_filter,
    series_situation_label,
)
from nbatools.commands.structured_results import FinderResult, NoResult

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
    "oreb": "oreb",
    "dreb": "dreb",
    "fg_pct": "fg_pct",
    "fg3_pct": "fg3_pct",
    "ft_pct": "ft_pct",
    "efg_pct": "efg_pct",
    "ts_pct": "ts_pct",
    "opponent_pts": "opponent_pts",
    **TEAM_GAME_EXTRA_STATS,
}


def _ensure_stat_column(df: pd.DataFrame, stat_col: str) -> pd.DataFrame:
    """Derive stat columns that are available from team game logs."""
    if stat_col != "opponent_pts" or "opponent_pts" in df.columns:
        return df
    if {"pts", "plus_minus"}.issubset(df.columns):
        out = df.copy()
        out["opponent_pts"] = pd.to_numeric(out["pts"], errors="coerce") - pd.to_numeric(
            out["plus_minus"], errors="coerce"
        )
        return out
    raise ValueError("Missing required columns for opponent_pts")


def _normalize_date_value(value: str | None) -> pd.Timestamp | None:
    if value is None:
        return None
    ts = pd.to_datetime(value, errors="coerce")
    if pd.isna(ts):
        raise ValueError(f"Invalid date value: {value}")
    return pd.Timestamp(ts).normalize()


def _apply_filters(
    df: pd.DataFrame,
    team: str | None = None,
    opponent: str | list[str] | tuple[str, ...] | None = None,
    home_only: bool = False,
    away_only: bool = False,
    wins_only: bool = False,
    losses_only: bool = False,
    stat: str | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
    conditions: list[dict] | None = None,
    last_n: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    game_dates: list[str] | None = None,
) -> pd.DataFrame:
    out = attach_opponent_stats(df.copy(), stat, conditions)
    out["game_date"] = pd.to_datetime(out["game_date"]).dt.normalize()

    start_ts = _normalize_date_value(start_date)
    end_ts = _normalize_date_value(end_date)
    if start_ts is not None and end_ts is not None and start_ts > end_ts:
        raise ValueError("start_date must be less than or equal to end_date")

    if start_ts is not None:
        out = out[out["game_date"] >= start_ts].copy()

    if end_ts is not None:
        out = out[out["game_date"] <= end_ts].copy()

    if game_dates is not None:
        if not isinstance(game_dates, list) or not game_dates:
            raise ValueError("game_dates must be a nonempty list of ISO calendar dates")
        if any(
            not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day)
            for day in game_dates
        ):
            raise ValueError("game_dates requires valid ISO calendar dates")
        try:
            dates = [pd.Timestamp(date.fromisoformat(day)) for day in game_dates]
        except (TypeError, ValueError) as exc:
            raise ValueError("game_dates requires valid ISO calendar dates") from exc
        out = out[out["game_date"].isin(dates)].copy()

    if team:
        team_upper = team.upper()
        out = out[team_value_mask(out, team_upper)].copy()

    if opponent:
        out = out[build_opponent_mask(out, opponent)].copy()

    if home_only:
        out = out[out["is_home"] == 1].copy()

    if away_only:
        out = out[out["is_away"] == 1].copy()

    if wins_only:
        out = out[out["wl"] == "W"].copy()

    if losses_only:
        out = out[out["wl"] == "L"].copy()

    if stat:
        stat = stat.lower()
        if stat not in ALLOWED_STATS:
            raise ValueError(f"Unsupported stat: {stat}")
        stat_col = ALLOWED_STATS[stat]

        out = _ensure_stat_column(out, stat_col)

        if min_value is not None:
            out = out[out[stat_col] >= min_value].copy()

        if max_value is not None:
            out = out[out[stat_col] <= max_value].copy()

    if conditions:
        out = apply_stat_conditions(
            out,
            conditions,
            ALLOWED_STATS,
            prepare_stat_column=_ensure_stat_column,
        )

    if out.empty:
        return out

    out = out.sort_values(["game_date", "game_id"], ascending=[False, False]).copy()

    if last_n is not None:
        if last_n <= 0:
            raise ValueError("last_n must be greater than 0")
        out = out.head(last_n).copy()

    return out


def build_result(
    season: str | None = None,
    start_season: str | None = None,
    end_season: str | None = None,
    season_type: str = "Regular Season",
    team: str | None = None,
    opponent: str | None = None,
    without_player: str | None = None,
    home_only: bool = False,
    away_only: bool = False,
    wins_only: bool = False,
    losses_only: bool = False,
    stat: str | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
    conditions: list[dict] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 25,
    sort_by: str = "game_date",
    ascending: bool = False,
    last_n: int | None = None,
    last_n_scope: str = "qualifying",
    series_situation: str | None = None,
    per_season_limit: int | None = None,
    game_dates: list[str] | None = None,
    without_player_reason: str | None = None,
    _reported_reason_evidence: dict | None = None,
    membership_player: str | None = None,
) -> FinderResult | NoResult:
    from nbatools.commands.data_utils import validate_last_n_scope

    validate_last_n_scope(last_n_scope)
    seasons = resolve_seasons(season, start_season, end_season)

    if home_only and away_only:
        return NoResult(
            query_class="finder",
            reason="unsupported",
            result_status="no_result",
            notes=["Cannot use both home_only and away_only"],
        )

    if wins_only and losses_only:
        return NoResult(
            query_class="finder",
            reason="unsupported",
            result_status="no_result",
            notes=["Cannot use both wins_only and losses_only"],
        )

    if sort_by not in {"game_date", "stat"}:
        return NoResult(
            query_class="finder",
            reason="unsupported",
            result_status="no_result",
            notes=["sort_by must be either 'game_date' or 'stat'"],
        )

    try:
        df = load_team_games_for_seasons(seasons, season_type)
    except FileNotFoundError:
        return NoResult(query_class="finder", reason="no_data")
    df = apply_series_situation_filter(df, seasons, series_situation)

    required = [
        "game_id",
        "game_date",
        "season",
        "season_type",
        "team_id",
        "team_abbr",
        "team_name",
        "opponent_team_id",
        "opponent_team_abbr",
        "opponent_team_name",
        "is_home",
        "is_away",
        "wl",
    ]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    if membership_player is not None:
        if last_n is not None and last_n_scope in WINDOW_SCOPES:
            raise ValueError("Original last-N windows across membership clubs are not supported")
        if without_player not in (None, membership_player) or without_player_reason is not None:
            raise ValueError("Membership missed-game scope requires one participation subject")
        from nbatools.commands._box_score_participation import missed_games

        scoped = _apply_filters(
            df,
            team=team,
            opponent=opponent,
            home_only=home_only,
            away_only=away_only,
            wins_only=wins_only,
            losses_only=losses_only,
            stat=stat,
            min_value=min_value,
            max_value=max_value,
            conditions=conditions,
            start_date=start_date,
            end_date=end_date,
            game_dates=game_dates,
        )
        df = missed_games(scoped, membership_player, seasons, season_type, team_named=bool(team))
        without_player = None

    if without_player_reason is not None:
        scoped = _apply_filters(
            df,
            team=team,
            opponent=opponent,
            home_only=home_only,
            away_only=away_only,
            start_date=start_date,
            end_date=end_date,
            game_dates=game_dates,
        )
        df = filter_without_player(
            scoped,
            without_player,
            seasons,
            season_type,
            team=team,
            opponent=opponent,
            without_player_reason=without_player_reason,
            reason_evidence=_reported_reason_evidence,
        )
        without_player = None  # Already qualified before positive/stat intersections.

    window_game_ids = None
    if last_n is not None and last_n_scope in WINDOW_SCOPES:
        sample = _apply_filters(
            df=df,
            team=team,
            opponent=opponent,
            home_only=home_only,
            away_only=away_only,
            start_date=start_date,
            end_date=end_date,
            game_dates=game_dates,
        )
        if without_player and not sample.empty:
            sample = filter_without_player(
                sample, without_player, seasons, season_type, team=team, opponent=opponent
            )
        window_game_ids = last_n_window_game_ids(
            sample, last_n, last_n_outcome(last_n_scope, wins_only, losses_only)
        )

    df = _apply_filters(
        df=df,
        team=team,
        opponent=opponent,
        home_only=home_only,
        away_only=away_only,
        wins_only=wins_only,
        losses_only=losses_only,
        stat=stat,
        min_value=min_value,
        max_value=max_value,
        conditions=conditions,
        start_date=start_date,
        end_date=end_date,
        game_dates=game_dates,
    )

    if without_player and not df.empty:
        df = filter_without_player(
            df, without_player, seasons, season_type, team=team, opponent=opponent
        )

    # Last N runs after every filter: on the qualifying games, or (window
    # scope) on the N most recent games in play.
    if last_n is not None and not df.empty:
        df = apply_last_n_sample(df, last_n, window_game_ids)

    if df.empty:
        return NoResult(
            query_class="finder",
            metadata={},
        )

    stat_col = None
    if stat:
        stat_col = ALLOWED_STATS[stat.lower()]

    if sort_by == "game_date":
        df = df.sort_values(["game_date", "game_id"], ascending=[ascending, ascending]).copy()
    else:
        if stat_col is None:
            raise ValueError("sort_by='stat' requires --stat")
        df = df.sort_values([stat_col, "game_date"], ascending=[ascending, ascending]).copy()

    if per_season_limit is not None and sort_by == "stat":
        # "biggest win each season": each season's top games, newest season
        # first, in place of the span's top games.
        df = df.groupby("season", sort=False).head(per_season_limit)
        df = df.sort_values("season", ascending=False, kind="stable").copy()
        limit = None

    df = df.reset_index(drop=True)
    df.insert(0, "rank", range(1, len(df) + 1))

    # How many games matched before the row limit, for the natural-query
    # layer to say so when a plain list was cut ("Westbrook triple doubles in
    # 2016-17": 42 games, 25 listed). It knows whether a number was asked.
    cut_from: dict[str, object] = {}
    if limit is not None:
        if len(df) > limit:
            cut_from = {
                "matching_games": len(df),
                "shown_games": limit,
                "shown_order": (
                    ("earliest" if ascending else "most recent") if sort_by == "game_date" else None
                ),
            }
        df = df.head(limit).copy()

    output_cols = [
        "rank",
        "game_date",
        "game_id",
        "season",
        "season_type",
        "team_name",
        "team_abbr",
        "opponent_team_name",
        "opponent_team_abbr",
        "is_home",
        "is_away",
        "wl",
        "pts",
        "opponent_pts",
        "reb",
        "ast",
        "fgm",
        "fga",
        "fg3m",
        "fg3a",
        "ftm",
        "fta",
        "oreb",
        "dreb",
        "stl",
        "blk",
        "tov",
        "plus_minus",
        "fg_pct",
        "fg3_pct",
        "ft_pct",
        "efg_pct",
        "ts_pct",
    ]
    # The opponent's number a list ranks or filters by ("most opponent
    # turnovers", "when the opponent made 15 threes") is shown with the row.
    shown_opponent = [
        name
        for name in [stat_col, *(c.get("stat") for c in normalize_stat_conditions(conditions))]
        # "games with 230 combined points": the game's total is shown too.
        if name
        and (str(name).startswith("opponent_") or name == "game_total_pts")
        and name not in output_cols
    ]
    output_cols = [c for c in [*output_cols, *dict.fromkeys(shown_opponent)] if c in df.columns]

    current_through = compute_current_through_for_seasons(seasons, season_type)

    return FinderResult(
        games=df[output_cols].copy(),
        metadata={"row_limit_cut": cut_from} if cut_from else {},
        current_through=current_through,
        caveats=(
            [f"playoff series situation: {series_situation_label(series_situation)}"]
            if series_situation
            else []
        ),
    )


def run(
    season: str | None = None,
    start_season: str | None = None,
    end_season: str | None = None,
    season_type: str = "Regular Season",
    team: str | None = None,
    opponent: str | None = None,
    home_only: bool = False,
    away_only: bool = False,
    wins_only: bool = False,
    losses_only: bool = False,
    stat: str | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 25,
    sort_by: str = "game_date",
    ascending: bool = False,
    last_n: int | None = None,
    game_dates: list[str] | None = None,
) -> None:
    result = build_result(
        season=season,
        start_season=start_season,
        end_season=end_season,
        season_type=season_type,
        team=team,
        opponent=opponent,
        home_only=home_only,
        away_only=away_only,
        wins_only=wins_only,
        losses_only=losses_only,
        stat=stat,
        min_value=min_value,
        max_value=max_value,
        start_date=start_date,
        end_date=end_date,
        game_dates=game_dates,
        limit=limit,
        sort_by=sort_by,
        ascending=ascending,
        last_n=last_n,
    )
    if isinstance(result, NoResult):
        print("no matching games")
        return
    print(result.to_labeled_text(), end="")
