"""Vercel function for GET /readiness."""

from __future__ import annotations

from nbatools.http.vercel_functions import readiness_response
from nbatools.http.vercel_http import JsonHandler


class handler(JsonHandler):
    """Return strict data and release readiness."""

    allowed_method = "GET"

    def do_GET(self) -> None:
        try:
            status, payload = readiness_response()
        except Exception as exc:
            self.send_unexpected_error(exc, endpoint="/readiness", status=503)
            return
        self.send_json(payload, status=status)

    def do_POST(self) -> None:
        self.method_not_allowed("GET, OPTIONS")
