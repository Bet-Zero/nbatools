"""Incremental, approval-pinned synchronization, independent of publication."""

import csv
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from nbatools.artwork import MANIFEST, decode, identity, image_key
from tools.artwork.images import acquire, optimize, validate
from tools.artwork.storage import MAX_BYTES, MAX_OBJECTS, digest


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    player: int = 0
    team: int = 0
    club: str = ""
    season: str
    source: str = Field(min_length=1, max_length=160)
    rights: str = Field(min_length=1, max_length=240)
    acquire: bool = False
    display: bool = False
    export: bool = False
    approved: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def check(self):
        identity(self.model_dump())
        if self.source == "nba-latest" and (not self.player or self.season == "*"):
            raise ValueError("Latest photos must be season-scoped players")
        if not self.rights.strip():
            raise ValueError("Provide the permission record reference")
        return self

    @property
    def key(self):
        return identity(self.model_dump())


def coverage(paths, assets):
    """Compare observed stints, not roster guesses, against installed variants."""
    players, teams = set(), set()
    for row in assets.values():
        if row["display"] and row["player"]:
            players.add(row["player"])
            teams.add((row["player"], row["team"], row["club"]))
    required = {}
    for path in paths:
        with Path(path).open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                p, t, c, s = int(r["player_id"]), int(r["team_id"]), r["team_abbr"], r["season"]
                for person in (p, 0):
                    key = identity(dict(player=person, team=t, club=c, season=s))
                    if key in assets or f"{person}/{t}/{c}/*" in assets:
                        continue
                    reason = "missing-mark"
                    if person:
                        reason = (
                            "new-player"
                            if p not in players
                            else "new-team"
                            if (p, t, c) not in teams
                            else "missing-season"
                        )
                        if f"{p}/0//{s}" in assets or f"{p}/0//*" in assets:
                            reason += "-neutral-available"
                    required[key] = reason
    return dict(sorted(required.items()))


def inspect_store(store, paths=(), days=30, now=None):
    """Read only. No provider calls, writes, downloads of image bodies or deletions."""
    raw, _ = store.read()
    assets = decode(raw)["assets"] if raw else {}
    objects = store.inventory()
    protected = {MANIFEST}
    status = {}
    cutoff = (now or datetime.now(UTC)) - timedelta(days=days)
    for key, row in assets.items():
        protected.update(image_key(v) for v in row["files"].values())
        if "previous" in row:
            protected.update(image_key(v) for v in row["previous"]["files"].values())
        if any(objects.get(image_key(v)) != row["bytes"][k] for k, v in row["files"].items()):
            status[key] = "broken"
        elif datetime.fromisoformat(row["checked"]) <= cutoff:
            status[key] = "stale"
        else:
            status[key] = "present"
    usable = {k: v for k, v in assets.items() if status[k] != "broken" and v["display"]}
    unreferenced = sorted(k for k in objects if k.startswith("v1/images/") and k not in protected)
    return dict(
        results=status,
        coverage=coverage(paths, usable),
        objects=len(objects),
        bytes=sum(objects.values()),
        unreferenced=unreferenced,
        unreferenced_bytes=sum(objects[k] for k in unreferenced),
    )


