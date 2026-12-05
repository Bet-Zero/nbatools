"""Capture only the three still-unresolved exact-game Embiid scorer records."""

import json
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pytest

from tests import cloud_w9_revised_gamebooks_real_data as existing

PINNED_SCHEDULE = "21cbba80d3bc0ec584ec4f00feecd7ca77f29722d22a5869b878fd1bbbe1366b"
GAMES = {
    "0022600236": ("20261115", "INDPHI", 124, 131),
    "0022600288": ("20261123", "PORPHI", 128, 111),
    "0022600055": ("20261125", "MIAPHI", 104, 111),
}
ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = (
    ROOT
    / "working/nba-tools-completion-program/source-evidence"
    / "w9-current-281-20261129/alternate-archive-20261205/incumbent-originals.zip"
)


def checked_request(game_ids):
    assert set(game_ids) == GAMES.keys()
    with ZipFile(EVIDENCE) as archive:
        source = archive.read("incumbent-schedule.json")
    assert sha256(source).hexdigest() == PINNED_SCHEDULE
    schedule = json.loads(source)["leagueSchedule"]
    assert schedule["seasonYear"] == "2026-27"
    sources = {}
    for day in schedule["gameDates"]:
        for game in day["games"]:
            gid = game["gameId"]
            if gid not in GAMES:
                continue
            stamp, teams, away, home = GAMES[gid]
            assert game["gameCode"] == f"{stamp}/{teams}" and game["gameStatus"] == 3
            assert (game["awayTeam"]["score"], game["homeTeam"]["score"]) == (away, home)
            assert game["homeTeam"]["teamId"] == 1610612755
            assert gid not in sources
            sources[gid] = {
                "game_id": gid,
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
    assert sources.keys() == GAMES.keys()
    return {
        "sources": list(sources.values()),
        "schedule_sha256": PINNED_SCHEDULE,
        "limits": {
            "sources": len(GAMES),
            "attempts_per_source": 1,
            "timeout_seconds": 20,
            "max_body_bytes": existing.transport.LIMIT,
            "max_pages": 64,
            "redirects": 0,
            "retries": 0,
        },
    }


@pytest.mark.needs_data
@pytest.mark.engine
def test_capture_exact_embiid_official_scorer_pages(monkeypatch):
    monkeypatch.setattr(existing, "GENERATION", "qualified-current-core-2026-v1-20261205")
    monkeypatch.setattr(
        existing, "MANIFEST", "c09e95955099e3084c9fb46c9420d9a82304011824af542a77a065ece12a058c"
    )
    monkeypatch.setattr(existing, "checked_request", checked_request)
    existing.capture_gamebooks(monkeypatch, tuple(GAMES), "w9-embiid-gamebooks")
