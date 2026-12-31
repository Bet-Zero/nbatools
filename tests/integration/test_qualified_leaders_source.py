"""Rebuild qualification populations and ranks from independent game records."""

import json
from collections import Counter
from datetime import date
from fractions import Fraction

import pandas as pd
import pytest

from nbatools.data.seasons import request_calendar
from nbatools.http.search import run_search
from nbatools.interpretation.qualification import _GAME_SCALE
from tests.integration.source_appearances import KEY, appearances

pytestmark = pytest.mark.needs_data
REGULAR = "2025-26_regular_season.csv"


def search(query, size=50):
    with request_calendar(date(2026, 12, 25)):
        status, body = run_search("/query", {"query": query, "page_size": size})
    assert status == 200, body.get("detail")
    return body["result"]


def pages(result):
    while True:
        yield from result["rows"]
        if not result["has_more"]:
            return
        page = {key: result[key] for key in ("request", "generation", "page_size")}
        page["offset"] = result["offset"] + len(result["rows"])
        status, body = run_search("/structured-query", page)
        assert status == 200, body.get("detail")
        result = body["result"]
        assert result["generation"] == page["generation"] and result["offset"] == page["offset"]


@pytest.fixture(scope="module")
def boxes(restored_data):
    raw = restored_data / "raw"
    player = pd.read_csv(raw / "player_game_stats" / REGULAR)
    played, unresolved = appearances(restored_data, "2025-26", player)
    # Use scorer clocks only where compatible with the minute shown in the box.
    reports = pd.read_csv(raw / "player_game_availability" / REGULAR)
    official = reports[reports.source.str.startswith("nba_official_finalbox:")]
    played = played.merge(official[KEY + ["source_minutes"]], how="left", on=KEY, validate="1:1")
    teams = pd.read_csv(raw / "team_game_stats" / REGULAR)
    scores = teams.set_index(["game_id", "team_id"]).pts
    own = played.set_index(["game_id", "team_id"]).index.map(scores)
    other = played.set_index(["game_id", "opponent_team_id"]).index.map(scores)
    assert not (own.isna() | other.isna() | (own == other)).any()
    clock = played.source_minutes
    precise = clock.gt(0) & (clock - played.minutes).abs().lt(1)
    played.attrs["optional"] = Counter(pid for _, _, pid in unresolved)
    # For a confirmed appearance with a reported zero, bracket the time
    # by one unit of the historical log. Do not promote it to an exact zero.
    low = clock.where(precise, played.minutes)
    return played.assign(clock=low, upper=low + low.eq(0), won=own > other)


@pytest.fixture(scope="module")
def totals(boxes):
    player = boxes.groupby("player_id")
    fields = ["pts", "stl", "blk", "ast", "reb", "fga", "fta", "fg3a", "fgm", "ftm", "fg3m"]
    summary = player[[*fields, "clock", "upper"]].sum()
    optional = summary.index.map(lambda pid: boxes.attrs["optional"][pid])
    return summary.assign(
        games=player.size(), possible=player.size() + optional, upper=summary.upper + optional
    )


def test_unmarked_achievement_reference_is_reproducible(restored_data):
    # Fixed language reference, independent of the target season or current leaders.
    for index, subject in enumerate(("player", "team")):
        folder = restored_data / "raw" / f"{subject}_game_stats"
        logs = pd.concat(
            pd.read_csv(
                folder / f"{year}-{(year + 1) % 100:02d}_regular_season.csv",
                usecols=list(_GAME_SCALE),
            )
            for year in range(2015, 2025)
        )
        if subject == "player":
            logs = logs[logs.minutes > 0]
        reference = logs.where(logs > 0).quantile(0.995).round()
        assert reference.to_dict() == {stat: pair[index] for stat, pair in _GAME_SCALE.items()}


