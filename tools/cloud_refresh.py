"""Manual isolated freshness preparation; never uploads, publishes or prunes.

Default planning is offline. Execution requires an authenticated cloud backup,
uses existing acquisition/orchestration unchanged, and retains the input archive
on every failure. Production authorization and scheduling are separate.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pandas as pd
import requests

from nbatools.data.generation_manifest import MANIFEST_PATH, plan_object_reuse
from nbatools.operations.readiness import MAX_ACTIVE_LAG_HOURS
from nbatools.pipeline.game_identity import build_canonical_game_identity
from nbatools.pipeline.generation_publication import (
    _build_staged_generation,
    validate_staged_generation,
)
from nbatools.pipeline.generation_refresh import changed_data_files
from nbatools.pipeline.official_schedule import (
    normalize_official_schedule,
    official_final_rows,
)
from nbatools.pipeline.orchestrator import current_refresh_season, refresh_season
from tools.cloud_backup import restore_backup
from tools.readiness_refresh import (
    KIND,
    SEASON,
    SourceCache,
    _install_immutable,
    _json,
    _write,
    discover_mirror,
    due_population,
    git_blob,
    mirror_delta,
    stage_mirror,
)

ROOT = Path(__file__).resolve().parents[1]

CORE_BOX_SCORE_COLUMNS = (
    "MIN",
    "PTS",
    "FGM",
    "FGA",
    "FG3M",
    "FG3A",
    "FTM",
    "FTA",
    "OREB",
    "DREB",
    "REB",
    "AST",
    "STL",
    "BLK",
    "TOV",
    "PF",
    "PLUS_MINUS",
)


@dataclass(frozen=True)
class RetainedSchedule:
    cache: Path
    revision: str
    blob: str
    finder_blob: str | None = None
    player_logs_blob: str | None = None


def _retained_cache(selection):
    if not (selection.cache / "ledger.json").is_file():
        raise ValueError("Retained schedule cache ledger is missing")
    cache = SourceCache(selection.cache)
    cache.require_transport_unblocked()
    return cache


def _read_retained_original(cache, revision, blob, path):
    if not all(re.fullmatch(r"[a-f0-9]{40}", pin) for pin in (revision, blob)):
        raise ValueError("Retained source needs the exact reviewed archive revision and blob")
    record = cache.mirror_record(path=path, blob=blob, revision=revision)
    if record is None:
        raise ValueError("Retained source does not bind the selected archive revision and path")
    raw = cache.read(record)
    if git_blob(raw) != blob:
        raise ValueError("Retained original differs from the selected archive blob")
    return raw, {"path": path, "revision": revision, "blob": blob, "sha256": record["sha256"]}


def _validate_schedule_clock(schedule, source_time):
    tipoffs = pd.to_datetime(schedule["game_datetime"], format="ISO8601", utc=True)
    if (schedule["status"].eq("Final") & tipoffs.ge(source_time)).any():
        raise ValueError(
            "Retained schedule source time does not follow every reported final's tipoff"
        )
    if (schedule["status"].eq("In Progress") & tipoffs.gt(source_time)).any():
        raise ValueError("Retained schedule source time precedes a reported in-progress tipoff")


def _read_retained_schedule(selection, season, *, cache=None, checked_at=None):
    if cache is None:
        cache = _retained_cache(selection)
    path = f"nba_stats/json/scheduleleaguev2/{int(season[:4]) + 1}.json"
    raw, evidence = _read_retained_original(cache, selection.revision, selection.blob, path)
    source_time = datetime.fromisoformat(json.loads(raw)["meta"]["time"])
    checked_at = checked_at or datetime.now(UTC)
    if checked_at.tzinfo is None or source_time.tzinfo is None or source_time > checked_at:
        raise ValueError("Retained schedule source as-of time is invalid")
    schedule = normalize_official_schedule(raw, season)
    _validate_schedule_clock(schedule, source_time)
    return raw, {
        **evidence,
        "source_as_of": source_time.astimezone(UTC).isoformat(),
        "checked_at": checked_at.isoformat(),
        "scheduled_rows": len(schedule),
        "reported_finals": int(schedule["status"].eq("Final").sum()),
    }


def _retained_core_frames(season, finder, player_logs):
    from tools.season_rollover_source_stats import _scoped, _table

    finder, player_logs = json.loads(finder), json.loads(player_logs)
    unfiltered = dict(LeagueID="00", SeasonType="Regular Season", DateFrom="", DateTo="")
    _scoped(
        finder,
        dict(**unfiltered, Season=season, PlayerOrTeam="T", TeamID="0", GameID="0000000000"),
    )
    _scoped(
        player_logs,
        dict(
            **unfiltered,
            SeasonYear=season,
            TeamID=0,
            PlayerID=0,
            MeasureType="Base",
            PerMode="Totals",
        ),
    )
    return (
        _table(finder, "LeagueGameFinderResults"),
        _table(player_logs, "PlayerGameLogs"),
    )


def _inspect_mirror_core(cache, inventory, *, checked_at=None):
    selected_revision = inventory["revision"]
    (schedule,) = inventory["entries"]["scheduleleaguev2"]
    (finder,) = inventory["entries"]["leaguegamefinder"]
    (player_logs,) = inventory["entries"]["playergamelogs"]
    selection = RetainedSchedule(
        cache.root, selected_revision, schedule["sha"], finder["sha"], player_logs["sha"]
    )
    schedule_raw, schedule_proof = _read_retained_schedule(
        selection, SEASON, cache=cache, checked_at=checked_at
    )
    finder_raw, finder_proof = _read_retained_original(
        cache, selected_revision, finder["sha"], finder["path"]
    )
    player_raw, player_proof = _read_retained_original(
        cache, selected_revision, player_logs["sha"], player_logs["path"]
    )
    teams, players = _retained_core_frames(SEASON, finder_raw, player_raw)
    if (
        teams.empty
        or players.empty
        or teams.duplicated(["GAME_ID", "TEAM_ID"]).any()
        or players.duplicated(["GAME_ID", "TEAM_ID", "PLAYER_ID"]).any()
    ):
        raise ValueError("Empty or duplicate core source identities")
    canonical = build_canonical_game_identity(
        teams.rename(
            columns={
                "GAME_ID": "game_id",
                "GAME_DATE": "game_date",
                "TEAM_ID": "team_id",
                "TEAM_ABBREVIATION": "team_abbr",
                "TEAM_NAME": "team_name",
                "MATCHUP": "matchup",
                "WL": "wl",
            }
        )
    ).assign(is_final=1)
    normalized_schedule = normalize_official_schedule(schedule_raw, SEASON)
    checked = datetime.fromisoformat(schedule_proof["checked_at"])
    observed = due_population(normalized_schedule, canonical, checked)
    final = official_final_rows(normalized_schedule)
    scheduled_sides = {
        str(row.game_id).zfill(10): {row.source_home_team_id, row.source_away_team_id}
        for row in final.itertuples(index=False)
    }
    team_sides = teams.groupby("GAME_ID")["TEAM_ID"].agg(set).to_dict()
    player_sides = players.groupby("GAME_ID")["TEAM_ID"].agg(set).to_dict()
    missing_sides = [
        game
        for game in observed["due_game_ids"]
        if game not in scheduled_sides
        or scheduled_sides[game] != team_sides.get(game)
        or scheduled_sides[game] != player_sides.get(game)
    ]
    source_age_seconds = (
        checked - datetime.fromisoformat(schedule_proof["source_as_of"])
    ).total_seconds()
    report = dict(
        state="core_observed",
        selection=asdict(selection) | {"cache": str(selection.cache)},
        sources={
            "schedule": schedule_proof,
            "finder": finder_proof,
            "player_logs": player_proof,
        },
        games_due=observed,
        missing_team_or_player_sides=missing_sides,
        team_rows=len(teams),
        player_rows=len(players),
        schedule_age_seconds=source_age_seconds,
        schedule_within_freshness_target=source_age_seconds <= MAX_ACTIVE_LAG_HOURS * 3600,
    )
    return report, normalized_schedule, canonical, teams, players


def acquire_mirror_core(
    cache_dir, work, *, revision=None, core_only=False, checked_at=None, current=False, daily=None
):
    """Stage exactly the scheduled core sources and record their independent freshness."""
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=False)
    result = {
        "state": "failed",
        "season": SEASON,
        "season_type": KIND,
        "production_writes": 0,
    }
    try:
        cache = SourceCache(cache_dir, daily=daily)
        cache.require_transport_unblocked()
        options = {"current": True} if current else {"core_only": core_only}
        inventory = discover_mirror(revision, cache=cache, **options)
        inventory_path = work / "inventory.json"
        _write(inventory_path, inventory)
        result["inventory_sha256"] = sha256(inventory_path.read_bytes()).hexdigest()
        selected_revision = inventory["revision"]
        delta = mirror_delta(cache, inventory, [], core_only=True)
        _write(work / "core-plan.json", delta)
        acquisition = stage_mirror(cache, delta)
        result["acquisition"] = acquisition
        result["mirror_revision"] = selected_revision
        if acquisition["state"] != "transport_staged_not_qualified":
            raise ValueError("Core transport ended before every planned source was staged")

        inspection, schedule, games, _, _ = _inspect_mirror_core(
            cache, inventory, checked_at=checked_at
        )
        schedule.to_csv(work / "schedule.csv", index=False)
        games.to_csv(work / "games.csv", index=False)
        result.update(inspection)
    except Exception as error:
        result["error_type"] = type(error).__name__
        if daily and isinstance(error, requests.RequestException):
            result["http_status"] = getattr(error.response, "status_code", None)
            result["error"] = "Daily archive read failed"
        else:
            result["error"] = str(error)
    finally:
        _write(work / "core-observation.json", result)
    return result


def compare_mirror_core(cache_dir, previous_work, current_work):
    """Compare exact retained versions of the whole-game counts and minutes offline."""
    cache = SourceCache(cache_dir)
    cache.require_transport_unblocked()

    def reopen(work):
        inventory_raw = (work / "inventory.json").read_bytes()
        inventory = json.loads(inventory_raw)
        receipt = json.loads((work / "core-observation.json").read_bytes())
        checked_at = datetime.fromisoformat(receipt["games_due"]["checked_at"])
        if (
            receipt["state"] != "core_observed"
            or receipt["mirror_revision"] != inventory["revision"]
            or receipt["inventory_sha256"] != sha256(inventory_raw).hexdigest()
            or checked_at.tzinfo is None
            or checked_at > datetime.now(UTC)
        ):
            raise ValueError("An exact, completed core observation is required")
        observed, _, _, teams, players = _inspect_mirror_core(
            cache, inventory, checked_at=checked_at
        )
        if (
            any(
                observed[name] != receipt[name]
                for name in ("sources", "games_due", "missing_team_or_player_sides")
            )
            or observed["missing_team_or_player_sides"]
            or observed["games_due"]["missing_due_game_ids"]
        ):
            raise ValueError("Core observation differs from a complete retained source replay")
        committed_at = datetime.fromisoformat(inventory["revision_committed_at"])
        if committed_at.tzinfo is None or committed_at > checked_at:
            raise ValueError("Invalid core archive commit time")
        return observed, teams, players, committed_at

    previous, old_teams, old_players, old_commit = reopen(previous_work)
    current, new_teams, new_players, new_commit = reopen(current_work)
    old_schedule, new_schedule = (doc["sources"]["schedule"] for doc in (previous, current))
    if new_commit < old_commit or any(
        datetime.fromisoformat(new_schedule[key]) < datetime.fromisoformat(old_schedule[key])
        for key in ("checked_at", "source_as_of")
    ):
        raise ValueError("Core revisions are out of order")

    result = {}
    for family, before, after, keys in (
        ("team", old_teams, new_teams, ["GAME_ID", "TEAM_ID"]),
        ("player", old_players, new_players, ["GAME_ID", "TEAM_ID", "PLAYER_ID"]),
    ):
        prior = before.set_index(keys)[list(CORE_BOX_SCORE_COLUMNS)]
        updated = after.set_index(keys)[list(CORE_BOX_SCORE_COLUMNS)]
        shared = prior.index.intersection(updated.index).sort_values()
        changes = prior.loc[shared].compare(updated.loc[shared], result_names=("prior", "current"))
        corrections = [
            dict(
                zip(keys, key, strict=True),
                fields=json.loads(
                    cells.unstack().dropna(how="all").to_json(orient="index", double_precision=15)
                ),
            )
            for key, cells in changes.iterrows()
        ]
        removed = prior.index.difference(updated.index).sort_values().tolist()
        result[family] = {
            "retained_keys": len(shared),
            "added_keys": len(updated.index.difference(prior.index)),
            "removed_keys": [dict(zip(keys, key, strict=True)) for key in removed],
            "changed_prior_rows": corrections,
        }
    return {
        "prior_sources": previous["sources"],
        "current_sources": current["sources"],
        "comparison": result,
        "reconciliation_required": any(
            row["removed_keys"] or row["changed_prior_rows"] for row in result.values()
        ),
        "production_writes": 0,
    }


def mirror_supplement_plan(cache_dir, core_work, previous_inventory, retained_roles, role_evidence):
    """Plan ancillary inputs and identify role rows with unchanged source and player keys."""
    work = Path(core_work)
    inventory_raw = (work / "inventory.json").read_bytes()
    inventory = json.loads(inventory_raw)
    previous_raw = Path(previous_inventory).read_bytes()
    previous = json.loads(previous_raw)
    evidence_raw = Path(role_evidence).read_bytes()
    evidence = json.loads(evidence_raw)
    role_raw = Path(retained_roles).read_bytes()
    if (
        evidence.get("qualification") != "verified_player_starter_roles"
        or evidence.get("season") != SEASON
        or evidence.get("season_type") != KIND
        or evidence.get("mirror_revision") != previous["revision"]
        or evidence.get("mirror_inventory_sha256") != sha256(previous_raw).hexdigest()
        or evidence.get("starter_roles_sha256") != sha256(role_raw).hexdigest()
    ):
        raise ValueError("Prior inventory and role inputs differ from verified evidence")
    verified_game_ids = evidence["verified_game_ids"]
    if len(verified_game_ids) != len(set(verified_game_ids)) or not all(
        re.fullmatch(r"00226\d{5}", game) for game in verified_game_ids
    ):
        raise ValueError("Verified starter-role game identities are invalid")
    result = json.loads((work / "core-observation.json").read_bytes())
    revision = inventory["revision"]
    if (
        result["state"] != "core_observed"
        or result["mirror_revision"] != revision
        or result["inventory_sha256"] != sha256(inventory_raw).hexdigest()
        or result["missing_team_or_player_sides"]
        or result["games_due"]["missing_due_game_ids"]
        or not re.fullmatch(r"[0-9a-f]{40}", previous["revision"])
    ):
        raise ValueError("A complete pinned core and prior mirror inventory are required")
    families = (
        "commonteamroster",
        "leaguedashplayerstats",
        "leaguedashteamstats",
        "leaguestandingsv3",
        "boxscoretraditionalv3",
    )
    if not set(families).issubset(inventory["entries"]):
        raise ValueError(
            "Supplement planning requires an inventory from mirror-core without --core-only"
        )

    cache = SourceCache(cache_dir)
    cache.require_transport_unblocked()
    recorded_at = datetime.fromisoformat(result["games_due"]["checked_at"])
    if recorded_at.tzinfo is None or recorded_at > datetime.now(UTC):
        raise ValueError("Invalid core observation cutoff")
    inspected, _, _, _, players = _inspect_mirror_core(cache, inventory, checked_at=recorded_at)
    for name in ("sources", "games_due", "missing_team_or_player_sides"):
        if inspected[name] != result[name]:
            raise ValueError("Core observation differs from exact retained source replay")
    due = set(inspected["games_due"]["due_game_ids"])
    current_players = {
        game: set(rows[["TEAM_ID", "PLAYER_ID"]].itertuples(index=False, name=None))
        for game, rows in players.loc[players["GAME_ID"].isin(due)].groupby("GAME_ID")
    }
    if set(current_players) != due:
        raise ValueError("Retained player log does not cover the observed due population")

    roles = pd.read_csv(BytesIO(role_raw), dtype={"game_id": str})
    if not roles["season"].eq(SEASON).all() or not roles["season_type"].eq(KIND).all():
        raise ValueError("Retained starter roles belong to a different season or population")
    roles["game_id"] = roles["game_id"].str.zfill(10)
    prior_roles = {}
    candidates = due.intersection(verified_game_ids)
    for game, rows in roles.loc[roles["game_id"].isin(candidates)].groupby("game_id"):
        if (
            rows["role_source_trusted"].eq(1).all()
            and rows["starter_flag"].isin([0, 1]).all()
            and not rows.duplicated("player_id").any()
            and len(rows.groupby("team_id")) == 2
            and rows.groupby("team_id")["starter_flag"].sum().eq(5).all()
        ):
            prior_roles[game] = set(
                rows[["team_id", "player_id"]].itertuples(index=False, name=None)
            )

    def indexed_roles(document):
        rows = document["entries"]["boxscoretraditionalv3"]
        by_game = {Path(row["path"]).stem: row["sha"] for row in rows}
        if len(by_game) != len(rows) or any(
            not re.fullmatch(
                r"nba_stats/json/boxscoretraditionalv3/2027/00226\d{5}\.json", row["path"]
            )
            or not re.fullmatch(r"[0-9a-f]{40}", row["sha"])
            for row in rows
        ):
            raise ValueError("Invalid or duplicate Traditional source inventory")
        return by_game

    current_index = indexed_roles(inventory)
    previous_index = indexed_roles(previous)
    indexed_due = due.intersection(current_index)
    matched_roles = {
        game
        for game in indexed_due
        if game in previous_index
        and previous_index[game] == current_index[game]
        and prior_roles.get(game) == current_players[game]
    }
    selected = {**inventory, "entries": {name: inventory["entries"][name] for name in families}}
    return {
        "mirror": mirror_delta(cache, selected, indexed_due - matched_roles),
        "role_rows_reusable_pending_validation": sorted(matched_roles),
        "role_inputs_missing_from_mirror": sorted(due - indexed_due),
        "previous_inventory_sha256": sha256(previous_raw).hexdigest(),
        "retained_role_input_sha256": sha256(role_raw).hexdigest(),
        "retained_role_evidence_sha256": sha256(evidence_raw).hexdigest(),
        "production_writes": 0,
    }


def plan(season=None):
    season = season or current_refresh_season()
    if (
        not re.fullmatch(r"20[0-9]{2}-[0-9]{2}", season)
        or int(season[5:]) != (int(season[:4]) + 1) % 100
    ):
        raise ValueError("Invalid bounded NBA season")
    result = refresh_season(season, "Regular Season", dry_run=True)
    return {
        "season": season,
        "season_type": "Regular Season",
        "stages": [stage.name for stage in result.stages],
        "automatic_refresh": False,
        "production_publication": False,
        "required_route": "NBA Stats core pipelines; participation alternatives are narrower",
        "readiness": "plan-only; acquisition and validation required before candidate preparation",
    }


def prepare(archive, receipt, work, *, season=None, timeout=150, schedule=None):
    configuration = plan(season)
    if not 1 <= timeout <= 600:
        raise ValueError("Manual acquisition timeout must be between 1 and 600 seconds")
    work = Path(work).resolve()
    if work.exists():
        raise ValueError("Refresh work directory must not exist")
    work.mkdir(parents=True)
    outcome = {
        **configuration,
        "base_generation": None,
        "base_manifest_sha256": None,
        "production_writes": 0,
        "state": "failed",
        "candidate": None,
    }
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("R2_")
        and key not in {"NBATOOLS_DATA_GENERATION", "GH_TOKEN", "GITHUB_TOKEN"}
    }
    env.update(
        DATA_SOURCE="local",
        NBATOOLS_DATA_ROOT=str(work),
        PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))),
    )
    # Fresh interpreter/CWD: old modules must not retain a production data root.
    script = """import json, sys
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from nbatools.pipeline.orchestrator import refresh_season
from tools.cloud_refresh import _retained_core_frames
def retained(offset, label):
    raw = Path(sys.argv[offset]).read_bytes()
    if sha256(raw).hexdigest() != sys.argv[offset + 1]:
        raise ValueError(f'Retained {label} body changed before the refresh process')
    return raw
