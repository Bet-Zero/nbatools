"""Enumerate assignments with lists and fractions independently of NBA Tools."""

import itertools
import operator
import random
import sys
from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction as F

import pandas as pd
import pytest
from test_studies import _crossing, boxes, run

from nbatools.engine.study.result import render


def when(j):
    return date(2024, 1, 1) + timedelta(days=j)


def _experiment(rng, index):
    n = rng.randint(5, 11)
    subjects = range(1, 1 + rng.randint(1, 4))
    scope = "pts" if index % 2 == 0 else "reb"
    crossing = rng.choice(["gt", "ge"])
    bound = rng.choice(["gt", "ge", "lt", "le"])
    op2 = {"gt": "le", "ge": "lt", "lt": "ge", "le": "gt"}[bound]
    match = index % 3 == 0
    sort = rng.choice(["asc", "desc"])
    top = rng.randint(1, 3)
    floor = rng.randint(1, 3)
    threshold = rng.randint(4, n * 12)
    test = rng.choice([0, 0, 1, 2])
    comp = rng.choice(["gt", "ge", "lt", "le", "eq", "ne"])
    limit = rng.randint(-5 if match else 0, 15)
    xcol = "diff" if match else rng.choice(["avg_pts", "total_pts", "games"])
    compare = getattr(operator, comp)
    frames = []
    endpoints = {}
    all_games = {}
    missed = 0
    starter = rng.choice([0, 0, 1])
    for pid in subjects:
        pts = [rng.randint(0, 25) for _ in range(n)]
        reb = [rng.randint(0, 15) for _ in range(n)]
        missing = rng.sample(range(n), rng.randint(0, min(n - 2, 5, max(0, 11 - missed))))
        if pid == 1 and not missing:
            missing = [rng.randrange(n)]
        missed += len(missing)
        frame = boxes(pid, pts, reb=reb)
        frame.loc[missing, "participation"] = "unknown"
        frames.append(frame)

        def sample(indices):
            if len(indices) < floor:
                return None
            total = sum(pts[i] for i in indices)
            return dict(
                games=len(indices),
                avg_pts=F(total, len(indices)),
                total_pts=total,
                first_date=when(indices[0]).isoformat(),
                last_date=when(indices[-1]).isoformat(),
            )

        cases = []
        all_games[pid] = []
        for pick in itertools.product((0, 1), repeat=len(missing)):
            absent = {day for day, ok in zip(missing, pick, strict=True) if not ok}
            games = [i for i in range(n) if i not in absent]
            m = 0
            day = None
            for i in games:
                m += (pts if scope == "pts" else reb)[i]
                if getattr(operator, crossing)(m, threshold):
                    day = i
                    break
            val = None
            subset = []
            if day is not None:
                subset = [
                    i for i in games if getattr(operator, bound)(i, day) and pts[i] >= starter
                ]
                val = sample(subset)
                if match and val:
                    other = sample(
                        [i for i in games if getattr(operator, op2)(i, day) and pts[i] >= starter]
                    )
                    if not other:
                        val = None
                    else:
                        val = (
                            {"a." + k: v for k, v in val.items()}
                            | {"b." + k: v for k, v in other.items()}
                            | dict(diff=val["avg_pts"] - other["avg_pts"])
                        )
                if test and val and not compare(val[xcol], limit):
                    val = None
            cases.append(val)
            all_games[pid].append([str(i + 1).zfill(10) for i in reversed(subset)])
        endpoints[pid] = cases
    worlds = list(itertools.product(*endpoints.values()))

    def ranks(world):
        winners = {}
        for pid, r in enumerate(world, 1):
            if r is not None:
                a = r[xcol]
                rank = 1 + sum(
                    (v[xcol] > a if sort == "desc" else v[xcol] < a) for v in world if v is not None
                )
                ties = sum(v[xcol] == a for v in world if v is not None)
                if rank <= top:
                    winners[pid] = (r, rank, ties)
        return winners

    actual = [ranks(w) for w in worlds]
    first, dates, one = _crossing(threshold, bound)
    first.update(
        measures=["total_" + scope],
        having=[dict(column="total_" + scope, op=crossing, value=threshold)],
    )
    one.update(
        name="a",
        measures=["avg_pts", "total_pts"],
        minimums=[dict(stat="games", by=["player"], minimum=floor)],
        steps=[dict(stat="pts", min_value=starter)],
    )
    stages = [first, dates, one]
    if match:
        two = one | dict(name="b", boundary=one["boundary"] | dict(op=op2))
        stages.extend(
            [
                two,
                dict(
                    kind="match",
                    name="scores",
                    mode="pair",
                    on=["player"],
                    left="a",
                    right="b",
                    compute=[dict(id="diff", op="difference", args=["a.avg_pts", "b.avg_pts"])],
                ),
            ]
        )
    if test:
        stages[-1]["having"] = [dict(column=xcol, op=comp, value=limit)]
    stages[-1]["rank"] = dict(column=xcol, order=sort, top=top)
    board = stages[-1]["name"]
    # On half the trials use the cutoff as an input, including ties and
    # competitors whose own scores don't depend on any disputed appearance.
    if index % 4 in (1, 2):
        stages.append(
            dict(
                kind="summary",
                name="winners",
                by=[],
                source=board,
                metrics=[
                    dict(id="size", op="count"),
                    dict(id="best", op="max" if sort == "desc" else "min", column=xcol),
                ],
            )
        )
    with pytest.MonkeyPatch.context() as mp:
        study = run(mp, pd.concat(frames), *stages)
    if stages[-1]["name"] == "winners":
        winners = render(study, generation="test")
        assert bool(winners["rows"]) == bool(actual[0])
        assert winners["membership_complete"] == (all(actual) or not any(actual))
        if actual[0]:
            (row,) = winners["rows"]
            for key, expected in (
                ("size", {len(w) for w in actual if w}),
                (
                    "best",
                    {
                        float(score[xcol])
                        for w in actual
                        for score, rank, _ in w.values()
                        if rank == 1
                    },
                ),
            ):
                if len(expected) == 1:
                    assert {row["values"][key]} == expected
                else:
                    assert row["values"][key] is None
                    assert row["evidence"]["value_ranges"][key] == [min(expected), max(expected)]
    resp = render(study, generation="test", view=board)
    rows = {r["keys"]["player"]: r for r in resp["rows"]}
    union = set().union(*(set(w) for w in actual))
    fixed = set.intersection(*(set(w) for w in actual))
    assert set(rows) == set(actual[0]), ("display", set(rows), set(actual[0]))
    assert set(rows) | {r["keys"]["player"] for r in resp["possible_entrants"]} == union, (
        "possible",
        union,
    )
    assert resp["membership_complete"] == (union == fixed), ("membership", union, fixed)
    for i, (pid, r) in enumerate(rows.items()):
        choices = [w[pid] for w in actual if pid in w]
        e = r["evidence"]
        assert e["membership_complete"] == (pid in fixed), ("presence", pid)
        for key, num in [("rank", 1), ("tied", 2)]:
            vals = {c[num] for c in choices}
            if r[key] is not None:
                assert vals == {r[key]} and pid in fixed, (key, vals)
            if key == "rank" and pid in fixed and len(vals) == 1:
                assert r[key] is not None, ("conservative", key, vals)
        for k, v in r["values"].items():
            possible = {
                float(c[0][k]) if not isinstance(c[0][k], str) else c[0][k] for c in choices
            }
            if len(possible) == 1:
                assert {v} == possible, ("hidden", pid, k, v, possible)
            else:
                assert v is None and e["value_ranges"][k] == [min(possible), max(possible)], (
                    "range",
                    pid,
                    k,
                    v,
                    possible,
                    e["value_ranges"].get(k),
                )
        if not match:
            support = render(study, generation="test", view=board, drill=i)["support"]
            assert [a["game"]["game_id"] for a in support["records"]] == all_games[pid][0]

    return len(actual), len(rows)


