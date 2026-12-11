""" "2 years ago", "three seasons ago", "last year" name a season (2026-12-08).

The words were ignored, so "Lakers record 2 years ago" and "Lakers record
last year" answered for the current season. They count back from the current season, as "last season"
does (one season ago). "since 2 years ago" runs through the current season.

The fixture's current season is 2025-26. Expected records are counted with
pandas from the fixture.
"""

import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


@pytest.mark.parametrize(
    "query,season",
    [
        ("lakers record 2 years ago", "2023-24"),
        ("lakers record two years ago", "2023-24"),
        ("lebron stats 2 seasons ago", "2023-24"),
        ("lebron stats from two seasons ago", "2023-24"),
        ("lebron points a year ago", "2024-25"),
        ("lebron games with 30 points 1 season ago", "2024-25"),
        # "last year" is the season before this one, as titles already read it.
        ("lakers record last year", "2024-25"),
        ("lebron 30 point games last year", "2024-25"),
    ],
)
def test_seasons_ago_name_one_season(query, season):
    parsed = parse_query(query)
    assert parsed["season"] == season
    assert parsed["route_kwargs"].get("season") == season


def test_since_seasons_ago_runs_to_now():
    parsed = parse_query("lakers record since 2 years ago")
    assert parsed["route_kwargs"].get("start_season") == "2023-24"
    assert parsed["route_kwargs"].get("end_season") == "2025-26"


def test_last_season_is_unchanged():
    assert parse_query("lakers record last season")["season"] == "2024-25"


def test_record_two_years_ago_is_2023_24():
    games = data_read_csv("raw/team_game_stats/2023-24_regular_season.csv")
    lakers = games[games["team_abbr"] == "LAL"]
    result = execute_natural_query("lakers record 2 years ago")
    assert result.result_status == "ok"
    summary = result.result.to_dict()["sections"]["summary"][0]
    assert (summary["wins"], summary["losses"]) == (
        int((lakers["wl"] == "W").sum()),
        int((lakers["wl"] == "L").sum()),
    )


def test_a_count_of_years_that_is_not_ago_is_unchanged():
    # "in the last 2 years" is a span word the parser already reads.
    kwargs = parse_query("lakers record over the last 2 years")["route_kwargs"]
    assert (kwargs.get("start_season"), kwargs.get("end_season")) == ("2024-25", "2025-26")


def test_seasons_ago_count_from_the_regular_season_like_last_season(monkeypatch):
    # In December the latest playoffs are a season behind the latest regular
    # season; "a year ago" and "last season" still name the same season.
    from nbatools.commands import _seasons

    monkeypatch.setattr(
        _seasons,
        "latest_served_season",
        lambda season_type: "2024-25" if season_type == "Playoffs" else "2025-26",
    )
    last = parse_query("celtics playoff record last season")["route_kwargs"]["season"]
    assert last == "2024-25"
    assert parse_query("celtics playoff record a year ago")["route_kwargs"]["season"] == last
    assert parse_query("celtics playoff record 2 years ago")["route_kwargs"]["season"] == "2023-24"


def test_a_year_ago_today_is_a_date_not_a_season():
    # That calendar day one year back (the fixture clock is 2026-04-12), in
    # that day's season.
    kwargs = parse_query("lebron stats a year ago today")["route_kwargs"]
    assert kwargs["start_date"] == kwargs["end_date"] == "2025-04-12"
    assert kwargs["season"] == "2024-25"


@pytest.mark.parametrize(
    "query",
    [
        "kobe stats his last year",
        "kobe's last year stats",
        "lebron last year of his contract",
    ],
)
def test_a_players_last_year_is_not_last_season(query):
    assert parse_query(query).get("season") != "2024-25"


@pytest.mark.parametrize(
    "query,span",
    [
        ("lebron stats since the trade two years ago", ("2023-24", "2025-26")),
        ("lebron stats from 3 years ago to last year", ("2022-23", "2024-25")),
        ("lebron stats since last year", ("2024-25", "2025-26")),
        ("lebron stats since last season", ("2024-25", "2025-26")),
    ],
)
def test_spans_with_seasons_ago_and_last_year(query, span):
    kwargs = parse_query(query)["route_kwargs"]
    assert (kwargs.get("start_season"), kwargs.get("end_season")) == span


@pytest.mark.parametrize(
    "query", ["lebron stats two years ago and last year", "lebron stats last season vs 2 years ago"]
)
def test_both_named_seasons_are_kept(query):
    assert parse_query(query).get("season_list") == ["2023-24", "2024-25"]


