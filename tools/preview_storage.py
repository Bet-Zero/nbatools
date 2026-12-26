"""Prove the initial preview layout and Vercel reads offline, with no live target.

    python -m tools.preview_storage --held /tmp/held --candidate /tmp/product/clocks

The candidate already authenticates the physical key of every file. Rebasing it
on the held manifest would change that identity and lose intermediate origins.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from datetime import UTC, datetime, timedelta
from http.client import HTTPResponse
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from nbatools.data import data_source
from nbatools.data.candidate_preview import MANIFEST_ENV
from nbatools.data.generation_manifest import MANIFEST_PATH, GenerationFile
from nbatools.http.query_feedback import feedback_persistence_gate
from nbatools.operations.daily_evidence import SLICE
from nbatools.operations.readiness import replay_time
from nbatools.pipeline import generation_publication as objects
from tools import daily_handoff, daily_probe, daily_store
from tools.cloud_backup import inventory, restore_backup
from tools.daily_data_trial import EASTERN, read_table, unfinished_before
from tools.daily_publication import _DrillBucket
from tools.r2_publication import REGISTRY, bucket_budget
from tools.rebuild_candidate import _initial_storage

CLOCKS_QUALIFICATION = daily_store.COMPLETE_QUALIFICATION


def _creations(reader, bucket, root, pin, prior, *, guard):
    """Yield only missing creates, in manifest order. Caller owns authorization and writes."""
    candidate = daily_store.check_tree(root, pin)
    entries = inventory(candidate)
    projection = _initial_storage(prior, candidate)
    bucket_budget(
        reader,
        bucket,
        daily_store.read(REGISTRY),
        dict(
            file_count=len(entries), total_bytes=sum(item.size_bytes for item in entries.values())
        ),
        candidate_write_bytes=projection["data_and_manifest_bytes"],
    )
    held = {
        entry.object_key(prior["generation_id"], key) for key, entry in inventory(prior).items()
    }
    files = {
        entry.object_key(root.name, name): (root / name, entry)
        for name, entry in entries.items()
        if entry.object_key(root.name, name) not in held
    }
    last = f"generations/{root.name}/{MANIFEST_PATH}"
    manifest = root / MANIFEST_PATH
    files[last] = manifest, GenerationFile(manifest.stat().st_size, pin)
    if (
        len(files) != projection["data_and_manifest_puts"]
        or sum(item.size_bytes for _, item in files.values())
        != projection["data_and_manifest_bytes"]
    ):
        raise ValueError("Preview objects differ from the qualified projection")

    # A partial retry may already have objects outside the held generation.
    # Reject even a matching metadata tag over different bytes before any create.
    missing = []
    for key, (_, item) in files.items():
        if objects._head_r2_object(reader, bucket, key) is None:
            missing.append(key)
        else:
            objects._verify_object_body(reader, bucket, key, item)
    if missing and last not in missing:
        raise ValueError("Existing preview manifest refers to missing immutable objects")
    guard()
    for key in missing:
        if key == last:
            objects.verify_r2_generation_bodies(reader, bucket, root.name, candidate)
            guard()
        path, item = files[key]
        if path.is_symlink() or daily_store.digest(path) != item.sha256:
            raise ValueError("Changed local preview object")
        with path.open("rb") as stream:
            yield dict(
                Bucket=bucket,
                Key=key,
                Body=stream,
                ContentLength=item.size_bytes,
                Metadata={objects.SHA256_METADATA_KEY: item.sha256},
                IfNoneMatch="*",
            )
    objects.verify_r2_candidate(reader, bucket, root.name, pin)
    guard()


def _release_guard(root, review):
    """A previously complete slate can become incomplete before the 24-hour limit."""
    checked = datetime.fromisoformat(review["observed_at"])
    as_of = datetime.fromisoformat(review["schedule_as_of"])
    schedule = read_table(root / SLICE, "schedule")

    def fresh():
        now = datetime.now(UTC)
        if not as_of <= checked <= now <= as_of + timedelta(hours=24):
            raise ValueError("Refresh and qualify again before staging a stale preview")
        if not unfinished_before(schedule, now.astimezone(EASTERN).date()).empty:
            raise ValueError("Incomplete prior-day slate. Refresh and qualify again.")

    return fresh


def _checked_preview(prepared, qualification):
    daily_store._local(prepared)
    path = prepared / "qualification.json"
    if path.is_symlink() or daily_store.digest(path) != qualification:
        raise ValueError("Prepared preview differs from the independently reviewed qualification")
    review = daily_store.read(path)
    target = review["candidate"]
    generation = data_source.validate_data_generation_id(target["candidate_generation"])
    pin = target["reuse_manifest_sha256"]
    root = prepared / daily_store.TREES / generation
    if (
        not generation.startswith("daily-current-")
        or review.get("worker_code") != daily_store.code_revision()
        or review["original_qualification"] != CLOCKS_QUALIFICATION
        or review["production_writes"] != 0
        or root.resolve() != root
    ):
        raise ValueError("Expected a privately prepared current successor")
    candidate = daily_store.check_tree(root, pin)
    fresh = _release_guard(root, review)
    fresh()
    probe = daily_probe.local_probe(prepared, generation, datetime.now(UTC), direct=True)
    if not probe["monitor"] or not probe["ready"] or probe["missing_due_games"]:
        raise ValueError("Prepared preview no longer passes the live schedule check")
    fresh()
    return root, pin, candidate, fresh


def verify_deployment_pins(prepared, qualification, generation, manifest):
    """Recheck the authorized pairing locally just before the one preview deployment."""
    root, pin, _, _ = _checked_preview(prepared, qualification)
    if (root.name, pin) != (generation, manifest):
        raise ValueError("Deployment pins differ from the reviewed preview")


def reviewed_creates(reader, bucket, prepared, *, qualification, max_bytes, max_creates):
    """Read-only adapter for a separately protected caller. No credentials or writer here.

    Supply the independent decision and a no-retry reader after the account checks.
    Consume each stream synchronously and exhaust the iterator for final verification.
    """
    if bucket not in ("isolated", "nbatools-data") or any(
        type(limit) is not int or limit < 1 for limit in (max_bytes, max_creates)
    ):
        raise ValueError("Expected the reviewed private bucket and explicit operation limits")
    root, pin, candidate, fresh = _checked_preview(prepared, qualification)
    generation = root.name
    seed = daily_store.SEED
    base_pin = daily_store.read(REGISTRY)["qualified_backups"][seed]
    start = objects._candidate_base(reader, bucket, generation, seed, base_pin)

    def guard():
        fresh()
        if objects._read_r2_pointer(reader, bucket) != start:
            raise ValueError("Active release changed during preview preparation")

    prior = objects.verify_r2_candidate(reader, bucket, seed, base_pin)
    projection = _initial_storage(prior, candidate)
    if (
        projection["data_and_manifest_bytes"] > max_bytes
        or projection["data_and_manifest_puts"] > max_creates
    ):
        raise ValueError("Preview exceeds the approved allowance")
    guard()
    for request in _creations(reader, bucket, root, pin, prior, guard=guard):
        fresh()
        yield request
    fresh()


class _Preview(_DrillBucket):
    """An isolated bucket with the held objects and no access to its pointer."""

    def _header(self, Bucket, Key):
        if Bucket != "isolated" or not Key.startswith("generations/"):
            raise ValueError("Preview cannot read an active pointer")
        return super()._header(Bucket, Key)

    def put_object(self, **request):
        if request.get("IfNoneMatch") != "*" or request["Key"] not in self.approved:
            raise ValueError("Preview permits only immutable candidate objects")
        return super().put_object(**request)

    def stage(self, root, pin, prior):
        candidate = daily_store.check_tree(root, pin)
        entries = inventory(candidate)
        projection = _initial_storage(prior, candidate)
        self.approved = {f"generations/{root.name}/{MANIFEST_PATH}"}
        for path, entry in entries.items():
            self.approved.add(entry.object_key(root.name, path))
        for request in _creations(self, "isolated", root, pin, prior, guard=lambda: None):
            self.put_object(**request)
        return projection

    def read(self, *, Bucket, Key):
        if Key not in self.approved:
            raise ValueError("Object is outside the pinned preview")
        return self.get_object(Bucket=Bucket, Key=Key)


def _request(method, path, *, json):
    """Run the native serverless handler with in-memory HTTP streams."""
    from api import freshness, readiness, structured_query
    from api.web import health

    routes = {
        "/health": health,
        "/freshness": freshness,
        "/readiness": readiness,
        "/structured-query": structured_query,
    }
    raw = daily_store.encode(json) if json is not None else b""
    headers = (
        f"{method} {path} HTTP/1.0\r\nHost: isolated.invalid\r\n"
        f"Content-Type: application/json\r\nContent-Length: {len(raw)}\r\n\r\n"
    )
    output = BytesIO()
    stream = SimpleNamespace(
        makefile=lambda *_: BytesIO(headers.encode() + raw),
        sendall=output.write,
        settimeout=lambda _: None,
    )
    routes[path].handler(stream, ("127.0.0.1", 0), None)
    output.seek(0)
    with HTTPResponse(SimpleNamespace(makefile=lambda *_: output)) as response:
        response.begin()
        return SimpleNamespace(
            status_code=response.status, headers=response.headers, content=response.read()
        )


def _serve(client, root, pin, checked):
    env = {
        "VERCEL": "1",
        "VERCEL_ENV": "preview",
        "DATA_SOURCE": "r2",
        data_source.DATA_GENERATION_ENV: root.name,
        MANIFEST_ENV: pin,
        "QUERY_FEEDBACK_STORE": "r2",
    }
    config = data_source.R2Config("offline", "", "", "isolated")
    reader = SimpleNamespace(get_object=client.read)
    data_source.reset_data_source_cache()
    try:
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(data_source, "load_r2_config", return_value=config),
            patch.object(data_source, "create_r2_client", return_value=reader),
            replay_time(checked),
        ):
            if feedback_persistence_gate(env_file=None).enabled:
                raise ValueError("Preview feedback must be disabled")
            result = daily_probe._exercise(
                SimpleNamespace(request=_request),
                root.name,
                checked,
                daily_probe.reference_samples(root),
            )
            if not result["monitor"] or data_source.current_data_manifest_sha256() != pin:
                raise ValueError("Preview did not serve the exact qualified snapshot")
            return result
    finally:
        data_source.reset_data_source_cache()


def _review(source, base, root, target, checked):
    pin = target["manifest_sha256"]
    client = _Preview(source, base)
    prior = objects.verify_r2_candidate(client, "isolated", source.name, base["manifest_sha256"])
    projection = client.stage(root, pin, prior)
    staging = Counter(client.calls)
    if (
        staging["immutable_put"] != projection["data_and_manifest_puts"]
        or client.immutable_bytes != projection["data_and_manifest_bytes"]
        or staging["pointer_put"]
    ):
        raise ValueError("Isolated writes differ from the approved physical layout")
    start = len(client.calls)
    probe = _serve(client, root, pin, checked)
    if set(client.calls[start:]) != {"get"}:
        raise ValueError("Expected only authenticated preview reads")
    return dict(
        target="isolated",
        replay=True,
        storage=projection,
        staged_and_verified=dict(staging),
        manifest_sha256=pin,
        vercel_probe=probe,
        preview_gets=len(client.calls) - start,
        feedback_enabled=False,
        production_writes=0,
    )


def _first_release(store, code, now):
    """Follow the already verified chain. No replay may enter a first release."""
    pointer, receipt, authority = daily_store.verified_state(store, code)
    if receipt is None or authority is None:
        raise ValueError("A renewed first release needs a fully verified daily successor")
    link = receipt
    while True:
        if (
            link["replay"] is not False
            or link.get("simulated", False) is not False
            or link["observation"].get("capture_mode") != "live"
            or link["target"] != "isolated"
        ):
            raise ValueError("Only live source observations from isolated workers may qualify")
        key = link["base_receipt_sha256"]
        if key == CLOCKS_QUALIFICATION:
            break
        if key in daily_store.QUALIFIED or key == daily_store.SEED_RECEIPT:
            raise ValueError("Daily chain did not start at the complete qualification")
        link = daily_store.read(store / "receipts" / f"{key}.json")
    observed = receipt["observation"]
    as_of = datetime.fromisoformat(observed["sources"]["schedule"]["source_as_of"])
    if not datetime.fromisoformat(pointer["published_at"]) <= now <= as_of + timedelta(hours=24):
        raise ValueError("First release requires a fresh schedule and current worker")
    review = dict(
        schema_version=1,
        production_writes=0,
        original_qualification=CLOCKS_QUALIFICATION,
        worker_code=code,
        daily_receipt_sha256=pointer["receipt_sha256"],
        input_sha256=authority.sources_sha256,
        archive_sha256=authority.archive_sha256,
        observed_at=receipt["checked_at"],
        schedule_as_of=as_of.isoformat(),
        candidate=dict(
            candidate_generation=pointer["generation_id"],
            reuse_manifest_sha256=pointer["manifest_sha256"],
        ),
    )
    return pointer, receipt, review


def rehearse(held: Path, candidate: Path, *, prepare: Path | None = None):
    """Rehearse the frozen candidate or prepare its fresh successor for one owner decision."""
    for path in (held, candidate):
        daily_store._local(path)
    base = daily_store.previous_pointer(held, {"base_receipt_sha256": daily_store.SEED_RECEIPT})
    source = held / daily_store.TREES / base["generation_id"]
    if prepare is None:
        target = daily_store.previous_pointer(
            candidate, {"base_receipt_sha256": CLOCKS_QUALIFICATION}
        )
        root = candidate / daily_store.TREES / target["generation_id"]
        return _review(source, base, root, target, datetime.fromisoformat(target["published_at"]))
    for path in (candidate, held):
        daily_handoff._separate(path, prepare)
    with daily_store.exclusive(candidate) as code:
        now = datetime.now(UTC)
        target, receipt, review = _first_release(candidate, code, now)
        generation = target["generation_id"]
        prepare.mkdir(mode=0o700)
        root = prepare / daily_store.TREES / generation
        backup = candidate / "backups" / generation / "generation.zip"
        restore_backup(backup, receipt["backup"], root)
        fresh = _release_guard(root, review)
        fresh()
        proof = _review(source, base, root, target, now)
        if proof["vercel_probe"]["answers"] != receipt["reference_answers"]:
            raise ValueError("Preview answers differ from the verified worker")
        # No registration, upload or change to the original worker. The decision
        # must bind this digest independently before it can seed a new scheduler.
        path = prepare / "qualification.json"
        fresh()
        daily_store._write_once(path, daily_store.encode(review))
        return dict(
            proof,
            qualification_sha256=daily_store.digest(path),
            observed_at=review["observed_at"],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--held", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument(
        "--prepare", type=Path, help="Restore a fresh live successor to a new private review root"
    )
    print(json.dumps(rehearse(**vars(parser.parse_args())), indent=2, sort_keys=True))
