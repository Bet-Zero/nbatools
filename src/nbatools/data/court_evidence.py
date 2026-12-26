"""Cross-check actual court intervals and event credits against paired final boxes."""

from __future__ import annotations

import pandas as pd

from nbatools.data.action_state import add_event_points, filter_clutch_events
from nbatools.data.validation.source_invariants import (
    CDN_PBP_SOURCE,
    expected_game_terminal_states,
    play_by_play_game_trust_decisions,
)
from nbatools.pipeline.player_game_availability_report import _rotation_side
from nbatools.pipeline.structured_participation import _table
from nbatools.pipeline.validate_raw import validate_play_by_play_events_df

EVENT_STATS = ["pts", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "tov"]
GAME_KEY = ["game_id", "team_id"]


def matched_stints(
    rotation: dict, teams: pd.DataFrame, players: pd.DataFrame, *, include_spans=False
) -> pd.DataFrame:
    """Use GameRotation stint differentials. No estimated possessions or on/off ratings."""
    game = rotation["parameters"]["GameID"]
    if (
        rotation.get("resource") != "gamerotation"
        or rotation["parameters"] != {"GameID": game, "LeagueID": "00"}
        or len(teams) != 2
        or not teams.game_id.eq(game).all()
        or not players.game_id.eq(game).all()
        or players.player_id.duplicated().any()
        or set(players.team_id) != set(teams.team_id)
        or set(teams.is_home) != {0, 1}
    ):
        raise ValueError("Unmatched rotation identity or venue")
    expected_game_terminal_states(teams)
    full_time = None
    states = []
    for side in teams.itertuples():
        name = "HomeTeam" if side.is_home else "AwayTeam"
        turns, end = _rotation_side(_table(rotation, name), game, side.team_id)
        if full_time is not None and full_time != end or abs(end / 120 - side.minutes) > 3:
            raise ValueError("Unmatched rotation elapsed time")
        full_time = end
        numeric = turns[["PLAYER_PTS", "PT_DIFF"]].apply(pd.to_numeric, errors="raise")
        if not numeric.mod(1).eq(0).all().all() or not numeric.PLAYER_PTS.ge(0).all():
            raise ValueError("Invalid rotation statistics")
        totals = (
            turns.assign(duration=turns.end - turns.start, **numeric)
            .groupby("PERSON_ID")[["duration", "PLAYER_PTS", "PT_DIFF"]]
            .sum()
        )
        played = players.loc[players.team_id.eq(side.team_id)].set_index("player_id").sort_index()
        if (
            not totals.index.equals(played.index)
            or not totals.PLAYER_PTS.eq(played.pts).all()
            or not totals.PT_DIFF.eq(played.plus_minus).all()
            or not totals.duration.div(600).sub(played.minutes).abs().le(0.50001).all()
            or totals.PLAYER_PTS.sum() != side.pts
            or totals.PT_DIFF.sum() != side.plus_minus * 5
        ):
            raise ValueError("Rotation stints disagree with final boxes")
        for presence, duration, differential in (
            ("on", totals.duration, totals.PT_DIFF),
            ("off", end - totals.duration, side.plus_minus - totals.PT_DIFF),
        ):
            frame = played[
                [
                    "season",
                    "season_type",
                    "game_id",
                    "game_date",
                    "team_id",
                    "team_abbr",
                    "player_name",
                ]
            ].copy()
            frame["presence_state"] = presence
            frame["minutes"] = duration / 600
            frame["plus_minus"] = differential.astype(int)
            if include_spans and presence == "on":
                # Keep the original decisecond clock until after intersection.
                frame["_spans"] = pd.Series(
                    {
                        pid: tuple((int(r.start), int(r.end)) for r in stints.itertuples())
                        for pid, stints in turns.groupby("PERSON_ID")
                    }
                )
            states.append(frame.reset_index())
    return pd.concat(states, ignore_index=True)


def _shot_counts(events: pd.DataFrame) -> pd.DataFrame:
    """Use event types and scoring deltas, never text descriptions."""
    made = events.pts.gt(0)
    field = events.action_type.isin(["2pt", "3pt"])
    three = events.action_type.eq("3pt")
    free = events.action_type.eq("freethrow")
    if not events.pts.eq((2 * field + three + free) * made).all():
        raise ValueError("Score change not supported by a scoring action")
    return events.assign(
        fgm=field & made,
        fga=field,
        fg3m=three & made,
        fg3a=three,
        ftm=free & made,
        fta=free,
        tov=events.action_type.eq("turnover") & events.player_id.gt(0),
    )


