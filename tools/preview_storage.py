"""Prove the initial preview layout and Vercel reads offline, with no live target.

    python -m tools.preview_storage --held /tmp/held --candidate /tmp/product/clocks

The candidate already authenticates the physical key of every file. Rebasing it
on the held manifest would change that identity and lose intermediate origins.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from http.client import HTTPResponse
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from nbatools.data import data_source
from nbatools.data.candidate_preview import MANIFEST_ENV
from nbatools.data.generation_manifest import MANIFEST_PATH
from nbatools.http.query_feedback import feedback_persistence_gate
from nbatools.operations.readiness import replay_time
from nbatools.pipeline import generation_publication as objects
from tools import daily_handoff, daily_probe, daily_store
from tools.cloud_backup import inventory, restore_backup
from tools.daily_publication import _DrillBucket
from tools.r2_publication import REGISTRY, bucket_budget
from tools.rebuild_candidate import _initial_storage

CLOCKS_QUALIFICATION = daily_store.COMPLETE_QUALIFICATION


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
        bucket_budget(
            self,
            "isolated",
            daily_store.read(REGISTRY),
            dict(
                file_count=len(entries),
                total_bytes=sum(item.size_bytes for item in entries.values()),
            ),
            candidate_write_bytes=projection["data_and_manifest_bytes"],
        )
        additions = defaultdict(set)
        self.approved = {f"generations/{root.name}/{MANIFEST_PATH}"}
        for path, entry in entries.items():
            key = entry.object_key(root.name, path)
            self.approved.add(key)
            if key not in self.paths:
                additions[entry.storage_generation or root.name].add(path)
        # Stage each missing physical origin, without copying earlier manifests.
        # Write the exact qualified manifest last, under its own generation.
        for origin, names in additions.items():
            skip = (entries.keys() - names) | {MANIFEST_PATH}
            objects._publish_r2_files(self, "isolated", root, origin, reused_paths=skip)
        objects._publish_r2_files(self, "isolated", root, root.name, reused_paths=set(entries))
        objects.verify_r2_candidate(self, "isolated", root.name, pin)
        return projection

    def read(self, *, Bucket, Key):
        if Key not in self.approved:
            raise ValueError("Object is outside the pinned preview")
        return self.get_object(Bucket=Bucket, Key=Key)


def _request(method, path, *, json):
    """Run the native serverless handler with in-memory HTTP streams."""
    from api import freshness, health, readiness, structured_query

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
        proof = _review(source, base, root, target, now)
        if proof["vercel_probe"]["answers"] != receipt["reference_answers"]:
            raise ValueError("Preview answers differ from the verified worker")
        # No registration, upload or change to the original worker. The decision
        # must bind this digest independently before it can seed a new scheduler.
        path = prepare / "qualification.json"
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
