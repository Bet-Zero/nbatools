"""Controlled software tests; these fixtures certify no NBA source values."""

import asyncio
import json
import shutil
from pathlib import Path

import httpx
import pandas as pd
import pytest

from nbatools.api_handlers import query_result_to_payload
from nbatools.commands.aggregate_metrics import aggregate_metric_value
from nbatools.data_source import DataSourceConfigError, data_path, data_source_cache_key
from nbatools.development_data import MANIFEST, development_snapshot, sha256
from nbatools.query_output_snapshot import build_query_ui_snapshot
from nbatools.query_service import execute_natural_query, execute_structured_query
from tools.development_query import create_app
from tools.development_snapshot import intake, prepare

FIXTURE = Path("qa/fixtures/query_engine_sample")
RAW = "data/raw/player_game_stats/2025-26_regular_season.csv"


@pytest.fixture
def snapshot(tmp_path):
    source = tmp_path / "fixture-source"
    shutil.copytree(FIXTURE / "data", source / "data")
    frame = pd.read_csv(source / RAW)
    frame["fg_pct"] = frame.fgm / frame.fga
    frame["fg3_pct"] = frame.fg3m / frame.fg3a
    frame.to_csv(source / RAW, index=False)
    root = tmp_path / "v1"
    digest = prepare(
        source,
        root,
        version="controlled-v1",
        season="2025-26",
        season_type="Regular Season",
        scope="controlled fixture, 2025-26; not NBA evidence",
        source_evidence={"reference": str(FIXTURE), "sha256": sha256((FIXTURE / RAW).read_bytes())},
        backlog=tmp_path / "backlog",
        exceptions=["DQ-fixture-discrepancy"],
        fixture=True,
    )
    return root, digest


def test_flagged_rows_stay_in_average_filter_api_and_visible_output(snapshot):
    root, digest = snapshot
    raw = pd.read_csv(root / RAW)
    expected = raw.loc[raw.player_id.eq(2544) & raw.is_home.eq(1) & raw.pts.ge(25)]
    assert not expected.empty
    with development_snapshot(root, digest):
        result = execute_structured_query(
            "player_game_summary",
            player="LeBron James",
            season="2025-26",
            home_only=True,
            stat="pts",
            min_value=25,
        )
        payload = query_result_to_payload(result)
        summary = payload["result"]["sections"]["summary"][0]
        assert summary["games"] == len(expected)
        assert summary["pts_avg"] == pytest.approx(expected.pts.mean(), abs=0.001)
        assert payload["result"]["metadata"]["data_quality"]["state"] == "provisional"
        assert payload["result"]["metadata"]["data_quality"]["manifest_sha256"] == digest
        assert "DQ-fixture-discrepancy" in payload["notes"][0]
        assert "PROVISIONAL" in str(build_query_ui_snapshot(payload))
        natural = execute_natural_query("LeBron average points at home in 2025-26 with 25+ points")
        assert natural.result.to_dict()["sections"]["summary"][0]["pts_avg"] == summary["pts_avg"]

    async def request():
        transport = httpx.ASGITransport(app=create_app(root, digest))
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            response = await client.post("/query", json={"query": "LeBron stats in 2025-26"})
            assert response.status_code == 200
            assert (
                response.json()["result"]["metadata"]["data_quality"]["snapshot"] == "controlled-v1"
            )

    asyncio.run(request())


@pytest.mark.parametrize("environment", ["production", "prod", "preview"])
def test_production_rejects_same_snapshot_even_with_explicit_opt_in(
    snapshot, monkeypatch, environment
):
    root, digest = snapshot
    monkeypatch.setenv("ENVIRONMENT", environment)
    with pytest.raises(ValueError, match="isolated local"):
        with development_snapshot(root, digest):
            pass
    monkeypatch.setenv("NBATOOLS_DATA_ROOT", str(root))
    with pytest.raises(DataSourceConfigError, match="explicit local"):
        data_path(RAW)


