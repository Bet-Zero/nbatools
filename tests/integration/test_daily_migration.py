"""The old checkpoint, immutable receipts and slot claims cannot authorize new code."""

import json
import zipfile
from dataclasses import dataclass, replace
from datetime import datetime
from io import BytesIO

import pytest

from nbatools.operations.recovery_drill import _InMemoryR2Client
from tools import daily_handoff as handoff
from tools import daily_install as install
from tools import daily_jobs as jobs
from tools import daily_migration as migration
from tools import daily_store as store
from tools import worker_recovery as recovery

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
            backup = BytesIO()
            with zipfile.ZipFile(backup, "w") as database:
                database.writestr("raw/history.csv", b"kept")
            out.writestr("backups/test/generation.zip", backup.getvalue())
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


class PrivateStorage(_InMemoryR2Client):
    def __init__(self):
        super().__init__()
        self.writes = []
        self.before = None
        self.after = None

    def get_object(self, *, Bucket, Key):
        assert Bucket == recovery.BUCKET
        return dict(self.head_object(Bucket=Bucket, Key=Key), Body=BytesIO(self.objects[Key]))

    def put_object(self, **args):
        assert args["Bucket"] == recovery.BUCKET
        key = args["Key"]
        if key == recovery.HEAD:
            assert args.get("IfMatch") and args["IfMatch"] != "*" and "IfNoneMatch" not in args
        else:
            assert args["IfNoneMatch"] == "*" and "IfMatch" not in args
        if self.before:
            self.before(key)
        response = super().put_object(**args)
        self.writes.append(key)
        if self.after:
            self.after(key)
        return response


@dataclass(frozen=True)
class Registration:
    pointer: dict
    revision: str = OLD
    lineage_sha256: str | None = None


ACCOUNT = "1" * 32


@pytest.fixture
def reviewed(vault, tmp_path):
    storage = PrivateStorage()
    private = recovery.Recovery(storage, lambda size: 0 < size < 100_000)
    index = install._index(vault, None, preserve=private.preserve)
    storage.objects[recovery.HEAD] = store.encode(dict(index=index))
    head = store.read(vault / "verified.json")
    binding = Registration(
        {k: head[k] for k in ("generation_id", "receipt_sha256", "manifest_sha256", "published_at")}
    )
    work = tmp_path / "review"
    storage.writes.clear()
    approval = install.prepare(recovery.Recovery(storage), work, binding, ACCOUNT)
    assert not storage.writes
    return private, work, binding, ACCOUNT, approval


def test_install_check_repeat_and_rollback_keep_immutable_history(reviewed, tmp_path):
    private, work, binding, account, digest = reviewed
    storage = private.client
    plan = store.read(work / "review.json")
    assert install.apply(*reviewed) == "ready" and not storage.writes
    assert install.apply(*reviewed, action="install") == "installed"
    assert install._head(private)[0] == plan["successor"]
    assert install.apply(recovery.Recovery(storage), work, binding, account, digest) == "installed"
    assert install.apply(*reviewed, action="install") == "installed"
    assert storage.writes.count(recovery.HEAD) == 1
    assert install.apply(*reviewed, action="rollback") == "rolled back"
    assert install.apply(*reviewed, action="rollback") == "rolled back"
    assert install.apply(*reviewed) == "rolled back"
    assert storage.writes.count(recovery.HEAD) == 2
    current = install._head(private)[0]
    assert json.loads(private.fetch(current))["previous"] == plan["successor"]
    assert json.loads(private.fetch(plan["successor"]))["previous"] == plan["previous"]
    private.restore(current, tmp_path / "restored")
    assert pin(tmp_path / "restored") == pin(work / "source")
    with pytest.raises(ValueError, match="Stale"):
        install.apply(*reviewed, action="install")


