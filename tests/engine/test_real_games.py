"""Independent proof from raw CSVs. Run with pytest -m needs_data -s."""

import csv
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from pathlib import Path

import pytest

from nbatools.engine import AnalysisRequest, EvidenceUnavailable, PlayerGameRequest, execute

pytestmark = pytest.mark.needs_data
LUKA, MAXEY, JOKIC = 1629029, 1630178, 203999


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


@pytest.fixture(scope="module")
def boxes(restored_data):
    raw = restored_data / "raw"
    file = "2025-26_regular_season.csv"
    finals = {r["game_id"] for r in read(raw / "games" / file) if r["is_final"] == "1"}
    scores = defaultdict(dict)
    for row in read(raw / "team_game_stats" / file):
        teams = scores[row["game_id"]]
        assert row["team_id"] not in teams
        teams[row["team_id"]] = int(row["pts"])
    assert scores.keys() == finals and len(finals) == 1230
    winners = {}
    for game, teams in scores.items():
        assert len(teams) == len(set(teams.values())) == 2
        winners[game] = max(teams, key=teams.get)
    players = list(read(raw / "player_game_stats" / file))
    assert len({(r["game_id"], r["player_id"]) for r in players}) == len(players)
    players.sort(key=lambda r: (r["game_date"], r["game_id"]), reverse=True)
    return players, winners


def reference(boxes, outcome, assists):
    players, winners = boxes
    groups = defaultdict(list)
    for row in players:
        won = winners[row["game_id"]] == row["team_id"]
        if won == (outcome == "W") and int(row["ast"]) >= assists:
            # No rounded-zero appearance can change any of these boards.
            assert float(row["minutes"]) > 0
            groups[int(row["player_id"])].append(row)
    return groups


def check_sample(sample, records, metric):
    total = sum(int(r[metric]) for r in records)
    assert sample.players == len({r["player_id"] for r in records})
    assert sample.performances == len(records)
    assert sample.total == total
    assert sample.average == total / len(records)


def check_row(row, records, metric):
    assert row.game_ids == tuple(r["game_id"] for r in records)
    check_sample(row.sample, records, metric)


def request(**changes):
    fields = dict(
        season="2025-26",
        season_type="Regular Season",
        metric="pts",
        calculation="average",
        steps=[{"wl": "W"}, {"stat": "ast", "min_value": 5}],
        minimum=10,
    )
    return PlayerGameRequest(**(fields | changes))


@pytest.mark.parametrize(
    "outcome,assists,minimum,metric,qualifiers,leader,total,games,average",
    [
        ("W", 5, 10, "pts", 91, LUKA, 1344, 38, 35.37),
        ("W", 6, 10, "pts", 59, LUKA, 1276, 36, 35.44),
        ("W", 5, 10, "ast", 91, JOKIC, 480, 42, 11.43),
        ("L", 5, 15, "reb", 44, JOKIC, 281, 21, 13.38),
    ],
)
def test_entire_board(
    boxes,
    restored_data,
    outcome,
    assists,
    minimum,
    metric,
    qualifiers,
    leader,
    total,
    games,
    average,
):
    groups = reference(boxes, outcome, assists)
    means = {
        pid: Fraction(sum(int(r[metric]) for r in rows), len(rows))
        for pid, rows in groups.items()
        if len(rows) >= minimum
    }
    order = sorted(means, key=lambda pid: (-means[pid], pid))
    ties = Counter(means.values())
    result = execute(
        request(
            steps=[{"wl": outcome}, {"stat": "ast", "min_value": assists}],
            metric=metric,
            minimum=minimum,
            rank="desc",
        )
    )
    assert result.generation == restored_data.name
    assert result.cutoff == date(2026, 4, 12)
    check_sample(result.matched, [r for rows in groups.values() for r in rows], metric)
    check_sample(result.qualified, [r for pid in order for r in groups[pid]], metric)
    assert [r.player_id for r in result.rows] == order
    assert result.group_count == len(order) == qualifiers
    for row in result.rows:
        mean = means[row.player_id]
        check_row(row, groups[row.player_id], metric)
        assert row.value == float(mean)
        assert row.rank == 1 + sum(v > mean for v in means.values())
        assert row.tied == ties[mean]
    first = result.rows[0]
    assert (first.player_id, first.sample.total, first.sample.performances) == (
        leader,
        total,
        games,
    )
    assert round(first.value, 2) == average
    print(outcome, assists, minimum, metric, qualifiers, first.player_name, total, games, average)


