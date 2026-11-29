"""Rebuild the held 281-game cutoff with the existing native tools and no I/O off disk."""

from argparse import ArgumentParser
from collections import defaultdict
from contextlib import chdir
from csv import DictReader
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
from time import monotonic
from unittest.mock import patch
from zipfile import ZipFile

import pandas as pd
from nba_api.stats.endpoints import BoxScoreTraditionalV3

from nbatools.commands.pipeline import (
    pull_games,
    pull_player_game_stats,
    pull_player_game_starter_roles,
    pull_player_season_advanced,
    pull_rosters,
    pull_schedule,
    pull_standings_snapshots,
    pull_team_game_stats,
    pull_team_season_advanced,
    validate_raw,
)
from nbatools.commands.pipeline.orchestrator import _build_stages
from nbatools.commands.pipeline.pull_player_game_availability import validate_publication
from nbatools.commands.pipeline.structured_participation import _table, stage_structured_game
from nbatools.commands.validation_control import build_slice_manifest, validate_raw_coverage
from tools.cloud_refresh import _retained_core_frames
from tools.readiness_refresh import SourceCache, due_population, git_blob
from tools.stage_rollover_periods import _endpoint


SEASON, KIND, SUFFIX = "2026-27", "Regular Season", "2026-27_regular_season.csv"
KEYS = ["game_id", "team_id", "player_id"]
PROVIDER = "https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-stats-raw/"


def digest(raw):
    return sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def extract_checked(source, expected_sha, output):
    require(digest(source.read_bytes()) == expected_sha, "Originals ZIP hash differs")
    members = set()
    with ZipFile(source) as archive:
        require(
            sum(row.file_size for row in archive.infolist()) < 15_000_000,
            "Archive expanded size exceeds reviewed archive bound",
        )
        for member in archive.infolist():
            name = member.filename
            path = PurePosixPath(name)
            require(
                not path.is_absolute()
                and ".." not in path.parts
                and "\\" not in name
                and name not in members
                and stat.S_ISREG(member.external_attr >> 16),
                f"Unsafe or duplicate archive entry {name}",
            )
            members.add(name)
        index = json.loads(archive.read("sources.json"))
        files = index["files"]
        receipts = index["exact_receipts"]
        controls = index["retained_controls"]
        require(
            len(files) == 197
            and len({row["file"] for row in files}) == len(files)
            and len({row["path"] for row in files}) == len(files),
            "Source inventory differs",
        )
        require(
            members == {"sources.json", *receipts, *controls, *[row["file"] for row in files]},
            "Archive inventory contains undeclared entries",
        )
        declared = {
            **receipts,
            **controls,
            **{row["file"]: row for row in files},
        }
        for name, row in sorted(declared.items()):
            content = archive.read(name)
            require(
                len(content) == row["bytes"] and digest(content) == row["sha256"],
                f"Original or receipt differs {name}",
            )
            if "path" in row:
                require(
                    name == f"objects/{row['sha256']}.json"
                    and git_blob(content) == row["sha"]
                    and row["url"] == PROVIDER + index["revision"] + "/" + row["path"],
                    f"Original archive identity differs {name}",
                )
                require(
                    set(row["receipt_members"]) <= set(receipts),
                    f"Original receipt binding differs {name}",
                )
            path = output / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        (output / "sources.json").write_bytes(archive.read("sources.json"))
    return index


def checked_repo_archives(repo, refs):
    archives = {}
    for label, note in refs.items():
        path = (repo / note["repo_relative_path"]).resolve()
        require(
            path.is_relative_to(repo) and digest(path.read_bytes()) == note["sha256"],
            f"Retained repo archive differs {label}",
        )
        archives[label] = path
    return archives


def receipt(path):
    return json.loads(Path("evidence/receipts", path).read_bytes())


def raw_path(name):
    return Path("data/raw", name, "2026-27.csv" if name == "rosters" else SUFFIX)


