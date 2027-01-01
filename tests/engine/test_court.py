"""Validate optional calculations against original timelines and unit identifiers."""

import csv
import json
import re

import pandas as pd
import pytest

from nbatools.engine import EvidenceUnavailable, PlayerGameRequest, execute
from nbatools.engine.page import Page, answer
from nbatools.engine.selection import UnsupportedOperation
from nbatools.notes import note_info
from nbatools.pipeline.build_clutch_stats import (
    derive_player_game_clutch_stats,
    derive_team_game_clutch_stats,
)

pytestmark = pytest.mark.needs_data
CLE, NYK, DEN = 1610612739, 1610612752, 1610612743
FIRST, BLOWOUT, DOUBLE_OT = "0022500003", "0022500622", "0022500726"


def query(basis, **options):
    defaults = dict(
        season="2025-26",
        season_type="Regular Season",
        metric="pts",
        calculation="total",
        basis=basis,
    )
    return PlayerGameRequest(**(defaults | options))


def sources(root):
    return root / "raw/court_sources/2025-26_regular_season"


def test_clutch_actors_and_before_action_margin(restored_data):
    source = sources(restored_data)
    if not (source / f"{DOUBLE_OT}-cdn.csv").is_file():
        with pytest.raises(EvidenceUnavailable):
            execute(query("clutch", game_ids=[DOUBLE_OT]))
        return
    ids = [FIRST, BLOWOUT, DOUBLE_OT]
    credits = []
    for gid in ids:
        with (source / f"{gid}-cdn.csv").open() as f:
            timeline = sorted(csv.DictReader(f), key=lambda x: int(x["orderNumber"]))
            for prior, action in zip(timeline[:-1], timeline[1:], strict=True):
                mins, secs = re.fullmatch(r"PT(\d+)M([\d.]+)S", action["clock"]).groups()
                if int(action["period"]) < 4 or 60 * int(mins) + float(secs) > 300:
                    continue
                if abs(int(prior["scoreHome"]) - int(prior["scoreAway"])) > 5:
                    continue
                if int(action["teamId"] or 0):
                    credits.append((gid, action))
    assert len(credits) == 170
    assert not any(gid == BLOWOUT for gid, _ in credits)
    teams = execute(query("clutch", game_ids=ids, subject="team", rank="desc"))
    assert {"code": "clutch_credits", "count": 3} in note_info(teams.notes)
    assert teams.complete and teams.matched.games == 2
    assert teams.matched.totals["clutch_events"] == len(credits)
    expected = {}
    for gid, action in credits:
        team = int(action["teamId"])
        score = int(action["actionType"][0]) if action["actionType"] in ("2pt", "3pt") else 1
        expected[team] = expected.get(team, 0) + (score if action["shotResult"] == "Made" else 0)
    assert {r.team_id: r.value for r in teams.rows} == expected == {NYK: 37, DEN: 20, CLE: 0}
    assert teams.rows[0].game_ids == (DOUBLE_OT, FIRST)
    assert execute(query("clutch", game_ids=[BLOWOUT])).matched.performances == 0
    assert (
        execute(query("clutch", game_ids=[FIRST], player_ids=[1628378])).matched.performances == 0
    )
    players = execute(query("clutch", game_ids=ids, metric="fg_pct", calculation="rate"))
    assert players.matched.totals["clutch_events"] == 152
    assert (players.matched.numerator, players.matched.denominator) == (21, 58)
    events = pd.read_csv(
        restored_data / "raw/play_by_play_events/2025-26_regular_season.csv", dtype={"game_id": str}
    )
    for derive, count in [
        (derive_player_game_clutch_stats, 152),
        (derive_team_game_clutch_stats, 170),
    ]:
        prepared = derive(events)
        assert prepared.groupby("team_id").pts.sum().to_dict() == expected
        assert prepared.clutch_events.sum() == count
        assert prepared.clutch_source.eq("play_by_play_events.pre_action.v2").all()
    result = answer(
        Page(
            request=query(
                "clutch",
                subject="team",
                game_ids=[FIRST],
                team_ids=[NYK],
                metric="fg_pct",
                calculation="rate",
            ),
            generation=players.generation,
            drill=0,
        )
    )
    row = result["rows"][0]
    assert row["answer_value"] == 0.5
    (game,) = row["value"]
    assert game["pts"] == 3 and game["reb"] is None and "team_pts" not in game["stats"]


