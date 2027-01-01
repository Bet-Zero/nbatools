"""Team-side studies. Establish reciprocal finals before selecting an orientation."""

from collections import Counter
from dataclasses import dataclass, field, replace

import pandas as pd

from nbatools.data.clubs import single_club
from nbatools.data.player_games import CoverageGap
from nbatools.engine.models import Battle, MissingGroup, PlayerGameResult, PlayerRow
from nbatools.engine.summary import games, sample
from nbatools.engine.team_ranks import ranked_group
from nbatools.notes import Note


@dataclass(frozen=True)
class PairedResult(PlayerGameResult):
    matchup: dict = field(default_factory=dict)


def pair(rows):
    if rows.duplicated(["game_id", "team_id"]).any() or rows.groupby("game_id").size().gt(2).any():
        raise CoverageGap("Cannot identify exactly two sides per final.")
    keys = ["game_id", "team_id", "opponent_team_id"]
    other = rows.rename(columns={"team_id": "opponent_team_id", "opponent_team_id": "team_id"})
    paired = rows.merge(other, on=keys, how="left", suffixes=("", "_other"), validate="one_to_one")
    verified = (
        paired.game_date.eq(paired.game_date_other)
        & paired.team_id.ne(paired.opponent_team_id)
        & (
            (paired.wl.eq("W") & paired.wl_other.eq("L"))
            | (paired.wl.eq("L") & paired.wl_other.eq("W"))
        )
    )
    bad = paired[~verified]
    return paired[verified & ~paired.game_id.isin(bad.game_id)].copy(), bad


def orient(paired, definition):
    """Select each game's side once. All secondary tests use that same sign."""
    m = definition
    diffs = {}
    for k in dict.fromkeys([m.stat, m.lose, m.also_more, m.band]):
        if not k:
            continue
        if k not in paired:
            raise CoverageGap(f"No paired {k} credits in this competition.")
        diffs[k] = paired[k] - paired[k + "_other"]
        paired["diff_" + k] = diffs[k]
    diff = diffs[m.stat] * (1 if m.direction == "more" else -1)
    tied = paired.loc[diff.eq(0), "game_id"].unique()
    unknown = diff.isna()
    eligible = diff.eq(m.margin) if m.exact_margin else diff.ge(m.margin)
    if m.denominator == "all":
        # The winner is fixed by the final. A secondary credit cannot change
        # a known miss on the primary condition.
        eligible &= paired.wl.eq("W")
    if extra := m.lose or m.also_more:
        same_side = diffs[extra] * (-1 if m.lose else 1)
        unknown |= eligible & same_side.isna()
        eligible &= (
            same_side.eq(m.secondary_margin)
            if m.exact_secondary
            else same_side.ge(m.secondary_margin)
        )
    if m.band:
        unknown |= eligible & diffs[m.band].isna()
    unresolved = paired.loc[unknown, "game_id"].unique()
    paired = paired[~paired.game_id.isin(unresolved)].copy()
    hits = paired[eligible.loc[paired.index]].copy()
    if m.denominator == "all":
        # For nonqualifiers retain the winning side as evidence. The
        # predicate hit, not this display side's result, supplies the rate.
        hits = paired[paired.wl.eq("W")].copy()
        hits["matched_test"] = eligible.loc[hits.index].astype(int)
    else:
        hits["matched_test"] = hits.wl.eq("W").astype(int)
    groups = [("All finals" if m.denominator == "all" else "Qualifying games", hits)]
    if m.band:
        groups = []
        for lower, upper in zip([None, *m.cuts], [*m.cuts, None]):
            edge = hits["diff_" + m.band]
            keep = edge.notna()
            if lower is not None:
                keep &= edge.ge(lower)
            if upper is not None:
                keep &= edge.lt(upper)
            groups.append(
                (
                    f"{lower:g} ≤ Δ < {upper:g}"
                    if lower is not None and upper is not None
                    else f"Δ < {upper:g}"
                    if lower is None
                    else f"Δ ≥ {lower:g}",
                    hits[keep],
                )
            )
    return (
        groups,
        hits,
        dict(
            ties=len(tied),
            unresolved=len(unresolved),
            eligible=len(hits),
            successes=int(hits.matched_test.sum()),
            excluded=paired.game_id.nunique() - len(hits),
        ),
    )


def matrix(paired, bad, ids):
    groups, cells = [], []
    wins = Counter(
        paired.loc[paired.wl.eq("W"), ["team_id", "opponent_team_id"]].itertuples(
            index=False, name=None
        )
    )
    missing = Counter(
        frozenset((r.team_id, r.opponent_team_id))
        for r in bad.drop_duplicates("game_id").itertuples()
    )
    for team in ids:
        groups.append((str(team), paired[paired.team_id.eq(team)]))
        for opponent in ids:
            if opponent != team:
                cells.append(
                    dict(
                        team=team,
                        opponent=opponent,
                        wins=wins[team, opponent],
                        losses=wins[opponent, team],
                        unknown=missing[frozenset((team, opponent))],
                    )
                )
    return groups, paired, dict(cells=cells, eligible=paired.game_id.nunique(), unresolved=0)


