"""Qualify matching roster, standings and ratings captures in a NEW local generation.

This is a separate, explicit source qualification. The daily updater never calls it.
No current context file may be carried onto a different box score population.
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

from nbatools.data.generation_manifest import MANIFEST_PATH, plan_object_reuse
from nbatools.data.qualified_slices import RECEIPT, build_receipt, directory
from nbatools.data.validation.validation_control import (
    DATASET_SPECS,
    TEAM_GAME_ADVANCED,
    dataset_path,
)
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

# Paths are relative to the immutable mirror revision's nba_stats/json/.
SOURCES = {
    "advanced": "teamgamelogs/2027/regular-season_advanced_totals.json",
    "season": "leaguedashteamstats/2027/regular-season_advanced_pergame.json",
    "standings": "leaguestandingsv3/2027/regular-season.json",
    "directory": "playerindex/2027.json",
    "bio": "leaguedashplayerbiostats/2027/regular-season_totals.json",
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


def qualify_context(stage, read):
    root = stage / directory(SEASON, KIND)
    receipt = json.loads((root / RECEIPT).read_bytes())
    through = receipt["through"]
    teams = read_table(root, "team_game_stats")
    players = read_table(root, "player_game_stats")

    def table(key, name, **scope):
        data = json.loads(read(SOURCES[key]))
        _scoped(data, dict(LeagueID="00", **scope))
        return _table(data, name)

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
    specs = {spec.name: spec for spec in (*DATASET_SPECS, TEAM_GAME_ADVANCED)}
    for name, frame in tables.items():
        path = dataset_path(root, specs[name], SEASON, KIND)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x") as output:
            frame.to_csv(output, index=False)
    names = [record["name"] for record in receipt["validation"]["datasets"]]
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
    )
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
):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("A full immutable source revision is required")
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

    summary = qualify_context(stage, read)
    replay_original = replay_original or source_pin == CONTEXT_PIN
    summary["short_appearances"] = qualify_clocks(
        stage, read, revision, appearances, rotations, replay_original=replay_original
    )
    binding = dict(repository=MIRROR, revision=revision, files=paths)
    raw = (json.dumps(binding, sort_keys=True, indent=2) + "\n").encode()
    pin = sha256(raw).hexdigest()
    if (source_pin is not None and source_pin != pin) or (replay_original and pin != CONTEXT_PIN):
        raise ValueError("Retained context captures differ from the approved inventory")
    with (stage / "metadata/context-sources.json").open("xb") as output:
        output.write(raw)
    (stage / MANIFEST_PATH).unlink()
    path = _write_generation_manifest(stage, "context-unvalidated")
    candidate = json.loads(path.read_bytes())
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
    (work / "qualification.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "work", "captures"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument(
        "--source-pin", help="Replay existing captures offline with this inventory hash."
    )
    for key in ("appearances", "rotations"):
        parser.add_argument("--" + key, nargs="+", default=[])
    report = qualify(**vars(parser.parse_args()))
    print(json.dumps({k: v for k, v in report.items() if k != "inputs"}, indent=2))


if __name__ == "__main__":
    main()
