"""Hand calculations with no dependency on the website, a season file or a database."""

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from pydantic import ValidationError

from nbatools.data.player_games import CoverageGap, PlayerSeason
from nbatools.engine import AnalysisRequest, PlayerGameRequest
from nbatools.engine.models import MissingGroup
from nbatools.engine.page import Page, resolved_request
from nbatools.engine.player_games import _evaluate
from nbatools.statistics.stat_lines import MEASURES

SCOPE = dict(season="2024-25", season_type="Regular Season")
FLOOR = dict(stat="games", by=["player"], minimum=2)
LINE = ["avg_pts", "avg_reb", "avg_ast", "fg_pct", "total_fga", "total_pts", "games"]
RULES = [
    dict(venue="away"),
    dict(wl="L"),
    dict(op="or", conditions=[dict(stat="reb", min_value=8), dict(stat="ast", min_value=10)]),
]
TESTS = [dict(column=col, op="ge", value=n) for col, n in zip(LINE, [25, 7, 7])]


def query(columns=LINE, *, minimums=(), having=(), rank_by=None, within=(), top=None, **changes):
    return AnalysisRequest(
        **SCOPE,
        **changes,
        analysis=dict(
            version="1",
            measures=columns,
            minimums=minimums,
            having=having,
            rank_by=rank_by,
            within=within,
            top=top,
        ),
    )


def fixture(points, **changes):
    n = len(points)
    return pd.DataFrame(
        dict(
            game_id=[f"{i:010d}" for i in range(1, n + 1)],
            game_date=pd.Timestamp("2025-01-01"),
            season="2024-25",
            participation="played",
            minutes=30,
            player_id=1,
            player_name="A",
            team_id=10,
            team_abbr="ABC",
            team_name="Alpha",
            opponent_team_id=20,
            opponent_team_abbr="XYZ",
            venue="away",
            wl="L",
            pts=points,
            reb=3,
            ast=5,
            fgm=2,
            fga=6,
            fg3a=2,
            fg3m=1,
            fta=0,
            ftm=0,
        )
        | changes
    )


def run(request, rows, **kwargs):
    season = PlayerSeason("fixture", date(2025, 1, 1), rows.sample(frac=1, random_state=123))
    return _evaluate(request, season, **kwargs)


def test_open_line_is_not_a_filter_on_individual_games():
    rows = fixture(
        [31, 19, 70],
        reb=[10, 4, 24],
        ast=[4, 10, 12],
        fgm=[11, 6, 25],
        fga=[20, 10, 30],
        wl=["L", "L", "W"],
        venue=["away", "away", "home"],
    )
    request = query(steps=RULES, minimums=[FLOOR], having=TESTS)
    answer = run(request, rows)
    assert answer.complete and answer.qualified == answer.matched
    (row,) = answer.rows
    assert row.values == dict(zip(LINE, [25, 7, 7, 17 / 30, 30, 50, 2]))
    assert row.game_ids == ("0000000002", "0000000001")
    assert row.sample.totals["fgm"] == 17 and row.sample.totals["fga"] == 30
    assert answer == run(request, rows.iloc[:2])
    drill = run(request, rows, drill=0, game_slice=slice(1, 2)).rows[0]
    assert drill.values == row.values and drill.answer_value == 25 and drill.sample == row.sample
    assert [g.game_id for g in drill.value] == ["0000000001"]
    assert drill.value[0].stats["fga"] == 20
    each = run(query(steps=[*RULES, dict(stat="pts", min_value=25)], minimums=[FLOOR]), rows)
    assert each.complete and not each.rows and each.matched.performances == 1
    rows.loc[0, "ast"] = 10
    both = run(request, rows).rows[0]
    assert both.game_ids == row.game_ids and both.values["avg_ast"] == 10


@pytest.mark.parametrize("first,qualified", [(12, []), (20, [(10, 20)])])
def test_team_minimum_is_per_player_not_career_or_whole_team(first, qualified):
    teams = [10] * first + [11] * (22 - first)
    a = fixture([3] * 22, team_id=teams)
    b = fixture([6] * 22, team_id=teams, player_id=2, player_name="B")
    rows = pd.concat([a, b], ignore_index=True)
    by = ["player", "team"]
    request = query(group_by=by, minimums=[dict(stat="games", by=by, minimum=20)])
    result = run(request, rows)
    assert [(r.team_id, r.sample.games) for r in result.rows] == qualified * 2
    assert (
        result.matched.performances == 44 and result.qualified.performances == len(qualified) * 40
    )
    legacy = PlayerGameRequest(
        **SCOPE, metric="pts", calculation="average", minimum=20, group_by=by
    )
    assert run(legacy, rows).group_count == 4


def test_season_qualification_before_split_and_independent_attempt_bases():
    rows = fixture([10] * 50, venue=["away"] * 22 + ["home"] * 28, fg3a=[1] * 22 + [2] * 28)
    floor = dict(stat="games", by=["player", "season"], minimum=50)
    groups = ["player", "season", "venue"]
    result = run(query(group_by=groups, minimums=[floor]), rows)
    assert [(r.venue, r.sample.games) for r in result.rows] == [("away", 22), ("home", 28)]
    result = run(
        query(
            group_by=groups,
            minimums=[
                floor,
                dict(stat="fg3a", minimum=25, by=groups),
                dict(stat="fga", minimum=300, by=floor["by"]),
            ],
        ),
        rows,
    )
    assert [(r.venue, r.sample.games) for r in result.rows] == [("home", 28)]
    assert result.qualified.performances == 28
    old = rows.copy()
    old["season"] = "2023-24"
    old.game_id = old.game_id.str.replace("^0", "1", regex=True)
    assert not run(
        query(group_by=groups, minimums=[floor]),
        pd.concat([old[:25], rows[:25]], ignore_index=True),
    ).rows


def test_group_ranks_top_ties_and_limits_have_distinct_membership():
    rows = fixture(
        [20, 20, 19, 15, 19, 20], player_id=[2, 1, 3, 4, 5, 6], team_id=[10] * 3 + [11] * 3
    )

    def board(**opts):
        return query(
            group_by=["player", "team"], rank="desc", rank_by="total_pts", within=["team"], **opts
        )

    result = run(board(), rows)
    assert [(r.player_id, r.rank, r.tied) for r in result.rows] == [
        (1, 1, 2),
        (2, 1, 2),
        (3, 3, 1),
        (6, 1, 1),
        (5, 2, 1),
        (4, 3, 1),
    ]
    top = run(board(top=1), rows)
    assert [r.player_id for r in top.rows] == [1, 2, 6]
    assert top.extra_ties == 1 and top.group_count == 3 and top.qualified_group_count == 6
    page = run(board(top=1, limit=2), rows, group_slice=slice(1, 2))
    assert page.rows == top.rows[1:2] and page.qualified == top.qualified == result.qualified
    with pytest.raises(MissingGroup):
        run(board(top=1, limit=2), rows, drill=2)


def test_optional_input_does_not_remove_scores_and_required_unknown_withholds_rank():
    rows = fixture([11, 14, 2], player_id=[1, 1, 2], tov=[None, 1, 4])
    columns = ["avg_pts", "total_tov"]
    answer = run(query(columns, rank="desc", rank_by="avg_pts"), rows)
    first = answer.rows[0]
    assert answer.complete and first.rank == 1 and first.sample.games == 2
    assert first.values == dict(avg_pts=12.5, total_tov=None) and first.missing == ("total_tov",)
    assert any("turnovers" in n.lower() for n in answer.notes)
    for order, tests in [
        ("total_tov", []),
        ("avg_pts", [dict(column="total_tov", op="ge", value=1)]),
    ]:
        partial = run(query(columns, rank="desc", rank_by=order, top=1, having=tests), rows)
        assert not partial.complete and all(r.rank is None for r in partial.rows)
    with pytest.raises(CoverageGap):
        run(query(minimums=[dict(stat="fga", minimum=1, by=["player"])]), rows.assign(fga=None))


