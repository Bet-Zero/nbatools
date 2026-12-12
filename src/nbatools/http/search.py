"""Validated query dispatch. Public errors never include storage or raw input."""

from pydantic import ValidationError

from nbatools.engine import EvidenceUnavailable
from nbatools.engine.page import GenerationChanged, Page, answer


def failure(status: int, code: str, detail: str) -> tuple[int, dict]:
    return status, {"ok": False, "error": code, "detail": detail}


def run_search(endpoint: str, body: dict) -> tuple[int, dict]:
    try:
        page = Page.model_validate(body if "request" in body else {"request": body})
    except ValidationError:
        return failure(
            422, "validation_error", "Check the season, conditions, metric and page settings."
        )
    try:
        return 200, {"ok": True, "result": answer(page)}
    except GenerationChanged:
        return failure(
            409, "generation_changed", "Data changed. Rerun the question to see the latest version."
        )
    except EvidenceUnavailable:
        return failure(
            422, "missing_evidence", "The selected games or statistics lack verified coverage."
        )
    except IndexError:
        return failure(422, "validation_error", "That group is outside the result.")
