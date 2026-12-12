"""Current-season data published with a fixed cutoff date.

A generation keeps the current season under ``qualified_slices/<season>_<type>/``
with a receipt naming its cutoff date and the hash of every file. The receipt
is checked once per generation (``served_slices``); after that the season is an
ordinary season: its files answer the usual logical paths (``raw/games/...``)
through ``nbatools.data.data_source``.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from threading import Lock

import pandas as pd

from nbatools.data.data_source import (
    LEGACY_GENERATION,
    current_data_generation,
    data_exists,
    data_glob,
    data_read_text,
    data_source_cache_key,
    stored_paths_only,
    verified_generation_files,
)

logger = logging.getLogger(__name__)

ROOT = Path("qualified_slices")
RECEIPT = "receipt.json"
SEASON_TYPES = {"Regular Season": "regular_season", "Playoffs": "playoffs"}
CONTEXT_TABLES = frozenset(
    {"team_game_advanced", "team_season_advanced", "standings_snapshots", "rosters"}
)
ANCHORS = frozenset({"games", "schedule", "team_game_stats"})
_DIGEST = re.compile(r"[0-9a-f]{64}")


def directory(season: str, kind: str) -> Path:
    if not re.fullmatch(r"\d{4}-\d{2}", season) or kind not in SEASON_TYPES:
        raise ValueError("Invalid qualified season or season type")
    return ROOT / f"{season}_{SEASON_TYPES[kind]}"


def _specs(receipt: dict):
    from nbatools.data.validation.validation_control import DATASET_SPECS, TEAM_GAME_ADVANCED

    names = {r["name"] for r in receipt["validation"]["datasets"]}
    if not ANCHORS <= names:
        raise ValueError("Qualified slice requires schedule, games and team results")
    return tuple(spec for spec in (*DATASET_SPECS, TEAM_GAME_ADVANCED) if spec.name in names)


def _validate_receipt(receipt: dict, season: str, kind: str) -> dict[str, str]:
    from nbatools.data.validation.validation_control import dataset_path, validate_manifest_document

    if (
        receipt["schema_version"] != 1
        or receipt["season"] != season
        or receipt["season_type"] != kind
    ):
        raise ValueError("Qualified slice receipt scope differs")
    through = date.fromisoformat(receipt["through"])
    as_of = datetime.fromisoformat(receipt["source_as_of"])
    observed = datetime.fromisoformat(receipt["observed_at"])
    if (
        as_of.tzinfo is None
        or observed.tzinfo is None
        or as_of > observed
        or through > as_of.date()
    ):
        raise ValueError("Qualified slice cutoff or source clock differs")
    if not _DIGEST.fullmatch(receipt["source_schedule_sha256"]):
        raise ValueError("Qualified slice schedule original is unbound")
    restrictions = receipt.get("unqualified_metrics", {})
    if not isinstance(restrictions, dict) or any(
        name not in {"team_game_stats", "player_game_stats"} or metrics != ["tov"]
        for name, metrics in restrictions.items()
    ):
        raise ValueError("Unsupported qualified slice metric restriction")
    document = receipt["validation"]
    specs = _specs(receipt)
    if (
        document["season"] != season
        or document["season_type"] != kind
        or document["validation_state"] != "passed"
        or document["validation_errors"]
        or validate_manifest_document(document, specs=specs)
    ):
        raise ValueError("Qualified slice does not have passing per-dataset validation")
    by_name = {spec.name: spec for spec in specs}
    bound = {}
    for entry in document["datasets"]:
        path = dataset_path(Path(), by_name[entry["name"]], season, kind).as_posix()
        digest = entry["file_sha256"]
        if (
            entry["path"] != path
            or entry["validation"]["state"] != "passed"
            or entry["validation"]["errors"]
            or entry["row_count"] <= 0
            or not _DIGEST.fullmatch(digest)
        ):
            raise ValueError("Qualified slice dataset path or validation differs")
        bound[path] = digest
    supplemental = receipt.get("supplemental_datasets", {})
    sources = receipt.get("supplemental_files", {})
    suffix = directory(season, kind).name
    availability = f"raw/player_game_availability/{suffix}"
    if supplemental and supplemental != {"player_game_availability": f"{availability}.csv"}:
        raise ValueError("Unsupported qualified supplemental dataset")
    if (bool(supplemental) != bool(sources)) or (
        supplemental
        and not {f"{availability}.csv", f"{availability}.imports.json"} <= sources.keys()
    ):
        raise ValueError("Qualified availability lacks its import and source records")
    for path, digest in sources.items():
        if (
            path not in {f"{availability}.csv", f"{availability}.imports.json"}
            and not re.fullmatch(r"raw/player_game_availability_sources/[A-Za-z0-9._-]+", path)
        ) or not _DIGEST.fullmatch(digest):
            raise ValueError("Unexpected qualified availability source path")
        bound[path] = digest
    withheld = receipt.get("withheld_files", {})
    # These immutable context files can survive a daily advance. They cannot serve
    # against a changed population until separately requalified.
    optional = {
        f"raw/{name}/{season if name == 'rosters' else suffix}.csv" for name in CONTEXT_TABLES
    }
    if not isinstance(withheld, dict) or set(withheld) & set(bound):
        raise ValueError("Invalid inactive slice files")
    for path, digest in withheld.items():
        if (
            path not in optional
            and path not in {f"{availability}.csv", f"{availability}.imports.json"}
            and not re.fullmatch(r"raw/player_game_availability_sources/[A-Za-z0-9._-]+", path)
        ) or not _DIGEST.fullmatch(digest):
            raise ValueError("Unexpected inactive context file")
    return bound


def _all_files(receipt, season, kind):
    return {**_validate_receipt(receipt, season, kind), **receipt.get("withheld_files", {})}


def read_slice(season: str, kind: str) -> dict | None:
    """Read and check one slice's receipt; ``None`` when the generation has none."""
    if not re.fullmatch(r"\d{4}-\d{2}", season) or kind not in SEASON_TYPES:
        return None
    if current_data_generation() == LEGACY_GENERATION:
        return None
    root = directory(season, kind)
    path = root / RECEIPT
    if not data_exists(path):
        return None
    try:
        receipt = json.loads(data_read_text(path))
        bound = _all_files(receipt, season, kind)
        inventory = verified_generation_files()
        if inventory is not None and any(
            (entry := inventory.get((root / path).as_posix())) is None or entry.sha256 != digest
            for path, digest in bound.items()
        ):
            raise ValueError("Qualified slice objects differ from the immutable inventory")
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Qualified data receipt is invalid for {season} {kind}") from exc
    return receipt


