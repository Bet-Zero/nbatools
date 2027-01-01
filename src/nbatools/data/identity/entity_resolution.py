"""Entity resolution layer for players and teams.

Resolves user input (last names, nicknames, abbreviations, aliases)
to canonical player names and team abbreviations used in the data.

Resolution result types:
- ``Confident``  — exactly one match, use it
- ``Ambiguous``  — multiple candidates, surface them to the user
- ``NoMatch``    — nothing matched

The module builds a data-driven player index from CSV files so that
last-name resolution stays current with whatever seasons are loaded.
"""

from __future__ import annotations

import re
import unicodedata
from collections import OrderedDict, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from concurrent.futures import Future
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from types import MappingProxyType

import pandas as pd

from nbatools.data.data_source import (
    PLAYER_NAMES_PATH,
    DataSourceError,
    data_exists,
    data_generation_context,
    data_glob,
    data_prefetch,
    data_read_csv,
    data_source_cache_key,
    season_file_order,
    verified_generation_files,
)
from nbatools.data.identity.aliases import (
    ALL_TEAM_ABBRS,
    CURATED_PLAYER_ALIASES,
    NEVER_AUTO_RESOLVE_LAST_NAMES,
    PLAYER_FULL_NAME_ALIASES,
    PLAYER_NICKNAME_ALIASES,
    TEAM_ALIASES,
)
from nbatools.data.qualified_slices import SEASON_TYPES, served_paths
from nbatools.data.verified import read_csv as read_verified_csv

# ---------------------------------------------------------------------------
# Resolution result types
# ---------------------------------------------------------------------------


@dataclass
class ResolutionResult:
    """Result of an entity resolution attempt."""

    resolved: str | None = None
    candidates: list[str] = field(default_factory=list)
    confidence: str = "none"  # "confident" | "ambiguous" | "none"
    source: str = ""  # how it was resolved: "alias", "last_name", "nickname", etc.

    @property
    def is_confident(self) -> bool:
        return self.confidence == "confident"

    @property
    def is_ambiguous(self) -> bool:
        return self.confidence == "ambiguous"


def _no_match() -> ResolutionResult:
    return ResolutionResult(confidence="none")


def _confident(name: str, source: str) -> ResolutionResult:
    return ResolutionResult(resolved=name, candidates=[name], confidence="confident", source=source)


def _ambiguous(candidates: list[str], source: str) -> ResolutionResult:
    return ResolutionResult(candidates=sorted(candidates), confidence="ambiguous", source=source)


