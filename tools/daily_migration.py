"""Copy-only migration and independently approved worker receipt boundaries.

Register the original release as usual. Supply the independently reviewed inventory
digest and both commits. Keep the original vault and checkout for rollback. The new
checkout also needs the lineage digest pinned by the exact reviewed scheduler.
"""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import daily_store as store
from tools import worker_recovery as recovery

_active = ContextVar("approved_worker_lineage", default=None)
FILE = "lineage.json"


@dataclass(frozen=True)
class Lineage:
    previous: str
    current: str
    receipt: str
    original: str
    claims: tuple[tuple[str, str], ...]
    parent: Lineage | None = None

    @property
    def digest(self):
        return store.sha(store.encode(asdict(self)))

    def chain(self):
        item = self
        while item:
            yield item
            item = item.parent

    def validate(self):
        from tools.daily_handoff import CLAIM

        seen = {self.current}
        for link in self.chain():
            if (
                not all(re.fullmatch("[a-f0-9]{40}", c) for c in (link.previous, link.current))
                or link.previous in seen
                or (link.parent and link.parent.current != link.previous)
                or len(dict(link.claims)) != len(link.claims)
                or any(not CLAIM.fullmatch(name) for name, _ in link.claims)
            ):
                raise ValueError("Unapproved worker transition")
            seen.add(link.previous)
            for digest in [link.receipt, link.original, *(pin for _, pin in link.claims)]:
                recovery._pin(digest)


def _decode(raw, expected_sha256):
    if len(raw) > recovery.MAX_METADATA or store.sha(raw) != recovery._pin(expected_sha256):
        raise ValueError("Unapproved lineage digest")

    def parse(fields):
        return Lineage(
            fields["previous"],
            fields["current"],
            fields["receipt"],
            fields["original"],
            tuple((k, v) for k, v in fields["claims"]),
            parse(fields["parent"]) if fields["parent"] is not None else None,
        )

    try:
        result = parse(json.loads(raw))
        result.validate()
        if store.encode(asdict(result)) != raw:
            raise ValueError
    except (KeyError, TypeError, ValueError, RecursionError):
        raise ValueError("Invalid approved lineage") from None
    return result


@contextmanager
def approved(binding, reader):
    """Called only after exact workflow, event and checkout verification."""
    if binding.lineage_sha256 is None:
        if _active.get() is not None:
            raise ValueError("Unexpected lineage on an original checkout")
        yield
        return
    pin = recovery._pin(binding.lineage_sha256)
    lineage = _decode(reader.fetch(pin), pin)
    if binding.revision != lineage.current:
        raise ValueError("Lineage does not cover this release")
    with registered(lineage, pin):
        yield


def check_head(head, inventory_pin):
    lineage = _active.get()
    if lineage is None:
        if "lineage_sha256" in head or inventory_pin is not None:
            raise ValueError("Missing independent worker approval")
    elif (
        head["code_sha"] != lineage.current
        or head.get("lineage_sha256") != lineage.digest
        or inventory_pin != lineage.digest
    ):
        raise ValueError("Worker and approved lineage differ")


def check_vault(vault, head):
    path = vault / FILE
    check_head(head, store.digest(path) if path.is_file() else None)


@contextmanager
def registered(lineage, expected_sha256):
    """No implicit registration from a checkpoint, a receipt or the environment."""
    if (
        _active.get() is not None
        or lineage.digest != expected_sha256
        or lineage.current != store.code_revision()
    ):
        raise ValueError("Unapproved worker transition")
    lineage.validate()
    token = _active.set(lineage)
    try:
        yield
    finally:
        _active.reset(token)


def receipt_code(code, digest):
    lineage = _active.get()
    if lineage:
        # Several releases can share a boundary when no publication intervened.
        for link in lineage.chain():
            if link.current == code and link.receipt == digest:
                code = link.previous
    return code


def require_boundary(code, seen, seed):
    """A registered successor may not fork from a different historical head."""
    lineage = _active.get()
    if lineage:
        for link in lineage.chain():
            if link.current == code:
                if link.receipt != seed and link.receipt not in seen:
                    raise ValueError("Missing approved predecessor in receipt history")
                code = link.previous


def authorized_predecessor(code, predecessor):
    lineage = _active.get()
    if lineage is not predecessor or lineage.current != code:
        raise ValueError("Missing approved migration")
    return lineage.previous


def claim_code(code, name, raw):
    lineage = _active.get()
    if lineage:
        claim = (name, store.sha(raw))
        for link in lineage.chain():
            if link.current == code and claim in link.claims:
                code = link.previous
    return code


def inventory(vault):
    """Same allowlist, retry pins and size limits as protected recovery."""
    store._local(vault)
    files = recovery._snapshot(vault)
    if set(files.values()) != {p for p in vault.rglob("*") if p.is_file()}:
        raise ValueError("Use a clean restored recovery snapshot")
    return {name: store.digest(path) for name, path in files.items()}


def prepare(
    vault: Path,
    destination: Path,
    *,
    original_sha256,
    previous,
    current,
    previous_lineage_sha256=None,
):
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
    if (
        files.get(FILE) != previous_lineage_sha256
        or head.get("lineage_sha256") != previous_lineage_sha256
        or ("lineage_sha256" in head) != (previous_lineage_sha256 is not None)
    ):
        raise ValueError("Missing or stale predecessor approval")
    parent = (
        _decode((vault / FILE).read_bytes(), previous_lineage_sha256)
        if previous_lineage_sha256 is not None
        else None
    )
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
        parent,
    )
    authority = None
    if folder != "initial":
        authority = load_daily_authority(
            vault / folder / "authority.json", head["authority_sha256"]
        )
    with registered(lineage, lineage.digest), TemporaryDirectory(dir=destination.parent) as scratch:
        if authority and authority.code_sha != receipt_code(previous, head["receipt_sha256"]):
            raise ValueError("Unexpected predecessor authority")
        out = Path(scratch) / "vault"
        for name, pin in files.items():
            if name not in {worker.HEAD, FILE} and not name.endswith(".zip"):
                raw = (vault / name).read_bytes()
                if store.sha(raw) != pin:
                    raise ValueError("Private metadata changed during migration")
                store._write_once(out / name, raw)
        approved_bytes = store.encode(asdict(lineage))
        _decode(approved_bytes, lineage.digest)
        store._write_once(out / FILE, approved_bytes)
        upgraded = dict(head, lineage_sha256=lineage.digest)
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
        check_vault(out, upgraded)
        if inventory(vault) != files or store.code_revision() != current:
            raise ValueError("Predecessor or checkout changed during migration")
        migrated = store.sha(store.encode(inventory(out)))
        out.rename(destination)
    return lineage, migrated
