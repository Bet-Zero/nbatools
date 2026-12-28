"""Read-only evidence for a deliberate website deployment or updater migration."""

import argparse
import hashlib
import os
import re
import sys
from dataclasses import dataclass

import requests

from tools import daily_store, live_service
from tools.r2_publication import REPOSITORY
from tools.release_contract import LEGACY, blob, compatible, contract, document, git, revision

REPO_ID = 1206758648
RULESET = 30681507
FOUNDATION = 258895111
CI = ".github/workflows/ci.yml"
CI_DIGEST = "83e70fda93f82e12e4cb16c9630ed5036f6d87440efc2828f32dce97445c9dce"
MAIN = "refs/heads/main"


class EvidenceError(ValueError):
    """Only these fixed descriptions may reach operator output."""


def api(path):
    headers = {"Cache-Control": "no-cache", "X-GitHub-Api-Version": "2022-11-28"}
    if token := os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + token
    with requests.get(
        f"https://api.github.com/repos/{REPOSITORY}/{path}",
        headers=headers,
        timeout=20,
        allow_redirects=False,
        stream=True,
    ) as response:
        if response.status_code != 200:
            raise ValueError(f"GitHub release evidence unavailable ({response.status_code})")
        raw = response.raw.read(1_000_001, decode_content=True)
        if len(raw) > 1_000_000:
            raise ValueError("Oversized release evidence")
        return document(raw)


def main_tip():
    ref = api("git/ref/heads/main")
    if ref["ref"] != MAIN or ref["object"]["type"] != "commit":
        raise ValueError("Unexpected main reference")
    return revision(ref["object"]["sha"])


def protection():
    policy = api(f"rulesets/{RULESET}")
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
        or not {"deletion", "non_fast_forward"} <= rules.keys()
        or type(count) is not int
        or count != 0
        or checks["strict_required_status_checks_policy"] is not True
        or checks["do_not_enforce_on_create"] is not False
        or checks["required_status_checks"] != [{"context": "checks", "integration_id": 15368}]
    ):
        raise ValueError("Main protection missing, changed or not fully visible")


def merged(sha):
    pulls = api(f"commits/{revision(sha)}/pulls?per_page=20")
    if not any(
        pull["merged_at"]
        and pull["merge_commit_sha"] == sha
        and pull["base"]["ref"] == "main"
        and pull["base"]["repo"]["id"] == REPO_ID
        and pull["base"]["repo"]["full_name"] == REPOSITORY
        for pull in pulls
    ):
        raise EvidenceError("Expected the exact revision of a merged main pull request")


