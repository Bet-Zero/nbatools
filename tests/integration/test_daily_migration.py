"""The old checkpoint, immutable receipts and slot claims cannot authorize new code."""

import zipfile
from dataclasses import replace
from datetime import datetime

import pytest

from tools import daily_handoff as handoff
from tools import daily_jobs as jobs
from tools import daily_migration as migration
from tools import daily_store as store

OLD, NEW = "a" * 40, "b" * 40
BOUNDARY = "c" * 64


@pytest.fixture
def vault(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.setattr(store, "code_revision", lambda: NEW)
    monkeypatch.setitem(store.QUALIFIED, BOUNDARY, ("test", "d" * 64, "2026-12-23T14:17:00+00:00"))
    source = tmp_path / "previous"
    pointer = dict(
        generation_id="test",
        receipt_sha256=BOUNDARY,
        manifest_sha256="d" * 64,
        published_at="2026-12-23T14:17:00+00:00",
    )

    def archive(folder, progress):
        path = source / folder / "worker.zip"
        path.parent.mkdir(parents=True)
        with zipfile.ZipFile(path, "x") as out:
            out.writestr(
                "worker.json",
                store.encode(dict(schema_version=1, pointer=pointer, code=OLD, authority=None)),
            )
            out.writestr("qualification.json", b"{}")
            out.writestr("backups/test/backup-receipt.json", b"{}")
            out.writestr("backups/test/generation.zip", b"archive")
            if progress:
                out.writestr("runs/update-20261224T1417.json", b'{"state":"failed"}')
        return store.digest(path)

    head = dict(
        **pointer,
        hosted=False,
        code_sha=OLD,
        directory="initial",
        worker_sha256=archive("initial", False),
        answers_sha256="e" * 64,
        retry=dict(directory="f" * 32, sha256=archive("f" * 32, True)),
    )
    store._write_once(source / "verified.json", store.encode(head))

    # Stub the large tree, not zip integrity, head/retry identity or slot handling.
    def verify(root, code, **options):
        assert code in (OLD, NEW, store.code_revision())
        return options.get("pointer") or store.read(root / store.POINTER), None, None

    monkeypatch.setattr(store, "verified_state", verify)
    monkeypatch.setattr(store, "archive_pins", lambda path: ("d" * 64, "e" * 64))
    monkeypatch.setattr(store, "check_tree", lambda *a: None)
    monkeypatch.setattr(handoff, "restore_backup", lambda *a: {"files": 990})
    monkeypatch.setattr(
        handoff,
        "local_probe",
        lambda *a, **kw: dict(ready=True, monitor=True, missing_due_games=[]),
    )
    return source


def pin(source):
    return store.sha(store.encode(migration.inventory(source)))


def test_upgrade_preserves_retry_and_previous_rollback_copy(vault, tmp_path, monkeypatch):
    out = tmp_path / "current"
    original = pin(vault)
    old = store.read(vault / "verified.json")
    with pytest.raises(ValueError, match="exact committed"):
        handoff.resume(vault / "initial/worker.zip", old["worker_sha256"], tmp_path / "wrong")
    lineage, digest = migration.prepare(
        vault, out, original_sha256=original, previous=OLD, current=NEW
    )
    assert pin(vault) == original and pin(out) == digest != original
    upgraded = store.read(out / "verified.json")
    assert upgraded["code_sha"] == NEW and upgraded["receipt_sha256"] == old["receipt_sha256"]
    assert upgraded["retry"]["sha256"] != old["retry"]["sha256"]
    retry = upgraded["retry"]
    with migration.registered(lineage, lineage.digest):
        root = tmp_path / "new-worker"
        handoff.resume(out / retry["directory"] / "worker.zip", retry["sha256"], root)
        assert store.read(root / "runs/update-20261224T1417.json") == {"state": "failed"}
        assert migration.receipt_code(NEW, BOUNDARY) == OLD
        assert migration.receipt_code(NEW, "0" * 64) == NEW
        assert migration.receipt_code(OLD, "0" * 64) == OLD
        migration.require_boundary(NEW, {BOUNDARY}, "0" * 64)
        with pytest.raises(ValueError, match="predecessor"):
            migration.require_boundary(NEW, {"e" * 64}, "0" * 64)
    assert migration.receipt_code(NEW, BOUNDARY) == NEW
    with (
        pytest.raises(ValueError, match="Unapproved"),
        migration.registered(replace(lineage, receipt="0" * 64), lineage.digest),
    ):
        pytest.fail()
    monkeypatch.setattr(store, "code_revision", lambda: OLD)
    handoff.resume(vault / "initial/worker.zip", old["worker_sha256"], tmp_path / "rollback")
    assert store.read(tmp_path / "rollback" / store.POINTER) == store.read(root / store.POINTER)


@pytest.mark.parametrize(
    "bad", ["inventory", "transaction", "retry", "target", "source", "answer", "link"]
)
def test_wrong_or_pending_transition_never_exposes_a_new_vault(vault, tmp_path, bad):
    out = tmp_path / "new"
    head = store.read(vault / "verified.json")
    digest = pin(vault)
    if bad == "inventory":
        digest = "0" * 64
    elif bad == "transaction":
        head.update(transaction=dict(directory="initial", worker_sha256=head["worker_sha256"]))
    elif bad == "retry":
        (vault / head["retry"]["directory"] / "worker.zip").write_bytes(b"corrupt")
    elif bad == "answer":
        head["answers_sha256"] = "0" * 64
    elif bad == "link":
        (vault / "linked").symlink_to(vault / "initial")
    if bad in {"answer", "transaction"}:
        (vault / "verified.json").write_bytes(store.encode(head))
        digest = pin(vault)
    with pytest.raises(ValueError):
        migration.prepare(
            vault,
            out,
            previous=NEW if bad == "source" else OLD,
            current=OLD if bad == "target" else NEW,
            original_sha256=digest,
        )
    assert not out.exists()


def test_only_identical_prior_claim_covers_a_due_window(vault, tmp_path):
    now = datetime.fromisoformat("2026-12-23T14:19:00+00:00")
    due, _ = jobs.slot("update", now)
    path = jobs._record(vault, "update", due)
    claim = dict(
        task="update",
        target="r2",
        code=OLD,
        checked_at=now.isoformat(),
        slot=due.isoformat(),
        replay=False,
        production_writes=0,
        state="unchanged",
        result=dict(state="unchanged"),
        action=None,
        notification_required=False,
        max_loss_hours=24,
        max_recovery_hours=8,
        verified_loss_hours=0,
    )
    store._write_once(path, store.encode(claim))
    current = tmp_path / "current"
    lineage, _ = migration.prepare(
        vault, current, original_sha256=pin(vault), previous=OLD, current=NEW
    )
    cutoff = datetime.fromisoformat("2026-12-23T19:19:00+00:00")
    with pytest.raises(ValueError, match="identity"):
        jobs.missed_slots(current, NEW, due, cutoff, updates_only=True)
    with migration.registered(lineage, lineage.digest):
        assert jobs.missed_slots(current, NEW, due, cutoff, updates_only=True) == {}
        copy = jobs._record(current, "update", due)
        assert copy.read_bytes() == path.read_bytes()
        copy.write_bytes(store.encode(dict(claim, extra=True)))
        with pytest.raises(ValueError, match="identity"):
            jobs.missed_slots(current, NEW, due, cutoff, updates_only=True)


def test_history_crosses_once_at_pinned_hosted_receipt(tmp_path, monkeypatch):
    """Check the real digest chain and code selection, isolating the large source and data bodies."""
    stamp = "2026-12-23T14:17:00+00:00"
    source = tmp_path / "seed.json"
    store._write_once(source, store.encode(dict(manifest_sha256="a" * 64, captured_at=stamp)))
    monkeypatch.setattr(store, "BACKUP_RECEIPT", source)
    monkeypatch.setattr(store, "SEED_RECEIPT", store.digest(source))
    monkeypatch.setattr(store, "code_revision", lambda: NEW)
    monkeypatch.setattr(store, "capture_proof", lambda *a, **kw: "c" * 64)
    monkeypatch.setattr(store, "archive_pins", lambda path: ("a" * 64, "c" * 64))
    monkeypatch.setattr(
        store, "verify_archive", lambda dest, *args: store.read(dest / "backup-receipt.json")
    )
    verified = []

    def check(receipt, authority, *, rehearsal):
        if receipt["workflow_sha"] != authority.code_sha:
            raise ValueError("Wrong checkout at receipt")
        verified.append((authority.code_sha, rehearsal))

    monkeypatch.setattr(store, "verify_daily_receipt", check)

    def link(n, code, parent, hosted):
        generation = f"daily-current-{n:024d}"
        backup = tmp_path / "backups" / generation
        store._write_once(backup / "generation.zip", b"test")
        body = dict(
            manifest_sha256="a" * 64, archive_sha256=store.digest(backup / "generation.zip")
        )
        store._write_once(backup / "backup-receipt.json", store.encode(body))
        receipt = dict(
            workflow_sha=code,
            workflow_run_id=str(n),
            verified_pointer=dict(
                generation_id=generation, published_at=stamp, manifest_sha256="a" * 64
            ),
            checked_at=stamp,
            backup=body,
            manifest={},
            reference_answers={},
            observation={},
            replay=not hosted,
            base_receipt_sha256=parent,
            publication_state=store.SWITCH if hosted else "isolated",
        )
        p = store.publication_pointer(receipt)
        store._write_once(
            tmp_path / "receipts" / (p["receipt_sha256"] + ".json"), store.encode(receipt)
        )
        return p

    old = link(1, OLD, store.SEED_RECEIPT, True)
    head = link(2, OLD, old["receipt_sha256"], True)
    lineage = migration.Lineage(OLD, NEW, head["receipt_sha256"], "a" * 64, ())
    tip = link(3, NEW, lineage.receipt, False)

    def validate(pointer):
        return store.verified_state(tmp_path, NEW, pointer=pointer, verify_tree=False)[2]

    with pytest.raises(ValueError, match="Wrong checkout"):
        validate(tip)
    verified.clear()
    with migration.registered(lineage, lineage.digest):
        assert validate(tip).code_sha == NEW
        assert verified == [(NEW, True), (OLD, False), (OLD, False)]
        assert validate(head).code_sha == OLD
        with pytest.raises(ValueError, match="Wrong checkout"):
            validate(link(4, OLD, lineage.receipt, False))
        with pytest.raises(ValueError, match="Missing approved predecessor"):
            validate(link(5, NEW, store.SEED_RECEIPT, False))

    published = link(6, NEW, lineage.receipt, True)
    third = "f" * 40
    monkeypatch.setattr(store, "code_revision", lambda: third)
    second = migration.Lineage(NEW, third, published["receipt_sha256"], "f" * 64, (), lineage)
    with migration.registered(second, second.digest):
        verified.clear()
        latest = link(7, third, second.receipt, False)
        assert (
            store.verified_state(tmp_path, third, pointer=latest, verify_tree=False)[2].code_sha
            == third
        )
        assert verified == [(third, True), (NEW, False), (OLD, False), (OLD, False)]
        with pytest.raises(ValueError, match="checkout|predecessor"):
            store.verified_state(tmp_path, third, pointer=head, verify_tree=False)


def test_second_release_requires_original_chain_and_preserves_old_claim(
    vault, tmp_path, monkeypatch
):
    from types import SimpleNamespace

    from tools import daily_worker, worker_recovery

    name = "update-20261224T1417.json"
    raw = store.encode(dict(code=OLD))
    store._write_once(vault / "runs" / name, raw)
    first, second = tmp_path / "first", tmp_path / "second"
    one, inventory = migration.prepare(
        vault, first, original_sha256=pin(vault), previous=OLD, current=NEW
    )
    third = "d" * 40
    monkeypatch.setattr(store, "code_revision", lambda: third)
    options = dict(original_sha256=inventory, previous=NEW, current=third)
    for wrong in (None, "0" * 64):
        with pytest.raises(ValueError, match="predecessor approval"):
            migration.prepare(first, second, previous_lineage_sha256=wrong, **options)
        assert not second.exists()
    two, _ = migration.prepare(first, second, previous_lineage_sha256=one.digest, **options)
    assert pin(first) == inventory and two.parent == one
    head = store.read(second / daily_worker.HEAD)
    assert head["lineage_sha256"] == two.digest
    paths = worker_recovery._snapshot(second)
    assert migration.FILE in paths
    with pytest.raises(ValueError, match="independent"):
        migration.check_vault(second, head)
    binding = SimpleNamespace(revision=third, lineage_sha256=two.digest)
    reader = SimpleNamespace(fetch=lambda digest: paths[migration.FILE].read_bytes())
    with migration.approved(binding, reader):
        migration.check_vault(second, head)
        assert migration.claim_code(third, name, raw) == OLD
        assert migration.claim_code(third, name, raw + b" ") == third
        assert migration.receipt_code(third, BOUNDARY) == OLD
        with pytest.raises(ValueError, match="differ"):
            migration.check_vault(second, dict(head, lineage_sha256=one.digest))
        with pytest.raises(ValueError, match="differ"):
            migration.check_head(head, None)
        replacement = {k: v for k, v in head.items() if k != "lineage_sha256"}
        daily_worker._commit(second, head, replacement)
        migration.check_vault(second, store.read(second / daily_worker.HEAD))
    assert migration.receipt_code(third, BOUNDARY) == third
    binding.lineage_sha256 = one.digest
    with pytest.raises(ValueError, match="digest"), migration.approved(binding, reader):
        pytest.fail()
    binding.lineage_sha256 = two.digest
    paths[migration.FILE].write_bytes(store.encode(dict(current=third)))
    with pytest.raises(ValueError, match="digest"), migration.approved(binding, reader):
        pytest.fail()


def test_interrupted_migration_keeps_the_predecessor(vault, tmp_path, monkeypatch):
    digest = pin(vault)
    calls = []
    original = handoff.checkpoint

    def interrupted(*args):
        calls.append(args)
        if len(calls) == 2:
            raise OSError("interrupted retry checkpoint")
        return original(*args)

    monkeypatch.setattr(handoff, "checkpoint", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        migration.prepare(
            vault, tmp_path / "new", original_sha256=digest, previous=OLD, current=NEW
        )
    assert len(calls) == 2 and not (tmp_path / "new").exists() and pin(vault) == digest


def test_only_contiguous_noncyclic_releases_are_admissible(monkeypatch):
    child = "4" * 40
    monkeypatch.setattr(store, "code_revision", lambda: child)
    old = migration.Lineage(OLD, NEW, "1" * 64, "2" * 64, ())
    latest = migration.Lineage(NEW, child, BOUNDARY, "3" * 64, (), old)
    with migration.registered(latest, latest.digest):
        assert migration.receipt_code(child, old.receipt) == child
        assert migration.receipt_code(child, latest.receipt) == NEW
        assert migration.receipt_code(NEW, old.receipt) == OLD
        with pytest.raises(ValueError, match="Missing approved predecessor"):
            migration.require_boundary(child, {BOUNDARY}, "9" * 64)
    for forged in (
        replace(latest, previous="7" * 40),
        replace(latest, parent=replace(old, previous=child)),
        replace(latest, parent=replace(old, current=OLD)),
    ):
        with pytest.raises(ValueError), migration.registered(forged, forged.digest):
            pytest.fail()
