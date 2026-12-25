"""Check relationships and units against independent arithmetic on another season."""

import json
from datetime import date

import pandas as pd
import pytest

from nbatools.data.seasons import request_calendar
from nbatools.http.search import run_search
from nbatools.interpretation import translate

pytestmark = pytest.mark.needs_data
SEASON = "2024-25"


def result(words):
    with request_calendar(date(2026, 12, 25)):
        status, body = run_search("/query", {"query": f"{words} {SEASON}", "page_size": 50})
    assert status == 200, body.get("detail")
    return body["result"]


@pytest.fixture(scope="module")
def players(restored_data):
    return pd.read_csv(restored_data / "raw/player_game_stats" / f"{SEASON}_regular_season.csv")


@pytest.fixture(scope="module")
def teams(restored_data):
    return pd.read_csv(restored_data / "raw/team_game_stats" / f"{SEASON}_regular_season.csv")


def test_presence_uses_the_correct_side_before_testing_absence(players):
    # One-club players throughout this season. Compare each scorer's own
    # appearances with the opposing or same-side game IDs, respectively.
    played = players[players.player_id == 1627750]
    assert set(played.team_abbr) == {"DEN"}
    for who, pid, key, side in [
        ("Stephen Curry", 201939, "opponent_team_abbr", "opponent"),
        ("Jokic", 203999, "team_abbr", "team"),
    ]:
        q = f"{who} ppg when Jamal Murray was out"
        step = translate(f"{q} {SEASON}").steps[0]
        assert (step.side, step.state) == (side, "missed")
        eligible = players[(players.player_id == pid) & (players[key] == "DEN")]
        expected = eligible.loc[~eligible.game_id.isin(played.game_id)]
        (row,) = result(q)["rows"]
        assert row["sample"]["performances"] == len(expected) > 0
        assert row["value"] == pytest.approx(expected.pts.mean())


def test_named_club_total_and_share(teams, players):
    visits = teams[
        (teams.team_abbr == "NYK") & (teams.opponent_team_abbr == "CLE") & (teams.is_away == 1)
    ]
    assert len(visits) > 1
    (row,) = result("Assists for the Knicks in Cleveland")["rows"]
    assert row["value"] == visits.ast.sum()
    (row,) = result("Knicks assists per game in Cleveland")["rows"]
    assert row["value"] == visits.ast.mean()
    club = teams[teams.team_abbr == "DEN"]
    scorer = players[players.player_id == 203999]
    (row,) = result("What share of the Nuggets points did Jokic score")["rows"]
    assert len(scorer) < len(club) == row["values"]["club.games"]
    assert row["values"]["share"] == pytest.approx(scorer.pts.sum() / club.pts.sum())


def test_shooting_rates_use_the_requested_denominator(teams, players):
    stats = players.groupby("player_id")[["fg3m", "fg3a"]].sum()
    valid = stats[(stats.fg3a >= 150) & (stats.fg3m * 100 > 36 * stats.fg3a)]
    response = result("Players shooting over 36% from three on at least 150 attempts")
    assert response["group_count"] == len(valid)
    for row in response["rows"]:
        line = valid.loc[row["player_id"]]
        assert row["values"]["fg3_pct"] == pytest.approx(line.fg3m / line.fg3a)
    qualifying = teams[teams.fgm * 2 > teams.fga]
    (row,) = result("How often did teams win when they shot over 50% from the field")["rows"]
    assert row["sample"]["wins"] == (qualifying.wl == "W").sum()
    assert row["value"] == pytest.approx((qualifying.wl == "W").mean())
    # A different question has one denominator entry per unequal pair.
    sides = teams.set_index("game_id")
    winners, losers = (sides[sides.wl == wl] for wl in ("W", "L"))
    difference = winners.fgm * losers.fga - losers.fgm * winners.fga
    (row,) = result("How often did the team that shot better from the field win")["rows"]
    assert row["values"]["wins"] == (difference > 0).sum()
    assert row["values"]["games"] == (difference != 0).sum() < len(winners)


