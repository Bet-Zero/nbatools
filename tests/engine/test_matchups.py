from dataclasses import replace
from datetime import date

import pandas as pd
import pytest

from nbatools.data.player_games import PlayerSeason
from nbatools.engine.matchups import paired_result
from nbatools.interpretation import translate


def season(items):
    rows = []
    for name, a, b, threes, reb, fta, win in items:
        for side in [1, -1]:
            team, opp = (a, b) if side == 1 else (b, a)
            rows.append(
                dict(
                    game_id=name,
                    team_id=team,
                    opponent_team_id=opp,
                    game_date=pd.Timestamp("2025-12-01"),
                    fg3m=10 + max(0, side * threes),
                    reb=30 + max(0, side * reb),
                    fta=15 + max(0, side * fta),
                    wl="W" if side == win else "L",
                    team_abbr=str(team),
                    opponent_team_abbr=str(opp),
                    venue="home" if side == 1 else "away",
                    overtimes=int(name == "D"),
                )
            )
    return PlayerSeason("fixture", date(2025, 12, 1), pd.DataFrame(rows))


@pytest.mark.parametrize("side", [1, -1])
def test_fixed_orientation_and_denominators(side):
    data = season(
        [
            (letter, 1, 2, side * m, side * r, side * f, side * w)
            for letter, (m, r, f, w) in zip(
                "ABCDEFGHIJ",
                [
                    (5, -3, 2, 1),
                    (-5, 4, 3, -1),
                    (7, -1, 0, -1),
                    (-8, -2, -4, -1),
                    (2, -5, -2, 1),
                    (-4, 2, 1, 1),
                    (1, 1, -3, 1),
                    (-2, -1, 2, -1),
                    (0, 1, 0, 1),
                    (0, -1, -1, -1),
                ],
                strict=True,
            )
        ]
    )

    def ask(words, **options):
        return paired_result(translate(words + " in 2025-26"), data, **options)

    normal = "How often does the team that makes more threes win?"
    answer = ask(normal)
    assert answer.rows[0].value == 0.75 and answer.matchup["ties"] == 2
    assert set(answer.rows[0].game_ids) == set("ABCDEFGH")
    assert {g.game_id for g in ask(normal, drill=0).rows[0].value if g.wl == "W"} == set("ABDEGH")
    all_games = ask("In what fraction of all games did the winner make more threes?")
    assert all_games.rows[0].value == 0.6 and all_games.matchup["eligible"] == 10
    assert all_games.matched.wins is all_games.rows[0].sample.losses is None
    for tail in ("including ties", "with ties"):
        included = ask(normal + " " + tail)
        assert included.rows[0].value == 6 / 10
        assert included.matchup["eligible"] == 10
    for tail in ("excluding ties", "without ties"):
        excluded = ask(normal + " " + tail)
        assert excluded.rows[0].value == 6 / 8
        assert excluded.matchup["eligible"] == 8
    assert translate(normal + " in 2025-26, including ties").matchup.denominator == "all"
    reverse = ask("How often did the losing team make more threes", drill=0)
    assert reverse.matchup["successes"] == 2 and reverse.matchup["eligible"] == 10
    assert {r.game_id for r in reverse.rows[0].value if r.stats["matched_test"]} == set("CF")
    loser = ask("How often did the loser have at least 5 more threes but fewer rebounds", drill=0)
    assert [r.game_id for r in loser.rows[0].value if r.stats["matched_test"]] == ["C"]
    team = 1 if side == 1 else 2
    named = paired_result(
        translate(normal).model_copy(update=dict(team_ids=(team,))), data, drill=0
    )
    assert named.matchup["successes"] == 3 and named.matchup["eligible"] == 4
    assert all(g.team_id == team for g in named.rows[0].value)
    assert set(named.rows[0].game_ids) == set("ACEG")
    assert set(
        ask("How often did teams with more threes and more rebounds win").rows[0].game_ids
    ) == set("DGH")
    assert ask("How often did teams win despite losing the 3 point battle").rows[0].value == 2 / 8
    assert ask("How often did teams with at least five more threes win").rows[0].game_ids == tuple(
        "DCBA"
    )
    combo = (
        "How often did teams with at least five more threes but losing the rebounding battle win"
    )
    assert ask(combo).rows[0].value == 2 / 3
    exact = ask(
        "How often did teams that hit exactly 5 more 3s but got outrebounded by at least 3 win?"
    )
    assert set(exact.rows[0].game_ids) == {"A", "B"}
    assert exact.rows[0].value == 1
    signed = ask(
        "What was the record of teams that made at least 5 more threes "
        "while getting exactly 3 fewer rebounds?"
    )
    assert signed.rows[0].game_ids == ("A",)
    negative = ask("How often did teams win when they were outrebounded by at least 4?")
    assert set(negative.rows[0].game_ids) == {"B", "E"}
    assert negative.rows[0].value == 1
    positive = ask("How often did teams that outrebounded their opponent by at least 4 win?")
    assert set(positive.rows[0].game_ids) == {"B", "E"}
    assert positive.rows[0].value == 0
    bands = ask(combo + " by FTA differential bands at -5 0 1")
    assert [g.game_ids for g in bands.rows] == [(), ("B",), ("C",), ("A",)]
    assert bands.rows[0].value is None
    data.rows.loc[(data.rows.game_id == "C") & (data.rows.team_id == 1), "reb"] = None
    assert ask(normal).complete and ask(normal).rows[0].value == 0.75
    incomplete = ask(combo)
    assert incomplete.matchup["unresolved"] == 1 and set(incomplete.rows[0].game_ids) == set("AB")
    # C's winner made fewer threes. Its missing rebound count cannot turn a
    # definite miss on the first condition into an unresolved all-finals test.
    all_games = ask(
        "What fraction of all games did the winner make at least five more threes but lose rebounds"
    )
    assert all_games.complete and all_games.rows[0].value == 2 / 10


