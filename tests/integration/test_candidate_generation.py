"""Candidate isolation, integrity and pointer-only activation contracts."""

import json

import pytest

from nbatools.pipeline import generation_publication as pub
from tests.integration.test_generation_publication import FakeR2Client, _write_valid_source


def prepared(tmp_path):
    source = tmp_path / "data"
    _write_valid_source(source, "retained")
    client = FakeR2Client()
    base = pub.publish_r2_generation("base", source_dir=source, client=client, bucket_name="b")
    local = pub.publish_local_generation(
        "candidate", source_dir=source, data_root=tmp_path / "local"
    )
    client.put_order.clear()
    return (
        source,
        client,
        dict(
            expected_base="base",
            expected_base_manifest_sha256=base.manifest_sha256,
            expected_manifest_sha256=local.manifest_sha256,
            client=client,
            bucket_name="b",
        ),
    )


def test_candidate_upload_never_writes_pointer_then_activation_only_writes_pointer(tmp_path):
    source, client, args = prepared(tmp_path)
    pointer = client.objects["metadata/active_generation.json"]
    original = dict(client.objects)
    result = pub.upload_r2_candidate("candidate", source_dir=source, **args)
    assert result.action == "candidate_upload"
    assert client.objects["metadata/active_generation.json"] == pointer
    assert client.put_order and all(
        k.startswith("generations/candidate/") for k in client.put_order
    )
    assert all(client.objects[k] == v for k, v in original.items())
    candidate_objects = dict(client.objects)
    client.put_order.clear()
    result = pub.activate_r2_candidate("candidate", **args)
    assert result.action == "candidate_activation"
    assert client.put_order == ["metadata/active_generation.json"]
    assert all(
        client.objects[k] == v
        for k, v in candidate_objects.items()
        if k != "metadata/active_generation.json"
    )
    assert (
        json.loads(client.objects["metadata/active_generation.json"])["previous_generation_id"]
        == "base"
    )


@pytest.mark.parametrize("defect", ["base", "base_hash", "candidate_hash"])
def test_bad_approval_tuple_cannot_upload(tmp_path, defect):
    source, client, args = prepared(tmp_path)
    args[
        {
            "base": "expected_base",
            "base_hash": "expected_base_manifest_sha256",
            "candidate_hash": "expected_manifest_sha256",
        }[defect]
    ] = "wrong"
    with pytest.raises(pub.GenerationPublicationError):
        pub.upload_r2_candidate("candidate", source_dir=source, **args)
    assert not client.put_order


def test_partial_upload_failure_keeps_base(tmp_path):
    source, client, args = prepared(tmp_path)
    before = client.objects["metadata/active_generation.json"]
    client.fail_put_keys.add("generations/candidate/raw/sample.csv")
    with pytest.raises(pub.GenerationPublicationError):
        pub.upload_r2_candidate("candidate", source_dir=source, **args)
    assert client.objects["metadata/active_generation.json"] == before
    assert "metadata/active_generation.json" not in client.put_order


def test_activation_rejects_body_corruption_even_when_metadata_matches(tmp_path):
    source, client, args = prepared(tmp_path)
    pub.upload_r2_candidate("candidate", source_dir=source, **args)
    path = "generations/candidate/raw/sample.csv"
    client.objects[path] = b"x" * len(client.objects[path])
    client.put_order.clear()
    with pytest.raises(pub.GenerationValidationError, match="checksum"):
        pub.activate_r2_candidate("candidate", **args)
    assert not client.put_order


def test_activation_compare_and_swap_rejects_race_without_reupload(tmp_path):
    source, client, args = prepared(tmp_path)
    pub.upload_r2_candidate("candidate", source_dir=source, **args)
    client.put_order.clear()
    client.pointer_conflict_payload = json.dumps(dict(generation_id="another")).encode()
    with pytest.raises(pub.GenerationConflictError):
        pub.activate_r2_candidate("candidate", **args)
    assert not client.put_order


def test_upload_rejects_corruption_of_an_existing_candidate(tmp_path):
    source, client, args = prepared(tmp_path)
    pub.upload_r2_candidate("candidate", source_dir=source, **args)
    key = "generations/candidate/raw/sample.csv"
    client.objects[key] = b"x" * len(client.objects[key])
    with pytest.raises(pub.GenerationValidationError):
        pub.upload_r2_candidate("candidate", source_dir=source, **args)


def test_preview_pin_is_preview_only_and_authenticates_exact_manifest(tmp_path, monkeypatch):
    from nbatools.data import candidate_preview as preview
    from nbatools.data.data_source import DataSourceConfigError, R2Config, _R2DataSource
    from tests.integration.test_data_source import published_generation_objects

    client = FakeR2Client()
    objects, digest = published_generation_objects("candidate", {"raw/sample.csv": b"published"})
    client.objects.update(objects)
    monkeypatch.setenv("NBATOOLS_R2_CACHE_DIR", str(tmp_path))
    source = _R2DataSource(R2Config("account", "key", "secret", "b"), client=client)
    monkeypatch.setenv(preview.MANIFEST_ENV, digest)
    monkeypatch.setenv("DATA_SOURCE", "r2")
    monkeypatch.setenv("NBATOOLS_DATA_GENERATION", "candidate")
    for mode in ("production", "development", ""):
        monkeypatch.setenv("VERCEL_ENV", mode)
        with pytest.raises(DataSourceConfigError):
            preview.verify_pin(source, "candidate")
    monkeypatch.setenv("VERCEL_ENV", "preview")
    preview.verify_pin(source, "candidate")
    monkeypatch.setenv("NBATOOLS_DATA_GENERATION", "legacy")
    with pytest.raises(DataSourceConfigError, match="explicit R2 preview"):
        preview.verify_pin(source, "legacy")
    monkeypatch.setenv("NBATOOLS_DATA_GENERATION", "candidate")
    monkeypatch.setenv(preview.MANIFEST_ENV, "0" * 64)
    with pytest.raises(DataSourceConfigError, match="checksum"):
        preview.verify_pin(source, "candidate")


def test_candidate_diagnostics_do_nothing_without_preview_pin(monkeypatch):
    from nbatools.data.candidate_preview import MANIFEST_ENV, ColdQualification

    monkeypatch.delenv(MANIFEST_ENV, raising=False)
    with ColdQualification() as qualification:
        pass
    assert qualification.headers == {}


def test_candidate_client_disables_sdk_retries_without_changing_legacy(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(pub, "load_r2_config", lambda **kwargs: SimpleNamespace(bucket_name="b"))
    calls = []
    monkeypatch.setattr(
        pub, "create_r2_client", lambda config, **kwargs: calls.append(kwargs) or "client"
    )
    pub._resolve_r2_target(
        client=None, bucket_name=None, env=None, env_file=None, disable_retries=True
    )
    pub._resolve_r2_target(client=None, bucket_name=None, env=None, env_file=None)
    assert calls == [{"disable_retries": True}, {}]
