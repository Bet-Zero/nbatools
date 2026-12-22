"""Read logical inputs against the selected immutable generation inventory."""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

import pandas as pd

from nbatools.data.data_source import (
    LEGACY_GENERATION,
    current_data_generation,
    data_path,
    verified_generation_files,
)
from nbatools.data.generation_manifest import MANIFEST_PATH, parse_generation_files
from nbatools.data.qualified_slices import served_paths


@lru_cache(maxsize=4)
def _local_manifest(path: Path, generation: str, modified_ns: int):
    return parse_generation_files(json.loads(path.read_text()), generation)


def inventory():
    """Return the selected local inventory or the authenticated R2 manifest."""
    generation = current_data_generation()
    if generation == LEGACY_GENERATION:
        raise ValueError("Statistics require an immutable generation")
    inventory = verified_generation_files()
    if inventory is None:
        manifest = data_path(MANIFEST_PATH)
        inventory = _local_manifest(manifest, generation, manifest.stat().st_mtime_ns)
    return inventory


def verify(path: str, *, expected_sha256: str | None = None) -> Path:
    """Require a pinned version and match bytes before parsing even on local restores."""
    record = inventory().get(served_paths().get(path, path))
    if record is None:
        raise ValueError("Input absent from the generation inventory")
    if expected_sha256 is not None and record.sha256 != expected_sha256:
        raise ValueError("A required generation dependency changed")
    source = data_path(path)
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != record.sha256:
            raise ValueError("Generation checksum mismatch")
    return source


def read_csv(path: str, **kwargs) -> pd.DataFrame:
    return pd.read_csv(verify(path), **kwargs)
