"""Summarize a selected sample once, including all qualifying and optional evidence."""

from itertools import product

import numpy as np
import pandas as pd

from nbatools.data.clubs import batch_clubs, club, sample_clubs
from nbatools.data.period_samples import credit_limits
from nbatools.data.player_games import CoverageGap
from nbatools.deadlines import remaining_query_work
from nbatools.engine.groups import Batch
from nbatools.engine.player_games import LABEL_FIELDS, _dimensions, start_selection
from nbatools.engine.qualification import GROUP_FIELDS, eligible_rows
from nbatools.engine.selection import measure, missing_clock, qualification_clocks
from nbatools.engine.stat_lines import calculate, totals_for
from nbatools.engine.study.intervals import Upper, bound_credits
from nbatools.engine.study.table import Table, guard, team_labels
from nbatools.engine.summary import FIXTURE_FIELDS, SHOTS
from nbatools.engine.uncertainty import possible_samples
from nbatools.notes import Note
from nbatools.statistics.arithmetic import game_ratios
from nbatools.statistics.studies import DISTRIBUTIONS, GAME_MEASURES


def source_fields(stage):
    fields = {k for col in stage.measures for k in GAME_MEASURES[col].inputs}
    fields.update(b.stat for b in stage.bands)
    fields.update(m.stat for m in stage.minimums)
    if stage.window:
        if stage.window.clock == "team":
            fields.add("team_clock")
        if stage.window.min_age or stage.window.max_age:
            fields.add("age")
        if stage.window.reset == "career" and not stage.career_floor:
            fields.add("rookie")
    return fields


def band_keys(band):
    # Keep distinct breaks distinct even past six significant digits.
    cuts = [str(int(v)) if v.is_integer() else str(v) for v in band.cuts]
    return [
        f"< {cuts[0]}",
        *(f"{a} to < {b}" for a, b in zip(cuts, cuts[1:])),
        f"≥ {cuts[-1]}",
    ]


def _key(stage, name):
    if name in stage.subtotals or any(band.id == name for band in stage.bands):
        return "_split_" + name
    return GROUP_FIELDS.get(name, name)


def _annotate(stage, rows):
    if rows is None:
        return None
    fields = source_fields(stage)
    if stage.period:
        # Concatenation creates blanks on seasons without a correction.
        # An observed value always supplies both of its own endpoints.
        for stat in fields:
            for field in credit_limits(stat):
                if field in rows:
                    rows[field] = rows[stat].fillna(rows[field])
    if "minutes" in fields and stage.subject == "player":
        # Bound direct qualifications. Derived rates still need a verified clock.
        if not stage.compute and any(
            t.column in ("total_minutes", "avg_minutes") for t in stage.having
        ):
            rows = qualification_clocks(rows)
        else:
            rows = rows.assign(minutes=rows.minutes.mask(missing_clock(rows)))
    for k in stage.subtotals:
        if k in stage.groups:
            rows[_key(stage, k)] = rows[GROUP_FIELDS.get(k, k)].astype(object)
    for band in stage.bands:
        key = _key(stage, band.id)
        values = measure(rows, band.stat) if band.stat in SHOTS else rows[band.stat]
        ranges = pd.cut(
            values.astype("Float64"),
            [-np.inf, *band.cuts, np.inf],
            right=False,
            labels=band_keys(band),
        )
        rows[key] = ranges.cat.add_categories(["Unknown", "Undefined"]).fillna("Unknown")
        if band.stat == "gap":
            rows.loc[values.isna(), key] = "Undefined"
        if band.stat in SHOTS:
            from nbatools.engine.selection import shot_inputs

            _, den = shot_inputs(rows, band.stat, "")
            rows.loc[den.eq(0).fillna(False), key] = "Undefined"
    return rows


def _possible_teams(optional, keys, n):
    """A player can have an unresolved role on a known side of a game.

    This proves only the club of that contribution *if* included. It is
    not an appearance and supplies no identity to the player's own row.
    """
    ids = ["player_id", "team_id", "game_id"]
    if (
        optional is None
        or n >= len(keys)
        or not {"team", "player", "game"} <= set(keys)
        or not set([*ids, "season", "team_abbr"]) <= set(optional)
    ):
        return {}
    # One unique box per player/game. A missing or disputed side, or two
    # conflicting boxes, supplies no proof. Keep the lookup linear.
    fields = [*ids, "team_abbr", "season"]
    valid = ~optional.duplicated(["player_id", "game_id"], keep=False)
    if "side_disputed" in optional:
        valid &= ~optional.side_disputed.fillna(True).astype(bool)
    lookup = {
        (player, team, game): club(team, code, year, year)
        for player, team, game, code, year in optional.loc[valid, fields]
        .dropna()
        .itertuples(name=None, index=False)
    }
    extras = keys.iloc[n:][["player", "team", "game"]]
    return {
        i: lookup.get(key) for i, key in enumerate(extras.itertuples(index=False, name=None), n)
    }


