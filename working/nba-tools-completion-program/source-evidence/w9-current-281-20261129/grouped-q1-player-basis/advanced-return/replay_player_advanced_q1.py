"""Reconcile the fixed one-request NBA Player Advanced Q1 return offline."""

import argparse
from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from tools.collect_rollover_readiness_laptop import _check_grouped_response
from tools.qualify_period_rates import game_basis

EVIDENCE = Path("working/nba-tools-completion-program/source-evidence")
PLAYER = EVIDENCE / "w9-current-281-20261129/grouped-q1-player-basis"
ROLLOVER = EVIDENCE / "rollover-2026-27"
RETURN_SHA = "f7409317fa5709a49e94f2412dd1a956a099b1889dc1d43cf01c4c60ac5ba18e"
REQUEST_SHA = "8c25319c0cef682197db34627192641b85935a7e0b192d2998a9cc93a1e18f4d"
REQUEST_FILE_SHA = "be4171275bc283ca63ac1420b28d708ae7c2a4301aa4bdb32081ad1fbe25abc1"
BASE_RECEIPT_SHA = "3509f9d856b895765547bdada6e31dcfcf446a32289f29e513a799d6e204aa20"
BASE_COLLECTION_SHA = "4b0acf9ddd9e5a98eda7f4c6eb04f18d63845a2f6791afdcba0f331c17438a53"
BODY_SHA = "241e087d2cf3b80e9afc01ecc5350e1a6d2abbd413410d970a083ae42c13e54d"
ADVANCED_MEMBER = "sources/playergamelogs_advanced_q1.json"
BASE_MEMBER = "sources/playergamelogs_base_q1.json"
EXACT_CLOCK_REJECTION = "Grouped source clock differs from held Q1 evidence"
BOX_COLUMNS = {
    "AST_PCT": "assistPercentage",
    "OREB_PCT": "offensiveReboundPercentage",
    "DREB_PCT": "defensiveReboundPercentage",
    "REB_PCT": "reboundPercentage",
    "TM_TOV_PCT": "turnoverRatio",
    "USG_PCT": "usagePercentage",
    "POSS": "possessions",
    "OFF_RATING": "offensiveRating",
    "DEF_RATING": "defensiveRating",
    "NET_RATING": "netRating",
    "TS_PCT": "trueShootingPercentage",
    "EFG_PCT": "effectiveFieldGoalPercentage",
    "PACE": "pace",
    "PIE": "PIE",
}
BOX_CAPTURES = (
    ("0022600006", "partial-capture-20261103", "", "a3a1ae28ffa1206bc878aa2f22018d382b40e0272359f911c38a97675cd14d25"),
    ("0022600007", "partial-capture-20261103", "", "04d58b38de945fbc17a05dc7cc240fad63362f0c999553d519b9bf79ffcbff2a"),
    ("0022600007", "incremental-return-20261104", "_range2", "22684383ae8614b8675c1f0986e1a8707fd16f98f67e81a9a6d64c266b12e165"),
)
BOX_ARCHIVES = {
    "partial-capture-20261103": "03ee634189d3f245badbd0baadc60ddaeac4b9efd978c5d2bd62d02aa7d4ceb3",
    "incremental-return-20261104": "d98ddb5f8b5f3ac7c288abed786b92c6ff3474b7fd97cdc0dead58b87c7736ab",
}


def digest(body):
    return sha256(body).hexdigest()


def seal(path, expected):
    body = path.read_bytes()
    assert digest(body) == expected, f"Changed input {path}"
    return body


def table(document):
    native, = document["resultSets"]
    assert native["name"] == "PlayerGameLogs" and len(set(native["headers"])) == len(native["headers"])
    rows = {}
    for values in native["rowSet"]:
        row = dict(zip(native["headers"], values, strict=True))
        key = tuple(row[k] for k in ("GAME_ID", "TEAM_ID", "PLAYER_ID"))
        assert key not in rows
        rows[key] = row
    return rows