def test_checkpoint_selects_finals_using_the_first_three_quarters(teams, restored_data):
    periods = pd.read_csv(
        restored_data / "raw/team_game_period_stats" / f"{SEASON}_regular_season.csv"
    )
    first_three = periods[(periods.period_family == "quarter") & (periods.source_end_period <= 3)]
    margins = first_three.groupby(["game_id", "team_abbr"]).pts.sum().unstack()
    behind = 2 * margins.DEN < margins.sum(axis=1)
    games = teams[(teams.team_abbr == "DEN") & teams.game_id.isin(behind.index[behind])]
    (row,) = result("Nuggets record when behind entering the fourth quarter")["rows"]
    assert row["values"]["games"] == len(games)
    assert row["values"]["wins"] == (games.wl == "W").sum()


def test_appearance_sum_and_frequency_have_distinct_units(players):
    sample = players[players.player_id == 203507]
    (row,) = result("Giannis PRA")["rows"]
    assert row["values"]["pts_reb_ast"] == pytest.approx(
        (sample.pts + sample.reb + sample.ast).mean()
    )
    (row,) = result("How often did Giannis score 30+ or have 12 assists")["rows"]
    expected = (sample.pts >= 30) | (sample.ast >= 12)
    assert row["values"]["matching_games"] == expected.sum()
    assert row["values"]["eligible_games"] == len(sample)


def test_player_ratings_match_the_full_season_publication(restored_data, players, teams):
    source = pd.read_csv(
        restored_data / "raw/player_season_advanced" / f"{SEASON}_regular_season.csv"
    )
    selected = source.loc[source.player_id == 1628369].iloc[0]
    assert selected.as_of_date == teams.game_date.max()
    assert selected.games_played == players.player_id.eq(selected.player_id).sum()
    for word, metric in [
        ("offensive rating", "off_rating"),
        ("drtg", "def_rating"),
        ("net rating", "net_rating"),
    ]:
        (row,) = result(f"Jayson Tatum {word}")["rows"]
        assert row["keys"] == dict(player=selected.player_id, season=SEASON)
        assert row["values"][metric] == pytest.approx(selected[metric])
        assert row["context"]["games_played"] == selected.games_played


def test_absence_frequency_with_zero_appearances_or_zero_absences(restored_data):
    boxes = pd.read_csv(restored_data / "raw/player_game_stats/2023-24_regular_season.csv")
    games = pd.read_csv(restored_data / "raw/team_game_stats/2023-24_regular_season.csv")
    for name, pid, team in [("Mikal Bridges", 1628969, "BKN"), ("Lonzo Ball", 1628366, "CHI")]:
        eligible = games[games.team_abbr == team]
        played = boxes[boxes.player_id == pid]
        assert len(played) in {0, len(eligible)}
        with request_calendar(date(2026, 12, 25)):
            status, body = run_search(
                "/query", dict(query=f"How often did {name} miss games 2023-24")
            )
        assert status == 200
        (row,) = body["result"]["rows"]
        assert row["values"]["eligible"] == len(eligible)
        assert row["values"]["miss_rate"] == 1 - len(played) / len(eligible)


def test_meetings_are_distinct_from_opposing_appearances(players):
    visits = players[(players.player_id == 201939) & (players.opponent_team_abbr == "DEN")]
    other = players.loc[players.player_id == 1627750, "game_id"]
    played = visits[visits.game_id.isin(other)]
    missed = visits[~visits.game_id.isin(other)]
    assert len(played) and len(missed)
    for words, reference, name in [
        ("with and without Jamal Murray", played, "played"),
        ("when Jamal Murray played vs when he was out", played, "played"),
        ("in all meetings vs when Jamal Murray was out", visits, "all_meetings"),
    ]:
        (row,) = result(f"Stephen Curry assists against Denver {words}")["rows"]
        values = row["values"]
        assert values["out.games"] == len(missed)
        assert values[f"{name}.games"] == len(reference)
        assert values["difference"] == pytest.approx(reference.ast.mean() - missed.ast.mean())
    on_club = translate("Stephen Curry assists on the Warriors 2024-25")
    opponent = translate("Stephen Curry assists on the Nuggets 2024-25")
    assert on_club.team_ids == (visits.team_id.iloc[0],) and not on_club.opponent_ids
    assert opponent.opponent_ids == (visits.opponent_team_id.iloc[0],) and not opponent.team_ids


