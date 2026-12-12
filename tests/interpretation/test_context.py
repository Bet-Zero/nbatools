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


@pytest.mark.parametrize(
    ("population", "field", "value"),
    [
        ("bench players", "role", "bench"),
        ("starters", "role", "starter"),
        ("rookies", "rookie", "yes"),
        ("non-rookies", "rookie", "no"),
        ("guards", "position", "G"),
        ("centers", "position", "C"),
        ("forwards", "position", "F"),
    ],
)
def test_player_population_is_not_an_opponent_or_measure(population, field, value):
    q = ask(f"Highest PPG among {population} in 2025-26 with at least 5 assists")
    assert q.subject == "player" and q.metric == "pts" and q.calculation == "average"
    assert (q.steps[0].field, q.steps[0].value) == (field, value)
    assert q.steps[1].stat == "ast" and q.steps[1].min_value == 5


def test_player_grain_team_summary_and_distinct_game_count():
    q = ask("2025–26 Boston games with a reserve scoring 20+")
    assert q == ask("2025–26 Boston games with a reserve scoring 20+ points")
    assert q.subject == "player" and q.group_by == "team" and q.calculation == "games"
    assert q.steps[0].value == "bench" and q.steps[1].stat == "pts" and q.steps[1].min_value == 20
    q = ask("How many games did Boston have with a bench player scoring 20+ in 2025-26?")
    assert q.group_by == "team" and q.calculation == "distinct_games"
    q = ask("Who had the most total points off the bench for Boston in 2025-26?")
    assert q.group_by == "player" and q.rank == "desc" and q.calculation == "total"
    assert ask("Luka PPG by role").groups == ("player", "role")
    assert ask("Luka total points as a starter").steps[0].value == "starter"
    assert (
        ask("Top players by assists with at least 3 years of experience").steps[0].stat
        == "experience_years"
    )
    with pytest.raises(Unsupported):
        ask("Highest PPG among point guards")


@pytest.mark.parametrize(
    ("predicate", "field", "value"),
    [
        ("against the East", "conference", "East"),
        ("vs Western Conference teams", "conference", "West"),
        ("against Atlantic division", "division", "Atlantic"),
        ("vs Southwest Division teams", "division", "Southwest"),
        ("against playoff teams", "playoff_team", "yes"),
        ("vs non-playoff teams", "playoff_team", "no"),
    ],
)
def test_opponent_populations_do_not_change_competition(predicate, field, value):
    q = ask(f"Lakers record {predicate} in 2025–26")
    assert q.subject == "team" and q.calculation == "record"
    assert q.season_type == "Regular Season"
    assert (q.steps[0].side, q.steps[0].field, q.steps[0].value) == ("opponent", field, value)


def test_historical_grouping_and_population():
    q = ask("Best record among Western Conference teams by division in 1996-97")
    assert q.groups == ("team", "division") and q.steps[0].side == "team"
    assert q.steps[0].value == "West"


def test_game_number_exclusion_stays_inside_the_round():
    q = ask("How many assists did Luka average in the 2025 Finals excluding Game 1?")
    assert (q.season, q.season_type, q.metric, q.calculation) == (
        "2024-25",
        "Playoffs",
        "ast",
        "average",
    )
    finals, exclusion = q.steps
    assert finals.field == "round" and finals.value == "Finals" and exclusion.op == "not"
    (number,) = exclusion.conditions
    assert number.stat == "series_game" and number.min_value == number.max_value == 1
    q = ask("How many Game 7s were played in the 2025 playoffs?")
    assert q.calculation == "distinct_games" and q.steps[0].stat == "series_game"
