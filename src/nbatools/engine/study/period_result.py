"""Present the shared period calculation through the single-statistic contract."""

from dataclasses import dataclass, replace

import numpy as np
from pydantic import ValidationError

from nbatools.deadlines import remaining_query_work
from nbatools.engine.models import MissingGroup
from nbatools.engine.player_games import _row as legacy_row
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.stat_lines import (
    RankedResult,
    RankedRow,
    RowEvidence,
    legacy_columns,
    possible_additions,
)
from nbatools.engine.study.execution import Study
from nbatools.engine.study.games import summarize_games
from nbatools.engine.study.models import Games, StudyRequest
from nbatools.engine.study.result import group_club, identity, render_row
from nbatools.engine.study.schema import compile_stages
from nbatools.engine.study.table import finish, guard
from nbatools.engine.summary import ATTEMPTS, games, sample
from nbatools.engine.support import explain
from nbatools.statistics.studies import GAME_MEASURES, STUDY_VERSION


@dataclass(frozen=True)
class PeriodEvidence(RowEvidence):
    outcomes: tuple = ()
    missing: tuple = ()


@dataclass(frozen=True)
class PeriodResult(RankedResult):
    definition_version: str = STUDY_VERSION
    period_measure: str = ""


def _stage(request, columns, groups):
    # The original floors qualify a subject before ordinary splits.
    keys = [request.subject]
    if "season" in request.groups:
        keys.append("season")
    floors = []
    if request.minimum > 1:
        floors.append(dict(by=keys, stat="games", minimum=request.minimum))
    if request.min_attempts:
        if request.metric not in ATTEMPTS:
            raise UnsupportedOperation("Select a shooting rate with an attempt basis.")
        if request.min_attempts > 100_000:
            raise UnsupportedOperation("Choose an attempt minimum up to 100,000.")
        floors.append(dict(by=keys, stat=ATTEMPTS[request.metric], minimum=request.min_attempts))
    scope = request.model_dump(include=set(Games.model_fields) - {"rank"})
    return Games(
        **scope,
        name="period_box",
        kind="games",
        by=groups,
        measures=columns,
        minimums=floors,
        rank=dict(
            column=columns[0],
            order=request.rank,
            top=request.limit if request.include_ties else None,
        )
        if request.rank
        else None,
    )


def period_result(request, season, selection, drill, game_slice, group_slice):
    """Use the study proof once, retaining the original log, labels and display cap."""
    columns = legacy_columns(request, GAME_MEASURES)
    groups = request.groups
    ids = request.player_ids if request.subject == "player" else request.team_ids
    if request.subject not in groups and ids and len(ids) == 1 and len(groups) < 4:
        # A constant key cannot split this sample. Keep it for the proof
        # and its qualification partitions, then restore the requested keys.
        groups = (request.subject, *groups)
    if not columns or request.subject not in groups:
        # Some legacy operations (e.g. game highs or a pooled log) have
        # no study equivalent. They still read the same reconciled inputs.
        return None
    # A per-period answer also displays its total. Prove that column
    # directly, since a variable count and an average can move together.
    total = f"total_{request.metric}"
    if request.calculation == "average" and total in GAME_MEASURES:
        columns.append(total)
    try:
        stage = _stage(request, columns, groups)
        query = StudyRequest(version="2", stages=[stage])
    except ValidationError as exc:
        raise UnsupportedOperation(
            "This grouping or measure cannot be established from period records."
        ) from exc
    shape = compile_stages(query)[stage.name]
    plan = stage.selection()
    matched = selection.select(plan, season.rows, track_windows=True)
    table = summarize_games(stage, shape, plan, selection, matched, inspect=True)
    finish(stage, table)
    study = Study(query, {stage.name: table}, {stage.name: season.cutoff})
    qualified, batch = table.records
    order = table.order
    if not stage.rank and ids:
        position = {key: i for i, key in enumerate(ids)}
        order = order[table.keys[request.subject].iloc[order].map(position).argsort(kind="stable")]
    if request.calculation != "games" and not request.include_ties:
        order = order[: request.limit]
    if drill is not None:
        if not 0 <= drill < len(order):
            raise MissingGroup("No such group")
        order = order[drill : drill + 1]
    elif group_slice is not None:
        order = order[group_slice]
    guard(len(order), 5000, "displayed groups")
    rows = []
    for i in order:
        remaining_query_work()
        group = qualified.iloc[batch.positions(i)]
        fact = render_row(study, stage.name, i)
        dimensions = {key: fact["keys"][key] for key in request.groups}
        item = legacy_row(request, dimensions, group, game_slice)
        value = fact["values"][columns[0]]
        detail = fact["evidence"]
        evidence = PeriodEvidence(
            sample_complete=bool(table.assured[i] and not table.changes["games"][i]),
            missing=tuple(fact["missing"]),
            **detail,
        )
        if drill is not None:
            display = games(group.iloc[game_slice or slice(None)])
        elif request.calculation == "games":
            display = item.value
            value = None
        else:
            display = value
        row = RankedRow(**vars(item), evidence=evidence)
        rows.append(
            replace(
                row,
                club=fact["club"],
                value=display,
                answer_value=value,
                rank=fact["rank"],
                tied=fact["tied"],
            )
        )
    if drill is not None or request.calculation == "games":
        rows = explain(request, rows, qualified, selection.players)
    candidates = np.flatnonzero(table.possible & ~table.visible)
    possible = tuple(
        " · ".join(map(str, identity(table, i)["labels"].values())) for i in candidates[:8]
    )
    if possible:
        table.note(possible_additions(possible, table.coverage["additional_possible_groups"]))
    all_sample = sample(matched, request.metric)
    # Match the full-game qualifier count. Ranking can remove a defined
    # qualifier at the cutoff, or leave a qualifier with no attempts
    # unranked. Neither pagination nor the proof of a secure leader can
    # establish who met the floors across an unresolved field.
    field_size = None
    if (
        stage.rank
        and request.include_ties
        and not selection.excluded
        and table.coverage["complete"]
        and not table.open_keys
        and table.eligible.all()
        and not table.missing[stage.rank.column].any()
    ):
        field_size = (
            len(table.order) + table.excluded["below_cutoff"] + table.excluded["undefined_rank"]
        )
    return PeriodResult(
        request,
        season.generation,
        season.cutoff,
        all_sample,
        all_sample if matched is qualified else sample(qualified, request.metric),
        len(table.order),
        tuple(rows),
        tuple(table.notes),
        selection.excluded,
        **table.coverage,
        possible_entrants=possible,
        period_measure=columns[0],
        qualified_group_count=field_size,
        group_club=group_club(table),
        sample_clubs=table.meta.get("sample_clubs") if table.coverage["complete"] else None,
    )
