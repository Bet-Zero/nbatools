"""Independent paired-score and player CSV checks across grains and scopes."""

import csv
from collections import defaultdict

import pytest

from nbatools.engine import EvidenceUnavailable, PlayerGameRequest, execute

pytestmark = pytest.mark.needs_data
LAL, LBJ, AD, LUKA, KLEBER = 1610612747, 2544, 203076, 1629029, 1628467


def raw(root, folder, year="2025-26", kind="regular_season"):
    if year == "2026-27":
        root = root / "qualified_slices" / f"{year}_{kind}"
    with (root / "raw" / folder / f"{year}_{kind}.csv").open() as stream:
        return list(csv.DictReader(stream))


def ask(**options):
    fields = {
        "season": "2025-26",
        "season_type": "Regular Season",
        "calculation": "average",
        "metric": "pts",
    }
    return execute(PlayerGameRequest(**(fields | options)))


@pytest.mark.parametrize(
    "side,numbers", [("team", (263, 82, 228, 195)), ("opponent", (176, 63, 166, 164))]
)
def test_owner_union(restored_data, side, numbers):
    scores = {
        (r["game_id"], r["team_id"]): int(r["pts"])
        for r in raw(restored_data, "team_game_stats", "2022-23")
    }
    rows = raw(restored_data, "player_game_stats", "2022-23")
    condition = {"min_value": 125} if side == "team" else {"max_value": 110, "strict_max": True}
    result = ask(
        season="2022-23",
        steps=[
            {
                "op": "or",
                "conditions": [
                    {"stat": "pts", "min_value": 37, "strict_min": True},
                    {"stat": "ast", "min_value": 10, "strict_min": True},
                ],
            },
            {"stat": "pts", "owner": side, **condition},
        ],
    )
    expected = defaultdict(set)
    for row in rows:
        key = "team_id" if side == "team" else "opponent_team_id"
        score = scores[row["game_id"], row[key]]
        meets = score >= 125 if side == "team" else score < 110
        if meets and (int(row["pts"]) > 37 or int(row["ast"]) > 10):
            expected[int(row["player_id"])].add(row["game_id"])
    assert result.complete and expected == {r.player_id: set(r.game_ids) for r in result.rows}
    s = result.matched
    assert (s.performances, s.players, s.team_games, s.games) == numbers


def team(**options):
    return ask(**({"subject": "team", "team_ids": [LAL], "calculation": "record"} | options))


def test_participation_both_sides(restored_data):
    players = raw(restored_data, "player_game_stats")
    scores = {
        (r["game_id"], int(r["team_id"])): int(r["pts"])
        for r in raw(restored_data, "team_game_stats")
    }
    boxes = defaultdict(dict)
    for p in players:
        if int(p["team_id"]) == LAL:
            boxes[p["game_id"]][int(p["player_id"])] = int(p["pts"])
    assert len(boxes) == 82 and all(sum(row.values()) == scores[g, LAL] for g, row in boxes.items())
    both = team(
        steps=[
            {"player_id": p, "conditions": [{"stat": "pts", "min_value": 30}]} for p in [LBJ, LUKA]
        ]
    )
    selected = {g for g, box in boxes.items() if min(box.get(LBJ, 0), box.get(LUKA, 0)) >= 30}
    assert set(both.rows[0].game_ids) == selected == {"0022500485", "0022500514", "0022501007"}
    assert both.matched.wins == 3 and both.matched.losses == 0
    for state, wins, losses in [("with", 20, 23), ("without", 33, 6)]:
        expected = {g for g, box in boxes.items() if (KLEBER in box) == (state == "with")}
        selected = team(steps=[{"player_id": KLEBER, "state": state}])
        assert selected.complete and set(selected.rows[0].game_ids) == expected
        assert (selected.matched.wins, selected.matched.losses) == (wins, losses)
    assert set(
        ask(player_ids=[LBJ], steps=[{"player_id": AD, "side": "opponent"}]).rows[0].game_ids
    ) == {
        g
        for g, b in boxes.items()
        if LBJ in b
        and (g, 1610612742) in scores
        and any(r["game_id"] == g and int(r["player_id"]) == AD for r in players)
    }


