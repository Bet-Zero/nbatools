"""Check whether the two grouped Q1 captures change the held native inventory."""

import argparse
import csv
import json
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from tools.period_event_evidence import clock_facts, period_facts

GAMES = frozenset({22600006, 22600007})
COUNTS = "pts fgm fga fg3m fg3a ftm fta oreb dreb reb ast stl blk tov pf plus_minus".split()
PLAYER_HASH = "037797fd0c01245d798efda7fda41e5378bf802013cf2cd8c6fc719afb4e694e"
TEAM_HASH = "b2102bd2eb15fc428bdc605c35505da992ef377b82acd15ccb7dfea5ff3204b0"


def identity(row):
    return tuple(int(row[k]) for k in ("game_id", "team_id", "player_id"))


def unique(rows):
    indexed = {identity(row): row for row in rows}
    if len(indexed) != len(rows):
        raise ValueError("Duplicate player keys")
    return indexed


def sealed(raw, expected_sha):
    if sha256(raw).hexdigest() != expected_sha:
        raise ValueError("Retained input differs from the known SHA-256")
    return raw


def native_rows(root, family, expected_sha):
    raw = sealed((root / "raw" / family / "2026-27_regular_season.csv").read_bytes(), expected_sha)
    return [
        row for row in csv.DictReader(raw.decode().splitlines()) if int(row["game_id"]) in GAMES
    ]


def q1(row):
    return (row["period_family"], row["period_value"]) == ("quarter", "1")


def corroborate_clock_refinements(repo, candidate, source, changes):
    archive_path = repo / source["play_by_play_archive_path"]
    sealed(archive_path.read_bytes(), source["play_by_play_archive_sha256"])
    with ZipFile(archive_path) as archive:
        pbp = sealed(
            archive.read(source["play_by_play_archive_member"]), source["play_by_play_sha256"]
        )
    whole = sealed(
        (repo / source["whole_game_traditional_path"]).read_bytes(),
        source["whole_game_traditional_sha256"],
    )
    final = {int(team): points for team, points in source["official_final_team_points"].items()}
    box = json.loads(whole)["boxScoreTraditional"]
    sides = {box[side]["teamId"]: final[box[side]["teamId"]] for side in ("homeTeam", "awayTeam")}
    facts = period_facts(pbp, game_id="0022600007", final_teams=sides)
    if facts["periods"] != [1, 2, 3, 4]:
        raise ValueError("The exact event game has unexpected windows")
    clocks = clock_facts(pbp, whole, period_report=facts, only_periods={1, 2, 3, 4})
    raw_players = native_rows(
        candidate / "qualified_slices/2026-27_regular_season",
        "player_game_stats",
        "05c1f27c9dde0199794428ec85961eb5804a0f3400b8714bf73f771043b17a8d",
    )
    lookup = unique(raw_players)
    for row in changes:
        key = identity(row)
        seconds = [clocks[quarter][key[1]].get(key[2], 0) for quarter in facts["periods"]]
        held_game_clock = Fraction(lookup[key]["minutes"]) * 60
        if seconds[0] != Fraction(row["independently_verified_q1_seconds"]):
            raise ValueError("Exact Q1 clock and whole-game replay disagree")
        if abs(held_game_clock - sum(seconds)) > Fraction("0.01"):
            raise ValueError("Exact whole-game candidate clock and period replay disagree")
        row.update(
            independently_verified_h1_seconds=str(float(sum(seconds[:2]))),
            independently_verified_game_seconds=str(float(sum(seconds))),
            whole_game_candidate_clock_matched=True,
        )


