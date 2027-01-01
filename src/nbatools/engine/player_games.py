"""Select once, qualify, group, aggregate and rank before limiting a view."""

from dataclasses import dataclass, field, replace
from itertools import groupby
from operator import attrgetter

import numpy as np
import pandas as pd

from nbatools.data.basketball import (
    CALENDAR,
    POPULATION,
    QUALITY,
    SERIES,
    attach,
    franchise_population,
)
from nbatools.data.box_index import prefetch_seasons
from nbatools.data.clubs import named_club, sample_clubs, single_club
from nbatools.data.data_source import data_generation_context, data_source_cache_key
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.participation.membership import MembershipEvidence
from nbatools.data.period_samples import PeriodCache, PeriodLimit, period_rows
from nbatools.data.player_games import (
    CoverageGap,
    PlayerSeason,
    load_player_season,
    team_rows,
)
from nbatools.data.ratings import (
    POSSESSION_BASIS,
    RATINGS,
    attach_game_clocks,
    precise_player_clocks,
    ratings,
)
from nbatools.data.seasons import int_to_season
from nbatools.deadlines import remaining_query_work
from nbatools.engine.analysis import AnalysisRequest
from nbatools.engine.court import court_rows, lineup_rows, validate_basis
from nbatools.engine.groups import Batch, can_batch
from nbatools.engine.models import (
    Context,
    MissingGroup,
    PlayerGameRequest,
    PlayerGameResult,
    PlayerRow,
    Presence,
    Teams,
    Threshold,
    walk_conditions,
)
from nbatools.engine.qualification import GROUP_FIELDS, eligible_rows
from nbatools.engine.selection import CLOCK_RATES, Selection, UnsupportedOperation, missing_clock
from nbatools.engine.sequences import nonoverlapping, sequence_batch
from nbatools.engine.summary import (
    INDEPENDENT,
    WIN_CONTEXT,
    drill_games,
    drought,
    log_credit,
    log_summary,
    number,
    prepare,
    result_value,
    sample,
    selected_fixtures,
    selected_performance,
)
from nbatools.engine.support import explain
from nbatools.notes import Note, missing_boxes
from nbatools.statistics.aggregate_metrics import METRIC_DESCRIPTORS
from nbatools.statistics.player_advanced_metrics import ADVANCED_INPUTS

LABEL_FIELDS = {
    "player": "player_name",
    "passer": "passer_name",
    "team": "team_abbr",
    "opponent": "opponent_team_abbr",
}


def _project(rows, request, conditions, extra_fields=(), *, needs_minutes=False):
    """Do not carry a league's paired boxes into a career query for a single stat."""
    fields = {
        "team_id",
        "team_name",
        "team_abbr",
        "team_pts",
        "opp_pts",
        *ADVANCED_INPUTS.get(request.metric, ()),
        *extra_fields,
    }
    for step in conditions:
        if isinstance(step, Context):
            fields.add("opp_" + (step.value if step.field == "situation" else step.field))
        if isinstance(step, Threshold):
            fields.update(ADVANCED_INPUTS.get(step.stat, ()))
            if step.stat in RATINGS:
                fields.add("opp_possessions")
        if isinstance(step, Threshold) and step.owner != "subject":
            prefix = "opp_" if step.owner == "opponent" else "team_"
            fields.add(prefix + step.stat)
            if step.stat.endswith("_pct") or step.stat == "fta_rate":
                fields.update(
                    prefix + k for k in ("pts", "fga", "fgm", "fta", "ftm", "fg3m", "fg3a")
                )
    unused = {"is_home", "is_away", "reported_minutes", "opponent_team_name"}
    if not needs_minutes and not any(
        isinstance(s, Threshold) and s.stat == "minutes" for s in conditions
    ):
        unused.add("minutes_resolution")
        if (
            "minutes" not in fields
            and request.metric not in CLOCK_RATES | {"minutes"}
            and not any(isinstance(s, Threshold) and s.stat in CLOCK_RATES for s in conditions)
        ):
            unused.add("exact_minutes")
    result = rows.drop(
        columns=[
            k for k in rows if k in unused or (k.startswith(("team_", "opp_")) and k not in fields)
        ]
    )
    return result


def _compact(rows):
    """Release wide box blocks before holding several decades of data in memory."""
    casts = {}
    for col in rows.select_dtypes(include="int64"):
        # Preserve nullable service years and any other partially observed
        # integer column. Missing evidence must survive until selection.
        if rows.empty or rows[col].hasnans:
            continue
        target = "int32" if col.endswith("_id") else "int16"
        bounds = np.iinfo(target)
        if rows[col].min() >= bounds.min and rows[col].max() <= bounds.max:
            casts[col] = target
    for col in rows.select_dtypes(include=["object", "string"]):
        casts[col] = "category"
    return rows.astype(casts)


