"""Carry the last verified state between disposable workers in private storage.

The checkpoint contains restricted inputs. Never attach it to a public release,
log it, or trust a checksum obtained from the same untrusted download.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import zipfile
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from time import monotonic

from nbatools.operations.daily_evidence import (
    CURRENT_INPUTS,
    PLAYER_EVIDENCE,
    SHA,
    SOURCES,
    TRADITIONAL,
    source_fingerprint,
)
from tools import daily_store as store
from tools.cloud_backup import MAX_ARCHIVE, restore_backup
from tools.daily_probe import local_probe
from tools.daily_update import _probe_required
from tools.readiness_refresh import SourceCache, compact_mirror_record

# Includes ONE verified generation, the current source proofs, and the receipt
# chain. Old checkpoints remain independently recoverable in protected storage.
MAX_PACKAGE = 400_000_000
MAX_EXPANDED = 650_000_000
MAX_MEMBERS = 10_000
CLAIM = re.compile(r"(update|monitor|restore)-[0-9]{8}T[0-9]{4}\.json")
MEMBER = re.compile(
    r"qualification\.json|worker\.json|cache/(ledger\.json|objects/[0-9a-f]{64})"
    r"|receipts/[0-9a-f]{64}\.json"
    r"|backups/[a-z0-9-]+/(backup-receipt\.json|generation\.zip)"
    r"|captures/[0-9a-f]{64}/(core-observation\.json|inventory\.json|box-00226[0-9]{5}\.json"
    r"|recovery/00226[0-9]{5}/(?:identity|boxscoresummaryv3|playbyplayv3|gamerotation|boxscoreadvancedv3|espn)\.json"
    r"|player-check\.json|service-history\.json|raw/(?:schedule|player_game_stats)/2026-27_regular_season\.csv|supplements/[a-z0-9_/-]+\.json)"
    r"|(runs|replays)/" + CLAIM.pattern
)


def _check_member(name):
    if not MEMBER.fullmatch(name) or Path(name).as_posix() != name or ".." in Path(name).parts:
        raise ValueError("Unexpected private handoff member")
    if "/supplements/" in name:
        source = name.split("/supplements/")[1]
        if source not in CURRENT_INPUTS | PLAYER_EVIDENCE and not TRADITIONAL.fullmatch(source):
            raise ValueError("Unexpected supplemental input in private handoff")


def _cache_files(root, active):
    """Carry verified inputs and partial progress without copying unrelated cache contents."""
    if not (root / "cache/ledger.json").is_file():
        if active:
            raise ValueError("Missing source cache for current worker")
        return
    cache = SourceCache(root / "cache")
    data = cache.data
    if any(data.get(key) for key in ("direct", "direct_attempts", "imports", "runs")):
        raise ValueError("Use a dedicated daily mirror cache")
    revision = active["observation"]["source_revision"] if active else None
    from tools.daily_service import history_keys

    historical = history_keys(data)
    attempts = data["attempts"]
    selected = {}
    for key, record in data["mirror"].items():
        path = record["path"]
        name = path.removeprefix("nba_stats/json/")
        if (
            path not in SOURCES.values()
            and name not in CURRENT_INPUTS | PLAYER_EVIDENCE
            and not TRADITIONAL.fullmatch(name)
        ):
            raise ValueError("Unexpected source in daily cache")
        # Preserve pending progress after a late or interrupted acquisition.
        attempt = attempts.get(key)
        if (
            revision
            and key not in historical
            and revision != record["revision"]
            and revision not in record.get("revision_provenance", {})
            and attempt
            and attempt.get("started_at")
            and datetime.fromisoformat(attempt["started_at"])
            < datetime.fromisoformat(active["checked_at"])
        ):
            continue
        selected[key] = compact_mirror_record(record)
    attempts = {k: v for k, v in attempts.items() if k in selected or k not in data["mirror"]}
    bodies = {
        part["sha256"] for record in selected.values() for part in record.get("parts", [record])
    }
    from tools.recovery_sources import progress_objects

    cases = active["observation"].get("recovery", {}).get("games", {}) if active else {}
    bodies.update(progress_objects(cache, cases))
    if "investigations" in data:
        data["investigations"] = {
            gid: parts for gid, parts in data["investigations"].items() if parts
        }
    yield "cache/ledger.json", store.encode(dict(data, mirror=selected, attempts=attempts))
    for body in sorted(bodies):
        yield f"cache/objects/{body}", cache.objects / body


def _members(root, code, pointer, active, authority):
    yield (
        "worker.json",
        store.encode(
            dict(
                schema_version=1,
                code=code,
                pointer=pointer,
                authority=asdict(authority) if authority else None,
            )
        ),
    )
    current = pointer
    while True:
        generation = current["generation_id"]
        base = f"backups/{generation}"
        if current is pointer:
            yield f"{base}/generation.zip", root / base / "generation.zip"
        yield f"{base}/backup-receipt.json", root / base / "backup-receipt.json"
        key = current["receipt_sha256"]
        if key in store.QUALIFIED:
            yield "qualification.json", root / "qualification.json"
            break
        if key == store.SEED_RECEIPT:
            break
        name = f"receipts/{key}.json"
        yield name, root / name
        current = store.previous_pointer(root, store.read(root / name))
    if active:
        observed = active["observation"]
        folder = f"captures/{source_fingerprint(observed)}"
        names = ["inventory.json", "core-observation.json"]
        names.extend(f"box-{game}.json" for game in observed.get("exact_boxes", {}))
        names.extend(f"supplements/{name}" for name in observed.get("supplements", {}))
        if "recovery" in observed:
            for game, proof in observed["recovery"]["games"].items():
                names.extend(f"recovery/{game}/{key}.json" for key in proof["sources"])
        if "historical_rosters" in observed:
            names.append("service-history.json")
        if "player_check" in observed:
            names.extend(["player-check.json", f"raw/player_game_stats/{store.SUFFIX}.csv"])
        if "supplements" in observed or "rescheduled_games" in observed:
            names.append(f"raw/schedule/{store.SUFFIX}.csv")
        for name in names:
            yield f"{folder}/{name}", root / folder / name
    yield from _cache_files(root, active)
    for folder in ("runs", "replays"):
        for path in sorted((root / folder).glob("*.json")):
            if CLAIM.fullmatch(path.name):
                yield f"{folder}/{path.name}", path


def _check_zip(archive):
    items = archive.infolist()
    if (
        len(items) > MAX_MEMBERS
        or sum(item.file_size for item in items) > MAX_EXPANDED
        or len({item.filename for item in items}) != len(items)
        or "worker.json" not in archive.namelist()
    ):
        raise ValueError("Invalid handoff inventory")
    for item in items:
        _check_member(item.filename)
        limit = MAX_ARCHIVE if item.filename.endswith("generation.zip") else 32_000_000
        if stat.S_ISLNK(item.external_attr >> 16) or not 0 < item.file_size <= limit:
            raise ValueError("Invalid handoff entry")
    if archive.testzip() is not None:
        raise ValueError("Private handoff readback failed")


def _separate(root, path):
    store._local(root)
    store._local(path)
    if (
        root.is_relative_to(path)
        or path.is_relative_to(root)
        or path.is_relative_to(store.ROOT)
        or root.is_relative_to(store.ROOT)
    ):
        raise ValueError("Keep private handoffs outside the worker store and repository")


def checkpoint(root: Path, destination: Path):
    """Create one immutable, independently hashable backup with no runtime credentials."""
    _separate(root, destination)
    with store.exclusive(root) as code:
        pointer, receipt, authority = store.verified_state(root, code)
        with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
            staged = Path(directory) / "private.zip"
            with zipfile.ZipFile(staged, "x", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, body in _members(root, code, pointer, receipt, authority):
                    _check_member(name)
                    if isinstance(body, bytes):
                        archive.writestr(name, body)
                    else:
                        method = (
                            zipfile.ZIP_STORED if name.endswith(".zip") else zipfile.ZIP_DEFLATED
                        )
                        archive.write(body, name, compress_type=method)
            staged.chmod(0o600)
            if staged.stat().st_size > MAX_PACKAGE:
                raise ValueError("Private handoff exceeds the size limit")
            with zipfile.ZipFile(staged) as archive:
                _check_zip(archive)
            pin = store.digest(staged)
            os.link(staged, destination)
        if store.digest(destination) != pin:
            raise ValueError("Private handoff changed after saving")
        return dict(
            state="saved",
            generation=pointer["generation_id"],
            code_sha=code,
            sha256=pin,
            bytes=destination.stat().st_size,
            production_writes=0,
        )


def resume(archive: Path, expected_sha256: str, destination: Path):
    """Restore a new worker without the original checkout path, data tree or credentials."""
    return _restore(archive, expected_sha256, destination)


def _restore(archive, expected_sha256, destination, *, predecessor=None):
    """Only the offline, pinned migration may read a predecessor checkout."""
    _separate(destination, archive)
    started = monotonic()
    code = store.code_revision()
    source_code = code
    if predecessor is not None:
        from tools.daily_migration import authorized_predecessor

        source_code = authorized_predecessor(code, predecessor)
    if (
        not SHA.fullmatch(expected_sha256)
        or archive.stat().st_size > MAX_PACKAGE
        or store.digest(archive) != expected_sha256
    ):
        raise ValueError("Private handoff checksum or size mismatch")
    with zipfile.ZipFile(archive) as source:
        _check_zip(source)
        worker = json.loads(source.read("worker.json"))
        if worker.get("schema_version") != 1 or worker.get("code") != source_code:
            raise ValueError("Use the exact committed worker that wrote this checkpoint")
        pointer = worker["pointer"]
        destination.mkdir(mode=0o700)
        for item in source.infolist():
            if item.filename == "worker.json":
                continue
            path = destination / item.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            with source.open(item) as stream, path.open("xb") as out:
                shutil.copyfileobj(stream, out)
    if store.digest(archive) != expected_sha256:
        raise ValueError("Private handoff changed during restore")
    head, receipt, authority = store.verified_state(
        destination, source_code, pointer=pointer, verify_tree=False
    )
    if worker["authority"] != (asdict(authority) if authority else None):
        raise ValueError("Independent daily authority changed on recovery")
    generation = head["generation_id"]
    folder = destination / "backups" / generation
    target = destination / store.TREES / generation
    restored = restore_backup(
        folder / "generation.zip", store.read(folder / "backup-receipt.json"), target
    )
    store.check_tree(target, head["manifest_sha256"])
    checked = datetime.fromisoformat(receipt["checked_at"] if receipt else head["published_at"])
    probe = local_probe(destination, generation, checked, direct=True)
    _probe_required(probe)
    if receipt and probe != receipt["served_probe"]:
        raise ValueError("Recovered worker differs from the verified service")
    seconds = round(monotonic() - started, 3)
    if seconds > 8 * 3600 or store.code_revision() != code:
        raise ValueError("Recovery exceeded eight hours or changed code")
    # The marker and active pointer are exposed only after full verification.
    store._finish_seed(destination, code, head)
    return dict(
        state="restored",
        generation=generation,
        code_sha=code,
        elapsed_seconds=seconds,
        backup=restored,
        probe=probe,
        replay=True,
        production_writes=0,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    save = commands.add_parser("save")
    restore = commands.add_parser("resume")
    for action in (save, restore):
        action.add_argument("store", type=Path)
        action.add_argument("archive", type=Path)
    restore.add_argument("--sha256", required=True)
    args = parser.parse_args()
    root, path = args.store.absolute(), args.archive.absolute()
    result = checkpoint(root, path) if args.command == "save" else resume(path, args.sha256, root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
