"""Evidence for one game and companion samples on a resolved player answer."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from nbatools.data.basketball import _roles
from nbatools.data.data_source import DataSourceError, data_exists
from nbatools.data.participation.observations import (
    box_nonparticipants,
    has_inactive_reports,
    load_observations,
)
from nbatools.data.period_samples import period_scores
from nbatools.data.player_games import BOX, CoverageGap, load_player_season, team_rows
from nbatools.data.schemas import normalize_season_type
from nbatools.data.verified import verify
from nbatools.engine.analysis import AnalysisRequest
from nbatools.engine.models import PlayerGameRequest, Presence, Season
from nbatools.engine.summary import measurement, number, shooting_line

GameId = Annotated[str, Field(pattern=r"^[0-9]{10}$")]


class BoxRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    generation: str = Field(min_length=1, max_length=160)
    season: Season
    season_type: Literal["Regular Season", "Playoffs"]
    game_id: GameId
    nearby: list[GameId] = Field(default_factory=list, max_length=3)
    include_inactive: bool = False

    @model_validator(mode="after")
    def check_batch(self):
        if len(set(self.nearby) | {self.game_id}) != 1 + len(self.nearby):
            raise ValueError("Choose distinct games")
        if self.include_inactive and self.nearby:
            raise ValueError("Check supplemental evidence for one game at a time")
        return self


def _listings(request):
    """Separate optional game-day listings from required box evidence.

    The supplemental season archive can require a full qualification replay
    on local reads. Leave the original final usable during that check.
    """
    seasons = [request.season]
    kind = request.season_type
    try:
        supplemental = has_inactive_reports(seasons, kind)
        suffix = normalize_season_type(kind)
        path = f"raw/player_game_availability/{request.season}_{suffix}.csv"
        if data_exists(path):
            verify(path)
        reports = load_observations(seasons, kind, include_inactive=request.include_inactive)
        return reports, supplemental
    except (DataSourceError, OSError, KeyError, TypeError, ValueError):
        return None


def _nonparticipants(request, players, listings):
    try:
        if listings is None:
            raise ValueError("No verified listings")
        reports, supplemental = listings
        rows = box_nonparticipants(players, reports)
        available = reports.game_id.eq(int(players.game_id.iat[0])).any()
        return rows, dict(
            status="listed" if available else "unavailable",
            inactive_available=supplemental and not request.include_inactive,
            inactive_checked=supplemental and request.include_inactive,
        )
    except (DataSourceError, OSError, KeyError, TypeError, ValueError):
        return {}, dict(status="unverified", inactive_available=False, inactive_checked=False)


def game_boxes(request: BoxRequest):
    """Share one qualification pass across the selected final and nearby games."""
    # Never use the supplied identifier to select a file. Match only a verified final.
    PlayerGameRequest(
        season=request.season, season_type=request.season_type, calculation="games", metric="pts"
    )
    season = load_player_season(request.season, request.season_type)
    ids = [request.game_id, *request.nearby]
    selected = season.rows[season.rows.game_id.isin(ids)]
    counts = selected.groupby("game_id").size()
    ids = [gid for gid in ids if not gid.startswith("005") and 0 < counts.get(gid, 0) <= 80]
    if request.game_id not in ids:
        raise CoverageGap("No verified box score for that game and competition.")
    periods = period_scores(season.rows, request.season, request.season_type, ids)
    listings = _listings(request)
    players = selected[selected.game_id.isin(ids)]
    try:
        players = _roles(players, request.season, request.season_type).sort_values(
            "role", ascending=False, kind="stable"
        )
    except (DataSourceError, OSError, KeyError, ValueError):
        pass  # Role coverage is independent of final credits.
    results = []
    for gid in ids:
        rows = players[players.game_id.eq(gid)]
        additional, coverage = _nonparticipants(request, rows, listings)
        try:
            results.append(_box(season, gid, rows, periods.get(gid, {}), additional, coverage))
        except CoverageGap:
            # A missing neighbor must never replace or invalidate the selected game.
            if gid == request.game_id:
                raise
    return {"box": results[0], **({"nearby": results[1:]} if request.nearby else {})}


def _box(season, game_id, players, periods, additional, coverage):
    def stats(row):
        credits = {k: number(row.get(k)) for k in BOX}
        return credits | shooting_line(credits)

    def player_line(row):
        conflict = bool(number(row.get("side_disputed")))
        state = "unknown" if conflict else row.participation
        return dict(
            id=int(row.player_id),
            name=row.player_name,
            participation=state,
            role=number(row.get("role")) if state == "played" else None,
            stats=stats(row) if state == "played" else {},
            **({"side_disputed": True} if conflict else {}),
        )

    teams = []
    for _, team in team_rows(players).iterrows():
        roster = players[players.team_id.eq(team.team_id)]
        teams.append(
            dict(
                id=int(team.team_id),
                abbr=team.team_abbr,
                venue=team.venue,
                stats=stats(team),
                periods=periods.get(team.team_id),
                players=[player_line(p) for _, p in roster.iterrows()]
                + [
                    dict(
                        id=player_id,
                        name=name,
                        participation="did_not_play",
                        listing=listing,
                        role=None,
                        stats={},
                    )
                    for player_id, (name, listing) in additional.get(team.team_id, {}).items()
                ],
            )
        )
    if len(teams) != 2:
        raise CoverageGap("The two team boxes could not be verified.")
    return dict(
        generation=season.generation,
        game_id=game_id,
        date=players.game_date.iloc[0].date().isoformat(),
        teams=teams,
        nonparticipants=coverage,
        note=season.clock_note,
    )


def related_line(sample):
    """Apply the same pooled definitions as the requested metric."""
    totals = sample["totals"]
    size = sample["performances"]
    if not size or not totals:
        return {}
    return {
        k: measurement(k, totals, size, sample["wins"], sample["losses"])[1]
        for k in BOX
        if k in totals
    } | shooting_line(totals)


def counterpart(request):
    """Only flip a simple same-side predicate, never a clock, nested rule or floor."""
    if (
        type(request) not in (PlayerGameRequest, AnalysisRequest)
        or request.split_by_player
        or request.sequence
        or request.basis != "game"
        or request.period
        or request.end_season
        or request.groups != (request.subject,)
        or len(getattr(request, request.subject + "_ids") or ()) != 1
        or request.calculation not in ("average", "rate", "total", "record")
        or (
            isinstance(request, AnalysisRequest)
            and (request.analysis.minimums or request.analysis.having or request.analysis.top)
        )
        or request.minimum != 1
        or request.rank
        or request.limit
        or request.min_attempts
    ):
        return None
    people = [s for s in request.steps if isinstance(s, Presence)]
    if len(people) != 1 or any(hasattr(s, "last") or hasattr(s, "op") for s in request.steps):
        return None
    person = people[0]
    if person.side != "team" or person.state == "missed" or person.conditions or person.reason:
        return None
    other = person.model_copy(update={"state": "with" if person.state == "without" else "without"})
    return request.model_copy(
        update={"steps": tuple(other if s is person else s for s in request.steps)}
    )


def measured(row):
    return row.get("values") or {"primary": row["value"]}


def differences(a, b):
    """First minus second at source precision, for columns measured on both sides."""
    return {k: value - b[k] for k, value in a.items() if value is not None and b.get(k) is not None}


def compare_subjects(request, rows):
    """First requested subject minus the second, on independent samples.

    The ID reference stays fixed even when a client reorders the table.
    Omit unknown measures and never infer a zero for a missing comparator.
    """
    ids = getattr(request, request.subject + "_ids")
    if (
        request.rank
        or request.matchup
        or request.sequence
        or request.split_by_player
        or request.groups != (request.subject,)
        or len(ids or ()) != 2
        or len(rows) != 2
        or request.calculation == "games"
    ):
        return None
    indexed = {row[request.subject + "_id"]: row for row in rows}
    if set(indexed) != set(ids) or any("line" not in row for row in rows):
        return None

    a, b = (measured(indexed[i]) for i in ids)
    signed = differences(a, b)
    if not signed:
        return None
    return dict(
        first=ids[0],
        second=ids[1],
        differences=signed,
        relative={key: (value / b[key] if b[key] else None) for key, value in signed.items()},
    )
