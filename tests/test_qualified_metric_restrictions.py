"""Protect scoped results when a source qualifies some whole-game metrics."""

import pandas as pd
import pytest

from nbatools.commands import _natural_query_execution as execution
from nbatools.commands import _qualified_query as scoped
from nbatools.commands.structured_results import ComparisonResult

RECEIPT = {
    "season": "2026-27",
    "season_type": "Regular Season",
    "through": "2026-12-04",
    "source_as_of": "2026-12-05T11:30:23.302300+00:00",
    "validation": {
        "datasets": [
            {"name": name, "path": f"{name}.csv"}
            for name in ("games", "schedule", "team_game_stats", "player_game_stats")
        ],
    },
    "unqualified_metrics": {"team_game_stats": ["tov"]},
}


@pytest.mark.parametrize(
    "route,conditions",
    [
        ("game_summary", {"requested_metrics": ["pts", "tov"]}),
        ("team_record", {"conditions": [{"stat": "tov", "min_value": 10}]}),
        ("top_team_games", {"sort_by": "tov_avg"}),
        ("player_game_finder", {"conditions": [{"stat": "opponent_tov", "min_value": 10}]}),
    ],
)
def test_explicit_request_for_unqualified_team_turnovers_is_withheld(
    monkeypatch, route, conditions
):
    monkeypatch.setattr(scoped, "requested_slice", lambda _: RECEIPT)
    response = execution._execute_build_result(route, {"season": "2026-27", **conditions})
    assert response.result_reason == "no_data"
    assert response.metadata["data_scope"]["through"] == "2026-12-04"
    assert response.notes == [
        "Full team turnover counts lack qualified coverage for the snapshot through 2026-12-04."
    ]


@pytest.mark.parametrize(
    "route,player_restricted,expected_columns,expected_metric",
    [
        ("team_compare", False, {"pts_avg"}, ["pts_avg"]),
        ("player_compare", False, {"pts_avg", "tov_avg"}, ["tov_avg", "pts_avg"]),
        ("player_compare", True, {"pts_avg"}, ["pts_avg"]),
    ],
)
def test_implicit_results_only_show_qualified_turnover_fields(
    monkeypatch, route, player_restricted, expected_columns, expected_metric
):
    restrictions = dict(RECEIPT["unqualified_metrics"])
    if player_restricted:
        restrictions["player_game_stats"] = ["tov"]
    monkeypatch.setattr(
        scoped, "requested_slice", lambda _: dict(RECEIPT, unqualified_metrics=restrictions)
    )
    result = ComparisonResult(
        summary=pd.DataFrame([{"pts_avg": 100, "tov_avg": 10, "opponent_tov": 11}]),
        comparison=pd.DataFrame({"metric": ["tov_avg", "pts_avg"], "side": [10, 100]}),
    )
    monkeypatch.setattr(execution, "_execute_route_result", lambda *_: result)
    response = execution._execute_build_result(route, {"season": "2026-27"})
    assert set(response.summary.columns) == expected_columns
    assert list(response.comparison.metric) == expected_metric
    assert response.current_through == "2026-12-04"
    assert response.notes or response.caveats


def test_existing_cutoff_without_metric_restrictions_keeps_original_result(monkeypatch):
    original = {key: value for key, value in RECEIPT.items() if key != "unqualified_metrics"}
    monkeypatch.setattr(scoped, "requested_slice", lambda _: original)
    result = ComparisonResult(summary=pd.DataFrame([{"pts_avg": 100, "tov_avg": 10}]))
    monkeypatch.setattr(execution, "_execute_route_result", lambda *_: result)
    response = execution._execute_build_result("team_compare", {"season": "2026-27"})
    assert response.summary.to_dict("records") == [{"pts_avg": 100, "tov_avg": 10}]
    assert "unqualified_metrics" not in response.metadata["data_scope"]
