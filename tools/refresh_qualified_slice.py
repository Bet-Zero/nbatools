"""Build a local fixed-cutoff replacement from retained whole-game archive inputs."""

from __future__ import annotations

import argparse
import gzip
import json
import math
import shutil
from contextlib import chdir
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pandas as pd

from nbatools.data.generation_manifest import MANIFEST_PATH, plan_object_reuse
from nbatools.data.qualified_slices import RECEIPT, build_receipt, directory
from nbatools.data.validation.source_invariants import expected_game_terminal_states
from nbatools.operations.readiness import MAX_ACTIVE_LAG_HOURS
from nbatools.pipeline import (
    build_game_features,
    build_league_season_stats,
    build_player_game_features,
    build_schedule_context_features,
    build_team_game_features,
    pull_games,
    pull_player_game_stats,
    pull_schedule,
    pull_team_game_stats,
)
from nbatools.pipeline.official_schedule import (
    normalize_official_schedule,
    official_final_rows,
)
from tools.cloud_refresh import (
    CORE_BOX_SCORE_COLUMNS,
    _inspect_mirror_core,
    _read_retained_original,
    _validate_schedule_clock,
)
from tools.prepare_qualified_slice_package import prepare
from tools.readiness_refresh import KIND, SEASON, SourceCache, _write, due_population
from tools.season_rollover_source_stats import _scoped, _table

ALTERNATE = "https://basketball-data.billmill.org/nba/raw/stats/2027"

CORE_KEYS = {
    "games": ["game_id"],
    "team_game_stats": ["game_id", "team_id"],
    "player_game_stats": ["game_id", "team_id", "player_id"],
}
BUILDERS = {
    "team_game_features": build_team_game_features,
    "player_game_features": build_player_game_features,
    "game_features": build_game_features,
    "schedule_context_features": build_schedule_context_features,
    "league_season_stats": build_league_season_stats,
}


def _compare_prior_core(previous, current, suffix, corrections):
    """Reject any unresolved correction or loss before reusing participation."""
    for family, keys in CORE_KEYS.items():
        relative = Path("raw", family, suffix + ".csv")
        before = pd.read_csv(previous / relative).set_index(keys).sort_index()
        after = pd.read_csv(current / relative).set_index(keys).sort_index()
        if not (before.index.is_unique and after.index.is_unique):
            raise ValueError(f"Duplicate {family} keys")
        if family == "player_game_stats":
            for correction in corrections:
                key = (int(correction["game_id"]), correction["team_id"], correction["player_id"])
                if before.loc[key, "tov"] not in (correction["old"], correction["new"]):
                    raise ValueError("The immutable base differs from the reviewed scorer finding")
                before.loc[key, "tov"] = correction["new"]
        try:
            pd.testing.assert_frame_equal(
                before, after.loc[before.index], check_dtype=False, check_exact=True
            )
        except (KeyError, AssertionError) as exc:
            raise ValueError(f"Prior {family} changes need independent reconciliation") from exc