def _combine(parts):
    if len(parts) == 1:
        return parts[0]
    # Concatenate recurring labels as integer codes. The sorted common
    # dictionary preserves deterministic ties across seasons and renames.
    for k in parts[0].select_dtypes(include="category"):
        if not all(
            k in table and isinstance(table[k].dtype, pd.CategoricalDtype) for table in parts
        ):
            continue
        labels = sorted({v for table in parts for v in table[k].cat.categories})
        for table in parts:
            table[k] = table[k].cat.set_categories(labels)
    joined = pd.concat(parts, ignore_index=True)
    parts.clear()
    return joined


@dataclass
class GameSource:
    season: PlayerSeason
    players: pd.DataFrame
    history: MembershipEvidence
    notes: tuple[str, ...]
    identities: dict = field(default_factory=dict)


def read_games(
    request: AnalysisRequest,
    fields: set[str],
    *,
    period_cache=None,
    action_detail=False,
    display_subject: tuple[str, int] | None = None,
) -> GameSource:
    """Read the same verified game evidence for a named sample."""
    if (
        request.subject == "player"
        and request.player_ids
        and request.end_season
        and int(request.end_season[:4]) - int(request.season[:4]) >= 8
        and request.basis == "game"
        and not (request.period or request.steps or request.split_by_player or action_detail)
    ):
        # A long scan evicts earlier seasons from the bounded frame cache
        # before a drill or second page can reuse them. Keep only the named
        # rows from the same verified read, never a result or a rank. Presence
        # tests need separate full-season membership evidence and stay outside.
        def history():
            source = _execute(request, source_fields=fields, retain_seasons=False)
            part = source.season
            rows = part.rows
            rows.attrs["history"] = (
                part.generation,
                part.cutoff,
                part.ongoing,
                part.clock_note,
                source.notes,
                source.identities,
            )
            return rows

        with data_generation_context():
            key = (
                "player-history",
                data_source_cache_key(),
                request.model_dump_json(),
                tuple(sorted(fields)),
            )
            rows = FRAME_CACHE.get_or_load(key, history).copy()
            generation, cutoff, ongoing, note, notes, identities = rows.attrs.pop("history")
            part = PlayerSeason(generation, cutoff, rows, ongoing, note)
            return GameSource(part, rows, MembershipEvidence(set()), notes, identities)
    return _execute(
        request,
        source_fields=fields,
        period_cache=period_cache,
        action_detail=action_detail,
        display_subject=display_subject,
    )


def execute(
    request: PlayerGameRequest,
    *,
    drill: int | None = None,
    game_slice: slice | None = None,
    group_slice: slice | None = None,
) -> PlayerGameResult:
    return _execute(request, drill=drill, game_slice=game_slice, group_slice=group_slice)


