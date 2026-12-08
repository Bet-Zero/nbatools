"""A famous last name and a teammate's last name in a comparison (2026-12-08).

"compare lebron and jordan" means Michael Jordan; "who's better tatum or
brown" means Jaylen Brown, Tatum's teammate. Full names still win.
"""

import pytest

from nbatools.commands import _matchup_utils, entity_resolution

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def test_a_shared_famous_last_name_defaults_to_the_famous_player(monkeypatch):
    monkeypatch.setattr(
        entity_resolution,
        "_get_player_index",
        lambda: {"jordan": ("DeAndre Jordan", "Michael Jordan")},
    )
    result = entity_resolution.resolve_player_in_query("jordan")
    assert result.is_confident and result.resolved == "Michael Jordan"


def test_the_default_needs_the_famous_player_among_the_candidates(monkeypatch):
    monkeypatch.setattr(
        entity_resolution,
        "_get_player_index",
        lambda: {"jordan": ("Adonis Jordan", "DeAndre Jordan")},
    )
    assert entity_resolution.resolve_player_in_query("jordan").is_ambiguous


def _two_browns(monkeypatch):
    real = _matchup_utils.resolve_player_in_query

    def resolve(text):
        if text.strip() == "brown":
            return entity_resolution.ResolutionResult(
                candidates=["Bruce Brown", "Jaylen Brown"], confidence="ambiguous"
            )
        return real(text)

    monkeypatch.setattr(_matchup_utils, "resolve_player_in_query", resolve)
    _matchup_utils._team_seasons.cache_clear()


def test_a_teammates_last_name_reads_as_the_teammate(monkeypatch):
    # The fixture has Jaylen Brown and Jayson Tatum on BOS; no Bruce Brown.
    _two_browns(monkeypatch)
    assert _matchup_utils.teammate_reading("brown", "Jayson Tatum") == "Jaylen Brown"
    assert _matchup_utils.extract_player_comparison("who's better tatum or brown") == (
        "Jayson Tatum",
        "Jaylen Brown",
    )
    assert _matchup_utils.extract_player_comparison("compare tatum and brown") == (
        "Jayson Tatum",
        "Jaylen Brown",
    )


def test_no_teammate_of_that_name_stays_unclear(monkeypatch):
    # No Brown ever played with LeBron in the fixture (LAL only).
    _two_browns(monkeypatch)
    assert _matchup_utils.teammate_reading("brown", "LeBron James") is None
    assert _matchup_utils.extract_player_comparison("compare lebron and brown") == (None, None)


def test_the_teammate_comparison_is_answered(monkeypatch):
    _two_browns(monkeypatch)
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("who's better tatum or brown in 2025-26")
    assert result.route == "player_compare", result.metadata
    assert result.result_status == "ok", result.metadata
    names = {row["player_name"] for row in result.result.to_dict()["sections"]["summary"]}
    assert names == {"Jayson Tatum", "Jaylen Brown"}
