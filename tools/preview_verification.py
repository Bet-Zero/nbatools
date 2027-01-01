"""Check a built app shell and validate protected preview access."""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

import requests

from nbatools.data.candidate_preview import QUALIFICATION_HEADER
from nbatools.operations.daily_evidence import answer_fingerprint
from nbatools.operations.deployment_monitoring import MAX_SMOKE_RESPONSE_BYTES
from nbatools.pipeline.local_snapshot import check_tree
from tools import daily_probe

PUBLIC_APP = "https://nbatools.vercel.app"
LOOPBACK = re.compile(r"http://(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?")
OPENING = (
    "Who averaged the most points in wins with at least five assists in 2025–26, "
    "minimum 10 such games?"
)
AUTH_HEADERS = frozenset(
    {
        "authorization",
        "cookie",
        "x-vercel-protection-bypass",
        "x-vercel-set-bypass-cookie",
        "x-vercel-trusted-oidc-idp-token",
    }
)


class PreviewVerificationError(ValueError):
    """A bounded preview check could not be performed."""


def check_application_shell(response: requests.Response) -> None:
    """Check the root, title and built module before relying on an exchange cookie."""
    if not (
        response.status_code == 200
        and response.headers.get("Content-Type", "").lower().startswith("text/html")
        and re.search(r"<title>\s*nbatools\s*</title>", response.text, re.I)
        and re.search(r"""<div\b[^>]*\bid=["']root["']""", response.text, re.I)
        and re.search(r"""<script\b[^>]*\bsrc=["']/assets/[^"']+\.js["']""", response.text, re.I)
        and "/assets/index-fallback.js" not in response.text
    ):
        raise PreviewVerificationError("Expected the nbatools application shell")


def _trust_bundle():
    return os.getenv("REQUESTS_CA_BUNDLE") or os.getenv("CURL_CA_BUNDLE") or True


def preview_session(origin: str) -> requests.Session:
    """Use the approved HTTPS route and CA roots without ambient .netrc logins."""
    session = requests.Session()
    session.trust_env = False
    session.proxies.update(requests.utils.get_environ_proxies(origin))
    session.verify = _trust_bundle()
    return session


def _request(session: requests.Session, method: str, url: str, **kwargs) -> requests.Response:
    return session.request(
        method, url, allow_redirects=False, verify=_trust_bundle(), timeout=18, **kwargs
    )


def _marker(response: requests.Response) -> dict:
    return {"status": response.status_code, "request_id": response.headers.get("x-vercel-id")}


def _protected(session, origin):
    anonymous = _request(session, "GET", origin + "/")
    location = urlsplit(anonymous.headers.get("location", ""))
    if not (
        anonymous.status_code in {401, 403}
        or anonymous.status_code in {302, 303, 307, 308}
        and location.hostname == "vercel.com"
    ):
        raise PreviewVerificationError("Preview protection was not observed")
    return anonymous


def exchange_share(session: requests.Session, origin: str, secret: str) -> dict:
    """Check preview protection and exchange an already-authorized, deployment-scoped share.

    The caller binds the origin to the READY Vercel deployment and owns link revocation.
    A new session prevents existing credentials from making the anonymous check misleading.
    """
    if (
        not re.fullmatch(r"https://[a-z0-9-]+\.vercel\.app", origin)
        or origin == PUBLIC_APP
        or not secret
        or session.cookies
        or session.auth
        or any(key.lower() in AUTH_HEADERS for key in session.headers)
    ):
        raise PreviewVerificationError("Expected an immutable preview origin and a clean session")
    try:
        anonymous = _protected(session, origin)
        exchange = _request(session, "GET", origin + "/", params={"_vercel_share": secret})
        if exchange.status_code not in {302, 303, 307, 308} or not session.cookies:
            raise PreviewVerificationError("Preview exchange did not establish a session")
        app = _request(session, "GET", origin + "/")
        check_application_shell(app)
    except requests.RequestException:
        raise PreviewVerificationError("Preview exchange transport failed") from None
    return {
        "anonymous": _marker(anonymous),
        "exchange": _marker(exchange),
        "application": _marker(app),
    }