def test_reciprocal_cells_and_absent_team_fact():
    q = translate("Lakers, Celtics and Nuggets records against one another in 2025-26")
    a, b, c = q.team_ids
    data = season(
        [(str(i), x, y, 1, 1, 1, 1) for i, (x, y) in enumerate([(a, b), (a, b), (c, a), (a, 9)])]
    )
    result = paired_result(q, data)
    assert result.matchup["eligible"] == 3
    assert [(r.sample.wins, r.sample.losses) for r in result.rows] == [(2, 1), (0, 2), (1, 0)]
    cells = {(s["team"], s["opponent"]): s for s in result.matchup["cells"]}
    assert (a, a) not in cells and len(cells) == 6
    assert cells[b, c]["unknown"] == cells[b, c]["wins"] == cells[b, c]["losses"] == 0
    for (x, y), cell in cells.items():
        assert cells[y, x]["wins"] == cell["losses"]
    data = replace(data, rows=data.rows.drop(index=1))
    incomplete = paired_result(q, data)
    assert not incomplete.complete and incomplete.matchup["unresolved"] == 1
    assert sum(x["unknown"] for x in incomplete.matchup["cells"]) == 2


@pytest.mark.needs_data
def test_decided_finals_and_ten_club_grid_from_raw_boxes(restored_data):
    import csv
    from collections import Counter, defaultdict

    from nbatools.engine import execute

    rows = defaultdict(list)
    with (restored_data / "raw/team_game_stats/2025-26_regular_season.csv").open(
        encoding="utf-8-sig"
    ) as source:
        for row in csv.DictReader(source):
            rows[row["game_id"].zfill(10)].append(row)
    assert len(rows) == 1230
    selected = translate("How often did the Knicks win when they made more threes in 2025-26?")
    assert selected.team_ids == (1610612752,)
    named = execute(selected)
    meetings, victories = set(), set()
    for gid, teams in rows.items():
        for a, b in [teams, teams[::-1]]:
            if int(a["team_id"]) == 1610612752 and int(a["fg3m"]) > int(b["fg3m"]):
                meetings.add(gid)
                if int(a["pts"]) > int(b["pts"]):
                    victories.add(gid)
    assert named.matchup["finals"] == 82 and set(named.rows[0].game_ids) == meetings
    assert named.rows[0].value == len(victories) / len(meetings)
    scope = "LAL BOS DEN NYK OKC DET PHI PHX MIL TOR"
    for group in (scope, scope.replace("TOR", "CLE")):
        q = translate(f"{group} records against each other in 2025-26")
        members = set(q.team_ids)
        assert len(members) == 10
        winners = Counter()
        ids = defaultdict(set)
        makes = set()
        successes = set()
        for game, (a, b) in rows.items():
            if int(a["pts"]) < int(b["pts"]):
                a, b = b, a
            assert int(a["pts"]) > int(b["pts"])
            if int(a["fg3m"]) != int(b["fg3m"]):
                makes.add(game)
                if int(a["fg3m"]) > int(b["fg3m"]):
                    successes.add(game)
            x, y = int(a["team_id"]), int(b["team_id"])
            if {x, y} <= members:
                winners[x, y] += 1
                ids[x].add(game)
                ids[y].add(game)
        grid = execute(q)
        assert len(grid.matchup["cells"]) == 90
        assert grid.matchup["eligible"] == sum(winners.values())
        assert {g.team_id: set(g.game_ids) for g in grid.rows} == ids
        for cell in grid.matchup["cells"]:
            x, y = cell["team"], cell["opponent"]
            assert (cell["wins"], cell["losses"], cell["unknown"]) == (
                winners[x, y],
                winners[y, x],
                0,
            )
    relation = execute(translate("How often did the team with more threes win in 2025-26?"))
    assert set(relation.rows[0].game_ids) == makes
    assert relation.rows[0].value == len(successes) / len(makes)
    assert relation.matchup["ties"] == 1230 - len(makes)


