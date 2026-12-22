"""No game files. A tiny resolver keeps side, scope and label interpretation explicit."""

from datetime import date

import pytest

from nbatools.data.identity.alignment import BOS, CHI, DAL, DEN, LAL, NYK, OKC, UTA
from nbatools.data.seasons import request_calendar
from nbatools.engine import PlayerGameRequest
from nbatools.interpretation import Clarification, Unsupported, translate

NAMES = {
    "lebron": 1,
    "lebron james": 1,
    "davis": 2,
    "anthony davis": 2,
    "reaves": 3,
    "luka doncic": 4,
    "luka": 4,
    "maxi kleber": 5,
    "tatum": 6,
    "jayson tatum": 6,
    "jokic": 7,
    "durant": 8,
    "kevin durant": 8,
    "head": 9,
    "dylan harper": 10,
    "wembanyama": 11,
}


def ask(text):
    with request_calendar(date(2026, 12, 12)):
        return translate(text, resolver=NAMES.get)


def test_paired_conditions_are_player_specific():
    for q in [
        "2025–26 Lakers games where LeBron James and Luka Dončić each scored at least 30",
        "LAL games with LeBron and Luka scoring 30+ points each in 2025–26",
        "Lakers games when both LeBron and Luka scored 30+ points in 2025–26",
        "Los Angeles Lakers games when LeBron scored at least 30 and Luka scored at least 30 points, 2025-26",
    ]:
        assert ask(q) == PlayerGameRequest(
            season="2025-26",
            season_type="Regular Season",
            subject="team",
            team_ids=[LAL],
            metric="pts",
            calculation="games",
            steps=[
                {"player_id": pid, "conditions": [{"stat": "pts", "min_value": 30}]}
                for pid in (1, 4)
            ],
        )
    multi = ask("Denver record when Jokić had at least 12 rebounds and 10+ assists")
    assert multi.team_ids == (DEN,)
    assert [s.stat for s in multi.steps[0].conditions] == ["reb", "ast"]
    event = ask("Denver record in Jokić triple-doubles in 2025-26")
    assert event.steps[0].conditions[0].stat == "triple_double"


@pytest.mark.parametrize(
    "words,state",
    [
        ("with Maxi Kleber", "with"),
        ("without Maxi Kleber", "without"),
        ("without Maxi Kleber playing", "without"),
        ("with Maxi Kleber not playing", "without"),
        ("when Maxi Kleber sits", "missed"),
        ("with Maxi Kleber out", "missed"),
        ("without Maxi Kleber while rostered", "missed"),
    ],
)
def test_team_presence(words, state):
    q = ask(f"Lakers record {words} in 2025-26")
    assert q.subject == "team" and q.team_ids == (LAL,) and q.group_by == "team"
    assert q.calculation == "record" and q.steps[0].player_id == 5 and q.steps[0].state == state


@pytest.mark.parametrize(
    "words,state",
    [
        ("with Davis and Reaves both out", "missed"),
        ("with Davis and Reaves missing", "missed"),
        ("with Davis and Reaves DNP", "without"),
        ("without Davis and Reaves", "without"),
    ],
)
def test_joint_absences(words, state):
    for who in ("Lakers record", "LeBron James stats"):
        q = ask(f"{who} {words}")
        assert [(s.player_id, s.state) for s in q.steps] == [(2, state), (3, state)]
        assert q.calculation == ("record" if q.subject == "team" else "average")
    mixed = ask("Lakers record with LeBron and without Luka")
    assert [(s.player_id, s.state) for s in mixed.steps] == [(1, "with"), (4, "without")]


def test_scope_can_restrict_both_sides_without_changing_subject():
    q = ask("Luka total points with 5+ assists for Dallas against Boston without teammate Davis")
    assert q.player_ids == (4,) and q.team_ids == (DAL,) and q.opponent_ids == (BOS,)
    assert q.steps[0].stat == "ast" and q.steps[1].player_id == 2
    union = ask("Lakers record vs Celtics and Knicks without opponent Jayson Tatum")
    assert union.opponent_ids == (BOS, NYK) and union.steps[0].side == "opponent"
    teammate = ask("LeBron stats without Anthony Davis as a teammate")
    assert teammate.player_ids == (1,) and teammate.steps[0].side == "team"
    opponent = ask("LeBron stats against Anthony Davis")
    assert opponent.steps[0].side == "opponent" and opponent.steps[0].state == "with"