@pytest.mark.parametrize(
    "query,minutes,games,metric",
    [
        ("Highest PPG 2025-26 minimum 1000 minutes", 1000, 1, "avg_pts"),
        ("Highest TS% 2025-26 minimum 1000 minutes", 1000, 1, "ts_pct"),
        ("Most points per game 2025-26 minimum 1500 minutes", 1500, 1, "avg_pts"),
        ("Best TS% in 2025-26 minimum 40 games and 1000 minutes", 1000, 40, "ts_pct"),
        ("Highest TS% 2025-26 minimum 1000 total minutes", 1000, 1, "ts_pct"),
    ],
)
def test_qualification_uses_all_selected_games(totals, query, minutes, games, metric):
    selected = totals[totals.clock.ge(minutes) & totals.games.ge(games)]
    possible = totals[totals.upper.ge(minutes) & totals.possible.ge(games)]
    assert set(selected.index) == set(possible.index)
    assert selected.clock.ne(selected.upper).any()
    result = search(query)
    assert result["complete"] and result["group_count"] == len(selected) > 0
    assert any("precision" in note for note in result["notes"])
    rows = list(pages(result))
    assert len(rows) == len(selected)
    assert {r["player_id"] for r in rows} == set(selected.index)
    scores = []
    for row in rows:
        line = selected.loc[row["player_id"]]
        assert row["sample"]["games"] == line.games
        if line.clock == line.upper:
            assert row["values"]["total_minutes"] == pytest.approx(line.clock)
        else:
            assert row["values"]["total_minutes"] is None
            assert "total_minutes" in row["missing"]
            assert row["evidence"]["eligibility_complete"]
        # TS% uses the pooled attempts, including the 0.44 weight on FTAs.
        if metric == "ts_pct":
            score = Fraction(25 * int(line.pts), int(50 * line.fga + 22 * line.fta))
        else:
            score = Fraction(int(line.pts), int(line.games))
        assert row["value"] == row["values"][metric] == pytest.approx(float(score))
        scores.append(score)
    assert scores == sorted(scores, reverse=True)


def test_cutoff_inside_a_short_clock_is_still_uncertain(totals):
    # Use an interior cutoff, selected independently from the highest TS%
    # line with an unresolved time. Its shooting inputs are not in dispute.
    ratio = totals.pts / (2 * (totals.fga + 0.44 * totals.fta))
    uncertain = totals[totals.clock.ne(totals.upper) & totals.clock.gt(1000)]
    player = ratio.loc[uncertain.index].idxmax()
    cutoff = (totals.loc[player, "clock"] + totals.loc[player, "upper"]) / 2
    lower, upper = totals.clock.ge(cutoff).sum(), totals.upper.ge(cutoff).sum()
    assert lower < upper
    board = search(f"Highest TS% 2025-26 minimum {cutoff} minutes")
    assert not board["complete"] and not board["membership_complete"]
    assert board["group_count"] == lower
    assert board["rows"][0]["rank"] is None and board["rows"][0]["value"] < ratio[player]
    count = search(f"How many players played at least {cutoff} minutes in 2025-26?")
    (row,) = count["rows"]
    assert not count["complete"] and row["values"]["players"] is None
    assert row["evidence"]["value_ranges"]["players"] == [lower, upper]


def test_cumulative_milestones_and_population(totals):
    steals = search("Who had at least 100 steals in 2025-26?")
    assert {r["player_id"]: r["value"] for r in pages(steals)} == totals.stl[
        totals.stl >= 100
    ].to_dict()
    minutes = search("How many players played at least 1000 minutes in 2025-26?")
    assert minutes["rows"][0]["values"]["players"] == totals.clock.ge(1000).sum()
    smaller = search("How many players had 85 blocks in 2025-26?")
    assert smaller["rows"][0]["values"]["players"] == totals.blk.ge(85).sum()
    blocks = search("How many players had 100 blocks in 2025-26?")
    assert blocks["rows"][0]["values"]["players"] == (totals.blk >= 100).sum()
    both = search("Players with 500+ rebounds and 300+ assists in 2025-26")
    selected = totals[totals.reb.ge(500) & totals.ast.ge(300)]
    assert {r["player_id"]: r["values"] for r in pages(both)} == {
        pid: {"total_reb": r.reb, "total_ast": r.ast} for pid, r in selected.iterrows()
    }


