"""One season of player boxes with verified team outcomes and appearance evidence."""

from dataclasses import dataclass
from datetime import date

import pandas as pd

from nbatools.data.box_index import indexed_rows
from nbatools.data.data_source import (
    LEGACY_GENERATION,
    DataSourceError,
    data_generation_context,
    data_source_cache_key,
)
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.freshness import manifest_entry
from nbatools.data.game_logs import score_margin_plus_minus
from nbatools.data.participation.clocks import attach_clocks
from nbatools.data.participation.historical_clocks import apply_historical_clocks
from nbatools.data.qualified_slices import served_slices
from nbatools.data.schemas import normalize_season_type
from nbatools.data.team_turnovers import approved_turnovers
from nbatools.data.validation.source_invariants import validate_team_game_pair_invariants
from nbatools.data.verified import read_csv, verify


class EvidenceUnavailable(Exception):
    """The requested sample cannot be established from the selected generation."""


class CoverageGap(EvidenceUnavailable):
    """A safe explanation containing only statistic labels and public game scope."""


@dataclass(frozen=True)
class PlayerSeason:
    generation: str
    cutoff: date
    rows: pd.DataFrame
    ongoing: bool = True
    clock_note: str | None = None


def load_player_season(season: str, season_type: str, *, retain: bool = True) -> PlayerSeason:
    try:
        with data_generation_context() as generation:
            if generation == LEGACY_GENERATION:
                raise EvidenceUnavailable("Player games require an immutable generation")
            rows = FRAME_CACHE.get_or_load(
                ("player-season", data_source_cache_key(), season, season_type),
                lambda: _read_season(season, season_type),
                retain=retain,
            )
            # Keep the original and indexed paths equivalent. A separately
            # qualified correction overlays either one in this request only.
            selected, note = apply_historical_clocks(rows.copy(), season, season_type)
            return PlayerSeason(
                generation,
                selected.game_date.max().date(),
                selected,
                (season, season_type) in served_slices(),
                note,
            )
    except (DataSourceError, OSError, KeyError, TypeError, ValueError) as exc:
        raise EvidenceUnavailable(
            f"Invalid or missing {season} {season_type} boxes: {exc}"
        ) from exc


def _read_season(season: str, season_type: str) -> pd.DataFrame:
    if (season, season_type) not in served_slices():
        indexed = indexed_rows(f"{season}_{normalize_season_type(season_type)}")
        if indexed is not None:
            return indexed
    return original_rows(season, season_type)


def original_rows(season: str, season_type: str) -> pd.DataFrame:
    """Reconcile raw boxes and participation, also used to qualify historical indexes."""
    entry = manifest_entry(season, season_type)
    if not entry or not entry["raw_complete"]:
        raise CoverageGap(f"No complete box scores for {season} {season_type}.")

    suffix = f"{season}_{normalize_season_type(season_type)}"

    def read(dataset: str) -> pd.DataFrame:
        path = f"raw/{dataset}/{suffix}.csv"
        # Venue, opponent labels and outcomes come exclusively from the paired
        # team boxes. Avoid materializing their repeated text in every player
        # row, especially when reading decades without a verified index.
        usecols = None
        if dataset == "player_game_stats":
            needed = {
                "game_id",
                "season",
                "season_type",
                "game_date",
                "team_id",
                "opponent_team_id",
                "player_id",
                "player_name",
                *BOX,
            }
            usecols = needed.__contains__
        rows = read_csv(path, dtype={"game_id": str}, usecols=usecols)
        rows["game_date"] = pd.to_datetime(rows["game_date"])
        # The same game ID occurs on both teams and every player box.
        # Validate each distinct spelling, including nulls, before padding.
        ids = rows["game_id"].drop_duplicates()
        if (
            rows.empty
            or not rows["season"].eq(season).all()
            or not rows["season_type"].eq(season_type).all()
            or not ids.str.fullmatch(r"[0-9]{1,10}", na=False).all()
            or rows.game_date.isna().any()
        ):
            raise EvidenceUnavailable(f"Invalid scope or game identity in {dataset}")
        rows["game_id"] = rows.game_id.map(dict(zip(ids, ids.str.zfill(10), strict=True)))
        return rows

    if entry["validation_state"] == "legacy_unverified":
        verify("metadata/backfill_manifest.csv")
    teams = read("team_game_stats")
    players = read("player_game_stats")
    receipt = served_slices().get((season, season_type), {})
    restrictions = receipt.get("unqualified_metrics", {})
    for name, frame in (("team_game_stats", teams), ("player_game_stats", players)):
        for col in restrictions.get(name, []):
            if (
                name == "team_game_stats"
                and col == "tov"
                and not restrictions.get("player_game_stats")
            ):
                counts = approved_turnovers(season, season_type, receipt, teams, players)
                if counts is not None:
                    frame["credited_tov"] = frame.tov
                    frame["tov"] = counts
                    continue
            frame[col] = float("nan")
    rows = _join_boxes(read("games"), teams, players)
    rows = attach_clocks(rows, season, season_type)
    rows["reported_minutes"] = rows.minutes
    rows["minutes"] = rows.exact_minutes.fillna(rows.minutes)
    return rows


