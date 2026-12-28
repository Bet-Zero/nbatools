"""The handoff is isolated by default and keeps the last verified worker on failure."""

from datetime import UTC, datetime

import pytest

from tools import daily_worker as worker
from tools.daily_handoff import checkpoint as save_checkpoint

store = worker.store
CODE = "e" * 40


def test_no_ambient_writer_or_synthetic_scheduler_authority(monkeypatch):
    event = dict(
        repository="Bet-Zero/nbatools",
        ref="refs/heads/main",
        sha=CODE,
        workflow_ref="Bet-Zero/nbatools/.github/workflows/daily-core-refresh.yml@refs/heads/main",
        run_attempt="1",
        run_id="321",
        event_name="schedule",
        schedule="17 9 * * *",
    )
    admitted = []

    def binding(values):
        return worker.Scheduled(object(), "dummy", values, lambda: admitted.append(True) is None)

    with pytest.raises(ValueError, match="disabled"):
        binding(event).authorize(CODE)
    monkeypatch.setattr(worker.publication, "SCHEDULED_BUCKET", "dummy")
    for name in event:
        with pytest.raises(ValueError, match="disabled"):
            binding(dict(event, **{name: "wrong"})).authorize(CODE)
    assert not admitted
    assert binding(event).authorize(CODE) == "321"
    with pytest.raises(ValueError, match="disabled"):
        binding(dict(event, schedule="47 */2 * * *")).authorize(CODE)
    assert binding(dict(event, schedule="47 */2 * * *")).authorize(CODE, "monitor") == "321"
    with pytest.raises(ValueError, match="allowances"):
        worker.Scheduled(object(), "dummy", event, lambda: None).authorize(CODE)


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.setattr(store, "code_revision", lambda: CODE)
    seed = dict(
        schema_version=1,
        generation_id="seed",
        manifest_sha256="a" * 64,
        receipt_sha256=worker.CLOCKS_QUALIFICATION,
        previous_generation_id=None,
        published_at="2026-12-12T13:47:00+00:00",
    )
    root = tmp_path / "worker"
    vault = tmp_path / "private"
    root.mkdir()
    store._finish_seed(root, CODE, seed)
    monkeypatch.setattr(store, "verified_state", lambda root, code, **kwargs: (seed, None, None))

    def save(root, archive):
        archive.write_bytes(b"private backup")
        return dict(sha256=store.digest(archive), generation="seed", code_sha=CODE)

    monkeypatch.setattr(worker.handoff, "checkpoint", save)
    worker.initialize(root, vault)
    captured = tmp_path / "core-observation.json"
    captured.write_bytes(store.encode(dict(games_due={"checked_at": "2026-12-12T14:17:00+00:00"})))
    return root, vault, seed


def dispatch(root, vault, hour):
    return worker.run(
        root,
        vault,
        "update",
        at=datetime(2026, 12, 12, hour, 17, tzinfo=UTC),
        replay=root.parent,
        exact=root.parent,
    )


def test_slot_claims_survive_disposable_worker_and_unchanged_does_not_republish(job, monkeypatch):
    root, vault, _ = job
    before = store.read(vault / worker.HEAD)
    called = []

    def advance(*args, **kwargs):
        called.append(1)
        return dict(state="unchanged")

    monkeypatch.setattr(worker.update, "advance", advance)
    assert dispatch(root, vault, 14)["state"] == "unchanged"
    assert dispatch(root, vault, 14)["state"] == "unchanged"
    assert dispatch(root, vault, 18)["state"] == "retry_unnecessary"
    assert called == [1] and store.read(vault / worker.HEAD) == before
    assert len(list((vault / "replays").glob("*.json"))) == 1
    assert not (root / "replays").exists()


def test_external_failure_rolls_back_the_worker_and_keeps_the_retry(job, monkeypatch):
    root, vault, seed = job
    before = store.read(vault / worker.HEAD)

    def advance(root, **kwargs):
        pointer = dict(seed, previous_generation_id="seed", generation_id="attempt")
        (root / store.POINTER).write_bytes(store.encode(pointer))
        return dict(state="verified", pointer=pointer)

    def interrupted(*args):
        raise RuntimeError("failed object check")

    monkeypatch.setattr(worker.update, "advance", advance)
    monkeypatch.setattr(worker, "_publish", interrupted)
    first = dispatch(root, vault, 14)
    assert first["state"] == "failed" and not first["notification_required"]
    assert store.read(root / store.POINTER) == seed
    assert store.read(vault / worker.HEAD) == before
    second = dispatch(root, vault, 18)
    assert second["state"] == "failed" and second["notification_required"]


