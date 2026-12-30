"""Scheduled runner through conditional publication, durable claims and cold restoration.

Only the inputs are small. Two independent memory buckets stand in for R2. The fixture
supplies the statistical transition and HTTP replies, never the publication outcome.
"""

import json
import shutil
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from nbatools.data.generation_manifest import MANIFEST_PATH
from nbatools.operations import daily_evidence
from tests.integration.test_daily_evidence import monitor_responses
from tests.integration.test_daily_publication import (
    BORROWED,
    CHANGED,
    NEXT,
    NOW,
    POINTER,
    miniature_transaction,
)
from tests.integration.test_release_eligibility import (  # noqa: F401
    GENERATION,
    evidence,
    history,
    initial_history,
)
from tests.integration.test_worker_recovery import Storage
from tools import (
    daily_migration,
    daily_probe,
    daily_runner,
    live_service,
    release_eligibility,
    schedule_release,
    worker_recovery,
)
from tools import daily_store as store
from tools import daily_watch as watch
from tools import daily_worker as worker
from tools import operations_storage as storage
from tools.live_service import status as http_status


def samples(value):
    def row(points):
        return dict(
            games=1,
            total=points,
            wins=1,
            losses=0,
            game_ids=["0022600001"],
            value=points,
            cutoff="2026-12-10",
        )

    current = {"old": 2, "new": 3}[value]
    return {key: row(1 if key == "historical" else current) for key in daily_probe.QUERIES}


def seed(root, private, authority, revisions, monkeypatch):
    """Start a cold runner after two offline migrations of the same pinned archive."""
    pin = authority.base_manifest_sha256
    binding = schedule_release.Binding(
        revisions.worker,
        "12345",
        "b" * 64,
        GENERATION,
        pin,
        datetime.fromisoformat(NOW).astimezone(UTC).isoformat(),
    )
    store._write_once(root / "qualification.json", store.encode(binding.approved))
    key = store.digest(root / "qualification.json")
    monkeypatch.setitem(store.QUALIFIED, key, (GENERATION, pin, binding.published_at))
    previous = store.previous_pointer(root, {"base_receipt_sha256": key})
    assert previous == binding.pointer
    answers = daily_evidence.answer_fingerprint(store.answer_hashes(samples("old")))
    vault = root.parent / "initial"
    with monkeypatch.context() as original:
        original.setattr(store, "code_revision", lambda: revisions.first)
        store._finish_seed(root, revisions.first, previous)
        original_store = worker_recovery.Recovery(Storage(), lambda size: size <= 100_000)
        with original_store.session(root.parent / "setup", initialize=True):
            worker.initialize(root, root.parent / "setup", initial_answers=answers)
        original_store.restore(watch.latest(original_store), vault)
    lineage_pin = None
    for old, new in ((revisions.first, revisions.legacy), (revisions.legacy, revisions.worker)):
        destination = root.parent / new
        with monkeypatch.context() as successor:
            successor.setattr(store, "code_revision", lambda: new)
            lineage, _ = daily_migration.prepare(
                vault,
                destination,
                original_sha256=store.sha(store.encode(daily_migration.inventory(vault))),
                previous=old,
                current=new,
                previous_lineage_sha256=lineage_pin,
            )
        vault, lineage_pin = destination, lineage.digest
    enrolled = root.parent / "enrolled"
    with private.session(enrolled, initialize=True):
        shutil.copytree(vault, enrolled)
    return replace(binding, lineage_sha256=lineage_pin)


