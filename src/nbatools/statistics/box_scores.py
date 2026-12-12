"""Per-game calculations on individual player box scores."""

import pandas as pd


def game_score(frame: pd.DataFrame) -> pd.Series:
    """Hollinger Game Score. A missing component leaves the score unknown."""
    weights = {
        "pts": 1.0,
        "fgm": 0.4,
        "fga": -0.7,
        "fta": -0.4,
        "ftm": 0.4,
        "oreb": 0.7,
        "dreb": 0.3,
        "stl": 1.0,
        "ast": 0.7,
        "blk": 0.7,
        "pf": -0.4,
        "tov": -1.0,
    }
    values = frame.reindex(columns=list(weights)).apply(pd.to_numeric, errors="coerce")
    return values.mul(pd.Series(weights)).sum(axis=1, min_count=len(weights))


def double_digit_event(frame: pd.DataFrame, event: str) -> pd.Series:
    """Mark double- and triple-doubles, leaving inconclusive rows unknown."""
    minimum = {"double_double": 2, "triple_double": 3}[event]
    stats = frame.reindex(columns=["pts", "reb", "ast", "stl", "blk"])
    values = stats.apply(pd.to_numeric, errors="coerce")
    known = values.ge(10).sum(axis=1)
    possible = known + values.isna().sum(axis=1)
    qualifies = known.ge(minimum).astype("boolean")
    return qualifies.mask(~qualifies & possible.ge(minimum))
