"""Ordered row predicates with three-valued evidence and explicit ownership."""

from dataclasses import dataclass, field
from typing import get_args

import pandas as pd

from nbatools.data.participation.membership import known_player, membership
from nbatools.data.player_games import EvidenceUnavailable
from nbatools.deadlines import remaining_query_work
from nbatools.engine.models import (
    Advanced,
    Condition,
    Last,
    Location,
    Logic,
    Outcome,
    PlayerGameRequest,
    Presence,
    Shooting,
    Teams,
    Threshold,
)
from nbatools.statistics.box_scores import double_digit_event, game_score
from nbatools.statistics.shooting import add_advanced_pct_columns


class UnsupportedOperation(ValueError):
    """A valid operation on an incompatible grain or measure."""


def measure(rows: pd.DataFrame, stat: str, prefix: str = "") -> pd.Series:
    if stat in ("triple_double", "double_double", "game_score"):
        if prefix or "player_id" not in rows:
            raise UnsupportedOperation("Individual measurements need player games.")
        return (
            game_score(rows)
            if stat == "game_score"
            else double_digit_event(rows, stat).astype("Int64")
        )
    if stat in get_args(Shooting):
        source = (
            rows
            if not prefix
            else rows.filter(regex="^" + prefix).rename(
                columns=lambda col: col.removeprefix(prefix)
            )
        )
        return add_advanced_pct_columns(source, zero_attempts=None)[stat]
    if stat == "win_pct":
        return rows.wl.eq("L" if prefix == "opp_" else "W").astype(int)
    if stat in ("margin", "abs_margin", "combined_pts", "opp_pts"):
        if prefix == "opp_" and stat == "margin":
            return -rows.margin
        if prefix == "opp_" and stat == "opp_pts":
            return rows.team_pts
        return rows[stat]
    if stat in get_args(Advanced):
        raise UnsupportedOperation("Use an advanced rate as a sample measure.")
    if prefix + stat not in rows:
        raise EvidenceUnavailable(f"No coverage for {stat}")
    return rows[prefix + stat]


def threshold(rows: pd.DataFrame, step: Threshold) -> pd.Series:
    prefix = {"team": "team_", "opponent": "opp_", "subject": ""}[step.owner]
    values = measure(rows, step.stat, prefix)
    mask = pd.Series(True, index=rows.index, dtype="boolean")

    def bounds(v):
        answer = mask.copy()
        if step.min_value is not None:
            answer &= v.gt(step.min_value) if step.strict_min else v.ge(step.min_value)
        if step.max_value is not None:
            answer &= v.lt(step.max_value) if step.strict_max else v.le(step.max_value)
        return answer

    result = bounds(values).mask(values.isna())
    if step.stat == "minutes" and not prefix and "exact_minutes" in rows:
        # A rounded clock touching a boundary cannot resolve it. In particular,
        # equality may hold inside the interval even when neither endpoint matches.
        radius = rows.minutes_resolution / 2
        lower, upper = values - radius, values + radius
        certain = bounds(lower) & bounds(upper)
        impossible = pd.Series(False, index=rows.index)
        if step.min_value is not None:
            impossible |= upper.lt(step.min_value)
        if step.max_value is not None:
            impossible |= lower.gt(step.max_value)
        result = result.mask(rows.exact_minutes.isna() & ~certain & ~impossible)
    return result


