"""Bounded official scorer evidence and a read-only W8 storage measurement."""

import json
import os
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pytest

from nbatools.commands.pipeline.generation_publication import _resolve_r2_target
from nbatools.data_source import current_data_manifest_sha256
from tests import cloud_official_gamebooks_real_data as transport
from tools.r2_publication import bucket_budget, verify_pointer_manifest
from tools.readiness_refresh import git_blob

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "working/nba-tools-completion-program/source-evidence/w9-current-281-20261129"
GENERATION = "availability-gsw-phx-team-2025-v1-20261130"
MANIFEST = "eabe82506ed6aec0eabd349ca4a358f9ff388129571164b941f5f980ed296a7d"
GAME_IDS = ("0022600102", "0022600306")
DISCOVERED_GAME_IDS = ("0022600114", "0022600299")


def checked_request(game_ids=GAME_IDS):
    prior = json.loads((EVIDENCE / "core-reconciliation-20261205.json").read_bytes())
    pinned = prior["latest_core_sources"]["schedule"]
    with ZipFile(EVIDENCE / "alternate-archive-20261205/incumbent-originals.zip") as archive:
        schedule = archive.read("incumbent-schedule.json")
    assert len(schedule) <= 5_000_000
    assert sha256(schedule).hexdigest() == pinned["sha256"] and git_blob(schedule) == pinned["blob"]
    raw = json.loads(schedule)
    assert raw["leagueSchedule"]["seasonYear"] == "2026-27"
    games = {
        game["gameId"]: game
        for day in raw["leagueSchedule"]["gameDates"]
        for game in day["games"]
        if game["gameId"] in game_ids
    }
    assert set(games) == set(game_ids)
    if game_ids == DISCOVERED_GAME_IDS:
        observation = json.loads(
            (EVIDENCE / "alternate-archive-20261205/qualification.json").read_bytes()
        )
        differences = {
            (row["game_id"], row["field"])
            for family in observation["whole_game_log_comparison"].values()
            for row in family["field_differences_except_separate_statistical_bases"]
            if row["field"] != "PLUS_MINUS"
        }
        assert differences == {
            ("0022600114", "TOV"),
            ("0022600299", "DREB"),
            ("0022600299", "REB"),
        }
    else:
        assert game_ids == GAME_IDS
        assert all(prior["revised_games"][gid]["fields"] for gid in game_ids)
    requests = []
    for gid in game_ids:
        game = games[gid]
        assert game["gameStatus"] == 3
        date = game["gameDateEst"][:10]
        away, home = (game[side]["teamTricode"] for side in ("awayTeam", "homeTeam"))
        stamp = date.replace("-", "")
        assert game["gameCode"] == f"{stamp}/{away}{home}"
        requests.append(
            dict(
                game_id=gid,
                url=f"https://statsdmz.nba.com/pdfs/{stamp}/{stamp}_{away}{home}_book.pdf",
                date=date,
                teams={
                    side: {
                        "team_id": game[side]["teamId"],
                        "abbreviation": game[side]["teamTricode"],
                        "score": game[side]["score"],
                    }
                    for side in ("awayTeam", "homeTeam")
                },
            )
        )
    return {
        "sources": requests,
        "schedule_sha256": pinned["sha256"],
        "limits": {
            "sources": len(game_ids),
            "attempts_per_source": 1,
            "timeout_seconds": 20,
            "max_body_bytes": transport.LIMIT,
            "max_pages": 64,
            "redirects": 0,
            "retries": 0,
        },
    }


def capture_gamebooks(monkeypatch, game_ids, artifact_directory):
    assert os.environ["NBATOOLS_DATA_GENERATION"] == GENERATION
    assert current_data_manifest_sha256() == MANIFEST
    request = checked_request(game_ids)
    encoded = (json.dumps(request, sort_keys=True, indent=2) + "\n").encode()
    monkeypatch.setattr(transport, "REQUEST_SHA", sha256(encoded).hexdigest())
    output = Path(os.environ["NBATOOLS_ACQUISITION_OUTPUT"]) / artifact_directory
    output.mkdir(parents=True, exist_ok=False)
    (output / "request.json").write_bytes(encoded)
    failures = {}
    for case in request["sources"]:
        try:
            receipt = transport.capture(case, output / case["game_id"])
            assert receipt["original_retained"] and receipt["pdf_parsed"]
        except Exception as exc:
            failures[case["game_id"]] = type(exc).__name__
    (output / "batch.json").write_text(
        json.dumps({"failures": failures, "qualified_corrections": 0, "production_writes": 0})
        + "\n"
    )
    assert not failures, failures


@pytest.mark.needs_data
@pytest.mark.engine
def test_capture_official_w9_revision_gamebooks(monkeypatch):
    capture_gamebooks(monkeypatch, GAME_IDS, "w9-revised-gamebooks")


@pytest.mark.needs_data
@pytest.mark.engine
def test_capture_official_w9_cross_archive_gamebooks(monkeypatch):
    capture_gamebooks(monkeypatch, DISCOVERED_GAME_IDS, "w9-cross-archive-gamebooks")


@pytest.mark.needs_data
@pytest.mark.engine
def test_measure_w8_live_bucket_base_without_writes():
    assert os.environ["NBATOOLS_DATA_GENERATION"] == GENERATION
    client, bucket = _resolve_r2_target(client=None, bucket_name=None, env=None, env_file=None)
    before, manifest, checksum = verify_pointer_manifest(client, bucket, GENERATION)
    assert checksum == MANIFEST
    local = {
        "file_count": len(manifest["files"]),
        "total_bytes": sum(row["size_bytes"] for row in manifest["files"]),
    }
    policy = json.loads((ROOT / ".github/data-publication-packages.json").read_bytes())
    storage = bucket_budget(client, bucket, policy, local, candidate_write_bytes=0)
    after, _, after_checksum = verify_pointer_manifest(client, bucket, GENERATION)
    assert before == after and checksum == after_checksum
    output = Path(os.environ["NBATOOLS_ACQUISITION_OUTPUT"]) / "w8-bucket-base.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "checked_at": datetime.now(UTC).isoformat(),
                "generation": GENERATION,
                "manifest_sha256": checksum,
                "logical": local,
                "storage": storage,
                "candidate_increment_measured": False,
                "production_writes": 0,
            },
            indent=2,
        )
        + "\n"
    )
