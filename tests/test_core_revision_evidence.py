"""Source revisions remain visible across batch boundaries."""

import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from tools.core_revision_evidence import (
    _retained_game_evidence,
    plan_period_refresh,
    reconcile_core_revisions,
)
from tools.readiness_refresh import PERIOD_EVIDENCE_ENDPOINTS, SourceCache, git_blob


@pytest.mark.parametrize("wrong_side", [False, True])
def test_event_counts_bind_positive_actors_to_exact_sides(tmp_path, wrong_side):
    archive = (
        Path(__file__).resolve().parents[1]
        / "working/nba-tools-completion-program/source-evidence"
        / "w9-current-281-20261129/cloud-batch-303-20261202/originals.zip"
    )
    game_id, revision = "0022600312", "a" * 40
    with ZipFile(archive) as zipped:
        prefix = f"period-evidence/{game_id}"
        whole = zipped.read(f"{prefix}/boxscoretraditionalv3.json")
        pbp = zipped.read(f"{prefix}/playbyplayv3.json")
    box = json.loads(whole)["boxScoreTraditional"]
    official_final = {
        side: {"teamId": box[side]["teamId"], "score": box[side]["statistics"]["points"]}
        for side in ("homeTeam", "awayTeam")
    }
    if wrong_side:
        events = json.loads(pbp)
        action = next(
            row
            for row in events["game"]["actions"]
            if row["actionType"] == "Turnover" and row["personId"] > 0
        )
        action["teamId"] = next(
            value["teamId"]
            for value in official_final.values()
            if value["teamId"] != action["teamId"]
        )
        pbp = json.dumps(events).encode()
    cache = SourceCache(tmp_path)
    inventory = {"revision": revision, "entries": {}}
    for endpoint, raw in (("boxscoretraditionalv3", whole), ("playbyplayv3", pbp)):
        path = f"nba_stats/json/{endpoint}/2027/{game_id}.json"
        blob = git_blob(raw)
        cache.import_mirror(raw, path=path, blob=blob, revision=revision, provenance={})
        inventory["entries"][endpoint] = [{"path": path, "sha": blob}]
    proof, _, _, credits = _retained_game_evidence(cache, inventory, official_final, game_id)
    if wrong_side:
        assert credits is None
        assert (
            proof["play_by_play_error"]
            == "Event count actor does not bind an exact whole-game side"
        )
    else:
        assert credits and "play_by_play_error" not in proof


def test_reconciliation_carries_changes_and_keeps_field_bases_distinct(tmp_path, monkeypatch):
    game_id, revision = "0022600001", "a" * 40
    schedule = {
        "leagueSchedule": {"gameDates": [{"games": [{"gameId": game_id, "gameStatus": 3}]}]}
    }
    monkeypatch.setattr(
        "tools.core_revision_evidence._read_retained_original",
        lambda *args: (json.dumps(schedule).encode(), {}),
    )
    pins = {
        "schedule": {"revision": revision, "blob": "b" * 40, "path": "schedule"},
        "finder": {"sha256": "c" * 64},
        "player_logs": {"sha256": "d" * 64},
    }
    team = {"GAME_ID": game_id, "TEAM_ID": 1}
    revised = {
        "team": [{**team, "fields": {"TOV": {"prior": 2, "current": 1}}}],
        "player": [
            {**team, "PLAYER_ID": 10, "fields": {"STL": {"prior": 2, "current": 1}}},
            {**team, "PLAYER_ID": 11, "fields": {"STL": {"prior": 0, "current": 1}}},
        ],
    }

    def compare(cache, prior, current):
        return {
            "prior_sources": pins,
            "current_sources": pins,
            "comparison": {
                family: {
                    "removed_keys": [],
                    "changed_prior_rows": rows if prior == "old" else [],
                }
                for family, rows in revised.items()
            },
        }

    monkeypatch.setattr("tools.core_revision_evidence.compare_mirror_core", compare)
    credits = [
        {"team_id": 1, "player_id": 10, "counts": {"stl": 1}, "action_id": 42},
        {"team_id": 1, "player_id": 11, "counts": {"ast": 1}, "action_id": 65},
    ]
    monkeypatch.setattr(
        "tools.core_revision_evidence._retained_game_evidence",
        lambda *args: (
            {"traditional": "e" * 64, "play_by_play": "f" * 64},
            {1: {"statistics": {"turnovers": 1}}},
            {(1, 10): {"steals": 1}, (1, 11): {"steals": 1}},
            credits,
        ),
    )
    report = reconcile_core_revisions(tmp_path, ["old", "middle", "latest"], {"revision": revision})
    fields = report["revised_games"][game_id]["fields"]
    assert [row["status"] for row in fields] == ["unresolved", "corroborated", "unresolved"]
    assert [row["player_event_value"] for row in fields] == [None, 1, 0]
    assert fields[1]["credited_action_ids"] == [42]
    assert fields[1]["log_revisions"][0]["current_sha256"] == pins["player_logs"]["sha256"]
    assert report["reconciliation_required"]
    assert report["production_writes"] == report["canonical_period_rows_accepted"] == 0
    with pytest.raises(ValueError, match="pinned to the latest"):
        reconcile_core_revisions(tmp_path, ["old", "latest"], {"revision": "b" * 40})

    inventory = {
        "revision": revision,
        "entries": {
            name: [
                {"path": f"nba_stats/json/{name}/2027/{game_id}.json", "sha": "b" * 40, "size": 2}
            ]
            for name in PERIOD_EVIDENCE_ENDPOINTS
        },
    }
    chain = ["old", "middle", "latest"]
    plan = plan_period_refresh(tmp_path, chain, inventory)
    assert plan["newly_reported_games"] == []
    assert plan["game_ids"] == plan["revised_games"] == [game_id]
    assert plan["mirror"]["planned_requests"] == 4
    inventory["entries"]["gamerotation"].clear()
    blocked = plan_period_refresh(tmp_path, chain, inventory)
    assert blocked["game_ids"] == [] and blocked["cohort_games_unavailable"] == [game_id]
    assert blocked["missing_indexed_sources"]["gamerotation"] == [game_id]
    assert blocked["mirror"]["planned_requests"] == 0