def assess(repo, native, candidate):
    evidence = repo / "working/nba-tools-completion-program/source-evidence/w9-current-281-20261129"
    player = evidence / "grouped-q1-player-basis"
    base = json.loads((player / "reconciled-grouped-player-q1.json").read_bytes())
    advanced = json.loads(
        (player / "advanced-return/player-advanced-q1-reconciliation.json").read_bytes()
    )
    team = json.loads((evidence / "grouped-q1-team-basis/verification.json").read_bytes())
    with ZipFile(player / "collection.zip") as archive:
        raw = archive.read("sources/playergamelogs_base_q1.json")
    if sha256(raw).hexdigest() != base["base_body_sha256"]:
        raise ValueError("Grouped Base original changed")
    (table,) = json.loads(raw)["resultSets"]
    acquired = unique(
        [
            dict(zip((name.lower() for name in table["headers"]), values, strict=True))
            for values in table["rowSet"]
        ]
    )
    base_clocks = unique(base["player_rows"])
    rates = unique(advanced["statistical_qualification"]["rows"])
    all_player = native_rows(native, "player_game_period_stats", PLAYER_HASH)
    held = unique([row for row in all_player if q1(row)])
    positive = {key: row for key, row in held.items() if Decimal(row["minutes"]) > 0}
    if not positive.keys() == acquired.keys() == base_clocks.keys() == rates.keys():
        raise ValueError("The qualified positive Q1 populations differ")
    clock_changes = []
    native_float_representations = 0
    precision = Decimal(advanced["statistical_qualification"]["ratio_precision"])
    for key, snapshot in sorted(positive.items()):
        if any(Decimal(snapshot[col]) != Decimal(acquired[key][col]) for col in COUNTS):
            raise ValueError(f"Native and grouped Base counts differ for {key}")
        seconds = Decimal(snapshot["minutes"]) * 60
        exact = Decimal(str(base_clocks[key]["independent_clock_seconds"]))
        if abs(seconds - exact) > Decimal("0.01"):
            (half,) = [
                row
                for row in all_player
                if identity(row) == key
                and (row["period_family"], row["period_value"]) == ("half", "first")
            ]
            clock_changes.append(
                dict(
                    game_id=key[0],
                    team_id=key[1],
                    player_id=key[2],
                    player_name=snapshot["player_name"],
                    held_q1_minutes=snapshot["minutes"],
                    independently_verified_q1_seconds=str(exact),
                    held_h1_minutes=half["minutes"],
                )
            )
        for field, rate in rates[key]["rates"].items():
            value = Decimal(snapshot[field.removeprefix("TM_").lower()])
            ratio = Decimal(rate["reported"]) / rate["divisor"]
            expected = ratio.quantize(precision, rounding=ROUND_HALF_UP)
            if abs(value - expected) > Decimal("0.000000000000001"):
                raise ValueError(
                    f"Native and grouped source-precision rate differ for {key} {field}"
                )
            native_float_representations += value != expected
    corroborate_clock_refinements(repo, candidate, base["originals"]["0022600007"], clock_changes)
    difference = team["discrepancy"]
    all_team = native_rows(native, "team_game_period_stats", TEAM_HASH)
    held_team = [row for row in all_team if q1(row)]
    (tov,) = [
        row["tov"]
        for row in held_team
        if int(row["game_id"]) == int(difference["game_id"])
        and int(row["team_id"]) == difference["team_id"]
    ]
    if (
        int(tov) != difference["player_credited_total"]
        or difference["team_inclusive_total"] != int(tov) + 1
    ):
        raise ValueError("The exact period turnover basis differs from the retained witness")
    return {
        "games": sorted(GAMES),
        "player_native_q1_rows": len(held),
        "player_positive_keys_matched": len(positive),
        "base_counts_matched": len(positive) * len(COUNTS),
        "advanced_rate_cells_matched_at_source_precision": sum(
            len(r["rates"]) for r in rates.values()
        ),
        "native_float_serialization_differences": native_float_representations,
        "clock_refinements_for_future_review": clock_changes,
        "team_native_q1_rows": len(held_team),
        "team_q1_turnover_basis_conflict": dict(difference, retained_native_value=int(tov)),
        "held_player_sha256": PLAYER_HASH,
        "held_team_sha256": TEAM_HASH,
        "new_period_keys_qualified_for_coverage": 0,
        "canonical_rows_changed": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("native", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    print(json.dumps(assess(args.repo, args.native, args.candidate), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
