"""Who played, read straight from raw box-score files for real-data tests.

This is the owner's rule (query guide, "Who played") applied to the source
files with plain pandas, without the engine:

- A team's box score is complete when its players' points add up to the
  team's points.
- "Without" a player means a complete box score that doesn't list him with
  minutes. A game whose box score is incomplete is left out.
- A player who never played for the team that season leaves the whole record.

It reads one season and ignores trades, so it is only an oracle for the
default team scope, or for a player who was on the team the whole season.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from nbatools.data.data_source import data_read_csv


@dataclass(frozen=True)
class BoxRecord:
    games: int
    wins: int
    left_out: int
    never_on_team: bool

    @property
    def left_out_note(self) -> str:
        noun = "game" if self.left_out == 1 else "games"
        return f"{self.left_out} {noun} left out: the box score is incomplete, so who played is unknown."

    @property
    def left_out_notes(self) -> list[str]:
        """Every "left out" note the answer should give: none, or the box-score one."""
        return [self.left_out_note] if self.left_out else []


def _read(kind: str, season: str, root: Path | None) -> pd.DataFrame:
    suffix = f"{season}_regular_season.csv"
    if root is not None:
        return pd.read_csv(root / "raw" / kind / suffix)
    return data_read_csv(f"data/raw/{kind}/{suffix}")


def record_without(
    team_abbr: str,
    season: str,
    player_id: int,
    *,
    root: Path | None = None,
    dates: tuple[str, str] | None = None,
) -> BoxRecord:
    teams = _read("team_game_stats", season, root)
    players = _read("player_game_stats", season, root)
    teams = teams.loc[teams.team_abbr.eq(team_abbr)].copy()
    assert not teams.empty, team_abbr
    team_id = int(teams.team_id.iloc[0])
    players = players.loc[players.team_id.astype(int).eq(team_id)]
    played = players.loc[
        players.player_id.astype(int).eq(player_id)
        & pd.to_numeric(players.minutes, errors="coerce").gt(0)
    ]
    never = played.empty
    if dates is not None:
        day = pd.to_datetime(teams.game_date)
        teams = teams.loc[day.between(pd.Timestamp(dates[0]), pd.Timestamp(dates[1]))]
    summed = players.groupby(players.game_id.astype(int)).pts.sum()
    gid = teams.game_id.astype(int)
    complete = gid.map(summed).eq(teams.pts.to_numpy())
    if never:
        kept = teams
        left = 0
    else:
        kept = teams.loc[complete & ~gid.isin(played.game_id.astype(int))]
        # A box that lists him with minutes shows he played: known, not left out.
        left = int((~complete & ~gid.isin(played.game_id.astype(int))).sum())
    return BoxRecord(len(kept), int(kept.wl.eq("W").sum()), left, never)
