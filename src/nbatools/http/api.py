"""Local HTTP API for the website, data status and feedback."""

from __future__ import annotations

import os
import secrets
import time
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from nbatools import __version__
from nbatools.data.freshness import build_freshness_info
from nbatools.http import api_ui
from nbatools.http.admission_control import (
    AdmissionRejected,
    RequestBodyBudgetMiddleware,
    admission_controls_enabled,
    client_identifier,
)
from nbatools.http.api_handlers import (
    health_payload,
    query_feedback_response,
    routes_payload,
    search_response,
)
from nbatools.http.public_errors import (
    PUBLIC_INTERNAL_ERROR_CODE,
    PUBLIC_METHOD_NOT_ALLOWED_CODE,
    PUBLIC_METHOD_NOT_ALLOWED_DETAIL,
    REQUEST_ID_HEADER,
    log_public_error,
    new_request_id,
    public_error_payload,
)
from nbatools.http.query_feedback_review import (
    FeedbackReviewError,
    FeedbackReviewFilters,
    TriageOverlayValidationError,
    get_feedback_group_detail,
    list_feedback_groups,
    parse_datetime_filter,
    parse_multi_filter,
    read_triage_overlay,
    write_triage_overlay,
)
from nbatools.operations.operational_observability import (
    extract_request_outcome,
    log_request_complete,
    normalize_endpoint,
)
from nbatools.operations.readiness import build_readiness_info

_UI_DIR = api_ui.UI_DIR
_UI_INDEX = api_ui.UI_INDEX
_UI_FALLBACK_ASSET = api_ui.UI_FALLBACK_ASSET
_UI_FALLBACK_SCRIPT = api_ui.UI_FALLBACK_SCRIPT

ADMIN_FEEDBACK_ENABLED_ENV = "NBATOOLS_ADMIN_FEEDBACK_ENABLED"
ADMIN_TOKEN_ENV = "NBATOOLS_ADMIN_TOKEN"

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="nbatools API",
    version=__version__,
    description="Structured basketball statistics, data status and feedback.",
)

# Body budgets sit inside CORS so even early admission rejections retain the
# public cross-origin contract. Starlette applies later-added middleware first.
app.add_middleware(RequestBodyBudgetMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "X-NBATools-Source-Page",
        "X-NBATools-Idempotency-Key",
        "X-NBATools-Admin-Token",
    ],
    expose_headers=[REQUEST_ID_HEADER],
)


@app.middleware("http")
async def request_correlation(request: Request, call_next: Any) -> Response:
    """Give every HTTP response an opaque server-generated correlation ID."""
    request_id = new_request_id()
    request.state.request_id = request_id
    started_at = time.monotonic()
    request.state.request_started_at = started_at
    response = await call_next(request)
    response.headers[REQUEST_ID_HEADER] = request_id
    route = request.scope.get("route")
    endpoint = normalize_endpoint(getattr(route, "path", request.url.path))
    if not getattr(request.state, "completion_logged", False):
        log_request_complete(
            request_id=request_id,
            endpoint=endpoint,
            method=request.method,
            status=response.status_code,
            duration_ms=(time.monotonic() - started_at) * 1000,
            outcome=getattr(request.state, "operational_outcome", None),
        )
    return response


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class ErrorResponse(BaseModel):
    ok: bool = False
    error: str
    detail: str | None = None
    request_id: str | None = None


@app.exception_handler(RequestValidationError)
async def request_validation_error(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Keep FastAPI request failures aligned with the Vercel envelope."""
    request_id = getattr(request.state, "request_id", None) or new_request_id()
    payload = public_error_payload(
        request_id, error="validation_error", detail="Invalid request body."
    )
    return JSONResponse(
        status_code=422,
        content=payload,
        headers={REQUEST_ID_HEADER: request_id},
    )


@app.exception_handler(StarletteHTTPException)
async def public_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Keep method failures JSON and preserve ordinary framework errors."""
    if exc.status_code != HTTPStatus.METHOD_NOT_ALLOWED:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=exc.headers,
        )
    request_id = getattr(request.state, "request_id", None) or new_request_id()
    headers = dict(exc.headers or {})
    allowed = [method.strip() for method in headers.get("Allow", "").split(",") if method.strip()]
    if "OPTIONS" not in allowed:
        allowed.append("OPTIONS")
    headers["Allow"] = ", ".join(allowed)
    headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(
        status_code=HTTPStatus.METHOD_NOT_ALLOWED,
        content=public_error_payload(
            request_id,
            error=PUBLIC_METHOD_NOT_ALLOWED_CODE,
            detail=PUBLIC_METHOD_NOT_ALLOWED_DETAIL,
        ),
        headers=headers,
    )


