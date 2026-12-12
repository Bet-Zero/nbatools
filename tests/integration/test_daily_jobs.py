from datetime import UTC, datetime
from pathlib import Path

import pytest

from tools import daily_jobs as jobs
from tools import daily_store as store


def at(stamp):
    return datetime.fromisoformat(stamp).replace(tzinfo=UTC)


@pytest.mark.parametrize(
    "stamp,expected",
    [
        ("2026-12-12T14:16", None),
        ("2026-12-12T14:17", 9),
        ("2026-12-12T18:16", 9),
        ("2026-12-12T18:17", 13),
        ("2026-07-12T13:17", 9),
        ("2026-07-12T17:17", 13),
    ],
)
def test_eastern_primary_and_retry_windows_across_dst(stamp, expected):
    slot, retry_of = jobs.slot("update", at(stamp))
    assert (slot.hour if slot else None) == expected
    assert (retry_of is not None) == (expected == 13)


def test_monitor_and_monthly_clock_are_utc():
    assert jobs.slot("monitor", at("2026-12-12T14:16"))[0] == at("2026-12-12T12:17")
    assert jobs.slot("monitor", at("2026-12-12T14:17"))[0] == at("2026-12-12T14:17")
    assert jobs.slot("restore", at("2026-12-01T11:42"))[0] is None
    assert jobs.slot("restore", at("2026-12-02T00:00"))[0] == at("2026-12-01T11:43")
    with pytest.raises(ValueError, match="timezone"):
        jobs.slot("monitor", datetime(2026, 1, 1))


@pytest.fixture
def rehearsal(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.setattr(store, "code_revision", lambda: "a" * 40)
    (tmp_path / store.MARKER).write_bytes(
        store.encode(dict(isolated=True, root=str(tmp_path), code="a" * 40))
    )
    (tmp_path / "core-observation.json").write_bytes(
        store.encode(dict(games_due=dict(checked_at=at("2026-12-12T13:47").isoformat())))
    )
    return tmp_path


@pytest.mark.parametrize("recover", [True, False])
def test_late_source_retry_when_needed_and_deduplicated(rehearsal, monkeypatch, recover):
    calls = []

    def attempt(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1 or not recover:
            raise ValueError("Late player source")
        return dict(state="verified")

    monkeypatch.setattr(jobs.update, "advance", attempt)

    def run(stamp):
        return jobs.run(rehearsal, "update", at=at(stamp), replay=rehearsal)

    morning = run("2026-12-12T14:20")
    assert morning["state"] == "failed" and not morning["notification_required"]
    assert "13:17" in morning["action"]
    assert run("2026-12-12T17:00") == morning
    retry = run("2026-12-12T18:19")
    assert retry["state"] == ("verified" if recover else "failed")
    assert retry["notification_required"] is not recover
    assert run("2026-12-12T21:00") == retry
    assert len(calls) == 2


def test_success_skips_second_slot_but_due_monitor_still_alerts(rehearsal, monkeypatch):
    monkeypatch.setattr(jobs.update, "advance", lambda *a, **kw: dict(state="unchanged"))
    monkeypatch.setattr(jobs.update, "monitor", lambda *a, **kw: dict(state="failed", due=["1"]))
    jobs.run(rehearsal, "update", at=at("2026-12-12T14:20"), replay=rehearsal)
    retry = jobs.run(rehearsal, "update", at=at("2026-12-12T18:30"), replay=rehearsal)
    assert retry["state"] == "retry_unnecessary"
    monitored = jobs.run(rehearsal, "monitor", at=at("2026-12-12T18:30"))
    assert monitored["notification_required"] and monitored["result"]["due"] == ["1"]


def test_monthly_clean_restore_reports_eight_hour_miss(rehearsal, monkeypatch):
    elapsed = iter((20, 20 + 8 * 3600 + 1))
    monkeypatch.setattr(jobs, "monotonic", lambda: next(elapsed))

    def clean(root, destination):
        assert root == rehearsal and isinstance(destination, Path) and not destination.exists()
        return dict(state="restored")

    monkeypatch.setattr(jobs.update, "clean_restore", clean)
    report = jobs.run(rehearsal, "restore", at=at("2026-12-01T11:44"))
    assert report["state"] == "failed" and report["notification_required"]
    assert "Eight-hour" in report["result"]["error"]
