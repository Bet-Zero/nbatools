"""Independent checks of team time and rate ranking using original box records."""

import csv
from collections import defaultdict
from fractions import Fraction

import pytest

from nbatools.engine import PlayerGameRequest, execute

pytestmark = pytest.mark.needs_data
SEASON = "2026-27"
SCOPE = SEASON + "_regular_season"


def rows(root, kind, stem=SCOPE):
    with (root / "raw" / kind / (stem + ".csv")).open() as stream:
        yield from csv.DictReader(stream)


def ask(**fields):
    return execute(PlayerGameRequest(season=SEASON, season_type="Regular Season", **fields))


def box_time(players):
    """Accumulate the precise player logs, independently of the team clock file."""
    ticks = defaultdict(int)
    for row in players:
        ticks[row["game_id"], row["team_id"]] += round(600 * float(row["minutes"]))
    return ticks


def test_overtime_clock_on_either_side(restored_data):
    folder = restored_data / "qualified_slices" / SCOPE
    people = list(rows(folder, "player_game_stats"))
    ticks = box_time(people)
    if not (folder / "raw/team_game_advanced" / (SCOPE + ".csv")).exists():
        # Only reported box minutes are available on the original pinned slice.
        result = ask(subject="team", metric="minutes", calculation="total", group_by="all")
        assert result.rows[0].value == sum(
            float(r["minutes"]) for r in rows(folder, "team_game_stats")
        )
        assert any("reported box" in n for n in result.notes)
        return
    overtime = {k for k, value in ticks.items() if value > 240 * 600}
    for subject, owner in (("team", "subject"), ("player", "team"), ("player", "opponent")):
        result = ask(
            subject=subject,
            metric="pts",
            calculation="games",
            group_by="all",
            steps=[dict(stat="minutes", min_value=240, strict_min=True, owner=owner)],
        )
        assert result.complete
        sample = result.rows[0].value
        assert {(g.game_id, str(g.team_id)) for g in sample} == overtime
        if subject == "team":
            assert all(g.stats["minutes"] == ticks[g.game_id, str(g.team_id)] / 600 for g in sample)
        else:
            assert {(g.game_id, str(g.player_id)) for g in sample} == {
                (r["game_id"], r["player_id"])
                for r in people
                if (r["game_id"], r["team_id"]) in overtime
            }


