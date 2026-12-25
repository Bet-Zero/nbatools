"""Verify English requests against raw rows, independently of engine aggregation."""

import csv
from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction

import pytest

from nbatools.data.seasons import request_calendar
from nbatools.engine.page import Page, answer
from nbatools.http.search import run_search
from nbatools.interpretation import translate

pytestmark = pytest.mark.needs_data
REGULAR = "2025-26_regular_season.csv"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def search(query):
    with request_calendar(date(2026, 12, 12)):
        request = translate(query)
        return answer(Page(request=request))


@pytest.fixture(scope="module")
def scores(restored_data):
    raw = restored_data / "raw"
    teams = defaultdict(dict)
    for r in read(raw / "team_game_stats" / REGULAR):
        pair = teams[r["game_id"]]
        assert r["team_abbr"] not in pair
        pair[r["team_abbr"]] = int(r["pts"])
    finals = {r["game_id"]: r for r in read(raw / "games" / REGULAR) if r["is_final"] == "1"}
    assert teams.keys() == finals.keys() and len(teams) == 1230
    assert all(len(set(pair.values())) == 2 for pair in teams.values())
    return teams, finals


def test_oriented_totals_counts_and_road_record(scores):
    teams, finals = scores
    for club, opponent in [("LAL", "BOS"), ("BOS", "LAL"), ("NYK", "CHI")]:
        meetings = {gid: pair[club] for gid, pair in teams.items() if set(pair) == {club, opponent}}
        (points,) = search(f"How many points did {club} score on {opponent} in 2025-26?")["rows"]
        (count,) = search(f"How many games did {club} play {opponent} in 2025-26?")["rows"]
        assert points["label"] == club and points["value"] == sum(meetings.values())
        assert set(points["game_ids"]) == set(count["game_ids"]) == meetings.keys()
        assert count["value"] == len(meetings)
    # Naming the losing club must still return the winner. Check both
    # orientations using the actual game dates, including road games.
    pair = {g: pts for g, pts in teams.items() if set(pts) == {"LAL", "BOS"}}
    for gid, pts in pair.items():
        day = finals[gid]["game_date"]
        winner, loser = sorted(pts, key=pts.get, reverse=True)
        (win,) = search(f"Who won the {loser} game on {day}?")["rows"]
        (loss,) = search(f"Who lost the {winner} vs {loser} game on {day}?")["rows"]
        assert win["keys"]["game"] == loss["keys"]["game"] == gid
        assert (win["labels"]["team"], loss["labels"]["team"]) == (winner, loser)
    road = {
        gid
        for gid, r in finals.items()
        if r["home_team_abbr"] == "DEN"
        and r["away_team_abbr"] == "LAL"
        and r["neutral_site"] == "0"
    }
    (row,) = search("Lakers record in Denver 2025-26")["rows"]
    assert set(row["game_ids"]) == road
    wins = sum(teams[gid]["LAL"] > teams[gid]["DEN"] for gid in road)
    assert (row["sample"]["wins"], row["sample"]["losses"]) == (wins, len(road) - wins)


def test_opponent_and_combined_scoring(scores):
    teams, _ = scores
    allowed = defaultdict(list)
    for pair in teams.values():
        for club in pair:
            allowed[club].append(sum(pair.values()) - pair[club])
    means = {club: sum(vals) / len(vals) for club, vals in allowed.items()}
    leader = search("fewest points allowed 2025-26")["rows"][0]
    assert leader["value"] == means[leader["label"]] == min(means.values())
    defense = [s for s in allowed["BOS"] if s < 100]
    (rate,) = search("How often did Boston allow under 100 points in 2025-26?")["rows"]
    assert rate["values"]["hit_rate"] == len(defense) / len(allowed["BOS"])
    (subset,) = search(
        "How often did Boston score 110+ when they allowed under 100 points in 2025-26?"
    )["rows"]
    both = sum(
        pair["BOS"] >= 110 and sum(pair.values()) - pair["BOS"] < 100
        for pair in teams.values()
        if "BOS" in pair
    )
    assert subset["values"]["matching_games"] == both
    assert subset["values"]["eligible_games"] == len(defense)
    assert subset["values"]["hit_rate"] == both / len(defense)
    scores_by_game = {gid: sum(pair.values()) for gid, pair in teams.items()}
    result = search("Most combined points in a game 2025-26")
    best = max(scores_by_game.values())
    assert {r["group"]["game"] for r in result["rows"]} == {
        gid for gid, v in scores_by_game.items() if v == best
    }
    for row in result["rows"]:
        assert row["sample"]["games"] == 1
        assert row["value"] == row["sample"]["total"] == best
    assert result["matched"]["total"] == sum(scores_by_game.values())


