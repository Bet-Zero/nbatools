"""Entrypoint for the reviewed workflow. Only genuine scheduled updates get both writers."""

import os
import re
import shutil
import sys
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

from tools import daily_jobs as jobs
from tools import daily_migration, live_service, release_bundle, schedule_release, worker_recovery
from tools import daily_publication as publication
from tools import daily_store as store
from tools import daily_watch as watch
from tools import daily_worker as worker
from tools import operations_storage as storage
from tools.release_eligibility import EvidenceError


def initialize(work, binding, usage):
    """Register just the verified, already served first release on an empty private head."""
    original = work / "release"
    _, proof = release_bundle.load(original, binding.decision)
    if proof["candidate"] != binding.approved["candidate"] or (
        original / "reader"
    ).read_text() == store.sha(os.environ["RECOVERY_ACCESS_KEY_ID"].encode()):
        raise ValueError("Unexpected seed or shared backup credentials")
    with closing(storage.connect("RECOVERY", usage, initialize=True)) as private:
        source = work / "enrolled"
        tree = store.TREES / binding.generation
        shutil.copytree(original / "preview" / tree, source / tree, copy_function=os.link)
        store._write_once(source / "qualification.json", store.encode(binding.approved))
        root = work / "worker"
        pointer = store.seed_qualified(root, source, cache=original / "worker/cache")
        if pointer != binding.pointer:
            raise ValueError("Enrolled a different production pointer")
        path = root / "backups" / binding.generation / "generation.zip"
        manifest, answers = store.archive_pins(path)
        observed = {}
        if (
            manifest != binding.manifest
            or not live_service.verify(
                binding.revision, binding.generation, manifest, answers, observation=observed
            )["ok"]
        ):
            raise ValueError("The approved website and initial worker must agree")
        vault = work / "vault"
        recovery = worker_recovery.Recovery(private, lambda _: usage.check())
        with recovery.session(vault, initialize=True):
            worker.initialize(root, vault, initial_answers=answers)
        return dict(state="initialized", cutoff=observed["cutoff"])


def _already_complete(reader, work, now):
    """Avoid a full restoration and acquisition on an unnecessary afternoon retry."""
    due, first = jobs.slot("update", now)
    if due is None:
        raise ValueError("No update due on this Eastern date")
    if first is None:
        return False
    head, _ = watch.inspect(reader, work)
    if "transaction" in head:
        return False
    base = dict(
        task="update",
        code=head["code_sha"],
        checked_at=now.isoformat(),
        target="r2",
        production_writes=None,
        replay=False,
    )
    record = jobs._claim(jobs._record(work, "update", first), base, first)
    return bool(record and record["state"] in {"verified", "unchanged"})


def update(work, binding, usage):
    env = os.environ
    if (
        env["GITHUB_EVENT_NAME"] != "schedule"
        or worker.SLOTS.get(env["SLOT"]) != "update"
        or env["RECOVERY_ACCESS_KEY_ID"] == env["DAILY_ACCESS_KEY_ID"]
    ):
        raise ValueError("Only scheduled updates use separate publishing credentials")
    event = {
        k: env["GITHUB_" + k.upper()]
        for k in ("repository", "workflow_ref", "event_name", "ref", "sha", "run_attempt", "run_id")
    }
    event.update(schedule=env["SLOT"], worker_sha=binding.revision)
    with (
        closing(storage.connect("RECOVERY", usage)) as private,
        closing(storage.connect("DAILY", usage)) as public,
        publication.scheduled_client(public),
    ):
        scheduled = worker.Scheduled(public, storage.PUBLIC, event, usage.check, event["sha"])
        scheduled.authorize(store.code_revision())
        recovery = worker_recovery.Recovery(private, lambda _: usage.check())
        with daily_migration.approved(binding, recovery):
            if _already_complete(recovery, work, datetime.now(UTC)):
                return dict(state="retry_unnecessary")
            vault = work / "vault"
            with recovery.session(vault):
                result = worker.run(work / "worker", vault, "update", scheduled=scheduled)
            # Confirm the durable head even after an unchanged or failed source request.
            saved = store.read(vault / worker.HEAD)
            after, _ = watch.inspect(recovery, work / "readback")
            if saved != after or "transaction" in after:
                raise ValueError("Private handoff incomplete")
        print(
            "Published bytes attempted",
            public.guard.transferred,
            "private bytes attempted",
            private.guard.transferred,
            "public requests",
            dict(public.guard.counts),
            "private requests",
            dict(private.guard.counts),
        )
        return result


