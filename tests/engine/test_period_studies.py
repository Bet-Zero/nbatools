"""Period evidence with two controlled, shuffled games, one reaching double overtime."""

from datetime import date

import pandas as pd
import pytest
from pydantic import ValidationError

from nbatools.data import period_samples as evidence
from nbatools.data.player_games import BOX, CoverageGap, PlayerSeason, team_rows
from nbatools.deadlines import QueryWorkExpired
from nbatools.engine import player_games
from nbatools.engine.study.execution import evaluate
from nbatools.engine.study.models import StudyRequest
from nbatools.engine.study.result import render


def sample(period="Q1", **kw):
    return (
        dict(
            kind="games",
            name="part",
            season="2025-26",
            season_type="Regular Season",
            period=period,
            measures=[
                "total_pts",
                "avg_pts",
                "total_game_pts",
                "fg_pct",
                "wins",
                "period_wins",
                "period_losses",
                "period_ties",
            ],
        )
        | kw
    )


def run(*stages, **kwargs):
    study = evaluate(StudyRequest(version="2", stages=stages), inspect=True)
    return render(study, generation="controlled", **kwargs)


def boxes():
    # A wins both finals. Its first quarters are a loss and a tie.
    scores = [
        [(2, 4), (6, 2), (2, 2), (4, 2)],
        [(0, 0), (2, 4), (4, 4), (4, 2), (6, 2)],
    ]
    records = []
    for game, pairs in enumerate(scores):
        for offset, (a, b) in enumerate(pairs):
            for side, (own, other) in enumerate(((a, b), (b, a))):
                for pos in range(1, 8):
                    rebound = int(game == offset == side == 0 and pos == 6)
                    attempts = own // 2 + 1 if pos == 1 else 0
                    minutes = (10 if offset == 4 else 12) if pos <= 5 else 0
                    if offset == 3:
                        minutes += {5: -2, 7: 2}.get(pos, 0)
                    stats = dict.fromkeys(BOX, 0) | dict(
                        pts=own if pos == 1 else 0,
                        fgm=own // 2 if pos == 1 else 0,
                        fga=attempts,
                        plus_minus=own - other if pos <= 5 else 0,
                        dreb=rebound,
                        reb=rebound,
                        minutes=minutes,
                    )
                    if minutes or offset < 4:
                        records.append(
                            dict(
                                game_id=f"{game + 1:010d}",
                                game_date=pd.Timestamp(2025, 11, game + 1),
                                team_id=1 + side,
                                opponent_team_id=2 - side,
                                player_id=10 * side + pos,
                                period=f"Q{offset + 1}" if offset < 4 else "OT",
                                **stats,
                            )
                        )
    order = ["game_id", "team_id", "game_date", "opponent_team_id"]
    player = [*order, "player_id"]
    q = pd.DataFrame(records)

    def sums(df, keys):
        return df.groupby(keys, as_index=False)[list(BOX)].sum()

    halves = q[q.period != "OT"].copy()
    halves["period"] = halves.period.map({"Q1": "H1", "Q2": "H1", "Q3": "H2", "Q4": "H2"})
    people = pd.concat([q, sums(halves, [*player, "period"])], ignore_index=True)
    sides = sums(people, [*order, "period"])
    sides["plus_minus"] //= 5
    finals = sums(q, player)
    for prefix, key in (("team_", "team_id"), ("opp_", "opponent_team_id")):
        totals = sums(q, ["game_id", "team_id"]).rename(columns={"team_id": key})
        totals.plus_minus //= 5
        finals = finals.merge(
            totals.rename(columns={k: prefix + k for k in BOX}), on=["game_id", key]
        )
    finals["margin"] = finals.team_pts - finals.opp_pts
    finals["abs_margin"] = finals.margin.abs()
    return (
        people,
        sides,
        finals.assign(
            player_name="P" + finals.player_id.astype(str),
            season="2025-26",
            reported_minutes=finals.minutes,
            exact_minutes=finals.minutes,
            minutes_resolution=1 / 60,
            team_abbr=finals.team_id.map({1: "AA", 2: "BB"}),
            opponent_team_abbr=finals.team_id.map({1: "BB", 2: "AA"}),
            venue="home",
            participation="played",
            wl=finals.team_id.map({1: "W", 2: "L"}),
        ),
    )


