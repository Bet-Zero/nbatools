"""Narrow R2 transports for the reviewed GitHub jobs. Runtime uses none of these."""

from __future__ import annotations

import os
import re
import time
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from io import BytesIO
from urllib.parse import parse_qs, unquote, urlsplit

import requests
from botocore.exceptions import ConnectionClosedError, ConnectTimeoutError, ReadTimeoutError

from nbatools.data.data_source import ACTIVE_GENERATION_PATH, R2Config, create_r2_client
from nbatools.data.r2_errors import client_error_code_and_status
from tools import worker_recovery
from tools.preview_stage import PUBLIC

PRIVATE = worker_recovery.BUCKET
POINTER = ACTIVE_GENERATION_PATH.as_posix()
READ_ONLY = {"BACKUP": PRIVATE}
WRITERS = {"STAGE": PUBLIC, "DAILY": PUBLIC, "RECOVERY": PRIVATE}
# All jobs run serially. Reserve space for an initial vault plus publication,
# simultaneous partial work, reporting lag, hosted traffic and recovery.
RESERVE = 300_000_000
MAX_BYTES = 9_000_000_000
MAX_A = 900_000
MAX_B = 9_000_000
QUERY = """
query AccountUse($id: String!, $since: Time!, $start: Time!) {
  viewer { accounts(filter:{accountTag:$id}) {
    r2StorageAdaptiveGroups(limit:1000 filter:{datetime_geq:$since} orderBy:[datetime_DESC]) {
      dimensions { bucketName storageClass datetime }
      max { payloadSize metadataSize objectCount }
    }
    r2OperationsAdaptiveGroups(limit:200 filter:{datetime_geq:$start}) {
      dimensions { actionType }
      sum { requests }
    }
  } }
}
"""


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid account quantity")
    return value


@dataclass(frozen=True)
class Usage:
    observed: datetime
    size: int
    class_a: int
    class_b: int

    def check(self, *, now=None):
        now = now or datetime.now(UTC)
        if (
            not timedelta(0) <= now - self.observed <= timedelta(hours=3)
            or not 0 < _count(self.size) < MAX_BYTES - RESERVE
            or _count(self.class_a) + 20_000 >= MAX_A
            or _count(self.class_b) + 350_000 >= MAX_B
        ):
            raise ValueError("Fresh R2 account headroom required")
        return True

    @property
    def warning(self):
        return self.size >= 7_800_000_000 or self.class_a >= 750_000 or self.class_b >= 7_000_000

    @classmethod
    def from_account(cls, account, now):
        # Include every bucket. Sum each bucket's peak over the recent window.
        storage = account["r2StorageAdaptiveGroups"]
        operations = account["r2OperationsAdaptiveGroups"]
        if not storage or len(storage) >= 1000 or len(operations) >= 200:
            raise ValueError("Missing or truncated account usage")
        peaks, stamps = {}, {}
        for row in storage:
            dims, peak = row["dimensions"], row["max"]
            key = dims["bucketName"]
            size = _count(peak["payloadSize"]) + _count(peak["metadataSize"])
            if dims["storageClass"] != "Standard":
                if size or _count(peak["objectCount"]):
                    raise ValueError("Unexpected non-Standard storage")
                continue
            stamp = datetime.fromisoformat(dims["datetime"])
            if stamp > now or not key:
                raise ValueError("Invalid storage reading")
            stamps[key] = max(stamps.get(key, stamp), stamp)
            peaks[key] = max(peaks.get(key, 0), size)
        if not all(peaks.get(key) for key in (PUBLIC, PRIVATE)):
            raise ValueError("Missing database or private storage reading")
        if not operations and now.day != 1:
            raise ValueError("Missing monthly operation totals")
        a = b = 0
        for row in operations:
            count = _count(row["sum"]["requests"])
            # Unknown operations count against both ceilings.
            b += count
            if row["dimensions"]["actionType"] not in {"GetObject", "HeadObject", "HeadBucket"}:
                a += count
        result = cls(min(stamps.values()), sum(peaks.values()), a, b)
        result.check(now=now)
        return result

    @classmethod
    def manual(cls, snapshot):
        """Owner-reviewed account reading for the exceptional manual environment."""
        if not re.fullmatch(r"[0-9]{10},[0-9]{1,11},[0-9]{1,8},[0-9]{1,9}", snapshot):
            raise ValueError("Invalid capacity statement")
        when, size, a, b = map(int, snapshot.split(","))
        result = cls(datetime.fromtimestamp(when, UTC), size, a, b)
        result.check()
        return result


