"""One manual, owner-reviewed handoff. Keep the previous production bytes recoverable."""

import json
import os
import re
import sys
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from nbatools.http.admission_control import QUERY_RATE_WINDOW_SECONDS
from nbatools.pipeline import generation_publication as objects
from tools import daily_probe, live_service, published_data, release_bundle, worker_recovery
from tools import daily_store as store
from tools import operations_storage as storage
from tools import preview_storage as preview
from tools import r2_publication as policy
from tools.operations_storage import PUBLIC

WORKFLOW = ".github/workflows/production-release.yml"
BASE_PIN = "e7197ef1ff629a101af686b2d70618d1cf8f70c7a41de89823e01c1d739b4957"
BASE = (
    json.dumps(
        dict(
            generation_id=store.SEED,
            previous_generation_id="qualified-current-core-2026-v1-20261205",
            manifest_sha256=BASE_PIN,
            published_at="2026-12-06T03:29:56+00:00",
            schema_version=1,
        ),
        indent=2,
        sort_keys=True,
    )
    + "\n"
).encode()
BASE_ETAG_SHA = "0745d4790ce3238d5bfebffe91e529b6c589cb1e866015d013666faed8142226"
# Raw games, box scores and opponent scores from independently recovered 47599250351.
BASE_ANSWERS = "7d3fc3f8f62f48633b64ff683c5f91080dbeb2ca0422bd37acbda066aeb7ffde"


def authorize():
    env = os.environ
    code = store.code_revision()
    run = env["GITHUB_RUN_ID"]
    if (
        env["GITHUB_WORKFLOW_REF"] != f"{policy.REPOSITORY}/{WORKFLOW}@refs/heads/main"
        or env["GITHUB_WORKFLOW_SHA"] != code
        or env["GITHUB_SHA"] != code
        or not re.fullmatch("[1-9][0-9]*", run)
        or env["OPERATION"] not in ("activate", "restore")
    ):
        raise ValueError("Use the reviewed release workflow on main")
    decision = worker_recovery._pin(env["APPROVED_DECISION"])
    policy.check_main_revision(code)
    policy.check_approval(policy.environment_audit(), policy.api(f"/actions/runs/{run}/approvals"))
    return code, decision, storage.Usage.manual(env["CAPACITY"])


def baseline(decision, generation, manifest):
    """Public binding for the next worker. Never publish private component digests."""
    published_data._validate_pin(generation, manifest)
    if not re.fullmatch("daily-current-[a-f0-9]{24}", generation):
        raise ValueError("Only a live complete successor may be registered")
    return dict(
        production_writes=0,
        original_qualification=store.COMPLETE_QUALIFICATION,
        decision=worker_recovery._pin(decision),
        candidate=dict(candidate_generation=generation, reuse_manifest_sha256=manifest),
    )


def pointer(approved, stamp):
    target = approved["candidate"]
    if datetime.fromisoformat(stamp).utcoffset() is None:
        raise ValueError("Missing release timestamp")
    return dict(
        schema_version=1,
        generation_id=target["candidate_generation"],
        previous_generation_id=store.SEED,
        published_at=stamp,
        manifest_sha256=target["reuse_manifest_sha256"],
        receipt_sha256=store.sha(store.encode(approved)),
    )


def original(client):
    before = objects._read_r2_pointer(client, PUBLIC)
    if (
        before.fingerprint != store.sha(BASE)
        or before.generation_id != store.SEED
        or before.manifest_sha256 != BASE_PIN
        or store.sha(before.etag.encode()) != BASE_ETAG_SHA
    ):
        raise ValueError("Previous production generation, pointer bytes or ETag changed")
    return before


def _old_site(code):
    live_service.check_snapshot(code, store.SEED, BASE_PIN, BASE_ANSWERS, "2026-12-04")


def _base_files(client):
    paired = storage.PairedReads(client)
    prior = objects.verify_r2_candidate(paired, PUBLIC, store.SEED, BASE_PIN)
    paired.boundary()
    return prior


