"""First release only. No activation, arbitrary package scripts or upload of private inputs."""

import json
import os
import re
import shutil
import tempfile
import zipfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

from nbatools.data.data_source import R2Config, create_r2_client
from nbatools.pipeline import generation_publication as objects
from tools import daily_handoff, worker_recovery
from tools import daily_store as store
from tools import preview_storage as preview
from tools import r2_publication as policy

PUBLIC = "nbatools-data"
WORKFLOW = "preview-stage.yml"
MAX_BYTES = 60_000_000
MAX_CREATES = 250


def decision(qualification, worker, max_bytes, max_creates):
    """Hash this before approval. The aggregate digest alone cannot grant access."""
    if not (
        type(max_bytes) is int
        and 0 < max_bytes <= MAX_BYTES
        and type(max_creates) is int
        and 0 < max_creates <= MAX_CREATES
    ):
        raise ValueError("Unexpected staging allowance")
    return store.encode(
        dict(
            qualification=worker_recovery._pin(qualification),
            worker=worker_recovery._pin(worker),
            max_bytes=max_bytes,
            max_creates=max_creates,
        )
    )


def preserve(recovery, archive, prepared, *, approved, **pins):
    """Call only after separate private backup approval with a backup-only client."""
    body = decision(**pins)
    if store.sha(body) != approved:
        raise ValueError("Backup decision differs")
    _, _, _, fresh = preview._checked_preview(prepared, pins["qualification"])
    if (
        archive.is_symlink()
        or archive.stat().st_size > worker_recovery.MAX_CHECKPOINT
        or store.digest(archive) != pins["worker"]
    ):
        raise ValueError("Wrong worker archive")
    with zipfile.ZipFile(archive) as package:
        daily_handoff._check_zip(package)
        worker = json.loads(package.read("worker.json"))
    proof = store.read(prepared / "qualification.json")
    if (
        worker["code"] != proof["worker_code"]
        or worker["pointer"]["receipt_sha256"] != proof["daily_receipt_sha256"]
        or worker["pointer"]["generation_id"] != proof["candidate"]["candidate_generation"]
    ):
        raise ValueError("Private checkpoint and qualification differ")
    recovery.save_checkpoint(archive, pins["worker"])
    recovery.preserve((prepared / "qualification.json").read_bytes(), pins["qualification"])
    fresh()
    recovery.preserve(body, approved)


def recover(recovery, approved, work):
    """Recover all private evidence first. Reproduce the original qualification exactly."""
    body = recovery.fetch(approved)
    pins = json.loads(body)
    if decision(**pins) != body:
        raise ValueError("Unrecognized staging decision")
    review = recovery.fetch(pins["qualification"])
    root = work / "worker"
    recovery.resume(pins["worker"], root)
    with store.exclusive(root) as code:
        target, _, proof = preview._first_release(root, code, datetime.now(UTC))
        if store.encode(proof) != review:
            raise ValueError("Independent qualification and restored evidence differ")
        # Keep the worker's seed qualification intact.
        prepared = work / "preview"
        tree = store.TREES / target["generation_id"]
        shutil.copytree(root / tree, prepared / tree, copy_function=os.link)
        store._write_once(prepared / "qualification.json", review)
        preview.verify_deployment_pins(
            prepared, pins["qualification"], target["generation_id"], target["manifest_sha256"]
        )
    return prepared, pins


def stage(client, prepared, pins):
    """All writes are conditional creates. Exhaust the iterator for full readback."""
    before = objects._read_r2_pointer(client, PUBLIC)
    count = size = 0
    for request in preview.reviewed_creates(
        client,
        PUBLIC,
        prepared,
        qualification=pins["qualification"],
        max_bytes=pins["max_bytes"],
        max_creates=pins["max_creates"],
    ):
        count += 1
        size += request["ContentLength"]
        if (
            count > pins["max_creates"]
            or size > pins["max_bytes"]
            or request["Bucket"] != PUBLIC
            or request.get("IfNoneMatch") != "*"
            or not request["Key"].startswith("generations/")
            or set(request["Key"].split("/")) & {"", ".", ".."}
        ):
            raise ValueError("Outside approved immutable stage")
        client.put_object(**request)
    if objects._read_r2_pointer(client, PUBLIC) != before:
        raise ValueError("Held pointer changed")
    return count, size