@pytest.mark.parametrize("column,scale", [("total_minutes", 1), ("avg_minutes", 2)])
def test_minute_eligibility_uses_clock_bounds_without_inventing_a_time(column, scale):
    rows = fixture(
        [8, 12, 7, 9],
        player_id=[1, 1, 2, 2],
        minutes=[31, 0, 32, 0],
        minutes_resolution=1,
        exact_minutes=[31, None, 32, 0],
    )

    def board(op, amount):
        test = dict(column=column, op=op, value=amount / scale)
        return run(query(["avg_pts", column], rank="desc", rank_by="avg_pts", having=[test]), rows)

    settled = board("ge", 31)
    first, second = settled.rows
    assert settled.complete and first.value == 10 and second.value == 8
    assert first.values[column] is None and column in first.missing
    assert second.values[column] == 32 / scale and not second.missing
    assert board("lt", 31).complete and not board("lt", 31).rows
    assert board("gt", 32).complete and not board("gt", 32).rows
    for op in ("gt", "ge", "eq", "ne", "lt", "le"):
        uncertain = board(op, 31.5)
        assert not uncertain.complete and not uncertain.membership_complete
        assert all(row.player_id != 1 for row in uncertain.rows)
    assert not board("gt", 31).complete
    assert not board("ge", 32).complete
    assert board("le", 32).complete


def test_undefined_inverse_and_unrounded_rate_boundary():
    rows = fixture([1, 2, 3, 4], player_id=[1, 2, 3, 4], fgm=[0, 1, 1, 2], fga=[0, 22, 21, 42])
    for op, want in [("ge", [3, 4]), ("lt", [2]), ("ne", [3, 4, 2])]:
        answer = run(
            query(
                ["fg_pct"],
                rank="desc",
                rank_by="fg_pct",
                having=[dict(column="fg_pct", op=op, value=0.046)],
            ),
            rows,
        )
        assert answer.complete and [r.player_id for r in answer.rows] == want
        if len(want) > 1:
            assert answer.rows[0].tied == 2
    assert run(query(["fg_pct"]), rows).rows[0].values["fg_pct"] is None


def test_catalog_matches_builder_and_all_columns_can_rank():
    catalog = json.loads(Path("frontend/src/api/statLines.json").read_text())
    assert catalog.keys() == MEASURES.keys()
    rows = fixture([1, 2], blk=1, stl=0, pf=4, oreb=1, dreb=2, plus_minus=-1, tov=2)
    for key, spec in MEASURES.items():
        assert json.loads(json.dumps({k: getattr(spec, k) for k in catalog[key]})) == catalog[key]
        request = query([key], rank="asc", rank_by=key)
        assert Page.model_validate(dict(request=resolved_request(request))).request == request
        row = run(request, rows).rows[0]
        assert row.value == row.values[key]


@pytest.mark.parametrize(
    "invalid",
    [
        dict(measures=[]),
        dict(measures=["avg_pts"] * 2),
        dict(measures=["select *"]),
        dict(rank_by="avg_ast"),
        dict(minimums=[FLOOR, FLOOR]),
        dict(minimums=[FLOOR | {"minimum": False}]),
        dict(minimums=[FLOOR | {"by": ["player", "player"]}]),
        dict(minimums=[FLOOR | {"by": ["player", "lineup"]}]),
        dict(minimums=[FLOOR | {"by": ["player", "round"]}]),
        dict(version="2"),
        dict(within=["team"]),
        dict(top=2),
        dict(minimums=[dict(stat="games", by=["team"], minimum=2)]),
        dict(minimums=[dict(stat="attempts", by=["player"], minimum=2)]),
        dict(having=[dict(column="avg_reb", op="ge", value=1)]),
        dict(having=[dict(column="avg_pts", op="ge", value=float("nan"))]),
        dict(measures=["ft_pct"], having=[dict(column="ft_pct", op="ge", value=50)]),
        dict(measures=["ts_pct"], having=[dict(column="ts_pct", op="gt", value=60)]),
        dict(having=[dict(column="avg_pts", op="eval", value=1)]),
        dict(path="/tmp/dataset"),
        dict(measures=list(MEASURES)[:21]),
    ],
)
def test_only_resolved_known_columns_keys_and_operations(invalid):
    with pytest.raises(ValidationError):
        Page.model_validate(
            dict(request=SCOPE | dict(analysis=dict(version="1", measures=["avg_pts"]) | invalid))
        )


@pytest.mark.parametrize("last,complete", [(9, True), (10, False), (11, False)])
def test_disputed_zero_can_change_rank_including_a_possible_cutoff_tie(last, complete):
    rows = fixture(
        [10, 10, last, 0], player_id=[1, 1, 2, 2], participation=["played"] * 3 + ["unknown"]
    )
    result = run(query(["avg_pts"], rank="desc", rank_by="avg_pts", top=1), rows)
    assert result.complete == complete
    if complete:
        assert [(r.player_id, r.rank) for r in result.rows] == [(1, 1)]
    else:
        assert all(r.rank is None for r in result.rows)
    assert result.excluded == 1


def test_missing_peer_or_unknown_window_cannot_promote_a_rank():
    rows = fixture(
        [7, 8, 9, 0],
        player_id=[1, 1, 2, 2],
        team_id=[10, 10, 20, 20],
        participation=["played"] * 3 + ["unknown"],
    )
    request = query(
        ["avg_pts"],
        group_by=["player", "team"],
        rank="desc",
        rank_by="avg_pts",
        top=1,
        within=["team"],
    )
    assert not run(request, rows).complete
    request = query(
        ["total_pts", "games"], rank="desc", rank_by="total_pts", top=1, steps=[{"last": 1}]
    )
    assert not run(request, rows).complete


def test_single_metric_legacy_parity_except_the_explicit_new_top_operation():
    rows = fixture([15, 11, 28, 0], player_id=[1, 1, 2, 2], fgm=[3, 4, 2, 0], fga=[6, 9, 5, 0])
    for key in ["avg_pts", "total_reb", "fg_pct", "fg3_pct", "games"]:
        spec = MEASURES[key]
        options = dict(rank="desc", steps=[dict(last=2)])
        old = run(
            PlayerGameRequest(
                **SCOPE, metric=spec.metric, calculation=spec.calculation, minimum=2, **options
            ),
            rows,
        )
        new = run(query([key], **options, rank_by=key, minimums=[FLOOR]), rows)
        assert new.matched == old.matched and new.qualified == old.qualified
        assert [(r.game_ids, r.values[key], r.rank, r.tied) for r in new.rows] == [
            (r.game_ids, r.value, r.rank, r.tied) for r in old.rows
        ]