def read_return(path, request):
    raw = seal(path, RETURN_SHA)
    names = {"acquisition.json", "sources/capture-attempt.json", ADVANCED_MEMBER, "collection-manifest.json"}
    with ZipFile(BytesIO(raw)) as archive:
        info = archive.infolist()
        assert len(info) == 4 and {member.filename for member in info} == names
        assert sum(member.file_size for member in info) == 71617 and archive.testzip() is None
        assert all(not member.flag_bits & 1 and not member.is_dir() for member in info)
        bodies = {name: archive.read(name) for name in names}
    manifest = json.loads(bodies["collection-manifest.json"])
    meta = json.loads(bodies["acquisition.json"])
    assert bodies["acquisition.json"] == bodies["sources/capture-attempt.json"]
    assert manifest["request"] == meta["request"] == request
    assert manifest["request_sha256"] == meta["request_sha256"] == REQUEST_SHA
    assert manifest["production_writes"] == meta["production_writes"] == 0
    assert set(manifest["files"]) == names - {"collection-manifest.json"}
    for name, expected in manifest["files"].items():
        assert expected == {"bytes": len(bodies[name]), "sha256": digest(bodies[name])}
    attempt, = meta["attempts"]
    job, = request["jobs"]
    assert attempt["job"] == job and attempt["parameters"] == job["parameters"]
    assert attempt["endpoint"] == job["endpoint"] == "playergamelogs"
    assert attempt["url"] == "https://stats.nba.com/stats/playergamelogs"
    assert attempt["source_file"] == job["source_file"] == ADVANCED_MEMBER
    assert attempt["response_bytes"] == 15197 and attempt["response_sha256"] == digest(bodies[ADVANCED_MEMBER]) == BODY_SHA
    assert attempt["attempts"] == request["maximum_requests"] == request["attempts_per_job"] == 1
    assert attempt["timeout_seconds"] == request["timeout_seconds"] == 30
    assert attempt["http_status"] == 200 and attempt["response_complete"] is True
    assert attempt["transport_complete"] is False and meta["transport_finished"] is False
    assert meta["canonical_period_accepted"] is False and meta["unattempted_jobs"] == []
    assert meta["stop_reason"] == "failure_return_output_do_not_retry"
    assert attempt["grouped_q1_check"] == {"passed": False, "detail": EXACT_CLOCK_REJECTION}
    elapsed = datetime.fromisoformat(attempt["finished_at"]) - datetime.fromisoformat(attempt["started_at"])
    assert 0 < elapsed.total_seconds() < request["maximum_elapsed_seconds"] == 40
    return bodies[ADVANCED_MEMBER], meta, elapsed.total_seconds(), manifest["files"]


def independent_bases(repo, receipt):
    results = {}
    for game, sources in receipt["originals"].items():
        raw = seal(repo / sources["play_by_play_archive_path"], sources["play_by_play_archive_sha256"])
        with ZipFile(BytesIO(raw)) as archive:
            pbp = archive.read(sources["play_by_play_archive_member"])
        assert digest(pbp) == sources["play_by_play_sha256"]
        whole = seal(repo / sources["whole_game_traditional_path"], sources["whole_game_traditional_sha256"])
        counts, _, _, periods = game_basis(pbp, whole, {1})
        assert periods[1]["errors"] == {}
        results[game] = counts, periods[1]
    return results


def rounded(value, increment):
    return (Decimal(value.numerator) / Decimal(value.denominator)).quantize(Decimal(increment), rounding=ROUND_HALF_UP)


