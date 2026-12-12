"""Attach requested context to verified full partitions before subject filtering."""

from nbatools.data.identity.alignment import historical_alignment
from nbatools.data.optional import national_tv
from nbatools.data.player_games import EvidenceUnavailable, team_rows
from nbatools.data.schemas import normalize_season_type
from nbatools.data.verified import read_csv
from nbatools.statistics.postseason import postseason_context

SERIES = {"series_wins", "series_losses", "series_count", "titles"}
PLAYOFF = {"round", "series", "series_game", "situation", *SERIES}
QUALITY = {"standing_pct", "conference_rank", "division_rank"}
CALENDAR = {"rest", "rest_advantage", "overtimes", "pregame_pct"}
POPULATION = {"position", "rookie", "experience_years"}
KEY = ["game_id", "team_id"]


def _read(dataset, season, kind):
    suffix = season if dataset == "rosters" else season + "_" + normalize_season_type(kind)
    frame = read_csv(f"raw/{dataset}/{suffix}.csv", dtype={"game_id": str})
    if not frame.season.eq(season).all() or (
        "season_type" in frame and not frame.season_type.eq(kind).all()
    ):
        raise ValueError("Context belongs to another season or competition")
    if "game_id" in frame:
        frame["game_id"] = frame.game_id.str.zfill(10)
    return frame


def _roles(rows, season, kind):
    roles = _read("player_game_starter_roles", season, kind)
    if not (
        roles.role_source_trusted.eq(1)
        & roles.starter_flag.isin([0, 1])
        & roles.starter_count_for_team_game.eq(5)
    ).all():
        raise ValueError("Untrusted player roles")
    if not roles.groupby(KEY).starter_flag.sum().eq(5).all():
        raise ValueError("Expected five starters per side")
    roles["role"] = roles.starter_flag.map({0: "bench", 1: "starter"})
    keys = [*KEY, "player_id"]
    return rows.merge(roles[[*keys, "role"]], on=keys, how="left", validate="one_to_one")


def _population(rows, season):
    roster = _read("rosters", season, "Regular Season")
    if "is_rookie" not in roster:
        roster["is_rookie"] = (
            roster.experience_years.eq(0).astype("Int64").where(roster.experience_years.notna())
        )
    roster["rookie"] = roster.is_rookie.map({1: "yes", 0: "no"})
    # A traded player can have multiple team rows. Keep an attribute only
    # when season evidence agrees across the player's stints.
    attributes = roster.groupby("player_id")[sorted(POPULATION)]
    unique = attributes.first().where(attributes.nunique().eq(1))
    return rows.join(unique, on="player_id", validate="many_to_one")


def _calendar(teams):
    earlier = teams.sort_values(["game_date", "game_id"])
    grouped = earlier.groupby("team_id")
    earlier["rest"] = grouped.game_date.diff().dt.days - 1
    wins = earlier.wl.eq("W").astype(int)
    prior = grouped.cumcount()
    earlier["pregame_pct"] = (wins.groupby(earlier.team_id).cumsum() - wins) / prior.where(
        prior.gt(0)
    )
    duration = earlier.groupby("game_id").minutes.transform("mean")
    earlier["overtimes"] = ((duration - 240) / 25).round().clip(lower=0)
    return earlier[[*KEY, "rest", "pregame_pct", "overtimes"]]


def _paired(rows, context):
    features = [k for k in context if k not in KEY]
    rows = rows.merge(context, on=KEY, how="left", validate="many_to_one")
    opposed = context.rename(
        columns={"team_id": "opponent_team_id", **{k: "opp_" + k for k in features}}
    )
    return rows.merge(
        opposed, on=["game_id", "opponent_team_id"], how="left", validate="many_to_one"
    )


def attach(rows, season, kind, fields, *, through=None):
    """Load only requested evidence. Missing context never turns a filter off."""
    notes = []
    if not fields & (
        PLAYOFF
        | CALENDAR
        | POPULATION
        | QUALITY
        | {"role", "conference", "division", "playoff_team", "national_tv"}
    ):
        return rows, notes
    try:
        if "role" in fields:
            rows = _roles(rows, season, kind)
            notes.append("Roles use trusted starters on each game date.")
        if fields & POPULATION:
            rows = _population(rows, season)
            notes.append("Player attributes use the selected season’s roster evidence.")
        if fields & {"conference", "division"}:
            alignment = historical_alignment(season)
            for index, key in enumerate(["conference", "division"]):
                labels = {team: pair[index] for team, pair in alignment.items()}
                rows[key] = rows.team_id.map(labels)
                rows["opp_" + key] = rows.opponent_team_id.map(labels)
        if "playoff_team" in fields:
            games = _read("team_game_stats", season, "Playoffs")
            entrants = games.loc[~games.game_id.str.startswith("005"), "team_id"].unique()
            if len(entrants) != 16:
                raise ValueError("Incomplete playoff field")
            for prefix, key in [("", "team_id"), ("opp_", "opponent_team_id")]:
                rows[prefix + "playoff_team"] = (
                    rows[key].isin(entrants).map({True: "yes", False: "no"})
                )
        if fields & QUALITY:
            standings = _read("standings_snapshots", season, "Regular Season")
            stamp = standings.snapshot_date.max()
            standings = standings[standings.snapshot_date.eq(stamp)].set_index("team_id")
            if not standings.index.is_unique:
                raise ValueError("Duplicate standings")
            standings["standing_pct"] = standings.wins / (standings.wins + standings.losses)
            for col in QUALITY:
                rows[col] = rows.team_id.map(standings[col])
                rows["opp_" + col] = rows.opponent_team_id.map(standings[col])
            notes.append(f"Regular-season standings as of {stamp}.")
        if fields & CALENDAR:
            rows = _paired(rows, _calendar(team_rows(rows)))
            rows["rest_advantage"] = rows.rest - rows.opp_rest
            rows["opp_rest_advantage"] = -rows.rest_advantage
            notes.append("Pregame context uses earlier games in this competition only.")
        if fields & PLAYOFF:
            if kind != "Playoffs":
                raise EvidenceUnavailable("Select playoffs for postseason context")
            rows = _paired(rows, postseason_context(team_rows(rows), through))
        if "national_tv" in fields:
            networks = national_tv(rows)
            if networks.isna().all():
                raise EvidenceUnavailable("No national broadcast evidence")
            rows["national_tv"] = networks.ne("").map({True: "yes", False: "no"})
            rows["network"] = networks
    except (ValueError, KeyError, OSError, TypeError) as exc:
        raise EvidenceUnavailable("Unavailable or inconsistent basketball context") from exc
    return rows, notes


def franchise_population(season):
    """Include active franchises that did not qualify for the postseason."""
    try:
        source = read_csv(
            f"raw/team_game_stats/{season}_regular_season.csv",
            usecols=["team_id", "team_name", "team_abbr", "season", "season_type"],
        )
        labels = source.drop_duplicates("team_id")
        if (
            not source.season.eq(season).all()
            or not source.season_type.eq("Regular Season").all()
            or set(labels.team_id) != set(historical_alignment(season))
        ):
            raise ValueError("Franchise population differs from the season")
        return {
            r.team_id: dict(id=r.team_id, name=r.team_name, abbr=r.team_abbr)
            for r in labels.itertuples()
        }
    except (ValueError, KeyError, OSError, TypeError) as exc:
        raise EvidenceUnavailable("Unverified franchise population") from exc