def test_unqualified_game_and_covered_history(restored_data):
    paths = sorted((restored_data / "raw/team_game_stats").glob("*_regular_season.csv"))
    paths.extend(
        (restored_data / "qualified_slices").glob(
            "2026-27*/raw/team_game_stats/*_regular_season.csv"
        )
    )
    pairs = defaultdict(dict)
    current = set()
    for path in paths:
        for row in read(path):
            gid = row["game_id"]
            pairs[gid][row["team_abbr"]] = int(row["pts"])
            if row["season"] == "2026-27":
                current.add(gid)
    assert current and all(len(pair) == 2 for pair in pairs.values())
    for suffix, games in [("", current), (" all time", pairs)]:
        result = search("Most combined points in a game" + suffix)
        totals = {gid: sum(pairs[gid].values()) for gid in games}
        best = max(totals.values())
        assert result["matched"]["total"] == sum(totals.values())
        assert {row["group"]["game"] for row in result["rows"]} == {
            gid for gid, total in totals.items() if total == best
        }
        assert all(row["value"] == best for row in result["rows"])


def test_relative_date_with_known_games(scores):
    teams, finals = scores
    day = max(Counter(r["game_date"] for r in finals.values()).items(), key=lambda pair: pair[1])[0]
    winners = {max(teams[g], key=teams[g].get) for g, r in finals.items() if r["game_date"] == day}
    with request_calendar(date.fromisoformat(day) + timedelta(days=1)):
        request = translate("Who won last night?")
        result = answer(Page(request=request))
        board = answer(Page(request=translate("Last night's scores")))
    assert {row["label"] for row in result["rows"]} == winners
    by_game = {row["keys"]["game"]: row for row in board["rows"]}
    assert len(by_game) == len(board["rows"])
    assert by_game.keys() == {gid for gid, row in finals.items() if row["game_date"] == day}
    for gid, row in by_game.items():
        assert row["labels"]["team"] in winners
        assert {
            row["labels"]["team"]: row["values"]["total_pts"],
            row["labels"]["opponent"]: row["values"]["total_opp_pts"],
        } == teams[gid]


