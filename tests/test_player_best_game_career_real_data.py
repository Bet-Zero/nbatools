""" "kobe highest scoring game" on the pinned real data: his best regular
season game of all, worked out from the raw rows (81, 2006-01-22)."""

from __future__ import annotations

import pandas as pd
import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_kobe_highest_scoring_game():
    from nbatools.query_service import execute_natural_query

    rows = pd.concat(
        data_read_csv(f"raw/player_game_stats/{y}-{str(y + 1)[-2:]}_regular_season.csv")
        for y in range(1996, 2016)
    )
    kobe = rows[rows["player_name"] == "Kobe Bryant"]
    best = kobe.loc[kobe["pts"].idxmax()]
    executed = execute_natural_query("kobe highest scoring game")
    assert executed.result_status == "ok", (executed.result_reason, executed.metadata)
    top = executed.result.to_dict()["sections"]["finder"][0]
    assert top["pts"] == best["pts"]
    assert str(top["game_date"])[:10] == str(best["game_date"])[:10]
