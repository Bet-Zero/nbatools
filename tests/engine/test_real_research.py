"""Check Search against the original boxes, schedule and event records."""

import csv
import json
from collections import defaultdict
from datetime import date

import pytest

from nbatools.data.seasons import request_calendar
from nbatools.engine import PlayerGameRequest, execute
from nbatools.http.search import run_search

pytestmark = pytest.mark.needs_data
YEAR = "2025-26"
LUKA = "1629029"


def records(root, name, kind="regular_season", season=YEAR):
    with (root / "raw" / name / f"{season}_{kind}.csv").open(encoding="utf-8-sig") as stream:
        yield from csv.DictReader(stream)


def search(question):
    with request_calendar(date(2026, 12, 25)):
        status, body = run_search("/query", {"query": question, "page_size": 10})
    assert status == 200, body.get("detail")
    return body["result"]


def only(question):
    (row,) = search(question)["rows"]
    return row


def test_all_star_splits_rank_both_qualified_samples_and_pool_attempts(restored_data):
    def split(row):
        assert row["game_date"] <= "2026-02-12" or row["game_date"] >= "2026-02-19"
        return "before" if row["game_date"] < "2026-02-15" else "after"

    players = defaultdict(lambda: defaultdict(list))
    for row in records(restored_data, "player_game_stats"):
        players[row["player_id"]][split(row)].append(row)
    points = {
        (p, side): sum(int(r["pts"]) for r in rows) / len(rows)
        for p, periods in players.items()
        for side, rows in periods.items()
    }
    before = only("Luka PPG before the All-Star break in 2025-26")
    assert before["value"] == points[LUKA, "before"] and before["sample"]["performances"] == 42
    assert {r["game_id"] for r in players[LUKA]["before"]} == set(before["game_ids"])
    high = search("Players averaging 30 after the All-Star break 2025-26")
    assert {str(r["player_id"]): r["values"]["avg_pts"] for r in high["rows"]} == {
        p: v for (p, when), v in points.items() if when == "after" and v >= 30
    }
    increases = {
        int(p): points[p, "after"] - points[p, "before"]
        for p, sample in players.items()
        if all(len(sample[side]) >= 10 for side in ("before", "after"))
    }
    board = search(
        "Top 5 players with biggest increase in PPG after the break min 10 games 2025-26"
    )
    assert [r["keys"]["player"] for r in board["rows"]] == sorted(
        increases, key=increases.get, reverse=True
    )[:5]
    for row in board["rows"]:
        assert row["values"]["gain"] == pytest.approx(increases[row["keys"]["player"]])
    teams = list(records(restored_data, "team_game_stats"))
    result = search("Compare pre-break and post-break shooting percentages in 2025-26")
    assert {r["keys"]["all_star"] for r in result["rows"]} == {"before", "after"}
    for row in result["rows"]:
        selected = [t for t in teams if split(t) == row["keys"]["all_star"]]
        for shot in ("fg", "fg3", "ft"):
            made, attempted = (sum(int(r[shot + key]) for r in selected) for key in "ma")
            assert row["values"][shot + "_pct"] == made / attempted


def test_actual_sites_include_shared_buildings_and_international_games(restored_data):
    games = list(records(restored_data, "team_game_stats", season="2023-24"))
    la = [g for g in games if g["team_abbr"] == "LAL"]
    home = {g["game_id"] for g in la if g["is_home"] == "1"}
    road = {g["game_id"] for g in la if g["is_away"] == "1" and g["opponent_team_abbr"] == "LAC"}
    # The Cup semifinal in Las Vegas carried an LAL home designation too.
    vegas = only("Lakers home record at T-Mobile Arena 2023-24")["game_ids"]
    assert vegas == ["0022301230"] and vegas[0] in home
    home -= set(vegas)
    assert (len(home), len(road)) == (41, 2)
    site = only("Lakers record at Staples Center 2023-24")
    assert set(site["game_ids"]) == home | road
    assert set(only("Lakers home record at Crypto.com Arena 2023-24")["game_ids"]) == home
    assert only("Magic record at Uber Arena 2025-26")["game_ids"] == ["0022500578"]
    assert only("Grizzlies record at the O2 Arena 2025-26")["game_ids"] == ["0022500602"]


def test_game_sites_match_independent_schedule(restored_data):
    path = restored_data / "raw/court_sources/2025-26-schedule.json"
    if not path.exists():
        pytest.skip("Generation predates the NBA schedule capture")
    days = json.loads(path.read_bytes())["leagueSchedule"]["gameDates"]
    garden = {
        g["gameId"]
        for d in days
        for g in d["games"]
        if g["arenaName"] == "Madison Square Garden" and g["gameStatus"] == 3
    }
    selected = [
        r
        for r in records(restored_data, "player_game_stats")
        if r["player_id"] == LUKA and r["game_id"] in garden
    ]
    row = only("Luka PPG at MSG 2025-26")
    assert set(row["game_ids"]) == {r["game_id"] for r in selected}
    assert row["value"] == sum(int(r["pts"]) for r in selected) / len(selected)


