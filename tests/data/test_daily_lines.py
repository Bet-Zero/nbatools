"""Synthetic comparisons of individual game credits and dated official evidence."""

import json

import pandas as pd
import pytest

from nbatools.operations.daily_evidence import (
    KIND,
    PLAYER_GAMES,
    PLAYER_TOTALS,
    SEASON,
    TURNOVER_SOURCES,
)
from tools import daily_data_trial as trial
from tools.daily_lines import FIELDS, review_lines

GAME = "0022600975"
DAY = "2027-03-10"
BOX = f"boxscoretraditionalv3/2027/{GAME}.json"


def table(rows, name, **filters):
    data = dict(name=name, headers=list(rows.columns), rowSet=rows.values.tolist())
    return json.dumps(dict(parameters=filters, resultSets=[data])).encode()


def totals(players):
    frame = players.groupby("PLAYER_ID")[list(FIELDS)].sum().reset_index()
    frame["GP"] = players.groupby("PLAYER_ID").size().to_numpy()
    return table(
        frame,
        "LeagueDashPlayerStats",
        LeagueID="00",
        Season=SEASON,
        SeasonType=KIND,
        MeasureType="Base",
        PerMode="Totals",
    )


def slate(*, neutral=False):
    teams, players = [], []
    box = dict(gameId=GAME, homeTeamId=1, awayTeamId=2)
    for t, name, team, opp, margin in (
        (1, "homeTeam", "MIL", "TOR", 6),
        (2, "awayTeam", "TOR", "MIL", -6),
    ):
        matchup = team + (" @ " if t == 2 or neutral else " vs. ") + opp
        common = dict(
            GAME_ID=GAME,
            TEAM_ID=t,
            TEAM_ABBREVIATION=team,
            GAME_DATE=DAY,
            MATCHUP=matchup,
            WL="W" if margin > 0 else "L",
        )
        side = box[name] = dict(teamId=t, teamTricode=team, players=[])
        for i in range(6):
            stats = dict(
                PTS=16 if t == 1 else 15,
                FGM=6,
                FGA=10,
                FG3M=2,
                FG3A=4,
                FTM=2 if t == 1 else 1,
                FTA=3,
                OREB=1,
                DREB=3,
                REB=4,
                AST=2,
                STL=1,
                BLK=1,
                TOV=1,
                PF=3,
                MIN=40.0,
                PLUS_MINUS=5 if t == 1 else -5,
            )
            pid = t * 10 + i
            players.append(dict(common, PLAYER_ID=pid, **stats))
            line = {field: stats[col] for col, field in FIELDS.items()}
            line["minutes"] = "40:00"
            side["players"].append(dict(personId=pid, statistics=line))
        sums = {f: v * 6 for f, v in stats.items()}
        sums["PLUS_MINUS"] = margin
        teams.append(dict(common, **sums))
        side["statistics"] = dict(points=sums["PTS"])
    sides, logs = pd.DataFrame(teams), pd.DataFrame(players)
    files = {
        BOX: json.dumps(dict(boxScoreTraditional=box)).encode(),
        TURNOVER_SOURCES["base"]: table(sides, "TeamGameLogs"),
        PLAYER_TOTALS: totals(logs),
    }
    schedule = pd.DataFrame(
        [
            dict(
                game_id=int(GAME),
                status="Final",
                game_date=DAY,
                source_home_team_id=1,
                source_away_team_id=2,
                source_is_neutral=int(neutral),
                neutral_site=int(neutral),
                home_score=96,
                away_score=90,
                home_away_designation_trusted=int(not neutral),
                site_type="neutral" if neutral else "home",
            )
        ]
    )
    return sides, logs, files, schedule


def test_aligned_players_only_use_the_already_required_traditional_box():
    teams, players, files, schedule = slate()
    teams.loc[0, "PLUS_MINUS"] = 0
    reads = []

    def read(name):
        reads.append(name)
        return files[name]

    review = review_lines(teams, players, [GAME], {}, read, set(), schedule=schedule)
    assert reads == [BOX]
    assert not review.revisions and not review.disputed