def restore(client, approved, *, attempted=None):
    """Only undo this first switch. Never move a later publisher's pointer."""
    current = client.get_object(Bucket=PUBLIC, Key=storage.POINTER)
    with closing(current["Body"]) as stream:
        raw = stream.read(4097)
    if not current.get("ETag") or len(raw) > 4096:
        raise ValueError("Unexpected active pointer")
    if raw != BASE:
        stamp = json.loads(raw)["published_at"]
        if raw != store.encode(pointer(approved, stamp)) or (
            attempted is not None and attempted != raw
        ):
            raise ValueError("Another generation is active. No rollback attempted.")
        _base_files(client)
        objects._write_r2_pointer_atomic(client, PUBLIC, BASE, expected_etag=current["ETag"])
    original(client)
    print("Previous database pointer and version verified.", flush=True)


def restore_and_verify(client, approved, *, code=None, attempted=None):
    # The pre-switch and live checks can use eight of ten searches. Restore
    # immediately. Only the four follow-up searches need a fresh rate window.
    next_window = time.monotonic() + QUERY_RATE_WINDOW_SECONDS + 1
    restore(client, approved, attempted=attempted)
    remaining = next_window - time.monotonic()
    if remaining > 0:
        print("Waiting for a fresh search window to verify restored answers.", flush=True)
        time.sleep(remaining)
    _old_site(code or live_service.status()["application_revision"])
    original(client)
    print("Verified the restored website and previous database.", flush=True)


def _switch(client, approved, code, etag, answers):
    candidate = pointer(approved, datetime.now(UTC).isoformat())
    payload = store.encode(candidate)
    generation = candidate["generation_id"]
    manifest = candidate["manifest_sha256"]
    print("Activating", generation, manifest, candidate["published_at"], flush=True)
    try:
        objects._write_r2_pointer_atomic(client, PUBLIC, payload, expected_etag=etag)
        after = objects._read_r2_pointer(client, PUBLIC)
        if after.fingerprint != store.sha(payload):
            raise ValueError("Activation readback failed")
        observed = {}
        report = live_service.verify(code, generation, manifest, answers, observation=observed)
        if not report["ok"] or not observed.get("served_at"):
            raise ValueError("Live production verification failed")
        if objects._read_r2_pointer(client, PUBLIC) != after:
            raise ValueError("Pointer changed during hosted checks")
    except BaseException:
        restore_and_verify(client, approved, code=code, attempted=payload)
        raise
    print("Verified live application", code, "through", observed["cutoff"], flush=True)
    return candidate


def _candidate(work, approved, pins, review):
    target = approved["candidate"]
    generation, manifest = target["candidate_generation"], target["reuse_manifest_sha256"]
    prepared = work / "preview"
    root = prepared / store.TREES / generation
    if (
        root.resolve() != root
        or store.digest(prepared / "qualification.json") != pins["qualification"]
        or review["candidate"] != target
    ):
        raise ValueError("Unexpected recovered generation")
    fresh = preview._release_guard(root, review)
    fresh()
    return generation, manifest, root, fresh