def test_every_visiting_high_matches_the_schedule_and_boxes_including_ties(restored_data):
    path = restored_data / "raw/court_sources/2025-26-schedule.json"
    if not path.exists():
        pytest.skip("Generation predates the NBA schedule capture")
    days = json.loads(path.read_bytes())["leagueSchedule"]["gameDates"]
    locations = {
        g["gameId"]: "Mexico City Arena" if g["arenaName"] == "Arena CDMX" else g["arenaName"]
        for d in days
        for g in d["games"]
        if g["gameStatus"] == 3 and g["gameId"].startswith("002")
    }
    games = defaultdict(list)
    for r in records(restored_data, "player_game_stats"):
        if r["is_away"] == "1":
            games[locations[r["game_id"]]].append(
                (int(r["pts"]), int(r["player_id"]), r["game_id"])
            )
    expected = set()
    for arena, rows in games.items():
        high = max(score for score, _, _ in rows)
        expected.update((arena, *row) for row in rows if row[0] == high)
    status, response = run_search(
        "/query",
        {
            "query": "Most points by a visiting player at each arena 2025-26",
            "page_size": 50,
        },
    )
    assert status == 200
    results = response["result"]["rows"]
    assert len(results) > len(games)
    assert set(locations.values()) - games.keys() == {
        "The O2 Arena",
        "Uber Arena",
        "Mexico City Arena",
        "T-Mobile Arena",
    }
    assert {
        (r["keys"]["arena"], r["values"]["total_pts"], r["keys"]["player"], r["keys"]["game"])
        for r in results
    } == expected


def test_period_checkpoint_and_in_game_high_are_distinct(restored_data):
    margins = defaultdict(int)
    for r in records(restored_data, "team_game_period_stats", "playoffs"):
        if (r["period_family"], r["period_value"]) == ("half", "first"):
            margins[r["game_id"].zfill(10), r["team_id"]] = int(float(r["plus_minus"]))
    winners = {
        (r["game_id"], r["team_id"])
        for r in records(restored_data, "team_game_stats", "playoffs")
        if r["wl"] == "W" and r["game_id"].startswith("004")
    }
    largest = min(winners, key=margins.__getitem__)
    halftime = search("Biggest halftime comebacks in the 2025-26 playoffs")["rows"][0]
    comeback = search("Biggest comebacks in the 2025-26 playoffs")["rows"][0]
    loss = search("Biggest blown leads in the 2025-26 playoffs")["rows"][0]
    assert halftime["game_ids"] == loss["game_ids"] == comeback["game_ids"] == [largest[0]]
    assert halftime["team_id"] == comeback["team_id"] == int(largest[1]) != loss["team_id"]
    assert halftime["value"] == -margins[largest] == 27 < comeback["value"] == loss["value"] == 29


def test_both_maxima_against_every_trusted_event_history(restored_data):
    if not (restored_data / "raw/play_by_play_events").exists():
        pytest.skip("Generation predates the event source")
    sides = {
        r["game_id"]: (int(r["home_team_id"]), int(r["away_team_id"]))
        for r in records(restored_data, "games")
        if r["home_team_id"] and r["away_team_id"]
    }
    margins = defaultdict(list)
    for r in records(restored_data, "play_by_play_events"):
        if r["pbp_source_trusted"] == "1":
            margins[r["game_id"]].append(int(r["score_home"]) - int(r["score_away"]))
    assert margins
    query = PlayerGameRequest(
        season=YEAR,
        season_type="Regular Season",
        subject="team",
        metric="max_lead",
        group_by=("team", "game"),
        calculation="high",
        game_ids=tuple(margins),
    )
    actual = {(row.game_ids[0], row.team_id): row.value for row in execute(query).rows}
    expected = {}
    for gid, diff in margins.items():
        h, a = sides[gid]
        expected[gid, h] = max(0, *diff)
        expected[gid, a] = max(0, -min(diff))
    assert actual == expected


def test_previous_game_is_before_filters_and_on_the_requested_side(restored_data):
    teams = list(records(restored_data, "team_game_stats"))
    preceding, opponent_loss, sunday, loss = {}, set(), set(), set()
    for r in sorted(teams, key=lambda t: t["game_date"]):
        gid, team = r["game_id"], r["team_abbr"]
        prev = preceding.get(team)
        if team == "LAL" and prev and int(prev["plus_minus"]) <= -10:
            loss.add(gid)
        if team == "LAL" and date.fromisoformat(r["game_date"]).weekday() == 6:
            sunday.add(gid)
        if prev and prev["wl"] == "L" and r["opponent_team_abbr"] == "MIN":
            opponent_loss.add(gid)
        preceding[team] = r
    assert set(only("Lakers record after a double digit loss 2025-26")["game_ids"]) == loss
    assert set(only("Lakers record on Sundays 2025-26")["game_ids"]) == sunday
    assert (
        set(only("Timberwolves record against teams coming off losses 2025-26")["game_ids"])
        == opponent_loss
    )


