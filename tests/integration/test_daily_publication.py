"""Object publication against a private in-memory bucket and miniature local backups."""

import json
from dataclasses import asdict, replace
from datetime import datetime, timedelta

import pytest

from nbatools.data.generation_manifest import (
    MANIFEST_PATH,
    manifest_bytes,
    parse_generation_files,
    with_reused_files,
)
from nbatools.operations import daily_evidence as evidence
from nbatools.pipeline import generation_publication as objects
from tests.integration.test_generation_publication import FakeR2Client, _write_valid_source
from tools import daily_publication as release
from tools import daily_store as store

POINTER = objects.ACTIVE_GENERATION_PATH.as_posix()
BASE = "approved-parent"
NEXT = "daily-current-" + "1234abcd" * 3
NOW = "2026-12-12T09:17:00-05:00"
BORROWED = "generations/older/raw/history.csv"
CHANGED = f"generations/{NEXT}/raw/box.csv"


class Bucket(FakeR2Client):
    extra_bytes = 0

    def get_paginator(self, operation):
        assert operation == "list_objects_v2"
        return self

    def paginate(self, *, Bucket):
        assert Bucket in {"isolated", "dummy"}
        yield {"Contents": [{"Size": len(value)} for value in self.objects.values()]}
        yield {"Contents": [{"Size": self.extra_bytes}]}

    def put_object(self, **kwargs):
        if kwargs["Key"] == POINTER:
            assert kwargs["IfMatch"]
        else:
            assert kwargs["IfNoneMatch"] == "*"
        return super().put_object(**kwargs)


@pytest.fixture
def transaction(tmp_path, monkeypatch):
    return miniature_transaction(tmp_path, monkeypatch, BASE)


def miniature_transaction(tmp_path, monkeypatch, base, *, sample_rows=None):
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    client = Bucket()
    journal = tmp_path / "journal"
    (tmp_path / "backups").mkdir()

    # The source transition is covered independently by test_daily_evidence.
    # Exercise the actual receipt and backup gates with two tiny object trees.
    def scope(proposal, authority):
        if proposal["workflow_sha"] != authority.code_sha:
            raise ValueError("wrong code")
        # Keep the scheduled receipt's run and hosted-time requirements active.
        return dict(through="2026-12-10", source_as_of=NOW, current_inputs={})

    monkeypatch.setattr(evidence, "verify_transition", scope)
    names = ("historical", "current_record", "current_blocks", "current_assists")

    def samples(root):
        current = (root / "raw/box.csv").read_text()
        if sample_rows is not None:
            return sample_rows(current)
        return {name: current if i else "stable" for i, name in enumerate(names)}

    monkeypatch.setattr(store, "reference_samples", samples)

    def generation(name, value, prior=None):
        stage = tmp_path / store.TREES / name
        _write_valid_source(stage, "historical")
        (stage / "raw/box.csv").write_bytes(value)
        (stage / "raw/history.csv").write_bytes(b"stable")
        path = objects._write_generation_manifest(stage, name)
        manifest = store.read(path)
        if prior:
            manifest = with_reused_files(manifest, prior)
        else:
            manifest["schema_version"] = 2
            history = next(f for f in manifest["files"] if f["path"] == "raw/history.csv")
            history["storage_generation"] = "older"
        path.write_bytes(manifest_bytes(manifest))
        archive = store.archive_candidate(tmp_path, stage, manifest, datetime.fromisoformat(NOW))
        return stage, manifest, archive

    parent, before, old_archive = generation(base, b"old")
    stage, after, archive = generation(NEXT, b"new", before)
    for key, item in parse_generation_files(before, base).items():
        client.objects[item.object_key(base, key)] = (parent / key).read_bytes()
    client.objects[f"generations/{base}/{MANIFEST_PATH}"] = manifest_bytes(before)
    for key, raw in client.objects.items():
        client.metadata[key] = {objects.SHA256_METADATA_KEY: store.sha(raw)}
    answers = store.answer_hashes(samples(stage))
    pins = evidence.DailyAuthority(
        "b" * 40,
        base,
        old_archive["manifest_sha256"],
        "c" * 64,
        "d" * 64,
        archive["archive_sha256"],
        archive["manifest_sha256"],
        evidence.answer_fingerprint(answers),
    )
    old = dict(
        schema_version=1,
        generation_id=base,
        previous_generation_id="prior-to-base",
        manifest_sha256=pins.base_manifest_sha256,
        published_at=NOW,
        receipt_sha256=pins.base_receipt_sha256,
    )
    client.objects[POINTER] = json.dumps(old, indent=2).encode()
    pointer = dict(
        schema_version=1,
        generation_id=NEXT,
        previous_generation_id=base,
        manifest_sha256=pins.prepared_manifest_sha256,
        published_at=NOW,
    )
    checked = dict(
        generation=NEXT,
        cutoff="2026-12-10",
        health="ok",
        ready=True,
        freshness="fresh",
        monitor=True,
        missing_due_games=[],
        checked_at=NOW,
        answers=answers,
    )
    proposal = dict(
        publication_state=evidence.REHEARSAL,
        target="isolated",
        replay=True,
        production_writes=0,
        workflow_sha=pins.code_sha,
        generation_id=NEXT,
        verified_pointer=pointer,
        manifest=after,
        prepared_manifest_sha256=pins.prepared_manifest_sha256,
        candidate_probe=checked,
        served_probe=checked,
        reference_answers=answers,
        backup=archive,
        checked_at=NOW,
    )

    def probe(generation):
        active = json.loads(client.objects[POINTER])
        assert active["generation_id"] == generation == NEXT
        assert active["pending_publication"] == store.digest(journal / "intent.json")
        assert client.objects[CHANGED] == b"new"
        return checked

    return client, dict(
        stage=stage,
        receipt=proposal,
        authority=pins,
        probe=probe,
        backup=tmp_path / "backups" / NEXT,
        journal=journal,
    )


