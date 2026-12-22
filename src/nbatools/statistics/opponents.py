"""Conference, division and opponent selections by season and franchise."""

from __future__ import annotations

import pandas as pd

from nbatools.data.data_source import data_exists, data_read_csv, data_source_cache_key
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.identity.alignment import historical_alignment
from nbatools.data.identity.franchise import franchise_team_id
from nbatools.data.schemas import (
    HISTORICAL_NBA_DIVISIONS,
    NBA_DIVISIONS,
    TEAM_CONFERENCE_MEMBERSHIP_REQUIRED_COLUMNS,
)


class OpponentGroup(list):
    """Season-scoped opponents, such as "Western Conference teams".

    Items are ``"<season>#<team_id>"`` tokens, so a team counts only in the
    seasons it belonged to the group (New Orleans was in the East through
    2003-04 and in the West since). ``label`` names the group in captions.
    """

    def __init__(self, tokens, label: str, also=None):
        super().__init__(tokens)
        self.label = label
        # Another opponent filter the rows must also meet ("vs the Lakers"
        # inside "vs West teams").
        self.also = also


def season_opponent_token(season: str, team_id: int) -> str:
    return f"{season}#{int(team_id)}"


def _normalize_opponent_values(
    opponent: str | list[str] | tuple[str, ...] | set[str] | None,
) -> set[str]:
    if opponent is None:
        return set()
    if isinstance(opponent, (list, tuple, set, frozenset)):
        values = opponent
    else:
        values = [opponent]
    return {str(value).upper() for value in values if value}


def build_opponent_mask(
    df: pd.DataFrame,
    opponent: str | list[str] | tuple[str, ...] | set[str] | None,
) -> pd.Series:
    also = getattr(opponent, "also", None)
    if also:
        return build_opponent_mask(df, list(opponent)) & build_opponent_mask(df, also)
    values = _normalize_opponent_values(opponent)
    mask = pd.Series(False, index=df.index)
    if not values:
        return mask
    season_tokens = {value for value in values if "#" in value}
    values -= season_tokens
    if season_tokens and {"season", "opponent_team_id"}.issubset(df.columns):
        opponent_ids = pd.to_numeric(df["opponent_team_id"], errors="coerce")
        row_tokens = (
            df["season"].astype(str) + "#" + opponent_ids.fillna(-1).astype("int64").astype(str)
        )
        mask = mask | row_tokens.isin(season_tokens)
    if not values:
        return mask
    if "opponent_team_abbr" in df.columns:
        mask = mask | df["opponent_team_abbr"].astype(str).str.upper().isin(values)
    if "opponent_team_name" in df.columns:
        mask = mask | df["opponent_team_name"].astype(str).str.upper().isin(values)
    # "vs the Thunder" includes the games against them as Seattle.
    franchises = {fid for value in values if (fid := franchise_team_id(value)) is not None}
    if franchises and "opponent_team_id" in df.columns:
        mask = mask | pd.to_numeric(df["opponent_team_id"], errors="coerce").isin(franchises)
    return mask


def _load_latest_standings_snapshot_cached(season: str, data_root: str) -> pd.DataFrame:
    def load() -> pd.DataFrame:
        path = f"data/raw/standings_snapshots/{season}_regular_season.csv"
        if not data_exists(path):
            raise FileNotFoundError(f"Missing standings snapshot file: {path}")
        df = data_read_csv(path)
        if "snapshot_date" in df.columns:
            df["_snapshot_date"] = pd.to_datetime(df["snapshot_date"], errors="coerce")
            latest = df["_snapshot_date"].max()
            if pd.notna(latest):
                df = df[df["_snapshot_date"] == latest].copy()
            df = df.drop(columns=["_snapshot_date"])
        return df

    return FRAME_CACHE.get_or_load(("latest_standings", data_root, season), load)


def load_latest_standings_snapshot(season: str) -> pd.DataFrame:
    return _load_latest_standings_snapshot_cached(season, data_source_cache_key()).copy()


def _load_latest_team_advanced_cached(season: str, data_root: str) -> pd.DataFrame:
    def load() -> pd.DataFrame:
        path = f"data/raw/team_season_advanced/{season}_regular_season.csv"
        if not data_exists(path):
            raise FileNotFoundError(f"Missing team season advanced file: {path}")
        df = data_read_csv(path)
        if "as_of_date" in df.columns:
            df["_as_of_date"] = pd.to_datetime(df["as_of_date"], errors="coerce")
            latest = df["_as_of_date"].max()
            if pd.notna(latest):
                df = df[df["_as_of_date"] == latest].copy()
            df = df.drop(columns=["_as_of_date"])
        return df

    return FRAME_CACHE.get_or_load(("latest_team_advanced", data_root, season), load)


