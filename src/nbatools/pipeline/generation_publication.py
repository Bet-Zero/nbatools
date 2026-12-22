"""Validated, generation-atomic publication for local data and Cloudflare R2."""

from __future__ import annotations

import csv
import fcntl
import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nbatools.data.data_source import (
    ACTIVE_GENERATION_PATH,
    GENERATIONS_DIR,
    LEGACY_GENERATION,
    PLAYER_NAMES_PATH,
    DataSourceError,
    season_file_order,
    validate_data_generation_id,
)
from nbatools.data.generation_manifest import (
    REUSE_SCHEMA,
    manifest_bytes,
    parse_generation_files,
    plan_object_reuse,
)
from nbatools.data.r2_errors import (
    format_client_error,
    is_not_found,
    is_precondition_failed,
)
from nbatools.pipeline.sync_r2 import R2SyncError, create_r2_client, load_r2_config

GENERATION_MANIFEST_PATH = Path("metadata/generation_manifest.json")
GENERATION_MANIFEST_SCHEMA_VERSION = 1
POINTER_SCHEMA_VERSION = 1
SHA256_METADATA_KEY = "nbatools-sha256"
_SEASON_FILE = re.compile(r"^\d{4}-\d{2}_[a-z_]+\.csv$")


class GenerationPublicationError(Exception):
    """Base exception for safe generation publication failures."""


class GenerationValidationError(GenerationPublicationError):
    """Raised when a staged generation fails validation."""


class GenerationObjectValidationError(GenerationValidationError):
    """Identify the exact immutable object that failed rollback validation."""

    def __init__(self, generation_id: str, object_key: str, reason: str):
        self.generation_id = generation_id
        self.object_key = object_key
        self.reason = reason
        super().__init__(
            f"R2 rollback generation object failed verification: {object_key} ({reason})"
        )


class GenerationConflictError(GenerationPublicationError):
    """Raised when immutable data or active-pointer ownership changed."""


@dataclass(frozen=True)
class GenerationPublicationResult:
    """Receipt for one completed generation publication or rollback."""

    target: str
    generation_id: str
    previous_generation_id: str
    file_count: int
    total_bytes: int
    manifest_sha256: str | None
    pointer: str
    action: str = "publish"


@dataclass(frozen=True)
class _PointerState:
    generation_id: str
    previous_generation_id: str | None
    fingerprint: str | None
    etag: str | None = None
    manifest_sha256: str | None = None


@dataclass(frozen=True)
class R2RollbackTarget:
    """The exact candidate and last-good generation in a recovery decision."""

    active_generation: str
    previous_generation: str
    previous_manifest_sha256: str

    def __post_init__(self) -> None:
        _validated_generation_id(self.active_generation)
        _validated_generation_id(self.previous_generation)
        if (
            self.active_generation == self.previous_generation
            or self.previous_generation == LEGACY_GENERATION
            or not re.fullmatch(r"[0-9a-f]{64}", self.previous_manifest_sha256)
        ):
            raise GenerationPublicationError("Invalid exact R2 recovery target")


def publish_local_generation(
    generation_id: str,
    *,
    source_dir: Path = Path("data"),
    data_root: Path | None = None,
) -> GenerationPublicationResult:
    """Validate and atomically activate one immutable local data generation."""
    generation = _validated_generation_id(generation_id)
    source = source_dir.expanduser().resolve()
    root = (data_root or source_dir).expanduser().resolve()
    if not source.is_dir():
        raise GenerationPublicationError(f"Data source directory not found: {source}")

    pointer_path = root / ACTIVE_GENERATION_PATH
    starting_pointer = _read_local_pointer(pointer_path)
    generations_dir = root / GENERATIONS_DIR
    generations_dir.mkdir(parents=True, exist_ok=True)
    staged = generations_dir / f".staging-{generation}-{uuid.uuid4().hex}"
    final = generations_dir / generation

    try:
        _build_staged_generation(source, staged, generation)
        manifest = validate_staged_generation(staged, generation)
        if final.exists():
            _require_same_generation(final, staged, generation)
            shutil.rmtree(staged)
        else:
            try:
                staged.rename(final)
            except OSError as exc:
                if not final.exists():
                    raise GenerationPublicationError(
                        f"Could not publish local generation directory: {exc}"
                    ) from exc
                _require_same_generation(final, staged, generation)
                shutil.rmtree(staged)
            _fsync_directory(generations_dir)

        manifest_path = final / GENERATION_MANIFEST_PATH
        manifest_sha256 = _file_sha256(manifest_path)
        if starting_pointer.generation_id != generation:
            payload = _pointer_payload(
                generation,
                starting_pointer.generation_id,
                manifest_sha256,
            )
            _write_local_pointer_atomic(
                pointer_path,
                payload,
                expected_fingerprint=starting_pointer.fingerprint,
            )

        return GenerationPublicationResult(
            target="local",
            generation_id=generation,
            previous_generation_id=(
                starting_pointer.previous_generation_id
                if starting_pointer.generation_id == generation
                and starting_pointer.previous_generation_id is not None
                else starting_pointer.generation_id
            ),
            file_count=len(manifest["files"]),
            total_bytes=sum(item["size_bytes"] for item in manifest["files"]),
            manifest_sha256=manifest_sha256,
            pointer=str(pointer_path),
        )
    except Exception:
        if staged.exists():
            shutil.rmtree(staged)
        raise