def test_daily_switch_reuses_older_origins_and_cannot_repeat_a_journal(transaction):
    client, args = transaction
    original = dict(client.objects)
    receipt = release.publish(client, "isolated", **args)
    assert receipt == args["receipt"]
    assert store.read(args["journal"] / "receipt.json") == receipt
    assert store.read(args["journal"] / "result.json")["state"] == "verified"
    assert json.loads(client.objects[POINTER]) == store.publication_pointer(receipt)
    assert all(client.objects[key] == raw for key, raw in original.items() if key != POINTER)
    assert client.put_order == [f"generations/{NEXT}/{MANIFEST_PATH}", CHANGED, POINTER, POINTER]
    with pytest.raises(objects.GenerationConflictError, match="fresh journal"):
        release.publish(client, "isolated", **args)


def test_writer_requires_isolation_and_fresh_approved_inputs(transaction, monkeypatch):
    client, args = transaction
    for actor, target in ((None, "isolated"), (client, None), (client, "nbatools-data")):
        with pytest.raises(objects.GenerationPublicationError, match="disabled"):
            release.publish(actor, target, **args)
    with pytest.raises(ValueError, match="wrong code"):
        release.publish(
            client,
            "isolated",
            **dict(args, authority=replace(args["authority"], code_sha="f" * 40)),
        )
    monkeypatch.setattr(release, "SCHEDULED_BUCKET", "dummy")
    args["receipt"]["workflow_run_id"] = "321"
    with pytest.raises(objects.GenerationValidationError, match="fresh protected run"):
        release.publish(client, "dummy", **args)
    assert not client.put_order


@pytest.mark.parametrize("mode", ["simulated", "replay", "expired"])
def test_relabelled_or_expired_run_cannot_stage_even_one_object(transaction, monkeypatch, mode):
    client, args = transaction
    monkeypatch.setattr(release, "SCHEDULED_BUCKET", "dummy")

    class Clock:
        fromisoformat = datetime.fromisoformat

        @staticmethod
        def now(zone):
            return datetime.fromisoformat(NOW) + timedelta(hours=25)

    monkeypatch.setattr(release, "datetime", Clock)
    args["receipt"].update(
        workflow_run_id="321",
        replay=False,
        simulated=mode == "simulated",
        observation={"capture_mode": "replay" if mode == "replay" else "live"},
    )
    with pytest.raises(
        (ValueError, objects.GenerationValidationError),
        match="fresh protected run|target or pointer",
    ):
        release.publish(client, "dummy", **args)
    assert not client.put_order


