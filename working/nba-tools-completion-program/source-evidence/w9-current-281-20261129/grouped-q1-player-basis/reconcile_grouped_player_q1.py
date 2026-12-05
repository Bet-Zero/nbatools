"""Reconcile the returned grouped Player Base bytes without restoring or promoting data."""

import argparse
import json
import stat
from collections import defaultdict
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from tools import collect_rollover_readiness_laptop as collector
from tools.period_event_evidence import clock_facts, period_facts

COLLECTION_SHA = "4b0acf9ddd9e5a98eda7f4c6eb04f18d63845a2f6791afdcba0f331c17438a53"
REQUEST_SHA = "7088d22d8d6210cd2262cb2515b8522e400729362292c2468e3b400746e5f9ae"
BASE_SHA = "443a6539fea20e85d7b9aa01038bd00b6b3848d0c8fee300515cc704d6708a50"
TEAM_PROOF_SHA = "6613299c8017404a01ca69836306762fd56c49b3e332de23ab3d0286e2066f8c"
CONTRACT_SHA = "7dbef5170b5f96772483d503a5b9131a3b32fef5f1f3d39f558a54cc4d3e1426"
CLOCK_ERROR = "Grouped source clock differs from held Q1 evidence"
BASE_FILE = "sources/playergamelogs_base_q1.json"
SUMMARY = "collection-manifest.json"
MEMBERS = {"acquisition.json", "sources/capture-attempt.json", BASE_FILE, SUMMARY}
EVIDENCE = Path("working/nba-tools-completion-program/source-evidence")
TEAM = EVIDENCE / "w9-current-281-20261129/grouped-q1-team-basis"
PRIOR = EVIDENCE / "rollover-2026-27"

CLOCK_ORIGINALS = {
    "0022600006": (
        TEAM / "official-source-originals.zip",
        "9494fd219ecc9ccf895854e5142ce45d6b410abb79bc7e48bf8695476a7582d9",
        "0022600006-playbyplayv3.json",
        "85b668a1b1cf223b7cc4e824d9a81c9c6c17e2a1c5fbabdccaab73fb591001c7",
        "19c725fe87a98f1530e17c94dbe7a9ce7cd00fb3a63d3a4566559e5746f8a290",
    ),
    "0022600007": (
        PRIOR / "count-credit-20261104/source-originals.zip",
        "d00be79b6e0f5b93f0baffab47e12525f563cca09adff6d30ce08fee7526a558",
        "0022600007.json",
        "b98b68793a9eb8351676661392704d0fb42c2522011eb26659c07872b8e3f3c0",
        "67d44cac46a6e5f44251eecbe135786485364acabe53220dc57e9d2d26bf8c51",
    ),
}

PRECISION_WITNESSES = {
    ("0022600007", 1610612743, 1631128): {
        "held_seconds": 556,
        "exact_seconds": Fraction("555.8"),
        "action_ids": [89, 115],
        "basis": "started; left at 2:53; returned at 8.8 seconds",
    },
    ("0022600007", 1610612743, 201942): {
        "held_seconds": 307,
        "exact_seconds": Fraction("307.2"),
        "action_ids": [57, 115],
        "basis": "entered at 5:16; left at 8.8 seconds",
    },
}


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def digest(raw):
    return sha256(raw).hexdigest()


def sealed(path, expected):
    raw = path.read_bytes()
    require(digest(raw) == expected, f"Original differs: {path.name}")
    return raw


