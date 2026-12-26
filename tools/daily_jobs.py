"""Exercise one disabled production responsibility against isolated storage.

Invoke manually. Nothing registers a schedule, sends notifications or deletes objects.
The cutover owner must retire the matching trial/monitor/restore job before enabling
its replacement. The trial's two slots are Eastern; monitoring and restore use UTC.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic

from nbatools.data.generation_manifest import MANIFEST_PATH, manifest_bytes, parse_generation_files
from nbatools.pipeline.generation_refresh import plan_retention
from tools import daily_store as store
from tools import daily_update as update
from tools import worker_recovery
from tools.daily_data_trial import (
    EASTERN,
    DailyEvidenceError,
    GameMinutesMismatch,
    GameRecoveryError,
    diagnostic,
)
from tools.readiness_refresh import _write

LIMIT_HOURS = 24
RECOVERY_HOURS = 8


def slot(task, now):
    """Return the due time and, for a retry, the matching first attempt."""
    if now.utcoffset() is None:
        raise ValueError("A timezone is required")
    utc = now.astimezone(UTC).replace(second=0, microsecond=0)
    if task == "update":
        eastern = utc.astimezone(EASTERN)
        first = eastern.replace(hour=9, minute=17)
        retry = eastern.replace(hour=13, minute=17)
        if eastern >= retry:
            return retry, first
        return (first if eastern >= first else None), None
    if task == "monitor":
        # Keep the two-hour monitor clear of both Eastern update slots under DST.
        eligible = utc - timedelta(minutes=47)
        return eligible.replace(hour=eligible.hour - eligible.hour % 2, minute=47), None
    if task == "restore":
        first = utc.replace(day=1, hour=11, minute=43)
        return (first if utc >= first else None), None
    raise ValueError("Unknown isolated responsibility")


def _record(root, task, stamp, *, replay=False):
    folder = "replays" if replay else "runs"
    return root / folder / f"{task}-{stamp.astimezone(UTC):%Y%m%dT%H%M}.json"


def _incident(task, retry, result):
    if result["state"] not in {"failed", "pending"}:
        return None
    if task == "update":
        return (
            "Keep the last verified generation. Inspect missing games, source captures, "
            "backup and probes before retrying."
            if retry
            else "Leave the active version unchanged. Retry at 13:17 Eastern."
        )
    if task == "restore":
        return "Check the archive and receipt. Preserve both active and rollback versions."
    if result.get("missed_slots"):
        return "Inspect the missed maintenance runs and scheduler delivery in the private log."
    return "Inspect the active receipt, health, missing games and backup immediately."


def _deferred(base):
    return dict(
        base,
        state="busy",
        retryable=True,
        notification_required=True,
        action="Retry this slot after the active operation finishes.",
    )


def _claim(path, base, due):
    if not path.exists():
        return None
    from tools.daily_migration import claim_code

    raw = path.read_bytes()
    saved = json.loads(raw)
    checked = datetime.fromisoformat(saved["checked_at"])
    task = base["task"]
    stamp, first = slot(task, checked)
    expected = dict(base, checked_at=checked.isoformat(), slot=due.isoformat())
    expected["code"] = claim_code(base["code"], path.name, raw)
    if base["target"] == "r2":
        if saved["state"] == "verified":
            writes = saved["result"]["switch"]["production_writes"]
            if type(writes) is not int or writes < 2:
                raise ValueError("Missing protected switch writes")
            expected["production_writes"] = writes
        elif saved["state"] in {"unchanged", "healthy", "restored"}:
            expected["production_writes"] = 0
    if (
        store.encode({key: saved[key] for key in expected}) != store.encode(expected)
        or stamp != due
        or checked > datetime.fromisoformat(base["checked_at"])
    ):
        raise ValueError("Claim identity changed")
    state = saved["state"]
    if state == "pending":
        return saved
    if state == "busy" and store.encode(saved) == store.encode(_deferred(expected)):
        return saved
    valid = {"update": {"verified", "unchanged"}, "monitor": {"healthy"}, "restore": {"restored"}}
    action = _incident(task, first is not None, saved)
    notify = bool(action) and (task != "update" or first is not None)
    if (
        state not in valid[task] | {"failed"}
        or saved["result"]["state"] != state
        or saved["action"] != action
        or saved["notification_required"] is not notify
        or saved["max_loss_hours"] != LIMIT_HOURS
        or saved["max_recovery_hours"] != RECOVERY_HOURS
        or saved["verified_loss_hours"] != (None if state == "failed" else 0)
    ):
        raise ValueError("Claim outcome changed")
    return saved


def missed_slots(vault, code, since, now, *, updates_only=False):
    """Find a silent scheduler gap even on an off day with healthy answers."""
    if since.utcoffset() is None or now.utcoffset() is None or since > now:
        raise ValueError("Invalid scheduler handoff time")

    def state(task, due):
        base = dict(
            task=task,
            code=code,
            checked_at=now.isoformat(),
            target="r2",
            production_writes=None,
            replay=False,
        )
        claim = _claim(_record(vault, task, due), base, due)
        return claim["state"] if claim else None

    missed = {}
    # Allow the full scheduled job timeout after the last Eastern retry.
    clock = (now - timedelta(minutes=30)).astimezone(EASTERN)
    retry = clock.replace(hour=13, minute=17, second=0, microsecond=0)
    if retry > clock:
        retry -= timedelta(days=1)
    if retry >= since and not any(
        state("update", stamp) in {"verified", "unchanged"}
        for stamp in (retry.replace(hour=9), retry)
        if stamp >= since
    ):
        missed["update"] = retry.isoformat()

    # Read-only checks leave no claim in protected storage. Those deliveries
    # are verified separately against GitHub's own scheduled run history.
    if updates_only:
        return missed

    previous = slot("monitor", now)[0] - timedelta(hours=2)
    if previous >= since and state("monitor", previous) not in {"healthy", "failed"}:
        missed["monitor"] = previous.isoformat()

    completed_by = now.astimezone(UTC) - timedelta(hours=RECOVERY_HOURS)
    restore, _ = slot("restore", completed_by)
    if restore is None:
        restore, _ = slot("restore", completed_by.replace(day=1) - timedelta(days=1))
    if restore >= since and state("restore", restore) != "restored":
        missed["restore"] = restore.isoformat()
    return missed


def run(
    root,
    task,
    *,
    at=None,
    replay=None,
    exact=None,
    advance=None,
    monitor=None,
    claims=None,
    scheduled=False,
):
    """One claim and receipt per due slot. Real scheduling and notification delivery are absent."""
    if scheduled and (at or replay or exact or not advance or not monitor or not claims):
        raise ValueError("Protected jobs require a real clock and the complete scheduler handoff")
    try:
        return _run(
            root,
            task,
            at=at,
            replay=replay,
            exact=exact,
            advance=advance,
            monitor=monitor,
            claims=claims or root,
            scheduled=scheduled,
        )
    except store.StoreBusy:
        return _deferred(
            dict(
                task=task,
                target="r2" if scheduled else "isolated",
                production_writes=0,
                replay=at is not None,
            )
        )


def _run(root, task, *, at, replay, exact, advance, monitor, claims, scheduled):
    now = at or datetime.now(UTC)
    due, first = slot(task, now)
    if due is None:
        return {"state": "not_due"}
    if (replay is not None) != (task == "update" and at is not None):
        raise ValueError("Simulated update slots require retained observations")
    path = _record(claims, task, due, replay=at is not None)
    with store.exclusive(root) as code:
        base = dict(
            target="r2" if scheduled else "isolated",
            production_writes=None if scheduled else 0,
            task=task,
            slot=due.isoformat(),
            checked_at=now.isoformat(),
            replay=at is not None,
            code=code,
        )
        try:
            previous = _claim(path, base, due)
            if previous and previous["state"] != "busy":
                if previous["state"] == "pending":
                    return dict(
                        previous,
                        action=_incident(task, first is not None, previous),
                        notification_required=True,
                    )
                return previous
            if first is not None:
                morning = _record(claims, task, first, replay=at is not None)
                prior = _claim(morning, base, first)
                if prior and prior["state"] in {"unchanged", "verified"}:
                    return {"state": "retry_unnecessary"}
        except (KeyError, OSError, TypeError, ValueError):
            return dict(
                base,
                state="failed",
                notification_required=True,
                action="Inspect the invalid saved job claim and verified pointer before retrying.",
            )
        if previous:
            _write(path, dict(base, state="pending"))
        else:
            store._write_once(path, store.encode(dict(base, state="pending")))
        worker_recovery.flush()
    started = monotonic()
    try:
        if task == "update":
            if replay is not None:
                observed = store.read(replay / "core-observation.json")["games_due"]["checked_at"]
                if (
                    not timedelta(0)
                    <= now - datetime.fromisoformat(observed)
                    <= timedelta(hours=LIMIT_HOURS)
                ):
                    raise ValueError("Retained evidence is outside the simulated slot")
            result = (advance or update.advance)(root, replay=replay, exact=exact)
        elif task == "monitor":
            result = (monitor or update.monitor)(root, checked=at)
        else:
            with tempfile.TemporaryDirectory(prefix="nba-monthly-") as temp:
                result = update.clean_restore(root, Path(temp) / "restore")
    except store.StoreBusy:
        # The protected operation never acquired its lock. Only this explicit
        # outcome can be reclaimed. A crashed pending operation stays blocked.
        deferred = _deferred(base)
        _write(path, deferred)
        return deferred
    except Exception as error:
        # Provider errors can contain headers, request URLs or response bodies.
        result = dict(state="failed", error=type(error).__name__)
        if isinstance(error, GameMinutesMismatch):
            result["minutes_game_id"] = str(error.game_id)
        if isinstance(error, GameRecoveryError):
            result.update(
                recovery_game_id=error.game_id,
                recovery_games=list(error.games),
                recovery_reason=error.reason,
            )
        elif isinstance(error, DailyEvidenceError):
            result["evidence_reason"] = error.reason
        elif task == "update" and scheduled:
            result["evidence_reason"] = diagnostic(error, "source")
    elapsed = round(monotonic() - started, 3)
    if task == "restore" and elapsed > RECOVERY_HOURS * 3600:
        result.update(state="failed", error="Eight-hour recovery target missed")
    action = _incident(task, first is not None, result)
    # A successful restore or monitor checks a full matching archive. Identical
    # unchanged snapshots can be older than 24 hours without losing any bytes.
    response = dict(
        base,
        state=result["state"],
        elapsed_seconds=elapsed,
        result=result,
        action=action,
        notification_required=bool(action) and (task != "update" or first is not None),
        max_loss_hours=LIMIT_HOURS,
        max_recovery_hours=RECOVERY_HOURS,
        verified_loss_hours=0
        if result["state"] in {"verified", "healthy", "unchanged", "restored"}
        else None,
    )
    if scheduled:
        if result["state"] == "verified":
            response["production_writes"] = result["switch"]["production_writes"]
        elif result["state"] != "failed":
            response["production_writes"] = 0
    _write(path, response)
    return response


def retention(root):
    """Size the immutable objects and simulate only. Never infer external usage."""
    with store.exclusive(root) as code:
        current = store.verified_active(root, code)
        pointer = current
        ordered = []
        manifests = {}
        sizes = {}
        objects = {}
        backups = 0
        previous_manifest = None
        off_worker = []
        while True:
            generation = pointer["generation_id"]
            ordered.append(generation)
            path = root / store.TREES / generation / MANIFEST_PATH
            # A fresh worker restores just the active tree. Each validated
            # successor also carries the complete hash-bound base manifest.
            raw = path.read_bytes() if path.is_file() else manifest_bytes(previous_manifest)
            if store.sha(raw) != pointer["manifest_sha256"]:
                raise ValueError("Retention needs every original manifest")
            sizes[generation] = len(raw)
            entries = parse_generation_files(json.loads(raw), generation)
            manifests[generation] = entries
            for name, item in entries.items():
                key = item.object_key(generation, name)
                identity = (item.size_bytes, item.sha256)
                if objects.setdefault(key, identity) != identity:
                    raise ValueError("Conflicting reused bytes")
            folder = root / "backups" / generation
            backup = store.read(folder / "backup-receipt.json")
            archive = folder / "generation.zip"
            if (
                backup["generation_id"] != generation
                or backup["manifest_sha256"] != pointer["manifest_sha256"]
            ):
                raise ValueError("Unexpected archived generation")
            if not archive.is_file():
                off_worker.append(generation)
            elif archive.stat().st_size != backup["archive_bytes"]:
                raise ValueError("Unexpected archived size")
            backups += backup["archive_bytes"]
            if pointer["previous_generation_id"] is None:
                break
            record = store.read(root / "receipts" / f"{pointer['receipt_sha256']}.json")
            previous_manifest = record["base_manifest"]
            pointer = store.previous_pointer(root, record)
        keep = {current["generation_id"], current["previous_generation_id"]}
        planned = plan_retention(ordered, manifests, sizes, protected=keep, keep=4)
        external = sorted(
            {
                item.storage_generation
                for generation in planned.kept
                for item in manifests[generation].values()
                if item.storage_generation and item.storage_generation not in manifests
            }
        )
        bytes_known = sum(size for size, _ in objects.values()) + sum(sizes.values())
        return dict(
            state="simulation",
            production_writes=0,
            deleted_objects=0,
            retained=planned.kept,
            protected_origins=sorted(planned.retained_sources + external),
            known_data_and_manifest_bytes=bytes_known,
            known_objects=len(objects) + len(sizes),
            backup_archive_bytes=backups,
            backup_archives_not_on_this_worker=off_worker,
            proposed_objects=len(planned.proposed_deletions),
            proposed_bytes=sum(planned.proposed_deletions.values()),
            external_usage_and_origin_manifest_bytes_unknown=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("update", "monitor", "restore", "retention"))
    parser.add_argument("store", type=Path)
    parser.add_argument("--at", type=datetime.fromisoformat, help="Explicit rehearsal instant")
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--exact", type=Path)
    args = parser.parse_args()
    root = args.store.absolute()
    if args.task == "retention":
        result = retention(root)
    else:
        result = run(root, args.task, at=args.at, replay=args.replay, exact=args.exact)
    print(json.dumps(result, sort_keys=True, indent=2))
    return int(result["state"] in {"failed", "pending", "busy"})


if __name__ == "__main__":
    sys.exit(main())
