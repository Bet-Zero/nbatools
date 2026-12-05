"""Verify the exact refreshed package and its unchanged production base without writes."""

import json
from datetime import date
from pathlib import Path

import pytest

from nbatools.api_handlers import natural_query_payload, structured_query_payload
from nbatools.commands._seasons import request_calendar
from nbatools.commands.pipeline import generation_publication
from nbatools.data_source import reset_data_source_cache
from tools.prepare_qualified_slice_package import prepare
from tools.r2_publication import bucket_budget, prepare_reuse, verify_pointer_manifest

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "working/nba-tools-completion-program/source-evidence/w9-refresh-327"


def verify_answers():
    for query, fields in (
        ("Hawks points on December 4 2026", {"game_id": 22601202, "pts": 107}),
        ("Spurs points on December 4 2026", {"game_id": 22601203, "pts": 129}),
        ("LeBron James points on December 4 2026", {"player_id": 2544, "pts": 28}),
        ("Ty Jerome turnovers on November 29 2026", {"player_id": 1629660, "tov": 3}),
        ("Walter Clayton Jr turnovers on December 2 2026", {"player_id": 1642383, "tov": 2}),
    ):
        result = natural_query_payload(query)
        assert result["result_status"] == "ok", (query, result["notes"])
        assert result["current_through"] == "2026-12-04"
        (row,) = result["result"]["sections"]["finder"]
        assert {key: row[key] for key in fields} == fields
        scope = result["result"]["metadata"]["data_scope"]
        assert scope["full_season"] is scope["live"] is False
        if "player_id" not in fields:
            assert "tov" not in row
            assert any("Full team turnover counts" in note for note in result["notes"])

    for query, message in (
        ("76ers turnovers on December 4 2026", "Full team turnover counts"),
        ("76ers total giveaways on December 4 2026", "Full team turnover counts"),
        ("Top 5 teams by turnovers in 2026-27", "Full team turnover counts"),
        ("Lakers first quarter points per game in 2026-27", "team_game_period_stats"),
        ("Lakers record after December 5 2026", "exceeds qualified coverage"),
    ):
        result = natural_query_payload(query)
        assert result["result_reason"] == "no_data", query
        assert result["result"]["metadata"]["data_scope"]["through"] == "2026-12-04"
        assert not result["result"]["sections"]
        assert any(message in note for note in result["notes"]), (query, result["notes"])

    filtered = structured_query_payload(
        "team_record", {"team": "PHI", "season": "2026-27", "stat": "tov", "min_value": 10}
    )
    assert filtered["result_reason"] == "no_data"
    assert any("Full team turnover counts" in note for note in filtered["notes"])

    healthy = natural_query_payload("Lakers record without Luka Doncic in 2026-27")
    current = healthy["result"]["sections"]["summary"][0]
    assert (current["wins"], current["losses"]) == (2, 0)
    missed = natural_query_payload("How many games did LeBron James miss for the 76ers in 2026-27?")
    assert missed["result"]["sections"]["count"] == [{"count": 6}]
    historical = natural_query_payload("Lakers record in 2025-26")
    row = historical["result"]["sections"]["summary"][0]
    assert (row["games"], row["wins"], row["losses"], row["tov_avg"]) == (82, 53, 29, 13.78)
    assert "data_scope" not in historical["result"]["metadata"]


@pytest.mark.needs_data
@pytest.mark.engine
def test_prepare_and_verify_exact_w9_refresh(tmp_path, monkeypatch, capsys):
    overlay = EVIDENCE / "overlay"
    packet = json.loads((overlay / "package.json").read_bytes())
    expected = json.loads((EVIDENCE / "staging-receipt.json").read_bytes())
    generation = packet["generation_id"]
    client, bucket = generation_publication._resolve_r2_target(
        client=None, bucket_name=None, env=None, env_file=None
    )
    before, base, base_sha = verify_pointer_manifest(client, bucket, packet["base_generation"])
    assert base_sha == packet["base_manifest_sha256"]
    staging = tmp_path / "staging"
    prepare(overlay, staging, generation)
    local = json.loads((staging / "local-validation.json").read_bytes())
    reuse = prepare_reuse(generation_publication, staging, generation, local, base)
    assert reuse == expected["object_reuse"]
    policy = json.loads((ROOT / ".github/data-publication-packages.json").read_bytes())
    budget = bucket_budget(
        client, bucket, policy, local, candidate_write_bytes=reuse["planned_candidate_write_bytes"]
    )
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "data").symlink_to(staging / "validation", target_is_directory=True)
    try:
        with monkeypatch.context() as env, request_calendar(date(2026, 12, 5)):
            env.setenv("DATA_SOURCE", "local")
            env.setenv("NBATOOLS_DATA_ROOT", str(runtime))
            env.delenv("NBATOOLS_DATA_GENERATION", raising=False)
            env.delenv("NBATOOLS_DATA_GENERATION_MANIFEST_SHA256", raising=False)
            reset_data_source_cache()
            verify_answers()
    finally:
        reset_data_source_cache()
    assert verify_pointer_manifest(client, bucket, packet["base_generation"])[0] == before
    with capsys.disabled():
        print(json.dumps({"budget": budget, "reuse": reuse, "production_writes": 0}))