@pytest.mark.parametrize(
    "clubs",
    [
        "Boston, New York and Chicago",
        "the Celtics, the Knicks, or the Bulls",
        "BOS, NYK, CHI",
        "Boston, Celtics, NYK and Chicago",
        "Boston or against New York or against Chicago",
        "BOS/NYK/CHI",
    ],
)
def test_opponent_lists_share_one_side_until_a_new_scope(clubs):
    for actor, subject, ids in (
        ("Luka total points", "player", None),
        ("Denver record", "team", (DEN,)),
    ):
        q = ask(f"{actor} against {clubs} in 2025-26")
        assert q.opponent_ids == (BOS, NYK, CHI) and q.team_ids == ids and q.subject == subject
    q = ask(f"Luka total points against {clubs} for Dallas in 2023-24")
    assert q.team_ids == (DAL,) and q.opponent_ids == (BOS, NYK, CHI)


def test_missed_games_and_explicit_home_games():
    q = ask("How many home games has LeBron missed this season?")
    assert q.subject == "team" and q.group_by == "all" and q.season == "2026-27"
    assert q.steps[0].venue == "home" and q.steps[1].state == "missed"
    assert q.calculation == "count"
    assert ask("Games LeBron missed").calculation == "games"


@pytest.mark.parametrize(
    "wording",
    [
        "30 point games without Davis",
        "games with Davis out and 30 points",
        "games with 30 points when Davis sits",
    ],
)
def test_player_game_threshold_and_absence_are_independent(wording):
    q = ask(f"LeBron James {wording}")
    bound = next(s for s in q.steps if hasattr(s, "stat"))
    assert bound.stat == "pts" and bound.min_value == 30 and bound.max_value is None
    assert len(q.steps) == 2 and q.player_ids == (1,) and q.calculation == "games"


def test_historical_franchise_and_opponent_scopes():
    for name in ("Seattle SuperSonics", "Thunder"):
        q = ask(f"{name} record without Kevin Durant in 2007-08")
        assert q.team_ids == (OKC,) and q.steps[0].player_id == 8
    q = ask("1996-97 Chicago playoff record against Utah")
    assert q.team_ids == (CHI,) and q.opponent_ids == (UTA,) and q.season_type == "Playoffs"
    with pytest.raises(Clarification):
        ask("Seattle SuperSonics record in 2024")


def test_historical_labels_apply_to_the_entire_range_on_either_side():
    from nbatools.data.identity.alignment import CHA, NOP

    assert ask("Hornets record from 1996-97 through 2001-02").team_ids == (CHA,)
    assert ask("Hornets record from 2002-03 through 2012-13").team_ids == (NOP,)
    assert ask("Bobcats record from 2004-05 through 2013-14").team_ids == (CHA,)
    assert ask("New Orleans/Oklahoma City Hornets record in 2006-07").team_ids == (NOP,)
    assert ask("Thunder record from 2006-07 through 2009-10").team_ids == (OKC,)
    for query in (
        "Seattle record from 2006-07 through 2009-10",
        "Denver record against the Hornets from 2010-11 through 2015-16",
        "Hornets record in 2013-14",
        "Charlotte Bobcats record this season",
    ):
        with pytest.raises(Clarification):
            ask(query)


@pytest.mark.parametrize(
    "words",
    [
        "while injured",
        "on the court together",
        "because of an injury",
        "and not healthy",
        "with another planet",
    ],
)
def test_unverified_reason_is_not_an_absence(words):
    with pytest.raises((Unsupported, Clarification)):
        ask(f"Lakers record without Davis {words}")


