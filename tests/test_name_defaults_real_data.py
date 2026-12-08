"""Famous and teammate last names on the pinned real data (2026-12-08)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.mark.parametrize(
    "query,players",
    [
        ("compare lebron and jordan", ("LeBron James", "Michael Jordan")),
        # Public record: Jaylen Brown and Jayson Tatum are Celtics teammates.
        ("who's better tatum or brown", ("Jayson Tatum", "Jaylen Brown")),
        ("who's better this season tatum or brown", ("Jayson Tatum", "Jaylen Brown")),
        # DeAndre Jordan was LeBron's Lakers teammate (2021-22, public
        # record), yet a bare "jordan" is still Michael Jordan.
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


def test_comparing_with_a_retired_player_covers_careers():
    # Public record: Michael Jordan played 306 regular-season games from
    # 1996-97 on (82, 82, 60, 82). He has none this season, so the
    # comparison covers careers.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("compare lebron and jordan")
    assert result.result_status == "ok", result.metadata
    games = {
        row["player_name"]: row["games"] for row in result.result.to_dict()["sections"]["summary"]
    }
    assert games["Michael Jordan"] == 306
    assert games["LeBron James"] > 1500
