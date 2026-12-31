"""Same-side identity disambiguation from historical game logs."""

from __future__ import annotations

import re

import pandas as pd

from nbatools.data.identity.entity_resolution import (
    _get_player_first_name_index,
    _strip_accents,
    player_ids_for_name,
    player_last_name_candidates,
)
from nbatools.data.identity.franchise import team_value_mask
from nbatools.data.identity.players import select_player_rows
from nbatools.data.seasons import (
    default_end_season,
    int_to_season,
    resolve_seasons,
    season_to_int,
)


def teammate_reference_ids(fragment: str) -> set[str]:
    """Find indexed identities for one complete first or last name."""
    word = _strip_accents(fragment.strip().lower())
    if not re.fullmatch(r"[a-z][a-z.'\-]+", word):
        return set()
    key = word
    candidates = set(player_last_name_candidates(key)) | set(
        _get_player_first_name_index().get(key, [])
    )
    return {player_id for name in candidates for player_id in player_ids_for_name(name)}


def resolve_teammate(
    fragment: str | None,
    *,
    team: str | None,
    player: str | None,
    season: str | None,
    start_season: str | None,
    end_season: str | None,
    season_type: str,
    include_previous: bool = True,
) -> str | None:
    """Resolve a single first or last name using the subject's teammates.

    If nobody in the requested season matches, check the two preceding seasons
    from newest to oldest. This identifies a former teammate. The requested games
    still determine whether and where he played.
    """
    if not (team or player):
        return None
    ids = teammate_reference_ids(fragment or "")
    if not ids:
        return None

    side = _same_side_rows(team, player, season, start_season, end_season, season_type)
    if side is None:
        return None
    matched = side[side["player_id"].astype(str).isin(ids)]
    if include_previous and matched.empty and not (start_season or end_season):
        for prior_side in _recent_teammate_sides(team, player, season, season_type):
            matched = prior_side[prior_side["player_id"].astype(str).isin(ids)]
            if not matched.empty:
                break
    if matched["player_id"].nunique() != 1:
        return None
    return str(matched["player_name"].mode().iloc[0])


def shares_side(
    name: str,
    *,
    player: str,
    season: str | None,
    start_season: str | None,
    end_season: str | None,
    season_type: str,
) -> bool:
    """Whether exact-game evidence associates ``name`` with ``player`` on a side."""
    side = _same_side_rows(None, player, season, start_season, end_season, season_type)
    if side is None:
        return False
    if not select_player_rows(side, name).empty:
        return True
    if not (start_season or end_season):
        if any(
            not select_player_rows(prior, name).empty
            for prior in _recent_teammate_sides(None, player, season, season_type)
        ):
            return True
    # Listed nonparticipants have no appearance row. Exact-game association
    # reads the condition; execution still qualifies every candidate's state.
    from nbatools.data.game_logs import load_player_games_for_seasons
    from nbatools.data.participation.observations import (
        load_observations,
        resolve_observed_name,
    )

    seasons = (
        resolve_seasons(season, start_season, end_season)
        if season or (start_season and end_season)
        else [default_end_season(season_type)]
    )
    try:
        if not resolve_observed_name(name, seasons, season_type).is_confident:
            return False
        listed = select_player_rows(load_observations(seasons, season_type), name)
        own = select_player_rows(load_player_games_for_seasons(seasons, season_type), player)
        keys = ["game_id", "team_id", "game_date"]
        listed, own = listed[keys].copy(), own[keys].copy()
        for rows in [listed, own]:
            for col in keys[:2]:
                rows[col] = pd.to_numeric(rows[col], errors="raise")
            rows.game_date = pd.to_datetime(rows.game_date).dt.normalize()
        return not listed.merge(own, on=keys).empty
    except (ValueError, FileNotFoundError, KeyError):
        return False


def player_team_sides(player_id: int, team: str, season: str, competition: str) -> set[str]:
    """Evidence for either reading of an ambiguous club, independent of box values."""
    from nbatools.data.game_logs import load_player_games_for_seasons

    try:
        games = load_player_games_for_seasons([season], competition)
    except (ValueError, FileNotFoundError):
        return set()
    if games.empty or "player_id" not in games:
        return set()
    rows = games.loc[games.player_id.astype(str).eq(str(player_id))]
    return {
        side
        for side, prefix in (("team", ""), ("opponent", "opponent_"))
        if team_value_mask(rows, team, prefix=prefix).any()
    }


def participant_sides(
    other_id: int,
    season: str,
    competition: str,
    *,
    player: int | None,
    team: str | None,
    opponents: list[str],
) -> set[str]:
    """Identify plausible sides, independently of whether a given game was missed."""
    from nbatools.data.game_logs import load_player_games_for_seasons

    try:
        games = load_player_games_for_seasons([season], competition)
    except (ValueError, FileNotFoundError):
        return set()
    if games.empty or not {"player_id", "team_id", "opponent_team_id"} <= set(games):
        return set()
    ids = pd.to_numeric(games.player_id, errors="coerce")
    own = games.loc[ids.eq(player)] if player else games
    if team:
        own = own.loc[team_value_mask(own, team)]
    other = games.loc[ids.eq(other_id)]
    if own.empty or other.empty:
        return set()
    sides = set()
    if own.team_id.isin(other.team_id).any():
        sides.add("team")
    if opponents:
        if any(team_value_mask(other, club).any() for club in opponents):
            sides.add("opponent")
    elif own.opponent_team_id.isin(other.team_id).any():
        # They need not both appear in the same game. The selection
        # independently verifies rostered absences for the actual side.
        sides.add("opponent")
    return sides


def _same_side_rows(team, player, season, start_season, end_season, season_type):
    """Rows of the team's players, or of the player's teammates, in the seasons."""
    from nbatools.data.game_logs import load_player_games_for_seasons

    try:
        if start_season and end_season and not season:
            seasons = resolve_seasons(None, start_season, end_season)
        else:
            seasons = [season or default_end_season(season_type)]
        games = load_player_games_for_seasons(seasons, season_type)
    except (ValueError, FileNotFoundError):
        return None
    if games.empty or "player_id" not in games.columns:
        return None

    if team:
        side = games[team_value_mask(games, team)]
    else:
        own = select_player_rows(games, player)
        if own.empty or "team_id" not in own.columns:
            return None
        pairs = set(zip(own["game_id"].astype(str), own["team_id"].astype(str)))
        keys = zip(games["game_id"].astype(str), games["team_id"].astype(str))
        side = games[[k in pairs for k in keys]]
        side = side[~side["player_id"].astype(str).isin(set(own["player_id"].astype(str)))]

    return side


def _recent_teammate_sides(team, player, season, season_type):

    year = season_to_int(season or default_end_season(season_type))
    for previous in (year - 1, year - 2):
        rows = _same_side_rows(team, player, int_to_season(previous), None, None, season_type)
        if rows is not None:
            yield rows
