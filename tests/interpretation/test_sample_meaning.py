"""Breakdowns, game selection and limits must survive the structured boundary."""

from datetime import date

import pytest

from nbatools.data.seasons import request_calendar
from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, Unsupported, interpret
from nbatools.interpretation.followup import refine

RESOLVE = {"finch": 71, "nori": 72, "nova christmas": 74, "eli finch": 75}.get


def ask(words):
    with request_calendar(date(2026, 12, 28)):
        q, notes = interpret(words, resolver=RESOLVE)
    assert Page(request=resolved_request(q)).request == q
    return q, " ".join(notes).lower()


@pytest.mark.parametrize(
    "words,location,operator",
    [
        ("At home which teams were above .500", "home", "gt"),
        ("Teams with a losing road record", "away", "lt"),
        ("Teams with a road record of at least .500", "away", "ge"),
        ("Which teams had an away winning percentage at or below .500", "away", "le"),
    ],
)
def test_qualify_the_record_in_the_selected_games(words, location, operator):
    q, notes = ask(words + " in 2015-16")
    (stage,) = q.stages
    (test,) = stage.having
    assert stage.by == ("team",)
    assert stage.measures == ("win_pct", "wins", "losses")
    assert [s.venue for s in stage.steps] == [location]
    assert (test.column, test.op, test.value) == ("win_pct", operator, 0.5)
    assert "selected games" in notes


def test_venue_on_subject_and_season_standing_of_opponent_stay_separate():
    q, _ = ask("Suns record at home vs teams with a winning record in 2017-18")
    venue, test = q.steps
    assert venue.venue == "home" and q.calculation == "record"
    assert (test.owner, test.stat, test.min_value, test.strict_min) == (
        "opponent",
        "standing_pct",
        0.5,
        True,
    )
    with pytest.raises(Clarification):
        ask("Suns record vs teams with a winning home record in 2017-18")


def test_grouped_floor_can_be_scoped_or_left_to_each_displayed_group():
    stem = "Finch assists per game by opponent minimum 4 games"
    q, notes = ask(stem)
    (floor,) = q.analysis.minimums
    assert floor.by == q.groups == ("player", "opponent")
    assert (floor.stat, floor.minimum) == ("games", 4)
    assert "opponent" in notes
    ranked, _ = ask(
        "Which opponent did Finch average the fewest assists against "
        "in 2014-15, minimum four games against that team?"
    )
    assert ranked.analysis.minimums == (floor,)
    assert (ranked.rank, ranked.analysis.rank_by) == ("asc", "avg_ast")
    overall, _ = ask(stem + " overall")
    assert overall.groups == q.groups and overall.minimum == 4
    edited, _ = refine(q, "when he scored 19+", resolver=RESOLVE)
    assert edited.groups == q.groups and edited.analysis == q.analysis
    assert (edited.steps[0].stat, edited.steps[0].min_value) == ("pts", 19) and not q.steps


def test_opening_and_recent_windows_keep_the_cut_before_the_group_floor():
    first, _ = ask("Finch assists per game by opponent in his first 18 games minimum 4 games")
    (stage,) = first.stages
    assert (stage.window.mode, stage.window.size) == ("first", 18)
    last, _ = ask("Finch three point percentage by opponent in his last 18 games minimum 4 games")
    assert last.steps[0].last == 18 and last.analysis.measures == ("fg3_pct",)
    for floor in (stage.minimums[0], last.analysis.minimums[0]):
        assert (floor.minimum, floor.by) == (4, ("player", "opponent"))
    with pytest.raises(Clarification, match="whole season"):
        ask("Finch points by month in wins minimum 17 games in the whole season")


def test_mixed_qualifications_and_split_eligibility():
    q, _ = ask("Finch assists by team min 36 games overall and 620 total minutes")
    assert q.groups == ("player", "team")
    assert q.analysis.minimums[0].by == ("player",)
    assert q.analysis.having[0].column == "total_minutes"
    q, _ = ask("Finch assists and points by venue minimum 7 games")
    assert q.analysis.minimums[0].by == ("player", "venue")
    for metric in ("points", "points and assists"):
        q, notes = ask(f"Finch {metric} with and without Nori minimum 7 games")
        assert q.split_by_player == 72 and "each side" in notes
        (test,) = q.analysis.having
        assert (test.column, test.op, test.value) == ("games", "ge", 7)
        assert not q.analysis.minimums and q.minimum == 1


def test_a_record_floor_can_exclude_one_presence_group_before_display():
    stem = "Suns record with and without Nori in 2014-15"
    q, notes = ask(stem + " minimum 24 games")
    assert q.split_by_player == 72 and "each side" in notes
    assert q.analysis.measures == ("win_pct", "wins", "losses", "games")
    (test,) = q.analysis.having
    assert (test.column, test.op, test.value) == ("games", "ge", 24)
    assert not q.analysis.minimums and q.minimum == 1
    for suffix, floor in [("", 1), (" minimum 24 games overall", 24)]:
        original, _ = ask(stem + suffix)
        assert original.split_by_player == q.split_by_player
        assert original.calculation == "record" and original.minimum == floor


def test_appearance_is_bound_to_the_teammate_and_keeps_their_own_conditions():
    q, notes = ask("Finch assists a game with Nori in the lineup")
    assert (q.player_ids, q.calculation, q.metric) == ((71,), "average", "ast")
    assert q.steps[0].player_id == 72 and q.basis == "game" and "appearance" in notes
    q, _ = ask("Finch blocks when Nori was in their lineup and played 24+ minutes")
    (teammate,) = q.steps
    (cutoff,) = teammate.conditions
    assert (teammate.player_id, cutoff.stat, cutoff.min_value) == (72, "minutes", 24)
    with pytest.raises((Unsupported, Clarification)):
        ask("Finch points with Nori in the starting lineup")


