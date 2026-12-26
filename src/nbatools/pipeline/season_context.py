"""Cross-check official season context against the *same* final team and player boxes."""

from __future__ import annotations

import pandas as pd

SIDE = ["game_id", "team_id"]
RATES = ["off_rating", "def_rating", "net_rating", "pace"]


def _keys(frame, keys):
    if frame.empty or frame[keys].isna().any().any() or frame.duplicated(keys).any():
        raise ValueError(f"Missing or duplicate identities: {keys}")
    return frame.set_index(keys).sort_index()


def _compare(actual, expected, label, tolerance=0):
    if (
        not actual.index.equals(expected.index)
        or not (actual - expected).abs().le(tolerance + 1e-9).fillna(False).all()
    ):
        raise ValueError(f"Official {label} differs from matching boxes")


def _opponent(series):
    return series.groupby(level="game_id").transform("sum") - series


def _check_rates(rows, scored, allowed, possessions, opponent_possessions, minutes):
    offense = 100 * scored / possessions
    defense = 100 * allowed / opponent_possessions
    # Official ratings are shown to 1 decimal, pace to 2. Use the exact
    # possession counts (including the *other* side) before comparing.
    _compare(rows.off_rating, offense, "offensive rating", 0.05)
    _compare(rows.def_rating, defense, "defensive rating", 0.05)
    _compare(rows.net_rating, offense - defense, "net rating", 0.05)
    _compare(rows.pace, (possessions + opponent_possessions) * 24 / minutes, "pace", 0.005)


def _paired_advanced(games, teams):
    games = _keys(games, SIDE)
    boxes = _keys(teams, SIDE)
    if (
        not games.index.equals(boxes.index)
        or not games.groupby(level="game_id").size().eq(2).all()
        or not games[["game_date", "wl", "team_abbr"]]
        .eq(boxes[["game_date", "wl", "team_abbr"]])
        .fillna(False)
        .all()
        .all()
        or not games.possessions.gt(0).all()
        or not games.possessions.mod(1).eq(0).all()
        or not games.minutes.ge(48).all()
        or not games.minutes.sub(48).mod(5).eq(0).all()
        or not games.minutes.eq(_opponent(games.minutes)).all()
    ):
        raise ValueError("Missing or mismatched advanced game, side or possession evidence")
    return games, boxes


def validate_advanced(games, teams, *, season_totals=None, standings=None):
    """Require the full paired population before validating any filtered sample."""
    games, boxes = _paired_advanced(games, teams)
    # Finder rounds team minutes. The actual game lasts 48 + 5 × overtime periods.
    _compare(boxes.minutes, games.minutes * 5, "elapsed time", 3)
    if season_totals is not None:
        totals = _keys(season_totals, ["team_id"])
        _compare(
            totals.possessions,
            games.possessions.groupby(level="team_id").sum(),
            "season possessions",
        )
    _validate_advanced_rates(games, boxes, season_totals, standings)


def _validate_advanced_rates(games, boxes, season_totals, standings):
    allowed = _opponent(boxes.pts)
    opposing = _opponent(games.possessions)
    _check_rates(games, boxes.pts, allowed, games.possessions, opposing, games.minutes)

    def totals(series):
        return series.groupby(level="team_id").sum()

    wins, losses = totals(boxes.wl.eq("W")), totals(boxes.wl.eq("L"))
    for frame in (season_totals, standings):
        if frame is None:
            continue
        snapshot = _keys(frame, ["team_id"])
        _compare(snapshot.wins, wins, "wins")
        _compare(snapshot.losses, losses, "losses")
        _compare(snapshot.win_pct, wins / (wins + losses), "win percentage", 0.0005)
    if season_totals is not None:
        season = _keys(season_totals, ["team_id"])
        _compare(season.games_played, wins + losses, "games played")
        _check_rates(
            season,
            totals(boxes.pts),
            totals(allowed),
            totals(games.possessions),
            totals(opposing),
            totals(games.minutes),
        )
    if standings is not None:
        if (
            not standings.groupby("conference")
            .conference_rank.apply(lambda group: sorted(group) == list(range(1, len(group) + 1)))
            .all()
            or standings.conference.isna().any()
        ):
            raise ValueError("Standings require complete unique conference ranks")