@pytest.mark.parametrize("field", list(FIELDS))
def test_balanced_field_transfers_cannot_pass_as_an_ordinary_box(field):
    teams, players, files, schedule = slate()
    corrected = players.copy()
    players.loc[0, field] -= 1
    players.loc[1, field] += 1
    games = set()
    review = review_lines(teams, players, [GAME], {}, files.__getitem__, games, schedule=schedule)
    assert games == {GAME}
    assert set(review.disputed) == {(GAME, 1, i, field) for i in (10, 11)}
    with pytest.raises(trial.GameRecoveryError, match=GAME):
        review.require_repairs(players)
    review.require_repairs(corrected)


def test_prior_revision_needs_scoped_per_player_evidence_and_preserves_exact_clocks():
    teams, players, files, schedule = slate()
    prior = (
        players.rename(columns=str.lower)
        .rename(columns={"min": "minutes"})
        .set_index(["game_id", "team_id", "player_id"])
    )
    players.loc[0, ["MIN", "AST"]] -= [1.25, 1]
    players.loc[1, ["MIN", "AST"]] += [1.25, 1]
    files[PLAYER_TOTALS] = totals(players)
    games = set()

    def check():
        return review_lines(
            teams, players, [], {}, files.__getitem__, games, prior_player=prior, schedule=schedule
        )

    result = check()
    assert result.prior == [GAME] and not games
    assert {k[3] for k in result.revisions} == {"MIN", "AST"}
    assert result.revisions[GAME, 1, 10, "MIN"]["log"] == 38.75
    docs = json.loads(files[PLAYER_TOTALS])
    docs["parameters"]["TeamID"] = 1
    files[PLAYER_TOTALS] = json.dumps(docs).encode()
    with pytest.raises(trial.GameRecoveryError, match=GAME):
        check()
    del files[PLAYER_TOTALS]
    with pytest.raises(trial.GameRecoveryError, match=GAME):
        check()


def game_logs(logs):
    return table(
        logs.assign(SEASON_ID="22026"),
        "LeagueGameLog",
        LeagueID="00",
        Season=SEASON,
        SeasonType=KIND,
        PlayerOrTeam="P",
        Sorter="DATE",
        Direction="ASC",
    )


@pytest.mark.parametrize("field", ["AST", "MIN", "PLUS_MINUS"])
def test_first_observation_same_fault_in_game_and_totals_is_not_two_witnesses(field):
    teams, logs, files, _ = slate()
    files[PLAYER_GAMES] = game_logs(logs)
    logs.at[0, field] -= 1
    logs.at[1, field] += 1
    files[PLAYER_TOTALS] = totals(logs)
    cases = set()

    def check():
        return review_lines(teams, logs, [GAME], {}, files.__getitem__, cases)

    if field == "AST":
        with pytest.raises(trial.GameRecoveryError, match=GAME):
            check()
    else:
        review = check()
        assert review.event_lineups == cases == {GAME}
        assert {r["basis"] for r in review.revisions.values()} == {"event_lineup_and_season_totals"}
    cases.clear()
    files.pop(PLAYER_GAMES)
    with pytest.raises(trial.GameRecoveryError, match=GAME):
        check()


def test_same_player_offsets_across_games_require_game_specific_evidence():
    teams, players, files, _ = slate()
    second = "0022600982"
    files[BOX.replace(GAME, second)] = files[BOX].replace(GAME.encode(), second.encode())
    logs = pd.concat([players, players.assign(GAME_ID=second)], ignore_index=True)
    games = pd.concat([teams, teams.assign(GAME_ID=second)], ignore_index=True)
    files[TURNOVER_SOURCES["base"]] = table(games, "TeamGameLogs")
    files[PLAYER_TOTALS] = totals(logs)
    for i, d in [(0, 1), (1, -1)]:
        logs.at[i, "STL"] += d
        logs.at[i + len(players), "STL"] -= d

    def check():
        return review_lines(games, logs, [GAME, second], {}, files.__getitem__, set())

    with pytest.raises(trial.GameRecoveryError, match=GAME):
        check()
    files[PLAYER_GAMES] = game_logs(logs)
    assert {v["basis"] for v in check().revisions.values()} == {"player_game_and_season_totals"}
    logs.at[0, "STL"] -= 2
    logs.at[len(players), "STL"] += 2
    logs.at[1, "STL"] += 2
    logs.at[1 + len(players), "STL"] -= 2
    with pytest.raises(trial.GameRecoveryError, match=GAME):
        check()