def test_subjects_performances_and_season_totals(boxes, totals):
    for label, stat, floor in (("rebounds", "reb", 20), ("blocks", "blk", 5)):
        games = boxes[boxes[stat] >= floor]
        subjects = search(f"How many players had {floor} {label} in 2025-26?")
        (row,) = subjects["rows"]
        assert row["value"] == games.player_id.nunique() < len(games)
        assert row["sample"]["performances"] == len(games)
        assert set(map(int, row["game_ids"])) == set(games.game_id)
        listing = search(f"Players with {floor}+ {label} in 2025-26")
        assert {r["player_id"]: r["value"] for r in pages(listing)} == (
            games.player_id.value_counts().to_dict()
        )
    both = boxes[(boxes.stl >= 5) & (boxes.blk >= 5)]
    paired = search("Players with 5+ steals and 5+ blocks in 2025-26")
    assert {(r["player_id"], int(g)) for r in pages(paired) for g in r["game_ids"]} == set(
        zip(both.player_id, both.game_id, strict=True)
    )
    cumulative = search("Who had 50 steals in 2025-26?")
    assert {r["player_id"]: r["value"] for r in pages(cumulative)} == (
        totals.stl[totals.stl >= 50].to_dict()
    )
    empty = search("How many players had 50 steals in a game in 2025–26?")
    assert empty["complete"] and not empty["rows"] and not boxes.stl.ge(50).any()


def test_minutes_as_a_game_filter_keep_uncertain_clocks(boxes):
    sample = boxes[boxes.player_name == "Nikola Jokić"]
    exact = sample.source_minutes.gt(0) & (sample.minutes - sample.source_minutes).abs().lt(1)
    definite = sample.clock - (~exact).astype(int) >= 35
    possible = sample.clock + (~exact).astype(int) >= 35
    result = search("Jokic PPG 2025-26 minimum 35 minutes")
    assert result["excluded"] == (possible & ~definite).sum()
    assert result["complete"] == definite.equals(possible)
    (row,) = result["rows"]
    assert row["value"] == sample.pts[definite].mean()
    assert set(map(int, row["game_ids"])) == set(sample.game_id[definite])


@pytest.mark.parametrize(
    "rate,shot,games,minutes,attempts",
    [
        ("3P%", "fg3", 1, 0, 5),
        ("3P%", "fg3", 50, 0, 5),
        ("3P%", "fg3", 1, 1500, 5),
        ("FG%", "fg", 50, 0, 10),
        ("FT%", "ft", 40, 0, 5),
    ],
)
def test_volume_checks_all_appearances_before_ranking(totals, rate, shot, games, minutes, attempts):
    made, taken = shot + "m", shot + "a"
    prefix = f"{games} games and " if games > 1 else f"{minutes} minutes and " if minutes else ""
    unit = "attempts" if shot == "fg3" else taken.upper()
    board = search(f"Best {rate} in 2025–26 minimum {prefix}{attempts} {unit} per game")
    eligible = totals[
        (totals.games >= games)
        & (totals.clock >= minutes)
        & (totals[taken] >= attempts * totals.games)
    ]
    assert board["complete"] and board["group_count"] == len(eligible)
    rows = list(pages(board))
    assert {r["player_id"] for r in rows} == set(eligible.index)
    fractions = []
    for row in rows:
        line = eligible.loc[row["player_id"]]
        score = Fraction(int(line[made]), int(line[taken]))
        assert row["value"] == float(score)
        assert row["rate_inputs"][shot + "_pct"] == [line[made], line[taken]]
        assert row["sample"]["games"] == line.games
        assert row["values"]["avg_" + taken] == line[taken] / line.games
        fractions.append(score)
    assert fractions == sorted(fractions, reverse=True)


