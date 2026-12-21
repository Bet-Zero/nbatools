"""Materialize one authenticated R2 generation for local tests. GET only."""

import argparse
import hashlib
import json
import os
import re
import shlex
import sys
import tempfile
import time
from contextlib import closing, redirect_stdout
from pathlib import Path
from urllib.parse import quote

import requests
from botocore.exceptions import BotoCoreError, ClientError
from urllib3.exceptions import HTTPError as StreamError

from nbatools.data.data_source import (
    ACTIVE_GENERATION_PATH,
    DataSourceError,
    R2Config,
    create_r2_client,
    validate_data_generation_id,
)
from nbatools.data.generation_manifest import MANIFEST_PATH
from nbatools.pipeline.generation_publication import validate_staged_generation
from nbatools.pipeline.local_snapshot import check_tree
from tools.cloud_backup import BACKUP_MAX_MANIFEST_BYTES, _verified_object, inventory
from tools.cloud_nba_archive import _DirectArchiveSession

BUCKET = "nbatools-data"
ROOT = Path(__file__).resolve().parents[1]


class _CloudflareReader:
    """GET only. A network vault can inject the bearer token after the request leaves."""

    def __init__(self, account, token):
        self._base = (
            f"https://api.cloudflare.com/client/v4/accounts/{account}/r2/buckets/{BUCKET}/objects/"
        )
        self._session = _DirectArchiveSession()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/octet-stream",
                "Accept-Encoding": "identity",
            }
        )
        # Preserve proxy/TLS settings without looking up unrelated netrc credentials.
        self._session.auth = lambda req: req
        self._next = 0.0

    def close(self):
        self._session.close()

    def get_object(self, *, Bucket, Key):
        if (
            Bucket != BUCKET
            or not (Key == ACTIVE_GENERATION_PATH.as_posix() or Key.startswith("generations/"))
            or set(Key.split("/")) & {"", "..", "."}
            or "\\" in Key
        ):
            raise ValueError("Unexpected R2 read target")
        # Leave at least half of the shared 1,200 calls/5 minutes for other clients.
        delay = self._next - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self._next = time.monotonic() + 0.5
        try:
            response = self._session.get(
                self._base + quote(Key, safe="/"), stream=True, allow_redirects=False, timeout=30
            )
        except requests.RequestException:
            raise ValueError("R2 connection failed. Check the protected API binding.") from None
        if (
            response.status_code != 200
            or response.headers.get("Content-Encoding", "identity") != "identity"
        ):
            response.close()
            raise ValueError(f"R2 object unavailable (HTTP {response.status_code}). No retry.")
        return {"Body": response.raw}


def reader():
    account = os.getenv("R2_ACCOUNT_ID", "")
    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV"):
        raise ValueError("Use a trusted local checkout for retrieval")
    token = os.getenv("NBA_R2_READ_TOKEN")
    key = os.getenv("R2_ACCESS_KEY_ID")
    secret = os.getenv("R2_SECRET_ACCESS_KEY")
    if not (re.fullmatch("[a-f0-9]{32}", account) and (token or (key and secret))):
        raise ValueError("Provide protected read-only R2 access for nbatools-data")
    if token:
        return _CloudflareReader(account, token)
    return create_r2_client(R2Config(account, key, secret, BUCKET), query_io_timeout=30)


def _read(client, key, limit):
    body = client.get_object(Bucket=BUCKET, Key=key)["Body"]
    try:
        payload = body.read(limit + 1)
    finally:
        body.close()
    if len(payload) > limit:
        raise ValueError("Oversized R2 metadata")
    return payload


def _active(client):
    pointer = json.loads(_read(client, ACTIVE_GENERATION_PATH.as_posix(), 65536))
    if not isinstance(pointer, dict):
        raise ValueError("Invalid R2 active generation pointer")
    return pointer.get("generation_id"), pointer.get("manifest_sha256")


