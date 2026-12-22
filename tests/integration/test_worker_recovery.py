"""No cloud calls. Exercise independent failure, recovery, and immutable pins."""

import json
import zipfile
from io import BytesIO

import pytest

from nbatools.operations.recovery_drill import _InMemoryR2Client
from tools import daily_publication, daily_worker, worker_recovery
from tools import daily_store as store


class Storage(_InMemoryR2Client):
    def get_object(self, *, Bucket, Key):
        assert Bucket == worker_recovery.BUCKET
        return dict(self.head_object(Bucket=Bucket, Key=Key), Body=BytesIO(self.objects[Key]))

    def put_object(self, **request):
        assert request["Bucket"] == worker_recovery.BUCKET
        assert request.get("IfNoneMatch") == "*" or (
            request["Key"] == worker_recovery.HEAD and request["IfMatch"]
        )
        return super().put_object(**request)


@pytest.fixture
def private(monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "local")
    return worker_recovery.Recovery(Storage(), lambda size: size <= 100_000)


def seed(private, path):
    with private.session(path, initialize=True) as save:
        initial = path / "initial"
        initial.mkdir(parents=True)
        archive = initial / "worker.zip"
        with zipfile.ZipFile(archive, "x") as z:
            z.writestr("worker.json", b"{}")
        daily_worker._commit(
            path,
            None,
            dict(generation_id="test", directory="initial", worker_sha256=store.digest(archive)),
        )
        return save()


def test_cold_worker_retains_claim_and_interrupted_transaction(private, tmp_path):
    first = seed(private, tmp_path / "original")
    run = tmp_path / "run"
    name = "a" * 32
    with pytest.raises(InterruptedError), private.session(run):
        store._write_once(run / "runs/update-20261221T1417.json", b"pending")
        worker_recovery.flush()
        old = store.read(run / "verified.json")
        folder = run / name
        store._write_once(folder / "worker.zip", (run / "initial/worker.zip").read_bytes())
        for item in ("authority", "proposal"):
            store._write_once(folder / f"{item}.json", b"{}")
        transaction = dict(directory=name, worker_sha256=old["worker_sha256"])
        daily_worker._commit(run, old, dict(old, transaction=transaction))
        daily_publication._save(folder / "publication/intent.json", {"intent": True})
        raise InterruptedError()
    fresh = tmp_path / "clean"
    with private.session(fresh):
        assert store.read(fresh / "verified.json")["transaction"] == transaction
        assert (fresh / "runs/update-20261221T1417.json").read_bytes() == b"pending"
        assert store.read(fresh / name / "publication/intent.json") == {"intent": True}
    previous = tmp_path / "rollback"
    private.restore(first, previous)
    assert "transaction" not in store.read(previous / "verified.json")
    assert (previous / "initial/worker.zip").is_file()


