"""Apply a verified transition to a rehearsal or a protected scheduled client.

The CLI has no writer. A live call also needs the scoped client, independently
verified pins, a durable journal and the probe of the actual serving application.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import asdict
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from nbatools.data.generation_manifest import MANIFEST_PATH, manifest_bytes
from nbatools.operations.daily_evidence import SWITCH, DailyAuthority, sha, verify_daily_receipt
from nbatools.operations.recovery_drill import _InMemoryR2Client
from nbatools.pipeline import generation_publication as objects
from nbatools.pipeline.generation_publication import (
    GenerationConflictError,
    GenerationPublicationError,
    GenerationValidationError,
)
from nbatools.pipeline.local_snapshot import check_tree
from tools import daily_store as store
from tools import worker_recovery
from tools.cloud_backup import inventory
from tools.r2_publication import REGISTRY, bucket_budget

# The default and CLI remain unbound. Only the admitted client can use the real bucket.
SCHEDULED_BUCKET = None
_active = ContextVar("scheduled_publisher", default=None)


@contextmanager
def scheduled_client(client):
    from tools.operations_storage import PUBLIC, BoundedClient

    if (
        _active.get() is not None
        or not isinstance(client, BoundedClient)
        or client.guard.bucket != PUBLIC
        or client.guard.role != "DAILY"
        or not client.guard.can_write
        or not client.guard.usage.check()
    ):
        raise GenerationPublicationError("Expected the guarded daily publisher")
    token = _active.set(client)
    try:
        yield
    finally:
        _active.reset(token)


def admits(client, bucket):
    return bool(
        client is not None
        and bucket
        and (
            bucket == SCHEDULED_BUCKET
            or (_active.get() is client and bucket == client.guard.bucket)
        )
    )


def _authorize(client, bucket, receipt, authority):
    if client is None or (bucket != "isolated" and not admits(client, bucket)):
        raise GenerationPublicationError("Remote daily publication is disabled")
    generation = verify_daily_receipt(receipt, authority, rehearsal=True)
    if not re.fullmatch(r"daily-current-[0-9a-f]{24}", generation):
        raise GenerationValidationError("Only fully qualified daily updates are eligible")
    if bucket != "isolated" and (
        receipt.get("replay") is not False
        or receipt.get("simulated", False) is not False
        or receipt.get("observation", {}).get("capture_mode") != "live"
        or not re.fullmatch(r"[1-9][0-9]*", receipt.get("workflow_run_id", ""))
    ):
        raise GenerationValidationError("Scheduled publication requires a fresh protected run")
    return generation


def _base(payload, receipt, authority):
    old = json.loads(payload)
    expected = receipt["verified_pointer"].keys()
    if (
        not isinstance(old, dict)
        or old.keys() - {"receipt_sha256"} != expected
        or type(old["schema_version"]) is not int
        or old["schema_version"] != 1
        or old["generation_id"] != authority.base_generation
        or old["manifest_sha256"] != authority.base_manifest_sha256
        or datetime.fromisoformat(old["published_at"])
        > datetime.fromisoformat(receipt["checked_at"])
        or (
            ("receipt_sha256" in old or authority.base_generation.startswith("daily-current-"))
            and old.get("receipt_sha256") != authority.base_receipt_sha256
        )
    ):
        raise GenerationConflictError("Active pointer differs from the verified predecessor")
    objects._parse_pointer(payload, fingerprint=sha(payload))


def _expect(client, bucket, payload):
    current = objects._read_r2_pointer(client, bucket)
    if current.fingerprint != sha(payload):
        raise GenerationConflictError("Switched pointer changed or readback failed")
    return current.etag


def _archive(backup, receipt, authority):
    saved = store.verify_archive(
        backup, receipt["generation_id"], authority.prepared_manifest_sha256
    )
    if store.encode(saved) != store.encode(receipt["backup"]) or store.archive_pins(
        backup / "generation.zip"
    ) != (authority.prepared_manifest_sha256, authority.answers_sha256):
        raise GenerationValidationError("Independent backup differs from the verified proposal")


def _protected(path):
    store._local(path)
    if path.exists() and any(child.is_symlink() for child in path.iterdir()):
        raise ValueError("Publication files cannot be symbolic links")


class _Changes:
    """Admit only the reviewed bytes to the existing immutable upload adapter."""

    def __init__(self, client, bucket, manifest, entries):
        self.client = client
        self.bucket = bucket
        self.count = 0
        prefix = f"generations/{manifest['generation_id']}/"
        self.allowed = {
            prefix + key: (entry.size_bytes, entry.sha256)
            for key, entry in entries.items()
            if entry.storage_generation is None
        }
        raw = manifest_bytes(manifest)
        self.allowed[prefix + MANIFEST_PATH] = (len(raw), sha(raw))

    def head_object(self, **request):
        return self.client.head_object(**request)

    def put_object(self, **request):
        expected = self.allowed.get(request["Key"])
        if (
            request["Bucket"] != self.bucket
            or request.get("IfNoneMatch") != "*"
            or expected is None
            or (request["ContentLength"], request["Metadata"][objects.SHA256_METADATA_KEY])
            != expected
        ):
            raise GenerationValidationError("Object outside the approved daily changes")
        body = request["Body"].read(expected[0] + 1)
        if (len(body), sha(body)) != expected:
            raise GenerationValidationError("Object changed during staging")
        request["Body"] = body
        response = self.client.put_object(**request)
        self.count += 1
        return response


def _verified_remote(client, bucket, generation, manifest):
    if _active.get() is not client:
        return objects.verify_r2_candidate(client, bucket, generation, manifest)
    from tools.operations_storage import PairedReads

    pair = PairedReads(client)
    checked = objects.verify_r2_candidate(pair, bucket, generation, manifest)
    pair.boundary()
    return checked


def _stage(client, bucket, stage, receipt, authority):
    generation = receipt["generation_id"]
    manifest = check_tree(stage, authority.prepared_manifest_sha256, generation)
    entries = inventory(manifest)
    delta = _Changes(client, bucket, manifest, entries)
    usage = bucket_budget(
        client,
        bucket,
        store.read(REGISTRY),
        dict(
            file_count=len(entries), total_bytes=sum(item.size_bytes for item in entries.values())
        ),
        candidate_write_bytes=sum(size for size, _ in delta.allowed.values()),
    )
    if not usage["inventory_list_requests"] or not usage["current_bytes"]:
        raise GenerationValidationError("Missing object-store inventory")
    # Validate every predecessor body, including all borrowed origins, before writes.
    _verified_remote(client, bucket, authority.base_generation, authority.base_manifest_sha256)
    reused = {name for name, item in entries.items() if item.storage_generation is not None}
    objects._publish_r2_files(delta, bucket, stage, generation, reused_paths=reused)
    _verified_remote(client, bucket, generation, authority.prepared_manifest_sha256)
    return delta.count


def _pending(intent):
    return store.encode(dict(intent["pointer"], pending_publication=sha(store.encode(intent))))


def _save(path, value):
    objects._write_local_pointer_atomic(path, store.encode(value), expected_fingerprint=None)
    worker_recovery.flush()


def _decision(journal, intent, state):
    result = dict(
        generation_id=intent["generation_id"] if state == "verified" else intent["base_generation"],
        state=state,
        intent_sha256=sha(store.encode(intent)),
    )
    _save(journal / "result.json", result)
    return result


def _recover(client, bucket, journal, receipt, authority):
    intent = store.read(journal / "intent.json")
    if (
        intent["bucket"] != bucket
        or intent["authority_sha256"] != sha(store.encode(asdict(authority)))
        or intent["proposal_sha256"] != sha(store.encode(receipt))
        or intent["generation_id"] != receipt["generation_id"]
        or intent["base_generation"] != authority.base_generation
    ):
        raise GenerationConflictError("Interrupted switch does not match the independent pins")
    prior = intent["prior"].encode()
    _base(prior, receipt, authority)
    active = objects._read_r2_pointer(client, bucket)
    if active.fingerprint == sha(_pending(intent)):
        _verified_remote(client, bucket, authority.base_generation, authority.base_manifest_sha256)
        objects._write_r2_pointer_atomic(client, bucket, prior, expected_etag=active.etag)
        _expect(client, bucket, prior)
    elif active.fingerprint != sha(prior):
        # The final PUT can succeed even if the response is lost. Never reverse a
        # verified switch or overwrite another writer's pointer.
        path = journal / "receipt.json"
        if not path.exists():
            raise GenerationConflictError("Another active pointer prevents recovery")
        saved = store.read(path)
        verify_daily_receipt(saved, authority, rehearsal=bucket == "isolated")
        _expect(client, bucket, store.encode(store.publication_pointer(saved)))
        return _decision(journal, intent, "verified")
    return _decision(journal, intent, "restored")


def recover(client, bucket, *, journal: Path, receipt: dict, authority: DailyAuthority):
    """Resolve one interrupted transaction from its original independent inputs."""
    _authorize(client, bucket, receipt, authority)
    _protected(journal)
    with objects._local_pointer_lock(journal / "transaction"):
        if (journal / "result.json").exists():
            raise GenerationConflictError("This switch is already resolved")
        return _recover(client, bucket, journal, receipt, authority)


def publish(
    client,
    bucket,
    *,
    stage: Path,
    receipt: dict,
    authority: DailyAuthority,
    backup: Path,
    probe,
    journal: Path,
    site=None,
):
    """Verify, switch, probe and finalize a daily candidate with independent recovery.

    Use a fresh private journal directory per attempt. The backup directory holds
    generation.zip and backup-receipt.json. Its sibling named after the predecessor
    holds that version's backup. The callback probes the selected generation via
    the active pointer and returns the same health and answer fields as daily_probe.
    """
    receipt = json.loads(store.encode(receipt))
    generation = _authorize(client, bucket, receipt, authority)
    if _active.get() is client and site is None:
        raise GenerationPublicationError("Missing approved website")
    for path in (stage, backup, journal):
        _protected(path)
    previous = backup.parent / authority.base_generation
    if any(journal.is_relative_to(folder) for folder in (stage, backup, previous)):
        raise ValueError("Journal must be separate from the staged tree and backup")
    journal.mkdir(parents=True, mode=0o700, exist_ok=True)
    with objects._local_pointer_lock(journal / "transaction"):
        if any((journal / f"{name}.json").exists() for name in ("intent", "receipt", "result")):
            raise GenerationConflictError("Use a fresh journal or recover the interrupted switch")
        prior = client.get_object(Bucket=bucket, Key=objects.ACTIVE_GENERATION_PATH.as_posix())
        with closing(prior["Body"]) as stream:
            raw = stream.read(4097)
        if len(raw) > 4096 or not prior.get("ETag"):
            raise GenerationValidationError("Invalid predecessor pointer or missing ETag")
        _base(raw, receipt, authority)
        _protected(previous)
        store.verify_archive(previous, authority.base_generation, authority.base_manifest_sha256)
        _archive(backup, receipt, authority)
        isolated = bucket == "isolated"
        pointer = dict(receipt["verified_pointer"])
        if not isolated:
            # Check again after staging. Recovery of an existing intent is still
            # possible after expiry, but a fresh upload cannot start then.
            pointer["published_at"] = datetime.now(UTC).isoformat()
            verify_daily_receipt(dict(receipt, verified_pointer=pointer), authority, rehearsal=True)
        puts = _stage(client, bucket, stage, receipt, authority)
        if site is not None:
            site.reconfirm()
        if _expect(client, bucket, raw) != prior["ETag"]:
            raise GenerationConflictError("Predecessor changed during staging")
        if not isolated:
            pointer["published_at"] = datetime.now(UTC).isoformat()
            verify_daily_receipt(dict(receipt, verified_pointer=pointer), authority, rehearsal=True)
        intent = dict(
            generation_id=generation,
            base_generation=authority.base_generation,
            authority_sha256=sha(store.encode(asdict(authority))),
            proposal_sha256=sha(store.encode(receipt)),
            nonce=uuid4().hex,
            bucket=bucket,
            prior=raw.decode(),
            pointer=pointer,
            immutable_puts=puts,
        )
        _save(journal / "intent.json", intent)
        pending = _pending(intent)
        try:
            if _active.get() is client:
                client.guard.usage.check()
            if site is not None:
                site.check(authority.base_generation, authority.base_manifest_sha256)
            objects._write_r2_pointer_atomic(client, bucket, pending, expected_etag=prior["ETag"])
            etag = _expect(client, bucket, pending)
            observed = probe(generation)
            if not isolated:
                observed = dict(observed)
                served_at = observed.pop("served_at")
            if store.encode(observed) != store.encode(receipt["candidate_probe"]):
                raise GenerationValidationError("Served probe differs from the verified candidate")
            _archive(backup, receipt, authority)
            final = dict(receipt, verified_pointer=pointer, served_probe=observed)
            if not isolated:
                final.update(
                    publication_state=SWITCH,
                    target="r2",
                    production_writes=puts + 2,
                    hosted_observed_at=served_at,
                )
            verify_daily_receipt(final, authority, rehearsal=isolated)
            _save(journal / "receipt.json", final)
            payload = store.encode(store.publication_pointer(final))
            if site is not None:
                site.check(generation, authority.prepared_manifest_sha256)
            objects._write_r2_pointer_atomic(client, bucket, payload, expected_etag=etag)
            _expect(client, bucket, payload)
        except BaseException as error:
            outcome = _recover(client, bucket, journal, receipt, authority)
            if outcome["state"] == "verified" and isinstance(error, Exception):
                return store.read(journal / "receipt.json")
            raise
        _decision(journal, intent, "verified")
        return final


class _DrillBucket(_InMemoryR2Client):
    """Reuse the recovery drill's conditional API. Borrow parent files read-only."""

    def __init__(self, parent, pointer):
        super().__init__()
        manifest = check_tree(parent, pointer["manifest_sha256"])
        self.paths = {
            item.object_key(parent.name, key): (parent / key, item.sha256)
            for key, item in inventory(manifest).items()
        }
        self.paths[f"generations/{parent.name}/{MANIFEST_PATH}"] = (
            parent / MANIFEST_PATH,
            pointer["manifest_sha256"],
        )
        self.objects[objects.ACTIVE_GENERATION_PATH.as_posix()] = store.encode(pointer)
        self.calls = []
        self.immutable_bytes = 0

    def _header(self, Bucket, Key):
        if Key in self.paths:
            path, digest = self.paths[Key]
            return dict(
                ContentLength=path.stat().st_size, Metadata={objects.SHA256_METADATA_KEY: digest}
            )
        return super().head_object(Bucket=Bucket, Key=Key)

    def head_object(self, *, Bucket, Key):
        self.calls.append("head")
        return self._header(Bucket, Key)

    def get_object(self, *, Bucket, Key):
        self.calls.append("get")
        header = self._header(Bucket, Key)
        raw = self.paths[Key][0].read_bytes() if Key in self.paths else self.objects[Key]
        return dict(header, Body=BytesIO(raw))

    def get_paginator(self, name):
        if name != "list_objects_v2":
            raise ValueError("Unexpected drill operation")
        return self

    def paginate(self, *, Bucket):
        sizes = [path.stat().st_size for path, _ in self.paths.values()]
        sizes += [len(raw) for raw in self.objects.values()]
        for start in range(0, len(sizes), 1000):
            self.calls.append("list")
            yield dict(Contents=[dict(Size=n) for n in sizes[start : start + 1000]])

    def put_object(self, **request):
        key = request["Key"]
        if key in self.paths or request["Bucket"] != "isolated":
            raise GenerationConflictError("Attempt to replace a protected object")
        response = super().put_object(**request)
        if key == objects.ACTIVE_GENERATION_PATH.as_posix():
            self.calls.append("pointer_put")
        else:
            self.calls.append("immutable_put")
            self.immutable_bytes += len(self.objects[key])
        return response

    def serve(self, root, stamp, cache):
        """Exercise the actual R2 reader, runtime pointer selection and HTTP answers offline."""
        from fastapi.testclient import TestClient

        from nbatools.data import data_source
        from nbatools.http.api import app
        from nbatools.operations.readiness import replay_time
        from tools import daily_probe

        expected = daily_probe.reference_samples(root)
        checked = datetime.fromisoformat(stamp)
        reader = SimpleNamespace(get_object=self.get_object, head_object=self.head_object)
        config = data_source.R2Config("offline", "", "", "isolated")
        env = {"DATA_SOURCE": "r2", data_source.R2_CACHE_DIR_ENV: str(cache)}
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(data_source, "load_r2_config", return_value=config),
            patch.object(data_source, "create_r2_client", return_value=reader),
            replay_time(checked),
            TestClient(app) as api,
        ):
            return daily_probe._exercise(api, root.name, checked, expected)