def load_latest_team_advanced(season: str) -> pd.DataFrame:
    return _load_latest_team_advanced_cached(season, data_source_cache_key()).copy()


def _normalize_team_conference_trust_flags(series: pd.Series) -> pd.Series:
    values = series.fillna("").astype(str).str.strip().str.lower()
    normalized = values.map(
        {
            "1": 1,
            "true": 1,
            "yes": 1,
            "0": 0,
            "false": 0,
            "no": 0,
        }
    )
    if normalized.isna().any():
        raise ValueError("team_conference_membership coverage_trusted must be true/false or 0/1")
    return normalized.astype(int)


def _load_team_conference_membership_cached(data_root: str) -> pd.DataFrame:
    def load() -> pd.DataFrame:
        path = "data/raw/teams/team_conference_membership.csv"
        if not data_exists(path):
            raise FileNotFoundError(f"Missing team conference membership file: {path}")
        df = data_read_csv(path)
        missing = [
            col for col in TEAM_CONFERENCE_MEMBERSHIP_REQUIRED_COLUMNS if col not in df.columns
        ]
        if missing:
            raise ValueError(f"team_conference_membership missing required columns: {missing}")

        df = df.copy()
        for col in ("season", "team_abbr", "conference", "division", "source"):
            df[col] = df[col].fillna("").astype(str).str.strip()
        df["team_abbr"] = df["team_abbr"].str.upper()
        df["team_id"] = pd.to_numeric(df["team_id"], errors="coerce").astype("Int64")
        df["coverage_trusted"] = _normalize_team_conference_trust_flags(df["coverage_trusted"])

        if df.duplicated(subset=["season", "team_abbr"]).any():
            raise ValueError("Duplicate (season, team_abbr) in team_conference_membership")
        if df[["season", "team_abbr", "conference", "division", "source"]].eq("").any().any():
            raise ValueError("team_conference_membership has blank required text fields")
        if df["team_id"].isna().any():
            raise ValueError("team_conference_membership team_id must be present")
        if not df["conference"].isin(["East", "West"]).all():
            raise ValueError("team_conference_membership conference must be East or West")
        if not df["division"].isin(HISTORICAL_NBA_DIVISIONS).all():
            raise ValueError(
                "team_conference_membership division must be a recognized NBA division"
            )

        return df

    return FRAME_CACHE.get_or_load(("team_conference_membership", data_root), load)


def load_team_conference_membership() -> pd.DataFrame:
    """Load the season-aware team conference membership reference table."""
    return _load_team_conference_membership_cached(data_source_cache_key()).copy()


def get_team_conference_map(season: str) -> dict[str, str]:
    """Return trusted team_abbr -> conference membership for a season."""
    df = load_team_conference_membership()
    trusted = df.loc[df["season"].eq(season) & df["coverage_trusted"].eq(1)]
    return {row.team_abbr: row.conference for row in trusted.itertuples()}


def get_teams_by_conference(
    season: str,
    conference: str,
    *,
    require_trusted_coverage: bool = False,
) -> list[str]:
    """Return trusted team abbreviations for a season and conference.

    Pass ``require_trusted_coverage=True`` to verify that
    the season has the full 30-team trusted contract and a 15-team conference.
    """
    conference_value = str(conference).strip().lower()
    if conference_value in {"east", "eastern"}:
        normalized = "East"
    elif conference_value in {"west", "western"}:
        normalized = "West"
    else:
        raise ValueError(f"Unsupported conference: {conference}")

    df = load_team_conference_membership()
    season_trusted = df.loc[df["season"].eq(season) & df["coverage_trusted"].eq(1)]
    conference_trusted = season_trusted.loc[season_trusted["conference"].eq(normalized)]

    if require_trusted_coverage:
        counts = season_trusted["conference"].value_counts().to_dict()
        if (
            len(season_trusted) != 30
            or season_trusted["team_abbr"].nunique() != 30
            or counts.get("East") != 15
            or counts.get("West") != 15
            or len(conference_trusted) != 15
        ):
            raise ValueError(f"Missing trusted team-conference coverage for {season}")

    return sorted(conference_trusted["team_abbr"].astype(str).str.upper().tolist())


