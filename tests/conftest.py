"""Resolve the independent source files for tests that explicitly request them."""

import os
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def restored_data() -> Path:
    root = Path(os.environ["NBATOOLS_DATA_ROOT"]).resolve() / "data"
    generation = os.environ.get("NBATOOLS_DATA_GENERATION")
    if generation:
        root = root / "generations" / generation
    assert (root / "metadata/generation_manifest.json").is_file(), f"Restore missing at {root}"
    return root
