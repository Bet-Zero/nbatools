"""Check English → HTTP answers against independent counts from the published source rows."""

import csv
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction

import pandas as pd
import pytest

from nbatools.data.seasons import request_calendar
from nbatools.http.search import run_search
from tests.integration.source_appearances import appearances

pytestmark = pytest.mark.needs_data
REGULAR = "2025-26_regular_season.csv"
CATEGORIES = ("pts", "reb", "ast", "stl", "blk")


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def result(query):
    with request_calendar(date(2026, 12, 25)):
        status, response = run_search("/query", {"query": query, "page_size": 50})
    assert status == 200, response.get("detail")
    return response["result"]


@pytest.fixture(scope="module")
def games(restored_data):
    return list(read(restored_data / "raw/team_game_stats" / REGULAR))


@pytest.fixture(scope="module")
def players(restored_data):
    appearances = defaultdict(list)
    for row in read(restored_data / "raw/player_game_stats" / REGULAR):
        appearances[int(row["player_id"])].append(row)
    return appearances


def test_category_means_and_achievement_counts(players):
    events = Counter()
    qualifying = {}
    for pid, rows in players.items():
        # Even counting every zero-minute row or excluding every such row
        # leaves the same qualifying players in this season.
        positive = [r for r in rows if float(r["minutes"]) > 0]
        lower = sum(sum(int(r[k]) for r in positive) >= 10 * len(rows) for k in CATEGORIES)
        upper = sum(sum(int(r[k]) for r in rows) >= 10 * len(positive) for k in CATEGORIES)
        assert (lower >= 2) == (bool(positive) and upper >= 2)
        if lower >= 2:
            qualifying[pid] = lower
        for r in rows:
            if sum(int(r[k]) >= 10 for k in CATEGORIES) >= 3:
                assert float(r["minutes"]) > 0
                events[pid] += 1

    milestone = result("who averaged a double double in 2025-26")
    assert not milestone["has_more"]
    assert {r["keys"]["player"]: r["values"]["categories"] for r in milestone["rows"]} == qualifying
    (count,) = result("How many players averaged a double-double in 2025-26?")["rows"]
    assert count["values"]["players"] == len(qualifying)

    leader = result("Who recorded the most triple doubles in 2025-26?")["rows"][0]
    assert leader["value"] == events[leader["player_id"]] == max(events.values())
    (people,) = result("How many players had a triple double in 2025-26?")["rows"]
    assert people["value"] == len(events)
    (rate,) = result("How often did Jokic record a triple-double in 2025-26?")["rows"]
    assert rate["value"] == events[203999] / len(players[203999])


@pytest.mark.parametrize("season", ["2025-26", "2002-03"])
def test_triple_doubles_follow_the_appearance_evidence(restored_data, season):
    boxes = pd.read_csv(restored_data / f"raw/player_game_stats/{season}_regular_season.csv")
    played, unresolved = appearances(restored_data, season, boxes)
    assert boxes.minutes.eq(0).any()
    expected = played[list(CATEGORIES)].ge(10).sum(axis=1).ge(3).sum()
    total = result(f"How many triple doubles in {season}")
    (row,) = total["rows"]
    assert row["group"] == {} and row["value"] == expected > 0
    assert row["sample"]["performances"] == total["matched"]["performances"] == len(played)
    assert total["excluded"] == len(unresolved)
    assert total["complete"] is (not unresolved)
    assert any("unresolved" in note for note in total["notes"]) == bool(unresolved)