def test_role_totals_and_means(restored_data, scores):
    teams, finals = scores
    raw = restored_data / "raw"

    def key(row):
        return int(row["game_id"]), row["player_id"]

    roles = {}
    for row in read(raw / "player_game_starter_roles" / REGULAR):
        assert row["role_source_trusted"] == "1" and row["starter_count_for_team_game"] == "5"
        roles[key(row)] = row["starter_flag"]
    games = defaultdict(Counter)
    shooting = defaultdict(Counter)
    for row in read(raw / "player_game_stats" / REGULAR):
        if row["team_abbr"] == "LAL":
            games[row["game_id"]][roles[key(row)]] += int(row["pts"])
            if roles[key(row)] == "0":
                shooting[row["game_id"]].update(fgm=int(row["fgm"]), fga=int(row["fga"]))
    assert {gid: sum(values.values()) for gid, values in games.items()} == {
        gid: pair["LAL"] for gid, pair in teams.items() if "LAL" in pair
    }
    for flag, role in [("0", "bench"), ("1", "starter")]:
        expected = sum(pair[flag] for pair in games.values())
        (avg,) = search(f"Lakers {role} points 2025-26")["rows"]
        (total,) = search(f"Lakers total {role} points 2025-26")["rows"]
        assert avg["values"]["games"] == len(games)
        assert avg["values"]["avg_pts"] == expected / len(games)
        assert total["values"]["total_pts"] == expected

    qualified = {gid for gid, credits in games.items() if credits["0"] >= 30}
    wins = sum(teams[g]["LAL"] == max(teams[g].values()) for g in qualified)
    (record,) = search("Lakers record when their bench scores 30+ in 2025-26")["rows"]
    assert record["values"]["wins"] == wins
    assert record["values"]["losses"] == len(qualified) - wins
    (frequency,) = search("How often did the Lakers bench score 30+ in 2025-26?")["rows"]
    assert frequency["values"]["matching_games"] == len(qualified)
    assert frequency["values"]["eligible_games"] == len(games)
    assert frequency["values"]["hit_rate"] == len(qualified) / len(games)

    ordered = sorted(games, key=lambda g: finals[g]["game_date"])
    for direction, sample in [("first", ordered[:5]), ("last", ordered[-5:])]:
        (row,) = search(f"Lakers bench points in their {direction} 5 games 2025-26")["rows"]
        assert row["values"]["games"] == len(sample)
        assert row["values"]["avg_pts"] == sum(games[g]["0"] for g in sample) / len(sample)

    for words, sample in [("min 500 attempts", ordered), ("in their last 5 games", ordered[-5:])]:
        cnt = sum((shooting[g] for g in sample), Counter())
        (rate,) = search(f"Lakers bench FG% 2025-26 {words}")["rows"]
        assert rate["values"]["fg_pct"] == cnt["fgm"] / cnt["fga"]
    assert not search("Lakers bench FG% 2025-26 min 2000 attempts")["rows"]


def test_team_shooting_and_individual_season_comparison(restored_data, scores):
    raw = restored_data / "raw"
    teams, _ = scores
    qualified = {
        r["game_id"]
        for r in read(raw / "team_game_stats" / REGULAR)
        if r["team_abbr"] == "LAL" and Fraction(int(r["fg3m"]), int(r["fg3a"])) >= Fraction(2, 5)
    }
    wins = sum(teams[g]["LAL"] == max(teams[g].values()) for g in qualified)
    (record,) = search("Lakers record when they shoot 40% or better from three in 2025-26")["rows"]
    assert set(record["game_ids"]) == qualified
    assert record["sample"]["wins"] == wins
    assert record["sample"]["losses"] == len(qualified) - wins

    (change,) = search("Compare LeBron James APG in 2023-24 vs 2025-26")["rows"]
    values = change["values"]
    means = {}
    for sample, season in [("before", "2023-24"), ("after", "2025-26")]:
        played = [
            int(r["ast"])
            for r in read(raw / f"player_game_stats/{season}_regular_season.csv")
            if r["player_id"] == "2544" and float(r["minutes"]) > 0
        ]
        assert values[f"{sample}.games"] == len(played)
        means[sample] = Fraction(sum(played), len(played))
        assert values[f"{sample}.avg_ast"] == float(means[sample])
    assert values["difference"] == float(means["after"] - means["before"])


def test_final_series_winner(restored_data):
    games = defaultdict(dict)
    dates = {}
    for row in read(restored_data / "raw/team_game_stats/2025-26_playoffs.csv"):
        games[row["game_id"]][row["team_abbr"]] = int(row["pts"])
        dates[row["game_id"]] = row["game_date"]
    last = max(dates, key=dates.get)
    series = [pair for pair in games.values() if pair.keys() == games[last].keys()]
    wins = Counter(max(pair, key=pair.get) for pair in series)
    (champion,) = [team for team, n in wins.items() if n == 4]
    (row,) = search("Who won the 2025-26 finals?")["rows"]
    assert row["label"] == champion and row["game_ids"] == [last]


