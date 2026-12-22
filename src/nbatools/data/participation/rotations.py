"""Verify a listed sub-second appearance against two official same-game sources."""

from __future__ import annotations

import json
import re
from decimal import Decimal

import pandas as pd

from nbatools.data.data_source import data_glob
from nbatools.data.verified import read_csv, verify


def _tick(action: dict) -> Decimal:
    """Elapsed game time in deciseconds, including five-minute overtime periods."""
    period = action["period"]
    match = re.fullmatch(r"PT(\d+)M(\d+(?:\.\d+)?)S", action["clock"])
    if not match or type(period) is not int or not 1 <= period <= 14:
        raise ValueError("Invalid play-by-play clock")
    remaining = int(match[1]) * 60 + Decimal(match[2])
    end = min(period, 4) * 7200 + max(0, period - 4) * 3000
    if remaining > (720 if period <= 4 else 300) or Decimal(match[2]) >= 60:
        raise ValueError("Invalid play-by-play clock")
    return end - remaining * 10


def _witnesses(person: pd.DataFrame, actions: list[dict]) -> bool:
    for row in person.itertuples():
        # A rotation entry/exit at the same instant is real evidence only if
        # the NBA also recorded the substitutions on this side at this time.
        entered = False
        confirmed = False
        for a in actions:
            if a["teamId"] != row.TEAM_ID:
                continue
            sub = a["actionType"] == "Substitution"
            if (
                sub
                and a["description"].startswith(f"SUB: {row.PLAYER_LAST} FOR ")
                and _tick(a) == row.start
            ):
                entered = True
            elif entered and a["personId"] == row.PERSON_ID:
                if sub and a["playerName"] == row.PLAYER_LAST and _tick(a) == row.end:
                    confirmed = True
                elif not sub and row.start < row.end and row.start <= _tick(a) <= row.end:
                    confirmed = True
        if not confirmed:
            return False
    return True


def rotation_clocks(
    game: dict, listed: pd.DataFrame, rotation: dict, play_by_play: dict
) -> dict[int, float]:
    """Verified minutes for sub-second player rows, including a true 0:00 appearance."""
    from nbatools.pipeline.player_game_availability_report import _rotation_side
    from nbatools.pipeline.structured_participation import _table

    gid = f"{int(game['game_id']):010d}"
    pbp = play_by_play["game"]
    if (
        rotation.get("resource") != "gamerotation"
        or rotation.get("parameters") != {"GameID": gid, "LeagueID": "00"}
        or pbp["gameId"] != gid
        or not pd.to_numeric(listed.game_id).eq(int(gid)).all()
        or not pd.to_datetime(listed.game_date).eq(pd.Timestamp(game["game_date"])).all()
        or listed.player_id.duplicated().any()
        or not pbp["actions"]
    ):
        raise ValueError("Rotation evidence game mismatch")
    home, away = int(game["home_team_id"]), int(game["away_team_id"])
    h, h_end = _rotation_side(_table(rotation, "HomeTeam"), gid, home)
    a, a_end = _rotation_side(_table(rotation, "AwayTeam"), gid, away)
    turns = pd.concat([h, a], ignore_index=True)
    if set(zip(turns.TEAM_ID, turns.PERSON_ID)) != set(zip(listed.team_id, listed.player_id)):
        raise ValueError("Rotation identities differ from player boxes")
    last = pbp["actions"][-1]
    scores = listed.groupby("team_id").pts.sum()
    if (
        h_end != a_end
        or last["actionType"] != "period"
        or last["subType"] != "end"
        or _tick(last) != h_end
        or int(last["scoreHome"]) != scores[home]
        or int(last["scoreAway"]) != scores[away]
    ):
        raise ValueError("Rotation evidence disagrees with final")
    clocks = {}
    for player in listed.loc[listed.minutes.eq(0), "player_id"]:
        person = turns[turns.PERSON_ID.eq(player)]
        duration = (person.end - person.start).sum()
        if duration >= 10:
            continue
        if not _witnesses(person, pbp["actions"]):
            raise ValueError("No matching substitution at the rotation clock")
        clocks[int(player)] = float(duration) / 600
    if not clocks:
        raise ValueError("No listed sub-second appearances in rotation")
    return clocks


def resolve_rotations(rows: pd.DataFrame, suffix: str) -> None:
    """Attach only evidence in the pinned manifest, never a live lookup."""
    folder = f"raw/rotation_evidence/{suffix.removesuffix('.csv')}"
    pairs = data_glob(f"{folder}/*.json")
    if not pairs:
        return
    games = read_csv(f"raw/games/{suffix}", dtype={"game_id": str})
    games["game_id"] = games.game_id.str.zfill(10)
    by_id = games.set_index("game_id", drop=False)
    if not by_id.index.is_unique:
        raise ValueError("Duplicate rotation game")
    for gid in sorted({path.name[:10] for path in pairs}):
        if not re.fullmatch("[0-9]{10}", gid) or gid not in by_id.index:
            raise ValueError("Unknown rotation game")
        packets = [
            json.loads(verify(f"{folder}/{gid}-{source}.json").read_bytes())
            for source in ("gamerotation", "playbyplayv3")
        ]
        mask = rows.game_id.eq(gid)
        clocks = rotation_clocks(by_id.loc[gid].to_dict(), rows.loc[mask], *packets)
        keys = mask & rows.player_id.isin(clocks)
        if rows.loc[keys, "participation"].eq("did_not_play").any():
            raise ValueError("Conflicting appearance and nonparticipant evidence")
        rows.loc[keys, "participation"] = "played"
        rows.loc[keys, "exact_minutes"] = rows.loc[keys, "player_id"].map(clocks)
