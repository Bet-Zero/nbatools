"""Vercel function for POST /query-feedback."""

from __future__ import annotations

from nbatools.http.admission_control import AdmissionRejected
from nbatools.http.api_handlers import query_feedback_response
from nbatools.http.vercel_http import JsonHandler


class handler(JsonHandler):
    """Process an explicit feedback submission."""

    allowed_method = "POST"

    def do_GET(self) -> None:
        self.method_not_allowed("POST, OPTIONS")

    def do_POST(self) -> None:
        try:
            body = self.read_json_body("/query-feedback")
            status, payload = query_feedback_response(
                body,
                source_page=self.headers.get("X-NBATools-Source-Page"),
                idempotency_key=self.headers.get("X-NBATools-Idempotency-Key"),
                client_id=self.client_identifier(),
            )
        except AdmissionRejected as exc:
            self.send_json(exc.payload(), status=exc.status, headers=exc.headers())
            return
        except ValueError as exc:
            self.send_api_error(422, "validation_error", str(exc))
            return
        except Exception as exc:
            self.send_unexpected_error(exc, endpoint="/query-feedback")
            return
        self.send_json(payload, status=status)
