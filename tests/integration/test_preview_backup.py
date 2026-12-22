"""Exercise the final R2 SDK requests offline. Never use an account key."""

import json
import zipfile
from collections import Counter
from io import BytesIO
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from botocore.awsrequest import AWSResponse

from nbatools.data.data_source import R2Config
from tools import preview_backup as save
from tools import worker_recovery as backup


@pytest.fixture
def config():
    return R2Config("0" * 32, "test", "test", backup.BUCKET)


@pytest.fixture
def pair(tmp_path):
    def archive(generation):
        path = tmp_path / (generation + ".zip")
        with zipfile.ZipFile(path, "x") as z:
            obj = dict(
                schema_version=1,
                code=save.ORIGINAL if generation == save.HISTORY else save.SEED_WORKER,
                pointer=dict(generation_id=generation),
            )
            z.writestr("worker.json", json.dumps(obj))
        return path, save.store.digest(path)

    a, b = archive(save.SEED), archive(save.HISTORY)
    pin = save.store.sha(save.store.encode(dict(seed=a[1], historical=b[1])))
    return dict(seed=a, historical=b, approved=pin, check_capacity=lambda: True)


def test_release_worker_cannot_relabel_the_original_seed(pair, monkeypatch):
    assert len({save.WORKER, save.SEED_WORKER, save.ORIGINAL}) == 3
    monkeypatch.setattr(save, "SEED_WORKER", save.WORKER)
    with pytest.raises(ValueError, match="generation"):
        save._checkpoint(*pair["seed"], save.SEED)


def test_only_exact_requests_leave_private_writer(config):
    pin = "f" * 64
    key = "objects/" + pin
    guard, counts = save._guard(config, {pin: 1})
    client = save.create_r2_client(config, query_io_timeout=2)

    class Offline(Exception):
        pass

    def stop(**kw):
        raise Offline()

    client.meta.events.register_first("before-send.s3", guard)
    client.meta.events.register_last("before-send.s3", stop)

    def write(key=key, **kw):
        client.put_object(Bucket=backup.BUCKET, Key=key, Body=b"x", ContentLength=1, **kw)

    with pytest.raises(ValueError):
        write()
    for other in [backup.HEAD, "objects/" + ("e" * 64), "../secret", key + "?secret"]:
        with pytest.raises(ValueError):
            write(other, IfNoneMatch="*")
    with pytest.raises(ValueError):
        client.get_object(Bucket="nbatools-data", Key=key)
    with pytest.raises(ValueError):
        client.delete_object(Bucket=backup.BUCKET, Key=key)
    with pytest.raises(ValueError):
        client.list_objects_v2(Bucket=backup.BUCKET)
    with pytest.raises(Offline):
        write(IfNoneMatch="*")
    with pytest.raises(ValueError):
        write(IfNoneMatch="*")
    with pytest.raises(Offline):
        client.list_objects_v2(Bucket=backup.BUCKET, MaxKeys=32)
    assert counts == Counter(PUT=1, LIST=1)


def test_batch_checks_before_access(config, pair, monkeypatch):
    monkeypatch.setattr(save, "create_r2_client", lambda *a, **kw: pytest.fail("no remote calls"))
    for issue in [
        dict(approved="0" * 64),
        dict(check_capacity=lambda: False),
        dict(historical=pair["seed"]),
        dict(seed=(pair["seed"][0], "e" * 64)),
    ]:
        with pytest.raises(ValueError):
            save.preserve(config, **(pair | issue))
    monkeypatch.setattr(save, "PAIR_CAP", 1)
    with pytest.raises(ValueError):
        save.preserve(config, **pair)


def test_combined_ceiling_counts_prior_objects():
    def client(size, truncated=False):
        body = dict(IsTruncated=truncated, Contents=[dict(Key="other", Size=size)])
        return SimpleNamespace(list_objects_v2=lambda **kw: body)

    allowed = {"a" * 64: 1}
    assert len(save._missing(client(save.CAP - 1), allowed)) == 1
    for remote in [client(save.CAP), client(1, True)]:
        with pytest.raises(ValueError):
            save._missing(remote, allowed)