@app.exception_handler(Exception)
async def unexpected_request_error(request: Request, exc: Exception) -> JSONResponse:
    """Return a stable envelope without exposing internal exception text."""
    return _unexpected_response(
        request,
        exc,
        endpoint=None,
        status=500,
        log_completion=True,
    )


def _unexpected_response(
    request: Request,
    exc: Exception,
    *,
    endpoint: str | None,
    status: int,
    log_completion: bool = False,
) -> JSONResponse:
    """Build one safe unexpected-error response with an explicit endpoint/status."""
    request_id = getattr(request.state, "request_id", None) or new_request_id()
    route = request.scope.get("route")
    normalized_endpoint = endpoint or getattr(route, "path", "unknown")
    log_public_error(
        request_id=request_id,
        endpoint=normalized_endpoint,
        status=status,
        error=PUBLIC_INTERNAL_ERROR_CODE,
        exc=exc,
    )
    if log_completion:
        started_at = getattr(request.state, "request_started_at", None)
        duration_ms = (
            (time.monotonic() - started_at) * 1000 if isinstance(started_at, int | float) else 0.0
        )
        log_request_complete(
            request_id=request_id,
            endpoint=normalized_endpoint,
            method=request.method,
            status=status,
            duration_ms=duration_ms,
        )
        request.state.completion_logged = True
    return JSONResponse(
        status_code=status,
        content=public_error_payload(request_id),
        headers={
            REQUEST_ID_HEADER: request_id,
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Expose-Headers": REQUEST_ID_HEADER,
        },
    )


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str


class RoutesResponse(BaseModel):
    routes: list[str]
    request_schema: dict[str, Any]
    analysis_schema: dict[str, Any]
    study_schema: dict[str, Any]
    operations: dict[str, Any]


class SeasonFreshnessResponse(BaseModel):
    season: str
    season_type: str
    status: str
    current_through: str | None = None
    raw_complete: bool = False
    processed_complete: bool = False
    loaded_at: str | None = None
    validation_state: str = "unknown"
    generation_id: str | None = None
    validation_errors: list[str] = Field(default_factory=list)


class FreshnessResponse(BaseModel):
    """Structured freshness status for the API / UI."""

    status: str
    current_through: str | None = None
    checked_at: str | None = None
    seasons: list[SeasonFreshnessResponse] = Field(default_factory=list)
    last_refresh_ok: bool | None = None
    last_refresh_at: str | None = None
    last_refresh_error: str | None = None
    active_generation: str | None = None
    max_active_lag_hours: int | None = None
    missing_due_game_ids: list[str] | None = None


class ReadinessResponse(BaseModel):
    """Fail-closed deployment readiness response."""

    ready: bool
    status: str
    checked_at: str
    season: str
    season_state: str
    max_active_lag_hours: int
    active_generation: str
    immutable_generation: bool
    release_exception_owner: str
    slices: list[dict[str, Any]] = Field(default_factory=list)
    blockers: list[dict[str, str]] = Field(default_factory=list)
    exception: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _correlated_error_payload(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    response_payload = dict(payload)
    if response_payload.get("ok") is False:
        response_payload.setdefault(
            "request_id",
            getattr(request.state, "request_id", None) or new_request_id(),
        )
    return response_payload


def _admission_response(request: Request, exc: AdmissionRejected) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status,
        content=_correlated_error_payload(request, exc.payload()),
        headers=exc.headers(),
    )


def _client_id(request: Request) -> str:
    fallback = request.client.host if request.client else None
    return client_identifier(request.headers, fallback)


def _set_operational_outcome(
    request: Request,
    endpoint: str,
    payload: dict[str, Any],
) -> None:
    request.state.operational_outcome = extract_request_outcome(endpoint, payload)


def _load_ui_html() -> str:
    """Return bundled UI HTML when present, else a minimal fallback shell."""
    return api_ui.load_ui_html(_UI_INDEX)


