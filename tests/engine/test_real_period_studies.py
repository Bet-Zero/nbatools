"""Derive qualifications, denominators and supporting IDs directly from the source CSVs."""

import csv
from collections import defaultdict
from fractions import Fraction

import pytest

from nbatools.data.player_games import CoverageGap
from nbatools.engine.page import Page, answer
from nbatools.interpretation import interpret

pytestmark = pytest.mark.needs_data
REG = "2024-25_regular_season"
POST = "2025-26_playoffs"
BOX = "minutes pts fgm fga fg3m fg3a ftm fta oreb dreb reb ast stl blk tov pf plus_minus".split()


def source(root, name, key=REG):
    with (root / "raw" / name / (key + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            row["game_id"] = row["game_id"].zfill(10)
            yield row


def plays(row):
    return any(float(row[k]) != 0 for k in BOX)


def total(rows, stat):
    return sum(int(float(r[stat])) for r in rows)


def side(r):
    return r["game_id"], r["team_id"]


def ordered(rows):
    return [
        r["game_id"]
        for r in sorted(rows, key=lambda r: (r["game_date"], r["game_id"]), reverse=True)
    ]


def stage(period, **kw):
    return (
        dict(
            kind="games",
            name="sample",
            period=period,
            season="2024-25",
            season_type="Regular Season",
            measures=["avg_pts", "total_pts", "fg_pct"],
        )
        | kw
    )


def query(*stages, **kw):
    return answer(Page(request=dict(version="2", stages=stages), **kw))


def test_bench_in_road_wins_and_complete_player_sample(restored_data):
    teams = {side(r): r for r in source(restored_data, "team_game_stats")}
    roles = {
        (side(r), r["player_id"]): r["starter_flag"]
        for r in source(restored_data, "player_game_starter_roles")
    }
    groups = defaultdict(list)
    for r in source(restored_data, "player_game_period_stats"):
        if r["period_value"] != "4" or not plays(r):
            continue
        g = teams[side(r)]
        if g["is_away"] == "1" and g["wl"] == "W" and roles[side(r), r["player_id"]] == "0":
            groups[int(r["player_id"])].append(r)
    expected = {k: Fraction(total(v, "pts"), len(v)) for k, v in groups.items() if len(v) >= 15}
    sample = stage(
        "Q4",
        steps=[dict(wl="W"), dict(venue="away"), dict(field="role", value="bench")],
        minimums=[dict(stat="games", by=["player"], minimum=15)],
        rank=dict(order="desc", column="avg_pts", top=5),
    )
    result = query(sample)
    assert result["complete"] and result["columns"]["avg_pts"]["unit"] == "PTS/Q"
    assert result["stages"][0]["excluded"]["minimum_or_keys"] == sum(
        len(v) for v in groups.values() if len(v) < 15
    )
    assert [r["keys"]["player"] for r in result["rows"]] == sorted(
        expected, key=expected.get, reverse=True
    )[:5]
    for i, row in enumerate(result["rows"]):
        pid = row["keys"]["player"]
        assert row["rank"] == i + 1 and row["values"]["avg_pts"] == float(expected[pid])
        assert row["values"]["games"] == len(groups[pid])
        assert row["rate_inputs"]["fg_pct"] == [total(groups[pid], k) for k in ("fgm", "fga")]
    records = query(sample, generation=restored_data.name, drill=0)["support"]["records"]
    player = result["rows"][0]["keys"]["player"]
    assert [r["game"]["game_id"] for r in records] == ordered(groups[player])
    assert all(
        r["game"]["stats"]["role"] == "bench" and r["game"]["stats"]["period"] == "Q4"
        for r in records
    )


def test_full_game_predicate_then_period_floor_then_calculated_cutoff(restored_data):
    players = {
        (r["game_id"], r["player_id"])
        for r in source(restored_data, "player_game_stats")
        if float(r["pts"]) >= 20
    }
    groups = defaultdict(list)
    for r in source(restored_data, "player_game_period_stats"):
        if r["period_value"] == "1" and (r["game_id"], r["player_id"]) in players and plays(r):
            groups[int(r["player_id"])].append(r)
    eligible = {
        pid: Fraction(total(rows, "pts"), len(rows))
        for pid, rows in groups.items()
        if len(rows) >= 20 and total(rows, "pts") >= 7 * len(rows)
    }
    assert len(eligible) == 29
    request, _ = interpret(
        "Top 3 players who averaged at least 7 points in the first quarter in "
        "2024-25 minimum 20 games include shooting percentages in games with 20+ points"
    )
    result = answer(Page(request=request))
    scores = sorted(eligible.values(), reverse=True)
    assert result["complete"] and result["group_count"] == 3
    for i, item in enumerate(result["rows"]):
        pid = item["keys"]["player"]
        assert eligible[pid] == scores[i]
        assert item["values"]["avg_pts"] == float(scores[i])
        assert item["values"]["games"] == len(groups[pid])
        for shot in ("fg", "fg3", "ft"):
            assert item["rate_inputs"][shot + "_pct"] == [
                total(groups[pid], shot + k) for k in ("m", "a")
            ]


def test_unlocated_attempt_cannot_reach_any_quarter_and_role_cutoff(restored_data):
    # Compute every peer group independently from the two seasons. For
    # the one discrepancy, try every count from zero to the entire final
    # volume in each quarter. None can change the top five.
    grouped = defaultdict(list)
    different = {}
    for season in (REG, "2025-26_regular_season"):
        roles = {
            (side(r), r["player_id"]): "starter" if r["starter_flag"] == "1" else "bench"
            for r in source(restored_data, "player_game_starter_roles", season)
        }
        final = {
            (side(r), r["player_id"]): int(r["fga"])
            for r in source(restored_data, "player_game_stats", season)
        }
        attempts = defaultdict(int)
        for r in source(restored_data, "player_game_period_stats", season):
            if r["period_family"] == "half":
                continue
            key = (side(r), r["player_id"])
            volume = int(float(r["fga"]))
            attempts[key] += volume
            if r["period_family"] == "quarter" and plays(r):
                made = 2 * int(float(r["fgm"])) + int(float(r["fg3m"]))
                group = ("Q" + r["period_value"], roles[key], int(r["player_id"]))
                grouped[group].append((key, made, volume))
        different.update({k: n for k, n in final.items() if attempts[k] != n})
    assert list(different.values()) == [8]
    expected = {}
    for replacement in range(9):
        by_peer = defaultdict(dict)
        for (period, role, pid), records in grouped.items():
            made = sum(n for _, n, _ in records)
            attempts = sum(replacement if g in different else a for g, _, a in records)
            if attempts >= 120:
                by_peer[period, role][pid] = Fraction(made, 2 * attempts)
        winners = {}
        for peer, scores in by_peer.items():
            cutoff = sorted(scores.values(), reverse=True)[4]
            for pid, value in scores.items():
                if value >= cutoff:
                    rank = 1 + sum(v > value for v in scores.values())
                    winners[(*peer, pid)] = value, rank
        assert not expected or expected == winners
        expected = winners
    by = ["player", "period", "role"]
    result = query(
        stage(
            "quarters",
            end_season="2025-26",
            by=by,
            measures=["total_pts", "fg_pct", "total_fga", "avg_reb", "efg_pct"],
            rank=dict(column="efg_pct", order="desc", within=["period", "role"], top=5),
            minimums=[dict(stat="fga", minimum=120, by=by)],
        ),
        page_size=50,
    )
    assert result["complete"] and not result["possible_entrants"]
    assert len(result["rows"]) == len(expected) == 40
    for row in result["rows"]:
        keys = row["keys"]
        group = keys["period"], keys["role"], keys["player"]
        value, rank = expected.pop(group)
        assert row["rank"] == rank and row["values"]["efg_pct"] == float(value)
        assert row["values"]["games"] == len(grouped[group])
        assert row["values"]["total_fga"] == sum(a for _, _, a in grouped[group])

    # The confirmed list does not make the individual rate exact.
    # In 0022500792 three Q2 makes and a missed three require four
    # attempts. Three makes outside Q2 leave at most five of the eight.
    ((_, player),) = different
    starts = grouped["Q2", "starter", int(player)]
    fixed = sum(a for key, _, a in starts if key not in different)
    adjusted = sum(n for _, n, _ in starts) / 2
    assert (fixed, adjusted) == (341, 181)
    personal = query(
        stage(
            "Q2",
            end_season="2025-26",
            player_ids=[int(player)],
            steps=[dict(field="role", value="starter")],
            measures=["efg_pct"],
            minimums=[dict(stat="fga", minimum=345, by=["player"])],
        ),
    )
    assert personal["membership_complete"] and not personal["complete"]
    (row,) = personal["rows"]
    assert row["values"]["efg_pct"] is None and row["values"]["games"] == len(starts)
    assert row["rate_inputs"]["efg_pct"] == [adjusted, None]
    assert row["evidence"]["rate_ranges"]["efg_pct"] == [None, [fixed + 4, fixed + 5]]
    assert row["evidence"]["value_ranges"]["efg_pct"] == [
        adjusted / (fixed + 5),
        adjusted / (fixed + 4),
    ]


def test_per_quarter_leaders_are_independent_of_table_order_and_page(restored_data):
    totals = defaultdict(int)
    ids = defaultdict(set)
    for game in source(restored_data, "team_game_period_stats"):
        if game["period_family"] != "quarter":
            continue
        key = "Q" + game["period_value"], int(game["team_id"])
        totals[key] += int(float(game["pts"]))
        ids[key].add(game["game_id"])
    assert len(totals) == 120 and all(len(games) == 82 for games in ids.values())
    leaders = {
        (period, tid): value / 82
        for (period, tid), value in totals.items()
        if value == max(n for (q, _), n in totals.items() if q == period)
    }
    top = [
        (period, tid)
        for (period, tid), value in totals.items()
        if sum(n > value for (q, _), n in totals.items() if q == period) < 3
    ]
    q, _ = interpret(
        "Which three teams scored the most points per game in each quarter in 2024–25?"
    )
    result = answer(Page(request=q, page_size=25))
    assert result["complete"] and result["group_count"] == len(top) == 12
    assert {(row["keys"]["period"], row["keys"]["team"]) for row in result["rows"]} == set(top)
    for start in (0, 4):
        small = answer(
            Page(
                request=q,
                page_size=2,
                offset=start,
                generation=restored_data.name,
                order_by="avg_pts",
            )
        )
        assert {
            (row["keys"]["period"], row["keys"]["team"]): row["values"]["avg_pts"]
            for row in small["leaders"]
            if row["rank"] == 1
        } == leaders
        assert len(small["leaders"]) == 4
        assert [row["values"]["avg_pts"] for row in small["rows"]] == sorted(
            totals[k] / 82 for k in top
        )[start : start + 2]


def test_final_winners_losing_q3_feed_fourth_quarter_effective_shooting(restored_data):
    teams = {side(r): r for r in source(restored_data, "team_game_stats")}
    q3 = {
        side(r): r
        for r in source(restored_data, "team_game_period_stats")
        if r["period_value"] == "3"
    }
    winners = defaultdict(list)
    for key, r in q3.items():
        if teams[key]["wl"] == "W" and float(r["pts"]) < float(
            q3[key[0], r["opponent_team_id"]]["pts"]
        ):
            winners[int(key[1])].append(r)
    eligible = {side(r) for rs in winners.values() for r in rs}
    grouped = defaultdict(list)
    for r in source(restored_data, "player_game_period_stats"):
        if r["period_value"] == "4" and side(r) in eligible and plays(r):
            grouped[int(r["player_id"])].append(r)
    expected = {
        pid: Fraction(2 * total(rows, "fgm") + total(rows, "fg3m"), 2 * total(rows, "fga"))
        for pid, rows in grouped.items()
        if total(rows, "fga") >= 35
    }
    first = stage(
        "Q3",
        subject="team",
        name="won",
        steps=[dict(wl="W"), dict(stat="margin", max_value=0, strict_max=True)],
        measures=["total_pts", "period_losses", "wins", "avg_margin", "avg_final_margin"],
    )
    leaders = query(first | dict(rank=dict(column="games", order="desc", top=5)))
    cutoff = sorted(map(len, winners.values()), reverse=True)[4]
    assert leaders["complete"] and len(leaders["rows"]) == 6
    assert {r["keys"]["team"] for r in leaders["rows"]} == {
        k for k, v in winners.items() if len(v) >= cutoff
    }
    for row in leaders["rows"]:
        selected = winners[row["keys"]["team"]]
        assert row["values"]["period_losses"] == row["values"]["wins"] == len(selected)
        assert row["rank"] == 1 + sum(len(v) > len(selected) for v in winners.values())
        assert row["values"]["total_pts"] == total(selected, "pts")
    first["by"] = ["team", "game"]
    second = stage(
        "Q4",
        member=dict(stage="won", on=dict(team="team", game="game")),
        measures=["efg_pct", "total_pts", "total_fga"],
        minimums=[dict(by=["player"], stat="fga", minimum=35)],
        rank=dict(column="efg_pct", order="desc", top=5),
    )
    result = query(first, second)
    assert result["complete"] and result["stages"][0]["groups"] == len(eligible)
    assert result["stages"][1]["inputs"] == len(expected)
    assert [r["keys"]["player"] for r in result["rows"]] == sorted(
        expected, key=expected.get, reverse=True
    )[:5]
    for row in result["rows"]:
        pid = row["keys"]["player"]
        rows = grouped[pid]
        assert row["values"]["efg_pct"] == float(expected[pid])
        assert row["values"]["total_pts"] == total(rows, "pts")
        assert row["rate_inputs"]["efg_pct"] == [
            total(rows, "fgm") + total(rows, "fg3m") / 2,
            total(rows, "fga"),
        ]
    inspected = query(first, second, generation=restored_data.name, drill=0)["support"]
    assert [r["game"]["game_id"] for r in inspected["records"]] == ordered(
        grouped[result["rows"][0]["keys"]["player"]]
    )
    for record in inspected["records"]:
        link = record["links"][0]["row"]
        assert link["keys"]["game"] == record["game"]["game_id"]
        assert link["values"]["avg_margin"] < 0 < link["values"]["avg_final_margin"]


def test_two_playoff_period_populations_and_paged_inspection(restored_data):
    data = defaultdict(lambda: [[], []])
    for r in source(restored_data, "player_game_period_stats", POST):
        if r["period_value"] in {"1", "4"} and plays(r):
            data[int(r["player_id"])][int(r["period_value"] == "4")].append(r)
    expected = {
        pid: Fraction(total(b, "pts"), len(b)) - Fraction(total(a, "pts"), len(a))
        for pid, (a, b) in data.items()
        if min(len(a), len(b)) >= 10
    }
    stages = [
        stage(
            code,
            name=name,
            season="2025-26",
            season_type="Playoffs",
            minimums=[dict(by=["player"], stat="games", minimum=10)],
        )
        for code, name in (("Q1", "early"), ("Q4", "late"))
    ]
    stages.append(
        dict(
            kind="match",
            name="change",
            left="early",
            right="late",
            on=["player"],
            compute=[dict(id="gain", op="difference", args=["late.avg_pts", "early.avg_pts"])],
            rank=dict(order="desc", column="gain", top=5),
        )
    )
    result = query(*stages)
    assert result["complete"]
    assert [r["keys"]["player"] for r in result["rows"]] == sorted(
        expected, key=expected.get, reverse=True
    )[:5]
    for row in result["rows"]:
        pid = row["keys"]["player"]
        assert row["values"]["gain"] == float(expected[pid])
        for i, name in enumerate(("early", "late")):
            assert row["values"][name + ".games"] == len(data[pid][i])
    page = dict(generation=restored_data.name, drill=0, page_size=13)
    selected = result["rows"][0]["keys"]["player"]
    records = []
    for offset in (0, 13):
        tab = query(*stages, offset=offset, **page)
        assert tab["has_more"] == (offset == 0)
        records.extend(tab["support"]["records"])
    for i, name in enumerate(("early", "late")):
        assert [r["game"]["game_id"] for r in records if r["stage"] == name] == ordered(
            data[selected][i]
        )


def test_missing_repeated_boxes_and_known_empty_are_different(restored_data):
    with pytest.raises(CoverageGap, match="No player period|No team period"):
        query(stage("Q4", season="2023-24"))
    with pytest.raises(CoverageGap, match="Conflicting or incomplete"):
        query(stage("Q1", season_type="Playoffs"))
    result = query(stage("OT", season="2025-26", season_type="Playoffs", player_ids=[203999]))
    assert result["complete"] and result["group_count"] == 0


def test_individual_credit_with_no_elapsed_time_preserves_only_established_measures(restored_data):
    result = query(
        stage(
            "OT",
            player_ids=[1626168],
            game_ids=["0022400143"],
            measures=["total_pts", "total_reb", "total_minutes", "fg_pct"],
        ),
        generation=restored_data.name,
        drill=0,
    )
    row = result["rows"][0]
    assert row["missing"] == ["total_minutes"] and row["values"]["total_reb"] == 1
    lower, upper = row["evidence"]["value_ranges"]["total_minutes"]
    assert lower == 0 and 0 < upper <= 5
    assert row["values"]["total_minutes"] is None
    assert row["values"]["games"] == 1 and row["values"]["fg_pct"] is None
    assert result["support"]["records"][0]["game"]["stats"]["overtimes"] >= 1


def test_observed_team_changes_feed_a_role_filtered_quarter_comparison(restored_data):
    # Derive the first *appearance* in another uniform from the game logs.
    logs = defaultdict(list)
    for r in source(restored_data, "player_game_stats"):
        if float(r["minutes"]) > 0:
            logs[int(r["player_id"])].append(r)
    changes = {}
    for pid, games in logs.items():
        games.sort(key=lambda r: (r["game_date"], r["game_id"]))
        for game in games[1:]:
            if game["team_id"] != games[0]["team_id"]:
                changes[pid] = game["game_date"]
                break
    starts = {
        (*side(r), r["player_id"])
        for r in source(restored_data, "player_game_starter_roles")
        if r["starter_flag"] == "1" and r["role_source_trusted"] == "1"
    }
    data = defaultdict(lambda: [[], []])
    for r in source(restored_data, "player_game_period_stats"):
        pid = int(r["player_id"])
        if (
            pid in changes
            and r["period_value"] == "3"
            and plays(r)
            and (*side(r), r["player_id"]) in starts
        ):
            data[pid][r["game_date"] >= changes[pid]].append(r)
    expected = {
        pid: Fraction(total(b, "pts"), len(b)) - Fraction(total(a, "pts"), len(a))
        for pid, (a, b) in data.items()
        if min(len(a), len(b)) >= 8
    }

    def segment(name, op):
        return stage(
            "Q3",
            name=name,
            steps=[dict(field="role", value="starter")],
            boundary=dict(stage="debut", on=dict(player="player"), column="first_change", op=op),
            measures=["avg_pts", "total_pts", "fg_pct", "total_fga"],
            minimums=[dict(stat="games", minimum=8, by=["player"])],
        )

    steps = [
        stage(None, name="move", window=dict(mode="after_move", size=1), measures=["games"]),
        dict(
            kind="summary",
            name="debut",
            source="move",
            by=["player"],
            metrics=[dict(id="first_change", op="min", column="first_date")],
        ),
        segment("prior", "lt"),
        segment("later", "ge"),
        dict(
            kind="match",
            name="change",
            left="prior",
            right="later",
            on=["player"],
            compute=[dict(id="gain", op="difference", args=["later.avg_pts", "prior.avg_pts"])],
            rank=dict(column="gain", order="desc"),
        ),
    ]
    result = query(*steps)
    assert result["complete"] and result["group_count"] == len(expected) == 17
    # Derive the same first appearance boundary and per-side floor from prose.
    translated, _ = interpret(
        "Top starters by Q3 PPG change before and after switching teams in 2024-25, minimum 8 games"
    )
    from_text = answer(Page(request=translated, page_size=5))
    assert from_text["group_count"] == len(expected) and from_text["complete"]
    assert [r["keys"]["player"] for r in from_text["rows"]] == sorted(
        expected, key=expected.get, reverse=True
    )[:5]
    for r in from_text["rows"]:
        assert r["values"]["difference"] == float(expected[r["keys"]["player"]])

    assert [r["keys"]["player"] for r in result["rows"]] == sorted(
        expected, key=expected.get, reverse=True
    )
    for row in result["rows"]:
        pid = row["keys"]["player"]
        assert row["values"]["gain"] == float(expected[pid])
        for name, rows in zip(("prior", "later"), data[pid], strict=True):
            assert row["context"][name + ".boundary_date"] == changes[pid]
            assert row["values"][name + ".games"] == len(rows)
            assert row["rate_inputs"][name + ".fg_pct"] == [total(rows, "fgm"), total(rows, "fga")]
    leader = result["rows"][0]["keys"]["player"]
    records = query(*steps, generation=restored_data.name, drill=0, page_size=50)["support"][
        "records"
    ]
    for key, rows in zip(("prior", "later"), data[leader], strict=True):
        group = [r for r in records if r["stage"] == key]
        assert [r["game"]["game_id"] for r in group] == ordered(rows)
        assert {r["links"][0]["row"]["values"]["first_change"] for r in group} == {changes[leader]}
        assert {r["game"]["team_id"] for r in group} == {int(r["team_id"]) for r in rows}
        assert all(r["game"]["stats"]["role"] == "starter" for r in group)


def test_single_stat_and_study_preserve_the_same_q2_facts(restored_data):
    reg = "2025-26_regular_season"
    houston, jabari, game = 1610612745, 1631095, "0022500792"
    boxes = [
        r
        for r in source(restored_data, "player_game_period_stats", reg)
        if int(r["team_id"]) == houston and r["period_family"] == "quarter"
    ]
    player = [r for r in boxes if int(r["player_id"]) == jabari]
    finals = [
        r
        for r in source(restored_data, "player_game_stats", reg)
        if r["game_id"] == game and int(r["team_id"]) == houston
    ]
    final = next(r for r in finals if int(r["player_id"]) == jabari)
    team = next(
        r
        for r in source(restored_data, "team_game_stats", reg)
        if r["game_id"] == game and int(r["team_id"]) == houston
    )
    # Independently distribute the unlocated two-point misses among
    # quarters. No other Houston player has a discrepancy in this game.
    for row in finals:
        volume = total(
            [r for r in boxes if r["game_id"] == game and r["player_id"] == row["player_id"]], "fga"
        )
        assert volume - int(row["fga"]) == int(int(row["player_id"]) == jabari)
    assert total(finals, "fga") == int(team["fga"])
    remaining = int(final["fga"]) - int(final["fgm"]) - int(final["fg3a"]) + int(final["fg3m"])
    assert remaining == 1
    q2 = [r for r in player if r["period_value"] == "2"]
    disputed = next(r for r in q2 if r["game_id"] == game)
    fixed = int(float(disputed["fgm"]) + float(disputed["fg3a"]) - float(disputed["fg3m"]))
    assert fixed == 4
    made = total(q2, "fgm")
    low = total([r for r in q2 if r["game_id"] != game], "fga") + fixed
    others = total(
        [r for r in boxes if r["period_value"] == "2" and int(r["player_id"]) != jabari], "fga"
    )
    assert (made, low, others + low) == (113, 252, 1837)
    for subject, text, ids, col, bounds in [
        (
            "player",
            "Jabari Smith Jr. second quarter field goal percentage",
            dict(player_ids=[jabari]),
            "fg_pct",
            [made / (low + remaining), made / low],
        ),
        (
            "team",
            "Houston second quarter field goal attempts",
            dict(team_ids=[houston]),
            "avg_fga",
            [(others + low) / 82, (others + low + remaining) / 82],
        ),
    ]:
        req, _ = interpret(text + " in 2025-26")
        scope = stage("Q2", subject=subject, season="2025-26", measures=[col], **ids)
        direct = answer(Page(request=req))
        named = query(scope)
        assert not direct["complete"] and not named["complete"]
        assert direct["membership_complete"] and named["membership_complete"]
        a, b = direct["rows"][0], named["rows"][0]
        assert a["value"] is None and b["values"][col] is None
        assert a["evidence"]["value_ranges"][col] == b["evidence"]["value_ranges"][col] == bounds
        if subject == "player":
            assert a["sample"]["numerator"] == made and a["sample"]["denominator"] is None
            assert (
                a["evidence"]["rate_ranges"]
                == b["evidence"]["rate_ranges"]
                == {col: [None, [low, low + remaining]]}
            )
        else:
            expected = [others + low, others + low + remaining]
            assert a["sample"]["total"] is None
            assert a["evidence"]["value_ranges"]["total_fga"] == expected
            total_row = query(scope | dict(measures=["total_fga"]))["rows"][0]
            assert total_row["evidence"]["value_ranges"]["total_fga"] == expected
        log = dict(drill=0, generation=restored_data.name)
        legacy = answer(Page(request=direct["request"] | dict(game_ids=[game]), **log))
        result = query(scope | dict(game_ids=[game]), **log)
        record = legacy["rows"][0]["value"][0]
        supporting = result["support"]["records"][0]["game"]
        assert record["game_id"] == supporting["game_id"] == game
        assert record["stats"] == supporting["stats"]
        stats = record["stats"]
        assert stats["fga"] is None
        assert [stats["fga_min"], stats["fga_max"]] == ([4, 5] if subject == "player" else [21, 22])


def test_regulation_shooting_in_wins_through_a_full_game_milestone(restored_data):
    """Use final boxes for the milestone and outcome, then count only Q4 attempts."""
    season = "2025-26"
    key = season + "_regular_season"
    made = defaultdict(int)
    dates = {}
    for row in sorted(
        source(restored_data, "player_game_stats", key), key=lambda r: r["game_date"]
    ):
        pid = int(row["player_id"])
        made[pid] += int(row["fgm"])
        if made[pid] >= 200:
            dates.setdefault(pid, row["game_date"])
    wins = {side(r) for r in source(restored_data, "team_game_stats", key) if r["wl"] == "W"}
    boxes = defaultdict(list)
    for row in source(restored_data, "player_game_period_stats", key):
        pid = int(row["player_id"])
        if (
            row["period_family"] == "quarter"
            and row["period_value"] == "4"
            and side(row) in wins
            and pid in dates
            and row["game_date"] <= dates[pid]
            and plays(row)
        ):
            boxes[pid].append(row)
    rates = {
        pid: Fraction(total(rows, "fgm"), total(rows, "fga"))
        for pid, rows in boxes.items()
        if total(rows, "fga") >= 30
    }
    positions = {pid: 1 + sum(x > rate for x in rates.values()) for pid, rate in rates.items()}
    steps = [
        stage(
            None,
            name="made",
            season=season,
            measures=["total_fgm"],
            window=dict(mode="running"),
            having=[dict(column="total_fgm", op="ge", value=200)],
            rank=dict(column="last_date", order="asc", within=["player"], top=1),
        ),
        dict(
            kind="summary",
            name="threshold",
            source="made",
            by=["player"],
            metrics=[dict(id="day", op="min", column="last_date")],
        ),
        stage(
            "Q4",
            season=season,
            steps=[dict(wl="W")],
            boundary=dict(stage="threshold", column="day", op="le", on={"player": "player"}),
            minimums=[dict(by=["player"], stat="fga", minimum=30)],
            rank=dict(column="fg_pct", order="desc", top=7),
        ),
    ]
    result = query(*steps)
    assert result["complete"]
    assert {r["keys"]["player"]: r["rank"] for r in result["rows"]} == {
        p: rank for p, rank in positions.items() if rank <= 7
    }
    for row in result["rows"]:
        pid = row["keys"]["player"]
        assert row["values"]["fg_pct"] == float(rates[pid])
        assert row["values"]["games"] == len(boxes[pid])
        assert row["values"]["total_pts"] == total(boxes[pid], "pts")
        assert row["rate_inputs"]["fg_pct"] == [total(boxes[pid], k) for k in ("fgm", "fga")]
    leader = result["rows"][0]["keys"]["player"]
    records = query(*steps, generation=restored_data.name, drill=0, page_size=50)["support"][
        "records"
    ]
    assert [r["game"]["game_id"] for r in records] == ordered(boxes[leader])
    assert {r["links"][0]["row"]["values"]["day"] for r in records} == {dates[leader]}


def test_final_win_after_losing_q3_sorted_by_q4_participation_across_pages(restored_data):
    """A display sort is independent of the requested eFG% rank and of its denominator."""
    key = "2025-26_regular_season"
    wins = {side(r) for r in source(restored_data, "team_game_stats", key) if r["wl"] == "W"}
    q3 = {
        side(r): r
        for r in source(restored_data, "team_game_period_stats", key)
        if r["period_value"] == "3"
    }
    lost = {
        s
        for s, row in q3.items()
        if float(row["pts"]) < float(q3[s[0], row["opponent_team_id"]]["pts"])
    }
    by_player = defaultdict(list)
    for r in source(restored_data, "player_game_period_stats", key):
        if r["period_value"] == "4" and side(r) in wins and side(r) in lost and plays(r):
            by_player[int(r["player_id"])].append(r)
    rates = {
        pid: Fraction(2 * total(rows, "fgm") + total(rows, "fg3m"), 2 * total(rows, "fga"))
        for pid, rows in by_player.items()
        if total(rows, "fga") >= 40
    }
    question = "Q4 eFG% in wins after losing Q3 minimum 40 attempts in 2025-26"
    request, _ = interpret(question)
    base = Page(request=request, generation=restored_data.name, page_size=25, order_by="-games")
    displayed = []
    originals = sorted(rates, key=lambda p: (-rates[p], p))
    expected = sorted(originals, key=lambda pid: -len(by_player[pid]))
    for start in range(0, len(expected), 25):
        result = answer(base.model_copy(update={"offset": start}))
        assert result["complete"] and result["group_count"] == len(expected)
        assert result["leaders"][0]["keys"]["player"] == originals[0]
        displayed.extend(result["rows"])
    assert [r["keys"]["player"] for r in displayed] == expected
    for r in displayed:
        pid = r["keys"]["player"]
        assert r["values"]["games"] == len(by_player[pid])
        assert r["values"]["efg_pct"] == float(rates[pid])
        assert r["rank"] == 1 + sum(x > rates[pid] for x in rates.values())
        assert r["drill_index"] == originals.index(pid)
    chosen = displayed[25]
    inspected = answer(
        Page(request=request, generation=restored_data.name, drill=chosen["drill_index"])
    )
    assert [r["game"]["game_id"] for r in inspected["support"]["records"]] == ordered(
        by_player[expected[25]]
    )
