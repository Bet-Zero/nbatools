"""Durable scheduler handoff. Only isolated storage is available from the CLI.

The protected directory is private, independent of the worker, and persists
across jobs. It holds the trusted backup digest, slot claims and recovery journal.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from nbatools.operations.daily_evidence import (
    SHA,
    WORKFLOW_PATH,
    verify_daily_receipt,
)
from nbatools.operations.production_publication_evidence import REPOSITORY, load_daily_authority
from nbatools.pipeline.generation_publication import _local_pointer_lock
from tools import daily_handoff as handoff
from tools import daily_jobs as jobs
from tools import daily_publication as publication
from tools import daily_store as store
from tools import daily_update as update
from tools import worker_recovery
from tools.daily_store import COMPLETE_QUALIFICATION as CLOCKS_QUALIFICATION
from tools.release_eligibility import Website

HEAD = "verified.json"
SLOTS = {
    "17 9 * * *": "update",
    "17 13 * * *": "update",
    "47 */2 * * *": "monitor",
    "43 11 1 * *": "restore",
}


@dataclass(frozen=True)
class Scheduled:
    """An explicitly injected protected runner. No environment or CLI constructs it."""

    client: object
    bucket: str
    event: dict
    check_allowance: object
    workflow_revision: str | None = None

    def authorize(self, code, task="update"):
        event = self.event
        if (
            not publication.admits(self.client, self.bucket)
            or event.get("repository") != REPOSITORY
            or event.get("workflow_ref") != f"{REPOSITORY}/{WORKFLOW_PATH}@refs/heads/main"
            or event.get("event_name") != "schedule"
            or SLOTS.get(event.get("schedule")) != task
            or event.get("ref") != "refs/heads/main"
            or event.get("sha") != (self.workflow_revision or code)
            or (
                self.workflow_revision is not None
                and (
                    not re.fullmatch("[a-f0-9]{40}", self.workflow_revision)
                    or event.get("worker_sha") != code
                )
            )
            or event.get("run_attempt") != "1"
            or not re.fullmatch("[1-9][0-9]*", event.get("run_id", ""))
        ):
            raise ValueError("Remote scheduler disabled or unapproved run context")
        if self.check_allowance() is not True:
            raise ValueError("Account, storage and operation allowances must be confirmed")
        return event["run_id"]


def _record(root, vault, directory, saved, *, authority=None, hosted=False):
    pointer = store.read(root / store.POINTER)
    if (
        saved["generation"] != pointer["generation_id"]
        or store.digest(directory / "worker.zip") != saved["sha256"]
    ):
        raise ValueError("Protected worker archive changed")
    return dict(
        **pointer,
        code_sha=saved["code_sha"],
        directory=directory.relative_to(vault).as_posix(),
        worker_sha256=saved["sha256"],
        authority_sha256=authority,
        hosted=hosted,
    )


def _commit(vault, before, head):
    if before is not None:
        for key in ("initialized_at", "lineage_sha256"):
            if key in before:
                head[key] = before[key]
    store._write_local_pointer_atomic(
        vault / HEAD,
        store.encode(head),
        expected_fingerprint=store.sha(store.encode(before)) if before else None,
    )
    worker_recovery.flush()


def initialize(root, vault, *, initial_answers=None):
    """One-time handoff of the exact, independently qualified product."""
    handoff._separate(root, vault)
    pointer = store.read(root / store.POINTER)
    key = pointer["receipt_sha256"]
    if key != CLOCKS_QUALIFICATION and not (
        key in store.QUALIFIED
        and re.fullmatch("daily-current-[a-f0-9]{24}", pointer["generation_id"])
        and store.QUALIFIED[key][:2] == (pointer["generation_id"], pointer["manifest_sha256"])
        and store.read(root / "qualification.json").get("original_qualification")
        == CLOCKS_QUALIFICATION
    ):
        raise ValueError("Start from the reviewed complete qualification")
    vault.mkdir(mode=0o700)
    initial = vault / "initial"
    initial.mkdir(mode=0o700)
    saved = handoff.checkpoint(root, initial / "worker.zip")
    head = _record(root, vault, initial, saved)
    head["initialized_at"] = datetime.now(UTC).isoformat()
    if initial_answers is not None:
        path = root / "backups" / pointer["generation_id"] / "generation.zip"
        if store.archive_pins(path) != (pointer["manifest_sha256"], initial_answers):
            raise ValueError("The registered answers differ from the independent archive")
        head["answers_sha256"] = initial_answers
    if head["receipt_sha256"] != key:
        raise ValueError("Worker advanced during first handoff")
    _commit(vault, None, head)
    return saved


def _hosted_probe(site, generation, authority, checked):
    observation = dict(checked_at=checked)
    result = site.verify(
        generation,
        authority.prepared_manifest_sha256,
        authority.answers_sha256,
        observation=observation,
    )
    if not result["ok"] or "served_at" not in observation:
        raise ValueError("Hosted readiness, generation or independent answers failed")
    return observation


def _attach(root, final, authority):
    """Adopt the exact served pointer for the next day, including its final receipt hash."""
    verify_daily_receipt(final, authority, rehearsal=False)
    current = store.read(root / store.POINTER)
    pointer = store.publication_pointer(final)
    if current == pointer:
        return
    old = store.read(root / "receipts" / f"{current['receipt_sha256']}.json")
    verify_daily_receipt(old, authority, rehearsal=True)
    if (
        store.publication_pointer(old) != current
        or old["generation_id"] != final["generation_id"]
        or old["observation"] != final["observation"]
        or old["backup"] != final["backup"]
    ):
        raise ValueError("Published receipt differs from the staged worker")
    store._write_once(root / "receipts" / f"{pointer['receipt_sha256']}.json", store.encode(final))
    store._write_local_pointer_atomic(
        root / store.POINTER,
        store.encode(pointer),
        expected_fingerprint=store.sha(store.encode(current)),
    )


def _load(root, vault, head, *, scheduled):
    from tools.daily_migration import check_vault

    check_vault(vault, head)
    if (
        head["code_sha"] != store.code_revision()
        or not re.fullmatch("initial|[a-f0-9]{32}", head["directory"])
        or not SHA.fullmatch(head["worker_sha256"])
        or head["hosted"] != (scheduled and head["directory"] != "initial")
    ):
        raise ValueError("Worker code, mode or private backup pin differs")
    folder = vault / head["directory"]
    archive = folder / "worker.zip"
    if store.digest(archive) != head["worker_sha256"]:
        raise ValueError("Independent worker backup differs")
    authority = None
    if head["directory"] != "initial":
        authority = load_daily_authority(folder / "authority.json", head["authority_sha256"])
    if not root.exists():
        if retry := head.get("retry"):
            if not re.fullmatch("[a-f0-9]{32}", retry["directory"]):
                raise ValueError("Invalid transport recovery directory")
            archive = vault / retry["directory"] / "worker.zip"
            handoff.resume(archive, retry["sha256"], root)
        else:
            handoff.resume(archive, head["worker_sha256"], root)
        if head["hosted"]:
            _attach(root, store.read(folder / "publication/receipt.json"), authority)
    with store.exclusive(root) as code:
        pointer, _, verified = store.verified_state(root, code)
        if pointer != {key: head[key] for key in pointer} or verified != authority:
            raise ValueError(
                "Worker disagrees with the protected predecessor. Recover before retrying."
            )
    return pointer, authority


def _publish(root, vault, before, directory, scheduled, site):
    saved = handoff.checkpoint(root, directory / "worker.zip")
    with store.exclusive(root) as code:
        pointer, proposal, pins = store.verified_state(root, code)
        if (
            pins is None
            or pins.base_receipt_sha256 != before["receipt_sha256"]
            or pins.base_manifest_sha256 != before["manifest_sha256"]
            or pins.base_generation != before["generation_id"]
        ):
            raise ValueError("New worker must follow the protected predecessor")
        path = directory / "authority.json"
        store._write_once(path, store.encode(asdict(pins)))
        digest = store.sha(store.encode(asdict(pins)))
        pins = load_daily_authority(path, digest)
        if scheduled:
            site.check(before["generation_id"], before["manifest_sha256"])
            run_id = scheduled.authorize(code)
            proposal = dict(proposal, workflow_run_id=run_id)
            store._write_once(directory / "proposal.json", store.encode(proposal))
            pending = dict(
                before,
                transaction=dict(
                    directory=directory.name,
                    authority_sha256=digest,
                    worker_sha256=saved["sha256"],
                    proposal_sha256=store.sha(store.encode(proposal)),
                    local_pointer=pointer,
                ),
            )
            # A replacement runner must find the journal even if the process
            # stops after the last remote PUT but before recording the outcome.
            _commit(vault, before, pending)
            before = pending
            final = publication.publish(
                scheduled.client,
                scheduled.bucket,
                stage=root / store.TREES / pointer["generation_id"],
                receipt=proposal,
                authority=pins,
                backup=root / "backups" / pointer["generation_id"],
                journal=directory / "publication",
                probe=lambda generation: _hosted_probe(
                    site, generation, pins, proposal["checked_at"]
                ),
            )
            _attach(root, final, pins)
            proof = dict(
                state="verified",
                generation=final["generation_id"],
                production_writes=final["production_writes"],
                website=site.revision,
            )
        else:
            proof = publication.rehearse_switch(root, proposal, pins, directory / "publication")
        head = _record(root, vault, directory, saved, authority=digest, hosted=bool(scheduled))
        if head["generation_id"] != proof["generation"] or proof["state"] != "verified":
            raise ValueError("Switched generation and protected handoff differ")
        _commit(vault, before, head)
        return dict(switch=proof, worker_sha256=saved["sha256"], authority_sha256=digest)


def _restore_prior(root, previous, pending):
    with store.exclusive(root) as code:
        store.verified_active(root, code, pointer=previous)
        store._write_local_pointer_atomic(
            root / store.POINTER,
            store.encode(previous),
            expected_fingerprint=store.sha(store.encode(pending)),
        )


def _reconcile(root, vault, head, scheduled):
    """Finish an interrupted private handoff using the existing conditional journal."""
    if "transaction" not in head:
        return head
    previous = dict(head)
    tx = previous.pop("transaction")
    if (
        scheduled is None
        or not re.fullmatch("[0-9a-f]{32}", tx["directory"])
        or previous["code_sha"] != store.code_revision()
    ):
        raise ValueError("Protected scheduler required for interrupted publication")
    folder = vault / tx["directory"]
    journal = folder / "publication"
    pins = load_daily_authority(folder / "authority.json", tx["authority_sha256"])
    proposal = store.read(folder / "proposal.json")
    if (
        pins.base_receipt_sha256 != previous["receipt_sha256"]
        or pins.code_sha != previous["code_sha"]
        or store.sha(store.encode(proposal)) != tx["proposal_sha256"]
        or store.digest(folder / "worker.zip") != tx["worker_sha256"]
    ):
        raise ValueError("Interrupted publication differs from the protected pins")
    publication._authorize(scheduled.client, scheduled.bucket, proposal, pins)
    outcome = "restored"
    if (journal / "intent.json").exists():
        intent = store.read(journal / "intent.json")
        if (
            intent["bucket"] != scheduled.bucket
            or intent["authority_sha256"] != tx["authority_sha256"]
            or intent["proposal_sha256"] != tx["proposal_sha256"]
        ):
            raise ValueError("Interrupted journal does not cover this transaction")
        if not (journal / "result.json").exists():
            publication.recover(
                scheduled.client,
                scheduled.bucket,
                journal=journal,
                receipt=proposal,
                authority=pins,
            )
        result = store.read(journal / "result.json")
        outcome = result["state"]
        if outcome not in {"verified", "restored"} or result["intent_sha256"] != store.sha(
            store.encode(intent)
        ):
            raise ValueError("Invalid publication recovery decision")
        if outcome == "restored":
            publication._expect(scheduled.client, scheduled.bucket, intent["prior"].encode())
    local = store.read(root / store.POINTER) if (root / store.POINTER).is_file() else None
    if outcome == "verified":
        final = store.read(journal / "receipt.json")
        verify_daily_receipt(final, pins, rehearsal=False)
        active = store.publication_pointer(final)
        publication._expect(scheduled.client, scheduled.bucket, store.encode(active))
        if local == tx["local_pointer"]:
            with store.exclusive(root):
                _attach(root, final, pins)
        resolved = dict(
            **active,
            directory=tx["directory"],
            code_sha=pins.code_sha,
            hosted=True,
            authority_sha256=tx["authority_sha256"],
            worker_sha256=tx["worker_sha256"],
        )
    else:
        if local == tx["local_pointer"]:
            _restore_prior(root, store.previous_pointer(root, proposal), local)
        resolved = previous
    _commit(vault, head, resolved)
    return resolved


def run(root, vault, task, *, at=None, replay=None, exact=None, scheduled=None):
    """Claim a due slot once, including after a cold worker restart.

    A production binding must be installed separately. CLI execution can only
    exercise an in-memory bucket, local APIs and independent private files.
    """
    handoff._separate(root, vault)
    if any(path.is_symlink() for path in vault.rglob("*")):
        raise ValueError("Private worker state cannot contain symlinks")
    if scheduled:
        if any(item is not None for item in (at, replay, exact)):
            raise ValueError("Scheduled updates cannot consume replay parameters")
        scheduled.authorize(store.code_revision(), task)
    with _local_pointer_lock(vault / "job"):
        from tools.daily_migration import check_vault

        head = store.read(vault / HEAD)
        check_vault(vault, head)  # Before any interrupted remote transaction is examined.
        if "transaction" in head and task != "update":
            raise ValueError("An interrupted switch requires the protected update worker")
        head = _reconcile(root, vault, head, scheduled)
        # Never strand an interrupted conditional switch behind a website or CI outage.
        site = None
        previous, pins = _load(root, vault, head, scheduled=bool(scheduled))
        phase = "state"

        def advance(root, **source):
            nonlocal phase, site
            if scheduled:
                phase = "eligibility"
                site = Website.approved(head["code_sha"], scheduled.workflow_revision)
                site.require_snapshot(previous)
                site.check(previous["generation_id"], previous["manifest_sha256"])
            phase = "acquisition"
            ledger = root / "cache/ledger.json"
            prior_cache = store.digest(ledger) if ledger.exists() else None
            try:
                result = update.advance(root, **source)
            except Exception:
                if (
                    ledger.is_file()
                    and store.digest(ledger) != prior_cache
                    and store.read(root / store.POINTER) == previous
                ):
                    # A disposable worker can hit a source timeout or budget.
                    # Carry progress and integrity holds into the next bounded
                    # slot without moving the verified publication.
                    phase = "backup"
                    retry = vault / uuid4().hex
                    retry.mkdir(mode=0o700)
                    saved = handoff.checkpoint(root, retry / "worker.zip")
                    _commit(
                        vault,
                        head,
                        dict(head, retry=dict(directory=retry.name, sha256=saved["sha256"])),
                    )
                    phase = "acquisition"
                raise
            phase = "verification"
            if result["state"] == "unchanged":
                if scheduled:
                    monitor(root, checked=None)
                    result["website"] = site.revision
                return result
            if result.get("state") != "verified":
                raise ValueError("Unexpected daily worker outcome")
            phase = "publication"
            directory = vault / uuid4().hex
            try:
                directory.mkdir(mode=0o700)
                result.update(_publish(root, vault, head, directory, scheduled, site))
                if scheduled:
                    writes = result["switch"]["production_writes"]
                    result.update(
                        target="r2",
                        production_writes=writes,
                        pointer=store.read(root / store.POINTER),
                    )
            except BaseException:
                current = store.read(vault / HEAD)
                if "transaction" in current:
                    _reconcile(root, vault, current, scheduled)
                elif current == head:
                    _restore_prior(root, previous, result["pointer"])
                raise
            return result

        def monitor(root, *, checked):
            nonlocal site
            if scheduled and site is None:
                site = Website.approved(head["code_sha"], scheduled.workflow_revision)
                site.require_snapshot(previous)
            local = update.monitor(root, checked=checked)
            if scheduled:
                if pins is None:
                    with store.exclusive(root) as code:
                        current = store.verified_active(root, code)
                        path = root / "backups" / current["generation_id"] / "generation.zip"
                        _, expected = store.archive_pins(path)
                else:
                    expected = pins.answers_sha256
                live = site.verify(
                    previous["generation_id"],
                    previous["manifest_sha256"],
                    expected,
                )
                if not live["ok"] or local["state"] != "healthy":
                    raise ValueError("The service or protected backup failed monitoring")
                local.update(target="r2")
                if task == "monitor":
                    missed = jobs.missed_slots(
                        vault,
                        head["code_sha"],
                        datetime.fromisoformat(head["initialized_at"]),
                        datetime.now(UTC),
                    )
                    if missed:
                        local.update(state="failed", missed_slots=missed)
            return local

        outcome = jobs.run(
            root,
            task,
            at=at,
            replay=replay,
            exact=exact,
            advance=advance,
            monitor=monitor,
            claims=vault,
            scheduled=bool(scheduled),
        )
        if scheduled and outcome["state"] == "failed":
            outcome["failure_stage"] = phase
        return outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("initialize", "update", "monitor", "restore", "slot"))
    parser.add_argument("store", type=Path)
    parser.add_argument("private", type=Path)
    parser.add_argument("--cron", choices=tuple(SLOTS))
    parser.add_argument("--at", type=datetime.fromisoformat)
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--exact", type=Path)
    args = parser.parse_args()
    root, vault = args.store.absolute(), args.private.absolute()
    if bool(args.cron) != (args.task == "slot"):
        parser.error("Use --cron only with slot")
    if args.task == "slot":
        if args.at or args.replay or args.exact:
            parser.error("Slot dispatch requires the real clock")
        # This is the read-only scheduler rehearsal. No CLI input can supply
        # an authorized publisher or a remote backup destination.
        result = run(root, vault, SLOTS[args.cron])
        print(
            json.dumps(
                {key: result.get(key) for key in ("task", "slot", "state", "notification_required")}
            )
        )
        return int(
            result["state"]
            not in {"verified", "unchanged", "healthy", "restored", "retry_unnecessary"}
        )
    if args.task == "initialize":
        result = initialize(root, vault)
    else:
        result = run(root, vault, args.task, at=args.at, replay=args.replay, exact=args.exact)
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(result["state"] in {"failed", "pending", "busy"})


if __name__ == "__main__":
    sys.exit(main())