def verify_box_custody(repo, grouped):
    matches = []
    for game, capture, ending, member_sha in BOX_CAPTURES:
        path = ROLLOVER / capture / "collection.zip"
        member = f"sources/boxscoreadvancedv3_{game}_q1{ending}.json"
        with ZipFile(BytesIO(seal(repo / path, BOX_ARCHIVES[capture]))) as archive:
            raw = archive.read(member)
        assert digest(raw) == member_sha
        box = json.loads(raw, parse_float=Decimal)["boxScoreAdvanced"]
        paired = set()
        for name in ("homeTeam", "awayTeam"):
            side = box[name]
            for player in side["players"]:
                key = (game, side["teamId"], player["personId"])
                if key not in grouped:
                    continue
                paired.add(key)
                stats = player["statistics"]
                assert all(grouped[key][a] == stats[b] for a, b in BOX_COLUMNS.items())
        assert paired == {key for key in grouped if key[0] == game}
        matches.append({"game_id": game, "archive": path.as_posix(), "archive_sha256": BOX_ARCHIVES[capture],
                        "member": member, "member_sha256": member_sha, "rows": len(paired),
                        "matching_cells": len(paired) * len(BOX_COLUMNS)})
    return matches


def run(repo, upload):
    request = json.loads(seal(repo / PLAYER / "player-advanced-request.json", REQUEST_FILE_SHA))
    assert digest(json.dumps(request, separators=(",", ":"), sort_keys=True).encode()) == REQUEST_SHA
    receipt = json.loads(seal(repo / PLAYER / "reconciled-grouped-player-q1.json", BASE_RECEIPT_SHA))
    assert request["reconciled_grouped_player_q1_sha256"] == BASE_RECEIPT_SHA
    assert request["verified_grouped_team_basis_sha256"] == receipt["earlier_team_proof_sha256"]
    assert request["jobs"][0] == receipt["advanced_unattempted_job"]
    with ZipFile(BytesIO(seal(repo / PLAYER / "collection.zip", BASE_COLLECTION_SHA))) as archive:
        base_body = archive.read(BASE_MEMBER)
    assert digest(base_body) == receipt["base_body_sha256"] == request["verified_grouped_player_base_sha256"]
    body, meta, elapsed, files = read_return(upload, request)
    try:
        _check_grouped_response(json.loads(body), request["jobs"][0], request["grouped_q1_oracle"])
    except ValueError as exc:
        assert str(exc) == EXACT_CLOCK_REJECTION
    else:
        raise AssertionError("Previously recorded strict numeric clock failure was not reproduced")

    base, advanced = (table(json.loads(raw, parse_float=Decimal)) for raw in (base_body, body))
    oracle = {tuple(r[:3]): Fraction(str(r[3])) for r in request["grouped_q1_oracle"]["player"]}
    assert set(base) == set(advanced) == {k for k, s in oracle.items() if s > 0} and len(base) == 34
    games = independent_bases(repo, receipt)
    box = verify_box_custody(repo, advanced)
    expected_shared = ("SEASON_YEAR", "GAME_DATE", "PLAYER_NAME", "TEAM_NAME", "TEAM_ABBREVIATION", "MATCHUP", "WL", "AVAILABLE_FLAG", "TEAM_COUNT", "MIN_SEC", "FGM", "FGA")
    checked, failed_clock = [], []
    time_totals = defaultdict(lambda: [Fraction(0), Fraction(0), 0])
    for key, native in sorted(advanced.items()):
        game, team, player = key
        old = base[key]
        counts, basis = games[game]
        assert all(old[field] == native[field] for field in expected_shared)
        assert native["FGM"] == counts[1, team, player, "fgm"] and native["FGA"] == counts[1, team, player, "fga"]
        seconds = basis["clocks"][team][player]
        assert seconds == oracle[key]
        assert abs(Fraction(str(old["MIN"])) * 60 - seconds) <= Fraction("0.01")
        assert native["MIN"] == rounded(seconds / 60, "0.1")
        minute, second = divmod(int(rounded(seconds, "1")), 60)
        assert native["MIN_SEC"] == f"{minute}:{second:02d}"
        numeric_seconds = Fraction(native["MIN"]) * 60
        diff = numeric_seconds - seconds
        totals = time_totals[game, team]
        totals[0] += seconds
        totals[1] += numeric_seconds
        totals[2] += 1
        identity = {"game_id": game, "team_id": team, "player_id": player, "player_name": native["PLAYER_NAME"]}
        if abs(diff) > Fraction("0.01"):
            failed_clock.append(dict(identity, exact_seconds=str(seconds), numeric_seconds=str(numeric_seconds),
                                     delta_seconds=str(diff), advanced_min_sec=native["MIN_SEC"]))
        tov = counts[1, team, player, "tov"]
        ast = counts[1, team, player, "ast"]
        involvement = counts[1, team, player, "fga"] + tov + basis["trips"][player]
        pairs = {
            "AST_PCT": (ast, basis["teammate_fgm"][player]),
            "REB_PCT": (counts[1, team, player, "reb"], basis["rebound_chances"][player]),
            "TM_TOV_PCT": (tov, involvement + ast),
            "USG_PCT": (involvement, sum(player in play["players"] for play in basis["plays"] if play["team_id"] == team)),
        }
        rates = {}
        for field, (numerator, denominator) in pairs.items():
            assert 0 <= numerator <= denominator
            ratio = Fraction(numerator, denominator) if denominator else Fraction(0)
            divisor = 100 if field == "TM_TOV_PCT" else 1
            normalized = Decimal(native[field]) / divisor
            assert rounded(ratio, "0.001") == normalized
            rates[field] = {"numerator": numerator, "denominator": denominator, "exact_ratio": str(ratio),
                            "reported": str(native[field]), "divisor": divisor}
        checked.append(dict(identity, rates=rates))
    assert len(failed_clock) == 22 and all(value[0] == 3600 for value in time_totals.values())
    sums = {team: sums[1] for (_, team), sums in time_totals.items()}
    assert sums == {1610612739: 3612, 1610612755: 3600, 1610612743: 3600, 1610612760: 3612}
    return {
        "scope": {"games": sorted(games), "game_date": "2026-10-22", "period": 1,
                  "season": "2026-27", "season_type": "Regular Season", "required_positive_player_rows": 34},
        "acquisition": {"zip_sha256": RETURN_SHA, "request_file_sha256": REQUEST_FILE_SHA, "canonical_request_sha256": REQUEST_SHA,
                        "files": files, "report": meta["attempts"][0], "elapsed_seconds": elapsed,
                        "sdk": meta["nba_api_version"], "stop_reason": meta["stop_reason"]},
        "previous_evidence": {"base_collection_sha256": BASE_COLLECTION_SHA, "base_receipt_sha256": BASE_RECEIPT_SHA,
                              "base_body_sha256": digest(base_body), "independent_pbp_and_traditional": receipt["originals"]},
        "reconciliation": {
            "collector_clock_gate_passed": False, "collector_clock_tolerance_seconds": 0.01,
            "collector_clock_failure_replayed": EXACT_CLOCK_REJECTION, "rate_qualification_threshold_changed": False,
            "exact_base_clock_rows": 34, "advanced_tenth_minute_display_rows": 34, "matching_min_sec_rows": 34,
            "advanced_fgm_fga_cells_independently_matched": 68,
            "raw_advanced_min_outside_exact_clock_tolerance": failed_clock,
            "team_clocks": [{"game_id": game, "team_id": team, "pbp_seconds": str(values[0]),
                             "sum_advanced_min_seconds": str(values[1]), "player_rows": values[2]}
                            for (game, team), values in sorted(time_totals.items())],
        },
        "native_box_custody": {"field_mapping": BOX_COLUMNS, "comparisons": box},
        "statistical_qualification": {"four_rate_cells_independently_matched": 136,
                                      "ratio_precision": "0.001", "player_tm_tov_pct_source_units": "percentage points", "rows": checked},
        "remaining_limits": {"canonical_period_rows_admitted": 0, "production_writes": 0, "network_replays": 0,
                             "covered_team_advanced_or_other_windows": False, "whole_game_or_season_units_promoted": False,
                             "readiness_or_24h_freshness_accepted": False},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("upload", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.repo, args.upload), indent=2, sort_keys=True))
