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


@pytest.mark.parametrize("overlap", [True, False])
def test_attempt_minimum_is_per_window_before_overlap_rank_or_page(restored_data, overlap):
    from collections import defaultdict
    from fractions import Fraction

    players = defaultdict(list)
    opponent_attempts = {}
    for year in ("2023-24", "2024-25", "2025-26"):
        with (restored_data / f"raw/team_game_stats/{year}_playoffs.csv").open() as games:
            for line in csv.DictReader(games):
                opponent_attempts[line["game_id"], line["team_id"]] = int(line["fga"])
        with (restored_data / f"raw/player_game_stats/{year}_playoffs.csv").open() as games:
            for line in csv.DictReader(games):
                if not line["game_id"].startswith("005"):
                    players[int(line["player_id"])].append(line)
    options = dict(
        season="2023-24",
        end_season="2025-26",
        season_type="Playoffs",
        metric="fg3_pct",
        calculation="rate",
        rank="desc",
        min_attempts=20,
        sequence="rolling",
        width=3,
        steps=[
            {"stat": "pts", "min_value": 8},
            {"stat": "fga", "owner": "opponent", "min_value": 70},
        ],
        overlap=overlap,
    )
    windows = []
    for player, lines in sorted(players.items()):
        lines.sort(key=lambda x: (x["game_date"], x["game_id"]), reverse=True)
        for start in range(len(lines) - 2):
            block = lines[start : start + 3]
            if not all(
                int(g["pts"]) >= 8 and opponent_attempts[g["game_id"], g["opponent_team_id"]] >= 70
                for g in block
            ):
                continue
            attempts = sum(int(g["fg3a"]) for g in block)
            makes = sum(int(g["fg3m"]) for g in block)
            if attempts >= 20:
                windows.append(
                    (
                        Fraction(makes, attempts),
                        player,
                        tuple(g["game_id"] for g in block),
                        makes,
                        attempts,
                    )
                )
    occupied = defaultdict(set)
    chosen = []
    for entry in sorted(windows, key=lambda w: -w[0]):
        _, pid, ids, _, _ = entry
        if overlap or occupied[pid].isdisjoint(ids):
            chosen.append(entry)
            occupied[pid].update(ids)
    expected_count = sum(len(ids) for ids in occupied.values())
    result = execute(PlayerGameRequest(**options))
    assert result.group_count == len(result.rows) == len(chosen) > 100
    assert result.qualified.performances == expected_count
    ties = Counter(entry[0] for entry in chosen)
    for row, (ratio, pid, ids, made, attempted) in zip(result.rows, chosen):
        assert (row.player_id, row.game_ids, row.value) == (pid, ids, float(ratio))
        assert (row.sample.numerator, row.sample.denominator) == (made, attempted)
        assert row.tied == ties[ratio]
        assert row.rank == 1 + sum(c for v, c in ties.items() if v > ratio)
    limited = answer(Page(request=PlayerGameRequest(**options, limit=1)))
    assert limited["qualified"]["performances"] == expected_count
    assert limited["group_count"] == len(chosen) and not limited["has_more"]


def test_paged_possession_metrics_rank_the_whole_field(restored_data):
    from collections import defaultdict
    from fractions import Fraction

    request = dict(
        season="2024-25",
        end_season="2026-27",
        season_type="Regular Season",
        subject="team",
        rank="desc",
        calculation="rate",
    )
    if not (restored_data / "raw/team_game_advanced/2024-25_regular_season.csv").exists():
        from nbatools.engine import EvidenceUnavailable

        with pytest.raises(EvidenceUnavailable):
            execute(PlayerGameRequest(**request, metric="pace", sequence="rolling", width=6))
        return
    grouped = defaultdict(list)
    for season in ("2024-25", "2025-26", "2026-27"):
        root = (
            restored_data / "qualified_slices/2026-27_regular_season"
            if season == "2026-27"
            else restored_data
        )
        name = season + "_regular_season.csv"

        def key(line):
            return line["game_id"], line["team_id"]

        with (root / "raw/team_game_advanced" / name).open() as stream:
            possessions = {
                key(row): (int(row["possessions"]), int(float(row["minutes"])))
                for row in csv.DictReader(stream)
            }
        with (root / "raw/team_game_stats" / name).open() as stream:
            games = {key(row): row for row in csv.DictReader(stream)}
        for (gid, team), game in games.items():
            opp = gid, game["opponent_team_id"]
            own, minutes = possessions[gid, team]
            grouped[int(team), season].append(
                (
                    game["game_date"],
                    gid,
                    int(game["pts"]),
                    int(games[opp]["pts"]),
                    own,
                    possessions[opp][0],
                    minutes,
                )
            )
    for metric, width in (("pace", 6), ("net_rating", 6), ("off_rating", 6), ("def_rating", 1)):
        candidates = []
        for (team, season), games in sorted(grouped.items()):
            games = sorted(games, reverse=width > 1)
            for i in range(len(games) - width + 1):
                block = games[i : i + width]
                pts, allowed, own, other, minutes = (sum(col) for col in list(zip(*block))[2:])
                offense, defense = Fraction(pts * 100, own), Fraction(allowed * 100, other)
                value = dict(
                    pace=Fraction(24 * (own + other), minutes),
                    off_rating=offense,
                    def_rating=defense,
                    net_rating=offense - defense,
                )[metric]
                candidates.append((value, team, tuple(g[1] for g in block)))
        candidates.sort(key=lambda x: -x[0])
        ties = Counter(c[0] for c in candidates)
        options = (
            dict(sequence="rolling", width=width)
            if width > 1
            else dict(group_by=["team", "season", "game"])
        )
        q = PlayerGameRequest(**request, metric=metric, **options)
        assert len(candidates) > 5000
        for start in (0, len(candidates) - 19):
            response = answer(Page(request=q, offset=start, generation=restored_data.name))
            assert response["group_count"] == len(candidates)
            for row, (value, team, ids) in zip(response["rows"], candidates[start:]):
                assert row["value"] == float(value)
                assert row["team_id"] == team and row["game_ids"] == list(ids)
                assert row["rank"] == 1 + sum(n for level, n in ties.items() if level > value)
                assert row["tied"] == ties[value]


