"""Exercise the local development reader through the actual HTTP preparation path."""

import io
import json
from types import SimpleNamespace
from urllib.parse import unquote

import pytest
import requests
from urllib3.exceptions import ProtocolError

from tests.integration.test_cloud_backup import make_backup
from tools import published_data as published


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("R2_ACCOUNT_ID", "ab" * 16)
    monkeypatch.setenv("NBA_R2_READ_TOKEN", "fixture-placeholder")
    monkeypatch.delenv("R2_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("R2_SECRET_ACCESS_KEY", raising=False)
    calls = []
    delays = []
    objects = {}
    monkeypatch.setattr(
        published, "time", SimpleNamespace(monotonic=lambda: 10, sleep=delays.append)
    )

    def send(adapter, request, **options):
        prefix = f"https://api.cloudflare.com/client/v4/accounts/{'ab' * 16}/r2/buckets/nbatools-data/objects/"
        assert request.method == "GET" and request.url.startswith(prefix)
        assert request.headers["Authorization"] == "Bearer fixture-placeholder"
        assert request.headers["Accept-Encoding"] == "identity"
        assert options["verify"] and options["stream"] and options["timeout"] == 30
        key = request.url.removeprefix(prefix)
        assert "%2F" not in key
        calls.append(key)
        data = objects[unquote(key)]
        if isinstance(data, Exception):
            raise data
        response = requests.Response()
        response.status_code = data if isinstance(data, int) else 200
        response.raw = (
            data
            if isinstance(data, io.BytesIO)
            else io.BytesIO(b"private error" if isinstance(data, int) else data)
        )
        if data == 302:
            response.headers["Location"] = "https://example.invalid/"
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    return calls, delays, objects


def test_protected_token_probe_restore_and_offline_reuse(tmp_path, api, monkeypatch):
    calls, delays, objects = api
    _, receipt, source = make_backup(tmp_path)
    objects.update(source)
    pointer = json.loads(objects["metadata/active_generation.json"])
    assert published.check_access() == dict(pointer, files=receipt["files"])
    assert len(calls) == 2 and delays == [0.5]
    cache = tmp_path / "store"
    root, name = published.materialize(cache)
    assert (root / "data/generations" / name / "raw/sample.csv").read_bytes() == b"value\n42\n"
    assert len(calls) == len(objects) + 3
    assert len(delays) == len(calls) - 2 and set(delays) == {0.5}
    monkeypatch.delenv("NBA_R2_READ_TOKEN")
    assert published.materialize(cache, pin=(name, root.name)) == (root, name)


@pytest.mark.parametrize(
    "failure", [302, 403, 404, 429, 500, requests.ConnectionError("sensitive payload")]
)
def test_protected_request_fails_closed_without_redirect_retry_or_disclosure(api, failure):
    calls, _, objects = api
    objects["metadata/active_generation.json"] = failure
    with pytest.raises(ValueError) as error:
        published.check_access()
    assert calls == ["metadata/active_generation.json"]
    assert not any(
        v in str(error.value) for v in ("private error", "fixture-placeholder", "sensitive payload")
    )


def test_reject_untrusted_targets_and_bad_pins_before_access(api, monkeypatch):
    calls, _, objects = api
    client = published.reader()
    for bucket, key in [
        ("other", "metadata/active_generation.json"),
        ("nbatools-data", "generations/../secret"),
        ("nbatools-data", "private/file"),
    ]:
        with pytest.raises(ValueError):
            client.get_object(Bucket=bucket, Key=key)
    assert not calls
    objects["metadata/active_generation.json"] = json.dumps(
        {"generation_id": "gen", "manifest_sha256": "incorrect"}
    ).encode()
    with pytest.raises(ValueError):
        published.check_access()
    assert len(calls) == 1
    monkeypatch.setenv("R2_ACCOUNT_ID", "unexpected/path")
    with pytest.raises(ValueError):
        published.reader()
    assert len(calls) == 1


@pytest.mark.parametrize(
    "pointer",
    [None, [], {}, {"generation_id": "../unsafe", "manifest_sha256": "a" * 64}],
)
def test_malformed_pointer_never_selects_a_directory(api, pointer, tmp_path):
    calls, _, objects = api
    objects["metadata/active_generation.json"] = json.dumps(pointer).encode()
    cache = tmp_path / "private"
    with pytest.raises(ValueError, match="R2"):
        published.materialize(cache)
    assert calls == ["metadata/active_generation.json"]
    assert not list(cache.iterdir())


def test_command_suppresses_errors_in_interrupted_response_body(api, monkeypatch, capsys):
    class Interrupted(io.BytesIO):
        def read(self, size):
            raise ProtocolError("private transport diagnostic")

    calls, _, objects = api
    body = Interrupted()
    objects["metadata/active_generation.json"] = body
    monkeypatch.setattr(published.sys, "argv", ["published_data", "--check"])
    with pytest.raises(SystemExit, match="2"):
        published.main()
    assert calls == ["metadata/active_generation.json"] and body.closed
    out, err = capsys.readouterr()
    assert not out and "ProtocolError" in err and "private transport diagnostic" not in err
