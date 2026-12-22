"""Audit the separate unattended environment and exercise only fixed authenticated reads."""

import os
import re
import sys
from contextlib import closing
from pathlib import Path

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


def check_read(role):
    # Compare fingerprints between steps without passing a key to another step.
    work = Path(os.environ["RUNNER_TEMP"])
    fingerprint = store.sha(os.environ[role + "_ACCESS_KEY_ID"].encode()).encode()
    if any(x.read_bytes() == fingerprint for x in work.glob("nba-*.identity")):
        raise ValueError("Publisher and private recovery roles must have separate credentials")
    usage = storage.account_usage()
    with closing(storage.connect(role, usage, read_only=True)) as client:
        if role == "DAILY":
            release.original(client)
        else:
            worker_recovery.Recovery(client).fetch(release_bundle.PREVIEW)
    store._write_once(work / f"nba-{role}.identity", fingerprint)
    print("Account headroom and fixed read verified. No writes attempted.")


if __name__ == "__main__":
    (mode,) = sys.argv[1:]
    try:
        if mode == "authorize":
            check_run(ACCESS_WORKFLOW)
            policy.check_main_revision(store.code_revision())
        elif mode in ("BACKUP", "RECOVERY", "DAILY"):
            check_read(mode)
        else:
            raise ValueError
    except Exception:
        print("Access check stopped. Verify this step's GitHub restrictions and account access.")
        sys.exit(1)
