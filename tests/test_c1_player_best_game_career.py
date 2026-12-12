""" "Kobe highest scoring game" is his best game of all, like "Kobe career
high". It read as this season and found nothing for a retired player. A
named season or window keeps its own scope."""

import pytest

from nbatools.commands._seasons import resolve_career
from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.query, pytest.mark.fixture_data]


@pytest.mark.parametrize(
    "query",
    [
        "lebron highest scoring game",
        "lebron best scoring game",
        "lebron most points in a game",
        "curry most threes in a game",
        "lebron highest scoring game vs the celtics",
        "lebron highest scoring playoff game",
    ],
)
def test_a_players_best_game_is_his_career(query):
    kw = parse_query(query)["route_kwargs"]
    assert kw.get("season") is None
    season_type = kw.get("season_type") or "Regular Season"
    assert (kw["start_season"], kw["end_season"]) == resolve_career(season_type)


@pytest.mark.parametrize(
    "query,season",
    [
        ("lebron highest scoring game this season", "2025-26"),
        ("lebron highest scoring game in 2024-25", "2024-25"),
        ("lebron best games last season", "2024-25"),
        ("lebron highest scoring game of the year", "2025-26"),
        ("jokic best game so far", "2025-26"),
    ],
)
def test_a_named_season_keeps_its_scope(query, season):
    assert parse_query(query)["route_kwargs"]["season"] == season


def test_the_fixture_answer_is_his_top_scoring_game():
    import pandas as pd

    rows = pd.concat(
        pd.read_csv(
            f"qa/fixtures/query_engine_sample/data/raw/player_game_stats/{s}_regular_season.csv"
        )
        for s in ("2023-24", "2024-25", "2025-26")
    )
    lebron = rows[rows["player_name"] == "LeBron James"]
    result = execute_natural_query("lebron highest scoring game").to_dict()
    assert result["sections"]["finder"][0]["pts"] == lebron["pts"].max()
