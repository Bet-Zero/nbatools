"""Independent raw season answers including membership, rank, attempts and every game."""

import csv
import json
from collections import defaultdict
from fractions import Fraction

import pytest

from nbatools.engine import AnalysisRequest, PlayerGameRequest, execute
from nbatools.engine.page import Page, answer
from nbatools.interpretation import interpret

pytestmark = pytest.mark.needs_data


def read(root, source, suffix):
    with (root / "raw" / source / (suffix + ".csv")).open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        return list(csv.DictReader(stream))


def total(rows, metric):
    return sum(int(r[metric]) for r in rows)


def ids(rows):
    return tuple(
        r["game_id"]
        for r in sorted(rows, key=lambda r: (r["game_date"], r["game_id"]), reverse=True)
    )


def test_opening_question_from_all_boxes(restored_data):
    players = defaultdict(list)
    for row in read(restored_data, "player_game_stats", "2024-25_regular_season"):
        players[int(row["player_id"])].append(row)
    expected = {}
    for pid, rows in players.items():
        # Even giving every point to the smallest possible eligible sample
        # eliminates low-volume scorers. All remaining rows have known play.
        smallest_sample = max(50, sum(float(r["minutes"]) > 0 for r in rows))
        if len(rows) < 50 or any(
            total(rows, k) < v * smallest_sample for k, v in [("pts", 25), ("reb", 7), ("ast", 7)]
        ):
            continue
        assert all(float(r["minutes"]) > 0 for r in rows)
        if all(total(rows, k) >= v * len(rows) for k, v in [("pts", 25), ("reb", 7), ("ast", 7)]):
            expected[pid] = rows
    assert set(expected) == {203999, 1629029}
    question = "Which players averaged at least 25 points, 7 rebounds and 7 assists over 50 or more regular-season games in 2024–25? Include shooting percentages and turnovers."
    request, _ = interpret(question)
    result = execute(request)
    assert result.complete and result.qualified.performances == 120
    assert [r.player_id for r in result.rows] == sorted(
        expected, key=lambda p: Fraction(total(expected[p], "pts"), len(expected[p])), reverse=True
    )
    for index, row in enumerate(result.rows):
        source = expected[row.player_id]
        assert row.rank == index + 1 and row.game_ids == ids(source)
        assert row.sample.performances == len(source)
        assert row.values == {
            **{"avg_" + k: total(source, k) / len(source) for k in ["pts", "reb", "ast", "tov"]},
            **{
                k + "_pct": total(source, k + "m") / total(source, k + "a")
                for k in ["fg", "fg3", "ft"]
            },
        }
        assert all(
            row.sample.totals[k] == total(source, k)
            for k in ("fgm", "fga", "fg3m", "fg3a", "ftm", "fta")
        )
        for size in [1, 20]:
            page = answer(
                Page(
                    request=request,
                    generation=result.generation,
                    drill=index,
                    offset=0,
                    page_size=size,
                )
            )
            assert page["rows"][0]["game_ids"] == list(ids(source)[:size])
            assert page["rows"][0]["values"] == row.values


