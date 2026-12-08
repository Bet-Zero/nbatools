""" "how many times have A beaten B in the playoffs" counts series won.

Owner-delegated decision (2026-12-08): a fan asking how many times one team
beat another in the Finals or playoffs means series, so the question is the
two teams' playoff history, with each series' winner and the series count.
"how many Finals games" stays a game count.
"""

import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _fixture_wins(team: str, opponent: str) -> int:
    frame = data_read_csv("raw/team_game_stats/2025-26_playoffs.csv")
    rows = frame[(frame["team_abbr"] == team) & (frame["opponent_team_abbr"] == opponent)]
    rows = rows[~rows["game_id"].astype(str).str.zfill(10).str.startswith("005")]  # play-in
    return int((rows["wl"] == "W").sum())


@pytest.mark.parametrize(
    "query",
    [
        "how many times have the lakers beaten the nuggets in the playoffs",
        "how many times did the lakers beat the nuggets in the playoffs",
        "How many times have the Lakers beaten the Nuggets in the postseason?",
    ],
)
def test_series_wins_question_is_the_playoff_history(query):
    lal, den = _fixture_wins("LAL", "DEN"), _fixture_wins("DEN", "LAL")
    assert lal >= 4 > den  # the fixture has one finished LAL-DEN series
    result = execute_natural_query(query)
    assert result.route == "playoff_matchup_history", result.metadata
    assert result.result_status == "ok"
    sections = result.result.to_dict()["sections"]
    lakers, nuggets = sections["summary"]
    assert (lakers["wins"], lakers["series_won"]) == (lal, 1)
    assert (nuggets["wins"], nuggets["series_won"]) == (den, 0)
    assert [row["series_winner"] for row in sections["comparison"]] == ["LAL"]
    assert "series won: LAL 1, DEN 0" in result.result.caveats
    assert "wins_only" not in (result.metadata.get("unsupported_filters") or [])


def test_never_met_in_the_finals_is_zero():
    result = execute_natural_query(
        "how many times have the lakers beaten the nuggets in the finals"
    )
    assert result.route == "playoff_matchup_history"
    assert result.result.to_dict()["sections"]["count"] == [{"count": 0}]


@pytest.mark.parametrize(
    "query",
    [
        # Games, not series.
        "how many finals games have the warriors beaten the cavs",
        "how many playoff games have the lakers beaten the nuggets",
        # No playoff wording: regular-season wins over them.
        "how many times have the lakers beaten the nuggets",
    ],
)
def test_game_wordings_stay_game_counts(query):
    assert parse_query(query)["route"] == "game_finder"


def test_the_plain_history_wording_also_counts_series():
    result = execute_natural_query("lakers vs nuggets playoff history")
    lakers, nuggets = result.result.to_dict()["sections"]["summary"]
    assert (lakers["series_won"], nuggets["series_won"]) == (1, 0)