def test_retry_retains_partial_downloads_without_moving_the_publication(job, monkeypatch):
    root, vault, seed = job

    def failed(root, **kwargs):
        (root / "cache").mkdir()
        (root / "cache/ledger.json").write_bytes(b"partial")
        raise TimeoutError("late response")

    monkeypatch.setattr(worker.update, "advance", failed)
    assert dispatch(root, vault, 14)["state"] == "failed"
    head = store.read(vault / worker.HEAD)
    assert head["generation_id"] == seed["generation_id"]
    assert (vault / head["retry"]["directory"] / "worker.zip").is_file()
    assert store.read(root / store.POINTER) == seed


def test_inconsistent_worker_does_not_begin_acquisition(job):
    root, vault, _ = job
    package = vault / "initial/worker.zip"
    package.write_bytes(b"altered")
    with pytest.raises(ValueError, match="Independent"):
        dispatch(root, vault, 14)


def test_schedule_start_is_preserved_when_the_verified_head_changes(job):
    _, vault, _ = job
    prior = store.read(vault / worker.HEAD)
    revised = dict(prior, generation_id="next")
    del revised["initialized_at"]
    worker._commit(vault, prior, revised)
    assert store.read(vault / worker.HEAD)["initialized_at"] == prior["initialized_at"]


@pytest.mark.parametrize("task", ["monitor", "restore"])
def test_read_only_responsibilities_cannot_reconcile_pointers(job, task):
    root, vault, _ = job
    head = store.read(vault / worker.HEAD)
    pending = dict(head, transaction={"directory": "a" * 32})
    worker._commit(vault, head, pending)
    with pytest.raises(ValueError, match="protected update worker"):
        worker.run(root, vault, task)
    assert store.read(vault / worker.HEAD) == pending


def test_preexisting_basic_or_intermediate_seed_cannot_initialize(job):
    root, vault, seed = job
    (root / store.POINTER).write_bytes(store.encode(dict(seed, receipt_sha256=store.SEED_RECEIPT)))
    with pytest.raises(ValueError, match="complete qualification"):
        worker.initialize(root, vault.parent / "different")


def test_first_live_successor_needs_separate_independent_registration(job, monkeypatch):
    root, vault, seed = job
    key = "b" * 64
    generation = "daily-current-" + "2" * 24
    renewed = dict(seed, generation_id=generation, receipt_sha256=key)
    (root / store.POINTER).write_bytes(store.encode(renewed))
    proposal = root / "qualification.json"
    proposal.write_bytes(store.encode(dict(original_qualification=worker.CLOCKS_QUALIFICATION)))
    first = vault.parent / "first"
    with pytest.raises(ValueError, match="complete qualification"):
        worker.initialize(root, first)

    def checkpoint(root, archive):
        archive.write_bytes(b"accepted backup")
        return dict(sha256=store.digest(archive), generation=generation, code_sha=CODE)

    monkeypatch.setattr(worker.handoff, "checkpoint", checkpoint)
    for manifest in ("c" * 64, seed["manifest_sha256"]):
        monkeypatch.setitem(store.QUALIFIED, key, (generation, manifest, seed["published_at"]))
        if manifest != seed["manifest_sha256"]:
            with pytest.raises(ValueError, match="complete qualification"):
                worker.initialize(root, first)
        else:
            worker.initialize(root, first)
            assert store.read(first / worker.HEAD)["receipt_sha256"] == key