def test_shared_sample_across_views(boxes):
    groups = reference(boxes, "W", 5)
    board = execute(request(rank="desc"))
    assert (board.matched.performances, board.matched.players) == (2638, 320)
    limited = execute(request(rank="desc", limit=1))
    assert limited.rows == board.rows[:1] and limited.group_count == 91
    assert limited.matched == board.matched and limited.qualified == board.qualified

    comparison = execute(request(player_ids=[LUKA, MAXEY]))
    assert [row.player_id for row in comparison.rows] == [LUKA, MAXEY]
    for row in comparison.rows:
        ranked = next(r for r in board.rows if r.player_id == row.player_id)
        check_row(row, groups[row.player_id], "pts")
        assert (row.value, row.game_ids, row.sample) == (
            ranked.value,
            ranked.game_ids,
            ranked.sample,
        )
    luka, maxey = comparison.rows
    assert (maxey.sample.performances, maxey.sample.total, round(maxey.value, 2)) == (
        30,
        932,
        31.07,
    )
    for calculation in ("games", "count", "average"):
        result = execute(request(player_ids=[LUKA], calculation=calculation))
        (row,) = result.rows
        assert row.sample == luka.sample == result.qualified == result.matched
        check_row(row, groups[LUKA], "pts")
        if calculation == "games":
            assert [(g.game_id, g.pts, g.ast, g.wl) for g in row.value] == [
                (r["game_id"], int(r["pts"]), int(r["ast"]), "W") for r in groups[LUKA]
            ]
            (short,) = execute(request(player_ids=[LUKA], calculation="games", limit=2)).rows
            assert short.value == row.value[:2] and short.game_ids == row.game_ids
            assert short.sample == row.sample
        else:
            assert row.value == (38 if calculation == "count" else 1344 / 38)

    split = execute(request(player_ids=[LUKA], group_by="player_venue"))
    assert split.qualified == luka.sample
    assert {r.venue: (r.sample.performances, r.sample.total) for r in split.rows} == {
        "home": (20, 709),
        "away": (18, 635),
    }
    for row in split.rows:
        check_row(row, [r for r in groups[LUKA] if r[f"is_{row.venue}"] == "1"], "pts")
        assert row.value == row.sample.average


def test_explicit_measures_from_english_and_replayed_edits_use_the_same_winning_games(boxes):
    """Determine each denominator directly from player credits and the winning team."""
    from nbatools.http.search import run_search

    players, winners = boxes
    appearances = {
        (p["game_id"], p["team_id"])
        for p in players
        if int(p["player_id"]) == 203954 and float(p["minutes"]) > 0
    }
    wins = [
        p
        for p in players
        if int(p["player_id"]) == MAXEY
        and float(p["minutes"]) > 0
        and winners[p["game_id"]] == p["team_id"]
    ]
    suffix = " without Embiid in wins in 2025-26"
    status, start = run_search("/query", {"query": "Maxey total points" + suffix})
    assert status == 200
    base = start["result"]
    assert base["request"]["calculation"] == "total"
    for words, keys in [
        ("assists per game", ["avg_ast"]),
        ("total points and APG", ["total_pts", "avg_ast"]),
        ("total points, PPG, 3P%, FTA/FGA", ["total_pts", "avg_pts", "fg3_pct", "fta_rate"]),
    ]:
        status, direct = run_search("/query", {"query": "Maxey " + words + suffix})
        assert status == 200
        changed = dict(base["request"], metric="ast", calculation="average")
        if len(keys) > 1:
            changed = dict(base["request"], analysis=dict(version="1", measures=keys))
        status, replay = run_search(
            "/structured-query", dict(request=changed, generation=base["generation"])
        )
        assert status == 200
        assert replay["result"]["request"] == direct["result"]["request"]
        for present in (False, True):
            selected = [p for p in wins if ((p["game_id"], p["team_id"]) in appearances) == present]
            totals = {
                k: sum(int(p[k]) for p in selected)
                for k in ("pts", "ast", "fg3m", "fg3a", "fta", "fga")
            }
            n = len(selected)
            expected = dict(
                total_pts=totals["pts"],
                avg_ast=totals["ast"] / n,
                avg_pts=totals["pts"] / n,
                fg3_pct=totals["fg3m"] / totals["fg3a"],
                fta_rate=totals["fta"] / totals["fga"],
            )
            for result in [direct["result"], replay["result"]]:
                side = result["counterpart"] if present else result
                (row,) = side["rows"]
                assert row["sample"]["performances"] == n
                assert set(row["game_ids"]) == {p["game_id"] for p in selected}
                assert row["value"] == expected[keys[0]]
                if len(keys) > 1:
                    assert row["values"] == {k: expected[k] for k in keys}


def test_windows_against_retained_extract():
    fixture = Path(__file__).parents[1] / "fixtures/verified/jokic_2023-24.csv"
    games = list(read(fixture))
    threshold, window = {"stat": "pts", "min_value": 30}, {"last": 10}
    for steps, expected, count, total in [
        ([window, threshold], [r for r in games[-10:] if int(r["pts"]) >= 30], 4, 151),
        ([threshold, window], [r for r in games if int(r["pts"]) >= 30][-10:], 10, 349),
    ]:
        result = execute(
            request(
                season="2023-24", player_ids=[JOKIC], steps=steps, minimum=1, calculation="total"
            )
        )
        (row,) = result.rows
        check_row(row, expected[::-1], "pts")
        assert (row.sample.performances, row.value) == (count, total)
        line = AnalysisRequest(
            season="2023-24",
            season_type="Regular Season",
            player_ids=[JOKIC],
            steps=steps,
            analysis=dict(version="1", measures=["total_pts", "avg_ast", "fg_pct"]),
        )
        (stat_row,) = execute(line).rows
        assert stat_row.game_ids == row.game_ids
        assert stat_row.values["total_pts"] == total
        assert stat_row.values["avg_ast"] == sum(int(g["ast"]) for g in expected) / count
        assert stat_row.values["fg_pct"] == sum(int(g["fgm"]) for g in expected) / sum(
            int(g["fga"]) for g in expected
        )


