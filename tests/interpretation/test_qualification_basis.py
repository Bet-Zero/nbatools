"""Keep proposed cutoffs with their owner, unit and evaluation stage."""

from datetime import date

import pytest

from nbatools.data.seasons import request_calendar
from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, interpret
from nbatools.interpretation.followup import refine


def ask(words):
    with request_calendar(date(2026, 12, 25)):
        q, notes = interpret(words + " in 2025–26", resolver={"lee": 1}.get)
    assert Page(request=resolved_request(q)).request == q
    return q, notes


def cuts(line):
    return [(t.column, t.op, t.value) for t in line.having]


@pytest.mark.parametrize(
    "number,word,stat",
    [(20, "rebounds", "reb"), (5, "blocks", "blk"), (15, "assists", "ast"), (10, "threes", "fg3m")],
)
def test_listing_and_counting_change_the_output_only(number, word, stat):
    a, _ = ask(f"Who had {number}+ {word}?")
    b, _ = ask(f"Players with {number}+ {word}")
    c, _ = ask(f"How many players recorded {number} {word}")
    assert a.steps == b.steps == c.steps
    assert a.calculation == b.calculation == "count"
    assert c.calculation == "distinct_players"
    (box,) = c.steps
    assert (box.stat, box.min_value, box.max_value) == (stat, number, None)
    events, _ = ask(f"How many performances with {number}+ {word}")
    assert events.steps == c.steps and events.calculation == "count" and not events.groups


@pytest.mark.parametrize(
    "word,stat,n",
    [("steals", "stl", 50), ("blocks", "blk", 60), ("threes", "fg3m", 90), ("assists", "ast", 80)],
)
def test_milestones_and_explicit_overrides(word, stat, n):
    for head in ("Who had", "Players with", "What players recorded"):
        q, _ = ask(f"{head} {n} {word}")
        assert not q.steps and cuts(q.analysis) == [("total_" + stat, "ge", n)]
    (sample, count) = ask(f"How many players had {n}+ {word}")[0].stages
    assert not sample.steps and cuts(sample) == cuts(q.analysis)
    assert count.metrics[0].column == "player"
    single, _ = ask(f"Who had {n} {word} in one game")
    assert (single.steps[0].stat, single.steps[0].min_value) == (stat, n)
    total, _ = ask(f"Who had exactly 4 total {word}")
    assert cuts(total.analysis) == [("total_" + stat, "eq", 4)]


def test_one_line_one_basis_unless_units_are_explicit():
    single, _ = ask("Players with 5+ steals and 5+ blocks")
    assert single == ask("Players with 5+ steals and 5+ blocks in the same game")[0]
    assert [s.stat for s in single.steps] == ["stl", "blk"]
    assert single.calculation == "count"
    assert ask("How many 5-block performances were there")[0].steps == single.steps[1:]
    total, _ = ask("Players with 5+ steals and 5+ blocks for the season")
    assert not total.steps and cuts(total.analysis) == [
        ("total_stl", "ge", 5),
        ("total_blk", "ge", 5),
    ]
    mixed, _ = ask("Who had 50+ steals and 5+ assists per game in wins")
    assert mixed.steps[0].wl == "W"
    assert cuts(mixed.analysis) == [("total_stl", "ge", 50), ("avg_ast", "ge", 5)]
    assert (
        ask("Who averaged 15 points and 8 rebounds per game")[0]
        == ask("Who averaged 15 points and 8 rebounds")[0]
    )
    member, _ = ask("Lee PPG minimum 35 minutes")
    assert member.player_ids == (1,) and member.steps[0].stat == "minutes"
    assert member.steps[0].min_value == 35


def test_team_boxes_are_not_player_boxes_or_volume_floors():
    teams, count = ask("How many teams scored 150 points")[0].stages
    assert teams.subject == "team" and not teams.having
    assert teams.steps[0].stat == "pts" and teams.steps[0].min_value == 150
    assert count.metrics[0].column == "team"
    players, _ = ask("Players with 150 points")
    assert not players.steps and cuts(players.analysis) == [("total_pts", "ge", 150)]
    wins, _ = ask("Most team wins with at least 120 points")
    assert wins.subject == "team" and wins.calculation == "count" and wins.rank == "desc"
    assert wins.steps[0].wl == "W" and wins.steps[1].min_value == 120
    assert ask("Most wins with 120+ points")[0] == wins
    assert ask("Most wins with 120+ points by a player")[0].subject == "player"
    losses, _ = ask("Most team losses with a minimum of 125 points and 30 assists")
    assert losses.steps[0].wl == "L" and [s.stat for s in losses.steps[1:]] == ["pts", "ast"]
    ordered, count = ask("How many players had 4 blocks in their first 10 wins")[0].stages
    assert ordered.by == ("player",) and ordered.steps[0].wl == "W"
    assert ordered.window.size == 10 and ordered.window.after[0].stat == "blk"
    assert count.metrics[0].column == "player" and not ordered.rank


