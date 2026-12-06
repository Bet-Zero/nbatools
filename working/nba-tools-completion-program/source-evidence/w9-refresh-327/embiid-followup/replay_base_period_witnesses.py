"""Replay the bounded official scorer quarter and half counts and displayed clocks."""

import gzip
import json
import runpy
from datetime import datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PRIOR = ROOT / "w9-current-281-20261129/alternate-archive-20261205"
ALTERNATE_IDENTITIES = ROOT / "w9-scoped-325/acceptance/embiid-alternate"
OFFICIAL_ORIGINALS = HERE / "official-embiid-gamebooks.zip"
OFFICIAL_SHA = "78f0b9cf43d1ecbbd8937660a8857504ecc6b5e71e8e7ab3f110e937a08edb96"
SCHEDULE_SHA = "21cbba80d3bc0ec584ec4f00feecd7ca77f29722d22a5869b878fd1bbbe1366b"
IDENTITY_SHA = {
    "0022600236": "f10034849a7daced5afb8e8120236ef323f4e0bf7adf1c8a409b389399d3b3e0",
    "0022600288": "166299107485e7e3538320d1af19ca648db5c5c41723e71ee18b37e77f6abee2",
    "0022600055": "9a67d4239ae2dee5acd1a9a5b2899eeddc1f61e2188cd764868ad0818f6755ef",
}


def replay():
    original = OFFICIAL_ORIGINALS.read_bytes()
    assert sha256(original).hexdigest() == OFFICIAL_SHA
    with ZipFile(PRIOR / "incumbent-originals.zip") as archive:
        raw = archive.read("incumbent-schedule.json")
    assert sha256(raw).hexdigest() == SCHEDULE_SHA
    schedule = {
        game["gameId"]: game
        for day in json.loads(raw)["leagueSchedule"]["gameDates"]
        for game in day["games"]
    }
    verify_game = runpy.run_path(str(PRIOR / "gamebook-reconciliation.py"))["verify_game"]
    results = {}
    folder = "acquired_data/w9-embiid-gamebooks/"
    with ZipFile(BytesIO(original)) as archive:
        request = json.loads(archive.read(folder + "request.json"))
        ids = [case["game_id"] for case in request["sources"]]
        assert len(ids) == len(IDENTITY_SHA) and set(ids) == set(IDENTITY_SHA)
        for case in request["sources"]:
            gid = case["game_id"]
            prefix = folder + gid + "/"
            receipt = json.loads(archive.read(prefix + "capture.json"))
            pdf = archive.read(prefix + receipt["raw_file"])
            tip = datetime.fromisoformat(schedule[gid]["gameDateTimeUTC"])
            assert PdfReader(BytesIO(pdf), strict=True).metadata.creation_date > tip
            wrapped = (ALTERNATE_IDENTITIES / f"{gid}.json.gz").read_bytes()
            assert sha256(wrapped).hexdigest() == IDENTITY_SHA[gid]
            identity = json.loads(gzip.decompress(wrapped))
            result = verify_game(
                archive, gid, identity, schedule[gid], [], directory="w9-embiid-gamebooks"
            )
            result["alternate_used_only_for_identity"] = True
            results[gid] = result
    return results


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2, sort_keys=True))