def test_appearance_evidence(restored_data):
    (kleber,) = execute(
        request(player_ids=[1628467], steps=[], minimum=1, calculation="count")
    ).rows
    assert kleber.value == 43
    assert {"0022500855", "0022501038"} <= set(kleber.game_ids)
    partial = execute(request(steps=[], rank="desc"))
    rotation = restored_data / "raw/rotation_evidence/2025-26_regular_season"
    missing = sum(
        not (rotation / f"{gid}-gamerotation.json").is_file()
        for gid in ["0022500568", "0022500641"]
    )
    assert partial.complete == (missing == 0) and partial.excluded == missing
    if missing:
        assert partial.notes
    assert partial.matched.performances == 26651 - missing
    sums = execute(request(steps=[], minimum=1, rank="desc", calculation="total"))
    assert sums.complete and sums.excluded == missing and sums.rows[0].value == 2143


def test_empty_scope_and_absent_season():
    empty = execute(request(player_ids=[LUKA], steps=[{"stat": "pts", "min_value": 200}]))
    assert empty.matched.performances == 0 and empty.matched.average is None
    assert empty.rows == ()
    with pytest.raises(EvidenceUnavailable):
        execute(request(season="1990-91"))


@pytest.mark.parametrize(
    "player,other,name,partner,metric,outcome",
    [
        (MAXEY, 203954, "Maxey", "Embiid", "pts", None),
        (MAXEY, 203954, "Maxey", "Embiid", "pts", "W"),
        (MAXEY, 203954, "Maxey", "Embiid", "ast", "W"),
        (JOKIC, 1627750, "Nikola Jokic", "Jamal Murray", "reb", "L"),
        (JOKIC, 203932, "Nikola Jokic", "Aaron Gordon", "reb", "L"),
    ],
)
def test_inline_companion(boxes, player, other, name, partner, metric, outcome):
    from nbatools.http.search import run_search

    players, winners = boxes
    rows = [
        r
        for r in players
        if int(r["player_id"]) == player
        and (not outcome or (winners[r["game_id"]] == r["team_id"]) == (outcome == "W"))
    ]
    appearances = {(r["game_id"], r["team_id"]) for r in players if int(r["player_id"]) == other}
    assert all(float(r["minutes"]) > 0 for r in players if int(r["player_id"]) in (player, other))
    unit = {"pts": "PPG", "ast": "APG", "reb": "RPG"}[metric]
    clause = {None: "", "W": " in wins", "L": " in losses"}[outcome]
    text = f"{name} {unit} w/o {partner}{clause} in 2025–26"
    code, body = run_search("/query", {"query": text})
    assert code == 200, body.get("detail")
    result = body["result"]
    observed = set()
    for present, side in enumerate([result, result["counterpart"]]):
        assert side["request"]["player_ids"] == [player]
        expected = [
            r for r in rows if ((r["game_id"], r["team_id"]) in appearances) == bool(present)
        ]
        if not expected:
            assert side["rows"] == [] and side["matched"]["average"] is None
            continue
        (group,) = side["rows"]
        ids = {r["game_id"] for r in expected}
        assert set(group["game_ids"]) == ids and observed.isdisjoint(ids)
        observed.update(ids)
        assert group["value"] == sum(int(r[metric]) for r in expected) / len(ids)
        assert group["line"]["ast"] == sum(int(r["ast"]) for r in expected) / len(ids)
        game = expected[0]["game_id"]
        status, details = run_search(
            "/structured-query",
            {
                "box": dict(
                    game_id=game,
                    season="2025-26",
                    season_type="Regular Season",
                    generation=side["generation"],
                )
            },
        )
        assert status == 200
        assert details["box"]["game_id"] == game
        for team in details["box"]["teams"]:
            actual = {
                p["id"]: p["stats"]["pts"]
                for p in team["players"]
                if p["participation"] == "played"
            }
            assert actual == {
                int(r["player_id"]): int(r["pts"])
                for r in players
                if r["game_id"] == game
                and int(r["team_id"]) == team["id"]
                and float(r["minutes"]) > 0
            }
            assert sum(actual.values()) == team["stats"]["pts"]
            stats = team["stats"]
            assert stats["fg_pct"] == stats["fgm"] / stats["fga"]
            for participant in team["players"]:
                if participant["participation"] == "played":
                    line = participant["stats"]
                    assert line["fg_pct"] == (line["fgm"] / line["fga"] if line["fga"] else None)
    assert observed == {r["game_id"] for r in rows}


def test_adjacent_boxes_keep_separate_team_and_period_credits(boxes, restored_data):
    from nbatools.http.search import run_search

    ids = ["0022500209", "0022500003", "0022500622", "0022500726"]
    request = dict(
        game_id=ids[0],
        nearby=ids[1:],
        season="2025-26",
        season_type="Regular Season",
        generation=restored_data.name,
    )
    code, result = run_search("/structured-query", {"box": request})
    assert code == 200
    games = [result["box"], *result["nearby"]]
    assert [g["game_id"] for g in games] == ids
    for game in games:
        for team in game["teams"]:
            expected = {
                int(r["player_id"]): int(r["pts"])
                for r in boxes[0]
                if r["game_id"] == game["game_id"]
                and int(r["team_id"]) == team["id"]
                and float(r["minutes"]) > 0
            }
            assert expected == {
                row["id"]: row["stats"]["pts"]
                for row in team["players"]
                if row["participation"] == "played"
            }
            assert sum(expected.values()) == team["stats"]["pts"] == sum(team["periods"].values())
    assert all("OT" in t["periods"] for t in games[-1]["teams"])
    incomplete = request | {"nearby": [ids[1], "0022400050"]}
    code, result = run_search("/structured-query", {"box": incomplete})
    assert code == 200 and result["box"] == games[0] and result["nearby"] == games[1:2]


