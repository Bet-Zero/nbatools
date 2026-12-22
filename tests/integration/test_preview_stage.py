import pytest

from tools import preview_stage as stage


def test_main_gate_rechecks_exact_approval_and_ci(monkeypatch):
    sha, worker = "1" * 40, "2" * 40
    policy = stage.policy
    ref = "Bet-Zero/nbatools/.github/workflows/preview-stage.yml@refs/heads/main"
    for key, value in dict(
        GITHUB_SHA=sha,
        GITHUB_RUN_ID="123",
        GITHUB_WORKFLOW_REF=ref,
        GITHUB_WORKFLOW_SHA=sha,
        APPROVED_WORKER=worker,
        APPROVED_DECISION="a" * 64,
    ).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(stage.store, "code_revision", lambda: worker)
    checked = []
    monkeypatch.setattr(policy, "check_main_revision", checked.append)
    monkeypatch.setattr(policy, "environment_audit", lambda: "checked")
    monkeypatch.setattr(
        policy, "check_approval", lambda env, approvals: checked.append((env, approvals))
    )
    run = dict(
        id=1,
        path=".github/workflows/ci.yml",
        head_sha=worker,
        event="workflow_dispatch",
        conclusion="success",
    )
    monkeypatch.setattr(
        policy,
        "api",
        lambda path: path if path.endswith("/approvals") else {"workflow_runs": [run]},
    )
    assert stage.authorize() == "a" * 64
    assert checked == [sha, ("checked", "/actions/runs/123/approvals")]
    run["conclusion"] = "failure"
    with pytest.raises(ValueError, match="Foundation"):
        stage.authorize()
    monkeypatch.setenv("GITHUB_WORKFLOW_REF", ref.replace("main", "some-branch"))
    with pytest.raises(ValueError, match="main workflow"):
        stage.authorize()


@pytest.mark.parametrize("size,count", [(True, 1), (-1, 1), (1, False), (1, 251), (60_000_001, 1)])
def test_reject_decision_over_policy(size, count):
    with pytest.raises(ValueError, match="allowance"):
        stage.decision("0" * 64, "1" * 64, size, count)


def test_final_signed_request_restrictions(monkeypatch):
    for name, value in dict(
        R2_ACCOUNT_ID="0" * 32, TEST_ACCESS_KEY_ID="fixture", TEST_SECRET_ACCESS_KEY="fixture"
    ).items():
        monkeypatch.setenv(name, value)

    class Offline(Exception):
        pass

    def stop(**kwargs):
        raise Offline()

    for bucket in (stage.PUBLIC, stage.worker_recovery.BUCKET):
        client = stage._client("TEST_", bucket)
        client.meta.events.register_last("before-send.s3", stop)
        with pytest.raises(ValueError):
            client.put_object(
                Bucket=bucket, Key="metadata/active_generation.json", Body=b"x", IfNoneMatch="*"
            )
        with pytest.raises(ValueError):
            client.put_object(Bucket=bucket, Key="generations/test/item", Body=b"x")
        if bucket == stage.PUBLIC:
            with pytest.raises(Offline):
                client.put_object(
                    Bucket=bucket, Key="generations/test/item", Body=b"x", IfNoneMatch="*"
                )
            with pytest.raises(Offline):
                client.list_objects_v2(Bucket=bucket)
        else:
            with pytest.raises(ValueError):
                client.put_object(
                    Bucket=bucket, Key="objects/" + "0" * 64, Body=b"x", IfNoneMatch="*"
                )
            with pytest.raises(Offline):
                client.get_object(Bucket=bucket, Key="objects/" + "0" * 64)


def test_no_executable_staging_workflow_or_user_selected_checkout():
    root = stage.policy.ROOT
    assert not (root / ".github/workflows" / stage.WORKFLOW).exists()
    template = (root / "tools" / (stage.WORKFLOW + ".disabled")).read_text()
    assert "APPROVED_WORKER: 8a4b20322bbe978b4d11eb7e07912d45a6a73757" in template
    assert "--extra dev --extra api" in template
    assert "private and application access must be separate" in template.lower()
    assert "published_data.materialize(" in template
    assert "ref: ${{ env.APPROVED_WORKER }}" in template
    assert "environment: r2-publication" in template
    assert "group: r2-data-publication" in template
    assert "github.ref == 'refs/heads/main'" in template
    assert "persist-credentials: false" in template
    assert "pull_request:" not in template and "upload-artifact" not in template
    assert "WRITER" not in template and "contents: write" not in template
