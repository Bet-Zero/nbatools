"""English attaches whole clauses to the common record sources without any data store."""

import pytest

from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, Unsupported, translate

GAMES = "in games 0022500003 0022500622 and 0022500726"


def read(text):
    request = translate(text, resolver={"mikal bridges": 1628969}.get)
    assert Page(request=resolved_request(request)).request == request
    return request.stages


def test_player_period_score_in_game_context():
    (s,) = read(
        "Top 5 bench players by fourth quarter points per game in 2024-25 road wins minimum 15 games include FG% and rebounds"
    )
    assert s.period == "Q4" and s.rank.column == "avg_pts" and s.rank.top == 5
    assert s.measures == ("avg_pts", "fg_pct", "avg_reb")
    assert [next(iter(x.model_dump(exclude_defaults=True).values())) for x in s.steps] == [
        "role",
        "away",
        "W",
    ]
    assert s.steps[0].value == "bench" and s.minimums[0].minimum == 15
    assert s.season == "2024-25"
    (s,) = read("Top 4 players by total shots in the first quarter in 2024-25 include FG%")
    assert s.period == "Q1" and s.measures == ("total_fga", "fg_pct")


@pytest.mark.parametrize(
    "words,expected,unit",
    [("per quarter", "quarters", "team"), ("for each half", "halves", "player")],
)
def test_separate_period_peers_and_floors(words, expected, unit):
    (s,) = read(f"Bottom 3 {unit}s {words} by average points in 2024-25 minimum 10 games")
    assert s.period == expected and s.by == (unit, "period")
    assert s.rank.within == ("period",) and s.rank.order == "asc"
    assert s.minimums[0].by == (unit, "period") and s.minimums[0].minimum == 10


def test_comparison_separate_samples_minimums_and_matching():
    a, b, c = read(
        "Top 5 increases in points per game from the first quarter to the fourth quarter in the 2025-26 playoffs minimum 10 games each"
    )
    assert a.period == "Q1" and b.period == "Q4"
    assert (
        a.season_type == b.season_type == "Playoffs"
        and a.minimums[0].minimum == b.minimums[0].minimum == 10
    )
    assert c.on == ("player",) and c.compute[0].args == ("after.avg_pts", "before.avg_pts")
    assert c.having[0].column == "gain" and c.rank.top == 5
    (s,) = read("Top 8 players by second half share of team points in 2024-25 minimum 30 games")
    assert s.period == "H2" and s.compute[0].args == ("total_pts", "total_team_pts")
    (s,) = read("Top 3 players by median second half rebounds in 2024-25 minimum 10 games")
    assert s.rank.column == "median_reb" and s.period == "H2"


def test_period_outcome_and_game_conditions_remain_separate():
    (s,) = read("Top 5 teams by wins after losing the third quarter in 2024-25")
    assert s.subject == "team" and s.period == "Q3" and s.rank.column == "wins"
    assert s.steps[0].wl == "W" and s.steps[1].stat == "margin" and s.steps[1].strict_max
    test, s = read(
        "Top 5 players by fourth quarter eFG% in wins after losing the third quarter in 2024-25 minimum 35 FGA"
    )
    assert test.subject == "team" and test.period == "Q3" and test.steps[0].strict_max
    assert s.member.on == dict(team="team", game="game") and s.steps[0].wl == "W"
    assert s.period == "Q4" and s.rank.column == "efg_pct" and s.minimums[0].stat == "fga"
    full, s = read(
        "Top 5 players by total fourth quarter points in 2024-25 include FG% in games with 20+ points"
    )
    assert not full.period and full.steps[0].stat == "pts" and full.steps[0].min_value == 20
    assert not s.steps and s.period == "Q4" and s.member.on == dict(player="player", game="game")


def test_aggregate_cutoffs_survive_the_change_of_record_type():
    (s,) = read(
        "Which players averaged 8+ points and 2+ rebounds in the first half "
        "in 2024-25 minimum 35 games?"
    )
    assert s.period == "H1" and not s.steps and s.minimums[0].minimum == 35
    assert [(t.column, t.op, t.value) for t in s.having] == [
        ("avg_pts", "ge", 8),
        ("avg_reb", "ge", 2),
    ]
    full, q = read(
        "Top 3 players who averaged at least 7 points in the first quarter in "
        "2024-25 include shooting percentages in games with 20+ points"
    )
    assert not full.period and full.steps[0].min_value == 20
    assert q.period == "Q1" and q.having[0].value == 7 and q.rank.top == 3
    assert q.measures == ("avg_pts", "fg_pct", "fg3_pct", "ft_pct")
    (shot,) = read("Which players averaged 3+ points from shots " + GAMES)
    assert shot.basis == "shots" and shot.having[0].value == 3


def test_shot_location_passer_and_clutch_scope():
    (s,) = read("Top 3 players by total right corner threes " + GAMES + " include 3P% and attempts")
    assert s.basis == "shots" and s.shots.zone == "right_corner" and s.rank.top == 3
    assert s.measures == ("total_fg3m", "fg3_pct", "total_fg3a")
    assert s.season == "2025-26" and s.game_ids == ("0022500003", "0022500622", "0022500726")
    (s,) = read("Top 5 players by assisted corner threes by shooter and passer " + GAMES)
    assert s.by == ("player", "passer") and s.shots.zone == "corner" and not s.rank.within
    (s,) = read("Top 2 players per passer by total corner threes " + GAMES)
    assert s.rank.within == ("passer",) and s.by == ("player", "passer")
    (s,) = read("Top 4 players by corner threes assisted by Mikal Bridges " + GAMES)
    assert s.shots.assisted_by == (1628969,) and s.measures == ("total_fg3m",)
    (s,) = read("Top 3 teams by total clutch points " + GAMES + " include FG% and total turnovers")
    assert s.basis == "clutch" and s.measures == ("total_pts", "fg_pct", "total_tov")
    (s,) = read("Top 4 teams by total points from shots in overtime " + GAMES + " include FG%")
    assert s.shots.period == "OT" and not s.period


@pytest.mark.parametrize(
    "text",
    [
        "Top 5 players by total corner threes in 2024-25",
        "Top 5 players by points after losing Q3 in 2024-25",
        "Top 5 teams by Q1 points after losing Q2 in 2024-25",
        "Top 5 players by third quarter points in 2024-25 include rebounds on second chances",
        "Top 5 players by assists in Q1 and Q4 in 2024-25 include points",
        "Top 3 players by corner 3P% by passer " + GAMES,
        "Top 3 teams by total corner threes " + GAMES + " in the playoffs",
        "Top 4 teams by clutch points in 2025-26 include turnovers",
        "Top 4 players by second half points in the first half of the season include assists",
        "Top 4 players by FG% on shots from passes " + GAMES,
    ],
)
def test_no_unsupported_clause_is_silently_dropped(text):
    with pytest.raises((Unsupported, Clarification)):
        read(text)


@pytest.mark.parametrize(
    "question,explicit",
    [
        ("Teams that lost after winning the fourth quarter", "Teams by losses after winning Q4"),
        ("Teams who won despite losing the first half", "Teams by wins despite losing H1"),
        ("Teams with the most tied third quarters", "Teams ranked by games when tying Q3"),
        (
            "Teams with fewest won second quarters",
            "Teams ranked by games ascending when winning Q2",
        ),
    ],
)
def test_final_outcomes_and_period_counts_share_the_same_steps(question, explicit):
    assert read(question + " in 2025-26") == read(explicit + " in 2025-26")