@dataclass
class Selection:
    players: pd.DataFrame
    notes: list[str] = field(default_factory=list)
    excluded: int = 0
    uncertain: bool = False

    def note(self, message: str):
        if message not in self.notes:
            self.notes.append(message)

    def presence(self, rows: pd.DataFrame, step: Presence) -> pd.Series:
        side = "team_id" if step.side == "team" else "opponent_team_id"
        player = self.players[self.players.player_id.eq(step.player_id)]
        if player.empty and not known_player(step.player_id):
            raise EvidenceUnavailable("Player identity has no boxes in this competition")
        played = (
            player.participation.eq("played")
            .astype("boolean")
            .mask(player.participation.eq("unknown"))
        )
        if (
            rows[side].nunique() == 1
            and not player.loc[played.fillna(True), "team_id"].isin(rows[side]).any()
        ):
            name = player.player_name.iloc[0] if len(player) else f"Player #{step.player_id}"
            self.note(f"{name} has no appearance on that side in this scope.")
            if step.state == "without":
                self.note("Without includes all eligible games on that side.")
        for predicate in step.conditions:
            played &= threshold(player, predicate)
        index = pd.MultiIndex.from_frame(player[["game_id", "team_id"]])
        lookup = pd.MultiIndex.from_arrays([rows.game_id, rows[side]])
        # Complete boxes have been reconciled. Omission on this specific side
        # establishes nonparticipation, including a game played on the other side.
        state = pd.Series(played.array, index=index).reindex(lookup, fill_value=False)
        state.index = rows.index
        if step.state == "with":
            return state
        absent = ~state
        if step.state == "missed":
            games = rows.assign(team_id=rows[side])
            on_team = membership(step.player_id, games)
            absent &= on_team
            if not on_team.fillna(False).any() and rows[side].nunique() == 1:
                wins = int(rows.wl.eq("W").sum())
                self.note(
                    f"No verified roster dates. Overall scope {wins}–{len(rows) - wins}, "
                    "shown for context only."
                )
        return absent

    def predicate(self, rows: pd.DataFrame, step: Condition) -> pd.Series:
        remaining_query_work()
        if isinstance(step, Logic):
            parts = iter(step.conditions)
            mask = self.predicate(rows, next(parts)).astype("boolean")
            if step.op == "not":
                return ~mask
            for child in parts:
                other = self.predicate(rows, child)
                mask = mask & other if step.op == "and" else mask | other
            return mask
        if isinstance(step, Outcome):
            return rows.wl.eq(step.wl)
        if isinstance(step, Location):
            return rows.venue.eq(step.venue)
        if isinstance(step, Teams):
            return rows["team_id" if step.side == "team" else "opponent_team_id"].isin(step.ids)
        if isinstance(step, Presence):
            return self.presence(rows, step)
        return threshold(rows, step)

    def select(self, request: PlayerGameRequest, rows: pd.DataFrame) -> pd.DataFrame:
        key = "team_id" if request.subject == "team" else "player_id"
        for field_name, ids in [
            ("player_id", request.player_ids),
            ("team_id", request.team_ids),
            ("opponent_team_id", request.opponent_ids),
            ("game_id", request.game_ids),
        ]:
            if ids is None:
                continue
            if not set(ids) <= set(rows[field_name]) and field_name == request.subject + "_id":
                raise EvidenceUnavailable(f"No boxes for selected {field_name} IDs")
            rows = rows[rows[field_name].isin(ids)]
        if request.start_date:
            rows = rows[rows.game_date.ge(pd.Timestamp(request.start_date))]
        if request.end_date:
            rows = rows[rows.game_date.le(pd.Timestamp(request.end_date))]
        rows = rows[~rows.participation.eq("did_not_play")].sort_values(
            ["game_date", "game_id"], ascending=False
        )
        mask = (
            rows.participation.eq("played").astype("boolean").mask(rows.participation.eq("unknown"))
        )
        for step in request.steps:
            if isinstance(step, Last):
                # Unknowns occupy a possible slot. Never pull an older game into
                # a window on the assumption that a missing appearance failed.
                rows = rows[mask.fillna(True)].groupby(key, sort=False).head(step.last)
                mask = mask.loc[rows.index]
                if mask.isna().any():
                    self.uncertain = True
                    self.note("Uncertain games may affect the ordered window.")
            else:
                mask &= self.predicate(rows, step)
        uncertain = rows[mask.isna()]
        self.excluded += len(uncertain)
        if len(uncertain):
            self.note(f"Excluded {len(uncertain)} rows with unresolved appearances or conditions.")
            zero_sum = (
                request.calculation == "total"
                and request.minimum == 1
                and request.min_attempts is None
                and request.groups == (request.subject,)
                and request.metric in uncertain
                and uncertain[request.metric].eq(0).all()
                and uncertain.participation.eq("unknown").all()
                and set(uncertain[key]) <= set(rows.loc[mask.fillna(False), key])
            )
            if zero_sum:
                self.note("Excluded rows add zero. Appearance counts may be incomplete.")
            else:
                self.uncertain = True
        return rows[mask.fillna(False)].copy()
