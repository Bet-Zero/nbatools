"""Verified calendar, physical site and score states for complete game partitions."""

import base64
from calendar import month_name, monthrange
from datetime import date

import numpy as np
import pandas as pd

from nbatools.data.arenas import BUILDINGS, BY_SOURCE_NAME
from nbatools.data.data_source import DataSourceError
from nbatools.data.game_evidence import REGULAR, fingerprint, reference, selected
from nbatools.data.player_games import CoverageGap
from nbatools.data.schemas import normalize_season_type
from nbatools.data.verified import read_csv
from nbatools.deadlines import QueryWorkExpired
from nbatools.statistics.studies import CHECKPOINTS, SCORE_STATES

CANCELLED_BREAKS = {"1998-99"}
REFERENCE_CREDIT = (
    "Game reference adapted from sportsdataverse, © 2026 hoopR.nba.stats.raw, hoopR.nba "
    "and hoopR.nba.raw authors. CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)."
)
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
CUP_STAGES = ("non_cup", "group", "quarterfinal", "semifinal")
MONTHS = tuple(month_name[1:])
CALENDAR_DAYS = {
    100 * month + day: f"{month:02}-{day:02}"
    for month in range(1, 13)
    for day in range(1, monthrange(2000, month)[1] + 1)
}
GAME_CONTEXT = {
    "weekday",
    "day_type",
    "calendar_month",
    "calendar_day",
    "all_star",
    "arena",
    "cup_stage",
}


def _games(rows):
    # One side of every validated final. Team IDs are stable even on neutral courts.
    lower = (
        rows.loc[
            rows.team_id.lt(rows.opponent_team_id) & ~rows.game_id.str.startswith("005"),
            ["game_id", "game_date", "team_id", "team_pts", "opponent_team_id", "opp_pts"],
        ]
        .drop_duplicates("game_id")
        .sort_values("game_id")
    )
    return [
        (gid, day.date().isoformat(), int(t), int(score), int(o), int(other))
        for gid, day, t, score, o, other in lower.itertuples(index=False, name=None)
    ]


def _live_arenas(games, season, kind):
    schedule = read_csv(
        f"raw/schedule/{season}_{normalize_season_type(kind)}.csv", dtype={"game_id": str}
    )
    schedule = schedule[schedule.source_game_status.eq(3)].copy()
    schedule["game_id"] = schedule.game_id.str.zfill(10)
    venues = {}
    for r in schedule.itertuples(index=False):
        if r.schedule_source != "nba_schedule_league_v2" or r.game_id in venues:
            raise ValueError("Conflicting schedule sources")
        # International games can lack *designated* home and away teams.
        # Scores are still tied to the source schedule's two team IDs.
        scores = sorted(
            ((r.source_home_team_id, r.home_score), (r.source_away_team_id, r.away_score))
        )
        venues[r.game_id] = (r.game_date, scores, BY_SOURCE_NAME.get(str(r.arena).casefold()))
    result = {}
    for gid, day, team, pts, opp, other in games:
        played, scores, arena = venues[gid]
        if played != day or scores != [(team, pts), (opp, other)]:
            raise ValueError("Schedule and finals disagree")
        result[gid] = arena
    return result


def state_columns(fields):
    columns = set()
    if fields & {"max_lead", "max_deficit"}:
        columns.add("leads")
    if fields & (SCORE_STATES.keys() - {"max_lead", "max_deficit"}):
        columns.add("quarters")
    return columns


def _renewed(season, kind):
    try:
        return selected(season, kind)
    except QueryWorkExpired:
        raise
    except (DataSourceError, KeyError, TypeError, ValueError, OSError) as exc:
        raise CoverageGap(f"Cannot verify game evidence for {season} {kind}.") from exc


def break_calendar(*seasons):
    """Only inspect relevant seasons. An enrolled season replaces any older boundary."""
    result = reference()["breaks"].copy()
    for season in seasons:
        index = _renewed(season, REGULAR)
        if index is not None:
            result.pop(season, None)
            if index.boundary:
                result[season] = [d.isoformat() for d in index.boundary]
    return result


def uncovered(seasons, kind, fields):
    """Only explicitly opted-in historical searches may skip unavailable seasons."""
    required = state_columns(fields)
    if not required:
        raise CoverageGap("Choose a lead, deficit or score checkpoint for verified seasons.")
    missing = []
    for season in seasons:
        index = _renewed(season, kind)
        if index:
            if any(index.missing(column) for column in required):
                missing.append(season)
            continue
        section = reference()["games"].get(season, {}).get(kind, {})
        if "days" not in section and not required <= section.get("columns", {}).keys():
            missing.append(season)
    return missing


def score_cutoff(season, kind):
    index = _renewed(season, kind)
    if index:
        return index.through
    days = reference()["games"].get(season, {}).get(kind, {}).get("days")
    return date.fromisoformat(max(days)) if days else None