def test_peer_leaders_from_raw_unrounded_rebounding_and_shooting(restored_data):
    # Alternate the target, grouping keys, direction and eligibility independently.
    records = read(restored_data, "player_game_stats", "2023-24_regular_season")
    groups = defaultdict(list)
    for r in records:
        if int(r["ast"]) >= 3 or int(r["oreb"]) >= 2:
            groups[int(r["team_id"]), int(r["player_id"])].append(r)
    pools = defaultdict(dict)
    for (team, pid), g in groups.items():
        if len(g) >= 20 and total(g, "fg3a") >= 30 and total(g, "reb") >= 4 * len(g):
            pools[team][pid] = Fraction(total(g, "fg3m"), total(g, "fg3a"))
    expected = []
    for team, players in sorted(pools.items()):
        scores = sorted(players.values())
        for pid, score in sorted(players.items(), key=lambda pair: (pair[1], pair[0])):
            rank = scores.index(score) + 1
            if rank <= 2:
                expected.append((team, pid, rank, scores.count(score), float(score)))
    request = AnalysisRequest(
        season="2023-24",
        season_type="Regular Season",
        rank="asc",
        steps=[
            dict(
                op="or", conditions=[dict(stat="ast", min_value=3), dict(stat="oreb", min_value=2)]
            )
        ],
        group_by=["player", "team"],
        analysis=dict(
            version="1",
            measures=["total_oreb", "avg_reb", "fg3_pct", "total_fg3a", "avg_tov"],
            minimums=[
                dict(by=["player", "team"], stat=k, minimum=v)
                for k, v in [("games", 20), ("fg3a", 30)]
            ],
            having=[dict(column="avg_reb", op="ge", value=4)],
            within=["team"],
            rank_by="fg3_pct",
            top=2,
        ),
    )
    result = execute(request)
    assert result.complete and len(pools) == 30 and len(expected) > 30
    assert [
        (r.team_id, r.player_id, r.rank, r.tied, r.values["fg3_pct"]) for r in result.rows
    ] == expected
    for r in result.rows:
        g = groups[r.team_id, r.player_id]
        assert r.game_ids == ids(g)
        assert r.values["total_oreb"] == total(g, "oreb")
        assert r.values["avg_tov"] == total(g, "tov") / len(g)
        assert r.values["total_fg3a"] == total(g, "fg3a")
    for size in [7, 23]:
        pages = [
            answer(Page(request=request, generation=result.generation, page_size=size, offset=i))
            for i in range(0, result.group_count, size)
        ]
        assert [r["group"] for page in pages for r in page["rows"]] == [
            r.group for r in result.rows
        ]
        assert all(page["qualified_group_count"] == sum(map(len, pools.values())) for page in pages)


def test_team_playoff_road_loss_board_from_final_scores(restored_data):
    raw = read(restored_data, "team_game_stats", "2023-24_playoffs")
    scores = {(r["game_id"], r["team_id"]): int(r["pts"]) for r in raw}
    by_team = defaultdict(list)
    for r in raw:
        if r["game_id"].startswith("005"):
            continue
        if r["is_away"] == "1" and int(r["pts"]) < scores[r["game_id"], r["opponent_team_id"]]:
            by_team[int(r["team_id"])].append(r)
    expected = {k: v for k, v in by_team.items() if len(v) >= 2}
    request, _ = interpret(
        "Rank teams by average assists and total steals in road losses in the 2024 playoffs, minimum 2 games. Include FT% and turnovers."
    )
    result = execute(request)
    assert result.complete and {r.team_id for r in result.rows} == expected.keys()
    scores = sorted((Fraction(total(g, "ast"), len(g)) for g in expected.values()), reverse=True)
    for row in result.rows:
        games = expected[row.team_id]
        assert row.game_ids == ids(games)
        assert row.rank == scores.index(Fraction(total(games, "ast"), len(games))) + 1
        assert row.values == dict(
            avg_ast=total(games, "ast") / len(games),
            total_stl=total(games, "stl"),
            ft_pct=total(games, "ftm") / total(games, "fta"),
            avg_tov=total(games, "tov") / len(games),
        )


def test_march_1997_disputed_appearance(restored_data):
    request = dict(
        season="1996-97",
        season_type="Regular Season",
        metric="pts",
        start_date="1997-02-27",
        end_date="1997-03-02",
        player_ids=[982],
    )
    raw = read(restored_data, "player_game_stats", "1996-97_regular_season")
    assert [
        (r["game_id"], int(r["pts"]))
        for r in raw
        if r["player_id"] == "982"
        and request["start_date"] <= r["game_date"] <= request["end_date"]
    ] == [("0029600806", 12), ("0029600823", 0), ("0029600830", 18)]
    streak = execute(
        PlayerGameRequest(
            **request,
            sequence="longest",
            calculation="count",
            steps=[dict(stat="pts", min_value=10)],
        )
    )
    assert not streak.complete and streak.rows[0].value == 1
    total_points = execute(PlayerGameRequest(**request, calculation="total"))
    assert total_points.rows[0].value == 30 and total_points.complete