def stage_core(extracted, rows, cutoff):
    def original(name):
        matched = [row for row in rows if "/" + name + "/" in row["path"]]
        (row,) = matched
        return (extracted / row["file"]).read_bytes()

    teams, players = _retained_core_frames(
        SEASON, original("leaguegamefinder"), original("playergamelogs")
    )
    pull_games.run(SEASON, KIND, raw_frame=teams)
    pull_schedule.run(SEASON, KIND, official_original=original("scheduleleaguev2"))
    pull_team_game_stats.run(SEASON, KIND, raw_frame=teams)
    pull_player_game_stats.run(SEASON, KIND, raw_frame=players)
    frames = {}
    for name, expected in receipt("core/native-core-stage-receipt.json")[
        "normalized_families"
    ].items():
        path = raw_path(name)
        require(digest(path.read_bytes()) == expected["sha256"], f"Core CSV differs {name}")
        frames[name] = pd.read_csv(path)
        require(len(frames[name]) == expected["rows"], f"Core key count differs {name}")
    population = due_population(frames["schedule"], frames["games"], cutoff)
    require(
        len(population["due_game_ids"]) == 281 and not population["missing_due_game_ids"],
        "Frozen cutoff did not rebuild exact due games",
    )
    return frames


def stage_roles(extracted, sources, frames, prior_roles):
    teams = frames["team_game_stats"].set_index(["game_id", "team_id"])
    games = frames["games"].set_index("game_id")
    players = frames["player_game_stats"]
    prior = receipt("roles/native-starter-role-reuse.json")
    oracle = receipt("roles/batch1-qualification.json")["prior_three_originals"]
    for batch in range(1, 4):
        oracle.extend(receipt(f"roles/batch{batch}-qualification.json")["qualified_games"])
    by_game = {int(row["game_id"]): row for row in oracle}
    roles = []
    require(len(oracle) == len(by_game) == len(sources) == 158, "Held source role count differs")
    originals = {int(Path(row["path"]).stem): row for row in sources}
    require(set(originals) == set(by_game), "Original role game set differs")
    for game, expected in by_game.items():
        original = originals[game]
        payload = (extracted / original["file"]).read_bytes()
        require(digest(payload) == expected["source_sha256"], "Role original differs")
        box = json.loads(payload)["boxScoreTraditional"]
        require(int(box["gameId"]) == game and games.loc[game, "is_final"] == 1, "Wrong role game")
        side_ids = set(teams.loc[game].index)
        require(side_ids == {box["homeTeamId"], box["awayTeamId"]}, "Wrong role team")
        for side in ("homeTeam", "awayTeam"):
            team = box[side]
            require(
                team["statistics"]["points"] == teams.loc[(game, team["teamId"]), "pts"],
                "Wrong role source score",
            )
        sdk = _endpoint(BoxScoreTraditionalV3, payload, str(game).zfill(10))
        normalized = pull_player_game_starter_roles.normalize_boxscore_player_roles(
            sdk.player_stats.get_data_frame()
        )
        normalized[KEYS] = normalized[KEYS].apply(pd.to_numeric, errors="raise").astype("int64")
        player_keys = players.loc[players.game_id.eq(game), KEYS]
        normalized = normalized.merge(player_keys, on=KEYS, how="inner", validate="one_to_one")
        require(
            len(normalized) == len(player_keys) == expected["verified_rows"],
            "Required roles differ",
        )
        normalized["season"], normalized["season_type"] = SEASON, KIND
        normalized = pull_player_game_starter_roles.add_trust_validation(normalized)
        markers = normalized[normalized.starter_flag.eq(1)].groupby("team_id").player_id
        actual = {str(tid): sorted(ids) for tid, ids in markers}
        require(
            actual == expected["side_starters"]
            and all(len(ids) == 5 for ids in actual.values())
            and normalized.role_source_trusted.eq(1).all(),
            "Starter marker trust differs",
        )
        roles.append(normalized)
    with ZipFile(prior_roles) as archive:
        retained = archive.read(raw_path("player_game_starter_roles").as_posix())
    require(digest(retained) == prior["retained_role_csv_sha256"], "Held role CSV changed")
    path = raw_path("player_game_starter_roles")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        retained + pd.concat(roles, ignore_index=True).to_csv(index=False, header=False).encode()
    )
    require(
        digest(path.read_bytes())
        == receipt("roles/full-qualification.json")["starter_role_sha256"],
        "Full native starter-role output differs",
    )
    frames["player_game_starter_roles"] = pd.read_csv(path)
    validate_raw_coverage(frames)


