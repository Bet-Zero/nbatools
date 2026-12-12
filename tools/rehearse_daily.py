"""Run the bounded consecutive archival replay, isolated rollback and restore.

    python -m tools.rehearse_daily --archive /tmp/held/generation.zip --work /tmp/nba-proof

Pass --retained with a prior run's inputs directory for a network-free repeat.
Pass --qualified with the final separately verified product root to check it too.
Only the new work directory and private temporary storage are written.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from nbatools.data.generation_manifest import MANIFEST_PATH
from nbatools.operations.daily_evidence import RECEIPT, SLICE
from nbatools.pipeline.generation_publication import (
    GenerationConflictError,
    _write_generation_manifest,
)
from tools import daily_jobs as jobs
from tools import daily_store as store
from tools import daily_update as update
from tools.cloud_nba_archive import fetch_capture
from tools.cloud_refresh import acquire_mirror_core
from tools.readiness_refresh import _write

# Real, consecutive archive versions. Replay clocks are fixed independently of today.
OBSERVATIONS = {
    10: (
        "b85baf97f43ca2364d5538e8ba9bdc9dc60249c9",
        "2026-12-10T15:00:00+00:00",
        "c0b66f13547850d1b133016e1e2a26dd67976f478a18aeef1a998b7199e1a21d",
    ),
    11: (
        "39448cada4a15d324a64f787062d0a17f399ee4a",
        "2026-12-11T15:00:00+00:00",
        "31e90fd7e3ec6283224560170e8c9215712b80c47d2cfd60b104716bfff432c3",
    ),
    12: (
        "8f7471992ca43b66f31830cd3f5a8ae6f207c17f",
        "2026-12-12T13:47:00+00:00",
        "088060363dceef23488d4cf5b823d7f44bd113096b193f682972fcfe0d680bda",
    ),
}


def require(condition, reason):
    if not condition:
        raise ValueError(f"Isolated rehearsal failed: {reason}")


def inputs(root, day):
    revision, stamp, _ = OBSERVATIONS[day]
    return datetime.fromisoformat(stamp), dict(replay=root / f"day-{day}", exact=root / revision)


def collect(root):
    for day, (revision, stamp, _) in OBSERVATIONS.items():
        result = acquire_mirror_core(
            root / "sources",
            root / f"day-{day}",
            revision=revision,
            checked_at=datetime.fromisoformat(stamp),
            core_only=True,
        )
        require(result["state"] == "core_observed", result.get("error", "Source not ready"))
        (root / revision).mkdir()
        fetch_capture(
            "nba_stats/json/boxscoretraditionalv3/2027/0022600299.json",
            root / revision / "boxscoretraditionalv3-2027-0022600299.json",
            revision,
            direct_200=True,
            max_body_bytes=100000,
        )


def negative_inputs(root, observations):
    """Simulate interrupted collection and corruption on private copies."""
    old = (root / store.POINTER).read_bytes()
    _, original = inputs(observations, 10)
    with tempfile.TemporaryDirectory() as temp:
        replay = Path(temp)
        for failure in ("incomplete", "corrupt"):
            report = store.read(original["replay"] / "core-observation.json")
            if failure == "incomplete":
                report["state"] = "failed"
            _write(replay / "core-observation.json", report)
            _write(replay / "inventory.json", {"corrupt": True})
            try:
                update.advance(root, replay=replay)
            except ValueError as error:
                reason = "Incomplete" if failure == "incomplete" else "checksum"
                require(reason in str(error), f"Unexpected rejection: {error}")
            else:
                raise ValueError(f"Simulated {failure} input was accepted")
            require((root / store.POINTER).read_bytes() == old, "Bad input changed the pointer")


def rollback_trial(root, before, checked, args):
    """Corrupt one result only after a successful real post-switch API check."""
    previous = update.monitor(root, checked=checked)
    original = update.local_probe
    switched = []

    def bad_answer(path, generation, instant, **options):
        result = original(path, generation, instant, **options)
        if not options.get("direct"):
            pending = store.read(root / store.POINTER)
            require(pending["pending_rollback"] == before, "Missing rollback state")
            require(pending["generation_id"] == generation, "Probe did not use the new pointer")
            switched.append(generation)
            result["answers"]["current_assists"] = "0" * 64
        return result

    with patch.object(update, "local_probe", bad_answer):
        attempt = jobs.run(root, "update", at=datetime(2026, 12, 12, 14, 17, tzinfo=UTC), **args)
    require(
        switched
        and attempt["state"] == "failed"
        and "answer evidence" in attempt["result"]["error"],
        "Failed answer gate did not trigger rollback",
    )
    require(store.read(root / store.POINTER) == before, "Predecessor pointer was not restored")
    require(update.monitor(root, checked=checked) == previous, "Compatible service did not recover")
    return attempt


def exercise(root, archive, observations, record):
    seed = store.seed(root, archive, cache=observations / "sources")
    initial = update.monitor(root, checked=datetime.fromisoformat(seed["published_at"]))
    historical = initial["probe"]["answers"]["historical"]
    prior = seed
    before = initial["probe"]["answers"]
    record("seed", initial)
    negative_inputs(root, observations)
    record("simulated_rejections", ["incomplete", "corrupt"])
    for day, (_, _, fingerprint) in OBSERVATIONS.items():
        checked, args = inputs(observations, day)
        if day == 12:
            record("simulated_failed_answer", rollback_trial(root, prior, checked, args))
            # A simulated retry slot uses the same recorded observation, never a future feed.
            retry = jobs.run(root, "update", at=datetime(2026, 12, 12, 18, 17, tzinfo=UTC), **args)
            result = retry["result"]
        else:
            result = update.advance(root, **args)
        require(result["state"] == "verified", f"Day {day} activation failed")
        pointer = store.read(root / store.POINTER)
        receipt = store.read(root / "receipts" / f"{pointer['receipt_sha256']}.json")
        report = receipt["observation"]
        require(store.source_fingerprint(report) == fingerprint, "Changed archive inputs")
        require(result["base"] == prior["generation_id"], "Skipped verified predecessor")
        monitor = jobs.run(root, "monitor", at=checked)
        require(
            monitor["state"] == "healthy" and monitor["result"]["probe"] == result["probe"],
            "Monitor failed",
        )
        answers = result["probe"]["answers"]
        require(
            answers["historical"] == historical and answers != before,
            "Changed or stable sample failed",
        )
        if day == 11:
            require(
                (report["finals"], report["team_rows"], report["player_rows"]) == (355, 710, 7844)
                and "0022601228" in report["added_game_ids"],
                "December 10 finals differ",
            )
        if day == 12:
            require(
                result["additions"] == 0
                and report["yesterday_games"] == 0
                and result["samples"]["current_assists"]["total"] == 55,
                "Off-day correction missing",
            )
        record(f"day_{day}", result)
        prior, before = pointer, answers

    try:
        store.switch_checked(root, seed, seed, lambda: None)
    except GenerationConflictError:
        record("simulated_stale_writer", "rejected")
    else:
        raise ValueError("Stale writer switched")
    same = update.advance(root, **args)
    require(
        same["state"] == "unchanged" and store.read(root / store.POINTER) == prior,
        "Duplicate publication",
    )
    record("repeat", same)
    record("retention", jobs.retention(root))
    restored = jobs.run(root, "restore", at=datetime(2027, 1, 1, 11, 43, tzinfo=UTC))
    require(restored["state"] == "restored", "Monthly restore or recovery deadline failed")
    require(restored["result"]["probe"]["answers"] == before, "Restored answers differ")
    record("simulated_monthly_restore", restored)


def _changed_receipt(original, checked, *, roster):
    """On an unactivated copy, change only observation time. Old TOV evidence must stop serving."""
    with tempfile.TemporaryDirectory(prefix="nba-simulated-") as directory:
        service = Path(directory)
        target = service / store.TREES / "simulated-new-receipt"
        shutil.copytree(original, target)
        receipt = target / SLICE / RECEIPT
        body = store.read(receipt)
        body["observed_at"] = checked.isoformat()
        receipt.write_bytes(store.encode(body))
        require(
            store.digest(receipt) != store.digest(original / SLICE / RECEIPT),
            "Simulation did not change the slice receipt",
        )
        (target / MANIFEST_PATH).unlink()
        manifest = _write_generation_manifest(target, target.name)
        store.check_tree(target, store.digest(manifest))
        probe = update.local_probe(
            service, target.name, checked, direct=True, roster=False if roster else None
        )
        update._probe_required(probe)
        expected = update.reference_samples(original)
        require(expected["current_record"].pop("turnovers") == 390, "Team turnover total")
        require(
            probe["answers"] == update.answer_hashes(expected),
            "Stale team turnovers or changed unrelated answers",
        )
        return probe


def exercise_qualified(root, qualified, observations, record):
    initial = store.seed_qualified(root, qualified, cache=observations / "sources")
    checked, args = inputs(observations, 12)
    prior = update.monitor(root, checked=checked)
    unchanged = update.advance(root, **args)
    target = root / store.TREES / initial["generation_id"]
    samples = update.reference_samples(target)
    require(
        initial == store.read(root / store.POINTER)
        and unchanged["state"] == "unchanged"
        and prior["probe"] == unchanged["probe"]
        and prior["probe"]["answers"] == update.answer_hashes(samples),
        "Qualified product changed",
    )
    record("qualified", dict(unchanged, samples=update._samples(target)))
    roster = (target / f"metadata/roster-sources/{SLICE.name}.json").is_file()
    if roster:
        require(
            update.local_probe(root, target.name, checked, roster=True) == prior["probe"],
            "Roster checks changed the other answers",
        )
    if (target / f"metadata/team-turnovers/{SLICE.name}.json").is_file():
        record("simulated_new_receipt", _changed_receipt(target, checked, roster=roster))
        require(
            initial == store.read(root / store.POINTER), "Simulation touched the active pointer"
        )
    with tempfile.TemporaryDirectory(prefix="nba-qualified-restore-") as temporary:
        restored = update.clean_restore(root, Path(temporary) / "restored")
        require(
            restored["state"] == "restored"
            and restored["backup"]["manifest_sha256"] == initial["manifest_sha256"]
            and restored["probe"] == prior["probe"],
            "Qualified restore changed the approved data or answers",
        )
        record("qualified_restore", restored)


def run(work, archive, *, retained=None, qualified=None):
    store._local(work)
    work.mkdir(mode=0o700)
    report = dict(
        state="incomplete",
        target="isolated",
        replay=True,
        production_writes=0,
        code_sha=store.code_revision(),
    )

    def record(key, value):
        report[key] = value
        _write(work / "result.json", report)

    observations = retained or work / "inputs"
    if retained is None:
        collect(observations)
    with tempfile.TemporaryDirectory(prefix="nba-verified-") as temp:
        exercise(Path(temp) / "core", archive, observations, record)
    if qualified:
        with tempfile.TemporaryDirectory(prefix="nba-composed-") as temp:
            exercise_qualified(Path(temp) / "store", qualified, observations, record)
    require(store.code_revision() == report["code_sha"], "Code changed during rehearsal")
    record("state", "verified")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--retained", type=Path)
    parser.add_argument("--qualified", type=Path)
    args = parser.parse_args()
    result = run(
        args.work.absolute(), args.archive, retained=args.retained, qualified=args.qualified
    )
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
