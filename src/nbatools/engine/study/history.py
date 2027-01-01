"""Resolve the ordered clock before any later test can remove a turn."""

import numpy as np
import pandas as pd

from nbatools.data.data_source import DataSourceError
from nbatools.data.player_games import CoverageGap
from nbatools.data.seasons import int_to_season
from nbatools.data.verified import inventory, read_csv
from nbatools.deadlines import remaining_query_work
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.study import choices
from nbatools.engine.study.table import guard
from nbatools.engine.uncertainty import Samples
from nbatools.notes import Note

MAX_TIMELINE_ROWS = 300_000
MAX_WINDOW_ROWS = 400_000


def _births(stage, players, selection):
    """Season rosters are evidence about a person, never a dated game-team assignment."""
    parts = []
    for year in stage.years:
        remaining_query_work()
        season = int_to_season(year)
        try:
            # A birth date follows the person. Use the preceding roster
            # only if the selected season has no roster at all, never to
            # resolve a conflicting date or a failed verification.
            path = f"raw/rosters/{season}.csv"
            try:
                roster = read_csv(path)
            except ValueError:
                if len(stage.years) != 1 or any(
                    name == path or name.endswith("/" + path) for name in inventory()
                ):
                    raise
                season = int_to_season(year - 1)
                roster = read_csv(f"raw/rosters/{season}.csv")
        except (DataSourceError, OSError, ValueError, KeyError):
            continue
        if (
            not {"birth_date", "season", "player_id"} <= set(roster)
            or not roster.season.eq(season).all()
        ):
            continue
        if season != int_to_season(year):
            selection.note(
                Note(
                    "birth_dates", f"No roster for {stage.season}. Using birth dates from {season}."
                )
            )
        relevant = roster[roster.player_id.isin(players)]
        parts.append(relevant[["player_id", "birth_date"]])
    if not parts:
        return pd.Series(dtype="datetime64[ns]")
    facts = pd.concat(parts, ignore_index=True)
    parsed = pd.to_datetime(facts.birth_date, format="%Y-%m-%d", errors="coerce")
    valid = parsed.groupby(facts.player_id)
    return valid.min().where(valid.nunique() == 1)


def attach_ages(stage, matched, selection):
    """Age is a per-game attribute. No disputed chronology is needed to compute it."""
    players = matched.player_id
    if selection.unresolved is not None:
        players = pd.concat([players, selection.unresolved.player_id])
    dates = _births(stage, players.unique(), selection)
    missing = dates.reindex(players.unique()).isna().sum()
    if missing:
        selection.note(
            Note(
                "unverified_age",
                f"Age is unverified for {missing} players. They cannot be "
                "confirmed in an age group.",
                count=missing,
            )
        )
    selection.note(
        Note("age", "Age is completed years on the game date from agreeing season roster dates.")
    )
    if selection.unresolved is not None:
        selection.unresolved = _age(selection.unresolved, dates)
    return _age(matched, dates)


def _age(rows, dates):
    birth = pd.Series(dates.reindex(rows.player_id).array, index=rows.index)
    day = rows.game_date.dt
    birthday = birth.dt
    not_yet = (day.month < birthday.month) | (
        (day.month == birthday.month) & (day.day < birthday.day)
    )
    age = (day.year - birthday.year - not_yet.astype(int)).astype("Int64")
    # Reject impossible life dates without imposing an NBA eligibility rule.
    age = age.where(age.between(0, 120))
    return rows.assign(age=age, birth_date=birth.where(age.notna()))