def _truthy_env(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _is_deployed_env() -> bool:
    values = os.environ
    if values.get("VERCEL") or values.get("VERCEL_ENV"):
        return True
    return any(
        values.get(key, "").strip().lower() in {"preview", "production", "prod"}
        for key in ("NBATOOLS_ENV", "ENVIRONMENT")
    )


def _require_admin_feedback(request: Request) -> JSONResponse | None:
    if _is_deployed_env() or not _truthy_env(os.environ.get(ADMIN_FEEDBACK_ENABLED_ENV)):
        return JSONResponse(
            status_code=404,
            content={"ok": False, "error": "admin_feedback_disabled", "detail": None},
        )

    configured_token = os.environ.get(ADMIN_TOKEN_ENV, "").strip()
    if not configured_token:
        # The public API allows cross-origin requests, even on localhost.
        return JSONResponse(
            status_code=403,
            content={"ok": False, "error": "admin_token_not_configured", "detail": None},
        )

    supplied_token = request.headers.get("X-NBATools-Admin-Token", "")
    if not secrets.compare_digest(supplied_token.encode(), configured_token.encode()):
        return JSONResponse(
            status_code=401,
            content={"ok": False, "error": "admin_token_required", "detail": None},
        )
    return None


def _feedback_filters_from_request(request: Request) -> FeedbackReviewFilters:
    params = request.query_params
    limit_text = params.get("limit")
    limit = int(limit_text) if limit_text and limit_text.isdigit() else None
    return FeedbackReviewFilters(
        since=parse_datetime_filter(params.get("since"), is_until=False),
        until=parse_datetime_filter(params.get("until"), is_until=True),
        sources=parse_multi_filter(params.getlist("feedback_source") + params.getlist("source")),
        feedback_types=parse_multi_filter(params.getlist("feedback_type")),
        statuses=parse_multi_filter(params.getlist("status")),
        routes=parse_multi_filter(params.getlist("route")),
        reasons=parse_multi_filter(params.getlist("reason")),
        review_statuses=parse_multi_filter(params.getlist("review_status")),
        triage_decisions=parse_multi_filter(params.getlist("triage_decision")),
        include_smoke=_truthy_env(params.get("include_smoke")),
        limit=limit,
    )


def _feedback_review_error_response(exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={
            "ok": False,
            "error": "feedback_review_error",
            "detail": "Feedback review is unavailable.",
        },
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def ui() -> HTMLResponse:
    """Serve the single-page query UI (Vite build)."""
    return HTMLResponse(content=_load_ui_html())


@app.get("/admin/feedback", response_class=HTMLResponse, include_in_schema=False)
def internal_ui() -> Response:
    """The local UI asks for the token separately from its data requests."""
    if _is_deployed_env() or not _truthy_env(os.environ.get(ADMIN_FEEDBACK_ENABLED_ENV)):
        return Response(status_code=404)
    return HTMLResponse(content=_load_ui_html())


@app.get("/favicon.svg", include_in_schema=False)
@app.get("/icons.svg", include_in_schema=False)
def ui_icon(request: Request) -> Response:
    status, body, content_type = api_ui.ui_asset_response(request.url.path, _UI_DIR)
    return Response(content=body, media_type=content_type, status_code=status)


@app.get(_UI_FALLBACK_ASSET, include_in_schema=False)
def ui_fallback_asset() -> Response:
    """Serve a minimal JS module when the frontend bundle is unavailable."""
    return Response(content=_UI_FALLBACK_SCRIPT, media_type="application/javascript")


# Mount Vite static assets (JS/CSS bundles) *after* explicit routes so
# they take priority over the catch-all static mount.
if _UI_DIR.is_dir():
    _assets = _UI_DIR / "assets"
    if _assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets)), name="ui-assets")


@app.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    """Lightweight health / status check."""
    response = HealthResponse(**health_payload())
    _set_operational_outcome(request, "/health", response.model_dump())
    return response


@app.get("/freshness", response_model=FreshnessResponse)
def freshness(request: Request) -> FreshnessResponse:
    """Return structured data freshness status.

    Reports current_through, manifest state, per-season freshness
    classification (fresh / stale / unknown / failed), and last
    refresh outcome.
    """
    info = build_freshness_info()
    response = FreshnessResponse(**info.to_dict())
    _set_operational_outcome(request, "/freshness", response.model_dump())
    return response


@app.get("/readiness", response_model=ReadinessResponse)
def readiness(request: Request) -> JSONResponse:
    """Return release readiness; non-ready states use HTTP 503."""
    try:
        info = build_readiness_info()
    except Exception as exc:
        return _unexpected_response(request, exc, endpoint="/readiness", status=503)
    payload = info.to_dict()
    _set_operational_outcome(request, "/readiness", payload)
    return JSONResponse(status_code=200 if info.ready else 503, content=payload)