@pytest.fixture
def day(tmp_path, history, evidence, monkeypatch):  # noqa: F811
    class Clock(datetime):
        instant = datetime.fromisoformat(NOW) + timedelta(minutes=1)

        @classmethod
        def now(cls, zone):
            return cls.instant.astimezone(zone)

    for module in (daily_runner, worker, worker.jobs, worker.publication, watch, live_service):
        monkeypatch.setattr(module, "datetime", Clock)
    monkeypatch.setattr(daily_probe, "_now", lambda: Clock.now(UTC))
    monkeypatch.setattr(store, "ROOT", history.root)
    source = tmp_path / "source"
    source.mkdir()
    public, args = miniature_transaction(source, monkeypatch, GENERATION, sample_rows=samples)
    private = worker_recovery.Recovery(Storage(), lambda size: size <= 100_000)
    proposal = args["receipt"]

    def local(root, generation, checked, *, direct):
        assert direct
        answers = store.answer_hashes(store.reference_samples(root / store.TREES / generation))
        return dict(proposal["candidate_probe"], generation=generation, answers=answers)

    monkeypatch.setattr(worker.handoff, "local_probe", local)
    binding = seed(source, private, args["authority"], history, monkeypatch)
    base = binding.pointer
    public.objects[POINTER] = store.encode(base)
    observed = dict(capture_mode="live", source_revision="e" * 40)
    proposal.update(
        base_receipt_sha256=base["receipt_sha256"],
        workflow_sha=history.worker,
        observation=observed,
        replay=False,
    )
    state = SimpleNamespace(
        public=public,
        private=private,
        binding=binding,
        approved=lambda: daily_migration.approved(binding, private),
        clock=Clock,
        history=history,
        github=evidence,
        acquired=[],
        roles=[],
        change=None,
    )

    def advance(root, *, replay, exact):
        assert replay is exact is None
        state.acquired.append(evidence.live)
        assert store.read(root / store.POINTER) == base
        if state.change == "acquisition":
            evidence.live = history.fix
        for folder in ("backups", store.TREES):
            shutil.copytree(source / folder / NEXT, root / folder / NEXT)
        store.SourceCache(root / "cache").save()
        folder = root / "captures" / store.source_fingerprint(observed)
        store._write_once(folder / "core-observation.json", store.encode(observed))
        store._write_once(folder / "inventory.json", b"{}")
        pointer = store.switch_checked(root, base, proposal["verified_pointer"], lambda: proposal)
        return dict(state="verified", pointer=pointer)

    def capture(root, bundle, checked, **options):
        assert store.read(bundle / "core-observation.json") == observed
        return store.source_fingerprint(observed)

    monkeypatch.setattr(worker.update, "advance", advance)
    monkeypatch.setattr(store, "capture_proof", capture)
    monkeypatch.setattr(worker.update, "reference_samples", store.reference_samples)
    monkeypatch.setattr(worker.update, "local_probe", local)

    def fetch(url, method, body, timeout):
        pointer = json.loads(public.objects[POINTER])
        generation = pointer["generation_id"]
        rows = samples(public.objects[CHANGED].decode() if generation == NEXT else "old")
        if state.change == "answer":
            rows["current_record"]["total"] += 1
        respond, *_ = monitor_responses(live_service.BASE_URL, generation, rows, Clock.now(UTC))
        status, headers, raw = respond(url, method, body, timeout)
        if url.endswith("/freshness"):
            raw = store.encode(
                dict(
                    json.loads(raw),
                    application_revision=evidence.live,
                    manifest_sha256=pointer["manifest_sha256"],
                )
            )
        if body == daily_probe.QUERIES["current_assists"] and state.change == "last_answer":
            evidence.live = history.fix
        return status, headers, raw

    monkeypatch.setattr(live_service, "status", http_status)
    monkeypatch.setattr(live_service, "fetch", fetch)
    monkeypatch.setattr(storage, "PUBLIC", "dummy")
    monkeypatch.setitem(storage.WRITERS, "DAILY", "dummy")

    def connect(role, usage):
        state.roles.append(role)
        bucket = {"DAILY": public, "RECOVERY": private.client, "BACKUP": private.client}[role]
        config = SimpleNamespace(
            bucket_name=(storage.READ_ONLY | storage.WRITERS)[role], endpoint_url="https://invalid"
        )
        bucket.meta = SimpleNamespace(events=SimpleNamespace(register_first=lambda *_: None))
        bucket.close = lambda: None
        return storage.BoundedClient(bucket, storage.Guard(config, role, usage))

    monkeypatch.setattr(storage, "connect", connect)
    for key, value in dict(
        GITHUB_EVENT_NAME="schedule",
        GITHUB_REPOSITORY=worker.REPOSITORY,
        GITHUB_WORKFLOW_REF=f"{worker.REPOSITORY}/{worker.WORKFLOW_PATH}@refs/heads/main",
        GITHUB_REF="refs/heads/main",
        GITHUB_SHA=history.fix,
        GITHUB_RUN_ATTEMPT="1",
        RECOVERY_ACCESS_KEY_ID="memory-private",
        DAILY_ACCESS_KEY_ID="memory-public",
    ).items():
        monkeypatch.setenv(key, value)

    def run(name, *, retry=False):
        if retry:
            Clock.instant = datetime.fromisoformat(NOW) + timedelta(hours=4, minutes=1)
        monkeypatch.setenv("SLOT", "17 13 * * *" if retry else "17 9 * * *")
        monkeypatch.setenv("GITHUB_RUN_ID", "322" if retry else "321")
        work = tmp_path / name
        work.mkdir()
        return daily_runner.update(
            work, state.binding, storage.Usage(datetime.now(UTC), 1000, 0, 0)
        )

    state.run = run
    return state


