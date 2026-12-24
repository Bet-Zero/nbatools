"""Optional statistical evidence in the selected immutable generation.

Read only the subjects and grains supported by each capture. A blank network
on a verified schedule differs from an unknown broadcast on a legacy file.
"""

from __future__ import annotations

import hashlib
import json
import re

import pandas as pd

from nbatools.data.action_state import select_clutch
from nbatools.data.court_evidence import (
    EVENT_STATS,
    GAME_KEY,
    clutch_credits,
    event_counts,
    matched_stints,
    validate_events,
    validate_units,
)
from nbatools.data.data_source import data_exists, data_generation_context, data_source_cache_key
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.lineups import load_league_lineup_viz_for_seasons
from nbatools.data.qualified_slices import served_slices
from nbatools.data.schemas import normalize_season_type
from nbatools.data.shots import AREA, SHOT_STATS, select_shots, verified_shots, verify_scoring
from nbatools.data.verified import read_csv, verify
from nbatools.pipeline.official_schedule import official_final_rows


def _channels(games: pd.DataFrame, schedule: pd.DataFrame, source_sha: str) -> pd.Series:
    final = official_final_rows(schedule, season_type=games.season_type.iloc[0])
    if (
        final is None
        or "national_tv" not in final
        or not final.schedule_source_sha256.eq(source_sha).all()
        or not final.national_tv.fillna("").str.strip().ne("").any()
    ):
        raise ValueError("No verified national broadcast schedule")
    final.index = final.game_id.astype(str).str.zfill(10)
    matches = final.reindex(games.game_id)
    matches.index = games.index
    if (
        not (
            matches.season.eq(games.season)
            & matches.season_type.eq(games.season_type)
            & pd.to_datetime(matches.game_date).eq(pd.to_datetime(games.game_date))
            & (
                (matches.team_a_id.eq(games.team_id) & matches.team_b_id.eq(games.opponent_team_id))
                | (
                    matches.team_b_id.eq(games.team_id)
                    & matches.team_a_id.eq(games.opponent_team_id)
                )
            )
        )
        .fillna(False)
        .all()
    ):
        raise ValueError("Broadcast evidence does not match the requested games")
    return matches.national_tv.astype("string").fillna("").str.strip()


@data_generation_context()
def national_tv(games: pd.DataFrame) -> pd.Series:
    """Network list per game, empty for no listing and NA for missing evidence."""
    # Season frames can arrive with overlapping original row labels.
    rows = games.reset_index(drop=True)
    result = pd.Series(pd.NA, index=rows.index, dtype="string")
    slices = served_slices()
    for (season, kind), group in rows.groupby(["season", "season_type"]):
        receipt = slices.get((season, kind))
        suffix = _suffix(season, kind)
        if receipt:
            schedule = read_csv(f"raw/schedule/{suffix}.csv", dtype={"game_id": str})
            source_sha = receipt["source_schedule_sha256"]
        else:
            table = f"raw/court_sources/{suffix}/broadcasts.csv"
            if not data_exists(table):
                continue
            proof = _proof(suffix, "broadcasts")
            schedule = read_csv(table, dtype={"game_id": str})
            if (
                len(schedule) != proof["rows"]
                or schedule.national_tv.notna().sum() != proof["listed"]
            ):
                raise ValueError("Broadcast coverage differs from archive")
            source_sha = proof["dependencies"][f"raw/court_sources/{season}-schedule.json"]
        result.loc[group.index] = _channels(group, schedule, source_sha)
    result.index = games.index
    return result


def _suffix(season: str, kind: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}", season) or kind not in {"Regular Season", "Playoffs"}:
        raise ValueError("Invalid season or competition")
    return f"{season}_{normalize_season_type(kind)}"


