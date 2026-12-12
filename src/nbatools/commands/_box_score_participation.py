"""Who played in a game, from the box scores (query guide, "Who played").

- Positive box-score minutes prove an appearance. A listed rounded-zero row
  needs the same game's qualified report to settle play or explicit DNP.
- A team's box score is complete when its players' points add up to the team's
  points. In a complete box score an omitted player did not play for that team.
- A player's team on a date is the team of his nearest game before and nearest
  game after that date, when the two agree. Otherwise that stretch is unknown.

A game whose answer is unknown (an incomplete box score, or a stretch where the
player's team is unknown) is left out of the sample and the answer says how
many games were left out and why. Nothing is guessed.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

import pandas as pd

from nbatools.commands._player_identity import player_name_mask
from nbatools.commands.entity_resolution import player_ids_for_name
from nbatools.data_source import data_source_cache_key
from nbatools.dataframe_cache import FRAME_CACHE

SIDES = ("team", "opponent", "game", "auto")
# One condition's state in one game. Lower is decided first when combining:
# a clock or box-score unknown outranks a team unknown.
UNKNOWN_CLOCK, UNKNOWN_BOX, UNKNOWN_TEAM, HOLDS, FAILS = range(5)
CLOCK_NOTE = "listed with rounded zero minutes and the available report cannot settle who played."
_EMPTY = pd.DataFrame(
    columns=[
        "game_id",
        "team_id",
        "player_id",
        "player_name",
        "game_date",
        "pts",
        "played",
        "unresolved",
        "explicit_dnp",
    ]
)


def _adjacent(seasons: list[str]) -> list[str]:
    """The requested seasons plus the one before and after each."""
    out: set[str] = set()
    for season in seasons:
        match = re.fullmatch(r"(\d{4})-\d{2}", season)
        if not match:
            out.add(season)
            continue
        start = int(match[1])
        for year in (start - 1, start, start + 1):
            out.add(f"{year}-{str(year + 1)[-2:]}")
    return sorted(out)


def _player_rows(seasons: list[str], season_type: str) -> pd.DataFrame:
    """Every listed player-game row: identity, date, and whether he had minutes."""

    def load() -> pd.DataFrame:
        from nbatools.commands.data_utils import load_player_games_for_seasons

        try:
            rows = load_player_games_for_seasons(seasons, season_type)
        except FileNotFoundError:
            # One season's files missing must not blank the others: read each
            # season's own box scores, which are all who-played needs.
            rows = _raw_player_rows(seasons, season_type)
        if rows.empty:
            return _EMPTY.copy()
        if not {"game_id", "team_id", "player_id", "minutes"}.issubset(rows.columns):
            raise ValueError("Box scores lack game, team, player or minutes")
        minutes = pd.to_numeric(rows.minutes, errors="coerce")
        frame = pd.DataFrame(
            {
                "game_id": pd.to_numeric(rows.game_id).astype("int64"),
                "team_id": pd.to_numeric(rows.team_id).astype("int64"),
                "player_id": pd.to_numeric(rows.player_id).astype("int64"),
                "player_name": rows.get("player_name", pd.Series("", index=rows.index)),
                "game_date": pd.to_datetime(rows.get("game_date"), errors="coerce"),
                "played": minutes.gt(0),
                "unresolved": ~minutes.gt(0),
                "explicit_dnp": False,
                "pts": pd.to_numeric(rows.get("pts"), errors="coerce"),
            }
        )
        rounded_zero = minutes.eq(0)
        if rounded_zero.any():
            from nbatools.commands._participation_observations import rounded_zero_participation

            report_seasons = (
                sorted(set(rows.loc[rounded_zero, "season"].dropna()) & set(seasons))
                if "season" in rows
                else seasons
            )
            states = rounded_zero_participation(
                frame.loc[rounded_zero], report_seasons, season_type
            )
            frame.loc[rounded_zero, "played"] = states.eq("played")
            frame.loc[rounded_zero, "unresolved"] = states.eq("unknown")
            frame.loc[rounded_zero, "explicit_dnp"] = states.eq("did_not_play")
        return frame.reset_index(drop=True)

    return FRAME_CACHE.get_or_load(
        ("box-score-player-rows", data_source_cache_key(), tuple(seasons), season_type), load
    )


def _raw_player_rows(seasons: list[str], season_type: str) -> pd.DataFrame:
    """Each season's player box-score file as written, skipping missing ones."""
    from nbatools.commands.data_utils import normalize_season_type
    from nbatools.data_source import data_exists, data_read_csv

    safe = normalize_season_type(season_type)
    paths = [f"data/raw/player_game_stats/{season}_{safe}.csv" for season in seasons]
    frames = [data_read_csv(path) for path in paths if data_exists(path)]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _complete_boxes(seasons: list[str], season_type: str) -> frozenset[tuple[int, int]]:
    """(game_id, team_id) pairs whose players' points add up to the team's points."""

    empty = pd.DataFrame({"game_id": [], "team_id": []}, dtype="int64")

    def load() -> pd.DataFrame:
        from nbatools.commands.data_utils import load_team_games_for_seasons

        rows = _player_rows(seasons, season_type)
        try:
            teams = load_team_games_for_seasons(seasons, season_type)
        except FileNotFoundError:
            return empty
        if rows.empty or teams.empty or "pts" not in teams.columns:
            return empty
        summed = rows.dropna(subset=["pts"]).groupby(["game_id", "team_id"]).pts.sum()
        team_pts = pd.Series(
            pd.to_numeric(teams.pts, errors="coerce").to_numpy(),
            index=pd.MultiIndex.from_arrays(
                [
                    pd.to_numeric(teams.game_id).astype("int64"),
                    pd.to_numeric(teams.team_id).astype("int64"),
                ],
                names=["game_id", "team_id"],
            ),
        )
        team_pts = team_pts[~team_pts.index.duplicated(keep=False)].dropna()
        joined = pd.concat([summed.rename("players"), team_pts.rename("team")], axis=1).dropna()
        complete = joined.index[joined.players.eq(joined.team)]
        return complete.to_frame(index=False).astype("int64")

    pairs = FRAME_CACHE.get_or_load(
        ("box-score-complete", data_source_cache_key(), tuple(seasons), season_type), load
    )
    return frozenset(zip(pairs.game_id.tolist(), pairs.team_id.tolist()))


