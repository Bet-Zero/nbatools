"""Independent checks of named-stage calculations on shuffled, controlled boxes."""

from datetime import date
from fractions import Fraction
from statistics import median, pstdev

import pandas as pd
import pytest
from pydantic import ValidationError

from nbatools.data.player_games import PlayerSeason
from nbatools.engine import player_games
from nbatools.engine.study.execution import evaluate
from nbatools.engine.study.models import StudyRequest

REG = "Regular Season"
POST = "Playoffs"
SEASON = "2023-24"
PLAYERS = {
    "Lane": ((65, 1170, 260, 414, 900), (12, 276, 60, 96, 200)),
    "Cruz": ((72, 1800, 360, 600, 1200), (10, 280, 80, 50, 100)),
    "Knox": ((70, 1400, 420, 490, 1000), (15, 405, 90, 94, 200)),
    "Banks": ((62, 992, 186, 360, 800), (6, 144, 30, 46, 100)),
    "Gray": ((46, 644, 184, 264, 600), (18, 414, 108, 144, 300)),
}


def boxes(id, points, **kwargs):
    n = len(points)
    return pd.DataFrame(
        dict(
            game_id=[f"{i + 1:010d}" for i in range(n)],
            game_date=pd.date_range("2024-01-01", periods=n),
            season=SEASON,
            participation="played",
            minutes=30,
            player_id=id,
            player_name=f"Player {id}",
            team_id=10,
            team_abbr="ABC",
            team_name="Alpha",
            opponent_team_id=20,
            opponent_team_abbr="XYZ",
            venue="away",
            wl="W",
            pts=points,
            team_pts=100,
            opp_pts=90,
            reb=7,
            ast=5,
            stl=2,
            blk=1,
            fgm=2,
            fga=6,
            fg3a=2,
            fg3m=1,
            fta=0,
            ftm=0,
            plus_minus=2,
        )
        | kwargs
    )