def test_ranked_membership_date_ties_clocks_and_cell_drill():
    from nbatools.data.player_games import CoverageGap

    # Two finals a day. Through day two, 3 is unbeaten, 1 and 2 tie for
    # second, and 4 is winless. The last four games must not shift those ranks.
    outcomes = [(1, 2), (3, 4), (3, 1), (2, 4), (2, 3), (1, 4), (2, 1), (4, 3)]
    data = season([(g, x, y, 1, 1, 1, 1) for g, (x, y) in zip("ABCDEFGH", outcomes, strict=True)])
    data.rows["game_date"] = pd.date_range("2025-12-01", periods=4).repeat(4)
    data = replace(data, cutoff=date(2025, 12, 4), ongoing=False)
    dated = translate(
        "Records of the top 2 teams by win percentage against each other as of December 2, 2025"
    )
    answer = paired_result(dated, data)
    assert [(m["id"], m["rank"], m["wins"], m["losses"]) for m in answer.matchup["members"]] == [
        (3, 1, 2, 0),
        (1, 2, 1, 1),
        (2, 2, 1, 1),
    ]
    assert answer.matchup["eligible"] == 2
    assert {r.team_id: r.game_ids for r in answer.rows} == {3: ("C",), 1: ("C", "A"), 2: ("A",)}
    final = translate("Bottom 1 team by final win percentage records against each other in 2025-26")
    assert [r.team_id for r in paired_result(final, data).rows] == [4]
    entering = translate(
        "Top 2 teams by win percentage entering each game records against one another in 2025-26"
    )
    moving = paired_result(entering, data)
    assert moving.matchup["eligible"] == 3 and moving.matchup["missing_prior"] == 2
    assert {r.team_id: r.game_ids for r in moving.rows} == {
        1: ("G", "C"),
        2: ("G", "E"),
        3: ("E", "C"),
    }
    cell = entering.model_copy(
        update={"matchup": entering.matchup.model_copy(update={"pair": (2, 3)})}
    )
    row = paired_result(cell, data, drill=0).rows[0]
    assert row.game_ids == ("E",)
    assert row.value[0].stats["prior_rank"] == 2 and row.value[0].stats["opp_prior_rank"] == 1
    assert row.value[0].stats["prior_wins"] == row.value[0].stats["prior_losses"] == 1
    with pytest.raises(CoverageGap, match="completed"):
        paired_result(final, replace(data, ongoing=True))
    with pytest.raises(CoverageGap, match="unresolved"):
        paired_result(dated, replace(data, rows=data.rows.iloc[1:]))
    # Missing evidence after the dated cutoff cannot affect these games.
    assert paired_result(dated, replace(data, rows=data.rows.iloc[:-1])).rows == answer.rows


@pytest.mark.needs_data
def test_league_ranked_matrices_from_prior_raw_scores(restored_data):
    import csv
    from collections import Counter, defaultdict
    from fractions import Fraction

    from nbatools.engine import execute

    finals = defaultdict(list)
    with (restored_data / "raw/team_game_stats/2025-26_regular_season.csv").open(
        encoding="utf-8-sig"
    ) as source:
        for r in csv.DictReader(source):
            finals[r["game_date"], r["game_id"]].append((int(r["pts"]), int(r["team_id"])))
    games = []
    for (day, game), sides in sorted(finals.items()):
        (low, loser), (high, winner) = sorted(sides)
        assert low < high
        games.append((day, game, winner, loser))

    def leaders(d, prior):
        wins, plays = Counter(), Counter()
        for day, _, a, b in games:
            if day > d or (prior and day == d):
                break
            plays.update([a, b])
            wins[a] += 1
        rates = {t: Fraction(wins[t], n) for t, n in plays.items()}
        return {t for t, r in rates.items() if sum(v > r for v in rates.values()) < 10}

    stamp = "2026-01-01"
    top = leaders(stamp, False)
    previous = {d: leaders(d, True) for d in {day for day, *_ in games if day <= stamp}}
    fixed = translate(
        "Lakers Celtics records against each other in 2025-26 through January 1, 2026"
    ).model_copy(update={"team_ids": tuple(sorted(top))})
    dated = translate(
        "Records against one another for the top ten teams by win percentage as of January 1, 2026"
    )
    moving = translate(
        "Top 10 teams by win percentage entering each game records against each other through January 1, 2026"
    )
    end = translate("Top 10 teams by final win percentage records against each other in 2025-26")
    for q in [fixed, dated, moving, end]:
        targets = leaders("2026-04-12", False) if q is end else top
        counted = Counter()
        expected = defaultdict(set)
        for day, game, a, b in games:
            if q is not end and day > stamp:
                continue
            if {a, b} <= (previous[day] if q is moving else targets):
                counted[a, b] += 1
                expected[a].add(game)
                expected[b].add(game)
        grid = execute(q)
        assert grid.matchup["eligible"] == sum(counted.values())
        ids = {r.team_id for r in grid.rows}
        assert ids == (set().union(*previous.values()) if q is moving else targets)
        assert all(set(r.game_ids) == expected[r.team_id] for r in grid.rows)
        assert ids <= {t["id"] for t in grid.identities["teams"]}
        for c in grid.matchup["cells"]:
            x, y = c["team"], c["opponent"]
            assert (c["wins"], c["losses"], c["unknown"]) == (counted[x, y], counted[y, x], 0)