@pytest.fixture
def protected_transaction(transaction, monkeypatch):
    client, args = transaction
    monkeypatch.setattr(release, "SCHEDULED_BUCKET", "dummy")
    when = datetime.fromisoformat(NOW) + timedelta(minutes=1)

    class Clock:
        fromisoformat = datetime.fromisoformat

        @staticmethod
        def now(zone):
            return when

    monkeypatch.setattr(release, "datetime", Clock)
    args["receipt"].update(
        workflow_run_id="321", replay=False, observation={"capture_mode": "live"}
    )
    probe = args["probe"]
    args["probe"] = lambda generation: dict(probe(generation), served_at=when.isoformat())
    return client, args, when


def test_injected_scheduled_store_binds_the_actual_serving_time_and_final_receipt(
    protected_transaction,
):
    client, args, when = protected_transaction
    result = release.publish(client, "dummy", **args)
    assert result["hosted_observed_at"] == when.isoformat()
    assert result["production_writes"] == 4
    assert result["publication_state"] == evidence.SWITCH
    assert result["target"] == "r2"
    assert json.loads(client.objects[POINTER]) == store.publication_pointer(result)
    assert evidence.verify_daily_receipt(result, args["authority"], rehearsal=False) == NEXT


@pytest.mark.parametrize("lost", ["pending", "final"])
def test_new_worker_resolves_the_protected_journal_after_lost_ack(
    protected_transaction, monkeypatch, tmp_path, lost
):
    from tools import daily_worker as worker

    client, args, when = protected_transaction
    pins = args["authority"]
    prior_bytes = client.objects[POINTER]
    vault = tmp_path / "state"
    directory = vault / ("f" * 32)
    directory.mkdir(parents=True)
    args["journal"] = directory / "publication"

    def observe(generation):
        assert generation == NEXT
        assert json.loads(client.objects[POINTER])["pending_publication"] == store.digest(
            args["journal"] / "intent.json"
        )
        return dict(args["receipt"]["served_probe"], served_at=when.isoformat())

    args["probe"] = observe
    data = {
        "proposal.json": store.encode(args["receipt"]),
        "authority.json": store.encode(asdict(pins)),
        "worker.zip": b"protected worker",
    }
    for name, raw in data.items():
        store._write_once(directory / name, raw)
    previous = dict(
        generation_id=BASE, code_sha=pins.code_sha, receipt_sha256=pins.base_receipt_sha256
    )
    head = dict(
        previous,
        transaction=dict(
            directory=directory.name,
            local_pointer={},
            proposal_sha256=store.sha(data["proposal.json"]),
            authority_sha256=store.sha(data["authority.json"]),
            worker_sha256=store.sha(data["worker.zip"]),
        ),
    )
    worker._commit(vault, None, head)
    monkeypatch.setattr(store, "code_revision", lambda: pins.code_sha)
    get = client.get_object

    def unavailable(**kwargs):
        current = json.loads(client.objects[POINTER])
        if current["generation_id"] == NEXT and ("pending_publication" in current) == (
            lost == "pending"
        ):
            raise TimeoutError("the runner lost its connection")
        return get(**kwargs)

    with monkeypatch.context() as offline:
        offline.setattr(client, "get_object", unavailable)
        with pytest.raises(objects.GenerationPublicationError):
            release.publish(client, "dummy", **args)
    assert not (args["journal"] / "result.json").exists()
    scheduled = worker.Scheduled(client, "dummy", {}, lambda: True)
    root = tmp_path / "uninitialized"
    with pytest.raises(ValueError, match="Protected scheduler"):
        worker._reconcile(root, vault, head, None)
    with pytest.raises(ValueError, match="protected pins"):
        worker._reconcile(
            root,
            vault,
            dict(head, transaction=dict(head["transaction"], worker_sha256="0" * 64)),
            scheduled,
        )
    # P2. A replacement website or expired CI cannot strand either journal outcome.
    from tools import live_service, release_eligibility

    def forbidden(*args, **kwargs):
        pytest.fail("Recovery must use the journal and pointer only")

    monkeypatch.setattr(live_service, "status", forbidden)
    monkeypatch.setattr(live_service, "fetch", forbidden)
    monkeypatch.setattr(release_eligibility, "api", forbidden)
    resolved = worker._reconcile(root, vault, head, scheduled)
    if lost == "pending":
        assert client.objects[POINTER] == prior_bytes
    assert store.read(vault / worker.HEAD) == resolved
    assert "transaction" not in resolved and not root.exists()
    assert resolved["generation_id"] == (BASE if lost == "pending" else NEXT)
    assert resolved["generation_id"] == json.loads(client.objects[POINTER])["generation_id"]
    writes = len(client.put_order)
    assert worker._reconcile(root, vault, resolved, scheduled) == resolved
    assert len(client.put_order) == writes