def split(n, total):
    return [total // n + int(i < total % n) for i in range(n)]


def sample(name="base", kind=REG, measures=("avg_pts",), **extra):
    return dict(name=name, kind="games", season=SEASON, season_type=kind, measures=measures) | extra


def run(monkeypatch, inputs, *stages, inspect=True):
    def source(request, fields, *, display_subject=None):
        frame = inputs[request.season_type] if isinstance(inputs, dict) else inputs
        rows = frame.sample(frac=1, random_state=987).reset_index(drop=True)
        season = PlayerSeason("controlled", date(2024, 6, 30), rows, False)
        return player_games.GameSource(season, rows, None, ())

    monkeypatch.setattr(player_games, "read_games", source)
    return evaluate(StudyRequest(version="2", stages=stages), inspect=inspect)


def test_math_uses_same_games_including_unequal_denominators(monkeypatch):
    frame = boxes(
        8,
        [24, 32, 99],
        team_pts=[80, 120, 135],
        wl=["W", "W", "L"],
        minutes=[10, 30, 60],
        reb=[11, 9, 0],
        ast=[7, 13, 0],
        stl=[1, 2, 0],
        blk=[3, 1, 0],
        fga=[8, 22, 10],
        fta=[5, 4, 3],
    )
    stats = ["avg_" + m for m in ["pts", "reb", "ast", "stl", "blk"]]
    stage = sample(
        measures=[
            *stats,
            "total_pts",
            "total_team_pts",
            "total_minutes",
            "fta_rate",
            "median_pts",
            "sd_pts",
        ],
        steps=[dict(wl="W")],
        compute=[
            dict(
                id="categories",
                op="count_if",
                tests=[dict(column=k, op="ge", value=10) for k in stats],
            ),
            dict(id="share", op="share", args=["total_pts", "total_team_pts"]),
            dict(id="ppm", op="per_minute", args=["total_pts", "total_minutes"]),
            dict(id="per36", op="product", args=["ppm", 36]),
            dict(id="per48", op="product", args=[48, "ppm"]),
        ],
        having=[dict(column="categories", op="ge", value=3)],
        rank=dict(column="share", order="desc"),
    )
    t = run(monkeypatch, frame, stage).tables["base"]
    assert t.order.tolist() == [0] and t.coverage["complete"]
    for k, v in dict(
        categories=3,
        games=2,
        share=56 / 200,
        ppm=56 / 40,
        per36=50.4,
        per48=67.2,
        fta_rate=9 / 30,
        median_pts=median([24, 32]),
        sd_pts=pstdev([24, 32]),
    ).items():
        assert t.values[k][0] == pytest.approx(v)
    assert t.shape.columns["ppm"].unit == "PTS/min"
    for minutes in (36, 48):
        column = t.shape.columns[f"per{minutes}"]
        assert column.unit == f"PTS/{minutes} min" and column.denominator == "total_minutes"
    assert set(t.records[0].game_id) == {"0000000001", "0000000002"}


def blueprint():
    result = {}
    for idx, kind in enumerate((REG, POST)):
        frames = []
        for pid, (name, seasons) in enumerate(PLAYERS.items(), 1):
            n, pts, ast, fgm, fga = seasons[idx]
            frames.append(
                boxes(
                    pid,
                    split(n, pts),
                    player_name=name,
                    ast=split(n, ast),
                    fgm=split(n, fgm),
                    fga=split(n, fga),
                )
            )
        result[kind] = pd.concat(frames, ignore_index=True)
    return result


def comparison(minimum=10, shooting=True, stat="avg_pts", top=1):
    def source(name, kind, floor):
        return sample(
            name,
            kind,
            [stat, "fg_pct", "total_fga"],
            minimums=[dict(stat="games", by=["player"], minimum=floor)],
        )

    having = [dict(column="gain", op="gt", value=0)]
    if shooting:
        having.append(dict(column="post.fg_pct", op="ge", value="regular.fg_pct"))
    return (
        source("regular", REG, 50),
        source("post", POST, minimum),
        dict(
            kind="match",
            name="compared",
            left="regular",
            right="post",
            on=["player"],
            compute=[
                dict(id="gain", op="difference", args=["post." + stat, "regular." + stat]),
                dict(id="relative", op="change", args=["post.fg_pct", "regular.fg_pct"]),
                dict(id="points", op="difference", args=["post.fg_pct", "regular.fg_pct"]),
            ],
            having=having,
            rank=dict(column="gain", order="desc", top=top),
        ),
    )


@pytest.mark.parametrize(
    "minimum,shooting,stat,winner",
    [
        (10, True, "avg_pts", "Lane"),
        (5, True, "avg_pts", "Banks"),
        (10, False, "avg_pts", "Knox"),
        (10, True, "avg_ast", "Cruz"),
        (20, True, "avg_pts", None),
    ],
)
def test_blueprint(monkeypatch, minimum, shooting, stat, winner):
    result = run(monkeypatch, blueprint(), *comparison(minimum, shooting, stat))
    t = result.tables["compared"]
    assert t.coverage["complete"]
    if not winner:
        assert len(t.order) == 0
        return
    a, b = PLAYERS[winner]
    i = 1 if stat == "avg_pts" else 2
    assert len(t.order) == 1
    j = t.order[0]
    assert t.labels["player"][t.keys.player.iloc[j]] == winner
    assert t.values["gain"][j] == float(Fraction(b[i], b[0]) - Fraction(a[i], a[0]))
    assert t.values["regular.games"][j] == a[0] and t.values["post.games"][j] == b[0]
    pct_a, pct_b = Fraction(*a[3:]), Fraction(*b[3:])
    assert t.values["points"][j] == pytest.approx(float(100 * (pct_b - pct_a)))
    assert t.values["relative"][j] == pytest.approx(float(pct_b / pct_a - 1))
    assert t.shape.columns["points"].unit == "percentage points"


def test_range_identity_covers_all_bins_even_when_only_one_row_is_visible(monkeypatch):
    from nbatools.engine.study.result import render

    q = sample(
        bands=[dict(id="short", stat="pts", cuts=[5, 12]), dict(id="line", stat="ast", cuts=[4])]
    )
    result = run(monkeypatch, boxes(1, [3, 8, 15], ast=[1, 1, 6]), q)
    for offset in (0, 1, 2):
        wire = render(result, generation="controlled", offset=offset, page_size=1)
        meta = wire["stages"][0]["band_keys"]
        assert meta == {
            "short": {"cuts": [5, 12], "keys": ["< 5", "5 to < 12", "≥ 12"]},
            "line": {"cuts": [4], "keys": ["< 4", "≥ 4"]},
        }
        (row,) = wire["rows"]
        assert all(row["keys"][k] in axis["keys"] for k, axis in meta.items())


def test_bands_grid_and_subtotals_are_recomputed(monkeypatch):
    rows = boxes(
        2,
        [5, 19, 20, 34],
        fga=[1, 5, 9, 5],
        fgm=[1, 1, 3, 3],
        wl=["L", "W", "W", "L"],
        rest_advantage=[None, -1, 0, 2],
    )
    stage = sample(
        measures=["fg_pct"],
        by=["player", "outcome"],
        bands=[dict(id="rest_band", stat="rest_advantage", cuts=[0, 1])],
        grid=True,
        subtotals=["rest_band"],
    )
    t = run(monkeypatch, rows, stage).tables["base"]
    data = {
        (t.keys.outcome.iloc[i], t.keys.rest_band.iloc[i]): (
            t.values["games"][i],
            t.values["fg_pct"][i],
        )
        for i in t.order
    }
    assert data["L", "Unknown"] == (1, 1)
    assert data["W", "All"] == (2, 4 / 14)
    assert data["W", "≥ 1"][0] == 0 and pd.isna(data["W", "≥ 1"][1])
    assert data["W", "0 to < 1"] == (1, 1 / 3)


@pytest.mark.parametrize(
    "stages",
    [
        [sample(compute=[dict(id="x", op="difference", args=["avg_pts", "fg_pct"])])],
        [
            sample(
                measures=["avg_pts", "total_minutes"],
                compute=[dict(id="x", op="per_minute", args=["avg_pts", "total_minutes"])],
            )
        ],
        [sample(), dict(kind="derive", name="extra", source="later")],
        [sample(), sample(name="next")],
        [sample(), sample("post", POST, by=["player", "team"]), comparison()[-1]],
        [sample(rank=dict(column="avg_pts", order="asc", within=["player"]))],
        [sample(bands=[dict(id="x", stat="pts", cuts=[5, 1])])],
        [
            sample(
                measures=["avg_pts", "avg_ast"],
                compute=[dict(id="g", op="difference", args=["avg_pts", "avg_ast"])],
            )
        ],
    ],
)
def test_reject_incompatible_grains_units_and_dropped_steps(stages):
    with pytest.raises(ValidationError):
        StudyRequest(version="2", stages=stages)


def test_opponents_intersect_before_totals_and_include_unknown_meetings(monkeypatch):
    # Game 1 teammates. Game 2 opposing appearances. Game 3 disputed, game 4 no second player.
    a = boxes(3, [80, 23, 45, 92])
    b = boxes(
        4,
        [5, 19, 0],
        team_id=[10, 20, 20],
        opponent_team_id=[20, 10, 10],
        participation=["played", "played", "unknown"],
    )
    frame = pd.concat([a, b])
    t = run(monkeypatch, frame, sample(opposed=True, player_ids=[3, 4])).tables["base"]
    assert t.values["avg_pts"][:2].tolist() == [23, 19]
    assert t.changes["games"].all() and not t.coverage["complete"]
    assert set(t.records[0].game_id) == {"0000000002"}


def test_weighted_and_equal_baselines_use_different_peers_and_midrank(monkeypatch):
    rows = pd.concat([boxes(1, [10, 10, 10]), boxes(2, [10]), boxes(3, [22])])
    q = sample(rank=dict(column="avg_pts", order="desc", percentile=True, weight="games"))
    peers = dict(
        name="league",
        kind="summary",
        source="base",
        by=[],
        metrics=[
            dict(id="per_player", op="mean", column="avg_pts", weight="equal"),
            dict(id="per_game", op="mean", column="avg_pts", weight="games"),
        ],
    )
    delta = dict(
        name="bench",
        kind="match",
        left="base",
        right="league",
        mode="benchmark",
        on=[],
        compute=[dict(id="delta", op="difference", args=["base.avg_pts", "league.per_game"])],
    )
    t = run(monkeypatch, rows, q, peers, delta).tables["bench"]
    assert t.coverage["complete"] and len(t.order) == 3
    assert list(t.values["league.per_player"]) == [14] * 3
    assert list(t.values["league.per_game"]) == [62 / 5] * 3
    assert list(t.values["base.percentile"]) == pytest.approx([0.4, 0.4, 0.9])
    assert t.values["delta"][2] == pytest.approx(22 - 62 / 5)


def test_mathematical_ties_and_cutoffs_on_unrounded_differences(monkeypatch):
    reg = pd.concat(
        [boxes(i, [n, 0, 0], fgm=[9, 0, 0], fga=[10, 10, 0]) for i, n in [(1, 7), (2, 10)]]
    )
    post = pd.concat(
        [boxes(i, [n, 0, 0], fgm=[10, 0, 0], fga=[10, 10, 0]) for i, n in [(1, 10), (2, 13)]]
    )
    left, right, match = comparison()
    left["minimums"] = right["minimums"] = []
    match["having"].append(dict(column="points", op="ge", value=5))
    t = run(monkeypatch, {REG: reg, POST: post}, left, right, match).tables["compared"]
    assert len(t.order) == 2 and t.rank.tolist() == [1, 1] and t.ties.tolist() == [2, 2]
    assert t.values["gain"].tolist() == [1, 1]
    assert t.values["points"].tolist() == [5, 5]


def test_paired_uncertainty_can_reach_or_fall_short_of_a_cutoff(monkeypatch):
    reg = pd.concat([boxes(1, [10, 10]), boxes(2, [12, 0], participation=["played", "unknown"])])
    left, right, match = comparison()
    left["minimums"] = right["minimums"] = []
    for n, settled in [(13, True), (16, False), (21, False)]:
        post = pd.concat([boxes(1, [20]), boxes(2, [n])])
        t = run(monkeypatch, {REG: reg, POST: post}, left, right, match).tables["compared"]
        assert t.coverage["membership_complete"] == settled
        assert t.coverage["rank_complete"] == settled
        assert t.coverage["additional_possible_groups"] == int(not settled)
        assert t.bounds.position_complete[0] == (n <= 16)
        assert t.bounds.ties_complete[0] == settled
        if not settled:
            assert any("Showing the top rank on verified inputs" in note for note in t.notes)

    # If both groups are requested the order can still reverse, but
    # neither group can fall outside the result.
    match["rank"]["top"] = 2
    t = run(monkeypatch, {REG: reg, POST: post}, left, right, match).tables["compared"]
    assert t.coverage["membership_complete"] and not t.coverage["rank_complete"]
    assert "Showing the top 2 ranks on verified inputs. Ranks or ties may change." in t.notes
    assert any(
        getattr(note, "info", None) == {"code": "provisional_rank", "key": "compared", "count": 2}
        for note in t.notes
    )


def test_appearance_or_calendar_and_gap_before_after(monkeypatch):
    rows = boxes(
        1,
        [2, 4, 8, 16, 32],
        game_date=pd.to_datetime(
            ["2024-01-01", "2024-01-02", "2024-01-05", "2024-01-15", "2024-01-17"]
        ),
    )

    def q(window, **kw):
        return run(monkeypatch, rows, sample(window=window, measures=["total_pts"], **kw)).tables[
            "base"
        ]

    before = q(dict(mode="first", size=2), steps=[dict(stat="pts", min_value=4)])
    after = q(dict(mode="first", size=2, after=[dict(stat="pts", min_value=4)]))
    assert before.values["total_pts"][0] == 12 and after.values["total_pts"][0] == 4
    assert after.records[0].ordinal.iloc[0] == 2
    assert q(dict(mode="last", size=3, clock="calendar")).values["total_pts"][0] == 48
    assert q(dict(mode="last", size=3)).values["total_pts"][0] == 56
    assert q(dict(mode="first", size=2, max_gap=4)).values["total_pts"].tolist() == [6, 48]
    assert q(dict(mode="running")).values["total_pts"].tolist() == [2, 6, 14, 30, 62]
    assert q(dict(mode="rolling", size=2)).values["total_pts"].tolist() == [6, 12, 24, 48]
    assert q(dict(mode="rolling", size=2, max_gap=4)).values["total_pts"].tolist() == [6, 12, 48]


def test_first_after_verified_debut_before_age_cut(monkeypatch):
    from nbatools.engine.study import history

    frame = boxes(3, [1] * 105, rookie="yes")
    monkeypatch.setattr(history, "_births", lambda *a: pd.Series({3: pd.Timestamp("2004-01-06")}))
    stage = sample(window=dict(mode="first", size=100, reset="career", min_age=20))
    t = run(monkeypatch, frame, stage).tables["base"]
    assert t.values["games"][0] == 95 and t.values["slots"][0] == 100
    assert t.records[0].ordinal.tolist() == list(range(100, 5, -1))
    assert t.records[0].age.eq(20).all()
    from nbatools.data.player_games import CoverageGap

    with pytest.raises(CoverageGap):
        run(monkeypatch, frame.assign(rookie="no"), stage)


def test_repeated_changes_are_keyed_to_first_game_of_each_new_spell(monkeypatch):
    frame = boxes(
        2,
        [2, 5, 6, 9, 4, 13, 20, 7],
        team_id=[10, 10, 20, 20, 20, 10, 10, 20],
        team_abbr=["A", "A", "B", "B", "B", "A", "A", "B"],
    )
    q = [sample(name, window=dict(mode=name + "_move", size=2)) for name in ("before", "after")]
    q.append(
        dict(
            name="moves",
            kind="match",
            left="before",
            right="after",
            on=["player", "move"],
            compute=[dict(id="delta", op="difference", args=["after.avg_pts", "before.avg_pts"])],
        )
    )
    out = run(monkeypatch, frame, *q)
    t = out.tables["moves"]
    assert list(t.keys.move) == ["0000000003", "0000000006", "0000000008"]
    assert t.values["delta"].tolist() == [4, 10, -9.5]
    assert t.values["after.slots"].tolist() == [2, 2, 1]
    assert out.tables["before"].meta["from_team"].tolist() == ["A", "B", "A"]


def test_uncertain_appearance_keeps_alternate_endpoints_and_replacements(monkeypatch):
    rows = boxes(1, [4, 0, 11], participation=["played", "unknown", "played"])
    t = run(
        monkeypatch, rows, sample(window=dict(mode="last", size=2), measures=["total_pts"])
    ).tables["base"]
    assert t.values["total_pts"].tolist() == [15, 11]
    assert t.changes["total_pts"][0] and not t.changes["games"][0]
    assert not t.coverage["complete"]
    roll = sample(
        window=dict(mode="rolling", size=2),
        measures=["total_pts"],
        rank=dict(column="total_pts", order="desc", within=["player"], top=1),
    )
    t = run(monkeypatch, rows, roll).tables["base"]
    assert t.keys.window.iloc[t.order[0]] == "0000000003"
    assert t.coverage["membership_complete"] and not t.coverage["complete"]
    assert t.values["total_pts"][t.order[0]] == 15


def test_ranked_set_with_a_missing_rating_and_dependent_season_count(monkeypatch):
    from nbatools.engine.study import ratings
    from nbatools.engine.study.result import render

    day = date(2024, 4, 14)
    source = pd.DataFrame(
        dict(
            season=SEASON,
            team_id=[20, 21, 22, 23],
            team_abbr=["A", "B", "C", "D"],
            games_played=82,
            wins=41,
            losses=41,
            as_of_date=day,
            def_rating=[100, 102, 103, None],
        )
    )
    monkeypatch.setattr(ratings, "completed_ratings", lambda *args: (source, day))
    rank = dict(
        name="low",
        kind="ratings",
        season=SEASON,
        season_type=REG,
        measures=["def_rating"],
        rank=dict(column="def_rating", order="asc", within=["season"], top=2),
    )
    sample_stage = sample(
        by=["player", "season"],
        member=dict(stage="low", on=dict(season="season", opponent="team")),
        having=[dict(column="avg_pts", op="ge", value=25)],
    )
    count = dict(
        name="count",
        kind="summary",
        source="base",
        by=["player"],
        metrics=[dict(id="seasons", op="distinct", column="season")],
    )
    # Player 1 qualifies even if D ties B, player 2 qualifies only
    # without D, and player 3 qualifies only if D enters the top two.
    frame = pd.concat(
        [
            boxes(1, [40, 30], opponent_team_id=[20, 23]),
            boxes(2, [30, 0], opponent_team_id=[21, 23]),
            boxes(3, [40], opponent_team_id=23),
            boxes(4, [90], opponent_team_id=22),
        ]
    )

    def solve(missing):
        source.loc[3, "def_rating"] = missing
        return run(monkeypatch, frame, rank, sample_stage, count)

    membership = []
    for score in (98, 100, 101, 102, 104):
        out = solve(score)
        actual = out.tables["count"]
        work = [100, 102, 103, score]
        selected = {20 + i for i, v in enumerate(work) if sum(w < v for w in work) < 2}
        expected = set()
        for pid, games in frame[frame.opponent_team_id.isin(selected)].groupby("player_id"):
            if sum(games.pts) >= 25 * len(games):
                expected.add(pid)
        membership.append(expected)
        assert actual.coverage["complete"] and set(actual.keys.player[actual.order]) == expected
    study = solve(None)
    first = study.tables["low"]
    assert first.assured.tolist() == [True, False, False, False]
    assert first.possible.tolist() == [True, True, False, True]
    final = study.tables["count"]
    assert not final.coverage["membership_complete"]
    assert set(final.keys.player[final.assured]) == set.intersection(*membership) == {1}
    assert set(final.keys.player[final.possible]) == set.union(*membership) == {1, 2, 3}
    # Page size can't shrink the set. A game traces to its exact opponent row.
    r = render(study, generation="controlled", drill=0, page_size=1)
    assert not r["complete"] and {p["keys"]["player"] for p in r["possible_entrants"]} == {2, 3}
    record = r["support"]["records"][0]
    assert record["links"][0]["row"]["keys"] == dict(season=SEASON, team=20)
    from nbatools.engine.selection import UnsupportedOperation

    with pytest.raises(UnsupportedOperation, match="earlier ranking"):
        run(monkeypatch, frame, rank, sample_stage | dict(end_date="2024-01-14"))


def test_earliest_crossing_then_following_games_before_reaggregation(monkeypatch):
    # Game IDs deliberately out of time order.
    rows = boxes(
        1,
        [10, 6, 9, 11, 5],
        game_id=["0000000005", "0000000004", "0000000003", "0000000002", "0000000001"],
    )
    first = sample("timeline", window=dict(mode="running"), measures=["total_pts"])
    t = run(monkeypatch, rows, first).tables["timeline"]
    assert list(t.values["total_pts"][t.order]) == [10, 16, 25, 36, 41]
    cross = dict(
        kind="derive",
        source="timeline",
        name="cross",
        having=[dict(column="total_pts", op="ge", value=25)],
        rank=dict(column="last_date", order="asc", top=1, within=["player"]),
    )
    marker = dict(
        name="marker",
        kind="summary",
        source="cross",
        by=["player"],
        metrics=[dict(id="when", op="min", column="last_date")],
    )
    following = sample(
        boundary=dict(stage="marker", on=dict(player="player"), column="when", op="gt")
    )
    t = run(monkeypatch, rows, first, cross, marker, following).tables["base"]
    assert t.values["games"][0] == 2 and t.values["avg_pts"][0] == 8
    assert list(t.records[0].game_id) == ["0000000001", "0000000002"]


def test_grid_with_subtotals_is_presentation_not_a_second_set_of_games(monkeypatch):
    rows = boxes(1, [12, 22, 35], wl=["L", "W", "W"])
    # A range name must never overwrite a box-score column.
    s = sample(
        by=["player", "outcome"],
        measures=["wins", "total_pts"],
        grid=True,
        bands=[dict(id="pts", stat="pts", cuts=[20, 30, 40])],
        subtotals=["outcome"],
    )
    aggregate = dict(
        name="all_groups",
        kind="summary",
        source="base",
        by=["player"],
        metrics=[
            dict(id="games", op="sum", column="games"),
            dict(id="wins", op="sum", column="wins"),
            dict(id="points", op="sum", column="total_pts"),
            dict(id="groups", op="count"),
        ],
    )
    study = run(monkeypatch, rows, s, aggregate)
    table = study.tables["base"]
    assert table.meta["empty"].sum() == 5
    assert sum(table.values["wins"][table.meta["subtotal"]]) == 2
    assert {k: v.item() for k, v in study.tables["all_groups"].values.items()} == dict(
        games=3, wins=2, points=69, groups=3
    )


def test_exact_effective_shooting_keeps_half_makes_through_arithmetic(monkeypatch):
    rows = boxes(1, [5], fgm=2, fg3m=1, fga=5)
    stage = sample(
        measures=["efg_pct"],
        compute=[
            dict(id="above", op="difference", args=["efg_pct", 0.45]),
            dict(id="twice", op="product", args=["above", 2]),
        ],
        having=[dict(column="twice", op="ge", value=10)],
    )
    t = run(monkeypatch, rows, stage).tables["base"]
    assert list(t.order) == [0]
    assert t.values["efg_pct"][0] == 0.5 and t.values["above"][0] == 5


def test_client_catalog_and_extended_measure_references():
    import json
    from pathlib import Path

    from nbatools.statistics.stat_lines import MEASURES
    from nbatools.statistics.studies import GAME_MEASURES

    catalog = Path("frontend/src/api/studyMeasures.json")
    assert json.loads(catalog.read_text()) == {
        k: v.label for k, v in GAME_MEASURES.items() if k not in MEASURES
    }
    for change in (
        dict(start_date=1672531200),
        dict(name="constructor"),
        dict(name="prototype"),
        dict(compute=[dict(id="n", op="product", args=["last_date", 2])]),
        dict(
            measures=["fg_pct", "total_minutes"],
            compute=[dict(id="n", op="per_minute", args=["fg_pct", "total_minutes"])],
        ),
    ):
        with pytest.raises(ValidationError):
            StudyRequest(version="2", stages=[sample(**change)])


def test_large_shared_benchmark_keeps_order_and_checks_interior_and_endpoints(monkeypatch):
    # Each of 36 disputed appearances adds a game and no points. There
    # are 2**36 rosters and just 37 possible league averages.
    personal = [boxes(1, [41]), boxes(2, [40])]
    others = [boxes(10 + i, [1, 0], participation=["played", "unknown"]) for i in range(36)]
    inputs = pd.concat([*personal, *others], ignore_index=True)
    first = sample()
    league = dict(
        kind="summary",
        name="league",
        source="base",
        by=[],
        metrics=[dict(id="baseline", op="mean", column="avg_pts", weight="games")],
    )
    match = dict(
        kind="match",
        name="compare",
        left="base",
        right="league",
        on=[],
        mode="benchmark",
        compute=[
            dict(id="gap", op="difference", args=["base.avg_pts", "league.baseline"]),
            dict(id="scaled", op="product", args=["gap", -2]),
            dict(id="relative", op="change", args=["base.avg_pts", "league.baseline"]),
        ],
        rank=dict(column="gap", order="desc", top=1),
    )
    study = run(monkeypatch, inputs, first, league, match)
    t = study.tables["compare"]
    assert t.coverage["rank_complete"] and t.keys.player.iloc[t.order[0]] == 1
    from nbatools.engine.study.result import render

    result = render(study, generation="controlled")
    r = result["rows"][0]["evidence"]["value_ranges"]
    reference = [Fraction(117, 38 + i) for i in range(37)]
    for col, variants in [
        ("league.baseline", reference),
        ("gap", [41 - b for b in reference]),
        ("scaled", [-2 * (41 - b) for b in reference]),
        ("relative", [(41 - b) / b for b in reference]),
    ]:
        assert r[col] == [float(min(variants)), float(max(variants))]
    assert r["gap"][0] < 40 - min(reference)
    # 117 / 39 is strictly inside the interval. It must be possible to
    # qualify by exact equality and fail the inverted condition.
    for op in ("eq", "ne"):
        filtered = league | dict(having=[dict(column="baseline", op=op, value=3)])
        t = run(monkeypatch, inputs, first, filtered).tables["league"]
        assert t.possible[0] and not t.assured[0]
    divide = league | dict(
        compute=[
            dict(id="center", op="difference", args=["baseline", 3]),
            dict(id="inverse", op="ratio", args=[1, "center"]),
        ],
        having=[dict(column="inverse", op="gt", value=20)],
    )
    t = run(monkeypatch, inputs, first, divide).tables["league"]
    assert t.possible[0] and not t.assured[0]


def test_shared_offset_does_not_override_a_changing_comparison_floor(monkeypatch):
    inputs = pd.concat([boxes(1, [24]), boxes(2, [20, 0], participation=["played", "unknown"])])
    league = dict(
        kind="summary",
        name="league",
        source="base",
        by=[],
        metrics=[dict(id="average", op="mean", column="avg_pts", weight="games")],
    )
    match = dict(
        kind="match",
        name="value",
        left="base",
        right="league",
        on=[],
        mode="benchmark",
        compute=[dict(id="gap", op="difference", args=["base.avg_pts", "league.average"])],
        having=[dict(column="gap", op="gt", value=4)],
        rank=dict(column="gap", order="desc", top=1),
    )
    t = run(monkeypatch, inputs, sample(), league, match).tables["value"]
    assert (
        len(t.order) == 0 and t.possible[0] and not t.assured[0] and not t.coverage["rank_complete"]
    )


def test_days_between_appearances_and_distributions_with_unresolved_endpoints(monkeypatch):
    rows = boxes(
        1,
        [10, 0, 10, 30],
        participation=["played", "unknown", "played", "played"],
        game_date=pd.to_datetime(["2024-01-01", "2024-01-03", "2024-01-05", "2024-01-10"]),
    )
    t = run(monkeypatch, rows, sample(measures=["avg_gap", "sd_pts", "median_pts"])).tables["base"]
    assert t.values["intervals"].tolist() == [2, 3] and t.values["avg_gap"].tolist() == [4.5, 3]
    assert t.values["median_pts"].tolist() == [10, 10] and not t.changes["median_pts"][0]
    for n, inputs in enumerate(([10, 10, 30], [10, 0, 10, 30])):
        assert t.values["sd_pts"][n] == pytest.approx(pstdev(inputs))
    one = run(monkeypatch, rows.iloc[:1], sample(measures=["avg_gap"])).tables["base"]
    import math

    assert math.isnan(one.values["avg_gap"][0]) and not one.missing["avg_gap"][0]


@pytest.mark.parametrize("stat", ["fg_pct", "fta_rate", "ts_pct"])
def test_shooting_ranges_keep_zero_attempts_out_of_both_numeric_sides(monkeypatch, stat):
    frame = boxes(1, [0, 0, 2], fga=[0, 1, 2], fgm=[0, 0, 1], fta=[0, 0, 1])
    q = sample(
        bands=[dict(id="band", stat=stat, cuts=[0.1, 0.10000001, 0.10000002, 0.10000003])],
        grid=True,
        subtotals=["band"],
    )
    t = run(monkeypatch, frame, q).tables["base"]
    data = {t.keys.band.iloc[i]: t.values["games"][i] for i in t.order}
    assert data == {
        "All": 3,
        "Undefined": 1,
        "< 0.1": 1,
        "0.1 to < 0.10000001": 0,
        "0.10000001 to < 0.10000002": 0,
        "0.10000002 to < 0.10000003": 0,
        "≥ 0.10000003": 1,
    }


def test_matchup_conditions_do_not_require_both_players_to_win(monkeypatch):
    a = boxes(3, [40, 20, 50, 60], wl=["W", "L", "W", "W"])
    b = boxes(
        4,
        [8, 30, 0, 0],
        wl=["L", "W", "L", "L"],
        team_id=20,
        opponent_team_id=10,
        participation=["played", "played", "unknown", "did_not_play"],
    )
    q = sample(opposed=True, player_ids=[3, 4], steps=[dict(wl="W")])
    t = run(monkeypatch, pd.concat([a, b]), q).tables["base"]
    assert t.values["avg_pts"].tolist() == [40, 30, 45]
    assert t.changes["avg_pts"].tolist() == [True, False]
    assert set(t.records[0].game_id) == {"0000000001", "0000000002"}


def test_only_games_between_possible_cutoffs_are_unsettled(monkeypatch):
    from nbatools.engine.study.result import render

    # The first sample has a disputed fourth game and a possible interior
    # appearance. The other sample uses different, verified appearances.
    start = boxes(1, [9, 0, 8, 0], participation=["played", "unknown", "played", "unknown"])
    later = boxes(1, [10, 20, 30, 40, 50])
    stages = [
        sample("original"),
        sample(
            "later",
            POST,
            boundary=dict(stage="original", on=dict(player="player"), column="last_date", op="gt"),
        ),
    ]
    result = run(monkeypatch, {REG: start, POST: later}, *stages)
    first = render(result, generation="controlled", view="original")["rows"][0]["evidence"]
    assert "first_date" not in first["uncertain_measures"]
    assert first["value_ranges"]["last_date"] == ["2024-01-03", "2024-01-04"]
    # The fifth is always after the cutoff. The fourth might be after it.
    proof = render(result, generation="controlled", drill=0)
    (row,) = proof["rows"]
    assert row["evidence"]["membership_complete"] and not proof["complete"]
    assert row["evidence"]["value_ranges"]["games"] == [1, 2]
    assert row["evidence"]["value_ranges"]["avg_pts"] == [45, 50]
    assert "one possible history" in proof["support"]["scope"]
    assert row["values"]["games"] is row["values"]["avg_pts"] is None
    assert [r["game"]["pts"] for r in proof["support"]["records"]] == [50, 40]
    # If the only disputed game is internal, the last date and the entire
    # dependent sample are fixed, even though the original average is not.
    resolved = run(monkeypatch, {REG: start.iloc[:3], POST: later}, *stages)
    end = render(resolved, generation="controlled")
    assert end["complete"] and end["rows"][0]["values"]["avg_pts"] == 45


def test_missing_and_conflicting_births_keep_scoring_and_withhold_age(monkeypatch):
    from nbatools.engine.study import history

    frame = boxes(3, [12, 20])
    for roster in (
        pd.DataFrame(),
        pd.DataFrame(
            dict(season=SEASON, player_id=[3, 3], birth_date=["2000-01-01", "2001-01-01"])
        ),
    ):
        monkeypatch.setattr(history, "read_csv", lambda _, r=roster: r)
        q = sample(measures=["total_pts", "avg_age"])
        t = run(monkeypatch, frame, q).tables["base"]
        assert t.values["total_pts"].tolist() == [32]
        assert t.missing["avg_age"].all() and not t.coverage["complete"]
        selected = run(
            monkeypatch, frame, sample(window=dict(mode="first", size=2, max_age=21))
        ).tables["base"]
        assert not len(selected.order) and not selected.coverage["membership_complete"]


def test_computed_alias_does_not_attach_unrelated_shooting_inputs(monkeypatch):
    from nbatools.engine.study.result import render

    q = sample(
        measures=["total_fgm", "total_fga", "total_pts"],
        compute=[dict(id="fg_pct", op="ratio", args=["total_pts", "total_fga"])],
    )
    result = render(run(monkeypatch, boxes(1, [10, 20]), q), generation="controlled")
    assert "fg_pct" not in result["rows"][0]["rate_inputs"]


def test_a_difference_of_point_gaps_preserves_the_percentage_point_unit(monkeypatch):
    # 45% is five points above 40% and two above 43%. The gaps differ by three.
    frame = boxes(7, [18], fgm=9, fga=20)
    games = sample(
        measures=["fg_pct"],
        compute=[
            dict(id="league_gap", op="difference", args=["fg_pct", 0.40]),
            dict(id="personal_gap", op="difference", args=["fg_pct", 0.43]),
        ],
    )
    stage = dict(
        name="compare",
        kind="derive",
        source="base",
        compute=[dict(id="gap", op="difference", args=["league_gap", "personal_gap"])],
    )
    result = run(monkeypatch, frame, games, stage).tables["compare"]
    assert result.shape.columns["gap"].unit == "percentage points"
    assert result.values["gap"][0] == 3


def test_exact_group_median_and_extrema_feed_following_tests(monkeypatch):
    rows = pd.concat([boxes(1, [2], fgm=1, fga=5), boxes(2, [4], fgm=2, fga=5)])
    games = sample(measures=["fg_pct"])
    midpoint = dict(
        name="peers",
        kind="summary",
        source="base",
        by=[],
        metrics=[dict(id=op, op=op, column="fg_pct") for op in ("median", "min", "max")],
        compute=[
            dict(id="above", op="difference", args=["max", "median"]),
            dict(id="below", op="difference", args=["median", "min"]),
        ],
        having=[
            dict(column="median", op="eq", value=0.3),
            dict(column="above", op="eq", value="below"),
        ],
    )
    result = run(monkeypatch, rows, games, midpoint).tables["peers"]
    assert result.values["median"][0] == 0.3
    assert result.order.tolist() == [0] and result.values["above"][0] == 10


@pytest.mark.parametrize("points,may_qualify", [(20, False), (40, True)])
def test_disputed_opponent_membership_keeps_independent_season_counts(
    monkeypatch, points, may_qualify
):
    participants = {
        POST: boxes(1, [97], team_id=20),
        REG: pd.concat(
            [
                boxes(1, [32, 35], side_disputed=False),
                boxes(
                    2, [points, 0], participation=["played", "unknown"], side_disputed=[False, True]
                ),
            ]
        ),
    }
    clubs = sample("clubs", POST, subject="team", by=["team", "season"])
    stages = [
        clubs,
        sample(
            by=["player", "season"],
            member=dict(stage="clubs", on=dict(opponent="team", season="season")),
            having=[dict(column="avg_pts", op="ge", value=25)],
        ),
        dict(
            kind="summary",
            name="qualifiers",
            source="base",
            by=["player"],
            metrics=[dict(id="years", op="distinct", column="season")],
            rank=dict(column="years", order="desc", top=1),
        ),
    ]
    t = run(monkeypatch, participants, *stages).tables["qualifiers"]
    assert t.coverage["complete"] == (not may_qualify)
    assert set(t.keys.player[t.assured]) == {1}
    assert set(t.keys.player[t.possible]) == ({1, 2} if may_qualify else {1})
    assert t.bounds.position_complete[0] and bool(t.bounds.ties_complete[0]) == (not may_qualify)


def _crossing(threshold, op="gt"):
    running = sample(
        "totals",
        measures=["total_pts"],
        window=dict(mode="running"),
        having=[dict(column="total_pts", op="ge", value=threshold)],
        rank=dict(column="last_date", order="asc", within=["player"], top=1),
    )
    dates = dict(
        name="dates",
        kind="summary",
        by=["player"],
        source="totals",
        metrics=[
            dict(id="when", op="min", column="last_date"),
            dict(id="hits", op="count"),
        ],
    )
    later = sample(
        "later", boundary=dict(stage="dates", on={"player": "player"}, column="when", op=op)
    )
    return running, dates, later


def test_guaranteed_ranked_group_survives_summary_and_date_binding(monkeypatch):
    from nbatools.engine.study.result import render

    frame = boxes(1, [25, 20, 30, 5, 10, 15])
    frame.loc[1, "participation"] = "unknown"
    study = run(monkeypatch, frame, *_crossing(60))
    dates = render(study, generation="test", view="dates")
    assert dates["membership_complete"] and not dates["complete"]
    proof = dates["rows"][0]["evidence"]
    assert proof["value_ranges"]["when"] == ["2024-01-03", "2024-01-04"]
    assert proof["uncertain_measures"] == ["when"]
    assert dates["rows"][0]["values"]["hits"] == 1
    result = render(study, generation="test", drill=0)
    assert result["membership_complete"] and not result["complete"]
    (row,) = result["rows"]
    assert row["evidence"]["value_ranges"]["avg_pts"] == [10, 12.5]
    assert row["evidence"]["value_ranges"]["games"] == [2, 3]
    assert "boundary_date" not in row["context"]
    assert [r["game"]["pts"] for r in result["support"]["records"]] == [15, 10]


def test_milestone_may_be_absent_or_have_no_later_games(monkeypatch):
    from nbatools.engine.study.result import render

    frame = boxes(1, [25, 20, 30, 5, 10, 15])
    frame.loc[1, "participation"] = "unknown"
    for floor, certain_date in [(90, False), (83, True)]:
        study = run(monkeypatch, frame, *_crossing(floor))
        assert study.tables["dates"].coverage["membership_complete"] == certain_date
        result = render(study, generation="test")
        assert not result["membership_complete"] and not result["rows"]
        assert result["possible_entrants"][0]["keys"] == {"player": 1}


def test_one_boundary_selects_a_whole_suffix_in_each_resolution(monkeypatch):
    from nbatools.engine.study.result import render

    # If game 2 counts, cross on day 3. Otherwise cross on day 6.
    # Days 4 through 6 enter together. A lone 30 would be a spurious upper bound.
    rows = boxes(1, [20, 35, 10, 1, 0, 30, 8, 12])
    rows.loc[1, "participation"] = "unknown"
    stages = _crossing(60)
    study = run(monkeypatch, rows, *stages)
    (row,) = render(study, generation="test")["rows"]
    assert row["evidence"]["membership_complete"]
    assert row["evidence"]["value_ranges"]["avg_pts"] == [10, 10.2]
    assert row["evidence"]["value_ranges"]["games"] == [2, 5]


def test_compact_windows_use_only_overlapping_choices_and_preserve_drill(monkeypatch):
    from nbatools.engine.selection import UnsupportedOperation
    from nbatools.engine.study.result import render

    frame = boxes(1, list(range(100)))
    frame.loc[1::8, "participation"] = "unknown"
    query = sample(
        measures=["total_pts", "avg_pts", "fg_pct", "wins"],
        window=dict(mode="rolling", size=3),
        rank=dict(column="avg_pts", order="desc", within=["player"], top=1),
    )
    t = run(monkeypatch, frame, query)
    result = render(t, generation="controlled", drill=0)
    (row,) = result["rows"]
    assert row["rank"] == 1 and row["evidence"]["membership_complete"]
    assert row["evidence"]["value_ranges"]["total_pts"] == [293, 294]
    assert row["values"]["wins"] == 3 and row["values"]["fg_pct"] == 1 / 3
    assert [r["game"]["pts"] for r in result["support"]["records"]] == [99, 98, 96]
    assert len(t.tables["base"].records[1].index) < 2 * len(frame)
    frame.loc[:10, "participation"] = "unknown"
    with pytest.raises(UnsupportedOperation, match="overlapping disputed"):
        run(monkeypatch, frame, query)


def test_shared_slices_do_not_spread_missing_values_or_cross_seasons(monkeypatch):
    rows = boxes(5, [1, 7, 6, 3, 12, 8, 2], season=["2022-23"] * 4 + [SEASON] * 3)
    rows.loc[0, "fga"] = None
    for mode, expected in [
        ("running", [1, 8, 14, 17, 12, 20, 22]),
        ("rolling", [8, 13, 9, 20, 10]),
    ]:
        q = sample(
            measures=["total_pts", "fg_pct"],
            by=["player", "season"],
            window=dict(mode=mode, reset="season", **({"size": 2} if mode == "rolling" else {})),
        )
        table = run(monkeypatch, rows, q).tables["base"]
        assert table.values["total_pts"].tolist() == expected
        assert table.missing["fg_pct"].sum() == (1 if mode == "rolling" else 4)
        assert table.values["fg_pct"][-1] == 1 / 3
        assert not table.coverage["complete"]
    under = sample(window=dict(mode="rolling", size=30))
    assert not len(run(monkeypatch, rows, under).tables["base"].order)


def test_no_intersection_preview_or_impossible_qualifier(monkeypatch):
    from nbatools.engine.study.result import render

    ava = boxes(1, [0, 30, 20, 5, 20])
    ava.loc[1, "participation"] = "unknown"
    other = boxes(2, [6, 6, 6, 6, 6, 10])
    frame = pd.concat([ava, other])
    stages = _crossing(40, "lt")
    data = render(run(monkeypatch, frame, *stages), generation="fixture", drill=0)
    (row,) = data["rows"]
    assert row["values"]["games"] is row["values"]["avg_pts"] is None
    assert [(x["games"], x["avg_pts"]) for x in row["evidence"]["outcomes"]] == [
        (3, 25 / 3),
        (2, 15),
    ]
    assert [r["game"]["pts"] for r in data["support"]["records"]] == [5, 20, 0]
    for condition in (False, True):
        if condition:
            stages[-1]["having"] = [dict(column="avg_pts", op="lt", value=7)]
        stages[-1]["rank"] = dict(column="avg_pts", order="asc", top=1)
        result = render(run(monkeypatch, frame, *stages), generation="fixture")
        (winner,) = result["rows"]
        assert winner["keys"] == {"player": 2} and winner["values"]["avg_pts"] == 6
        assert winner["rank"] == winner["tied"] == 1 and result["complete"]
        assert not result["possible_entrants"]


def test_shared_history_in_matched_samples_and_derived_threshold(monkeypatch):
    from nbatools.engine.study.result import render

    frame = boxes(1, [0, 30, 20, 5, 20])
    frame.loc[1, "participation"] = "unknown"
    totals, dates, prior = _crossing(40, "lt")
    following = prior | dict(name="other", boundary=prior["boundary"] | dict(op="ge"))
    compare = dict(
        kind="match",
        name="both",
        on=["player"],
        left="later",
        right="other",
        compute=[dict(id="diff", op="difference", args=["other.avg_pts", "later.avg_pts"])],
    )
    stages = [totals, dates, prior, following, compare]
    result = render(run(monkeypatch, frame, *stages), generation="fixture")
    (row,) = result["rows"]
    assert row["values"]["diff"] is None
    # Samples share the same date. The two cross-products give fictitious changes.
    assert row["evidence"]["value_ranges"]["diff"] == [0, float(Fraction(35, 3))]
    assert [(c["later.games"], c["other.games"]) for c in row["evidence"]["outcomes"]] == [
        (3, 1),
        (2, 3),
    ]
    compare["having"] = [dict(column="diff", op="eq", value=5)]
    filtered = render(run(monkeypatch, frame, *stages), generation="fixture")
    assert filtered["complete"] and not filtered["rows"] and not filtered["possible_entrants"]


@pytest.mark.parametrize("mode", ["rolling", "running"])
def test_withhold_only_over_budget_subject_and_keep_unresolved_competitor(monkeypatch, mode):
    from nbatools.engine.study.result import render

    disputed = boxes(1, [50] * 14)
    disputed.loc[1:10, "participation"] = "unknown"
    frame = pd.concat([disputed, boxes(2, [1, 2, 3, 4]), boxes(3, [3, 4, 5, 6])])
    stage = sample(
        window=dict(mode=mode, **({"size": 3} if mode == "rolling" else {})),
        rank=dict(column="avg_pts", order="desc", within=["player"], top=1, percentile=True),
    )
    data = render(run(monkeypatch, frame, stage), generation="fixture")
    assert not data["complete"] and not data["membership_complete"]
    assert data["withheld"] == [dict(keys=dict(player=1), labels=dict(player="Player 1"))]
    assert [r["keys"]["player"] for r in data["rows"]] == [2, 3]
    assert all(r["rank"] == 1 and r["evidence"]["membership_complete"] for r in data["rows"])
    stage["rank"].pop("within")
    global_result = render(run(monkeypatch, frame, stage), generation="fixture")
    (row,) = global_result["rows"]
    assert row["keys"]["player"] == 3
    assert not global_result["rank_complete"] and not row["evidence"]["membership_complete"]
    assert row["rank"] is row["evidence"]["verified_rank"] is row["values"]["percentile"] is None
    assert any("evaluated groups only" in note for note in global_result["notes"])


def test_shared_game_is_not_independently_added_to_an_unrestricted_baseline(monkeypatch):
    from nbatools.engine.study.result import render

    frame = boxes(1, [0, 30, 20, 5, 20])
    frame.loc[1, "participation"] = "unknown"
    totals, dates, prior = _crossing(40, "lt")
    prior["measures"] = ["total_pts", "fg_pct"]
    compare = dict(
        kind="match",
        name="both",
        on=["player"],
        left="base",
        right="later",
        compute=[dict(id="rest", op="difference", args=["base.total_pts", "later.total_pts"])],
    )
    stages = [totals, dates, prior, sample(measures=["total_pts", "fg_pct"]), compare]
    result = render(run(monkeypatch, frame, *stages), generation="fixture")
    (row,) = result["rows"]
    assert row["values"]["rest"] is None
    assert row["evidence"]["value_ranges"]["rest"] == [20, 45]
    assert row["rate_inputs"]["later.fg_pct"] == (None, None)
    compare["having"] = [dict(column="rest", op="lt", value=40)]
    filtered = render(run(monkeypatch, frame, *stages), generation="fixture")
    (row,) = filtered["rows"]
    assert row["values"]["rest"] == 20 and not row["evidence"]["membership_complete"]
    assert row["rate_inputs"]["later.fg_pct"] == (6, 18)
    assert row["rate_inputs"]["base.fg_pct"] == (8, 24)


@pytest.mark.parametrize("disputes", [9, 14])
def test_matched_windows_charge_only_consistent_assignment_pairs(monkeypatch, disputes):
    from nbatools.engine.study.result import render

    # Every uncertain scoring game is shared. Extra disputed games
    # outside the overlap can change game counts but never the difference.
    points = [1, *([0] * disputes), 1]
    points[8] = 10
    variable = boxes(1, points)
    variable.loc[1:disputes, "participation"] = "unknown"
    frame = pd.concat([variable, boxes(2, points)])
    kw = dict(measures=["total_pts"], window=dict(mode="first", size=20))
    early = sample("early", end_date="2024-01-09", **kw)
    late = sample("late", start_date=f"2024-01-{disputes - 5:02d}", **kw)
    compare = dict(
        kind="match",
        name="paired",
        on=["player"],
        left="early",
        right="late",
        compute=[dict(id="diff", op="difference", args=["early.total_pts", "late.total_pts"])],
        rank=dict(column="diff", order="asc", top=1),
    )
    study = run(monkeypatch, frame, early, late, compare)
    result = render(study, generation="fixture")
    if disputes == 9:
        assert len(study.tables["paired"].samples.group) == 513
        assert result["rank_complete"] and result["membership_complete"]
        assert len(result["rows"]) == 2
        assert all(
            r["values"]["diff"] == 0 and r["rank"] == 1 and r["tied"] == 2 for r in result["rows"]
        )
        assert not result["complete"]  # counts still depend on participation
    else:
        assert result["withheld"] == [dict(keys=dict(player=1), labels=dict(player="Player 1"))]
        (settled,) = result["rows"]
        assert settled["values"]["diff"] == 0 and settled["rank"] is None
        assert not result["rank_complete"] and not result["membership_complete"]


@pytest.mark.parametrize("mode", ["first", "running"])
def test_independent_groups_remain_visible_when_only_expansion_exceeds_work_limit(
    monkeypatch, mode
):
    from nbatools.engine.study import history, spans
    from nbatools.engine.study.result import render

    variable = boxes(1, [12] * 12)
    variable.loc[1:4, "participation"] = "unknown"
    frame = pd.concat([variable, boxes(2, [0, 12, 12])])
    monkeypatch.setattr(history, "MAX_TIMELINE_ROWS", 50)
    monkeypatch.setattr(spans, "MAX_WINDOW_ROWS", 50)
    stage = sample(
        by=["player", "venue"] if mode == "first" else ["player"],
        window=dict(mode=mode, **({"size": 3} if mode == "first" else {})),
        rank=dict(column="avg_pts", order="desc", top=1, within=["player"]),
    )
    result = render(run(monkeypatch, frame, stage), generation="fixture")
    assert not result["complete"]
    assert result["withheld"][0]["keys"] == {"player": 1}
    assert [(r["keys"]["player"], r["rank"], r["values"]["avg_pts"]) for r in result["rows"]] == [
        (2, 1, 8)
    ]


@pytest.mark.parametrize("second", [10, 15])
def test_milestone_cutoff_carries_one_competition_into_every_dependent_sample(monkeypatch, second):
    from nbatools.engine.study.result import render

    first = boxes(1, [0, 30, 20, 5, 20])
    first.loc[1, "participation"] = "unknown"
    other = boxes(2, [second] * 5)
    frame = pd.concat([first, other])
    stages = list(_crossing(40, "lt"))
    stages[-1]["rank"] = dict(column="avg_pts", order="desc", top=1)
    count = dict(
        kind="summary",
        name="size",
        by=[],
        source="later",
        metrics=[dict(id="n", op="count"), dict(id="avg", op="mean", column="avg_pts")],
    )
    data = render(run(monkeypatch, frame, *stages, count), generation="test")
    (row,) = data["rows"]
    # The disputed game gives player 1 either 25/3 or 30/2. Player 2 has
    # a constant average. At 10 the winner changes. At 15 a tie is possible.
    assert row["evidence"]["membership_complete"]
    if second == 10:
        assert row["values"] == {"n": 1, "avg": None}
        assert row["evidence"]["value_ranges"] == {"avg": [10, 15]}
    else:
        assert row["values"] == {"n": None, "avg": 15}
        assert row["evidence"]["value_ranges"] == {"n": [1, 2]}
    chosen = sample("won", member=dict(stage="later", on={"player": "player"}))
    study = run(monkeypatch, frame, *stages, chosen)
    data = render(study, generation="test", drill=0)
    (winner,) = data["rows"]
    assert winner["keys"]["player"] == 2
    assert winner["values"]["games"] == len(data["support"]["records"]) == 5
    assert winner["values"]["avg_pts"] == second
    assert winner["evidence"]["membership_complete"] == (second == 15)
    assert [r["keys"]["player"] for r in data["possible_entrants"]] == [1]


def test_unresolved_cutoff_cannot_split_a_single_pass_into_independent_games(monkeypatch):
    from nbatools.engine.study import choices
    from nbatools.engine.study.result import render

    # Both competitors can displace player 2. Simulate a limit permitting
    # each player's two paths but not their four-way board.
    monkeypatch.setattr(choices, "MAX_RESOLUTIONS", 2)
    first, third = (boxes(i, [0, 30, 20, 5, 20]) for i in (1, 3))
    first.loc[1, "participation"] = third.loc[1, "participation"] = "unknown"
    frame = pd.concat([first, boxes(2, [10] * 5), third, boxes(4, [30] * 5)])
    stages = _crossing(40, "lt")
    stages[-1]["rank"] = dict(column="avg_pts", order="desc", top=2)
    qualified = sample("qualified", member=dict(stage="later", on={"player": "player"}))
    data = render(run(monkeypatch, frame, *stages, qualified), generation="test")
    assert not data["complete"]
    assert {row["keys"]["player"] for row in data["withheld"]} == {2}
    assert [row["keys"]["player"] for row in data["rows"]] == [4]
    assert data["rows"][0]["values"]["games"] == 5
    assert data["rows"][0]["evidence"]["membership_complete"]
    assert {row["keys"]["player"] for row in data["possible_entrants"]} == {1, 3}


def test_one_expensive_reference_preserves_other_resolved_dates(monkeypatch):
    from nbatools.engine.study import bindings
    from nbatools.engine.study.result import render

    monkeypatch.setattr(bindings, "MAX_WORK", 6)
    first = boxes(1, [0, 30, 20, 5, 20])
    first.loc[1, "participation"] = "unknown"
    second = boxes(2, [3, 9, 21, 6, 8, 12, 19, 10])
    second.loc[1:2, "participation"] = "unknown"
    frame = pd.concat([first, second, boxes(3, [20, 20, 20])])
    stages = _crossing(40, "lt")
    data = render(run(monkeypatch, frame, *stages), generation="test")
    assert {row["keys"]["player"] for row in data["withheld"]} == {2}
    assert any("linked calculation limit" in s for s in data["notes"])
    assert [row["keys"]["player"] for row in data["rows"]] == [1, 3]
    first, other = data["rows"]
    assert first["evidence"]["value_ranges"]["avg_pts"] == [25 / 3, 15]
    assert other["values"]["avg_pts"] == 20
    assert all(x["evidence"]["membership_complete"] for x in data["rows"])


def test_combined_league_shot_accuracy_excludes_zero_attempts_only_from_denominator(monkeypatch):
    from nbatools.interpretation import translate

    frame = pd.concat(
        [
            boxes(1, [2, 18], fgm=[1, 9], fga=[2, 10]),
            boxes(2, [0], fgm=[0], fga=[5]),
            boxes(3, [0], fgm=[0], fga=[0]),
        ]
    )
    request = translate("FG% vs league average in 2023-24")
    table = run(monkeypatch, frame, *request.stages).tables["relative"]
    assert list(table.values["baseline.average"]) == pytest.approx([10 / 17] * 3)
    assert list(table.values["baseline.total_fga"]) == [17] * 3
    assert table.values["sample.fg_pct"][0] == pytest.approx(10 / 12)
    assert table.values["sample.fg_pct"][1] == 0
    assert pd.isna(table.values["sample.fg_pct"][2])
    assert table.values["delta"][0] == pytest.approx(100 * (10 / 12 - 10 / 17))
    assert table.values["delta"][1] == pytest.approx(-100 * 10 / 17)
    assert pd.isna(table.values["delta"][2])
    assert table.shape.columns["delta"].unit == "percentage points"


def test_study_display_sort_keeps_analytical_ties_and_canonical_drill_indices(monkeypatch):
    from nbatools.engine.page import Page
    from nbatools.engine.study.result import render

    frame = pd.concat(
        [
            boxes(11, [22], fgm=0, fga=0),
            boxes(13, [20], fgm=2, fga=5),
            boxes(12, [20], fgm=3, fga=6),
            boxes(14, [20], fgm=4, fga=8),
            boxes(15, [19], fgm=6, fga=6),
        ]
    )
    q = sample(
        measures=["avg_pts", "fg_pct"],
        by=["player"],
        rank={"column": "avg_pts", "order": "desc", "top": 2},
    )
    data = run(monkeypatch, frame, q)
    canonical = render(data, generation="current")
    assert [x["keys"]["player"] for x in canonical["rows"]] == [11, 12, 13, 14]
    for order, expected in [("-fg_pct", [12, 14, 13, 11]), ("fg_pct", [13, 12, 14, 11])]:
        for idx, who in enumerate(expected):
            page = Page(
                request=data.request, generation="current", order_by=order, offset=idx, page_size=1
            )
            result = render(
                data, generation="current", order_by=page.order_by, offset=idx, page_size=1
            )
            (row,) = result["rows"]
            assert row["rank"] == (1 if who == 11 else 2)
            assert row["keys"]["player"] == who
            assert result["order_by"] == order and result["group_count"] == 4
            assert result["leaders"] == canonical["rows"][:1]
            assert result["has_more"] == (idx < 3)
            log = render(data, generation="current", drill=row["drill_index"])
            assert log["support"]["records"][0]["game"]["player_id"] == who
    assert render(data, generation="current") == canonical
    for options in (
        {"order_by": "avg_pts"},
        {"order_by": "fg_pct", "generation": "current", "drill": 0},
        {"order_by": "--fg_pct", "generation": "current"},
        {"order_by": "not_a_measure", "generation": "current"},
    ):
        with pytest.raises(ValidationError):
            Page(request=data.request, **options)


def test_study_sort_does_not_order_by_one_possible_history(monkeypatch):
    from nbatools.engine.study.result import render

    disputed = boxes(1, [20, 35, 10, 1, 0, 30, 8, 12])
    disputed.loc[1, "participation"] = "unknown"
    study = run(monkeypatch, pd.concat([disputed, boxes(2, [61, 5, 5])]), *_crossing(60))
    for order in ("avg_pts", "-avg_pts"):
        known, unknown = render(study, generation="test", order_by=order)["rows"]
        assert known["values"]["avg_pts"] == 5
        assert unknown["values"]["avg_pts"] is None
        assert unknown["evidence"]["value_ranges"]["avg_pts"] == [10, 10.2]


def test_player_history_cache_is_scoped_and_copied(monkeypatch):
    from contextlib import nullcontext

    from nbatools.data.dataframe_cache import BoundedDataFrameCache

    cache = BoundedDataFrameCache(max_entries=3, max_bytes=100_000)
    monkeypatch.setattr(player_games, "FRAME_CACHE", cache)
    monkeypatch.setattr(player_games, "data_generation_context", nullcontext)
    generation = "first"
    monkeypatch.setattr(player_games, "data_source_cache_key", lambda: generation)
    loads = []

    def load(request, *, source_fields, retain_seasons=True, **kwargs):
        loads.append((generation, source_fields, retain_seasons))
        data = boxes(3, [14, 13])
        data.loc[1, "participation"] = "unknown"
        part = PlayerSeason(generation, date(2024, 3, 5), data, True, "partial clocks")
        return player_games.GameSource(part, data, None, ("keep evidence",))

    monkeypatch.setattr(player_games, "_execute", load)
    stage = StudyRequest(
        version="2", stages=[sample(season="2003-04", end_season=SEASON, player_ids=[3])]
    ).stages[0]
    q = stage.read_request()
    first = player_games.read_games(q, {"pts"})
    first.season.rows.loc[0, "pts"] = 19
    second = player_games.read_games(q, {"pts"})
    assert second.players.pts.tolist() == [14, 13]
    assert second.season.rows.participation.tolist() == ["played", "unknown"]
    assert second.season.cutoff == date(2024, 3, 5) and second.season.ongoing
    assert second.season.clock_note == "partial clocks" and second.notes == ("keep evidence",)
    assert loads == [("first", {"pts"}, False)]
    player_games.read_games(q, {"age"})
    generation = "second"
    assert player_games.read_games(q, {"pts"}).season.generation == "second"
    player_games.read_games(q.model_copy(update={"player_ids": (4,)}), {"pts"})
    assert len(loads) == 4 and cache.info().evictions == 1
    filtered = stage.model_dump() | {"steps": [dict(player_id=4, state="missed")]}
    request = StudyRequest(version="2", stages=[filtered]).stages[0].read_request()
    for _ in range(2):
        player_games.read_games(request, {"pts"})
    assert len(loads) == 6 and loads[-1][2]


def test_game_level_or_counts_both_hits_once(monkeypatch):
    from nbatools.interpretation import translate

    games = boxes(8, [15, 23, 28, 19], ast=[10, 3, 8, 4])
    for connector, expected in (("or", 3), ("and", 1)):
        q = translate(
            f"How often did Lee score 20+ points {connector} have 7+ assists in {SEASON}",
            resolver={"lee": 8}.get,
        )
        v = run(monkeypatch, games, *q.stages).tables["frequency"].values
        assert v["matching_games"].tolist() == [expected]
        assert v["eligible_games"].tolist() == [4] and v["hit_rate"].tolist() == [expected / 4]


def test_age_cut_on_birthday_and_missing_evidence(monkeypatch):
    from nbatools.data.player_games import CoverageGap
    from nbatools.engine.study import history
    from nbatools.interpretation import translate

    frame = boxes(3, [21, 24, 0])
    stage = translate("Players under 22 averaging 18 points 2023-24").stages[0]
    roster = pd.DataFrame(dict(season=SEASON, player_id=[3], birth_date=["2002-01-03"]))
    monkeypatch.setattr(history, "read_csv", lambda _: roster)
    result = run(monkeypatch, frame, stage).tables[stage.name]
    assert result.values["avg_pts"][result.order].tolist() == [22.5]
    monkeypatch.setattr(history, "read_csv", lambda _: pd.DataFrame())
    with pytest.raises(CoverageGap, match="birth"):
        run(monkeypatch, frame, stage)


def test_box_counts_add_only_with_the_same_basis(monkeypatch):
    from nbatools.engine.study.schema import compile_stages

    frame = boxes(4, [12, 19], ast=[10, 2], reb=[3, 5])
    for prefix, unit, expected in (
        ("avg_", "(PTS+REB+AST)/G", 25.5),
        ("total_", "PTS+REB+AST", 51),
    ):
        a, b, c = [prefix + stat for stat in ("pts", "reb", "ast")]
        stage = sample(
            measures=[a, b, c],
            compute=[
                dict(id="pair", op="sum", args=[a, b]),
                dict(id="pra", op="sum", args=["pair", c]),
            ],
        )
        definition = StudyRequest(version="2", stages=[stage])
        assert compile_stages(definition)["base"].columns["pra"].unit == unit
        t = run(monkeypatch, frame, stage).tables["base"]
        assert t.values["pra"].tolist() == [expected]
    for terms in (["avg_pts", "total_reb"], ["avg_pts", "avg_minutes"], ["ft_pct", "fg_pct"]):
        with pytest.raises(ValidationError, match="like units"):
            StudyRequest(
                version="2",
                stages=[sample(measures=terms, compute=[dict(id="mix", op="sum", args=terms)])],
            )


def test_named_ratings_validate_full_player_sample_before_using_snapshot(monkeypatch):
    from nbatools.data import player_games as data_games
    from nbatools.data import ratings
    from nbatools.data.player_games import CoverageGap
    from nbatools.engine.study.result import render_row

    day = date(2024, 1, 2)
    rows = boxes(7, [20, 30], team_id=[10, 30])
    snapshot = pd.DataFrame(
        [
            dict(
                season=SEASON,
                season_type=REG,
                as_of_date=day.isoformat(),
                player_id=7,
                games_played=2,
                net_rating=-1.2,
                off_rating=113.4,
                def_rating=114.6,
            )
        ]
    )
    part = PlayerSeason("closed", day, rows, False)
    monkeypatch.setattr(data_games, "load_player_season", lambda *args: part)
    monkeypatch.setattr(ratings, "read_csv", lambda *args: snapshot)
    stage = dict(
        kind="ratings",
        name="full",
        season=SEASON,
        season_type=REG,
        player_ids=[7],
        measures=["net_rating"],
    )
    query = StudyRequest(version="2", stages=[stage])
    result = render_row(evaluate(query, inspect=True), "full", 0)
    assert result["keys"] == {"player": 7, "season": SEASON}
    assert result["values"] == {"net_rating": -1.2}
    assert result["context"]["games_played"] == 2
    assert result["club"] is None  # matching abbreviations, different IDs
    rows.loc[1, "team_id"] = 10
    assert render_row(evaluate(query), "full", 0)["club"]["team_id"] == 10
    rows.loc[1, "team_id"] = 30
    for changes in [dict(measures=["pace"]), dict(player_ids=[7, 7]), dict(steps=[dict(wl="W")])]:
        with pytest.raises(ValidationError):
            StudyRequest(version="2", stages=[stage | changes])
    valid = snapshot
    for snapshot in [
        valid.assign(season_type=POST),
        valid.assign(games_played=1),
        valid.assign(player_id=4),
        valid.assign(as_of_date="2024-01-01"),
        pd.concat([valid, valid]),
    ]:
        with pytest.raises(CoverageGap):
            evaluate(query, inspect=False)
    snapshot = valid
    part = PlayerSeason("open", day, rows, True)
    with pytest.raises(CoverageGap, match="completed"):
        evaluate(query, inspect=False)
    part = PlayerSeason("closed", day, rows.assign(participation=["played", "unknown"]), False)
    with pytest.raises(CoverageGap, match="appearances"):
        evaluate(query, inspect=False)


def test_empty_scalar_counts_are_opt_in_and_preserve_uncertain_eligibility(monkeypatch):
    from nbatools.engine.study.result import render

    summary = dict(
        kind="summary",
        name="counted",
        source="base",
        by=[],
        metrics=[dict(id="players", op="distinct", column="player")],
    )
    players = sample(having=[dict(column="avg_pts", op="ge", value=25)])
    frame = boxes(2, [10, 60])

    def output(stage):
        return render(run(monkeypatch, frame, players, stage), generation="test")["rows"]

    empty = summary | dict(count_empty=True)
    assert output(empty)[0]["values"] == {"players": 1}
    frame.loc[1, "pts"] = 15
    assert output(summary) == []
    assert output(empty)[0]["values"] == {"players": 0}
    frame.loc[1, ["pts", "participation"]] = [60, "unknown"]
    (row,) = output(empty)
    assert row["values"]["players"] is None
    assert row["evidence"]["value_ranges"]["players"] == [0, 1]
    for change in [
        dict(by=["player"]),
        dict(metrics=[dict(id="points", op="mean", column="avg_pts")]),
    ]:
        with pytest.raises(ValidationError, match="ungrouped count"):
            StudyRequest(version="2", stages=[players, empty | change])


def test_prior_birth_date_does_not_imply_roster_or_complete_field(monkeypatch):
    from nbatools.data.player_games import CoverageGap
    from nbatools.engine.study import history
    from nbatools.engine.study.result import render
    from nbatools.interpretation import translate

    frame = pd.concat([boxes(3, [22, 25]), boxes(4, [30, 28])])
    stage = translate("Players under 23 averaging 22 points 2023-24").stages[0]
    old = "raw/rosters/2022-23.csv"

    def source(path):
        if path != old:
            raise ValueError("Not verified")
        return pd.DataFrame(dict(season="2022-23", player_id=[3], birth_date=["2002-01-03"]))

    monkeypatch.setattr(history, "read_csv", source)
    monkeypatch.setattr(history, "inventory", lambda: {old: None})
    result = render(run(monkeypatch, frame, stage), generation="test")
    (row,) = result["rows"]
    assert row["keys"]["player"] == 3 and row["values"]["avg_pts"] == 23.5
    assert row["rank"] is None and not result["complete"]
    assert result["withheld"][0]["keys"]["player"] == 4
    # A failed integrity check on a file that should be present must not
    # trigger the fallback for missing records.
    monkeypatch.setattr(history, "inventory", lambda: {old: None, "raw/rosters/2023-24.csv": None})
    with pytest.raises(CoverageGap, match="birth"):
        run(monkeypatch, frame, stage)


def test_game_age_extremes_rank_days_not_integer_years(monkeypatch):
    from nbatools.engine.study import history
    from nbatools.engine.study.result import render
    from nbatools.interpretation import translate

    frame = pd.concat([boxes(3, [28]), boxes(8, [32])])
    births = pd.Series({3: pd.Timestamp("1999-01-02"), 8: pd.Timestamp("1999-01-03")})
    monkeypatch.setattr(history, "_births", lambda *args: births)
    for direction, player in [("youngest", 8), ("oldest", 3)]:
        request = translate(f"{direction} player to score 25 in 2023-24")
        data = render(run(monkeypatch, frame, *request.stages), generation="test")
        (row,) = data["rows"]
        assert row["keys"]["player"] == player
        assert row["values"]["avg_age"] == 24
        assert row["values"]["age_days"] == (pd.Timestamp("2024-01-01") - births[player]).days
        assert row["rank"] == 1


def test_debut_floor_only_needs_start_evidence_and_possible_window(monkeypatch):
    from nbatools.data import basketball
    from nbatools.engine.study.result import render

    request = sample(
        measures=["total_pts"],
        window=dict(mode="first", size=3, reset="career"),
        having=[dict(column="games", op="eq", value=3)],
    )
    first = boxes(2, [3, 4, 7] + [100] * 12)
    first.loc[3:, "participation"] = "unknown"
    first.loc[1:, "season"] = "2024-25"
    first.loc[1:, "game_date"] = pd.date_range("2024-10-22", periods=len(first) - 1)
    short = boxes(9, [40, 40], season="2024-25")
    called = []

    def load(frame, season, kind, fields):
        called.append((season, frame.player_id.tolist()))
        return frame.assign(rookie="yes"), []

    monkeypatch.setattr(basketball, "attach", load)
    result = render(run(monkeypatch, pd.concat([first, short]), request), generation="test")
    assert called == [(SEASON, [2])]
    (row,) = result["rows"]
    assert row["values"]["total_pts"] == 14 and result["complete"]
    assert render(run(monkeypatch, short, request), generation="test")["rows"] == []
    # Count even a disputed slot toward the upper bound on eligibility.
    disputed = boxes(1, [3, 4, 5, 6], rookie="yes")
    disputed.loc[1, "participation"] = "unknown"
    (row,) = render(run(monkeypatch, disputed, request), generation="test")["rows"]
    assert row["values"]["total_pts"] is None
    assert row["evidence"]["value_ranges"]["total_pts"] == [12, 14]


def test_focus_after_rank_keeps_all_tied_peers_and_drills(monkeypatch):
    from nbatools.engine.study.result import render

    frame = pd.concat([boxes(i, [n, n]) for i, n in enumerate((18, 22, 18, 13), 1)])
    stage = sample(rank=dict(column="avg_pts", order="desc", focus_id=3))
    study = run(monkeypatch, frame, stage)
    page = render(study, generation="controlled", page_size=1)
    assert page["group_count"] == 1 and page["stages"][0]["inputs"] == 4
    (row,) = page["rows"]
    assert row["rank"] == row["tied"] == 2 and row["keys"]["player"] == 3
    assert not page.get("leaders") and not page["has_more"]
    drill = render(study, generation="controlled", drill=0)
    assert {r["game"]["player_id"] for r in drill["support"]["records"]} == {3}
    for conflict in (dict(player_ids=[3]), dict(by=["player", "team"])):
        with pytest.raises(ValidationError, match="Focus one"):
            run(monkeypatch, frame, stage | conflict)
    with pytest.raises(ValidationError, match="Focus one"):
        run(monkeypatch, frame, stage, dict(kind="derive", name="more", source="base"))


@pytest.mark.parametrize("disputed", [2, 35])
def test_component_shares_reuse_the_same_count_in_the_denominator(monkeypatch, disputed):
    """Both enumerated samples and compressed bounds must fit the same arithmetic."""
    from nbatools.engine.study.result import render

    def counting(name, kind, confirmed):
        frame = boxes(
            2,
            [10] * (confirmed + disputed),
            participation=["played"] * confirmed + ["unknown"] * disputed,
        )
        games = sample(name + "_games", kind, measures=["games"], by=["player", "game"])
        count = dict(
            kind="summary",
            name=name,
            source=games["name"],
            by=[],
            metrics=[dict(id="n", op="count")],
            count_empty=True,
            compute=[dict(id="plus", op="sum", args=[3, "n"])],
        )
        return frame, games, count

    a, regular, first = counting("reg", REG, 8)
    b, playoffs, second = counting("post", POST, 22)
    pair = dict(
        kind="match",
        name="pair",
        left="reg",
        right="post",
        on=[],
        compute=[
            dict(id="total", op="sum", args=["reg.n", "post.n"]),
            dict(id="same", op="sum", args=["reg.n", "reg.n"]),
            dict(id="part", op="share", args=["reg.n", "total"]),
            dict(id="half", op="share", args=["reg.n", "same"]),
            dict(id="independent", op="share", args=["reg.n", "post.n"]),
            dict(id="prior", op="ratio", args=["reg.n", "reg.plus"]),
        ],
    )
    following = dict(
        kind="derive",
        name="fractions",
        source="pair",
        compute=[
            dict(id="rest", op="share", args=["post.n", "total"]),
            dict(id="scaled", op="product", args=["part", 3]),
        ],
    )
    study = run(monkeypatch, {REG: a, POST: b}, regular, first, playoffs, second, pair, following)
    result = render(study, generation="test")
    (row,) = result["rows"]
    assert row["values"]["half"] == 0.5
    assert not result["complete"]
    counts = [(8 + i, 22 + j) for i in range(disputed + 1) for j in range(disputed + 1)]
    for key, reference in {
        "part": [Fraction(x, x + y) for x, y in counts],
        "rest": [Fraction(y, x + y) for x, y in counts],
        "independent": [Fraction(x, y) for x, y in counts],
        "prior": [Fraction(x, x + 3) for x, _ in counts],
        "scaled": [Fraction(3 * x, x + y) for x, y in counts],
    }.items():
        assert row["values"][key] is None
        assert row["evidence"]["value_ranges"][key] == [
            float(min(reference)),
            float(max(reference)),
        ]


@pytest.mark.parametrize("inspect", [True, False])
def test_club_uses_whole_window_including_interior_and_alternative_appearances(
    monkeypatch, inspect
):
    from nbatools.engine.study.result import render

    def clubs(frame):
        stage = sample(window=dict(mode="rolling", size=3))
        study = run(monkeypatch, frame, stage, inspect=inspect)
        return [r["club"] for r in render(study, generation="controlled")["rows"]]

    fixed = dict(team_abbr="ABC", team_id=10, first_season=SEASON, last_season=SEASON)
    frame = boxes(1, [6, 5, 4, 4, 3])
    assert clubs(frame) == [fixed] * 3
    for k, v in (("team_id", 11), ("team_abbr", "DEF"), ("side_disputed", True)):
        changed = frame.copy()
        if k == "side_disputed":
            changed[k] = False
        changed.loc[1, k] = v
        assert clubs(changed) == [None, None, fixed]
    changed = frame.copy()
    changed.loc[1, ["participation", "team_id", "team_abbr"]] = ["unknown", 11, "DEF"]
    study = run(monkeypatch, changed, sample(window=dict(mode="first", size=3)), inspect=inspect)
    assert render(study, generation="controlled")["rows"][0]["club"] is None


def test_club_follows_the_player_across_rollup_and_formula_not_the_first_child(monkeypatch):
    from nbatools.engine.study.result import render

    rows = boxes(1, [10, 15, 10])
    stages = [
        sample(by=["player", "game"], measures=["total_pts"]),
        dict(
            kind="summary",
            name="players",
            source="base",
            by=["player"],
            metrics=[dict(id="points", op="sum", column="total_pts")],
        ),
        dict(
            kind="derive",
            name="twice",
            source="players",
            compute=[dict(id="doubled", op="product", args=["points", 2])],
        ),
    ]
    for mixed in (False, True):
        if mixed:
            rows.loc[1, ["team_id", "team_abbr"]] = [11, "DEF"]
        study = run(monkeypatch, rows, *stages)
        for stage in ["players", "twice"]:
            result = render(study, generation="controlled", view=stage)
            club = result["rows"][0]["club"]
            assert club is None if mixed else club["team_abbr"] == "ABC"


def test_single_performance_on_both_routes_without_loading_log(monkeypatch):
    from nbatools.engine.models import PlayerGameRequest
    from nbatools.engine.study.result import render_row

    frame = boxes(7, [3, 44, 1])
    stage = sample(measures=["total_pts"], by=["player", "game"])
    study = run(monkeypatch, frame, stage, inspect=False)
    assert study.tables["base"].records is None
    season = PlayerSeason("controlled", date(2024, 6, 30), frame, False)
    r = player_games._evaluate(
        PlayerGameRequest(
            season=SEASON,
            season_type=REG,
            metric="pts",
            calculation="total",
            group_by=("player", "game"),
            rank="desc",
        ),
        season,
        group_slice=slice(0, 3),
    )
    first = r.rows[0]
    assert first.value == 44
    match = first.performance
    assert match["game_id"] == "0000000002"
    assert match["opponent_team_abbr"] == "XYZ" and match["wl"] == "W"
    assert match["game_date"] == "2024-01-02"
    rows = [render_row(study, "base", i) for i in study.tables["base"].order]
    assert next(x for x in rows if x["values"]["total_pts"] == 44)["performance"] == match
    aggregate = run(monkeypatch, frame, sample(by=["player"]), inspect=False)
    assert render_row(aggregate, "base", 0).get("performance") is None


@pytest.mark.parametrize("direction,extreme", [("high", 44), ("low", 1)])
def test_extremum_describes_a_matching_performance_even_off_page(direction, extreme):
    from nbatools.engine.models import PlayerGameRequest

    frame = boxes(19, [44, 1, 44, 1] + [3] * 95)
    frame.loc[frame.pts.eq(extreme), "opponent_team_abbr"] = "DEF"
    frame.loc[frame.pts.eq(extreme), "opponent_team_id"] = 40
    frame.loc[frame.pts.eq(extreme), "wl"] = "L"
    season = PlayerSeason("controlled", date(2024, 6, 30), frame, False)
    q = PlayerGameRequest(
        season=SEASON, season_type=REG, metric="pts", calculation=direction, group_by="player"
    )
    r = player_games._evaluate(q, season)
    hit = r.rows[0].performance
    assert hit["matches"] == 2 and hit["value"] == r.rows[0].value == extreme
    assert hit["wl"] == "L" and hit["opponent_team_abbr"] == "DEF"
    assert hit["player_id"] == 19 and hit["game_id"] == r.rows[0].game_ids[hit["index"]]
    for offset in (0, 50, 90):
        drill = player_games._evaluate(q, season, drill=0, game_slice=slice(offset, offset + 3))
        assert hit == drill.rows[0].performance
    frame.loc[frame.pts.eq(extreme), "side_disputed"] = True
    season = PlayerSeason("controlled", date(2024, 6, 30), frame, False)
    assert player_games._evaluate(q, season).rows[0].performance is None


def test_one_selected_fixture_does_not_need_a_game_dimension(monkeypatch):
    from nbatools.engine.models import PlayerGameRequest
    from nbatools.engine.study.result import render_row

    frame = boxes(7, [3, 44, 1])
    ids = ["0000000002"]

    def marks(selected):
        stage = sample(measures=["total_pts"], by=["player"], game_ids=selected)
        study = run(monkeypatch, frame, stage, inspect=False)
        assert study.tables["base"].records is None
        classic = player_games._evaluate(
            PlayerGameRequest(
                season=SEASON,
                season_type=REG,
                metric="pts",
                calculation="total",
                group_by="player",
                game_ids=selected,
            ),
            PlayerSeason("controlled", date(2024, 6, 30), frame, False),
        ).rows[0]
        linked = render_row(study, "base", 0)
        assert linked["values"]["total_pts"] == classic.value
        return linked.get("performance"), classic.performance

    linked, game = marks(ids)
    assert linked == game and game and game["game_id"] == ids[0]
    assert game["opponent_team_abbr"] == "XYZ" and game["wl"] == "W"
    assert marks(["0000000001", *ids]) == (None, None)
    frame.loc[1, "side_disputed"] = True
    assert marks(ids) == (None, None)


def test_fixture_group_names_single_contributor_but_not_a_shared_average():
    from nbatools.engine.models import PlayerGameRequest

    frame = pd.concat([boxes(8, [33, 19]), boxes(18, [45])], ignore_index=True)
    season = PlayerSeason("controlled", date(2024, 6, 30), frame, False)
    q = PlayerGameRequest(
        season=SEASON,
        season_type=REG,
        player_ids=(8, 18),
        metric="pts",
        calculation="average",
        group_by=("game",),
    )
    groups = player_games._evaluate(q, season).rows
    common, solo = sorted(groups, key=lambda x: x.sample.start_date)
    assert common.value == 39 and common.performance is None
    assert solo.value == 19 and solo.player_id is None
    p = solo.performance
    assert (p["player_id"], p["player_name"]) == (8, "Player 8")
    assert p["game_id"] == "0000000002" and p["opponent_team_abbr"] == "XYZ"
    frame.loc[1, "side_disputed"] = True
    disputed = PlayerSeason("controlled", date(2024, 6, 30), frame, False)
    assert all(not r.performance for r in player_games._evaluate(q, disputed).rows)


@pytest.mark.parametrize("trade", [False, True])
def test_single_subject_group_club_covers_every_page_on_both_contracts(monkeypatch, trade):
    from nbatools.engine.models import PlayerGameRequest
    from nbatools.engine.study.result import render

    frame = boxes(7, [13, 12, 11, 10])
    if trade:
        frame.loc[2, ["team_id", "team_abbr"]] = [11, "DEF"]
    season = PlayerSeason("controlled", date(2024, 6, 30), frame, False)
    params = dict(player_ids=[7], by=["player", "game"])
    study = run(monkeypatch, frame, sample(**params))
    q = PlayerGameRequest(
        season=SEASON,
        season_type=REG,
        player_ids=(7,),
        metric="pts",
        calculation="average",
        group_by=("player", "game"),
    )
    proof = (
        None
        if trade
        else dict(
            team_id=10,
            team_abbr="ABC",
            first_season=SEASON,
            last_season=SEASON,
            subject="player",
            id=7,
        )
    )
    for off in [0, 1, 3]:
        page = render(study, generation="controlled", page_size=1, offset=off)
        assert page.get("group_club") == proof
        other = player_games._evaluate(q, season, group_slice=slice(off, off + 1))
        assert other.group_club == proof
    # The club of one game remains known even when the answer covers a trade.
    assert render(study, generation="controlled", offset=2, page_size=1)["rows"][0]["club"]


@pytest.mark.parametrize("column", ["fg_pct", "fg3_pct", "ft_pct"])
@pytest.mark.parametrize("order", ["asc", "desc"])
def test_shooting_limit_proves_placement_but_not_ties_across_unbounded_attempts(
    monkeypatch, column, order
):
    """More distinct optional games than the joint enumeration budget."""
    from nbatools.engine.models import PlayerGameRequest
    from nbatools.engine.study.result import render

    made, attempts, points = {
        "fg_pct": ("fgm", "fga", 2),
        "fg3_pct": ("fg3m", "fg3a", 3),
        "ft_pct": ("ftm", "fta", 1),
    }[column]

    def shots(makes, tries):
        line = dict(fgm=0, fga=0, fg3m=0, fg3a=0, ftm=0, fta=0)
        if column == "fg3_pct":
            line.update(fgm=makes, fga=tries)
        return line | {made: makes, attempts: tries}

    fixed = 2 if order == "desc" else 0
    other = boxes(
        2,
        [points] * 15,
        **shots(1, list(range(2, 17))),
        participation=["played"] + ["unknown"] * 14,
    )
    # Only literal makes/attempts have this range. Even 2-for-2 would
    # not guarantee first in eFG%, which includes extra three-point credit.
    for stat in [column, "efg_pct"] if column == "fg_pct" and order == "desc" else [column]:
        frame = pd.concat([boxes(1, [points * fixed], **shots(fixed, 2)), other], ignore_index=True)
        stage = sample(by=["player"], measures=[stat], rank=dict(column=stat, order=order))
        result = render(run(monkeypatch, frame, stage), generation="controlled")
        season = PlayerSeason("controlled", date(2024, 6, 30), frame, False)
        q = PlayerGameRequest(
            season=SEASON,
            season_type=REG,
            metric=stat,
            calculation="rate",
            group_by="player",
            rank=order,
        )
        game = player_games._evaluate(q, season)
        assert not result["complete"] and not game.complete
        assert game.rows[0].value == result["rows"][0]["values"][stat] == fixed / 2
        for e in (vars(game.rows[0].evidence), result["rows"][0]["evidence"]):
            assert e["verified_rank"] == 1 and not e["ties_complete"]
            if stat == column:
                assert e["position_complete"] and e["rank_range"] is None
            else:
                assert not e["position_complete"] and tuple(e["rank_range"]) == (1, 2)


@pytest.mark.parametrize("focused", [True, False])
@pytest.mark.parametrize("unresolved", [True, False])
def test_peer_count_precedes_focus_and_cutoff_and_uses_only_proven_partitions(
    monkeypatch, focused, unresolved
):
    from nbatools.engine.study.result import render

    records = [
        boxes(1, [30, 20], wl=["W", "L"]),
        boxes(2, [25]),
        boxes(3, [5, 20], wl=["W", "L"]),
    ]
    if unresolved:
        records.append(boxes(4, [0], participation="unknown"))
    frame = pd.concat(records)
    rank = dict(column="avg_pts", order="desc", within=["outcome"], percentile=True)
    rank.update(dict(focus_id=1) if focused else dict(top=1))
    study = run(monkeypatch, frame, sample(by=["player", "outcome"], rank=rank))
    page = render(study, generation="controlled", page_size=1)
    assert page["has_more"]
    rows = [
        render(study, generation="controlled", page_size=1, offset=i)["rows"][0]
        for i in range(page["group_count"])
    ]
    losses = [row for row in rows if row["keys"]["outcome"] == "L"]
    assert len(losses) == (1 if focused else 2)
    for row in losses:
        assert row["tied"] == 2
        assert row["evidence"]["peer_count"] == 2
        assert row["values"]["percentile"] == pytest.approx(0.5)
    (win,) = [row for row in rows if row["keys"]["outcome"] == "W"]
    if unresolved:
        assert "peer_count" not in win["evidence"]
        assert win["values"]["percentile"] is None
    else:
        assert win["evidence"]["peer_count"] == 3
        assert win["values"]["percentile"] == pytest.approx(5 / 6)


def test_ordered_appearance_scope_is_the_same_before_and_after_opening_a_game_stage(monkeypatch):
    from nbatools.engine.study.result import render

    threshold = {"stat": "pts", "min_value": 20}
    frame = boxes(1, [4, 29, 3, 35, 27, 1])
    for steps, entered, count in [
        ([{"last": 4}, threshold], 4, 2),
        ([{"last": 9}, threshold], 6, 3),
        ([threshold, {"last": 4}], 3, 3),
    ]:
        stage = sample(player_ids=[1], by=["player"], steps=steps)
        result = run(monkeypatch, frame, stage)
        for drill in (None, 0):
            page = render(result, generation="test", drill=drill, page_size=1)
            assert page["rows"][0]["values"]["games"] == count
            assert page["stages"][0]["selection_count"] == entered
    for change in [
        {"player_ids": None},
        {"by": ["player", "game"]},
        {"steps": [{"last": 5}, {"last": 4}]},
    ]:
        result = run(monkeypatch, frame, stage | change)
        assert "selection_count" not in render(result, generation="test")["stages"][0]
    frame.loc[4, "participation"] = "unknown"
    result = run(monkeypatch, frame, stage)
    assert "selection_count" not in render(result, generation="test")["stages"][0]


@pytest.mark.parametrize("first_only", [False, True])
@pytest.mark.parametrize("side", ["team", "opponent"])
def test_franchise_names_follow_selected_appearances_before_paging(monkeypatch, first_only, side):
    from nbatools.engine.models import PlayerGameRequest
    from nbatools.engine.study.result import render

    prefix = "" if side == "team" else "opponent_"
    team = 10 if side == "team" else 20
    frame = boxes(
        7,
        [10, 11, 20, 21],
        season=["2022-23"] * 2 + [SEASON] * 2,
        game_date=pd.to_datetime(["2023-01-01", "2023-01-02", "2024-01-01", "2024-01-02"]),
        **{prefix + "team_abbr": ["OLD", "OLD", "NEW", "NEW"]},
    )
    season = PlayerSeason("controlled", date(2024, 6, 30), frame, False)
    scope = dict(
        season="2022-23",
        end_season=SEASON,
        player_ids=[7],
        steps=[dict(stat="pts", max_value=15)] if first_only else [],
        **{side + "_ids": [team]},
    )
    by = ["player", "game"]
    q = PlayerGameRequest(
        season_type=REG, calculation="average", metric="pts", group_by=tuple(by), **scope
    )
    study = run(monkeypatch, frame, sample(**scope, by=by), inspect=False)
    labels = [dict(team_id=team, team_abbr="OLD", first_season="2022-23", last_season="2022-23")]
    if not first_only:
        labels.append(dict(team_id=team, team_abbr="NEW", first_season=SEASON, last_season=SEASON))
    for off in [0, 1]:
        page = render(study, generation="controlled", page_size=1, offset=off)
        other = player_games._evaluate(q, season, group_slice=slice(off, off + 1))
        assert page["stages"][0].get("sample_clubs") == labels
        assert other.sample_clubs == labels


@pytest.mark.parametrize("inspect", [False, True])
def test_summary_names_exact_extrema_without_paging_children(monkeypatch, inspect):
    from nbatools.engine.study.result import render

    rows = pd.concat(
        [
            boxes(1, [2, 3, 3]),
            boxes(2, [2, 2, 2, 3, 3, 4]),
            boxes(3, [1, 1]),
            boxes(4, [3, 5], team_id=40, team_abbr="XYZ"),
        ]
    )
    stages = [
        sample(by=["team", "player"]),
        dict(
            name="leaders",
            kind="summary",
            source="base",
            by=["team"],
            metrics=[
                dict(id="high", op="max", column="avg_pts"),
                dict(id="low", op="min", column="avg_pts"),
                dict(id="middle", op="mean", column="avg_pts", weight="equal"),
            ],
        ),
    ]
    study = run(monkeypatch, rows, *stages, inspect=inspect)

    def page(off):
        return render(study, generation="controlled", page_size=1, offset=off)["rows"][0]

    a, b = sorted([page(0), page(1)], key=lambda x: x["keys"]["team"])
    proofs = a.get("extrema", {})
    assert set(proofs) == {"high", "low"}
    assert proofs["high"]["value"] == 8 / 3
    assert proofs["high"]["tied"] == 2
    assert {x["labels"]["player"]: x["games"] for x in proofs["high"]["members"]} == {
        "Player 1": 3,
        "Player 2": 6,
    }
    assert proofs["low"]["members"][0]["keys"] == dict(team=10, player=3)
    assert b["extrema"]["high"]["members"][0]["keys"]["player"] == 4
    assert b["extrema"]["low"]["value"] == 4
    source = study.tables["base"]
    source.coverage["complete"] = False
    source.changes["avg_pts"][source.keys.team.to_numpy() == 10] = True
    first, other = sorted([page(0), page(1)], key=lambda x: x["keys"]["team"])
    assert not first.get("extrema")
    assert other["extrema"] == b["extrema"]
    source.coverage["membership_complete"] = False
    assert not page(0).get("extrema") and not page(1).get("extrema")


@pytest.mark.parametrize(
    ("op", "leader", "can_tie"),
    [("max", 12, False), ("max", 6, True), ("min", 1, False), ("min", 2, True)],
)
def test_stable_leader_survives_an_unrelated_appearance_but_not_a_possible_tie(
    monkeypatch, op, leader, can_tie
):
    from nbatools.engine.study.result import render

    # Player 2 averages 4 if the other game does not count, 6 or 2 if it does.
    rows = pd.concat(
        [
            boxes(1, [leader]),
            boxes(2, [4, 8 if op == "max" else 0], participation=["played", "unknown"]),
        ]
    )
    result = render(
        run(
            monkeypatch,
            rows,
            sample(),
            dict(
                name="overall",
                kind="summary",
                source="base",
                by=[],
                metrics=[dict(id="value", op=op, column="avg_pts")],
            ),
        ),
        generation="controlled",
    )
    row = result["rows"][0]
    assert row["values"]["value"] == leader
    if can_tie:
        assert not row.get("extrema")
    else:
        proof = row["extrema"]["value"]
        assert proof["tied"] == 1
        assert proof["members"][0]["labels"] == {"player": "Player 1"}


def test_extremum_tie_is_bounded_and_does_not_turn_the_first_member_into_a_winner(monkeypatch):
    from nbatools.engine.study.result import render

    rows = pd.concat([boxes(i, [5, 0]) for i in range(1, 9)])
    group = dict(
        name="overall",
        kind="summary",
        source="base",
        by=[],
        metrics=[dict(id="value", op="max", column="avg_pts")],
    )
    result = render(run(monkeypatch, rows, sample(), group), generation="controlled")
    value = result["rows"][0]["extrema"]["value"]
    assert value["tied"] == 8
    assert len(value["members"]) == 3
    assert len({m["keys"]["player"] for m in value["members"]}) == 3


@pytest.mark.parametrize("inspect", [False, True])
def test_game_identity_survives_player_sums_but_never_conflicting_appearances(monkeypatch, inspect):
    from nbatools.engine.study.result import render

    rows = pd.concat([boxes(1, [28, 18]), boxes(2, [5, 13])])
    study = run(
        monkeypatch,
        rows,
        sample(by=["player", "team", "game"], measures=["total_pts"]),
        dict(
            name="sums",
            kind="summary",
            source="base",
            by=["team", "game"],
            metrics=[dict(id="score", op="sum", column="total_pts")],
        ),
        dict(
            name="final",
            kind="summary",
            source="sums",
            by=["team", "game"],
            metrics=[dict(id="n", op="count"), dict(id="result", op="sum", column="score")],
            rank=dict(column="result", order="desc"),
        ),
        inspect=inspect,
    )

    def page(offset=0):
        return render(study, generation="controlled", page_size=1, offset=offset)["rows"][0]

    first = page()
    assert first["values"] == {"result": 33, "n": 1}
    assert first["performance"]["game_date"] == "2024-01-01"
    assert first["performance"]["game_id"] == first["keys"]["game"]
    assert first["performance"]["opponent_team_abbr"] == "XYZ"
    assert page(1)["performance"]["game_date"] == "2024-01-02"
    source = study.tables["base"]
    j = source.keys.index[source.keys.game == first["keys"]["game"]][0]
    source.fixtures = source.fixtures.copy().reset_index(drop=True)
    source.fixtures.loc[j, "wl"] = "L"
    assert page()["performance"] is None
    assert page(1)["performance"] is not None
    source.fixtures.loc[j, "wl"] = "W"
    source.clubs = tuple(None if k == j else c for k, c in enumerate(source.clubs))
    assert page()["performance"] is None


def test_opposing_club_is_attached_only_to_the_opposing_key(monkeypatch):
    from nbatools.engine.study.result import render

    study = run(
        monkeypatch,
        boxes(1, [17, 18, 12]),
        sample(subject="team", by=["team", "game", "opponent"], measures=["total_pts"]),
        dict(
            name="mark",
            kind="summary",
            source="base",
            by=["opponent"],
            metrics=[dict(id="n", op="count"), dict(id="best", op="max", column="total_pts")],
        ),
        inspect=False,
    )

    def view():
        return render(study, generation="controlled")["rows"][0]

    first = view()
    assert not first["club"]
    assert first["opponent_club"] == dict(
        team_id=20, team_abbr="XYZ", first_season=SEASON, last_season=SEASON
    )
    member = first["extrema"]["best"]["members"][0]
    assert member["performance"]["opponent_team_id"] == 20
    assert member["performance"]["team_id"] == 10
    assert member["performance"]["game_date"] == "2024-01-02"
    source = study.tables["base"]
    source.fixtures = source.fixtures.copy().reset_index(drop=True)
    source.fixtures.loc[0, "opponent_team_id"] = 999
    assert not view().get("opponent_club")
    source.fixtures.loc[0, "opponent_team_id"] = 20
    source.coverage["membership_complete"] = False
    assert not view().get("opponent_club")
    source.coverage["membership_complete"] = True
    source.fixtures.loc[2, "side_disputed"] = True
    assert not view().get("opponent_club")


@pytest.mark.parametrize("inspect", [False, True])
@pytest.mark.parametrize("fault", ["same", "code", "observed", "disputed", "open_credit"])
def test_team_credit_requires_the_same_club_even_for_a_possible_appearance(
    monkeypatch, inspect, fault
):
    from nbatools.engine.study.result import render

    inputs = pd.concat(
        [boxes(1, [10, 11]), boxes(2, [0, 3], participation=["unknown", "played"])],
        ignore_index=True,
    )
    if fault == "code":
        inputs.loc[2, "team_abbr"] = "DEF"
    if fault == "observed":
        inputs.loc[3, "team_abbr"] = "DEF"
    if fault == "disputed":
        inputs["side_disputed"] = False
        inputs.loc[2, "side_disputed"] = True
    if fault == "open_credit":
        inputs.loc[2, "pts"] = 4
    query = [
        sample(by=["player", "team", "game"], measures=["total_pts"]),
        dict(
            name="games",
            kind="summary",
            source="base",
            by=["team", "game"],
            metrics=[dict(op="sum", column="total_pts", id="points")],
        ),
        dict(
            name="teams",
            kind="summary",
            source="games",
            by=["team"],
            metrics=[dict(op="mean", column="points", id="scoring")],
        ),
    ]
    study = run(monkeypatch, inputs, *query, inspect=inspect)
    result = render(study, generation="controlled")
    assert study.tables["base"].club(3) is None
    assert len(study.tables["base"].order) == 3
    row = result["rows"][0]
    if fault in {"same", "open_credit"}:
        assert row["club"] == dict(
            team_abbr="ABC", team_id=10, first_season=SEASON, last_season=SEASON
        )
        assert result["complete"] == (fault == "same")
    else:
        assert row["club"] is None


def test_single_game_notice_describes_real_game_samples_not_summary_aliases(monkeypatch):
    from nbatools.engine.study.result import render

    summary = dict(
        kind="summary",
        name="players",
        source="base",
        by=[],
        metrics=[dict(id="games", op="count")],
    )
    study = run(monkeypatch, boxes(9, [12, 30, 44]), sample(), summary)
    out = render(study, generation="controlled")
    assert out["rows"][0]["values"]["games"] == 1

    def single(result):
        return any(n and n["code"] == "one_game" for n in result["note_info"])

    assert not single(out)
    assert not single(render(study, generation="controlled", view="base"))
    players = pd.concat([boxes(9, [12, 30]), boxes(10, [14])])
    games = run(monkeypatch, players, sample(), summary)
    assert single(render(games, generation="controlled", view="base", page_size=1))
    assert not single(render(games, generation="controlled"))


def test_unranked_possible_entrants_are_distinct_from_excluded_player_games(monkeypatch):
    from nbatools.engine.study.result import render

    frame = pd.concat(
        [
            boxes(1, [30, 28]),
            boxes(2, [11, 18]),
            boxes(3, [32, 0], minutes=[31, None]),
            boxes(4, [26, 0], minutes=[18, None]),
            boxes(5, [24, 21], minutes=[15, None]),
        ]
    )
    stage = sample(
        measures=["total_pts", "total_minutes"],
        compute=[
            dict(id="speed", op="per_minute", args=["total_pts", "total_minutes"]),
            dict(id="scaled", op="product", args=["speed", 48]),
        ],
        rank=dict(column="scaled", order="desc", top=2),
    )
    study = run(monkeypatch, frame, stage)
    for kwargs in [{}, {"offset": 1, "page_size": 1}, {"drill": 0}, {"order_by": "-games"}]:
        r = render(study, generation="held", **kwargs)
        assert not r["complete"]
        assert not r["stages"][0]["excluded"]["unresolved"]
        assert r["additional_possible_groups"] == 3
        assert r["entrants_without_value"] == 3
        assert r["entrants_missing_minutes"] == 3
    ranked = run(
        monkeypatch, frame, stage | dict(rank=dict(column="total_pts", order="desc", top=2))
    )
    other = render(ranked, generation="held")
    assert not other.get("entrants_without_value")
    assert "entrants_missing_minutes" not in other


def test_selected_game_directory_precedes_filters_and_is_independent_of_pagination(monkeypatch):
    from contextlib import nullcontext

    from nbatools.engine.models import PlayerGameRequest

    monkeypatch.setattr(player_games, "data_generation_context", nullcontext)
    monkeypatch.setattr(player_games, "prefetch_seasons", lambda *_: None)
    frame = boxes(9, [4, 25, 9, 3])
    selected = ("0000000003", "0000000002")
    monkeypatch.setattr(
        player_games,
        "load_player_season",
        lambda *_: PlayerSeason("controlled", date(2024, 6, 30), frame, False),
    )
    filters = dict(game_ids=selected, steps=[dict(stat="pts", min_value=20)])
    q = PlayerGameRequest(
        season=SEASON, season_type=REG, metric="pts", calculation="average", **filters
    )
    stage = sample(by=["player"], **filters)
    study = StudyRequest(version="2", stages=[stage])
    expected = [
        dict(id=f"{i:010}", season=SEASON, date=f"2024-01-0{i}", clubs=["ABC", "XYZ"])
        for i in [2, 3]
    ]
    result = player_games.execute(q, group_slice=slice(0, 1))
    assert result.rows[0].game_ids == (selected[1],)
    assert result.identities["games"] == expected
    assert evaluate(study, inspect=False).identities["games"] == expected
    assert evaluate(study, inspect=True).identities["games"] == expected
    assert not player_games.execute(q.model_copy(update={"game_ids": None})).identities.get("games")


def test_selected_fixture_support_does_not_depend_on_the_first_box():
    from nbatools.engine.summary import selected_fixtures

    rows = boxes(9, [4, 25])
    opposite = rows.assign(
        team_id=20, team_abbr="XYZ", opponent_team_id=10, opponent_team_abbr="ABC", wl="L"
    )
    games = list(rows.game_id)
    one = selected_fixtures(rows, games)
    assert len(one) == 2
    assert selected_fixtures(pd.concat([opposite, rows]), games) == one
    for field, wrong in [
        ("wl", "W"),
        ("opponent_team_abbr", "QRS"),
        ("team_id", 4),
        ("side_disputed", True),
        ("game_date", pd.Timestamp("2024-01-07")),
    ]:
        combined = pd.concat([opposite, rows], ignore_index=True)
        combined.loc[0, field] = wrong
        assert selected_fixtures(combined, games) == one[1:]
