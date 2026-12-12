"""Calendar, player population and game situation interpretation independent of data."""

from datetime import date

import pytest

from nbatools.data.identity.alignment import CHI
from nbatools.data.seasons import request_calendar
from nbatools.interpretation import Clarification, Unsupported, translate


def ask(text):
    with request_calendar(date(2026, 12, 12)):
        return translate(text, resolver={"lebron": 1, "luka": 2, "davis": 3}.get)


@pytest.mark.parametrize(
    ("phrase", "field", "value"),
    [
        ("first round", "round", "First Round"),
        ("conference semifinals", "round", "Second Round"),
        ("conference finals", "round", "Conference Finals"),
        ("NBA Finals", "round", "Finals"),
        ("elimination games", "situation", "elimination"),
        ("close-out games", "situation", "closeout"),
        ("deciding games", "situation", "deciding"),
        ("winner-take-all games", "situation", "deciding"),
        ("clinchers", "situation", "clincher"),
    ],
)
def test_rounds_and_series_situations(phrase, field, value):
    q = ask(f"1996–97 Chicago record in {phrase}")
    assert q.season_type == "Playoffs" and q.team_ids == (CHI,)
    assert q.calculation == "record" and (q.steps[0].field, q.steps[0].value) == (field, value)


@pytest.mark.parametrize(
    ("phrase", "mode"),
    [
        ("playoff series won", "series_wins"),
        ("series losses", "series_losses"),
        ("playoff series", "series_count"),
        ("comeback series wins", "series_wins"),
        ("titles", "titles"),
        ("NBA Championships", "titles"),
        ("postseason appearances", "appearances"),
        ("longest playoff drought", "drought"),
    ],
)
def test_count_completed_series_and_postseason_results(phrase, mode):
    q = ask(f"Chicago {phrase} from 1996–97 through 1998–99")
    assert q.season_type == "Playoffs" and q.calculation == mode
    assert q.season == "1996-97" and q.end_season == "1998-99" and q.subject == "team"
    if "comeback" in phrase:
        assert q.steps[0].value == "comeback"


def test_team_title_is_distinct_from_a_player_appearance():
    q = ask("How many titles did Chicago win from 1996–97 through 1998–99?")
    assert q.calculation == "titles" and q.steps == ()
    q = ask("How many Finals appearances has LeBron made since 2010?")
    assert q.player_ids == (1,) and q.steps[0].value == "Finals" and q.calculation == "appearances"
    with pytest.raises(Unsupported):
        ask("How many championships did LeBron win since 2010?")


def test_playoff_game_number_has_exact_bounds_and_round_groups():
    q = ask("Luka total points in Game 7s by round in the 2024 playoffs")
    assert q.groups == ("player", "round") and q.season_type == "Playoffs"
    assert q.steps[0].stat == "series_game" and q.steps[0].min_value == q.steps[0].max_value == 7
    q = ask("Lakers record in opponent elimination games without Davis by series")
    assert q.steps[0].side == "opponent" and q.steps[1].player_id == 3
    assert q.groups == ("team", "series")
    with pytest.raises(Clarification):
        ask("Lakers regular season record in the Finals")