@pytest.mark.parametrize(
    "season,expected", [("2025-26", (60, 1256, 364, 432)), ("2026-27", (18, 326, 122, 120))]
)
def test_absence_is_on_requested_side(restored_data, season, expected):
    players = raw(restored_data, "player_game_stats", season)
    cutoff = "2026-12-04" if season == "2026-27" else None
    players = [p for p in players if not cutoff or p["game_date"] <= cutoff]
    davis = {(r["game_id"], r["team_id"]) for r in players if int(r["player_id"]) == AD}
    rows = [
        r
        for r in players
        if int(r["player_id"]) == LBJ and (r["game_id"], r["team_id"]) not in davis
    ]
    request = ask(
        player_ids=[LBJ],
        season=season,
        end_date=cutoff,
        steps=[{"player_id": AD, "state": "without"}],
    )
    assert (
        request.complete
        and request.notes
        and set(request.rows[0].game_ids) == {r["game_id"] for r in rows}
    )
    assert (len(rows), *(sum(int(r[k]) for r in rows) for k in ["pts", "reb", "ast"])) == expected
    assert (
        request.matched.performances,
        *(request.matched.totals[k] for k in ["pts", "reb", "ast"]),
    ) == expected
    if season == "2025-26":
        assert "0022500078" in request.rows[0].game_ids


def test_denver_and_shooting(restored_data):
    rows = raw(restored_data, "player_game_stats")
    triple = {
        r["game_id"]
        for r in rows
        if r["player_id"] == "203999"
        and sum(int(r[k]) >= 10 for k in ["pts", "ast", "reb", "stl", "blk"]) >= 3
    }
    result = team(
        team_ids=[1610612743],
        steps=[{"player_id": 203999, "conditions": [{"stat": "triple_double", "min_value": 1}]}],
    )
    assert set(result.rows[0].game_ids) == triple
    assert (result.matched.wins, result.matched.losses) == (24, 10)
    result = ask(
        player_ids=[LUKA],
        steps=[{"wl": "W"}, {"stat": "ast", "min_value": 5}],
        metric="fg_pct",
        calculation="rate",
    )
    winners = {
        r["game_id"]
        for r in raw(restored_data, "team_game_stats")
        if int(r["team_id"]) == LAL and r["wl"] == "W"
    }
    subset = [
        r
        for r in rows
        if int(r["player_id"]) == LUKA and int(r["ast"]) >= 5 and r["game_id"] in winners
    ]
    assert set(result.rows[0].game_ids) == {r["game_id"] for r in subset}
    assert (
        (result.matched.numerator, result.matched.denominator)
        == tuple(sum(int(r[k]) for r in subset) for k in ("fgm", "fga"))
        == (414, 872)
    )
    assert result.rows[0].value == 414 / 872


def test_endpoints_of_coverage(restored_data):
    games = raw(restored_data, "team_game_stats", "1996-97", "playoffs")
    for opponents, record in [(None, (15, 4)), ([1610612762], (4, 2))]:
        chi = team(
            season="1996-97", season_type="Playoffs", team_ids=[1610612741], opponent_ids=opponents
        )
        assert (chi.matched.wins, chi.matched.losses) == record
        assert set(chi.rows[0].game_ids) == {
            r["game_id"]
            for r in games
            if r["team_abbr"] == "CHI" and (not opponents or r["opponent_team_abbr"] == "UTA")
        }
    result = ask(
        season="2026-27",
        end_date="2026-12-04",
        player_ids=[1641705],
        calculation="total",
        metric="blk",
    )
    assert (result.matched.performances, result.rows[0].value) == (22, 82)
    if (restored_data / "metadata/team-turnovers/2026-27_regular_season.json").exists():
        lal = team(season="2026-27", end_date="2026-12-10", calculation="total", metric="tov")
        assert lal.complete and lal.rows[0].value == 390
        assert any("team-only" in note for note in lal.notes)
        return
    with pytest.raises(EvidenceUnavailable):
        team(season="2026-27", calculation="total", metric="tov")
    with pytest.raises(EvidenceUnavailable):
        ask(season="2026-27", player_ids=[1641705], calculation="rate", metric="usg_pct")


@pytest.mark.parametrize(
    "extra",
    [
        {"team_ids": [LAL, 123]},
        {"opponent_ids": [123]},
        {"game_ids": ["0000001234"]},
        {"steps": [{"side": "team", "ids": [123]}]},
    ],
)
def test_unknown_identity_never_becomes_empty(extra):
    with pytest.raises(EvidenceUnavailable):
        ask(player_ids=[LBJ], **extra)
    assert ask(player_ids=[LBJ], team_ids=[1610612738]).matched.performances == 0