def test_filtered_usage_leaderboard_with_verified_clocks(restored_data):
    if not (restored_data / "metadata/team-turnovers" / (SCOPE + ".json")).exists():
        from nbatools.data.player_games import CoverageGap

        with pytest.raises(CoverageGap, match="team turnovers"):
            ask(metric="usg_pct", calculation="rate", player_ids=[1641705])
        return
    folder = restored_data / "qualified_slices" / SCOPE
    people = list(rows(folder, "player_game_stats"))
    ticks = box_time(people)
    teams = {(r["game_id"], r["team_id"]): r for r in rows(folder, "team_game_stats")}
    for r in rows(restored_data, "team_game_turnovers"):
        teams[r["game_id"], r["team_id"]]["tov"] = r["tov"]
    reserves = {
        (r["game_id"], r["team_id"], r["player_id"])
        for r in rows(restored_data, "player_game_starter_roles")
        if r["starter_flag"] == "0"
    }
    guards = {r["player_id"] for r in rows(folder, "rosters", SEASON) if "G" in r["position"]}
    young = {
        r["player_id"]
        for r in rows(restored_data, "player_service", SEASON)
        if int(r["experience_years"]) <= 2
    }
    expected = defaultdict(list)
    for r in people:
        gid, side, pid = r["game_id"], r["team_id"], r["player_id"]
        if (
            (gid, side, pid) in reserves
            and pid in guards & young
            and int(teams[gid, r["opponent_team_id"]]["tov"]) >= 15
        ):
            expected[int(pid)].append(r)

    def actions(records):
        return sum(
            int(r["tov"]) + int(r["fga"]) + Fraction(11, 25) * int(r["fta"]) for r in records
        )

    values = {}
    for key, group in expected.items():
        if len(group) < 3:
            continue
        sides = [(r["game_id"], r["team_id"]) for r in group]
        time = sum(ticks[k] for k in sides)
        minutes = sum(round(float(r["minutes"]) * 600) for r in group)
        numerator = actions(group)
        denominator = actions(teams[k] for k in sides) * Fraction(5 * minutes, time)
        values[key] = (100 * numerator / denominator, numerator, denominator, time / 600)
    result = ask(
        calculation="rate",
        metric="usg_pct",
        rank="desc",
        minimum=3,
        steps=[
            dict(field="role", value="bench"),
            dict(field="position", value="G"),
            dict(stat="experience_years", max_value=2),
            dict(stat="tov", owner="opponent", min_value=15),
        ],
    )
    assert result.complete and result.matched.performances == sum(map(len, expected.values()))
    assert result.qualified.performances == sum(len(expected[p]) for p in values)
    assert {r.player_id for r in result.rows} == set(values)
    scores = sorted((v[0] for v in values.values()), reverse=True)
    for answer in result.rows:
        score, numerator, denominator, time = values[answer.player_id]
        selected = sorted(expected[answer.player_id], key=lambda r: r["game_date"], reverse=True)
        assert answer.game_ids == tuple(r["game_id"] for r in selected)
        assert (answer.rank, answer.tied) == (scores.index(score) + 1, scores.count(score))
        assert answer.value == float(score)
        assert answer.sample.numerator == float(numerator)
        assert answer.sample.denominator == float(denominator)
        assert answer.sample.totals["team_minutes"] == time

    # Follow an actual later page into a small log. The full group is unchanged.
    checked = result.rows[22]
    page = execute(result.request, drill=22, game_slice=slice(1, 3)).rows[0]
    assert page.sample == checked.sample
    assert [game.game_id for game in page.value] == list(checked.game_ids[1:3])
    for game in page.value:
        gid = game.game_id
        box = next(r for r in expected[page.player_id] if r["game_id"] == gid)
        key = gid, box["team_id"]
        stats = game.stats
        opponent = teams[gid, box["opponent_team_id"]]
        assert stats["opp_tov"] == int(opponent["tov"]) >= 15
        assert stats["team_tov"] == int(teams[key]["tov"])
        assert "G" in stats["position"] and stats["role"] == "bench"
        assert stats["experience_years"] <= 2
        assert stats["team_minutes"] == ticks[key] / 600
        time = 5 * round(600 * float(box["minutes"]))
        assert stats["usg_pct"] == float(
            100 * actions([box]) * ticks[key] / (actions([teams[key]]) * time)
        )


def test_single_game_rating_predicates_and_extremes(restored_data):
    from nbatools.data.player_games import CoverageGap

    lookup = dict(
        subject="team",
        metric="pace",
        calculation="low",
        rank="desc",
        steps=[
            dict(stat="net_rating", min_value=0, strict_min=True),
            dict(stat="def_rating", owner="opponent", max_value=120),
        ],
    )
    folder = restored_data / "qualified_slices" / SCOPE
    if not (folder / "raw/team_game_advanced" / (SCOPE + ".csv")).exists():
        with pytest.raises(CoverageGap, match="possessions"):
            ask(**lookup)
        return
    game_data = list(rows(folder, "team_game_advanced"))
    possessions = {(r["game_id"], r["team_id"]): int(r["possessions"]) for r in game_data}
    clocks = box_time(rows(folder, "player_game_stats"))
    teams = {(r["game_id"], r["team_id"]): r for r in rows(folder, "team_game_stats")}
    expected = defaultdict(dict)
    for (gid, tid), box in teams.items():
        opp = gid, box["opponent_team_id"]
        n, m = possessions[gid, tid], possessions[opp]
        own, their = int(box["pts"]), int(teams[opp]["pts"])
        if own * m > their * n and 100 * own <= 120 * n:
            expected[int(tid)][gid] = Fraction(24 * (n + m) * 5 * 600, clocks[gid, tid])
    result = ask(**lookup)
    values = sorted((min(v.values()) for v in expected.values()), reverse=True)
    assert result.complete and result.matched.team_games == sum(map(len, expected.values()))
    assert {r.team_id for r in result.rows} == set(expected)
    for row in result.rows:
        answers = expected[row.team_id]
        assert set(row.game_ids) == set(answers)
        assert row.value == float(min(answers.values()))
        assert row.rank == 1 + values.index(min(answers.values()))
        assert row.tied == values.count(min(answers.values()))
    drill = execute(result.request, drill=0).rows[0]
    for g in drill.value:
        assert g.stats["net_rating"] > 0 and g.stats["opp_def_rating"] <= 120
        assert g.stats["pace"] == float(expected[drill.team_id][g.game_id])


