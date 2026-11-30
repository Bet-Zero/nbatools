"""Bounded official Final Box fallback for the blocked Golden State–Phoenix sides."""

import hashlib
import json
import os
from pathlib import Path

import pytest

from nbatools.commands.pipeline import player_game_availability_report as report
from nbatools.data_source import current_data_manifest_sha256, data_read_csv
from tests import cloud_official_gamebooks_real_data as transport

ROOT = Path(__file__).resolve().parents[1]
REQUEST = (
    ROOT
    / "working/nba-tools-completion-program/source-evidence/k08-structured/research"
    / "archive-2026-byte-index/golden-state-phoenix/official-final-box-request.json"
)
REQUEST_SHA = "1511e6b6b559596c17f6db2956efe3e709f5444db1c71d7619500792de9ac1b6"


def prepare(teams):
    raw = REQUEST.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == REQUEST_SHA
    request = json.loads(raw)
    assert request["limits"] == dict(
        sources=13,
        attempts_per_source=1,
        timeout_seconds=20,
        max_body_bytes=transport.LIMIT,
        aggregate_max_bytes=13 * transport.LIMIT,
        redirects=0,
        retries=0,
        metered_overage_usd=0,
    )
    assert len(request["sources"]) == len({case["game_id"] for case in request["sources"]}) == 13
    assert sum(len(case["unqualified_team_reasons"]) for case in request["sources"]) == 14
    for case in request["sources"]:
        assert case["game_id"].startswith("00225")
        rows = teams.loc[teams.game_id.eq(int(case["game_id"]))]
        assert len(rows) == 2 and set(rows.game_date) == {case["date"]}
        for side in ("away", "home"):
            (row,) = rows.loc[rows[f"is_{side}"].eq(1)].itertuples(index=False)
            assert (row.team_id, row.team_abbr, row.pts) == (
                case[f"{side}_team_id"],
                case[f"{side}_abbr"],
                case[f"{side}_points"],
            )
        assert set(map(int, case["unqualified_team_reasons"])) <= set(rows.team_id)
        stamp = case["date"].replace("-", "")
        assert case["url"] == (
            f"{report.SOURCE_ROOT}/{stamp}/{stamp}_{case['away_abbr']}{case['home_abbr']}.pdf"
        )
    return request


@pytest.mark.needs_data
@pytest.mark.engine
def test_capture_only_missing_golden_state_phoenix_final_boxes(monkeypatch):
    teams = data_read_csv("data/raw/team_game_stats/2025-26_regular_season.csv")
    request = prepare(teams)
    assert os.environ["NBATOOLS_DATA_GENERATION"] == request["base_generation"]
    assert current_data_manifest_sha256() == request["base_manifest_sha256"]
    monkeypatch.setattr(transport, "REQUEST_SHA", REQUEST_SHA)
    output = Path(os.environ["NBATOOLS_ACQUISITION_OUTPUT"]) / "gsw-phx-final-boxes"
    output.mkdir(parents=True, exist_ok=False)
    results = []
    for case in request["sources"]:
        directory = output / case["game_id"]
        try:
            receipt = transport.capture(case, directory)
            assert receipt["original_retained"] and receipt["pdf_parsed"]
        except Exception as exc:
            results.append(dict(game_id=case["game_id"], captured=False, error=type(exc).__name__))
        else:
            results.append(dict(game_id=case["game_id"], captured=True))
    (output / "capture-summary.json").write_text(
        json.dumps(
            dict(
                request_sha256=REQUEST_SHA,
                source_acceptance=False,
                production_writes=0,
                results=results,
            ),
            indent=2,
        )
        + "\n"
    )
    assert all(result["captured"] for result in results), results