@pytest.mark.parametrize(
    "rate,word,key,stat",
    [
        ("3P%", "attempts", "fg3_pct", "fg3a"),
        ("3P%", "3PA", "fg3_pct", "fg3a"),
        ("FG%", "FGA", "fg_pct", "fga"),
        ("eFG%", "shots", "efg_pct", "fga"),
        ("FT%", "free throw attempts", "ft_pct", "fta"),
    ],
)
def test_each_rate_keeps_its_average_attempts(rate, word, key, stat):
    q, notes = ask(f"Best {rate} in wins minimum 40 games and five {word} per game")
    assert q.metric == key and q.calculation == "rate" and not q.min_attempts
    assert len(q.steps) == 1 and q.steps[0].wl == "W"
    assert q.analysis.rank_by == key and cuts(q.analysis) == [("avg_" + stat, "ge", 5)]
    (games,) = q.analysis.minimums
    assert (games.by, games.stat, games.minimum) == (("player",), "games", 40)
    assert any("per-game averages" in note for note in notes)
    assert not any("No attempt minimum" in note for note in notes)
    changed, _ = refine(q, "In losses instead")
    assert changed == ask(f"Best {rate} in losses minimum 40 games and 5 attempts a game")[0]
    assert q.steps[0].wl == "W"


def test_four_attempt_bases_do_not_collapse():
    total, _ = ask("Best 3P% minimum 5 total attempts")
    assert not total.steps and total.min_attempts == 5
    assert total == ask("Best 3P% minimum 5 attempts")[0]
    avg, _ = ask("Best 3P% on 5.5+ 3PA/G")
    assert not avg.steps and cuts(avg.analysis) == [("avg_fg3a", "ge", 5.5)]
    assert avg == ask("Best 3P% with 5.5 attempts on average")[0]
    games, _ = ask("Best 3P% with at least five attempts in each qualifying game")
    assert not games.min_attempts and games.calculation == "rate"
    assert (games.steps[0].stat, games.steps[0].min_value) == ("fg3a", 5)
    assert games == ask("Best 3P% when attempting 5+ threes")[0]
    one, _ = ask("Best 3P% with at least 5 attempts in a single game")
    assert one.steps == games.steps and one.calculation == "high"
    many, _ = ask("Best 3P% on 5+ attempts in at least 30 games")
    assert many.steps == games.steps and many.minimum == 30 and not many.min_attempts
    assert many == ask("Best 3P% minimum 30 games with at least 5 attempts")[0]
    assert (
        ask("Best 3P% minimum 30 games with 5+ 3PT attempts per game")[0]
        == ask("Best 3P% minimum 30 games and 5 attempts per game")[0]
    )


def test_shared_units_end_at_independent_minimums():
    q, _ = ask("Highest TS% minimum 40 games, 1,500 minutes, 20 points and five assists per game")
    assert q.analysis.minimums[0].minimum == 40 and not q.steps
    assert cuts(q.analysis) == [
        ("total_minutes", "ge", 1500),
        ("avg_pts", "ge", 20),
        ("avg_ast", "ge", 5),
    ]
    q, _ = ask("Highest TS% minimum 20 total points and five assists per game")
    assert cuts(q.analysis) == [("total_pts", "ge", 20), ("avg_ast", "ge", 5)]
    q, _ = ask("Best 3P% minimum 1,500 minutes and 5 attempts per game")
    assert cuts(q.analysis) == [("total_minutes", "ge", 1500), ("avg_fg3a", "ge", 5)]
    for line in (
        "20 total attempts and 5 attempts per game",
        "5 attempts per game and 20 total attempts",
    ):
        q, _ = ask("Best 3P% minimum " + line)
        assert cuts(q.analysis) == [("avg_fg3a", "ge", 5)]
        assert [(f.stat, f.minimum) for f in q.analysis.minimums] == [("fg3a", 20)]
    q, _ = ask("Highest TS% among players who averaged 20 points and five assists per game")
    assert cuts(q.analysis) == [("avg_pts", "ge", 20), ("avg_ast", "ge", 5)]
    stages = ask("How many players averaged 20 points with 1,000 total points")[0].stages
    assert cuts(stages[0]) == [("avg_pts", "ge", 20), ("total_pts", "ge", 1000)]
    assert stages[1].metrics[0].column == "player"


def test_results_and_windows_select_the_sample_before_testing_volume():
    q, _ = ask("Highest PPG in road wins with a minimum of 500 minutes")
    assert q.steps[0].venue == "away" and q.steps[1].wl == "W"
    assert len(q.steps) == 2 and cuts(q.analysis) == [("total_minutes", "ge", 500)]
    q, _ = ask("Best 3P% in home losses with 5+ attempts per game")
    assert q.steps[0].venue == "home" and q.steps[1].wl == "L"
    assert cuts(q.analysis) == [("avg_fg3a", "ge", 5)]
    q, _ = ask("Best 3P% in the last ten games with minimum 5 attempts")
    assert len(q.steps) == 1 and q.steps[0].last == 10 and q.min_attempts == 5
    q, _ = ask("Best 3P% in the last ten games with 5+ attempts")
    assert q.steps[0].stat == "fg3a" and q.steps[1].last == 10 and not q.min_attempts
    q, _ = ask("Best 3P% in games with 5+ attempts in the last ten games")
    assert q.steps[0].last == 10 and q.steps[1].stat == "fg3a"
    q, _ = ask("How many team wins with 125+ points")
    assert q.subject == "team" and q.calculation == "count" and not q.groups


@pytest.mark.parametrize(
    "words",
    [
        "How many players had 20 assists",
        "Players with 100 points",
        "Most losses with 50+ rebounds",
        "How many players had 200+ assists with 5+ steals in a game",
        "Best FT% min 5 3PA per game",
        "Best FG% minimum 5 total attempts per game",
        "Best 3P% in games with at least 5 attempts per game",
        "Best FG% with at least 5 attempts every game",
        "Highest TS% with at least 5 attempts per game",
    ],
)
def test_ask_instead_of_dropping_a_conflicting_or_ambiguous_unit(words):
    with pytest.raises(Clarification):
        ask(words)