def test_shared_rotation_minutes(restored_data):
    source = sources(restored_data)
    brunson, anunoby = 1628973, 1628384
    options = dict(player_ids=[brunson, anunoby], metric="minutes", game_ids=[FIRST, BLOWOUT])
    question = query("on_off", court_minutes="together", **options)
    if not (source / f"{BLOWOUT}-rotation.json").is_file():
        with pytest.raises(EvidenceUnavailable):
            execute(question)
        return
    # Independent sets of occupied deciseconds. Never sum the rounded box minutes.
    together, apart = {}, {}
    for gid in options["game_ids"]:
        raw = json.loads((source / f"{gid}-rotation.json").read_text())
        home = next(item["rowSet"] for item in raw["resultSets"] if item["name"] == "HomeTeam")
        first, second = (
            {t for r in home if r[4] == pid for t in range(int(r[7]), int(r[8]))}
            for pid in (brunson, anunoby)
        )
        together[gid], apart[gid] = len(first & second), len(first - second)
    assert together == {FIRST: 15041, BLOWOUT: 16281}
    for clock, ticks in [("together", together), ("without", apart)]:
        q = query("on_off", court_minutes=clock, **options)
        response = execute(q)
        assert {"code": "shared_intervals", "key": clock, "count": 2} in note_info(response.notes)
        (row,) = response.rows
        assert row.value == sum(ticks.values()) / 600 and row.sample.games == 2
        assert "plus_minus" not in row.sample.totals
        result = answer(Page(request=q, drill=0, generation=response.generation))
        games = result["rows"][0]["value"]
        assert {g["game_id"]: g["stats"]["minutes"] for g in games} == {
            key: value / 600 for key, value in ticks.items()
        }
        assert all(g["stats"]["clock_ranges"] and g["pts"] is None for g in games)
    for overrides in (
        dict(game_ids=[FIRST, DOUBLE_OT]),
        dict(game_ids=[FIRST], player_ids=[brunson, 1628378]),
    ):
        with pytest.raises(EvidenceUnavailable):
            execute(query("on_off", court_minutes="together", **(options | overrides)))


def test_rotation_windows_and_intervals(restored_data):
    source = sources(restored_data)
    options = dict(player_ids=[1628973], metric="plus_minus", game_ids=[FIRST, BLOWOUT])
    if not (source / f"{BLOWOUT}-rotation.json").is_file():
        with pytest.raises(EvidenceUnavailable):
            execute(query("on_off", **options))
        return
    ticks = diff = 0
    for gid in options["game_ids"]:
        raw = json.loads((source / f"{gid}-rotation.json").read_text())
        stints = next(item["rowSet"] for item in raw["resultSets"] if item["name"] == "HomeTeam")
        ticks += sum(r[8] - r[7] for r in stints if r[4] == 1628973)
        diff += sum(r[10] for r in stints if r[4] == 1628973)
    both = execute(query("on_off", **options))
    assert {"code": "matched_intervals", "count": 2} in note_info(both.notes)
    assert both.group_count == 2 and both.matched.games == 2 and both.matched.team_games == 2
    rows = {r.group["presence_state"]: r for r in both.rows}
    assert all(r.game_ids == (BLOWOUT, FIRST) for r in rows.values())
    assert rows["on"].sample.totals["minutes"] == pytest.approx(ticks / 600)
    assert rows["off"].sample.totals["minutes"] == pytest.approx(96 - ticks / 600)
    assert rows["on"].value == diff == 33 and rows["off"].value == 62 - diff == 29
    paired = execute(query("on_off", **options, steps=[{"last": 1}]))
    assert all(r.game_ids == (BLOWOUT,) and r.value == 27 for r in paired.rows)
    assert not execute(query("on_off", **options, minimum=3)).rows
    with pytest.raises(EvidenceUnavailable):
        execute(query("on_off", metric="plus_minus", game_ids=[DOUBLE_OT]))


def test_season_units_have_no_implied_game_sample(restored_data):
    file = sources(restored_data) / "lineups.json"
    options = dict(metric="minutes", rank="desc")
    if not file.is_file():
        with pytest.raises(EvidenceUnavailable):
            execute(query("lineup", **options))
        return
    units = json.loads(file.read_text())["resultSets"][0]["rowSet"]
    result = execute(query("lineup", **options, limit=5))
    expected = sorted(units, key=lambda u: u[4], reverse=True)
    assert {"code": "season_lineups"} in note_info(result.notes)
    assert result.group_count == result.matched.performances == len(units) == 2594
    assert not result.matched.games and result.matched.teams == 30
    assert [(r.group["lineup"], r.team_id, r.value) for r in result.rows] == [
        (u[0], u[2], u[4]) for u in expected[:5]
    ]
    assert result.rows[0].value == 709.7 and all(not row.game_ids for row in result.rows)
    filtered = execute(
        query(
            "lineup",
            metric="net_rating",
            calculation="rate",
            player_ids=[203497, 1630162],
            steps=[{"stat": "minutes", "min_value": 200}],
        )
    )
    assert filtered.group_count == 1 and filtered.rows[0].value == 7.9


@pytest.mark.parametrize(
    "basis,params",
    [
        ("lineup", dict(metric="minutes", steps=[{"wl": "W"}])),
        ("lineup", dict(metric="pts")),
        ("clutch", dict()),
        ("clutch", dict(metric="ast", game_ids=[FIRST])),
        ("clutch", dict(game_ids=[FIRST], group_by="position")),
        ("on_off", dict(metric="pts", game_ids=[FIRST])),
        ("on_off", dict(metric="plus_minus")),
    ],
)
def test_never_fall_back_to_whole_game(basis, params):
    with pytest.raises(UnsupportedOperation):
        execute(query(basis, **params))
