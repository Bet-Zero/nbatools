"""Actions must establish individual credits and possession-independent shot measures."""

import csv
from collections import Counter, defaultdict
from fractions import Fraction

import pandas as pd
import pytest
from pydantic import ValidationError

from nbatools.data import optional
from nbatools.data.player_games import CoverageGap
from nbatools.data.shots import verified_shots
from nbatools.engine.court import court_rows
from nbatools.engine.page import Page, answer
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.study.models import StudyRequest

IDS = ["0022500003", "0022500622", "0022500726"]


def sample(**kw):
    return (
        dict(
            kind="games",
            name="attempts",
            basis="shots",
            shots=dict(zone="corner"),
            season="2025-26",
            season_type="Regular Season",
            game_ids=IDS,
            measures=[
                "total_fgm",
                "total_fga",
                "fg_pct",
                "total_assisted_fgm",
                "total_pts",
                "wins",
            ],
        )
        | kw
    )


def query(*stages, **page):
    return answer(Page(request=StudyRequest(version="2", stages=list(stages)), **page))


def timeline():
    # Two attempts share a clock. Only the made one carries an assist.
    events = pd.DataFrame(
        dict(
            game_id=IDS[:1] * 2,
            action_number=[22, 29],
            source_order_number=[1, 2],
            team_id=15,
            player_id=31,
            period=4,
            clock="PT03M00.00S",
            score_home=[88, 91],
            score_away=89,
            action_type="3pt",
            fgm=[False, True],
            fga=True,
            pts=[0, 3],
        )
    )
    raw = pd.DataFrame(
        dict(
            gameId=IDS[:1] * 2,
            actionNumber=[22, 29],
            orderNumber=[1, 2],
            teamId=15,
            personId=31,
            period=4,
            clock="PT03M00.00S",
            scoreHome=[88, 91],
            scoreAway=89,
            actionType="3pt",
            isFieldGoal=1,
            shotResult=["Missed", "Made"],
            assistPersonId=[None, 32],
            area="Left Corner 3",
            xLegacy=-225,
            yLegacy=0,
            shotDistance=22.5,
        )
    )
    players = pd.DataFrame(
        dict(
            game_id=IDS[:1] * 2,
            team_id=15,
            player_id=[31, 32],
            player_name=["Shooter", "Teammate"],
            ast=[0, 1],
        )
    )
    return events, raw, players.groupby(["game_id", "team_id"], as_index=False).ast.sum(), players


def test_link_order_and_location_are_separate_evidence():
    events, raw, teams, players = timeline()
    result = verified_shots(events, raw.iloc[::-1], teams, players, require_location=True)
    assert result.action_number.to_list() == [22, 29]
    assert result.assisted_pts.to_list() == [0, 3] and result.passer_name.iloc[1] == "Teammate"
    no_area = verified_shots(events, raw.assign(xLegacy=225), teams, players)
    assert no_area.area.isna().all() and no_area.pts.sum() == 3


@pytest.mark.parametrize(
    "field,values",
    [
        ("orderNumber", [2, 1]),
        ("actionNumber", [22, 22]),
        ("personId", [32, 31]),
        ("teamId", [14, 15]),
        ("scoreAway", [88, 89]),
        ("shotResult", ["Made", "Made"]),
        ("assistPersonId", [32, None]),
        ("assistPersonId", [None, 31]),
        ("assistPersonId", [None, 33]),
        ("assistPersonId", [None, None]),
        ("area", ["Above the Break 3", "Left Corner 3"]),
        ("shotDistance", [10, 22.5]),
    ],
)
def test_invalid_shot_evidence_is_not_seen_as_an_attempt_or_absence(field, values):
    actions, raw, teams, players = timeline()
    with pytest.raises(ValueError):
        verified_shots(
            actions, raw.assign(**{field: values}), teams, players, require_location=True
        )


