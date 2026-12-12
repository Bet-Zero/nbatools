"""A player's team on a date, and whether he played a given game, from box scores.

Query guide, "Who played": his team on a date is the team of his nearest game
before and after it, when the two agree; a game's complete box score that
doesn't list him with minutes means he didn't play for that team.
"""

from __future__ import annotations

import re
from datetime import date as _date

import pandas as pd

from nbatools.commands.structured_results import SummaryResult

BASIS_DATE = "box scores: his nearest games before and after the date"
BASIS_GAME = "box score of the requested game"


def _calendar_date(value: str) -> _date:
    """An unambiguous ISO calendar date, with no clock silently dropped."""
    if not isinstance(value, str):
        raise ValueError("Membership requires an ISO calendar date")
    try:
        parsed = _date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Membership requires an ISO calendar date") from exc
    if parsed.isoformat() != value:
        raise ValueError("Membership requires an ISO calendar date")
    return parsed


def build_result(
    player_id: int,
    date: str,
    season: str,
    team_id: int | None = None,
    game_id: int | None = None,
    season_type: str = "Regular Season",
) -> SummaryResult:
    """Return explicit unknowns when the box scores can't settle the date or game."""
    from nbatools.commands import _box_score_participation as box

    if player_id is None or any(
        type(value) is not int or value <= 0
        for value in (player_id, team_id, game_id)
        if value is not None
    ):
        raise ValueError("Positive player/team identity is required")
    if season_type not in {"Regular Season", "Playoffs"}:
        raise ValueError("Invalid membership season type")
    if (
        not isinstance(season, str)
        or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", season)
        or int(season[-2:]) != (int(season[:4]) + 1) % 100
    ):
        raise ValueError("Invalid membership season")
    day = _calendar_date(date)
    history = box._history(player_id, [season])
    names = history.player_name.dropna().astype(str)
    player_name = names.iloc[-1] if len(names) else None
    member_team = box.team_on_date(history, day)
    basis = BASIS_DATE
    participation = "unknown"
    team_abbr = None
    if game_id is not None:
        from nbatools.commands.data_utils import load_team_games_for_seasons

        games = load_team_games_for_seasons([season], season_type)
        games = games.loc[pd.to_numeric(games.game_id).eq(game_id)]
        if games.empty or not pd.to_datetime(games.game_date).dt.date.eq(day).all():
            raise ValueError("Requested game/date is absent from the selected season/type")
        sides = set(pd.to_numeric(games.team_id).astype(int))
        sides.update(pd.to_numeric(games.opponent_team_id).astype(int))
        if len(sides) != 2 or (team_id is not None and team_id not in sides):
            raise ValueError("Requested team is outside the game sides")
        rows = box._player_rows([season], season_type)
        mine = rows.loc[rows.player_id.eq(player_id) & rows.game_id.eq(game_id)]
        listed = set(mine.loc[mine.played, "team_id"].astype(int))
        if len(listed) > 1:
            raise ValueError("The box scores list him with minutes for both teams")
        target = team_id if team_id is not None else member_team
        if listed:
            # Listed with minutes: he played that game for that team.
            (played_for,) = listed
            member_team, basis = played_for, BASIS_GAME
            target = played_for if team_id is None else team_id
            participation = "played" if played_for == target else "not_member"
        elif target is not None and member_team is not None:
            if member_team != target:
                participation = "not_member"
            elif mine.loc[mine.team_id.eq(target), "unresolved"].any():
                participation = "unknown"
            elif mine.loc[mine.team_id.eq(target), "explicit_dnp"].any() or (
                game_id,
                target,
            ) in box._complete_boxes([season], season_type):
                participation, basis = "did_not_play", BASIS_GAME
        known_club = games.loc[pd.to_numeric(games.team_id).eq(member_team)]
        if not known_club.empty and "team_abbr" in known_club:
            team_abbr = str(known_club.team_abbr.iloc[0])
    if team_id is not None and member_team is not None:
        state = "member" if member_team == team_id else "not_member"
    else:
        state = "member" if member_team is not None else "unknown"
    summary = pd.DataFrame(
        [
            dict(
                player_id=player_id,
                player_name=player_name,
                member_team_abbr=team_abbr,
                date=date,
                requested_team_id=team_id,
                member_team_id=member_team,
                membership_state=state,
                game_id=game_id,
                participation_state=participation,
                evidence_basis=basis,
            )
        ]
    )
    return SummaryResult(
        summary=summary,
        metadata={"source_hashes": []},
        caveats=[
            "Who played and his team on a date come from the box scores (query guide, "
            '"Who played"). Unknown means the box scores can\'t settle it, never zero '
            "missed games.",
            "Not playing says nothing about why: no injury, health or absence reason.",
        ],
    )