@pytest.mark.parametrize(
    "bad", ["storage", "prior", "pointer", "reuse", "backup", "rollback", "stage", "leak"]
)
def test_hold_unqualified_authority_objects_or_budget_before_upload(transaction, bad):
    client, args = transaction
    if bad == "storage":
        client.extra_bytes = 10_000_000_000
    elif bad == "prior":
        pointer = json.loads(client.objects[POINTER])
        client.objects[POINTER] = store.encode(dict(pointer, receipt_sha256="e" * 64))
    elif bad == "pointer":
        pointer = json.loads(client.objects[POINTER])
        client.objects[POINTER] = store.encode(dict(pointer, pending_publication="e" * 64))
    elif bad == "reuse":
        client.objects[BORROWED] = b"masked"  # Correct length and stale checksum metadata.
    elif bad in {"backup", "rollback"}:
        target = args["backup"] if bad == "backup" else args["backup"].parent / BASE
        (target / "generation.zip").write_bytes(b"corrupt")
    elif bad == "stage":
        (args["stage"] / "raw/box.csv").write_bytes(b"bad")
    else:
        (args["stage"] / "unexpected").write_bytes(b"not approved")
    with pytest.raises((ValueError, objects.GenerationPublicationError)):
        release.publish(client, "isolated", **args)
    assert not client.put_order


def test_partial_immutable_upload_resumes_without_replacing_any_object(transaction):
    client, args = transaction
    client.fail_put_keys.add(CHANGED)
    with pytest.raises(objects.GenerationPublicationError):
        release.publish(client, "isolated", **args)
    assert POINTER not in client.put_order
    client.fail_put_keys.clear()
    release.publish(client, "isolated", **args)
    assert client.put_order.count(f"generations/{NEXT}/{MANIFEST_PATH}") == 1
    assert store.read(args["journal"] / "intent.json")["immutable_puts"] == 1


@pytest.mark.parametrize("failure", ["probe", "archive", "interrupt"])
def test_bad_switch_restores_exact_bytes_including_earlier_previous_pointer(transaction, failure):
    client, args = transaction
    prior = client.objects[POINTER]

    def failed(_):
        if failure == "interrupt":
            raise KeyboardInterrupt
        if failure == "archive":
            (args["backup"] / "generation.zip").write_bytes(b"corrupt")
        return dict(args["receipt"]["served_probe"], ready=failure != "probe")

    with pytest.raises((KeyboardInterrupt, ValueError, objects.GenerationValidationError)):
        release.publish(client, "isolated", **dict(args, probe=failed))
    assert client.objects[POINTER] == prior
    assert store.read(args["journal"] / "result.json")["state"] == "restored"