def _labels(rows, dims, optional):
    labels = {}
    periods = {k: dims[k] for k in ("season", "game", "month", "decade") if k in dims}
    for name in {"team", "player", "passer", "opponent"} & dims.keys():
        key, title = dims[name], LABEL_FIELDS[name]
        fields = [key, title, *(periods.values() if name not in {"player", "passer"} else [])]
        entries = rows[fields]
        if optional is not None:
            entries = pd.concat([optional[fields], entries], ignore_index=True)
        if name in {"player", "passer"}:
            labels[name] = dict(entries.drop_duplicates().itertuples(index=False, name=None))
        else:
            labels[name] = team_labels(entries, key, title, periods)
    return labels


def _grid(stage, table):
    # Fill zero cells only inside observed subjects. Missing context remains
    # a separate bucket and is never assigned to an arbitrary range.
    if not stage.grid or table.keys.empty:
        return
    axes = {band.id: band_keys(band) for band in stage.bands}
    for key, domain in (
        ("venue", ["home", "away", "neutral"]),
        ("outcome", ["W", "L"]),
        ("period_result", ["W", "L", "T"]),
    ):
        if key in table.keys:
            axes[key] = domain
    others = [c for c in table.keys if c not in axes]
    fixed = table.keys[others].drop_duplicates()
    count = len(fixed)
    for vals in axes.values():
        count *= len(vals)
    guard(count, 100_000, "grid cells")
    grid = fixed.merge(pd.DataFrame(product(*axes.values()), columns=list(axes)), how="cross")
    old = table.keys
    combined = pd.concat([old, grid[old.columns]], ignore_index=True).drop_duplicates(
        ignore_index=True
    )
    n = len(old)
    add = len(combined) - n
    marker = np.r_[np.zeros(n, dtype=bool), np.ones(add, dtype=bool)]
    table.meta["empty"] = marker
    if "subtotal" in table.meta:
        table.meta["subtotal"] = np.r_[table.meta["subtotal"], np.zeros(add, dtype=bool)]
    if not add:
        return
    s = table.samples
    s.keys = combined
    s.group = np.r_[s.group[:n], np.arange(n, n + add), s.group[n:]]
    for block in s.joint:
        block[block >= n] += add
    if s.resolved is not None:
        s.resolved[s.resolved >= n] += add
        s.resolved = np.r_[s.resolved, np.arange(n, n + add)]

    def expand(data, fill):
        return np.concatenate((data[:n], np.full(add, fill), data[n:]))

    s.games = expand(s.games, 0)
    s.totals = {k: expand(data, np.nan) for k, data in s.totals.items()}
    for k in table.values:
        table.values[k] = expand(table.values[k], 0 if k == "games" else np.nan)
        table.missing[k] = expand(table.missing[k], False)
    table.may = expand(table.may, True)
    table.must = expand(table.must, not table.open_keys)
    table.visible = expand(table.visible, True)
    table.note(
        Note(
            "grid",
            "Empty grid cells have no verified qualifying games. Missing or undefined inputs "
            "are separate.",
        )
    )


def _distributions(specs, rows, batch):
    if not specs:
        return {}
    guard(len(rows) * len(specs), 3_000_000, "exact distribution inputs")
    result = {}
    groups = np.repeat(np.arange(len(batch.starts)), batch.lengths)
    for spec in specs:
        remaining_query_work()
        if spec.calculation == "interval_mean":
            gaps = rows[spec.metric].to_numpy(dtype=float, na_value=np.nan)
            count = batch.reduce(np.isfinite(gaps).astype(int))
            total = batch.reduce(np.nan_to_num(gaps))
            result["intervals"] = count
            result[spec.id] = np.divide(
                total, count, out=np.full(len(count), np.nan), where=count > 0
            )
            continue
        if spec.metric not in rows:
            result[spec.id] = np.full(len(batch.starts), np.nan)
            continue
        column = rows[spec.metric].to_numpy(dtype=float, na_value=np.nan)
        if not len(groups):
            result[spec.id] = np.array([], dtype=float)
            continue
        if spec.calculation == "sd":
            # Box counts are integers. Sum and sum of squares give the
            # same population deviation for every permutation of the games.
            n = batch.lengths
            result[spec.id] = (
                np.sqrt(n * batch.reduce(column * column) - batch.reduce(column) ** 2) / n
            )
        else:
            grouped = pd.Series(column[batch.index]).groupby(groups, sort=False)
            result[spec.id] = grouped.median().where(grouped.count() == batch.lengths).to_numpy()
    return result