def _shooting(rng, index):
    """Rank the same player's venue splits or different players at one venue."""
    n = rng.randint(5, 11)
    side = rng.choice(["ge", "gt", "le", "lt"])
    threshold = rng.randint(1, 35)
    crossing = rng.choice(["ge", "gt"])
    top = rng.randint(1, 4)
    order = rng.choice(["asc", "desc"])
    split = index % 3 > 0
    within = rng.choice(["venue", "player", ""]) if split else ""
    by = ["player", "venue"] if split else ["player"]
    minimum = rng.choice([0, 1, 2, 3, 6, 8])
    stat = rng.choice(["fg_pct", "efg_pct"])
    limit = rng.choice([None, None, None, 0.25, 0.5, 0.75])
    how = rng.choice(["gt", "le", "ge", "ne", "lt"])
    frames = []
    outcomes = []
    for pid in range(1, rng.randint(3, 5)):
        venue = [rng.choice(["home", "away"]) for _ in range(n)]
        fga = [rng.randrange(6) for _ in range(n)]
        fgm = [rng.randint(0, a) for a in fga]
        fg3 = [rng.randint(0, a) for a in fgm]
        pts = [2 * a + b for a, b in zip(fgm, fg3, strict=True)]
        frame = boxes(pid, pts, venue=venue, fgm=fgm, fga=fga, fg3m=fg3, fg3a=fg3)
        missing = rng.sample(range(n), rng.randint(1, 2))
        frame.loc[missing, "participation"] = "unknown"
        frames.append(frame)
        local = []
        for picks in itertools.product((0, 1), repeat=len(missing)):
            absent = {i for i, use in zip(missing, picks, strict=True) if not use}
            present = [i for i in range(n) if i not in absent]
            reached = next(
                (
                    i
                    for i in present
                    if getattr(operator, crossing)(
                        sum(pts[k] for k in present if k <= i), threshold
                    )
                ),
                None,
            )
            groups = defaultdict(list)
            if reached is not None:
                for i in present:
                    if getattr(operator, side)(i, reached):
                        groups[pid, venue[i] if split else ""].append(i)
            options = {}
            for key, ids in groups.items():
                attempts = sum(fga[i] for i in ids)
                if not attempts or attempts < minimum:
                    continue
                made = sum(fgm[i] for i in ids)
                if stat == "efg_pct":
                    made += F(sum(fg3[i] for i in ids), 2)
                rate = F(made, attempts)
                if limit is None or getattr(operator, how)(rate, limit):
                    options[key] = dict(
                        games=len(ids), made=made, total_fga=attempts, rate=rate, ids=ids
                    )
            local.append(options)
        outcomes.append(local)

    def peer(key):
        return key[0] if within == "player" else key[1] if within == "venue" else None

    boards = []
    for world in itertools.product(*outcomes):
        eligible = {key: v for d in world for key, v in d.items()}
        board = {}
        for key, values in eligible.items():
            rivals = [v["rate"] for k, v in eligible.items() if peer(k) == peer(key)]
            rate = values["rate"]
            position = 1 + sum(v > rate if order == "desc" else v < rate for v in rivals)
            if position <= top:
                board[key] = values | {stat: rate, "rank": position, "tied": rivals.count(rate)}
        boards.append(board)

    first, dates, last = _crossing(threshold, side)
    first["having"][0]["op"] = crossing
    last.update(
        by=by,
        measures=[stat, "total_fga"],
        rank=dict(column=stat, order=order, top=top, within=[within] if within else []),
    )
    if minimum:
        last["minimums"] = [dict(by=by, stat="fga", minimum=minimum)]
    if limit is not None:
        last["having"] = [dict(column=stat, op=how, value=limit)]
    with pytest.MonkeyPatch.context() as patch:
        study = run(patch, pd.concat(frames), first, dates, last)
    result = render(study, generation="test")
    rows = {(r["keys"]["player"], r["keys"].get("venue", "")): r for r in result["rows"]}
    possible = set().union(*boards)
    always = set.intersection(*(set(b) for b in boards))
    assert set(rows) == set(boards[0])
    assert result["additional_possible_groups"] == len(possible - rows.keys())
    assert result["membership_complete"] == (possible == always)
    for i, (key, row) in enumerate(rows.items()):
        options = [b[key] for b in boards if key in b]
        evidence = row["evidence"]
        assert evidence["membership_complete"] == (key in always)
        for col in ("rank", "tied"):
            values = {o[col] for o in options}
            if row[col] is not None:
                assert values == {row[col]} and key in always
            if key in always and len(values) == 1 and (col == "rank" or row["rank"] is not None):
                assert row[col] is not None
            assert evidence["verified_" + col] == boards[0][key][col]
        for col in ("games", stat, "total_fga"):
            values = {float(o[col]) for o in options}
            if len(values) == 1:
                assert values == {row["values"][col]}
            else:
                assert row["values"][col] is None
                assert evidence["value_ranges"][col] == [min(values), max(values)]
        for j, col in enumerate(("made", "total_fga")):
            values = {float(o[col]) for o in options}
            if len(values) == 1:
                assert values == {row["rate_inputs"][stat][j]}
            else:
                assert row["rate_inputs"][stat][j] is None
                assert evidence["rate_ranges"][stat][j] == [min(values), max(values)]
        records = render(study, generation="test", drill=i)["support"]["records"]
        assert [int(r["game"]["game_id"]) - 1 for r in records] == boards[0][key]["ids"][::-1]
    return len(boards), len(rows)


def verify(count, shooting=False):
    rng = random.Random(24686 if shooting else 25617)
    experiment = _shooting if shooting else _experiment
    histories = seen = 0
    for index in range(count):
        results, rows = experiment(rng, index)
        histories += results
        seen += rows
    return histories, seen


def test_disputed_milestone_histories():
    histories, rows = verify(30)
    assert histories > 1000 and rows > 5


def test_shooting_splits_after_disputed_milestones():
    histories, rows = verify(20, shooting=True)
    assert histories > 100 and rows > 5


if __name__ == "__main__":
    print("Histories and displayed rows checked", verify(int(sys.argv[1])))
    if len(sys.argv) > 2:
        print("Shooting histories and rows checked", verify(int(sys.argv[2]), shooting=True))