def checked_collection(path, request):
    raw = sealed(path, COLLECTION_SHA)
    require(len(raw) == 10069, "Collection compressed size differs")
    with ZipFile(BytesIO(raw)) as archive:
        infos = archive.infolist()
        require(
            len(infos) == len(MEMBERS)
            and {x.filename for x in infos} == MEMBERS
            and sum(x.file_size for x in infos) == 70884
            and archive.testzip() is None,
            "Collection archive is incomplete or out of contract",
        )
        for item in infos:
            mode = stat.S_IFMT(item.external_attr >> 16)
            require(
                (
                    mode == stat.S_IFREG
                    or (item.filename == SUMMARY and mode == 0)
                ) and not item.flag_bits & 1,
                "Collection contains a nonregular or encrypted member",
            )
        manifest = json.loads(archive.read(SUMMARY))
        acquisition = archive.read("acquisition.json")
        require(acquisition == archive.read("sources/capture-attempt.json"), "Capture receipt differs")
        report = json.loads(acquisition)
        require(
            manifest["schema_version"] == 1
            and manifest["request"] == report["request"] == request
            and manifest["request_sha256"] == report["request_sha256"] == CONTRACT_SHA
            and manifest["production_writes"] == report["production_writes"] == 0
            and set(manifest["files"]) == MEMBERS - {SUMMARY},
            "Embedded request or custody manifest differs",
        )
        for name, entry in manifest["files"].items():
            member = archive.read(name)
            require(len(member) == entry["bytes"] and digest(member) == entry["sha256"],
                    f"Collection data custody differs: {name}")
        attempt, = report["attempts"]
        base, advanced = request["jobs"]
        started = datetime.fromisoformat(attempt["started_at"])
        finished = datetime.fromisoformat(attempt["finished_at"])
        body = archive.read(BASE_FILE)
        require(
            attempt["job"] == base
            and attempt["url"] == "https://stats.nba.com/stats/playergamelogs"
            and attempt["parameters"] == base["parameters"]
            and attempt["http_status"] == 200
            and attempt["source_file"] == base["source_file"] == BASE_FILE
            and 0 <= (finished - started).total_seconds() <= attempt["timeout_seconds"] == 30
            and attempt["attempts"] == 1
            and 0 < len(body) == attempt["response_bytes"] <= request["response_limit_bytes"]
            and digest(body) == attempt["response_sha256"] == BASE_SHA
            and attempt["response_complete"] is True
            and attempt["transport_complete"] is False
            and report["canonical_period_accepted"] is False
            and report["transport_finished"] is False
            and report["unattempted_jobs"] == [advanced]
            and report["stop_reason"] == "failure_return_output_do_not_retry"
            and attempt["grouped_q1_check"] == {"passed": False, "detail": CLOCK_ERROR},
            "Returned attempt does not bind the exact stopped Base and unattempted Advanced",
        )
    return body, attempt, report, manifest


def event_clocks(repo):
    clocks, originals, sides = {}, {}, {}
    for game, (path, zip_hash, member, body_hash, whole_hash) in CLOCK_ORIGINALS.items():
        with ZipFile(BytesIO(sealed(repo / path, zip_hash))) as archive:
            pbp = archive.read(member)
        require(digest(pbp) == body_hash, "Retained play-by-play body differs")
        whole_path = PRIOR / f"readiness-reassessment/sources/boxscoretraditionalv3_{game}.json"
        whole = sealed(repo / whole_path, whole_hash)
        box = json.loads(whole)["boxScoreTraditional"]
        final = {
            box[side]["teamId"]: box[side]["statistics"]["points"] for side in ("homeTeam", "awayTeam")
        }
        facts = period_facts(pbp, game_id=game, final_teams=final)
        teams = clock_facts(pbp, whole, period_report=facts, only_periods={1})[1]
        for team, members in teams.items():
            require(sum(members.values()) == 3600, "Q1 team clock denominator differs")
            sides[game, team] = facts["period_scores"][1][team]
            clocks.update({(game, team, player): sec for player, sec in members.items() if sec > 0})
        actions = {row["actionId"]: row for row in json.loads(pbp)["game"]["actions"]}
        action_ids = sorted({
            aid for key, proof in PRECISION_WITNESSES.items() if key[0] == game
            for aid in proof["action_ids"]
        })
        originals[game] = {
            "play_by_play_archive_path": path.as_posix(),
            "play_by_play_archive_sha256": zip_hash,
            "play_by_play_archive_member": member,
            "play_by_play_sha256": body_hash,
            "whole_game_traditional_path": whole_path.as_posix(),
            "whole_game_traditional_sha256": whole_hash,
            "official_final_team_points": final,
            "tenth_second_substitution_witnesses": [
                {key: actions[aid][key] for key in ("actionId", "period", "clock", "description")}
                for aid in action_ids
            ],
        }
    return clocks, originals, sides


