"""Install an independently reviewed private worker migration on a paused, protected host."""

import argparse
import json
import os
import re
import subprocess
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import daily_migration as migration
from tools import daily_store as store
from tools import daily_worker as worker
from tools import operations_storage as storage
from tools import schedule_release, worker_parts
from tools import worker_recovery as recovery
from tools.release_eligibility import migration_site


class Refused(ValueError):
    """Only fixed local diagnostic text is safe to show the operator."""


def _registration():
    """Read the predecessor registration from the reviewed checkout, never from the bucket."""
    raw = subprocess.check_output(["git", "show", f"HEAD:{worker.WORKFLOW_PATH}"], cwd=store.ROOT)
    try:
        binding = schedule_release.registration(raw)
    except (KeyError, ValueError) as error:
        raise Refused("Unexpected predecessor registration") from error
    if binding.revision == store.code_revision():
        raise Refused("Unexpected predecessor registration")
    subprocess.run(
        ["git", "merge-base", "--is-ancestor", binding.revision, "HEAD"], cwd=store.ROOT, check=True
    )
    binding.register()
    return binding


def _head(private):
    raw, tag = private._read(recovery.HEAD, 1024)
    pin = recovery._pin(json.loads(raw)["index"])
    if (
        raw != store.encode(dict(index=pin))
        or not isinstance(tag, str)
        or not re.fullmatch(r'"[0-9a-fA-F]{32}"', tag)
    ):
        raise Refused("Expected a single, strong private head ETag")
    return pin, tag


def _fingerprint(vault):
    return store.sha(store.encode(migration.inventory(vault)))


def _destination(account):
    if not re.fullmatch("[a-f0-9]{32}", account):
        raise Refused("Missing protected destination")
    return store.sha(store.encode([account, recovery.BUCKET, recovery.HEAD]))


def _index(vault, previous, *, expected=None, preserve=None):
    """Compute the exact immutable index offline, then reproduce it with create-only writes."""

    def component(raw, pin, maximum=recovery.MAX_METADATA):
        if not 0 < len(raw) <= maximum or store.sha(raw) != pin:
            raise Refused("Invalid migration component")
        return preserve(raw, pin, maximum) if preserve else pin

    files = migration.inventory(vault)
    if expected is not None and store.sha(store.encode(files)) != expected:
        raise Refused("Migration output changed")
    layouts = {}
    for name, pin in files.items():
        body = (vault / name).read_bytes()
        if name.endswith(".zip"):
            layouts[pin] = worker_parts.save(body, pin, component)
        else:
            component(body, pin)
    index = store.encode(dict(previous=previous, files=files, layouts=layouts))
    return component(index, store.sha(index))


def _verify_worker(vault, binding, lineage_pin, original):
    """Use the scheduled loader, including its retry choice, then check the original seed."""
    lineage = migration._decode((vault / migration.FILE).read_bytes(), lineage_pin)
    head = store.read(vault / worker.HEAD)
    if (
        lineage.original != original
        or lineage.previous != binding.revision
        or (lineage.parent.digest if lineage.parent else None) != binding.lineage_sha256
        or "transaction" in head
        or lineage.receipt != head["receipt_sha256"]
    ):
        raise Refused("Incorrect migration boundary")
    with migration.registered(lineage, lineage_pin), TemporaryDirectory(dir=vault.parent) as tmp:
        root = Path(tmp) / "worker"
        pointer, _ = worker._load(root, vault, head, scheduled=True)
        while pointer["receipt_sha256"] not in {store.SEED_RECEIPT, *store.QUALIFIED}:
            receipt = store.read(root / "receipts" / (pointer["receipt_sha256"] + ".json"))
            pointer = store.previous_pointer(root, receipt)
        if pointer != binding.pointer:
            raise Refused("Receipt history does not reach the registered activation")


def prepare(private, work, binding, account):
    """Capture and migrate locally without writing to storage. The review digest is external."""
    work.mkdir(mode=0o700)
    source, output = work / "source", work / "output"
    previous, etag = _head(private)
    private.restore(previous, source)
    original = _fingerprint(source)
    code = store.code_revision()
    lineage, migrated = migration.prepare(
        source,
        output,
        original_sha256=original,
        previous=binding.revision,
        current=code,
        previous_lineage_sha256=binding.lineage_sha256,
    )
    _verify_worker(output, binding, lineage.digest, original)
    review = dict(
        destination=_destination(account),
        registration=asdict(binding),
        previous=previous,
        etag=etag,
        original=original,
        current=code,
        receipt=lineage.receipt,
        lineage=lineage.digest,
        migrated=migrated,
        successor=_index(output, previous),
    )
    if _head(private) != (previous, etag) or _fingerprint(output) != migrated:
        raise Refused("Checkpoint changed during preparation")
    raw = store.encode(review)
    store._write_once(work / "review.json", raw)
    return store.sha(raw)