def test_actual_meeting_dates(games):
    for query, team, opponent in [
        ("When did the Lakers play the Celtics", "LAL", "BOS"),
        ("On what dates did Boston face the Lakers", "BOS", "LAL"),
        ("When did the Knicks and Bulls play", "NYK", "CHI"),
    ]:
        expected = {
            r["game_id"]: (r["game_date"], int(r["pts"]), r["wl"])
            for r in games
            if r["team_abbr"] == team and r["opponent_team_abbr"] == opponent
        }
        (row,) = result(query + " in 2025-26")["rows"]
        assert row["label"] == team
        assert {g["game_id"]: (g["game_date"], g["pts"], g["wl"]) for g in row["value"]} == expected
        (latest,) = result(f"When did {team} last play {opponent} in 2025-26?")["rows"]
        (game,) = latest["value"]
        assert game["game_id"] == max(expected, key=expected.get)


def test_career_franchises(restored_data):
    paths = list((restored_data / "raw/player_game_stats").glob("*_regular_season.csv"))
    paths.extend(
        (restored_data / "qualified_slices").glob(
            "2026-27*/raw/player_game_stats/*_regular_season.csv"
        )
    )
    clubs = {
        r["team_id"]
        for path in paths
        for r in read(path)
        if r["player_id"] == "2544" and float(r["minutes"]) > 0
    }
    answer = result("How many teams has LeBron James played for")
    (row,) = answer["rows"]
    assert row["keys"]["player"] == 2544 and row["values"]["teams"] == len(clubs)
    assert any("1996-97" in note for note in answer["notes"])


def test_player_club_relationship_and_units(players):
    for query, pid, club, own, total in [
        ("Stephen Curry points on the Lakers", 201939, "LAL", False, False),
        ("how many points did Luka have on the Celtics", 1629029, "BOS", False, True),
        ("Points on the Rockets by Stephen Curry", 201939, "HOU", False, False),
        ("How many points on the Rockets did Stephen Curry score", 201939, "HOU", False, True),
        ("Stephen Curry points on the Rockets", 201939, "HOU", False, False),
        ("Stephen Curry total points on the Rockets", 201939, "HOU", False, True),
        ("Stephen Curry points on the Warriors", 201939, "GSW", True, False),
        ("How many points did Luka have on the Lakers", 1629029, "LAL", True, True),
    ]:
        column = "team_abbr" if own else "opponent_team_abbr"
        sample = {r["game_id"]: int(r["pts"]) for r in players[pid] if r[column] == club}
        if club == "HOU":
            assert len(sample) > 1
        (row,) = result(query + " 2025-26")["rows"]
        assert row["player_id"] == pid and set(row["game_ids"]) == sample.keys()
        assert row["value"] == sum(sample.values()) / (1 if total else len(sample))
    status, error = run_search("/query", {"query": "Jimmy Butler points on the Heat 2024-25"})
    assert status == 422 and error["error"] == "clarification"
    assert "for and against" in error["detail"]


def test_comparison_order_and_ranked_games(players):
    for names, ids in [
        ("Luka vs SGA vs Jokic", [1629029, 1628983, 203999]),
        ("Jokic vs Luka vs SGA", [203999, 1629029, 1628983]),
    ]:
        rows = result(names + " ppg 2025-26")["rows"]
        assert [r["player_id"] for r in rows] == ids
        for row, pid in zip(rows, ids, strict=True):
            assert set(row["game_ids"]) == {r["game_id"] for r in players[pid]}
            assert row["value"] == sum(int(r["pts"]) for r in players[pid]) / len(players[pid])

    status, error = run_search("/query", {"query": "Luka top 5 games 2025-26"})
    assert status == 422 and error["error"] == "clarification" and "statistic" in error["detail"]
    points = {r["game_id"]: int(r["pts"]) for r in players[1629029]}
    cutoff = sorted(points.values(), reverse=True)[4]
    ranked = result("Luka top 5 games by points 2025-26")["rows"]
    assert {r["group"]["game"]: r["value"] for r in ranked} == {
        game: value for game, value in points.items() if value >= cutoff
    }