def test_cutoff_is_not_a_completed_range(restored_data):
    from datetime import date, timedelta

    cutoff = max(date.fromisoformat(g["game_date"]) for g in raw(restored_data, "games", "2026-27"))
    r = ask(season="2026-27", player_ids=[LBJ], end_date=cutoff + timedelta(days=4))
    assert r.cutoff == cutoff and r.notes and not r.complete
    earlier = ask(season="2026-27", player_ids=[LBJ], end_date="2026-12-08")
    assert earlier.complete == (cutoff >= date(2026, 12, 8))


@pytest.mark.parametrize(
    "pid,metric,ids,expected",
    [
        (203999, "game_score", {"0022500340", "0022501147"}, 35),
        (1630202, "ts_pct", {"0022500106", "0022500338"}, 15 / 26),
    ],
)
def test_mathematical_ties_survive_fractional_weights(pid, metric, ids, expected):
    result = ask(
        player_ids=[pid], metric=metric, game_ids=sorted(ids), group_by="game", rank="desc"
    )
    assert len(result.rows) == 2
    assert all((r.rank, r.tied, r.value) == (1, 2, expected) for r in result.rows)


def test_verified_zero_attempts_do_not_make_a_rate_filter_incomplete(restored_data):
    expected = defaultdict(dict)
    for row in raw(restored_data, "player_game_stats", "2026-27"):
        shots = int(row["fg3a"])
        if int(row["pts"]) >= 5 and shots > 0 and 5 * int(row["fg3m"]) >= 2 * shots:
            expected[int(row["player_id"])][row["game_id"]] = int(row["pts"])
    result = ask(
        season="2026-27",
        steps=[dict(stat="pts", min_value=5), dict(stat="fg3_pct", min_value=0.40)],
        calculation="total",
        rank="desc",
    )
    assert result.complete and not result.excluded
    assert result.group_count == len(expected)
    totals = {pid: sum(log.values()) for pid, log in expected.items()}
    for row in result.rows:
        assert set(row.game_ids) == set(expected[row.player_id])
        assert row.value == totals[row.player_id]
        assert row.rank == 1 + sum(n > row.value for n in totals.values())
        assert row.tied == sum(n == row.value for n in totals.values())


def test_full_team_turnovers_are_bound_to_the_qualified_slice(restored_data):
    import json

    from nbatools.data.team_turnovers import approved_turnovers

    proof = restored_data / "metadata/team-turnovers/2026-27_regular_season.json"
    if not proof.is_file():
        # Even without that source, player turnover credits and corrections stand.
        for gid, pid, n in [("0022600302", 1629660, 3), ("0022600330", 1642383, 2)]:
            result = ask(
                season="2026-27",
                player_ids=[pid],
                game_ids=[gid],
                metric="tov",
                calculation="total",
            )
            assert result.rows[0].value == n
        return
    source = restored_data / "raw/team_turnover_sources/2026-27_regular_season/base.json"
    official = json.loads(source.read_bytes())["resultSets"][0]
    sides = [dict(zip(official["headers"], r, strict=True)) for r in official["rowSet"]]
    full = {(s["GAME_ID"], s["TEAM_ID"]): s["TOV"] for s in sides}
    current = team(season="2026-27", metric="tov", calculation="total")
    games = {gid: total for (gid, tid), total in full.items() if tid == LAL}
    assert current.complete and sorted(current.rows[0].game_ids) == sorted(games)
    assert current.rows[0].value == sum(games.values())
    for side in ("team", "opponent"):
        result = team(
            season="2026-27",
            team_ids=None,
            metric="tov",
            calculation="total",
            steps=[dict(owner=side, stat="tov", min_value=14)],
        )
        expected = defaultdict(dict)
        for r in raw(restored_data, "team_game_stats", "2026-27"):
            gid, tid = r["game_id"], int(r["team_id"])
            target = tid if side == "team" else int(r["opponent_team_id"])
            if full[gid, target] >= 14:
                expected[tid][gid] = full[gid, tid]
        assert result.complete and result.group_count == len(expected) == 30
        for row in result.rows:
            assert set(row.game_ids) == set(expected[row.team_id])
            assert row.value == sum(expected[row.team_id].values())
    across = team(season="2025-26", end_season="2026-27", metric="tov", calculation="total")
    expected = sum(
        int(r["tov"])
        for year in ("2025-26", "2026-27")
        for r in raw(restored_data, "player_game_stats", year)
        if int(r["team_id"]) == LAL
    )
    assert across.complete and across.rows[0].value == expected
    assert any("player credits" in note for note in across.notes)
    # A different schedule invalidates the extension even if dates and games are unchanged.
    folder = restored_data / "qualified_slices/2026-27_regular_season"
    receipt = json.loads((folder / "receipt.json").read_bytes())
    receipt["source_schedule_sha256"] = "0" * 64
    assert approved_turnovers("2026-27", "Regular Season", receipt, None, None) is None


