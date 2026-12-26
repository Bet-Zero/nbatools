"""Qualify matching roster, standings and ratings captures in a NEW local generation.

The daily updater reuses the same table checks for previously approved sources.
Use --renew-from STORE --work NEW_DIR --captures NEW_INPUTS to recheck the latest
verified successor's standings, ratings and roster from its exact archive revision.
Provide --source-pin for an offline replay of retained inputs. Nothing is activated.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

import pandas as pd

from nbatools.data.generation_manifest import (
    MANIFEST_PATH,
    parse_generation_files,
    plan_object_reuse,
)
from nbatools.data.qualified_slices import CONTEXT_TABLES, RECEIPT, build_receipt, directory
from nbatools.data.validation.validation_control import (
    DATASET_SPECS,
    TEAM_GAME_ADVANCED,
    dataset_path,
)
from nbatools.operations.daily_evidence import CONTEXT_SOURCES as SOURCES
from nbatools.pipeline import pull_rosters, pull_standings_snapshots, pull_team_season_advanced
from nbatools.pipeline.generation_publication import (
    _write_generation_manifest,
    validate_staged_generation,
)
from nbatools.pipeline.local_snapshot import check_tree, digest
from nbatools.pipeline.season_context import normalize_advanced, season_roster, validate_advanced
from nbatools.pipeline.structured_participation import _table, stage_structured_game
from tools.cloud_nba_archive import MIRROR, fetch_capture
from tools.daily_data_trial import KIND, SEASON, read_table
from tools.season_rollover_source_stats import _scoped

# Reproduce the original packet metadata only when all 73 original hashes and
# the exact NBA archive revision match. New qualifications keep their real times.
CONTEXT_PIN = "dc8c1f3d06ba4e32edeb2999f4aec682fa763d8278360fa99bb8b6533fe273b5"
ORIGINAL_RETRIEVALS = {
    "0022100604": "2026-12-12T13:48:56.326172+00:00",
    "0022400596": "2026-12-12T13:48:55.820059+00:00",
    "0042400135": "2026-12-12T14:21:27.852287+00:00",
    "0042400143": "2026-12-12T14:21:28.109591+00:00",
    "0042400144": "2026-12-12T14:21:28.480758+00:00",
    "0042400157": "2026-12-12T14:21:28.763402+00:00",
    "0042400205": "2026-12-12T14:21:29.032221+00:00",
    "0042400234": "2026-12-12T14:21:29.259731+00:00",
    "0042400301": "2026-12-12T14:21:29.546981+00:00",
    "0042400314": "2026-12-12T14:21:29.826458+00:00",
    "0042400403": "2026-12-12T14:21:30.070733+00:00",
    "0049600008": "2026-12-12T13:48:56.820475+00:00",
}


def _previous_players(root: Path) -> set[int]:
    ids = set()
    for year in range(1996, int(SEASON[:4])):
        name = f"{year}-{(year + 1) % 100:02d}_regular_season.csv"
        history = pd.read_csv(
            root / "raw/player_game_stats" / name, usecols=["player_id", "minutes"]
        )
        ids.update(history.loc[history.minutes.gt(0), "player_id"])
    return ids


def _context_paths(root):
    return {
        spec.name: dataset_path(root, spec, SEASON, KIND)
        for spec in (*DATASET_SPECS, TEAM_GAME_ADVANCED)
        if spec.name in CONTEXT_TABLES
    }


def qualify_context(
    stage,
    read,
    *,
    renew=False,
    previous_service=None,
    current_inputs=None,
    recovery=None,
    player_check=None,
):
    root = stage / directory(SEASON, KIND)
    receipt = json.loads((root / RECEIPT).read_bytes())
    through = receipt["through"]
    teams = read_table(root, "team_game_stats")
    players = read_table(root, "player_game_stats")

    def table(key, name, **scope):
        data = json.loads(read(SOURCES[key]))
        _scoped(data, dict(LeagueID="00", **scope))
        frame = _table(data, name)
        return recovery.normalized(key, frame) if recovery is not None else frame

    logs = table(
        "advanced",
        "TeamGameLogs",
        SeasonYear=SEASON,
        SeasonType=KIND,
        MeasureType="Advanced",
        PerMode="Totals",
    )
    summary = table(
        "season",
        "LeagueDashTeamStats",
        Season=SEASON,
        SeasonType=KIND,
        MeasureType="Advanced",
        PerMode="PerGame",
    )
    standings = table("standings", "Standings", SeasonYear=SEASON, SeasonType=KIND)
    advanced = normalize_advanced(logs, SEASON, KIND)
    season = pull_team_season_advanced.normalize(summary, SEASON, KIND, through)
    season["possessions"] = season.team_id.map(
        summary.set_index("TEAM_ID", verify_integrity=True).POSS
    )
    standings = pull_standings_snapshots.normalize(standings, SEASON, KIND, through)
    validate_advanced(advanced, teams, season_totals=season, standings=standings)

    # A season directory alone doesn't show which players actually appeared.
    bio = table("bio", "LeagueDashPlayerBioStats", Season=SEASON, SeasonType=KIND, PerMode="Totals")
    recorded = bio.set_index("PLAYER_ID", verify_integrity=True).sort_index()
    totals = players.groupby("player_id").agg(
        GP=("game_id", "nunique"), PTS=("pts", "sum"), AST=("ast", "sum")
    )
    if (
        not totals.index.equals(recorded.index)
        or not totals.eq(recorded[totals.columns]).all().all()
    ):
        raise ValueError("Season player population or totals differ from completed boxes")
    roster_frames = []
    for tid, group in teams.groupby("team_id"):
        raw = json.loads(read(f"commonteamroster/2027/{tid}.json"))
        _scoped(raw, dict(LeagueID="00", Season=SEASON[:4], TeamID=int(tid)))
        entries = _table(raw, "CommonTeamRoster")
        if (
            entries.empty
            or not entries.TeamID.eq(tid).all()
            or not entries.SEASON.astype(str).eq(SEASON[:4]).all()
        ):
            raise ValueError(f"Invalid current roster identity for team {tid}")
        (abbr,) = group.team_abbr.unique()
        roster_frames.append(pull_rosters.normalize_columns(entries, SEASON, tid, abbr))
    rosters = season_roster(
        pd.concat(roster_frames, ignore_index=True),
        table("directory", "PlayerIndex", Season=SEASON, Historical=1),
        players,
        _previous_players(stage),
        int(SEASON[:4]),
        previous_service=previous_service,
    )
    rosters["birth_date"] = pd.to_datetime(rosters.birth_date, format="%b %d, %Y").dt.strftime(
        "%Y-%m-%d"
    )
    tables = {
        "team_game_advanced": advanced,
        "team_season_advanced": season,
        "standings_snapshots": standings,
        "rosters": rosters,
    }
    paths = _context_paths(root)
    inactive = dict(receipt.get("withheld_files", {}))
    active = {r["name"]: r for r in receipt["validation"]["datasets"]}
    if renew:
        for name, path in paths.items():
            original = inactive.pop(path.relative_to(root).as_posix(), None)
            if name in active:
                original = active[name]["file_sha256"]
            if not original or digest(path) != original:
                raise ValueError(f"Unverified prior context table {name}")
    for name, frame in tables.items():
        path = paths[name]
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w" if renew else "x") as output:
            frame.to_csv(output, index=False)
    names = [name for name in active if name not in tables]
    updated = build_receipt(
        root,
        season=SEASON,
        kind=KIND,
        through=through,
        observed_at=receipt["observed_at"],
        source_as_of=receipt["source_as_of"],
        source_schedule_sha256=receipt["source_schedule_sha256"],
        datasets=tuple([*names, *tables]),
        unqualified_metrics=receipt["unqualified_metrics"],
        withheld_files=inactive,
    )
    if current_inputs is not None:
        updated["current_inputs"] = current_inputs
    if player_check is not None:
        updated["player_check"] = sha256(
            json.dumps(player_check, sort_keys=True, allow_nan=False).encode()
        ).hexdigest()
    if recovery is not None:
        updated["recovery"] = recovery.binding
    (root / RECEIPT).write_text(json.dumps(updated, sort_keys=True) + "\n")
    eligible = rosters.loc[rosters.player_id.isin(players.player_id)].drop_duplicates("player_id")
    return dict(
        through=through,
        teams=len(season),
        advanced_rows=len(advanced),
        players=len(eligible),
        rookies=int(eligible.is_rookie.sum()),
        unknown_service_years=int(eligible.experience_years.isna().sum()),
    )


def _game(gid):
    if not re.fullmatch(r"00[24][0-9]{7}", gid):
        raise ValueError("Expected one 10-digit regular or playoff game ID")
    year = int(gid[3:5])
    year += 1900 if year >= 96 else 2000
    return (
        f"{year}-{(year + 1) % 100:02d}",
        "Regular Season" if gid.startswith("002") else "Playoffs",
        year + 1,
    )


def qualify_clocks(stage, read, revision, appearances, rotations, *, replay_original=False):
    counts = {}
    for gid in appearances:
        season, kind, year = _game(gid)
        paths = []
        for endpoint in ("boxscoretraditionalv3", "boxscoresummaryv2"):
            paths.append(read(f"{endpoint}/{year}/{gid}.json", path_only=True))
        rows = stage_structured_game(
            stage,
            season=season,
            season_type=kind,
            game_id=int(gid),
            traditional=paths[0],
            summary=paths[1],
            summary_version=2,
            revision=revision,
            retrieved_at=(
                ORIGINAL_RETRIEVALS[gid]
                if replay_original
                else datetime.fromtimestamp(paths[1].stat().st_mtime, UTC).isoformat()
            ),
        )
        counts[gid] = int(rows.source_minutes.between(1 / 60, 59 / 60).sum())
    for gid in rotations:
        from nbatools.data.participation.rotations import rotation_clocks

        season, kind, year = _game(gid)
        part = directory(season, kind)
        root = stage / part if (stage / part / RECEIPT).is_file() else stage
        frames = []
        for name in ("games", "player_game_stats"):
            frame = pd.read_csv(root / f"raw/{name}/{part.name}.csv")
            frames.append(frame[frame.game_id.eq(int(gid))])
        (game,) = frames[0].to_dict("records")
        files = {ep: read(f"{ep}/{year}/{gid}.json") for ep in ("gamerotation", "playbyplayv3")}
        clocks = rotation_clocks(game, frames[1], *(json.loads(raw) for raw in files.values()))
        out = stage / "raw/rotation_evidence" / part.name
        out.mkdir(parents=True, exist_ok=True)
        for endpoint, raw in files.items():
            with (out / f"{gid}-{endpoint}.json").open("xb") as target:
                target.write(raw)
        counts[gid] = len(clocks)
    return counts


def qualify(
    base,
    manifest_sha256,
    work,
    captures,
    revision,
    *,
    appearances=(),
    rotations=(),
    source_pin=None,
    replay_original=False,
    renewal=None,
):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("A full immutable source revision is required")
    if any(path.resolve().is_relative_to(base.resolve()) for path in (work, captures)):
        raise ValueError("Keep work and captures outside the original generation")
    if renewal and (not re.fullmatch("[0-9a-f]{64}", renewal) or appearances or rotations):
        raise ValueError("A context renewal cannot add historical or appearance packets")
    before = check_tree(base, manifest_sha256)
    work.mkdir(parents=True)
    stage = work / "unvalidated"
    shutil.copytree(base, stage)
    paths = {}
    if source_pin is None:
        captures.mkdir(parents=True)

    def read(name, *, path_only=False):
        path = captures / name.replace("/", "-")
        if source_pin is None:
            fetch_capture(
                "nba_stats/json/" + name, path, revision, direct_200=True, max_body_bytes=2_000_000
            )
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
            raise ValueError("Invalid archived context source")
        paths[name] = digest(path)
        return path if path_only else path.read_bytes()

    summary = qualify_context(stage, read, renew=bool(renewal))
    replay_original = replay_original or source_pin == CONTEXT_PIN
    summary["short_appearances"] = qualify_clocks(
        stage, read, revision, appearances, rotations, replay_original=replay_original
    )
    binding = dict(repository=MIRROR, revision=revision, files=paths)
    raw = (json.dumps(binding, sort_keys=True, indent=2) + "\n").encode()
    pin = sha256(raw).hexdigest()
    if (source_pin is not None and source_pin != pin) or (replay_original and pin != CONTEXT_PIN):
        raise ValueError("Retained context captures differ from the approved inventory")
    proof = (
        f"metadata/context-renewals/{renewal}.json" if renewal else "metadata/context-sources.json"
    )
    (stage / proof).parent.mkdir(parents=True, exist_ok=True)
    with (stage / proof).open("xb") as output:
        output.write(raw)
    (stage / MANIFEST_PATH).unlink()
    path = _write_generation_manifest(stage, "context-unvalidated")
    candidate = json.loads(path.read_bytes())
    if renewal:
        previous = parse_generation_files(before, base.name)
        fresh = parse_generation_files(candidate, candidate["generation_id"])
        root = directory(SEASON, KIND)
        allowed = {str(root / RECEIPT), *map(str, _context_paths(root).values())}
        if set(fresh) != {*previous, proof} or any(
            fresh[key].sha256 != item.sha256 for key, item in previous.items() if key not in allowed
        ):
            raise ValueError("Context renewal changed protected files")
    generation = "context-" + digest(path)[:24]
    candidate["generation_id"] = generation
    manifest, footprint = plan_object_reuse(candidate, before)
    path.write_bytes(manifest)
    validate_staged_generation(stage, generation)
    destination = work / "data/generations" / generation
    destination.parent.mkdir(parents=True)
    stage.rename(destination)
    report = dict(
        base_generation=base.name,
        manifest_sha256=manifest_sha256,
        source_pin=pin,
        inputs=binding,
        summary=summary,
        candidate=footprint,
        production_writes=0,
    )
    if renewal:
        report["renewed_from_receipt_sha256"] = renewal
    (work / "qualification.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    return report


def renew(store, work, captures, *, source_pin=None):
    """A separate review candidate tied to the verified local successor and its official inputs."""
    from tools import daily_store as local

    store = store.absolute()
    if any(path.resolve().is_relative_to(store) for path in (work, captures)):
        raise ValueError("Renewal work and inputs must be separate from the isolated active store")
    with local.exclusive(store) as code:
        active = local.verified_active(store, code)
        key = active["receipt_sha256"]
        if key in {local.SEED_RECEIPT, *local.QUALIFIED}:
            raise ValueError("Renewal requires a verified daily transition")
        receipt = local.read(store / "receipts" / f"{key}.json")
        if local.publication_pointer(receipt) != active:
            raise ValueError("Active daily receipt changed before renewal")
        base = store / local.TREES / active["generation_id"]
        if not (base / "metadata/context-sources.json").is_file():
            raise ValueError("No prior context to renew. Use --base for the first qualification.")
        return qualify(
            base,
            active["manifest_sha256"],
            work,
            captures,
            receipt["observation"]["source_revision"],
            source_pin=source_pin,
            renewal=key,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--base", type=Path)
    source.add_argument("--renew-from", type=Path)
    for key in ("work", "captures"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--revision")
    parser.add_argument(
        "--source-pin", help="Replay existing captures offline with this inventory hash."
    )
    for key in ("appearances", "rotations"):
        parser.add_argument("--" + key, nargs="+", default=[])
    args = vars(parser.parse_args())
    store = args.pop("renew_from")
    if store is not None:
        if any(args[k] for k in ("manifest_sha256", "revision", "appearances", "rotations")):
            parser.error("Renewal uses only the verified active manifest and source revision")
        report = renew(store, args["work"], args["captures"], source_pin=args["source_pin"])
    else:
        if not args["manifest_sha256"] or not args["revision"]:
            parser.error("An initial qualification needs --manifest-sha256 and --revision")
        report = qualify(**args)
    print(json.dumps({k: v for k, v in report.items() if k != "inputs"}, indent=2))


if __name__ == "__main__":
    main()
