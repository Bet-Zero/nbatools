"""Prepare and exercise the fixed-cutoff candidate on a hosted read-only runner."""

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
OVERLAY = ROOT / "working/nba-tools-completion-program/source-evidence/w9-scoped-325/overlay"


def assert_candidate_answers():
    def current(query):
        body = natural_query_payload(query)
        assert body["result_status"] == "ok", body["notes"]
        assert body["current_through"] == "2026-12-03"
        scope = body["result"]["metadata"]["data_scope"]
        assert scope["season"] == "2026-27"
        assert scope["source_as_of"] == "2026-12-04T08:00:29.029000+00:00"
        assert scope["full_season"] is scope["live"] is False
        return body["result"]["sections"]

    # Road result and appearance sets were checked against the official schedule,
    # official inactive evidence, and the two qualified whole-game sources.
    road = current("Lakers road record in 2026-27")["summary"][0]
    assert (road["team_name"], road["wins"], road["losses"], road["games"]) == (
        "Los Angeles Lakers",
        9,
        3,
        12,
    )
    with request_calendar(date(2026, 12, 5)):
        assert current("Lakers road record this season")["summary"][0] == road
        uncovered = natural_query_payload("Lakers record yesterday")
        assert uncovered["result_reason"] == "no_data"
        assert any("2026-12-04" in note for note in uncovered["notes"])
    with request_calendar(date(2027, 12, 5)):
        mixed = natural_query_payload("Lakers record from 2025-26 to 2026-27")
        assert mixed["result_reason"] == "no_data"
        assert any("Choose a single season" in note for note in mixed["notes"])
    december = current("Lakers record since the beginning of December in 2026-27")["summary"][0]
    assert (december["wins"], december["losses"], december["pts_avg"]) == (1, 0, 129)
    absence = current("Lakers record without Luka Doncic in 2026-27")
    summary = absence["summary"][0]
    assert (summary["wins"], summary["losses"], summary["pts_avg"]) == (2, 0, 112)
    assert {row["game_id"] for row in absence["game_log"]} == {22600143, 22600197}

    all_missed = current("How many games did LeBron James miss for the 76ers in 2026-27?")
    assert all_missed["count"] == [{"count": 6}]
    assert (
        current("Count the games LeBron James missed for Philadelphia in 2026-27")["count"]
        == all_missed["count"]
    )
    assert {row["game_id"] for row in all_missed["finder"]} == {
        22600106,
        22600148,
        22600227,
        22600248,
        22600301,
        22600328,
    }
    home_missed = current("How many home games did LeBron James miss for Philadelphia in 2026-27?")
    assert home_missed["count"] == [{"count": 3}]
    assert all(row["team_abbr"] == "PHI" and row["is_home"] for row in home_missed["finder"])

    leaderboard = current("Top 5 scorers in 2026-27")["leaderboard"]
    assert len(leaderboard) == 5
    assert (leaderboard[0]["player_id"], leaderboard[0]["pts_per_game"]) == (1629029, 36.3)
    curry = current("Stephen Curry stats in 2026-27")
    assert (curry["summary"][0]["games"], curry["summary"][0]["pts_sum"]) == (10, 278)
    for rows in curry.values():
        for row in rows:
            assert not any(
                name.startswith(("usg_pct", "ast_pct", "reb_pct", "tov_pct")) for name in row
            )
    finder = structured_query_payload(
        "player_game_finder",
        {"player": "Nikola Jokic", "season": "2026-27", "stat": "pts", "min_value": 30},
    )
    assert finder["current_through"] == "2026-12-03"
    rows = finder["result"]["sections"]["finder"]
    assert len(rows) == 3
    assert all(row["player_id"] == 203999 and row["pts"] >= 30 for row in rows)
    mixed = structured_query_payload(
        "team_record",
        {
            "team": "LAL",
            "start_season": "2025-26",
            "end_season": "2026-27",
            "unsupported_filters": [None],
        },
    )
    assert mixed["result_reason"] == "no_data" and not mixed["result"]["sections"]

    for query, expected in [
        ("Lakers first quarter points per game in 2026-27", "team_game_period_stats"),
        ("Who scored most points for Lakers in Q4 in 2026-27?", "game period"),
        ("Lakers points through three quarters in 2026-27", "game period"),
        ("Nikola Jokic usage rate in 2026-27", "player_season_advanced"),
        ("Lakers record through the end of December in 2026-27", "calendar endpoint"),
        ("Lakers record since the middle of December in 2026-27", "calendar endpoint"),
        ("Lakers record at 8 p.m. in 2026-27", "time of day"),
        ("Lakers record on December 2 and December 4 2026", "date list"),
        ("Who was the top Lakers scorer without Luka in 2026-27?", "ranking"),
        ("How many games for Philadelphia were missed by LeBron James in 2026-27?", "absence"),
        ("How many Philadelphia games did LeBron James sit out in 2026-27?", "absence"),
        ("Lakers record after December 4 2026", "exceeds qualified coverage"),
        ("Lakers record from 2025-26 to 2026-27", "Choose a single season"),
        ("How many games did LeBron James miss in 2026-27?", "missed total withheld"),
        (
            "How many games did LeBron James miss for the Lakers in 2026-27?",
            "missed total withheld",
        ),
    ]:
        body = natural_query_payload(query)
        assert body["result_reason"] == "no_data", query
        assert any(expected in note for note in body["notes"]), body["notes"]
        assert not body["result"]["sections"], query

    historical = natural_query_payload("Lakers record in 2025-26")
    assert historical["result_status"] == "ok"
    assert historical["current_through"] == "2026-04-12"
    assert "data_scope" not in historical["result"]["metadata"]
    assert historical["result"]["sections"]["summary"][0]["games"] == 82


