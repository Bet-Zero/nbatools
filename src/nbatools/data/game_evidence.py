"""Optional, generation-bound evidence for one NBA competition.

The historical pack predates these files. An enrolled competition is authoritative
even when individual observations are absent; never fill its holes from the pack.
"""

import hashlib
import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from nbatools.data.arenas import BUILDINGS
from nbatools.data.data_source import LEGACY_GENERATION, data_generation_context, data_path
from nbatools.data.qualified_slices import RECEIPT, directory, served_paths, served_slices
from nbatools.data.verified import inventory

ROOT = "metadata/game_reference"
MAX_INDEX_BYTES = 1_000_000
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Blob = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
Positive = Annotated[int, Field(gt=0)]
Stage = Literal["group", "quarterfinal", "semifinal", "non_cup"]
REGULAR = "Regular Season"


@lru_cache(maxsize=1)
def reference():
    return json.loads(Path(__file__).with_name("game_reference.json").read_bytes())


def fingerprint(games, encoded):
    """Bind every position to an NBA final and both team IDs, independent of home status."""
    digest = hashlib.sha256()
    for game in games:
        digest.update((",".join(map(str, game)) + "\n").encode("ascii"))
    for key in sorted(encoded):
        digest.update(f"{key}:{encoded[key]}\n".encode("ascii"))
    return digest.hexdigest()


def index_path(season, kind):
    return f"{ROOT}/{directory(season, kind).name}.json"


def inputs(season, kind):
    tag = directory(season, kind).name
    return f"raw/team_game_stats/{tag}.csv", f"raw/schedule/{tag}.csv"


class _Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class Final(_Record):
    day: date
    home: Positive
    away: Positive
    points: tuple[Positive, Positive]
    neutral: bool
    periods: Annotated[int, Field(ge=4, le=14)] | None

    def key(self, gid):
        left, right = sorted(zip((self.home, self.away), self.points, strict=True))
        return (gid, self.day.isoformat(), *left, *right)


class Observation(_Record):
    """Leads and signed cumulative Q1–Q3 margins are oriented by ascending team ID."""

    blob: Blob | None
    sha256: Digest | None = None
    status: Literal[
        "seed", "matched", "partial", "rejected", "missing", "pending", "unchecked", "invalid"
    ]
    leads: tuple[int, int] | None = None
    quarters: tuple[int, int, int] | None = None
    # Retain the independent venue check separately from the score fields.
    site: Digest | None = None
    stage: Stage | None = None
    arena_id: Positive | None = None

    @model_validator(mode="after")
    def consistent(self):
        captured = self.status in ("matched", "partial", "rejected")
        scored = self.status in ("matched", "seed")
        if (
            captured != (self.sha256 is not None)
            or (self.blob is None and self.status not in ("missing", "seed", "unchecked"))
            or (self.status in ("missing", "unchecked") and self.blob is not None)
            or scored != (self.leads is not None)
            or (scored or self.status == "partial") != (self.quarters is not None)
            or (not captured and (self.site is not None or self.stage is not None))
            or (self.arena_id is not None and self.site is None)
        ):
            raise ValueError("Inconsistent game evidence provenance")
        return self


class Game(_Record):
    final: Final
    arena: str | None
    cup_stage: Stage | None
    observation: Observation

    @model_validator(mode="after")
    def check(self):
        f = self.final
        if f.home == f.away or f.points[0] == f.points[1]:
            raise ValueError("Expected two teams and a decisive final")
        if self.arena is not None and self.arena not in BUILDINGS:
            raise ValueError("Unrecognized physical venue")
        if self.cup_stage and self.observation.stage and self.cup_stage != self.observation.stage:
            raise ValueError("Conflicting tournament tags")
        q = self.observation.quarters
        if q:
            if f.periods is None:
                raise ValueError("Score states require a verified game duration")
            _, _, _, x, _, y = f.key("")
            if any(not -y <= margin <= x for margin in q):
                raise ValueError("Impossible quarter margin")
            if self.observation.leads:
                check_leads(self.observation.leads, x, y, q)
        return self


def check_leads(leads, x, y, quarters):
    margins = (0, *quarters, x - y)
    if not (
        max(margins) <= leads[0] <= x and -min(margins) <= leads[1] <= y and sum(leads) <= max(x, y)
    ):
        raise ValueError("Reported high contradicts a verified score")


