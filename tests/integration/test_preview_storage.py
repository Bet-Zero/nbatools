"""The qualified initial candidate can use physical origins absent from the held seed."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from nbatools.data.generation_manifest import MANIFEST_PATH, manifest_bytes
from nbatools.pipeline import generation_publication as objects
from tools import daily_store, preview_storage, preview_verification
from tools.daily_publication import _DrillBucket

POINTER = objects.ACTIVE_GENERATION_PATH.as_posix()
INTERMEDIATE = "generations/intermediate/raw/earlier.csv"
MANIFEST = f"generations/preview/{MANIFEST_PATH}"


@pytest.fixture
def preview(tmp_path):
    def tree(generation, contents):
        root = tmp_path / generation
        (root / "raw").mkdir(parents=True)
        for name, (payload, _) in contents.items():
            (root / "raw" / name).write_bytes(payload)
        path = objects._write_generation_manifest(root, generation)
        document = daily_store.read(path)
        document["schema_version"] = 2
        for row in document["files"]:
            if origin := contents[row["path"].removeprefix("raw/")][1]:
                row["storage_generation"] = origin
        path.write_bytes(manifest_bytes(document))
        return root, daily_store.digest(path)

    common = {"retained.csv": (b"shared", "oldest")}
    held, digest = tree("held", {**common, "held-only.csv": (b"only", None)})
    target, pin = tree(
        "preview",
        {**common, "earlier.csv": (b"earlier", "intermediate"), "new.csv": (b"new", None)},
    )
    client = preview_storage._Preview(held, dict(generation_id=held.name, manifest_sha256=digest))
    prior = objects.verify_r2_candidate(client, "isolated", held.name, digest)
    return client, target, pin, prior


def test_stage_preserves_exact_origins_and_retries_without_rewriting(preview):
    client, target, pin, prior = preview
    pointer = client.objects[POINTER]
    projection = client.stage(target, pin, prior)
    assert projection["reused_files"] == 1
    assert projection["data_and_manifest_puts"] == 3
    assert projection["data_and_manifest_bytes"] == client.immutable_bytes
    assert client.objects == {
        POINTER: pointer,
        INTERMEDIATE: b"earlier",
        "generations/preview/raw/new.csv": b"new",
        MANIFEST: (target / MANIFEST_PATH).read_bytes(),
    }
    assert list(client.objects)[-1] == MANIFEST
    assert (
        client.read(Bucket="isolated", Key="generations/oldest/raw/retained.csv")["Body"].read()
        == b"shared"
    )
    assert client.stage(target, pin, prior) == projection
    assert client.calls.count("immutable_put") == 3 and "pointer_put" not in client.calls
    for key in (POINTER, "generations/held/raw/held-only.csv"):
        with pytest.raises(ValueError, match="outside"):
            client.read(Bucket="isolated", Key=key)
    with pytest.raises(ValueError, match="active pointer"):
        client.get_object(Bucket="isolated", Key=POINTER)
    with pytest.raises(ValueError, match="immutable"):
        client.put_object(Bucket="isolated", Key=POINTER, IfNoneMatch="*")


def test_staging_rejects_changed_candidate_and_conflicting_origin_before_writes(preview):
    client, target, pin, prior = preview
    with pytest.raises(ValueError, match="independent pin"):
        client.stage(target, "0" * 64, prior)
    shared = next(row for row in prior["files"] if row["path"] == "raw/retained.csv")
    shared["sha256"] = "f" * 64
    with pytest.raises(ValueError, match="Reused physical object differs"):
        client.stage(target, pin, prior)
    assert "immutable_put" not in client.calls


def test_corrupt_intermediate_cannot_hide_behind_valid_metadata(preview):
    client, target, pin, prior = preview
    client.stage(target, pin, prior)
    client.objects[INTERMEDIATE] = b"changed"
    with pytest.raises(objects.GenerationValidationError, match="checksum"):
        client.stage(target, pin, prior)
    assert client.calls.count("immutable_put") == 3


@pytest.fixture
def prepared_batch(preview, tmp_path, monkeypatch):
    _, target, _, _ = preview
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.setattr(daily_store, "code_revision", lambda: "1" * 40)
    finished = pd.DataFrame([dict(game_date="2026-12-15", status="Final")])
    monkeypatch.setattr(preview_storage, "read_table", lambda *_: finished)
    seed = tmp_path / "held"
    base_pin = daily_store.digest(seed / MANIFEST_PATH)
    reader = _DrillBucket(seed, dict(generation_id=seed.name, manifest_sha256=base_pin))
    registry = daily_store.read(preview_storage.REGISTRY)
    registry["qualified_backups"] = {seed.name: base_pin}
    path = tmp_path / "registry.json"
    path.write_bytes(daily_store.encode(registry))
    monkeypatch.setattr(preview_storage, "REGISTRY", path)
    monkeypatch.setattr(daily_store, "SEED", seed.name)
    probe = dict(monitor=True, ready=True, missing_due_games=[])
    monkeypatch.setattr(preview_storage.daily_probe, "local_probe", lambda *a, **kw: probe)
    folder = tmp_path / "private"
    generation = "daily-current-" + "a" * 24
    dest = folder / daily_store.TREES / generation
    dest.parent.mkdir(parents=True)
    target.rename(dest)
    path = dest / MANIFEST_PATH
    path.write_bytes(manifest_bytes(dict(daily_store.read(path), generation_id=generation)))
    at = datetime.now(UTC).isoformat()
    doc = dict(
        worker_code="1" * 40,
        original_qualification=preview_storage.CLOCKS_QUALIFICATION,
        production_writes=0,
        observed_at=at,
        schedule_as_of=at,
        candidate=dict(
            candidate_generation=generation, reuse_manifest_sha256=daily_store.digest(path)
        ),
    )
    approval = folder / "qualification.json"
    approval.write_bytes(daily_store.encode(doc))
    args = dict(
        reader=reader,
        bucket="isolated",
        prepared=folder,
        qualification=daily_store.digest(approval),
        max_creates=3,
        max_bytes=10000,
    )
    return args, generation, probe


def test_staging_refuses_a_different_worker_before_bucket_access(prepared_batch, monkeypatch):
    args, _, _ = prepared_batch
    monkeypatch.setattr(daily_store, "code_revision", lambda: "2" * 40)
    with pytest.raises(ValueError, match="privately prepared"):
        next(preview_storage.reviewed_creates(**args))
    assert not args["reader"].calls


def test_deployment_rechecks_the_approved_pair_without_touching_storage(prepared_batch):
    args, generation, probe = prepared_batch
    folder = args["prepared"]
    pin = daily_store.digest(folder / daily_store.TREES / generation / MANIFEST_PATH)
    proof = args["qualification"]
    preview_storage.verify_deployment_pins(folder, proof, generation, pin)
    for wrong in [(generation, "0" * 64), ("different", pin)]:
        with pytest.raises(ValueError, match="Deployment pins"):
            preview_storage.verify_deployment_pins(folder, proof, *wrong)
    probe["ready"] = False
    with pytest.raises(ValueError, match="live schedule"):
        preview_storage.verify_deployment_pins(folder, proof, generation, pin)
    assert not args["reader"].calls


@pytest.mark.parametrize("midnight", ["2026-12-16T05:00:00+00:00", "2026-11-01T04:00:00+00:00"])
def test_release_stops_at_detroit_midnight_even_with_green_monitor(
    prepared_batch, monkeypatch, midnight
):
    args, generation, _ = prepared_batch
    store = args["reader"]
    boundary = datetime.fromisoformat(midnight)
    now = boundary - timedelta(seconds=1)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    day = str((boundary - timedelta(days=1)).date())
    slate = pd.DataFrame([dict(game_date=day, status="Scheduled")])
    monkeypatch.setattr(preview_storage, "datetime", Clock)
    monkeypatch.setattr(preview_storage, "read_table", lambda *_: slate)
    path = args["prepared"] / "qualification.json"
    doc = daily_store.read(path)
    doc["schedule_as_of"] = doc["observed_at"] = (boundary - timedelta(hours=20)).isoformat()
    path.write_bytes(daily_store.encode(doc))
    args["qualification"] = daily_store.digest(path)
    batch = preview_storage.reviewed_creates(**args)
    for _ in range(2):
        store.put_object(**next(batch))
    now = boundary
    with pytest.raises(ValueError, match="prior-day slate"):
        next(batch)
    assert f"generations/{generation}/{MANIFEST_PATH}" not in store.objects
    store.calls.clear()
    with pytest.raises(ValueError, match="prior-day slate"):
        next(preview_storage.reviewed_creates(**args))
    with pytest.raises(ValueError, match="prior-day slate"):
        preview_storage.verify_deployment_pins(
            args["prepared"],
            args["qualification"],
            generation,
            doc["candidate"]["reuse_manifest_sha256"],
        )
    assert not store.calls


def test_protected_caller_can_resume_only_verified_missing_creates(prepared_batch):
    args, generation, _ = prepared_batch
    store = args["reader"]
    initial = store.objects[POINTER]
    with pytest.raises(ValueError, match="allowance"):
        next(preview_storage.reviewed_creates(**dict(args, max_creates=2)))
    with pytest.raises(ValueError, match="qualification"):
        next(preview_storage.reviewed_creates(**dict(args, qualification="b" * 64)))
    assert not store.calls.count("immutable_put")
    interrupted = preview_storage.reviewed_creates(**args)
    first = next(interrupted)
    assert first["IfNoneMatch"] == "*" and first["Key"] == INTERMEDIATE
    store.put_object(**first)
    interrupted.close()
    keys = []
    for request in preview_storage.reviewed_creates(**args):
        assert request["IfNoneMatch"] == "*"
        keys.append(request["Key"])
        store.put_object(**request)
    assert keys == [
        f"generations/{generation}/raw/new.csv",
        f"generations/{generation}/{MANIFEST_PATH}",
    ]
    assert not list(preview_storage.reviewed_creates(**args))
    assert store.objects[POINTER] == initial and "pointer_put" not in store.calls
    store.objects[INTERMEDIATE] = b"changed"
    with pytest.raises(objects.GenerationValidationError, match="checksum"):
        next(preview_storage.reviewed_creates(**args))
    assert store.calls.count("immutable_put") == 3


def test_stale_or_competing_base_cannot_finish_manifest(prepared_batch):
    args, generation, probe = prepared_batch
    store = args["reader"]
    probe["missing_due_games"] = ["0022600355"]
    with pytest.raises(ValueError, match="live schedule"):
        next(preview_storage.reviewed_creates(**args))
    assert not store.calls
    probe["missing_due_games"] = []
    requests = preview_storage.reviewed_creates(**args)
    for _ in range(2):
        store.put_object(**next(requests))
    store.objects[POINTER] = b'{"generation_id":"competitor"}'
    with pytest.raises(ValueError, match="Active release changed"):
        next(requests)
    assert f"generations/{generation}/{MANIFEST_PATH}" not in store.objects
    assert "pointer_put" not in store.calls


def test_rehearsal_refuses_unqualified_preview(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "local")
    (tmp_path / "qualification.json").write_text("{}")
    with pytest.raises(ValueError, match="Independent qualification"):
        preview_storage.rehearse(tmp_path, tmp_path)


def test_native_handler_uses_offline_http_streams():
    response = preview_storage._request("GET", "/health", json=None)
    assert response.status_code == 200 and json.loads(response.content)["status"] == "ok"


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"worker": "other"},
        {"invocation": 3},
        {"disk_cache_empty": True},
        {"manifest_sha256": "d" * 64},
        {"generation": "unexpected"},
        {"elapsed_ms": 16500},
        {"worker_peak_kib": 1024 * 1024},
        {"worker_peak_kib": True},
        {"frame_entries_before": -1},
        {"elapsed_ms": None},
        {"ok": False},
    ],
)
def test_preview_requires_matching_worker_budget_and_manifest(change):
    generation = "candidate"
    manifest = "a" * 64
    answer = dict(generation=generation, complete=True)
    calls = []

    def fetch(url, method, body, timeout):
        calls.append(url)
        proof = dict(
            generation=generation,
            worker="first",
            invocation=len(calls),
            manifest_sha256=manifest,
            frame_entries_before=0,
            disk_cache_empty=len(calls) == 1,
            elapsed_ms=15,
            worker_peak_kib=120000,
        )
        if len(calls) == 2:
            proof.update(change)
        headers = {preview_verification.QUALIFICATION_HEADER: json.dumps(proof)}
        ok = change.get("ok", True) if len(calls) == 2 else True
        return 200, headers, json.dumps(dict(ok=ok, result=answer)).encode()

    args = (fetch, "/query", {}, generation, manifest)
    if change:
        with pytest.raises(preview_verification.PreviewVerificationError):
            preview_verification._pair(*args)
    else:
        result, timings = preview_verification._pair(*args)
        assert result == answer
        assert [row["peak_kib"] for row in timings] == [120000, 120000]
    assert len(calls) == 2


def test_preview_requires_protection_before_using_an_authorized_session(monkeypatch):
    from tools.preview_verification import PUBLIC_APP, PreviewVerificationError, verify_candidate

    def public(*args, **kwargs):
        return SimpleNamespace(status_code=200, headers={})

    monkeypatch.setattr(preview_verification, "_request", public)
    for url in (PUBLIC_APP, "https://nbatools-abcdef123-sample.vercel.app", "https://example.com"):
        with pytest.raises(PreviewVerificationError):
            verify_candidate(None, url, None, "a" * 64)


@pytest.fixture
def successor(tmp_path, monkeypatch):
    now = datetime.now(UTC)
    stamp = (now - timedelta(hours=1)).isoformat()
    pointer = dict(
        receipt_sha256="a" * 64,
        generation_id="daily-current-" + "b" * 24,
        manifest_sha256="c" * 64,
        published_at=stamp,
    )
    proposal = dict(
        base_receipt_sha256=daily_store.COMPLETE_QUALIFICATION,
        replay=False,
        target="isolated",
        checked_at=stamp,
        observation=dict(capture_mode="live", sources=dict(schedule=dict(source_as_of=stamp))),
        backup=dict(verified=True),
        reference_answers=dict(historical="d" * 64),
    )
    pins = SimpleNamespace(archive_sha256="e" * 64, sources_sha256="f" * 64)
    monkeypatch.setattr(daily_store, "verified_state", lambda *args: (pointer, proposal, pins))
    return tmp_path, pointer, proposal, now


def test_first_release_cannot_bootstrap_from_earlier_replay_or_incomplete_seed(successor):
    root, _, latest, now = successor
    first = dict(latest)
    latest["base_receipt_sha256"] = "2" * 64
    path = root / "receipts" / ("2" * 64 + ".json")
    daily_store._write_once(path, daily_store.encode(first))
    _, _, review = preview_storage._first_release(root, "0" * 40, now)
    assert review["original_qualification"] == daily_store.COMPLETE_QUALIFICATION
    for change in (
        dict(replay=True),
        dict(simulated=True),
        dict(observation=dict(capture_mode="replay")),
        dict(target="r2"),
        dict(base_receipt_sha256=daily_store.SEED_RECEIPT),
    ):
        path.write_bytes(daily_store.encode(dict(first, **change)))
        with pytest.raises(ValueError, match="live source|complete qualification"):
            preview_storage._first_release(root, "0" * 40, now)
    path.write_bytes(daily_store.encode(first))
    for offset in (-2, 24):
        with pytest.raises(ValueError, match="fresh schedule"):
            preview_storage._first_release(root, "0" * 40, now + timedelta(hours=offset))


def test_private_preparation_checks_restored_answers_and_never_grants_approval(
    successor, monkeypatch
):
    root, pointer, proposal, _ = successor
    worker = root / "worker"
    worker.mkdir()
    monkeypatch.setenv("DATA_SOURCE", "local")
    code = "1" * 40
    monkeypatch.setattr(daily_store, "code_revision", lambda: code)
    slate = pd.DataFrame([dict(game_date="2026-12-15", status="Final")])
    monkeypatch.setattr(preview_storage, "read_table", lambda *_: slate)
    daily_store._finish_seed(worker, code, pointer)
    calls = []

    def restore(backup, receipt, target):
        assert backup == worker / "backups" / pointer["generation_id"] / "generation.zip"
        assert receipt == proposal["backup"]
        calls.append(target)

    answers = {}

    def review(source, base, restored, selected, checked):
        assert selected == pointer and calls[-1] == restored
        return dict(vercel_probe=dict(answers=answers))

    monkeypatch.setattr(preview_storage, "restore_backup", restore)
    monkeypatch.setattr(preview_storage, "_review", review)
    registered = dict(daily_store.QUALIFIED)
    with pytest.raises(ValueError, match="Preview answers"):
        preview_storage.rehearse(root / "held", worker, prepare=root / "bad")
    assert not (root / "bad/qualification.json").exists()
    answers.update(proposal["reference_answers"])
    folder = root / "review"
    report = preview_storage.rehearse(root / "held", worker, prepare=folder)
    path = folder / "qualification.json"
    assert report["qualification_sha256"] == daily_store.digest(path)
    assert (
        daily_store.read(path)["candidate"]["reuse_manifest_sha256"] == pointer["manifest_sha256"]
    )
    assert daily_store.QUALIFIED == registered
    with pytest.raises(ValueError, match="Unrecognized"):
        daily_store.seed_qualified(root / "unauthorized", folder)
    assert not (root / "unauthorized").exists()


def test_protected_stage_only_creates_and_rechecks(prepared_batch, monkeypatch):
    from tools import preview_stage

    args, generation, _ = prepared_batch
    monkeypatch.setattr(preview_stage, "PUBLIC", "isolated")
    reader = args["reader"]
    before = reader.objects[POINTER]
    pins = dict(
        worker="0" * 64, qualification=args["qualification"], max_bytes=10000, max_creates=3
    )
    with pytest.raises(ValueError, match="allowance"):
        preview_stage.stage(reader, args["prepared"], dict(pins, max_creates=2))
    assert "immutable_put" not in reader.calls
    count, size = preview_stage.stage(reader, args["prepared"], pins)
    assert (count, size) == (3, reader.immutable_bytes)
    assert list(reader.objects)[-1] == f"generations/{generation}/{MANIFEST_PATH}"
    assert preview_stage.stage(reader, args["prepared"], pins) == (0, 0)
    assert before == reader.objects[POINTER]
    assert "pointer_put" not in reader.calls


def test_private_rehydration_binds_worker_and_exact_qualification(
    prepared_batch, tmp_path, monkeypatch
):
    import shutil
    import zipfile

    from tests.integration.test_worker_recovery import Storage
    from tools import preview_stage, worker_recovery

    args, generation, _ = prepared_batch
    prepared = args["prepared"]
    review = prepared / "qualification.json"
    doc = dict(daily_store.read(review), daily_receipt_sha256="c" * 64)
    review.write_bytes(daily_store.encode(doc))
    archive = tmp_path / "private.zip"
    pointer = dict(
        generation_id=generation,
        manifest_sha256=doc["candidate"]["reuse_manifest_sha256"],
        receipt_sha256=doc["daily_receipt_sha256"],
    )
    with zipfile.ZipFile(archive, "x") as z:
        z.writestr(
            "worker.json", daily_store.encode(dict(code=doc["worker_code"], pointer=pointer))
        )
    private = worker_recovery.Recovery(Storage(), lambda size: True)
    pins = dict(
        worker=daily_store.digest(archive),
        qualification=daily_store.digest(review),
        max_bytes=10000,
        max_creates=3,
    )
    approved = daily_store.sha(preview_stage.decision(**pins))
    with pytest.raises(ValueError, match="decision"):
        preview_stage.preserve(private, archive, prepared, approved="0" * 64, **pins)
    assert not private.client.objects
    preview_stage.preserve(private, archive, prepared, approved=approved, **pins)
    assert len(private.client.objects) == 3

    def resume(path, expected, destination):
        assert daily_store.digest(path) == expected == pins["worker"]
        shutil.copytree(prepared / daily_store.TREES, destination / daily_store.TREES)
        daily_store._finish_seed(destination, doc["worker_code"], pointer)

    monkeypatch.setattr(preview_stage.daily_handoff, "resume", resume)
    monkeypatch.setattr(preview_storage, "_first_release", lambda *_: (pointer, None, doc))
    clean = tmp_path / "independent"
    clean.mkdir()
    observed, actual = preview_stage.recover(private, approved, clean)
    assert actual == pins and observed != prepared
    assert (observed / "qualification.json").read_bytes() == review.read_bytes()
    doc["daily_receipt_sha256"] = "a" * 64
    other = tmp_path / "wrong"
    other.mkdir()
    with pytest.raises(ValueError, match="evidence differ"):
        preview_stage.recover(private, approved, other)


def test_preview_session_keeps_managed_https_without_ambient_auth(monkeypatch, tmp_path):
    import requests

    origin = "https://nbatools-abcdef123-sample.vercel.app"
    trust = str(tmp_path / "managed-ca.pem")
    proxy = "http://example.invalid:8080"
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", trust)
    monkeypatch.setattr(requests.utils, "get_environ_proxies", lambda _: {"https": proxy})
    monkeypatch.setattr(
        requests.sessions, "get_netrc_auth", lambda *_: pytest.fail("ambient login")
    )
    with preview_verification.preview_session(origin) as anonymous:
        prepared = anonymous.prepare_request(requests.Request("GET", origin))
        assert not anonymous.trust_env
        assert not anonymous.cookies and anonymous.auth is None
        assert not ({h.lower() for h in prepared.headers} & preview_verification.AUTH_HEADERS)
        assert anonymous.proxies["https"] == proxy and anonymous.verify == trust

        def send(request, **kw):
            assert kw["verify"] == trust and kw["allow_redirects"] is False
            assert kw["proxies"]["https"] == proxy
            return SimpleNamespace(status_code=401, headers={})

        monkeypatch.setattr(anonymous, "send", send)
        preview_verification._protected(anonymous, origin)
    monkeypatch.delenv("REQUESTS_CA_BUNDLE")
    monkeypatch.delenv("CURL_CA_BUNDLE", raising=False)
    with preview_verification.preview_session(origin) as other:
        assert other.verify is True and not other.cookies


def test_opening_replay_checks_the_default_and_preserves_other_evidence():
    matches = preview_verification._opening_matches
    replay = {"notes": ["Partial coverage"], "note_info": [None], "rows": [1]}
    english = {
        "notes": ["Regular season by default.", "Partial coverage"],
        "note_info": [{"code": "default_regular"}, None],
        "rows": [1],
    }
    assert matches(english, replay)
    assert not matches(english, {**replay, "rows": [2]})
    assert not matches(english, {**replay, "note_info": []})
    assert not matches(english, {**replay, "notes": ["Complete coverage"]})
    assert not matches({**english, "note_info": [{"code": "default_season"}, None]}, replay)
    assert matches({"notes": ["Regular season by default."]}, {"notes": []})