@pytest.mark.parametrize(
    ("question", "reason"),
    [
        ("Lakers record after the All-Star break 1998-99", "cancelled"),
        ("Lakers record after the All-Star break this season", "completed"),
        ("Biggest comebacks in 2001-02", "maximum in-game"),
        ("Largest regular season comebacks at halftime in 1998-99", "quarter-end"),
    ],
)
def test_incomplete_evidence_is_not_a_zero_or_an_unfiltered_answer(restored_data, question, reason):
    with request_calendar(date(2026, 12, 25)):
        status, body = run_search("/query", {"query": question})
    assert status == 422 and body["error"] == "missing_evidence" and reason in body["detail"]


def test_league_frequencies_use_team_games_and_distinct_teams_separately(restored_data):
    outcomes = {
        (g["game_id"], g["team_id"]): g["wl"] for g in records(restored_data, "team_game_stats")
    }
    trailed = {
        (r["game_id"].zfill(10), r["team_id"])
        for r in records(restored_data, "team_game_period_stats")
        if (r["period_family"], r["period_value"]) == ("half", "first")
        and float(r["plus_minus"]) <= -10
    }
    won = {g for g in trailed if outcomes[g] == "W"}
    teams = only("How many teams won after trailing by 10+ at halftime 2025-26")
    games = only("How many games did teams win after trailing by 10+ at halftime 2025-26")
    rate = only("How often did teams lose after leading by 10 or more points at halftime 2025-26")
    assert teams["values"]["teams"] == len({team for _, team in won})
    assert games["value"] == len(won) > teams["values"]["teams"]
    assert rate["values"]["losses"] == len(won)
    assert rate["values"]["games"] == len(trailed)
    assert rate["values"]["loss_rate"] == len(won) / len(trailed)


def test_cup_partition_excludes_the_separate_final_and_preserves_other_games(restored_data):
    path = restored_data / "raw/court_sources/2025-26-schedule.json"
    if not path.exists():
        pytest.skip("Generation predates the NBA schedule capture")
    days = json.loads(path.read_bytes())["leagueSchedule"]["gameDates"]
    games = [g for day in days for g in day["games"] if "Cup" in g["gameLabel"]]
    (title,) = [g for g in games if g["gameSubLabel"] == "Championship"]
    stages = {
        g["gameId"]: "group"
        if "Group" in g["gameSubLabel"]
        else g["gameSubLabel"].split()[-1].lower()
        for g in games
        if g["gameId"].startswith("002")
    }
    assert len(stages) == 66
    expected = defaultdict(set)
    for row in records(restored_data, "team_game_stats"):
        if row["team_abbr"] == "NYK":
            expected[stages.get(row["game_id"], "non_cup")].add(row["game_id"])
    split = search("Knicks record by NBA Cup stage 2025-26")
    assert {r["group"]["cup_stage"]: set(r["game_ids"]) for r in split["rows"]} == dict(expected)
    cup = only("Knicks record in regular season NBA Cup games 2025-26")
    assert set(cup["game_ids"]) == set.union(
        *[expected[k] for k in ("group", "quarterfinal", "semifinal")]
    )
    assert title["gameId"] not in cup["game_ids"] and len(cup["game_ids"]) == 6
    assert any("championship" in n for n in split["notes"])


def test_throwback_game_does_not_follow_the_regular_home_building(restored_data):
    logs = {
        r["game_id"].zfill(10): r
        for r in records(restored_data, "team_game_stats", season="2008-09")
        if r["team_abbr"] == "PHI" and r["is_home"] == "1"
    }
    special = {gid for gid, row in logs.items() if row["game_date"] == "2009-03-13"}
    assert len(special) == 1
    assert set(only("Sixers record at the Spectrum in 2008-09")["game_ids"]) == special
    assert (
        set(only("Sixers record at Wachovia Center 2008-09")["game_ids"]) == logs.keys() - special
    )
    assert (
        set(only("Sixers record at Xfinity Mobile Arena 2008-09")["game_ids"])
        == logs.keys() - special
    )


def test_uncertain_arena_is_not_reported_as_zero_or_an_invented_building(restored_data):
    row = search("Knicks record at MSG 1996-97")
    assert not row["complete"] and any("physical locations" in n for n in row["notes"])
    for q in ("Warriors record at Oracle Arena 1996-97", "Warriors record by arena 1996-97"):
        status, body = run_search("/query", {"query": q})
        assert status == 422 and body["error"] == "missing_evidence"