@pytest.mark.parametrize(
    "change",
    [
        dict(game_ids=None),
        dict(period="Q3"),
        dict(basis="game"),
        dict(measures=["avg_reb"]),
        dict(measures=["ts_pct"]),
        dict(bands=[dict(id="split", stat="minutes", cuts=[10])]),
        dict(steps=[dict(stat="tov", min_value=1)]),
        dict(by=["player", "passer"]),
        dict(
            measures=["total_pts"],
            by=["player", "passer"],
            minimums=[dict(by=["player"], stat="games", minimum=1)],
        ),
        dict(shots=dict(assisted_by=[31]), measures=["fg_pct"]),
        dict(shots=dict(zone="mid_range")),
        dict(shots=dict(period="Q2", clutch=True)),
        dict(measures=["total_fgm"], by=["player", "passer"], steps=[dict(last=2)]),
        dict(
            measures=["total_fgm"],
            by=["player", "passer"],
            steps=[dict(stat="fg_pct", min_value=0.5)],
        ),
        dict(measures=["total_fgm"], by=["player", "passer"], subtotals=["passer"]),
        dict(
            basis="clutch",
            shots=None,
            measures=["total_fta"],
            window=dict(mode="running", after=[dict(stat="reb", min_value=1)]),
        ),
        dict(basis="clutch", shots=None, measures=["total_minutes"]),
    ],
)
def test_cannot_imply_missing_denominators_or_uncovered_records(change):
    with pytest.raises(ValidationError):
        StudyRequest(version="2", stages=[sample(**change)])


def test_over_budget_action_file_is_distinct_from_missing_evidence(monkeypatch):
    stage = StudyRequest(version="2", stages=[sample()]).stages[0]
    games = pd.DataFrame(
        dict(
            season=stage.season,
            season_type=stage.season_type,
            game_id=IDS,
            team_id=15,
            player_id=31,
        )
    )
    monkeypatch.setattr(optional, "_proof", lambda *_: dict(rows=100_001, game_ids=IDS))
    monkeypatch.setattr(optional, "read_csv", lambda *a, **kw: pytest.fail("read over budget"))
    with pytest.raises(UnsupportedOperation, match="100,000-action limit"):
        court_rows(stage.selection(), games)


def originals(root):
    folder = root / "raw/court_sources/2025-26_regular_season"
    if not folder.is_dir():
        return []
    rows = []
    for gid in IDS:
        with (folder / (gid + "-cdn.csv")).open() as src:
            timeline = sorted(csv.DictReader(src), key=lambda x: int(x["orderNumber"]))
            for prior, action in zip(timeline[:-1], timeline[1:], strict=True):
                action["before_home"], action["before_away"] = (
                    int(prior["scoreHome"]),
                    int(prior["scoreAway"]),
                )
                if action["isFieldGoal"] == "1":
                    rows.append((gid, action))
    return rows