def test_record_between_players_is_distinct_from_comparing_two_records():
    for names, ids in [("Finch vs Nori", (71, 72)), ("Nori versus Finch", (72, 71))]:
        q, notes = ask(f"{names} record in 2014-15")
        assert q.calculation == "record" and "opposing" in notes
        assert q.player_ids == ids[:1]
        assert (q.steps[0].player_id, q.steps[0].side) == (ids[1], "opponent")
        independent, _ = ask(f"Compare {names} record in 2014-15")
        assert independent.player_ids == ids and not independent.steps


def test_single_player_milestone_and_rare_explicit_game_are_different():
    stem = "Which player had 700 assists"
    total, _ = ask(stem + " in 2008-09")
    (test,) = total.analysis.having
    assert (test.column, test.op, test.value) == ("total_ast", "ge", 700)
    assert not total.steps
    one, _ = ask(stem + " in one game in 2008-09")
    assert one.calculation == "count"
    assert (one.steps[0].stat, one.steps[0].min_value) == ("ast", 700)


@pytest.mark.parametrize(
    "phrase,lower,upper,strict",
    [
        ("12", 12, None, False),
        ("12 points", 12, None, False),
        ("9", 9, 9, False),
        ("9 points", 9, 9, False),
        ("exactly 12", 12, 12, False),
        ("12 or more", 12, None, False),
        ("over 12", 12, None, True),
        ("at most 12", None, 12, False),
    ],
)
def test_win_margin(phrase, lower, upper, strict):
    q, notes = ask(f"Suns games won by {phrase} in 2017-18")
    result, margin = q.steps
    assert result.wl == "W" and margin.stat == "abs_margin"
    assert (margin.min_value, margin.max_value, margin.strict_min) == (lower, upper, strict)
    if phrase.startswith("12") and "or" not in phrase:
        assert "at least 12" in notes
    if phrase.startswith("9"):
        assert "exactly 9" in notes


def test_margin_rankings_keep_direction_repeated_teams_and_cutoff_ties():
    low, _ = ask("Pelicans top 4 worst away losses in 2017-18")
    high, _ = ask("Suns biggest victory in 2017-18")
    for q in (high, low):
        assert q.groups == ("team", "game") and q.metric == "margin"
        assert q.include_ties
    assert (low.rank, low.limit, low.steps[0].venue, low.steps[1].wl) == ("asc", 4, "away", "L")
    assert (high.rank, high.limit, high.steps[0].wl) == ("desc", 1, "W")


def test_calendar_context_or_year_is_required_only_for_the_holiday():
    with pytest.raises(Clarification, match="year"):
        ask("Finch rebounds on Christmas")
    q, _ = ask("Finch rebounds on Christmas in 2012-13")
    assert str(q.start_date) == str(q.end_date) == "2012-12-25"
    board, _ = ask("Scores for Christmas 2017")
    assert str(board.stages[0].start_date) == str(board.stages[0].end_date) == "2017-12-25"
    person, _ = ask("Nova Christmas rebounds in 2003-04")
    assert person.player_ids == (74,) and person.start_date is None


def test_wording_changes_preserve_specialist_reads():
    score, _ = ask("Suns vs Clippers score in 2013-14")
    polite, _ = ask("Please could you give me Suns vs Clippers score during 2013-14 please")
    assert score == polite
    assert score.stages[0].measures == ("total_pts", "total_opp_pts")
    combined, _ = ask("Show me the most combined pts in a game in 2009-10")
    assert combined.groups == ("game",) and combined.metric == "combined_pts"
    assert (
        ask("How many assists a game did Finch have in 2017-18?")[0]
        == ask("How many assists per game did Finch have in 2017-18?")[0]
    )


def test_team_outcome_and_coordinated_averages():
    q, _ = ask("How many games did Eli Finch have 11+ assists in Utah wins in 2014-15?")
    assert q.player_ids == (75,) and q.team_ids == (1610612762,) and not q.opponent_ids
    assert q.steps[0].stat == "ast" and q.steps[1].wl == "W"
    q, _ = ask("Finch assists and rebounds averages when he played 33 minutes or more")
    assert q.analysis.measures == ("avg_ast", "avg_reb")
    assert (q.steps[0].stat, q.steps[0].min_value) == ("minutes", 33)


@pytest.mark.parametrize(
    "words",
    [
        "Finch blocks the show",
        "Finch assists during",
        "Finch rebounds combined",
        "Finch average assists and score",
        "Finch games with 9+ FGM and under 6 FGA",
        "Finch games with more than 100% 3P%",
        "Finch games with 14+ minutes in the fourth quarter",
        "Finch assists in games with over 4 rebounds and under 5 rebounds",
    ],
)
def test_unrepresented_or_impossible_conditions_cannot_fall_back(words):
    with pytest.raises((Unsupported, Clarification)):
        ask(words)


def test_possibility_checks_respect_alternatives_overtime_and_the_measure():
    q, _ = ask("Finch stats with 9+ FGM or under 6 FGA")
    assert q.steps[0].op == "or"
    q, _ = ask("Finch games with 110% true shooting")
    assert q.steps[0].stat == "ts_pct"
    q, _ = ask("Finch games with over 48 minutes")
    assert q.steps[0].strict_min