def _trajectories(stage, matched, selection):
    """Resolve appearance and binding choices together, independently per subject."""
    subject = stage.subject + "_id"
    unknown = selection.unresolved
    selection.unresolved = None
    if unknown is None or not len(unknown):
        return matched.assign(_case=0), {}
    if selection.windows:
        raise UnsupportedOperation("Use a named window for chronology with disputed slots.")
    if "side_disputed" in unknown and unknown.side_disputed.eq(True).any():
        selection.uncertain = True
        selection.note(Note("chronology", "Unverified team assignment may change chronology."))

    people = unknown[subject].to_numpy()
    optional = unknown.get("_disputed", pd.Series(True, index=unknown.index)).to_numpy()
    tests = unknown.get("_constraints", [()] * len(unknown))
    conditions = []
    spaces = {}
    for who, disputed, fact, rules in zip(
        people, optional, choices.facts(stage, unknown), tests, strict=True
    ):
        if disputed:
            rules = (*rules, ((fact,), np.array([False, True])))
        conditions.append(rules)
        space = spaces.get(who, ())
        if len(space) <= choices.MAX_CHOICES:
            spaces[who] = choices.union(space, *(keys for keys, _ in rules))

    candidates = pd.concat([matched, unknown], ignore_index=True).drop(
        columns=["_disputed", "_constraints"], errors="ignore"
    )
    excess = {who for who, space in spaces.items() if len(space) > choices.MAX_CHOICES}
    if spaces:
        counts = candidates[subject].value_counts()
        overhead = {
            who: int(counts[who]) * ((1 << len(keys)) - 1)
            for who, keys in spaces.items()
            if who not in excess
        }
        room = MAX_TIMELINE_ROWS - len(candidates) + sum(int(counts[i]) for i in excess)
        excess.update(choices.over_budget(overhead, room))
    if excess:
        if candidates[subject].isin(excess).all():
            raise UnsupportedOperation(
                "Too many disputed appearances to establish this chronology. "
                "Choose fewer seasons or a different clock."
            )
        choices.omit(
            stage,
            selection,
            candidates,
            excess,
            "the linked history limit (eight decisions or the chronology record budget)",
        )
    repeats = (
        candidates[subject]
        .map({who: 0 if who in excess else 1 << len(space) for who, space in spaces.items()})
        .fillna(1)
        .to_numpy(dtype=int)
    )
    guard(repeats.sum(), MAX_TIMELINE_ROWS, "possible chronological records")
    index = np.repeat(np.arange(len(candidates)), repeats)
    stops = repeats.cumsum()
    alternatives = np.arange(len(index)) - np.repeat(stops - repeats, repeats)
    keep = np.ones(len(index), dtype=bool)
    for i, (who, rules) in enumerate(zip(people, conditions, strict=True), len(matched)):
        if i % 256 == 0:
            remaining_query_work()
        if who in excess:
            continue
        row = slice(stops[i] - repeats[i], stops[i])
        for keys, mask in rules:
            keep[row] &= mask[choices.project(spaces[who], keys)]
    frame = candidates.iloc[index[keep]].assign(_case=alternatives[keep])
    return frame.reset_index(drop=True), spaces


def _career(rows, selection, stage):
    starts = rows.sort_values(["game_date", "game_id"]).drop_duplicates("player_id")
    if "rookie" in rows:
        first = starts.set_index("player_id").rookie
    elif stage.career_floor and len(starts):
        from nbatools.data.basketball import attach

        # Only the first observed season establishes a career start. A
        # missing later roster cannot undo an already verified debut.
        parts = []
        for season, candidates in starts.groupby("season", observed=True):
            remaining_query_work()
            verified, notes = attach(candidates, season, stage.season_type, {"rookie"})
            for note in notes:
                selection.note(note)
            parts.append(verified.set_index("player_id").rookie)
        first = pd.concat(parts)
    elif rows.empty:
        return rows
    else:
        raise CoverageGap("No evidence of career starts in this sample.")
    verified = first.eq("yes").fillna(False)
    unverified = first.isna() | ~first.isin(["yes", "no"])
    if unverified.any():
        if stage.career_floor:
            unknown = starts[starts.player_id.isin(first.index[unverified])]
            selection.omitted.update(zip(unknown.player_id, unknown.player_name, strict=True))
        else:
            selection.uncertain = True
    if not verified.any() and len(first):
        raise CoverageGap(
            "No career start is verified in this range. Include the player's rookie season."
        )
    selection.note(
        Note(
            "debut",
            "Counting from verified NBA regular-season starts only. "
            f"{int((~verified).sum())} people lack a covered, verified start in this range.",
            count=int((~verified).sum()),
        )
    )
    return rows.loc[rows.player_id.isin(first.index[verified])].copy()


def _moves(rows, window, partitions, selection):
    """A move is identified by the first game of the new spell, including a return."""
    previous = rows.groupby(partitions, sort=False, observed=True).team_id.shift()
    rows["_spell"] = rows.team_id.ne(previous).cumsum()
    spells = rows.drop_duplicates("_spell")
    changes = spells[spells.duplicated(partitions)]
    lookup = spells.set_index("_spell")
    mapping = pd.DataFrame(
        dict(
            move=changes.game_id,
            _from_team=(changes._spell - 1).map(lookup.team_abbr),
            _to_team=changes.team_abbr,
            _change_date=changes.game_date,
        )
    )
    mapping.index = changes._spell.to_numpy() - int(window.mode == "before_move")
    result = rows.join(mapping, on="_spell", how="inner", validate="many_to_one")
    selection.note(
        Note(
            "team_change",
            "Each observed team change uses adjacent team spells. "
            "It does not establish a trade or the cause of a change in performance.",
        )
    )
    return result, partitions + ["_spell"]