def _listed_ids(name: str, seasons: list[str], season_type: str) -> set[int]:
    """Players a game-day source lists by this full name, who may have no box rows."""
    from nbatools.commands._participation_observations import load_observations

    try:
        listed = load_observations(seasons, season_type)
    except (ValueError, FileNotFoundError):
        return set()
    if listed.empty:
        return set()
    return set(pd.to_numeric(listed.loc[player_name_mask(listed, name), "player_id"]).astype(int))


def player_id_for(
    name: str,
    rows: pd.DataFrame,
    seasons: list[str] | None = None,
    season_type: str = "",
    teams: set[int] | None = None,
) -> int:
    """The one player a name means: the player catalog, box scores, then listings.

    Namesakes are settled by who played in these seasons, then by who played
    for one of ``teams``.
    """
    ids = {int(value) for value in player_ids_for_name(name) if str(value).isdigit()}
    in_rows = set(rows.loc[player_name_mask(rows, name), "player_id"].astype(int))
    if not ids:
        ids = in_rows
    if not ids and seasons:
        # Listed but never in a box score: he played for no one in these games.
        ids = _listed_ids(name, seasons, season_type)
    elif len(ids) > 1 and len(ids & set(rows.player_id)) == 1:
        ids &= set(rows.player_id)  # Namesakes: the one who played in these seasons.
    if len(ids) > 1 and teams:
        for_teams = set(rows.loc[rows.played & rows.team_id.isin(teams), "player_id"])
        if len(ids & for_teams) == 1:
            ids &= for_teams
    if len(ids) != 1:
        raise ValueError(f"Unavailable or ambiguous player identity for {name}")
    return ids.pop()