def _strip_accents(text: str) -> str:
    """Remove accents/diacritics from text for matching purposes."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


_LETTER_PERIOD_RE = re.compile(r"(?<=[a-z])\.")


def _normalize_for_matching(text: str) -> str:
    """Lowercase, strip accents, and erase punctuation that varies within names.

    Hyphens become spaces and periods after letters are dropped, so
    "Karl-Anthony Towns" / "karl anthony towns", "Tim Hardaway Jr." /
    "tim hardaway jr" and "P.J. Tucker" / "pj tucker" each share one key.
    Without this, the unpunctuated spelling missed the data-backed full name
    and fell through to a shorter alias inside it ("anthony" -> Carmelo
    Anthony, "tim hardaway" -> Tim Hardaway Sr.). Decimal points survive.
    """
    text = _strip_accents(text).lower().replace("-", " ")
    return " ".join(_LETTER_PERIOD_RE.sub("", text).split())


# ---------------------------------------------------------------------------
# Data-driven player index (built from CSV data)
# ---------------------------------------------------------------------------

_FALLBACK_PLAYER_NAMES: set[str] = {
    # Common names with overlapping nicknames even in sparse local datasets.
    "Anthony Edwards",
    "Bruce Brown",
    "Jaylen Brown",
}


@dataclass(frozen=True)
class _PlayerIdentityBundle:
    ids_by_name: Mapping[str, frozenset[str]]
    name_by_id: Mapping[str, str]
    last_names: Mapping[str, tuple[str, ...]]
    first_names: Mapping[str, tuple[str, ...]]
    full_names: Mapping[str, str]
    seasons_by_id: Mapping[str, frozenset[str]]
    ledger_seasons: frozenset[str]


@dataclass
class _RequestPlayerIdentity:
    bundle: _PlayerIdentityBundle | None = None


_REQUEST_PLAYER_IDENTITY: ContextVar[_RequestPlayerIdentity | None] = ContextVar(
    "request_player_identity", default=None
)
_MAX_CACHED_PLAYER_IDENTITIES = 4
_player_identities: OrderedDict[str, _PlayerIdentityBundle] = OrderedDict()
_player_identities_pending: dict[str, Future[_PlayerIdentityBundle]] = {}
_player_identity_lock = Lock()


@contextmanager
def player_identity_context() -> Iterator[None]:
    """Keep the first identity bundle used by this operation until the context exits."""
    if _REQUEST_PLAYER_IDENTITY.get() is not None:
        yield
        return
    token = _REQUEST_PLAYER_IDENTITY.set(_RequestPlayerIdentity())
    try:
        yield
    finally:
        _REQUEST_PLAYER_IDENTITY.reset(token)


def _read_identity_rows() -> tuple[Iterable[pd.DataFrame], pd.DataFrame | None]:
    """Use a valid name ledger or scan the complete declared fallback."""
    verified = verified_generation_files() is not None
    published = _read_published_player_names(verified=verified)
    if published is not None:
        # The closed-season name ledger predates qualified daily slices.
        # Their labels extend the index without treating an incomplete
        # competition as an exhaustive list for excluding ambiguous names.
        return [published, *_slice_labels()], published

    csv_paths = sorted(data_glob("raw/player_game_stats/*.csv"), key=season_file_order)
    if verified and not csv_paths:
        raise DataSourceError("Authenticated generation has no player identity inputs")
    data_prefetch(csv_paths)
    return _iter_identity_seasons(csv_paths, verified=verified), None


def _slice_labels() -> Iterator[pd.DataFrame]:
    """Use only player identities from receipt-bound, verified player boxes."""
    columns = ["season", "season_type", "player_id", "player_name"]
    for path in sorted(served_paths(), key=season_file_order):
        if not path.startswith("raw/player_game_stats/"):
            continue
        try:
            frame = read_verified_csv(path, usecols=columns, dtype=str)
        except (OSError, ValueError) as exc:
            raise DataSourceError("Qualified identity rows are unavailable") from exc
        season = Path(path).name[:7]
        if not _valid_identity_rows(frame, verified=True) or not any(
            path == f"raw/player_game_stats/{season}_{kind}.csv"
            and frame.season.eq(season).all()
            and frame.season_type.eq(competition).all()
            for competition, kind in SEASON_TYPES.items()
        ):
            raise DataSourceError("Qualified identity rows differ from their scope")
        yield frame[["player_id", "player_name"]].drop_duplicates()


def _iter_identity_seasons(
    csv_paths: Iterable[str | Path], *, verified: bool
) -> Iterator[pd.DataFrame]:
    for path in csv_paths:
        try:
            frame = data_read_csv(
                path, usecols=lambda column: column in {"player_id", "player_name"}, dtype=str
            )
        except Exception:
            if verified:
                raise
            continue
        if verified and not _valid_identity_rows(frame, verified=True):
            raise DataSourceError("Required published player season lacks complete identity rows")
        if "player_name" in frame.columns:
            yield frame


def _valid_identity_rows(frame: pd.DataFrame, *, verified: bool) -> bool:
    if not {"player_id", "player_name"} <= set(frame.columns) or frame.empty:
        return False
    return all(
        frame[key].notna().all() and frame[key].str.strip().ne("").all()
        for key in ("player_id", "player_name")
    ) and (not verified or frame["player_id"].str.fullmatch(r"[1-9][0-9]*", na=False).all())


def _read_published_player_names(*, verified: bool | None = None) -> pd.DataFrame | None:
    """Read canonical identity and spelling order from the snapshot ledger."""
    if verified is None:
        verified = verified_generation_files() is not None
    try:
        if not data_exists(PLAYER_NAMES_PATH):
            # Older manifests may omit this derived ledger. The fallback uses
            # every declared player season and fails on a required read error.
            return None
        frame = data_read_csv(PLAYER_NAMES_PATH, dtype=str)
    except Exception:
        if verified:
            raise
        return None
    if _valid_identity_rows(frame, verified=verified) and "first_seen" in frame.columns:
        order = pd.to_numeric(frame["first_seen"], errors="coerce")
        if not order.isna().any() and (
            not verified
            or (
                frame["first_seen"].str.fullmatch(r"0|[1-9][0-9]*", na=False).all()
                and order.min() == 0
                and order.max() == len(frame) - 1
                and order.is_unique
                and _ledger_season_inventory(frame)
            )
        ):
            return frame.iloc[order.argsort(kind="stable")]
    if verified:
        raise DataSourceError("Required published player name ledger is invalid")
    return None


def _preferred_spelling(previous: str | None, current: str) -> str:
    """The later spelling, unless it only drops the earlier one's accents."""
    if previous is None or previous == current:
        return current
    if _strip_accents(previous) == current:
        return previous
    return current


