"""Compare staged natural-query answers with aggregates of the qualified source rows."""

from __future__ import annotations

import os
from datetime import timedelta
from math import isclose

import pandas as pd

from nbatools.api_handlers import natural_query_payload
from nbatools.commands._seasons import request_calendar
from nbatools.data_source import reset_data_source_cache
from tools.readiness_refresh import SEASON

LAKERS = 1610612747
LUKA = 1629029


def check_answers(work, stage, generation, day, teams, players):
    runtime = work / "runtime"
    versions = runtime / "data/generations"
    versions.mkdir(parents=True)
    (versions / generation).symlink_to(stage, target_is_directory=True)
    os.environ.update(
        DATA_SOURCE="local",
        NBATOOLS_DATA_ROOT=str(runtime),
        NBATOOLS_DATA_GENERATION=generation,
    )
    reset_data_source_cache()
    results = {}

    def answer(query, section, expected, *, ids=None):
        payload = natural_query_payload(query)
        result = payload["result"]
        rows = result.get("sections", {}).get(section, [])
        if not payload["ok"] or result.get("metadata", {}).get("season") != SEASON or not rows:
            raise ValueError(
                f"Candidate query did not answer {query!r}: {payload['result_reason']}"
            )
        actual = {key: rows[0].get(key) for key in expected}
        for key, value in expected.items():
            got = actual[key]
            if isinstance(value, float):
                same = got is not None and isclose(got, value, abs_tol=0.000501)
            else:
                same = got == value
            if not same:
                raise ValueError(f"Candidate {query!r} {key}: expected {value!r}, got {got!r}")
        if ids is not None:
            observed = {str(x["game_id"]).zfill(10) for x in result["sections"]["game_log"]}
            if observed != ids:
                raise ValueError(f"Candidate participation game IDs differ for {query!r}")
        results[query] = actual
        return rows[0]

    def record(query, rows, team_name, *, split=False):
        answer(
            query,
            "summary",
            {
                "team_name": team_name,
                "season_type": "Regular Season",
                "games": len(rows),
                "wins": int(rows.WL.eq("W").sum()),
                "losses": int(rows.WL.eq("L").sum()),
            },
            ids=set(rows.GAME_ID) if split else None,
        )

    lakers = teams.loc[teams.TEAM_ID.eq(LAKERS)]
    # The source has per-player game rows and native playing time. A scoreless
    # appearance is included, while a zero-minute placeholder is excluded.
    played = players.loc[players.MIN.gt(0)]
    luka = played.loc[played.PLAYER_ID.eq(LUKA)]
    alongside = lakers.GAME_ID.isin(luka.loc[luka.TEAM_ID.eq(LAKERS), "GAME_ID"])
    with request_calendar(day):
        record("Lakers record this season", lakers, "Los Angeles Lakers")
        record(
            "Celtics record this season", teams.loc[teams.TEAM_ID.eq(1610612738)], "Boston Celtics"
        )
        record(
            "Lakers record with Luka Doncic this season",
            lakers.loc[alongside],
            "Los Angeles Lakers",
            split=True,
        )
        record(
            "Lakers record without Luka Doncic this season",
            lakers.loc[~alongside],
            "Los Angeles Lakers",
            split=True,
        )
        answer(
            "Lakers points per game this season",
            "summary",
            {
                "team_name": "Los Angeles Lakers",
                "games": len(lakers),
                "pts_avg": float(lakers.PTS.mean()),
            },
        )
        for query, person, name, field in (
            ("Wemby blocks per game this season", 1641705, "Victor Wembanyama", "BLK"),
            ("Jokic rebounds per game this season", 203999, "Nikola Jokić", "REB"),
            ("Luka points per game this season", LUKA, "Luka Dončić", "PTS"),
        ):
            source = played.loc[played.PLAYER_ID.eq(person), field]
            answer(
                query,
                "summary",
                {
                    "player_name": name,
                    "games": len(source),
                    f"{field.lower()}_avg": float(source.mean()),
                    f"{field.lower()}_sum": int(source.sum()),
                },
            )
        leaders = played.groupby("PLAYER_ID").PTS.sum()
        leader = answer(
            "Most total points this season",
            "leaderboard",
            {
                "pts_total": int(leaders.max()),
                "season_type": "Regular Season",
            },
        )
        if leader["player_id"] not in leaders.index[leaders.eq(leaders.max())]:
            raise ValueError("Candidate season scoring leader has the wrong player")
        results["Most total points this season"]["player_id"] = leader["player_id"]

        query = "Who scored the most points last night"
        yesterday = str(day - timedelta(days=1))
        dates = pd.to_datetime(played.GAME_DATE, format="ISO8601", errors="raise")
        night = played.loc[dates.dt.strftime("%Y-%m-%d").eq(yesterday)]
        if night.empty:
            payload = natural_query_payload(query)
            if payload["ok"] or payload["result_reason"] not in {"no_data", "no_match", "no_games"}:
                raise ValueError("Candidate returned an unexpected answer on a day off")
            results[query] = {"no_games": True, "game_date": yesterday}
        else:
            best = night.loc[night.PTS.eq(night.PTS.max())]
            leader = answer(
                query,
                "leaderboard",
                {
                    "pts": int(night.PTS.max()),
                    "season_type": "Regular Season",
                },
            )
            game = str(leader["game_id"]).zfill(10)
            if not (best.GAME_ID.eq(game) & best.PLAYER_ID.eq(leader["player_id"])).any():
                raise ValueError("Candidate last-night leader has the wrong game or player")
            results[query].update(
                player_name=leader["player_name"], game_id=game, game_date=yesterday
            )
    return results
