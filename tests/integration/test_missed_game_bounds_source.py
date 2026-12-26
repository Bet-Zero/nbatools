"""Independently bracket traded-player absences on the actual team schedules."""

import csv
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date
from fractions import Fraction

import pytest

from nbatools.data.seasons import request_calendar
from nbatools.http.search import run_search

pytestmark = pytest.mark.needs_data
PLAYER = "1629029"


def _rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def _source(root, season, venue):
    appearances = []
    games = set()
    clubs = set()
    suffix = f"{season}_regular_season.csv"

    def included(row):
        return not venue or row["is_" + venue] == "1"

    # Include appearances on both sides of the competition boundary.
    for where in [root, root / "qualified_slices/2026-27_regular_season"]:
        for path in (where / "raw/player_game_stats").glob("202*.csv"):
            if path.name[:4] < "2023":
                continue
            for row in _rows(path):
                if row["player_id"] != PLAYER:
                    continue
                assert float(row["minutes"]) > 0
                appearances.append((row["game_date"], row["team_id"]))
                if path.name == suffix:
                    clubs.add(row["team_id"])
                    if included(row):
                        games.add(row["game_id"])

    confirmed = 0
    unknown = defaultdict(Counter)
    for row in _rows(root / "raw/team_game_stats" / suffix):
        day, club = row["game_date"], row["team_id"]
        if club not in clubs or not included(row) or row["game_id"] in games:
            continue
        before = max((x for x in appearances if x[0] <= day), default=None)
        after = min((x for x in appearances if x[0] >= day), default=None)
        if not before or not after or before[1] != after[1]:
            unknown[day][club] += 1
        elif before[1] == club:
            confirmed += 1
    # Enumerate count totals, allowing any roster team (or none) on an open date.
    outcomes = {confirmed}
    for counts in unknown.values():
        outcomes = {n + k for n in outcomes for k in (0, *counts.values())}
    return len(games), outcomes, sum(sum(sides.values()) for sides in unknown.values())


@pytest.mark.parametrize(
    ("season", "venue", "expected"),
    [
        ("2024-25", None, (50, 12, 44, 43)),
        ("2024-25", "away", (22, 8, 29, 22)),
        ("2024-25", "home", (28, 4, 22, 21)),
        ("2025-26", None, (64, 18, 18, 0)),
    ],
)
def test_missed_game_rate_and_roster_bounds(restored_data, season, venue, expected):
    played, possible, unresolved = _source(restored_data, season, venue)
    low, high = min(possible), max(possible)
    assert (played, low, high, unresolved) == expected
    with request_calendar(date(2026, 12, 25)):
        status, body = run_search("/query", {"query": f"How often does Luka miss games {season}"})
        assert status == 200
        if venue:
            # A venue edit always changes both underlying game samples.
            request = deepcopy(body["result"]["request"])
            for stage in request["stages"]:
                if stage["kind"] == "games":
                    stage["steps"].append({"venue": venue})
            status, body = run_search("/structured-query", {"request": request})
            assert status == 200
    result = body["result"]
    (row,) = result["rows"]
    values = row["values"]
    assert values["played.games"] == played
    assert result["stages"][0]["excluded"]["unresolved"] == unresolved
    rates = {Fraction(m, played + m) for m in possible}
    if low == high:
        assert result["complete"]
        assert values["missed.games"] == low
        assert values["eligible"] == played + low
        assert values["miss_rate"] == float(min(rates))
        assert not row["evidence"]["value_ranges"]
    else:
        assert not result["complete"]
        assert all(values[k] is None for k in ("missed.games", "eligible", "miss_rate"))
        assert row["evidence"]["value_ranges"] == {
            "missed.games": [low, high],
            "eligible": [played + low, played + high],
            "miss_rate": [float(min(rates)), float(max(rates))],
        }