BOX = (
    "pts",
    "reb",
    "ast",
    "minutes",
    "stl",
    "blk",
    "oreb",
    "dreb",
    "tov",
    "pf",
    "plus_minus",
    "fgm",
    "fga",
    "fg3m",
    "fg3a",
    "ftm",
    "fta",
)


def team_rows(players: pd.DataFrame) -> pd.DataFrame:
    """Project one row per reconciled team side, never sum repeated team scores."""
    keys = ["game_id", "team_id"]
    if "period" in players:
        keys.append("period")
    teams = players.drop_duplicates(keys).drop(
        columns=[
            "player_id",
            "player_name",
            "exact_minutes",
            "minutes_resolution",
            "reported_minutes",
            # Attributes loaded for a named participant must stay on that
            # participant. No single player's role describes the entire team.
            *(k for k in ("role", "position", "rookie", "experience_years") if k in players),
        ]
    )
    teams = teams.assign(**{key: teams["team_" + key] for key in BOX}, participation="played")
    return teams.reset_index(drop=True)


def _join_boxes(games: pd.DataFrame, teams: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    if not games["is_final"].eq(1).all():
        raise EvidenceUnavailable("Expected completed games")
    teams = score_margin_plus_minus(teams)
    validate_team_game_pair_invariants(teams, games=games)
    dates = games.set_index("game_id").game_date
    if not teams.game_date.eq(teams.game_id.map(dates)).all():
        raise EvidenceUnavailable("Team dates disagree with finals")
    if (
        players.duplicated(["game_id", "player_id"]).any()
        or not players["player_id"].gt(0).all()
        or not players.player_id.mod(1).eq(0).all()
        or not players["minutes"].ge(0).all()
        or not players["pts"].ge(0).all()
    ):
        raise EvidenceUnavailable("Incomplete or duplicate player boxes")

    if players.player_name.isna().any():
        # A missing label cannot erase a verified appearance or invent a name.
        players = players.copy()
        players["player_name"] = players.player_name.fillna(
            "Player #" + players.player_id.astype(str)
        )
    for stat in ("pts", "reb", "ast"):
        values = players[stat].dropna()
        if not (values.ge(0) & values.mod(1).eq(0)).all():
            raise EvidenceUnavailable(f"Invalid player {stat} counts")

    keys = ["game_id", "team_id"]
    totals = players.groupby(keys).pts.sum()
    scores = teams.set_index(keys).pts
    if not totals.reindex(scores.index).eq(scores).all():
        raise EvidenceUnavailable("Player points do not reconcile with final scores")

    # Take outcome and venue only from the paired team rows. Require the same
    # matchup and date even when the two numeric join keys match.
    identity = [*keys, "game_date", "opponent_team_id"]
    measures = [k for k in (*BOX, "credited_tov") if k in teams]
    labels = [
        k
        for k in ("team_abbr", "team_name", "opponent_team_abbr", "opponent_team_name")
        if k in teams
    ]
    own = teams[[*identity, "wl", "is_home", "is_away", *labels, *measures]].rename(
        columns={k: "team_" + k for k in measures}
    )
    other = teams[[*keys, *measures]].rename(
        columns={"team_id": "opponent_team_id", **{k: "opp_" + k for k in measures}}
    )
    paired = own.merge(other, on=["game_id", "opponent_team_id"], how="left", validate="one_to_one")
    columns = [
        *identity,
        "player_id",
        "player_name",
        *[k for k in (*BOX, "season", "season_type") if k in players],
    ]
    rows = players[columns].merge(paired, on=identity, how="left", validate="many_to_one")
    rows["margin"] = rows.team_pts - rows.opp_pts
    rows["abs_margin"] = rows.margin.abs()
    rows["combined_pts"] = rows.team_pts + rows.opp_pts
    if not rows.wl.isin(["W", "L"]).all():
        raise EvidenceUnavailable("Missing player team outcome")
    rows["venue"] = "neutral"
    rows.loc[rows.is_home.eq(1), "venue"] = "home"
    rows.loc[rows.is_away.eq(1), "venue"] = "away"
    return rows