def rehearse_switch(store: Path, receipt: dict, authority: DailyAuthority, work: Path):
    """Exercise failure, recovery and retry in one isolated process with a shared reader."""
    from nbatools.data.data_source import reset_data_source_cache
    from tools import daily_store

    for path in (store, work):
        daily_store._local(path)
    generation = verify_daily_receipt(receipt, authority, rehearsal=True)
    final = daily_store.publication_pointer(receipt)
    if store in work.parents or (store / daily_store.POINTER).read_bytes() != daily_store.encode(
        final
    ):
        raise ValueError("Expected a verified local head and separate new drill directory")
    work.mkdir(mode=0o700)
    previous = daily_store.previous_pointer(store, receipt)
    parent = store / daily_store.TREES / previous["generation_id"]
    stage = store / daily_store.TREES / generation
    client = _DrillBucket(parent, previous)
    key = objects.ACTIVE_GENERATION_PATH.as_posix()
    old = client.objects[key]
    cache = work / "cache"
    options = dict(
        stage=stage, receipt=receipt, authority=authority, backup=store / "backups" / generation
    )

    def probe(selected):
        return client.serve(store / daily_store.TREES / selected, receipt["checked_at"], cache)

    class InterruptedAfterSwitch(Exception):
        pass

    def interrupt(selected):
        if probe(selected) != receipt["candidate_probe"]:
            raise ValueError("Pending object-store answers differ from the candidate")
        raise InterruptedAfterSwitch

    reset_data_source_cache()
    try:
        before = client.serve(parent, previous["published_at"], cache)
        start = len(client.calls)
        try:
            publish(client, "isolated", **options, probe=interrupt, journal=work / "failure")
        except InterruptedAfterSwitch:
            pass
        else:
            raise ValueError("Failed service probe did not stop publication")
        if (
            client.objects[key] != old
            or client.serve(parent, previous["published_at"], cache) != before
        ):
            raise ValueError("Failed object switch did not restore the exact prior service")
        retry = len(client.calls)
        saved = publish(client, "isolated", **options, probe=probe, journal=work / "retry")
        if (
            saved != receipt
            or client.objects[key] != daily_store.encode(final)
            or probe(generation) != receipt["served_probe"]
            or "immutable_put" in client.calls[retry:]
        ):
            raise ValueError("Retry changed immutable objects or failed the active reader check")
        return dict(
            state="verified",
            target="isolated",
            production_writes=0,
            replay=True,
            generation=generation,
            restored_generation=parent.name,
            restored_answers=before["answers"],
            served_answers=saved["served_probe"]["answers"],
            immutable_bytes=client.immutable_bytes,
            failed_switch_and_recovery=dict(Counter(client.calls[start:retry])),
            retry_and_readback=dict(Counter(client.calls[retry:])),
        )
    finally:
        reset_data_source_cache()
