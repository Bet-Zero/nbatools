"""Verified game and series context built before selecting a playoff sample."""

import pandas as pd

from nbatools.statistics.playoffs import (
    ROUND_CODES,
    _series_order_codes,
    series_state,
)


def postseason_context(teams: pd.DataFrame) -> pd.DataFrame:
    games = teams[~teams.game_id.str.startswith("005")].copy()
    state = series_state(games)
    state["game_id"] = state["_game_key"].str.zfill(10)
    games = games.merge(state, on=["game_id", "team_id"], validate="one_to_one")
    if not games["_round_code"].eq(_series_order_codes(games)).all():
        raise ValueError("Playoff rounds disagree with the full series order")
    games["round"] = games["_round_code"].map(ROUND_CODES)
    games["series_game"] = games["_series_game_number"]
    games["series"] = (
        games.season
        + " · "
        + games["round"]
        + " · "
        + games.team_abbr
        + " vs "
        + games.opponent_team_abbr
    )
    wins, losses, need = (
        games["_series_wins_before"],
        games["_series_losses_before"],
        games.series_wins_needed,
    )
    if (wins.ge(need) | losses.ge(need)).any():
        raise ValueError("Playoff game follows a completed series")
    games["elimination"] = losses.eq(need - 1)
    games["closeout"] = wins.eq(need - 1)
    games["deciding"] = games.elimination & games.closeout
    games["clincher"] = games.closeout & games.wl.eq("W")
    series = games.groupby(["season", "team_id", "opponent_team_id"])
    games["series_won"] = series.clincher.transform("any")
    games["series_lost"] = (
        (games.elimination & games.wl.eq("L"))
        .groupby([games.season, games.team_id, games.opponent_team_id])
        .transform("any")
    )
    games["comeback"] = games.series_won & losses.gt(wins).groupby(
        [games.season, games.team_id, games.opponent_team_id]
    ).transform("any")
    for col in ["elimination", "closeout", "deciding", "comeback", "clincher"]:
        games[col] = games[col].map({True: "yes", False: "no"})
    return games[
        [
            "game_id",
            "team_id",
            "round",
            "series",
            "series_game",
            "elimination",
            "closeout",
            "deciding",
            "comeback",
            "clincher",
            "series_won",
            "series_lost",
        ]
    ]
