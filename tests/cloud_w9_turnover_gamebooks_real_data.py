"""Retain official scorer books for two named whole-game turnover discrepancies."""

import json
import os
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pytest

from nbatools.data_source import current_data_manifest_sha256
from tests import cloud_official_gamebooks_real_data as transport

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = (
    ROOT / "working/nba-tools-completion-program/source-evidence"
    / "w9-current-281-20261129/alternate-archive-20261205/incumbent-originals.zip"
)
BASE = "qualified-current-core-2026-v1-20261205"
MANIFEST = "c09e95955099e3084c9fb46c9420d9a82304011824af542a77a065ece12a058c"
GAMES = {
    "0022600302": ("20261129", "LALMEM", 103, 95),
    "0022600330": ("20261202", "ORLDAL", 104, 96),
}


def checked_request():
    with ZipFile(EVIDENCE) as archive:
        source = archive.read("incumbent-schedule.json")
    schedule = json.loads(source)["leagueSchedule"]
    assert schedule["seasonYear"] == "2026-27"
    selected = {}
    for day in schedule["gameDates"]:
        for game in day["games"]:
            if game["gameId"] not in GAMES:
                continue
            game_id = game["gameId"]
            stamp, teams, away_score, home_score = GAMES[game_id]
            assert game["gameStatus"] == 3
            assert game["gameCode"] == f"{stamp}/{teams}"
            assert (game["awayTeam"]["score"], game["homeTeam"]["score"]) == (
                away_score,
                home_score,
            )
            assert game_id not in selected
            selected[game_id] = {
                "game_id": game_id,
                "url": f"https://statsdmz.nba.com/pdfs/{stamp}/{stamp}_{teams}_book.pdf",
                "date": game["gameDateEst"][:10],
                "teams": {
                    side: {
                        "team_id": game[side]["teamId"],
                        "abbreviation": game[side]["teamTricode"],
                        "score": game[side]["score"],
                    }
                    for side in ("awayTeam", "homeTeam")
                },
            }
    assert set(selected) == set(GAMES)
    return {
        "sources": list(selected.values()),
        "schedule_sha256": sha256(source).hexdigest(),
        "limits": {
            "sources": len(GAMES),
            "attempts_per_source": 1,
            "timeout_seconds": 20,
            "max_body_bytes": transport.LIMIT,
            "max_pages": 64,
            "redirects": 0,
            "retries": 0,
        },
    }


@pytest.mark.needs_data
@pytest.mark.engine
def test_capture_official_w9_turnover_gamebooks(monkeypatch):
    assert os.environ["NBATOOLS_DATA_GENERATION"] == BASE
    assert current_data_manifest_sha256() == MANIFEST
    request = checked_request()
    encoded = (json.dumps(request, sort_keys=True, indent=2) + "\n").encode()
    monkeypatch.setattr(transport, "REQUEST_SHA", sha256(encoded).hexdigest())
    output = Path(os.environ["NBATOOLS_ACQUISITION_OUTPUT"]) / "w9-turnover-gamebooks"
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
