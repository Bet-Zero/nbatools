"""One disabled scheduler handoff. Only isolated storage is available from the CLI.

The protected directory is private, independent of the worker, and persists
across jobs. It holds the trusted backup digest, slot claims and recovery journal.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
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
from tools.daily_data_trial import BASE_URL
from tools.daily_probe import scheduled_monitor
from tools.preview_storage import CLOCKS_QUALIFICATION

HEAD = "verified.json"


@dataclass(frozen=True)
class Scheduled:
    """An explicitly injected protected runner. No environment or CLI constructs it."""

    client: object
    bucket: str
    event: dict
    check_allowance: object

    def authorize(self, code):
        event = self.event
        if (
            not publication.SCHEDULED_BUCKET
            or self.client is None
            or self.bucket != publication.SCHEDULED_BUCKET
            or event.get("repository") != REPOSITORY
            or event.get("workflow_ref") != f"{REPOSITORY}/{WORKFLOW_PATH}@refs/heads/main"
            or event.get("event_name") != "schedule"
            or event.get("ref") != "refs/heads/main"
            or event.get("sha") != code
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
    store._write_local_pointer_atomic(
        vault / HEAD,
        store.encode(head),
        expected_fingerprint=store.sha(store.encode(before)) if before else None,
    )


def initialize(root, vault):
    """One-time handoff of the exact, independently qualified product."""
    handoff._separate(root, vault)
    pointer = store.read(root / store.POINTER)
    if pointer["receipt_sha256"] != CLOCKS_QUALIFICATION:
        raise ValueError("Start from the reviewed complete qualification")
    vault.mkdir(mode=0o700)
    initial = vault / "initial"
    initial.mkdir(mode=0o700)
    saved = handoff.checkpoint(root, initial / "worker.zip")
    head = _record(root, vault, initial, saved)
    if head["receipt_sha256"] != CLOCKS_QUALIFICATION:
        raise ValueError("Worker advanced during first handoff")
    _commit(vault, None, head)
    return saved


def _hosted_probe(generation, authority, checked):
    observation = dict(checked_at=checked)
    result = scheduled_monitor(
        BASE_URL, generation, authority.answers_sha256, observation=observation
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


def _publish(root, vault, before, directory, scheduled):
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
            run_id = scheduled.authorize(code)
            proposal = dict(proposal, workflow_run_id=run_id)
            store._write_once(directory / "proposal.json", store.encode(proposal))
            store._write_once(directory / "worker.json", store.encode(saved))
            final = publication.publish(
                scheduled.client,
                scheduled.bucket,
                stage=root / store.TREES / pointer["generation_id"],
                receipt=proposal,
                authority=pins,
                backup=root / "backups" / pointer["generation_id"],
                journal=directory / "publication",
                probe=lambda generation: _hosted_probe(generation, pins, proposal["checked_at"]),
            )
            _attach(root, final, pins)
            proof = dict(
                state="verified",
                generation=final["generation_id"],
                production_writes=final["production_writes"],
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
        scheduled.authorize(store.code_revision())
    with _local_pointer_lock(vault / "job"):
        head = store.read(vault / HEAD)
        previous, pins = _load(root, vault, head, scheduled=bool(scheduled))

        def advance(root, **source):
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
                    retry = vault / uuid4().hex
                    retry.mkdir(mode=0o700)
                    saved = handoff.checkpoint(root, retry / "worker.zip")
                    _commit(
                        vault,
                        head,
                        dict(head, retry=dict(directory=retry.name, sha256=saved["sha256"])),
                    )
                raise
            if result["state"] == "unchanged":
                if scheduled:
                    monitor(root, checked=None)
                return result
            if result.get("state") != "verified":
                raise ValueError("Unexpected daily worker outcome")
            directory = vault / uuid4().hex
            try:
                directory.mkdir(mode=0o700)
                result.update(_publish(root, vault, head, directory, scheduled))
            except BaseException:
                journal = directory / "publication"
                outcome = journal / "result.json"
                # An ambiguous remote acknowledgement is resolved from its
                # journal, never by unconditionally reversing another writer.
                if (
                    not scheduled
                    or not (journal / "intent.json").exists()
                    or outcome.exists()
                    and store.read(outcome)["state"] == "restored"
                ) and store.read(vault / HEAD) == head:
                    _restore_prior(root, previous, result["pointer"])
                raise
            return result

        def monitor(root, *, checked):
            local = update.monitor(root, checked=checked)
            if scheduled:
                if pins is None:
                    with store.exclusive(root) as code:
                        current = store.verified_active(root, code)
                        path = root / "backups" / current["generation_id"] / "generation.zip"
                        _, expected = store.archive_pins(path)
                else:
                    expected = pins.answers_sha256
                live = scheduled_monitor(BASE_URL, previous["generation_id"], expected)
                if not live["ok"] or local["state"] != "healthy":
                    raise ValueError("The service or protected backup failed monitoring")
            return local

        return jobs.run(
            root,
            task,
            at=at,
            replay=replay,
            exact=exact,
            advance=advance,
            monitor=monitor,
            claims=vault,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("initialize", "update", "monitor", "restore"))
    parser.add_argument("store", type=Path)
    parser.add_argument("private", type=Path)
    parser.add_argument("--at", type=datetime.fromisoformat)
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--exact", type=Path)
    args = parser.parse_args()
    root, vault = args.store.absolute(), args.private.absolute()
    if args.task == "initialize":
        result = initialize(root, vault)
    else:
        result = run(root, vault, args.task, at=args.at, replay=args.replay, exact=args.exact)
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(result["state"] in {"failed", "pending", "busy"})


if __name__ == "__main__":
    sys.exit(main())
