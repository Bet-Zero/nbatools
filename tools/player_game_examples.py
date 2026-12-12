"""Run structured player-game examples against the local restore in docs/data.md."""

from nbatools.engine import Last, Outcome, PlayerGameRequest, Threshold, execute


def main():
    luka, maxey, jokic = 1629029, 1630178, 203999
    win = Outcome(wl="W")
    assists = Threshold(stat="ast", min_value=5)
    base = dict(
        season="2025-26",
        season_type="Regular Season",
        steps=(win, assists),
        metric="pts",
        calculation="average",
        minimum=10,
    )
    board = dict(rank="desc", limit=1)
    scoring = Threshold(stat="pts", min_value=30)
    last = Last(last=10)
    history = dict(season="2023-24", player_ids=[jokic], calculation="total", minimum=1)

    for inputs in [
        board,
        dict(player_ids=[luka], calculation="games", limit=2),
        dict(player_ids=[luka], calculation="count"),
        dict(player_ids=[luka]),
        dict(player_ids=[luka, maxey]),
        dict(player_ids=[luka], group_by="player_venue"),
        board | dict(steps=(win, Threshold(stat="ast", min_value=6))),
        board | dict(metric="ast"),
        board | dict(metric="reb", steps=(Outcome(wl="L"), assists), minimum=15),
        history | dict(steps=(last, scoring)),
        history | dict(steps=(scoring, last)),
    ]:
        request = PlayerGameRequest(**(base | inputs))
        result = execute(request)
        print(request.model_dump_json(exclude_none=True))
        print(result.generation, result.cutoff, result.matched, result.qualified)
        for row in result.rows:
            print(row.rank, row.player_name, row.venue, row.sample, row.value)


if __name__ == "__main__":
    main()
