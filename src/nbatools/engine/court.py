"""Select event credits, rotation intervals and season units at source grain."""

from typing import get_args

import pandas as pd

from nbatools.data.clubs import club
from nbatools.data.court_evidence import EVENT_STATS
from nbatools.data.optional import ActionLimit, action_rows, lineups, on_off
from nbatools.data.player_games import CoverageGap
from nbatools.data.ratings import RATINGS
from nbatools.data.shots import SHOT_STATS
from nbatools.deadlines import QueryWorkExpired
from nbatools.engine.models import Context, PlayerRow, Presence, Sample, Shooting, Threshold
from nbatools.engine.selection import UnsupportedOperation, threshold
from nbatools.notes import Note

CREDITS = {*EVENT_STATS, "clutch_events"}
ROTATION = {"minutes", "plus_minus"}
LABELS = [
    "season",
    "season_type",
    "game_id",
    "game_date",
    "team_id",
    "team_name",
    "team_abbr",
    "opponent_team_id",
    "opponent_team_abbr",
    "wl",
    "venue",
    "participation",
]


class PasserEvidenceError(UnsupportedOperation):
    """A public, constant explanation safe to return on schema failure."""

    def __init__(self):
        super().__init__(
            "Misses have no credited passer. Choose assisted makes or points "
            "instead of attempts or shooting percentages."
        )


def linked_makes(request):
    return request.basis == "shots" and (
        "passer" in request.groups or bool(request.shots and request.shots.assisted_by)
    )


def action_metrics(request):
    if request.basis == "clutch":
        return CREDITS | set(get_args(Shooting))
    if linked_makes(request):
        # The source only credits a passer on a make. Misses cannot
        # enter the denominator of a percentage for a specific passer.
        return set(SHOT_STATS) - {"fga", "fg3a"}
    return set(SHOT_STATS) | {"fg_pct", "fg3_pct", "efg_pct"}


def validate_basis(request, conditions, drill):
    if request.basis == "game":
        return
    if request.period or request.sequence or request.end_season or request.split_by_player:
        raise UnsupportedOperation(
            "Use one competition for this source without other windows or splits."
        )
    if request.basis == "lineup":
        if (
            drill is not None
            or request.start_date
            or request.end_date
            or request.game_ids
            or request.minimum != 1
            or request.min_attempts
            or request.opponent_ids
            or len(request.player_ids or ()) > 5
            or any(
                not isinstance(s, Threshold) or s.owner != "subject" or s.stat != "minutes"
                for s in request.steps
            )
        ):
            raise UnsupportedOperation(
                "Filter season lineups by team, members and unit minutes only."
            )
        if not (
            (request.metric in RATINGS | {"ts_pct"} and request.calculation == "rate")
            or (request.metric == "minutes" and request.calculation == "total")
        ):
            raise UnsupportedOperation("Choose lineup minutes or a published lineup rate.")
        return
    allowed = {
        "player",
        "team",
        "venue",
        "opponent",
        "game",
        "month",
        "outcome",
        "season",
        "decade",
    }
    if request.named_sample:
        allowed.add("role")
    if request.basis == "shots":
        allowed.add("passer")
    keys = request.sample_keys if request.named_sample else set(request.groups)
    if keys - allowed:
        raise UnsupportedOperation("Use game, subject, venue, opponent, outcome or date groups.")
    if not request.game_ids:
        raise UnsupportedOperation("Select explicit game IDs with event or rotation evidence.")
    if any(
        isinstance(s, Presence)
        or isinstance(s, Context)
        and not (
            request.named_sample
            and s.field == "role"
            and request.subject == "player"
            and s.side == "team"
        )
        for s in conditions
    ):
        raise UnsupportedOperation("Use only event or interval measurements with this source.")
    if request.basis in {"clutch", "shots"}:
        metrics = action_metrics(request)
        if (
            request.metric not in metrics
            or any(
                isinstance(step, Threshold)
                and (step.owner != "subject" or step.stat not in metrics)
                for step in conditions
            )
            or request.calculation
            not in {
                "games",
                "count",
                "rate",
                "average",
                "high",
                "low",
                "total",
                "distinct_games",
                "distinct_players",
                "team_games",
                "record",
                "wins",
                "losses",
            }
        ):
            if linked_makes(request):
                raise PasserEvidenceError
            raise UnsupportedOperation(
                "Use field goals and field goal points for shot samples."
                if request.basis == "shots"
                else "Use credited shots, points, turnovers or events for clutch games."
            )
    elif (
        request.subject != "player"
        or request.metric not in ROTATION
        or request.calculation not in {"total", "average", "games"}
        or "player" not in request.groups
        or request.min_attempts
        or any(isinstance(s, Threshold) for s in conditions)
    ):
        raise UnsupportedOperation("Compare matched on/off minutes or differentials by player.")