def test_game_rates_as_conditions_with_opponent_measure_and_tied_clocks(restored_data):
    folder = restored_data / "qualified_slices" / SCOPE
    if not (restored_data / "metadata/team-turnovers" / (SCOPE + ".json")).exists():
        # A missing input cannot turn into a match, even via negation.
        result = ask(
            calculation="count",
            metric="pts",
            steps=[dict(op="not", conditions=[dict(stat="usg_pct", min_value=10)])],
        )
        assert not result.complete and not result.matched.games and result.excluded > 0
        return
    people = list(rows(folder, "player_game_stats"))
    teams = {(r["game_id"], r["team_id"]): r for r in rows(folder, "team_game_stats")}
    possessions = {
        (r["game_id"], r["team_id"]): int(r["possessions"])
        for r in rows(folder, "team_game_advanced")
    }
    turnovers = {
        (r["game_id"], r["team_id"]): int(r["tov"])
        for r in rows(restored_data, "team_game_turnovers")
    }
    ticks = box_time(people)

    def actions(box, turnovers):
        return int(box["fga"]) + Fraction(11, 25) * int(box["fta"]) + turnovers

    expected = defaultdict(dict)
    for r in people:
        time = round(600 * float(r["minutes"]))
        if time < 15 * 600:
            continue
        gid, pid = r["game_id"], int(r["player_id"])
        side, opp = (gid, r["team_id"]), (gid, r["opponent_team_id"])
        share = Fraction(5 * time, ticks[side])
        usage = 100 * actions(r, int(r["tov"])) / (share * actions(teams[side], turnovers[side]))
        rating = Fraction(100 * int(teams[opp]["pts"]), possessions[opp])
        if usage >= 20 and rating >= 108:
            expected[pid][gid] = usage
    result = ask(
        metric="usg_pct",
        calculation="high",
        rank="desc",
        steps=[
            dict(stat="usg_pct", min_value=20),
            dict(stat="minutes", min_value=15),
            dict(stat="off_rating", owner="opponent", min_value=108),
        ],
    )
    assert result.complete and result.matched.performances == sum(map(len, expected.values()))
    assert {r.player_id for r in result.rows} == set(expected)
    values = sorted((max(g.values()) for g in expected.values()), reverse=True)
    for row in result.rows:
        games = expected[row.player_id]
        high = max(games.values())
        assert set(row.game_ids) == set(games)
        assert row.value == float(high)
        assert row.rank == 1 + values.index(high) and row.tied == values.count(high)
    for exclusive in (True, False):
        actual = ask(
            calculation="games",
            metric="pts",
            group_by="all",
            steps=[dict(stat="minutes", min_value=15, max_value=15, strict_min=exclusive)],
        )
        expected_games = {
            (r["game_id"], int(r["player_id"]))
            for r in people
            if not exclusive and float(r["minutes"]) == 15
        }
        assert actual.complete
        assert {
            (g.game_id, g.player_id) for row in actual.rows for g in row.value
        } == expected_games