def validate_events(
    events: pd.DataFrame, teams: pd.DataFrame, players: pd.DataFrame
) -> pd.DataFrame:
    """Check both final scores, full timeline and every box used for event measures."""
    events = validate_play_by_play_events_df(events.astype({"pbp_validation_reason": "string"}))
    if (
        events.empty
        or not events.pbp_source.eq(CDN_PBP_SOURCE).all()
        or not events.pbp_source_trusted.eq(1).all()
        or any(
            play_by_play_game_trust_decisions(events, expected_game_terminal_states(teams)).values()
        )
    ):
        raise ValueError("Untrusted event timeline or final scores")
    ordered = add_event_points(events)
    opening = ordered.groupby("game_id", sort=False).head(1)
    if not (opening.period.eq(1) & opening.clock_seconds_remaining.eq(720)).all():
        raise ValueError("Missing opening state in the action timeline")
    for side in ("home", "away"):
        col = "score_" + side
        scores = ordered.groupby("game_id")[col]
        wanted = teams[teams["is_" + side].eq(1)].set_index("game_id")
        if (
            len(wanted) != ordered.game_id.nunique()
            or not scores.first().eq(0).all()
            or not scores.last().eq(wanted.pts).all()
            or (scores.diff().fillna(0).lt(0)).any()
            or not ordered.loc[scores.diff().gt(0), "team_id"]
            .eq(ordered.loc[scores.diff().gt(0), "game_id"].map(wanted.team_id))
            .all()
        ):
            raise ValueError("Scoring event disagrees with the trusted side")
    attributed = _shot_counts(ordered)
    for keys, boxes in ((GAME_KEY, teams), ([*GAME_KEY, "player_id"], players)):
        # Canonical team turnovers in the player-rollup basis exclude team-only
        # violations. Reconcile credited shots and turnovers on both sides.
        scored = attributed.loc[attributed.player_id.gt(0)].groupby(keys)[EVENT_STATS].sum()
        expected = boxes.set_index(keys)[EVENT_STATS]
        if not expected.index.is_unique:
            raise ValueError("Duplicate source box scores")
        diff = scored.subtract(expected, fill_value=0)
        if not diff.eq(0).all().all():
            raise ValueError("Event credits disagree with box scores")

    return attributed


def event_counts(actions, keys, stats, *, detail=False):
    """One row per actor, game and optional credit relationship, in source order."""
    groups = actions.groupby(keys, sort=False, observed=True)
    result = groups[stats].sum().astype(dict.fromkeys(stats, int))
    if "passer_id" in keys:
        result["passer_name"] = groups.passer_name.first()
    if detail:
        fields = [
            "action_number",
            "source_order_number",
            "period",
            "clock_seconds_remaining",
            "team_id",
            "player_id",
            "player_name",
            "action_type",
            "before_score_home",
            "before_score_away",
            "score_home",
            "score_away",
            *(k for k in ("area", "passer_id", "passer_name") if k in actions),
            *stats,
        ]
        fields = list(dict.fromkeys(fields))
        records = (
            actions[fields].astype(object).where(actions[fields].notna(), None).to_dict("records")
        )
        # groups.indices is positional even after a filtered or shuffled read.
        positions = groups.indices
        result["_actions"] = [tuple(records[i] for i in positions[key]) for key in result.index]
    return result.reset_index()


def clutch_credits(clutch, *, by_player, detail=False):
    keys = [*GAME_KEY, "player_id"] if by_player else GAME_KEY
    if by_player:
        clutch = clutch[clutch.player_id.gt(0)]
    clutch = clutch[clutch.team_id.gt(0)]
    return event_counts(
        clutch.assign(clutch_events=1), keys, ["clutch_events", *EVENT_STATS], detail=detail
    )


def clutch_counts(events: pd.DataFrame, *, by_player: bool) -> pd.DataFrame:
    """One row per subject with a credited clutch event, in the retained window."""
    return clutch_credits(_shot_counts(filter_clutch_events(events)), by_player=by_player)


def validate_units(units: pd.DataFrame, players: pd.DataFrame) -> None:
    """Require actual, distinct unit members on that team in the same season."""
    if (
        units.empty
        or not units.coverage_trusted.eq(1).all()
        or units[["season", "season_type", "minute_minimum", "unit_size"]]
        .drop_duplicates()
        .shape[0]
        != 1
        or not units.source_endpoint.eq("leaguelineupviz").all()
        or not units.minutes.ge(units.minute_minimum).all()
        or not units.lineup_id.eq(
            "-" + units.player_ids.str.replace("|", "-", regex=False) + "-"
        ).all()
        or not (units.off_rating - units.def_rating - units.net_rating).abs().le(0.10001).all()
        or not units.pace.gt(0).all()
        or not units.ts_pct.ge(0).all()
        or set(players.team_id) != set(units.team_id)
    ):
        raise ValueError("Incomplete or inconsistent lineup source")
    eligible = set(zip(players.team_id, players.player_id))
    seen = set()
    for row in units.itertuples():
        members = frozenset(int(identity) for identity in row.player_ids.split("|"))
        key = (row.team_id, members)
        if (
            len(members) != row.unit_size
            or len(row.player_ids.split("|")) != row.unit_size
            or not all((row.team_id, identity) in eligible for identity in members)
            or key in seen
        ):
            raise ValueError("Duplicate or unmatched lineup members")
        seen.add(key)
