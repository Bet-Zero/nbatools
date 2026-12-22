"""Keep synthetic box scores complete after a test removes player rows.

Who played comes from box scores, and a box score is complete when its
players' points add up to the team's points (query guide, "Who played"). A
fixture that removes a player's rows to say he didn't play must keep the box
score adding up, or the game becomes unknown: either take his points off the
team's total (``complete_files``) or list a fill-in who scored them
(``fill_in_files``). Expected values come from the files as written.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


def complete_team_points(teams: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """The team rows with points equal to their listed players' points."""
    summed = players.groupby(["game_id", "team_id"]).pts.sum()
    keys = pd.MultiIndex.from_arrays([teams.game_id, teams.team_id])
    out = teams.copy()
    listed = keys.isin(summed.index)
    out.loc[listed, "pts"] = summed.reindex(keys[listed]).to_numpy()
    return out


def complete_files(root: Path, *suffixes: str) -> None:
    """Rewrite each season file's team points from its player file."""
    for suffix in suffixes:
        teams_path = root / "data/raw/team_game_stats" / suffix
        players = pd.read_csv(root / "data/raw/player_game_stats" / suffix)
        complete_team_points(pd.read_csv(teams_path), players).to_csv(teams_path, index=False)


FILL_IN_BASE_ID = 900_000
FILL_IN_NAME = "Fixture Fill-in"


def fill_in_id(team_id: int) -> int:
    """One fill-in per team, so no player is listed on both sides of a game."""
    return FILL_IN_BASE_ID + int(team_id) % 1000


def with_fill_ins(teams: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """The player rows plus a fill-in row for each team-game short of points,
    including team-games with no player rows at all.

    The fill-in scores what the removed rows scored, as a replacement would,
    so team totals stay as they were.
    """
    summed = players.groupby(["game_id", "team_id"]).pts.sum()
    team_pts = teams.set_index(["game_id", "team_id"]).pts
    short = team_pts - summed.reindex(team_pts.index).fillna(0)
    short = short[short > 0]
    if short.empty:
        return players
    # Built from the team's own row, so a game with no player rows gets one.
    rows = teams.set_index(["game_id", "team_id"]).loc[short.index].reset_index()
    rows = rows.reindex(columns=players.columns)
    numeric = players.select_dtypes("number").columns.difference(["game_id", "team_id"])
    rows[numeric] = 0
    rows["player_id"] = rows.team_id.map(fill_in_id)
    rows["player_name"] = rows.team_id.map(lambda team: f"{FILL_IN_NAME} {fill_in_id(team)}")
    rows["minutes"] = 1
    rows["pts"] = short.to_numpy()
    return pd.concat([players, rows[players.columns]], ignore_index=True)


def fill_in_files(root: Path, *suffixes: str) -> None:
    """List a fill-in in each season file's box scores that come up short."""
    for suffix in suffixes:
        teams = pd.read_csv(root / "data/raw/team_game_stats" / suffix)
        players_path = root / "data/raw/player_game_stats" / suffix
        with_fill_ins(teams, pd.read_csv(players_path)).to_csv(players_path, index=False)
