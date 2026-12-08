"""A famous or teammate last name as one side of a comparison (2026-12-08).

"compare lebron and jordan" means Michael Jordan; "who's better tatum or
brown" means Jaylen Brown, Tatum's teammate. Only as a comparison side: other
questions that contain the word keep their reading.
"""

import pytest

from nbatools.commands import _matchup_utils, entity_resolution

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _shared_names(monkeypatch, names: dict[str, list[str]]):
    real = _matchup_utils.resolve_player_in_query

    def resolve(text):
        if text.strip() in names:
            return entity_resolution.ResolutionResult(
                candidates=names[text.strip()], confidence="ambiguous"
            )
        return real(text)

    monkeypatch.setattr(_matchup_utils, "resolve_player_in_query", resolve)
    _matchup_utils._team_seasons.cache_clear()


_BROWNS = {"brown": ["Bruce Brown", "Jaylen Brown"]}
_JORDANS = {"jordan": ["DeAndre Jordan", "Michael Jordan"]}


@pytest.mark.parametrize("query", ["who's better tatum or brown", "compare tatum and brown"])
def test_a_teammates_last_name_reads_as_the_teammate(monkeypatch, query):
    # The fixture has Jaylen Brown and Jayson Tatum on BOS; no Bruce Brown.
    _shared_names(monkeypatch, _BROWNS)
    assert _matchup_utils.extract_player_comparison(query) == ("Jayson Tatum", "Jaylen Brown")


def test_no_teammate_of_that_name_stays_unclear(monkeypatch):
    # No Brown ever played with LeBron in the fixture (LAL only).
    _shared_names(monkeypatch, _BROWNS)
    assert _matchup_utils.extract_player_comparison("compare lebron and brown") == (None, None)


@pytest.mark.parametrize("query", ["compare lebron and jordan", "who's better lebron or jordan"])
def test_a_famous_last_name_reads_as_the_famous_player(monkeypatch, query):
    # Neither Jordan is in the fixture, so neither was LeBron's teammate.
    _shared_names(monkeypatch, _JORDANS)
    assert _matchup_utils.extract_player_comparison(query) == ("LeBron James", "Michael Jordan")


def test_a_teammate_comes_before_the_famous_default(monkeypatch):
    # A candidate who shared LeBron's fixture team (LAL) wins.
    _shared_names(monkeypatch, {"jordan": ["Austin Reaves", "Michael Jordan"]})
    assert _matchup_utils.extract_player_comparison("compare lebron and jordan") == (
        "LeBron James",
        "Austin Reaves",
    )


@pytest.mark.parametrize(
    "query",
    [
        # "with" is a with-player condition, not a second side.
        "compare tatum with brown",
        "compare tatum points with brown",
        "compare tatum with brown playing",
        # Two words after the name are not a bare last name.
        "compare lebron and jordan clarksn",
        # Not a comparison form.
        "tatum and brown stats",
        "tatum vs brown",
        # A with-form with a later "and" is still a with-player condition.
        "compare tatum with brown and without brown",
        "compare tatum with brown on and off",
        "compare tatum with brown and white",
        "compare tatum points with brown and assists",
        "compare tatum and brown with holiday",
    ],
)
def test_other_wordings_are_not_read(monkeypatch, query):
    _shared_names(monkeypatch, {**_BROWNS, **_JORDANS})
    assert _matchup_utils._teammate_comparison(query) == (None, None)


@pytest.mark.parametrize("query", ["compare tatum and brown", "compare lebron and jordan"])
def test_a_failed_season_read_does_not_guess(monkeypatch, query):
    # Not the teammate reading and not the famous default either.
    _shared_names(monkeypatch, {**_BROWNS, **_JORDANS})

    def fail(*args, **kwargs):
        raise OSError("unreadable")

    monkeypatch.setattr("nbatools.data_source.data_read_csv", fail)
    assert _matchup_utils.extract_player_comparison(query) == (None, None)


def test_jordan_outside_a_comparison_keeps_its_ambiguity(monkeypatch):
    monkeypatch.setattr(
        entity_resolution,
        "_get_player_index",
        lambda: {"jordan": ("DeAndre Jordan", "Michael Jordan")},
    )
    assert entity_resolution.resolve_player_in_query("jordan stats 2015-16").is_ambiguous


def test_the_teammate_comparison_is_answered(monkeypatch):
    _shared_names(monkeypatch, _BROWNS)
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("who's better tatum or brown in 2025-26")
    assert result.route == "player_compare", result.metadata
    assert result.result_status == "ok", result.metadata
    names = {row["player_name"] for row in result.result.to_dict()["sections"]["summary"]}
    assert names == {"Jayson Tatum", "Jaylen Brown"}
