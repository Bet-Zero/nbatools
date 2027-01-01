"""Controlled player games and the retained window example, without a data root."""

from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from pydantic import ValidationError

from nbatools.data.player_games import PlayerSeason, _join_boxes
from nbatools.engine import EvidenceUnavailable, PlayerGameRequest, execute
from nbatools.engine.court import _clock_slices
from nbatools.engine.player_games import _evaluate, _row
from nbatools.engine.summary import prepare


def request(**changes):
    fields = dict(
        season="2023-24", season_type="Regular Season", metric="pts", calculation="average"
    )
    return PlayerGameRequest(**(fields | changes))


@pytest.mark.parametrize(
    "changes",
    [
        {"season": "2025-27"},
        {"season_type": "All"},
        {"player_ids": []},
        {"player_ids": [1, 1]},
        {"player_ids": [True]},
        {"metric": "invented_pct"},
        {"steps": [{"stat": "pts"}]},
        {"steps": [{"stat": "ast", "min_value": 6, "max_value": 5}]},
        {"steps": [{"last": 0}]},
        {"steps": [{"wl": "unknown"}]},
        {"limit": -1},
        {"minimum": 0},
        {"rank": "desc", "calculation": "games"},
        {"minimun": 1},
        {"court_minutes": "together"},
        {
            "court_minutes": "without",
            "basis": "on_off",
            "player_ids": [1, 2],
            "game_ids": ["0022300001"],
            "metric": "plus_minus",
        },
    ],
)
def test_invalid_request(changes):
    with pytest.raises(ValidationError):
        request(**changes)


def test_rotation_boundaries_and_zero_duration_shifts():
    first = [(9, 15), (0, 5), (6, 6), (15, 20)]
    second = [(2, 4), (5, 9), (10, 17), (18, 18)]
    assert _clock_slices(first, second, together=True) == [(2, 4), (10, 17)]
    assert _clock_slices(first, second, together=False) == [(0, 2), (4, 5), (9, 10), (17, 20)]
    assert not _clock_slices([(1, 2)], [(2, 3)], together=True)


