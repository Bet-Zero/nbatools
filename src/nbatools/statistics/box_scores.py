"""Per-game calculations on individual player box scores."""

import pandas as pd


def game_score(frame: pd.DataFrame) -> pd.Series:
    """Hollinger Game Score. A missing component leaves the score unknown."""
    # Box counts are integers. Keep exact tenths until the final division.
    weights = {
        "pts": 10,
        "fgm": 4,
        "fga": -7,
        "fta": -4,
        "ftm": 4,
        "oreb": 7,
        "dreb": 3,
        "stl": 10,
        "ast": 7,
        "blk": 7,
        "pf": -4,
        "tov": -10,
    }
    values = frame.reindex(columns=list(weights)).apply(pd.to_numeric, errors="coerce")
    return values.mul(pd.Series(weights)).sum(axis=1, min_count=len(weights)) / 10


def double_digit_event(frame: pd.DataFrame, event: str) -> pd.Series:
    """Mark double- and triple-doubles, leaving inconclusive rows unknown."""
    minimum = {"double_double": 2, "triple_double": 3}[event]
    stats = frame.reindex(columns=["pts", "reb", "ast", "stl", "blk"])
    values = stats.apply(pd.to_numeric, errors="coerce")
    known = values.ge(10).sum(axis=1)
    possible = known + values.isna().sum(axis=1)
    qualifies = known.ge(minimum).astype("boolean")
    return qualifies.mask(~qualifies & possible.ge(minimum))
