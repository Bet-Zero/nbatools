"""One protected, immutable recovery batch. No activation, public keys or worker head."""

import json
import re
import zipfile
from collections import Counter
from contextlib import closing
from urllib.parse import parse_qs, urlsplit

from nbatools.data.data_source import create_r2_client
from tools import daily_handoff
from tools import daily_store as store
from tools import preview_stage as stage
from tools import worker_recovery as backup

SEED = "clocks-92425ddae92e39a0e060630d"
HISTORY = "daily-current-ac1a0b0426d84a5f63b445b2"
SEED_WORKER = "2c444181d4233924d2883ca7e2bc9f351593a636"
WORKER = "8a4b20322bbe978b4d11eb7e07912d45a6a73757"
ORIGINAL = "e25123b7bab0555035c1069f22041b566fbdc1b6"
CAP = 400_000_000
PAIR_CAP = 250_000_000


def _checkpoint(path, pin, generation):
    store._local(path)
    if path.is_relative_to(store.ROOT) or path.stat().st_size > PAIR_CAP:
        raise ValueError("Expected a private worker archive")
    if store.digest(path) != backup._pin(pin):
        raise ValueError("Worker backup changed")
    with zipfile.ZipFile(path) as archive:
        daily_handoff._check_zip(archive)
        metadata = json.loads(archive.read("worker.json"))
    if (
        metadata["pointer"]["generation_id"] != generation
        or metadata["schema_version"] != 1
        or metadata["code"] != {HISTORY: ORIGINAL, SEED: SEED_WORKER}.get(generation, WORKER)
    ):
        raise ValueError("Incorrect recovery generation")
    return path.stat().st_size


def _guard(config, allowed):
    """Even a provider key with implicit delete authority cannot use it here."""
    if config.bucket_name != backup.BUCKET or not re.fullmatch("[0-9a-f]{32}", config.account_id):
        raise ValueError("Unexpected recovery destination")
    remaining = {"/" + backup.BUCKET + "/" + backup._name(k): n for k, n in allowed.items()}
    readable = set(remaining)
    counts = Counter()

    def guard(request, **kwargs):
        target = urlsplit(request.url)
        path = target.path
        method = request.method
        if not request.url.startswith(config.endpoint_url + "/") or target.fragment:
            raise ValueError("Unexpected private host")
        if method == "GET" and path == "/" + backup.BUCKET:
            query = parse_qs(target.query, keep_blank_values=True)
            if query.get("list-type") != ["2"] or query.get("max-keys") != ["32"]:
                raise ValueError("Expected bounded inventory")
            method = "LIST"
        elif method == "GET" and path in readable and target.query in ("", "x-id=GetObject"):
            pass
        elif (
            method == "PUT"
            and path in remaining
            and target.query in ("", "x-id=PutObject")
            and request.headers.get("If-None-Match") in ("*", b"*")
        ):
            size = request.headers.get(
                "X-Amz-Decoded-Content-Length", request.headers.get("Content-Length")
            )
            if not size or int(size) != remaining.pop(path):
                raise ValueError("Private length changed")
        else:
            raise ValueError("Only approved recovery reads and conditional creates")
        counts[method] += 1
        if counts[method] > {"LIST": 1, "GET": 32, "PUT": 8}[method]:
            raise ValueError("Private request budget exhausted")

    return guard, counts


def _missing(client, allowed):
    page = client.list_objects_v2(Bucket=backup.BUCKET, MaxKeys=32)
    if page.get("IsTruncated") is not False:
        raise ValueError("Unexpected recovery inventory")
    missing = {backup._name(key): n for key, n in allowed.items()}
    used = 0
    for row in page.get("Contents", []):
        size = row["Size"]
        if type(size) is not int or size < 0 or missing.pop(row["Key"], size) != size:
            raise ValueError("Unexpected recovery object size")
        used += size
    if used + sum(missing.values()) > CAP:
        raise ValueError("Combined recovery storage ceiling exceeded")
    return missing


def preserve(config, seed, historical, *, release=None, approved, check_capacity):
    """Supply (archive, independent checksum) pairs and optionally (archive, prepared, pins).

    Use the exact worker checkout for the release. The only publicly usable identifier
    is the aggregate decision hash. A failed save cannot advertise a complete batch.
    """
    pins = dict(seed=seed[1], historical=historical[1])
    sizes = {
        seed[1]: _checkpoint(*seed, SEED),
        historical[1]: _checkpoint(*historical, HISTORY),
    }
    pair = store.encode(pins)
    sizes[store.sha(pair)] = len(pair)
    if sum(sizes.values()) > PAIR_CAP:
        raise ValueError("Initial pair exceeds allowance")
    if release is not None:
        archive, prepared, bounds = release
        if store.code_revision() != WORKER:
            raise ValueError("Use the original release worker")
        decision = stage.decision(**bounds)
        pins["release"] = store.sha(decision)
        verification = prepared / "qualification.json"
        if store.digest(verification) != bounds["qualification"]:
            raise ValueError("Expected approved qualification")
        sizes[bounds["qualification"]] = verification.stat().st_size
        sizes[pins["release"]] = len(decision)
        target = store.read(verification)["candidate"]
        generation = target["candidate_generation"]
        sizes[bounds["worker"]] = _checkpoint(archive, bounds["worker"], generation)
    index = store.encode(pins)
    sizes[store.sha(index)] = len(index)
    if store.sha(index) != approved or sum(sizes.values()) > CAP:
        raise ValueError("Unapproved private recovery batch")
    if release is not None:
        stage.preview.verify_deployment_pins(
            prepared, bounds["qualification"], generation, target["reuse_manifest_sha256"]
        )
    guard, counts = _guard(config, sizes)
    if check_capacity() is not True:
        raise ValueError("Confirm current shared account allowance")
    with closing(create_r2_client(config, query_io_timeout=60)) as client:
        client.meta.events.register_first("before-send.s3", guard)
        missing = _missing(client, sizes)
        budget = sum(missing.values())

        def charge(size):
            nonlocal budget
            budget -= size
            return budget >= 0

        recovery = backup.Recovery(client, charge)
        for path, pin in (seed, historical):
            recovery.save_checkpoint(path, pin)
        recovery.preserve(pair, store.sha(pair))
        if release is not None:
            stage.preserve(recovery, archive, prepared, approved=pins["release"], **bounds)
            recovery.preserve(index, approved)
        if budget or counts["PUT"] != len(missing):
            raise ValueError("Inventory changed during protected backup. Recheck independently.")
        return dict(new_bytes=sum(missing.values()), requests=dict(counts))