def _build_identity_bundle() -> _PlayerIdentityBundle:
    frames, ledger = _read_identity_rows()
    names = set(_FALLBACK_PLAYER_NAMES)
    ids_by_name: dict[str, set[str]] = {}
    name_by_id: dict[str, str] = {}
    for frame in frames:
        names.update(frame["player_name"].dropna().unique())
        if "player_id" not in frame.columns:
            continue
        pairs = frame[["player_name", "player_id"]].dropna().drop_duplicates()
        for name, player_id in pairs.itertuples(index=False):
            ids_by_name.setdefault(_normalize_for_matching(name), set()).add(player_id)
            name_by_id[player_id] = _preferred_spelling(name_by_id.get(player_id), name)
    ids = {key: frozenset(values) for key, values in ids_by_name.items()}
    first, last = _name_token_indexes(names)
    full = _build_player_full_name_index(names, ids, name_by_id)
    seasons_by_id, ledger_seasons = _player_ledger_seasons(ledger)
    return _PlayerIdentityBundle(
        ids_by_name=MappingProxyType(ids),
        name_by_id=MappingProxyType(name_by_id),
        last_names=MappingProxyType(last),
        first_names=MappingProxyType(first),
        full_names=MappingProxyType(full),
        seasons_by_id=MappingProxyType(seasons_by_id),
        ledger_seasons=ledger_seasons,
    )


def _player_ledger_seasons(
    ledger: pd.DataFrame | None,
) -> tuple[dict[str, frozenset[str]], frozenset[str]]:
    if ledger is None:
        return {}, frozenset()
    inventory = _ledger_season_inventory(ledger)
    if not inventory:
        return {}, frozenset()
    # The validated ledger already pairs IDs with seasons. One pass avoids
    # building and converting a separate DataFrame for every historical ID.
    memberships: dict[str, set[str]] = defaultdict(set)
    for player_id, season in zip(ledger["player_id"], ledger["season"].astype(str), strict=True):
        memberships[player_id].add(season)
    return {key: frozenset(values) for key, values in memberships.items()}, inventory


def _ledger_season_inventory(ledger: pd.DataFrame) -> frozenset[str]:
    if "season" not in ledger.columns:
        return frozenset()
    seasons = ledger["season"].astype(str)
    if not seasons.str.fullmatch(r"\d{4}-\d{2}").all():
        return frozenset()
    inventory = frozenset(seasons)
    if any((int(value[:4]) + 1) % 100 != int(value[5:]) for value in inventory):
        return frozenset()
    return inventory


def _get_player_identity() -> _PlayerIdentityBundle:
    request = _REQUEST_PLAYER_IDENTITY.get()
    if request is not None and request.bundle is not None:
        return request.bundle
    with data_generation_context():
        bundle = _identity_for_key(data_source_cache_key())
    if request is not None:
        request.bundle = bundle
    return bundle


def _identity_for_key(key: str) -> _PlayerIdentityBundle:
    with _player_identity_lock:
        cached = _player_identities.get(key)
        if cached is not None:
            _player_identities.move_to_end(key)
            return cached
        pending = _player_identities_pending.get(key)
        build = pending is None
        if build:
            pending = Future()
            _player_identities_pending[key] = pending
    if not build:
        return pending.result()

    try:
        bundle = _build_identity_bundle()
    except BaseException as error:
        with _player_identity_lock:
            del _player_identities_pending[key]
        pending.set_exception(error)
        raise
    with _player_identity_lock:
        _player_identities[key] = bundle
        del _player_identities_pending[key]
        if len(_player_identities) > _MAX_CACHED_PLAYER_IDENTITIES:
            _player_identities.popitem(last=False)
    pending.set_result(bundle)
    return bundle