def _clock_slices(first, other, *, together):
    """Partition the first player's verified time. Zero-length shifts add no time."""
    changes = {}
    for flag, spans in ((1, first), (2, other)):
        for start, end in spans:
            changes[start] = changes.get(start, 0) + flag
            changes[end] = changes.get(end, 0) - flag
    wanted = 3 if together else 1
    state = previous = 0
    result = []
    for tick in sorted(changes):
        if state == wanted and tick > previous:
            if result and result[-1][1] == previous:
                result[-1] = (result[-1][0], tick)
            else:
                result.append((previous, tick))
        previous = tick
        state += changes[tick]
    return result


def _elapsed(ticks):
    minutes, seconds = divmod(ticks, 600)
    return f"{minutes}:{seconds // 10:02}.{seconds % 10}"


def _teammate_minutes(request, intervals, games, keys):
    first, other = request.player_ids
    on = intervals[intervals.presence_state.eq("on")]
    pairs = on[on.player_id.eq(first)].merge(
        on[on.player_id.eq(other)],
        on=["game_id", "team_id"],
        suffixes=("", "_other"),
        validate="one_to_one",
    )
    if len(pairs) != len(request.game_ids):
        raise CoverageGap("Both players must have verified rotations as teammates in every game.")
    together = request.court_minutes == "together"
    spans = [
        _clock_slices(a, b, together=together)
        for a, b in zip(pairs._spans, pairs._spans_other, strict=True)
    ]
    # The individual scoring differentials are not valid for a partial shift.
    clocks = pairs[keys].assign(
        presence_state=request.court_minutes,
        minutes=[sum(b - a for a, b in ranges) / 600 for ranges in spans],
        clock_ranges=[
            ", ".join(f"{_elapsed(a)}–{_elapsed(b)}" for a, b in ranges) or "No interval"
            for ranges in spans
        ],
    )
    derived = games.merge(clocks, on=keys, validate="one_to_one")
    if len(derived) != len(pairs):
        raise CoverageGap("Missing games for these rotations.")
    relation = "with" if together else "without"
    return derived, Note(
        "shared_intervals",
        f"{pairs.player_name.iloc[0]} on the court {relation} {pairs.player_name_other.iloc[0]}. "
        "Only verified rotation intervals count. Ranges use elapsed game time, including overtime. "
        "Each matched game counts once, even with zero qualifying minutes.",
        key=request.court_minutes,
        count=len(pairs),
    )