def _apply_reviewed_corrections(path, digest, players):
    """Carry reviewed, original-bound turnover corrections forward by exact player-game key."""
    if path is None and digest is None:
        return []
    if path is None or digest is None:
        raise ValueError("Reviewed correction path and SHA-256 must be paired")
    proof = path.read_bytes()
    if len(proof) > 32_768 or sha256(proof).hexdigest() != digest:
        raise ValueError("Reviewed scorer reconciliation differs")
    document = json.loads(proof)
    original_path = Path(document["original_zip"])
    if document["schema_version"] != 1 or original_path.name != str(original_path):
        raise ValueError("Invalid reviewed scorer reconciliation")
    with (path.parent / original_path).open("rb") as source:
        original = source.read(2_000_001)
    if len(original) > 2_000_000 or sha256(original).hexdigest() != document["original_sha256"]:
        raise ValueError("Original scorer evidence differs")
    applied = []
    seen = set()
    with ZipFile(BytesIO(original)) as archive:
        for row in document["player_turnovers"]:
            key = (row["game_id"], row["team_id"], row["player_id"])
            receipt = archive.getinfo(row["pdf_member"])
            if receipt.file_size > 1_500_000:
                raise ValueError("Reviewed PDF exceeds the source budget")
            pdf = archive.read(receipt)
            match = (
                players.GAME_ID.eq(key[0])
                & players.TEAM_ID.eq(key[1])
                & players.PLAYER_ID.eq(key[2])
            )
            counts = (row["old"], row["new"])
            if (
                key in seen
                or not pdf.startswith(b"%PDF-")
                or sha256(pdf).hexdigest() != row["pdf_sha256"]
                or any(type(count) is not int or count < 0 for count in counts)
                or counts[0] == counts[1]
                or match.sum() != 1
                or players.loc[match, "TOV"].iloc[0] not in counts
            ):
                raise ValueError("Reviewed player-turnover correction does not match its exact key")
            players.loc[match, "TOV"] = row["new"]
            applied.append(row)
            seen.add(key)
    return applied


def _reconcile_team_minutes(teams, players, other_teams, other_players, prior_teams, new_sides):
    """Check new sides and preserve corroborated minutes when the Finder rounds old sides."""
    team_keys = ["GAME_ID", "TEAM_ID"]
    prior_terminal = expected_game_terminal_states(prior_teams)
    prior_lengths = pd.Series(
        {
            game.zfill(10): 48 + (state.final_period - 4) * 5
            for game, state in prior_terminal.items()
        }
    )
    paired = other_teams.groupby(level="GAME_ID")["MIN"].agg(["size", "count", "nunique", "first"])
    paired = paired.reindex(teams.GAME_ID.unique())
    if not (paired["size"].eq(2) & paired["count"].eq(2) & paired["nunique"].eq(1)).all():
        raise ValueError("The two team sides disagree on the game clock")
    if not paired["first"].reindex(prior_lengths.index).eq(prior_lengths).all():
        raise ValueError("Prior game length changed and needs independent reconciliation")

    prior_minutes = prior_teams.rename(columns={"game_id": "GAME_ID", "team_id": "TEAM_ID"})
    prior_minutes = prior_minutes.set_index(team_keys)["minutes"]
    finder_minutes = teams.set_index(team_keys)["MIN"]
    retained = finder_minutes.reindex(prior_minutes.index)
    changed = retained[retained.notna() & retained.ne(prior_minutes)].index
    sides = new_sides.union(changed)
    totals = players.groupby(team_keys)["MIN"].sum().reindex(sides)
    alternate_totals = other_players.groupby(team_keys)["MIN"].sum().reindex(sides)
    elapsed = other_teams["MIN"].reindex(sides)
    adjustments = []
    for game_team, finder in finder_minutes.reindex(sides).items():
        game, team = game_team
        clock = float(elapsed.loc[game_team])
        exact = clock * 5
        if (
            not math.isfinite(clock)
            or clock < 48
            or (clock - 48) % 5
            or not math.isclose(totals.loc[game_team] * 60, exact * 60, rel_tol=0, abs_tol=0.01)
            or not math.isclose(
                alternate_totals.loc[game_team] * 60, exact * 60, rel_tol=0, abs_tol=0.01
            )
        ):
            raise ValueError("Team minutes do not reconcile to both player logs and the game clock")
        if game_team in changed and prior_minutes.loc[game_team] != exact:
            raise ValueError("Prior team minutes changed and need independent reconciliation")
        if finder != exact:
            adjustments.append(
                {
                    "game_id": game,
                    "team_id": team,
                    "finder_player_minutes": finder,
                    "corroborated_player_minutes": exact,
                }
            )
        teams.loc[teams.GAME_ID.eq(game) & teams.TEAM_ID.eq(team), "MIN"] = int(exact)
    return adjustments


