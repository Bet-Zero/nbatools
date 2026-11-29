"""Manual isolated freshness preparation; never uploads, publishes or prunes.

Default planning is offline. Execution requires an authenticated cloud backup,
uses existing acquisition/orchestration unchanged, and retains the input archive
on every failure. Production authorization and scheduling are separate.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from nbatools.commands.pipeline.generation_publication import (
    _build_staged_generation,
    validate_staged_generation,
)
from nbatools.commands.pipeline.generation_refresh import changed_data_files
from nbatools.commands.pipeline.official_schedule import normalize_official_schedule
from nbatools.commands.pipeline.orchestrator import current_refresh_season, refresh_season
from nbatools.generation_manifest import MANIFEST_PATH, plan_object_reuse
from tools.cloud_backup import restore_backup
from tools.readiness_refresh import SourceCache, git_blob

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class RetainedSchedule:
    cache: Path
    revision: str
    blob: str


def _read_retained_schedule(selection, season):
    if not all(re.fullmatch(r"[a-f0-9]{40}", pin) for pin in (selection.revision, selection.blob)):
        raise ValueError("Retained schedule needs the exact reviewed archive revision and blob")
    if not (selection.cache / "ledger.json").is_file():
        raise ValueError("Retained schedule cache ledger is missing")
    cache = SourceCache(selection.cache)
    cache.require_transport_unblocked()
    path = f"nba_stats/json/scheduleleaguev2/{int(season[:4]) + 1}.json"
    record = cache.mirror_record(path=path, blob=selection.blob, revision=selection.revision)
    if record is None:
        raise ValueError("Retained schedule does not bind the selected archive revision and path")
    raw = cache.read(record)
    if git_blob(raw) != selection.blob:
        raise ValueError("Retained schedule body differs from the selected archive blob")
    source_time = datetime.fromisoformat(json.loads(raw)["meta"]["time"])
    checked_at = datetime.now(UTC)
    if source_time.tzinfo is None or source_time > checked_at:
        raise ValueError("Retained schedule source as-of time is invalid")
    schedule = normalize_official_schedule(raw, season)
    return raw, {
        "path": path,
        "revision": selection.revision,
        "blob": selection.blob,
        "sha256": record["sha256"],
        "source_as_of": source_time.astimezone(UTC).isoformat(),
        "checked_at": checked_at.isoformat(),
        "scheduled_rows": len(schedule),
        "reported_finals": int(schedule["status"].eq("Final").sum()),
    }


def plan(season=None):
    season = season or current_refresh_season()
    if (
        not re.fullmatch(r"20[0-9]{2}-[0-9]{2}", season)
        or int(season[5:]) != (int(season[:4]) + 1) % 100
    ):
        raise ValueError("Invalid bounded NBA season")
    result = refresh_season(season, "Regular Season", dry_run=True)
    return {
        "season": season,
        "season_type": "Regular Season",
        "stages": [stage.name for stage in result.stages],
        "automatic_refresh": False,
        "production_publication": False,
        "required_route": "NBA Stats core pipelines; participation alternatives are narrower",
        "readiness": "plan-only; acquisition and validation required before candidate preparation",
    }


def prepare(archive, receipt, work, *, season=None, timeout=150, schedule=None):
    configuration = plan(season)
    if not 1 <= timeout <= 600:
        raise ValueError("Manual acquisition timeout must be between 1 and 600 seconds")
    work = Path(work).resolve()
    if work.exists():
        raise ValueError("Refresh work directory must not exist")
    work.mkdir(parents=True)
    outcome = {
        **configuration,
        "base_generation": None,
        "base_manifest_sha256": None,
        "production_writes": 0,
        "state": "failed",
        "candidate": None,
    }
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("R2_")
        and key not in {"NBATOOLS_DATA_GENERATION", "GH_TOKEN", "GITHUB_TOKEN"}
    }
    env.update(DATA_SOURCE="local", NBATOOLS_DATA_ROOT=str(work), PYTHONPATH=str(ROOT / "src"))
    # Fresh interpreter/CWD: old modules must not retain a production data root.
    script = """import json, sys
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from nbatools.commands.pipeline.orchestrator import refresh_season
schedule = Path(sys.argv[2]).read_bytes() if len(sys.argv) > 2 else None
if schedule is not None and sha256(schedule).hexdigest() != sys.argv[3]:
    raise ValueError('Retained schedule body changed before the refresh process')
result = refresh_season(sys.argv[1], 'Regular Season', allow_no_data_skip=False,
                        official_schedule_original=schedule)