sources = {}
if len(sys.argv) > 2:
    sources['official_schedule_original'] = retained(2, 'schedule')
if len(sys.argv) > 4:
    sources['retained_core_frames'] = _retained_core_frames(
        sys.argv[1], retained(4, 'team Finder'), retained(6, 'player logs')
    )
result = refresh_season(sys.argv[1], 'Regular Season', allow_no_data_skip=False, **sources)
Path('pipeline-result.json').write_text(json.dumps(asdict(result), default=str))
"""
    failure_stage = "Restore or preparation failed; no validated candidate prepared"
    try:
        args = [sys.executable, "-c", script, configuration["season"]]
        if schedule is not None:
            failure_stage = "Retained schedule verification failed before acquisition"
            cache = _retained_cache(schedule)
            raw, schedule_evidence = _read_retained_schedule(
                schedule, configuration["season"], cache=cache
            )
            original = work / "retained-schedule-original.json"
            original.write_bytes(raw)
            outcome["retained_schedule"] = schedule_evidence
            args.extend((str(original), schedule_evidence["sha256"]))
            core_pins = (schedule.finder_blob, schedule.player_logs_blob)
            if any(pin is not None for pin in core_pins):
                failure_stage = "Retained core verification failed before acquisition"
                if None in core_pins:
                    raise ValueError("Both team Finder and player logs must have exact pins")
                year = int(configuration["season"][:4]) + 1
                retained_core = {}
                for label, path, blob in (
                    (
                        "finder",
                        f"leaguegamefinder/{year}/regular-season.json",
                        schedule.finder_blob,
                    ),
                    (
                        "player_logs",
                        f"playergamelogs/{year}/regular-season_base_totals.json",
                        schedule.player_logs_blob,
                    ),
                ):
                    raw, source = _read_retained_original(
                        cache, schedule.revision, blob, "nba_stats/json/" + path
                    )
                    original = work / f"retained-{label}-original.json"
                    original.write_bytes(raw)
                    args.extend((str(original), source["sha256"]))
                    retained_core[label] = source
                outcome["retained_core"] = retained_core
            failure_stage = "Restore or preparation failed; no validated candidate prepared"
        backup_receipt = json.loads(Path(receipt).read_text())
        outcome.update(
            base_generation=backup_receipt["generation_id"],
            base_manifest_sha256=backup_receipt["manifest_sha256"],
        )
        data = work / "data"
        restore_backup(archive, backup_receipt, data)
        base_manifest = json.loads((data / MANIFEST_PATH).read_bytes())
        result = subprocess.run(
            args,
            cwd=work,
            env=env,
            timeout=timeout,
            capture_output=True,
        )
        evidence = work / "pipeline-result.json"
        if result.returncode or not evidence.is_file():
            outcome["failure"] = "Pipeline process failed without a complete stage receipt"
        else:
            pipeline = json.loads(evidence.read_text())
            stages = pipeline.get("stages", [])
            # Never mistake a dry run, skipped future season or partial stage set
            # for a successfully refreshed season.
            complete = [s.get("name") for s in stages] == configuration["stages"] and all(
                s.get("status") == "success" for s in stages
            )
            outcome["stages"] = [
                {
                    "name": s.get("name"),
                    "status": s.get("status"),
                    "duration_ms": s.get("duration_ms"),
                }
                for s in stages
            ]
            if not complete:
                outcome["failure"] = (
                    "Acquisition/build/receipt stages incomplete; no candidate prepared"
                )
            else:
                outcome.update(
                    current_through=pipeline.get("current_through"),
                    changed_data_files=changed_data_files(data, base_manifest),
                )
                if not outcome["changed_data_files"]:
                    outcome["state"] = "unchanged_no_writes"
                else:
                    candidate = "manual-refresh-" + datetime.now(UTC).strftime("%Y%m%d%H%M%S")
                    staging = work / "candidate-unvalidated"
                    _build_staged_generation(data, staging, candidate)
                    manifest = validate_staged_generation(staging, candidate)
                    reuse_manifest, footprint = plan_object_reuse(manifest, base_manifest)
                    standalone_digest = sha256((staging / MANIFEST_PATH).read_bytes()).hexdigest()
                    (work / "reuse-manifest.json").write_bytes(reuse_manifest)
                    staging.rename(work / "candidate")
                    outcome.update(
                        state="prepared_no_writes",
                        candidate=candidate,
                        files=len(manifest["files"]),
                        object_reuse={"standalone_manifest_sha256": standalone_digest, **footprint},
                    )
    except subprocess.TimeoutExpired:
        outcome["failure"] = (
            "Manual acquisition exceeded its bounded timeout; no candidate prepared"
        )
    except Exception as exc:
        # Preserve a public, credential-free failure classification even when
        # input restore or final validation fails before acquisition can finish.
        outcome["failure"] = failure_stage
        outcome["error_type"] = type(exc).__name__
    finally:
        (work / "refresh-attempt.json").write_text(json.dumps(outcome, indent=2) + "\n")
    return outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    planning = sub.add_parser("plan")
    planning.add_argument("--output", type=Path, required=True)
    planning.add_argument("--season")
    mirror = sub.add_parser("mirror-core")
    mirror.add_argument("--cache", type=Path, required=True)
    mirror.add_argument("--work", type=Path, required=True)
    mirror.add_argument("--revision")
    mirror.add_argument(
        "--core-only", action="store_true", help="Skip metadata discovery for supplemental sources"
    )
    comparison = sub.add_parser("mirror-core-compare")
    comparison.add_argument("--cache", type=Path, required=True)
    comparison.add_argument("--previous-work", type=Path, required=True)
    comparison.add_argument("--current-work", type=Path, required=True)
    comparison.add_argument("--output", type=Path, required=True)
    supplement = sub.add_parser("mirror-supplement-plan")
    supplement.add_argument("--cache", type=Path, required=True)
    supplement.add_argument("--core-work", type=Path, required=True)
    supplement.add_argument("--previous-inventory", type=Path, required=True)
    supplement.add_argument("--retained-roles", type=Path, required=True)
    supplement.add_argument("--role-evidence", type=Path, required=True)
    supplement.add_argument("--output", type=Path, required=True)
    run = sub.add_parser("run")
    run.add_argument("archive", type=Path)
    run.add_argument("receipt", type=Path)
    run.add_argument("--work", type=Path, required=True)
    run.add_argument("--season")
    run.add_argument("--timeout", type=int, default=150)
    run.add_argument("--schedule-cache", type=Path, help="Existing verified mirror cache")
    run.add_argument(
        "--schedule-revision", help="Reviewed archive commit for the retained schedule"
    )
    run.add_argument("--schedule-blob", help="Reviewed Git blob for the official schedule")
    run.add_argument("--finder-blob", help="Reviewed whole-league team Finder Git blob")
    run.add_argument("--player-logs-blob", help="Reviewed whole-league PlayerGameLogs Git blob")
    args = parser.parse_args()
    if args.command == "plan":
        args.output.write_text(json.dumps(plan(args.season), indent=2) + "\n")
        return
    if args.command == "mirror-core":
        outcome = acquire_mirror_core(
            args.cache, args.work, revision=args.revision, core_only=args.core_only
        )
        print(json.dumps(outcome, sort_keys=True))
        if outcome["state"] != "core_observed":
            raise SystemExit(1)
        return
    if args.command == "mirror-core-compare":
        comparison = compare_mirror_core(args.cache, args.previous_work, args.current_work)
        raw = _json(comparison) + b"\n"
        _install_immutable(args.output, raw)
        if args.output.is_symlink() or not args.output.is_file() or args.output.read_bytes() != raw:
            raise ValueError("Core comparison output already contains different retained bytes")
        return
    if args.command == "mirror-supplement-plan":
        outcome = mirror_supplement_plan(
            args.cache,
            args.core_work,
            args.previous_inventory,
            args.retained_roles,
            args.role_evidence,
        )
        _write(args.output, outcome)
        return
    schedule_pins = (args.schedule_cache, args.schedule_revision, args.schedule_blob)
    if any(pin is not None for pin in schedule_pins) and None in schedule_pins:
        parser.error("Supply the schedule cache, revision, and blob together")
    core_pins = (args.finder_blob, args.player_logs_blob)
    if any(pin is not None for pin in core_pins) and None in (*schedule_pins, *core_pins):
        parser.error("Supply both core blobs and all schedule pins together")
    schedule = RetainedSchedule(*schedule_pins, *core_pins) if None not in schedule_pins else None
    outcome = prepare(
        args.archive,
        args.receipt,
        args.work,
        season=args.season,
        timeout=args.timeout,
        schedule=schedule,
    )
    print(json.dumps(outcome, sort_keys=True))
    if outcome["state"] not in {"prepared_no_writes", "unchanged_no_writes"}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