def conditions_from(with_player: str | None, without_player: str | None) -> list[tuple[str, bool]]:
    """(name, played) pairs; "X and Y" is one condition per player."""

    def names(reference: str | None) -> list[str]:
        return [n for n in re.split(r"\s+and\s+", (reference or "").strip(), flags=re.I) if n]

    return [(n, True) for n in names(with_player)] + [(n, False) for n in names(without_player)]


@dataclass
class Selection:
    games: pd.DataFrame
    notes: list[str] = field(default_factory=list)
    # (player, team) pairs: the player never played for that team in the sample.
    never_on_team: list[tuple[str, str | None]] = field(default_factory=list)
    # Games left out as unknown (incomplete box score, or his team unknown).
    left_out: int = 0


HISTORY_TYPES = ("Regular Season", "Playoffs")


def _history(player_id: int, seasons: list[str]) -> pd.DataFrame:
    """Every game he played around these seasons, playoffs included: any box
    score shows which team he played for."""
    frames = [_player_rows(_adjacent(seasons), kind) for kind in HISTORY_TYPES]
    rows = pd.concat([f for f in frames if not f.empty] or [_EMPTY], ignore_index=True)
    return rows.loc[rows.player_id.eq(player_id)]


def _team_on_dates(player_games: pd.DataFrame, dates: pd.Series, team_id: int) -> pd.Series:
    """True on the team, False not on it, None unknown, for each date."""
    played = player_games.loc[player_games.played].dropna(subset=["game_date"])
    played = played.sort_values("game_date")
    stamps = played.game_date.to_numpy()
    teams = played.team_id.to_numpy()
    out = []
    for date in dates:
        if pd.isna(date):
            out.append(None)
            continue
        stamp = pd.Timestamp(date).to_datetime64()
        # A game he played that same day (for anyone) settles it.
        before = stamps.searchsorted(stamp, side="right") - 1
        after = stamps.searchsorted(stamp, side="left")
        if before < 0 or after >= len(stamps) or teams[before] != teams[after]:
            out.append(None)
        else:
            out.append(bool(teams[before] == team_id))
    return pd.Series(out, index=dates.index, dtype=object)


def team_on_date(history: pd.DataFrame, day) -> int | None:
    """The team he was on that day: the team of his nearest game on or before
    it and his nearest game on or after it, when they agree; else None."""
    played = history.loc[history.played].dropna(subset=["game_date"]).sort_values("game_date")
    stamps = played.game_date.to_numpy()
    teams = played.team_id.to_numpy()
    stamp = pd.Timestamp(day).to_datetime64()
    before = stamps.searchsorted(stamp, side="right") - 1
    after = stamps.searchsorted(stamp, side="left")
    if before < 0 or after >= len(stamps) or teams[before] != teams[after]:
        return None
    return int(teams[before])


def _identity_rows(seasons: list[str], season_type: str) -> pd.DataFrame:
    """Box-score rows to read a name on: this season type first, then the
    others, since he may have no games of this type."""
    kinds = dict.fromkeys([season_type, *HISTORY_TYPES])
    return pd.concat([_player_rows(seasons, kind) for kind in kinds], ignore_index=True)


def _team_dates(seasons: list[str], season_type: str) -> pd.DataFrame:
    """Every team-game's date in these seasons: (team_id, game_date)."""

    def load() -> pd.DataFrame:
        from nbatools.commands.data_utils import load_team_games_for_seasons

        try:
            teams = load_team_games_for_seasons(seasons, season_type)
        except FileNotFoundError:
            teams = pd.DataFrame()
        if teams.empty:
            return pd.DataFrame({"team_id": pd.Series(dtype="int64"), "game_date": []})
        return pd.DataFrame(
            {
                "team_id": pd.to_numeric(teams.team_id).astype("int64"),
                "game_date": pd.to_datetime(teams.game_date, errors="coerce"),
            }
        )

    return FRAME_CACHE.get_or_load(
        ("box-score-team-dates", data_source_cache_key(), tuple(seasons), season_type), load
    )