def test_refuse_overwrite_corruption_unexpected_files_and_unapproved_bytes(private, tmp_path):
    seed(private, tmp_path / "original")
    head = private.client.objects[worker_recovery.HEAD]
    with pytest.raises(Exception, match="PreconditionFailed"):
        seed(private, tmp_path / "other")
    with pytest.raises(ValueError, match="Unexpected private"):
        with private.session(tmp_path / "changed"):
            (tmp_path / "changed/.env").write_bytes(b"do not upload")
    assert b"do not upload" not in private.client.objects.values()
    with pytest.raises(ValueError, match="headroom"):
        worker_recovery.Recovery(private.client).preserve(b"x", store.sha(b"x"))
    assert private.client.objects[worker_recovery.HEAD] == head
    index = json.loads(head)["index"]
    private.client.objects["objects/" + index] = b"altered"
    with pytest.raises(ValueError, match="checksum"):
        private.restore(index, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_stale_claim_cannot_win_and_a_failed_save_stops_the_job(private, tmp_path):
    seed(private, tmp_path / "original")
    root = tmp_path / "stale"
    with pytest.raises(ValueError, match="clean runner"):
        with private.session(root) as save:
            store._write_once(root / "runs/monitor-20261221T1247.json", b"pending")
            private.client.objects[worker_recovery.HEAD] = b"another run"
            with pytest.raises(Exception, match="PreconditionFailed"):
                save()
    assert private.client.objects[worker_recovery.HEAD] == b"another run"


@pytest.mark.parametrize("name", ["../data", "/root", "initial/.env", "runs/bad.json"])
def test_unsafe_index_never_extracted(private, tmp_path, name):
    pin = private.preserve(b"x", store.sha(b"x"))
    raw = store.encode(dict(files={"verified.json": pin, name: pin}))
    key = private.preserve(raw, store.sha(raw))
    with pytest.raises(ValueError, match="path"):
        private.restore(key, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_reuse_exact_compressed_history_and_receipts_without_delta_chain(private, tmp_path):
    from tools import worker_parts

    def checkpoint(day):
        data, worker = BytesIO(), BytesIO()
        with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
            historical = zipfile.ZipInfo("raw/old.csv", (2026, 12, day, 7, 11, 10))
            archive.writestr(historical, b"Same data, different ZIP header" * 32)
            archive.writestr("metadata/generation_manifest.json", bytes([day]) * 20)
        with zipfile.ZipFile(worker, "w") as outer:
            outer.writestr("worker.json", b"{}")
            outer.writestr("backups/base/generation.zip", data.getvalue())
            outer.writestr("receipts/" + "c" * 64 + ".json", b"previous")
            outer.writestr("receipts/" + "d" * 64 + ".json", bytes([day]))
        return worker.getvalue()

    def save(day):
        raw = checkpoint(day)
        pin = store.sha(raw)
        index = worker_parts.save(raw, pin, private.preserve)
        layout = json.loads(private.fetch(index))
        assert worker_parts.restore(index, pin, len(raw), private.fetch) == raw
        with pytest.raises(ValueError, match="layout"):
            worker_parts.restore(index, pin, len(raw) - 1, private.fetch)
        return raw, index, layout

    first, previous, older = save(18)
    second, current, latest = save(19)
    assert first != second and older["frame"] != latest["frame"]
    assert older["history"] == latest["history"] and latest["history"]
    assert older["spans"][1][2] == latest["spans"][1][2] == store.sha(b"previous")
    # A new version does not depend on earlier indexes or unrelated earlier bytes.
    private.client.objects["objects/" + previous] = b"broken"
    assert worker_parts.restore(current, store.sha(second), len(second), private.fetch) == second
    private.client.objects["objects/" + latest["history"]] = b"changed"
    with pytest.raises(ValueError, match="checksum"):
        worker_parts.restore(current, store.sha(second), len(second), private.fetch)


def test_cannot_restore_overlapping_components_or_unbound_archive(private):
    from tools import worker_parts

    raw = b"old"
    pin = private.preserve(raw, store.sha(raw))
    layout = dict(format=1, archive=pin, size=3, frame=pin, history=None, spans=[])
    for change in (dict(archive="f" * 64), dict(spans=[[4, 5, None]]), dict(spans=[[0, 2, pin]])):
        modified = store.encode(dict(layout, **change))
        key = private.preserve(modified, store.sha(modified))
        with pytest.raises(ValueError):
            worker_parts.restore(key, pin, 3, private.fetch)


def test_existing_unsplit_private_indexes_still_restore(private, tmp_path):
    files = {"verified.json": private.preserve(b"{}", store.sha(b"{}"))}
    archive = b"old bytes"
    files["initial/worker.zip"] = private.preserve(archive, store.sha(archive))
    index = store.encode(dict(previous=None, files=files))
    pin = private.preserve(index, store.sha(index))
    assert private.restore(pin, tmp_path / "restored") == files
    assert (tmp_path / "restored/initial/worker.zip").read_bytes() == archive