def _corroborate_new_games(evidence, finals, teams, players, new_game_ids, now, prior_teams):
    sources = {
        "schedule": ("alternate-renewed", "schedule"),
        "team": ("alternate-team-base", "team_game_logs_base"),
        "player": ("alternate-player-base", "player_game_logs_base"),
    }
    boundary = {}
    originals = {}
    schedule_raw = b""
    for name, (local, upstream) in sources.items():
        path = evidence / f"{local}.json.gz"
        with path.open("rb") as source:
            compressed = source.read(1_000_001)
        if len(compressed) > 1_000_000:
            raise ValueError("Alternate original exceeds the compressed input budget")
        with gzip.GzipFile(fileobj=BytesIO(compressed)) as source:
            raw = source.read(8_000_001)
        if len(raw) > 8_000_000:
            raise ValueError("Alternate original exceeds the expanded input budget")
        originals[name] = json.loads(raw)
        if name == "schedule":
            schedule_raw = raw
        headers = (evidence / f"{local}.headers").read_text().strip().split("\n\n")[-1].splitlines()
        if not headers or headers[0].split()[1] != "200":
            raise ValueError("Alternate original requires the retained successful response")
        values = dict(line.split(": ", 1) for line in headers[1:] if ": " in line)
        observed = parsedate_to_datetime(values["date"])
        if observed > now or int(values["content-length"]) != len(compressed):
            raise ValueError("Alternate response time or length differs")
        boundary[name] = {
            "url": f"{ALTERNATE}/{upstream}.json.gz",
            "sha256": sha256(compressed).hexdigest(),
            "observed_at": observed.isoformat(),
        }
    alternate_schedule = originals["schedule"]
    source_time = datetime.fromisoformat(alternate_schedule["meta"]["time"])
    if source_time.tzinfo is None or source_time > datetime.fromisoformat(
        boundary["schedule"]["observed_at"]
    ):
        raise ValueError("Alternate schedule has an invalid source clock")
    alternate = normalize_official_schedule(schedule_raw, SEASON)
    _validate_schedule_clock(alternate, source_time)
    alt_finals = official_final_rows(alternate)
    schedule_keys = [
        "game_id",
        "game_date",
        "game_datetime",
        "source_home_team_id",
        "source_away_team_id",
        "home_score",
        "away_score",
    ]
    try:
        pd.testing.assert_frame_equal(
            finals[schedule_keys].sort_values("game_id").reset_index(drop=True),
            alt_finals[schedule_keys].sort_values("game_id").reset_index(drop=True),
        )
    except AssertionError as exc:
        raise ValueError("The archives disagree on the final-game schedule") from exc

    team_keys = ["GAME_ID", "TEAM_ID"]
    proposed = teams[teams.GAME_ID.isin(new_game_ids)].set_index(team_keys).sort_index()
    played = players[players.GAME_ID.isin(new_game_ids)]
    retained = {}
    for family in ("team", "player"):
        document = originals[family]
        _scoped(
            document,
            {
                "LeagueID": "00",
                "SeasonYear": SEASON,
                "PerMode": "Totals",
                "MeasureType": "Base",
            },
        )
        rows = _table(document, f"{family.title()}GameLogs")
        rows = rows[rows.GAME_ID.str.startswith(f"002{SEASON[2:4]}")]
        identity = team_keys if family == "team" else [*team_keys, "PLAYER_ID"]
        if rows.duplicated(identity).any():
            raise ValueError(f"Alternate {family} keys are duplicated")
        retained[family] = rows
    keys = [*team_keys, "PLAYER_ID"]
    team_counts = [name for name in CORE_BOX_SCORE_COLUMNS if name not in {"MIN", "TOV"}]
    other_teams = retained["team"].set_index(team_keys).sort_index()
    native_players = retained["player"][retained["player"].GAME_ID.isin(new_game_ids)]
    try:
        pd.testing.assert_frame_equal(
            proposed[team_counts],
            other_teams.loc[proposed.index, team_counts],
            check_dtype=False,
            check_exact=True,
        )
        pd.testing.assert_frame_equal(
            played.set_index(keys).sort_index()[list(CORE_BOX_SCORE_COLUMNS)],
            native_players.set_index(keys).sort_index()[list(CORE_BOX_SCORE_COLUMNS)],
            check_dtype=False,
            check_exact=True,
        )
    except (KeyError, AssertionError) as exc:
        raise ValueError(
            "The archives disagree on the new whole-game counts or player keys"
        ) from exc

    adjustments = _reconcile_team_minutes(
        teams, players, other_teams, retained["player"], prior_teams, proposed.index
    )
    official_points = {
        (str(entry.game_id).zfill(10), team): score
        for entry in finals.itertuples(index=False)
        for team, score in (
            (entry.source_home_team_id, entry.home_score),
            (entry.source_away_team_id, entry.away_score),
        )
    }
    finder_turnovers = teams.set_index(team_keys)["TOV"].sort_index()
    player_turnovers = players.groupby(team_keys)["TOV"].sum().reindex(finder_turnovers.index)
    native_turnovers = other_teams["TOV"].reindex(finder_turnovers.index)
    if (
        len(other_teams) != len(teams)
        or native_turnovers.isna().any()
        or (native_turnovers < player_turnovers).any()
        or (finder_turnovers < player_turnovers).any()
        or (finder_turnovers > native_turnovers).any()
    ):
        raise ValueError("The source turnover counts do not reconcile by team side")
    if teams.set_index(team_keys)["PTS"].to_dict() != official_points:
        raise ValueError("The whole-game counts differ from the official final scores")
    evidence = {
        "retained_sources": boundary,
        "alternate_schedule_source_as_of": source_time.isoformat(),
        "new_game_ids": sorted(new_game_ids),
        "confirmed_player_rows": len(played),
        "team_minutes_reconciliations": adjustments,
        "team_turnover_basis": {
            "team_sides": len(teams),
            "finder_differs_from_player_sum": int(finder_turnovers.ne(player_turnovers).sum()),
            "finder_differs_from_team_logs": int(finder_turnovers.ne(native_turnovers).sum()),
            "player_aggregation_conflicts": [
                {
                    "game_id": game,
                    "team_id": int(team),
                    "finder_count": int(finder_turnovers.loc[(game, team)]),
                    "grouped_player_count": int(player_turnovers.loc[(game, team)]),
                }
                for game, team in finder_turnovers.index[finder_turnovers.ne(player_turnovers)]
            ],
            "full_team_totals_qualified": False,
        },
    }
    return evidence, alternate, schedule_raw