def test_named_players_explain_selection_on_the_correct_side(restored_data):
    log = team(
        calculation="games",
        steps=[
            dict(
                op="and",
                conditions=[
                    dict(player_id=p, conditions=[dict(stat="pts", min_value=30)])
                    for p in (LBJ, LUKA)
                ],
            )
        ],
    )
    scores = {
        (r["game_id"], int(r["player_id"])): int(r["pts"])
        for r in raw(restored_data, "player_game_stats")
        if int(r["team_id"]) == LAL
    }
    assert len(log.rows[0].value) == 3
    for game in log.rows[0].value:
        assert [r.player_id for r in game.participants] == [LBJ, LUKA]
        for player in game.participants:
            assert player.side == "team" and player.appearance_team_abbr == "LAL"
            assert player.participation == "played"
            assert player.stats["pts"] == scores[game.game_id, player.player_id] >= 30
    game = (
        ask(
            player_ids=[LBJ],
            game_ids=["0022500078"],
            calculation="games",
            steps=[
                dict(player_id=AD, state="without"),
                dict(player_id=AD, side="opponent"),
            ],
        )
        .rows[0]
        .value[0]
    )
    absent, opponent = game.participants
    assert absent.player_id == opponent.player_id == AD
    assert absent.side == "team" and absent.participation == "did_not_play" and not absent.stats
    assert opponent.side == "opponent" and opponent.participation == "played"
    assert opponent.appearance_team_abbr == absent.appearance_team_abbr == "DAL"
    split = team(calculation="games", split_by_player=KLEBER)
    present = {row.group["presence"]: row.value for row in split.rows}
    reports = {
        r["game_id"].zfill(10): round(float(r["source_minutes"]) * 60)
        for r in raw(restored_data, "player_game_availability")
        if int(r["player_id"]) == KLEBER
        and r["source_minutes"]
        and 0 < float(r["source_minutes"]) < 1
    }
    assert reports == {"0022500708": 59, "0022500855": 1, "0022501038": 9}
    assert {
        g.game_id: g.participants[0].stats["appearance_seconds"]
        for g in present["with"]
        if "appearance_seconds" in g.participants[0].stats
    } == reports
    short = ask(calculation="games", player_ids=[KLEBER], game_ids=["0022500855", "0022501038"])
    assert [(g.stats["minutes"], g.stats["appearance_seconds"]) for g in short.rows[0].value] == [
        (0, 9),
        (0, 1),
    ]
    assert all(game.participants[0].participation == "did_not_play" for game in present["without"])