def test_one_result_versus_aggregate_losses(players, games):
    won = {(r["game_id"], r["team_id"]): r["wl"] == "W" for r in games}
    for metric, stat, outcome in [("points", "pts", "loss"), ("assists", "ast", "win")]:
        scores = {
            (pid, r["game_id"], r["game_date"]): int(r[stat])
            for pid, appearances in players.items()
            for r in appearances
            if won[r["game_id"], r["team_id"]] == (outcome == "win")
        }
        top = max(scores.values())
        rows = result(f"most {metric} in a {outcome} 2025-26")["rows"]
        assert {(r["player_id"], r["group"]["game"], r["sample"]["start_date"]) for r in rows} == {
            key for key, value in scores.items() if value == top
        }
        assert all(r["value"] == top and r["sample"]["games"] == 1 for r in rows)
        if outcome == "loss":
            totals = Counter()
            for (pid, _, _), score in scores.items():
                totals[pid] += score
            leader = result("most points in losses 2025-26")["rows"][0]
            assert leader["value"] == totals[leader["player_id"]] == max(totals.values())


def test_player_and_team_bench_leaders(restored_data, players):
    bench = {
        (int(r["game_id"]), int(r["player_id"]))
        for r in read(restored_data / "raw/player_game_starter_roles" / REGULAR)
        if r["role_source_trusted"] == "1" and r["starter_flag"] == "0"
    }
    people, games, teams = Counter(), Counter(), Counter()
    for pid, rows in players.items():
        for r in rows:
            if (int(r["game_id"]), pid) in bench:
                people[pid] += int(r["pts"])
                games[pid] += 1
                teams[int(r["team_id"])] += int(r["pts"])
    means = {pid: total / games[pid] for pid, total in people.items()}
    player = result("bench scoring leaders 2025-26")["rows"][0]
    assert player["value"] == means[player["player_id"]] == max(means.values())
    total = result("bench leaders in total points 2025-26")["rows"][0]
    assert total["value"] == people[total["player_id"]] == max(people.values())
    club = result("Which team scored the most points off the bench 2025-26?")["rows"][0]
    assert club["values"]["total_pts"] == teams[club["keys"]["team"]] == max(teams.values())


def test_defensive_direction(games):
    points = {(r["game_id"], r["team_id"]): int(r["pts"]) for r in games}
    allowed = defaultdict(list)
    for r in games:
        allowed[r["team_abbr"]].append(points[r["game_id"], r["opponent_team_id"]])
    means = {team: sum(values) / len(values) for team, values in allowed.items()}
    for word, reverse in [("top", False), ("bottom", True)]:
        rows = result(f"{word} 5 defenses by opponent ppg 2025-26")["rows"]
        assert [r["value"] for r in rows] == sorted(means.values(), reverse=reverse)[:5]
        assert all(r["value"] == means[r["label"]] for r in rows)


def test_distinct_games_and_team_event_totals(players):
    game_ids, totals = set(), Counter()
    for rows in players.values():
        for r in rows:
            if sum(int(r[k]) >= 10 for k in CATEGORIES) >= 3:
                game_ids.add(r["game_id"])
                totals[r["team_abbr"]] += 1
    assert sum(totals.values()) > len(game_ids)
    (count,) = result("How many games featured a triple double in 2025-26?")["rows"]
    assert count["value"] == len(game_ids)
    by_team = result("Triple doubles by team 2025-26")
    assert len(by_team["rows"]) == 30
    assert all(r["value"] == totals[r["label"]] for r in by_team["rows"])


def test_dates_keep_thresholds_and_player_opposition(players):
    scored = [r for r in players[1629029] if int(r["pts"]) >= 40]
    (row,) = result("When did Luka last score 40+ in 2025-26?")["rows"]
    (latest,) = row["value"]
    assert latest["game_date"] == max(r["game_date"] for r in scored)
    opponents = {(r["game_id"], r["team_id"]) for r in players[203999]}
    meetings = {
        r["game_id"] for r in players[1629029] if (r["game_id"], r["opponent_team_id"]) in opponents
    }
    (against,) = result("When did Luka and Jokic play each other in 2025-26?")["rows"]
    assert meetings == set(against["game_ids"])


