"""Compare displayed results and supporting IDs to independently read raw tables."""

import csv
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import median, pstdev

import pytest

from nbatools.engine.page import Page, answer
from nbatools.interpretation import interpret

pytestmark = pytest.mark.needs_data


def raw(root, table, season="2023-24", kind="regular_season"):
    with Path(root, "raw", table, f"{season}_{kind}.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        yield from csv.DictReader(f)


def total(rows, key):
    return sum(int(r[key]) for r in rows)


def test_parenthesized_player_averages_and_explicit_game_floor(restored_data):
    games = defaultdict(list)
    for r in raw(restored_data, "player_game_stats", "2025-26"):
        games[int(r["player_id"])].append(r)
    left, right, either = set(), set(), set()
    for pid, rows in games.items():
        if len(rows) < 50:
            continue
        short = max(50, sum(float(r["minutes"]) > 0 for r in rows))
        pts, reb = total(rows, "pts"), total(rows, "reb")
        if pts < 25 * short and reb < 10 * short:
            continue
        assert len(rows) == short and total(rows, "fga") > 0
        scores, boards = pts >= 25 * len(rows), reb >= 10 * len(rows)
        shooting = total(rows, "fgm") * 2 >= total(rows, "fga")
        if scores or (boards and shooting):
            left.add(pid)
        if (scores or boards) and shooting:
            right.add(pid)
        if scores or boards:
            either.add(pid)
    assert len(right) == 9 and len(left) == 17 and len(either) == 19
    assert right < left < either
    for clause, expected in (
        ("25+ points or 10+ rebounds and 50%+ FG%", left),
        ("(25+ points or 10+ rebounds) and at least 50% FG%", right),
        ("at least 25 PPG or at least 10 RPG", either),
    ):
        request, _ = interpret(f"Who averaged {clause} in at least 50 games in 2025-26?")
        result = answer(Page(request=request, page_size=25))
        assert result["complete"]
        assert {r["keys"]["player"] for r in result["rows"]} == expected
        for row in result["rows"]:
            rows = games[row["keys"]["player"]]
            assert row["values"]["games"] == len(rows)
            assert row["values"]["avg_pts"] == total(rows, "pts") / len(rows)
            assert row["values"]["avg_reb"] == total(rows, "reb") / len(rows)


def ids(rows):
    return [
        r["game_id"]
        for r in sorted(rows, key=lambda r: (r["game_date"], r["game_id"]), reverse=True)
    ]


def test_comparison_top_five_and_both_denominators_from_original_records(restored_data):
    # Even treating every rounded zero as optional gives disjoint ranges
    # for the first five. All uncertain boxes there have no shot attempts.
    groups = defaultdict(lambda: [[], []])
    for idx, kind in enumerate(["regular_season", "playoffs"]):
        for row in raw(restored_data, "player_game_stats", kind=kind):
            groups[int(row["player_id"])][idx].append(row)
    bounds = {}
    for pid, (a, b) in groups.items():
        if len(a) < 50 or len(b) < 10:
            continue
        assert all(
            float(r["minutes"]) > 0 or all(int(r[k]) == 0 for k in ("pts", "fga", "fgm"))
            for r in a + b
        )
        if (
            not total(a, "fga")
            or not total(b, "fga")
            or Fraction(total(b, "fgm"), total(b, "fga"))
            < Fraction(total(a, "fgm"), total(a, "fga"))
        ):
            continue
        short_a = max(50, sum(float(r["minutes"]) > 0 for r in a))
        short_b = max(10, sum(float(r["minutes"]) > 0 for r in b))
        low = Fraction(total(b, "pts"), len(b)) - Fraction(total(a, "pts"), short_a)
        high = Fraction(total(b, "pts"), short_b) - Fraction(total(a, "pts"), len(a))
        if high > 0:
            bounds[pid] = low, high
    strongest = sorted(bounds, key=lambda p: bounds[p][1], reverse=True)
    for p, q in zip(strongest[:5], strongest[1:6]):
        assert bounds[p][0] > bounds[q][1]
    request, _ = interpret(
        "Top 5 increases in points per game from regular season to playoffs in 2023-24 minimum 50 regular season games and 10 playoff games without a drop in FG%"
    )
    result = answer(Page(request=request))
    assert result["rank_complete"] and result["membership_complete"] and not result["complete"]
    assert [r["keys"]["player"] for r in result["rows"]] == strongest[:5]
    page = dict(request=request, generation=restored_data.name, page_size=50)
    for i, row in enumerate(result["rows"]):
        pid = strongest[i]
        a, b = groups[pid]
        assert row["rank"] == i + 1
        if bounds[pid][0] != bounds[pid][1]:
            assert row["values"]["gain"] is None
            assert row["evidence"]["value_ranges"]["gain"] == list(map(float, bounds[pid]))
        else:
            assert row["values"]["gain"] == float(bounds[pid][0])
        records = []
        for offset in [0, 50]:
            records.extend(answer(Page(**page, offset=offset, drill=i))["support"]["records"])
        for side, sample in [("regular", a), ("post", b)]:
            assert row["rate_inputs"][side + ".fg_pct"] == [
                total(sample, "fgm"),
                total(sample, "fga"),
            ]
            played = [r for r in sample if float(r["minutes"]) > 0]
            k = side + ".games"
            if len(played) == len(sample):
                assert row["values"][k] == len(played)
            else:
                assert row["values"][k] is None
                assert row["evidence"]["value_ranges"][k] == [len(played), len(sample)]
            assert [x["game"]["game_id"] for x in records if x["stage"] == side] == ids(played)


def test_unfamiliar_independent_opponent_comparison_on_team_boxes(restored_data):
    # Away games only. Compare free throw volume per field goal attempt
    # with an independent season, using a distinct total attempt qualification.
    data = {}
    samples = []
    for name, season in [("first", "2021-22"), ("next", "2023-24")]:
        teams = defaultdict(list)
        for g in raw(restored_data, "team_game_stats", season):
            if g["is_away"] == "1" and int(g["reb"]) >= 40:
                teams[int(g["team_id"])].append(g)
        data[name] = {
            k: Fraction(total(rows, "fta"), total(rows, "fga"))
            for k, rows in teams.items()
            if total(rows, "fga") >= 1400
        }
        samples.append(
            dict(
                name=name,
                kind="games",
                season=season,
                season_type="Regular Season",
                subject="team",
                steps=[dict(venue="away"), dict(stat="reb", min_value=40)],
                measures=["fta_rate", "total_fga"],
                minimums=[dict(stat="fga", minimum=1400, by=["team"])],
            )
        )
    samples.append(
        dict(
            name="contrast",
            kind="match",
            left="first",
            right="next",
            on=["team"],
            compute=[dict(id="relative", op="change", args=["next.fta_rate", "first.fta_rate"])],
            rank=dict(column="relative", order="asc", percentile=True),
        )
    )
    expected = {k: v / data["first"][k] - 1 for k, v in data["next"].items() if k in data["first"]}
    result = answer(Page(request=dict(version="2", stages=samples), page_size=50))
    assert result["complete"] and len(expected) == len(result["rows"]) > 10
    for row in result["rows"]:
        delta = expected[row["keys"]["team"]]
        assert row["values"]["relative"] == float(delta)
        assert row["rank"] == 1 + sum(v < delta for v in expected.values())
        assert row["values"]["percentile"] == pytest.approx(
            sum((v > delta) + 0.5 * (v == delta) for v in expected.values()) / len(expected)
        )


@pytest.mark.parametrize("gp,ppg,expected", [(50, 20, 43), (40, 24, 19)])
def test_consistency_percentiles_use_the_whole_qualified_population(
    restored_data, gp, ppg, expected
):
    games = defaultdict(list)
    for row in raw(restored_data, "player_game_stats"):
        games[int(row["player_id"])].append(row)
    scores = {}
    for player, rows in games.items():
        assured = sum(float(r["minutes"]) > 0 for r in rows)
        if len(rows) < gp or total(rows, "pts") < ppg * assured:
            continue
        assert assured == len(rows)
        scores[player] = [int(r["pts"]) for r in rows]
    spreads = {key: pstdev(points) for key, points in scores.items()}
    query, _ = interpret(
        f"Which {ppg} PPG scorers were most consistent in 2023–24? "
        f"Show standard deviation, median points and percentiles with at least {gp} games."
    )
    page = dict(request=query, generation=restored_data.name)
    shown = []
    for offset in range(0, expected, 17):
        result = answer(Page(**page, page_size=17, offset=offset))
        assert result["complete"] and result["group_count"] == len(scores) == expected
        shown.extend(result["rows"])
    assert {r["keys"]["player"] for r in shown} == set(scores)
    for row in shown:
        player = row["keys"]["player"]
        values, points, spread = row["values"], scores[player], spreads[player]
        assert values["games"] == len(points)
        assert values["avg_pts"] == sum(points) / len(points)
        assert values["median_pts"] == median(points)
        assert values["sd_pts"] == pytest.approx(spread)
        assert row["rank"] == 1 + sum(v < spread for v in spreads.values())
        assert values["percentile"] == pytest.approx(
            sum((v > spread) + 0.5 * (v == spread) for v in spreads.values()) / len(scores)
        )
    leader = games[shown[0]["keys"]["player"]]
    records = []
    for offset in range(0, len(leader), 50):
        records += answer(Page(**page, page_size=50, drill=0, offset=offset))["support"]["records"]
    assert [item["game"]["game_id"] for item in records] == ids(leader)


def test_grid_floor_precedes_rest_bands_and_outcome_subtotals(restored_data):
    # Compare each side's last game date before tipoff. An opener on
    # either side has no comparable rest and needs a separate cell.
    dates, previous, outcome = {}, {}, {}
    for row in _chronological(raw(restored_data, "team_game_stats")):
        key = row["game_id"], row["team_id"]
        previous[key] = dates.get(row["team_id"])
        dates[row["team_id"]] = row["game_date"]
        outcome[key] = row["wl"]
    games = defaultdict(list)
    for row in raw(restored_data, "player_game_stats"):
        games[int(row["player_id"])].append(row)
    player, below = 1629628, 203954
    assert len(games[player]) == 58 and len(games[below]) < 50
    assert all(float(row["minutes"]) > 0 for row in games[player])
    cells = defaultdict(list)
    for row in games[player]:
        key = row["game_id"], row["team_id"]
        a, b = previous[key], previous[row["game_id"], row["opponent_team_id"]]
        band = "Unknown" if not a or not b else "≥ 1" if a < b else "< 0" if a > b else "0 to < 1"
        for label in [band, "All"]:
            cells[outcome[key], label].append(row)
    assert (len(cells["W", "All"]), len(cells["L", "All"])) == (26, 32)
    q, _ = interpret(
        "Break down PPG and FG% by rest advantage and wins or losses, including subtotals, "
        "minimum 50 games in 2023–24"
    )
    body = q.model_dump(mode="json", exclude_defaults=True)
    body["stages"][0]["player_ids"] = [player, below]
    page = dict(request=body, generation=restored_data.name, page_size=50)
    result = answer(Page(**page))
    assert result["complete"] and len(result["rows"]) == len(cells) == 9
    for i, row in enumerate(result["rows"]):
        keys = row["keys"]
        assert keys["player"] == player
        sample = cells.pop((keys["outcome"], keys["rest_band"]))
        assert row["values"]["games"] == len(sample)
        assert row["values"]["avg_pts"] == total(sample, "pts") / len(sample)
        assert row["values"]["fg_pct"] == total(sample, "fgm") / total(sample, "fga")
        support = answer(Page(**page, drill=i))["support"]["records"]
        assert [item["game"]["game_id"] for item in support] == ids(sample)
    assert not cells


def _chronological(rows):
    return sorted(rows, key=lambda r: (r["game_date"], r["game_id"]))


def test_clocks_ages_and_original_ordinals(restored_data):
    pid = "203999"
    roster = restored_data / "raw" / "rosters" / "2015-16.csv"
    with roster.open(encoding="utf-8-sig", newline="") as stream:
        rookie = next(x for x in csv.DictReader(stream) if x["player_id"] == pid)
    assert rookie["experience_years"] == "0" and rookie["birth_date"] == "1995-02-19"
    history = _chronological(
        r
        for season in ("2015-16", "2016-17")
        for r in raw(restored_data, "player_game_stats", season)
        if r["player_id"] == pid
    )
    assert all(float(x["minutes"]) > 0 for x in history[:100])
    selected = [r for r in history[:100] if r["game_date"] < "2016-02-19"]
    assert (len(selected), total(selected, "pts")) == (52, 493)
    q, _ = interpret(
        "Points in Nikola Jokic's first 100 career appearances before age 21 from 2015-16 through 2016-17"
    )

    def inspect(q, offset=0):
        return answer(
            Page(request=q, generation=restored_data.name, drill=0, offset=offset, page_size=50)
        )

    data = inspect(q)
    records = data["support"]["records"] + inspect(q, 50)["support"]["records"]
    assert [x["game"]["game_id"] for x in records] == ids(selected)
    assert [x["context"]["ordinal"] for x in records] == list(range(52, 0, -1))
    assert (
        data["rows"][0]["values"]["slots"] == 100 and data["rows"][0]["values"]["total_pts"] == 493
    )

    denver = _chronological(
        x for x in raw(restored_data, "team_game_stats") if x["team_abbr"] == "DEN"
    )
    played = _chronological(
        x for x in raw(restored_data, "player_game_stats") if x["player_id"] == pid
    )
    team_games = [x for x in played if x["game_id"] in ids(denver[-15:])]
    assert len(team_games) == 14 and total(team_games, "pts") == 393
    for clock, sample in [("team games", team_games), ("appearances", played[-15:])]:
        q, _ = interpret(f"Points in Nikola Jokic's last 15 {clock} in 2023-24")
        data = inspect(q)
        assert [x["game"]["game_id"] for x in data["support"]["records"]] == ids(sample)
        values = data["rows"][0]["values"]
        assert values["total_pts"] == total(sample, "pts") and values["slots"] == 15


def test_milestone_and_after_date_from_raw_running_total(restored_data):
    games = _chronological(
        x for x in raw(restored_data, "player_game_stats", "2022-23") if x["player_id"] == "2544"
    )
    index = next(i for i in range(1, len(games) + 1) if total(games[:i], "pts") >= 1000)
    assert (index, games[index - 1]["game_date"], total(games[:index], "pts")) == (
        34,
        "2023-01-16",
        1010,
    )
    q, _ = interpret("Assists per game for LeBron James after reaching 1000 points in 2022-23")
    result = answer(Page(request=q, generation=restored_data.name, page_size=50, drill=0))
    assert result["rows"][0]["context"]["boundary_date"] == games[index - 1]["game_date"]
    assert result["complete"] and result["rows"][0]["values"]["avg_ast"] == total(
        games[index:], "ast"
    ) / len(games[index:])
    records = result["support"]["records"]
    assert [x["game"]["game_id"] for x in records] == ids(games[index:])
    assert all(x["links"][0]["row"]["values"]["reached"] == "2023-01-16" for x in records)


def top_teams(root, season, metric, cutoff=5):
    ratings = list(raw(root, "team_season_advanced", season))
    scores = {x["team_id"]: Fraction(x[metric]) for x in ratings}
    descending = metric == "off_rating"

    def rank(score):
        return 1 + sum((v > score if descending else v < score) for v in scores.values())

    return {k: v for k, v in scores.items() if rank(v) <= cutoff}


def test_tied_fifth_defenses_and_paging_from_original_opponents(restored_data):
    season = "2021-22"
    teams = top_teams(restored_data, season, "def_rating")
    brown = [
        x
        for x in raw(restored_data, "player_game_stats", season)
        if x["player_name"] == "Jaylen Brown" and x["opponent_team_id"] in teams
    ]
    assert len(teams) == 6 and teams["1610612739"] == teams["1610612763"] == Fraction("108.9")
    assert len(brown) == 8 and total(brown, "pts") == 196
    subset = [x for x in brown if x["opponent_team_abbr"] != "MEM"]
    assert (total(subset, "pts"), len(subset)) == (178, 7) and total(subset, "pts") >= 25 * len(
        subset
    )
    q, _ = interpret("Who averaged 25+ points against top 5 defenses in 2021-22 minimum 5 games?")
    a, b = q.stages
    b = b.model_copy(update=dict(player_ids=(int(brown[0]["player_id"]),)))
    filtered = q.model_copy(update=dict(stages=(a, b)))
    assert not answer(Page(request=filtered))["rows"]
    free = q.model_copy(
        update=dict(
            stages=(a, b.model_copy(update=dict(having=(), measures=("avg_pts", "total_pts"))))
        )
    )
    for size in (1, 5, 50):
        result = answer(Page(request=free, page_size=size))
        assert result["stages"][0]["groups"] == 6
        assert result["complete"] and result["rows"][0]["values"]["avg_pts"] == 24.5
        assert result["rows"][0]["values"]["total_pts"] == 196
    kw = dict(request=free, generation=restored_data.name)
    recorded = answer(Page(**kw, drill=0))["support"]["records"]
    assert [x["game"]["game_id"] for x in recorded] == ids(brown)
    for record in recorded:
        peer = record["links"][0]["row"]
        assert peer["keys"] == dict(team=record["game"]["opponent_team_id"], season=season)
    fifth = answer(Page(**kw, view="defenses", offset=4, page_size=2))
    assert {r["labels"]["team"] for r in fifth["rows"]} == {"MEM", "CLE"}
    assert all(
        r["rank"] == 5 and r["tied"] == 2 and r["values"]["def_rating"] == 108.9
        for r in fifth["rows"]
    )


@pytest.mark.parametrize(
    "metric,stat,start,end,threshold,assists,cutoff,floor,n",
    [
        ("def_rating", "pts", 2018, 2023, 25, 0, 5, 5, 15),
        ("def_rating", "pts", 2018, 2023, 25, 7, 5, 5, 3),
        ("def_rating", "pts", 2018, 2023, 25, 7, 5, 10, 3),
        ("def_rating", "pts", 2018, 2023, 25, 7, 4, 10, 1),
        ("def_rating", "pts", 2018, 2023, 25, 7, 6, 10, 3),
        ("off_rating", "reb", 2019, 2022, 9, 0, 5, 6, 13),
    ],
)
def test_second_summary_against_independent_player_seasons(
    restored_data, metric, stat, start, end, threshold, assists, cutoff, floor, n
):
    # Bound every rounded-zero appearance both ways without relying on the
    # engine's classification. The thresholds below are settled either way.
    qualified = defaultdict(dict)
    for year in range(start, end + 1):
        season = f"{year}-{(year + 1) % 100:02d}"
        opponents = top_teams(restored_data, season, metric, cutoff)
        by_player = defaultdict(list)
        for row in raw(restored_data, "player_game_stats", season):
            if row["opponent_team_id"] in opponents:
                by_player[int(row["player_id"])].append(row)
        for pid, games in by_player.items():
            certain = [x for x in games if float(x["minutes"]) > 0 or int(x[stat]) or int(x["ast"])]

            def meets(k):
                return (
                    k >= floor
                    and total(games, stat) >= threshold * k
                    and total(games, "ast") >= assists * k
                )

            if len(games) >= floor:
                assert meets(len(certain)) == meets(max(floor, len(certain))) == meets(len(games))
            if meets(len(games)):
                qualified[pid][season] = games
    expected = {pid: len(g) for pid, g in qualified.items() if len(g) >= 3}
    assert len(expected) == n
    q, _ = interpret(
        f"Which players averaged {threshold}+ {stat}"
        + (" and 7+ assists" if assists else "")
        + f" against top {cutoff} "
        + ("defenses" if metric == "def_rating" else "offenses")
        + f" in at least 3 seasons from {start}-{(start + 1) % 100:02d} through {end}-{(end + 1) % 100:02d} minimum {floor} games per season?"
    )
    result = answer(Page(request=q, page_size=50))
    assert result["complete"] and result["group_count"] == n
    assert {r["keys"]["player"]: r["values"]["seasons"] for r in result["rows"]} == expected
    for row in result["rows"]:
        assert row["rank"] == 1 + sum(v > row["values"]["seasons"] for v in expected.values())
    small = answer(Page(request=q, page_size=1, generation=restored_data.name, drill=0))
    pid = small["rows"][0]["keys"]["player"]
    assert small["rows"] == result["rows"][:1] and small["has_more"]
    assert {x["row"]["keys"]["season"] for x in small["support"]["links"]} == set(qualified[pid])
    assert small["support"]["count"] == sum(map(len, qualified[pid].values()))
    if floor == 10 and cutoff == 5:
        # Check the actual game membership as well as the intermediate sets.
        for size in (1, 7, 50):
            for stage in q.stages:
                view = answer(
                    Page(request=q, generation=restored_data.name, view=stage.name, page_size=size)
                )
                assert view["stages"] == result["stages"]
                if stage == q.stages[-1]:
                    assert view["rows"] == result["rows"][:size]
        for i, row in enumerate(result["rows"]):
            expected_games = qualified[row["keys"]["player"]]
            wanted = {g["game_id"] for games in expected_games.values() for g in games}
            actual = []
            while len(actual) < len(wanted):
                drill = answer(
                    Page(
                        request=q,
                        generation=restored_data.name,
                        drill=i,
                        page_size=50,
                        offset=len(actual),
                    )
                )
                assert drill["support"]["records"]
                actual.extend(r["game"]["game_id"] for r in drill["support"]["records"])
            assert len(actual) == len(wanted) and set(actual) == wanted


def test_individual_best_stretches_and_both_sides_of_a_move(restored_data):
    # Check two people who left the same team. Each comparison must line up
    # to that person's first new game, independent of the leaderboard order.
    players = {1627783: ("IND", 357, 321), 1628384: ("NYK", 218, 233)}
    history = defaultdict(list)
    for game in raw(restored_data, "player_game_stats"):
        pid = int(game["player_id"])
        if pid in players:
            history[pid].append(game)
    moves = {}
    stretches = {}
    for pid, (team, before, after) in players.items():
        games = _chronological(history[pid])
        assert all(float(r["minutes"]) > 0 for r in games)
        split = next(i for i, r in enumerate(games) if r["team_abbr"] == team)
        assert all(r["team_abbr"] == "TOR" for r in games[:split])
        assert all(r["team_abbr"] == team for r in games[split:])
        a, b = games[split - 15 : split], games[split : split + 15]
        assert (total(a, "pts"), total(b, "pts")) == (before, after)
        moves[pid] = a, b
        windows = [games[i - 5 : i] for i in range(5, len(games) + 1)]
        best = max(total(w, "pts") for w in windows)
        stretches[pid] = [w for w in windows if total(w, "pts") == best]

    def limit(text):
        req, _ = interpret(text)
        body = req.model_dump(mode="json", exclude_defaults=True)
        for stage in body["stages"]:
            if stage["kind"] == "games":
                stage["player_ids"] = list(players)
        return dict(request=body, generation=restored_data.name, page_size=50)

    change = limit(
        "Compare points per game in the last 15 appearances before each team change "
        "with the first 15 after in 2023-24"
    )
    answer_rows = answer(Page(**change))
    assert answer_rows["complete"] and answer_rows["group_count"] == 2
    for i, row in enumerate(answer_rows["rows"]):
        pid = row["keys"]["player"]
        team, before, after = players[pid]
        a, b = moves[pid]
        assert row["rank"] == (1 if after > before else 2)
        assert row["keys"]["move"] == b[0]["game_id"]
        assert row["context"]["from_team"] == "TOR" and row["context"]["to_team"] == team
        assert row["context"]["change_date"] == b[0]["game_date"]
        assert row["values"]["difference"] == float(Fraction(after - before, 15))
        records = answer(Page(**change, drill=i))["support"]["records"]
        assert [x["game"]["game_id"] for x in records] == ids(a) + ids(b)
    best = limit("Each player's best 5-game scoring stretch in 2023-24")
    full = answer(Page(**best))
    assert full["complete"] and full["group_count"] == sum(map(len, stretches.values()))
    for i, row in enumerate(full["rows"]):
        pid = row["keys"]["player"]
        window = next(w for w in stretches[pid] if w[-1]["game_id"] == row["keys"]["window"])
        assert row["rank"] == 1 and row["tied"] == len(stretches[pid])
        assert row["values"]["avg_pts"] == total(window, "pts") / 5
        records = answer(Page(**best, drill=i))["support"]["records"]
        assert [x["game"]["game_id"] for x in records] == ids(window)


def test_same_franchise_keeps_historical_labels_and_scores_across_a_move(restored_data):
    scope = dict(season="2007-08", end_season="2008-09", season_type="Regular Season")
    sample = dict(
        **scope,
        kind="games",
        name="results",
        subject="team",
        team_ids=[1610612760],
        by=["team", "season"],
        measures=["total_pts"],
    )
    rating = dict(**scope, kind="ratings", name="defense", measures=["def_rating"])
    match = dict(
        kind="match", name="comparison", left="results", right="defense", on=["season", "team"]
    )
    stages = [sample, rating, match, dict(name="board", kind="derive", source="comparison")]
    result = answer(Page(request=dict(version="2", stages=stages)))
    assert result["complete"] and len(result["rows"]) == 2
    for row in result["rows"]:
        season = row["keys"]["season"]
        identifier = str(row["keys"]["team"])
        games = [
            r for r in raw(restored_data, "team_game_stats", season) if r["team_id"] == identifier
        ]
        source = next(
            r
            for r in raw(restored_data, "team_season_advanced", season)
            if r["team_id"] == identifier
        )
        assert source["team_abbr"] == "OKC"
        assert (
            row["labels"]["team"]
            == ("SEA" if season == "2007-08" else "OKC")
            == games[0]["team_abbr"]
        )
        assert row["values"]["results.total_pts"] == total(games, "pts")
        assert row["values"]["defense.def_rating"] == float(source["def_rating"])


@pytest.mark.parametrize(
    ("name", "pid", "threshold", "expected"),
    [
        ("Jordan Goodwin", 1630692, 207, [("2024-02-15", 15, 149), ("2024-02-14", 16, 160)]),
        ("Orlando Robinson", 1631115, 88, [("2024-03-05", 9, 8), ("2024-02-13", 12, 10)]),
    ],
)
def test_alternative_milestones_keep_the_later_player(
    restored_data, name, pid, threshold, expected
):
    games = sorted(
        [row for row in raw(restored_data, "player_game_stats") if int(row["player_id"]) == pid],
        key=lambda row: (row["game_date"], row["game_id"]),
    )
    assert sum(float(row["minutes"]) == 0 for row in games) == 1
    histories = []
    for include in (False, True):
        sample = [r for r in games if include or float(r["minutes"])]
        crossing = next(i for i in range(len(sample)) if total(sample[: i + 1], "pts") >= threshold)
        histories.append((sample, crossing))
    assert [
        (g[i]["game_date"], len(g[i + 1 :]), total(g[i + 1 :], "pts")) for g, i in histories
    ] == expected
    for side in ("before", "through", "after", "from"):
        samples = [
            {"before": g[:i], "through": g[: i + 1], "after": g[i + 1 :], "from": g[i:]}[side]
            for g, i in histories
        ]
        possibilities = [
            dict(
                games=len(g),
                avg_pts=total(g, "pts") / len(g),
                first_date=g[0]["game_date"],
                last_date=g[-1]["game_date"],
            )
            for g in samples
        ]
        query, _ = interpret(
            f"Points per game for {name} {side} reaching {threshold} points in 2023-24"
        )
        result = answer(Page(request=query, drill=0, page_size=50, generation=restored_data.name))
        (row,) = result["rows"]
        assert not result["complete"] and result["membership_complete"]
        assert not result["possible_entrants"] and row["keys"]["player"] == pid
        evidence = row["evidence"]
        for k, value in row["values"].items():
            choices = sorted({s[k] for s in possibilities})
            if len(choices) == 1:
                assert value == choices[0] and k not in evidence["uncertain_measures"]
            else:
                assert value is None and evidence["value_ranges"][k] == choices
        assert [row["values"] | changes for changes in evidence["outcomes"]] == possibilities
        assert any("supporting sample omits" in s for s in result["stages"][0]["notes"])
        assert "one possible history" in result["support"]["scope"]
        assert [r["game"]["game_id"] for r in result["support"]["records"]] == ids(samples[0])
        marker = answer(Page(request=query, view="dates", generation=restored_data.name))
        assert marker["rows"][0]["values"]["reached"] is None
        assert marker["rows"][0]["evidence"]["value_ranges"]["reached"] == sorted(
            x[0] for x in expected
        )


def _best_windows(root, year, size):
    boxes = defaultdict(list)
    for y in range(year, 2024):
        for g in raw(root, "player_game_stats", f"{y}-{str(y + 1)[2:]}"):
            boxes[int(g["player_id"])].append(
                (g["game_date"], g["game_id"], int(g["pts"]), float(g["minutes"]) == 0)
            )
    preview = {}
    possible = set()
    guaranteed = set()
    cases = 0
    for pid, records in boxes.items():
        ordered = sorted(records)
        n = 0
        numbered = []
        for date, gid, pts, opt in ordered:
            numbered.append((gid, pts, 1 << n if opt else 0))
            n += opt
        assert n <= 12
        sure = None
        for world in range(1 << n):
            cases += 1
            games = [(gid, pts) for gid, pts, bit in numbered if bit == 0 or world & bit]
            leaders = set()
            best = -1
            for i in range(size - 1, len(games)):
                score = sum(points for _, points in games[i - size + 1 : i + 1])
                if score > best:
                    best = score
                    leaders.clear()
                if score == best:
                    leaders.add(i)
            active = {(pid, games[i][0]) for i in leaders}
            possible.update(active)
            sure = active if sure is None else sure & active
            if world == 0:
                for i in leaders:
                    preview[pid, games[i][0]] = (
                        best / size,
                        [gid for gid, _ in games[i - size + 1 : i + 1]][::-1],
                    )
        guaranteed.update(sure)
    return preview, possible, guaranteed, cases


@pytest.mark.parametrize("year,size", [(2022, 5), (2018, 5), (2018, 10)])
def test_multiseason_best_windows_from_every_rounded_zero_resolution(restored_data, year, size):
    from nbatools.engine.study.execution import evaluate

    preview, possible, guaranteed, _ = _best_windows(restored_data, year, size)
    request, _ = interpret(
        f"Each player's best {size}-game scoring stretch from {year}-{str(year + 1)[2:]} through 2023-24"
    )
    table = evaluate(request, inspect=True).tables["stretches"]
    keys = list(table.keys.itertuples(index=False, name=None))
    if size == 10:
        # Only Coffey exceeds eight connected disputes. The independent
        # enumeration above can afford every resolution for this player too.
        assert table.omitted == {"player": {1629599: "Amir Coffey"}}
        assert not table.coverage["complete"] and not table.coverage["rank_complete"]
        assert any("Amir Coffey" in note and "limit" in note for note in table.notes)
        withheld = {(1629599, "0022100760")}
        assert withheld <= guaranteed
        possible -= withheld
        guaranteed -= withheld
        for key in withheld:
            del preview[key]
    else:
        assert not table.omitted
    assert {keys[i] for i in table.order} == set(preview)
    assert {keys[i] for i in table.possible.nonzero()[0]} == possible
    assert {keys[i] for i in table.assured.nonzero()[0]} == guaranteed
    frame, batch = table.records
    for i in table.order:
        points, game_ids = preview[keys[i]]
        assert table.values["avg_pts"][i] == points
        assert list(frame.game_id.iloc[batch.positions(i)]) == game_ids


def test_same_player_club_across_contracts_and_an_off_page_trade(restored_data):
    season = "2004-05"
    who = 2067
    stage = dict(
        kind="games",
        name="line",
        season=season,
        season_type="Regular Season",
        player_ids=[who],
        measures=["avg_pts"],
        by=["player"],
    )
    for n in (50, 51):
        request = dict(version="2", stages=[stage | dict(window=dict(mode="last", size=n))])
        expected = (
            dict(team_id=1610612758, team_abbr="SAC", first_season=season, last_season=season)
            if n == 50
            else None
        )
        first = answer(Page(request=request))
        assert first["rows"][0]["club"] == expected
        for offset in range(0, n, 50):
            detail = answer(
                Page(
                    request=request,
                    generation=first["generation"],
                    page_size=50,
                    drill=0,
                    offset=offset,
                )
            )
            assert detail["rows"][0]["club"] == expected
            games = [record["game"] for record in detail["support"]["records"]]
            assert {g["team_abbr"] for g in games} == ({"SAC"} if not offset else {"MIL"})
    person = 1628973
    step = [dict(player_id=1626157, state="without")]
    common = dict(season="2025-26", season_type="Regular Season", player_ids=[person], steps=step)
    regular = answer(
        Page(
            request=dict(
                **common,
                subject="player",
                group_by="player",
                metric="ast",
                calculation="average",
                rank=None,
            )
        )
    )
    study = answer(
        Page(request=dict(version="2", stages=[stage | common | dict(measures=["avg_ast"])]))
    )
    for result in (regular, study):
        assert result["rows"][0]["club"] == dict(
            team_abbr="NYK", team_id=1610612752, first_season="2025-26", last_season="2025-26"
        )
        assert {x["id"]: x["name"] for x in result["identities"]["players"]}[
            1626157
        ] == "Karl-Anthony Towns"


@pytest.mark.parametrize(
    ("query", "wanted"),
    [
        (
            "Most triple-doubles in 2025-26",
            {"default_regular", "excluded_conditions", "provisional_order"},
        ),
        (
            "How many players shot 40% from three in 2025-26",
            {"default_regular", "pooled_shooting", "threshold_rate", "settled_stage"},
        ),
        ("Jamal Murray vs Jaylen Brown PPG in 2025-26", {"separate_samples"}),
        ("How often does Luka miss games 2025-26", {"attendance_basis"}),
    ],
)
def test_search_notes_follow_their_proofs_through_transport(restored_data, query, wanted):
    from nbatools.http.search import run_search

    status, reply = run_search("/query", dict(query=query))
    assert status == 200
    result = reply["result"]
    codes = {d["code"]: d for d in result["note_info"] if d}
    # The original December restoration has two unresolved player-games.
    # The fuller restoration resolved them. Check both positive and
    # negative cases against the coverage of the actual inputs.
    if "excluded_conditions" in wanted and not result["excluded"]:
        assert result["complete"]
        assert codes.keys().isdisjoint({"excluded_conditions", "provisional_order"})
        wanted = wanted - {"excluded_conditions", "provisional_order"}
    if "settled_stage" in wanted and result["stages"][0]["complete"]:
        assert result["complete"]
        assert "settled_stage" not in codes
        wanted = wanted - {"settled_stage"}
    assert codes.keys() >= wanted
    if "excluded_conditions" in wanted:
        assert codes["excluded_conditions"]["count"] == result["excluded"]
    if "settled_stage" in wanted:
        assert codes["settled_stage"]["key"] == result["stages"][0]["name"]
    for page in [result, *result.get("stages", [])]:
        assert len(page["notes"]) == len(page.get("note_info", []))
    status, direct = run_search("/structured-query", dict(request=result["request"]))
    assert status == 200
    other = direct["result"]
    assert other["rows"] == result["rows"]
    if other["notes"]:
        assert result["note_info"][-len(other["notes"]) :] == other["note_info"]


@pytest.mark.parametrize(
    "question,credit",
    [
        ("Lakers most bench points in a game 2025-26", "pts"),
        ("Lakers most assists allowed in a game 2025-26", "ast"),
    ],
)
def test_summary_fixture_uses_the_box_side_that_earned_the_credits(restored_data, question, credit):
    from nbatools.http.search import run_search

    status, body = run_search("/query", dict(query=question, page_size=1))
    assert status == 200
    result = body["result"]
    row = result["rows"][0]
    game = row["keys"]["game"]
    matchup = [t for t in raw(restored_data, "team_game_stats", "2025-26") if t["game_id"] == game]
    team = next(t for t in matchup if (t["team_abbr"] == "LAL") == (credit == "pts"))
    fixture = row["performance"]
    for key in ("game_id", "game_date", "wl", "team_abbr", "opponent_team_abbr"):
        assert fixture[key] == team[key]
    if credit == "ast":
        assert row["opponent_club"]["team_abbr"] == "LAL"
        assert row["values"]["allowed_ast"] == int(team["ast"])
    else:
        assert row["club"]["team_abbr"] == "LAL"
        bench = {
            p["player_id"]
            for p in raw(restored_data, "player_game_starter_roles", "2025-26")
            if p["game_id"].zfill(10) == game
            and p["team_abbr"] == "LAL"
            and p["starter_flag"] == "0"
            and p["role_source_trusted"] == "1"
        }
        assert row["values"]["total_pts"] == sum(
            int(p["pts"])
            for p in raw(restored_data, "player_game_stats", "2025-26")
            if p["game_id"] == game
            and p["team_abbr"] == "LAL"
            and p["player_id"] in bench
            and p["pts"]
        )


def test_bench_comparison_keeps_a_confirmed_team_through_unresolved_roles(restored_data):
    from nbatools.http.search import run_search

    query = "Lakers and Spurs bench rebounds 2025-26"
    ids = {
        int(x["team_id"]): x["team_abbr"]
        for x in raw(restored_data, "team_game_stats", "2025-26")
        if x["team_abbr"] in ("LAL", "SAS")
    }
    status, body = run_search("/query", dict(query=query, page_size=1))
    assert status == 200
    request = body["result"]["request"]
    generation = body["result"]["generation"]
    for offset in (0, 1):
        status, body = run_search(
            "/structured-query",
            dict(request=request, page_size=1, offset=offset, generation=generation),
        )
        assert status == 200
        page = body["result"]
        assert page["complete"] and page["group_count"] == 2
        row = page["rows"][0]
        assert row["club"]["team_abbr"] == ids.pop(row["keys"]["team"])
    assert not ids
