"""Evaluate independent floors against the same complete, selected sample."""

from collections import defaultdict

import pandas as pd

from nbatools.data.period_samples import credit_limits
from nbatools.data.player_games import CoverageGap
from nbatools.deadlines import remaining_query_work
from nbatools.engine.analysis import AnalysisRequest
from nbatools.engine.summary import ATTEMPTS
from nbatools.notes import Note

GROUP_FIELDS = {
    "player": "player_id",
    "passer": "passer_id",
    "team": "team_id",
    "opponent": "opponent_team_id",
    "outcome": "wl",
    "game": "game_id",
}


def floors(request):
    if isinstance(request, AnalysisRequest):
        for rule in request.analysis.minimums:
            yield tuple(sorted(GROUP_FIELDS.get(k, k) for k in rule.by)), rule.stat, rule.minimum
        return
    # Original requests always qualify before ordinary splits.
    by = [request.subject + "_id"]
    if "season" in request.groups:
        by.append("season")
    if request.basis == "on_off":
        by.append("presence_state")
    yield tuple(by), "games", request.minimum
    if request.min_attempts:
        yield tuple(by), ATTEMPTS[request.metric], request.min_attempts


def eligible_rows(request, matched, selection, *, partitions=()):
    by_key = defaultdict(list)
    for keys, stat, minimum in floors(request):
        by_key[keys].append((stat, minimum))
    eligible = pd.Series(True, index=matched.index)
    for keys, tests in by_key.items():
        remaining_query_work()
        grouped = matched.groupby([*keys, *partitions], observed=True)
        for stat, minimum in tests:
            if stat == "games":
                eligible &= grouped.game_id.transform("size").ge(minimum)
            else:
                if stat not in matched or (not request.named_sample and matched[stat].isna().any()):
                    raise CoverageGap(
                        "Missing shot attempts prevent testing the requested minimum."
                    )
                low, high = credit_limits(stat)
                lower = grouped[low if low in matched else stat].transform("sum")
                if matched[stat].isna().any():
                    missing = grouped[stat].transform("count").lt(grouped.game_id.transform("size"))
                    if high in matched:
                        unknown = (
                            grouped[high].transform("count").lt(grouped.game_id.transform("size"))
                        )
                        missing &= unknown | grouped[high].transform("sum").ge(minimum)
                    if (missing & lower.lt(minimum)).any():
                        if partitions:
                            raise CoverageGap(
                                "Missing attempts leave a minimum undecided. Narrow the sample "
                                "or remove the attempt minimum to inspect the records."
                            )
                        # An unknown attempt count may release the entire floor group.
                        # Use the same joint resolver as for a disputed appearance.
                        if selection.unresolved is None:
                            selection.unresolved = matched.iloc[:0].copy()
                        selection.note(
                            Note(
                                "missing_attempts",
                                "Missing attempts can affect qualification for a minimum.",
                            )
                        )
                eligible &= lower.ge(minimum)
    needed = request.sample_keys if isinstance(request, AnalysisRequest) else set(request.groups)
    attributes = sorted(needed & {"role", "position", "division", "conference", "round", "series"})
    if attributes:
        unknown = matched[attributes].isna().any(axis=1) & eligible
        # An unknown floor key can change the counts in an otherwise
        # known group. It must not disappear in groupby(dropna=True).
        for keys in by_key:
            for key in set(keys).intersection(attributes):
                unknown |= matched[key].isna()
        if unknown.any():
            missing = int(unknown.sum())
            selection.uncertain = True
            selection.exclude(
                missing,
                f"with unknown {', '.join(attributes)} from groups.",
                code="excluded_group",
                key=",".join(attributes),
            )
            eligible &= ~unknown
    return matched if eligible.all() else matched[eligible].copy(deep=False)