def rollback_local_generation(
    *,
    data_root: Path = Path("data"),
) -> GenerationPublicationResult:
    """Atomically switch the local pointer to its retained previous generation."""
    root = data_root.expanduser().resolve()
    pointer_path = root / ACTIVE_GENERATION_PATH
    current = _read_local_pointer(pointer_path)
    target = current.previous_generation_id
    if target is None:
        raise GenerationPublicationError(
            "Active generation pointer has no retained previous generation"
        )
    if target == current.generation_id:
        raise GenerationPublicationError("Active and previous generation identifiers are identical")

    manifest, manifest_sha256 = _validate_local_rollback_target(root, target)
    payload = _pointer_payload(target, current.generation_id, manifest_sha256)
    _write_local_pointer_atomic(
        pointer_path,
        payload,
        expected_fingerprint=current.fingerprint,
    )
    return GenerationPublicationResult(
        target="local",
        generation_id=target,
        previous_generation_id=current.generation_id,
        file_count=len(manifest["files"]) if manifest else 0,
        total_bytes=sum(item["size_bytes"] for item in manifest["files"]) if manifest else 0,
        manifest_sha256=manifest_sha256,
        pointer=str(pointer_path),
        action="rollback",
    )


def publish_r2_generation(
    generation_id: str,
    *,
    source_dir: Path = Path("data"),
    client: Any | None = None,
    bucket_name: str | None = None,
    env: Mapping[str, str] | None = None,
    env_file: Path | None = Path(".env"),
    expected_base: str | None = None,
) -> GenerationPublicationResult:
    """Validate, upload, verify, and atomically activate an immutable R2 generation.

    ``expected_base`` is the generation the source data was built from. When
    given, publication refuses to run if the active generation has moved on
    (a rollback or another publish happened meanwhile), so a stale build never
    replaces newer data; the pointer switch is conditional on the same read.
    """
    # Only explicitly supplied clients (offline drills and tests) may exercise writes.
    if client is None:
        raise GenerationPublicationError("Remote publication is disabled")
    generation = _validated_generation_id(generation_id)
    source = source_dir.expanduser().resolve()
    if not source.is_dir():
        raise GenerationPublicationError(f"Data source directory not found: {source}")
    s3_client, bucket = _resolve_r2_target(
        client=client,
        bucket_name=bucket_name,
        env=env,
        env_file=env_file,
    )
    starting_pointer = _read_r2_pointer(s3_client, bucket)
    if expected_base is not None and starting_pointer.generation_id != expected_base:
        raise GenerationConflictError(
            f"Active generation is {starting_pointer.generation_id}, not {expected_base} "
            "that this data was built from; refusing to publish over it"
        )

    with tempfile.TemporaryDirectory(prefix=f"nbatools-generation-{generation}-") as temp_dir:
        staged = Path(temp_dir) / generation
        _build_staged_generation(source, staged, generation)
        manifest = validate_staged_generation(staged, generation)
        _publish_r2_files(s3_client, bucket, staged, generation)
        manifest_sha256 = _file_sha256(staged / GENERATION_MANIFEST_PATH)

    if starting_pointer.generation_id != generation:
        payload = _pointer_payload(
            generation,
            starting_pointer.generation_id,
            manifest_sha256,
        )
        _write_r2_pointer_atomic(
            s3_client,
            bucket,
            payload,
            expected_etag=starting_pointer.etag,
        )

    return GenerationPublicationResult(
        target="r2",
        generation_id=generation,
        previous_generation_id=(
            starting_pointer.previous_generation_id
            if starting_pointer.generation_id == generation
            and starting_pointer.previous_generation_id is not None
            else starting_pointer.generation_id
        ),
        file_count=len(manifest["files"]),
        total_bytes=sum(item["size_bytes"] for item in manifest["files"]),
        manifest_sha256=manifest_sha256,
        pointer=ACTIVE_GENERATION_PATH.as_posix(),
    )


def rollback_r2_generation(
    *,
    client: Any | None = None,
    bucket_name: str | None = None,
    env: Mapping[str, str] | None = None,
    env_file: Path | None = Path(".env"),
    expected: R2RollbackTarget | None = None,
) -> GenerationPublicationResult:
    """Conditionally switch the R2 pointer to its retained previous generation."""
    if client is None and expected is None:
        raise GenerationPublicationError("R2 rollback requires an approved exact recovery target")
    if client is None:
        raise GenerationPublicationError("Remote rollback is disabled. Use --dry-run.")
    s3_client, bucket = _resolve_r2_target(
        client=client,
        bucket_name=bucket_name,
        env=env,
        env_file=env_file,
        disable_retries=expected is not None,
    )
    current = _read_r2_pointer(s3_client, bucket)
    result = _inspect_r2_rollback(s3_client, bucket, current, expected)
    payload = _pointer_payload(result.generation_id, current.generation_id, result.manifest_sha256)
    _write_r2_pointer_atomic(s3_client, bucket, payload, expected_etag=current.etag)
    return result


