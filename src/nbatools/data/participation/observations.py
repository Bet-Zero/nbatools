"""Whole-game participation from qualified game-day observations, never omission."""

from __future__ import annotations

import re

import pandas as pd

from nbatools.data.data_source import data_exists, data_read_csv, data_source_cache_key
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.identity.entity_resolution import (
    ResolutionResult,
    canonical_player_names_by_id,
    player_ids_for_name,
)
from nbatools.data.identity.players import player_name_key, player_name_mask

_KEYS = ["game_id", "team_id", "player_id"]
_OFFICIAL_REPORT = r"nba_official_finalbox:[0-9]{8}_[A-Z]{4,6}"
_REQUIRED = [
    *_KEYS,
    "game_date",
    "season",
    "season_type",
    "player_name",
    "participation_state",
    "coverage_scope",
    "source",
    "source_sha256",
]


def _ids(values: pd.Series) -> pd.Series:
    numbers = pd.to_numeric(values, errors="coerce")
    if numbers.isna().any() or (numbers <= 0).any() or (numbers % 1 != 0).any():
        raise ValueError("Invalid identity in player-game participation evidence")
    return numbers.astype("int64")


def has_inactive_reports(seasons: list[str], season_type: str) -> bool:
    """The separate season archive is distinct from game-day reports."""
    return season_type == "Regular Season" and any(
        data_exists(f"data/raw/player_game_inactive/{season}_regular_season.{suffix}")
        for season in seasons
        for suffix in ("csv", "source.json")
    )


def load_observations(
    seasons: list[str], season_type: str, *, include_inactive: bool = True
) -> pd.DataFrame:
    """Batch verified reports. Separate inactive-only ledgers cannot add clock evidence."""
    frames = []
    for season in seasons:

        def load(season=season):
            safe = season_type.lower().replace(" ", "_")
            path = f"data/raw/player_game_availability/{season}_{safe}.csv"
            if not data_exists(path):
                return pd.DataFrame(columns=_REQUIRED)
            rows = data_read_csv(path)
            if not set(_REQUIRED).issubset(rows.columns):
                raise ValueError("Incomplete player-game participation evidence schema")
            rows = rows.copy()
            for col in _KEYS:
                rows[col] = _ids(rows[col])
            if rows.duplicated(["game_id", "player_id"]).any():
                raise ValueError("Duplicate player-game participation observations")
            if not (rows.season.eq(season) & rows.season_type.eq(season_type)).all():
                raise ValueError("Player-game participation scope mismatch")
            if not rows.participation_state.isin(["played", "did_not_play", "unknown"]).all():
                raise ValueError("Invalid player-game participation state")
            if not (
                rows.coverage_scope.eq("listed_player_rows_only")
                & rows.source.astype(str).str.fullmatch(
                    rf"(?:{_OFFICIAL_REPORT}|nba_stats_structured_archive:[a-f0-9]{{40}}:[0-9]{{10}})"
                )
                & rows.source_sha256.astype(str).str.fullmatch(r"[0-9a-f]{64}")
            ).all():
                raise ValueError(
                    "Player-game participation lacks retained qualified source evidence"
                )
            archive = rows.source.str.startswith("nba_stats_structured_archive:")
            if (
                archive & rows.source.str[-10:].ne(rows.game_id.astype(str).str.zfill(10))
            ).any() or (
                ~archive
                & rows.source.str.split(":")
                .str[-1]
                .str[:8]
                .ne(pd.to_datetime(rows.game_date).dt.strftime("%Y%m%d"))
            ).any():
                raise ValueError("Participation source does not match its game")
            return rows

        key = ("player_game_availability", data_source_cache_key(), season_type, season)
        frames.append(FRAME_CACHE.get_or_load(key, load))
    rows = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=_REQUIRED)
    if not include_inactive or not has_inactive_reports(seasons, season_type):
        return rows
    from nbatools.pipeline.structured_participation import (
        load_season_inactive,
        validate_inactive_overlap,
    )

    inactive = load_season_inactive(seasons)
    validate_inactive_overlap(rows, inactive)
    # Keep every existing observation/clock authority. The separate season
    # dataset supplies explicit missing keys, never replacement game packets.
    known = set(zip(rows.game_id, rows.player_id))
    extra = inactive.loc[[key not in known for key in zip(inactive.game_id, inactive.player_id)]]
    return pd.concat([rows, extra], ignore_index=True)


def _listing(comment) -> str:
    """Use explicit listing codes only. Never repeat free text or infer a medical cause."""
    code = str(comment).partition("-")[0].strip().upper()
    return {
        "INACTIVE": "inactive",
        "DND": "did_not_dress",
        "DID NOT DRESS": "did_not_dress",
        "NWT": "not_with_team",
        "NOT WITH TEAM": "not_with_team",
    }.get(code, "did_not_play")


