"""Independent checks for explicit context qualification, separate from daily advancement."""

import pandas as pd
import pytest

from nbatools.data.qualified_slices import _specs
from nbatools.pipeline.season_context import season_roster, validate_advanced


def inputs():
    sides = dict(
        game_id=[1, 1],
        team_id=[3, 5],
        wl=["W", "L"],
        game_date=["2026-12-01"] * 2,
        team_abbr=["A", "B"],
    )
    boxes = pd.DataFrame({**sides, "minutes": [239, 242], "pts": [110, 99]})
    # Team A used 100 possessions. Its opponent used 99.
    games = pd.DataFrame(
        {
            **sides,
            "minutes": [48, 48],
            "possessions": [100, 99],
            "off_rating": [110, 100],
            "def_rating": [100, 110],
            "net_rating": [10, -10],
            "pace": [99.5] * 2,
        }
    )
    totals = games[
        ["team_id", "off_rating", "def_rating", "net_rating", "pace", "possessions"]
    ].assign(wins=[1, 0], losses=[0, 1], games_played=1, win_pct=[1, 0])
    standings = totals[["team_id", "wins", "losses", "win_pct"]].assign(
        conference="A", conference_rank=[1, 2]
    )
    return games, boxes, totals, standings


@pytest.mark.parametrize(
    "damage",
    [
        "possession",
        "duplicate",
        "side",
        "rating",
        "standing",
        "season",
        "net",
        "elapsed",
        "rank",
        None,
    ],
)
def test_same_sample_advanced(damage):
    games, boxes, totals, standings = inputs()
    if damage == "possession":
        games.loc[1, "possessions"] = 100
    if damage == "duplicate":
        games = pd.concat([games, games.iloc[:1]])
    if damage == "side":
        games.loc[0, "team_id"] = 7
    if damage == "rating":
        games.loc[0, "def_rating"] = 99
    if damage == "standing":
        standings.loc[1, "wins"] = 1
    if damage == "season":
        totals.loc[0, "possessions"] = 99
    if damage == "net":
        totals.loc[0, "net_rating"] = 9
    if damage == "elapsed":
        games.loc[0, "minutes"] = 53
    if damage == "rank":
        standings.loc[0, "conference_rank"] = 2
    if damage:
        with pytest.raises(ValueError):
            validate_advanced(games, boxes, season_totals=totals, standings=standings)
    else:
        validate_advanced(games, boxes, season_totals=totals, standings=standings)


def test_advanced_data_are_opt_in():
    core = [{"name": name} for name in ["games", "team_game_stats", "schedule"]]

    def select(rows):
        return {s.name for s in _specs({"validation": {"datasets": rows}})}

    assert "team_game_advanced" not in select(core)
    assert "team_game_advanced" in select([*core, {"name": "team_game_advanced"}])


def test_current_rookies_and_traded_players_require_actual_evidence():
    players = pd.DataFrame(
        dict(
            player_id=[11, 12, 13, 11],
            player_name=["A", "B", "C", "A"],
            team_id=[7, 8, 8, 9],
            team_abbr=["X", "Y", "Y", "Z"],
            season="2026-27",
        )
    )
    roster = players.iloc[[1, 3]].assign(experience_years=["5", "R"], position=["C", "G"])
    directory = pd.DataFrame(
        dict(PERSON_ID=[11, 12, 13], FROM_YEAR=[2025, 2021, 2020], POSITION=["G", "C", "F"])
    )
    # Rookie 11 was drafted a year earlier and played on two clubs in this season.
    verified = season_roster(roster, directory, players, {12, 13}, 2026)
    assert len(verified) == 4
    assert set(verified.loc[verified.is_rookie.eq(1), "team_id"]) == {7, 9}
    departed = verified.loc[verified.player_id.eq(13)].iloc[0]
    assert (
        pd.isna(departed.experience_years) and departed.is_rookie == 0 and departed.position == "F"
    )
    for history in ({11, 12, 13}, {12}):
        with pytest.raises(ValueError, match="Rookie"):
            season_roster(roster, directory, players, history, 2026)
    equivalent = roster.iloc[[1]].assign(experience_years=["0"])
    moved = equivalent.assign(team_id=7, team_abbr="X")
    multi = pd.concat([roster, equivalent, moved])
    traded = season_roster(multi, directory, players, {12, 13}, 2026)
    assert len(traded) == 4
    assert set(traded.loc[traded.player_id.eq(11), "team_id"]) == {7, 9}
    with pytest.raises(ValueError):
        season_roster(
            pd.concat([roster, moved.assign(experience_years=1)]),
            directory,
            players,
            {12, 13},
            2026,
        )


def test_departed_rookie_requires_verified_exp_from_the_same_season():
    players = pd.DataFrame(
        dict(
            player_id=[11, 12],
            player_name=["A", "B"],
            team_id=[7, 8],
            team_abbr=["X", "Y"],
            season="2026-27",
        )
    )
    roster = players.iloc[[1]].assign(experience_years=["5"], position=["C"])
    directory = pd.DataFrame(dict(PERSON_ID=[11, 12], FROM_YEAR=[2025, 2021], POSITION=["G", "C"]))
    earlier = players[["season", "player_id"]].assign(experience_years=[0, 5])

    def qualify(service, history=frozenset({12})):
        return season_roster(roster, directory, players, history, 2026, previous_service=service)

    verified = qualify(earlier).set_index("player_id")
    assert verified.loc[11, "team_id"] == 7 and verified.loc[11, "is_rookie"] == 1
    assert verified.loc[11, "evidence"] == "appearance_and_player_index"
    assert pd.isna(verified.loc[11, "experience_years"])  # Served by the separate service proof.
    for bad in (
        None,
        earlier.assign(season="2025-26"),
        earlier.assign(experience_years=[0, 4]),
        earlier.assign(experience_years=[1, 5]),
        earlier.assign(experience_years=[None, 5]),
        earlier.assign(player_id=[11, 11]),
        earlier.assign(player_id=[11, 22]),
    ):
        with pytest.raises(ValueError):
            qualify(bad)
    with pytest.raises(ValueError, match="Rookie"):
        qualify(earlier, {11, 12})