@pytest.mark.parametrize("during", ["switch", "rollback", "finalize"])
def test_competing_etag_wins_over_switch_finalize_and_rollback(transaction, during):
    client, args = transaction
    competitor = store.encode(dict(generation_id="different"))
    if during == "switch":
        client.pointer_conflict_payload = competitor
    else:

        def race(_):
            client.pointer_conflict_payload = competitor
            if during == "rollback":
                raise RuntimeError("failed after switch")
            return args["receipt"]["served_probe"]

        args["probe"] = race
    with pytest.raises(objects.GenerationConflictError):
        release.publish(client, "isolated", **args)
    assert client.objects[POINTER] == competitor


def test_delayed_private_file_cannot_join_a_validated_stage(transaction, monkeypatch):
    client, args = transaction
    paginate = client.paginate

    def after_tree_check(**kwargs):
        (args["stage"] / "private").write_text("unapproved")
        yield from paginate(**kwargs)

    monkeypatch.setattr(client, "paginate", after_tree_check)
    with pytest.raises(objects.GenerationPublicationError, match="approved daily changes"):
        release.publish(client, "isolated", **args)
    assert POINTER not in client.put_order
    assert not any(key.endswith("/private") for key in client.objects)


@pytest.mark.parametrize("lost", ["pending", "final"])
def test_recover_after_runner_loss_never_confuses_pending_with_finished(
    transaction, monkeypatch, lost
):
    client, args = transaction
    journal = args["journal"]
    previous = client.objects[POINTER]
    get = client.get_object

    def unavailable(**kwargs):
        current = json.loads(client.objects[POINTER])
        if current["generation_id"] == NEXT and ("pending_publication" in current) == (
            lost == "pending"
        ):
            raise TimeoutError("store unavailable until next run")
        return get(**kwargs)

    with monkeypatch.context() as offline:
        offline.setattr(client, "get_object", unavailable)
        with pytest.raises(objects.GenerationPublicationError):
            release.publish(client, "isolated", **args)
    interrupted = client.objects[POINTER]
    assert interrupted != previous and not (journal / "result.json").exists()
    recovery = {key: args[key] for key in ("journal", "receipt", "authority")}
    other = replace(args["authority"], sources_sha256="0" * 64)
    with pytest.raises(objects.GenerationConflictError, match="independent pins"):
        release.recover(client, "isolated", **dict(recovery, authority=other))
    if lost == "pending":
        intent = journal / "intent.json"
        original = intent.read_bytes()
        intent.write_bytes(store.encode(dict(json.loads(original), nonce="changed")))
        with pytest.raises(objects.GenerationConflictError):
            release.recover(client, "isolated", **recovery)
        intent.write_bytes(original)
        client.objects[BORROWED] = b"masked"
        with pytest.raises(objects.GenerationValidationError):
            release.recover(client, "isolated", **recovery)
        client.objects[BORROWED] = b"stable"
    assert client.objects[POINTER] == interrupted
    outcome = release.recover(client, "isolated", **recovery)
    assert outcome["state"] == ("restored" if lost == "pending" else "verified")
    assert client.objects[POINTER] == (previous if lost == "pending" else interrupted)
    with pytest.raises(objects.GenerationConflictError, match="already resolved"):
        release.recover(client, "isolated", **recovery)


def test_ambiguous_acknowledgement_reads_back_instead_of_repeating_final_cas(
    transaction, monkeypatch
):
    client, args = transaction
    put = client.put_object

    def dropped_reply(**kwargs):
        response = put(**kwargs)
        if kwargs["Key"] == POINTER and client.put_order.count(POINTER) == 2:
            raise TimeoutError("write succeeded before disconnect")
        return response

    monkeypatch.setattr(client, "put_object", dropped_reply)
    receipt = release.publish(client, "isolated", **args)
    assert client.put_order.count(POINTER) == 2
    assert json.loads(client.objects[POINTER]) == store.publication_pointer(receipt)
    assert store.read(args["journal"] / "result.json")["state"] == "verified"


