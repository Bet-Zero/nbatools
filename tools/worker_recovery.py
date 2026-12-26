"""Private recovery on a separately permissioned R2 Standard bucket.

Only a protected caller can inject a client and an account allowance check.
No ambient credentials, public URLs, production client, automation or deletion.
"""

from __future__ import annotations

import json
import re
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path
from tempfile import TemporaryDirectory

from nbatools.data.r2_errors import is_not_found
from tools import daily_store as store

BUCKET = "nbatools-worker-recovery"
HEAD = "worker/current.json"
MAX_CHECKPOINT = 400_000_000
MAX_METADATA = 5_000_000
MAX_FILES = 1024
MAX_RESTORE = 1_300_000_000
MEMBER = re.compile(
    r"verified\.json|lineage\.json|runs/(?:update|monitor|restore)-\d{8}T\d{4}\.json"
    r"|(?:initial|[a-f0-9]{32})/(?:worker\.zip|authority\.json|proposal\.json"
    r"|publication/(?:intent|receipt|result)\.json)"
)
_active = ContextVar("private_recovery", default=None)


def _pin(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("Expected a protected SHA-256")
    return value


def _name(pin):
    return "objects/" + _pin(pin)


class Recovery:
    """Use a no-retry client. Charge potential new bytes before each conditional write."""

    def __init__(self, client, allowance=None):
        self.client = client
        self.allowance = allowance

    def _read(self, key, maximum):
        response = self.client.get_object(Bucket=BUCKET, Key=key)
        with closing(response["Body"]) as body:
            raw = body.read(maximum + 1)
        if not raw or len(raw) > maximum or len(raw) != response["ContentLength"]:
            raise ValueError("Private object size differs")
        return raw, response.get("ETag")

    def fetch(self, pin, maximum=MAX_METADATA):
        raw, _ = self._read(_name(pin), maximum)
        if store.sha(raw) != pin:
            raise ValueError("Private recovery checksum differs")
        return raw

    def _write(self, key, raw, **condition):
        if not self.allowance or self.allowance(len(raw)) is not True:
            raise ValueError("Check account headroom and private backup limits")
        self.client.put_object(
            Bucket=BUCKET, Key=key, Body=raw, ContentLength=len(raw), **condition
        )

    def preserve(self, raw, pin, maximum=MAX_METADATA):
        key = _name(pin)
        if not raw or len(raw) > maximum or store.sha(raw) != pin:
            raise ValueError("Private backup differs from the reviewed bytes")
        try:
            self.fetch(pin, maximum)
        except Exception as exc:
            if not is_not_found(exc):
                raise
            self._write(key, raw, IfNoneMatch="*")
            self.fetch(pin, maximum)
        return pin

    def save_checkpoint(self, archive, pin):
        """Accept only the existing allowlisted worker format, never a directory."""
        import zipfile

        from tools import daily_handoff

        if archive.is_symlink() or archive.stat().st_size > MAX_CHECKPOINT:
            raise ValueError("Invalid checkpoint")
        with zipfile.ZipFile(archive) as source:
            daily_handoff._check_zip(source)
        return self.preserve(archive.read_bytes(), pin, MAX_CHECKPOINT)

    def resume(self, pin, destination):
        """A detached recovery uses an independent digest and the exact worker checkout."""
        from tools import daily_handoff

        store._local(destination)
        with TemporaryDirectory(dir=destination.parent) as scratch:
            path = Path(scratch) / "worker.zip"
            path.write_bytes(self.fetch(pin, MAX_CHECKPOINT))
            return daily_handoff.resume(path, pin, destination)

    def restore(self, pin, vault, *, layouts=None):
        """Reassemble a protected directory without publishing a head on failure."""
        from tools import worker_parts

        store._local(vault)
        if vault.exists():
            raise ValueError("Restore to a new private directory")
        index = json.loads(self.fetch(pin))
        files = index["files"]
        parts = index.get("layouts", {})
        if "verified.json" not in files or len(files) > MAX_FILES:
            raise ValueError("Incomplete or oversized recovery index")
        if not isinstance(parts, dict) or not parts.keys() <= {
            sha for name, sha in files.items() if name.endswith(".zip")
        }:
            raise ValueError("Unexpected recovery layout")
        with TemporaryDirectory(dir=vault.parent) as scratch:
            root = Path(scratch) / "vault"
            root.mkdir(mode=0o700)
            remaining = MAX_RESTORE
            for name, checksum in files.items():
                if not MEMBER.fullmatch(name):
                    raise ValueError("Unexpected private recovery path")
                limit = MAX_CHECKPOINT if name.endswith(".zip") else MAX_METADATA
                if name.endswith(".zip") and checksum in parts:
                    raw = worker_parts.restore(parts[checksum], checksum, remaining, self.fetch)
                else:
                    raw = self.fetch(checksum, min(limit, remaining))
                store._write_once(root / name, raw)
                remaining -= len(raw)
            root.rename(vault)
        if layouts is not None:
            layouts.update(parts)
        return files

    @contextmanager
    def session(self, vault, *, initialize=False):
        """Use a new private directory per serialized job. A failed flush poisons this run."""
        from tools import worker_parts

        store._local(vault)
        if _active.get() or vault.exists():
            raise ValueError("Expected an isolated recovery session")
        layouts = {}
        if initialize:
            previous, etag, files = None, None, {}
        else:
            raw, etag = self._read(HEAD, 1024)
            if not etag:
                raise ValueError("Missing private head ETag")
            previous = _pin(json.loads(raw)["index"])
            files = self.restore(previous, vault, layouts=layouts)

        failed = False

        def commit():
            nonlocal failed, previous, etag, files
            if failed:
                raise ValueError("Recover on a clean runner after a failed private write")
            failed = True
            pending = _snapshot(vault)
            current = {name: store.digest(path) for name, path in pending.items()}
            if files != current:
                for name, pin in current.items():
                    if files.get(name) != pin:
                        path = pending[name]
                        if name.endswith(".zip"):
                            if path.stat().st_size > MAX_CHECKPOINT:
                                raise ValueError("Invalid checkpoint")
                            if pin not in layouts:
                                layout = worker_parts.save(path.read_bytes(), pin, self.preserve)
                                # The original whole-file digest is still authoritative.
                                worker_parts.restore(layout, pin, MAX_CHECKPOINT, self.fetch)
                                layouts[pin] = layout
                        else:
                            self.preserve(path.read_bytes(), pin)
                active = {key: layouts[key] for key in current.values() if key in layouts}
                index = store.encode(dict(previous=previous, files=current, layouts=active))
                previous = self.preserve(index, store.sha(index))
                payload = store.encode(dict(index=previous))
                condition = {"IfMatch": etag} if etag else {"IfNoneMatch": "*"}
                self._write(HEAD, payload, **condition)
                raw, etag = self._read(HEAD, 1024)
                if not etag or raw != payload:
                    raise ValueError("Private head changed during handoff")
                files = current
            failed = False
            return previous

        token = _active.set(commit)
        try:
            yield commit
            commit()
        finally:
            _active.reset(token)


def _snapshot(vault):
    head = store.read(vault / "verified.json")
    folders = {head["directory"]}
    for name in ("retry", "transaction"):
        if head.get(name):
            folders.add(head[name]["directory"])
    paths = {}
    # A cold worker needs the previous retry, monitor and monthly claim. Older
    # claims remain reachable in the immutable predecessor indexes.
    claims = set()
    for task in ("update", "monitor", "restore"):
        claims.update(sorted((vault / "runs").glob(f"{task}-*.json"))[-6:])
    for path in vault.rglob("*"):
        if path.is_symlink():
            raise ValueError("Unsafe private worker path")
        if not path.is_file() or (path.name.startswith(".") and path.suffix == ".lock"):
            continue
        rel = path.relative_to(vault)
        if not MEMBER.fullmatch(rel.as_posix()):
            raise ValueError("Unexpected private worker file")
        if rel.parts[0] in folders | {"verified.json", "lineage.json"} or path in claims:
            paths[rel.as_posix()] = path
    for record in (head, head.get("transaction"), head.get("retry")):
        if record:
            name = record["directory"] + "/worker.zip"
            if name not in paths or store.digest(paths[name]) != record.get(
                "worker_sha256", record.get("sha256")
            ):
                raise ValueError("Missing or altered private worker backup")
    if len(paths) > MAX_FILES or sum(p.stat().st_size for p in paths.values()) > MAX_RESTORE:
        raise ValueError("Private retention review required")
    return paths


def flush():
    """Complete protected persistence before proceeding across a transaction boundary."""
    if commit := _active.get():
        commit()
