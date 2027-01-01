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
    # Five teammates at 12:00 each. Leave a second of slack for each
    # recorded clock, even if the activity happened at zero elapsed time.
    assert score["evidence"]["value_ranges"]["total_minutes"] == [0, 5 / 60]
    for test, count in [({"min_value": 1}, 0), ({"max_value": 1}, 1)]:
        filtered = run(
            sample(player_ids=[6], steps=[dict(stat="minutes", **test)], measures=["games"])
        )
        assert filtered["complete"] and filtered["group_count"] == count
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
    assert any("2025-26 Regular Season player period totals" in s for s in first["notes"])
    assert first["complete"] and first["rows"][0]["keys"]["player"] == 11
    assert first["rows"][0]["values"]["total_pts"] == 4
    # One attempt in game 2 and a made basket in game 1 guarantee at
    # least two attempts. Three attempts remain possible.
    fewest = stage | dict(rank=dict(column="total_pts", order="asc", top=1))
    guaranteed = run(fewest | dict(minimums=[minimum]))
    assert guaranteed["membership_complete"] and guaranteed["rows"][0]["rank"] == 1
    assert guaranteed["rows"][0]["keys"]["player"] == 1
    assert not guaranteed["complete"]
    open_result = run(fewest | dict(minimums=[minimum | dict(minimum=3)]))
    assert not open_result["membership_complete"]
    assert [r["keys"]["player"] for r in open_result["possible_entrants"]] == [1]
    present = run(sample(player_ids=[1], minimums=[minimum | dict(minimum=1)]))["rows"][0]
    assert present["values"]["total_pts"] == 2 and present["missing"] == ["fg_pct"]
    assert present["evidence"]["membership_complete"]
    assert present["values"]["fg_pct"] is None
    assert present["rate_inputs"]["fg_pct"] == (1, None)
    assert present["evidence"]["rate_ranges"]["fg_pct"] == [None, [2, 7]]
    # Twelve final attempts less six known makes in Q2–Q4, plus one
    # attempt the next day. A floor of seven can pass, eight cannot.
    assert present["evidence"]["value_ranges"]["fg_pct"] == [1 / 7, 1 / 2]
    maximum = run(fewest | dict(minimums=[minimum | dict(minimum=7)]))
    assert [r["keys"]["player"] for r in maximum["possible_entrants"]] == [1]
    impossible = run(fewest | dict(minimums=[minimum | dict(minimum=8)]))
    assert impossible["complete"] and not impossible["rows"]


def test_bounded_shooting_ties_follow_derived_cutoffs_and_both_directions(inputs):
    _, _, finals = inputs
    finals.loc[(finals.player_id == 1) & (finals.game_id == "0000000001"), "fga"] += 1
    base = sample(player_ids=[1, 11], measures=["fg_pct", "ts_pct", "total_fga"])
    # P11 has 2/4. P1 made one and has at least two attempts. A tie
    # is possible but P1 can never be strictly better.
    for order, leader, other in (("desc", 11, 1), ("asc", 1, 11)):
        ranked = run(base | dict(rank=dict(column="fg_pct", order=order, top=1)))
        (row,) = ranked["rows"]
        assert not ranked["membership_complete"] and not ranked["rank_complete"]
        assert row["keys"]["player"] == leader and row["rank"] == 1 and row["tied"] is None
        assert ranked["possible_entrants"][0]["keys"]["player"] == other
    derived = dict(
        name="adjusted",
        kind="derive",
        source="part",
        compute=[dict(id="scaled", op="product", args=["ts_pct", -2])],
        having=[dict(column="scaled", op="lt", value=-1)],
    )
    filtered = run(base, derived)
    assert filtered["complete"] and not filtered["rows"]
    derived["having"][0]["op"] = "le"
    tied = run(base, derived)
    assert not tied["complete"] and tied["possible_entrants"][0]["keys"]["player"] == 1
    derived["having"][0]["op"] = "ge"
    bounded = run(base, derived)["rows"][0]
    assert bounded["values"]["scaled"] is None and "scaled" in bounded["missing"]
    assert bounded["evidence"]["value_ranges"]["scaled"][0] == -1
    assert bounded["rate_inputs"]["ts_pct"] == (2, None)
    assert bounded["evidence"]["rate_ranges"]["ts_pct"] == [None, [4, 14]]

    # The known four attempts can be beaten, tied or missed. The
    # preview order based on the lower bounds is not a verified rank.
    for order in ("asc", "desc"):
        both = run(base | dict(rank=dict(column="total_fga", order=order, top=2)))
        assert both["membership_complete"] and not both["rank_complete"]
        for row in both["rows"]:
            assert row["rank"] is row["tied"] is None
            assert row["evidence"]["verified_rank"] is None
            assert row["evidence"]["rank_range"] == [1, 2]