def _never_on(history: pd.DataFrame, team_id: int, seasons: list[str], season_type: str) -> bool:
    """Never on the team in these seasons: no game for it around them, or
    every one of the team's game dates (not just the asked-about games, which
    a date window may narrow to after he left) falls off the team."""
    if not ((history.team_id == team_id) & history.played).any():
        return not ((history.team_id == team_id) & history.unresolved).any()
    dates = _team_dates(seasons, season_type)
    dates = dates.loc[dates.team_id.eq(team_id), "game_date"]
    return not dates.empty and all(
        value is False for value in _team_on_dates(history, dates, team_id)
    )


def _side_teams(candidates: pd.DataFrame, side: str) -> list[list[int]]:
    teams = pd.to_numeric(candidates.team_id).astype("int64").tolist()
    if side == "team":
        return [[t] for t in teams]
    if "opponent_team_id" not in candidates.columns:
        raise ValueError("Participation on the other side requires the opponent's identity")
    opponents = pd.to_numeric(candidates.opponent_team_id).astype("int64").tolist()
    if side == "opponent":
        return [[o] for o in opponents]
    return [[t, o] for t, o in zip(teams, opponents)]


def select_games(
    candidates: pd.DataFrame,
    conditions: list[tuple[str, bool]],
    seasons: list[str],
    season_type: str,
    *,
    side: str = "team",
    while_on_team: bool = False,
    record_when_never_played: bool = False,
    team_label: str | None = None,
    season_label: str | None = None,
) -> Selection:
    """Keep the candidate team-games where every (player, played) condition holds.

    ``side`` says whose box score counts: the row's team, its opponent, or
    either team in the game. "auto" reads each player on the side he played
    for in these games ("Lakers vs Celtics with Tatum and Reaves").
    ``while_on_team`` reads "X out" / "games X missed": a game counts as
    missed only while X was on the row's team.
    ``record_when_never_played`` enables the team-record explanation when the
    player appeared elsewhere and has no evidence of playing for or being on
    the selected team during the season.
    """
    if side not in SIDES:
        raise ValueError(f"Unknown participation side {side}")
    if candidates.empty or not conditions:
        return Selection(candidates.copy())
    if not {"game_id", "team_id"}.issubset(candidates.columns):
        raise ValueError("Participation requires game and team identity")

    rows = _player_rows(seasons, season_type)
    complete = _complete_boxes(seasons, season_type)
    games = pd.to_numeric(candidates.game_id).astype("int64").tolist()
    own_sides = _side_teams(candidates, "team")
    other_sides = _side_teams(candidates, "opponent") if side != "team" else None
    own_ids = {t for (t,) in own_sides}
    other_ids = {o for (o,) in other_sides} if other_sides else set()
    # Per game and condition: HOLDS, FAILS, or unknown (box or team).
    states: list[list[int]] = [[] for _ in games]
    result = Selection(candidates)

    for name, played in conditions:
        player_id = player_id_for(
            name, _identity_rows(seasons, season_type), seasons, season_type, own_ids | other_ids
        )
        mine = rows.loc[rows.player_id.eq(player_id)]
        appeared = set(zip(mine.loc[mine.played, "game_id"], mine.loc[mine.played, "team_id"]))
        unresolved = set(
            mine.loc[mine.unresolved, ["game_id", "team_id"]].itertuples(index=False, name=None)
        )
        dnp = set(
            mine.loc[mine.explicit_dnp, ["game_id", "team_id"]].itertuples(index=False, name=None)
        )
        player_side = side
        if side == "auto":
            on_own = any((g, t) in appeared for g, (t,) in zip(games, own_sides))
            on_other = any((g, o) in appeared for g, (o,) in zip(games, other_sides))
            if not (on_own or on_other):
                on_own = any((g, t) in unresolved for g, (t,) in zip(games, own_sides))
                on_other = any((g, o) in unresolved for g, (o,) in zip(games, other_sides))
            if on_own and on_other:
                raise ValueError(f"{name}'s side is ambiguous across these games")
            if not (on_own or on_other):
                # Not in these games: read him on the side he played for this season.
                his_teams = set(mine.loc[mine.played | mine.unresolved, "team_id"])
                on_other = bool(his_teams & other_ids) and not his_teams & own_ids
            player_side = "opponent" if on_other else "team"
        sides = (
            own_sides
            if player_side == "team"
            else other_sides
            if side == "auto"
            else _side_teams(candidates, player_side)
        )
        clock_sides = (
            [own + other for own, other in zip(own_sides, other_sides)] if side == "auto" else sides
        )

        # The one team whose box score this condition reads, if there is one.
        side_ids = {t for teams in sides for t in teams}
        one_team = next(iter(side_ids)) if len(side_ids) == 1 and player_side != "game" else None
        on_team = None
        if while_on_team and not played:
            if one_team is None:
                raise ValueError("'While on the team' needs one team")
            dates = pd.to_datetime(candidates.get("game_date"), errors="coerce")
            history = _history(player_id, seasons)
            on_team = _team_on_dates(history, dates, one_team).tolist()
            # His whole history (other season types, adjacent seasons) says
            # whether he was ever on the team in these games.
            never = _never_on(history, one_team, seasons, season_type)
            if (
                not never
                and record_when_never_played
                and player_side == "team"
                and mine.played.any()
                and not (mine.team_id.eq(one_team) & mine.played).any()
            ):
                team_dates = _team_dates(seasons, season_type)
                days = team_dates.loc[team_dates.team_id.eq(one_team), "game_date"]
                never = not days.empty and not any(
                    value is True for value in _team_on_dates(history, days, one_team)
                )
        else:
            never = one_team is not None and not ((mine.team_id == one_team) & mine.played).any()
        if never and not mine.loc[mine.unresolved, "team_id"].eq(one_team).any():
            # Never on the team: every game is one he didn't play for it, so
            # "without" holds and "with" fails in each, whatever the box.
            label = team_label
            if player_side != "team" and "opponent_team_abbr" in candidates.columns:
                label = str(candidates.opponent_team_abbr.iloc[0])
            result.never_on_team.append((name, label))
            for state in states:
                state.append(FAILS if played else HOLDS)
            continue

        for i, (game, teams) in enumerate(zip(games, sides)):
            matches = sum((game, t) in appeared for t in teams)
            if matches > 1:
                raise ValueError(f"{name} played on both sides of game {game}")
            if matches:
                state = HOLDS if played else FAILS
            elif any((game, t) in unresolved for t in clock_sides[i]):
                state = UNKNOWN_CLOCK
            elif all((game, t) in complete or (game, t) in dnp for t in teams):
                state = FAILS if played else HOLDS
            else:
                state = UNKNOWN_BOX
            if on_team is not None and on_team[i] is False:
                # Off the team that day: not a game he missed, whatever the box.
                state = FAILS
            elif on_team is not None and on_team[i] is None and state == HOLDS:
                state = UNKNOWN_TEAM
            states[i].append(state)

    # A game another condition already rules out is not unknown.
    verdicts = [FAILS if FAILS in state else min(state) if state else HOLDS for state in states]
    result.games = candidates.loc[[v == HOLDS for v in verdicts]].copy()
    dropped_box = verdicts.count(UNKNOWN_BOX)
    dropped_team = verdicts.count(UNKNOWN_TEAM)
    dropped_clock = verdicts.count(UNKNOWN_CLOCK)
    result.left_out = dropped_box + dropped_team + dropped_clock
    if dropped_clock:
        result.notes.append(
            f"{dropped_clock} game{'s' if dropped_clock != 1 else ''} left out: {CLOCK_NOTE}"
        )
    if dropped_box:
        result.notes.append(
            f"{dropped_box} game{'s' if dropped_box != 1 else ''} left out: the box score "
            "is incomplete, so who played is unknown."
        )
    if dropped_team:
        result.notes.append(
            f"{dropped_team} game{'s' if dropped_team != 1 else ''} left out: around a "
            "trade, signing or the end of the data, it isn't known which team the player "
            "was on."
        )
    for name, label in result.never_on_team:
        team = label or "this team"
        when = f" in {season_label}" if season_label else ""
        result.notes.append(f"{name} didn't play for {team}{when}.")
    return result