def test_equal_and_opposite_minutes_in_different_games_need_exact_lineups():
    teams, players, files, _ = slate()
    second = "0022600982"
    files[BOX.replace(GAME, second)] = files[BOX].replace(GAME.encode(), second.encode())
    logs = pd.concat([players, players.assign(GAME_ID=second)], ignore_index=True)
    games = pd.concat([teams, teams.assign(GAME_ID=second)], ignore_index=True)
    files[TURNOVER_SOURCES["base"]] = table(games, "TeamGameLogs")
    files[PLAYER_TOTALS] = totals(logs)
    files[PLAYER_GAMES] = game_logs(logs)
    for i, delta in [(0, 0.25), (1, -0.25)]:
        logs.at[i, "MIN"] += delta
        logs.at[i + len(players), "MIN"] -= delta
    cases = set()
    result = review_lines(games, logs, [GAME, second], {}, files.__getitem__, cases)
    assert cases == result.event_lineups == {GAME, second}
    assert {row["basis"] for row in result.revisions.values()} == {"event_lineup_and_season_totals"}
    logs.at[0, "MIN"] += 0.25
    logs.at[1, "MIN"] -= 0.25
    with pytest.raises(trial.GameRecoveryError, match=GAME):
        review_lines(games, logs, [GAME, second], {}, files.__getitem__, set())


def test_return_to_rounded_box_must_not_erase_published_fractional_seconds():
    teams, logs, files, _ = slate()
    prior = logs.rename(columns=str.lower).rename(columns={"min": "minutes"})
    prior.loc[0, "minutes"] += 0.4 / 60
    prior.loc[1, "minutes"] -= 0.4 / 60
    prior = prior.set_index(["game_id", "team_id", "player_id"])
    del files[PLAYER_TOTALS]
    with pytest.raises(trial.GameRecoveryError, match=GAME):
        review_lines(teams, logs, [], {}, files.__getitem__, set(), prior_player=prior)
    files[PLAYER_TOTALS] = totals(logs)
    result = review_lines(teams, logs, [], {}, files.__getitem__, set(), prior_player=prior)
    assert len(result.revisions) == 2


def test_designated_neutral_teams_require_exact_schedule_box_and_opponents():
    teams, players, files, schedule = slate(neutral=True)
    teams.loc[0, "MATCHUP"] = "TOR @ MIL"

    def check(calendar=schedule):
        return review_lines(teams, players, [GAME], {}, files.__getitem__, set(), schedule=calendar)

    assert check().neutral == {GAME: [1, 2]}
    for row in (
        dict(source_is_neutral=0),
        dict(site_type="home"),
        dict(home_score=95),
        dict(source_home_team_id=2),
        dict(home_away_designation_trusted=1),
        dict(status="Scheduled"),
        dict(game_date="2027-03-11"),
    ):
        with pytest.raises(trial.GameRecoveryError, match=GAME):
            check(schedule.assign(**row))
    teams.loc[0, "MATCHUP"] = "MIN @ MIL"
    with pytest.raises(trial.GameRecoveryError, match=GAME):
        check()
    teams.loc[0, "MATCHUP"] = "TOR @ MIL"
    players.loc[2, "MATCHUP"] = "MIL @ MIN"
    with pytest.raises(trial.GameRecoveryError, match=GAME):
        check()
