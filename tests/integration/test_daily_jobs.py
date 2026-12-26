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
    assert jobs.slot("monitor", at("2026-12-12T14:46"))[0] == at("2026-12-12T12:47")
    assert jobs.slot("monitor", at("2026-12-12T14:47"))[0] == at("2026-12-12T14:47")
    assert jobs.slot("restore", at("2026-12-01T11:42"))[0] is None
    assert jobs.slot("restore", at("2026-12-02T00:00"))[0] == at("2026-12-01T11:43")
    with pytest.raises(ValueError, match="timezone"):
        jobs.slot("monitor", datetime(2026, 1, 1))


def test_missed_slot_detection_allows_handoff_and_both_update_slots(tmp_path):
    since = at("2026-12-01T11:00")

    def missing(stamp):
        return set(jobs.missed_slots(tmp_path, "a" * 40, since, at(stamp)))

    assert missing("2026-12-01T12:47") == set()
    assert missing("2026-12-01T18:46") == {"monitor"}
    assert missing("2026-12-01T18:47") == {"update", "monitor"}
    assert missing("2026-12-01T19:43") == {"update", "monitor", "restore"}
    assert missing("2027-01-01T05:00") == {"update", "monitor", "restore"}
    with pytest.raises(ValueError, match="handoff"):
        missing("2026-12-01T10:00")
    assert "update" in jobs.missed_slots(
        tmp_path, "a" * 40, at("2026-07-08T17:00"), at("2026-07-08T17:47")
    )


@pytest.mark.parametrize("morning", [True, False])
def test_only_protected_completed_claims_cover_maintenance_windows(rehearsal, monkeypatch, morning):
    vault = rehearsal / "private"
    since = at("2026-12-01T11:00")
    code = "a" * 40

    class Clock(datetime):
        @classmethod
        def now(cls, zone):
            return instant

    monkeypatch.setattr(jobs, "datetime", Clock)
    monkeypatch.setattr(jobs.update, "clean_restore", lambda *args: dict(state="restored"))

    def run(task):
        return jobs.run(
            rehearsal,
            task,
            scheduled=True,
            claims=vault,
            advance=lambda *a, **kw: dict(state="unchanged"),
            monitor=lambda *a, **kw: dict(state="healthy"),
        )

    instant = at("2026-12-01T11:50")
    assert run("restore")["state"] == "restored"
    instant = at("2026-12-01T16:48")
    assert run("monitor")["state"] == "healthy"
    instant = at("2026-12-01T14:20" if morning else "2026-12-01T18:20")
    assert run("update")["state"] == "unchanged"
    now = at("2026-12-01T19:47")
    assert jobs.missed_slots(vault, code, since, now) == {}
    with pytest.raises(ValueError, match="identity"):
        jobs.missed_slots(vault, "b" * 40, since, now)
    next_slot = at("2026-12-01T20:47")
    gaps = jobs.missed_slots(vault, code, since, next_slot)
    assert set(gaps) == {"monitor"}
    result = dict(state="failed", missed_slots=gaps)
    assert "scheduler" in jobs._incident("monitor", False, result)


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


@pytest.mark.parametrize(
    "stamp", ["2026-12-12T14:17", "2026-12-12T18:17", "2026-07-12T13:17", "2026-07-12T17:17"]
)
def test_update_slots_stagger_monitor_and_report_retryable_lock_conflicts(
    rehearsal, monkeypatch, stamp
):
    when = at(stamp)
    assert jobs.slot("update", when)[0] == when
    previous, _ = jobs.slot("monitor", when)
    assert previous != when
    with store.exclusive(rehearsal):
        delayed = jobs.run(rehearsal, "monitor", at=when)
    assert delayed["state"] == "busy" and delayed["retryable"] and delayed["notification_required"]
    assert not jobs._record(rehearsal, "monitor", previous, replay=True).exists()
    monkeypatch.setattr(jobs.update, "monitor", lambda *a, **kw: dict(state="healthy"))
    assert jobs.run(rehearsal, "monitor", at=when)["state"] == "healthy"