def _execute(
    request,
    *,
    drill=None,
    game_slice=None,
    group_slice=None,
    source_fields=None,
    period_cache=None,
    action_detail=False,
    retain_seasons=True,
    display_subject=None,
):
    """Read only the pinned generation across the entire calculation."""
    with data_generation_context():
        start = int(request.season[:4])
        end = int((request.end_season or request.season)[:4])
        parts = []
        witnesses = []
        schedules = []
        conditions = list(walk_conditions(request.steps, include_players=True))
        validate_basis(request, conditions, drill)
        people = {step.player_id for step in conditions if isinstance(step, Presence)}
        history = MembershipEvidence(
            {s.player_id for s in conditions if isinstance(s, Presence) and s.state == "missed"}
        )
        if request.split_by_player:
            people.add(request.split_by_player)
        fields = {request.calculation, *request.groups, *(source_fields or ())}
        credit = log_credit(request)
        # Keep log rates on the same turnover basis as an explicit aggregate.
        if request.calculation not in INDEPENDENT:
            fields.add(request.metric)
        if isinstance(request, AnalysisRequest):
            from nbatools.statistics.stat_lines import MEASURES

            fields.update(request.sample_keys)
            fields.update(k for col in request.analysis.measures for k in MEASURES[col].inputs)
        # The qualification clock must not depend on which column is first.
        # Capture the sample inputs before adding other owners' conditions.
        needs_minutes = "minutes" in fields
        if request.subject == "team":
            subject_fields = fields.union(
                s.field if isinstance(s, Context) else s.stat
                for s in walk_conditions(request.steps)
                if isinstance(s, (Context, Threshold))
            )
            if subject_fields & (POPULATION | {"role"}):
                raise UnsupportedOperation("Player attributes require a player sample.")
        fields.update(s.stat for s in conditions if isinstance(s, Threshold))
        fields.update(s.field for s in conditions if isinstance(s, Context))
        game_possessions = (
            request.metric in RATINGS
            and request.calculation in ("high", "low")
            or any(isinstance(s, Threshold) and s.stat in RATINGS for s in conditions)
        )
        clock_fields = CLOCK_RATES | {"minutes"}
        player_clock = request.basis == "game" and (
            request.subject == "player"
            and (
                needs_minutes
                or request.calculation not in INDEPENDENT
                and request.metric in clock_fields
                or any(
                    isinstance(s, Threshold) and s.stat in clock_fields and s.owner == "subject"
                    for s in conditions
                )
            )
            or any(
                isinstance(c, Threshold) and c.stat in clock_fields
                for s in conditions
                if isinstance(s, Presence)
                for c in s.conditions
            )
        )
        team_clock = bool(
            game_possessions
            or fields & CLOCK_RATES
            or (request.subject == "team" and ("minutes" in fields or fields & RATINGS))
            or any(
                isinstance(s, Threshold) and s.stat == "minutes" and s.owner != "subject"
                for s in conditions
            )
        )
        log_clock = request.subject == "player" and credit in CLOCK_RATES
        notes = []
        if "usg_pct" in fields or credit == "usg_pct":
            notes.append(
                Note(
                    "usage_basis",
                    "Estimated usage uses player and team FGA + 0.44 × FTA + "
                    "TOV and minutes played.",
                )
            )
        explain_turnovers = (
            (
                request.subject == "team"
                and ("tov" in fields or request.calculation == "games" or drill is not None)
                or "usg_pct" in fields
                or credit == "usg_pct"
                or any(
                    isinstance(s, Threshold)
                    and s.stat == "tov"
                    and (s.owner != "subject" or request.subject == "team")
                    for s in conditions
                )
            )
            and request.basis == "game"
            and not request.period
        )
        if request.period:
            if period_cache is None:
                period_cache = PeriodCache()
            fields.add("overtimes")
            if people or fields & RATINGS or request.sequence:
                raise UnsupportedOperation(
                    "Separate period boxes from full-game presence, ratings and runs."
                )
            notes.append(
                Note(
                    "period_basis",
                    "Box stats and margin use the period. Wins, losses and "
                    "roles use the full game.",
                )
            )
            if request.subject == "player":
                notes.append(
                    Note(
                        "period_activity",
                        "Only periods with time or credited activity count. At 0:00 with a credit, "
                        "time played is unknown. Shared minutes require separate evidence.",
                    )
                )
            credits = set(fields)
            if request.min_attempts:
                credits.add(request.metric)
            for key in tuple(credits):
                if key in METRIC_DESCRIPTORS:
                    credits.update(METRIC_DESCRIPTORS[key].required_columns)
                credits.update(ADVANCED_INPUTS.get(key, ()))
            side_fields = {k.removeprefix("team_") for k in credits if k.startswith("team_")}
            if request.subject == "team" or any(
                isinstance(s, Threshold) and s.owner != "subject" for s in conditions
            ):
                side_fields.update(credits)
        if request.period == "OT":
            notes.append(
                Note(
                    "extra_periods",
                    "Overtime combines every extra period in a game. Each "
                    "overtime game counts once.",
                )
            )
        elif request.period:
            notes.append(Note("regulation", "Regulation quarters and halves exclude all overtime."))
        missing_teams = set(request.team_ids or ()) | set(request.opponent_ids or ())
        for step in conditions:
            if isinstance(step, Teams):
                missing_teams.update(step.ids)
        requested_teams = missing_teams.copy()
        requested_players = people.union(request.player_ids or ())
        if display_subject:
            kind, identifier = display_subject
            if kind == "player":
                requested_players.add(identifier)
            elif kind == "team":
                requested_teams.add(identifier)
        # A credited passer labels a shot condition, not the population of shooters.
        if request.basis == "shots" and request.shots:
            requested_players.update(request.shots.assisted_by or ())
        player_labels = {}
        team_labels = {}
        population = {}
        postseason_history = (
            request.subject == "team"
            and request.season_type == "Playoffs"
            and request.calculation in {"drought", "appearances", *SERIES}
        )
        if request.calculation == "drought" and (
            not postseason_history
            or request.groups != ("team",)
            or request.start_date
            or request.end_date
            or request.game_ids
            or request.minimum != 1
            or request.split_by_player
        ):
            raise UnsupportedOperation(
                "Use whole playoff seasons and group by franchise for a drought."
            )
        if postseason_history:
            notes.append(
                Note(
                    "nonparticipants",
                    "Playoff history includes active franchises that missed the postseason.",
                )
            )

        missing_games = set(request.game_ids or ())
        fixtures = []
        prefetch_seasons(start, end, request.season_type)
        scan = {} if retain_seasons else {"retain": False}
        for year in range(start, end + 1):
            remaining_query_work()
            part = load_player_season(int_to_season(year), request.season_type, **scan)
            history.add(part)
            if part.clock_note and (
                team_clock
                or player_clock
                or "minutes" in fields
                or "overtimes" in fields
                or request.calculation == "games"
                or drill is not None
            ):
                notes.append(part.clock_note)
            if "team_credited_tov" in part.rows and (
                start != end or source_fields is not None or request.period
            ):
                # Historical team boxes contain only turnovers charged to a
                # player. Align the current slice to that basis before filters.
                for side in ("team_", "opp_"):
                    part.rows[side + "tov"] = part.rows[side + "credited_tov"]
            if explain_turnovers:
                if part.rows.team_tov.isna().any():
                    notes.append(
                        Note(
                            "turnovers_unqualified",
                            f"Team turnovers are unqualified for {int_to_season(year)}.",
                        )
                    )
                elif "team_credited_tov" in part.rows and start == end and source_fields is None:
                    notes.append(
                        Note(
                            "team_turnovers", "NBA TeamGameLogs totals include team-only turnovers."
                        )
                    )
                else:
                    notes.append(
                        Note(
                            "player_turnovers",
                            "Team turnovers include only player credits across this sample.",
                        )
                    )
            rows, scope_notes = attach(
                part.rows,
                int_to_season(year),
                request.season_type,
                fields,
                through=request.end_date,
            )
            notes.extend(scope_notes)
            # Game logs can ask for the same contextual credit as an
            # aggregate. Resolve it against the unfiltered schedule.
            # Required filters above must still fail on missing evidence.
            if (
                credit in CALENDAR | QUALITY
                or (credit == "experience_years" and request.subject == "player")
                or (credit == "series_game" and request.season_type == "Playoffs")
            ) and credit not in rows:
                try:
                    rows, extra = attach(
                        rows.copy(deep=False),
                        int_to_season(year),
                        request.season_type,
                        {credit},
                        through=request.end_date,
                    )
                except CoverageGap:
                    notes.append(
                        Note(
                            "missing_log_credit",
                            "Games with missing context still count as appearances.",
                            key=credit,
                        )
                    )
                else:
                    notes.extend(extra)
            if (player_clock or log_clock) and not part.ongoing and not request.period:
                notes.append(
                    Note(
                        "player_clock",
                        "Historical player minutes use reported box precision "
                        "unless a more precise "
                        "clock is verified. Unverified rounded zeros cannot supply playing time.",
                    )
                )
            if (
                request.basis == "game"
                and not request.period
                and (
                    request.subject == "team"
                    or team_clock
                    or log_clock
                    or (player_clock and part.ongoing)
                )
            ):
                # Every team sample includes box totals. Their clock basis
                # must be independent of whether a log is being inspected.
                rows, basis = attach_game_clocks(
                    rows,
                    int_to_season(year),
                    request.season_type,
                    optional=not team_clock and not player_clock,
                )
                if team_clock or log_clock or request.subject == "team":
                    notes.append(basis)
                if (player_clock or log_clock) and part.ongoing and "elapsed" in rows:
                    rows, verified = precise_player_clocks(rows)
                    if verified:
                        notes.append(
                            Note(
                                "verified_player_clock",
                                "Player minutes use the NBA log clock where both team totals "
                                "match the verified game duration.",
                            )
                        )
                if game_possessions:
                    if "possessions" not in rows:
                        raise CoverageGap(
                            f"{int_to_season(year)} game ratings need possessions and clocks."
                        )
                    notes.append(POSSESSION_BASIS)
            if request.season_type == "Playoffs":
                rows = rows[~rows.game_id.str.startswith("005")]
                if postseason_history or missing_teams - set(rows.team_id.unique()):
                    known = franchise_population(int_to_season(year))
                    population.update(known)
                    missing_teams.difference_update(known)
                    team_labels.update({k: v for k, v in known.items() if k in requested_teams})
            if requested_players:
                for r in (
                    rows[rows.player_id.isin(requested_players)]
                    .drop_duplicates("player_id")
                    .itertuples()
                ):
                    player_labels[r.player_id] = dict(id=r.player_id, name=r.player_name)
            if requested_teams or getattr(request.matchup, "ranking", None):
                identity_rows = (
                    rows if not requested_teams else rows[rows.team_id.isin(requested_teams)]
                )
                for r in identity_rows.drop_duplicates("team_id").itertuples():
                    team_labels[r.team_id] = dict(id=r.team_id, name=r.team_name, abbr=r.team_abbr)
            if missing_teams:
                missing_teams.difference_update(rows.team_id.unique())
            if missing_games:
                fixtures.extend(selected_fixtures(rows, missing_games))
                missing_games.difference_update(rows.game_id.unique())
            if source_fields is not None and "team_clock" in fields:
                schedules.append(
                    rows[["season", "team_id", "game_id", "game_date"]].drop_duplicates()
                )
            if request.period:
                try:
                    rows = period_rows(
                        rows,
                        int_to_season(year),
                        request.season_type,
                        request.period,
                        player=request.subject == "player",
                        cache=period_cache,
                        notes=notes,
                        fields=credits,
                        side_fields=side_fields,
                        player_ids=request.player_ids,
                    )
                except PeriodLimit as exc:
                    raise UnsupportedOperation(str(exc)) from exc
            if request.subject == "team":
                teams = team_rows(rows).drop(columns=[*POPULATION, "role"], errors="ignore")
                if (
                    request.basis == "game"
                    and request.metric in RATINGS
                    and request.calculation in ("rate", "average")
                ):
                    if "possessions" not in teams:
                        teams, basis = ratings(teams, int_to_season(year), request.season_type)
                    else:
                        basis = POSSESSION_BASIS
                    notes.append(basis)
                parts.append(teams)
                if people:
                    witnesses.append(rows[rows.player_id.isin(people)])
            elif request.player_ids and request.basis == "game":
                parts.append(rows[rows.player_id.isin(people.union(request.player_ids))])
            else:
                projection = _project(
                    rows, request, conditions, source_fields or (), needs_minutes=needs_minutes
                )
                parts.append(
                    _compact(projection) if request.period or end - start >= 2 else projection
                )
        if (request.period or request.basis != "game") and set(request.player_ids or ()) - set(
            player_labels
        ):
            raise CoverageGap(missing_boxes("player"))
        if missing_games or missing_teams:
            raise CoverageGap("A team or game ID is outside the selected season and competition.")
        identities = {
            "players": list(player_labels.values()),
            "teams": list(team_labels.values()),
        }
        if fixtures:
            identities["games"] = fixtures
        if request.basis == "lineup":
            units, summary, credit = lineup_rows(request, part)
            if request.rank:
                units = _rank(units, request.rank == "desc")
            pool = len(units)
            if request.include_ties:
                units = [u for u in units if u.rank is not None and u.rank <= request.limit]
            return PlayerGameResult(
                request,
                part.generation,
                part.cutoff,
                summary,
                summary,
                len(units),
                tuple(
                    (units if request.include_ties else units[: request.limit])[
                        group_slice or slice(None)
                    ]
                ),
                (credit,),
                identities=identities,
                qualified_group_count=pool if request.include_ties else None,
            )
        combined = _combine(parts)
        if request.basis != "game":
            combined, credit = court_rows(request, combined, detail=action_detail)
            notes.append(credit)
        if schedules:
            schedule = pd.concat(schedules, ignore_index=True).sort_values(["game_date", "game_id"])
            if request.start_date:
                schedule = schedule[schedule.game_date >= pd.Timestamp(request.start_date)]
            if request.end_date:
                schedule = schedule[schedule.game_date <= pd.Timestamp(request.end_date)]
            clock = schedule.groupby("team_id", observed=True)
            schedule["_team_turn"] = clock.cumcount()
            schedule["_team_first"] = 0
            schedule["_team_last"] = clock.game_id.transform("size") - 1
            seasons = schedule.groupby(["team_id", "season"], observed=True)
            for name, op in (("_season_first", "min"), ("_season_last", "max")):
                schedule[name] = seasons["_team_turn"].transform(op)
            combined = combined.merge(
                schedule.drop(columns=["season", "game_date"]),
                on=["team_id", "game_id"],
                how="left",
                validate="many_to_one",
            )
        source = pd.concat(witnesses, ignore_index=True) if witnesses else combined
        if source_fields is not None:
            return GameSource(
                replace(part, rows=combined),
                source,
                history,
                tuple(dict.fromkeys(notes)),
                identities,
            )
        result = _evaluate(
            request,
            replace(part, rows=combined),
            drill=drill,
            game_slice=game_slice,
            group_slice=group_slice,
            players=source,
            history=history,
            population=population if postseason_history else None,
        )
        return replace(
            result,
            notes=tuple(dict.fromkeys([*notes, *result.notes])),
            identities=identities,
        )