def test_game_log_reports_full_credit_and_dated_scores_across_the_preview(restored_data):
    source = [r for r in rows(restored_data, "2025-26") if int(r["player_id"]) == 1628973]
    by_id = {g["game_id"]: score(g) for g in source}
    request = PlayerGameRequest(
        season="2025-26",
        season_type="Regular Season",
        metric="game_score",
        player_ids=[1628973],
        calculation="games",
        group_by="player",
        steps=[{"last": 10}],
    )

    def page(**kwargs):
        return answer(Page(request=request, generation=restored_data.name, **kwargs))["rows"][0]

    first = page()
    second = page(drill=0, offset=5, page_size=5)
    assert len(first["value"]) == len(second["value"]) == 5
    games = first["value"] + second["value"]
    assert len({g["game_id"] for g in games}) == 10
    for game in games:
        assert game["stats"]["game_score"] == by_id[game["game_id"]] / 10
    assert (
        first["sample"]["average"]
        == second["sample"]["average"]
        == sum(by_id[g["game_id"]] for g in games) / 100
    )


@pytest.mark.parametrize(
    "metric",
    [
        "usg_pct",
        "ast_pct",
        "reb_pct",
        "tov_pct",
        "double_double",
        "triple_double",
        "off_rating",
        "pace",
    ],
)
def test_game_log_credit_matches_full_and_individual_answers(restored_data, metric):
    subject = "team" if metric in {"off_rating", "pace"} else "player"
    request = PlayerGameRequest(
        season="2025-26",
        season_type="Regular Season",
        metric=metric,
        subject=subject,
        calculation="games",
        group_by=subject,
        steps=[{"last": 10}],
        **({"team_ids": [1610612752]} if subject == "team" else {"player_ids": [203999]}),
    )
    row = execute(request).rows[0]
    avg = execute(request.model_copy(update={"calculation": "average"})).rows[0]
    assert row.log_metric == metric
    assert row.sample.average == avg.value
    one = request.model_copy(
        update={"calculation": "average", "steps": (), "game_ids": (row.value[-1].game_id,)}
    )
    assert row.value[-1].stats[metric] == execute(one).rows[0].value


@pytest.mark.parametrize("metric", ["rest", "rest_advantage", "pregame_pct", "overtimes"])
def test_log_context_is_from_the_original_schedule_not_the_open_page(restored_data, metric):
    q = PlayerGameRequest(
        season="2025-26",
        season_type="Regular Season",
        subject="team",
        metric=metric,
        calculation="games",
        team_ids=[1610612743],
        group_by="team",
        steps=[{"wl": "L"}, {"last": 8}],
    )
    baseline = execute(q.model_copy(update={"calculation": "average"})).rows[0]
    row = execute(q, game_slice=slice(4, 6)).rows[0]
    assert row.game_ids == baseline.game_ids
    assert row.sample.average == baseline.value
    assert row.log_metric == metric
    assert (
        row.value[0].stats[metric]
        == execute(
            q.model_copy(
                update={"calculation": "average", "steps": (), "game_ids": (row.game_ids[4],)}
            )
        )
        .rows[0]
        .value
    )


@pytest.mark.parametrize("threshold, metric", [(2, "double_double"), (3, "triple_double")])
def test_event_leader_survives_disputed_zero_credit_appearances(restored_data, threshold, metric):
    # The two 0:00 appearances resolved by later reports have fewer
    # than two double-digit categories either way.
    counts = Counter(
        int(row["player_id"])
        for row in rows(restored_data, "2025-26")
        if sum(int(row[key]) >= 10 for key in ("pts", "reb", "ast", "stl", "blk")) >= threshold
    )
    (pid, n), (_, next_best) = counts.most_common(2)
    assert n > next_best
    q = PlayerGameRequest(
        season="2025-26",
        season_type="Regular Season",
        group_by="player",
        rank="desc",
        metric=metric,
        calculation="total",
    )
    for size in (1, 25, 50):
        result = answer(Page(request=q, page_size=size))
        top = result["rows"][0]
        assert (top["player_id"], top["value"], top["rank"], top["tied"]) == (pid, n, 1, 1)
        if not result["complete"]:
            assert result["excluded"] == 2
            evidence = top["evidence"]
            assert evidence["position_complete"] and evidence["ties_complete"]
            assert evidence["sample_complete"] and not evidence["uncertain_measures"]
