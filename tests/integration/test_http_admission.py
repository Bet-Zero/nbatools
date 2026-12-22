from __future__ import annotations

import threading
from http import HTTPStatus

import pytest
from fastapi.testclient import TestClient

from nbatools.http.admission_control import (
    IDLE_CLIENT_SWEEP_LIMIT,
    NATURAL_QUERY_BODY_MAX_BYTES,
    AdmissionController,
    AdmissionRejected,
    parse_and_validate_json_body,
    validate_json_budget,
)
from nbatools.http.api import app


def test_body_byte_limit_is_inclusive_and_uses_encoded_bytes() -> None:
    payload = b'{"query":"Jokic"}'
    exact = payload + b" " * (NATURAL_QUERY_BODY_MAX_BYTES - len(payload))

    assert parse_and_validate_json_body(exact, "/query") == {"query": "Jokic"}

    with pytest.raises(AdmissionRejected) as caught:
        parse_and_validate_json_body(exact + b" ", "/query")
    assert caught.value.status == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert caught.value.error == "payload_too_large"


def test_json_depth_four_is_allowed_and_five_is_rejected() -> None:
    validate_json_budget({"a": {"b": {"c": {"d": {}}}}})

    with pytest.raises(AdmissionRejected, match="maximum depth"):
        validate_json_budget({"a": {"b": {"c": {"d": {"e": {}}}}}})


def test_existing_feedback_envelope_fits_depth_budget() -> None:
    validate_json_budget(
        {"result": {"sections": {"summary": [{"player_name": "Nikola Jokic", "pts_avg": 25}]}}}
    )


def test_json_aggregate_member_and_array_budgets() -> None:
    validate_json_budget({f"k{index}": index for index in range(64)})
    validate_json_budget({"values": list(range(20))})

    with pytest.raises(AdmissionRejected, match="64 total members"):
        validate_json_budget({f"k{index}": index for index in range(65)})
    with pytest.raises(AdmissionRejected, match="20 total elements"):
        validate_json_budget({"a": list(range(11)), "b": list(range(10))})


def test_shared_query_rate_limit_returns_retry_after() -> None:
    controller = AdmissionController(
        query_limit=2,
        query_window_seconds=10,
        query_timeout_seconds=1,
    )

    assert controller.run_query("client", lambda: "one", now=0) == "one"
    assert controller.run_query("client", lambda: "two", now=1) == "two"
    with pytest.raises(AdmissionRejected) as caught:
        controller.run_query("client", lambda: "three", now=2)

    assert caught.value.status == HTTPStatus.TOO_MANY_REQUESTS
    assert caught.value.error == "rate_limited"
    assert caught.value.headers() == {"Retry-After": "8"}


def test_query_idle_sweep_is_bounded_and_preserves_an_active_window():
    controller = AdmissionController(query_limit=1, query_window_seconds=10)
    try:
        count = 3 * IDLE_CLIENT_SWEEP_LIMIT
        for idx in range(count):
            controller.run_query(f"idle-{idx}", lambda: None, now=0)
        controller.run_query("active", lambda: None, now=9)

        with pytest.raises(AdmissionRejected) as rejected:
            controller.run_query("active", lambda: None, now=10)
        assert rejected.value.headers() == {"Retry-After": "9"}
        assert len(controller._query_events) == count - IDLE_CLIENT_SWEEP_LIMIT + 1

        controller.run_query("new", lambda: None, now=11)
        controller.run_query("newer", lambda: None, now=12)
        assert list(controller._query_events) == ["active", "new", "newer"]
    finally:
        controller._executor.shutdown(wait=True)


def test_feedback_idle_sweep_keeps_active_reservations_and_rollback():
    controller = AdmissionController(feedback_limit=2, feedback_window_seconds=100)
    for idx in range(2 * IDLE_CLIENT_SWEEP_LIMIT):
        reservation = controller.reserve_feedback(f"idle-{idx}", now=0)
        reservation.commit()
    first = controller.reserve_feedback("active", now=90)
    first.commit()
    second = controller.reserve_feedback("active", now=99)
    assert len(controller._feedback_events) == 2 * IDLE_CLIENT_SWEEP_LIMIT + 1

    with pytest.raises(AdmissionRejected) as rejected:
        controller.reserve_feedback("active", now=100)
    assert rejected.value.headers() == {"Retry-After": "90"}
    assert len(controller._feedback_events) == IDLE_CLIENT_SWEEP_LIMIT + 1
    second.rollback()
    third = controller.reserve_feedback("active", now=101)
    third.commit()
    assert list(controller._feedback_events) == ["active"]
    assert controller.feedback_count("active") == 2