def _verify_partition(games, block, need, season, kind):
    encoded = block["columns"]
    if block["sha256"] != fingerprint(games, encoded):
        raise ValueError("Game reference does not match this competition")
    for key in need:
        if key not in encoded:
            if key == "cup_stage":
                raise CoverageGap(f"No verified NBA Cup regular-season stages for {season}.")
            label = {
                "leads": "maximum in-game leads",
                "quarters": "quarter-end scores",
                "arena": "physical venues",
            }[key]
            raise CoverageGap(
                f"No complete {label} for {season} {kind}. "
                "For a historical comparison, ask for verified seasons only."
            )


def _lookup(games, season, kind, need):
    """Missing partitions cannot quietly narrow a leaderboard or a qualifying record."""
    source = reference()
    section = source["games"].get(season, {}).get(kind, {})
    result = {}
    if "arena" in need and source["buildings"] != [None, *sorted(BUILDINGS)]:
        raise ValueError("Unrecognized building index")
    if "arena" in need and "days" in section:
        result["arena"] = _live_arenas(games, season, kind)
        need = need - {"arena"}
    if not need:
        return result
    if not section:
        raise CoverageGap(f"No game reference for {season} {kind}.")
    chunks = [(games, section)]
    if "days" in section:
        # In a progressing season a snapshot can end on any completed date.
        by_date = {}
        for game in games:
            by_date.setdefault(game[1], []).append(game)
        last = max(by_date, default="")
        if any(day <= last and day not in by_date for day in section["days"]):
            raise CoverageGap("The current game list is missing a verified date.")
        chunks = []
        if not by_date:
            result.update({k: {} for k in need})
        for day, group in by_date.items():
            if day not in section["days"]:
                if (
                    need == {"cup_stage"}
                    and day > max(section["days"])
                    and section.get("cup_complete")
                ):
                    # All 66 Cup games that count towards the standings are
                    # already final and bound to the earlier verified days.
                    result.setdefault("cup_stage", {}).update((g[0], "non_cup") for g in group)
                    continue
                raise CoverageGap(
                    f"Score-state evidence ends on {max(section['days'])}. Choose an earlier range."
                )
            chunks.append((group, section["days"][day]))
    for group, block in chunks:
        _verify_partition(group, block, need, season, kind)
        for key in need:
            width = {"arena": 1, "leads": 2, "quarters": 3, "cup_stage": 1}[key]
            data = base64.b64decode(block["columns"][key], validate=True)
            if len(data) != len(group) * width:
                raise ValueError("Incomplete reference column")
            values = result.setdefault(key, {})
            for i, game in enumerate(group):
                gid = game[0]
                if key == "arena":
                    if data[i] >= len(source["buildings"]):
                        raise ValueError("Unrecognized arena")
                    values[gid] = source["buildings"][data[i]]
                elif key == "cup_stage":
                    if data[i] >= len(CUP_STAGES):
                        raise ValueError("Unrecognized Cup stage")
                    values[gid] = CUP_STAGES[data[i]]
                else:
                    part = data[width * i : width * (i + 1)]
                    values[gid] = tuple(m - 128 for m in part) if key == "quarters" else part
    return result


def _from_index(index, games, need, eligible, notes):
    if len(games) != len(index.games) or any(
        gid not in index.games or index.games[gid].final.key(gid) != game
        for game in games
        for gid in (game[0],)
    ):
        raise CoverageGap("Game evidence and the selected competition disagree.")
    result = {}
    labels = {
        "leads": "maximum leads",
        "quarters": "quarter-end scores",
        "cup_stage": "NBA Cup stages",
        "arena": "physical venues",
    }
    for field in sorted(need):
        missing = index.missing(field)
        gaps = eligible.intersection(missing)
        # Arena predicates already propagate unknown venues as provisional or missing.
        if gaps and field != "arena":
            first = min(index.games[gid].final.day for gid in gaps)
            raise CoverageGap(
                f"Missing verified {labels[field]} for {len(gaps)} of {len(eligible)} candidate "
                f"games in {index.season} {index.season_type}, starting {first}. "
                "Choose a narrower sample."
            )
        if missing:
            total = len(games)
            notes.append(
                f"Verified {labels[field]} for {total - len(missing)} of {total} finals "
                f"in {index.season} {index.season_type}."
            )
        if field in {"arena", "cup_stage"}:
            result[field] = {gid: getattr(g, field) for gid, g in index.games.items()}
        else:
            result[field] = {
                gid: values
                for gid, g in index.games.items()
                if index.summary_tree and (values := getattr(g.observation, field)) is not None
            }
    notes.append(f"Research evidence matched to {index.season} finals through {index.through}.")
    return result


