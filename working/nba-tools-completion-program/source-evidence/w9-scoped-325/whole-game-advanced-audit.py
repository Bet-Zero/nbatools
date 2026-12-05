"""Audit the alternate whole-game Advanced logs against the frozen W9 population."""

import csv
import gzip
import json
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

SCOPE = Path(__file__).resolve().parent
ALTERNATE = SCOPE.parent / "w9-current-281-20261129/alternate-archive-20261205"
SEASON = "2026-27_regular_season"


def read_original(archive, name, expected):
    raw = archive.read(name)
    decoded = gzip.decompress(raw)
    if (
        sha256(raw).hexdigest() != expected["sha256"]
        or sha256(decoded).hexdigest() != expected["decoded_sha256"]
    ):
        raise ValueError(f"Retained archive hash differs for {name}")
    return json.loads(decoded, parse_float=Decimal)


def by_key(document, columns, games):
    (table,) = document["resultSets"]
    rows = {}
    for values in table["rowSet"]:
        row = dict(zip(table["headers"], values, strict=True))
        key = tuple(int(row[column]) for column in columns)
        if key[0] in games:
            if key in rows:
                raise ValueError("Duplicate alternate Advanced or Base identity")
            rows[key] = row
    return rows


def audit(archive, overlay, originals, side):
    columns = ("GAME_ID", "TEAM_ID", "PLAYER_ID") if side == "player" else ("GAME_ID", "TEAM_ID")
    path = f"qualified_slices/{SEASON}/raw/{side}_game_stats/{SEASON}.csv"
    controlled = csv.DictReader(StringIO(overlay.read(path).decode()))
    keys = {tuple(int(row[column.lower()]) for column in columns) for row in controlled}
    games = {key[0] for key in keys}
    advanced_name = f"{side}_game_logs_advanced.json.gz"
    base_name = f"{side}_game_logs_base.json.gz"
    document = read_original(archive, advanced_name, originals[advanced_name])
    if (
        document["parameters"]["MeasureType"] != "Advanced"
        or document["parameters"]["Period"] is not None
    ):
        raise ValueError("Expected the unsegmented Advanced endpoint response")
    advanced = by_key(document, columns, games)
    base = by_key(read_original(archive, base_name, originals[base_name]), columns, games)
    clock_deltas = [
        abs(advanced[key]["MIN"] - base[key]["MIN"]) for key in advanced.keys() & base.keys()
    ]
    fields = ["AST_PCT", "REB_PCT", "TM_TOV_PCT"]
    if side == "player":
        fields.append("USG_PCT")
    rates = {}
    for field in fields:
        values = [row[field] for row in advanced.values()]
        finite = [
            value
            for value in values
            if type(value) is int or (isinstance(value, Decimal) and value.is_finite())
        ]
        rates[field] = {
            "finite_rows": len(finite),
            "min": float(min(finite)),
            "max": float(max(finite)),
            "rows_over_one": sum(value > 1 for value in finite),
        }
    return {
        "official_due_games": len(games),
        "base_keys": len(keys),
        "advanced_keys": len(advanced),
        "missing_keys": len(keys - advanced.keys()),
        "extra_keys": len(advanced.keys() - keys),
        "clock_differences": sum(delta > 0 for delta in clock_deltas),
        "maximum_clock_difference_minutes": float(max(clock_deltas)),
        "clock_differences_over_three_seconds": sum(
            delta > Decimal("0.05") for delta in clock_deltas
        ),
        "native_rates": rates,
        "raw_advanced_sha256": originals[advanced_name]["sha256"],
    }


def main():
    originals = json.loads((ALTERNATE / "qualification.json").read_bytes())["originals"]
    packet = json.loads((SCOPE / "overlay/package.json").read_bytes())
    overlay_path = SCOPE / "overlay/overlay.zip"
    if sha256(overlay_path.read_bytes()).hexdigest() != packet["overlay_sha256"]:
        raise ValueError("Qualified scope overlay differs from its package")
    with (
        ZipFile(ALTERNATE / "alternate-originals.zip") as archive,
        ZipFile(overlay_path) as overlay,
    ):
        result = {
            "cutoff": "2026-12-03",
            "whole_game_only": True,
            "canonical_advanced_rows_accepted": 0,
            "audit": {
                side: audit(archive, overlay, originals, side) for side in ("player", "team")
            },
        }
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