def test_ratio_uses_total_credits_and_games_floor(restored_data):
    raw = restored_data / "raw/player_game_stats/2000-01_regular_season.csv"
    totals = defaultdict(Counter)
    for row in read(raw):
        # Bound eligibility from below and above. Rounded-zero rows
        # cannot change the leading order even if all of them played.
        totals[row["player_name"]].update(
            ast=int(row["ast"]),
            tov=int(row["tov"]),
            sure=int(float(row["minutes"]) > 0 or int(row["ast"]) > 0 or int(row["tov"]) > 0),
            possible=1,
        )
    rows = search("best assist to turnover ratio 2000-01 min 50 games")["rows"]
    for bound in ("sure", "possible"):
        expected = sorted(
            (
                (Fraction(v["ast"], v["tov"]), name)
                for name, v in totals.items()
                if v[bound] >= 50 and v["tov"]
            ),
            reverse=True,
        )
        for index, (value, player) in enumerate(expected[:7]):
            assert rows[index]["labels"]["player"] == player
            assert rows[index]["values"]["ratio"] == float(value)
            assert rows[index]["rank"] == index + 1


def test_career_high_and_first_appearances(restored_data):
    paths = sorted((restored_data / "raw/player_game_stats").glob("*_regular_season.csv"))
    assert {int(p.name[:4]) for p in paths} >= set(range(1996, 2026))
    paths.extend(
        (restored_data / "qualified_slices").glob(
            "2026-27*/raw/player_game_stats/*_regular_season.csv"
        )
    )
    values = {}
    for path in paths:
        for row in read(path):
            if row["player_id"] == "2544":
                values[row["game_id"]] = int(row["pts"])
    (best,) = search("career high LeBron James points")["rows"]
    assert best["value"] == values[best["group"]["game"]] == max(values.values())
    luka = sorted(
        (
            r
            for r in read(restored_data / "raw/player_game_stats" / REGULAR)
            if r["player_id"] == "1629029"
        ),
        key=lambda r: r["game_date"],
    )[:10]
    assert len(luka) == 10 and all(float(r["minutes"]) > 0 for r in luka)
    (first,) = search("How many games did Luka score 30+ in his first 10 games 2025-26?")["rows"]
    assert first["values"]["games"] == sum(int(r["pts"]) >= 30 for r in luka)


def test_missing_vs_empty():
    status, missing = run_search("/query", {"query": "Lakers bench points in 2000-01"})
    assert status == 422 and missing["error"] == "missing_evidence"
    status, empty = run_search(
        "/query", {"query": "How many games did the Lakers score 300+ in 2025-26?"}
    )
    assert status == 200 and empty["result"]["group_count"] == 0


def test_allowed_box_rates_and_direction(restored_data, scores):
    teams, finals = scores
    conceded = defaultdict(Counter)
    away = []
    for row in read(restored_data / "raw/team_game_stats" / REGULAR):
        gid = row["game_id"]
        # Neutral games have no home/away designation. The reciprocal
        # team still earns all of its credits against this defense.
        (defense,) = teams[gid].keys() - {row["team_abbr"]}
        visitor = finals[gid]["away_team_abbr"]
        conceded[defense].update(
            games=1, ast=int(row["ast"]), fgm=int(row["fgm"]), fga=int(row["fga"])
        )
        if defense == "LAL" and visitor == defense and finals[gid]["neutral_site"] == "0":
            away.append(int(row["ast"]))
    assert len(conceded) == 30 and all(c["games"] == 82 for c in conceded.values())
    for words, field, num, den in [
        ("fewest assists allowed min 50 games", "allowed_ast", "ast", "games"),
        ("lowest FG% allowed min 500 attempts", "allowed_fg_pct", "fgm", "fga"),
    ]:
        by_team = {team: Fraction(c[num], c[den]) for team, c in conceded.items()}
        leader = search(f"{words} in 2025-26")["rows"][0]
        assert leader["values"][field] == float(min(by_team.values()))
        assert by_team[leader["labels"]["opponent"]] == min(by_team.values())
    (row,) = search("Lakers assists allowed on the road 2025-26")["rows"]
    assert row["values"]["games"] == len(away)
    assert row["values"]["allowed_ast"] == sum(away) / len(away)