def normalize_advanced(log, season, kind):
    games = log.rename(columns=str.lower).rename(
        columns={"min": "minutes", "poss": "possessions", "team_abbreviation": "team_abbr"}
    )
    if not games.season_year.eq(season).all():
        raise ValueError("Advanced game logs are from another season")
    games["season"] = season
    games["season_type"] = kind
    games["game_date"] = pd.to_datetime(games.game_date).dt.strftime("%Y-%m-%d")
    return games[
        [
            "season",
            "season_type",
            "game_date",
            *SIDE,
            "team_abbr",
            "wl",
            "minutes",
            "possessions",
            *RATES,
        ]
    ].sort_values(SIDE)


def season_roster(
    rosters, directory, players, prior_participants, first_year, *, previous_service=None
):
    """Preserve official R/EXP, and keep players who left before the roster snapshot.

    A departed player's previous appearance establishes veteran status. It
    doesn't establish exact years of NBA service. Never use draft year.
    """
    roster = rosters.copy()
    directory = _keys(directory, ["PERSON_ID"])
    roster["experience_years"] = pd.to_numeric(roster.experience_years.replace("R", "0"))
    # Normalize the two official spellings of rookie service first. A listing
    # with a different club can establish EXP, never a particular game's side.
    roster = roster.drop_duplicates().copy()
    if (
        roster.duplicated(["team_id", "player_id"]).any()
        or roster.groupby("player_id").experience_years.nunique().ne(1).any()
        or not roster.experience_years.ge(0).all()
        or not roster.experience_years.mod(1).eq(0).all()
        or not players.player_id.isin(directory.index).all()
    ):
        raise ValueError("Missing, invalid or duplicate season player evidence")
    listed = roster.drop_duplicates("player_id").set_index("player_id")
    ids = pd.Index(players.player_id.unique())
    appeared = ids.isin(prior_participants)
    explicit = listed.experience_years.reindex(ids)
    if previous_service is not None:
        # A waived rookie can disappear from today's team lists. Earlier official
        # EXP still establishes eligibility for this season, never team membership.
        prior = previous_service.set_index("player_id")
        season = f"{first_year}-{(first_year + 1) % 100:02d}"
        years = prior.experience_years
        if (
            not prior.season.eq(season).all()
            or not prior.index.is_unique
            or not prior.index.isin(ids).all()
            or not (years.ge(0) & years.mod(1).eq(0)).all()
            or years.isna().any()
            or explicit.reindex(prior.index).fillna(years).ne(years).any()
        ):
            raise ValueError("Earlier official service years conflict with the current season")
        explicit = explicit.fillna(years)
    began = pd.to_numeric(directory.FROM_YEAR.reindex(ids))
    if (
        began.isna().any()
        or began.gt(first_year).any()
        or (began.eq(first_year) & appeared).any()
        or (explicit.eq(0) & appeared).any()
        or ((~appeared) & ~explicit.eq(0).fillna(False)).any()
    ):
        raise ValueError("Rookie eligibility conflicts with prior games or lacks roster evidence")
    roster["is_rookie"] = roster.experience_years.eq(0).astype(int)
    roster["evidence"] = "season_roster"
    # Current rosters are not historical membership. Keep the actual side for
    # every game, including stints on teams where the player is no longer listed.
    side = ["season", "team_id", "team_abbr", "player_id"]
    stints = players[[*side, "player_name"]].drop_duplicates(side)
    extra = stints.merge(roster[side], on=side, how="left", indicator=True, validate="one_to_one")
    extra = extra.loc[extra._merge.eq("left_only")].drop(columns="_merge").copy()
    if not extra.empty:
        extra["stint"] = 1
        extra["position"] = extra.player_id.map(directory.POSITION)
        extra["experience_years"] = extra.player_id.map(listed.experience_years)
        extra["is_rookie"] = (~extra.player_id.isin(prior_participants)).astype(int)
        extra["evidence"] = "appearance_and_player_index"
        roster = pd.concat([roster, extra], ignore_index=True)
    roster["experience_years"] = roster.experience_years.astype("Int64")
    return roster.sort_values(["team_id", "player_id"])