def _clock(stage, rows, partitions, selection):
    w = stage.window
    group = rows.groupby(partitions, sort=False, observed=True)
    days = rows.game_date.to_numpy(dtype="datetime64[D]").astype(int)
    if w.clock == "appearance":
        turn = group.cumcount().to_numpy()
        return turn, np.zeros_like(turn), group.game_id.transform("size").to_numpy() - 1
    if w.clock == "calendar":
        selection.note(
            Note("calendar", "Calendar windows include both endpoints and end on game dates.")
        )
        first = group.game_date.transform("min")
        last = group.game_date.transform("max")
        if not w.max_gap and w.reset == "sample":
            if stage.start_date:
                first = pd.Series(pd.Timestamp(stage.start_date), index=rows.index)
            if stage.end_date:
                last = pd.Series(pd.Timestamp(stage.end_date), index=rows.index)
        return (
            days,
            first.to_numpy(dtype="datetime64[D]").astype(int),
            last.to_numpy(dtype="datetime64[D]").astype(int),
        )
    # Assigned on the complete schedule before identity or box predicates.
    if not {"_team_turn", "_team_first", "_team_last"} <= set(rows):
        raise CoverageGap("Team windows need a complete team-game schedule.")
    selection.note(
        Note(
            "team_clock",
            "Team-clock positions include all team games in scope, even when the player did "
            "not appear. The sample does not assert roster membership.",
        )
    )
    if w.max_gap:
        return (
            rows._team_turn.to_numpy(),
            group._team_turn.transform("min").to_numpy(),
            group._team_turn.transform("max").to_numpy(),
        )
    prefix = "_season" if w.reset == "season" else "_team"
    return tuple(
        rows[k].to_numpy(dtype=int) for k in ("_team_turn", prefix + "_first", prefix + "_last")
    )


def _windows(stage, rows, partitions, selection):
    w = stage.window
    if w.mode.endswith("_move"):
        rows, partitions = _moves(rows, w, partitions, selection)
    elif w.max_gap:
        rows["stretch"] = rows.game_id.where(rows.gap.isna() | rows.gap.gt(w.max_gap)).ffill()
        partitions = partitions + ["stretch"]
    turn, first, last = _clock(stage, rows, partitions, selection)
    if w.mode in ("first", "last", "before_move", "after_move"):
        begin = w.mode in ("first", "after_move")
        take = turn - first < w.size if begin else last - turn < w.size
        slots = np.minimum(last - first + 1, w.size)
        result = rows.assign(_slots=slots).loc[take].copy()
        if (slots < w.size).any():
            selection.note(
                Note(
                    "short_window",
                    f"Windows shorter than {w.size} positions are included with the observed size.",
                    count=w.size,
                )
            )
    else:
        # Compute half-open spans on the original chronology. Check the total
        # work before expanding records for per-window grouping and inspection.
        group = rows.groupby(partitions, sort=False, observed=True)
        starts = group.cumcount().to_numpy()
        left = np.arange(len(rows)) - starts
        if w.mode == "running":
            slots = turn - first + 1
            endpoints = np.arange(len(rows))
        else:
            valid = turn - first + 1 >= w.size
            endpoints = np.flatnonzero(valid)
            slots = np.full(len(rows), w.size)
            ids = group.ngroup().to_numpy(dtype=int)
            # Pack a monotone clock with a disjoint range per partition.
            stride = (turn.max() - turn.min() if len(turn) else 0) + w.size + 1
            clock = ids.astype(np.int64) * stride + turn
            left = np.searchsorted(clock, clock - w.size + 1)
        guard(len(endpoints), 100_000, "window endpoints")
        lengths = endpoints - left[endpoints] + 1
        guard(int(lengths.sum()), MAX_WINDOW_ROWS, "records across windows")
        end = np.repeat(endpoints, lengths)
        offset = np.arange(len(end)) - np.repeat(lengths.cumsum() - lengths, lengths)
        pos = left[end] + offset
        result = rows.iloc[pos].assign(
            window=rows.game_id.to_numpy()[end],
            _slots=slots[end],
            _window_start=rows.game_date.to_numpy()[left[end]],
            _window_end=rows.game_date.to_numpy()[end],
        )
        selection.note(
            Note(
                "window_dates",
                "Windows end on selected game dates. IDs identify endpoint games. Overlapping "
                "stretches share games.",
            )
        )
    return result.reset_index(drop=True)