@pytest.mark.needs_data
def test_shot_and_assist_denominators_from_original_records(restored_data):
    raw = originals(restored_data)
    if not raw:
        with pytest.raises(CoverageGap, match="shot"):
            query(sample())
        return
    assert len(raw) == 536
    grouped = defaultdict(list)
    pairs = Counter()
    for gid, r in raw:
        if r["area"] not in {"Left Corner 3", "Right Corner 3"}:
            continue
        shooter = int(r["personId"])
        grouped[shooter].append((gid, r))
        if r["assistPersonId"]:
            pairs[shooter, int(r["assistPersonId"])] += 1
    assert sum(map(len, grouped.values())) == 77 and sum(pairs.values()) == 32
    board = sample(rank=dict(column="total_fgm", order="desc"))
    result = query(board, page_size=50)
    assert {"code": "shot_credits", "count": 3} in result["note_info"]
    assert result["complete"] and result["group_count"] == len(grouped)
    assert sum(r["values"]["total_fgm"] for r in result["rows"]) == 33
    # Naming a player who has no credits in the selected games must
    # neither restrict the ranked population nor create a zero row.
    absent = query(sample(rank=dict(column="total_fgm", order="desc", focus_id=201939)))
    assert not absent["rows"]
    assert {"code": "individual_rank", "count": len(grouped)} in absent["note_info"]
    assert absent["identities"]["players"] == [{"id": 201939, "name": "Stephen Curry"}]
    for row in result["rows"]:
        games = grouped[row["keys"]["player"]]
        made = sum(r["shotResult"] == "Made" for _, r in games)
        assert row["values"]["games"] == len({gid for gid, _ in games})
        assert row["values"]["total_assisted_fgm"] == sum(
            bool(r["assistPersonId"]) for _, r in games
        )
        assert row["values"]["fg_pct"] == float(Fraction(made, len(games)))
        assert row["rate_inputs"]["fg_pct"] == [made, len(games)]
    page = dict(generation=restored_data.name, page_size=5, drill=0)
    records = []
    for offset in (0, 5, 10):
        detail = query(board, offset=offset, **page)
        assert detail["has_more"] == (offset < 10)
        records.extend(detail["support"]["records"])
    source = grouped[result["rows"][0]["keys"]["player"]]
    assert len(records) == len(source) == 12
    assert sum(r["game"]["pts"] for r in records) == 27
    assert all(r["action"]["player_name"] == r["game"]["player_name"] for r in records)
    assert {
        (
            r["game"]["game_id"],
            r["action"]["action_number"],
            r["action"]["source_order_number"],
            r["action"]["passer_id"],
        )
        for r in records
    } == {
        (gid, int(r["actionNumber"]), int(r["orderNumber"]), int(r["assistPersonId"] or 0) or None)
        for gid, r in source
    }
    links = sample(
        by=["player", "passer"],
        measures=["total_fgm", "total_assisted_pts"],
        rank=dict(column="total_fgm", order="desc"),
    )
    people = query(links, page_size=50)
    assert {
        (r["keys"]["player"], r["keys"]["passer"]): r["values"]["total_assisted_pts"] / 3
        for r in people["rows"]
    } == pairs
    assert people["rows"][0]["rank"] == 1 and people["rows"][0]["tied"] == 1
    assert people["rows"][0]["labels"] == dict(player="OG Anunoby", passer="Mikal Bridges")
    passer = people["rows"][0]["keys"]["passer"]
    chosen = query(sample(shots=dict(zone="corner", assisted_by=[passer]), measures=["total_fgm"]))
    assert {"id": passer, "name": "Mikal Bridges"} in chosen["identities"]["players"]
    assert {r["keys"]["player"]: r["values"]["total_fgm"] for r in chosen["rows"]} == {
        a: count for (a, b), count in pairs.items() if b == passer
    }


@pytest.mark.needs_data
def test_shot_credits_define_a_passer_set_for_an_independent_period(restored_data):
    raw = originals(restored_data)
    first = sample(by=["player", "passer"], measures=["total_assisted_fgm"])
    second = dict(
        kind="summary",
        name="connections",
        source="attempts",
        by=["passer"],
        metrics=[dict(id="made", op="sum", column="total_assisted_fgm")],
        rank=dict(column="made", order="desc", top=2),
    )
    last = sample(
        name="halves",
        basis="game",
        shots=None,
        period="H1",
        member=dict(stage="connections", on={"player": "passer"}),
        measures=["total_pts"],
        rank=dict(column="total_pts", order="desc"),
    )
    if not raw:
        with pytest.raises(CoverageGap):
            query(first, second, last)
        return
    passes = Counter(
        int(r["assistPersonId"])
        for _, r in raw
        if r["area"] in {"Left Corner 3", "Right Corner 3"} and r["assistPersonId"]
    )
    cutoff = passes.most_common(2)[-1][1]
    selected = {pid for pid, n in passes.items() if n >= cutoff}
    totals = defaultdict(int)
    with (restored_data / "raw/player_game_period_stats/2025-26_regular_season.csv").open() as f:
        for r in csv.DictReader(f):
            player = int(r["player_id"])
            if (
                r["game_id"].zfill(10) in IDS
                and r["period_value"] == "first"
                and player in selected
            ):
                totals[player] += int(float(r["pts"]))
    result = query(first, second, last)
    assert result["complete"] and result["stages"][1]["groups"] == len(totals) == 3
    assert {r["keys"]["player"]: r["values"]["total_pts"] for r in result["rows"]} == totals
    detail = query(first, second, last, generation=restored_data.name, drill=0)["support"][
        "records"
    ]
    for r in detail:
        link = r["links"][0]["row"]
        assert link["keys"]["passer"] == r["game"]["player_id"]
        assert link["values"]["made"] == passes[r["game"]["player_id"]]


