"""Playoff game identity, historical series formats and participation streaks."""

from __future__ import annotations

import pandas as pd

from nbatools.data.seasons import season_to_int

# Playoff round codes extracted from game_id[6:8]
ROUND_CODES = {
    "01": "First Round",
    "02": "Second Round",
    "03": "Conference Finals",
    "04": "Finals",
}


def _game_id_text(game_ids: pd.Series) -> pd.Series:
    """Ten-character game ids: CSVs read as numbers drop the leading zeros
    ("0042300401" becomes 42300401), which moves the round code."""
    text = game_ids.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    dropped_zeros = text.str.isdigit() & text.str.len().isin([8, 9])
    return text.where(~dropped_zeros, text.str.zfill(10))


def extract_playoff_round(game_id: str) -> str | None:
    """Extract the playoff round code from a game_id.

    Returns the 2-char round code ('01'-'04') or None if not determinable.
    game_id format: 004YYRRGSN where positions 6-7 (0-indexed) hold RR.
    """
    gid = _game_id_text(pd.Series([game_id])).iloc[0]
    if len(gid) < 8:
        return None
    code = gid[6:8]
    if code in ROUND_CODES:
        return code
    return None


def round_code_to_label(code: str) -> str:
    """Convert a round code to a human-readable label."""
    return ROUND_CODES.get(code, f"Round {code}")