Path('pipeline-result.json').write_text(json.dumps(asdict(result), default=str))
"""
    try:
        args = [sys.executable, "-c", script, configuration["season"]]
        if schedule is not None:
            raw, schedule_evidence = _read_retained_schedule(schedule, configuration["season"])
            original = work / "retained-schedule-original.json"
            original.write_bytes(raw)
            outcome["retained_schedule"] = schedule_evidence
            args.extend((str(original), schedule_evidence["sha256"]))
        backup_receipt = json.loads(Path(receipt).read_text())
        outcome.update(
            base_generation=backup_receipt["generation_id"],
            base_manifest_sha256=backup_receipt["manifest_sha256"],
        )
        data = work / "data"
        restore_backup(archive, backup_receipt, data)
        base_manifest = json.loads((data / MANIFEST_PATH).read_bytes())
        result = subprocess.run(
            args,
            cwd=work,
            env=env,
            timeout=timeout,
            capture_output=True,
        )
        evidence = work / "pipeline-result.json"
        if result.returncode or not evidence.is_file():
            outcome["failure"] = "Pipeline process failed without a complete stage receipt"
        else:
            pipeline = json.loads(evidence.read_text())
            stages = pipeline.get("stages", [])
            # Never mistake a dry run, skipped future season or partial stage set
            # for a successfully refreshed season.
            complete = [s.get("name") for s in stages] == configuration["stages"] and all(
                s.get("status") == "success" for s in stages
            )
            outcome["stages"] = [
                {
                    "name": s.get("name"),
                    "status": s.get("status"),
                    "duration_ms": s.get("duration_ms"),
                }
                for s in stages
            ]
            if not complete:
                outcome["failure"] = (
                    "Acquisition/build/receipt stages incomplete; no candidate prepared"
                )
            else:
                outcome.update(
                    current_through=pipeline.get("current_through"),
                    changed_data_files=changed_data_files(data, base_manifest),
                )
                if not outcome["changed_data_files"]:
                    outcome["state"] = "unchanged_no_writes"
                else:
                    candidate = "manual-refresh-" + datetime.now(UTC).strftime("%Y%m%d%H%M%S")
                    staging = work / "candidate-unvalidated"
                    _build_staged_generation(data, staging, candidate)
                    manifest = validate_staged_generation(staging, candidate)
                    reuse_manifest, footprint = plan_object_reuse(manifest, base_manifest)
                    standalone_digest = sha256((staging / MANIFEST_PATH).read_bytes()).hexdigest()
                    (work / "reuse-manifest.json").write_bytes(reuse_manifest)
                    staging.rename(work / "candidate")
                    outcome.update(
                        state="prepared_no_writes",
                        candidate=candidate,
                        files=len(manifest["files"]),
                        object_reuse={"standalone_manifest_sha256": standalone_digest, **footprint},
                    )
    except subprocess.TimeoutExpired:
        outcome["failure"] = (
            "Manual acquisition exceeded its bounded timeout; no candidate prepared"
        )
    except Exception as exc:
        # Preserve a public, credential-free failure classification even when
        # input restore or final validation fails before acquisition can finish.
        outcome["failure"] = (
            "Retained schedule verification failed before acquisition"
            if schedule is not None and "retained_schedule" not in outcome
            else "Restore or preparation failed; no validated candidate prepared"
        )
        outcome["error_type"] = type(exc).__name__
    finally:
        (work / "refresh-attempt.json").write_text(json.dumps(outcome, indent=2) + "\n")
    return outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    planning = sub.add_parser("plan")
    planning.add_argument("--output", type=Path, required=True)
    planning.add_argument("--season")
    run = sub.add_parser("run")
    run.add_argument("archive", type=Path)
    run.add_argument("receipt", type=Path)
    run.add_argument("--work", type=Path, required=True)
    run.add_argument("--season")
    run.add_argument("--timeout", type=int, default=150)
    run.add_argument("--schedule-cache", type=Path, help="Existing verified mirror cache")
    run.add_argument(
        "--schedule-revision", help="Reviewed archive commit for the retained schedule"
    )
    run.add_argument("--schedule-blob", help="Reviewed Git blob for the official schedule")
    args = parser.parse_args()
    if args.command == "plan":
        args.output.write_text(json.dumps(plan(args.season), indent=2) + "\n")
        return
    schedule_pins = (args.schedule_cache, args.schedule_revision, args.schedule_blob)
    if any(pin is not None for pin in schedule_pins) and None in schedule_pins:
        parser.error("Supply the schedule cache, revision, and blob together")
    schedule = RetainedSchedule(*schedule_pins) if None not in schedule_pins else None
    outcome = prepare(
        args.archive,
        args.receipt,
        args.work,
        season=args.season,
        timeout=args.timeout,
        schedule=schedule,
    )
    print(json.dumps(outcome, sort_keys=True))
    if outcome["state"] not in {"prepared_no_writes", "unchanged_no_writes"}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