def test_no_configuration_leak_mutation_or_missing_value_fill(snapshot, monkeypatch):
    root, digest = snapshot
    monkeypatch.setenv("NBATOOLS_DATA_ROOT", str(FIXTURE.resolve()))
    before = data_source_cache_key()
    with development_snapshot(root, digest):
        assert data_source_cache_key() != before
        assert aggregate_metric_value(pd.DataFrame({"pts": [23, 25]}), "pts") == 24
        assert aggregate_metric_value(pd.DataFrame({"pts": [23, None]}), "pts") is None
        assert (
            aggregate_metric_value(pd.DataFrame({"fgm": [2, None], "fga": [4, 4]}), "fg_pct")
            is None
        )
        with pytest.raises(FileNotFoundError):
            data_path("data/not-manifested.csv")
        (root / RAW).write_text("tampered")
        with pytest.raises(ValueError, match="bytes changed"):
            data_path(RAW)
    assert data_source_cache_key() == before


def test_failure_rerun_keeps_claim_and_resolution(tmp_path):
    failure = dict(
        dataset="player_game_stats",
        source_sha256="a" * 64,
        scope={"game_id": "controlled-game", "field": "pts"},
        check="source comparison",
        observed=0,
        expected=25,
        impact=["pts_avg"],
        evidence={"reference": "fixture"},
        next_evidence="controlled reviewed correction",
    )
    first = intake(tmp_path, failure)
    path = tmp_path / (first + ".json")
    document = json.loads(path.read_bytes())
    document["status"] = "claimed"
    document["claim"] = "fixture-worker"
    path.write_text(json.dumps(document))
    assert intake(tmp_path, failure) == first
    assert json.loads(path.read_bytes())["claim"] == "fixture-worker"
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_reviewed_correction_rebuilds_new_version_preserves_pinned_reader(snapshot, tmp_path):
    old, digest = snapshot
    old_bytes = (old / RAW).read_bytes()
    frame = pd.read_csv(old / RAW, dtype=str, keep_default_na=False)
    target = frame.loc[frame.player_id.eq("2544")].sort_values(["game_date", "game_id"]).iloc[0]
    correction = dict(
        author="controlled-test-author",
        base_manifest_sha256=digest,
        source_sha256=sha256(old_bytes),
        independent_review={
            "reviewer": "controlled-test-oracle",
            "reference": "synthetic test; not actual NBA review",
        },
        changes=[
            dict(
                key={k: target[k] for k in ["game_id", "player_id", "team_id"]},
                field="ast",
                before=target.ast,
                after=int(target.ast) + 2,
                evidence="controlled oracle",
            )
        ],
    )
    new = tmp_path / "v2"
    with development_snapshot(old, digest):
        original_key = data_source_cache_key()
        revised = prepare(
            old,
            new,
            version="controlled-v2",
            season="2025-26",
            season_type="Regular Season",
            scope="controlled correction; not NBA evidence",
            fixture=True,
            correction=correction,
            source_evidence={"reference": "controlled correction", "sha256": digest},
            backlog=tmp_path / "backlog",
            exceptions=["DQ-fixture-discrepancy"],
        )
        assert data_source_cache_key() == original_key
        assert data_path(RAW).read_bytes() == old_bytes
        with development_snapshot(new, revised):
            assert data_source_cache_key() != original_key
            updated = pd.read_csv(data_path(RAW))
            assert updated.ast.sum() == pd.to_numeric(frame.ast).sum() + 2
            features = pd.read_csv(
                new / "data/processed/player_game_features/2025-26_regular_season.csv"
            )
            next_game = (
                features.loc[features.player_id.eq(2544)]
                .sort_values(["game_date", "game_id"])
                .iloc[1]
            )
            assert next_game.ast_last_5 == int(target.ast) + 2
        assert data_path(RAW).read_bytes() == old_bytes
    duplicate = json.loads(json.dumps(correction))
    again = dict(duplicate["changes"][0])
    again["key"] = {k: int(v) for k, v in again["key"].items()}
    again["before"] = str(again["after"])
    again["after"] += 1
    duplicate["changes"].append(again)
    with pytest.raises(ValueError, match="conflict"):
        prepare(
            old,
            tmp_path / "duplicate",
            version="duplicate",
            season="2025-26",
            season_type="Regular Season",
            scope="controlled duplicate",
            source_evidence={"reference": "fixture", "sha256": digest},
            backlog=tmp_path / "backlog",
            exceptions=[],
            correction=duplicate,
        )
    assert not (tmp_path / "duplicate").exists()
    correction["changes"][0]["before"] = "999"
    with pytest.raises(ValueError, match="stale old"):
        prepare(
            old,
            tmp_path / "bad",
            version="bad",
            season="2025-26",
            season_type="Regular Season",
            scope="controlled",
            source_evidence={"reference": "fixture", "sha256": digest},
            backlog=tmp_path / "backlog",
            exceptions=[],
            correction=correction,
        )
    assert not (tmp_path / "bad").exists()
    assert sha256((old / MANIFEST).read_bytes()) == digest