def test_unavailable_generation(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.setenv("NBATOOLS_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("NBATOOLS_DATA_GENERATION", "missing")
    with pytest.raises(EvidenceUnavailable):
        execute(request())


def sample(*scores):
    return PlayerSeason(
        "example",
        date(2024, 1, 1),
        pd.DataFrame(
            [
                dict(
                    player_id=player,
                    player_name=str(player),
                    game_id=f"{i:010}",
                    pts=pts,
                    game_date=pd.Timestamp("2024-01-01"),
                    participation="played",
                    ast=i,
                    reb=0,
                    wl="W" if i % 2 else "L",
                    venue="home" if i % 2 else "away",
                )
                for player, values in enumerate(scores, 1)
                for i, pts in enumerate(values, 1)
            ]
        ),
    )


def test_ordered_appearance_clock_and_best_five():
    season = sample(list(range(1, 13)))
    season.rows["game_date"] = pd.date_range("2023-12-01", periods=12)
    season.rows["wl"] = ["W"] * 10 + ["L"] * 2
    win, last = dict(wl="W"), dict(last=10)
    for steps, first, points in (([win, last], 1, 55), ([last, win], 3, 52)):
        result = _evaluate(request(steps=steps, calculation="total"), season)
        (row,) = result.rows
        assert (row.sample.performances, row.value) == (11 - first, points)
        assert row.game_ids == tuple(f"{i:010}" for i in range(10, first - 1, -1))
    rolling = _evaluate(
        request(sequence="rolling", width=5, rank="desc", calculation="total"), season
    )
    assert len(rolling.rows) == 8
    assert rolling.rows[0].value == 8 + 9 + 10 + 11 + 12
    assert rolling.rows[0].game_ids == tuple(f"{i:010}" for i in range(12, 7, -1))


def test_unrounded_ranks_competition_ties_and_cutoff():
    # 1/22 and 1/21 both display as 0.05. Player 1 must still rank third.
    season = sample([1] + [0] * 21, [1] + [0] * 20, [2] + [0] * 41, [99])
    result = _evaluate(request(rank="desc", minimum=2), season)
    assert [(r.player_id, r.rank, r.tied) for r in result.rows] == [(2, 1, 2), (3, 1, 2), (1, 3, 1)]
    first = _evaluate(request(rank="desc", minimum=2, limit=1), season)
    assert first.rows == result.rows[:1] and first.qualified == result.qualified
    # A legacy display limit still takes one row. A requested top rank must
    # include the exact fraction tie and count the third qualifier separately.
    cutoff = request(rank="desc", minimum=2, limit=1, include_ties=True)
    tied = _evaluate(cutoff, season)
    assert [r.player_id for r in tied.rows] == [2, 3]
    assert tied.group_count == 2 and tied.qualified_group_count == 3
    assert tied.qualified == result.qualified
    assert (first.matched.players, first.qualified.players) == (4, 3)


def test_window_per_player_then_minimum_before_split():
    season = sample([1, 2, 3, 4], [5, 6, 7], [8])
    result = _evaluate(
        request(
            steps=[{"last": 2}], group_by="player_venue", minimum=2, calculation="total", rank="asc"
        ),
        season,
    )
    assert [(r.player_id, r.venue, r.value) for r in result.rows] == [
        (1, "home", 3),
        (1, "away", 4),
        (2, "away", 6),
        (2, "home", 7),
    ]
    assert result.matched.performances == 5 and result.qualified.performances == 4


def test_no_matches_vs_missing_evidence():
    season = sample([0, 1])
    result = _evaluate(request(steps=[{"stat": "pts", "min_value": 2}]), season)
    assert result.rows == () and result.matched == result.qualified
    assert (result.matched.performances, result.matched.total, result.matched.average) == (
        0,
        0,
        None,
    )
    with pytest.raises(EvidenceUnavailable, match="IDs"):
        _evaluate(request(player_ids=[1, 2]), season)
    season.rows.loc[1, "ast"] = None
    partial = _evaluate(request(steps=[{"stat": "ast", "max_value": 0}]), season)
    assert partial.excluded == 1 and not partial.complete and partial.notes
    counted = _evaluate(request(metric="ast", calculation="count"), season)
    assert counted.rows[0].value == 2 and counted.matched.total is None
    with pytest.raises(EvidenceUnavailable, match="ast"):
        _evaluate(request(metric="ast"), season)


def test_unresolved_appearance_before_and_after_window():
    season = sample([7, 0, 0])
    season.rows["participation"] = ["played", "unknown", "did_not_play"]
    scored, last = {"stat": "pts", "min_value": 1}, {"last": 1}
    partial = _evaluate(request(steps=[last, scored]), season)
    assert not partial.complete and not partial.rows and "window" in partial.notes[0]
    (row,) = _evaluate(request(steps=[scored, last]), season).rows
    assert row.game_ids == ("0000000001",) and row.value == 7


def test_retained_jokic_windows():
    path = Path(__file__).parents[1] / "fixtures/verified/jokic_2023-24.csv"
    rows = pd.read_csv(path, dtype={"game_id": str}, parse_dates=["game_date"])
    # The extract consists of known appearances and lacks display names.
    season = PlayerSeason(
        "extract",
        rows.game_date.max().date(),
        rows.assign(participation="played", player_name="Nikola Jokić"),
    )
    threshold, last = {"stat": "pts", "min_value": 30}, {"last": 10}
    for steps, games, points in [([last, threshold], 4, 151), ([threshold, last], 10, 349)]:
        (row,) = _evaluate(request(steps=steps, calculation="total"), season).rows
        assert (len(row.game_ids), row.value) == (games, points)


def test_join_requires_the_correct_side_and_complete_boxes():
    games = pd.DataFrame(
        [
            dict(
                game_id="0022300001",
                is_final=1,
                game_date="2023-12-12",
                home_team_id=10,
                away_team_id=20,
            )
        ]
    )
    teams = pd.DataFrame(
        dict(
            game_id=["0022300001"] * 2,
            game_date=["2023-12-12"] * 2,
            team_id=[10, 20],
            opponent_team_id=[20, 10],
            pts=[80, 90],
            is_home=[1, 0],
            is_away=[0, 1],
            wl=["L", "W"],
            plus_minus=[-10, 10],
        )
    )
    players = teams.iloc[::-1].assign(
        player_id=[1, 2], player_name=["A", "B"], wl=["L", "W"], minutes=30, ast=1, reb=1
    )
    assert list(_join_boxes(games, teams, players).wl) == ["W", "L"]
    with pytest.raises(EvidenceUnavailable, match="reconcile"):
        _join_boxes(games, teams, players.assign(pts=0))
    with pytest.raises(EvidenceUnavailable, match="outcome"):
        _join_boxes(games, teams, players.assign(opponent_team_id=10))
    with pytest.raises(ValueError, match="duplicate"):
        _join_boxes(games, pd.concat([teams, teams]), players)
    with pytest.raises(ValueError, match="wl mismatch"):
        _join_boxes(games, teams.assign(wl=["W", "L"]), players)


@pytest.mark.parametrize("metric", ["fg_pct", "fg3_pct", "ft_pct", "efg_pct", "ts_pct"])
def test_zero_attempts_are_undefined_under_nested_logic_but_missing_is_unknown(metric):
    season = sample([0, 0, 2, 0])
    for name in ("fga", "fg3a", "fta"):
        season.rows[name] = [0, 2, 2, None]
    for name in ("fgm", "fg3m", "ftm"):
        season.rows[name] = [0, 0, 1, 0]
    comparison = {"stat": metric, "min_value": 0.3}
    negated = {"op": "not", "conditions": [comparison]}
    either = {"op": "or", "conditions": [comparison, negated]}
    inverse = {"op": "not", "conditions": [{"op": "or", "conditions": [comparison, {"wl": "L"}]}]}
    for condition, ids in ((comparison, [3]), (negated, [2]), (either, [3, 2]), (inverse, [])):
        result = _evaluate(request(steps=[condition]), season)
        actual = [int(g) for r in result.rows for g in r.game_ids]
        assert actual == ids
        if condition != inverse:
            assert not result.complete and result.excluded == 1
    # An independent condition can establish a match for either kind of row.
    through = _evaluate(
        request(steps=[{"op": "or", "conditions": [either, {"stat": "pts", "max_value": 0}]}]),
        season,
    )
    assert through.complete and through.matched.performances == 4


def test_advanced_rate_threshold_preserves_undefined_and_unknown_under_negation():
    season = sample([0, 0, 2, 0])
    season.rows["fga"] = [0, 2, 2, None]
    season.rows["fta"] = [0, 2, 0, 0]
    season.rows["tov"] = [0, 0, 1, 0]
    comparison = dict(stat="tov_pct", min_value=30)
    inverse = dict(op="not", conditions=[comparison])
    for step, expected in ((comparison, 3), (inverse, 2)):
        result = _evaluate(request(steps=[step]), season)
        assert not result.complete and result.excluded == 1
        assert [int(g) for r in result.rows for g in r.game_ids] == [expected]


@pytest.mark.parametrize(
    "state, condition",
    [
        ("without", dict(field="position", value="G")),
        ("missed", dict(field="role", value="bench")),
        ("with", dict(field="rookie", value="yes", side="opponent")),
        ("with", dict(field="situation", value="deciding")),
        ("with", dict(stat="ast", min_value=7, owner="team")),
    ],
)
def test_keep_games_and_player_conditions_separate(state, condition):
    with pytest.raises(ValidationError):
        request(steps=[dict(player_id=1, state=state, conditions=[condition])])


@pytest.mark.parametrize("width", [1, 2, 7, 21, 100])
@pytest.mark.parametrize("rank", ["asc", "desc"])
def test_disjoint_ranked_stretches_match_full_interval_comparison(width, rank):
    # Deliberately many ties. Test an omitted start along with adjacent windows.
    from random import Random

    import numpy as np

    from nbatools.engine.groups import Batch

    rng = Random(3)
    scores = [rng.randrange(6) for _ in range(400)]
    starts = [i for i in range(len(scores) - width + 1) if i % 11 != 6]
    totals = [sum(scores[s : s + width]) for s in starts]
    expected = []
    used = set()
    for i in sorted(range(len(starts)), key=totals.__getitem__, reverse=rank == "desc"):
        span = range(starts[i], starts[i] + width)
        if used.isdisjoint(span):
            used.update(span)
            expected.append(i)
    windows = Batch(
        np.arange(len(scores)), np.array(starts), np.full(len(starts), width), width=width
    )
    query = request(sequence="rolling", rank=rank, width=width, overlap=False, calculation="total")
    order, ranks, counts = windows.order(query, pd.DataFrame({"pts": scores}))
    assert order.tolist() == expected
    selected = [totals[i] for i in expected]
    for i in expected:
        position = selected.index(totals[i]) + 1
        assert (ranks[i], counts[position]) == (position, selected.count(totals[i]))


@pytest.mark.parametrize("sequence", ["longest", "current", "rolling", "runs", "run_count"])
def test_uncertain_zero_may_join_two_verified_appearances(sequence):
    season = sample([24, 0, 26])
    query = request(
        sequence=sequence,
        calculation="count",
        steps=[{"stat": "pts", "min_value": 20}],
        **({"width": 2, "rank": "desc"} if sequence == "rolling" else {}),
    )
    for state, lengths in [("unknown", [1, 1]), ("played", [1, 1]), ("did_not_play", [2])]:
        season.rows.loc[1, "participation"] = state
        answer = _evaluate(query, season)
        assert answer.complete == (state != "unknown")
        if state == "unknown":
            assert any("adjacency" in note for note in answer.notes)
        expected = {
            "longest": lengths[:1],
            "current": lengths[:1],
            "rolling": [2] if lengths == [2] else [],
            "runs": lengths,
            "run_count": [len(lengths)],
        }
        assert [r.value for r in answer.rows] == expected[sequence]
        total = _evaluate(request(calculation="total"), season)
        assert total.rows[0].value == 50 and total.complete


def test_uncertain_latest_appearance_and_known_intervening_failure():
    season = sample([24, 0])
    season.rows.loc[1, "participation"] = "unknown"
    options = dict(calculation="count", steps=[{"stat": "pts", "min_value": 20}])
    current = _evaluate(request(**options, sequence="current"), season)
    assert not current.complete and not current.rows
    assert _evaluate(request(**options, sequence="longest"), season).complete
    season = sample([24, 0, 5, 26])
    season.rows.loc[1, "participation"] = "unknown"
    answer = _evaluate(request(**options, sequence="longest"), season)
    assert answer.complete and answer.rows[0].value == 1


def test_team_game_clock_keeps_a_missed_turn():
    season = sample([24, 0, 26])
    players = season.rows.assign(team_id=10)
    players.loc[1, "participation"] = "did_not_play"
    teams = players.drop(columns=["player_id", "player_name"]).assign(
        team_name="Team", team_abbr="T", season="2023-24", participation="played"
    )
    query = request(
        subject="team",
        sequence="longest",
        calculation="count",
        steps=[dict(player_id=1, conditions=[dict(stat="pts", min_value=20)])],
    )
    answer = _evaluate(query, PlayerSeason("fixture", season.cutoff, teams), players=players)
    assert answer.complete and answer.rows[0].value == 1


@pytest.mark.parametrize("unknown", [0, 1])
def test_disputed_zero_at_either_edge_can_supply_a_rolling_window(unknown):
    season = sample([0, 24] if unknown == 0 else [24, 0])
    options = request(calculation="total", sequence="rolling", width=2, rank="desc")
    for state in ("unknown", "played", "did_not_play"):
        season.rows.loc[unknown, "participation"] = state
        answer = _evaluate(options, season)
        assert answer.complete is (state != "unknown")
        assert [r.value for r in answer.rows] == ([24] if state == "played" else [])


def test_appearance_count_before_later_filters_is_proved_independently_of_log_page():
    season = sample([2, 27, 1, 32, 37])
    cutoff = {"stat": "pts", "min_value": 20}
    for steps, expected, final in [
        ([{"last": 4}, cutoff], 4, 3),
        ([{"last": 10}, cutoff], 5, 3),
        ([cutoff, {"last": 4}], 3, 3),
    ]:
        r = _evaluate(request(player_ids=[1], steps=steps, rank=None), season)
        assert r.rows[0].sample.performances == final
        assert r.selection_count == expected
    season.rows.loc[3, "participation"] = "unknown"
    for extra in (dict(player_ids=[1]), {}):
        r = _evaluate(request(**extra, steps=[{"last": 4}, cutoff]), season)
        assert r.selection_count is None


def test_incomplete_log_inputs_keep_appearances_and_do_not_certify_averages():
    season = sample([24, 3])
    season.rows["season"] = "2023-24"
    season.rows["team_id"] = 12
    season.rows["opponent_team_id"] = 22
    season.rows["opponent_team_abbr"] = "BBB"
    season.rows["team_abbr"] = "AAA"
    season.rows["minutes"] = [21, 0]
    season.rows["exact_minutes"] = [21.0, None]
    season.rows["team_minutes"] = 240
    season.rows["team_reb"] = 47
    season.rows["opp_reb"] = 51
    # The older box records a rounded zero, not a verified 0:00.
    for metric in ["minutes", "reb_pct", "game_score", "double_double"]:
        q = request(calculation="games", metric=metric)
        prepare(q, season.rows)
        row = _row(q, {"player": 1}, season.rows.iloc[::-1], None)
        assert row.log_metric is None
        assert row.sample.performances == len(row.value) == 2
        if metric != "minutes":
            assert row.value[0].stats[metric] is None


def event_field(*scores):
    """Ten points, boards and assists are one event, zero points a non-event.
    A negative sign marks an unresolved appearance. The same game can
    include several players, but never two lines for the same player.
    """
    season = sample(*scores)
    rows = season.rows
    rows["participation"] = rows.pts.map(lambda n: "unknown" if n < 0 else "played")
    rows["pts"] = rows.pts.abs()
    rows["reb"] = 10
    rows["ast"] = rows.pts
    rows["blk"] = rows["stl"] = 0
    return season


@pytest.mark.parametrize("metric", ["double_double", "triple_double"])
def test_event_totals_separate_position_ties_and_personal_evidence(metric):
    field = event_field([10, 10, 10], [10, -10, 0], [0, 0, -1])
    q = request(metric=metric, calculation="total", group_by="player", rank="desc")
    result = _evaluate(q, field)
    assert not result.complete and result.excluded == 2
    a, b, c = result.rows
    assert a.value == 3 and a.evidence.position_complete and a.evidence.ties_complete
    assert a.evidence.sample_complete and a.evidence.eligibility_complete
    assert b.value == 1 and not b.evidence.sample_complete
    assert b.evidence.value_ranges == {"primary": (1, 2)}
    assert b.evidence.position_complete and b.evidence.ties_complete
    assert not c.evidence.sample_complete and not c.evidence.uncertain_measures
    (page,) = _evaluate(q, field, group_slice=slice(0, 1)).rows
    assert page.evidence == a.evidence
    assert _evaluate(q.model_copy(update={"limit": 1}), field).rows[0].evidence == a.evidence


def test_event_rank_includes_hidden_competitors_and_possible_new_qualifiers():
    q = request(
        metric="triple_double",
        calculation="total",
        group_by="player",
        rank="desc",
        limit=1,
        include_ties=True,
        minimum=2,
    )
    field = event_field([10, 10], [10, -10], [-10, -10])
    (a,) = _evaluate(q, field).rows
    assert a.evidence.position_complete and not a.evidence.ties_complete
    assert a.evidence.membership_complete
    field = event_field([10, 10], [10, -10, -10], [-10, -10, -10])
    (a,) = _evaluate(q, field).rows
    assert a.evidence.rank_range == (1, 3)
    assert not a.evidence.position_complete and not a.evidence.membership_complete
    # An unknown last assist must be allowed to complete the third category.
    field.rows.loc[field.rows.participation.eq("unknown"), "ast"] = None
    assert _evaluate(q, field).rows[0].evidence.rank_range == (1, 3)


@pytest.mark.parametrize("order", ["asc", "desc"])
@pytest.mark.parametrize("metric", ["double_double", "triple_double"])
@pytest.mark.parametrize(
    "other",
    [
        [-10, -10],
        [10, -10],
        [-10, -1],
        [10, -1],
        [0, -10],
        [-10, -10, -1],
        [-1, -1],
        [-10],
        [-10, -10, -10],
    ],
)
def test_event_rank_only_compares_possible_qualifying_histories(order, metric, other):
    from itertools import product

    q = request(metric=metric, calculation="total", group_by="player", rank=order, minimum=2)
    result = _evaluate(q, event_field([10, 0], other))
    (a,) = result.rows
    assert not result.complete and a.value == 1 and a.sample.performances == 2
    # Enumerate the possible second player's qualifying appearances directly.
    scores = []
    for history in product(*[(None, abs(n)) if n < 0 else (n,) for n in other]):
        played = [v for v in history if v is not None]
        if len(played) >= 2:
            scores.append(sum(v >= 10 for v in played))
    better = any(n < 1 if order == "asc" else n > 1 for n in scores)
    e = a.evidence
    assert e.position_complete == (not better)
    assert e.rank_range == ((1, 2) if better else None)
    assert e.ties_complete == (not better and 1 not in scores)


def test_event_rank_unknown_credit_can_still_tie_after_qualification():
    q = request(
        metric="triple_double", calculation="total", group_by="player", rank="asc", minimum=2
    )
    field = event_field([10, 0], [10, -10])
    field.rows.loc[field.rows.participation.eq("unknown"), "ast"] = None
    (a,) = _evaluate(q, field).rows
    assert a.evidence.position_complete and not a.evidence.ties_complete


def test_event_rank_declines_displacement_duplicate_and_open_calendar_proofs():
    q = request(metric="triple_double", calculation="total", group_by="player", rank="desc")
    season = event_field([10, 10], [10, -10])

    def declined(query, field):
        result = _evaluate(query, field)
        assert not result.complete and all(
            getattr(r, "evidence", None) is None for r in result.rows
        )

    declined(
        request(
            metric="triple_double",
            calculation="total",
            group_by="player",
            rank="desc",
            steps=[{"last": 2}],
        ),
        season,
    )
    from dataclasses import replace

    declined(q.model_copy(update={"end_date": date(2024, 3, 1)}), replace(season, ongoing=True))
    season.rows.loc[3, "game_id"] = season.rows.loc[2, "game_id"]
    declined(q, season)