def report(mode, outcome, *, warning=False):
    """Owner-facing facts only. Never include raw exceptions or private evidence."""
    state = outcome["state"]
    cutoff = outcome.get("cutoff") or outcome.get("result", {}).get("cutoff")
    if cutoff:
        cutoff = date.fromisoformat(cutoff).isoformat()
    message = {
        "initialized": "The approved release is backed up for the daily worker.",
        "restored": "A clean runner recovered the database and verified it against the website.",
        "verified": "New statistics are live. Independent checks passed.",
        "healthy": "The website, published statistics and backup records agree.",
        "unchanged": "No changes were due. The active statistics passed verification.",
        "retry_unnecessary": "The morning update succeeded. The afternoon retry was unnecessary.",
    }.get(state)
    failed = message is None
    if message:
        if cutoff:
            message += f" Verified through {cutoff}."
    else:
        retry = (
            mode == "update"
            and outcome.get("failure_stage") == "acquisition"
            and outcome.get("notification_required") is False
        )
        if retry:
            message = (
                "The morning source or validation check could not finish. The previous "
                "statistics remain in place. The 1:17 p.m. Eastern retry will run automatically."
            )
            failed = False
        elif state == "late":
            labels = {
                "update": "daily update",
                "restore": "monthly recovery",
                "monitor": "website check",
            }
            missing = ", ".join(labels[key] for key in outcome["missing"])
            message = (
                f"The website passed. A scheduled task was missed or unsuccessful ({missing}). "
                "Check that Actions is enabled."
            )
        else:
            message = {
                "eligibility": "Check the website revision against the workflow event, "
                "the compatibility contract and the exact main Foundation run.",
                "access": "GitHub access, the release or account limits could not be verified. "
                "Check the daily environment and Cloudflare usage.",
                "initialize": "The first worker backup could not be confirmed. "
                "Verify private access before enabling updates.",
                "restore": "Independent recovery or its live comparison failed. "
                "Preserve both backups and investigate before making manual changes.",
                "monitor": "The website, statistics or recovery records could not be verified. "
                "Check the latest update and the live website.",
                "publication": "Publication or its live check failed. Verify the active version "
                "and the recovery journal before intervening.",
                "backup": "Private backup preservation failed. Check private write access "
                "and available storage.",
                "acquisition": "The source or qualification check is incomplete after the retry. "
                "The last verified release remains active.",
            }.get(
                outcome.get("failure_stage", mode),
                "The update could not finish safely. Check the backup, live release and access.",
            )
        # Only a public game identifier may cross the private claim boundary.
        game = outcome.get("result", {}).get("minutes_game_id")
        if (
            mode == "update"
            and outcome.get("failure_stage") == "acquisition"
            and isinstance(game, str)
            and re.fullmatch("00226[0-9]{5}", game)
        ):
            message += f" Player minutes in game {game} do not add up to a valid game length."
        recovery = outcome.get("result", {})
        game, reason = recovery.get("recovery_game_id"), recovery.get("recovery_reason")
        if (
            mode == "update"
            and outcome.get("failure_stage") == "acquisition"
            and isinstance(game, str)
            and re.fullmatch("00226[0-9]{5}", game)
            and isinstance(reason, str)
            and reason in jobs.GameRecoveryError.REASONS
        ):
            games = recovery.get("recovery_games", [game])
            if (
                isinstance(games, list)
                and 1 < len(games) <= 64
                and game == games[0]
                and all(isinstance(g, str) and re.fullmatch("00226[0-9]{5}", g) for g in games)
            ):
                message += f" Games in scope {', '.join(games)}."
            else:
                message += f" Game {game}."
            message += " " + jobs.GameRecoveryError.REASONS[reason]
        elif mode == "update" and outcome.get("failure_stage") == "acquisition":
            code = recovery.get("evidence_reason")
            if isinstance(code, str) and code in jobs.DailyEvidenceError.REASONS:
                message += " " + jobs.DailyEvidenceError.REASONS[code]
        if failed:
            message += " Checks will continue. Ask the maintainer to investigate this run."
        try:
            fresh = live_service.status()
            day = date.fromisoformat(fresh["current_through"]).isoformat()
            status = "current" if fresh["status"] == "fresh" else "delayed"
            message += f" The site answered. It reports {status} data through {day}."
        except Exception:
            message += " Website availability and freshness are unconfirmed."
    website = outcome.get("website")
    if isinstance(website, str) and re.fullmatch("[a-f0-9]{40}", website):
        message += f" Website release {website}."
    if warning:
        message += (
            " R2 usage is approaching the free limit. Review storage and request totals "
            "before further releases."
        )
        failed = True
    link = "https://github.com/Bet-Zero/nbatools/actions/runs/" + str(
        int(os.environ["GITHUB_RUN_ID"])
    )
    print(message)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as summary:
        print(
            f"### NBA Tools\n\n{message}\n\n[Open this run]({link}) · [Open NBA Tools](https://nbatools.vercel.app)",
            file=summary,
        )
    return int(failed)


def main():
    (mode,) = sys.argv[1:]
    work = Path(os.environ["RUNNER_TEMP"])
    stage = "access"
    warning = False
    try:
        binding = schedule_release.authorize(mode)
        usage = storage.account_usage()
        warning = usage.warning and os.environ["SLOT"] == "17 9 * * *"
        stage = mode
        if mode == "initialize":
            result = initialize(work, binding, usage)
        elif mode == "update":
            result = update(work, binding, usage)
        else:
            with closing(storage.connect("BACKUP", usage)) as client:
                check = {"restore": watch.restore, "monitor": watch.monitor}[mode]
                reader = worker_recovery.Recovery(client)
                with daily_migration.approved(binding, reader):
                    result = check(reader, work, binding)
    except EvidenceError:
        result = dict(state="failed", failure_stage="eligibility")
    except Exception:
        result = dict(state="failed", failure_stage=stage)
    return report(mode, result, warning=warning)


if __name__ == "__main__":
    sys.exit(main())
