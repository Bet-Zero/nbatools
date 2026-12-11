"""The kind of answer the wording asks for (scoreboard group 1).

- "how many points is Shai averaging" was read as a count and listed games.
- "LeBron points this season" and "Giannis rebounds last 5" listed games; a
  stat with no bar over a time frame asks for his average. The summary keeps
  the game log, so the games are still there.
- "Lakers last 10 games" and "how are the Knicks doing lately" listed games;
  how a team's stretch went is its record (with the game log).

Expected values are counted from the fixture.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

RAW = Path(__file__).resolve().parents[1] / "qa/fixtures/query_engine_sample/data/raw"
CURRENT = "2025-26"


def _season(kind: str) -> pd.DataFrame:
    frame = pd.read_csv(RAW / kind / f"{CURRENT}_regular_season.csv")
    return frame.sort_values(["game_date", "game_id"], ascending=False)


@pytest.mark.parametrize(
    "query",
    [
        f"how many points is LeBron James averaging in {CURRENT}",
        f"LeBron James points in {CURRENT}",
        f"what is LeBron James averaging in {CURRENT}",
    ],
)
def test_a_stat_over_a_season_is_his_average(query):
    games = _season("player_game_stats")
    games = games[games.player_name.eq("LeBron James")]
    result = execute_natural_query(query)
    assert result.route == "player_game_summary", result.route
    summary = result.result.to_dict()["sections"]["summary"][0]
    assert summary["games"] == len(games)
    assert summary["pts_avg"] == pytest.approx(games.pts.mean(), abs=0.05)


def test_a_stat_over_last_n_is_his_average_over_those_games():
    games = _season("player_game_stats")
    games = games[games.player_name.eq("Nikola Jokic") | games.player_name.eq("Nikola Jokić")]
    last5 = games.head(5)
    result = execute_natural_query("jokic rebounds last 5")
    assert result.route == "player_game_summary", result.route
    sections = result.result.to_dict()["sections"]
    assert sections["summary"][0]["reb_avg"] == pytest.approx(last5.reb.mean(), abs=0.05)
    assert sorted(int(r["game_id"]) for r in sections["game_log"]) == sorted(last5.game_id)


@pytest.mark.parametrize(
    "query",
    [
        "how many games did LeBron James score 30",  # a count
        "LeBron James games with 30 points",  # a bar
        "LeBron worst turnover games",  # a ranking of games
        "LeBron 4th quarter scoring",  # a period
    ],
)
def test_list_count_ranking_and_period_wording_stays_a_game_list(query):
    assert parse_query(query)["route"] == "player_game_finder"


@pytest.mark.parametrize(
    "query", ["Lakers last 10 games", "Lakers last 10", "how are the Lakers doing lately"]
)
def test_a_team_stretch_is_its_record(query):
    games = _season("team_game_stats")
    games = games[games.team_abbr.eq("LAL")].head(10)
    result = execute_natural_query(query)
    assert result.route == "team_record", result.route
    sections = result.result.to_dict()["sections"]
    summary = sections["summary"][0]
    assert (summary["wins"], summary["losses"]) == (
        int(games.wl.eq("W").sum()),
        int(games.wl.eq("L").sum()),
    )
    assert sorted(int(r["game_id"]) for r in sections["game_log"]) == sorted(games.game_id)


@pytest.mark.parametrize(
    "query",
    [
        "Lakers last 10 games summary",  # asks for a summary
        "list the Lakers last 10 games",  # asks for a list
        "Lakers last 10 games with 120 points",  # a bar
        "did the Lakers win last game",  # a yes/no
    ],
)
def test_team_summary_list_bar_and_yes_no_keep_their_routes(query):
    assert parse_query(query)["route"] != "team_record"


@pytest.mark.parametrize(
    "query",
    [
        "LeBron James averaged 30 points in how many games",
        # Ranking wording ranks his games.
        "LeBron most points this season",
        "LeBron max points this season",
        "LeBron biggest scoring nights this season",
        "LeBron fewest points this season",
    ],
)
def test_bars_and_rankings_are_not_turned_into_averages(query):
    assert parse_query(query)["route"] == "player_game_finder", query


def test_is_he_averaging_a_bar_is_his_whole_season_summary():
    # The question is his season average, so every game is summarised: never
    # only the games over the bar, which would report a made-up average
    # (review of PR #749).
    parsed = parse_query("is LeBron James averaging 25 points this season")
    assert parsed["route"] == "player_game_summary"
    assert parsed["route_kwargs"].get("min_value") is None


@pytest.mark.parametrize(
    "query",
    [
        "Lakers last 10 wins",
        "did the Lakers win their last 10",
        "who did the Lakers play last 10 games",
        "Lakers last 10 results",
    ],
)
def test_team_wording_about_the_games_themselves_keeps_the_list(query):
    assert parse_query(query)["route"] != "team_record", query
