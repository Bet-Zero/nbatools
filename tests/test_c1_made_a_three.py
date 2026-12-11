""" "How many consecutive games has Curry made a three" (2026-12-09).

"a three" / "a 3" read no condition: the streak question went to a plain
game list. It now means at least one three, as "1+ threes" does. Expected
counts come from the fixture with pandas.
"""

import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


@pytest.mark.parametrize(
    "query,route",
    [
        ("how many consecutive games has curry made a three", "player_streak_finder"),
        ("how many games in a row has curry made a 3", "player_streak_finder"),
        ("curry consecutive games with a three", "player_streak_finder"),
        ("curry longest streak of games with a made three", "player_streak_finder"),
        ("curry hit a three pointer in 10 straight games", "player_streak_finder"),
        ("curry games with a made three", "player_game_finder"),
    ],
)
def test_a_three_is_at_least_one_three(query, route):
    parsed = parse_query(query)
    kwargs = parsed["route_kwargs"]
    assert parsed["route"] == route
    # The streak reader's own "made_three" condition is the same thing.
    assert kwargs.get("special_condition") == "made_three" or (
        kwargs["stat"],
        kwargs["min_value"],
    ) == ("fg3m", 1.0)


@pytest.mark.parametrize(
    ("query", "same_as"),
    [
        # "has made": the run alive now.
        (
            "how many consecutive games has curry made a three",
            "curry current streak of 1+ threes",
        ),
        ("curry consecutive games with a three", "curry longest streak of 1+ threes"),
    ],
)
def test_same_streak_as_one_plus_threes(query, same_as):
    a = execute_natural_query(query)
    b = execute_natural_query(same_as)
    assert a.result_status == b.result_status == "ok"
    # The same run is the first row of both (its label may say "made_three").
    keys = ("player_name", "streak_length", "start_date", "end_date")
    rows = [x.result.to_dict()["sections"]["streak"][0] for x in (a, b)]
    assert [rows[0][k] for k in keys] == [rows[1][k] for k in keys]


def test_game_count_matches_the_fixture():
    games = data_read_csv("raw/player_game_stats/2025-26_regular_season.csv")
    expected = int(((games["player_name"] == "Stephen Curry") & (games["fg3m"] >= 1)).sum())
    result = execute_natural_query("curry games with a made three 2025-26")
    rows = result.result.to_dict()["sections"]["finder"]
    assert expected and len(rows) == expected


def test_did_he_make_a_three_last_game_is_a_yes_no_check():
    notes = parse_query("did curry make a three last game").get("notes") or []
    assert any(n.startswith("yes_no_last_game") and '"fg3m"' in n for n in notes)


@pytest.mark.parametrize(
    "query",
    ["lakers games with a three point lead", "curry had a 3 game streak"],
)
def test_other_threes_are_not_a_made_three(query):
    assert parse_query(query)["route_kwargs"].get("stat") != "fg3m"


@pytest.mark.parametrize(
    "query,stat,floor",
    [
        # "a three X game" is a bar on X.
        ("curry had a three block game", "blk", 3.0),
        ("curry with a three assist game", "ast", 3.0),
        ("curry had a three rebound game", "reb", 3.0),
    ],
)
def test_a_three_stat_game_keeps_its_stat(query, stat, floor):
    kwargs = parse_query(query)["route_kwargs"]
    assert (kwargs["stat"], kwargs["min_value"]) == (stat, floor)


@pytest.mark.parametrize(
    "query",
    [
        "lakers record with a 3 seed",
        "lakers record with a 3-1 lead",
        "lakers won with a three",
        "lakers had a three-peat",
        "lakers with a 3-0 start",
        "lakers with a 3 and d lineup",
        "lakers with a three guard lineup",
        "curry had a three year stretch",
        "curry made a three 10 times",
        "curry with a three on 1 attempt",
        "curry had a three and a dunk",
    ],
)
def test_other_threes_get_no_made_three_filter(query):
    kwargs = parse_query(query)["route_kwargs"]
    stats = [kwargs.get("stat")] + [c["stat"] for c in kwargs.get("conditions") or []]
    assert "fg3m" not in stats


@pytest.mark.parametrize(
    "query",
    ["lakers record with a 3 seed", "lakers won with a three"],
)
def test_team_threes_stay_refusals(query):
    assert execute_natural_query(query).result_status != "ok"


def test_games_with_a_three_and_a_bar():
    kwargs = parse_query("curry had a three and 5 assists")["route_kwargs"]
    assert [(c["stat"], c["min_value"]) for c in kwargs["conditions"]] == [
        ("fg3m", 1.0),
        ("ast", 5.0),
    ]


def test_games_with_a_three_list_matches_the_fixture():
    games = data_read_csv("raw/player_game_stats/2025-26_regular_season.csv")
    expected = int(((games["player_name"] == "Stephen Curry") & (games["fg3m"] >= 1)).sum())
    result = execute_natural_query("curry games with a three 2025-26")
    assert len(result.result.to_dict()["sections"]["finder"]) == expected


@pytest.mark.parametrize(
    "query",
    [
        # A shot that decided a game is not "games with a three".
        "lakers with a three for the win",
        "lakers won it with a three",
        "lakers beat the celtics with a three",
        "curry hit a three at the buzzer",
        "curry sealed it with a three",
        "lakers with a three in the series",
        "has curry made a three in 5 games",
    ],
)
def test_deciding_shots_get_no_made_three_filter(query):
    kwargs = parse_query(query)["route_kwargs"]
    stats = [kwargs.get("stat")] + [c["stat"] for c in kwargs.get("conditions") or []]
    assert "fg3m" not in stats


def test_in_wins_keeps_the_made_three():
    kwargs = parse_query("how many games has curry made a three in wins")["route_kwargs"]
    assert (kwargs["stat"], kwargs["min_value"], kwargs["wins_only"]) == ("fg3m", 1.0, True)


@pytest.mark.parametrize(
    "query",
    [
        # Win/loss filters are not a deciding shot.
        "curry games with a three in home wins",
        "curry games with a three in close wins",
        "curry games with a three in warriors wins",
        "curry games with a three against winning teams",
        "curry games with a three vs teams with a winning record",
    ],
)
def test_win_filters_keep_the_made_three(query):
    kwargs = parse_query(query)["route_kwargs"]
    assert (kwargs["stat"], kwargs["min_value"]) == ("fg3m", 1.0)


@pytest.mark.parametrize(
    "query",
    [
        # "to win" is a verb: still a deciding shot.
        "curry hit a three in the clutch to win",
        "curry hit a three in overtime to win",
        "curry hit a three in time to win",
        "curry hit a three in the corner to win the game",
        "curry hit a three in the game to win",
    ],
)
def test_to_win_is_still_a_deciding_shot(query):
    kwargs = parse_query(query)["route_kwargs"]
    stats = [kwargs.get("stat")] + [c["stat"] for c in kwargs.get("conditions") or []]
    assert "fg3m" not in stats