def reconcile(repo, archive):
    request = json.loads(sealed(repo / TEAM / "player-followup-request.json", REQUEST_SHA))
    team_proof = sealed(repo / TEAM / "verification.json", TEAM_PROOF_SHA)
    require(request["verified_grouped_team_basis_sha256"] == digest(team_proof)
            and collector.validate_request(request) == CONTRACT_SHA, "Approved request identity differs")
    body, attempt, report, manifest = checked_collection(archive, request)
    original = json.loads(body)
    try:
        collector._check_grouped_response(original, request["jobs"][0], request["grouped_q1_oracle"])
    except ValueError as exc:
        require(str(exc) == CLOCK_ERROR, "Original verifier stopped for a different reason")
    else:
        raise ValueError("The original recorded precision stop did not reproduce")
    clocks, originals, sides = event_clocks(repo)
    document = json.loads(body, parse_float=Decimal)
    table, = document["resultSets"]
    require(len(set(table["headers"])) == len(table["headers"]), "Duplicate player schema labels")
    expected = {tuple(row[:3]): row[3:] for row in request["grouped_q1_oracle"]["player"]}
    require(len(expected) == 45, "Wrong original oracle key inventory")
    required = {key for key, row in expected.items() if row[0] > 0}
    received, emitted, changed = {}, [], {}
    totals = defaultdict(lambda: {"player_seconds": Fraction(0), "points": 0, "rows": 0})
    for values in table["rowSet"]:
        row = dict(zip(table["headers"], values, strict=True))
        key = tuple(row[col] for col in ("GAME_ID", "TEAM_ID", "PLAYER_ID"))
        require(key in required and key not in received, "Player Base has duplicate or extra keys")
        received[key] = row
        raw_seconds = Fraction(row["MIN"]) * 60
        prior, *counts = expected[key]
        exact = clocks[key]
        minute, second = map(int, row["MIN_SEC"].split(":"))
        require(abs(raw_seconds - exact) <= Fraction("0.01") and minute * 60 + second == prior,
                "Raw MIN or MIN_SEC differs from reconciled same-key clocks")
        require(counts == [row[col] for col in collector.BASE_COUNTS], "Player Base counts differ")
        if exact != prior:
            witness = PRECISION_WITNESSES[key]
            require((prior, exact) == (witness["held_seconds"], witness["exact_seconds"]),
                    "Unproved clock adjustment")
            changed[key] = {
                **witness, "exact_seconds": float(exact), "delta_seconds": float(exact - prior),
            }
        scope = totals[key[:2]]
        scope["player_seconds"] += exact
        scope["points"] += row["PTS"]
        scope["rows"] += 1
        emitted.append({
            "game_id": key[0], "team_id": key[1], "player_id": key[2],
            "name": row["PLAYER_NAME"], "source_min_literal": str(row["MIN"]),
            "source_min_sec": row["MIN_SEC"], "held_seconds": prior,
            "independent_clock_seconds": float(exact), "counts_matched": len(counts),
        })
    require(len(received) == 34 and received.keys() == clocks.keys() == required
            and changed.keys() == PRECISION_WITNESSES.keys(), "Exact positive Q1 key coverage differs")
    for key, row in totals.items():
        require(row["player_seconds"] == 3600 and row["points"] == sides[key], "Q1 side totals differ")
    refined = deepcopy(request["grouped_q1_oracle"])
    for values in refined["player"]:
        key = tuple(values[:3])
        if key in changed:
            values[3] = changed[key]["exact_seconds"]
    collector._check_grouped_response(original, request["jobs"][0], refined)
    return {
        "scope": "exact PlayerGameLogs Base Q1 diagnostic for two games on 2026-10-22",
        "base_scope_qualified": True,
        "canonical_period_rows_admitted": 0,
        "native_advanced_rows_accepted": 0,
        "production_writes": 0,
        "network_replays": 0,
        "collection_sha256": COLLECTION_SHA,
        "collection_files": manifest["files"],
        "request_file_sha256": REQUEST_SHA,
        "request_canonical_sha256": CONTRACT_SHA,
        "earlier_team_proof_sha256": TEAM_PROOF_SHA,
        "base_body_sha256": BASE_SHA,
        "capture_finished_at": report["finished_at"],
        "base_attempt": attempt,
        "advanced_status": "unattempted_after_original_whole_second_oracle_stopped",
        "advanced_unattempted_job": report["unattempted_jobs"][0],
        "clock_rule": {
            "operation": "native Base MIN versus complete NBA PBP clock",
            "existing_absolute_tolerance_seconds": 0.01,
            "existing_original_result": CLOCK_ERROR,
            "same_check_with_source_witnessed_precision": "passed",
            "numerical_tolerance_changed": False,
            "held_min_sec_displays_preserved": True,
        },
        "originals": originals,
        "expected_listed_oracle_rows": len(expected),
        "required_positive_rows": len(required),
        "returned_positive_rows": len(received),
        "all_count_cells_matched": len(emitted) * len(collector.BASE_COUNTS),
        "clock_precision_refinements": [
            {"game_id": game, "team_id": team, "player_id": player, **value}
            for (game, team, player), value in sorted(changed.items())
        ],
        "side_totals": [
            {"game_id": game, "team_id": team, **row, "player_seconds": int(row["player_seconds"])}
            for (game, team), row in sorted(totals.items())
        ],
        "player_rows": sorted(emitted, key=lambda p: (p["game_id"], p["team_id"], p["player_id"])),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("collection", type=Path)
    args = parser.parse_args()
    print(json.dumps(reconcile(args.repo, args.collection), indent=2, sort_keys=True))