def preflight_r2_rollback(
    expected: R2RollbackTarget, *, client: Any, bucket_name: str
) -> GenerationPublicationResult:
    """Validate the pinned recovery tuple and inventory using a read-only client."""
    current = _read_r2_pointer(client, bucket_name)
    result = _inspect_r2_rollback(
        client, bucket_name, current, expected, action="rollback_preflight"
    )
    if _read_r2_pointer(client, bucket_name) != current:
        raise GenerationConflictError("R2 active pointer changed during recovery preflight")
    return result


def _inspect_r2_rollback(
    client: Any,
    bucket: str,
    current: _PointerState,
    expected: R2RollbackTarget | None,
    *,
    action: str = "rollback",
) -> GenerationPublicationResult:
    target = current.previous_generation_id
    if expected is not None and (
        current.generation_id != expected.active_generation
        or target != expected.previous_generation
    ):
        raise GenerationConflictError(
            "R2 active or previous generation differs from recovery target"
        )
    if target is None:
        raise GenerationPublicationError(
            "Active generation pointer has no retained previous generation"
        )
    if target == current.generation_id:
        raise GenerationPublicationError("Active and previous generation identifiers are identical")

    if expected is None:
        manifest, manifest_sha256 = _validate_r2_rollback_target(client, bucket, target)
        if manifest is not None and manifest["schema_version"] == REUSE_SCHEMA:
            verify_r2_generation_bodies(client, bucket, target, manifest)
    else:
        manifest_sha256 = expected.previous_manifest_sha256
        manifest = verify_r2_candidate(client, bucket, target, manifest_sha256)
    return GenerationPublicationResult(
        target="r2",
        generation_id=target,
        previous_generation_id=current.generation_id,
        file_count=len(manifest["files"]) if manifest else 0,
        total_bytes=sum(item["size_bytes"] for item in manifest["files"]) if manifest else 0,
        manifest_sha256=manifest_sha256,
        pointer=ACTIVE_GENERATION_PATH.as_posix(),
        action=action,
    )


def validate_staged_generation(stage: Path, generation_id: str) -> dict[str, Any]:
    """Validate snapshot integrity plus every versioned dataset receipt."""
    generation = _validated_generation_id(generation_id)
    manifest_path = stage / GENERATION_MANIFEST_PATH
    try:
        document = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise GenerationValidationError(f"Generation manifest is unreadable: {exc}") from exc
    try:
        expected_by_path = parse_generation_files(document, generation)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise GenerationValidationError(f"Generation manifest is invalid: {exc}") from exc

    actual_files = {
        path.relative_to(stage).as_posix(): path
        for path in _iter_snapshot_files(stage, exclude_manifest=True)
    }
    if set(actual_files) != set(expected_by_path):
        missing = sorted(set(expected_by_path) - set(actual_files))
        unexpected = sorted(set(actual_files) - set(expected_by_path))
        raise GenerationValidationError(
            f"Generation file inventory mismatch; missing={missing}, unexpected={unexpected}"
        )
    for key, path in actual_files.items():
        item = expected_by_path[key]
        if item.size_bytes != path.stat().st_size:
            raise GenerationValidationError(f"Generation file size mismatch: {key}")
        if item.sha256 != _file_sha256(path):
            raise GenerationValidationError(f"Generation file checksum mismatch: {key}")

    from nbatools.data.participation_source_packs import (
        expanded_source_tree,
        read_disk,
        read_source_index,
    )

    _validate_dataset_receipts(stage)
    try:
        from nbatools.data.qualified_slices import validate_staged_slices

        validate_staged_slices(stage)
        index = read_source_index(expected_by_path, lambda name: read_disk(stage, name))
        with expanded_source_tree(stage, expected_by_path, index) as view:
            if (view / "raw/player_game_availability").exists():
                from nbatools.pipeline.pull_player_game_availability import (
                    validate_publication,
                )

                validate_publication(view)
            for proof in sorted((view / "raw/team_game_appearances").glob("*.json")):
                _validate_staged_appearance_proof(view, json.loads(proof.read_bytes()))
    except (ValueError, KeyError, OSError, TypeError, AttributeError) as exc:
        raise GenerationValidationError(
            f"Availability, appearance or qualified slice validation failed: {exc}"
        ) from exc
    return document


