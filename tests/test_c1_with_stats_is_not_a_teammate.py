""" "LeBron last 10 games with stats" answers (2026-12-08).

"with stats" was read as a teammate named "stats", so the question was
refused as an unresolved player. "Stats", "box scores" and "numbers" ask
for the numbers every game list already shows. A real teammate after "with",
or a misspelled name, still works as before.
"""

import pytest

from nbatools.commands._matchup_utils import (
    detect_unresolved_availability_player,
    detect_unresolved_player_summary_typo,
)
from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

DISPLAY_ASKS = [
    "lebron last 10 games with stats",
    "lebron last 10 games with his stats",
    "lebron last 10 games with full stats",
    "lebron last 10 games with the box scores",
    "lebron last 10 games with numbers",
    "lebron last 10 games with stat lines",
    "lebron last 10 games with details",
    "lebron last 10 games with the box score",
    "lebron last 10 games w/ stats",
]


@pytest.mark.parametrize("query", DISPLAY_ASKS)
def test_display_words_are_not_a_teammate(query):
    assert detect_unresolved_availability_player(query, mode="with") is None


@pytest.mark.parametrize(
    "query,fragment",
    [
        ("lebron last 10 games with stephen", "stephen"),
        ("lebron last 10 games with stats guy", "stats guy"),
    ],
)
def test_other_words_after_with_still_need_a_player(query, fragment):
    assert detect_unresolved_availability_player(query, mode="with") == fragment


def test_games_with_is_not_part_of_the_name():
    assert detect_unresolved_player_summary_typo("lebron games with stats") is None


def _last_dates(n: int) -> list[str]:
    frame = data_read_csv("raw/player_game_stats/2025-26_regular_season.csv")
    dates = frame.loc[frame["player_name"] == "LeBron James", "game_date"].astype(str)
    return sorted(d[:10] for d in dates)[-n:]


@pytest.mark.parametrize("query", DISPLAY_ASKS)
def test_the_last_10_games_are_shown(query):
    result = execute_natural_query(query)
    assert result.result_status == "ok", result.metadata
    assert result.metadata.get("player") == "LeBron James"
    assert not result.metadata.get("with_player")
    sections = result.result.to_dict()["sections"]
    rows = sections.get("game_log") or sections.get("finder")
    assert sorted(str(row["game_date"])[:10] for row in rows) == _last_dates(10)


def test_games_with_stats_shows_the_season():
    result = execute_natural_query("lebron games with stats")
    assert result.result_status == "ok", result.metadata
    sections = result.result.to_dict()["sections"]
    rows = sections.get("game_log") or sections.get("finder")
    assert len(rows) == len(_last_dates(10_000))


def test_a_teammate_is_still_a_teammate():
    result = execute_natural_query("lebron games with anthony davis")
    assert result.result_status == "ok"
    assert result.metadata.get("with_player") == "Anthony Davis"


def test_an_unknown_name_still_refuses():
    result = execute_natural_query("lebron with stephen stats")
    assert result.result_status == "no_result"
    assert "unresolved_player_availability" in result.metadata["unsupported_filters"]


def test_a_misspelled_subject_still_refuses():
    result = execute_natural_query("lebron jmes games with stats")
    assert result.result_status == "no_result"
    assert result.metadata["unsupported_filters"] == ["unresolved_player"]


def test_a_teammate_before_stats_is_read():
    # The typo check looks only at the name before "with", so a spelled-out
    # teammate is read as the filter.
    result = execute_natural_query("lebron with anthony davis stats")
    assert result.result_status == "ok"
    assert result.metadata.get("with_player") == "Anthony Davis"
