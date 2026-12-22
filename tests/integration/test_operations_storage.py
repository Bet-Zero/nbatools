"""The worker cannot use the web reader or exceed the approved operation envelope."""

from datetime import UTC, datetime, timedelta
from io import BytesIO
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError

from tools import operations_storage as storage

NOW = datetime(2026, 12, 22, 7, tzinfo=UTC)
USAGE = storage.Usage(datetime.now(UTC), 4_800_000_000, 1000, 130000)


def account():
    def item(bucket, count, when):
        return {
            "dimensions": {
                "bucketName": bucket,
                "storageClass": "Standard",
                "datetime": when.isoformat(),
            },
            "max": {"payloadSize": count, "metadataSize": 100, "objectCount": 1},
        }

    return {
        "r2StorageAdaptiveGroups": [
            item(storage.PUBLIC, 4_000_000_000, NOW),
            item(storage.PUBLIC, 4_001_000_000, NOW - timedelta(hours=1)),
            item(storage.PRIVATE, 300_000_000, NOW),
            item("other-project", 200_000_000, NOW),
        ],
        "r2OperationsAdaptiveGroups": [
            {"dimensions": {"actionType": "GetObject"}, "sum": {"requests": 530}},
            {"dimensions": {"actionType": "PutObject"}, "sum": {"requests": 3}},
            {"dimensions": {"actionType": "Unknown"}, "sum": {"requests": 1}},
        ],
    }


def test_includes_other_projects_and_rolling_peaks():
    assert storage.Usage.from_account(account(), NOW) == storage.Usage(NOW, 4_501_000_300, 4, 534)


@pytest.mark.parametrize("bad", ["old", "missing", "truncated", "size", "class", "writes", "reads"])
def test_reject_unreliable_or_insufficient_capacity(bad):
    a = account()
    s = a["r2StorageAdaptiveGroups"]
    ops = a["r2OperationsAdaptiveGroups"]
    if bad == "old":
        s[-1]["dimensions"]["datetime"] = (NOW - timedelta(hours=4)).isoformat()
    if bad == "missing":
        s.pop(2)
    if bad == "truncated":
        s *= 250
    if bad == "size":
        s[-1]["max"]["payloadSize"] = 5_000_000_000
    if bad == "class":
        s[-1]["dimensions"]["storageClass"] = "InfrequentAccess"
    if bad == "writes":
        ops[-1]["sum"]["requests"] = 880_000
    if bad == "reads":
        ops[0]["sum"]["requests"] = 8_650_000
    with pytest.raises(ValueError):
        storage.Usage.from_account(a, NOW)


def test_manual_consumption_statement_expires_and_cannot_be_code():
    recent = int(datetime.now(UTC).timestamp()) - 60
    assert storage.Usage.manual(f"{recent},7800000000,600,150000").warning
    for field in ("-1", "0", "2;echo", "false", "9000000000"):
        with pytest.raises(ValueError):
            storage.Usage.manual(f"{recent},{field},600,150000")
    with pytest.raises(ValueError):
        storage.Usage.manual(f"{recent - 12000},4900000000,600,150000")


def client(monkeypatch, role, *, read_only=False):
    monkeypatch.setenv("R2_ACCOUNT_ID", "1" * 32)
    monkeypatch.setenv(role + "_ACCESS_KEY_ID", "example")
    monkeypatch.setenv(role + "_SECRET_ACCESS_KEY", "example")
    target = storage.connect(role, USAGE, read_only=read_only)
    assert role + "_SECRET_ACCESS_KEY" not in storage.os.environ

    def stop(**kwargs):
        raise Offline()

    target._raw.meta.events.register_last("before-send.s3", stop)
    return target


class Offline(Exception):
    pass


def test_staging_can_create_immutable_files_without_permission_to_switch(monkeypatch):
    c = client(monkeypatch, "STAGE")
    c.guard.allow_pointer = False
    with pytest.raises(Offline):
        c.put_object(Bucket=storage.PUBLIC, Key="generations/one/file", Body=b"x", IfNoneMatch="*")
    with pytest.raises(ValueError):
        c.put_object(Bucket=storage.PUBLIC, Key=storage.POINTER, Body=b"x", IfMatch='"prior"')


@pytest.mark.parametrize("role", ["RECOVERY", "DAILY"])
def test_preflight_can_only_read_even_with_a_publisher_key(monkeypatch, role):
    c = client(monkeypatch, role, read_only=True)
    bucket = c.guard.bucket
    head = storage.worker_recovery.HEAD if role == "RECOVERY" else storage.POINTER
    with pytest.raises(Offline):
        c.get_object(Bucket=bucket, Key=head)
    with pytest.raises(ValueError):
        c.put_object(Bucket=bucket, Key=head, Body=b"x", IfMatch='"valid"')