_SERVED: dict[str, dict[tuple[str, str], dict]] = {}
_SERVED_PATHS: dict[str, dict[str, str | None]] = {}
_SERVED_LOCK = Lock()
_SLICE_DIR = re.compile(r"(\d{4}-\d{2})_(regular_season|playoffs)")
_KINDS = {value: key for key, value in SEASON_TYPES.items()}


def served_slices() -> dict[tuple[str, str], dict]:
    """Every slice in the selected generation whose receipt checks out.

    Checked once per generation. A slice whose receipt or file hashes fail is
    left out, so its season reads as missing data rather than wrong data.
    """
    if current_data_generation() == LEGACY_GENERATION:
        return {}
    key = data_source_cache_key()
    with _SERVED_LOCK:
        if key in _SERVED:
            return _SERVED[key]
    slices: dict[tuple[str, str], dict] = {}
    with stored_paths_only():
        for receipt_path in data_glob(ROOT / "*" / RECEIPT):
            match = _SLICE_DIR.fullmatch(receipt_path.parent.name)
            if match is None:
                continue
            season, kind = match[1], _KINDS[match[2]]
            try:
                receipt = read_slice(season, kind)
            except ValueError:
                logger.exception("Not serving %s %s: its receipt failed", season, kind)
                continue
            if receipt is not None:
                slices[(season, kind)] = receipt
    with _SERVED_LOCK:
        _SERVED[key] = slices
    return slices


def logical_slice_paths() -> dict[str, str | None]:
    """Resolve active paths and explicitly block fallback for inactive context files."""
    if current_data_generation() == LEGACY_GENERATION:
        return {}
    key = data_source_cache_key()
    with _SERVED_LOCK:
        if key in _SERVED_PATHS:
            return _SERVED_PATHS[key]
    paths = {}
    for (season, kind), receipt in served_slices().items():
        root = directory(season, kind)
        for path in _validate_receipt(receipt, season, kind):
            paths[path] = (root / path).as_posix()
        for path in receipt.get("withheld_files", {}):
            paths[path] = None
    with _SERVED_LOCK:
        _SERVED_PATHS[key] = paths
    return paths


def served_paths() -> dict[str, str]:
    """Map each served slice file's ordinary logical path to where it is stored."""
    return {key: value for key, value in logical_slice_paths().items() if value is not None}


def reset_served_slices_cache() -> None:
    with _SERVED_LOCK:
        _SERVED.clear()
        _SERVED_PATHS.clear()


