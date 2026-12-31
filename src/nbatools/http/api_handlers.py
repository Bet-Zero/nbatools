"""Public responses shared by local and hosted HTTP transports."""

from __future__ import annotations

from contextlib import nullcontext
from typing import Any

from nbatools import __version__
from nbatools.data.candidate_preview import ColdQualification
from nbatools.http.admission_control import (
    ADMISSION_CONTROLLER,
    BODY_LIMITS,
    MAX_JSON_ARRAY_ELEMENTS,
    MAX_JSON_DEPTH,
    MAX_JSON_OBJECT_MEMBERS,
    STRUCTURED_JSON_LIMITS,
)
from nbatools.http.query_feedback import handle_feedback_submission


def health_payload() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


def routes_payload() -> dict[str, Any]:
    from nbatools.engine.analysis import AnalysisRequest
    from nbatools.engine.models import PlayerGameRequest
    from nbatools.engine.page import Page
    from nbatools.engine.study.models import StudyRequest

    def limits(path, maxima):
        depth, members, items = maxima
        return dict(bytes=BODY_LIMITS[path], depth=depth, object_members=members, array_items=items)

    page = Page.model_json_schema()["properties"]
    page["request"] = {
        "description": "The resolved request from request_schema, analysis_schema or study_schema."
    }
    from nbatools.engine.exploration import BoxRequest

    schema = PlayerGameRequest.model_json_schema()
    analysis = AnalysisRequest.model_json_schema()
    # The first requested column supplies these fields when omitted.
    analysis["required"] = [k for k in analysis["required"] if k not in {"metric", "calculation"}]
    return {
        "routes": ["structured-query", "query"],
        "request_schema": schema,
        "analysis_schema": analysis,
        "study_schema": StudyRequest.model_json_schema(),
        "operations": {
            "query": {
                "method": "POST",
                "body": {"query": "One basketball question"},
                "optional": {"page_size": page["page_size"]},
                "limits": limits(
                    "/query", (MAX_JSON_DEPTH, MAX_JSON_OBJECT_MEMBERS, MAX_JSON_ARRAY_ELEMENTS)
                ),
            },
            "structured-query": {
                "method": "POST",
                "body": "Send either request schema, a page or an identities lookup.",
                "page": page,
                "pagination": "Send the result generation with offsets and zero-based drills. "
                "In a drill, offset counts games. A changed generation returns HTTP 409.",
                "interpret": "Resolve one question without calculating statistics. "
                "Optionally include previous with a resolved request for one contextual edit.",
                "box": BoxRequest.model_json_schema(),
                "identities": {k: schema["properties"][k] for k in ("season", "season_type")},
                "limits": limits("/structured-query", STRUCTURED_JSON_LIMITS),
            },
        },
    }


def search_response(
    endpoint: str,
    body: dict[str, Any],
    client_id: str | None,
    deadline: float,
    *,
    qualification: ColdQualification | None = None,
) -> tuple[int, dict]:
    from nbatools.http.search import run_search

    def search():
        with qualification or nullcontext():
            return run_search(endpoint, body)

    return ADMISSION_CONTROLLER.run_query(client_id, search, deadline=deadline)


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
