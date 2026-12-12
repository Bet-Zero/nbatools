"""Public responses shared by local and hosted HTTP transports."""

from __future__ import annotations

from http import HTTPStatus
from typing import Any

from nbatools import __version__
from nbatools.http.admission_control import ADMISSION_CONTROLLER
from nbatools.http.query_feedback import handle_feedback_submission


def health_payload() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


def routes_payload() -> dict[str, list[str]]:
    return {"routes": ["structured-query"]}


def search_response(
    endpoint: str, body: dict[str, Any], client_id: str | None, deadline: float
) -> tuple[int, dict]:
    if endpoint == "/query":
        return engine_unavailable(client_id)
    from nbatools.http.search import run_search

    return ADMISSION_CONTROLLER.run_query(
        client_id, lambda: run_search(endpoint, body), deadline=deadline
    )


def engine_unavailable(client_id: str | None) -> tuple[int, dict[str, Any]]:
    """Do not dispatch, log, or echo the request while search is disabled."""
    if client_id is not None:
        ADMISSION_CONTROLLER.record_request(client_id)
    return HTTPStatus.SERVICE_UNAVAILABLE, {
        "ok": False,
        "error": "engine_unavailable",
        "detail": "Statistical search is unavailable.",
    }


def query_feedback_response(
    body: dict[str, Any],
    *,
    source_page: str | None = None,
    idempotency_key: str | None = None,
    client_id: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Count only new stored feedback against the submission quota."""
    reservation = ADMISSION_CONTROLLER.reserve_feedback(client_id) if client_id else None
    try:
        status, payload = handle_feedback_submission(
            body, source_page=source_page, idempotency_key=idempotency_key
        )
    except Exception:
        if reservation is not None:
            reservation.rollback()
        raise
    if reservation is not None:
        if payload.get("stored") and not payload.get("idempotent_replay"):
            reservation.commit()
        else:
            reservation.rollback()
    return status, payload
