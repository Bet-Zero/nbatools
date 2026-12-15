"""Verified period facts, paired with the full-game identities and final result."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from nbatools.data.data_source import DataSourceError
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.periods import (
    load_player_game_period_stats_for_seasons,
    load_team_game_period_stats_for_seasons,
    validate_windows,
)
from nbatools.data.player_games import BOX, CoverageGap
from nbatools.data.qualified_slices import served_paths
from nbatools.data.schemas import (
    PLAYER_GAME_PERIOD_REQUIRED_COLUMNS,
    TEAM_GAME_PERIOD_REQUIRED_COLUMNS,
    normalize_season_type,
)
from nbatools.data.verified import inventory, verify
from nbatools.deadlines import QueryWorkExpired, remaining_query_work

WINDOWS = {
    "Q1": ("quarter", "1"),
    "Q2": ("quarter", "2"),
    "Q3": ("quarter", "3"),
    "Q4": ("quarter", "4"),
    "H1": ("half", "first"),
    "H2": ("half", "second"),
    "OT": ("overtime", "ot"),
}
FAMILIES = {"quarters": ("Q1", "Q2", "Q3", "Q4"), "halves": ("H1", "H2")}
KEYS = ["game_id", "team_id"]
PLAYER = [*KEYS, "player_id"]
SIDE = [*KEYS, "period"]
CREDITS = [k for k in BOX if k != "minutes"]


@dataclass
class Partition:
    rows: pd.DataFrame
    conflicts: dict[str, pd.DataFrame]
    competition: str


MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_PARTITION_ROWS = 250_000
MAX_PERIOD_ROWS = 300_000


class PeriodLimit(ValueError):
    """A valid request can require more than one bounded worker can hold."""


class PeriodCache(dict):
    """Share small validated partitions within a query. Charge each expansion once."""

    expanded = 0

    def reserve(self, count):
        self.expanded += count
        if self.expanded > MAX_PERIOD_ROWS:
            raise PeriodLimit(
                f"More than {MAX_PERIOD_ROWS:,} period records across samples. "
                "Choose fewer seasons, subjects or periods."
            )

    def __setitem__(self, key, value):
        # Two complete player competitions, with paired team data. The
        # process-wide byte-limited frame cache also holds compact input.
        if key not in self and len(self) >= 4:
            self.pop(next(iter(self)))
        super().__setitem__(key, value)


def _compact_input(path, season, kind, player):
    """Read factual columns in chunks. Never retain display rates or duplicated labels."""
    required = PLAYER_GAME_PERIOD_REQUIRED_COLUMNS if player else TEAM_GAME_PERIOD_REQUIRED_COLUMNS
    header = pd.read_csv(path, nrows=0)
    if set(required) - set(header):
        raise ValueError("Missing required period source fields")
    keys = PLAYER if player else KEYS
    descriptors = ["period_family", "period_value", "source_start_period", "source_end_period"]
    labels = ["season", "season_type", "game_date", "opponent_team_id"]
    columns = [*keys, *labels, *descriptors, *BOX]
    codes = {value: code for code, (_, value) in WINDOWS.items()}
    parts = []
    count = 0
    types = {"game_id": str, "period_value": str, **dict.fromkeys(BOX, float)}
    with pd.read_csv(path, usecols=columns, dtype=types, chunksize=24_000) as source:
        for rows in source:
            remaining_query_work()
            count += len(rows)
            if count > MAX_PARTITION_ROWS:
                raise PeriodLimit("Too many records in a period file. Choose another competition.")
            if not rows.season.eq(season).all() or not rows.season_type.eq(kind).all():
                raise ValueError("Unmatched period scope")
            period = validate_windows(rows, "period boxes").map(codes)
            rows["game_id"] = rows.game_id.str.zfill(10)
            rows["game_date"] = pd.to_datetime(rows.game_date, errors="raise")
            # Narrow only after checking integrality and range. Arithmetic
            # on compact credits uses at least 32 bits and totals use 64.
            counts = rows[CREDITS].to_numpy()
            if (
                np.isfinite(counts).all()
                and (np.abs(counts) <= 32767).all()
                and (counts == counts.round()).all()
            ):
                rows = rows.astype(dict.fromkeys(CREDITS, "int32"))
            parts.append(rows[[*keys, "game_date", "opponent_team_id", *BOX]].assign(period=period))
    frame = pd.concat(parts, ignore_index=True)
    frame["period"] = frame.period.astype("category")
    frame["game_id"] = frame.game_id.astype("category")
    if frame.duplicated(["game_id", "player_id" if player else "team_id", "period"]).any():
        raise ValueError("Duplicate period identity")
    return frame


def _read(season, kind, player):
    from nbatools.data.development_data import selected_snapshot

    name = "player" if player else "team"
    path = f"raw/{name}_game_period_stats/{season}_{normalize_season_type(kind)}.csv"
    item = inventory().get(served_paths().get(path, path))
    if item is None:
        raise CoverageGap(
            f"No {name} period boxes in this generation for {season} {kind}. "
            "Choose a covered season or use full games."
        )
    if item.size_bytes > MAX_FILE_BYTES:
        raise PeriodLimit("This period file exceeds 64 MiB. Choose another competition.")
    source = verify(path)
    if selected_snapshot() is None:
        # Verify even on cache hits. The hash pins both source bytes and
        # logical scope. Final-box reconciliation runs for every request.
        return FRAME_CACHE.get_or_load(
            ("period-credits", path, item.sha256),
            lambda: _compact_input(source, season, kind, player),
        )
    # Development companions have separate qualification requirements.
    load = (
        load_player_game_period_stats_for_seasons
        if player
        else load_team_game_period_stats_for_seasons
    )
    rows = load([season], kind)
    if not rows.season.eq(season).all() or not rows.season_type.eq(kind).all():
        raise ValueError("Unmatched period scope")
    rows["game_id"] = rows.game_id.astype(str).str.zfill(10)
    rows["period"] = (
        rows.period_value.astype(str)
        .str.lower()
        .map({value: code for code, (_, value) in WINDOWS.items()})
    )
    return rows


def _check_counts(rows):
    counts = rows[CREDITS].to_numpy(dtype=float)
    if (
        not np.isfinite(counts).all()
        or np.any(counts != counts.round())
        or rows[[k for k in CREDITS if k != "plus_minus"]].lt(0).any().any()
        or not rows.minutes.ge(0).all()
        or not (
            (rows.fga >= rows.fgm)
            & (rows.fg3a >= rows.fg3m)
            & (rows.fga - rows.fg3a >= rows.fgm - rows.fg3m)
            & (rows.fgm >= rows.fg3m)
            & (rows.fta >= rows.ftm)
            & (rows.reb == rows.oreb + rows.dreb)
            & (rows.pts == 2 * rows.fgm + rows.fg3m + rows.ftm)
        ).all()
    ):
        raise ValueError("Incomplete or inconsistent period counts")


def _partition(season, kind, boxes, player):
    rows = _read(season, kind, player)
    remaining_query_work()
    keys = PLAYER if player else KEYS
    identities = boxes.set_index(keys)
    index = pd.MultiIndex.from_frame(rows[keys])
    positions = identities.index.get_indexer(index)
    if (positions < 0).any() or not (
        (
            identities.game_date.to_numpy()[positions] == pd.to_datetime(rows.game_date).to_numpy()
        ).all()
        and (
            identities.opponent_team_id.to_numpy()[positions] == rows.opponent_team_id.to_numpy()
        ).all()
    ):
        raise ValueError("Period matchup differs from the final box")
    if rows.period.isna().any() or rows.duplicated([*keys, "period"]).any():
        raise ValueError("Invalid period identity")
    _check_counts(rows)
    # All six regulation boxes are present even when a listed player did
    # not play in a particular period. OT is a sparse, combined credit.
    regulation = ~rows.period.eq("OT")
    if not (np.bincount(positions[regulation], minlength=len(boxes)) == 6).all():
        raise ValueError("Incomplete regulation coverage")
    periods = rows.loc[regulation]
    duration = np.where(periods.period.str.startswith("Q"), 12, 24) * (1 if player else 5)
    if periods.minutes.gt(duration).any() or (
        not player and periods.minutes.lt(duration - 0.15).any()
    ):
        raise ValueError("Invalid period duration")
    remaining_query_work()
    # Quarters and halves overlap. Validate each pair, then use one
    # disjoint decomposition including OT to check the final totals.
    frames = {
        code: part.set_index(keys)[list(BOX)].reindex(identities.index)
        for code, part in rows.groupby("period", sort=False, observed=True)
    }
    for half, a, b in (("H1", "Q1", "Q2"), ("H2", "Q3", "Q4")):
        diff = frames[a] + frames[b] - frames[half]
        if diff[CREDITS].ne(0).any().any() or diff.minutes.abs().gt(1 / 60 + 1e-6).any():
            raise ValueError("Overlapping half and quarter credits conflict")
    totals = frames["H1"] + frames["H2"]
    if not player:
        tied = totals.pts.groupby(level="game_id").transform("nunique").eq(1)
    if "OT" in frames:
        totals += frames["OT"].fillna(0)
    if not totals.pts.eq(identities.pts).all():
        raise ValueError("Period scoring differs from final points")
    if player:
        # Full games are commonly rounded to a whole minute. Never use
        # the sum as a replacement clock or add quarters to halves.
        if (totals.minutes - identities.reported_minutes).abs().gt(1).any():
            raise ValueError("Period clocks disagree with listed player minutes")
    else:
        periods = ((identities.minutes - 240) / 25).round()
        extra = frames["OT"].minutes.fillna(0) if "OT" in frames else 0
        if not (
            tied.eq(periods.gt(0))
            & periods.between(0, 10)
            & (periods * 25).eq(extra)
            & periods.groupby(level="game_id").transform("nunique").eq(1)
        ).all():
            raise ValueError("Overtime coverage differs from game duration")
        if "OT" in frames and frames["OT"].minutes.dropna().le(0).any():
            raise ValueError("Unexpected overtime row")
    # A later scorer correction may affect one credit without telling us
    # which period changed. Keep its identity and leave other inputs usable.
    conflicts = {}
    for key in CREDITS:
        bad = totals[key].ne(identities[key]) | identities[key].isna()
        if bad.any():
            conflicts[key] = identities.loc[bad, CREDITS]
    columns = [*keys, "period", *BOX]
    return Partition(rows[columns], conflicts, f"{season} {kind}")


def _match_players(players, teams):
    """Check both sides of every period, including sparse overtime rows."""
    expected = teams.set_index(SIDE)
    observed = players.groupby(SIDE, observed=True)[list(BOX)].sum()
    if not observed.index.difference(expected.index).empty:
        raise ValueError("Unexpected period participants")
    observed = observed.reindex(expected.index)
    fields = [k for k in CREDITS if k != "plus_minus"]
    if (
        not observed[fields].eq(expected[fields]).all().all()
        or (observed.minutes - expected.minutes).abs().gt(0.15).any()
    ):
        raise ValueError("Period credits do not match the team boxes")
    times = players.join(expected.minutes.rename("side_minutes"), on=SIDE)
    if times.minutes.gt((times.side_minutes / 5).round()).any():
        raise ValueError("Player clock exceeds period length")


def _select(partition, keys, periods, notes):
    subset = partition.rows.loc[partition.rows.period.isin(periods)].copy()
    if keys == PLAYER:
        subset = subset[subset[list(BOX)].ne(0).any(axis=1)].copy()
    if notes is not None and partition.conflicts:
        index = pd.MultiIndex.from_frame(subset[keys])
        for credit, affected in partition.conflicts.items():
            subset[credit] = subset[credit].mask(index.isin(affected.index))
        subject = "player" if keys == PLAYER else "team"
        labels = [
            "plus/minus" if k == "plus_minus" else k.upper() for k in sorted(partition.conflicts)
        ]
        notes.append(
            f"Some {partition.competition} {subject} period totals differ from later game "
            f"credits for {', '.join(labels)}. Only affected inputs are withheld."
        )
    return subset


def credit_limits(key):
    return "_least_" + key, "_most_" + key


def _limits(out, partition, player):
    """Bound missing period inputs without allocating a later correction."""
    if not partition.conflicts:
        return
    keys = PLAYER if player else KEYS
    index = pd.MultiIndex.from_frame(out[keys])
    for stat, final in partition.conflicts.items():
        value = out[stat if player else "team_" + stat]
        if not value.isna().any():
            continue
        low, high = credit_limits(stat)
        if stat == "plus_minus":
            # Only the points scored on each side bound a signed differential.
            out[low] = value.fillna(-out.opp_pts)
            out[high] = value.fillna(out.team_pts)
            continue

        def full(key):
            return pd.Series(final[key].reindex(index).to_numpy(), index=out.index)

        ceiling = full(stat)
        floor = pd.Series(0, index=out.index)
        if stat in {"fga", "fg3a", "fta"}:
            prefix = "" if player else "team_"
            made = stat[:-1] + "m"
            makes = out[prefix + made].fillna(0)
            if made not in partition.conflicts:
                # Every make outside this period consumes another attempt.
                ceiling = ceiling - (full(made) - makes)
            floor = makes
            if stat == "fga":
                threes = out[prefix + "fg3a"].fillna(0)
                missed = (threes - out[prefix + "fg3m"]).fillna(0).clip(lower=0)
                floor = np.maximum(threes, makes + missed)
        # Incompatible limits do not justify choosing one of the sources.
        ok = ceiling.ge(floor) & np.isfinite(ceiling)
        out[low] = value.fillna(floor.where(ok))
        out[high] = value.fillna(ceiling.where(ok))


def period_rows(
    rows,
    season,
    kind,
    period,
    *,
    player,
    cache=None,
    notes=None,
    original_credits=False,
    player_ids=None,
):
    """Validate before selecting. Only this request can reuse a checked partition."""
    try:
        cache = {} if cache is None else cache
        notices = None if original_credits else ([] if notes is None else notes)
        team_key = (season, kind, "team")
        player_key = (season, kind, "player")
        # If one side was evicted, refresh the pair together.
        if team_key not in cache:
            cache.pop(player_key, None)
            sides = rows.drop_duplicates(KEYS)
            finals = sides.assign(**{k: sides["team_" + k] for k in BOX})
            cache[team_key] = _partition(season, kind, finals, False)
        if player and player_key not in cache:
            # Keep the matching team input live while inserting its players.
            teams = cache.pop(team_key)
            cache[team_key] = teams
            people = _partition(season, kind, rows, True)
            _match_players(people.rows, cache[team_key].rows)
            cache[player_key] = people
        remaining_query_work()
        periods = FAMILIES.get(period, (period,))
        teams = _select(cache[team_key], KEYS, periods, notices)
        if not teams.groupby(["game_id", "period"]).size().eq(2).all():
            raise ValueError("Incomplete period opponent")
        out = rows.drop(columns=[prefix + k for prefix in ("team_", "opp_") for k in BOX])
        if not player:
            out = out.drop_duplicates(KEYS)
        out = out.assign(
            game_pts=rows.pts if player else rows.team_pts,
            final_team_pts=rows.team_pts,
            final_opp_pts=rows.opp_pts,
            final_margin=rows.margin,
            final_abs_margin=rows.abs_margin,
        )
        own = teams.rename(columns={k: "team_" + k for k in BOX})
        opp = teams.rename(columns={"team_id": "opponent_team_id", **{k: "opp_" + k for k in BOX}})
        if player:
            part = _select(cache[player_key], PLAYER, periods, notices)
            if player_ids:
                part = part[part.player_id.isin(player_ids)]
            if isinstance(cache, PeriodCache):
                cache.reserve(len(part))
            out = part.merge(out.drop(columns=list(BOX)), on=PLAYER, validate="many_to_one")
            out["exact_minutes"] = out.minutes.where(out.minutes.gt(0))
            out["minutes_resolution"] = 1 / 60
            # A sub-second substitution can have a credited rebound even
            # when the clock is zero. Never infer participation from a DNP.
            active = out[list(BOX)].fillna(0).ne(0).any(axis=1)
            if out.participation.eq("did_not_play").any():
                raise ValueError("Period participation conflicts with a verified absence")
            out["participation"] = np.where(active, "played", "unknown")
            if not original_credits:
                # The inspected clock must agree with a minutes predicate or
                # denominator even when minutes were not selected as a measure.
                out["minutes"] = out.exact_minutes
        else:
            if isinstance(cache, PeriodCache):
                cache.reserve(len(teams))
            out = teams[SIDE].merge(out, on=KEYS, validate="many_to_one")
        out = out.merge(own, on=SIDE, validate="many_to_one").merge(
            opp, on=["game_id", "opponent_team_id", "period"], validate="many_to_one"
        )
        out["margin"] = out.team_pts - out.opp_pts
        out["abs_margin"] = out.margin.abs()
        out["combined_pts"] = out.team_pts + out.opp_pts
        out["team_plus_minus"] = out.margin
        out["opp_plus_minus"] = -out.margin
        if not original_credits:
            _limits(out, cache[player_key if player else team_key], player)
        out["period_result"] = np.select(
            [out.margin.gt(0), out.margin.lt(0)], ["W", "L"], default="T"
        )
        for name, flag in (("period_wins", "W"), ("period_losses", "L"), ("period_ties", "T")):
            out[name] = out.period_result.eq(flag).astype(int)
        return out
    except (QueryWorkExpired, PeriodLimit):
        raise
    except (ValueError, KeyError, OSError, TypeError, DataSourceError) as exc:
        label = {"quarters": "quarter", "halves": "half"}.get(period, period)
        raise CoverageGap(
            f"The {season} {kind} {label} boxes could not be verified against final games. "
            "Conflicting or incomplete period records cannot establish this result."
        ) from exc
