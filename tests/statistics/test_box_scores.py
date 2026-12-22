"""Independent box score and rolling sample examples."""

import pandas as pd
import pytest

from nbatools.statistics.box_scores import double_digit_event, game_score
from nbatools.statistics.samples import non_overlapping_windows, rolling_totals
from nbatools.statistics.shooting import add_advanced_pct_columns


def test_calculation_hides_zero_attempt_sentinels_but_storage_round_trips():
    archived = pd.DataFrame(
        {
            "fgm": [0, 0, 2],
            "fga": [0, 3, 4],
            "fg_pct": [0, 0, 0.5],
            "fg3m": [0, 0, 0],
            "fg3a": [0, 0, 1],
            "fg3_pct": [0, 0, 0],
            "ftm": [0, 1, 0],
            "fta": [0, 1, 0],
            "ft_pct": [0, 1, 0],
            "pts": [0, 1, 4],
            "usg_pct": [0.0, None, 0.125],
        }
    )
    stored = add_advanced_pct_columns(archived)
    original = stored.copy()
    rows = add_advanced_pct_columns(stored, zero_attempts=None)
    assert rows.loc[0, ["fg_pct", "fg3_pct", "ft_pct", "efg_pct", "ts_pct"]].isna().all()
    assert rows.loc[1, "fg_pct"] == 0
    assert rows.loc[1, "ft_pct"] == 1
    assert pd.isna(rows.loc[1, "fg3_pct"])
    pd.testing.assert_series_equal(rows.usg_pct, archived.usg_pct)
    pd.testing.assert_frame_equal(stored, original)
    assert stored.loc[0, ["fg_pct", "fg3_pct", "ft_pct", "efg_pct", "ts_pct"]].eq(0).all()


def test_game_score_and_missing_inputs():
    frame = pd.DataFrame(
        [
            dict(
                pts=22,
                fgm=8,
                fga=17,
                fta=6,
                ftm=4,
                oreb=1,
                dreb=9,
                stl=2,
                ast=6,
                blk=1,
                pf=4,
                tov=3,
            )
        ]
    )
    assert game_score(frame).item() == pytest.approx(18.2)
    assert pd.isna(game_score(frame.drop(columns="tov")).item())


def test_multi_category_achievements_do_not_guess_missing_values():
    games = pd.DataFrame(
        {
            "pts": [20, 15, 11, 20],
            "reb": [10, 10, 9, 6],
            "ast": [10, 9, 0, 10],
            "stl": [1, 2, None, 2],
            "blk": [2, 9, 0, None],
        }
    )
    assert double_digit_event(games, "double_double").tolist() == [True, True, pd.NA, True]
    assert double_digit_event(games, "triple_double").tolist() == [True, False, False, pd.NA]


def test_rolling_samples_preserve_boundaries_missingness_and_disjoint_games():
    groups = ["team_id", "season"]
    games = pd.DataFrame(
        {
            "team_id": [1, 2, 1, 2, 1, 1],
            "season": [2024, 2024, 2024, 2024, 2024, 2025],
            "pts": [99, 100, 89, None, 101, 98],
        }
    )
    totals = rolling_totals(games, ["pts"], 2, group_by=groups)
    assert totals.pts.dropna().to_dict() == {2: 188, 4: 190}
    ranked = pd.DataFrame(
        {
            "team_id": [1, 1, 1, 2, 1],
            "season": [2024, 2024, 2025, 2024, 2024],
            "end": [4, 5, 4, 4, 2],
        }
    )
    chosen = non_overlapping_windows(ranked, 2, group_by=groups, end_position="end")
    assert chosen.index.tolist() == [0, 2, 3, 4]