def _validate_pin(generation, digest):
    if not isinstance(generation, str) or not isinstance(digest, str):
        raise ValueError("Missing R2 generation or manifest checksum")
    try:
        validate_data_generation_id(generation)
    except DataSourceError:
        raise ValueError("Invalid R2 generation identifier") from None
    if generation == "legacy" or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Expected an immutable generation and SHA-256")


def _manifest(client, generation, digest):
    raw = _read(client, f"generations/{generation}/{MANIFEST_PATH}", BACKUP_MAX_MANIFEST_BYTES)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("R2 manifest checksum mismatch")
    manifest = json.loads(raw)
    if not isinstance(manifest, dict) or manifest.get("generation_id") != generation:
        raise ValueError("Wrong R2 generation")
    return raw, inventory(manifest)


def check_access():
    """Two authenticated reads. No list, data download, write probe or stored keys."""
    with closing(reader()) as client:
        generation, digest = _active(client)
        _validate_pin(generation, digest)
        _, files = _manifest(client, generation, digest)
        return dict(generation_id=generation, manifest_sha256=digest, files=len(files))


def materialize(cache, *, pin=None, connect=reader):
    client = None

    def open_client():
        nonlocal client
        if client is None:
            client = connect()
        return client

    try:
        return _materialize(cache, pin, open_client)
    finally:
        if hasattr(client, "close"):
            client.close()


def _materialize(cache, pin, connect):
    if (
        cache.resolve() != cache
        or cache.is_relative_to(ROOT)
        or os.getenv("VERCEL")
        or os.getenv("VERCEL_ENV")
    ):
        raise ValueError("Use a private absolute cache outside the repository, locally only")
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    if cache.stat().st_uid != os.getuid() or cache.stat().st_mode & 0o077:
        raise ValueError("Cache must be owner-only")
    generation, digest = pin or _active(connect())
    _validate_pin(generation, digest)
    target = cache / digest
    tree = Path("data/generations") / generation
    if target.exists() or target.is_symlink():
        if (target / tree).resolve() != target / tree:
            raise ValueError("Unsafe cached path")
        check_tree(target / tree, digest)
    else:
        client = connect()
        raw, files = _manifest(client, generation, digest)
        with tempfile.TemporaryDirectory(dir=cache) as directory:
            stage = Path(directory) / "snapshot"
            root = stage / tree
            (root / MANIFEST_PATH).parent.mkdir(parents=True)
            (root / MANIFEST_PATH).write_bytes(raw)
            for name, item in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(
                    _verified_object(
                        client,
                        BUCKET,
                        item.object_key(generation, name),
                        size=item.size_bytes,
                        digest=item.sha256,
                    )
                )
            validate_staged_generation(root, generation)
            check_tree(root, digest)
            if not pin and _active(client) != (generation, digest):
                raise ValueError("Active generation changed during download. Retry.")
            stage.rename(target)
    return target, generation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT.parent / ".nba-published")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--pin", nargs=2, metavar=("GENERATION", "MANIFEST_SHA256"))
    selection.add_argument(
        "--check", action="store_true", help="Verify access to the active manifest only"
    )
    args = parser.parse_args()
    try:
        if args.check:
            print(json.dumps(check_access()))
            return
        with redirect_stdout(sys.stderr):
            root, generation = materialize(args.cache.absolute(), pin=args.pin)
    except (BotoCoreError, ClientError, StreamError) as exc:
        parser.error(f"Read-only R2 request failed ({type(exc).__name__}). Check access.")
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
    print("unset NBATOOLS_DATA_GENERATION_MANIFEST_SHA256 NBATOOLS_PREVIEW_CANDIDATE_MANIFEST")
    print("export DATA_SOURCE=local")
    print("export NBATOOLS_DATA_ROOT=" + shlex.quote(str(root)))
    print("export NBATOOLS_DATA_GENERATION=" + generation)


if __name__ == "__main__":
    main()
