"""Read release metadata from immutable Git objects, never import another release."""

import ast
import hashlib
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEGACY = "e1aee1a1f03a52a462ee367bae4a2e8894854862"
LEGACY_STORAGE_SHA256 = "d989ee5b40858e800fbe083c1ac4d5eeceb3cddcb154d2f7f5730a94ccf61d24"
CONTRACT = "contracts/release.json"
# Review format changes against existing generations and both directions of rollout.
# Deliberately exclude presentation, search, data caching and transport internals.
SURFACE = {
    "src/nbatools/data/generation_manifest.py": (
        "GENERATIONS_DIR",
        "LEGACY_GENERATION",
        "MANIFEST_PATH",
        "STANDALONE_SCHEMA",
        "REUSE_SCHEMA",
        "_GENERATION_ID",
        "_SHA256",
        "GenerationFile",
        "parse_generation_files",
        "manifest_bytes",
        "with_reused_files",
    ),
    "src/nbatools/data/schemas.py": (
        "PLAYER_GAME_STARTER_ROLE_REQUIRED_COLUMNS",
        "PLAYER_GAME_STARTER_ROLE_OPTIONAL_COLUMNS",
        "TEAM_PLAYER_ON_OFF_REQUIRED_COLUMNS",
        "LEAGUE_LINEUP_VIZ_REQUIRED_COLUMNS",
        "PLAY_BY_PLAY_EVENT_REQUIRED_COLUMNS",
        "PLAYER_GAME_CLUTCH_REQUIRED_COLUMNS",
        "TEAM_GAME_CLUTCH_REQUIRED_COLUMNS",
        "PLAYER_GAME_PERIOD_REQUIRED_COLUMNS",
        "PLAYER_GAME_PERIOD_OPTIONAL_COLUMNS",
        "TEAM_GAME_PERIOD_REQUIRED_COLUMNS",
        "TEAM_GAME_PERIOD_OPTIONAL_COLUMNS",
        "SCHEDULE_CONTEXT_REQUIRED_COLUMNS",
        "TEAM_CONFERENCE_MEMBERSHIP_REQUIRED_COLUMNS",
        "PERIOD_DESCRIPTOR_LOOKUP",
        "normalize_season_type",
    ),
    "src/nbatools/data/validation/validation_control.py": (
        "MANIFEST_SCHEMA_VERSION",
        "MANIFEST_DIR",
        "DatasetSpec",
        "TEAM_GAME_ADVANCED",
        "DATASET_SPECS",
        "safe_season_type",
        "dataset_path",
        "manifest_path",
        "_record",
        "build_slice_manifest",
        "validate_manifest_document",
    ),
    "src/nbatools/data/qualified_slices.py": (
        "ROOT",
        "RECEIPT",
        "SEASON_TYPES",
        "CONTEXT_TABLES",
        "ANCHORS",
        "directory",
        "_specs",
        "_validate_receipt",
        "_all_files",
        "_SLICE_DIR",
        "logical_slice_paths",
        "build_receipt",
    ),
    "src/nbatools/data/data_source.py": (
        "ACTIVE_GENERATION_PATH",
        "GENERATION_MANIFEST_PATH",
        "_GENERATION_PATTERN",
        "_SHA256_PATTERN",
        "_Generation",
        "_stored_path",
        "_logical_relative_path",
        "_R2DataSource._fetch",
        "_parse_generation_pointer",
        "validate_data_generation_id",
        "_R2DataSource.active_generation_selection",
        "_R2DataSource.verified_manifest",
        "_R2DataSource._generation_key",
        "_R2DataSource._generation_prefix",
    ),
    "src/nbatools/pipeline/generation_publication.py": (
        "_write_generation_manifest",
        "_pointer_payload",
        "_parse_pointer",
    ),
    "tools/daily_update.py": ("_advance.pointer",),
    "tools/daily_store.py": ("TREES", "encode", "publication_pointer"),
    "tools/daily_publication.py": ("_pending",),
}


