"""Match rates to either the entire recorded season or measured game possessions."""

import pandas as pd

from nbatools.data.clubs import single_club
from nbatools.data.data_source import data_exists
from nbatools.data.player_games import CoverageGap, team_rows
from nbatools.data.schemas import normalize_season_type
from nbatools.data.verified import read_csv
from nbatools.notes import Note

POSSESSION_BASIS = Note(
    "possessions", "Game possessions from NBA TeamGameLogs. Pace uses both sides per 48 minutes."
)
RATINGS = {"off_rating", "def_rating", "net_rating", "pace"}


def ratings(rows, season, kind):
    suffix = f"{season}_{normalize_season_type(kind)}.csv"
    game_path = f"raw/team_game_advanced/{suffix}"
    try:
        if data_exists(game_path):
            source = read_csv(game_path, dtype={"game_id": str})
            source["game_id"] = source.game_id.str.zfill(10)
            source["game_date"] = pd.to_datetime(source.game_date)
            keys = ["game_id", "team_id", "game_date", "wl", "season", "season_type"]
            if (
                len(source) != len(rows)
                or not (source.possessions.gt(0) & source.minutes.gt(0)).all()
            ):
                raise ValueError("Missing advanced team games")
            values = source[[*keys, "possessions", "minutes"]].rename(
                columns={"minutes": "elapsed"}
            )
            joined = rows.merge(values, on=keys, how="left", validate="one_to_one")
            opponents = values[["game_id", "team_id", "possessions"]].rename(
                columns={"team_id": "opponent_team_id", "possessions": "opp_possessions"}
            )
            joined = joined.merge(
                opponents, on=["game_id", "opponent_team_id"], how="left", validate="one_to_one"
            )
            if (
                joined[["possessions", "opp_possessions", "elapsed"]].isna().any().any()
                or not joined.groupby("game_id").elapsed.nunique().eq(1).all()
            ):
                raise ValueError("Unmatched advanced team games")
            return (
                joined,
                POSSESSION_BASIS,
            )
        source = read_csv(f"raw/team_season_advanced/{suffix}")
        if not source.season.eq(season).all() or not source.season_type.eq(kind).all():
            raise ValueError("Wrong season")
        source = source.set_index("team_id")
        if not source.index.is_unique:
            raise ValueError("Duplicate season ratings")
        result = rows.copy()
        for col in [*RATINGS, "games_played", "wins", "losses"]:
            result["season_" + col] = result.team_id.map(source[col])
        if (
            not result.groupby("team_id")
            .game_id.transform("size")
            .eq(result.season_games_played)
            .all()
        ):
            raise ValueError("Season games differ")
        if (
            not result.wl.eq("W")
            .groupby(result.team_id)
            .transform("sum")
            .eq(result.season_wins)
            .all()
        ):
            raise ValueError("Season wins differ")
        return result, Note(
            "full_seasons",
            "NBA season ratings cover complete team seasons only, at source precision.",
        )
    except (ValueError, KeyError, OSError, TypeError) as exc:
        raise CoverageGap(
            f"Team ratings and possessions are unverified for {season} {kind}."
        ) from exc


def rating_value(rows, metric):
    if rows.empty:
        return None, None, None
    if "possessions" not in rows or rows.possessions.isna().any():
        if "season_games_played" not in rows or rows.season_games_played.isna().any():
            return None, None, None
        if (
            rows.team_id.nunique() != 1
            or rows.season.nunique() != 1
            or len(rows) != rows.season_games_played.iat[0]
        ):
            return None, None, None
        value = rows["season_" + metric].iat[0]
        return (float(value) if pd.notna(value) else None), None, None
    own, other = int(rows.possessions.sum()), int(rows.opp_possessions.sum())
    scored, allowed = int(rows.pts.sum()), int(rows.opp_pts.sum())
    return possession_rate(metric, own, other, scored, allowed, float(rows.elapsed.sum()))


def possession_rate(metric, own, other, scored, allowed, minutes):
    """Compute one exact group or parallel group totals on the same basis."""
    if metric == "pace":
        return 24 * (own + other) / minutes, (own + other) / 2, minutes
    if metric == "off_rating":
        return 100 * scored / own, scored, own
    if metric == "def_rating":
        return 100 * allowed / other, allowed, other
    return 100 * (scored * other - allowed * own) / (own * other), None, None