def account_usage():
    """One fixed read-only account query. Fail closed on partial GraphQL results."""
    now = datetime.now(UTC)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    variables = dict(
        id=os.environ["R2_ACCOUNT_ID"],
        since=(now - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        start=start.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    token = os.environ.pop("CLOUDFLARE_ANALYTICS_TOKEN")
    if not token or not re.fullmatch("[a-f0-9]{32}", variables["id"]):
        raise ValueError("Missing account-only usage access")
    with requests.post(
        "https://api.cloudflare.com/client/v4/graphql",
        json=dict(query=QUERY, variables=variables),
        headers={"Authorization": f"Bearer {token}"},
        allow_redirects=False,
        timeout=(5, 30),
    ) as response:
        if response.status_code != 200:
            raise ValueError("Account reporting unavailable")
        document = response.json()
    if document.get("errors"):
        raise ValueError("Incomplete account usage")
    (account,) = document["data"]["viewer"]["accounts"]
    return Usage.from_account(account, now)


class Guard:
    """Bound all transmitted operations, including retries and failed requests."""

    def __init__(self, config, role, usage, *, initialize=False, read_only=False):
        self.bucket = config.bucket_name
        if (READ_ONLY | WRITERS).get(role) != self.bucket:
            raise ValueError("Wrong storage role")
        self.prefix = f"{config.endpoint_url}/{self.bucket}"
        self.role, self.usage = role, usage
        self.can_write = not read_only and role in WRITERS
        self.allow_pointer = self.can_write
        self.counts = Counter()
        self.limit = (
            60_000_000 if self.bucket == PUBLIC else 150_000_000 if initialize else 45_000_000
        )
        self.transferred = 0

    def __call__(self, request, **kwargs):
        target = urlsplit(request.url)
        path = unquote(target.path)
        if (
            not request.url.startswith(self.prefix)
            or (path != f"/{self.bucket}" and not path.startswith(f"/{self.bucket}/"))
            or target.fragment
            or set(path.split("/")) & {".", ".."}
            or "//" in path
            or "\\" in path
        ):
            raise ValueError("Unexpected R2 destination")
        key = path.removeprefix("/" + self.bucket).lstrip("/")
        public = self.bucket == PUBLIC
        head = POINTER if public else worker_recovery.HEAD
        immutable = (
            key.startswith("generations/") if public else re.fullmatch("objects/[a-f0-9]{64}", key)
        )
        method = request.method
        if not key and method == "GET" and self.can_write:
            params = parse_qs(target.query, keep_blank_values=True)
            if params.get("list-type") != ["2"] or params.keys() - {
                "list-type",
                "encoding-type",
                "continuation-token",
                "max-keys",
            }:
                raise ValueError("Unexpected inventory request")
            kind = "inventory"
        elif key != head and not immutable:
            raise ValueError("Unexpected R2 path")
        elif method in {"GET", "HEAD"} and target.query in (
            "",
            "x-id=GetObject",
            "x-id=HeadObject",
        ):
            kind = "read"
        elif method == "PUT" and self.can_write and target.query in ("", "x-id=PutObject"):
            headers = request.headers
            size = int(
                headers.get("X-Amz-Decoded-Content-Length", headers.get("Content-Length", -1))
            )
            create = headers.get("If-None-Match") in ("*", b"*")
            match = headers.get("If-Match")
            if size < 0:
                raise ValueError("Unknown R2 write length")
            if key == head:
                if (
                    not self.allow_pointer
                    or size > 4096
                    or not (
                        (match and match not in ("*", b"*") and not create)
                        or (not public and create and not match)
                    )
                ):
                    raise ValueError("Missing compare-and-swap condition")
                kind = "pointer"
            elif create and not match:
                kind = "create"
                self.transferred += size
                if self.transferred > self.limit:
                    raise ValueError("Storage increment exhausted")
            else:
                raise ValueError("Immutable conditional creation required")
            # A verified rollback must remain possible even if a reading expires.
            if kind == "create":
                self.usage.check()
        else:
            raise ValueError("Unexpected R2 operation")
        self.counts[kind] += 1
        maximum = dict(inventory=100, read=12_000, create=250, pointer=4 if public else 24)
        if self.counts[kind] > maximum[kind]:
            raise ValueError("Storage operation budget exhausted")


class BoundedClient:
    """Only the approved calls are exposed. Retry short read failures, never a write."""

    def __init__(self, raw, guard):
        self._raw, self.guard = raw, guard
        self.retries = 0
        raw.meta.events.register_first("before-send.s3", guard)

    def _read(self, operation, kwargs):
        for attempt in range(3):
            try:
                return operation(**kwargs)
            except Exception as exc:
                _, status = client_error_code_and_status(exc)
                transient = isinstance(
                    exc, (ConnectionClosedError, ConnectTimeoutError, ReadTimeoutError)
                ) or status in (429, 500, 502, 503, 504)
                if not transient or attempt == 2 or self.retries >= 24:
                    raise
                retry = (
                    getattr(exc, "response", {})
                    .get("ResponseMetadata", {})
                    .get("HTTPHeaders", {})
                    .get("retry-after", "0")
                )
                if not str(retry).isdecimal() or int(retry) > 30:
                    raise
                self.retries += 1
                time.sleep(max(2**attempt, int(retry)))

    def get_object(self, **kwargs):
        return self._read(self._raw.get_object, kwargs)

    def head_object(self, **kwargs):
        return self._read(self._raw.head_object, kwargs)

    def put_object(self, **kwargs):
        return self._raw.put_object(**kwargs)

    def get_paginator(self, operation):
        if operation != "list_objects_v2":
            raise ValueError("Only bounded inventory is supported")
        return self._raw.get_paginator(operation)

    def close(self):
        self._raw.close()


def role_config(role, usage):
    if not usage.check():
        raise ValueError("Missing account allowance")
    account = os.environ["R2_ACCOUNT_ID"]
    key, secret = (
        os.environ.pop(f"{role}_{suffix}") for suffix in ("ACCESS_KEY_ID", "SECRET_ACCESS_KEY")
    )
    if not re.fullmatch("[a-f0-9]{32}", account) or not key or not secret:
        raise ValueError("Missing protected access")
    return R2Config(account, key, secret, (READ_ONLY | WRITERS)[role])


def connect(role, usage, *, initialize=False, read_only=False):
    config = role_config(role, usage)
    guard = Guard(config, role, usage, initialize=initialize, read_only=read_only)
    return BoundedClient(create_r2_client(config, query_io_timeout=60), guard)


class PairedReads:
    """One fresh GET per metadata/body pair within a single full validation pass."""

    def __init__(self, client):
        self.client = client
        self.pending = {}
        self.buffered = 0

    def boundary(self):
        if self.pending or self.buffered:
            raise ValueError("Unconsumed object verification")

    def __getattr__(self, name):
        self.boundary()
        return getattr(self.client, name)

    def head_object(self, *, Bucket, Key):
        pair = Bucket, Key
        if not Key.startswith("generations/") or pair in self.pending or len(self.pending) >= 1000:
            raise ValueError("Unexpected inventory request")
        reply = self.client.get_object(Bucket=Bucket, Key=Key)
        with closing(reply["Body"]) as stream:
            n = reply["ContentLength"]
            if not 0 <= n <= 500_000_000 - self.buffered:
                raise ValueError("Verification buffer limit")
            raw = stream.read(n + 1)
            if len(raw) != n:
                raise ValueError("Object length changed")
        headers = dict(ContentLength=n, Metadata=reply.get("Metadata"))
        self.pending[pair] = (headers, raw)
        self.buffered += n
        return headers

    def get_object(self, *, Bucket, Key):
        item = self.pending.pop((Bucket, Key), None)
        if item is None:
            self.boundary()
            return self.client.get_object(Bucket=Bucket, Key=Key)
        headers, raw = item
        self.buffered -= len(raw)
        return dict(headers, Body=BytesIO(raw))