@pytest.mark.parametrize(
    "owner,predicate",
    [
        ("team", "their team scored at least 125"),
        ("opponent", "the opponent scored under 110"),
        ("opponent", "opponent scoring under 110"),
    ],
)
def test_owner_and_nested_logic(owner, predicate):
    q = ask(f"2022–23 players with (more than 37 points OR more than 10 assists) when {predicate}")
    assert q.subject == "player" and q.steps[0].op == "or"
    left, right = q.steps[0].conditions
    assert (left.stat, left.min_value, left.strict_min) == ("pts", 37, True)
    assert (right.stat, right.min_value, right.strict_min) == ("ast", 10, True)
    bound = q.steps[1]
    assert bound.owner == owner
    if owner == "team":
        assert bound.min_value == 125 and not bound.strict_min
    else:
        assert bound.max_value == 110 and bound.strict_max


def test_multilevel_boolean_trees_and_qualified_view():
    q = ask(
        "Who led in assists per game with (30+ points OR 12+ rebounds) AND (5+ steals OR 5+ blocks) in wins during 2023–24?"
    )
    assert [s.op for s in q.steps[:2]] == ["or", "or"]
    assert q.steps[-1].wl == "W" and q.metric == "ast" and q.calculation == "average"
    q = ask("LeBron PPG in (wins or away) and not (over 30 points and no turnovers)")
    assert q.steps[0].op == "or" and q.steps[1].op == "not" and q.steps[1].conditions[0].op == "and"


def test_scoring_margin_and_plus_minus_are_not_individual_points():
    count = ask("How many games did Luka win by over 30 points in 2025-26?")
    wl, bound = count.steps
    assert wl.wl == "W" and bound.stat == "abs_margin" and bound.strict_min
    q = ask("What was Luka's scoring average in losses by fewer than 10 points?")
    assert q.steps[1].stat == "abs_margin" and q.steps[1].strict_max and q.metric == "pts"
    assert ask("Luka plus/minus in wins").metric == "plus_minus"


@pytest.mark.parametrize(
    "unit,calc",
    [
        ("different players", "distinct_players"),
        ("NBA games", "distinct_games"),
        ("team games", "team_games"),
        ("performances", "count"),
    ],
)
def test_distinct_units(unit, calc):
    q = ask(f"How many {unit} with 30+ points in 2022-23?")
    assert (q.group_by, q.calculation, q.rank) == ("all", calc, None)


def test_split_dimensions():
    q = ask("Lakers record by opponent and month in 2025-26")
    assert q.groups == ("team", "opponent", "month")
    q = ask("Jokić average points by team and season in 2024-25")
    assert q.groups == ("player", "team", "season")
    q = ask("LeBron scoring average in wins vs losses")
    assert q.groups == ("player", "outcome")


def test_split_is_a_group_not_a_constraint():
    for separator in ("and", "vs", "/"):
        q = ask(f"Lakers record with {separator} without Maxi Kleber in 2025–26")
        assert q.steps == () and q.split_by_player == 5 and q.calculation == "record"
        assert q.subject == "team" and q.team_ids == (LAL,)
    q = ask("LeBron PPG in wins with/without Davis")
    assert q.player_ids == (1,) and q.split_by_player == 2 and q.steps[0].wl == "W"
    for invalid in (
        "Luka points with and without Luka",
        "Lakers record with and without Luka and Davis",
    ):
        with pytest.raises(Clarification):
            ask(invalid)


def test_reported_rest_is_a_reason_for_missed_games_only():
    q = ask("Lakers record when Luka Doncic rests")
    assert q.steps[0].state == "missed" and q.steps[0].reason == "reported_rest"
    assert ask("How many games did Luka rest?").steps[0] == q.steps[0]
    assert ask("Lakers record when Luka sits").steps[0].reason is None


def test_head_to_head_requires_an_opponent_appearance_for_both_players():
    q = ask("LeBron vs Durant head to head PPG")
    assert q.player_ids == (1, 8) and q.calculation == "average"
    assert q.steps[0].op == "or"
    assert [(s.side, s.player_id) for s in q.steps[0].conditions] == [
        ("opponent", 1),
        ("opponent", 8),
    ]