def test_single_scheduler_template_is_sealed_and_guards_the_only_daily_writer():
    import re
    import subprocess

    import yaml

    from tools import schedule_release as schedule

    assert worker.publication.SCHEDULED_BUCKET is None
    assert "      false &&\n" in schedule.TEMPLATE.read_text()
    if schedule.WORKFLOW.exists():
        text = schedule.WORKFLOW.read_text()
        env = yaml.load(text, Loader=yaml.BaseLoader)["jobs"]["maintenance"]["env"]
        assert (
            text
            == schedule.Binding(
                env["REVIEWED_CODE"],
                env["ACTIVATION"],
                env["APPROVED_DECISION"],
                env["FIRST_GENERATION"],
                env["FIRST_MANIFEST"],
                env["FIRST_PUBLISHED_AT"],
                lineage_sha256=env.get("APPROVED_LINEAGE_SHA256"),
            ).render()
        )
        active = [f for f in schedule.WORKFLOW.parent.glob("*.yml") if "cron:" in f.read_text()]
        assert active == [schedule.WORKFLOW]
    else:
        text = schedule.Binding(
            CODE,
            "1234",
            "b" * 64,
            "daily-current-" + "3" * 24,
            "a" * 64,
            "2026-12-22T15:00:00+00:00",
        ).render()
    workflow = yaml.load(text, Loader=yaml.BaseLoader)
    assert set(workflow["on"]) == {"schedule", "workflow_dispatch"}
    assert set(workflow["permissions"].values()) == {"read"}
    assert workflow["concurrency"] == {
        "group": "r2-data-publication",
        "cancel-in-progress": "false",
    }
    assert workflow["on"]["schedule"] == [
        {"cron": "17 9 * * *", "timezone": "America/New_York"},
        {"cron": "17 13 * * *", "timezone": "America/New_York"},
        {"cron": "47 */2 * * *"},
        {"cron": "43 11 1 * *"},
    ]
    assert re.findall(r'cron: "([^"]+)"', text) == list(worker.SLOTS)
    inputs = workflow["on"]["workflow_dispatch"]["inputs"]
    assert list(inputs) == ["operation"] and inputs["operation"]["options"] == [
        "verify",
        "initialize",
    ]
    (job,) = workflow["jobs"].values()
    assert job["environment"] == "nbatools-daily" and job["runs-on"] == "ubuntu-latest"
    assert "false &&" not in job["if"]
    for term in (
        "Bet-Zero/nbatools",
        "refs/heads/main",
        "github.run_attempt == 1",
        "github.actor_id == '205859440'",
    ):
        assert term in job["if"]
    steps = job["steps"]
    assert steps[0]["with"]["ref"] == "${{ env.REVIEWED_CODE }}"
    assert steps[0]["with"]["persist-credentials"] == "false"
    assert "secrets." not in str(steps[:4])
    assert "s.authorize(" in steps[3]["run"]
    assert "--extra dev --extra api" in text
    assert all(
        term not in text
        for term in ("upload-artifact", "continue-on-error", "secrets.R2_PUBLICATION")
    )
    for step in steps:
        if "uses" in step:
            assert re.fullmatch("actions/[a-z-]+@[a-f0-9]{40}", step["uses"])
        script = step.get("run", "")
        assert "${{" not in script
        subprocess.run(["bash", "-n"], input=script, text=True, check=True)
        if "DAILY_ACCESS_KEY_ID" in str(step):
            assert step["if"] == (
                "github.event_name == 'schedule' && (github.event.schedule == '17 9 * * *' "
                "|| github.event.schedule == '17 13 * * *')"
            )
            assert "tools.daily_runner update" in script
        if "daily_runner monitor" in script or "daily_runner restore" in script:
            assert "BACKUP_ACCESS_KEY_ID" in str(step) and "RECOVERY_" not in str(step)
    assert text.count("secrets.DAILY_ACCESS_KEY_ID") == 1


def test_protected_claim_records_final_writes_and_deduplicates(job, monkeypatch):
    root, vault, _ = job
    real_clock = datetime(2026, 12, 12, 14, 17, tzinfo=UTC)

    class Clock(datetime):
        @classmethod
        def now(cls, zone):
            return real_clock

    monkeypatch.setattr(worker.jobs, "datetime", Clock)
    calls = []

    def run(*args, **kwargs):
        calls.append(1)
        return dict(state="verified", switch=dict(production_writes=5))

    def invoke():
        return worker.jobs.run(
            root, "update", claims=vault, advance=run, monitor=run, scheduled=True
        )

    assert invoke()["production_writes"] == 5
    assert invoke()["target"] == "r2" and len(calls) == 1
    with pytest.raises(ValueError, match="real clock"):
        worker.jobs.run(
            root, "update", claims=vault, advance=run, monitor=run, scheduled=True, at=real_clock
        )