def test_verified_seasons_require_opt_in_and_disclose_what_is_missing(restored_data):
    q = "biggest comebacks from 2001-02 through 2003-04"
    status, body = run_search("/query", {"query": q})
    assert status == 422 and body["error"] == "missing_evidence"
    board = search("verified " + q)
    assert board["rows"] and not board["complete"]
    assert any("2001-02" in n and "Missing seasons" in n for n in board["notes"])
    assert all(r["game_ids"][0][3:5] in {"02", "03"} for r in board["rows"])


def test_pinned_structured_followup_and_game_drill_use_the_same_evidence(restored_data):
    def post(**payload):
        status, response = run_search("/structured-query", payload)
        assert status == 200, response.get("detail")
        return response

    question = "Lakers record after the All-Star break 2025-26"
    page = post(interpret=question)
    for edit in ("At Crypto.com Arena", "When trailing at halftime"):
        page = post(previous=page["request"], interpret=edit)
    payload = {key: page[key] for key in ("request", "generation")}
    (row,) = post(**payload)["result"]["rows"]
    assert row == only(
        "Lakers record at Staples Center after the All-Star break when trailing at halftime 2025-26"
    )
    (drill,) = post(**payload, drill=0)["result"]["rows"]
    first_halves = {
        r["game_id"].zfill(10): -int(float(r["plus_minus"]))
        for r in records(restored_data, "team_game_period_stats")
        if (r["period_family"], r["period_value"], r["team_abbr"]) == ("half", "first", "LAL")
    }
    assert row["game_ids"] and set(row["game_ids"]) == {g["game_id"] for g in drill["value"]}
    for game in drill["value"]:
        stats = game["stats"]
        assert game["game_date"] >= "2026-02-19" and stats["all_star"] == "after"
        assert stats["arena"] == "Crypto.com Arena"
        assert stats["halftime_deficit"] == first_halves[game["game_id"]] > 0


def test_repeated_opponent_lead_is_the_other_teams_deficit(restored_data):
    led = {
        r["game_id"].zfill(10)
        for r in records(restored_data, "team_game_period_stats")
        if (r["period_family"], r["period_value"], r["team_abbr"], r["opponent_team_abbr"])
        == ("half", "first", "BOS", "CHI")
        and float(r["plus_minus"]) > 0
    }
    row = only("Chicago record against the Celtics when Boston led at halftime 2025-26")
    assert led and set(row["game_ids"]) == led
    assert row["sample"]["wins"] == sum(
        r["wl"] == "W"
        for r in records(restored_data, "team_game_stats")
        if r["team_abbr"] == "CHI" and r["game_id"] in led
    )


def test_complementary_sides_share_only_the_read(restored_data, monkeypatch):
    from nbatools.engine import player_games

    load = player_games.read_games
    calls = []

    def read(*args, **kwargs):
        calls.append(args[0])
        return load(*args, **kwargs)

    monkeypatch.setattr(player_games, "read_games", read)
    row = only("Luka PPG change after the All-Star break 2025-26")
    assert len(calls) == 1
    cells = row["values"]
    assert cells["before.games"] == 42 and cells["after.games"] == 22
    assert cells["difference"] == pytest.approx(764 / 22 - 1379 / 42)


def test_cancellation_does_not_turn_into_a_fictitious_boundary(restored_data):
    valid = {
        g["game_id"].zfill(10)
        for season, first in [("1997-98", "1998-02-10"), ("1999-00", "2000-02-15")]
        for g in records(restored_data, "team_game_stats", season=season)
        if g["team_abbr"] == "LAL" and g["game_date"] >= first
    }
    sample = search("Lakers record after the break from 1997-98 through 1999-00")
    assert any("1998-99" in n and "no All-Star break" in n for n in sample["notes"])
    assert set(sample["rows"][0]["game_ids"]) == valid


def test_current_sites_and_daily_score_state_binding(restored_data):
    live = restored_data / "qualified_slices/2026-27_regular_season"
    if not live.exists():
        pytest.skip("Needs the 2026-27 qualified schedule")
    venues = {
        r["game_id"].zfill(10): r["arena"]
        for r in records(live, "schedule", season="2026-27")
        if r["source_game_status"] == "3"
    }
    expected = {
        g["game_id"].zfill(10)
        for g in records(live, "team_game_stats", season="2026-27")
        if g["team_abbr"] == "NYK" and venues[g["game_id"].zfill(10)] == "Madison Square Garden"
    }
    assert expected == set(only("Knicks record at MSG 2026-27")["game_ids"])
    # Both sides of each final give the same set of games, including
    # the same ties. Stop at the end of the verified daily reference.
    winners = search("Top 5 comebacks from 2026-10-20 through 2026-12-22")
    losses = search("Top 5 blown leads from 2026-10-20 through 2026-12-22")

    def levels(result):
        return {r["game_ids"][0]: r["value"] for r in result["rows"]}

    assert len(levels(winners)) >= 5 and levels(winners) == levels(losses)


