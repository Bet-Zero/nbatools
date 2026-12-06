"""Retain four single-page official Final Boxes for the existing importer."""

import json
import os
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pytest

from nbatools.commands.pipeline.player_game_availability_report import (
    _inactives,
    _parse_sections,
    _report_text,
    _score,
)
from nbatools.data_source import current_data_manifest_sha256
from tests import cloud_official_gamebooks_real_data as transport

GENERATION = "qualified-current-core-2026-v1-20261205"
MANIFEST = "c09e95955099e3084c9fb46c9420d9a82304011824af542a77a065ece12a058c"
SCHEDULE = "21cbba80d3bc0ec584ec4f00feecd7ca77f29722d22a5869b878fd1bbbe1366b"
GAMES = {
    "0022600117": ("20261025", "DET", 1610612765, 106, 93),
    "0022600236": ("20261115", "IND", 1610612754, 124, 131),
    "0022600288": ("20261123", "POR", 1610612757, 128, 111),
    "0022600055": ("20261125", "MIA", 1610612748, 104, 111),
}
EVIDENCE = (
    Path(__file__).resolve().parents[1]
    / "working/nba-tools-completion-program/source-evidence"
    / "w9-current-281-20261129/alternate-archive-20261205/incumbent-originals.zip"
)


def checked_request():
    with ZipFile(EVIDENCE) as archive:
        with archive.open("incumbent-schedule.json") as stream:
            schedule = stream.read(5_000_001)
    assert len(schedule) <= 5_000_000 and sha256(schedule).hexdigest() == SCHEDULE
    league = json.loads(schedule)["leagueSchedule"]
    assert league["seasonYear"] == "2026-27"
    sources = {}
    for day in league["gameDates"]:
        for game in day["games"]:
            gid = game["gameId"]
            if gid not in GAMES:
                continue
            stamp, away_abbr, away_id, away_score, home_score = GAMES[gid]
            away, home = game["awayTeam"], game["homeTeam"]
            date = game["gameDateEst"][:10]
            assert gid not in sources and game["gameStatus"] == 3
            assert date.replace("-", "") == stamp
            assert game["gameCode"] == f"{stamp}/{away_abbr}PHI"
            assert (away["teamTricode"], away["teamId"], away["score"]) == (
                away_abbr,
                away_id,
                away_score,
            )
            assert (home["teamTricode"], home["teamId"], home["score"]) == (
                "PHI",
                1610612755,
                home_score,
            )
            reference = f"{stamp}_{away_abbr}PHI"
            sources[gid] = {
                "game_id": gid,
                "url": f"https://statsdmz.nba.com/pdfs/{stamp}/{reference}.pdf",
                "date": date,
                "tip_utc": game["gameDateTimeUTC"],
                "teams": {
                    side: {
                        "team_id": team["teamId"],
                        "abbreviation": team["teamTricode"],
                        "name": team["teamName"],
                        "score": team["score"],
                    }
                    for side, team in (("away", away), ("home", home))
                },
            }
    assert sources.keys() == GAMES.keys()
    return {
        "sources": list(sources.values()),
        "base_generation": GENERATION,
        "base_manifest_sha256": MANIFEST,
        "schedule_sha256": SCHEDULE,
        "limits": {
            "sources": len(sources),
            "attempts_per_source": 1,
            "timeout_seconds": 20,
            "max_body_bytes": transport.LIMIT,
            "transport_max_pages": 64,
            "required_final_box_pages": 1,
            "redirects": 0,
            "retries": 0,
        },
    }


def _check_final_box(case, raw):
    text = _report_text(raw)
    headings, sections, lines = _parse_sections(text, case["date"])
    teams = [case["teams"][side] for side in ("away", "home")]
    assert all(
        heading.casefold().endswith(team["name"].casefold())
        for heading, team in zip(headings, teams, strict=True)
    )
    assert [_score(section) for section in sections] == [team["score"] for team in teams]
    _, (team, rows) = _inactives(lines, allow_unreasoned_names=True)
    assert team.casefold().endswith("76ers")
    assert sum(name.casefold() == "embiid" for name, _ in rows) == 1


@pytest.mark.needs_data
@pytest.mark.engine
def test_capture_four_exact_embiid_official_final_boxes(monkeypatch):
    assert os.environ["NBATOOLS_DATA_GENERATION"] == GENERATION
    assert current_data_manifest_sha256() == MANIFEST
    request = checked_request()
    encoded = (json.dumps(request, sort_keys=True, indent=2) + "\n").encode()
    monkeypatch.setattr(transport, "REQUEST_SHA", sha256(encoded).hexdigest())
    output = Path(os.environ["NBATOOLS_ACQUISITION_OUTPUT"]) / "w9-embiid-final-boxes"
    output.mkdir(parents=True, exist_ok=False)
    (output / "request.json").write_bytes(encoded)
    failures = {}
    for case in request["sources"]:
        game = case["game_id"]
        folder = output / game
        try:
            receipt = transport.capture(case, folder)
            _check_final_box(case, (folder / receipt["raw_file"]).read_bytes())
            final_box = {
                key: receipt[key] for key in ("source_url", "sha256", "size_bytes", "raw_file")
            }
            final_box["retrieved_at"] = receipt["finished_at"]
            (folder / (Path(case["url"]).stem + ".json")).write_text(
                json.dumps(final_box, sort_keys=True) + "\n"
            )
        except Exception as exc:
            failures[game] = {"type": type(exc).__name__, "message": str(exc)}
    (output / "batch.json").write_text(
        json.dumps({"failures": failures, "canonical_writes": 0, "production_writes": 0}) + "\n"
    )
    assert not failures, failures
