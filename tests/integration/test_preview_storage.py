"""The qualified initial candidate can use physical origins absent from the held seed."""

import json

import pytest

from nbatools.data.generation_manifest import MANIFEST_PATH, manifest_bytes
from nbatools.pipeline import generation_publication as objects
from tools import daily_store, preview_storage

POINTER = objects.ACTIVE_GENERATION_PATH.as_posix()
INTERMEDIATE = "generations/intermediate/raw/earlier.csv"
MANIFEST = f"generations/preview/{MANIFEST_PATH}"


@pytest.fixture
def preview(tmp_path):
    def tree(generation, contents):
        root = tmp_path / generation
        (root / "raw").mkdir(parents=True)
        for name, (payload, _) in contents.items():
            (root / "raw" / name).write_bytes(payload)
        path = objects._write_generation_manifest(root, generation)
        document = daily_store.read(path)
        document["schema_version"] = 2
        for row in document["files"]:
            if origin := contents[row["path"].removeprefix("raw/")][1]:
                row["storage_generation"] = origin
        path.write_bytes(manifest_bytes(document))
        return root, daily_store.digest(path)

    common = {"retained.csv": (b"shared", "oldest")}
    held, digest = tree("held", {**common, "held-only.csv": (b"only", None)})
    target, pin = tree(
        "preview",
        {**common, "earlier.csv": (b"earlier", "intermediate"), "new.csv": (b"new", None)},
    )
    client = preview_storage._Preview(held, dict(generation_id=held.name, manifest_sha256=digest))
    prior = objects.verify_r2_candidate(client, "isolated", held.name, digest)
    return client, target, pin, prior


def test_stage_preserves_exact_origins_and_retries_without_rewriting(preview):
    client, target, pin, prior = preview
    pointer = client.objects[POINTER]
    projection = client.stage(target, pin, prior)
    assert projection["reused_files"] == 1
    assert projection["data_and_manifest_puts"] == 3
    assert projection["data_and_manifest_bytes"] == client.immutable_bytes
    assert client.objects == {
        POINTER: pointer,
        INTERMEDIATE: b"earlier",
        "generations/preview/raw/new.csv": b"new",
        MANIFEST: (target / MANIFEST_PATH).read_bytes(),
    }
    assert list(client.objects)[-1] == MANIFEST
    assert (
        client.read(Bucket="isolated", Key="generations/oldest/raw/retained.csv")["Body"].read()
        == b"shared"
    )
    assert client.stage(target, pin, prior) == projection
    assert client.calls.count("immutable_put") == 3 and "pointer_put" not in client.calls
    for key in (POINTER, "generations/held/raw/held-only.csv"):
        with pytest.raises(ValueError, match="outside"):
            client.read(Bucket="isolated", Key=key)
    with pytest.raises(ValueError, match="active pointer"):
        client.get_object(Bucket="isolated", Key=POINTER)
    with pytest.raises(ValueError, match="immutable"):
        client.put_object(Bucket="isolated", Key=POINTER, IfNoneMatch="*")


def test_staging_rejects_changed_candidate_and_conflicting_origin_before_writes(preview):
    client, target, pin, prior = preview
    with pytest.raises(ValueError, match="independent pin"):
        client.stage(target, "0" * 64, prior)
    shared = next(row for row in prior["files"] if row["path"] == "raw/retained.csv")
    shared["sha256"] = "f" * 64
    with pytest.raises(ValueError, match="Reused physical object differs"):
        client.stage(target, pin, prior)
    assert "immutable_put" not in client.calls


def test_corrupt_intermediate_cannot_hide_behind_valid_metadata(preview):
    client, target, pin, prior = preview
    client.stage(target, pin, prior)
    client.objects[INTERMEDIATE] = b"changed"
    with pytest.raises(objects.GenerationValidationError, match="checksum"):
        client.stage(target, pin, prior)
    assert client.calls.count("immutable_put") == 3


def test_rehearsal_refuses_unqualified_preview(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "local")
    (tmp_path / "qualification.json").write_text("{}")
    with pytest.raises(ValueError, match="Independent qualification"):
        preview_storage.rehearse(tmp_path, tmp_path)


def test_native_handler_uses_offline_http_streams():
    response = preview_storage._request("GET", "/health", json=None)
    assert response.status_code == 200 and json.loads(response.content)["status"] == "ok"
