"""Offline reconciliation of retained NBA gamebooks with restored season data."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from nbatools.data.data_source import data_read_csv
from nbatools.pipeline.pull_player_game_availability import (
    backfill,
    validate_publication,
)

pytestmark = pytest.mark.needs_data


def _check_tatum_report(tmp_path):
    """Compare date, teams, points and inactive status against the official source."""
    import hashlib

    from nbatools.pipeline.player_game_availability_report import (
        _fetch_report_text,
        _inactives,
        _parse_sections,
        _score,
    )

    game_id = 22500702
    url = "https://statsdmz.nba.com/pdfs/20260201/20260201_MILBOS.pdf"
    evidence = tmp_path / "evidence"
    directory = evidence / "raw/player_game_availability_sources"
    # This existing helper retains untouched bytes and their receipt before any
    # date/team/score/target assertions. No identity/profile endpoint is called.
    text = _fetch_report_text(url, archive=directory)
    (directory / "20260201_MILBOS.extracted.txt").write_text(text)
    receipt = json.loads((directory / "20260201_MILBOS.json").read_text())
    raw = directory / receipt["raw_file"]
    assert receipt["source_url"] == url
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == receipt["sha256"]
    assert raw.stat().st_size == receipt["size_bytes"]

    canonical = {}
    for kind in ("games", "team_game_stats", "player_game_stats"):
        frame = data_read_csv(f"data/raw/{kind}/2025-26_regular_season.csv")
        selected = frame.loc[pd.to_numeric(frame.game_id).eq(game_id)]
        target = evidence / "canonical_selected" / kind / "2025-26_regular_season.csv"
        target.parent.mkdir(parents=True, exist_ok=True)
        selected.to_csv(target, index=False)
        canonical[kind] = selected
    games = canonical["games"]
    assert len(games) == 1
    game = games.iloc[0]
    assert str(game.game_date) == "2026-02-01"
    assert str(game.is_final).lower() in {"true", "1"}
    assert int(game.away_team_id) == 1610612749
    assert int(game.home_team_id) == 1610612738
    teams = canonical["team_game_stats"]
    assert len(teams) == 2
    assert dict(zip(teams.team_id.astype(int), teams.pts.astype(int))) == {
        1610612749: 79,
        1610612738: 107,
    }
    names, sections, lines = _parse_sections(text, "2026-02-01")
    assert [name.casefold() for name in names] == ["milwaukee bucks", "boston celtics"]
    assert [_score(section) for section in sections] == [79, 107]
    inactive = _inactives(lines)
    assert [team for team, _ in inactive] == ["Bucks", "Celtics"]
    tatum = [(name, reason) for name, reason in inactive[1][1] if name == "Tatum"]
    assert len(tatum) == 1, "The report must explicitly list Tatum in Boston's inactive section"


def test_retained_tatum_report_scope_on_pinned_data(tmp_path, monkeypatch):
    """Recheck the captured PDF against R2 without another upstream request."""
    from nbatools.pipeline import player_game_availability_report as report

    cache = (
        Path(__file__).resolve().parents[2]
        / "data/reference/sources/tatum-20260201"
        / "acquired_data/raw/player_game_availability_sources"
    )

    def offline(url, *, archive):
        return report._cached_report_text(url, cache, archive)

    def unexpected(*args, **kwargs):
        raise AssertionError("Retained-source validation must not fetch NBA endpoints")

    # R2 access uses boto3, not this NBA urllib fetch seam.
    monkeypatch.setattr(report.urllib.request, "urlopen", unexpected)
    monkeypatch.setattr(report, "_fetch_report_text", offline)
    _check_tatum_report(tmp_path)


def test_retained_qualified_game_imports_offline(tmp_path, monkeypatch):
    """Replay an already qualified full game, not just the new Tatum finding."""
    from nbatools.data.data_source import data_path
    from nbatools.data.participation_source_packs import (
        SOURCE_DIR,
        packed_sources_from_manifest,
        unpack_sources,
    )
    from nbatools.pipeline import player_game_availability_report as report

    root = tmp_path / "data"
    suffix = "2025-26_regular_season.csv"
    for kind in ("games", "team_game_stats", "player_game_stats"):
        destination = root / "raw" / kind / suffix
        destination.parent.mkdir(parents=True, exist_ok=True)
        data_read_csv(f"data/raw/{kind}/{suffix}").to_csv(destination, index=False)
    data_read_csv("data/raw/player_game_stats/2024-25_regular_season.csv").to_csv(
        root / "raw/player_game_stats/2024-25_regular_season.csv", index=False
    )
    cache = tmp_path / "retained"
    cache.mkdir()

    def read(relative):
        return data_path(relative).read_bytes()

    manifest = json.loads(read("metadata/generation_manifest.json"))
    physical, packed = packed_sources_from_manifest(manifest, read)

    def original(name):
        relative = f"{SOURCE_DIR}/{name}"
        if relative not in packed:
            return read(relative)
        return dict(unpack_sources(packed, physical, read, selected={relative}))[relative]

    receipt_name = "20260222_BOSLAL.json"
    original_receipt = original(receipt_name)
    receipt = json.loads(original_receipt)
    assert receipt["sha256"] == "17fa1bc44b172df7afcf2154a64fb39c6d1f26986941a8bf03b82d0fd553f1ec"
    (cache / receipt_name).write_bytes(original_receipt)
    (cache / receipt["raw_file"]).write_bytes(original(receipt["raw_file"]))
    expected = data_read_csv(f"data/raw/player_game_availability/{suffix}")
    expected = expected.loc[pd.to_numeric(expected.game_id).eq(22500823)].copy()

    def unexpected(*args, **kwargs):
        raise AssertionError("Offline import must not fetch NBA or identity endpoints")

    monkeypatch.setattr(report.urllib.request, "urlopen", unexpected)
    rows = backfill(
        "2025-26", root=root, source="report", cached_reports=cache, game_ids=[22500823]
    )
    validate_publication(root)
    assert len(rows) == len(expected) == 34
    # Every listed identity/state/comment/minute and source hash must reproduce
    # the previously qualified immutable-generation observation, not just totals.
    rows["game_id"] = rows.game_id.astype(int)
    expected["game_id"] = expected.game_id.astype(int)
    for column in ("source_comment", "identity_source_sha256"):
        rows[column] = rows[column].fillna("")
        expected[column] = expected[column].fillna("")
    keys = ["game_id", "team_id", "player_id"]
    pd.testing.assert_frame_equal(
        rows.sort_values(keys).reset_index(drop=True),
        expected.sort_values(keys).reset_index(drop=True),
        check_dtype=False,
    )
    archived = root / "raw/player_game_availability_sources" / receipt_name
    assert archived.read_bytes() == original_receipt
    print(
        "Offline retained full-game import: 34 exact qualified rows; no NBA fetches or production writes"
    )
