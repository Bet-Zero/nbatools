"""A game list cut to its row limit says how many games matched (2026-12-08).

"Westbrook triple doubles in 2016-17" listed 25 of his 42 games and said
nothing, so the list read as the whole answer. Expected counts are the
fixture's LeBron James and Lakers rows. Since the same day a one-season list
is shown whole, so the cut cases span several seasons.
"""

import pytest

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


_SEASONS = ("2023-24", "2024-25", "2025-26")
_SPAN = "from 2023-24 to 2025-26"


def _ask(query: str):
    from nbatools.query_service import execute_natural_query

    return execute_natural_query(query)


def _player_games(test, seasons=_SEASONS) -> int:
    from nbatools.data_source import data_read_csv

    total = 0
    for season in seasons:
        frame = data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
        rows = frame[frame["player_name"] == "LeBron James"]
        total += int(test(rows).sum())
    return total


def _lakers_games(test, seasons=_SEASONS) -> int:
    from nbatools.data_source import data_read_csv

    total = 0
    for season in seasons:
        frame = data_read_csv(f"raw/team_game_stats/{season}_regular_season.csv")
        total += int(test(frame[frame["team_abbr"] == "LAL"]).sum())
    return total


# A list over several seasons is cut to 25 and says how many matched. One
# season, or a last-N window, is shown whole (2026-12-08).


def test_a_cut_list_says_how_many_matched():
    matched = _player_games(lambda rows: rows["pts"] >= 20)
    assert matched > 25
    result = _ask(f"list LeBron James games with 20 points {_SPAN}")
    assert result.result_status == "ok"
    assert len(result.result.to_dict()["sections"]["finder"]) == 25
    assert f"25 of {matched} matching games shown" in result.result.caveats


def test_a_team_list_says_how_many_matched():
    matched = _lakers_games(lambda rows: rows["pts"] >= 110)
    assert matched > 25
    result = _ask(f"list Lakers games with 110 points {_SPAN}")
    assert len(result.result.to_dict()["sections"]["finder"]) == 25
    assert f"25 of {matched} matching games shown" in result.result.caveats


@pytest.mark.parametrize(
    "query",
    [
        # A bound is not a ranking.
        f"list LeBron James games with at least 20 points {_SPAN}",
        f"list LeBron James games with a minimum of 20 points {_SPAN}",
    ],
)
def test_a_bounded_list_says_how_many_matched(query):
    matched = _player_games(lambda rows: rows["pts"] >= 20)
    result = _ask(query)
    assert f"25 of {matched} matching games shown" in result.result.caveats, query


def test_an_at_most_list_says_how_many_matched():
    matched = _player_games(lambda rows: rows["pts"] <= 30)
    result = _ask(f"list LeBron James games with at most 30 points {_SPAN}")
    assert f"25 of {matched} matching games shown" in result.result.caveats


def test_a_date_ordered_list_says_which_games_are_shown():
    # No stat: the list is in date order, so the note names the most recent.
    matched = _player_games(lambda rows: rows["pts"] >= 0)
    assert matched > 25
    result = _ask(f"list LeBron James games {_SPAN}")
    assert len(result.result.to_dict()["sections"]["finder"]) == 25
    assert f"25 most recent of {matched} matching games shown" in result.result.caveats


@pytest.mark.parametrize(
    "query,season",
    [
        ("LeBron James games with 20 points 2025-26", "2025-26"),
        ("LeBron James games with at least 20 points 2024-25", "2024-25"),
    ],
)
def test_a_one_season_list_is_shown_whole(query, season):
    matched = _player_games(lambda rows: rows["pts"] >= 20, seasons=(season,))
    assert matched > 25
    result = _ask(query)
    assert len(result.result.to_dict()["sections"]["finder"]) == matched
    assert not any("matching games shown" in c for c in result.result.caveats)


def test_a_last_n_window_is_shown_whole():
    # "last 30 games with 20 points": the 30 most recent of his 2025-26
    # 20-point games match, and all 30 are listed.
    assert _player_games(lambda rows: rows["pts"] >= 20, seasons=("2025-26",)) >= 30
    result = _ask("LeBron James last 30 games with 20 points")
    assert len(result.result.to_dict()["sections"]["finder"]) == 30
    assert not any("matching games shown" in c for c in result.result.caveats)


@pytest.mark.parametrize(
    "query",
    [
        # A ranked few, or a number asked for, is cut by design.
        "Lakers biggest win",
        "LeBron James top 5 games",
        "LeBron James top 25 games",
        "LeBron James career high",
        "LeBron James worst scoring games 2025-26",
        "LeBron James lowest scoring games",
        "Lakers worst shooting games",
        # A count gives the full count.
        "how many games did LeBron score 20",
    ],
)
def test_a_ranked_or_counted_answer_says_nothing_extra(query):
    result = _ask(query)
    assert not any("matching games shown" in c for c in result.result.caveats), query


def test_a_whole_list_says_nothing_extra():
    result = _ask("LeBron James games with 40 points")
    assert not any("matching games shown" in c for c in result.result.caveats)