def arrange(stage, matched, selection):
    if floor := stage.career_floor:
        # Even counting every disputed appearance, short careers cannot
        # meet the floor. Never drop a possible appearance within a career.
        counts = matched.player_id.value_counts()
        if selection.unresolved is not None:
            counts = counts.add(selection.unresolved.player_id.value_counts(), fill_value=0)
        candidates = counts.index[counts >= floor]
        matched = matched[matched.player_id.isin(candidates)].sort_values(["game_date", "game_id"])
        # A later dispute cannot undo the first N confirmed appearances.
        # Including those disputes could exhaust the alternative-history
        # budget and withhold a perfectly verifiable opening sample.
        number = matched.groupby("player_id", sort=False).cumcount() + 1
        if selection.unresolved is not None:
            unknown = selection.unresolved
            last = matched[number == stage.window.size].set_index("player_id").game_date
            end = unknown.player_id.map(last)
            selection.unresolved = unknown[
                unknown.player_id.isin(candidates) & (end.isna() | unknown.game_date.le(end))
            ]
        matched = matched[number <= stage.window.size]
    rows, cases = _trajectories(stage, matched, selection)
    w = stage.window
    subject = stage.subject + "_id"
    partitions = [subject, "_case"]
    if w and w.reset == "season":
        partitions.append("season")
    if w and w.clock == "team" and stage.subject == "player":
        partitions.append("team_id")
    rows = rows.sort_values([*partitions, "game_date", "game_id"]).reset_index(drop=True)
    if w and w.reset == "career":
        rows = _career(rows, selection, stage)
    rows["gap"] = rows.groupby(partitions, sort=False, observed=True).game_date.diff().dt.days
    rows["ordinal"] = rows.groupby(partitions, sort=False, observed=True).cumcount() + 1
    if w:
        remaining_query_work()
        rows = _windows(stage, rows, partitions, selection)
        # These predicates cannot alter ordinal, gap, team spell or window slots.
        passed = pd.Series(True, index=rows.index, dtype="boolean")
        if w.min_age:
            passed &= rows.age.ge(w.min_age)
        if w.max_age:
            passed &= rows.age.le(w.max_age)
        for condition in w.after:
            passed &= selection.predicate(rows, condition)
        if passed.isna().any():
            selection.uncertain = True
            selection.note(
                Note(
                    "unknown_window",
                    "An unknown age or condition can affect the post-window sample.",
                )
            )
        rows = rows.loc[passed.fillna(False)]
        if w.min_age or w.max_age:
            selection.note(
                Note(
                    "age_window",
                    "Age is tested after numbering games. Remaining games keep their numbers.",
                )
            )
    return rows.sort_values(["game_date", "game_id"], ascending=False).reset_index(drop=True), cases


def align_cases(subject, cases, keys, lengths, totals, items):
    """Map each timeline's groups back to the same key, padding absent groups with zero games."""
    observed = keys.pop("_case").to_numpy(dtype=int)
    n = int(np.count_nonzero(observed == 0))
    component = keys.pop("_component") if "_component" in keys else keys[subject]
    distinct = ~keys.duplicated()
    all_keys = keys.loc[distinct].reset_index(drop=True)
    component = component.loc[distinct].reset_index(drop=True)
    guard(len(all_keys), 100_000, "window groups")
    group = pd.MultiIndex.from_frame(all_keys).get_indexer(pd.MultiIndex.from_frame(keys))
    count = (
        component.map(
            {key: 1 << len(v) for key, v in cases.items() if len(v) <= choices.MAX_CHOICES}
        )
        .fillna(1)
        .to_numpy(dtype=int)
    )
    guard(int(count.sum()), 200_000, "chronological group alternatives")
    start = np.r_[0, (count - 1).cumsum()]
    ids = np.r_[np.arange(len(count)), np.repeat(np.arange(len(count)), count - 1)]
    positions = np.where(observed == 0, group, len(count) + start[group] + observed - 1)

    def place(array, fill=0):
        out = np.full(len(ids), fill, dtype=float)
        out[positions] = array
        return out

    joint = []
    for _, members in component[count > 1].groupby(component, observed=True).groups.items():
        if len(members) > 1:
            more = np.arange(count[members[0]] - 1)[:, None]
            joint.append(np.vstack([members, len(count) + start[members] + more]))
    samples = Samples(
        all_keys, ids, place(lengths), {k: place(v) for k, v in totals.items()}, joint
    )
    samples.decisions = {i: cases[component.iat[i]] for i in np.flatnonzero(count > 1)}
    return samples, n, {k: place(v, np.nan) for k, v in items.items()}