def _validate_staged_appearance_proof(stage: Path, proof: dict) -> None:
    """Replay the exact frozen dependency context used by the runtime reader.

    A complete snapshot also contains optional previous-season identity files.
    Those were not used to qualify this proof and must not enter its replay.
    No dependency or source hash is dropped, substituted or re-qualified.
    """
    from nbatools.pipeline.team_appearance_coverage import (
        validate_complete_appearance_proof,
    )

    files = dict(proof["dependencies"])
    for side in proof["sides"]:
        for relative, digest in side["source_files"].items():
            if relative in files and files[relative] != digest:
                raise ValueError("Conflicting appearance source dependencies")
            files[relative] = digest
    with tempfile.TemporaryDirectory(prefix="nbatools-appearance-proof-") as temp:
        root = Path(temp)
        for relative, digest in files.items():
            path = _safe_relative_path(relative)
            if not relative.startswith("raw/") or _file_sha256(stage / path) != digest:
                raise ValueError("Stale or altered complete appearance dependency")
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(stage / path, target)
        suffix = proof["season"] + "_" + proof["season_type"].lower().replace(" ", "_")
        for ending in (".csv", ".imports.json"):
            path = _safe_relative_path(f"raw/player_game_availability/{suffix}{ending}")
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(stage / path, target)
        validate_complete_appearance_proof(root, proof)


def _build_staged_generation(source: Path, staged: Path, generation: str) -> None:
    if staged.exists():
        raise GenerationConflictError(f"Staging path already exists: {staged}")
    staged.mkdir(parents=True)
    files = _iter_source_files(source)
    if not files:
        raise GenerationValidationError("Data source contains no publishable files")
    for source_path in files:
        relative = source_path.relative_to(source)
        destination = staged / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, destination)
    _write_player_names(staged)
    _write_generation_manifest(staged, generation)


def _write_player_names(stage: Path) -> Path | None:
    """Derive each player's id, name spellings and seasons from the staged game stats.

    One row per distinct (player_id, player_name, season) across season types.
    ``first_seen`` numbers the rows in game order (``season_file_order``, then
    row order within a file), so a reader can build the name and id indexes and
    take the last spelling seen as current without scanning every game row.
    """
    stats_dir = stage / "raw" / "player_game_stats"
    paths = sorted(stats_dir.glob("*.csv"), key=season_file_order) if stats_dir.is_dir() else []
    if not paths:
        return None
    rows: dict[tuple[str, str, str], None] = {}
    for path in paths:
        relative = path.relative_to(stage)
        season = path.name[:7]
        if not _SEASON_FILE.match(path.name):
            raise GenerationValidationError(f"Unexpected player game stats file: {relative}")
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            missing = {"player_id", "player_name"} - set(reader.fieldnames or ())
            if missing:
                raise GenerationValidationError(
                    f"Player game stats lack {', '.join(sorted(missing))}: {relative}"
                )
            for row in reader:
                if row.get("player_name") and row.get("player_id"):
                    rows.setdefault((row["player_id"], row["player_name"], season), None)
    destination = stage / PLAYER_NAMES_PATH
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["player_id", "player_name", "season", "first_seen"])
        writer.writerows(
            (player_id, name, season, index) for index, (player_id, name, season) in enumerate(rows)
        )
    return destination


