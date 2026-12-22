"""Derive Advanced values and refine clocks from complete retained source vectors."""

from __future__ import annotations

import copy
import hashlib
import json
import math
from fractions import Fraction

from tools.period_event_evidence import clock_facts, period_facts, require


def refine_period_clocks(raws, *, event_raw, whole_raw, start, end):
    """Refine an entire clock vector from exact PBP, not selected residual cells."""
    whole = json.loads(whole_raw)["boxScoreTraditional"]
    period_report = period_facts(
        event_raw,
        game_id=whole["gameId"],
        final_teams={
            whole[s]["teamId"]: whole[s]["statistics"]["points"] for s in ["homeTeam", "awayTeam"]
        },
    )
    clocks = clock_facts(event_raw, whole_raw, period_report=period_report)
    gid = period_report["game_id"]
    require(
        period_report["complete_timeline"] and start <= end <= 4,
        "Validated regulation clock evidence required",
    )
    roots = {
        "boxscoretraditionalv3": "boxScoreTraditional",
        "boxscoreadvancedv3": "boxScoreAdvanced",
    }
    docs = {k: json.loads(v) for k, v in raws.items()}
    copies = copy.deepcopy(docs)
    ledger = []
    from tools.season_rollover_core_bridge import _literal_clock_seconds

    for endpoint, key in roots.items():
        box = copies[endpoint][key]
        require(box["gameId"] == gid, "Clock target identity differs")
        for side in ["homeTeam", "awayTeam"]:
            team = box[side]
            tid = team["teamId"]
            times = {}
            for q in range(start, end + 1):
                for pid, seconds in clocks[q][tid].items():
                    times[pid] = times.get(pid, Fraction(0)) + seconds
            positive = {
                p["personId"]
                for p in team["players"]
                if _literal_clock_seconds(p["statistics"]["minutes"]) > 0
            }
            require(
                positive == {p for p, v in times.items() if v > 0},
                "PBP/direct positive clock identity sets differ",
            )
            for person in team["players"]:
                pid = person["personId"]
                seconds = times.get(pid, Fraction(0))
                before = person["statistics"]["minutes"]
                require(
                    abs(seconds - _literal_clock_seconds(before)) <= 1,
                    "Clock refinement exceeds source display precision",
                )
                centiseconds = seconds * 100
                require(centiseconds.denominator == 1, "Unsupported event clock precision")
                minutes, remainder = divmod(int(centiseconds), 6000)
                after = f"{minutes}:{remainder // 100:02d}.{remainder % 100:02d}"
                person["statistics"]["minutes"] = after
                ledger.append(
                    dict(
                        endpoint=endpoint,
                        team_id=tid,
                        player_id=pid,
                        original_literal=before,
                        derived_literal=after,
                        seconds=str(seconds),
                        event_sha256=period_report["source_sha256"],
                        role_identity_sha256=hashlib.sha256(whole_raw).hexdigest(),
                        original_sha256=hashlib.sha256(raws[endpoint]).hexdigest(),
                    )
                )
    for endpoint, key in roots.items():
        restored = copy.deepcopy(copies[endpoint])
        for row in ledger:
            if row["endpoint"] != endpoint:
                continue
            for side in ["homeTeam", "awayTeam"]:
                if restored[key][side]["teamId"] == row["team_id"]:
                    for p in restored[key][side]["players"]:
                        if p["personId"] == row["player_id"]:
                            p["statistics"]["minutes"] = row["original_literal"]
        require(restored == docs[endpoint], "Non-clock target cells changed")
    return {k: json.dumps(v, separators=(",", ":")).encode() for k, v in copies.items()}, ledger


def project_season_basis(core, reported):
    """Explicit derived fields; preserve every literal reported value beside them."""
    frame = reported.copy(deep=True)
    require(not core.duplicated(["game_id", "player_id"]).any(), "Duplicate core player-game grain")
    for column in ["pts", "fga", "fta"]:
        require(
            core[column].map(lambda v: math.isfinite(v) and v >= 0 and float(v).is_integer()).all(),
            "Invalid whole-game count input",
        )
    require(
        core.minutes.map(lambda v: math.isfinite(float(v)) and float(v) > 0).all(),
        "Invalid positive game-minute input",
    )
    require(not frame.player_id.duplicated().any(), "Duplicate Advanced identity")
    totals = core.groupby("player_id")[["pts", "fga", "fta"]].sum()
    counts = core.groupby("player_id").size()
    require(set(frame.player_id) == set(totals.index), "Advanced/core population differs")
    require(frame.set_index("player_id").games_played.eq(counts).all(), "Advanced/core GP differs")
    frame["reported_ts_pct"] = frame.ts_pct
    frame["reported_minutes_per_game"] = frame.minutes_per_game
    ledger = []
    for index, row in frame.iterrows():
        pid = row.player_id
        t = totals.loc[pid]
        denom = 2 * (Fraction(str(t.fga)) + Fraction(11, 25) * Fraction(str(t.fta)))
        ts = Fraction(str(t.pts)) / denom if denom else Fraction(0)
        rows = core.loc[core.player_id.eq(pid), "minutes"]
        mean = sum((Fraction(str(v)) for v in rows), Fraction(0)) / len(rows)
        frame.loc[index, "ts_pct"] = float(ts)
        frame.loc[index, "minutes_per_game"] = float(mean)
        ledger.append(
            dict(
                player_id=int(pid),
                games=len(rows),
                pts=int(t.pts),
                fga=int(t.fga),
                fta=int(t.fta),
                reported_ts=float(row.ts_pct),
                derived_ts=str(ts),
                reported_minutes=float(row.minutes_per_game),
                derived_minutes=str(mean),
            )
        )
    frame["ts_pct_basis"] = "same_scope_game_count_ratio"
    frame["minutes_per_game_basis"] = "same_scope_game_minute_mean"
    return frame, ledger
