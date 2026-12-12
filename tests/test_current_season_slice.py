"""The current season's fixed-cutoff slice is served as an ordinary season."""

import json

import pandas as pd
import pytest

from nbatools import qualified_slices
from nbatools.commands import _qualified_query as query
from nbatools.commands import _seasons
from nbatools.commands.freshness import (
    build_freshness_info,
    compute_current_through,
    manifest_entry,
)
from nbatools.data_source import (
    data_exists,
    data_glob,
    data_read_csv,
    reset_data_source_cache,
)

pytestmark = pytest.mark.served_seasons

SLICE = "qualified_slices/2026-27_regular_season"
GAMES = "raw/games/2026-27_regular_season.csv"
SCHEDULE = "raw/schedule/2026-27_regular_season.csv"


def _write_games(path, dates):
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "game_id": [f"00226{i:05d}" for i in range(len(dates))],
            "game_date": dates,
            "is_final": [1] * len(dates),
        }
    ).to_csv(path, index=False)


@pytest.fixture
def generation(tmp_path, monkeypatch):
    """A published generation holding 2025-26 and a 2026-27 slice through Dec 4."""
    monkeypatch.setenv("NBATOOLS_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("DATA_SOURCE", raising=False)
    monkeypatch.delenv("NBATOOLS_DATA_GENERATION", raising=False)
    data = tmp_path / "data"
    root = data / "generations" / "gen-a"
    _write_games(root / "raw/games/2025-26_regular_season.csv", ["2026-04-12"])
    _write_games(root / SLICE / GAMES, ["2026-10-21", "2026-12-04"])
    _write_games(root / SLICE / SCHEDULE, ["2026-10-21", "2026-12-04"])
    receipt = {
        "season": "2026-27",
        "season_type": "Regular Season",
        "through": "2026-12-04",
        "validation": {
            "validation_state": "passed",
            "validation_errors": [],
            "generation_id": "slice-gen",
            "generated_at": "2026-12-05T12:00:00+00:00",
            "datasets": [
                {
                    "name": name,
                    "path": path,
                    "layer": layer,
                    "required": True,
                    "validation": {"state": "passed", "errors": []},
                }
                for name, path, layer in (
                    ("games", GAMES, "raw"),
                    ("schedule", SCHEDULE, "raw"),
                    ("game_features", "processed/game_features/x.csv", "processed"),
                    ("player_game_stats", "raw/player_game_stats/x.csv", "raw"),
                )
            ],
        },
        "source_as_of": "2026-12-05T12:00:00+00:00",
    }
    (root / SLICE / "receipt.json").write_text(json.dumps(receipt))
    (data / "metadata").mkdir(parents=True)
    (data / "metadata/active_generation.json").write_text(json.dumps({"generation_id": "gen-a"}))

    checks = []

    def validate(receipt, season, kind):
        checks.append((season, kind))
        if receipt.get("broken"):
            raise ValueError("bad receipt")
        return {GAMES: "0" * 64, SCHEDULE: "0" * 64}

    monkeypatch.setattr(qualified_slices, "_validate_receipt", validate)
    reset_data_source_cache()
    _seasons.reset_latest_served_season_cache()
    yield root, checks
    reset_data_source_cache()
    _seasons.reset_latest_served_season_cache()


def test_slice_files_answer_ordinary_paths(generation):
    assert data_exists(GAMES)
    assert data_read_csv(GAMES)["game_date"].max() == "2026-12-04"
    assert [path.name for path in data_glob("raw/games/*_regular_season.csv")] == [
        "2025-26_regular_season.csv",
        "2026-27_regular_season.csv",
    ]


def test_current_season_is_the_latest_season_with_its_cutoff_date(generation):
    assert _seasons.latest_served_season("Regular Season") == "2026-27"
    assert _seasons.previous_season("2026-27") == "2025-26"
    assert compute_current_through("2026-27") == "2026-12-04"
    entry = manifest_entry("2026-27", "Regular Season")
    assert entry["validation_state"] == "passed"
    assert entry["raw_complete"] and entry["processed_complete"]


def test_receipt_is_checked_once_per_generation_not_per_read(generation):
    _, checks = generation
    for _ in range(5):
        assert data_exists(GAMES)
        data_read_csv(GAMES)
    assert len(checks) <= 2  # Reading the receipt, then mapping its files.


def test_current_box_score_absences_do_not_require_optional_reports(generation):
    scope = {"season": "2026-27", "season_type": "Regular Season"}
    for route, kwargs in (
        ("team_record", {"without_player": "Example Player"}),
        ("player_game_summary", {"without_player": "Example Player"}),
        ("game_finder", {"membership_player": "Example Player"}),
    ):
        coverage = query.query_scope(route, {**scope, **kwargs})
        assert coverage["through"] == "2026-12-04"
        assert "player_game_availability" not in coverage["qualified_datasets"]

    with pytest.raises(query.UnqualifiedRequest, match="Why players missed games"):
        query.query_scope(
            "team_record",
            {**scope, "without_player": "Example Player", "without_player_reason": "reported_rest"},
        )


@pytest.mark.parametrize(("missing", "status"), [((), "fresh"), (("0022601234",), "stale")])
def test_current_freshness_agrees_with_due_games(generation, monkeypatch, missing, status):
    from datetime import UTC, datetime

    from nbatools import readiness

    regular = readiness.SliceEvidence(
        season="2026-27",
        season_type="Regular Season",
        trusted=True,
        validation_state="passed",
        generation_id="gen-a",
        current_through="2026-12-04",
        expected_current_through="2026-12-04",
        schedule_complete=False,
        missing_due_game_ids=missing,
    )
    snapshot = readiness.ReadinessSnapshot("gen-a", True, None, regular, None)
    result = readiness.evaluate_readiness(snapshot, checked_at=datetime(2026, 12, 8, tzinfo=UTC))
    monkeypatch.setattr(readiness, "build_readiness_info", lambda **kwargs: result)
    info = build_freshness_info()
    assert info.status == info.seasons[0].status == status
    assert info.current_through == "2026-12-04"


def test_slice_with_a_failing_receipt_is_not_served(generation):
    root, _ = generation
    receipt = json.loads((root / SLICE / "receipt.json").read_text())
    (root / SLICE / "receipt.json").write_text(json.dumps({**receipt, "broken": True}))
    reset_data_source_cache()
    assert not data_exists(GAMES)
    assert _seasons.latest_served_season("Regular Season") == "2025-26"


def test_unversioned_local_data_has_no_slices(generation):
    root, _ = generation
    (root.parent.parent / "metadata/active_generation.json").unlink()
    reset_data_source_cache()
    assert qualified_slices.served_slices() == {}
    assert not data_exists(GAMES)
