"""The preview installer can neither schedule nor activate a release."""

import ast
import subprocess
from contextlib import closing
from io import BytesIO
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "tools/preview-stage.yml.disabled"


def test_protected_preview_operates_only_from_reviewed_main():
    assert not (ROOT / ".github/workflows/preview-stage.yml").exists()
    workflow = yaml.load(PATH.read_text(), Loader=yaml.BaseLoader)
    assert set(workflow["on"]) == {"workflow_dispatch"}
    assert set(workflow["on"]["workflow_dispatch"]["inputs"]) == {"decision"}
    assert workflow["permissions"] == {"contents": "read", "actions": "read"}
    assert workflow["concurrency"] == {
        "group": "r2-data-publication",
        "cancel-in-progress": "false",
    }
    assert set(workflow["jobs"]) == {"stage"}
    job = workflow["jobs"]["stage"]
    assert job["environment"] == "r2-publication"
    assert job["runs-on"] == "ubuntu-latest"
    assert job["if"] == (
        "github.repository == 'Bet-Zero/nbatools' && github.ref == 'refs/heads/main' "
        "&& github.event_name == 'workflow_dispatch' && github.run_attempt == 1"
    )
    assert job["env"]["APPROVED_WORKER"] == "8a4b20322bbe978b4d11eb7e07912d45a6a73757"
    assert job["env"]["APPROVED_DECISION"] == "${{ inputs.decision }}"
    steps = job["steps"]
    assert [s["uses"] for s in steps if "uses" in s] == [
        "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
        "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0",
    ]
    assert steps[1]["with"]["ref"] == "${{ env.APPROVED_WORKER }}"
    assert steps[1]["with"]["persist-credentials"] == "false"
    assert all("secrets." not in str(s) for s in steps[:-2])
    assert (
        'uv sync --locked --python "$(command -v python)" --extra dev --extra api'
        in steps[3]["run"]
    )
    assert "from fastapi.testclient import TestClient" in steps[3]["run"]
    assert "authorize()" in steps[-3]["run"]
    reader, writer = steps[-2:]
    for folder, revision in (
        ("seed", "2c444181d4233924d2883ca7e2bc9f351593a636"),
        ("historical", "e25123b7bab0555035c1069f22041b566fbdc1b6"),
    ):
        assert f'git worktree add --detach "$RUNNER_TEMP/{folder}" {revision}' in steps[3]["run"]
        assert f"('{folder}', root/'{folder}'," in reader["run"]
    assert set(reader["env"]) == {
        "R2_ACCOUNT_ID",
        "BACKUP_ACCESS_KEY_ID",
        "BACKUP_SECRET_ACCESS_KEY",
    }
    assert set(writer["env"]) == {
        "R2_ACCOUNT_ID",
        "STAGE_ACCESS_KEY_ID",
        "STAGE_SECRET_ACCESS_KEY",
        "GH_TOKEN",
    }
    for suffix in ("ACCESS_KEY_ID", "SECRET_ACCESS_KEY"):
        assert (
            reader["env"]["BACKUP_" + suffix]
            == "${{ secrets.WORKER_RECOVERY_READ_" + suffix + " }}"
        )
        assert writer["env"]["STAGE_" + suffix] == "${{ secrets.R2_PUBLICATION_" + suffix + " }}"
    for step in steps:
        script = step.get("run", "")
        assert "${{" not in script
        if script:
            subprocess.run(["bash", "-n"], input=script, text=True, check=True)
        if "<<'PY'" in script:
            compile(script.split("<<'PY'\n")[1].rsplit("\nPY", 1)[0], str(PATH), "exec")
    assert "ops.recover(" in reader["run"]
    assert "ops.stage(" not in reader["run"]
    assert writer["run"].index("ops.authorize()") < writer["run"].index("ops.stage(")
    assert "published_data.materialize(" in writer["run"]
    assert all(
        term not in PATH.read_text()
        for term in (
            "activate_",
            "delete_object",
            "put_object",
            "upload-artifact",
            "continue-on-error",
        )
    )


def resume_checks():
    script = PATH.read_text().split("<<'PY'\n")[-1].split("\n          PY")[0]

    tree = ast.parse(dedent(script))
    nodes = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.ClassDef))
        and node.name in {"PairedReads", "meter"}
    ]
    env = dict(
        BytesIO=BytesIO,
        closing=closing,
        counts=dict(GET=0, LIST=0, HEAD=0, PUT=0),
        reading=False,
        outgoing=0,
    )
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<resume>", "exec"), env)
    return env


def test_resume_checks_one_real_response_per_pair_and_never_reuses_across_passes():
    requests = []

    def fetch(**kw):
        requests.append(kw)
        return dict(Body=BytesIO(bytes([len(requests)])), ContentLength=1, Metadata={"marker": "x"})

    client = resume_checks()["PairedReads"](SimpleNamespace(get_object=fetch))
    obj = dict(Bucket="test", Key="generations/one/item")
    for i in (1, 2):
        assert client.head_object(**obj)["Metadata"]["marker"] == "x"
        with pytest.raises(ValueError):
            client.get_object(Bucket="test", Key="metadata/active_generation.json")
        with pytest.raises(ValueError):
            client.boundary()
        with closing(client.get_object(**obj)["Body"]) as body:
            assert body.read() == bytes([i])
        client.boundary()
    assert requests == [obj, obj]
    assert client.get_object(**obj)["Body"].read() == bytes([3])
    with pytest.raises(ValueError):
        client.head_object(Bucket="test", Key="metadata/active_generation.json")


@pytest.mark.parametrize("size", [2, 500_000_001])
def test_resume_rejects_truncation_and_excess_before_trusting_metadata(size):
    body = BytesIO(b"x")
    remote = SimpleNamespace(get_object=lambda **kw: dict(Body=body, ContentLength=size))
    with pytest.raises(ValueError):
        resume_checks()["PairedReads"](remote).head_object(Bucket="test", Key="generations/x/a")
    assert body.closed


def test_resume_enforces_remaining_allowance_at_transport():
    def request(method, length=1, query=""):
        return SimpleNamespace(method=method, url=query, headers={"Content-Length": str(length)})

    for name, limit, probe in [
        ("GET", 4300, request("HEAD")),
        ("LIST", 50, request("GET", query="?list-type=2")),
        ("PUT", 25, request("PUT")),
    ]:
        env = resume_checks()
        env["counts"][name] = limit - 1
        env["meter"](probe)
        with pytest.raises(ValueError):
            env["meter"](probe)
    env = resume_checks()
    env["meter"](request("PUT", 5_040_750))
    with pytest.raises(ValueError):
        env["meter"](request("PUT"))
    env = resume_checks()
    env["reading"] = True
    with pytest.raises(ValueError):
        env["meter"](request("PUT"))
