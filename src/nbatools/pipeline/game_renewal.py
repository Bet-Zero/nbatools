"""Reconcile optional research evidence with an already qualified competition.

The inputs here are local bytes, not "latest" data. The existing qualification,
manifest, release and restore mechanisms retain ownership of the generation.
"""

import base64
import hashlib
import io
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

import pandas as pd

from nbatools.data.arenas import BY_SOURCE_NAME
from nbatools.data.game_evidence import (
    REGULAR,
    Final,
    Game,
    GameIndex,
    Observation,
    fingerprint,
    inputs,
    reference,
)
from nbatools.data.qualified_slices import RECEIPT, _validate_receipt, directory
from nbatools.data.validation.source_invariants import (
    OVERTIME_TEAM_MINUTES,
    REGULATION_TEAM_MINUTES,
    expected_game_terminal_states,
)
from nbatools.pipeline.game_observations import (
    RECENT_SITES,
    break_dates,
    cup_stages,
    document,
    observe,
    site_key,
)
from nbatools.pipeline.official_schedule import validate_schedule_team_coverage

# One-time adoption of the independently compiled daily partitions. The pinned
# V3 directory at e4eb6da6494a28341a2b549e4359ede2962553c9 is the change detector,
# not the authority for these values (including its missing and disputed boxes).
SEED_TREE = "04c1c17b96032331dbf49829d1b4296f5afd022e"
SEED_SCOPE = ("2026-27", REGULAR)
SHA = re.compile(r"[0-9a-f]{40}")
MAX_BOX_BYTES = 256_000


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class Target:
    season: str
    kind: str
    through: date
    revision: str | None
    team_sha256: str
    schedule_sha256: str
    original_sha256: str
    finals: dict[str, Final]
    sites: dict[str, tuple[str, str]]

    @property
    def year(self):
        return int(self.season[:4]) + 1

    @property
    def scope(self):
        return self.season, self.kind


def _site(name, city):
    return tuple(s if isinstance(s, str) else "" for s in (name, city))


def target_from_tables(season, kind, through, revision, team_bytes, schedule_bytes):
    """Recheck the exact final population, including neutral designations."""
    directory(season, kind)
    if revision is not None and not SHA.fullmatch(revision):
        raise ValueError("Full source revision required")
    team = pd.read_csv(io.BytesIO(team_bytes))
    schedule = pd.read_csv(io.BytesIO(schedule_bytes))
    if any(
        not f.season.eq(season).all() or not f.season_type.eq(kind).all() for f in (team, schedule)
    ):
        raise ValueError("Evidence scope differs")
    if "schedule_source" not in schedule:
        raise ValueError("Require official schedule evidence")
    validate_schedule_team_coverage(schedule, team, season_type=kind)
    terminals = expected_game_terminal_states(team)
    sides = {(int(r.game_id), r.team_id): r for r in team.itertuples()}
    finals, sites = {}, {}
    for g in schedule.loc[schedule.source_game_status.eq(3)].itertuples():
        gid = str(int(g.game_id)).zfill(10)
        home, away = int(g.source_home_team_id), int(g.source_away_team_id)
        h, a = (sides[int(g.game_id), t] for t in (home, away))
        neutral = bool(g.source_is_neutral)
        if (
            g.neutral_site != int(neutral)
            or g.home_away_designation_trusted != int(not neutral)
            or (h.is_home, h.is_away, a.is_home, a.is_away)
            != (int(not neutral), 0, 0, int(not neutral))
        ):
            raise ValueError("Team and schedule site designations differ")
        # Share the existing final-state check with event qualification and
        # the three-minute LeagueGameFinder rounding bound with daily_data_trial.
        periods = terminals[str(int(g.game_id))].final_period
        if periods:
            expected = REGULATION_TEAM_MINUTES + OVERTIME_TEAM_MINUTES * (periods - 4)
            if not all(abs(r.minutes - expected) <= 3 for r in (h, a)):
                periods = None
        sites[gid] = _site(g.arena, g.city)
        finals[gid] = Final(
            day=date.fromisoformat(g.game_date),
            home=home,
            away=away,
            points=(int(g.home_score), int(g.away_score)),
            neutral=neutral,
            periods=periods,
        )
    if not finals or max(f.day for f in finals.values()) != through:
        raise ValueError("Final coverage differs from receipt cutoff")
    return Target(
        season,
        kind,
        through,
        revision,
        digest(team_bytes),
        digest(schedule_bytes),
        schedule.schedule_source_sha256.iloc[0],
        finals,
        sites,
    )


