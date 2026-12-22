"""Verify the handoff identities with fixed reads and immutable rollback records."""

import os
import re
import sys
from contextlib import closing
from pathlib import Path

from nbatools.data.r2_errors import client_error_code_and_status, is_not_found
from tools import daily_store as store
from tools import operations_storage as storage
from tools import production_release as release
from tools import r2_publication as policy
from tools import release_bundle, worker_recovery

ENVIRONMENT = "nbatools-daily"
ACCESS_WORKFLOW = ".github/workflows/daily-access.yml"


def check_environment():
    path = f"/environments/{ENVIRONMENT}"
    daily = policy.api(path)
    rules = policy.api(path + "/deployment-branch-policies?per_page=100")
    branches = [(r["name"], r["type"]) for r in rules["branch_policies"]]
    if (
        daily["name"] != ENVIRONMENT
        or daily["id"] != 31694251042
        or daily["deployment_branch_policy"]
        != dict(custom_branch_policies=True, protected_branches=False)
        or {rule["type"] for rule in daily["protection_rules"]} != {"branch_policy"}
        or branches != [("main", "branch")]
        or not policy.environment_audit()["publication_ready"]
    ):
        raise ValueError("Verify daily main-only access and separate owner approval")


def check_run(workflow):
    env = os.environ
    run_id = env["GITHUB_RUN_ID"]
    sha = env["GITHUB_SHA"]
    if (
        not re.fullmatch("[1-9][0-9]*", run_id)
        or not re.fullmatch("[0-9a-f]{40}", sha)
        or env["GITHUB_REPOSITORY"] != policy.REPOSITORY
        or env["GITHUB_REF"] != "refs/heads/main"
        or env["GITHUB_WORKFLOW_REF"] != f"{policy.REPOSITORY}/{workflow}@refs/heads/main"
        or env["GITHUB_WORKFLOW_SHA"] != sha
        or env["GITHUB_RUN_ATTEMPT"] != "1"
        or env["GITHUB_EVENT_NAME"] not in ("schedule", "workflow_dispatch")
    ):
        raise ValueError("Use a first attempt of the reviewed main workflow")
    run = policy.api(f"/actions/runs/{run_id}")
    if (
        run["id"] != int(run_id)
        or run["repository"]["full_name"] != policy.REPOSITORY
        or run["head_branch"] != "main"
        or run["head_sha"] != sha
        or run["path"] != workflow
        or run["run_attempt"] != 1
        or run["event"] != env["GITHUB_EVENT_NAME"]
        or (run["event"] == "workflow_dispatch" and run["actor"]["id"] != policy.OWNER_ID)
    ):
        raise ValueError("Run does not match the GitHub event")
    check_environment()


class RollbackGuard(storage.Guard):
    """Allow two extra operations only here. No generation, head or pointer writes."""

    def __init__(self, config, role, usage):
        super().__init__(config, role, usage, read_only=True)
        digest = store.sha(release.BASE)
        private = self.bucket == storage.PRIVATE
        self.key = worker_recovery._name(digest) if private else f"rollback/{digest}.json"
        self.destination = self.prefix + "/" + self.key
        # The other bucket must deny even a metadata lookup of this known object.
        self.other = (
            (storage.PUBLIC, storage.POINTER)
            if private
            else (storage.PRIVATE, worker_recovery._name(release_bundle.PREVIEW))
        )
        self.denied = "/".join([config.endpoint_url, *self.other])
        self.verified = False

    def __call__(self, request, **kwargs):
        path, _, query = request.url.partition("?")
        if request.method == "HEAD" and path == self.denied and query in ("", "x-id=HeadObject"):
            kind, limit = "other", 3
        elif (
            path == self.destination and request.method == "GET" and query in ("", "x-id=GetObject")
        ):
            kind, limit = "backup", 6
        elif (
            path == self.destination and request.method == "PUT" and query in ("", "x-id=PutObject")
        ):
            headers = request.headers
            size = headers.get("X-Amz-Decoded-Content-Length", headers.get("Content-Length", -1))
            if (
                headers.get("If-None-Match") not in ("*", b"*")
                or headers.get("If-Match")
                or int(size) != len(release.BASE)
                or (self.role == "BACKUP" and not self.verified)
            ):
                raise ValueError("Only conditional preservation of the fixed rollback bytes")
            self.usage.check()
            kind, limit = "conditional", 1
        else:
            # The parent guard remains read-only even for a writer during this test.
            return super().__call__(request, **kwargs)
        self.counts[kind] += 1
        if self.counts[kind] > limit:
            raise ValueError("Rollback evidence request limit exceeded")