def test_cold_worker_retention_reopens_hash_bound_predecessor_manifests(job, monkeypatch):
    root, _, _ = job
    path = "raw/games/demo.csv"
    old = dict(
        generation_id="first",
        schema_version=1,
        files=[dict(path=path, size_bytes=123, sha256="a" * 64)],
    )
    current = dict(
        generation_id="latest",
        schema_version=2,
        files=[dict(path=path, size_bytes=123, sha256="a" * 64, storage_generation="first")],
    )
    for doc in (old, current):
        name = doc["generation_id"]
        raw = worker.jobs.manifest_bytes(doc)
        folder = root / "backups" / name
        folder.mkdir(parents=True)
        (folder / "backup-receipt.json").write_bytes(
            store.encode(dict(generation_id=name, manifest_sha256=store.sha(raw), archive_bytes=4))
        )
    (folder / "generation.zip").write_bytes(b"test")
    store._write_once(root / store.TREES / "latest" / worker.jobs.MANIFEST_PATH, raw)
    record = dict(base_manifest=old)
    key = store.sha(store.encode(record))
    store._write_once(root / "receipts" / f"{key}.json", store.encode(record))
    pointer = dict(
        generation_id="latest",
        manifest_sha256=store.sha(raw),
        receipt_sha256=key,
        previous_generation_id="first",
    )
    prior = dict(
        generation_id="first",
        manifest_sha256=store.sha(worker.jobs.manifest_bytes(old)),
        previous_generation_id=None,
    )
    monkeypatch.setattr(store, "verified_active", lambda *args: pointer)
    monkeypatch.setattr(store, "previous_pointer", lambda *args: prior)
    result = worker.jobs.retention(root)
    assert result["known_objects"] == 3 and result["deleted_objects"] == 0
    assert result["backup_archive_bytes"] == 8 and result["backup_archives_not_on_this_worker"] == [
        "first"
    ]
    assert result["retained"] == ["latest", "first"]
    old["files"][0]["size_bytes"] = 124
    (root / "receipts" / f"{key}.json").write_bytes(store.encode(record))
    with pytest.raises(ValueError, match="original manifest"):
        worker.jobs.retention(root)


@pytest.mark.parametrize("fault", [403, 404, "tls", 503, "corrupt"])
def test_scheduled_retry_reopens_real_checkpoint_and_preserves_alerts(job, monkeypatch, fault):
    """Exercise cold slot claims, private ZIP handoff and validation before publication."""
    import io

    import requests

    from tools import readiness_refresh as transport

    root, vault, seed = job
    for path in (
        "qualification.json",
        "backups/seed/backup-receipt.json",
        "backups/seed/generation.zip",
    ):
        store._write_once(root / path, b"{}")
    monkeypatch.setattr(store, "check_tree", lambda *a: None)
    monkeypatch.setattr(worker.handoff, "checkpoint", save_checkpoint)
    monkeypatch.setattr(worker.handoff, "restore_backup", lambda *a: {"files": 990})
    monkeypatch.setattr(
        worker.handoff,
        "local_probe",
        lambda *a, **k: dict(ready=True, monitor=True, missing_due_games=[]),
    )
    monkeypatch.setattr(worker.publication, "SCHEDULED_BUCKET", "isolated")
    monkeypatch.setattr(worker.Website, "approved", lambda code: worker.Website(CODE))
    monkeypatch.setattr(worker.Website, "check", lambda *args: None)
    monkeypatch.setattr(worker, "_publish", lambda *a: pytest.fail("unqualified publication"))
    calls = []
    failures = [fault, fault]
    paths = list(sorted(transport.MIRROR_CORE_PATHS))[:2]

    def send(adapter, request, **kwargs):
        assert kwargs["verify"] and "Authorization" not in request.headers
        path = next(p for p in paths if request.url.endswith("/" + CODE + "/" + p))
        calls.append(path)
        status = failures.pop(0) if path == paths[1] and failures else 200
        if status == "tls":
            raise requests.exceptions.SSLError("PRIVATE")
        response = requests.Response()
        response.status_code = 200 if status == "corrupt" else status
        response.raw = io.BytesIO(b"[]" if status == "corrupt" else b"{}")
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    monkeypatch.setattr(transport.time, "sleep", lambda _: None)
    inventory = dict(
        revision=CODE,
        entries=dict(items=[dict(path=p, size=2, sha=transport.git_blob(b"{}")) for p in paths]),
    )

    def advance(folder, **kwargs):
        budget = transport.DailyTransport()
        cache = transport.SourceCache(folder / "cache", daily=budget)
        plan = transport.mirror_delta(cache, inventory, [], core_only=True)
        transport.stage_mirror(cache, plan)
        assert all(cache.read(row) == b"{}" for row in cache.data["mirror"].values())
        assert len(cache.data["mirror"]) == 2
        raise worker.update.DailyEvidenceError("qualification")

    monkeypatch.setattr(worker.update, "advance", advance)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.current

    monkeypatch.setattr(worker.jobs, "datetime", Clock)

    def attempt(day, hour):
        Clock.current = datetime(2026, 12, day, hour, 17, tzinfo=UTC)
        event = dict(
            repository=worker.REPOSITORY,
            ref="refs/heads/main",
            sha=CODE,
            workflow_ref=f"{worker.REPOSITORY}/{worker.WORKFLOW_PATH}@refs/heads/main",
            run_attempt="1",
            event_name="schedule",
            run_id=f"{day}{hour}",
            schedule="17 9 * * *" if hour == 14 else "17 13 * * *",
        )
        scheduled = worker.Scheduled(object(), "isolated", event, lambda: True)
        folder = root if (day, hour) == (12, 14) else root.parent / f"slot{day}{hour}"
        result = worker.run(folder, vault, "update", scheduled=scheduled)
        assert result["state"] == "failed" and result["failure_stage"] == "acquisition"
        assert "PRIVATE" not in str(result)
        assert store.read(folder / store.POINTER) == seed
        assert store.read(vault / worker.HEAD)["generation_id"] == "seed"
        return result

    assert not attempt(12, 14)["notification_required"]
    assert len(calls) == (3 if fault == 503 else 2)
    retry = attempt(12, 18)
    assert retry["notification_required"]
    assert (
        retry["result"]["evidence_reason"]
        == {
            403: "denied",
            404: "source",
            "tls": "tls",
            "corrupt": "integrity",
            503: "qualification",
        }[fault]
    )
    third = attempt(13, 14)
    if fault == "corrupt":
        assert calls == paths and third["result"]["evidence_reason"] != "qualification"
    else:
        assert third["result"]["evidence_reason"] == "qualification"
        assert calls == paths + [paths[1], paths[1]]