def test_scorers_per_team_from_boxes_including_uncertain_zeroes(restored_data):
    players = defaultdict(list)
    for row in read(restored_data, "player_game_stats", "2024-25_regular_season"):
        players[int(row["team_id"]), int(row["player_id"])].append(row)
    by_team = defaultdict(list)
    uncertain = defaultdict(list)
    for (team, pid), g in players.items():
        if len(g) < 20:
            continue
        n = sum(float(row["minutes"]) > 0 for row in g)
        if n < len(g):
            uncertain[team].append(Fraction(total(g, "pts"), max(20, n)))
        else:
            by_team[team].append((Fraction(total(g, "pts"), n), pid))
    expected = []
    for team, values in sorted(by_team.items()):
        ranked = sorted(values, key=lambda item: (-item[0], item[1]))
        cutoff = ranked[2][0]
        assert all(score < cutoff for score in uncertain[team])
        expected.extend((team, pid, float(score)) for score, pid in ranked if score >= cutoff)
    request, _ = interpret(
        "Top 3 players per team by average points in 2024-25 minimum 20 games per team. Include assists and turnovers."
    )
    result = execute(request)
    assert result.complete and result.group_count == 90
    assert [(r.team_id, r.player_id, r.values["avg_pts"]) for r in result.rows] == expected


def test_leading_scorers_in_losses_qualify_and_rank_on_each_club(restored_data):
    season = "2025-26_regular_season"
    sides = read(restored_data, "team_game_stats", season)
    scores = {(s["game_id"], s["team_id"]): int(s["pts"]) for s in sides}
    lost = {
        (s["game_id"], s["team_id"])
        for s in sides
        if int(s["pts"]) < scores[s["game_id"], s["opponent_team_id"]]
    }
    assert len(lost) == 1230
    stints = defaultdict(list)
    for r in read(restored_data, "player_game_stats", season):
        if (r["game_id"], r["team_id"]) in lost:
            stints[int(r["team_id"]), int(r["player_id"])].append(r)
    clubs = defaultdict(list)
    for (club, pid), rows in stints.items():
        if len(rows) >= 5:
            # No possible interpretation of a rounded zero can move a
            # lower scorer into first place. Compare both bounds as fractions.
            minimum = max(5, sum(float(r["minutes"]) > 0 for r in rows))
            points = total(rows, "pts")
            clubs[club].append((Fraction(points, len(rows)), Fraction(points, minimum), pid))
    expected = {}
    for club, values in clubs.items():
        best = max(low for low, _, _ in values)
        for low, high, pid in values:
            assert high < best or low == high == best
            if low == best:
                expected[club, pid] = float(best)
    assert len(clubs) == 30
    q, _ = interpret(
        "Which players had the most points per game in losses, min 5 games, "
        "for each team in 2025-26?"
    )
    result = execute(q)
    assert result.complete and result.group_count == len(expected)
    assert {(r.team_id, r.player_id): r.values["avg_pts"] for r in result.rows} == expected
    for row in result.rows:
        assert row.rank == 1
        assert row.game_ids == ids(stints[row.team_id, row.player_id])


