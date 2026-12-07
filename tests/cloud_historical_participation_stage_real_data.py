"""Bounded offline historical participation stages; no acquisition or publication."""

import hashlib
import io
import json
import os
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
import pytest

from nbatools.commands._player_identity import player_name_key
from nbatools.commands.pipeline.pull_player_game_availability import validate_publication
from nbatools.query_service import execute_natural_query, execute_structured_query
from tests.test_lal_participation_stage_real_data import _original_fact
from tools.stage_participation_collection import build_stage

pytestmark = [pytest.mark.needs_data, pytest.mark.engine]
ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "working/nba-tools-completion-program"
BASE = "availability-lebron-season-v1-20261031"
BASE_MANIFEST = "3073653a50872a4c25bb573c3b4c0540e6e3204e8a4caef5c548eb2dff1e0cf3"
LAL_REQUEST = PROGRAM / "collection-requests/lal-participation-remaining-2023-24.json"
BOS_REQUEST = PROGRAM / "collection-requests/bos-tatum-participation-remaining-2024-25.json"
LAL_SOURCES = PROGRAM / "source-evidence/k08-direct-dependencies/lal-2023-24"
BOS_SOURCES = PROGRAM / "source-evidence/k08-direct-dependencies/bos-2024-25"
SOURCE_MANIFEST_SHA256 = {
    "lal-2023-24": "ff5f604392b168c1259e3a219c2cdddc58b25b392fa8b7fbac74872b3b7f33df",
    "bos-2024-25": "b38929d14ed1827245307a4e666e82c3a810514fef57fe5ef46c212075993be7",
}
PROOF_SHA256 = {
    "historical-source-qualification.json": "b22dd69bd22f48767c760bb71a85e1796243b857662108cd9363bfe8d55c3389",
    "historical-projection-oracle.json": "fceebc26212b0d41f697246a68a3b23f129f6044f8dd60443668f178e5473cd3",
    "historical-answer-oracle.json": "b589e2b3b8b9a9539ac4909d891854cd0bbeb156add92913e43acfb6138ec2e9",
}
LAL, BOS = 1610612747, 1610612738
CSV = "raw/player_game_availability/2023-24_regular_season.csv"
LEDGER = CSV.removesuffix(".csv") + ".imports.json"
SOURCES = "raw/player_game_availability_sources/"
PEOPLE = {203076: "Anthony Davis", 2544: "LeBron James", 1630559: "Austin Reaves"}


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _baseline(manifest):
    """Reuse the accepted exact328-state audit only while every input hash still matches."""
    path = PROGRAM / "source-evidence/k08-direct-dependencies/input-audit-source.zip"
    assert (
        _sha(path.read_bytes())
        == "33f4a6d9a013da81f3f4c3c25f837c44cd7248de42f425b92e01af68b71cb67a"
    )
    entries = {row["path"]: row for row in manifest["files"]}
    states, teams, players, subsets = {}, {}, {}, {}
    prefix = "acquired_data/direct-k08-participation-coverage/"
    with ZipFile(path) as archive:
        binding = json.loads(archive.read(prefix + "source-bindings.json"))
        assert binding["generation"] == BASE and binding["manifest_sha256"] == BASE_MANIFEST
        for item in binding["source_files"]:
            assert entries[item["path"]] == item
        for relative in binding["manifest_absent_optional_paths"]:
            assert relative not in entries
        for filename, digest in binding["subset_sha256"].items():
            raw = archive.read(prefix + filename)
            assert _sha(raw) == digest
            subsets[filename] = raw
        for season, team_id, people in [
            ("2023-24", LAL, PEOPLE),
            ("2024-25", BOS, {1628369: "Jayson Tatum"}),
        ]:
            teams[season] = pd.read_csv(io.BytesIO(subsets[f"{season}-{team_id}-team82.csv"]))
            players[season] = pd.read_csv(
                io.BytesIO(subsets[f"{season}-{team_id}-target-player-rows.csv"])
            )
            assert len(teams[season]) == teams[season].game_id.nunique() == 82
            for pid in people:
                audit = json.loads(archive.read(prefix + f"{season}-{pid}-coverage.json"))
                assert audit["runtime_exception"] is None
                assert audit["disposition"] in {
                    "qualified_incomplete_missing_evidence",
                    "qualified_complete_observed_population",
                }
                report = audit["runtime_report"]
                assert report["requested_games"] == report["observed_team_games"] == 82
                assert report["source_hashes"] == {
                    p: entries[p]["sha256"] for p in report["source_hashes"]
                }
                states[(season, pid)] = {
                    int(row["game_id"]): row["state"] for row in report["games"]
                }
    return states, teams, players, subsets