def test_an_unconfirmed_blank_game_leaves_only_known_additive_answers_intact():
    rows = fixture(
        [24, 0, 26],
        reb=[5, 0, 4],
        participation=["played", "unknown", "played"],
    )
    totals = ["total_pts", "total_reb"]
    certain = run(query(totals, rank_by="total_pts", rank="desc"), rows)
    assert certain.complete and certain.excluded == 1
    assert certain.rows[0].values == {"total_pts": 50, "total_reb": 9}
    assert not certain.stages[0].complete and certain.stages[-1].complete
    assert not run(query([*totals, "games"]), rows).complete
    assert not run(query([*totals, "avg_pts"]), rows).complete
    assert not run(query(totals, minimums=[FLOOR | {"minimum": 3}]), rows).complete
    assert not run(query(totals), rows.assign(player_id=[1, 2, 1])).complete
    assert not run(query(totals), rows.assign(reb=[5, 1, 4])).complete


def test_missing_optional_shooting_input_does_not_break_primary_column_inspection():
    rows = fixture([12, 9]).drop(columns="fg3m")
    request = query(["fg3_pct", "avg_pts"], rank="desc", rank_by="avg_pts")
    answer = run(request, rows, drill=0)
    assert answer.complete and answer.rows[0].missing == ("fg3_pct",)
    assert answer.rows[0].values == dict(fg3_pct=None, avg_pts=10.5)
    assert answer.rows[0].rate_inputs["fg3_pct"] == (None, None)
    assert [g.pts for g in answer.rows[0].value] == [9, 12]


def test_undefined_missing_and_no_matches_have_distinct_qualification_evidence():
    request = query(
        ["avg_pts", "ft_pct"],
        having=[dict(column="ft_pct", op="ne", value=0)],
        rank_by="avg_pts",
        rank="desc",
    )
    rows = fixture([10, 20])
    undefined = run(request, rows)
    assert not undefined.rows and undefined.complete
    assert any("FT% is undefined" in n for n in undefined.notes)
    missing = run(request, rows.assign(fta=None))
    assert not missing.rows and not missing.complete
    assert any("Missing inputs for FT%" in n for n in missing.notes)
    no_matches = run(request, rows.assign(fta=3))
    assert not no_matches.rows and no_matches.complete and not no_matches.notes
    ranked = run(
        query(["avg_pts", "ft_pct"], rank_by="ft_pct", rank="desc", top=3),
        rows.assign(fta=None),
    )
    assert not ranked.complete and ranked.stages[-2].complete and not ranked.stages[-1].complete


@pytest.mark.parametrize("stat", ["efg_pct", "ts_pct"])
def test_true_and_effective_shooting_can_exceed_one(stat):
    result = run(
        query([stat], having=[dict(column=stat, op="ge", value=1.25)]),
        fixture([3], fgm=1, fga=1, fg3m=1, fg3a=1),
    )
    assert result.rows[0].values[stat] == 1.5


def test_unranked_lines_keep_explicit_subject_order_after_filtering():
    rows = fixture([10, 20, 30], player_id=[1, 2, 3])
    request = query(
        ["avg_pts", "avg_ast"],
        player_ids=[3, 1, 2],
        having=[dict(column="avg_pts", op="ne", value=20)],
    )
    assert [r.player_id for r in run(request, rows).rows] == [3, 1]


def test_minimums_can_qualify_dimensions_absent_from_the_output():
    rows = fixture(
        [10, 21, 13, 16, 99, 22],
        game_date=pd.to_datetime(
            ["2024-11-01", "2024-11-05", "2024-12-01", "2024-12-03", "2024-12-08", "2025-01-01"]
        ),
        venue=["home", "away", "home", "away", "away", "home"],
        opponent_team_id=[20, 21, 20, 21, 22, 20],
        fta=[3, 4, 1, 5, 9, 2],
    )
    # The third meeting against 20 qualifies the first two even though that
    # month misses the FTA minimum. Neither key is part of an output row.
    q = query(
        ["games", "total_pts"],
        group_by=["player", "venue"],
        minimums=[
            dict(stat="games", minimum=3, by=["player", "opponent"]),
            dict(stat="fta", minimum=7, by=["player", "month"]),
        ],
    )
    result = run(q, rows)
    assert result.complete and result.matched.performances == 6
    assert result.qualified.performances == 2
    (row,) = result.rows
    assert row.values == dict(games=2, total_pts=23)
    assert row.group == {"player": 1, "venue": "home"}
    assert row.game_ids == ("0000000003", "0000000001")
    revised = q.model_dump()
    revised["group_by"] = "player"
    revised["analysis"]["minimums"] = revised["analysis"]["minimums"][::-1]
    assert run(AnalysisRequest.model_validate(revised), rows).rows[0].values == row.values


@pytest.mark.parametrize("dimension", ["venue", "month", "decade"])
def test_uncertain_appearances_share_the_same_derived_group_keys(dimension):
    rows = fixture([24, 0, 26], participation=["played", "unknown", "played"])
    keys = ["player", dimension]
    for minimums in ([], [dict(stat="games", by=keys, minimum=2)]):
        request = query(
            ["total_pts"], group_by=keys, minimums=minimums, rank="desc", rank_by="total_pts"
        )
        result = run(request, rows)
        assert result.complete and not result.stages[0].complete
        assert [(r.rank, r.values["total_pts"]) for r in result.rows] == [(1, 50)]
        assert result.rows[0].sample.games == 2
    # Even a zero can introduce another row if it belongs to a different group.
    rows.loc[1, ["venue", "game_date", "season"]] = ["home", pd.Timestamp("2019-11-01"), "2019-20"]
    assert not run(query(["total_pts"], group_by=keys), rows).complete


def test_shooting_and_signed_totals_use_all_possible_inputs_before_cutoffs():
    # 9/15, 4/8, 2/5. A blank cannot change any shooting rate or signed total.
    rows = fixture(
        [20, 8, 4, 0],
        player_id=[30, 10, 20, 30],
        participation=["played"] * 3 + ["unknown"],
        fgm=[9, 4, 2, 0],
        fga=[15, 8, 5, 0],
        fg3m=[2, 0, 0, 0],
        fg3a=[5, 3, 1, 0],
        plus_minus=[-7, 6, 0, 0],
    )
    keys = ["fg_pct", "efg_pct", "fg3_pct", "ts_pct", "total_plus_minus"]
    for direction, column, want in [
        ("desc", "fg_pct", [30, 10]),
        ("asc", "fg_pct", [20, 10]),
        ("asc", "total_plus_minus", [30, 20]),
        ("desc", "ts_pct", [30, 10]),
    ]:
        q = query(
            keys,
            rank=direction,
            rank_by=column,
            top=2,
            minimums=[dict(stat="fga", by=["player"], minimum=5)],
            having=[
                dict(column="fg_pct", op="le", value=0.60),
                dict(column="total_plus_minus", op="lt", value=7),
            ],
        )
        exact = run(q, rows)
        assert exact.complete
        assert [(x.player_id, x.rank) for x in exact.rows] == list(zip(want, [1, 2]))
        assert exact.qualified_group_count == 3


def test_provisional_top_preview_preserves_certified_rows_and_possible_entrants():
    # Another game changes third place from 5/10 to 9/14. First place is safe.
    rows = fixture(
        [10, 16, 12, 8],
        player_id=[1, 3, 2, 1],
        fgm=[5, 8, 6, 4],
        fga=[10, 10, 10, 4],
        participation=["played"] * 3 + ["unknown"],
    )
    q = query(["fg_pct"], rank="desc", rank_by="fg_pct", top=2)
    result = run(q, rows)
    assert not result.complete and result.group_count == 2
    assert not result.membership_complete and not result.rank_complete
    assert result.additional_possible_groups == 1
    assert [(r.player_id, r.rank) for r in result.rows] == [(3, 1), (2, None)]
    first, second = result.rows
    assert first.evidence.membership_complete and first.evidence.position_complete
    assert not second.evidence.membership_complete and second.evidence.verified_rank == 2
    assert any("top 2" in note.lower() and "verified" in note.lower() for note in result.notes)
    assert run(q, rows, group_slice=slice(1, 2)).rows == (second,)
    assert run(q, rows, drill=1).rows[0].evidence == second.evidence
    with pytest.raises(MissingGroup):
        run(q, rows, drill=2)


