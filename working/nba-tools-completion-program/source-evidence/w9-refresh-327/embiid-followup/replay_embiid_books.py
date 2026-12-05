"""Verify explicit scorer inactive observations on the exact Maxey game sample."""

import csv
import gzip
import json
from datetime import datetime
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
from sys import argv
from zipfile import ZipFile

from pypdf import PdfReader

from nbatools.commands.pipeline.player_game_availability_report import (
    _inactives,
    _parse_sections,
    _score,
)

repo, official, snapshot = map(Path, argv[1:])
work = repo / "working/nba-tools-completion-program/source-evidence"
prior = work / "w9-scoped-325/acceptance"
alt = work / "w9-current-281-20261129/alternate-archive-20261205"
with ZipFile(alt / "incumbent-originals.zip") as original:
    schedule = original.read("incumbent-schedule.json")
assert (
    sha256(schedule).hexdigest()
    == "21cbba80d3bc0ec584ec4f00feecd7ca77f29722d22a5869b878fd1bbbe1366b"
)
schedule = {
    game["gameId"]: game
    for day in json.loads(schedule)["leagueSchedule"]["gameDates"]
    for game in day["games"]
}
sha = sha256(official.read_bytes()).hexdigest()
assert sha == "78f0b9cf43d1ecbbd8937660a8857504ecc6b5e71e8e7ab3f110e937a08edb96"
held = json.loads((prior / "maxey-embiid-evidence.json").read_bytes())["embiid_game_populations"]
negative = {row["game_id"] for row in held["embiid_exact_inactive_for_phi"]}
scorer = []
with ZipFile(official) as archive:
    prefix = "acquired_data/w9-embiid-gamebooks/"
    request = archive.read(prefix + "request.json")
    assert (
        sha256(request).hexdigest()
        == "61890ad33cbecdf204b15b1ca621317c085155cf8f684372f85b0f535bb51f2b"
    )
    for case in json.loads(request)["sources"]:
        gid = case["game_id"]
        folder = prefix + gid + "/"
        record = json.loads(archive.read(folder + "capture.json"))
        pdf = archive.read(folder + record["raw_file"])
        assert sha256(pdf).hexdigest() == record["sha256"]
        assert record["http_status"] == 200 and record["attempts"] == 1
        assert record["game_id"] == gid and record["redirects_followed"] == 0
        assert record["source_url"] == case["url"]
        book = PdfReader(BytesIO(pdf), strict=True)
        tip = datetime.fromisoformat(schedule[gid]["gameDateTimeUTC"])
        assert book.metadata.creation_date > tip
        assert len(book.pages) == record["page_count"]
        text = book.pages[0].extract_text(extraction_mode="layout")
        assert text == archive.read(folder + "page-00.txt").decode()
        headings, sides, lines = _parse_sections(text, case["date"])
        assert "philadelphia 76ers" in headings[1].casefold()
        assert [_score(side) for side in sides] == [
            case["teams"][key]["score"] for key in ("awayTeam", "homeTeam")
        ]
        [(team, candidates)] = _inactives(
            lines, team_name="Philadelphia 76ers", reason_target_names={"embiid"}
        )
        matches = [
            name
            for name, status in candidates
            if name == "Embiid" and status.startswith("INACTIVE")
        ]
        assert team == "76ers" and matches == ["Embiid"]
        assert not any("Joel Embiid" in entry for entry in sides[1])
        assert gid not in negative
        negative.add(gid)
        scorer.append(
            {
                "game_id": gid,
                "date": case["date"],
                "team_id": 1610612755,
                "person_id": 203954,
                "source_url": case["url"],
                "source_sha256": record["sha256"],
                "pdf_created_at": book.metadata.creation_date.isoformat(),
                "status": "did_not_play",
            }
        )
oct25 = prior / "embiid-alternate/0022600117.json.gz"
oct_raw = oct25.read_bytes()
oct_sha = sha256(oct_raw).hexdigest()
assert oct_sha == "fc53240b3a301eeee3b7b38b615c7c64db2614aae959490a4edf78b4e4f73cb9"
wrapped = json.loads(gzip.decompress(oct_raw))["boxscore"]
game = wrapped["boxScoreTraditional"]
assert game["gameId"] == "0022600117"
assert datetime.fromisoformat(wrapped["meta"]["time"]) > datetime.fromisoformat(
    schedule["0022600117"]["gameDateTimeUTC"]
)
side = next(game[key] for key in ("awayTeam", "homeTeam") if game[key]["teamId"] == 1610612755)
[player] = [row for row in side["players"] if row["personId"] == 203954]
assert player["comment"].lower().startswith("inactive") and not player["statistics"]["minutes"]
assert game["awayTeam"]["statistics"]["points"] == schedule["0022600117"]["awayTeam"]["score"]
assert game["homeTeam"]["statistics"]["points"] == schedule["0022600117"]["homeTeam"]["score"]
negative.add("0022600117")

base = snapshot / "qualified_slices/2026-27_regular_season"
raw = (base / "raw/player_game_stats/2026-27_regular_season.csv").read_bytes()
assert sha256(raw).hexdigest() == "05c1f27c9dde0199794428ec85961eb5804a0f3400b8714bf73f771043b17a8d"
data = {}
for row in csv.DictReader(StringIO(raw.decode())):
    if row["team_id"] == "1610612755" and row["player_id"] in {"203954", "1630178"}:
        if float(row["minutes"]) > 0:
            games = data.setdefault(row["player_id"], {})
            games[row["game_id"].zfill(10)] = row
sample = set(data["1630178"])
played = sample & data["203954"].keys()
assert not played & negative and sample == played | negative
without = [data["1630178"][game] for game in sorted(negative)]
sums = {
    stat: sum(int(float(row[stat])) for row in without) for stat in ("pts", "reb", "ast", "tov")
}
print(
    json.dumps(
        {
            "official_archive_sha256": sha,
            "scorer": scorer,
            "oct25_alternate_sha256": oct_sha,
            "player_input_sha256": sha256(raw).hexdigest(),
            "maxey_sample": len(sample),
            "embiid_appeared": len(played),
            "embiid_did_not_play": len(negative),
            "negative_game_ids": sorted(negative),
            "maxey_without_totals": sums,
            "maxey_without_averages": {k: round(v / len(negative), 3) for k, v in sums.items()},
            "production_writes": 0,
        },
        indent=2,
        sort_keys=True,
    )
)