@app.get("/routes", response_model=RoutesResponse)
def routes() -> RoutesResponse:
    """List all supported structured query routes."""
    return RoutesResponse(**routes_payload())


@app.post("/query", response_model=None)
@app.post("/structured-query", response_model=None)
def search(request: Request, body: dict[str, Any]) -> JSONResponse:
    """Body and JSON limits are enforced by RequestBodyBudgetMiddleware."""
    try:
        status, payload = search_response(
            request.url.path,
            body,
            _client_id(request) if admission_controls_enabled() else None,
            request.state.request_started_at + 16.5,
        )
    except AdmissionRejected as exc:
        return _admission_response(request, exc)
    return JSONResponse(status_code=status, content=_correlated_error_payload(request, payload))


@app.post("/query-feedback")
def query_feedback(body: dict[str, Any], request: Request) -> JSONResponse:
    """Accept an explicit user-submitted feedback report."""
    try:
        status, payload = query_feedback_response(
            body,
            client_id=_client_id(request) if admission_controls_enabled() else None,
            source_page=request.headers.get("X-NBATools-Source-Page"),
            idempotency_key=request.headers.get("X-NBATools-Idempotency-Key"),
        )
    except AdmissionRejected as exc:
        return _admission_response(request, exc)
    return JSONResponse(status_code=status, content=_correlated_error_payload(request, payload))


@app.get("/api/admin/feedback/groups")
def admin_feedback_groups(request: Request) -> JSONResponse:
    """List grouped immutable feedback with mutable triage overlays joined."""
    if response := _require_admin_feedback(request):
        return response
    try:
        payload = list_feedback_groups(filters=_feedback_filters_from_request(request))
    except ValueError as exc:
        return JSONResponse(
            status_code=422,
            content={"ok": False, "error": "validation_error", "detail": str(exc)},
        )
    except FeedbackReviewError as exc:
        return _feedback_review_error_response(exc)
    return JSONResponse(content=payload)


@app.get("/api/admin/feedback/groups/{group_id}")
def admin_feedback_group_detail(group_id: str, request: Request) -> JSONResponse:
    """Return one feedback group with normalized source records."""
    if response := _require_admin_feedback(request):
        return response
    try:
        payload = get_feedback_group_detail(
            group_id,
            filters=_feedback_filters_from_request(request),
        )
    except ValueError as exc:
        return JSONResponse(
            status_code=422,
            content={"ok": False, "error": "validation_error", "detail": str(exc)},
        )
    except FeedbackReviewError as exc:
        return _feedback_review_error_response(exc)
    if payload is None:
        return JSONResponse(
            status_code=404,
            content={"ok": False, "error": "feedback_group_not_found", "detail": group_id},
        )
    return JSONResponse(content=payload)


@app.get("/api/admin/feedback/groups/{group_id}/triage")
def admin_feedback_group_triage(group_id: str, request: Request) -> JSONResponse:
    """Return the mutable triage overlay for one feedback group."""
    if response := _require_admin_feedback(request):
        return response
    try:
        overlay = read_triage_overlay(group_id)
    except FeedbackReviewError as exc:
        return _feedback_review_error_response(exc)
    return JSONResponse(content={"ok": True, "triage_overlay": overlay})


@app.put("/api/admin/feedback/groups/{group_id}/triage")
def admin_feedback_group_triage_update(
    group_id: str,
    body: dict[str, Any],
    request: Request,
) -> JSONResponse:
    """Save the mutable triage overlay for one feedback group."""
    if response := _require_admin_feedback(request):
        return response
    try:
        detail = get_feedback_group_detail(
            group_id,
            filters=_feedback_filters_from_request(request),
        )
        if detail is None:
            return JSONResponse(
                status_code=404,
                content={"ok": False, "error": "feedback_group_not_found", "detail": group_id},
            )
        overlay = write_triage_overlay(group_id, body, existing_group=detail["group"])
    except TriageOverlayValidationError as exc:
        return JSONResponse(
            status_code=422,
            content={"ok": False, "error": "validation_error", "detail": str(exc)},
        )
    except ValueError as exc:
        return JSONResponse(
            status_code=422,
            content={"ok": False, "error": "validation_error", "detail": str(exc)},
        )
    except FeedbackReviewError as exc:
        return _feedback_review_error_response(exc)
    return JSONResponse(content={"ok": True, "triage_overlay": overlay})