def stage_aggregates(extracted, sources, frames):
    team_names = frames["team_game_stats"][["team_id", "team_abbr"]].drop_duplicates()
    teams = team_names.set_index("team_id").team_abbr
    as_of = frames["games"].game_date.max()
    expected = receipt("auxiliary/aggregate-qualification.json")["native_datasets"]
    configurations = {
        "leaguedashplayerstats": (
            "player_season_advanced",
            "LeagueDashPlayerStats",
            pull_player_season_advanced,
        ),
        "leaguedashteamstats": (
            "team_season_advanced",
            "LeagueDashTeamStats",
            pull_team_season_advanced,
        ),
        "leaguestandingsv3": ("standings_snapshots", "Standings", pull_standings_snapshots),
    }
    rosters = {}
    for source in sources:
        endpoint = source["path"].split("/")[2]
        native = json.loads((extracted / source["file"]).read_bytes())
        if endpoint == "commonteamroster":
            tid = int(Path(source["path"]).stem)
            document = _table(native, "CommonTeamRoster")
            require(
                document.TeamID.eq(tid).all() and document.SEASON.astype(str).eq("2026").all(),
                "Roster source team or season differs",
            )
            rosters[tid] = pull_rosters.normalize_columns(document, SEASON, tid, teams.loc[tid])
            continue
        name, table, producer = configurations[endpoint]
        normalized = producer.normalize(_table(native, table), SEASON, KIND, as_of)
        path = raw_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        normalized.to_csv(path, index=False)
        require(
            digest(path.read_bytes()) == expected[name]["native_csv_sha256"],
            f"Aggregate output differs {name}",
        )
    require(len(rosters) == 30 and set(rosters) == set(teams.index), "Roster snapshots omit a team")
    roster = raw_path("rosters")
    roster.parent.mkdir(parents=True, exist_ok=True)
    pd.concat([rosters[tid] for tid in sorted(rosters)], ignore_index=True).to_csv(
        roster, index=False
    )
    require(
        digest(roster.read_bytes())
        == receipt("auxiliary/roster-qualification.json")["canonical_roster_csv_sha256"],
        "Roster output differs",
    )


def stage_period_seed(period_archive):
    with ZipFile(period_archive) as archive:
        held = json.loads(archive.read("data/metadata/development_snapshot.json"))
        for name in ("player_game_period_stats", "team_game_period_stats"):
            path = raw_path(name)
            raw = archive.read(path.as_posix())
            require(digest(raw) == held["files"][path.as_posix()], "Retained period input differs")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)