def test_named_participant_context_attaches_to_the_correct_side(restored_data):
    harper = 1642844
    with (restored_data / "raw/rosters/2025-26.csv").open() as file:
        roster = [r for r in csv.DictReader(file) if int(r["player_id"]) == harper]
    assert {(r["position"], r["experience_years"]) for r in roster} == {("G", "0")}
    roles = {
        r["game_id"].zfill(10): (int(r["team_id"]), int(r["starter_flag"]))
        for r in raw(restored_data, "player_game_starter_roles")
        if int(r["player_id"]) == harper and r["role_source_trusted"] == "1"
    }
    lines = {
        r["game_id"]: r
        for r in raw(restored_data, "player_game_stats")
        if int(r["player_id"]) == harper and int(r["pts"]) >= 14
    }
    scores = {
        gid: int(r["pts"]) for gid, r in lines.items() if roles[gid] == (int(r["team_id"]), 0)
    }
    assert len(scores) == 23
    conditions = [
        dict(field="role", value="bench"),
        dict(field="position", value="G"),
        dict(field="rookie", value="yes"),
        dict(stat="pts", min_value=14),
    ]
    teams = raw(restored_data, "team_game_stats")
    for side, column in [("team", "team_id"), ("opponent", "opponent_team_id")]:
        step = dict(player_id=harper, side=side, conditions=conditions)
        expected = {
            g["game_id"]: g
            for g in teams
            if g["game_id"] in scores and g[column] == lines[g["game_id"]]["team_id"]
        }
        answer = team(team_ids=None, group_by="all", calculation="games", steps=[step])
        assert answer.complete and answer.matched.games == answer.matched.team_games == 23
        assert answer.matched.wins == sum(g["wl"] == "W" for g in expected.values())
        assert set(answer.rows[0].game_ids) == set(expected)
        for g in answer.rows[0].value:
            assert str(g.team_id) == expected[g.game_id]["team_id"]
            assert not {"role", "position", "rookie"}.intersection(g.stats)
            (participant,) = g.participants
            assert participant.player_id == harper and participant.side == side
            for key, value in [
                ("role", "bench"),
                ("position", "G"),
                ("rookie", "yes"),
                ("pts", scores[g.game_id]),
            ]:
                assert participant.stats[key] == value


def test_negating_a_named_player_measure_cannot_admit_an_undefined_rate(restored_data):
    step = dict(player_id=KLEBER, conditions=[dict(stat="fg_pct", min_value=0.5)])
    for predicate in (step, dict(op="not", conditions=[step])):
        result = team(game_ids=["0022500855"], steps=[predicate])
        assert result.complete and not result.matched.games
    # A verified absence still fails the positive participation condition.
    known_absence = dict(player_id=AD, conditions=[dict(field="role", value="starter")])
    inverse = team(game_ids=["0022500078"], steps=[dict(op="not", conditions=[known_absence])])
    assert inverse.complete and inverse.matched.games == 1


def test_player_board_for_missed_games_over_a_trade_and_three_seasons(restored_data):
    seasons = ("2023-24", "2024-25", "2025-26")
    appearances, sides, scoring = [], [], []
    for season in seasons:
        for kind in ("regular_season", "playoffs"):
            for r in raw(restored_data, "player_game_stats", season, kind):
                if int(r["player_id"]) == AD:
                    assert float(r["minutes"]) > 0
                    appearances.append((r["game_date"], int(r["team_id"])))
                if kind == "regular_season" and int(r["team_id"]) == LAL and int(r["pts"]) > 0:
                    assert float(r["minutes"]) > 0
                    scoring.append(r)
        sides.extend(
            r for r in raw(restored_data, "team_game_stats", season) if int(r["team_id"]) == LAL
        )
    # Use the nearest real appearances on the calendar in either competition.
    eligible, unresolved = set(), set()
    for game in sides:
        date, gid = game["game_date"], game["game_id"]
        if (date, LAL) in appearances:
            continue
        prior = max((a for a in appearances if a[0] <= date), default=None)
        following = min((a for a in appearances if a[0] >= date), default=None)
        if not prior or not following or prior[1] != following[1]:
            unresolved.add(gid)
        elif prior[1] == LAL:
            eligible.add(gid)
    expected = defaultdict(dict)
    for row in scoring:
        if row["game_id"] in eligible:
            expected[int(row["player_id"])][row["game_id"]] = int(row["pts"])
    output = ask(
        season=seasons[0],
        end_season=seasons[-1],
        calculation="total",
        team_ids=[LAL],
        steps=[dict(player_id=AD, state="missed"), dict(stat="pts", min_value=1)],
        rank="desc",
    )
    assert len(eligible) == output.matched.games == 9
    assert not output.complete and output.excluded == sum(
        r["game_id"] in unresolved for r in scoring
    )
    assert {r.player_id for r in output.rows} == set(expected)
    ordered = sorted((sum(group.values()) for group in expected.values()), reverse=True)
    for row in output.rows:
        assert set(row.game_ids) == set(expected[row.player_id])
        assert row.value == sum(expected[row.player_id].values())
        assert (row.rank, row.tied) == (1 + ordered.index(row.value), ordered.count(row.value))
