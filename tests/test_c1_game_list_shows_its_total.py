"""A game list cut to its row limit says how many games matched (2026-12-08).

"Westbrook triple doubles in 2016-17" listed 25 of his 42 games and said
nothing, so the list read as the whole answer. Expected counts are the
fixture's LeBron James rows.
"""

import pytest

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _ask(query: str):
    from nbatools.query_service import execute_natural_query

    return execute_natural_query(query)


def test_a_cut_list_says_how_many_matched():
    # The fixture has 45 LeBron games with 20+ points in 2025-26.
    result = _ask("LeBron James games with 20 points 2025-26")
    assert result.result_status == "ok"
    assert len(result.result.to_dict()["sections"]["finder"]) == 25
    assert "25 of 45 matching games shown" in result.result.caveats


def test_a_team_list_says_how_many_matched():
    # The fixture has 29 Lakers games with 110+ points in 2025-26.
    result = _ask("Lakers games with 110 points in 2025-26")
    assert len(result.result.to_dict()["sections"]["finder"]) == 25
    assert "25 of 29 matching games shown" in result.result.caveats


@pytest.mark.parametrize(
    "query",
    [
        # A bound is not a ranking.
        "LeBron James games with at least 20 points 2025-26",
        "LeBron James games with a minimum of 20 points 2025-26",
    ],
)
def test_a_bounded_list_says_how_many_matched(query):
    result = _ask(query)
    assert "25 of 45 matching games shown" in result.result.caveats, query


def test_an_at_most_list_says_how_many_matched():
    # The fixture has 53 LeBron games with 30 or fewer points in 2025-26.
    result = _ask("LeBron James games with at most 30 points 2025-26")
    assert "25 of 53 matching games shown" in result.result.caveats


def test_a_date_ordered_list_says_which_games_are_shown():
    # "last 30 games with 20 points": the 30 most recent of his 2025-26
    # 20-point games (the fixture has 45) match; the default 25 are listed.
    result = _ask("LeBron James last 30 games with 20 points")
    assert "25 most recent of 30 matching games shown" in result.result.caveats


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