def _add_nonadditive(samples, values, missing, items, group_count):
    for name, observed in items.items():
        out = np.full(len(samples.group), np.nan)
        out[:group_count] = observed
        values[name] = out
        missing[name] = np.isnan(out) & (samples.games != 0)


def _bound_dates(table, dims, matched, optional):
    """Adding records cannot move a verified first date later or a last date earlier.

    The additive resolver can combine equivalent records on different dates.
    Use the full key's outer dates, including records a floor could release.
    Explicit timelines already carry dates for each resolution.
    """
    s = table.samples
    n = len(s.keys)
    if len(s.group) == n or table.open_keys:
        return
    keys = pd.MultiIndex.from_frame(s.keys)
    low = np.full(n, np.inf)
    high = np.full(n, -np.inf)
    for rows in (matched, optional):
        group = keys.get_indexer(pd.MultiIndex.from_frame(rows[list(dims.values())]))
        keep = group >= 0
        dates = rows.game_date.to_numpy(dtype="datetime64[D]").astype(int)
        np.minimum.at(low, group[keep], dates[keep])
        np.maximum.at(high, group[keep], dates[keep])
    ids = np.flatnonzero(
        (s.games != 0) & np.isfinite(low[s.group]) & (np.arange(len(s.group)) >= n)
    )
    parents = s.group[ids]
    for key in ("first_date", "last_date"):
        observed = table.values[key]
        upper = observed.copy()
        observed[ids] = (
            low[parents] if key == "first_date" else np.fmax(low[parents], observed[parents])
        )
        upper[ids] = (
            high[parents] if key == "last_date" else np.fmin(high[parents], observed[parents])
        )
        table.missing[key][ids] = False
        if np.any(upper[ids] > observed[ids]):
            table.upper[key] = Upper(upper)


