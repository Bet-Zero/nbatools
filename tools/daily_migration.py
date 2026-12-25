"""Offline, copy-only transition of a verified worker. No scheduler or remote client.

Register the original release as usual. Supply the independently reviewed inventory
digest and both commits. Keep the original vault and checkout for rollback. The new
checkout also needs the independently pinned lineage, never a file from the vault.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import daily_store as store
from tools import worker_recovery as recovery

_active = ContextVar("approved_worker_lineage", default=None)


@dataclass(frozen=True)
class Lineage:
    previous: str
    current: str
    receipt: str
    original: str
    claims: tuple[tuple[str, str], ...]

    @property
    def digest(self):
        return store.sha(store.encode(asdict(self)))


@contextmanager
def registered(lineage, expected_sha256):
    """No implicit registration from a checkpoint, a receipt or the environment."""
    from tools.daily_handoff import CLAIM

    if (
        _active.get() is not None
        or lineage.digest != expected_sha256
        or lineage.current != store.code_revision()
        or not all(re.fullmatch("[a-f0-9]{40}", c) for c in (lineage.previous, lineage.current))
        or lineage.previous == lineage.current
        or len(dict(lineage.claims)) != len(lineage.claims)
        or any(not CLAIM.fullmatch(name) for name, _ in lineage.claims)
    ):
        raise ValueError("Unapproved worker transition")
    for digest in [lineage.receipt, lineage.original, *(pin for _, pin in lineage.claims)]:
        recovery._pin(digest)
    token = _active.set(lineage)
    try:
        yield
    finally:
        _active.reset(token)


def receipt_code(code, digest):
    lineage = _active.get()
    if lineage and lineage.current == code and lineage.receipt == digest:
        return lineage.previous
    return code


def require_boundary(code, seen, seed):
    """A registered successor may not fork from a different historical head."""
    lineage = _active.get()
    if (
        lineage
        and lineage.current == code
        and lineage.receipt != seed
        and lineage.receipt not in seen
    ):
        raise ValueError("Missing approved predecessor in receipt history")


def authorized_predecessor(code, predecessor):
    lineage = _active.get()
    if lineage is not predecessor or lineage.current != code:
        raise ValueError("Missing approved migration")
    return lineage.previous


def claim_code(code, name, raw):
    lineage = _active.get()
    if lineage and lineage.current == code and (name, store.sha(raw)) in lineage.claims:
        return lineage.previous
    return code


def inventory(vault):
    """Same allowlist, retry pins and size limits as protected recovery."""
    store._local(vault)
    files = recovery._snapshot(vault)
    if set(files.values()) != {p for p in vault.rglob("*") if p.is_file()}:
        raise ValueError("Use a clean restored recovery snapshot")
    return {name: store.digest(path) for name, path in files.items()}


def prepare(vault: Path, destination: Path, *, original_sha256, previous, current):
    """Validate both backups, including a staged-to-hosted receipt and pending cache, offline."""
    from nbatools.operations.production_publication_evidence import load_daily_authority
    from tools import daily_handoff as handoff
    from tools import daily_worker as worker

    handoff._separate(vault, destination)
    if destination.exists() or recovery._active.get() is not None:
        raise ValueError("Migration requires a new, offline destination")
    files = inventory(vault)
    if store.sha(store.encode(files)) != original_sha256:
        raise ValueError("Unexpected predecessor inventory")
    head = store.read(vault / worker.HEAD)
    folder = head["directory"]
    retry = head.get("retry")
    if (
        "transaction" in head
        or head["code_sha"] != previous
        or not re.fullmatch("initial|[a-f0-9]{32}", folder)
        or (
            retry
            and (
                not re.fullmatch("[a-f0-9]{32}", retry["directory"]) or retry["directory"] == folder
            )
        )
        or (folder == "initial" and head["hosted"])
    ):
        raise ValueError("Unresolved or incompatible predecessor")
    lineage = Lineage(
        previous,
        current,
        head["receipt_sha256"],
        original_sha256,
        tuple(
            sorted(
                (name.split("/")[1], pin) for name, pin in files.items() if name.startswith("runs/")
            )
        ),
    )
    authority = None
    if folder != "initial":
        authority = load_daily_authority(
            vault / folder / "authority.json", head["authority_sha256"]
        )
        if authority.code_sha != previous:
            raise ValueError("Unexpected predecessor authority")
    with registered(lineage, lineage.digest), TemporaryDirectory(dir=destination.parent) as scratch:
        out = Path(scratch) / "vault"
        for name, pin in files.items():
            if name != worker.HEAD and not name.endswith(".zip"):
                raw = (vault / name).read_bytes()
                if store.sha(raw) != pin:
                    raise ValueError("Private metadata changed during migration")
                store._write_once(out / name, raw)
        upgraded = dict(head)
        archives = [(folder, head["worker_sha256"])]
        if retry:
            archives.append((retry["directory"], retry["sha256"]))
        for name, pin in archives:
            root = Path(scratch) / name
            handoff._restore(vault / name / "worker.zip", pin, root, predecessor=lineage)
            if head["hosted"]:
                worker._attach(
                    root, store.read(out / folder / "publication/receipt.json"), authority
                )
            pointer, _, verified = store.verified_state(root, current)
            if pointer != {key: head[key] for key in pointer} or verified != authority:
                raise ValueError("Predecessor or retry differs from verified recovery")
            if folder == "initial":
                archive = root / "backups" / pointer["generation_id"] / "generation.zip"
                if pointer["receipt_sha256"] not in store.QUALIFIED or store.archive_pins(
                    archive
                ) != (pointer["manifest_sha256"], head["answers_sha256"]):
                    raise ValueError("Initial qualification or answers differ")
            (out / name).mkdir(exist_ok=True, parents=True)
            saved = handoff.checkpoint(root, out / name / "worker.zip")
            if saved["code_sha"] != current or saved["generation"] != pointer["generation_id"]:
                raise ValueError("Worker changed during migration")
            if name == folder:
                upgraded.update(code_sha=current, worker_sha256=saved["sha256"])
            else:
                upgraded["retry"] = dict(retry, sha256=saved["sha256"])
        store._write_once(out / worker.HEAD, store.encode(upgraded))
        if inventory(vault) != files or store.code_revision() != current:
            raise ValueError("Predecessor or checkout changed during migration")
        migrated = store.sha(store.encode(inventory(out)))
        out.rename(destination)
    return lineage, migrated