def test_pooled_fg_board_on_mean_attempts_and_group_game_count(restored_data):
    groups = defaultdict(list)
    for row in read(restored_data, "player_game_stats", "2025-26_regular_season"):
        groups[int(row["player_id"])].append(row)

    def key(game):
        return game["game_id"].zfill(10), game["team_id"], game["player_id"], game["game_date"]

    expected = {}
    short_games = {}
    for pid, games in groups.items():
        attempts = total(games, "fga")
        short = sum(float(r["minutes"]) > 0 for r in games)
        if len(games) < 50 or attempts < 10 * max(short, 50):
            continue
        for game in games:
            if not float(game["minutes"]):
                short_games[key(game)] = {}
        if attempts >= 10 * len(games):
            expected[pid] = (Fraction(total(games, "fgm"), attempts), attempts / len(games))
    # Two short appearances are present in both aggregate qualification
    # and row IDs. Check the positive official period clocks independently.
    assert len(short_games) == 2
    for p in read(restored_data, "player_game_period_stats", "2025-26_regular_season"):
        if key(p) in short_games:
            short_games[key(p)][p["period_value"].lower()] = round(60 * float(p["minutes"]))
    for clock in short_games.values():
        assert clock["1"] + clock["2"] == clock["first"]
        assert clock["3"] + clock["4"] == clock["second"]
        assert 0 < clock["first"] + clock["second"] < 60
    request, _ = interpret(
        "Who shot the highest FG% on at least 10 attempts a game and at least 50 games in 2025-26?"
    )
    result = execute(request)
    assert result.complete and len(expected) == result.group_count == 103
    assert {row.player_id for row in result.rows} == expected.keys()
    scores = sorted((rate for rate, _ in expected.values()), reverse=True)
    for row in result.rows:
        rate, volume = expected[row.player_id]
        assert row.game_ids == ids(groups[row.player_id])
        assert row.rank == scores.index(rate) + 1
        assert row.values == {"fg_pct": float(rate), "avg_fga": volume}


@pytest.mark.parametrize("mixed", [False, True])
def test_optional_team_turnover_basis_on_each_generation(restored_data, mixed):
    current = "2026-27_regular_season"
    raw = read(restored_data / "qualified_slices" / current, "team_game_stats", current)
    source = restored_data / "raw/team_turnover_sources" / current / "base.json"
    official = {}
    if source.exists():
        report = json.loads(source.read_bytes())["resultSets"][0]
        for record in report["rowSet"]:
            item = dict(zip(report["headers"], record, strict=True))
            official[item["GAME_ID"], item["TEAM_ID"]] = item["TOV"]
        assert all((r["game_id"], int(r["team_id"])) in official for r in raw)
    if mixed:
        raw += read(restored_data, "team_game_stats", "2025-26_regular_season")
    groups = defaultdict(list)
    for r in raw:
        groups[int(r["team_id"])].append(r)
    settings = dict(
        season="2025-26" if mixed else "2026-27",
        end_season="2026-27",
        season_type="Regular Season",
        subject="team",
        rank="desc",
    )
    line = dict(version="1", measures=["total_tov", "avg_pts", "fg_pct"], rank_by="avg_pts")
    result = execute(AnalysisRequest(**settings, analysis=line))
    assert result.complete and result.matched.performances == len(raw)
    assert {r.team_id for r in result.rows} == groups.keys()
    expected_scores = sorted(
        [Fraction(total(g, "pts"), len(g)) for g in groups.values()], reverse=True
    )
    for row in result.rows:
        g = groups[row.team_id]
        assert row.game_ids == ids(g)
        assert row.rank == expected_scores.index(Fraction(total(g, "pts"), len(g))) + 1
        assert row.values["avg_pts"] == total(g, "pts") / len(g)
        assert row.values["fg_pct"] == total(g, "fgm") / total(g, "fga")
        if not official:
            assert row.values["total_tov"] is None and row.missing == ("total_tov",)
        elif mixed:
            assert row.values["total_tov"] == total(g, "tov")
        else:
            assert row.values["total_tov"] == sum(official[r["game_id"], row.team_id] for r in g)
    if not official:
        assert any("unavailable" in n for n in result.notes)
        required = line | dict(having=[dict(column="total_tov", op="ge", value=1)])
        partial = execute(AnalysisRequest(**settings, analysis=required))
        assert not partial.complete and not partial.rows
    else:
        basis = "player credits" if mixed else "team-only turnovers"
        assert any(basis in n for n in result.notes)


