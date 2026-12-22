"""Calendar buckets and explicit last-N game windows."""

from __future__ import annotations

import pandas as pd


def select_most_recent_games(df: pd.DataFrame, last_n: int | None) -> pd.DataFrame:
    """Keep the ``last_n`` most recent games of an already-filtered game log.

    "Last N games" means the N latest qualifying rows, newest first by
    ``game_date`` and then ``game_id`` so same-date rows order
    deterministically. Callers apply their other filters first, so
    "home record last 10 games" is the last ten home games.
    """
    if last_n is None:
        return df
    if last_n <= 0:
        raise ValueError("last_n must be greater than 0")
    return df.sort_values(["game_date", "game_id"], ascending=[False, False]).head(last_n).copy()


def _game_key(series: pd.Series) -> pd.Series:
    return series.astype(str).str.lstrip("0")


def last_n_window_game_ids(
    sample: pd.DataFrame, last_n: int, outcome: str | None = None
) -> set[str]:
    """Game ids of the ``last_n`` most recent games in a sample.

    ``sample`` carries only the filters that define which games are in play
    (entity, season, dates, opponent, home/away, teammate availability,
    role); game results and stat conditions are applied afterwards, inside
    the window, by :func:`apply_last_n_sample`. ``outcome`` ("W"/"L") makes
    the window the N most recent wins or losses ("how many of his last 10
    wins did he score 30").
    """
    if outcome:
        if outcome not in ("W", "L") or "wl" not in sample.columns:
            raise ValueError("Outcome windows require W or L and game results")
        sample = sample[sample["wl"].astype(str).str.upper().eq(outcome)]
    window = select_most_recent_games(sample, last_n)
    return set(_game_key(window["game_id"])) if "game_id" in window.columns else set()


def apply_last_n_sample(
    df: pd.DataFrame,
    last_n: int | None,
    window_game_ids: set[str] | None = None,
) -> pd.DataFrame:
    """Finish a last-N request on a fully filtered game log.

    - window scope ("30 point games in his last 10 games"): ``window_game_ids``
      are the 10 most recent games in play, and the filtered rows are kept
      only inside that window.
    - qualifying scope ("his last 10 games where he scored 30", "last 10
      wins"): every filter has already run, so keep the N most recent rows.
    """
    if window_game_ids is not None:
        return df[_game_key(df["game_id"]).isin(window_game_ids)].copy()
    return select_most_recent_games(df, last_n)


def sample_season_span(df: pd.DataFrame, seasons: list[str], last_n: int | None) -> list[str]:
    """Seasons a caveat should name: the ones a last-N sample actually used.

    A last-N window may load the prior season to fill itself; when every
    selected game is from the current season, the answer is single-season.
    """
    if last_n is None or "season" not in df.columns or df.empty:
        return seasons
    return sorted(df["season"].astype(str).unique())


MONTH_KEY_COLUMN = "_month_key"


def assign_month_buckets(df: pd.DataFrame) -> pd.DataFrame:
    """Label each game with its month ("March 2026") and a sortable key."""
    out = df.copy()
    dates = pd.to_datetime(out["game_date"])
    out["bucket"] = dates.dt.month_name() + " " + dates.dt.year.astype(str)
    out[MONTH_KEY_COLUMN] = dates.dt.strftime("%Y-%m")
    return out


def order_month_buckets(
    split_comparison: pd.DataFrame,
    month_keys: dict[str, str],
    *,
    rank_column: str | None = None,
    rank_order: str | None = None,
) -> pd.DataFrame:
    """Months in calendar order, or ranked by ``rank_column`` when asked.

    A ranked table puts months without a value last and keeps calendar order
    among ties; a ranked win percentage breaks ties on wins (best) or losses
    (worst).
    """
    out = split_comparison.copy()
    out["_key"] = out["bucket"].map(month_keys)
    out = out.sort_values("_key", kind="stable")
    if rank_column and rank_column in out.columns and rank_order in ("asc", "desc"):
        ascending = rank_order == "asc"
        sort_cols = [rank_column]
        sort_asc = [ascending]
        if rank_column == "win_pct":
            tie = "losses" if ascending else "wins"
            sort_cols.append(tie)
            sort_asc.append(False)
        out = out.sort_values(sort_cols, ascending=sort_asc, na_position="last", kind="stable")
    return out.drop(columns="_key").reset_index(drop=True)


def rolling_totals(
    games: pd.DataFrame, columns: list[str], window_size: int, *, group_by: list[str]
) -> pd.DataFrame:
    """Trailing sums per subject on chronological games, requiring every observation.

    Include season in group_by for within-season windows. For shooting rates,
    use the totals of makes and attempts rather than summing the rate itself.
    """
    if window_size < 1:
        raise ValueError("window_size must be positive")
    values = games[columns].apply(pd.to_numeric, errors="coerce")
    groups = [games[column] for column in group_by]
    return values.groupby(groups, sort=False).transform(
        lambda series: series.rolling(window_size, min_periods=window_size).sum()
    )


def non_overlapping_windows(
    ranked: pd.DataFrame, window_size: int, *, group_by: list[str], end_position: str
) -> pd.DataFrame:
    """Keep the highest-ranked disjoint windows in each group.

    End positions are ordinal game numbers in that group's original sample.
    A window is rejected only when it shares games with a retained window.
    """
    if window_size < 1:
        raise ValueError("window_size must be positive")
    taken: dict[tuple, list[int]] = {}
    keep = []
    for *group, end in ranked[[*group_by, end_position]].itertuples(index=False, name=None):
        ends = taken.setdefault(tuple(group), [])
        overlaps = any(abs(end - prior) < window_size for prior in ends)
        keep.append(not overlaps)
        if not overlaps:
            ends.append(end)
    return ranked.loc[keep].copy()