def get_teams_by_division(
    season: str,
    division: str,
    *,
    require_trusted_coverage: bool = False,
) -> list[str]:
    """Return trusted team abbreviations for a season and NBA division."""
    normalized = str(division).strip().title()
    canonical = {value.lower(): value for value in NBA_DIVISIONS}.get(normalized.lower())
    if canonical is None:
        raise ValueError(f"Unsupported division: {division}")

    df = load_team_conference_membership()
    season_trusted = df.loc[df["season"].eq(season) & df["coverage_trusted"].eq(1)]
    division_trusted = season_trusted.loc[season_trusted["division"].eq(canonical)]

    if require_trusted_coverage:
        conference_counts = season_trusted["conference"].value_counts().to_dict()
        division_counts = season_trusted["division"].value_counts().to_dict()
        if (
            len(season_trusted) != 30
            or season_trusted["team_abbr"].nunique() != 30
            or conference_counts.get("East") != 15
            or conference_counts.get("West") != 15
            or any(division_counts.get(value) != 5 for value in NBA_DIVISIONS)
            or len(division_trusted) != 5
        ):
            raise ValueError(f"Missing trusted team-division coverage for {season}")

    return sorted(division_trusted["team_abbr"].astype(str).str.upper().tolist())


def season_alignment(season: str) -> dict[int, tuple[str, str]]:
    """``team_id -> (conference, division)`` for one season.

    The served membership table wins when it fully covers the season (30
    trusted teams); otherwise the historical alignment applies (1996-97
    onward). Empty when neither covers the season.
    """
    try:
        df = load_team_conference_membership()
    except (FileNotFoundError, ValueError):
        df = None
    if df is not None:
        rows = df.loc[df["season"].eq(season) & df["coverage_trusted"].eq(1)]
        if len(rows) == 30 and rows["team_id"].nunique() == 30:
            return {int(row.team_id): (row.conference, row.division) for row in rows.itertuples()}
    return historical_alignment(season)


def opponent_group_tokens(
    seasons: list[str],
    *,
    conference: str | None = None,
    division: str | None = None,
) -> dict[str, list[str]]:
    """Season-scoped opponent tokens for a conference or division.

    Raises ``ValueError`` when a season has no alignment or the group is
    empty in it (for example the Southeast division before 2004-05).
    """
    by_season: dict[str, list[str]] = {}
    for season in seasons:
        alignment = season_alignment(season)
        if not alignment:
            raise ValueError(f"No conference alignment for {season}")
        team_ids = sorted(
            team_id
            for team_id, (team_conference, team_division) in alignment.items()
            if (conference is None or team_conference == conference)
            and (division is None or team_division == division)
        )
        if not team_ids:
            raise ValueError(f"No {division or conference} teams in {season}")
        by_season[season] = [season_opponent_token(season, team_id) for team_id in team_ids]
    return by_season


def season_team_abbrs(season: str) -> dict[int, str]:
    """``team_id -> team_abbr`` as the team was known in ``season``.

    That season's team game rows win, then the served membership table, then
    the current franchise abbreviations.
    """
    from nbatools.data.identity import alignment as _nba_alignment

    names = {
        value: name
        for name, value in vars(_nba_alignment).items()
        if name.isupper() and len(name) == 3 and isinstance(value, int)
    }
    try:
        df = load_team_conference_membership()
    except (FileNotFoundError, ValueError):
        df = None
    if df is not None:
        for row in df.loc[df["season"].eq(season)].itertuples():
            names[int(row.team_id)] = str(row.team_abbr).upper()
    path = f"data/raw/team_game_stats/{season}_regular_season.csv"
    if data_exists(path):
        games = data_read_csv(path, usecols=["team_id", "team_abbr"]).drop_duplicates("team_id")
        for row in games.itertuples():
            names[int(row.team_id)] = str(row.team_abbr).upper()
    return names


def opponent_group_abbrs(by_season: dict[str, list[str]]) -> list[str]:
    """Sorted abbreviations of the teams behind season-scoped group tokens."""
    abbrs: set[str] = set()
    for season, tokens in by_season.items():
        names = season_team_abbrs(season)
        for token in tokens:
            team_id = int(token.split("#", 1)[1])
            abbrs.add(names.get(team_id, str(team_id)))
    return sorted(abbrs)