def test_a_possible_zero_denominator_still_prevents_both_tests(inputs):
    _, _, finals = inputs
    finals.loc[(finals.player_id == 2) & (finals.game_id == "0000000001"), "fga"] = 1
    # P2 might have no attempts (undefined) or one miss (zero).
    base = sample(player_ids=[2], measures=["fg_pct"])
    for op in ("eq", "ne"):
        result = run(base | dict(having=[dict(column="fg_pct", op=op, value=0)]))
        assert not result["rows"]
    assert not run(base)["complete"]
    assert run(base)["rows"][0]["values"]["fg_pct"] is None


def test_signed_period_credits_and_game_wide_corrections_preserve_other_measures(inputs):
    _, _, finals = inputs
    first = (finals.player_id == 1) & (finals.game_id == "0000000001")
    finals.loc[first, "plus_minus"] += 2
    stage = sample(player_ids=[1], measures=["total_pts", "total_plus_minus"])
    (row,) = run(stage)["rows"]
    assert row["values"]["total_pts"] == 2
    assert row["values"]["total_plus_minus"] is None
    assert row["evidence"]["value_ranges"]["total_plus_minus"] == [-4, 2]
    result = run(stage | dict(having=[dict(column="total_plus_minus", op="lt", value=-4)]))
    assert result["complete"] and result["rows"] == []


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


def test_repeated_partitions_are_bounded_and_expansions_reject_before_join(inputs, monkeypatch):
    _, _, finals = inputs
    cache = evidence.PeriodCache()
    results = []
    for season in ("2023-24", "2024-25", "2025-26", "2023-24"):
        result = evidence.period_rows(
            finals, season, "Regular Season", "quarters", player=True, cache=cache
        )
        assert len(cache) <= 4
        results.append(result)
    for r in results[1:]:
        pd.testing.assert_frame_equal(r, results[0])
    assert cache.expanded == 4 * len(result)
    monkeypatch.setattr(evidence, "MAX_PERIOD_ROWS", cache.expanded)
    with pytest.raises(evidence.PeriodLimit, match="period records"):
        evidence.period_rows(finals, "2023-24", "Regular Season", "Q1", player=True, cache=cache)
    # A small independent request is unaffected.
    limited = evidence.period_rows(
        finals,
        "2023-24",
        "Regular Season",
        "Q1",
        player=True,
        player_ids=[1],
        cache=evidence.PeriodCache(),
    )
    assert limited.player_id.tolist() == [1, 1]