def _proof(suffix: str, name: str) -> dict:
    path = f"metadata/court-sources/{suffix}.json"
    if not data_exists(path):
        raise ValueError("No qualified court evidence for this season")
    source = json.loads(verify(path).read_bytes())
    if name not in source:
        raise ValueError("Missing source for this operation")
    item = source[name]
    required = {f"raw/{side}_game_stats/{suffix}.csv" for side in ("player", "team")}
    root = f"raw/court_sources/{suffix}"
    if name == "broadcasts":
        season = suffix.split("_")[0]
        required = {
            f"raw/court_sources/{season}-schedule.json",
            f"{root}/broadcasts.csv",
            f"raw/games/{suffix}.csv",
            f"raw/team_game_stats/{suffix}.csv",
        }
    elif name == "lineups":
        required.update([f"{root}/lineups.json", f"raw/league_lineup_viz/{suffix}.csv"])
    else:
        ids = item.get("game_ids", [])
        if (
            not ids
            or len(ids) != len(set(ids))
            or not all(re.fullmatch(r"\d{10}", gid) for gid in ids)
        ):
            raise ValueError("Invalid court game coverage")
        if name == "events":
            required.add(f"raw/play_by_play_events/{suffix}.csv")
            required.update(f"{root}/{gid}-cdn.csv" for gid in ids)
        elif name == "rotations":
            required.update(f"{root}/{gid}-rotation.json" for gid in ids)
    if required != set(item.get("dependencies", {})):
        raise ValueError("Incomplete court evidence dependencies")
    for file, sha in item["dependencies"].items():
        with verify(file).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != sha:
                raise ValueError("Stale court evidence")
    return item


def _scope(frame: pd.DataFrame, season: str, kind: str):
    if not frame.season.eq(season).all() or not frame.season_type.eq(kind).all():
        raise ValueError("Court source scope mismatch")


@data_generation_context()
def lineups(season: str, season_type: str) -> pd.DataFrame:
    """Season units and rates at the exact source minute floor."""
    suffix = _suffix(season, season_type)

    def load():
        proof = _proof(suffix, "lineups")
        units = load_league_lineup_viz_for_seasons([season], season_type)
        players = read_csv(
            f"raw/player_game_stats/{suffix}.csv",
            usecols=["team_id", "player_id", "season", "season_type"],
        )
        _scope(units, season, season_type)
        _scope(players, season, season_type)
        validate_units(units, players)
        if (
            len(units) != proof["rows"]
            or not units.unit_size.eq(proof["unit_size"]).all()
            or not units.minute_minimum.eq(proof["minute_minimum"]).all()
        ):
            raise ValueError("Unit coverage differs from the qualified capture")
        return units

    return FRAME_CACHE.get_or_load(("verified-units", data_source_cache_key(), suffix), load).copy()


def _boxes(season, kind, ids):
    frames = []
    for name in ("team_game_stats", "player_game_stats"):
        boxes = read_csv(f"raw/{name}/{_suffix(season, kind)}.csv", dtype={"game_id": str})
        _scope(boxes, season, kind)
        boxes["game_id"] = boxes.game_id.str.zfill(10)
        subset = boxes[boxes.game_id.isin(ids)]
        if set(subset.game_id) != ids:
            raise ValueError("Missing boxes for optional scope")
        frames.append(subset)
    return frames


@data_generation_context()
def on_off(season: str, season_type: str, game_ids=None, *, include_spans=False) -> pd.DataFrame:
    """Verified matched rotation intervals only for the requested set of games."""
    if not game_ids:
        raise ValueError("On/off requires explicit covered games")
    suffix = _suffix(season, season_type)
    ids = set(game_ids)
    proof = _proof(suffix, "rotations")
    if not ids <= set(proof["game_ids"]):
        raise ValueError("Missing rotation evidence for requested games")
    teams, players = _boxes(season, season_type, ids)
    result = []
    for gid in sorted(ids):
        if not re.fullmatch(r"\d{10}", gid):
            raise ValueError("Invalid game ID")
        rotation = json.loads(
            verify(f"raw/court_sources/{suffix}/{gid}-rotation.json").read_bytes()
        )
        result.append(
            matched_stints(
                rotation,
                teams[teams.game_id.eq(gid)],
                players[players.game_id.eq(gid)],
                include_spans=include_spans,
            )
        )
    result = pd.concat(result, ignore_index=True)
    if ids == set(proof["game_ids"]) and len(result) != proof["rows"]:
        raise ValueError("Incomplete rotation coverage")
    return result