def _source_facts(request, directory, states):
    """Independent target arithmetic from literal Traditional rows and Summary inactives."""
    result, populations = [], {}
    for requirement in request["requirements"]:
        gid = requirement["game_id"]
        if gid not in populations:
            summary_endpoint = next(
                p["endpoint"]
                for p in requirement["proposed_sources"]
                if p["endpoint"] != "boxscoretraditionalv3"
            )
            documents, hashes = [], {}
            for endpoint in ("boxscoretraditionalv3", summary_endpoint):
                path = directory / "sources" / f"{endpoint}_{gid}.json"
                raw = path.read_bytes()
                documents.append(json.loads(raw))
                hashes[path.name] = _sha(raw)
            traditional = documents[0]["boxScoreTraditional"]
            assert int(traditional["gameId"]) == int(gid)
            if summary_endpoint == "boxscoresummaryv2":
                table = next(
                    t for t in documents[1]["resultSets"] if t["name"] == "InactivePlayers"
                )
                assert len(table["headers"]) == len(set(table["headers"]))
                inactive = [
                    dict(zip(table["headers"], row, strict=True)) for row in table["rowSet"]
                ]
                summary = {
                    side: dict(
                        teamId=traditional[side]["teamId"],
                        inactives=[
                            dict(personId=p["PLAYER_ID"], original_summary_row=p)
                            for p in inactive
                            if int(p["TEAM_ID"]) == int(traditional[side]["teamId"])
                        ],
                    )
                    for side in ("homeTeam", "awayTeam")
                }
                assert all(
                    int(p["TEAM_ID"])
                    in {int(traditional[s]["teamId"]) for s in ("homeTeam", "awayTeam")}
                    for p in inactive
                )
            else:
                summary = documents[1]["boxScoreSummary"]
                assert int(summary["gameId"]) == int(gid)
            listed = [
                (int(d[side]["teamId"]), int(p["personId"]))
                for d, collection in ((traditional, "players"), (summary, "inactives"))
                for side in ("homeTeam", "awayTeam")
                for p in d[side][collection]
            ]
            assert len(listed) == len(set(listed)) == len({pid for _, pid in listed})
            populations[gid] = (traditional, summary, hashes, len(listed))
        traditional, summary, hashes, _ = populations[gid]
        key = request["season"], requirement["player_id"]
        assert states[key][int(gid)] == "unknown"
        fact = _original_fact(
            traditional, summary, player_id=requirement["player_id"], team_id=requirement["team_id"]
        )
        states[key][int(gid)] = fact["state"]
        result.append({**requirement, **fact, "source_hashes": hashes})
    return result, sum(row[3] for row in populations.values())


def _check_projection(projections, states, teams):
    assert {(row["season"], row["player_id"]) for row in projections} == set(states)
    for row in projections:
        sample = states[(row["season"], row["player_id"])]
        counts = Counter(sample.values())
        assert all(counts[key] == row[key] for key in ("played", "did_not_play", "unknown"))
        missed = {gid for gid, state in sample.items() if state == "did_not_play"}
        assert missed == set(row["did_not_play_game_ids"])
        team = teams[row["season"]]
        expected = team.loc[team.game_id.isin(missed)]
        home = set(
            expected.loc[
                expected.is_home.astype(str).str.lower().isin(["true", "1", "1.0"]), "game_id"
            ].astype(int)
        )
        assert home == set(row["home_dnp_game_ids"]) and len(home) == row["home_dnp"]
        record = row["without_record"]
        assert set(record["game_ids"]) == missed
        assert (
            len(expected),
            int(expected.wl.eq("W").sum()),
            int(expected.wl.eq("L").sum()),
            int(expected.pts.sum()),
        ) == tuple(record[k] for k in ("games", "wins", "losses", "points"))


def _check_staged_populations(root, qualification):
    for group in qualification["groups"]:
        season = {"lal-2023-24": "2023-24", "bos-2024-25": "2024-25"}[group["cohort"]]
        rows = pd.read_csv(root / f"raw/player_game_availability/{season}_regular_season.csv")
        rows = rows.loc[rows.game_id.eq(int(group["game_id"]))]
        expected = {(r["team_id"], r["player_id"]): r for r in group["listed_population"]}
        assert len(rows) == len(expected) == group["all_listed_rows"]
        assert set(zip(rows.team_id, rows.player_id)) == set(expected)
        assert rows.game_date.eq(group["game_date"]).all()
        for row in rows.itertuples():
            fact = expected[(row.team_id, row.player_id)]
            assert player_name_key(row.player_name) == player_name_key(fact["player_name"])
            assert row.participation_state == fact["source_state"]
            if row.participation_state == "played":
                assert row.source_minutes * 60 == pytest.approx(
                    float(fact["source_seconds"]), abs=1e-6
                )