class GameIndex(_Record):
    schema_version: Literal[1] = 1
    season: str
    season_type: Literal["Regular Season", "Playoffs"]
    through: date
    team_sha256: Digest
    schedule_sha256: Digest
    original_sha256: Digest
    revision: Blob | None
    summary_tree: Blob | None
    calendar_checked: bool
    boundary: tuple[date, date, date] | None
    games: dict[str, Game]

    @model_validator(mode="after")
    def check(self):
        directory(self.season, self.season_type)
        if int(self.season[-2:]) != (int(self.season[:4]) + 1) % 100:
            raise ValueError("Invalid season")
        prefix = ("002" if self.season_type == REGULAR else "004") + self.season[2:4]
        if not self.games or any(
            len(gid) != 10 or not gid.isascii() or not gid.isdigit() or not gid.startswith(prefix)
            for gid in self.games
        ):
            raise ValueError("Wrong competition or missing game identities")
        days = {g.final.day for g in self.games.values()}
        year = int(self.season[:4])
        if (
            max(days) != self.through
            or (self.summary_tree and not self.revision)
            or min(days) < date(year, 8, 1)
            or self.through >= date(year + 1, 8, 1)
            or (
                self.summary_tree
                and any(g.observation.status == "unchecked" for g in self.games.values())
            )
        ):
            raise ValueError("Invalid evidence cutoff or source revision")
        if (self.season_type != REGULAR or not self.calendar_checked) and (
            self.boundary or any(g.cup_stage for g in self.games.values())
        ):
            raise ValueError("Regular-season evidence in postseason")
        if self.boundary:
            last, event, first = self.boundary
            if (
                event in days
                or max((d for d in days if d < event), default=None) != last
                or min((d for d in days if d > event), default=None) != first
            ):
                raise ValueError("Break must have completed games on both sides")
        return self

    def encode(self):
        body = self.model_dump(mode="json")
        return (json.dumps(body, sort_keys=True, separators=(",", ":")) + "\n").encode()

    def missing(self, column, gids=None):
        def known(game):
            if column in ("leads", "quarters"):
                return self.summary_tree and getattr(game.observation, column) is not None
            return getattr(game, column) is not None

        return [gid for gid in (self.games if gids is None else gids) if not known(self.games[gid])]

    def coverage(self):
        return {
            name: len(self.games) - len(self.missing(name))
            for name in ("leads", "quarters", "arena", "cup_stage")
        }


def decode(raw: bytes):
    if len(raw) > MAX_INDEX_BYTES:
        raise ValueError("Oversized game evidence")
    value = GameIndex.model_validate_json(raw)
    if value.encode() != raw:
        raise ValueError("Noncanonical game evidence")
    return value


@lru_cache(maxsize=4)
def _parsed(raw: bytes):
    return decode(raw)


def selected(season, kind=REGULAR):
    """Only follow the request's pinned generation, including on rollback."""
    with data_generation_context() as generation:
        if generation == LEGACY_GENERATION:
            return None
        return _selected(season, kind)


def _selected(season, kind):
    files = inventory()
    path = index_path(season, kind)
    entry = files.get(path)
    if entry is None:
        return None
    if entry.size_bytes > MAX_INDEX_BYTES:
        raise ValueError("Oversized game evidence")
    with data_path(path).open("rb") as stream:
        raw = stream.read(entry.size_bytes + 1)
    if len(raw) != entry.size_bytes or hashlib.sha256(raw).hexdigest() != entry.sha256:
        raise ValueError("Game evidence checksum mismatch")
    value = _parsed(raw)
    if (directory(season, kind) / RECEIPT).as_posix() in files:
        receipt = served_slices()[season, kind]
        if (
            value.through.isoformat() != receipt["through"]
            or value.original_sha256 != receipt["source_schedule_sha256"]
        ):
            raise ValueError("Game evidence differs from the selected slice receipt")
    aliases = served_paths()
    team, schedule = (files[aliases.get(p, p)] for p in inputs(season, kind))
    if (
        (value.season, value.season_type) != (season, kind)
        or value.team_sha256 != team.sha256
        or value.schedule_sha256 != schedule.sha256
    ):
        raise ValueError("Game evidence does not match the selected generation")
    # Keep the cached dictionary private. All nested entries are frozen.
    return value.model_copy(update={"games": value.games.copy()})
