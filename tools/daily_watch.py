"""Read-only production and backup checks on a disposable GitHub runner."""

import json
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from nbatools.operations.daily_evidence import WORKFLOW_PATH, verify_daily_receipt
from nbatools.operations.production_publication_evidence import load_daily_authority
from tools import daily_jobs as jobs
from tools import daily_store as store
from tools import daily_worker as worker
from tools import live_service
from tools import r2_publication as policy
from tools import worker_recovery as recovery
from tools.release_eligibility import Website


def latest(reader):
    raw, tag = reader._read(recovery.HEAD, 1024)
    if not tag:
        raise ValueError("Missing private version")
    return recovery._pin(json.loads(raw)["index"])


def inspect(reader, work):
    """Read the signed-in, content-addressed head and only the small evidence files."""
    from tools import daily_migration

    index = json.loads(reader.fetch(latest(reader)))
    files = index["files"]
    if len(files) > recovery.MAX_FILES or any(
        not recovery.MEMBER.fullmatch(name) for name in files
    ):
        raise ValueError("Unexpected private recovery index")
    head = json.loads(reader.fetch(files[worker.HEAD]))
    daily_migration.check_head(head, files.get(daily_migration.FILE))
    folder = head["directory"]
    if (
        not re.fullmatch("initial|[a-f0-9]{32}", folder)
        or head["code_sha"] != store.code_revision()
        or files[folder + "/worker.zip"] != head["worker_sha256"]
    ):
        raise ValueError("Worker recovery identity mismatch")
    for name, pin in files.items():
        if name.startswith("runs/update-"):
            store._write_once(work / name, reader.fetch(pin))
    return head, index


def _expected(reader, work, head, index, binding):
    """Bind the live tests to the archive verified before the previous switch."""
    from tools.daily_migration import receipt_code

    if "transaction" in head:
        raise ValueError("Unresolved publication")
    archive = head["worker_sha256"]
    layout = json.loads(reader.fetch(index["layouts"][archive]))
    if layout["archive"] != archive or not 0 < layout["size"] <= recovery.MAX_CHECKPOINT:
        raise ValueError("Unexpected protected archive")
    for key in ("frame", "history"):
        # The monthly clean restore authenticates every byte, including old receipts.
        metadata = reader.client.head_object(
            Bucket=recovery.BUCKET, Key=recovery._name(layout[key])
        )
        if not 0 < metadata["ContentLength"] <= layout["size"]:
            raise ValueError("Missing backup body")
    folder = head["directory"]
    if folder == "initial":
        expected = binding.pointer
        answers = recovery._pin(head["answers_sha256"])
    else:
        files = index["files"]
        path = work / "authority.json"
        store._write_once(path, reader.fetch(files[folder + "/authority.json"], 2048))
        authority = load_daily_authority(path, head["authority_sha256"])
        receipt = json.loads(reader.fetch(files[folder + "/publication/receipt.json"]))
        verify_daily_receipt(receipt, authority, rehearsal=False)
        expected = store.publication_pointer(receipt)
        if authority.code_sha != receipt_code(binding.revision, expected["receipt_sha256"]):
            raise ValueError("Unexpected publication code")
        answers = authority.answers_sha256
    if head["hosted"] != (folder != "initial") or {key: head[key] for key in expected} != expected:
        raise ValueError("Protected worker differs from the finalized release")
    return answers


def _runs(day):
    response = policy.api(
        f"/actions/workflows/{Path(WORKFLOW_PATH).name}/runs"
        f"?branch=main&event=schedule&created={day}&per_page=100"
    )
    if response["total_count"] > len(response["workflow_runs"]):
        raise ValueError("Incomplete delivery history")
    return response["workflow_runs"]


def delivered(cron, due, *, success):
    # GitHub filters by creation day. A late 22:47 UTC run can arrive after midnight.
    deadline = due + timedelta(hours=2)
    days = [due.date()]
    if deadline.date() != due.date():
        days.append(deadline.date())
    return any(
        run["event"] == "schedule"
        and run["head_branch"] == "main"
        and run["path"] == WORKFLOW_PATH
        and run["run_attempt"] == 1
        and run["display_title"] == "NBA Tools · " + cron
        and due <= datetime.fromisoformat(run["created_at"]) < deadline
        and (
            run["conclusion"] == "success"
            if success
            else run["conclusion"] in ("success", "failure")
        )
        for day in days
        for run in _runs(day)
    )


def gaps(work, head, now):
    start = datetime.fromisoformat(head["initialized_at"])
    # Allow up to 90 minutes after the retry for dispatch and completion.
    grace = now - timedelta(hours=1)
    missing = (
        jobs.missed_slots(work, head["code_sha"], start, grace, updates_only=True)
        if start <= grace
        else {}
    )
    previous = jobs.slot("monitor", now)[0] - timedelta(hours=2)
    if previous >= start and not delivered("47 */2 * * *", previous, success=False):
        missing["monitor"] = previous.isoformat()
    clock = now - timedelta(hours=jobs.RECOVERY_HOURS)
    restore, _ = jobs.slot("restore", clock)
    if restore is None:
        restore, _ = jobs.slot("restore", clock.replace(day=1) - timedelta(days=1))
    if restore >= start and not delivered("43 11 1 * *", restore, success=True):
        missing["restore"] = restore.isoformat()
    return missing


def monitor(reader, work, binding):
    site = Website.approved(binding.revision, os.environ["GITHUB_SHA"])
    head, index = inspect(reader, work)
    site.require_snapshot(head)
    answers = _expected(reader, work, head, index, binding)
    observed = {}
    result = site.verify(
        head["generation_id"],
        head["manifest_sha256"],
        answers,
        observation=observed,
    )
    if not result["ok"]:
        raise ValueError("Incorrect production release, readiness or answers")
    missing = gaps(work, head, datetime.now(UTC))
    return dict(
        state="late" if missing else "healthy",
        missing=list(missing),
        cutoff=observed["cutoff"],
        website=site.revision,
    )


def restore(reader, work, binding):
    """Independently recover the published worker and a second clean serving tree."""
    # Even a website outage must not suppress independent recovery of the bytes.
    try:
        site = Website.approved(binding.revision, os.environ["GITHUB_SHA"])
    except Exception as error:
        failure = error
        site = None
    vault = work / "restored"
    root = work / "restored-worker"
    pin = latest(reader)
    reader.restore(pin, vault)
    head = store.read(vault / worker.HEAD)
    if "transaction" in head:
        raise ValueError("Interrupted publication needs recovery")
    pointer, pins = worker._load(root, vault, head, scheduled=True)
    if pins is None and pointer != binding.pointer:
        raise ValueError("Restored the wrong initial generation")
    probe = worker.update.clean_restore(root, work / "clean")
    if probe["state"] != "restored" or latest(reader) != pin:
        raise ValueError("Private backup changed during recovery")
    expected = pins.answers_sha256 if pins else head["answers_sha256"]
    if live_service.probe.answer_fingerprint(probe["probe"]["answers"]) != expected:
        raise ValueError("Clean restoration differs from its published samples")
    if site is None:
        raise failure
    site.require_snapshot(pointer)
    if not site.verify(pointer["generation_id"], pointer["manifest_sha256"], expected)["ok"]:
        raise ValueError("Recovered snapshot and hosted application differ")
    return dict(state="restored", cutoff=probe["probe"]["cutoff"], website=site.revision)