@pytest.fixture(scope="module")
def confirmed(players, restored_data):
    # Whole-minute boxes can round a short appearance to zero. Check final
    # and period clocks, plus substitutions in generations that supply them.
    keys = ["game_id", "team_id", "player_id"]
    final = pd.read_csv(
        restored_data / "raw/player_game_availability" / f"{SEASON}_regular_season.csv",
        usecols=[*keys, "source", "source_minutes"],
    )
    clock = final.source.str.startswith("nba_official_finalbox:", na=False)
    periods = pd.read_csv(
        restored_data / "raw/player_game_period_stats" / f"{SEASON}_regular_season.csv",
        usecols=[*keys, "period_family", "minutes"],
    )
    positive = final[clock & final.source_minutes.gt(0)].set_index(keys).index
    partial = periods[periods.period_family.ne("half") & periods.minutes.gt(0)]
    evidence = set(positive) | set(partial.set_index(keys).index)
    folder = restored_data / "raw/rotation_evidence" / f"{SEASON}_regular_season"
    for path in folder.glob("*-gamerotation.json"):
        game = path.name.split("-")[0]
        shifts = json.loads(path.read_text())["resultSets"]
        play = json.loads((folder / f"{game}-playbyplayv3.json").read_text())["game"]
        assert play["gameId"] == game
        for side in shifts:
            for entry in side["rowSet"]:
                shift = dict(zip(side["headers"], entry, strict=True))
                key = int(game), shift["TEAM_ID"], shift["PERSON_ID"]
                if shift["OUT_TIME_REAL"] - shift["IN_TIME_REAL"] < 10 and any(
                    event["teamId"] == shift["TEAM_ID"]
                    and event["actionType"] == "Substitution"
                    and event["description"].startswith("SUB: " + shift["PLAYER_LAST"] + " FOR ")
                    for event in play["actions"]
                ):
                    evidence.add(key)
    return players[players.minutes.gt(0) | players.set_index(keys).index.isin(evidence)]


def test_named_ranks_against_all_qualified_peers(teams, confirmed):
    against = teams.groupby("opponent_team_abbr").pts.mean()
    (row,) = result("Bulls defense ranking by points allowed")["rows"]
    assert row["rank"] == 1 + (against < against["CHI"]).sum() > 1
    scores = teams.groupby("team_abbr").pts.mean()
    (row,) = result("Where did the Knicks rank in points per game")["rows"]
    assert row["rank"] == 1 + (scores > scores["NYK"]).sum() > 1
    totals = confirmed.groupby("player_id").pts.agg(["size", "sum"])
    leaders = totals.loc[totals["size"] >= 60, "sum"]
    (row,) = result("Where did Stephen Curry rank in total points min 60 games")["rows"]
    assert row["rank"] == 1 + (leaders > leaders[201939]).sum() > 1


def test_combined_counts_and_monthly_floors(confirmed):
    shooter = confirmed[confirmed.player_id == 201939]
    (row,) = result("Stephen Curry highest PRA in a game")["rows"]
    assert row["values"]["pts_reb_ast"] == (shooter.pts + shooter.reb + shooter.ast).max()
    monthly = confirmed.groupby(["player_id", confirmed.game_date.str[:7]]).ast.agg(
        ["size", "mean"]
    )
    valid = monthly.loc[monthly["size"] >= 10]
    page = result("Highest assists per game in a month minimum 10 games")
    assert page["group_count"] == len(valid)
    assert page["rows"][0]["values"]["avg_ast"] == pytest.approx(valid["mean"].max())