def test_named_team_can_restrict_an_unnamed_player_population():
    from nbatools.data.identity.alignment import GSW, HOU

    q = ask("Who scored the most points for Golden State against Boston in 2024–25?")
    assert q == ask("Which Warriors players had the most points against Boston in 2024–25?")
    assert q.team_ids == (GSW,) and q.opponent_ids == (BOS,) and q.player_ids is None
    assert q.subject == "player" and q.group_by == "player" and q.calculation == "total"
    assert q.rank == "desc" and q.metric == "pts"
    q = ask("Who averaged the most assists for the Rockets in 2025-26?")
    assert q.team_ids == (HOU,) and q.group_by == "player" and q.calculation == "average"
    assert ask("Who had the best record against Boston in 2024–25?").subject == "team"
    assert ask("Who had the best defensive rating this season?").subject == "team"


def test_nested_dimensions_preserve_primary_and_venue():
    assert ask("Luka total points by venue and month").groups == ("player", "venue", "month")
    q = ask("Celtics record by opponent and location")
    assert q.groups == ("team", "opponent", "venue")
    q = ask("Lakers record by team and decade")
    assert q.groups == ("team", "decade") and q.season == "1996-97"
    assert ask("Luka PPG by player and venue").group_by == "player_venue"


def test_side_scope_follows_each_branch_of_a_boolean_group():
    base = ask("Who averaged most points when their team had 50+ rebounds?")
    assert base.subject == "player" and base.steps[0].owner == "team"
    q = ask("Who averaged most points when their team scored 125+ points or had 50+ rebounds?")
    assert q == ask(
        "Who averaged most points when their team (scored 125+ points or had 50+ rebounds)?"
    )
    assert q.subject == "player" and q.steps[0].op == "or"
    assert [s.owner for s in q.steps[0].conditions] == ["team", "team"]
    q = ask(
        "Luka PPG when the opponent had (10+ blocked shots or (50+ rebounds and over 25 assists))"
    )
    assert q.steps[0].op == "or" and q.steps[0].conditions[1].op == "and"
    assert all(s.owner == "opponent" for s in q.steps[0].conditions[1].conditions)
    assert ask("Which team with 30+ assists averaged the most points?").subject == "team"


def test_participant_scope_survives_alternatives():
    q = ask("Denver record when Jokic had (30+ points or 12+ rebounds)")
    assert q == ask("Denver record when Jokic had 30+ points or 12+ rebounds")
    assert q.subject == "team" and q.steps[0].op == "or"
    assert [(s.player_id, s.conditions[0].stat) for s in q.steps[0].conditions] == [
        (7, "pts"),
        (7, "reb"),
    ]
    q = ask("Lakers games when LeBron scored 30+ points or Luka scored 35+ points")
    assert q.subject == "team" and q.steps[0].op == "or"
    assert [(s.player_id, s.conditions[0].min_value) for s in q.steps[0].conditions] == [
        (1, 30),
        (4, 35),
    ]
    with pytest.raises(Clarification):
        ask("Lakers games where LeBron or Luka scored 30+")
    with pytest.raises(Clarification):
        ask("Who scored the most points when LeBron had a triple-double?")


def test_single_game_threshold_can_qualify_a_count():
    q = ask("How many players had 20 points in a game in 2025-26?")
    assert q.calculation == "distinct_players" and q.steps[0].min_value == 20


@pytest.mark.parametrize(
    "name", ["Orlando Robinson", "Allan Houston", "Sean May", "Nick Van Exel", "P.J. Washington"]
)
def test_whole_player_name_precedes_partial_city_month_and_abbreviation(name):
    names = {name.replace(".", "").lower(): 12}
    q = translate(f"{name} total points vs Boston in 2025-26", resolver=names.get)
    assert q.player_ids == (12,) and q.team_ids is None and q.opponent_ids == (BOS,)
    assert q.start_date is None and q.end_date is None