def _states(rows, evidence, requested, notes):
    lower = rows.team_id.lt(rows.opponent_team_id)
    if "leads" in evidence:
        data = evidence["leads"]
        a = rows.game_id.map({k: x[0] for k, x in data.items()})
        b = rows.game_id.map({k: x[1] for k, x in data.items()})
        own, other = a.where(lower, b), b.where(lower, a)
        rows["max_lead"] = rows["opp_max_deficit"] = own
        rows["max_deficit"] = rows["opp_max_lead"] = other
        notes.append(
            "Maximum in-game leads use reported game highs, including overtime. "
            "A team's largest deficit is its opponent's largest lead."
        )
    if "quarters" in evidence:
        for i, point in enumerate(CHECKPOINTS):
            if not {f"{point}_deficit", f"{point}_lead", f"{point}_margin"} & requested:
                continue
            margins = rows.game_id.map({k: x[i] for k, x in evidence["quarters"].items()})
            margins = margins.where(lower, -margins)
            if f"{point}_margin" in requested:
                rows[f"{point}_margin"] = margins
                rows[f"opp_{point}_margin"] = -margins
            rows[f"{point}_lead"] = rows[f"opp_{point}_deficit"] = margins.clip(lower=0)
            rows[f"{point}_deficit"] = rows[f"opp_{point}_lead"] = (-margins).clip(lower=0)
        notes.append(
            "Quarter-end leads and deficits use the cumulative score at the specified break. "
            "Game results use the final score including overtime."
        )
    notes.append("Score states use matched hoopR game summaries and NBA scoring records.")


def attach_research(rows, season, kind, fields, notes, *, through=None, eligible=None):
    if "calendar_month" in fields:
        rows["calendar_month"] = rows.game_date.dt.month.map(dict(enumerate(MONTHS, 1)))
    if "calendar_day" in fields:
        rows["calendar_day"] = (100 * rows.game_date.dt.month + rows.game_date.dt.day).map(
            CALENDAR_DAYS
        )
    if fields & {"calendar_month", "calendar_day"}:
        notes.append("Recurring calendar months and days use each game's official date.")
    if "weekday" in fields or "day_type" in fields:
        day = rows.game_date.dt.dayofweek
        rows["weekday"] = day.map(dict(enumerate(DAYS)))
        rows["day_type"] = np.where(day >= 5, "weekend", "weekday")
        notes.append("Weekdays use the official game date. Saturday and Sunday are weekends.")
    if fields & ({"all_star", "cup_stage", "arena"} | SCORE_STATES.keys()):
        notes.append(REFERENCE_CREDIT)
    if "all_star" in fields:
        if kind != "Regular Season":
            raise CoverageGap("All-Star break splits require regular-season games.")
        if season in CANCELLED_BREAKS:
            raise CoverageGap("The 1998–99 All-Star Game was cancelled. There is no break split.")
        boundary = break_calendar(season).get(season)
        if not boundary:
            raise CoverageGap(f"No verified, completed NBA All-Star break for {season}.")
        last, event, first = (date.fromisoformat(x) for x in boundary)
        days = rows.game_date
        if not last < event < first or (
            days[days.lt(pd.Timestamp(event))].max() != pd.Timestamp(last)
            or days[days.ge(pd.Timestamp(event))].min() != pd.Timestamp(first)
        ):
            raise CoverageGap(f"The {season} regular season does not match the All-Star schedule.")
        rows["all_star"] = np.where(days.lt(pd.Timestamp(event)), "before", "after")
        notes.append(
            f"{season} All-Star break · last game date {last}, event {event}, play resumed {first}."
        )
    need = state_columns(fields)
    if "cup_stage" in fields and kind != "Regular Season":
        raise CoverageGap("NBA Cup stages require regular-season games.")
    need.update(fields & {"arena", "cup_stage"})
    if not need:
        return
    games = _games(rows)
    index = _renewed(season, kind)
    if index is not None:
        candidates = {g[0] for g in games if not through or g[1] <= through.isoformat()}
        if eligible is not None:
            candidates.intersection_update(eligible)
        evidence = _from_index(index, games, need, candidates, notes)
    else:
        if through and "days" in reference()["games"].get(season, {}).get(kind, {}):
            games = [g for g in games if g[1] <= through.isoformat()]
        evidence = _lookup(games, season, kind, need)
    if "cup_stage" in evidence:
        rows["cup_stage"] = rows.game_id.map(evidence["cup_stage"]).astype("string")
        notes.append(
            "NBA Cup coverage includes group play, quarterfinals and semifinals. "
            "The championship is outside the regular-season records."
        )
    if "arena" in evidence:
        rows["arena"] = rows.game_id.map(evidence["arena"]).astype("string")
        notes.append(
            "Physical arenas use game-specific schedules. A building includes all its names. "
            "Home and away remain separate designations."
        )
    if fields & SCORE_STATES.keys():
        _states(rows, evidence, fields, notes)