def test_unknown_numeric_file_cannot_produce_partial_sum_or_average(snapshot, tmp_path):
    root, digest = snapshot
    # New controlled source version preserves a missing value and its failure.
    source = tmp_path / "unknown-source"
    shutil.copytree(root / "data", source / "data")
    (source / MANIFEST).unlink()  # a new declared source, not mutation of a pinned version
    frame = pd.read_csv(source / RAW)
    frame.loc[frame.player_id.eq(2544).idxmax(), "pts"] = None
    frame.to_csv(source / RAW, index=False)
    target = tmp_path / "unknown-version"
    unknown = prepare(
        source,
        target,
        version="unknown-controlled",
        season="2025-26",
        season_type="Regular Season",
        scope="controlled missing value",
        source_evidence={
            "reference": "controlled fixture",
            "sha256": sha256((source / RAW).read_bytes()),
        },
        backlog=tmp_path / "backlog",
        exceptions=["DQ-fixture-unknown"],
        fixture=True,
    )
    with development_snapshot(target, unknown):
        for query in [
            "LeBron average points in 2025-26",
            "How many points did LeBron score in 2025-26",
        ]:
            result = execute_natural_query(query)
            assert result.result_status == "no_result"
            assert result.result_reason == "no_data"
            assert result.metadata["data_quality"]["state"] == "provisional"
            assert not result.to_dict().get("sections")
    assert pd.read_csv(target / RAW).pts.isna().sum() == 1


def test_contract_failure_is_quarantined_and_registered_once(tmp_path):
    source = tmp_path / "bad-source"
    shutil.copytree(FIXTURE / "data", source / "data")
    frame = pd.read_csv(source / RAW)
    frame.loc[0, "game_id"] = 9999999999
    frame.to_csv(source / RAW, index=False)
    for version in ["bad-v1", "bad-v2"]:
        with pytest.raises(ValueError, match="identity outside catalog"):
            prepare(
                source,
                tmp_path / version,
                version=version,
                season="2025-26",
                season_type="Regular Season",
                scope="controlled corrupt identity",
                source_evidence={
                    "reference": "fixture",
                    "sha256": sha256((source / RAW).read_bytes()),
                },
                backlog=tmp_path / "backlog",
                exceptions=[],
            )
        assert not (tmp_path / version).exists()
    assert len(list((tmp_path / "backlog").glob("*.json"))) == 1


def test_selected_scope_and_path_aliases_are_explicit(snapshot, monkeypatch, tmp_path):
    from nbatools.data_source import data_glob

    root, digest = snapshot
    with development_snapshot(root, digest):
        assert data_glob("raw/player_game_stats/*.csv") == data_glob(
            "data/raw/player_game_stats/*.csv"
        )
        assert len(data_glob("raw/player_game_stats/*.csv")) == 1
        assert data_path(RAW) == data_path(RAW.removeprefix("data/"))
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(DataSourceConfigError, match="explicit local"):
        data_path(root / RAW)
    alias = tmp_path / "provisional-alias.csv"
    alias.symlink_to(root / RAW)
    with pytest.raises(DataSourceConfigError, match="explicit local"):
        data_path(alias)