def test_shared_average_qualifies_both_columns(totals):
    result = search("Highest TS% 2025-26 minimum 20 points and five assists per game")
    eligible = totals[(totals.pts >= 20 * totals.games) & (totals.ast >= 5 * totals.games)]
    assert result["complete"] and result["group_count"] == len(eligible)
    rows = list(pages(result))
    assert {r["player_id"] for r in rows} == set(eligible.index)
    for row in rows:
        line = eligible.loc[row["player_id"]]
        assert row["values"]["avg_pts"] == line.pts / line.games
        assert row["values"]["avg_ast"] == line.ast / line.games
        assert row["value"] == pytest.approx(25 * line.pts / (50 * line.fga + 22 * line.fta))


def test_filtering_attempts_rebuilds_the_shooting_sample(boxes):
    shots = boxes[(boxes.fg3a >= 5) & ~boxes.won]
    expected = shots.groupby("player_id").filter(lambda g: len(g) >= 12).groupby("player_id")
    board = search("Best 3P% in losses with 5+ attempts in at least 12 games in 2025-26")
    assert board["group_count"] == expected.ngroups
    for row in board["rows"]:
        group = expected.get_group(row["player_id"])
        assert row["value"] == group.fg3m.sum() / group.fg3a.sum()
        assert set(map(int, row["game_ids"])) == set(group.game_id)


@pytest.mark.parametrize(
    "who,condition,shot,minimum,club",
    [
        ("Stephen Curry", "3P% with 10+ attempts", "fg3", 10, None),
        ("Jalen Brunson", "3P% when he has 10+ 3PA", "fg3", 10, None),
        ("Jalen Brunson", "FG% on 20+ FGA", "fg", 20, None),
        ("Jalen Brunson", "FT% with 10+ free throw attempts", "ft", 10, None),
        ("Knicks", "3P% with 40+ attempts", "fg3", 40, "NYK"),
        ("Lakers", "FG% when they have 90+ FGA", "fg", 90, "LAL"),
    ],
)
def test_named_rate_pools_only_selected_boxes(
    restored_data, boxes, who, condition, shot, minimum, club
):
    if club:
        teams = pd.read_csv(restored_data / "raw/team_game_stats" / REGULAR)
        sample = teams[teams.team_abbr == club]
    else:
        sample = boxes[boxes.player_name == who]
    games = sample[sample[shot + "a"] >= minimum]
    assert 0 < len(games) < len(sample)
    made, taken = games[shot + "m"].sum(), games[shot + "a"].sum()
    result = search(f"{who} {condition} 2025-26")
    assert result["complete"] and not result["request"].get("min_attempts")
    assert result["request"]["steps"] == [{"stat": shot + "a", "min_value": minimum}]
    (row,) = result["rows"]
    assert set(map(int, row["game_ids"])) == set(games.game_id)
    assert row["sample"]["games"] == len(games)
    assert (row["sample"]["numerator"], row["sample"]["denominator"]) == (made, taken)
    assert row["value"] == made / taken


def test_qualifying_averages_are_not_box_conditions(boxes, totals):
    leaderboard = search("Who led the league in average rebounds with 5+ APG in 2025-26?")
    selected = totals[totals.ast >= 5 * totals.games]
    means = selected.reb / selected.games
    assert {r["player_id"]: r["value"] for r in pages(leaderboard)} == means.to_dict()
    filtered = search("Who led the league in average rebounds in games with 5+ assists in 2025-26?")
    game_means = boxes[boxes.ast >= 5].groupby("player_id").reb.mean()
    assert filtered["group_count"] == len(game_means) > len(selected)
    for row in filtered["rows"]:
        assert row["value"] == game_means[row["player_id"]]