def test_role_player_predicate_and_grouped_game_rates(restored_data):
    if not (restored_data / "metadata/team-turnovers" / (SCOPE + ".json")).exists():
        # Missing game possessions can never use a team-season fallback.
        from nbatools.data.player_games import CoverageGap

        with pytest.raises(CoverageGap, match="possessions"):
            ask(subject="team", metric="off_rating", calculation="high")
        return
    subject = 1641705
    conditions = [dict(stat="usg_pct", min_value=30), dict(stat="experience_years", max_value=5)]
    mine = ask(player_ids=[subject], calculation="rate", metric="usg_pct", steps=conditions)
    team = ask(
        subject="team",
        calculation="games",
        metric="pts",
        steps=[dict(player_id=subject, conditions=conditions)],
    )
    assert team.complete and mine.complete
    assert len(team.rows) == 1 and team.rows[0].game_ids == mine.rows[0].game_ids
    for g in team.rows[0].value:
        (proof,) = g.participants
        assert proof.player_id == subject and proof.stats["usg_pct"] >= 30
        assert proof.stats["experience_years"] <= 5
        assert "experience_years" not in g.stats


def test_historical_clock_resolution_and_participation_are_shared(restored_data):
    from nbatools.data.participation.historical_clocks import PROOF

    supplement = (restored_data / PROOF).exists()

    def result(season, game, **options):
        args = dict(
            season=season,
            season_type="Regular Season",
            game_ids=[game],
            calculation="total",
            metric="minutes",
        )
        return execute(PlayerGameRequest(**(args | options)))

    target = ("2005-06", "0020500347")
    bosh = result(*target, player_ids=[2547])
    assert bosh.complete is supplement
    assert bosh.excluded == int(not supplement)
    team = result(*target, subject="team", group_by="all")
    if supplement:
        assert bosh.rows[0].value == 41.25
        assert team.complete and team.rows[0].value == 480
        assert any("traditional" in note for note in bosh.notes)
        settled = result(
            "2006-07",
            "0020600111",
            calculation="games",
            group_by="all",
            steps=[dict(stat="minutes", max_value=1, strict_max=True)],
        )
        assert settled.complete and len(settled.rows[0].value) == 5
        assert all(g.stats["minutes"] == 59 / 60 for g in settled.rows[0].value)
    else:
        assert not bosh.rows and not team.complete and team.excluded == 2
    # Counts and scoring are available independently of clock qualification.
    assert result(*target, player_ids=[2547], metric="pts").rows[0].value == 19
    assert result(*target, player_ids=[2547], calculation="count").rows[0].value == 1
    bad = ("1996-97", "0029600070")
    for tid, score in ((1610612739, 108), (1610612743, 79)):
        scope = dict(subject="team", team_ids=[tid])
        clock = result(*bad, **scope)
        assert not clock.complete and clock.excluded == 1 and not clock.rows
        scored = result(*bad, metric="pts", **scope)
        assert scored.complete and scored.rows[0].value == score
        if supplement:
            ambiguous = result(*bad, player_ids=[36], team_ids=[tid], calculation="count")
            assert not ambiguous.complete and not ambiguous.rows and ambiguous.excluded == 1
            for state in ("with", "without"):
                presence = result(
                    *bad, calculation="record", **scope, steps=[dict(player_id=36, state=state)]
                )
                assert not presence.complete and presence.excluded == 1 and not presence.rows
            # An independent fact can settle a disjunction, but the drill must
            # still distinguish the disputed side from a known absence.
            either = result(
                *bad,
                **scope,
                calculation="games",
                steps=[
                    dict(
                        op="or",
                        conditions=[
                            dict(player_id=36, state="without"),
                            dict(stat="pts", min_value=1),
                        ],
                    )
                ],
            )
            assert either.complete
            (proof,) = either.rows[0].value[0].participants
            assert proof.participation == "unknown" and not proof.stats