def season_to_decade(season: str) -> str:
    """Map a season string to its decade bucket label.

    '2003-04' → '2000s', '2019-20' → '2010s', '1999-00' → '1990s'.
    The decade is determined by the start year of the season.
    """
    year = season_to_int(season)
    decade_start = (year // 10) * 10
    return f"{decade_start}s"


def _series_order_codes(df: pd.DataFrame) -> pd.Series:
    """Round code from the order of each team's series within a season.

    Needs every playoff game of the team that season: the first opponent is
    the first round, the second the second round, and so on.
    """
    key = ["season", "team_id", "opponent_team_id"]
    first_game = pd.to_datetime(df["game_date"]).groupby([df[k] for k in key]).transform("min")
    order = first_game.groupby([df["season"], df["team_id"]]).rank(method="dense")
    return order.map(lambda n: f"{int(n):02d}" if pd.notna(n) and 1 <= n <= 4 else None)


def add_round_column(df: pd.DataFrame) -> pd.DataFrame:
    """Add 'playoff_round_code' and 'playoff_round' columns.

    Call on the full playoff game log before any
    team or opponent filter, since the series-order fallback counts series.
    Already-labelled frames are returned unchanged.
    """
    if "playoff_round_code" in df.columns:
        return df
    out = df.copy()
    id_code = _game_id_text(out["game_id"]).str[6:8]
    id_code = id_code.where(id_code.isin(list(ROUND_CODES)))
    if out.empty:
        out["playoff_round_code"] = id_code
    else:
        out["playoff_round_code"] = id_code.fillna(_series_order_codes(out))
    out["playoff_round"] = out["playoff_round_code"].map(ROUND_CODES).fillna("Unknown Round")
    return out


def series_wins_needed(season: str, round_code: str | None) -> int:
    """First rounds were best-of-five through 2001-02, every other series best-of-seven."""
    if round_code == "01" and season_to_int(season) <= 2001:
        return 3
    return 4


def build_series_table(df: pd.DataFrame) -> pd.DataFrame:
    """One row per series in a team's playoff game log, oldest first."""
    if df.empty:
        return pd.DataFrame()
    work = df.copy()
    work["_win"] = work["wl"].astype(str).eq("W").astype(int)
    work["_loss"] = work["wl"].astype(str).eq("L").astype(int)
    series = (
        work.groupby(
            ["season", "team_name", "opponent_team_id", "opponent_team_name"], as_index=False
        )
        .agg(
            opponent_team_abbr=("opponent_team_abbr", "last"),
            playoff_round_code=("playoff_round_code", "first"),
            wins=("_win", "sum"),
            losses=("_loss", "sum"),
            start_date=("game_date", "min"),
            end_date=("game_date", "max"),
        )
        .sort_values(["season", "start_date"])
        .reset_index(drop=True)
    )
    needed = [
        series_wins_needed(season, code)
        for season, code in zip(series["season"], series["playoff_round_code"], strict=True)
    ]
    series["result"] = [
        "Won" if wins >= need else "Lost" if losses >= need else "In progress"
        for wins, losses, need in zip(series["wins"], series["losses"], needed, strict=True)
    ]
    series["playoff_round"] = series["playoff_round_code"].map(ROUND_CODES).fillna("Unknown Round")
    series["start_date"] = pd.to_datetime(series["start_date"]).dt.date.astype(str)
    series["end_date"] = pd.to_datetime(series["end_date"]).dt.date.astype(str)
    return series[
        [
            "season",
            "playoff_round",
            "opponent_team_name",
            "opponent_team_abbr",
            "wins",
            "losses",
            "result",
            "start_date",
            "end_date",
        ]
    ]


# ---------------------------------------------------------------------------
# Series situations: game 7s, elimination and closeout games, series scores
# ---------------------------------------------------------------------------

_SERIES_STATE_COLUMNS = [
    "_series_game_number",
    "_series_wins_before",
    "_series_losses_before",
    "series_wins_needed",
]


def _series_game_key(game_ids: pd.Series) -> pd.Series:
    """Game id without leading zeros: loaders read ids as numbers or as text."""
    return _game_id_text(game_ids).str.lstrip("0")


def series_state(games: pd.DataFrame) -> pd.DataFrame:
    """Series state before each team's playoff game.

    One row per (game, team): the game's number in its series and the team's
    series wins and losses before it, from every playoff game of the seasons.
    """
    games = add_round_column(games[~_game_id_text(games["game_id"]).str.startswith("005")])
    if games.empty:
        return pd.DataFrame(columns=["_game_key", "team_id", *_SERIES_STATE_COLUMNS, "_round_code"])
    work = games.copy()
    work["_game_key"] = _series_game_key(work["game_id"])
    work["_date"] = pd.to_datetime(work["game_date"], errors="coerce")
    work = work.drop_duplicates(["_game_key", "team_id"]).sort_values(["_date", "_game_key"])
    key = [work["season"], work["team_id"], work["opponent_team_id"]]
    win = work["wl"].astype(str).eq("W").astype(int)
    loss = work["wl"].astype(str).eq("L").astype(int)
    work["_series_game_number"] = work.groupby(key).cumcount() + 1
    work["_series_wins_before"] = win.groupby(key).cumsum() - win
    work["_series_losses_before"] = loss.groupby(key).cumsum() - loss
    work["series_wins_needed"] = [
        series_wins_needed(season, code)
        for season, code in zip(work["season"], work["playoff_round_code"], strict=True)
    ]
    work["_round_code"] = work["playoff_round_code"]
    return work[["_game_key", "team_id", *_SERIES_STATE_COLUMNS, "_round_code"]]


def _situation_mask(state: pd.DataFrame, situation: str) -> pd.Series:
    situation, _, round_code = situation.partition("@")
    if situation.startswith("round_"):
        return state["_round_code"].eq(situation.removeprefix("round_"))
    if round_code:
        return state["_round_code"].eq(round_code) & _situation_mask(state, situation)
    number = state["_series_game_number"]
    wins = state["_series_wins_before"]
    losses = state["_series_losses_before"]
    needed = state["series_wins_needed"]
    if situation.startswith("game_"):
        return number.isin([int(n) for n in situation.removeprefix("game_").split("_")])
    if situation.startswith("score_"):
        want_wins, want_losses = (int(n) for n in situation.removeprefix("score_").split("_"))
        return wins.eq(want_wins) & losses.eq(want_losses)
    live = wins.lt(needed) & losses.lt(needed)
    if situation == "elimination":
        return live & losses.eq(needed - 1)
    if situation == "closeout":
        return live & wins.eq(needed - 1)
    if situation == "deciding":
        return wins.eq(needed - 1) & losses.eq(needed - 1)
    raise ValueError(f"Unknown series situation: {situation}")


def apply_series_situation_filter(
    df: pd.DataFrame, games: pd.DataFrame, situation: str | None
) -> pd.DataFrame:
    """Keep the playoff game rows (team or player) played in ``situation``.

    Rows need ``game_id`` and ``team_id``; the series state is the row's team's.
    """
    if not situation or df.empty:
        return df.copy()
    state = series_state(games)
    state = state[_situation_mask(state, situation)]
    keys = pd.MultiIndex.from_arrays(
        [state["_game_key"], pd.to_numeric(state["team_id"], errors="coerce")]
    )
    row_keys = pd.MultiIndex.from_arrays(
        [_series_game_key(df["game_id"]), pd.to_numeric(df["team_id"], errors="coerce")]
    )
    return df[row_keys.isin(keys)].copy()


def series_winner(season: str, round_code: str | None, wins: dict[str, int]) -> str | None:
    """The team that reached the clinching win, or None while unfinished."""
    needed = series_wins_needed(season, round_code)
    winners = [team for team, won in wins.items() if won >= needed]
    return winners[0] if len(winners) == 1 else None


def appearance_runs(appeared: list[str], played: list[str]) -> dict:
    """Last appearance, misses, and runs of consecutive appearances or misses.

    ``played`` is every season the franchise played in range, in order; a run
    breaks at any played season without an appearance.
    """
    hit = set(appeared)
    longest = longest_drought = 0
    run_start = drought_start = None
    best = (None, None)
    worst = (None, None)
    for season_ in played:
        if season_ in hit:
            run_start = run_start or season_
            length = played.index(season_) - played.index(run_start) + 1
            if length > longest:
                longest, best = length, (run_start, season_)
            drought_start = None
        else:
            drought_start = drought_start or season_
            length = played.index(season_) - played.index(drought_start) + 1
            if length > longest_drought:
                longest_drought, worst = length, (drought_start, season_)
            run_start = None
    current = 0
    for season_ in reversed(played):
        if season_ not in hit:
            break
        current += 1
    since_last = 0
    for season_ in reversed(played):
        if season_ in hit:
            break
        since_last += 1
    return {
        "last_appearance": appeared[-1] if appeared else None,
        "missed": sum(season_ not in hit for season_ in played),
        "seasons_played": len(played),
        "longest_streak": longest,
        "longest_streak_start": best[0],
        "longest_streak_end": best[1],
        "current_streak": current,
        "longest_drought": longest_drought,
        "longest_drought_start": worst[0],
        "longest_drought_end": worst[1],
        "seasons_since_last": since_last,
    }