def _stage_requests(tmp_path, lal_path, bos_path, lal_sources, bos_sources):
    """Each season is prepared independently from the same real published base."""
    stages = []
    for label, request_path, sources, season in (
        ("lal", lal_path, lal_sources, "2023-24"),
        ("bos", bos_path, bos_sources, "2024-25"),
    ):
        request = json.loads(request_path.read_bytes())
        assert request["base_generation"] == BASE
        assert request["base_manifest_sha256"] == BASE_MANIFEST
        assert request["season"] == season and request["season_type"] == "Regular Season"
        work = tmp_path / (label + "-stage")
        validation = build_stage(
            request_path,
            sources,
            work,
            tmp_path / (label + "-overlay"),
            candidate_sha=os.environ["VALIDATION_SHA"],
        )
        assert (
            validation["base_generation"] == BASE
            and validation["base_manifest_sha256"] == BASE_MANIFEST
        )
        stages.append((work / "data", validation))
    lal, bos = (row[1] for row in stages)
    assert set(lal["append_only"]) == {CSV, LEDGER}
    assert not lal["manifest_absent_creations"] and not bos["append_only"]
    assert set(bos["manifest_absent_creations"]) == {
        "raw/player_game_availability/2024-25_regular_season.csv",
        "raw/player_game_availability/2024-25_regular_season.imports.json",
    }
    shared = lal["base_file_hashes"].keys() & bos["base_file_hashes"].keys()
    assert all(lal["base_file_hashes"][p] == bos["base_file_hashes"][p] for p in shared)
    return stages


def _merge_roots(roots, work):
    """A shared path must contain identical bytes; neither stage can overwrite the other."""
    assert not work.exists()
    combined = work / "data"
    for root in roots:
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            assert not path.is_symlink()
            relative = path.relative_to(root)
            assert relative.as_posix() != "metadata/generation_manifest.json"
            target = combined / relative
            raw = path.read_bytes()
            if target.exists():
                assert target.read_bytes() == raw, f"Conflicting stage path: {relative}"
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
    validate_publication(combined)
    return combined


def _export_overlay(root, manifest, output, lal, bos):
    entries = {row["path"]: row for row in manifest["files"]}
    append = {**lal["append_only"], **bos["append_only"]}
    creations = bos["manifest_absent_creations"]
    assert not append.keys() & creations.keys()
    assert len(append) == len(creations) == 2
    output.mkdir()
    files = []
    for directory in ("raw/player_game_availability", SOURCES):
        for path in sorted((root / directory).iterdir()):
            relative, raw = path.relative_to(root).as_posix(), path.read_bytes()
            if relative in entries and _sha(raw) == entries[relative]["sha256"]:
                continue
            if relative in entries:
                assert relative in append, "Changed existing source authority"
            elif directory == "raw/player_game_availability":
                assert relative in creations, "Unregistered new availability table"
            target = output / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
            files.append(dict(path=relative, sha256=_sha(raw), size_bytes=len(raw)))
    assert {
        r["path"] for r in files if r["path"].startswith("raw/player_game_availability/")
    } == append.keys() | creations.keys()
    return dict(
        base_generation=BASE,
        base_manifest_sha256=BASE_MANIFEST,
        append_only=append,
        manifest_absent_creations=creations,
        overlay_files=files,
        production_writes=0,
        full_required_slice_accepted=False,
        publication_state="staged_only_no_writes",
    )


def _assert_finder(result, ids, *, route):
    if not ids:
        assert result.result_status == "no_result" and result.result_reason == "no_match", (
            result.metadata
        )
        return
    assert result.result_status == "ok" and result.route == route, result.metadata
    assert {int(row["game_id"]) for row in result.result.to_dict()["sections"]["finder"]} == ids


def _assert_missed_count_and_rows(query, ids, *, season, team, player, home_only):
    counted = execute_natural_query(query)
    assert counted.result_status == "ok" and counted.route == "game_finder", counted.metadata
    assert counted.result.to_dict()["sections"]["count"] == [{"count": len(ids)}]
    listed = execute_structured_query(
        "game_finder",
        season=season,
        team=team,
        without_player=player,
        home_only=home_only,
        limit=82,
    )
    _assert_finder(listed, ids, route="game_finder")
    return counted
