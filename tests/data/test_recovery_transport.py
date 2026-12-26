"""Pinned reads share one job budget, including failed requests. No actual network."""

import base64
import hashlib
import json

import pytest
import requests

from tools import readiness_refresh as mirror
from tools import recovery_sources as sources

REV = "a" * 40
PATH = "nba_stats/json/playbyplayv3/2027/0022600001.json"
URL = f"https://api.github.com/repos/{sources.MIRROR}/contents/{PATH}?ref={REV}"


@pytest.fixture
def transport(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", "Bet-Zero/nbatools")
    monkeypatch.setenv("GITHUB_TOKEN", "mock-job-only")
    monkeypatch.setattr(mirror.time, "sleep", lambda _: None)
    seen, pending = [], []

    def respond(self, request, **options):
        assert options["allow_redirects"] is False
        assert options["timeout"] == (5, 15)
        seen.append((request.url, request.headers.get("Authorization")))
        code, data, headers = pending.pop(0)
        response = requests.Response()
        response.status_code = code
        response.url = request.url
        response.headers.update(headers)
        response._content = data
        response._content_consumed = True
        return response

    monkeypatch.setattr(requests.Session, "send", respond)
    return seen, pending, mirror.DailyTransport()


def envelope(raw, **overrides):
    data = dict(
        type="file",
        path=PATH,
        encoding="base64",
        size=len(raw),
        sha=mirror.git_blob(raw),
        content=base64.b64encode(raw).decode(),
    )
    return json.dumps(dict(data, **overrides)).encode()


@pytest.mark.parametrize("headers", [{}, {"Retry-After": "0"}])
def test_contents_use_existing_read_only_job_auth_and_charge_every_attempt(
    transport, monkeypatch, headers
):
    seen, responses, budget = transport
    raw = b'{"gameId":"0022600001"}'
    body = envelope(raw)
    responses.extend([(503, b"private", headers), (200, body, {})])
    assert sources._blob(sources.MIRROR, REV, PATH, 200, budget) == raw
    assert seen == [(URL, "Bearer mock-job-only")] * 2
    assert budget.requests == 2 and budget.bytes == 8192 + 300 + len(body)
    locator = b"abc\n"
    responses.append((206, locator, {"Content-Range": "bytes 0-3/250"}))
    sources._get("https://raw.githubusercontent.com/public/list", 4, budget, locator=True)
    assert seen[-1][1] is None
    monkeypatch.setenv("GITHUB_REPOSITORY", "other/owner")
    responses.append((200, body, {}))
    assert sources._blob(sources.MIRROR, REV, PATH, 200, budget) == raw
    assert seen[-1] == (URL, None)
    with pytest.raises(ValueError, match="host"):
        sources._get(URL.replace("github.com", "github.com.example.com"), 80, budget, metadata=True)
    assert len(seen) == 4


@pytest.mark.parametrize(
    "code,headers",
    [
        (302, {"Location": "https://example.com/"}),
        (403, {}),
        (429, {}),
        (429, {"Retry-After": "0"}),
        (503, {"Retry-After": "invalid"}),
        (503, {"Retry-After": "120"}),
        (200, {"Content-Encoding": "gzip"}),
    ],
)
def test_no_redirect_or_inline_rate_limit_retry(transport, code, headers):
    seen, responses, budget = transport
    responses.append((code, b"private", headers))
    with pytest.raises((ValueError, requests.HTTPError)):
        sources._get(URL, 100, budget, metadata=True)
    assert seen == [(URL, "Bearer mock-job-only")]
    assert budget.requests == 1


def test_no_unmetered_retry_on_final_request(transport):
    seen, responses, budget = transport
    budget.requests = mirror.MAX_REQUESTS - 1
    responses.append((502, b"private", {}))
    with pytest.raises(ValueError, match="budget"):
        sources._get(URL, 100, budget, metadata=True)
    assert len(seen) == 1 and budget.requests == mirror.MAX_REQUESTS


@pytest.mark.parametrize("override", [{"sha": "b" * 40}, {"size": 300}, {"path": "another.json"}])
def test_never_retry_integrity_failures(transport, override):
    seen, responses, budget = transport
    responses.append((200, envelope(b"{}", **override), {}))
    with pytest.raises(ValueError):
        sources._blob(sources.MIRROR, REV, PATH, 200, budget)
    assert len(seen) == 1


def test_commit_directory_must_be_complete_and_recompute_the_git_object_id(transport):
    seen, responses, budget = transport
    raw = b"{}"
    name = "0022600001.json"
    oid = mirror.git_blob(raw)
    body = ("100644 " + name + "\0").encode() + bytes.fromhex(oid)
    tree = hashlib.sha1(f"tree {len(body)}\0".encode() + body).hexdigest()
    row = dict(path=name, sha=oid, type="blob", mode="100644", size=len(raw))
    document = dict(sha=tree, truncated=False, tree=[row])
    responses.append((200, json.dumps(document).encode(), {}))
    assert mirror.daily_directory(REV, "playbyplayv3", budget) == {name: row}
    assert seen == [
        (
            f"{mirror.MIRROR_API}/git/trees/{REV}:nba_stats/json/playbyplayv3/2027",
            "Bearer mock-job-only",
        )
    ]
    for bad in (
        dict(truncated=True),
        dict(sha="0" * 40),
        dict(tree=[row, row]),
        dict(tree=[dict(row, sha="1" * 40)]),
        dict(tree=[dict(row, mode="120000")]),
    ):
        responses.append((200, json.dumps(dict(document, **bad)).encode(), {}))
        with pytest.raises(ValueError):
            mirror.daily_directory(REV, "playbyplayv3", budget)
    assert budget.requests == 6


def test_ordinary_body_recovers_one_empty_transient_and_reserves_both_reads(monkeypatch, tmp_path):
    budget = mirror.DailyTransport()
    cache = mirror.SourceCache(tmp_path / "cache", daily=budget)
    calls = []

    def read(*args, **kwargs):
        calls.append(args[0])
        if len(calls) == 1:
            raise requests.ConnectionError("private")
        return {"bytes": 40}

    monkeypatch.setattr(mirror, "fetch_capture", read)
    monkeypatch.setattr(mirror.time, "sleep", lambda _: None)
    job = dict(path=PATH, revision=REV, bytes=40)
    budget.reserve(1, 40)
    attempt = {}
    assert mirror._daily_body(job, tmp_path / "part", cache, attempt) == {"bytes": 40}
    assert calls == [PATH, PATH] and budget.bytes == 80 and budget.requests == 2
    assert attempt == {"retry_after": "ConnectionError"}