@pytest.mark.parametrize("changed", [False, True])
def test_unchanged_update_pins_website_and_preserves_worker_identity(job, monkeypatch, changed):
    from types import SimpleNamespace

    from tools import release_eligibility as gate

    root, vault, seed = job
    site = "7" * 40
    checked = []

    def status():
        return dict(
            application_revision=site if not changed or len(checked) < 2 else "9" * 40,
            checked_at=datetime.now(UTC).isoformat(),
            active_generation="seed",
            manifest_sha256=seed["manifest_sha256"],
        )

    def verify(sha, generation, manifest, expected, **kwargs):
        checked.append((sha, generation, manifest, expected))
        return {"ok": True}

    monkeypatch.setattr(gate.live_service, "status", status)
    monkeypatch.setattr(gate.live_service, "verify", verify)
    monkeypatch.setattr(
        gate, "qualify", lambda website, worker, **kw: checked.append((website, worker))
    )
    monkeypatch.setattr(worker.update, "advance", lambda *args, **kwargs: dict(state="unchanged"))
    monkeypatch.setattr(worker.update, "monitor", lambda *args, **kwargs: dict(state="healthy"))
    monkeypatch.setattr(store, "verified_active", lambda *args: seed)
    monkeypatch.setattr(store, "archive_pins", lambda *args: ("a" * 64, "f" * 64))
    monkeypatch.setattr(worker.Scheduled, "authorize", lambda *args: "1")
    monkeypatch.setattr(
        worker.jobs, "slot", lambda task, now: (datetime(2026, 12, 12, 14, 17, tzinfo=UTC), None)
    )
    scheduled = worker.Scheduled(
        object(), "isolated", {}, lambda: True, binding=SimpleNamespace(revision=CODE)
    )
    result = worker.run(root, vault, "update", scheduled=scheduled)
    assert checked == [(site, CODE), (site, "seed", "a" * 64, "f" * 64)]
    assert result["state"] == ("failed" if changed else "unchanged")
    assert result["code"] == CODE
    assert store.read(vault / worker.HEAD)["code_sha"] == CODE


def test_invalid_site_cannot_start_acquisition_or_strand_pending_journal(job, monkeypatch):
    root, vault, _ = job
    before = store.read(vault / worker.HEAD)
    pending = dict(before, transaction={"directory": "f" * 32})
    worker._commit(vault, before, pending)

    def reconcile(root, vault, head, scheduled):
        assert head == pending
        worker._commit(vault, pending, before)
        return before

    def refuse(code):
        assert store.read(vault / worker.HEAD) == before
        raise ValueError("release evidence unavailable")

    monkeypatch.setattr(worker, "_reconcile", reconcile)
    monkeypatch.setattr(worker.Website, "approved", refuse)
    monkeypatch.setattr(worker.Scheduled, "authorize", lambda *args: "1")
    monkeypatch.setattr(worker.update, "advance", lambda *a, **kw: pytest.fail("acquisition"))
    scheduled = worker.Scheduled(object(), "isolated", {}, lambda: True)
    with pytest.raises(ValueError, match="release evidence"):
        worker.run(root, vault, "update", scheduled=scheduled)
    assert not (vault / "runs").exists()