@pytest.mark.parametrize("website", ["legacy", "site"])
def test_scheduled_publication_and_clean_restore(day, tmp_path, website):
    site = day.github.live = getattr(day.history, website)
    assert len({site, day.history.worker, day.history.fix}) == 3
    public = day.public
    result = day.run("morning")
    assert result["state"] == "verified" and result["production_writes"] == 4
    assert day.github.checked == day.acquired == [site]
    assert result["code"] == day.history.worker
    assert result["result"]["switch"] == dict(
        generation=NEXT, website=site, state="verified", production_writes=4
    )
    assert public.put_order == [f"generations/{NEXT}/{MANIFEST_PATH}", CHANGED, POINTER, POINTER]
    assert public.objects[BORROWED] == b"stable"
    pointer = result["result"]["pointer"]
    assert public.objects[POINTER] == store.encode(pointer)
    assert store.read(tmp_path / "morning/worker" / store.POINTER) == pointer

    # Open only what survived in the other bucket, in a fresh directory.
    cold = tmp_path / "cold"
    day.private.restore(watch.latest(day.private), cold)
    head = store.read(cold / worker.HEAD)
    assert head["hosted"] and "transaction" not in head
    assert head["lineage_sha256"] == day.binding.lineage_sha256
    assert {key: head[key] for key in pointer} == pointer
    assert store.read(cold / "runs/update-20261212T1417.json") == result
    receipt = store.read(cold / head["directory"] / "publication/receipt.json")
    assert store.publication_pointer(receipt) == pointer
    assert receipt["workflow_sha"] == day.history.worker and receipt["workflow_run_id"] == "321"
    assert receipt["publication_state"] == daily_evidence.SWITCH
    assert receipt["hosted_observed_at"] == day.clock.now(UTC).isoformat()
    assert site not in json.dumps(receipt)
    with day.approved():
        assert watch.monitor(day.private, tmp_path / "monitor", day.binding) == dict(
            state="healthy", cutoff="2026-12-10", website=site, missing=[]
        )
    with day.approved():
        drill = tmp_path / "drill"
        drill.mkdir()
        assert watch.restore(day.private, drill, day.binding) == dict(
            state="restored", cutoff="2026-12-10", website=site
        )
    assert day.run("duplicate") == result
    assert day.run("afternoon", retry=True) == dict(state="retry_unnecessary")
    assert day.acquired == [site] and len(public.put_order) == 4