def attach_game_clocks(players, season, kind, *, optional=False):
    """Use five players times the verified duration, never the sum of rounded logs."""
    suffix = f"{season}_{normalize_season_type(kind)}.csv"
    if not data_exists(f"raw/team_game_advanced/{suffix}"):
        return (
            players,
            Note(
                "reported_team_clock",
                "Team minutes use reported box totals where a verified clock is unavailable.",
            ),
        )
    try:
        sides, _ = ratings(team_rows(players), season, kind)
    except CoverageGap:
        if not optional:
            raise
        # Ancillary time in a team box must never prevent a count, score
        # or record. Withhold it identically on the board and in the drill.
        return (
            players.assign(team_minutes=float("nan"), opp_minutes=float("nan")),
            Note(
                "missing_team_clock", "Unverified team minutes are omitted from supporting totals."
            ),
        )
    keys = ["game_id", "team_id"]
    context = sides[[*keys, "possessions", "opp_possessions", "elapsed"]]
    rows = players.merge(context, on=keys, how="left", validate="many_to_one")
    rows["team_minutes"] = rows["opp_minutes"] = 5 * rows.elapsed
    return rows, Note(
        "verified_team_clock", "Team minutes use five times the verified game duration."
    )


def precise_player_clocks(rows):
    """Qualify reported NBA PlayerGameLogs ticks against independent game durations.

    Use only on the current slice, whose source retains fractional player minutes.
    A matching sum cannot resolve a rounded zero or override a scorer clock.
    """
    ticks = rows.reported_minutes * 600
    keys = [rows.game_id, rows.team_id]
    valid_tick = ticks.sub(ticks.round()).abs().le(1e-7) & ticks.between(
        0, rows.elapsed * 600 + 1e-7
    )
    side = ticks.round().groupby(keys).transform("sum")
    matches = valid_tick & side.eq((rows.elapsed * 3000).round())
    pair = (
        matches.groupby(rows.game_id).transform("all")
        & rows.groupby("game_id").team_id.transform("nunique").eq(2)
        & rows.groupby("game_id").elapsed.transform("nunique").eq(1)
    )
    precise = pair & rows.reported_minutes.gt(0) & rows.exact_minutes.isna()
    if not precise.any():
        return rows, False
    values = rows.exact_minutes.where(~precise, ticks.round() / 600)
    return rows.assign(exact_minutes=values, minutes=values.fillna(rows.minutes)), True


