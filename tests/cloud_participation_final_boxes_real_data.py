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