def stage(
    cache_path,
    observation,
    corroboration,
    base,
    base_sha256,
    work,
    generation,
    *,
    correction_proof=None,
    correction_sha256=None,
):
    """Validate retained provenance, rebuild the slice, and measure immutable reuse."""
    cache_path, observation, base, work = (
        path.resolve()
        for path in (
            cache_path,
            observation,
            base,
            work,
        )
    )
    inventory_raw = (observation / "inventory.json").read_bytes()
    inventory = json.loads(inventory_raw)
    checked = json.loads((observation / "core-observation.json").read_bytes())
    prior_raw = (base / MANIFEST_PATH).read_bytes()
    if (
        checked["state"] != "core_observed"
        or checked["inventory_sha256"] != sha256(inventory_raw).hexdigest()
        or checked["mirror_revision"] != inventory["revision"]
        or sha256(prior_raw).hexdigest() != base_sha256
    ):
        raise ValueError("Retained observation or exact base binding differs")
    cache = SourceCache(cache_path)
    cache.require_transport_unblocked()
    now = datetime.now(UTC)
    observed = datetime.fromisoformat(checked["sources"]["schedule"]["checked_at"])
    if observed.tzinfo is None or observed > now:
        raise ValueError("Invalid core observation time")
    report, schedule, canonical, teams, players = _inspect_mirror_core(
        cache, inventory, checked_at=observed
    )
    if (
        any(
            report[key] != checked[key]
            for key in (
                "sources",
                "games_due",
                "missing_team_or_player_sides",
                "schedule_within_freshness_target",
            )
        )
        or report["missing_team_or_player_sides"]
        or report["games_due"]["missing_due_game_ids"]
    ):
        raise ValueError("The exact source replay lacks due-game coverage")
    if due_population(schedule, canonical, now)["missing_due_game_ids"]:
        raise ValueError("The source no longer covers the currently due games")
    incumbent_source = report["sources"]["schedule"]
    incumbent_as_of = datetime.fromisoformat(incumbent_source["source_as_of"])
    finals = official_final_rows(schedule)
    if (
        not set(finals.game_id.astype(str).str.zfill(10))
        == set(teams.GAME_ID)
        == set(players.GAME_ID)
    ):
        raise ValueError("Retained teams and players do not cover exactly the scheduled finals")
    expected_sides = {
        str(row.game_id).zfill(10): {row.source_home_team_id, row.source_away_team_id}
        for row in finals.itertuples(index=False)
    }
    for game_ids in (teams, players):
        if game_ids.groupby("GAME_ID")["TEAM_ID"].agg(set).to_dict() != expected_sides:
            raise ValueError("Retained core does not cover both sides of every scheduled final")

    prefix = directory(SEASON, KIND)
    prior_scope = base / prefix
    prior_manifest = json.loads(prior_raw)
    scoped_hashes = {
        row["path"]: row["sha256"]
        for row in prior_manifest["files"]
        if row["path"].startswith(prefix.as_posix() + "/")
    }
    current_hashes = {
        path.relative_to(base).as_posix(): sha256(path.read_bytes()).hexdigest()
        for path in prior_scope.rglob("*")
        if path.is_file()
    }
    if not scoped_hashes or scoped_hashes != current_hashes:
        raise ValueError("The prior qualified scope differs from the pinned manifest")
    prior = json.loads((prior_scope / RECEIPT).read_bytes())
    through = finals.game_date.max()
    if through < prior["through"]:
        raise ValueError("Qualified cutoff would regress")
    wanted = {item["name"] for item in prior["validation"]["datasets"]}
    if wanted != {*CORE_KEYS, "schedule", *BUILDERS}:
        raise ValueError("The prior qualified dataset contract has changed")
    if prior.get("supplemental_datasets") != {
        "player_game_availability": f"raw/player_game_availability/{prefix.name}.csv",
    }:
        raise ValueError("The prior exact-game observation contract has changed")
    prior_games = pd.read_csv(prior_scope / "raw/games" / (prefix.name + ".csv"))
    new_game_ids = set(teams.GAME_ID).difference(prior_games.game_id.astype(str).str.zfill(10))
    prior_teams = pd.read_csv(
        prior_scope / "raw/team_game_stats" / (prefix.name + ".csv"), dtype={"game_id": str}
    )
    corrections = _apply_reviewed_corrections(correction_proof, correction_sha256, players)
    if new_game_ids.intersection(row["game_id"] for row in corrections):
        raise ValueError("The supplied correction does not belong to the immutable base")
    independent, alternate, alternate_raw = _corroborate_new_games(
        corroboration.resolve(), finals, teams, players, new_game_ids, now, prior_teams
    )
    if due_population(alternate, canonical, now)["missing_due_game_ids"]:
        raise ValueError("The alternate schedule no longer covers the currently due games")
    alternate_as_of = datetime.fromisoformat(independent["alternate_schedule_source_as_of"])
    if alternate_as_of > incumbent_as_of:
        schedule_raw = alternate_raw
        source = {
            "archive": "alternate",
            "sha256": sha256(schedule_raw).hexdigest(),
            "source_as_of": alternate_as_of.isoformat(),
            "checked_at": independent["retained_sources"]["schedule"]["observed_at"],
        }
    else:
        source = {"archive": "incumbent", **incumbent_source}
        schedule_raw, _ = _read_retained_original(
            cache, source["revision"], source["blob"], source["path"]
        )
    as_of = datetime.fromisoformat(source["source_as_of"])
    if (now - as_of).total_seconds() > MAX_ACTIVE_LAG_HOURS * 3600:
        raise ValueError("The newest corroborated source clock exceeded the 24-hour limit")
    if as_of <= datetime.fromisoformat(prior["source_as_of"]):
        raise ValueError("No advancing qualified source clock")

    work.mkdir(parents=True, exist_ok=False)
    data = work / "data"
    with chdir(work):
        pull_games.run(SEASON, KIND, raw_frame=teams)
        pull_schedule.run(SEASON, KIND, official_original=schedule_raw)
        pull_team_game_stats.run(SEASON, KIND, raw_frame=teams)
        pull_player_game_stats.run(SEASON, KIND, raw_frame=players)
        _compare_prior_core(prior_scope, data, prefix.name, corrections)
        for name, digest in prior["supplemental_files"].items():
            raw = (prior_scope / name).read_bytes()
            if sha256(raw).hexdigest() != digest:
                raise ValueError("Prior exact-game source body changed")
            target = data / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(prior_scope / name, target)
        for builder in BUILDERS.values():
            builder.run(SEASON, KIND)

    restrictions = {"team_game_stats": ["tov"]}
    if independent["team_turnover_basis"]["player_aggregation_conflicts"]:
        restrictions["player_game_stats"] = ["tov"]
    receipt = build_receipt(
        data,
        season=SEASON,
        kind=KIND,
        through=through,
        observed_at=source["checked_at"],
        source_as_of=source["source_as_of"],
        source_schedule_sha256=source["sha256"],
        datasets=tuple(sorted(wanted)),
        unqualified_metrics=restrictions,
    )
    _write(data / RECEIPT, receipt)
    artifacts = work / "packet"
    artifacts.mkdir()
    archive = artifacts / "overlay.zip"
    with ZipFile(archive, "x", compression=ZIP_DEFLATED, compresslevel=9) as zipped:
        for path in sorted(p for p in data.rglob("*") if p.is_file()):
            entry = ZipInfo((prefix / path.relative_to(data)).as_posix())
            entry.compress_type = ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            zipped.writestr(entry, path.read_bytes(), compresslevel=9)
    _write(
        artifacts / "package.json",
        {
            "schema_version": 1,
            "generation_id": generation,
            "base_generation": prior_manifest["generation_id"],
            "base_manifest_sha256": base_sha256,
            "season": SEASON,
            "season_type": KIND,
            "overlay_sha256": sha256(archive.read_bytes()).hexdigest(),
        },
    )
    prepared = work / "publication"
    prepare(artifacts, prepared, generation, base_data=base)
    candidate = json.loads(
        (prepared / "validation" / "generations" / generation / MANIFEST_PATH).read_bytes()
    )
    shared, footprint = plan_object_reuse(candidate, prior_manifest)
    (work / "shared-manifest.json").write_bytes(shared)
    result = {
        "state": "fixed_cutoff_candidate_prepared_no_writes",
        "through": through,
        "final_games": len(finals),
        "source": source,
        "incumbent_sources": report["sources"],
        "corroboration": independent,
        "reviewed_player_turnover_corrections": corrections,
        "reviewed_correction_sha256": correction_sha256,
        "unqualified_metrics": restrictions,
        "intact_prior_exact_game_files": len(prior["supplemental_files"]),
        "object_reuse": footprint,
        "production_writes": 0,
    }
    _write(work / "staging-receipt.json", result)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "observation", "corroboration", "base", "work"):
        cli.add_argument(f"--{name}", required=True, type=Path)
    cli.add_argument("--base-sha256", required=True)
    cli.add_argument("--generation", required=True)
    cli.add_argument("--correction-proof", type=Path)
    cli.add_argument("--correction-sha256")
    args = cli.parse_args()
    stage(
        args.cache,
        args.observation,
        args.corroboration,
        args.base,
        args.base_sha256,
        args.work,
        args.generation,
        correction_proof=args.correction_proof,
        correction_sha256=args.correction_sha256,
    )


if __name__ == "__main__":
    main()
