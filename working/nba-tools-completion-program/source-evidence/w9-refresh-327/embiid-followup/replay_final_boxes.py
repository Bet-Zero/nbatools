"""Rebuild a scratch Dec 4 participation-only candidate from four original Final Boxes."""

import argparse
import json
import os
import shutil
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pandas as pd
from pypdf import PdfReader

from nbatools.api_handlers import natural_query_payload, structured_query_payload
from nbatools.commands._seasons import request_calendar
from nbatools.commands.pipeline.pull_player_game_availability import backfill
from nbatools.commands.pipeline.pull_rosters import normalize_columns
from nbatools.data_source import reset_data_source_cache
from nbatools.qualified_slices import RECEIPT, build_receipt, directory
from tests import cloud_w9_embiid_final_boxes_real_data as selector
from tools.availability_overlay import binding, preserve_cells, verify_append
from tools.prepare_qualified_slice_package import prepare

SEASON, KIND = "2026-27", "Regular Season"
SUFFIX = "2026-27_regular_season"
BASE = "qualified-current-core-2026-v2-20261205"
BASE_SHA = "e7197ef1ff629a101af686b2d70618d1cf8f70c7a41de89823e01c1d739b4957"
ROSTER_SHA = "bb0a04706ca40ae2250f5d9595381099a2c335d84720a4b6a818a40ea18510ad"
REQUEST_SHA = "40508b6cc0d90658775d451bd2abffde5fbd4823e4de53a6b58ca0d778d6dc05"
PREFIX = Path("acquired_data/w9-embiid-final-boxes")
PHI, EMBIID = 1610612755, 203954
OBS = Path("raw/player_game_availability") / f"{SUFFIX}.csv"
SOURCES = Path("raw/player_game_availability_sources")
MANIFEST = Path("metadata/generation_manifest.json")
GAMES = list(selector.GAMES)


def digest(raw):
    return sha256(raw).hexdigest()