def revision(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError("Expected a full lowercase commit SHA")
    return value


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def blob(commit, path):
    entry = git("ls-tree", revision(commit), "--", path)
    if not entry and commit == LEGACY and path == CONTRACT:
        return None
    if not entry.startswith(b"100644 blob "):
        raise ValueError(f"Missing or unsafe release file {path}")
    return git("show", f"{commit}:{path}")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate release key")
    return result


def document(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)


def _surface(source, names):
    tree = ast.parse(source)
    selected = {}

    def visit(nodes, prefix=""):
        for node in nodes:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                scope = prefix + node.name + "."
                if any(name.startswith(scope) for name in names):
                    visit(node.body, scope)
            if isinstance(node, ast.Assign):
                keys = [
                    prefix + target.id for target in node.targets if isinstance(target, ast.Name)
                ]
            elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                keys = [prefix + node.name]
            else:
                continue
            for key in keys:
                if key in names:
                    if key in selected:
                        raise ValueError("Duplicate stored-format definition")
                    selected[key] = node

    visit(tree.body)
    if selected.keys() != set(names):
        raise ValueError("Missing stored-format definition")
    return ast.Module(body=[selected[name] for name in names], type_ignores=[])


def fingerprint(read):
    """Normalize whitespace, comments, docstrings and Python's optional AST fields."""

    def normalize(item):
        if isinstance(item, ast.AST):
            return [
                type(item).__name__,
                [
                    (key, normalize(value))
                    for key, value in ast.iter_fields(item)
                    if value is not None and value != []
                ],
            ]
        if isinstance(item, list):
            return [normalize(value) for value in item]
        return repr(item)

    digest = hashlib.sha256()
    for path, names in SURFACE.items():
        tree = _surface(read(path), names)
        for node in ast.walk(tree):
            if (
                isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef))
                and ast.get_docstring(node) is not None
            ):
                node.body.pop(0)
        digest.update(json.dumps([path, normalize(tree)], ensure_ascii=True).encode())
    return digest.hexdigest()


@dataclass(frozen=True)
class Contract:
    reads: tuple[int, ...]
    serves_probe: int
    writes: int
    requires_probe: int
    storage_sha256: str

    @classmethod
    def parse(cls, raw):
        data = document(raw)
        if not isinstance(data, dict) or set(data) != {
            "schema",
            "website",
            "updater",
            "storage_sha256",
        }:
            raise ValueError("Unexpected release schema")
        web, worker = data["website"], data["updater"]
        if (
            type(data["schema"]) is not int
            or data["schema"] != 1
            or not isinstance(data["storage_sha256"], str)
            or not re.fullmatch("[0-9a-f]{64}", data["storage_sha256"])
            or not isinstance(web, dict)
            or set(web) != {"reads", "serves_probe"}
            or not isinstance(worker, dict)
            or set(worker) != {"writes", "requires_probe"}
            or not isinstance(web["reads"], list)
            or not web["reads"]
        ):
            raise ValueError("Malformed release contract")
        result = cls(
            tuple(web["reads"]),
            web["serves_probe"],
            worker["writes"],
            worker["requires_probe"],
            data["storage_sha256"],
        )
        versions = (*result.reads, result.serves_probe, result.writes, result.requires_probe)
        if any(type(v) is not int or v < 1 for v in versions) or len(set(result.reads)) != len(
            result.reads
        ):
            raise ValueError("Invalid release versions")
        return result


def validate(raw, read):
    value = Contract.parse(raw)
    if (
        value.writes != 1
        or value.serves_probe != 1
        or value.requires_probe != 1
        or value.writes not in value.reads
        or fingerprint(read) != value.storage_sha256
    ):
        raise ValueError("Unqualified release format")
    return value


def contract(commit):
    raw = blob(commit, CONTRACT)
    if commit == LEGACY and raw is None:
        return Contract((1,), 1, 1, 1, LEGACY_STORAGE_SHA256)
    return validate(raw, lambda path: blob(commit, path))


def compatible(website, updater):
    if updater.writes not in website.reads or updater.requires_probe != website.serves_probe:
        raise ValueError("Incompatible website and updater")