def canonical_player_names_by_id() -> dict[str, str]:
    """One display name per player ID, preferring the most recent spelling."""
    return dict(_get_player_identity().name_by_id)


def player_ids_for_name(name: str) -> frozenset[str]:
    """Return every loaded identity for the normalized name, including collisions."""
    return _indexed_player_ids(_normalize_for_matching(name), _get_player_identity().ids_by_name)


def player_seasons_for_name(name: str, available: list[str]) -> frozenset[str] | None:
    """Narrow to the ledger's covered seasons only when it covers every candidate."""
    bundle = _get_player_identity()
    ids = _indexed_player_ids(_normalize_for_matching(name), bundle.ids_by_name)
    if not ids or not set(available).issubset(bundle.ledger_seasons):
        return None
    if not ids.issubset(bundle.seasons_by_id):
        return None
    candidates = frozenset(
        season for player_id in ids for season in bundle.seasons_by_id[player_id]
    )
    return candidates if candidates.intersection(available) else None


_NAME_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})


def _indexed_player_ids(key: str, ids_by_name: Mapping[str, frozenset[str]]) -> frozenset[str]:
    exact = ids_by_name.get(key)
    if exact:
        return exact
    # A suffix may be omitted only if the checked IDs identify a single player.
    # Return all candidates so the consumer cannot silently resolve a collision.
    if key.split() and key.split()[-1] in _NAME_SUFFIXES:
        return frozenset()
    return frozenset(
        player_id
        for stored, ids in ids_by_name.items()
        if stored.rsplit(" ", 1)[-1] in _NAME_SUFFIXES and stored.rsplit(" ", 1)[0] == key
        for player_id in ids
    )


def _name_token_indexes(
    names: Iterable[str],
) -> tuple[dict[str, tuple[str, ...]], dict[str, tuple[str, ...]]]:
    first_names: dict[str, list[str]] = {}
    last_names: dict[str, list[str]] = {}
    for name in sorted(names):
        parts = name.strip().split()
        if len(parts) < 2:
            continue
        first = _strip_accents(parts[0]).lower()
        if len(first) >= 3:
            first_names.setdefault(first, []).append(name)
        last = parts[-1]
        if last.rstrip(".").lower() in _NAME_SUFFIXES:
            if len(parts) < 3:
                continue
            last = parts[-2]
        last_names.setdefault(_strip_accents(last).lower(), []).append(name)
    return (
        {key: tuple(values) for key, values in first_names.items()},
        {key: tuple(values) for key, values in last_names.items()},
    )


def _build_player_full_name_index(
    names: Iterable[str],
    ids_by_name: Mapping[str, frozenset[str]],
    name_by_id: Mapping[str, str],
) -> dict[str, str]:
    index = {}
    for name in sorted(names):
        key = _normalize_for_matching(name)
        index[key] = _preferred_spelling(index.get(key), name)
    for key in ids_by_name:
        stem, _, suffix = key.rpartition(" ")
        if suffix not in _NAME_SUFFIXES or stem in index:
            continue
        ids = _indexed_player_ids(stem, ids_by_name)
        if len(ids) == 1:
            canonical = name_by_id.get(next(iter(ids)))
            if canonical:
                index[stem] = canonical
    return index


def _get_player_index() -> Mapping[str, tuple[str, ...]]:
    return _get_player_identity().last_names


def _get_player_full_name_index() -> Mapping[str, str]:
    return _get_player_identity().full_names


def _get_player_first_name_index() -> Mapping[str, tuple[str, ...]]:
    return _get_player_identity().first_names


def reset_player_index() -> None:
    """Clear completed entries between isolated tests."""
    with _player_identity_lock:
        _player_identities.clear()