def test_late_contention_only_retries_the_unstarted_operation(rehearsal, monkeypatch):
    calls = []

    def attempt(root, checked):
        calls.append(checked)
        if len(calls) == 1:
            with store.exclusive(root), store.exclusive(root):
                pytest.fail("overlap")
        return dict(state="healthy")

    monkeypatch.setattr(jobs.update, "monitor", attempt)
    stamp = at("2026-12-12T14:47")
    delayed = jobs.run(rehearsal, "monitor", at=stamp)
    assert delayed["state"] == "busy" and delayed["retryable"]
    for _ in range(2):
        assert jobs.run(rehearsal, "monitor", at=stamp)["state"] == "healthy"
    assert calls == [stamp, stamp]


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


def test_simulated_slots_cannot_suppress_actual_checks_or_retries(rehearsal, monkeypatch):
    class Clock(datetime):
        current = at("2026-12-12T14:20")

        @classmethod
        def now(cls, tz):
            return cls.current

    monkeypatch.setattr(jobs, "datetime", Clock)
    monkeypatch.setattr(
        jobs.update, "monitor", lambda _, checked: dict(state="healthy" if checked else "failed")
    )
    monkeypatch.setattr(
        jobs.update,
        "advance",
        lambda _, replay, exact: dict(state="verified" if replay else "failed"),
    )
    assert jobs.run(rehearsal, "monitor", at=Clock.current)["state"] == "healthy"
    assert jobs.run(rehearsal, "monitor")["state"] == "failed"
    assert jobs.run(rehearsal, "update", at=Clock.current, replay=rehearsal)["state"] == "verified"
    assert jobs.run(rehearsal, "update")["state"] == "failed"
    Clock.current = at("2026-12-12T18:20")
    retry = jobs.run(rehearsal, "update")
    assert retry["state"] == "failed" and retry["notification_required"]
    assert (
        jobs.run(rehearsal, "update", at=Clock.current, replay=rehearsal)["state"]
        == "retry_unnecessary"
    )


def test_malformed_claim_alerts_instead_of_returning_success(rehearsal, monkeypatch):
    morning = at("2026-12-12T14:20")
    monkeypatch.setattr(jobs.update, "advance", lambda *a, **kw: dict(state="unchanged"))
    valid = jobs.run(rehearsal, "update", at=morning, replay=rehearsal)
    path = jobs._record(rehearsal, "update", jobs.slot("update", morning)[0], replay=True)
    for broken in (
        dict(state="verified"),
        dict(valid, target="r2"),
        dict(valid, task="restore"),
        dict(valid, code="b" * 40),
        dict(valid, slot=morning.isoformat()),
        dict(valid, replay=1),
        dict(valid, result=dict(state="failed")),
        dict(valid, checked_at="unknown"),
    ):
        path.write_bytes(store.encode(broken))
        for stamp in (morning, at("2026-12-12T18:20")):
            result = jobs.run(rehearsal, "update", at=stamp, replay=rehearsal)
            assert result["state"] == "failed" and result["notification_required"]
            assert "claim" in result["action"] and store.read(path) == broken


def test_minutes_conflict_survives_both_claims_without_changing_retry(rehearsal, monkeypatch):
    from tools.daily_data_trial import GameMinutesMismatch

    def attempt(*args, **kwargs):
        raise GameMinutesMismatch("0022600432")

    monkeypatch.setattr(jobs.update, "advance", attempt)
    for time, notify in [("14:20", False), ("18:20", True)]:
        outcome = jobs.run(rehearsal, "update", at=at("2026-12-12T" + time), replay=rehearsal)
        assert outcome["state"] == "failed"
        assert outcome["notification_required"] is notify
        assert outcome["result"]["minutes_game_id"] == "0022600432"


def test_recovery_scope_and_reason_survive_both_claims_without_raw_provider_details(
    rehearsal, monkeypatch
):
    from tools.daily_data_trial import GameRecoveryError

    def attempt(*args, **kwargs):
        try:
            raise ValueError("secret header and private body")
        except ValueError as exc:
            raise GameRecoveryError(["0022600432", "0022600154"], "aggregate") from exc

    monkeypatch.setattr(jobs.update, "advance", attempt)
    for time, notify in [("14:20", False), ("18:20", True)]:
        outcome = jobs.run(rehearsal, "update", at=at("2026-12-12T" + time), replay=rehearsal)
        assert outcome["state"] == "failed" and outcome["notification_required"] is notify
        assert outcome["result"]["recovery_games"] == ["0022600154", "0022600432"]
        assert outcome["result"]["recovery_reason"] == "aggregate"
        assert "private" not in str(outcome) and "secret" not in str(outcome)