def foundation(sha):
    """Only an actual main push of these bytes and a successful Actions job qualify."""
    if hashlib.sha256(blob(sha, CI)).hexdigest() != CI_DIGEST:
        raise ValueError("Unreviewed Foundation workflow")
    runs = api(
        f"actions/workflows/{FOUNDATION}/runs?event=push&branch=main&head_sha={sha}&per_page=2"
    )
    if runs["total_count"] != 1 or len(runs["workflow_runs"]) != 1:
        raise ValueError("Missing or ambiguous Foundation push record")
    run = runs["workflow_runs"][0]
    if (
        run["workflow_id"] != FOUNDATION
        or run["path"] != CI
        or run["name"] != "Foundation"
        or run["event"] != "push"
        or run["head_branch"] != "main"
        or run["head_sha"] != sha
        or run["head_commit"]["id"] != sha
        or run["status"] != "completed"
        or run["conclusion"] != "success"
        or type(run["id"]) is not int
        or run["id"] <= 0
        or type(run["run_attempt"]) is not int
        or run["run_attempt"] <= 0
        or any(
            run[key]["id"] != REPO_ID or run[key]["full_name"] != REPOSITORY
            for key in ("repository", "head_repository")
        )
    ):
        raise ValueError("Foundation did not pass on this exact main release")
    jobs = api(f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs")
    if jobs["total_count"] != 1 or len(jobs["jobs"]) != 1:
        raise ValueError("Missing or ambiguous Foundation job")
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
        raise ValueError("Foundation checks incomplete")


def registered(tip):
    from tools import schedule_release

    return schedule_release.registration(blob(tip, schedule_release.WORKFLOW_PATH))


def qualify(website, updater, *, migration=False, expected=None):
    """Resolve the current registration, even when considering an older website."""
    website = revision(website)
    try:
        tip = main_tip()
        protection()
    except Exception:
        raise EvidenceError(
            "Cannot verify main protection, Actions provider or bypass restrictions"
        ) from None
    try:
        registration = registered(tip)
    except Exception:
        raise EvidenceError(
            "Fetch full main history and verify the exact registered scheduler"
        ) from None
    if registration.lineage_sha256 is None or (expected is not None and registration != expected):
        raise EvidenceError("Missing lineage or changed scheduler registration")
    installed = registration.revision
    if updater is None:
        updater = installed
    revision(updater)
    if not migration and installed != updater:
        raise ValueError("The updater registration changed")
    if LEGACY in (installed, updater) and website != LEGACY:
        raise ValueError("Migrate the legacy updater before replacing the website")
    if migration and (updater == installed or registered(updater) != registration):
        raise ValueError("Expected a successor carrying the installed registration")
    history = git("rev-list", "--first-parent", tip).decode().splitlines()
    if any(sha not in history for sha in (website, updater, installed)):
        raise ValueError("Release outside main history")
    if migration and history.index(updater) >= history.index(installed):
        raise ValueError("Migration requires a newer updater")
    for sha in dict.fromkeys((tip, website, updater)):
        if document(blob(sha, "vercel.json"))["git"]["deploymentEnabled"] is not False:
            raise ValueError("Automatic deployments must remain disabled")
    for sha in dict.fromkeys((website, updater)):
        try:
            merged(sha)
        except Exception:
            raise EvidenceError("Missing or inaccessible merged main pull request") from None
        try:
            foundation(sha)
        except Exception:
            raise EvidenceError(
                "Exact Foundation run or job missing, inaccessible or unsuccessful"
            ) from None
    web = contract(website)
    compatible(web, contract(updater))
    if migration:
        compatible(web, contract(installed))
    if main_tip() != tip:
        raise ValueError("Main changed during release verification")
    return updater


@dataclass(frozen=True)
class Website:
    revision: str
    binding: object | None = None

    @classmethod
    def observe(cls):
        fresh = live_service.status()
        site = cls(revision(fresh["application_revision"]))
        live_service.identity(
            fresh, site.revision, fresh["active_generation"], fresh["manifest_sha256"]
        )
        return site, fresh["active_generation"], fresh["manifest_sha256"]

    @classmethod
    def approved(cls, binding):
        site, _, _ = cls.observe()
        site = cls(site.revision, binding)
        site.reconfirm()
        return site

    def reconfirm(self):
        if self.binding is None:
            raise EvidenceError("Missing approved scheduler registration")
        qualify(self.revision, self.binding.revision, expected=self.binding)

    def check(self, generation, manifest):
        live_service.identity(live_service.status(), self.revision, generation, manifest)

    def verify(self, generation, manifest, answers, *, observation=None):
        result = live_service.verify(
            self.revision, generation, manifest, answers, observation=observation
        )
        if result["ok"]:
            self.check(generation, manifest)
        return result


def migration_site(updater, *, binding=None, head=None):
    site, generation, manifest = Website.observe()
    if (
        not isinstance(generation, str)
        or not re.fullmatch("daily-current-[0-9a-f]{24}", generation)
        or not isinstance(manifest, str)
        or not re.fullmatch("[0-9a-f]{64}", manifest)
        or (
            head is not None
            and (generation, manifest) != (head["generation_id"], head["manifest_sha256"])
        )
    ):
        raise EvidenceError("Unexpected live generation or manifest")
    qualify(site.revision, updater, migration=True, expected=binding)
    site.check(generation, manifest)
    return site


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--website", help="Proposed website SHA against the registered updater")
    target.add_argument("--updater", help="Proposed updater SHA against the live website")
    args = parser.parse_args()
    try:
        if args.updater is not None:
            updater = revision(args.updater)
            if updater != daily_store.code_revision():
                raise EvidenceError("Use the clean proposed updater checkout")
            website = migration_site(updater).revision
        else:
            website = revision(args.website)
            updater = qualify(website, None)
            if updater != LEGACY and updater != daily_store.code_revision():
                raise EvidenceError("Run the registered updater's verifier")
    except EvidenceError as error:
        sys.exit(str(error))
    except Exception:
        sys.exit(
            "Ineligible or evidence unavailable. Fetch full main history and verify "
            "registration, protection, Foundation checks and compatibility."
        )
    print(f"Eligible website {website} with updater {updater}. Separate release approval required.")


if __name__ == "__main__":
    main()