def receipt_bytes(doc):
    return (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()


def instant(value):
    stamp = datetime.fromisoformat(value)
    assert stamp.tzinfo is not None
    return stamp.astimezone(UTC)


def verified_capture(path, expected_sha):
    # Artifact files are untrusted. Check the reviewed ZIP and read exact bounded paths.
    assert path.stat().st_size < 16_000_000 and digest(path.read_bytes()) == expected_sha
    with ZipFile(path) as bundle:
        members = bundle.namelist()
        assert len(members) == len(set(members))

        def read(relative, max_size=100_000):
            item = bundle.getinfo((PREFIX / relative).as_posix())
            assert 0 < item.file_size <= max_size
            return bundle.read(item)

        request_raw = read("request.json")
        assert digest(request_raw) == REQUEST_SHA
        request = json.loads(request_raw)
        assert request == selector.checked_request()
        assert json.loads(read("batch.json")) == {
            "failures": {},
            "canonical_writes": 0,
            "production_writes": 0,
        }
        objects = {}
        proof = {}
        for case in request["sources"]:
            game_id, url = case["game_id"], case["url"]
            capture_raw = read(f"{game_id}/capture.json")
            capture = json.loads(capture_raw)
            assert capture["game_id"] == game_id and capture["request_sha256"] == REQUEST_SHA
            assert capture["source_url"] == capture["response_url"] == url
            assert (capture["redirects_followed"], capture["attempts"], capture["http_status"]) == (
                0,
                1,
                200,
            )
            assert capture["original_retained"] and capture["pdf_parsed"]
            assert capture["page_count"] == 1
            assert capture["canonical_writes"] == capture["production_writes"] == 0
            assert "application/pdf" in capture["response_headers"]["Content-Type"].lower()
            key = capture["sha256"]
            filename = f"{key}.pdf"
            assert capture["raw_file"] == filename
            raw = read(f"{game_id}/{filename}", selector.transport.LIMIT)
            assert len(raw) == capture["size_bytes"] and digest(raw) == key
            selector._check_final_box(case, raw)
            ref = f"{Path(url).stem}.json"
            accepted_raw = read(f"{game_id}/{ref}")
            accepted = json.loads(accepted_raw)
            assert accepted == {
                "raw_file": filename,
                "retrieved_at": capture["finished_at"],
                "sha256": key,
                "size_bytes": len(raw),
                "source_url": url,
            }
            tip = instant(case["tip_utc"])
            captured = instant(accepted["retrieved_at"])
            metadata = PdfReader(BytesIO(raw), strict=True).metadata
            creation = metadata.creation_date if metadata else None
            clocks = {}
            if creation and creation.tzinfo is not None:
                clocks["pdf_created_at"] = creation.astimezone(UTC)
            last_modified = capture["response_headers"].get("Last-Modified")
            if last_modified:
                modified = parsedate_to_datetime(last_modified)
                assert modified.tzinfo is not None
                clocks["http_last_modified"] = modified.astimezone(UTC)
            assert clocks and all(
                tip < source_clock <= captured for source_clock in clocks.values()
            )
            objects[filename] = raw
            objects[ref] = accepted_raw
            objects[f"{game_id}.official-final-box-capture.json"] = capture_raw
            proof[game_id] = {
                "source_url": url,
                "sha256": key,
                "tip_utc": case["tip_utc"],
                **{label: value.isoformat() for label, value in clocks.items()},
            }
        assert proof.keys() == selector.GAMES.keys()
        return objects, request_raw, proof


def stage_overlay(stage, exact_manifest, objects, request_raw, roster_raw):
    bound = {item["path"]: item for item in json.loads(exact_manifest)["files"]}
    prefix = directory(SEASON, KIND)
    for path in stage.rglob("*"):
        if path.is_file():
            name = str(prefix / path.relative_to(stage))
            raw = path.read_bytes()
            assert (len(raw), digest(raw)) == (bound[name]["size_bytes"], bound[name]["sha256"])
    assert digest(roster_raw) == ROSTER_SHA
    source = json.loads(roster_raw)
    roster = next(result for result in source["resultSets"] if result["name"] == "CommonTeamRoster")
    frame = pd.DataFrame(roster["rowSet"], columns=roster["headers"])
    assert set(frame.TeamID) == {PHI} and set(frame.SEASON) == {"2026"}
    roster_path = stage / "raw/rosters/2026-27.csv"
    roster_path.parent.mkdir()
    normalize_columns(frame, SEASON, PHI, "PHI").to_csv(roster_path, index=False)
    lineage = OBS.with_suffix(".imports.json")
    before = (stage / OBS).read_bytes()
    old_lineage = (stage / lineage).read_bytes()
    assert {str(int(game)) for game in GAMES}.isdisjoint(json.loads(old_lineage))
    cache = stage.parent / "official-originals"
    cache.mkdir()
    for name, raw in objects.items():
        (cache / name).write_bytes(raw)
    new = backfill(
        SEASON,
        KIND,
        root=stage,
        source="report",
        cached_reports=cache,
        game_ids=[int(game) for game in GAMES],
        imported_team_ids=[PHI],
    )
    roster_path.unlink()
    roster_path.parent.rmdir()
    appended = new[new.game_id.isin(GAMES)]
    exact = appended[appended.player_id.eq(EMBIID)]
    assert set(appended.team_id) == {PHI}
    assert len(exact) == len(GAMES) and set(exact.game_id) == set(GAMES)
    assert exact.participation_state.eq("did_not_play").all() and exact.source_minutes.isna().all()
    spec = binding(before, GAMES, added_records=len(appended))
    preserved = preserve_cells(str(OBS), before, (stage / OBS).read_bytes(), spec)
    (stage / OBS).write_bytes(preserved)
    verify_append(
        str(lineage),
        old_lineage,
        (stage / lineage).read_bytes(),
        binding(old_lineage, GAMES, added_records=len(GAMES)),
    )
    for name, raw in objects.items():
        path = stage / SOURCES / name
        if path.exists():
            assert path.read_bytes() == raw
        else:
            path.write_bytes(raw)
    (stage / SOURCES / f"{ROSTER_SHA}.official-identity-roster.json").write_bytes(roster_raw)
    (stage / SOURCES / f"{REQUEST_SHA}.official-final-box-request.json").write_bytes(request_raw)
    previous = json.loads((stage / RECEIPT).read_bytes())
    receipt = build_receipt(
        stage,
        season=SEASON,
        kind=KIND,
        through=previous["through"],
        observed_at=previous["observed_at"],
        source_as_of=previous["source_as_of"],
        source_schedule_sha256=previous["source_schedule_sha256"],
        datasets=tuple(row["name"] for row in previous["validation"]["datasets"]),
        unqualified_metrics=previous["unqualified_metrics"],
    )
    old_parts = previous.pop("supplemental_files")
    new_parts = receipt["supplemental_files"]
    assert {k: v for k, v in receipt.items() if k != "supplemental_files"} == previous
    expected_changed = {str(OBS), str(lineage)}
    assert set(old_parts) <= set(new_parts)
    assert {k for k, v in old_parts.items() if new_parts[k] != v} == expected_changed
    (stage / RECEIPT).write_bytes(receipt_bytes(receipt))
    return appended.groupby("game_id").size().to_dict()


def approved_queries(validation, runtime):
    runtime.mkdir()
    (runtime / "data").symlink_to(validation, target_is_directory=True)
    os.environ["DATA_SOURCE"] = "local"
    os.environ["NBATOOLS_DATA_ROOT"] = str(runtime)
    for var in ("NBATOOLS_DATA_GENERATION", "NBATOOLS_DATA_GENERATION_MANIFEST_SHA256"):
        os.environ.pop(var, None)
    reset_data_source_cache()
    query = "Tyrese Maxey stats without Joel Embiid in 2026-27"
    with request_calendar(date(2026, 12, 5)):
        without = natural_query_payload(query)
        alongside = structured_query_payload(
            "player_game_summary",
            {"player": "Tyrese Maxey", "season": SEASON, "with_player": "Joel Embiid"},
        )
        dec2 = natural_query_payload("Tyrese Maxey stats without Joel Embiid on December 2 2026")
        historic = natural_query_payload("Lakers record in 2025-26")
        unavailable = natural_query_payload("76ers turnovers in 2026-27")
    return {
        label: {
            "status": answer["result_status"],
            "reason": answer["result_reason"],
            "cutoff": answer["current_through"],
            "summary": answer["result"]["sections"].get("summary", [])[:1],
        }
        for label, answer in (
            ("without", without),
            ("alongside", alongside),
            ("dec2", dec2),
            ("historical", historic),
            ("team_turnovers", unavailable),
        )
    }


def check_answer_delta(before, after):
    assert before["without"]["status"] == "no_result"
    assert all(before[k] == after[k] for k in before if k != "without")
    sans = after["without"]
    assert sans["status"] == "ok" and sans["cutoff"] == "2026-12-04"
    (row,) = sans["summary"]
    assert tuple(
        row[key] for key in ("games", "pts_sum", "reb_sum", "ast_sum", "wins", "losses", "pts_avg")
    ) == (7, 189, 32, 39, 4, 3, 27)
    (alongside,) = after["alongside"]["summary"]
    assert alongside["games"] == 16 and alongside["pts_avg"] == 23.688
    (historical,) = after["historical"]["summary"]
    assert (historical["games"], historical["wins"], historical["losses"]) == (82, 53, 29)
    assert after["team_turnovers"]["status"] == "no_result"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", required=True, type=Path)
    parser.add_argument("--capture-sha256", required=True)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--roster", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--generation", default="qualified-current-core-2026-maxey-embiid-local")
    args = parser.parse_args()
    objects, request_raw, proof = verified_capture(args.capture, args.capture_sha256)
    exact = (args.base / "shared-manifest.json").read_bytes()
    assert digest(exact) == BASE_SHA and json.loads(exact)["generation_id"] == BASE
    base = args.base / "publication/validation/generations" / BASE
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=False)
    scope = directory(SEASON, KIND)
    stage = work / scope.name
    shutil.copytree(base / scope, stage)
    counts = stage_overlay(stage, exact, objects, request_raw, args.roster.read_bytes())
    artifacts = work / "packet"
    artifacts.mkdir()
    overlay = artifacts / "overlay.zip"
    with ZipFile(overlay, "w") as bundle:
        for path in sorted(p for p in stage.rglob("*") if p.is_file()):
            item = ZipInfo(str(scope / path.relative_to(stage)))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            item.compress_type = ZIP_DEFLATED
            bundle.writestr(item, path.read_bytes())
    (artifacts / "package.json").write_bytes(
        receipt_bytes(
            {
                "schema_version": 1,
                "generation_id": args.generation,
                "base_generation": BASE,
                "base_manifest_sha256": BASE_SHA,
                "season": SEASON,
                "season_type": KIND,
                "overlay_sha256": digest(overlay.read_bytes()),
            }
        )
    )
    local_base = work / "base"
    shutil.copytree(base, local_base)
    (local_base / MANIFEST).write_bytes(exact)
    compose = work / "compose"
    result = prepare(artifacts, compose, args.generation, base_data=local_base)
    before = approved_queries(base.parent.parent, work / "source-runtime")
    after = approved_queries(compose / "validation", work / "candidate-runtime")
    check_answer_delta(before, after)
    (work / "proof.json").write_bytes(
        receipt_bytes(
            {
                "base_generation": BASE,
                "shared_base_manifest_sha256": BASE_SHA,
                "scratch_generation": args.generation,
                "local_manifest_sha256": result.manifest_sha256,
                "capture_sha256": args.capture_sha256,
                "request_sha256": REQUEST_SHA,
                "identity_only_roster_sha256": ROSTER_SHA,
                "source_reports": proof,
                "added_phi_rows_by_game": counts,
                "before": before,
                "after": after,
                "overlay_sha256": digest(overlay.read_bytes()),
                "remote_writes": 0,
            }
        )
    )


if __name__ == "__main__":
    main()