@pytest.mark.parametrize(
    "season,game,extra",
    [("2025-26", "0022500209", False), ("2024-25", "0022400050", True)],
)
def test_box_reports_without_changing_credits(restored_data, season, game, extra):
    from nbatools.http.search import run_search

    raw = restored_data / "raw"
    paths = ["player_game_availability"]
    if extra:
        paths.append("player_game_inactive")
    absent = {
        (int(row["team_id"]), int(row["player_id"]))
        for folder in paths
        for row in read(raw / folder / f"{season}_regular_season.csv")
        if row["game_id"].zfill(10) == game and row["participation_state"] == "did_not_play"
    }
    assert (1610612755, 203954) in absent  # Philadelphia explicitly listed Embiid.
    request = dict(
        game_id=game, season=season, season_type="Regular Season", generation=restored_data.name
    )
    code, original = run_search("/structured-query", {"box": request})
    assert code == 200
    result = original["box"]
    assert result["nonparticipants"]["inactive_available"] == extra
    if extra:
        code, answer = run_search(
            "/structured-query", {"box": request | {"include_inactive": True}}
        )
        assert code == 200
        result = answer["box"]
        assert result["nonparticipants"]["inactive_checked"]
        for before, after in zip(original["box"]["teams"], result["teams"]):
            assert before["stats"] == after["stats"]
            assert before["players"] == [
                p for p in after["players"] if p["participation"] != "did_not_play"
            ]
    assert result["nonparticipants"]["status"] == "listed"
    actual = []
    for team in result["teams"]:
        assert sum(p["stats"].get("pts", 0) for p in team["players"]) == team["stats"]["pts"]
        for player in team["players"]:
            if player["participation"] == "did_not_play":
                actual.append((team["id"], player["id"]))
                assert player["stats"] == {} and player["role"] is None
                if extra or player["id"] == 203954:
                    assert player["listing"] == "inactive"
    assert set(actual) == absent and len(actual) == len(absent)


def test_game_box_retains_side_conflict_without_role_or_credits(restored_data):
    from nbatools.http.search import run_search

    request = dict(
        game_id="0029600070",
        season="1996-97",
        season_type="Regular Season",
        generation=restored_data.name,
    )
    code, result = run_search("/structured-query", {"box": request})
    assert code == 200
    (conflict,) = [p for t in result["box"]["teams"] for p in t["players"] if p["id"] == 36]
    assert conflict["participation"] == "unknown" and conflict["side_disputed"]
    assert conflict["stats"] == {} and conflict["role"] is None


def test_chart_uses_qualifying_dates_before_paging(boxes):
    from nbatools.http.search import run_search

    players, winners = boxes
    teammates = {(p["game_id"], p["team_id"]) for p in players if p["player_id"] == "203954"}

    def sample(present):
        return [
            p
            for p in reversed(players)
            if int(p["player_id"]) == MAXEY
            and winners[p["game_id"]] == p["team_id"]
            and ((p["game_id"], p["team_id"]) in teammates) == present
        ]

    without, with_ = sample(False), sample(True)
    _, body = run_search("/query", {"query": "Maxey PPG w/o Embiid in wins in 2025-26"})
    r = body["result"]
    for k in ("pts", "ast", "reb"):
        assert r["differences"][k] == pytest.approx(
            sum(int(p[k]) for p in without) / len(without)
            - sum(int(p[k]) for p in with_) / len(with_)
        )
    seen = []
    for offset in range(0, len(without), 7):
        code, detail = run_search(
            "/structured-query",
            {
                "request": r["request"],
                "drill": 0,
                "generation": r["generation"],
                "offset": offset,
                "page_size": 7,
            },
        )
        assert code == 200, detail.get("detail")
        for g in detail["result"]["rows"][0]["value"]:
            seen.append(g["game_id"])
            i = next(i for i, p in enumerate(without) if p["game_id"] == g["game_id"])
            for k in ("pts", "ast", "reb"):
                expected = sum(int(p[k]) for p in without[i - 4 : i + 1]) / 5 if i >= 4 else None
                assert g["stats"]["rolling5_" + k] == expected
            observed = g["stats"]
            shot = without[i]
            assert observed["fg_pct"] == int(shot["fgm"]) / int(shot["fga"])
            if i < 4:
                assert observed["rolling5_fg_pct"] is None
                continue
            window = without[i - 4 : i + 1]
            total = {
                k: sum(int(p[k]) for p in window) for k in ("fgm", "fga", "fg3m", "fta", "pts")
            }
            assert observed["rolling5_fg_pct"] == total["fgm"] / total["fga"]
            assert observed["rolling5_fta_rate"] == total["fta"] / total["fga"]
            assert (
                observed["rolling5_efg_pct"] == (total["fgm"] + 0.5 * total["fg3m"]) / total["fga"]
            )
            assert observed["rolling5_ts_pct"] == pytest.approx(
                total["pts"] / (2 * (total["fga"] + 0.44 * total["fta"]))
            )
    assert seen == [p["game_id"] for p in reversed(without)]