def test_team_games_and_team_milestones(restored_data):
    teams = pd.read_csv(restored_data / "raw/team_game_stats" / REGULAR)
    by_team = teams.groupby("team_id").ast.sum()
    total = search("How many teams had at least 2100 assists in 2025-26?")
    assert total["rows"][0]["values"]["teams"] == (by_team >= 2100).sum()
    once = search("How many teams had 40 assists in a single game in 2025-26?")
    matches = teams[teams.ast >= 40]
    assert once["rows"][0]["values"]["teams"] == matches.team_id.nunique() < len(matches)
    scored = search("How many teams scored 150 points in 2025-26?")
    assert scored["rows"][0]["values"]["teams"] == teams[teams.pts >= 150].team_id.nunique()
    scores = teams.set_index(["game_id", "team_id"]).pts
    against = teams.set_index(["game_id", "opponent_team_id"]).index.map(scores)
    wins = teams[(teams.pts >= 120) & (teams.pts > against)]
    ranked = search("Most team wins with at least 120 points 2025-26")
    assert {
        r["team_id"]: r["value"] for r in pages(ranked)
    } == wins.team_id.value_counts().to_dict()
    first = teams.sort_values(["game_date", "game_id"]).groupby("team_id").head(10)
    count = search("How many teams scored 130 points in their first 10 games in 2025-26?")
    assert count["rows"][0]["values"]["teams"] == first[first.pts >= 130].team_id.nunique()


def test_qualify_the_window_after_applying_its_outcome_filter(boxes):
    ordered = boxes.sort_values(["game_date", "game_id"])
    opening = ordered.groupby("player_id").head(10)
    count = search("How many players had 4 blocks in their first 10 games in 2025-26?")
    assert count["rows"][0]["values"]["players"] == opening[opening.blk >= 4].player_id.nunique()
    first_wins = ordered[ordered.won].groupby("player_id").head(10)
    sizes = []
    for words, sample in (
        ("wins in the first 10 games", opening[opening.won]),
        ("the first 10 wins", first_wins),
    ):
        grouped = sample.groupby("player_id")
        enough = grouped.clock.sum().ge(150)
        assert enough.equals(grouped.upper.sum().ge(150))
        means = grouped.pts.mean()[enough]
        board = search(f"Highest PPG in {words} in 2025-26 minimum 150 minutes")
        assert board["group_count"] == len(means)
        assert board["rows"][0]["values"]["avg_pts"] == means.max()
        for row in board["rows"]:
            assert row["values"]["avg_pts"] == means[row["keys"]["player"]]
        sizes.append(len(means))
    assert sizes[0] < sizes[1]


def test_games_keep_repeats_and_ties_across_pages(boxes):
    best = boxes.nlargest(10, "pts", keep="all")
    assert best.player_id.duplicated().any()
    ranks = best.pts.rank(ascending=False, method="min")
    expected = {
        (t.player_id, f"{t.game_id:010d}"): (t.pts, ranks[i], (best.pts == t.pts).sum())
        for i, t in best.iterrows()
    }
    board = search("Highest scoring games in 2025-26", 10)
    assert board["has_more"] and board["group_count"] == len(boxes)
    # Later snapshots can confirm a short appearance through independent
    # substitution evidence. Compare coverage to the source ledger either way.
    unresolved = sum(boxes.attrs["optional"].values())
    assert board["excluded"] == unresolved
    assert board["complete"] == (unresolved == 0)
    assert len(board.get("possible_entrants", [])) == unresolved
    limited = search("Top 10 scoring games in 2025-26", 4)
    rows = list(pages(limited))
    assert limited["complete"] and len(rows) == len(expected)
    assert [r["group"] for r in rows] == [r["group"] for r in board["rows"]]
    assert {
        (r["group"]["player"], r["group"]["game"]): (r["value"], r["rank"], r["tied"]) for r in rows
    } == expected
    tied = search("Top 4 scoring games in 2025-26")
    assert len(tied["rows"]) == len(boxes.nlargest(4, "pts", keep="all")) > 4