def resolve_opponent_quality_teams(
    opponent_quality: dict,
    seasons: list[str],
    season_type: str,
    *,
    tokens_out: list[str] | None = None,
) -> list[str]:
    del season_type  # policy currently resolves via regular-season standings/ratings only

    definition = opponent_quality.get("definition") or {}
    metric = definition.get("metric")
    operator = definition.get("operator")
    value = definition.get("value")

    resolved: set[str] = set()

    for season in seasons:
        if metric in {"conference_rank", "win_pct", "win_pct_rank"}:
            df = load_latest_standings_snapshot(season)
        elif metric in {"def_rating_rank", "off_rating_rank"}:
            df = load_latest_team_advanced(season)
            if "team_abbr" not in df.columns and "team_id" in df.columns:
                # A ratings table keyed by team_id only ("vs top 10 defenses"
                # raised a KeyError): name the teams from that season's rows.
                names = season_team_abbrs(season)
                ids = pd.to_numeric(df["team_id"], errors="coerce")
                df["team_abbr"] = ids.map(
                    lambda team_id: names.get(int(team_id)) if pd.notna(team_id) else None
                )
                df = df.dropna(subset=["team_abbr"])
        else:
            raise ValueError(f"Unsupported opponent_quality metric: {metric}")

        if metric == "conference_rank":
            ranks = pd.to_numeric(df.get("conference_rank"), errors="coerce")
            if operator == "<=":
                mask = ranks <= float(value)
            elif operator == ">":
                mask = ranks > float(value)
            else:
                raise ValueError(f"Unsupported conference_rank operator: {operator}")
            teams = df.loc[mask, "team_abbr"]
        elif metric == "win_pct":
            win_pct = pd.to_numeric(df.get("win_pct"), errors="coerce")
            if operator == ">=":
                mask = win_pct >= float(value)
            elif operator == ">":
                mask = win_pct > float(value)
            elif operator == "<":
                mask = win_pct < float(value)
            elif operator == "<=":
                mask = win_pct <= float(value)
            else:
                raise ValueError(f"Unsupported win_pct operator: {operator}")
            teams = df.loc[mask, "team_abbr"]
        elif metric == "win_pct_rank":
            if operator != "top_n":
                raise ValueError(f"Unsupported win_pct_rank operator: {operator}")
            work = df.copy()
            work["win_pct"] = pd.to_numeric(work.get("win_pct"), errors="coerce")
            if "wins" in work.columns:
                work["wins"] = pd.to_numeric(work.get("wins"), errors="coerce")
            else:
                work["wins"] = 0
            teams = work.sort_values(
                ["win_pct", "wins", "team_abbr"],
                ascending=[False, False, True],
            ).head(int(value))["team_abbr"]
        elif metric in {"def_rating_rank", "off_rating_rank"}:
            if operator not in {"top_n", "bottom_n"}:
                raise ValueError(f"Unsupported {metric} operator: {operator}")
            column = "def_rating" if metric == "def_rating_rank" else "off_rating"
            work = df.copy()
            work[column] = pd.to_numeric(work.get(column), errors="coerce")
            work = work.dropna(subset=[column])
            # Best first: the lowest defensive rating, the highest offensive.
            best_first = metric == "def_rating_rank"
            if operator == "bottom_n":
                best_first = not best_first
            teams = work.sort_values([column, "team_abbr"], ascending=[best_first, True]).head(
                int(value)
            )["team_abbr"]
        else:
            raise ValueError(f"Unsupported opponent_quality metric: {metric}")

        if tokens_out is not None:
            if "team_id" not in df.columns:
                raise ValueError("opponent_quality season tokens need team_id")
            ids = pd.to_numeric(df.loc[teams.index, "team_id"], errors="coerce").dropna()
            tokens_out.extend(season_opponent_token(season, team_id) for team_id in ids)
        resolved.update(teams.astype(str).str.upper())

    return sorted(resolved)


def resolve_opponent_quality_tokens(
    opponent_quality: dict,
    seasons: list[str],
    season_type: str,
) -> list[str]:
    """Season-scoped tokens for teams meeting a quality bar in each season."""
    tokens: list[str] = []
    resolve_opponent_quality_teams(opponent_quality, seasons, season_type, tokens_out=tokens)
    return tokens