@pytest.mark.parametrize(
    "change",
    [
        "approval",
        "plan",
        "source",
        "output",
        "registration",
        "code",
        "account",
        "lineage",
        "etag",
        "claim",
    ],
)
def test_refuse_unreviewed_install(reviewed, monkeypatch, change, tmp_path):
    private, work, binding, account, approval = reviewed
    if change == "approval":
        approval = "0" * 64
    if change == "plan":
        (work / "review.json").write_bytes(b"{}")
    if change == "source":
        (work / "source/initial/worker.zip").write_bytes(b"bad")
    if change == "output":
        (work / "output/initial/worker.zip").write_bytes(b"bad")
    if change == "registration":
        binding = replace(binding, revision="d" * 40)
    if change == "code":
        monkeypatch.setattr(store, "code_revision", lambda: "e" * 40)
    if change == "account":
        account = "2" * 32
    if change == "lineage":
        binding = replace(binding, lineage_sha256="1" * 64)
    if change == "etag":
        read = private._read

        def wildcard(key, limit):
            raw, tag = read(key, limit)
            return raw, "*" if key == recovery.HEAD else tag

        monkeypatch.setattr(private, "_read", wildcard)
    if change == "claim":
        other = tmp_path / "other"
        with private.session(other):
            store._write_once(other / "runs/monitor-20261226T1447.json", b"newer")
    before = dict(private.client.objects)
    with pytest.raises(ValueError):
        install.apply(private, work, binding, account, approval, action="install")
    assert private.client.objects == before


@pytest.mark.parametrize("writer", ["monitor", "update"])
@pytest.mark.parametrize("action", ["install", "rollback"])
def test_racing_slot_wins_exact_conditional_write(reviewed, tmp_path, writer, action):
    private = reviewed[0]
    if action == "rollback":
        install.apply(*reviewed, action="install")
    later = tmp_path / "later"

    def race(key):
        if key != recovery.HEAD:
            return
        private.client.before = None
        with private.session(later):
            store._write_once(later / f"runs/{writer}-20261226T1417.json", b"newer")
            if writer == "update":
                head = store.read(later / "verified.json")
                (later / "verified.json").write_bytes(
                    store.encode(dict(head, initialized_at="later"))
                )

    private.client.before = race
    with pytest.raises(Exception, match="PreconditionFailed"):
        install.apply(*reviewed, action=action)
    live = tmp_path / "live"
    private.restore(install._head(private)[0], live)
    assert pin(live) == pin(later)
    with pytest.raises(ValueError, match="Stale"):
        install.apply(*reviewed, action=action)


@pytest.mark.parametrize("point", ["parts", "before", "lost", "verification"])
def test_safe_restart_without_duplicate_writes(reviewed, point, monkeypatch):
    private, work, *_ = reviewed
    storage = private.client
    original = install._head(private)

    def stop(key):
        if (key == recovery.HEAD) == (point != "parts"):
            raise InterruptedError()

    if point == "verification":
        read = private.restore

        def damaged(index, vault, **options):
            result = read(index, vault, **options)
            if vault.name == "readback":
                (vault / "verified.json").write_bytes(b"{}")
            return result

        monkeypatch.setattr(private, "restore", damaged)
    elif point == "before":
        storage.before = stop
    else:
        storage.after = stop
    with pytest.raises((InterruptedError, ValueError, KeyError)):
        install.apply(*reviewed, action="install")
    assert (install._head(private) == original) == (point in {"parts", "before"})
    storage.before = storage.after = None
    fresh = recovery.Recovery(storage, lambda _: True)
    assert install.apply(fresh, *reviewed[1:], action="install") == "installed"
    assert len(set(storage.writes)) == len(storage.writes)
    assert storage.writes.count(recovery.HEAD) == 1


def test_installed_lineage_accepted_by_next_release(reviewed, tmp_path, monkeypatch):
    private, work, binding, account, _ = reviewed
    install.apply(*reviewed, action="install")
    plan = store.read(work / "review.json")
    third = "f" * 40
    monkeypatch.setattr(store, "code_revision", lambda: third)
    updated = replace(binding, revision=NEW, lineage_sha256=plan["lineage"])
    newer = tmp_path / "second"
    digest = install.prepare(private, newer, updated, account)
    install.apply(private, newer, updated, account, digest, action="install")
    second = store.read(newer / "review.json")
    assert second["previous"] == plan["successor"]
    from types import SimpleNamespace

    with migration.approved(
        SimpleNamespace(revision=third, lineage_sha256=second["lineage"]), private
    ):
        assert migration.receipt_code(third, BOUNDARY) == OLD
        migration.require_boundary(third, set(), BOUNDARY)
        with pytest.raises(ValueError, match="predecessor"):
            migration.require_boundary(third, set(), "1" * 64)


