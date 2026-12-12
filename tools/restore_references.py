"""Restore selected original public source files offline, without checking out code."""

import csv
import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def restore(root: Path = ROOT) -> None:
    dest = root / "data/reference"
    if dest.is_symlink() or dest.parent.is_symlink():
        raise ValueError("A data directory is a symlink")
    with (root / "data/reference-inputs.tsv").open(encoding="utf-8") as handle:
        for entry in csv.DictReader(handle, delimiter="\t"):
            blob = entry["git_blob"]
            path = dest / entry["path"]
            if not re.fullmatch("[0-9a-f]{40}", blob) or not path.resolve().is_relative_to(dest):
                raise ValueError("Invalid reference path or object")
            if path.exists():
                data = path.read_bytes()
            else:
                result = subprocess.run(
                    ["git", "--no-lazy-fetch", "cat-file", "blob", blob],
                    cwd=root,
                    capture_output=True,
                )
                if result.returncode:
                    raise RuntimeError(
                        f"Missing source for {path.name}. Use a full clone or the retained "
                        "inputs described in docs/data.md."
                    )
                data = result.stdout
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                raise ValueError(f"Reference checksum mismatch at {path}")
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as output:
                    output.write(data)


if __name__ == "__main__":
    restore()