def summarize_games(stage, shape, request, selection, matched, inspect, cases=None, spans=None):
    _dimensions(request, matched, selection.unresolved)
    matched = _annotate(stage, matched)
    selection.unresolved = _annotate(stage, selection.unresolved)
    dims = {k: _key(stage, k) for k in shape.keys}
    partitions = [k for k in ("_case", "window", "move", "stretch") if k in matched]
    rows = eligible_rows(request, matched, selection, partitions=partitions)
    rejected = (
        len(matched) - len(rows)
        if cases is None or spans is not None
        else int(matched["_case"].eq(0).sum() - rows["_case"].eq(0).sum())
    )
    names = (
        sample_clubs(request, rows)
        if cases is None and not selection.uncertain and selection.unresolved is None
        else None
    )
    if stage.subtotals:
        # Recompute totals on the unsplit records, never average child rates.
        # A minimum must see the original game exactly once.
        drops = {dims[k]: "All" for k in stage.subtotals}

        def with_totals(frame):
            return pd.concat([frame, frame.assign(**drops)], ignore_index=True)

        rows = with_totals(rows)
        if selection.unresolved is not None:
            if stage.minimums or selection.windows:
                selection.uncertain = True
                selection.note(
                    Note(
                        "subtotals_unknown",
                        "Disputed window or floor membership can affect subtotals.",
                    )
                )
            selection.unresolved = with_totals(selection.unresolved)
    guard(len(rows), 1_000_000, "selected games")
    fields = (["_case"] if cases is not None else []) + list(dims.values())
    if spans is not None:
        batch, keys = spans
    elif rows.empty:
        empty = np.array([], dtype=int)
        batch = Batch(empty, empty, empty)
    else:
        batch = Batch.grouped(rows, fields)
    n = len(batch.starts)
    guard(n, 100_000, "groups")
    if spans is None:
        keys = rows[fields].iloc[batch.index[batch.starts]].reset_index(drop=True)
    specs = [GAME_MEASURES[k] for k in dict.fromkeys(("games", *stage.measures))]
    additive = [spec for spec in specs if spec.calculation not in DISTRIBUTIONS]
    inputs = {k for spec in additive for k in spec.inputs}
    bounded = stage.period or credit_limits("minutes")[0] in rows
    if bounded:
        inputs.update({k for field in inputs for k in credit_limits(field) if k in rows})
    totals = totals_for(batch, rows, sorted(inputs - {"wl"}))
    if "wl" in inputs:
        totals["wl"] = batch.outcomes(rows)[0]
    optional = selection.unresolved
    if optional is not None and "side_disputed" in optional:
        # A disputed side makes a set match optional. Stable personal keys
        # can still be resolved. The shared sample resolver rejects disputed
        # grouping keys and masks side-dependent outcome and impact credits.
        for col in inputs & {"team_pts", "opp_pts", "margin", "rest", "rest_advantage"}:
            optional[col] = optional[col].mask(optional.side_disputed.eq(True))
    items = _distributions([s for s in specs if s.calculation in DISTRIBUTIONS], rows, batch)
    days = rows.game_date.to_numpy(dtype="datetime64[D]").astype(int)
    if stage.rank_age_days:
        age_days = (rows.game_date - rows.birth_date).dt.days.to_numpy(dtype=float, na_value=np.nan)
        items["age_days"] = batch.reduce(age_days, np.minimum)
    items["first_date"] = batch.reduce(days, np.minimum)
    items["last_date"] = batch.reduce(days, np.maximum)
    if spans is not None:
        items["slots"] = batch.lengths
    elif stage.window:
        items["slots"] = batch.reduce(rows["_slots"].to_numpy(), np.maximum)
    if cases is None:
        samples = possible_samples(request, matched, selection, keys, batch.lengths, totals)
        observations = n
    else:
        from nbatools.engine.study.history import align_cases

        samples, n, items = align_cases(
            stage.subject + "_id", cases, keys, batch.lengths, totals, items
        )
        observations = len(samples.group)
    samples.keys = samples.keys.rename(columns={v: k for k, v in dims.items()})
    values, missing = calculate(samples, additive)
    _add_nonadditive(samples, values, missing, items, observations)
    if "intervals" in values:
        missing["avg_gap"] &= values["intervals"] != 0
    # A zero-count placeholder for an entrant is never a measured zero.
    for key in values:
        if key != "games":
            values[key] = np.where(samples.games == 0, np.nan, values[key])
            missing[key] &= samples.games != 0
    visible = np.arange(len(samples.keys)) < n
    present = samples.games > 0
    # Unbounded additions cannot undo an already established appearance.
    present |= np.isnan(samples.games) & (samples.games[samples.group] > 0)
    table = Table(
        shape,
        samples,
        values,
        missing,
        (samples.games > 0) | np.isnan(samples.games),
        present,
        visible,
        labels=_labels(matched, dims, optional),
        meta={"measures": stage.measures},
        clubs=batch_clubs(rows, batch, samples, n),
        open_keys=selection.uncertain,
        omitted={stage.subject: selection.omitted} if selection.omitted else {},
        notes=list(selection.notes),
        excluded=dict(minimum_or_keys=rejected, unresolved=selection.excluded),
    )
    if not table.open_keys and cases is None and not stage.subtotals:
        sides = _possible_teams(optional, table.keys, n)
        if sides:
            table.meta["possible_teams"] = sides
    if names:
        table.meta["sample_clubs"] = names
    # Selection already proved a single chronological window before any
    # later filters. It describes this stage, not each result row or a page.
    if (
        selection.selection_count is not None
        and stage.keys == (stage.subject,)
        and not (stage.window or stage.opposed or stage.member or stage.boundary or stage.shots)
        and not selection.uncertain
    ):
        table.meta["selection_count"] = selection.selection_count
    if stage.subtotals:
        table.meta["subtotal"] = table.keys[list(stage.subtotals)].eq("All").all(axis=1).to_numpy()
        table.note(
            Note(
                "subtotals",
                "Subtotals recompute from individual games. Later steps use detail groups only.",
            )
        )
    if stage.bands:
        table.note(Note("bands", "Ranges include the lower edge and exclude the upper edge."))
    if stage.window:
        if stage.window.size:
            slots = values["slots"][:n]
            size = stage.window.size
            table.meta["window_size"] = np.array([f"{int(v)} of {size}" for v in slots])
        if spans is not None:
            date = rows.game_date.to_numpy()
            table.meta["window_end"] = date[batch.index[batch.starts[:n]]]
            table.meta["window_start"] = date[batch.index[batch.starts[:n] + batch.lengths[:n] - 1]]
        for key in ("_from_team", "_to_team", "_change_date", "_window_start", "_window_end"):
            if key in rows:
                table.meta[key.lstrip("_")] = rows[key].to_numpy()[batch.index[batch.starts[:n]]]
    # Keep only the fixture columns for actual single-game identities.
    # Unlike inspect records these do not retain the full table of boxes.
    one_game = len(stage.game_ids or ()) == 1 and not stage.window
    if ("game" in dims or one_game) and stage.subject in dims and not stage.subtotals and n:
        cols = [k for k in (*FIXTURE_FIELDS, "side_disputed") if k in rows]
        table.fixtures = rows[cols].iloc[batch.index[batch.starts[:n]]]
    if inspect:
        table.records = (rows, Batch(batch.index, batch.starts[:n], batch.lengths[:n]))
    _grid(stage, table)
    if optional is not None and not stage.subtotals:
        _bound_dates(table, dims, matched, optional)
        if selection.single_roster and set(table.keys) == {"team", "game"}:
            # Membership is one team on a date. Keep competing sides in
            # the evidence, but don't add them together in a count.
            schedule = pd.concat(
                [frame[["game_id", "game_date"]] for frame in (matched, optional)]
            ).drop_duplicates("game_id")
            table.roster_dates = table.keys.game.map(schedule.set_index("game_id").game_date)
            if table.keys.team.nunique() > 1:
                table.note(
                    Note("missed_bounds", "Missed-game bounds allow one roster team per date.")
                )
    table.ratios = game_ratios(additive, samples.totals, samples.games, table.values)
    if bounded:
        bound_credits(table, additive)
    if "intervals" in values:
        intervals = values["intervals"]
        table.ratios["avg_gap"] = np.rint(intervals * values["avg_gap"]), intervals
    return table


