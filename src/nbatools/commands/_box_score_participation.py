"""Who played in a game, from the box scores.

A player played for a team in a game when the team's box score lists them with
minutes. A team's box score that doesn't list them with minutes means they
didn't play, whatever the reason. A game whose box score is missing can't be
decided either way, so the question is refused rather than guessed.
"""

from __future__ import annotations

import re

import pandas as pd

from nbatools.commands._player_identity import player_name_mask
from nbatools.commands.entity_resolution import player_ids_for_name
from nbatools.data_source import data_source_cache_key
from nbatools.dataframe_cache import FRAME_CACHE

AppearanceSide = str  # "team", "opponent" or "game"


def _box_scores(seasons: list[str], season_type: str) -> pd.DataFrame:
    """Every player-game row with minutes: game_id, team_id, player_id, player_name."""

    def load() -> pd.DataFrame:
        from nbatools.commands.data_utils import load_player_games_for_seasons

        try:
            rows = load_player_games_for_seasons(seasons, season_type)
        except FileNotFoundError:
            return pd.DataFrame(columns=["game_id", "team_id", "player_id", "player_name"])
        if not {"game_id", "team_id", "player_id", "minutes"}.issubset(rows.columns):
            raise ValueError("Box scores lack game, team, player or minutes")
        played = rows.loc[pd.to_numeric(rows.minutes, errors="coerce").gt(0)]
        frame = pd.DataFrame(
            {
                "game_id": pd.to_numeric(played.game_id).astype("int64"),
                "team_id": pd.to_numeric(played.team_id).astype("int64"),
                "player_id": pd.to_numeric(played.player_id).astype("int64"),
                "player_name": played.get("player_name", pd.Series("", index=played.index)),
            }
        )
        return frame.reset_index(drop=True)

    return FRAME_CACHE.get_or_load(
        ("box-score-participation", data_source_cache_key(), tuple(seasons), season_type), load
    )


def player_id_for(name: str, boxes: pd.DataFrame) -> int:
    """The one player a name means, from the player catalog and the box scores."""
    ids = {int(value) for value in player_ids_for_name(name) if str(value).isdigit()}
    in_boxes = set(boxes.loc[player_name_mask(boxes, name), "player_id"].astype(int))
    if not ids:
        ids = in_boxes
    elif len(ids) > 1 and len(ids & set(boxes.player_id)) == 1:
        ids &= set(boxes.player_id)  # Namesakes: the one who played in these seasons.
    if len(ids) != 1:
        raise ValueError(f"Unavailable or ambiguous player identity for {name}")
    return ids.pop()


def _names(reference: str) -> list[str]:
    return [name for name in re.split(r"\s+and\s+", reference.strip(), flags=re.I) if name]


def select_games(
    candidates: pd.DataFrame,
    conditions: list[tuple[str, bool]],
    seasons: list[str],
    season_type: str,
    *,
    side: AppearanceSide = "team",
) -> pd.DataFrame:
    """Keep the candidate team-games where each (player, played) condition holds.

    ``side`` says whose box score counts: the row's team, its opponent, or
    either team in the game. "auto" uses the opponent's box when the player
    only ever appears there in these games, and the team's otherwise.
    """
    if candidates.empty or not conditions:
        return candidates.copy()
    if not {"game_id", "team_id"}.issubset(candidates.columns):
        raise ValueError("Participation requires game and team identity")
    needs_opponent = side in {"opponent", "game", "auto"}
    if needs_opponent and "opponent_team_id" not in candidates.columns:
        raise ValueError("Participation on the other side requires the opponent's identity")
    boxes = _box_scores(seasons, season_type)
    with_box = set(zip(boxes.game_id, boxes.team_id))
    games = pd.to_numeric(candidates.game_id).astype("int64").tolist()
    teams = pd.to_numeric(candidates.team_id).astype("int64").tolist()
    opponents = (
        pd.to_numeric(candidates.opponent_team_id).astype("int64").tolist()
        if needs_opponent
        else [None] * len(games)
    )
    keep = pd.Series(True, index=candidates.index)
    for name, played in conditions:
        player_id = player_id_for(name, boxes)
        appeared = set(
            zip(
                boxes.loc[boxes.player_id.eq(player_id), "game_id"],
                boxes.loc[boxes.player_id.eq(player_id), "team_id"],
            )
        )
        player_side = side
        if side == "auto":
            on_own = any((g, t) in appeared for g, t in zip(games, teams))
            on_other = any((g, o) in appeared for g, o in zip(games, opponents))
            if on_own and on_other:
                raise ValueError(f"{name} played on both sides of these games")
            player_side = "opponent" if on_other else "team"
        states = []
        for game, team, opponent in zip(games, teams, opponents):
            sides = (
                [team]
                if player_side == "team"
                else [opponent]
                if player_side == "opponent"
                else [team, opponent]
            )
            if any((game, value) not in with_box for value in sides):
                raise ValueError(f"No box score for game {game:010d}, so who played is unknown")
            states.append(any((game, value) in appeared for value in sides) == played)
        keep &= pd.Series(states, index=candidates.index)
    return candidates.loc[keep].copy()


def conditions_from(with_player: str | None, without_player: str | None) -> list[tuple[str, bool]]:
    return [(name, True) for name in _names(with_player or "")] + [
        (name, False) for name in _names(without_player or "")
    ]