def _rank(rows: list[PlayerRow], descending: bool) -> list[PlayerRow]:
    ordered = sorted(
        [r for r in rows if r.value is not None], key=attrgetter("value"), reverse=descending
    )
    ranked = []
    for _, tied in groupby(ordered, key=attrgetter("value")):
        peers = list(tied)
        rank = len(ranked) + 1
        ranked.extend(replace(row, rank=rank, tied=len(peers)) for row in peers)
    return ranked + [r for r in rows if r.value is None]


def _dimensions(request, rows, unresolved=None):
    dimensions = (*request.groups, "presence") if request.split_by_player else request.groups
    if request.basis == "on_off":
        dimensions = (*dimensions, "presence_state")
    needed = request.sample_keys if isinstance(request, AnalysisRequest) else request.groups
    # A possible appearance must land in the same qualification and
    # summary buckets as it would after verification.
    for frame in (rows, unresolved):
        if frame is None:
            continue
        if "month" in needed:
            frame["month"] = frame.game_date.dt.strftime("%Y-%m")
        if "decade" in needed:
            frame["decade"] = frame.season.str[:3] + "0s"
    fields = {k: GROUP_FIELDS.get(k, k) for k in dimensions}
    if request.sequence and request.sequence != "run_count":
        fields["window" if request.sequence == "rolling" else "run"] = "game_id"
    return fields