def test_team_record_when_either_player_meets_a_threshold_is_not_player_weighted(restored_data):
    season = "2023-24_regular_season"
    team, players = 1610612743, [203999, 1627750]
    hits = [
        r["game_id"]
        for r in read(restored_data, "player_game_stats", season)
        if int(r["team_id"]) == team and int(r["player_id"]) in players and int(r["pts"]) >= 20
    ]
    played = set(hits)
    assert len(hits) > len(played) >= 50
    raw = read(restored_data, "team_game_stats", season)
    scores = {(r["game_id"], r["team_id"]): int(r["pts"]) for r in raw}
    groups = defaultdict(list)
    for row in raw:
        if int(row["team_id"]) == team and row["game_id"] in played:
            groups["home" if row["is_home"] == "1" else "away"].append(row)
    expected = {}
    for venue, games in groups.items():
        margins = [int(r["pts"]) - scores[r["game_id"], r["opponent_team_id"]] for r in games]
        wins = sum(m > 0 for m in margins)
        expected[venue] = dict(
            win_pct=wins / len(games),
            wins=wins,
            losses=len(games) - wins,
            avg_plus_minus=sum(margins) / len(games),
            avg_ast=total(games, "ast") / len(games),
            total_fta=total(games, "fta"),
        )
    request = AnalysisRequest(
        season="2023-24",
        season_type="Regular Season",
        subject="team",
        team_ids=[team],
        group_by=["team", "venue"],
        rank="desc",
        steps=[
            dict(
                op="or",
                conditions=[
                    dict(player_id=pid, conditions=[dict(stat="pts", min_value=20)])
                    for pid in players
                ],
            )
        ],
        analysis=dict(
            version="1",
            measures=list(expected["home"]),
            minimums=[dict(by=["team"], stat="games", minimum=50)],
            rank_by="win_pct",
            within=["team"],
        ),
    )
    result = execute(request)
    assert result.complete and result.qualified.games == len(played)
    assert result.qualified.performances == len(played)
    order = sorted(expected, key=lambda k: -expected[k]["win_pct"])
    assert [r.venue for r in result.rows] == order
    for row in result.rows:
        games = groups[row.venue]
        assert row.game_ids == ids(games) and row.values == expected[row.venue]
        assert row.rate_inputs["win_pct"] == (row.values["wins"], len(games))
        assert row.sample.games == len(games) < 50
    detail = answer(Page(request=request, generation=result.generation, drill=0))
    for game in detail["rows"][0]["value"]:
        assert [p["player_id"] for p in game["participants"]] == players
        assert any((p["stats"].get("pts") or 0) >= 20 for p in game["participants"])


def test_disputed_shot_at_the_cutoff_preserves_other_ranks_and_page_order(restored_data):
    boxes = read(restored_data, "player_game_stats", "2002-03_regular_season")
    slater = [r for r in boxes if r["player_id"] == "1073"]
    known = [r for r in slater if float(r["minutes"]) > 0]
    battie = [r for r in boxes if r["player_id"] == "1499"]
    assert len(known) == 25 and len(battie) == 67
    assert set(ids(slater)) - set(ids(known)) == {"0020200158"}
    rates = [Fraction(total(g, "fgm"), total(g, "fga")) for g in (known, battie, slater)]
    assert rates == [Fraction(26, 49), Fraction(199, 369), Fraction(27, 50)]
    assert rates[0] < rates[1] < rates[2] < Fraction(237, 438)  # ninth place
    request, _ = interpret("Top 10 players by FG% in 2002–03, minimum 20 games.")
    result = execute(request)
    assert not result.complete and not result.membership_complete and not result.rank_complete
    assert result.group_count == 10 and result.possible_entrants == ("Reggie Slater",)
    assert [r.rank for r in result.rows] == [*range(1, 10), None]
    row = result.rows[-1]
    assert row.player_id == 1499 and row.game_ids == ids(battie)
    assert row.values["fg_pct"] == float(rates[1])
    assert row.evidence.eligibility_complete and not row.evidence.membership_complete
    assert row.evidence.rank_range == (10, 11)
    assert result.rows[-2].rate_inputs["fg_pct"] == (237, 438)
    longer, _ = interpret(
        "Top 150 players by FG% with PPG, RPG, APG and plus-minus in 2002-03 minimum 20 games"
    )
    uncertain = next(x for x in execute(longer).rows if x.player_id == 1073)
    assert uncertain.evidence.rate_ranges["fg_pct"] == ((26, 27), (49, 50))
    assert uncertain.evidence.value_ranges["fg_pct"] == (float(rates[0]), float(rates[-1]))
    page = answer(Page(request=request, generation=result.generation, offset=7, page_size=7))
    assert not page["has_more"] and page["group_count"] == 10
    assert [r["evidence"]["verified_rank"] for r in page["rows"]] == [8, 9, 10]
    drill = answer(Page(request=request, generation=result.generation, drill=9, page_size=7))
    assert drill["rows"][0]["evidence"] == page["rows"][-1]["evidence"]
    assert drill["rows"][0]["game_ids"] == list(ids(battie)[:7])


