"""Read-only operator preflight. Run from the registered or proposed updater checkout."""

import argparse
import getpass
import re
import sys
import warnings
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from nbatools.operations.daily_evidence import SWITCH
from tools import daily_store, preview_verification, published_data, schedule_release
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
PROJECT = "prj_luTVKSLCFRQP3BYwk93XETz9WwCy"
TEAM = "team_1GXBdYTEHdvEtagohh8rPTb2"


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
        if (
            not isinstance(runs, list)
            or type(data["total_count"]) is not int
            or data["total_count"] != len(runs)
            or any(
                run["status"] != status or run["path"].split("@")[0] in PUBLISHERS for run in runs
            )
        ):
            raise EvidenceError("Cannot exclude queued or active maintenance or publication")
    # A run can change state between the filtered queries. Check recent work in
    # one unfiltered view per workflow as well, including new provider states.
    for path in sorted(PUBLISHERS):
        data = api(f"actions/workflows/{Path(path).name}/runs?per_page=20")
        runs = data["workflow_runs"]
        if (
            not isinstance(runs, list)
            or type(data["total_count"]) is not int
            or min(data["total_count"], 20) != len(runs)
            or any(
                run["status"] != "completed" or run["path"].split("@")[0] != path for run in runs
            )
        ):
            raise EvidenceError("Cannot exclude recent maintenance or publication")
    window(datetime.now(UTC))


def git_preview(record, target, clone_event):
    """Require provider evidence of Git origin in addition to the full SHA in metadata."""
    if (
        record.get("source", "git") != "git"
        or "gitSource" in record
        and (
            not isinstance(record["gitSource"], dict)
            or record["gitSource"]["type"] != "github"
            or record["gitSource"]["sha"] != target
            or str(record["gitSource"]["repoId"]) != str(gate.REPO_ID)
        )
    ):
        raise EvidenceError("Conflicting preview source")
    if clone_event is None:
        if "source" not in record and "gitSource" not in record:
            raise EvidenceError("Obtain the initial Vercel Git clone event for this deployment")
        return
    # The Vercel connector omits source and gitSource. Its initial build event
    # carries the repository, ref and an abbreviated commit. Require a unique
    # match in the full clone and the exact provider build interval.
    event = releases.document(clone_event.read_bytes())
    ref = record["meta"]["githubCommitRef"]
    prefix = f"Cloning github.com/{REPOSITORY} (Branch: {ref}, Commit: "
    match = re.fullmatch(re.escape(prefix) + r"([0-9a-f]{7,40})\)", event["text"])
    if (
        not match
        or event["type"] != "stdout"
        or event["info"]["type"] != "build"
        or not record["createdAt"] <= event["created"] <= record["ready"]
        or releases.git("rev-parse", "--disambiguate=" + match[1]).decode().splitlines() != [target]
    ):
        raise EvidenceError("Unverified Vercel Git clone event")


def preview(deployment, target, root, manifest, clone_event):
    """Bind a separately obtained Vercel deployment record before asking for a share."""
    record = releases.document(deployment.read_bytes())
    meta = record["meta"]
    if (
        record["name"] != "nbatools"
        or record["project"]["id"] != PROJECT
        or record["project"].get("name", "nbatools") != "nbatools"
        or record.get("projectId", PROJECT) != PROJECT
        or record.get("teamId", TEAM) != TEAM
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
    git_preview(record, target, clone_event)
    origin = "https://" + record["url"]
    print(f"Checking {record['id']} at {origin} for {target}")
    with preview_verification.preview_session(origin) as session:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            share = getpass.getpass("Existing deployment-scoped preview share: ")
        preview_verification.exchange_share(session, origin, share)
        return preview_verification.verify_candidate(session, origin, root, manifest)


def active_format(path, history, installed, generation, manifest):
    """When retiring a reader, registration alone cannot identify the last published writer."""
    if not path or path.is_symlink() or not path.is_file() or path.stat().st_size > 16_000_000:
        raise EvidenceError(
            "Dropping reader support requires an independently restored active receipt"
        )
    raw = path.read_bytes()
    receipt = releases.document(raw)
    writer = releases.revision(receipt["workflow_sha"])
    pointer = receipt["verified_pointer"]
    if (
        raw != daily_store.encode(receipt)
        or receipt["publication_state"] != SWITCH
        or receipt["target"] != "r2"
        or receipt["generation_id"] != generation
        or receipt["prepared_manifest_sha256"] != manifest
        or pointer["generation_id"] != generation
        or pointer["manifest_sha256"] != manifest
        or writer not in history[history.index(installed) :]
    ):
        raise EvidenceError("Receipt is not for an eligible publication of the live data")
    # Bind the complete receipt to the actual finalized pointer, including its digest.
    with closing(published_data.reader()) as client:
        active = published_data._read(
            client, published_data.ACTIVE_GENERATION_PATH.as_posix(), 4096
        )
    if active != daily_store.encode(daily_store.publication_pointer(receipt)):
        raise EvidenceError("Active pointer does not authenticate this receipt")
    return 1 if writer == releases.PREDECESSOR else releases.contract(writer).format


def require_protection():
    try:
        protection()
    except Exception:
        raise EvidenceError(
            "Cannot verify main protection, Actions provider or bypass restrictions"
        ) from None


def qualify(
    target, reviewed, *, migration=False, deployment=None, root=None, receipt=None, clone_event=None
):
    """Never infer approval from a local tracking ref, a running website or its data."""
    releases.revision(target)
    releases.revision(reviewed)
    tip = main_tip()
    require_protection()
    try:
        binding = registered(tip)
    except Exception:
        raise EvidenceError("Fetch full main history and verify the registered schedule") from None
    installed = binding.revision
    updater = target if migration else installed
    if daily_store.code_revision() != updater:
        raise EvidenceError("Use the clean proposed updater or registered verifier checkout")
    site = gate.Website.observe()
    generation, manifest = site.generation, site.manifest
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
    if deployment or root or clone_event:
        if migration or not deployment or not root or root.name != generation:
            raise EvidenceError("A website preview requires the current verified data tree")
        preview(deployment, target, root, manifest, clone_event)
        # The interactive preview can take time. Refresh mutable GitHub evidence.
        require_protection()
        checks(gate.foundation(website))
    accepted = releases.accepted(website)
    if set(releases.accepted(site.revision)).difference(accepted) or receipt:
        if active_format(receipt, history, installed, generation, manifest) not in accepted:
            raise EvidenceError("Proposed website cannot read the active publication")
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
    parser.add_argument(
        "--clone-event",
        type=Path,
        help="Initial Vercel clone event JSON when the deployment omits its Git source",
    )
    parser.add_argument(
        "--active-receipt", type=Path, help="Restored active receipt if retiring reader support"
    )
    args = parser.parse_args()
    try:
        number, website, updater, generation, manifest = qualify(
            args.revision,
            args.reviewed,
            migration=args.updater,
            deployment=args.preview,
            root=args.candidate,
            receipt=args.active_receipt,
            clone_event=args.clone_event,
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