def _labels(dims, group):
    first = group.iloc[0]
    return {k: number(first[c]) for k, c in dims.items()}


def _groups(request, rows):
    if rows.empty:
        return
    dims = _dimensions(request, rows)
    if request.sequence:
        groups = sequence_batch(request, rows)
        if len(groups.starts) > 3000:
            raise UnsupportedOperation("Narrow this rolling rating or series sample.")
        for idx in range(len(groups.starts)):
            group = rows.iloc[groups.positions(idx)]
            labels = _labels(dims, group)
            if groups.run_counts is not None:
                labels["runs"] = int(groups.run_counts[idx])
            yield labels, group
        return
    if not dims:
        yield {}, rows
        return
    keys = list(dims.values())
    grouped = rows.groupby(keys, dropna=False, observed=True)
    if grouped.ngroups > 5000:
        raise UnsupportedOperation("Too many groups. Narrow the subjects, dates or grouping.")
    for _, group in grouped:
        remaining_query_work()
        yield _labels(dims, group), group


def _row(request, dimensions, group, game_slice):
    first = group.iloc[0]
    summary = sample(group, request.metric)
    label = " · ".join(
        str(first[LABEL_FIELDS[k]]) if k in LABEL_FIELDS else str(value)
        for k, value in dimensions.items()
        if k not in ("window", "run", "runs")
    )
    value = result_value(request, group, summary, game_slice)
    if request.metric in RATINGS and request.calculation not in INDEPENDENT and value is None:
        raise CoverageGap(
            "Only full-season ratings are verified here. Filtered ratings and pace need "
            "matching game possessions and clocks."
        )
    if request.sequence == "run_count":
        value = dimensions["runs"]
    return PlayerRow(
        player_id=dimensions.get("player"),
        player_name=first.player_name if "player" in dimensions else None,
        team_id=dimensions.get("team"),
        team_name=first.team_name if "team" in dimensions else None,
        venue=dimensions.get("venue"),
        group=dimensions,
        label=label or "All matches",
        club=single_club(group),
        log_metric=log_summary(request, group, summary),
        performance=selected_performance(request, dimensions, group, value, first),
        team_abbrs=tuple(group.team_abbr.unique()) if "team_abbr" in group else (),
        sample=summary,
        game_ids=tuple(group.game_id),
        value=value,
        answer_value=None if isinstance(value, tuple) else value,
    )