def _pair(fetch, url, body, generation, manifest):
    """First-use and reuse require the same worker. No retries to fish for a cold start."""
    previous = None
    timings = []
    for invocation in (1, 2):
        started = perf_counter()
        status, headers, raw = fetch(url, "POST", body, 20)
        elapsed = round((perf_counter() - started) * 1000)
        proof = json.loads(headers.get(QUALIFICATION_HEADER, "{}"))
        response = json.loads(raw)
        result = response.get("result", {})
        if not (
            status == 200
            and response.get("ok") is True
            and isinstance(result, dict)
            and isinstance(proof, dict)
            and result.get("generation") == proof.get("generation") == generation
            and result.get("complete") is True
            and proof.get("manifest_sha256") == manifest
            and isinstance(proof.get("worker"), str)
            and proof.get("worker")
            and all(
                type(proof.get(key)) is int
                for key in ("invocation", "frame_entries_before", "worker_peak_kib", "elapsed_ms")
            )
            and proof.get("invocation") == invocation
            and proof.get("disk_cache_empty") is (invocation == 1)
            and proof["frame_entries_before"] >= 0
            and (invocation == 2 or proof["frame_entries_before"] == 0)
            and 0 < proof["worker_peak_kib"] < 1024 * 1024
            and 0 <= proof["elapsed_ms"] < 16_500
            and elapsed < 20_000
        ):
            raise PreviewVerificationError("Unconfirmed cold/warm worker, pin or resource budget")
        if previous and previous != (proof["worker"], result):
            raise PreviewVerificationError("Worker or answer changed during repeat")
        previous = proof["worker"], result
        timings.append(dict(ms=elapsed, bytes=len(raw), peak_kib=proof["worker_peak_kib"]))
    return result, timings


def _opening_matches(english: dict, replay: dict) -> bool:
    # The opening question omits competition. Its resolved request specifies it.
    # Older websites have note text only. Search also attaches one code per note.
    if "note_info" not in english and "note_info" not in replay:
        return {**english, "notes": []} == {**replay, "notes": []}
    notes, info = replay.get("notes"), replay.get("note_info")
    if not isinstance(notes, list) or not isinstance(info, list) or len(notes) != len(info):
        return False
    return english == {
        **replay,
        "notes": ["Regular season by default.", *notes],
        "note_info": [{"code": "default_regular"}, *info],
    }


def verify_candidate(session, origin: str, root: Path, manifest: str):
    """Use a loopback package or an existing session for an approved immutable preview."""
    local = bool(LOOPBACK.fullmatch(origin))
    if not local:
        if not re.fullmatch(r"https://nbatools-[a-z0-9]{9}-[a-z0-9-]+\.vercel\.app", origin):
            raise PreviewVerificationError("Expected the approved immutable project origin")
        with preview_session(origin) as anonymous:
            _protected(anonymous, origin)
    check_tree(root, manifest)
    expected = answer_fingerprint(daily_probe.answer_hashes(daily_probe.reference_samples(root)))
    check_application_shell(_request(session, "GET", origin + "/"))
    queries = 0

    def fetch(url, method, body, timeout):
        nonlocal queries
        if method == "POST":
            queries += 1
        if queries > 8 or not url.startswith(origin + "/"):
            raise PreviewVerificationError("Preview request scope exceeded")
        with session.request(
            method,
            url,
            json=body,
            timeout=timeout,
            allow_redirects=False,
            stream=True,
            verify=_trust_bundle(),
        ) as response:
            if response.is_redirect or not response.headers.get("Content-Type", "").startswith(
                "application/json"
            ):
                raise PreviewVerificationError("Expected a direct JSON response")
            raw = response.raw.read(MAX_SMOKE_RESPONSE_BYTES + 1, decode_content=True)
            if len(raw) > MAX_SMOKE_RESPONSE_BYTES:
                raise PreviewVerificationError("Preview response exceeded the smoke check limit")
            return response.status_code, response.headers, raw

    result, english = _pair(fetch, origin + "/query", {"query": OPENING}, root.name, manifest)
    resolved, structured = _pair(
        fetch, origin + "/structured-query", result["request"], root.name, manifest
    )
    first = result["rows"][0]
    if (
        not _opening_matches(result, resolved)
        or result["group_count"] != 91
        or first["player_id"] != 1629029
        or len(first["game_ids"]) != 38
        or first["value"] != 1344 / 38
    ):
        raise PreviewVerificationError("Opening question or structured replay differs")
    verified = {}
    report = daily_probe.verify_service(origin, root.name, expected, fetch, observation=verified)
    if not report["ok"]:
        raise PreviewVerificationError(f"Service checks failed: {report['failures']}")
    return dict(
        local=local,
        generation=root.name,
        manifest_sha256=manifest,
        cutoff=verified["cutoff"],
        english=english,
        structured=structured,
        queries=queries,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="Public origin or local development app")
    parser.add_argument("--candidate", type=Path, help="Locally prepared generation directory")
    parser.add_argument("--manifest", help="Independent approved SHA-256 for this generation")
    args = parser.parse_args()
    loopback = LOOPBACK.fullmatch(args.origin)
    if args.origin != PUBLIC_APP and not loopback:
        raise PreviewVerificationError("Use the public NBA Tools origin or a loopback app")
    with requests.Session() as session:
        if args.candidate or args.manifest:
            if not (loopback and args.candidate and args.manifest):
                parser.error("Local verification needs a loopback origin, candidate and manifest")
            session.trust_env = False
            print(json.dumps(verify_candidate(session, args.origin, args.candidate, args.manifest)))
            return
        check_application_shell(_request(session, "GET", args.origin + "/"))
    print("Application shell passed.")


if __name__ == "__main__":
    main()
