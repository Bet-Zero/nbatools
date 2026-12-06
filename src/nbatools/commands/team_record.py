"""Team record query module.

Provides record-oriented aggregation for teams across historical spans,
opponent contexts, and contextual samples.

Capabilities:
- Single team record (wins/losses/win_pct) over any span
- Team-vs-team matchup record over any span
- Record in contextual samples (e.g., "record when scoring 120+")
- Record leaderboard (ranking all teams by win_pct / wins / losses)

All functions return structured result objects (SummaryResult,
ComparisonResult, LeaderboardResult, NoResult).
"""

from __future__ import annotations

import math
import re

import pandas as pd

from nbatools.commands._condition_utils import (
    TEAM_GAME_EXTRA_STATS,
    apply_stat_conditions,
    attach_opponent_stats,
)
from nbatools.commands._franchise import franchise_caveat, name_by_latest_franchise
from nbatools.commands._seasons import resolve_seasons
from nbatools.commands._single_season_boards import (
    apply_win_bounds,
    best_single_seasons,
    win_bounds_caveat,
)
from nbatools.commands.aggregate_metrics import (
    add_aggregate_metric_fields,
    compute_grouped_rate_metrics,
)
from nbatools.commands.data_utils import (
    WINDOW_SCOPES,
    apply_last_n_sample,
    apply_schedule_context_filters,
    apply_team_clutch_filter,
    build_clutch_filter_coverage_note,
    build_opponent_mask,
    build_period_filter_coverage_note,
    build_schedule_context_filter_coverage_notes,
    describe_opponent_filter,
    filter_period_rows,
    filter_with_player,
    filter_without_player,
    last_n_outcome,
    last_n_window_game_ids,
    load_team_game_period_stats_for_seasons,
    load_team_games_for_seasons,
    period_coverage_failure,
    period_window_label,
    resolve_opponent_quality_tokens,
    sample_season_span,
    season_opponent_token,
    team_value_mask,
)
from nbatools.commands.freshness import compute_current_through_for_seasons
from nbatools.commands.game_summary import _build_game_log_section
from nbatools.commands.playoff_history import (
    apply_series_situation_filter,
    series_situation_label,
)
from nbatools.commands.structured_results import (
    ComparisonResult,
    LeaderboardResult,
    NoResult,
    SummaryResult,
)

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_EMPTY_SAMPLE_NOTE = "No games matched the specified filters"

