"""Bounded, unauthenticated checks of the actual production alias."""

import json
from datetime import UTC, datetime, timedelta

import requests

from nbatools.operations.deployment_monitoring import (
    MAX_SMOKE_RESPONSE_BYTES,
    ResponseTooLargeError,
)
from tools import daily_probe as probe
from tools.daily_data_trial import BASE_URL


def fetch(url, method, body, timeout):
    requests_allowed = {
        BASE_URL + route: "GET" for route in ("/health", "/freshness", "/readiness")
    }
    requests_allowed[BASE_URL + "/structured-query"] = "POST"
    if requests_allowed.get(url) != method or (
        body not in probe.QUERIES.values() if method == "POST" else body is not None
    ):
        raise ValueError("Unexpected production probe")
    with requests.request(
        method,
        url,
        json=body,
        timeout=timeout,
        allow_redirects=False,
        stream=True,
        headers={"Cache-Control": "no-cache"},
    ) as response:
        data = response.raw.read(MAX_SMOKE_RESPONSE_BYTES + 1, decode_content=True)
        if len(data) > MAX_SMOKE_RESPONSE_BYTES:
            raise ResponseTooLargeError("Oversized production response")
        return response.status_code, dict(response.headers), data


def identity(fresh, revision, generation, manifest):
    if (
        fresh.get("application_revision") != revision
        or fresh.get("manifest_sha256") != manifest
        or fresh.get("active_generation") != generation
    ):
        raise ValueError("Incorrect production application or database")
    age = datetime.now(UTC) - datetime.fromisoformat(fresh["checked_at"])
    if abs(age) > timedelta(seconds=30):
        raise ValueError("Old production status response")


def status():
    code, _, body = fetch(BASE_URL + "/freshness", "GET", None, 15)
    if code != 200:
        raise ValueError("Production status unavailable")
    return json.loads(body)


def verify(revision, generation, manifest, answers, *, observation=None):
    """Fail on preview, redirect, wrong build, stale data or different answers."""

    def checked(url, method, body, timeout):
        status, headers, raw = fetch(url, method, body, timeout)
        if url == BASE_URL + "/freshness":
            identity(json.loads(raw), revision, generation, manifest)
        return status, headers, raw

    return probe.verify_service(
        BASE_URL,
        generation,
        answers,
        checked,
        observation=observation,
    )


def check_snapshot(revision, generation, manifest, answers, cutoff):
    """For a known stale rollback or the interval before today's statistics are due."""
    report, responses = probe._monitor(BASE_URL, generation, fetch)
    fresh = responses["/freshness"]
    ready = responses["/readiness"]
    identity(fresh, revision, generation, manifest)
    observed = {
        name: probe._check_answer(responses[name], None, name, generation) for name in probe.QUERIES
    }
    if (
        set(report.failures) - {"readiness", "freshness"}
        or any(
            c.attempts[-1].status_code != 200
            and not (c.slug == "readiness" and c.attempts[-1].status_code == 503)
            for c in report.cases
        )
        or ready["active_generation"] != generation
        or ready["immutable_generation"] is not True
        or ready["slices"][-1]["trusted"] is not True
        or ready["slices"][-1]["errors"]
        or ready["slices"][-1]["current_through"] != cutoff
        or fresh["current_through"] != cutoff
        or fresh["status"] not in ("fresh", "stale")
        or (fresh["status"] == "fresh") != ready["ready"]
        or probe.answer_fingerprint(probe.answer_hashes(observed)) != answers
    ):
        raise ValueError("Production snapshot, cutoff or sample answers disagree")
    return fresh
