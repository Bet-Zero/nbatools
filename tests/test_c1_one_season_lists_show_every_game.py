"""A plain game list over one season, or a last-N window, shows every match.

"Westbrook triple doubles in 2016-17" is 42 games; a list cut to 25 could not
answer it. Lists over several seasons keep the 25 most recent and say so, and
ranked or top-N lists keep their own length.
"""

import pytest

from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _fixture_games(player: str, season: str, stat: str, at_least: int) -> int:
    frame = data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
    rows = frame[frame["player_name"] == player]
    return int((rows[stat] >= at_least).sum())


@pytest.mark.parametrize(
    "query,season",
    [
        ("jokic games with 10 rebounds", "2025-26"),
        ("jokic games with 10 rebounds in 2024-25", "2024-25"),
        ("list jokic games with 10+ rebounds in 2023-24", "2023-24"),
    ],
)
def test_one_season_list_shows_every_match(query, season):
    expected = _fixture_games("Nikola Jokić", season, "reb", 10)
    assert expected > 25  # longer than the old cut
    result = execute_natural_query(query)
    assert result.route == "player_game_finder", result.metadata
    assert len(result.result.to_dict()["sections"]["finder"]) == expected
    assert not result.result.metadata.get("row_limit_cut")
    assert not any("matching games shown" in caveat for caveat in result.result.caveats)


@pytest.mark.parametrize(
    "query,n",
    [
        ("jokic last 40 games with 5 rebounds", 40),
        ("jokic games with 5 rebounds last 30 games", 30),
    ],
)
def test_last_n_window_shows_all_of_it(query, n):
    # Jokic has 5+ rebounds in every fixture game, so every game in the window counts.
    frame = data_read_csv("raw/player_game_stats/2025-26_regular_season.csv")
    assert (frame[frame["player_name"] == "Nikola Jokić"]["reb"] >= 5).all()
    result = execute_natural_query(query)
    assert len(result.result.to_dict()["sections"]["finder"]) == n


def test_team_season_list_shows_every_game():
    frame = data_read_csv("raw/team_game_stats/2025-26_regular_season.csv")
    wins = int(((frame["team_abbr"] == "LAL") & (frame["wl"] == "W")).sum())
    assert wins > 25
    result = execute_natural_query("lakers wins in 2025-26")
    assert result.route == "game_finder"
    assert len(result.result.to_dict()["sections"]["finder"]) == wins


@pytest.mark.parametrize(
    "query,rows", [("top 10 jokic rebound games", 10), ("top 30 jokic rebound games", 30)]
)
def test_top_n_keeps_its_length(query, rows):
    result = execute_natural_query(query)
    assert len(result.result.to_dict()["sections"]["finder"]) == rows


def test_widening_to_every_season_caps_the_list_again(monkeypatch):
    # No fixture player widens past 25 games, so the second run is watched.
    import nbatools.query_service as service
    from nbatools.query_service import NoResult

    calls = []

    def fake_build(route, kwargs, extra_conditions):
        calls.append(dict(kwargs))
        return NoResult(query_class="finder", reason="no_match")

    monkeypatch.setattr(service, "_execute_build_result", fake_build)
    execute_natural_query("jokic games with 10 rebounds")
    first, widened = calls
    assert first["limit"] is None and first["season"] == "2025-26"
    assert widened["limit"] == 25 and widened["start_season"] == "1996-97"


def test_a_league_wide_season_list_stays_cut():
    # No player or team: a real season is thousands of such games.
    from nbatools.data_source import data_read_csv as read

    frame = read("raw/player_game_stats/2025-26_regular_season.csv")
    matched = int((frame["pts"] >= 20).sum())
    assert matched > 25
    result = execute_natural_query("games with 20 points in 2025-26")
    assert len(result.result.to_dict()["sections"]["finder"]) == 25
    assert any(f"of {matched} matching games shown" in c for c in result.result.caveats)


def test_sorted_by_date_does_not_cut_the_list():
    # Only the length: the date order itself is not applied yet (known gap).
    expected = _fixture_games("LeBron James", "2025-26", "pts", 20)
    result = execute_natural_query("LeBron James games with 20 points sorted by date 2025-26")
    assert len(result.result.to_dict()["sections"]["finder"]) == expected