@pytest.mark.needs_data
@pytest.mark.engine
def test_prepare_scoped_candidate_and_verify_answers(tmp_path, monkeypatch, capsys):
    packet = json.loads((OVERLAY / "package.json").read_bytes())
    generation = packet["generation_id"]
    client, bucket = generation_publication._resolve_r2_target(
        client=None, bucket_name=None, env=None, env_file=None
    )
    before, base, base_sha = verify_pointer_manifest(client, bucket, packet["base_generation"])
    assert base_sha == packet["base_manifest_sha256"]
    staging = tmp_path / "staging"
    prepare(OVERLAY, staging, generation)
    local = json.loads((staging / "local-validation.json").read_bytes())
    reuse = prepare_reuse(generation_publication, staging, generation, local, base)
    policy = json.loads((ROOT / ".github/data-publication-packages.json").read_bytes())
    budget = bucket_budget(
        client, bucket, policy, local, candidate_write_bytes=reuse["planned_candidate_write_bytes"]
    )
    assert verify_pointer_manifest(client, bucket, packet["base_generation"])[0] == before

    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "data").symlink_to(staging / "validation", target_is_directory=True)
    try:
        with monkeypatch.context() as env:
            env.setenv("DATA_SOURCE", "local")
            env.setenv("NBATOOLS_DATA_ROOT", str(runtime))
            env.delenv("NBATOOLS_DATA_GENERATION", raising=False)
            env.delenv("NBATOOLS_DATA_GENERATION_MANIFEST_SHA256", raising=False)
            reset_data_source_cache()
            assert_candidate_answers()
    finally:
        reset_data_source_cache()

    with capsys.disabled():
        print(
            json.dumps(
                {
                    "base_generation": packet["base_generation"],
                    "base_manifest_sha256": base_sha,
                    "standalone_candidate_manifest_sha256": local["manifest_sha256"],
                    "reuse": reuse,
                    "budget": budget,
                    "active_pointer_puts": 0,
                },
                sort_keys=True,
            )
        )
