"""Enumerate assignments with lists and fractions independently of NBA Tools."""

import itertools
import operator
import random
import sys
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


def verify(count):
    rng = random.Random(25617)
    histories = seen = 0
    for index in range(count):
        results, rows = _experiment(rng, index)
        histories += results
        seen += rows
    return histories, seen


def test_disputed_milestone_histories():
    histories, rows = verify(30)
    assert histories > 1000 and rows > 5


if __name__ == "__main__":
    print("Histories and displayed rows checked", verify(int(sys.argv[1])))
