"""Run composable examples against either local generation in docs/data.md."""

import json

from nbatools.engine import Last, Outcome, PlayerGameRequest, Threshold, execute
from nbatools.engine.page import resolved_request
from nbatools.engine.summary import SHOTS, unit


def examples():
    """Change inputs only. The printed requests can go directly to structured-query."""
    luka, maxey, jokic = 1629029, 1630178, 203999
    win = Outcome(wl="W")
    assists = Threshold(stat="ast", min_value=5)
    base = dict(
        season="2025-26",
        season_type="Regular Season",
        metric="pts",
        calculation="average",
    )
    wins = dict(steps=(win, assists), minimum=10)
    board = wins | dict(rank="desc", limit=1)
    scoring = Threshold(stat="pts", min_value=30)
    last = Last(last=10)
    history = dict(season="2023-24", player_ids=[jokic], calculation="total")
    lakers = dict(subject="team", team_ids=[1610612747], calculation="record")
    scorers = [dict(player_id=pid, conditions=[scoring]) for pid in (2544, luka)]
    either = dict(
        op="or",
        conditions=[
            dict(stat="pts", min_value=37, strict_min=True),
            dict(stat="ast", min_value=10, strict_min=True),
        ],
    )
    performances = dict(season="2022-23", calculation="count", group_by="all")
    for inputs in [
        board,
        wins | dict(player_ids=[luka], calculation="games", limit=2),
        wins | dict(player_ids=[luka], calculation="count"),
        wins | dict(player_ids=[luka]),
        wins | dict(player_ids=[luka, maxey]),
        wins | dict(player_ids=[luka], group_by="player_venue"),
        wins | dict(player_ids=[luka], metric="fg_pct", calculation="rate"),
        board | dict(steps=(win, Threshold(stat="ast", min_value=6))),
        board | dict(steps=(win, Threshold(stat="ast", min_value=5, max_value=5))),
        board | dict(metric="ast"),
        board | dict(metric="reb", steps=(Outcome(wl="L"), assists), minimum=15),
        history | dict(steps=(last, scoring)),
        history | dict(steps=(scoring, last)),
        performances | dict(steps=[either, dict(owner="team", stat="pts", min_value=125)]),
        performances
        | dict(steps=[either, dict(owner="opponent", stat="pts", max_value=110, strict_max=True)]),
        lakers | dict(steps=scorers),
        lakers | dict(split_by_player=1628467),
        dict(
            subject="team",
            group_by="all",
            calculation="record",
            steps=[
                dict(
                    player_id=1642844,
                    conditions=[dict(field="role", value="bench"), dict(stat="pts", min_value=14)],
                )
            ],
        ),
        dict(
            season="2012-13",
            subject="team",
            team_ids=[1610612748],
            steps=[win],
            sequence="longest",
            calculation="count",
        ),
        dict(
            season="1996-97",
            season_type="Playoffs",
            subject="team",
            team_ids=[1610612741],
            calculation="record",
            group_by=["team", "round"],
        ),
    ]:
        yield PlayerGameRequest(**(base | inputs))


def main():
    for request in examples():
        result = execute(request)
        print(json.dumps(resolved_request(request), ensure_ascii=False))
        print(
            result.generation,
            result.cutoff,
            "complete" if result.complete else "partial",
            f"matched={result.matched.performances}",
            f"qualified={result.qualified.performances}",
            f"groups={result.group_count}",
        )
        for note in result.notes:
            print(" ", note)
        for row in result.rows:
            sample = row.sample
            value = row.value
            if request.calculation == "record":
                value = f"{sample.wins}–{sample.losses}"
            elif request.calculation == "games":
                value = [game.game_id for game in row.value]
            elif request.metric in SHOTS and value is not None:
                value = f"{100 * value:.2f}%"
            figures = [f"team games={sample.team_games}", f"games={sample.games}"]
            if request.subject == "player":
                figures.insert(0, f"players={sample.players}")
            if sample.total is not None and request.calculation == "average":
                figures.append(f"{request.metric}={sample.total}")
            if sample.denominator:
                figures.append(f"basis={sample.numerator}/{sample.denominator}")
            print(" ", row.label, value, unit(request), " · ".join(figures))


if __name__ == "__main__":
    main()
