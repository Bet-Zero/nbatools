""" "How many games in a row have the Lakers won" is the current streak
(2026-12-09).

It counted every Lakers win this season. With "have/has" it now asks for the
run alive at the latest game, as "Lakers current winning streak" does; "how
many in a row did they win in 2024-25" is the longest run that season.
Expected lengths are counted with pandas from the fixture.
"""

import pytest

from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _team_games(team: str, season: str = "2025-26"):
    games = data_read_csv(f"raw/team_game_stats/{season}_regular_season.csv")
    return games[games["team_abbr"] == team].sort_values("game_date")


def _current_run(flags) -> int:
    run = 0
    for flag in reversed(list(flags)):
        if not flag:
            break
        run += 1
    return run


def _longest_run(flags) -> int:
    best = run = 0
    for flag in flags:
        run = run + 1 if flag else 0
        best = max(best, run)
    return best


def _streak(query: str) -> dict:
    result = execute_natural_query(query)
    assert result.result_status == "ok", (query, result.result_reason)
    return result.result.to_dict()["sections"]["streak"][0]


@pytest.mark.parametrize(
    "query,team,outcome",
    [
        ("how many games in a row have the lakers won", "LAL", "W"),
        ("how many games have the lakers won in a row", "LAL", "W"),
        ("how many straight have the knicks won", "NYK", "W"),
        ("how many in a row have the celtics lost", "BOS", "L"),
    ],
)
def test_how_many_in_a_row_now_is_the_current_streak(query, team, outcome):
    expected = _current_run(_team_games(team)["wl"] == outcome)
    assert _streak(query)["streak_length"] == expected


def test_it_matches_the_current_streak_wording():
    assert _streak("how many games in a row have the lakers won") == _streak(
        "lakers current winning streak"
    )


def test_past_tense_in_a_season_is_the_longest_run():
    expected = _longest_run(_team_games("LAL", "2024-25")["wl"] == "W")
    assert _streak("how many games in a row did the lakers win in 2024-25")["streak_length"] == (
        expected
    )


def test_a_players_run_now():
    games = data_read_csv("raw/player_game_stats/2025-26_regular_season.csv")
    lebron = games[games["player_name"] == "LeBron James"].sort_values("game_date")
    expected = _current_run(lebron["pts"] >= 20)
    assert _streak("how many straight games has lebron scored 20")["streak_length"] == expected


def test_plain_how_many_wins_is_still_a_count():
    result = execute_natural_query("how many games have the lakers won")
    assert result.result_status == "ok"
    assert "count" in result.result.to_dict()["sections"]