@pytest.fixture
def inputs(monkeypatch):
    people, sides, finals = boxes()

    def read(season, kind, player):
        return (people if player else sides).sample(frac=1, random_state=875).reset_index(drop=True)

    def source(request, fields, *, period_cache):
        notes = []
        rows = evidence.period_rows(
            finals,
            request.season,
            request.season_type,
            request.period,
            player=request.subject == "player",
            cache=period_cache,
            notes=notes,
        )
        if request.subject == "team":
            rows = team_rows(rows)
        return player_games.GameSource(
            PlayerSeason("controlled", date(2025, 11, 2), rows, False), rows, None, tuple(notes)
        )

    monkeypatch.setattr(evidence, "_read", read)
    monkeypatch.setattr(player_games, "read_games", source)
    return people, sides, finals


def test_distinct_outcomes_shooting_denominators_and_period_evidence(inputs):
    result = run(sample(player_ids=[1]), drill=0)
    row = result["rows"][0]
    assert row["values"] == dict(
        games=2,
        total_pts=2,
        avg_pts=1,
        total_game_pts=30,
        fg_pct=1 / 3,
        wins=2,
        period_wins=0,
        period_losses=1,
        period_ties=1,
        first_date="2025-11-01",
        last_date="2025-11-02",
    )
    assert row["rate_inputs"]["fg_pct"] == (1, 3)
    a, b = [r["game"] for r in result["support"]["records"]]
    assert (a["game_id"], a["wl"], a["stats"]["period_result"]) == ("0000000002", "W", "T")
    assert (b["stats"]["period"], b["stats"]["margin"], b["stats"]["final_margin"]) == ("Q1", -2, 4)
    assert (b["stats"]["team_pts"], b["stats"]["opp_pts"], b["stats"]["final_team_pts"]) == (
        2,
        4,
        14,
    )
    assert (
        run(
            sample(
                steps=[
                    dict(owner="opponent", stat="margin", min_value=1),
                    dict(stat="final_margin", min_value=4),
                ],
                player_ids=[1],
            )
        )["rows"][0]["values"]["games"]
        == 1
    )


def test_clockless_credit_absence_shooting_zero_and_overtime(inputs):
    stats = ["total_reb", "total_minutes", "fg_pct", "total_pts"]
    score = run(sample(player_ids=[6], measures=stats))["rows"][0]
    assert score["values"]["games"] == score["values"]["total_reb"] == 1
    assert score["values"]["total_pts"] == 0 and score["values"]["fg_pct"] is None
    assert score["missing"] == ["total_minutes"]
    plain = run(sample(player_ids=[6], measures=["total_reb"]), drill=0)
    detail = plain["support"]["records"][0]["game"]["stats"]
    assert detail["reb"] == 1 and detail["pts"] == 0 and detail["minutes"] is None
    assert run(sample(player_ids=[7]))["group_count"] == 0
    assert run(sample("Q4", player_ids=[7]))["rows"][0]["values"]["games"] == 2
    test = dict(stat="fg_pct", min_value=0.5)
    for step in (test, dict(op="not", conditions=[test])):
        assert not run(sample(player_ids=[2], steps=[step]))["rows"]
    ot = run(sample("OT", player_ids=[1], measures=stats))["rows"][0]
    assert (ot["values"]["games"], ot["values"]["total_minutes"], ot["values"]["total_pts"]) == (
        1,
        10,
        6,
    )
    assert run(sample("H2", player_ids=[1]))["rows"][0]["values"]["total_pts"] == 14


