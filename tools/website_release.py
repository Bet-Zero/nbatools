"""Read-only operator preflight. Run from the registered or proposed updater checkout."""

import argparse
import getpass
import re
import sys
import warnings
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from tools import daily_store, live_service, preview_verification, schedule_release
from tools import release_contract as releases
from tools import release_eligibility as gate
from tools.r2_publication import REPOSITORY
from tools.release_eligibility import EvidenceError, api

RULESET = 30681507
MAIN = "refs/heads/main"
PUBLISHERS = {
    schedule_release.WORKFLOW_PATH,
    ".github/workflows/production-release.yml",
    ".github/workflows/daily-access.yml",
}
EASTERN = ZoneInfo("America/New_York")


def main_tip():
    ref = api("git/ref/heads/main")
    if ref["ref"] != MAIN or ref["object"]["type"] != "commit":
        raise ValueError("Unexpected main reference")
    return releases.revision(ref["object"]["sha"])


def protection():
    policy = api(f"rulesets/{RULESET}")
    active = [
        rule
        for rule in api("rules/branches/main")
        if rule["ruleset_id"] == RULESET
        and rule["ruleset_source"] == REPOSITORY
        and rule["ruleset_source_type"] == "Repository"
    ]
    rules = {rule["type"]: rule.get("parameters") for rule in policy["rules"]}
    checks = rules["required_status_checks"]
    count = rules["pull_request"]["required_approving_review_count"]
    if (
        policy["id"] != RULESET
        or policy["source_type"] != "Repository"
        or policy["source"] != REPOSITORY
        or policy["target"] != "branch"
        or policy["conditions"] != {"ref_name": {"include": [MAIN], "exclude": []}}
        or policy["enforcement"] != "active"
        or policy.get("bypass_actors") != []
        or policy.get("current_user_can_bypass") != "never"
        or len(rules) != len(policy["rules"])
        or len(active) != len(rules)
        or {rule["type"]: rule.get("parameters") for rule in active} != rules
        or not {"deletion", "non_fast_forward"} <= rules.keys()
        or type(count) is not int
        or count != 0
        or checks["strict_required_status_checks_policy"] is not True
        or checks["do_not_enforce_on_create"] is not False
        or checks["required_status_checks"] != [{"context": "checks", "integration_id": 15368}]
    ):
        raise EvidenceError("Main protection missing, changed or not fully visible")


def review(sha, reviewed):
    """Bind the written verdict to one merged main PR and the entire resulting Git tree."""
    releases.revision(reviewed)
    pulls = api(f"commits/{releases.revision(sha)}/pulls?per_page=20")
    merged = [
        pr
        for pr in pulls
        if pr["merged_at"]
        and pr["merge_commit_sha"] == sha
        and pr["base"]["ref"] == "main"
        and gate.repository(pr["base"]["repo"])
    ]
    if len(pulls) >= 20 or len(merged) != 1 or merged[0]["head"]["sha"] != reviewed:
        raise EvidenceError("Expected the exact reviewed head of one merged main PR")

    def tree(rev):
        return releases.git("rev-parse", "--verify", rev + "^{tree}")

    if tree(sha) != tree(reviewed):
        raise EvidenceError("Merged tree differs from the reviewed tree")
    return merged[0]["number"]


