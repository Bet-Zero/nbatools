"""Read-only publication safeguards, recovery and candidate verification.

Writers are disabled until approved end-to-end answer checks exist again.
The operational checks here do not constitute release authorization.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath

import requests

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / ".github/data-publication-packages.json"
REPOSITORY = "Bet-Zero/nbatools"
ENVIRONMENT = "r2-publication"
OWNER_ID = 205859440
MAX_ARCHIVE = 32 * 1024 * 1024
BACKUP_MAX_FILES = 3000
BACKUP_MAX_BYTES = 1_000_000_000
BACKUP_MAX_ARCHIVE = 200_000_000
BACKUP_MAX_MANIFEST_BYTES = 5_000_000


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def api(path, *, binary=False, accept="application/vnd.github+json"):
    """Only fixed same-repository GET endpoints; requests strips redirected auth."""
    if not path.startswith("/") or ".." in path or ":" in path:
        raise ValueError("Invalid GitHub API path")
    headers = {"Accept": accept, "X-GitHub-Api-Version": "2022-11-28"}
    if os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    response = requests.get(
        f"https://api.github.com/repos/{REPOSITORY}{path}",
        headers=headers,
        timeout=60,
        stream=binary,
    )
    # Do not log response bodies, redirects or tokens on failure.
    if response.status_code != 200:
        raise ValueError(f"GitHub metadata/download unavailable: HTTP {response.status_code}")
    if binary:
        payload = bytearray()
        try:
            for chunk in response.iter_content(chunk_size=65536):
                payload.extend(chunk)
                if len(payload) > MAX_ARCHIVE:
                    raise ValueError("Source artifact exceeds the bounded archive size")
        finally:
            response.close()
        return bytes(payload)
    return response.json()


def load_package(name, publisher):
    policy = json.loads(REGISTRY.read_text())
    if policy["repository"] != REPOSITORY or policy["environment"] != ENVIRONMENT:
        raise ValueError("Publication registry repository/environment mismatch")
    if name not in policy["packages"]:
        raise ValueError("Package is not in the reviewed registry")
    package = policy["packages"][name]
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", name):
        raise ValueError("Invalid package identifier")
    if not re.fullmatch(r"[0-9a-f]{40}", package["publisher_sha"]):
        raise ValueError("Publisher must be an immutable commit")
    if "reuse_unchanged" in package and (
        package["reuse_unchanged"] is not True
        or "upload_candidate" not in package.get("operations", [])
        or "publish" in package.get("operations", [])
    ):
        raise ValueError("Object reuse requires a reviewed upload-only candidate")
    for key in ("script", "inventory"):
        path = PurePosixPath(package[key])
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("Unsafe package path")
        actual = publisher / package[key]
        if actual.is_symlink() or digest(actual.read_bytes()) != package[key + "_sha256"]:
            raise ValueError(f"Reviewed {key} differs")
    head = subprocess.check_output(
        ["git", "-C", str(publisher), "rev-parse", "HEAD"], text=True
    ).strip()
    if head != package["publisher_sha"]:
        raise ValueError("Publisher checkout differs from reviewed commit")
    inventory = json.loads((publisher / package["inventory"]).read_text())
    for item in inventory["code_files"]:
        path = PurePosixPath(item["path"])
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("Unsafe reviewed code path")
        actual = publisher / path
        if actual.is_symlink() or digest(actual.read_bytes()) != item["sha256"]:
            raise ValueError("Publisher code differs from reviewed inventory")
    return policy, package, inventory


def check_main_revision(sha):
    if (
        os.environ.get("GITHUB_REPOSITORY") != REPOSITORY
        or os.environ.get("GITHUB_REF") != "refs/heads/main"
        or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
        or os.environ.get("GITHUB_RUN_ATTEMPT") != "1"
    ):
        raise ValueError("Publication requires a fresh manual main-branch run")
    if api("/git/ref/heads/main")["object"]["sha"] != sha:
        raise ValueError("Main changed; start a new reviewed workflow run")
    prs = api(f"/commits/{sha}/pulls")
    if not any(
        p.get("merged_at")
        and p.get("merge_commit_sha") == sha
        and p.get("base", {}).get("ref") == "main"
        for p in prs
    ):
        raise ValueError("Workflow revision is not a merged main pull request")
    runs = api(f"/actions/runs?head_sha={sha}&event=push&per_page=100")["workflow_runs"]
    ci = [r for r in runs if r.get("path") == ".github/workflows/ci.yml"]
    if not ci or max(ci, key=lambda r: r["id"]).get("conclusion") != "success":
        raise ValueError("Reviewed main revision has no successful post-merge CI")


def check_environment(document, branches):
    if document.get("name") != ENVIRONMENT or document.get("can_admins_bypass") is not False:
        raise ValueError("Publishing environment must disable administrator bypass")
    policy = document.get("deployment_branch_policy") or {}
    if policy != {"protected_branches": False, "custom_branch_policies": True}:
        raise ValueError("Publishing environment must use explicit branch restrictions")
    rules = branches.get("branch_policies", [])
    if len(rules) != 1 or rules[0].get("name") != "main" or rules[0].get("type") != "branch":
        raise ValueError("Only the main branch may access publisher credentials")
    reviewers = [
        r for r in document.get("protection_rules", []) if r.get("type") == "required_reviewers"
    ]
    if len(reviewers) != 1:
        raise ValueError("Publishing requires an owner approval rule")
    entries = reviewers[0].get("reviewers", [])
    if (
        len(entries) != 1
        or entries[0].get("type") != "User"
        or entries[0].get("reviewer", {}).get("id") != OWNER_ID
    ):
        raise ValueError("Only the repository owner may approve publication")


def environment_audit():
    """Report only nonsecret environment policy; missing access is never approval."""
    result = {"publication_ready": False, "environment": ENVIRONMENT}
    try:
        result["environments"] = [
            {
                k: e.get(k)
                for k in (
                    "name",
                    "id",
                    "can_admins_bypass",
                    "deployment_branch_policy",
                    "protection_rules",
                )
            }
            for e in api("/environments?per_page=100").get("environments", [])
        ]
        document = api(f"/environments/{ENVIRONMENT}")
        branches = api(f"/environments/{ENVIRONMENT}/deployment-branch-policies?per_page=100")
        result.update(configuration=document, branches=branches)
        check_environment(document, branches)
        result["publication_ready"] = True
    except (ValueError, requests.RequestException) as exc:
        result["blocker"] = (
            str(exc) if isinstance(exc, ValueError) else "GitHub policy request failed"
        )
    return result


def check_approval(audit, approvals):
    if not audit.get("publication_ready"):
        raise ValueError("Publishing environment protections are unverified")
    check_environment(audit["configuration"], audit["branches"])
    environment_id = audit["configuration"]["id"]
    if not any(
        a.get("state") == "approved"
        and a.get("user", {}).get("id") == OWNER_ID
        and environment_id in [e.get("id") for e in a.get("environments", [])]
        for a in approvals
    ):
        raise ValueError("This run lacks explicit owner approval for the publishing environment")


def acquire_overlay(inventory, destination):
    run = api(f"/actions/runs/{inventory['run_id']}")
    artifact = api(f"/actions/artifacts/{inventory['artifact_id']}")
    if (
        run.get("head_sha") != inventory["request_sha"]
        or run.get("conclusion") != "success"
        or run.get("path") != ".github/workflows/r2-real-data-validation.yml"
        or artifact.get("expired")
        or artifact.get("workflow_run", {}).get("id") != inventory["run_id"]
        or artifact.get("workflow_run", {}).get("head_sha") != inventory["request_sha"]
    ):
        raise ValueError("Artifact is not the reviewed successful source run")
    parents = api(f"/commits/{inventory['request_sha']}").get("parents", [])
    if len(parents) != 1 or parents[0].get("sha") != inventory["reviewed_sha"]:
        raise ValueError("Source request does not bind the reviewed producer")
    payload = api(f"/actions/artifacts/{inventory['artifact_id']}/zip", binary=True)
    if digest(payload) != inventory["artifact_zip_sha256"]:
        raise ValueError("Artifact archive checksum differs from reviewed package")
    expected = {"acquired_data/" + f["path"] for f in inventory["files"]}
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = archive.namelist()
        if (
            len(names) != len(set(names))
            or sum(i.file_size for i in archive.infolist()) > MAX_ARCHIVE
        ):
            raise ValueError("Duplicate or oversized archive")
        for entry in archive.infolist():
            path = PurePosixPath(entry.filename)
            if (
                path.is_absolute()
                or "\\" in entry.filename
                or path.as_posix() != entry.filename.removesuffix("/")
                or ".." in path.parts
                or (entry.external_attr >> 16) & 0o170000 == 0o120000
            ):
                raise ValueError("Unsafe artifact member")
        actual = {n for n in names if n.startswith("acquired_data/") and not n.endswith("/")}
        if actual != expected:
            raise ValueError("Artifact overlay inventory differs")
        summary = json.loads(archive.read("summary.json"))
        counts = [summary.get(k) for k in ("selected", "executed", "passed")]
        if (
            summary.get("candidate_sha") != inventory["request_sha"]
            or summary.get("generation") != inventory["base_generation"]
            or any(type(count) is not int for count in counts)
            or counts[0] < 1
            or counts != [counts[0]] * 3
            or any(summary.get(k) != 0 for k in ("skipped", "failed", "errors", "xfailed"))
        ):
            raise ValueError("Source numerical gate did not execute and pass")
        for name in sorted(expected):
            target = destination / name.removeprefix("acquired_data/")
            if target.is_symlink() or not target.resolve().is_relative_to(destination.resolve()):
                raise ValueError("Unsafe artifact target")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(name))
    return summary


def publisher_modules(publisher):
    sys.path.insert(0, str(publisher / "src"))
    from nbatools.pipeline import generation_publication as publication

    if not Path(publication.__file__).resolve().is_relative_to(publisher.resolve()):
        raise ValueError("Publisher imported from the wrong checkout")
    return publication


def same_pointer(observed, expected):
    """Compare complete JSON pointers without treating bool or float as int."""
    return json.dumps(observed, sort_keys=True) == json.dumps(expected, sort_keys=True)


def verify_pointer_manifest(client, bucket, generation):
    pointer = json.loads(
        client.get_object(Bucket=bucket, Key="metadata/active_generation.json")["Body"].read()
    )
    if pointer.get("generation_id") != generation:
        raise ValueError("Active R2 generation differs from the approved base/target")
    raw = client.get_object(
        Bucket=bucket, Key=f"generations/{generation}/metadata/generation_manifest.json"
    )["Body"].read()
    if pointer.get("manifest_sha256") != digest(raw):
        raise ValueError("Active pointer does not authenticate the generation manifest")
    manifest = json.loads(raw)
    if manifest.get("generation_id") != generation or not manifest.get("files"):
        raise ValueError("Invalid active generation manifest")
    return pointer, manifest, digest(raw)


def bucket_budget(client, bucket, policy, local, *, candidate_write_bytes=None):
    if (
        local["total_bytes"] > policy["max_snapshot_bytes"]
        or local["file_count"] > policy["max_snapshot_objects"]
    ):
        raise ValueError("Complete generation exceeds the reviewed size/object limit")
    used = 0
    pages = 0
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket):
        pages += 1
        if pages > 100:
            raise ValueError("Bucket inventory exceeds the bounded operation budget")
        used += sum(item["Size"] for item in page.get("Contents", []))
    increment = local["total_bytes"] if candidate_write_bytes is None else candidate_write_bytes
    projected = used + increment + 10_000_000
    if projected > policy["max_bucket_bytes"]:
        raise ValueError(
            "Immutable generation would exceed the storage ceiling; no pruning authorized"
        )
    return {
        "current_bytes": used,
        "conservative_projected_bytes": projected,
        "limit_bytes": policy["max_bucket_bytes"],
        "inventory_list_requests": pages,
    }


def prepare_reuse(publication, staging, generation, local, base):
    manifest = staging / "validation/generations" / generation / "metadata/generation_manifest.json"
    raw = manifest.read_bytes()
    if digest(raw) != local["manifest_sha256"]:
        raise ValueError("Standalone candidate differs from its local validation")
    document = json.loads(raw)
    if document.get("generation_id") != generation:
        raise ValueError("Standalone candidate generation differs")
    reused_manifest, reuse = publication.plan_object_reuse(document, base)
    if (reuse["logical_files"], reuse["logical_data_bytes"]) != (
        local["file_count"],
        local["total_bytes"],
    ):
        raise ValueError("Object-reuse proposal differs from locally validated inventory")
    (staging / "reuse-manifest.json").write_bytes(reused_manifest)
    return reuse


def _activation_readiness_shape(body):
    """Validate the native readiness envelope without importing the pinned publisher."""
    fields = {
        "ready": bool,
        "status": str,
        "checked_at": str,
        "season": str,
        "season_state": str,
        "max_active_lag_hours": int,
        "active_generation": str,
        "immutable_generation": bool,
        "release_exception_owner": str,
        "slices": list,
        "blockers": list,
        "exception": dict,
    }
    if not all(type(body.get(key)) is kind for key, kind in fields.items()):
        return False
    if not body["slices"] or not all(_readiness_slice_shape(row) for row in body["slices"]):
        return False
    exception = body["exception"]
    if (
        exception.keys() != {"applied", "owner", "reason", "created_at", "expires_at", "error"}
        or exception["applied"] is not False
        or not isinstance(exception["owner"], str)
        or any(
            exception[key] is not None for key in ("reason", "created_at", "expires_at", "error")
        )
    ):
        return False
    return all(
        isinstance(row, dict)
        and row.keys() == {"code", "detail"}
        and isinstance(row["code"], str)
        and isinstance(row["detail"], str)
        and bool(row["detail"].strip())
        for row in body["blockers"]
    )


def _readiness_slice_shape(row):
    if not isinstance(row, dict):
        return False
    required = {
        "season": str,
        "season_type": str,
        "trusted": bool,
        "validation_state": str,
        "generation_id": (str, type(None)),
        "current_through": (str, type(None)),
        "expected_current_through": (str, type(None)),
        "schedule_complete": bool,
        "postseason_complete": bool,
        "errors": list,
        "missing_due_game_ids": (list, type(None)),
    }
    if not all(key in row and isinstance(row[key], kind) for key, kind in required.items()):
        return False
    return all(
        isinstance(value, str) for value in row["errors"] + (row["missing_due_game_ids"] or [])
    )


def readiness_for_generation(response, generation, *, activation=False):
    """Recognize the existing historical limitation without claiming readiness."""
    if response.status_code != 200 and not (activation and response.status_code == 503):
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    if not isinstance(body, dict) or body.get("active_generation") != generation:
        return None
    if not activation:
        return body if body.get("ready") is True else None
    if not _activation_readiness_shape(body) or body["immutable_generation"] is not True:
        return None
    if response.status_code == 200:
        return (
            body if body["ready"] and body["status"] == "ready" and not body["blockers"] else None
        )
    if (
        not body["ready"]
        and body["status"] == "not_ready"
        and [row["code"] for row in body["blockers"]] == ["new_season_not_loaded"]
    ):
        return body
    return None


def check_activation_health(base_url):
    response = requests.get(base_url + "/health", timeout=20)
    if response.status_code != 200:
        raise ValueError("Deployed health probe did not return HTTP 200")
    body = response.json()
    if not isinstance(body, dict) or body.get("status") != "ok":
        raise ValueError("Deployed health response does not match its contract")
    return {"http_status": response.status_code, "status": "ok"}


def verify_published_snapshot(
    package, inventory, publication, work, receipt, *, activation=False, expected_pointer=None
):
    """Read-only core shared by same-run verification and authenticated recovery."""
    client, bucket = publication._resolve_r2_target(
        client=None, bucket_name=None, env=None, env_file=None
    )
    try:
        pointer, manifest, manifest_hash = verify_pointer_manifest(
            client, bucket, package["generation_id"]
        )
        if (
            pointer.get("previous_generation_id") != inventory["base_generation"]
            or manifest_hash != receipt["prepared_manifest_sha256"]
            or (expected_pointer is not None and not same_pointer(pointer, expected_pointer))
        ):
            raise ValueError("Published pointer/manifest differs from approved preparation")
        if activation:
            previous = client.get_object(
                Bucket=bucket,
                Key=f"generations/{inventory['base_generation']}/metadata/generation_manifest.json",
            )["Body"].read()
            if digest(previous) != inventory["base_manifest_sha256"]:
                raise ValueError("Previous generation manifest was not preserved")
            receipt["previous_manifest_preserved"] = True
        publication._validate_r2_manifest_inventory(
            client, bucket, package["generation_id"], manifest
        )
        if len(manifest["files"]) != receipt["file_count"]:
            raise ValueError("Published generation object count differs")
        checked = manifest["files"]
        if manifest.get("schema_version") == 2:
            publication.verify_r2_generation_bodies(
                client, bucket, package["generation_id"], manifest
            )
        else:
            # Historical frozen publishers may predate the shared location resolver.
            for item in checked:
                key = f"generations/{package['generation_id']}/{item['path']}"
                payload = client.get_object(Bucket=bucket, Key=key)["Body"].read()
                if len(payload) != item["size_bytes"] or digest(payload) != item["sha256"]:
                    raise ValueError("Published object byte verification failed")
        after, _, _ = verify_pointer_manifest(client, bucket, package["generation_id"])
        if not same_pointer(after, pointer):
            raise ValueError("Active pointer moved during verification")
        receipt.update(verified_objects=checked, verified_pointer=pointer)
        base_url = "https://nbatools.vercel.app"
        readiness = None
        for attempt in range(10):
            response = requests.get(base_url + "/readiness", timeout=20)
            readiness = readiness_for_generation(
                response, package["generation_id"], activation=activation
            )
            if readiness is not None:
                break
            if attempt < 9:
                time.sleep(15)
        if readiness is None:
            raise ValueError("Deployed readiness did not adopt the verified generation")
        receipt["deployed_readiness"] = readiness
        receipt["deployed_readiness_http_status"] = response.status_code
        receipt["deployed_health"] = check_activation_health(base_url)
        receipt["operational_acceptance_complete"] = False
        receipt["publication_state"] = "objects_verified_release_blocked"
    except Exception:
        if activation:
            receipt["operational_acceptance_complete"] = False
        receipt["publication_state"] = (
            "candidate_activation_verification_failed"
            if activation
            else "published_verification_failed"
        )
        raise
    finally:
        write_json(work / "receipt.json", receipt)
    return receipt


if __name__ == "__main__":
    raise SystemExit("Publication disabled until end-to-end answer verification is restored.")
