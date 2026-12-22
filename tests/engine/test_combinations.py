import csv
from collections import defaultdict
from fractions import Fraction

import pytest

from nbatools.engine import PlayerGameRequest, execute


@pytest.mark.needs_data
def test_additional_combinations(restored_data):
    def read(folder):
        with (restored_data / "raw" / folder / "2023-24_regular_season.csv").open() as f:
            return list(csv.DictReader(f))

    games = {r["game_id"]: r for r in read("games")}
    assert len(games) == 1230 and all(r["is_final"] == "1" for r in games.values())
    players = sorted(
        read("player_game_stats"), key=lambda r: (r["game_date"], r["game_id"]), reverse=True
    )

    def check(sample, rows, stat):
        total = sum(int(r[stat]) for r in rows)
        assert sample.performances == len(rows) and sample.players == len(
            {r["player_id"] for r in rows}
        )
        assert sample.total == total and sample.average == total / len(rows)

    def run(**kwargs):
        result = execute(
            PlayerGameRequest(season="2023-24", season_type="Regular Season", rank="asc", **kwargs)
        )
        assert result.generation == restored_data.name and result.cutoff.isoformat() == max(
            r["game_date"] for r in games.values()
        )
        return result

    jokic = [r for r in players if r["player_id"] == "203999"]
    assert len(jokic) == 79 and all(float(r["minutes"]) > 0 for r in jokic)
    filters = [{"stat": "reb", "min_value": 12}, {"stat": "ast", "min_value": 10}]
    window = [{"last": 8}]
    for first, expected in [(False, [(2, 68), (6, 156)]), (True, [(1, 36), (2, 45)])]:
        selected = [
            r
            for r in (jokic[:8] if first else jokic)
            if int(r["reb"]) >= 12 and int(r["ast"]) >= 10
        ][:8]
        for limit in (None, 1):
            result = run(
                player_ids=[203999],
                metric="pts",
                calculation="total",
                group_by="player_venue",
                limit=limit,
                steps=window + filters if first else filters + window,
            )
            check(result.matched, selected, "pts")
            assert (
                result.matched == result.qualified
                and result.group_count == 2
                and len(result.rows) == (limit or 2)
            )
            for i, row in enumerate(result.rows):
                side = ["away", "home"][i]
                subset = [
                    r for r in selected if games[r["game_id"]][side + "_team_id"] == r["team_id"]
                ]
                check(row.sample, subset, "pts")
                assert (row.player_id, row.venue, row.rank, row.tied) == (203999, side, i + 1, 1)
                assert row.game_ids == tuple(r["game_id"] for r in subset)
                assert (len(subset), row.value) == expected[i] and row.value == row.sample.total
            print(first, limit, result.matched)
    eligible = defaultdict(list)
    for r in players:
        if int(r["pts"]) >= 18 and int(r["reb"]) >= 6:
            assert float(r["minutes"]) > 0
            eligible[int(r["player_id"])].append(r)
    values = {
        pid: Fraction(sum(int(r["ast"]) for r in rows), len(rows))
        for pid, rows in eligible.items()
        if len(rows) >= 12
    }
    order = sorted(values, key=lambda pid: (values[pid], pid))
    result = run(
        metric="ast",
        calculation="average",
        minimum=12,
        steps=[{"stat": "pts", "min_value": 18}, {"stat": "reb", "min_value": 6}],
    )
    check(result.matched, [r for rows in eligible.values() for r in rows], "ast")
    check(result.qualified, [r for pid in order for r in eligible[pid]], "ast")
    assert result.group_count == len(order) and [r.player_id for r in result.rows] == order
    for row in result.rows:
        rows = eligible[row.player_id]
        check(row.sample, rows, "ast")
        assert row.game_ids == tuple(r["game_id"] for r in rows)
        value = values[row.player_id]
        assert row.value == float(value) and row.rank == 1 + sum(v < value for v in values.values())
        assert row.tied == sum(v == value for v in values.values())
    print(result.qualified, "tied rows", sum(r.tied > 1 for r in result.rows))


@pytest.mark.needs_data
def test_historical_missing_labels_preserve_player_ids(restored_data):
    result = execute(
        PlayerGameRequest(
            season="1996-97",
            season_type="Regular Season",
            player_ids=[2179],
            metric="pts",
            calculation="count",
            steps=[{"stat": "pts", "min_value": 0}],
        )
    )
    assert result.rows[0].player_id == 2179
    assert result.rows[0].game_ids == ("0029600272", "0029600229", "0029600039")