def _rebuild_validation(root: Path, receipt: dict) -> dict:
    from nbatools.data.validation.validation_control import build_slice_manifest

    original = receipt["validation"]
    validation = build_slice_manifest(
        receipt["season"],
        receipt["season_type"],
        data_root=root,
        specs=_specs(receipt),
        generation_id=original["generation_id"],
        generated_at=original["generated_at"],
    )
    for record in validation["datasets"]:
        record["path"] = Path(record["path"]).relative_to(root).as_posix()
    return validation


def validate_staged_slices(stage: Path) -> None:
    """Re-run selected dataset checks and prove the exact fixed-cutoff population."""
    root = stage / ROOT
    if not root.exists():
        return
    for slice_dir in sorted(root.iterdir()):
        receipt = json.loads((slice_dir / RECEIPT).read_bytes())
        season, kind = receipt["season"], receipt["season_type"]
        if slice_dir != stage / directory(season, kind):
            raise ValueError("Qualified slice path does not match its receipt")
        bound = _all_files(receipt, season, kind)
        parts = {
            p.relative_to(slice_dir).as_posix(): p for p in slice_dir.rglob("*") if p.is_file()
        }
        if set(parts) != {*bound, RECEIPT}:
            raise ValueError("Qualified slice contains unqualified or missing objects")
        if any(
            sha256(parts[path].read_bytes()).hexdigest() != digest for path, digest in bound.items()
        ):
            raise ValueError("Qualified slice file content differs from the receipt")
        if any((stage / path).exists() for path in bound):
            raise ValueError("Qualified slice shadows an existing full-season dataset")
        if _rebuild_validation(slice_dir, receipt) != receipt["validation"]:
            raise ValueError("Qualified slice dataset validation did not reproduce")
        _validate_cutoff(slice_dir, receipt)
        if receipt.get("supplemental_datasets"):
            from nbatools.pipeline.pull_player_game_availability import (
                validate_publication,
            )

            validate_publication(slice_dir)
        if receipt["season_type"] != "Regular Season":
            raise ValueError("Qualified postseason snapshots require an official schedule adapter")


def _validate_cutoff(root: Path, receipt: dict) -> None:
    from nbatools.data.validation.validation_control import dataset_path
    from nbatools.pipeline.official_schedule import official_final_rows

    season, kind, through = receipt["season"], receipt["season_type"], receipt["through"]
    specs = {spec.name: spec for spec in _specs(receipt)}
    schedule = pd.read_csv(dataset_path(root, specs["schedule"], season, kind))
    finals = official_final_rows(schedule)
    if (
        finals is None
        or finals.empty
        or finals.game_date.max() != through
        or not schedule.loc[schedule.game_date.le(through), "status"].eq("Final").all()
        or not schedule.schedule_source_sha256.eq(receipt["source_schedule_sha256"]).all()
    ):
        raise ValueError("Qualified slice is missing exact official coverage through its cutoff")
    as_of = datetime.fromisoformat(receipt["source_as_of"])
    if pd.to_datetime(finals.game_datetime, format="ISO8601", utc=True).ge(as_of).any():
        raise ValueError("Qualified slice NBA timestamp is inconsistent with its finals")


def build_receipt(
    root: Path,
    *,
    season: str,
    kind: str,
    through: str,
    observed_at: str,
    source_as_of: str,
    source_schedule_sha256: str,
    datasets: tuple[str, ...],
    unqualified_metrics: dict[str, list[str]] | None = None,
    withheld_files: dict[str, str] | None = None,
) -> dict:
    """Build a checked receipt for the selected files without changing full-slice acceptance."""
    receipt = {
        "schema_version": 1,
        "season": season,
        "season_type": kind,
        "through": through,
        "observed_at": observed_at,
        "source_as_of": source_as_of,
        "source_schedule_sha256": source_schedule_sha256,
        "validation": {
            "datasets": [{"name": name} for name in datasets],
            "generation_id": f"{season}-{kind.lower().replace(' ', '-')}-cutoff-{through}",
            "generated_at": observed_at,
        },
    }
    receipt["validation"] = _rebuild_validation(root, receipt)
    if unqualified_metrics:
        receipt["unqualified_metrics"] = unqualified_metrics
    availability = f"raw/player_game_availability/{directory(season, kind).name}.csv"
    if withheld_files:
        receipt["withheld_files"] = dict(withheld_files)
    if (root / availability).is_file() and availability not in (withheld_files or {}):
        from nbatools.pipeline.pull_player_game_availability import validate_publication

        validate_publication(root)
        files = [(root / availability), (root / availability).with_suffix(".imports.json")]
        files.extend(sorted((root / "raw/player_game_availability_sources").iterdir()))
        receipt["supplemental_datasets"] = {"player_game_availability": availability}
        receipt["supplemental_files"] = {
            path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in files
        }
    _validate_receipt(receipt, season, kind)
    _validate_cutoff(root, receipt)
    return receipt
