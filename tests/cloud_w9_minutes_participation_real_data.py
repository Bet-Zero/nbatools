"""Authenticate the exact combined December 4 correction without production writes."""

import json
from datetime import date
from hashlib import sha256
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
CORRECTION = EVIDENCE / "minutes-and-participation"
TEAM_DATA = Path(
    "qualified_slices/2026-27_regular_season/raw/team_game_stats/2026-27_regular_season.csv"
)
MINUTES_SHA = "58604446b1ddf7e586a6f4bebac45bfb4e75c47c972802365970767cbb736b75"


def _summary(query, expected):
    answer = natural_query_payload(query)
    assert answer["result_status"] == "ok", (query, answer["notes"])
    (row,) = answer["result"]["sections"]["summary"]
    assert {key: row[key] for key in expected} == expected
    return answer


def _verify_answers():
    exact = _summary(
        "Pistons average minutes on October 20 2026",
        {"games": 1, "minutes_avg": 240, "pts_sum": 121},
    )
    without = _summary(
        "Tyrese Maxey stats without Joel Embiid in 2026-27",
        {"games": 7, "pts_sum": 189, "reb_sum": 32, "ast_sum": 39},
    )
    for result in (exact, without):
        assert result["current_through"] == "2026-12-04"
        scope = result["result"]["metadata"]["data_scope"]
        assert scope["full_season"] is scope["live"] is False
        assert scope["source_as_of"] == "2026-12-05T11:30:23.302300+00:00"

    filters = {
        "team": "DET",
        "season": "2026-27",
        "start_date": "2026-10-20",
        "end_date": "2026-10-20",
        "stat": "minutes",
    }
    included = structured_query_payload("team_record", {**filters, "min_value": 240})
    (row,) = included["result"]["sections"]["summary"]
    assert (row["games"], row["wins"], row["losses"], row["pts_avg"]) == (1, 1, 0, 121)
    excluded = structured_query_payload("team_record", {**filters, "max_value": 239})
    assert excluded["result_reason"] == "no_match" and not excluded["result"]["sections"]
    _summary("Lakers record in 2025-26", {"games": 82, "wins": 53, "losses": 29})
    for query in (
        "Lakers first quarter points per game in 2026-27",
        "76ers total giveaways on December 4 2026",
    ):
        answer = natural_query_payload(query)
        assert answer["result_reason"] == "no_data" and not answer["result"]["sections"]
    assert (
        natural_query_payload("Hawks points on December 4 2026")["result"]["sections"]["finder"][0][
            "pts"
        ]
        == 107
    )


@pytest.mark.needs_data
@pytest.mark.engine
def test_current_exact_minutes_and_participation_on_verified_base(tmp_path, monkeypatch, capsys):
    overlay = CORRECTION / "packet"
    packet = json.loads((overlay / "package.json").read_bytes())
    proof = json.loads((CORRECTION / "team-minutes-reconciliation-327.json").read_bytes())
    assert packet["base_manifest_sha256"] == proof["base_shared_manifest_sha256"]
    assert proof["replacement_sides"] == len(proof["replacements"]) == 356
    assert proof["all_sides"] == len(proof["side_checks"]) == 654
    generation = packet["generation_id"]
    client, bucket = generation_publication._resolve_r2_target(
        client=None, bucket_name=None, env=None, env_file=None
    )
    before, base, base_sha = verify_pointer_manifest(client, bucket, packet["base_generation"])
    assert base_sha == packet["base_manifest_sha256"]
    stage = tmp_path / "stage"
    prepare(overlay, stage, generation)
    candidate = stage / "validation" / "generations" / generation
    assert sha256((candidate / TEAM_DATA).read_bytes()).hexdigest() == MINUTES_SHA
    local = json.loads((stage / "local-validation.json").read_bytes())
    reuse = prepare_reuse(generation_publication, stage, generation, local, base)
    assert reuse["planned_candidate_puts"] == 19 and reuse["logical_files"] == 805
    policy = json.loads((ROOT / ".github/data-publication-packages.json").read_bytes())
    budget = bucket_budget(
        client, bucket, policy, local, candidate_write_bytes=reuse["planned_candidate_write_bytes"]
    )
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "data").symlink_to(stage / "validation", target_is_directory=True)
    try:
        with monkeypatch.context() as env, request_calendar(date(2026, 12, 5)):
            env.setenv("DATA_SOURCE", "local")
            env.setenv("NBATOOLS_DATA_ROOT", str(runtime))
            env.delenv("NBATOOLS_DATA_GENERATION", raising=False)
            env.delenv("NBATOOLS_DATA_GENERATION_MANIFEST_SHA256", raising=False)
            reset_data_source_cache()
            _verify_answers()
    finally:
        reset_data_source_cache()
    assert verify_pointer_manifest(client, bucket, packet["base_generation"])[0] == before
    with capsys.disabled():
        print(
            json.dumps({"budget": budget, "reuse": reuse, "production_writes": 0}, sort_keys=True)
        )