@pytest.mark.parametrize("checksums", ["when_supported", "when_required"])
@pytest.mark.parametrize("with_release", [False, True])
def test_backup_retry_and_readback_using_signed_requests(
    config, pair, monkeypatch, checksums, with_release, tmp_path
):
    monkeypatch.setenv("AWS_REQUEST_CHECKSUM_CALCULATION", checksums)
    real = save.create_r2_client
    bodies = {}

    def simulate(request, **kwargs):
        path = urlsplit(request.url).path
        key = path.removeprefix("/" + backup.BUCKET + "/")
        status = 200
        kind = "application/octet-stream"
        if path == "/" + backup.BUCKET:
            rows = "".join(
                f"<Contents><Key>{k}</Key><Size>{len(v)}</Size></Contents>"
                for k, v in bodies.items()
            )
            data = f"<ListBucketResult><IsTruncated>false</IsTruncated>{rows}</ListBucketResult>".encode()
            kind = "application/xml"
        elif request.method == "PUT":
            assert key not in bodies
            obj = request.body.read()
            if "X-Amz-Decoded-Content-Length" in request.headers:
                # Botocore adds the CRC trailer to these single-chunk fixture bodies.
                size, rest = obj.split(b"\r\n", 1)
                obj = rest[: int(size, 16)]
                assert len(obj) == int(request.headers["X-Amz-Decoded-Content-Length"])
            assert key == backup._name(save.store.sha(obj))
            bodies[key] = obj
            data = b""
        elif key in bodies:
            data = bodies[key]
        else:
            status = 404
            data = b"<Error><Code>NoSuchKey</Code></Error>"
            kind = "application/xml"
        headers = {"content-length": str(len(data)), "content-type": kind}
        return AWSResponse(
            request.url,
            status,
            headers,
            SimpleNamespace(
                stream=lambda *a, **k: iter([data]),
                read=BytesIO(data).read,
                close=lambda: None,
            ),
        )

    def connect(*args, **kwargs):
        client = real(*args, **kwargs)
        client.meta.events.register_last("before-send.s3", simulate)
        return client

    monkeypatch.setattr(save, "create_r2_client", connect)
    expected = 3
    if with_release:
        monkeypatch.setattr(save.store, "code_revision", lambda: save.WORKER)
        doc = dict(
            worker_code=save.WORKER,
            daily_receipt_sha256="a" * 64,
            candidate=dict(
                candidate_generation="daily-current-" + "b" * 24, reuse_manifest_sha256="e" * 64
            ),
        )
        folder = tmp_path / "private"
        folder.mkdir()
        qualification = folder / "qualification.json"
        qualification.write_bytes(save.store.encode(doc))
        archive = tmp_path / "candidate.zip"
        pointer = dict(
            generation_id=doc["candidate"]["candidate_generation"], receipt_sha256="a" * 64
        )
        with zipfile.ZipFile(archive, "x") as z:
            z.writestr(
                "worker.json", json.dumps(dict(code=save.WORKER, pointer=pointer, schema_version=1))
            )
        bounds = dict(
            worker=save.store.digest(archive),
            qualification=save.store.digest(qualification),
            max_bytes=10000,
            max_creates=3,
        )
        digest = save.store.sha(save.stage.decision(**bounds))
        index = dict(seed=pair["seed"][1], historical=pair["historical"][1], release=digest)
        pair.update(
            approved=save.store.sha(save.store.encode(index)), release=(archive, folder, bounds)
        )

        def checked(path, pin):
            assert path == folder and pin == bounds["qualification"]
            return folder / pointer["generation_id"], "e" * 64, None, lambda: None

        monkeypatch.setattr(save.stage.preview, "_checked_preview", checked)
        expected = 7
    saved = save.preserve(config, **pair)
    assert saved["new_bytes"] == sum(map(len, bodies.values()))
    assert saved["requests"] == dict(LIST=1, PUT=expected, GET=expected * 2)
    assert list(bodies)[-1] == backup._name(pair["approved"])
    assert save.preserve(config, **pair) == dict(new_bytes=0, requests=dict(LIST=1, GET=expected))
    bodies[list(bodies)[0]] = b"x" * len(bodies[list(bodies)[0]])
    with pytest.raises(ValueError, match="checksum"):
        save.preserve(config, **pair)
