"""The removable private handoff is trusted only with a separate digest and exact code."""

import json
import stat
import zipfile
from pathlib import Path

import pytest

from tools import daily_handoff as handoff
from tools import daily_store as store


@pytest.fixture
def worker(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    root = tmp_path / "worker"
    root.mkdir()
    code = "a" * 40
    pointer = dict(
        generation_id=store.SEED,
        manifest_sha256="d" * 64,
        receipt_sha256=store.SEED_RECEIPT,
        published_at="2026-12-12T14:30:00+00:00",
    )
    store._finish_seed(root, code, pointer)
    monkeypatch.setattr(store, "code_revision", lambda: code)
    folder = root / "backups" / store.SEED
    folder.mkdir(parents=True)
    (folder / "generation.zip").write_bytes(b"archive")
    (folder / "backup-receipt.json").write_bytes(b"{}")
    (folder / "unexpected.env").write_bytes(b"not part of evidence")
    (root / "runs").mkdir()
    (root / "runs/update-20261212T1417.json").write_bytes(b'{"state":"verified"}')
    (root / "runs/leftover.log").write_bytes(b"unrelated")
    (root / "cache").mkdir()
    (root / "cache/scratch.original").write_bytes(b"unused")

    def verified(path, expected, **kw):
        assert expected == code
        assert kw.get("pointer", pointer) == pointer
        assert (path / "backups" / store.SEED / "generation.zip").read_bytes() == b"archive"
        return pointer, None, None

    monkeypatch.setattr(store, "verified_state", verified)
    monkeypatch.setattr(store, "check_tree", lambda *_: {})
    monkeypatch.setattr(handoff, "restore_backup", lambda *_: {"files": 990})
    monkeypatch.setattr(
        handoff,
        "local_probe",
        lambda *args, **kwargs: dict(ready=True, monitor=True, missing_due_games=[]),
    )
    return root, tmp_path / "private.zip", tmp_path / "other"


def test_clean_worker_restores_only_authorized_state_and_claims(worker):
    root, path, new = worker
    saved = handoff.checkpoint(root, path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert saved["production_writes"] == 0
    with zipfile.ZipFile(path) as archive:
        assert set(archive.namelist()) == {
            "worker.json",
            f"backups/{store.SEED}/generation.zip",
            f"backups/{store.SEED}/backup-receipt.json",
            "runs/update-20261212T1417.json",
        }
        assert str(root) not in archive.read("worker.json").decode()
    with pytest.raises(FileExistsError):
        handoff.checkpoint(root, path)
    restored = handoff.resume(path, saved["sha256"], new)
    assert restored["state"] == "restored"
    assert store.read(new / store.POINTER) == store.read(root / store.POINTER)
    assert store.read(new / store.MARKER)["root"] == str(new)
    assert (new / "runs/update-20261212T1417.json").is_file()
    with pytest.raises(FileExistsError):
        handoff.resume(path, saved["sha256"], new)


def test_wrong_pin_changed_code_and_failed_probe_never_enable_a_worker(worker, monkeypatch):
    root, path, new = worker
    saved = handoff.checkpoint(root, path)
    with pytest.raises(ValueError, match="checksum"):
        handoff.resume(path, "0" * 64, new)
    with monkeypatch.context() as patch:
        patch.setattr(store, "code_revision", lambda: "b" * 40)
        with pytest.raises(ValueError, match="exact committed"):
            handoff.resume(path, saved["sha256"], new)
    assert not new.exists()
    monkeypatch.setattr(
        handoff,
        "local_probe",
        lambda *a, **kw: dict(
            generation=store.SEED, ready=False, monitor=False, missing_due_games=["0022600001"]
        ),
    )
    with pytest.raises(ValueError, match="API or schedule"):
        handoff.resume(path, saved["sha256"], new)
    assert not (new / store.MARKER).exists()
    assert not (new / store.POINTER).exists()


@pytest.mark.parametrize(
    "name",
    [
        "../outside",
        "/tmp/escape",
        "cache/../token",
        ".isolated-daily",
        "cache/credentials.json",
        "captures/" + "a" * 64 + "/supplements/private.json",
    ],
)
def test_no_unexpected_members_even_if_a_checksum_is_supplied(worker, name):
    _, path, new = worker
    with zipfile.ZipFile(path, "x") as archive:
        archive.writestr("worker.json", json.dumps({}))
        archive.writestr(name, b"not permitted")
    with pytest.raises(ValueError, match="Unexpected"):
        handoff.resume(path, store.digest(path), new)
    assert not new.exists()


def test_no_public_or_self_referential_checkpoint(worker, monkeypatch):
    root, path, _ = worker
    with pytest.raises(ValueError, match="outside"):
        handoff.checkpoint(root, root / "backup.zip")
    link = Path(str(path) + "-alias")
    link.symlink_to(root)
    with pytest.raises(ValueError, match="isolated"):
        handoff.checkpoint(root, link / "test.zip")
    monkeypatch.setenv("VERCEL_ENV", "preview")
    with pytest.raises(ValueError, match="isolated"):
        handoff.checkpoint(root, path)


def test_invalid_or_unrelated_source_cache_fails_closed(worker):
    root, archive, _ = worker
    cache = handoff.SourceCache(root / "cache")
    cache.data["imports"]["one"] = {}
    cache.save()
    with pytest.raises(ValueError, match="dedicated"):
        handoff.checkpoint(root, archive)
    assert not archive.exists()
