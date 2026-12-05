"""Prepare a fixed-cutoff dataset overlay against the exact active base."""

from __future__ import annotations

import argparse
import json
import shutil
import stat
import sys
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path, PurePosixPath
from zipfile import ZipFile


def unpack_slice(archive: Path, data: Path, prefix: str, expected_sha256: str) -> set[str]:
    if sha256(archive.read_bytes()).hexdigest() != expected_sha256:
        raise ValueError("Qualified slice archive differs from the reviewed package")
    installed = set()
    with ZipFile(archive) as bundle:
        items = bundle.infolist()
        if not 1 <= len(items) <= 250 or sum(item.file_size for item in items) > 30_000_000:
            raise ValueError("Qualified slice archive exceeds its bounded inventory")
        for item in items:
            name = item.filename
            relative = PurePosixPath(name)
            if (
                not name.startswith(prefix + "/")
                or ".." in relative.parts
                or "\\" in name
                or relative.as_posix() != name
                or name in installed
                or not stat.S_ISREG(item.external_attr >> 16)
            ):
                raise ValueError("Invalid or duplicate qualified slice archive entry")
            installed.add(name)
        for name in sorted(installed):
            target = data / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as dest:
                dest.write(bundle.read(name))
    return installed


def prepare(artifacts: Path, work: Path, generation: str, *, base_data: Path | None = None):
    from nbatools.commands.pipeline.generation_publication import publish_local_generation
    from nbatools.commands.pipeline.generation_refresh import download_active_generation
    from nbatools.qualified_slices import directory

    packet = json.loads((artifacts / "package.json").read_bytes())
    prefix = directory(packet["season"], packet["season_type"]).as_posix()
    if (
        packet["schema_version"] != 1
        or packet["generation_id"] != generation
        or packet["base_generation"] == generation
        or set(p.name for p in artifacts.iterdir()) != {"package.json", "overlay.zip"}
    ):
        raise ValueError("Qualified slice package inputs differ")
    work.mkdir(parents=True, exist_ok=False)
    data = work / "data"
    if base_data is None:
        downloaded = download_active_generation(data, env_file=None)
        path = data / "metadata/generation_manifest.json"
        path.write_text(json.dumps(downloaded.manifest, indent=2, sort_keys=True) + "\n")
    else:
        shutil.copytree(base_data, data)
    raw = (data / "metadata/generation_manifest.json").read_bytes()
    base = json.loads(raw)
    if (
        base["generation_id"] != packet["base_generation"]
        or sha256(raw).hexdigest() != packet["base_manifest_sha256"]
        or (data / prefix).exists()
    ):
        raise ValueError(
            "Qualified slice has a different active base or would replace an existing one"
        )

    added = unpack_slice(artifacts / "overlay.zip", data, prefix, packet["overlay_sha256"])
    result = publish_local_generation(generation, source_dir=data, data_root=work / "validation")
    candidate = work / "validation/generations" / generation / "metadata/generation_manifest.json"
    before = {item["path"]: (item["sha256"], item["size_bytes"]) for item in base["files"]}
    after = {
        item["path"]: (item["sha256"], item["size_bytes"])
        for item in json.loads(candidate.read_bytes())["files"]
    }
    if after.keys() - before.keys() != added or any(
        after.get(key) != value for key, value in before.items()
    ):
        raise ValueError("Qualified slice package changed existing historical objects")
    (work / "local-validation.json").write_text(json.dumps(asdict(result), indent=2) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-dir", required=True, type=Path)
    parser.add_argument("--code-root", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--generation-id", required=True)
    parser.add_argument("--prepare", required=True, action="store_true")
    parser.add_argument("--base-data", type=Path)
    args = parser.parse_args()
    sys.path[:0] = [str(args.code_root / "src"), str(args.code_root)]
    prepare(args.artifact_dir, args.work_dir, args.generation_id, base_data=args.base_data)


if __name__ == "__main__":
    main()