def test_short_clocks_do_not_turn_into_false_zero_totals_or_rates(restored_data):
    def player(identity, *games, **fields):
        args = dict(
            season="2025-26",
            season_type="Regular Season",
            game_ids=games,
            player_ids=[identity],
            metric="minutes",
            calculation="total",
        )
        return execute(PlayerGameRequest(**(args | fields)))

    # Official rotation ticks can establish even subsecond contributions.
    exact = player(1630208, "0022500564", calculation="games")
    assert exact.rows[0].value[0].stats["appearance_seconds"] == 0.1
    assert player(1630208, "0022500564").rows[0].value == 1 / 600
    # A positive structured witness establishes play but cannot supply scorer ticks.
    kleber = (1628467, "0022500855")
    for fields in [
        dict(),
        dict(metric="reb_pct", calculation="rate"),
        dict(metric="usg_pct", calculation="high"),
        dict(calculation="count", steps=[dict(stat="ast_pct", min_value=0)]),
        dict(
            calculation="count",
            steps=[dict(op="not", conditions=[dict(stat="usg_pct", min_value=1)])],
        ),
    ]:
        unavailable = player(*kleber, **fields)
        assert not unavailable.complete and not unavailable.rows and unavailable.excluded == 1
    for fields, value in [
        (dict(calculation="count"), 1),
        (dict(metric="reb"), 0),
        (dict(calculation="rate", metric="tov_pct"), None),
    ]:
        counted = player(*kleber, **fields)
        assert counted.complete and counted.rows[0].value == value
    # Compare adjoining verified and rounded-zero appearances. A missing
    # measurement occupies the last slot rather than moving an older one in.
    earlier = [
        r
        for r in rows(restored_data, "player_game_stats", "2025-26_regular_season")
        if r["player_id"] == "1628467"
        and float(r["minutes"]) >= 2
        and r["game_date"] < "2026-02-26"
    ]
    old = earlier[-1]["game_id"]
    last = player(*kleber, old, steps=[dict(last=1)])
    assert not last.complete and last.excluded == 1 and not last.rows
    both = player(*kleber, old)
    assert not both.complete and both.excluded == 1 and both.rows[0].game_ids == (old,)


def test_aggregates_and_supporting_games_share_team_duration(restored_data):
    season = "2025-26"
    stem = season + "_regular_season"
    advanced = (restored_data / "raw/team_game_advanced" / (stem + ".csv")).is_file()
    clocks = {
        (r["game_id"].zfill(10), int(r["team_id"])): float(r["minutes"]) * (5 if advanced else 1)
        for r in rows(restored_data, "team_game_advanced" if advanced else "team_game_stats", stem)
    }
    for calculation, metric in [("average", "pts"), ("record", "pts"), ("rate", "off_rating")]:
        query = PlayerGameRequest(
            season=season,
            season_type="Regular Season",
            subject="team",
            metric=metric,
            calculation=calculation,
            rank="desc",
            limit=4,
        )
        board = execute(query)
        log = execute(query, drill=2, game_slice=slice(3, 6))
        assert board.qualified == log.qualified and board.matched == log.matched
        row = board.rows[2]
        (support,) = log.rows
        assert row.answer_value == support.answer_value
        assert row.sample == support.sample
        assert board.matched.totals["minutes"] == pytest.approx(sum(clocks.values()))
        assert row.sample.totals["minutes"] == pytest.approx(
            sum(clocks[gid, row.team_id] for gid in row.game_ids)
        )
        assert [g.game_id for g in support.value] == list(row.game_ids[3:6])
        for g in support.value:
            assert g.stats["minutes"] == clocks[g.game_id, g.team_id]


def test_unavailable_duration_does_not_block_a_score_or_a_log(restored_data, monkeypatch):
    from nbatools.data import ratings
    from nbatools.data.player_games import CoverageGap

    def bad_clocks(*args):
        raise CoverageGap("No verified durations")

    monkeypatch.setattr(ratings, "data_exists", lambda path: True)
    monkeypatch.setattr(ratings, "ratings", bad_clocks)
    query = PlayerGameRequest(
        season="2025-26",
        season_type="Regular Season",
        subject="team",
        metric="pts",
        calculation="total",
        rank="desc",
    )
    board = execute(query)
    log = execute(query, drill=0, game_slice=slice(0, 2))
    assert board.complete and board.rows[0].sample.total > 0
    assert board.rows[0].sample == log.rows[0].sample
    assert log.rows[0].sample.totals["minutes"] is None
    assert all(g.stats["minutes"] is None and g.pts > 0 for g in log.rows[0].value)
    with pytest.raises(CoverageGap, match="durations"):
        execute(query.model_copy(update={"metric": "minutes"}))