def test_outdated_active_competition_is_only_omitted_with_explicit_opt_in(
    restored_data, monkeypatch
):
    from nbatools.data import research

    # Simulate a pre-enrollment generation, even when the test restore is newer.
    monkeypatch.setattr(research, "selected", lambda *_: None)
    data = research.reference()
    games = data["games"]
    block = games["2026-27"]["Regular Season"]
    days = {d: r for d, r in block["days"].items() if d <= "2026-11-01"}
    current = {"Regular Season": dict(block, days=days)}
    reduced = dict(data, games={**games, "2026-27": current})
    monkeypatch.setattr(research, "reference", lambda: reduced)
    question = "biggest comebacks from 2025-26 through 2026-27"
    with request_calendar(date(2026, 12, 25)):
        status, error = run_search("/query", dict(query=question))
    assert status == 422 and error["error"] == "missing_evidence"
    board = search("verified " + question)
    assert not board["complete"] and any("2026-27 omitted" in n for n in board["notes"])
    assert board["rows"] and all(r["game_ids"][0].startswith("00225") for r in board["rows"])


def test_enrolled_missing_observations_cannot_fall_back_to_application_pack(
    restored_data, monkeypatch
):
    from nbatools.data import research
    from nbatools.pipeline.game_renewal import reconcile, slice_target

    live = restored_data / "qualified_slices/2026-27_regular_season"
    if not live.exists():
        pytest.skip("Needs the 2026-27 qualified schedule")
    target = slice_target(restored_data, "2026-27")
    absent = reconcile(target, schedule=None)
    monkeypatch.setattr(
        research, "selected", lambda year, kind: absent if (year, kind) == target.scope else None
    )
    question = "biggest comebacks from 2025-26 through 2026-27"
    with request_calendar(date(2026, 12, 25)):
        for query in (
            question,
            "Biggest halftime comebacks in 2026-27",
            "Knicks record by NBA Cup stage 2026-27",
        ):
            status, error = run_search("/query", {"query": query})
            assert status == 422 and error["error"] == "missing_evidence"
            assert "candidate games" in error["detail"]
    board = search("verified " + question)
    assert not board["complete"] and any("2026-27" in note for note in board["notes"])
    assert board["rows"] and all(r["game_ids"][0].startswith("00225") for r in board["rows"])
    # Neither a mandatory team record nor schedule venues depend on V3.
    teams = list(records(live, "team_game_stats", season="2026-27"))
    expected = {g["game_id"].zfill(10) for g in teams if g["team_abbr"] == "NYK"}
    assert set(only("Knicks record 2026-27")["game_ids"]) == expected
    games = expected & {
        g["game_id"].zfill(10)
        for g in records(live, "schedule", season="2026-27")
        if g["arena"] == "Madison Square Garden"
    }
    assert games and set(only("Knicks record at MSG 2026-27")["game_ids"]) == games

    # A lost venue affects both the positive predicate and its complement.
    game = min(games)
    unknown = absent.games[game].model_copy(update={"arena": None})
    absent = absent.model_copy(update={"games": {**absent.games, game: unknown}})
    for clause in ("at", "away from"):
        answer = search(f"Knicks record {clause} Madison Square Garden 2026-27")
        assert not answer["complete"] and any("physical locations" in n for n in answer["notes"])
    status, error = run_search("/query", {"query": "Knicks record by arena 2026-27"})
    assert status == 422 and error["error"] == "missing_evidence"


def test_score_frequencies_use_full_and_conditional_denominators(restored_data):
    boxes = [
        g
        for g in records(restored_data, "team_game_period_stats")
        if (g["period_family"], g["period_value"]) == ("half", "first")
    ]
    down = [g for g in boxes if float(g["plus_minus"]) <= -10]
    # A period row's WL describes that period. Join to the final to
    # count the actual recoveries, including overtime.
    winners = {
        (g["game_id"], g["team_id"])
        for g in records(restored_data, "team_game_stats")
        if g["wl"] == "W"
    }
    won = [g for g in down if (g["game_id"].zfill(10), g["team_id"]) in winners]

    def check(question, hits, total):
        result = only(question + " 2025-26")["values"]
        assert result["matching_games"] == hits and result["eligible_games"] == total
        assert result["hit_rate"] == pytest.approx(hits / total)

    check("How often were teams down 10+ at halftime", len(down), len(boxes))
    check("How often were teams down 10+ at halftime and still won", len(won), len(boxes))
    check(
        "What percentage of games was a team down 10+ at halftime and won",
        len(won),
        len(boxes) // 2,
    )
    check(
        "What percentage of games were tied at halftime",
        len({g["game_id"] for g in boxes if float(g["plus_minus"]) == 0}),
        len(boxes) // 2,
    )
    rate = only("How often did teams win when down 10+ at halftime 2025-26")
    assert rate["value"] == len(won) / len(down)
    assert rate["sample"]["games"] == len(down)