@pytest.mark.parametrize(
    "key,value", [("VERCEL", "1"), ("VERCEL_ENV", "preview"), ("DATA_SOURCE", "r2")]
)
def test_hosted_and_remote_configuration_cannot_select_development(
    snapshot, monkeypatch, key, value
):
    root, digest = snapshot
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError, match="isolated local"):
        with development_snapshot(root, digest):
            pass


def test_failed_known_data_comparison_flows_to_backlog_and_flagged_query(snapshot, tmp_path):
    old, digest = snapshot
    raw = pd.read_csv(old / RAW)
    sample = raw.loc[raw.player_id.eq(2544)]
    target = sample.iloc[0]
    # Controlled source-oracle disagreement. Both are synthetic fixture values;
    # the retained report is intentionally usable but is not certified correct.
    observed, expected = int(target.ast), int(target.ast) + 2
    assert observed != expected
    item = intake(
        tmp_path / "backlog",
        dict(
            dataset="player_game_stats",
            source_sha256=sha256((old / RAW).read_bytes()),
            scope={
                "game_id": int(target.game_id),
                "team_id": int(target.team_id),
                "player_id": 2544,
                "field": "ast",
            },
            check="controlled independent source-count comparison",
            observed=observed,
            expected=expected,
            impact=["ast_avg", "ast_sum", "ast_last_5"],
            evidence={
                "reference": "controlled oracle; not NBA evidence",
                "base_manifest_sha256": digest,
            },
            next_evidence="reviewed controlled correction",
            snapshot="controlled-v1",
        ),
    )
    root = tmp_path / "flagged-comparison"
    flagged = prepare(
        old,
        root,
        version="controlled-flagged-comparison",
        season="2025-26",
        season_type="Regular Season",
        scope="controlled failed comparison",
        source_evidence={"reference": "controlled fixture", "sha256": digest},
        backlog=tmp_path / "backlog",
        exceptions=[item],
        fixture=True,
    )
    with development_snapshot(root, flagged):
        payload = query_result_to_payload(
            execute_natural_query("LeBron average assists in 2025-26")
        )
        assert payload["result_status"] == "ok"
        summary = payload["result"]["sections"]["summary"][0]
        assert summary["games"] == len(sample)
        assert summary["ast_sum"] == sample.ast.sum()  # flagged row was not omitted or corrected
        assert summary["ast_avg"] == pytest.approx(sample.ast.mean(), abs=0.001)
        quality = payload["result"]["metadata"]["data_quality"]
        assert item in quality["exceptions"] and quality["fixture"]
        assert not quality["numerical_acceptance"] and not quality["production_accepted"]
    entry = json.loads((tmp_path / "backlog" / (item + ".json")).read_bytes())
    assert (entry["observed"], entry["expected"], entry["status"]) == (observed, expected, "open")


def _small_guard_snapshot(tmp_path, family, rows):
    """Controlled byte-pinned input for the loader guard, not NBA evidence."""
    root = tmp_path / "guard"
    relative = f"data/raw/{family}/2026-27_regular_season.csv"
    target = root / relative
    target.parent.mkdir(parents=True)
    pd.DataFrame(rows).to_csv(target, index=False)
    manifest = dict(
        schema_version=1,
        quality="provisional",
        version="controlled-guard",
        scope="controlled guard regression; not NBA evidence",
        source_evidence={"reference": "controlled"},
        validation_reports={"initial": "failed"},
        exceptions=[],
        files={relative: sha256(target.read_bytes())},
    )
    path = root / MANIFEST
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(manifest))
    return root, sha256(path.read_bytes()), relative, target.read_bytes()