def test_exactly_five_assists_in_a_win(boxes):
    from nbatools.interpretation import interpret

    raw = reference(boxes, "W", 5)
    expected = {pid: [r for r in rows if int(r["ast"]) == 5] for pid, rows in raw.items()}
    eligible = {pid: rows for pid, rows in expected.items() if len(rows) >= 10}
    assert len(eligible) == 9
    q, _ = interpret(
        "Who averaged the most points in wins with exactly five assists in 2025–26, minimum 10 such games?"
    )
    actual = execute(q)
    assert [r.player_id for r in actual.rows] == sorted(
        eligible,
        key=lambda pid: (
            -Fraction(sum(int(r["pts"]) for r in eligible[pid]), len(eligible[pid])),
            pid,
        ),
    )
    for row in actual.rows:
        check_row(row, eligible[row.player_id], "pts")


@pytest.mark.parametrize("end", ["2022-23", "2023-24"])
def test_opposing_appearances_keep_every_valid_game_and_its_own_season(restored_data, end):
    from nbatools.http.search import run_search

    pair = [JOKIC, 203954]
    played = {pid: {} for pid in pair}
    for season in ("2020-21", "2021-22", "2022-23", "2023-24"):
        for game in read(
            restored_data / "raw/player_game_stats" / (season + "_regular_season.csv")
        ):
            pid = int(game["player_id"])
            if pid in pair and float(game["minutes"]) > 0:
                played[pid][game["game_id"]] = game
        if season == end:
            break
    both = played[pair[0]].keys() & played[pair[1]].keys()
    assert 1 < len(both) < len(played[pair[1]])
    for gid in both:
        assert played[pair[0]][gid]["team_id"] == played[pair[1]][gid]["opponent_team_id"]
    status, body = run_search(
        "/query",
        {"query": f"Jokic vs Embiid head-to-head PPG APG FG% and FGA from 2020-21 through {end}"},
    )
    assert status == 200
    result = body["result"]
    assert result["complete"] and [row["player_id"] for row in result["rows"]] == pair
    for index, row in enumerate(result["rows"]):
        games = [played[pair[index]][gid] for gid in both]
        sums = {stat: sum(int(g[stat]) for g in games) for stat in ("pts", "ast", "fgm", "fga")}
        assert set(row["game_ids"]) == both and row["sample"]["performances"] == len(both)
        assert row["values"] == {
            "avg_pts": sums["pts"] / len(both),
            "avg_ast": sums["ast"] / len(both),
            "fg_pct": sums["fgm"] / sums["fga"],
            "avg_fga": sums["fga"] / len(both),
        }
        code, drill = run_search(
            "/structured-query",
            dict(request=result["request"], drill=index, generation=result["generation"]),
        )
        assert code == 200
        log = drill["result"]["rows"][0]["value"]
        assert {g["game_id"]: g["stats"]["season"] for g in log} == {
            g["game_id"]: g["season"] for g in games
        }


def test_named_comparisons_with_distinct_denominators_and_minimum(boxes):
    from nbatools.engine.page import Page, answer
    from nbatools.interpretation import interpret

    players, winners = boxes
    ids = (MAXEY, 1628369)
    games = {
        pid: [row for row in players if int(row["player_id"]) == pid and float(row["minutes"]) > 0]
        for pid in ids
    }
    assert [len(games[pid]) for pid in ids] == [70, 16]
    q, _ = interpret("Maxey vs Tatum PPG, APG, MPG and FG% in 2025-26")
    reply = answer(Page(request=q))
    for row, pid in zip(reply["rows"], ids, strict=True):
        selected = games[pid]
        assert set(row["game_ids"]) == {g["game_id"] for g in selected}
        assert row["player_id"] == pid
        for key in ("pts", "ast"):
            assert row["values"]["avg_" + key] == sum(int(g[key]) for g in selected) / len(selected)
        assert row["values"]["fg_pct"] == sum(int(g["fgm"]) for g in selected) / sum(
            int(g["fga"]) for g in selected
        )
        assert row["values"]["avg_minutes"] == pytest.approx(
            sum(float(g["minutes"]) for g in selected) / len(selected), abs=0.01
        )
    comparison = reply["comparison"]
    assert (comparison["first"], comparison["second"]) == ids
    assert comparison["differences"]["avg_pts"] == 1980 / 70 - 348 / 16
    absent = answer(
        Page(request=interpret("Compare Maxey and Tatum PPG in 2025-26, minimum 30 games")[0])
    )
    assert [r["player_id"] for r in absent["rows"]] == [MAXEY] and "comparison" not in absent
    records = answer(Page(request=interpret("Lakers and Celtics win-loss records in 2025-26")[0]))
    for r in records["rows"]:
        victories = sum(team == str(r["team_id"]) for team in winners.values())
        assert r["sample"]["wins"] == victories
        assert r["sample"]["losses"] == 82 - victories
        assert r["value"] == victories / 82