def _restore(private, index, expected, folder):
    private.restore(index, folder)
    if _fingerprint(folder) != expected:
        raise Refused("Restored checkpoint differs from approved inventory")


def apply(private, work, binding, account, approval, *, action="check"):
    """A rollback appends an index, so an old install cannot win again after rollback."""
    if action not in {"check", "install", "rollback"} or recovery._active.get() is not None:
        raise Refused("Use a separate migration process")
    raw = (work / "review.json").read_bytes()
    if store.sha(raw) != recovery._pin(approval):
        raise Refused("Unapproved migration")
    plan = json.loads(raw)
    if (
        raw != store.encode(plan)
        or plan["current"] != store.code_revision()
        or plan["registration"] != asdict(binding)
        or plan["destination"] != _destination(account)
    ):
        raise Refused("Unexpected migration destination, registration or checkout")
    previous, successor = plan["previous"], plan["successor"]
    original = previous, plan["etag"]
    observed = _head(private)
    source = json.loads(private.fetch(previous))
    rollback = store.encode(dict(source, previous=successor))
    reverting = action == "rollback" or (action == "check" and observed[0] == store.sha(rollback))
    target = store.sha(rollback) if reverting else successor
    expected = plan["original"] if reverting else plan["migrated"]
    matches_source = observed[0] == successor if reverting else observed == original
    if observed[0] != target and not matches_source:
        raise Refused("Stale migration approval. Capture the new checkpoint")
    with TemporaryDirectory(dir=work) as tmp:
        scratch = Path(tmp)
        prior = scratch / "prior"
        _restore(private, previous, plan["original"], prior)
        head = store.read(prior / worker.HEAD)
        if (
            head["code_sha"] != binding.revision
            or head["receipt_sha256"] != plan["receipt"]
            or "transaction" in head
            or head.get("lineage_sha256") != binding.lineage_sha256
        ):
            raise Refused("Unexpected source checkpoint")
        if not reverting:
            output = work / "output"
            if _fingerprint(work / "source") != plan["original"]:
                raise Refused("Preserved source copy changed")
            if _index(output, previous, expected=expected) != successor:
                raise Refused("Migration output changed")
            _verify_worker(output, binding, plan["lineage"], plan["original"])
        if observed[0] != target:
            if action == "check":
                if _head(private) != original:
                    raise Refused("Source changed during dry run")
                return "ready"
            if reverting:
                private.preserve(rollback, target)
            else:
                site = migration_site(plan["current"], binding=binding, head=head)
                staged = _index(output, previous, expected=expected, preserve=private.preserve)
                if staged != successor:
                    raise Refused("Staged migration changed")
            _restore(private, target, expected, scratch / "staged")
            if _head(private) != observed or store.code_revision() != plan["current"]:
                raise Refused("Checkpoint or checkout changed before installation")
            if not reverting:
                if migration_site(plan["current"], binding=binding, head=head) != site:
                    raise Refused("Website changed during staging")
            private._write(recovery.HEAD, store.encode(dict(index=target)), IfMatch=observed[1])
        # Also covers a lost write response. Reassemble from storage, never the local copy.
        if _head(private)[0] != target:
            raise Refused("Private head did not switch to approved index")
        _restore(private, target, expected, scratch / "readback")
        if _head(private)[0] != target:
            raise Refused("Private head changed during verification")
    return "rolled back" if reverting else "installed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "check", "install", "rollback"])
    parser.add_argument("work", type=Path)
    parser.add_argument("--approval")
    args = parser.parse_args()
    store._local(args.work)
    if (
        args.work.is_relative_to(store.ROOT)
        or os.getenv("GITHUB_ACTIONS")
        or (args.action == "prepare") != (args.approval is None)
    ):
        parser.error("Use an isolated protected host and separate approval after preparation")
    write = args.action in {"install", "rollback"}
    role = "RECOVERY" if write else "BACKUP"
    if any(
        os.getenv(f"{other}_{field}")
        for other in ("DAILY", "STAGE", "BACKUP", "RECOVERY")
        if other != role
        for field in ("ACCESS_KEY_ID", "SECRET_ACCESS_KEY")
    ):
        parser.error("Supply only the private role required by this operation")
    binding = _registration()
    account = os.environ["R2_ACCOUNT_ID"]
    usage = storage.account_usage()
    with closing(storage.connect(role, usage, read_only=not write)) as client:
        private = recovery.Recovery(client, (lambda _: usage.check()) if write else None)
        if args.action == "prepare":
            print(
                "Review the private migration with SHA-256",
                prepare(private, args.work, binding, account),
            )
        else:
            print(apply(private, args.work, binding, account, args.approval, action=args.action))


if __name__ == "__main__":
    try:
        main()
    except Refused as exc:
        raise SystemExit(f"{exc}. Keep schedules paused and verify the private head.") from None
    except Exception as exc:
        raise SystemExit(
            f"Migration stopped ({type(exc).__name__}). Keep schedules paused. Verify the head."
        ) from None