def test_known_ranks_and_membership_survive_a_changing_statistic():
    rows = fixture([4, 25, 0], player_id=[1, 2, 2], participation=["played", "played", "unknown"])
    q = query(["avg_pts", "total_pts"], rank_by="avg_pts", rank="desc", top=1)
    result = run(q, rows)
    assert not result.complete and result.membership_complete and result.rank_complete
    assert result.stages[-1].complete and not result.stages[2].complete
    assert result.stages[-2].complete
    (leader,) = result.rows
    assert leader.rank == 1 and leader.evidence.uncertain_measures == ("avg_pts",)
    assert not leader.evidence.sample_complete and leader.evidence.eligibility_complete
    assert leader.values["total_pts"] == 25


def test_rank_cutoff_tie_and_qualification_are_independent():
    # A zero-point appearance can bring the second player to the minimum and a tie.
    rows = fixture(
        [10, 10, 20, 0], player_id=[7, 7, 3, 3], participation=["played"] * 3 + ["unknown"]
    )

    def check(total):
        return run(
            query(["total_pts"], minimums=[FLOOR], rank_by="total_pts", rank="desc", top=1),
            rows.assign(pts=[10, 10, total, 0]),
        )

    safe = check(19)
    assert safe.complete and safe.rows[0].rank == 1
    assert not safe.stages[-2].complete and safe.stages[-1].complete
    tied = check(20)
    assert (
        not tied.complete and not tied.membership_complete and tied.additional_possible_groups == 1
    )
    leader = tied.rows[0]
    assert leader.evidence.membership_complete and leader.evidence.position_complete
    assert not leader.evidence.ties_complete and leader.rank is None and leader.tied is None
    assert not check(21).rows[0].evidence.position_complete


def test_legacy_rank_numbers_remain_compatible_but_have_the_same_certainty_as_stat_lines():
    rows = fixture(
        [8, 9, 6, 6],
        player_id=[3, 1, 2, 2],
        fgm=[4, 9, 3, 3],
        fga=[8, 10, 7, 3],
        participation=["played"] * 3 + ["unknown"],
    )
    legacy = PlayerGameRequest(
        **SCOPE, metric="fg_pct", calculation="rate", rank="desc", min_attempts=5, limit=2
    )
    line = query(
        ["fg_pct"],
        rank="desc",
        rank_by="fg_pct",
        limit=2,
        minimums=[dict(stat="fga", by=["player"], minimum=5)],
    )
    old = run(legacy, rows)
    new = run(line, rows)
    assert not old.complete and not new.complete
    assert old.group_count == new.group_count == 3
    assert [(x.rank, x.player_id) for x in old.rows] == [(1, 1), (2, 3)]
    assert [(x.rank, x.player_id) for x in new.rows] == [(1, 1), (None, 3)]
    assert [x.evidence for x in old.rows] == [x.evidence for x in new.rows]
    assert old.rows[1].evidence.rank_range == (2, 3)
    assert old.rows[1].evidence.membership_complete  # display limit only
    assert any("provisional" in n.lower() for n in old.notes)
    assert run(legacy, rows, drill=1).rows[0].game_ids == old.rows[1].game_ids
    rows.loc[3, ["fgm", "fga"]] = [0, 0]
    assert run(legacy, rows).complete and run(line, rows).complete