def test_full_line_and_team_splits_from_independent_games(boxes, restored_data):
    from nbatools.http.search import run_search

    players, winners = boxes
    path = restored_data / "raw/team_game_stats/2025-26_regular_season.csv"
    philly = {r["game_id"]: r["team_id"] for r in read(path) if r["team_abbr"] == "PHI"}
    assert len(philly) == 82
    maxey = {p["game_id"]: p for p in players if int(p["player_id"]) == MAXEY}
    embiid = {
        p["game_id"]
        for p in players
        if int(p["player_id"]) == 203954
        and p["team_id"] == philly.get(p["game_id"])
        and float(p["minutes"]) > 0
    }
    assert len(embiid) == 38 and len(maxey) == 70

    def ask(text):
        status, body = run_search("/query", dict(query=text + " in 2025-26"))
        assert status == 200 and body["result"]["complete"]
        return body["result"]

    team = ask("Sixers record without Embiid")
    stats = ask("Maxey stats w/o Embiid")
    totals = ask("How many points total did Maxey score without Embiid?")
    shots = ask("Maxey FG%, TS% and 3P% without Embiid")
    two = ask("Maxey PPG and APG with and without Joel Embiid in wins")
    assert "counterpart" not in two
    gap = ask("Maxey PPG w/o minus w/ Embiid in wins")
    assert gap["request"]["split_difference"] == "without_minus_with"
    assert gap["rows"][0]["group"]["presence"] == "with"
    averages = {}
    for present in (False, True):
        games = {gid for gid in philly if (gid in embiid) == present}
        played = games.intersection(maxey)
        won = {gid for gid in games if winners[gid] == philly[gid]}

        def row(result):
            source = result["counterpart"] if present else result
            assert source["request"]["steps"][0].get("state", "with") == (
                "with" if present else "without"
            )
            return source["rows"][0]

        def total(k):
            return sum(int(maxey[g][k]) for g in played)

        record = row(team)
        assert set(record["game_ids"]) == games and record["value"] == len(won) / len(games)
        assert record["sample"]["losses"] == len(games - won)
        assert set(row(stats)["game_ids"]) == played and len(played) == 35
        assert row(totals)["value"] == total("pts")
        assert row(stats)["values"] == {
            **{
                "avg_" + k: total(k) / len(played)
                for k in ["pts", "ast", "reb", "stl", "blk", "tov"]
            },
            **{k + "_pct": total(k + "m") / total(k + "a") for k in ["fg", "fg3", "ft"]},
        }
        assert row(shots)["values"] == {
            "fg_pct": total("fgm") / total("fga"),
            "fg3_pct": total("fg3m") / total("fg3a"),
            "ts_pct": total("pts") / (2 * (total("fga") + 0.44 * total("fta"))),
        }
        win = next(r for r in two["rows"] if (r["group"]["presence"] == "with") == present)
        assert set(win["game_ids"]) == won & played
        games_won = won & played
        averages[present] = sum(int(maxey[g]["pts"]) for g in games_won) / len(games_won)
        source = gap["rows"][0 if present else 1]
        assert set(source["game_ids"]) == games_won and source["value"] == averages[present]
        assert win["values"] == {
            "avg_" + k: sum(int(maxey[g][k]) for g in won & played) / len(won & played)
            for k in ("pts", "ast")
        }
    assert gap["differences"]["primary"] == averages[True] - averages[False]
    assert totals["differences"]["primary"] == 982 - 998
    assert stats["differences"]["avg_pts"] == 982 / 35 - 998 / 35


def test_league_pool_and_named_team_clock(boxes, restored_data):
    from nbatools.http.search import run_search

    def search(text):
        status, answer = run_search("/query", dict(query=text + " in 2025–26"))
        assert status == 200
        return answer["result"]

    players, winners = boxes
    (row,) = search("What was the league average FG%")["rows"]
    makes = sum(int(p["fgm"]) for p in players)
    attempts = sum(int(p["fga"]) for p in players)
    assert row["value"] == makes / attempts
    assert [row["sample"][k] for k in ("numerator", "denominator")] == [makes, attempts]
    sides = list(read(restored_data / "raw/team_game_stats/2025-26_regular_season.csv"))
    won = [int(r["pts"]) for r in sides if winners[r["game_id"]] == r["team_id"]]
    (row,) = search("League average team points per game in wins")["rows"]
    assert row["value"] == sum(won) / len(won)
    # Team schedule includes missed games. A win rate in the last N
    # appearances takes its window before testing which side won.
    maxey = [r for r in players if int(r["player_id"]) == MAXEY]
    last = maxey[:15]
    (row,) = search("How often did Maxey win in his last 15 games")["rows"]
    assert set(row["game_ids"]) == {r["game_id"] for r in last}
    assert row["value"] == sum(winners[r["game_id"]] == r["team_id"] for r in last) / 15
    schedule = sorted((r["game_date"], r["game_id"]) for r in sides if r["team_abbr"] == "PHI")
    recent = {g for _, g in schedule[-15:]}
    played = [p for p in maxey if p["game_id"] in recent]
    assert 0 < len(played) < 15
    result = search("Maxey PPG in the team's last 15 games")
    (row,) = result["rows"]
    assert row["values"]["avg_pts"] == sum(int(p["pts"]) for p in played) / len(played)