def stage_availability(extracted, index, held):
    paths = {row["path"]: extracted / row["file"] for row in index["files"]}
    current = defaultdict(dict)
    for row in receipt("availability/beta-game-body-capture.json")["originals"]:
        current[int(row["game_id"])][row["endpoint"]] = row
    for game, pair in sorted(current.items()):
        traditional, summary = (pair[key] for key in ("boxscoretraditionalv3", "boxscoresummaryv3"))
        stage_structured_game(
            Path("data"),
            season=SEASON,
            season_type=KIND,
            game_id=game,
            traditional=paths[f"nba_stats/json/boxscoretraditionalv3/2027/{game:010d}.json"],
            summary=paths[f"nba_stats/json/boxscoresummaryv3/2027/{game:010d}.json"],
            summary_version=3,
            revision=index["revision"],
            retrieved_at=max(traditional["captured_at"], summary["captured_at"]),
        )
    older = defaultdict(dict)
    with ZipFile(held["prior_availability_sources"]) as archive:
        for row in json.loads(archive.read("retained-pairs/source-custody.json")):
            raw = archive.read("retained-pairs/sources/" + row["file"])
            require(
                len(raw) == row["size_bytes"]
                and digest(raw) == row["sha256"]
                and git_blob(raw) == row["git_blob_sha"],
                "Prior availability original differs",
            )
            path = extracted / "held-availability" / f"{row['sha256']}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            older[int(row["game_id"])][row["endpoint"]] = (row, path)
    with ZipFile(held["prior_availability_normalized"]) as archive:
        path = raw_path("player_game_availability")
        raw = archive.read(path.as_posix())
        earlier = pd.read_csv(io.BytesIO(raw))
        comparator = [
            "game_id",
            "game_date",
            "team_id",
            "team_abbr",
            "player_id",
            "player_name",
            "participation_state",
            "source_minutes",
            "coverage_scope",
        ]
        for game, pair in sorted(older.items()):
            (traditional, source), (summary, summary_source) = (
                pair[key] for key in ("boxscoretraditionalv3", "boxscoresummaryv3")
            )
            require(
                traditional["bound_revision"] == summary["bound_revision"],
                "Prior availability revisions differ",
            )
            replayed = stage_structured_game(
                Path("data"),
                season=SEASON,
                season_type=KIND,
                game_id=game,
                traditional=source,
                summary=summary_source,
                summary_version=3,
                revision=traditional["bound_revision"],
                retrieved_at=max(traditional["verified_at"], summary["verified_at"]),
            )
            expect = earlier.loc[earlier.game_id.eq(game), comparator]
            pd.testing.assert_frame_equal(
                replayed[comparator].sort_values("player_id").reset_index(drop=True),
                expect.sort_values("player_id").reset_index(drop=True),
            )
    validate_publication(Path("data"))
    all_rows = pd.read_csv(raw_path("player_game_availability"))
    require(
        len(all_rows) == 212 and set(all_rows.game_id) == set(current) | set(older),
        "Qualified availability ledger population differs",
    )
    expectation = receipt("availability/beta-provisional-source-expectations.json")
    for team, target in expectation["direct_records"].items():
        observed = all_rows.loc[
            all_rows.team_abbr.eq(team)
            & all_rows.player_id.eq(target["player_id"])
            & all_rows.participation_state.eq("did_not_play")
        ]
        require(
            set(observed.game_id)
            == {int(row["game_id"]) for row in target["explicit_nonparticipations"]},
            f"Qualified explicit nonparticipation differs {team}",
        )
    return expectation


