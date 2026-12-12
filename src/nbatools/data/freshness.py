"""Data freshness utilities for the nbatools engine.

Provides ``compute_current_through()`` — a local-first, file-based utility
that determines the latest date the loaded data is complete through.

This follows the freshness contract documented in
``docs/data.md``:

    current through = the latest game_date in the games CSV where
    is_final = 1, provided the versioned dataset validation receipt passes
    checksum, coverage, trust, and generation inspection for that season/type.

Status semantics
----------------
``FreshnessStatus`` captures four explicit states:

- **fresh**: validation passes and current_through is recent (within threshold).
- **stale**: validation passes, but current_through is older than threshold.
- **unknown**: validation receipt or games data missing — cannot determine freshness.
- **failed**: validation inspection or the last refresh attempt failed.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from pathlib import Path

import pandas as pd

from nbatools.data.data_source import (
    LEGACY_GENERATION,
    current_data_generation,
    data_exists,
    data_generation_context,
    data_prefetch,
    data_read_csv,
    data_read_text,
    data_source_cache_key,
)
from nbatools.data.schemas import normalize_season_type
from nbatools.data.validation import validation_control

# ---------------------------------------------------------------------------
# Status semantics
# ---------------------------------------------------------------------------

# A data snapshot is considered stale if it is older than this many days.
_STALE_THRESHOLD_DAYS = 3


class FreshnessStatus(StrEnum):
    """Explicit freshness state for data trustworthiness."""

    FRESH = "fresh"
    STALE = "stale"
    UNKNOWN = "unknown"
    FAILED = "failed"


@dataclass
class SeasonFreshness:
    """Freshness detail for a single season / season_type pair."""

    season: str
    season_type: str
    status: FreshnessStatus
    current_through: str | None = None
    raw_complete: bool = False
    processed_complete: bool = False
    loaded_at: str | None = None
    validation_state: str = "unknown"
    generation_id: str | None = None
    validation_errors: list[str] = field(default_factory=list)


@dataclass
class FreshnessInfo:
    """Structured freshness report suitable for API/UI consumption."""

    status: FreshnessStatus
    current_through: str | None = None
    checked_at: str | None = None
    seasons: list[SeasonFreshness] = field(default_factory=list)
    last_refresh_ok: bool | None = None
    last_refresh_at: str | None = None
    last_refresh_error: str | None = None
    active_generation: str | None = None
    max_active_lag_hours: int | None = None
    missing_due_game_ids: list[str] | None = None

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "current_through": self.current_through,
            "checked_at": self.checked_at,
            "seasons": [
                {
                    "season": s.season,
                    "season_type": s.season_type,
                    "status": s.status.value,
                    "current_through": s.current_through,
                    "raw_complete": s.raw_complete,
                    "processed_complete": s.processed_complete,
                    "loaded_at": s.loaded_at,
                    "validation_state": s.validation_state,
                    "generation_id": s.generation_id,
                    "validation_errors": list(s.validation_errors),
                }
                for s in self.seasons
            ],
            "last_refresh_ok": self.last_refresh_ok,
            "last_refresh_at": self.last_refresh_at,
            "last_refresh_error": self.last_refresh_error,
            "active_generation": self.active_generation,
            "max_active_lag_hours": self.max_active_lag_hours,
            "missing_due_game_ids": self.missing_due_game_ids,
        }


def classify_freshness(
    current_through: str | None,
    manifest_complete: bool,
    stale_days: int = _STALE_THRESHOLD_DAYS,
    reference_date: date | None = None,
) -> FreshnessStatus:
    """Classify a single season's freshness state.

    Parameters
    ----------
    current_through : str | None
        ISO date string (e.g. "2026-04-10"), or None.
    manifest_complete : bool
        Whether both raw_complete and processed_complete are True.
    stale_days : int
        Number of days before data is considered stale.
    reference_date : date | None
        Date to compare against; defaults to today.
    """
    if not manifest_complete or current_through is None:
        return FreshnessStatus.UNKNOWN

    ref = reference_date or date.today()
    try:
        ct_date = date.fromisoformat(current_through)
    except (ValueError, TypeError):
        return FreshnessStatus.UNKNOWN

    if (ref - ct_date) > timedelta(days=stale_days):
        return FreshnessStatus.STALE

    return FreshnessStatus.FRESH


# Default data root; tests can override via the ``data_root`` parameter.
_DATA_ROOT = Path("data")


def _manifest_complete(
    season: str,
    season_type: str,
    data_root: Path = _DATA_ROOT,
) -> bool:
    """Return True when the backfill manifest says this season/type is fully loaded."""
    if _served_slice_validation(season, season_type, data_root) is not None:
        return True
    versioned_path = validation_control.manifest_path(data_root, season, season_type)
    if data_exists(versioned_path):
        return (
            validation_control.inspect_slice_manifest(season, season_type, data_root=data_root)[
                "validation_state"
            ]
            == "passed"
        )
    manifest_path = data_root / "metadata" / "backfill_manifest.csv"
    if not data_exists(manifest_path):
        return False
    try:
        df = data_read_csv(manifest_path)
    except Exception:
        return False

    mask = (df["season"] == season) & (df["season_type"] == season_type)
    rows = df.loc[mask]
    if rows.empty:
        return False

    row = rows.iloc[0]
    return bool(row.get("raw_complete") == 1 and row.get("processed_complete") == 1)


# Answers for published generations, which never change once published:
# (source and generation, season, season_type) -> answer.
_IMMUTABLE_CURRENT_THROUGH: dict[tuple[str, str, str], str] = {}
_IMMUTABLE_MANIFEST_ENTRIES: dict[tuple[str, str, str], dict] = {}


def _published_once(store, season, season_type, data_root, compute, keep):
    """Return ``compute()``, remembered per published generation when ``keep``.

    The legacy layout, rewritten in place by the pipeline, and an explicit
    ``data_root`` are always recomputed. Only answers ``keep`` accepts are
    remembered, so one caused by a failed download is checked again.
    """
    # Pin one generation so the check, the key and the computation agree even
    # when an unpinned caller (CLI, pipeline) races a pointer flip.
    with data_generation_context() as generation:
        if data_root != _DATA_ROOT or generation == LEGACY_GENERATION:
            return compute()
        key = (data_source_cache_key(), season, season_type)
        if key in store:
            return store[key]
        result = compute()
    if keep(result):
        store[key] = result
    return result


def compute_current_through(
    season: str,
    season_type: str = "Regular Season",
    data_root: Path = _DATA_ROOT,
) -> str | None:
    """Return the latest final game_date for *season*/*season_type*, or None.

    Returns ``None`` when:
    - the games CSV does not exist
    - the manifest does not confirm completeness
    - the file has no rows with ``is_final == 1``

    Checking the manifest hashes every file it lists, so a published
    generation's answer is computed once per process.
    """
    return _published_once(
        _IMMUTABLE_CURRENT_THROUGH,
        season,
        season_type,
        data_root,
        lambda: _compute_current_through(season, season_type, data_root),
        lambda result: result is not None,
    )


def _compute_current_through(season: str, season_type: str, data_root: Path) -> str | None:
    if not _manifest_complete(season, season_type, data_root):
        return None

    safe = normalize_season_type(season_type)
    games_path = data_root / "raw" / "games" / f"{season}_{safe}.csv"
    if not data_exists(games_path):
        return None

    try:
        df = data_read_csv(games_path)
    except Exception:
        return None

    if "is_final" not in df.columns or "game_date" not in df.columns:
        return None

    final = df.loc[df["is_final"] == 1]
    if final.empty:
        return None

    dates = pd.to_datetime(final["game_date"], errors="coerce").dropna()
    if dates.empty:
        return None

    return str(dates.max().date())


def compute_current_through_for_seasons(
    seasons: list[str],
    season_type: str = "Regular Season",
    data_root: Path = _DATA_ROOT,
) -> str | None:
    """Return the latest current_through across multiple seasons, or None.

    If *any* season in the list lacks manifest confirmation, returns None
    for that season but still reports the max across those that are confirmed.
    Returns None only when no season has a determinable current_through.
    """
    if not seasons:
        return None
    latest: str | None = None
    with data_generation_context() as generation:
        unchecked = seasons
        if data_root == _DATA_ROOT and generation != LEGACY_GENERATION:
            source_key = data_source_cache_key()
            unchecked = [
                season
                for season in seasons
                if (source_key, season, season_type) not in _IMMUTABLE_CURRENT_THROUGH
            ]
        safe = normalize_season_type(season_type)
        inputs = (
            path
            for season in unchecked
            for path in (
                validation_control.manifest_path(data_root, season, season_type),
                data_root / "raw" / "games" / f"{season}_{safe}.csv",
            )
        )
        # Fetch the date rows alongside the receipts. An available CSV still
        # contributes only after the existing completeness checks pass.
        data_prefetch(path for path in inputs if data_exists(path))
        for season in seasons:
            ct = compute_current_through(season, season_type, data_root)
            if ct is not None:
                if latest is None or ct > latest:
                    latest = ct
    return latest


def season_data_available(
    season: str,
    season_type: str = "Regular Season",
    dataset: str = "player_game_stats",
    data_root: Path = _DATA_ROOT,
) -> bool:
    """Return True if the raw data file exists for this season/type/dataset."""
    safe = normalize_season_type(season_type)
    path = data_root / "raw" / dataset / f"{season}_{safe}.csv"
    return data_exists(path)


def manifest_entry(
    season: str,
    season_type: str,
    data_root: Path = _DATA_ROOT,
) -> dict | None:
    """Return the manifest row for a season/type as a dict, or None.

    A passed slice of a published generation is inspected (every manifested
    file hashed) once per process; callers get their own copy.
    """
    entry = _published_once(
        _IMMUTABLE_MANIFEST_ENTRIES,
        season,
        season_type,
        data_root,
        lambda: _manifest_entry(season, season_type, data_root),
        lambda result: result is not None and result["validation_state"] == "passed",
    )
    return copy.deepcopy(entry)


def _served_slice_validation(season: str, season_type: str, data_root: Path) -> dict | None:
    """The checked validation document of a served current-season slice, if any."""
    if data_root != _DATA_ROOT:
        return None
    from nbatools.data.qualified_slices import served_slices

    receipt = served_slices().get((season, season_type))
    return None if receipt is None else receipt["validation"]


def _manifest_entry(season: str, season_type: str, data_root: Path) -> dict | None:
    versioned_path = validation_control.manifest_path(data_root, season, season_type)
    served = _served_slice_validation(season, season_type, data_root)
    if served is not None or data_exists(versioned_path):
        if served is not None:
            # Its receipt and every file hash were checked when it was loaded.
            inspection = {
                "validation_state": served["validation_state"],
                "generation_id": served.get("generation_id"),
                "errors": list(served.get("validation_errors") or ()),
                "manifest": served,
            }
        else:
            inspection = validation_control.inspect_slice_manifest(
                season, season_type, data_root=data_root
            )
        document = inspection.get("manifest") or {}
        records = document.get("datasets") or []
        validation_passed = inspection["validation_state"] == "passed"
        raw_required = [r for r in records if r.get("required") and r.get("layer") == "raw"]
        processed_required = [
            r for r in records if r.get("required") and r.get("layer") == "processed"
        ]
        return {
            "season": season,
            "season_type": season_type,
            "raw_complete": validation_passed
            and bool(raw_required)
            and all(r.get("validation", {}).get("state") == "passed" for r in raw_required),
            "processed_complete": validation_passed
            and bool(processed_required)
            and all(r.get("validation", {}).get("state") == "passed" for r in processed_required),
            "loaded_at": str(document.get("generated_at", "")),
            "validation_state": inspection["validation_state"],
            "generation_id": inspection.get("generation_id"),
            "validation_errors": inspection.get("errors", []),
        }

    manifest_path = data_root / "metadata" / "backfill_manifest.csv"
    if not data_exists(manifest_path):
        return None
    try:
        df = data_read_csv(manifest_path)
    except Exception:
        return None
    mask = (df["season"] == season) & (df["season_type"] == season_type)
    rows = df.loc[mask]
    if rows.empty:
        return None
    row = rows.iloc[0]
    return {
        "season": season,
        "season_type": season_type,
        "raw_complete": bool(row.get("raw_complete") == 1),
        "processed_complete": bool(row.get("processed_complete") == 1),
        "loaded_at": str(row.get("loaded_at", "")),
        "validation_state": "legacy_unverified",
        "generation_id": None,
        "validation_errors": ["versioned dataset manifest missing"],
    }


def freshness_report(
    seasons: list[str],
    season_type: str = "Regular Season",
    data_root: Path = _DATA_ROOT,
) -> dict:
    """Build a freshness report across seasons.

    Returns a dict with per-season current_through, manifest status,
    and an overall current_through (the latest across all confirmed seasons).
    """
    entries = []
    overall_ct: str | None = None

    for season in seasons:
        ct = compute_current_through(season, season_type, data_root)
        entry = manifest_entry(season, season_type, data_root)
        entries.append(
            {
                "season": season,
                "season_type": season_type,
                "current_through": ct,
                "manifest": entry,
            }
        )
        if ct is not None:
            if overall_ct is None or ct > overall_ct:
                overall_ct = ct

    return {
        "overall_current_through": overall_ct,
        "season_type": season_type,
        "seasons": entries,
    }


# ---------------------------------------------------------------------------
# Refresh log — lightweight file-based record of last refresh outcome
# ---------------------------------------------------------------------------

_REFRESH_LOG_FILENAME = "last_refresh.json"


def _refresh_log_path(data_root: Path = _DATA_ROOT) -> Path:
    return data_root / "metadata" / _REFRESH_LOG_FILENAME


def write_refresh_log(
    success: bool,
    timestamp: str,
    *,
    error: str | None = None,
    data_root: Path = _DATA_ROOT,
) -> None:
    """Persist last-refresh outcome to a small JSON file."""
    import json

    path = _refresh_log_path(data_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"success": success, "timestamp": timestamp, "error": error}
    path.write_text(json.dumps(payload, indent=2) + "\n")


def read_refresh_log(data_root: Path = _DATA_ROOT) -> dict | None:
    """Read last-refresh log, or None if unavailable."""
    import json

    path = _refresh_log_path(data_root)
    if not data_exists(path):
        return None
    try:
        return json.loads(data_read_text(path))
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Structured freshness report (API-oriented)
# ---------------------------------------------------------------------------


@data_generation_context()
def build_freshness_info(
    seasons: list[str] | None = None,
    season_type: str = "Regular Season",
    data_root: Path = _DATA_ROOT,
    reference_date: date | None = None,
) -> FreshnessInfo:
    """Build a structured ``FreshnessInfo`` for the API/UI.

    If *seasons* is None, defaults to the latest regular season. The season
    selection, slices and refresh log come from the same pinned generation.
    """
    from datetime import datetime

    from nbatools.data.seasons import default_end_season

    public_current = seasons is None and reference_date is None
    if seasons is None:
        seasons = [default_end_season("Regular Season")]

    season_details: list[SeasonFreshness] = []
    overall_ct: str | None = None

    def _row(season: str, stype: str) -> SeasonFreshness:
        ct = compute_current_through(season, stype, data_root)
        entry = manifest_entry(season, stype, data_root)
        raw_ok = bool(entry and entry.get("raw_complete"))
        proc_ok = bool(entry and entry.get("processed_complete"))
        validation_state = str(entry.get("validation_state", "unknown")) if entry else "unknown"
        if validation_state == "failed":
            status = FreshnessStatus.FAILED
        else:
            status = classify_freshness(
                ct,
                raw_ok and proc_ok and validation_state == "passed",
                reference_date=reference_date,
            )
        return SeasonFreshness(
            season=season,
            season_type=stype,
            status=status,
            current_through=ct,
            raw_complete=raw_ok,
            processed_complete=proc_ok,
            loaded_at=entry.get("loaded_at") if entry else None,
            validation_state=validation_state,
            generation_id=entry.get("generation_id") if entry else None,
            validation_errors=list(entry.get("validation_errors", [])) if entry else [],
        )

    for season in seasons:
        detail = _row(season, season_type)
        season_details.append(detail)
        if detail.current_through is not None:
            if overall_ct is None or detail.current_through > overall_ct:
                overall_ct = detail.current_through

        # Additively surface playoff freshness alongside the regular-season
        # report when playoff data for the same season has been loaded.
        if season_type == "Regular Season" and season_data_available(
            season, "Playoffs", data_root=data_root
        ):
            po_detail = _row(season, "Playoffs")
            season_details.append(po_detail)
            if po_detail.current_through is not None:
                if overall_ct is None or po_detail.current_through > overall_ct:
                    overall_ct = po_detail.current_through

    # Overall status: worst of season statuses
    if any(s.status == FreshnessStatus.FAILED for s in season_details):
        overall = FreshnessStatus.FAILED
    elif any(s.status == FreshnessStatus.UNKNOWN for s in season_details):
        overall = FreshnessStatus.UNKNOWN
    elif any(s.status == FreshnessStatus.STALE for s in season_details):
        overall = FreshnessStatus.STALE
    else:
        overall = FreshnessStatus.FRESH

    checked_at = datetime.now().isoformat(timespec="seconds")
    generation = lag_hours = missing = None
    if public_current and current_data_generation() != LEGACY_GENERATION:
        from nbatools.operations.readiness import build_readiness_info

        readiness = build_readiness_info(data_root=data_root)
        checked_at = readiness.checked_at
        generation = readiness.active_generation
        lag_hours = readiness.max_active_lag_hours
        if readiness.slices:
            active = readiness.slices[-1]
            if active.trusted and active.missing_due_game_ids is not None:
                missing = list(active.missing_due_game_ids)
        blockers = {blocker.code for blocker in readiness.blockers}
        if "last_refresh_failed" in blockers or overall is FreshnessStatus.FAILED:
            overall = FreshnessStatus.FAILED
        elif blockers & {"active_season_lag", "new_season_not_loaded"}:
            overall = FreshnessStatus.STALE
        elif blockers:
            overall = FreshnessStatus.UNKNOWN
        else:
            overall = FreshnessStatus.FRESH
        if season_details:
            # The badge and the newest served slice describe the same current status.
            latest = max(season_details, key=lambda row: row.current_through or "")
            latest.status = overall

    # Incorporate refresh log
    log = read_refresh_log(data_root)
    last_ok: bool | None = None
    last_at: str | None = None
    last_err: str | None = None
    # Old snapshots may carry an unrelated successful legacy refresh record.
    # Never hide a failure, or present a success from before the served games.
    if (
        generation
        and overall_ct
        and log
        and log.get("success") is True
        and str(log.get("timestamp") or "")[:10] < overall_ct
    ):
        log = None
    if log:
        last_ok = log.get("success")
        last_at = log.get("timestamp")
        last_err = log.get("error")
        # If last refresh failed, override overall to FAILED
        if last_ok is False:
            overall = FreshnessStatus.FAILED

    return FreshnessInfo(
        status=overall,
        current_through=overall_ct,
        checked_at=checked_at,
        seasons=season_details,
        last_refresh_ok=last_ok,
        last_refresh_at=last_at,
        last_refresh_error=last_err,
        active_generation=generation,
        max_active_lag_hours=lag_hours,
        missing_due_game_ids=missing,
    )
