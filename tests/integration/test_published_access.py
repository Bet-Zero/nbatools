"""Exercise the local development reader through the actual HTTP preparation path."""

import io
import json
from urllib.parse import unquote

import pytest
from botocore.awsrequest import AWSResponse
from botocore.exceptions import EndpointConnectionError
from botocore.httpsession import URLLib3Session
from urllib3.exceptions import ProtocolError

from tests.integration.test_cloud_backup import make_backup
from tools import published_data as published


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("R2_ACCOUNT_ID", "ab" * 16)
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "fixture")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "test-only")
    calls = []
    objects = {}

    class Raw(io.BytesIO):
        def stream(self):
            yield self.read()

    def send(adapter, request):
        prefix = f"https://{'ab' * 16}.r2.cloudflarestorage.com/nbatools-data/"
        assert request.method == "GET" and request.url.startswith(prefix)
        assert request.headers["Authorization"].startswith(b"AWS4-HMAC-SHA256 Credential=fixture/")
        assert b"/auto/s3/aws4_request" in request.headers["Authorization"]
        key = unquote(request.url.removeprefix(prefix).split("?")[0])
        calls.append(key)
        data = objects[key]
        if isinstance(data, Exception):
            raise data
        if isinstance(data, int):
            return AWSResponse(
                request.url,
                data,
                {"location": "https://example.invalid/", "x-amz-bucket-region": "us-east-1"},
                Raw(b"<Error><Message>private error</Message></Error>"),
            )
        body = data if isinstance(data, io.BytesIO) else Raw(data)
        return AWSResponse(request.url, 200, {}, body)

    monkeypatch.setattr(URLLib3Session, "send", send)
    return calls, objects


def test_signed_probe_restore_and_offline_reuse(tmp_path, api, monkeypatch):
    calls, objects = api
    _, receipt, source = make_backup(tmp_path)
    objects.update(source)
    pointer = json.loads(objects["metadata/active_generation.json"])
    assert published.check_access() == dict(pointer, files=receipt["files"])
    assert len(calls) == 2
    cache = tmp_path / "store"
    root, name = published.materialize(cache)
    assert (root / "data/generations" / name / "raw/sample.csv").read_bytes() == b"value\n42\n"
    assert len(calls) == len(objects) + 3
    monkeypatch.delenv("R2_SECRET_ACCESS_KEY")
    assert published.materialize(cache, pin=(name, root.name)) == (root, name)


@pytest.mark.parametrize(
    "failure",
    [301, 302, 307, 403, 404, 429, 500, EndpointConnectionError(endpoint_url="sensitive payload")],
)
def test_protected_request_fails_closed_without_redirect_retry_or_disclosure(api, failure):
    calls, objects = api
    objects["metadata/active_generation.json"] = failure
    with pytest.raises(ValueError) as error:
        published.check_access()
    assert calls == ["metadata/active_generation.json"]
    assert not any(
        v in str(error.value) for v in ("private error", "test-only", "sensitive payload")
    )


def test_reject_untrusted_targets_and_bad_pins_before_access(api, monkeypatch):
    calls, objects = api
    client = published.reader()
    for bucket, key in [
        ("other", "metadata/active_generation.json"),
        ("nbatools-data", "generations/../secret"),
        ("nbatools-data", "private/file"),
    ]:
        with pytest.raises(ValueError):
            client.get_object(Bucket=bucket, Key=key)
    with pytest.raises(ValueError):
        client.head_bucket(Bucket="nbatools-data")
    with pytest.raises(ValueError, match="Unexpected R2 read target"):
        client.put_object(Bucket="nbatools-data", Key="generations/test/file", Body=b"fixture")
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
    calls, objects = api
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

    calls, objects = api
    body = Interrupted()
    objects["metadata/active_generation.json"] = body
    monkeypatch.setattr(published.sys, "argv", ["published_data", "--check"])
    with pytest.raises(SystemExit, match="2"):
        published.main()
    assert calls == ["metadata/active_generation.json"] and body.closed
    out, err = capsys.readouterr()
    assert not out and "ResponseStreamingError" in err and "private transport diagnostic" not in err
