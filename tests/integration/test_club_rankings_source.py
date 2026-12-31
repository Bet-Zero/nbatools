"""Check the selected games and ranked populations directly from published boxes."""

from datetime import date

import pandas as pd
import pytest

from nbatools.data.seasons import request_calendar
from nbatools.http.search import run_search

pytestmark = pytest.mark.needs_data


def rows(question):
    with request_calendar(date(2026, 12, 25)):
        status, body = run_search("/query", {"query": question, "page_size": 50})
    assert status == 200, body.get("detail")
    return body["result"]["rows"]


@pytest.fixture(scope="module")
def players(restored_data):
    return pd.read_csv(restored_data / "raw/player_game_stats/2025-26_regular_season.csv")


def test_roster_average_uses_each_players_appearances_against_the_opponent(players):
    for team, opponent in [("LAL", "BOS"), ("BOS", "LAL")]:
        selected = players[(players.team_abbr == team) & (players.opponent_team_abbr == opponent)]
        groups = selected.groupby("player_id")
        top = groups.pts.mean().nlargest(3, keep="all")
        answer = rows(f"Top 3 {team} in PPG against {opponent} 2025-26")
        assert [r["value"] for r in answer] == pytest.approx(top.tolist())
        assert {r["player_id"] for r in answer} == set(top.index)
        for row in answer:
            assert row["sample"]["performances"] == groups.size()[row["player_id"]]


def test_rank_totals_only_in_the_matching_team_games(players):
    team = players[players.team_abbr == "PHI"]
    played = team.game_id[team.player_name == "Joel Embiid"]
    assert 0 < played.nunique() < team.game_id.nunique()
    for preposition, present in [("with", True), ("without", False)]:
        eligible = team[team.game_id.isin(played) == present]
        leaders = eligible.groupby("player_id").ast.sum().nlargest(4, keep="all")
        answer = rows(f"Top 4 Sixers in total assists {preposition} Joel Embiid 2025-26")
        assert {r["player_id"]: r["value"] for r in answer} == leaders.to_dict()


def test_attempt_floor_qualifies_each_shooter(players):
    club = players[players.team_abbr == "GSW"]
    shots = club.groupby("player_id")[["fg3m", "fg3a"]].sum()
    enough = shots[shots.fg3a >= 100]
    assert 0 < len(enough) < len(shots)
    values = (enough.fg3m / enough.fg3a).sort_values(ascending=False)
    answer = rows("Best three point shooters on Golden State min 100 attempts 2025-26")
    assert [r["value"] for r in answer] == pytest.approx(values.tolist())
    for row in answer:
        assert row["sample"]["denominator"] == enough.loc[row["player_id"], "fg3a"]


def test_standings_boundary_and_clock_select_the_expected_games(restored_data):
    boxes = pd.read_csv(restored_data / "raw/team_game_stats/2023-24_regular_season.csv")
    games = boxes[boxes.team_abbr == "LAL"]
    # Independently compare decisions, without computing a decimal win percentage.
    decisions = boxes.wl.map({"W": 1, "L": -1})
    final = decisions.groupby(boxes.team_abbr).sum()
    diff = games.opponent_team_abbr.map(final)
    assert set(games.opponent_team_abbr[diff == 0]) == {"HOU"}
    assert games.wl[diff == 0].value_counts().to_dict() == {"W": 2, "L": 2}

    def entering(game):
        prior = (boxes.game_date < game.game_date) & (boxes.team_abbr == game.opponent_team_abbr)
        return decisions[prior].sum(min_count=1)

    before = games.apply(entering, axis=1)
    for phrase, eligible in [
        ("with a winning record", diff > 0),
        ("that finished with a losing record", diff < 0),
        ("at .500", diff == 0),
        (".500 or better", diff >= 0),
        ("at or below .500", diff <= 0),
        ("with a winning record entering the game", before > 0),
        ("that were below .500 at tipoff", before < 0),
    ]:
        (row,) = rows(f"Lakers record against teams {phrase} in 2023-24")
        assert set(map(int, row["game_ids"])) == set(games.game_id[eligible])
        for key, result in [("wins", "W"), ("losses", "L")]:
            assert row["sample"][key] == (games.wl[eligible] == result).sum()


def test_traded_participant_and_player_ratio_use_the_selected_club_only(restored_data):
    boxes = pd.read_csv(restored_data / "raw/player_game_stats/2024-25_regular_season.csv")
    player = boxes[boxes.player_id == 1629029]
    assert set(player.team_abbr) == {"DAL", "LAL"}
    games = player.game_id[player.team_abbr == "DAL"]
    eligible = boxes[(boxes.team_abbr == "DAL") & boxes.game_id.isin(games)]
    counts = eligible.groupby("player_id").agg(
        games=("game_id", "size"), ast=("ast", "sum"), tov=("tov", "sum")
    )
    qualified = counts[(counts.games >= 10) & (counts.tov > 0)]
    ratios = qualified.ast / qualified.tov
    answer = rows("Best AST/TO on the Mavericks with Luka playing 2024-25 min 10 games")
    assert [r["values"]["ratio"] for r in answer] == pytest.approx(
        ratios.sort_values(ascending=False).tolist()
    )
    for row in answer:
        assert row["values"]["games"] == qualified.loc[row["keys"]["player"], "games"]