@pytest.mark.needs_data
@pytest.mark.engine
def test_retain_w8_final_boxes_and_read_current_bucket_budget(capfd):
    """Transfer only the immutable public-evidence artifact, with no source retry."""
    import base64
    import io
    from zipfile import ZipFile

    import requests

    from nbatools.commands.pipeline.generation_publication import _resolve_r2_target
    from tools.r2_publication import bucket_budget, verify_pointer_manifest

    expected = "2586278e5ad767cbf7c9748b7c67a6c4bd4d9a4b66483b940a2981881a33cf35"
    url = "https://api.github.com/repos/Bet-Zero/nbatools/actions/artifacts/15349555469/zip"
    with requests.get(
        url,
        headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"]},
        timeout=30,
        stream=True,
    ) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_content(8192):
            data.extend(chunk)
            assert len(data) <= 400_000
    raw = bytes(data)
    assert len(raw) == 361_033 and hashlib.sha256(raw).hexdigest() == expected
    request = json.loads(REQUEST.read_bytes())
    with ZipFile(io.BytesIO(raw)) as archive:
        files = archive.infolist()
        names = {entry.filename for entry in files}
        assert len(names) == len(files) <= 110
        assert sum(entry.file_size for entry in files) <= 3_000_000
        assert all(not Path(name).is_absolute() and ".." not in Path(name).parts for name in names)
        assert all(
            name in {"summary.json", "junit.xml"}
            or name.startswith("acquired_data/gsw-phx-final-boxes/")
            for name in names
        )
        assert archive.testzip() is None
        summary = json.loads(archive.read("summary.json"))
        assert [
            summary[key] for key in ("selected", "executed", "passed", "failed", "skipped")
        ] == [1, 1, 1, 0, 0]
        assert summary["candidate_sha"] == "4a5fe726bb420d0978cec9d19487d98407727f0f"
        report_path = "acquired_data/gsw-phx-final-boxes/capture-summary.json"
        report = json.loads(archive.read(report_path))
        assert report["request_sha256"] == REQUEST_SHA and report["production_writes"] == 0
        assert all(row["captured"] for row in report["results"])
        assert {row["game_id"] for row in report["results"]} == {
            case["game_id"] for case in request["sources"]
        }
    output = Path(os.environ["NBATOOLS_ACQUISITION_OUTPUT"]) / "gsw-phx-custody"
    output.mkdir(parents=True, exist_ok=False)
    (output / "official-final-boxes-actions.zip").write_bytes(raw)
    encoded = base64.b64encode(raw).decode()
    with capfd.disabled():
        for index, offset in enumerate(range(0, len(encoded), 16_000)):
            print(f"W8_FINAL_BOX_CHUNK_{index:03d}={encoded[offset : offset + 16_000]}", flush=True)
        print(f"W8_FINAL_BOX_SHA256={expected}", flush=True)

    client, bucket = _resolve_r2_target(client=None, bucket_name=None, env=None, env_file=None)
    base = request["base_generation"]
    before, manifest, checksum = verify_pointer_manifest(client, bucket, base)
    assert checksum == request["base_manifest_sha256"]
    local = dict(
        file_count=len(manifest["files"]),
        total_bytes=sum(row["size_bytes"] for row in manifest["files"]),
    )
    policy = json.loads((ROOT / ".github/data-publication-packages.json").read_bytes())
    budget = bucket_budget(client, bucket, policy, local, candidate_write_bytes=0)
    after, _, after_checksum = verify_pointer_manifest(client, bucket, base)
    assert before == after and checksum == after_checksum
    inventory = dict(pointer=before, manifest_sha256=checksum, storage=budget, production_writes=0)
    (output / "storage-inventory.json").write_text(json.dumps(inventory, indent=2) + "\n")
    with capfd.disabled():
        print("W8_BUCKET_INVENTORY=" + json.dumps(inventory, sort_keys=True), flush=True)