def test_protected_commands_use_only_expected_role(reviewed, monkeypatch, tmp_path, capsys):
    import sys
    from types import SimpleNamespace

    private, _, binding, account, _ = reviewed
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setenv("R2_ACCOUNT_ID", account)
    for role in ("STAGE", "RECOVERY", "DAILY", "BACKUP"):
        for field in ("ACCESS_KEY_ID", "SECRET_ACCESS_KEY"):
            monkeypatch.delenv(f"{role}_{field}", raising=False)
    monkeypatch.setattr(install, "_registration", lambda: binding)
    usage = SimpleNamespace(check=lambda: True)
    monkeypatch.setattr(install.storage, "account_usage", lambda: usage)
    roles = []

    def connect(role, actual, *, read_only):
        assert actual is usage
        roles.append((role, read_only))
        return private.client

    monkeypatch.setattr(private.client, "close", lambda: None, raising=False)
    monkeypatch.setattr(install.storage, "connect", connect)
    work = tmp_path / "operator"

    def run(action, *args):
        monkeypatch.setattr(sys, "argv", ["daily_install", action, str(work), *args])
        install.main()
        return capsys.readouterr().out.strip()

    review = run("prepare")
    digest = store.digest(work / "review.json")
    assert review.endswith(digest)
    assert run("check", "--approval", digest) == "ready"
    assert not private.client.writes
    assert run("install", "--approval", digest) == "installed"
    assert run("check", "--approval", digest) == "installed"
    assert run("rollback", "--approval", digest) == "rolled back"
    with pytest.raises(SystemExit):
        run("install")
    monkeypatch.setenv("DAILY_ACCESS_KEY_ID", "other")
    with pytest.raises(SystemExit):
        run("install", "--approval", digest)
    assert roles == [
        ("BACKUP", True),
        ("BACKUP", True),
        ("RECOVERY", False),
        ("BACKUP", True),
        ("RECOVERY", False),
    ]


@pytest.mark.parametrize("lineage", [None, "3" * 64])
def test_install_registration_requires_exact_committed_scheduler(monkeypatch, lineage):
    binding = install.schedule_release.Binding(
        OLD,
        "123",
        "e" * 64,
        "daily-current-" + "d" * 24,
        "f" * 64,
        "2026-12-23T14:17:00+00:00",
        lineage,
    )
    raw = binding.render().encode()
    monkeypatch.setattr(store, "QUALIFIED", {})
    monkeypatch.setattr(store, "code_revision", lambda: NEW)

    def read(args, **kw):
        assert args == ["git", "show", f"HEAD:{install.worker.WORKFLOW_PATH}"]
        return raw

    def check(args, **kw):
        assert args == ["git", "merge-base", "--is-ancestor", OLD, "HEAD"] and kw["check"]

    monkeypatch.setattr(install.subprocess, "check_output", read)
    monkeypatch.setattr(install.subprocess, "run", check)
    assert install._registration() == binding
    raw += b"\n"
    with pytest.raises(ValueError, match="registration"):
        install._registration()


def test_template_change_in_successor_prevents_migration(tmp_path, monkeypatch):
    """M1. Even one extra read permission must invalidate the unchanged workflow."""
    template = tmp_path / "successor.yml"
    raw = install.schedule_release.TEMPLATE.read_text()
    changed = raw.replace("  contents: read\n", "  contents: read\n  pull-requests: read\n")
    assert raw != changed
    template.write_text(changed)
    monkeypatch.setattr(install.schedule_release, "TEMPLATE", template)
    with pytest.raises(install.Refused, match="registration"):
        install._registration()


def test_first_new_update_claim_expires_migration_rollback(reviewed, tmp_path):
    """M3. An update need only claim its slot to put rollback out of date."""
    private = reviewed[0]
    assert install.apply(*reviewed, action="install") == "installed"
    with private.session(tmp_path / "slot"):
        store._write_once(
            tmp_path / "slot/runs/update-20261228T1417.json",
            store.encode(
                dict(task="update", code=NEW, state="pending", slot="2026-12-28T14:17:00+00:00")
            ),
        )
    after = dict(private.client.objects)
    with pytest.raises(install.Refused, match="Stale"):
        install.apply(*reviewed, action="rollback")
    assert private.client.objects == after


def test_rollback_and_lost_ack_readback_do_not_need_release_api(reviewed, monkeypatch):
    from tools import release_eligibility

    assert install.apply(*reviewed, action="install") == "installed"
    monkeypatch.setattr(release_eligibility, "api", lambda path: pytest.fail("GitHub unavailable"))
    assert install.apply(*reviewed, action="install") == "installed"
    assert install.apply(*reviewed, action="rollback") == "rolled back"
    assert install.apply(*reviewed) == "rolled back"
