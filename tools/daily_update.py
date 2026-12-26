"""Rehearse verified recurring updates on a dedicated local restore.

    python -m tools.daily_update seed /tmp/nba-rehearsal --archive /tmp/held/generation.zip
    python -m tools.daily_update advance /tmp/nba-rehearsal
    python -m tools.daily_update monitor /tmp/nba-rehearsal
    python -m tools.daily_update restore /tmp/nba-rehearsal /tmp/nba-clean-restore

There is intentionally no live storage or publication option.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

from nbatools.data.generation_manifest import MANIFEST_PATH
from nbatools.operations.daily_evidence import (
    RECEIPT,
    REHEARSAL,
    ROSTER_PROOF,
    SLICE,
    DailyAuthority,
    sha,
    source_fingerprint,
    verify_daily_receipt,
    verify_transition,
)
from nbatools.pipeline.local_snapshot import check_tree, digest
from tools import daily_store as local
from tools.cloud_backup import restore_backup
from tools.cloud_refresh import acquire_mirror_core
from tools.daily_data_trial import (
    DailyEvidenceError,
    GameMinutesMismatch,
    GameRecoveryError,
    diagnostic,
    prepare_candidate,
)
from tools.daily_probe import answer_hashes, local_probe, reference_samples
from tools.readiness_refresh import DailyTransport, SourceCache


def _inputs(store, work, replay, exact, *, current=False, daily):
    if replay is None:
        if exact:
            raise ValueError("An independent box directory is for retained observations only")
        observation = work / "observation"
        record = acquire_mirror_core(
            store / "cache", observation, core_only=not current, current=current, daily=daily
        )
        capture = daily.capture
    else:
        observation = replay
        record = local.read(observation / "core-observation.json")

        def capture(path, destination, revision, **options):
            if (
                not exact
                or not re.fullmatch(
                    r"nba_stats/json/boxscoretraditionalv3/2027/00226[0-9]{5}\.json", path
                )
                or not re.fullmatch("[a-f0-9]{40}", revision)
            ):
                raise ValueError("A retained exact box is required for offline reconciliation")
            file = exact / path.removeprefix("nba_stats/json/").replace("/", "-")
            if file.is_symlink() or file.stat().st_size > options["max_body_bytes"]:
                raise ValueError("Invalid bounded box capture")
            raw = file.read_bytes()
            destination.write_bytes(raw)
            return dict(
                sha256=sha(raw),
                bytes=len(raw),
                url=f"https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-stats-raw/{revision}/{path}",
            )

    if record.get("state") != "core_observed":
        if record.get("error_type") == "SSLError":
            raise DailyEvidenceError("tls")
        if record.get("http_status") in (401, 403):
            raise DailyEvidenceError("denied")
        if record.get("http_status") == 404:
            raise DailyEvidenceError("source")
        transport_errors = {
            "RequestException",
            "HTTPError",
            "ConnectionError",
            "ChunkedEncodingError",
            "TimeoutError",
            "Timeout",
            "ReadTimeout",
            "ConnectTimeout",
        }
        reason = (
            "transport"
            if record.get("error_type") in transport_errors
            else diagnostic(ValueError(record.get("error", "")), "source")
        )
        raise DailyEvidenceError(reason)
    inventory = observation / "inventory.json"
    checked = datetime.fromisoformat(record["games_due"]["checked_at"])
    if (
        record["inventory_sha256"] != digest(inventory)
        or checked.utcoffset() is None
        or checked > datetime.now(UTC)
    ):
        raise ValueError("Observation time or inventory checksum mismatch")
    return observation, checked, local.read(inventory), capture


def _samples(target):
    samples = reference_samples(target)
    return {
        name: {key: value for key, value in row.items() if key != "game_ids"}
        for name, row in samples.items()
    }


def _probe_required(probe):
    if (
        probe["monitor"] is not True
        or probe["ready"] is not True
        or probe["missing_due_games"] != []
    ):
        raise ValueError(
            f"Failed API or schedule gate: {probe['generation']}, due {probe['missing_due_games']}"
        )


def _advance(store, code, work, old, replay, exact, *, daily=None):
    parent = store / local.TREES / old["generation_id"]
    current = (parent / ROSTER_PROOF).is_file()
    if daily is None and replay is None:
        daily = DailyTransport()
    observation, checked, inventory, capture = _inputs(
        store, work, replay, exact, current=current, daily=daily
    )
    if datetime.fromisoformat(old["published_at"]) > checked:
        raise ValueError("Observation predates verified active generation")
    stage = work / "stage"
    shutil.copytree(parent, stage)
    cache = SourceCache(store / "cache", daily=daily)
    cache.require_transport_unblocked()
    report = {}
    renewal = None
    if current:
        from tools.daily_supplements import Renewal

        previous_inventory = None
        previous_folder = None
        if (
            parent.name.startswith("daily-current-")
            and old["receipt_sha256"] not in local.QUALIFIED
        ):
            previous = local.read(store / "receipts" / f"{old['receipt_sha256']}.json")
            identity = source_fingerprint(previous["observation"])
            previous_folder = store / "captures" / identity / "recovery"
            previous_inventory = local.read(store / "captures" / identity / "inventory.json")
        renewal = Renewal(
            parent,
            work,
            inventory,
            cache,
            replay=replay is not None,
            exact=exact,
            previous_inventory=previous_inventory,
            previous_folder=previous_folder,
        )
        if daily:
            capture = renewal.capture_exact
    with redirect_stdout(sys.stderr):
        try:
            prepare_candidate(
                work,
                stage,
                old,
                checked,
                cache,
                inventory,
                report,
                capture=capture,
                renewal=renewal,
            )
        except (DailyEvidenceError, GameMinutesMismatch):
            raise
        except Exception as exc:
            if replay is not None:
                raise
            code_name = diagnostic(exc, "qualification")
            scope = set(report.get("added_game_ids", ()))
            scope.update(report.get("player_check", {}).get("prior_changes", ()))
            scope.update(report.get("exact_boxes", ()))
            if renewal:
                scope.update(renewal.changed_boxes)
            if scope:
                raise GameRecoveryError(scope, code_name) from None
            raise DailyEvidenceError(code_name) from None
    summary = dict(
        target="isolated",
        production_writes=0,
        replay=replay is not None,
        observed_at=checked.isoformat(),
        base=parent.name,
        generation=report["candidate"],
        cutoff=report["latest_complete_slate"],
        finals=report["finals"],
        additions=len(report["added_game_ids"]),
        corrected_players=report["changed_prior_player_rows"],
        object_reuse=report["object_reuse"],
    )
    if "renewal" in report:
        summary["renewal"] = report["renewal"]
    if daily:
        summary["transport"] = dict(requests=daily.requests, bytes=daily.bytes)
    if inventory.get("simulated"):
        if replay is None:
            raise ValueError("Simulated sources require an isolated replay")
        summary["simulated"] = True
    if report["candidate"] == parent.name:
        if local.read(store / local.POINTER) != old:
            raise ValueError("Active generation changed during the unchanged run")
        local.capture_proof(store, observation, checked)
        probe = local_probe(store, parent.name, checked)
        _probe_required(probe)
        return dict(summary, state="unchanged", probe=probe)

    captured = local.retain_proof(
        store,
        work,
        observation,
        checked,
        previous_slice=parent / SLICE if current or report.get("rescheduled_games") else None,
        replay=replay is not None,
    )
    target, manifest = local.retain_tree(store, stage, parent, report)
    manifest_sha = digest(target / MANIFEST_PATH)
    evidence = dict(
        schema_version=1,
        publication_state=REHEARSAL,
        production_writes=0,
        replay=replay is not None,
        target="isolated",
        workflow_sha=code,
        generation_id=target.name,
        prepared_manifest_sha256=manifest_sha,
        base_generation=parent.name,
        base_manifest_sha256=old["manifest_sha256"],
        base_receipt_sha256=old["receipt_sha256"],
        base_manifest=local.read(parent / MANIFEST_PATH),
        manifest=manifest,
        base_slice=(parent / SLICE / RECEIPT).read_text(),
        slice=(target / SLICE / RECEIPT).read_text(),
        observation=report,
        checked_at=checked.isoformat(),
    )
    if summary.get("simulated"):
        evidence["simulated"] = True
    backup = local.archive_candidate(store, target, manifest, checked)
    archive = store / "backups" / target.name / "generation.zip"
    authority = DailyAuthority(
        code,
        parent.name,
        old["manifest_sha256"],
        old["receipt_sha256"],
        captured,
        digest(archive),
        *local.archive_pins(archive),
    )
    verify_transition(evidence, authority)
    before = local_probe(store, target.name, checked, direct=True)
    _probe_required(before)
    expected = answer_hashes(reference_samples(target))
    if expected["historical"] != answer_hashes(reference_samples(parent))["historical"]:
        raise ValueError("Historical answer changed during routine update")
    published = checked if replay is not None else datetime.now(UTC)
    pointer = dict(
        schema_version=1,
        generation_id=target.name,
        previous_generation_id=parent.name,
        manifest_sha256=manifest_sha,
        published_at=published.isoformat(),
    )
    evidence.update(
        verified_pointer=pointer,
        backup=backup,
        candidate_probe=before,
        reference_answers=expected,
    )
    # Apply the same complete gate before touching the pointer, then run it again
    # with a fresh process resolving the switched pointer independently.
    verify_daily_receipt(dict(evidence, served_probe=before), authority, rehearsal=True)
    if local.code_revision() != code:
        raise ValueError("Code changed during the update")
    check_tree(parent, old["manifest_sha256"])
    check_tree(target, manifest_sha)

    def verify():
        evidence["served_probe"] = local_probe(store, target.name, checked)
        if digest(archive) != authority.archive_sha256:
            raise ValueError("Backup changed during switching")
        verify_daily_receipt(evidence, authority, rehearsal=True)
        return evidence

    final = local.switch_checked(store, old, pointer, verify)
    return dict(
        summary,
        state="verified",
        pointer=final,
        probe=evidence["served_probe"],
        archive_bytes=backup["archive_bytes"],
        samples=_samples(target),
    )


def advance(store, *, replay=None, exact=None):
    """Validate only from the current proved parent. Unchanged inputs create no publication."""
    with local.exclusive(store) as code:
        daily = DailyTransport() if replay is None else None
        old = local.verified_state(store, code, repair=daily)[0]
        with tempfile.TemporaryDirectory(dir=store) as directory:
            return _advance(store, code, Path(directory), old, replay, exact, daily=daily)


def monitor(store, *, checked=None):
    with local.exclusive(store) as code:
        active = local.verified_active(store, code)
        stamp = checked or datetime.now(UTC)
        if stamp < datetime.fromisoformat(active["published_at"]):
            raise ValueError("Cannot probe before the active generation was available")
        probe = local_probe(store, active["generation_id"], stamp)
        local.check_answers(store, active, probe["answers"])
        return dict(
            state="healthy" if probe["monitor"] else "failed",
            target="isolated",
            production_writes=0,
            replay=checked is not None,
            probe=probe,
        )


def clean_restore(store, destination):
    """Perform the independent, full clean restore drill, even if the active tree is lost."""
    started = monotonic()
    with local.exclusive(store) as code:
        active = local.verified_active(store, code, verify_tree=False)
        generation = active["generation_id"]
        folder = store / "backups" / generation
        backup = local.read(folder / "backup-receipt.json")
        local._local(destination)
        destination.mkdir(mode=0o700)
        target = destination / local.TREES / generation
        restored = restore_backup(folder / "generation.zip", backup, target)
        check_tree(target, active["manifest_sha256"])
        checked = datetime.fromisoformat(active["published_at"])
        daily = active["receipt_sha256"] not in {local.SEED_RECEIPT, *local.QUALIFIED}
        if daily:
            receipt = local.read(store / "receipts" / f"{active['receipt_sha256']}.json")
            checked = datetime.fromisoformat(receipt["checked_at"])
        probe = local_probe(destination, generation, checked, direct=True)
        _probe_required(probe)
        if daily and probe != receipt["served_probe"]:
            raise ValueError("Clean restore differs from the previously verified service")
        seconds = round(monotonic() - started, 3)
        return dict(
            state="restored" if seconds <= 8 * 3600 else "failed",
            target="isolated",
            replay=True,
            code_sha=code,
            elapsed_seconds=seconds,
            backup=restored,
            probe=probe,
            samples=_samples(target),
            production_writes=0,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    seed = actions.add_parser("seed")
    seed.add_argument("--archive", type=Path, required=True)
    seed.add_argument("--cache", type=Path)
    qualified = actions.add_parser("seed-qualified")
    qualified.add_argument("--source", type=Path, required=True)
    retained = qualified.add_mutually_exclusive_group()
    retained.add_argument("--cache", type=Path)
    retained.add_argument(
        "--inputs", type=Path, help="Prime the worker from the full product rebuild inputs"
    )
    update = actions.add_parser("advance")
    update.add_argument("--replay", type=Path, help="Retained core observation directory")
    update.add_argument(
        "--exact", type=Path, help="Exact boxes and current supplements for that replay revision"
    )
    health = actions.add_parser("monitor")
    health.add_argument("--replay-at", type=datetime.fromisoformat)
    recover = actions.add_parser("recover-pending")
    restore = actions.add_parser("restore")
    for action in (seed, qualified, update, health, restore, recover):
        action.add_argument("store", type=Path)
    restore.add_argument("destination", type=Path)
    args = parser.parse_args()
    store = args.store.absolute()
    try:
        if args.command == "seed":
            result = local.seed(store, args.archive, cache=args.cache)
        elif args.command == "seed-qualified":
            result = local.seed_qualified(store, args.source, cache=args.cache, inputs=args.inputs)
        elif args.command == "advance":
            result = advance(store, replay=args.replay, exact=args.exact)
        elif args.command == "restore":
            result = clean_restore(store, args.destination.absolute())
        elif args.command == "monitor":
            result = monitor(store, checked=args.replay_at)
        else:
            with local.exclusive(store) as code:
                pointer = local.recover_pending(store, code)
                probe = local_probe(
                    store, pointer["generation_id"], datetime.fromisoformat(pointer["published_at"])
                )
                _probe_required(probe)
                local.check_answers(store, pointer, probe["answers"])
                result = dict(
                    state="recovered",
                    target="isolated",
                    production_writes=0,
                    code_sha=code,
                    pointer=pointer,
                    probe=probe,
                    replay=True,
                )
    except Exception as error:
        result = dict(
            state="failed",
            target="isolated",
            production_writes=0,
            error=f"{type(error).__name__}: {error}",
        )
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(result.get("state") == "failed")


if __name__ == "__main__":
    sys.exit(main())