def test_unresolved_miss_changes_the_score_but_not_any_position(restored_data):
    raw = read(restored_data, "player_game_stats", "2008-09_regular_season")
    oberto = [r for r in raw if r["player_id"] == "101177"]
    verified = [r for r in oberto if float(r["minutes"]) > 0]
    assert [r["game_id"] for r in oberto if float(r["minutes"]) == 0 and int(r["fga"])] == [
        "0020800951"
    ]
    high, low = [Fraction(total(g, "fgm"), total(g, "fga")) for g in (verified, oberto)]
    assert (
        Fraction(21, 36) < low == Fraction(61, 104) < high == Fraction(61, 103) < Fraction(97, 163)
    )
    request, _ = interpret("Top 10 FG%, minimum 20 games in 2008–09")
    result = execute(request)
    assert not result.complete and result.rank_complete and result.membership_complete
    assert [r.rank for r in result.rows] == list(range(1, 11))
    assert [r.rate_inputs["fg_pct"] for r in result.rows[-3:]] == [(97, 163), (61, 103), (21, 36)]
    ninth = result.rows[8]
    assert ninth.player_id == 101177 and ninth.game_ids == ids(verified)
    assert ninth.evidence.uncertain_measures == ("fg_pct",)
    assert ninth.evidence.rate_ranges == {"fg_pct": (None, (103, 104))}
    assert ninth.evidence.value_ranges == {"fg_pct": (float(low), float(high))}


def test_real_cutoff_tie_and_attempt_minimum_from_source_boxes(restored_data):
    request, _ = interpret("Top 10 FG%, minimum 20 games in 2005–06")
    result = execute(request)
    assert result.complete and result.extra_ties == 1 and result.group_count == 11
    raw = read(restored_data, "player_game_stats", "2005-06_regular_season")
    assert [r.player_id for r in result.rows[-2:]] == [689, 2365]
    for row in result.rows[-2:]:
        games = [r for r in raw if int(r["player_id"]) == row.player_id]
        assert Fraction(total(games, "fgm"), total(games, "fga")) == Fraction(4, 7)
        assert row.game_ids == ids(games) and row.rank == 10 and row.tied == 2
    # Even admitting all disputed shots and no extra attempted misses
    # cannot bring another player into the top five.
    players = defaultdict(list)
    for r in read(restored_data, "player_game_stats", "2023-24_regular_season"):
        players[int(r["player_id"])].append(r)
    scores = {}
    upper = {}
    for pid, rows in players.items():
        if total(rows, "fga") < 500:
            continue
        verified = [r for r in rows if float(r["minutes"]) > 0]
        denominator = 50 * max(500, total(verified, "fga")) + 22 * total(verified, "fta")
        upper[pid] = Fraction(25 * total(rows, "pts"), denominator)
        if len(verified) == len(rows):
            scores[pid] = upper[pid]
    expected = sorted(scores, key=scores.get, reverse=True)[:5]
    assert all(v < scores[expected[-1]] for p, v in upper.items() if p not in expected)
    request, _ = interpret("Top 5 by true shooting in 2023–24, minimum 500 FGA")
    result = execute(request)
    assert result.complete and result.group_count == 5 and result.qualified_group_count == 174
    assert [r.player_id for r in result.rows] == expected
    for rank, row in enumerate(result.rows, 1):
        assert row.rank == rank and row.values["ts_pct"] == float(scores[row.player_id])
        assert row.game_ids == ids(players[row.player_id])