def test_compact_reader_checks_all_descriptors_integral_counts_and_scope(tmp_path, monkeypatch):
    from nbatools.data.schemas import PLAYER_GAME_PERIOD_REQUIRED_COLUMNS

    row = dict.fromkeys(PLAYER_GAME_PERIOD_REQUIRED_COLUMNS, 0)
    row.update(
        season="2025-26",
        season_type="Regular Season",
        game_id="0022500003",
        team_id=1,
        opponent_team_id=2,
        player_id=33,
        game_date="2025-10-23",
        period_family="quarter",
        period_value="1",
        source_start_period=1,
        source_end_period=1,
    )

    def read(*rows):
        f = tmp_path / "part.csv"
        pd.DataFrame(rows).to_csv(f, index=False)
        return evidence._compact_input(f, "2025-26", "Regular Season", True)

    frame = read(row)
    assert frame.period.item() == "Q1" and frame.game_id.item() == "0022500003"
    assert "player_name" not in frame and "usg_pct" not in frame
    for changes in [
        {"period_value": "4"},
        {"period_family": "half"},
        {"source_end_period": 2},
        {"season": "2024-25"},
    ]:
        with pytest.raises(ValueError):
            read(row | changes)
    with pytest.raises(ValueError, match="Duplicate"):
        read(row, row | dict(team_id=2))
    with pytest.raises(ValueError, match="inconsistent"):
        evidence._check_counts(read(row | dict(fga=1.5)))
    monkeypatch.setattr(evidence, "MAX_PARTITION_ROWS", 1)
    with pytest.raises(evidence.PeriodLimit):
        read(row, row | dict(player_id=34))


def _original(request, **kwargs):
    from nbatools.engine.models import PlayerGameRequest

    req = PlayerGameRequest(season="2025-26", season_type="Regular Season", period="Q1", **request)
    source = player_games.read_games(req, set(), period_cache=evidence.PeriodCache())
    return player_games._evaluate(req, source.season, **kwargs)


@pytest.mark.parametrize("direction", ["asc", "desc"])
@pytest.mark.parametrize("minimum", [1, 2, 3, 4, 7, 8])
def test_same_attempt_minimum_and_rank_on_either_route(inputs, direction, minimum):
    _, _, finals = inputs
    finals.loc[(finals.player_id == 1) & (finals.game_id == "0000000001"), "fga"] += 1
    # A confirmed 2/4, a disputed 1/(2..7) and a known zero-attempt player.
    ids = [1, 2, 11]
    original = _original(
        dict(
            player_ids=ids,
            metric="fg_pct",
            calculation="rate",
            min_attempts=minimum,
            rank=direction,
        )
    )
    stage = sample(
        player_ids=ids,
        measures=["fg_pct"],
        rank=dict(column="fg_pct", order=direction),
        minimums=[dict(stat="fga", by=["player"], minimum=minimum)],
    )
    study = run(stage)
    assert original.complete == study["complete"]
    assert original.rank_complete == study["rank_complete"]
    assert original.membership_complete == study["membership_complete"]
    assert original.additional_possible_groups == study["additional_possible_groups"]
    assert {r.player_id for r in original.rows} == (
        {1, 11} if minimum <= 2 else {11} if minimum <= 4 else set()
    )
    assert bool(original.possible_entrants) == (2 < minimum <= 7)
    for name in original.possible_entrants:
        assert any("Possible additions include" in note and name in note for note in original.notes)
    for row, named in zip(original.rows, study["rows"], strict=True):
        assert row.group == named["keys"]
        assert row.value == named["values"]["fg_pct"]
        assert (row.rank, row.tied) == (named["rank"], named["tied"])
        assert row.evidence.value_ranges == named["evidence"]["value_ranges"]
        assert row.evidence.rate_ranges == named["evidence"].get("rate_ranges", {})
        assert row.evidence.membership_complete == named["evidence"]["membership_complete"]
        assert row.evidence.rank_range == named["evidence"]["rank_range"]


@pytest.mark.parametrize(
    "stat,cutoff,expected",
    [
        ("fga", dict(min_value=1), 2),
        ("fga", dict(min_value=7), 0),
        ("fg_pct", dict(max_value=1), 2),
        ("fg_pct", dict(min_value=1, strict_min=True), 0),
        ("fg_pct", dict(min_value=0.2, max_value=0.3), None),
    ],
)
def test_credited_predicates_use_the_whole_interval_on_both_routes(inputs, stat, cutoff, expected):
    _, _, finals = inputs
    finals.loc[(finals.player_id == 1) & (finals.game_id == "0000000001"), "fga"] += 1
    scope = dict(player_ids=[1], steps=[dict(stat=stat, **cutoff)])
    original = _original(dict(**scope, metric="pts", calculation="count"))
    named = run(sample(**scope, measures=["games"]))
    assert original.complete == named["complete"] == (expected is not None)
    assert original.group_count == named["group_count"]
    if expected:
        assert original.rows[0].value == named["rows"][0]["values"]["games"] == expected
    else:
        assert not original.rows and not named["rows"]
        assert bool(original.possible_entrants) == (expected is None)


