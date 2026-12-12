"""Adversarial checks for the separate, manual publication authority."""

import copy
import importlib.util
import io
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("publication_gate", ROOT / "tools/r2_publication.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def protected_environment():
    return {
        "name": gate.ENVIRONMENT,
        "id": 123,
        "can_admins_bypass": False,
        "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True},
        "protection_rules": [
            {
                "type": "required_reviewers",
                "reviewers": [{"type": "User", "reviewer": {"id": gate.OWNER_ID}}],
            }
        ],
    }, {"branch_policies": [{"name": "main", "type": "branch"}]}


def test_only_current_owner_environment_approval_is_accepted():
    document, branches = protected_environment()
    audit = dict(publication_ready=True, configuration=document, branches=branches)
    approval = {"state": "approved", "user": {"id": gate.OWNER_ID}, "environments": [{"id": 123}]}
    gate.check_approval(audit, [approval])
    for changes in ({"state": "rejected"}, {"user": {"id": 7}}, {"environments": [{"id": 456}]}):
        with pytest.raises(ValueError):
            gate.check_approval(audit, [approval | changes])
    with pytest.raises(ValueError):
        gate.check_approval(audit, [])
    with pytest.raises(ValueError):
        gate.check_approval(audit | {"publication_ready": False}, [approval])


@pytest.mark.parametrize(
    "change", ["unknown_bypass", "bypass", "wildcard", "tag", "no_reviewer", "other_reviewer"]
)
def test_environment_weakening_fails_closed(change):
    document, branches = protected_environment()
    if change == "unknown_bypass":
        document.pop("can_admins_bypass")
    elif change == "bypass":
        document["can_admins_bypass"] = True
    elif change == "wildcard":
        branches["branch_policies"][0]["name"] = "*"
    elif change == "tag":
        branches["branch_policies"][0]["type"] = "tag"
    elif change == "no_reviewer":
        document["protection_rules"] = []
    else:
        document["protection_rules"][0]["reviewers"][0]["reviewer"]["id"] = 7
    with pytest.raises(ValueError):
        gate.check_environment(document, branches)


def test_unreviewed_changed_or_failed_main_is_rejected(monkeypatch):
    for key, value in dict(
        GITHUB_REPOSITORY=gate.REPOSITORY,
        GITHUB_REF="refs/heads/main",
        GITHUB_EVENT_NAME="workflow_dispatch",
        GITHUB_RUN_ATTEMPT="1",
    ).items():
        monkeypatch.setenv(key, value)
    responses = {
        "/git/ref/heads/main": {"object": {"sha": "abc"}},
        "/commits/abc/pulls": [
            {"merged_at": "today", "merge_commit_sha": "abc", "base": {"ref": "main"}}
        ],
        "/actions/runs?head_sha=abc&event=push&per_page=100": {
            "workflow_runs": [
                {"id": 1, "path": ".github/workflows/ci.yml", "conclusion": "success"}
            ]
        },
    }
    monkeypatch.setattr(gate, "api", lambda path: responses[path])
    gate.check_main_revision("abc")
    baseline = copy.deepcopy(responses)
    for key, value in [
        ("/git/ref/heads/main", {"object": {"sha": "new"}}),
        ("/commits/abc/pulls", []),
        ("/actions/runs?head_sha=abc&event=push&per_page=100", {"workflow_runs": []}),
    ]:
        responses.clear()
        responses.update(copy.deepcopy(baseline))
        responses[key] = value
        with pytest.raises(ValueError):
            gate.check_main_revision("abc")


def test_pointer_authenticates_manifest_bytes():
    raw = json.dumps({"generation_id": "base", "files": [{"path": "a"}]}).encode()
    pointer = {"generation_id": "base", "manifest_sha256": gate.digest(raw)}

    class Client:
        def get_object(self, *, Bucket, Key):
            return {
                "Body": io.BytesIO(
                    json.dumps(pointer).encode()
                    if Key == "metadata/active_generation.json"
                    else raw
                )
            }

    gate.verify_pointer_manifest(Client(), "bucket", "base")
    pointer["manifest_sha256"] = "corrupt"
    with pytest.raises(ValueError, match="authenticate"):
        gate.verify_pointer_manifest(Client(), "bucket", "base")


def test_retired_publishers_are_not_authorized(tmp_path):
    with pytest.raises(ValueError, match="not in the reviewed registry"):
        gate.load_package("opening-availability-v1", tmp_path)


def test_bucket_budget_counts_existing_generations_and_never_prunes():
    class Client:
        def get_paginator(self, operation):
            assert operation == "list_objects_v2"
            return self

        def paginate(self, **kwargs):
            yield {"Contents": [{"Size": 60}]}
            yield {"Contents": [{"Size": 40}]}

    policy = dict(max_snapshot_bytes=50, max_snapshot_objects=3, max_bucket_bytes=10_000_149)
    with pytest.raises(ValueError, match="storage ceiling"):
        gate.bucket_budget(Client(), "bucket", policy, dict(total_bytes=50, file_count=3))
    policy["max_bucket_bytes"] += 1
    assert (
        gate.bucket_budget(Client(), "bucket", policy, dict(total_bytes=50, file_count=3))[
            "current_bytes"
        ]
        == 100
    )
    with pytest.raises(ValueError, match="size/object"):
        gate.bucket_budget(Client(), "bucket", policy, dict(total_bytes=51, file_count=3))


def test_source_archive_validation_rejects_substitution_and_traversal(tmp_path, monkeypatch):
    import zipfile

    inventory = dict(
        run_id=10,
        artifact_id=20,
        request_sha="request",
        reviewed_sha="reviewed",
        base_generation="base",
        files=[{"path": "raw/evidence.csv"}],
    )
    summary = dict(
        candidate_sha="request",
        generation="base",
        selected=2,
        executed=2,
        passed=2,
        skipped=0,
        failed=0,
        errors=0,
        xfailed=0,
    )

    def archive(extra=None, values=None):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as z:
            z.writestr("summary.json", json.dumps(summary if values is None else values))
            z.writestr("acquired_data/raw/evidence.csv", "a,b\n1,2\n")
            if extra:
                z.writestr(extra, "bad")
        return stream.getvalue()

    payload = archive()

    def api(path, **kwargs):
        if path.endswith("/zip"):
            return payload
        if path == "/actions/runs/10":
            return dict(
                head_sha="request",
                conclusion="success",
                path=".github/workflows/r2-real-data-validation.yml",
            )
        if path == "/actions/artifacts/20":
            return dict(expired=False, workflow_run=dict(id=10, head_sha="request"))
        if path == "/commits/request":
            return {"parents": [{"sha": "reviewed"}]}
        pytest.fail(path)

    monkeypatch.setattr(gate, "api", api)
    inventory["artifact_zip_sha256"] = gate.digest(payload)
    gate.acquire_overlay(inventory, tmp_path / "good")
    assert (tmp_path / "good/raw/evidence.csv").read_text() == "a,b\n1,2\n"
    payload = archive("../escape")
    inventory["artifact_zip_sha256"] = gate.digest(payload)
    with pytest.raises(ValueError, match="Unsafe"):
        gate.acquire_overlay(inventory, tmp_path / "bad")
    assert not (tmp_path / "escape").exists()
    payload = archive("acquired_data/unreviewed.csv")
    inventory["artifact_zip_sha256"] = gate.digest(payload)
    with pytest.raises(ValueError, match="inventory differs"):
        gate.acquire_overlay(inventory, tmp_path / "bad")
    payload = archive(values=summary | {"executed": 0, "passed": 0, "skipped": 2})
    inventory["artifact_zip_sha256"] = gate.digest(payload)
    with pytest.raises(ValueError, match="did not execute"):
        gate.acquire_overlay(inventory, tmp_path / "bad")
    inventory["artifact_zip_sha256"] = "unreviewed"
    with pytest.raises(ValueError, match="checksum"):
        gate.acquire_overlay(inventory, tmp_path / "bad")