def test_qualified_on_each_side_requires_the_intersection(restored_data):
    games = defaultdict(lambda: {"before": [], "after": []})
    for r in records(restored_data, "player_game_stats"):
        side = "before" if r["game_date"] <= "2026-02-12" else "after"
        games[r["player_id"]][side].append(r)
    qualified = {
        p
        for p, sides in games.items()
        if all(
            len(sample) >= 10 and sum(int(g["pts"]) for g in sample) >= 25 * len(sample)
            for sample in sides.values()
        )
    }
    phrase = "averaged 25 on both sides of the break min 10 games 2025-26"
    actual = search("Which players " + phrase)
    assert {str(r["keys"]["player"]) for r in actual["rows"]} == qualified
    assert only("How many players " + phrase)["values"]["players"] == len(qualified)
    selected = only("Luka PPG before and after the break min 25 games 2025-26")
    assert len(games[LUKA]["before"]) >= 25 > len(games[LUKA]["after"])
    assert selected["keys"]["all_star"] == "before"
    assert selected["values"]["games"] == len(games[LUKA]["before"])


def test_qualified_roster_averages_against_an_opponent(restored_data):
    scores = defaultdict(list)
    for r in records(restored_data, "player_game_stats"):
        if (r["team_abbr"], r["opponent_team_abbr"]) == ("LAL", "BOS"):
            scores[int(r["player_id"])].append(int(r["pts"]))
    result = search("Which Lakers averaged 20+ points against the Celtics 2025-26?")
    assert {r["player_id"]: r["value"] for r in result["rows"]} == {
        pid: sum(values) / len(values)
        for pid, values in scores.items()
        if sum(values) >= 20 * len(values)
    }


def test_neutral_games_and_championship_campus_use_separate_sources(restored_data):
    declared = {
        r["game_id"]
        for r in records(restored_data, "team_game_stats")
        if r["is_home"] == r["is_away"] == "0"
    }
    neutral = search("Which NBA games were played on neutral courts in 2025-26?")
    assert {r["group"]["game"] for r in neutral["rows"]} == declared
    assert neutral["group_count"] == len(declared)
    seeding = {
        r["game_id"]
        for r in records(restored_data, "team_game_stats", season="2019-20")
        if r["game_date"] >= "2020-07-30"
    }
    assert only("How many games were played in the Orlando bubble?")["value"] == len(seeding)
    finals = {
        r["game_id"]
        for r in records(restored_data, "team_game_stats", "playoffs", "2019-20")
        if r["team_abbr"] == "LAL" and r["game_id"].startswith("004")
    }
    assert set(only("Lakers playoff record in the 2020 bubble")["game_ids"]) == finals
    status, error = run_search("/query", {"query": "NBA games at neutral sites 2019-20"})
    assert status == 422 and error["error"] == "missing_evidence"


def test_international_games_are_not_a_player_or_an_opponent_filter(restored_data):
    ids = {"0022500147", "0022500578", "0022500602"}
    current = only("How many NBA games outside the US and Canada in 2025-26?")
    assert current["value"] == len(ids) and set(current["game_ids"]) == ids
    players = [
        r for r in records(restored_data, "player_game_stats") if r["game_id"] == "0022500602"
    ]
    top = search("Who scored the most points in the London games in 2025-26?")["rows"][0]
    assert top["value"] == max(int(p["pts"]) for p in players)
    assert top["game_ids"] == ["0022500602"]
    assert only("Gilbert Arenas PPG in 2006-07")["player_name"] == "Gilbert Arenas"
    assert only("London Perrantes PPG in 2017-18")["player_name"] == "London Perrantes"


def test_recurring_calendar_and_named_weekday_minimum(restored_data):
    christmas = set()
    for year in range(2018, 2026):
        season = f"{year}-{(year + 1) % 100:02}"
        for r in records(restored_data, "team_game_stats", season=season):
            if r["game_date"].endswith("-12-25") and r["team_abbr"] == "LAL":
                christmas.add(r["game_id"])
    assert (
        set(only("Lakers record on Christmas from 2018-19 through 2025-26")["game_ids"])
        == christmas
    )
    days = defaultdict(list)
    for r in records(restored_data, "team_game_stats"):
        if r["team_abbr"] == "LAL":
            days[date.fromisoformat(r["game_date"]).strftime("%A")].append(r["wl"])
    actual = search("Lakers record by weekday min 12 games 2025-26")["rows"]
    assert {r["keys"]["weekday"]: (r["values"]["wins"], r["values"]["losses"]) for r in actual} == {
        d: (outcomes.count("W"), outcomes.count("L"))
        for d, outcomes in days.items()
        if len(outcomes) >= 12
    }