def _measurable(request, rows, selection):
    """Keep an unmeasurable appearance in its actual place in the ordered window."""
    if request.calculation in INDEPENDENT or request.basis != "game":
        return rows
    metric = request.metric
    if metric in WIN_CONTEXT and request.calculation == "average":
        selection.note(
            Note(
                "equal_games", "Each matching team game contributes one win percentage to the mean."
            )
        )
    if metric in CLOCK_RATES | {"minutes", "overtimes"}:
        missing = rows.overtimes.isna() if metric == "overtimes" else missing_clock(rows)
        reason = "without verified playing time or game duration."
    elif metric in {"rest", "rest_advantage", "experience_years", "pregame_pct"}:
        missing = rows[metric].isna()
        reason = {
            "rest": "without an earlier team game in this competition to establish rest.",
            "rest_advantage": "without earlier games for both sides to compare rest.",
            "experience_years": "without verified NBA service years for that season.",
            "pregame_pct": "without a prior record in this competition.",
        }[metric]
    else:
        return rows
    if not missing.any():
        return rows
    # The pregame fraction is undefined for a 0–0 record. Missing evidence
    # about service, clocks or rest can change the answer and must be flagged.
    if metric != "pregame_pct":
        selection.uncertain = True
    # A mean of pregame records omits a team's first game. Attribute
    # omissions before grouping to the explicitly named subjects only.
    # A page, drill or shared team game cannot reconstruct this later.
    by_subject = None
    if metric == "pregame_pct" and request.groups == (request.subject,):
        ids = request.player_ids if request.subject == "player" else request.team_ids
        if ids and 1 < len(set(ids)) == len(ids) <= 4:
            skipped = rows.loc[missing, request.subject + "_id"]
            if skipped.isin(ids).all():
                counts = skipped.value_counts()
                by_subject = tuple((i, int(counts.get(i, 0))) for i in sorted(ids))
    selection.exclude(
        int(missing.sum()),
        reason,
        by_subject=by_subject,
        code="excluded_clock"
        if metric in CLOCK_RATES | {"minutes", "overtimes"}
        else "excluded_context",
    )
    return rows[~missing].copy(deep=False)


