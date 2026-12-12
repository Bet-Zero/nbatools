"""Offline setup keeps the original inputs outside the active source tree."""

import hashlib
from pathlib import Path

import pytest

from tools.restore_references import restore


def test_installed_inputs_are_intact():
    # A prepared checkout must work even when Git is unavailable.
    root = Path(__file__).resolve().parents[2]
    assert (root / "data/reference/sources/w9-refresh-327/production/backup-receipt.json").is_file()
    restore(root)


@pytest.mark.parametrize("path", ["file.csv", "../outside.csv"])
def test_restore_never_replaces_conflicting_files(tmp_path, path):
    dest = tmp_path / "data/reference"
    dest.mkdir(parents=True)
    original = dest / path
    original.write_text("existing")
    digest = hashlib.sha256(b"historical").hexdigest()
    (dest.parent / "reference-inputs.tsv").write_text(
        f"path\tgit_blob\tsha256\n{path}\t{'0' * 40}\t{digest}\n"
    )
    with pytest.raises(ValueError):
        restore(tmp_path)
    assert original.read_text() == "existing"