def _iter_source_files(source: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if relative.parts and relative.parts[0] in {GENERATIONS_DIR, "reference"}:
            continue
        if relative in {ACTIVE_GENERATION_PATH, GENERATION_MANIFEST_PATH, PLAYER_NAMES_PATH}:
            continue
        if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
            continue
        if path.is_symlink():
            raise GenerationValidationError(f"Data source may not contain symlinks: {relative}")
        if path.is_file():
            files.append(path)
    return files


def _iter_snapshot_files(stage: Path, *, exclude_manifest: bool = False) -> list[Path]:
    files: list[Path] = []
    for path in sorted(stage.rglob("*")):
        if path.is_symlink():
            raise GenerationValidationError(
                f"Staged generation may not contain symlinks: {path.relative_to(stage)}"
            )
        if not path.is_file():
            continue
        if exclude_manifest and path.relative_to(stage) == GENERATION_MANIFEST_PATH:
            continue
        files.append(path)
    return files


def _write_generation_manifest(stage: Path, generation: str) -> Path:
    records = [
        {
            "path": path.relative_to(stage).as_posix(),
            "size_bytes": path.stat().st_size,
            "sha256": _file_sha256(path),
        }
        for path in _iter_snapshot_files(stage)
    ]
    document = {
        "schema_version": GENERATION_MANIFEST_SCHEMA_VERSION,
        "generation_id": generation,
        "files": records,
    }
    path = stage / GENERATION_MANIFEST_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(manifest_bytes(document))
    return path


def _validate_dataset_receipts(stage: Path) -> None:
    receipt_dir = stage / "metadata" / "dataset_manifests"
    receipt_paths = sorted(receipt_dir.glob("*.json")) if receipt_dir.is_dir() else []
    if not receipt_paths:
        raise GenerationValidationError("No versioned dataset validation receipts were staged")

    for receipt_path in receipt_paths:
        relative_receipt = receipt_path.relative_to(stage)
        try:
            document = json.loads(receipt_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise GenerationValidationError(
                f"Dataset validation receipt is unreadable ({relative_receipt}): {exc}"
            ) from exc
        if not isinstance(document, dict):
            raise GenerationValidationError(
                f"Dataset validation receipt must be an object: {relative_receipt}"
            )
        receipt_generation = document.get("generation_id")
        if not isinstance(receipt_generation, str) or not receipt_generation:
            raise GenerationValidationError(
                f"Dataset validation receipt lacks generation_id: {relative_receipt}"
            )
        if document.get("validation_state") != "passed" or document.get("validation_errors"):
            raise GenerationValidationError(
                f"Dataset validation receipt is not passed: {relative_receipt}"
            )
        datasets = document.get("datasets")
        if not isinstance(datasets, list) or not datasets:
            raise GenerationValidationError(
                f"Dataset validation receipt has no dataset records: {relative_receipt}"
            )
        for record in datasets:
            _validate_dataset_record(stage, relative_receipt, receipt_generation, record)


def _validate_dataset_record(
    stage: Path,
    receipt_path: Path,
    receipt_generation: str,
    record: Any,
) -> None:
    if not isinstance(record, dict):
        raise GenerationValidationError(f"Invalid dataset record in {receipt_path}")
    name = str(record.get("name") or "<unnamed>")
    if record.get("generation_id") != receipt_generation:
        raise GenerationValidationError(f"{receipt_path}: {name} generation mismatch")
    validation = record.get("validation")
    if not isinstance(validation, dict):
        raise GenerationValidationError(f"{receipt_path}: {name} validation is missing")
    state = validation.get("state")
    if state == "unavailable" and not record.get("required"):
        return
    if state != "passed" or validation.get("errors"):
        raise GenerationValidationError(f"{receipt_path}: {name} validation is not passed")
    record_path = record.get("path")
    expected_hash = record.get("file_sha256")
    if not isinstance(record_path, str) or not isinstance(expected_hash, str):
        raise GenerationValidationError(f"{receipt_path}: {name} lacks path/checksum")
    relative = _logical_data_path(record_path)
    data_path = stage / relative
    if not data_path.is_file():
        raise GenerationValidationError(f"{receipt_path}: {name} manifested file is missing")
    if _file_sha256(data_path) != expected_hash:
        raise GenerationValidationError(f"{receipt_path}: {name} checksum mismatch")


def _require_same_generation(existing: Path, staged: Path, generation: str) -> None:
    existing_manifest = validate_staged_generation(existing, generation)
    staged_manifest = validate_staged_generation(staged, generation)
    if existing_manifest.get("files") != staged_manifest.get("files"):
        raise GenerationConflictError(
            f"Immutable local generation already exists with different content: {generation}"
        )


def _validate_local_rollback_target(
    root: Path, target: str
) -> tuple[dict[str, Any] | None, str | None]:
    if target == LEGACY_GENERATION:
        _validate_dataset_receipts(root)
        return None, None
    generation = _validated_generation_id(target)
    generation_dir = root / GENERATIONS_DIR / generation
    if not generation_dir.is_dir():
        raise GenerationValidationError(f"Rollback generation is missing: {generation}")
    manifest = validate_staged_generation(generation_dir, generation)
    return manifest, _file_sha256(generation_dir / GENERATION_MANIFEST_PATH)


def _read_local_pointer(path: Path) -> _PointerState:
    if not path.exists():
        return _PointerState(LEGACY_GENERATION, None, None)
    try:
        payload = path.read_bytes()
    except OSError as exc:
        raise GenerationPublicationError(
            f"Could not read active generation pointer: {exc}"
        ) from exc
    return _parse_pointer(payload, fingerprint=hashlib.sha256(payload).hexdigest())


def _write_local_pointer_atomic(
    path: Path,
    payload: bytes,
    *,
    expected_fingerprint: str | None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _local_pointer_lock(path):
        current = _read_local_pointer(path)
        if current.fingerprint != expected_fingerprint:
            raise GenerationConflictError(
                "Local active generation pointer changed during publication"
            )
        temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            with temp.open("xb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
            _fsync_directory(path.parent)
        finally:
            if temp.exists():
                temp.unlink()


@contextmanager
def _local_pointer_lock(path: Path) -> Iterator[None]:
    lock_path = path.with_name(f".{path.name}.lock")
    with lock_path.open("a+b") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def upload_r2_candidate(
    generation_id: str,
    *,
    source_dir: Path,
    expected_base: str,
    expected_base_manifest_sha256: str,
    expected_manifest_sha256: str,
    reuse_unchanged: bool = False,
    client: Any | None = None,
    bucket_name: str | None = None,
    env_file: Path | None = None,
) -> GenerationPublicationResult:
    """Upload an exact immutable candidate. This operation never writes a pointer."""
    generation = _validated_generation_id(generation_id)
    client, bucket = _resolve_r2_target(
        client=client,
        bucket_name=bucket_name,
        env=None,
        env_file=env_file,
        disable_retries=True,
    )
    start = _candidate_base(
        client, bucket, generation, expected_base, expected_base_manifest_sha256
    )
    with tempfile.TemporaryDirectory(prefix="nbatools-candidate-") as temp:
        staged = Path(temp) / generation
        _build_staged_generation(source_dir.resolve(), staged, generation)
        manifest = validate_staged_generation(staged, generation)
        reused_paths: set[str] = set()
        if reuse_unchanged:
            base_raw = _candidate_base_manifest(
                client, bucket, expected_base, expected_base_manifest_sha256
            )
            raw, _ = plan_object_reuse(manifest, json.loads(base_raw))
            (staged / GENERATION_MANIFEST_PATH).write_bytes(raw)
            manifest = json.loads(raw)
            reused_paths = {
                path
                for path, item in parse_generation_files(manifest, generation).items()
                if item.storage_generation is not None
            }
        if _file_sha256(staged / GENERATION_MANIFEST_PATH) != expected_manifest_sha256:
            raise GenerationValidationError("Candidate differs from approved manifest")
        if reused_paths:
            for relative, item in parse_generation_files(manifest, generation).items():
                if relative in reused_paths:
                    _verify_object_body(client, bucket, item.object_key(generation, relative), item)
        if _read_r2_pointer(client, bucket) != start:
            raise GenerationConflictError("Active base changed before candidate upload")
        _publish_r2_files(client, bucket, staged, generation, reused_paths=reused_paths)
    verify_r2_candidate(client, bucket, generation, expected_manifest_sha256)
    if _read_r2_pointer(client, bucket) != start:
        raise GenerationConflictError("Active base changed during candidate upload")
    return GenerationPublicationResult(
        target="r2",
        generation_id=generation,
        previous_generation_id=expected_base,
        file_count=len(manifest["files"]),
        total_bytes=sum(item["size_bytes"] for item in manifest["files"]),
        manifest_sha256=expected_manifest_sha256,
        pointer=ACTIVE_GENERATION_PATH.as_posix(),
        action="candidate_upload",
    )


def verify_r2_candidate(client, bucket, generation, expected_manifest_sha256):
    """Verify retained candidate bodies, including corruption masked by metadata."""
    manifest, actual = _validate_r2_rollback_target(client, bucket, generation)
    if actual != expected_manifest_sha256:
        raise GenerationValidationError("Candidate manifest differs from approved checksum")
    verify_r2_generation_bodies(client, bucket, generation, manifest)
    return manifest


def verify_r2_generation_bodies(client, bucket, generation, manifest):
    for relative, item in parse_generation_files(manifest, generation).items():
        _verify_object_body(client, bucket, item.object_key(generation, relative), item)


def _verify_object_body(client, bucket, key, item):
    response = client.get_object(Bucket=bucket, Key=key)
    body = response["Body"]
    digest = hashlib.sha256()
    remaining = item.size_bytes
    try:
        if (
            response.get("ContentLength") != item.size_bytes
            or (response.get("Metadata") or {}).get(SHA256_METADATA_KEY) != item.sha256
        ):
            raise GenerationValidationError(f"Candidate object checksum differs: {key}")
        while remaining:
            chunk = body.read(min(remaining, 1024 * 1024))
            if not chunk:
                break
            remaining -= len(chunk)
            digest.update(chunk)
        matches = remaining == 0 and not body.read(1) and digest.hexdigest() == item.sha256
    finally:
        body.close()
    if not matches:
        raise GenerationValidationError(f"Candidate object checksum differs: {key}")


def _candidate_base_manifest(client, bucket, generation, expected_hash):
    raw = client.get_object(
        Bucket=bucket, Key=f"{GENERATIONS_DIR}/{generation}/{GENERATION_MANIFEST_PATH}"
    )["Body"].read()
    if hashlib.sha256(raw).hexdigest() != expected_hash:
        raise GenerationConflictError("Active base manifest differs from approved input")
    return raw


def _candidate_base(client, bucket, generation, expected_base, expected_hash):
    start = _read_r2_pointer(client, bucket)
    if start.generation_id != expected_base or generation == expected_base:
        raise GenerationConflictError("Candidate requires its distinct approved active base")
    raw = client.get_object(
        Bucket=bucket, Key=f"{GENERATIONS_DIR}/{expected_base}/{GENERATION_MANIFEST_PATH}"
    )["Body"].read()
    pointer = json.loads(
        client.get_object(Bucket=bucket, Key=ACTIVE_GENERATION_PATH.as_posix())["Body"].read()
    )
    if (
        hashlib.sha256(raw).hexdigest() != expected_hash
        or pointer.get("manifest_sha256") != expected_hash
        or pointer.get("generation_id") != expected_base
    ):
        raise GenerationValidationError("Candidate base manifest is not authenticated")
    return start


def activate_r2_candidate(
    generation_id: str,
    *,
    expected_base: str,
    expected_base_manifest_sha256: str,
    expected_manifest_sha256: str,
    client: Any | None = None,
    bucket_name: str | None = None,
    env_file: Path | None = None,
) -> GenerationPublicationResult:
    """Activate already uploaded bytes with one CAS; never upload snapshot objects.

    The protected caller must separately authorize activation and qualify preview.
    This low-level operation is deliberately not exposed by the general CLI.
    """
    generation = _validated_generation_id(generation_id)
    client, bucket = _resolve_r2_target(
        client=client,
        bucket_name=bucket_name,
        env=None,
        env_file=env_file,
        disable_retries=True,
    )
    start = _candidate_base(
        client, bucket, generation, expected_base, expected_base_manifest_sha256
    )
    manifest = verify_r2_candidate(client, bucket, generation, expected_manifest_sha256)
    if _read_r2_pointer(client, bucket) != start:
        raise GenerationConflictError("Active base changed before candidate activation")
    _write_r2_pointer_atomic(
        client,
        bucket,
        _pointer_payload(generation, expected_base, expected_manifest_sha256),
        expected_etag=start.etag,
    )
    return GenerationPublicationResult(
        target="r2",
        generation_id=generation,
        previous_generation_id=expected_base,
        file_count=len(manifest["files"]),
        total_bytes=sum(item["size_bytes"] for item in manifest["files"]),
        manifest_sha256=expected_manifest_sha256,
        pointer=ACTIVE_GENERATION_PATH.as_posix(),
        action="candidate_activation",
    )


def _publish_r2_files(
    client: Any, bucket: str, staged: Path, generation: str, *, reused_paths: set[str] | None = None
) -> None:
    for path in _iter_snapshot_files(staged):
        relative = path.relative_to(staged).as_posix()
        if reused_paths and relative in reused_paths:
            continue
        key = f"{GENERATIONS_DIR}/{generation}/{relative}"
        sha256 = _file_sha256(path)
        size = path.stat().st_size
        existing = _head_r2_object(client, bucket, key)
        if existing is not None:
            metadata = existing.get("Metadata") or {}
            if (
                metadata.get(SHA256_METADATA_KEY) == sha256
                and existing.get("ContentLength") == size
            ):
                continue
            raise GenerationConflictError(
                f"Immutable R2 generation object already exists with different content: {key}"
            )
        try:
            with path.open("rb") as handle:
                client.put_object(
                    Bucket=bucket,
                    Key=key,
                    Body=handle,
                    ContentLength=size,
                    Metadata={SHA256_METADATA_KEY: sha256},
                    IfNoneMatch="*",
                )
        except Exception as exc:
            if is_precondition_failed(exc):
                raced = _head_r2_object(client, bucket, key)
                metadata = (raced or {}).get("Metadata") or {}
                if (
                    raced is not None
                    and raced.get("ContentLength") == size
                    and metadata.get(SHA256_METADATA_KEY) == sha256
                ):
                    continue
                raise GenerationConflictError(
                    f"Immutable R2 generation object won a conflicting write: {key}"
                ) from exc
            raise GenerationPublicationError(
                f"Could not upload immutable generation object {key}: {format_client_error(exc)}"
            ) from exc
        verified = _head_r2_object(client, bucket, key)
        metadata = (verified or {}).get("Metadata") or {}
        if (
            verified is None
            or verified.get("ContentLength") != size
            or metadata.get(SHA256_METADATA_KEY) != sha256
        ):
            raise GenerationValidationError(
                f"Uploaded R2 generation object failed verification: {key}"
            )


def _read_r2_pointer(client: Any, bucket: str) -> _PointerState:
    key = ACTIVE_GENERATION_PATH.as_posix()
    try:
        response = client.get_object(Bucket=bucket, Key=key)
    except Exception as exc:
        if is_not_found(exc):
            return _PointerState(LEGACY_GENERATION, None, None, None)
        raise GenerationPublicationError(
            f"Could not read active R2 generation pointer: {format_client_error(exc)}"
        ) from exc
    etag = str(response.get("ETag") or "").strip()
    if not etag:
        raise GenerationValidationError("Active R2 generation pointer has no ETag")
    try:
        payload = response["Body"].read()
    except Exception as exc:
        raise GenerationPublicationError(f"Could not read active R2 pointer body: {exc}") from exc
    state = _parse_pointer(payload, fingerprint=hashlib.sha256(payload).hexdigest())
    return _PointerState(
        state.generation_id,
        state.previous_generation_id,
        state.fingerprint,
        etag,
        state.manifest_sha256,
    )


def _write_r2_pointer_atomic(
    client: Any,
    bucket: str,
    payload: bytes,
    *,
    expected_etag: str | None,
) -> None:
    kwargs: dict[str, Any] = {
        "Bucket": bucket,
        "Key": ACTIVE_GENERATION_PATH.as_posix(),
        "Body": payload,
        "ContentLength": len(payload),
        "ContentType": "application/json",
    }
    if expected_etag is None:
        kwargs["IfNoneMatch"] = "*"
    else:
        kwargs["IfMatch"] = expected_etag
    try:
        client.put_object(**kwargs)
    except Exception as exc:
        if is_precondition_failed(exc):
            raise GenerationConflictError(
                "R2 active generation pointer changed during publication"
            ) from exc
        raise GenerationPublicationError(
            f"Could not switch active R2 generation pointer: {format_client_error(exc)}"
        ) from exc


def _validate_r2_rollback_target(
    client: Any, bucket: str, target: str
) -> tuple[dict[str, Any] | None, str | None]:
    if target == LEGACY_GENERATION:
        raise GenerationValidationError(
            "Legacy R2 data has no immutable generation manifest; bootstrap the current "
            "last-good snapshot before publishing a new candidate"
        )
    generation = _validated_generation_id(target)
    key = f"{GENERATIONS_DIR}/{generation}/{GENERATION_MANIFEST_PATH.as_posix()}"
    try:
        response = client.get_object(Bucket=bucket, Key=key)
        payload = response["Body"].read()
        document = json.loads(payload)
    except Exception as exc:
        raise GenerationValidationError(
            f"Could not validate R2 rollback generation {generation}: {format_client_error(exc)}"
        ) from exc
    if not isinstance(document, dict) or document.get("generation_id") != generation:
        raise GenerationValidationError(f"R2 rollback generation manifest is invalid: {generation}")
    metadata = response.get("Metadata") or {}
    manifest_sha256 = metadata.get(SHA256_METADATA_KEY)
    actual_sha256 = hashlib.sha256(payload).hexdigest()
    if manifest_sha256 != actual_sha256:
        raise GenerationValidationError(
            f"R2 rollback generation manifest checksum failed: {generation}"
        )
    _validate_r2_manifest_inventory(client, bucket, generation, document)
    return document, actual_sha256


def _validate_r2_manifest_inventory(
    client: Any,
    bucket: str,
    generation: str,
    document: dict[str, Any],
) -> None:
    try:
        files = parse_generation_files(document, generation)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise GenerationValidationError(
            f"R2 rollback generation manifest is invalid: {exc}"
        ) from exc
    for relative, item in files.items():
        key = item.object_key(generation, relative)
        response = _head_r2_object(client, bucket, key)
        metadata = (response or {}).get("Metadata") or {}
        if response is None:
            raise GenerationObjectValidationError(generation, key, "missing")
        if (
            response.get("ContentLength") != item.size_bytes
            or metadata.get(SHA256_METADATA_KEY) != item.sha256
        ):
            raise GenerationObjectValidationError(generation, key, "metadata_mismatch")


def _head_r2_object(client: Any, bucket: str, key: str) -> dict[str, Any] | None:
    try:
        return client.head_object(Bucket=bucket, Key=key)
    except Exception as exc:
        if is_not_found(exc):
            return None
        raise GenerationPublicationError(
            f"Could not inspect R2 generation object {key}: {format_client_error(exc)}"
        ) from exc


def _resolve_r2_target(
    *,
    client: Any | None,
    bucket_name: str | None,
    env: Mapping[str, str] | None,
    env_file: Path | None,
    disable_retries: bool = False,
) -> tuple[Any, str]:
    if client is not None and bucket_name:
        return client, bucket_name
    if client is not None or bucket_name:
        raise GenerationPublicationError("client and bucket_name must be provided together")
    try:
        config = load_r2_config(env=env, env_file=env_file)
        client = (
            create_r2_client(config, disable_retries=True)
            if disable_retries
            else create_r2_client(config)
        )
        return client, config.bucket_name
    except R2SyncError as exc:
        raise GenerationPublicationError(str(exc)) from exc


def _pointer_payload(
    generation: str,
    previous_generation: str,
    manifest_sha256: str | None,
) -> bytes:
    document = {
        "schema_version": POINTER_SCHEMA_VERSION,
        "generation_id": generation,
        "previous_generation_id": previous_generation,
        "manifest_sha256": manifest_sha256,
        "published_at": _utc_now(),
    }
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode()


def _parse_pointer(payload: bytes, *, fingerprint: str) -> _PointerState:
    try:
        document = json.loads(payload)
    except Exception as exc:
        raise GenerationValidationError(
            f"Active generation pointer is invalid JSON: {exc}"
        ) from exc
    if not isinstance(document, dict):
        raise GenerationValidationError("Active generation pointer must be an object")
    generation_raw = document.get("generation_id")
    if not isinstance(generation_raw, str) or not generation_raw:
        raise GenerationValidationError("Active generation pointer is missing generation_id")
    generation = _validated_generation_id(generation_raw)
    previous_raw = document.get("previous_generation_id")
    previous = None
    if previous_raw is not None:
        if not isinstance(previous_raw, str) or not previous_raw:
            raise GenerationValidationError(
                "Active generation pointer previous_generation_id is invalid"
            )
        previous = _validated_generation_id(previous_raw)
    digest = document.get("manifest_sha256")
    if digest is not None and (
        not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
    ):
        raise GenerationValidationError(
            "Active generation pointer has an invalid manifest checksum"
        )
    return _PointerState(generation, previous, fingerprint, manifest_sha256=digest)


def _logical_data_path(value: str) -> Path:
    path = Path(value)
    parts = path.parts
    if "data" in parts:
        path = Path(*parts[parts.index("data") + 1 :])
    return _safe_relative_path(path.as_posix())


def _safe_relative_path(value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
        raise GenerationValidationError(f"Unsafe generation-relative path: {value!r}")
    return path


def _validated_generation_id(value: str) -> str:
    try:
        return validate_data_generation_id(value)
    except DataSourceError as exc:
        raise GenerationValidationError(str(exc)) from exc


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _fsync_directory(path: Path) -> None:
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        try:
            os.fsync(descriptor)
        except OSError:
            pass
    finally:
        os.close(descriptor)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