def completed_ratings(season, kind):
    """Use the NBA snapshot at the last final, with every team in the game ledger.

    A missing rating is an unknown score in a known field. Missing or inconsistent
    evidence of who played prevents establishing that field in the first place.
    """
    import numpy as np

    from nbatools.data.data_source import DataSourceError
    from nbatools.data.freshness import manifest_entry
    from nbatools.data.game_logs import score_margin_plus_minus
    from nbatools.data.identity.franchise import franchise_team_id
    from nbatools.data.qualified_slices import served_slices
    from nbatools.data.validation.source_invariants import validate_team_game_pair_invariants
    from nbatools.data.verified import verify

    try:
        entry = manifest_entry(season, kind)
        if not entry or not entry["raw_complete"] or (season, kind) in served_slices():
            raise CoverageGap(
                f"Choose a completed season for ratings. {season} {kind} is unavailable."
            )
        if entry["validation_state"] == "legacy_unverified":
            verify("metadata/backfill_manifest.csv")
        suffix = f"{season}_{normalize_season_type(kind)}.csv"

        def source(table):
            frame = read_csv(f"raw/{table}/{suffix}", dtype={"game_id": str})
            if (
                frame.empty
                or not frame["season"].eq(season).all()
                or not frame["season_type"].eq(kind).all()
            ):
                raise ValueError("Wrong season scope")
            return frame

        games = source("games")
        teams = score_margin_plus_minus(source("team_game_stats"))
        validate_team_game_pair_invariants(teams, games=games)
        dates = pd.to_datetime(games.set_index("game_id")["game_date"], format="%Y-%m-%d")
        if (
            dates.isna().any()
            or not games["is_final"].eq(1).all()
            or not pd.to_datetime(teams["game_date"]).eq(teams.game_id.map(dates)).all()
        ):
            raise ValueError("Unverified finals")
        cutoff = dates.max().date()
        result = teams.groupby("team_id").agg(
            team_abbr=("team_abbr", "last"),
            games_played=("game_id", "size"),
            wins=("wl", lambda x: x.eq("W").sum()),
        )
        result["losses"] = result.games_played - result.wins
        snapshot = source("team_season_advanced").set_index("team_id")
        if (
            not snapshot.index.is_unique
            or not snapshot.index.isin(result.index).all()
            or not snapshot["as_of_date"].eq(cutoff.isoformat()).all()
        ):
            raise ValueError("Wrong participants or rating date")
        # NBA snapshots can use a relocated franchise's current abbreviation.
        # Only accept a different label when it resolves to the *same* ID.
        # Results always retain the historical abbreviation from the games.
        if not teams.groupby("team_id").team_abbr.nunique().eq(1).all():
            raise ValueError("Inconsistent historical team identity")
        for team, abbr in snapshot["team_abbr"].items():
            if pd.isna(abbr) or (
                result.at[team, "team_abbr"] != abbr and franchise_team_id(abbr) != team
            ):
                raise ValueError("Rating identity differs from game ledger")
        for field in ("games_played", "wins", "losses"):
            if not result.loc[snapshot.index, field].eq(snapshot[field]).all():
                raise ValueError("Rating sample differs from game ledger")
        for col in RATINGS:
            if col not in snapshot:
                result[col] = np.nan
                continue
            score = pd.to_numeric(snapshot[col], errors="coerce")
            result[col] = score.where(np.isfinite(score) & ((col == "net_rating") | score.gt(0)))
        return result.reset_index().assign(season=season, as_of_date=cutoff), cutoff
    except (DataSourceError, ValueError, KeyError, OSError, TypeError) as exc:
        raise CoverageGap(f"Season ratings cannot be verified for {season} {kind}.") from exc


def completed_player_ratings(season, kind, player_ids):
    """Require an unfiltered NBA snapshot matching the player's entire sample."""
    import numpy as np

    from nbatools.data.data_source import DataSourceError
    from nbatools.data.player_games import load_player_season

    part = load_player_season(season, kind)
    if part.ongoing:
        raise CoverageGap(f"Player ratings require a completed season. {season} {kind} is ongoing.")
    selected = part.rows[part.rows.player_id.isin(player_ids)]
    if not selected.participation.isin(["played", "did_not_play"]).all():
        raise CoverageGap(f"Unverified appearances for player ratings in {season} {kind}.")
    played = selected[selected.participation.eq("played")]
    ledger = played.groupby("player_id").agg(
        player_name=("player_name", "last"), games_played=("game_id", "size")
    )
    if set(player_ids) != set(ledger.index):
        raise CoverageGap(f"Missing player appearances for {season} {kind} ratings.")
    result = ledger.loc[list(player_ids)].copy()
    # A player rating snapshot alone does not identify a single club.
    result["club"] = pd.Series(
        {pid: single_club(group) for pid, group in played.groupby("player_id")}, dtype=object
    )
    try:
        suffix = f"{season}_{normalize_season_type(kind)}.csv"
        source = read_csv(f"raw/player_season_advanced/{suffix}")
        snapshot = source.set_index("player_id").loc[list(player_ids)]
        if (
            not snapshot.index.is_unique
            or not snapshot.season.eq(season).all()
            or not snapshot.season_type.eq(kind).all()
            or not snapshot.as_of_date.eq(part.cutoff.isoformat()).all()
            or not snapshot.games_played.eq(result.games_played).all()
        ):
            raise ValueError("Player rating scope differs from the game ledger")
        for key in ("off_rating", "def_rating", "net_rating"):
            score = pd.to_numeric(snapshot[key], errors="coerce")
            result[key] = score.where(np.isfinite(score) & ((key == "net_rating") | score.gt(0)))
        return result.reset_index().assign(season=season, as_of_date=part.cutoff), part.cutoff
    except (DataSourceError, ValueError, KeyError, OSError, TypeError) as exc:
        raise CoverageGap(f"Player ratings cannot be verified for {season} {kind}.") from exc