@pytest.mark.parametrize("stat", ["fg_pct", "fg3_pct", "ft_pct", "efg_pct", "ts_pct"])
def test_zero_denominator_and_possible_first_attempt(stat):
    # Before the unresolved game, group 1 is undefined and cannot qualify even
    # under !=. The attempted shot makes it defined in one resolution only.
    rows = fixture(
        [0, 2, 3],
        player_id=[1, 2, 1],
        participation=["played", "played", "unknown"],
        fgm=[0, 1, 1],
        fga=[0, 3, 1],
        fg3m=[0, 1, 1],
        fg3a=[0, 3, 1],
        ftm=[0, 1, 1],
        fta=[0, 3, 1],
    )
    q = query(
        [stat], rank="desc", rank_by=stat, top=1, having=[dict(column=stat, op="ne", value=0)]
    )
    partial = run(q, rows)
    assert not partial.membership_complete and partial.rows[0].player_id == 2
    assert partial.additional_possible_groups == 1
    for status in ["did_not_play", "played"]:
        confirmed = rows.copy()
        confirmed.loc[2, "participation"] = status
        outcome = run(q, confirmed)
        assert outcome.complete and outcome.rows[0].player_id == (1 if status == "played" else 2)
    rows.loc[2, ["fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "pts"]] = 0
    answer = run(q, rows)
    assert answer.complete and answer.rows[0].player_id == 2


def test_cutoffs_filter_the_same_resolution_under_jointly_changing_rates():
    rows = fixture(
        [10, 9, 5],
        player_id=[1, 2, 2],
        fgm=[2, 1, 2],
        fga=[4, 4, 2],
        plus_minus=[4, 6, -7],
        participation=["played", "played", "unknown"],
    )
    # Without the disputed game, #2 shoots too poorly. With it, +/- is too low.
    q = query(
        ["fg_pct", "total_plus_minus", "avg_pts"],
        rank="asc",
        rank_by="avg_pts",
        top=1,
        having=[
            dict(column="fg_pct", op="ge", value=0.5),
            dict(column="total_plus_minus", op="gt", value=0),
        ],
    )
    answer = run(q, rows)
    assert answer.complete and answer.rows[0].player_id == 1
    rows.loc[2, "plus_minus"] = -5
    assert not run(q, rows).membership_complete


def test_minimum_can_release_other_games_and_affect_only_their_competition():
    rows = fixture(
        [11, 6, 20, 0],
        player_id=[1, 1, 2, 2],
        player_name=["One", "One", "Two", "Two"],
        venue=["home", "away", "home", "away"],
        participation=["played"] * 3 + ["unknown"],
    )
    q = query(
        ["total_pts"],
        rank="desc",
        rank_by="total_pts",
        top=1,
        group_by=["player", "venue"],
        within=["venue"],
        minimums=[FLOOR],
    )
    mixed = run(q, rows)
    assert not mixed.complete and mixed.additional_possible_groups == 1
    assert mixed.possible_entrants == ("Two · home",)
    assert [(r.venue, r.rank) for r in mixed.rows] == [("away", 1), ("home", None)]
    assert mixed.rows[0].evidence.membership_complete
    assert not mixed.rows[1].evidence.membership_complete
    # The optional away game is excluded by the second rule but must still
    # contribute to the player's overall game minimum.
    rows["fta"] = [3, 3, 3, 0]
    both = query(
        ["total_pts"],
        rank="desc",
        rank_by="total_pts",
        top=1,
        minimums=[FLOOR, dict(stat="fta", by=["player", "venue"], minimum=2)],
    )
    assert not run(both, rows).membership_complete


def test_second_floor_changing_several_groups_cannot_invent_a_possible_rank():
    # One away appearance meets the team minimum and releases two other
    # groups together. #1 scores more than #2 in both actual resolutions.
    rows = fixture(
        [11, 10, 0, 10, 9, 0],
        player_id=1,
        team_id=[10, 10, 10, 11, 11, 11],
        venue=["home", "away", "home", "home", "away", "away"],
        participation=["played"] * 5 + ["unknown"],
    )
    q = query(
        ["total_pts"],
        group_by=["player", "venue"],
        rank="desc",
        rank_by="total_pts",
        within=["player"],
        minimums=[dict(stat="games", by=["player", "team"], minimum=3)],
    )
    answer = run(q, rows)
    assert not answer.complete and answer.rank_complete and answer.membership_complete
    assert [(r.venue, r.rank) for r in answer.rows] == [("home", 1), ("away", 2)]
    assert answer.rows[0].evidence.value_ranges == {"total_pts": (11, 21)}
    assert answer.rows[1].evidence.value_ranges == {"total_pts": (10, 19)}


def test_proof_uses_interior_subsets_not_only_all_and_none():
    # Both endpoints give an average of zero. Only admitting the minus-ten
    # game moves #2 below #1 in ascending order.
    rows = fixture(
        [3] * 4,
        player_id=[1, 2, 2, 2],
        plus_minus=[-3, 0, -10, 10],
        participation=["played", "played", "unknown", "unknown"],
    )
    q = query(["avg_plus_minus"], rank="asc", rank_by="avg_plus_minus", top=1)
    partial = run(q, rows)
    assert not partial.membership_complete and partial.rows[0].evidence.rank_range == (1, 2)
    for subset, expected in [([0, 1], 1), ([0, 1, 2], 2), ([0, 1, 3], 1), ([0, 1, 2, 3], 1)]:
        confirmed = run(q, rows.iloc[subset].assign(participation="played"))
        assert confirmed.complete and confirmed.rows[0].player_id == expected


@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_all_supported_columns_can_prove_an_unaffected_cutoff(direction):
    # Give a third group a possible low-volume line. It cannot reach a two-
    # appearance floor, regardless of the score, direction or measure.
    rows = fixture(
        [7, 6, 4, 8, 55],
        player_id=[3, 3, 1, 1, 2],
        participation=["played"] * 4 + ["unknown"],
        wl=["W", "W", "L", "L", "W"],
        blk=1,
        stl=2,
        oreb=1,
        dreb=2,
        pf=0,
        plus_minus=[4, 2, -3, -1, 5],
        tov=2,
        fta=2,
        ftm=1,
    )
    for col in MEASURES:
        q = query([col], rank=direction, rank_by=col, minimums=[FLOOR], top=1)
        actual = run(q, rows)
        assert actual.complete and actual.rank_complete
        assert [(r.group, r.values, r.rank, r.tied) for r in actual.rows] == [
            (r.group, r.values, r.rank, r.tied) for r in run(q, rows.iloc[:4]).rows
        ]


@pytest.mark.parametrize("op", ["gt", "ge", "eq", "ne", "le", "lt"])
def test_zero_attempts_rule_out_every_test_even_without_a_makes_column(op):
    rows = fixture([0, 0], fga=0, participation=["played", "unknown"]).drop(columns="fgm")
    req = query(
        ["fg_pct"],
        having=[dict(column="fg_pct", op=op, value=0)],
        rank="asc",
        rank_by="fg_pct",
        top=1,
    )
    result = run(req, rows)
    assert not result.rows and result.complete and result.rank_complete
    assert any("undefined" in note for note in result.notes)
    # A possible first attempt without a known numerator is not a verified zero.
    rows.loc[1, "fga"] = 1
    result = run(req, rows)
    assert not result.complete and result.additional_possible_groups == 1


def test_disputed_outcome_only_affects_dependent_measures_and_competitions():
    rows = fixture(
        [5, 8, 0, 1],
        player_id=[1, 2, 2, 3],
        side_disputed=[False, False, True, False],
        wl=["L", "W", "W", "L"],
        plus_minus=[-2, 3, 0, 0],
        participation=["played", "played", "unknown", "played"],
    )
    result = run(
        query(["total_pts", "wins", "total_plus_minus"], rank="desc", rank_by="total_pts", top=1),
        rows,
    )
    assert result.rank_complete and result.membership_complete and not result.complete
    assert result.rows[0].rank == 1 and result.rows[0].player_id == 2
    assert result.rows[0].evidence.uncertain_measures == ("wins", "total_plus_minus")
    assert not result.rows[0].evidence.value_ranges
    uncertain = run(query(["total_pts", "wins"], rank="desc", rank_by="wins", top=1), rows)
    assert not uncertain.complete and not uncertain.rank_complete


def test_minimum_keys_and_entrants_use_the_right_historical_label():
    rows = fixture(
        [0, 3, 9, 10],
        team_id=[11, 11, 11, 11],
        player_id=[1, 2, 1, 1],
        player_name=["One", "Two", "One", "One"],
        season=["2024-25", "2018-19", "2018-19", "2018-19"],
        game_date=pd.to_datetime(["2025-01-01", "2019-01-02", "2019-01-01", "2019-01-03"]),
        team_abbr=["NEW", "OLD", "OLD", "OLD"],
        participation=["played"] * 3 + ["unknown"],
    )
    request = query(
        ["total_pts"],
        group_by=["player", "team", "decade"],
        minimums=[dict(stat="games", by=["player", "month"], minimum=2)],
        rank="desc",
        rank_by="total_pts",
        top=1,
        within=["decade"],
    )
    result = run(request, rows)
    assert not result.complete and not result.rows
    assert result.possible_entrants == ("One · OLD · 2010s",)
    assert result.additional_possible_groups == 1
    assert not result.stages[1].complete and not result.stages[-1].complete


def test_short_history_cannot_displace_a_game_from_a_longer_window():
    rows = fixture(
        [8, 1, 0],
        player_id=[1, 2, 1],
        participation=["played", "played", "unknown"],
        fgm=[3, 1, 0],
        fga=[4, 2, 0],
    )

    def result(last):
        return run(
            query(["fg_pct"], rank_by="fg_pct", rank="desc", top=1, steps=[dict(last=last)]), rows
        )

    safe = result(2)
    assert safe.complete and safe.rows[0].player_id == 1
    assert not safe.rows[0].evidence.sample_complete
    preview = result(1)
    assert not preview.complete and preview.rows[0].rank is None
    assert preview.rows[0].evidence.verified_rank == 1 and preview.additional_possible_groups == 1
    assert any("window" in n for n in preview.notes)


@pytest.mark.parametrize(
    "metric,calc,key",
    [
        ("fg_pct", "average", "fg_pct"),
        ("ast", "count", "games"),
        ("reb", "team_games", "games"),
        ("pts", "distinct_games", "games"),
        ("ast", "wins", "wins"),
        ("reb", "losses", "losses"),
        ("pts", "record", "win_pct"),
        ("plus_minus", "total", "total_plus_minus"),
    ],
)
def test_legacy_aliases_rank_the_same_subject_games(metric, calc, key):
    rows = fixture(
        [1, 5, 0, 1, 0],
        player_id=[1, 2, 1, 2, 2],
        wl=["L", "W", "W", "W", "W"],
        fgm=[1, 2, 0, 1, 0],
        fga=[6, 4, 0, 3, 0],
        plus_minus=[-3, 2, 0, 3, 0],
        participation=["played"] * 4 + ["unknown"],
    )
    old = run(PlayerGameRequest(**SCOPE, metric=metric, calculation=calc, rank="asc"), rows)
    new = run(
        query([key, "wins", "losses"] if calc == "record" else [key], rank_by=key, rank="asc"), rows
    )
    assert old.complete == new.complete and old.rank_complete == new.rank_complete
    assert [(r.player_id, r.value, r.rank, r.tied, r.evidence) for r in old.rows] == [
        (r.player_id, r.values[key], r.evidence.verified_rank, r.evidence.verified_tied, r.evidence)
        for r in new.rows
    ]
    if calc == "record":
        assert not old.complete and old.rank_complete
        assert old.rows[-1].evidence.uncertain_measures == ("wins",)


def test_bounded_proof_preserves_unrelated_peers_without_sampling(monkeypatch):
    from nbatools.engine import uncertainty

    monkeypatch.setattr(uncertainty, "MAX_RESOLUTIONS", 2)
    rows = fixture(
        [2, 8, 5, 3, 4, 11],
        player_id=[1, 2, 3, 4, 2, 2],
        venue=["home", "home", "away", "away", "home", "home"],
        participation=["played"] * 4 + ["unknown", "unknown"],
    )
    q = query(
        ["avg_pts"],
        group_by=["player", "venue"],
        rank_by="avg_pts",
        rank="desc",
        within=["venue"],
        top=1,
    )
    result = run(q, rows)
    assert not result.complete and result.rows[0].player_id == 3 and result.rows[0].rank == 1
    assert result.rows[1].evidence.uncertain_measures == ("avg_pts",)
    assert any("budget" in note for note in result.notes)


def test_large_unresolved_sample_does_not_hide_an_independent_ranking():
    # Over 8,000 distinct subsets. The added credits can cancel in total
    # but they cannot affect the attempts, eligibility or position.
    changes = list(range(-8, 0)) + list(range(1, 9))
    rows = fixture(
        [8, 7] + [0] * len(changes),
        player_id=[1, 2] + [1] * len(changes),
        fgm=[4, 2] + [0] * len(changes),
        fga=[6, 4] + [0] * len(changes),
        plus_minus=[3, 4, *changes],
        participation=["played", "played"] + ["unknown"] * len(changes),
    )
    q = query(
        ["fg_pct", "total_plus_minus"],
        rank_by="fg_pct",
        rank="desc",
        top=1,
        having=[dict(column="fg_pct", op="lt", value=0.75)],
    )
    board = run(q, rows)
    assert not board.complete and board.rank_complete and board.membership_complete
    leader = board.rows[0]
    assert leader.rank == 1 and leader.evidence.eligibility_complete
    assert leader.evidence.uncertain_measures == ("total_plus_minus",)
    assert not leader.evidence.sample_complete and leader.evidence.value_ranges == {}
    q = query(["fg_pct", "total_plus_minus"], rank_by="total_plus_minus", rank="asc", top=1)
    other = run(q, rows)
    assert not other.complete and not other.membership_complete and other.rows[0].rank is None
    assert other.additional_possible_groups == 1 and any("budget" in n for n in other.notes)


def test_missing_disputed_attempts_only_open_minimums_that_need_them():
    rows = fixture(
        [5, 6, 0, 8],
        player_id=[1, 2, 2, 3],
        fga=[4, 4, None, 4],
        venue=["home", "home", "home", "away"],
        participation=["played", "played", "unknown", "played"],
    )
    q = query(
        ["total_pts"],
        group_by=["player", "venue"],
        minimums=[dict(stat="fga", by=["player"], minimum=4)],
        rank="desc",
        rank_by="total_pts",
        within=["venue"],
        top=1,
    )
    stable = run(q, rows)
    assert stable.complete and stable.rank_complete
    rows.loc[1, "fga"] = 3
    unsure = run(q, rows)
    assert not unsure.complete and not unsure.membership_complete
    assert any("attempt evidence" in n for n in unsure.notes)
    assert [(r.player_id, r.rank) for r in unsure.rows] == [(3, 1), (1, None)]
    assert unsure.rows[0].evidence.membership_complete
    assert unsure.rows[1].evidence.eligibility_complete
    assert not unsure.rows[1].evidence.uncertain_measures


def test_ordered_window_cannot_contaminate_an_unrelated_board():
    # Player 1 can supply either 0 or 8 points in their last game. The
    # older 100 is impossible because the 8 is a confirmed appearance.
    rows = fixture(
        [100, 8, 0, 6, 9, 2],
        player_id=[1, 1, 1, 2, 3, 4],
        venue=["away"] * 4 + ["home"] * 2,
        participation=["played", "played", "unknown", "played", "played", "played"],
    )

    def request(steps):
        return query(
            ["total_pts"],
            group_by=["player", "venue"],
            rank="desc",
            rank_by="total_pts",
            top=1,
            within=["venue"],
            steps=steps,
        )

    last = dict(last=1)
    positive = dict(stat="pts", min_value=1)
    preview = run(request([last, positive]), rows)
    assert not preview.complete and not preview.membership_complete
    away, home = preview.rows
    assert (away.player_id, away.rank, away.evidence.rank_range) == (2, None, (1, 2))
    assert (home.player_id, home.rank, home.evidence.membership_complete) == (3, 1, True)
    for status, winner in [("played", 2), ("did_not_play", 1)]:
        resolved = rows.copy()
        resolved.loc[2, "participation"] = status
        exact = run(request([last, positive]), resolved)
        assert exact.complete and [r.player_id for r in exact.rows] == [winner, 3]
    safe = run(request([last, positive]), rows.assign(pts=[100, 8, 0, 9, 9, 2]))
    assert safe.complete and [r.player_id for r in safe.rows] == [2, 3]
    first = run(request([positive, last]), rows)
    assert first.complete and [r.player_id for r in first.rows] == [1, 3]


def test_shared_budget_is_independent_of_box_order_and_page_size(monkeypatch):
    from nbatools.engine import uncertainty

    # Two teammates with identical game IDs. Only one player's alternatives
    # fit exactly, so a shuffled file must still make the same claims.
    monkeypatch.setattr(uncertainty, "MAX_WORK", 4)
    rows = fixture(
        [5, 3, 1, 2],
        player_id=[1, 2, 1, 2],
        game_id=["0000000001", "0000000001", "0000000002", "0000000002"],
        participation=["played", "played", "unknown", "unknown"],
    )
    q = query(["avg_pts"], rank_by="avg_pts", rank="desc")
    full = run(q, rows)
    assert full.rows[0].evidence.value_ranges == {"avg_pts": (3, 5)}
    assert full.rows[1].evidence.value_ranges == {}
    for i, row in enumerate(full.rows):
        page = run(q, rows.iloc[::-1], group_slice=slice(i, i + 1))
        assert (row,) == page.rows and page.notes == full.notes


def test_only_one_appearance_can_fill_a_disputed_window_slot():
    rows = fixture(
        [4, 5, 6],
        player_id=[1, 1, 2],
        participation=["played", "unknown", "played"],
        plus_minus=[-4, -5, -6],
    )
    for column, direction in [("total_pts", "desc"), ("total_plus_minus", "asc")]:
        request = query([column], rank_by=column, rank=direction, top=1, steps=[dict(last=1)])
        for status in ("played", "did_not_play", "unknown"):
            result = run(request, rows.assign(participation=["played", status, "played"]))
            assert result.complete and result.additional_possible_groups == 0
            assert [(r.player_id, r.rank) for r in result.rows] == [(2, 1)]
        # With two slots the disputed player can really overtake the leader.
        larger = query([column], rank_by=column, rank=direction, top=1, steps=[dict(last=2)])
        assert not run(larger, rows).membership_complete


def test_window_prefixes_limit_joint_credits_before_minimums_and_ties():
    # Two disputed 4s before a 1 and a 7. Last two totals can be 8, 5 or 8.
    # To include the 7 the 1 has to fit too, even when a later filter removes it.
    rows = fixture(
        [7, 1, 4, 4, 3, 6],
        player_id=[1] * 4 + [2, 2],
        participation=["played", "played", "unknown", "unknown", "played", "played"],
    )
    for steps in (
        [dict(last=2)],
        [dict(last=2), dict(stat="pts", min_value=2)],
        [dict(last=3), dict(stat="pts", min_value=1), dict(last=2)],
    ):
        request = query(
            ["total_pts"],
            rank_by="total_pts",
            rank="desc",
            top=1,
            minimums=[FLOOR],
            steps=steps,
        )
        for first in ["played", "did_not_play", "unknown"]:
            for second in ["played", "did_not_play", "unknown"]:
                resolved = rows.copy()
                resolved.loc[[2, 3], "participation"] = [first, second]
                result = run(request, resolved)
                assert result.complete and result.rows[0].player_id == 2
        tie = run(request, rows.assign(pts=[7, 1, 4, 4, 3, 5]))
        assert not tie.rank_complete and tie.additional_possible_groups == 1
        assert tie.rows[0].evidence.position_complete and not tie.rows[0].evidence.ties_complete


def test_compare_resolved_windows_together_and_check_the_verified_order_separately():
    # The last three games include either of two wins for each player.
    # The verified rows give 2 vs 1. Every resolution gives 3 vs 2.
    rows = fixture(
        [8] * 8,
        player_id=[1] * 4 + [2] * 4,
        participation=["played"] * 3 + ["unknown"] + ["played"] * 3 + ["unknown"],
        wl=["W", "W", "W", "W", "W", "W", "L", "W"],
    )
    request = query(["wins"], rank="desc", rank_by="wins", steps=[dict(last=3)])
    board = run(request, rows)
    assert board.rank_complete and not board.complete
    assert [(r.rank, r.tied, r.values["wins"]) for r in board.rows] == [(1, 1, 2), (2, 1, 1)]
    for a in ["played", "did_not_play"]:
        for b in ["played", "did_not_play"]:
            resolved = rows.copy()
            resolved.loc[[3, 7], "participation"] = [a, b]
            certain = run(request, resolved)
            assert [(r.rank, r.values["wins"]) for r in certain.rows] == [(1, 3), (2, 2)]
    # One possible replacement loss can now create a tie.
    loss = rows.copy()
    loss.loc[0, "wl"] = "L"
    assert not run(request, loss).rank_complete
    # A filter can prevent a guaranteed slot from contributing.
    filtered = query(
        ["wins"], rank="desc", rank_by="wins", steps=[dict(last=3), dict(stat="pts", min_value=5)]
    )
    low = rows.copy()
    low.loc[3, "pts"] = 0
    assert not run(filtered, low).rank_complete
    # If all final orders differ from the verified one, the displayed
    # verified ranks must not be certified.
    loss.loc[3, "wl"] = "L"
    assert not run(request, loss).rank_complete


def test_attempt_rate_uses_pooled_volume_filters_and_never_assumes_a_100_percent_ceiling():
    rows = fixture([11, 7, 9], fta=[6, 2, 3], fga=[2, 8, 0])
    result = run(
        query(
            ["fta_rate", "total_fta", "total_fga"],
            rank="desc",
            rank_by="fta_rate",
            having=[dict(column="fta_rate", op="ge", value=1.1)],
        ),
        rows,
    )
    assert result.rows[0].value == 11 / 10
    assert result.rows[0].rank == 1
    high = run(query(["fta_rate"], steps=[dict(stat="fta_rate", min_value=1.5)]), rows)
    assert high.rows[0].game_ids == ("0000000001",)
    assert high.rows[0].value == 3
    none = run(
        query(["fta_rate"], having=[dict(column="fta_rate", op="ne", value=0)]), rows.iloc[2:]
    )
    assert not none.rows and none.complete


def test_exact_and_minimum_fifty_games_on_unrounded_averages():
    groups = []
    for pid, n in enumerate((49, 50, 51), 1):
        rows = fixture(
            [24, 26] + [25] * (n - 2),
            player_id=pid,
            player_name=str(pid),
            ast=[8, 6] + [7] * (n - 2),
            reb=7,
        )
        groups.append(rows)
    all_rows = pd.concat(groups, ignore_index=True)
    floor = dict(stat="games", minimum=50, by=["player"])
    rule = dict(column="games", op="eq", value=50)
    minimum = run(query(minimums=[floor], having=TESTS), all_rows)
    exact = run(query(having=[*TESTS, rule]), all_rows)
    assert {r.player_id: r.sample.performances for r in minimum.rows} == {2: 50, 3: 51}
    assert [(r.player_id, r.sample.performances) for r in exact.rows] == [(2, 50)]
    individual = run(
        query(
            minimums=[floor], steps=[dict(stat="pts", min_value=25), dict(stat="ast", min_value=7)]
        ),
        all_rows,
    )
    assert not individual.rows


def test_requested_comparison_order_minutes_and_divisors():
    from pydantic_core import to_jsonable_python

    from nbatools.engine.exploration import compare_subjects, related_line

    rows = fixture(
        [2, 18, 30],
        player_id=[2, 2, 1],
        player_name=["B", "B", "A"],
        minutes=[8, 12, 30],
        fgm=[1, 9, 5],
        fga=[2, 10, 10],
        ast=[0, 0, 4],
        reb=[2, 2, 2],
    )
    q = query(["fg_pct", "avg_minutes", "avg_pts", "avg_ast", "avg_reb"], player_ids=[1, 2])
    result = run(q, rows)
    assert [r.player_id for r in result.rows] == [1, 2]
    assert result.rows[1].values["fg_pct"] == 10 / 12
    sides = to_jsonable_python(result.rows)
    for r in sides:
        r["line"] = related_line(r["sample"])
    checked = compare_subjects(q, sides[::-1])
    assert checked["differences"] == {
        "fg_pct": 0.5 - 10 / 12,
        "avg_minutes": 20,
        "avg_pts": 20,
        "avg_ast": 4,
        "avg_reb": 0,
    }
    assert checked["relative"]["avg_ast"] is None
    assert checked["relative"]["avg_reb"] == 0
    assert checked["relative"]["avg_pts"] == 2
    assert compare_subjects(q, sides[:1]) is None
    sides[1]["values"]["fg_pct"] = None
    assert "fg_pct" not in compare_subjects(q, sides)["differences"]
    sides[1]["values"]["fg_pct"] = 0.4
    fraction = compare_subjects(q, sides)
    assert fraction["relative"]["fg_pct"] == pytest.approx(0.25)
    assert fraction["differences"]["fg_pct"] == pytest.approx(0.1)


def test_trend_uses_the_complete_qualifying_line_before_paging():
    rows = fixture([5, 4, 3, 2, 1, 20, 10], game_date=pd.date_range("2024-12-19", periods=7))
    request = query(["avg_pts", "avg_reb"])
    matching = run(request, rows, drill=0, game_slice=slice(1, 3)).rows[0].value
    assert [game.pts for game in matching] == [20, 1]
    assert [game.stats["rolling5_pts"] for game in matching] == [6, 3]


def test_multiple_measures_share_exact_presence_and_keep_disputed_games_out():
    other = fixture(
        [2, 0, 2, 0],
        player_id=2,
        player_name="B",
        participation=["played", "did_not_play", "played", "did_not_play"],
    )
    rows = fixture([15, 20, 25, 30], ast=[4, 5, 3, 10], fgm=[1, 0, 9, 0], fga=[2, 0, 10, 5])
    line = query(["avg_pts", "avg_ast", "fg_pct", "total_pts"], player_ids=[1], split_by_player=2)
    result = run(line, pd.concat([rows, other], ignore_index=True))
    assert result.complete
    actual = {r.group["presence"]: r for r in result.rows}
    assert set(actual) == {"with", "without"}
    assert actual["with"].values == {
        "avg_pts": 20,
        "avg_ast": 3.5,
        "fg_pct": 10 / 12,
        "total_pts": 40,
    }
    assert actual["without"].values == {"avg_pts": 25, "avg_ast": 7.5, "fg_pct": 0, "total_pts": 50}
    assert actual["without"].rate_inputs["fg_pct"] == (0, 5)
    other.loc[3, "participation"] = "unknown"
    partial = run(line, pd.concat([rows, other], ignore_index=True))
    assert not partial.complete and partial.excluded == 1
    assert all("0000000004" not in r.game_ids for r in partial.rows)
    assert all(r.evidence and not r.evidence.sample_complete for r in partial.rows)


def test_rate_inputs_can_change_even_when_the_fraction_does_not():
    rows = fixture(
        [2, 2], player_id=[9, 9], participation=["played", "unknown"], fgm=[1, 1], fga=[2, 2]
    )
    (row,) = run(query(["fg_pct"]), rows).rows
    assert row.values["fg_pct"] == 0.5
    assert row.evidence.uncertain_measures == ()
    assert row.evidence.rate_ranges["fg_pct"] == ((1, 2), (2, 4))
    assert row.rate_inputs["fg_pct"] == (1, 2)


def test_rolling_rates_use_credits_from_every_game_even_after_paging():
    rows = fixture(
        [0, 2, 0, 0, 19, 2],
        game_date=pd.date_range("2024-12-19", periods=6),
        fgm=[0, 1, 0, 0, 9, 1],
        fga=[0, 2, 0, 0, 10, 5],
        fg3m=[0, 0, 0, 0, 1, 0],
        fg3a=[0, 1, 0, 0, 1, 2],
    )
    # A points-first drill must also supply the supported secondary measures.
    result = run(query(["avg_pts"]), rows, drill=0, game_slice=slice(1, 3))
    fifth, fourth = result.rows[0].value
    assert fifth.stats["fg_pct"] == 9 / 10
    assert fifth.stats["rolling5_fg_pct"] == 10 / 12
    assert fifth.stats["rolling5_efg_pct"] == 10.5 / 12
    assert fifth.stats["rolling5_ft_pct"] is None
    assert fourth.stats["fg_pct"] is None and fourth.stats["rolling5_pts"] is None
    assert fifth.stats["rolling5_minutes"] == 30


def split_page(monkeypatch, points, states, **stats):
    """Use the normal page, selection and evidence paths over two fixture players."""
    from nbatools.engine import page

    other = fixture(
        [0] * len(states),
        player_id=2,
        player_name="B",
        participation=[{"Y": "played", "N": "did_not_play", "?": "unknown"}[s] for s in states],
    )
    rows = pd.concat([fixture(points, **stats), other], ignore_index=True)
    monkeypatch.setenv("NBATOOLS_DATA_GENERATION", "fixture")
    monkeypatch.setattr(page, "execute", lambda request, **kw: run(request, rows, **kw))

    def answer(**changes):
        source = dict(
            **SCOPE,
            player_ids=[1],
            split_by_player=2,
            split_difference="with_minus_without",
            metric="pts",
            calculation="average",
        )
        return page.answer(page.Page(request=source | changes))

    return answer


def test_split_uses_source_operands_for_one_column_and_keeps_signed_precision(monkeypatch):
    # 10 + 1/21 and 10 + 1/22 both display as 10.0.
    answer = split_page(monkeypatch, [11] + [10] * 20 + [11] + [10] * 21, "Y" * 21 + "N" * 22)
    for direction in ("with_minus_without", "without_minus_with"):
        basic = answer(split_difference=direction)
        assert [r["group"]["presence"] for r in basic["rows"]] == ["with", "without"]
        assert [round(r["value"], 1) for r in basic["rows"]] == [10, 10]
        assert basic["differences"]["primary"] == pytest.approx(1 / 462)
        assert basic["request"]["split_difference"] == direction
        line = answer(analysis=dict(version="1", measures=["avg_pts"]), split_difference=direction)
        assert [r["group"]["presence"] for r in line["rows"]] == ["with", "without"]
        assert line["differences"]["avg_pts"] == pytest.approx(1 / 462)
        assert "primary" not in line["differences"]
    assert answer(calculation="total")["differences"]["primary"] == -10
    assert answer(metric="ast")["differences"]["primary"] == 0


@pytest.mark.parametrize("line", [False, True])
def test_no_directional_gap_from_incomplete_or_undefined_operands(monkeypatch, line):
    def options(key):
        return {"analysis": dict(version="1", measures=[key])} if line else {}

    single = split_page(monkeypatch, [20, 12], "YY")(**options("avg_pts"))
    assert len(single["rows"]) == 1 and "differences" not in single
    missing = split_page(monkeypatch, [20, 12], "YN", fgm=[5, 0], fga=[8, 0])(
        metric="fg_pct", calculation="rate", **options("fg_pct")
    )
    assert len(missing["rows"]) == 2 and "differences" not in missing
    disputed = split_page(monkeypatch, [20, 12, 31], "YN?")(**options("avg_pts"))
    assert not disputed["complete"] and disputed["excluded"] == 1
    assert "differences" not in disputed


def test_native_credits_have_one_strict_catalog_for_both_contracts():
    """Only true additive pairs in the built-in catalog can define a scalar."""
    from dataclasses import replace
    from typing import get_args

    from nbatools.data.player_games import BOX
    from nbatools.engine.models import BoxMetric
    from nbatools.statistics.stat_lines import box_metrics

    assert set(get_args(BoxMetric)) == set(box_metrics(MEASURES)) == set(BOX)
    extra = {}
    for prefix in ("total_", "avg_"):
        source = MEASURES[prefix + "stl"]
        key = prefix + "recoveries"
        extra[key] = replace(
            source,
            id=key,
            metric="recoveries",
            inputs=("recoveries",),
            unit=source.unit.replace("STL", "RCV"),
        )
    catalog = MEASURES | extra
    assert set(box_metrics(catalog)) == {*BOX, "recoveries"}
    for key, entry in extra.items():
        assert "recoveries" not in box_metrics({k: v for k, v in catalog.items() if k != key})
        for bad in [
            dict(id="unrelated"),
            dict(metric="stl"),
            dict(inputs=("stl",)),
            dict(calculation="rate"),
            dict(basis="period"),
            dict(subjects=("team",)),
            dict(operations=("display",)),
            dict(denominator="attempts"),
            dict(unit="fraction"),
            dict(maximum_fraction=1),
        ]:
            assert "recoveries" not in box_metrics(catalog | {key: replace(entry, **bad)})
    # Never register a request-supplied metric or a partial credit.
    with pytest.raises(ValidationError):
        PlayerGameRequest(**SCOPE, metric="recoveries", calculation="average", group_by="player")