def test_milestone_by_club_and_opponent(players):
    for clause, column in [("against", "opponent_team_abbr"), ("for", "team_abbr")]:
        expected = set()
        for pid, rows in players.items():
            sample = [r for r in rows if r[column] == "BOS"]
            if (
                sample
                and sum(sum(int(r[k]) for r in sample) >= 10 * len(sample) for k in CATEGORIES) >= 2
            ):
                expected.add(pid)
        sample = result(f"Who averaged a double double {clause} Boston in 2025-26?")
        assert expected and not sample["has_more"]
        assert {r["keys"]["player"] for r in sample["rows"]} == expected


@pytest.mark.parametrize("season", ["2025-26", "2021-22"])
def test_defensive_rating_uses_the_precision_of_the_available_basis(restored_data, season):
    raw = restored_data / "raw"
    filename = f"{season}_regular_season.csv"
    published = {
        r["team_abbr"]: Fraction(r["def_rating"])
        for r in read(raw / "team_season_advanced" / filename)
    }
    advanced = raw / "team_game_advanced" / filename
    points, possessions = Counter(), Counter()
    if advanced.is_file():
        # Follow the scoring side's possessions to the defense. Pool the
        # inputs first, without averaging or rounding the game ratings.
        by_game = {(r["game_id"], r["team_id"]): int(r["possessions"]) for r in read(advanced)}
        for r in read(raw / "team_game_stats" / filename):
            defense = r["opponent_team_abbr"]
            points[defense] += int(r["pts"])
            possessions[defense] += by_game.pop((r["game_id"], r["team_id"]))
        assert not by_game
        rates = {club: Fraction(100 * n, possessions[club]) for club, n in points.items()}
        assert {club: round(rate, 1) for club, rate in rates.items()} == published
        if season == "2025-26":
            assert rates["TOR"] < rates["HOU"] and published["TOR"] == published["HOU"]
    else:
        rates = published
        if season == "2021-22":
            assert rates["CLE"] == rates["MEM"] == Fraction("108.9")

    for order in ("best", "highest", "worst"):
        answer = result(f"{order} defensive rating {season}")
        rows = answer["rows"]
        assert answer["complete"] and not answer["has_more"]
        assert {r["label"] for r in rows} == set(rates)
        scores = sorted(rates.values(), reverse=order != "best")
        assert [r["value"] for r in rows] == list(map(float, scores))
        for row in rows:
            club = row["label"]
            rate = rates[club]
            assert row["value"] == float(rate)
            assert (row["rank"], row["tied"]) == (1 + scores.index(rate), scores.count(rate))
            sample = row["sample"]
            expected = (points[club], possessions[club]) if advanced.is_file() else (None, None)
            assert (sample.get("numerator"), sample.get("denominator")) == expected


def test_qualification_before_population_count(players, games):
    # Test both denominators to ensure zero-minute ambiguity cannot change membership.
    for minimum in (1, 50):
        lower = {
            pid
            for pid, rows in players.items()
            if sum(int(r["pts"]) for r in rows) >= 20 * len(rows)
            and sum(float(r["minutes"]) > 0 for r in rows) >= minimum
        }
        upper = {
            pid
            for pid, rows in players.items()
            if sum(int(r["pts"]) for r in rows)
            >= 20 * max(1, sum(float(r["minutes"]) > 0 for r in rows))
            and len(rows) >= minimum
        }
        assert lower == upper
        (count,) = result(
            f"How many players averaged 20 points or more in 2025-26 min {minimum} games?"
        )["rows"]
        assert count["values"]["players"] == len(lower)
    team_scores = defaultdict(list)
    for r in games:
        team_scores[r["team_id"]].append(int(r["pts"]))
    (count,) = result("How many teams averaged over 115 points per game 2025-26?")["rows"]
    assert count["values"]["teams"] == sum(
        sum(points) > len(points) * 115 for points in team_scores.values()
    )
    totals = {
        pid: (sum(int(r["pts"]) for r in rows), sum(int(r["reb"]) for r in rows))
        for pid, rows in players.items()
    }
    both = result("Who had 1,000+ points and 500+ rebounds in 2025-26?")
    assert {r["player_id"] for r in both["rows"]} == {
        p for p, (pts, reb) in totals.items() if pts >= 1000 and reb >= 500
    }
    scoring = result("Who scored at least 2,000 points in 2025-26?")
    assert {r["player_id"] for r in scoring["rows"]} == {
        p for p, (pts, _) in totals.items() if pts >= 2000
    }