def test_production_admission_binds_only_one_guarded_client_and_the_actual_event(monkeypatch):
    from tools import daily_publication as publication
    from tools import daily_worker as worker

    publisher = client(monkeypatch, "DAILY")
    other = client(monkeypatch, "DAILY")
    code, head = "a" * 40, "b" * 40
    event = dict(
        repository="Bet-Zero/nbatools",
        ref="refs/heads/main",
        workflow_ref="Bet-Zero/nbatools/.github/workflows/daily-core-refresh.yml@refs/heads/main",
        run_attempt="1",
        run_id="456",
        event_name="schedule",
        schedule="17 9 * * *",
        sha=head,
        worker_sha=code,
    )
    scheduled = worker.Scheduled(publisher, storage.PUBLIC, event, USAGE.check, head)
    with pytest.raises(ValueError):
        scheduled.authorize(code)
    for wrong in (
        other.guard,
        client(monkeypatch, "BACKUP"),
        client(monkeypatch, "STAGE"),
        client(monkeypatch, "DAILY", read_only=True),
    ):
        with (
            pytest.raises(publication.GenerationPublicationError),
            publication.scheduled_client(wrong),
        ):
            pytest.fail("Admitted an unauthorized publisher")
    with publication.scheduled_client(publisher):
        assert scheduled.authorize(code) == "456"
        assert not publication.admits(other, storage.PUBLIC)
        assert not publication.admits(publisher, storage.PRIVATE)
        for key in event:
            with monkeypatch.context() as patch:
                patch.setitem(event, key, "different")
                with pytest.raises(ValueError):
                    scheduled.authorize(code)
    assert not publication.admits(publisher, storage.PUBLIC)


@pytest.mark.parametrize("role", ["DAILY", "STAGE", "RECOVERY", "BACKUP"])
def test_on_wire_guard_blocks_changed_buckets_overwrites_and_wrong_paths(monkeypatch, role):
    c = client(monkeypatch, role)
    private = role in ("RECOVERY", "BACKUP")
    bucket = storage.PRIVATE if private else storage.PUBLIC
    other = storage.PUBLIC if private else storage.PRIVATE
    key = "objects/" + "1" * 64 if private else "generations/one/current"
    head = "worker/current.json" if private else storage.POINTER
    with pytest.raises(Offline):
        c.get_object(Bucket=bucket, Key=key)
    with pytest.raises(Offline):
        c.head_object(Bucket=bucket, Key=head)
    with pytest.raises(ValueError):
        c.get_object(Bucket=other, Key=key)
    with pytest.raises(ValueError):
        c.get_object(Bucket=bucket, Key="unexpected/file")
    with pytest.raises(ValueError):
        c.put_object(Bucket=bucket, Key=key, Body=b"x")
    with pytest.raises(ValueError):
        c.put_object(Bucket=bucket, Key=head, Body=b"x")
    with pytest.raises(ValueError):
        c.put_object(Bucket=bucket, Key=head, Body=b"x", IfMatch="*")
    with pytest.raises(ValueError):
        c._raw.delete_object(Bucket=bucket, Key=key)
    expected = ValueError if role == "BACKUP" else Offline
    with pytest.raises(expected):
        c.put_object(Bucket=bucket, Key=key, Body=b"x", IfNoneMatch="*")
    with pytest.raises(expected):
        c.put_object(Bucket=bucket, Key=head, Body=b"x", IfMatch='"prior"')
    with pytest.raises(Offline if role == "RECOVERY" else ValueError):
        c.put_object(Bucket=bucket, Key=head, Body=b"x", IfNoneMatch="*")
    with pytest.raises(expected):
        next(iter(c.get_paginator("list_objects_v2").paginate(Bucket=bucket)))
    c.close()


def test_before_send_charges_attempted_bytes_and_stops_requests(monkeypatch):
    c = client(monkeypatch, "DAILY")
    guard = c.guard
    guard.transferred = guard.limit
    with pytest.raises(ValueError, match="increment"):
        c.put_object(Bucket=storage.PUBLIC, Key="generations/one/name", Body=b"x", IfNoneMatch="*")
    guard.counts["read"] = 12_000
    with pytest.raises(ValueError, match="operation budget"):
        c.get_object(Bucket=storage.PUBLIC, Key=storage.POINTER)
    for url in [guard.prefix + suffix for suffix in ("/../x", "//", "-other/data", "?delete")]:
        with pytest.raises(ValueError):
            guard(SimpleNamespace(method="GET", url=url, headers={}))
    c.close()


def test_retry_transient_read_only_and_respect_long_provider_delay(monkeypatch):
    c = client(monkeypatch, "DAILY")
    delays, attempts = [], []
    monkeypatch.setattr(storage.time, "sleep", delays.append)
    headers = {"retry-after": "3"}

    def timeout(**kwargs):
        attempts.append(kwargs)
        raise ClientError(
            {"ResponseMetadata": {"HTTPStatusCode": 503, "HTTPHeaders": headers}}, "request"
        )

    monkeypatch.setattr(c._raw, "get_object", timeout)
    monkeypatch.setattr(c._raw, "put_object", timeout)
    with pytest.raises(ClientError):
        c.get_object()
    assert delays == [3, 3] and len(attempts) == 3
    with pytest.raises(ClientError):
        c.put_object()
    assert len(attempts) == 4
    headers["retry-after"] = "60"
    with pytest.raises(ClientError):
        c.get_object()
    assert len(attempts) == 5 and len(delays) == 2
    c.close()


def test_verification_pairs_do_not_cross_writes_or_pointer_reads():
    calls = []

    def get(**kwargs):
        calls.append(kwargs["Key"])
        return dict(Body=BytesIO(bytes([len(calls)])), ContentLength=1, Metadata={})

    paired = storage.PairedReads(SimpleNamespace(get_object=get))
    for i in (1, 2):
        request = dict(Bucket=storage.PUBLIC, Key="generations/one/file")
        paired.head_object(**request)
        with pytest.raises(ValueError):
            paired.get_object(Bucket=storage.PUBLIC, Key=storage.POINTER)
        with pytest.raises(ValueError):
            paired.put_object(**request)
        assert paired.get_object(**request)["Body"].read() == bytes([i])
        paired.boundary()
    assert len(calls) == 2