def start_selection(request, season, players, history):
    selection = Selection(players if players is not None else season.rows, history=history)
    if season.ongoing and request.end_date and request.end_date > season.cutoff:
        selection.uncertain = True
        selection.note(
            Note(
                "only_finals",
                f"Only finals through {season.cutoff} are included.",
                key=season.cutoff,
            )
        )
    if season.ongoing and request.start_date and request.start_date > season.cutoff:
        raise CoverageGap(
            f"The latest verified final is {season.cutoff}. Later games have no coverage yet."
        )
    return selection


def _evaluate(
    request: PlayerGameRequest,
    season: PlayerSeason,
    *,
    drill: int | None = None,
    game_slice: slice | None = None,
    group_slice: slice | None = None,
    players: pd.DataFrame | None = None,
    history: MembershipEvidence | None = None,
    population: dict | None = None,
) -> PlayerGameResult:
    if request.matchup:
        from nbatools.engine.matchups import paired_result

        return paired_result(request, season, drill, game_slice, group_slice)
    selection = start_selection(request, season, players, history)

    from nbatools.engine.stat_lines import event_ranks, legacy_ranking, summarize

    legacy = not isinstance(request, AnalysisRequest)
    if legacy and request.period:
        from nbatools.engine.study.period_result import period_result

        result = period_result(request, season, selection, drill, game_slice, group_slice)
        if result is not None:
            return result
    plan = legacy_ranking(request) if legacy else request.analysis
    matched = selection.select(request, season.rows, track_windows=plan is not None)
    # The established single-measure path needs no proof for a fully
    # verified sample and can page more groups than a v1 stat line.
    if legacy and (selection.unresolved is None or selection.uncertain or len(matched) > 1_000_000):
        plan = None
    if plan is not None:
        dims = _dimensions(request, matched, selection.unresolved)
        if legacy and len(matched) + len(selection.unresolved) > 100_000 and len(dims) > 1:
            fields = list(dims.values())
            if (
                len(pd.concat([matched[fields], selection.unresolved[fields]]).drop_duplicates())
                > 100_000
            ):
                plan = None
    if plan is not None:
        if legacy:
            prepare(request, matched)
        return summarize(
            request,
            plan,
            season,
            selection,
            matched,
            dims,
            drill=drill,
            group_slice=group_slice,
            game_slice=game_slice,
        )
    additions_only = (
        legacy
        and not selection.uncertain
        and selection.unresolved is not None
        and len(selection.unresolved) == selection.excluded
    )
    if selection.unresolved is not None:
        selection.legacy_uncertainty(request, matched)
    matched = _measurable(request, matched, selection)
    prepare(request, matched)
    qualified = eligible_rows(request, matched, selection)
    rows, group_count, qualified, pool_size = _materialize(
        request, qualified, population, drill, game_slice, group_slice
    )
    if additions_only:
        rows = event_ranks(request, rows, matched, selection.unresolved)
    if selection.uncertain or selection.unresolved is not None:
        # Do not present the verified subtotal's uniform as definitive
        # for a participant whose selected appearances may change.
        key = request.subject + "_id"
        affected = (
            set(selection.unresolved[key])
            if selection.unresolved is not None and key in selection.unresolved
            else None
        )
        rows = [
            replace(r, club=None)
            if affected is None
            or r.group.get(request.subject) is None
            or r.group[request.subject] in affected
            else r
            for r in rows
        ]
    if drill is not None or request.calculation == "games":
        rows = explain(request, rows, qualified, selection.players)
    if request.sequence:
        selection.note(
            Note(
                "unique_appearances",
                "Qualified totals count each appearance in the selected runs or windows once.",
            )
        )
        if request.min_attempts:
            selection.note(
                Note(
                    "sequence_minimum",
                    "The shot attempt minimum applies to each run or window before ranking.",
                )
            )
    if request.rank and selection.uncertain:
        selection.note(
            Note(
                "provisional_order",
                "Positions are provisional and use verified games only. "
                "Missing games could change the order.",
            )
        )
    all_sample = sample(matched, request.metric)
    return PlayerGameResult(
        request,
        season.generation,
        season.cutoff,
        all_sample,
        all_sample if matched is qualified else sample(qualified, request.metric),
        group_count,
        tuple(rows),
        tuple(selection.notes),
        selection.excluded,
        not selection.uncertain,
        context_only=bool(selection.no_roster and matched.empty),
        qualified_group_count=pool_size if request.include_ties else None,
        selection_count=selection.selection_count,
        sample_clubs=sample_clubs(request, qualified)
        if not selection.uncertain and selection.unresolved is None
        else None,
        group_club=named_club(request, qualified, group_count)
        if not selection.uncertain and selection.unresolved is None
        else None,
    )