class ActionLimit(ValueError):
    """The evidence may exist, but the verified partition exceeds the scan budget."""


@data_generation_context()
def action_rows(games, *, basis, shots=None, by_passer=False, detail=False, allow_subset=False):
    """Require every requested game before projecting the selected actions."""
    keys = [*GAME_KEY, "player_id"] if "player_id" in games else GAME_KEY
    counts = []
    if games[["season", "season_type", *keys]].isna().any().any():
        raise ValueError("Missing game or subject identity")
    for (season, kind), group in games.groupby(["season", "season_type"]):
        suffix = _suffix(season, kind)
        ids = set(group.game_id)
        proof = _proof(suffix, "events")
        if not ids <= set(proof["game_ids"]):
            raise ValueError("Missing trusted play-by-play for requested games")
        if proof["rows"] > 100_000:
            raise ActionLimit(
                "This competition file exceeds the 100,000-action limit. "
                "Select games from a smaller covered competition or use game boxes."
            )
        events = read_csv(f"raw/play_by_play_events/{suffix}.csv", dtype={"game_id": str})
        _scope(events, season, kind)
        events["game_id"] = events.game_id.str.zfill(10)
        if set(events.game_id) != set(proof["game_ids"]) or len(events) != proof["rows"]:
            raise ValueError("Incomplete event coverage")
        teams, players = _boxes(season, kind, ids)
        boxes = players if "player_id" in games else teams
        match = group[keys].merge(boxes[keys], on=keys, validate="one_to_one")
        if len(match) != len(group):
            raise ValueError("Unmatched game or subject identity")
        subset = events[events.game_id.isin(ids)]
        actions = validate_events(subset, teams, players)
        if detail:
            # A raw display name may be a surname shared by teammates.
            # Resolve each actor on the same game and side as the credit.
            identity = [*GAME_KEY, "player_id"]
            actors = players.set_index(identity).player_name
            actions["player_name"] = actors.reindex(
                pd.MultiIndex.from_frame(actions[identity])
            ).to_numpy()
        original = pd.concat(
            [
                read_csv(f"raw/court_sources/{suffix}/{gid}-cdn.csv", dtype={"gameId": str})
                for gid in sorted(ids)
            ],
            ignore_index=True,
        )
        if basis == "shots":
            if shots and not set(shots.assisted_by or ()) <= set(players.player_id):
                raise ValueError("Unknown passer for the requested games")
            verified = verified_shots(
                actions,
                original,
                teams,
                players,
                require_location=shots is not None and shots.zone in AREA,
            )
            chosen = select_shots(verified, shots, by_passer=by_passer)
            groups = [*keys, "passer_id"] if by_passer else keys
            fields = [
                k
                for k in SHOT_STATS
                if not (by_passer or shots and shots.assisted_by) or k not in {"fga", "fg3a"}
            ]
            summaries = event_counts(chosen, groups, fields, detail=detail)
        else:
            verify_scoring(actions, original)
            summaries = clutch_credits(
                actions[select_clutch(actions)], by_player="player_id" in games, detail=detail
            )
        matched = summaries.merge(group[keys], on=keys, validate="many_to_one")
        if len(matched) != len(summaries) and not allow_subset:
            raise ValueError("Unmatched action credit")
        counts.append(matched)
    if not counts:
        return pd.DataFrame(columns=[*keys, "clutch_events", *EVENT_STATS])
    return pd.concat(counts, ignore_index=True)


def clutch(games: pd.DataFrame) -> pd.DataFrame:
    """Compatibility path for individual clutch measurements."""
    return action_rows(games, basis="clutch", allow_subset=True)