def test_teammates_and_presence_split(restored_data, scores):
    teams, _ = scores
    active = defaultdict(set)
    for row in read(restored_data / "raw/player_game_stats" / REGULAR):
        if row["team_abbr"] == "LAL" and float(row["minutes"]) > 0:
            active[row["player_id"]].add(row["game_id"])
    lebron = active["2544"]
    shared = lebron & active["1629029"]
    (teammates,) = search("How many times did Luka and LeBron play together in 2025-26?")["rows"]
    assert teammates["value"] == len(shared)
    assert set(teammates["game_ids"]) == shared
    schedule = {gid for gid, pair in teams.items() if "LAL" in pair}
    split = search("Lakers record with and without LeBron James 2025-26")["rows"]
    assert len(split) == 2
    for row in split:
        sample = lebron if row["group"]["presence"] == "with" else schedule - lebron
        wins = sum(teams[g]["LAL"] == max(teams[g].values()) for g in sample)
        assert set(row["game_ids"]) == sample
        assert row["sample"]["wins"] == wins and row["sample"]["losses"] == len(sample) - wins


def test_contextual_preview_to_playoff_answer(restored_data):
    path = "/structured-query"

    def preview(words, previous=None):
        body = {"interpret": words}
        if previous:
            body["previous"] = previous
        status, data = run_search(path, body)
        assert status == 200 and "result" not in data
        return data["request"]

    original = preview("Luka APG in 2023-24")
    assert preview("What about Tatum?", original) == original | {"player_ids": [1628369]}
    request = original
    for edit in ("Against the Celtics", "In the playoffs", "When he scored 30+", "By month"):
        request = preview(edit, request)
        status, response = run_search(path, {"request": request})
        assert status == 200 and response["result"]["rows"]
    assert original == preview("Luka APG in 2023-24")
    expected = defaultdict(dict)
    for row in read(restored_data / "raw/player_game_stats/2023-24_playoffs.csv"):
        if (
            row["player_id"] == "1629029"
            and row["opponent_team_abbr"] == "BOS"
            and int(row["pts"]) >= 30
        ):
            expected[row["game_date"][:7]][row["game_id"]] = int(row["ast"])
    assert expected and len(response["result"]["rows"]) == len(expected)
    for result in response["result"]["rows"]:
        games = expected[result["group"]["month"]]
        assert set(result["game_ids"]) == games.keys()
        assert result["value"] == sum(games.values()) / len(games)


def test_counts_fractions_and_runs(restored_data):
    games = sorted(
        (
            row
            for row in read(restored_data / "raw/player_game_stats" / REGULAR)
            if row["player_id"] == "1629029" and float(row["minutes"]) > 0
        ),
        key=lambda row: row["game_date"],
    )
    hits = [int(row["pts"]) >= 30 for row in games]
    longest = current = 0
    for hit in hits:
        current = current + 1 if hit else 0
        longest = max(longest, current)
    (count,) = search("How many games did Luka score 30+ in 2025-26?")["rows"]
    (frequency,) = search("How often does Luka score 30+ in 2025-26?")["rows"]
    (streak,) = search("Luka longest streak scoring 30+ points in 2025-26")["rows"]
    assert count["value"] == frequency["values"]["matching_games"] == sum(hits)
    assert frequency["values"]["eligible_games"] == len(games)
    assert frequency["values"]["hit_rate"] == sum(hits) / len(games)
    assert streak["value"] == longest