def _expect_denial(operation, status, **request):
    try:
        operation(**request)
    except Exception as exc:
        if client_error_code_and_status(exc)[1] == status:
            return
        raise
    raise ValueError("Unexpected access to restricted storage")


def _read_copy(client, target):
    response = client.get_object(**target)
    with closing(response["Body"]) as stream:
        if stream.read(len(release.BASE) + 1) != release.BASE:
            raise ValueError("Rollback record changed")
    client.guard.verified = True


def prove_permissions(client):
    """Preserve one useful rollback copy per bucket. Never try to replace an object."""
    guard = client.guard
    bucket, key = guard.other
    _expect_denial(client.head_object, 403, Bucket=bucket, Key=key)
    print("Other bucket denied access.", flush=True)
    target = dict(Bucket=guard.bucket, Key=guard.key)
    create = dict(**target, Body=release.BASE, ContentLength=len(release.BASE), IfNoneMatch="*")
    try:
        _read_copy(client, target)
    except Exception as exc:
        if guard.role == "BACKUP" or not is_not_found(exc):
            raise
        client.put_object(**create)
    else:
        # A reader must fail authorization. A writer must reach and fail the
        # immutability precondition. The same bytes are used in either case.
        _expect_denial(client.put_object, 403 if guard.role == "BACKUP" else 412, **create)
    _read_copy(client, target)
    print("Rollback copy and expected permissions verified.", flush=True)


def release_capacity(usage):
    """Give the owner conservative bounds without logging individual account readings."""
    usage.check()

    def ceiling(value, unit):
        return ((value + unit - 1) // unit) * unit

    values = (
        int(usage.observed.timestamp()) // 300 * 300,
        ceiling(usage.size, 100_000_000),
        ceiling(usage.class_a, 1_000),
        ceiling(usage.class_b, 10_000),
    )
    snapshot = ",".join(map(str, values))
    storage.Usage.manual(snapshot)
    return snapshot


def check_role(role):
    # Compare fingerprints between steps without passing a key to another step.
    work = Path(os.environ["RUNNER_TEMP"])
    fingerprint = store.sha(os.environ[role + "_ACCESS_KEY_ID"].encode()).encode()
    if any(x.read_bytes() == fingerprint for x in work.glob("nba-*.identity")):
        raise ValueError("Publisher and private recovery roles must have separate credentials")
    usage = storage.account_usage()
    config = storage.role_config(role, usage)
    guard = RollbackGuard(config, role, usage)
    raw = storage.create_r2_client(config, query_io_timeout=30)
    with closing(storage.BoundedClient(raw, guard)) as client:
        if role == "DAILY":
            release.original(client)
        else:
            worker_recovery.Recovery(client).fetch(release_bundle.PREVIEW)
        print("Account headroom and fixed read verified.", flush=True)
        prove_permissions(client)
        if role == "DAILY":
            release.original(client)
            print("Verified R2 release bounds", release_capacity(usage), flush=True)
    store._write_once(work / f"nba-{role}.identity", fingerprint)


if __name__ == "__main__":
    (mode,) = sys.argv[1:]
    try:
        if mode == "authorize":
            check_run(ACCESS_WORKFLOW)
            policy.check_main_revision(store.code_revision())
        elif mode in ("BACKUP", "RECOVERY", "DAILY"):
            check_role(mode)
        else:
            raise ValueError
    except Exception:
        print("Access check stopped. Verify this step's GitHub restrictions and account access.")
        sys.exit(1)