def test_multiple_checkpoints_use_cumulative_scores_and_final_result(restored_data):
    quarters = defaultdict(dict)
    for r in records(restored_data, "team_game_period_stats"):
        if r["period_family"] == "quarter" and r["team_abbr"] == "GSW":
            quarters[r["game_id"].zfill(10)][int(r["source_end_period"])] = float(r["plus_minus"])
    wins = {
        r["game_id"]
        for r in records(restored_data, "team_game_stats")
        if r["team_abbr"] == "GSW" and r["wl"] == "W"
    }
    expected = {
        g
        for g, delta in quarters.items()
        if g in wins and all(sum(delta[k] for k in range(1, q + 1)) < 0 for q in (1, 2, 3))
    }
    log = only(
        "When did the Warriors win despite trailing after each of the first three quarters in 2025-26?"
    )
    assert expected and set(log["game_ids"]) == expected
    margins = [
        int(r["plus_minus"])
        for r in records(restored_data, "team_game_stats")
        if r["team_abbr"] == "GSW"
    ]
    for label, values in (
        ("margin of victory", [v for v in margins if v > 0]),
        ("margin of defeat", [-v for v in margins if v < 0]),
        ("point differential", margins),
    ):
        assert only(f"Warriors average {label} 2025-26")["value"] == sum(values) / len(values)


def test_reconstructed_lead_supersedes_impossible_summary(restored_data):
    # The original high in the summary fails even the first-quarter bound.
    # Ordered scoring credits and the quarter totals qualify the replacement.
    games = search("Warriors comebacks at Smoothie King Center 2017-18")["rows"]
    assert [(r["sample"]["start_date"], r["value"]) for r in games] == [
        ("2017-12-04", 21),
        ("2017-10-20", 15),
    ]
    assert games[1]["game_ids"] == ["0021700025"]


def test_signed_halftime_margins_records_rates_and_streaks_against_original_halves(restored_data):
    from itertools import groupby

    first_halves = {
        (r["game_id"].zfill(10), r["team_id"]): int(float(r["plus_minus"]))
        for r in records(restored_data, "team_game_period_stats")
        if (r["period_family"], r["period_value"]) == ("half", "first")
    }
    games = defaultdict(list)
    for r in records(restored_data, "team_game_stats"):
        gid, team = r["game_id"], r["team_id"]
        games[int(team)].append((r["game_date"], gid, first_halves[gid, team], r["wl"]))
    winning = {}
    leads = {}
    for team, entries in games.items():
        behind = [wl for _, _, margin, wl in entries if margin < 0]
        if behind.count("W") > behind.count("L"):
            winning[team] = (behind.count("W"), behind.count("L"))
        leads[team] = sum(m > 0 for _, _, m, _ in entries) / len(entries)
    qualified = search("Which teams had a winning record when trailing at halftime 2025-26?")[
        "rows"
    ]
    assert {
        r["keys"]["team"]: (r["values"]["wins"], r["values"]["losses"]) for r in qualified
    } == winning
    leader = search("Which teams led at halftime most often 2025-26?")["rows"][0]
    assert leader["values"]["hit_rate"] == max(leads.values()) == leads[leader["keys"]["team"]]
    margin = search("Highest average halftime point differential 2025-26")["rows"][0]
    assert margin["value"] == max(
        sum(m for _, _, m, _ in rows) / len(rows) for rows in games.values()
    )
    total = only("Celtics total point differential at halftime in 2025-26")
    assert total["value"] == sum(m for _, _, m, _ in games[total["team_id"]])
    row = only("Lakers longest streak of games leading at halftime 2025-26")
    entries = sorted(games[row["team_id"]], reverse=True)
    runs = [
        [g[1] for g in cluster] for led, cluster in groupby(entries, key=lambda r: r[2] > 0) if led
    ]
    assert row["game_ids"] == max(runs, key=len)
    count = only(
        "How many streaks of at least 3 games did the Lakers have leading at halftime 2025-26?"
    )
    assert count["value"] == sum(len(run) >= 3 for run in runs)


def test_comebacks_rank_each_month_by_their_own_checkpoint_with_final_scores(restored_data):
    finals = {
        (r["game_id"], r["team_id"]): (r["game_date"], int(r["pts"]), int(r["plus_minus"]))
        for r in records(restored_data, "team_game_stats")
        if r["wl"] == "W"
    }
    margins = defaultdict(list)
    for r in records(restored_data, "team_game_period_stats"):
        if (r["period_family"], r["period_value"]) != ("half", "first"):
            continue
        key = r["game_id"].zfill(10), r["team_id"]
        if key in finals and (deficit := -int(float(r["plus_minus"]))) > 0:
            day, own, margin = finals[key]
            margins[day[:7]].append((*key, deficit, own, own - margin))
    expected = {
        (gid, int(team), points, own, other)
        for games in margins.values()
        for gid, team, points, own, other in games
        if points == max(g[2] for g in games)
    }
    status, response = run_search(
        "/query", {"query": "Biggest halftime comeback by month 2025-26", "page_size": 50}
    )
    assert status == 200 and response["result"]["complete"]
    actual = {
        (
            r["keys"]["game"],
            r["keys"]["team"],
            r["values"]["halftime_deficit"],
            r["values"]["total_team_pts"],
            r["values"]["total_opp_pts"],
        )
        for r in response["result"]["rows"]
    }
    assert actual == expected


