"""Exercise the second migration on independent local bytes and an in-memory private store.

The opt-in module command takes a separately restored copy and its independent inventory
digest. It does not connect to a storage account or acquire credentials.
"""

import argparse
import os
import shutil
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from nbatools.operations.daily_evidence import RECEIPT, SLICE
from tests.integration.test_daily_migration import ACCOUNT, PrivateStorage, Registration
from tools import daily_handoff as handoff
from tools import daily_install as install
from tools import daily_migration as migration
from tools import daily_store as store
from tools import daily_worker as worker
from tools import worker_recovery as recovery


def rehearse_copy(source, pin, binding, scratch):
    """No cloud adapter. All writes, including the conditional head, go to this test double."""
    handoff._separate(source, scratch)
    assert install._fingerprint(source) == pin
    assert (
        binding.lineage_sha256 and store.digest(source / migration.FILE) == binding.lineage_sha256
    )
    memory = PrivateStorage()
    private = recovery.Recovery(memory, lambda size: 0 < size <= recovery.MAX_CHECKPOINT)
    index = install._index(source, None, expected=pin, preserve=private.preserve)
    memory.objects[recovery.HEAD] = store.encode(dict(index=index))
    work = scratch / "plan"
    reader = recovery.Recovery(memory)
    approval = install.prepare(reader, work, binding, ACCOUNT)
    plan = store.read(work / "review.json")
    assert plan["original"] == pin
    args = work, binding, ACCOUNT, approval
    assert install.apply(reader, *args) == "ready"
    assert install.apply(private, *args, action="install") == "installed"
    assert install.apply(reader, *args) == "installed"

    restored = scratch / "restored"
    reader.restore(install._head(reader)[0], restored)
    assert install._fingerprint(restored) == plan["migrated"]
    successor = replace(binding, revision=plan["current"], lineage_sha256=plan["lineage"])
    with migration.approved(successor, reader):
        head = store.read(restored / worker.HEAD)
        root = scratch / "worker"
        pointer, authority = worker._load(root, restored, head, scheduled=True)
        outcome = worker.update.clean_restore(root, scratch / "independent")
        assert outcome["state"] == "restored" and outcome["production_writes"] == 0
        assert outcome["probe"]["generation"] == pointer["generation_id"]
        expected = authority.answers_sha256 if authority else head["answers_sha256"]
        assert store.answer_fingerprint(outcome["probe"]["answers"]) == expected
    assert install.apply(private, *args, action="rollback") == "rolled back"
    assert install.apply(reader, *args) == "rolled back"
    previous = scratch / "rollback"
    reader.restore(install._head(reader)[0], previous)
    assert install._fingerprint(previous) == install._fingerprint(source) == pin


@pytest.mark.needs_data
def test_second_migration_full_restore_and_rollback(restored_data, tmp_path, monkeypatch):
    """M2. A synthetic initial vault with real generation files, never a production receipt."""
    original, previous = "1" * 40, "2" * 40
    instant = store.read(restored_data / SLICE / RECEIPT)["observed_at"]
    pin = store.digest(restored_data / store.MANIFEST_PATH)
    manifest = store.check_tree(restored_data, pin)
    root = tmp_path / "seed"
    tree = root / store.TREES / restored_data.name
    shutil.copytree(restored_data, tree)
    (root / "backups").mkdir()
    store.archive_candidate(root, tree, manifest, datetime.fromisoformat(instant))
    qualification = store.encode(
        dict(
            fixture=True,
            production_writes=0,
            candidate=dict(candidate_generation=tree.name, reuse_manifest_sha256=pin),
        )
    )
    store._write_once(root / "qualification.json", qualification)
    key = store.sha(qualification)
    monkeypatch.setitem(store.QUALIFIED, key, (tree.name, pin, instant))
    pointer = store.previous_pointer(root, dict(base_receipt_sha256=key))
    store._finish_seed(root, original, pointer)
    vault = tmp_path / "initial-vault"
    initial = vault / "initial"
    initial.mkdir(parents=True)
    with monkeypatch.context() as code:
        code.setattr(store, "code_revision", lambda: original)
        saved = handoff.checkpoint(root, initial / "worker.zip")
        head = worker._record(root, vault, initial, saved)
        head["answers_sha256"] = store.answer_fingerprint(
            store.answer_hashes(store.reference_samples(tree))
        )
        store._write_once(vault / worker.HEAD, store.encode(head))
    first = tmp_path / "first-migration"
    with monkeypatch.context() as code:
        code.setattr(store, "code_revision", lambda: previous)
        lineage, first_pin = migration.prepare(
            vault,
            first,
            original_sha256=install._fingerprint(vault),
            previous=original,
            current=previous,
        )
    binding = Registration(pointer, previous, lineage.digest)
    with TemporaryDirectory(dir=tmp_path) as scratch:
        rehearse_copy(first, first_pin, binding, Path(scratch))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source", type=Path, help="Existing clean, independently restored local vault"
    )
    parser.add_argument(
        "--inventory", required=True, help="Independently reviewed inventory SHA-256"
    )
    args = parser.parse_args()
    if not __debug__ or os.getenv("GITHUB_ACTIONS") or os.environ.get("DATA_SOURCE") != "local":
        parser.error("Use a credential-free local host with assertions enabled")
    store._local(args.source)
    binding = install._registration()
    with TemporaryDirectory(dir=args.source.parent) as scratch:
        rehearse_copy(args.source, args.inventory, binding, Path(scratch))
    print("Offline rehearsal passed. Ready, installed, independently restored and rolled back.")


if __name__ == "__main__":
    main()
