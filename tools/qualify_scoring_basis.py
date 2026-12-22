"""Qualify event shooting counts separately from unavailable clock/rate facts."""

from __future__ import annotations

import json
from collections import defaultdict

SHOOTING = {
    "fieldGoalsMade": "fgm",
    "fieldGoalsAttempted": "fga",
    "threePointersMade": "fg3m",
    "threePointersAttempted": "fg3a",
    "freeThrowsMade": "ftm",
    "freeThrowsAttempted": "fta",
    "points": "pts",
}


def shooting_counts(raw, *, start, end):
    """Every literal made/missed shot and FT; no estimated FT coefficient for counts."""
    totals = defaultdict(lambda: dict.fromkeys(SHOOTING.values(), 0))
    evidence = []
    for row in json.loads(raw)["game"]["actions"]:
        if not start <= row["period"] <= end:
            continue
        if row["actionType"] not in {"Made Shot", "Missed Shot", "Free Throw"}:
            continue
        tid, pid = row["teamId"], row["personId"]
        if tid <= 0 or pid <= 0:
            raise ValueError("Shooting event identity absent")
        values = dict.fromkeys(SHOOTING.values(), 0)
        if row["actionType"] in {"Made Shot", "Missed Shot"}:
            if row["shotValue"] not in [2, 3]:
                raise ValueError("Invalid literal shot value")
            made = int(row["actionType"] == "Made Shot")
            values.update(
                fga=1,
                fgm=made,
                fg3a=int(row["shotValue"] == 3),
                fg3m=made * int(row["shotValue"] == 3),
                pts=made * row["shotValue"],
            )
        else:
            made = int(not row["description"].startswith("MISS "))
            values.update(fta=1, ftm=made, pts=made)
        for key in [(tid, pid), (tid, 0)]:
            for name, value in values.items():
                totals[key][name] += value
        evidence.append(
            dict(
                action_id=row["actionId"],
                period=row["period"],
                clock=row["clock"],
                team_id=tid,
                player_id=pid,
                kind=row["actionType"],
                description=row["description"],
                counts=values,
            )
        )
    return dict(totals), evidence
