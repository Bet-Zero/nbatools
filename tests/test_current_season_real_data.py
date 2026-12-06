"""The current season answers as an ordinary season on the published data.

Values were checked against the official box scores when the 2026-27 data
through December 4, 2026 was published.
"""

from datetime import date

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.served_seasons]


@pytest.fixture(autouse=True)
def december_2026(monkeypatch):
    from nbatools.commands import _seasons

    monkeypatch.setattr(_seasons, "_detroit_today", lambda: date(2026, 12, 6))


def _ask(query):
    from nbatools.api_handlers import natural_query_payload

    return natural_query_payload(query)


def test_latest_season_is_the_current_season():
    from nbatools.commands import _seasons
    from nbatools.commands.freshness import compute_current_through

    assert _seasons.latest_served_season("Regular Season") == "2026-27"
    assert compute_current_through("2026-27") == "2026-12-04"


@pytest.mark.parametrize(
    "query,fields",
    [
        ("Hawks points on December 4 2026", {"game_id": 22601202, "pts": 107}),
        ("LeBron James points on December 4 2026", {"player_id": 2544, "pts": 28}),
    ],
)
def test_current_season_box_scores(query, fields):
    result = _ask(query)
    assert result["result_status"] == "ok", result["notes"]
    assert result["current_through"] == "2026-12-04"
    (row,) = result["result"]["sections"]["finder"]
    assert {key: row[key] for key in fields} == fields


def test_this_season_and_last_season():
    current = _ask("Lakers record this season")
    assert current["result_status"] == "ok", current["notes"]
    assert current["result"]["metadata"]["season"] == "2026-27"
    assert current["current_through"] == "2026-12-04"

    last = _ask("Lakers record last season")
    assert last["result_status"] == "ok", last["notes"]
    row = last["result"]["sections"]["summary"][0]
    assert (row["games"], row["wins"], row["losses"]) == (82, 53, 29)


def test_span_reaching_the_current_season_is_answered():
    span = _ask("Lakers record from 2025-26 to 2026-27")
    assert span["result_status"] == "ok", span["notes"]
    assert span["result"]["sections"]["summary"][0]["games"] > 82


@pytest.mark.parametrize(
    "query,message",
    [
        ("76ers turnovers on December 4 2026", "Full team turnover counts"),
        ("Lakers record after December 5 2026", "after the latest games loaded"),
    ],
)
def test_what_the_current_season_lacks_is_refused_plainly(query, message):
    result = _ask(query)
    assert result["result_reason"] == "no_data", query
    assert not result["result"]["sections"]
    assert any(message in note for note in result["notes"]), result["notes"]