def test_season_milestones_are_distinct_from_counting_people(restored_data):
    qualified = defaultdict(set)
    for season in ("2022-23", "2023-24", "2024-25", "2025-26"):
        scores = defaultdict(int)
        for r in records(restored_data, "player_game_stats", season=season):
            scores[r["player_id"]] += int(r["pts"])
        qualified[season] = {p for p in scores if scores[p] >= 2000}
    stem = "How many players scored 2,000+ points"
    years = "from 2022-23 through 2025-26"
    counts = search(f"{stem} each season {years}?")["rows"]
    assert {r["keys"]["season"]: r["values"]["players"] for r in counts} == {
        key: len(players) for key, players in qualified.items()
    }
    once = only(f"{stem} in a season {years}?")
    assert once["values"]["players"] == len(set.union(*qualified.values()))
    assert once["values"]["players"] < sum(len(players) for players in qualified.values())


def test_provisional_annual_leaderboard_retains_the_uncertain_appearance(restored_data):
    # A rounded zero-minute box can change third place without changing total points.
    games = defaultdict(list)
    for r in records(restored_data, "player_game_stats", season="2022-23"):
        if r["game_date"] > "2023-02-19":
            games[int(r["player_id"])].append(r)
    candidates = {
        p: sum(int(r["pts"]) for r in rows) / len(rows)
        for p, rows in games.items()
        if len(rows) >= 20
    }
    result = search("Top 3 PPG after the break each season from 2021-22 to 2023-24 min 20 games")
    assert not result["complete"]
    (row,) = [
        r
        for r in result["rows"]
        if r["group"]["season"] == "2022-23" and not r["evidence"]["membership_complete"]
    ]
    player = row["player_id"]
    missing = [r for r in games[player] if r["game_id"] not in row["game_ids"]]
    assert len(missing) == 1 and int(missing[0]["pts"]) == float(missing[0]["minutes"]) == 0
    low = candidates[player]
    high = sum(int(r["pts"]) for r in games[player]) / (len(games[player]) - 1)
    assert row["evidence"]["value_ranges"]["avg_pts"] == [low, high]
    assert row["rank"] is None
    assert row["evidence"]["rank_range"] == [
        1 + sum(other > value for other in candidates.values()) for value in (high, low)
    ]


def test_annual_league_shooting_splits_use_total_attempts(restored_data):
    seasons = {"2024-25": "2025-02-16", YEAR: "2026-02-15"}
    shots = defaultdict(lambda: [0, 0])
    for season, day in seasons.items():
        for g in records(restored_data, "team_game_stats", season=season):
            if g["is_home"] != "1":
                continue
            key = (season, "before" if g["game_date"] < day else "after")
            shots[key][0] += int(g["fg3m"])
            shots[key][1] += int(g["fg3a"])
    result = search("League 3P% at home before and after the break each season 2024-25 to 2025-26")
    assert len(result["rows"]) == len(shots) == 4
    for r in result["rows"]:
        made, attempted = shots[r["keys"]["season"], r["keys"]["all_star"]]
        assert r["values"]["fg3m"] == made and r["values"]["fg3a"] == attempted
        assert r["values"]["fg3_pct"] == pytest.approx(made / attempted)


def test_recovery_by_a_named_team_or_in_a_named_teams_games(restored_data):
    finals = {
        g["game_id"]: g["wl"]
        for g in records(restored_data, "team_game_stats")
        if g["team_abbr"] == "CHI"
    }
    wins, losses = set(), set()
    for h in records(restored_data, "team_game_period_stats"):
        gid = h["game_id"].zfill(10)
        if gid not in finals or (h["period_family"], h["period_value"]) != ("half", "first"):
            continue
        if h["team_abbr"] != "CHI":
            continue
        if finals[gid] == "W" and float(h["plus_minus"]) < 0:
            wins.add(gid)
        if finals[gid] == "L" and float(h["plus_minus"]) > 0:
            losses.add(gid)
    assert wins and losses
    recovered = only("How many games did Chicago win after trailing at halftime in 2025-26")
    assert recovered["value"] == len(wins) and set(recovered["game_ids"]) == wins
    either = only("How many Bulls games featured a halftime comeback in 2025-26")
    assert either["value"] == len(wins | losses) and set(either["game_ids"]) == wins | losses
    rate = only("What percentage of Bulls games featured a halftime comeback 2025-26")
    assert rate["values"]["hit_rate"] == pytest.approx(len(wins | losses) / len(finals))
