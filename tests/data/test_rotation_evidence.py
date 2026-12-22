"""A zero-elapsed shift needs same-game substitution and a complete rotation."""

import pandas as pd
import pytest

from nbatools.data.participation.rotations import rotation_clocks


def sample():
    game = dict(game_id="0022300001", game_date="2023-11-01", home_team_id=1, away_team_id=2)
    listed = []
    rotation = dict(
        resource="gamerotation",
        parameters={"GameID": game["game_id"], "LeagueID": "00"},
        resultSets=[],
    )
    for team, side in [(1, "HomeTeam"), (2, "AwayTeam")]:
        records = []
        for person in range(team * 10, team * 10 + 5):
            records.append([game["game_id"], team, person, "Player", 0, 28800])
            listed.append(
                dict(
                    game_id=game["game_id"],
                    game_date=game["game_date"],
                    team_id=team,
                    player_id=person,
                    minutes=48,
                    pts=21 - team,
                )
            )
        if team == 1:
            records.append([game["game_id"], team, 15, "Guest", 28771, 28771])
            listed.append(
                dict(
                    game_id=game["game_id"],
                    game_date=game["game_date"],
                    team_id=team,
                    player_id=15,
                    minutes=0,
                    pts=0,
                )
            )
        rotation["resultSets"].append(
            dict(
                name=side,
                headers=[
                    "GAME_ID",
                    "TEAM_ID",
                    "PERSON_ID",
                    "PLAYER_LAST",
                    "IN_TIME_REAL",
                    "OUT_TIME_REAL",
                ],
                rowSet=records,
            )
        )
    actions = [
        dict(
            teamId=1,
            personId=10,
            playerName="Player",
            period=4,
            clock="PT00M02.90S",
            actionType="Substitution",
            description="SUB: Guest FOR Player",
        ),
        dict(
            teamId=1,
            personId=15,
            playerName="Guest",
            period=4,
            clock="PT00M02.90S",
            actionType="Substitution",
            description="SUB: Player FOR Guest",
        ),
        dict(
            teamId=0,
            personId=0,
            period=4,
            clock="PT00M00.00S",
            actionType="period",
            subType="end",
            scoreHome="100",
            scoreAway="95",
        ),
    ]
    return (
        game,
        pd.DataFrame(listed),
        rotation,
        {"game": dict(gameId=game["game_id"], actions=actions)},
    )


def test_zero_elapsed_time_is_distinct_from_absence():
    assert rotation_clocks(*sample()) == {15: 0.0}


@pytest.mark.parametrize(
    "damage",
    [
        "game",
        "side",
        "entry",
        "exit",
        "duration",
        "team",
        "score",
        "identity",
        "date",
        "clock",
        "incomplete",
    ],
)
def test_require_two_consistent_official_sources(damage):
    game, listed, rotation, plays = sample()
    actions = plays["game"]["actions"]
    if damage == "game":
        plays["game"]["gameId"] = "0022300002"
    elif damage == "side":
        actions[1]["teamId"] = 2
    elif damage == "entry":
        del actions[0]
    elif damage == "exit":
        del actions[1]
    elif damage == "duration":
        rotation["resultSets"][0]["rowSet"][-1][-1] += 1
    elif damage == "team":
        game["home_team_id"] = 3
    elif damage == "score":
        actions[-1]["scoreAway"] = "96"
    elif damage == "identity":
        actions[1]["personId"] = 11
    elif damage == "date":
        game["game_date"] = "2023-11-02"
    elif damage == "clock":
        actions[1]["clock"] = "PT00M03.00S"
    elif damage == "incomplete":
        listed = listed.iloc[1:]
    with pytest.raises(ValueError):
        rotation_clocks(game, listed, rotation, plays)