def test_washington_abbreviation_is_not_the_question_verb():
    from nbatools.data.identity.alignment import WAS

    assert ask("WAS record in 2025-26").team_ids == (WAS,)
    assert ask("Luka total points against WAS in 2025-26").opponent_ids == (WAS,)
    assert ask("Luka PPG vs BOS, WAS and UTA in 2025-26").opponent_ids == (BOS, WAS, UTA)
    assert ask("What was Luka's scoring average in 2025-26?").team_ids is None


@pytest.mark.parametrize(
    "words",
    [
        "games were played",
        "NBA games were played",
        "distinct games had a combined score over 250",
        "games had both teams score 120+ points",
        "games had a combined score over 250",
    ],
)
def test_league_game_counts_do_not_rank_player_appearances(words):
    q = ask(f"How many {words} in 2025–26?")
    assert q.calculation == "distinct_games" and q.group_by == "all"
    assert q.subject == "team" and q.rank is None
    if "both" in words:
        assert [s.owner for s in q.steps] == ["team", "opponent"]


def test_event_owner_is_independent_of_distinct_game_count():
    q = ask("How many NBA games had at least one player score 30+ points?")
    assert q.subject == "player" and q.calculation == "distinct_games"
    assert q.steps[0].min_value == 30 and q.steps[0].owner == "subject"
    q = ask("How many games had a reserve score 20+ points?")
    assert q.subject == "player" and q.calculation == "distinct_games"
    assert q.steps[0].value == "bench"
    assert ask("Who has the best winning percentage?").subject == "team"
    assert ask("Which player has the best winning percentage?").subject == "player"
    with pytest.raises(Clarification):
        ask("How many games had 30+ points?")


@pytest.mark.parametrize(
    "clause", ["turnovers != 0", "turnovers ≠ 0", "turnovers not equal to zero"]
)
def test_inequality_is_not_lost_with_punctuation(clause):
    q = ask(f"Luka points with {clause}")
    assert q.steps[0].op == "not"
    (bound,) = q.steps[0].conditions
    assert bound.stat == "tov" and bound.min_value == bound.max_value == 0


def test_excluding_a_stat_does_not_allow_missing_participants():
    q = ask("Denver record when Jokic had rebounds != 10")
    assert q.steps[0].player_id == 7 and q.steps[0].state == "with"
    assert q.steps[1].op == "not" and q.steps[1].conditions[0].player_id == 7
    q = ask("Denver record excluding overtime games")
    assert q.steps[0].op == "not" and q.steps[0].conditions[0].stat == "overtimes"
    q = ask("LeBron points except in wins")
    assert q.steps[0].op == "not" and q.steps[0].conditions[0].wl == "W"


def test_named_club_statements_preserve_team_and_opponent_ownership():
    q = ask("How many assists did Tatum average when the Celtics scored at least 120 points?")
    assert q.player_ids == (6,) and q.team_ids == (BOS,)
    assert q.steps[0].owner == "team" and q.steps[0].stat == "pts"
    q = ask("How many assists did Tatum average for Boston when he scored 30+ points?")
    assert q.team_ids == (BOS,) and q.steps[0].owner == "subject"
    q = ask("Tatum points in wins where Boston had 10+ threes and opponents had under 12 turnovers")
    assert q.steps[0].wl == "W"
    assert [(s.owner, s.stat) for s in q.steps[1:]] == [("team", "fg3m"), ("opponent", "tov")]
    q = ask("Tatum PPG when Boston allowed at least 115 points")
    assert q.steps[0].owner == "opponent" and q.team_ids == (BOS,)
    q = ask("Tatum total points against the Knicks when New York had at least 12 turnovers")
    assert q.team_ids is None and q.opponent_ids == (NYK,) and q.steps[0].owner == "opponent"
    with pytest.raises(Clarification):
        ask("Denver record when Boston had at least 12 turnovers")