@pytest.mark.parametrize("groups", [(), ("outcome",), ("season", "venue")])
@pytest.mark.parametrize(
    "metric,calc,column", [("fg_pct", "rate", "fg_pct"), ("fga", "total", "total_fga")]
)
def test_constant_subject_does_not_change_period_evidence(inputs, groups, metric, calc, column):
    _, _, finals = inputs
    finals.loc[(finals.player_id == 1) & (finals.game_id == "0000000001"), "fga"] += 1
    scope = dict(player_ids=[1])
    original = _original(dict(**scope, group_by=groups or "all", metric=metric, calculation=calc))
    named = run(sample(**scope, by=["player", *groups], measures=[column]))
    assert original.complete == named["complete"] is False
    (old,) = original.rows
    (new,) = named["rows"]
    assert old.value is new["values"][column] is None
    assert old.group == {k: new["keys"][k] for k in groups}
    assert old.evidence.value_ranges == new["evidence"]["value_ranges"]
    assert old.evidence.rate_ranges == new["evidence"].get("rate_ranges", {})


def test_pooled_unresolved_period_rate_is_distinct_from_zero_volume(inputs):
    _, _, finals = inputs
    request = dict(metric="fg_pct", group_by="all", calculation="rate")
    empty = _original(dict(request, player_ids=[2, 3]))
    assert empty.complete and empty.rows[0].value is None
    assert empty.rows[0].sample.denominator == 0
    finals.loc[(finals.player_id == 1) & (finals.game_id == "0000000001"), "fga"] += 1
    with pytest.raises(CoverageGap, match="unresolved period credit"):
        _original(dict(request, player_ids=[1, 11]))


def test_period_rank_cutoff_includes_both_zeros_without_losing_the_old_cap(inputs):
    # Both players participated but neither scored in either first quarter.
    scope = dict(player_ids=[2, 12], metric="pts", calculation="total", rank="desc", limit=1)
    old = _original(scope)
    assert len(old.rows) == 1 and old.rows[0].tied == 2
    tied = _original(scope | dict(include_ties=True))
    assert tied.group_count == 2 and tied.rank_complete
    assert {r.player_id for r in tied.rows} == {2, 12}
    assert all(r.value == 0 and r.tied == 2 and r.rank == 1 for r in tied.rows)
    page = _original(scope | dict(include_ties=True), group_slice=slice(1, 2))
    assert len(page.rows) == 1 and page.rows[0].player_id == tied.rows[1].player_id


def test_period_leader_keeps_the_field_before_cutoff_and_page(inputs):
    scope = dict(metric="pts", calculation="average", rank="desc", limit=1, include_ties=True)
    full = _original(scope | dict(limit=100))
    assert full.complete and len(full.rows) > 1
    top = _original(scope, group_slice=slice(0, 1))
    assert top.qualified_group_count == len(full.rows)
    assert top.qualified_group_count > len(top.rows)
    assert _original(scope | dict(include_ties=False)).qualified_group_count is None


def test_period_field_uses_qualifications_and_never_guesses_unresolved_membership(inputs):
    scope = dict(
        player_ids=[1, 2, 11],
        metric="fg_pct",
        calculation="rate",
        rank="desc",
        limit=1,
        include_ties=True,
    )
    # The third qualifier has a known zero denominator and no rank.
    assert _original(scope).qualified_group_count == 3
    filtered = scope | dict(min_attempts=1)
    assert _original(filtered).qualified_group_count == 2
    _, _, finals = inputs
    finals.loc[(finals.player_id == 1) & (finals.game_id == "0000000001"), "fga"] += 1
    assert _original(scope | dict(min_attempts=3)).qualified_group_count is None
