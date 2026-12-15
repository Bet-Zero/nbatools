"""Reproducibility of the offline action inputs, before any product calculation."""

import csv
import io
from collections import Counter

import pytest

from tools import review_actions as review


def test_original_action_identities_and_unchanged_scoring_facts():
    inputs, _ = review.checked_inputs()
    counts = Counter()
    for gid, content in inputs.items():
        rows = list(csv.DictReader(io.StringIO(content.decode())))
        assert len(rows) == review.EVENT_ROWS[gid]
        assert {r["gameId"].zfill(10) for r in rows} == {gid}
        for name in ("actionNumber", "orderNumber"):
            assert len({int(r[name]) for r in rows}) == len(rows)
        home = away = 0
        for r in sorted(rows, key=lambda row: int(row["orderNumber"])):
            now = int(r["scoreHome"]), int(r["scoreAway"])
            made = r["shotResult"] == "Made"
            assert sum(now) - home - away == made * {"2pt": 2, "3pt": 3, "freethrow": 1}.get(
                r["actionType"], 0
            )
            mins, sec = r["clock"][2:-1].split("M")
            late = int(r["period"]) >= 4 and 60 * int(mins) + float(sec) <= 300
            if late:
                counts["changed"] += (abs(home - away) <= 5) != (abs(now[0] - now[1]) <= 5)
            if late and abs(home - away) <= 5:
                counts["eligible"] += 1
                counts["points"] += sum(now) - home - away
                counts["team"] += bool(int(r["teamId"] or 0))
                counts["player"] += bool(int(r["personId"]))
                if r["isFieldGoal"] == "1":
                    counts["fga"] += 1
                    counts["fgm"] += made
                if r["actionType"] == "freethrow":
                    counts["fta"] += 1
                    counts["ftm"] += made
            home, away = now
            if r["isFieldGoal"] == "1":
                counts["shots"] += 1
                counts["assists"] += bool(r["assistPersonId"])
                if r["area"] in {"Left Corner 3", "Right Corner 3"}:
                    counts["corner"] += 1
                    counts["made"] += made
                    counts["assisted"] += bool(r["assistPersonId"])
    assert counts == dict(
        shots=536,
        assists=143,
        corner=77,
        made=33,
        assisted=32,
        changed=7,
        eligible=174,
        team=170,
        player=152,
        points=57,
        fgm=21,
        fga=58,
        ftm=8,
        fta=9,
    )


def test_replay_rejects_altered_capture_before_staging(tmp_path, monkeypatch):
    src = review.FACTS / f"{next(iter(review.PINS))}-cdn.csv"
    (tmp_path / src.name).write_bytes(src.read_bytes().replace(b"22500003", b"22500002", 1))
    monkeypatch.setattr(review, "FACTS", tmp_path)
    with pytest.raises(ValueError, match="Changed action facts"):
        review.checked_inputs()