def test_natural_and_structured_share_concurrency_slots() -> None:
    controller = AdmissionController(
        max_concurrent_queries=1,
        query_limit=10,
        query_timeout_seconds=2,
    )
    started = threading.Event()
    release = threading.Event()

    def blocking_query() -> str:
        started.set()
        release.wait(1)
        return "done"

    thread = threading.Thread(target=lambda: controller.run_query("natural-client", blocking_query))
    thread.start()
    assert started.wait(1)

    with pytest.raises(AdmissionRejected) as caught:
        controller.run_query("structured-client", lambda: "queued")
    assert caught.value.error == "concurrency_limited"
    assert caught.value.headers() == {"Retry-After": "1"}
    assert "structured-client" not in controller._query_events

    release.set()
    thread.join(2)
    assert not thread.is_alive()


def test_timeout_keeps_slot_reserved_until_worker_finishes() -> None:
    controller = AdmissionController(
        max_concurrent_queries=1,
        query_limit=10,
        query_timeout_seconds=0.01,
    )
    release = threading.Event()

    with pytest.raises(AdmissionRejected) as caught:
        controller.run_query("slow", lambda: release.wait(1))
    assert caught.value.status == HTTPStatus.GATEWAY_TIMEOUT
    assert caught.value.error == "execution_timeout"

    with pytest.raises(AdmissionRejected) as blocked:
        controller.run_query("next", lambda: "too soon")
    assert blocked.value.error == "concurrency_limited"
    release.set()


def test_feedback_quota_counts_only_committed_acceptances() -> None:
    controller = AdmissionController(feedback_limit=2, feedback_window_seconds=100)
    first = controller.reserve_feedback("client", now=0)
    first.commit()
    rolled_back = controller.reserve_feedback("client", now=1)
    rolled_back.rollback()
    second = controller.reserve_feedback("client", now=2)
    second.commit()

    assert controller.feedback_count("client") == 2
    with pytest.raises(AdmissionRejected) as caught:
        controller.reserve_feedback("client", now=3)
    assert caught.value.error == "feedback_rate_limited"
    assert caught.value.headers() == {"Retry-After": "97"}


def test_fastapi_rejects_body_before_json_parsing() -> None:
    client = TestClient(app)
    valid = b'{"query":"Jokic"}'
    oversized = valid + b" " * (NATURAL_QUERY_BODY_MAX_BYTES - len(valid) + 1)

    response = client.post(
        "/query",
        content=oversized,
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert response.json()["error"] == "payload_too_large"


@pytest.mark.parametrize("comparison", [False, True])
def test_league_history_waits_within_deadline_and_keeps_small_queries_available(
    monkeypatch, comparison
):
    from contextvars import ContextVar

    from nbatools.engine import PlayerGameRequest
    from nbatools.engine.page import Page
    from nbatools.http import search

    base = dict(
        season="1996-97",
        end_season="2025-26",
        season_type="Regular Season",
        metric="pts",
        calculation="total",
    )
    full = Page(request=PlayerGameRequest(**base))
    if comparison:
        from nbatools.interpretation import interpret

        query = "Top 10 gains in points per game from regular season to playoffs from 2018-19 through 2025-26"
        full = Page(request=interpret(query)[0])
    marker = ContextVar("marker", default=None)
    called = []
    current = threading.get_ident()

    def observed(page):
        called.append(page)
        return marker.get(), threading.get_ident()

    monkeypatch.setattr(search, "answer", observed)
    gate = threading.Event()
    blocker = search._HISTORY.submit(gate.wait, 5)
    try:
        for small in (dict(player_ids=[2544]), dict(subject="team"), dict(end_season=None)):
            page = Page(request=PlayerGameRequest(**(base | small)))
            assert search._serve_page(page) == (None, current)
        immediate = AdmissionController(query_timeout_seconds=0.1)
        with pytest.raises(AdmissionRejected) as caught:
            immediate.run_query("large", lambda: search._serve_page(full))
        assert caught.value.error == "execution_timeout"
    finally:
        gate.set()
        blocker.result(timeout=5)

    token = marker.set("caller")
    try:
        value, worker = search._serve_page(full)
        assert value == "caller" and worker != current
    finally:
        marker.reset(token)
    assert called.count(full) == 1  # An expired job never enters the engine.
    assert search._serve_page(full) == (None, worker)