def verify_grouped_answers(data_root, monkeypatch):
    import pandas as pd
    from fastapi.testclient import TestClient

    from nbatools.api import app
    from nbatools.data_source import reset_data_source_cache
    from nbatools.query_service import execute_natural_query, execute_structured_query
    from tests.test_lal_participation_stage_real_data import _assert_record

    generation = "availability-gsw-phx-team-2025-v1-20261130"
    base = data_root / "data/generations" / generation / "raw"
    suffix = "2025-26_regular_season.csv"
    teams = pd.read_csv(base / "team_game_stats" / suffix)
    players = pd.read_csv(base / "player_game_stats" / suffix)
    with monkeypatch.context() as local:
        local.setenv("DATA_SOURCE", "local")
        local.setenv("NBATOOLS_DATA_ROOT", str(data_root))
        local.delenv("NBATOOLS_DATA_GENERATION", raising=False)
        local.delenv("NBATOOLS_DATA_GENERATION_MANIFEST_SHA256", raising=False)
        reset_data_source_cache()
        client = TestClient(app)
        checks = []
        specs = [
            ("Warriors", 1610612744, "Stephen Curry", 201939, (24, 19, 5144), (13, 26, 4254)),
            ("Suns", 1610612756, "Devin Booker", 1626164, (37, 27, 7363), (8, 10, 1869)),
        ]
        for team, tid, name, pid, with_stats, without_stats in specs:
            matches = teams[teams.team_id.eq(tid)]
            assert len(matches) == 82
            seen = set(
                players.loc[
                    players.player_id.eq(pid) & players.team_id.eq(tid) & players.minutes.gt(0),
                    "game_id",
                ]
            )
            for condition, values in [("with", with_stats), ("without", without_stats)]:
                present = matches.game_id.isin(seen)
                expected = matches.loc[present if condition == "with" else ~present]
                assert (
                    expected.wl.eq("W").sum(),
                    expected.wl.eq("L").sum(),
                    expected.pts.sum(),
                ) == values
                query = f"{team} record {condition} {name} in 2025-26"
                natural = execute_natural_query(query)
                structured = execute_structured_query(
                    "team_record",
                    team=matches.team_abbr.unique().item(),
                    season="2025-26",
                    **{condition + "_player": name},
                )
                for result in (natural, structured):
                    assert result.route == "team_record" and result.result_status == "ok", (
                        result.metadata
                    )
                    answer = _assert_record(result.result.to_dict(), expected)
                    assert answer["season_start"] == answer["season_end"] == "2025-26"
                    assert answer["season_type"] == "Regular Season"
                response = client.post("/query", json={"query": query})
                assert response.status_code == 200 and response.json()["result_status"] == "ok"
                _assert_record(response.json()["result"], expected)
                checks.append(
                    dict(
                        query=query,
                        result=answer,
                        points=int(expected.pts.sum()),
                        game_ids=sorted(expected.game_id.tolist()),
                    )
                )
        richards = execute_natural_query("Suns record with Nick Richards on January 13 2026")
        assert richards.route == "team_record" and richards.result_status == "ok", richards.metadata
        expected = teams[teams.team_id.eq(1610612756) & teams.game_id.eq(22500564)]
        checks.append(
            dict(query=richards.query, result=_assert_record(richards.result.to_dict(), expected))
        )
    reset_data_source_cache()
    return checks


@pytest.mark.needs_data
@pytest.mark.engine
def test_qualified_grouped_golden_state_phoenix_against_exact_base(tmp_path, monkeypatch):
    from tools.prepare_team_appearance_package import prepare as prepare_package

    package = REQUEST.parent / "qualified"
    generation = "availability-gsw-phx-team-2025-v1-20261130"
    work = tmp_path / "packed"
    prepare_package(package, ROOT, work, generation)
    viewer = tmp_path / "viewer"
    viewer.mkdir()
    (viewer / "data").symlink_to(work / "validation", target_is_directory=True)
    checks = verify_grouped_answers(viewer, monkeypatch)
    output = Path(os.environ["NBATOOLS_ACQUISITION_OUTPUT"]) / "gsw-phx-approved-scope"
    output.mkdir(parents=True, exist_ok=False)
    (output / "answers.json").write_text(json.dumps(checks, indent=2) + "\n")
    for name in ("local-validation.json", "preparation-metrics.json"):
        (output / name).write_bytes((work / name).read_bytes())