def slice_target(stage, season, kind=REGULAR):
    """Use only the two receipt-bound tables in the candidate, never a root fallback."""
    folder = stage / directory(season, kind)
    receipt = document((folder / RECEIPT).read_bytes())
    bound = _validate_receipt(receipt, season, kind)
    bodies = []
    for path in inputs(season, kind):
        raw = (folder / path).read_bytes()
        if digest(raw) != bound[path]:
            raise ValueError("Candidate changed after qualification")
        bodies.append(raw)
    target = target_from_tables(
        season,
        kind,
        date.fromisoformat(receipt["through"]),
        receipt.get("current_inputs", {}).get("revision"),
        *bodies,
    )
    if target.original_sha256 != receipt["source_schedule_sha256"]:
        raise ValueError("Schedule original differs from receipt")
    return target


@dataclass(frozen=True)
class Box:
    blob: str
    size: int

    def verify(self, raw):
        if (
            len(raw) != self.size
            or self.size > MAX_BOX_BYTES
            or (
                hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
                != self.blob
            )
        ):
            raise ValueError("Summary differs from pinned blob")


@dataclass(frozen=True)
class Inventory:
    revision: str
    tree: str
    boxes: dict[str, Box]

    @classmethod
    def from_entries(cls, revision, tree, entries):
        """Bind complete flat directory membership, including removals and non-league games."""
        if not SHA.fullmatch(revision) or not SHA.fullmatch(tree):
            raise ValueError("Unpinned source tree")
        content, boxes = bytearray(), {}
        for name, entry in sorted(entries.items()):
            blob, size = entry["sha"], entry["size"]
            if (
                not re.fullmatch(r"[0-9]{10}\.json", name)
                or entry["path"] != name
                or entry["mode"] != "100644"
                or entry["type"] != "blob"
                or not SHA.fullmatch(blob)
                or type(size) is not int
                or size < 0
            ):
                raise ValueError("Invalid summary inventory")
            content.extend(f"100644 {name}\0".encode() + bytes.fromhex(blob))
            boxes[name[:-5]] = Box(blob, size)
        if (
            hashlib.sha1(b"tree " + str(len(content)).encode() + b"\0" + content).hexdigest()
            != tree
        ):
            raise ValueError("Incomplete or substituted directory")
        return cls(revision, tree, boxes)


def _seed(target, baseline):
    if not baseline:
        return {}
    if baseline.tree != SEED_TREE or target.scope != SEED_SCOPE:
        raise ValueError("Wrong bootstrap inventory")
    days = reference()["games"][target.season][target.kind]["days"]
    grouped = defaultdict(list)
    for gid, final in sorted(target.finals.items()):
        grouped[final.day.isoformat()].append(final.key(gid))
    result = {}
    for day, games in grouped.items():
        block = days.get(day)
        if not block or fingerprint(games, block["columns"]) != block["sha256"]:
            continue
        leads, quarters = (
            base64.b64decode(block["columns"][field], validate=True)
            for field in ("leads", "quarters")
        )
        for i, (gid, *_) in enumerate(games):
            if target.finals[gid].periods is None:
                continue
            pin = baseline.boxes.get(gid)
            result[gid] = Observation(
                status="seed",
                blob=pin.blob if pin else None,
                leads=tuple(leads[2 * i : 2 * i + 2]),
                quarters=tuple(v - 128 for v in quarters[3 * i : 3 * i + 3]),
            )
    return result


def _calendar(target, schedule):
    if schedule is None:
        return None, {}
    if digest(schedule) != target.original_sha256:
        raise ValueError("Unmatched schedule original")
    if target.kind != REGULAR:
        return None, {}
    source = document(schedule)["leagueSchedule"]
    if source["seasonYear"] != target.season or source["leagueId"] != "00":
        raise ValueError("Wrong schedule league or season")
    games = [g for d in source["gameDates"] for g in d["games"]]
    actual = [g for g in games if g["gameId"].startswith("002") and g["gameStatus"] == 3]
    if len(actual) != len(target.finals) or {g["gameId"] for g in actual} != target.finals.keys():
        raise ValueError("Different schedule cutoff")
    for g in actual:
        gid = g["gameId"]
        f = target.finals[gid]
        if (
            g["gameDateEst"][:10] != f.day.isoformat()
            or (g["homeTeam"]["teamId"], g["awayTeam"]["teamId"]) != (f.home, f.away)
            or (g["homeTeam"]["score"], g["awayTeam"]["score"]) != f.points
            or g["isNeutral"] is not f.neutral
            or _site(g.get("arenaName"), g.get("arenaCity")) != target.sites[gid]
        ):
            raise ValueError("Schedule facts differ")
    return break_dates(games, target.finals, target.season), cup_stages(games, target.finals)