def test_single_analysis_difference_uses_the_requested_key_and_game_sides(boxes):
    from nbatools.http.search import run_search

    players, _ = boxes
    teammate = 1627750
    appearances = {(r["game_id"], r["team_id"]) for r in players if int(r["player_id"]) == teammate}
    assert all(float(r["minutes"]) > 0 for r in players if int(r["player_id"]) in (JOKIC, teammate))
    assists = defaultdict(list)
    for r in players:
        if int(r["player_id"]) == JOKIC:
            present = (r["game_id"], r["team_id"]) in appearances
            assists["with" if present else "without"].append(int(r["ast"]))
    request = dict(
        season="2025-26",
        season_type="Regular Season",
        player_ids=[JOKIC],
        split_by_player=teammate,
        split_difference="without_minus_with",
        analysis={"version": "1", "measures": ["avg_ast"]},
    )
    code, body = run_search("/structured-query", request)
    assert code == 200 and body["result"]["complete"]
    result = body["result"]
    expected = {side: sum(values) / len(values) for side, values in assists.items()}
    assert [r["group"]["presence"] for r in result["rows"]] == ["with", "without"]
    for r in result["rows"]:
        assert r["values"]["avg_ast"] == expected[r["group"]["presence"]]
    assert result["differences"]["avg_ast"] == expected["with"] - expected["without"]
    assert "primary" not in result["differences"]
    assert run_search("/structured-query", result["request"]) == (code, body)


def test_named_splits_use_exact_game_sides_and_label_differences_in_row_order(boxes, restored_data):
    from nbatools.engine.page import Page, answer
    from nbatools.interpretation import translate

    players, winners = boxes
    me = {r["game_id"]: r for r in players if int(r["player_id"]) == MAXEY}
    venues = {
        r["game_id"]: "away" if r["is_away"] == "1" else "home"
        for r in read(restored_data / "raw/team_game_stats/2025-26_regular_season.csv")
        if r["team_abbr"] == "PHI"
    }
    outcomes = {g: "W" if winners[g] == row["team_id"] else "L" for g, row in me.items()}
    for dim, partition in (("venue", venues), ("outcome", outcomes)):
        q = translate(f"Maxey PPG and APG by {dim} in 2025-26")
        result = answer(Page(request=q))
        assert result["complete"] and result["group_count"] == 2
        assert not result.get("counterpart")
        assert not answer(Page(request=q, page_size=1)).get("differences")
        for i, row in enumerate(result["rows"]):
            selected = {g for g in me if partition[g] == row["group"][dim]}
            assert set(row["game_ids"]) == selected
            drill = answer(Page(request=q, drill=i, generation=result["generation"], page_size=50))
            assert {g["game_id"] for g in drill["rows"][0]["value"]} == selected
            for stat in ("pts", "ast", "reb"):
                avg = sum(int(me[g][stat]) for g in selected) / len(selected)
                assert row["line"][stat] == avg
                if stat != "reb":
                    assert row["values"]["avg_" + stat] == avg
        for stat in ("avg_pts", "avg_ast"):
            a, b = [row["values"][stat] for row in result["rows"]]
            assert result["differences"][stat] == a - b


def test_named_study_benchmarks_preserve_full_league_and_exact_appearance_totals(boxes):
    from statistics import median

    from nbatools.http.search import run_search

    players, winners = boxes

    def lookup(text):
        status, body = run_search("/query", dict(query=text + " in 2025-26"))
        assert status == 200 and body["result"]["complete"]
        (row,) = body["result"]["rows"]
        assert row["keys"]["player"] == MAXEY
        return row["values"]

    def fg(rows):
        return Fraction(sum(int(p["fgm"]) for p in rows), sum(int(p["fga"]) for p in rows))

    group = [p for p in players if int(p["player_id"]) == MAXEY]
    won = [p for p in group if p["team_id"] == winners[p["game_id"]]]
    lost = [p for p in group if p["team_id"] != winners[p["game_id"]]]
    scoped = lookup("Tyrese Maxey FG% vs league average")
    assert scoped["sample.fg_pct"] == float(fg(group))
    assert scoped["baseline.average"] == pytest.approx(float(fg(players)))
    assert scoped["baseline.total_fga"] == sum(int(p["fga"]) for p in players)
    assert scoped["delta"] == pytest.approx(float(100 * (fg(group) - fg(players))))
    assert lookup("Maxey FG% change from losses to wins")["difference"] == pytest.approx(
        float(100 * (fg(won) - fg(lost)))
    )
    assert lookup("Maxey percentage change in FG% from losses to wins")[
        "relative"
    ] == pytest.approx(float((fg(won) - fg(lost)) / fg(lost)))
    assert lookup("What was Maxey's median points in wins")["median_pts"] == median(
        int(p["pts"]) for p in won
    )
    scale = lookup("How many assists per 36 did Maxey average")
    assert scale["scaled"] == pytest.approx(
        36 * sum(int(p["ast"]) for p in group) / sum(float(p["minutes"]) for p in group)
    )
    ratio = lookup("Maxey AST/TO")
    assert ratio["ratio"] == sum(int(p["ast"]) for p in group) / sum(int(p["tov"]) for p in group)