def verify_native_scope():
    try:
        validate_raw.run(SEASON, KIND)
    except ValueError as exc:
        raw_error = str(exc)
        require(
            "player_game_period_stats" in raw_error and "team_game_period_stats" in raw_error,
            f"Native full raw validation failed outside held period gap: {raw_error}",
        )
    else:
        raise ValueError("Missing current periods unexpectedly passed native full raw validation")
    stages = _build_stages(SEASON, KIND)
    require(
        all(stage.status.value == "success" for stage in stages), "Native processed stage failed"
    )
    native = build_slice_manifest(SEASON, KIND, generation_id="w9-retained-current281")
    prior = receipt("core/processed-replay.json")
    comparison = receipt("core/locked-processed-comparison.json")
    raw = {
        row["name"]: row["validation"]
        for row in native["datasets"]
        if row["layer"] == "raw" and row["required"]
    }
    processed = {
        row["name"]: {
            **row["validation"],
            "rows": row["row_count"],
            "file_sha256": row["file_sha256"],
        }
        for row in native["datasets"]
        if row["layer"] == "processed" and row["required"]
    }
    expected_processed = prior["required_processed"]
    for name, evidence in comparison["processed_changed_hashes"].items():
        path = Path("processed", name, SUFFIX)
        reference = Path("evidence/controls") / path
        native_csv = Path("data") / path
        require(
            digest(reference.read_bytes())
            == expected_processed[name]["file_sha256"]
            == evidence["original_sha256"],
            f"Historical processed digest differs {name}",
        )
        with reference.open() as first, native_csv.open() as second:
            earlier, locked = DictReader(first), DictReader(second)
            require(earlier.fieldnames == locked.fieldnames, f"Processed columns differ {name}")
            differences = defaultdict(lambda: [0, Decimal(0)])
            for old, new in zip(earlier, locked, strict=True):
                for key, old_value in old.items():
                    if old_value != new[key]:
                        require(
                            key in evidence["fields"],
                            f"Unexpected non-rolling field change {name} {key}",
                        )
                        differences[key][0] += 1
                        differences[key][1] = max(
                            differences[key][1], abs(Decimal(old_value) - Decimal(new[key]))
                        )
        expected_fields = {
            key: [row["different_cells"], Decimal(row["max_absolute_difference"])]
            for key, row in evidence["fields"].items()
        }
        require(
            dict(differences) == expected_fields,
            f"Historical rolling-field comparison differs {name}",
        )
        expected_processed[name]["file_sha256"] = evidence["locked_sha256"]
    require(
        raw == prior["required_raw"] and processed == expected_processed,
        "Native raw or processed replay differs from retained receipt",
    )
    require(native["validation_state"] == "failed", "Strict dataset gap disappeared")
    return raw, processed, raw_error, comparison


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument(
        "--zip", type=Path, default=Path(__file__).with_name("current281-originals.zip")
    )
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    repo, archive, output = args.repo.resolve(), args.zip.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    extracted = output / "evidence"
    index = extract_checked(archive, args.sha256, extracted)
    held = checked_repo_archives(repo, index["held_repo_archives"])
    cutoff = datetime.fromisoformat(index["cutoff"])
    os.environ["DATA_SOURCE"] = "local"
    os.environ["NBATOOLS_DATA_ROOT"] = str(output)
    started = monotonic()
    with (
        patch("socket.socket.connect", side_effect=AssertionError("Network is disabled")),
        patch("socket.socket.connect_ex", side_effect=AssertionError("Network is disabled")),
        chdir(output),
    ):
        cache = SourceCache(Path("cache"))
        require(
            cache.import_mirror_manifest(extracted / "sources.json", extracted)["reused_originals"]
            == 197,
            "Original source cache intake is incomplete",
        )
        cache = SourceCache(cache.root)
        for row in index["files"]:
            record = cache.mirror_record(
                path=row["path"], blob=row["sha"], revision=index["revision"]
            )
            require(
                digest(cache.read(record)) == row["sha256"],
                "Reopened source cache lost an original",
            )
        grouped = {
            key: [row for row in index["files"] if key in row["families"]]
            for key in index["family_counts"]
        }
        require(
            {k: len(v) for k, v in grouped.items()} == index["family_counts"],
            "Family source population differs",
        )
        frames = stage_core(extracted, grouped["core"], cutoff)
        stage_roles(extracted, grouped["roles"], frames, held["prior_roles"])
        stage_aggregates(extracted, grouped["auxiliary"], frames)
        stage_period_seed(held["prior_periods"])
        expectation = stage_availability(extracted, index, held)
        raw, processed, raw_error, comparison = verify_native_scope()
        from nbatools.readiness import build_readiness_info

        readiness = build_readiness_info(checked_at=cutoff, env={}).to_dict()
        require(readiness["ready"] is False, "Strict readiness unexpectedly true")
        report = {
            "cutoff": index["cutoff"],
            "revision": index["revision"],
            "originals_zip_sha256": args.sha256,
            "source_cache_verified": 197,
            "family_counts": index["family_counts"],
            "native_raw": raw,
            "native_processed": processed,
            "native_full_raw_error": raw_error,
            "historical_processed_comparison": comparison,
            "availability_replayed_rows": 212,
            "availability_source_expectations": expectation,
            "live_ready": False,
            "external_calls": 0,
            "protected_writes": 0,
            "elapsed_seconds": round(monotonic() - started, 6),
        }
        Path("replay-result.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(output / "replay-result.json")


if __name__ == "__main__":
    main()