def test_points_board_scope_persists_across_pages_and_separates_wider_eligibility(restored_data):
    question = "top 10 points per game in 2023-24 minimum 20 games"
    request, _ = interpret(question)
    data = read(restored_data, "player_game_stats", "2023-24_regular_season")
    grouped = defaultdict(list)
    for game in data:
        grouped[int(game["player_id"])].append(game)
    strong = []
    for pid, games in grouped.items():
        if len(games) < 20:
            continue
        floor = max(20, sum(float(g["minutes"]) > 0 for g in games))
        upper = Fraction(total(games, "pts"), floor)
        if upper >= 26:
            assert floor == len(games)
            strong.append((upper, pid, ids(games)))
    target = sorted(strong, reverse=True)[:10]
    assert len(target) == 10
    for search in [
        request,
        PlayerGameRequest(
            season="2023-24",
            season_type="Regular Season",
            metric="pts",
            calculation="average",
            rank="desc",
            limit=10,
            minimum=20,
        ),
    ]:
        rows = []
        for start in range(0, 10, 3):
            page = answer(
                Page(request=search, generation=restored_data.name, offset=start, page_size=3)
            )
            assert "qualification" in page["population_note"].lower()
            assert all(
                "possible additions" not in n.lower() and "provisional" not in n.lower()
                for n in page["notes"]
            )
            if isinstance(search, AnalysisRequest):
                assert page["complete"] and page["group_count"] == 10
                assert page["additional_possible_groups"] == 0
            else:
                assert (
                    not page["complete"] and page["display_complete"] and page["group_count"] > 10
                )
            rows.extend(page["rows"])
        assert [(r["value"], r["player_id"], tuple(r["game_ids"])) for r in rows] == [
            (float(v), p, g) for v, p, g in target
        ]


def test_road_stat_line_floors_and_assist_rank_from_away_boxes(restored_data):
    road = defaultdict(list)
    for row in read(restored_data, "player_game_stats", "2024-25_regular_season"):
        if row["is_away"] == "1":
            road[int(row["player_id"])].append(row)
    assert max(map(len, road.values())) < 50
    expected = {}
    for pid, rows in road.items():
        floor = max(20, sum(float(r["minutes"]) > 0 for r in rows))
        if len(rows) < 20 or any(
            total(rows, k) < v * floor for k, v in [("pts", 25), ("ast", 7), ("reb", 7)]
        ):
            continue
        assert all(float(r["minutes"]) > 0 for r in rows)
        expected[pid] = rows
    order = sorted(
        expected, key=lambda p: Fraction(total(expected[p], "ast"), len(expected[p])), reverse=True
    )
    assert order == [203999, 1629029]
    for minimum in [50, 20]:
        question = (
            f"Which players averaged at least 25 points, 7 rebounds and 7 assists in {minimum} "
            "or more regular-season road games in 2024–25? Include shooting percentages and "
            "turnovers. Rank by APG."
        )
        result = execute(interpret(question)[0])
        assert result.complete
        assert [r.player_id for r in result.rows] == ([] if minimum == 50 else order)
        for i, row in enumerate(result.rows):
            source = expected[row.player_id]
            assert row.rank == i + 1 and row.game_ids == ids(source)
            assert row.values["avg_ast"] == total(source, "ast") / len(source)
            assert row.values["avg_tov"] == total(source, "tov") / len(source)
            for stat in ("fg", "fg3", "ft"):
                assert row.values[stat + "_pct"] == total(source, stat + "m") / total(
                    source, stat + "a"
                )