def test_scheduled_command_reaches_publication_only_with_the_registered_workflow(
    day, tmp_path, monkeypatch
):
    """Run the entrypoint using the registration in the disposable Git fixture."""
    binding = day.binding
    event = day.history.commit(worker.WORKFLOW_PATH, binding.render().encode())

    # Environment policy and account reporting have separate tests.
    monkeypatch.setattr(schedule_release.daily_access, "check_environment", lambda: None)
    monkeypatch.setattr(
        storage, "account_usage", lambda: storage.Usage(datetime.now(UTC), 1000, 0, 0)
    )
    for key, value in dict(
        GITHUB_SHA=event,
        GITHUB_WORKFLOW_SHA=event,
        GITHUB_JOB="maintenance",
        REVIEWED_CODE=binding.revision,
        APPROVED_LINEAGE_SHA256=binding.lineage_sha256,
        ACTIVATION=binding.activation,
        APPROVED_DECISION=binding.decision,
        FIRST_GENERATION=binding.generation,
        FIRST_MANIFEST=binding.manifest,
        FIRST_PUBLISHED_AT=binding.published_at,
    ).items():
        monkeypatch.setenv(key, value)

    def command(mode, run_id, slot):
        # Each invocation gets a clean runner directory, event and job summary.
        work = tmp_path / str(run_id)
        work.mkdir()
        summary = work / "summary"
        trigger = "schedule" if slot else "workflow_dispatch"

        def run_record(path):
            assert path == f"/actions/runs/{run_id}"
            return dict(
                id=run_id,
                repository=dict(full_name=worker.REPOSITORY),
                head_branch="main",
                head_sha=event,
                path=worker.WORKFLOW_PATH,
                run_attempt=1,
                event=trigger,
                actor=dict(id=schedule_release.policy.OWNER_ID),
            )

        monkeypatch.setattr(schedule_release.policy, "api", run_record)
        monkeypatch.setattr(daily_runner.sys, "argv", ["tools.daily_runner", mode])
        monkeypatch.setenv("RUNNER_TEMP", str(work))
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
        monkeypatch.setenv("GITHUB_RUN_ID", str(run_id))
        monkeypatch.setenv("GITHUB_EVENT_NAME", trigger)
        monkeypatch.setenv("SLOT", slot)
        monkeypatch.setenv("OPERATION", "" if slot else "verify")
        status = daily_runner.main()
        return status, summary.read_text()

    with monkeypatch.context() as fault:
        fault.setenv("APPROVED_LINEAGE_SHA256", "f" * 64)
        assert command("update", 320, "17 9 * * *")[0] == 1
        assert not day.roles and not day.acquired and not day.public.put_order

    status, summary = command("update", 321, "17 9 * * *")
    assert status == 0 and "New statistics are live. Independent checks passed." in summary
    assert sorted(day.roles) == ["DAILY", "RECOVERY"]
    assert day.acquired == day.github.checked == [day.history.site]
    with day.approved():
        head, _ = watch.inspect(day.private, tmp_path / "check")
    assert head["hosted"] and head["generation_id"] == NEXT and "transaction" not in head
    assert head["receipt_sha256"] == json.loads(day.public.objects[POINTER])["receipt_sha256"]

    # The scheduled monitor and the owner's verification must use only the backup reader.
    monkeypatch.delenv("RECOVERY_ACCESS_KEY_ID")
    monkeypatch.delenv("DAILY_ACCESS_KEY_ID")
    before = day.private.client.objects.copy(), day.public.objects.copy()
    day.clock.instant = datetime.fromisoformat(NOW) + timedelta(minutes=30)
    for mode, run_id, slot, message in (
        ("monitor", 322, "47 */2 * * *", "backup records agree"),
        ("restore", 323, "", "recovered the database and verified it against the website"),
    ):
        day.roles.clear()
        status, summary = command(mode, run_id, slot)
        assert status == 0 and message in summary
        assert f"Website release {day.history.site}." in summary
        assert day.roles == ["BACKUP"]
        assert (day.private.client.objects, day.public.objects) == before


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("answer", "Recovered snapshot and hosted application differ"),
        ("backup", "Private backup changed during recovery"),
    ],
)
def test_clean_restore_needs_matching_live_answers_and_stable_backup(
    day, tmp_path, monkeypatch, fault, reason
):
    earlier = day.private.client.objects[worker_recovery.HEAD]
    assert day.run("update")["state"] == "verified"
    if fault == "answer":
        day.change = "answer"  # The independent restore still has the correct answers.
    else:
        restore = worker.update.clean_restore

        def replaced(*args):
            probe = restore(*args)
            assert probe["state"] == "restored"
            day.private.client.objects[worker_recovery.HEAD] = earlier
            return probe

        monkeypatch.setattr(worker.update, "clean_restore", replaced)
    reader = worker_recovery.Recovery(day.private.client)
    with day.approved(), pytest.raises(ValueError, match=reason):
        watch.restore(reader, tmp_path, day.binding)