# Notes from filters that return only rows (player stats with or without a
# teammate) reach the answer through the query's collector.
_NOTES: ContextVar[list[str] | None] = ContextVar("box_score_notes", default=None)


@contextmanager
def collecting_notes():
    """Collect the "left out" and "didn't play for" notes made while answering."""
    token = _NOTES.set([])
    try:
        yield _NOTES.get()
    finally:
        _NOTES.reset(token)


def _report(notes: list[str]) -> None:
    bucket = _NOTES.get()
    if bucket is not None:
        bucket.extend(note for note in notes if note not in bucket)


def filter_rows(
    rows: pd.DataFrame,
    names: str,
    seasons: list[str],
    season_type: str,
    *,
    played: bool,
    opponent: object = None,
) -> pd.DataFrame:
    """Rows (a player's or team's games) where the named players did or didn't play.

    Each row is read on its own team's box score; with an opponent named, each
    player is read on the side he played for. "A and B" means both conditions.
    """
    if rows.empty:
        return rows.copy()
    conditions = [(name.strip(), played) for name in names.split(" and ") if name.strip()]
    labels = rows.team_abbr.dropna().unique() if "team_abbr" in rows.columns else []
    chosen = select_games(
        rows,
        conditions,
        seasons,
        season_type,
        side="auto" if opponent else "team",
        team_label=str(labels[0]) if len(labels) == 1 else None,
        season_label=seasons[0] if len(seasons) == 1 else None,
    )
    _report(chosen.notes)
    return chosen.games


