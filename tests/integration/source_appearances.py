"""Independent appearance ledger for real-data assertions. Read only the original records."""

import json
import re
from collections import defaultdict
from decimal import Decimal

import pandas as pd

KEY = ["game_id", "team_id", "player_id"]


def _substitutions(folder):
    def tick(action):
        minutes, seconds = re.fullmatch(r"PT(\d+)M([\d.]+)S", action["clock"]).groups()
        period = action["period"]
        elapsed = min(period, 4) * 720 + max(0, period - 4) * 300
        return (elapsed - int(minutes) * 60 - Decimal(seconds)) * 10

    for path in folder.glob("*-gamerotation.json"):
        game = path.name.split("-")[0]
        shifts = json.loads(path.read_text())
        play = json.loads((folder / f"{game}-playbyplayv3.json").read_text())["game"]
        assert shifts["parameters"]["GameID"] == play["gameId"] == game
        for side in shifts["resultSets"]:
            for entry in side["rowSet"]:
                shift = dict(zip(side["headers"], entry, strict=True))
                start, end = shift["IN_TIME_REAL"], shift["OUT_TIME_REAL"]
                if not 0 <= end - start < 10:
                    continue
                team, pid = shift["TEAM_ID"], shift["PERSON_ID"]
                assert shift["GAME_ID"] == game
                # An entry and exit in the same tick need independent witnesses.
                on = False
                for event in play["actions"]:
                    if event["teamId"] != team:
                        continue
                    sub = event["actionType"] == "Substitution"
                    if sub and event["description"].startswith(
                        "SUB: " + shift["PLAYER_LAST"] + " FOR "
                    ):
                        on = tick(event) == start
                    elif on and event["personId"] == pid:
                        when = tick(event)
                        if (sub and when == end) or (
                            not sub and start < end and start <= when <= end
                        ):
                            yield int(game), team, pid
                            break


def appearances(root, season, boxes):
    """Separate appearances, explicit DNPs and unresolved zero-minute boxes."""
    raw = root / "raw"
    stem = f"{season}_regular_season"
    candidates = set(boxes[boxes.minutes.eq(0)].set_index(KEY).index)
    played, absent = set(), set()
    reports = raw / "player_game_availability" / f"{stem}.csv"
    if reports.is_file():
        for r in pd.read_csv(reports).itertuples():
            key = r.game_id, r.team_id, r.player_id
            if key not in candidates:
                continue
            assert r.source.startswith(("nba_official_finalbox:", "nba_stats_structured_archive:"))
            if r.participation_state == "did_not_play":
                assert pd.isna(r.source_minutes) or r.source_minutes == 0
                absent.add(key)
            if r.participation_state == "played" and 0 < r.source_minutes < 1:
                seconds = r.source_minutes * 60
                if seconds < 1 - 1e-8:
                    assert r.source.startswith("nba_official_finalbox:")
                    assert r.source_comment == "PLAYED - NBA GameRotation precise clock"
                    assert abs(10 * seconds - round(10 * seconds)) < 1e-8
                else:
                    assert abs(seconds - round(seconds)) < 1e-8
                played.add(key)

    periods = raw / "player_game_period_stats" / f"{stem}.csv"
    if periods.is_file():
        clocks = defaultdict(dict)
        fields = [*KEY, "minutes", "period_family", "period_value"]
        for r in pd.read_csv(periods, usecols=fields).itertuples():
            key = r.game_id, r.team_id, r.player_id
            if key in candidates:
                period = r.period_family, r.period_value.lower()
                assert period not in clocks[key]
                clocks[key][period] = round(60 * r.minutes)
        for key, times in clocks.items():
            # Quarter and half clocks overlap. Never add them together.
            quarters = [times.get(("quarter", str(i))) for i in range(1, 5)]
            if None in quarters:
                continue
            if (
                sum(quarters[:2]) == times.get(("half", "first"))
                and sum(quarters[2:]) == times.get(("half", "second"))
                and 0 < sum(quarters) + times.get(("overtime", "ot"), 0) < 60
            ):
                played.add(key)
    played.update(_substitutions(raw / "rotation_evidence" / stem))
    assert not played & absent
    confirmed = boxes.minutes.gt(0) | boxes.set_index(KEY).index.isin(played)
    return boxes[confirmed], candidates - played - absent
