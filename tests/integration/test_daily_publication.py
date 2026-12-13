"""Object publication against a private in-memory bucket and miniature local backups."""

import json
from dataclasses import replace
from datetime import datetime

import pytest

from nbatools.data.generation_manifest import (
    MANIFEST_PATH,
    manifest_bytes,
    parse_generation_files,
    with_reused_files,
)
from nbatools.operations import daily_evidence as evidence
from nbatools.pipeline import generation_publication as objects
from tests.integration.test_generation_publication import FakeR2Client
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
        assert Bucket == "isolated"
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
        return dict(through="2026-12-10", source_as_of=NOW)

    monkeypatch.setattr(evidence, "verify_transition", scope)
    names = ("historical", "current_record", "current_blocks", "current_assists")

    def samples(root):
        current = (root / "raw/box.csv").read_text()
        return {name: current if i else "stable" for i, name in enumerate(names)}

    monkeypatch.setattr(store, "reference_samples", samples)

    def generation(name, value, prior=None):
        stage = tmp_path / "stage" / name
        (stage / "raw").mkdir(parents=True)
        (stage / "raw/box.csv").write_bytes(value)
        (stage / "raw/history.csv").write_bytes(b"stable")
        path = objects._write_generation_manifest(stage, name)
        manifest = store.read(path)
        if prior:
            manifest = with_reused_files(manifest, prior)
        else:
            manifest["schema_version"] = 2
            manifest["files"][1]["storage_generation"] = "older"
        path.write_bytes(manifest_bytes(manifest))
        archive = store.archive_candidate(tmp_path, stage, manifest, datetime.fromisoformat(NOW))
        return stage, manifest, archive

    parent, before, old_archive = generation(BASE, b"old")
    stage, after, archive = generation(NEXT, b"new", before)
    for key, item in parse_generation_files(before, BASE).items():
        client.objects[item.object_key(BASE, key)] = (parent / key).read_bytes()
    client.objects[f"generations/{BASE}/{MANIFEST_PATH}"] = manifest_bytes(before)
    for key, raw in client.objects.items():
        client.metadata[key] = {objects.SHA256_METADATA_KEY: store.sha(raw)}
    answers = store.answer_hashes(samples(stage))
    pins = evidence.DailyAuthority(
        "b" * 40,
        BASE,
        old_archive["manifest_sha256"],
        "c" * 64,
        "d" * 64,
        archive["archive_sha256"],
        archive["manifest_sha256"],
        evidence.answer_fingerprint(answers),
    )
    old = dict(
        schema_version=1,
        generation_id=BASE,
        previous_generation_id="prior-to-base",
        manifest_sha256=pins.base_manifest_sha256,
        published_at=NOW,
        receipt_sha256=pins.base_receipt_sha256,
    )
    client.objects[POINTER] = json.dumps(old, indent=2).encode()
    pointer = dict(
        schema_version=1,
        generation_id=NEXT,
        previous_generation_id=BASE,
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