def game_table(stage, shape, source, previous, inspect, *, linked=False):
    request = stage.selection()
    season = source.season
    select = start_selection(request, season, source.players, source.history)
    for note in source.notes:
        select.note(note)
    matched = select.select(request, season.rows, track_windows=True)
    guard(len(matched), 1_000_000, "game records")
    if stage.opposed:
        from nbatools.engine.study.bindings import opposing

        matched = opposing(matched, select, stage)
    if stage.member or stage.boundary:
        from nbatools.engine.study.bindings import bind_games

        matched = bind_games(stage, matched, select, previous)
    cases = None
    fields = source_fields(stage)
    if "age" in fields:
        from nbatools.engine.study.history import attach_ages

        matched = attach_ages(stage, matched, select)
        needs_age = any(test.column == "avg_age" for test in stage.having) or (
            stage.rank and (stage.rank.column == "avg_age" or stage.rank_age_days)
        )
        if needs_age and not matched.empty and matched.age.isna().all():
            raise CoverageGap("No verified birth dates for age on the selected game dates.")
        if needs_age and "player" in stage.groups and any(b.stat == "age" for b in stage.bands):
            # A birthday can split a player's appearances across age groups.
            # An unsplit unknown-age average cannot bound the true ordering.
            for frame in (matched, select.unresolved):
                if frame is not None:
                    unknown = frame[frame.age.isna()]
                    select.omitted.update(zip(unknown.player_id, unknown.player_name, strict=True))
    if stage.window:
        from nbatools.engine.study.spans import supported, windows

        if supported(stage, select):
            matched, batch, keys, cases = windows(stage, matched, select)
            return summarize_games(
                stage, shape, request, select, matched, inspect, cases, (batch, keys)
            )
    linked = (
        select.unresolved is not None
        and not select.windows
        and (linked or "_constraints" in select.unresolved)
    )
    chronological = stage.window or "gap" in fields or linked
    distribution = any(GAME_MEASURES[k].calculation in DISTRIBUTIONS for k in stage.measures)
    if (
        chronological
        or (distribution or stage.subtotals)
        and select.unresolved is not None
        and not select.windows
    ):
        from nbatools.engine.study.history import arrange

        matched, cases = arrange(stage, matched, select)
    return summarize_games(stage, shape, request, select, matched, inspect, cases)