def sync(
    store,
    entries,
    folder,
    *,
    apply=False,
    missing=False,
    players=(),
    teams=(),
    limit=40,
    workers=3,
    days=30,
    paths=(),
    now=None,
):
    now = now or datetime.now(UTC).replace(microsecond=0)
    if not 1 <= workers <= 4 or not 1 <= limit <= 100 or not 0 <= days <= 365:
        raise ValueError("Invalid synchronization bounds")
    raw, etag = store.read()
    state = decode(raw) if raw else {"version": 1, "assets": {}}
    assets = state["assets"]
    inventory = store.inventory()
    report = {}
    catalog = {r.key: r for r in entries}
    if len(catalog) != len(entries):
        raise ValueError("Duplicate identity in catalogue")
    work = []
    for key, row in catalog.items():
        old = assets.get(key)
        # An explicit revocation wins even in a selected or missing-only refresh.
        if old:
            if not row.display:
                del assets[key]
                report[key] = "withdrawn"
                continue
            if not row.export:
                old["export"] = False
        if (players or teams) and row.player not in players and row.team not in teams:
            continue
        if old and row.approved == old["sha256"]:
            old.update(export=row.export, rights=row.rights)
        if not row.acquire or not row.display:
            report[key] = "permission-required"
            continue
        healthy = old and all(
            inventory.get(image_key(v)) == old["bytes"][k] for k, v in old["files"].items()
        )
        unchanged = old and old["source"] == row.source and old["sha256"] == row.approved
        if healthy and (
            missing
            or (unchanged and now - datetime.fromisoformat(old["checked"]) < timedelta(days=days))
        ):
            report[key] = "present"
            continue
        work.append((row, old if healthy and unchanged else None))

    def prepare(task):
        row, existing = task
        try:
            data, tag = acquire(row, folder, existing.get("etag") if existing else None)
            if data is None:
                return "unchanged", None, None
            sha = digest(data)
            if existing and sha == existing["sha256"] and tag == existing.get("etag"):
                return "unchanged", None, None
            image = validate(data, row.player)
            if sha != row.approved:
                return "review:" + sha, None, None
            files = optimize(image, row.player)
            info = row.model_dump(exclude={"approved", "acquire"})
            info.update(
                sha256=sha,
                etag=tag,
                dimensions=list(image.size),
                checked=now.isoformat(),
                updated=now.isoformat(),
                files={k: digest(v) for k, v in files.items()},
                bytes={k: len(v) for k, v in files.items()},
            )
            return "ready", info, files
        except (OSError, ValueError, RuntimeError) as exc:
            return "failed:" + str(exc), None, None

    pending = {}
    added_bytes = 0
    subjects = {}
    for item in assets.values():
        subjects[item["files"]["master"]] = (item["player"], item["team"])
    # Oldest first prevents a recent success from starving unseen candidates.
    work.sort(key=lambda task: assets.get(task[0].key, {}).get("checked", ""))
    # Rotate a backlog across daily runs. Unapproved and repeatedly broken
    # candidates cannot monopolize the first batch indefinitely.
    if len(work) > limit and not players and not teams:
        offset = (now.date().toordinal() * limit) % len(work)
        work = work[offset:] + work[:offset]
    for row, _ in work[limit:]:
        report[row.key] = "deferred"
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for (row, _), (status, info, files) in zip(
            work, pool.map(prepare, work[:limit]), strict=False
        ):
            key = row.key
            old = assets.get(key)
            report[key] = status
            if status == "unchanged":
                old["checked"] = now.isoformat()
            if not info:
                continue
            owner = (row.player, row.team)
            master = info["files"]["master"]
            if subjects.setdefault(master, owner) != owner:
                report[key] = "failed:duplicate image for another identity"
                continue
            if old:
                if old["files"] == info["files"]:
                    info["updated"] = old["updated"]
                    report[key] = "unchanged"
                    if "previous" in old:
                        info["previous"] = old["previous"]
                else:
                    info["previous"] = {k: v for k, v in old.items() if k != "previous"}
            for size, data in files.items():
                path = image_key(info["files"][size])
                if path in inventory and inventory[path] != len(data):
                    raise ValueError("Unexpected object size, quarantine before publishing")
                if path not in inventory and path not in pending:
                    added_bytes += len(data)
                    if added_bytes > 128_000_000:
                        raise ValueError("Batch exceeds 128 MB. Select fewer entries")
                    pending[path] = data
            assets[key] = info
    payload = json.dumps(state, sort_keys=True, separators=(",", ":")).encode()
    decode(payload)
    size = sum(inventory.values()) - inventory.get(MANIFEST, 0) + len(payload) + added_bytes
    if not assets and not raw:
        size -= len(payload)
    count = len(set(inventory) | set(pending) | ({MANIFEST} if raw or assets else set()))
    if size > MAX_BYTES or count > MAX_OBJECTS:
        raise ValueError("Artwork budget exceeded, review retained versions")
    changed = bool(assets or raw) and payload != raw
    gaps = coverage(paths, assets)
    if apply:
        for path, body in pending.items():
            store.write(path, body)
        if changed:
            store.write(MANIFEST, payload, etag)
    return dict(
        applied=apply,
        results=report,
        coverage=gaps,
        bytes=size,
        objects=count,
        writes=len(pending) + int(changed),
        manifest=digest(payload),
    )
