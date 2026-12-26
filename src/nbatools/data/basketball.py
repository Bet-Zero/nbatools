"""Attach requested context to verified full partitions before subject filtering."""

from nbatools.data.identity.alignment import historical_alignment
from nbatools.data.optional import national_tv
from nbatools.data.participation.rosters import attach_population, require_role_evidence
from nbatools.data.player_games import CoverageGap, EvidenceUnavailable, team_rows
from nbatools.data.research import GAME_CONTEXT, attach_research
from nbatools.data.schemas import normalize_season_type
from nbatools.data.verified import read_csv
from nbatools.deadlines import QueryWorkExpired
from nbatools.statistics.postseason import postseason_context
from nbatools.statistics.studies import SCORE_STATES

SERIES = {"series_wins", "series_losses", "series_count", "titles"}
PLAYOFF = {"round", "series", "series_game", "situation", *SERIES}
QUALITY = {"standing_pct", "conference_rank", "division_rank"}
PREVIOUS = {"previous_margin", "previous_result", "previous_venue"}
CALENDAR = {"rest", "rest_advantage", "overtimes", "pregame_pct", *PREVIOUS}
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
    require_role_evidence(season, kind)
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


def _calendar(teams, *, previous=False):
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
    columns = [*KEY, "rest", "pregame_pct", "overtimes"]
    if previous:
        if earlier.duplicated(["team_id", "game_date"]).any():
            raise CoverageGap("Cannot establish the order of two team games on the same date.")
        earlier["previous_result"] = grouped.wl.shift().astype("string").fillna("opener")
        earlier["previous_venue"] = grouped.venue.shift().astype("string").fillna("opener")
        earlier["previous_margin"] = grouped.team_pts.shift() - grouped.opp_pts.shift()
        columns.extend(sorted(PREVIOUS))
    return earlier[columns]


def _paired(rows, context):
    features = [k for k in context if k not in KEY]
    rows = rows.merge(context, on=KEY, how="left", validate="many_to_one")
    opposed = context.rename(
        columns={"team_id": "opponent_team_id", **{k: "opp_" + k for k in features}}
    )
    return rows.merge(
        opposed, on=["game_id", "opponent_team_id"], how="left", validate="many_to_one"
    )


def attach(rows, season, kind, fields, *, through=None, eligible=None):
    """Load only requested evidence. Missing context never turns a filter off."""
    notes = []
    if not fields & (
        PLAYOFF
        | CALENDAR
        | GAME_CONTEXT
        | SCORE_STATES.keys()
        | POPULATION
        | QUALITY
        | {"role", "conference", "division", "playoff_team", "national_tv"}
    ):
        return rows, notes
    source = "basketball"
    try:
        if fields & (GAME_CONTEXT | SCORE_STATES.keys()):
            source = "schedule or score-state"
            attach_research(rows, season, kind, fields, notes, through=through, eligible=eligible)
        if "role" in fields:
            source = "starting lineup"
            rows = _roles(rows, season, kind)
            notes.append("Roles use trusted starters on each game date.")
        if fields & POPULATION:
            source = "roster"
            rows, population_notes = attach_population(rows, season, fields)
            notes.extend(population_notes)
        if fields & {"conference", "division"}:
            alignment = historical_alignment(season)
            for index, key in enumerate(["conference", "division"]):
                labels = {team: pair[index] for team, pair in alignment.items()}
                rows[key] = rows.team_id.map(labels)
                rows["opp_" + key] = rows.opponent_team_id.map(labels)
        if "playoff_team" in fields:
            source = "playoff entrants"
            games = _read("team_game_stats", season, "Playoffs")
            entrants = games.loc[~games.game_id.str.startswith("005"), "team_id"].unique()
            if len(entrants) != 16:
                raise ValueError("Incomplete playoff field")
            for prefix, key in [("", "team_id"), ("opp_", "opponent_team_id")]:
                rows[prefix + "playoff_team"] = (
                    rows[key].isin(entrants).map({True: "yes", False: "no"})
                )
        if fields & QUALITY:
            source = "standings"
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
            source = "schedule"
            previous = bool(fields & PREVIOUS)
            teams = team_rows(rows)
            if previous:
                teams = teams.loc[~teams.game_id.str.startswith("005")]
                notes.append(
                    "Previous result uses the team's immediately preceding game in this season "
                    "and competition, before other filters, regardless of player participation."
                )
            rows = _paired(rows, _calendar(teams, previous=previous))
            rows["rest_advantage"] = rows.rest - rows.opp_rest
            rows["opp_rest_advantage"] = -rows.rest_advantage
            notes.append("Pregame context uses earlier games in this competition only.")
        if fields & PLAYOFF:
            source = "postseason"
            if kind != "Playoffs":
                raise EvidenceUnavailable("Select playoffs for postseason context")
            rows = _paired(rows, postseason_context(team_rows(rows), through))
        if "national_tv" in fields:
            source = "broadcast"
            networks = national_tv(rows)
            if networks.isna().all():
                raise CoverageGap("No verified national broadcast schedule for this season.")
            rows["national_tv"] = networks.ne("").map({True: "yes", False: "no"})
            # The national schedule describes the same game for both sides.
            rows["opp_national_tv"] = rows.national_tv
            rows["network"] = networks
    except QueryWorkExpired:
        raise
    except (ValueError, KeyError, OSError, TypeError) as exc:
        raise CoverageGap(f"No complete {source} evidence for {season} {kind}.") from exc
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
