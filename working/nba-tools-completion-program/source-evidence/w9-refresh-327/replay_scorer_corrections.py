"""Re-extract exact player turnovers from the independently reviewed official scorer books."""

import json
import re
import runpy
from datetime import datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE / "official-turnover-gamebooks.zip"
ORIGINAL_SHA256 = "f21fe864d5a47b45b3c35d27a1471237c5b99387a8ce3157bfea3845dcbfcce3"
CHECKED_REQUEST = "39b1a43a19b8b3d7c4687edebcad05612127558dc3ccc6c5026fa9706d254298"
CASES = [
    {
        "game_id": "0022600302", "team_id": 1610612763, "player_id": 1629660,
        "player": "Ty Jerome", "old": 2, "new": 3,
        "played_at": "2026-11-29T21:00:00+00:00",
        "teams": (("Lakers", 103, 15), ("Grizzlies", 95, 13)),
        "windows": [0, 1, 2, 0, 1, 2],
    },
    {
        "game_id": "0022600330", "team_id": 1610612742, "player_id": 1642383,
        "player": "Walter Clayton Jr.", "old": 1, "new": 2,
        "played_at": "2026-12-03T01:00:00+00:00",
        "teams": (("Magic", 104, 18), ("Mavericks", 96, 13)),
        "windows": [0, 1, 0, 1, 1, 1],
        "inactive_pages": (1,),
    },
]
PARSERS = (
    HERE.parent / "w9-current-281-20261129/alternate-archive-20261205"
    / "gamebook-reconciliation.py"
)


def replay():
    raw_archive = ORIGINAL.read_bytes()
    assert sha256(raw_archive).hexdigest() == ORIGINAL_SHA256
    parser = runpy.run_path(str(PARSERS))["parse_claims"]
    result = []
    with ZipFile(BytesIO(raw_archive)) as artifact:
        starts = "acquired_data/w9-turnover-gamebooks/"
        request = artifact.read(starts + "request.json")
        assert sha256(request).hexdigest() == CHECKED_REQUEST
        origins = {source["game_id"]: source for source in json.loads(request)["sources"]}
        assert len(origins) == len(CASES)
        for case in CASES:
            gid = case["game_id"]
            source = origins[gid]
            assert source["teams"]["homeTeam"]["team_id"] == case["team_id"]
            directory = starts + gid + "/"
            capture = json.loads(artifact.read(directory + "capture.json"))
            pdf_member = directory + capture["raw_file"]
            raw = artifact.read(pdf_member)
            assert sha256(raw).hexdigest() == capture["sha256"]
            assert capture["http_status"] == 200 and capture["attempts"] == 1
            assert capture["game_id"] == gid and capture["redirects_followed"] == 0
            reader = PdfReader(BytesIO(raw), strict=True)
            created = reader.metadata.creation_date
            assert created > datetime.fromisoformat(case["played_at"])
            assert len(reader.pages) == capture["page_count"]
            pages = [page.extract_text(extraction_mode="layout") for page in reader.pages]
            for side, (name, score, expected_turnovers) in enumerate(case["teams"]):
                total, players = parser(
                    pages[0], source["date"], {"teamName": name}, side, final=True
                )
                assert total["PTS"] == score and total["TOV"] == expected_turnovers
            assert players[case["player"]]["TOV"] == case["new"]
            times = []
            for index in (1, 2, 4, 6, 3, 7):
                _, period = parser(
                    pages[index], source["date"], {"teamName": case["teams"][1][0]}, 1
                )
                if index in case.get("inactive_pages", ()):
                    marker = rf"^\s*\d+\s+{re.escape(case['player'])}\s+DNP - Coach's Decision\s*$"
                    assert re.search(marker, pages[index], re.MULTILINE)
                    times.append(0)
                else:
                    times.append(period[case["player"]]["TOV"])
            assert times == case["windows"]
            result.append({
                "game_id": gid, "team_id": case["team_id"], "player_id": case["player_id"],
                "old": case["old"], "new": case["new"], "pdf_sha256": capture["sha256"],
                "pdf_member": pdf_member, "source_url": source["url"],
                "pdf_created_at": created.isoformat(), "scorer_period_turnovers": times,
            })
    return {
        "schema_version": 1,
        "original_zip": ORIGINAL.name,
        "original_sha256": ORIGINAL_SHA256,
        "player_turnovers": result,
    }


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2, sort_keys=True))