@pytest.mark.needs_data
def test_clutch_empty_missing_and_flow_of_final_outcome_to_shots(restored_data):
    raw = originals(restored_data)
    clutch = sample(
        basis="clutch",
        shots=None,
        subject="team",
        measures=["total_pts", "total_clutch_events", "fg_pct"],
    )
    with pytest.raises(CoverageGap):
        query(clutch | dict(game_ids=[IDS[0], "0022500013"]))
    if not raw:
        with pytest.raises(CoverageGap):
            query(clutch)
        return
    empty = query(clutch | dict(game_ids=IDS[1:2]))
    assert empty["complete"] and empty["group_count"] == 0
    all_actions = query(clutch)
    assert sum(r["values"]["total_clutch_events"] for r in all_actions["rows"]) == 170
    assert sum(r["values"]["total_pts"] for r in all_actions["rows"]) == 57
    # Use only the losing team's threes after regulation, judged on the score
    # *before* each shot. The earlier clock and final result remain distinct.
    with (restored_data / "raw/team_game_stats/2025-26_regular_season.csv").open() as src:
        losses = {
            (r["game_id"].zfill(10), int(r["team_id"]))
            for r in csv.DictReader(src)
            if r["wl"] == "L"
        }
    observed = [
        r
        for gid, r in raw
        if (gid, int(r["teamId"])) in losses
        and r["actionType"] == "3pt"
        and int(r["period"]) > 4
        and abs(r["before_home"] - r["before_away"]) <= 5
    ]
    attempts = sample(
        subject="team", steps=[dict(wl="L")], shots=dict(zone="three", period="OT", clutch=True)
    )
    result = query(attempts, generation=restored_data.name, drill=0)
    assert result["complete"] and result["rows"][0]["rate_inputs"]["fg_pct"] == [
        sum(r["shotResult"] == "Made" for r in observed),
        len(observed),
    ]
    records = result["support"]["records"]
    assert [r["action"]["action_number"] for r in records] == [
        int(r["actionNumber"]) for r in observed
    ]
    assert all(r["game"]["wl"] == "L" and r["action"]["period"] > 4 for r in records)

    assert (sum(r["shotResult"] == "Made" for r in observed), len(observed)) == (1, 12)
    assert [
        (x["action"]["before_score_home"], x["action"]["before_score_away"]) for x in records
    ] == [(x["before_home"], x["before_away"]) for x in observed]


def test_pre_action_boundary_is_inclusive_even_when_the_basket_crosses_it():
    from nbatools.data.action_state import select_clutch

    shots = pd.DataFrame(
        [
            (4, 300, 105, 100, 108, 100),  # five to eight
            (4, 300, 106, 100, 106, 103),  # six to three
            (4, 301, 100, 105, 103, 105),
            (3, 298, 100, 105, 100, 108),
            (5, 300, 123, 128, 123, 131),
            (6, 0, 124, 130, 127, 130),
        ],
        columns=[
            "period",
            "clock_seconds_remaining",
            "before_score_home",
            "before_score_away",
            "score_home",
            "score_away",
        ],
    )
    assert list(select_clutch(shots)) == [True, False, False, False, True, False]
    shots.loc[0, "before_score_home"] = None
    with pytest.raises(ValueError, match="immediately before"):
        select_clutch(shots)


@pytest.mark.needs_data
def test_corner_pair_cutoff_ranks_include_ties_from_raw_makes(restored_data):
    raw = originals(restored_data)
    if not raw:
        with pytest.raises(CoverageGap):
            query(sample())
        return
    pairs = Counter(
        (int(r["personId"]), int(r["assistPersonId"]))
        for _, r in raw
        if r["area"] in {"Left Corner 3", "Right Corner 3"}
        and r["shotResult"] == "Made"
        and r["assistPersonId"]
    )
    threshold = sorted(pairs.values(), reverse=True)[4]
    expected = {k: v for k, v in pairs.items() if v >= threshold}
    assert len(expected) == 6
    result = query(
        sample(
            by=["player", "passer"],
            measures=["total_fg3m"],
            rank=dict(column="total_fg3m", order="desc", top=5),
        )
    )
    assert {
        (r["keys"]["player"], r["keys"]["passer"]): r["values"]["total_fg3m"]
        for r in result["rows"]
    } == expected