def checks(run):
    """At release time also inspect the completed checks job and each required step."""
    sha = run["head_sha"]
    jobs = api(f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs")
    if jobs["total_count"] != 1 or len(jobs["jobs"]) != 1:
        raise EvidenceError("Missing or ambiguous Foundation job")
    job = jobs["jobs"][0]
    steps = {
        step["name"]
        for step in job["steps"]
        if step["status"] == "completed" and step["conclusion"] == "success"
    }
    if (
        job["name"] != "checks"
        or job["head_sha"] != sha
        or job["run_id"] != run["id"]
        or job["run_attempt"] != run["run_attempt"]
        or job["status"] != "completed"
        or job["conclusion"] != "success"
        or not {
            "Run make setup",
            "Run make check",
            "Run make test",
            "Run make test-web",
            "Run make build",
            "Check shipped dependencies",
        }
        <= steps
    ):
        raise EvidenceError("Foundation checks incomplete")


def registered(sha):
    raw = releases.blob(sha, schedule_release.WORKFLOW_PATH)
    env = dict(re.findall(r'^      ([A-Z0-9_]+): "([^"\n]+)"$', raw.decode(), re.M))
    binding = schedule_release.Binding(
        revision=env["REVIEWED_CODE"],
        activation=env["ACTIVATION"],
        decision=env["APPROVED_DECISION"],
        generation=env["FIRST_GENERATION"],
        manifest=env["FIRST_MANIFEST"],
        published_at=env["FIRST_PUBLISHED_AT"],
        lineage_sha256=env["APPROVED_LINEAGE_SHA256"],
    )
    if raw != binding.render().encode():
        raise EvidenceError("Unexpected registration or scheduler template")
    return binding


def window(now):
    if now.utcoffset() is None:
        raise EvidenceError("Expected a timezone-aware clock")
    local = now.astimezone(EASTERN)
    minutes = local.hour * 60 + local.minute
    if any(hour * 60 + 2 <= minutes <= (hour + 1) * 60 + 17 for hour in (9, 13)):
        raise EvidenceError("A scheduled update is due or may still be running")


def quiet():
    """Look for outstanding work regardless of age, including blocked environment jobs."""
    window(datetime.now(UTC))
    for status in ("requested", "waiting", "pending", "queued", "in_progress"):
        data = api(f"actions/runs?status={status}&per_page=20")
        runs = data["workflow_runs"]
        if data["total_count"] != len(runs) or any(
            run["status"] != status or run["path"] in PUBLISHERS for run in runs
        ):
            raise EvidenceError("Cannot exclude queued or active maintenance or publication")
    window(datetime.now(UTC))


def snapshot():
    fresh = live_service.status()
    site = gate.Website(releases.revision(fresh["application_revision"]))
    generation, manifest = fresh["active_generation"], fresh["manifest_sha256"]
    if not re.fullmatch("daily-current-[0-9a-f]{24}", generation) or not re.fullmatch(
        "[0-9a-f]{64}", manifest
    ):
        raise EvidenceError("Unexpected live generation or manifest")
    live_service.identity(fresh, site.revision, generation, manifest)
    return site, generation, manifest


def preview(deployment, target, root, manifest):
    """Bind a separately obtained Vercel deployment record before asking for a share."""
    record = releases.document(deployment.read_bytes())
    meta = record["meta"]
    if (
        record["name"] != "nbatools"
        or record["project"]["id"] != "prj_luTVKSLCFRQP3BYwk93XETz9WwCy"
        or not re.fullmatch("dpl_[A-Za-z0-9]+", record["id"])
        or record["readyState"] != "READY"
        or record["target"] not in (None, "preview")
        or f"{meta['githubOrg']}/{meta['githubRepo']}" != REPOSITORY
        or meta["githubCommitSha"] != target
        or not re.fullmatch(
            r"nbatools-[a-z0-9]{9}-zeros-projects-686e97fc\.vercel\.app", record["url"]
        )
    ):
        raise EvidenceError("Expected the approved immutable Git preview in this Vercel project")
    origin = "https://" + record["url"]
    print(f"Checking {record['id']} at {origin} for {target}")
    with preview_verification.preview_session(origin) as session:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            share = getpass.getpass("Existing deployment-scoped preview share: ")
        preview_verification.exchange_share(session, origin, share)
        return preview_verification.verify_candidate(session, origin, root, manifest)


def qualify(target, reviewed, *, migration=False, deployment=None, root=None):
    """Never infer approval from a local tracking ref, a running website or its data."""
    releases.revision(target)
    releases.revision(reviewed)
    tip = main_tip()
    try:
        protection()
    except Exception:
        raise EvidenceError(
            "Cannot verify main protection, Actions provider or bypass restrictions"
        ) from None
    try:
        binding = registered(tip)
    except Exception:
        raise EvidenceError("Fetch full main history and verify the registered schedule") from None
    installed = binding.revision
    updater = target if migration else installed
    if daily_store.code_revision() != updater:
        raise EvidenceError("Use the clean proposed updater or registered verifier checkout")
    site, generation, manifest = snapshot()
    website = site.revision if migration else target
    history = releases.history(tip, target, installed, site.revision)
    if installed == releases.PREDECESSOR and (not migration or site.revision != installed):
        raise EvidenceError("Migrate the legacy updater with its original website first")
    if migration:
        if history.index(target) >= history.index(installed) or registered(target) != binding:
            raise EvidenceError("Expected a successor carrying the exact installed registration")
        if installed != releases.PREDECESSOR:
            releases.compatible(website, installed)
    for sha in {tip, website, updater}:
        if (
            releases.document(releases.blob(sha, "vercel.json"))["git"]["deploymentEnabled"]
            is not False
        ):
            raise EvidenceError("Automatic deployments must remain disabled")
    number = review(target, reviewed)
    checks(gate.qualify(website, updater, tip))
    if migration:
        checks(gate.foundation(updater))
    if deployment or root:
        if migration or not deployment or not root or root.name != generation:
            raise EvidenceError("A website preview requires the current verified data tree")
        preview(deployment, target, root, manifest)
    quiet()
    site.check(generation, manifest)
    if main_tip() != tip:
        raise EvidenceError("Main changed during release verification")
    window(datetime.now(UTC))
    return number, website, updater, generation, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", help="Full proposed main merge SHA")
    parser.add_argument("--reviewed", required=True, help="Full PR head in the written verdict")
    parser.add_argument("--updater", action="store_true", help="Check an updater migration")
    parser.add_argument(
        "--preview", type=Path, help="Vercel deployment record (JSON) for this Git preview"
    )
    parser.add_argument("--candidate", type=Path, help="Restored generation directory for preview")
    args = parser.parse_args()
    try:
        number, website, updater, generation, manifest = qualify(
            args.revision,
            args.reviewed,
            migration=args.updater,
            deployment=args.preview,
            root=args.candidate,
        )
    except EvidenceError as error:
        sys.exit(str(error))
    except Exception:
        sys.exit(
            "Ineligible or evidence unavailable. Fetch full history including the reviewed head. "
            "Check the contract, registration, GitHub evidence, alias and preview."
        )
    print(f"Verified PR #{number} at reviewed head {args.reviewed}.")
    print(
        f"Website {website} with updater {updater}, generation {generation}, manifest {manifest}."
    )
    if args.preview:
        print("Installed updater preview probe passed.")
    elif not args.updater:
        print("Eligibility only. No preview probe was run.")
    print("Separate release approval required.")


if __name__ == "__main__":
    main()
