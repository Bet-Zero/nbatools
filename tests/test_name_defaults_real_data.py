"""Famous and teammate last names on the pinned real data (2026-12-08)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.mark.parametrize(
    "query,players",
    [
        ("compare lebron and jordan", ("LeBron James", "Michael Jordan")),
        # Public record: Jaylen Brown and Jayson Tatum are Celtics teammates.
        ("who's better tatum or brown", ("Jayson Tatum", "Jaylen Brown")),
        # Public record: DeAndre Jordan played for Denver with Jokic (2022-24).
        ("compare jokic and jordan", ("Nikola Jokić", "DeAndre Jordan")),
    ],
)
def test_a_last_name_in_a_comparison_reads_the_expected_player(query, players):
    from nbatools.commands.natural_query import parse_query

    parsed = parse_query(query)
    assert parsed["route"] == "player_compare"
    assert (parsed["player_a"], parsed["player_b"]) == players


@pytest.mark.parametrize(
    "query,player",
    [
        ("deandre jordan stats 2015-16", "DeAndre Jordan"),
        ("jordan clarkson stats 2024-25", "Jordan Clarkson"),
        ("michael jordan stats 1997-98", "Michael Jordan"),
    ],
)
def test_full_names_still_win(query, player):
    from nbatools.commands.natural_query import parse_query

    assert parse_query(query)["player"] == player
