"""The current season answers as an ordinary season on the published data.

Values were checked against the official box scores when the 2026-27 data
through December 4, 2026 was published.
"""

from datetime import date, timedelta

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.served_seasons]


@pytest.fixture(autouse=True)
def december_2026(monkeypatch):
    from nbatools.commands import _seasons

    monkeypatch.setattr(_seasons, "_detroit_today", lambda: date(2026, 12, 6))


def _ask(query):
    from nbatools.api_handlers import natural_query_payload

    return natural_query_payload(query)


@pytest.fixture
def current_team_games():
    from nbatools.data_source import data_read_csv

    return data_read_csv("raw/team_game_stats/2026-27_regular_season.csv")


def test_latest_season_is_the_current_season(current_team_games):
    from nbatools.commands import _seasons
    from nbatools.commands.freshness import compute_current_through

    assert _seasons.latest_served_season("Regular Season") == "2026-27"
    assert compute_current_through("2026-27") == str(current_team_games.game_date.max())[:10]


def test_calendar_window_keeps_both_dates_when_partially_covered(current_team_games):
    from nbatools.commands._seasons import request_calendar

    games = current_team_games
    with request_calendar(date(2026, 12, 8)):
        days = _ask("Lakers record over the past eight days")
        latest = _ask("Lakers record last four games")
    metadata = days["result"]["metadata"]
    assert (metadata["start_date"], metadata["end_date"]) == ("2026-12-01", "2026-12-08")
    if str(games.game_date.max())[:10] < "2026-12-08":
        assert days["result_status"] == "no_result"
        assert any("Only part of the requested" in note for note in days["notes"])
    else:
        assert days["result_status"] == "ok"
        span = games.loc[
            games.team_abbr.eq("LAL") & games.game_date.between("2026-12-01", "2026-12-08")
        ]
        record = days["result"]["sections"]["summary"][0]
        assert (record["games"], record["wins"]) == (len(span), int(span.wl.eq("W").sum()))
    lakers = games.loc[games.team_abbr.eq("LAL")].sort_values(["game_date", "game_id"]).tail(4)
    summary = latest["result"]["sections"]["summary"][0]
    assert summary["games"] == 4 and summary["wins"] == int(lakers.wl.eq("W").sum())
    assert {int(row["game_id"]) for row in latest["result"]["sections"]["game_log"]} == set(
        lakers.game_id
    )


@pytest.mark.parametrize(
    "query,fields",
    [
        ("Hawks points on December 4 2026", {"game_id": 22601202, "pts": 107}),
        ("LeBron James points on December 4 2026", {"player_id": 2544, "pts": 28}),
    ],
)
def test_current_season_box_scores(query, fields, current_team_games):
    result = _ask(query)
    assert result["result_status"] == "ok", result["notes"]
    assert result["current_through"] == str(current_team_games.game_date.max())[:10]
    (row,) = result["result"]["sections"]["finder"]
    assert {key: row[key] for key in fields} == fields


def test_this_season_and_last_season(current_team_games):
    current = _ask("Lakers record this season")
    assert current["result_status"] == "ok", current["notes"]
    assert current["result"]["metadata"]["season"] == "2026-27"
    assert current["current_through"] == str(current_team_games.game_date.max())[:10]
    lakers = current_team_games.loc[current_team_games.team_abbr.eq("LAL")]
    summary = current["result"]["sections"]["summary"][0]
    assert (summary["games"], summary["wins"]) == (len(lakers), int(lakers.wl.eq("W").sum()))

    last = _ask("Lakers record last season")
    assert last["result_status"] == "ok", last["notes"]
    row = last["result"]["sections"]["summary"][0]
    assert (row["games"], row["wins"], row["losses"]) == (82, 53, 29)


def test_span_reaching_the_current_season_is_answered():
    span = _ask("Lakers record from 2025-26 to 2026-27")
    assert span["result_status"] == "ok", span["notes"]
    assert span["result"]["sections"]["summary"][0]["games"] > 82


def test_what_the_current_season_lacks_is_refused_plainly(current_team_games):
    cutoff = date.fromisoformat(str(current_team_games.game_date.max())[:10])
    next_day = cutoff + timedelta(days=1)
    for query, message in (
        ("76ers turnovers on December 4 2026", "Full team turnover counts"),
        (f"Lakers record on {next_day.isoformat()}", "after the latest games loaded"),
    ):
        result = _ask(query)
        assert result["result_reason"] == "no_data", query
        assert not result["result"]["sections"]
        assert any(message in note for note in result["notes"]), result["notes"]
