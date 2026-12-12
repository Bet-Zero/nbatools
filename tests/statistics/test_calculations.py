"""Shooting ratios over groups and seasons with unequal attempt counts."""

from __future__ import annotations

import pandas as pd
import pytest

from nbatools.pipeline.build_league_season_stats import run as build_league_season_stats
from nbatools.statistics.aggregate_metrics import (
    METRIC_DESCRIPTORS,
    AggregationKind,
    add_aggregate_metric_fields,
    aggregate_metric_value,
    compute_grouped_rate_metrics,
)


@pytest.fixture
def unequal_attempt_games() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "game_id": 1,
                "season": "2024-25",
                "wl": "W",
                "minutes": 30,
                "pts": 5,
                "fgm": 1,
                "fga": 1,
                "fg_pct": 1.0,
                "fg3m": 1,
                "fg3a": 1,
                "fg3_pct": 1.0,
                "ftm": 2,
                "fta": 2,
                "ft_pct": 1.0,
                "reb": 2,
                "ast": 3,
                "stl": 1,
                "blk": 0,
                "tov": 1,
                "plus_minus": 4,
                "efg_pct": 1.5,
                "ts_pct": 0.90,
            },
            {
                "game_id": 2,
                "season": "2024-25",
                "wl": "L",
                "minutes": 30,
                "pts": 0,
                "fgm": 0,
                "fga": 9,
                "fg_pct": 0.0,
                "fg3m": 0,
                "fg3a": 9,
                "fg3_pct": 0.0,
                "ftm": 0,
                "fta": 9,
                "ft_pct": 0.0,
                "reb": 4,
                "ast": 1,
                "stl": 0,
                "blk": 1,
                "tov": 2,
                "plus_minus": -4,
                "efg_pct": 0.0,
                "ts_pct": 0.0,
            },
        ]
    )


def test_metric_descriptors_distinguish_all_aggregation_kinds() -> None:
    assert METRIC_DESCRIPTORS["pts"].kind == AggregationKind.ADDITIVE
    assert METRIC_DESCRIPTORS["usg_pct"].kind == AggregationKind.AVERAGE_ONLY
    assert METRIC_DESCRIPTORS["ts_pct"].kind == AggregationKind.RATE_OF_TOTALS


def test_unequal_attempt_rates_use_totals_and_never_emit_sums(
    unequal_attempt_games: pd.DataFrame,
) -> None:
    row = add_aggregate_metric_fields(
        {},
        unequal_attempt_games,
        ["pts", "fg_pct", "fg3_pct", "ft_pct", "efg_pct", "ts_pct"],
        sum_metrics=["pts"],
    )

    assert row["pts_avg"] == 2.5
    assert row["pts_sum"] == 5.0
    assert row["fg_pct_avg"] == 0.1
    assert row["fg3_pct_avg"] == 0.1
    assert row["ft_pct_avg"] == 0.182
    assert row["efg_pct_avg"] == 0.15
    assert row["ts_pct_avg"] == 0.168
    assert not any(key.endswith("_pct_sum") for key in row)


def test_rate_metrics_cannot_be_requested_as_sums(
    unequal_attempt_games: pd.DataFrame,
) -> None:
    with pytest.raises(ValueError, match="cannot be summed: ts_pct"):
        add_aggregate_metric_fields(
            {},
            unequal_attempt_games,
            ["ts_pct"],
            sum_metrics=["ts_pct"],
        )


def test_grouped_rate_metrics_use_each_groups_totals(
    unequal_attempt_games: pd.DataFrame,
) -> None:
    source = pd.concat(
        [
            unequal_attempt_games,
            unequal_attempt_games.assign(season="2025-26", pts=[0, 5]),
        ],
        ignore_index=True,
    )

    grouped = compute_grouped_rate_metrics(source, "season", ["efg_pct", "ts_pct"])
    first = grouped.set_index("season").loc["2024-25"]

    assert first["efg_pct_avg"] == 0.15
    assert first["ts_pct_avg"] == 0.168


def test_league_season_pipeline_uses_total_makes_and_attempts(
    tmp_path,
    monkeypatch,
    unequal_attempt_games: pd.DataFrame,
) -> None:
    input_path = tmp_path / "data/raw/team_game_stats/2024-25_regular_season.csv"
    input_path.parent.mkdir(parents=True)
    unequal_attempt_games.to_csv(input_path, index=False)
    monkeypatch.chdir(tmp_path)

    build_league_season_stats("2024-25", "Regular Season")

    output = pd.read_csv(
        tmp_path / "data/processed/league_season_stats/2024-25_regular_season.csv"
    ).iloc[0]
    assert output["avg_fg3_pct"] == pytest.approx(0.1)


def test_missing_counts_and_undefined_rates_remain_unknown():
    from nbatools.statistics.player_advanced_metrics import compute_sample_tov_pct
    from nbatools.statistics.shooting import add_advanced_pct_columns

    incomplete = pd.DataFrame({"fgm": [None, 2], "fga": [3, 4], "fta": [0, 1]})
    assert aggregate_metric_value(incomplete, "fg_pct") is None
    assert compute_sample_tov_pct(incomplete) is None
    assert pd.isna(add_advanced_pct_columns(incomplete).iloc[0].fg_pct)
    no_shots = pd.DataFrame({"fgm": [0], "fga": [0]})
    assert aggregate_metric_value(no_shots, "fg_pct") is None
    assert pd.isna(add_advanced_pct_columns(no_shots, zero_attempts=None).iloc[0].fg_pct)
    assert add_advanced_pct_columns(no_shots).iloc[0].fg_pct == 0