def _venues(target, observations):
    """Require a reviewed building name; quarantine conflicting site identities."""
    by_id = defaultdict(set)
    result = {}
    for gid, (name, city) in target.sites.items():
        record = observations[gid]
        key = site_key(name, city)
        building = BY_SOURCE_NAME.get(name.casefold())
        # A historical alias alone cannot identify a contemporary site.
        if building not in RECENT_SITES:
            continue
        expected_city, expected_id = RECENT_SITES[building]
        if city.casefold() != expected_city.casefold() or (record.site and key != record.site):
            continue
        if record.arena_id:
            by_id[record.arena_id].add(key)
            if expected_id and expected_id != record.arena_id:
                continue
        result[gid] = building
    return {
        gid: name
        for gid, name in result.items()
        if len(by_id.get(observations[gid].arena_id, ())) <= 1
    }


def reconcile(target, *, schedule, previous=None, inventory=None, baseline=None, acquire=None):
    """Rebuild only changed observations. An unavailable source is never an empty tree.

    acquire(gid, Box) -> verified original bytes or None. The caller owns the
    common budget, cache and retry policy. Previously checked bodies need no I/O.
    """
    if previous and target.scope != (previous.season, previous.season_type):
        raise ValueError("Cannot reuse another competition")
    if inventory and inventory.revision != target.revision:
        raise ValueError("Summary inventory revision differs from qualified inputs")
    if (
        inventory
        and previous
        and previous.summary_tree
        and inventory.revision == previous.revision
        and inventory.tree != previous.summary_tree
    ):
        raise ValueError("Summary tree changed under an immutable revision")
    known = previous.games if previous else {}
    seeded = _seed(target, baseline)
    observations, pending = {}, {}
    for gid, final in target.finals.items():
        old = known.get(gid)
        prior = old.observation if old and old.final == final else None
        if not old or old.observation.status == "unchecked":
            prior = seeded.get(gid)
        if (
            prior
            and prior.status == "seed"
            and not prior.blob
            and inventory
            and inventory.tree != SEED_TREE
        ):
            # Two absences in different inventories do not establish continuity.
            prior = None
        if inventory is None:
            observations[gid] = prior or Observation(status="unchecked", blob=None)
            continue
        box = inventory.boxes.get(gid)
        blob = box.blob if box else None
        if prior and prior.blob == blob and prior.status not in ("unchecked", "pending"):
            observations[gid] = prior
        elif not box:
            observations[gid] = Observation(status="missing", blob=None)
        elif not 0 < box.size <= MAX_BOX_BYTES:
            observations[gid] = Observation(status="invalid", blob=box.blob)
        else:
            pending[gid] = box
    for gid in sorted(pending, key=lambda g: (target.finals[g].day, g)):
        box = pending[gid]
        raw = acquire(gid, box) if acquire else None
        if raw is None:
            observations[gid] = Observation(status="pending", blob=box.blob)
        else:
            box.verify(raw)
            observations[gid] = observe(raw, gid, target.finals[gid], box.blob)

    if schedule is None and previous and previous.schedule_sha256 == target.schedule_sha256:
        calendar_checked = previous.calendar_checked
        boundary = previous.boundary
        stages = {gid: g.cup_stage for gid, g in known.items()}
    else:
        calendar_checked = schedule is not None
        boundary, stages = _calendar(target, schedule)
    arenas = _venues(target, observations)
    games = {}
    for gid, final in target.finals.items():
        record = observations[gid]
        stage = stages.get(gid)
        if record.stage and record.stage != stage:
            stage = None
        games[gid] = Game(final=final, arena=arenas.get(gid), cup_stage=stage, observation=record)
    return GameIndex(
        season=target.season,
        season_type=target.kind,
        through=target.through,
        revision=target.revision,
        summary_tree=inventory.tree if inventory else None,
        calendar_checked=calendar_checked,
        team_sha256=target.team_sha256,
        schedule_sha256=target.schedule_sha256,
        original_sha256=target.original_sha256,
        boundary=boundary,
        games=games,
    )
