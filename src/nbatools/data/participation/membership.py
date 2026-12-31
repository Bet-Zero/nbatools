"""Date-specific team membership from nearest confirmed appearances on both sides."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from nbatools.data.data_source import (
    PLAYER_NAMES_PATH,
    current_data_generation,
    data_generation_context,
    data_glob,
    data_source_cache_key,
)
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.player_games import EvidenceUnavailable, PlayerSeason, load_player_season
from nbatools.data.qualified_slices import served_slices
from nbatools.data.schemas import normalize_season_type
from nbatools.data.verified import read_csv
from nbatools.deadlines import remaining_query_work

_COLUMNS = ["game_date", "team_id", "participation"]
_SEASON = re.compile(r"(\d{4}-\d{2})_(regular_season|playoffs)\.csv")


def _index() -> pd.DataFrame:
    # The name ledger is derived from the root logs only. Qualified slices can
    # include current players who are absent from every historical season.
    frames = [read_csv(PLAYER_NAMES_PATH.as_posix(), usecols=["player_id", "season"])]
    for season, kind in served_slices():
        name = f"raw/player_game_stats/{season}_{normalize_season_type(kind)}.csv"
        frames.append(read_csv(name, usecols=["player_id", "season"]))
    return pd.concat(frames, ignore_index=True).drop_duplicates()


def _known_seasons(player_id: int) -> set[str]:
    index = FRAME_CACHE.get_or_load(("membership-index", data_source_cache_key()), _index)
    return set(index.loc[index.player_id.eq(player_id), "season"])


def first_listed_season(player_id: int) -> str | None:
    """A candidate only. The roster must still establish rookie status."""
    with data_generation_context():
        return min(_known_seasons(player_id), default=None)


def known_player(player_id: int) -> bool:
    """An ID with boxes elsewhere can be absent for an entire competition."""
    with data_generation_context():
        return bool(_known_seasons(player_id))


class MembershipEvidence:
    """Hold full-season appearance columns for missed predicates in one pinned request."""

    def __init__(self, player_ids: set[int]):
        self.players = frozenset(player_ids)
        self._source = data_source_cache_key() if self.players else None
        self._parts: dict[tuple[str, str], pd.DataFrame] = {}

    def add(self, part: PlayerSeason) -> None:
        """Take the verified loader result before any team, date or subject filtering."""
        if not self.players:
            return
        if part.generation != current_data_generation() or self._source != data_source_cache_key():
            raise EvidenceUnavailable("Membership requires a single verified generation")
        rows = part.rows
        key = (rows.season.iat[0], rows.season_type.iat[0])
        include = ["player_id", *_COLUMNS]
        if "side_disputed" in rows:
            include.append("side_disputed")
        self._parts[key] = rows.loc[rows.player_id.isin(self.players), include].copy()

    def read(self, season: str, kind: str, player_id: int) -> pd.DataFrame:
        if player_id not in self.players or self._source != data_source_cache_key():
            raise EvidenceUnavailable("Player or generation outside this membership scope")
        key = (season, kind)
        if key not in self._parts:
            self.add(load_player_season(season, kind))
        rows = self._parts[key]
        return rows.loc[rows.player_id.eq(player_id)].drop(columns="player_id")


def _history(player_id: int, games: pd.DataFrame, evidence: MembershipEvidence) -> pd.DataFrame:
    """Read both competitions, crossing any number of seasons until bracketed."""
    partitions = {}
    for path in data_glob("raw/games/*.csv"):
        if match := _SEASON.fullmatch(path.name):
            kind = "Regular Season" if match[2] == "regular_season" else "Playoffs"
            partitions.setdefault(match[1], set()).add(kind)
    years = sorted(partitions)
    if "season" in games:
        # Multi-season frames hold nominal categories. Use the observed
        # season labels in this scope, regardless of their storage codes.
        observed = games.season.unique()
        start, end = min(observed), max(observed)
    else:
        # Both season labels can occur in the same calendar year, including
        # the delayed end to 2019–20. Actual game dates determine the anchors.
        start = str(games.game_date.min().year - 1)
        end = str(games.game_date.max().year + 1)
    known = _known_seasons(player_id)
    frames = []

    def read(year: str) -> bool:
        found = False
        for kind in sorted(partitions[year]):
            remaining_query_work()
            mine = evidence.read(year, kind, player_id)
            if not mine.empty:
                frames.append(mine)
                found |= bool(mine.participation.eq("played").any())
        return found

    for year in years:
        if start <= year <= end:
            read(year)
    selected = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=_COLUMNS)
    confirmed = selected.loc[selected.participation.eq("played"), "game_date"]
    if confirmed.empty or confirmed.min() > games.game_date.min():
        for year in reversed(years):
            if year < start and (not known or year in known) and read(year):
                break
    if confirmed.empty or confirmed.max() < games.game_date.max():
        for year in years:
            if year > end and (not known or year in known) and read(year):
                break
    return pd.concat(frames, ignore_index=True) if frames else selected


def _on_dates(history: pd.DataFrame, games: pd.DataFrame) -> pd.Series:
    """A possible intervening appearance for another side blocks an inference."""
    known = history[history.participation.eq("played")].sort_values("game_date")
    unknown = history[history.participation.eq("unknown")]
    if known.empty or games.empty:
        return pd.Series(pd.NA, index=games.index, dtype="boolean")
    dates = known.game_date.to_numpy(dtype="datetime64[D]")
    candidates = games.game_date.to_numpy(dtype="datetime64[D]")
    before = dates.searchsorted(candidates, side="right") - 1
    after = dates.searchsorted(candidates, side="left")
    # Missing anchors, trade intervals and conflicting same-day teams are unknown.
    inside = (before >= 0) & (after < len(dates)) & ~np.isnat(candidates)
    after = after.clip(max=len(dates) - 1)
    teams = known.team_id.to_numpy()
    stable = inside & (teams[before] == teams[after])
    for row in unknown.itertuples():
        when = np.datetime64(row.game_date, "D")
        stable &= ~(
            (dates[before] <= when)
            & (when <= dates[after])
            & ((teams[before] != row.team_id) | (getattr(row, "side_disputed", False) is True))
        )
    result = pd.Series(
        teams[before] == games.team_id.to_numpy(), index=games.index, dtype="boolean"
    )
    return result.mask(~stable)


def membership(
    player_id: int, games: pd.DataFrame, *, evidence: MembershipEvidence | None = None
) -> pd.Series:
    """Nullable boolean for the row's team, aligned to the original game index."""
    if games.empty:
        return pd.Series(index=games.index, dtype="boolean")
    with data_generation_context():
        history = _history(player_id, games, evidence or MembershipEvidence({player_id}))
        return _on_dates(history, games)