def box_nonparticipants(
    players: pd.DataFrame, reports: pd.DataFrame
) -> dict[int, dict[int, tuple[str, str]]]:
    """Return additional explicit DNPs on this final, never a roster subtraction.

    Existing box credits (including unresolved participation) always remain
    with the original row. A conflicting report cannot supply a second line.
    """
    on_game = reports.loc[reports.game_id.eq(int(players.game_id.iat[0]))]
    absent = on_game.loc[on_game.participation_state.eq("did_not_play")]
    if absent.empty:
        return {}
    teams = players.drop_duplicates("team_id").set_index("team_id").team_abbr
    minutes = absent.get("source_minutes", pd.Series(dtype=float))
    if (
        len(on_game) > 80
        or on_game.player_id.duplicated().any()
        or not pd.to_datetime(absent.game_date).eq(players.game_date.iat[0]).all()
        or not absent.team_id.isin(teams.index).all()
        or ("team_abbr" in absent and not absent.team_abbr.eq(absent.team_id.map(teams)).all())
        or not absent.player_name.map(lambda s: isinstance(s, str) and bool(s.strip())).all()
        or not minutes.dropna().astype(float).eq(0).all()
    ):
        raise ValueError("Unverified game-day nonparticipants")
    listed = players.set_index("player_id")
    additional: dict[int, dict[int, tuple[str, str]]] = {}
    for row in absent.itertuples():
        if row.player_id in listed.index:
            original = listed.loc[row.player_id]
            if original.team_id != row.team_id or original.participation != "did_not_play":
                raise ValueError("Nonparticipant contradicts original final")
            continue
        additional.setdefault(int(row.team_id), {})[int(row.player_id)] = (
            row.player_name,
            _listing(getattr(row, "source_comment", None)),
        )
    return additional


def resolve_observed_name(phrase: str, seasons: list[str], season_type: str) -> ResolutionResult:
    """Recognize an exact listed full name only for a participation condition.

    An inactive player may have no appearance rows. Recognizing that identity
    proves neither their state nor their team in another game; execution still
    requires qualified observations for every candidate. Never extend the global
    primary-player index or guess an inactive player's surname/first name.
    """
    key = player_name_key(phrase)
    if len(key.split()) < 2:
        return ResolutionResult()
    try:
        rows = load_observations(seasons, season_type)
    except (ValueError, FileNotFoundError):
        # Interpretation happens before the execution error boundary. An
        # unqualified ledger must remain unresolved, not escape as an exception
        # or fall back to a different player sharing a surname.
        return ResolutionResult(confidence="ambiguous", source="participation_unavailable")
    matched = rows.loc[player_name_mask(rows, phrase)]
    if matched.empty:
        return ResolutionResult()
    names = sorted(set(matched.player_name.astype(str)))
    ids = set(matched.player_id.astype(str)) | set(player_ids_for_name(phrase))
    if len(ids) != 1:
        return ResolutionResult(candidates=names, confidence="ambiguous", source="participation")
    canonical = canonical_player_names_by_id().get(next(iter(ids)))
    # Preserve exact observed-name matching for spellings with different keys.
    if canonical and player_name_key(canonical) == key:
        names = [canonical]
    return ResolutionResult(
        resolved=names[0], candidates=names, confidence="confident", source="participation"
    )


def qualified_report_observation(
    candidate: pd.Series, player: str, seasons: list[str], season_type: str
) -> pd.Series:
    """One retained report identity on the selected original game and actual side."""
    rows = load_observations(seasons, season_type)
    matching = rows.loc[player_name_mask(rows, player)]
    ids = set(matching.player_id) | {
        int(value) for value in player_ids_for_name(player) if str(value).isdigit()
    }
    rows = rows.loc[rows.player_id.isin(ids)]
    if rows.player_id.nunique() != 1:
        raise ValueError(f"Unavailable or ambiguous precise minutes identity for {player}")
    rows = rows.loc[
        rows.game_id.eq(int(candidate.game_id))
        & rows.team_id.isin([int(candidate.team_id), int(candidate.opponent_team_id)])
        & pd.to_datetime(rows.game_date).dt.date.eq(pd.Timestamp(candidate.game_date).date())
    ]
    if len(rows) != 1:
        raise ValueError(f"No qualified precise report time for {player} on the original game")
    return rows.iloc[0]


def rounded_zero_participation(
    listed: pd.DataFrame, seasons: list[str], season_type: str
) -> pd.Series:
    """Resolve rounded-zero rows against qualified reports for the same side and date."""
    from nbatools.data.participation.clocks import report_clocks

    try:
        reports = load_observations(seasons, season_type, include_inactive=False)
    except (FileNotFoundError, ValueError):
        return pd.Series("unknown", index=listed.index)
    return report_clocks(listed.assign(minutes=0), reports).participation


def qualified_report_seconds(
    candidate: pd.Series, player: str, seasons: list[str], season_type: str, *, played: bool
) -> int | None:
    """Exact report time AFTER protected participation qualification on this game.

    Positive appearance minutes can qualify play, but cannot substitute for
    precise report time. Resolve the actual side from this game's observation.
    """
    import math

    row = qualified_report_observation(candidate, player, seasons, season_type)
    if row.participation_state != ("played" if played else "did_not_play"):
        raise ValueError(f"Conflicting report participation state for {player}")
    raw_minutes = row.get("source_minutes")
    if not played:
        if raw_minutes is None or pd.isna(raw_minutes) or str(raw_minutes).strip() == "":
            return None
        try:
            value = float(raw_minutes)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Unqualified DNP report time for {player}") from exc
        if not math.isfinite(value) or value != 0:
            raise ValueError(f"DNP conflicts with report time for {player}")
        return None
    if not re.fullmatch(_OFFICIAL_REPORT, str(row.get("source", ""))):
        # Positive structured participation does not certify original-scorer
        # MM:SS precision. Explicit DNP above needs no clock to prove No.
        raise ValueError(f"No qualified precise report time for {player} on the original game")
    try:
        minutes = float(raw_minutes)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"No qualified precise report time for {player} on the original game"
        ) from exc
    if row.participation_state != "played" or not math.isfinite(minutes) or minutes <= 0:
        raise ValueError(f"No qualified positive report time for {player} on the original game")
    seconds = minutes * 60
    if round(seconds) <= 0 or not math.isclose(seconds, round(seconds), rel_tol=0.0, abs_tol=1e-8):
        raise ValueError(f"Report time for {player} does not have qualified whole-second precision")
    return round(seconds)
