"""The handoff is isolated by default and keeps the last verified worker on failure."""

from datetime import UTC, datetime

import pytest

from tools import daily_worker as worker

store = worker.store
CODE = "e" * 40


def test_no_ambient_writer_or_synthetic_scheduler_authority(monkeypatch):
    event = dict(
        repository="Bet-Zero/nbatools",
        ref="refs/heads/main",
        sha=CODE,
        workflow_ref="Bet-Zero/nbatools/.github/workflows/daily-core-refresh.yml@refs/heads/main",
        run_attempt="1",
        run_id="321",
        event_name="schedule",
    )
    admitted = []

    def binding(values):
        return worker.Scheduled(object(), "dummy", values, lambda: admitted.append(True) is None)

    with pytest.raises(ValueError, match="disabled"):
        binding(event).authorize(CODE)
    monkeypatch.setattr(worker.publication, "SCHEDULED_BUCKET", "dummy")
    for name in event:
        with pytest.raises(ValueError, match="disabled"):
            binding(dict(event, **{name: "wrong"})).authorize(CODE)
    assert not admitted
    assert binding(event).authorize(CODE) == "321"
    with pytest.raises(ValueError, match="allowances"):
        worker.Scheduled(object(), "dummy", event, lambda: None).authorize(CODE)


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.setattr(store, "code_revision", lambda: CODE)
    seed = dict(
        schema_version=1,
        generation_id="seed",
        manifest_sha256="a" * 64,
        receipt_sha256=worker.CLOCKS_QUALIFICATION,
        previous_generation_id=None,
        published_at="2026-12-12T13:47:00+00:00",
    )
    root = tmp_path / "worker"
    vault = tmp_path / "private"
    root.mkdir()
    store._finish_seed(root, CODE, seed)
    monkeypatch.setattr(store, "verified_state", lambda root, code, **kwargs: (seed, None, None))

    def save(root, archive):
        archive.write_bytes(b"private backup")
        return dict(sha256=store.digest(archive), generation="seed", code_sha=CODE)

    monkeypatch.setattr(worker.handoff, "checkpoint", save)
    worker.initialize(root, vault)
    captured = tmp_path / "core-observation.json"
    captured.write_bytes(store.encode(dict(games_due={"checked_at": "2026-12-12T14:17:00+00:00"})))
    return root, vault, seed


def dispatch(root, vault, hour):
    return worker.run(
        root,
        vault,
        "update",
        at=datetime(2026, 12, 12, hour, 17, tzinfo=UTC),
        replay=root.parent,
        exact=root.parent,
    )


def test_slot_claims_survive_disposable_worker_and_unchanged_does_not_republish(job, monkeypatch):
    root, vault, _ = job
    before = store.read(vault / worker.HEAD)
    called = []

    def advance(*args, **kwargs):
        called.append(1)
        return dict(state="unchanged")

    monkeypatch.setattr(worker.update, "advance", advance)
    assert dispatch(root, vault, 14)["state"] == "unchanged"
    assert dispatch(root, vault, 14)["state"] == "unchanged"
    assert dispatch(root, vault, 18)["state"] == "retry_unnecessary"
    assert called == [1] and store.read(vault / worker.HEAD) == before
    assert len(list((vault / "replays").glob("*.json"))) == 1
    assert not (root / "replays").exists()


def test_external_failure_rolls_back_the_worker_and_keeps_the_retry(job, monkeypatch):
    root, vault, seed = job
    before = store.read(vault / worker.HEAD)

    def advance(root, **kwargs):
        pointer = dict(seed, previous_generation_id="seed", generation_id="attempt")
        (root / store.POINTER).write_bytes(store.encode(pointer))
        return dict(state="verified", pointer=pointer)

    def interrupted(*args):
        raise RuntimeError("failed object check")

    monkeypatch.setattr(worker.update, "advance", advance)
    monkeypatch.setattr(worker, "_publish", interrupted)
    first = dispatch(root, vault, 14)
    assert first["state"] == "failed" and not first["notification_required"]
    assert store.read(root / store.POINTER) == seed
    assert store.read(vault / worker.HEAD) == before
    second = dispatch(root, vault, 18)
    assert second["state"] == "failed" and second["notification_required"]


def test_retry_retains_partial_downloads_without_moving_the_publication(job, monkeypatch):
    root, vault, seed = job

    def failed(root, **kwargs):
        (root / "cache").mkdir()
        (root / "cache/ledger.json").write_bytes(b"partial")
        raise TimeoutError("late response")

    monkeypatch.setattr(worker.update, "advance", failed)
    assert dispatch(root, vault, 14)["state"] == "failed"
    head = store.read(vault / worker.HEAD)
    assert head["generation_id"] == seed["generation_id"]
    assert (vault / head["retry"]["directory"] / "worker.zip").is_file()
    assert store.read(root / store.POINTER) == seed


def test_inconsistent_worker_does_not_begin_acquisition(job):
    root, vault, _ = job
    package = vault / "initial/worker.zip"
    package.write_bytes(b"altered")
    with pytest.raises(ValueError, match="Independent"):
        dispatch(root, vault, 14)


def test_preexisting_basic_or_intermediate_seed_cannot_initialize(job):
    root, vault, seed = job
    (root / store.POINTER).write_bytes(store.encode(dict(seed, receipt_sha256=store.SEED_RECEIPT)))
    with pytest.raises(ValueError, match="complete qualification"):
        worker.initialize(root, vault.parent / "different")