def test_drill_exercises_recovery_and_retry_against_one_conditional_store(
    tmp_path, tmp_path_factory, transaction, monkeypatch
):
    client, args = transaction
    base = json.loads(client.objects[POINTER])
    monkeypatch.setattr(store, "previous_pointer", lambda root, receipt: base)
    receipt = args["receipt"]
    (tmp_path / store.POINTER).parent.mkdir()
    (tmp_path / store.POINTER).write_bytes(store.encode(store.publication_pointer(receipt)))
    observed = []

    def inspected(self, root, stamp, cache):
        selected = json.loads(self.get_object(Bucket="isolated", Key=POINTER)["Body"].read())
        assert selected["generation_id"] == root.name
        observed.append((root.name, "pending_publication" in selected))
        return dict(receipt["served_probe"], generation=root.name)

    monkeypatch.setattr(release._DrillBucket, "serve", inspected)
    work = tmp_path_factory.mktemp("object-drill") / "switch"
    result = release.rehearse_switch(tmp_path, receipt, args["authority"], work)
    assert result["state"] == "verified" and result["production_writes"] == 0
    assert result["failed_switch_and_recovery"]["immutable_put"] == 2
    assert result["retry_and_readback"]["pointer_put"] == 2
    assert not result["retry_and_readback"].get("immutable_put")
    assert observed == [(BASE, False), (NEXT, True), (BASE, False), (NEXT, True), (NEXT, False)]


@pytest.mark.needs_data
def test_isolated_r2_runtime_serves_the_restored_manifest_via_active_pointer(
    tmp_path, restored_data, monkeypatch
):
    from nbatools.data import data_source
    from tools.daily_probe import reference_samples

    instant = store.read(restored_data / evidence.SLICE / evidence.RECEIPT)["observed_at"]
    prior = dict(
        schema_version=1,
        generation_id=restored_data.name,
        previous_generation_id=None,
        manifest_sha256=store.digest(restored_data / MANIFEST_PATH),
        published_at=instant,
    )
    # Ambient pins must have no influence on a drill resolving its own pointer.
    monkeypatch.setenv("NBATOOLS_DATA_GENERATION", "other-generation")
    bucket = release._DrillBucket(restored_data, prior)
    try:
        served = bucket.serve(restored_data, instant, tmp_path)
    finally:
        data_source.reset_data_source_cache()
    assert served["generation"] == restored_data.name
    assert served["answers"] == store.answer_hashes(reference_samples(restored_data))
    assert served["monitor"] and served["ready"] and served["health"] == "ok"
    assert bucket.calls and set(bucket.calls) == {"get"}


@pytest.mark.parametrize("change", ["staging", "last_answer", "none"])
@pytest.mark.parametrize("start,then", [("8" * 40, "9" * 40), ("9" * 40, "8" * 40)])
def test_site_change_during_publication_restores_original_then_retries(
    protected_transaction, monkeypatch, tmp_path, change, start, then
):
    """P1/P3. Exercise the actual worker callback and conditional publication journal."""
    from datetime import UTC

    from tools import daily_worker, live_service
    from tools.release_eligibility import Website

    client, args, when = protected_transaction
    original = client.objects[POINTER]
    authority = args["authority"]
    live = start
    site = Website(start, BASE, authority.base_manifest_sha256)
    assert site.revision != authority.code_sha
    stage = client.paginate

    def staging(**kwargs):
        nonlocal live
        if change == "staging":
            live = then
        yield from stage(**kwargs)

    def status():
        pointer = json.loads(client.objects[POINTER])
        assert "pending_publication" in pointer
        return dict(
            application_revision=live,
            checked_at=datetime.now(UTC).isoformat(),
            active_generation=pointer["generation_id"],
            manifest_sha256=pointer["manifest_sha256"],
        )

    def answers(base, generation, expected, checked, *, observation):
        nonlocal live
        assert generation == NEXT and expected == authority.answers_sha256
        checked(base + "/freshness", "GET", None, 15)
        if change == "last_answer":
            live = then
        observation.update(args["receipt"]["candidate_probe"], served_at=when.isoformat())
        return dict(ok=True)

    monkeypatch.setattr(client, "paginate", staging)
    monkeypatch.setattr(live_service, "fetch", lambda *args: (200, {}, store.encode(status())))
    monkeypatch.setattr(live_service.probe, "verify_service", answers)
    args["probe"] = lambda generation: daily_worker._hosted_probe(site, generation, authority, NOW)

    if change != "none":
        with pytest.raises(ValueError, match="Incorrect production application"):
            release.publish(client, "dummy", **args)
        assert client.objects[POINTER] == original
        assert client.put_order.count(POINTER) == 2
        assert store.read(args["journal"] / "result.json")["state"] == "restored"
        args["journal"].rename(tmp_path / "first-attempt")
        site = Website(then, BASE, authority.base_manifest_sha256)
    final = release.publish(client, "dummy", **args)
    assert store.read(args["journal"] / "result.json")["state"] == "verified"
    assert client.objects[POINTER] == store.encode(store.publication_pointer(final))
    assert final["workflow_sha"] == authority.code_sha and site.revision not in json.dumps(final)
    assert evidence.verify_daily_receipt(final, authority, rehearsal=False) == NEXT


