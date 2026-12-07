"""Exact report-time and optional player-count checks on one original matchup."""

from __future__ import annotations

import re
from decimal import Decimal, localcontext


def read_request(text: str, out: dict) -> dict | None:
    from nbatools.commands._latest_original_both import _read_scalar_request
    from nbatools.commands._parse_helpers import extract_stat_predicate_spans
    from nbatools.commands.natural_query import _YES_NO_STATS

    bounds = extract_stat_predicate_spans(
        text, exact_stat=_YES_NO_STATS, preserve_numeric_text=True
    )
    if len(bounds) not in (1, 2) or len({b["stat"] for b in bounds}) != len(bounds):
        return None
    minutes = [b for b in bounds if b["stat"] == "minutes"]
    if len(minutes) != 1 or not re.fullmatch(r"play(?:ed|s)?", minutes[0].get("verb") or ""):
        return None
    if any(
        b["stat"] not in _YES_NO_STATS or re.search(r"%|\bpercent\b", b["text"]) for b in bounds
    ):
        return None
    if len(bounds) == 2:
        # A range's inner AND is already inside its bound span. The one
        # remaining connector must join the same actor's two predicates.
        if not re.fullmatch(r"\s*,?\s+and\s+", text[bounds[0]["end"] : bounds[1]["start"]]):
            return None
        count = next(b for b in bounds if b["stat"] != "minutes")
        if (count.get("verb") or "").startswith("play"):
            return None
    # Reuse the scalar full identity/scope reader after removing only the
    # two complete governed predicates and their validated connector.
    remaining = re.sub(
        r"\s+", " ", text[: bounds[0]["start"]] + "play" + text[bounds[-1]["end"] :]
    ).strip()
    request = _read_scalar_request(remaining, out)
    if not request or not request["team"] or not request["opponent"]:
        return None
    return {
        **request,
        "checks": [
            {
                k: bound[k]
                for k in ("stat", "min_value", "max_value", "min_inclusive", "max_inclusive")
            }
            for bound in sorted(bounds, key=lambda b: b["stat"] != "minutes")
        ],
    }


def check_description(check: dict) -> str:
    parts = []
    for edge, inclusive, symbol in (
        ("min_value", "min_inclusive", ">"),
        ("max_value", "max_inclusive", "<"),
    ):
        if check.get(edge) is not None:
            sign = symbol + ("=" if check[inclusive] else "")
            value = Decimal(str(check[edge]))
            number = int(value) if value == value.to_integral_value() else check[edge]
            parts.append(f"{sign} {number}")
    unit = "minutes" if check["stat"] == "minutes" else check["stat"].upper()
    return " and ".join(parts) + " " + unit


def passes(seconds: int, check: dict) -> bool:
    value = Decimal(seconds)
    low, high = check.get("min_value"), check.get("max_value")

    def cutoff(bound):
        number = Decimal(str(bound))
        if check["stat"] != "minutes":
            return number
        # Multiplication must not round a long original decimal literal back
        # across the exact report-second boundary under Decimal's default28.
        with localcontext() as context:
            context.prec = max(context.prec, len(number.as_tuple().digits) + 2)
            return number * 60

    if low is not None:
        bound = cutoff(low)
        if value < bound or (value == bound and not check["min_inclusive"]):
            return False
    if high is not None:
        bound = cutoff(high)
        if value > bound or (value == bound and not check["max_inclusive"]):
            return False
    return True


def answer_phrase(
    row,
    player: str,
    check: dict,
    seconds: int | None,
    *,
    count_check: dict | None = None,
    count: int | None = None,
    rounded: tuple[float, bool] | None = None,
) -> str:
    import pandas as pd

    if rounded is not None:
        truth = rounded[1]
        fact = f"played {rounded[0]:g} minutes (box score, to the minute)"
    else:
        truth = seconds is not None and passes(seconds, check)
        fact = "did not play" if seconds is None else f"played {seconds // 60}:{seconds % 60:02d}"
    if count_check is not None:
        truth = truth and count is not None and passes(count, count_check)
    if count_check and (seconds is not None or rounded is not None):
        fact += f" with {count} {count_check['stat'].upper()}"
    day = str(pd.Timestamp(row.game_date).date())
    return (
        f"{'Yes' if truth else 'No'}: {player} {fact} in the {row.team_name}' latest original "
        f"game against the {row.opponent_team_name} ({day}); the check was played "
        f"{check_description(check)}"
        + (f" and {check_description(count_check)}" if count_check else "")
        + "."
    )


def box_line(
    row, player: str, seasons: list[str], season_type: str, stat: str | None
) -> tuple[float, int | None, int]:
    """His box-score minutes (rounded to the minute in the data), optionally
    one count, and his player id, from the selected game's box score."""
    import math

    import pandas as pd

    from nbatools.commands import _box_score_participation as box
    from nbatools.commands.data_utils import load_player_games_for_seasons

    teams = {int(row.team_id), int(row.opponent_team_id)}
    player_id = box.player_id_for(
        player, box._identity_rows(seasons, season_type), seasons, season_type, teams
    )
    frame = load_player_games_for_seasons(seasons, season_type)
    mine = frame.loc[
        pd.to_numeric(frame.player_id, errors="coerce").eq(player_id)
        & pd.to_numeric(frame.game_id, errors="coerce").eq(int(row.game_id))
        & pd.to_numeric(frame.team_id, errors="coerce").isin(teams)
    ]
    if len(mine) != 1:
        raise ValueError(f"No single box-score line for {player} in that game")
    line = mine.iloc[0]
    minutes = pd.to_numeric(line.get("minutes"), errors="coerce")
    if pd.isna(minutes) or not math.isfinite(float(minutes)) or float(minutes) < 0:
        raise ValueError(f"No playing time for {player} in that game's box score")
    count = None
    if stat:
        value = pd.to_numeric(line.get(stat), errors="coerce")
        if pd.isna(value) or float(value) < 0 or not float(value).is_integer():
            raise ValueError(f"No {stat.upper()} for {player} in that game's box score")
        count = int(value)
    return float(minutes), count, player_id


def decide_rounded(minutes: float, check: dict) -> bool | None:
    """Whether a minutes bound holds for every true time a box-score value can
    stand for, or fails for every one; None when the rounding could go either
    way. A stored minute m covers [m - 0.5, m + 1) minutes (rounded or cut off);
    a stored 0 for a player who played can't be bounded below, so it decides nothing."""
    if minutes <= 0:
        return None
    low_t, high_t = Decimal(str(minutes)) - Decimal("0.5"), Decimal(str(minutes)) + 1
    low, high = check.get("min_value"), check.get("max_value")
    all_pass, all_fail = True, False
    if low is not None:
        bound = Decimal(str(low))
        if not (low_t > bound or (low_t == bound and check["min_inclusive"])):
            all_pass = False
        if high_t <= bound:
            all_fail = True
    if high is not None:
        bound = Decimal(str(high))
        if not high_t <= bound:
            all_pass = False
        if low_t > bound or (low_t == bound and not check["max_inclusive"]):
            all_fail = True
    if all_fail:
        return False
    return True if all_pass else None
