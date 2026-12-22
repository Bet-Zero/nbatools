"""Qualify clock corrections for inconsistent closed-season player boxes, offline.

Use --base GENERATION_DIR --manifest-sha256 SHA --work NEW_DIR --captures DIR.
The directory must contain the forty retained Traditional V3 files named by game ID.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from nbatools.data.identity.players import player_name_key
from nbatools.data.participation.historical_clocks import (
    GAME_IDS,
    PROOF,
    PROOF_SHA256,
    SCOPES,
    SOURCES,
    TABLE,
)
from nbatools.data.schemas import normalize_season_type
from tools.cloud_nba_archive import MIRROR
from tools.qualify_optional import REVISION, digest, qualify_layer, write

BASE_SHA256 = "801da27613d6fcf9fc57d7e851f85625d74dc2cf706037e7576d97df2f460028"
CAPTURES_SHA256 = "40c900d2687872ed91d57fc75010bcd5fa039e370db8f5795c49ca7b1017938d"
COUNTS = {
    "pts": "points",
    "fgm": "fieldGoalsMade",
    "fga": "fieldGoalsAttempted",
    "fg3m": "threePointersMade",
    "fg3a": "threePointersAttempted",
    "ftm": "freeThrowsMade",
    "fta": "freeThrowsAttempted",
    "oreb": "reboundsOffensive",
    "dreb": "reboundsDefensive",
    "reb": "reboundsTotal",
    "ast": "assists",
    "stl": "steals",
    "blk": "blocks",
    "tov": "turnovers",
    "pf": "foulsPersonal",
}


def capture_path(game_id):
    if game_id not in GAME_IDS:
        raise ValueError("Outside the bounded historical clock scope")
    year = int(game_id[3:5])
    year += 1901 if year >= 96 else 2001
    return f"nba_stats/json/boxscoretraditionalv3/{year}/{game_id}.json"


def inconsistent_games(players):
    """Test feasibility, never substitute a presumed regulation or overtime duration.

    Allow one minute per listed player, including seasons with truncated clocks.
    A complete game needs one shared duration on both sides. Check whether the
    intersecting intervals admit any 5 × (48 + 5k) team minutes for integer k ≥ 0.
    """
    sides = players.groupby(["game_id", "team_id"]).minutes.agg(["sum", "size"])
    if not sides.groupby(level=0).size().eq(2).all():
        raise ValueError("Unpaired historical player boxes")
    lower = (sides["sum"] - sides["size"]).groupby(level=0).max()
    upper = (sides["sum"] + sides["size"]).groupby(level=0).min()
    first = 240 + 25 * np.ceil((lower - 240) / 25).clip(lower=0)
    return set(lower.index[first > upper])


def _seconds(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,3}:[0-5][0-9]", value):
        raise ValueError("Invalid NBA traditional clock")
    minutes, seconds = map(int, value.split(":"))
    return minutes * 60 + seconds


def _name_matches(row, person):
    # Identity already requires exact person ID, date, team and all counting stats.
    # Some source names put the family first or expand a one-word display name.
    first, last = person["firstName"], person["familyName"]
    choices = [first + " " + last, last + " " + first]
    if len(row.player_name.split()) == 1:
        choices.append(first)
    return player_name_key(row.player_name) in {player_name_key(s) for s in choices}


def _counts(stats, row):
    values = {}
    for key, name in COUNTS.items():
        value = stats[name]
        if type(value) is not int or value < 0 or value != getattr(row, key):
            raise ValueError(f"Traditional {key} differs from the original box")
        values[key] = value
    return values


def _side_conflict(history, row, excess, seconds):
    # Never move the player. Withhold only if removing this line alone reconciles
    # the broken time and all other appearances bracket it on the opposing side.
    if abs(excess - seconds) > 2:
        return False
    rest = history[
        history.player_id.eq(row.player_id)
        & history.minutes.gt(0)
        & history.game_id.ne(row.game_id)
    ]
    return (
        rest.game_date.lt(row.game_date).any()
        and rest.game_date.gt(row.game_date).any()
        and rest.team_id.eq(row.opponent_team_id).all()
    )


def game_clocks(document, game, teams, history):
    """Reconcile one original packet. Clock contradictions withhold both sides."""
    gid = game.game_id
    box = document["boxScoreTraditional"]
    expected_request = f"http://nba.cloud/games/{gid}/boxscoretraditional?Format=json"
    if box["gameId"] != gid or document["meta"]["request"] != expected_request or not game.is_final:
        raise ValueError("Traditional game identity differs")
    rows = history[history.game_id.eq(gid)]
    listed = {r.player_id: r for r in rows.itertuples()}
    if len(listed) != len(rows) or len(teams) != 2 or not teams.team_id.is_unique:
        raise ValueError("Incomplete game identity")
    times, conflicts, seen = {}, {}, set()
    durations = set()
    broken = False
    for role in ("home", "away"):
        team = box[role + "Team"]
        tid = team["teamId"]
        side = teams[teams.team_id.eq(tid)]
        if not (tid == box[role + "TeamId"] == getattr(game, role + "_team_id") and len(side) == 1):
            raise ValueError("Wrong team in traditional game")
        original = side.iloc[0]
        if not (
            team["teamTricode"] == original.team_abbr == getattr(game, role + "_team_abbr")
            and original.game_date == game.game_date
            and original.is_home == int(role == "home")
        ):
            raise ValueError("Wrong traditional team or game date")
        totals = team["statistics"]
        official = _counts(totals, original)
        if totals["plusMinusPoints"] != 2 * original.pts - teams.pts.sum():
            raise ValueError("Traditional team margin differs from final")
        duration = _seconds(totals["minutes"])
        durations.add(duration)
        clocks, sums = {}, Counter()
        for person in team["players"]:
            pid, stats = person["personId"], person["statistics"]
            if type(pid) is not int or pid <= 0 or pid in seen:
                raise ValueError("Invalid or duplicate player identity")
            seen.add(pid)
            if stats["minutes"] == "":
                if pid in listed or any(stats[k] for k in (*COUNTS.values(), "plusMinusPoints")):
                    raise ValueError("Unclocked traditional player contradicts listed activity")
                continue
            row = listed.get(pid)
            if not (
                row is not None
                and row.team_id == tid
                and row.team_abbr == original.team_abbr
                and row.game_date == game.game_date
                and row.opponent_team_id == original.opponent_team_id
                and _name_matches(row, person)
            ):
                raise ValueError("Traditional player identity, team or date differs")
            sums.update(_counts(stats, row))
            if stats["plusMinusPoints"] != row.plus_minus:
                raise ValueError("Player differential differs")
            seconds = _seconds(stats["minutes"])
            if not 0 < 5 * seconds <= duration:
                raise ValueError("Player clock outside the game")
            if person["comment"].strip():
                conflicts[pid] = "comment_conflict"
            clocks[pid] = seconds
        if dict(sums) != official:
            raise ValueError("Traditional players do not reconcile to team counts")
        excess = sum(clocks.values()) - duration
        if abs(excess) > 2:
            broken = True
            for pid, seconds in clocks.items():
                if _side_conflict(history, listed[pid], excess, seconds):
                    conflicts[pid] = "side_conflict"
        times.update(clocks)
    if times.keys() != listed.keys() or len(durations) != 1:
        raise ValueError("Missing player or inconsistent paired game clock")
    duration = durations.pop()
    if duration < 240 * 60 or (duration - 240 * 60) % (25 * 60):
        raise ValueError("Unexpected historical traditional game duration")
    valid = not broken and not conflicts
    return [
        dict(
            season=game.season,
            season_type=game.season_type,
            game_id=gid,
            game_date=game.game_date,
            team_id=listed[pid].team_id,
            player_id=pid,
            player_seconds=times[pid] if valid else "",
            team_seconds=duration if valid else "",
            decision="verified" if valid else conflicts.get(pid, "withheld"),
        )
        for pid in sorted(times)
    ]


def capture_hashes(captures):
    if captures.is_symlink() or {f.name for f in captures.iterdir()} != {
        f"{gid}.json" for gid in GAME_IDS
    }:
        raise ValueError("Expected exactly the bounded traditional packets")
    pins = {}
    for gid in GAME_IDS:
        path = captures / f"{gid}.json"
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 65_000:
            raise ValueError("Oversized or linked clock capture")
        pins[gid] = digest(path)
    if hashlib.sha256(json.dumps(pins, sort_keys=True).encode()).hexdigest() != CAPTURES_SHA256:
        raise ValueError("Traditional source checksums changed")
    return pins


def stage_inputs(stage, captures):
    pins = capture_hashes(captures)
    dependencies, output = {}, []
    scopes = {f"{y}_{normalize_season_type(t)}": (y, t) for y, t in SCOPES}
    reviewed = 0
    for path in sorted((stage / "raw/player_game_stats").glob("*.csv")):
        if (stage / "raw/team_game_advanced" / path.name).exists():
            continue
        suffix = path.stem
        reviewed += 1

        def read(name, usecols=None, filename=path.name):
            rel = f"raw/{name}/{filename}"
            dependencies[rel] = digest(stage / rel)
            frame = pd.read_csv(stage / rel, dtype={"game_id": str}, usecols=usecols)
            frame["game_id"] = frame.game_id.str.zfill(10)
            if usecols is None:
                season, kind = scopes[Path(filename).stem]
                if not frame.season.eq(season).all() or not frame.season_type.eq(kind).all():
                    raise ValueError("Clock season scope differs")
            return frame

        columns = None if suffix in scopes else ["game_id", "team_id", "minutes"]
        players = read("player_game_stats", columns)
        affected = inconsistent_games(players)
        if not affected:
            continue
        if suffix not in scopes or not affected <= pins.keys():
            raise ValueError("Historical clock scope changed")
        games, schedule = read("games"), read("schedule")
        teams = read("team_game_stats")
        identity = ["game_id", "game_date", "home_team_id", "away_team_id", "status"]
        finals = games[games.game_id.isin(affected)].merge(
            schedule[identity], on=identity, validate="one_to_one"
        )
        if len(finals) != len(affected) or not finals.status.eq("Final").all():
            raise ValueError("Schedule and final dates disagree")
        for game in finals.sort_values("game_id").itertuples():
            gid = game.game_id
            raw = (captures / f"{gid}.json").read_bytes()
            if hashlib.sha256(raw).hexdigest() != pins[gid]:
                raise ValueError("Original clock capture changed")
            sides = teams[teams.game_id.eq(gid)]
            output.extend(game_clocks(json.loads(raw), game, sides, players))
            source = f"{SOURCES}/{gid}.json"
            write(stage, source, raw)
            dependencies[source] = pins[gid]
    table = pd.DataFrame(output)
    if reviewed != 57 or not output or set(table.game_id) != set(GAME_IDS):
        raise ValueError("Incomplete historical clock audit")
    counts = Counter(table.decision)
    if counts != dict(verified=800, withheld=41, side_conflict=1, comment_conflict=1):
        raise ValueError(f"Unexpected historical clock coverage {dict(counts)}")
    write(stage, TABLE, table.to_csv(index=False).encode())
    dependencies[TABLE] = digest(stage / TABLE)
    proof = dict(
        schema_version=1,
        repository=MIRROR,
        revision=REVISION,
        attribution="NBA Stats BoxScoreTraditionalV3 via SportsDataverse (CC BY 4.0)",
        paths={gid: capture_path(gid) for gid in GAME_IDS},
        base_sha256=BASE_SHA256,
        captures_sha256=CAPTURES_SHA256,
        dependencies=dependencies,
        counts=counts,
        scope=(
            "Closed competitions lacking verified game durations. Allow one whole minute "
            "per listed player on both sides before testing for a common game duration."
        ),
        clocks=(
            "Match game IDs to final dates in the schedule and both box tables. "
            "Use whole-second player and team clocks only if each team's sum differs "
            "by at most two seconds. Withhold both sides on contradictory evidence."
        ),
        withheld_games=sorted(set(table.loc[table.decision.ne("verified"), "game_id"])),
    )
    write(stage, PROOF, json.dumps(proof, sort_keys=True, indent=2).encode())
    if digest(stage / PROOF) != PROOF_SHA256:
        raise ValueError("Historical clock proof differs from the reviewed release")
    return proof


def qualify(base: Path, manifest_sha256: str, work: Path, captures: Path):
    if manifest_sha256 != BASE_SHA256:
        raise ValueError("Pinned directory predecessor required")
    return qualify_layer(
        base, manifest_sha256, work, "clocks", lambda stage: stage_inputs(stage, captures)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "work", "captures"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    print(json.dumps(qualify(**vars(parser.parse_args()))["candidate"], indent=2))
