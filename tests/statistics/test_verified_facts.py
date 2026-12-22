"""Source checks independent of application code. Provenance is in docs/statistics.md."""

import csv
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path

import pytest

VERIFIED = Path(__file__).parents[1] / "fixtures" / "verified"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def test_jokic_scope_and_sample_order():
    games = list(read(VERIFIED / "jokic_2023-24.csv"))
    order = [(r["game_date"], r["game_id"]) for r in games]
    assert len(games) == 79 and order == sorted(set(order))
    assert sum(int(r["pts"]) for r in games) == 2085
    assert sum(int(r["fg3m"]) for r in games) == 83
    assert sum(int(r["fg3a"]) for r in games) == 231
    over_30 = [r for r in games if int(r["pts"]) > 30]
    assert len(over_30) == 26
    assert sum(int(r["is_home"]) for r in over_30) == 11
    within = [r for r in games[-10:] if int(r["pts"]) >= 30]
    qualifying = [r for r in games if int(r["pts"]) >= 30][-10:]
    assert [r["game_id"] for r in within] == [
        "0022301071",
        "0022301099",
        "0022301114",
        "0022301164",
    ]
    assert sum(int(r["pts"]) for r in within) == 151
    assert sum(int(r["pts"]) for r in qualifying) == 349


def test_two_lakers_celtics_meetings():
    rows = list(read(VERIFIED / "lakers_celtics_2023-24.csv"))
    meetings = {r["game_id"] for r in rows}
    assert meetings == {"0022300403", "0022300684"}
    for game, state, outcome, reaves_points in [
        ("0022300403", "played", "L", "11"),
        ("0022300684", "did_not_play", "W", "32"),
    ]:
        group = [r for r in rows if r["game_id"] == game]
        assert {
            r["player_id"]: r["participation_state"] for r in group if r["participation_state"]
        } == {"2544": state, "203076": state}
        assert [r["pts"] for r in group if r["player_id"] == "1630559"] == [reaves_points]
        assert [r["wl"] for r in group if r["wl"]] == [outcome]


@pytest.fixture(scope="module")
def raw(restored_data):
    return restored_data / "raw"


@pytest.mark.needs_data
def test_milestones_and_sample_match_raw_files(raw):
    rows = list(read(VERIFIED / "milestones.csv"))
    assert len(rows) == 6
    for season, milestones in groupby(rows, key=lambda r: r["season"]):
        by_game = {r["game_id"]: r for r in milestones}
        path = raw / "player_game_stats" / f"{season}_regular_season.csv"
        for row in read(path):
            expected = by_game.get(row["game_id"])
            if expected and row["player_id"] == expected["player_id"]:
                assert {k: row[k] for k in expected} == by_game.pop(row["game_id"])
        assert not by_game

    sample = list(read(VERIFIED / "jokic_2023-24.csv"))
    source = read(raw / "player_game_stats/2023-24_regular_season.csv")
    jokic = [{k: r[k] for k in sample[0]} for r in source if r["player_id"] == "203999"]
    assert sorted(jokic, key=lambda r: (r["game_date"], r["game_id"])) == sample


@pytest.mark.needs_data
def test_lakers_celtics_meetings_match_source(raw):
    rows = list(read(VERIFIED / "lakers_celtics_2023-24.csv"))
    for dataset in {r["dataset"] for r in rows}:
        path = raw / dataset / "2023-24_regular_season.csv"
        expected = {
            (r["game_id"], r["team_id"], r["player_id"]): r for r in rows if r["dataset"] == dataset
        }
        for row in read(path):
            key = row["game_id"].zfill(10), row["team_id"], row.get("player_id", "")
            if key in expected:
                record = expected.pop(key)
                # Game logs cite their original CSV. Reports cite individual source bytes.
                for field in ("pts", "reb", "ast", "wl", "participation_state", "player_name"):
                    if record[field]:
                        assert row[field] == record[field]
                if dataset == "player_game_availability":
                    assert row["source_sha256"] == record["source_sha256"]
        assert not expected


@pytest.mark.needs_data
def test_league_scoring_and_opponent_ownership(raw):
    points = defaultdict(list)
    for r in read(raw / "player_game_stats/2023-24_regular_season.csv"):
        points[r["player_id"]].append(int(r["pts"]))
    leaders = sorted(
        ((sum(scores), player) for player, scores in points.items() if len(scores) >= 40),
        reverse=True,
    )
    assert leaders[:5] == [
        (2370, "1629029"),
        (2254, "1628983"),
        (2222, "203507"),
        (2212, "1628973"),
        (2085, "203999"),
    ]
    teams = list(read(raw / "team_game_stats/2023-24_regular_season.csv"))
    scores = {(r["game_id"], r["team_id"]): int(r["pts"]) for r in teams}
    home = [
        r
        for r in teams
        if r["team_abbr"] == "LAL"
        and r["is_home"] == "1"
        and int(r["pts"]) >= 110
        and scores[r["game_id"], r["opponent_team_id"]] < 110
    ]
    assert Counter(r["wl"] for r in home) == {"W": 8}
    assert sum(int(r["pts"]) for r in home) == 998


@pytest.mark.needs_data
def test_streak_and_playoff_game_counts(raw):
    games = read(raw / "team_game_stats/2012-13_regular_season.csv")
    heat = sorted((r for r in games if r["team_abbr"] == "MIA"), key=lambda r: r["game_date"])
    runs = [list(g) for wl, g in groupby(heat, key=lambda r: r["wl"]) if wl == "W"]
    longest = max(runs, key=len)
    assert (len(longest), longest[0]["game_date"], longest[-1]["game_date"]) == (
        27,
        "2013-02-03",
        "2013-03-25",
    )
    postseason = read(raw / "team_game_stats/2015-16_playoffs.csv")
    assert Counter(r["wl"] for r in postseason if r["team_abbr"] == "GSW") == {"W": 15, "L": 9}


@pytest.mark.needs_data
def test_triple_doubles_and_short_appearances(raw):
    teams = list(read(raw / "team_game_stats/2025-26_regular_season.csv"))
    records = {(r["game_id"], r["team_abbr"]): r["wl"] for r in teams}
    seconds = {
        r["game_id"].zfill(10): round(60 * float(r["source_minutes"]))
        for r in read(raw / "player_game_availability/2025-26_regular_season.csv")
        if r["player_id"] == "1628467"
        and r["team_abbr"] == "LAL"
        and r["participation_state"] == "played"
        and r["source_minutes"]
    }
    totals = Counter()
    kleber = set()
    short = {}
    nuggets = Counter()
    for r in read(raw / "player_game_stats/2025-26_regular_season.csv"):
        game = r["game_id"]
        if r["player_id"] == "203999":
            if sum(int(r[k]) >= 10 for k in ("pts", "reb", "ast", "stl", "blk")) >= 3:
                nuggets[records[game, "DEN"]] += 1
        if r["team_abbr"] == "LAL":
            totals[game] += int(r["pts"])
            if r["player_id"] == "1628467":
                if float(r["minutes"]) == 0:
                    short[game] = seconds[game]
                kleber.add(game)
    assert nuggets == {"W": 24, "L": 10}
    assert short == {"0022500855": 1, "0022501038": 9}
    games = [r for r in teams if r["team_abbr"] == "LAL"]
    assert all(totals[r["game_id"]] == int(r["pts"]) for r in games)
    assert Counter(r["wl"] for r in games if r["game_id"] in kleber) == {"W": 20, "L": 23}
    assert Counter(r["wl"] for r in games if r["game_id"] not in kleber) == {"W": 33, "L": 6}