@pytest.mark.needs_data
@pytest.mark.parametrize(
    ("scope", "file"),
    [("2025-26", "2025-26_regular_season"), ("the 2024-25 playoffs", "2024-25_playoffs")],
)
def test_oriented_margin_and_secondary_filters_by_raw_game(restored_data, scope, file):
    import csv
    from bisect import bisect_right
    from collections import defaultdict

    from nbatools.engine import execute

    finals = defaultdict(list)
    with (restored_data / "raw/team_game_stats" / f"{file}.csv").open(
        encoding="utf-8-sig"
    ) as source:
        for row in csv.DictReader(source):
            finals[row["game_id"].zfill(10)].append(row)

    margin, lost_boards, exact_five, exact_both = {}, {}, {}, {}
    groups = [{} for _ in range(5)]
    for game, sides in finals.items():
        high, low = sorted(sides, key=lambda s: int(s["fg3m"]), reverse=True)
        if int(high["fg3m"]) - int(low["fg3m"]) < 5:
            continue
        won = int(high["pts"]) > int(low["pts"])
        margin[game] = won
        if int(high["reb"]) >= int(low["reb"]):
            continue
        lost_boards[game] = won
        if int(high["fg3m"]) - int(low["fg3m"]) == 5:
            conceded = int(low["reb"]) - int(high["reb"])
            if conceded >= 3:
                exact_five[game] = won
            if conceded == 3:
                exact_both[game] = won
        signed = int(high["fta"]) - int(low["fta"])
        groups[bisect_right([-5, 0, 1, 5], signed)][game] = won

    first = "How often did teams with at least 5 more threes"
    second = first + " but losing the rebounding battle"
    for question, expected in [
        (first + " win", [margin]),
        (second + " win", [lost_boards]),
        (
            "What was the win rate of teams with exactly 5 more threes and at least 3 fewer rebounds",
            [exact_five],
        ),
        (
            "How often did teams that hit exactly five more threes but got outrebounded by exactly three win",
            [exact_both],
        ),
        (second + " win by FTA differential bands at -5 0 1 5", groups),
    ]:
        result = execute(translate(f"{question} in {scope}"))
        assert result.matchup["finals"] == len(finals)
        assert result.matchup["eligible"] == sum(map(len, expected))
        for row, games in zip(result.rows, expected, strict=True):
            assert set(row.game_ids) == set(games)
            assert row.value == (sum(games.values()) / len(games) if games else None)


def test_differentials_partition_eligible_sides_before_paging():
    data = season(
        [
            ("A", 1, 2, 0, 9, 0, 1),
            ("B", 1, 2, 0, 8, 0, -1),
            ("C", 1, 2, 0, -12, 0, 1),
            ("D", 1, 2, 0, -7, 0, -1),
        ]
    )
    request = translate("Teams record when they have 8 more rebounds in 2025-26")
    pooled = translate("How often do teams win when they have 8 more rebounds in 2025-26")
    result = paired_result(request, data)
    assert [(r.team_id, r.value) for r in result.rows] == [(1, 0.5), (2, 0)]
    assert result.matched.average == paired_result(pooled, data).rows[0].value == 1 / 3
    paged = paired_result(request, data, group_slice=slice(1, 2))
    assert paged.matched == result.matched and paged.rows == result.rows[1:]
    assert paired_result(request, data, drill=1).rows[0].value[0].game_id == "C"