def test_opponent_played_versus_listed_absence_from_reports(boxes, restored_data):
    from nbatools.http.search import run_search

    players, _ = boxes
    jokic = {p["game_id"]: p for p in players if int(p["player_id"]) == JOKIC}
    assert all(float(p["minutes"]) > 0 for p in jokic.values())
    reports = read(restored_data / "raw/player_game_availability/2025-26_regular_season.csv")
    games = defaultdict(set)
    for r in reports:
        if int(r["player_id"]) == 201939 and r["game_id"] in jokic:
            assert r["team_id"] != jokic[r["game_id"]]["team_id"]
            games[r["participation_state"]].add(r["game_id"])
    played, out = games["played"], games["did_not_play"]
    assert len(played) == 1 and len(out) == 3 and not played & out
    status, body = run_search(
        "/query",
        dict(
            query="Jokic PPG against Stephen Curry vs games when Stephen Curry was out in 2025-26"
        ),
    )
    assert status == 200 and body["result"]["complete"]
    (row,) = body["result"]["rows"]
    scores = {}
    for key, group in (("played", played), ("out", out)):
        assert row["values"][key + ".games"] == len(group)
        scores[key] = Fraction(sum(int(jokic[g]["pts"]) for g in group), len(group))
        assert row["values"][key + ".avg_pts"] == float(scores[key])
    assert row["values"]["difference"] == float(scores["played"] - scores["out"])


def test_frequency_zero_and_conditional_denominators_including_misses(boxes):
    from nbatools.engine.page import Page, answer
    from nbatools.interpretation import translate

    boxes, winners = boxes
    all_games = {r["game_id"]: r for r in boxes if int(r["player_id"]) == MAXEY}
    assists = {g: r for g, r in all_games.items() if int(r["ast"]) >= 5}
    wins = {g: r for g, r in all_games.items() if winners[g] == r["team_id"]}
    assert len(all_games) == 70 and len(wins) == 38 and 0 < len(assists) < 70
    thirty = {g for g, r in all_games.items() if int(r["pts"]) >= 30}
    assert len(thirty) == 28 and max(int(r["pts"]) for r in all_games.values()) < 60
    for phrase, eligible, hits in (
        ("score 60 or more points", all_games, set()),
        ("score 30+ points", all_games, thirty),
        ("score 30+ in wins", wins, thirty & wins.keys()),
        ("have 30+ points and at least 5 assists", all_games, thirty & assists.keys()),
        ("score 30+ when he had at least 5 assists", assists, thirty & assists.keys()),
    ):
        request = translate(f"How often did Maxey {phrase} in 2025-26?")
        first = answer(Page(request=request))
        assert first["complete"] and first["group_count"] == 1
        assert first["rows"][0]["values"] == dict(
            matching_games=len(hits),
            eligible_games=len(eligible),
            hit_rate=len(hits) / len(eligible),
        )
        records = []
        for start in range(0, len(eligible), 25):
            detail = answer(
                Page(
                    request=request,
                    generation=first["generation"],
                    drill=0,
                    offset=start,
                    page_size=25,
                )
            )
            records.extend(detail["support"]["records"])
        assert len(records) == len(eligible)
        assert {s["game"]["game_id"] for s in records} == eligible.keys()
        assert {s["game"]["game_id"] for s in records if s["context"]["test_matched"]} == hits
        assert all(s["context"]["test_eligible"] == 1 for s in records)


@pytest.mark.parametrize(
    "question,year,metric",
    [
        ("Show all tied holders of the single-game record for steals", "2025-26", "stl"),
        ("Which players tied the single game high for assists", "2024-25", "ast"),
        ("Stephen Curry season high threes", "2024-25", "fg3m"),
    ],
)
def test_each_record_occurrence_across_one_row_pages(restored_data, question, year, metric):
    from nbatools.engine.page import Page, answer
    from nbatools.interpretation import translate

    source = list(read(restored_data / "raw" / "player_game_stats" / f"{year}_regular_season.csv"))
    if "Curry" in question:
        source = [row for row in source if int(row["player_id"]) == 201939]
    high = max(int(row[metric]) for row in source)
    expected = {
        (int(row["player_id"]), row["game_id"]) for row in source if int(row[metric]) == high
    }
    assert len(expected) == 2
    q = translate(f"{question} in {year}")
    a = answer(Page(request=q, page_size=1))
    assert a["has_more"] and a["group_count"] == 2 and a["extra_ties"] == 1
    assert a["qualified_group_count"] > 2
    rest = dict(generation=a["generation"], request=q, page_size=1)
    b = answer(Page(**rest, offset=1))
    assert not b["has_more"]
    found = set()
    for i, page in enumerate((a, b)):
        (r,) = page["rows"]
        assert r["value"] == high and r["rank"] == 1 and r["tied"] == 2
        # Fully qualified single-stat rows have page-level certainty.
        assert page["complete"]
        if proof := r.get("evidence"):
            assert proof["position_complete"] and proof["ties_complete"]
        (game,) = answer(Page(**rest, drill=i))["rows"][0]["value"]
        assert game["game_id"] == r["game_ids"][0]
        found.add((r["player_id"], game["game_id"]))
    assert found == expected
    legacy = answer(Page(request=q.model_copy(update=dict(include_ties=None))))
    assert len(legacy["rows"]) == 1 and not legacy["has_more"] and legacy["group_count"] > 2