TEAM_RECORD_FILTER_STATS = {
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


def _normalize_date_value(value: str | None) -> pd.Timestamp | None:
    if value is None:
        return None
    ts = pd.to_datetime(value, errors="coerce")
    if pd.isna(ts):
        raise ValueError(f"Invalid date value: {value}")
    return pd.Timestamp(ts).normalize()


def _prepare_condition_column(out: pd.DataFrame, stat_col: str) -> pd.DataFrame:
    if stat_col == "opponent_pts" and "opponent_pts" not in out.columns:
        if {"pts", "plus_minus"}.issubset(out.columns):
            out = out.copy()
            out["opponent_pts"] = pd.to_numeric(out["pts"], errors="coerce") - pd.to_numeric(
                out["plus_minus"], errors="coerce"
            )
    return out


def _apply_game_filters(
    df: pd.DataFrame,
    *,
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
    start_date: str | None = None,
    end_date: str | None = None,
    season_type: str | None = None,
) -> pd.DataFrame:
    """Filter a game-log DataFrame by standard criteria."""
    out = attach_opponent_stats(df.copy(), stat, conditions)
    if "game_date" in out.columns:
        out["game_date"] = pd.to_datetime(out["game_date"], errors="coerce").dt.normalize()

    start_ts = _normalize_date_value(start_date)
    end_ts = _normalize_date_value(end_date)
    if start_ts is not None and end_ts is not None and start_ts > end_ts:
        raise ValueError("start_date must be <= end_date")

    if start_ts is not None and "game_date" in out.columns:
        out = out[out["game_date"] >= start_ts].copy()
    if end_ts is not None and "game_date" in out.columns:
        out = out[out["game_date"] <= end_ts].copy()

    if team:
        t = team.upper()
        out = out[team_value_mask(out, t)].copy()

    if opponent:
        out = out[build_opponent_mask(out, opponent)].copy()

    if home_only and "is_home" in out.columns:
        out = out[out["is_home"] == 1].copy()
    if away_only and "is_away" in out.columns:
        out = out[out["is_away"] == 1].copy()
    if wins_only and "wl" in out.columns:
        out = out[out["wl"] == "W"].copy()
    if losses_only and "wl" in out.columns:
        out = out[out["wl"] == "L"].copy()

    if stat and (min_value is not None or max_value is not None):
        stat_key = stat.lower()
        if stat_key not in TEAM_RECORD_FILTER_STATS:
            raise ValueError(f"Unsupported stat: {stat}")

        stat_col = TEAM_RECORD_FILTER_STATS[stat_key]
        if stat_col == "opponent_pts" and "opponent_pts" not in out.columns:
            if {"pts", "plus_minus"}.issubset(out.columns):
                out["opponent_pts"] = pd.to_numeric(out["pts"], errors="coerce") - pd.to_numeric(
                    out["plus_minus"], errors="coerce"
                )
            else:
                raise ValueError("Missing required columns for opponent_pts")

        if stat_col not in out.columns:
            raise ValueError(f"Unsupported stat for team record data: {stat}")

        values = pd.to_numeric(out[stat_col], errors="coerce")
        mask = pd.Series(True, index=out.index)
        if min_value is not None:
            mask &= values >= min_value
        if max_value is not None:
            mask &= values <= max_value
        out = out[mask].copy()

    if conditions:
        out = apply_stat_conditions(
            out, conditions, TEAM_RECORD_FILTER_STATS, prepare_stat_column=_prepare_condition_column
        )

    return out


def _compute_record(df: pd.DataFrame) -> dict:
    """Compute wins/losses/win_pct from a filtered game log."""
    if df.empty:
        return {"games": 0, "wins": 0, "losses": 0, "win_pct": None}
    games = len(df)
    wins = int((df["wl"] == "W").sum())
    losses = int((df["wl"] == "L").sum())
    win_pct = round(wins / games, 3) if games > 0 else None
    return {"games": games, "wins": wins, "losses": losses, "win_pct": win_pct}


def _stat_averages(df: pd.DataFrame) -> dict:
    """Compute per-game stat averages for a game sample."""
    avgs: dict = {}
    for col in ("pts", "reb", "ast", "fg3m", "stl", "blk", "tov", "plus_minus"):
        if col in df.columns:
            avgs[f"{col}_avg"] = round(df[col].mean(), 3)
    return add_aggregate_metric_fields(avgs, df, ["efg_pct", "ts_pct"])


def _empty_sample_result(query_class: str, *, notes: list[str] | None = None) -> NoResult:
    combined_notes = list(notes or [])
    combined_notes.append(_EMPTY_SAMPLE_NOTE)
    return NoResult(
        query_class=query_class,
        reason="no_match",
        notes=combined_notes,
    )


# ---------------------------------------------------------------------------
# Public API: team record summary
# ---------------------------------------------------------------------------


def build_team_record_result(
    *,
    team: str,
    season: str | None = None,
    start_season: str | None = None,
    end_season: str | None = None,
    season_type: str = "Regular Season",
    opponent: str | list[str] | tuple[str, ...] | None = None,
    with_player: str | None = None,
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
    clutch: bool = False,
    quarter: str | None = None,
    half: str | None = None,
    back_to_back: bool = False,
    rest_days: str | int | None = None,
    one_possession: bool = False,
    nationally_televised: bool = False,
    last_n: int | None = None,
    last_n_scope: str = "qualifying",
    series_situation: str | None = None,
    without_player_reason: str | None = None,
    _reported_reason_evidence: dict | None = None,
    participation_scope: str | None = None,
) -> SummaryResult | NoResult:
    """Build a record-focused summary for a single team.

    Returns a SummaryResult with wins/losses/win_pct prominently. ``last_n``
    keeps the team's N most recent games after every other filter, the same
    selection the team and player summaries make; the selected games are
    returned in ``game_log``. Explicit ``original_window`` instead selects a
    full-game window before qualifying the participation predicates; all
    legacy scope values keep availability as cohort context.
    """
    from nbatools.commands.data_utils import validate_last_n_scope

    validate_last_n_scope(last_n_scope, allow_original_window=True)
    from nbatools.commands._team_participation_query import TeamRecordParticipation

    participation = TeamRecordParticipation.from_record(
        dict(
            team=team,
            season=season,
            season_type=season_type,
            participation_scope=participation_scope,
            with_player=with_player,
            without_player=without_player,
            opponent=opponent,
            last_n=last_n,
            last_n_scope=last_n_scope,
            wins_only=wins_only,
            losses_only=losses_only,
        )
    )
    participation_scope = participation.scope

    def _with_filter(frame, names, years, kind, **options):
        if participation_scope == "legacy":
            return filter_with_player(frame, names, years, kind, **options)
        if participation_scope == "rostered":
            from nbatools.commands._participation_observations import filter_played

            return filter_played(frame, names, years, kind)
        from nbatools.commands._team_appearances import select_appearances

        return select_appearances(frame, names, years, kind, played=True, scope=participation_scope)

    def _without_filter(frame, names, years, kind, **options):
        if participation_scope == "legacy" or options.get("without_player_reason"):
            return filter_without_player(frame, names, years, kind, **options)
        if participation_scope == "rostered":
            from nbatools.commands._participation_observations import filter_absent

            return filter_absent(frame, names, years, kind)
        from nbatools.commands._team_appearances import select_appearances

        return select_appearances(
            frame, names, years, kind, played=False, scope=participation_scope
        )

    participation_notes: list[str] = []

    def _apply_participation(frame, *, include_reason=False):
        if frame.empty or not (with_player or without_player):
            return frame
        if without_player_reason is None and not original_window:
            # Who played comes from the box scores (query guide, "Who played").
            from nbatools.commands._box_score_participation import (
                conditions_from,
                select_games,
            )

            chosen = select_games(
                frame,
                conditions_from(with_player, without_player),
                seasons,
                season_type,
                # With a named opponent, "without Butler" reads Butler on the
                # side he played for in these games.
                side="auto"
                if participation_scope in {"team", "legacy"} and opponent
                else participation.appearance_scope or "team",
                while_on_team=participation_scope in {"rostered", "legacy"},
                team_label=team,
                season_label=season if isinstance(season, str) else None,
            )
            participation_notes[:] = chosen.notes
            return chosen.games
        if participation.appearance_scope is not None and without_player_reason is None:
            from nbatools.commands._team_appearances import select_appearance_predicates

            return select_appearance_predicates(
                frame,
                participation.predicates,
                seasons,
                participation.season_type,
                scope=participation.appearance_scope,
            )
        if participation.appearance_scope is not None and with_player and without_player:
            _with_filter(frame, with_player, seasons, season_type)
            _without_filter(frame, without_player, seasons, season_type)
        options = dict(team=participation.team, strict_team_match=True, opponent=opponent)
        if without_player:
            reason = (
                dict(
                    without_player_reason=without_player_reason,
                    reason_evidence=_reported_reason_evidence,
                )
                if include_reason
                else {}
            )
            frame = _without_filter(
                frame, without_player, seasons, season_type, **options, **reason
            )
        if with_player and not frame.empty:
            frame = _with_filter(frame, with_player, seasons, season_type, **options)
        return frame

    from nbatools.commands.entity_resolution import (
        ALL_TEAM_ABBRS,
        player_ids_for_name,
        resolve_player,
    )

    original_window = participation.last_n_scope == "original_window"
    if (
        with_player
        and without_player
        and (
            quarter is not None
            or half is not None
            or any(
                re.search(r"\band\b|[,;&]", name, re.IGNORECASE)
                for name in [with_player, without_player]
            )
            or with_player.casefold() == without_player.casefold()
            or bool(player_ids_for_name(with_player) & player_ids_for_name(without_player))
        )
    ):
        return NoResult(
            query_class="summary",
            reason="filter_not_supported",
            notes=["Mixed participation requires two distinct scalar whole-game predicates"],
        )
    mixed_participation = bool(with_player and without_player)
    scalar_reason_window = bool(
        original_window and without_player_reason and without_player and not with_player
    )
    names = (
        [without_player]
        if scalar_reason_window
        else [with_player, without_player]
        if mixed_participation
        else next((p.names for p in participation.predicates if p.played), ())
    )
    resolved_names = [resolve_player(name).resolved for name in names] if original_window else []
    if original_window and (
        participation.last_n is None
        or not isinstance(participation.season, str)
        or team not in ALL_TEAM_ABBRS
        or start_season
        or end_season
        or (
            not ((mixed_participation or scalar_reason_window) and opponent is None)
            and (not isinstance(opponent, str) or opponent not in ALL_TEAM_ABBRS)
        )
        or opponent == team
        or (not with_player and not scalar_reason_window)
        or len(names) != (1 if scalar_reason_window else 2)
        or not all(resolved_names)
        or len(set(resolved_names)) != (1 if scalar_reason_window else 2)
        or (
            len(resolved_names) == 2
            and bool(
                player_ids_for_name(resolved_names[0]) & player_ids_for_name(resolved_names[1])
            )
        )
        or quarter is not None
        or half is not None
        or wins_only
        or losses_only
        or clutch
        or series_situation
        or back_to_back
        or rest_days is not None
        or one_possession
        or nationally_televised
    ):
        return NoResult(
            query_class="summary",
            reason="filter_not_supported",
            notes=[
                "Original participation windows require a full-game, single-season team sample "
                "with two distinct played predicates or one played and one absent predicate"
            ],
        )
    if home_only and away_only:
        raise ValueError("Cannot use both home_only and away_only")
    if wins_only and losses_only:
        raise ValueError("Cannot use both wins_only and losses_only")

    seasons = resolve_seasons(season, start_season, end_season)
    notes: list[str] = []
    period_filter_requested = quarter is not None or half is not None
    period_execution_backed = False

    try:
        base_df = load_team_games_for_seasons(seasons, season_type)
    except FileNotFoundError:
        if clutch:
            notes.append(build_clutch_filter_coverage_note("missing team game dataset"))
        notes.extend(
            build_schedule_context_filter_coverage_notes(
                back_to_back=back_to_back,
                rest_days=rest_days,
                one_possession=one_possession,
                nationally_televised=nationally_televised,
            )
        )
        return NoResult(query_class="summary", reason="no_data", notes=notes)
    # "Celtics record in game 7s": every later filter starts from those games.
    base_df = apply_series_situation_filter(base_df, seasons, series_situation)

    if without_player_reason is not None and period_filter_requested:
        return NoResult(
            query_class="summary",
            reason="filter_not_supported",
            notes=["Reported-rest filtering currently applies to whole games"],
        )
    if not original_window:
        if without_player_reason is not None:
            scoped = _apply_game_filters(
                base_df,
                team=team,
                opponent=opponent,
                home_only=home_only,
                away_only=away_only,
                start_date=start_date,
                end_date=end_date,
            )
            base_df = _without_filter(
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

    if period_filter_requested:
        try:
            period_df = load_team_game_period_stats_for_seasons(seasons, season_type)
        except FileNotFoundError:
            coverage_note = build_period_filter_coverage_note(
                quarter=quarter,
                half=half,
                reason=(
                    "missing team_game_period_stats dataset for requested slice; "
                    f"window={period_window_label(quarter=quarter, half=half)}"
                ),
            )
            return NoResult(
                query_class="summary",
                reason="filter_not_supported",
                notes=[coverage_note] if coverage_note else [],
            )
        period_df = apply_series_situation_filter(period_df, seasons, series_situation)
        df = filter_period_rows(period_df, quarter=quarter, half=half)
        coverage_base = _apply_game_filters(
            base_df,
            team=team,
            opponent=opponent,
            home_only=home_only,
            away_only=away_only,
            start_date=start_date,
            end_date=end_date,
        )
        coverage_period = _apply_game_filters(
            df,
            team=team,
            opponent=opponent,
            home_only=home_only,
            away_only=away_only,
            start_date=start_date,
            end_date=end_date,
        )
        if with_player:
            coverage_base = _with_filter(
                coverage_base,
                with_player,
                seasons,
                season_type,
                team=team,
                strict_team_match=True,
                opponent=opponent,
            )
            coverage_period = _with_filter(
                coverage_period,
                with_player,
                seasons,
                season_type,
                team=team,
                strict_team_match=True,
                opponent=opponent,
            )
        if without_player:
            coverage_base = _without_filter(
                coverage_base,
                without_player,
                seasons,
                season_type,
                team=team,
                strict_team_match=True,
                opponent=opponent,
            )
            coverage_period = _without_filter(
                coverage_period,
                without_player,
                seasons,
                season_type,
                team=team,
                strict_team_match=True,
                opponent=opponent,
            )
        coverage_failure = period_coverage_failure(
            coverage_base,
            coverage_period,
            dataset="team_game_period_stats",
            entity_key_columns=["team_id"],
            quarter=quarter,
            half=half,
        )
        if coverage_failure:
            coverage_note = build_period_filter_coverage_note(
                quarter=quarter,
                half=half,
                reason=coverage_failure,
            )
            return NoResult(
                query_class="summary",
                reason="filter_not_supported",
                notes=[coverage_note] if coverage_note else [],
            )
        period_execution_backed = True
    else:
        df = base_df

    window_game_ids = None
    if participation.last_n is not None and (
        participation.last_n_scope in WINDOW_SCOPES or original_window
    ):
        # "how many games over 120 in their last 10": the window is the
        # team's N most recent games in play; results and stat conditions
        # are then counted inside it.
        sample = _apply_game_filters(
            base_df,
            team=team,
            opponent=opponent,
            home_only=home_only,
            away_only=away_only,
            start_date=start_date,
            end_date=end_date,
        )
        if not original_window:
            sample = _apply_participation(sample)
        sample, _ = apply_schedule_context_filters(
            sample,
            seasons,
            season_type,
            back_to_back=back_to_back,
            rest_days=rest_days,
            one_possession=one_possession,
            nationally_televised=nationally_televised,
        )
        window_game_ids = last_n_window_game_ids(
            sample,
            participation.last_n,
            last_n_outcome(
                participation.last_n_scope, participation.wins_only, participation.losses_only
            ),
        )

    if original_window:
        # Scope and restrict first. Qualify every named predicate over the
        # complete original window before a false sibling predicate can hide
        # missing evidence; older out-of-window rows are not required.
        df = apply_last_n_sample(sample, last_n, window_game_ids)
        df = _apply_participation(df, include_reason=True)
        qualified_window_games = len(df)
        predicates = "participation" if mixed_participation else "both played"
        notes.append(
            f"Original window selected {len(window_game_ids)} game(s) "
            f"before testing {predicates} predicates"
        )

    df = _apply_game_filters(
        df,
        team=team,
        opponent=opponent,
        home_only=home_only,
        away_only=away_only,
        wins_only=wins_only,
        losses_only=losses_only,
        stat=stat,
        min_value=min_value,
        conditions=conditions,
        max_value=max_value,
        start_date=start_date,
        end_date=end_date,
    )

    clutch_executed = False
    if clutch:
        df, clutch_note = apply_team_clutch_filter(df, seasons, season_type)
        if clutch_note:
            # Data unavailable for this clutch filter — return an honest no-result
            # rather than executing unfiltered and returning misleading data.
            return NoResult(
                query_class="summary",
                reason="filter_not_supported",
                notes=[clutch_note],
            )
        else:
            clutch_executed = True

    # Absence must be known across the original scoped candidates. A played
    # sibling that is false cannot conceal an unknown nonparticipation state.
    if not original_window:
        df = _apply_participation(df)

    df, schedule_notes = apply_schedule_context_filters(
        df,
        seasons,
        season_type,
        back_to_back=back_to_back,
        rest_days=rest_days,
        one_possession=one_possession,
        nationally_televised=nationally_televised,
    )
    if schedule_notes:
        # Data unavailable for schedule-context filter — honest no-result.
        return NoResult(
            query_class="summary",
            reason="filter_not_supported",
            notes=list(schedule_notes),
        )

    tied_period_rows = 0
    if period_execution_backed and not df.empty:
        tied_period_rows = int(df["wl"].astype(str).str.upper().eq("T").sum())
        if tied_period_rows:
            df = df[df["wl"].astype(str).str.upper().isin({"W", "L"})].copy()

    if last_n is not None and not df.empty:
        df = apply_last_n_sample(df, last_n, window_game_ids)

    if df.empty:
        if tied_period_rows:
            notes.append("period record excludes tied period windows from record totals")
        # Games left out as unknown are said even when none remain.
        return _empty_sample_result("summary", notes=notes + participation_notes)

    rec = _compute_record(df)
    avgs = _stat_averages(df)

    team_name = df["team_name"].mode().iloc[0] if "team_name" in df.columns else team
    season_min = df["season"].min()
    season_max = df["season"].max()

    row = {
        "team_name": team_name,
        "season_start": season_min,
        "season_end": season_max,
        "season_type": season_type,
        **rec,
        **avgs,
    }

    summary = pd.DataFrame([row])

    # by-season breakdown
    agg_map: dict = {
        "games": ("game_id", "count"),
        "wins": ("wl", lambda s: int((s == "W").sum())),
        "losses": ("wl", lambda s: int((s == "L").sum())),
    }
    for col in ("pts", "reb", "ast", "fg3m", "tov", "plus_minus"):
        if col in df.columns:
            agg_map[f"{col}_avg"] = (col, "mean")

    by_season = (
        df.groupby("season", as_index=False)
        .agg(**agg_map)
        .round(3)
        .sort_values("season")
        .reset_index(drop=True)
    )
    season_rates = compute_grouped_rate_metrics(df, "season", ["efg_pct", "ts_pct"])
    by_season = by_season.merge(season_rates, on="season", how="left")
    if not by_season.empty:
        by_season["win_pct"] = (by_season["wins"] / by_season["games"]).round(3)

    current_through = compute_current_through_for_seasons(seasons, season_type)
    game_log = (
        _build_game_log_section(df)
        if without_player or without_player_reason or with_player or last_n
        else None
    )

    caveats: list[str] = []
    if (with_player or without_player) and without_player_reason is None:
        labels = {
            "team": "box scores; games the player did or didn't play for the selected team",
            "rostered": "box scores; games missed count only while the player was on the team",
            "legacy": "box scores; games missed count only while the player was on the team",
            "opponent": "box scores; games the player did or didn't play for the opponent",
            "game": "box scores; games the player did or didn't play for either team",
        }
        basis = labels[participation_scope]
        if participation_scope in {"team", "legacy"} and opponent:
            basis = (
                "box scores; each player is read on the side he played for"
                if participation_scope == "team"
                else labels["legacy"] + "; each player is read on the side he played for"
            )
        caveats.append("Participation basis: " + basis)
        caveats.extend(participation_notes)
    if franchise_note := franchise_caveat(df, team):
        caveats.append(franchise_note)
    used_seasons = sample_season_span(df, seasons, last_n)
    if len(used_seasons) > 1:
        caveats.append(
            f"multi-season record aggregated from game logs across "
            f"{used_seasons[0]} to {used_seasons[-1]}"
        )
    if opponent:
        caveats.append(f"record filtered to games vs {describe_opponent_filter(opponent)}")
    if with_player:
        caveats.append(f"record filtered to games with {with_player}")
    if without_player:
        caveats.append(f"record filtered to games without {without_player}")
    if home_only:
        caveats.append("home record only")
    if away_only:
        caveats.append("away record only")
    if wins_only:
        caveats.append("wins only")
    if losses_only:
        caveats.append("losses only")
    if stat and (min_value is not None or max_value is not None):
        parts = [f"record in games where {stat}"]
        if min_value is not None:
            parts.append(f">= {min_value}")
        if max_value is not None:
            parts.append(f"<= {max_value}")
        caveats.append(" ".join(parts))
    if last_n is not None:
        noun = "game" if last_n == 1 else "games"
        played = len(window_game_ids) if window_game_ids is not None else len(df)
        if original_window:
            caveats.append(
                f"last {last_n} original {noun} "
                f"(selected {played}; "
                + ("participation matched in " if mixed_participation else "both played in ")
                + f"{qualified_window_games})"
            )
        else:
            caveats.append(f"last {last_n} {noun} (played {played})")
    if start_date or end_date:
        dp = []
        if start_date:
            dp.append(f"from {start_date}")
        if end_date:
            dp.append(f"to {end_date}")
        caveats.append(f"date window: {' '.join(dp)}")
    if period_execution_backed:
        if quarter is not None:
            descriptor = (
                "overtime" if str(quarter).strip().upper() == "OT" else f"quarter {quarter}"
            )
        else:
            descriptor = f"{half} half"
        caveats.append(f"record computed from {descriptor} scores")
    if series_situation:
        caveats.append(f"playoff series situation: {series_situation_label(series_situation)}")
    if clutch_executed:
        caveats.append("clutch filter: last five minutes of 4Q/OT, score within five")
    if tied_period_rows:
        caveats.append("tied period windows excluded from record totals")
    note_text = "\n".join(notes)
    if back_to_back and "back_to_back:" not in note_text:
        caveats.append("schedule-context filter: back-to-back games")
    if rest_days is not None and "rest:" not in note_text:
        caveats.append(f"schedule-context filter: rest_days={rest_days}")
    if one_possession and "one_possession:" not in note_text:
        caveats.append("schedule-context filter: one-possession games")
    if nationally_televised and "national_tv:" not in note_text:
        caveats.append("schedule-context filter: nationally televised games")

    return SummaryResult(
        summary=summary,
        by_season=by_season,
        game_log=game_log,
        current_through=current_through,
        notes=notes,
        caveats=caveats,
    )


# ---------------------------------------------------------------------------
# Public API: matchup record (team vs team)
# ---------------------------------------------------------------------------


def build_matchup_record_result(
    *,
    team_a: str,
    team_b: str,
    season: str | None = None,
    start_season: str | None = None,
    end_season: str | None = None,
    season_type: str = "Regular Season",
    home_only: bool = False,
    away_only: bool = False,
    wins_only: bool = False,
    losses_only: bool = False,
    stat: str | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> ComparisonResult | NoResult:
    """Build a matchup record comparison for two teams.

    Filters to only games where team_a played team_b, and shows each
    team's record in those head-to-head matchups.
    """
    if home_only and away_only:
        raise ValueError("Cannot use both home_only and away_only")
    if wins_only and losses_only:
        raise ValueError("Cannot use both wins_only and losses_only")

    seasons = resolve_seasons(season, start_season, end_season)

    try:
        df = load_team_games_for_seasons(seasons, season_type)
    except FileNotFoundError:
        return NoResult(query_class="comparison", reason="no_data")

    # Filter team A's games vs team B
    a_df = _apply_game_filters(
        df,
        team=team_a,
        opponent=team_b,
        home_only=home_only,
        away_only=away_only,
        wins_only=wins_only,
        losses_only=losses_only,
        stat=stat,
        min_value=min_value,
        max_value=max_value,
        start_date=start_date,
        end_date=end_date,
    )
    # Filter team B's games vs team A
    b_df = _apply_game_filters(
        df,
        team=team_b,
        opponent=team_a,
        home_only=False,  # Don't apply home/away to team B (it's relative to team A)
        away_only=False,
        wins_only=wins_only,
        losses_only=losses_only,
        stat=stat,
        min_value=min_value,
        max_value=max_value,
        start_date=start_date,
        end_date=end_date,
    )

    if a_df.empty and b_df.empty:
        return _empty_sample_result("comparison")

    rec_a = _compute_record(a_df)
    rec_b = _compute_record(b_df)
    avgs_a = _stat_averages(a_df)
    avgs_b = _stat_averages(b_df)

    team_a_name = (
        a_df["team_name"].mode().iloc[0]
        if not a_df.empty and "team_name" in a_df.columns
        else team_a
    )
    team_b_name = (
        b_df["team_name"].mode().iloc[0]
        if not b_df.empty and "team_name" in b_df.columns
        else team_b
    )

    summary_a = {"team_name": team_a_name, **rec_a, **avgs_a}
    summary_b = {"team_name": team_b_name, **rec_b, **avgs_b}

    summary = pd.DataFrame([summary_a, summary_b])

    comparison_rows = [
        ("games", rec_a["games"], rec_b["games"]),
        ("wins", rec_a["wins"], rec_b["wins"]),
        ("losses", rec_a["losses"], rec_b["losses"]),
        ("win_pct", rec_a["win_pct"], rec_b["win_pct"]),
    ]
    for stat_key in ("pts_avg", "reb_avg", "ast_avg", "fg3m_avg", "tov_avg", "plus_minus_avg"):
        comparison_rows.append((stat_key, avgs_a.get(stat_key), avgs_b.get(stat_key)))

    comp = pd.DataFrame(comparison_rows, columns=["metric", team_a, team_b])

    current_through = compute_current_through_for_seasons(seasons, season_type)

    caveats: list[str] = [
        f"matchup record: {team_a.upper()} vs {team_b.upper()} head-to-head games only"
    ]
    if len(seasons) > 1:
        caveats.append(f"multi-season matchup record across {seasons[0]} to {seasons[-1]}")
    if home_only:
        caveats.append(f"home games for {team_a.upper()} only")
    if away_only:
        caveats.append(f"away games for {team_a.upper()} only")
    if wins_only:
        caveats.append("wins only")
    if losses_only:
        caveats.append("losses only")
    if stat and (min_value is not None or max_value is not None):
        parts = [f"games where {stat}"]
        if min_value is not None:
            parts.append(f">= {min_value}")
        if max_value is not None:
            parts.append(f"<= {max_value}")
        caveats.append(" ".join(parts))
    if start_date or end_date:
        dp = []
        if start_date:
            dp.append(f"from {start_date}")
        if end_date:
            dp.append(f"to {end_date}")
        caveats.append(f"date window: {' '.join(dp)}")

    return ComparisonResult(
        summary=summary,
        comparison=comp,
        current_through=current_through,
        caveats=caveats,
    )


# ---------------------------------------------------------------------------
# Public API: record leaderboard
# ---------------------------------------------------------------------------


def build_record_leaderboard_result(
    *,
    season: str | None = None,
    start_season: str | None = None,
    end_season: str | None = None,
    season_type: str = "Regular Season",
    stat: str = "win_pct",
    opponent: str | list[str] | tuple[str, ...] | set[str] | None = None,
    without_player: str | None = None,
    home_only: bool = False,
    away_only: bool = False,
    wins_only: bool = False,
    losses_only: bool = False,
    limit: int = 10,
    ascending: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
    conditions: list[dict] | None = None,
    per_season: bool = False,
    team: str | None = None,
    min_wins: int | None = None,
    max_wins: int | None = None,
    min_losses: int | None = None,
    record_bar: str | None = None,
    team_quality: dict | None = None,
) -> LeaderboardResult | NoResult:
    """Rank teams by record stats (wins, losses, win_pct).

    This provides a record-focused leaderboard that is explicit about
    its semantics rather than relying on the generic stat leaderboard.
    """
    if home_only and away_only:
        raise ValueError("Cannot use both home_only and away_only")
    if wins_only and losses_only:
        raise ValueError("Cannot use both wins_only and losses_only")
    if limit <= 0:
        raise ValueError("limit must be greater than 0")
    if without_player:
        return _empty_sample_result("leaderboard")
    if per_season and not season and start_season and end_season:
        # "most wins in a single season": one row per team season.
        kwargs = dict(locals())
        return best_single_seasons(
            build_record_leaderboard_result,
            kwargs,
            target_col=stat if stat in ("wins", "losses", "win_pct") else "win_pct",
            name_col="team_name",
            full_seasons_only=season_type == "Regular Season",
        )

    seasons = resolve_seasons(season, start_season, end_season)

    try:
        df = load_team_games_for_seasons(seasons, season_type)
    except FileNotFoundError:
        return NoResult(query_class="leaderboard", reason="no_data")

    if conditions:
        # Opponent stats join the other team's row, so attach them first.
        df = attach_opponent_stats(df, None, conditions)
        df = apply_stat_conditions(
            df, conditions, TEAM_RECORD_FILTER_STATS, prepare_stat_column=_prepare_condition_column
        )

    if team_quality is not None:
        # "which winning teams have the Lakers beaten": a listed team counts
        # only in the seasons it met the bar.
        tokens = set(resolve_opponent_quality_tokens(team_quality, seasons, season_type))
        keys = [
            season_opponent_token(str(season_value), team_id)
            for season_value, team_id in zip(df["season"], df["team_id"])
        ]
        df = df[[key in tokens for key in keys]].copy()

    # Apply global filters
    df = _apply_game_filters(
        df,
        opponent=opponent,
        home_only=home_only,
        away_only=away_only,
        wins_only=wins_only,
        losses_only=losses_only,
        start_date=start_date,
        end_date=end_date,
    )

    # "which teams have a winning record against the Lakers": an empty board
    # is the answer (no team), not a missing sample.
    barred = record_bar is not None or team_quality is not None
    if df.empty and not barred:
        return _empty_sample_result("leaderboard")

    # Group by team and compute record
    if "wl" in df.columns:
        df["_is_win"] = (df["wl"] == "W").astype(int)

    # One franchise is one row across a relocation or rename.
    df = name_by_latest_franchise(df)
    agg = df.groupby(["team_id", "team_name", "team_abbr"], as_index=False).agg(
        games_played=("game_id", "nunique"),
        wins=("_is_win", "sum"),
    )
    agg["losses"] = agg["games_played"] - agg["wins"]
    agg["win_pct"] = (agg["wins"] / agg["games_played"]).round(3)

    # Minimum games guardrail: at least 1 game per season for record queries
    # Playoff teams skip seasons, so a playoff span keeps every team that played.
    min_games = 1 if season_type == "Playoffs" else max(1, len(seasons))
    if opponent and stat in ("wins", "losses"):
        # "most wins against the Lakers since 2000": a count, and teams meet
        # one opponent only a few times a season.
        min_games = 1
    condition_min_games = 0
    if conditions and team is None and stat not in ("wins", "losses") and not agg.empty:
        # "best record when scoring 120+": a 1-0 team in a stat-condition
        # sample is not the best record. Require a fifth of the games the
        # most frequent team has in the sample, and at least 3 when the
        # leader has that many.
        most = int(agg["games_played"].max())
        condition_min_games = max(math.ceil(0.2 * most), min(3, most))
        min_games = max(min_games, condition_min_games)
    agg = agg[agg["games_played"] >= min_games].copy()
    agg = apply_win_bounds(agg, min_wins, max_wins)
    if min_losses is not None:
        agg = agg[agg["losses"] >= min_losses].copy()
    if record_bar is not None:
        # "teams with a winning record" (more wins than losses), "a losing
        # record", "teams .500 or better": every team at the bar, uncut.
        bars = {
            "winning": agg["wins"] > agg["losses"],
            "losing": agg["wins"] < agg["losses"],
            "at_least_500": agg["wins"] >= agg["losses"],
            "at_most_500": agg["wins"] <= agg["losses"],
        }
        agg = agg[bars[record_bar]].copy()
        limit = max(limit, len(agg), 1)
    if team is not None:
        # "Lakers best record in a single season": rank one team's seasons.
        agg = agg[team_value_mask(agg, team)].copy()

    if agg.empty and not barred:
        return _empty_sample_result("leaderboard")

    # Determine sort column
    target_col = stat if stat in ("wins", "losses", "win_pct") else "win_pct"

    result = (
        agg[["team_name", "team_abbr", "team_id", "games_played", "wins", "losses", "win_pct"]]
        .sort_values(
            by=[target_col, "games_played", "team_name"],
            ascending=[ascending, False, True],
        )
        .head(limit)
        .reset_index(drop=True)
    )

    result.insert(0, "rank", range(1, len(result) + 1))
    if len(seasons) > 1:
        result["seasons"] = f"{seasons[0]} to {seasons[-1]}"
    else:
        result["season"] = seasons[0]
    result["season_type"] = season_type

    current_through = compute_current_through_for_seasons(seasons, season_type)

    caveats: list[str] = []
    if len(seasons) > 1:
        caveats.append(f"multi-season record leaderboard across {seasons[0]} to {seasons[-1]}")
    if opponent:
        caveats.append(f"record vs {describe_opponent_filter(opponent)} only")
    if home_only:
        caveats.append("home record only")
    if away_only:
        caveats.append("away record only")
    if wins_only:
        caveats.append("wins only")
    if losses_only:
        caveats.append("losses only")
    if start_date or end_date:
        dp = []
        if start_date:
            dp.append(f"from {start_date}")
        if end_date:
            dp.append(f"to {end_date}")
        caveats.append(f"date window: {' '.join(dp)}")

    if condition_min_games > 1:
        caveats.append(f"teams with at least {condition_min_games} games in this sample")
    if opponent and (min_wins or min_losses) and max_wins is None:
        # "which teams beat the Lakers (twice)": every team with that many.
        n = min_wins or min_losses
        side = ("win" if min_wins else "loss") if n == 1 else ("wins" if min_wins else "losses")
        caveats.append(f"teams with at least {n} {side} vs {describe_opponent_filter(opponent)}")
    else:
        bounds = win_bounds_caveat(min_wins, max_wins)
        if bounds:
            caveats.append(bounds)

    extra: dict = {}
    if isinstance(opponent, str) and "opponent_team_name" in df.columns:
        # The opponent's latest name, for a headline ("beat the Lakers").
        names = df.sort_values("game_date")["opponent_team_name"] if "game_date" in df else None
        if names is not None and not names.empty:
            extra["opponent_name"] = str(names.iloc[-1])

    return LeaderboardResult(
        leaders=result,
        current_through=current_through,
        caveats=caveats,
        metadata=extra,
    )