def test_runner_refuses_shared_writer_credentials(day, monkeypatch):
    monkeypatch.setenv("DAILY_ACCESS_KEY_ID", "memory-private")
    with pytest.raises(ValueError, match="separate publishing credentials"):
        day.run("shared")
    assert not day.acquired and not day.public.put_order


def test_checkpoint_cannot_supply_its_own_lineage_approval(day):
    day.binding = replace(day.binding, lineage_sha256=None)
    with pytest.raises(ValueError, match="Missing independent worker approval"):
        day.run("unapproved")
    assert not day.acquired and not day.public.put_order


def test_website_change_during_foundation_lookup_blocks_acquisition(day, monkeypatch):
    api = release_eligibility.api

    def lookup(path):
        result = api(path)
        day.github.live = day.history.fix
        return result

    monkeypatch.setattr(release_eligibility, "api", lookup)
    result = day.run("morning")
    assert result["state"] == "failed" and result["failure_stage"] == "eligibility"
    assert day.github.checked == [day.history.site]
    assert not day.acquired and not day.public.put_order


def test_runner_cannot_report_success_without_independent_private_readback(day, monkeypatch):
    storage = day.private.client
    stale = Storage()
    stale.objects = storage.objects.copy()
    get = storage.get_object

    def read(**kwargs):
        if kwargs["Key"] == worker_recovery.HEAD and not worker_recovery._active.get():
            return stale.get_object(**kwargs)
        return get(**kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(storage, "get_object", read)
        with pytest.raises(ValueError, match="Private handoff incomplete"):
            day.run("morning")
    assert json.loads(day.public.objects[POINTER])["generation_id"] == NEXT
    assert day.run("duplicate")["state"] == "verified"
    assert len(day.acquired) == 1 and len(day.public.put_order) == 4


@pytest.mark.parametrize("pin", ["base_receipt_sha256", "base_manifest_sha256", "base_generation"])
def test_wrong_parent_never_enters_the_private_journal(day, tmp_path, monkeypatch, pin):
    """A public refusal alone cannot protect a runner that already saved a bad transaction."""
    before = day.public.objects[POINTER]
    previous = watch.latest(day.private)
    head = json.loads(day.private.fetch(previous))["files"][worker.HEAD]
    verified = store.verified_state
    injected = []

    def other_parent(*args, **kwargs):
        pointer, receipt, pins = verified(*args, **kwargs)
        if pointer["generation_id"] == NEXT:
            # Model a staged candidate that was verified against a different parent.
            other = "daily-current-" + "f" * 24 if pin == "base_generation" else "f" * 64
            assert getattr(pins, pin) != other
            pins = replace(pins, **{pin: other})
            injected.append(pins)
        return pointer, receipt, pins

    with monkeypatch.context() as fault:
        fault.setattr(store, "verified_state", other_parent)
        result = day.run("morning")
    assert injected and result["state"] == "failed" and result["failure_stage"] == "publication"
    assert not day.public.put_order and day.public.objects[POINTER] == before
    assert (tmp_path / "morning/worker" / store.POINTER).read_bytes() == before

    # The slot claim changes. Every durable version, even one later superseded,
    # must still point at the exact original worker head without a transaction.
    current = watch.latest(day.private)
    seen = set()
    while current != previous:
        assert current not in seen
        seen.add(current)
        index = json.loads(day.private.fetch(current))
        assert index["files"][worker.HEAD] == head
        current = index["previous"]
    assert seen
    assert day.run("afternoon", retry=True)["state"] == "verified"


@pytest.mark.parametrize(
    "change",
    ["acquisition", "allowance", "last_answer", "answer", "verdict", "timestamp", "stale", "late"],
)
def test_scheduled_failure_retains_prior_then_retries(day, tmp_path, monkeypatch, change):
    day.change = change
    if change == "allowance":
        # The runner was admitted, but the grant to publish expired during acquisition.
        scheduled = worker.Scheduled

        def permit(*args, **kwargs):
            job = scheduled(*args, **kwargs)

            def allowed():
                return job.check_allowance() and not (day.change and day.acquired)

            return replace(job, check_allowance=allowed)

        monkeypatch.setattr(worker, "Scheduled", permit)
    if change in ("verdict", "timestamp", "stale", "late"):
        # Exercise both halves of the contract even if the probe fills the answers
        # before returning a failure, or reports success without an observation time.
        verify = live_service.verify

        def incomplete(*args, observation, **kwargs):
            result = verify(*args, observation=observation, **kwargs)
            if day.change == "verdict":
                result["ok"] = False
            if day.change == "timestamp":
                del observation["served_at"]
            if day.change == "stale":
                observation["served_at"] = NOW  # One minute before the pending pointer.
            if day.change == "late":
                observation["served_at"] = (day.clock.now(UTC) + timedelta(days=1)).isoformat()
            return result

        monkeypatch.setattr(live_service, "verify", incomplete)
    before = day.public.objects[POINTER]
    with day.approved():
        head, _ = watch.inspect(day.private, tmp_path / "before")
    result = day.run("morning")
    assert result["state"] == "failed" and result["failure_stage"] == "publication"
    assert day.public.objects[POINTER] == before
    assert store.read(tmp_path / "morning/worker" / store.POINTER) == json.loads(before)
    with day.approved():
        assert watch.inspect(day.private, tmp_path / "after")[0] == head
    if change in ("acquisition", "allowance"):
        assert not day.public.put_order
    else:
        assert day.public.put_order.count(POINTER) == 2
    assert day.github.checked == day.acquired == [day.history.site]

    day.change = None
    staged = len(day.public.put_order)
    retry = day.run("afternoon", retry=True)
    assert retry["state"] == "verified"
    # A reverted switch leaves the immutable bodies in place for the next slot.
    writes = 2 if staged else 4
    assert len(day.public.put_order) - staged == retry["production_writes"] == writes
    assert retry["result"]["switch"]["production_writes"] == writes
    assert retry["result"]["switch"]["website"] == day.github.live
    assert day.github.checked == day.acquired == [day.history.site, day.github.live]
    assert day.public.objects[POINTER] == store.encode(retry["result"]["pointer"])
    cold = tmp_path / "retried"
    day.private.restore(watch.latest(day.private), cold)
    head = store.read(cold / worker.HEAD)
    assert head["hosted"] and head["generation_id"] == NEXT and "transaction" not in head
    assert store.read(cold / "runs/update-20261212T1817.json") == retry
    receipt = store.read(cold / head["directory"] / "publication/receipt.json")
    assert receipt["workflow_run_id"] == "322" and receipt["production_writes"] == writes
    assert store.publication_pointer(receipt) == retry["result"]["pointer"]


@pytest.mark.parametrize("interrupted", ["intent", "pending", "final"])
@pytest.mark.parametrize("retry", [False, True], ids=["same-slot", "afternoon"])
def test_cold_runner_settles_switch_before_any_release_check(
    day, interrupted, retry, tmp_path, monkeypatch
):
    prior = day.public.objects[POINTER]
    snapshots = {}
    put = day.public.put_object

    def snapshot(**request):
        if request["Key"] == POINTER and not snapshots:
            snapshots["intent"] = day.public.objects.copy(), day.private.client.objects.copy()
        reply = put(**request)
        if request["Key"] == POINTER:
            # Save exactly the bytes durable when the PUT succeeded, before its reply.
            phase = (
                "pending"
                if "pending_publication" in json.loads(day.public.objects[POINTER])
                else "final"
            )
            snapshots[phase] = day.public.objects.copy(), day.private.client.objects.copy()
        return reply

    with monkeypatch.context() as record:
        record.setattr(day.public, "put_object", snapshot)
        assert day.run("original")["state"] == "verified"
    final = day.public.objects[POINTER]
    assert set(snapshots) == {"intent", "pending", "final"}
    pending = interrupted == "pending"
    committed = interrupted == "final"
    day.public.objects, day.private.client.objects = snapshots[interrupted]
    day.public.put_order.clear()
    assert ("pending_publication" in json.loads(day.public.objects[POINTER])) == pending
    with day.approved():
        assert "transaction" in watch.inspect(day.private, tmp_path / "interrupted")[0]
        if interrupted == "intent":
            # The prior generation is still healthy, but a switch is outstanding.
            with pytest.raises(ValueError, match="Unresolved publication"):
                watch.monitor(day.private, tmp_path / "monitor", day.binding)
            blocked = tmp_path / "blocked"
            blocked.mkdir()
            with pytest.raises(ValueError, match="Interrupted publication needs recovery"):
                watch.restore(day.private, blocked, day.binding)

    expected = final if committed else prior
    observed = []

    def unavailable(url, *args):
        if not retry:
            pytest.fail("A duplicate must settle the interrupted switch without website access")
        # A fresh afternoon claim may attempt eligibility, but only after the
        # interrupted morning run is settled in both durable stores.
        head, _ = watch.inspect(day.private, tmp_path / f"observed-{len(observed)}")
        observed.append((url, day.public.objects[POINTER], head))
        raise ConnectionError("Website unavailable")

    monkeypatch.setattr(live_service, "fetch", unavailable)
    monkeypatch.setattr(
        release_eligibility, "api", lambda path: pytest.fail("Unexpected CI lookup")
    )
    for runner in ("replacement", "duplicate"):
        result = day.run(runner, retry=retry)
        if retry:
            assert result["state"] == "failed"
            # Only the first invocation enters eligibility. A duplicate returns the saved claim.
            if runner == "replacement":
                assert result["failure_stage"] == "eligibility"
            ((url, pointer, head),) = observed
            assert url == live_service.BASE_URL + "/freshness" and pointer == expected
            assert (
                "transaction" not in head
                and head["receipt_sha256"] == json.loads(expected)["receipt_sha256"]
            )
        else:
            # The original morning slot remains claimed.
            assert result["state"] == "pending" and not observed
        assert day.public.objects[POINTER] == expected
        assert (tmp_path / runner / "worker" / store.POINTER).read_bytes() == expected
        head = store.read(tmp_path / runner / "vault" / worker.HEAD)
        assert "transaction" not in head and head["hosted"] is committed
        assert head["receipt_sha256"] == json.loads(expected)["receipt_sha256"]
        assert day.public.put_order == ([POINTER] if pending else [])
    assert len(day.acquired) == 1
