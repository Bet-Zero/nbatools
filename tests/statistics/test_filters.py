"""Controlled basketball examples for independent calculation helpers."""

import pandas as pd
import pytest

from nbatools.statistics.filters import (
    apply_stat_conditions,
    attach_margin_stats,
    attach_opponent_stats,
    attach_top_player_stats,
)
from nbatools.statistics.playoffs import (
    apply_series_situation_filter,
    extract_playoff_round,
    series_wins_needed,
)
from nbatools.statistics.samples import apply_last_n_sample, last_n_window_game_ids
from nbatools.statistics.streaks import best_runs_per_entity, compound_condition_mask


def test_last_two_qualifying_games_and_qualifiers_in_last_two_games():
    games = pd.DataFrame(
        {
            "game_id": ["0001", "0002", "0003"],
            "game_date": ["2024-01-01", "2024-01-02", "2024-01-03"],
            "pts": [30, 31, 5],
        }
    )
    window = last_n_window_game_ids(games, 2)
    hits = apply_stat_conditions(games, [{"stat": "pts", "min_value": 30}], {"pts": "pts"})
    assert apply_last_n_sample(hits, 2).game_id.tolist() == ["0002", "0001"]
    assert apply_last_n_sample(hits, 2, window).game_id.tolist() == ["0002"]
    with pytest.raises(ValueError, match="Outcome"):
        last_n_window_game_ids(games, 2, "W")


def test_game_margin_uses_the_team_score_instead_of_player_plus_minus():
    player = pd.DataFrame([dict(player_id=5, plus_minus=10, team_plus_minus=-3)])
    row = attach_margin_stats(player, ["win_margin", "loss_margin"]).iloc[0]
    assert row.loss_margin == 3 and pd.isna(row.win_margin)


def test_opponent_and_player_stats_join_only_the_correct_side():
    teams = pd.DataFrame(
        {
            "game_id": [1, 1],
            "team_id": [11, 12],
            "opponent_team_id": [12, 11],
            "opponent_team_abbr": ["BOS", "LAL"],
            "pts": [120, 98],
        }
    )
    joined = attach_opponent_stats(teams, "opponent_pts")
    condition = {"stat": "opponent_pts", "opponent_team": "BOS", "max_value": 99}
    assert apply_stat_conditions(
        joined, [condition], {"opponent_pts": "opponent_pts"}
    ).team_id.tolist() == [11]
    players = pd.DataFrame({"game_id": [1, 1, 1], "team_id": [11, 11, 12], "pts": [14, 25, 39]})
    assert attach_top_player_stats(teams, ["top_player_pts"], players).top_player_pts.tolist() == [
        25,
        39,
    ]
    with pytest.raises(ValueError, match="Missing"):
        attach_top_player_stats(teams, ["top_player_pts"], players.iloc[:2])


def test_unknown_turnovers_end_the_zero_turnover_streak():
    games = pd.DataFrame(
        {
            "game_id": [1, 2, 3, 4, 5],
            "team_id": [1] * 5,
            "game_date": pd.date_range("2024-01-01", periods=5),
            "tov": [0, 0, None, 0, 0],
        }
    )
    mask = compound_condition_mask(games, [{"stat": "tov", "max_value": 0}])
    [(latest, active)] = best_runs_per_entity(games, mask, "team_id")
    assert active and latest.game_id.tolist() == [4, 5]


def test_first_round_changed_format_after_2002():
    assert series_wins_needed("2001-02", "01") == 3
    assert series_wins_needed("2002-03", "01") == 4
    assert extract_playoff_round("42300401") == "04"
    games = pd.DataFrame(
        {
            "game_id": ["0040100101", "0040100102", "0040100103", "0040100104", "0040100105"],
            "team_id": [1] * 5,
            "opponent_team_id": [2] * 5,
            "season": ["2001-02"] * 5,
            "game_date": pd.date_range("2002-04-20", periods=5),
            "wl": list("WLWLW"),
        }
    )
    assert apply_series_situation_filter(games, games, "deciding").game_id.tolist() == [
        "0040100105"
    ]
