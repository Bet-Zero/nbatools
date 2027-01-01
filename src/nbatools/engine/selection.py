"""Ordered row predicates with three-valued evidence and explicit ownership."""

from dataclasses import dataclass, field
from typing import get_args

import pandas as pd

from nbatools.data.participation.membership import MembershipEvidence, known_player, membership
from nbatools.data.period_samples import credit_limits
from nbatools.data.player_games import CoverageGap, EvidenceUnavailable
from nbatools.data.ratings import RATINGS, possession_rate
from nbatools.deadlines import remaining_query_work
from nbatools.engine.models import (
    Advanced,
    BoxMetric,
    Condition,
    Context,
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
from nbatools.notes import Note, SubjectCounts, missing_boxes
from nbatools.statistics.aggregate_metrics import METRIC_DESCRIPTORS, shooting_basis
from nbatools.statistics.box_scores import double_digit_event, game_score
from nbatools.statistics.player_advanced_metrics import ADVANCED_INPUTS, advanced_rates
from nbatools.statistics.shooting import safe_divide

OWNER_PREFIX = {"team": "team_", "opponent": "opp_", "subject": ""}


PERSONAL = {
    *get_args(BoxMetric),
    *get_args(Shooting),
    "experience_years",
    "tov_pct",
    "double_double",
    "triple_double",
    "game_score",
}
CLOCK_RATES = {stat for stat, fields in ADVANCED_INPUTS.items() if "minutes" in fields}


def missing_clock(rows):
    """A recorded rotation of zero ticks differs from a rounded box zero."""
    missing = rows.minutes.isna()
    if "exact_minutes" in rows:
        missing |= rows.minutes.eq(0) & rows.exact_minutes.isna()
    return missing


def qualification_clocks(rows):
    """Keep missing playing time missing, but retain its bounds for eligibility.

    A positive witness can prove an appearance with a reported zero and
    no scorer clock. Use the same conservative resolution as a box test.
    A verified zero-tick appearance has no uncertainty.
    """
    if rows is None:
        return None
    missing = missing_clock(rows)
    if "minutes_resolution" not in rows:
        return rows.assign(minutes=rows.minutes.mask(missing))
    low, high = credit_limits("minutes")
    return rows.assign(
        minutes=rows.minutes.mask(missing),
        **{low: rows.minutes, high: rows.minutes + rows.minutes_resolution.where(missing, 0)},
    )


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
        return safe_divide(*shot_inputs(rows, stat, prefix))
    if stat == "win_pct":
        return rows.wl.eq("L" if prefix == "opp_" else "W").astype(int)
    if stat in ("final_margin", "final_abs_margin"):
        values = rows[stat] if stat in rows else rows[stat.removeprefix("final_")]
        return -values if stat == "final_margin" and prefix == "opp_" else values
    if stat in ("margin", "abs_margin", "combined_pts", "opp_pts"):
        if prefix == "opp_" and stat == "margin":
            return -rows.margin
        if prefix == "opp_" and stat == "opp_pts":
            return rows.team_pts
        return rows[stat]
    if stat in get_args(Advanced):
        if prefix or "player_id" not in rows:
            raise UnsupportedOperation("Player rates require individual player games.")
        return pd.Series(advanced_rates(rows, stat), index=rows.index)
    if stat in RATINGS:
        if not prefix and "player_id" in rows:
            raise UnsupportedOperation("Choose team or opponent for a possession measure.")
        if "possessions" not in rows:
            raise CoverageGap("Game ratings and pace require matching possessions and clocks.")
        own, other, scored, allowed, elapsed = (
            rows[k].astype(float)
            for k in ("possessions", "opp_possessions", "team_pts", "opp_pts", "elapsed")
        )
        if prefix == "opp_":
            own, other, scored, allowed = other, own, allowed, scored
        return possession_rate(stat, own, other, scored, allowed, elapsed)[0]
    if prefix == "team_" and stat in (
        "rest",
        "rest_advantage",
        "overtimes",
        "standing_pct",
        "pregame_pct",
        "conference_rank",
        "division_rank",
        "series_game",
    ):
        prefix = ""
    if prefix + stat not in rows:
        raise EvidenceUnavailable(f"No coverage for {stat}")
    return rows[prefix + stat]


def shot_inputs(rows, stat, prefix):
    # Avoid copying all team boxes to evaluate a single row-level measurement.
    inputs = {key: rows[prefix + key] for key in METRIC_DESCRIPTORS[stat].required_columns}
    if stat == "ts_pct":
        return 25 * inputs["pts"], 50 * inputs["fga"] + 22 * inputs["fta"]
    return shooting_basis(inputs, stat)


def _credit_range(rows, stat, prefix):
    """Bounds on a single record, using the same fractions as the summary."""
    if stat not in get_args(Shooting):
        low, high = credit_limits(prefix + stat)
        return (rows[low], rows[high]) if low in rows else None
    inputs = [prefix + key for key in METRIC_DESCRIPTORS[stat].required_columns]
    if not any(credit_limits(k)[0] in rows for k in inputs):
        return None
    lower, upper = [
        shot_inputs({k: rows.get(credit_limits(k)[i], rows[k]) for k in inputs}, stat, prefix)
        for i in (0, 1)
    ]
    # A positive denominator is required even under negation. Include
    # both endpoints only where a defined value is assured.
    return safe_divide(lower[0], upper[1]).where(lower[1].gt(0)), safe_divide(upper[0], lower[1])


def threshold(rows: pd.DataFrame, step: Threshold, *, negate=False) -> pd.Series:
    prefix = OWNER_PREFIX[step.owner]
    no_attempts = None
    if step.stat in get_args(Shooting):
        made, attempts = shot_inputs(rows, step.stat, prefix)
        no_attempts = attempts.eq(0).fillna(False)
        values = safe_divide(made, attempts)
    else:
        values = measure(rows, step.stat, prefix)
        if step.stat == "pregame_pct":
            # The first game of the competition has zero earlier games.
            no_attempts = values.isna()
        if step.stat in ADVANCED_INPUTS:
            # A defined set of inputs with a nonpositive denominator is outside
            # either comparison. Missing inputs remain unknown under negation.
            complete = rows[list(ADVANCED_INPUTS[step.stat])].notna().all(axis=1)
            if step.stat in CLOCK_RATES:
                complete &= ~missing_clock(rows)
            no_attempts = values.isna() & complete
    mask = pd.Series(True, index=rows.index, dtype="boolean")

    def bounds(v):
        answer = mask.copy()
        if step.min_value is not None:
            answer &= v.gt(step.min_value) if step.strict_min else v.ge(step.min_value)
        if step.max_value is not None:
            answer &= v.lt(step.max_value) if step.strict_max else v.le(step.max_value)
        return answer

    result = bounds(values).mask(values.isna())
    interval = (
        _credit_range(rows, step.stat, prefix) if "period" in rows and result.hasnans else None
    )
    rounded = step.stat == "minutes" and not prefix and "exact_minutes" in rows and interval is None
    if rounded:
        radius = rows.minutes_resolution
        interval = (values - radius).clip(lower=0), values + radius
    if interval is not None:
        # If neither endpoint matches, a narrow range inside the bounds
        # can still qualify. Exclude only entirely disjoint intervals.
        lower, upper = interval
        certain = bounds(lower) & bounds(upper)
        impossible = pd.Series(False, index=rows.index)
        if step.min_value is not None:
            impossible |= upper.le(step.min_value) if step.strict_min else upper.lt(step.min_value)
        if step.max_value is not None:
            impossible |= lower.ge(step.max_value) if step.strict_max else lower.gt(step.max_value)
        if rounded:
            result = result.mask(rows.exact_minutes.isna() & ~certain & ~impossible)
        else:
            unknown = result.isna() & lower.notna() & upper.notna()
            result = result.mask(unknown & certain, True).mask(unknown & impossible, False)
    if negate:
        result = ~result
    # A known zero denominator has no numerical value. Neither a comparison
    # nor its inverse can match. A genuinely missing attempt count stays unknown.
    return result if no_attempts is None else result.mask(no_attempts, False)


@dataclass
class Selection:
    players: pd.DataFrame
    history: MembershipEvidence | None = None
    notes: list[str] = field(default_factory=list)
    excluded: int = 0
    uncertain: bool = False
    unresolved: pd.DataFrame | None = None
    windows: list[pd.DataFrame] = field(default_factory=list)
    no_roster: set[int] = field(default_factory=set)
    missing_reports: set[int] = field(default_factory=set)
    omitted: dict[int, str] = field(default_factory=dict)
    single_roster: bool = False
    selection_count: int | None = None

    def note(self, message: str):
        if message not in self.notes:
            self.notes.append(message)

    def exclude(
        self,
        count: int,
        reason: str,
        *,
        code: str = "excluded_other",
        key: str | None = None,
        by_subject: SubjectCounts | None = None,
    ):
        self.excluded += count
        self.note(
            Note(
                code,
                f"Excluded {count} {'row' if count == 1 else 'rows'} {reason}",
                count=count,
                key=key,
                by_subject=by_subject,
            )
        )

    def presence(self, rows: pd.DataFrame, step: Presence, *, negate=False) -> pd.Series:
        side = "team_id" if step.side == "team" else "opponent_team_id"
        player = self.players[self.players.player_id.eq(step.player_id)]
        if player.empty and not known_player(step.player_id):
            raise CoverageGap("Player identity has no verified box scores.")
        played = (
            player.participation.eq("played")
            .astype("boolean")
            .mask(player.participation.eq("unknown"))
        )
        disputed = (
            player.loc[player.side_disputed.eq(True), "game_id"]
            if "side_disputed" in player
            else ()
        )
        if (
            rows[side].nunique() == 1
            and not rows.game_id.isin(disputed).any()
            and not player.loc[played.fillna(True), "team_id"].isin(rows[side]).any()
        ):
            name = player.player_name.iloc[0] if len(player) else f"Player #{step.player_id}"
            self.note(
                Note(
                    "no_appearance",
                    f"{name} has no appearance on that side in this scope.",
                    player_id=step.player_id,
                )
            )
            if step.state == "without":
                self.note(
                    Note(
                        "all_without",
                        "Without includes all eligible games on that side.",
                        player_id=step.player_id,
                    )
                )
        invert = negate and step.state == "with"
        if invert:
            played = ~played
        for predicate in step.conditions:
            # Apply negation at each leaf, including undefined shooting rates.
            match = self.predicate(player, predicate, negate=invert)
            played = played | match if invert else played & match
        index = pd.MultiIndex.from_frame(player[["game_id", "team_id"]])
        lookup = pd.MultiIndex.from_arrays([rows.game_id, rows[side]])
        # Complete boxes have been reconciled. Omission on this specific side
        # establishes nonparticipation, including a game played on the other side.
        state = pd.Series(played.array, index=index).reindex(lookup, fill_value=invert)
        state.index = rows.index
        if len(disputed):
            # A conflicting team assignment cannot establish absence on the other side.
            state = state.mask(rows.game_id.isin(disputed))
        if step.state == "with":
            return state
        absent = ~state
        if step.state == "missed":
            games = rows.assign(team_id=rows[side])
            on_team = membership(step.player_id, games, evidence=self.history)
            absent &= on_team
            if step.reason:
                from nbatools.data.participation.absence_reasons import reported_rest

                reason = reported_rest(step.player_id, games)
                self.missing_reports.update(rows.index[absent.fillna(False) & reason.isna()])
                absent &= reason
            if not on_team.fillna(False).any() and rows[side].nunique() == 1:
                self.no_roster.add(step.player_id)
        return ~absent if negate else absent

    def predicate(self, rows: pd.DataFrame, step: Condition, *, negate=False) -> pd.Series:
        remaining_query_work()
        if isinstance(step, Logic):
            if step.op == "not":
                return self.predicate(rows, step.conditions[0], negate=not negate)
            # Push negation down to each comparison so undefined rates never
            # turn into successes, including under a nested NOT.
            require_all = (step.op == "and") != negate
            parts = iter(step.conditions)
            mask = self.predicate(rows, next(parts), negate=negate).astype("boolean")
            for child in parts:
                other = self.predicate(rows, child, negate=negate)
                mask = mask & other if require_all else mask | other
            return mask
        if isinstance(step, Threshold):
            match = threshold(rows, step, negate=negate)
            if step.owner == "subject" and step.stat in PERSONAL:
                return match
        elif isinstance(step, Presence):
            match = self.presence(rows, step, negate=negate)
        else:
            match = self.match(rows, step)
            if negate:
                match = ~match
        if "player_id" in rows and "side_disputed" in rows:
            match = match.astype("boolean").mask(rows.side_disputed.eq(True))
        return match

    def match(self, rows, step):
        if isinstance(step, Outcome):
            return rows.wl.eq(step.wl)
        if isinstance(step, Location):
            return rows.venue.eq(step.venue)
        if isinstance(step, Context):
            prefix = "opp_" if step.side == "opponent" else ""
            col = prefix + (step.value if step.field == "situation" else step.field)
            if col not in rows:
                raise UnsupportedOperation("Context is unavailable for this subject.")
            values = rows[col].astype("string")
            if step.field == "position":
                return values.str.contains(step.value, regex=False)
            return values.eq("yes" if step.field == "situation" else step.value)
        if isinstance(step, Teams):
            return rows["team_id" if step.side == "team" else "opponent_team_id"].isin(step.ids)
        raise UnsupportedOperation("Unknown game condition.")

    @staticmethod
    def conjunctions(steps):
        for step in steps:
            if isinstance(step, Logic) and step.op == "and":
                yield from Selection.conjunctions(step.conditions)
            else:
                yield step

    def legacy_uncertainty(self, request, matched):
        """Preserve the original zero-credit rule outside the shared ranking path."""
        possible = self.unresolved
        key = request.subject + "_id"
        if (
            request.calculation == "total"
            and not request.sequence
            and not request.split_by_player
            and request.minimum == 1
            and request.min_attempts is None
            and request.groups == (request.subject,)
            and request.metric != "minutes"
            and request.metric in possible
            and possible[request.metric].eq(0).fillna(False).all()
            and possible.participation.eq("unknown").all()
            and set(possible[key]) <= set(matched[key])
        ):
            self.note(
                Note("zero_credit", "Excluded rows add zero. Appearance counts may be incomplete.")
            )
        else:
            self.uncertain = True

    def select(
        self, request: PlayerGameRequest, rows: pd.DataFrame, *, track_windows=False
    ) -> pd.DataFrame:
        key = "team_id" if request.subject == "team" else "player_id"
        # An attendance study retains team/game keys for inspection before
        # counting. Use the same candidate clubs as a scalar missed-game query.
        game_rows = (
            request.named_sample
            and request.basis == "game"
            and not request.period
            and set(request.groups) == {"team", "game"}
        )
        if request.subject == "team" and (request.group_by == "all" or game_rows):
            conditions = list(self.conjunctions(request.steps))
            missed = [
                s
                for s in conditions
                if isinstance(s, Presence) and s.state == "missed" and s.side == "team"
            ]
            self.single_roster = len(missed) == 1
            simple = not game_rows or all(
                isinstance(s, (Presence, Location, Outcome)) for s in conditions
            )
            if self.single_roster and not request.team_ids and simple:
                appearances = self.players[self.players.player_id.eq(missed[0].player_id)]
                # Never discard a whole season with no appearances. Adjacent
                # competitions can still bracket every game on a player's team.
                if not appearances.empty and set(rows.season) <= set(appearances.season):
                    candidates = appearances[["season", "team_id"]].drop_duplicates()
                    rows = rows.merge(candidates, on=["season", "team_id"], validate="many_to_one")
                    self.note(
                        Note(
                            "missed_teams",
                            "Missed games use the teams represented by the player each season.",
                        )
                    )
        identifiers = [
            ("player_id", request.player_ids),
            ("team_id", request.team_ids),
            ("opponent_team_id", request.opponent_ids),
            ("game_id", request.game_ids),
        ]
        # Periods are a subset of games. Subject IDs on that path are
        # validated against the full partition before selecting the period.
        subject_ids = request.player_ids if key == "player_id" else request.team_ids
        if (
            subject_ids
            and not request.period
            and request.basis == "game"
            and not (key == "team_id" and request.season_type == "Playoffs")
            and not set(subject_ids) <= set(rows[key])
        ):
            raise CoverageGap(missing_boxes(request.subject))
        if subject_ids:
            rows = rows[rows[key].isin(subject_ids)]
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
        if request.sequence:
            # An unselected opponent, game or team interrupts a subject's
            # streak exactly like a failed condition. Dates bound the scope.
            rows = rows.copy()
            rows["_order"] = rows.groupby(key, sort=False).cumcount()
            if mask.isna().any():
                # Keep the second clock even when a scoring predicate will
                # definitively fail on the disputed entry (e.g. zero points).
                rows["_verified_order"] = (
                    mask.fillna(False).astype(int).groupby(rows[key], sort=False).cumsum() - 1
                )
        for column, ids in identifiers:
            if ids and column != key:
                allowed = rows[column].isin(ids)
                if (
                    key == "player_id"
                    and "side_disputed" in rows
                    and column in ("team_id", "opponent_team_id")
                ):
                    other = "opponent_team_id" if column == "team_id" else "team_id"
                    allowed |= rows.side_disputed.eq(True) & rows[other].isin(ids)
                rows = rows[allowed]
        mask = mask.loc[rows.index]
        if request.split_by_player:
            played = self.presence(rows, Presence(player_id=request.split_by_player))
            rows = rows.assign(presence=played.map({True: "with", False: "without"}))
            mask &= played.notna().astype("boolean").mask(played.isna())
        displaced = set()
        context_mask = mask.copy()
        for step in self.conjunctions(request.steps):
            if isinstance(step, Last):
                if self.windows:
                    # A later window can discard a guaranteed replacement.
                    self.windows[-1]["retained"] = False

                # Unknowns occupy a possible slot. Never pull an older game into
                # a window on the assumption that a missing appearance failed.
                def window(current):
                    potential = rows[current.fillna(True)]
                    dimensions = [key, "presence_state"] if request.basis == "on_off" else key
                    keep = potential.groupby(dimensions, sort=False).head(step.last).index
                    return current & rows.index.isin(keep)

                original = mask
                mask = window(mask)
                # A later condition can hide how many appearances entered
                # the window. Retain its verified size only on a single
                # subject's ordinary clock. Never infer it from a log page.
                if (
                    subject_ids
                    and len(subject_ids) == 1
                    and request.basis == "game"
                    and not request.period
                    and not request.sequence
                    and not request.split_by_player
                    and not request.matchup
                    and not self.uncertain
                    and sum(isinstance(s, Last) for s in request.steps) == 1
                    and not mask.isna().any()
                ):
                    self.selection_count = int(mask.sum())
                if mask.isna().any():
                    if track_windows:
                        # An older match can enter only if fewer than N confirmed
                        # games precede it. Keep it as an optional input through
                        # subsequent filters, together with the number of
                        # slots left after every confirmed predecessor.
                        known = original.fillna(False).astype(int)
                        before = (
                            known.groupby(rows[key], sort=False, observed=True).cumsum() - known
                        )
                        earlier = original.fillna(True) & ~mask.fillna(True) & before.lt(step.last)
                        if earlier.any():
                            displaced.update(rows.index[earlier])
                            mask = mask.mask(earlier)
                            affected = mask.isna() & rows[key].isin(rows.loc[earlier, key])
                            self.windows.append(
                                pd.DataFrame(
                                    {
                                        "subject": rows.loc[affected, key],
                                        "room": step.last - before[affected],
                                        "optional": original[affected].isna(),
                                        "retained": True,
                                    }
                                )
                            )
                            self.note(
                                Note(
                                    "window_bounds",
                                    "Uncertain games may affect the ordered window. "
                                    "Bounds include possible replacements for disputed games.",
                                )
                            )
                    else:
                        self.uncertain = True
                        self.note(
                            Note(
                                "window_unresolved",
                                "Uncertain games may affect the ordered window.",
                            )
                        )
                context_mask = window(context_mask)
                rows = rows[mask.fillna(True) | context_mask.fillna(True)]
                mask = mask.loc[rows.index]
                context_mask = context_mask.loc[rows.index]
                if self.missing_reports.intersection(rows.index[mask.isna()]):
                    raise CoverageGap("Missing reported absence reasons in the selected window.")
            else:
                predicate = self.predicate(rows, step)
                if self.windows:
                    candidates = self.windows[-1]
                    candidates["retained"] &= predicate.reindex(candidates.index).fillna(False)
                mask &= predicate
                if not (
                    isinstance(step, Presence)
                    and step.state == "missed"
                    and step.player_id in self.no_roster
                ):
                    context_mask &= predicate
        if self.no_roster:
            scope = rows[context_mask.fillna(False)].drop_duplicates(["game_id", "team_id"])
            wins = int(scope.wl.eq("W").sum())
            self.note(
                Note(
                    "no_membership",
                    f"No verified roster dates. Other filters give {wins}–{len(scope) - wins} "
                    "for context only, not a missed-game record.",
                )
            )
        uncertain = rows[mask.isna()]
        if self.missing_reports.intersection(uncertain.index):
            raise CoverageGap("Missing reported absence reasons for some eligible games.")
        if len(uncertain):
            count = len(uncertain) - len(displaced.intersection(uncertain.index))
            if count and request.named_sample:
                self.excluded += count
                self.note(
                    Note(
                        "excluded_support",
                        f"The supporting sample omits {count} {'row' if count == 1 else 'rows'} "
                        "with unresolved appearances or conditions.",
                        count=count,
                    )
                )
            elif count:
                self.exclude(
                    count, "with unresolved appearances or conditions.", code="excluded_conditions"
                )
            self.unresolved = uncertain
        selected = rows[mask.fillna(False)].copy(deep=False)
        if request.sequence and "_verified_order" in selected:
            from nbatools.engine.sequences import ambiguous_adjacency

            if ambiguous_adjacency(request, selected):
                self.uncertain = True
                self.note(
                    Note(
                        "adjacency",
                        "Unverified participation could change adjacency. "
                        "Runs and windows show only confirmed consecutive games.",
                    )
                )
        return selected
