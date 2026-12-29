"""Checks shared with the scheduled updater. Its only new API read is a list of runs."""

import hashlib
import os
import re
from dataclasses import dataclass

import requests

from tools import live_service
from tools import release_contract as releases
from tools.r2_publication import REPOSITORY

REPO_ID = 1206758648
FOUNDATION = 258895111
CI = ".github/workflows/ci.yml"
# Approve any successor workflow in the updater before deploying a website using it.
CI_DIGESTS = frozenset({"83e70fda93f82e12e4cb16c9630ed5036f6d87440efc2828f32dce97445c9dce"})


class EvidenceError(ValueError):
    """Only fixed descriptions may reach operator output."""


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
            raise EvidenceError(f"GitHub release evidence unavailable ({response.status_code})")
        raw = response.raw.read(1_000_001, decode_content=True)
        if len(raw) > 1_000_000:
            raise EvidenceError("Oversized release evidence")
        return releases.document(raw)


def repository(repo):
    return repo["id"] == REPO_ID and repo["full_name"] == REPOSITORY


def foundation(sha):
    """Verify the exact unconditional one-job workflow and its latest main push."""
    if hashlib.sha256(releases.blob(sha, CI)).hexdigest() not in CI_DIGESTS:
        raise EvidenceError("Unreviewed Foundation workflow")
    data = api(
        f"actions/workflows/{FOUNDATION}/runs?event=push&branch=main&head_sha={sha}&per_page=20"
    )
    runs = data["workflow_runs"]
    if (
        not runs
        or type(data["total_count"]) is not int
        or data["total_count"] != len(runs)
        or len({run["id"] for run in runs}) != len(runs)
    ):
        raise EvidenceError("Missing or incomplete Foundation history")
    for run in runs:
        if (
            run["workflow_id"] != FOUNDATION
            or run["path"] != CI
            or run["name"] != "Foundation"
            or run["event"] != "push"
            or run["head_branch"] != "main"
            or run["head_sha"] != sha
            or run["head_commit"]["id"] != sha
            or type(run["id"]) is not int
            or run["id"] <= 0
            or type(run["run_attempt"]) is not int
            or run["run_attempt"] <= 0
            or not repository(run["repository"])
            or not repository(run["head_repository"])
        ):
            raise EvidenceError("Unexpected Foundation main run")
    latest = max(runs, key=lambda run: run["id"])
    if latest["status"] != "completed" or latest["conclusion"] != "success":
        raise EvidenceError("Foundation did not pass on this exact main release")
    return latest


def qualify(website, updater, event):
    releases.history(event, website, updater)
    releases.compatible(website, updater)
    return foundation(website)


@dataclass(frozen=True)
class Website:
    revision: str
    generation: str
    manifest: str

    @classmethod
    def observe(cls):
        fresh = live_service.status()
        generation, manifest = fresh["active_generation"], fresh["manifest_sha256"]
        if (
            not isinstance(generation, str)
            or not re.fullmatch("daily-current-[0-9a-f]{24}", generation)
            or not isinstance(manifest, str)
            or not re.fullmatch("[0-9a-f]{64}", manifest)
        ):
            raise EvidenceError("Unexpected live generation or manifest")
        site = cls(releases.revision(fresh["application_revision"]), generation, manifest)
        live_service.identity(fresh, site.revision, generation, manifest)
        return site

    @classmethod
    def approved(cls, updater, event):
        site = cls.observe()
        try:
            qualify(site.revision, updater, event)
        except Exception:
            raise EvidenceError("Website history, contract or Foundation run unverified") from None
        return site

    def require_snapshot(self, protected):
        # A later good reply cannot repair a mismatch in the first observation.
        if (self.generation, self.manifest) != (
            protected["generation_id"],
            protected["manifest_sha256"],
        ):
            raise EvidenceError("Initial website snapshot differs from the protected publication")

    def check(self, generation, manifest):
        live_service.identity(live_service.status(), self.revision, generation, manifest)

    def verify(self, generation, manifest, answers, *, observation=None):
        result = live_service.verify(
            self.revision, generation, manifest, answers, observation=observation
        )
        if result["ok"]:
            # The alias may have changed after /freshness and before the last answer.
            self.check(generation, manifest)
        return result
