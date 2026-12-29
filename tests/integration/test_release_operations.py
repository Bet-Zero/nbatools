"""Two actual slot claims with a disposable Git history and a replaceable website."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from tests.integration.test_release_eligibility import (  # noqa: F401
    GENERATION,
    evidence,
    history,
    initial_history,
)
from tools import daily_store as store
from tools import daily_watch as watch
from tools import daily_worker as worker
from tools import live_service
from tools import release_contract as model


@pytest.mark.parametrize(
    "start,then,expected,calls",
    [
        ("legacy", None, ("healthy", "unchanged", "retry_unnecessary"), 1),
        ("site", None, ("healthy", "unchanged", "retry_unnecessary"), 1),
        ("fix", None, ("healthy", "unchanged", "retry_unnecessary"), 1),
        ("first", None, ("failed", "failed", "failed"), 0),
        ("reviewed", None, ("failed", "failed", "failed"), 0),
        ("unmerged", None, ("failed", "failed", "failed"), 0),
        ("future", None, ("failed", "failed", "failed"), 0),
        ("incompatible", None, ("failed", "failed", "failed"), 0),
        ("format2", None, ("failed", "failed", "failed"), 0),
        ("legacy2", None, ("failed", "failed", "failed"), 0),
        ("wrong_generation", None, ("healthy", "failed", "unchanged"), 1),
        ("wrong_manifest", None, ("healthy", "failed", "unchanged"), 1),
        ("invalid_pair", None, ("healthy", "failed", "unchanged"), 1),
        ("site", "fix", ("healthy", "failed", "unchanged"), 2),
        ("fix", "site", ("healthy", "failed", "unchanged"), 2),
        ("site", "legacy", ("healthy", "failed", "unchanged"), 2),
    ],
)
def test_scheduled_day(history, evidence, start, then, expected, calls, tmp_path, monkeypatch):  # noqa: F811
    """S1–S4 and F2–F4. Never reapprove a changed alias within one operation."""
    h = history
    h.incompatible = h.commit(model.CONTRACT, b'{"format":2,"website_accepts":[2]}')
    event = h.incompatible
    h.future = h.commit("app", b"after event")
    h.git("switch", "-qc", "unmerged")
    h.unmerged = h.commit("app", b"open PR")
    h.format2 = h.site
    h.legacy2 = h.legacy
    h.wrong_generation = h.wrong_manifest = h.invalid_pair = h.site
    code = h.incompatible if start in {"format2", "legacy2"} else h.worker
    evidence.live = getattr(h, start)
    monkeypatch.setattr(store, "code_revision", lambda: code)
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.setenv("GITHUB_SHA", event)
    root, vault = tmp_path / "worker", tmp_path / "private"
    root.mkdir()
    pointer = dict(
        schema_version=1,
        generation_id=GENERATION,
        manifest_sha256="f" * 64,
        receipt_sha256=worker.CLOCKS_QUALIFICATION,
        previous_generation_id=None,
        published_at="2026-12-26T15:00:00+00:00",
    )
    store._finish_seed(root, code, pointer)

    def save(root, path):
        path.write_bytes(b"fixture")
        return dict(sha256=store.digest(path), generation=GENERATION, code_sha=code)

    monkeypatch.setattr(worker.handoff, "checkpoint", save)
    worker.initialize(root, vault)
    before = (vault / worker.HEAD).read_bytes()
    monkeypatch.setattr(store, "verified_state", lambda root, code: (pointer, None, None))
    monkeypatch.setattr(store, "verified_active", lambda root, code: pointer)
    monkeypatch.setattr(store, "archive_pins", lambda path: ("f" * 64, "c" * 64))
    monkeypatch.setattr(worker.publication, "SCHEDULED_BUCKET", "fixture")
    monkeypatch.setattr(worker.update, "monitor", lambda *args, **kwargs: dict(state="healthy"))
    monkeypatch.setattr(watch, "inspect", lambda *args: (pointer, {}))
    monkeypatch.setattr(watch, "_expected", lambda *args: "c" * 64)
    monkeypatch.setattr(watch, "gaps", lambda *args: {})
    contacted = []

    def acquire(root, **kwargs):
        contacted.append(evidence.live)
        if then:
            evidence.live = getattr(h, then)
        return dict(state="unchanged")

    def probe(site, generation, manifest, answers, *, observation):
        live_service.identity(live_service.status(), site, generation, manifest)
        assert answers == "c" * 64
        if observation is not None:
            observation.update(cutoff="2026-12-26")
        return dict(ok=True)

    monkeypatch.setattr(live_service, "verify", probe)
    monkeypatch.setattr(worker.update, "advance", acquire)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.at

    monkeypatch.setattr(worker.jobs, "datetime", Clock)

    def slot(hour):
        Clock.at = datetime(2026, 12, 27, hour, 18, tzinfo=UTC)
        env = dict(
            repository=worker.REPOSITORY,
            ref="refs/heads/main",
            sha=event,
            worker_sha=code,
            workflow_ref=f"{worker.REPOSITORY}/{worker.WORKFLOW_PATH}@refs/heads/main",
            run_attempt="1",
            run_id=str(hour),
            event_name="schedule",
            schedule=f"17 {hour - 5} * * *",
        )
        scheduled = worker.Scheduled(object(), "fixture", env, lambda: True, event)
        result = worker.run(root, vault, "update", scheduled=scheduled)
        if result["state"] == "unchanged":
            claim = store.read(
                worker.jobs._record(vault, "update", worker.jobs.slot("update", Clock.at)[0])
            )
            assert claim["result"]["website"] == evidence.live
            assert claim["code"] == code and claim["production_writes"] == 0
        if result["state"] == "failed":
            assert result["failure_stage"] == ("verification" if then else "eligibility")
        return result["state"]

    if calls:
        monitor = watch.monitor(None, None, SimpleNamespace(revision=code))
        assert monitor["website"] == evidence.live
        state = monitor["state"]
    else:
        with pytest.raises(ValueError):
            watch.monitor(None, None, SimpleNamespace(revision=code))
        state = "failed"
    bad = {
        "wrong_generation": dict(active_generation="daily-current-" + "3" * 24),
        "wrong_manifest": dict(manifest_sha256="e" * 64),
        "invalid_pair": dict(active_generation=None, manifest_sha256=42),
    }.get(start)
    if bad:
        # The first morning reply conflicts with the durable snapshot. All later replies agree.
        status = live_service.status
        replies = [bad]
        monkeypatch.setattr(
            live_service, "status", lambda: status() | (replies.pop() if replies else {})
        )
    morning = slot(14)
    if bad:
        assert not contacted
    assert (state, morning, slot(18)) == expected
    assert len(contacted) == calls
    approvals = [getattr(h, start), *contacted] if calls else []
    if start in ("wrong_generation", "wrong_manifest"):
        approvals.insert(1, h.site)
    assert evidence.checked == approvals
    assert (
        store.read(root / store.POINTER) == pointer and (vault / worker.HEAD).read_bytes() == before
    )