def court_rows(request, rows, *, detail=False):
    """Replace the entire statistical basis. Preserve final outcome and identities only."""
    games = rows[rows.game_id.isin(request.game_ids)]
    if set(games.game_id) != set(request.game_ids):
        raise CoverageGap("Missing games for this court sample")
    keys = ["game_id", "team_id"]
    labels = LABELS.copy()
    if request.subject == "player":
        keys.append("player_id")
        labels.extend(["player_id", "player_name"])
    try:
        if request.basis in {"clutch", "shots"}:
            if "role" in games:
                labels.append("role")
            events = action_rows(
                games,
                basis=request.basis,
                shots=getattr(request, "shots", None),
                by_passer="passer" in request.groups,
                detail=detail,
            )
            derived = games[labels].merge(events, on=keys, validate="one_to_many")
            if len(derived) != len(events):
                raise ValueError("Missing game or subject for event credits")
            if request.basis == "clutch":
                explanation = "Only credited clutch actions count. "
                if request.named_sample:
                    explanation += "Turnovers exclude team-only violations. "
            else:
                explanation = (
                    "Only matching field goal attempts count. Points exclude free throws. "
                )
                if linked_makes(request):
                    explanation = (
                        "Only makes with the selected credited assists count. "
                        "Misses have no credited passer. "
                    )
            if request.basis == "clutch" or request.shots and request.shots.clutch:
                explanation += (
                    "Q4 and overtime, 5:00 or less, within five points before the action. "
                )
            return derived, Note(
                "clutch_credits" if request.basis == "clutch" else "shot_credits",
                f"Checked {games.game_id.nunique()} games. {explanation}"
                f"{derived.game_id.nunique()} games with qualifying actions before game filters. "
                "Wins and losses are final outcomes. "
                "A game counts only for subjects with a matching action.",
                count=len(request.game_ids),
            )
        intervals = on_off(
            request.season,
            request.season_type,
            request.game_ids,
            include_spans=bool(request.court_minutes),
        )
        if request.court_minutes:
            return _teammate_minutes(request, intervals, games[labels], keys)
        stats = [*keys, "presence_state", "minutes", "plus_minus"]
        derived = games[labels].merge(intervals[stats], on=keys, validate="one_to_many")
        if (
            len(derived) != len(games) * 2
            or not derived.groupby(keys).presence_state.nunique().eq(2).all()
        ):
            raise ValueError("Unpaired rotation measurements")
        return derived, Note(
            "matched_intervals",
            "On and off use matched NBA rotation intervals from the same games. "
            "Plus/minus is the team scoring differential in those intervals.",
            count=len(request.game_ids),
        )
    except QueryWorkExpired:
        raise
    except ActionLimit as exc:
        raise UnsupportedOperation(str(exc)) from exc
    except (ValueError, TypeError, KeyError, OSError) as exc:
        source = {"shots": "shot and credit", "clutch": "play-by-play"}.get(
            request.basis, "on/off rotation"
        )
        raise CoverageGap(
            f"Verified {source} coverage is missing for one or more requested games."
        ) from exc


def _unit_sample(units):
    players = {p for ids in units.player_ids for p in ids.split("|")}
    minutes = float(units.minutes.sum())
    return Sample(
        len(units),
        len(players),
        None,
        None,
        None,
        None,
        totals={"minutes": minutes},
        teams=units.team_id.nunique(),
    )


def lineup_rows(request, part):
    try:
        units = lineups(request.season, request.season_type)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise CoverageGap(
            "No verified five-player lineup data for that season and competition."
        ) from exc
    if request.team_ids:
        units = units[units.team_id.isin(request.team_ids)]
    if request.player_ids:
        members = set(map(str, request.player_ids))
        units = units[
            units.player_ids.map(lambda ids: members.issubset(ids.split("|"))).astype(bool)
        ]
    for step in request.steps:
        if any(v is not None and v < 10 for v in (step.min_value, step.max_value)):
            raise UnsupportedOperation("This source begins at ten lineup minutes.")
        units = units[threshold(units, step)]
    teams = part.rows.drop_duplicates("team_id").set_index("team_id").team_name
    selected = []
    for unit in units.sort_values(["team_id", "lineup_id"]).itertuples():
        value = float(getattr(unit, request.metric))
        if not pd.notna(value):
            raise CoverageGap("Missing lineup measure")
        sample = Sample(
            1,
            5,
            unit.minutes if request.metric == "minutes" else None,
            value if request.metric != "minutes" else None,
            None,
            None,
            teams=1,
            totals={"minutes": unit.minutes},
        )
        selected.append(
            PlayerRow(
                None,
                None,
                None,
                sample,
                (),
                value,
                team_id=unit.team_id,
                team_name=teams.loc[unit.team_id],
                group={"lineup": unit.lineup_id, "team": unit.team_id},
                team_abbrs=(unit.team_abbr,),
                club=club(unit.team_id, unit.team_abbr, request.season, request.season),
                label=unit.team_abbr + " · " + unit.lineup_name,
                answer_value=value,
            )
        )
    return (
        selected,
        _unit_sample(units),
        Note(
            "season_lineups",
            "NBA LeagueLineupViz season figures for five-player units with at least 10 minutes. "
            "The source contains no individual game logs.",
        ),
    )
