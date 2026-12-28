"""Format 1 is the installed writer's protocol. Keep drift review in Foundation CI."""

import ast
import hashlib
import json

import pytest

from tools import release_contract as model

ROOT = model.ROOT
# Each new writer format needs its own independently reviewed layout and reader tests.
LAYOUTS = {1: "856bea3b3a73aa5627295ec4a4086c7012d62954e034720f2caaf71036378017"}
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
    "src/nbatools/operations/daily_evidence.py": (
        "RAW",
        "PROCESSED",
        "DAILY_DATASETS",
        "FILES",
        "CONTEXT_FILES",
        "TURNOVER_PROOF",
        "ROSTER_PROOF",
        "TURNOVER_TABLE",
        "ROLE_TABLE",
        "TURNOVER_FILES",
        "CURRENT_FILES",
    ),
    "tools/daily_update.py": ("_advance.pointer",),
    "tools/daily_store.py": ("TREES", "encode", "publication_pointer"),
    "tools/daily_publication.py": ("_pending",),
    "tools/qualify_team_turnovers.py": (
        "SOURCE",
        "TABLE",
        "PROOF",
        "RECEIPT",
        "_derive",
        "checked_counts",
    ),
    "tools/qualify_current_roster.py": (
        "DEPENDENCIES",
        "service_years",
        "_validate_roles",
        "renew_daily",
    ),
    "tools/qualify_current_context.py": ("_context_paths", "qualify_context"),
    "src/nbatools/data/team_turnovers.py": ("_counts", "approved_turnovers"),
    "src/nbatools/data/participation/rosters.py": (
        "RECEIPT",
        "ROSTER",
        "SERVICE",
        "ROLES",
        "ROLE_SOURCES",
        "SOURCES",
        "_with_service",
        "_matches_current",
    ),
}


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


def layout(read):
    terms = model.Contract.parse(read(model.CONTRACT))
    assert fingerprint(read) == LAYOUTS[terms.format], (
        "Stored layout changed. Review reader and writer compatibility and version breaking changes."
    )


def test_committed_format_matches_qualified_layout():
    layout(lambda path: (ROOT / path).read_bytes())


@pytest.mark.parametrize(
    "file,old,new",
    [
        (
            "data_source.py",
            b"entry.object_key(generation.id, rel_path.as_posix())",
            b"str(rel_path)",
        ),
        ("daily_evidence.py", b"raw/team_game_turnovers/", b"raw/other/"),
        ("daily_update.py", b"previous_generation_id=parent.name", b"previous=parent.name"),
        ("daily_publication.py", b"pending_publication=", b"pending="),
        ("qualify_team_turnovers.py", b"schema_version=1", b"schema_version=2"),
        ("qualify_team_turnovers.py", b'proof["recovery"]', b'proof["ledger"]'),
        ("qualify_team_turnovers.py", b"total_tov=", b"total="),
        ("team_turnovers.py", b'proof["total_tov"]', b'proof["total"]'),
        (
            "qualify_current_roster.py",
            b"service.to_csv(index=False)",
            b'service.rename(columns={"experience_years":"years"}).to_csv(index=False)',
        ),
        ("rosters.py", b"raw/player_service/", b"raw/service/"),
        ("qualify_current_context.py", b'updated["current_inputs"]', b'updated["inputs"]'),
        ("validation_control.py", b'"datasets"', b'"tables"'),
        ("validation_control.py", b'"key_columns"', b'"keys"'),
        ("validation_control.py", b'"home_team_id"', b'"host_team"'),
        ("schemas.py", b'"starter_position_raw"', b'"role"'),
        ("generation_manifest.py", b"REUSE_SCHEMA = 2", b"REUSE_SCHEMA = 3"),
        ("generation_manifest.py", b'"storage_generation"', b'"parent"'),
        ("data_source.py", b'"generation_id"', b'"revision"'),
        ("data_source.py", b'"metadata/active_generation.json"', b'"metadata/current.json"'),
        ("qualified_slices.py", b'"receipt.json"', b'"current.json"'),
        (
            "daily_store.py",
            b'"receipt_sha256": sha(encode(receipt))',
            b'"receipt": sha(encode(receipt))',
        ),
    ],
)
def test_format_guard_detects_real_storage_drift(file, old, new):
    def read(path):
        raw = (ROOT / path).read_bytes()
        if path.endswith("/" + file):
            assert old in raw
            return raw.replace(old, new)
        return raw

    with pytest.raises(AssertionError, match="Stored layout"):
        layout(read)


def test_reader_optimization_and_comments_do_not_require_worker_migration():
    def read(path):
        source = (ROOT / path).read_bytes()
        if path.endswith("/data_source.py"):
            source += b"\n\ndef warm_cache():\n    import pandas\n    return pandas\n"
        if path.endswith("/schemas.py"):
            source = source.replace(
                b"_COVERAGE_DETAIL_KEY_LIMIT = 25", b"_COVERAGE_DETAIL_KEY_LIMIT = 26"
            )
        if path.endswith("/generation_manifest.py"):
            source = source.replace(b"planned_candidate_puts", b"estimated_puts")
        return source if path == model.CONTRACT else b"# revised docs\n" + source

    layout(read)