@pytest.mark.parametrize("suffix,low,high", [("or more", 30, None), ("or fewer", None, 30)])
def test_scoring_comparison_and_opposing_pronoun(suffix, low, high):
    q = ask(f"What was Indiana's record when Tatum scored 30 {suffix} against them?")
    assert q.calculation == "record" and q.subject == "team"
    (appearance,) = q.steps
    assert appearance.player_id == 6 and appearance.side == "opponent"
    (score,) = appearance.conditions
    assert (score.stat, score.min_value, score.max_value) == ("pts", low, high)
    with pytest.raises(Clarification):
        ask("How many games did Tatum score 30 or more against them?")


def test_possessive_franchises_keep_multiple_independent_owners():
    names = {"devin booker": 10, "kevin durant": 11}
    q = translate(
        "What was the Suns’ record when Devin Booker had more than 25 points and Kevin Durant had at least 20 points in 2024-25?",
        resolver=names.get,
    )
    assert q.calculation == "record" and q.subject == "team"
    assert [
        (s.player_id, s.conditions[0].min_value, s.conditions[0].strict_min) for s in q.steps
    ] == [(10, 25, True), (11, 20, False)]
    assert ask("LeBron James’ scoring average") == ask("LeBron James scoring average")


def test_team_record_uses_the_named_players_role_and_score_in_one_appearance():
    from nbatools.data.identity.alignment import SAS

    q = ask("Spurs record when Dylan Harper came off the bench and scored at least 14 in 2025–26")
    assert q == PlayerGameRequest(
        season="2025-26",
        season_type="Regular Season",
        subject="team",
        team_ids=[SAS],
        metric="pts",
        calculation="record",
        steps=[
            {
                "player_id": 10,
                "conditions": [
                    {"field": "role", "value": "bench"},
                    {"stat": "pts", "min_value": 14},
                ],
            },
        ],
    )
    assert q == ask(
        "Spurs record when Dylan Harper was a reserve and he scored 14+ points in 2025-26"
    )
    alternate = ask("Spurs record when Dylan Harper scored 14+ off the bench in 2025-26")
    assert alternate.steps[0].conditions == tuple(reversed(q.steps[0].conditions))


def test_roles_can_be_owned_by_a_named_opponent_or_teammate():
    q = ask(
        "Denver record when opposing rookie guard Dylan Harper came off the bench and scored 14+"
    )
    (participant,) = q.steps
    assert q.subject == "team" and participant.player_id == 10 and participant.side == "opponent"
    assert [(s.field, s.value) for s in participant.conditions[:-1]] == [
        ("rookie", "yes"),
        ("position", "G"),
        ("role", "bench"),
    ]
    assert participant.conditions[-1].stat == "pts"
    q = ask("Wembanyama total rebounds when Dylan Harper started in home wins")
    assert q.player_ids == (11,) and q.metric == "reb"
    teammate, venue, win = q.steps
    assert (
        teammate.player_id == 10
        and teammate.side == "team"
        and teammate.conditions[0].value == "starter"
    )
    assert venue.venue == "home" and win.wl == "W"
    q = ask("Spurs record when Dylan Harper scored 14+ points and center Wembanyama started")
    assert q.steps[0].conditions[0].stat == "pts"
    assert q.steps[1].player_id == 11 and [s.value for s in q.steps[1].conditions] == [
        "C",
        "starter",
    ]


def test_named_roles_do_not_take_game_conditions_or_replace_player_populations():
    q = ask("Spurs record when Dylan Harper started in close games")
    person, close = q.steps
    assert (
        person.player_id == 10
        and person.conditions[0].value == "starter"
        and close.stat == "abs_margin"
    )
    q = ask("Dylan Harper total points as a rookie off the bench")
    assert q.player_ids == (10,) and [s.value for s in q.steps] == ["yes", "bench"]
    q = ask("Which rookie guards scored the most points off the bench?")
    assert (
        q.subject == "player"
        and q.player_ids is None
        and {s.value for s in q.steps} == {"bench", "G", "yes"}
    )
    for words in (
        "without Dylan Harper as a starter",
        "when Dylan Harper was benched for disciplinary reasons",
        "when both Dylan Harper and Wembanyama played through injury",
    ):
        with pytest.raises((Clarification, Unsupported)):
            ask("Spurs record " + words)
