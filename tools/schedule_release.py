"""Bind the daily workflow to the successful production release, never to a moving checkout."""

import json
import os
import re
import subprocess
import sys
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from nbatools.operations.daily_evidence import WORKFLOW_PATH
from tools import daily_access, daily_worker, published_data
from tools import daily_store as store
from tools import production_release as release
from tools import r2_publication as policy

TEMPLATE = store.ROOT / "tools/daily-core-refresh.yml.disabled"
WORKFLOW = store.ROOT / WORKFLOW_PATH
TITLE = "NBA Tools · activate · "


@dataclass(frozen=True)
class Binding:
    revision: str
    activation: str
    decision: str
    generation: str
    manifest: str
    published_at: str
    lineage_sha256: str | None = None

    @property
    def approved(self):
        return release.baseline(self.decision, self.generation, self.manifest)

    @property
    def pointer(self):
        return release.pointer(self.approved, self.published_at)

    def render(self):
        if (
            not re.fullmatch("[a-f0-9]{40}", self.revision)
            or not re.fullmatch("[1-9][0-9]{0,19}", self.activation)
            or not re.fullmatch(
                r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{6})?\+00:00", self.published_at
            )
            or not self.pointer
        ):
            raise ValueError("Invalid release registration")
        template = TEMPLATE.read_text()
        if self.lineage_sha256 is not None:
            if not re.fullmatch("[a-f0-9]{64}", self.lineage_sha256):
                raise ValueError("Invalid lineage approval")
            marker = '      REVIEWED_CODE: "__REVISION__"\n'
            if template.count(marker) != 1:
                raise ValueError("Unexpected release template")
            template = template.replace(
                marker, marker + '      APPROVED_LINEAGE_SHA256: "__LINEAGE_SHA256__"\n'
            )
        for name, value in asdict(self).items():
            if value is not None:
                template = template.replace(f"__{name.upper()}__", value)
        return template.replace("      false &&\n", "")

    def register(self):
        # Derive the trusted baseline from the fixed workflow. Data downloaded
        # from the recovery bucket can never authorize itself.
        key = self.pointer["receipt_sha256"]
        store.QUALIFIED[key] = self.generation, self.manifest, self.published_at


def registration(raw):
    """Parse only an exact rendering of the registered schedule."""
    env = dict(re.findall(r'^      ([A-Z0-9_]+): "([^"\n]+)"$', raw.decode(), re.M))
    binding = Binding(
        env["REVIEWED_CODE"],
        env["ACTIVATION"],
        env["APPROVED_DECISION"],
        env["FIRST_GENERATION"],
        env["FIRST_MANIFEST"],
        env["FIRST_PUBLISHED_AT"],
        env.get("APPROVED_LINEAGE_SHA256"),
    )
    if raw != binding.render().encode():
        raise ValueError("Unexpected scheduler definition")
    return binding


def approval(run_id):
    if not re.fullmatch("[1-9][0-9]{0,19}", run_id):
        raise ValueError("Supply a numeric protected activation run")
    run = policy.api(f"/actions/runs/{run_id}")
    if (
        run["id"] != int(run_id)
        or run["path"] != release.WORKFLOW
        or run["repository"]["full_name"] != policy.REPOSITORY
        or run["head_branch"] != "main"
        or run["event"] != "workflow_dispatch"
        or not run["display_title"].startswith(TITLE)
        or run["run_attempt"] != 1
        or run["conclusion"] != "success"
        or run["status"] != "completed"
    ):
        raise ValueError("The protected release did not complete successfully")
    policy.check_approval(
        policy.environment_audit(), policy.api(f"/actions/runs/{run_id}/approvals")
    )
    return run


def confirm(binding):
    run = approval(binding.activation)
    if (
        run["head_sha"] != binding.revision
        or run["display_title"] != TITLE + binding.decision
        or not datetime.fromisoformat(run["run_started_at"])
        <= datetime.fromisoformat(binding.published_at)
        <= datetime.fromisoformat(run["updated_at"])
    ):
        raise ValueError("Registration differs from the approved production run")


def authorize(mode):
    daily_access.check_run(WORKFLOW_PATH)
    env = os.environ
    chosen = Binding(
        revision=env["REVIEWED_CODE"],
        activation=env["ACTIVATION"],
        decision=env["APPROVED_DECISION"],
        generation=env["FIRST_GENERATION"],
        manifest=env["FIRST_MANIFEST"],
        published_at=env["FIRST_PUBLISHED_AT"],
        lineage_sha256=env.get("APPROVED_LINEAGE_SHA256"),
    )
    event = env["GITHUB_SHA"]
    actual = subprocess.check_output(["git", "show", f"{event}:{WORKFLOW_PATH}"], cwd=store.ROOT)
    if (
        chosen.revision != store.code_revision()
        or actual != chosen.render().encode()
        or env["GITHUB_JOB"] != "maintenance"
    ):
        raise ValueError("Use the reviewed code and exact scheduler definition")
    subprocess.run(
        ["git", "merge-base", "--is-ancestor", chosen.revision, event], check=True, cwd=store.ROOT
    )
    if env["GITHUB_EVENT_NAME"] == "schedule":
        if env["OPERATION"] or daily_worker.SLOTS.get(env["SLOT"]) != mode:
            raise ValueError("Unexpected scheduled task")
    elif not (
        not env["SLOT"]
        and (
            env["OPERATION"] == "verify"
            and mode == "restore"
            or env["OPERATION"] == "initialize"
            and chosen.lineage_sha256 is None
            and mode in {"initialize", "restore"}
        )
    ):
        raise ValueError("Manual dispatch cannot publish")
    if mode == "initialize":
        confirm(chosen)
    chosen.register()
    return chosen


def install(run_id):
    """Prepare the small activation PR using only ordinary authenticated reads."""
    run = approval(run_id)
    with closing(published_data.reader()) as client:
        raw = published_data._read(client, release.storage.POINTER, 4096)
    target = json.loads(raw)
    binding = Binding(
        run["head_sha"],
        run_id,
        run["display_title"].removeprefix(TITLE),
        target["generation_id"],
        target["manifest_sha256"],
        target["published_at"],
    )
    confirm(binding)
    if (
        store.code_revision() != binding.revision
        or store.encode(binding.pointer) != raw
        or datetime.fromisoformat(binding.published_at) > datetime.now(UTC)
        or WORKFLOW.exists()
        or subprocess.check_output(
            ["git", "status", "--porcelain", "--", ".github"], cwd=store.ROOT
        )
    ):
        raise ValueError("Expected the exact first production pointer and clean release checkout")
    daily_access.check_environment()
    release.live_service.identity(
        release.live_service.status(), binding.revision, binding.generation, binding.manifest
    )
    # No change to main until this exact replacement passes review and CI.
    with WORKFLOW.open("x") as stream:
        stream.write(binding.render())
    for name in ("production-monitor", "monthly-clean-restore"):
        (WORKFLOW.parent / (name + ".yml")).unlink()
    print("Prepared the scheduler replacement for review. No deployment or storage writes.")


if __name__ == "__main__":
    (activation,) = sys.argv[1:]
    install(activation)