def test_period_groups_with_ties_and_zero_grid_cells(inputs):
    stage = sample(
        "quarters", subject="team", team_ids=[1], by=["team", "period", "period_result"], grid=True
    )
    rows = run(stage)["rows"]
    assert len(rows) == 12
    assert sum(r["values"]["games"] for r in rows) == 8
    assert sum(r["values"]["period_ties"] or 0 for r in rows) == 3
    assert all(r["values"]["avg_pts"] is None for r in rows if r["context"]["empty"])


def test_later_credit_correction_has_local_effect_on_rates_floors_and_ranking(inputs):
    _, _, finals = inputs
    finals.loc[(finals.player_id == 1) & (finals.game_id == "0000000001"), "fga"] += 1
    stage = sample(player_ids=[1, 11], rank=dict(column="total_pts", order="desc", top=1))
    minimum = dict(stat="fga", by=["player"], minimum=2)
    first = run(stage | dict(minimums=[minimum]))
    assert first["complete"] and first["rows"][0]["keys"]["player"] == 11
    assert first["rows"][0]["values"]["total_pts"] == 4
    # Only the corrected player's count of attempts is uncertain.
    open_result = run(
        stage | dict(minimums=[minimum], rank=dict(column="total_pts", order="asc", top=1))
    )
    assert not open_result["membership_complete"]
    assert [r["keys"]["player"] for r in open_result["possible_entrants"]] == [1]
    present = run(sample(player_ids=[1], minimums=[minimum | dict(minimum=1)]))["rows"][0]
    assert present["values"]["total_pts"] == 2 and present["missing"] == ["fg_pct"]
    assert present["evidence"]["membership_complete"]


@pytest.mark.parametrize(
    "fault", ["missing", "duplicate", "opponent", "time", "half", "wrong_score", "ot", "absence"]
)
def test_inconsistent_sources_do_not_turn_into_zeroes(inputs, fault, monkeypatch):
    raw, sides, finals = inputs
    if fault == "missing":
        raw = raw.iloc[1:]
    elif fault == "duplicate":
        raw.loc[raw.index[-1] + 1] = raw.iloc[0]
    elif fault == "opponent":
        sides.loc[0, "opponent_team_id"] = 1
    elif fault == "time":
        raw.loc[0, "minutes"] = 13
    elif fault == "half":
        raw.loc[raw.period == "H2", "fga"] += 1
    elif fault == "wrong_score":
        finals.loc[0, "pts"] += 2
    elif fault == "ot":
        sides = sides[sides.period != "OT"]
    elif fault == "absence":
        finals.loc[0, "participation"] = "did_not_play"
    monkeypatch.setattr(evidence, "_read", lambda s, k, player: raw if player else sides)
    with pytest.raises(CoverageGap, match="Conflicting or incomplete"):
        run(sample())


def test_expired_period_read_propagates_deadline(inputs, monkeypatch):
    def expire():
        raise QueryWorkExpired

    monkeypatch.setattr(evidence, "remaining_query_work", expire)
    with pytest.raises(QueryWorkExpired):
        run(sample())


@pytest.mark.parametrize(
    "change",
    [
        dict(period=None, by=["player", "period_result"]),
        dict(period=None),
        dict(period="quarters"),
        dict(period="halves", by=["player", "period"], subtotals=["period"]),
        dict(
            period="quarters",
            by=["player", "period"],
            minimums=[dict(by=["player"], stat="games", minimum=3)],
        ),
        dict(period="quarters", by=["player", "period"], window=dict(mode="rolling", size=4)),
        dict(steps=[dict(stat="pace", owner="team", min_value=102)]),
        dict(steps=[dict(player_id=4)]),
        dict(period="Q5"),
        dict(window=dict(mode="after_move", size=9)),
        dict(window=dict(mode="first", reset="career", size=20)),
    ],
)
def test_unsupported_scope_is_rejected_before_reads(change):
    with pytest.raises(ValidationError):
        StudyRequest(version="2", stages=[sample() | change])