def stage(client, work, approved, code, pins, review, usage):
    """Finish all immutable writes and independent reassembly before deploying the app."""
    client.guard.allow_pointer = False
    generation, manifest, root, fresh = _candidate(work, approved, pins, review)
    candidate = store.check_tree(root, manifest)
    before = original(client)
    prior = _base_files(client)
    projection = preview._initial_storage(prior, candidate)
    if (
        projection["data_and_manifest_bytes"] != pins["max_bytes"]
        or projection["data_and_manifest_puts"] != pins["max_creates"]
    ):
        raise ValueError("Storage differs from the independently approved layout")

    def guard():
        usage.check()
        fresh()
        if original(client) != before:
            raise ValueError("Active pointer changed during staging")

    paired = storage.PairedReads(client)
    for request in preview._creations(paired, PUBLIC, root, manifest, prior, guard=guard):
        fresh()
        client.put_object(**request)
    paired.boundary()

    class Reads:
        get_object = client.get_object

    local, restored = published_data.materialize(
        work / "reassembled", pin=(generation, manifest), connect=Reads
    )
    if restored != generation:
        raise ValueError("Wrong generation on independent readback")
    probe = daily_probe.local_probe(local, generation, datetime.now(UTC), direct=True)
    samples = daily_probe.reference_samples(local / store.TREES / generation)
    if (
        not probe["monitor"]
        or not probe["ready"]
        or probe["missing_due_games"]
        or probe["answers"] != daily_probe.answer_hashes(samples)
    ):
        raise ValueError("Independent reassembly or API verification failed")
    answers = daily_probe.answer_fingerprint(probe["answers"])
    guard()
    store._write_once(
        work / "staged.json",
        store.encode(
            dict(code=code, approved=approved, answers=answers, predecessor=before.fingerprint)
        ),
    )
    print("Verified staged generation", generation, manifest, "with the old pointer intact.")


def wait_for_application(code):
    """Wait without storage credentials. A timeout leaves the predecessor live."""
    for attempt in range(31):
        try:
            observed = live_service.status()
        except (OSError, ValueError):
            observed = {}
        if observed.get("application_revision"):
            live_service.identity(observed, code, store.SEED, BASE_PIN)
            return
        if attempt < 30:
            time.sleep(30)
    raise ValueError("The approved application was not observed within the release window")


def activate(client, work, approved, code, pins, review, usage):
    """Recheck approval, remote bodies, freshness and live compatibility after deployment."""
    generation, manifest, root, fresh = _candidate(work, approved, pins, review)
    before = original(client)
    samples = daily_probe.reference_samples(root)
    answers = daily_probe.answer_fingerprint(daily_probe.answer_hashes(samples))
    expected = dict(code=code, approved=approved, answers=answers, predecessor=before.fingerprint)
    if (work / "staged.json").read_bytes() != store.encode(expected):
        raise ValueError("The independently verified staging record differs")
    live_service.identity(live_service.status(), code, store.SEED, BASE_PIN)
    paired = storage.PairedReads(client)
    objects.verify_r2_candidate(paired, PUBLIC, generation, manifest)
    paired.boundary()
    _old_site(code)
    usage.check()
    fresh()
    if original(client) != before:
        raise ValueError("Production changed during the deployment window")
    return _switch(client, approved, code, before.etag, answers)


def main():
    if sys.argv[1:] == ["wait"] and os.environ["OPERATION"] == "activate":
        return wait_for_application(store.code_revision())
    code, decision, usage = authorize()
    if sys.argv[1:] == ["check"]:
        return
    staging = sys.argv[1:] == ["stage"] and os.environ["OPERATION"] == "activate"
    if not staging and sys.argv[1:] != ["publish"]:
        raise ValueError("Unknown operation")
    work = Path(os.environ["RUNNER_TEMP"]) / "release"
    pins, review = release_bundle.load(work, decision)
    target = review["candidate"]
    approved = baseline(decision, target["candidate_generation"], target["reuse_manifest_sha256"])
    if (work / "reader").read_text() == store.sha(os.environ["STAGE_ACCESS_KEY_ID"].encode()):
        raise ValueError("Publication and recovery credentials must be separate")
    os.environ.pop("GH_TOKEN")
    with closing(storage.connect("STAGE", usage)) as client:
        try:
            if os.environ["OPERATION"] == "restore":
                restore_and_verify(client, approved)
            elif staging:
                stage(client, work, approved, code, pins, review, usage)
            else:
                activate(client, work, approved, code, pins, review, usage)
        finally:
            print(
                "R2 requests",
                dict(client.guard.counts),
                "bytes created or attempted",
                client.guard.transferred,
            )


if __name__ == "__main__":
    main()
