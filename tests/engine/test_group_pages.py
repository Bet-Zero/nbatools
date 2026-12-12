"""Page and drill from the full field, including results too large to materialize."""

import csv
from collections import Counter

import pytest

from nbatools.engine import PlayerGameRequest, execute
from nbatools.engine.page import Page, answer

pytestmark = pytest.mark.needs_data


def rows(root, season):
    with (root / f"raw/player_game_stats/{season}_regular_season.csv").open() as data:
        yield from csv.DictReader(data)


def score(line):
    # Integer tenths, independent of the shared vector calculation.
    return (
        10 * int(line["pts"])
        + 4 * int(line["fgm"])
        - 7 * int(line["fga"])
        - 4 * (int(line["fta"]) - int(line["ftm"]))
        + 7 * int(line["oreb"])
        + 3 * int(line["dreb"])
        + 10 * int(line["stl"])
        + 7 * int(line["ast"])
        + 7 * int(line["blk"])
        - 4 * int(line["pf"])
        - 10 * int(line["tov"])
    )


def test_league_games_count_rank_and_page(restored_data):
    # The later rotation packets confirm two 0:00 substitutions.
    folder = restored_data / "raw/rotation_evidence/2025-26_regular_season"
    missing = {
        gid
        for gid in ("0022500568", "0022500641")
        if not (folder / f"{gid}-gamerotation.json").is_file()
    }
    games = list(rows(restored_data, "2025-26"))
    # For the early backup compare at minimum 1 point to avoid depending
    # on either missing appearance. Keep the later complete population intact.
    if missing:
        games = [r for r in games if int(r["pts"]) >= 1]
    expected = sorted([(-score(g), int(g["player_id"]), g["game_id"]) for g in games])
    ties = Counter(e[0] for e in expected)
    opts = dict(
        season="2025-26",
        season_type="Regular Season",
        group_by=["player", "game"],
        rank="desc",
        metric="game_score",
        calculation="total",
        steps=[dict(stat="pts", min_value=1)] if missing else [],
    )
    request = PlayerGameRequest(**opts)
    for offset in (0, 1167, len(expected) - 4):
        actual = answer(
            Page(request=request, generation=restored_data.name, offset=offset, page_size=7)
        )
        assert actual["group_count"] == actual["qualified"]["performances"] == len(expected) > 20000
        assert actual["has_more"] == (offset + 7 < len(expected))
        assert len(actual["rows"]) == len(expected[offset : offset + 7])
        for row, (minus, pid, gid) in zip(actual["rows"], expected[offset : offset + 7]):
            assert row["game_ids"] == [gid] and row["player_id"] == pid
            assert row["value"] == -minus / 10
            assert row["rank"] == 1 + sum(n for k, n in ties.items() if k < minus)
            assert row["tied"] == ties[minus]
    small = execute(PlayerGameRequest(**opts, limit=8))
    assert small.group_count == len(expected) and len(small.rows) == 8
    assert small.qualified.performances == len(expected)
    drill = answer(Page(request=request, generation=restored_data.name, drill=1168))
    value, player, gid = expected[1168]
    (row,) = drill["rows"]
    assert row["value"][0]["game_id"] == gid and row["player_id"] == player
    assert row["answer_value"] == -value / 10


def test_multiseason_ordering_uses_source_chronology_and_teams(restored_data):
    opts = dict(
        season="2006-07",
        end_season="2008-09",
        season_type="Regular Season",
        metric="pts",
        calculation="total",
        team_ids=[1610612760],
        steps=[dict(stat="pts", min_value=25)],
        rank="desc",
    )
    selected = [
        r
        for year in ("2006-07", "2007-08", "2008-09")
        for r in rows(restored_data, year)
        if r["team_id"] == "1610612760" and int(r["pts"]) >= 25
    ]
    totals = Counter()
    for r in selected:
        totals[int(r["player_id"])] += int(r["pts"])
    result = execute(PlayerGameRequest(**opts))
    assert result.complete and {r.player_id: r.value for r in result.rows} == totals
    assert result.rows[0].team_abbrs == ("OKC", "SEA")
    for group in result.rows:
        expected = [
            (r["game_date"], r["game_id"])
            for r in selected
            if int(r["player_id"]) == group.player_id
        ]
        assert group.game_ids == tuple(gid for _, gid in sorted(expected, reverse=True))


@pytest.mark.parametrize("overlap", [True, False])
def test_ranked_windows_never_cross_a_person_or_failed_threshold(restored_data, overlap):
    from collections import defaultdict

    raw = defaultdict(list)
    for r in rows(restored_data, "2025-26"):
        raw[int(r["player_id"])].append(r)
    windows = []
    for pid, games in sorted(raw.items()):
        games.sort(key=lambda r: (r["game_date"], r["game_id"]), reverse=True)
        for start in range(len(games) - 2):
            block = games[start : start + 3]
            if all(int(r["pts"]) >= 8 for r in block):
                windows.append(
                    (sum(int(r["ast"]) for r in block), pid, tuple(r["game_id"] for r in block))
                )
    windows.sort(key=lambda x: -x[0])
    assert len(windows) > 3000
    if not overlap:
        occupied = defaultdict(set)
        chosen = []
        for row in windows:
            n, pid, ids = row
            if occupied[pid].isdisjoint(ids):
                occupied[pid].update(ids)
                chosen.append(row)
        windows = chosen
    ties = Counter(w[0] for w in windows)
    request = PlayerGameRequest(
        season="2025-26",
        season_type="Regular Season",
        steps=[{"stat": "pts", "min_value": 8}],
        metric="ast",
        calculation="average",
        sequence="rolling",
        width=3,
        overlap=overlap,
        rank="desc",
    )
    for start in (0, 512, len(windows) - 11):
        result = answer(Page(request=request, generation=restored_data.name, offset=start))
        assert result["complete"] and result["group_count"] == len(windows)
        for row, (n, pid, ids) in zip(result["rows"], windows[start:]):
            assert (row["player_id"], row["game_ids"], row["value"]) == (pid, list(ids), n / 3)
            assert row["tied"] == ties[n] and row["rank"] == 1 + sum(
                c for v, c in ties.items() if v > n
            )
    index = 203
    logged = answer(Page(request=request, generation=restored_data.name, drill=index))
    (row,) = logged["rows"]
    assert tuple(g["game_id"] for g in row["value"]) == windows[index][2]
    assert sum(g["ast"] for g in row["value"]) == windows[index][0]
