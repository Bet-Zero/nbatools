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
