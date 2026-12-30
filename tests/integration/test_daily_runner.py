"""Exercise the permanent GitHub boundary without credentials, alerts or a cloud call."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from tools import daily_runner as runner
from tools import daily_watch as watch
from tools import schedule_release as install

CODE = "a" * 40
HEAD = "e" * 40
STAMP = "2026-12-22T14:12:20.514210+00:00"
BIND = install.Binding(
    CODE,
    "12345",
    "b" * 64,
    "daily-current-" + "c" * 24,
    "d" * 64,
    STAMP,
)
NOW = datetime(2026, 12, 22, 20, tzinfo=UTC)


@pytest.fixture
def main(monkeypatch):
    for key, value in dict(
        REVIEWED_CODE=CODE,
        GITHUB_SHA=HEAD,
        GITHUB_JOB="maintenance",
        ACTIVATION=BIND.activation,
        APPROVED_DECISION=BIND.decision,
        FIRST_GENERATION=BIND.generation,
        FIRST_MANIFEST=BIND.manifest,
        FIRST_PUBLISHED_AT=STAMP,
        GITHUB_EVENT_NAME="schedule",
        SLOT="17 9 * * *",
        OPERATION="",
        GITHUB_RUN_ID="121",
        GITHUB_REPOSITORY="Bet-Zero/nbatools",
        GITHUB_REF="refs/heads/main",
        GITHUB_WORKFLOW_REF=f"Bet-Zero/nbatools/{install.WORKFLOW_PATH}@refs/heads/main",
        GITHUB_WORKFLOW_SHA=HEAD,
        GITHUB_RUN_ATTEMPT="1",
    ).items():
        monkeypatch.setenv(key, value)
    event = dict(
        id=121,
        repository={"full_name": "Bet-Zero/nbatools"},
        actor=dict(id=install.policy.OWNER_ID),
        head_branch="main",
        head_sha=HEAD,
        path=install.WORKFLOW_PATH,
        event="schedule",
        run_attempt=1,
    )
    monkeypatch.setattr(install.daily_access, "check_environment", lambda: None)
    monkeypatch.setattr(install.policy, "api", lambda path: event)
    monkeypatch.setattr(install.store, "code_revision", lambda: CODE)
    monkeypatch.setattr(install.store, "QUALIFIED", install.store.QUALIFIED.copy())

    def read(cmd, **opts):
        assert cmd == ["git", "show", f"{HEAD}:{install.WORKFLOW_PATH}"]
        return BIND.render().encode()

    def check(cmd, **opts):
        assert cmd == ["git", "merge-base", "--is-ancestor", CODE, HEAD] and opts["check"]

    monkeypatch.setattr(install, "subprocess", SimpleNamespace(check_output=read, run=check))
    return event


def test_enrollment_binds_private_worker_to_the_exact_prior_production_pointer(main, tmp_path):
    binding = install.authorize("update")
    assert binding == BIND
    store = install.store
    store._write_once(tmp_path / "qualification.json", store.encode(binding.approved))
    pointer = store.previous_pointer(
        tmp_path, dict(base_receipt_sha256=binding.pointer["receipt_sha256"])
    )
    assert pointer == binding.pointer and pointer["previous_generation_id"] == store.SEED
    assert pointer["generation_id"] == BIND.generation
    assert pointer["manifest_sha256"] == BIND.manifest
    with pytest.raises(ValueError):
        install.authorize("initialize")


@pytest.mark.parametrize(
    "field",
    [
        "GITHUB_WORKFLOW_REF",
        "GITHUB_RUN_ATTEMPT",
        "GITHUB_REF",
        "FIRST_MANIFEST",
        "REVIEWED_CODE",
        "GITHUB_SHA",
        "GITHUB_JOB",
        "SLOT",
        "OPERATION",
        "APPROVED_DECISION",
        "GITHUB_REPOSITORY",
    ],
)
def test_substitution_or_untrusted_event_cannot_admit_publisher(main, monkeypatch, field):
    monkeypatch.setenv(field, "0" * 64 if field == "FIRST_MANIFEST" else "other")
    with pytest.raises(ValueError):
        install.authorize("update")


def test_github_run_and_checkout_have_distinct_authenticated_roles(main, monkeypatch):
    main["head_sha"] = CODE
    with pytest.raises(ValueError):
        install.authorize("update")
    main["head_sha"] = HEAD
    monkeypatch.setattr(
        install.subprocess, "check_output", lambda *a, **k: BIND.render().encode() + b" "
    )
    with pytest.raises(ValueError):
        install.authorize("update")


def test_manual_gate_is_verification_or_one_time_enrollment_only(main, monkeypatch):
    main["event"] = "workflow_dispatch"
    monkeypatch.setenv("GITHUB_EVENT_NAME", main["event"])
    monkeypatch.setenv("OPERATION", "verify")
    monkeypatch.setenv("SLOT", "")
    called = []
    monkeypatch.setattr(install, "confirm", called.append)
    assert install.authorize("restore") == BIND
    for mode in ("update", "initialize", "monitor"):
        with pytest.raises(ValueError):
            install.authorize(mode)
    monkeypatch.setenv("OPERATION", "initialize")
    assert install.authorize("initialize") == BIND and called == [BIND]
    with pytest.raises(ValueError):
        install.authorize("update")
    main["actor"] = {"id": 1}
    with pytest.raises(ValueError):
        install.authorize("initialize")


@pytest.mark.parametrize(
    "field", ["revision", "activation", "decision", "published_at", "generation", "manifest"]
)
def test_registration_rejects_executable_input(field):
    with pytest.raises(ValueError):
        replace(BIND, **{field: "abc\n  malicious: true"}).render()


def test_activation_must_be_successful_reviewed_and_cover_exact_switch(monkeypatch):
    run = dict(
        path=install.release.WORKFLOW,
        repository={"full_name": install.policy.REPOSITORY},
        event="workflow_dispatch",
        id=12345,
        head_branch="main",
        head_sha=CODE,
        run_attempt=1,
        status="completed",
        conclusion="success",
        display_title=install.TITLE + BIND.decision,
        run_started_at="2026-12-22T14:00:00Z",
        updated_at="2026-12-22T14:14:00Z",
    )
    calls = []
    monkeypatch.setattr(
        install.policy, "api", lambda path: run if not path.endswith("approvals") else path
    )
    monkeypatch.setattr(install.policy, "environment_audit", lambda: "policy")
    monkeypatch.setattr(
        install.policy, "check_approval", lambda env, approvals: calls.append((env, approvals))
    )
    install.confirm(BIND)
    assert calls == [("policy", "/actions/runs/12345/approvals")]
    for key, value in (
        ("head_sha", HEAD),
        ("updated_at", "2026-12-20T00:00:00Z"),
        ("conclusion", "cancelled"),
        ("display_title", "Other"),
        ("run_attempt", 2),
    ):
        with monkeypatch.context() as m:
            m.setitem(run, key, value)
            with pytest.raises(ValueError):
                install.confirm(BIND)


def test_missed_monitor_or_retry_is_not_evidence_of_a_healthy_day(tmp_path, monkeypatch):
    start = datetime.fromisoformat(STAMP)
    head = dict(initialized_at=STAMP, code_sha=CODE)
    monkeypatch.setattr(watch, "delivered", lambda *args, **kwargs: False)
    assert watch.gaps(tmp_path, head, start + timedelta(minutes=1)) == {}
    assert set(watch.gaps(tmp_path, head, NOW)) == {"update", "monitor"}
    monkeypatch.setattr(watch, "delivered", lambda *args, **kwargs: True)
    assert set(watch.gaps(tmp_path, head, NOW)) == {"update"}
    assert watch.gaps(tmp_path, head, NOW - timedelta(hours=1)) == {}


def test_monthly_drill_requires_the_scheduled_success_not_an_owner_run(monkeypatch):
    due = datetime(2027, 1, 1, 11, 43, tzinfo=UTC)
    cron = "43 11 1 * *"
    run = dict(
        event="schedule",
        head_branch="main",
        path=install.WORKFLOW_PATH,
        run_attempt=1,
        display_title="NBA Tools · " + cron,
        created_at=(due + timedelta(minutes=26)).isoformat(),
        conclusion="success",
    )
    monkeypatch.setattr(watch, "_runs", lambda day: [run])
    assert watch.delivered(cron, due, success=True)
    for key, value in (
        ("event", "workflow_dispatch"),
        ("conclusion", "failure"),
        ("run_attempt", 2),
        ("created_at", (due + timedelta(hours=3)).isoformat()),
    ):
        with monkeypatch.context() as m:
            m.setitem(run, key, value)
            assert not watch.delivered(cron, due, success=True)


def test_monitor_delivery_may_cross_midnight_utc(monkeypatch):
    due = datetime(2026, 12, 31, 22, 47, tzinfo=UTC)
    arrived = due + timedelta(minutes=90)
    cron = "47 */2 * * *"
    run = dict(
        event="schedule",
        head_branch="main",
        path=install.WORKFLOW_PATH,
        run_attempt=1,
        display_title="NBA Tools · " + cron,
        created_at=arrived.isoformat(),
        conclusion="success",
    )
    monkeypatch.setattr(watch, "_runs", lambda day: [run] if day == arrived.date() else [])
    assert watch.delivered(cron, due, success=False)
    assert not watch.delivered(cron, due - timedelta(hours=2), success=False)


def test_afternoon_shortcut_requires_a_durable_successful_morning_claim(monkeypatch, tmp_path):
    head = dict(code_sha=CODE)
    monkeypatch.setattr(watch, "inspect", lambda reader, work: (head, {}))
    claim = {}
    monkeypatch.setattr(runner.jobs, "_claim", lambda *args: claim)
    for state in ("verified", "unchanged", "busy", "pending", "failed"):
        claim["state"] = state
        assert runner._already_complete(None, tmp_path, NOW) == (state in ("verified", "unchanged"))
    claim["state"] = "verified"
    head["transaction"] = {}
    assert not runner._already_complete(None, tmp_path, NOW)


def test_owner_notice_is_actionable_but_never_reproduces_raw_provider_errors(tmp_path, monkeypatch):
    path = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
    monkeypatch.setenv("GITHUB_RUN_ID", "45")
    monkeypatch.setattr(
        runner.live_service, "status", lambda: dict(status="stale", current_through="2026-12-20")
    )
    result = dict(
        state="failed",
        failure_stage="acquisition",
        notification_required=False,
        result={"error": "internal provider detail"},
    )
    assert runner.report("update", result) == 0
    assert "1:17 p.m." in path.read_text()
    assert runner.report("update", dict(result, notification_required=True)) == 1
    assert runner.report("update", dict(result, failure_stage="publication")) == 1
    assert runner.report("update", dict(state="unchanged"), warning=True) == 1
    text = path.read_text()
    assert "internal provider detail" not in text
    assert all(
        s in text for s in ("delayed", "2026-12-20", "runs/45", "free limit", "last verified")
    )


def test_clock_notice_only_exposes_valid_game_id_for_qualification(tmp_path, monkeypatch):
    summary = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("GITHUB_RUN_ID", "45")
    monkeypatch.setattr(
        runner.live_service, "status", lambda: dict(status="stale", current_through="2026-12-22")
    )
    result = dict(
        state="failed",
        failure_stage="acquisition",
        notification_required=True,
        result=dict(minutes_game_id="0022600432", error="private detail"),
    )
    assert runner.report("update", result) == 1
    assert runner.report("update", dict(result, notification_required=False)) == 0
    assert runner.report("update", dict(result, failure_stage="publication")) == 1
    result["result"]["minutes_game_id"] = "0022600432\nprivate detail"
    assert runner.report("update", result) == 1
    text = summary.read_text()
    assert text.count("Player minutes in game 0022600432") == 2
    assert "private detail" not in text


def test_recovery_notice_accepts_only_public_game_and_controlled_reason(tmp_path, monkeypatch):
    summary = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("GITHUB_RUN_ID", "45")
    monkeypatch.setattr(
        runner.live_service, "status", lambda: dict(status="stale", current_through="2026-12-22")
    )
    result = dict(
        state="failed",
        failure_stage="acquisition",
        notification_required=True,
        result=dict(
            recovery_game_id="0022600154",
            recovery_reason="aggregate",
            recovery_games=["0022600154", "0022600432"],
            error="private body",
        ),
    )
    assert runner.report("update", result) == 1
    assert runner.report("update", dict(result, failure_stage="publication")) == 1
    result["result"]["recovery_games"][1] = "private body"
    assert runner.report("update", result) == 1
    result["result"]["recovery_reason"] = "private body"
    assert runner.report("update", result) == 1
    text = summary.read_text()
    assert text.count("0022600154") == 2 and text.count("0022600432") == 1
    assert "season totals" in text and "private" not in text


def test_only_exact_scheduler_definition_can_approve_lineage(main, monkeypatch):
    pin = "7" * 64
    monkeypatch.setenv("APPROVED_LINEAGE_SHA256", pin)
    with pytest.raises(ValueError, match="exact scheduler"):
        install.authorize("update")
    migrated = replace(BIND, lineage_sha256=pin)
    expected = migrated.render().encode()
    assert (
        expected.replace(f'      APPROVED_LINEAGE_SHA256: "{pin}"\n'.encode(), b"")
        == BIND.render().encode()
    )
    monkeypatch.setattr(install.subprocess, "check_output", lambda *args, **kwargs: expected)
    assert install.authorize("update") == migrated
    monkeypatch.setenv("APPROVED_LINEAGE_SHA256", "8" * 64)
    with pytest.raises(ValueError, match="exact scheduler"):
        install.authorize("update")
    with pytest.raises(ValueError, match="lineage approval"):
        replace(BIND, lineage_sha256="unknown").render()


@pytest.mark.parametrize("operation", ["monitor", "restore"])
@pytest.mark.parametrize(
    "replacement", [None, "website", "initial generation", "initial manifest", "answers"]
)
def test_live_checks_bind_website_separately_from_backup(
    operation, replacement, tmp_path, monkeypatch, main
):
    from tools import release_eligibility as gate

    site = "7" * 40
    calls = []
    samples = {"a": "b"}
    digest = watch.live_service.probe.answer_fingerprint(samples)
    head = dict(BIND.pointer, code_sha=CODE, answers_sha256=digest)

    def status():
        return dict(
            application_revision="8" * 40 if replacement == "website" and len(calls) > 1 else site,
            checked_at=datetime.now(UTC).isoformat(),
            active_generation="daily-current-" + "b" * 24
            if not calls and replacement == "initial generation"
            else BIND.generation,
            manifest_sha256="c" * 64
            if not calls and replacement == "initial manifest"
            else BIND.manifest,
        )

    def verify(sha, generation, manifest, answers, *, observation):
        calls.append((sha, generation, manifest, answers))
        if observation is not None:
            observation.update(cutoff="2026-12-21")
        return dict(ok=replacement != "answers")

    monkeypatch.setattr(
        gate, "qualify", lambda website, updater, event: calls.append((website, updater, event))
    )
    monkeypatch.setattr(watch.live_service, "status", status)
    monkeypatch.setattr(watch.live_service, "verify", verify)
    monkeypatch.setattr(watch, "inspect", lambda *args: (head, {}))
    monkeypatch.setattr(watch, "_expected", lambda *args: digest)
    monkeypatch.setattr(watch, "gaps", lambda *args: {})
    monkeypatch.setattr(watch, "latest", lambda *args: "pin")
    monkeypatch.setattr(watch.worker, "_load", lambda *args, **kw: (BIND.pointer, None))
    monkeypatch.setattr(
        watch.worker.update,
        "clean_restore",
        lambda *args: dict(
            state="restored",
            probe=dict(cutoff="2026-12-21", answers={} if replacement == "answers" else samples),
        ),
    )

    def restore(pin, vault):
        assert pin == "pin"
        watch.store._write_once(vault / watch.worker.HEAD, watch.store.encode(head))

    reader = SimpleNamespace(restore=restore)
    check = getattr(watch, operation)
    if replacement in ("initial generation", "initial manifest"):
        with pytest.raises(gate.EvidenceError, match="Initial website snapshot"):
            check(reader, tmp_path, BIND)
        assert calls == [(site, CODE, HEAD)]
        if operation == "restore":
            assert (tmp_path / "restored" / watch.worker.HEAD).is_file()
        return
    if replacement == "answers" and operation == "restore":
        with pytest.raises(ValueError, match="differs from its published samples"):
            check(reader, tmp_path, BIND)
        assert calls == [(site, CODE, HEAD)]
        return
    if replacement:
        with pytest.raises(ValueError, match="Incorrect production"):
            check(reader, tmp_path, BIND)
    else:
        assert check(reader, tmp_path, BIND)["state"] == (
            "healthy" if operation == "monitor" else "restored"
        )
    assert calls == [(site, CODE, HEAD), (site, BIND.generation, BIND.manifest, digest)]


def test_missing_ci_does_not_suppress_independent_recovery(monkeypatch, tmp_path, main):
    samples = {"a": "b"}
    digest = watch.live_service.probe.answer_fingerprint(samples)
    head = dict(BIND.pointer, code_sha=CODE, answers_sha256=digest)
    calls = []

    def restore(pin, vault):
        calls.append("worker")
        watch.store._write_once(vault / watch.worker.HEAD, watch.store.encode(head))

    def clean(*args):
        calls.append("serving")
        return dict(state="restored", probe=dict(cutoff="2026-12-21", answers=samples))

    def offline(updater, event):
        assert (updater, event) == (CODE, HEAD)
        raise runner.EvidenceError("CI unavailable")

    monkeypatch.setattr(watch.Website, "approved", offline)
    monkeypatch.setattr(watch, "latest", lambda *args: "pin")
    monkeypatch.setattr(watch.worker, "_load", lambda *args, **kw: (BIND.pointer, None))
    monkeypatch.setattr(watch.worker.update, "clean_restore", clean)
    with pytest.raises(runner.EvidenceError, match="CI unavailable"):
        watch.restore(SimpleNamespace(restore=restore), tmp_path, BIND)
    assert calls == ["worker", "serving"]


def test_monitor_reports_only_a_complete_verified_website_sha(tmp_path, monkeypatch):
    summary = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    for site in (HEAD, HEAD + "\nprivate details", HEAD[:8], None):
        assert runner.report("monitor", dict(state="healthy", website=site)) == 0
    assert summary.read_text().count("Website release") == 1
    assert HEAD in summary.read_text() and "private" not in summary.read_text()