def test_optional_game_catalog_metadata_is_not_an_unknown_statistic(tmp_path):
    row = dict(
        game_id=22600143,
        home_team_id=1610612746,
        away_team_id=1610612747,
        is_final=1,
        game_date="2026-10-28",
        season="2026-27",
        season_type="Regular Season",
    )
    row.update(
        dict.fromkeys(
            (
                "game_datetime",
                "arena",
                "city",
                "attendance",
                "overtime_periods",
                "playoff_round",
                "series_id",
                "series_game_number",
            )
        )
    )
    root, digest, relative, raw = _small_guard_snapshot(tmp_path, "games", [row])
    with development_snapshot(root, digest):
        assert data_path(relative).read_bytes() == raw
        assert pd.read_csv(data_path(relative)).overtime_periods.isna().all()


@pytest.mark.parametrize(
    "overrides,allowed",
    [
        ({}, True),
        ({"site_type": "standard"}, False),
        ({"neutral_site": 0}, False),
        ({"home_away_designation_trusted": 1}, False),
        ({"home_team_id": 1610612743}, False),
        ({"away_team_id": 1610612754}, False),
        ({"team_b_id": 1610612743}, False),
        ({"team_b_id": None}, False),
        ({"team_b_id": 999}, False),
        ({"team_b_id": 1610612754.5}, False),
    ],
)
def test_games_only_allow_missing_roles_for_an_explicit_neutral_pair(tmp_path, overrides, allowed):
    from nbatools.development_data import DevelopmentDataUnavailable

    rows = [
        dict(
            game_id=22600189,
            team_a_id=1610612743,
            team_b_id=1610612754,
            home_team_id=None,
            away_team_id=None,
            site_type="neutral",
            neutral_site=1,
            home_away_designation_trusted=0,
        )
    ]
    rows[0].update(overrides)
    root, digest, relative, raw = _small_guard_snapshot(tmp_path, "games", rows)
    with development_snapshot(root, digest):
        if allowed:
            assert data_path(relative).read_bytes() == raw
            assert (
                pd.read_csv(data_path(relative))[["home_team_id", "away_team_id"]]
                .isna()
                .all()
                .all()
            )
        else:
            with pytest.raises(DevelopmentDataUnavailable, match="(?:home|away)_team_id"):
                data_path(relative)


@pytest.mark.parametrize(
    "state,minutes,allowed",
    [
        ("did_not_play", None, True),
        ("played", 12.5, True),
        ("played", None, False),
        ("unknown", None, False),
    ],
)
def test_only_explicit_nonparticipation_can_have_no_played_clock(tmp_path, state, minutes, allowed):
    from nbatools.development_data import DevelopmentDataUnavailable

    rows = [
        dict(
            game_id=22600143,
            team_id=1610612747,
            player_id=1629029,
            participation_state=state,
            source_minutes=minutes,
            source_comment=None,
            identity_source_sha256=None,
        )
    ]
    root, digest, relative, raw = _small_guard_snapshot(tmp_path, "player_game_availability", rows)
    with development_snapshot(root, digest):
        if allowed:
            assert data_path(relative).read_bytes() == raw
        else:
            with pytest.raises(DevelopmentDataUnavailable, match="source_minutes"):
                data_path(relative)


@pytest.mark.parametrize(
    "family,field",
    [
        ("games", "game_id"),
        ("games", "home_team_id"),
        ("team_game_stats", "pts"),
        ("team_game_period_stats", "off_rating"),
        ("player_game_availability", "player_id"),
    ],
)
def test_catalog_exception_does_not_whitelist_metrics_or_required_identity(tmp_path, family, field):
    from nbatools.development_data import DevelopmentDataUnavailable

    row = dict(
        game_id=22600143,
        home_team_id=1610612746,
        player_id=1629029,
        pts=103,
        off_rating=110,
        participation_state="played",
        source_minutes=12.5,
    )
    row[field] = None
    root, digest, relative, _ = _small_guard_snapshot(tmp_path, family, [row])
    with development_snapshot(root, digest):
        with pytest.raises(DevelopmentDataUnavailable, match=field):
            data_path(relative)