def _normalized_alias_map(alias_map: dict[str, str]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for key, value in alias_map.items():
        normalized.setdefault(_normalize_for_matching(key), value)
    return normalized


_NORMALIZED_FULL_NAME_ALIASES = _normalized_alias_map(PLAYER_FULL_NAME_ALIASES)
_NORMALIZED_CURATED_ALIASES = _normalized_alias_map(CURATED_PLAYER_ALIASES)
_NORMALIZED_NICKNAME_ALIASES = _normalized_alias_map(PLAYER_NICKNAME_ALIASES)

# Every canonical name the curated maps resolve to, keyed by its normalized
# spelling. These are already the names those aliases answer with, so matching
# them in full adds no new identity: it only stops a shorter alias inside one
# ("anthony" in "karl anthony towns") from winning when the season data is not
# loaded or does not cover that player.
_CURATED_PLAYER_NAMES: dict[str, str] = {}
for _canonical in sorted(
    {
        *PLAYER_FULL_NAME_ALIASES.values(),
        *CURATED_PLAYER_ALIASES.values(),
        *PLAYER_NICKNAME_ALIASES.values(),
        *_FALLBACK_PLAYER_NAMES,
    }
):
    if len(_canonical.split()) >= 2:
        _CURATED_PLAYER_NAMES.setdefault(_normalize_for_matching(_canonical), _canonical)


def resolve_player(text: str) -> ResolutionResult:
    """Resolve one complete player name or alias.

    Resolution order:
    1. Curated full-name aliases (accent normalization)
    2. Data-driven exact full-name lookup
    3. Curated common-name aliases
    4. Curated nickname/acronym aliases
    5. Data-driven last-name lookup (single word)
    6. No match

    Parameters
    ----------
    text : str
        The user's text fragment that should refer to a player.
        Already expected to be lowercased / normalized.

    Returns
    -------
    ResolutionResult
        Confident if exactly one match, ambiguous if multiple,
        none if nothing matched.
    """
    q = _normalize_for_matching(text)
    if not q:
        return _no_match()

    # 1. Curated full-name aliases (handles accent variants)
    if q in _NORMALIZED_FULL_NAME_ALIASES:
        return _confident(_NORMALIZED_FULL_NAME_ALIASES[q], source="full_name_alias")

    # 2. Data-backed exact full-name lookup. This must precede nickname
    # aliases so a full name like "Anthony Edwards" is not captured by the
    # broader single-token "anthony" alias.
    full_name_match = _get_player_full_name_index().get(q)
    if full_name_match:
        return _confident(full_name_match, source="full_name")

    # 2b. A curated canonical name in full ("karl anthony towns") is that
    # player even when the loaded data does not cover them.
    if q in _CURATED_PLAYER_NAMES:
        return _confident(_CURATED_PLAYER_NAMES[q], source="full_name_alias")

    # 3. Curated common-name aliases
    alias_match = _NORMALIZED_CURATED_ALIASES.get(q)
    if alias_match:
        return _confident(alias_match, source="alias")

    # 4. Curated nickname / acronym aliases
    nickname_match = _NORMALIZED_NICKNAME_ALIASES.get(q)
    if nickname_match:
        return _confident(nickname_match, source="nickname")

    # 5. Data-driven last-name lookup
    # Only attempt for single words or clear last-name patterns
    words = q.split()
    if len(words) == 1:
        last_name = words[0]
        if last_name not in NEVER_AUTO_RESOLVE_LAST_NAMES:
            index = _get_player_index()
            candidates = index.get(last_name, [])
            if len(candidates) == 1:
                return _confident(candidates[0], source="last_name")
            if len(candidates) > 1:
                return _ambiguous(candidates, source="last_name")

    # 6. Data-driven first-name lookup (single word). A unique first name
    # ("shai") identifies its player as well as a unique last name does;
    # shared first names ("anthony") stay ambiguous and never auto-resolve.
    if len(words) == 1:
        first_name = words[0]
        index = _get_player_first_name_index()
        candidates = index.get(first_name, [])
        if len(candidates) == 1:
            return _confident(candidates[0], source="first_name")
        if len(candidates) > 1:
            return _ambiguous(candidates, source="first_name")

    return _no_match()


def player_last_name_candidates(word: str) -> list[str]:
    """Every data player whose last name is ``word`` (shared names included)."""
    return list(_get_player_index().get(_normalize_for_matching(word), []))


def resolve_team(text: str) -> ResolutionResult:
    """Resolve one complete team name, alias or abbreviation."""
    key = " ".join(text.lower().split())
    if key.upper() in ALL_TEAM_ABBRS:
        return _confident(key.upper(), source="abbreviation")
    if key in TEAM_ALIASES:
        return _confident(TEAM_ALIASES[key], source="team_alias")
    return _no_match()