@pytest.mark.parametrize(
    "query,route",
    [
        ("last time lebron scored 40 since last season", "player_game_finder"),
        ("lakers first win against boston since last season", "game_finder"),
        ("last time lebron scored 40 since 2 years ago", "player_game_finder"),
        ("lakers first win against boston since two years ago", "game_finder"),
        ("when did lebron last score 40 since 2 years ago", "player_game_finder"),
    ],
)
def test_one_game_questions_are_not_turned_into_a_summary(query, route):
    assert parse_query(query)["route"] == route


@pytest.mark.parametrize(
    "query",
    [
        "lebron best game since the all-star break 2 years ago",
        "lebron stats since the finals 2 years ago",
        "lakers record since making the playoffs two years ago",
    ],
)
def test_since_a_landmark_seasons_ago_is_not_read_as_one_season(query):
    # A point inside that season: neither that season alone nor a span of
    # whole seasons, so the words are left as written.
    assert parse_query(query)["route_kwargs"].get("season") != "2023-24"


def test_since_the_start_of_a_season_ago_is_a_span():
    kwargs = parse_query("lebron stats since the start of the season 2 years ago")["route_kwargs"]
    assert (kwargs.get("start_season"), kwargs.get("end_season")) == ("2023-24", "2025-26")


def test_to_inside_the_clause_does_not_hide_since():
    kwargs = parse_query("lebron stats since moving to the lakers two years ago")["route_kwargs"]
    assert (kwargs.get("start_season"), kwargs.get("end_season")) == ("2023-24", "2025-26")


@pytest.mark.parametrize(
    "query",
    [
        "lebron stats more than 2 years ago",
        "lebron stats over two years ago",
        "lebron stats less than a year ago",
        "lebron stats a year ago on this day",
    ],
)
def test_bounds_and_dates_are_not_one_season(query):
    assert parse_query(query)["route_kwargs"].get("season") not in ("2023-24", "2024-25")


def test_last_n_years_ago_is_not_a_season_count():
    kwargs = parse_query("lebron stats in the last 2 years ago")["route_kwargs"]
    assert kwargs.get("last_n") is None
    assert (kwargs.get("start_season"), kwargs.get("end_season")) == ("2024-25", "2025-26")


def test_a_named_season_to_last_season_is_a_span():
    kwargs = parse_query("lebron stats 2022-23 to last season")["route_kwargs"]
    assert (kwargs.get("start_season"), kwargs.get("end_season")) == ("2022-23", "2024-25")


def _lebron_30_dates(seasons) -> list[str]:
    import pandas as pd

    frame = pd.concat(
        [data_read_csv(f"raw/player_game_stats/{s}_regular_season.csv") for s in seasons]
    )
    frame = frame[(frame["player_name"] == "LeBron James") & (frame["pts"] >= 30)]
    return sorted(str(d)[:10] for d in frame["game_date"])


@pytest.mark.parametrize(
    "query,seasons,pick",
    [
        # "since last season" runs through this season, not just last season.
        ("last time lebron scored 30 since last season", ("2024-25", "2025-26"), -1),
        # "since 2 years ago" starts at 2023-24, not at the first season in the data.
        ("first time lebron scored 30 since 2 years ago", ("2023-24", "2024-25", "2025-26"), 0),
        ("last time lebron scored 30 since 2 years ago", ("2023-24", "2024-25", "2025-26"), -1),
    ],
)
def test_one_game_since_a_relative_season_searches_that_span(query, seasons, pick):
    kwargs = parse_query(query)["route_kwargs"]
    assert (kwargs.get("start_season"), kwargs.get("end_season")) == (seasons[0], seasons[-1])
    result = execute_natural_query(query)
    rows = result.result.to_dict()["sections"]["finder"]
    assert len(rows) == 1
    assert str(rows[0]["game_date"])[:10] == _lebron_30_dates(seasons)[pick]


@pytest.mark.parametrize(
    "query",
    [
        "last time lebron and ad both scored 30 since last season",
        "first time lebron and ad both scored 30 since last season",
        "last time lebron and ad each scored 30 since last season",
    ],
)
def test_group_wording_is_not_answered_for_one_player(query):
    # Two players in the same game is not answered here; it must not become
    # LeBron's games alone.
    assert execute_natural_query(query).result_status != "ok"


@pytest.mark.parametrize(
    "query,scope",
    [
        ("games where lebron had both 30 points and 10 rebounds 2 years ago", ("2023-24", None)),
        (
            "lebron games with both 30 points and 10 assists since last season",
            ("2024-25", "2025-26"),
        ),
        ("lakers and celtics both won since last season", ("2024-25", "2025-26")),
    ],
)
def test_both_outside_a_one_game_question_keeps_the_season(query, scope):
    kwargs = parse_query(query)["route_kwargs"]
    if scope[1] is None:
        assert kwargs.get("season") == scope[0]
    else:
        assert (kwargs.get("start_season"), kwargs.get("end_season")) == scope
