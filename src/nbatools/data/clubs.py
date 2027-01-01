"""Club evidence from selected appearances, independent of displayed or drilled pages."""

from collections.abc import Iterable
from typing import TypedDict

import numpy as np
import pandas as pd


class Club(TypedDict):
    team_id: int
    team_abbr: str
    first_season: str
    last_season: str


class GroupClub(Club):
    subject: str
    id: int


def sample_clubs(request, rows) -> list[Club] | None:
    """Captions for named franchise filters, never membership or uniform proof.

    The directory describes a lookup, not which seasons survived selection.
    Keep the actual, chronological codes on both sides before any paging.
    """
    if not request.end_season or request.end_season == request.season or rows.empty:
        return None
    home, opponents = set(request.team_ids or ()), set(request.opponent_ids or ())
    if not (home or opponents) or home & opponents or "season" not in rows:
        return None
    if "side_disputed" in rows and rows.side_disputed.fillna(False).any():
        return None
    labels = []
    for prefix, ids in (("", home), ("opponent_", opponents)):
        key, code = prefix + "team_id", prefix + "team_abbr"
        if not ids or key not in rows or code not in rows:
            continue
        selected = rows.loc[rows[key].isin(ids), [key, code, "season"]]
        if selected.isna().any().any():
            return None
        for (team, abbr), group in selected.drop_duplicates().groupby([key, code], observed=True):
            seasons = group.season.to_list()
            entry = club(team, abbr, min(seasons), max(seasons))
            if not entry:
                return None
            labels.append(entry)
    return sorted(labels, key=lambda x: (x["team_id"], x["first_season"], x["team_abbr"])) or None


def named_club(request, rows, groups: int) -> GroupClub | None:
    """Only a single requested subject may inherit a common club across pages."""
    subject = request.subject
    ids = request.player_ids if subject == "player" else request.team_ids
    key = subject + "_id"
    if (
        groups <= 1
        or request.rank
        or not ids
        or len(ids) != 1
        or key not in rows
        or not rows[key].eq(ids[0]).fillna(False).all()
    ):
        return None
    proof = single_club(rows)
    if proof:
        return GroupClub(**proof, subject=subject, id=int(ids[0]))
    return None


def club(team, code, first, last) -> Club | None:
    if not isinstance(code, str) or not code.isascii() or not code.isalpha():
        return None
    if not isinstance(team, (int, np.integer, float)) or not np.isfinite(team):
        return None
    if int(team) != team or team <= 0:
        return None
    if not all(isinstance(s, str) and len(s) == 7 and s[4] == "-" for s in (first, last)):
        return None
    return Club(team_id=int(team), team_abbr=code, first_season=first, last_season=last)


def single_club(rows) -> Club | None:
    """A team filter, roster, or the first and last teams alone cannot prove this."""
    if rows.empty or not {"team_id", "team_abbr", "season"} <= set(rows):
        return None
    if "side_disputed" in rows and rows.side_disputed.fillna(False).any():
        return None
    teams = rows.team_id.unique()
    codes = rows.team_abbr.unique()
    seasons = rows.season.unique()
    if len(teams) != 1 or len(codes) != 1 or pd.isna(seasons).any():
        return None
    return club(teams[0], codes[0], min(seasons), max(seasons))


def common_club(items: Iterable[Club | None]) -> Club | None:
    """A parent inherits only evidence shared by all contributing children."""
    result = None
    for child in items:
        if child is None:
            return None
        if result is None:
            result = child.copy()
        elif child["team_id"] != result["team_id"] or child["team_abbr"] != result["team_abbr"]:
            return None
        else:
            result["first_season"] = min(result["first_season"], child["first_season"])
            result["last_season"] = max(result["last_season"], child["last_season"])
    return result


def batch_clubs(rows, batch, samples, observed: int) -> tuple[Club | None, ...]:
    """Linear even for overlapping windows. Exclude alternate selections
    (including same-size replacements) and any changes inside a window.
    """
    if not observed or not {"team_id", "team_abbr", "season"} <= set(rows):
        return ()
    ids, codes = rows.team_id.to_numpy(), rows.team_abbr.to_numpy()
    start = batch.starts[:observed]
    end = start + batch.lengths[:observed] - 1
    first = batch.index[start]
    ok = np.bincount(samples.group, minlength=observed)[:observed] == 1
    for field in (ids, codes):
        values = pd.factorize(field)[0][batch.index]
        changes = np.r_[0, np.cumsum(values[1:] != values[:-1])]
        ok &= (values[start] >= 0) & (changes[start] == changes[end])
    if "side_disputed" in rows:
        ok &= batch.reduce(rows.side_disputed.fillna(False).to_numpy(dtype=int))[:observed] == 0
    years, seasons = pd.factorize(rows.season, sort=True)
    # For overlapping spans the shared clock orders seasons by date.
    low = batch.reduce(years, np.minimum)[:observed]
    high = batch.reduce(years, np.maximum)[:observed]
    ok &= low >= 0
    if (years < 0).any():
        ok &= batch.reduce((years < 0).astype(int))[:observed] == 0
    return tuple(
        club(ids[j], codes[j], seasons[low[i]], seasons[high[i]]) if ok[i] else None
        for i, j in enumerate(first)
    )