def paired_result(request, season, drill=None, game_slice=None, group_slice=None):
    rows = season.rows
    if season.ongoing and request.start_date and request.start_date > season.cutoff:
        raise CoverageGap(
            f"The latest verified final is {season.cutoff}. Later games have no coverage yet."
        )
    partial = bool(season.ongoing and request.end_date and request.end_date > season.cutoff)
    if request.game_ids:
        rows = rows[rows.game_id.isin(request.game_ids)]
    if request.start_date:
        rows = rows[rows.game_date.ge(pd.Timestamp(request.start_date))]
    if request.end_date:
        rows = rows[rows.game_date.le(pd.Timestamp(request.end_date))]
    battle = isinstance(request.matchup, Battle)
    if request.team_ids:
        own = rows.team_id.isin(request.team_ids)
        other = rows.opponent_team_id.isin(request.team_ids)
        # Retain both sides until their reciprocal final has been verified.
        rows = rows[own | other if battle else own & other]
    membership = {}
    ids = request.team_ids
    if not battle and request.matchup.ranking:
        verified, bad = pair(season.rows)
        paired, membership = ranked_group(request, season, verified, bad, set(rows.game_id))
        ids = [team["id"] for team in membership["members"]]
        bad = bad[bad.game_id.isin(rows.game_id)]
    else:
        paired, bad = pair(rows)
    if battle and ids:
        paired = paired[paired.team_id.isin(ids)]
    paired = paired.sort_values(["game_date", "game_id"], ascending=False)
    groups, selected, info = orient(paired, request.matchup) if battle else matrix(paired, bad, ids)
    by_team = battle and request.group_by == "team"
    if by_team:
        # Qualify reciprocal sides once, then partition the eligible sides.
        # The overall sample still reports the pooled denominator.
        groups = [(str(team), group) for team, group in selected.groupby("team_id", observed=True)]
    info.update(membership)
    info["unresolved"] += bad.game_id.nunique()
    info["finals"] = rows.game_id.nunique()
    missing = info["unresolved"]
    if drill is not None and not 0 <= drill < len(groups):
        raise MissingGroup
    output = []
    visible = groups[group_slice or slice(None)] if drill is None else [groups[drill]]
    for label, group in visible:
        sample_row = sample(group, "win_pct")
        count = len(group)
        wins = int(group.matched_test.sum()) if battle else sample_row.wins
        value = wins / count if count else None
        if battle:
            sample_row = replace(sample_row, numerator=wins, denominator=count, average=value)
            if request.matchup.denominator == "all":
                sample_row = replace(sample_row, wins=None, losses=None)
        if drill is not None:
            part = group.iloc[game_slice or slice(None)]
            columns = [
                k
                for k in part
                if k.startswith(("diff_", "prior_", "opp_prior_")) or k == "matched_test"
            ]
            value = tuple(
                replace(g, stats=g.stats | extra)
                for g, extra in zip(
                    games(part),
                    part[columns].to_dict("records") if columns else [{}] * len(part),
                    strict=True,
                )
            )
        output.append(
            PlayerRow(
                None,
                None,
                None,
                sample_row,
                tuple(group.game_id),
                value,
                label=group.team_abbr.iloc[0] if by_team else label,
                team_id=None if battle and not by_team else int(label),
                club=None if battle and not by_team else single_club(group),
                group={"band": label} if battle and not by_team else {"team": int(label)},
            )
        )
    aggregate = sample(selected, "win_pct")
    if battle:
        n = info["eligible"]
        aggregate = replace(
            aggregate,
            numerator=info["successes"],
            denominator=n,
            average=info["successes"] / n if n else None,
        )
        if request.matchup.denominator == "all":
            aggregate = replace(aggregate, wins=None, losses=None)
    notes = []
    if missing:
        notes.append(
            Note(
                "unresolved_finals",
                f"{missing} unresolved finals. Counts cover verified games only.",
                count=missing,
            )
        )
    if partial:
        notes.append(
            Note(
                "only_finals",
                f"Only finals through {season.cutoff} are included.",
                key=season.cutoff,
            )
        )
    if membership:
        notes.append(
            Note(
                "standings_ties",
                "Win percentage includes cutoff ties. Teams without a prior result have no rank.",
            )
        )
        if request.matchup.ranking.clock == "entering":
            notes.append(
                Note(
                    "missing_prior",
                    f"Both teams must qualify before the game date. "
                    f"{info['missing_prior']} games lacked a prior record for at least one side.",
                )
            )
        else:
            date = season.cutoff if request.matchup.ranking.clock == "final" else request.end_date
            notes.append(
                Note(
                    "standings_basis",
                    f"Membership is fixed using league results through {date}, "
                    "including games outside the group.",
                    key=date,
                )
            )
    return PairedResult(
        request,
        season.generation,
        season.cutoff,
        aggregate,
        aggregate,
        len(groups),
        tuple(output),
        notes=tuple(notes),
        complete=not missing and not partial,
        excluded=missing,
        matchup=info,
    )
