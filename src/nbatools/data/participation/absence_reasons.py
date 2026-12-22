"""Source-reported absence reasons, separate from binary participation and health."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter

import pandas as pd

from nbatools.data.data_source import (
    data_exists,
    data_generation_context,
    data_path,
    data_source_cache_key,
)
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.development_data import selected_snapshot
from nbatools.data.identity.players import player_name_mask
from nbatools.data.participation import observations as participation

DIRECTORY = "raw/player_game_absence_reasons/"
SOURCES = "raw/player_game_absence_reason_sources/"
COLUMNS = (
    "game_id",
    "game_date",
    "season",
    "season_type",
    "team_id",
    "player_id",
    "player_name",
    "reported_reason",
    "reason_text",
    "source_kind",
    "source_url",
    "source_sha256",
    "source_locator",
    "identity_source_sha256",
    "coverage_scope",
)
SCOPE = "listed_player_reported_reason_only"
BASIS = "officially reported Rest"


class ReasonCoverageError(ValueError):
    """A requested reported reason cannot be qualified over the selected population."""


def classify_reason(text: str, source_kind: str | None = None) -> str:
    """Admit recognized source reason codes; unfamiliar free text stays unknown."""
    state = re.match(
        r"^(?:INACTIVE|DNP|DND|NWT|DID NOT PLAY|DID NOT DRESS)\s*-\s*",
        text.strip(),
        flags=re.I,
    )
    # Traditional comments are free text. Their state prefix and recognized
    # reason code must both be explicit; source authenticity alone is not a code.
    if source_kind == "nba_stats_structured_archive" and state is None:
        return "unknown"
    value = text.strip()[state.end() :] if state else text.strip()
    value = " ".join(value.split()).casefold()
    if value == "rest":
        return "reported_rest"
    if re.search(r"\brest(?:ed|ing)?\b", value):
        return "unknown"  # Mixed Rest/medical wording does not prove either code.
    if value in {
        "personal",
        "personal reasons",
        "league suspension",
        "suspension",
        "coach's decision",
        "coaches decision",
    } or re.fullmatch(r"injury/illness\s*-\s*\S.*", value):
        return "reported_other"
    return "unknown"


def key(row):
    return ":".join(str(int(row[field])) for field in ("game_id", "team_id", "player_id"))


def row_digest(row):
    payload = {field: str(row[field]) for field in COLUMNS}
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def validate_rows(frame, ledger, *, source_entry):
    if set(frame.columns) != set(COLUMNS) or frame.empty:
        raise ValueError("Incomplete reported-reason observation schema")
    for col in ("game_id", "team_id", "player_id"):
        participation._ids(frame[col])
    if frame.duplicated(["game_id", "player_id"]).any():
        raise ValueError("Duplicate or conflicting reported-reason identity")
    if (
        not frame.coverage_scope.eq(SCOPE).all()
        or not frame.reported_reason.isin(["reported_rest", "reported_other", "unknown"]).all()
    ):
        raise ValueError("Invalid reported-reason observation scope/state")
    if set(ledger) != {key(row) for row in frame.to_dict("records")}:
        raise ValueError("Reported-reason lineage does not match observations")
    for row in frame.to_dict("records"):
        record = ledger[key(row)]
        if (
            record["row_sha256"] != row_digest(row)
            or classify_reason(row["reason_text"], row["source_kind"]) != row["reported_reason"]
        ):
            raise ValueError("Reported-reason row differs from qualified lineage")
        for field in ("source_sha256", "identity_source_sha256"):
            if re.fullmatch(r"[a-f0-9]{64}", row[field]) is None:
                raise ValueError("Invalid reported-reason source digest")
        if row["source_kind"] not in {"nba_official_finalbox", "nba_stats_structured_archive"}:
            raise ValueError("Unqualified reported-reason source kind")
        for field in ("source_file", "source_receipt"):
            item = record[field]
            if (
                not item["path"].startswith(SOURCES)
                or "/" in item["path"][len(SOURCES) :]
                or ".." in item["path"]
            ):
                raise ValueError("Invalid reported-reason retained source path")
            if source_entry(item["path"]) != item:
                raise ValueError("Reported-reason source binding differs from immutable manifest")
        if record["source_file"]["sha256"] != row["source_sha256"]:
            raise ValueError("Reported-reason original source digest mismatch")


def load_observations(seasons, season_type):
    def load():
        frames = []
        with data_generation_context() as generation:
            manifest = None
            snapshot = selected_snapshot()
            for season in seasons:
                suffix = f"{season}_{season_type.lower().replace(' ', '_')}.csv"
                relative = DIRECTORY + suffix
                ledger_path = relative.removesuffix(".csv") + ".imports.json"
                if not data_exists("data/" + relative) and not data_exists("data/" + ledger_path):
                    continue
                if snapshot is None and manifest is None:
                    manifest = json.loads(
                        data_path("data/metadata/generation_manifest.json").read_bytes()
                    )
                    if manifest["generation_id"] != generation:
                        raise ValueError("Reported-reason manifest generation differs")
                    entries = {r["path"]: r for r in manifest["files"]}
                    if len(entries) != len(manifest["files"]):
                        raise ValueError("Duplicate reported-reason manifest paths")

                def source_entry(path):
                    if snapshot is None:
                        # Lineage certifies the logical file. The storage
                        # resolver binds and verifies its physical origin.
                        return {
                            key: value
                            for key, value in entries[path].items()
                            if key != "storage_generation"
                        }
                    # The explicit local selector already authenticates the entire
                    # provisional inventory. Do not invent a production generation
                    # manifest or relax any original/identity lineage requirements.
                    relative = "data/" + path
                    if relative not in snapshot.files:
                        raise ValueError("Unmanifested reported-reason dependency")
                    raw = data_path(relative).read_bytes()
                    return dict(path=path, sha256=snapshot.files[relative], size_bytes=len(raw))

                def verified(path):
                    try:
                        item = source_entry(path)
                    except KeyError:
                        raise ValueError("Unmanifested reported-reason dependency")
                    raw = data_path("data/" + path).read_bytes()
                    if (
                        len(raw) != item["size_bytes"]
                        or hashlib.sha256(raw).hexdigest() != item["sha256"]
                    ):
                        raise ValueError("Reported-reason bytes differ from immutable manifest")
                    return raw

                import io

                frame = pd.read_csv(
                    io.BytesIO(verified(relative)), dtype=str, keep_default_na=False
                )
                ledger = json.loads(verified(ledger_path))
                validate_rows(frame, ledger, source_entry=source_entry)
                if not (frame.season.eq(season) & frame.season_type.eq(season_type)).all():
                    raise ValueError("Reported-reason season/type mismatch")
                # Whether he missed the game comes from the box scores; a reason row only says why.
                for col in ("game_id", "team_id", "player_id"):
                    frame[col] = participation._ids(frame[col])
                frames.append(frame)
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)

    return FRAME_CACHE.get_or_load(
        ("reported_absence_reasons", data_source_cache_key(), tuple(seasons), season_type), load
    )


def validate_identity_bindings(frame, ledger, binary, imports):
    from nbatools.pipeline.pull_player_game_availability import _game_digest

    for row in frame.to_dict("records"):
        group = binary.loc[pd.to_numeric(binary.game_id).eq(int(row["game_id"]))]
        observed = group.loc[
            pd.to_numeric(group.team_id).eq(int(row["team_id"]))
            & pd.to_numeric(group.player_id).eq(int(row["player_id"]))
        ]
        record = ledger[key(row)]
        if (
            len(observed) != 1
            or observed.participation_state.item() != "did_not_play"
            or observed.game_date.item() != row["game_date"]
            or observed.source_sha256.item() != row["identity_source_sha256"]
            or not player_name_mask(observed, row["player_name"]).all()
        ):
            raise ValueError("Reported reason lacks qualified same-game DNP identity")
        imported = imports[str(int(row["game_id"]))]
        if imported != record["identity_import"] or imported["sha256"] != _game_digest(group):
            raise ValueError("Reported-reason DNP import lineage changed")


def filter_reported_rest(
    candidates, name, seasons, season_type, *, opponent_context=False, evidence=None
):
    if " and " in name.casefold():
        raise ValueError("Reported-rest conditions require one scalar absent player")
    scope = ["game_id", "team_id", "game_date"]
    if opponent_context:
        scope.append("opponent_team_id")
    population = candidates.drop_duplicates(scope)
    evidence = {} if evidence is None else evidence
    evidence.update(
        basis=BASIS,
        complete=False,
        requested_games=len(population),
        qualified_nonparticipations=0,
        reported_rest=0,
        reported_other=0,
        unknown=0,
    )
    from nbatools.data.participation import box_scores as box

    try:
        # Box scores establish whether the player missed the game.
        # Only the official report can establish why.
        chosen = box.select_games(
            population,
            [(name, False)],
            seasons,
            season_type,
            side="auto" if opponent_context else "team",
            while_on_team=True,
        )
        observations = load_observations(seasons, season_type)
    except (ValueError, FileNotFoundError, KeyError) as exc:
        raise ReasonCoverageError(f"Reported-rest source qualification failed: {exc}") from exc
    if chosen.left_out:
        evidence["unknown"] = chosen.left_out
        raise ReasonCoverageError(f"Incomplete box-score coverage of {name}'s missed games")
    # Never on the team: he missed none of its games, so none were rest.
    absent = population.iloc[:0] if chosen.never_on_team else chosen.games
    evidence["qualified_nonparticipations"] = len(absent)
    matching = observations.loc[player_name_mask(observations, name)]
    keep, counts = [], Counter()
    for row in absent.itertuples():
        sides = [int(row.team_id)]
        if opponent_context:
            sides.append(int(row.opponent_team_id))
        facts = matching.loc[matching.game_id.eq(int(row.game_id)) & matching.team_id.isin(sides)]
        if (
            len(facts) != 1
            or pd.Timestamp(facts.game_date.item()).date() != pd.Timestamp(row.game_date).date()
        ):
            counts["unknown"] += 1
            continue
        state = facts.reported_reason.item()
        counts[state] += 1
        if state == "reported_rest":
            keep.append((int(row.game_id), int(row.team_id)))
    evidence.update(
        {state: counts[state] for state in ("reported_rest", "reported_other", "unknown")}
    )
    if counts["unknown"]:
        raise ReasonCoverageError(f"Incomplete officially reported Rest reason coverage for {name}")
    evidence["complete"] = True
    rest_keys = set(keep)
    result = candidates.loc[
        [(int(g), int(t)) in rest_keys for g, t in zip(candidates.game_id, candidates.team_id)]
    ].copy()
    result.attrs["reported_reason_coverage"] = evidence.copy()
    return result


def coverage_note(coverage):
    if not coverage.get("complete"):
        return (
            "Officially reported Rest coverage is incomplete; no Rest total is established. "
            f"Unknown selected nonparticipations: {coverage.get('unknown', 'unavailable')}."
        )
    return (
        f"Officially reported Rest: {coverage.get('reported_rest', 0)} Rest, "
        f"{coverage.get('reported_other', 0)} reported other, "
        f"{coverage.get('unknown', 0)} unknown among "
        f"{coverage.get('qualified_nonparticipations', 0)} qualified nonparticipations "
        f"in {coverage.get('requested_games', 0)} selected games. "
        "Reported reasons do not establish clinical or healthy status."
    )


def reported_rest(player_id: int, games: pd.DataFrame) -> pd.Series:
    """Same-side reported reason only. Independently require membership and absence.

    A nullable result prevents an unreported or mixed reason from being counted
    as "other". Match by ID, including for name variants and departed players.
    """
    if games.empty:
        return pd.Series(index=games.index, dtype="boolean")
    fields = ["game_id", "team_id", "game_date", "season", "season_type"]
    with data_generation_context():
        parts = [
            load_observations(sorted(group.season.unique()), kind)
            for kind, group in games.groupby("season_type")
        ]
        observations = pd.concat(parts, ignore_index=True)
    person = observations.loc[
        observations.player_id.eq(player_id), [*fields, "reported_reason"]
    ].copy()
    if person.empty:
        return pd.Series(pd.NA, index=games.index, dtype="boolean")

    def keys(rows):
        return pd.MultiIndex.from_frame(
            rows[fields].assign(
                game_id=pd.to_numeric(rows.game_id),
                game_date=pd.to_datetime(rows.game_date).dt.normalize(),
            )
        )

    values = person.reported_reason.map({"reported_rest": True, "reported_other": False}).astype(
        "boolean"
    )
    values.index = keys(person)
    joined = values.reindex(keys(games))
    joined.index = games.index
    return joined