def test_dated_achievements_retain_all_games_through_drill(players):
    dates = {
        r["game_date"] for r in players[1629029] if sum(int(r[k]) >= 10 for k in CATEGORIES) >= 3
    }
    (first,) = result("When did Luka record his first triple double in 2025-26?")["rows"]
    assert first["values"]["first_date"] == min(dates)
    preview = result("When did Luka get a triple double in 2025-26?")
    (row,) = preview["rows"]
    assert row["sample"]["games"] == len(dates) > len(row["value"])
    status, response = run_search(
        "/structured-query",
        {
            "request": preview["request"],
            "generation": preview["generation"],
            "drill": 0,
            "page_size": 30,
        },
    )
    assert status == 200
    (details,) = response["result"]["rows"]
    assert {g["game_date"] for g in details["value"]} == dates


def test_finals_dates_refer_to_the_clinching_game(restored_data):
    games = list(read(restored_data / "raw/team_game_stats/2025-26_playoffs.csv"))
    last = max(row["game_date"] for row in games)
    clubs = [r for r in games if r["game_date"] == last]
    assert len(clubs) == 2 and clubs[0]["game_id"] == clubs[1]["game_id"]
    for club in clubs:
        action = "win" if club["wl"] == "W" else "lose"
        (row,) = result(f"When did {club['team_abbr']} {action} the 2025-26 Finals?")["rows"]
        assert row["game_ids"] == [club["game_id"]]
        assert row["value"][0]["game_date"] == last


def test_refine_an_aggregate_through_structured_preview(players):
    request = result("How many players averaged 20+ points in 2025-26?")["request"]
    for edit in ("Against the Celtics", "By month"):
        status, response = run_search("/structured-query", {"interpret": edit, "previous": request})
        assert status == 200, response.get("detail")
        request = response["request"]
    status, response = run_search("/structured-query", {"request": request})
    assert status == 200
    months = defaultdict(lambda: defaultdict(list))
    for pid, rows in players.items():
        for r in rows:
            if r["opponent_team_abbr"] == "BOS":
                months[r["game_date"][:7]][pid].append(int(r["pts"]))
    expected = {
        m: sum(sum(values) >= 20 * len(values) for values in stats.values())
        for m, stats in months.items()
    }
    assert {
        r["keys"]["month"]: r["values"]["players"] for r in response["result"]["rows"]
    } == expected


def test_team_opponents_are_distinct_from_franchises_represented(games, players):
    victories = {r["opponent_team_id"] for r in games if r["team_abbr"] == "BOS" and r["wl"] == "W"}
    (count,) = result("How many different teams did Boston beat in 2025-26?")["rows"]
    assert count["values"]["teams"] == len(victories)
    (club,) = result("What team did Luka play for in 2025-26?")["rows"]
    assert {club["keys"]["team"]} == {int(r["team_id"]) for r in players[1629029]}
    opponents = result("Which teams did the Bulls face in 2025-26?")
    assert {row["keys"]["opponent"] for row in opponents["rows"]} == {
        int(r["opponent_team_id"]) for r in games if r["team_abbr"] == "CHI"
    }