def test_leaderboard_changes_sample_only(restored_data, boxes):
    raw = restored_data / "raw"
    losses = boxes[~boxes.won]
    roster = pd.read_csv(raw / "rosters/2025-26.csv")
    first_year = set(roster[roster.experience_years.eq(0)].player_id)
    # Newer generations include NBA first-season evidence for players omitted
    # from the team rosters. Only count them if they actually appeared.
    if (restored_data / "metadata/roster-sources/historical-v1.json").is_file():
        directory = json.loads((raw / "player_directory/playerindex-2027.json").read_bytes())
        people = directory["resultSets"][0]
        players = pd.DataFrame(people["rowSet"], columns=people["headers"])
        newcomers = players[
            players.FROM_YEAR.eq("2025") & ~players.PERSON_ID.isin(roster.player_id)
        ]
        first_year.update(newcomers.PERSON_ID)
    rookies = boxes[boxes.player_id.isin(first_year)]
    roles = pd.read_csv(raw / "player_game_starter_roles" / REGULAR)
    trusted = roles[roles.role_source_trusted.eq(1)]
    starts = trusted[trusted.starter_flag.eq(1)]
    bench = trusted[trusted.starter_flag.eq(0)]
    for words, sample in (
        ("Scoring leaders", boxes),
        ("Scoring leaders in losses", losses),
        ("Rookie scoring leaders", rookies),
        ("Scoring leaders among starters", boxes.merge(starts[KEY], on=KEY, validate="1:1")),
        ("Bench scoring leaders", boxes.merge(bench[KEY], on=KEY, validate="1:1")),
    ):
        means = sample.groupby("player_id").pts.mean()
        result = search(words + " 2025-26")
        assert result["unit"] == "PPG" and result["group_count"] == len(means)
        for row in result["rows"]:
            assert row["value"] == means[row["player_id"]]
            assert row["sample"]["performances"] == sample.player_id.eq(row["player_id"]).sum()
            assert row["rank"] == 1 + (means > row["value"]).sum()
    totals = losses.groupby("player_id").pts.sum()
    first = search("Most points in losses 2025-26")["rows"][0]
    assert first["value"] == totals[first["player_id"]] == totals.max()


def test_club_absence_uses_the_named_roster_even_after_a_move(restored_data):
    question = "Who scored the most in games Giannis missed for the Bucks"
    current = search(question + "?")
    past = search(question + " in 2025-26?")
    for season, result in [("2026-27", current), ("2025-26", past)]:
        q = result["request"]
        assert q["season"] == season and q["subject"] == "player"
        assert q["team_ids"] == [1610612749] and not q.get("opponent_ids")
        assert q["metric"] == "pts" and q["calculation"] == "total"
        (step,) = q["steps"]
        assert step["player_id"] == 203507 and step["state"] == "missed"
        assert step.get("side", "team") == "team"
        assert not any("opposing roster" in note for note in result["notes"])
    # The same player now appears for another club. A season's team
    # record alone cannot establish that he missed games for Milwaukee.
    stats = restored_data / "qualified_slices/2026-27_regular_season/raw/player_game_stats"
    players = pd.read_csv(stats / "2026-27_regular_season.csv")
    clubs = set(players[players.player_id.eq(203507)].team_abbr)
    assert clubs == {"MIA"}
    assert current["context_only"] and not current["rows"]
    assert past["rows"][0]["player_name"] == "Ryan Rollins"
    assert not past["complete"]


def test_directional_team_shooting(restored_data):
    folder = restored_data / "qualified_slices/2026-27_regular_season/raw/team_game_stats"
    sides = pd.read_csv(folder / "2026-27_regular_season.csv")
    for team, opponent in (("Celtics", "Knicks"), ("Knicks", "Celtics")):
        result = search(f"{team} vs {opponent} 3P%")
        (row,) = result["rows"]
        own = "BOS" if team == "Celtics" else "NYK"
        meetings = sides[(sides.team_abbr == own) & sides.opponent_team_abbr.isin(["BOS", "NYK"])]
        assert row["team_id"] == meetings.team_id.unique().item()
        assert result["request"]["opponent_ids"] == list(meetings.opponent_team_id.unique())
        assert row["game_ids"] == [f"{g:010d}" for g in meetings.game_id]
        assert row["value"] == meetings.fg3m.sum() / meetings.fg3a.sum()
