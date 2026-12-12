"""Byte verification and staging helpers for isolated development generations."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from nbatools.data.generation_manifest import MANIFEST_PATH, parse_generation_files
from nbatools.pipeline.generation_publication import _iter_snapshot_files


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_tree(root: Path, expected_sha256: str, generation: str | None = None) -> dict:
    """Authenticate a previously qualified tree before copying or reusing its objects.

    This checks bytes only. Any new candidate still requires full validation.
    """
    manifest = root / MANIFEST_PATH
    if root.is_symlink() or manifest.is_symlink() or digest(manifest) != expected_sha256:
        raise ValueError("Snapshot manifest does not match its independent pin")
    document = json.loads(manifest.read_bytes())
    files = parse_generation_files(document, generation or root.name)
    paths = {
        p.relative_to(root).as_posix(): p for p in _iter_snapshot_files(root, exclude_manifest=True)
    }
    if paths.keys() != files.keys():
        raise ValueError("Snapshot contains missing or unexpected files")
    for name, item in files.items():
        if paths[name].stat().st_size != item.size_bytes or digest(paths[name]) != item.sha256:
            raise ValueError(f"Snapshot file differs from manifest: {name}")
    return document