def _materialize(request, qualified, population, drill, game_slice, group_slice):
    if not qualified.empty and can_batch(request, qualified):
        dims = _dimensions(request, qualified)
        groups = (
            sequence_batch(request, qualified)
            if request.sequence
            else Batch.grouped(qualified, list(dims.values()))
        )
        result = []
        count, entries, coverage, pool_size = groups.select(request, qualified, group_slice, drill)
        for idx, rank, tied in entries:
            remaining_query_work()
            group = qualified.iloc[groups.positions(idx)]
            labels = _labels(dims, group)
            if groups.run_counts is not None:
                labels["runs"] = int(groups.run_counts[idx])
            row = _row(request, labels, group, game_slice)
            if drill is not None:
                row = replace(row, value=drill_games(request, group, game_slice))
            result.append(replace(row, rank=rank, tied=tied))
        return result, count, coverage, pool_size
    rows = []
    indices = {}
    for dimensions, group in _groups(request, qualified):
        row = _row(request, dimensions, group, game_slice)
        rows.append(row)
        if drill is not None or request.sequence:
            indices[tuple(dimensions.values())] = group.index
    # A team with no playoff appearances has a real zero and a measurable
    # drought. Do not invent games for these rows or include them in totals.
    if (
        population
        and request.groups == ("team",)
        and request.minimum == 1
        and not request.split_by_player
        and not request.min_attempts
    ):
        missing = set(request.team_ids or population) - {r.team_id for r in rows}
        empty = qualified.iloc[:0]
        for team in sorted(missing):
            info = population[team]
            value = 0
            if request.calculation == "drought":
                value = drought(request, team, [])["longest_drought"]
            rows.append(
                PlayerRow(
                    None,
                    None,
                    None,
                    sample(empty, request.metric),
                    (),
                    value,
                    team_id=team,
                    team_name=info["name"],
                    group={"team": team},
                    label=info["abbr"],
                    answer_value=value,
                )
            )
            if drill is not None:
                indices[(team,)] = empty.index
    if request.rank:
        rows = _rank(rows, request.rank == "desc")
    elif request.player_ids and "player" in request.groups:
        rows.sort(key=lambda r: request.player_ids.index(r.player_id))
    elif request.team_ids and "team" in request.groups:
        rows.sort(key=lambda r: request.team_ids.index(r.team_id))
    if request.sequence == "rolling" and not request.overlap:
        rows = _rank(nonoverlapping(rows), request.rank == "desc")
    coverage = qualified
    if request.sequence and rows:
        used = set().union(*(indices[tuple(row.group.values())] for row in rows))
        coverage = qualified[qualified.index.isin(used)]
    elif request.sequence:
        coverage = qualified.iloc[:0]
    pool_size = group_count = len(rows)
    if request.include_ties:
        rows = [r for r in rows if r.rank is not None and r.rank <= request.limit]
        group_count = len(rows)
    elif request.calculation != "games":
        rows = rows[: request.limit]
    if drill is not None:
        if not 0 <= drill < len(rows):
            raise MissingGroup("No such group")
        row = rows[drill]
        part = qualified.loc[indices[tuple(row.group.values())]]
        rows = [replace(row, value=drill_games(request, part, game_slice))]
    elif group_slice is not None:
        rows = rows[group_slice]
    return rows, group_count, coverage, pool_size
