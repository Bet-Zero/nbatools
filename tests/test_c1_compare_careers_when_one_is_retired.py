"""A comparison with no season covers careers when a player has no game this
season (2026-12-08): "compare lebron and jordan" compared LeBron's 18 games
with Jordan's 0."""

import pytest

from nbatools import query_service
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _curry_retired_this_season(monkeypatch):
    # The fixture has every player in every season; drop Curry's games from
    # the this-season run only.
    real = query_service._execute_build_result
    calls = []

    def run(route, kwargs, extra):
        result = real(route, kwargs, extra)
        calls.append(dict(kwargs))
        if kwargs.get("season") == "2025-26" and hasattr(result, "summary"):
            summary = result.summary.copy()
            summary.loc[summary["player_name"] == "Stephen Curry", "games"] = 0
            result.summary = summary
        return result

    monkeypatch.setattr(query_service, "_execute_build_result", run)
    return calls


def test_a_player_with_no_game_this_season_widens_to_careers(monkeypatch):
    calls = _curry_retired_this_season(monkeypatch)
    result = execute_natural_query("compare lebron and curry")
    assert [call.get("season") for call in calls] == ["2025-26", None]
    assert calls[1]["start_season"] == "1996-97"
    assert result.metadata["start_season"] == "1996-97"
    assert any("their careers since 1996-97" in n for n in result.metadata["notes"])
    games = dict(
        (row["player_name"], row["games"]) for row in result.result.to_dict()["sections"]["summary"]
    )
    assert games == {"LeBron James": 180, "Stephen Curry": 180}  # 60 fixture games x 3


@pytest.mark.parametrize(
    "query",
    [
        "compare lebron and curry in 2025-26",
        "compare lebron and curry last 5 games",
        # A filter can leave a side without games for another reason; the
        # comparison keeps its season rather than swap in careers.
        "compare lebron and curry vs the celtics",
        "compare lebron and curry in games with 40 points",
        "compare lebron and curry at home",
        "compare lebron and curry in wins",
        "lebron vs curry head to head",
    ],
)
def test_a_named_span_or_a_filter_is_kept(monkeypatch, query):
    calls = _curry_retired_this_season(monkeypatch)
    execute_natural_query(query)
    assert len(calls) == 1


def test_both_players_this_season_keeps_this_season():
    result = execute_natural_query("compare lebron and curry")
    assert result.metadata["season"] == "2025-26"
    assert not any("careers" in n for n in result.metadata.get("notes") or [])
