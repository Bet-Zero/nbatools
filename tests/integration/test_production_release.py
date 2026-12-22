"""Run the actual release switch against an isolated conditional store only."""

import re
import subprocess
from datetime import UTC, datetime, timedelta

import pytest
import yaml

from tests.integration.test_generation_publication import FakeR2Client
from tools import production_release as release
from tools import release_bundle as private

store = release.store
live = release.live_service
POINTER = release.storage.POINTER
CODE = "d" * 40
GENERATION = "daily-current-" + "c" * 24
MANIFEST = "e" * 64
APPROVED = release.baseline("a" * 64, GENERATION, MANIFEST)


def test_owner_gate_has_no_scheduler_or_untrusted_executable_input():
    path = store.ROOT / release.WORKFLOW
    text = path.read_text()
    parsed = yaml.load(text, Loader=yaml.BaseLoader)
    assert set(parsed["on"]) == {"workflow_dispatch"}
    inputs = parsed["on"]["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"decision", "operation", "capacity"}
    assert inputs["operation"]["options"] == ["activate", "restore"]
    assert set(parsed["permissions"].values()) == {"read"}
    assert parsed["concurrency"] == {"group": "r2-data-publication", "cancel-in-progress": "false"}
    (job,) = parsed["jobs"].values()
    assert job["environment"] == "r2-publication" and job["runs-on"] == "ubuntu-latest"
    assert job["if"] == (
        "github.repository == 'Bet-Zero/nbatools' && github.ref == 'refs/heads/main' "
        "&& github.event_name == 'workflow_dispatch' && github.run_attempt == 1"
    )
    setup, reader, stage, wait, publish = job["steps"][-6:-1]
    assert "tools.production_release check" in setup["run"]
    assert set(reader["env"]) == {
        "R2_ACCOUNT_ID",
        "BACKUP_ACCESS_KEY_ID",
        "BACKUP_SECRET_ACCESS_KEY",
    }
    assert "tools.release_bundle" in reader["run"]
    assert set(publish["env"]) == {
        "R2_ACCOUNT_ID",
        "STAGE_ACCESS_KEY_ID",
        "STAGE_SECRET_ACCESS_KEY",
        "GH_TOKEN",
    }
    assert "tools.production_release publish" in publish["run"]
    assert stage["if"] == wait["if"] == "inputs.operation == 'activate'"
    assert stage["env"] == publish["env"]
    assert "tools.production_release stage" in stage["run"]
    assert "tools.production_release wait" in wait["run"] and not wait.get("env")
    assert private.ORIGINAL in text
    assert "upload-artifact" not in text and "continue-on-error" not in text
    for step in job["steps"]:
        if step not in (reader, stage, publish):
            assert "secrets." not in str(step)
        if "uses" in step:
            assert re.fullmatch("actions/[a-z-]+@[0-9a-f]{40}", step["uses"])
        if "run" in step:
            assert "${{" not in step["run"]
            subprocess.run(["bash", "-n"], input=step["run"], text=True, check=True)


def test_wait_requires_exact_build_on_original_database_and_has_no_credentials(monkeypatch):
    delayed = []
    monkeypatch.setattr(release.time, "sleep", delayed.append)
    current = dict(
        application_revision=CODE,
        active_generation=store.SEED,
        manifest_sha256=release.BASE_PIN,
        checked_at=datetime.now(UTC).isoformat(),
    )
    responses = iter([{}, {"current_through": "2026-12-04"}, current])
    monkeypatch.setattr(live, "status", lambda: next(responses))
    release.wait_for_application(CODE)
    assert delayed == [30, 30]
    for field in ("application_revision", "manifest_sha256", "active_generation"):
        monkeypatch.setattr(live, "status", lambda: {**current, field: "other"})
        with pytest.raises(ValueError):
            release.wait_for_application(CODE)
    delayed.clear()
    monkeypatch.setattr(live, "status", lambda: {})
    with pytest.raises(ValueError):
        release.wait_for_application(CODE)
    assert sum(delayed) == 900


def test_dispatch_checks_main_approval_and_account_capacity(monkeypatch):
    calls = []
    ref = f"Bet-Zero/nbatools/{release.WORKFLOW}@refs/heads/main"
    for key, value in dict(
        GITHUB_WORKFLOW_REF=ref,
        GITHUB_SHA=CODE,
        GITHUB_WORKFLOW_SHA=CODE,
        GITHUB_RUN_ID="33",
        OPERATION="activate",
        APPROVED_DECISION="a" * 64,
        CAPACITY=f"{int(datetime.now(UTC).timestamp())},5000000000,1000,20000",
    ).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(store, "code_revision", lambda: CODE)
    monkeypatch.setattr(release.policy, "check_main_revision", calls.append)
    monkeypatch.setattr(release.policy, "api", lambda url: url)
    monkeypatch.setattr(release.policy, "environment_audit", lambda: "policy")
    monkeypatch.setattr(release.policy, "check_approval", lambda a, b: calls.append((a, b)))
    assert release.authorize()[:2] == (CODE, "a" * 64)
    assert calls == [CODE, ("policy", "/actions/runs/33/approvals")]
    for field in (
        "GITHUB_WORKFLOW_REF",
        "GITHUB_SHA",
        "GITHUB_WORKFLOW_SHA",
        "GITHUB_RUN_ID",
        "OPERATION",
        "APPROVED_DECISION",
        "CAPACITY",
    ):
        with monkeypatch.context() as patch:
            patch.setenv(field, "untrusted")
            with pytest.raises(ValueError):
                release.authorize()


def test_bundle_must_match_the_independently_approved_index():
    qualification = store.encode(
        dict(
            worker_code=private.ORIGINAL,
            original_qualification=store.COMPLETE_QUALIFICATION,
            production_writes=0,
            candidate=APPROVED["candidate"],
        )
    )
    decision = private.preview_stage.decision(store.sha(qualification), "b" * 64, 300, 2)
    index = store.encode(dict(seed="a" * 64, historical="e" * 64, release=store.sha(decision)))
    values = [index, decision, qualification, store.sha(index)]
    assert private.unpack(*values)[1]["candidate"] == APPROVED["candidate"]
    for i in range(4):
        other = values[:]
        other[i] += "0" if i == 3 else b" "
        with pytest.raises(ValueError):
            private.unpack(*other)


@pytest.fixture
def active(monkeypatch):
    client = FakeR2Client()
    client.objects[POINTER] = release.BASE
    tag = client.head_object(Bucket=release.PUBLIC, Key=POINTER)["ETag"]
    monkeypatch.setattr(release, "BASE_ETAG_SHA", store.sha(tag.encode()))
    assert (
        store.sha(release.BASE)
        == "fb3b1cdb58c7febf9da47974760870bbb75012b568dda37ca7d0cd7c2f14e68f"
    )
    assert release.original(client).etag == tag
    monkeypatch.setattr(release, "_base_files", lambda client: None)
    monkeypatch.setattr(release, "_old_site", lambda code: None)
    return client, tag


def test_switch_and_exact_rollback_are_conditional_and_idempotent(active, monkeypatch):
    client, tag = active

    def healthy(code, generation, manifest, expected, *, observation):
        assert (code, generation, manifest, expected) == (CODE, GENERATION, MANIFEST, "answers")
        observation.update(served_at="now", cutoff="recent")
        return {"ok": True}

    monkeypatch.setattr(live, "verify", healthy)
    target = release._switch(client, APPROVED, CODE, tag, "answers")
    assert target["previous_generation_id"] == store.SEED
    assert client.objects[POINTER] == store.encode(target)
    with pytest.raises(ValueError):
        release.restore(client, dict(APPROVED, decision="b" * 64))
    for _ in range(2):
        release.restore(client, APPROVED)
    assert client.put_order == [POINTER, POINTER] and client.objects[POINTER] == release.BASE


def test_no_switch_without_matching_staging_record_recheck_and_old_answers(
    active, monkeypatch, tmp_path
):
    client, tag = active
    checked = []
    monkeypatch.setattr(
        release,
        "_candidate",
        lambda *args: (GENERATION, MANIFEST, tmp_path, lambda: checked.append("fresh")),
    )
    monkeypatch.setattr(release.daily_probe, "reference_samples", lambda root: {})
    answers = release.daily_probe.answer_fingerprint({})
    monkeypatch.setattr(live, "status", lambda: {})
    monkeypatch.setattr(live, "identity", lambda *args: checked.append("identity"))
    monkeypatch.setattr(release, "_old_site", lambda code: checked.append("answers"))
    monkeypatch.setattr(
        release.objects, "verify_r2_candidate", lambda *args: checked.append("bodies")
    )
    monkeypatch.setattr(release, "_switch", lambda *args: checked.append("switch"))
    usage = release.storage.Usage(datetime.now(UTC), 5_000_000_000, 1000, 150_000)
    args = client, tmp_path, APPROVED, CODE, {}, {}, usage
    with pytest.raises(FileNotFoundError):
        release.activate(*args)
    staged = dict(
        code=CODE, approved=APPROVED, answers=answers, predecessor=store.sha(release.BASE)
    )
    for key in staged:
        (tmp_path / "staged.json").write_bytes(store.encode({**staged, key: "other"}))
        with pytest.raises(ValueError):
            release.activate(*args)
    assert not checked and release.original(client).etag == tag
    (tmp_path / "staged.json").write_bytes(store.encode(staged))
    release.activate(*args)
    assert checked == ["identity", "bodies", "answers", "fresh", "switch"]


@pytest.mark.parametrize("elapsed", [0, 50, 65])
def test_restore_precedes_any_delay_and_counts_time_spent_verifying_files(
    active, monkeypatch, elapsed
):
    client, _ = active
    clock = iter([100, 100 + elapsed])
    steps = []
    monkeypatch.setattr(release.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(release.time, "sleep", lambda seconds: steps.append(seconds))
    monkeypatch.setattr(release, "restore", lambda *a, **kw: steps.append("restored"))
    monkeypatch.setattr(release, "_old_site", lambda code: steps.append(code))
    release.restore_and_verify(client, APPROVED, code=CODE)
    wait = release.QUERY_RATE_WINDOW_SECONDS + 1 - elapsed
    assert steps == ["restored", *([wait] if wait > 0 else []), CODE]


@pytest.mark.parametrize("problem", ["lost", "wrong", "competitor", "corrupt_prior"])
def test_bad_live_check_recovers_without_overwriting_other_writers(active, monkeypatch, problem):
    client, tag = active
    other = store.encode(release.pointer(APPROVED, "2026-12-20T00:00:00+00:00"))
    pauses = []

    def pause(seconds):
        assert client.objects[POINTER] == release.BASE
        pauses.append(seconds)

    monkeypatch.setattr(release.time, "sleep", pause)

    def fail(*args, **kwargs):
        if problem == "competitor":
            client.objects[POINTER] = other
        return {"ok": False}

    monkeypatch.setattr(live, "verify", fail)
    if problem == "lost":
        write = client.put_object

        def drop(**kwargs):
            reply = write(**kwargs)
            if len(client.put_order) == 1:
                raise TimeoutError("lost response")
            return reply

        monkeypatch.setattr(client, "put_object", drop)
    if problem == "corrupt_prior":

        def damaged(client):
            raise ValueError("Corrupt prior generation")

        monkeypatch.setattr(release, "_base_files", damaged)
    with pytest.raises((ValueError, release.objects.GenerationPublicationError)):
        release._switch(client, APPROVED, CODE, tag, "answers")
    if problem in {"lost", "wrong"}:
        assert client.objects[POINTER] == release.BASE and client.put_order == [POINTER, POINTER]
        assert len(pauses) == 1 and 0 < pauses[0] <= 61
    else:
        assert not pauses
        assert client.put_order == [POINTER]
        if problem == "competitor":
            assert client.objects[POINTER] == other


def test_only_production_and_the_reviewed_application_manifest_pair_can_pass():
    for url in ("https://untrusted.invalid/health", live.BASE_URL + "/internal"):
        with pytest.raises(ValueError):
            live.fetch(url, "GET", None, 1)
    now = datetime.now(UTC)
    fresh = dict(
        application_revision=CODE,
        active_generation=GENERATION,
        manifest_sha256=MANIFEST,
        checked_at=now.isoformat(),
    )
    live.identity(fresh, CODE, GENERATION, MANIFEST)
    for key in fresh:
        changed = (now - timedelta(minutes=3)).isoformat() if key == "checked_at" else "different"
        with pytest.raises(ValueError):
            live.identity(dict(fresh, **{key: changed}), CODE, GENERATION, MANIFEST)
