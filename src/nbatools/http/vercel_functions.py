"""Pure request handlers shared by Vercel function entrypoints and tests."""

from __future__ import annotations

import os
import re
from http import HTTPStatus
from typing import Any

from nbatools.http.api_handlers import health_payload, routes_payload
from nbatools.http.api_ui import UI_FALLBACK_SCRIPT, load_ui_html


def ui_response() -> tuple[int, str, str]:
    """Return the fallback/local UI shell response."""
    return HTTPStatus.OK, load_ui_html(), "text/html; charset=utf-8"


def ui_fallback_asset_response() -> tuple[int, str, str]:
    """Return the fallback UI JavaScript asset response."""
    return HTTPStatus.OK, UI_FALLBACK_SCRIPT, "application/javascript"


def ui_asset_response(asset_path: str) -> tuple[int, bytes, str]:
    """Return a bundled UI asset response."""
    from nbatools.http.api_ui import ui_asset_response as build_ui_asset_response

    return build_ui_asset_response(asset_path)


def health_response() -> tuple[int, dict[str, Any]]:
    """Return the health endpoint response."""
    return HTTPStatus.OK, health_payload()


def routes_response() -> tuple[int, dict[str, Any]]:
    """Return the routes endpoint response."""
    return HTTPStatus.OK, routes_payload()


def freshness_response() -> tuple[int, dict[str, Any]]:
    """Return the freshness endpoint response."""
    from nbatools.data.data_source import current_data_manifest_sha256, data_generation_context
    from nbatools.data.freshness import build_freshness_info

    if os.getenv("VERCEL_ENV") != "production":
        return HTTPStatus.OK, build_freshness_info().to_dict()
    # Read the pointer once. A switch during this request must never pair an
    # earlier cutoff with the next manifest. Only expose public release IDs.
    with data_generation_context():
        response = build_freshness_info().to_dict()
        response["manifest_sha256"] = current_data_manifest_sha256()
        revision = os.getenv("VERCEL_GIT_COMMIT_SHA", "")
        if re.fullmatch("[0-9a-f]{40}", revision):
            response["application_revision"] = revision
        return HTTPStatus.OK, response


def readiness_response() -> tuple[int, dict[str, Any]]:
    """Return strict deployment readiness with a fail-closed status code."""
    from nbatools.operations.readiness import build_readiness_info

    info = build_readiness_info()
    return (HTTPStatus.OK if info.ready else HTTPStatus.SERVICE_UNAVAILABLE), info.to_dict()