def authorize():
    """Only the separately reviewed main workflow may select a fixed worker commit."""
    env = os.environ
    sha = env["GITHUB_SHA"]
    run = env["GITHUB_RUN_ID"]
    expected = f"{policy.REPOSITORY}/.github/workflows/{WORKFLOW}@refs/heads/main"
    revision = store.code_revision()
    if (
        env.get("GITHUB_WORKFLOW_REF") != expected
        or env.get("GITHUB_WORKFLOW_SHA") != sha
        or env.get("APPROVED_WORKER") != revision
        or not re.fullmatch("[0-9]+", run)
        or not re.fullmatch("[a-f0-9]{40}", sha)
    ):
        raise ValueError("Expected the reviewed main workflow and fixed worker")
    policy.check_main_revision(sha)
    policy.check_approval(policy.environment_audit(), policy.api(f"/actions/runs/{run}/approvals"))
    runs = policy.api(f"/actions/runs?head_sha={revision}&per_page=100")["workflow_runs"]
    ci = [
        r
        for r in runs
        if r["path"] == ".github/workflows/ci.yml"
        and r["head_sha"] == revision
        and r["event"] == "workflow_dispatch"
    ]
    if not ci or max(ci, key=lambda r: r["id"])["conclusion"] != "success":
        raise ValueError("Missing passing Foundation run for exact candidate")
    return worker_recovery._pin(env["APPROVED_DECISION"])


def _client(prefix, bucket):
    account = os.environ["R2_ACCOUNT_ID"]
    key, secret = (os.environ[prefix + name] for name in ("ACCESS_KEY_ID", "SECRET_ACCESS_KEY"))
    if not (re.fullmatch("[a-f0-9]{32}", account) and key and secret):
        raise ValueError("Protected access unavailable")
    config = R2Config(account, key, secret, bucket)
    client = create_r2_client(config, query_io_timeout=30)
    remaining = {"read": 6500, "list": 100, "write": MAX_CREATES}

    def guard(request, **kwargs):
        url = urlsplit(request.url)
        path = unquote(url.path)
        if (
            not request.url.startswith(f"{config.endpoint_url}/{bucket}")
            or (path != f"/{bucket}" and not path.startswith(f"/{bucket}/"))
            or set(path.split("/")) & {"..", "."}
            or "\\" in path
        ):
            raise ValueError("Unexpected storage target")
        method = request.method
        key = path.removeprefix(f"/{bucket}").lstrip("/")
        op = "read"
        if bucket == worker_recovery.BUCKET:
            if method != "GET" or not re.fullmatch("objects/[0-9a-f]{64}", key):
                raise ValueError("Only read approved recovery objects")
        elif method == "PUT":
            op = "write"
            if (
                not key.startswith("generations/")
                or request.headers.get("If-None-Match") not in ("*", b"*")
                or url.query not in ("", "x-id=PutObject")
            ):
                raise ValueError("Refusing mutable request")
        elif method == "GET" and not key:
            op = "list"
        elif method not in ("GET", "HEAD") or not (
            key.startswith("generations/") or key == objects.ACTIVE_GENERATION_PATH.as_posix()
        ):
            raise ValueError("Unexpected operation")
        remaining[op] -= 1
        if remaining[op] < 0:
            raise ValueError("Exceeded approved operations")

    client.meta.events.register_first("before-send.s3", guard)
    return client


def main():
    approved = authorize()
    if os.environ["BACKUP_ACCESS_KEY_ID"] == os.environ["STAGE_ACCESS_KEY_ID"]:
        raise ValueError("Separate private read and staging keys required")
    with tempfile.TemporaryDirectory() as scratch:
        with closing(_client("BACKUP_", worker_recovery.BUCKET)) as private:
            prepared, pins = recover(worker_recovery.Recovery(private), approved, Path(scratch))
        if approved != authorize():
            raise ValueError("Approval changed")
        with closing(_client("STAGE_", PUBLIC)) as client:
            count, size = stage(client, prepared, pins)
        print(f"Verified {count} new objects and {size} bytes. Held pointer unchanged.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit(
            "Protected stage stopped. Recheck approvals, inputs and storage."
        ) from None