def test_monitor_after_migration_binds_old_receipt_new_worker_and_rollback_site(
    protected_transaction, tmp_path, monkeypatch
):
    from datetime import UTC
    from types import SimpleNamespace

    from tools import daily_migration as migration
    from tools import daily_watch as watch
    from tools import release_eligibility as gate

    client, args, _ = protected_transaction
    original = args["authority"]
    final = release.publish(client, "dummy", **args)
    pointer = store.publication_pointer(final)
    successor = "7" * 40
    rollback = gate.releases.PREDECESSOR
    monkeypatch.setenv("GITHUB_SHA", "f" * 40)
    assert len({successor, rollback, original.code_sha}) == 3
    archive = "9" * 64
    folder = "1" * 32
    auth = store.encode(asdict(original))
    head = dict(
        **pointer,
        code_sha=successor,
        hosted=True,
        worker_sha256=archive,
        directory=folder,
        authority_sha256=store.sha(auth),
    )
    layout = store.encode(dict(archive=archive, size=1000, frame="2" * 64, history="3" * 64))
    bodies = {store.sha(raw): raw for raw in (auth, store.encode(final), layout)}
    index = dict(
        layouts={archive: store.sha(layout)},
        files={
            folder + "/authority.json": store.sha(auth),
            folder + "/publication/receipt.json": store.sha(store.encode(final)),
        },
    )
    reader = SimpleNamespace(
        fetch=lambda pin, *args: bodies[pin],
        client=SimpleNamespace(head_object=lambda **kwargs: dict(ContentLength=100)),
    )
    binding = SimpleNamespace(revision=successor)
    monkeypatch.setattr(store, "code_revision", lambda: successor)
    monkeypatch.setattr(watch, "inspect", lambda *args: (head, index))
    monkeypatch.setattr(watch, "gaps", lambda *args: {})
    monkeypatch.setattr(
        gate.live_service,
        "status",
        lambda: dict(
            application_revision=rollback,
            active_generation=NEXT,
            manifest_sha256=original.prepared_manifest_sha256,
            checked_at=datetime.now(UTC).isoformat(),
        ),
    )

    def qualify(site, worker, event):
        assert (site, worker, event) == (rollback, successor, "f" * 40)

    def verify(site, generation, manifest, answers, *, observation):
        assert (site, generation, manifest, answers) == (
            rollback,
            NEXT,
            original.prepared_manifest_sha256,
            original.answers_sha256,
        )
        observation["cutoff"] = "2026-12-10"
        return {"ok": True}

    monkeypatch.setattr(gate, "qualify", qualify)
    monkeypatch.setattr(gate.live_service, "verify", verify)
    with pytest.raises(ValueError, match="publication code"):
        watch.monitor(reader, tmp_path / "no-lineage", binding)
    lineage = migration.Lineage(
        original.code_sha, successor, pointer["receipt_sha256"], "5" * 64, ()
    )
    with migration.registered(lineage, lineage.digest):
        assert watch.monitor(reader, tmp_path / "registered", binding)["state"] == "healthy"
    wrong = replace(lineage, receipt="6" * 64)
    with (
        migration.registered(wrong, wrong.digest),
        pytest.raises(ValueError, match="publication code"),
    ):
        watch.monitor(reader, tmp_path / "wrong", binding)