def missed_games(
    candidates: pd.DataFrame,
    name: str,
    seasons: list[str],
    season_type: str,
    *,
    team_named: bool = False,
) -> pd.DataFrame:
    """Team-games the player missed while on that team (query guide, "Who played").

    The candidates are team-games, of one named team or of every team. Which
    team he was on each day comes from his nearest games before and after, in
    any season type and the adjacent seasons, so a season he sat out entirely
    still counts. Games where that, or the box score, isn't known are left out
    and counted.
    """
    if candidates.empty:
        return candidates.copy()
    rows = _identity_rows(seasons, season_type)
    team_ids = pd.to_numeric(candidates.team_id).astype("int64")
    player_id = player_id_for(name, rows, seasons, season_type, set(team_ids))
    history = _history(player_id, seasons)
    if not history.played.any() and not team_named:
        raise ValueError(
            f"{name} didn't play around these seasons, so which team's games he missed "
            "isn't known from box scores"
        )
    season_label = seasons[0] if len(seasons) == 1 else None
    kept: list[pd.DataFrame] = []
    notes: list[str] = []
    for team_id, group in candidates.groupby(team_ids, sort=False):
        label = str(group.team_abbr.iloc[0]) if "team_abbr" in group.columns else None
        if _never_on(history, int(team_id), seasons, season_type):
            if team_named:
                # Never on the team: he missed none of its games.
                when = f" in {season_label}" if season_label else ""
                notes.append(f"{name} didn't play for {label or 'this team'}{when}.")
            continue
        chosen = select_games(
            group,
            [(name, False)],
            seasons,
            season_type,
            while_on_team=True,
            team_label=label,
            season_label=season_label,
        )
        kept.append(chosen.games)
        notes.extend(chosen.notes)
    _report(notes)
    if not kept:
        return candidates.iloc[0:0].copy()
    return pd.concat(kept).loc[lambda frame: ~frame.index.duplicated()].sort_index()
